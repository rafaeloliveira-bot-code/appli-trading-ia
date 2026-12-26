"""Indicateurs hors prix : coût des détenteurs récents, prix réalisé, pertes réalisées, basis, funding et open interest.

Aucun réseau. Les fausses réponses ont les formes que les sources ont données aux serveurs de GitHub les 24 et 25 décembre 2026 (lues dans
donnees/sondage_signaux.txt). Ces tests prouvent la logique d'ici ; ils ne disent pas que les vraies sources répondront toujours ainsi.
"""
import io
import json
import math
import sys
import urllib.error
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

from faux_coinbase import FauxCoinbase  # noqa: E402

from appli.donnees import indicateurs as ind  # noqa: E402
from appli.donnees import reel  # noqa: E402
from appli.donnees.indicateurs import DERIBIT, OKX_FUNDING, HorsPrix, offre_bitcoin  # noqa: E402
from appli.donnees.reel import ErreurSource, FournisseurReel, ProduitIntrouvable, lire_octets  # noqa: E402
from appli.mise_a_jour import essai_a_blanc, executer, lire_signaux_hors_prix, main  # noqa: E402

JOUR = pd.Timestamp("2026-12-23", tz="UTC")  # le dernier jour clos
MAINT = pd.Timestamp("2026-12-24T08:00:00Z")
BTC = 48238.0
UN_JOUR = pd.Timedelta(days=1)
MOIS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
SIGNAUX = {"sth", "mvrv", "losses", "fund", "basis"}


class FauxHorsPrix:
    """BGeometrics, Deribit, OKX et les archives de Binance, avec des valeurs déterministes que les tests savent retrouver.

    `pannes` : morceau d'adresse -> exception levée, ou réponse rendue à la place de la vraie. `sans_archive` : jours que Binance n'a pas publiés."""

    def __init__(self, jour, maintenant, btc, *, pannes=None, sans_archive=()):
        self.jour, self.maintenant, self.btc = pd.Timestamp(jour), pd.Timestamp(maintenant), float(btc)
        self.pannes = dict(pannes or {})
        self.sans_archive = {pd.Timestamp(d) for d in sans_archive}
        self.appels: list[str] = []
        self.fichiers: list[str] = []

    # -- des valeurs que le test peut recalculer
    def perte(self, d) -> float:
        i = (d - pd.Timestamp("2025-01-01", tz="UTC")).days
        return 1e9 * (1 + 0.5 * math.sin(i / 9)) * (3 if d > self.jour - 7 * UN_JOUR else 1)  # la dernière semaine est une capitulation

    def serie_pertes(self) -> pd.Series:
        """Ce que le faux serveur rend pour une demande de 380 jours : de jour − 379 à jour (le premier jour demandé n'est pas compris)."""
        jours = pd.date_range(self.jour - 379 * UN_JOUR, self.jour, freq="D")
        return pd.Series([self.perte(d) for d in jours], index=jours)

    def open_interest_du_jour(self, d) -> list[float]:
        k = (d - pd.Timestamp("2025-01-01", tz="UTC")).days
        lignes = [5.0e9 + 0.5e9 * math.sin((k + i / 6) / 20) for i in range(6)]
        if d == self.jour - 200 * UN_JOUR:
            lignes[3] = 9.0e9  # le record de l'année
        return lignes

    def contrats(self) -> list[dict]:
        sortie = [{"instrument_name": "BTC-PERPETUAL", "mark_price": self.btc * 1.0002, "estimated_delivery_price": self.btc, "open_interest": 1e8}]
        for n in (2, 9, 22, 91, 182, 273):  # jours avant l'échéance ; la base annualisée de chacun est de 3,5 %
            e = (self.maintenant + n * UN_JOUR).normalize()
            sortie.append({"instrument_name": f"BTC-{e.day}{MOIS[e.month - 1]}{e.year % 100:02d}", "estimated_delivery_price": self.btc,
                           "mark_price": self.btc * (1 + 0.035 * n / 365), "underlying_price": self.btc, "open_interest": 1e6})
        return sortie

    # -- les API
    def __call__(self, url, params=None):
        params = dict(params or {})
        self.appels.append(url)
        for morceau, effet in self.pannes.items():
            if morceau in url:
                if isinstance(effet, Exception):
                    raise effet
                return effet
        d17 = self.jour - 6 * UN_JOUR
        retard = "Real-time data (last 7 days) requires an active subscription. https://bitcoin-data.com/bguser/pricing"
        if url.endswith("/sth-realized-price/last"):
            return {"d": f"{d17:%Y-%m-%d}", "unixTs": str(int(d17.timestamp())), "sthRealizedPrice": "58413.81", "delayed": True, "message": retard}
        if url.endswith("/realized-price/last"):
            return {"d": f"{d17:%Y-%m-%d}", "unixTs": int(d17.timestamp()), "realizedPrice": 49859.52, "delayed": True, "message": retard}
        if url.endswith("/supply-profit/last"):
            return {"d": f"{self.jour:%Y-%m-%d}", "unixTs": int(self.jour.timestamp()), "supplyProfitBtc": 9807208.9911424}
        if url.endswith("/realized-loss"):
            debut, fin = pd.Timestamp(params["startday"], tz="UTC"), pd.Timestamp(params["endday"], tz="UTC")
            jours = pd.date_range(debut + UN_JOUR, min(fin, self.jour), freq="D")  # début exclu, seulement des jours finis
            return [{"d": f"{d:%Y-%m-%d}", "unixTs": int(d.timestamp()), "realizedLoss": -self.perte(d)} for d in jours]
        if url == DERIBIT:
            return {"jsonrpc": "2.0", "result": self.contrats()}
        if url == OKX_FUNDING:
            dernier = self.maintenant.floor("8h") - pd.Timedelta(hours=8)
            taux = ["0.0000307730378773", "0.00004", "0.00005"] + ["0.0001"] * 6
            return {"code": "0", "msg": "", "data": [{"instId": params["instId"], "fundingRate": t, "realizedRate": t, "method": "current_period",
                                                      "fundingTime": str(int((dernier - i * pd.Timedelta(hours=8)).timestamp() * 1000))}
                                                     for i, t in enumerate(taux[:int(params["limit"])])]}
        raise ErreurSource(f"{url} : source non simulée")

    def octets(self, url) -> bytes:
        self.fichiers.append(url)
        d = pd.Timestamp(url.rsplit("metrics-", 1)[1][:10], tz="UTC")
        if d > self.jour or d in self.sans_archive:
            raise ProduitIntrouvable(f"{url} : introuvable (HTTP 404)")
        lignes = ["create_time,symbol,sum_open_interest,sum_open_interest_value,count_toptrader_long_short_ratio"]
        lignes += [f"{d:%Y-%m-%d} 0{i}:00:00,BTCUSDT,100000.5,{v!r},2.9" for i, v in enumerate(self.open_interest_du_jour(d))]
        tampon = io.BytesIO()
        with zipfile.ZipFile(tampon, "w") as z:
            z.writestr(f"BTCUSDT-metrics-{d:%Y-%m-%d}.csv", "\n".join(lignes) + "\n")
        return tampon.getvalue()


