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

**Pas encore essayé** : le premier calcul enregistré au journal (celui de 09:00 à Paris, fait par le déclenchement de 09:20), la mise en ligne sur GitHub Pages (le dépôt est privé et Pages n'est pas activé : `donnees/etat_github.txt`), et l'affichage de la page avec ces données sur un vrai iPhone.

## Ce que vous faites (depuis l'iPhone)

1. Créer un compte GitHub gratuit.
2. Le relier à Claude : `claude.ai/customize/connectors/integration-github`.
3. Créer un dépôt vide (« New repository », sans README) et donner son nom.

Je l'ajoute à la session et j'y envoie le code (fait le 22 décembre 2026 : l'envoi marche depuis mon espace de travail). Puis :

4. **Rendre le dépôt public** : Settings, tout en bas, « Danger Zone », « Change repository visibility ». GitHub Pages gratuit n'accepte que les dépôts publics ; les plans payants l'acceptent en privé. Le code, ce guide, le journal et la page deviennent lisibles par quiconque connaît l'adresse. Il n'y a aucun mot de passe ni clé dedans.
5. Dans le dépôt : Settings, Pages, Source : **GitHub Actions**.
6. Onglet Actions, « Vérifier les sources de données », Run workflow. Le résultat est un tableau sur la page de l'exécution **et** dans le fichier `donnees/verification_sources.txt` du dépôt, que je lis moi-même. Le même lancement rejoue ensuite à blanc le calcul d'hier sur les prix réels (`python -m appli.mise_a_jour --essai`, journal en mémoire, rien n'est enregistré ni publié) et écrit ce que le moteur en fait dans `donnees/essai_a_blanc.txt`. Il écrit aussi `donnees/etat_github.txt` : le dépôt est-il public, et GitHub Pages est-il activé ? Si une source ne suffit pas pour un des 20 actifs, il faudra une autre bourse pour cet actif (l'actif ne sera jamais retiré en silence).
7. Onglet Actions, « Mise à jour quotidienne », Run workflow, **après 09:30 heure de Paris** (avant, il n'y a pas encore de calcul du jour et rien n'est publié). L'adresse de la page est dans le résultat du job « deploiement ». Le compte rendu du passage est aussi dans `donnees/dernier_calcul.txt`, y compris en cas d'échec, et celui de la mise en ligne dans `donnees/dernier_deploiement.txt` (calcul et déploiement réussis ou non, étapes du calcul, ce que GitHub sait de Pages, adresse de la page, et ce que la page publiée répond : code HTTP, mode, dernier jour qu'elle affiche). `donnees/preparation.txt` garde le compte rendu de la préparation de la page.
8. Ensuite, tout se fait seul, une fois par jour (deux déclenchements, 07:20 et 08:20 UTC, dont un seul calcule).

Si une exécution échoue, GitHub vous écrit. Je peux relire `donnees/dernier_calcul.txt` ou `donnees/verification_sources.txt` dans le dépôt ; si le fichier manque, copiez ici les lignes en rouge de l'exécution.

## Ce que la page montre avec des données réelles

- Libellé « Données réelles · règle non validée ». Plus aucun « simulé », « fictif » ni « démonstration ». Pas de prix en direct inventé : le prix reste celui du calcul.
- Règle **v1.0-prix**, mode **direct** : le bilan est à part et ne se mêle jamais à celui de la simulation.
- Le journal **commence le jour du premier passage** : rien n'est rejoué dans le passé. Pendant des mois, le bilan dira « Trop peu de trades pour conclure » (moins de 100).
- Avis de retard : un jour d'écart n'est signalé qu'à partir de midi (le calcul vient après minuit) ; deux jours d'écart, toujours.

## Cinq signaux sur dix

- **Lus** : tendance, momentum, taille selon la volatilité, classement (ces quatre-là n'ont besoin que des prix), et Fear & Greed (alternative.me, dont la source est citée comme ses conditions l'exigent).
- **« Indisponibles », donc hors du calcul** : coût moyen des détenteurs récents, prix réalisé et MVRV, pertes réalisées, funding avec open interest, base CME. Aucune source gratuite connue. Le funding demande en plus un an d'historique d'open interest.

Conséquences :
- Le régime de marché s'affiche « indisponible » : la règle ne réduit plus le risque en marché baissier.
- Les filtres qui peuvent écarter une proposition (MVRV, pertes réalisées, funding, base CME) ne jouent plus. La règle est moins sélective : beaucoup de propositions n'est pas un bon signe.
- Le taux de réussite de la simulation (37,8 % sur un marché inventé) ne s'applique pas à cette règle.

## Limites et points ouverts

- **Public** : le dépôt est public (Pages est gratuit pour les dépôts publics), donc propositions et journal sont visibles par qui connaît l'adresse.
- **Journal** : fichier SQLite enregistré dans le dépôt après chaque calcul. Les anciennes lignes ne changent jamais (un test le vérifie) ; une chaîne d'empreintes sha256 détecte toute altération et arrête la publication.
- **Charge** : environ 700 requêtes publiques par passage (420 jours de bougies, 20 actifs, lots de 300 heures), avec une pause de 0,12 s entre deux. Quelques minutes.
- **Heure** : le cron de GitHub est en UTC. Deux déclenchements (07:20 et 08:20 UTC) couvrent l'heure d'été et l'heure d'hiver ; un test vérifie que l'un des deux tombe entre 09:00 et midi à Paris toute l'année. GitHub peut retarder, voire sauter, un déclenchement : le passage suivant refait les jours manqués avec les données de l'époque, sans regard vers le futur.
- **Dépôt inactif** : GitHub désactive parfois les déclenchements planifiés d'un dépôt resté inactif (durée non confirmée). Si les jours cessent d'avancer, réactivez le workflow dans l'onglet Actions.
- **Pannes** : une panne de Fear & Greed ne bloque pas le calcul (le signal est « Indisponible »). Une panne des prix l'arrête et rien n'est publié.
- **Pas fait** : funding et open interest, base CME, données on-chain ; alertes poussées sur le téléphone ; rejeu des signaux sur l'historique réel (nécessaire avant de traiter une proposition comme fiable) ; bourse de repli automatique si KuCoin ne répondait plus pour TRX.
- **TRX** : Coinbase ne le cote pas (contrôle du 22 décembre 2026 : Kraken, Bitstamp, OKX et KuCoin le cotent). Son prix vient de KuCoin, qui sert des bougies à l'heure sur plusieurs mois (Kraken n'en garde que 720). Il est en USDT, pas en dollars : l'écart est faible, mais ce n'est pas le même prix que les 19 autres. KuCoin ne sert pas les résidents américains pour le trading ; on ne lit ici que des prix publics, depuis un serveur de GitHub. Si KuCoin refuse (HTTP 403 ou 451), le passage s'arrête avec un message clair.
- **Actifs récents et trous de données** : les vraies bougies de BNB chez Coinbase commencent le 22 octobre 2025 (426 jours au 22 décembre 2026) ; une bougie isolée du 1er octobre précède trois semaines de vide. Le recul demandé est donc de 420 jours : 400 pour les indicateurs, 20 de marge pour rattraper des passages manqués. Avec 460 jours, le premier essai réel a échoué sur BNB (compte rendu du 22 décembre 2026) ; avec 430, le contrôle des sources le signalait encore. Un actif plus récent encore, ou que sa bourse ne cote pas, arrête le passage ; le compte rendu les liste tous d'un coup. Les heures sans échange deviennent des bougies plates, mais jamais plus de 72 heures de suite ni plus de 5 % du total par actif : au-delà, le passage s'arrête et dit où est le trou, plutôt que de laisser croire à un marché immobile.
- **Relance à chaque envoi de code** : un envoi dans `appli/`, `web/` ou `outils/` relance le passage (et un envoi dans `appli/donnees/` ou `appli/mise_a_jour.py` relance aussi le contrôle des sources). La page se met à jour sans clic, et les comptes rendus du dépôt disent si la correction a marché. Les envois du robot lui-même ne relancent rien.

## Autres voies

- **Tâche planifiée Claude** : demande un plan payant (non disponible sur le plan gratuit) et l'accès réseau aux sources de données.
- **Un ordinateur ou un serveur qui reste allumé** : `python -m appli.mise_a_jour` chaque jour (cron, planificateur de tâches), puis `outils/preparer_hebergement.py` et une mise en ligne du dossier `dist/site/`.
- **Faire avancer la simulation avec le calendrier** : non retenu. Ce serait des jours et des trades inventés présentés comme ceux du jour.
