"""Données réelles : bougies à l'heure de Coinbase Exchange (et de KuCoin pour TRX) et indice Fear & Greed d'alternative.me.

Trois API publiques, sans clé ni compte. Le réseau passe par une fonction `lire(url, params)` que les tests remplacent par de
fausses réponses ; en production, c'est `lire_http`.

Règles de ce module :
- une heure sans échange n'a pas de bougie chez Coinbase : on met une bougie plate au dernier prix, volume nul, et on compte
  ces heures (`Marche.manquantes`) ;
- jamais de valeur inventée au début de l'historique : si un actif commence trop tard, ou si ses dernières bougies sont trop
  anciennes, on s'arrête et on le dit ;
- ce que ces deux sources ne donnent pas reste `None` : le signal s'affiche « Indisponible » et n'entre pas dans le calcul.
"""
from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request

import numpy as np
import pandas as pd

from ..config import SYMBOLES
from .fournisseurs import Fournisseur, Releve
from .marche import UNE_HEURE, Marche

COINBASE = "https://api.exchange.coinbase.com"
FEAR_GREED = "https://api.alternative.me/fng/"
KUCOIN = "https://api.kucoin.com/api/v1/market/candles"
SOURCE_PRIX = "Coinbase Exchange"
SOURCE_FEAR_GREED = "alternative.me"
PRODUITS = {s: f"{s}-USD" for s in SYMBOLES}
# Les actifs que Coinbase ne cote pas : (bourse, produit). TRX : absent de la liste de Coinbase au contrôle du 22 décembre 2026,
# alors que Kraken, Bitstamp, OKX et KuCoin le cotent. KuCoin est choisi parce qu'il sert des bougies à l'heure sur des mois
# (Kraken n'en garde que 720) ; son prix est en USDT, pas en dollars.
PARTICULIERES = {"TRX": ("KuCoin", "TRX-USDT")}
LOT = 300  # bougies par requête : la limite de Coinbase
LOT_KUCOIN = 1500  # celle de KuCoin
RECOUVREMENT = 10  # heures redemandées d'une requête à l'autre : aucun trou entre deux lots, que `end` soit inclus ou non
TOLERANCE_DEBUT = pd.Timedelta(hours=72)  # un actif peut commencer au plus 3 jours après le début demandé
TOLERANCE_FIN = pd.Timedelta(hours=12)  # sa dernière bougie ne peut pas dater de plus de 12 heures
TROU_MAX_HEURES = 72  # au plus 3 jours de suite sans aucune bougie : au-delà, ce ne sont plus des « heures sans échange »
PART_MANQUANTE_MAX = 0.05  # et au plus 5 % d'heures sans bougie sur toute la période


def libelle_source(particulieres=None) -> str:
    """Ce qu'on écrit dans l'interface : d'où viennent les prix."""
    particulieres = PARTICULIERES if particulieres is None else particulieres
    if not particulieres:
        return SOURCE_PRIX
    return f"{SOURCE_PRIX}, sauf " + " et ".join(f"{a} : {bourse} en USDT" for a, (bourse, _) in particulieres.items())


SOURCE_MARCHE = libelle_source()


class ErreurSource(RuntimeError):
    """Une source ne répond pas comme prévu. Le message dit laquelle et pourquoi."""


class ProduitIntrouvable(ErreurSource):
    """Le produit n'existe pas chez cette source."""


class HistoriqueInsuffisant(ErreurSource):
    """Il manque des bougies au début ou à la fin de la période demandée."""


