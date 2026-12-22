"""Messages et alertes : six types, tout désactivé au départ, heures calmes (22:00–08:00, Paris), une alerte par calcul."""
import pandas as pd
import pytest

from appli import notifications as n
from conftest import proposition

FINE = "\u202f"  # espace fine insécable (toLocaleString fr-FR), utilisée par la maquette dans « 50 000 $ »


def ts(s: str) -> pd.Timestamp:
    return pd.Timestamp(s)


def prefs(**choix) -> dict:
    """Toutes les alertes activées, sauf celles que l'on coupe : prefs(raise_=False)."""
    p = n.prefs_defaut()
    p["alertes"] = {i: True for i in n.IDS_TYPES}
    for k, v in choix.items():
        if k == "calme":
            p["calme"] = v
        else:
            p["alertes"][k.rstrip("_")] = v
    return p


def trade(journal, actif="LINK", jour="20261213", decl="T", **kw):
    """Une proposition enregistrée dans le journal, pour que les messages d'évènements retrouvent le trade."""
    p = proposition(id_=f"{jour}-{actif}-{decl}", actif=actif, decl=decl, **kw)
    journal.creer(p)
    return p


# ---------------------------------------------------------------------- réglages
def test_tout_est_desactive_au_depart():
    d = n.prefs_defaut()
    assert set(d["alertes"]) == {"new", "raise", "stop", "exp", "suspend", "digest"}  # les six types du document, pas un de plus
    assert not any(d["alertes"].values())
    assert d["calme"] is True
    assert n.IDS_TYPES == ("new", "raise", "stop", "exp", "suspend", "digest")


def test_les_reglages_par_defaut_ne_sont_pas_partages():
    a = n.prefs_defaut()
    a["alertes"]["new"] = True
    assert n.prefs_defaut()["alertes"]["new"] is False


def test_seuls_stop_remonte_et_trade_termine_sont_reserves_aux_suivis():
    assert {i for i, p in n.PORTEE.items() if p == "suivis"} == {"raise", "stop"}
    assert {i for i, p in n.PORTEE.items() if p == "tous"} == {"new", "exp", "suspend", "digest"}


@pytest.mark.parametrize("entree", [None, "oups", 5, [], [("alertes", {"new": True})], {}])
def test_prefs_valides_entree_inutilisable_donne_les_valeurs_par_defaut(entree):
    assert n.prefs_valides(entree) == n.prefs_defaut()


def test_prefs_valides_ignore_les_types_inconnus_et_garde_les_connus():
    p = n.prefs_valides({"alertes": {"new": True, "prix_btc": True, "digest": True}})
    assert p["alertes"]["new"] and p["alertes"]["digest"]
    assert "prix_btc" not in p["alertes"]  # pas d'alerte de prix, même si le client en demande une
    assert set(p["alertes"]) == set(n.IDS_TYPES)


def test_une_valeur_qui_n_est_pas_un_booleen_n_active_rien():
    """Rien ne s'active par accident : seul `true` active une alerte."""
    p = n.prefs_valides({"alertes": {"new": "oui", "raise": 1, "stop": "true", "exp": [True], "suspend": {"a": 1}, "digest": True}})
    assert [i for i, v in p["alertes"].items() if v] == ["digest"]


@pytest.mark.parametrize("alertes", ["oups", [1, 2], 5, True])
def test_prefs_valides_alertes_mal_formees_ne_plantent_pas(alertes):
    assert n.prefs_valides({"alertes": alertes}) == n.prefs_defaut()


def test_calme_ne_se_coupe_que_par_un_faux_explicite():
    assert n.prefs_valides({"calme": False})["calme"] is False
    for bizarre in (0, None, "non", "false", [], {}):
        assert n.prefs_valides({"calme": bizarre})["calme"] is True  # dans le doute, pas d'alerte la nuit


def test_prefs_valides_ne_modifie_pas_son_argument():
    brut = {"alertes": {"new": True, "x": 1}, "calme": False}
    copie = {"alertes": dict(brut["alertes"]), "calme": brut["calme"]}
    n.prefs_valides(brut)
    assert brut == copie


