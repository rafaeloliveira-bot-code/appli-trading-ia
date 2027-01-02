"""Instantané JSON : contrat, champs interdits, cohérence des identifiants et des séries, textes sûrs, aucun NaN."""
import json
from zoneinfo import ZoneInfo

import pytest

from appli import instantane as inst
from appli import notifications as n

PARIS = ZoneInfo("Europe/Paris")
CLES_INTERDITES = {"taille", "montant", "quantite", "levier_choisi", "levier_defaut", "position_size", "taille_position_valeur"}


def _parcours(x):
    """Toutes les clés de tous les dictionnaires, à toute profondeur."""
    if isinstance(x, dict):
        for k, v in x.items():
            yield k
            yield from _parcours(v)
    elif isinstance(x, list):
        for v in x:
            yield from _parcours(v)


def test_aller_retour_json_sans_nan(instantane):
    texte = json.dumps(instantane, allow_nan=False, ensure_ascii=False)  # lève une erreur au moindre NaN ou infini
    assert json.loads(texte) == instantane


def test_la_taille_reste_raisonnable(instantane):
    assert len(inst.en_json(instantane).encode("utf-8")) < 2_500_000


def test_les_cles_du_contrat_sont_la(instantane):
    for cle in ("meta", "drapeaux", "regle", "jours", "trades", "actifs", "signaux_actifs", "catalogue", "ecartes", "bilans",
                "messages", "alertes", "assistant", "levier_regles", "apprendre"):
        assert cle in instantane, cle


def test_aucun_champ_de_taille_de_position_ni_de_levier_prerempli(instantane):
    assert not (set(_parcours(instantane)) & CLES_INTERDITES)


def test_les_verrous_juridiques_sont_fermes(instantane):
    d = instantane["drapeaux"]
    assert d["taille_position_visible"] is False
    assert d["ventes_a_decouvert"] is False
    assert "Aucun ordre" in instantane["meta"]["textes"]["aucun_ordre"] or "ordre" in instantane["meta"]["textes"]["aucun_ordre"]


def test_les_donnees_sont_annoncees_comme_fictives(instantane):
    m = instantane["meta"]
    assert m["donnees"] == "fictives" and m["mode"] == "simulation"
    assert "fictif" in m["textes"]["donnees_fictives"].lower() and "aucune donnée de marché réelle" in m["textes"]["donnees_fictives"]


def test_le_registre_annonce_est_intact(instantane):
    r = instantane["meta"]["registre"]
    assert r["ok"] is True and r["erreur"] is None and r["lignes"] > 1000 and len(r["tete"]) >= 8


def test_les_jours_sont_croissants_et_se_terminent_au_jour_courant(instantane):
    jours = [j["jour"] for j in instantane["jours"]]
    assert jours == sorted(set(jours)) and len(jours) == 45
    assert jours[-1] == instantane["meta"]["jour_courant"]


def test_les_identifiants_renvoient_a_des_trades_qui_existent(instantane):
    ids = set(instantane["trades"])
    for j in instantane["jours"]:
        assert set(j["propositions"]) <= ids
    for m in instantane["messages"]:
        assert m["trade"] is None or m["trade"] in ids, m["id"]
        v = m.get("vers") or {}
        assert "trade" not in v or v["trade"] in ids, m["id"]
    R = instantane["assistant"]["reponses"]
    assert set(R["trade"]) <= ids
    assert set(R["jour"]) <= {j["jour"] for j in instantane["jours"]}


def test_les_messages_sont_de_types_connus_et_sans_doublon(instantane):
    ms = instantane["messages"]
    assert len({m["id"] for m in ms}) == len(ms)
    assert {m["type"] for m in ms} <= set(n.IDS_TYPES)
    for m in ms:
        assert m["portee"] == n.PORTEE[m["type"]]


def test_le_resume_du_dimanche_part_a_8h_heure_de_paris(instantane):
    resumes = [m for m in instantane["messages"] if m["type"] == "digest"]
    assert resumes
    import pandas as pd
    for m in resumes:
        local = pd.Timestamp(m["cree_le"]).tz_convert(PARIS)
        assert (local.weekday(), local.hour, local.minute) == (6, 8, 0), m["id"]


