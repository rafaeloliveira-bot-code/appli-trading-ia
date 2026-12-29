# Interface

HTML, CSS et JavaScript simples, **sans dépendance ni étape de compilation**. Les éléments sont créés par `h()` / `hs()` (jamais `innerHTML`), donc aucun texte venu des données n'est interprété comme du code.

## Chargement des données

`chargerInstantane()` (`web/js/donnees.js`) essaie, dans l'ordre : le JSON embarqué dans la page (`#donnees-instantane`), puis `/api/instantane` (serveur) puis `donnees/instantane.json` (hébergement statique). Une page publiée seule déclare `<meta name="ati-source" content="statique">` pour essayer le fichier d'abord, et `<meta name="ati-sw" content="non">` pour ne pas enregistrer de service worker. Mode « serveur » : réglages et suivis synchronisés avec le serveur ; sinon ils restent dans le navigateur (`localStorage`, préfixe `ati.`, toujours dans un `try/catch`).

## Quel jour est « aujourd'hui » ?

Les données ne contiennent qu'un instantané : `meta.jour_courant` est le dernier jour calculé (aujourd'hui, la simulation s'arrête au 17 décembre 2026). La page n'a pas d'horloge de calcul. Elle compare seulement ce jour à la date réelle à Paris (`joursDeRetard()` dans `donnees.js`) :

- **à jour** : l'écran « Aujourd'hui » parle d'aujourd'hui ;
- **en retard** : un avis « Dernier calcul : 17 déc. » s'affiche en haut, les libellés passent à « dernier calcul » et « Aucun trade au dernier calcul ». Rien n'est présenté comme du jour même.

Elle ne fabrique jamais de nouveau jour ni de nouveau trade : seul un nouveau calcul le peut (voir `docs/mise_a_jour.md`).

## Données réelles

Le vocabulaire suit `meta.donnees` (`estFictif()` dans `donnees.js`) :

- **fictives** : « Données fictives · simulation », carte « Démonstration » avec les scénarios, prix « en direct » simulé (marche aléatoire reproductible), « Suite de la simulation ».
- **réelles** : « Données réelles · règle non validée », aucune carte « Démonstration » (un simple choix du jour s'il y a plusieurs jours), pas de ligne « prix simulé » (`DirectFixe` garde le prix du calcul), « Suite » à la place de « Suite de la simulation », et la note `meta.textes.donnees_note` (source des prix, signaux indisponibles, règle non validée) en bas de l'écran du jour.

`enRetard()` remplace le test brut de `joursDeRetard()` : en simulation, un jour d'écart est un retard ; avec des données réelles, un jour d'écart n'en est un qu'à partir de midi (heure de Paris), parce que le calcul de 09:00 vient après minuit. Un test (`tests/test_reel.py`) ouvre la page dans un navigateur avec un instantané réel et refuse les mots « simul », « fictif » et « démonstration ».

## Fichiers (ordre de chargement)

| Fichier | Rôle |
|---|---|
| `bienvenue.js` | l'écran de bienvenue (le logo seul) : le laisse passer d'un toucher, le retire de la page une fois fini ; chargé en premier, ne dépend d'aucun autre script (voir « Écran de bienvenue » ci-dessous) |
| `commun.js` | fabriques DOM, icônes, formats français (prix, R, pourcentages), stockage local, générateur `mulberry32` |
| `donnees.js` | chargement et accès à l'instantané |
| `etat.js` | état de l'écran, suivis, alertes (la permission du navigateur n'est demandée que dans `reglerAlerte`, après un clic), boîte de réception |
| `direct.js` | prix « en direct » simulé : 1 Hz au plus, pause/reprise, arrêté quand la page est cachée, ne change jamais l'entrée ni le stop |
| `graphique.js` | graphique d'un trade (zones, entrée en trait plein, stop en pointillé, bougies creuses = jour en hausse) et courbe du bilan |
| `signaux_ui.js` | carte d'un signal, barre de décompte |
| `detail.js` | détail d'une proposition : « Et si ? », signaux pour/contre, instrument, résultat, suivi |
| `accueil.js` | l'écran d'ouverture : bienvenue, état du dernier calcul, raccourcis, mode d'emploi (voir « Accueil » ci-dessous) |
| `aujourdhui.js`, `signaux.js`, `historique.js`, `apprendre.js` | les quatre autres écrans |
| `feuilles.js` | feuilles modales (assistant, notifications) et colonne de l'assistant |
| `app.js` | navigation, mises en page, démarrage |

