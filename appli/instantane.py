"""Photographie de l'application : tout ce que l'interface affiche, en un seul document JSON.

Le même document sert de deux façons : la page web l'embarque telle quelle (mode « instantané », sans serveur), ou le serveur
le sert à `/api/instantane`. Les textes de dates sont préparés ici, en heure de Paris, pour que la page n'ait aucun fuseau à gérer.
"""
from __future__ import annotations

import json
import math
from datetime import timedelta

import pandas as pd

from . import VERSION_APPLI, apprendre, assistant
from . import notifications as notif
from .config import DECLENCHEURS, DRAPEAUX, FUSEAU, NOMS, REGLE
from .formats import fmt_heure, fmt_jour, fmt_pct, fmt_prix, fmt_r
from .moteur import bilan as bil
from .moteur import cycle
from .moteur import propositions as pr
from .moteur import signaux as sg
from .moteur.levier import REGLES_LEVIER

JOURS_HISTORIQUE = 45  # jours de calcul gardés en détail (Aujourd'hui, Signaux, messages)
JOURS_DETAIL_TRADES = 70  # trades gardés avec tous leurs signaux ; les plus anciens gardent leur courbe et leurs étapes
UN_JOUR = pd.Timedelta(days=1)


def _loc(instant) -> pd.Timestamp:
    return pd.Timestamp(instant).tz_convert(FUSEAU)


def quand(instant) -> str:
    t = _loc(instant)
    return f"{fmt_jour(t)} à {fmt_heure(t)}"


def jour_court(instant) -> str:
    return fmt_jour(_loc(instant))


def _jour_utc(instant) -> pd.Timestamp:
    """Jour UTC où a eu lieu un instant ; un instant tombant pile à minuit appartient au jour qui vient de finir."""
    return (pd.Timestamp(instant).tz_convert("UTC") - pd.Timedelta(seconds=1)).normalize()


def leger(lectures: list) -> list:
    """Ce que l'écran lit d'un signal : le nom, la famille et le niveau viennent du catalogue."""
    return [{"id": x["id"], "etat": x["etat"], "detail": x["detail"], "source": x["source"]} for x in lectures]


def variation(maintenant: float, avant: float) -> float | None:
    """Variation relative entre deux prix, en fraction (0,021 = +2,1 %). None si le prix de départ n'est pas exploitable."""
    if not (math.isfinite(maintenant) and math.isfinite(avant) and avant > 0):
        return None
    return float(maintenant / avant - 1)


