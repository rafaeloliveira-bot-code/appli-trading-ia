"""Onglet « Marchés » et aperçu de l'Accueil : les cryptos suivies, au prix du dernier calcul (jamais en direct), avec leur variation sur 24 h ou 7 jours.

Le sens d'une variation ne se dit jamais par la couleur seule (▲ ▼ ● et signe), et jamais en rouge ni en vert. Toucher une crypto ouvre ses signaux.
"""
import json
import re
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "outils"))

from test_accueil import JOUR_DEUX_PROPOSITIONS, SIMULATION, Ouverture, navigateur_requis  # noqa: E402

DOC = json.loads(SIMULATION.read_text(encoding="utf-8"))
JOUR = DOC["meta"]["jour_courant"]
MOINS = "\u2212"


def test_l_instantane_de_la_simulation_porte_les_variations_sur_24_heures_et_7_jours():
    """Les écrans lisent ces deux champs : une simulation sans eux (fichier resté d'avant) afficherait « — » partout."""
    assert len(DOC["actifs"]) == 20
    for a in DOC["actifs"]:
        assert isinstance(a["var_24h"], float) and isinstance(a["var_7j"], float), a["symbole"]
        assert abs(a["var_24h"]) < 1 and abs(a["var_7j"]) < 2, "des fractions (0,05 = 5 %), pas des pourcentages"


@pytest.fixture(scope="module")
def pages(tmp_path_factory):
    import construire_page
    dossier = tmp_path_factory.mktemp("marches")
    variantes = {"simulation": DOC}
    deux = json.loads(json.dumps(DOC))
    deux["meta"]["jour_courant"] = JOUR_DEUX_PROPOSITIONS
    variantes["deux"] = deux
    sans = json.loads(json.dumps(DOC))
    for a in sans["actifs"]:  # un instantané d'avant les variations, ou dont le prix de départ manquait
        a.pop("var_24h", None)
        a.pop("var_7j", None)
    variantes["sans_variation"] = sans
    chemins = {}
    for nom, doc in variantes.items():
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


def _lire_variation(texte: str):
    """« ▼−2,3 % » → ('▼', -2.3) ; « ● 0,0 % » → ('●', 0.0)."""
    m = re.search(r"([▲▼●])\s*([+−]?)(\d+,\d)", texte.replace("\u00a0", " "))
    assert m, texte
    glyphe, signe, nombre = m.groups()
    valeur = float(nombre.replace(",", "."))
    return glyphe, -valeur if signe == MOINS else valeur


def _ouvrir_marches(o):
    o.page.click('#onglets [data-onglet="markets"]')
    o.page.wait_for_selector(".ligne-marche")


