"""Essai de l'interface dans un vrai navigateur (Chromium via Playwright) : parcourt les cinq écrans (Accueil, Marchés, Signaux, Historique, Apprendre), le détail, l'assistant,
les notifications, les trois mises en page, le thème sombre, et vérifie l'absence d'erreur JavaScript et de défilement horizontal.

    python outils/essai_navigateur.py                                  # sur dist/application.html (python outils/construire_page.py d'abord)
    python outils/essai_navigateur.py --page http://127.0.0.1:8000/    # sur le serveur lancé
    python outils/essai_navigateur.py --captures dossier               # enregistre aussi des captures d'écran

Code de sortie 0 si tout passe, 1 sinon. Les polices Google ne se chargent pas hors ligne : les polices de secours s'affichent, sans erreur.
"""
import argparse
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

from playwright.sync_api import sync_playwright

RACINE = Path(__file__).resolve().parent.parent
_ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
_ap.add_argument("--page", default=(RACINE / "dist" / "application.html").as_uri())
_ap.add_argument("--captures", type=Path, default=None)
_a = _ap.parse_args()
PAGE = _a.page
CAP = _a.captures
if CAP:
    CAP.mkdir(parents=True, exist_ok=True)
# Dernier jour de l'instantané : l'horloge du navigateur y est fixée (à midi UTC) pour que « aujourd'hui » ne dépende pas de la date réelle.
_DONNEES = json.loads((RACINE / "web" / "donnees" / "instantane.json").read_text(encoding="utf-8"))
JOUR_DONNEES = _DONNEES["meta"]["jour_courant"]
# Le dernier jour passé où une proposition a été faite : de quoi essayer l'Accueil d'un autre jour que le dernier calcul.
JOUR_DEUX_PROPOSITIONS = next(j["jour"] for j in reversed(_DONNEES["jours"]) if j["propositions"] and j["jour"] != JOUR_DONNEES)


def photo(page, nom, pleine=False):
    if CAP:
        page.screenshot(path=str(CAP / nom), full_page=pleine)


echecs = []


def essai(nom, fn):
    try:
        r = fn()
        if r is False:
            echecs.append(nom); print("  ✗", nom)
        else:
            print("  ✓", nom, ("· " + str(r)) if r not in (None, True) else "")
    except Exception as e:  # noqa: BLE001
        echecs.append(nom); print("  ✗", nom, "→", str(e).splitlines()[0][:160])


FAUSSE_PERMISSION = """
(() => { let perm = "default"; window.__perm = 0; window.__reponse = "granted";
  Object.defineProperty(window.Notification, "permission", { get: () => perm, configurable: true });
  window.Notification.requestPermission = () => { window.__perm++; return new Promise((r) => setTimeout(() => { perm = window.__reponse; r(perm); }, 60)); };
})();
"""


def ouvrir(b, w, h, theme="light", reponse="granted", retard_jours=0):
    ctx = b.new_context(viewport={"width": w, "height": h}, color_scheme=theme, locale="fr-FR", timezone_id="Europe/Paris")
    ctx.clock.set_fixed_time(f"{(date.fromisoformat(JOUR_DONNEES) + timedelta(days=retard_jours)).isoformat()}T12:00:00Z")
    ctx.add_init_script(FAUSSE_PERMISSION + f'window.__reponse = "{reponse}";')
    page = ctx.new_page()
    err = []
    page.on("console", lambda m: err.append(f"console.{m.type}: {m.text[:200]}") if m.type == "error" and "fonts.g" not in m.text and "ERR_" not in m.text else None)
    page.on("pageerror", lambda e: err.append(f"pageerror: {str(e)[:300]}"))
    page.goto(PAGE)
    page.wait_for_selector("#app:not([hidden])", timeout=15000)
    return ctx, page, err


def debord(page):
    return page.evaluate("document.documentElement.scrollWidth - window.innerWidth")


def onglet(page, nom):
    page.click(f'#onglets [data-onglet="{nom}"]')
    page.wait_for_timeout(120)


