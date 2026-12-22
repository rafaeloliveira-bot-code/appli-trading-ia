"""Données hors prix : sentiment, dérivés, on-chain. Un fournisseur donne un `Releve` au dernier jour clos.

Règle : une donnée absente vaut `None`, jamais une valeur inventée. Le signal correspondant s'affiche alors
« Indisponible » et n'entre pas dans le calcul. Les vrais fournisseurs (alternative.me, Binance, CME, Glassnode,
CryptoQuant) s'ajoutent derrière cette même interface ; leurs prix et conditions sont dans le document des signaux.

`FournisseurFictif` dérive tout du prix et du volume simulés du bitcoin, sans regarder le futur. Ce sont des
APPROXIMATIONS pour que les signaux aient quelque chose à lire : ni le coût des détenteurs récents, ni le prix réalisé,
ni le funding ne sont les vraies séries.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.signal import lfilter

from ..moteur.indicateurs import rendement, vwap_exponentiel, vwap_glissant
from .marche import Marche

CHAMPS = ("sth_cout", "prix_realise", "pertes_realisees_7j", "pertes_seuil", "part_offre_profit",
          "funding_annualise", "open_interest", "open_interest_max", "basis_annualise", "fear_greed")


@dataclass(frozen=True)
class Releve:
    jour: pd.Timestamp
    btc: float  # clôture du bitcoin ce jour-là, référence des filtres de marché
    sth_cout: float | None = None
    prix_realise: float | None = None
    pertes_realisees_7j: float | None = None
    pertes_seuil: float | None = None
    part_offre_profit: float | None = None
    funding_annualise: float | None = None
    open_interest: float | None = None
    open_interest_max: float | None = None
    basis_annualise: float | None = None
    fear_greed: int | None = None
    sources: dict = field(default_factory=dict)


class Fournisseur:
    """Interface : un relevé par jour clos."""

    nom = "?"

    def releve(self, jour: pd.Timestamp) -> Releve:  # pragma: no cover
        raise NotImplementedError


def _valeur(serie: pd.Series, jour, entier=False):
    v = serie.get(jour)
    if v is None or not np.isfinite(v):
        return None
    return int(round(v)) if entier else float(v)


class FournisseurFictif(Fournisseur):
    nom = "simulé"

    def __init__(self, marche: Marche, graine: int = 11):
        rng = np.random.default_rng(graine)
        c, v = marche.j_c["BTC"], marche.j_v["BTC"]
        n = len(c)
        r7, r30, r90 = (rendement(c.to_frame(), k)["BTC"] for k in (7, 30, 90))
        vol30 = np.log(c / c.shift(1)).rolling(30, min_periods=30).std()
        vol_rang = vol30.rolling(365, min_periods=60).apply(lambda w: (w[:-1] < w[-1]).mean(), raw=True)

        def ar(phi, sd):
            return pd.Series(lfilter([1.0], [1.0, -phi], rng.normal(0, sd * np.sqrt(1 - phi ** 2), n)), index=c.index)

        t = pd.DataFrame(index=c.index)
        t["sth_cout"] = vwap_glissant(c, v, 155)
        t["prix_realise"] = vwap_exponentiel(c, v, 500)
        perte_jour = v * np.maximum(0.0, 1.0 - c / t["sth_cout"])
        t["pertes_realisees_7j"] = perte_jour.rolling(7, min_periods=7).sum()
        t["pertes_seuil"] = t["pertes_realisees_7j"].rolling(365, min_periods=90).quantile(0.95).shift(1)
        # part du volume des 1000 derniers jours échangée à un prix inférieur : approximation de l'offre en profit
        cv, vv = c.to_numpy(), v.to_numpy()
        profit = np.full(n, np.nan)
        for i in range(60, n):
            a = max(0, i - 999)
            profit[i] = vv[a:i + 1][cv[a:i + 1] < cv[i]].sum() / vv[a:i + 1].sum()
        t["part_offre_profit"] = profit
        t["funding_annualise"] = (0.1095 + 0.5 * r30 + ar(0.9, 0.04)).clip(-0.15, 0.60)
        oi = c ** 0.7 * np.exp(ar(0.98, 0.15)) * (1.0 + 0.3 * np.tanh(3 * r30.fillna(0)))
        t["open_interest"] = oi / oi.iloc[0] * 12e9
        t["open_interest_max"] = t["open_interest"].rolling(365, min_periods=90).max()
        t["basis_annualise"] = (0.07 + 0.10 * np.tanh(2.5 * r90) + ar(0.9, 0.01)).clip(0.0, 0.20)
        fg = 50 + 30 * np.tanh(3 * r30) + 20 * np.tanh(6 * r7) - 12 * np.maximum(0.0, (vol_rang - 0.6) / 0.4) + ar(0.8, 3)
        t["fear_greed"] = fg.clip(2, 98)
        self.table = t
        self.btc = c

    def releve(self, jour) -> Releve:
        t = self.table
        champs = {k: _valeur(t[k], jour, entier=(k == "fear_greed")) for k in CHAMPS}
        return Releve(jour=jour, btc=float(self.btc[jour]), sources={k: "simulé" for k in CHAMPS}, **champs)
