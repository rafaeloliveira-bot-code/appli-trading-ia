# Contrat entre le moteur et l'interface

Ce document dit ce que contient l'**instantané** (le document JSON que lit l'interface), ce que l'interface doit respecter, et les routes du serveur.
Source de vérité : `appli/instantane.py` (qui le fabrique). Exemple réel : `web/donnees/instantane.json` (819 Ko, 159 trades, 45 jours de calcul).

## 1. Deux façons de charger la page

1. **Mode instantané (sans serveur)** : le JSON est embarqué dans la page, `<script type="application/json" id="donnees-instantane">…</script>`.
   C'est la page unique `dist/application.html` (CSS, JS et JSON en ligne). Réglages et suivis restent dans `localStorage` (toujours en `try/catch`).
2. **Mode serveur** : `web/index.html` + fichiers statiques ; la page lit `GET /api/instantane`, et à défaut `donnees/instantane.json`.
   Elle synchronise en plus les suivis et les réglages avec le serveur (section 5). Si le serveur ne répond pas, tout continue en local.

Ordre de chargement : bloc embarqué → `/api/instantane` → `donnees/instantane.json` → message d'erreur clair (jamais d'écran blanc).

## 2. Contenu de l'instantané

Tous les textes de date sont déjà en heure de Paris (`"13 déc. à 09:00"`) : la page ne gère aucun fuseau. Les nombres sont en dollars, bruts : la page les met en forme
(`fmt_prix` : ≥ 1 000 sans décimale ; sinon 2, 3 ou 4 décimales, séparateur décimal « , », espace insécable fine avant « $ »).