def lire_http(url: str, params: dict | None = None, *, essais: int = 5, attente: float = 1.5, delai: float = 30.0):
    """GET en JSON. Réessaie après une limite de débit (429) ou une panne du serveur (5xx), avec une attente qui double."""
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    requete = urllib.request.Request(url, headers={"User-Agent": "appli-trading-ia/1.0", "Accept": "application/json"})
    derniere = ""
    for k in range(essais):
        try:
            with urllib.request.urlopen(requete, timeout=delai) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise ProduitIntrouvable(f"{url} : introuvable (HTTP 404)") from e
            derniere = f"HTTP {e.code}"
            if e.code not in (429, 500, 502, 503, 504):  # 451 (région refusée), 403… : réessayer ne change rien
                raise ErreurSource(f"{url} : {derniere}") from e
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            derniere = f"{type(e).__name__} {e}"
        time.sleep(attente * (2 ** k))
    raise ErreurSource(f"{url} : {derniere} après {essais} essais")


def lire_octets(url: str, *, essais: int = 3, attente: float = 1.0, delai: float = 30.0) -> bytes:
    """GET d'un fichier. Un 403 ou un 404 veut dire « ce fichier n'existe pas » (S3 répond 403 pour une clé absente) ; 429 et 5xx : on réessaie."""
    requete = urllib.request.Request(url, headers={"User-Agent": "appli-trading-ia/1.0", "Accept": "*/*"})
    derniere = ""
    for k in range(essais):
        try:
            with urllib.request.urlopen(requete, timeout=delai) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                raise ProduitIntrouvable(f"{url} : introuvable (HTTP {e.code})") from e
            derniere = f"HTTP {e.code}"
            if e.code not in (429, 500, 502, 503, 504):
                raise ErreurSource(f"{url} : {derniere}") from e
        except (OSError, http.client.HTTPException) as e:
            derniere = f"{type(e).__name__} {e}"
        time.sleep(attente * (2 ** k))
    raise ErreurSource(f"{url} : {derniere} après {essais} essais")


def _iso(t: pd.Timestamp) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def bougies_coinbase(produit: str, debut, fin, lire=lire_http, *, pause: float = 0.12, dormir=time.sleep) -> pd.DataFrame:
    """Bougies à l'heure de `debut` (inclus) à `fin` (exclu), en UTC, sans trou. Colonnes o, h, l, c, v (v en unités de l'actif)."""
    debut, fin = pd.Timestamp(debut), pd.Timestamp(fin)
    dernier = fin - UNE_HEURE
    lignes: dict[int, tuple] = {}
    t = debut
    while True:
        # `bout` : dernière heure voulue dans ce lot. On demande jusqu'à l'heure d'après : si `end` est exclu, on a bien `bout` ; s'il est
        # compris, on a une bougie de plus (écartée plus bas). L'étendue reste de 299 heures au plus : jamais plus de 300 bougies.
        bout = min(t + (LOT - 2) * UNE_HEURE, dernier)
        rep = lire(f"{COINBASE}/products/{produit}/candles", {"granularity": 3600, "start": _iso(t), "end": _iso(bout + UNE_HEURE)})
        if isinstance(rep, dict):  # {"message": "NotFound"}
            raise ProduitIntrouvable(f"{produit} : {rep.get('message', rep)}")
        for ligne in rep:
            try:
                instant = int(ligne[0])
                lignes[instant] = (float(ligne[3]), float(ligne[2]), float(ligne[1]), float(ligne[4]), float(ligne[5]))  # o h l c v
            except (TypeError, ValueError, IndexError) as e:
                raise ErreurSource(f"{produit} : bougie illisible {ligne!r}") from e
        if bout >= dernier:
            break
        t = bout + UNE_HEURE - RECOUVREMENT * UNE_HEURE
        dormir(pause)

    return _assembler(produit, lignes, debut, fin)


