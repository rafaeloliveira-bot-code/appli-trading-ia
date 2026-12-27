"""Nom, logo et icônes de Wikitrade : tout concorde, et l'ancien nom a disparu de l'interface."""
import json
import re
import struct
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
WEB = RACINE / "web"
sys.path.insert(0, str(RACINE / "outils"))


def _lire(chemin: str) -> str:
    return (WEB / chemin).read_text(encoding="utf-8")


def test_le_logo_de_l_en_tete_reprend_le_dessin_des_icones():
    import icones
    html = _lire("index.html")
    trace = re.search(r'<path class="logo-trait" d="([^"]+)"', html)
    point = re.search(r'<circle class="logo-point" cx="([\d.]+)" cy="([\d.]+)" r="([\d.]+)"', html)
    assert trace and point, "le logo doit être dans l'en-tête"
    assert trace.group(1) == icones.chemin_svg()
    assert (float(point.group(1)), float(point.group(2))) == icones.POINTS[-1] and float(point.group(3)) == icones.RAYON_POINT
    assert float(re.search(r"\.logo-trait \{[^}]*stroke-width: ([\d.]+)", _lire("app.css")).group(1)) == icones.LARGEUR_TRAIT
    assert 'class="logo"' in html and 'aria-hidden="true"' in html.split('class="logo"')[1].split(">")[0], "décor : caché des lecteurs d'écran"


def test_le_nom_est_wikitrade_partout():
    html = _lire("index.html")
    assert "<title>Wikitrade</title>" in html and "<h1>Wikitrade</h1>" in html
    assert 'name="apple-mobile-web-app-title" content="Wikitrade"' in html
    manifeste = json.loads(_lire("manifest.webmanifest"))
    assert manifeste["name"] == manifeste["short_name"] == "Wikitrade"
    sw = _lire("sw.js")
    assert 'd.titre || "Wikitrade"' in sw and 'const NOM = "wikitrade-' in sw, "nouveau nom de cache : les copies de l'ancien nom sont purgées"
    assert json.loads(_lire("donnees/instantane.json"))["meta"]["titre"] == "Wikitrade"


def test_l_ancien_nom_n_apparait_plus_dans_l_interface():
    for fichier in [p for p in WEB.rglob("*") if p.suffix in {".html", ".css", ".js", ".webmanifest", ".json"}]:
        texte = fichier.read_text(encoding="utf-8")
        assert "Appli Trading IA" not in texte and "Trading IA" not in texte, fichier.name


def test_les_couleurs_de_la_marque_sont_les_memes_en_clair_et_en_sombre():
    css = re.sub(r"/\*.*?\*/", "", _lire("app.css"), flags=re.S)
    assert css.count("--marque:") == 1 and css.count("--marque-point:") == 1, "définies une seule fois : le logo ne change pas de couleur"


def test_les_couleurs_du_navigateur_suivent_le_fond_de_l_application():
    html = _lire("index.html")
    css = re.sub(r"/\*.*?\*/", "", _lire("app.css"), flags=re.S)
    clair = re.search(r"--fond: (#[0-9A-Fa-f]{6})", css).group(1)
    sombre = re.search(r':root\[data-theme="dark"\] \{\s*--fond: (#[0-9A-Fa-f]{6})', css).group(1)
    assert f'content="{clair}" media="(prefers-color-scheme: light)"' in html
    assert f'content="{sombre}" media="(prefers-color-scheme: dark)"' in html
    assert json.loads(_lire("manifest.webmanifest"))["background_color"].upper() == clair.upper()


def test_les_icones_ont_la_bonne_forme():
    Image = pytest.importorskip("PIL.Image")
    dossier = WEB / "icones"
    iphone = Image.open(dossier / "apple-touch-icon.png")
    assert iphone.size == (180, 180) and iphone.mode == "RGB", "iPhone : carré plein, sans transparence (sinon les coins deviennent noirs)"
    maskable = Image.open(dossier / "icone-maskable-512.png").convert("RGBA")
    assert maskable.size == (512, 512) and maskable.getpixel((0, 0))[3] == 255 and maskable.getpixel((511, 511))[3] == 255
    for taille in (192, 512):
        icone = Image.open(dossier / f"icone-{taille}.png").convert("RGBA")
        assert icone.size == (taille, taille) and icone.getpixel((0, 0))[3] == 0, "coins arrondis : transparents"
        assert icone.getpixel((taille // 2, taille - 3))[3] == 255
    # le « W » est blanc au centre-bas et le fond est le bleu de la marque
    bleu = tuple(int(_lire("app.css").split("--marque: #")[1][i:i + 2], 16) for i in (0, 2, 4))
    assert maskable.getpixel((5, 256))[:3] == bleu
    assert maskable.getpixel((256, 256))[:3] != bleu or maskable.getpixel((256, 300))[:3] != bleu


def test_le_png_de_l_iphone_est_bien_un_png_rvb():
    donnees = (WEB / "icones" / "apple-touch-icon.png").read_bytes()
    assert donnees[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", donnees[16:24]) == (180, 180) and donnees[25] == 2
