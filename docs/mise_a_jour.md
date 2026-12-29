# Mise à jour automatique

Ce guide dit pourquoi la page publiée ne bouge pas aujourd'hui, ce qui est prêt pour qu'elle se mette à jour chaque jour avec des données réelles, ce qu'il reste à faire de votre côté, et ce qui n'a pas été vérifié.

## Pourquoi les jours n'avancent pas aujourd'hui

- Les données de la page publiée sont **inventées** : un marché simulé (`appli/donnees/marche_fictif.py`) qui s'arrête au 17 décembre 2026. Le dernier trade proposé date du 18 novembre 2026.
- Rien ne tourne chaque jour : la page publiée est un fichier. Le plan gratuit de Claude n'a pas de tâche planifiée.
- La page compare le dernier jour calculé à la date réelle à Paris et le dit (« Dernier calcul : 17 déc. », voir `docs/interface.md`). Elle ne fabrique jamais de nouveau jour.
- Un jour sans proposition est normal : la simulation a donné 159 propositions pour 1 082 calculs (environ 15 %).

## Ce qui est prêt, et ce qui a été essayé

| Pièce | Rôle |
|---|---|
| `appli/donnees/reel.py` | prix à l'heure des 20 actifs (Coinbase Exchange, sauf TRX : KuCoin, en USDT) et indice Fear & Greed (alternative.me). Une heure sans échange devient une bougie plate. Arrêt net si un actif manque, commence trop tard ou a des bougies trop anciennes |
| `appli/mise_a_jour.py` | un passage : télécharge, fait les calculs de 09:00 (Paris) qui manquent, fait avancer les trades, vérifie la chaîne du journal, écrit l'instantané. `--verifier` teste les sources sans rien calculer |
| `.github/workflows/verifier_sources.yml` | à lancer d'abord, à la main : dit si les sources répondent depuis GitHub et quelles bourses cotent les 20 actifs |
| `.github/workflows/mise_a_jour.yml` | tous les jours vers 09:20 à Paris, et à la demande : calcule, enregistre `donnees/journal.db`, met la page en ligne sur GitHub Pages |

`tests/test_reel.py` joue les API avec de fausses réponses bâties sur le marché fictif (`tests/faux_coinbase.py`). Cela prouve la logique de ce côté-ci, pas que les sources répondent ainsi.

**Essayé depuis GitHub les 22 et 23 décembre 2026** (comptes rendus dans `donnees/`) : Coinbase répond et cote 19 des 20 actifs (pas TRX, lu chez KuCoin) ; alternative.me répond ; Binance refuse les serveurs américains (HTTP 451). Le premier passage complet s'est terminé sans erreur, le journal est créé et sa chaîne se vérifie, et l'essai à blanc a rejoué le calcul du 22 décembre sur les prix réels : 0 déclencheur ce jour-là, donc aucun trade. 42 heures sur environ 200 000 (20 actifs × 420 jours × 24 h) n'avaient pas de bougie, 4 au plus pour un même actif, et ont été remplacées par un prix plat.

**Depuis** : le premier calcul enregistré date du 23 décembre 2026 (09:00 à Paris, aucune proposition), ceux des 24 et 25 décembre ont suivi, et la page est en ligne sur GitHub Pages (dépôt public). Les calculs des 23, 24 et 25 décembre n'ont que les prix et Fear & Greed. **Le premier calcul avec les dix signaux est celui du 26 décembre à 09:00 (08:05 UTC)** : les cinq sources hors prix ont répondu (4 requêtes à BGeometrics), aucune proposition ce jour-là. Le passage suivant, à 08:53 UTC, a repris la lecture du fichier sans rien demander. Valeurs lues pour le jour clos du 25 décembre : coût des détenteurs récents 58 101 $ (valeur du 19 décembre) pour un bitcoin à environ 49 500 $, donc régime baissier ; prix réalisé 49 801 $ ; pertes de 7 jours 10,7 Md$ sous un seuil de 20,9 Md$ ; 54 % de l'offre en profit ; funding 2,1 % par an ; open interest à 58 % de son maximum ; basis 3,3 % par an (sous les 4 % : contre). Comptes rendus : `donnees/dernier_calcul.txt`, `donnees/hors_prix.json`, `donnees/lecture_hors_prix.txt`. **Pas encore essayé** : l'affichage de la page sur un vrai iPhone, et une journée où un des signaux ne répond pas. Pour relire les sources à la demande sans rien enregistrer : Actions, « Vérifier les sources de données », Run workflow, case « Lire aussi les cinq signaux hors prix » cochée (4 des 15 requêtes gratuites du jour).

