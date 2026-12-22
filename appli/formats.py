"""Mise en forme des prix, des résultats en R et des dates, comme dans la maquette (français, heure de Paris)."""
from __future__ import annotations

from datetime import datetime

from .config import FUSEAU

MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
FIN_ESPACE = "\u202f"  # espace fine insécable, séparateur de milliers de toLocaleString("fr-FR")


def fmt_nombre(v: float, decimales: int = 0) -> str:
    s = f"{abs(v):,.{decimales}f}".replace(",", FIN_ESPACE).replace(".", ",")
    return ("−" if v < 0 else "") + s


def fmt_prix(v: float) -> str:
    """Comme `money` de la maquette : milliers sans décimale, 2 décimales dès 5 $, 3 dès 1 $, 4 sous 1 $."""
    if v >= 1000:
        return fmt_nombre(round(v), 0) + " $"
    d = 2 if v >= 5 else (3 if v >= 1 else 4)
    return f"{v:.{d}f}".replace(".", ",") + " $"


def fmt_r(v: float, unite: str = "R") -> str:
    signe = "+" if v > 0 else ("−" if v < 0 else "")
    # évite « −0,00 » : un résultat arrondi à zéro s'écrit sans signe
    if round(abs(v), 2) == 0:
        signe = ""
    return f"{signe}{abs(v):.2f}".replace(".", ",") + f" {unite}"


def fmt_pct(v: float, decimales: int = 0) -> str:
    return f"{v * 100:.{decimales}f}".replace(".", ",") + " %"


def local(instant: datetime) -> datetime:
    return instant.astimezone(FUSEAU)


def fmt_jour(instant: datetime) -> str:
    d = local(instant)
    return ("1er" if d.day == 1 else str(d.day)) + " " + MOIS[d.month - 1]


def fmt_heure(instant: datetime) -> str:
    d = local(instant)
    return f"{d.hour:02d}:{d.minute:02d}"


def fmt_jour_heure(instant: datetime) -> str:
    return f"{fmt_jour(instant)} {fmt_heure(instant)}"
