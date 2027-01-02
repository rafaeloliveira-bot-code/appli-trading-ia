"""Historique : les propositions regroupées par mois sous un résumé, le filtre dit combien il en montre, et, tant qu'aucune proposition n'a été faite,
une ligne par jour calculé (un toucher ouvre ce jour dans l'Accueil).
"""
import json
import re
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "outils"))

from test_accueil import SIMULATION, Ouverture, navigateur_requis  # noqa: E402

DOC = json.loads(SIMULATION.read_text(encoding="utf-8"))
JOUR = DOC["meta"]["jour_courant"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
NB_JOURS_SANS_PROPOSITION = 8


def _sans_proposition():
    """La même simulation réduite à ses 8 derniers jours, sans aucune proposition : la forme que prend l'instantané tant que la tendance n'a rien déclenché."""
    doc = json.loads(json.dumps(DOC))
    doc["trades"] = {}
    doc["jours"] = doc["jours"][-NB_JOURS_SANS_PROPOSITION:]
    for j in doc["jours"]:
        j["propositions"], j["expirees"], j["blocages"], j["aucun_trade"] = [], [], [], True
    doc["messages"] = []
    return doc


@pytest.fixture(scope="module")
def pages(tmp_path_factory):
    import construire_page
    dossier = tmp_path_factory.mktemp("historique")
    chemins = {}
    for nom, doc in (("simulation", DOC), ("aucune", _sans_proposition())):
        source = dossier / f"{nom}.json"
        source.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        chemins[nom] = dossier / f"{nom}.html"
        construire_page.construire(source, chemins[nom])
    return chemins


@pytest.fixture(scope="module")
def chromium():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def _mois_de(titre: str):
    m = re.match(r"^(\S+) (\d{4}) · (\d+) propositions?$", titre.replace("\u00a0", " "))
    assert m, titre
    return int(m.group(2)), MOIS.index(m.group(1).lower()), int(m.group(3))


def _tout_afficher(page):
    while page.locator("[data-cle=plus]").count():
        page.click("[data-cle=plus]")


@navigateur_requis
def test_l_historique_groupe_les_propositions_par_mois_sous_un_resume(chromium, pages):
    trades = list(DOC["trades"].values())
    termines = sum(t["statut"] == "termine" for t in trades)
    expirees = sum(t["statut"] == "expiree" for t in trades)
    en_cours = len(trades) - termines - expirees
    with Ouverture(chromium, pages["simulation"], JOUR) as o:
        p = o.page
        p.click('#onglets [data-onglet="history"]')
        resume = p.inner_text("[data-cle=resume-hist]").replace("\u00a0", " ")
        assert f"{len(trades)} propositions" in resume and f"{termines} terminées" in resume and f"{expirees} expirées" in resume and f"{en_cours} en cours" in resume, resume
        assert p.locator(".ligne-prop").count() == 30 and "Voir plus (129 restantes)" in p.inner_text("[data-cle=plus]"), "30 lignes à la fois"
        _tout_afficher(p)
        assert p.locator(".ligne-prop").count() == len(trades)
        titres = p.locator("h3.mois").all_inner_texts()
        mois = [_mois_de(t) for t in titres]
        assert [m[:2] for m in mois] == sorted({m[:2] for m in mois}, reverse=True), "les mois du plus récent au plus ancien, chacun une seule fois"
        assert sum(m[2] for m in mois) == len(trades), "chaque proposition est dans un mois, et le titre du mois donne leur nombre"
        assert titres[0] == "Novembre 2026 · 4 propositions"
        groupes = p.locator(".historique-mois .liste-prop")
        assert groupes.count() == len(mois) and all(groupes.nth(i).locator(".ligne-prop").count() == mois[i][2] for i in range(len(mois)))
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_un_filtre_change_les_titres_de_mois_et_dit_combien_de_propositions_il_montre(chromium, pages):
    expirees = sum(t["statut"] == "expiree" for t in DOC["trades"].values())
    with Ouverture(chromium, pages["simulation"], JOUR) as o:
        p = o.page
        p.click('#onglets [data-onglet="history"]')
        assert "avec ce filtre" not in p.inner_text("#principal"), "pas de note quand rien n'est filtré"
        p.click("[data-cle=fh-expirees]")
        assert p.get_attribute("[data-cle=fh-expirees]", "aria-pressed") == "true"
        assert f"{expirees} propositions affichées avec ce filtre." in p.inner_text("#principal").replace("\u00a0", " ")
        _tout_afficher(p)
        assert p.locator(".ligne-prop").count() == expirees
        assert sum(_mois_de(t)[2] for t in p.locator("h3.mois").all_inner_texts()) == expirees, "les titres comptent les propositions du filtre, pas toutes celles du mois"
        assert all("expir" in ligne.lower() for ligne in p.locator(".ligne-prop").all_inner_texts()[:5])
        p.click("[data-cle=fh-tous]")
        assert "avec ce filtre" not in p.inner_text("#principal")
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_une_seule_proposition_s_ecrit_au_singulier(chromium, pages):
    with Ouverture(chromium, pages["simulation"], JOUR) as o:
        p = o.page
        p.click('#onglets [data-onglet="history"]')
        p.evaluate("(() => { App.listeTrades = App.listeTrades.slice(0, 1); App.rendre(); })()")
        assert p.inner_text("[data-cle=resume-hist] .valeur") == "1 proposition"
        assert re.match(r"^\S+ \d{4} · 1 proposition$", p.inner_text("h3.mois").replace("\u00a0", " "))
        assert p.locator(".ligne-prop").count() == 1 and not p.locator("[data-cle=plus]").count()
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_sans_proposition_l_historique_montre_les_jours_calcules(chromium, pages):
    jours = _sans_proposition()["jours"]
    premier, dernier = jours[0]["jour_txt"], jours[-1]["jour_txt"]
    with Ouverture(chromium, pages["aucune"], JOUR) as o:
        p = o.page
        p.click('#onglets [data-onglet="history"]')
        carte = p.inner_text("[data-cle=aucune-proposition]").replace("\u00a0", " ")
        assert f"Aucune proposition pour l'instant. {NB_JOURS_SANS_PROPOSITION} jours calculés, du {premier} au {dernier}, sans aucun trade." in carte
        assert "résultat normal" in carte
        for cle in ("hv-liste", "hv-bilan", "hp-all", "hp-30", "fh-tous", "resume-hist"):
            assert p.locator(f"[data-cle={cle}]").count() == 0, f"{cle} : rien à filtrer ni à comparer"
        lignes = p.locator(".ligne-prop")
        assert lignes.count() == NB_JOURS_SANS_PROPOSITION
        assert [lignes.nth(i).get_attribute("data-cle") for i in range(lignes.count())] == ["jour-" + j["jour"] for j in reversed(jours)], "le plus récent d'abord"
        assert all("Aucun trade" in t for t in lignes.all_inner_texts())
        assert p.locator("h3.mois").all_inner_texts() == ["Jours calculés"]
        assert "Registre" in p.inner_text("#principal"), "le registre reste affiché en bas"
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_toucher_un_jour_calcule_ouvre_ce_jour_dans_l_accueil(chromium, pages):
    jours = _sans_proposition()["jours"]
    with Ouverture(chromium, pages["aucune"], JOUR) as o:
        p = o.page
        p.click('#onglets [data-onglet="history"]')
        p.click(f"[data-cle=jour-{jours[-1]['jour']}]")
        assert o.onglet_courant() == "home" and p.inner_text(".hero h2") == "Aucun trade aujourd'hui"
        p.click('#onglets [data-onglet="history"]')
        p.click(f"[data-cle=jour-{jours[-4]['jour']}]")
        assert o.onglet_courant() == "home" and p.evaluate("ETAT.jour") == jours[-4]["jour"]
        assert p.inner_text(".hero h2") == "Aucun trade ce jour-là" and "Un calcul passé" in p.inner_text(".hero")
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_un_seul_jour_calcule_s_ecrit_au_singulier(chromium, pages):
    with Ouverture(chromium, pages["aucune"], JOUR) as o:
        p = o.page
        p.click('#onglets [data-onglet="history"]')
        p.evaluate("(() => { App.D.jours = App.D.jours.slice(-1); App.rendre(); })()")
        assert re.search(r"1 jour calculé, le \d+ \S+, sans aucun trade\.", p.inner_text("[data-cle=aucune-proposition]").replace("\u00a0", " "))
        assert p.locator(".ligne-prop").count() == 1
        assert not o.erreurs, o.erreurs


@navigateur_requis
@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("largeur,hauteur", [(320, 640), (390, 844), (820, 1180), (1440, 900)])
def test_l_historique_ne_deborde_jamais_et_se_touche_du_doigt(chromium, pages, largeur, hauteur, theme):
    for nom in ("simulation", "aucune"):
        with Ouverture(chromium, pages[nom], JOUR, largeur, hauteur, theme) as o:
            p = o.page
            p.click('#onglets [data-onglet="history"]')
            assert o.debord() <= 0, f"{nom} {largeur}px {theme}"
            hors_ecran = p.evaluate("""() => [...document.querySelectorAll('#principal *')].filter((e) => {
                const r = e.getBoundingClientRect(); return r.width > 0 && (r.right > window.innerWidth + 0.5 || r.left < -0.5); }).length""")
            assert hors_ecran == 0, f"{nom} : {hors_ecran} éléments sortent de l'écran"
            petits = p.evaluate("""() => [...document.querySelectorAll('#principal button')].map((b) => { const r = b.getBoundingClientRect();
                return [(b.textContent || '').trim().slice(0, 24), Math.round(r.width), Math.round(r.height)]; }).filter(([, l, h]) => l < 44 || h < 44)""")
            assert not petits, (nom, petits)
            assert not o.erreurs, o.erreurs
