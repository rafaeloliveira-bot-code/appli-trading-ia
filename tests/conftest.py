"""Fixtures communes. La simulation complète (3 ans, 20 actifs) dure quelques secondes : on la fait une seule fois."""
import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from appli.donnees.marche import Marche  # noqa: E402
from appli.journal import Journal  # noqa: E402


@pytest.fixture(autouse=True)
def _pas_de_reseau_pour_les_archives(monkeypatch):
    """Les archives publiques de Binance (365 fichiers par passage) ne sont jamais lues sur le réseau dans un test : un test qui en a besoin passe
    son propre `octets`."""
    from appli.donnees.reel import ErreurSource

    def refuse(url, **_):
        raise ErreurSource(f"{url} : pas de réseau dans les tests")
    monkeypatch.setattr("appli.mise_a_jour.lire_octets", refuse)


@pytest.fixture(scope="session")
def simulation():
    from appli import simulation as sim
    return sim.lancer(":memory:")


@pytest.fixture(scope="session")
def instantane(simulation):
    from appli.instantane import construire
    return construire(simulation)


def marche_synthetique(prix_par_heure: list, symbole: str = "AAA", debut: str = "2026-01-01") -> Marche:
    """Marché d'un seul actif à partir de bougies horaires (o, h, l, c) : jours entiers de 24 bougies."""
    n = len(prix_par_heure)
    assert n % 24 == 0, "des jours entiers"
    idx = pd.date_range(debut, periods=n, freq="h", tz="UTC")
    a = np.array(prix_par_heure, dtype=float)
    return Marche([symbole], idx, a[:, [0]], a[:, [1]], a[:, [2]], a[:, [3]], np.full((n, 1), 1e6), source="synthetique")


def plat(prix: float, heures: int) -> list:
    return [(prix, prix, prix, prix)] * heures


class FauxIndicateurs:
    """Remplace `Indicateurs` quand on ne teste que la vie d'un trade : ATR constant."""
    def __init__(self, atr: float):
        self.atr = atr

    def val(self, nom, jour, actif, decalage=0):
        assert nom == "atr"
        return self.atr


def proposition(id_="20260105-AAA-T", entree=100.0, stop=90.0, immediat=False, cree="2026-01-05T08:00:00Z", expire="2026-01-05T14:00:00Z",
                risque=0.0025, decl="T", k=3.0, frais=0.002, jour_donnees="2026-01-04", mode="simulation", version="v1.0", actif="AAA") -> dict:
    dist = abs(entree - stop) / entree
    return {"id": id_, "actif": actif, "nom": actif, "sens": "achat", "declencheur": decl, "mode": mode, "version_regle": version, "niveau": "B",
            "cree_le": cree, "jour_donnees": jour_donnees, "expire_le": expire, "entree": entree, "entree_immediate": immediat,
            "prix_au_calcul": entree, "stop_initial": stop, "atr": 3.0, "k_atr": k, "distance_stop": dist, "frais": frais, "frais_r": frais / dist,
            "risque": risque, "reducteurs": [], "compte": {"pour": 4, "neutre": 3, "contre": 2, "indisponible": 0}, "lectures": [],
            "instrument": None, "bougies": [[100.0, 100.0, 100.0, 100.0]] * 23, "bougie_jour": None}


@pytest.fixture
def journal():
    j = Journal(":memory:")
    yield j
    j.fermer()