# ---------------------------------------------------------------------- heures calmes
@pytest.mark.parametrize("instant, calme", [
    ("2026-12-13T20:59:59Z", False),  # 21:59:59 à Paris (hiver, UTC+1)
    ("2026-12-13T21:00:00Z", True),   # 22:00
    ("2026-12-14T06:59:59Z", True),   # 07:59:59
    ("2026-12-14T07:00:00Z", False),  # 08:00
    ("2026-07-13T19:59:59Z", False),  # 21:59:59 à Paris (été, UTC+2)
    ("2026-07-13T20:00:00Z", True),   # 22:00
    ("2026-07-14T05:59:59Z", True),   # 07:59:59
    ("2026-07-14T06:00:00Z", False),  # 08:00
    ("2026-12-14T11:00:00Z", False),  # midi
    ("2026-12-14T00:00:00Z", True),   # 01:00 à Paris
])
def test_heures_calmes_de_22h_a_8h_heure_de_paris(instant, calme):
    assert n.en_heures_calmes(ts(instant), n.prefs_defaut()) is calme


def test_sans_heures_calmes_rien_n_est_retenu():
    p = prefs(calme=False)
    for instant in ("2026-12-13T22:30:00Z", "2026-12-14T02:00:00Z", "2026-07-14T04:00:00Z"):
        assert n.en_heures_calmes(ts(instant), p) is False
        assert n.heure_d_envoi(ts(instant), p) == ts(instant)


@pytest.mark.parametrize("instant, envoi", [
    ("2026-12-14T09:00:00Z", "2026-12-14T09:00:00Z"),  # 10:00 à Paris : tout de suite
    ("2026-12-13T21:30:00Z", "2026-12-14T07:00:00Z"),  # 22:30 hiver → lendemain 08:00 = 07:00 UTC
    ("2026-12-14T06:30:00Z", "2026-12-14T07:00:00Z"),  # 07:30 hiver → le matin même
    ("2026-07-13T20:30:00Z", "2026-07-14T06:00:00Z"),  # 22:30 été → 08:00 = 06:00 UTC
    ("2026-07-14T05:00:00Z", "2026-07-14T06:00:00Z"),  # 07:00 été
    ("2026-12-13T23:00:00Z", "2026-12-14T07:00:00Z"),  # minuit passé
])
def test_une_alerte_de_nuit_part_a_8h_heure_de_paris(instant, envoi):
    assert n.heure_d_envoi(ts(instant), n.prefs_defaut()) == ts(envoi)


@pytest.mark.parametrize("instant, envoi", [
    ("2026-03-28T22:30:00Z", "2026-03-29T06:00:00Z"),  # 23:30 CET la veille du changement → 08:00 CEST (UTC+2)
    ("2026-03-29T20:30:00Z", "2026-03-30T06:00:00Z"),  # 22:30 CEST le jour même (journée de 23 h)
    ("2026-03-29T00:30:00Z", "2026-03-29T06:00:00Z"),  # 01:30 CET, avant le saut de 02:00 à 03:00
    ("2026-10-24T21:00:00Z", "2026-10-25T07:00:00Z"),  # 23:00 CEST la veille → 08:00 CET (UTC+1) le lendemain, après le retour à l'heure d'hiver
    ("2026-10-25T21:30:00Z", "2026-10-26T07:00:00Z"),  # 22:30 CET le jour du retour à l'heure d'hiver (journée de 25 h)
    ("2026-10-25T01:30:00Z", "2026-10-25T07:00:00Z"),  # 02:30 CET, seconde fois qu'il est 02:30
])
def test_le_changement_d_heure_ne_decale_pas_l_envoi(instant, envoi):
    assert n.heure_d_envoi(ts(instant), n.prefs_defaut()) == ts(envoi)


@pytest.mark.parametrize("instant", [
    "2026-03-28T22:30:00Z", "2026-03-29T20:30:00Z", "2026-03-29T00:30:00Z", "2026-10-24T21:00:00Z",
    "2026-10-25T21:30:00Z", "2026-10-25T01:30:00Z", "2026-10-25T00:30:00Z", "2027-03-27T23:30:00Z", "2027-10-30T22:00:00Z",
])
def test_l_envoi_tombe_toujours_a_8h_a_paris_verifie_avec_zoneinfo(instant):
    """Vérification indépendante de pandas : l'heure locale de l'envoi est 08:00, quelle que soit la saison."""
    from zoneinfo import ZoneInfo
    quand = n.heure_d_envoi(ts(instant), n.prefs_defaut()).to_pydatetime().astimezone(ZoneInfo("Europe/Paris"))
    assert (quand.hour, quand.minute, quand.second) == (8, 0, 0)


