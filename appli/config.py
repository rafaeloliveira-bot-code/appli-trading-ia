"""Réglages : actifs suivis, règle de calcul versionnée, drapeaux juridiques.

Tout seuil de la règle est un CHOIX DE CONCEPTION de la version v1, pas un résultat d'étude : les documents du
projet donnent les familles de signaux et leur niveau de preuve, pas ces seuils. Si l'un d'eux change, il faut
changer `version` : un nouveau bilan s'ouvre (« noter la version de la règle qui a produit la proposition »).
Les valeurs qui viennent des documents sont repérées par « doc : ».
"""
from __future__ import annotations

from dataclasses import dataclass
from zoneinfo import ZoneInfo

FUSEAU = ZoneInfo("Europe/Paris")
UTC = ZoneInfo("UTC")

# Les 20 cryptos suivies (doc : « 20 cryptos liquides »). Prix d'ancrage du marché fictif au 13 déc. 2026 :
# ceux de la maquette quand elle en donne un, inventés sinon. Bêta et volatilité propre servent au marché fictif seulement.
# (symbole, nom, prix d'ancrage en $, bêta face au bitcoin, volatilité propre annuelle)
ACTIFS = (
    ("BTC", "Bitcoin", 50000.0, 1.00, 0.00),
    ("ETH", "Ethereum", 1980.0, 1.20, 0.30),
    ("BNB", "BNB", 505.0, 0.80, 0.30),
    ("SOL", "Solana", 104.0, 1.50, 0.45),
    ("XRP", "XRP", 1.22, 1.00, 0.40),
    ("ADA", "Cardano", 0.405, 1.30, 0.40),
    ("DOGE", "Dogecoin", 0.124, 1.40, 0.50),
    ("TRX", "TRON", 0.25, 0.60, 0.35),
    ("AVAX", "Avalanche", 14.8, 1.50, 0.45),
    ("LINK", "Chainlink", 10.0, 1.30, 0.45),
    ("DOT", "Polkadot", 3.2, 1.30, 0.45),
    ("LTC", "Litecoin", 72.4, 1.00, 0.35),
    ("BCH", "Bitcoin Cash", 380.0, 1.00, 0.40),
    ("XLM", "Stellar", 0.22, 1.10, 0.45),
    ("ATOM", "Cosmos", 3.1, 1.30, 0.45),
    ("UNI", "Uniswap", 5.2, 1.40, 0.50),
    ("NEAR", "NEAR", 2.1, 1.60, 0.50),
    ("ETC", "Ethereum Classic", 17.0, 1.10, 0.40),
    ("APT", "Aptos", 3.5, 1.60, 0.55),
    ("FIL", "Filecoin", 2.2, 1.50, 0.55),
)
SYMBOLES = tuple(a[0] for a in ACTIFS)
NOMS = {a[0]: a[1] for a in ACTIFS}

# Texte des déclencheurs, tel que l'affiche la maquette.
DECLENCHEURS = {"T": "Tendance sur 20 cryptos", "M": "Momentum avec stop suiveur"}
DECLENCHEURS_COURT = {"T": "Tendance", "M": "Momentum"}


