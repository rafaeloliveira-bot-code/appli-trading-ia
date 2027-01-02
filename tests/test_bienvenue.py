"""Écran de bienvenue : le logo seul, plein écran, au lancement. Il s'efface tout seul, se laisse passer d'un toucher et ne gêne ni l'application ni les essais.

Les premiers essais lisent les fichiers. Les suivants ouvrent la page dans Chromium (Playwright) et sont ignorés s'il manque.
Un Chromium piloté se déclare « webdriver » et l'écran de bienvenue s'écarte alors de lui-même (js/bienvenue.js) : pour l'essayer comme chez
une vraie personne, ces essais font répondre « non » à navigator.webdriver, et figent l'animation à des instants choisis (Web Animations)
pour ne dépendre ni de la vitesse de la machine ni d'une attente.
"""
import re
import shutil
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
WEB = RACINE / "web"
sys.path.insert(0, str(RACINE / "outils"))
SIMULATION = WEB / "donnees" / "instantane.json"


def _lire(chemin: str) -> str:
    return (WEB / chemin).read_text(encoding="utf-8")


def _css() -> str:
    return re.sub(r"/\*.*?\*/", "", _lire("app.css"), flags=re.S)


def _ecran() -> str:
    """Le bloc `<div id="bienvenue">` de web/index.html, qui doit ouvrir la page."""
    corps = _lire("index.html").split("<body>", 1)[1]
    assert corps.lstrip().startswith('<div id="bienvenue" aria-hidden="true">'), "l'écran de bienvenue ouvre la page et reste caché des lecteurs d'écran"
    bloc = re.search(r'<div id="bienvenue"[^>]*>.*?\n</div>\n', corps, re.S)
    assert bloc, "écran de bienvenue introuvable"
    return bloc.group(0)


def _rgb(hexa: str) -> str:
    h = hexa.lstrip("#")
    return "rgb({}, {}, {})".format(*(int(h[i:i + 2], 16) for i in (0, 2, 4)))


# ---------------------------------------------------------------- fichiers

def test_l_ecran_de_bienvenue_ne_contient_que_le_logo():
    bloc = _ecran()
    assert re.sub(r"<[^>]+>", "", bloc).strip() == "", "aucun texte : le logo seul"
    assert bloc.count("<svg") == 1
    assert set(re.findall(r"<(\w+)", bloc)) == {"div", "svg", "rect", "path", "circle"}, "un dessin, pas de texte, pas de bouton, pas de lien, pas d'image"
    assert "tabindex" not in bloc


def test_le_logo_de_la_bienvenue_est_celui_de_l_entete_et_des_icones():
    import icones
    bloc = _ecran()
    assert re.search(r'<path class="logo-trait" pathLength="100" d="([^"]+)"', bloc).group(1) == icones.chemin_svg()
    cx, cy, r = re.search(r'<circle class="logo-point" cx="([\d.]+)" cy="([\d.]+)" r="([\d.]+)"', bloc).groups()
    assert (float(cx), float(cy)) == icones.POINTS[-1] and float(r) == icones.RAYON_POINT
    assert float(re.search(r'<rect class="logo-fond" width="100" height="100" rx="([\d.]+)"', bloc).group(1)) == icones.RAYON_COINS


def test_l_ecran_est_au_dessus_de_tout_et_s_efface_par_le_css_seul():
    css = _css()
    regle = re.search(r"#bienvenue \{([^}]*)\}", css).group(1)
    assert "position: fixed" in regle and "inset: 0" in regle and "animation: bienvenue-sortie" in regle
    z = [int(v) for v in re.findall(r"z-index: (\d+)", css)]
    assert max(z) == 100 and z.count(100) == 1, "au-dessus des feuilles, du détail et de la barre d'onglets"
    assert re.search(r"@keyframes bienvenue-sortie \{ to \{ opacity: 0; visibility: hidden; \} \}", css), "à la fin : invisible et plus rien ne passe par lui"
    html = _lire("index.html")
    assert "<noscript><style>#bienvenue { display: none; }</style></noscript>" in html, "sans JavaScript, le message de la page doit rester lisible"


