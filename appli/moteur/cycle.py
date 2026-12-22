"""Vie d'un trade, de la proposition à la sortie.

Tout se passe bougie à l'heure par bougie à l'heure, sans jamais lire au-delà de l'instant traité. Conventions (règle v1) :
- une proposition « immédiate » est ouverte à sa création, au prix du calcul ; sinon un ordre d'achat en attente (au-dessus du
  prix) est déclenché par le plus haut de la bougie, au niveau prévu, ou à l'ouverture si elle le dépasse déjà (écart) ;
- la proposition expire à 15:00 (Paris) : elle ne compte alors ni en gain ni en perte ;
- le stop est touché dès que le plus bas passe dessous ; si la bougie ouvre déjà dessous, la sortie se fait à l'ouverture ;
- si l'entrée et le stop tombent dans la même bougie à l'heure, on suppose le pire : entrée, puis stop ;
- à chaque calcul de 09:00, le stop suiveur remonte à (plus haut des clôtures depuis l'entrée) − k × ATR ; il ne descend jamais ;
  s'il se trouve déjà au-dessus du prix, la position se ferme au prix du moment ;
- un évènement est daté de la fin de la bougie où il a eu lieu : c'est l'instant où l'application le sait.
Le résultat en R mesure le gain ou la perte par rapport au risque PRÉVU (entrée prévue − stop), frais compris.
"""
from __future__ import annotations

import pandas as pd

from ..config import DECLENCHEURS, DRAPEAUX, REGLE, Drapeaux, RegleV1
from ..donnees.marche import UN_JOUR, UNE_HEURE, Marche
from . import propositions as pr


def sens_de(t: dict) -> int:
    return 1 if t["sens"] == "achat" else -1


def resultat_r(sens: int, entree: float, sortie: float, entree_prevue: float, stop_initial: float, frais: float) -> dict:
    """R brut, frais en R et R net. 1 R = distance entre l'entrée prévue et le stop initial."""
    unite = abs(entree_prevue - stop_initial)
    if unite <= 0:
        raise ValueError("entrée prévue et stop initial identiques")
    brut = sens * (sortie - entree) / unite
    frais_r = frais * entree_prevue / unite
    return {"r_brut": brut, "frais_r": frais_r, "r_net": brut - frais_r}


# ---------------------------------------------------------------------- bougies d'une journée
def _bougie(marche: Marche, actif: str, j) -> dict:
    return {"jour": j.strftime("%Y-%m-%d"), "o": float(marche.j_o.at[j, actif]), "h": float(marche.j_h.at[j, actif]),
            "l": float(marche.j_l.at[j, actif]), "c": float(marche.j_c.at[j, actif]), "partielle": False}


def bougies_closes(marche: Marche, actif: str, jour_debut, jour_fin) -> list:
    """Bougies d'une journée (UTC) closes, du `jour_debut` au `jour_fin` inclus."""
    idx = marche.j_c.index
    return [_bougie(marche, actif, j) for j in idx[(idx >= pd.Timestamp(jour_debut)) & (idx <= pd.Timestamp(jour_fin))]]


def bougies_depuis(marche: Marche, actif: str, jour_debut, instant) -> list:
    """Bougies d'une journée (UTC) du `jour_debut` à `instant` : les jours clos, puis la bougie partielle du jour en cours."""
    ref = pd.Timestamp(instant) - pd.Timedelta(seconds=1)  # minuit pile : le jour qui vient de finir est complet
    jour_ref = ref.normalize()
    sortie = bougies_closes(marche, actif, jour_debut, jour_ref - UN_JOUR)
    partiel = marche.jour_partiel(ref)
    if partiel is not None and jour_ref >= pd.Timestamp(jour_debut):
        i = marche.col(actif)
        sortie.append({"jour": jour_ref.strftime("%Y-%m-%d"), "o": float(partiel[0][i]), "h": float(partiel[1][i]),
                       "l": float(partiel[2][i]), "c": float(partiel[3][i]), "partielle": True})
    return sortie


def _jour_debut_trace(journal, trade_id: str) -> pd.Timestamp:
    """Premier jour dont la bougie n'est pas encore dans le journal du trade."""
    dernier = pd.Timestamp(journal.propositions[trade_id]["jour_donnees"], tz="UTC")
    for e in journal.evenements[trade_id]:
        if e["type"] == "suivi_jour" and e["bougies"]:
            dernier = max(dernier, pd.Timestamp(e["bougies"][-1]["jour"], tz="UTC"))
    return dernier + UN_JOUR


# ---------------------------------------------------------------------- enregistrement d'un calcul
def enregistrer(journal, resultat: dict) -> list:
    """Note le calcul (même sans proposition), puis chaque proposition. Les ouvertures immédiates sont notées à l'instant du calcul."""
    journal.enregistrer_calcul(resultat)
    ids = []
    for p in resultat["propositions"]:
        journal.creer(p)
        ids.append(p["id"])
        if p["entree_immediate"]:
            journal.evenement(p["id"], "entree", p["cree_le"], {"prix": p["entree"], "prevu": p["entree"], "glissement_r": 0.0, "immediate": True})
    return ids


