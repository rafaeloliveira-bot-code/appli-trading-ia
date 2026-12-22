"""Alertes poussées sur le téléphone.

- clé VAPID (courbe P-256) créée au premier lancement, fichier privé en 0600 ;
- abonnements reçus du navigateur, contrôlés (https, hôtes des services de notification connus, clés présentes) ;
- envoi : seulement si `pywebpush` est installé. Sinon les alertes qui partiraient sont gardées dans une boîte d'envoi
  (visible dans `/api/sante`) et rien n'est envoyé nulle part.

Le texte d'une alerte est neutre : un titre, une ligne, jamais de prix ni de consigne. Rien n'est envoyé s'il n'y a rien de nouveau.
"""
from __future__ import annotations

import base64
import importlib.util
import json
import os
import re
import threading
from collections import deque
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from . import notifications as notif

HOTES = {"fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com"}
SUFFIXES = (".notify.windows.com", ".push.apple.com", ".push.services.mozilla.com")
BASE64URL = re.compile(r"^[A-Za-z0-9_-]{16,200}$")


def pywebpush_present() -> bool:
    return importlib.util.find_spec("pywebpush") is not None


def _b64u(octets: bytes) -> str:
    return base64.urlsafe_b64encode(octets).rstrip(b"=").decode("ascii")


def abonnement_valide(a) -> dict | None:
    """Renvoie l'abonnement nettoyé, ou None. Le serveur n'écrit qu'à des services de notification connus (pas d'adresse libre)."""
    if not isinstance(a, dict) or not isinstance(a.get("endpoint"), str) or not isinstance(a.get("keys"), dict):
        return None
    adresse = a["endpoint"]
    if len(adresse) > 1000:
        return None
    u = urlparse(adresse)
    hote = (u.hostname or "").lower()
    if u.scheme != "https" or u.username or u.password or u.port not in (None, 443) or not hote:
        return None
    if hote not in HOTES and not hote.endswith(SUFFIXES):
        return None
    p256dh, auth = a["keys"].get("p256dh"), a["keys"].get("auth")
    if not (isinstance(p256dh, str) and isinstance(auth, str) and BASE64URL.match(p256dh) and BASE64URL.match(auth)):
        return None
    return {"endpoint": adresse, "keys": {"p256dh": p256dh, "auth": auth}}


class Vapid:
    """La paire de clés qui identifie ce serveur auprès des services de notification."""

    def __init__(self, dossier: Path | None):
        self.dossier = Path(dossier) if dossier else None
        self._cle = None
        self._public = None
        self.verrou = threading.Lock()

    @property
    def chemin(self) -> Path | None:
        return self.dossier / "vapid_prive.pem" if self.dossier else None

    def _charger(self):
        with self.verrou:
            if self._cle is not None:
                return
            if self.chemin is None:
                self._cle = ec.generate_private_key(ec.SECP256R1())  # en mémoire seulement (tests)
            elif self.chemin.exists():
                self._cle = serialization.load_pem_private_key(self.chemin.read_bytes(), password=None)
            else:
                cle = ec.generate_private_key(ec.SECP256R1())
                pem = cle.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
                self.dossier.mkdir(parents=True, exist_ok=True)
                fd = os.open(self.chemin, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as f:
                    f.write(pem)
                self._cle = cle
            self._public = _b64u(self._cle.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))

    def cle_publique(self) -> str:
        self._charger()
        return self._public


class Pousseur:
    """Décide, pour chaque abonné, quelles alertes partent entre deux instants, puis les envoie (ou les garde dans la boîte d'envoi)."""

    def __init__(self, journal, vapid: Vapid, contact: str = "mailto:admin@localhost.invalid"):
        self.journal, self.vapid, self.contact = journal, vapid, contact
        self.boite_d_envoi: deque = deque(maxlen=200)
        self.envoyees = 0
        self.echecs = 0

    @property
    def envoi_possible(self) -> bool:
        return pywebpush_present()

    def etat(self) -> dict:
        return {"envoi": "disponible" if self.envoi_possible else "indisponible (pywebpush absent)",
                "abonnes": len(self.journal.abonnements()), "en_boite": len(self.boite_d_envoi), "envoyees": self.envoyees, "echecs": self.echecs}

    def _envoyer(self, abonnement: dict, charge: dict) -> bool:
        from pywebpush import WebPushException, webpush  # noqa: PLC0415 — seulement si installé

        try:
            webpush(subscription_info=abonnement, data=json.dumps(charge, ensure_ascii=False), vapid_private_key=str(self.vapid.chemin),
                    vapid_claims={"sub": self.contact}, ttl=6 * 3600)
            return True
        except WebPushException:
            return False

    def traiter(self, maintenant) -> list[dict]:
        """Envoie les alertes dues depuis le dernier passage. Le premier passage fixe le point de départ sans rien envoyer."""
        maintenant = pd.Timestamp(maintenant).tz_convert("UTC")
        jusqua = maintenant.strftime("%Y-%m-%dT%H:%M:%SZ")
        depuis = self.journal.curseur_push()
        self.journal.fixer_curseur_push(jusqua)
        if depuis is None:
            return []
        sortie = []
        for client, abonnement in self.journal.abonnements().items():
            prefs = notif.prefs_valides(self.journal.reglages(client))
            if not any(prefs["alertes"].values()):
                continue
            for alerte in notif.alertes_a_envoyer(self.journal.messages, prefs, self.journal.suivis(client), depuis, jusqua):
                charge = {"titre": alerte["titre"], "corps": alerte["corps"], "tag": alerte["tag"], "vers": alerte["vers"]}
                if self.envoi_possible:
                    if self._envoyer(abonnement, charge):
                        self.envoyees += 1
                    else:
                        self.echecs += 1
                else:
                    self.boite_d_envoi.append({"client": client[:6] + "…", "quand": alerte["quand"], **charge})
                sortie.append({"client": client, **alerte})
        return sortie
