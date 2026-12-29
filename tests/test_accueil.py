"""Écran d'accueil : il s'ouvre en premier, dit ce que dit le dernier calcul, renvoie vers les autres écrans et reste lisible partout.

Les trois premiers essais lisent les fichiers. Les suivants ouvrent la page dans Chromium (Playwright) et sont ignorés s'il manque.
"""
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
WEB = RACINE / "web"
sys.path.insert(0, str(RACINE / "outils"))

ONGLETS_ATTENDUS = ["home", "today", "signals", "history", "learn"]


def _lire(chemin: str) -> str:
    return (WEB / chemin).read_text(encoding="utf-8")


# ---------------------------------------------------------------- fichiers

def test_l_accueil_est_le_premier_onglet_et_l_ecran_d_ouverture():
    ids = re.findall(r'\["(\w+)", "[^"]+"\]', re.search(r"const ONGLETS = (\[.*?\]);", _lire("js/app.js"), re.S).group(1))
    assert ids == ONGLETS_ATTENDUS
    assert re.search(r'const ETAT = \{\s*onglet: "home"', _lire("js/etat.js"))


def test_chaque_onglet_a_son_icone_et_son_ecran():
    commun = _lire("js/commun.js")
    icones = set(re.findall(r"^  (\w+): \"", re.search(r"const ICONES = \{(.*?)\n\};", commun, re.S).group(1), re.M))
    ecrans = set()
    for f in (WEB / "js").glob("*.js"):
        ecrans |= set(re.findall(r"App\.ecrans\.(\w+) = ", f.read_text(encoding="utf-8")))
    assert set(ONGLETS_ATTENDUS) <= icones and set(ONGLETS_ATTENDUS) <= ecrans
    assert "suite" in icones, "chevron des raccourcis"


def test_le_script_de_l_accueil_est_charge_dans_l_ordre_et_garde_hors_reseau():
    scripts = re.findall(r'<script defer src="(js/[^"]+)"></script>', _lire("index.html"))
    assert scripts.index("js/aujourdhui.js") < scripts.index("js/accueil.js") < scripts.index("js/app.js")
    gardes = re.search(r"const FICHIERS = \[(.*?)\];", _lire("sw.js"), re.S).group(1)
    assert set(scripts) <= set(re.findall(r'"([^"]+)"', gardes)), "tout script de la page doit s'ouvrir sans réseau"


def test_aucun_script_n_ecrit_dans_la_page_avec_innerhtml():
    for f in (WEB / "js").glob("*.js"):
        code = re.sub(r"/\*.*?\*/", "", f.read_text(encoding="utf-8"), flags=re.S)  # les commentaires peuvent citer innerHTML pour l'interdire
        code = re.sub(r"(^|\s)//[^\n]*", "", code)
        assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write", code), f.name


def test_les_textes_de_l_accueil_ne_promettent_rien():
    texte = _lire("js/accueil.js").lower()
    for mot in ("garanti", "sans risque", "rentable", "assuré", "à coup sûr", "devenez", "enrichi", "profitez"):
        assert mot not in texte, mot
    assert "promesse" in texte and "conseil personnel" in texte and "aucun ordre" in texte


# ---------------------------------------------------------------- navigateur

def _navigateur_disponible() -> bool:
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            p.chromium.launch().close()
        return True
    except Exception:  # noqa: BLE001
        return False


navigateur_requis = pytest.mark.skipif(not _navigateur_disponible(), reason="Playwright ou Chromium indisponible")

SIMULATION = RACINE / "web" / "donnees" / "instantane.json"
JOUR_DEUX_PROPOSITIONS = "2026-11-16"  # ADA (terminée) et SOL (expirée) ; le jour du dernier calcul de la simulation n'a aucune proposition


@pytest.fixture(scope="module")
def pages(tmp_path_factory):
    """Trois pages autonomes : la simulation, la même arrêtée un jour à deux propositions, et un journal vide."""
    import construire_page
    dossier = tmp_path_factory.mktemp("accueil")
    base = json.loads(SIMULATION.read_text(encoding="utf-8"))
    variantes = {"simulation": base}
    deux = json.loads(json.dumps(base))
    deux["meta"]["jour_courant"] = JOUR_DEUX_PROPOSITIONS
    variantes["deux"] = deux
    vide = json.loads(json.dumps(base))
    vide["trades"] = {}
    variantes["vide"] = vide
    chemins = {}
    for nom, doc in variantes.items():
        source = dossier / f"{nom}.json"
        source.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        chemins[nom] = dossier / f"{nom}.html"
        construire_page.construire(source, chemins[nom])
    chemins["jour_simulation"] = base["meta"]["jour_courant"]
    return chemins