`bienvenue.js` passe en premier : il n'a besoin de personne.

## Écran de bienvenue

Au lancement, avant tout le reste, un écran plein écran montre **le logo seul** : pas de texte, pas de bouton. Le « W » se trace en 0,7 s, le point orange apparaît sur le dernier sommet, puis l'écran s'estompe. Il dure 1,5 s au total, puis l'onglet Accueil est là.

- **Où** : le bloc `<div id="bienvenue" aria-hidden="true">` ouvre le `<body>` de `web/index.html` (même dessin que le logo de l'en-tête : un test vérifie que les points, le rayon du point et les coins concordent avec `outils/icones.py`). Le style et les animations sont dans `web/app.css` (« écran de bienvenue »), au-dessus de tout (`z-index: 100`, le plus haut de la feuille).
- **Clair** : fond bleu de la marque, « W » blanc (le carré du logo se fond dans le fond). **Sombre** : fond de l'application, le carré bleu ressort.
- **Il s'efface tout seul, par le CSS** : même si `js/bienvenue.js` ne se charge pas, même sans JavaScript (une règle `<noscript>` le masque d'emblée pour que le message « besoin de JavaScript » reste lisible), même avec « réduire les animations ». Il ne peut donc jamais bloquer l'application.
- **Moins d'animations** : le logo est entier dès le premier instant (c'est l'état de base, l'animation ne fait que le tracer), reste 0,9 s sans mouvement, puis disparaît d'un coup. La règle générale `animation: none` de la feuille n'y change rien : une règle plus précise garde la disparition.
- **`js/bienvenue.js`** : un toucher (au `click`, pour que le geste ne tombe pas sur le bouton dessous) ou la touche Échap le fait passer ; il est retiré de la page à la fin de l'animation, ou au plus tard 3,5 s après son chargement. Il ne dépend d'aucun autre script.
- **Navigateur piloté** : si `navigator.webdriver` est vrai (tests, contrôles automatiques), l'écran est retiré dès le chargement : rien à attendre. Les essais qui veulent le voir font répondre « non » à `navigator.webdriver`.
- Il ne revient pas quand on change d'onglet : la page ne se recharge pas. Il est dans la copie hors réseau (`sw.js`) comme les autres scripts.

**Images de lancement de l'iPhone** (`web/icones/lancement-390x844-clair.png` et `-sombre.png`). Avant que la page ne s'affiche, iOS montre une image de lancement ; sans elle, c'est un écran blanc. Ces deux images sont unies (bleu de la marque, fond sombre de l'application), sans logo, car le logo se dessine ensuite dans la page. iOS veut une image exactement à la taille de l'écran : elles couvrent l'iPhone 12, 13 et 14 (390 × 844 points, ×3). Pour un autre modèle, ajouter sa taille à `LANCEMENTS` dans `outils/icones.py`, lancer `python outils/icones.py`, puis copier les deux lignes `apple-touch-startup-image` de `web/index.html` avec les nouvelles dimensions. iOS lit ces images **à l'ajout à l'écran d'accueil** : pour les voir, supprimer le raccourci et le rajouter. Pas vérifié sur un vrai iPhone : l'effet dépend d'iOS (rapports contradictoires selon les versions, et un écran blanc bref au démarrage à froid est un défaut connu de WebKit, même avec ces images).

## Accueil

L'application s'ouvre sur l'onglet **Accueil** (`ETAT.onglet` vaut `"home"` au départ). Il ne calcule rien : tout vient de l'instantané déjà chargé, avec les textes de l'écran « Aujourd'hui ».

De haut en bas :

