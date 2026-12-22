"""Vie d'un trade sur des marchés construits à la main : on connaît d'avance chaque résultat."""
import pandas as pd
import pytest

from appli.moteur import cycle
from appli.moteur.cycle import resultat_r
from conftest import FauxIndicateurs, marche_synthetique, plat, proposition

DEBUT = "2026-01-01"  # un jeudi ; le jour 4 (index) est le 5 janvier


def marche_avec(barres: dict, jours: int = 9, base: float = 98.0):
    """Marché plat à `base`, avec des bougies particulières : {(jour, heure_utc): (o, h, l, c)}. Jour 0 = 1er janvier."""
    liste = plat(base, 24 * jours)
    for (j, h), b in barres.items():
        liste[j * 24 + h] = b
    return marche_synthetique(liste, debut=DEBUT)


def instant(jour: int, heure: int) -> pd.Timestamp:
    return pd.Timestamp(DEBUT, tz="UTC") + pd.Timedelta(days=jour, hours=heure)


def ouvrir(journal, **kw):
    p = proposition(**kw)
    journal.creer(p)
    if p["entree_immediate"]:
        journal.evenement(p["id"], "entree", p["cree_le"], {"prix": p["entree"], "prevu": p["entree"], "glissement_r": 0.0, "immediate": True})
    return p


def avancer(journal, marche, a_jour=5, a_heure=23):
    return cycle.avancer(journal, marche, instant(4, 8), instant(a_jour, a_heure), mode="simulation")


def test_resultat_r():
    r = resultat_r(1, 100.0, 130.0, 100.0, 90.0, 0.002)
    assert r["r_brut"] == pytest.approx(3.0) and r["frais_r"] == pytest.approx(0.02) and r["r_net"] == pytest.approx(2.98)
    # entrée au-dessus du niveau prévu : l'écart se paie, 1 R reste le risque PRÉVU
    assert resultat_r(1, 103.0, 130.0, 100.0, 90.0, 0.002)["r_brut"] == pytest.approx(2.7)
    assert resultat_r(1, 100.0, 90.0, 100.0, 90.0, 0.002)["r_net"] == pytest.approx(-1.02)
    with pytest.raises(ValueError):
        resultat_r(1, 100.0, 90.0, 100.0, 100.0, 0.002)


def test_entree_par_ordre_en_attente(journal):
    m = marche_avec({(4, 10): (98.0, 101.0, 97.5, 100.5)})
    p = ouvrir(journal)
    evts = avancer(journal, m)
    e = journal.etats[p["id"]]
    assert e["statut"] == "ouvert" and e["prix_entree"] == 100.0
    assert e["entre_le"] == "2026-01-05T11:00:00Z"  # daté de la fin de la bougie où ça s'est passé
    assert [x["type"] for x in evts] == ["entree"]


def test_entree_avec_ecart_a_l_ouverture(journal):
    m = marche_avec({(4, 10): (103.0, 104.0, 102.0, 103.5)})
    p = ouvrir(journal)
    avancer(journal, m)
    ev = journal.evenements[p["id"]][0]
    assert ev["prix"] == 103.0 and ev["glissement_r"] == pytest.approx(0.3)


def test_expiration_a_15h_et_aucune_entree_apres(journal):
    # le prix n'atteint 100 qu'à 15:00 (heure de Paris) = 14:00 UTC : trop tard
    m = marche_avec({(4, 14): (98.0, 105.0, 98.0, 104.0)})
    p = ouvrir(journal)
    evts = avancer(journal, m)
    e = journal.etats[p["id"]]
    assert e["statut"] == "expiree" and e["prix_entree"] is None and e["r_net"] is None
    assert e["expiree_le"] == "2026-01-05T14:00:00Z"
    assert [x["type"] for x in evts] == ["expiree"]
    assert p["id"] not in journal.vivants and journal.fermes("simulation") == []
    with pytest.raises(ValueError):  # un trade terminé n'a plus d'évènement
        journal.evenement(p["id"], "stop_remonte", instant(5, 9), {"nouveau": 95.0})


def test_stop_touche(journal):
    m = marche_avec({(4, 10): (98.0, 101.0, 97.5, 100.5), (4, 16): (100.0, 100.0, 89.0, 92.0)})
    p = ouvrir(journal)
    avancer(journal, m)
    e = journal.etats[p["id"]]
    assert e["statut"] == "termine"
    assert e["sortie"]["prix"] == 90.0 and e["sortie"]["gap"] is False
    assert e["r_net"] == pytest.approx(-1.02)
    assert e["sortie_le"] == "2026-01-05T17:00:00Z"


def test_stop_franchi_a_l_ouverture(journal):
    m = marche_avec({(4, 10): (98.0, 101.0, 97.5, 100.5), (4, 16): (85.0, 86.0, 84.0, 85.5)})
    p = ouvrir(journal)
    avancer(journal, m)
    e = journal.etats[p["id"]]
    assert e["sortie"]["prix"] == 85.0 and e["sortie"]["gap"] is True
    assert e["r_net"] == pytest.approx(-1.52)  # pire que −1 R : l'écart se paie


def test_meme_bougie_on_suppose_le_pire(journal):
    m = marche_avec({(4, 10): (98.0, 101.0, 89.0, 95.0)})
    p = ouvrir(journal)
    evts = avancer(journal, m)
    e = journal.etats[p["id"]]
    assert [x["type"] for x in evts] == ["entree", "sortie"]
    assert e["sortie"]["meme_bougie"] is True and e["r_net"] == pytest.approx(-1.02)


