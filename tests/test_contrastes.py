"""Contrastes de l'interface : texte ≥ 4,5:1, traits et contours ≥ 3:1, en clair et en sombre."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "outils"))
import contrastes as c  # noqa: E402


def test_la_formule_est_celle_du_wcag():
    assert c.contraste("#000000", "#FFFFFF") == pytest.approx(21.0)
    assert c.contraste("#777777", "#FFFFFF") == pytest.approx(4.48, abs=0.01)
    assert c.contraste("#FFFFFF", "#FFFFFF") == pytest.approx(1.0)


def test_toutes_les_paires_utilisees_sont_conformes():
    echecs = [(mode, fg, bg, round(r, 2), mini) for mode, fg, bg, r, mini, _, ok in c.verifier() if not ok]
    assert not echecs, echecs


def test_les_trois_palettes_existent_et_les_deux_blocs_sombres_sont_identiques():
    j = c.jetons()
    assert len(j["clair"]) >= 20
    assert j["sombre (système)"] == j["sombre (choisi)"]
    assert j["sombre (système)"]["fond"] != j["clair"]["fond"]


def test_chaque_theme_definit_les_memes_jetons():
    j = c.jetons()
    assert set(j["clair"]) == set(j["sombre (système)"])
