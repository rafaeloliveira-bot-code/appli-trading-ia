"""Indicateurs hors prix, lus sur des sources publiques sans clé ni compte.

    sth, mvrv, losses : BGeometrics (bitcoin-data.com), offre gratuite : coût des détenteurs récents, prix réalisé, pertes réalisées, offre en profit
    basis             : futures datés de Deribit (approximation des futures du CME, la mesure de référence de la règle)
    fund              : funding d'OKX et open interest des archives publiques de Binance (BTCUSDT)

Règles de ce module :
- une source qui ne répond pas, ou répond d'une forme imprévue, rend ses signaux « Indisponibles » ce jour-là. Les autres sources ne sont pas
  touchées, et rien n'est jamais inventé ni repris d'un jour précédent ;
- chaque valeur garde sa source et sa date. Le coût des détenteurs récents et le prix réalisé de l'offre gratuite ont une semaine de retard :
  le relevé le dit, et l'interface aussi ;
- aucune série n'est conservée : on lit les dernières valeurs et, pour les seuils, une fenêtre d'un an qui n'est ni écrite ni publiée (les
  conditions de BGeometrics réservent la redistribution de ses séries à ses plans payants) ;
- l'offre gratuite de BGeometrics est limitée à 10 requêtes par heure et 15 par jour : un relevé en fait 4. Pour ne les dépenser qu'une
  fois par jour, la lecture du jour peut être gardée dans un petit fichier (`lecture_en_texte`) : les valeurs de CE jour seulement, avec leur
  source, jamais une série. Un signal déjà lu n'est pas relu (`deja`) ; seuls ceux qui manquaient sont redemandés à leur source.

Les mesures de dérivés sont des APPROXIMATIONS : le basis de Deribit n'est pas celui du CME (les seuils de la règle viennent du CME) et
l'open interest de Binance n'est pas celui du marché entier. Le texte de chaque lecture le dit, par la source qu'elle affiche.
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .reel import ErreurSource

BGEOMETRICS = "https://bitcoin-data.com/v1"
DERIBIT = "https://www.deribit.com/api/v2/public/get_book_summary_by_currency"
OKX_FUNDING = "https://www.okx.com/api/v5/public/funding-rate-history"
BINANCE_METRIQUES = "https://data.binance.vision/data/futures/um/daily/metrics/BTCUSDT"
SOURCE_ONCHAIN = "BGeometrics (bitcoin-data.com)"

UN_JOUR = pd.Timedelta(days=1)
RETARD_MAX_ONCHAIN = 10  # jours : une valeur plus ancienne n'est pas lue
FENETRE_PERTES = 380  # jours de pertes réalisées demandés : 365 pour le seuil, 7 pour la somme, une marge
JOURS_REFERENCE_PERTES = 365  # l'année qui précède la semaine lue
PERTES_REFERENCE_MIN = 250  # sommes sur 7 jours nécessaires pour calculer le seuil de l'année
CENTILE_CAPITULATION = 95  # doc : « 95e centile de l'année »
ECHEANCE_CIBLE = 90  # jours : les futures de Deribit sont lus autour de trois mois, comme le basis usuel du CME
JOURS_OPEN_INTEREST = 365
JOURS_OPEN_INTEREST_MIN = 330  # archives lues, au minimum, pour que « maximum de l'année » veuille dire quelque chose
FUNDING_PAR_AN = 3 * 365  # trois versements par jour (toutes les 8 heures)

# Offre de bitcoin : calendrier d'émission depuis le halving du bloc 840 000 (20 avril 2024), 144 blocs par jour en moyenne.
HALVING_2024 = pd.Timestamp("2024-04-20", tz="UTC")
OFFRE_AU_HALVING_2024 = 19_687_500.0
EMISSION_PAR_JOUR = 3.125 * 144
PROCHAIN_HALVING = pd.Timestamp("2028-04-01", tz="UTC")  # vers avril 2028 : le calendrier ci-dessus ne vaut plus


def offre_bitcoin(jour) -> float:
    """Offre estimée de bitcoin ce jour-là. L'écart avec la vraie offre se compte en milliers de bitcoins sur 20 millions."""
    jour = pd.Timestamp(jour)
    if jour.tzinfo is None:
        jour = jour.tz_localize("UTC")
    if not HALVING_2024 <= jour < PROCHAIN_HALVING:
        raise ErreurSource("calendrier d'émission du bitcoin valable d'avril 2024 à mars 2028 : à mettre à jour")
    return OFFRE_AU_HALVING_2024 + (jour - HALVING_2024).total_seconds() / 86400 * EMISSION_PAR_JOUR


