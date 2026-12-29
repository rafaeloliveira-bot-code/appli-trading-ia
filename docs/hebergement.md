# Mettre l'application en ligne (icône sur l'iPhone)

Une adresse en HTTPS permet d'ajouter l'application à l'écran d'accueil d'un téléphone et de l'ouvrir comme une application. Le site est fait de fichiers statiques : aucun serveur à faire tourner.

## Préparer les fichiers

```bash
python outils/preparer_hebergement.py
```

L'outil écrit `dist/site/` (23 fichiers, environ 1 Mo) et `dist/site_a_mettre_en_ligne.zip` (environ 225 Ko, `index.html` à la racine du zip). Il refuse de continuer si le site n'est pas complet : chemins non relatifs, fichier mis en cache par le service worker absent, icône iPhone qui n'est pas un carré plein de 180 px, données illisibles.

Ce que contient le site :

- la page et ses scripts, qui lisent `donnees/instantane.json` (mode « statique », aucune requête vers un serveur) ;
- un service worker : après une première visite, l'interface s'ouvre sans réseau ;
- `manifest.webmanifest` (`display: standalone`) et l'icône `icones/apple-touch-icon.png` (180 px, sans transparence : iOS remplit de noir les coins transparents) ;
- `_headers` : les mêmes en-têtes de sécurité que le serveur de l'application (Netlify et Cloudflare le lisent, les autres hébergeurs l'ignorent).

## Choisir un hébergeur de pages statiques

Informations lues sur les pages des hébergeurs le 20 décembre 2026 ; elles peuvent changer.

| | Cloudflare Drop (`cloudflare.com/drop`) | Netlify Drop (`app.netlify.com/drop`) |
|---|---|---|
| Dépôt | glisser le zip, un dossier ou un seul fichier `.html` | glisser le zip ou le dossier |
| Compte au départ | non | non |
| Adresse | `…workers.dev` | `…netlify.app` |
| Pour garder le site | le « réclamer » dans les 60 minutes (compte avec vérification de l'adresse e-mail) | le réclamer en se connectant ; sans cela, l'adresse est protégée par un mot de passe temporaire |
| Prix | non précisé sur la page | non précisé sur la page ; la visibilité dépend du forfait |

**Vercel Drop** (`vercel.com/drop`, documentation du 25 novembre 2026) est le seul des trois dont la page dit qu'on peut aussi *choisir* un fichier, un dossier ou un zip au lieu de le glisser : c'est la voie à suivre depuis un iPhone. Un site statique se dépose sans compte ; le déploiement est temporaire (compte à rebours) tant qu'on n'a pas touché « Claim Project », ce qui demande un compte gratuit. À ma connaissance Vercel ne lit pas `_headers` : le site marche sans ces en-têtes. Les pages de Cloudflare et de Netlify ne parlent que de glisser-déposer.

Dans tous les cas : après le dépôt, ouvrir l'adresse **sans être connecté** à l'hébergeur (sur un téléphone : onglet privé de Safari). Si un mot de passe ou une connexion est demandé, le site est privé et l'icône ne s'ouvrira pas sans cela : le rendre public dans les réglages du projet.

## Ajouter l'icône sur l'iPhone

1. Ouvrir l'adresse dans Safari.
2. Toucher Partager (dans iOS 26 : les trois points à droite de la barre d'adresse, puis Partager).
3. Choisir « Sur l'écran d'accueil ».
4. Laisser activé le réglage qui ouvre le site comme une app web (iOS 26 le propose pour tous les sites), puis toucher « Ajouter ».

Sans ce réglage, iOS crée un simple signet qui ouvre Safari.

## Depuis l'iPhone, sans ordinateur

Non essayé sur un iPhone.

1. Enregistrer `site_a_mettre_en_ligne.zip` dans l'app Fichiers (depuis la conversation, bouton de partage ou de téléchargement), sans le décompresser.
2. Dans Safari (pas dans le navigateur intégré d'une app), ouvrir `vercel.com/drop` et choisir le zip dans Fichiers.
3. Avant la fin du compte à rebours, toucher « Claim Project » et créer un compte gratuit.
4. Ouvrir l'adresse dans un onglet privé de Safari pour vérifier qu'elle est publique ; sinon chercher « Deployment Protection » dans les réglages du projet.
5. Partager, « Sur l'écran d'accueil », réglage app web activé, « Ajouter ».

Sans hébergement : ouvrir le lien de la page publiée dans les artefacts avec Safari, puis Partager et « Sur l'écran d'accueil » avec le réglage app web coupé. On obtient un raccourci vers cette page, qui s'ouvre dans Safari avec le compte Claude ; ce n'est pas une app autonome et l'icône n'est pas celle du projet.

## Nom et icône : Wikitrade

- Le nom affiché (page, onglet, écran d'accueil) est **Wikitrade**. L'adresse de la page, elle, reprend le nom du dépôt GitHub : `appli-trading-ia`. Pour qu'elle change aussi, renommez le dépôt (Réglages, Général, « Repository name »). L'ancienne adresse ne redirige pas : le raccourci de l'iPhone devra être refait et la mise en ligne relancée.
- iOS garde l'icône, le nom et l'image de lancement **au moment de l'ajout** à l'écran d'accueil. Pour voir le logo Wikitrade et, s'il fonctionne, l'écran de lancement uni, supprimez l'ancien raccourci puis rajoutez la page (Partager, « Sur l'écran d'accueil »).
- Les copies gardées pour le mode sans réseau se renouvellent d'elles-mêmes : le cache s'appelle `wikitrade-v1` et l'ancien est effacé à l'ouverture suivante.

## Limites

- **Un instantané figé.** Les données sont celles de la simulation, arrêtée au 17 décembre 2026 ; rien ne se met à jour tout seul. Pour changer le contenu : relancer la simulation, relancer l'outil, déposer de nouveau le zip.
- **Pas d'alertes sur le téléphone.** Il n'y a ni serveur ni service d'envoi ; la page l'indique dans les réglages et garde les messages dans « Reçues ».
- **Suivis et réglages dans l'appareil.** Ils sont gardés dans le navigateur ; l'icône de l'écran d'accueil et Safari ont chacun les leurs.
- **Public.** Toute personne qui connaît l'adresse peut ouvrir le site. Les données sont fictives (bandeau « Données fictives · simulation »), aucun compte n'existe et rien de personnel n'est collecté.
- **Pas essayé sur un vrai iPhone ni avec le moteur de Safari.** Les essais ont eu lieu dans Chromium avec le profil d'un iPhone 14, y compris sans les API absentes d'un onglet Safari (notifications, service worker). Le rendu dans la barre d'état de l'iPhone (réglage « default ») reste à voir sur l'appareil.
- Un hébergement avec des alertes réelles demanderait un serveur en HTTPS, `pywebpush` et l'ajout du site à l'écran d'accueil (iOS n'envoie des alertes web qu'aux sites installés).

## Vérifications automatiques

`tests/test_hebergement.py` (10 tests) : site complet et relatif, mêmes en-têtes que le serveur, icône iPhone, zip, ouverture dans Chromium comme chez un hébergeur (à la racine et sous un sous-dossier : aucun appel à `/api/`, service worker actif, manifeste et icônes servis, aucune violation de la politique de sécurité) et le parcours complet de 65 vérifications sur le site servi.
