"""Calcul quotidien sur données réelles : source des prix, indice Fear & Greed, passage complet, contrôle des sources, fichiers GitHub.

Aucun réseau : `FauxCoinbase` (tests/faux_coinbase.py) joue les API avec les bougies d'un marché fictif. Ces tests prouvent la logique de ce
côté-ci. Ils ne disent pas que les vraies API répondent de cette façon : la page de Coinbase ne précise ni le format des dates ni l'ordre des
bougies, et rien n'a été essayé contre le vrai service.
"""
import json
import re
import shutil
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(RACINE / "outils"))

from faux_coinbase import FauxCoinbase  # noqa: E402
from test_hebergement import Hebergeur, _navigateur_disponible  # noqa: E402

from appli import mise_a_jour  # noqa: E402
from appli.config import SYMBOLES  # noqa: E402
from appli.donnees import reel  # noqa: E402
from appli.donnees.marche import UNE_HEURE  # noqa: E402
from appli.donnees.reel import (COINBASE, FEAR_GREED, KUCOIN, ErreurSource, FournisseurReel, HistoriqueInsuffisant, ProduitIntrouvable,  # noqa: E402
                                bougies_coinbase, fear_greed, marche_reel)
from appli.journal import Journal  # noqa: E402
from appli.mise_a_jour import JournalAltere, executer, verifier_sources  # noqa: E402

MAINTENANT = pd.Timestamp("2026-06-15T10:30:00Z")
DEBUT = pd.Timestamp("2025-03-12T00:00:00Z")  # 460 jours avant 10:00, à minuit
FIN = pd.Timestamp("2026-06-15T10:00:00Z")


def rapide(_secondes):
    """Remplace l'attente entre deux requêtes."""


@pytest.fixture(scope="module")
def marche(simulation):
    m = simulation.marche
    assert m.idx[0] < DEBUT and m.idx[-1] > FIN
    return m


# -------------------------------------------------------------------------------------------------------------- les bougies

def test_les_bougies_arrivent_par_lots_de_300_sans_trou(marche):
    faux = FauxCoinbase(marche)
    df = bougies_coinbase("ETH-USD", DEBUT, FIN, faux, dormir=rapide)
    n = int((FIN - DEBUT) / UNE_HEURE)
    assert len(df) == n and df.index[0] == DEBUT and df.index[-1] == FIN - UNE_HEURE and df.attrs["manquantes"] == 0
    a, k = marche.idx.searchsorted(DEBUT), marche.col("ETH")
    assert np.allclose(df["c"], marche.c[a:a + n, k]) and np.allclose(df["v"] * df["c"], marche.v[a:a + n, k])
    demandes = [p for u, p in faux.appels if u.endswith("/candles")]
    assert 30 < len(demandes) < 60 and all(p["granularity"] == 3600 for p in demandes)


def test_aucun_trou_que_la_fin_soit_comprise_ou_non(marche):
    comprise = bougies_coinbase("BTC-USD", DEBUT, FIN, FauxCoinbase(marche, fin_incluse=True), dormir=rapide)
    exclue = bougies_coinbase("BTC-USD", DEBUT, FIN, FauxCoinbase(marche, fin_incluse=False), dormir=rapide)
    pd.testing.assert_frame_equal(comprise, exclue)
    assert exclue.attrs["manquantes"] == 0


def test_une_heure_sans_echange_devient_une_bougie_plate(marche):
    h1 = pd.Timestamp("2025-08-01T05:00:00Z")
    faux = FauxCoinbase(marche, trous=[DEBUT, h1, h1 + UNE_HEURE])
    df = bougies_coinbase("SOL-USD", DEBUT, FIN, faux, dormir=rapide)
    assert df.attrs["manquantes"] == 3 and len(df) == int((FIN - DEBUT) / UNE_HEURE)
    precedent = df.loc[h1 - UNE_HEURE, "c"]
    for t in (h1, h1 + UNE_HEURE):
        assert (df.loc[t, ["o", "h", "l", "c"]] == precedent).all() and df.loc[t, "v"] == 0
    assert (df.loc[DEBUT, ["o", "h", "l", "c"]] == df.loc[DEBUT + UNE_HEURE, "c"]).all()  # début manquant : première clôture connue


def test_les_sources_defaillantes_arretent_le_calcul(marche):
    with pytest.raises(ProduitIntrouvable):
        bougies_coinbase("BNB-USD", DEBUT, FIN, FauxCoinbase(marche, absents=["BNB"]), dormir=rapide)
    with pytest.raises(HistoriqueInsuffisant, match="premier relevé"):
        bougies_coinbase("BTC-USD", DEBUT, FIN, FauxCoinbase(marche, debut_tardif={"BTC": DEBUT + pd.Timedelta(days=10)}), dormir=rapide)
    with pytest.raises(HistoriqueInsuffisant, match="trop ancienne"):
        bougies_coinbase("BTC-USD", DEBUT, FIN, FauxCoinbase(marche, fin_ancienne=FIN - pd.Timedelta(hours=20)), dormir=rapide)
    with pytest.raises(ErreurSource, match="nuls"):
        bougies_coinbase("BTC-USD", DEBUT, DEBUT + pd.Timedelta(hours=100), lambda u, p=None: [[int(DEBUT.timestamp()), 0.0, 1.0, 1.0, 0.0, 1.0]],
                         dormir=rapide)
    with pytest.raises(ErreurSource, match="illisible"):
        bougies_coinbase("BTC-USD", DEBUT, DEBUT + pd.Timedelta(hours=10), lambda u, p=None: [["x"]], dormir=rapide)
    with pytest.raises(ProduitIntrouvable, match="NotFound"):
        bougies_coinbase("BTC-USD", DEBUT, DEBUT + pd.Timedelta(hours=10), lambda u, p=None: {"message": "NotFound"}, dormir=rapide)


