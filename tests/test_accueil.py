"""Accueil : l'écran du jour. Il s'ouvre en premier, dit ce que dit le calcul affiché, montre les propositions (ou les raisons du « Aucun trade »),
l'aperçu des marchés et les outils, puis explique le fonctionnement. Il reste lisible partout.

Les premiers essais lisent les fichiers. Les suivants ouvrent la page dans Chromium (Playwright) et sont ignorés s'il manque.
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

ONGLETS_ATTENDUS = ["home", "markets", "signals", "history", "learn"]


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
    assert "suite" in icones, "chevron des lignes du menu"


def test_l_ancien_ecran_aujourd_hui_n_existe_plus_comme_ecran():
    """Il est fondu dans l'Accueil : ni onglet, ni écran. L'ancien nom reste compris par la navigation (voir plus bas)."""
    assert "today" not in ONGLETS_ATTENDUS
    for f in (WEB / "js").glob("*.js"):
        assert "App.ecrans.today" not in f.read_text(encoding="utf-8"), f.name


def test_les_scripts_de_l_accueil_sont_charges_dans_l_ordre_et_gardes_hors_reseau():
    scripts = re.findall(r'<script defer src="(js/[^"]+)"></script>', _lire("index.html"))
    assert max(scripts.index("js/aujourdhui.js"), scripts.index("js/marches.js")) < scripts.index("js/accueil.js") < scripts.index("js/app.js")
    gardes = re.search(r"const FICHIERS = \[(.*?)\];", _lire("sw.js"), re.S).group(1)
    assert set(scripts) <= set(re.findall(r'"([^"]+)"', gardes)), "tout script de la page doit s'ouvrir sans réseau"


def test_aucun_script_n_ecrit_dans_la_page_avec_innerhtml():
    for f in (WEB / "js").glob("*.js"):
        code = re.sub(r"/\*.*?\*/", "", f.read_text(encoding="utf-8"), flags=re.S)  # les commentaires peuvent citer innerHTML pour l'interdire
        code = re.sub(r"(^|\s)//[^\n]*", "", code)
        assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write", code), f.name


def test_les_textes_de_l_accueil_et_des_marches_ne_promettent_rien():
    for nom in ("js/accueil.js", "js/aujourdhui.js", "js/marches.js"):
        texte = _lire(nom).lower()
        for mot in ("garanti", "sans risque", "rentable", "assuré", "à coup sûr", "devenez", "enrichi", "profitez"):
            assert mot not in texte, f"{nom} : {mot}"
    accueil = _lire("js/accueil.js").lower()
    assert "promesse" in accueil and "conseil personnel" in accueil and "aucun ordre" in accueil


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

# Un libellé par bloc de l'écran, dans l'ordre où ils s'affichent : de quoi vérifier l'organisation sans dépendre des textes.
BLOCS_DE_L_ACCUEIL = """() => [...document.getElementById('principal').children].map((e) => {
    if (e.matches('.hero')) return 'hero';
    if (e.matches('[data-cle=retard]')) return 'retard';
    if (e.matches('[data-cle=regime]')) return 'regime';
    if (e.matches('[data-cle=ecartee]')) return 'ecartee';
    if (e.matches('.demo')) return 'demo';
    if (e.matches('article.trade')) return 'trade';
    if (e.matches('.expiree')) return 'expiree';
    if (e.querySelector('[data-cle=invitation-alertes]')) return 'invitation';
    if (e.querySelector('[data-cle=veille]')) return 'pourquoi';
    if (e.querySelector('[data-cle=marches-tout]')) return 'marches';
    if (e.querySelector('[data-cle=menu-alertes]')) return 'outils';
    if (e.querySelector('.pas')) return 'etapes';
    if (e.querySelector('.liste-points')) return 'limites';
    if (e.matches('p.petit')) return 'note';
    return '?'; })"""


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

    def blocs(self):
        return self.page.evaluate(BLOCS_DE_L_ACCUEIL)


@navigateur_requis
def test_la_page_s_ouvre_sur_l_accueil_et_dit_ce_que_dit_le_dernier_calcul(chromium, pages):
    with Ouverture(chromium, pages["simulation"], pages["jour_simulation"]) as o:
        p = o.page
        assert o.onglet_courant() == "home" and p.locator("#onglets [data-onglet]").count() == 5
        assert "Bienvenue sur Wikitrade" in p.inner_text(".hero")
        assert p.inner_text(".hero h2") == "Aucun trade aujourd'hui" and "Calcul du 17 déc." in p.inner_text(".hero")
        assert p.locator(".hero .bouton").count() == 0, "le bloc bleu informe : tout ce qu'on peut faire est dessous, sans renvoi vers un autre onglet"
        assert p.locator("[data-cle=regime]").count() == 1 and not p.locator("[data-cle=retard]").count()
        assert p.locator(".ligne-menu").count() == 2 and p.locator(".pas > li").count() == 3
        corps = p.inner_text("#principal")
        assert "Pourquoi pas de trade ?" in corps, "les raisons du jour sont sur l'Accueil, plus sur un écran à part"
        assert "L'application ne passe aucun ordre." in corps and "pas de conseil personnel" in corps and "n'est pas une promesse" in corps
        assert "Prix fictifs" in corps, "la note sur la nature des données reste en bas de l'écran"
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
def test_l_accueil_range_ses_blocs_du_plus_utile_au_moins_utile(chromium, pages):
    """Le résultat, puis ce qu'il faut en faire ; les explications et les limites en dernier."""
    with Ouverture(chromium, pages["simulation"], pages["jour_simulation"]) as o:
        assert o.blocs() == ["hero", "regime", "demo", "pourquoi", "marches", "outils", "etapes", "limites", "note"]
        assert o.page.evaluate("[...document.querySelectorAll('#principal h2')].map((e) => e.textContent.trim())") == [
            "Aucun trade aujourd'hui", "Démonstration", "Pourquoi pas de trade ?", "Marchés", "Outils", "Comment ça marche", "Ce que l'application ne fait pas"]
    with Ouverture(chromium, pages["deux"], JOUR_DEUX_PROPOSITIONS) as o:
        assert o.blocs() == ["hero", "regime", "demo", "trade", "trade", "ecartee", "invitation", "marches", "outils", "etapes", "limites", "note"]
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_l_accueil_suit_le_jour_choisi_puis_revient_au_dernier_calcul(chromium, pages):
    with Ouverture(chromium, pages["simulation"], pages["jour_simulation"]) as o:
        p = o.page
        assert p.locator("[data-cle=marches-tout]").count() == 1
        p.select_option("#choix-jour", JOUR_DEUX_PROPOSITIONS)
        assert p.evaluate("ETAT.jour") == JOUR_DEUX_PROPOSITIONS and o.onglet_courant() == "home"
        assert "Un calcul passé" in p.inner_text(".hero") and p.inner_text(".hero h2") == "2 propositions ce jour-là"
        assert p.locator("#principal article.carte.trade").count() == 2
        assert p.locator("[data-cle=marches-tout]").count() == 0, "les prix n'existent que pour le dernier calcul : pas d'aperçu des marchés pour un jour passé"
        assert p.locator("[data-cle=retard]").count() == 0
        p.click("[data-cle=sc-auj]")
        assert p.inner_text(".hero h2") == "Aucun trade aujourd'hui" and p.locator("[data-cle=marches-tout]").count() == 1
        p.click("[data-cle=sc-trade]")
        assert p.evaluate("ETAT.jour") != pages["jour_simulation"] and p.locator("#principal article.carte.trade").count() >= 1
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_un_jour_avec_propositions_l_accueil_les_montre_en_entier_puis_ouvre_la_bonne(chromium, pages):
    with Ouverture(chromium, pages["deux"], JOUR_DEUX_PROPOSITIONS) as o:
        p = o.page
        assert p.inner_text(".hero h2") == "2 propositions aujourd'hui" and p.locator(".hero .bouton").count() == 0
        cartes = p.locator("#principal article.carte.trade")
        assert cartes.count() == 2
        premiere = cartes.nth(0).inner_text()
        assert "ADA · Achat" in premiere and "Preuve B" in premiere and "Entrée à partir de" in premiere and "Stop de sécurité" in premiere
        assert "SOL · Achat" in cartes.nth(1).inner_text() and "expirée" in cartes.nth(1).inner_text()
        noms = p.locator("#principal article.carte.trade [data-cle^=voir-]").evaluate_all("(bs) => bs.map((b) => b.getAttribute('aria-label'))")
        assert len(set(noms)) == 2 and all(n.startswith("Voir pourquoi") for n in noms), f"deux boutons identiques ne se distinguent pas au lecteur d'écran : {noms}"
        cartes.nth(1).get_by_role("button", name="Voir pourquoi").click()
        p.wait_for_timeout(300)
        assert o.onglet_courant() == "home" and not p.locator("#detail").is_hidden()
        assert p.inner_text("#detail h2") == "SOL · Achat", "la proposition choisie, pas la première"
        p.keyboard.press("Escape")
        p.wait_for_timeout(100)
        assert p.locator("#detail").is_hidden()
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_sur_tablette_le_detail_du_jour_s_ouvre_a_cote_de_l_accueil(chromium, pages):
    with Ouverture(chromium, pages["deux"], JOUR_DEUX_PROPOSITIONS, 820, 1180) as o:
        p = o.page
        assert p.evaluate("document.getElementById('corps').dataset.detail") == "oui" and p.inner_text("#detail h2") == "ADA · Achat", "la première proposition s'ouvre d'emblée"
        p.locator("#principal article.carte.trade").nth(1).get_by_role("button", name="Voir pourquoi").click()
        p.wait_for_timeout(300)
        assert p.inner_text("#detail h2") == "SOL · Achat"
        assert o.debord() <= 0 and not o.erreurs, o.erreurs
    with Ouverture(chromium, pages["simulation"], pages["jour_simulation"], 820, 1180) as o:
        assert o.page.evaluate("document.getElementById('corps').dataset.detail") == "oui", "la colonne du détail existe aussi un jour sans proposition"
        assert o.page.locator("#detail").is_visible() and o.debord() <= 0