def test_hors_animation_le_logo_est_entierement_dessine():
    """Qui demande moins d'animations (ou dont le navigateur n'en joue pas) voit le logo complet, pas une page bleue vide."""
    css = _css()
    trait = re.search(r"#bienvenue \.logo-trait \{([^}]*)\}", css).group(1)
    point = re.search(r"#bienvenue \.logo-point \{([^}]*)\}", css).group(1)
    assert "stroke-dashoffset" not in trait and "opacity" not in trait, "l'état de départ du tracé n'est que dans les keyframes"
    assert "scale" not in point
    assert re.search(r"@media \(prefers-reduced-motion: reduce\) \{ #bienvenue \{ animation: bienvenue-sortie [^}]*!important", css), \
        "la règle générale « animation: none » ne doit pas empêcher l'écran de disparaître"


def test_le_script_de_la_bienvenue_passe_en_premier_se_garde_hors_reseau_et_ne_depend_de_rien():
    scripts = re.findall(r'<script defer src="(js/[^"]+)"></script>', _lire("index.html"))
    assert scripts[0] == "js/bienvenue.js"
    gardes = re.search(r"const FICHIERS = \[(.*?)\];", _lire("sw.js"), re.S).group(1)
    assert "js/bienvenue.js" in re.findall(r'"([^"]+)"', gardes)
    code = re.sub(r"/\*.*?\*/", "", _lire("js/bienvenue.js"), flags=re.S)
    code = re.sub(r"(^|\s)//[^\n]*", "", code)
    assert not re.search(r"\bApp\b|\bETAT\b|innerHTML|localStorage|sessionStorage|fetch\(", code), "il doit marcher même si les autres scripts échouent"


def test_les_images_de_lancement_de_l_iphone_correspondent_a_leurs_liens():
    import icones
    from PIL import Image
    html = _lire("index.html")
    liens = re.findall(r'<link rel="apple-touch-startup-image" href="([^"]+)" media="([^"]+)">', html)
    assert len(liens) == 2 * len(icones.LANCEMENTS)
    for largeur, hauteur, densite in icones.LANCEMENTS:
        for sombre in (False, True):
            nom = f"icones/lancement-{largeur}x{hauteur}-{'sombre' if sombre else 'clair'}.png"
            media = next(m for h, m in liens if h == nom)
            assert media == (f"(device-width: {largeur}px) and (device-height: {hauteur}px) and (-webkit-device-pixel-ratio: {densite}) "
                             f"and (orientation: portrait) and (prefers-color-scheme: {'dark' if sombre else 'light'})")
            image = Image.open(WEB / nom)
            assert image.size == (largeur * densite, hauteur * densite) and image.mode == "RGB", "à la taille exacte de l'écran, sans transparence"
            assert image.getpixel((10, 10)) == (icones.FOND_SOMBRE if sombre else icones.BLEU[:3])


def test_le_fond_sombre_des_images_de_lancement_est_celui_de_l_application():
    import icones
    sombre = re.search(r':root\[data-theme="dark"\] \{\s*--fond: (#[0-9A-Fa-f]{6})', _css()).group(1)
    assert _rgb(sombre) == "rgb({}, {}, {})".format(*icones.FOND_SOMBRE)
    clair = re.search(r"--marque: (#[0-9A-Fa-f]{6})", _css()).group(1)
    assert _rgb(clair) == "rgb({}, {}, {})".format(*icones.BLEU[:3])


def test_la_page_autonome_garde_l_ecran_de_bienvenue_mais_pas_les_liens_de_lancement(tmp_path):
    import construire_page
    page = tmp_path / "page.html"
    construire_page.construire(SIMULATION, page)
    texte = page.read_text(encoding="utf-8")
    assert 'id="bienvenue"' in texte and "bienvenue-sortie" in texte and "minuteur = setTimeout(retirer, 3500)" in texte
    assert "apple-touch-startup-image" not in texte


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

