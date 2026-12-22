"""Le calcul de 09:00 : déclencheur, filtres, risque, plafonds, suspension. Sur le marché fictif complet."""
import copy
import json
from datetime import date

import numpy as np
import pandas as pd
import pytest

from appli.config import DRAPEAUX, Drapeaux, REGLE
from appli.donnees.fournisseurs import FournisseurFictif
from appli.donnees.marche import Marche
from appli.moteur import propositions as pr
from appli.moteur.contexte import Indicateurs
from appli.moteur.risque import NIVEAUX

ETAT0 = {"actifs_pris": set(), "risque_ouvert": 0.0, "nb_positions": 0, "repli": 0.0, "suspendus": set()}


def etat(**kw):
    e = {**copy.deepcopy(ETAT0), **kw}
    return e


@pytest.fixture(scope="module")
def app(simulation):
    return simulation


def calcul(app, jour: date, e=None, drapeaux=DRAPEAUX):
    return pr.calculer(app.marche, app.ind, app.fournisseur, pr.instant_calcul(jour), e or etat(), REGLE, drapeaux, "simulation")


def test_jour_avec_propositions(app):
    r = calcul(app, date(2026, 11, 16))
    ps = r["propositions"]
    # sans position déjà ouverte, quatre cryptos sortent de leur canal ce jour-là, dans l'ordre du classement
    assert {p["actif"] for p in ps} == {"ADA", "ATOM", "SOL", "LINK"} and len(ps) <= REGLE.max_positions
    for p in ps:
        assert p["sens"] == "achat" and p["niveau"] == "B" and p["declencheur"] in ("T", "M")
        assert p["id"] == f"20261116-{p['actif']}-{p['declencheur']}"
        # le stop est à k × ATR de l'entrée, k entre 2 et 3,5 ; distance entre 1 % et 20 %
        assert abs(p["entree"] - p["stop_initial"]) == pytest.approx(p["k_atr"] * p["atr"], rel=1e-9)
        assert 2 <= p["k_atr"] <= 3.5 and 0.01 <= p["distance_stop"] <= 0.20
        assert p["stop_initial"] < p["entree"]
        assert p["cree_le"] == "2026-11-16T08:00:00Z" and p["expire_le"] == "2026-11-16T14:00:00Z"  # 09:00 et 15:00 à Paris
        assert p["risque"] <= NIVEAUX["B"][0] + 1e-12
        assert p["compte"]["pour"] >= p["compte"]["contre"]  # les filtres ne contredisent pas le déclencheur
        assert len(p["lectures"]) == 10 and len(p["bougies"]) == 23 and p["jour_donnees"] == "2026-11-15"
    assert sum(p["risque"] for p in ps) <= NIVEAUX["B"][1] + 1e-12


