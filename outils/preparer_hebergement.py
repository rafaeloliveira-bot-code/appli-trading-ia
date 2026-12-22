"""Prépare le site à mettre en ligne : le dossier `dist/site/` (fichiers statiques) et son zip `dist/site_a_mettre_en_ligne.zip`.

    python outils/preparer_hebergement.py [--instantane web/donnees/instantane.json] [--sortie dist/site] [--zip dist/site_a_mettre_en_ligne.zip]

Le site n'a pas besoin de serveur : il lit `donnees/instantane.json` (mode « statique »), garde l'interface en cache pour s'ouvrir sans
réseau et peut être ajouté à l'écran d'accueil d'un iPhone. Les données sont celles de la simulation : un instantané figé, rien ne se met
à jour tout seul. Il suffit de glisser le zip (ou le dossier) sur un hébergeur de pages statiques : voir docs/hebergement.md.

Le fichier `_headers` reprend les en-têtes de sécurité du serveur de l'application (Netlify et Cloudflare le lisent ; les autres l'ignorent).
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import struct
import sys
import zipfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
WEB = RACINE / "web"
EXTENSIONS = {".html", ".css", ".js", ".webmanifest", ".png", ".svg"}  # le .json des données est écrit à part
ANCRE = '<link rel="manifest" href="manifest.webmanifest">'
MARQUE_STATIQUE = '<meta name="ati-source" content="statique">'
HOTES_AUTORISES = ("https://fonts.googleapis.com", "https://fonts.gstatic.com")
CLES_INSTANTANE = {"meta", "catalogue", "trades", "jours"}
ICONE_IPHONE = "icones/apple-touch-icon.png"


def en_tetes_hebergeur() -> str:
    """Contenu de `_headers` : les mêmes en-têtes que le serveur de l'application, pour tous les chemins."""
    from appli.serveur import EN_TETES
    return "\n".join(["/*"] + [f"  {nom}: {valeur}" for nom, valeur in EN_TETES.items()]) + "\n"


def preparer(instantane: Path, sortie: Path) -> list[str]:
    """Écrit le site dans `sortie` (vidé d'abord) et renvoie les chemins relatifs des fichiers écrits."""
    if not instantane.is_file():
        raise SystemExit(f"instantané introuvable : {instantane}\n  python -m appli.simulation --json {instantane}")
    if sortie.exists():
        shutil.rmtree(sortie)
    sortie.mkdir(parents=True)
    for source in sorted(WEB.rglob("*")):
        rel = source.relative_to(WEB)
        if not source.is_file() or source.suffix not in EXTENSIONS or rel.parts[0] == "donnees":
            continue
        cible = sortie / rel
        cible.parent.mkdir(parents=True, exist_ok=True)
        if rel.as_posix() == "index.html":
            html = source.read_text(encoding="utf-8")
            if html.count(ANCRE) != 1:
                raise SystemExit("web/index.html : lien du manifeste introuvable (ou en double)")
            # pas de serveur à interroger d'abord : la page lit directement donnees/instantane.json
            cible.write_text(html.replace(ANCRE, MARQUE_STATIQUE + "\n" + ANCRE), encoding="utf-8")
        else:
            shutil.copyfile(source, cible)
    (sortie / "donnees").mkdir(exist_ok=True)
    donnees = json.dumps(json.loads(instantane.read_text(encoding="utf-8")), ensure_ascii=False, separators=(",", ":"))
    (sortie / "donnees" / "instantane.json").write_text(donnees, encoding="utf-8")
    (sortie / "_headers").write_text(en_tetes_hebergeur(), encoding="utf-8")
    return sorted(p.relative_to(sortie).as_posix() for p in sortie.rglob("*") if p.is_file())


