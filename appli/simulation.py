"""Simulation complète sur le marché fictif : du 1er janvier 2024 au dernier calcul possible.

    python -m appli.simulation --db donnees_simulation.db --json web/instantane.json

Le marché est fictif : il contient des tendances par construction. Un résultat positif ici ne prouve rien sur un marché réel.
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import date

from .donnees.fournisseurs import FournisseurFictif
from .donnees.marche_fictif import generer
from .instantane import construire, en_json
from .journal import Journal
from .moteur.propositions import instant_calcul
from .service import Application

PREMIER_JOUR = date(2024, 1, 1)


def lancer(chemin_bd: str = ":memory:", graine: int = 7, premier: date = PREMIER_JOUR, jusqua: date | None = None) -> Application:
    marche = generer(graine)
    app = Application(marche, FournisseurFictif(marche), Journal(chemin_bd))
    fin = marche.fin if jusqua is None else min(marche.fin, instant_calcul(jusqua))
    app.tick(fin, premier_jour=premier)
    return app


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=":memory:", help="fichier SQLite du journal (par défaut : en mémoire)")
    ap.add_argument("--json", default=None, help="écrit l'instantané JSON dans ce fichier")
    ap.add_argument("--graine", type=int, default=7)
    a = ap.parse_args(argv)
    if a.db != ":memory:" and os.path.exists(a.db):
        print(f"{a.db} existe déjà : le journal ne s'écrase pas. Choisissez un autre fichier.", file=sys.stderr)
        return 2
    app = lancer(a.db, a.graine)
    j = app.journal
    ok, n, _ = j.verifier()
    print(f"{len(j.calculs)} calculs · {len(j.propositions)} propositions · {len(j.clos)} trades terminés · journal {'intact' if ok else 'ALTÉRÉ'} ({n} lignes)")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            f.write(en_json(construire(app)))
        print("instantané écrit :", a.json, f"({os.path.getsize(a.json) // 1024} Ko)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
