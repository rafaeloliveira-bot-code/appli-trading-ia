"""Serveur : appelé directement en ASGI (httpx n'est pas installé) — fichiers, instantané, réglages, suivis, abonnements, assistant, débit, alertes."""
import asyncio
import json
import os
import stat

import pandas as pd
import pytest

from appli import assistant, notifications as notif
from appli.push import Pousseur, Vapid, abonnement_valide
from appli.serveur import creer_application

CID = "client-de-test-0001"
ABONNEMENT = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc123", "keys": {"p256dh": "B" * 87, "auth": "a" * 22}}


async def _appel(app, methode, chemin, corps=None, entetes=None, ip="127.0.0.1"):
    brut = b"" if corps is None else (corps if isinstance(corps, bytes) else json.dumps(corps).encode("utf-8"))
    h = [(b"host", b"test")] + [(k.lower().encode(), v.encode()) for k, v in (entetes or {}).items()]
    if brut:
        h.append((b"content-length", str(len(brut)).encode()))
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": methode, "scheme": "http", "path": chemin,
             "raw_path": chemin.encode(), "query_string": b"", "headers": h, "client": (ip, 5555), "server": ("test", 80), "root_path": ""}
    fait = False

    async def recevoir():
        nonlocal fait
        if fait:
            return {"type": "http.disconnect"}
        fait = True
        return {"type": "http.request", "body": brut, "more_body": False}

    r = {"corps": b"", "statut": None, "entetes": {}}

    async def envoyer(m):
        if m["type"] == "http.response.start":
            r["statut"] = m["status"]
            r["entetes"] = {k.decode().lower(): v.decode() for k, v in m["headers"]}
        elif m["type"] == "http.response.body":
            r["corps"] += m.get("body", b"")

    await app(scope, recevoir, envoyer)
    return r["statut"], r["entetes"], r["corps"]


def appel(app, *a, **k):
    return asyncio.run(_appel(app, *a, **k))


@pytest.fixture(scope="module")
def app(simulation, tmp_path_factory):
    return creer_application(simulation, dossier_donnees=tmp_path_factory.mktemp("vapid"), tick_auto=False)


# ---------------------------------------------------------------------- fichiers
def test_la_page_est_servie_avec_ses_en_tetes_de_securite(app):
    st, h, corps = appel(app, "GET", "/")
    assert st == 200 and h["content-type"].startswith("text/html") and b"<title>" in corps
    csp = h["content-security-policy"]
    assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp and "connect-src 'self'" in csp
    assert "script-src 'self'" in csp and "unsafe-eval" not in csp
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY" and h["referrer-policy"] == "no-referrer"


def test_les_fichiers_de_l_interface_ont_le_bon_type(app):
    for chemin, debut in (("/js/app.js", "text/javascript"), ("/app.css", "text/css"), ("/manifest.webmanifest", "application/manifest+json"),
                          ("/sw.js", "text/javascript"), ("/icones/icone-192.png", "image/png")):
        st, h, _ = appel(app, "GET", chemin)
        assert st == 200 and h["content-type"].startswith(debut), chemin
        assert h["cache-control"] == "no-cache"


@pytest.mark.parametrize("chemin", [
    "/../appli/config.py", "/js/../../appli/config.py", "/..%2fappli/config.py", "/%2e%2e/appli/config.py", "//etc/passwd",
    "/js\\..\\..\\appli\\config.py", "/.git/config", "/js/.cache", "/api/inconnu", "/nul\x00l", "/js/", "/js", "/donnees/../../journal.db",
])
def test_aucun_fichier_hors_du_dossier_web(app, chemin):
    st, _, corps = appel(app, "GET", chemin)
    assert st == 404 and b"FUSEAU" not in corps and b"SQLite" not in corps


def test_une_methode_non_prevue_est_refusee(app):
    assert appel(app, "POST", "/api/instantane")[0] == 405
    assert appel(app, "DELETE", "/api/sante")[0] == 405
    assert appel(app, "POST", "/")[0] == 405


# ---------------------------------------------------------------------- instantané et santé
def test_l_instantane_a_un_etag_et_repond_304_s_il_n_a_pas_change(app):
    st, h, corps = appel(app, "GET", "/api/instantane")
    assert st == 200 and h["etag"] and h["cache-control"] == "no-cache"
    doc = json.loads(corps)
    assert doc["meta"]["mode"] == "simulation" and doc["meta"]["donnees"] == "fictives"
    st2, h2, corps2 = appel(app, "GET", "/api/instantane", entetes={"If-None-Match": h["etag"]})
    assert st2 == 304 and corps2 == b"" and h2["etag"] == h["etag"]
    assert appel(app, "GET", "/api/instantane", entetes={"If-None-Match": '"autre"'})[0] == 200


def test_la_sante_decrit_le_registre_et_dit_si_l_envoi_est_possible(app):
    st, _, corps = appel(app, "GET", "/api/sante")
    s = json.loads(corps)
    assert st == 200 and s["ok"] is True and s["registre"]["ok"] is True and s["registre"]["lignes"] > 1000
    assert s["mode"] == "simulation" and s["donnees"] == "fictives"
    assert s["push"]["envoi"] in ("disponible", "indisponible (pywebpush absent)")


