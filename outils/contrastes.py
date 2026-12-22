"""Vérifie les contrastes des couleurs de `web/app.css` (clair et sombre) : texte ≥ 4,5:1, traits et contours utiles ≥ 3:1.

    python outils/contrastes.py          # affiche le tableau, code de sortie 1 s'il y a un échec

Les paires listées sont celles que l'interface utilise réellement (texte sur carte, sur fond, sur zones du graphique, etc.).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

CSS = Path(__file__).resolve().parent.parent / "web" / "app.css"

# (premier plan, arrière-plan, minimum, usage)
PAIRES = [
    ("texte", "fond", 4.5, "texte courant sur le fond"),
    ("texte", "carte", 4.5, "texte courant sur une carte"),
    ("texte2", "carte", 4.5, "texte secondaire sur une carte"),
    ("texte2", "fond", 4.5, "texte secondaire sur le fond"),
    ("discret", "carte", 4.5, "petit texte sur une carte"),
    ("discret", "fond", 4.5, "petit texte sur le fond"),
    ("bleu", "carte", 4.5, "liens et boutons bleus sur une carte"),
    ("bleu", "fond", 4.5, "liens bleus sur le fond"),
    ("bleu-fonce", "bleu-fond", 4.5, "onglet ou puce sélectionnés, carte d'information"),
    ("texte", "bleu-fond", 4.5, "texte sur fond bleu clair"),
    ("sur-bleu", "bleu", 4.5, "texte des boutons bleus"),
    ("orange", "carte", 4.5, "chiffres orange (pertes) sur une carte"),
    ("orange-texte", "orange-fond", 4.5, "carte d'attention"),
    ("sur-orange", "orange-trait", 4.5, "pastille de nombre sur la cloche"),
    ("texte2", "zone-gain", 4.5, "noms de zones : gain"),
    ("texte2", "zone-perte", 4.5, "noms de zones : perte possible"),
    ("texte", "zone-stop", 4.5, "noms de zones : sous le stop"),
    ("bleu", "carte", 4.5, "étiquette « Entrée » du graphique"),
    ("orange", "carte", 4.5, "étiquette « Stop » du graphique"),
    ("bord-fort", "carte", 3.0, "contour des champs, puces et boutons"),
    ("bord-fort", "fond", 3.0, "contour des champs sur le fond"),
    ("bleu", "zone-gain", 3.0, "ligne d'entrée sur la zone de gain"),
    ("bleu", "carte", 3.0, "ligne d'entrée sur une carte"),
    ("orange-trait", "carte", 3.0, "ligne de stop sur une carte"),
    ("orange-trait", "zone-perte", 3.0, "ligne de stop sur la zone de perte"),
    ("texte", "zone-perte", 3.0, "bougies sur la zone de perte"),
    ("texte", "zone-gain", 3.0, "bougies sur la zone de gain"),
    ("discret", "zone-gain", 3.0, "repères sur la zone de gain"),
]


def _luminance(hexa: str) -> float:
    r, g, b = (int(hexa[i:i + 2], 16) / 255 for i in (1, 3, 5))
    lin = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contraste(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _bloc(css: str, debut: str) -> str:
    """Contenu de l'accolade qui suit `debut` (sans accolades imbriquées)."""
    i = css.index(debut)
    j = css.index("{", i) + 1
    return css[j:css.index("}", j)]


def jetons(css: str | None = None) -> dict[str, dict[str, str]]:
    css = css if css is not None else CSS.read_text(encoding="utf-8")
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    lire = lambda bloc: dict(re.findall(r"--([\w-]+)\s*:\s*(#[0-9A-Fa-f]{6})\b", bloc))  # noqa: E731
    clair = lire(_bloc(css, ":root {"))
    sombre_media = lire(_bloc(css, ':root:not([data-theme="light"])'))
    sombre_attr = lire(_bloc(css, ':root[data-theme="dark"]'))
    return {"clair": clair, "sombre (système)": {**clair, **sombre_media}, "sombre (choisi)": {**clair, **sombre_attr}}


def verifier(css: str | None = None) -> list[tuple[str, str, str, float, float, str, bool]]:
    lignes = []
    for mode, j in jetons(css).items():
        for fg, bg, mini, usage in PAIRES:
            if fg not in j or bg not in j:
                lignes.append((mode, fg, bg, 0.0, mini, f"jeton absent : {usage}", False))
                continue
            r = contraste(j[fg], j[bg])
            lignes.append((mode, fg, bg, r, mini, usage, r >= mini))
    return lignes


def main() -> int:
    lignes = verifier()
    echecs = [x for x in lignes if not x[-1]]
    for mode, fg, bg, r, mini, usage, ok in lignes:
        if not ok:
            print(f"ÉCHEC {mode:17s} {fg:13s} sur {bg:12s} {r:5.2f} < {mini} · {usage}")
    print(f"{len(lignes) - len(echecs)}/{len(lignes)} paires conformes")
    return 1 if echecs else 0


if __name__ == "__main__":
    sys.exit(main())