@dataclass(frozen=True)
class HorsPrix:
    """Ce que les sources hors prix ont donné pour un jour. Un champ absent de `valeurs` est un signal « Indisponible »."""
    valeurs: dict = field(default_factory=dict)  # champ de `Releve` -> valeur
    sources: dict = field(default_factory=dict)  # champ de `Releve` -> d'où, et de quand
    bilan: dict = field(default_factory=dict)  # signal -> « ok · … » ou « indisponible : motif »
    repris: tuple = field(default=(), compare=False)  # signaux repris de la lecture déjà faite ce jour-là, sans interroger leur source


SIGNAUX = ("sth", "mvrv", "losses", "basis", "fund")
# Les champs de `Releve` que chaque signal renseigne : de quoi reprendre un signal déjà lu sans relire sa source.
CHAMPS = {
    "sth": ("sth_cout",),
    "mvrv": ("prix_realise",),
    "losses": ("pertes_realisees_7j", "pertes_seuil", "part_offre_profit"),
    "basis": ("basis_annualise",),
    "fund": ("funding_annualise", "open_interest", "open_interest_max"),
}
VERSION_LECTURE = 1  # format du fichier où la lecture du jour est gardée


# ------------------------------------------------------------------------------------------------------------------ petits outils

def _nombre(rep, cle: str, url: str) -> float:
    champs = ", ".join(map(str, rep)) if isinstance(rep, dict) else type(rep).__name__
    try:
        v = float(rep[cle])
    except (KeyError, TypeError, ValueError):
        raise ErreurSource(f"{url} : champ « {cle} » absent ou illisible (champs : {champs})") from None
    if not math.isfinite(v):
        raise ErreurSource(f"{url} : « {cle} » n'est pas un nombre fini")
    return v


def _date(rep, url: str) -> pd.Timestamp:
    try:
        return pd.Timestamp(str(rep["d"]), tz="UTC").normalize()
    except (KeyError, TypeError, ValueError):
        raise ErreurSource(f"{url} : date absente ou illisible") from None


def _fr(jour: pd.Timestamp) -> str:
    return f"{jour:%d/%m/%Y}"


def _retard(jour: pd.Timestamp, d: pd.Timestamp, url: str) -> int:
    retard = (jour - d).days
    if retard < 0:
        raise ErreurSource(f"{url} : valeur du {_fr(d)}, postérieure au jour calculé ({_fr(jour)})")
    if retard > RETARD_MAX_ONCHAIN:
        raise ErreurSource(f"{url} : valeur du {_fr(d)}, {retard} jours avant le {_fr(jour)} : trop ancienne")
    return retard


def _avec_retard(source: str, d: pd.Timestamp, retard: int) -> str:
    return f"{source}, valeur du {_fr(d)}" + (f" ({retard} jours avant le calcul)" if retard >= 2 else "")


def _derniere_valeur(lire, chemin: str, cle: str, jour: pd.Timestamp) -> tuple[float, pd.Timestamp, int]:
    url = f"{BGEOMETRICS}/{chemin}/last"
    rep = lire(url, None)
    if not isinstance(rep, dict):
        raise ErreurSource(f"{url} : réponse inattendue ({type(rep).__name__})")
    v, d = _nombre(rep, cle, url), _date(rep, url)
    return v, d, _retard(jour, d, url)


# ------------------------------------------------------------------------------------------------------------------ on-chain

def lire_cout_detenteurs(lire, jour: pd.Timestamp) -> tuple[dict, dict, str]:
    v, d, retard = _derniere_valeur(lire, "sth-realized-price", "sthRealizedPrice", jour)
    if v <= 0:
        raise ErreurSource("coût des détenteurs récents négatif ou nul")
    return ({"sth_cout": v}, {"sth_cout": _avec_retard(SOURCE_ONCHAIN, d, retard)}, f"ok · {v:,.0f} $ · valeur du {_fr(d)}".replace(",", " "))