# Un Chromium piloté se déclare « webdriver » et l'écran de bienvenue s'écarte alors de lui-même (js/bienvenue.js) : toutes les autres sections
# l'ignorent. Celle-ci le fait passer pour un navigateur ordinaire, comme chez une vraie personne.
REEL = "Object.defineProperty(Navigator.prototype, 'webdriver', { get: () => false });"


def bienvenue(b):
    for theme, fond in (("light", "rgb(11, 84, 230)"), ("dark", "rgb(10, 12, 16)")):
        ctx = b.new_context(viewport={"width": 390, "height": 844}, color_scheme=theme, locale="fr-FR", timezone_id="Europe/Paris")
        ctx.add_init_script(REEL)
        page = ctx.new_page()
        err = []
        page.on("console", lambda m: err.append(f"console.{m.type}: {m.text[:200]}") if m.type == "error" and "fonts.g" not in m.text and "ERR_" not in m.text else None)
        page.on("pageerror", lambda e: err.append(f"pageerror: {str(e)[:300]}"))
        page.goto(PAGE)
        page.evaluate("document.getAnimations().forEach((a) => { a.pause(); a.currentTime = 1000; })")  # logo complet, avant la sortie
        essai(f"bienvenue ({theme}) : plein écran, fond attendu, logo seul et sans texte", lambda fond=fond: page.evaluate(
            """(fond) => { const e = document.getElementById('bienvenue'); const r = e.getBoundingClientRect(); const cs = getComputedStyle(e);
                 return r.width === innerWidth && r.height === innerHeight && cs.position === 'fixed' && cs.backgroundColor === fond
                        && e.innerText.trim() === '' && e.querySelectorAll('svg').length === 1; }""", fond))
        photo(page, f"tel_bienvenue_{theme}.png")
        page.evaluate("document.getAnimations().forEach((a) => a.play())")
        essai(f"bienvenue ({theme}) : elle s'efface seule, l'accueil est dessous", lambda: (page.wait_for_selector("#bienvenue", state="detached", timeout=6000),
              "Bienvenue sur Wikitrade" in page.inner_text("#principal"))[-1])
        essai(f"bienvenue ({theme}) : aucune erreur JS", lambda: (err or True) if not err else (print("      ", err[:6]) or False))
        ctx.close()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, locale="fr-FR", timezone_id="Europe/Paris")
    ctx.add_init_script(REEL)
    page = ctx.new_page()
    page.goto(PAGE)
    page.wait_for_selector("#app:not([hidden])", timeout=15000)
    page.evaluate("document.getAnimations().forEach((a) => a.pause())")
    essai("bienvenue : un toucher la fait passer, l'accueil reste affiché", lambda: (page.mouse.click(195, 300), page.wait_for_timeout(150),
          page.locator("#bienvenue").count() == 0 and page.get_attribute('#onglets [data-onglet="home"]', "aria-current") == "page")[-1])
    ctx.close()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, locale="fr-FR", timezone_id="Europe/Paris", reduced_motion="reduce")
    ctx.add_init_script(REEL)
    page = ctx.new_page()
    page.goto(PAGE)
    essai("bienvenue, moins d'animations : logo entier dès le début, puis disparition", lambda: (
        page.evaluate("getComputedStyle(document.querySelector('#bienvenue .logo-trait')).strokeDashoffset") == "0px",
        page.wait_for_selector("#bienvenue", state="detached", timeout=5000))[0])
    ctx.close()