def test_aucune_taille_de_position_ni_montant(app):
    """Tant qu'un juriste n'a rien validé, aucune taille, aucun montant, aucun levier choisi ne sort du moteur."""
    r = calcul(app, date(2026, 11, 16))
    interdits = ("taille", "montant", "quantite", "unites", "nominal", "levier_choisi", "levier_defaut")
    def cles(x):
        if isinstance(x, dict):
            for k, v in x.items():
                yield k
                yield from cles(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                yield from cles(v)
    mauvaises = [k for k in cles(r["propositions"]) if any(m in k.lower() for m in interdits)]
    assert mauvaises == []
    assert DRAPEAUX.taille_position_visible is False and DRAPEAUX.ventes_a_decouvert is False


def test_sur_toute_l_histoire_achat_au_comptant_filtres_concordants(app):
    tous = app.journal.tous("simulation")
    assert len(tous) > 100
    for t in tous:
        assert t["sens"] == "achat"
        assert t["compte"]["pour"] >= t["compte"]["contre"]
        assert t["instrument"]["instrument"] == "comptant"  # durée prévue > 2 semaines : pas de perpétuel, donc pas de levier
        assert NIVEAUX["B"][0] / 4 - 1e-12 <= t["risque"] <= NIVEAUX["B"][0] + 1e-12  # 0,25 % divisé par 2 au plus deux ou trois fois


def test_reducteurs_divisent_le_risque_par_deux(app):
    base = calcul(app, date(2026, 11, 16))["propositions"]
    repli = calcul(app, date(2026, 11, 16), etat(repli=0.10))["propositions"]
    assert len(base) == len(repli) == 4
    for a, b in zip(base, repli):
        assert "capital sous son plus haut" in b["reducteurs"]
        assert b["risque"] == pytest.approx(a["risque"] / 2)


def test_vingt_pour_cent_de_repli_plus_aucun_trade(app):
    r = calcul(app, date(2026, 11, 16), etat(repli=0.20))
    assert r["propositions"] == [] and any("20 %" in b for b in r["blocages"])


def test_quatre_positions_maximum(app):
    r = calcul(app, date(2026, 11, 16), etat(nb_positions=4))
    assert r["propositions"] == [] and any("Quatre positions" in b for b in r["blocages"])
    r = calcul(app, date(2026, 11, 16), etat(nb_positions=3))
    assert len(r["propositions"]) == 1  # une seule place


def test_plafond_de_risque_ouvert(app):
    r = calcul(app, date(2026, 11, 16), etat(risque_ouvert=0.0095))
    assert sum(p["risque"] for p in r["propositions"]) <= 0.0005 + 1e-12


def test_declencheur_suspendu_ne_propose_plus(app):
    avant = calcul(app, date(2026, 11, 16))["propositions"]
    t = {p["declencheur"] for p in avant}
    r = calcul(app, date(2026, 11, 16), etat(suspendus=set(t)))
    assert r["propositions"] == [] and any("suspendu" in b for b in r["blocages"])


def test_actif_deja_pris_n_est_pas_repropose(app):
    r = calcul(app, date(2026, 11, 16), etat(actifs_pris={"ADA"}))
    assert "ADA" not in [p["actif"] for p in r["propositions"]] and len(r["propositions"]) == 3


def test_jour_sans_trade_explique_pourquoi(app):
    r = calcul(app, date(2026, 12, 17))
    assert r["propositions"] == [] and r["raisons"]
    assert r["marche"]["regime"] == "baissier" and r["marche"]["fear_greed"] is not None
    assert r["reference"]["actif"] == "BTC" and len(r["reference"]["lectures"]) == 10


def test_ventes_a_decouvert_seulement_si_le_drapeau_est_leve(app):
    ouvert = Drapeaux(taille_position_visible=False, ventes_a_decouvert=True, afficher_levier=True)
    ventes = []
    d = date(2025, 11, 1)
    for i in range(120):
        r = calcul(app, date.fromordinal(d.toordinal() + i), drapeaux=ouvert)
        ventes += [p for p in r["propositions"] if p["sens"] == "vente"]
    assert ventes, "avec le drapeau levé, des ventes doivent exister dans un marché qui chute"
    for p in ventes:
        assert p["stop_initial"] > p["entree"]
        assert p["instrument"]["instrument"] in ("perpetuel", "echeance", "comptant")
    # drapeau fermé (par défaut) : jamais de vente
    for i in range(120):
        r = calcul(app, date.fromordinal(d.toordinal() + i))
        assert all(p["sens"] == "achat" for p in r["propositions"])


def test_calcul_identique_si_le_futur_change(app):
    """Le calcul du 30 mai 2026 ne bouge pas quand tout ce qui suit le 1er juin est remplacé par du bruit."""
    m = app.marche
    coupe = pd.Timestamp("2026-06-01", tz="UTC")
    k = m.idx.get_loc(coupe)
    rng = np.random.default_rng(1)
    o, h, l, c, v = (copy.deepcopy(x) for x in (m.o, m.h, m.l, m.c, m.v))
    f = rng.uniform(0.2, 4.0, size=c[k:].shape)
    for a in (o, h, l, c):
        a[k:] *= f
    m2 = Marche(m.symboles, m.idx, o, h, l, c, v, "perturbe")
    jour = date(2026, 5, 30)
    r1 = pr.calculer(m, app.ind, app.fournisseur, pr.instant_calcul(jour), etat(), REGLE, DRAPEAUX, "simulation", True)
    r2 = pr.calculer(m2, Indicateurs(m2), FournisseurFictif(m2), pr.instant_calcul(jour), etat(), REGLE, DRAPEAUX, "simulation", True)
    assert json.dumps(r1, sort_keys=True, default=str) == json.dumps(r2, sort_keys=True, default=str)
