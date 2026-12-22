"""Bilan, marge d'incertitude, santé des déclencheurs et suspension à −41 R sur 100 trades."""
import pandas as pd
import pytest

from appli.moteur import bilan as bil
from appli.moteur import cycle
from conftest import proposition


def trade_ferme(j, i: int, r: float, decl="T", risque=0.0025):
    """Ajoute un trade terminé de résultat `r` (en R), sorti à l'heure i après le 1er janvier 2026."""
    t0 = pd.Timestamp("2026-01-01", tz="UTC") + pd.Timedelta(hours=i)
    p = proposition(id_=f"T{i:05d}-{decl}", decl=decl, cree=t0.strftime("%Y-%m-%dT%H:%M:%SZ"), risque=risque)
    j.creer(p)
    j.evenement(p["id"], "entree", t0 + pd.Timedelta(minutes=1), {"prix": 100.0, "prevu": 100.0, "glissement_r": 0.0, "immediate": True})
    j.evenement(p["id"], "sortie", t0 + pd.Timedelta(minutes=2), {"motif": "stop", "prix": 90.0, "gap": False, "meme_bougie": False,
                                                                  "r_brut": r, "frais_r": 0.0, "r_net": r, "bougies": []})
    return p["id"]


def test_wilson_valeurs_connues():
    lo, hi = bil.intervalle_wilson(4, 10)
    assert lo == pytest.approx(0.1682, abs=1e-3) and hi == pytest.approx(0.6873, abs=1e-3)
    assert bil.intervalle_wilson(0, 0) is None
    lo, hi = bil.intervalle_wilson(0, 10)
    assert lo == 0.0 and 0.25 < hi < 0.35
    lo, hi = bil.intervalle_wilson(50, 100)
    assert lo < 0.5 < hi and hi - lo == pytest.approx(0.2, abs=0.02)


def test_bilan_compte_et_texte(journal):
    for i, r in enumerate([2.0, -1.0, -0.5, 1.5, -1.0]):
        trade_ferme(journal, i, r)
    p = proposition(id_="EXP-1", cree="2026-01-02T08:00:00Z")
    journal.creer(p)
    journal.evenement(p["id"], "expiree", "2026-01-02T14:00:00Z", {"motif": "delai", "bougies": []})
    b = bil.bilans(journal, pd.Timestamp("2026-01-10", tz="UTC"), "simulation", "v1.0")["all"]
    assert (b["n"], b["gagnes"], b["perdus"], b["expirees"]) == (5, 2, 3, 1)  # l'expirée ne compte ni gain ni perte
    assert b["total_r"] == pytest.approx(1.0) and b["taux"] == pytest.approx(0.4)
    # cumul : 2,0 · 1,0 · 0,5 · 2,0 · 1,0 → le pire repli va du sommet 2,0 au creux 0,5
    assert b["pire_repli_r"] == pytest.approx(1.5)
    assert b["trop_peu"] is True and "trop peu" in b["texte_trop_peu"] and "une fois sur trois" in b["texte_trop_peu"]
    assert b["marge_texte"].startswith("marge : ")
    assert b["gain_moyen_r"] == pytest.approx(1.75, abs=1e-3) and b["perte_moyenne_r"] == pytest.approx(-2.5 / 3, abs=1e-3)
    assert "total +1,00 R" in b["texte_bilan"]


def test_periodes(journal):
    ids = [trade_ferme(journal, i * 24 * 20, 1.0) for i in range(6)]  # un trade tous les 20 jours
    maintenant = pd.Timestamp("2026-01-01", tz="UTC") + pd.Timedelta(days=101)
    b = bil.bilans(journal, maintenant, "simulation", "v1.0")
    assert b["all"]["n"] == 6 and b["90"]["n"] == 5 and b["30"]["n"] == 2
    assert b["all"]["propositions"] == len(ids)


def test_sante_somme_des_100_derniers_depuis_la_reprise(journal):
    for i in range(30):
        trade_ferme(journal, i, -1.0)
    s = {x["declencheur"]: x for x in bil.sante(journal, "simulation", "v1.0")}
    assert s["T"]["total_r"] == -30.0 and s["T"]["n"] == 30 and s["T"]["barre"] == pytest.approx(30 / 41, abs=1e-3)
    assert s["M"]["n"] == 0 and s["M"]["barre"] == 0.0 and not s["T"]["suspendu"]


def test_suspension_a_moins_41_r_sur_100_trades(journal):
    instant = pd.Timestamp("2026-06-01", tz="UTC")
    for i in range(99):
        trade_ferme(journal, i, -0.5)  # −49,5 R mais 99 trades seulement : pas encore
    assert cycle.verifier_suspension(journal, instant, mode="simulation") == []
    trade_ferme(journal, 99, -0.5)  # le centième : −50 R
    s = cycle.verifier_suspension(journal, instant, mode="simulation")
    assert [x["signal"] for x in s] == ["T"] and journal.suspendus("simulation", "v1.0") == {"T"}
    assert cycle.verifier_suspension(journal, instant, mode="simulation") == []  # une seule fois
    assert journal.etat_strategie("simulation", "v1.0")["suspendus"] == {"T"}


def test_pas_de_suspension_a_moins_40_r(journal):
    for i in range(100):
        trade_ferme(journal, i, -0.4)
    assert cycle.verifier_suspension(journal, pd.Timestamp("2026-06-01", tz="UTC"), mode="simulation") == []


def test_reprise_manuelle_et_compteur_reparti_de_zero(journal):
    instant = pd.Timestamp("2026-06-01", tz="UTC")
    for i in range(100):
        trade_ferme(journal, i, -0.5)
    cycle.verifier_suspension(journal, instant, mode="simulation")
    with pytest.raises(ValueError):
        cycle.reprendre(journal, instant, mode="simulation", declencheur="M")  # M n'est pas suspendu
    cycle.reprendre(journal, instant + pd.Timedelta(days=1), mode="simulation", declencheur="T")
    assert journal.suspendus("simulation", "v1.0") == set()
    # les 100 anciens trades ne comptent plus ; il faut 100 nouveaux trades perdants pour suspendre à nouveau
    s = {x["declencheur"]: x for x in bil.sante(journal, "simulation", "v1.0")}
    assert s["T"]["n"] == 0
    assert cycle.verifier_suspension(journal, instant + pd.Timedelta(days=2), mode="simulation") == []