def _assembler(produit: str, lignes: dict, debut: pd.Timestamp, fin: pd.Timestamp) -> pd.DataFrame:
    """Des lignes {heure en secondes: (o, h, l, c, v)} d'une bourse aux bougies à l'heure de `debut` à `fin`, sans trou.

    Les mêmes règles pour toutes les bourses : un début ou une fin trop éloignés arrêtent tout ; une heure sans échange devient une
    bougie plate au dernier prix, et on les compte."""
    dernier = fin - UNE_HEURE
    df = pd.DataFrame.from_dict(lignes, orient="index", columns=["o", "h", "l", "c", "v"]).sort_index() if lignes else None
    if df is None:
        raise HistoriqueInsuffisant(f"{produit} : aucune bougie entre {_iso(debut)} et {_iso(fin)}")
    df.index = pd.to_datetime(df.index, unit="s", utc=True)
    df = df[(df.index >= debut) & (df.index < fin)]
    if df.empty:
        raise HistoriqueInsuffisant(f"{produit} : aucune bougie entre {_iso(debut)} et {_iso(fin)}")
    prix = df[["o", "h", "l", "c"]].to_numpy()
    if not np.isfinite(prix).all() or (prix <= 0).any():
        raise ErreurSource(f"{produit} : des prix nuls, négatifs ou absents")
    if df.index[0] - debut > TOLERANCE_DEBUT:
        raise HistoriqueInsuffisant(f"{produit} : premier relevé le {df.index[0]:%Y-%m-%d} ({(dernier - df.index[0]).days} jours "
                                    f"d'historique), il en faut un dès le {debut:%Y-%m-%d} ({(dernier - debut).days} jours)")
    if dernier - df.index[-1] > TOLERANCE_FIN:
        raise HistoriqueInsuffisant(f"{produit} : dernière bougie le {df.index[-1]:%Y-%m-%d %H:%M} UTC, trop ancienne pour le {_iso(fin)}")

    plein = pd.date_range(debut, dernier, freq="h")
    df = df.reindex(plein)
    absente = df["c"].isna().to_numpy()
    manquantes = int(absente.sum())
    # Des semaines sans bougie remplies de prix plats feraient croire à un marché immobile : on s'arrête et on le dit. C'est ce que
    # donnait BNB chez Coinbase : une bougie isolée le 1er octobre 2025, puis rien avant ses vraies premières bougies du 22 octobre.
    plus_longue, courante, fin_trou = 0, 0, -1
    for i, a in enumerate(absente):
        courante = courante + 1 if a else 0
        if courante > plus_longue:
            plus_longue, fin_trou = courante, i
    if plus_longue > TROU_MAX_HEURES:
        depuis = plein[fin_trou - plus_longue + 1]
        raise HistoriqueInsuffisant(f"{produit} : {plus_longue} heures de suite sans bougie (dès le {depuis:%Y-%m-%d %H:%M} UTC) : "
                                    "la source n'a pas de prix pour cette période")
    if manquantes > PART_MANQUANTE_MAX * len(plein):
        raise HistoriqueInsuffisant(f"{produit} : {manquantes} heures sans bougie sur {len(plein)}, soit plus de {PART_MANQUANTE_MAX * 100:.0f} %")
    c = df["c"].ffill().bfill()
    for k in ("o", "h", "l"):
        df[k] = df[k].fillna(c)
    df["c"] = c
    df["v"] = df["v"].fillna(0.0)
    df.attrs["manquantes"] = manquantes
    return df


def _donnees_kucoin(rep, produit: str) -> list:
    """Les bougies d'une réponse de KuCoin : {"code": "200000", "data": [[heure, ouverture, clôture, haut, bas, volume, chiffre], ...]}.
    Tout autre code est une erreur ; « paire inconnue » devient `ProduitIntrouvable`."""
    if not isinstance(rep, dict):
        raise ErreurSource(f"{produit} : réponse inattendue de KuCoin ({type(rep).__name__})")
    if rep.get("code") != "200000" or not isinstance(rep.get("data"), list):
        message = f"{produit} : KuCoin répond {rep.get('code')} ({rep.get('msg', 'sans message')})"
        if any(mot in str(rep.get("msg", "")).lower() for mot in ("pair", "symbol")):
            raise ProduitIntrouvable(message)
        raise ErreurSource(message)
    return rep["data"]


