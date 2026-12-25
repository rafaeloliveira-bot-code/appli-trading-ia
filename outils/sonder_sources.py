#!/usr/bin/env python3
"""Sondage des sources possibles pour les cinq signaux « Indisponibles » : sth, mvrv, losses, fund, basis.

Ce qui répond depuis mon poste ne dit rien de ce qui répond depuis GitHub (Binance, par exemple, refuse les serveurs américains) :
le sondage est donc lancé par `.github/workflows/verifier_sources.yml` et son compte rendu est gardé dans `donnees/sondage_signaux.txt`.
Il ne lit que des API publiques, sans clé, n'enregistre rien dans le journal et ne change aucun calcul.

Bibliothèque standard seulement. Chaque sonde est isolée : une panne n'arrête pas les autres, et une sonde ne dit « OK » que si elle a
lu des données de la forme attendue, pas seulement reçu un code 200.
"""
from __future__ import annotations

import io
import json
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone

DELAI = 20.0
BUDGET = 540.0  # secondes : passé ce délai, les sondes restantes sont sautées et le compte rendu reste lisible
VISION = "https://data.binance.vision/data/futures/um"
S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
OKX = "https://www.okx.com/api/v5"
KRAKEN = "https://futures.kraken.com/derivatives/api"
DERIBIT = "https://www.deribit.com/api/v2/public"
BYBIT = "https://api.bybit.com/v5/market"
COINMETRICS = "https://community-api.coinmetrics.io/v4"
BGEOMETRICS = "https://bitcoin-data.com/v1"
MOIS = {m: i + 1 for i, m in enumerate(["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"])}


class Echec(Exception):
    """Une sonde qui n'a pas lu ce qu'elle cherchait."""


DERNIERS_ENTETES: dict = {}  # les en-têtes de la dernière réponse : certaines sources y disent leurs limites de requêtes


def ouvrir(url: str, donnees: bytes | None = None) -> tuple[int, bytes]:
    """GET (POST si `donnees`) → (code HTTP, corps). Une erreur HTTP rend son code ; une panne de réseau rend 0 et son texte."""
    requete = urllib.request.Request(url, data=donnees, headers={"User-Agent": "appli-trading-ia/1.0", "Accept": "*/*"})
    try:
        with urllib.request.urlopen(requete, timeout=DELAI) as r:
            DERNIERS_ENTETES.clear()
            DERNIERS_ENTETES.update({k.lower(): v for k, v in r.headers.items()})
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        DERNIERS_ENTETES.clear()
        DERNIERS_ENTETES.update({k.lower(): v for k, v in (e.headers or {}).items()})
        return e.code, (e.read() or b"")[:400]
    except Exception as e:  # noqa: BLE001
        DERNIERS_ENTETES.clear()
        return 0, f"{type(e).__name__} : {e}".encode()


def _lire(o, url: str) -> bytes:
    statut, corps = o(url)
    if statut != 200:
        raise Echec(f"HTTP {statut} {corps[:140].decode('utf-8', 'replace')}" if statut else corps.decode("utf-8", "replace")[:180])
    return corps


def _json(o, url: str):
    corps = _lire(o, url)
    try:
        return json.loads(corps.decode("utf-8"))
    except ValueError as e:
        raise Echec(f"réponse illisible ({e}) : {corps[:100]!r}") from e


def _jour(ms) -> str:
    return datetime.fromtimestamp(int(ms) / 1000, timezone.utc).strftime("%Y-%m-%d")


# --- Binance Vision : archives publiques de Binance (fichiers statiques, pas l'API qui refuse les États-Unis) -------------------------
def vision_metrics(o, jour: str) -> str:
    corps = _lire(o, f"{VISION}/daily/metrics/BTCUSDT/BTCUSDT-metrics-{jour}.zip")
    z = zipfile.ZipFile(io.BytesIO(corps))
    lignes = z.read(z.namelist()[0]).decode("utf-8").strip().splitlines()
    return f"{len(corps)} octets, {len(lignes) - 1} lignes ; colonnes : {lignes[0]} ; dernière ligne : {lignes[-1]}"


def vision_funding(o, mois: str) -> str:
    corps = _lire(o, f"{VISION}/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-{mois}.zip")
    z = zipfile.ZipFile(io.BytesIO(corps))
    lignes = z.read(z.namelist()[0]).decode("utf-8").strip().splitlines()
    return f"{len(lignes) - 1} relevés ; colonnes : {lignes[0]} ; dernière ligne : {lignes[-1]}"


def _cles(o, prefixe: str, marqueur: str = "", n: int = 40) -> list[str]:
    url = f"{S3}?delimiter=/&prefix={prefixe}&max-keys={n}" + (f"&marker={marqueur}" if marqueur else "")
    return re.findall(r"<Key>([^<]+)</Key>", _lire(o, url).decode("utf-8", "replace"))


