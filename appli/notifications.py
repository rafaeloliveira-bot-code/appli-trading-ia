"""Messages de l'application et alertes.

Règles du document « structure_interactive_application » :
- six types seulement : nouvelle proposition, stop remonté, trade terminé, proposition expirée, signal suspendu, résumé du dimanche ;
- tout est désactivé au départ ; la permission du navigateur ne se demande qu'après un geste de l'utilisateur ;
- heures calmes de 22:00 à 08:00 : une alerte arrivée la nuit part à 08:00 ;
- texte neutre, aucune alerte de variation de prix, rien les jours sans trade, une seule alerte par calcul.
Un message est un fait écrit dans le journal (et lisible dans la boîte de réception) ; l'alerte, elle, se décide par client,
selon ses réglages et ses suivis : `alertes_a_envoyer`.
"""
from __future__ import annotations

from datetime import timedelta

import pandas as pd

from .config import DECLENCHEURS, DECLENCHEURS_COURT, FUSEAU, REGLE
from .formats import fmt_heure, fmt_prix, fmt_r

# identifiant, libellé, note (textes de la maquette), portée : « tous » ou « suivis » (seulement les trades suivis)
TYPES = (
    ("new", "Nouvelle proposition", "Dès qu'un trade est proposé", "tous"),
    ("raise", "Stop remonté sur un suivi", "Pour ajuster votre stop", "suivis"),
    ("stop", "Trade terminé sur un suivi", "Gagné ou perdu, résultat en R", "suivis"),
    ("exp", "Proposition expirée", "Sans entrée : rien à faire", "tous"),
    ("suspend", "Signal suspendu", "S'il perd plus de 41 R sur 100 trades", "tous"),
    ("digest", "Résumé de la semaine", "Le dimanche : bilan de la stratégie", "tous"),
)
IDS_TYPES = tuple(t[0] for t in TYPES)
PORTEE = {t[0]: t[3] for t in TYPES}
CALME_DEBUT, CALME_FIN = 22, 8  # heures de Paris
NOTE_RETARD = "Une alerte peut arriver en retard : l'application ne remplace pas l'écran du jour."


def prefs_defaut() -> dict:
    """Tout est désactivé tant que l'utilisateur n'a rien choisi."""
    return {"alertes": {i: False for i in IDS_TYPES}, "calme": True}


def prefs_valides(prefs: dict | None) -> dict:
    """Nettoie des réglages venus du client : types connus seulement, booléens seulement."""
    sortie = prefs_defaut()
    if isinstance(prefs, dict):
        alertes = prefs.get("alertes")
        if isinstance(alertes, dict):
            for i, v in alertes.items():
                if i in sortie["alertes"]:
                    sortie["alertes"][i] = v is True  # seul `true` active : « oui », 1 ou une liste n'activent rien
        if prefs.get("calme") is False:
            sortie["calme"] = False  # les heures calmes ne se coupent que par un `false` explicite
    return sortie


def _msg(type_: str, instant, groupe, titre: str, corps: str, vers: dict, trade: str | None = None, cle: str | None = None) -> dict:
    instant = pd.Timestamp(instant).tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"id": f"m-{instant}-{type_}-{cle or trade or groupe}", "type": type_, "portee": PORTEE[type_], "cree_le": instant,
            "groupe": groupe, "titre": titre, "corps": corps, "trade": trade, "vers": vers}


def _entree_txt(p: dict) -> str:
    verbe = "Entrée" if p["entree_immediate"] else "Entrée à partir de"
    return f"{verbe} {fmt_prix(p['entree'])} · stop {fmt_prix(p['stop_initial'])} · valable jusqu'à {fmt_heure(pd.Timestamp(p['expire_le']))}"