def lire_prix_realise(lire, jour: pd.Timestamp) -> tuple[dict, dict, str]:
    v, d, retard = _derniere_valeur(lire, "realized-price", "realizedPrice", jour)
    if v <= 0:
        raise ErreurSource("prix réalisé négatif ou nul")
    return ({"prix_realise": v}, {"prix_realise": _avec_retard(SOURCE_ONCHAIN, d, retard)}, f"ok · {v:,.0f} $ · valeur du {_fr(d)}".replace(",", " "))


def _serie_pertes(lire, jour: pd.Timestamp) -> pd.Series:
    """Pertes réalisées par jour, en dollars (valeur absolue : la source les donne en négatif), jusqu'au dernier jour connu."""
    url = f"{BGEOMETRICS}/realized-loss"
    # `endday` : le lendemain du dernier jour clos. Le serveur ne rend que des jours finis (observé : endday = 24 décembre rend jusqu'au 23),
    # qu'il compte cette borne ou non, la série va donc jusqu'à `jour`. `startday` n'est pas compris dans la réponse (observé aussi).
    rep = lire(url, {"startday": (jour - FENETRE_PERTES * UN_JOUR).strftime("%Y-%m-%d"), "endday": (jour + UN_JOUR).strftime("%Y-%m-%d")})
    if not isinstance(rep, list) or not rep or not isinstance(rep[0], dict):
        raise ErreurSource(f"{url} : historique attendu sous forme de liste de jours, reçu : {str(rep)[:80]}")
    valeurs = {}
    for x in rep:
        d = _date(x, url)
        valeurs[d] = abs(_nombre(x, "realizedLoss", url))
    return pd.Series(valeurs).sort_index()


def lire_pertes_et_offre_en_profit(lire, jour: pd.Timestamp) -> tuple[dict, dict, str]:
    serie = _serie_pertes(lire, jour)
    dernier = serie.index[-1]
    _retard(jour, dernier, f"{BGEOMETRICS}/realized-loss")
    complet = serie.reindex(pd.date_range(serie.index[0], dernier, freq="D"))
    if complet.isna().mean() > 0.05 or complet.iloc[-7:].isna().any():
        raise ErreurSource(f"{BGEOMETRICS}/realized-loss : trop de jours manquants dans l'historique")
    somme7 = complet.rolling(7, min_periods=7).sum()
    reference = somme7.iloc[-(JOURS_REFERENCE_PERTES + 1):-1].dropna()  # l'année qui précède la semaine lue
    if len(reference) < PERTES_REFERENCE_MIN:
        raise ErreurSource(f"{BGEOMETRICS}/realized-loss : {len(reference)} semaines glissantes, il en faut {PERTES_REFERENCE_MIN} pour le seuil de l'année")
    pertes7 = float(somme7.iloc[-1])
    seuil = float(np.percentile(reference, CENTILE_CAPITULATION))
    btc_profit, d_profit, retard_profit = _derniere_valeur(lire, "supply-profit", "supplyProfitBtc", jour)
    part = btc_profit / offre_bitcoin(d_profit)
    if not 0.0 < part <= 1.0:
        raise ErreurSource(f"offre en profit hors limites : {part:.2f} de l'offre")
    source = (f"{SOURCE_ONCHAIN}, pertes réalisées jusqu'au {_fr(dernier)} et seuil du 95e centile sur l'année précédente, "
              f"offre en profit du {_fr(d_profit)}")
    valeurs = {"pertes_realisees_7j": pertes7, "pertes_seuil": seuil, "part_offre_profit": part}
    resume = (f"ok · 7 jours de pertes {pertes7 / 1e9:.2f} Md$ pour un seuil de {seuil / 1e9:.2f} Md$ · "
              f"{part:.0%} de l'offre en profit · valeurs du {_fr(dernier)} et du {_fr(d_profit)}")
    return valeurs, {k: source for k in valeurs}, resume


# ------------------------------------------------------------------------------------------------------------------ dérivés

