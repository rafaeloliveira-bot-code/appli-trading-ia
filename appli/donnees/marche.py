"""Données de marché : bougies à l'heure (UTC) et leur agrégation en bougies d'une journée (UTC).

Une bougie à l'heure s'ouvre à l'instant `idx[k]` et se termine une heure plus tard. Elle n'est connue qu'une fois
terminée : `position(instant)` compte les bougies terminées à cet instant, rien de plus. Le moteur ne lit les données
qu'à travers ces méthodes, jamais le tableau entier : c'est la garde contre le regard vers le futur.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

UNE_HEURE = pd.Timedelta(hours=1)
UN_JOUR = pd.Timedelta(days=1)


@dataclass
class Marche:
    symboles: list
    idx: pd.DatetimeIndex  # instants d'ouverture des bougies horaires, UTC, sans trou
    o: np.ndarray  # (T, A)
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    v: np.ndarray  # volume en dollars
    source: str = "fictif"
    j_o: pd.DataFrame = field(init=False, repr=False)
    j_h: pd.DataFrame = field(init=False, repr=False)
    j_l: pd.DataFrame = field(init=False, repr=False)
    j_c: pd.DataFrame = field(init=False, repr=False)
    j_v: pd.DataFrame = field(init=False, repr=False)

    def __post_init__(self):
        if len(self.idx) != self.c.shape[0]:
            raise ValueError("une bougie par instant")
        # pandas 3 ne garantit plus la nanoseconde : on compare des durées, pas des entiers
        if len(self.idx) > 1 and not (np.diff(self.idx.values) == np.timedelta64(1, "h")).all():
            raise ValueError("les bougies horaires doivent se suivre sans trou")
        self._agreger_jours()

    # ------------------------------------------------------------------ agrégation
    def _agreger_jours(self):
        def cadre(a):
            return pd.DataFrame(a, index=self.idx, columns=self.symboles)

        jours = self.idx.normalize()
        nb = pd.Series(1, index=self.idx).groupby(jours).sum()
        complets = nb[nb == 24].index  # un jour n'existe que s'il a ses 24 bougies
        g = lambda df: df.groupby(jours)
        o, h, l, c, v = cadre(self.o), cadre(self.h), cadre(self.l), cadre(self.c), cadre(self.v)
        self.j_o = g(o).first().loc[complets]
        self.j_h = g(h).max().loc[complets]
        self.j_l = g(l).min().loc[complets]
        self.j_c = g(c).last().loc[complets]
        self.j_v = g(v).sum().loc[complets]

    # ------------------------------------------------------------------ lecture à un instant donné
    @property
    def fin(self) -> pd.Timestamp:
        """Instant où se termine la dernière bougie connue."""
        return self.idx[-1] + UNE_HEURE

    def position(self, instant) -> int:
        """Nombre de bougies horaires terminées à `instant` (le tableau est lu strictement avant)."""
        return int(self.idx.searchsorted(pd.Timestamp(instant), side="left"))

    def col(self, symbole: str) -> int:
        return self.symboles.index(symbole)

    def prix(self, instant) -> np.ndarray:
        """Dernier prix connu de chaque actif : clôture de la dernière bougie terminée."""
        n = self.position(instant)
        if n == 0:
            raise ValueError("aucune donnée avant cet instant")
        return self.c[n - 1].copy()

    def jour_partiel(self, instant):
        """Bougie du jour UTC en cours à `instant` : (ouverture, plus haut, plus bas, dernier prix) par actif, ou None."""
        instant = pd.Timestamp(instant)
        debut = int(self.idx.searchsorted(instant.normalize(), side="left"))
        n = self.position(instant)
        if n <= debut:
            return None
        return (self.o[debut].copy(), self.h[debut:n].max(axis=0), self.l[debut:n].min(axis=0), self.c[n - 1].copy())

    def dernier_jour_clos(self, instant) -> pd.Timestamp:
        """Dernier jour UTC entièrement terminé à `instant` (minuit UTC de ce jour)."""
        instant = pd.Timestamp(instant)
        jour = instant.normalize() - UN_JOUR if instant != instant.normalize() else instant - UN_JOUR
        if jour not in self.j_c.index:
            raise ValueError("jour clos introuvable : " + str(jour.date()))
        return jour

    def bougies_jour(self, jusqua_jour, nb: int, symbole: str) -> list:
        """Les `nb` dernières bougies quotidiennes closes, jusqu'à `jusqua_jour` inclus : [[o, h, l, c], ...]."""
        i = self.j_c.index.get_loc(jusqua_jour)
        s = slice(max(0, i - nb + 1), i + 1)
        return [[float(a), float(b), float(c), float(d)] for a, b, c, d in zip(
            self.j_o[symbole].iloc[s], self.j_h[symbole].iloc[s], self.j_l[symbole].iloc[s], self.j_c[symbole].iloc[s])]

    def tranche(self, debut, fin):
        """Bougies horaires terminées entre `debut` (inclus) et `fin` (inclus) : indices de position [i0, i1)."""
        i0 = int(self.idx.searchsorted(pd.Timestamp(debut), side="left"))
        i1 = self.position(fin)
        return i0, i1
