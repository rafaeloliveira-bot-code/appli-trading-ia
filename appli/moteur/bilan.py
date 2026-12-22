"""Bilan de la stratégie, lu dans le journal seulement.

Règles du document « structure_interactive_application » :
- résultats en R, nets de frais ; les propositions expirées ne comptent ni en gain ni en perte ;
- le taux de réussite s'affiche toujours avec sa marge d'incertitude (intervalle de Wilson à 95 %) ;
- « trop peu de trades pour conclure » : même après 100 trades, le résultat trompe encore environ une fois sur trois ;
- un déclencheur est suspendu s'il perd plus de 41 R sur 100 trades ; la santé se lit sur ces 100 derniers trades.
"""
from __future__ import annotations

import math

import pandas as pd

from ..config import DECLENCHEURS, DECLENCHEURS_COURT, REGLE, RegleV1
from ..formats import fmt_r

Z95 = 1.96
# identifiant -> (jours, libellé) ; « 3 mois » vaut 92 jours, comme dans la maquette
PERIODES = {"30": (30, "Sur 30 jours"), "90": (92, "Sur 3 mois"), "all": (None, "Depuis le début")}
UNE_FOIS_SUR_TROIS = ("Même après 100 trades, le résultat trompe encore environ une fois sur trois : "
                      "une bonne stratégie paraît perdante, ou l'inverse.")


def intervalle_wilson(gagnes: int, n: int, z: float = Z95):
    """Intervalle de confiance du taux de réussite, ou None sans trade."""
    if n <= 0:
        return None
    p = gagnes / n
    d = 1.0 + z * z / n
    milieu = (p + z * z / (2 * n)) / d
    demi = z / d * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, milieu - demi), min(1.0, milieu + demi)


def _compte(k: int, un: str, plusieurs: str) -> str:
    return f"{k} {plusieurs if k > 1 else un}"


def courbe_r(fermes: list) -> tuple[list, float, float]:
    """Résultat cumulé en R après chaque trade terminé, plus grand repli depuis un sommet (en R, positif)."""
    cum, pic, repli = 0.0, 0.0, 0.0
    points = [{"i": 0, "cum": 0.0}]
    for i, t in enumerate(fermes, 1):
        cum += t["r_net"]
        pic = max(pic, cum)
        repli = max(repli, pic - cum)
        points.append({"i": i, "cum": round(cum, 4), "id": t["id"], "actif": t["actif"], "r": round(t["r_net"], 4),
                       "sortie_le": t["sortie_le"], "entre_le": t["entre_le"]})
    return points, cum, repli


def sante(journal, mode: str, version: str, regle: RegleV1 = REGLE) -> list:
    """Santé de chaque déclencheur : somme en R des 100 derniers trades terminés depuis la dernière reprise."""
    suspendus = journal.suspendus(mode, version)
    sortie = []
    for decl, nom in DECLENCHEURS.items():
        liste = journal.r_derniers(mode, version, decl, journal.depuis_reprise(mode, version, decl), regle.fenetre_suspension)
        total = sum(liste)
        part = min(1.0, max(0.0, -total) / abs(regle.seuil_suspension_r))
        sortie.append({
            "declencheur": decl, "nom": nom, "total_r": round(total, 2), "n": len(liste), "sur": regle.fenetre_suspension,
            "barre": round(part, 4), "seuil_r": regle.seuil_suspension_r, "suspendu": decl in suspendus,
            "note": f"{len(liste)} trades sur {regle.fenetre_suspension} · suspendu au-delà de {fmt_r(regle.seuil_suspension_r, '').strip()} R",
        })
    return sortie