# ---------------------------------------------------------------------- sorties
def _sortir(journal, marche, tid: str, prix: float, instant, motif: str, extra: dict | None = None) -> dict:
    p, e = journal.propositions[tid], journal.etats[tid]
    r = resultat_r(sens_de(p), e["prix_entree"], prix, p["entree"], p["stop_initial"], p["frais"])
    bougies = bougies_depuis(marche, p["actif"], _jour_debut_trace(journal, tid), instant)
    donnees = journal.evenement(tid, "sortie", instant, {"motif": motif, "prix": float(prix), **r, "bougies": bougies, **(extra or {})})
    return {"trade": tid, "instant": pr.iso(instant), **donnees}


def _expirer(journal, marche, tid: str, instant) -> dict:
    p = journal.propositions[tid]
    bougies = bougies_depuis(marche, p["actif"], _jour_debut_trace(journal, tid), instant)
    donnees = journal.evenement(tid, "expiree", instant, {"motif": "delai", "bougies": bougies})
    return {"trade": tid, "instant": pr.iso(instant), **donnees}


def _frontiere(journal, tid: str) -> str:
    """Instant (ISO) jusqu'où ce trade a déjà été traité : son dernier évènement, ou sa création."""
    ev = journal.evenements[tid]
    return ev[-1]["instant"] if ev else journal.propositions[tid]["cree_le"]


def _barre(journal, marche: Marche, k: int, fin, tid: str, sortie: list) -> bool:
    """Traite une bougie à l'heure pour un trade. Renvoie True si le trade s'est terminé (sortie).

    Une bougie déjà couverte par un évènement du trade est ignorée : rejouer une période après une interruption
    ne peut ni doubler une entrée ni appliquer à d'anciennes bougies un stop relevé depuis."""
    p, e = journal.propositions[tid], journal.etats[tid]
    if pr.iso(fin) <= _frontiere(journal, tid):
        return False
    sens = sens_de(p)
    i = marche.col(p["actif"])
    o, h, l = float(marche.o[k, i]), float(marche.h[k, i]), float(marche.l[k, i])
    expire = pd.Timestamp(p["expire_le"])
    unite = abs(p["entree"] - p["stop_initial"])

    if e["statut"] == "proposee":
        if fin > expire:  # rattrapage après une interruption : elle a expiré à 15:00
            sortie.append(_expirer(journal, marche, tid, expire))
            return False
        declenche = h >= p["entree"] if sens > 0 else l <= p["entree"]
        if declenche:
            remplissage = max(o, p["entree"]) if sens > 0 else min(o, p["entree"])
            glissement = sens * (remplissage - p["entree"]) / unite
            donnees = journal.evenement(tid, "entree", fin, {"prix": float(remplissage), "prevu": p["entree"],
                                                              "glissement_r": round(glissement, 4), "immediate": False})
            sortie.append({"trade": tid, "instant": pr.iso(fin), **donnees})
            stop = e["stop_actuel"]
            if (l <= stop) if sens > 0 else (h >= stop):  # même bougie : on suppose le pire
                sortie.append(_sortir(journal, marche, tid, stop, fin, "stop", {"gap": False, "meme_bougie": True}))
                return True
            return False
        if fin >= expire:
            sortie.append(_expirer(journal, marche, tid, expire))
        return False

    if e["statut"] == "ouvert":
        stop = e["stop_actuel"]
        if (l <= stop) if sens > 0 else (h >= stop):
            gap = (o <= stop) if sens > 0 else (o >= stop)
            sortie.append(_sortir(journal, marche, tid, o if gap else stop, fin, "stop", {"gap": bool(gap), "meme_bougie": False}))
            return True
    return False


def avancer(journal, marche: Marche, de, a, *, mode: str, version: str = REGLE.version, regle: RegleV1 = REGLE) -> list:
    """Traite les bougies à l'heure terminées entre `de` et `a` pour tous les trades vivants. Renvoie les évènements créés.

    `de` vaut None pour reprendre là où chaque trade en est resté."""
    if de is None:
        reste = [_frontiere(journal, t) for t in journal.vivants
                 if journal.propositions[t]["mode"] == mode and journal.propositions[t]["version_regle"] == version]
        if not reste:
            return []
        de = pd.Timestamp(min(reste))
    i0, i1 = marche.tranche(pd.Timestamp(de), pd.Timestamp(a))
    sortie: list = []
    for k in range(i0, i1):
        fin = marche.idx[k] + UNE_HEURE
        sorti = False
        for tid in list(journal.vivants):
            p = journal.propositions[tid]
            if p["mode"] != mode or p["version_regle"] != version:
                continue
            sorti |= _barre(journal, marche, k, fin, tid, sortie)
        if sorti:
            sortie += verifier_suspension(journal, fin, mode=mode, version=version, regle=regle)
    return sortie


