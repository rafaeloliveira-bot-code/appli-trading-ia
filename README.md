# Wikitrade

Application qui **propose des trades crypto expliqués** à partir de signaux documentés, avec leur niveau de preuve, un risque cadré et un journal qu'on ne peut pas réécrire. Elle ne passe aucun ordre.

> **État : version de démonstration.** La simulation tourne sur un **marché fictif**. Un calcul quotidien sur données réelles est écrit, mais n'a jamais été essayé contre les vraies API (`docs/mise_a_jour.md`). Les résultats affichés ne prouvent rien sur un marché réel. Voir « Ce qui n'est pas fait » plus bas.

## Ce que fait l'application

- **Chaque jour à 09:00 (heure de Paris)**, le moteur lit dix signaux et propose zéro, un ou plusieurs trades, **valables jusqu'à 15:00**. S'il n'y a rien, elle le dit et ne notifie rien.
- Deux déclencheurs : **tendance** (sortie par le haut d'un canal de 20 jours, avec un vote d'ensemble sur plusieurs horizons) et **momentum** (rendement standardisé sur 30 jours). Un stop est posé à k·ATR de l'entrée (3,0 pour la tendance, 2,5 pour le momentum) puis **remonté chaque jour, jamais abaissé**.
- Dix signaux, tous de **niveau B** (preuve partielle ; aucun n'est de niveau A) : tendance Donchian sur 20 cryptos, momentum à stop suiveur, taille selon la volatilité, classement sur deux semaines, prix de revient des détenteurs récents, prix réalisé / MVRV, pertes réalisées, financement et intérêt ouvert, base CME, extrêmes de peur et d'avidité (à contre-courant).
- **Risque** : 0,25 % du capital par trade, 1 % de risque ouvert au total, 4 positions au plus. Le risque est **divisé par deux, de façon cumulative**, en marché baissier, quand un filtre contraire est actif, ou quand le capital est à plus de 10 % sous son plus haut ; à 20 % sous son plus haut, plus aucun nouveau trade.
- **Levier jamais proposé par défaut** : aucun champ prérempli, marge isolée, plafond min(2×, 1/(3·stop + 0,5 %)), au comptant au-delà de deux semaines, coût du financement déduit.
- **Journal en ajout seul** : chaque proposition est enregistrée à sa création avec la version de la règle ; rien n'est modifié ni effacé (déclencheurs SQLite + chaîne d'empreintes SHA-256, vérifiable). Les résultats sont en **R net de frais** ; les propositions expirées ne comptent ni en gain ni en perte ; le taux de réussite s'affiche toujours avec sa marge (Wilson 95 %) et la mention « trop peu de trades pour conclure » sous 100 trades.
- **Frein automatique** : un déclencheur qui perd plus de 41 R sur 100 trades est suspendu.
- **Écran de bienvenue** : au lancement, le logo seul en plein écran pendant 1,5 s, puis l'application (un toucher le passe ; moins d'animations : sans mouvement).
- **Cinq écrans** : Accueil (l'écran du jour : bienvenue, résultat du calcul, propositions ou raisons du « Aucun trade », aperçu des marchés, mode d'emploi), Marchés (les 20 cryptos suivies, prix du dernier calcul, variation sur 24 h ou 7 jours), Signaux, Historique (propositions par mois et bilan), Apprendre (simulateur de risque, rejeu d'une semaine). Un assistant explique les calculs ; il ne conseille pas (« Est-ce que je dois acheter ? » reçoit un refus). Six types de notifications, **tous coupés au départ**, autorisation du navigateur demandée seulement après un geste, heures calmes 22:00–08:00, aucune alerte de prix.

## Démarrage rapide

Prérequis : Python 3.13, `pip install -r requirements.txt`.

```bash
python -m pytest -q                                   # tests (le test navigateur est ignoré si Playwright/Chromium manque)
python -m appli.simulation --json web/donnees/instantane.json   # rejoue 2024-2026 sur le marché fictif (≈ 4 s)
python outils/construire_page.py                      # écrit dist/application.html : une page autonome, à ouvrir d'un double clic
python -m appli.serveur --db journal.db               # interface + API sur http://127.0.0.1:8000/ (journal créé au premier lancement)
python outils/essai_navigateur.py                     # parcours complet dans Chromium (65 vérifications)
python outils/preparer_hebergement.py                 # écrit dist/site/ et dist/site_a_mettre_en_ligne.zip : le site à glisser sur un hébergeur (docs/hebergement.md)
python -m appli.mise_a_jour --verifier               # les sources de données réelles répondent-elles d'ici ? (docs/mise_a_jour.md)
python -m appli.mise_a_jour --essai                  # rejoue hier à blanc sur les prix réels, sans rien enregistrer
python -m appli.mise_a_jour --db donnees/journal.db --json instantane.json   # un passage sur données réelles (journal « direct », règle v1.1-gratuit)
```

`dist/application.html` ne demande ni serveur ni réseau (hors polices Google, avec repli sur les polices du système). Le serveur ajoute : réglages et suivis par client, assistant côté serveur, alertes poussées (voir `docs/serveur.md`).

## Organisation

| Dossier | Contenu |
|---|---|
| `appli/config.py` | la règle v1 : seuils, heures, verrous juridiques (les seuils choisis sans source sont marqués « hypothèse ») |
| `appli/moteur/` | risque, levier, indicateurs, signaux, propositions, cycle de vie des trades, bilans |
| `appli/donnees/` | barres horaires, marché fictif reproductible, fournisseurs de mesures |
| `appli/donnees/reel.py`, `appli/mise_a_jour.py` | données réelles (Coinbase Exchange, KuCoin pour TRX, Fear & Greed) et calcul quotidien — `docs/mise_a_jour.md` |
| `.github/workflows/` | le calcul quotidien et le contrôle des sources, sur GitHub |
| `appli/journal.py` | registre en ajout seul + tables annexes (suivis, réglages, abonnements) |
| `appli/notifications.py`, `assistant.py`, `apprendre.py` | alertes, réponses composées avec garde-fou, simulateur |
| `appli/service.py`, `instantane.py`, `simulation.py` | le moteur au complet, le document JSON lu par l'interface, la simulation |
| `appli/serveur.py`, `push.py` | serveur Starlette, clé VAPID, abonnements |
| `web/` | l'interface (PWA : HTML, CSS, JavaScript sans dépendance) — `docs/interface.md` |
| `outils/` | assemblage de la page, préparation du site à mettre en ligne, icônes, contrôle des contrastes, essai navigateur |
| `tests/` | tests du moteur, du journal, des notifications, de l'assistant, du serveur, de l'interface |
| `docs/` | contrat de l'instantané, notes d'interface, de serveur et de mise en ligne |

## Ce qui n'est pas fait

1. **Aucune donnée réelle n'a encore été essayée.** Le code des données réelles existe (`docs/mise_a_jour.md`), testé seulement avec de fausses réponses d'API ; cinq signaux sur dix (coût des détenteurs récents, MVRV, pertes réalisées, funding avec open interest, basis) sont lus sur des sources publiques gratuites, avec une semaine de retard pour deux d'entre eux et des approximations pour les dérivés : voir `docs/mise_a_jour.md`. Dans la simulation, le marché est fictif et contient des tendances par construction. Les prix, le financement, l'intérêt ouvert, le MVRV, la peur et l'avidité, la base CME sont simulés ou calculés sur ces prix. Brancher de vraies sources demande d'écrire un `Fournisseur` et de le tester en réel.
2. **Les seuils de la règle v1 sont des choix de conception**, pas des résultats d'études. Les dix signaux sont de niveau B : même bien utilisés, un trade peut perdre, et un résultat sur 100 trades trompe environ une fois sur trois.
3. **Pas de modèle de langage.** L'assistant compose ses réponses à partir des calculs ; un garde-fou (`verifier_reponse`) est prêt pour le jour où un modèle serait branché.
4. **Alertes poussées : l'envoi réel n'est pas actif ici.** Les réglages, les suivis, les heures calmes, le regroupement et le curseur sont testés ; l'envoi exige la bibliothèque `pywebpush` (absente de cet environnement) et n'a jamais été essayé auprès d'un vrai service de notification. Sans elle, le serveur garde les alertes dans une boîte d'envoi et l'interface le dit.
5. **Verrous juridiques fermés** : taille de position masquée tant qu'un juriste n'a pas validé, ventes à découvert désactivées, aucun ordre transmis (spot seulement, pour les magasins d'applications).
6. **Pas de comptes ni d'authentification** (voulu : le serveur ne connaît aucune personne). Le serveur écoute sur `127.0.0.1` par défaut ; pour l'exposer, le placer derrière HTTPS (nécessaire aux notifications et à l'installation sur téléphone).
7. **Pas essayé sur de vrais appareils.** Testé dans Chromium (téléphone, tablette et bureau émulés, clair et sombre).
8. **Style Wikitrade (v2).** Le relooking s'inspire des applications de trading grand public : fond blanc ou presque noir, un seul bleu électrique, cartes grises sans contour, boutons et filtres en pilule, grands chiffres, police Inter. Le nom, le logo (un « W » tracé comme une courbe de prix, avec un point orange sur le dernier prix) et la palette sont originaux : aucun logo, nom, couleur ni police d'une marque existante n'est repris. Les règles ne changent pas : bleu et orange (jamais rouge ni vert), contrastes vérifiés, cibles tactiles d'au moins 44 px.
9. **Le nom « Wikitrade » existe déjà.** Une application iPhone de simulation de trading en CFD s'appelle WikiTrade (éditeur WSAAS LIMITED). Aucune recherche de marque n'a été faite ici : à vérifier avant toute diffusion au-delà d'un usage personnel.
10. **Le dépôt GitHub s'appelle toujours `appli-trading-ia`**, donc l'adresse de la page reste `…github.io/appli-trading-ia/`. Renommer le dépôt change cette adresse (l'ancienne ne redirige pas) : voir `docs/hebergement.md`.

## Tests

`python -m pytest -q` : moteur (risque, levier, indicateurs, cycle, propositions, bilan), journal (ajout seul, chaîne d'empreintes), notifications (dont les changements d'heure), assistant (classement, refus des conseils, accord Python/JavaScript), simulateur (identique en Python et en JavaScript, bit à bit), simulation complète 2024-2026 (limites de risque, stops jamais abaissés, R net recalculé), instantané (contrat, aucun champ interdit), contrastes (≥ 4,5:1 le texte, ≥ 3:1 les traits, clair et sombre), serveur (fichiers, traversée de chemins, limites, abonnements) interface (navigateur) et site à mettre en ligne (fichiers, chemins relatifs, en-têtes, ouverture chez un hébergeur simulé).
