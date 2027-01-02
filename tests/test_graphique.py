"""Graphiques : le texte reste lisible (environ 11,5 px à l'écran), entier et sans chevauchement, quelle que soit la largeur de l'écran.

Les dessins sont des SVG de 640 unités réduits à la largeur de leur colonne (≈ 320 px sur un téléphone, ≈ 280 px dans la liste d'une tablette) : sans correction,
un texte de 11 unités tombait à 5 ou 6 px sur tablette et 8,6 px sur téléphone pour la courbe du bilan. js/graphique.js ramène la taille voulue en unités du dessin.
"""
import json
import re
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
WEB = RACINE / "web"
sys.path.insert(0, str(RACINE / "outils"))

from test_accueil import JOUR_DEUX_PROPOSITIONS, SIMULATION, Ouverture, navigateur_requis  # noqa: E402

LARGEURS = [(320, 640), (360, 740), (390, 844), (820, 1180), (1024, 800), (1440, 900)]
TEXTE_MINIMUM_PX = 11.0


def test_la_taille_des_textes_vient_du_script_pas_d_une_taille_fixe_du_css():
    css = (WEB / "app.css").read_text(encoding="utf-8")
    assert re.search(r"\.etiq \{[^}]*var\(--taille-etiq", css), "l'étiquette lit la taille posée par js/graphique.js"
    assert not re.search(r"@media[^{]*\{[^{}]*\.etiq\s*\{\s*font-size", css), "plus de taille fixe par largeur d'écran"
    js = (WEB / "js" / "graphique.js").read_text(encoding="utf-8")
    assert js.count('style.setProperty("--taille-etiq"') == 2, "le graphique du trade et la courbe du bilan"


@pytest.fixture(scope="module")
def chromium():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture(scope="module")
def page_simulation(tmp_path_factory):
    import construire_page
    chemin = tmp_path_factory.mktemp("graphique") / "simulation.html"
    construire_page.construire(SIMULATION, chemin)
    return chemin


DOC = json.loads(SIMULATION.read_text(encoding="utf-8"))
JOUR = DOC["meta"]["jour_courant"]

# Exécuté dans la page : pour chaque dessin, la plus petite taille rendue, les textes qui se chevauchent (plus de 15 % du plus petit) et ceux qui sortent du dessin.
MESURE = """(svg) => {
  const box = svg.getBoundingClientRect(), vb = svg.viewBox.baseVal, e = box.width / vb.width;
  const textes = [...svg.querySelectorAll('text')].map((t) => { const r = t.getBoundingClientRect();
    return { t: t.textContent.trim(), px: parseFloat(getComputedStyle(t).fontSize) * e, x: r.left, y: r.top, w: r.width, h: r.height }; });
  const chevauche = [];
  for (let i = 0; i < textes.length; i++) for (let j = i + 1; j < textes.length; j++) {
    const a = textes[i], b = textes[j];
    const ix = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x), iy = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
    if (ix > 0 && iy > 0 && (ix * iy) / Math.min(a.w * a.h, b.w * b.h) > 0.15) chevauche.push(a.t + ' / ' + b.t);
  }
  const dehors = textes.filter((t) => t.x < box.left - 0.5 || t.x + t.w > box.right + 0.5 || t.y < box.top - 0.5 || t.y + t.h > box.bottom + 0.5).map((t) => t.t);
  return { px: Math.min(...textes.map((t) => t.px), 99), n: textes.length, chevauche, dehors }; }"""

BALAYAGE = """([ids, origines, seuil, mesure]) => {
  const f = eval(mesure), problemes = [];
  const verifier = (nom, svg) => {
    if (!svg) { problemes.push(nom + ' : pas de dessin'); return; }
    const r = f(svg);
    if (r.n === 0) problemes.push(nom + ' : aucun texte');
    if (r.px < seuil) problemes.push(nom + ' : texte à ' + r.px.toFixed(1) + ' px');
    for (const c of r.chevauche) problemes.push(nom + ' : se chevauchent : ' + c);
    for (const d of r.dehors) problemes.push(nom + ' : sort du dessin : ' + d);
  };
  for (const origine of origines) {
    App.aller(origine === 'history' ? 'history' : 'home');
    for (const id of ids) { App.ouvrirDetail(id, origine); verifier(id + ' (' + origine + ')', document.querySelector('#detail svg.graphique-trade')); }
  }
  return problemes; }"""