@pytest.fixture(scope="module")
def chromium():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


COMPTEUR_PERMISSION = """
(() => { window.__perm = 0; let perm = "default";
  Object.defineProperty(window.Notification, "permission", { get: () => perm, configurable: true });
  window.Notification.requestPermission = () => { window.__perm++; perm = "denied"; return Promise.resolve(perm); };
})();
"""


class Ouverture:
    """Une page ouverte à la date voulue (midi UTC), avec la liste des erreurs JavaScript."""

    def __init__(self, chromium, page_html, jour, largeur=390, hauteur=844, theme="light", retard=0):
        self.ctx = chromium.new_context(viewport={"width": largeur, "height": hauteur}, color_scheme=theme, locale="fr-FR", timezone_id="Europe/Paris")
        self.ctx.clock.set_fixed_time(f"{(date.fromisoformat(jour) + timedelta(days=retard)).isoformat()}T12:00:00Z")
        self.ctx.add_init_script(COMPTEUR_PERMISSION)
        self.page = self.ctx.new_page()
        self.erreurs = []
        self.page.on("pageerror", lambda e: self.erreurs.append(str(e)[:300]))
        self.page.on("console", lambda m: self.erreurs.append(m.text[:300]) if m.type == "error" and "fonts.g" not in m.text and "ERR_" not in m.text else None)
        self.page.goto(Path(page_html).as_uri())
        self.page.wait_for_selector("#app:not([hidden])", timeout=15000)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.ctx.close()

    def onglet_courant(self):
        return self.page.evaluate("document.querySelector('#onglets [aria-current=page]').dataset.onglet")

    def debord(self):
        return self.page.evaluate("document.documentElement.scrollWidth - window.innerWidth")


@navigateur_requis
def test_la_page_s_ouvre_sur_l_accueil_et_dit_ce_que_dit_le_dernier_calcul(chromium, pages):
    with Ouverture(chromium, pages["simulation"], pages["jour_simulation"]) as o:
        p = o.page
        assert o.onglet_courant() == "home" and p.locator("#onglets [data-onglet]").count() == 5
        assert "Bienvenue sur Wikitrade" in p.inner_text(".hero")
        assert p.inner_text(".hero h2") == "Aucun trade aujourd'hui" and p.inner_text(".hero .bouton") == "Voir pourquoi"
        assert "Calcul du 17 déc." in p.inner_text(".hero")
        assert p.locator("[data-cle=regime]").count() == 1 and not p.locator("[data-cle=retard]").count()
        assert p.locator(".ligne-menu").count() == 5 and p.locator(".pas > li").count() == 3
        corps = p.inner_text("#principal")
        assert "L'application ne passe aucun ordre." in corps and "pas de conseil personnel" in corps and "n'est pas une promesse" in corps
        assert "Prix fictifs" in corps, "la note sur la nature des données reste en bas, comme sur « Aujourd'hui »"
        assert "10 signaux sont lus" in corps and "20 cryptos" in corps
        assert not p.evaluate("window.__perm"), "ouvrir l'application ne demande aucune autorisation"
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_les_guillemets_et_les_deux_points_ne_restent_jamais_seuls_en_debut_de_ligne(chromium, pages):
    with Ouverture(chromium, pages["simulation"], pages["jour_simulation"]) as o:
        titres = o.page.locator(".pas h3").all_inner_texts()
        assert titres[1] == "Une proposition, ou «\u00a0Aucun trade\u00a0»"
        corps = o.page.inner_text(".pas")
        assert " :" not in corps and " »" not in corps and "« " not in corps, "espaces insécables avant « : » et dans les guillemets"