def test_envoi_jamais_avant_le_message_ni_en_heures_calmes():
    """Propriété sur les deux semaines de changement d'heure : toutes les 20 minutes."""
    p = n.prefs_defaut()
    for debut, fin in (("2026-03-27", "2026-03-31"), ("2026-10-23", "2026-10-27")):
        for instant in pd.date_range(debut, fin, freq="20min", tz="UTC"):
            envoi = n.heure_d_envoi(instant, p)
            assert envoi >= instant, f"envoi avant le message : {instant} → {envoi}"
            assert envoi - instant <= pd.Timedelta(hours=11), f"attente trop longue : {instant} → {envoi}"
            assert not n.en_heures_calmes(envoi, p), f"parti en heures calmes : {instant} → {envoi}"
            if envoi != instant:
                assert envoi.tz_convert("Europe/Paris").strftime("%H:%M") == "08:00"


# ---------------------------------------------------------------------- qui reçoit quoi
def msg(type_="new", trade_id=None, cree="2026-12-13T08:00:00Z", groupe=None, mid=None):
    return {"id": mid or f"m-{cree}-{type_}-{trade_id}", "type": type_, "portee": n.PORTEE[type_], "cree_le": cree,
            "groupe": groupe or cree, "titre": f"titre {type_} {trade_id}", "corps": "corps", "trade": trade_id,
            "vers": {"onglet": "history", "vue": "list"}}


def test_concerne_exige_le_type_active():
    assert not n.concerne(msg("new"), n.prefs_defaut(), [])
    assert n.concerne(msg("new"), prefs(), [])
    assert not n.concerne(msg("new"), prefs(new=False), [])


def test_concerne_les_suivis_exigent_un_trade_suivi():
    m = msg("raise", "t1")
    assert not n.concerne(m, prefs(), [])
    assert not n.concerne(m, prefs(), ["t2"])
    assert n.concerne(m, prefs(), ["t1"])
    assert not n.concerne(m, prefs(raise_=False), ["t1"])  # suivi, mais alerte coupée


def test_concerne_digest_et_suspension_n_ont_pas_besoin_de_suivi():
    assert n.concerne(msg("digest"), prefs(), [])
    assert n.concerne(msg("suspend"), prefs(), [])
    assert not n.concerne(msg("digest"), prefs(digest=False), [])


# ---------------------------------------------------------------------- textes (maquette)
def calcul(proposees, instant="2026-12-13T08:00:00Z"):
    return {"instant": instant, "propositions": proposees}


def test_message_d_une_proposition_comme_dans_la_maquette():
    p = proposition(id_="20261213-BTC-T", actif="BTC", entree=50000.0, stop=46500.0, immediat=True,
                    cree="2026-12-13T08:00:00Z", expire="2026-12-13T14:00:00Z")
    [m] = n.messages_propositions(calcul([p]))
    assert m["titre"] == "Nouvelle proposition : BTC · Achat"
    assert m["corps"] == f"Entrée 50{FINE}000 $ · stop 46{FINE}500 $ · valable jusqu'à 15:00"
    assert m["type"] == "new" and m["portee"] == "tous" and m["trade"] == "20261213-BTC-T"
    assert m["vers"] == {"onglet": "today", "jour": "2026-12-13", "trade": "20261213-BTC-T"}


def test_proposition_en_attente_dit_entree_a_partir_de():
    p = proposition(id_="20261213-BTC-T", actif="BTC", entree=50000.0, stop=46500.0, immediat=False,
                    cree="2026-12-13T08:00:00Z", expire="2026-12-13T14:00:00Z")
    [m] = n.messages_propositions(calcul([p]))
    assert m["corps"].startswith(f"Entrée à partir de 50{FINE}000 $")


def test_aucun_message_les_jours_sans_proposition():
    assert n.messages_propositions(calcul([])) == []


