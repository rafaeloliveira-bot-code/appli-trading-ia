"""Marché FICTIF : 20 cryptos en bougies à l'heure, du 21 nov. 2022 au 17 déc. 2026 à 09:00 (heure de Paris).

Il existe parce que cet environnement n'a pas accès au réseau, et parce que les documents demandent une phase de simulation
avant toute proposition réelle. Ce n'est pas du marché réel et ses résultats ne prouvent rien sur une stratégie.

Construction :
- le bitcoin passe par des repères pris dans les documents du projet (creux de nov. 2022, sommet du 6 oct. 2025, choc du
  10-11 oct. 2025, repli de fév. 2026, creux du 5 déc. 2026, rebond du 7 déc., prix de la maquette le 13 déc.) ; entre deux
  repères, le chemin est un pont brownien : rendements à queues épaisses, volatilité qui se regroupe, tendances de plusieurs
  semaines (dérive qui revient lentement vers sa moyenne). Les tendances sont donc dans le marché par construction ;
- les 19 autres suivent le bitcoin avec un bêta, du bruit propre, et un rappel lent vers leur rapport moyen au bitcoin ;
  leur prix du 13 déc. est celui de la maquette quand elle en donne un.
Tout est déterministe : même graine, mêmes prix.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.signal import lfilter

from ..config import ACTIFS
from .marche import Marche, UNE_HEURE


def _t(s: str) -> pd.Timestamp:
    return pd.Timestamp(s, tz="UTC")


# (instant UTC, prix du bitcoin). Source : documents du projet, sauf les deux derniers (maquette, puis valeur inventée).
ANCRES_BTC = (
    (_t("2022-11-21 00:00"), 15_500.0),   # creux de nov. 2022 (« près de 15 500 USD »)
    (_t("2025-10-06 12:00"), 126_000.0),  # sommet historique (« autour de 126 000 USD »)
    (_t("2025-10-10 12:00"), 122_574.0),  # début du choc de liquidations (document sur le levier)
    (_t("2025-10-11 12:00"), 104_782.0),
    (_t("2026-02-06 12:00"), 60_000.0),   # « plus bas voisin de 60 000 USD en fév. 2026 »
    (_t("2026-07-08 12:00"), 64_400.0),
    (_t("2026-09-22 12:00"), 86_400.0),
    (_t("2026-11-07 12:00"), 75_800.0),
    (_t("2026-12-03 06:00"), 58_900.0),   # pic avant la chute (document sur le levier)
    (_t("2026-12-05 03:00"), 40_797.0),   # creux
    (_t("2026-12-07 12:00"), 48_200.0),   # rebond
    (_t("2026-12-09 06:00"), 47_589.0),   # « 47 589 USD à 6 h UTC le 9 déc. »
    (_t("2026-12-13 08:00"), 50_000.0),   # prix d'entrée de la maquette
    (_t("2026-12-17 08:00"), 51_300.0),   # inventé : 09:00 à Paris, aujourd'hui
)
# Volatilité annuelle de chaque tronçon (un de moins que de repères).
VOL_TRONCONS = (0.50, 0.70, 0.90, 0.70, 0.55, 0.55, 0.60, 0.85, 0.85, 0.75, 0.75, 0.75, 0.70)
ANCRE_ALTS = _t("2026-12-13 08:00")  # instant où les autres cryptos valent le prix de la maquette

HEURES_PAR_AN = 8760.0
NU = 4  # degrés de liberté de la loi de Student (queues épaisses)


def _student_unitaire(rng, taille):
    return rng.standard_t(NU, size=taille) / np.sqrt(NU / (NU - 2.0))


def _ar1(rng, n, phi, sd_stationnaire, colonnes=None):
    """Processus AR(1) d'écart-type stationnaire donné (en colonnes si `colonnes`)."""
    sd_bruit = sd_stationnaire * np.sqrt(1.0 - phi ** 2)
    forme = (n,) if colonnes is None else (n, colonnes)
    return lfilter([1.0], [1.0, -phi], rng.normal(0.0, sd_bruit, forme), axis=0)