@navigateur_requis
def test_une_seule_invitation_aux_alertes_par_ecran(chromium, pages):
    """Un jour sans trade, le bouton est dans « Pourquoi pas de trade ? » ; un jour avec propositions, c'est l'invitation sous les cartes. Jamais les deux."""
    with Ouverture(chromium, pages["simulation"], pages["jour_simulation"]) as o:
        p = o.page
        assert p.locator("[data-cle=veille]").count() == 1 and p.locator("[data-cle=invitation-alertes]").count() == 0
        assert p.inner_text("[data-cle=veille]") == "Me prévenir à la prochaine proposition"
        p.evaluate("(() => { App.prefs.alertes.new = true; App.rendre(); })()")  # le vrai bouton demande l'autorisation du navigateur : essayé dans outils/essai_navigateur.py
        assert p.inner_text("[data-cle=veille]") == "Alerte activée · toucher pour couper" and p.get_attribute("[data-cle=veille]", "aria-pressed") == "true"
        assert "Activées" in p.inner_text("[data-cle=menu-alertes]")
    with Ouverture(chromium, pages["deux"], JOUR_DEUX_PROPOSITIONS) as o:
        p = o.page
        assert p.locator("[data-cle=invitation-alertes]").count() == 1 and p.locator("[data-cle=veille]").count() == 0
        p.evaluate("(() => { App.prefs.alertes.new = true; App.rendre(); })()")
        assert p.locator("[data-cle=invitation-alertes]").count() == 0, "alertes activées : plus d'invitation"
        assert not o.erreurs, o.erreurs


