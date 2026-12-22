"""Levier en crypto (doc : levier_crypto_regles.md).

Le levier n'ajoute pas de rendement : il multiplie le risque et il se paie. Il n'est JAMAIS un réglage de l'utilisateur :
la taille vient du risque (voir risque.py), le levier n'est que la marge bloquée chez la plateforme.
Les quatre premières fonctions sont recopiées du document, sans changement.
"""
from __future__ import annotations


def levier_max(distance_stop, mmr=0.005, multiple=3.0, plafond=2.0):
    """Levier maximal : liquidation au moins `multiple` fois plus loin que le stop, plafonné."""
    if distance_stop <= 0:
        raise ValueError("distance_stop doit être positive")
    securite = 1.0 / (multiple * distance_stop + mmr)
    return max(1.0, min(securite, plafond))


def distance_liquidation(levier, mmr=0.005):
    """Baisse qui liquide un long en marge isolée (hors frais et funding)."""
    if levier <= 0:
        raise ValueError("levier doit être positif")
    return 1.0 / levier - mmr


def cout_funding_r(jours, distance_stop, taux_annuel=0.1095):
    """Funding d'un long sur perpétuel, en R (1 R = distance_stop du montant de la position)."""
    if distance_stop <= 0:
        raise ValueError("distance_stop doit être positive")
    return taux_annuel * jours / 365.0 / distance_stop


def levier_kelly_perp(mu, sigma, ecart_funding=0.11):
    """Levier de Kelly sur perpétuel : (mu - écart de funding) / sigma^2, jamais négatif."""
    return max(0.0, (mu - ecart_funding) / sigma ** 2)


# ---------------------------------------------------------------- ajouts de l'application

REGLES_LEVIER = (
    "Marge isolée, jamais croisée.",
    "Stop posé chez la plateforme à l'ouverture.",
    "Garantie en stablecoin ou en bitcoin seulement.",
    "Capital déposé : la marge utile plus une réserve, le reste hors plateforme.",
    "Au-delà de deux semaines : comptant (1x) ou contrat à échéance.",
)


def choisir_instrument(sens, duree_prevue_jours, distance_stop, esperance_signal_r=0.15,
                       taux_funding=0.1095, duree_max=14):
    """Instrument d'après les règles « Durée » et « Coût » du document. Renvoie (instrument, raison).

    Coût : le funding attendu est retranché de l'espérance du signal avant l'ouverture. Pour une vente à découvert,
    le funding n'est pas compté comme un gain (prudence) ; seule la durée décide.
    """
    if sens == "achat":
        if duree_prevue_jours > duree_max:
            return "comptant", "Durée prévue de plus de deux semaines : comptant, sans levier."
        cout = cout_funding_r(duree_prevue_jours, distance_stop, taux_funding)
        if esperance_signal_r - cout <= 0:
            return "comptant", "Le funding absorbe le gain espéré : comptant, sans levier."
        return "perpetuel", "Durée courte et funding supportable : un perpétuel est possible, en marge isolée."
    if duree_prevue_jours > duree_max:
        return "echeance", "Une vente à découvert de plus de deux semaines passe par un contrat à échéance."
    return "perpetuel", "Vente à découvert de courte durée : un perpétuel est possible, en marge isolée."


def informations_levier(sens, distance_stop, duree_prevue_jours, esperance_signal_r=0.15,
                        taux_funding=0.1095, duree_max=14):
    """Ce que l'écran d'une proposition peut dire du levier. Information générale, rien n'est pré-rempli."""
    instrument, raison = choisir_instrument(sens, duree_prevue_jours, distance_stop, esperance_signal_r,
                                            taux_funding, duree_max)
    lev = levier_max(distance_stop)
    liq = distance_liquidation(lev)
    return {
        "instrument": instrument,
        "raison": raison,
        "levier_max": round(lev, 2),
        "distance_liquidation": round(liq, 4),
        "liquidation_sur_stop": round(liq / distance_stop, 2),
        "funding_30j_r": round(cout_funding_r(30, distance_stop, taux_funding), 3),
        "funding_duree_r": round(cout_funding_r(duree_prevue_jours, distance_stop, taux_funding), 3),
        "duree_prevue_jours": duree_prevue_jours,
        "regles": list(REGLES_LEVIER),
    }
