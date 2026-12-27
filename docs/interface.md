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
| `commun.js` | fabriques DOM, icônes, formats français (prix, R, pourcentages), stockage local, générateur `mulberry32` |
| `donnees.js` | chargement et accès à l'instantané |
| `etat.js` | état de l'écran, suivis, alertes (la permission du navigateur n'est demandée que dans `reglerAlerte`, après un clic), boîte de réception |
| `direct.js` | prix « en direct » simulé : 1 Hz au plus, pause/reprise, arrêté quand la page est cachée, ne change jamais l'entrée ni le stop |
| `graphique.js` | graphique d'un trade (zones, entrée en trait plein, stop en pointillé, bougies creuses = jour en hausse) et courbe du bilan |
| `signaux_ui.js` | carte d'un signal, barre de décompte |
| `detail.js` | détail d'une proposition : « Et si ? », signaux pour/contre, instrument, résultat, suivi |
| `aujourdhui.js`, `signaux.js`, `historique.js`, `apprendre.js` | les quatre écrans |
| `feuilles.js` | feuilles modales (assistant, notifications) et colonne de l'assistant |
| `app.js` | navigation, mises en page, démarrage |

## Mises en page

- **< 600 px** : quatre onglets en bas ; le détail d'une proposition recouvre l'écran (le reste est `inert`).
- **600–1 024 px** : liste et détail côte à côte.
- **> 1 024 px** : liste, détail et assistant.

## Couleurs et accessibilité

- Jetons de couleur définis sur `:root` (clair), redéfinis pour le sombre sous `@media (prefers-color-scheme: dark)` (gardé par `:root:not([data-theme="light"])`) **et** sous `:root[data-theme="dark"]`. `outils/contrastes.py` (et `tests/test_contrastes.py`) vérifie 44 paires dans les trois cas (132 contrôles) : texte ≥ 4,5:1, traits et contours ≥ 3:1.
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
