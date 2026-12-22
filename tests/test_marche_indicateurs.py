"""Pas de regard vers le futur : une valeur calculée à un jour ne dépend pas de ce qui se passe après."""
import copy

import numpy as np
import pandas as pd
import pytest

from appli.donnees.marche import Marche
from appli.donnees.marche_fictif import ANCRES_BTC, generer
from appli.moteur.contexte import Indicateurs


@pytest.fixture(scope="module")
def marche():
    return generer(7)


def test_marche_deterministe(marche):
    autre = generer(7)
    assert np.array_equal(marche.c, autre.c) and marche.idx.equals(autre.idx)
    assert not np.array_equal(marche.c, generer(8).c)


def test_ancres_btc_du_document_reproduites(marche):
    for t, valeur in ANCRES_BTC:
        # le prix d'ancrage est le prix à cet instant : l'ouverture de la bougie qui commence, ou la dernière clôture à la fin des données
        reel = marche.c[-1, marche.col("BTC")] if t == marche.fin else marche.o[marche.idx.get_loc(t), marche.col("BTC")]
        assert reel == pytest.approx(valeur, rel=1e-6), t


def test_bougies_coherentes(marche):
    assert (marche.h >= np.maximum(marche.o, marche.c) - 1e-9).all()
    assert (marche.l <= np.minimum(marche.o, marche.c) + 1e-9).all()
    assert (marche.l > 0).all()


def test_position_ne_compte_que_les_bougies_terminees(marche):
    t = pd.Timestamp("2026-12-10 08:00", tz="UTC")
    n = marche.position(t)
    assert marche.idx[n - 1] + pd.Timedelta(hours=1) <= t < marche.idx[n] + pd.Timedelta(hours=1) or marche.idx[n] >= t
    assert marche.idx[n] >= t  # la bougie qui s'ouvre à t n'est pas encore connue


def test_dernier_jour_clos_et_partiel(marche):
    t = pd.Timestamp("2026-12-10 08:00", tz="UTC")
    assert marche.dernier_jour_clos(t) == pd.Timestamp("2026-12-09", tz="UTC")
    o, h, l, c = marche.jour_partiel(t)
    i = marche.idx.get_loc(pd.Timestamp("2026-12-10", tz="UTC"))
    assert o[0] == marche.o[i, 0] and c[0] == marche.c[i + 7, 0]  # 8 bougies : de 00:00 à 07:00
    assert marche.jour_partiel(pd.Timestamp("2026-12-10 00:00", tz="UTC")) is None


def test_trou_de_bougies_refuse():
    idx = pd.DatetimeIndex(["2026-01-01 00:00", "2026-01-01 02:00"], tz="UTC")
    a = np.ones((2, 1))
    with pytest.raises(ValueError):
        Marche(["X"], idx, a, a, a, a, a)


def test_indicateurs_sans_regard_vers_le_futur(marche):
    """On remplace tout ce qui suit le 1er juin 2026 par du bruit : les indicateurs d'avant ne bougent pas."""
    coupe = pd.Timestamp("2026-06-01", tz="UTC")
    k = marche.idx.get_loc(coupe)
    rng = np.random.default_rng(0)
    o, h, l, c, v = (copy.deepcopy(x) for x in (marche.o, marche.h, marche.l, marche.c, marche.v))
    facteur = rng.uniform(0.3, 3.0, size=c[k:].shape)
    for a in (o, h, l, c):
        a[k:] = a[k:] * facteur
    perturbe = Marche(marche.symboles, marche.idx, o, h, l, c, v, "perturbe")
    ref, per = Indicateurs(marche), Indicateurs(perturbe)
    dernier = coupe - pd.Timedelta(days=1)
    jours = [j for j in ref.jours if pd.Timestamp("2024-06-01", tz="UTC") <= j <= dernier]
    assert len(jours) > 700
    for nom in ("atr", "haut", "bas", "z", "rend", "close", "score", "nb_h", "rang"):
        for actif in ("BTC", "ETH", "SOL", "LINK"):
            for j in jours[::7]:
                a, b = ref.val(nom, j, actif), per.val(nom, j, actif)
                assert (np.isnan(a) and np.isnan(b)) or a == pytest.approx(b, rel=1e-9), (nom, actif, j)