def messages_propositions(resultat: dict) -> list:
    """Un seul message par calcul, même si plusieurs trades sont proposés. Aucun message sans proposition."""
    ps = resultat["propositions"]
    if not ps:
        return []
    jour = pd.Timestamp(resultat["instant"]).tz_convert(FUSEAU).strftime("%Y-%m-%d")
    if len(ps) == 1:
        p = ps[0]
        titre = f"Nouvelle proposition : {p['actif']} · {'Achat' if p['sens'] == 'achat' else 'Vente'}"
        corps = _entree_txt(p)
        trade = p["id"]
    else:
        titre = f"{len(ps)} nouvelles propositions"
        corps = ", ".join(f"{p['actif']} · {'Achat' if p['sens'] == 'achat' else 'Vente'}" for p in ps) + ". Entrées et stops dans l'application."
        trade = None
    return [_msg("new", resultat["instant"], resultat["instant"], titre, corps,
                 {"onglet": "today", "jour": jour, "trade": ps[0]["id"]}, trade)]


def _texte_sortie(e: dict, p: dict) -> str:
    prix = fmt_prix(e["prix"])
    if e["motif"] == "stop_suiveur":
        return f"Stop suiveur franchi au calcul : sortie au prix du moment, {prix}, frais compris."
    if e.get("gap"):
        return f"Stop franchi à l'ouverture : sortie à {prix}, frais compris."
    if e["prix"] != p["stop_initial"]:
        return f"Sortie au stop suiveur à {prix}, frais compris."
    return f"Stop touché à {prix}, frais compris."


def messages_evenements(evts: list, journal) -> list:
    """Messages des évènements d'un tour de calcul : stop remonté, trade terminé, proposition expirée, signal suspendu."""
    sortie = []
    for e in evts:
        t = e.get("type")
        if "trade" in e:
            p = journal.propositions[e["trade"]]
            vers = {"onglet": "history", "vue": "list", "trade": e["trade"]}
        if t == "stop_remonte":
            sortie.append(_msg("raise", e["instant"], e["instant"], f"{p['actif']} : stop remonté à {fmt_prix(e['nouveau'])}",
                               "Si vous suivez ce trade, ajustez votre stop.", vers, e["trade"]))
        elif t == "sortie":
            sortie.append(_msg("stop", e["instant"], e["instant"], f"{p['actif']} : trade terminé, {fmt_r(e['r_net'])}",
                               _texte_sortie(e, p), vers, e["trade"]))
        elif t == "expiree":
            sortie.append(_msg("exp", e["instant"], e["instant"], f"{p['actif']} : proposition expirée",
                               "Prix d'entrée non atteint. Aucun trade.", vers, e["trade"]))
        elif t == "signal_suspendu":
            nom = DECLENCHEURS[e["signal"]]
            sortie.append(_msg("suspend", e["instant"], e["instant"], f"Signal suspendu : {nom}",
                               f"Plus de {abs(int(REGLE.seuil_suspension_r))} R perdus sur {e['n']} trades. Plus aucune proposition de ce signal "
                               "jusqu'à décision de l'équipe.", {"onglet": "history", "vue": "bilan", "periode": "all"}, None, e["signal"]))
    return sortie


def _liste_fr(noms: list) -> str:
    if len(noms) <= 1:
        return "".join(noms)
    return ", ".join(noms[:-1]) + " et " + noms[-1]


def message_resume(journal, instant, mode: str, version: str = REGLE.version) -> dict | None:
    """Résumé du dimanche à 08:00 : trades terminés dans la semaine, trades encore en cours. Rien s'il n'y a rien à dire."""
    instant = pd.Timestamp(instant)
    debut = (instant - pd.Timedelta(days=7)).tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")
    fin = instant.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")
    finis = [t for t in journal.fermes(mode, version) if debut < t["sortie_le"] <= fin]
    ouverts = [t["actif"] for t in journal.actifs(mode, version) if t["statut"] == "ouvert"]
    if not finis and not ouverts:
        return None
    total = sum(t["r_net"] for t in finis)
    if finis:
        premiere = f"{len(finis)} trade{'s' if len(finis) > 1 else ''} terminé{'s' if len(finis) > 1 else ''}, total {fmt_r(total)}."
    else:
        premiere = "Aucun trade terminé."
    if ouverts:
        seconde = f"{_liste_fr(ouverts)} {'est toujours' if len(ouverts) == 1 else 'sont toujours'} en cours."
    else:
        seconde = "Aucun trade en cours."
    return _msg("digest", instant, fin, "Résumé de la semaine", f"{premiere} {seconde}",
                {"onglet": "history", "vue": "bilan", "periode": "30"}, None)