_FUTUR_DATE = re.compile(r"^BTC-(\d{1,2})([A-Z]{3})(\d{2})$")
_MOIS = {m: i + 1 for i, m in enumerate(["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"])}


def lire_basis(lire, maintenant: pd.Timestamp, btc: float) -> tuple[dict, dict, str]:
    """Base annualisée du future daté de Deribit le plus proche de trois mois : (cours du future / indice au comptant − 1) × 365 / jours restants."""
    rep = lire(DERIBIT, {"currency": "BTC", "kind": "future"})
    contrats = rep.get("result") if isinstance(rep, dict) else None
    if not isinstance(contrats, list) or not contrats:
        raise ErreurSource(f"{DERIBIT} : liste des futures absente")
    candidats = []
    for x in contrats:
        m = _FUTUR_DATE.match(str(x.get("instrument_name", "")))
        if not m or m.group(2) not in _MOIS:
            continue  # le perpétuel et les contrats qu'on ne sait pas dater
        try:
            echeance = pd.Timestamp(2000 + int(m.group(3)), _MOIS[m.group(2)], int(m.group(1)), 8, tz="UTC")  # Deribit liquide à 08:00 UTC
            marque, indice = float(x["mark_price"]), float(x.get("estimated_delivery_price") or x["underlying_price"])
        except (KeyError, TypeError, ValueError):
            continue
        jours = (echeance - maintenant).total_seconds() / 86400
        if marque > 0 and indice > 0:
            candidats.append((jours, x["instrument_name"], marque, indice))
    for minimum in (30, 14):  # un contrat de plus d'un mois ; à défaut, de plus de deux semaines
        choix = [c for c in candidats if c[0] >= minimum]
        if choix:
            break
    else:
        raise ErreurSource(f"{DERIBIT} : aucun future daté d'au moins 14 jours")
    jours, nom, marque, indice = min(choix, key=lambda c: abs(c[0] - ECHEANCE_CIBLE))
    if abs(indice / btc - 1) > 0.10:
        raise ErreurSource(f"{DERIBIT} : indice {indice:,.0f} $ à plus de 10 % du prix de Coinbase ({btc:,.0f} $)".replace(",", " "))
    basis = (marque / indice - 1) * 365 / jours
    if not -0.5 < basis < 1.0:
        raise ErreurSource(f"{DERIBIT} : basis de {basis:.0%} par an, hors des limites plausibles")
    source = f"Deribit, future {nom} à {jours:.0f} jours (approximation des futures du CME)"
    return {"basis_annualise": basis}, {"basis_annualise": source}, f"ok · {basis:.1%} par an · {nom}"


def lire_funding(lire, maintenant: pd.Timestamp) -> tuple[float, str]:
    """Funding annualisé : moyenne des trois derniers versements d'OKX (BTC-USDT-SWAP, 8 heures chacun) × 3 × 365."""
    rep = lire(OKX_FUNDING, {"instId": "BTC-USDT-SWAP", "limit": 9})
    data = rep.get("data") if isinstance(rep, dict) and rep.get("code") == "0" else None
    if not isinstance(data, list) or len(data) < 3:
        raise ErreurSource(f"{OKX_FUNDING} : moins de trois relevés de funding")
    try:
        taux = [float(x["fundingRate"]) for x in data[:3]]
        dernier = pd.Timestamp(int(data[0]["fundingTime"]), unit="ms", tz="UTC")
    except (KeyError, TypeError, ValueError):
        raise ErreurSource(f"{OKX_FUNDING} : relevés illisibles") from None
    if (maintenant - dernier) > pd.Timedelta(hours=20):
        raise ErreurSource(f"{OKX_FUNDING} : dernier versement du {dernier:%d/%m/%Y %H:%M} UTC, trop ancien")
    if any(abs(t) > 0.01 for t in taux):
        raise ErreurSource(f"{OKX_FUNDING} : taux hors des limites plausibles ({taux})")
    return float(np.mean(taux)) * FUNDING_PAR_AN, "OKX, BTC-USDT-SWAP, moyenne des 3 derniers versements (24 h)"


