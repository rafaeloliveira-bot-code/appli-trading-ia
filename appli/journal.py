"""Journal des propositions : un registre où l'on ajoute, sans jamais modifier ni effacer.

Règles du document « structure_interactive_application » :
- chaque proposition est enregistrée à sa création (date, entrée, stop, signaux, niveau de preuve), puis ni modifiée ni effacée ;
- on note aussi la version de la règle qui l'a produite : si la règle change, un nouveau bilan s'ouvre ;
- les propositions réelles restent séparées des tests sur le passé (champ `mode` : reel, simulation, backtest) ;
- les propositions expirées restent visibles et ne comptent ni en gain ni en perte.

Garanties : (1) deux déclencheurs SQL refusent tout UPDATE et tout DELETE sur `registre` ; (2) chaque ligne porte l'empreinte
SHA-256 de la précédente, donc une ligne altérée par un autre moyen (accès direct au fichier) est détectée par `verifier()`.
Ni l'un ni l'autre n'empêche de supprimer le fichier : pour une garantie forte, ancrer ailleurs l'empreinte de tête (`tete`).
Les données de l'utilisateur (suivis, réglages) sont dans d'autres tables, modifiables.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading

import pandas as pd

from .config import REGLE, RegleV1

SCHEMA = """
CREATE TABLE IF NOT EXISTS registre (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    genre TEXT NOT NULL CHECK (genre IN ('calcul', 'proposition', 'evenement', 'message')),
    cle TEXT NOT NULL,
    instant TEXT NOT NULL,
    donnees TEXT NOT NULL,
    precedent TEXT NOT NULL,
    empreinte TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_registre_genre_cle ON registre (genre, cle);
CREATE TRIGGER IF NOT EXISTS registre_ajout_seul_maj BEFORE UPDATE ON registre
BEGIN SELECT RAISE(ABORT, 'registre en ajout seul : modification refusée'); END;
CREATE TRIGGER IF NOT EXISTS registre_ajout_seul_suppr BEFORE DELETE ON registre
BEGIN SELECT RAISE(ABORT, 'registre en ajout seul : suppression refusée'); END;
CREATE TABLE IF NOT EXISTS suivis (client TEXT NOT NULL, trade TEXT NOT NULL, PRIMARY KEY (client, trade));
CREATE TABLE IF NOT EXISTS reglages (client TEXT PRIMARY KEY, donnees TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS abonnements_push (client TEXT PRIMARY KEY, donnees TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS curseurs_push (nom TEXT PRIMARY KEY, jusqua TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS archives_derives (
    serie TEXT NOT NULL, symbole TEXT NOT NULL, instant TEXT NOT NULL, valeur REAL NOT NULL,
    PRIMARY KEY (serie, symbole, instant)
);
"""
ZERO = "0" * 64
TERMINAUX = ("termine", "expiree")


def _json(x) -> str:
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _empreinte(precedent, genre, cle, instant, donnees) -> str:
    return hashlib.sha256("\x1f".join((precedent, genre, cle, instant, donnees)).encode("utf-8")).hexdigest()


class Journal:
    def __init__(self, chemin: str = ":memory:"):
        self.verrou = threading.RLock()
        self.bd = sqlite3.connect(chemin, check_same_thread=False)
        self.bd.executescript(SCHEMA)
        self.tete = ZERO
        self.calculs: list[dict] = []
        self.propositions: dict[str, dict] = {}
        self.evenements: dict[str, list[dict]] = {}
        self.signaux_evts: dict[tuple, list[dict]] = {}
        self.messages: list[dict] = []
        self.etats: dict[str, dict] = {}
        self.vivants: dict[str, None] = {}  # trades en attente ou ouverts, dans l'ordre de création
        self.clos: list[str] = []  # trades terminés, dans l'ordre des sorties
        self.cles_calculs: set[str] = set()
        self.ids_messages: set[str] = set()
        self._charger()

    # ------------------------------------------------------------------ écriture
    def _ajouter(self, genre: str, cle: str, instant, donnees: dict) -> dict:
        instant = pd.Timestamp(instant).tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")
        corps = _json(donnees)
        with self.verrou:
            emp = _empreinte(self.tete, genre, cle, instant, corps)
            self.bd.execute("INSERT INTO registre (genre, cle, instant, donnees, precedent, empreinte) VALUES (?,?,?,?,?,?)",
                            (genre, cle, instant, corps, self.tete, emp))
            self.bd.commit()
            self.tete = emp
            self._appliquer(genre, cle, instant, json.loads(corps))
        return donnees

    def _appliquer(self, genre: str, cle: str, instant: str, donnees: dict):
        if genre == "calcul":
            self.calculs.append({**donnees, "instant": instant})
            self.cles_calculs.add(cle)
        elif genre == "message":
            self.messages.append(donnees)
            self.ids_messages.add(cle)
        elif genre == "proposition":
            self.propositions[cle] = donnees
            self.vivants[cle] = None
            self.evenements[cle] = []
            self.etats[cle] = {"id": cle, "statut": "proposee", "stop_actuel": donnees["stop_initial"], "prix_entree": None,
                               "entre_le": None, "sortie": None, "r_net": None, "sortie_le": None, "expiree_le": None}
        elif genre == "evenement":
            if cle.startswith("signal:"):
                _, mode, version, decl = cle.split(":")
                self.signaux_evts.setdefault((mode, version, decl), []).append({"instant": instant, **donnees})
                return
            ev = {"instant": instant, **donnees}
            self.evenements[cle].append(ev)
            e = self.etats[cle]
            t = donnees["type"]
            if t == "entree":
                e.update(statut="ouvert", prix_entree=donnees["prix"], entre_le=instant)
            elif t == "stop_remonte":
                e["stop_actuel"] = donnees["nouveau"]
            elif t == "sortie":
                e.update(statut="termine", sortie=donnees, r_net=donnees["r_net"], sortie_le=instant)
                self.vivants.pop(cle, None)
                self.clos.append(cle)
            elif t == "expiree":
                e.update(statut="expiree", expiree_le=instant)
                self.vivants.pop(cle, None)

    def enregistrer_calcul(self, donnees: dict):
        """Chaque calcul est noté, même sans proposition : « aucun trade » est une réponse, pas une absence."""
        compact = {k: v for k, v in donnees.items() if k not in ("propositions", "lectures_actifs")}
        compact["propositions"] = [p["id"] for p in donnees.get("propositions", [])]
        self._ajouter("calcul", donnees["instant"], donnees["instant"], compact)

    def creer(self, proposition: dict):
        if proposition["id"] in self.propositions:
            raise ValueError("proposition déjà enregistrée : " + proposition["id"])
        self._ajouter("proposition", proposition["id"], proposition["cree_le"], proposition)

    def evenement(self, trade_id: str, type_: str, instant, donnees: dict | None = None) -> dict:
        if trade_id not in self.etats:
            raise KeyError(trade_id)
        if self.etats[trade_id]["statut"] in TERMINAUX:
            raise ValueError(f"{trade_id} est terminé : plus d'évènement possible")
        return self._ajouter("evenement", trade_id, instant, {"type": type_, **(donnees or {})})

    def evenement_signal(self, mode: str, version: str, declencheur: str, type_: str, instant, donnees: dict | None = None):
        return self._ajouter("evenement", f"signal:{mode}:{version}:{declencheur}", instant, {"type": type_, **(donnees or {})})

    def message(self, message: dict) -> bool:
        """Écrit un message. Un message déjà écrit (même identifiant) est ignoré : rejouer un tour ne le double pas."""
        if message["id"] in self.ids_messages:
            return False
        self._ajouter("message", message["id"], message["cree_le"], message)
        return True

    # ------------------------------------------------------------------ lecture
    def _charger(self):
        for genre, cle, instant, donnees in self.bd.execute("SELECT genre, cle, instant, donnees FROM registre ORDER BY seq"):
            self._appliquer(genre, cle, instant, json.loads(donnees))
        r = self.bd.execute("SELECT empreinte FROM registre ORDER BY seq DESC LIMIT 1").fetchone()
        self.tete = r[0] if r else ZERO

    def trade(self, trade_id: str) -> dict:
        """Proposition, état courant et évènements d'un trade."""
        return {**self.propositions[trade_id], **{k: v for k, v in self.etats[trade_id].items() if k != "id"},
                "evenements": self.evenements[trade_id]}

    def actifs(self, mode: str | None = None, version: str | None = None) -> list[dict]:
        """Trades vivants (en attente ou ouverts), dans l'ordre de création : copies, à ne pas modifier."""
        sortie = []
        for i in self.vivants:
            p = self.propositions[i]
            if (mode and p["mode"] != mode) or (version and p["version_regle"] != version):
                continue
            sortie.append({**p, **self.etats[i]})
        return sortie

    def tous(self, mode: str | None = None, version: str | None = None) -> list[dict]:
        return [self.trade(i) for i, p in self.propositions.items()
                if (not mode or p["mode"] == mode) and (not version or p["version_regle"] == version)]

    def fermes(self, mode=None, version=None, declencheur=None) -> list[dict]:
        """Trades terminés (sortie enregistrée), du plus ancien au plus récent."""
        liste = []
        for i in self.clos:
            p = self.propositions[i]
            if (mode and p["mode"] != mode) or (version and p["version_regle"] != version) or (declencheur and p["declencheur"] != declencheur):
                continue
            liste.append(self.trade(i))
        return sorted(liste, key=lambda t: (t["sortie_le"], t["id"]))

    def r_derniers(self, mode: str, version: str, declencheur: str, depuis: str = "", n: int = 100) -> list[float]:
        """R net des `n` derniers trades terminés d'un déclencheur, sortis après `depuis` (instant ISO), du plus ancien au plus récent."""
        trouves = []
        for i in self.clos:
            p, e = self.propositions[i], self.etats[i]
            if p["mode"] == mode and p["version_regle"] == version and p["declencheur"] == declencheur and e["sortie_le"] > depuis:
                trouves.append((e["sortie_le"], i, e["r_net"]))
        trouves.sort()
        return [r for _, _, r in trouves[-n:]]

    def calcul_existe(self, instant) -> bool:
        return pd.Timestamp(instant).tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ") in self.cles_calculs

    # ------------------------------------------------------------------ état de la stratégie
    def suspendus(self, mode: str, version: str) -> set:
        """Déclencheurs suspendus : le dernier évènement est une suspension (une reprise la lève)."""
        s = set()
        for (m, v, decl), evts in self.signaux_evts.items():
            if m == mode and v == version and evts and evts[-1]["type"] == "signal_suspendu":
                s.add(decl)
        return s

    def depuis_reprise(self, mode: str, version: str, declencheur: str) -> str:
        """Instant de la dernière reprise : la santé du signal ne compte que les trades fermés après."""
        reprises = [e["instant"] for e in self.signaux_evts.get((mode, version, declencheur), []) if e["type"] == "signal_repris"]
        return reprises[-1] if reprises else ""

    def capital(self, mode: str, version: str) -> tuple[float, float]:
        """Capital de la stratégie (base 100) et repli depuis son plus haut, avec le risque réellement alloué à chaque trade."""
        cap, pic = 100.0, 100.0
        ordre = sorted((i for i in self.clos if self.propositions[i]["mode"] == mode and self.propositions[i]["version_regle"] == version),
                       key=lambda i: (self.etats[i]["sortie_le"], i))
        for i in ordre:
            cap *= 1.0 + self.propositions[i]["risque"] * self.etats[i]["r_net"]
            pic = max(pic, cap)
        return cap, (1.0 - cap / pic)

    def etat_strategie(self, mode: str, version: str = REGLE.version) -> dict:
        vivants = self.actifs(mode, version)
        return {"actifs_pris": {t["actif"] for t in vivants}, "risque_ouvert": sum(t["risque"] for t in vivants),
                "nb_positions": len(vivants), "repli": self.capital(mode, version)[1], "suspendus": self.suspendus(mode, version)}

    # ------------------------------------------------------------------ intégrité
    def verifier(self) -> tuple[bool, int, str | None]:
        """Recalcule la chaîne d'empreintes depuis le début. Renvoie (ok, nombre de lignes, première erreur)."""
        prec, n = ZERO, 0
        for seq, genre, cle, instant, donnees, precedent, emp in self.bd.execute(
                "SELECT seq, genre, cle, instant, donnees, precedent, empreinte FROM registre ORDER BY seq"):
            n += 1
            if precedent != prec or _empreinte(prec, genre, cle, instant, donnees) != emp:
                return False, n, f"ligne {seq} altérée ou retirée"
            prec = emp
        return True, n, None

    # ------------------------------------------------------------------ données de l'utilisateur
    def suivre(self, client: str, trade: str, suivi: bool = True):
        with self.verrou:
            if suivi:
                self.bd.execute("INSERT OR IGNORE INTO suivis (client, trade) VALUES (?, ?)", (client, trade))
            else:
                self.bd.execute("DELETE FROM suivis WHERE client = ? AND trade = ?", (client, trade))
            self.bd.commit()

    def suivis(self, client: str) -> list[str]:
        return [r[0] for r in self.bd.execute("SELECT trade FROM suivis WHERE client = ? ORDER BY trade", (client,))]

    def sauver_reglages(self, client: str, donnees: dict):
        with self.verrou:
            self.bd.execute("INSERT OR REPLACE INTO reglages (client, donnees) VALUES (?, ?)", (client, _json(donnees)))
            self.bd.commit()

    def reglages(self, client: str) -> dict | None:
        r = self.bd.execute("SELECT donnees FROM reglages WHERE client = ?", (client,)).fetchone()
        return json.loads(r[0]) if r else None

    # ------------------------------------------------------------------ alertes poussées (tables annexes : rien de tout cela n'entre dans le registre)
    def sauver_abonnement(self, client: str, donnees: dict):
        with self.verrou:
            self.bd.execute("INSERT OR REPLACE INTO abonnements_push (client, donnees) VALUES (?, ?)", (client, _json(donnees)))
            self.bd.commit()

    def abonnements(self) -> dict[str, dict]:
        return {c: json.loads(d) for c, d in self.bd.execute("SELECT client, donnees FROM abonnements_push")}

    def supprimer_abonnement(self, client: str):
        with self.verrou:
            self.bd.execute("DELETE FROM abonnements_push WHERE client = ?", (client,))
            self.bd.commit()

    def curseur_push(self) -> str | None:
        r = self.bd.execute("SELECT jusqua FROM curseurs_push WHERE nom = 'alertes'").fetchone()
        return r[0] if r else None

    def fixer_curseur_push(self, jusqua: str):
        with self.verrou:
            self.bd.execute("INSERT OR REPLACE INTO curseurs_push (nom, jusqua) VALUES ('alertes', ?)", (jusqua,))
            self.bd.commit()

    def fermer(self):
        self.bd.close()
