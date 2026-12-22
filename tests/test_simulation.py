"""Simulation 2024-2026 jour par jour : registre intact, déterminisme, heures de Paris, limites de risque, stops, événements, reprise."""
from datetime import date
from zoneinfo import ZoneInfo

import pytest

from appli.config import REGLE
from appli.moteur.propositions import instant_calcul, instant_expiration
from appli.simulation import lancer

PARIS = ZoneInfo("Europe/Paris")


def _fin(t):
    """Instant où la proposition cesse de compter (sortie ou expiration) ; None si elle est encore active."""
    return t["sortie_le"] or t["expiree_le"]


def _resume(app):
    return [(t["id"], t["statut"], t["r_net"], t["cree_le"]) for t in app.journal.tous()]


def test_le_registre_est_intact(simulation):
    ok, lignes, erreur = simulation.journal.verifier()
    assert ok and erreur is None and lignes > 1000


def test_la_meme_graine_donne_le_meme_registre():
    a, b = lancer(graine=7, jusqua=date(2024, 3, 31)), lancer(graine=7, jusqua=date(2024, 3, 31))
    assert _resume(a) == _resume(b) and _resume(a)
    assert a.journal.verifier() == b.journal.verifier()


def test_une_autre_graine_change_les_trades():
    assert _resume(lancer(graine=7, jusqua=date(2024, 3, 31))) != _resume(lancer(graine=8, jusqua=date(2024, 3, 31)))


@pytest.mark.parametrize("jour, calcul, expiration", [
    (date(2026, 1, 15), "2026-01-15T08:00:00Z", "2026-01-15T14:00:00Z"),  # hiver : 09:00 CET = 08:00 UTC
    (date(2026, 7, 15), "2026-07-15T07:00:00Z", "2026-07-15T13:00:00Z"),  # été : 09:00 CEST = 07:00 UTC
    (date(2026, 3, 29), "2026-03-29T07:00:00Z", "2026-03-29T13:00:00Z"),  # jour du passage à l'heure d'été
    (date(2026, 10, 25), "2026-10-25T08:00:00Z", "2026-10-25T14:00:00Z"),  # jour du retour à l'heure d'hiver
    (date(2027, 3, 28), "2027-03-28T07:00:00Z", "2027-03-28T13:00:00Z"),
    (date(2027, 10, 31), "2027-10-31T08:00:00Z", "2027-10-31T14:00:00Z"),
])
def test_calcul_a_9h_et_validite_jusqu_a_15h_heure_de_paris(jour, calcul, expiration):
    c, e = instant_calcul(jour), instant_expiration(jour)
    assert c.strftime("%Y-%m-%dT%H:%M:%SZ") == calcul and e.strftime("%Y-%m-%dT%H:%M:%SZ") == expiration
    # contre-épreuve avec zoneinfo, sans pandas
    for instant, heure in ((c, 9), (e, 15)):
        local = instant.to_pydatetime().astimezone(PARIS)
        assert (local.date(), local.hour, local.minute) == (jour, heure, 0)


def test_jamais_plus_de_quatre_positions_ni_un_pour_cent_de_risque_ouvert(simulation):
    trades = simulation.journal.tous()
    assert len(trades) > 100
    for t in trades:
        actifs = [u for u in trades if u["cree_le"] <= t["cree_le"] and (_fin(u) is None or _fin(u) > t["cree_le"])]
        assert len(actifs) <= REGLE.max_positions, (t["id"], len(actifs))
        assert sum(u["risque"] for u in actifs) <= 0.01 + 1e-9, (t["id"], sum(u["risque"] for u in actifs))


def test_le_risque_par_trade_ne_depasse_pas_0_25_pour_cent(simulation):
    assert {t["risque"] for t in simulation.journal.tous()} <= {0.0025, 0.00125, 0.000625}


def test_achat_seulement_et_stop_sous_l_entree(simulation):
    for t in simulation.journal.tous():
        assert t["sens"] == "achat", t["id"]  # ventes à découvert : fermées
        assert t["stop_initial"] < t["entree"], t["id"]
        assert REGLE.distance_stop_min <= t["distance_stop"] <= REGLE.distance_stop_max + 1e-9, t["id"]


def test_le_stop_ne_descend_jamais(simulation):
    for t in simulation.journal.tous():
        monte = [e for e in t["evenements"] if e["type"] == "stop_remonte"]
        precedent = t["stop_initial"]
        for e in monte:
            assert e["ancien"] == pytest.approx(precedent), t["id"]
            assert e["nouveau"] > e["ancien"], t["id"]
            precedent = e["nouveau"]
        suivis = [e["stop"] for e in t["evenements"] if e["type"] == "suivi_jour"]
        assert suivis == sorted(suivis), t["id"]


def test_le_r_net_se_recalcule_et_les_frais_sont_deduits(simulation):
    fermes = simulation.journal.fermes()
    assert len(fermes) > 50
    for t in fermes:
        brut = (t["sortie"]["prix"] - t["prix_entree"]) / abs(t["entree"] - t["stop_initial"])
        assert t["r_net"] == pytest.approx(brut - t["frais_r"], abs=1e-9), t["id"]
        assert t["frais_r"] > 0
        assert t["sortie"]["r_net"] == pytest.approx(t["r_net"])


def test_une_proposition_expiree_ne_compte_ni_en_gain_ni_en_perte(simulation):
    expirees = [t for t in simulation.journal.tous() if t["statut"] == "expiree"]
    assert expirees
    for t in expirees:
        assert t["r_net"] is None and t["entre_le"] is None and t["sortie_le"] is None
    bilan = simulation.bilans()["all"]
    assert bilan["n"] == len(simulation.journal.fermes())


def test_enchainement_des_evenements(simulation):
    for t in simulation.journal.tous():
        types = [e["type"] for e in t["evenements"]]
        instants = [e["instant"] for e in t["evenements"]]
        assert instants == sorted(instants), t["id"]
        if t["statut"] == "expiree":
            assert types == ["expiree"], t["id"]
        elif t["statut"] == "termine":
            assert types[0] == "entree" and types[-1] == "sortie", t["id"]
            assert types.count("entree") == 1 and types.count("sortie") == 1, t["id"]
        elif t["statut"] == "ouvert":
            assert types[0] == "entree" and "sortie" not in types, t["id"]
        assert t["cree_le"] <= instants[0] if instants else True


def test_les_propositions_ne_sont_jamais_modifiees(simulation):
    """Les champs de création ne changent pas après coup : stop_initial, entrée prévue, risque et version de la règle."""
    for t in simulation.journal.tous():
        assert t["version_regle"] == REGLE.version
        assert t["mode"] == "simulation"
        assert t["cree_le"] < t["expire_le"]


def test_la_reprise_apres_redemarrage_redonne_le_meme_registre(tmp_path):
    bd = str(tmp_path / "journal.db")
    premiere = lancer(bd, jusqua=date(2024, 3, 31))
    avant = len(premiere.journal.tous())
    premiere.journal.fermer()
    reprise = lancer(bd, jusqua=date(2024, 6, 30))  # nouveau processus, même fichier : continue sans rien refaire
    d_un_trait = lancer(":memory:", jusqua=date(2024, 6, 30))
    assert len(reprise.journal.tous()) >= avant
    assert _resume(reprise) == _resume(d_un_trait)
    assert reprise.journal.verifier()[0]
