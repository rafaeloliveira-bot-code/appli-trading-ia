"""Serveur de l'application : l'interface (dossier `web/`), l'instantané, l'assistant, les réglages par client et les alertes poussées.

    python -m appli.serveur --db journal.db --port 8000

Le serveur ne connaît aucune personne : un client est un identifiant tiré au hasard par la page (`^[A-Za-z0-9_-]{8,64}$`).
Les données de marché sont fictives ; le « maintenant » ne dépasse jamais la fin du marché fictif.
Routes et formats : `docs/contrat_instantane.md`, §5.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import re
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

import pandas as pd
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from . import assistant
from . import notifications as notif
from .donnees.fournisseurs import FournisseurFictif
from .donnees.marche_fictif import generer
from .instantane import construire, en_json
from .journal import Journal
from .push import Pousseur, Vapid, abonnement_valide
from .service import Application
from .simulation import PREMIER_JOUR

journal_technique = logging.getLogger("appli.serveur")
WEB = Path(__file__).resolve().parent.parent / "web"
CID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
LIMITE_CORPS = 16 * 1024
LIMITE_TEXTE = 500
# Les styles en ligne (largeur des barres) imposent 'unsafe-inline' côté styles ; aucun script en ligne, aucune connexion hors du site.
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
       "img-src 'self' data:; connect-src 'self'; manifest-src 'self'; worker-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
EN_TETES = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".json": "application/json", ".webmanifest": "application/manifest+json", ".png": "image/png", ".svg": "image/svg+xml"}


class Erreur(Exception):
    def __init__(self, statut: int, message: str):
        super().__init__(message)
        self.statut, self.message = statut, message


class EnTetes:
    """Ajoute les en-têtes de sécurité à toutes les réponses."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def envoyer(message):
            if message["type"] == "http.response.start":
                h = MutableHeaders(scope=message)
                for k, v in EN_TETES.items():
                    h.setdefault(k, v)
            await send(message)

        await self.app(scope, receive, envoyer)


class Serveur:
    """L'état du serveur : le moteur, l'instantané en cache, les abonnements push, les limites de débit."""

    def __init__(self, metier: Application, *, dossier_donnees: Path | None = None, dossier_web: Path = WEB,
                 intervalle: int = 3600, tick_auto: bool = True):
        self.metier = metier
        self.web = Path(dossier_web).resolve()
        self.verrou = threading.RLock()
        self._cache = None
        self.vapid = Vapid(dossier_donnees)
        self.pousseur = Pousseur(metier.journal, self.vapid)
        self.intervalle, self.tick_auto = intervalle, tick_auto
        self._limites: dict = {}

    # ------------------------------------------------------------------ instantané
    def instantane(self):
        with self.verrou:
            if self._cache is None:
                doc = construire(self.metier)
                texte = en_json(doc)
                self._cache = (texte, '"' + hashlib.sha256(texte.encode("utf-8")).hexdigest()[:20] + '"', doc)
            return self._cache

    def invalider(self):
        with self.verrou:
            self._cache = None

    def tick(self, maintenant=None):
        """Rattrape les calculs, fait avancer les trades, prévient les abonnés. À appeler au démarrage puis chaque heure."""
        maintenant = pd.Timestamp.now(tz="UTC") if maintenant is None else pd.Timestamp(maintenant)
        with self.verrou:
            res = self.metier.tick(maintenant)
            if res["calculs"] or res["messages"] or res["evenements"]:
                self.invalider()
            return res, self.pousseur.traiter(res["jusqua"])

    async def boucle(self):
        while True:
            await asyncio.sleep(self.intervalle)
            try:
                await run_in_threadpool(self.tick)
            except Exception:  # noqa: BLE001 — une erreur ne doit pas arrêter les passages suivants
                journal_technique.exception("passage horaire en échec")

    # ------------------------------------------------------------------ débit
    def passe(self, ip: str, famille: str, maxi: int, fenetre: float = 60.0) -> bool:
        """Vrai si la requête est dans la limite (maxi requêtes par fenêtre et par adresse)."""
        t0 = time.monotonic()
        recents = [x for x in self._limites.get((ip, famille), []) if t0 - x < fenetre]
        ok = len(recents) < maxi
        if ok:
            recents.append(t0)
        self._limites[(ip, famille)] = recents
        if len(self._limites) > 10_000:
            self._limites = {k: v for k, v in self._limites.items() if v and t0 - v[-1] < fenetre}
        return ok


# ---------------------------------------------------------------------- aides
def _s(request: Request) -> Serveur:
    return request.app.state.serveur


def _ip(request: Request) -> str:
    return request.client.host if request.client else "inconnue"