## Ce que vous faites (depuis l'iPhone)

1. Créer un compte GitHub gratuit.
2. Le relier à Claude : `claude.ai/customize/connectors/integration-github`.
3. Créer un dépôt vide (« New repository », sans README) et donner son nom.

Je l'ajoute à la session et j'y envoie le code (fait le 22 décembre 2026 : l'envoi marche depuis mon espace de travail). Puis :

4. **Rendre le dépôt public** : Settings, tout en bas, « Danger Zone », « Change repository visibility ». GitHub Pages gratuit n'accepte que les dépôts publics ; les plans payants l'acceptent en privé. Le code, ce guide, le journal et la page deviennent lisibles par quiconque connaît l'adresse. Il n'y a aucun mot de passe ni clé dedans.
5. Dans le dépôt : Settings, Pages, Source : **GitHub Actions**.
6. Onglet Actions, « Vérifier les sources de données », Run workflow. Le résultat est un tableau sur la page de l'exécution **et** dans le fichier `donnees/verification_sources.txt` du dépôt, que je lis moi-même. Le même lancement rejoue ensuite à blanc le calcul d'hier sur les prix réels (`python -m appli.mise_a_jour --essai`, journal en mémoire, rien n'est enregistré ni publié) et écrit ce que le moteur en fait dans `donnees/essai_a_blanc.txt`. Il écrit aussi `donnees/etat_github.txt` : le dépôt est-il public, et GitHub Pages est-il activé ? Si une source ne suffit pas pour un des 20 actifs, il faudra une autre bourse pour cet actif (l'actif ne sera jamais retiré en silence).
7. Onglet Actions, « Mise à jour quotidienne », Run workflow, **après 09:30 heure de Paris** (avant, il n'y a pas encore de calcul du jour et rien n'est publié). L'adresse de la page est dans le résultat du job « deploiement ». Le compte rendu du passage est aussi dans `donnees/dernier_calcul.txt`, y compris en cas d'échec, et celui de la mise en ligne dans `donnees/dernier_deploiement.txt` (calcul et déploiement réussis ou non, étapes du calcul, ce que GitHub sait de Pages, adresse de la page, et ce que la page publiée répond : code HTTP, titre, mode, dernier jour qu'elle affiche, nombre de scripts de la page réellement servis, présence de l'écran d'accueil et de l'écran de bienvenue, images de lancement de l'iPhone servies, ce qui confirme que la version en ligne est la nouvelle). `donnees/preparation.txt` garde le compte rendu de la préparation de la page.
8. Ensuite, tout se fait seul, une fois par jour (deux déclenchements, 07:20 et 08:20 UTC, dont un seul calcule).

Si une exécution échoue, GitHub vous écrit. Je peux relire `donnees/dernier_calcul.txt` ou `donnees/verification_sources.txt` dans le dépôt ; si le fichier manque, copiez ici les lignes en rouge de l'exécution.

## Ce que la page montre avec des données réelles

- Libellé « Données réelles · règle non validée ». Plus aucun « simulé », « fictif » ni « démonstration ». Pas de prix en direct inventé : le prix reste celui du calcul.
- Règle **v1.1-gratuit** depuis le 25 décembre 2026 (les calculs des 23 et 24 décembre, faits avec les prix et Fear & Greed seulement, restent au journal sous la règle **v1.0-prix**), mode **direct** : le bilan est à part et ne se mêle jamais à celui de la simulation.
- Le journal **commence le jour du premier passage** : rien n'est rejoué dans le passé. Pendant des mois, le bilan dira « Trop peu de trades pour conclure » (moins de 100).
- Avis de retard : un jour d'écart n'est signalé qu'à partir de midi (le calcul vient après minuit) ; deux jours d'écart, toujours.

## Les dix signaux, et d'où vient chacun

| Signal | Source | Retard, approximation |
|---|---|---|
| tendance, momentum, taille selon la volatilité, classement | les prix de Coinbase (TRX : KuCoin) | aucun |
| Fear & Greed | alternative.me (source citée comme ses conditions l'exigent) | aucun |
| `sth` : coût des détenteurs récents | BGeometrics (bitcoin-data.com), offre gratuite | **environ une semaine** : l'offre gratuite diffère les sept derniers jours. La page affiche « valeur du 17/12/2026 (6 jours avant le calcul) » |
| `mvrv` : prix réalisé (donc MVRV) | BGeometrics | une semaine, comme ci-dessus |
| `losses` : pertes réalisées et offre en profit | BGeometrics | un jour. Les pertes des 7 derniers jours sont comparées au 95e centile des 365 sommes de 7 jours qui précèdent ; l'offre est estimée d'après le calendrier d'émission du bitcoin (à refaire après le halving d'avril 2028) |
| `basis` | Deribit : future daté le plus proche de trois mois | **approximation** : les seuils de la règle (4 % et 8 %) viennent des futures du CME, pas de Deribit |
| `fund` : funding et open interest | OKX (funding, moyenne des trois derniers versements) et archives publiques de Binance (open interest de BTCUSDT) | l'open interest est celui de **Binance seulement**, comparé à son maximum sur 365 jours |

Chaque lecture garde sa source et sa date, et la page les affiche. Un signal dont la source ne répond pas, ou répond d'une forme imprévue, reste « Indisponible » ce jour-là et n'entre pas dans le calcul : rien n'est jamais inventé ni repris d'un autre jour.

**Une seule lecture par jour.** L'offre gratuite de BGeometrics est limitée à 10 requêtes par heure et 15 par jour ; une lecture complète en coûte 4. Le premier passage de chaque jour (UTC) lit les sources et garde le résultat dans `donnees/hors_prix.json` ; les passages suivants du même jour le reprennent sans rien demander. Un signal qui manquait à la première lecture est relu au passage suivant, les autres non. Le fichier garde aussi la lecture du dernier calcul après minuit UTC, quand le jour clos a changé mais que le calcul suivant n'a pas encore eu lieu : la page continue d'afficher les cinq signaux de ce calcul au lieu de les perdre jusqu'au matin. Le contrôle des sources (`--essai`) ne les lit pas, pour ne pas dépenser ces 15 requêtes ; `--essai --avec-hors-prix` les lit.

**Conditions de BGeometrics** (lues le 25 décembre 2026 : bgeometrics.com/terms) : la clé gratuite est pour des projets personnels, de recherche et d'évaluation ; la collecte automatique est permise dans les limites de débit ; la redistribution de ses données ou séries (flux, historique téléchargeable) est réservée à ses plans professionnels. Je n'y ai pas vu de réponse claire sur une page publique qui affiche leurs valeurs. Ce que le programme en fait : il n'écrit ni ne publie aucune série, seulement la valeur du jour avec sa source, et la page porte `noindex`. Mais le dépôt est public et le journal garde, jour après jour, ce qui a servi aux calculs : si vous partagez la page largement ou en tirez un revenu, il faut un plan payant, ou retirer ces trois signaux.

Conséquences :
- Le coût des détenteurs récents est lu : quand le bitcoin est dessous (le cas le 24 décembre : 48 200 $ pour un coût de 58 400 $), le régime est « baissier », le risque par trade est divisé par deux et la règle écarte davantage de propositions. **L'intégration rend l'application plus prudente, pas plus active.**
- Les filtres MVRV, pertes réalisées, funding avec open interest et basis jouent de nouveau, avec les approximations ci-dessus.
- Le taux de réussite de la simulation (37,8 % sur un marché inventé) ne s'applique pas à cette règle, dont les seuils n'ont pas été validés sur l'historique réel.

## Limites et points ouverts

- **Public** : le dépôt est public (Pages est gratuit pour les dépôts publics), donc propositions et journal sont visibles par qui connaît l'adresse.
- **Journal** : fichier SQLite enregistré dans le dépôt après chaque calcul. Les anciennes lignes ne changent jamais (un test le vérifie) ; une chaîne d'empreintes sha256 détecte toute altération et arrête la publication.
- **Charge** : environ 700 requêtes publiques par passage (420 jours de bougies, 20 actifs, lots de 300 heures), avec une pause de 0,12 s entre deux. Quelques minutes. La première lecture de la journée y ajoute 4 requêtes à BGeometrics, 2 à Deribit et OKX et 365 petits fichiers d'archive de Binance.
- **Heure** : le cron de GitHub est en UTC. Deux déclenchements (07:20 et 08:20 UTC) couvrent l'heure d'été et l'heure d'hiver ; un test vérifie que l'un des deux tombe entre 09:00 et midi à Paris toute l'année. GitHub peut retarder, voire sauter, un déclenchement : le passage suivant refait les jours manqués avec les données de l'époque, sans regard vers le futur.
- **Dépôt inactif** : GitHub désactive parfois les déclenchements planifiés d'un dépôt resté inactif (durée non confirmée). Si les jours cessent d'avancer, réactivez le workflow dans l'onglet Actions.
- **Pannes** : une panne de Fear & Greed ne bloque pas le calcul (le signal est « Indisponible »). Une panne des prix l'arrête et rien n'est publié.
- **Pas fait** : le basis du CME lui-même (Deribit n'en est qu'une approximation), l'open interest de tout le marché (Binance seulement), des données on-chain sans retard d'une semaine (plan payant de BGeometrics) ; alertes poussées sur le téléphone ; rejeu des signaux sur l'historique réel (nécessaire avant de traiter une proposition comme fiable) ; bourse de repli automatique si KuCoin ne répondait plus pour TRX.
- **TRX** : Coinbase ne le cote pas (contrôle du 22 décembre 2026 : Kraken, Bitstamp, OKX et KuCoin le cotent). Son prix vient de KuCoin, qui sert des bougies à l'heure sur plusieurs mois (Kraken n'en garde que 720). Il est en USDT, pas en dollars : l'écart est faible, mais ce n'est pas le même prix que les 19 autres. KuCoin ne sert pas les résidents américains pour le trading ; on ne lit ici que des prix publics, depuis un serveur de GitHub. Si KuCoin refuse (HTTP 403 ou 451), le passage s'arrête avec un message clair.
- **Actifs récents et trous de données** : les vraies bougies de BNB chez Coinbase commencent le 22 octobre 2025 (426 jours au 22 décembre 2026) ; une bougie isolée du 1er octobre précède trois semaines de vide. Le recul demandé est donc de 420 jours : 400 pour les indicateurs, 20 de marge pour rattraper des passages manqués. Avec 460 jours, le premier essai réel a échoué sur BNB (compte rendu du 22 décembre 2026) ; avec 430, le contrôle des sources le signalait encore. Un actif plus récent encore, ou que sa bourse ne cote pas, arrête le passage ; le compte rendu les liste tous d'un coup. Les heures sans échange deviennent des bougies plates, mais jamais plus de 72 heures de suite ni plus de 5 % du total par actif : au-delà, le passage s'arrête et dit où est le trou, plutôt que de laisser croire à un marché immobile.
- **Relance à chaque envoi de code** : un envoi dans `appli/`, `web/` ou `outils/` relance le passage (et un envoi dans `appli/donnees/` ou `appli/mise_a_jour.py` relance aussi le contrôle des sources). La page se met à jour sans clic, et les comptes rendus du dépôt disent si la correction a marché. Les envois du robot lui-même ne relancent rien.

## Autres voies

- **Tâche planifiée Claude** : demande un plan payant (non disponible sur le plan gratuit) et l'accès réseau aux sources de données.
- **Un ordinateur ou un serveur qui reste allumé** : `python -m appli.mise_a_jour` chaque jour (cron, planificateur de tâches), puis `outils/preparer_hebergement.py` et une mise en ligne du dossier `dist/site/`.
- **Faire avancer la simulation avec le calendrier** : non retenu. Ce serait des jours et des trades inventés présentés comme ceux du jour.