def lire(faux, *, btc=BTC, jour=JOUR, maintenant=MAINT):
    avis = []
    return ind.lire_hors_prix(faux, faux.octets, jour, maintenant, btc, avertir=avis.append), avis


# ------------------------------------------------------------------------------------------------------------- l'offre de bitcoin

def test_l_offre_de_bitcoin_suit_le_calendrier_d_emission():
    assert offre_bitcoin("2024-04-20") == 19_687_500.0
    assert offre_bitcoin("2025-01-01") == pytest.approx(19_802_700, abs=1)  # 256 jours × 450 bitcoins
    assert 20_100_000 < offre_bitcoin(JOUR) < 20_150_000
    for hors in ("2024-04-19", "2028-04-01"):
        with pytest.raises(ErreurSource, match="calendrier d'émission"):
            offre_bitcoin(hors)


# ------------------------------------------------------------------------------------------------------------- un relevé complet

def test_un_releve_complet_donne_les_cinq_signaux_avec_leur_source_et_leur_date():
    faux = FauxHorsPrix(JOUR, MAINT, BTC)
    r, avis = lire(faux)
    assert isinstance(r, HorsPrix) and avis == []
    assert set(r.bilan) == SIGNAUX and all(v.startswith("ok") for v in r.bilan.values())
    v, s = r.valeurs, r.sources
    assert v["sth_cout"] == 58413.81 and v["prix_realise"] == 49859.52
    assert "BGeometrics" in s["sth_cout"] and "17/12/2026" in s["sth_cout"] and "6 jours avant le calcul" in s["sth_cout"]
    assert "17/12/2026" in s["prix_realise"]

    # pertes : la somme des 7 derniers jours, contre le 95e centile des 365 sommes qui la précèdent (la semaine lue n'y est pas)
    somme7 = faux.serie_pertes().rolling(7).sum()
    assert v["pertes_realisees_7j"] == pytest.approx(somme7.iloc[-1])
    assert v["pertes_seuil"] == pytest.approx(np.percentile(somme7.iloc[-366:-1], 95))
    assert v["pertes_realisees_7j"] > v["pertes_seuil"] > 0
    assert v["part_offre_profit"] == pytest.approx(9_807_208.9911424 / offre_bitcoin(JOUR)) and 0.45 < v["part_offre_profit"] < 0.52
    assert "23/12/2026" in s["pertes_realisees_7j"] and "95e centile" in s["pertes_realisees_7j"]

    # basis : le future le plus proche de trois mois (91 jours), (cours / indice − 1) × 365 / jours restants
    assert v["basis_annualise"] == pytest.approx(0.035)
    assert "à 91 jours" in s["basis_annualise"] and "approximation des futures du CME" in s["basis_annualise"]

    # funding : moyenne des trois derniers versements d'OKX × 3 × 365 ; open interest : dernier jour publié, maximum des 365 jours
    assert v["funding_annualise"] == pytest.approx(np.mean([3.07730378773e-5, 4e-5, 5e-5]) * 3 * 365)
    assert v["open_interest"] == faux.open_interest_du_jour(JOUR)[-1] and v["open_interest_max"] == 9.0e9
    assert "OKX" in s["funding_annualise"] and "Binance" in s["funding_annualise"] and "365 jours" in s["funding_annualise"]


def test_un_releve_n_interroge_que_quatre_fois_le_fournisseur_on_chain():
    """Son offre gratuite : 10 requêtes par heure, 15 par jour. Quatre lectures : coût des détenteurs, prix réalisé, offre en profit, pertes."""
    faux = FauxHorsPrix(JOUR, MAINT, BTC)
    lire(faux)
    assert sum("bitcoin-data.com" in u for u in faux.appels) == 4
    assert len(faux.fichiers) == 365 and len(set(faux.fichiers)) == 365


def test_l_historique_est_demande_jusqu_a_demain_et_sur_380_jours():
    demandes = []

    class Espion(FauxHorsPrix):
        def __call__(self, url, params=None):
            if url.endswith("/realized-loss"):
                demandes.append(params)
            return super().__call__(url, params)
    lire(Espion(JOUR, MAINT, BTC))
    assert demandes == [{"startday": "2025-12-08", "endday": "2026-12-24"}]


# ------------------------------------------------------------------------------------------------------------- une source en panne

@pytest.mark.parametrize("panne, signal, motif", [
    ({"/sth-realized-price/": ErreurSource("…/sth-realized-price/last : HTTP 429 après 2 essais")}, "sth", "HTTP 429"),
    ({"/realized-price/": ErreurSource("…/realized-price/last : HTTP 503 après 2 essais")}, "mvrv", "HTTP 503"),
    ({"/realized-loss": ErreurSource("…/realized-loss : HTTP 429 après 2 essais")}, "losses", "HTTP 429"),
    ({"/supply-profit/": ProduitIntrouvable("…/supply-profit/last : introuvable (HTTP 404)")}, "losses", "introuvable"),
    ({DERIBIT: ErreurSource("deribit : HTTP 500 après 2 essais")}, "basis", "HTTP 500"),
    ({OKX_FUNDING: ErreurSource("okx : HTTP 500 après 2 essais")}, "fund", "HTTP 500"),
    ({DERIBIT: RuntimeError("panne inattendue")}, "basis", "réponse inattendue (RuntimeError"),
])
def test_une_source_en_panne_ne_prive_que_ses_signaux(panne, signal, motif):
    faux = FauxHorsPrix(JOUR, MAINT, BTC, pannes=panne)
    r, avis = lire(faux)
    assert r.bilan[signal].startswith("indisponible") and motif in r.bilan[signal]
    assert all(r.bilan[s].startswith("ok") for s in SIGNAUX - {signal})
    assert len(avis) == 1 and f"« {signal} »" in avis[0] and "n'entre pas dans le calcul" in avis[0]