def _png(chemin: Path) -> tuple[int, int, int]:
    """(largeur, hauteur, type de couleur) lus dans l'en-tête PNG ; le type 2 est « rouge, vert, bleu » : aucune transparence."""
    d = chemin.read_bytes()[:26]
    if d[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{chemin.name} n'est pas un PNG")
    largeur, hauteur = struct.unpack(">II", d[16:24])
    return largeur, hauteur, d[25]


def verifier_site(dossier: Path) -> list[str]:
    """Contrôle que le site tient debout tout seul : renvoie la liste des problèmes (vide si tout va bien)."""
    p: list[str] = []
    page = dossier / "index.html"
    if not page.is_file():
        return ["index.html absent"]
    html = page.read_text(encoding="utf-8")
    for ref in re.findall(r'(?:href|src)="([^"]+)"', html):
        if ref.startswith(HOTES_AUTORISES):
            continue
        if ref.startswith(("/", "http:", "https:", "//", "data:")):
            p.append(f"index.html : référence qui n'est pas relative « {ref} »")
        elif not (dossier / ref).is_file():
            p.append(f"index.html : fichier absent « {ref} »")
    if html.count(MARQUE_STATIQUE) != 1:
        p.append("index.html : la marque « statique » doit figurer une fois")
    if 'name="ati-sw"' in html:
        p.append("index.html : le service worker ne doit pas être désactivé")
    for balise in ('name="apple-mobile-web-app-capable"', 'name="apple-mobile-web-app-title"', 'name="mobile-web-app-capable"'):
        if balise not in html:
            p.append(f"index.html : méta iPhone manquante ({balise})")

    try:
        manifeste = json.loads((dossier / "manifest.webmanifest").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        manifeste = {}
        p.append(f"manifest.webmanifest illisible : {e}")
    for cle in ("start_url", "scope"):
        v = manifeste.get(cle, "")
        if v.startswith("/") or "://" in v:
            p.append(f"manifest.webmanifest : {cle} « {v} » n'est pas relatif")
    if manifeste.get("display") != "standalone":
        p.append("manifest.webmanifest : display doit valoir « standalone »")
    for icone in manifeste.get("icons", []):
        f = dossier / icone["src"]
        if not f.is_file():
            p.append(f"manifest.webmanifest : icône absente « {icone['src']} »")
        elif icone.get("sizes", "").split("x")[0].isdigit():
            l, h, _ = _png(f)
            if f"{l}x{h}" != icone["sizes"]:
                p.append(f"manifest.webmanifest : « {icone['src']} » fait {l}x{h}, pas {icone['sizes']}")

    apple = dossier / ICONE_IPHONE
    if not apple.is_file():
        p.append(f"{ICONE_IPHONE} absent")
    else:
        l, h, couleur = _png(apple)
        if (l, h) != (180, 180) or couleur != 2:
            p.append(f"{ICONE_IPHONE} doit faire 180x180 sans transparence (trouvé {l}x{h}, type {couleur})")
        if f'href="{ICONE_IPHONE}"' not in html:
            p.append(f"index.html : le lien apple-touch-icon doit viser {ICONE_IPHONE}")

    try:  # tout ce que le service worker met en cache doit exister, sinon son installation échoue
        sw = (dossier / "sw.js").read_text(encoding="utf-8")
        liste = re.search(r"const FICHIERS = \[(.*?)\];", sw, re.S)
        if not liste:
            p.append("sw.js : liste FICHIERS introuvable")
        else:
            for ref in re.findall(r'"([^"]+)"', liste.group(1)):
                if not (dossier / ("index.html" if ref == "./" else ref)).is_file():
                    p.append(f"sw.js : « {ref} » n'existe pas dans le site")
    except OSError:
        p.append("sw.js absent")

    try:
        d = json.loads((dossier / "donnees" / "instantane.json").read_text(encoding="utf-8"))
        if not CLES_INSTANTANE <= set(d):
            p.append("donnees/instantane.json : il manque " + ", ".join(sorted(CLES_INSTANTANE - set(d))))
    except (OSError, ValueError) as e:
        p.append(f"donnees/instantane.json illisible : {e}")

    try:
        entetes = (dossier / "_headers").read_text(encoding="utf-8")
        if not entetes.startswith("/*\n") or "Content-Security-Policy:" not in entetes:
            p.append("_headers : en-têtes de sécurité manquants")
    except OSError:
        p.append("_headers absent")
    return p


def zipper(dossier: Path, archive: Path) -> int:
    """Zip dont la racine contient directement `index.html` ; renvoie sa taille."""
    archive.parent.mkdir(parents=True, exist_ok=True)
    archive.unlink(missing_ok=True)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(p for p in dossier.rglob("*") if p.is_file()):
            z.write(f, f.relative_to(dossier).as_posix())
    return archive.stat().st_size


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--instantane", type=Path, default=WEB / "donnees" / "instantane.json")
    ap.add_argument("--sortie", type=Path, default=RACINE / "dist" / "site")
    ap.add_argument("--zip", type=Path, default=RACINE / "dist" / "site_a_mettre_en_ligne.zip")
    a = ap.parse_args(argv)
    fichiers = preparer(a.instantane, a.sortie)
    problemes = verifier_site(a.sortie)
    if problemes:
        print("Le site n'est pas prêt :", *problemes, sep="\n  - ")
        return 1
    taille = zipper(a.sortie, a.zip)
    print(f"{a.sortie} : {len(fichiers)} fichiers, {sum((a.sortie / f).stat().st_size for f in fichiers) // 1024} Ko")
    print(f"{a.zip} : {taille // 1024} Ko (index.html à la racine du zip)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
