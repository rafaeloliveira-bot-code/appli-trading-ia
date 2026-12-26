"""Sonde des sources possibles pour les signaux « Indisponibles » (outils/sonder_sources.py).

Elle tourne sur les serveurs de GitHub, pas ici : ces tests vérifient seulement qu'elle ne s'arrête jamais sur une panne, qu'elle ne dit
« OK » que pour des données de la bonne forme, et que le workflow la lance et garde son compte rendu.
"""
import io
import json
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "outils"))
import sonder_sources as sonde  # noqa: E402

MAINTENANT = datetime(2026, 12, 24, 9, 0, tzinfo=timezone.utc)


def _zip(nom: str, texte: str) -> bytes:
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w") as z:
        z.writestr(nom, texte)
    return tampon.getvalue()


def _json(objet) -> bytes:
    return json.dumps(objet).encode()


def hors_ligne(url, donnees=None):
    return 0, b"URLError : hors ligne"


def lancer(o, **kw):
    lignes = []
    code = sonde.main(o, MAINTENANT, lignes.append, **kw)
    return code, lignes


def lignes_sondes(lignes):
    return [x for x in lignes if x.startswith("[")]


def test_une_panne_de_reseau_n_arrete_aucune_sonde():
    code, lignes = lancer(hors_ligne)
    sondes = lignes_sondes(lignes)
    assert code == 0
    assert len(sondes) == len(sonde.sondes(hors_ligne, MAINTENANT)) >= 15
    assert all(x.startswith("[ÉCHEC]") for x in sondes)
    assert any("hors ligne" in x for x in sondes)  # la cause est dite, pas seulement « échec »


def test_une_source_qui_leve_une_exception_n_arrete_pas_les_autres():
    def casse(url, donnees=None):
        raise RuntimeError("panne inattendue")
    code, lignes = lancer(casse)
    sondes = lignes_sondes(lignes)
    assert code == 0 and len(sondes) >= 15
    assert all("forme inattendue : RuntimeError" in x for x in sondes)


def test_un_refus_http_est_rapporte_avec_son_code():
    def refuse(url, donnees=None):
        return (403, b"Forbidden") if "bybit" in url else hors_ligne(url)
    _, lignes = lancer(refuse)
    bybit = [x for x in lignes if "Bybit" in x]
    assert bybit and all("HTTP 403" in x and "Forbidden" in x for x in bybit)


def test_les_sondes_couvrent_les_cinq_signaux_et_nomment_leurs_sources():
    texte = "\n".join(lancer(hors_ligne)[1])
    for signal in ("fund", "basis", "mvrv, sth, losses"):
        assert f"] {signal} · " in texte
    for nom in ("Binance Vision", "OKX", "Kraken Futures", "Deribit", "Bybit", "Coin Metrics", "Yahoo Finance"):
        assert nom in texte


def test_le_delai_global_saute_les_sondes_restantes():
    _, lignes = lancer(hors_ligne, budget=-1.0)
    sondes = lignes_sondes(lignes)
    assert sondes and all(x.startswith("[SAUTÉ]") and "délai global" in x for x in sondes)