def test_sans_la_fenetre_de_pertes_les_trois_champs_de_la_capitulation_manquent_ensemble():
    r, _ = lire(FauxHorsPrix(JOUR, MAINT, BTC, pannes={"/realized-loss": ErreurSource("…/realized-loss : HTTP 429")}))
    assert not {"pertes_realisees_7j", "pertes_seuil", "part_offre_profit"} & set(r.valeurs)
    assert {"sth_cout", "prix_realise", "basis_annualise", "funding_annualise"} <= set(r.valeurs)


def test_sans_aucune_archive_de_binance_le_funding_ne_suffit_pas():
    faux = FauxHorsPrix(JOUR, MAINT, BTC, sans_archive=[JOUR - k * UN_JOUR for k in range(365)])
    r, _ = lire(faux)
    assert r.bilan["fund"].startswith("indisponible") and "aucun des 3 derniers jours" in r.bilan["fund"]
    assert not {"funding_annualise", "open_interest", "open_interest_max"} & set(r.valeurs)  # les trois champs vont ensemble


def test_trop_d_archives_manquantes_font_perdre_le_maximum_de_l_annee():
    faux = FauxHorsPrix(JOUR, MAINT, BTC, sans_archive=[JOUR - k * UN_JOUR for k in range(5, 50)])  # 45 jours absents : 320 lus sur 365
    r, _ = lire(faux)
    assert r.bilan["fund"].startswith("indisponible") and "320 jours lus sur 365" in r.bilan["fund"] and "330" in r.bilan["fund"]


def test_le_dernier_jour_non_publie_est_remplace_par_le_precedent_et_la_source_le_dit():
    faux = FauxHorsPrix(JOUR, MAINT, BTC, sans_archive=[JOUR, JOUR - UN_JOUR])
    r, _ = lire(faux)
    assert r.bilan["fund"].startswith("ok") and "21/12/2026" in r.sources["funding_annualise"] and "363 jours" in r.sources["funding_annualise"]
    assert r.valeurs["open_interest"] == faux.open_interest_du_jour(JOUR - 2 * UN_JOUR)[-1]


def test_une_archive_corrompue_n_est_pas_lue_comme_un_jour_sans_open_interest():
    class Abime(FauxHorsPrix):
        def octets(self, url):
            return b"ceci n'est pas une archive" if url.endswith(f"{JOUR:%Y-%m-%d}.zip") else super().octets(url)
    r, _ = lire(Abime(JOUR, MAINT, BTC))
    assert r.bilan["fund"].startswith("ok") and "22/12/2026" in r.sources["funding_annualise"]  # le dernier jour lisible, pas une valeur inventée


# ------------------------------------------------------------------------------------------------------------- des réponses qui ne vont pas

def test_une_reponse_de_forme_imprevue_n_arrete_rien():
    class Surprise(FauxHorsPrix):
        def __call__(self, url, params=None):
            self.appels.append(url)
            return {"surprise": True}

        def octets(self, url):
            return b"pas une archive"
    r, avis = lire(Surprise(JOUR, MAINT, BTC))
    assert r.valeurs == {} and r.sources == {}
    assert set(r.bilan) == SIGNAUX and all(v.startswith("indisponible") for v in r.bilan.values()) and len(avis) == 5


def test_un_champ_absent_est_nomme_avec_les_champs_recus():
    r, _ = lire(FauxHorsPrix(JOUR, MAINT, BTC, pannes={"/sth-realized-price/": {"d": "2026-12-17", "prix": 1}}))
    assert "sthRealizedPrice" in r.bilan["sth"] and "champs : d, prix" in r.bilan["sth"]


def test_une_valeur_trop_ancienne_ou_posterieure_au_jour_est_refusee():
    ancien = {"/sth-realized-price/": {"d": "2026-12-01", "unixTs": "1", "sthRealizedPrice": "58413.81"}}
    r, _ = lire(FauxHorsPrix(JOUR, MAINT, BTC, pannes=ancien))
    assert "trop ancienne" in r.bilan["sth"] and "sth_cout" not in r.valeurs
    futur = {"/realized-price/": {"d": "2026-12-25", "unixTs": "1", "realizedPrice": "49859.52"}}
    r, _ = lire(FauxHorsPrix(JOUR, MAINT, BTC, pannes=futur))
    assert "postérieure au jour calculé" in r.bilan["mvrv"] and "prix_realise" not in r.valeurs


@pytest.mark.parametrize("valeur", ["nan", "inf", "-5", "0"])
def test_un_prix_qui_n_est_pas_un_prix_est_refuse(valeur):
    r, _ = lire(FauxHorsPrix(JOUR, MAINT, BTC, pannes={"/realized-price/": {"d": "2026-12-17", "realizedPrice": valeur}}))
    assert r.bilan["mvrv"].startswith("indisponible") and "prix_realise" not in r.valeurs


def test_un_historique_trop_court_ne_donne_pas_de_seuil_d_annee():
    jours = pd.date_range(JOUR - 99 * UN_JOUR, JOUR, freq="D")
    court = [{"d": f"{d:%Y-%m-%d}", "unixTs": 1, "realizedLoss": -1e9} for d in jours]
    r, _ = lire(FauxHorsPrix(JOUR, MAINT, BTC, pannes={"/realized-loss": court}))
    assert r.bilan["losses"].startswith("indisponible") and "il en faut 250" in r.bilan["losses"]


def test_une_semaine_avec_un_trou_n_est_pas_comblee():
    faux = FauxHorsPrix(JOUR, MAINT, BTC)
    jours = [d for d in faux.serie_pertes().index if d != JOUR - 2 * UN_JOUR]  # un jour manque dans la semaine lue
    trou = [{"d": f"{d:%Y-%m-%d}", "unixTs": 1, "realizedLoss": -faux.perte(d)} for d in jours]
    r, _ = lire(FauxHorsPrix(JOUR, MAINT, BTC, pannes={"/realized-loss": trou}))
    assert r.bilan["losses"].startswith("indisponible") and "jours manquants" in r.bilan["losses"]