def test_plusieurs_propositions_un_seul_message():
    a = proposition(id_="20261213-ADA-T", actif="ADA", entree=0.62, stop=0.5)
    b = proposition(id_="20261213-SOL-M", actif="SOL", entree=104.0, stop=90.0, decl="M")
    msgs = n.messages_propositions(calcul([a, b]))
    assert len(msgs) == 1
    m = msgs[0]
    assert m["titre"] == "2 nouvelles propositions"
    assert m["corps"] == "ADA · Achat, SOL · Achat. Entrées et stops dans l'application."
    assert m["trade"] is None  # plusieurs trades : pas de trade unique à ouvrir
    assert m["vers"]["trade"] == "20261213-ADA-T"


def test_stop_remonte_comme_dans_la_maquette(journal):
    p = trade(journal, "LINK")
    [m] = n.messages_evenements([{"trade": p["id"], "instant": "2026-12-14T08:00:00Z", "type": "stop_remonte", "ancien": 9.0, "nouveau": 9.6}], journal)
    assert m["titre"] == "LINK : stop remonté à 9,60 $"
    assert m["corps"] == "Si vous suivez ce trade, ajustez votre stop."
    assert m["type"] == "raise" and m["portee"] == "suivis" and m["trade"] == p["id"]
    assert m["vers"] == {"onglet": "history", "vue": "list", "trade": p["id"]}


def sortie(trade_id, prix, r_net, motif="stop", gap=False, instant="2026-12-15T10:00:00Z"):
    return {"trade": trade_id, "instant": instant, "type": "sortie", "motif": motif, "prix": prix, "gap": gap, "r_net": r_net}


def test_trade_termine_sur_stop_initial(journal):
    p = trade(journal, "ETH", entree=2000.0, stop=1841.0)
    [m] = n.messages_evenements([sortie(p["id"], 1841.0, -1.05)], journal)
    assert m["titre"] == "ETH : trade terminé, −1,05 R"
    assert m["corps"] == f"Stop touché à 1{FINE}841 $, frais compris."
    assert m["type"] == "stop" and m["portee"] == "suivis"


def test_trade_termine_sur_stop_suiveur(journal):
    p = trade(journal, "SOL", entree=100.0, stop=90.0)  # le stop a été remonté : la sortie n'est plus au stop initial
    [m] = n.messages_evenements([sortie(p["id"], 114.7, 2.3)], journal)
    assert m["titre"] == "SOL : trade terminé, +2,30 R"
    assert m["corps"] == "Sortie au stop suiveur à 114,70 $, frais compris."


def test_trade_termine_par_ouverture_sous_le_stop_et_par_stop_suiveur_franchi(journal):
    p = trade(journal, "ADA", entree=0.62, stop=0.5)
    [gap] = n.messages_evenements([sortie(p["id"], 0.47, -1.3, gap=True)], journal)
    assert gap["corps"] == "Stop franchi à l'ouverture : sortie à 0,4700 $, frais compris."
    [suiveur] = n.messages_evenements([sortie(p["id"], 0.71, 0.4, motif="stop_suiveur", instant="2026-12-16T08:00:00Z")], journal)
    assert suiveur["corps"].startswith("Stop suiveur franchi au calcul : sortie au prix du moment, 0,7100 $")


def test_proposition_expiree_comme_dans_la_maquette(journal):
    p = trade(journal, "SOL")
    [m] = n.messages_evenements([{"trade": p["id"], "instant": "2026-12-13T14:00:00Z", "type": "expiree", "motif": "delai"}], journal)
    assert m["titre"] == "SOL : proposition expirée"
    assert m["corps"] == "Prix d'entrée non atteint. Aucun trade."
    assert m["type"] == "exp" and m["portee"] == "tous"


def test_signal_suspendu_dit_la_regle_des_41_r(journal):
    [m] = n.messages_evenements([{"signal": "T", "instant": "2026-12-20T10:00:00Z", "type": "signal_suspendu", "n": 100, "somme_r": -41.5}], journal)
    assert m["titre"] == "Signal suspendu : Tendance sur 20 cryptos"
    assert "Plus de 41 R perdus sur 100 trades" in m["corps"]
    assert m["type"] == "suspend" and m["trade"] is None
    assert m["vers"] == {"onglet": "history", "vue": "bilan", "periode": "all"}


def test_les_evenements_sans_message_n_en_produisent_pas(journal):
    p = trade(journal, "LINK")
    evts = [{"trade": p["id"], "instant": "2026-12-14T08:00:00Z", "type": "suivi_jour", "bougies": [], "stop": 9.0},
            {"trade": p["id"], "instant": "2026-12-14T08:00:00Z", "type": "entree", "prix": 10.0},
            {"signal": "T", "instant": "2026-12-14T08:00:00Z", "type": "signal_repris"}]
    assert n.messages_evenements(evts, journal) == []