def generer(graine: int = 7) -> Marche:
    rng = np.random.default_rng(graine)
    t0, fin = ANCRES_BTC[0][0], ANCRES_BTC[-1][0]
    n = int((fin - t0) / UNE_HEURE)  # bougies terminées avant `fin`
    idx = pd.date_range(t0, periods=n, freq="h")
    nb_actifs = len(ACTIFS)

    # ---------------------------------------------------------------- bitcoin : bruit, volatilité, dérive
    eps = _student_unitaire(rng, n)
    mult_vol = np.exp(_ar1(rng, n, 0.997, 0.35) - 0.5 * 0.35 ** 2)  # moyenne 1, mémoire d'une dizaine de jours
    derive_annuelle = _ar1(rng, n, np.exp(-np.log(2) / (40 * 24)), 0.8)  # tendances d'environ 40 jours
    k_anc = [int((t - t0) / UNE_HEURE) for t, _ in ANCRES_BTC]
    vol_h = np.empty(n)
    for (a, b), vol in zip(zip(k_anc[:-1], k_anc[1:]), VOL_TRONCONS):
        vol_h[a:b] = vol / np.sqrt(HEURES_PAR_AN)
    increments = derive_annuelle / HEURES_PAR_AN + vol_h * mult_vol * eps

    niveau = np.empty(n + 1)  # niveau[k] : prix à l'instant idx[k] (ouverture de la bougie k)
    niveau[0] = ANCRES_BTC[0][1]
    for i in range(len(ANCRES_BTC) - 1):
        a, b = k_anc[i], k_anc[i + 1]
        somme = np.cumsum(increments[a:b])
        delta = np.log(ANCRES_BTC[i + 1][1] / ANCRES_BTC[i][1])
        j = np.arange(1, b - a + 1)
        chemin = somme - (j / (b - a)) * (somme[-1] - delta)  # pont brownien : arrive exactement au repère suivant
        niveau[a + 1:b + 1] = ANCRES_BTC[i][1] * np.exp(chemin)
    log_btc = np.log(niveau)
    r_btc = np.diff(log_btc)

    # ---------------------------------------------------------------- les autres : bêta, bruit propre, rappel vers le rapport moyen
    log_prix = np.empty((n + 1, nb_actifs))
    k_alts = int((ANCRE_ALTS - t0) / UNE_HEURE)
    kappa = np.log(2) / (300 * 24)  # demi-vie de 300 jours
    mult_alt = np.exp(_ar1(rng, n, 0.997, 0.30, nb_actifs) - 0.5 * 0.30 ** 2)
    eps_alt = _student_unitaire(rng, (n, nb_actifs))
    for j, (sym, _, cible, beta, vol_propre) in enumerate(ACTIFS):
        if sym == "BTC":
            log_prix[:, j] = log_btc
            continue
        entree = (beta - 1.0) * r_btc + vol_propre / np.sqrt(HEURES_PAR_AN) * mult_alt[:, j] * eps_alt[:, j]
        x = lfilter([1.0], [1.0, -(1.0 - kappa)], entree)  # écart au rapport moyen, bien défini à l'instant k+1
        x = np.concatenate([[0.0], x])
        rho_moyen = np.log(cible) - log_btc[k_alts] - x[k_alts]  # le prix du 13 déc. est celui de la maquette
        log_prix[:, j] = log_btc + rho_moyen + x
    prix = np.exp(log_prix)

    # ---------------------------------------------------------------- bougies : ouverture, clôture, mèches, volume
    o, c = prix[:-1], prix[1:]
    ampleur = np.abs(np.log(c / o))
    ref = np.maximum(ampleur.mean(axis=0), 1e-6)
    s = ampleur + 0.5 * ref
    h = np.maximum(o, c) * np.exp(s * np.abs(rng.normal(size=(n, nb_actifs))) * 0.35)
    l = np.minimum(o, c) * np.exp(-s * np.abs(rng.normal(size=(n, nb_actifs))) * 0.35)
    base = np.array([5e8, 2.5e8, 6e7, 1.5e8, 1.2e8, 5e7, 6e7, 4e7, 4e7, 3e7, 2.5e7, 4e7, 3e7, 2e7, 2e7, 2e7, 2e7, 2e7, 1.5e7, 1.5e7])
    activite = _ar1(rng, n, 0.98, 0.4, nb_actifs)
    v = base * np.exp(activite) * (1.0 + 0.8 * ampleur / ref)

    return Marche([a[0] for a in ACTIFS], idx, o, h, l, c, v, source="fictif")