def test_ouverture_immediate_puis_stop(journal):
    m = marche_avec({(4, 12): (100.0, 100.0, 89.5, 91.0)}, base=100.0)
    p = ouvrir(journal, immediat=True)
    assert journal.etats[p["id"]]["statut"] == "ouvert" and journal.etats[p["id"]]["entre_le"] == p["cree_le"]
    avancer(journal, m)
    assert journal.etats[p["id"]]["r_net"] == pytest.approx(-1.02)


def test_rien_ne_se_passe_si_le_stop_n_est_pas_touche(journal):
    m = marche_avec({}, base=100.0)
    p = ouvrir(journal, immediat=True)
    assert avancer(journal, m) == []
    assert journal.etats[p["id"]]["statut"] == "ouvert"


def jours_plats(prix_du_jour: dict, base=108.0, jours=12):
    """Marché où le prix reste identique pendant toute une journée : {index du jour : prix}."""
    barres = {(j, h): (p, p, p, p) for j, p in prix_du_jour.items() for h in range(24)}
    return marche_avec(barres, jours=jours, base=base)


def test_stop_suiveur_monte_et_ne_redescend_jamais(journal):
    # entrée immédiate à 100 le 5 janvier ; stop 94 = 100 − 3 × ATR(2) ; le prix de chaque jour est aussi sa clôture
    m = jours_plats({4: 110.0, 5: 105.0, 6: 120.0, 7: 118.0, 8: 118.0})
    p = ouvrir(journal, immediat=True, entree=100.0, stop=94.0, k=3.0)
    ind = FauxIndicateurs(2.0)
    for jour in (5, 6, 7, 8):  # calculs de 09:00 du 6, 7, 8 et 9 janvier
        cycle.avancer(journal, m, None, instant(jour, 8), mode="simulation")
        cycle.mettre_a_jour_stops(journal, m, ind, instant(jour, 8), mode="simulation")
    montees = [e for e in journal.evenements[p["id"]] if e["type"] == "stop_remonte"]
    # 6 janv. : plus haut des clôtures 110 → 104 ; 7 janv. : clôture 105 < 110, rien ; 8 janv. : 120 → 114 ; 9 janv. : 118 < 120, rien
    assert [round(e["nouveau"], 6) for e in montees] == [104.0, 114.0]
    assert [e["ancien"] for e in montees] == [94.0, 104.0]
    assert journal.etats[p["id"]]["stop_actuel"] == 114.0
    assert journal.etats[p["id"]]["statut"] == "ouvert"
    suivis = [e for e in journal.evenements[p["id"]] if e["type"] == "suivi_jour"]
    assert [e["bougies"][-1]["jour"] for e in suivis] == ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"]


def test_stop_suiveur_deja_franchi_ferme_au_prix_du_moment(journal):
    # clôture du 5 à 110 → nouveau stop 104 ; mais le prix est déjà redescendu à 103 à 09:00 le 6
    m = marche_avec({(4, 23): (110.0, 110.0, 110.0, 110.0), **{(5, h): (103.0, 103.0, 103.0, 103.0) for h in range(0, 24)}}, base=108.0)
    p = ouvrir(journal, immediat=True, entree=100.0, stop=94.0, k=3.0)
    cycle.avancer(journal, m, None, instant(5, 8), mode="simulation")
    cycle.mettre_a_jour_stops(journal, m, FauxIndicateurs(2.0), instant(5, 8), mode="simulation")
    e = journal.etats[p["id"]]
    assert e["statut"] == "termine" and e["sortie"]["motif"] == "stop_suiveur" and e["sortie"]["prix"] == 103.0
    assert e["sortie"]["r_brut"] == pytest.approx(0.5)


def test_rejouer_une_periode_ne_double_rien_et_ne_declenche_pas_a_tort(journal):
    # le 5 janv., le prix passe à 100 (au-dessus du stop initial 94, sous le stop relevé 104 du 6 janv.)
    m = marche_avec({(4, 23): (110.0, 110.0, 110.0, 110.0), (5, 3): (101.0, 101.0, 100.0, 101.0)}, base=108.0)
    p = ouvrir(journal, immediat=True, entree=100.0, stop=94.0, k=3.0)
    cycle.avancer(journal, m, None, instant(5, 8), mode="simulation")
    cycle.mettre_a_jour_stops(journal, m, FauxIndicateurs(2.0), instant(5, 8), mode="simulation")
    n = len(journal.evenements[p["id"]])
    assert journal.etats[p["id"]]["stop_actuel"] == 104.0
    # on rejoue depuis l'ouverture (reprise après une panne) : aucun évènement de plus, aucune sortie à tort
    assert cycle.avancer(journal, m, instant(4, 8), instant(5, 8), mode="simulation") == []
    assert cycle.avancer(journal, m, None, instant(5, 8), mode="simulation") == []
    assert len(journal.evenements[p["id"]]) == n and journal.etats[p["id"]]["statut"] == "ouvert"


def test_bougies_depuis_minuit_pile_et_partiel(journal):
    m = marche_avec({}, base=100.0)
    # instant(4, 0) = 5 janvier 00:00 : le 4 est complet, le 5 n'a pas commencé
    b = cycle.bougies_depuis(m, "AAA", pd.Timestamp("2026-01-04", tz="UTC"), instant(4, 0))
    assert [x["jour"] for x in b] == ["2026-01-04"]
    b = cycle.bougies_depuis(m, "AAA", pd.Timestamp("2026-01-04", tz="UTC"), instant(4, 8))
    assert [(x["jour"], x["partielle"]) for x in b] == [("2026-01-04", False), ("2026-01-05", True)]