@navigateur_requis
@pytest.mark.parametrize("variante", ["simulation", "deux"])
def test_en_retard_l_accueil_ne_presente_rien_comme_etant_du_jour(chromium, pages, variante):
    jour = pages["jour_simulation"] if variante == "simulation" else JOUR_DEUX_PROPOSITIONS
    with Ouverture(chromium, pages[variante], jour, retard=3) as o:
        p = o.page
        assert p.locator("[data-cle=retard]").count() == 1 and o.blocs()[0] == "retard", "l'avis est le premier bloc de l'écran"
        assert "au dernier calcul" in p.inner_text(".hero h2") and "aujourd'hui" not in p.inner_text(".hero")
        assert p.locator(".hero .bouton").count() == 0 and p.locator("[data-cle=regime]").count() == 1, "le dernier calcul reste lisible sous l'avis"
        assert "Dernier calcul" in p.inner_text("[data-cle=sc-auj]") and "Aujourd'hui" not in p.inner_text("[data-cle=sc-auj]")
        assert "pas en direct" in p.inner_text("#principal"), "les prix restent ceux du calcul, dits tels"
        assert o.debord() <= 0 and not o.erreurs, o.erreurs


@navigateur_requis
def test_les_outils_ouvrent_les_alertes_et_l_assistant_sans_rien_activer(chromium, pages):
    with Ouverture(chromium, pages["simulation"], pages["jour_simulation"]) as o:
        p = o.page
        for cle in ("menu-signaux", "menu-historique", "menu-apprendre"):
            assert p.locator(f"[data-cle={cle}]").count() == 0, f"{cle} : ces écrans sont dans la barre du bas, plus dans l'Accueil"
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
def test_l_etat_des_alertes_se_lit_sur_l_accueil(chromium, pages):
    with Ouverture(chromium, pages["simulation"], pages["jour_simulation"]) as o:
        p = o.page
        assert "Être prévenu d'une proposition" in p.inner_text("[data-cle=menu-alertes]")
        p.evaluate("(() => { App.prefs.alertes.new = true; App.rendre(); })()")
        assert "Activées" in p.inner_text("[data-cle=menu-alertes]")
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_l_ancien_nom_aujourd_hui_mene_a_l_accueil(chromium, pages):
    """Les messages déjà écrits dans le journal (jamais modifié) portent encore « today » : ils doivent ouvrir l'Accueil, sur la bonne proposition."""
    with Ouverture(chromium, pages["simulation"], pages["jour_simulation"]) as o:
        p = o.page
        p.click('#onglets [data-onglet="learn"]')
        p.evaluate("App.aller('today')")
        assert o.onglet_courant() == "home" and p.inner_text(".hero h2") == "Aucun trade aujourd'hui"
        p.evaluate("allerVers({ vers: { onglet: 'today', jour: '%s', trade: '20261116-ADA-T' } })" % JOUR_DEUX_PROPOSITIONS)
        p.wait_for_timeout(300)
        assert o.onglet_courant() == "home" and p.inner_text("#detail h2") == "ADA · Achat"
        assert not o.erreurs, o.erreurs