# Une vraie personne n'est pas un navigateur piloté.
REEL = "Object.defineProperty(Navigator.prototype, 'webdriver', { get: () => false });"
VU_AU_DEBUT = 'document.addEventListener("DOMContentLoaded", () => { window.__vuAuDebut = !!document.getElementById("bienvenue"); });'


@pytest.fixture(scope="module")
def page_autonome(tmp_path_factory):
    import construire_page
    chemin = tmp_path_factory.mktemp("bienvenue") / "wikitrade.html"
    construire_page.construire(SIMULATION, chemin)
    return chemin


@pytest.fixture(scope="module")
def chromium():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


class Ouverte:
    """La page ouverte comme chez une vraie personne (sauf `reel=False`), avec la liste des erreurs JavaScript."""

    def __init__(self, chromium, chemin, theme="light", largeur=390, hauteur=844, reel=True, **options):
        self.ctx = chromium.new_context(viewport={"width": largeur, "height": hauteur}, color_scheme=theme, locale="fr-FR", timezone_id="Europe/Paris", **options)
        if reel:
            self.ctx.add_init_script(REEL)
        self.ctx.add_init_script(VU_AU_DEBUT)
        self.page = self.ctx.new_page()
        self.erreurs = []
        self.page.on("pageerror", lambda e: self.erreurs.append(str(e)[:300]))
        self.page.on("console", lambda m: self.erreurs.append(m.text[:300]) if m.type == "error" and "fonts.g" not in m.text and "ERR_" not in m.text else None)
        self.page.goto(Path(chemin).as_uri())

    def figer(self, t: float):
        """Arrête toutes les animations de la page à l'instant t (en ms depuis leur début)."""
        self.page.evaluate("(t) => document.getAnimations().forEach((a) => { a.pause(); a.currentTime = t; })", t)

    def attendre_l_application(self):
        self.page.wait_for_selector("#app:not([hidden])", timeout=15000)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.ctx.close()


@navigateur_requis
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_au_lancement_le_logo_seul_couvre_tout_l_ecran(chromium, page_autonome, theme):
    css = _css()
    attendu = _rgb(re.search(r"--marque: (#[0-9A-Fa-f]{6})", css).group(1)) if theme == "light" \
        else _rgb(re.search(r':root\[data-theme="dark"\] \{\s*--fond: (#[0-9A-Fa-f]{6})', css).group(1))
    with Ouverte(chromium, page_autonome, theme) as o:
        o.figer(0)
        lu = o.page.evaluate("""() => { const e = document.getElementById('bienvenue'); const r = e.getBoundingClientRect(); const cs = getComputedStyle(e);
            const dessus = document.elementFromPoint(innerWidth / 2, innerHeight / 2);
            return { rect: [r.left, r.top, r.width, r.height], vue: [innerWidth, innerHeight], pos: cs.position, fond: cs.backgroundColor, texte: e.innerText.trim(),
              svg: e.querySelectorAll('svg').length, cache: e.getAttribute('aria-hidden'), dessus: !!(dessus && dessus.closest('#bienvenue')),
              focusables: e.querySelectorAll('a, button, input, [tabindex]').length, au_debut: window.__vuAuDebut }; }""")
        assert lu["rect"] == [0, 0, *lu["vue"]], "plein écran"
        assert lu["pos"] == "fixed" and lu["fond"] == attendu, lu
        assert lu["texte"] == "" and lu["svg"] == 1 and lu["cache"] == "true" and lu["focusables"] == 0, lu
        assert lu["dessus"], "il recouvre l'application : rien dessous ne reçoit le toucher"
        assert lu["au_debut"] is True
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_le_logo_se_dessine_puis_le_point_orange_apparait(chromium, page_autonome):
    with Ouverte(chromium, page_autonome) as o:
        def etat(t):
            o.figer(t)
            return o.page.evaluate("""() => { const tr = getComputedStyle(document.querySelector('#bienvenue .logo-trait'));
                const pt = getComputedStyle(document.querySelector('#bienvenue .logo-point'));
                return { decalage: parseFloat(tr.strokeDashoffset), opacite: parseFloat(tr.opacity), echelle: new DOMMatrix(pt.transform).a }; }""")
        debut, milieu, trace, point, fin = etat(0), etat(400), etat(900), etat(1000), etat(1120)
        assert debut == {"decalage": 100, "opacite": 0, "echelle": 0}, "au premier instant : un fond uni, le logo n'est pas encore là"
        assert 0 < milieu["decalage"] < 100 and milieu["opacite"] == 1 and milieu["echelle"] == 0, "le « W » se trace"
        assert trace["decalage"] == 0 and 0 < trace["echelle"] <= 1.3, "le tracé fini, le point orange apparaît"
        assert point["echelle"] > 0
        assert fin["decalage"] == 0 and fin["echelle"] == 1, "puis le logo est complet et immobile"


