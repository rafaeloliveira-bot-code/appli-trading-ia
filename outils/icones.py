"""Dessine les icônes de l'application (PNG 192, 512, « maskable » et 180 pour l'écran d'accueil de l'iPhone) avec Pillow : bougies, entrée en trait plein, stop en pointillé.

    python outils/icones.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

SORTIE = Path(__file__).resolve().parent.parent / "web" / "icones"
FOND, BLEU, ORANGE, CLAIR = (19, 32, 51, 255), (111, 179, 240, 255), (240, 138, 60, 255), (232, 237, 244, 255)


def dessiner(taille: int, maskable: bool) -> Image.Image:
    """Les icônes « maskable » remplissent tout le carré ; le dessin reste dans la zone sûre (60 % du centre)."""
    s = 4  # dessin ×4 puis réduction : bords lisses
    n = taille * s
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if maskable:
        d.rectangle([0, 0, n, n], fill=FOND)
    else:
        d.rounded_rectangle([0, 0, n - 1, n - 1], radius=int(n * 0.22), fill=FOND)
    marge = n * (0.22 if maskable else 0.16)
    x0, x1, y0, y1 = marge, n - marge, marge, n - marge
    largeur, hauteur = x1 - x0, y1 - y0
    y_entree, y_stop = y0 + hauteur * 0.38, y0 + hauteur * 0.72
    d.line([x0, y_entree, x1, y_entree], fill=BLEU, width=int(n * 0.025))
    pas = int(n * 0.05)
    x = x0
    while x < x1:  # pointillé du stop
        d.line([x, y_stop, min(x + pas, x1), y_stop], fill=ORANGE, width=int(n * 0.025))
        x += pas * 2
    # cinq bougies : (position, haut, bas, corps haut, corps bas, creuse ?)
    bougies = [(0.08, 0.30, 0.78, 0.40, 0.66, False), (0.28, 0.20, 0.62, 0.28, 0.54, True), (0.48, 0.28, 0.70, 0.38, 0.62, False),
               (0.68, 0.10, 0.52, 0.16, 0.44, True), (0.88, 0.05, 0.40, 0.10, 0.34, True)]
    w = largeur * 0.10
    for p, haut, bas, ch, cb, creuse in bougies:
        cx = x0 + largeur * p
        d.line([cx, y0 + hauteur * haut, cx, y0 + hauteur * bas], fill=CLAIR, width=int(n * 0.014))
        boite = [cx - w / 2, y0 + hauteur * ch, cx + w / 2, y0 + hauteur * cb]
        if creuse:
            d.rectangle(boite, fill=FOND, outline=CLAIR, width=int(n * 0.014))
        else:
            d.rectangle(boite, fill=CLAIR)
    return img.resize((taille, taille), Image.LANCZOS)


def main() -> int:
    SORTIE.mkdir(parents=True, exist_ok=True)
    for taille in (192, 512):
        dessiner(taille, False).save(SORTIE / f"icone-{taille}.png")
    dessiner(512, True).save(SORTIE / "icone-maskable-512.png")
    # iPhone : carré plein et sans transparence (iOS arrondit les coins lui-même et remplit de noir ce qui est transparent)
    dessiner(180, True).convert("RGB").save(SORTIE / "apple-touch-icon.png")
    print("icônes écrites dans", SORTIE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
