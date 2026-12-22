# Serveur

`python -m appli.serveur --db journal.db --port 8000` (Starlette + uvicorn). Les routes et leurs formats sont dans `contrat_instantane.md`, §5.

## Lancement

| Option | Défaut | Rôle |
|---|---|---|
| `--db` | `journal.db` | fichier SQLite du journal. Créé et rempli au premier lancement (simulation 2024-2026, quelques secondes) ; relancé, il rattrape les calculs manquants |
| `--hote` | `127.0.0.1` | adresse d'écoute (cet ordinateur seulement) |
| `--port` | `8000` | |
| `--graine` | `7` | graine du marché fictif : **la même que celle qui a créé le journal** |
| `--intervalle` | `3600` | secondes entre deux passages (calculs de 09:00 manqués, avancement des trades, alertes) |

À côté du journal, le serveur écrit `vapid_prive.pem` (clé d'identification auprès des services de notification, droits 0600) la première fois qu'un navigateur demande la clé publique. Sauvegarder ces deux fichiers ensemble. **Le journal ne s'écrase pas** : `python -m appli.simulation` refuse un fichier existant.

Le « maintenant » ne dépasse jamais la fin du marché fictif (17 décembre 2026) : après cette date, le serveur ne produit plus de nouvelle proposition.

## Sécurité

- **En-têtes** sur toutes les réponses : `Content-Security-Policy` (`default-src 'self'`, scripts du site seulement, `connect-src 'self'`, `frame-ancestors 'none'`, polices Google autorisées ; `style-src` garde `'unsafe-inline'` parce que l'interface pose des largeurs de barres en style en ligne), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy` fermée.
- **Fichiers** : seul le dossier `web/` est servi ; tout chemin avec `..`, un point initial, une barre oblique inverse ou un octet nul est refusé en 404 (testé).
- **Entrées** : corps JSON limité à 16 Ko, texte de l'assistant à 500 caractères, identifiant de client `^[A-Za-z0-9_-]{8,64}$`, réglages nettoyés par `prefs_valides` (seul `true` active une alerte, seul `false` coupe les heures calmes).
- **Débit** : 60 écritures par minute et par adresse, 30 questions à l'assistant (`429` au-delà). Derrière un proxy inverse, l'adresse vue est celle du proxy : y appliquer aussi une limite.
- **Abonnements push** : adresse en `https`, port 443, sans identifiants, et seulement chez les services de notification connus (Google, Mozilla, Apple, Windows). Le serveur n'écrit donc jamais à une adresse libre.
- Aucun compte, aucune donnée personnelle : un client est un identifiant tiré au hasard par la page.
- À faire avant toute exposition publique : HTTPS (proxy inverse), sauvegarde du journal, limites au niveau du proxy.

## Alertes poussées

1. Le navigateur demande la clé (`GET /api/push/cle`), s'abonne, envoie l'abonnement (`POST /api/client/{cid}/push`) : seulement après que la personne a activé une alerte.
2. À chaque passage, `Pousseur.traiter` calcule pour chaque abonné les alertes dues depuis le dernier passage : réglages, trades suivis, heures calmes (reportées à 08:00 de Paris), **une seule alerte par calcul**. Le premier passage fixe le point de départ sans rien envoyer.
3. **Envoi : seulement si `pywebpush` est installé** (`pip install pywebpush`). Sinon les alertes qui partiraient sont gardées dans une boîte d'envoi, `GET /api/sante` indique `push.envoi = "indisponible (pywebpush absent)"` et l'interface prévient la personne. L'envoi réel n'a pas été essayé ici (pas de réseau).

Texte d'une alerte : `{titre, corps, tag, vers}`, neutre, sans prix ni consigne.

## Tests

`tests/test_serveur.py` appelle l'application en ASGI directement (`httpx` n'est pas installé, donc pas de `TestClient`) : 59 vérifications, dont la traversée de chemins, les abonnements douteux, la limite de débit et les alertes.