def compact(x, chiffres: int = 7):
    """Arrondit les flottants à `chiffres` chiffres significatifs : un fichier plus léger, sans perte utile."""
    if isinstance(x, float):
        return float(f"{x:.{chiffres}g}")
    if isinstance(x, dict):
        return {k: compact(v, chiffres) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [compact(v, chiffres) for v in x]
    return x


# ---------------------------------------------------------------------- marché et signaux
def libelle_peur(v) -> str:
    if v is None:
        return "indisponible"
    if v <= REGLE.fear_extreme_bas:
        return "peur extrême"
    if v >= REGLE.fear_extreme_haut:
        return "avidité extrême"
    if v < 45:
        return "peur"
    if v <= 55:
        return "neutre"
    return "avidité"


def bandeau_marche(m: dict) -> dict:
    regime = m.get("regime", "indisponible")
    titre = {"baissier": "Marché baissier", "haussier": "Marché haussier"}.get(regime, "Marché : régime indisponible")
    detail = {
        "baissier": "Le prix est sous le coût moyen des détenteurs récents. C'est le régime où le suivi de tendance a le moins de preuves : "
                    "l'application divise par deux le risque de chaque trade.",
        "haussier": "Le prix est au-dessus du coût moyen des détenteurs récents. L'application n'applique pas la prudence du marché baissier.",
    }.get(regime, "Le coût moyen des détenteurs récents n'est pas disponible : l'application ne peut pas dire dans quel régime on est.")
    v = m.get("fear_greed")
    ligne = "Fear & Greed indisponible" if v is None else f"Fear & Greed : {v}, {libelle_peur(v)} · source : {m.get('fear_greed_source') or 'inconnue'}"
    return {"regime": regime, "titre": titre, "ligne": ligne, "detail": detail}


# ---------------------------------------------------------------------- un trade
def _bougies_serie(app, t: dict) -> dict:
    """Bougies d'une journée du trade : 23 jours avant sa création, puis chaque jour suivi, jusqu'à la sortie ou à maintenant."""
    marche = app.marche
    n = len(t["bougies"])
    jd = pd.Timestamp(t["jour_donnees"], tz="UTC")
    jours = {jd - pd.Timedelta(days=n - 1 - i): (list(b), False) for i, b in enumerate(t["bougies"])}
    if t.get("bougie_jour"):
        jours[jd + UN_JOUR] = (list(t["bougie_jour"]), True)
    for e in t["evenements"]:
        for b in e.get("bougies", []):
            jours[pd.Timestamp(b["jour"], tz="UTC")] = ([b["o"], b["h"], b["l"], b["c"]], b["partielle"])
    if t["statut"] in ("proposee", "ouvert"):  # position vivante : la bougie du jour en cours, vue à l'instant de la photographie
        for b in cycle.bougies_depuis(marche, t["actif"], max(jours) + UN_JOUR, marche.fin):
            jours[pd.Timestamp(b["jour"], tz="UTC")] = ([b["o"], b["h"], b["l"], b["c"]], b["partielle"])
    ordre = sorted(jours)
    debut = ordre[0]
    jours_pleins = [debut + pd.Timedelta(days=i) for i in range((ordre[-1] - debut).days + 1)]
    liste = [jours[j][0] if j in jours else None for j in jours_pleins]
    index = {j: i for i, j in enumerate(jours_pleins)}

    def idx(instant):
        return index.get(_jour_utc(instant))

    stops = []
    if t["entre_le"]:
        stops.append([idx(t["entre_le"]), t["stop_initial"]])
        for e in t["evenements"]:
            if e["type"] == "stop_remonte":
                stops.append([idx(e["instant"]), e["nouveau"]])
    return {"debut": debut.strftime("%Y-%m-%d"), "bougies": liste, "derniere_partielle": bool(jours[ordre[-1]][1]),
            "i_creation": idx(t["cree_le"]), "i_entree": idx(t["entre_le"]) if t["entre_le"] else None,
            "i_sortie": idx(t["sortie_le"]) if t["sortie_le"] else (idx(t["expiree_le"]) if t["expiree_le"] else None),
            "stops": stops}


def _etapes(t: dict) -> list:
    sortie = [{"quand": quand(t["cree_le"]), "texte": f"Proposition : entrée {fmt_prix(t['entree'])}, stop {fmt_prix(t['stop_initial'])}"}]
    for e in t["evenements"]:
        if e["type"] == "entree":
            txt = "Entrée au prix du calcul" if e.get("immediate") else "Entrée : le prix atteint le niveau prévu"
            sortie.append({"quand": quand(e["instant"]), "texte": f"{txt}, {fmt_prix(e['prix'])}"})
        elif e["type"] == "stop_remonte":
            sortie.append({"quand": quand(e["instant"]), "texte": f"Stop remonté à {fmt_prix(e['nouveau'])}"})
        elif e["type"] == "sortie":
            if e["motif"] == "stop_suiveur":
                what = "Stop suiveur franchi au calcul"
            elif e.get("gap"):
                what = "Stop franchi à l'ouverture"
            elif e["prix"] != t["stop_initial"]:
                what = "Sortie au stop suiveur"
            else:
                what = "Stop touché"
            sortie.append({"quand": quand(e["instant"]), "texte": f"{what} à {fmt_prix(e['prix'])} : {fmt_r(e['r_net'])}, frais compris"})
        elif e["type"] == "expiree":
            sortie.append({"quand": quand(e["instant"]), "texte": "Proposition expirée : prix d'entrée non atteint. Aucun trade."})
    return sortie


def trade_json(app, t: dict, detail: bool) -> dict:
    """Un trade, tel que l'interface le lit."""
    sortie = t["sortie"]
    d = {
        "id": t["id"], "actif": t["actif"], "nom": t["nom"], "sens": t["sens"], "declencheur": t["declencheur"], "niveau": t["niveau"],
        "cree_le": t["cree_le"], "cree_txt": quand(t["cree_le"]), "jour": _loc(t["cree_le"]).strftime("%Y-%m-%d"),
        "expire_le": t["expire_le"], "expire_txt": fmt_heure(_loc(t["expire_le"])),
        "statut": t["statut"], "entree": t["entree"], "entree_immediate": t["entree_immediate"], "prix_au_calcul": t["prix_au_calcul"],
        "stop_initial": t["stop_initial"], "stop_actuel": t["stop_actuel"], "distance_stop": t["distance_stop"], "atr": t["atr"],
        "k_atr": t["k_atr"], "frais_r": t["frais_r"], "risque": t["risque"], "reducteurs": t["reducteurs"],
        "prix_entree": t["prix_entree"], "entre_le": t["entre_le"], "r_net": t["r_net"],
        "sortie": None if not sortie else {k: sortie[k] for k in ("prix", "motif", "gap", "r_brut", "frais_r", "r_net")} | {"instant": t["sortie_le"],
                                                                                                                             "txt": quand(t["sortie_le"])},
        "expiree_le": t["expiree_le"], "expiree_txt": quand(t["expiree_le"]) if t["expiree_le"] else None,
        "compte": t["compte"], "signaux": [[x["id"], x["etat"]] for x in t["lectures"]],
        "serie": _bougies_serie(app, t), "etapes": _etapes(t),
        "duree_prevue_jours": (t["instrument"] or {}).get("duree_prevue_jours"),
    }
    if detail:
        d["lectures"] = leger(t["lectures"])
        d["instrument"] = None if not t["instrument"] else {k: v for k, v in t["instrument"].items() if k != "regles"}
    return d


# ---------------------------------------------------------------------- l'ensemble
def _jours(app, nb: int) -> list:
    """Les calculs récents : un enregistrement par jour, avec ce qui s'est passé et pourquoi."""
    j = app.journal
    calculs = j.calculs[-nb:]
    exp = [(t["expiree_le"], t["id"]) for t in j.tous(app.mode, app.version) if t["statut"] == "expiree"]
    sortie = []
    precedent = j.calculs[-nb - 1]["instant"] if len(j.calculs) > nb else None
    for c in calculs:
        i_loc = _loc(c["instant"])
        ids = c["propositions"]
        entree = {
            "jour": i_loc.strftime("%Y-%m-%d"), "jour_txt": fmt_jour(i_loc), "instant": c["instant"], "jour_donnees": c["jour_donnees"],
            "calcule_txt": f"Calculée le {fmt_jour(i_loc)} à {fmt_heure(i_loc)} · valable jusqu'à {fmt_heure(pr.instant_expiration(i_loc.date()))}"
            if ids else f"Calcul du {fmt_jour(i_loc)} à {fmt_heure(i_loc)}",
            "propositions": ids, "aucun_trade": not ids, "nb_declencheurs": c["nb_declencheurs"], "blocages": c["blocages"],
            "raisons": c["raisons"], "marche": c["marche"], "bandeau": bandeau_marche(c["marche"]),
            "expirees": [i for (quand_exp, i) in exp if precedent and precedent < quand_exp <= c["instant"]],
        }
        if not ids and c.get("reference"):
            entree["reference"] = {"actif": c["reference"]["actif"], "compte": c["reference"]["compte"], "lectures": leger(c["reference"]["lectures"])}
        sortie.append(entree)
        precedent = c["instant"]
    return sortie


def _reponses_trade(t: dict) -> dict:
    r = {i: assistant.FIXES[i] for i in assistant.FIXES}
    r["why"] = assistant.reponse_pourquoi(t)
    r["fail"] = assistant.reponse_echec(t)
    r["levier"] = assistant.reponse_levier(t)
    return r


def _reponses_jour(jour: dict, bilan_tout: dict) -> dict:
    r = {i: assistant.FIXES[i] for i in assistant.FIXES}
    r["none"] = assistant.reponse_aucun(jour)
    r["levier"] = assistant.reponse_levier(None)
    r["bilan"] = bilan_tout["texte_bilan"]
    return r


def construire(app, *, nb_jours: int = JOURS_HISTORIQUE) -> dict:
    """La photographie à l'instant du dernier calcul : tout ce que les quatre écrans et l'assistant affichent."""
    j, marche = app.journal, app.marche
    fictives = "fictif" in marche.source.lower()
    instant = pd.Timestamp(j.calculs[-1]["instant"])
    jours = _jours(app, nb_jours)
    courant = jours[-1]
    bilans = bil.bilans(j, marche.fin, app.mode, app.version, app.regle)

    limite = (instant - pd.Timedelta(days=JOURS_DETAIL_TRADES)).strftime("%Y-%m-%dT%H:%M:%SZ")
    trades = {}
    for t in j.tous(app.mode, app.version):
        trades[t["id"]] = trade_json(app, t, detail=(t["cree_le"] >= limite or t["statut"] in ("proposee", "ouvert")))

    # signaux de tous les actifs, pour le dernier jour seulement
    etat = {"actifs_pris": set(), "risque_ouvert": 0.0, "nb_positions": 0, "repli": 0.0, "suspendus": set()}
    detail_jour = pr.calculer(marche, app.ind, app.fournisseur, instant, etat, app.regle, app.drapeaux, app.mode, detaille=True)
    prix = marche.prix(instant)
    # Variations lues comme le prix lui-même : clôture de la dernière bougie terminée, 24 heures et 7 jours avant l'instant du calcul.
    prix_24h, prix_7j = marche.prix(instant - pd.Timedelta(hours=24)), marche.prix(instant - pd.Timedelta(days=7))
    actifs = [{"symbole": s, "nom": NOMS[s], "prix": float(prix[marche.col(s)]),
               "var_24h": variation(float(prix[marche.col(s)]), float(prix_24h[marche.col(s)])),
               "var_7j": variation(float(prix[marche.col(s)]), float(prix_7j[marche.col(s)]))} for s in marche.symboles]

    reponses = {"trade": {i: _reponses_trade(app_t) for i, app_t in ((i, j.trade(i)) for i in trades) if "lectures" in trades[i]},
                "jour": {d["jour"]: _reponses_jour(d, bilans["all"]) for d in jours if d["aucun_trade"]},
                "bilan": {p: {"bilan": b["texte_bilan"], **{i: assistant.FIXES[i] for i in ("suspend", "keep", "level", "buy")},
                              "levier": assistant.reponse_levier(None)} for p, b in bilans.items()}}
    ok, lignes, erreur = j.verifier()
    messages = [m for m in j.messages if m["cree_le"] >= jours[0]["instant"]]
    doc = {
        "meta": {
            "titre": "Wikitrade", "version_appli": VERSION_APPLI, "version_regle": app.version, "mode": app.mode,
            "donnees": "fictives" if fictives else "reelles", "source_marche": marche.source,
            "genere_le": pr.iso(marche.fin), "jour_courant": courant["jour"], "instant_calcul": courant["instant"], "fuseau": "Europe/Paris",
            "premier_calcul": j.calculs[0]["instant"], "nb_calculs": len(j.calculs),
            "registre": {"ok": ok, "lignes": lignes, "erreur": erreur, "tete": j.tete[:16]},
            "heures": {"calcul": "09:00", "expiration": "15:00", "resume": "dimanche 08:00", "calme": "22:00–08:00"},
            "textes": {
                "taille_position": "Taille de position : masquée tant qu'un juriste ne l'a pas validée.",
                "aucun_ordre": "L'application ne passe aucun ordre.",
                "journal": "Chaque proposition est enregistrée à sa création, puis ni modifiée ni effacée. 1 R = le montant risqué sur un trade.",
                "donnees_fictives": "Prix fictifs : aucune donnée de marché réelle n'est connectée. Les résultats affichés ne prouvent rien.",
                "donnees_note": ("Prix fictifs : aucune donnée de marché réelle n'est connectée. Les résultats affichés ne prouvent rien." if fictives else
                                 f"Prix réels ({marche.source}), indice Fear & Greed d'alternative.me, indicateurs on-chain de BGeometrics (bitcoin-data.com), "
                                 "futures de Deribit, funding d'OKX et open interest des archives publiques de Binance. Le coût des détenteurs récents et le prix "
                                 "réalisé arrivent avec environ une semaine de retard. Le basis, le funding et l'open interest sont des approximations des mesures "
                                 "de référence. Quand une source ne répond pas, son signal est « Indisponible » ce jour-là et n'entre pas dans le calcul. "
                                 "Cette règle n'a pas été validée sur l'historique réel : une proposition n'est pas une promesse."),
                "retard": notif.NOTE_RETARD,
            },
        },
        "drapeaux": {"taille_position_visible": DRAPEAUX.taille_position_visible, "ventes_a_decouvert": DRAPEAUX.ventes_a_decouvert,
                     "afficher_levier": DRAPEAUX.afficher_levier},
        "regle": {"k_atr": dict(app.regle.k_atr), "frais": app.regle.frais, "max_positions": app.regle.max_positions,
                  "seuil_suspension_r": app.regle.seuil_suspension_r, "trades_pour_conclure": app.regle.trades_pour_conclure},
        "jours": jours,
        "trades": trades,
        "actifs": actifs,
        "signaux_actifs": {a: {"compte": v["compte"], "lectures": leger(v["lectures"])}
                           for a, v in detail_jour.get("lectures_actifs", {}).items()},
        "catalogue": sg.catalogue(),
        "ecartes": sg.ecartes(),
        "bilans": bilans,
        "messages": messages,
        "alertes": {"types": [{"id": a, "label": b, "note": c, "portee": d} for a, b, c, d in notif.TYPES],
                    "prefs_defaut": notif.prefs_defaut(), "calme": {"debut": notif.CALME_DEBUT, "fin": notif.CALME_FIN}},
        "assistant": {"avertissement": assistant.AVERTISSEMENT, "note": assistant.NOTE_SOURCE, "questions": assistant.QUESTIONS,
                      "contextes": assistant.CONTEXTES, "motifs": [list(m) for m in assistant.MOTIFS], "inconnue": assistant.reponse_inconnue(),
                      "reponses": reponses},
        "levier_regles": list(REGLES_LEVIER),
        "apprendre": apprendre.donnees(),
    }
    return compact(doc)


def en_json(doc: dict, indent: int | None = None) -> str:
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":") if indent is None else None, indent=indent)