def test_une_serie_qui_s_arrete_trois_jours_avant_est_lue_jusqu_a_son_dernier_jour():
    faux = FauxHorsPrix(JOUR, MAINT, BTC)
    reponse = [{"d": f"{d:%Y-%m-%d}", "unixTs": 1, "realizedLoss": -faux.perte(d)} for d in faux.serie_pertes().index if d <= JOUR - 3 * UN_JOUR]
    r, _ = lire(FauxHorsPrix(JOUR, MAINT, BTC, pannes={"/realized-loss": reponse}))
    assert r.bilan["losses"].startswith("ok") and "jusqu'au 20/12/2026" in r.sources["pertes_realisees_7j"]


def test_un_indice_de_deribit_eloigne_du_prix_de_coinbase_est_refuse():
    faux = FauxHorsPrix(JOUR, MAINT, BTC * 1.3)  # le faux sert un indice à 1,3 fois le prix de Coinbase
    r, _ = lire(faux, btc=BTC)
    assert r.bilan["basis"].startswith("indisponible") and "plus de 10 %" in r.bilan["basis"]
    assert all(r.bilan[s].startswith("ok") for s in SIGNAUX - {"basis"})


def test_un_funding_trop_ancien_ou_absurde_est_refuse():
    class Vieux(FauxHorsPrix):
        def __call__(self, url, params=None):
            rep = super().__call__(url, params)
            if url == OKX_FUNDING:
                for x in rep["data"]:
                    x["fundingTime"] = str(int(x["fundingTime"]) - 3 * 86_400_000)
            return rep
    r, _ = lire(Vieux(JOUR, MAINT, BTC))
    assert r.bilan["fund"].startswith("indisponible") and "trop ancien" in r.bilan["fund"]
    r, _ = lire(FauxHorsPrix(JOUR, MAINT, BTC, pannes={OKX_FUNDING: {"code": "0", "data": [{"fundingRate": "5", "fundingTime": str(int(MAINT.timestamp() * 1000))}] * 3}}))
    assert "hors des limites plausibles" in r.bilan["fund"]


def test_sans_future_daté_d_au_moins_deux_semaines_le_basis_manque():
    seulement_courts = {DERIBIT: {"result": [c for c in FauxHorsPrix(JOUR, MAINT, BTC).contrats() if c["instrument_name"] == "BTC-PERPETUAL"]}}
    r, _ = lire(FauxHorsPrix(JOUR, MAINT, BTC, pannes=seulement_courts))
    assert "aucun future daté d'au moins 14 jours" in r.bilan["basis"]


def test_apres_le_prochain_halving_le_calendrier_d_emission_est_a_refaire():
    jour = pd.Timestamp("2028-05-01", tz="UTC")
    r, _ = lire(FauxHorsPrix(jour, jour + UN_JOUR + pd.Timedelta(hours=8), BTC), jour=jour, maintenant=jour + UN_JOUR + pd.Timedelta(hours=8))
    assert r.bilan["losses"].startswith("indisponible") and "calendrier d'émission" in r.bilan["losses"]


# ------------------------------------------------------------------------------------------------------------- le fournisseur du moteur

def test_le_fournisseur_ne_pretre_pas_ces_valeurs_a_un_autre_jour(simulation):
    marche = simulation.marche
    jour = marche.j_c.index[-5]
    appels = []

    def charge():
        appels.append(1)
        return HorsPrix({"sth_cout": 58413.81}, {"sth_cout": "BGeometrics (test)"}, {"sth": "ok"})
    indice = pd.Series({jour: 40, jour - UN_JOUR: 30})
    f = FournisseurReel(marche, indice, charge, jour_hors_prix=jour)
    assert f.hors_prix() is None and appels == []  # rien n'est lu tant qu'on ne demande pas de relevé
    veille = f.releve(jour - UN_JOUR)
    assert veille.sth_cout is None and veille.fear_greed == 30 and appels == []  # un autre jour : aucune valeur de maintenant, aucune lecture
    r = f.releve(jour)
    f.releve(jour)
    assert r.sth_cout == 58413.81 and r.sources == {"fear_greed": "alternative.me", "sth_cout": "BGeometrics (test)"} and r.fear_greed == 40
    assert appels == [1] and f.hors_prix().bilan == {"sth": "ok"}  # lu une seule fois


def test_le_fournisseur_sans_hors_prix_reste_celui_d_avant(simulation):
    marche = simulation.marche
    jour = marche.j_c.index[-5]
    r = FournisseurReel(marche, pd.Series({jour: 40})).releve(jour)
    assert (r.fear_greed, r.sth_cout, r.funding_annualise) == (40, None, None) and r.sources == {"fear_greed": "alternative.me"}


# ------------------------------------------------------------------------------------------------------------- un passage complet

MAINTENANT = pd.Timestamp("2026-06-15T10:30:00Z")  # comme test_reel : 09:00 à Paris est passé, le calcul du jour est dû


def _passage(simulation, tmp_path, **faux_options):
    marche = simulation.marche
    jour = pd.Timestamp("2026-06-14", tz="UTC")
    hp = FauxHorsPrix(jour, MAINTENANT, float(marche.j_c["BTC"][jour]), **faux_options)
    coinbase = FauxCoinbase(marche, maintenant=MAINTENANT)

    def lire_tout(url, params=None):
        return hp(url, params) if any(x in url for x in ("bitcoin-data.com", "deribit.com", "okx.com")) else coinbase(url, params)
    return marche, hp, lire_tout, str(tmp_path / "j.db"), tmp_path / "instantane.json"


def test_un_passage_complet_lit_les_cinq_signaux_hors_prix(simulation, tmp_path):
    marche, hp, lire_tout, db, js = _passage(simulation, tmp_path)
    avis = []
    r = executer(db, str(js), maintenant=MAINTENANT, lire=lire_tout, octets=hp.octets, dormir=lambda s: None, avertir=avis.append)
    assert r["calculs_faits"] == 1 and set(r["hors_prix"]) == SIGNAUX and all(v.startswith("ok") for v in r["hors_prix"].values())
    assert avis == []
    doc = json.loads(js.read_text(encoding="utf-8"))
    assert doc["meta"]["version_regle"] == "v1.1-gratuit"
    lectures = {x["id"]: x for x in doc["signaux_actifs"]["BTC"]["lectures"]}
    assert all(lectures[i]["etat"] != "Indisponible" for i in SIGNAUX)
    assert "BGeometrics" in lectures["sth"]["source"] and "08/06/2026" in lectures["sth"]["source"]
    assert "Deribit" in lectures["basis"]["source"] and "OKX" in lectures["fund"]["source"]
    note = doc["meta"]["textes"]["donnees_note"]
    assert "BGeometrics" in note and "une semaine de retard" in note and "approximations" in note
    # le calcul du jour a bien utilisé le coût des détenteurs récents : le régime est lu, il n'est plus « indisponible »
    assert doc["jours"][-1]["marche"]["regime"] in ("baissier", "haussier")


