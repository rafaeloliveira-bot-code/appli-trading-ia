"""En-têtes de sécurité du site : partagés par le serveur de l'application et par le fichier `_headers` de l'hébergeur.

Ce module n'importe rien : l'outil qui prépare la page pour GitHub Pages le lit sans avoir besoin de Starlette.
"""
from __future__ import annotations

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