def test_le_marche_reel_a_les_20_actifs_et_des_jours_complets(marche):
    m = marche_reel(DEBUT, FIN, FauxCoinbase(marche, maintenant=MAINTENANT), dormir=rapide)
    assert m.symboles == list(SYMBOLES) and len(m.symboles) == 20 and m.source == reel.SOURCE_MARCHE and m.fin == FIN
    dernier = pd.Timestamp("2026-06-14", tz="UTC")  # le 15 juin n'a que 10 bougies : il n'est pas encore un jour
    assert m.j_c.index[-1] == dernier and m.j_c.index[0] == DEBUT
    assert np.allclose(m.j_c.loc[dernier], marche.j_c.loc[dernier])
    assert set(m.manquantes) == set(SYMBOLES) and sum(m.manquantes.values()) == 0


# ------------------------------------------------------------------------------------------------------- Fear & Greed et relevé

def test_le_fournisseur_reel_ne_donne_que_le_prix_et_fear_greed(marche):
    faux = FauxCoinbase(marche, maintenant=MAINTENANT)
    m = marche_reel(DEBUT, FIN, faux, dormir=rapide)
    f = FournisseurReel(m, fear_greed(faux))
    jour = pd.Timestamp("2026-06-14", tz="UTC")
    r = f.releve(jour)
    assert r.btc == pytest.approx(float(m.j_c["BTC"][jour])) and r.fear_greed == FauxCoinbase.valeur_fear_greed(jour)
    assert r.sources == {"fear_greed": "alternative.me"}
    for champ in ("sth_cout", "prix_realise", "pertes_realisees_7j", "pertes_seuil", "part_offre_profit", "funding_annualise", "open_interest",
                  "open_interest_max", "basis_annualise"):
        assert getattr(r, champ) is None, champ  # absent : le signal sera « Indisponible », rien n'est inventé
    ancien = f.releve(m.j_c.index[0])  # hors des 60 jours demandés à l'indice
    assert ancien.fear_greed is None and ancien.sources == {}


def test_fear_greed_refuse_une_reponse_inattendue():
    with pytest.raises(ErreurSource, match="inattendue"):
        fear_greed(lambda u, p=None: {"data": [{"value": "abc", "timestamp": "1"}]})
    with pytest.raises(ErreurSource, match="inattendue"):
        fear_greed(lambda u, p=None: {"pas_de_data": 1})
    with pytest.raises(ErreurSource, match="aucune valeur"):
        fear_greed(lambda u, p=None: {"data": []})


def test_lire_http_reessaie_apres_une_limite_de_debit_et_s_arrete_sur_une_region_refusee(monkeypatch):
    import urllib.error

    class Reponse:
        def __init__(self, corps):
            self.corps = corps

        def read(self):
            return self.corps

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    reponses = []

    def faux_urlopen(requete, timeout=None):
        r = reponses.pop(0)
        if isinstance(r, Exception):
            raise r
        return Reponse(r)

    monkeypatch.setattr(reel.urllib.request, "urlopen", faux_urlopen)
    monkeypatch.setattr(reel.time, "sleep", lambda s: None)
    erreur = lambda code: urllib.error.HTTPError("https://exemple.test/x", code, "x", {}, None)  # noqa: E731
    reponses[:] = [erreur(429), erreur(503), b'{"ok": 1}']
    assert reel.lire_http("https://exemple.test/x", {"a": 1}) == {"ok": 1} and not reponses
    reponses[:] = [erreur(451), b"{}"]
    with pytest.raises(ErreurSource, match="451"):
        reel.lire_http("https://exemple.test/x")
    assert len(reponses) == 1, "une région refusée ne se réessaie pas"
    reponses[:] = [erreur(404)]
    with pytest.raises(ProduitIntrouvable):
        reel.lire_http("https://exemple.test/x")
    reponses[:] = [erreur(500)] * 3
    with pytest.raises(ErreurSource, match="après 3 essais"):
        reel.lire_http("https://exemple.test/x", essais=3)


# ------------------------------------------------------------------------------------------------------------- un passage

def _empreintes(db):
    with sqlite3.connect(db) as c:
        return [r[0] for r in c.execute("SELECT empreinte FROM registre ORDER BY rowid")]


def test_le_passage_quotidien_donne_un_site_qui_se_prepare(marche, tmp_path):
    """Calcul puis préparation de la page, comme le fait le workflow : l'instantané du mode réel doit donner un site complet."""
    from preparer_hebergement import preparer
    faux = FauxCoinbase(marche, maintenant=MAINTENANT)
    db, js = str(tmp_path / "donnees" / "journal.db"), str(tmp_path / "instantane.json")
    executer(db, js, maintenant=MAINTENANT, lire=faux, dormir=rapide, avertir=lambda *a: None)
    site = tmp_path / "dist" / "site"
    preparer(Path(js), site)
    assert (site / "index.html").exists() and (site / "_headers").exists()
    publie = list(site.rglob("instantane.json"))
    assert publie and json.loads(publie[0].read_text(encoding="utf-8"))["meta"]["mode"] == "direct"