def test_aucun_message_les_jours_sans_proposition(instantane):
    """« Rien à signaler » n'est jamais notifié : les messages « new » correspondent chacun à un jour avec proposition."""
    avec = {j["jour"] for j in instantane["jours"] if j["propositions"]}
    import pandas as pd
    for m in instantane["messages"]:
        if m["type"] == "new":
            assert pd.Timestamp(m["cree_le"]).tz_convert(PARIS).strftime("%Y-%m-%d") in avec, m["id"]


def test_les_six_types_d_alerte_sont_decrits_et_aucun_n_est_actif_par_defaut(instantane):
    types = instantane["alertes"]["types"]
    assert [t["id"] for t in types] == list(n.IDS_TYPES)
    assert not any(n.prefs_defaut()["alertes"].values())
    assert n.prefs_defaut()["calme"] is True


def test_le_bilan_tout_compte_les_trades_termines_et_donne_la_marge(instantane, simulation):
    b = instantane["bilans"]["all"]
    assert b["n"] == len(simulation.journal.fermes())
    assert b["trop_peu"] is (b["n"] < 100)
    assert "marge" in b["marge_texte"]
    assert b["texte_trop_peu"] and "une fois sur trois" in b["texte_trop_peu"]
    assert instantane["bilans"]["30"]["trop_peu"] is True


def test_les_trades_detailles_ont_des_series_coherentes(instantane):
    detailles = [t for t in instantane["trades"].values() if "lectures" in t]
    assert detailles
    for t in detailles:
        assert t["statut"] in {"termine", "expiree", "ouvert", "proposee"}
        assert t["sens"] == "achat" and t["stop_initial"] < t["entree"]
        assert t["compte"]["pour"] + t["compte"]["contre"] + t["compte"].get("neutres", 0) >= 0


def test_les_lectures_de_signaux_ont_un_etat_et_une_source(instantane):
    etats = {"Pour", "Neutre", "Contre", "Risque", "Indisponible"}
    for sa in instantane["signaux_actifs"].values():
        assert len(sa["lectures"]) == 10
        for l in sa["lectures"]:
            assert l["etat"] in etats
            assert l["source"] in {"calcul sur les prix", "simulé"}


def test_les_regles_de_levier_ne_remplissent_rien(instantane):
    assert len(instantane["levier_regles"]) == 5
    texte = json.dumps(instantane["levier_regles"], ensure_ascii=False).lower()
    assert "isolée" in texte or "isole" in texte


def test_chaque_actif_donne_ses_variations_sur_24_heures_et_7_jours(instantane, simulation):
    """Les variations se lisent comme le prix : clôture de la dernière bougie terminée, 24 h et 7 jours avant l'instant du calcul."""
    import pandas as pd

    marche = simulation.marche
    instant = pd.Timestamp(simulation.journal.calculs[-1]["instant"])
    p0, p24, p7 = marche.prix(instant), marche.prix(instant - pd.Timedelta(hours=24)), marche.prix(instant - pd.Timedelta(days=7))
    assert len(instantane["actifs"]) == 20
    for a in instantane["actifs"]:
        c = marche.col(a["symbole"])
        assert a["prix"] == pytest.approx(float(p0[c]), rel=1e-6)
        assert a["var_24h"] == pytest.approx(float(p0[c] / p24[c] - 1), abs=1e-6), a["symbole"]
        assert a["var_7j"] == pytest.approx(float(p0[c] / p7[c] - 1), abs=1e-6), a["symbole"]
        assert -0.9 < a["var_24h"] < 5 and -0.9 < a["var_7j"] < 5, "une variation plausible, en fraction (0,02 = +2 %)"


def test_la_variation_est_vide_plutot_que_fausse_quand_le_prix_de_depart_manque():
    assert inst.variation(110.0, 100.0) == pytest.approx(0.10)
    assert inst.variation(90.0, 100.0) == pytest.approx(-0.10)
    for avant in (0.0, -1.0, float("nan"), float("inf")):
        assert inst.variation(100.0, avant) is None
    assert inst.variation(float("nan"), 100.0) is None