@navigateur_requis
def test_l_ecran_dure_entre_une_et_deux_secondes(chromium, page_autonome):
    with Ouverte(chromium, page_autonome) as o:
        fins = o.page.evaluate("document.getAnimations().map((a) => a.effect.getComputedTiming().endTime)")
        assert len(fins) == 3, "la sortie, le tracé et le point"
        assert 1000 <= max(fins) <= 2000, fins


@navigateur_requis
def test_il_s_efface_seul_puis_l_application_reste_utilisable(chromium, page_autonome):
    with Ouverte(chromium, page_autonome) as o:
        o.attendre_l_application()
        assert o.page.evaluate("window.__vuAuDebut") is True
        o.page.wait_for_selector("#bienvenue", state="detached", timeout=8000)
        o.page.click('#onglets [data-onglet="markets"]')
        assert o.page.get_attribute('#onglets [data-onglet="markets"]', "aria-current") == "page"
        o.page.click('#onglets [data-onglet="home"]')
        assert o.page.locator("#bienvenue").count() == 0, "il ne revient pas quand on change d'onglet"
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_a_la_fin_de_la_sortie_il_est_invisible_et_ne_bloque_plus_rien(chromium, page_autonome):
    with Ouverte(chromium, page_autonome) as o:
        o.attendre_l_application()
        o.figer(1300)
        pendant = o.page.evaluate("parseFloat(getComputedStyle(document.getElementById('bienvenue')).opacity)")
        assert 0 < pendant < 1, "il s'estompe avant de disparaître"
        o.figer(1500)
        fin = o.page.evaluate("""() => { const e = document.getElementById('bienvenue'); const dessus = document.elementFromPoint(innerWidth / 2, innerHeight / 2);
            return { absent: !e, visibilite: e ? getComputedStyle(e).visibility : null, opacite: e ? getComputedStyle(e).opacity : null,
                     dessus: !!(dessus && dessus.closest('#bienvenue')) }; }""")
        assert fin["absent"] or (fin["visibilite"] == "hidden" and fin["opacite"] == "0"), fin
        assert not fin["dessus"]


@navigateur_requis
def test_un_toucher_le_fait_passer_sans_toucher_ce_qui_est_dessous(chromium, page_autonome):
    with Ouverte(chromium, page_autonome) as o:
        o.attendre_l_application()
        o.figer(0)
        o.page.evaluate("""window.__clics = []; document.addEventListener('click', (e) => {
            const cle = e.target.closest && e.target.closest('[data-cle]');
            window.__clics.push(e.target.closest && e.target.closest('#bienvenue') ? 'bienvenue' : (cle && cle.dataset.cle) || e.target.tagName); }, true);""")
        boite = o.page.locator('[data-cle="regime"]').bounding_box()  # un bouton de l'Accueil, juste sous l'écran de bienvenue
        o.page.mouse.click(boite["x"] + boite["width"] / 2, boite["y"] + boite["height"] / 2)
        o.page.wait_for_selector("#bienvenue", state="detached", timeout=3000)
        assert o.page.evaluate("window.__clics") == ["bienvenue"], "le toucher est pour l'écran de bienvenue, pas pour le bouton dessous"
        assert o.page.get_attribute('[data-cle="regime"]', "aria-expanded") == "false", "le bouton dessous n'a rien reçu"
        assert o.page.get_attribute('#onglets [data-onglet="home"]', "aria-current") == "page", "l'accueil est toujours là"