def test_un_passage_complet_puis_un_rattrapage(marche, tmp_path):
    faux = FauxCoinbase(marche, maintenant=MAINTENANT)
    db, js = str(tmp_path / "donnees" / "journal.db"), str(tmp_path / "instantane.json")
    r1 = executer(db, js, maintenant=MAINTENANT, lire=faux, dormir=rapide, avertir=lambda *a: None)
    assert (r1["calculs_faits"], r1["calculs"], r1["ecrit"], r1["fear_greed"]) == (1, 1, True, True)
    assert r1["dernier_calcul"] == "2026-06-15T07:00:00Z"  # 09:00 à Paris
    doc = json.loads(Path(js).read_text(encoding="utf-8"))
    meta = doc["meta"]
    assert (meta["mode"], meta["donnees"], meta["version_regle"], meta["source_marche"]) == ("direct", "reelles", "v1.1-gratuit", reel.SOURCE_MARCHE)
    assert meta["jour_courant"] == "2026-06-15" and "Prix réels" in meta["textes"]["donnees_note"] and "alternative.me" in meta["textes"]["donnees_note"]
    etats = {x["id"]: x["etat"] for x in doc["signaux_actifs"]["BTC"]["lectures"]}
    assert [i for i, e in etats.items() if e == "Indisponible"] == ["sth", "mvrv", "losses", "fund", "basis"]
    assert etats["fear"] != "Indisponible" and etats["trend"] != "Indisponible"
    apres_1 = _empreintes(db)

    # même heure : rien de nouveau, la chaîne ne bouge pas
    r2 = executer(db, js, maintenant=MAINTENANT + pd.Timedelta(minutes=20), lire=faux, dormir=rapide, avertir=lambda *a: None)
    assert r2["calculs_faits"] == 0 and _empreintes(db) == apres_1

    # trois jours plus tard : trois calculs rattrapés, les anciennes lignes sont inchangées
    plus_tard = MAINTENANT + pd.Timedelta(days=3)
    faux.maintenant = plus_tard
    r3 = executer(db, js, maintenant=plus_tard, lire=faux, dormir=rapide, avertir=lambda *a: None)
    assert (r3["calculs_faits"], r3["calculs"]) == (3, 4)
    apres_3 = _empreintes(db)
    assert apres_3[:len(apres_1)] == apres_1 and len(apres_3) > len(apres_1)
    assert Journal(db).verifier()[0] is True
    assert json.loads(Path(js).read_text(encoding="utf-8"))["meta"]["jour_courant"] == "2026-06-18"


def test_avant_09h_a_paris_il_n_y_a_pas_encore_de_calcul(marche, tmp_path):
    db, js = str(tmp_path / "journal.db"), tmp_path / "instantane.json"
    r = executer(db, str(js), maintenant="2026-06-15T05:30:00Z", lire=FauxCoinbase(marche, maintenant="2026-06-15T05:30:00Z"), dormir=rapide)
    assert r["calculs_faits"] == 0 and r["ecrit"] is False and not js.exists()


def test_sans_fear_greed_le_calcul_continue_et_le_signal_manque(marche, tmp_path):
    messages = []
    js = tmp_path / "instantane.json"
    r = executer(str(tmp_path / "journal.db"), str(js), maintenant=MAINTENANT, lire=FauxCoinbase(marche, maintenant=MAINTENANT, sans_fear_greed=True),
                 dormir=rapide, avertir=messages.append)
    assert r["calculs_faits"] == 1 and r["fear_greed"] is False and "Fear & Greed indisponible" in messages[0]
    etats = {x["id"]: x["etat"] for x in json.loads(js.read_text(encoding="utf-8"))["signaux_actifs"]["BTC"]["lectures"]}
    assert etats["fear"] == "Indisponible"


def test_sans_les_prix_rien_n_est_calcule_ni_publie(marche, tmp_path):
    db, js = tmp_path / "journal.db", tmp_path / "instantane.json"
    with pytest.raises(ProduitIntrouvable):
        executer(str(db), str(js), maintenant=MAINTENANT, lire=FauxCoinbase(marche, maintenant=MAINTENANT, absents=["APT"]), dormir=rapide)
    assert not js.exists() and not db.exists()


def test_les_codes_de_sortie(monkeypatch, capsys):
    def leve(erreur):
        def f(*a, **k):
            raise erreur
        return f

    monkeypatch.setattr(mise_a_jour, "executer", leve(JournalAltere("journal altéré : x")))
    assert mise_a_jour.main(["--db", ":memory:"]) == 3
    monkeypatch.setattr(mise_a_jour, "executer", leve(ErreurSource("Coinbase : HTTP 451")))
    assert mise_a_jour.main(["--db", ":memory:"]) == 1
    erreurs = capsys.readouterr().err
    assert "ARRÊT" in erreurs and "ÉCHEC" in erreurs and "451" in erreurs


# --------------------------------------------------------------------------------------------------------- contrôle des sources