def _faux_serveur(url, donnees=None):
    """Des réponses de la forme que les sources publient (formes lues dans leurs documentations, à confirmer en vrai)."""
    if "amazonaws.com" in url:  # liste S3 : avant les archives, car le marqueur de la liste contient lui aussi un nom de fichier
        if "fundingRate" in url:
            cles = ["BTCUSDT-fundingRate-2020-01.zip", "BTCUSDT-fundingRate-2026-11.zip"]
            dossier = "data/futures/um/monthly/fundingRate/BTCUSDT/"
        else:
            cles = ["BTCUSDT-metrics-2022-01-01.zip", "BTCUSDT-metrics-2026-12-23.zip"]
            dossier = "data/futures/um/daily/metrics/BTCUSDT/"
        return 200, ("<ListBucketResult>" + "".join(f"<Key>{dossier}{c}</Key>" for c in cles) + "</ListBucketResult>").encode()
    if "BTCUSDT-metrics-" in url:
        return 200, _zip("m.csv", "create_time,symbol,sum_open_interest,sum_open_interest_value\n2026-12-23 00:05:00,BTCUSDT,85000.1,7400000000\n")
    if "BTCUSDT-fundingRate-" in url:
        return 200, _zip("f.csv", "calc_time,funding_interval_hours,last_funding_rate\n1767225600000,8,0.0001\n")
    if "okx.com/api/v5/public/funding-rate-history" in url:
        return 200, _json({"code": "0", "data": [{"fundingTime": "1766480400000", "fundingRate": "0.0001"}, {"fundingTime": "1700000000000", "fundingRate": "0.00005"}]})
    if "okx.com/api/v5/rubik" in url:
        return 200, _json({"code": "0", "data": [["1766448000000", "1.5e10", "2.0e10"], ["1700000000000", "9.0e9", "1.0e10"]]})
    if "kraken" in url and url.endswith("/v3/tickers"):
        return 200, _json({"result": "success", "tickers": [
            {"symbol": "PF_XBTUSD", "tag": "perpetual", "markPrice": 87000, "openInterest": 1234, "fundingRate": 0.00001},
            {"symbol": "FI_XBTUSD_270326", "tag": "quarter", "markPrice": 90000, "openInterest": 55},
            {"symbol": "PF_ETHUSD", "tag": "perpetual", "markPrice": 3000}]})
    if "kraken" in url and "historicalfundingrates" in url:
        return 200, _json({"rates": [{"timestamp": "2024-01-01T00:00:00.000Z", "fundingRate": 0.1}, {"timestamp": "2026-12-23T16:00:00.000Z", "fundingRate": 0.2}]})
    if "get_book_summary_by_currency" in url:
        return 200, _json({"result": [
            {"instrument_name": "BTC-PERPETUAL", "open_interest": 10, "mark_price": 87010, "estimated_delivery_price": 87000},
            {"instrument_name": "BTC-26MAR27", "open_interest": 5, "mark_price": 90000, "estimated_delivery_price": 87000},
            {"instrument_name": "BTC-25DEC26", "open_interest": 1, "mark_price": 87100, "estimated_delivery_price": 87000}]})
    if "get_funding_rate_history" in url:
        return 200, _json({"result": [{"timestamp": 1766000000000, "interest_8h": 0.00003}, {"timestamp": 1766480000000, "interest_8h": 0.00004}]})
    if "coinmetrics" in url and "catalog" in url:
        return 200, _json({"data": [{"asset": "btc", "metrics": [{"metric": "PriceUSD"}, {"metric": "CapMVRVCur"}, {"metric": "CapRealUSD"}, {"metric": "SplyCur"}]}]})
    if "coinmetrics" in url and "timeseries" in url:
        return 200, _json({"data": [{"asset": "btc", "time": "2026-12-23T00:00:00.000000000Z", "CapMVRVCur": "1.9", "CapRealUSD": "6.1e11", "PriceUSD": "87000", "SplyCur": "20000000"}]})
    if "bitcoin-data.com" in url and "realized-loss?startday=" in url:
        return 200, _json([{"d": "2026-12-22", "unixTs": 1797897600, "realizedLoss": -1.2e9}, {"d": "2026-12-23", "unixTs": 1797984000, "realizedLoss": -4.95e9}])
    if "bitcoin-data.com" in url and "sth-realized-price?startday=" in url:
        return 200, _json([{"d": "2026-12-17", "unixTs": "1797465600", "sthRealizedPrice": "58413.81"}])
    if "bitcoin-data.com" in url and "supply-profit?startday=" in url:
        return 200, _json({"data": "pas une liste de jours"})  # une forme que la sonde ne sait pas lire : jamais un OK
    return 404, b"introuvable"


def test_des_reponses_de_la_bonne_forme_donnent_des_ok_lisibles():
    _, lignes = lancer(_faux_serveur)
    texte = "\n".join(lignes)
    sondes = lignes_sondes(lignes)
    ok = [x for x in sondes if x.startswith("[OK")]
    assert len(ok) >= 12
    assert "sum_open_interest" in texte and "85000.1" in texte                        # Binance Vision : colonnes et dernière ligne
    assert "premier fichier : BTCUSDT-metrics-2022-01-01.zip" in texte                # liste S3 : début de l'historique
    assert "dernier : BTCUSDT-metrics-2026-12-23.zip" in texte
    assert "du 2023-11-14 au 2025-12-23" in texte                                      # OKX : bornes de l'historique, lues dans les horodatages
    assert "PF_XBTUSD" in texte and "FI_XBTUSD_270326" in texte and "PF_ETHUSD" not in texte
    assert "v4/historicalfundingrates : 2 relevés, du 2024-01-01 au 2026-12-23" in texte
    assert "CapMVRVCur" in texte and "mvrv, sth, losses" in texte
    # Les sondes que le faux serveur ne connaît pas restent des échecs dits comme tels, sans casser le reste.
    assert any(x.startswith("[ÉCHEC]") and "HTTP 404" in x for x in sondes)


