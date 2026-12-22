"""Apprendre : le simulateur de risque est le même en Python et dans l'interface (JavaScript), le rejeu de semaine est cohérent."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from appli import apprendre as ap

RACINE = Path(__file__).resolve().parent.parent
PARAMETRES = [(0.25, True, 1), (0.25, False, 2026), (1.0, True, 7), (2.0, False, 42)]
SANS_NODE = pytest.mark.skipif(shutil.which("node") is None, reason="node absent")

JS_COMMUN = """
const fs = require("fs"), vm = require("vm");
const stub = () => ({ setAttribute() {}, append() {}, addEventListener() {}, classList: { add() {}, remove() {} } });
const ctx = vm.createContext({ console, Math, JSON, Intl, Date, Number, String, Object, Array, Set, Map, RegExp,
  window: { matchMedia: () => ({ matches: false, addEventListener() {} }) },
  document: { getElementById: () => null, querySelector: () => null, createElement: stub, createElementNS: stub, addEventListener() {} },
  localStorage: { getItem: () => null, setItem() {} }, navigator: {}, location: { protocol: "file:" } });
const racine = process.argv[2];
for (const f of ["commun", "apprendre"]) vm.runInContext(fs.readFileSync(racine + "/web/js/" + f + ".js", "utf8") + "\\n;", ctx, { filename: f });
"""


def _node(tmp_path, expression: str):
    """Évalue `expression` (qui renvoie un texte JSON) dans le contexte où commun.js et apprendre.js sont chargés tels que livrés."""
    script = tmp_path / "essai.js"
    script.write_text(JS_COMMUN + f"console.log(vm.runInContext({json.dumps(expression)}, ctx));\n", encoding="utf-8")
    r = subprocess.run(["node", str(script), str(RACINE)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-600:]
    return json.loads(r.stdout)


def test_le_generateur_est_deterministe():
    a, b = ap.Mulberry32(123), ap.Mulberry32(123)
    suite = [a.uniforme() for _ in range(5)]
    assert suite == [b.uniforme() for _ in range(5)]
    assert all(0 <= v < 1 for v in suite)


@SANS_NODE
def test_le_generateur_javascript_donne_les_memes_nombres(tmp_path):
    js = _node(tmp_path, "JSON.stringify([1, 42, 2026].map((g) => { const r = mulberry32(g); return [r(), r(), r(), r()]; }))")
    for graine, valeurs in zip((1, 42, 2026), js):
        r = ap.Mulberry32(graine)
        py = [r.uniforme() for _ in range(4)]
        assert py == pytest.approx(valeurs, abs=0, rel=1e-15)


@SANS_NODE
def test_le_simulateur_javascript_donne_les_memes_chiffres_et_les_memes_courbes(tmp_path):
    appels = ", ".join(f"[{r}, {str(m).lower()}, {g}]" for r, m, g in PARAMETRES)
    js = _node(tmp_path, f"JSON.stringify([{appels}].map(([r, m, g]) => simuler(r, m, g)))")
    for (risque, marche, graine), s in zip(PARAMETRES, js):
        py = ap.simuler(risque, marche, graine)
        assert s["fin"] == f"{py['fin_typique']} €"
        assert s["repli"] == f"−{py['repli_typique']} %"
        assert s["enPerte"] == f"{py['en_perte']} / 100"
        # même dessin : les 30 chemins et la médiane, au dixième de point près (l'interface arrondit à 0,1)
        def points(d):
            return [tuple(map(float, m)) for m in re.findall(r"[ML]([\d.]+) ([\d.]+)", d)]
        attendus = []
        for ch in py["chemins"] + [py["mediane"]]:
            attendus += [(4 + i * 318 / 25, 152 - (v - py["bas"]) / (py["haut"] - py["bas"]) * 144) for i, v in enumerate(ch)]
        recus = points(s["cheminsD"]) + points(s["medianeD"])
        assert len(recus) == len(attendus) == 31 * 26
        assert max(max(abs(x - px), abs(y - py_)) for (x, y), (px, py_) in zip(recus, attendus)) <= 0.051


def test_les_resultats_sont_bornes_et_plausibles():
    for risque, marche, graine in PARAMETRES:
        r = ap.simuler(risque, marche, graine)
        assert len(r["chemins"]) == 30 and all(len(c) == 26 and c[0] == 100 for c in r["chemins"])
        assert len(r["mediane"]) == 26
        assert all(v >= 0 for c in r["chemins"] for v in c)
        assert r["bas"] <= 95 and r["haut"] >= 105
        assert 0 <= r["en_perte"] <= 100 and 0 <= r["repli_typique"] <= 100


def test_plus_on_risque_plus_le_repli_typique_est_grand():
    replis = [ap.simuler(r, True, 11)["repli_typique"] for r in (0.25, 0.5, 1.0, 2.0)]
    assert replis == sorted(replis) and replis[-1] > replis[0]


def test_un_signal_qui_ne_marche_pas_perd_plus_souvent():
    marche = ap.simuler(0.5, True, 5)["en_perte"]
    ne_marche_pas = ap.simuler(0.5, False, 5)["en_perte"]
    assert ne_marche_pas > marche


def test_un_resultat_trompe_environ_une_fois_sur_trois():
    r = ap.resultat_trompeur()
    valeurs = [v for v in r.values() if isinstance(v, float) and 0 < v < 1]
    assert valeurs, r
    assert all(0.28 <= v <= 0.42 for v in valeurs), r


def test_le_rejeu_de_semaine_est_coherent():
    d = ap.donnees()
    jours = d["replay"]
    assert len(jours) == 7
    entree = jours[2]["prix"]
    stops = [j["stop"] for j in jours]
    assert stops[0] is None and stops[1] is None
    suite = [s for s in stops if s is not None]
    assert suite == sorted(suite) and all(s < entree for s in suite)  # le stop ne descend jamais et reste sous l'entrée
    assert all(isinstance(j["texte"], str) and j["texte"] for j in jours)
    assert d["simulateur"]["risque_min"] < d["simulateur"]["risque_max"]


def test_l_instantane_embarque_les_memes_donnees(instantane):
    assert instantane["apprendre"]["replay"] == ap.donnees()["replay"]