@navigateur_requis
def test_echap_le_fait_passer(chromium, page_autonome):
    with Ouverte(chromium, page_autonome) as o:
        o.attendre_l_application()
        o.figer(0)
        o.page.keyboard.press("Escape")
        o.page.wait_for_selector("#bienvenue", state="detached", timeout=3000)


@navigateur_requis
def test_un_navigateur_pilote_ne_l_attend_pas(chromium, page_autonome):
    with Ouverte(chromium, page_autonome, reel=False) as o:
        o.attendre_l_application()
        assert o.page.evaluate("navigator.webdriver") is True
        assert o.page.locator("#bienvenue").count() == 0, "retiré dès le chargement : les essais automatiques n'attendent rien"


@navigateur_requis
def test_avec_moins_d_animations_le_logo_est_entier_puis_disparait_sans_mouvement(chromium, page_autonome):
    with Ouverte(chromium, page_autonome, reduced_motion="reduce") as o:
        lu = o.page.evaluate("""() => ({ animations: document.getAnimations().map((a) => a.animationName),
            decalage: getComputedStyle(document.querySelector('#bienvenue .logo-trait')).strokeDashoffset,
            opacite: getComputedStyle(document.querySelector('#bienvenue .logo-trait')).opacity,
            point: getComputedStyle(document.querySelector('#bienvenue .logo-point')).transform })""")
        assert lu["animations"] == ["bienvenue-sortie"], "seule la disparition reste, sans mouvement"
        assert lu["decalage"] == "0px" and lu["opacite"] == "1" and lu["point"] == "none", "le logo est complet dès le premier instant"
        o.page.wait_for_selector("#bienvenue", state="detached", timeout=4000)


@navigateur_requis
def test_sans_javascript_l_ecran_ne_cache_pas_le_message_de_la_page(chromium, page_autonome):
    with Ouverte(chromium, page_autonome, java_script_enabled=False) as o:
        lu = o.page.evaluate("""() => { const m = document.querySelector('.erreur-page'); const r = m.getBoundingClientRect();
            const dessus = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
            return { ecran: getComputedStyle(document.getElementById('bienvenue')).display, texte: m.innerText, visible: !!(dessus && dessus.closest('.erreur-page')) }; }""")
        assert lu["ecran"] == "none" and "besoin de JavaScript" in lu["texte"] and lu["visible"], lu


@navigateur_requis
def test_sans_le_fichier_javascript_l_ecran_s_efface_quand_meme(chromium, tmp_path, monkeypatch):
    """Si bienvenue.js ne se charge pas (copie en cache abîmée, erreur réseau), le CSS seul fait disparaître l'écran : il ne bloque jamais l'application."""
    import construire_page
    web = tmp_path / "web"
    shutil.copytree(WEB, web)
    index = (web / "index.html").read_text(encoding="utf-8")
    ligne = '<script defer src="js/bienvenue.js"></script>\n'
    assert ligne in index
    (web / "index.html").write_text(index.replace(ligne, ""), encoding="utf-8")
    monkeypatch.setattr(construire_page, "WEB", web)
    chemin = tmp_path / "sans_script.html"
    construire_page.construire(SIMULATION, chemin)
    assert "minuteur = setTimeout(retirer, 3500)" not in chemin.read_text(encoding="utf-8"), "le script est bien absent de cette page"
    with Ouverte(chromium, chemin) as o:
        o.attendre_l_application()
        o.page.wait_for_function("() => { const e = document.getElementById('bienvenue'); return !!e && getComputedStyle(e).visibility === 'hidden'; }", timeout=6000)
        o.page.click('#onglets [data-onglet="markets"]')
        assert o.page.get_attribute('#onglets [data-onglet="markets"]', "aria-current") == "page"