@navigateur_requis
def test_l_accueil_parle_toujours_du_dernier_calcul_meme_si_un_autre_jour_est_choisi(chromium, pages):
    with Ouverture(chromium, pages["simulation"], pages["jour_simulation"]) as o:
        p = o.page
        p.click('#onglets [data-onglet="today"]')
        p.select_option("#choix-jour", JOUR_DEUX_PROPOSITIONS)
        assert p.evaluate("ETAT.jour") == JOUR_DEUX_PROPOSITIONS
        p.click('#onglets [data-onglet="home"]')
        assert p.inner_text(".hero h2") == "Aucun trade aujourd'hui" and "Calcul du 17 déc." in p.inner_text(".hero")
        p.click("[data-cle=accueil-jour]")
        assert o.onglet_courant() == "today" and p.evaluate("ETAT.jour") == pages["jour_simulation"]
        assert p.input_value("#choix-jour") == pages["jour_simulation"]
        assert p.evaluate("document.activeElement.id") == "principal", "le focus suit la navigation (clavier, lecteurs d'écran)"
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_un_jour_avec_propositions_l_accueil_les_resume_puis_ouvre_la_bonne(chromium, pages):
    with Ouverture(chromium, pages["deux"], JOUR_DEUX_PROPOSITIONS) as o:
        p = o.page
        assert p.inner_text(".hero h2") == "2 propositions aujourd'hui" and p.inner_text(".hero .bouton") == "Voir le détail du jour"
        cartes = p.locator("#principal article.carte")
        assert cartes.count() == 2
        premiere = cartes.nth(0).inner_text()
        assert "ADA · Achat" in premiere and "Preuve B" in premiere and "Entrée à partir de" in premiere and "Stop de sécurité" in premiere
        assert "SOL · Achat" in cartes.nth(1).inner_text() and "Expirée" in cartes.nth(1).inner_text()
        cartes.nth(1).get_by_role("button", name="Voir pourquoi").click()
        p.wait_for_timeout(300)
        assert o.onglet_courant() == "today" and not p.locator("#detail").is_hidden()
        assert p.inner_text("#detail h2") == "SOL · Achat", "la proposition choisie, pas la première"
        p.keyboard.press("Escape")
        p.wait_for_timeout(100)
        assert p.locator("#detail").is_hidden()
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_sur_tablette_le_detail_choisi_depuis_l_accueil_s_ouvre_a_cote(chromium, pages):
    with Ouverture(chromium, pages["deux"], JOUR_DEUX_PROPOSITIONS, 820, 1180) as o:
        p = o.page
        assert p.evaluate("document.getElementById('corps').dataset.detail") == "non", "pas de colonne de détail sur l'Accueil"
        p.locator("#principal article.carte").nth(1).get_by_role("button", name="Voir pourquoi").click()
        p.wait_for_timeout(300)
        assert p.evaluate("document.getElementById('corps').dataset.detail") == "oui" and p.inner_text("#detail h2") == "SOL · Achat"
        assert o.debord() <= 0 and not o.erreurs, o.erreurs


@navigateur_requis
@pytest.mark.parametrize("variante", ["simulation", "deux"])
def test_en_retard_l_accueil_ne_presente_rien_comme_etant_du_jour(chromium, pages, variante):
    jour = pages["jour_simulation"] if variante == "simulation" else JOUR_DEUX_PROPOSITIONS
    with Ouverture(chromium, pages[variante], jour, retard=3) as o:
        p = o.page
        assert p.locator("[data-cle=retard]").count() == 1
        assert "au dernier calcul" in p.inner_text(".hero h2") and "aujourd'hui" not in p.inner_text(".hero")
        assert p.inner_text(".hero .bouton") == "Voir le dernier calcul"
        assert not p.locator("[data-cle=regime]").count() and not p.locator("#principal article.carte").count()
        assert o.debord() <= 0 and not o.erreurs, o.erreurs
        p.click("[data-cle=accueil-jour]")
        assert o.onglet_courant() == "today" and p.locator("[data-cle=retard]").count() == 1


@navigateur_requis
def test_les_raccourcis_menent_aux_bons_ecrans_sans_rien_activer(chromium, pages):
    with Ouverture(chromium, pages["simulation"], pages["jour_simulation"]) as o:
        p = o.page
        for cle, ecran in (("menu-signaux", "signals"), ("menu-historique", "history"), ("menu-apprendre", "learn")):
            p.click('#onglets [data-onglet="home"]')
            p.click(f"[data-cle={cle}]")
            assert o.onglet_courant() == ecran and p.evaluate("document.activeElement.id") == "principal", ecran
        p.click('#onglets [data-onglet="home"]')
        p.click("[data-cle=menu-alertes]")
        p.wait_for_selector("[role=dialog]")
        assert p.get_by_role("tab", name="Réglages").get_attribute("aria-selected") == "true"
        assert all(s.get_attribute("aria-checked") == "false" for s in p.locator("[role=switch]").all()[:6]), "les six alertes restent coupées"
        p.keyboard.press("Escape")
        assert p.evaluate("window.__perm") == 0, "ouvrir les réglages ne demande aucune autorisation"
        p.click("[data-cle=menu-ia]")
        p.wait_for_selector("[role=dialog] input")
        p.keyboard.press("Escape")
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_journal_vide_et_alertes_actives_se_lisent_sur_les_raccourcis(chromium, pages):
    with Ouverture(chromium, pages["simulation"], pages["jour_simulation"]) as o:
        assert "159 propositions et leur bilan" in o.page.inner_text("[data-cle=menu-historique]").replace("\u00a0", " ")
        o.page.evaluate("(() => { App.listeTrades = App.listeTrades.slice(0, 1); App.rendre(); })()")
        assert "1 proposition et son bilan" in o.page.inner_text("[data-cle=menu-historique]").replace("\u00a0", " "), "accord au singulier"
    with Ouverture(chromium, pages["vide"], pages["jour_simulation"]) as o:
        p = o.page
        assert "Aucune proposition pour l'instant" in p.inner_text("[data-cle=menu-historique]")
        assert "Être prévenu d'une proposition" in p.inner_text("[data-cle=menu-alertes]")
        p.evaluate("(() => { App.prefs.alertes.new = true; App.rendre(); })()")
        assert "Activées" in p.inner_text("[data-cle=menu-alertes]")
        assert not o.erreurs, o.erreurs