| Clé | Contenu |
|---|---|
| `meta` | `titre`, `version_appli`, `version_regle` ("v1.0" ; "v1.0-prix" ou "v1.1-gratuit" en données réelles), `mode` ("simulation" ou "direct"), `donnees` ("fictives"/"reelles"), `source_marche`, `genere_le`, `jour_courant` ("2026-12-17" : le « aujourd'hui » de la démonstration), `instant_calcul`, `premier_calcul`, `nb_calculs`, `registre` {ok, lignes, erreur, tete}, `heures` {calcul "09:00", expiration "15:00", resume "dimanche 08:00", calme "22:00–08:00"}, `textes` {taille_position, aucun_ordre, journal, donnees_fictives, donnees_note (texte affiché selon la nature des données), retard} |
| `drapeaux` | `taille_position_visible` (**false**), `ventes_a_decouvert` (**false**), `afficher_levier` (true). Portes juridiques : tant que le premier est faux, aucun montant ni taille de position n'apparaît nulle part. |
| `regle` | `k_atr` {T: 3.0, M: 2.5}, `frais`, `max_positions`, `seuil_suspension_r` (−41), `trades_pour_conclure` (100) |
| `jours` | 45 derniers calculs, du plus ancien au plus récent (le dernier = `jour_courant`). Voir 2.1 |
| `trades` | dictionnaire `id → trade` : les 159 propositions depuis le début. Voir 2.2 |
| `actifs` | `[{symbole, nom, prix, var_24h, var_7j}]` : les 20 cryptos et leur prix à l'instant de l'instantané (point de départ du prix « en direct » simulé). `var_24h` et `var_7j` sont des fractions (0,021 = +2,1 %) calculées comme le prix : clôture de la dernière bougie terminée, 24 heures et 7 jours avant l'instant du calcul ; `null` si le prix de départ manque. Onglet Marchés et aperçu de l'Accueil. **Ce sont des prix du calcul, pas des prix en direct.** |
| `signaux_actifs` | `{symbole: {compte, lectures}}` : les 10 signaux de chacun des 20 actifs, pour le dernier jour (écran Signaux, sélecteur d'actif) |
| `catalogue` | les 10 signaux : `id, nom, famille, role, preuve, niveau` ("B" pour tous ; aucun n'est "A") |
| `ecartes` | les signaux écartés : `nom, pourquoi, niveau` |
| `bilans` | `{"30": …, "90": …, "all": …}` : voir 2.3 |
| `messages` | la boîte de réception : voir 2.4 |
| `alertes` | `types` (6 : `id, label, note, portee`), `prefs_defaut` ({alertes: tout `false`, calme: true}), `calme` {debut 22, fin 8} |
| `assistant` | voir 2.5 |
| `levier_regles` | les 5 règles sur le levier (texte) |
| `apprendre` | `replay` (7 jours inventés : `prix`, `stop`, `texte`), `replay_note`, `simulateur` ({risque_min 0.25, risque_max 3, pas 0.25, defaut 0.25, trajets 500, groupes 25, titre, note}) |

### 2.1 Un jour (`jours[i]`)

`jour` ("2026-11-18"), `jour_txt` ("18 nov."), `instant` (UTC), `jour_donnees` (dernier jour clos utilisé), `calcule_txt` ("Calculée le 18 nov. à 09:00 · valable jusqu'à 15:00"
s'il y a une proposition, sinon "Calcul du 17 déc. à 09:00"), `propositions` (ids de `trades`), `aucun_trade` (booléen), `nb_declencheurs`,
`blocages` (textes : une proposition écartée parce que quatre positions sont déjà prises, etc.), `raisons` (jour sans trade : `[{etat, label}]`, 3 lignes),
`marche` {btc, fear_greed, fear_greed_source, regime ("baissier"/"haussier"/"indisponible"), sth}, `bandeau` {regime, titre, ligne, detail} (le bandeau dépliable de l'écran du jour),
`expirees` (ids des propositions expirées depuis le calcul précédent : la ligne grise « Expirée le … à 15:00 »),
et pour un jour sans trade `reference` {actif "BTC", compte, lectures} (les signaux de BTC, utilisés par « Demander à l'IA pourquoi »).
Dans la démonstration, le jour courant (17 déc.) n'a **pas** de trade : la page propose « Jour avec trade » (le dernier jour qui en a un : 18 nov.) et « Jour sans trade », plus un choix du jour parmi les 45.

### 2.2 Un trade (`trades[id]`)

`id` ("20261118-BNB-T" : jour de calcul, actif, déclencheur T ou M), `actif`, `nom`, `sens` ("achat"), `declencheur` ("T"/"M"), `niveau` ("B"), `cree_le`/`cree_txt`, `jour`, `expire_le`/`expire_txt` ("15:00"),
`statut` : **`proposee`** (en attente d'entrée), **`ouvert`**, **`termine`** (sorti), **`expiree`** (prix d'entrée jamais atteint avant 15:00 : ni gain ni perte),
`entree`, `entree_immediate`, `prix_au_calcul`, `stop_initial`, `stop_actuel`, `distance_stop` (fraction), `atr`, `k_atr`, `frais_r`, `risque` (0.0025 = 0,25 % du capital : **pour le bilan seulement, jamais affiché comme montant**),
`reducteurs`, `prix_entree`, `entre_le`, `r_net` (R net de frais, ou null), `sortie` ({prix, motif "stop"/"stop_suiveur", gap, r_brut, frais_r, r_net, instant, txt} ou null), `expiree_le`/`expiree_txt`,
`compte` {pour, neutre, contre, indisponible}, `signaux` ([[id, etat]] dans l'ordre du catalogue), `duree_prevue_jours`, `etapes` ([{quand, texte}] : l'histoire du trade),
`serie` (le graphique), et, **pour les 70 derniers jours seulement et les trades vivants**, `lectures` ([{id, etat, detail, source}]) et `instrument` ({instrument "comptant", raison, levier_max, distance_liquidation, funding_30j_r, funding_duree_r, liquidation_sur_stop, duree_prevue_jours}).
Les trades plus anciens n'ont que `signaux` (pas de texte de détail) : l'écran Historique n'en montre que la ligne de signaux, ce qui suffit.

`serie` : `debut` ("2026-10-24", le jour de la première bougie), `bougies` (une par jour consécutif, `[ouverture, haut, bas, clôture]` ou `null`), `derniere_partielle` (la dernière bougie n'est pas finie : la tracer autrement),
`i_creation` (index du jour de la proposition), `i_entree`, `i_sortie` (index du jour d'entrée / de sortie ou d'expiration, ou null), `stops` (`[[index, niveau]]` : le stop depuis l'entrée ; chaque ligne = un changement ; jamais abaissé).
Les 23 bougies avant `i_creation` sont les jours clos qui ont servi au calcul ; après lui, ce qui s'est passé.

Signaux : `etat` ∈ **"Pour", "Neutre", "Contre", "Risque", "Indisponible"**. « Risque » (la volatilité) ne vote pas : c'est un réglage de taille, jamais un argument pour ou contre.
« Ce qui soutient (n) » = les "Pour" ; « Ce qui contredit (n) » = les "Contre" ; les "Neutre" et "Indisponible" vont dans un troisième bloc replié. `source` vaut "calcul sur les prix" ou "simulé" (ou le nom d'une source réelle, avec sa date : « BGeometrics (bitcoin-data.com), valeur du 17/12/2026 (6 jours avant le calcul) », « Deribit, future BTC-26MAR27 à 92 jours (approximation des futures du CME) ») : **toujours l'afficher**.

### 2.3 Un bilan (`bilans["30"|"90"|"all"]`)

`periode`, `libelle`, `propositions`, `n` (trades terminés), `gagnes`, `perdus`, `taux` (fraction), `marge` ([bas, haut], Wilson 95 %), `marge_texte` ("marge : 29 à 47 %"), `total_r`, `capital_pct`, `gain_moyen_r`, `perte_moyenne_r`, `pire_repli_r`, `expirees`, `non_terminees`,
`courbe` ([{i, cum, id, actif, r, sortie_le, entre_le}] : le total cumulé en R trade après trade), `trop_peu` (booléen : moins de 100 trades), `texte_resume`, `texte_trop_peu` (à afficher si `trop_peu`), `texte_bilan`,
`sante` ([{declencheur, nom, total_r, n, sur (100), barre (0 à 1 : max(0, min(1, −total/41))), seuil_r, suspendu, note}] : une barre par signal déclencheur ; « n trades sur 100 · suspendu au-delà de −41 R »).
**Le taux de réussite s'affiche toujours avec sa marge**, et avec « Trop peu de trades pour conclure » tant que `trop_peu` est vrai.

### 2.4 Un message (`messages[i]`)

`id`, `type` (new, raise, stop, exp, suspend, digest), `portee` ("tous" ou "suivis" : seuls ceux qui suivent le trade reçoivent les `raise` et `stop`), `cree_le`, `groupe`, `titre`, `corps`, `trade` (id ou null),
`vers` ({onglet: "today"|"history", jour, trade, vue: "list"|"bilan", periode}) : où mène un clic sur le message. `"today"` ouvre l'**Accueil** (l'ancien écran « Aujourd'hui » y est fusionné) : l'identifiant est gardé tel quel pour ne pas changer le journal des messages ni les alertes déjà envoyées.
Boîte de réception d'un client : les messages de portée « tous » + ceux de portée « suivis » dont le trade est suivi, du plus récent au plus ancien. Les réglages d'alerte **ne cachent rien** dans la boîte : ils ne règlent que les alertes du téléphone.
« Lu / non lu » est un confort par client : `localStorage`.

### 2.5 L'assistant

`assistant` : `avertissement` (« Vous parlez à une IA… », toujours en tête), `note` (d'où viennent les réponses : « composées à partir des données du jour, sans modèle de langage connecté » : à afficher), `questions` ({id: libellé}), `contextes` ({today: [ids], proposal: [ids], history: [ids]} : les questions prêtes selon l'écran),
`motifs` ([[motif, regex]] : classement d'une question libre ; **le texte est d'abord normalisé** : minuscules, accents retirés, apostrophes et traits d'union remplacés par des espaces, espaces multiples réduits ; premier motif qui correspond), `inconnue` (réponse quand rien ne correspond),
`reponses` {`trade`: {id: {motif: texte}} (seulement les trades qui ont `lectures`), `jour`: {"2026-12-17": {motif: texte}} (jours sans trade), `bilan`: {"30"|"90"|"all": {motif: texte}}}.
Contexte « proposal » → `reponses.trade[id]` ; « today » (jour sans trade) → `reponses.jour[jour]` ; « history » → `reponses.bilan[periode]`. Un motif absent du contexte → `inconnue`.
Le motif « buy » (« dois-je acheter ? ») reçoit toujours le refus de conseil personnel. **Aucune réponse ne dit d'acheter, de vendre, combien investir ou quel levier prendre.**
Aucun appel réseau : l'assistant fonctionne avec l'instantané seul. (`POST /api/assistant` existe pour un client externe ou un futur modèle de langage.)

## 3. Règles que l'interface doit respecter (documents du projet)

- **Dix signaux, tous de niveau B, aucun de niveau A.** Le dire (« Dix signaux à preuve partielle (niveau B). Aucun n'a une preuve robuste (niveau A). »). Le niveau s'affiche partout où un signal ou un trade apparaît (« Preuve B »).
- **Aucun montant, aucune taille de position, aucun levier préremplis.** « Taille de position : masquée tant qu'un juriste ne l'a pas validée. » Le levier n'est jamais un réglage : seulement les règles (`levier_regles`) et l'instrument du trade (« Comptant, sans levier » quand la durée prévue dépasse deux semaines). Pas de vente à découvert (drapeau faux). **L'application ne passe aucun ordre** : le dire sur l'écran du détail.
- Un trade = entrée, stop de sécurité, **pas d'objectif de gain** (« Sortie : un stop qui suit la hausse, sans objectif fixe »). Le stop ne baisse jamais.
- Résultats en **R net de frais** (1 R = le montant risqué sur un trade). Les propositions expirées ne comptent ni gain ni perte. Réel et simulé ne se mélangent pas : toute donnée fictive est marquée comme telle (`meta.donnees`, `textes.donnees_fictives`, `source: "simulé"`).
- Historique : « Chaque proposition est enregistrée à sa création, puis ni modifiée ni effacée. » ; l'état du registre (`meta.registre`) est visible (« Registre intact · 6 545 lignes »).
- Calcul à 09:00 (Paris), proposition valable jusqu'à 15:00, résumé le dimanche à 08:00. Heures calmes 22:00–08:00.
- **Notifications : six types, tous désactivés au départ ; la permission du navigateur ne se demande qu'après un geste** (jamais au chargement). Texte neutre ; rien les jours sans trade ; aucune alerte de prix ; une seule alerte par calcul.
- **À ne pas ajouter** : alertes de prix fréquentes, points, tirages, classements d'utilisateurs, montant ou levier préremplis, objectifs de gain, compte à rebours pressant, couleurs rouge/vert pour gain/perte.
- Graphique : zones « gain » (au-dessus de l'entrée), « perte possible » (entre l'entrée et le stop), « sous le stop » (trade fini) ; **bleu et orange, jamais rouge et vert** ; entrée en trait plein, stop en pointillé, pas d'objectif ; bougie creuse = jour de hausse, pleine = jour de baisse. Texte ≥ 4,5:1 de contraste, traits ≥ 3:1, couleur jamais seule (forme, texte ou motif en plus).
- Prix « en direct » : **simulé** (dit comme tel), au plus 1 mise à jour par seconde, bouton Pause/Reprendre, ni clignotement ni son, arrêté quand la page est cachée ; il ne change jamais l'entrée ni le stop.
- Mise en page : < 600 px : 5 onglets en bas (Accueil, Marchés, Signaux, Historique, Apprendre) ; 600–1 024 px : liste + détail ; > 1 024 px : liste + détail + assistant à droite.

## 4. Les cinq écrans

La maquette de référence (jetons, textes, structure) : `/tmp/claude-0/-home-claude/442dd8d6-d36b-5232-a17c-5e3e1e931bcb/scratchpad/maquette/project/Main.dc.html`.
**Accueil** (l'écran du jour : bienvenue et résultat du calcul, régime du marché, une carte par proposition ou « Aucun trade aujourd'hui » et ses raisons, proposition écartée, expirées, une seule invitation aux alertes, aperçu des marchés, outils, mode d'emploi en trois étapes, ce que l'application ne fait pas ; il suit le jour choisi) → **Détail** (prix, graphique, « Et si le prix allait à… », ce qui soutient / contredit, instrument, suivre, assistant) ;
**Marchés** (les 20 cryptos, prix du dernier calcul et variation sur 24 h ou 7 jours ; toucher une ligne ouvre ses signaux) ;
**Signaux** (10 signaux, filtres, cartes dépliables, signaux écartés, choix de l'actif parmi 20) ; **Historique** (propositions regroupées par mois avec un résumé en haut, ou un jour calculé par ligne tant qu'il n'y a aucune proposition ; bilan, périodes, filtres, lignes dépliables avec graphique, courbe, barres de santé) ; **Apprendre** (« Simuler le risque » et « Rejouer une semaine »).
Feuilles : **assistant IA** et **notifications** (reçues / réglages).

## 5. Routes du serveur (`appli/serveur.py`)

| Route | Rôle |
|---|---|
| `GET /` et fichiers de `web/` | l'interface (en-têtes de sécurité, pas de cache pour `index.html` et `sw.js`) |
| `GET /api/instantane` | l'instantané (ETag ; `304` si inchangé) |
| `GET /api/sante` | `{ok, version_appli, version_regle, mode, donnees, dernier_calcul, registre: {ok, lignes, tete}}` |
| `POST /api/assistant` | corps `{texte?, question?, trade?, jour?, periode?}` → `{reponse, motif, source: "composee"}` ; texte limité à 500 caractères ; la réponse passe par `verifier_reponse` |
| `GET /api/client/{cid}` | `{suivis: [ids], reglages: {alertes: {…}, calme: bool}}` (réglages par défaut : tout désactivé) |
| `PUT /api/client/{cid}/reglages` | corps = réglages ; nettoyés par `prefs_valides` ; renvoie les réglages retenus |
| `PUT /api/client/{cid}/suivis/{trade}` · `DELETE …` | suivre / ne plus suivre (le trade doit exister) ; `204` |
| `POST /api/client/{cid}/push` | corps = abonnement Web Push du navigateur ; `204` (enregistré ; l'envoi réel n'a lieu que si `pywebpush` est installé) |
| `GET /api/push/cle` | `{cle_publique}` (VAPID, créée au premier lancement) ; `404` si indisponible |

`cid` : `^[A-Za-z0-9_-]{8,64}$`, tiré au hasard par la page au premier lancement (`localStorage`). Aucune authentification, aucune donnée personnelle : le serveur ne sait rien d'une personne.
Le « maintenant » de la démonstration ne dépasse jamais la fin du marché fictif (`meta.genere_le`).