@navigateur_requis
def test_l_onglet_marches_liste_les_cryptos_avec_leur_prix_et_leur_variation(chromium, pages):
    with Ouverture(chromium, pages["simulation"], JOUR) as o:
        p = o.page
        _ouvrir_marches(o)
        assert o.onglet_courant() == "markets"
        lignes = p.locator(".ligne-marche")
        assert lignes.count() == 20
        assert [lignes.nth(i).get_attribute("data-cle") for i in range(20)] == ["marche-" + a["symbole"] for a in DOC["actifs"]], "l'ordre de la liste suivie"
        for i, a in enumerate(DOC["actifs"]):
            texte = lignes.nth(i).inner_text()
            assert a["nom"] in texte and a["symbole"] in texte and p.evaluate("(x) => fmtPrix(x)", a["prix"]) in texte, texte
            glyphe, valeur = _lire_variation(texte)
            assert abs(valeur - round(a["var_24h"] * 100, 1)) < 0.051, (a["symbole"], valeur, a["var_24h"])
            assert glyphe == ("●" if abs(a["var_24h"] * 100) < 0.05 else "▲" if a["var_24h"] > 0 else "▼")
            nom_accessible = lignes.nth(i).get_attribute("aria-label")
            assert nom_accessible.startswith(f"{a['nom']} ({a['symbole']}), ") and nom_accessible.endswith("Voir ses signaux."), nom_accessible
            assert ("en hausse" in nom_accessible or "en baisse" in nom_accessible or "stable" in nom_accessible) and "sur 24 h" in nom_accessible
        corps = p.inner_text("#principal")
        assert "Prix du calcul du 17 déc. à 09:00, pas en direct." in corps and "Prix fictifs" in corps
        assert corps.count("en direct") == 1, "« en direct » n'apparaît que pour dire « pas en direct »"
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_la_periode_de_la_variation_se_choisit_et_reste_choisie(chromium, pages):
    with Ouverture(chromium, pages["simulation"], JOUR) as o:
        p = o.page
        _ouvrir_marches(o)
        assert p.get_attribute("[data-cle=mp-24h]", "aria-pressed") == "true" and p.get_attribute("[data-cle=mp-7j]", "aria-pressed") == "false"
        p.click("[data-cle=mp-7j]")
        assert p.get_attribute("[data-cle=mp-7j]", "aria-pressed") == "true" and p.get_attribute("[data-cle=mp-24h]", "aria-pressed") == "false"
        for i, a in enumerate(DOC["actifs"]):
            texte = p.locator(".ligne-marche").nth(i).inner_text()
            assert abs(_lire_variation(texte)[1] - round(a["var_7j"] * 100, 1)) < 0.051, (a["symbole"], texte)
            assert "sur 7 jours" in p.locator(".ligne-marche").nth(i).get_attribute("aria-label")
        p.click('#onglets [data-onglet="signals"]')
        _ouvrir_marches(o)
        assert p.get_attribute("[data-cle=mp-7j]", "aria-pressed") == "true", "le choix est gardé quand on change d'onglet"
        p.click("[data-cle=mp-24h]")
        assert "sur 24 h" in p.locator(".ligne-marche").first.get_attribute("aria-label")
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_toucher_une_crypto_ouvre_ses_signaux(chromium, pages):
    with Ouverture(chromium, pages["simulation"], JOUR) as o:
        p = o.page
        _ouvrir_marches(o)
        p.evaluate("ETAT.sigFiltre = 'Pour'")  # un filtre laissé dans Signaux ne doit pas cacher les signaux de la crypto touchée
        p.click("[data-cle=marche-ADA]")
        assert o.onglet_courant() == "signals" and p.input_value("#choix-actif") == "ADA"
        assert p.get_attribute("[data-cle=fs-tous]", "aria-pressed") == "true"
        assert p.evaluate("document.activeElement.id") == "principal", "le focus suit la navigation (clavier, lecteurs d'écran)"
        p.click('#onglets [data-onglet="markets"]')
        p.click("[data-cle=marche-ETH]")
        assert p.input_value("#choix-actif") == "ETH"
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_l_apercu_de_l_accueil_montre_les_cinq_cryptos_qui_ont_le_plus_bouge(chromium, pages):
    attendues = [a["symbole"] for a in sorted(DOC["actifs"], key=lambda a: -abs(a["var_24h"]))[:5]]
    with Ouverture(chromium, pages["simulation"], JOUR) as o:
        p = o.page
        lignes = p.locator("#principal .ligne-marche")
        assert [lignes.nth(i).get_attribute("data-cle") for i in range(lignes.count())] == ["marche-" + s for s in attendues]
        apercu = p.locator("section:has([data-cle=marches-tout])")
        assert "Les cryptos qui ont le plus bougé en 24 h. Prix du calcul du 17 déc. à 09:00, pas en direct." in apercu.inner_text()
        p.click("[data-cle=marches-tout]")
        assert o.onglet_courant() == "markets" and p.locator(".ligne-marche").count() == 20
        assert p.evaluate("document.activeElement.id") == "principal"
        p.click('#onglets [data-onglet="home"]')
        p.click(f"[data-cle=marche-{attendues[0]}]")
        assert o.onglet_courant() == "signals" and p.input_value("#choix-actif") == attendues[0], "une ligne de l'aperçu ouvre aussi ses signaux"
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_les_cryptos_qui_ont_une_proposition_le_disent(chromium, pages):
    with Ouverture(chromium, pages["deux"], JOUR_DEUX_PROPOSITIONS) as o:
        p = o.page
        assert "Proposition" in p.inner_text("[data-cle=marche-ADA]"), "ADA est la crypto qui a le plus bougé : elle est dans l'aperçu, avec sa pastille"
        _ouvrir_marches(o)
        avec = p.locator(".ligne-marche:has(.pastille)")
        assert sorted(avec.nth(i).get_attribute("data-cle") for i in range(avec.count())) == ["marche-ADA", "marche-SOL"]
        assert "Proposition" in p.inner_text("[data-cle=marche-SOL]")
    with Ouverture(chromium, pages["simulation"], JOUR) as o:
        _ouvrir_marches(o)
        assert o.page.locator(".ligne-marche .pastille").count() == 0, "aucune proposition au dernier calcul : aucune pastille"


def _rouge_ou_vert(rgb: str) -> bool:
    r, g, b = (int(x) for x in re.findall(r"\d+", rgb)[:3])
    return (r >= 150 and g <= 90 and b <= 90) or (g >= 120 and g >= r + 40 and g >= b + 40)


