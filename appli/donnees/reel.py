"""Données réelles : bougies à l'heure de Coinbase Exchange et indice Fear & Greed d'alternative.me.

Deux API publiques, sans clé ni compte. Le réseau passe par une fonction `lire(url, params)` que les tests remplacent par de
fausses réponses ; en production, c'est `lire_http`.

Règles de ce module :
- une heure sans échange n'a pas de bougie chez Coinbase : on met une bougie plate au dernier prix, volume nul, et on compte
  ces heures (`Marche.manquantes`) ;
- jamais de valeur inventée au début de l'historique : si un actif commence trop tard, ou si ses dernières bougies sont trop
  anciennes, on s'arrête et on le dit ;
- ce que ces deux sources ne donnent pas reste `None` : le signal s'affiche « Indisponible » et n'entre pas dans le calcul.
"""
from __future__ import annotations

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
SOURCE_PRIX = "Coinbase Exchange"
SOURCE_FEAR_GREED = "alternative.me"
PRODUITS = {s: f"{s}-USD" for s in SYMBOLES}
LOT = 300  # bougies par requête : la limite de Coinbase
RECOUVREMENT = 10  # heures redemandées d'une requête à l'autre : aucun trou entre deux lots, que `end` soit inclus ou non
TOLERANCE_DEBUT = pd.Timedelta(hours=72)  # un actif peut commencer au plus 3 jours après le début demandé
TOLERANCE_FIN = pd.Timedelta(hours=12)  # sa dernière bougie ne peut pas dater de plus de 12 heures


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
    manquantes = int(df["c"].isna().sum())
    c = df["c"].ffill().bfill()
    for k in ("o", "h", "l"):
        df[k] = df[k].fillna(c)
    df["c"] = c
    df["v"] = df["v"].fillna(0.0)
    df.attrs["manquantes"] = manquantes
    return df


def marche_reel(debut, fin, lire=lire_http, *, symboles=SYMBOLES, produits=PRODUITS, pause: float = 0.12, dormir=time.sleep) -> Marche:
    """Le marché des actifs suivis, à l'heure. Le volume est converti en dollars (volume de l'actif × clôture).

    Un actif introuvable ou trop récent n'arrête pas la boucle : on les liste tous d'un coup, pour qu'un seul essai dise tout ce
    qui manque. Une panne de la source (réseau, région refusée, limite de débit) arrête, elle, tout de suite."""
    series, defauts = {}, []
    for s in symboles:
        try:
            series[s] = bougies_coinbase(produits[s], debut, fin, lire, pause=pause, dormir=dormir)
        except (ProduitIntrouvable, HistoriqueInsuffisant) as e:
            defauts.append(e)
    if defauts:
        message = str(defauts[0]) if len(defauts) == 1 else f"{len(defauts)} actifs en défaut : " + " ; ".join(str(e) for e in defauts)
        raise type(defauts[0])(message) from defauts[0]

    def pile(col):
        return np.column_stack([series[s][col].to_numpy() for s in symboles])

    c = pile("c")
    marche = Marche(list(symboles), series[symboles[0]].index, pile("o"), pile("h"), pile("l"), c, pile("v") * c, source=SOURCE_PRIX)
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
    """Ce que les sources gratuites donnent : le prix du bitcoin et l'indice Fear & Greed. Tout le reste est absent (`None`)."""

    nom = "réel : prix et Fear & Greed"

    def __init__(self, marche: Marche, indice: pd.Series):
        self.btc = marche.j_c["BTC"]
        self.indice = indice

    def releve(self, jour) -> Releve:
        jour = pd.Timestamp(jour)
        v = self.indice.get(jour)
        if v is None or not np.isfinite(v):
            return Releve(jour=jour, btc=float(self.btc[jour]))
        return Releve(jour=jour, btc=float(self.btc[jour]), fear_greed=int(v), sources={"fear_greed": SOURCE_FEAR_GREED})