def test_le_maintenant_ne_depasse_jamais_la_fin_du_marche_fictif(app, simulation):
    s = app.state.serveur
    etag = s.instantane()[1]
    res, envois = s.tick(pd.Timestamp("2030-01-01", tz="UTC"))
    assert res["jusqua"] == simulation.marche.fin and res["calculs"] == 0 and not res["messages"]
    assert s.instantane()[1] == etag  # rien de neuf : le cache reste valable


# ---------------------------------------------------------------------- clients
def test_un_nouveau_client_n_a_rien_active(app):
    st, _, corps = appel(app, "GET", f"/api/client/{CID}")
    d = json.loads(corps)
    assert st == 200 and d["suivis"] == [] and d["reglages"]["calme"] is True
    assert set(d["reglages"]["alertes"]) == set(notif.IDS_TYPES) and not any(d["reglages"]["alertes"].values())


@pytest.mark.parametrize("cid", ["court", "x" * 65, "avec espace!", "é" * 10])
def test_un_identifiant_de_client_invalide_est_refuse(app, cid):
    assert appel(app, "GET", f"/api/client/{cid}")[0] in (400, 404)


def test_les_reglages_sales_sont_nettoyes_puis_conserves(app):
    sale = {"alertes": {"new": "oui", "raise": True, "stop": 1, "exp": [True], "zzz": True}, "calme": 0, "inconnu": 5}
    st, _, corps = appel(app, "PUT", f"/api/client/{CID}/reglages", sale)
    retenus = json.loads(corps)
    assert st == 200 and retenus["alertes"]["raise"] is True and retenus["calme"] is True
    assert [i for i, v in retenus["alertes"].items() if v] == ["raise"] and "zzz" not in retenus["alertes"]
    assert json.loads(appel(app, "GET", f"/api/client/{CID}")[2])["reglages"] == retenus
    st, _, corps = appel(app, "PUT", f"/api/client/{CID}/reglages", {"alertes": {}, "calme": False})
    assert json.loads(corps)["calme"] is False  # seul un `false` explicite coupe les heures calmes


def test_un_corps_invalide_ou_trop_gros_est_refuse(app):
    assert appel(app, "PUT", f"/api/client/{CID}/reglages", b"{pas du json")[0] == 400
    assert appel(app, "PUT", f"/api/client/{CID}/reglages", b"x" * (20 * 1024))[0] == 413
    assert appel(app, "PUT", f"/api/client/{CID}/reglages", b"", entetes={"Content-Length": "999999"})[0] == 413


def test_suivre_puis_ne_plus_suivre(app, simulation):
    trade = next(iter(simulation.journal.propositions))
    assert appel(app, "PUT", f"/api/client/{CID}/suivis/{trade}")[0] == 204
    assert json.loads(appel(app, "GET", f"/api/client/{CID}")[2])["suivis"] == [trade]
    assert appel(app, "DELETE", f"/api/client/{CID}/suivis/{trade}")[0] == 204
    assert json.loads(appel(app, "GET", f"/api/client/{CID}")[2])["suivis"] == []
    assert appel(app, "PUT", f"/api/client/{CID}/suivis/n-existe-pas")[0] == 404


# ---------------------------------------------------------------------- alertes poussées
def test_un_abonnement_valide_est_enregistre(app, simulation):
    assert appel(app, "POST", f"/api/client/{CID}/push", ABONNEMENT)[0] == 204
    assert simulation.journal.abonnements()[CID] == ABONNEMENT


@pytest.mark.parametrize("modif", [
    {"endpoint": "http://fcm.googleapis.com/fcm/send/abc"},  # pas https
    {"endpoint": "https://169.254.169.254/latest/meta-data"},  # adresse interne
    {"endpoint": "https://evil.example/push"},
    {"endpoint": "https://fcm.googleapis.com.evil.example/push"},  # faux sous-domaine
    {"endpoint": "https://user:mdp@fcm.googleapis.com/send/x"},
    {"endpoint": "https://fcm.googleapis.com:8443/send/x"},
    {"endpoint": "https://fcm.googleapis.com/" + "a" * 1100},
    {"endpoint": 5},
    {"keys": {"p256dh": "B" * 87}},
    {"keys": {"p256dh": "é" * 20, "auth": "a" * 22}},
    {"keys": "oups"},
])
def test_un_abonnement_douteux_est_refuse(app, modif):
    mauvais = {**ABONNEMENT, **modif}
    assert abonnement_valide(mauvais) is None
    assert appel(app, "POST", f"/api/client/{CID}/push", mauvais)[0] == 400
    assert appel(app, "POST", f"/api/client/{CID}/push", ["pas", "un", "objet"])[0] == 400


@pytest.mark.parametrize("hote", ["fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com",
                                  "wns2-par02p.notify.windows.com", "api.push.apple.com", "eu.push.services.mozilla.com"])
def test_les_services_de_notification_connus_sont_acceptes(hote):
    assert abonnement_valide({**ABONNEMENT, "endpoint": f"https://{hote}/x/y"}) is not None