def _valeurs_open_interest(corps: bytes) -> list[float]:
    """Valeur en dollars de l'open interest, toutes les 5 minutes d'un jour, dans une archive de Binance."""
    with zipfile.ZipFile(io.BytesIO(corps)) as z:
        info = z.infolist()[0]
        if info.file_size > 5_000_000:
            raise ErreurSource("archive de Binance anormalement grosse")
        texte = z.read(info).decode("utf-8")
    try:
        valeurs = [float(r["sum_open_interest_value"]) for r in csv.DictReader(io.StringIO(texte))]
    except (KeyError, ValueError):
        raise ErreurSource("archive de Binance : colonne « sum_open_interest_value » absente ou illisible") from None
    if not valeurs:
        raise ErreurSource("archive de Binance vide")
    return valeurs


def lire_open_interest(octets, jour: pd.Timestamp, paralleles: int = 8) -> tuple[float, float, pd.Timestamp, int]:
    """(open interest du dernier jour publié, maximum des `JOURS_OPEN_INTEREST` derniers jours, ce jour, nombre de jours lus)."""
    jours = [jour - k * UN_JOUR for k in range(JOURS_OPEN_INTEREST)]
    erreurs: list[str] = []

    def lire_un(d):
        try:
            return d, _valeurs_open_interest(octets(f"{BINANCE_METRIQUES}/BTCUSDT-metrics-{d:%Y-%m-%d}.zip"))
        except (ErreurSource, zipfile.BadZipFile, UnicodeDecodeError) as e:  # ProduitIntrouvable en est une : un jour pas encore publié
            erreurs.append(str(e))
        return d, None

    with ThreadPoolExecutor(max_workers=paralleles) as pool:
        lus = dict(pool.map(lire_un, jours))
    lus = {d: v for d, v in lus.items() if v}
    recents = [d for d in jours[:3] if d in lus]
    motif = f" (dernière erreur : {erreurs[-1][-120:]})" if erreurs else ""
    if not recents:
        raise ErreurSource(f"archives de Binance : aucun des 3 derniers jours n'est publié{motif}")
    if len(lus) < JOURS_OPEN_INTEREST_MIN:
        raise ErreurSource(f"archives de Binance : {len(lus)} jours lus sur {JOURS_OPEN_INTEREST}, il en faut {JOURS_OPEN_INTEREST_MIN}{motif}")
    courant = recents[0]
    return float(lus[courant][-1]), float(max(max(v) for v in lus.values())), courant, len(lus)


def lire_funding_et_open_interest(lire, octets, jour: pd.Timestamp, maintenant: pd.Timestamp) -> tuple[dict, dict, str]:
    funding, source_funding = lire_funding(lire, maintenant)
    oi, oi_max, d, n = lire_open_interest(octets, jour)
    source = f"{source_funding}, et Binance (archives publiques, BTCUSDT) : open interest du {_fr(d)}, maximum sur {n} jours"
    valeurs = {"funding_annualise": funding, "open_interest": oi, "open_interest_max": oi_max}
    return valeurs, {k: source for k in valeurs}, f"ok · funding {funding:.1%} par an · open interest à {oi / oi_max:.0%} de son maximum sur {n} jours"


# ------------------------------------------------------------------------------------------------------------------ l'ensemble

def _tenter(bilan: dict, signal: str, fonction, valeurs: dict, sources: dict) -> None:
    try:
        v, s, resume = fonction()
    except ErreurSource as e:
        bilan[signal] = f"indisponible : {e}"[:260]
    except Exception as e:  # noqa: BLE001  une réponse de forme imprévue ne doit jamais arrêter le calcul du jour
        bilan[signal] = f"indisponible : réponse inattendue ({type(e).__name__} : {e})"[:260]
    else:
        valeurs.update(v)
        sources.update(s)
        bilan[signal] = resume