def vision_listage(o, prefixe: str, marqueur: str) -> str:
    premieres = [k for k in _cles(o, prefixe, n=2) if not k.endswith("CHECKSUM")]
    apres = [k for k in _cles(o, prefixe, marqueur, n=60) if not k.endswith("CHECKSUM")]
    if not premieres or not apres:
        raise Echec("aucun fichier listé")
    return f"premier fichier : {premieres[0].rsplit('/', 1)[-1]} ; dernier : {apres[-1].rsplit('/', 1)[-1]}"


# --- Bourses de dérivés ---------------------------------------------------------------------------------------------------------------
def okx_funding(o) -> str:
    d = _json(o, f"{OKX}/public/funding-rate-history?instId=BTC-USDT-SWAP&limit=100")
    if d.get("code") != "0" or not d.get("data"):
        raise Echec(str(d)[:180])
    r = d["data"]
    return f"{len(r)} relevés, du {_jour(r[-1]['fundingTime'])} au {_jour(r[0]['fundingTime'])} ; dernier taux : {r[0]['fundingRate']}"


def okx_oi(o, chemin: str) -> str:
    d = _json(o, f"{OKX}/rubik/stat/contracts/{chemin}")
    if d.get("code") != "0" or not d.get("data"):
        raise Echec(str(d)[:180])
    r = d["data"]
    return f"{len(r)} jours, du {_jour(r[-1][0])} au {_jour(r[0][0])} ; dernier : {r[0][1:]}"


def kraken_tickers(o) -> str:
    d = _json(o, f"{KRAKEN}/v3/tickers")
    t = d.get("tickers")
    if not t:
        raise Echec(str(d)[:180])
    btc = [x for x in t if str(x.get("symbol", "")).upper().startswith(("PF_XBTUSD", "FI_XBTUSD"))]
    if not btc:
        raise Echec(f"{len(t)} contrats, aucun bitcoin")
    lignes = [f"{x['symbol']} ({x.get('tag')}) cours {x.get('markPrice')}, OI {x.get('openInterest')}, funding {x.get('fundingRate')}" for x in btc]
    return f"{len(t)} contrats ; " + " | ".join(lignes)


def kraken_funding(o) -> str:
    """Deux chemins ont existé pour cet historique : on essaie le récent puis l'ancien, et on dit lequel répond."""
    refus = []
    for chemin in ("v4/historicalfundingrates", "v3/historical-funding-rates"):
        try:
            d = _json(o, f"{KRAKEN}/{chemin}?symbol=PF_XBTUSD")
        except Echec as e:
            refus.append(f"{chemin} : {e}")
            continue
        r = d.get("rates")
        if r:
            return f"{chemin} : {len(r)} relevés, du {str(r[0].get('timestamp'))[:10]} au {str(r[-1].get('timestamp'))[:10]}"
        refus.append(f"{chemin} : {str(d)[:100]}")
    raise Echec(" | ".join(refus))


def deribit_futures(o, maintenant: datetime) -> str:
    d = _json(o, f"{DERIBIT}/get_book_summary_by_currency?currency=BTC&kind=future")
    res = d.get("result")
    if not res:
        raise Echec(str(d)[:180])
    lignes = []
    for x in sorted(res, key=lambda x: x["instrument_name"]):
        m = re.search(r"-(\d{1,2})([A-Z]{3})(\d{2})$", x["instrument_name"])
        if not m:
            lignes.append(f"{x['instrument_name']} (perpétuel) OI {x.get('open_interest')}")
            continue
        echeance = datetime(2000 + int(m.group(3)), MOIS[m.group(2)], int(m.group(1)), 8, tzinfo=timezone.utc)
        jours = (echeance - maintenant).total_seconds() / 86400
        sous = x.get("estimated_delivery_price") or x.get("underlying_price")  # l'indice au comptant d'abord
        if jours > 1 and sous:
            lignes.append(f"{x['instrument_name']} : marque {x['mark_price']}, indice {sous}, base {100 * (x['mark_price'] / sous - 1) * 365 / jours:.1f} %/an")
    if not lignes:
        raise Echec("aucun future daté lisible")
    return " ; ".join(lignes)


def deribit_funding(o, maintenant: datetime) -> str:
    fin = int(maintenant.timestamp() * 1000)
    debut = fin - 30 * 86_400_000
    d = _json(o, f"{DERIBIT}/get_funding_rate_history?instrument_name=BTC-PERPETUAL&start_timestamp={debut}&end_timestamp={fin}")
    r = d.get("result")
    if not r:
        raise Echec(str(d)[:180])
    return f"{len(r)} relevés sur 30 jours, du {_jour(r[0]['timestamp'])} au {_jour(r[-1]['timestamp'])} ; dernier : {r[-1].get('interest_8h')}"


