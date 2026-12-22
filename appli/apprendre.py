"""Onglet Apprendre : le simulateur de risque et l'exemple de la semaine rejouée.

`simuler` reproduit pas à pas le calcul de la maquette (même générateur pseudo-aléatoire, mulberry32, même modèle) : à graine égale,
la page web et ce module donnent les mêmes courbes. Le modèle est un jouet pédagogique, pas une prévision :
- quatre trades par groupe, liés par un facteur commun (corrélation de 0,6) ;
- 35 % de trades gagnants ; un gain vaut ((espérance + frais + 0,65) / 0,35) R ; une perte vaut −1 R (−1,5 R dans 10 % des groupes : écart) ;
- frais de 0,05 R par trade ; 25 groupes, soit 100 trades ; 500 parcours.
"""
from __future__ import annotations

import math

SEUIL_VICTOIRE = 0.38532  # P(N > 0,38532) = 35 %
FRAIS_R = 0.05
REPLAY_JOURS = (  # exemple inventé : (prix, stop ou None, commentaire)
    (100.0, None, "Aucune proposition : le prix reste dans son canal."),
    (101.2, None, "Toujours rien. L'application n'invente pas de trade."),
    (105.0, 98.0, "Sortie de canal : proposition d'achat à 105, stop à 98."),
    (108.5, 101.0, "Le prix monte. Le stop suiveur remonte à 101."),
    (111.0, 103.5, "Le stop monte à 103,5. Le trade est en gain sur le papier."),
    (107.0, 103.5, "Le prix recule. Le stop, lui, ne redescend jamais."),
    (102.8, 103.5, "Stop touché à 103,5 : environ −0,2 R avant frais. Un trade en gain peut finir en perte."),
)


def _imul(a: int, b: int) -> int:
    return (a * b) & 0xFFFFFFFF


class Mulberry32:
    def __init__(self, graine: int):
        self.a = int(graine) & 0xFFFFFFFF

    def uniforme(self) -> float:
        self.a = (self.a + 0x6D2B79F5) & 0xFFFFFFFF
        t = self.a
        t = _imul(t ^ (t >> 15), t | 1)
        t ^= (t + _imul(t ^ (t >> 7), t | 61)) & 0xFFFFFFFF
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296.0

    def normale(self) -> float:
        u1 = self.uniforme()
        u2 = self.uniforme()
        return math.sqrt(-2.0 * math.log(1.0 - u1)) * math.cos(2.0 * math.pi * u2)


def _arrondi(v: float) -> int:
    """Math.round de JavaScript : la moitié s'arrondit vers le haut."""
    return int(math.floor(v + 0.5))


def _mediane(liste: list) -> float:
    return sorted(liste)[len(liste) // 2]


def parcours(rng: Mulberry32, risque_pct: float, fonctionne: bool, groupes: int = 25) -> dict:
    gain = ((0.15 if fonctionne else -0.05) + 0.05 + 0.65) / 0.35
    cap = pic = 100.0
    repli = 0.0
    chemin = [cap]
    s_commun, s_propre = math.sqrt(0.6), math.sqrt(0.4)
    for _ in range(groupes):
        commun = rng.normale()
        ecart = rng.uniforme() < 0.1
        r = 0.0
        for _ in range(4):
            gagne = s_commun * commun + s_propre * rng.normale() > SEUIL_VICTOIRE
            r += (gain if gagne else (-1.5 if ecart else -1.0)) - FRAIS_R
        cap = max(0.0, cap * (1.0 + risque_pct / 100.0 * r))
        pic = max(pic, cap)
        repli = max(repli, 1.0 - cap / pic)
        chemin.append(cap)
    return {"chemin": chemin, "fin": cap, "repli": repli}


def simuler(risque_pct: float, fonctionne: bool, graine: int, trajets: int = 500, groupes: int = 25) -> dict:
    """500 parcours de 25 groupes de 4 trades : trente courbes, la médiane, et trois chiffres typiques."""
    rng = Mulberry32(graine)
    runs = [parcours(rng, risque_pct, fonctionne, groupes) for _ in range(trajets)]
    montres = runs[:30]
    tous_points = [v for r in montres for v in r["chemin"]]
    bas, haut = min(tous_points + [95.0]), max(tous_points + [105.0])
    mediane = [_mediane([r["chemin"][i] for r in runs]) for i in range(groupes + 1)]
    return {
        "risque_pct": risque_pct, "fonctionne": bool(fonctionne), "graine": int(graine),
        "chemins": [[round(v, 4) for v in r["chemin"]] for r in montres],
        "mediane": [round(v, 4) for v in mediane],
        "bas": bas, "haut": haut,
        "fin_typique": _arrondi(_mediane([r["fin"] for r in runs])),
        "repli_typique": _arrondi(_mediane([r["repli"] for r in runs]) * 100),
        "en_perte": _arrondi(sum(1 for r in runs if r["fin"] < 100.0) / trajets * 100),
    }


def resultat_trompeur(risque_pct: float = 0.25, essais: int = 2000, graine: int = 2026) -> dict:
    """Après 100 trades : quelle part des essais « se trompe de signe » ?

    Une stratégie qui marche (+0,15 R net par trade) finit en perte, ou une stratégie sans avantage (−0,05 R) finit en gain."""
    rng = Mulberry32(graine)
    perd_bonne = sum(1 for _ in range(essais) if parcours(rng, risque_pct, True)["fin"] < 100.0)
    gagne_mauvaise = sum(1 for _ in range(essais) if parcours(rng, risque_pct, False)["fin"] > 100.0)
    a, b = perd_bonne / essais, gagne_mauvaise / essais
    return {"bonne_parait_perdante": a, "mauvaise_parait_gagnante": b, "moyenne": (a + b) / 2, "essais": essais}


def donnees() -> dict:
    """Ce qu'envoie l'interface : l'exemple rejoué, et les réglages du simulateur."""
    return {
        "replay": [{"prix": p, "stop": s, "texte": t} for p, s, t in REPLAY_JOURS],
        "replay_note": "Semaine inventée pour illustrer.",
        "simulateur": {"risque_min": 0.25, "risque_max": 3.0, "pas": 0.25, "defaut": 0.25, "trajets": 500, "groupes": 25,
                       "titre": "Que deviennent 100 € en 100 trades ?",
                       "note": "Illustration avec des hypothèses de travail (35 % de trades gagnants, positions liées par groupes de 4). "
                               "Ce n'est pas une prévision."},
    }