@dataclass(frozen=True)
class RegleV1:
    version: str = "v1.0"

    # Calendrier (maquette : calculé à 09:00, valable jusqu'à 15:00, heure de Paris ; résumé le dimanche à 08:00)
    heure_calcul: tuple = (9, 0)
    heure_expiration: tuple = (15, 0)
    heure_resume: tuple = (8, 0)
    jour_resume: int = 6  # dimanche

    # Tendance : canaux de Donchian sur neuf horizons (doc : « neuf horizons de 5 à 360 jours »)
    horizons: tuple = (5, 10, 20, 30, 60, 90, 150, 250, 360)
    horizons_min: int = 7  # horizons de calcul disponibles au minimum
    horizon_reference: int = 20  # canal dont la sortie par le haut déclenche (hypothèse)
    seuil_ensemble: float = 0.5  # part des horizons où le prix est au-dessus du milieu du canal (hypothèse)
    ensemble_baissier: float = 0.2  # en dessous : la tendance est « contre » (hypothèse)
    tick: float = 0.001  # l'entrée se place 0,1 % au-dessus du haut du canal (hypothèse)
    marge_approche_atr: float = 0.25  # prix à moins de 0,25 ATR sous l'entrée : ordre en attente (hypothèse)
    marge_poursuite_atr: float = 0.50  # prix à plus de 0,5 ATR au-dessus de l'entrée : trop tard (hypothèse)

    # Momentum (doc : momentum à un mois ajusté de la volatilité, stop suiveur de 2 à 3,5 ATR)
    fenetre_momentum: int = 30
    seuil_momentum_z: float = 1.0  # hypothèse
    marge_entree_momentum_atr: float = 0.10  # ordre d'achat 0,1 ATR au-dessus du prix (hypothèse)

    # Classement transversal (doc : deux semaines)
    fenetre_classement: int = 14
    tiers_haut: int = 7  # rang <= 7 : « pour » ; rang >= 14 : « contre » (hypothèse)
    tiers_bas: int = 14

    # Stop suiveur (doc : entre 2 et 3,5 ATR, sans objectif fixe)
    atr_periode: int = 14
    k_atr: tuple = (("T", 3.0), ("M", 2.5))  # hypothèse, dans [2 ; 3,5]
    distance_stop_max: float = 0.20  # au-delà, pas de proposition (hypothèse)
    distance_stop_min: float = 0.01  # en deçà, le bruit suffit à toucher le stop (hypothèse)

    # Risque (doc : gestion_risque_selon_fiabilite.md)
    frais: float = 0.002  # frais et glissement aller-retour, part de la position ; défaut de `taille_position` (doc)
    max_positions: int = 4  # doc (levier) : « 4 positions »
    repli_reduction: float = 0.10  # doc : capital 10 % sous son plus haut
    repli_arret: float = 0.20  # doc : 20 % sous son plus haut : plus de nouveau trade

    # Suspension d'un déclencheur (doc : « plus de 41 R sur 100 trades »)
    seuil_suspension_r: float = -41.0
    fenetre_suspension: int = 100
    trades_pour_conclure: int = 100

    # Filtres (seuils : hypothèses)
    fear_extreme_bas: int = 20
    fear_extreme_haut: int = 80
    funding_alerte: float = 0.25  # funding annualisé (doc : ~30 % le 6 oct. 2025)
    oi_record_part: float = 0.95  # open interest à 95 % de son maximum sur un an
    basis_bas: float = 0.04  # en dessous : peu d'appétit (taux de la Fed : 4,00-4,25 %)
    basis_haut: float = 0.08
    mvrv_creux: float = 1.0
    capitulation_percentile: float = 0.95
    capitulation_offre_profit: float = 0.55  # doc : « 55 % de l'offre en profit contre 45-50 % aux creux »

    # Levier et durée (doc : levier_crypto_regles.md)
    esperance_signal_r: float = 0.15  # doc : « +0,15 R net si le signal fonctionne »
    duree_prevue_jours: tuple = (("T", 30), ("M", 21))  # hypothèse : au-delà de 14 jours, donc comptant
    duree_max_perpetuel: int = 14  # doc : « au-delà de deux semaines : comptant ou contrat à échéance »
    funding_base_annuel: float = 0.1095  # doc : 0,01 % toutes les 8 h

    # Validité
    jours_historique_min: int = 400

    def __post_init__(self):
        for _, k in self.k_atr:
            if not 2.0 <= k <= 3.5:
                raise ValueError("le stop suiveur doit rester entre 2 et 3,5 ATR (doc)")

    def k(self, declencheur: str) -> float:
        return dict(self.k_atr)[declencheur]

    def duree(self, declencheur: str) -> int:
        return dict(self.duree_prevue_jours)[declencheur]


@dataclass(frozen=True)
class Drapeaux:
    """Ce que les documents laissent fermé tant qu'un juriste n'a pas validé."""

    # doc : « Taille de position désactivée tant qu'un juriste ne l'a pas validée »
    taille_position_visible: bool = False
    # doc (levier) : dérivés à effet de levier probablement réglementés (MiFID II) ; Apple 3.1.5 : spot seulement
    ventes_a_decouvert: bool = False
    # Le levier n'est jamais un réglage : seulement une information par proposition
    afficher_levier: bool = True


REGLE = RegleV1()
DRAPEAUX = Drapeaux()

# Règles des calculs sur données réelles. Les seuils sont ceux de la v1 ; seul le nom change, parce que l'ensemble des signaux lus change.
# Un autre ensemble de signaux est une autre règle : son bilan s'ouvre à part et ne se compare pas à celui de la simulation, ni à celui
# de la version d'avant (doc : « noter la version de la règle »).
#   v1.0-prix    : les 23 et 24 décembre 2026. Cinq signaux lus (prix et Fear & Greed), les cinq autres « Indisponibles ».
#   v1.1-gratuit : depuis le 25 décembre 2026. Les cinq autres sont lus sur des sources gratuites : coût des détenteurs récents, prix réalisé,
#                  pertes réalisées et offre en profit (BGeometrics, une semaine de retard pour les deux premiers), basis (futures datés de
#                  Deribit, en remplacement du CME), funding (OKX) et open interest (archives publiques de Binance). Quand une source ne
#                  répond pas un jour, son signal est « Indisponible » ce jour-là.
REGLE_PRIX = RegleV1(version="v1.0-prix")
REGLE_REELLE = RegleV1(version="v1.1-gratuit")
MODE_DIRECT = "direct"
