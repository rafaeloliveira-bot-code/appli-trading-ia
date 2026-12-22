"""Du calcul de 09:00 aux propositions.

Règle v1 (voir config.py) :
1. un déclencheur : la tendance (sortie du canal de 20 jours confirmée par les neuf horizons) ou le momentum (franchissement
   du seuil en écarts de volatilité). Les autres signaux ne déclenchent jamais seuls ;
2. les filtres concordent : au moins autant de signaux pour que de signaux contre (recommandation de conception du document) ;
3. le niveau du trade est celui du déclencheur (B). Marché baissier, filtre contraire et repli du capital divisent le risque par 2,
   en cumulant ; 20 % de repli : plus de nouveau trade ; le risque ouvert total est plafonné ;
4. un déclencheur suspendu (plus de 41 R perdus sur 100 trades) ne propose plus rien ;
5. entrée, stop et risque viennent de ce calcul, jamais d'un modèle opaque : mêmes propositions pour tous.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from ..config import DECLENCHEURS, DRAPEAUX, FUSEAU, NOMS, REGLE, UTC, Drapeaux, RegleV1
from ..donnees.marche import Marche
from ..formats import fmt_nombre
from . import signaux as sg
from .levier import informations_levier
from .risque import plafond_ouvert, risque_trade


def iso(instant) -> str:
    return pd.Timestamp(instant).tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


def instant_calcul(jour_local, regle: RegleV1 = REGLE) -> pd.Timestamp:
    """09:00 à Paris le `jour_local` (une date), en UTC."""
    h, m = regle.heure_calcul
    return pd.Timestamp(datetime(jour_local.year, jour_local.month, jour_local.day, h, m, tzinfo=FUSEAU)).tz_convert("UTC")


def instant_expiration(jour_local, regle: RegleV1 = REGLE) -> pd.Timestamp:
    h, m = regle.heure_expiration
    return pd.Timestamp(datetime(jour_local.year, jour_local.month, jour_local.day, h, m, tzinfo=FUSEAU)).tz_convert("UTC")


def _regime(lectures_btc) -> str:
    for x in lectures_btc:
        if x.id == "sth":
            return {sg.CONTRE: "baissier", sg.POUR: "haussier"}.get(x.etat, "indisponible")
    return "indisponible"


def _resume_marche(rel, lectures_btc) -> dict:
    return {
        "regime": _regime(lectures_btc),
        "btc": round(rel.btc, 2),
        "fear_greed": rel.fear_greed,
        "fear_greed_source": rel.sources.get("fear_greed", ""),
        "sth": None if rel.sth_cout is None else round(rel.sth_cout, 2),
    }


def raisons_aucun_trade(lectures_btc, nb_declencheurs: int, blocages: list, filtres_ecartes: list) -> list:
    """Les lignes de l'écran « Aucun trade aujourd'hui » : ce qui manque, puis ce qui a bloqué."""
    par_id = {x.id: x for x in lectures_btc}
    lignes = []
    if nb_declencheurs == 0:
        lignes.append({"label": "Tendance : aucune des 20 cryptos ne sort de son canal", "etat": sg.NEUTRE})
    for b in blocages:
        lignes.append({"label": b, "etat": sg.CONTRE})
    if filtres_ecartes:
        noms = ", ".join(f"{f['actif']} ({f['pour']} pour, {f['contre']} contre)" for f in filtres_ecartes[:4])
        lignes.append({"label": f"Déclencheur présent mais filtres en désaccord : {noms}", "etat": sg.CONTRE})
    sth, fear = par_id.get("sth"), par_id.get("fear")
    if sth and sth.etat != sg.INDISPONIBLE:
        lignes.append({"label": "Marché : sous le coût moyen des détenteurs récents" if sth.etat == sg.CONTRE
                       else "Marché : au-dessus du coût moyen des détenteurs récents", "etat": sth.etat})
    if fear and fear.etat != sg.INDISPONIBLE:
        v = fear.valeur.get("valeur")
        txt = "peur extrême" if v is not None and v <= REGLE.fear_extreme_bas else ("avidité extrême" if v is not None and v >= REGLE.fear_extreme_haut else "ni peur ni avidité extrêmes")
        lignes.append({"label": f"Sentiment : {txt}", "etat": fear.etat})
    return lignes


def calculer(marche: Marche, ind, fournisseur, instant, etat: dict, regle: RegleV1 = REGLE, drapeaux: Drapeaux = DRAPEAUX,
             mode: str = "simulation", detaille: bool = False) -> dict:
    """Le calcul de 09:00. `etat` : actifs_pris (ensemble), risque_ouvert, nb_positions, repli, suspendus (ensemble)."""
    instant = pd.Timestamp(instant)
    jour = marche.dernier_jour_clos(instant)
    local = instant.tz_convert(FUSEAU)
    base = {"instant": iso(instant), "jour_donnees": jour.strftime("%Y-%m-%d"), "version_regle": regle.version, "mode": mode,
            "propositions": [], "blocages": [], "filtres_ecartes": [], "nb_declencheurs": 0}
    if ind.nb_jours(jour) < regle.jours_historique_min:
        return {**base, "marche": {"regime": "indisponible"}, "reference": None, "raisons": [
            {"label": f"Pas assez d'historique ({ind.nb_jours(jour)} jours sur {regle.jours_historique_min})", "etat": sg.INDISPONIBLE}]}

    rel = fournisseur.releve(jour)
    prix = marche.prix(instant)
    partiel = marche.jour_partiel(instant)
    lectures_btc = sg.lire_signaux(ind, jour, "BTC", 1, float(prix[marche.col("BTC")]), rel, regle)
    sens_liste = (1, -1) if drapeaux.ventes_a_decouvert else (1,)

    # ---------------------------------------------------------------- candidats
    candidats = []
    for actif in marche.symboles:
        if actif in etat["actifs_pris"]:
            continue
        p0 = float(prix[marche.col(actif)])
        for sens in sens_liste:
            t = sg.declencheur_tendance(ind, jour, actif, p0, sens, regle)
            m = sg.declencheur_momentum(ind, jour, actif, p0, sens, regle)
            if t or m:
                base["nb_declencheurs"] += 1
            choix = [d for d in (t, m) if d]
            libres = [d for d in choix if d["declencheur"] not in etat["suspendus"]]
            if choix and not libres:
                base["blocages"].append(f"{actif} : {DECLENCHEURS[choix[0]['declencheur']]} suspendu (plus de 41 R perdus sur 100 trades)")
                continue
            if not libres:
                continue
            trig = libres[0]
            lect = sg.lire_signaux(ind, jour, actif, sens, p0, rel, regle, trig_t=t if t else None)
            compte = sg.compter(lect)
            if compte["pour"] < compte["contre"]:
                base["filtres_ecartes"].append({"actif": actif, "pour": compte["pour"], "contre": compte["contre"]})
                continue
            rang = ind.val("rang", jour, actif)
            candidats.append((sens, actif, p0, trig, lect, compte, rang if sens > 0 else -rang))
    candidats.sort(key=lambda c: (c[6], c[3]["declencheur"] != "T", c[1]))  # meilleur classement d'abord, tendance avant momentum

    # ---------------------------------------------------------------- allocation du risque
    risque_ouvert = etat["risque_ouvert"]
    nb = etat["nb_positions"]
    expiration = instant_expiration(local.date(), regle)
    for sens, actif, p0, trig, lect, compte, _ in candidats:
        if nb >= regle.max_positions:
            base["blocages"].append(f"Quatre positions déjà ouvertes ou en attente : {actif} attend")
            continue
        atr = ind.val("atr", jour, actif)
        k = regle.k(trig["declencheur"])
        entree = trig["entree"]
        stop = entree - sens * k * atr
        dist = abs(entree - stop) / entree
        if not regle.distance_stop_min <= dist <= regle.distance_stop_max or stop <= 0:
            base["blocages"].append(f"{actif} : distance du stop hors limites ({fmt_nombre(dist * 100, 1)} %)")
            continue
        risque, reducteurs = risque_trade("B", marche_baissier=sg.marche_defavorable(lect), filtre_contre=sg.filtre_contraire(lect),
                                          repli=etat["repli"], risque_ouvert=risque_ouvert)
        if risque <= 0:
            if etat["repli"] >= regle.repli_arret:
                msg = "Capital de la stratégie 20 % sous son plus haut : plus de nouveau trade"
            else:
                msg = "Risque ouvert au plafond : plus de nouveau trade"
            if msg not in base["blocages"]:
                base["blocages"].append(msg)
            continue
        sens_txt = "achat" if sens > 0 else "vente"
        duree = regle.duree(trig["declencheur"])
        levier = informations_levier(sens_txt, dist, duree, regle.esperance_signal_r, regle.funding_base_annuel, regle.duree_max_perpetuel) \
            if drapeaux.afficher_levier else None
        i = marche.col(actif)
        bougies = marche.bougies_jour(jour, 23, actif)  # 23 jours clos, le dernier est `jour_donnees`
        bougie_jour = None if partiel is None else [float(partiel[0][i]), float(partiel[1][i]), float(partiel[2][i]), float(partiel[3][i])]
        base["propositions"].append({
            "id": f"{local.strftime('%Y%m%d')}-{actif}-{trig['declencheur']}",
            "actif": actif, "nom": NOMS[actif], "sens": sens_txt, "declencheur": trig["declencheur"],
            "mode": mode, "version_regle": regle.version, "niveau": "B",
            "cree_le": iso(instant), "jour_donnees": jour.strftime("%Y-%m-%d"), "expire_le": iso(expiration),
            "entree": entree, "entree_immediate": bool(trig["immediat"]), "prix_au_calcul": p0,
            "stop_initial": float(stop), "atr": float(atr), "k_atr": k, "distance_stop": float(dist),
            "frais": regle.frais, "frais_r": float(regle.frais / dist),
            "risque": float(risque), "reducteurs": reducteurs,
            "compte": compte, "lectures": [x.en_dict() for x in lect], "instrument": levier,
            "bougies": bougies, "bougie_jour": bougie_jour,
        })
        risque_ouvert += risque
        nb += 1

    resultat = {**base, "marche": _resume_marche(rel, lectures_btc),
                "reference": {"actif": "BTC", "lectures": [x.en_dict() for x in lectures_btc], "compte": sg.compter(lectures_btc)}}
    resultat["raisons"] = [] if base["propositions"] else raisons_aucun_trade(lectures_btc, base["nb_declencheurs"], base["blocages"], base["filtres_ecartes"])
    if detaille:
        par_actif = {}
        for actif in marche.symboles:
            lect = sg.lire_signaux(ind, jour, actif, 1, float(prix[marche.col(actif)]), rel, regle,
                                   trig_t=sg.declencheur_tendance(ind, jour, actif, float(prix[marche.col(actif)]), 1, regle))
            par_actif[actif] = {"lectures": [x.en_dict() for x in lect], "compte": sg.compter(lect)}
        resultat["lectures_actifs"] = par_actif
    return resultat