def _echantillon(par_statut=10):
    """Des trades de chaque statut (terminés gagnés ou perdus, expirés, en cours) : les dessins n'ont pas tous les mêmes étiquettes."""
    groupes = {}
    for tid, t in DOC["trades"].items():
        groupes.setdefault(t["statut"], []).append(tid)
    assert {"termine", "expiree"} <= set(groupes), groupes.keys()
    return [tid for ids in groupes.values() for tid in ids[::max(1, len(ids) // par_statut)][:par_statut]]


@navigateur_requis
@pytest.mark.parametrize("largeur,hauteur", LARGEURS)
def test_les_textes_du_graphique_d_un_trade_sont_lisibles_entiers_et_separes(chromium, page_simulation, largeur, hauteur):
    """Le détail d'un trade, avant l'entrée (depuis l'Accueil) et en histoire complète (depuis l'Historique)."""
    with Ouverture(chromium, page_simulation, JOUR, largeur, hauteur) as o:
        problemes = o.page.evaluate(BALAYAGE, [_echantillon(), ["history", "home"], TEXTE_MINIMUM_PX, MESURE])
        assert not problemes, f"{len(problemes)} problèmes à {largeur} px, dont : {problemes[:6]}"
        assert not o.erreurs, o.erreurs


@navigateur_requis
@pytest.mark.parametrize("largeur,hauteur", LARGEURS)
def test_le_graphique_compact_de_l_accueil_et_la_courbe_du_bilan_aussi(chromium, page_simulation, largeur, hauteur):
    with Ouverture(chromium, page_simulation, JOUR, largeur, hauteur) as o:
        p = o.page
        p.select_option("#choix-jour", JOUR_DEUX_PROPOSITIONS)
        problemes = p.evaluate("""([mesure, seuil]) => { const f = eval(mesure), pb = [];
            const cartes = [...document.querySelectorAll('#principal svg.graphique-trade')];
            if (cartes.length !== 2) pb.push('cartes : ' + cartes.length);
            for (const svg of cartes) { const r = f(svg); if (r.px < seuil) pb.push('carte : ' + r.px.toFixed(1) + ' px'); pb.push(...r.chevauche, ...r.dehors); }
            return pb; }""", [MESURE, TEXTE_MINIMUM_PX])
        assert not problemes, f"carte de l'Accueil à {largeur} px : {problemes}"
        p.click('#onglets [data-onglet="history"]')
        p.click("[data-cle=hv-bilan]")
        problemes = p.evaluate("""([mesure, seuil]) => { const f = eval(mesure), pb = [];
            const courbes = [...document.querySelectorAll('#principal svg.graphique')];
            if (courbes.length !== 1) pb.push('courbes : ' + courbes.length);
            for (const svg of courbes) { const r = f(svg); if (r.px < seuil) pb.push('courbe : ' + r.px.toFixed(1) + ' px'); pb.push(...r.chevauche, ...r.dehors); }
            return pb; }""", [MESURE, TEXTE_MINIMUM_PX])
        assert not problemes, f"courbe du bilan à {largeur} px : {problemes}"
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_la_regle_de_taille_du_texte(chromium, page_simulation):
    """Taille voulue à l'écran (11,5 px) ramenée en unités du dessin de 640 : bornée entre 11 et 34 unités."""
    with Ouverture(chromium, page_simulation, JOUR) as o:
        assert o.page.evaluate("[tailleDuTexte(322), tailleDuTexte(640), tailleDuTexte(252), tailleDuTexte(100), tailleDuTexte(2000)]") == [23, 12, 29, 34, 11]