@navigateur_requis
@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("largeur,hauteur", [(320, 640), (360, 740), (390, 844), (820, 1180), (1440, 900)])
def test_l_accueil_ne_deborde_jamais(chromium, pages, largeur, hauteur, theme):
    for nom, jour in (("deux", JOUR_DEUX_PROPOSITIONS), ("simulation", pages["jour_simulation"])):
        with Ouverture(chromium, pages[nom], jour, largeur, hauteur, theme) as o:
            assert o.debord() <= 0, f"{nom} {largeur}px {theme}"
            horsEcran = o.page.evaluate("""() => [...document.querySelectorAll('#principal *')].filter((e) => {
                const r = e.getBoundingClientRect(); return r.width > 0 && (r.right > window.innerWidth + 0.5 || r.left < -0.5); }).length""")
            assert horsEcran == 0, f"{horsEcran} éléments sortent de l'écran ({nom}, {largeur}px, {theme})"
            assert not o.erreurs, o.erreurs


@navigateur_requis
@pytest.mark.parametrize("largeur", [320, 360, 375, 390, 414])
def test_les_etiquettes_des_cinq_onglets_tiennent_dans_leur_cellule(chromium, pages, largeur):
    with Ouverture(chromium, pages["simulation"], pages["jour_simulation"], largeur, 740) as o:
        mesures = o.page.evaluate("""() => [...document.querySelectorAll('#onglets .onglet')].map((b) => {
            const s = b.querySelector('span'), r = document.createRange(); r.selectNodeContents(s);
            return [s.textContent, r.getBoundingClientRect().width, b.getBoundingClientRect().width]; })""")
        assert [m[0] for m in mesures] == ["Accueil", "Aujourd'hui", "Signaux", "Historique", "Apprendre"]
        for nom, texte, cellule in mesures:
            assert texte <= cellule + 0.5, f"« {nom} » ({texte:.1f}px) déborde de sa cellule ({cellule:.1f}px) à {largeur}px"


@navigateur_requis
def test_les_boutons_de_l_accueil_ont_au_moins_44_px(chromium, pages):
    with Ouverture(chromium, pages["deux"], JOUR_DEUX_PROPOSITIONS) as o:
        petits = o.page.evaluate("""() => [...document.querySelectorAll('#principal button, #onglets button, #cloche')].map((b) => {
            const r = b.getBoundingClientRect(); return [(b.textContent || b.id).trim().slice(0, 30), Math.round(r.width), Math.round(r.height)]; })
            .filter(([, l, h]) => l < 44 || h < 44)""")
        assert not petits, petits


@navigateur_requis
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_le_bloc_bleu_suit_les_couleurs_du_theme(chromium, pages, theme):
    """Fond = jeton --bouton, texte = --sur-bouton ; bouton blanc = --sur-bouton avec texte --bouton (paires vérifiées par outils/contrastes.py)."""
    with Ouverture(chromium, pages["simulation"], pages["jour_simulation"], theme=theme) as o:
        lu = o.page.evaluate("""() => {
            const jeton = (nom) => { const s = document.createElement('i'); s.style.color = getComputedStyle(document.documentElement).getPropertyValue(nom).trim();
              document.body.append(s); const c = getComputedStyle(s).color; s.remove(); return c; };
            const hero = getComputedStyle(document.querySelector('.hero')), bouton = getComputedStyle(document.querySelector('.hero .bouton'));
            return { fond: hero.backgroundColor, texte: hero.color, bFond: bouton.backgroundColor, bTexte: bouton.color,
                     bouton: jeton('--bouton'), surBouton: jeton('--sur-bouton') }; }""")
        assert lu["fond"] == lu["bouton"] and lu["texte"] == lu["surBouton"], lu
        assert lu["bFond"] == lu["surBouton"] and lu["bTexte"] == lu["bouton"], lu