def test_les_identifiants_de_messages_sont_stables_et_distincts(journal):
    p = trade(journal, "LINK")
    e1 = {"trade": p["id"], "instant": "2026-12-14T08:00:00Z", "type": "stop_remonte", "nouveau": 9.6}
    e2 = {"trade": p["id"], "instant": "2026-12-15T08:00:00Z", "type": "stop_remonte", "nouveau": 9.9}
    a, b = n.messages_evenements([e1], journal)["id"] if False else n.messages_evenements([e1], journal)[0], n.messages_evenements([e2], journal)[0]
    assert a["id"] != b["id"]
    assert n.messages_evenements([e1], journal)[0]["id"] == a["id"]  # rejouer un tour redonne les mêmes identifiants (le journal les ignore)


# ---------------------------------------------------------------------- résumé du dimanche
DIMANCHE = ts("2026-12-13T07:00:00Z")  # 08:00 à Paris


def clos(journal, actif, jour, r_net, sortie_le):
    p = trade(journal, actif, jour=jour)
    journal.evenement(p["id"], "entree", f"{sortie_le[:10]}T06:00:00Z", {"prix": 100.0, "prevu": 100.0, "glissement_r": 0.0, "immediate": False})
    journal.evenement(p["id"], "sortie", sortie_le, {"motif": "stop", "prix": 90.0, "gap": False, "meme_bougie": False, "r_brut": r_net, "frais_r": 0.0,
                                                    "r_net": r_net, "bougies": []})
    return p


def ouvert(journal, actif, jour):
    p = trade(journal, actif, jour=jour)
    journal.evenement(p["id"], "entree", f"{jour[:4]}-{jour[4:6]}-{jour[6:]}T10:00:00Z", {"prix": 100.0, "prevu": 100.0, "glissement_r": 0.0, "immediate": False})
    return p


def test_resume_comme_dans_la_maquette(journal):
    clos(journal, "ADA", "20261201", 2.30, "2026-12-08T10:00:00Z")
    clos(journal, "SOL", "20261202", -1.05, "2026-12-11T16:00:00Z")
    ouvert(journal, "LINK", "20261209")
    m = n.message_resume(journal, DIMANCHE, "simulation", "v1.0")
    assert m["titre"] == "Résumé de la semaine"
    assert m["corps"] == "2 trades terminés, total +1,25 R. LINK est toujours en cours."
    assert m["type"] == "digest" and m["portee"] == "tous"
    assert m["vers"] == {"onglet": "history", "vue": "bilan", "periode": "30"}
    assert m["cree_le"] == "2026-12-13T07:00:00Z"


def test_resume_rien_a_dire_donne_none(journal):
    assert n.message_resume(journal, DIMANCHE, "simulation", "v1.0") is None
    clos(journal, "ADA", "20261120", 1.0, "2026-12-01T10:00:00Z")  # terminé il y a plus d'une semaine : hors résumé
    assert n.message_resume(journal, DIMANCHE, "simulation", "v1.0") is None


def test_resume_fenetre_de_sept_jours_bornes_exactes(journal):
    clos(journal, "ADA", "20261201", 1.0, "2026-12-06T07:00:00Z")  # pile 7 jours avant : exclu
    clos(journal, "SOL", "20261202", 2.0, "2026-12-13T07:00:00Z")  # pile à l'instant du résumé : inclus
    m = n.message_resume(journal, DIMANCHE, "simulation", "v1.0")
    assert m["corps"].startswith("1 trade terminé, total +2,00 R.")


def test_resume_sans_trade_termine_mais_un_en_cours(journal):
    ouvert(journal, "LINK", "20261209")
    ouvert(journal, "ATOM", "20261210")
    m = n.message_resume(journal, DIMANCHE, "simulation", "v1.0")
    assert m["corps"] == "Aucun trade terminé. LINK et ATOM sont toujours en cours."