def _passer(marche, hp, lire_tout, db, js, decalage_minutes=0, *, maintenant=None, **options):
    quand = MAINTENANT + pd.Timedelta(minutes=decalage_minutes) if maintenant is None else pd.Timestamp(maintenant)
    return executer(db, str(js), maintenant=quand, lire=lire_tout, octets=hp.octets, dormir=lambda s: None, avertir=lambda *a: None, **options)


def _routeur(marche, hp, quand):
    """Comme `lire_tout` de `_passage`, mais avec des prix de Coinbase qui vont jusqu'à `quand` : pour un passage un autre jour."""
    coinbase = FauxCoinbase(marche, maintenant=pd.Timestamp(quand))
    return lambda url, params=None: hp(url, params) if any(x in url for x in ("bitcoin-data.com", "deribit.com", "okx.com")) else coinbase(url, params)


def _lectures_btc(js):
    doc = json.loads(js.read_text(encoding="utf-8"))
    return {x["id"]: x for x in doc["signaux_actifs"]["BTC"]["lectures"]}


def test_le_premier_passage_garde_la_lecture_du_jour_a_cote_du_journal(simulation, tmp_path):
    marche, hp, lire_tout, db, js = _passage(simulation, tmp_path)
    r = _passer(marche, hp, lire_tout, db, js)
    assert r["hors_prix_repris"] == []  # rien à reprendre : tout vient d'être lu
    gardee = tmp_path / "hors_prix.json"
    assert gardee.is_file()
    doc = json.loads(gardee.read_text(encoding="utf-8"))
    assert doc["version"] == 1 and doc["jour"] == "2026-06-14" and doc["lu_le"] == "2026-06-15T10:30Z"
    assert set(doc["bilan"]) == SIGNAUX and all(v.startswith("ok") for v in doc["bilan"].values())
    # des valeurs isolées et leur source : jamais une série
    assert all(isinstance(v, float) for v in doc["valeurs"].values()) and all(isinstance(v, str) for v in doc["sources"].values())
    assert len(gardee.read_bytes()) < 4000


def test_un_second_passage_du_meme_jour_reprend_la_lecture_sans_rien_demander_aux_sources(simulation, tmp_path):
    marche, hp, lire_tout, db, js = _passage(simulation, tmp_path)
    _passer(marche, hp, lire_tout, db, js)
    premier = _lectures_btc(js)
    avant = (len(hp.appels), len(hp.fichiers))
    assert avant[0] == 4 + 2 and avant[1] == 365  # 4 lectures on-chain, Deribit, OKX ; 365 archives
    r2 = _passer(marche, hp, lire_tout, db, js, decalage_minutes=20)
    assert r2["calculs_faits"] == 0  # le calcul du jour existe déjà
    assert (len(hp.appels), len(hp.fichiers)) == avant  # aucune source interrogée
    assert sorted(r2["hors_prix_repris"]) == sorted(SIGNAUX) and all(v.startswith("ok") for v in r2["hors_prix"].values())
    second = _lectures_btc(js)
    assert {i: (x["etat"], x["detail"], x["source"]) for i, x in second.items()} == {i: (x["etat"], x["detail"], x["source"]) for i, x in premier.items()}
    assert all(second[i]["etat"] != "Indisponible" for i in SIGNAUX)  # la page garde ses cinq signaux entre deux calculs


def test_un_signal_manquant_est_relu_au_passage_suivant_et_les_autres_ne_le_sont_pas(simulation, tmp_path):
    marche, hp, lire_tout, db, js = _passage(simulation, tmp_path, pannes={"bitcoin-data.com": ErreurSource("bitcoin-data.com : HTTP 429 après 2 essais")})
    r = _passer(marche, hp, lire_tout, db, js)
    assert [s for s, v in r["hors_prix"].items() if v.startswith("indisponible")] == ["sth", "mvrv", "losses"]
    assert sum("bitcoin-data.com" in u for u in hp.appels) == 3 and len(hp.fichiers) == 365  # trois lectures tentées, les deux autres sources lues
    assert json.loads((tmp_path / "hors_prix.json").read_text(encoding="utf-8"))["bilan"]["sth"].startswith("indisponible")
    appels, fichiers = len(hp.appels), len(hp.fichiers)

    hp.pannes.clear()  # la source répond de nouveau
    r2 = _passer(marche, hp, lire_tout, db, js, decalage_minutes=60)
    assert all(v.startswith("ok") for v in r2["hors_prix"].values()) and sorted(r2["hors_prix_repris"]) == ["basis", "fund"]
    nouveaux = hp.appels[appels:]
    assert len(nouveaux) == 4 and all("bitcoin-data.com" in u for u in nouveaux)  # seuls les trois signaux manquants, et leurs 4 requêtes
    assert len(hp.fichiers) == fichiers  # ni Deribit, ni OKX, ni les archives de Binance n'ont été redemandés
    assert all(_lectures_btc(js)[i]["etat"] != "Indisponible" for i in SIGNAUX)
    assert all(v.startswith("ok") for v in json.loads((tmp_path / "hors_prix.json").read_text(encoding="utf-8"))["bilan"].values())

    r3 = _passer(marche, hp, lire_tout, db, js, decalage_minutes=120)  # tout est lu : plus rien n'est demandé
    assert sorted(r3["hors_prix_repris"]) == sorted(SIGNAUX) and len(hp.appels) == appels + 4