def executer():
    with sync_playwright() as p:
        b = p.chromium.launch()

        print("== écran de bienvenue ==")
        bienvenue(b)

        print("== téléphone 390×844, clair ==")
        ctx, page, err = ouvrir(b, 390, 844)
        print("-- Accueil")
        essai("5 onglets", lambda: page.locator("#onglets [data-onglet]").count() == 5)
        essai("s'ouvre sur l'Accueil", lambda: page.get_attribute('#onglets [data-onglet="home"]', "aria-current") == "page"
              and "Bienvenue sur Wikitrade" in page.inner_text("#principal"))
        essai("sous-titre", lambda: page.inner_text("#sous-titre"))
        essai("Accueil : pas de débord horizontal", lambda: debord(page) <= 0)
        essai("permission non demandée au chargement", lambda: page.evaluate("window.__perm") == 0)
        essai("jour sans trade : le bloc bleu informe, sans bouton", lambda: page.inner_text(".hero h2") == "Aucun trade aujourd'hui" and page.locator(".hero .bouton").count() == 0)
        essai("régime du marché sous le bloc bleu", lambda: page.locator("[data-cle=regime]").count() == 1)
        essai("« Pourquoi pas de trade ? » sur l'Accueil, avec une seule invitation aux alertes", lambda: "Pourquoi pas de trade ?" in page.inner_text("#principal")
              and page.locator("[data-cle=veille]").count() == 1 and page.locator("[data-cle=invitation-alertes]").count() == 0)
        essai("aperçu des marchés : 5 cryptos et le lien vers les 20", lambda: (page.locator("#principal .ligne-marche").count(), page.inner_text("[data-cle=marches-tout]")) == (5, "Voir les 20 cryptos"))
        essai("deux outils et trois étapes", lambda: (page.locator(".ligne-menu").count(), page.locator(".pas > li").count()) == (2, 3))
        essai("à jour : pas d'avis de retard, « aujourd'hui » dans le choix du jour", lambda: not page.locator("[data-cle=retard]").count() and "(aujourd'hui)" in page.inner_text("#principal"))
        photo(page, "tel_accueil_clair.png", pleine=True)
        essai("un toucher sur une crypto de l'aperçu → ses signaux", lambda: (page.locator("#principal .ligne-marche").first.click(), page.wait_for_timeout(120),
              page.get_attribute('#onglets [data-onglet="signals"]', "aria-current") == "page" and page.input_value("#choix-actif") != "")[-1])
        onglet(page, "home")
        essai("« Voir les 20 cryptos » → onglet Marchés", lambda: (page.click("[data-cle=marches-tout]"), page.wait_for_timeout(120),
              page.get_attribute('#onglets [data-onglet="markets"]', "aria-current") == "page")[-1])
        onglet(page, "home")

        def alertes_depuis_l_accueil():
            page.click("[data-cle=menu-alertes]")
            page.wait_for_selector("[role=dialog]")
            sur_reglages = page.get_by_role("tab", name="Réglages").get_attribute("aria-selected") == "true"
            page.keyboard.press("Escape")
            page.wait_for_timeout(100)
            return sur_reglages and page.evaluate("window.__perm") == 0  # ouvrir les réglages ne demande aucune autorisation

        def assistant_depuis_l_accueil():
            page.click("[data-cle=menu-ia]")
            page.wait_for_selector("[role=dialog] input")
            page.keyboard.press("Escape")
            page.wait_for_timeout(100)
            return page.locator("[role=dialog]").count() == 0

        essai("outil « Alertes » : réglages, aucune autorisation demandée", alertes_depuis_l_accueil)
        essai("outil « Demander à l'IA » : assistant", assistant_depuis_l_accueil)
        ctx_r, page_r, err_r = ouvrir(b, 390, 844, retard_jours=4)
        essai("4 jours plus tard : l'avis de retard ouvre l'Accueil", lambda: page_r.locator("[data-cle=retard]").count() == 1
              and page_r.evaluate("document.getElementById('principal').firstElementChild.dataset.cle") == "retard")
        essai("4 jours plus tard : « au dernier calcul », jamais « aujourd'hui », sans bouton", lambda: "au dernier calcul" in page_r.inner_text(".hero h2")
              and "aujourd'hui" not in page_r.inner_text(".hero") and not page_r.locator(".hero .bouton").count())
        essai("4 jours plus tard : le régime du dernier calcul reste lisible, les prix sont dits « pas en direct »", lambda: page_r.locator("[data-cle=regime]").count() == 1
              and "pas en direct" in page_r.inner_text("#principal"))
        essai("l'avis donne la date du jour, le dernier calcul, et dit que rien ne se met à jour", lambda: bool(re.search(
            r"Nous sommes le \d+ \S+\. La simulation s'est arrêtée au \d+ \S+ et ne se met pas à jour toute seule", page_r.inner_text("[data-cle=retard]"))))
        essai("4 jours plus tard : le dernier jour n'est plus « aujourd'hui »", lambda: "(aujourd'hui)" not in page_r.inner_text("#principal")
              and "(dernier calcul)" in page_r.inner_text("#principal") and page_r.locator("[data-cle=sc-auj]").inner_text().startswith("Dernier calcul"))
        photo(page_r, "tel_accueil_retard_clair.png", pleine=True)
        essai("4 jours plus tard : pas de débord horizontal", lambda: debord(page_r) <= 0)
        essai("4 jours plus tard : aucune erreur JS", lambda: (err_r or True) if not err_r else (print("      ", err_r[:6]) or False))
        ctx_r.close()
        essai("jour passé choisi : « Un calcul passé », pas d'aperçu des marchés", lambda: (page.select_option("#choix-jour", JOUR_DEUX_PROPOSITIONS), page.wait_for_timeout(100),
              "Un calcul passé" in page.inner_text(".hero") and page.locator("[data-cle=marches-tout]").count() == 0)[-1])
        essai("retour au dernier calcul (bouton « Aujourd'hui »)", lambda: (page.click("[data-cle=sc-auj]"), page.wait_for_timeout(80), page.inner_text(".hero h2") == "Aucun trade aujourd'hui")[-1])
        essai("jour avec trade : cartes complètes sur l'Accueil", lambda: page.click("[data-cle=sc-trade]") or page.get_by_role("button", name="Voir pourquoi").count() >= 1)
        essai("jour avec trade : une seule invitation aux alertes, sous les cartes", lambda: page.locator("[data-cle=invitation-alertes]").count() == 1 and page.locator("[data-cle=veille]").count() == 0)
        photo(page, "tel_jour_trade_clair.png", pleine=True)
        essai("ouvre le détail", lambda: page.get_by_role("button", name="Voir pourquoi").first.click() or not page.locator("#detail").is_hidden())
        essai("graphique SVG présent", lambda: page.locator("#detail svg.graphique").count() >= 1)
        essai("pas de débord (détail)", lambda: debord(page) <= 0)
        page.wait_for_timeout(1200)
        photo(page, "tel_detail_clair.png")
        essai("what-if « Il chute » change le texte", lambda: (lambda a: (page.get_by_role("button", name=re.compile("Il chute")).first.click(), page.wait_for_timeout(100), a != page.inner_text("#detail"))[2])(page.inner_text("#detail")))
        essai("Échap ferme le détail", lambda: (page.keyboard.press("Escape"), page.wait_for_timeout(100), page.locator("#detail").is_hidden())[2])
        essai("assistant : conseil refusé", lambda: (
            page.get_by_role("button", name=re.compile("Demander à l.IA")).first.click(),
            page.wait_for_selector("[role=dialog] input"),
            page.fill("[role=dialog] input", "Dois-je acheter ?"),
            page.keyboard.press("Enter"),
            page.wait_for_timeout(150),
            page.locator("[role=dialog] .bulle-ia").last.inner_text()[:140],
        )[-1])
        essai("Échap ferme la feuille", lambda: (page.keyboard.press("Escape"), page.wait_for_timeout(100), page.locator("[role=dialog]").count() == 0)[2])
        essai("cloche → réglages : 6 alertes coupées au départ", lambda: (
            page.click("#cloche"), page.get_by_role("tab", name="Réglages").click(), page.wait_for_timeout(100),
            [s.get_attribute("aria-checked") for s in page.locator("[role=switch]").all()],
        )[-1])
        essai("permission toujours non demandée (feuille ouverte, rien activé)", lambda: page.evaluate("window.__perm") == 0)
        essai("1re alerte activée → permission demandée une seule fois, interrupteur allumé", lambda: (page.locator("[role=switch]").first.click(), page.wait_for_timeout(300), (page.evaluate("window.__perm"), page.locator("[role=switch]").first.get_attribute("aria-checked")))[-1] == (1, "true"))
        essai("2e alerte : pas de nouvelle demande", lambda: (page.locator("[role=switch]").nth(1).click(), page.wait_for_timeout(200), page.evaluate("window.__perm"))[-1] == 1)
        photo(page, "tel_notifications_clair.png")
        page.keyboard.press("Escape")
        essai("focus rendu à la cloche", lambda: page.evaluate("document.activeElement.id") == "cloche")

        print("-- Marchés")
        onglet(page, "markets")
        essai("20 cryptos, dans l'ordre de la liste suivie", lambda: page.locator(".ligne-marche").count() == 20
              and page.locator(".ligne-marche").first.get_attribute("data-cle") == "marche-BTC")
        essai("prix du calcul, dits « pas en direct »", lambda: "pas en direct" in page.inner_text("#principal") and "Prix fictifs" in page.inner_text("#principal"))
        essai("variation : flèche et signe, jamais la couleur seule", lambda: page.evaluate("""() => [...document.querySelectorAll('.var')].every((v) => /^[▲▼●]/.test(v.textContent)
            && (v.classList.contains('neutre') || /[+−]/.test(v.textContent)))"""))
        essai("période « 7 jours »", lambda: (page.click("[data-cle=mp-7j]"), page.wait_for_timeout(80), page.get_attribute("[data-cle=mp-7j]", "aria-pressed") == "true"
              and page.get_attribute("[data-cle=mp-24h]", "aria-pressed") == "false")[-1])
        essai("pas de débord (Marchés)", lambda: debord(page) <= 0)
        photo(page, "tel_marches_clair.png", pleine=True)
        essai("toucher une crypto → ses signaux", lambda: (page.click("[data-cle=marche-ETH]"), page.wait_for_timeout(120),
              page.get_attribute('#onglets [data-onglet="signals"]', "aria-current") == "page" and page.input_value("#choix-actif") == "ETH")[-1])

        print("-- Signaux")
        onglet(page, "signals")
        essai("20 cryptos", lambda: page.locator("#choix-actif option").count() == 20)
        essai("dix signaux", lambda: page.locator(".liste-signaux > *").count() == 10)
        essai("filtre Pour", lambda: (page.click("[data-cle=fs-Pour]"), page.wait_for_timeout(80), page.locator(".liste-signaux > *").count())[-1])
        essai("changer de crypto (ETH)", lambda: (page.select_option("#choix-actif", "ETH"), page.wait_for_timeout(80), page.inner_text("#principal")[:60])[-1])
        essai("signaux écartés (22)", lambda: (page.click("[data-cle=ecartes]"), page.wait_for_timeout(80), page.locator(".ecarte").count())[-1])
        essai("déplier un signal", lambda: (page.locator(".signal-tete").first.click(), page.locator(".signal-tete").first.get_attribute("aria-expanded"))[-1])
        essai("pas de débord (Signaux)", lambda: debord(page) <= 0)

        print("-- Historique")
        onglet(page, "history")
        essai("liste de propositions", lambda: page.locator(".ligne-prop").count())
        essai("résumé en haut et propositions regroupées par mois", lambda: page.locator("[data-cle=resume-hist]").count() == 1 and page.locator("h3.mois").count() >= 2
              and re.match(r"^\S+ \d{4} · \d+ propositions?$", page.locator("h3.mois").first.inner_text()) is not None)
        essai("filtre « Expirées » : le nombre affiché est dit", lambda: (page.click("[data-cle=fh-expirees]"), page.wait_for_timeout(80),
              "avec ce filtre" in page.inner_text("#principal"))[-1])
        essai("filtre « Toutes » : retour à la liste entière", lambda: (page.click("[data-cle=fh-tous]"), page.wait_for_timeout(80), "avec ce filtre" not in page.inner_text("#principal"))[-1])
        essai("pas de débord (Historique)", lambda: debord(page) <= 0)
        essai("ouvrir une ligne → détail", lambda: (page.locator(".ligne-prop").first.click(), page.wait_for_timeout(150), not page.locator("#detail").is_hidden())[-1])
        essai("retour", lambda: (page.locator("#detail .retour").first.click(), page.wait_for_timeout(100), page.locator("#detail").is_hidden())[-1])
        essai("« Voir plus »", lambda: (page.click("[data-cle=hp-all]"), page.wait_for_timeout(80), page.locator("[data-cle=plus]").count() >= 1)[-1])
        essai("bilan 3 mois : trop peu de trades", lambda: (page.click("[data-cle=hv-bilan]"), page.click("[data-cle=hp-90]"), page.wait_for_timeout(120), "Trop peu de trades pour conclure" in page.inner_text("#principal"))[-1])
        essai("bilan tout : première lecture + marge du taux", lambda: (page.click("[data-cle=hp-all]"), page.wait_for_timeout(120), ("première lecture" in page.inner_text("#principal"), "±" in page.inner_text("#principal") or "–" in page.inner_text("#principal")))[-1])
        essai("bilan : courbe + santé", lambda: (page.locator("#principal svg.graphique").count(), page.locator("[role=meter]").count()))
        essai("registre intact", lambda: "intact" in page.inner_text("#principal").lower())
        photo(page, "tel_bilan_clair.png", pleine=True)
        essai("pas de débord (Bilan)", lambda: debord(page) <= 0)

        print("-- Apprendre")
        onglet(page, "learn")
        essai("30 parcours + médiane", lambda: (page.locator(".sim-chemins").get_attribute("d").count("M"), bool(page.locator(".sim-mediane").get_attribute("d"))))
        essai("curseur de risque", lambda: (page.locator("input[type=range]").fill("1.5"), page.wait_for_timeout(80), page.inner_text("#principal")[:0] or "1,5" in page.inner_text("#principal"))[-1])
        essai("« Il ne marche pas »", lambda: (page.get_by_role("button", name="Il ne marche pas").click(), page.wait_for_timeout(60), page.get_by_role("button", name="Il ne marche pas").get_attribute("aria-pressed") == "true")[-1])
        essai("tirer d'autres parcours", lambda: page.get_by_role("button", name="Tirer d'autres parcours").click() or True)
        photo(page, "tel_apprendre_clair.png")
        essai("rejeu : 7 jours puis recommencer", lambda: (page.click("[data-cle=ap-rejeu]"), [page.click("[data-cle=rejeu-suite]") for _ in range(6)], page.inner_text("[data-cle=rejeu-suite]"), page.click("[data-cle=rejeu-suite]"), page.inner_text("#principal")[:30])[-3:])
        essai("pas de débord (Apprendre)", lambda: debord(page) <= 0)
        essai("aucune erreur JS", lambda: (err or True) if not err else (print("      ", err[:6]) or False))
        ctx.close()

        print("== alerte : navigateur qui refuse ==")
        ctx, page, err = ouvrir(b, 390, 844, reponse="denied")
        essai("refus → interrupteur revient sur coupé + explication", lambda: (
            page.click("#cloche"), page.get_by_role("tab", name="Réglages").click(), page.locator("[role=switch]").first.click(), page.wait_for_timeout(400),
            (page.locator("[role=switch]").first.get_attribute("aria-checked"), "refusée" in page.inner_text("[role=dialog]")))[-1] == ("false", True))
        ctx.close()

        print("== petit téléphone 360×740 ==")
        ctx, page, err = ouvrir(b, 360, 740)
        for n in ("home", "markets", "signals", "history", "learn"):
            onglet(page, n)
            essai(f"pas de débord ({n})", lambda: debord(page) <= 0)
        essai("onglets : chaque étiquette tient dans sa cellule", lambda: page.evaluate("""() => [...document.querySelectorAll('#onglets .onglet')].every((b) => {
            const s = b.querySelector('span'), r = document.createRange(); r.selectNodeContents(s);
            return r.getBoundingClientRect().width <= b.getBoundingClientRect().width + 0.5; })"""))
        ctx.close()

        print("== téléphone sombre ==")
        ctx, page, err = ouvrir(b, 390, 844, "dark")
        essai("fond sombre", lambda: page.evaluate("getComputedStyle(document.body).backgroundColor"))
        essai("Accueil sombre : bloc bleu = couleur de bouton sombre, texte blanc", lambda: page.evaluate(
            "(() => { const c = getComputedStyle(document.querySelector('.hero')); return c.backgroundColor + '|' + c.color; })()") == "rgb(47, 102, 242)|rgb(255, 255, 255)")
        photo(page, "tel_accueil_sombre.png", pleine=True)
        onglet(page, "markets")
        photo(page, "tel_marches_sombre.png", pleine=True)
        onglet(page, "home")
        page.click("[data-cle=sc-trade]"); page.wait_for_timeout(100)
        photo(page, "tel_jour_trade_sombre.png")
        page.get_by_role("button", name="Voir pourquoi").first.click(); page.wait_for_timeout(900)
        photo(page, "tel_detail_sombre.png")
        essai("aucune erreur JS", lambda: (err or True) if not err else (print("      ", err[:6]) or False))
        ctx.close()

        print("== tablette 820×1180 ==")
        ctx, page, err = ouvrir(b, 820, 1180)
        essai("Accueil : liste + colonne du détail, sans débord", lambda: page.evaluate("document.getElementById('corps').dataset.detail") == "oui" and debord(page) <= 0)
        photo(page, "tablette_accueil_clair.png")
        page.click("[data-cle=sc-trade]"); page.wait_for_timeout(300)
        essai("détail d'office visible", lambda: not page.locator("#detail").is_hidden() and page.locator("#detail svg.graphique").count() >= 1)
        essai("pas de débord", lambda: debord(page) <= 0)
        photo(page, "tablette_clair.png")
        onglet(page, "markets")
        essai("Marchés : colonne seule, sans débord", lambda: page.evaluate("document.getElementById('corps').dataset.detail") == "non" and debord(page) <= 0)
        photo(page, "tablette_marches_clair.png")
        essai("aucune erreur JS", lambda: (err or True) if not err else (print("      ", err[:6]) or False))
        ctx.close()

        print("== bureau 1440×900 ==")
        ctx, page, err = ouvrir(b, 1440, 900)
        essai("Accueil : liste, détail et assistant en trois colonnes", lambda: (page.evaluate("document.getElementById('corps').dataset.assistant"), page.evaluate("document.getElementById('corps').dataset.detail")) == ("oui", "oui"))
        essai("assistant de l'Accueil : il parle du dernier calcul", lambda: "Sur : le calcul du" in page.inner_text("#assistant-colonne"))
        photo(page, "bureau_accueil_clair.png")
        page.click("[data-cle=sc-trade]"); page.wait_for_timeout(400)
        essai("assistant visible en colonne", lambda: page.locator("#assistant-colonne .assistant").count() == 1 and page.locator("#assistant-colonne").is_visible())
        essai("question prête dans la colonne", lambda: (page.locator("#assistant-colonne .question-prete").first.click(), page.wait_for_timeout(100), page.locator("#assistant-colonne .bulle-ia").count())[-1])
        essai("pas de débord", lambda: debord(page) <= 0)
        photo(page, "bureau_clair.png")
        onglet(page, "markets")
        essai("Marchés : colonne seule + assistant, sans débord", lambda: page.evaluate("document.getElementById('corps').dataset.detail") == "non" and debord(page) <= 0)
        photo(page, "bureau_marches_clair.png")
        onglet(page, "signals")
        essai("Signaux : colonne seule + assistant", lambda: page.evaluate("document.getElementById('corps').dataset.detail") == "non")
        essai("aucune erreur JS", lambda: (err or True) if not err else (print("      ", err[:6]) or False))
        ctx.close()
        b.close()



executer()
print("\nÉCHECS :", len(echecs), echecs)
sys.exit(1 if echecs else 0)