# ---------------------------------------------------------------------- 09:00 : stops suiveurs
def mettre_a_jour_stops(journal, marche: Marche, ind, instant, *, mode: str, version: str = REGLE.version,
                        regle: RegleV1 = REGLE) -> list:
    """Au calcul de 09:00 : trace le jour clos de chaque position ouverte, puis remonte son stop (jamais vers le bas)."""
    instant = pd.Timestamp(instant)
    jour = marche.dernier_jour_clos(instant)
    prix = marche.prix(instant)
    sortie: list = []
    for tid in list(journal.vivants):
        p, e = journal.propositions[tid], journal.etats[tid]
        if p["mode"] != mode or p["version_regle"] != version or e["statut"] != "ouvert":
            continue
        entre = pd.Timestamp(e["entre_le"])
        premier = entre.normalize()
        if premier > jour:  # entrée après la dernière clôture : rien à suivre encore
            continue
        sens, actif = sens_de(p), p["actif"]
        debut = _jour_debut_trace(journal, tid)
        bougies = bougies_closes(marche, actif, debut, jour)
        if bougies:
            donnees = journal.evenement(tid, "suivi_jour", instant, {"bougies": bougies, "stop": e["stop_actuel"]})
            sortie.append({"trade": tid, "instant": pr.iso(instant), **donnees})
        clotures = marche.j_c[actif].loc[premier:jour]
        ref = float(clotures.max() if sens > 0 else clotures.min())
        atr = ind.val("atr", jour, actif)
        nouveau = ref - sens * p["k_atr"] * atr
        if sens * (nouveau - e["stop_actuel"]) <= 0:
            continue
        p_now = float(prix[marche.col(actif)])
        if sens * (nouveau - p_now) >= 0:  # le stop suiveur est déjà franchi : on ferme au prix du moment
            sortie.append(_sortir(journal, marche, tid, p_now, instant, "stop_suiveur",
                                  {"gap": False, "meme_bougie": False, "stop_suiveur": float(nouveau)}))
            continue
        donnees = journal.evenement(tid, "stop_remonte", instant, {
            "ancien": e["stop_actuel"], "nouveau": float(nouveau), "jour_donnees": jour.strftime("%Y-%m-%d"),
            "reference": ref, "atr": float(atr), "k_atr": p["k_atr"]})
        sortie.append({"trade": tid, "instant": pr.iso(instant), **donnees})
    sortie += verifier_suspension(journal, instant, mode=mode, version=version, regle=regle)
    return sortie


# ---------------------------------------------------------------------- suspension d'un déclencheur
def verifier_suspension(journal, instant, *, mode: str, version: str = REGLE.version, regle: RegleV1 = REGLE) -> list:
    """Suspend un déclencheur qui perd plus de 41 R sur ses 100 derniers trades (depuis sa dernière reprise)."""
    sortie = []
    suspendus = journal.suspendus(mode, version)
    for decl in DECLENCHEURS:
        if decl in suspendus:
            continue
        liste = journal.r_derniers(mode, version, decl, journal.depuis_reprise(mode, version, decl), regle.fenetre_suspension)
        if len(liste) < regle.fenetre_suspension:
            continue
        somme = sum(liste)
        if somme < regle.seuil_suspension_r:
            d = journal.evenement_signal(mode, version, decl, "signal_suspendu", instant,
                                         {"somme_r": round(somme, 2), "n": len(liste), "seuil_r": regle.seuil_suspension_r})
            sortie.append({"signal": decl, "instant": pr.iso(instant), **d})
    return sortie


def reprendre(journal, instant, *, mode: str, declencheur: str, version: str = REGLE.version) -> dict:
    """Reprise manuelle d'un déclencheur suspendu : une décision de l'équipe, jamais automatique."""
    if declencheur not in journal.suspendus(mode, version):
        raise ValueError("ce déclencheur n'est pas suspendu")
    d = journal.evenement_signal(mode, version, declencheur, "signal_repris", instant, {})
    return {"signal": declencheur, "instant": pr.iso(instant), **d}


# ---------------------------------------------------------------------- le calcul de 09:00, de bout en bout
def executer_calcul(journal, marche: Marche, ind, fournisseur, instant, *, mode: str, version: str = REGLE.version,
                    regle: RegleV1 = REGLE, drapeaux: Drapeaux = DRAPEAUX, depuis=None, detaille: bool = False) -> dict:
    """Avance les trades jusqu'à `instant`, remonte les stops, calcule et enregistre. Idempotent : un calcul déjà noté est refusé."""
    instant = pd.Timestamp(instant)
    if journal.calcul_existe(instant):
        raise ValueError("calcul déjà enregistré pour " + pr.iso(instant))
    evts: list = avancer(journal, marche, depuis, instant, mode=mode, version=version, regle=regle)
    evts += mettre_a_jour_stops(journal, marche, ind, instant, mode=mode, version=version, regle=regle)
    etat = journal.etat_strategie(mode, version)
    resultat = pr.calculer(marche, ind, fournisseur, instant, etat, regle, drapeaux, mode, detaille)
    ids = enregistrer(journal, resultat)
    resultat["evenements"] = evts
    resultat["ids"] = ids
    resultat["etat_avant"] = {"risque_ouvert": etat["risque_ouvert"], "nb_positions": etat["nb_positions"], "repli": etat["repli"],
                              "suspendus": sorted(etat["suspendus"])}
    return resultat
