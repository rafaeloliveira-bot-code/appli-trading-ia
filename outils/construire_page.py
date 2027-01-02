"""Assemble la page autonome `dist/application.html` : feuille de style, JavaScript et instantané JSON en ligne, sans lien relatif.

    python outils/construire_page.py [--instantane web/donnees/instantane.json] [--sortie dist/application.html]

La page produite marche ouverte directement (file://) ou publiée comme page unique : elle n'a besoin ni du serveur ni d'aucun autre fichier.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
WEB = RACINE / "web"
MOTIF_SCRIPT = re.compile(r'<script defer src="(js/[^"]+)"></script>\n?')
LIENS_LANCEMENT = re.compile(r'<link rel="apple-touch-startup-image"[^>]*>\n?')  # images de lancement de l'iPhone : inutiles dans une page unique
LIENS_RELATIFS = (
    '<link rel="manifest" href="manifest.webmanifest">\n',
    '<link rel="icon" href="icones/icone-192.png" type="image/png">\n',
    '<link rel="apple-touch-icon" href="icones/apple-touch-icon.png">\n',
)


def construire(instantane: Path, sortie: Path) -> int:
    """Écrit la page autonome et renvoie sa taille en octets."""
    html = (WEB / "index.html").read_text(encoding="utf-8")
    css = (WEB / "app.css").read_text(encoding="utf-8")
    scripts = MOTIF_SCRIPT.findall(html)
    if not scripts:
        raise SystemExit("aucun script trouvé dans web/index.html")
    js = "\n".join((WEB / s).read_text(encoding="utf-8") for s in scripts)
    if "</script" in js.lower():
        raise SystemExit("le JavaScript contient « </script » : à échapper avant d'être mis en ligne")
    donnees = json.dumps(json.loads(instantane.read_text(encoding="utf-8")), ensure_ascii=False, separators=(",", ":"))
    # « < » en \u003c : ni « </script> » ni « <!-- » ne peuvent casser la page ; \u2028/\u2029 restent lisibles par tous les moteurs
    donnees = donnees.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")

    html = MOTIF_SCRIPT.sub("", html)
    if '<link rel="stylesheet" href="app.css">' not in html:
        raise SystemExit("lien vers app.css introuvable dans web/index.html")
    html = html.replace('<link rel="stylesheet" href="app.css">', "<style>\n" + css + "\n</style>")
    for lien in LIENS_RELATIFS:
        html = html.replace(lien, "")
    html = LIENS_LANCEMENT.sub("", html)
    bloc = ('<script type="application/json" id="donnees-instantane">' + donnees + "</script>\n<script>\n" + js + "\n</script>\n")
    html = html.replace("</body>", bloc + "</body>")
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_text(html, encoding="utf-8")
    return len(html.encode("utf-8"))


META_RECHERCHE = (
    "Application de propositions de trades sur cryptomonnaies, présentée avec des données fictives. "
    "L'accueil donne le résultat du jour (une proposition avec entrée, stop et niveau de preuve, ou « Aucun trade » et ses raisons) et un aperçu des cryptos qui ont le plus bougé. "
    "Les autres onglets listent les 20 cryptos suivies, les dix signaux, l'historique par mois avec un bilan en R net de frais, et deux outils pour comprendre le risque. "
    "Un écran de bienvenue avec le seul logo, cinq onglets sur téléphone, trois colonnes sur grand écran, thèmes clair et sombre."
)
def construire_artefact(instantane: Path, dossier: Path) -> tuple[Path, int]:
    """Version à publier comme page unique : un fragment (la plateforme ajoute <html>, <head> et <body>) et le JSON à côté.

    Écrit `dossier/index.html` et `dossier/donnees/instantane.json` ; la page charge ses données par `fetch` relatif.
    """
    html = (WEB / "index.html").read_text(encoding="utf-8")
    css = (WEB / "app.css").read_text(encoding="utf-8")
    scripts = MOTIF_SCRIPT.findall(html)
    js = "\n".join((WEB / s).read_text(encoding="utf-8") for s in scripts)
    if "</script" in js.lower() or "</style" in css.lower():
        raise SystemExit("le CSS ou le JavaScript contient une balise fermante à échapper")
    police = re.search(r'<link rel="stylesheet" href="https://fonts\.googleapis\.com[^>]*>', html)
    if not police:
        raise SystemExit("lien Google Fonts introuvable dans web/index.html")
    corps = html[html.index("<body>") + len("<body>"):]
    corps = MOTIF_SCRIPT.sub("", corps).replace("</body>", "").replace("</html>", "").strip()
    fragment = (
        "<title>Wikitrade</title>\n"
        '<meta name="claude:viewport-fit-sides" content="cover">\n'
        f'<meta name="claude:search" content="{META_RECHERCHE}">\n'
        '<meta name="ati-source" content="statique">\n<meta name="ati-sw" content="non">\n'
        f"{police.group(0)}\n<style>\n{css}\n</style>\n{corps}\n<script>\n{js}\n</script>\n"
    )
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "donnees").mkdir(exist_ok=True)
    page = dossier / "index.html"
    page.write_text(fragment, encoding="utf-8")
    donnees = json.dumps(json.loads(instantane.read_text(encoding="utf-8")), ensure_ascii=False, separators=(",", ":"))
    (dossier / "donnees" / "instantane.json").write_text(donnees, encoding="utf-8")
    return page, len(fragment.encode("utf-8"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--instantane", type=Path, default=WEB / "donnees" / "instantane.json")
    ap.add_argument("--sortie", type=Path, default=RACINE / "dist" / "application.html")
    ap.add_argument("--artefact", type=Path, default=None, help="dossier : écrit aussi la version à publier (fragment + données à côté)")
    a = ap.parse_args(argv)
    if a.artefact:
        page, taille_a = construire_artefact(a.instantane, a.artefact)
        print(f"{page} : {taille_a // 1024} Ko (+ donnees/instantane.json)")
    taille = construire(a.instantane, a.sortie)
    print(f"{a.sortie} : {taille // 1024} Ko")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