def _limiter(request: Request, famille: str, maxi: int):
    if not _s(request).passe(_ip(request), famille, maxi):
        raise Erreur(429, "trop de requêtes : réessayez dans une minute")


async def _lire_json(request: Request):
    declare = request.headers.get("content-length")
    if declare and declare.isdigit() and int(declare) > LIMITE_CORPS:
        raise Erreur(413, "corps trop gros")
    corps = b""
    async for morceau in request.stream():
        corps += morceau
        if len(corps) > LIMITE_CORPS:
            raise Erreur(413, "corps trop gros")
    try:
        return json.loads(corps.decode("utf-8") or "null")
    except (ValueError, UnicodeDecodeError):
        raise Erreur(400, "JSON invalide") from None


def _client(request: Request) -> str:
    cid = request.path_params["cid"]
    if not CID.match(cid):
        raise Erreur(400, "identifiant de client invalide")
    return cid


# ---------------------------------------------------------------------- routes
async def instantane(request: Request):
    texte, etag, _ = await run_in_threadpool(_s(request).instantane)
    entetes = {"ETag": etag, "Cache-Control": "no-cache"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=entetes)
    return Response(texte, media_type="application/json", headers=entetes)


async def sante(request: Request):
    s = _s(request)
    _, _, doc = await run_in_threadpool(s.instantane)
    m = doc["meta"]
    return JSONResponse({"ok": bool(m["registre"]["ok"]), "version_appli": m["version_appli"], "version_regle": m["version_regle"],
                         "mode": m["mode"], "donnees": m["donnees"], "dernier_calcul": m["instant_calcul"],
                         "registre": {"ok": m["registre"]["ok"], "lignes": m["registre"]["lignes"], "tete": m["registre"]["tete"]},
                         "push": s.pousseur.etat()}, headers={"Cache-Control": "no-store"})


def _reponse_composee(doc: dict, motif: str | None, trade: str | None, jour: str | None, periode: str | None) -> str:
    """Même choix que l'interface : la réponse précalculée du contexte, sinon celle du bilan, sinon « je ne sais pas »."""
    R = doc["assistant"]["reponses"]
    r = None
    if motif:
        if trade in R["trade"]:
            r = R["trade"][trade].get(motif)
        elif jour in R["jour"]:
            r = R["jour"][jour].get(motif)
        elif periode in R["bilan"]:
            r = R["bilan"][periode].get(motif)
        r = r or R["bilan"].get("all", {}).get(motif)
    return r or doc["assistant"]["inconnue"]


async def parler(request: Request):
    _limiter(request, "assistant", 30)
    corps = await _lire_json(request)
    if not isinstance(corps, dict):
        raise Erreur(400, "corps attendu : un objet JSON")
    texte, question = corps.get("texte"), corps.get("question")
    if texte is not None and (not isinstance(texte, str) or len(texte) > LIMITE_TEXTE):
        raise Erreur(400, f"texte limité à {LIMITE_TEXTE} caractères")
    if question is not None and question not in assistant.QUESTIONS:
        raise Erreur(400, "question inconnue")
    if question is None and not texte:
        raise Erreur(400, "indiquez `question` ou `texte`")
    motif = question or assistant.classer(texte)
    motif = None if motif == "inconnu" else motif
    _, _, doc = await run_in_threadpool(_s(request).instantane)
    pick = lambda cle: corps.get(cle) if isinstance(corps.get(cle), str) else None  # noqa: E731
    reponse = _reponse_composee(doc, motif, pick("trade"), pick("jour"), pick("periode"))
    ok, _ = assistant.verifier_reponse(reponse)
    if not ok:  # ne devrait jamais arriver : la réponse est composée par nos soins
        reponse = assistant.CONSEIL_REFUSE
    return JSONResponse({"reponse": reponse, "motif": motif, "source": "composee"}, headers={"Cache-Control": "no-store"})


async def lire_client(request: Request):
    cid, j = _client(request), _s(request).metier.journal
    return JSONResponse({"suivis": j.suivis(cid), "reglages": notif.prefs_valides(j.reglages(cid))}, headers={"Cache-Control": "no-store"})


async def ecrire_reglages(request: Request):
    _limiter(request, "ecriture", 60)
    cid = _client(request)
    prefs = notif.prefs_valides(await _lire_json(request))
    _s(request).metier.journal.sauver_reglages(cid, prefs)
    return JSONResponse(prefs, headers={"Cache-Control": "no-store"})


async def suivre(request: Request):
    _limiter(request, "ecriture", 60)
    cid, trade = _client(request), request.path_params["trade"]
    j = _s(request).metier.journal
    if trade not in j.propositions:
        raise Erreur(404, "proposition inconnue")
    j.suivre(cid, trade, request.method == "PUT")
    return Response(status_code=204)


