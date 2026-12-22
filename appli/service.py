"""Le moteur au complet : un marché, un fournisseur de mesures, un journal, et les gestes de tous les jours.

- `jour(d)` : le tour d'un jour. Le dimanche, le résumé de 08:00 ; chaque jour, le calcul de 09:00 (heure de Paris).
- `tick(maintenant)` : à appeler chaque heure (et au démarrage). Rattrape les calculs manqués, puis fait avancer les trades en cours.
Tout est écrit dans le journal ; ce module ne garde rien en mémoire qui ne puisse être retrouvé depuis lui.
"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from . import notifications as notif
from .config import DRAPEAUX, FUSEAU, REGLE, Drapeaux, RegleV1
from .donnees.fournisseurs import Fournisseur
from .donnees.marche import Marche
from .journal import Journal
from .moteur import bilan as bil
from .moteur import cycle
from .moteur import propositions as pr
from .moteur.contexte import Indicateurs


def instant_resume(jour_local: date) -> pd.Timestamp:
    """Dimanche, 08:00 à Paris."""
    return pd.Timestamp(jour_local.year, jour_local.month, jour_local.day, REGLE.heure_resume[0], REGLE.heure_resume[1], tz=FUSEAU).tz_convert("UTC")


class Application:
    def __init__(self, marche: Marche, fournisseur: Fournisseur, journal: Journal, *, mode: str = "simulation",
                 regle: RegleV1 = REGLE, drapeaux: Drapeaux = DRAPEAUX):
        self.marche, self.fournisseur, self.journal = marche, fournisseur, journal
        self.mode, self.regle, self.drapeaux = mode, regle, drapeaux
        self.version = regle.version
        self.ind = Indicateurs(marche, regle)

    # ------------------------------------------------------------------ messages
    def _ecrire(self, messages: list) -> list:
        return [m for m in messages if self.journal.message(m)]

    # ------------------------------------------------------------------ un jour
    def resume_du_dimanche(self, jour_local: date) -> dict | None:
        inst = instant_resume(jour_local)
        evts = cycle.avancer(self.journal, self.marche, None, inst, mode=self.mode, version=self.version, regle=self.regle)
        self._ecrire(notif.messages_evenements(evts, self.journal))
        m = notif.message_resume(self.journal, inst, self.mode, self.version)
        if m and self.journal.message(m):
            return m
        return None

    def jour(self, jour_local: date) -> dict:
        """Le tour d'un jour : résumé du dimanche à 08:00, puis calcul de 09:00. Refuse de refaire un calcul déjà noté."""
        inst = pr.instant_calcul(jour_local)
        if self.journal.calcul_existe(inst):
            raise ValueError(f"le calcul du {jour_local} est déjà enregistré")
        if jour_local.weekday() == 6:
            self.resume_du_dimanche(jour_local)
        res = cycle.executer_calcul(self.journal, self.marche, self.ind, self.fournisseur, inst, mode=self.mode, version=self.version,
                                    regle=self.regle, drapeaux=self.drapeaux)
        self._ecrire(notif.messages_evenements(res["evenements"], self.journal) + notif.messages_propositions(res))
        return res

    def dernier_jour_calcule(self) -> date | None:
        if not self.journal.calculs:
            return None
        return pd.Timestamp(self.journal.calculs[-1]["instant"]).tz_convert(FUSEAU).date()

    def rattraper(self, depuis: date, jusqua: date | None = None) -> int:
        """Fait les calculs de `depuis` à `jusqua` (inclus) pour lesquels les données existent. Renvoie le nombre de calculs faits."""
        fin = self.marche.fin
        d, n = depuis, 0
        while jusqua is None or d <= jusqua:
            inst = pr.instant_calcul(d)
            if inst > fin:
                break
            if not self.journal.calcul_existe(inst):
                self.jour(d)
                n += 1
            d += timedelta(days=1)
        return n

    def tick(self, maintenant, premier_jour: date | None = None) -> dict:
        """Rattrape les calculs manqués jusqu'à `maintenant`, puis fait avancer les trades en cours, bougie par bougie."""
        maintenant = min(pd.Timestamp(maintenant).tz_convert("UTC"), self.marche.fin)
        dernier = self.dernier_jour_calcule()
        depart = (dernier + timedelta(days=1)) if dernier else premier_jour
        faits = 0
        if depart is not None:
            faits = self.rattraper(depart, pd.Timestamp(maintenant).tz_convert(FUSEAU).date())
        evts = cycle.avancer(self.journal, self.marche, None, maintenant, mode=self.mode, version=self.version, regle=self.regle)
        nouveaux = self._ecrire(notif.messages_evenements(evts, self.journal))
        return {"calculs": faits, "evenements": evts, "messages": nouveaux, "jusqua": maintenant}

    # ------------------------------------------------------------------ lectures
    def bilans(self, instant=None) -> dict:
        instant = instant if instant is not None else self.marche.fin
        return bil.bilans(self.journal, instant, self.mode, self.version, self.regle)