def bougies_kucoin(produit: str, debut, fin, lire=lire_http, *, pause: float = 0.12, dormir=time.sleep) -> pd.DataFrame:
    """Les mêmes bougies à l'heure que `bougies_coinbase`, prises chez KuCoin (pour les actifs que Coinbase ne cote pas). Prix en USDT.

    L'ordre des colonnes de KuCoin (ouverture, CLÔTURE, haut, bas) n'est pas étiqueté dans sa documentation : on le contrôle sur
    chaque bougie, et si plus de 2 % sont incohérentes on s'arrête au lieu de garder des prix mélangés."""
    debut, fin = pd.Timestamp(debut), pd.Timestamp(fin)
    dernier = fin - UNE_HEURE
    lignes: dict[int, tuple] = {}
    incoherentes = 0
    t = debut
    while True:
        bout = min(t + (LOT_KUCOIN - 100) * UNE_HEURE, dernier)  # 1400 heures au plus par requête, que `endAt` soit inclus ou non
        rep = lire(KUCOIN, {"symbol": produit, "type": "1hour", "startAt": int(t.timestamp()), "endAt": int((bout + UNE_HEURE).timestamp())})
        for ligne in _donnees_kucoin(rep, produit):
            try:
                instant = int(ligne[0])
                o, c, h, l, v = (float(ligne[i]) for i in (1, 2, 3, 4, 5))
            except (TypeError, ValueError, IndexError) as e:
                raise ErreurSource(f"{produit} : bougie illisible {ligne!r}") from e
            if instant > 4_000_000_000:
                raise ErreurSource(f"{produit} : horodatage {instant} : des millisecondes au lieu des secondes ?")
            if l > min(o, c) or h < max(o, c):
                incoherentes += 1
                h, l = max(h, o, c), min(l, o, c)  # un écart isolé se corrige ; beaucoup d'écarts, plus bas, arrêtent tout
            lignes[instant] = (o, h, l, c, v)
        if bout >= dernier:
            break
        t = bout + UNE_HEURE - RECOUVREMENT * UNE_HEURE
        dormir(pause)
    if incoherentes > 0.02 * max(len(lignes), 1):
        raise ErreurSource(f"{produit} : {incoherentes} bougies incohérentes sur {len(lignes)} (haut sous la clôture, bas au-dessus) : "
                           "les colonnes de KuCoin seraient dans un autre ordre")
    return _assembler(produit, lignes, debut, fin)


def marche_reel(debut, fin, lire=lire_http, *, symboles=SYMBOLES, produits=PRODUITS, particulieres=PARTICULIERES,
                pause: float = 0.12, dormir=time.sleep) -> Marche:
    """Le marché des actifs suivis, à l'heure. Le volume est converti en dollars (volume de l'actif × clôture).

    Un actif introuvable ou trop récent n'arrête pas la boucle : on les liste tous d'un coup, pour qu'un seul essai dise tout ce
    qui manque. Une panne de la source (réseau, région refusée, limite de débit) arrête, elle, tout de suite."""
    series, defauts = {}, []
    for s in symboles:
        try:
            if s in particulieres:
                assert particulieres[s][0] == "KuCoin", particulieres[s]
                series[s] = bougies_kucoin(particulieres[s][1], debut, fin, lire, pause=pause, dormir=dormir)
            else:
                series[s] = bougies_coinbase(produits[s], debut, fin, lire, pause=pause, dormir=dormir)
        except (ProduitIntrouvable, HistoriqueInsuffisant) as e:
            defauts.append(e)
    if defauts:
        message = str(defauts[0]) if len(defauts) == 1 else f"{len(defauts)} actifs en défaut : " + " ; ".join(str(e) for e in defauts)
        raise type(defauts[0])(message) from defauts[0]

    def pile(col):
        return np.column_stack([series[s][col].to_numpy() for s in symboles])

    c = pile("c")
    source = libelle_source({s: particulieres[s] for s in symboles if s in particulieres})
    marche = Marche(list(symboles), series[symboles[0]].index, pile("o"), pile("h"), pile("l"), c, pile("v") * c, source=source)
    marche.manquantes = {s: series[s].attrs["manquantes"] for s in symboles}
    return marche