def _lire_sources(*, manque_sur_coinbase=(), fear_greed_ok=True, courts=None):
    courts = courts or {}  # actif -> premier jour que Coinbase en donne (« 2025-10-01 »)
    jour = int(pd.Timestamp("2026-06-15", tz="UTC").timestamp())

    def lire(url, params=None):
        if url == f"{COINBASE}/products":
            return [{"base_currency": s, "quote_currency": "USD", "status": "online"} for s in SYMBOLES if s not in manque_sur_coinbase]
        if url == KUCOIN:
            debut, fin = pd.Timestamp(int(params["startAt"]), unit="s", tz="UTC"), pd.Timestamp(int(params["endAt"]), unit="s", tz="UTC")
            premier = pd.Timestamp(courts[params["symbol"].split("-")[0]], tz="UTC") if params["symbol"].split("-")[0] in courts else debut
            return {"code": "200000", "data": [[str(int(premier.timestamp())), "1.5", "1.8", "2.0", "1.0", "3.0", "5.4"]]
                    if debut <= premier < fin else []}
        if "/candles" in url:
            debut, fin = pd.Timestamp(params["start"]), pd.Timestamp(params["end"])
            symbole = url.split("/products/")[1].split("-")[0]
            premier = pd.Timestamp(courts[symbole], tz="UTC") if symbole in courts else debut
            return [[int(premier.timestamp()), 1.0, 2.0, 1.5, 1.8, 3.0]] if debut <= premier < fin else []
        if url == FEAR_GREED:
            if not fear_greed_ok:
                raise ErreurSource(f"{url} : HTTP 503 après 5 essais")
            return {"data": [{"value": "23", "timestamp": str(jour)}]}
        if "kraken" in url:
            return {"result": {"XXBTZUSD": {"wsname": "XBT/USD"}, "TRXUSD": {"wsname": "TRX/USD"}, "ETHUSD": {"wsname": "ETH/USD"}}}
        if "bitstamp" in url:
            return [{"name": "BTC/USD", "trading": "Enabled"}]
        if "okx" in url:
            return {"data": [{"baseCcy": s, "quoteCcy": "USDT", "state": "live"} for s in SYMBOLES]}
        if "kucoin" in url:
            return {"data": [{"baseCurrency": s, "quoteCurrency": "USDT", "enableTrading": True} for s in ("BNB", "TRX")]}
        if "binance" in url:
            raise ErreurSource(f"{url} : HTTP 451")
        raise AssertionError(url)

    return lire


def test_le_controle_des_sources_dit_ce_qui_manque(tmp_path, monkeypatch):
    resume = tmp_path / "resume.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(resume))
    sortie = []
    code = verifier_sources(_lire_sources(manque_sur_coinbase=("BNB", "APT")), maintenant=MAINTENANT, ecrire=sortie.append, dormir=rapide)
    texte = sortie[0]
    assert code == 1 and "| APT | non | non | non | oui | non | inaccessible | — |" in texte
    assert "| TRX | oui | oui | non | oui | oui | inaccessible | ok |" in texte  # TRX : la source est KuCoin, et il y est
    assert "Prix : Coinbase Exchange, sauf TRX : KuCoin en USDT." in texte
    assert "| BTC | oui | oui | oui | oui | non | inaccessible | ok |" in texte
    assert "Binance : inaccessible depuis cette machine" in texte and "HTTP 451" in texte
    assert "À régler avant le premier calcul : BNB, APT." in texte and "Fear & Greed (alternative.me) : répond (dernière valeur : 23" in texte
    assert resume.read_text(encoding="utf-8").strip() == texte.strip()  # lisible sur la page du résultat de GitHub