async def abonner(request: Request):
    _limiter(request, "ecriture", 60)
    cid = _client(request)
    ab = abonnement_valide(await _lire_json(request))
    if ab is None:
        raise Erreur(400, "abonnement refusé : adresse https d'un service de notification connu et clés attendues")
    _s(request).metier.journal.sauver_abonnement(cid, ab)
    return Response(status_code=204)


async def cle_push(request: Request):
    try:
        return JSONResponse({"cle_publique": await run_in_threadpool(_s(request).vapid.cle_publique)}, headers={"Cache-Control": "no-store"})
    except Exception:  # noqa: BLE001
        journal_technique.exception("clé VAPID indisponible")
        raise Erreur(404, "alertes poussées indisponibles") from None


async def fichier(request: Request):
    rel = request.path_params.get("chemin") or "index.html"
    if rel.startswith("api/") or rel == "api":
        raise Erreur(404, "route inconnue")
    morceaux = rel.split("/")
    if rel.endswith("/"):
        morceaux = morceaux[:-1] + ["index.html"]
    if any(m in ("", ".", "..") or m.startswith(".") or "\\" in m or "\x00" in m for m in morceaux):
        raise Erreur(404, "introuvable")
    racine = _s(request).web
    cible = (racine / "/".join(morceaux)).resolve()
    if not cible.is_relative_to(racine) or not cible.is_file():
        raise Erreur(404, "introuvable")
    return FileResponse(cible, media_type=TYPES.get(cible.suffix.lower(), "application/octet-stream"), headers={"Cache-Control": "no-cache"})


async def erreur_http(request: Request, exc: Erreur):
    return JSONResponse({"erreur": exc.message}, status_code=exc.statut, headers={"Cache-Control": "no-store"})


def creer_application(metier: Application, **options) -> Starlette:
    """Construit l'application web autour d'un moteur déjà ouvert (les tests lui passent un moteur en mémoire)."""
    s = Serveur(metier, **options)

    @asynccontextmanager
    async def duree_de_vie(app):
        tache = None
        if s.tick_auto:
            await run_in_threadpool(s.tick)
            tache = asyncio.create_task(s.boucle())
        try:
            yield
        finally:
            if tache:
                tache.cancel()

    routes = [
        Route("/api/instantane", instantane, methods=["GET"]),
        Route("/api/sante", sante, methods=["GET"]),
        Route("/api/assistant", parler, methods=["POST"]),
        Route("/api/push/cle", cle_push, methods=["GET"]),
        Route("/api/client/{cid}", lire_client, methods=["GET"]),
        Route("/api/client/{cid}/reglages", ecrire_reglages, methods=["PUT"]),
        Route("/api/client/{cid}/suivis/{trade}", suivre, methods=["PUT", "DELETE"]),
        Route("/api/client/{cid}/push", abonner, methods=["POST"]),
        Route("/", fichier, methods=["GET"]),
        Route("/{chemin:path}", fichier, methods=["GET"]),
    ]
    app = Starlette(routes=routes, middleware=[Middleware(EnTetes)], exception_handlers={Erreur: erreur_http}, lifespan=duree_de_vie)
    app.state.serveur = s
    return app


def ouvrir_metier(chemin_bd: str, graine: int = 7) -> Application:
    """Ouvre (ou crée) le journal et rattrape les calculs manquants jusqu'à maintenant (plafonné à la fin du marché fictif)."""
    marche = generer(graine)
    metier = Application(marche, FournisseurFictif(marche), Journal(chemin_bd))
    metier.tick(pd.Timestamp.now(tz="UTC"), premier_jour=PREMIER_JOUR)
    return metier


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="journal.db", help="fichier SQLite du journal (créé et rempli au premier lancement)")
    ap.add_argument("--hote", default="127.0.0.1", help="adresse d'écoute (127.0.0.1 : cet ordinateur seulement)")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--graine", type=int, default=7, help="graine du marché fictif : la même que celle du journal")
    ap.add_argument("--intervalle", type=int, default=3600, help="secondes entre deux passages (calculs, trades, alertes)")
    a = ap.parse_args(argv)
    import uvicorn  # noqa: PLC0415

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    premiere = not Path(a.db).exists()
    if premiere:
        print(f"Premier lancement : simulation 2024-2026 en cours, quelques secondes ({a.db})…")
    metier = ouvrir_metier(a.db, a.graine)
    ok, lignes, _ = metier.journal.verifier()
    print(f"Journal {'intact' if ok else 'ALTÉRÉ'} ({lignes} lignes) · http://{a.hote}:{a.port}/")
    app = creer_application(metier, dossier_donnees=Path(a.db).resolve().parent, intervalle=a.intervalle)
    uvicorn.run(app, host=a.hote, port=a.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