def test_la_base_annualisee_est_calculee_depuis_l_indice_au_comptant():
    texte = sonde.deribit_futures(_faux_serveur, MAINTENANT)
    # BTC-26MAR27 : du 24/12/2026 09 h au 26/03/2027 08 h, il reste 91,96 jours : (90000 / 87000 − 1) × 365 / 91,96 ≈ 13,7 % par an.
    # Le perpétuel est signalé, pas calculé.
    assert "BTC-26MAR27 : marque 90000, indice 87000, base 13.7 %/an" in texte
    assert "BTC-PERPETUAL (perpétuel)" in texte
    # Le contrat qui échoit demain n'a pas de base annualisable : on ne divise pas par un reste de jours quasi nul.
    assert "BTC-25DEC26" not in texte


def test_une_forme_inattendue_n_est_jamais_prise_pour_un_ok():
    def autre_forme(url, donnees=None):
        return 200, _json({"surprise": True})
    _, lignes = lancer(autre_forme)
    sondes = lignes_sondes(lignes)
    assert sondes and not any(x.startswith("[OK") for x in sondes)


def test_le_workflow_lance_la_sonde_et_garde_son_compte_rendu():
    wf = yaml.safe_load((RACINE / ".github" / "workflows" / "verifier_sources.yml").read_text(encoding="utf-8"))
    declencheurs = wf.get(True) or wf.get("on")  # PyYAML lit `on:` comme le booléen True
    assert "outils/sonder_sources.py" in declencheurs["push"]["paths"]
    etapes = {e["name"]: e for e in wf["jobs"]["verifier"]["steps"] if "name" in e}
    sondage = etapes["Sondage des sources pour les signaux manquants"]
    assert sondage["if"] == "always()" and sondage["continue-on-error"] is True and sondage["timeout-minutes"] <= 15
    assert "python3 -u outils/sonder_sources.py" in sondage["run"] and "tee donnees/sondage_signaux.txt" in sondage["run"]
    garder = etapes["Garder le résultat dans le dépôt"]["run"]
    assert "donnees/sondage_signaux.txt" in garder
    noms = [e.get("name") for e in wf["jobs"]["verifier"]["steps"]]
    assert noms.index("Sondage des sources pour les signaux manquants") < noms.index("Garder le résultat dans le dépôt")
    assert wf["permissions"] == {"contents": "write", "pages": "read"}  # la sonde n'élargit aucun droit


def test_la_sonde_ne_lit_que_des_adresses_publiques_sans_cle():
    source = (RACINE / "outils" / "sonder_sources.py").read_text(encoding="utf-8")
    assert "urllib.request" in source and "requests" not in source
    for interdit in ("api_key", "apikey", "Authorization", "X-API-KEY", "os.environ", "GH_TOKEN", "secrets."):
        assert interdit.lower() not in source.lower(), interdit


@pytest.mark.parametrize("jour", ["2026-12-22", "2025-12-24"])
def test_les_adresses_des_archives_visent_le_bon_fichier(jour):
    vues = []

    def espion(url, donnees=None):
        vues.append(url)
        return 404, b""
    with pytest.raises(sonde.Echec):
        sonde.vision_metrics(espion, jour)
    assert vues == [f"https://data.binance.vision/data/futures/um/daily/metrics/BTCUSDT/BTCUSDT-metrics-{jour}.zip"]


def test_le_fournisseur_on_chain_n_est_plus_sonde_dans_le_sondage_quotidien():
    """Son offre gratuite est limitée à 15 requêtes par jour : le calcul quotidien en a besoin de 4, le sondage ne les use pas."""
    texte = "\n".join(lancer(_faux_serveur)[1])
    assert "bitcoin-data.com" not in texte


def test_l_historique_du_fournisseur_on_chain_se_lit_a_la_main():
    texte = sonde.bgeometrics_historique(_faux_serveur, "realized-loss", "2026-11-24", "2026-12-24")
    assert "2 jours, du 2026-12-22 au 2026-12-23" in texte and "realizedLoss" in texte and "limites : aucun en-tête de limite" in texte
    with pytest.raises(sonde.Echec, match="forme inattendue"):
        sonde.bgeometrics_historique(_faux_serveur, "supply-profit", "2026-12-14", "2026-12-24")  # le faux serveur répond une forme illisible


def test_les_limites_annoncees_par_le_serveur_sont_rapportees():
    sonde.DERNIERS_ENTETES.clear()
    sonde.DERNIERS_ENTETES.update({"x-ratelimit-remaining": "9", "x-ratelimit-limit": "10", "content-type": "application/json"})
    try:
        assert sonde.limites_annoncees() == "x-ratelimit-remaining=9, x-ratelimit-limit=10"
    finally:
        sonde.DERNIERS_ENTETES.clear()