# ------------------------------------------------------------------ côté client
def _utc(instant) -> pd.Timestamp:
    """Un instant en UTC ; un instant sans fuseau est lu comme de l'UTC."""
    t = pd.Timestamp(instant)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def en_heures_calmes(instant, prefs: dict) -> bool:
    if prefs.get("calme", True) is False:
        return False
    h = _utc(instant).tz_convert(FUSEAU).hour
    return h >= CALME_DEBUT or h < CALME_FIN


def heure_d_envoi(instant, prefs: dict) -> pd.Timestamp:
    """Instant où l'alerte peut partir : tout de suite, ou à 08:00 si elle tombe pendant les heures calmes."""
    instant = _utc(instant)
    if not en_heures_calmes(instant, prefs):
        return instant
    local = instant.tz_convert(FUSEAU)
    # on compte en jours du calendrier local, pas en 24 h : le jour du changement d'heure dure 23 ou 25 h
    jour = local.date() + (timedelta(days=1) if local.hour >= CALME_DEBUT else timedelta(0))
    return pd.Timestamp(year=jour.year, month=jour.month, day=jour.day, hour=CALME_FIN, tz=FUSEAU).tz_convert("UTC")


def concerne(message: dict, prefs: dict, suivis) -> bool:
    """Ce client veut-il ce message ? Type activé, et pour les messages « suivis », trade suivi."""
    if not prefs["alertes"].get(message["type"], False):
        return False
    if message["portee"] == "suivis":
        return message["trade"] in suivis
    return True


def boite(messages: list, prefs: dict | None, suivis, tout_afficher_suivis: bool = False) -> list:
    """Boîte de réception d'un client : les messages qui le concernent par leur portée, du plus récent au plus ancien.
    Les réglages d'alerte ne cachent rien ici : ils ne règlent que les alertes envoyées."""
    suivis = set(suivis or ())
    sortie = []
    for m in messages:
        if m["portee"] == "suivis" and not tout_afficher_suivis and m["trade"] not in suivis:
            continue
        sortie.append(m)
    return sorted(sortie, key=lambda m: (m["cree_le"], m["id"]), reverse=True)


def alertes_a_envoyer(messages: list, prefs: dict, suivis, depuis, jusqua) -> list:
    """Alertes à pousser à un client entre `depuis` (exclu) et `jusqua` (inclus), après heures calmes et regroupement.

    Une seule alerte par calcul (et par heure d'envoi) : plusieurs messages deviennent une seule alerte neutre."""
    prefs = prefs_valides(prefs)
    suivis = set(suivis or ())
    depuis, jusqua = _utc(depuis), _utc(jusqua)
    groupes: dict = {}
    for m in messages:
        if not concerne(m, prefs, suivis):
            continue
        quand = heure_d_envoi(m["cree_le"], prefs)
        if depuis < quand <= jusqua:
            groupes.setdefault((quand, m["groupe"]), []).append(m)
    sortie = []
    for (quand, groupe), liste in sorted(groupes.items(), key=lambda kv: kv[0][0]):
        liste.sort(key=lambda m: m["cree_le"])
        if len(liste) == 1:
            m = liste[0]
            sortie.append({"quand": quand.strftime("%Y-%m-%dT%H:%M:%SZ"), "titre": m["titre"], "corps": m["corps"], "vers": m["vers"],
                           "tag": groupe, "messages": [m["id"]]})
        else:
            sortie.append({"quand": quand.strftime("%Y-%m-%dT%H:%M:%SZ"), "titre": f"{len(liste)} nouveautés dans l'application",
                           "corps": " · ".join(m["titre"] for m in liste),
                           "vers": {"onglet": "history", "vue": "list"}, "tag": groupe, "messages": [m["id"] for m in liste]})
    return sortie
