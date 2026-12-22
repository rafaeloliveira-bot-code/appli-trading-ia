"""Les chiffres de contrôle des documents « gestion_risque_selon_fiabilite » et « levier_crypto_regles »."""
import pytest

from appli.formats import fmt_prix, fmt_r, fmt_jour
from appli.moteur.levier import (choisir_instrument, cout_funding_r, distance_liquidation, informations_levier,
                                 levier_kelly_perp, levier_max)
from appli.moteur.risque import NIVEAUX, risque_trade, taille_position


# ------------------------------------------------------------------ levier : « Contrôles faits » du document
def test_controles_du_document():
    assert levier_max(0.08) == pytest.approx(2.0)
    assert levier_max(0.20) == pytest.approx(1.65, abs=0.005)
    assert distance_liquidation(3) == pytest.approx(0.328, abs=0.0005)
    assert cout_funding_r(30, 0.08) == pytest.approx(0.11, abs=0.005)
    assert levier_kelly_perp(0.40, 0.55) == pytest.approx(0.96, abs=0.005)


def test_levier_kelly_exemple_du_document():
    # σ = 55 %, μ = 20 % par an : 0,66x
    assert 0.20 / 0.55 ** 2 == pytest.approx(0.66, abs=0.005)
    # seuil au-delà duquel un perpétuel dépasse 1x : μ > σ² + 0,11
    for sigma, seuil in ((0.55, 0.41), (0.45, 0.31), (0.65, 0.53)):
        assert sigma ** 2 + 0.11 == pytest.approx(seuil, abs=0.005)
        assert levier_kelly_perp(seuil + 0.01, sigma) > 1.0
        assert levier_kelly_perp(seuil - 0.01, sigma) < 1.0
    assert levier_kelly_perp(0.05, 0.55) == 0.0  # jamais négatif


def test_tableau_de_liquidation():
    attendu = {2: 0.495, 3: 0.328, 5: 0.195, 10: 0.095}
    for lev, baisse in attendu.items():
        assert distance_liquidation(lev) == pytest.approx(baisse, abs=0.0005)
    # clôture réglementaire européenne à 50 % de la marge initiale : moitié de la distance, hors maintenance
    assert 0.5 / 2 == pytest.approx(0.25) and 0.5 / 10 == pytest.approx(0.05)


def test_funding_en_r():
    attendu = {7: 0.03, 14: 0.05, 30: 0.11, 90: 0.34}
    for jours, r in attendu.items():
        assert cout_funding_r(jours, 0.08) == pytest.approx(r, abs=0.005)
    # « le gain net supposé de +0,15 R est absorbé en 40 jours »
    assert cout_funding_r(40, 0.08) == pytest.approx(0.15, abs=0.01)


def test_plafond_de_2x_jusqua_16_5_pour_cent():
    assert levier_max(0.165) == pytest.approx(2.0)
    assert levier_max(0.17) < 2.0
    assert levier_max(0.50) == 1.0  # jamais sous 1x


def test_exposition_totale_avec_les_regles_actuelles():
    # niveau B : 0,25 % de risque, 4 positions, stops de 4 à 15 % : exposition de 0,07x à 0,24x le capital
    risque_total = 4 * NIVEAUX["B"][0]
    assert risque_total / (0.04 + 0.002) == pytest.approx(0.24, abs=0.005)
    assert risque_total / (0.15 + 0.002) == pytest.approx(0.07, abs=0.005)


def test_entrees_invalides():
    for f in (levier_max, cout_funding_r):
        with pytest.raises(ValueError):
            f(0) if f is levier_max else f(10, 0)
    with pytest.raises(ValueError):
        distance_liquidation(0)


def test_instrument_selon_la_duree_et_le_cout():
    assert choisir_instrument("achat", 30, 0.08)[0] == "comptant"      # plus de deux semaines
    assert choisir_instrument("achat", 10, 0.08)[0] == "perpetuel"     # court, funding de 0,04 R < 0,15 R
    assert choisir_instrument("achat", 14, 0.01)[0] == "comptant"      # funding de 0,40 R absorbe le gain espéré
    assert choisir_instrument("vente", 30, 0.08)[0] == "echeance"
    assert choisir_instrument("vente", 7, 0.08)[0] == "perpetuel"


def test_informations_levier():
    info = informations_levier("achat", 0.07, 30)
    assert info["levier_max"] == 2.0 and info["instrument"] == "comptant"
    assert info["liquidation_sur_stop"] > 3          # la liquidation est plus de 3 fois plus loin que le stop
    assert any("isolée" in r for r in info["regles"])


# ------------------------------------------------------------------ risque
def test_taille_position_exemple():
    montant, risque = taille_position(10_000, "B", 0.08)
    assert risque == pytest.approx(0.0025)
    assert montant == pytest.approx(10_000 * 0.0025 / (0.08 + 0.002))


def test_reducteurs_cumules():
    assert taille_position(1, "B", 0.1)[1] == pytest.approx(0.0025)
    assert taille_position(1, "B", 0.1, marche_baissier=True)[1] == pytest.approx(0.00125)
    assert taille_position(1, "B", 0.1, marche_baissier=True, filtre_contre=True)[1] == pytest.approx(0.000625)
    assert taille_position(1, "B", 0.1, marche_baissier=True, filtre_contre=True, repli=0.10)[1] == pytest.approx(0.0003125)


def test_repli_de_20_pour_cent_arrete_les_nouveaux_trades():
    assert taille_position(1000, "B", 0.1, repli=0.20) == (0.0, 0.0)
    assert taille_position(1000, "B", 0.1, repli=0.35) == (0.0, 0.0)


def test_niveau_c_ou_inconnu_ne_prend_aucun_risque():
    for n in ("C", "non évalué", ""):
        assert taille_position(1000, n, 0.1) == (0.0, 0.0)
        assert risque_trade(n) == (0.0, [])


def test_plafond_du_risque_total_ouvert():
    assert taille_position(1, "B", 0.1, risque_ouvert=0.0075)[1] == pytest.approx(0.0025)
    assert taille_position(1, "B", 0.1, risque_ouvert=0.0090)[1] == pytest.approx(0.0010)
    assert taille_position(1, "B", 0.1, risque_ouvert=0.0100)[1] == 0.0
    assert taille_position(1, "B", 0.1, risque_ouvert=0.0200)[1] == 0.0  # jamais négatif


def test_risque_trade_nomme_les_reducteurs():
    r, red = risque_trade("B", marche_baissier=True, filtre_contre=True)
    assert r == pytest.approx(0.000625)
    assert red == ["marché baissier", "filtre contraire"]
    assert risque_trade("B", repli=0.12)[1] == ["capital sous son plus haut"]
    assert risque_trade("A")[0] == pytest.approx(0.005)  # aucun signal de niveau A aujourd'hui, mais la règle existe


def test_distance_stop_invalide():
    with pytest.raises(ValueError):
        taille_position(1000, "B", 0)


# ------------------------------------------------------------------ formats (maquette)
def test_formats_comme_la_maquette():
    assert fmt_prix(50000) == "50\u202f000 $"
    assert fmt_prix(104) == "104,00 $"
    assert fmt_prix(9.6) == "9,60 $"
    assert fmt_prix(1.22) == "1,220 $"
    assert fmt_prix(0.124) == "0,1240 $"
    assert fmt_r(0.64) == "+0,64 R"
    assert fmt_r(-1.05) == "−1,05 R"
    assert fmt_r(0) == "0,00 R"
    assert fmt_r(-0.001) == "0,00 R"  # pas de « −0,00 »