@navigateur_requis
@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("largeur,hauteur", [(320, 640), (360, 740), (390, 844), (820, 1180), (1440, 900)])
def test_l_accueil_ne_deborde_jamais(chromium, pages, largeur, hauteur, theme):
    cas = (("deux", JOUR_DEUX_PROPOSITIONS, None), ("simulation", pages["jour_simulation"], None), ("simulation", pages["jour_simulation"], JOUR_DEUX_PROPOSITIONS))
    for nom, jour, choisi in cas:
        with Ouverture(chromium, pages[nom], jour, largeur, hauteur, theme) as o:
            if choisi:
                o.page.select_option("#choix-jour", choisi)
            assert o.debord() <= 0, f"{nom} {choisi} {largeur}px {theme}"
            horsEcran = o.page.evaluate("""() => [...document.querySelectorAll('#principal *')].filter((e) => {
                const r = e.getBoundingClientRect(); return r.width > 0 && (r.right > window.innerWidth + 0.5 || r.left < -0.5); }).length""")
            assert horsEcran == 0, f"{horsEcran} éléments sortent de l'écran ({nom}, {choisi}, {largeur}px, {theme})"
            assert not o.erreurs, o.erreurs


@navigateur_requis
@pytest.mark.parametrize("largeur", [320, 360, 375, 390, 414])
def test_les_etiquettes_des_cinq_onglets_tiennent_dans_leur_cellule(chromium, pages, largeur):
    with Ouverture(chromium, pages["simulation"], pages["jour_simulation"], largeur, 740) as o:
        mesures = o.page.evaluate("""() => [...document.querySelectorAll('#onglets .onglet')].map((b) => {
            const s = b.querySelector('span'), r = document.createRange(); r.selectNodeContents(s);
            return [s.textContent, r.getBoundingClientRect().width, b.getBoundingClientRect().width]; })""")
        assert [m[0] for m in mesures] == ["Accueil", "Marchés", "Signaux", "Historique", "Apprendre"]
        for nom, texte, cellule in mesures:
            assert texte <= cellule + 0.5, f"« {nom} » ({texte:.1f}px) déborde de sa cellule ({cellule:.1f}px) à {largeur}px"


