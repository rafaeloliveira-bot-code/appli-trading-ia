"""Risque selon la fiabilité du signal (doc : gestion_risque_selon_fiabilite.md).

Principe : la fiabilité du signal règle la taille de la position ; le type de signal règle la sortie.
`taille_position` est recopiée du document, sans changement : c'est la seule source des chiffres de risque.
"""
from __future__ import annotations

NIVEAUX = {"A": (0.0050, 0.020), "B": (0.0025, 0.010)}  # (risque par trade, risque total ouvert)


def taille_position(capital, niveau, distance_stop, risque_ouvert=0.0,
                    marche_baissier=False, filtre_contre=False, repli=0.0, frais=0.002):
    """Renvoie (montant de la position, part du capital risquée).

    Les parts sont des fractions (0.12 = 12 %). repli = baisse du capital depuis son plus haut.
    """
    if distance_stop <= 0:
        raise ValueError("distance_stop doit être positive")
    if niveau not in NIVEAUX or repli >= 0.20:
        return 0.0, 0.0
    risque, plafond = NIVEAUX[niveau]
    for reducteur in (marche_baissier, filtre_contre, repli >= 0.10):
        if reducteur:
            risque *= 0.5
    risque = max(0.0, min(risque, plafond - risque_ouvert))
    return min(capital * risque / (distance_stop + frais), capital), risque


def risque_trade(niveau, *, marche_baissier=False, filtre_contre=False, repli=0.0, risque_ouvert=0.0):
    """Part du capital risquée par un nouveau trade (fraction) et réducteurs appliqués, via `taille_position`.

    Un niveau C ou non évalué donne 0 : simulation seulement. Plusieurs signaux B ne font pas un A : le niveau
    d'un trade est celui du signal déclencheur, un filtre ne fait que réduire.
    """
    _, risque = taille_position(1.0, niveau, 1.0, risque_ouvert, marche_baissier, filtre_contre, repli, frais=0.0)
    reducteurs = [nom for nom, actif in (
        ("marché baissier", marche_baissier),
        ("filtre contraire", filtre_contre),
        ("capital sous son plus haut", repli >= 0.10),
    ) if actif]
    return risque, reducteurs


def plafond_ouvert(niveau):
    return NIVEAUX[niveau][1] if niveau in NIVEAUX else 0.0