def test_le_lendemain_matin_la_page_garde_les_cinq_signaux_du_dernier_calcul(simulation, tmp_path):
    """Après minuit UTC, le « jour clos » change alors que le prochain calcul n'a pas eu lieu : la page ne doit pas perdre ses cinq signaux."""
    marche, hp, lire_tout, db, js = _passage(simulation, tmp_path)
    _passer(marche, hp, lire_tout, db, js)
    calcul = _lectures_btc(js)
    appels = len(hp.appels), len(hp.fichiers)

    tot = pd.Timestamp("2026-06-16T03:00:00Z")  # avant 09:00 à Paris (07:00 UTC) : le calcul du 16 juin n'est pas dû
    r = _passer(marche, hp, _routeur(marche, hp, tot), db, js, maintenant=tot)
    assert r["calculs_faits"] == 0
    assert (len(hp.appels), len(hp.fichiers)) == appels  # rien n'est demandé aux sources
    assert pd.Timestamp(r["hors_prix_jour"]) == pd.Timestamp("2026-06-14", tz="UTC") and sorted(r["hors_prix_repris"]) == sorted(SIGNAUX)
    matin = _lectures_btc(js)
    assert all(matin[i]["etat"] != "Indisponible" for i in SIGNAUX)
    assert {i: (x["etat"], x["detail"], x["source"]) for i, x in matin.items()} == {i: (x["etat"], x["detail"], x["source"]) for i, x in calcul.items()}
    assert json.loads((tmp_path / "hors_prix.json").read_text(encoding="utf-8"))["jour"] == "2026-06-14"  # le fichier garde le jour du dernier calcul

    # le calcul du 16 juin lit à son tour, avec le jour clos de ce jour-là, et le fichier suit
    tard = pd.Timestamp("2026-06-16T10:30:00Z")
    hp.jour, hp.maintenant = pd.Timestamp("2026-06-15", tz="UTC"), tard  # les sources ont avancé d'un jour, elles aussi
    r2 = _passer(marche, hp, _routeur(marche, hp, tard), db, js, maintenant=tard)
    assert r2["calculs_faits"] == 1 and r2["hors_prix_repris"] == [] and all(v.startswith("ok") for v in r2["hors_prix"].values())
    assert len(hp.appels) == appels[0] + 6  # 4 lectures on-chain, Deribit, OKX
    assert json.loads((tmp_path / "hors_prix.json").read_text(encoding="utf-8"))["jour"] == "2026-06-15"


def test_le_fournisseur_sert_la_lecture_gardee_a_son_jour_et_a_aucun_autre(simulation):
    marche = simulation.marche
    jour = marche.j_c.index[-5]
    gardee = HorsPrix({"sth_cout": 58413.81}, {"sth_cout": "BGeometrics (test)"}, {s: "ok" for s in SIGNAUX}, tuple(SIGNAUX))
    appels = []
    f = FournisseurReel(marche, pd.Series({jour: 40, jour - UN_JOUR: 30}), lambda: appels.append(1) or gardee, jour_hors_prix=jour,
                        gardee=(jour - UN_JOUR, HorsPrix({"sth_cout": 1.0}, {"sth_cout": "d'hier"}, {s: "ok" for s in SIGNAUX})))
    hier = f.releve(jour - UN_JOUR)
    assert hier.sth_cout == 1.0 and hier.sources["sth_cout"] == "d'hier" and appels == []  # le jour de la lecture gardée : sans rien demander
    assert f.releve(jour - 2 * UN_JOUR).sth_cout is None  # un autre jour : rien, jamais la valeur d'un autre jour
    assert f.lecture_servie()[0] == jour - UN_JOUR and f.hors_prix() is None
    aujourdhui = f.releve(jour)
    assert aujourdhui.sth_cout == 58413.81 and appels == [1] and f.lecture_servie()[0] == jour and f.hors_prix() is gardee


def test_une_lecture_gardee_se_relit_avec_son_jour():
    r, _ = lire(FauxHorsPrix(JOUR, MAINT, BTC))
    trouvee = ind.lecture_gardee(ind.lecture_en_texte(JOUR, MAINT, r))
    assert trouvee is not None and trouvee[0] == JOUR and trouvee[1] == r and sorted(trouvee[1].repris) == sorted(SIGNAUX)
    assert ind.lecture_gardee("pas du json") is None and ind.lecture_gardee('{"version": 1, "jour": "demain"}') is None


def test_une_lecture_gardee_d_un_autre_jour_n_est_pas_reprise(simulation, tmp_path):
    marche, hp, lire_tout, db, js = _passage(simulation, tmp_path)
    veille = HorsPrix({"sth_cout": 1.0, "prix_realise": 2.0, "pertes_realisees_7j": 3.0, "pertes_seuil": 4.0, "part_offre_profit": 0.5,
                       "basis_annualise": 0.01, "funding_annualise": 0.02, "open_interest": 1.0, "open_interest_max": 2.0},
                      {k: "ancienne source" for k in ("sth_cout", "prix_realise", "pertes_realisees_7j", "pertes_seuil", "part_offre_profit",
                                                       "basis_annualise", "funding_annualise", "open_interest", "open_interest_max")},
                      {s: "ok · ancienne lecture" for s in SIGNAUX})
    (tmp_path / "hors_prix.json").write_text(ind.lecture_en_texte("2026-06-13", MAINTENANT - pd.Timedelta(days=1), veille), encoding="utf-8")
    r = _passer(marche, hp, lire_tout, db, js)
    assert r["hors_prix_repris"] == [] and sum("bitcoin-data.com" in u for u in hp.appels) == 4  # tout est relu
    assert "ancienne" not in js.read_text(encoding="utf-8")
    assert json.loads((tmp_path / "hors_prix.json").read_text(encoding="utf-8"))["jour"] == "2026-06-14"  # et gardé pour le bon jour


@pytest.mark.parametrize("contenu", ["", "pas du json", "[]", '{"version": 1}', '{"version": 2, "jour": "2026-06-14"}', "\x00\x01"])
def test_un_fichier_de_lecture_abime_est_ignore(simulation, tmp_path, contenu):
    marche, hp, lire_tout, db, js = _passage(simulation, tmp_path)
    (tmp_path / "hors_prix.json").write_text(contenu, encoding="utf-8")
    r = _passer(marche, hp, lire_tout, db, js)
    assert r["hors_prix_repris"] == [] and all(v.startswith("ok") for v in r["hors_prix"].values())
    assert json.loads((tmp_path / "hors_prix.json").read_text(encoding="utf-8"))["jour"] == "2026-06-14"


def test_sans_journal_sur_disque_ou_sans_cache_rien_n_est_garde(simulation, tmp_path):
    marche, hp, lire_tout, db, js = _passage(simulation, tmp_path)
    _passer(marche, hp, lire_tout, db, js, cache_hors_prix=None)
    assert not (tmp_path / "hors_prix.json").exists()
    _passer(marche, hp, lire_tout, db, js, decalage_minutes=20, cache_hors_prix=None)  # sans fichier, chaque passage relit tout
    assert sum("bitcoin-data.com" in u for u in hp.appels) == 8


