"""Indicateurs quotidiens de tous les actifs, calculés une fois, lus par jour clos."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import REGLE, RegleV1
from ..donnees.marche import Marche
from . import indicateurs as ind


class Indicateurs:
    """Chaque tableau a une ligne par jour clos et une colonne par actif. Une valeur ne dépend que de ce jour et des précédents."""

    def __init__(self, marche: Marche, regle: RegleV1 = REGLE):
        c, h, l = marche.j_c, marche.j_h, marche.j_l
        self.jours = c.index
        self.symboles = list(c.columns)
        self.regle = regle
        tableaux = {
            "atr": ind.atr(h, l, c, regle.atr_periode),
            "haut": ind.canal_haut(h, regle.horizon_reference),
            "bas": ind.canal_bas(l, regle.horizon_reference),
            "z": ind.z_momentum(c, regle.fenetre_momentum),
            "rend": ind.rendement(c, regle.fenetre_classement),
            "close": c,
        }
        tableaux["score"], tableaux["nb_h"] = ind.score_ensemble(h, l, c, regle.horizons)
        tableaux["rang"] = ind.rang_transversal(tableaux["rend"])
        self._t = {k: v.to_numpy(dtype=float) for k, v in tableaux.items()}
        self._pos = {j: i for i, j in enumerate(self.jours)}
        self._col = {s: i for i, s in enumerate(self.symboles)}

    def pos(self, jour) -> int:
        return self._pos[pd.Timestamp(jour)]

    def val(self, nom: str, jour, actif: str, decalage: int = 0) -> float:
        i = self._pos[pd.Timestamp(jour)] - decalage
        return float(self._t[nom][i, self._col[actif]]) if i >= 0 else float("nan")

    def valide(self, *valeurs) -> bool:
        return all(np.isfinite(v) for v in valeurs)

    def nb_jours(self, jour) -> int:
        return self.pos(jour) + 1