def test_resume_trois_en_cours_et_aucun_en_cours(journal):
    clos(journal, "ADA", "20261201", -0.5, "2026-12-09T10:00:00Z")
    assert n.message_resume(journal, DIMANCHE, "simulation", "v1.0")["corps"] == "1 trade terminé, total −0,50 R. Aucun trade en cours."
    for a in ("LINK", "ATOM", "DOT"):
        ouvert(journal, a, "20261210")
    corps = n.message_resume(journal, DIMANCHE, "simulation", "v1.0")["corps"]
    assert corps.endswith("LINK, ATOM et DOT sont toujours en cours.")


def test_resume_ignore_une_proposition_qui_n_est_pas_entree(journal):
    trade(journal, "LINK", jour="20261211")  # en attente : pas un trade en cours
    assert n.message_resume(journal, DIMANCHE, "simulation", "v1.0") is None


# ---------------------------------------------------------------------- alertes : fenêtre, regroupement, heures calmes
def test_aucune_alerte_quand_tout_est_desactive():
    ms = [msg("new"), msg("digest", cree="2026-12-13T07:00:00Z")]
    assert n.alertes_a_envoyer(ms, n.prefs_defaut(), [], "2026-12-01T00:00:00Z", "2026-12-31T00:00:00Z") == []
    assert n.alertes_a_envoyer(ms, None, [], "2026-12-01T00:00:00Z", "2026-12-31T00:00:00Z") == []


def test_fenetre_depuis_exclu_jusqua_inclus():
    m = msg("new", cree="2026-12-13T10:00:00Z")
    p = prefs()
    assert len(n.alertes_a_envoyer([m], p, [], "2026-12-13T09:59:59Z", "2026-12-13T10:00:00Z")) == 1   # jusqua inclus
    assert n.alertes_a_envoyer([m], p, [], "2026-12-13T10:00:00Z", "2026-12-13T11:00:00Z") == []        # depuis exclu
    assert n.alertes_a_envoyer([m], p, [], "2026-12-13T09:00:00Z", "2026-12-13T09:59:59Z") == []        # pas encore
    # deux fenêtres qui se suivent ne donnent jamais deux fois la même alerte
    a = n.alertes_a_envoyer([m], p, [], "2026-12-13T08:00:00Z", "2026-12-13T10:00:00Z")
    b = n.alertes_a_envoyer([m], p, [], "2026-12-13T10:00:00Z", "2026-12-13T12:00:00Z")
    assert len(a) + len(b) == 1


def test_la_fenetre_se_lit_sur_l_heure_d_envoi_pas_sur_la_creation():
    m = msg("new", cree="2026-12-13T21:30:00Z")  # 22:30 à Paris : retenu jusqu'à 08:00 (07:00 UTC)
    p = prefs()
    assert n.alertes_a_envoyer([m], p, [], "2026-12-13T21:00:00Z", "2026-12-14T06:59:59Z") == []
    [a] = n.alertes_a_envoyer([m], p, [], "2026-12-14T06:59:59Z", "2026-12-14T07:00:00Z")
    assert a["quand"] == "2026-12-14T07:00:00Z"
    assert n.alertes_a_envoyer([m], prefs(calme=False), [], "2026-12-13T21:00:00Z", "2026-12-13T21:30:00Z")[0]["quand"] == "2026-12-13T21:30:00Z"


def test_un_seul_message_garde_son_propre_texte():
    m = msg("new", "t1")
    [a] = n.alertes_a_envoyer([m], prefs(), [], "2026-12-13T00:00:00Z", "2026-12-14T00:00:00Z")
    assert a["titre"] == m["titre"] and a["corps"] == m["corps"] and a["vers"] == m["vers"]
    assert a["messages"] == [m["id"]] and a["tag"] == m["groupe"]


def test_plusieurs_messages_d_un_meme_calcul_donnent_une_seule_alerte_neutre():
    calc = "2026-12-14T08:00:00Z"
    ms = [msg("new", "t9", cree=calc, groupe=calc), msg("raise", "t1", cree=calc, groupe=calc), msg("stop", "t2", cree=calc, groupe=calc)]
    [a] = n.alertes_a_envoyer(ms, prefs(), ["t1", "t2"], "2026-12-14T00:00:00Z", "2026-12-14T12:00:00Z")
    assert a["titre"] == "3 nouveautés dans l'application"
    assert a["corps"] == " · ".join(m["titre"] for m in ms)
    assert a["vers"] == {"onglet": "history", "vue": "list"}  # texte neutre : pas de détail de trade dans l'alerte
    assert sorted(a["messages"]) == sorted(m["id"] for m in ms)


