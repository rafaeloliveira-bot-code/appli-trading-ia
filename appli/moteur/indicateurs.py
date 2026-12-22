"""Indicateurs sur bougies d'une journée (UTC). Tableaux : une ligne par jour, une colonne par actif.

Toutes les fenêtres se terminent au jour courant (incluses) : la valeur d'un jour ne dépend jamais des jours suivants.
Le test `test_pas_de_regard_vers_le_futur` le vérifie en recalculant sur des données tronquées.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def atr(h: pd.DataFrame, l: pd.DataFrame, c: pd.DataFrame, n: int = 14) -> pd.DataFrame:
    """ATR de Wilder : moyenne mobile exponentielle (alpha = 1/n) de l'amplitude vraie."""
    pc = c.shift(1)
    tr = np.maximum(h - l, np.maximum((h - pc).abs(), (l - pc).abs())).fillna(h - l)
    return tr.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()


def canal_haut(h: pd.DataFrame, n: int) -> pd.DataFrame:
    """Plus haut des n derniers jours, jour courant inclus."""
    return h.rolling(n, min_periods=n).max()


def canal_bas(l: pd.DataFrame, n: int) -> pd.DataFrame:
    return l.rolling(n, min_periods=n).min()


def score_ensemble(h, l, c, horizons) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Part des horizons où la clôture est au-dessus du milieu du canal ; nombre d'horizons calculables."""
    votes, valides = [], []
    for n in horizons:
        milieu = (canal_haut(h, n) + canal_bas(l, n)) / 2.0
        ok = milieu.notna()
        votes.append((c > milieu).where(ok, 0).astype(float))
        valides.append(ok.astype(float))
    nb = sum(valides)
    score = (sum(votes) / nb.replace(0, np.nan))
    return score, nb


def rendement(c: pd.DataFrame, n: int) -> pd.DataFrame:
    return c / c.shift(n) - 1.0


def volatilite_jour(c: pd.DataFrame, n: int) -> pd.DataFrame:
    """Écart-type des rendements logarithmiques quotidiens sur n jours."""
    return np.log(c / c.shift(1)).rolling(n, min_periods=n).std()


def z_momentum(c: pd.DataFrame, n: int = 30) -> pd.DataFrame:
    """Hausse des n derniers jours rapportée à la volatilité : « forte au regard de la volatilité »."""
    return rendement(c, n) / (volatilite_jour(c, n) * np.sqrt(n))


def rang_transversal(rend: pd.DataFrame) -> pd.DataFrame:
    """Rang de chaque actif parmi les autres, le même jour : 1 = meilleur rendement."""
    return rend.rank(axis=1, ascending=False, method="min")


def vwap_glissant(c: pd.Series, v: pd.Series, n: int) -> pd.Series:
    return (c * v).rolling(n, min_periods=n).sum() / v.rolling(n, min_periods=n).sum()


def vwap_exponentiel(c: pd.Series, v: pd.Series, demi_vie: float) -> pd.Series:
    num = (c * v).ewm(halflife=demi_vie, adjust=False).mean()
    den = v.ewm(halflife=demi_vie, adjust=False).mean()
    return num / den