@navigateur_requis
def test_sur_grand_ecran_l_assistant_de_l_accueil_parle_du_dernier_calcul(chromium, pages):
    with Ouverture(chromium, pages["simulation"], pages["jour_simulation"], 1440, 900) as o:
        assert "Sur : le calcul du 17 déc." in o.page.inner_text("#assistant-colonne")
        assert o.page.evaluate("document.getElementById('corps').dataset.assistant") == "oui"
    with Ouverture(chromium, pages["deux"], JOUR_DEUX_PROPOSITIONS, 1440, 900) as o:
        assert "Sur : ADA · Achat" in o.page.inner_text("#assistant-colonne"), "un jour avec proposition : l'assistant explique la première"


# ---------------------------------------------------------------- contrôle du robot sur la page publiée

@pytest.fixture(scope="module")
def site_heberge(tmp_path_factory):
    import preparer_hebergement
    dossier = tmp_path_factory.mktemp("hebergement_accueil") / "site"
    preparer_hebergement.preparer(SIMULATION, dossier)
    return dossier


def _controle_du_robot(base: str) -> str:
    """Exécute, tel quel, le script de l'étape « Vérifier la page publiée » du workflow quotidien contre `base`."""
    import os
    import subprocess

    import yaml
    flux = yaml.safe_load((RACINE / ".github" / "workflows" / "mise_a_jour.yml").read_text(encoding="utf-8"))
    etape = next(e for j in flux["jobs"].values() for e in j["steps"] if e.get("name") == "Vérifier la page publiée")
    code = re.search(r"<<'PY'[^\n]*\n(.*?)\nPY\s*$", etape["run"], re.S).group(1)
    r = subprocess.run([sys.executable, "-I", "-c", code], env={**os.environ, "ADRESSE": base}, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-600:]
    return r.stdout.strip()


def test_le_robot_constate_que_la_page_publiee_sert_l_accueil(site_heberge):
    from test_hebergement import Hebergeur
    scripts = re.findall(r'<script defer src="(js/[^"]+)"', (site_heberge / "index.html").read_text(encoding="utf-8"))
    assert "js/accueil.js" in scripts
    with Hebergeur(site_heberge) as base:
        ligne = _controle_du_robot(base)
    assert "HTTP 200" in ligne and "titre « Wikitrade »" in ligne, ligne
    assert f"scripts : {len(scripts)}/{len(scripts)} servis" in ligne and "écran d'accueil : oui" in ligne, ligne
    assert "écran de bienvenue : oui" in ligne and "images de lancement : 2/2 servies" in ligne, ligne


def test_le_robot_signale_une_page_publiee_sans_accueil(site_heberge, tmp_path):
    import shutil

    from test_hebergement import Hebergeur
    amputee = tmp_path / "site"
    shutil.copytree(site_heberge, amputee)
    (amputee / "js" / "accueil.js").unlink()
    with Hebergeur(amputee) as base:
        ligne = _controle_du_robot(base)
    assert "HTTP 200" in ligne and "illisible" not in ligne, "un script manquant ne doit pas cacher le reste du compte rendu"
    scripts = re.findall(r'<script defer src="(js/[^"]+)"', (site_heberge / "index.html").read_text(encoding="utf-8"))
    assert "écran d'accueil : non" in ligne and f"scripts : {len(scripts) - 1}/{len(scripts)} servis" in ligne, ligne


def test_le_robot_signale_une_page_publiee_sans_ecran_de_bienvenue_ni_images_de_lancement(site_heberge, tmp_path):
    import shutil

    from test_hebergement import Hebergeur
    amputee = tmp_path / "site"
    shutil.copytree(site_heberge, amputee)
    (amputee / "icones" / "lancement-390x844-sombre.png").unlink()
    index = (amputee / "index.html").read_text(encoding="utf-8")
    assert 'id="bienvenue"' in index
    (amputee / "index.html").write_text(index.replace('id="bienvenue"', 'id="autre"'), encoding="utf-8")
    with Hebergeur(amputee) as base:
        ligne = _controle_du_robot(base)
    assert "HTTP 200" in ligne and "illisible" not in ligne, "un fichier manquant ne doit pas cacher le reste du compte rendu"
    assert "écran de bienvenue : non" in ligne and "images de lancement : 1/2 servies" in ligne and "écran d'accueil : oui" in ligne, ligne