def bybit(o, chemin: str) -> str:
    d = _json(o, f"{BYBIT}/{chemin}")
    if d.get("retCode") != 0:
        raise Echec(str(d)[:180])
    r = d["result"]["list"]
    return f"{len(r)} relevés ; premier : {r[0]}"


# --- On-chain ---------------------------------------------------------------------------------------------------------------------------
def coinmetrics_catalogue(o) -> str:
    d = _json(o, f"{COINMETRICS}/catalog/asset-metrics?assets=btc")
    data = d.get("data") or []
    noms = [x["metric"] for x in data] if data and "metric" in data[0] else [m["metric"] for m in (data[0].get("metrics", []) if data else [])]
    if not noms:
        raise Echec(str(d)[:180])
    liees = [n for n in noms if re.search(r"MVRV|Real|Prof|Loss|SOPR|Age|Cost", n, re.I)]
    return f"{len(noms)} métriques en accès libre ; liées au prix réalisé, au profit ou à la perte : {', '.join(liees[:40]) or 'aucune'}"


def coinmetrics_series(o, maintenant: datetime) -> str:
    debut = (maintenant - timedelta(days=6)).strftime("%Y-%m-%d")
    d = _json(o, f"{COINMETRICS}/timeseries/asset-metrics?assets=btc&metrics=CapMVRVCur,CapRealUSD,PriceUSD,SplyCur&frequency=1d&start_time={debut}")
    r = d.get("data")
    if not r:
        raise Echec(str(d)[:180])
    return f"{len(r)} jours, dernier : {json.dumps(r[-1], ensure_ascii=False)}"


CHAMPS_DE_DATE = {"d", "date", "day", "unixts", "time", "timestamp", "t"}


def _nombre(v) -> bool:
    if isinstance(v, bool):
        return False
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False


def bgeometrics(o, chemin: str) -> str:
    """Un JSON avec au moins une vraie valeur chiffrée (hors champs de date) : un 200 vide ou une page d'erreur ne passe pas pour un OK."""
    d = _json(o, f"{BGEOMETRICS}/{chemin}")
    ligne = d[-1] if isinstance(d, list) and d else d
    if not isinstance(ligne, dict):
        raise Echec(f"forme inattendue : {str(d)[:120]}")
    if not any(_nombre(v) for k, v in ligne.items() if k.lower() not in CHAMPS_DE_DATE):
        raise Echec(f"aucune valeur chiffrée : {json.dumps(ligne, ensure_ascii=False)[:160]}")
    return json.dumps(ligne, ensure_ascii=False)[:220]


def limites_annoncees() -> str:
    """Les en-têtes de la dernière réponse qui parlent de limite, de quota ou d'attente."""
    cles = [k for k in DERNIERS_ENTETES if re.search(r"limit|remaining|reset|retry|quota", k)]
    return ", ".join(f"{k}={DERNIERS_ENTETES[k]}" for k in cles) or "aucun en-tête de limite"


def bgeometrics_historique(o, chemin: str, debut: str, fin: str) -> str:
    """Une série par jour entre deux dates : combien de jours, lesquels, quelle forme, et les limites dites par le serveur."""
    d = _json(o, f"{BGEOMETRICS}/{chemin}?startday={debut}&endday={fin}")
    lignes = d if isinstance(d, list) else (d.get("data") if isinstance(d, dict) else None)
    if not lignes or not isinstance(lignes[0], dict):
        raise Echec(f"forme inattendue : {str(d)[:160]}")
    return (f"{len(lignes)} jours, du {lignes[0].get('d')} au {lignes[-1].get('d')} ; première : {json.dumps(lignes[0], ensure_ascii=False)[:140]} ; "
            f"dernière : {json.dumps(lignes[-1], ensure_ascii=False)[:140]} ; limites : {limites_annoncees()}")


def yahoo_cme(o) -> str:
    d = _json(o, "https://query1.finance.yahoo.com/v8/finance/chart/BTC=F?range=5d&interval=1d")
    meta = d["chart"]["result"][0]["meta"]
    return f"{meta.get('symbol')} cours {meta.get('regularMarketPrice')} ({meta.get('exchangeName')})"