def fear_greed(lire=lire_http, jours: int = 60) -> pd.Series:
    """Indice Fear & Greed (0 à 100) par jour UTC, sur les `jours` derniers jours."""
    rep = lire(FEAR_GREED, {"limit": jours, "format": "json"})
    try:
        valeurs = {pd.Timestamp(int(x["timestamp"]), unit="s", tz="UTC").normalize(): int(x["value"]) for x in rep["data"]}
    except (KeyError, TypeError, ValueError) as e:
        raise ErreurSource(f"{FEAR_GREED} : réponse inattendue ({type(e).__name__})") from e
    if not valeurs:
        raise ErreurSource(f"{FEAR_GREED} : aucune valeur")
    return pd.Series(valeurs).sort_index()


class FournisseurReel(Fournisseur):
    """Ce que les sources gratuites donnent : le prix du bitcoin, l'indice Fear & Greed et, si on en donne le moyen, les cinq autres signaux.

    `hors_prix` : un appelable sans argument qui rend un objet à `valeurs`, `sources` et `bilan` (voir `indicateurs.lire_hors_prix`). Il n'est
    appelé qu'au premier relevé demandé pour `jour_hors_prix`, et une seule fois : un passage qui n'a aucun calcul à faire n'interroge aucune
    source. Ces valeurs sont celles de maintenant : on ne les prête jamais à un autre jour, pour ne rien lire du futur d'un calcul rattrapé.
    `gardee` : `(jour, lecture)` gardée par un passage précédent. Elle sert, sans rien demander à personne, au relevé de CE jour-là : c'est
    ainsi que la page garde les cinq signaux du dernier calcul après minuit UTC, quand le prochain calcul n'a pas encore eu lieu.
    Tout ce qui manque reste `None` : le signal s'affiche « Indisponible » et n'entre pas dans le calcul."""

    nom = "réel : prix, Fear & Greed et indicateurs gratuits"

    def __init__(self, marche: Marche, indice: pd.Series, hors_prix=None, *, jour_hors_prix=None, gardee=None):
        self.btc = marche.j_c["BTC"]
        self.indice = indice
        self._charge = hors_prix
        self._jour_hors_prix = None if jour_hors_prix is None else pd.Timestamp(jour_hors_prix)
        self._hors_prix = None
        self._gardee_jour, self._gardee = (None, None) if gardee is None else (pd.Timestamp(gardee[0]), gardee[1])
        self._servie = None  # (jour, lecture) : la lecture hors prix la plus récente que ce fournisseur a donnée

    def hors_prix(self):
        """Le relevé hors prix lu par CE passage, ou `None` s'il n'a pas été lu (aucun calcul à faire, ou pas de source branchée)."""
        return self._hors_prix

    def lecture_servie(self):
        """`(jour, lecture)` : le relevé hors prix le plus récent donné par ce passage, lu ou repris du fichier ; `None` s'il n'en a pas donné."""
        return self._servie

    def releve(self, jour) -> Releve:
        jour = pd.Timestamp(jour)
        champs, sources = {}, {}
        v = self.indice.get(jour)
        if v is not None and np.isfinite(v):
            champs["fear_greed"], sources["fear_greed"] = int(v), SOURCE_FEAR_GREED
        lecture = None
        if self._charge is not None and jour == self._jour_hors_prix:
            if self._hors_prix is None:
                self._hors_prix = self._charge()
            lecture = self._hors_prix
        elif self._gardee is not None and jour == self._gardee_jour:
            lecture = self._gardee
        if lecture is not None:
            champs.update(lecture.valeurs)
            sources.update(lecture.sources)
            if self._servie is None or jour >= self._servie[0]:
                self._servie = (jour, lecture)
        return Releve(jour=jour, btc=float(self.btc[jour]), sources=sources, **champs)