def test_aucune_serie_du_fournisseur_on_chain_n_est_ecrite_ni_publiee(simulation, tmp_path):
    marche, hp, lire_tout, db, js = _passage(simulation, tmp_path)
    _passer(marche, hp, lire_tout, db, js)
    textes = [js.read_text(encoding="utf-8"), (tmp_path / "hors_prix.json").read_text(encoding="utf-8")]
    for texte in textes:
        for k in (30, 100, 200, 300):  # des pertes d'un jour de l'historique : jamais dans l'instantané ni dans la lecture gardée
            v = hp.perte(hp.jour - k * UN_JOUR)
            assert f"{v:.0f}" not in texte and repr(v) not in texte and f"{v:.7g}" not in texte
    # le journal, l'instantané et la lecture du jour : aucun autre fichier de données
    assert sorted(p.name for p in tmp_path.rglob("*") if p.is_file()) == ["hors_prix.json", "instantane.json", "j.db"]


def test_une_lecture_gardee_se_relit_telle_qu_elle_a_ete_ecrite():
    faux = FauxHorsPrix(JOUR, MAINT, BTC)
    r, _ = lire(faux)
    texte = ind.lecture_en_texte(JOUR, MAINT, r)
    relue = ind.lecture_depuis_texte(texte, JOUR)
    assert relue == r and relue.valeurs == r.valeurs and relue.sources == r.sources and relue.bilan == r.bilan
    assert ind.lecture_depuis_texte(texte, JOUR + UN_JOUR) is None  # un autre jour : jamais reprise
    avant = len(faux.appels)
    repris = ind.lire_hors_prix(faux, faux.octets, JOUR, MAINT, BTC, deja=relue)  # tout est « ok » : aucune source n'est interrogée
    assert len(faux.appels) == avant and len(faux.fichiers) == 365 and repris == r and sorted(repris.repris) == sorted(SIGNAUX)


@pytest.mark.parametrize("abime", [
    lambda d: d.update(version=99),
    lambda d: d.update(valeurs=[1, 2, 3]),  # une série à la place des valeurs
    lambda d: d["valeurs"].update(sth_cout=float("nan")),
    lambda d: d["valeurs"].update(sth_cout=True),
    lambda d: d["valeurs"].update(sth_cout="58413.81"),
    lambda d: d["valeurs"].update(inconnu=1.0),
    lambda d: d["valeurs"].pop("pertes_seuil"),  # un signal « ok » auquel il manque un champ
    lambda d: d["sources"].pop("sth_cout"),
    lambda d: d["sources"].update(sth_cout=5),
    lambda d: d["bilan"].pop("fund"),
    lambda d: d["bilan"].update(sth=None),
])
def test_une_lecture_gardee_qui_ne_se_tient_pas_est_refusee(abime):
    r, _ = lire(FauxHorsPrix(JOUR, MAINT, BTC))
    doc = json.loads(ind.lecture_en_texte(JOUR, MAINT, r))
    abime(doc)
    assert ind.lecture_depuis_texte(json.dumps(doc), JOUR) is None


def test_la_reprise_d_un_signal_ne_change_pas_ses_valeurs_ni_ses_sources():
    """Un signal repris et le même signal relu donnent le même relevé : seuls `repris` et le nombre d'appels changent."""
    faux = FauxHorsPrix(JOUR, MAINT, BTC)
    complet, _ = lire(faux)
    partielle = HorsPrix({k: v for k, v in complet.valeurs.items() if k not in ("basis_annualise", "funding_annualise", "open_interest", "open_interest_max")},
                         {k: v for k, v in complet.sources.items() if k not in ("basis_annualise", "funding_annualise", "open_interest", "open_interest_max")},
                         {**complet.bilan, "basis": "indisponible : test", "fund": "indisponible : test"})
    suite = ind.lire_hors_prix(faux, faux.octets, JOUR, MAINT, BTC, avertir=lambda *a: None, deja=partielle)
    assert suite == complet and sorted(suite.repris) == ["losses", "mvrv", "sth"]


def test_une_source_en_panne_pendant_le_passage_laisse_son_signal_indisponible(simulation, tmp_path):
    marche, hp, lire_tout, db, js = _passage(simulation, tmp_path, pannes={"bitcoin-data.com": ErreurSource("bitcoin-data.com : HTTP 429 après 2 essais")})
    avis = []
    r = executer(db, str(js), maintenant=MAINTENANT, lire=lire_tout, octets=hp.octets, dormir=lambda s: None, avertir=avis.append)
    assert r["calculs_faits"] == 1
    assert [s for s, v in r["hors_prix"].items() if v.startswith("indisponible")] == ["sth", "mvrv", "losses"]
    assert len(avis) == 3
    lectures = {x["id"]: x["etat"] for x in json.loads(js.read_text(encoding="utf-8"))["signaux_actifs"]["BTC"]["lectures"]}
    assert [i for i in ("sth", "mvrv", "losses", "fund", "basis") if lectures[i] == "Indisponible"] == ["sth", "mvrv", "losses"]


def test_l_essai_a_blanc_dit_ce_que_chaque_source_a_donne_quand_on_le_demande(simulation, tmp_path):
    marche, hp, lire_tout, db, js = _passage(simulation, tmp_path, pannes={DERIBIT: ErreurSource("deribit : HTTP 500 après 2 essais")})
    sortie = []
    assert essai_a_blanc(1, lire=lire_tout, octets=hp.octets, maintenant=MAINTENANT, ecrire=sortie.append, dormir=lambda s: None,
                         avertir=lambda *a: None, hors_prix=True) == 0
    texte = "\n".join(sortie)
    assert "Signaux hors prix (jour clos 14/06/2026) :" in texte
    for ligne in ("- sth (coût des détenteurs récents) : ok", "- mvrv (prix réalisé (MVRV)) : ok", "- losses (pertes réalisées) : ok",
                  "- fund (funding et open interest) : ok", "- basis (basis) : indisponible : deribit : HTTP 500"):
        assert ligne in texte
    assert "Un signal « Indisponible » n'entre pas dans le calcul ce jour-là." in texte
    assert not list(tmp_path.glob("hors_prix.json"))  # l'essai a un journal en mémoire : il ne garde rien


