"""Interface dans un vrai navigateur : lance `outils/essai_navigateur.py` sur la page autonome (ignoré si Playwright ou Chromium manque)."""
import subprocess
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "outils"))


def _navigateur_disponible() -> bool:
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            p.chromium.launch().close()
        return True
    except Exception:  # noqa: BLE001
        return False


@pytest.fixture(scope="module")
def pages(tmp_path_factory):
    import construire_page
    dossier = tmp_path_factory.mktemp("pages")
    donnees = RACINE / "web" / "donnees" / "instantane.json"
    autonome = dossier / "application.html"
    construire_page.construire(donnees, autonome)
    return autonome


def test_la_page_autonome_est_complete(pages):
    html = pages.read_text(encoding="utf-8")
    assert html.count('id="donnees-instantane"') == 1 and "<title>" in html and "manifest.webmanifest" not in html
    assert 'href="app.css"' not in html and 'src="js/' not in html  # tout est en ligne
    assert "</script><script" not in html.replace("</script>\n<script>", "")  # le JSON ne ferme pas la balise


def test_la_page_artefact_est_un_fragment_avec_ses_donnees_a_cote(tmp_path):
    import construire_page
    page, taille = construire_page.construire_artefact(RACINE / "web" / "donnees" / "instantane.json", tmp_path / "artefact")
    html = page.read_text(encoding="utf-8")
    assert html.startswith("<title>Appli Trading IA</title>") and "<!doctype" not in html.lower() and "<html" not in html and "<body" not in html
    assert 'name="claude:viewport-fit-sides"' in html and 'name="claude:search"' in html
    assert (tmp_path / "artefact" / "donnees" / "instantane.json").stat().st_size > 100_000 and taille < 400_000


@pytest.mark.skipif(not _navigateur_disponible(), reason="Playwright ou Chromium indisponible")
def test_parcours_complet_dans_un_navigateur(pages):
    r = subprocess.run([sys.executable, str(RACINE / "outils" / "essai_navigateur.py"), "--page", pages.as_uri()],
                       capture_output=True, text=True, timeout=280)
    echecs = [l for l in r.stdout.splitlines() if "✗" in l or "ÉCHECS" in l]
    assert r.returncode == 0, "\n".join(echecs) or r.stderr[-800:]