def test_le_controle_est_vert_quand_coinbase_suffit(monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    sortie = []
    assert verifier_sources(_lire_sources(), maintenant=MAINTENANT, ecrire=sortie.append, dormir=rapide) == 0
    assert "Les sources suffisent pour les 20 actifs." in sortie[0]
    sortie.clear()
    assert verifier_sources(_lire_sources(fear_greed_ok=False), maintenant=MAINTENANT, ecrire=sortie.append, dormir=rapide) == 1
    assert "À régler avant le premier calcul : Fear & Greed." in sortie[0] and "ne répond pas" in sortie[0]


def test_le_controle_dit_depuis_quand_coinbase_donne_un_actif_trop_recent(monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    sortie = []
    code = verifier_sources(_lire_sources(courts={"BNB": "2025-10-01", "APT": "2026-05-20"}), maintenant=MAINTENANT, ecrire=sortie.append,
                            dormir=rapide)
    texte = sortie[0]
    assert code == 1 and "| BNB | oui | non | non | oui | oui | inaccessible | COURT : depuis le 2025-10-01 (257 j sur 420) |" in texte
    assert "| APT | oui | non | non | oui | non | inaccessible | COURT : depuis le 2026-05-20 (26 j sur 420) |" in texte
    assert "À régler avant le premier calcul : BNB, APT." in texte
    assert "| BTC | oui | oui | oui | oui | non | inaccessible | ok |" in texte
    assert "| TRX | oui | oui | non | oui | oui | inaccessible | ok |" in texte
    # TRX vient de KuCoin : c'est son historique à lui qui compte
    sortie.clear()
    assert verifier_sources(_lire_sources(courts={"TRX": "2026-05-20"}), maintenant=MAINTENANT, ecrire=sortie.append, dormir=rapide) == 1
    assert "| TRX | oui | oui | non | oui | oui | inaccessible | COURT : depuis le 2026-05-20 (26 j sur 420) |" in sortie[0]
    assert "À régler avant le premier calcul : TRX." in sortie[0]


def test_le_marche_reel_liste_d_un_coup_tous_les_actifs_en_defaut(marche):
    faux = FauxCoinbase(marche, debut_tardif={"BNB": pd.Timestamp("2025-10-01T00:00:00Z"), "SOL": pd.Timestamp("2026-01-01T00:00:00Z")},
                        absents={"APT"})
    with pytest.raises(HistoriqueInsuffisant) as e:
        marche_reel(DEBUT, FIN, faux, pause=0, dormir=rapide)
    texte = str(e.value)
    assert texte.startswith("3 actifs en défaut : ") and all(p in texte for p in ("BNB-USD", "SOL-USD", "APT-USD"))
    assert "premier relevé le 2025-10-01 (257 jours d'historique)" in texte and "introuvable" in texte
    # un seul défaut : le message est celui de l'actif, et le type d'erreur ne change pas
    with pytest.raises(ProduitIntrouvable) as e2:
        marche_reel(DEBUT, FIN, FauxCoinbase(marche, absents={"APT"}), pause=0, dormir=rapide)
    assert "APT-USD" in str(e2.value) and "actifs en défaut" not in str(e2.value)
    # une panne de la source, elle, arrête tout de suite
    def panne(url, params=None):
        raise ErreurSource(f"{url} : HTTP 451 (région refusée)")
    with pytest.raises(ErreurSource, match="451"):
        marche_reel(DEBUT, FIN, panne, pause=0, dormir=rapide)


def test_trx_est_lu_chez_kucoin_et_jamais_demande_a_coinbase(marche):
    faux = FauxCoinbase(marche, absents=["TRX"])  # Coinbase ne cote pas TRX
    m = marche_reel(DEBUT, FIN, faux, pause=0, dormir=rapide)
    assert "TRX" in m.symboles and m.source == "Coinbase Exchange, sauf TRX : KuCoin en USDT"
    assert not any("TRX-USD" in u for u, _ in faux.appels) and any(u == KUCOIN for u, _ in faux.appels)
    k, a = marche.col("TRX"), marche.idx.searchsorted(DEBUT)
    assert np.allclose(m.c[:, m.symboles.index("TRX")], marche.c[a:a + len(m.idx), k])


def test_les_bougies_de_kucoin_sont_les_memes_que_celles_de_coinbase(marche):
    faux = FauxCoinbase(marche)
    df = reel.bougies_kucoin("TRX-USDT", DEBUT, FIN, faux, dormir=rapide)
    n = int((FIN - DEBUT) / UNE_HEURE)
    a, k = marche.idx.searchsorted(DEBUT), marche.col("TRX")
    assert len(df) == n and df.index[0] == DEBUT and df.index[-1] == FIN - UNE_HEURE and df.attrs["manquantes"] == 0
    for col, tab in (("o", marche.o), ("h", marche.h), ("l", marche.l), ("c", marche.c)):
        assert np.allclose(df[col], tab[a:a + n, k])
    assert np.allclose(df["v"] * df["c"], marche.v[a:a + n, k])
    demandes = [p for u, p in faux.appels if u == KUCOIN]
    assert 6 < len(demandes) < 12 and all(p["type"] == "1hour" for p in demandes)  # des lots de 1400 heures


def test_kucoin_sans_trou_que_la_fin_soit_comprise_ou_non_et_avec_ses_heures_vides(marche):
    comprise = reel.bougies_kucoin("TRX-USDT", DEBUT, FIN, FauxCoinbase(marche, fin_incluse=True), dormir=rapide)
    exclue = reel.bougies_kucoin("TRX-USDT", DEBUT, FIN, FauxCoinbase(marche, fin_incluse=False), dormir=rapide)
    pd.testing.assert_frame_equal(comprise, exclue)
    assert exclue.attrs["manquantes"] == 0
    h = pd.Timestamp("2025-08-01T05:00:00Z")
    trous = reel.bougies_kucoin("TRX-USDT", DEBUT, FIN, FauxCoinbase(marche, trous=[h, h + UNE_HEURE]), dormir=rapide)
    assert trous.attrs["manquantes"] == 2 and len(trous) == len(exclue)  # une bougie plate, comme chez Coinbase


def test_kucoin_s_arrete_si_les_colonnes_sont_dans_un_autre_ordre(marche):
    faux = FauxCoinbase(marche)

    def melange(url, params=None):
        rep = faux(url, params)
        rep["data"] = [[x[0], x[1], x[3], x[4], x[2], x[5], x[6]] for x in rep["data"]]  # ouverture, haut, bas, clôture
        return rep

    with pytest.raises(ErreurSource, match="autre ordre"):
        reel.bougies_kucoin("TRX-USDT", DEBUT, FIN, melange, dormir=rapide)

    def millisecondes(url, params=None):
        rep = faux(url, params)
        rep["data"] = [[str(int(x[0]) * 1000)] + x[1:] for x in rep["data"]]
        return rep

    with pytest.raises(ErreurSource, match="millisecondes"):
        reel.bougies_kucoin("TRX-USDT", DEBUT, FIN, millisecondes, dormir=rapide)


def test_kucoin_une_erreur_de_code_est_nommee(marche):
    with pytest.raises(ProduitIntrouvable, match="TRX-USDT"):
        reel.bougies_kucoin("TRX-USDT", DEBUT, FIN, FauxCoinbase(marche, absents_kucoin=["TRX"]), dormir=rapide)
    with pytest.raises(ErreurSource, match="429000"):
        reel.bougies_kucoin("TRX-USDT", DEBUT, FIN, lambda url, params=None: {"code": "429000", "msg": "Too many requests"}, dormir=rapide)
    with pytest.raises(ErreurSource, match="inattendue"):
        reel.bougies_kucoin("TRX-USDT", DEBUT, FIN, lambda url, params=None: ["pas", "un", "dict"], dormir=rapide)


def test_bnb_tient_dans_la_profondeur_par_defaut_de_420_jours(marche):
    """Le cas réel du 22 décembre 2026 : les vraies bougies de BNB chez Coinbase commencent le 22 octobre 2025 (426 jours)."""
    assert mise_a_jour.JOURS_DE_BOUGIES == 420 and mise_a_jour.JOURS_DE_BOUGIES >= 400  # 400 : exigence des indicateurs
    fin = pd.Timestamp("2026-12-22T08:00:00Z").floor("h")
    premier = pd.Timestamp("2025-10-22T00:00:00Z")  # BNB-USD, bougies à la journée
    for jours, attendu in ((460, False), (430, False), (420, True)):
        debut = (fin - pd.Timedelta(days=jours)).normalize()
        assert (premier - debut <= reel.TOLERANCE_DEBUT) is attendu, (jours, debut)


def test_des_semaines_sans_bougie_ne_sont_pas_remplies_de_prix_plats(marche):
    h = pd.Timestamp("2025-08-01T05:00:00Z")
    # 72 heures de suite : la limite, acceptée
    ok = bougies_coinbase("ETH-USD", DEBUT, FIN, FauxCoinbase(marche, trous=[h + k * UNE_HEURE for k in range(72)]), dormir=rapide)
    assert ok.attrs["manquantes"] == 72
    # 73 heures de suite : refusé, avec la date du début du trou
    with pytest.raises(HistoriqueInsuffisant, match=r"73 heures de suite sans bougie \(dès le 2025-08-01 05:00 UTC\)"):
        bougies_coinbase("ETH-USD", DEBUT, FIN, FauxCoinbase(marche, trous=[h + k * UNE_HEURE for k in range(73)]), dormir=rapide)
    # le cas de BNB : une bougie isolée, puis trois semaines de vide
    vide = [h + k * UNE_HEURE for k in range(1, 21 * 24)]
    with pytest.raises(HistoriqueInsuffisant, match="heures de suite sans bougie"):
        bougies_coinbase("BNB-USD", DEBUT, FIN, FauxCoinbase(marche, trous=vide), dormir=rapide)
    # des trous partout, jamais longs, mais plus de 5 % du total
    epars = [DEBUT + UNE_HEURE * k for k in range(1, int((FIN - DEBUT) / UNE_HEURE), 10)]
    with pytest.raises(HistoriqueInsuffisant, match="plus de 5 %"):
        bougies_coinbase("ETH-USD", DEBUT, FIN, FauxCoinbase(marche, trous=epars), dormir=rapide)


# ------------------------------------------------------------------------------------------------------------------ essai à blanc

def test_l_essai_a_blanc_rejoue_hier_sans_rien_enregistrer(marche, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    sortie = []
    faux = FauxCoinbase(marche, maintenant=MAINTENANT)
    assert mise_a_jour.essai_a_blanc(1, lire=faux, maintenant=MAINTENANT, ecrire=sortie.append, pause=0, dormir=rapide) == 0
    texte = sortie[0]
    assert "Essai à blanc du 2026-06-15 10:30 UTC (rien n'est enregistré ni publié)" in texte
    assert "2 calcul(s) rejoué(s) à partir du 2026-06-14" in texte and "Fear & Greed : lu" in texte
    assert "**2026-06-14**" in texte and "**2026-06-15**" in texte and "régime : indisponible" in texte
    assert "Signaux de BTC au dernier calcul : trend " in texte and "fear " in texte and "basis Indisponible" in texte
    assert list(tmp_path.iterdir()) == []  # ni journal, ni instantané


def test_l_option_essai_de_la_commande(monkeypatch):
    appels = []
    monkeypatch.setattr(mise_a_jour, "essai_a_blanc", lambda n, **k: appels.append(n) or 0)
    assert mise_a_jour.main(["--essai"]) == 0 and mise_a_jour.main(["--essai", "3"]) == 0
    assert appels == [1, 3]
    monkeypatch.setattr(mise_a_jour, "essai_a_blanc", lambda n, **k: (_ for _ in ()).throw(ErreurSource("Coinbase : HTTP 451")))
    assert mise_a_jour.main(["--essai"]) == 1


# ------------------------------------------------------------------------------------------------------------ fichiers GitHub

def _declencheurs(doc):
    return doc.get("on", doc.get(True))  # YAML 1.1 lit « on » comme un booléen


def test_les_fichiers_github_sont_coherents():
    import yaml
    dossier = RACINE / ".github" / "workflows"
    maj_texte = (dossier / "mise_a_jour.yml").read_text(encoding="utf-8")
    ver_texte = (dossier / "verifier_sources.yml").read_text(encoding="utf-8")
    maj, ver = yaml.safe_load(maj_texte), yaml.safe_load(ver_texte)
    assert "workflow_dispatch" in _declencheurs(maj) and "workflow_dispatch" in _declencheurs(ver)  # le bouton « Run workflow »
    # un envoi de code relance l'essai tout seul ; jamais sur donnees/, que les workflows écrivent eux-mêmes
    for doc in (maj, ver):
        envoi = _declencheurs(doc)["push"]
        assert envoi["branches"] == ["main"] and envoi["paths"] and not any(p.startswith("donnees") for p in envoi["paths"])
    assert "appli/**" in _declencheurs(maj)["push"]["paths"] and ".github/workflows/mise_a_jour.yml" in _declencheurs(maj)["push"]["paths"]
    assert ".github/workflows/verifier_sources.yml" in _declencheurs(ver)["push"]["paths"]
    assert [c["cron"] for c in _declencheurs(maj)["schedule"]] == ["20 7 * * *", "20 8 * * *"]
    assert maj["permissions"] == {"contents": "write"} and ver["permissions"] == {"contents": "write", "pages": "read"}  # les deux gardent leur compte rendu dans le dépôt
    deploiement = maj["jobs"]["deploiement"]
    assert deploiement["needs"] == "calcul" and deploiement["permissions"] == {"contents": "read", "pages": "write", "id-token": "write"}
    assert deploiement["environment"]["name"] == "github-pages" and maj["concurrency"]["cancel-in-progress"] is False
    for texte in (maj_texte, ver_texte):
        assert all(re.search(r"@v\d+$", u) for u in re.findall(r"uses:\s*(\S+)", texte)), "chaque action est épinglée à une version majeure"
        assert "python -m appli.mise_a_jour" in texte
    assert "--db donnees/journal.db" in maj_texte and "git add donnees/journal.db" in maj_texte
    assert "--verifier" in ver_texte and "workflow_dispatch" in ver_texte
    # le compte rendu de chaque passage est écrit dans le dépôt, même en cas d'échec ; le journal seulement si le calcul a réussi
    assert "tee -a donnees/verification_sources.txt" in ver_texte and "git add donnees/verification_sources.txt" in ver_texte
    assert "--essai" in ver_texte and "tee -a donnees/essai_a_blanc.txt" in ver_texte and "donnees/essai_a_blanc.txt\n" in ver_texte
    assert next(e for e in ver["jobs"]["verifier"]["steps"] if e.get("name") == "Essai à blanc du calcul")["if"] == "always()"
    assert "tee -a donnees/dernier_calcul.txt" in maj_texte and "git add donnees/dernier_calcul.txt" in maj_texte
    enregistrer = next(e for e in maj["jobs"]["calcul"]["steps"] if e.get("name") == "Enregistrer le journal")
    assert enregistrer["if"] == "always()" and "steps.calcul.outcome" in enregistrer["run"]
    assert next(e for e in ver["jobs"]["verifier"]["steps"] if e.get("name") == "Garder le résultat dans le dépôt")["if"] == "always()"
    assert "git add donnees/verification_sources.txt donnees/essai_a_blanc.txt donnees/etat_github.txt" in ver_texte  # état du dépôt et de Pages
    rapport = maj["jobs"]["rapport"]
    assert rapport["needs"] == ["calcul", "deploiement"] and rapport["if"] == "always()" and rapport["permissions"] == {"contents": "write", "pages": "read"}
    assert deploiement["outputs"]["page_url"] and "donnees/dernier_deploiement.txt" in maj_texte
    # le rapport dit à quelle étape le passage s'est arrêté et ce que GitHub sait de Pages ; la page se prépare avant l'enregistrement
    etapes = maj["jobs"]["calcul"]["steps"]
    noms = [e.get("name") for e in etapes]
    assert maj["jobs"]["calcul"]["outputs"]["etapes"] and {"calcul", "preparer", "envoyer", "bilan"} <= {e.get("id") for e in etapes}
    assert noms.index("Préparer la page") < noms.index("Enregistrer le journal") < noms.index("Envoyer la page")
    assert "tee donnees/preparation.txt" in maj_texte and "git add donnees/preparation.txt" in maj_texte
    assert next(e for e in etapes if e.get("id") == "bilan")["if"] == "always()"
    assert "configure-pages" not in maj_texte, "le job de calcul n'a pas le droit de lire les réglages de Pages"
    assert 'gh api "repos/$GITHUB_REPOSITORY/pages"' in maj_texte and "needs.calcul.outputs.etapes" in maj_texte
    verif = next(e for e in rapport["steps"] if e.get("name") == "Vérifier la page publiée")
    assert verif["if"] == "needs.deploiement.result == 'success'" and verif["continue-on-error"] is True and "donnees/instantane.json" in verif["run"]
    assert next(e for e in rapport["steps"] if e.get("name") == "Écrire le compte rendu de la mise en ligne")["if"] == "always()"
    assert "page publiée : " in maj_texte


def test_un_des_deux_declenchements_tombe_apres_09h_a_paris_toute_l_annee():
    paris = ZoneInfo("Europe/Paris")
    jour = datetime(2026, 1, 1)
    for _ in range(365):
        heures = []
        for h in (7, 8):
            utc = datetime(jour.year, jour.month, jour.day, h, 20, tzinfo=ZoneInfo("UTC"))
            heures.append(utc.astimezone(paris).hour * 60 + utc.astimezone(paris).minute)
        assert any(9 * 60 <= m < 12 * 60 for m in heures), (jour, heures)  # après le calcul de 09:00, avant midi
        jour += timedelta(days=1)


# ---------------------------------------------------------------------------------------------------------- dans le navigateur

@pytest.fixture(scope="module")
def site_reel(marche, tmp_path_factory):
    import preparer_hebergement
    dossier = tmp_path_factory.mktemp("reel")
    faux = FauxCoinbase(marche, maintenant=MAINTENANT)
    db, js = str(dossier / "journal.db"), dossier / "instantane.json"
    executer(db, str(js), maintenant=MAINTENANT, lire=faux, dormir=rapide, avertir=lambda *a: None)
    plus_tard = MAINTENANT + pd.Timedelta(days=45)
    faux.maintenant = plus_tard
    executer(db, str(js), maintenant=plus_tard, lire=faux, dormir=rapide, avertir=lambda *a: None)
    preparer_hebergement.preparer(js, dossier / "site")
    return dossier / "site", json.loads(js.read_text(encoding="utf-8"))


INTERDIT = re.compile(r"simul|fictif|démonstration", re.I)


def sans_simulation(corps: str):
    """Aucun mot de simulation dans le texte affiché ; sinon, on montre le passage."""
    m = INTERDIT.search(corps)
    assert not m, "…" + corps[max(0, m.start() - 100):m.end() + 100].replace("\n", " ") + "…"


@pytest.mark.skipif(not _navigateur_disponible(), reason="Playwright ou Chromium indisponible")
def test_avec_des_donnees_reelles_l_interface_ne_parle_plus_de_simulation(site_reel):
    from playwright.sync_api import sync_playwright
    site, doc = site_reel
    jour_courant = doc["meta"]["jour_courant"]  # 2026-07-30
    jours_trade = [j["jour"] for j in doc["jours"] if j["propositions"]]
    assert jours_trade, "le rattrapage de 45 jours doit contenir au moins une proposition"

    def ouvrir(p, base, instant):
        iphone = dict(p.devices["iPhone 14"])
        iphone.pop("default_browser_type", None)
        navigateur = p.chromium.launch()
        ctx = navigateur.new_context(**iphone, locale="fr-FR", timezone_id="Europe/Paris")
        ctx.clock.set_fixed_time(instant)
        page = ctx.new_page()
        erreurs = []
        page.on("pageerror", lambda e: erreurs.append(str(e)))
        page.on("console", lambda m: erreurs.append(m.text) if m.type == "error" and "fonts.g" not in m.text and "ERR_" not in m.text else None)
        page.goto(base)
        page.wait_for_selector("#app:not([hidden])", timeout=15000)
        return navigateur, page, erreurs

    with Hebergeur(site) as base, sync_playwright() as p:
        # le jour même, 14 h à Paris : à jour, rien de simulé
        navigateur, page, erreurs = ouvrir(p, base, f"{jour_courant}T12:00:00Z")
        assert page.evaluate("etiquetteDonnees()") == "Données réelles · règle non validée"
        assert page.locator("[data-cle=retard]").count() == 0
        corps = page.inner_text("body")
        assert page.get_attribute('#onglets [data-onglet="home"]', "aria-current") == "page" and "Bienvenue sur Wikitrade" in corps  # l'Accueil s'ouvre d'abord
        assert f"Prix réels ({reel.SOURCE_MARCHE})" in corps
        sans_simulation(corps)
        assert "Aucune proposition pour l'instant" not in corps, "le journal du rattrapage contient des propositions"
        assert page.locator("[data-cle=marches-tout]").count() == 1, "l'aperçu des marchés est sur l'Accueil du dernier calcul"
        sans_simulation(page.inner_text("#principal"))
        page.click('#onglets [data-onglet="markets"]')
        corps = page.inner_text("#principal")
        assert page.locator(".ligne-marche").count() == len(doc["actifs"]) and "pas en direct" in corps and f"Prix réels ({reel.SOURCE_MARCHE})" in corps
        sans_simulation(corps)
        page.click('#onglets [data-onglet="history"]')
        sans_simulation(page.inner_text("#principal"))
        page.click('#onglets [data-onglet="home"]')
        page.select_option("#choix-jour", jours_trade[-1])
        page.wait_for_selector("button[data-id]")
        sans_simulation(page.inner_text("body"))
        assert page.locator("[data-cle=marches-tout]").count() == 0, "pas de prix pour un jour passé : pas d'aperçu"
        assert page.locator(".direct").count() == 0, "aucune ligne « prix simulé » avec des prix réels"
        page.click("button[data-id]")
        page.wait_for_timeout(600)
        corps = page.inner_text("body")
        assert "prix au calcul" in corps
        sans_simulation(corps)
        assert not erreurs, erreurs
        navigateur.close()

        # le lendemain à 08 h à Paris : le calcul de 09:00 n'a pas encore eu lieu, ce n'est pas un retard
        navigateur, page, erreurs = ouvrir(p, base, f"{(pd.Timestamp(jour_courant) + pd.Timedelta(days=1)).date()}T06:00:00Z")
        assert page.locator("[data-cle=retard]").count() == 0
        navigateur.close()
        # le lendemain à 14 h : le calcul aurait dû avoir lieu
        navigateur, page, erreurs = ouvrir(p, base, f"{(pd.Timestamp(jour_courant) + pd.Timedelta(days=1)).date()}T12:00:00Z")
        avis = page.locator("[data-cle=retard]")
        assert avis.count() == 1 and "Les données n'ont pas été mises à jour depuis le 30 juillet. Ne vous fiez pas à ce calcul." in avis.inner_text()
        assert "simulation" not in avis.inner_text().lower() and not erreurs, erreurs
        navigateur.close()