def test_l_essai_a_blanc_ne_touche_pas_aux_sources_hors_prix_par_defaut(simulation, tmp_path):
    """BGeometrics n'offre que 15 requêtes par jour gratuitement : le contrôle des sources ne doit pas en dépenser."""
    marche, hp, lire_tout, db, js = _passage(simulation, tmp_path)
    sortie = []
    assert essai_a_blanc(1, lire=lire_tout, octets=hp.octets, maintenant=MAINTENANT, ecrire=sortie.append, dormir=lambda s: None,
                         avertir=lambda *a: None) == 0
    assert hp.appels == [] and hp.fichiers == []
    texte = "\n".join(sortie)
    assert "non lus dans cet essai" in texte and "donnees/dernier_calcul.txt" in texte


def test_la_lecture_seule_des_signaux_dit_ce_que_chaque_source_a_donne_sans_rien_ecrire(simulation, tmp_path):
    marche, hp, lire_tout, db, js = _passage(simulation, tmp_path)
    sortie = []
    code = lire_signaux_hors_prix(lire=lire_tout, octets=hp.octets, maintenant=MAINTENANT, ecrire=sortie.append, avertir=lambda *a: None, dormir=lambda s: None)
    texte = "\n".join(sortie)
    assert code == 0
    assert "pour le jour clos 2026-06-14" in texte and "4 requête(s) à bitcoin-data.com" in texte
    for ligne in ("- sth (coût des détenteurs récents) : ok", "- mvrv (prix réalisé (MVRV)) : ok", "- losses (pertes réalisées) : ok",
                  "- fund (funding et open interest) : ok", "- basis (basis) : ok"):
        assert ligne in texte
    assert "- sth_cout = 58413.8" in texte and "- basis_annualise = 0.035" in texte
    assert "BGeometrics (bitcoin-data.com), valeur du 08/06/2026" in texte and "Deribit, future" in texte
    assert list(tmp_path.iterdir()) == []  # rien n'est écrit, ni journal ni lecture gardée


def test_la_lecture_seule_rend_un_code_different_quand_un_signal_manque(simulation, tmp_path):
    marche, hp, lire_tout, db, js = _passage(simulation, tmp_path, pannes={DERIBIT: ErreurSource("deribit : HTTP 500 après 2 essais")})
    sortie, avis = [], []
    code = lire_signaux_hors_prix(lire=lire_tout, octets=hp.octets, maintenant=MAINTENANT, ecrire=sortie.append, avertir=avis.append, dormir=lambda s: None)
    assert code == 2 and "- basis (basis) : indisponible : deribit : HTTP 500" in "\n".join(sortie) and len(avis) == 1


def test_la_commande_lit_les_signaux_hors_prix_sur_demande(monkeypatch):
    from appli import mise_a_jour
    appels = []
    monkeypatch.setattr(mise_a_jour, "lire_signaux_hors_prix", lambda **k: appels.append(k) or 0)
    assert main(["--lire-hors-prix"]) == 0 and appels == [{}]


def test_le_controle_des_sources_ne_lit_les_signaux_hors_prix_que_sur_demande():
    import yaml
    texte = (RACINE / ".github" / "workflows" / "verifier_sources.yml").read_text(encoding="utf-8")
    doc = yaml.safe_load(texte)
    declencheurs = doc.get("on", doc.get(True))
    entree = declencheurs["workflow_dispatch"]["inputs"]["lire_hors_prix"]
    assert entree["type"] == "boolean" and entree["default"] is False  # la case est décochée par défaut
    etapes = {e.get("name"): e for e in doc["jobs"]["verifier"]["steps"]}
    essai = etapes["Essai à blanc du calcul"]["run"]
    assert "--essai" in essai and "--avec-hors-prix" not in essai  # l'essai quotidien ne dépense rien des 15 requêtes
    lecture = etapes["Lecture des signaux hors prix"]
    assert "inputs.lire_hors_prix" in lecture["if"] and "[lire-hors-prix]" in lecture["if"]
    assert "--lire-hors-prix" in lecture["run"] and "donnees/lecture_hors_prix.txt" in lecture["run"] and lecture["continue-on-error"] is True
    assert "donnees/lecture_hors_prix.txt" in etapes["Garder le résultat dans le dépôt"]["run"]


def test_le_passage_quotidien_enregistre_la_lecture_du_jour_avec_le_journal():
    import yaml
    texte = (RACINE / ".github" / "workflows" / "mise_a_jour.yml").read_text(encoding="utf-8")
    etapes = {e.get("name"): e for e in yaml.safe_load(texte)["jobs"]["calcul"]["steps"]}
    enregistrer = etapes["Enregistrer le journal"]["run"]
    assert "git add donnees/hors_prix.json" in enregistrer and "steps.calcul.outcome" in enregistrer
    assert "git restore --worktree -- donnees/hors_prix.json" in enregistrer


# ------------------------------------------------------------------------------------------------------------- lire_octets

class _Reponse:
    def __init__(self, corps):
        self.corps = corps

    def read(self):
        return self.corps

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _erreur_http(code):
    return urllib.error.HTTPError("https://exemple.test/f.zip", code, "x", {}, None)


def test_lire_octets_distingue_un_fichier_absent_d_une_panne(monkeypatch):
    reponses = []

    def faux_urlopen(requete, timeout=None):
        r = reponses.pop(0)
        if isinstance(r, Exception):
            raise r
        return _Reponse(r)
    monkeypatch.setattr(reel.urllib.request, "urlopen", faux_urlopen)
    monkeypatch.setattr(reel.time, "sleep", lambda s: None)

    reponses[:] = [b"PK\x03\x04..."]
    assert lire_octets("https://exemple.test/f.zip") == b"PK\x03\x04..."
    for code in (403, 404):  # S3 répond 403 pour une clé qui n'existe pas
        reponses[:] = [_erreur_http(code), b"jamais lu"]
        with pytest.raises(ProduitIntrouvable, match=str(code)):
            lire_octets("https://exemple.test/f.zip")
        assert len(reponses) == 1, "un fichier absent ne se réessaie pas"
    reponses[:] = [_erreur_http(429), ConnectionResetError("coupé"), b"ok"]
    assert lire_octets("https://exemple.test/f.zip") == b"ok" and not reponses
    reponses[:] = [_erreur_http(503)] * 3
    with pytest.raises(ErreurSource, match="après 3 essais"):
        lire_octets("https://exemple.test/f.zip")
    reponses[:] = [_erreur_http(451), b"jamais lu"]
    with pytest.raises(ErreurSource, match="451"):
        lire_octets("https://exemple.test/f.zip")
    assert len(reponses) == 1, "une région refusée ne se réessaie pas"