def sondes(o, maintenant: datetime):
    """(signal, source, fonction sans argument). L'ordre est celui du compte rendu."""
    j = lambda n: (maintenant - timedelta(days=n)).strftime("%Y-%m-%d")  # noqa: E731
    mois_dernier = (maintenant.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    return [
        ("fund", "Binance Vision · metrics (open interest) d'hier", lambda: vision_metrics(o, j(1))),
        ("fund", "Binance Vision · metrics d'il y a 3 jours", lambda: vision_metrics(o, j(3))),
        ("fund", "Binance Vision · metrics d'il y a un an", lambda: vision_metrics(o, j(365))),
        ("fund", "Binance Vision · liste des metrics",
         lambda: vision_listage(o, "data/futures/um/daily/metrics/BTCUSDT/", f"data/futures/um/daily/metrics/BTCUSDT/BTCUSDT-metrics-{j(12)}.zip")),
        ("fund", "Binance Vision · funding du mois dernier", lambda: vision_funding(o, mois_dernier)),
        ("fund", "Binance Vision · liste des funding",
         lambda: vision_listage(o, "data/futures/um/monthly/fundingRate/BTCUSDT/", f"data/futures/um/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-{j(200)[:7]}.zip")),
        ("fund", "OKX · historique du funding BTC", lambda: okx_funding(o)),
        ("fund", "OKX · open interest et volume (rubik)", lambda: okx_oi(o, "open-interest-volume?ccy=BTC&period=1D")),
        ("fund", "OKX · historique de l'open interest", lambda: okx_oi(o, "open-interest-history?instId=BTC-USDT-SWAP&period=1D")),
        ("fund", "Kraken Futures · cours, open interest et funding", lambda: kraken_tickers(o)),
        ("fund", "Kraken Futures · historique du funding", lambda: kraken_funding(o)),
        ("fund", "Deribit · historique du funding BTC", lambda: deribit_funding(o, maintenant)),
        ("fund", "Bybit · open interest", lambda: bybit(o, "open-interest?category=linear&symbol=BTCUSDT&intervalTime=1d&limit=200")),
        ("fund", "Bybit · historique du funding", lambda: bybit(o, "funding/history?category=linear&symbol=BTCUSDT&limit=200")),
        ("basis", "Deribit · futures datés, base annualisée", lambda: deribit_futures(o, maintenant)),
        ("basis", "Kraken Futures · futures à échéance fixe", lambda: kraken_tickers(o)),
        ("basis", "Yahoo Finance · futures bitcoin du CME (BTC=F)", lambda: yahoo_cme(o)),
        ("mvrv, sth, losses", "Coin Metrics (accès libre) · liste des métriques bitcoin", lambda: coinmetrics_catalogue(o)),
        ("mvrv, sth, losses", "Coin Metrics (accès libre) · MVRV, prix réalisé, prix, offre", lambda: coinmetrics_series(o, maintenant)),
        # Les lectures « last » de ce fournisseur ont répondu au premier sondage (24 décembre) : on ne les redemande pas, la limite est de
        # 15 requêtes par jour. Reste à connaître la forme de l'historique, dont le seuil de capitulation a besoin, et les limites dites.
        ("mvrv, sth, losses", "bitcoin-data.com · pertes réalisées, historique de 30 jours", lambda: bgeometrics_historique(o, "realized-loss", j(30), j(0))),
        ("mvrv, sth, losses", "bitcoin-data.com · coût des détenteurs récents, 10 jours", lambda: bgeometrics_historique(o, "sth-realized-price", j(10), j(0))),
        ("mvrv, sth, losses", "bitcoin-data.com · offre en profit, 10 jours", lambda: bgeometrics_historique(o, "supply-profit", j(10), j(0))),
    ]


def main(o=ouvrir, maintenant: datetime | None = None, ecrire=print, budget: float = BUDGET) -> int:
    maintenant = maintenant or datetime.now(timezone.utc)
    ecrire(f"Sondage du {maintenant:%Y-%m-%d à %H:%M} UTC : ce qui répond depuis les serveurs de GitHub, pour les signaux « Indisponibles ».")
    ecrire("Rien n'est enregistré dans le journal et aucun calcul ne change.")
    ecrire("")
    depart = time.monotonic()
    for signal, nom, sonde in sondes(o, maintenant):
        if time.monotonic() - depart > budget:
            ecrire(f"[SAUTÉ] {signal} · {nom} : délai global dépassé")
            continue
        debut = time.monotonic()
        try:
            etat, texte = "OK   ", sonde()
        except Echec as e:
            etat, texte = "ÉCHEC", str(e)
        except Exception as e:  # noqa: BLE001  une forme inattendue ne doit jamais arrêter le sondage
            etat, texte = "ÉCHEC", f"forme inattendue : {type(e).__name__} : {e}"
        ecrire(f"[{etat}] {signal} · {nom} ({time.monotonic() - debut:.1f} s) : {texte[:420]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