1. **Avis de retard**, seulement si la date réelle a dépassé le dernier calcul (même carte et même règle que « Aujourd'hui »).
2. **Bloc bleu** : « Bienvenue sur Wikitrade », puis en grand « Aucun trade aujourd'hui » ou « N propositions aujourd'hui », une phrase d'explication, la ligne « Calcul du … à 09:00 » et un bouton (« Voir pourquoi », « Voir le détail du jour » ou, en retard, « Voir le dernier calcul ») qui ouvre « Aujourd'hui » sur le dernier calcul.
3. **Régime du marché** (même bloc dépliable que sur « Aujourd'hui »), puis **un résumé par proposition du jour** : actif, niveau de preuve, entrée, stop, état. « Voir pourquoi » ouvre le détail de *cette* proposition.
4. **Explorer** : un raccourci par écran (Signaux, Historique, Apprendre) et deux outils sans onglet, les **alertes** (ouvre les réglages, n'active rien) et **Demander à l'IA**.
5. **Comment ça marche** : trois étapes numérotées (la numérotation est justifiée : c'est une suite).
6. **Ce que l'application ne fait pas** : aucun ordre, aucun conseil personnel, aucune promesse. Puis la note sur la nature des données, en petit.

Règles :

- L'Accueil parle **toujours du dernier calcul** (`meta.jour_courant`), quel que soit le jour choisi dans la démonstration de « Aujourd'hui ». Le bouton du bloc bleu remet ce jour avant de changer d'écran.
- **En retard**, rien n'est présenté comme étant du jour : « au dernier calcul » remplace « aujourd'hui », et le régime et les résumés de propositions disparaissent (ils restent sur « Aujourd'hui », sous l'avis).
- Aucune statistique de performance sur l'Accueil : elles restent dans « Historique ».
- Après un changement d'écran depuis un bouton de la page, le focus passe au contenu (`#principal`).
- Les textes écrits dans `accueil.js` passent par `typo()` : espace insécable avant « : ; ! ? » et dans les guillemets.
- Sur grand écran, pas de colonne de détail sur l'Accueil ; l'assistant (à partir de 1 024 px) parle du dernier calcul, ou de la première proposition du jour s'il y en a une.

## Mises en page

- **< 600 px** : cinq onglets en bas (Accueil, Aujourd'hui, Signaux, Historique, Apprendre) ; le détail d'une proposition recouvre l'écran (le reste est `inert`).
- **600–1 024 px** : liste et détail côte à côte.
- **> 1 024 px** : liste, détail et assistant.

## Couleurs et accessibilité

- Jetons de couleur définis sur `:root` (clair), redéfinis pour le sombre sous `@media (prefers-color-scheme: dark)` (gardé par `:root:not([data-theme="light"])`) **et** sous `:root[data-theme="dark"]`. `outils/contrastes.py` (et `tests/test_contrastes.py`) vérifie 45 paires dans les trois cas (135 contrôles) : texte ≥ 4,5:1, traits et contours ≥ 3:1.
- Zones du graphique en **bleu et orange**, jamais rouge/vert ; la couleur n'est jamais le seul indice (hachures « sous le stop », libellés, légende).
- Cibles tactiles d'au moins 44 px, focus visible, `prefers-reduced-motion` respecté, `role="meter"` sur les jauges, pas de `aria-live` sur le prix en direct.
- Gouttières de 16 px au moins, zones sûres des téléphones (`env(safe-area-inset-*)`), aucun défilement horizontal de 360 à 1 440 px (contrôlé).

## Reconstruire

```bash
python -m appli.simulation --json web/donnees/instantane.json   # si le moteur a changé
python outils/construire_page.py                                # dist/application.html (tout en ligne)
python outils/construire_page.py --artefact dist/artefact       # fragment + données à côté, pour une page publiée seule
python outils/icones.py                                         # icônes PNG de web/icones/
python outils/essai_navigateur.py                               # parcours dans Chromium
```

## À ne pas ajouter (documents du projet)

Alertes « le prix bouge », points ou défis, classements, montant ou levier prérempli, bouton d'achat, comptes à rebours d'urgence.