def lire_hors_prix(lire, octets, jour: pd.Timestamp, maintenant: pd.Timestamp, btc: float, *, avertir=print, deja: HorsPrix | None = None) -> HorsPrix:
    """Un relevé des cinq signaux hors prix pour `jour` (le dernier jour clos). `lire(url, params)` rend du JSON, `octets(url)` un fichier.

    Chaque signal est lu à part : l'échec de l'un laisse les autres. Le bilan dit, pour chacun, ce qui a été lu ou pourquoi il manque.
    `deja` : la lecture déjà faite pour ce même jour. Ses signaux « ok » sont repris tels quels, sans interroger leur source ; ceux qui
    manquaient sont relus."""
    jour, maintenant = pd.Timestamp(jour), pd.Timestamp(maintenant)
    valeurs, sources, bilan, repris = {}, {}, {}, []
    lecteurs = {
        "sth": lambda: lire_cout_detenteurs(lire, jour),
        "mvrv": lambda: lire_prix_realise(lire, jour),
        "losses": lambda: lire_pertes_et_offre_en_profit(lire, jour),
        "basis": lambda: lire_basis(lire, maintenant, btc),
        "fund": lambda: lire_funding_et_open_interest(lire, octets, jour, maintenant),
    }
    for signal in SIGNAUX:
        if deja is not None and str(deja.bilan.get(signal, "")).startswith("ok"):
            valeurs.update({k: v for k, v in deja.valeurs.items() if k in CHAMPS[signal]})
            sources.update({k: v for k, v in deja.sources.items() if k in CHAMPS[signal]})
            bilan[signal] = deja.bilan[signal]
            repris.append(signal)
        else:
            _tenter(bilan, signal, lecteurs[signal], valeurs, sources)
            if bilan[signal].startswith("indisponible"):
                avertir(f"Avertissement : signal « {signal} » {bilan[signal]}. Il n'entre pas dans le calcul.")
    return HorsPrix(valeurs, sources, bilan, tuple(repris))


# ------------------------------------------------------------------------------------------------------------------ la lecture du jour, gardée

def lecture_en_texte(jour, lu_le, lecture: HorsPrix) -> str:
    """La lecture du jour sous forme de texte : un jour, des valeurs isolées et leur source. Aucune série."""
    jour, lu_le = pd.Timestamp(jour), pd.Timestamp(lu_le)
    doc = {"version": VERSION_LECTURE, "jour": f"{jour:%Y-%m-%d}", "lu_le": lu_le.tz_convert("UTC").strftime("%Y-%m-%dT%H:%MZ"),
           "valeurs": {k: float(v) for k, v in lecture.valeurs.items()}, "sources": dict(lecture.sources), "bilan": dict(lecture.bilan)}
    return json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def lecture_gardee(texte: str):
    """`(jour, lecture)` d'un texte écrit par `lecture_en_texte`, ou `None` s'il n'en est pas un ou ne se tient pas : on relit alors tout.

    Les signaux de la lecture rendue sont tous marqués `repris` : rien n'a été relu."""
    try:
        doc = json.loads(texte)
        if not isinstance(doc, dict) or doc.get("version") != VERSION_LECTURE:
            return None
        jour = pd.Timestamp(doc["jour"], tz="UTC")
        valeurs, sources, bilan = doc["valeurs"], doc["sources"], doc["bilan"]
        champs = {c for cs in CHAMPS.values() for c in cs}
        if not (isinstance(valeurs, dict) and isinstance(sources, dict) and isinstance(bilan, dict)) or set(bilan) != set(SIGNAUX):
            return None
        if not all(isinstance(v, str) for v in bilan.values()) or not all(isinstance(v, str) for v in sources.values()):
            return None
        if not set(valeurs) <= champs or not set(sources) <= champs:
            return None
        for v in valeurs.values():  # un nombre fini, jamais un booléen
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                return None
        for signal in SIGNAUX:  # un signal « ok » a tous ses champs, avec leur source
            if bilan[signal].startswith("ok") and not all(c in valeurs and c in sources for c in CHAMPS[signal]):
                return None
        return jour, HorsPrix({k: float(v) for k, v in valeurs.items()}, dict(sources), dict(bilan), SIGNAUX)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def lecture_depuis_texte(texte: str, jour) -> HorsPrix | None:
    """La lecture gardée pour `jour`, ou `None` si le texte n'en est pas une, date d'un autre jour ou ne se tient pas."""
    trouvee = lecture_gardee(texte)
    if trouvee is None or f"{trouvee[0]:%Y-%m-%d}" != f"{pd.Timestamp(jour):%Y-%m-%d}":
        return None
    return trouvee[1]