def test_la_cle_vapid_est_stable_et_le_fichier_prive_est_en_0600(app):
    a, b = (json.loads(appel(app, "GET", "/api/push/cle")[2])["cle_publique"] for _ in range(2))
    assert a == b and len(a) == 87 and a.startswith("B")  # point non compressé de 65 octets en base64url
    chemin = app.state.serveur.vapid.chemin
    assert chemin.exists() and stat.S_IMODE(os.stat(chemin).st_mode) == 0o600


def test_les_alertes_respectent_les_reglages_les_suivis_et_les_heures_calmes(simulation):
    j = simulation.journal
    p = Pousseur(j, Vapid(None))
    client = "client-alertes-0001"
    j.sauver_abonnement(client, ABONNEMENT)
    j.sauver_reglages(client, {"alertes": {i: True for i in notif.IDS_TYPES}, "calme": True})
    j.fixer_curseur_push("2026-11-10T00:00:00Z")
    envoyees = p.traiter(pd.Timestamp("2026-11-24T00:00:00Z"))
    mine = [e for e in envoyees if e["client"] == client]
    assert mine, "des messages existent entre le 10 et le 24 novembre : au moins une alerte"
    for e in mine:
        local = pd.Timestamp(e["quand"]).tz_convert("Europe/Paris")
        assert 8 <= local.hour < 22, e  # jamais en heures calmes
        assert e["titre"] and e["corps"] and "€" not in e["corps"]
    if not p.envoi_possible:
        assert len(p.boite_d_envoi) >= len(mine)
        assert "pywebpush absent" in p.etat()["envoi"]
    assert p.traiter(pd.Timestamp("2026-11-24T00:00:00Z")) == []  # le curseur a avancé : rien n'est renvoyé deux fois


def test_sans_reglage_actif_aucune_alerte_ne_part(simulation):
    j = simulation.journal
    p = Pousseur(j, Vapid(None))
    j.sauver_abonnement("client-muet-00001", ABONNEMENT)
    j.fixer_curseur_push("2026-01-01T00:00:00Z")
    assert [e for e in p.traiter(pd.Timestamp("2026-12-17T00:00:00Z")) if e["client"] == "client-muet-00001"] == []


def test_le_premier_passage_fixe_le_depart_sans_rien_envoyer(tmp_path):
    from appli.journal import Journal
    j = Journal(str(tmp_path / "j.db"))
    j.sauver_abonnement("client-neuf-00001", ABONNEMENT)
    j.sauver_reglages("client-neuf-00001", {"alertes": {i: True for i in notif.IDS_TYPES}, "calme": False})
    p = Pousseur(j, Vapid(None))
    assert p.traiter(pd.Timestamp("2026-12-01T00:00:00Z")) == [] and j.curseur_push() == "2026-12-01T00:00:00Z"
    j.fermer()


# ---------------------------------------------------------------------- assistant
def test_l_assistant_refuse_de_conseiller(app):
    for corps in ({"question": "buy"}, {"texte": "Dois-je acheter ?"}, {"texte": "Combien investir ?"}):
        st, _, r = appel(app, "POST", "/api/assistant", corps)
        d = json.loads(r)
        assert st == 200 and d["reponse"] == assistant.CONSEIL_REFUSE and d["source"] == "composee"


def test_l_assistant_donne_la_reponse_du_contexte(app, instantane):
    trade = next(i for i, r in instantane["assistant"]["reponses"]["trade"].items() if "why" in r)
    d = json.loads(appel(app, "POST", "/api/assistant", {"question": "why", "trade": trade})[2])
    assert d["reponse"] == instantane["assistant"]["reponses"]["trade"][trade]["why"] and d["motif"] == "why"
    d = json.loads(appel(app, "POST", "/api/assistant", {"texte": "Fais-moi le bilan", "periode": "all"})[2])
    assert d["motif"] == "bilan" and d["reponse"] == instantane["assistant"]["reponses"]["bilan"]["all"]["bilan"]


def test_l_assistant_avoue_quand_il_ne_sait_pas(app, instantane):
    d = json.loads(appel(app, "POST", "/api/assistant", {"texte": "Quelle heure est-il ?"})[2])
    assert d["motif"] is None and d["reponse"] == instantane["assistant"]["inconnue"]


@pytest.mark.parametrize("corps", [{"texte": "a" * 501}, {"texte": 5}, {"question": "inventée"}, {}, ["liste"], {"texte": ""}])
def test_l_assistant_refuse_les_demandes_mal_formees(app, corps):
    assert appel(app, "POST", "/api/assistant", corps)[0] == 400


# ---------------------------------------------------------------------- débit
def test_le_debit_des_ecritures_est_limite_par_adresse(app):
    codes = [appel(app, "PUT", f"/api/client/{CID}/reglages", {"alertes": {}}, ip="10.9.9.9")[0] for _ in range(70)]
    assert codes[:60] == [200] * 60 and 429 in codes[60:]
    assert appel(app, "PUT", f"/api/client/{CID}/reglages", {"alertes": {}}, ip="10.9.9.10")[0] == 200  # une autre adresse n'est pas touchée