def test_le_regroupement_ne_compte_que_les_messages_qui_concernent_le_client():
    calc = "2026-12-14T08:00:00Z"
    ms = [msg("new", "t9", cree=calc, groupe=calc), msg("raise", "t1", cree=calc, groupe=calc)]
    [a] = n.alertes_a_envoyer(ms, prefs(), [], "2026-12-14T00:00:00Z", "2026-12-14T12:00:00Z")  # ne suit rien : seul `new` compte
    assert a["messages"] == [ms[0]["id"]] and a["titre"] == ms[0]["titre"]
    [b] = n.alertes_a_envoyer(ms, prefs(new=False), ["t1"], "2026-12-14T00:00:00Z", "2026-12-14T12:00:00Z")
    assert b["messages"] == [ms[1]["id"]]


def test_deux_calculs_donnent_deux_alertes_meme_si_la_nuit_les_retient_jusqu_a_la_meme_heure():
    a = msg("new", "t1", cree="2026-12-13T21:10:00Z")
    b = msg("new", "t2", cree="2026-12-13T22:40:00Z")
    out = n.alertes_a_envoyer([b, a], prefs(), [], "2026-12-13T00:00:00Z", "2026-12-14T12:00:00Z")
    assert [x["quand"] for x in out] == ["2026-12-14T07:00:00Z", "2026-12-14T07:00:00Z"]
    assert len(out) == 2  # un calcul, une alerte


def test_les_alertes_sortent_dans_l_ordre_d_envoi():
    ms = [msg("new", "t2", cree="2026-12-14T15:00:00Z"), msg("new", "t1", cree="2026-12-14T09:00:00Z"), msg("digest", cree="2026-12-14T12:00:00Z")]
    out = n.alertes_a_envoyer(ms, prefs(), [], "2026-12-14T00:00:00Z", "2026-12-15T00:00:00Z")
    assert [x["quand"] for x in out] == sorted(x["quand"] for x in out)


def test_alertes_a_envoyer_accepte_des_reglages_sales():
    m = msg("new")
    out = n.alertes_a_envoyer([m], {"alertes": {"new": "oui"}}, [], "2026-12-13T00:00:00Z", "2026-12-14T00:00:00Z")
    assert out == []  # « oui » n'est pas `true`


# ---------------------------------------------------------------------- boîte de réception
def test_boite_garde_les_messages_pour_tous_et_les_suivis_du_client_du_plus_recent_au_plus_ancien():
    ms = [msg("new", "a", cree="2026-12-10T08:00:00Z"), msg("raise", "t1", cree="2026-12-11T08:00:00Z"),
          msg("raise", "t2", cree="2026-12-12T08:00:00Z"), msg("digest", cree="2026-12-13T07:00:00Z"),
          msg("stop", "t1", cree="2026-12-14T08:00:00Z")]
    b = n.boite(ms, n.prefs_defaut(), ["t1"])
    assert [m["type"] for m in b] == ["stop", "digest", "raise", "new"]
    assert all(m["trade"] != "t2" for m in b)
    assert [m["cree_le"] for m in b] == sorted((m["cree_le"] for m in b), reverse=True)


def test_boite_ne_depend_pas_des_reglages_d_alerte():
    ms = [msg("new"), msg("digest", cree="2026-12-13T07:00:00Z")]
    assert len(n.boite(ms, n.prefs_defaut(), [])) == 2  # alertes coupées : les messages restent lisibles dans l'application
    assert len(n.boite(ms, prefs(), [])) == 2


def test_boite_sans_suivi_et_tout_afficher_suivis():
    ms = [msg("raise", "t1", cree="2026-12-11T08:00:00Z"), msg("new", "a")]
    assert [m["type"] for m in n.boite(ms, None, None)] == ["new"]
    assert len(n.boite(ms, None, None, tout_afficher_suivis=True)) == 2


def test_boite_tri_stable_a_egalite_d_instant():
    ms = [msg("new", "a", mid="m-1"), msg("new", "b", mid="m-3"), msg("new", "c", mid="m-2")]
    assert [m["id"] for m in n.boite(ms, None, [])] == ["m-3", "m-2", "m-1"]