def bilan(trades: list, sante_liste: list, instant, periode: str = "all", regle: RegleV1 = REGLE) -> dict:
    """`trades` : tous les trades d'un mode et d'une version (dicts du journal). La période se compte depuis la création."""
    jours, libelle = PERIODES[periode]
    if jours is None:
        dans = list(trades)
    else:
        limite = pd.Timestamp(instant) - pd.Timedelta(days=jours)
        dans = [t for t in trades if pd.Timestamp(t["cree_le"]) >= limite]
    fermes = sorted((t for t in dans if t["statut"] == "termine"), key=lambda t: (t["sortie_le"], t["id"]))
    gagnes = [t for t in fermes if t["r_net"] > 0]
    perdus = [t for t in fermes if t["r_net"] <= 0]
    n = len(fermes)
    courbe, total, repli = courbe_r(fermes)
    capital = 1.0
    for t in fermes:
        capital *= 1.0 + t["risque"] * t["r_net"]
    iv = intervalle_wilson(len(gagnes), n)
    en_cours = [t for t in dans if t["statut"] in ("proposee", "ouvert")]
    expirees = [t for t in dans if t["statut"] == "expiree"]
    trop_peu = n < regle.trades_pour_conclure

    texte_total = f"{_compte(n, 'trade terminé', 'trades terminés')} · {_compte(len(gagnes), 'gagné', 'gagnés')} · total {fmt_r(total)}"
    par_decl = {s["declencheur"]: s for s in sante_liste}
    fin = ("C'est trop peu pour dire si la stratégie marche." if trop_peu
           else "Assez pour une première lecture, pas pour une certitude. " + UNE_FOIS_SUR_TROIS)
    if n:
        texte_bilan = (f"{libelle} : {_compte(n, 'trade terminé', 'trades terminés')}, {_compte(len(gagnes), 'gagné', 'gagnés')}, "
                       f"total {fmt_r(total)}, pire repli {fmt_r(-repli)}. Par signal déclencheur"
                       f"{'' if periode == 'all' else ' (depuis le début)'} : tendance {fmt_r(par_decl['T']['total_r'])}, "
                       f"momentum {fmt_r(par_decl['M']['total_r'])}. {fin}")
    else:
        texte_bilan = "Aucun trade terminé sur cette période."
    if trop_peu:
        trop_peu_texte = f"{_compte(n, 'trade', 'trades')} : trop peu pour juger la stratégie. {UNE_FOIS_SUR_TROIS}"
    else:
        trop_peu_texte = f"{_compte(n, 'trade', 'trades')} : une première lecture, pas une preuve. {UNE_FOIS_SUR_TROIS}"

    return {
        "periode": periode, "libelle": libelle,
        "propositions": len(dans), "n": n, "gagnes": len(gagnes), "perdus": len(perdus),
        "taux": (len(gagnes) / n) if n else None,
        "marge": None if iv is None else [round(iv[0], 4), round(iv[1], 4)],
        "marge_texte": "" if iv is None else f"marge : {round(iv[0] * 100)} à {round(iv[1] * 100)} %",
        "total_r": round(total, 4), "capital_pct": round((capital - 1.0) * 100, 3),
        "gain_moyen_r": round(sum(t["r_net"] for t in gagnes) / len(gagnes), 4) if gagnes else None,
        "perte_moyenne_r": round(sum(t["r_net"] for t in perdus) / len(perdus), 4) if perdus else None,
        "pire_repli_r": round(repli, 4),
        "expirees": len(expirees), "non_terminees": len(en_cours),
        "courbe": courbe,
        "trop_peu": trop_peu, "trades_pour_conclure": regle.trades_pour_conclure,
        "texte_resume": texte_total, "texte_trop_peu": trop_peu_texte, "texte_bilan": texte_bilan,
        "sante": sante_liste,
    }


def bilans(journal, instant, mode: str, version: str, regle: RegleV1 = REGLE) -> dict:
    """Les trois périodes de l'écran Historique."""
    s = sante(journal, mode, version, regle)
    trades = journal.tous(mode, version)
    return {p: bilan(trades, s, instant, p, regle) for p in PERIODES}
