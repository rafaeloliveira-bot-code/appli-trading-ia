"""Site à mettre en ligne : fichiers statiques complets, chemins relatifs, en-têtes de l'hébergeur, essai dans un navigateur.

Un petit serveur de test joue le rôle de l'hébergeur : il sert le dossier tel quel, avec les en-têtes lus dans `_headers` (comme Netlify
ou Cloudflare) et sans jamais servir `_headers` lui-même.
"""
import functools
import shutil
import subprocess
import sys
import threading
import zipfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(RACINE / "outils"))
DONNEES = RACINE / "web" / "donnees" / "instantane.json"


@functools.lru_cache(maxsize=1)
def _navigateur_disponible() -> bool:
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            p.chromium.launch().close()
        return True
    except Exception:  # noqa: BLE001
        return False


def lire_entetes(dossier: Path) -> dict[str, str]:
    """Lit `_headers` comme un hébergeur : un bloc « /* » suivi de lignes « Nom: valeur »."""
    entetes = {}
    for ligne in (dossier / "_headers").read_text(encoding="utf-8").splitlines():
        if ligne.startswith("  ") and ":" in ligne:
            nom, valeur = ligne.strip().split(":", 1)
            entetes[nom.strip()] = valeur.strip()
    return entetes


class Hebergeur:
    """Sert `dossier` sur 127.0.0.1, à la racine ou sous un préfixe (comme une page de dépôt), avec les en-têtes de `_headers`."""

    def __init__(self, dossier: Path, prefixe: str = ""):
        self.dossier, self.prefixe = dossier, prefixe

    def __enter__(self) -> str:
        entetes, prefixe = lire_entetes(self.dossier), self.prefixe

        class Gestionnaire(SimpleHTTPRequestHandler):
            extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".webmanifest": "application/manifest+json",
                              ".json": "application/json", ".js": "text/javascript", ".png": "image/png"}

            def translate_path(self, path):
                chemin = path.split("?", 1)[0].split("#", 1)[0]
                if prefixe:
                    if chemin != prefixe and not chemin.startswith(prefixe + "/"):
                        return str(Path(self.directory) / "__absent__")
                    chemin = chemin[len(prefixe):] or "/"
                if Path(chemin).name == "_headers":  # fichier de configuration : jamais servi
                    return str(Path(self.directory) / "__absent__")
                return super().translate_path(chemin)

            def end_headers(self):
                for nom, valeur in entetes.items():
                    self.send_header(nom, valeur)
                super().end_headers()

            def log_message(self, *args):
                pass

        self.serveur = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Gestionnaire, directory=str(self.dossier)))
        threading.Thread(target=self.serveur.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{self.serveur.server_address[1]}{prefixe}/"

    def __exit__(self, *exc):
        self.serveur.shutdown()
        self.serveur.server_close()


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    import preparer_hebergement
    dossier = tmp_path_factory.mktemp("hebergement") / "site"
    preparer_hebergement.preparer(DONNEES, dossier)
    return dossier


def test_le_site_est_complet_et_relatif(site):
    import preparer_hebergement
    assert preparer_hebergement.verifier_site(site) == []
    for f in ("index.html", "app.css", "sw.js", "manifest.webmanifest", "_headers", "donnees/instantane.json", "icones/apple-touch-icon.png"):
        assert (site / f).is_file(), f
    html = (site / "index.html").read_text(encoding="utf-8")
    assert html.count('name="ati-source" content="statique"') == 1 and 'name="ati-sw"' not in html


def test_les_en_tetes_sont_ceux_du_serveur_de_l_application(site):
    from appli.serveur import CSP, EN_TETES
    lus = lire_entetes(site)
    assert lus == EN_TETES and lus["Content-Security-Policy"] == CSP


def test_l_icone_de_l_iphone_est_un_carre_plein(site):
    import preparer_hebergement
    assert preparer_hebergement._png(site / "icones" / "apple-touch-icon.png") == (180, 180, 2)  # 2 : rouge, vert, bleu, sans transparence


def test_le_verificateur_repere_un_site_abime(site, tmp_path):
    import preparer_hebergement
    copie = tmp_path / "copie"
    shutil.copytree(site, copie)
    page = copie / "index.html"
    page.write_text(page.read_text(encoding="utf-8").replace('href="app.css"', 'href="/app.css"'), encoding="utf-8")
    (copie / "js" / "feuilles.js").unlink()
    (copie / "icones" / "apple-touch-icon.png").unlink()
    problemes = "\n".join(preparer_hebergement.verifier_site(copie))
    assert "/app.css" in problemes and "feuilles.js" in problemes and "apple-touch-icon" in problemes


def test_sans_instantane_l_outil_s_arrete_clairement(tmp_path):
    import preparer_hebergement
    with pytest.raises(SystemExit, match="instantané introuvable"):
        preparer_hebergement.preparer(tmp_path / "absent.json", tmp_path / "site")


def test_le_zip_a_index_html_a_la_racine(site, tmp_path):
    import preparer_hebergement
    archive = tmp_path / "site.zip"
    assert preparer_hebergement.zipper(site, archive) == archive.stat().st_size
    with zipfile.ZipFile(archive) as z:
        noms = z.namelist()
        assert z.testzip() is None
        assert {"index.html", "_headers", "sw.js", "donnees/instantane.json"} <= set(noms)
        assert not [n for n in noms if n.startswith("/") or ".." in n or n.endswith(("/", ".db", ".pem", ".py")) or "__pycache__" in n]


def test_la_page_autonome_ne_garde_aucun_lien_vers_les_icones(tmp_path):
    import construire_page
    page = tmp_path / "application.html"
    construire_page.construire(DONNEES, page)
    assert "icones/" not in page.read_text(encoding="utf-8")  # ni lien relatif cassé, ni icône manquante hors du dossier web


@pytest.mark.skipif(not _navigateur_disponible(), reason="Playwright ou Chromium indisponible")
@pytest.mark.parametrize("prefixe", ["", "/depot/mon-site"])
def test_le_site_s_ouvre_comme_chez_un_hebergeur(site, prefixe):
    from playwright.sync_api import sync_playwright
    from appli.serveur import CSP
    with Hebergeur(site, prefixe) as base, sync_playwright() as p:
        iphone = dict(p.devices["iPhone 14"])
        iphone.pop("default_browser_type", None)
        navigateur = p.chromium.launch()
        page = navigateur.new_context(**iphone, locale="fr-FR").new_page()
        requetes, erreurs = [], []
        page.on("request", lambda r: requetes.append(r.url))
        page.on("pageerror", lambda e: erreurs.append(str(e)))
        page.on("console", lambda m: erreurs.append(m.text) if m.type == "error" and "fonts.g" not in m.text and "ERR_" not in m.text else None)
        reponse = page.goto(base)
        page.wait_for_selector("#app:not([hidden])", timeout=15000)
        assert reponse.headers["content-security-policy"] == CSP and reponse.headers["x-content-type-options"] == "nosniff"
        assert page.evaluate("App.mode") == "statique"
        assert not [u for u in requetes if "/api/" in u], "le site statique ne doit interroger aucun serveur"
        assert page.evaluate("Promise.race([navigator.serviceWorker.ready.then(r => !!r.active), new Promise(r => setTimeout(() => r(false), 8000))])")
        manifeste = page.evaluate("fetch(document.querySelector('link[rel=manifest]').href).then(r => r.json())")
        assert manifeste["display"] == "standalone" and manifeste["name"] == "Appli Trading IA"
        for src in [i["src"] for i in manifeste["icons"]] + ["icones/apple-touch-icon.png"]:
            assert page.evaluate("(u) => fetch(new URL(u, document.baseURI)).then(r => r.status)", src) == 200, src
        assert page.eval_on_selector_all("#onglets [data-onglet]", "els => els.length") == 4
        assert not erreurs, erreurs
        # après le contrôle des erreurs : ce 404 voulu est lui-même signalé par le navigateur dans la console
        assert page.evaluate("fetch('_headers').then(r => r.status)") == 404, "le fichier de configuration ne doit pas être servi"
        navigateur.close()


@pytest.mark.skipif(not _navigateur_disponible(), reason="Playwright ou Chromium indisponible")
def test_parcours_complet_sur_le_site_heberge(site):
    with Hebergeur(site) as base:
        r = subprocess.run([sys.executable, str(RACINE / "outils" / "essai_navigateur.py"), "--page", base],
                           capture_output=True, text=True, timeout=280)
    echecs = [l for l in r.stdout.splitlines() if "✗" in l or "ÉCHECS" in l]
    assert r.returncode == 0, "\n".join(echecs) or r.stderr[-800:]


def test_la_preparation_de_la_page_n_a_besoin_que_de_numpy_pandas_scipy(tmp_path):
    """Sur GitHub, seuls numpy, pandas et scipy sont installés : préparer la page ne doit pas demander le serveur (starlette…).

    Le 23 décembre 2026, la première mise en ligne a échoué là-dessus : « No module named 'starlette' ».
    """
    code = (
        "import sys, importlib.abc\n"
        "from pathlib import Path\n"
        "ABSENTS = {'cryptography', 'starlette', 'uvicorn', 'yaml', 'playwright', 'PIL', 'httpx', 'anyio', 'pywebpush'}\n"
        "class Bloqueur(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, nom, chemin, cible=None):\n"
        "        if nom.split('.')[0] in ABSENTS:\n"
        "            raise ImportError('module absent sur GitHub : ' + nom)\n"
        "sys.meta_path.insert(0, Bloqueur())\n"
        "sys.dont_write_bytecode = True\n"
        "sys.path[:0] = [sys.argv[1], sys.argv[1] + '/outils']\n"
        "import preparer_hebergement\n"
        "preparer_hebergement.preparer(Path(sys.argv[2]), Path(sys.argv[3]))\n"
    )
    sortie = tmp_path / "site"
    r = subprocess.run([sys.executable, "-I", "-c", code, str(RACINE), str(DONNEES), str(sortie)],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-900:]
    assert (sortie / "index.html").exists() and (sortie / "_headers").exists()