@navigateur_requis
def test_les_boutons_de_l_accueil_ont_au_moins_44_px(chromium, pages):
    for nom, jour in (("deux", JOUR_DEUX_PROPOSITIONS), ("simulation", pages["jour_simulation"])):
        with Ouverture(chromium, pages[nom], jour) as o:
            petits = o.page.evaluate("""() => [...document.querySelectorAll('#principal button, #onglets button, #cloche')].map((b) => {
                const r = b.getBoundingClientRect(); return [(b.textContent || b.id).trim().slice(0, 30), Math.round(r.width), Math.round(r.height)]; })
                .filter(([, l, h]) => l < 44 || h < 44)""")
            assert not petits, (nom, petits)


@navigateur_requis
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_le_bloc_bleu_suit_les_couleurs_du_theme(chromium, pages, theme):
    """Fond = jeton --bouton, texte = --sur-bouton (paire vérifiée par outils/contrastes.py)."""
    with Ouverture(chromium, pages["simulation"], pages["jour_simulation"], theme=theme) as o:
        lu = o.page.evaluate("""() => {
            const jeton = (nom) => { const s = document.createElement('i'); s.style.color = getComputedStyle(document.documentElement).getPropertyValue(nom).trim();
              document.body.append(s); const c = getComputedStyle(s).color; s.remove(); return c; };
            const hero = getComputedStyle(document.querySelector('.hero'));
            return { fond: hero.backgroundColor, texte: hero.color, bouton: jeton('--bouton'), surBouton: jeton('--sur-bouton') }; }""")
        assert lu["fond"] == lu["bouton"] and lu["texte"] == lu["surBouton"], lu


@navigateur_requis
def test_sur_grand_ecran_l_assistant_de_l_accueil_parle_du_jour_affiche(chromium, pages):
    with Ouverture(chromium, pages["simulation"], pages["jour_simulation"], 1440, 900) as o:
        assert "Sur : le calcul du 17 déc." in o.page.inner_text("#assistant-colonne")
        assert o.page.evaluate("document.getElementById('corps').dataset.assistant") == "oui"
        o.page.select_option("#choix-jour", JOUR_DEUX_PROPOSITIONS)
        assert "Sur : ADA · Achat" in o.page.inner_text("#assistant-colonne"), "un autre jour choisi : l'assistant parle de ce jour, pas du dernier calcul"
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
    assert "js/accueil.js" in scripts and "js/marches.js" in scripts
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