@navigateur_requis
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_le_sens_d_une_variation_n_est_jamais_dit_par_la_couleur_seule_ni_en_rouge_ou_vert(chromium, pages, theme):
    with Ouverture(chromium, pages["simulation"], JOUR, theme=theme) as o:
        p = o.page
        _ouvrir_marches(o)
        lu = p.evaluate("""() => {
            const jeton = (nom) => { const s = document.createElement('i'); s.style.color = getComputedStyle(document.documentElement).getPropertyValue(nom).trim();
              document.body.append(s); const c = getComputedStyle(s).color; s.remove(); return c; };
            const pastilles = [...document.querySelectorAll('.var')].map((v) => { const c = getComputedStyle(v); return { classe: v.className, texte: v.textContent, couleur: c.color, fond: c.backgroundColor }; });
            return { pastilles, haut: [jeton('--bleu-fonce'), jeton('--bleu-fond')], bas: [jeton('--orange-texte'), jeton('--orange-fond')], neutre: [jeton('--neutre-texte'), jeton('--neutre-fond')] }; }""")
        classes = {q["classe"].split()[-1] for q in lu["pastilles"]}
        assert {"haut", "bas"} <= classes, "la simulation a des hausses et des baisses"
        for q in lu["pastilles"]:
            sens = q["classe"].split()[-1]
            assert re.match(r"^[▲▼●]", q["texte"]), q
            assert sens == "neutre" or re.search(r"[+−]", q["texte"]), q
            assert (q["couleur"], q["fond"]) == tuple(lu[{"haut": "haut", "bas": "bas", "neutre": "neutre"}[sens]]), (sens, q, lu)
            assert not _rouge_ou_vert(q["couleur"]) and not _rouge_ou_vert(q["fond"]), q
            assert q["texte"].startswith({"haut": "▲", "bas": "▼", "neutre": "●"}[sens]), q


@navigateur_requis
def test_sans_donnees_de_variation_l_ecran_reste_honnete(chromium, pages):
    """Un instantané d'avant les variations : des « — » plutôt que des zéros inventés, et pas d'aperçu de marchés sur l'Accueil."""
    with Ouverture(chromium, pages["sans_variation"], JOUR) as o:
        p = o.page
        assert p.locator("[data-cle=marches-tout]").count() == 0 and p.locator("#principal .ligne-marche").count() == 0
        assert "Marchés" not in p.evaluate("[...document.querySelectorAll('#principal h2')].map((e) => e.textContent)")
        _ouvrir_marches(o)
        assert p.locator(".ligne-marche").count() == 20
        pastilles = p.locator(".ligne-marche .var").all_inner_texts()
        assert pastilles == ["—"] * 20
        assert all("variation sur 24 h indisponible" in (b.get_attribute("aria-label") or "") for b in p.locator(".ligne-marche").all())
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_en_retard_les_prix_restent_ceux_du_calcul_et_le_disent_avec_leur_date(chromium, pages):
    with Ouverture(chromium, pages["simulation"], JOUR, retard=3) as o:
        _ouvrir_marches(o)
        corps = o.page.inner_text("#principal")
        assert "Prix du calcul du 17 déc. à 09:00, pas en direct." in corps and "aujourd'hui" not in corps.lower()
        assert not o.erreurs, o.erreurs


@navigateur_requis
@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("largeur,hauteur", [(320, 640), (360, 740), (390, 844), (820, 1180), (1440, 900)])
def test_marches_ne_deborde_jamais_et_se_touche_du_doigt(chromium, pages, largeur, hauteur, theme):
    with Ouverture(chromium, pages["deux"], JOUR_DEUX_PROPOSITIONS, largeur, hauteur, theme) as o:
        _ouvrir_marches(o)
        p = o.page
        assert o.debord() <= 0, f"{largeur}px {theme}"
        hors_ecran = p.evaluate("""() => [...document.querySelectorAll('#principal *')].filter((e) => {
            const r = e.getBoundingClientRect(); return r.width > 0 && (r.right > window.innerWidth + 0.5 || r.left < -0.5); }).length""")
        assert hors_ecran == 0, f"{hors_ecran} éléments sortent de l'écran"
        coupes = p.evaluate("""() => [...document.querySelectorAll('.ligne-marche')].filter((l) => [...l.querySelectorAll('.gras, .prix-ligne, .var')].some((e) => e.scrollWidth > e.clientWidth + 1)).length""")
        assert coupes == 0, f"{coupes} lignes dont un texte est coupé"
        petits = p.evaluate("""() => [...document.querySelectorAll('#principal button')].map((b) => { const r = b.getBoundingClientRect();
            return [(b.textContent || '').trim().slice(0, 24), Math.round(r.width), Math.round(r.height)]; }).filter(([, l, h]) => l < 44 || h < 44)""")
        assert not petits, petits
        assert not o.erreurs, o.erreurs


@navigateur_requis
def test_les_cinq_onglets_s_ouvrent_chacun_avec_un_titre_et_sans_erreur(chromium, pages):
    attendus = {"home": "Bienvenue sur Wikitrade", "markets": "Marchés", "signals": "Signaux", "history": "Historique", "learn": None}
    with Ouverture(chromium, pages["simulation"], JOUR) as o:
        p = o.page
        for onglet, titre in attendus.items():
            p.click(f'#onglets [data-onglet="{onglet}"]')
            assert o.onglet_courant() == onglet
            assert p.locator("#principal h2").count() >= 1, onglet
            if titre:
                assert titre in p.inner_text("#principal"), onglet
            assert o.debord() <= 0, onglet
        assert not o.erreurs, o.erreurs
