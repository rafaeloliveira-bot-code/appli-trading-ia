"""Dessine les icônes de Wikitrade (PNG 192, 512, « maskable » et 180 pour l'écran d'accueil de l'iPhone) et les images de lancement de l'iPhone, avec Pillow.

Le logo est un « W » tracé comme une courbe de prix (creux de plus en plus hauts, dernier sommet le plus haut) avec un point orange
sur le dernier prix, blanc sur bleu. Dessin original : il ne reprend aucune marque existante.

    python outils/icones.py

Les mêmes points servent au logo de l'en-tête (`web/index.html`) : `chemin_svg()` donne le tracé, et un test vérifie qu'ils concordent.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

SORTIE = Path(__file__).resolve().parent.parent / "web" / "icones"
BLEU, BLANC, ORANGE = (11, 84, 230, 255), (255, 255, 255, 255), (255, 153, 64, 255)
# Le « W » dans un carré de 100 unités : (x, y), y vers le bas.
POINTS = [(20, 30), (34, 68), (49, 42), (63, 62), (79, 27)]
LARGEUR_TRAIT = 9.5
RAYON_POINT = 8.2
RAYON_COINS = 24  # coins arrondis du carré, en unités

# Images de lancement de l'iPhone : l'écran que le système montre avant que la page ne s'affiche. Fond uni et sans logo, car le logo se dessine
# ensuite dans la page (écran de bienvenue) : l'une pour le thème clair (bleu de la marque), l'autre pour le sombre (fond de l'application).
# Le système veut une image exactement à la taille de l'écran : une par modèle, ici l'iPhone 12, 13 et 14. Un autre modèle s'ajoute dans cette liste
# (largeur et hauteur en points, densité de pixels), puis dans `web/index.html`.
FOND_SOMBRE = (10, 12, 16)  # le --fond du thème sombre (web/app.css)
LANCEMENTS = [(390, 844, 3)]


def chemin_svg() -> str:
    """Tracé SVG du « W » : `M20 30L34 68L49 42L63 62L79 27`."""
    (x0, y0), *reste = POINTS
    return f"M{x0} {y0}" + "".join(f"L{x} {y}" for x, y in reste)


def dessiner(taille: int, plein: bool) -> Image.Image:
    """`plein` : le carré est rempli jusqu'aux bords (icônes « maskable » et iPhone, que le système arrondit lui-même) ;
    le dessin est alors réduit pour rester dans la zone sûre (le disque central, 80 % de la largeur)."""
    s = 4  # dessin ×4 puis réduction : bords lisses
    n = taille * s
    u = n / 100  # une unité du dessin
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if plein:
        d.rectangle([0, 0, n, n], fill=BLEU)
    else:
        d.rounded_rectangle([0, 0, n - 1, n - 1], radius=int(RAYON_COINS * u), fill=BLEU)
    echelle = 0.84 if plein else 1.0
    place = lambda x, y: (n / 2 + (x - 50) * u * echelle, n / 2 + (y - 50) * u * echelle)  # noqa: E731
    pts = [place(x, y) for x, y in POINTS]
    largeur = LARGEUR_TRAIT * u * echelle
    d.line(pts, fill=BLANC, width=int(largeur), joint="curve")
    for x, y in pts:  # bouts et sommets arrondis
        d.ellipse([x - largeur / 2, y - largeur / 2, x + largeur / 2, y + largeur / 2], fill=BLANC)
    x, y = pts[-1]
    r = RAYON_POINT * u * echelle
    d.ellipse([x - r, y - r, x + r, y + r], fill=ORANGE)
    return img.resize((taille, taille), Image.LANCZOS)


def lancement(largeur: int, hauteur: int, densite: int, sombre: bool) -> Image.Image:
    """Image de lancement : un fond uni, sans transparence (le système remplit de noir ce qui est transparent)."""
    return Image.new("RGB", (largeur * densite, hauteur * densite), FOND_SOMBRE if sombre else BLEU[:3])


def main() -> int:
    SORTIE.mkdir(parents=True, exist_ok=True)
    for taille in (192, 512):
        dessiner(taille, False).save(SORTIE / f"icone-{taille}.png")
    dessiner(512, True).save(SORTIE / "icone-maskable-512.png")
    # iPhone : carré plein et sans transparence (iOS arrondit les coins lui-même et remplit de noir ce qui est transparent)
    dessiner(180, True).convert("RGB").save(SORTIE / "apple-touch-icon.png")
    for largeur, hauteur, densite in LANCEMENTS:
        for sombre in (False, True):
            nom = f"lancement-{largeur}x{hauteur}-{'sombre' if sombre else 'clair'}.png"
            lancement(largeur, hauteur, densite, sombre).save(SORTIE / nom, optimize=True)
    print("icônes écrites dans", SORTIE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
