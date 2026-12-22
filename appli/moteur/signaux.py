"""Les dix signaux de niveau B, lus pour un actif et un sens, et le catalogue des signaux écartés.

Source : document « Signaux de trading crypto fiables 2021-2026 ». Aucun signal n'atteint le niveau A.
Chaque lecture dit son état (Pour, Contre, Neutre, Risque, Indisponible), pourquoi, avec quels chiffres, et d'où vient la donnée.
Les seuils sont ceux de la règle v1 (config.py) : des choix de conception, pas des résultats d'étude.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np

from ..config import NOMS, REGLE, RegleV1
from ..donnees.fournisseurs import Releve
from ..formats import fmt_nombre, fmt_pct, fmt_prix

NIVEAU = "B"
POUR, CONTRE, NEUTRE, RISQUE, INDISPONIBLE = "Pour", "Contre", "Neutre", "Risque", "Indisponible"

# id, nom (maquette), famille, rôle (document), ce que disent les sources (document)
CATALOGUE = (
    ("trend", "Tendance sur 20 cryptos", "Technique", "Signal principal : il déclenche les propositions",
     "Étude du Swiss Finance Institute (d'après sa page de synthèse) : Sharpe supérieur à 1,5 net de frais sur les 20 cryptos les plus "
     "liquides, tests depuis 2015. Aucune réplication indépendante, sur-ajustement possible : niveau B."),
    ("momentum", "Momentum avec stop suiveur", "Technique", "Entrée et sortie : il déclenche aussi, et place le stop",
     "Preprint de praticiens (AdaptiveTrend), hors échantillon de janv. 2022 à déc. 2024 : Sharpe net de 2,41, perte maximale de −12,7 %. "
     "Sans données 2025, non répliqué."),
    ("vol", "Taille selon la volatilité", "Gestion du risque", "Gestion du risque, pas un signal de direction",
     "Même preprint : le momentum à un mois passe d'un Sharpe de 0,65 (perte maximale −34,8 %) à 1,83 (−16,1 %) une fois ajusté de la volatilité."),
    ("rank", "Classement sur deux semaines", "Technique", "Classe les cryptos entre elles",
     "Revue de la littérature (mars 2026) : l'écart entre les meilleures et les moins bonnes cryptos sur deux semaines reste significatif depuis 2020. "
     "Résultat brut de frais : coûts et capacité non testés."),
    ("sth", "Coût moyen des détenteurs récents", "On-chain", "Filtre de régime",
     "Glassnode : le bitcoin est resté sous ce coût moyen de début fév. à juil. 2026, régime prudent. Lecture de régime sur un seul cycle."),
    ("mvrv", "Prix réalisé et MVRV", "On-chain", "Zone de creux, pas un plancher",
     "CryptoQuant présentait le prix réalisé (~55 000 $) comme plancher ; le prix est tombé environ 25 % dessous en déc. 2026. La zone a tenu, pas le plancher."),
    ("losses", "Pertes réalisées", "On-chain", "Détection de capitulation, sans la date du creux",
     "Glassnode et CryptoQuant : pertes réalisées et part de l'offre en profit ont décrit la capitulation de déc. 2026. Le creux final n'est pas démontré."),
    ("fund", "Funding et open interest", "Dérivés", "Alerte de fragilité, sans date",
     "Funding d'environ 30 % annualisé et open interest proche du record avant la chute du 10 oct. 2025 (CoinGecko). Le signal indique la fragilité, pas la date. "
     "Le funding seul n'explique presque rien du rendement des 8 heures suivantes."),
    ("basis", "Basis des futures CME", "Dérivés", "Filtre de sentiment",
     "CF Benchmarks : corrélation d'environ 0,5 avec le momentum ; le test du fournisseur, sur 12 mois et sans frais, passe d'un Sharpe de 1,33 à 1,51."),
    ("fear", "Fear & Greed aux extrêmes", "Sentiment", "Filtre contrarien",
     "Une étude (juil. 2022 - juin 2023, données hebdomadaires) relie l'indice aux rendements ; aucune ne le teste comme stratégie. Preuve mince."),
)
_CAT = {c[0]: c for c in CATALOGUE}
IDS_FILTRES = ("mvrv", "losses", "fund", "basis", "fear")  # les filtres dont un « contre » est un « filtre contraire »
IDS_DIRECTIONNELS = tuple(c[0] for c in CATALOGUE if c[0] != "vol")


@dataclass
class Lecture:
    id: str
    nom: str
    famille: str
    role: str
    etat: str
    detail: str
    valeur: dict = field(default_factory=dict)
    source: str = ""
    niveau: str = NIVEAU

    def en_dict(self) -> dict:
        return asdict(self)


def _lecture(id_, etat, detail, valeur=None, source="") -> Lecture:
    _, nom, famille, role, _ = _CAT[id_]
    return Lecture(id_, nom, famille, role, etat, detail, valeur or {}, source)


def _inverse(etat: str, sens: int) -> str:
    """Pour une vente à découvert, ce qui soutient un achat contredit la vente, et inversement."""
    if sens > 0 or etat not in (POUR, CONTRE):
        return etat
    return CONTRE if etat == POUR else POUR


# ------------------------------------------------------------------ déclencheurs
def declencheur_tendance(ind, jour, actif, p0, sens, regle: RegleV1 = REGLE):
    """Sortie du canal de 20 jours confirmée par la tendance d'ensemble. Renvoie un dict ou None."""
    atr, score, nb = ind.val("atr", jour, actif), ind.val("score", jour, actif), ind.val("nb_h", jour, actif)
    haut, bas = ind.val("haut", jour, actif), ind.val("bas", jour, actif)
    if not ind.valide(atr, score, nb, haut, bas) or nb < regle.horizons_min or atr <= 0:
        return None
    if sens > 0:
        niveau = haut * (1 + regle.tick)
        confirme = score >= regle.seuil_ensemble
        proche = niveau - regle.marge_approche_atr * atr <= p0 <= niveau + regle.marge_poursuite_atr * atr
        immediat = p0 >= niveau
    else:
        niveau = bas * (1 - regle.tick)
        confirme = score <= 1 - regle.seuil_ensemble
        proche = niveau - regle.marge_poursuite_atr * atr <= p0 <= niveau + regle.marge_approche_atr * atr
        immediat = p0 <= niveau
    if not (confirme and proche):
        return None
    return {"declencheur": "T", "niveau_canal": float(niveau), "entree": float(p0 if immediat else niveau), "immediat": bool(immediat)}


def declencheur_momentum(ind, jour, actif, p0, sens, regle: RegleV1 = REGLE):
    """La hausse (ou la baisse) des 30 derniers jours franchit, à la dernière clôture, le seuil en écarts de volatilité."""
    z, z_avant, atr = ind.val("z", jour, actif), ind.val("z", jour, actif, 1), ind.val("atr", jour, actif)
    if not ind.valide(z, z_avant, atr) or atr <= 0:
        return None
    s = regle.seuil_momentum_z
    franchi = (z >= s > z_avant) if sens > 0 else (z <= -s < z_avant)
    if not franchi:
        return None
    marge = regle.marge_entree_momentum_atr * atr
    return {"declencheur": "M", "niveau_canal": None, "entree": float(p0 + sens * marge), "immediat": False}


# ------------------------------------------------------------------ lecture des dix signaux
def lire_signaux(ind, jour, actif: str, sens: int, p0: float, rel: Releve, regle: RegleV1 = REGLE,
                 trig_t=None) -> list[Lecture]:
    """Les dix lectures pour un actif et un sens, dans l'ordre de la maquette."""
    nom = NOMS[actif]
    n_h = ind.val("nb_h", jour, actif)
    score, z, atr = ind.val("score", jour, actif), ind.val("z", jour, actif), ind.val("atr", jour, actif)
    rend, rang = ind.val("rend", jour, actif), ind.val("rang", jour, actif)
    n_act = len(ind.symboles)
    sortie = []

    # 1. tendance
    if not ind.valide(score, n_h):
        sortie.append(_lecture("trend", INDISPONIBLE, "Pas assez d'historique pour les neuf horizons."))
    else:
        nb_haussiers = int(round(score * n_h))
        comp = f"{nb_haussiers} horizons sur {int(n_h)} sont haussiers (prix au-dessus du milieu du canal)."
        val = {"score": round(float(score), 3), "horizons_haussiers": nb_haussiers, "horizons": int(n_h)}
        if trig_t:
            cote = "haut" if sens > 0 else "bas"
            sortie.append(_lecture("trend", POUR, f"{actif} sort du {cote} de son canal de {regle.horizon_reference} jours "
                                   f"(niveau {fmt_prix(trig_t['niveau_canal'])}). {comp} C'est ce signal qui déclenche les propositions.",
                                   {**val, "niveau_canal": round(trig_t["niveau_canal"], 6)}, "calcul sur les prix"))
        else:
            baissier = (score <= regle.ensemble_baissier) if sens > 0 else (score >= 1 - regle.ensemble_baissier)
            if baissier:
                sortie.append(_lecture("trend", CONTRE, f"Pas de sortie de canal, et la tendance d'ensemble va dans l'autre sens. {comp}", val, "calcul sur les prix"))
            else:
                sortie.append(_lecture("trend", NEUTRE, f"Aucune sortie de canal aujourd'hui. Rien ne se déclenche. {comp}", val, "calcul sur les prix"))

    # 2. momentum
    if not ind.valide(z):
        sortie.append(_lecture("momentum", INDISPONIBLE, "Pas assez d'historique."))
    else:
        val = {"z": round(float(z), 2)}
        s = regle.seuil_momentum_z
        fort = z >= s if sens > 0 else z <= -s
        oppose = z <= -s if sens > 0 else z >= s
        if fort:
            sortie.append(_lecture("momentum", POUR, f"Le mouvement des {regle.fenetre_momentum} derniers jours est fort au regard de la volatilité "
                                   f"({fmt_nombre(z, 1)} écarts-types). Le même calcul place le stop.", val, "calcul sur les prix"))
        elif oppose:
            sortie.append(_lecture("momentum", CONTRE, f"Le mouvement des {regle.fenetre_momentum} derniers jours va dans l'autre sens, "
                                   f"fort au regard de la volatilité ({fmt_nombre(z, 1)} écarts-types).", val, "calcul sur les prix"))
        else:
            sortie.append(_lecture("momentum", NEUTRE, f"Pas assez d'élan pour entrer ({fmt_nombre(z, 1)} écarts-types, seuil {fmt_nombre(s, 1)}).",
                                   val, "calcul sur les prix"))

    # 3. taille selon la volatilité : un risque, pas une direction
    if ind.valide(atr) and atr > 0:
        pct = atr / p0
        sortie.append(_lecture("vol", RISQUE, f"Plus le marché bouge, plus la position doit être petite. Ce n'est pas un signal de direction. "
                               f"L'ATR sur {regle.atr_periode} jours vaut {fmt_pct(pct, 1)} du prix ; le stop se place à 2 à 3,5 fois cette distance.",
                               {"atr": round(float(atr), 6), "atr_pct": round(float(pct), 4)}, "calcul sur les prix"))
    else:
        sortie.append(_lecture("vol", INDISPONIBLE, "Pas assez d'historique."))

    # 4. classement sur deux semaines
    if not ind.valide(rang, rend):
        sortie.append(_lecture("rank", INDISPONIBLE, "Pas assez d'historique."))
    else:
        r = int(rang)
        r_sens = r if sens > 0 else n_act + 1 - r  # pour une vente, le « haut » est le bas du classement
        etat = POUR if r_sens <= regle.tiers_haut else (CONTRE if r_sens >= regle.tiers_bas else NEUTRE)
        place = "en haut" if r <= regle.tiers_haut else ("en bas" if r >= regle.tiers_bas else "au milieu")
        sortie.append(_lecture("rank", etat, f"{actif} est {place} du classement sur {regle.fenetre_classement} jours : n° {r} sur {n_act} "
                               f"({'+' if rend >= 0 else '−'}{fmt_pct(abs(rend), 1)}). Résultat mesuré avant frais.",
                               {"rang": r, "sur": n_act, "rendement": round(float(rend), 4)}, "calcul sur les prix"))

    # 5. coût moyen des détenteurs récents (filtre de régime, lu sur le bitcoin)
    if rel.sth_cout is None:
        sortie.append(_lecture("sth", INDISPONIBLE, "Donnée on-chain non disponible : le signal n'entre pas dans le calcul."))
    else:
        sous = rel.btc < rel.sth_cout
        etat = _inverse(CONTRE if sous else POUR, sens)
        if sous:
            txt = (f"Le bitcoin ({fmt_prix(rel.btc)}) est sous ce coût ({fmt_prix(rel.sth_cout)}) : marché baissier. "
                   + ("L'application devient plus prudente." if sens > 0 else "C'est un régime favorable à une vente."))
        else:
            txt = f"Le bitcoin ({fmt_prix(rel.btc)}) est au-dessus de ce coût ({fmt_prix(rel.sth_cout)}) : le régime n'est pas baissier."
        sortie.append(_lecture("sth", etat, txt, {"btc": round(rel.btc, 2), "sth": round(rel.sth_cout, 2), "marche_baissier": bool(sous)},
                               rel.sources.get("sth_cout", "")))

    # 6. prix réalisé et MVRV
    if rel.prix_realise is None:
        sortie.append(_lecture("mvrv", INDISPONIBLE, "Donnée on-chain non disponible : le signal n'entre pas dans le calcul."))
    else:
        mvrv = rel.btc / rel.prix_realise
        creux = mvrv < regle.mvrv_creux
        etat = _inverse(POUR if creux else NEUTRE, sens)
        txt = (f"MVRV à {fmt_nombre(mvrv, 2)} : le bitcoin est sous son prix réalisé ({fmt_prix(rel.prix_realise)}). Signale une zone de creux possible. "
               "Ce n'est pas un plancher." if creux else
               f"MVRV à {fmt_nombre(mvrv, 2)} : le bitcoin est au-dessus de son prix réalisé ({fmt_prix(rel.prix_realise)}). Pas de zone de creux.")
        sortie.append(_lecture("mvrv", etat, txt, {"mvrv": round(float(mvrv), 3), "prix_realise": round(rel.prix_realise, 2)},
                               rel.sources.get("prix_realise", "")))

    # 7. pertes réalisées et part de l'offre en profit
    if rel.pertes_realisees_7j is None or rel.pertes_seuil is None or rel.part_offre_profit is None:
        sortie.append(_lecture("losses", INDISPONIBLE, "Donnée on-chain non disponible : le signal n'entre pas dans le calcul."))
    else:
        capitulation = rel.pertes_realisees_7j >= rel.pertes_seuil and rel.part_offre_profit <= regle.capitulation_offre_profit
        etat = _inverse(POUR if capitulation else NEUTRE, sens)
        txt = (f"Pertes réalisées des 7 derniers jours au-dessus du 95e centile de l'année, {fmt_pct(rel.part_offre_profit)} de l'offre en profit : "
               "capitulation. Aide à repérer un creux, sans donner sa date." if capitulation else
               f"Pas de capitulation repérée ({fmt_pct(rel.part_offre_profit)} de l'offre en profit). Aide à repérer une capitulation, sans donner la date du creux.")
        sortie.append(_lecture("losses", etat, txt, {"part_offre_profit": round(float(rel.part_offre_profit), 3), "capitulation": bool(capitulation)},
                               rel.sources.get("pertes_realisees_7j", "")))

    # 8. funding et open interest : alerte de fragilité
    if rel.funding_annualise is None or rel.open_interest is None or not rel.open_interest_max:
        sortie.append(_lecture("fund", INDISPONIBLE, "Donnée de dérivés non disponible : le signal n'entre pas dans le calcul."))
    else:
        part_oi = rel.open_interest / rel.open_interest_max
        alerte = rel.funding_annualise >= regle.funding_alerte and part_oi >= regle.oi_record_part
        etat = _inverse(CONTRE if alerte else NEUTRE, sens)
        txt = (f"Funding à {fmt_pct(rel.funding_annualise)} par an et open interest à {fmt_pct(part_oi)} de son record : le marché est fragile, sans date."
               if alerte else f"Funding à {fmt_pct(rel.funding_annualise)} par an, open interest à {fmt_pct(part_oi)} de son maximum de l'année. Pas d'alerte ici.")
        sortie.append(_lecture("fund", etat, txt, {"funding": round(float(rel.funding_annualise), 4), "oi_part_du_max": round(float(part_oi), 3),
                                                   "alerte": bool(alerte)}, rel.sources.get("funding_annualise", "")))

    # 9. basis des futures CME
    if rel.basis_annualise is None:
        sortie.append(_lecture("basis", INDISPONIBLE, "Donnée de dérivés non disponible : le signal n'entre pas dans le calcul."))
    else:
        b = rel.basis_annualise
        etat = _inverse(POUR if b >= regle.basis_haut else (CONTRE if b <= regle.basis_bas else NEUTRE), sens)
        if b <= regle.basis_bas:
            txt = f"L'écart entre futures et comptant est faible ({fmt_pct(b, 1)} par an) : peu d'appétit des investisseurs."
        elif b >= regle.basis_haut:
            txt = f"L'écart entre futures et comptant est élevé ({fmt_pct(b, 1)} par an) : appétit des investisseurs."
        else:
            txt = f"L'écart entre futures et comptant est moyen ({fmt_pct(b, 1)} par an)."
        sortie.append(_lecture("basis", etat, txt, {"basis": round(float(b), 4)}, rel.sources.get("basis_annualise", "")))

    # 10. Fear & Greed aux extrêmes (lu à l'envers)
    if rel.fear_greed is None:
        sortie.append(_lecture("fear", INDISPONIBLE, "Indice non disponible : le signal n'entre pas dans le calcul."))
    else:
        fg = rel.fear_greed
        src = rel.sources.get("fear_greed", "")
        if fg <= regle.fear_extreme_bas:
            etat, txt = _inverse(POUR, sens), f"Fear & Greed à {fg}, peur extrême : lue à l'envers, comme un léger soutien. La preuve est mince. Source : {src}."
        elif fg >= regle.fear_extreme_haut:
            etat, txt = _inverse(CONTRE, sens), f"Fear & Greed à {fg}, avidité extrême : lue à l'envers, comme un léger frein. La preuve est mince. Source : {src}."
        else:
            etat, txt = NEUTRE, f"Fear & Greed à {fg} : ni peur ni avidité extrêmes, le signal ne dit rien. Source : {src}."
        sortie.append(_lecture("fear", etat, txt, {"valeur": int(fg)}, src))
    return sortie


def compter(lectures: list[Lecture]) -> dict:
    """« 4 signaux pour · 3 neutres · 2 contre » : les neuf signaux de direction (la taille selon la volatilité ne vote pas)."""
    d = [x for x in lectures if x.id in IDS_DIRECTIONNELS]
    return {"pour": sum(x.etat == POUR for x in d), "neutre": sum(x.etat == NEUTRE for x in d),
            "contre": sum(x.etat == CONTRE for x in d), "indisponible": sum(x.etat == INDISPONIBLE for x in d)}


def marche_defavorable(lectures: list[Lecture]) -> bool:
    return any(x.id == "sth" and x.etat == CONTRE for x in lectures)


def filtre_contraire(lectures: list[Lecture]) -> bool:
    return any(x.id in IDS_FILTRES and x.etat == CONTRE for x in lectures)


# ------------------------------------------------------------------ signaux écartés
# (nom, raison en une ligne, niveau) : document « Signaux à écarter ou à déclasser » et sections par famille.
ECARTES = (
    ("RSI survente et surachat", "A fait moins bien que simplement garder, de 2018 à début 2022.", "C"),
    ("Flux des ETF", "Ils suivent le prix au lieu de le précéder.", "C"),
    ("Funding seul", "N'explique presque rien des 8 heures suivantes.", "C"),
    ("Saisonnalité d'octobre", "Une dizaine d'octobres seulement ; octobre 2025 a été négatif.", "C"),
    ("Liquidité mondiale (M2)", "Décalage choisi après coup, sans test hors échantillon.", "C"),
    ("Prime Coinbase", "Aucun avantage mesuré.", "C"),
    ("Reprise des moyennes de 50, 100, 200 jours et 200 semaines", "Lue comme un creux de cycle en sept. 2026 ; le prix est retombé plus bas en déc. : le schéma n'a pas tenu.", "C (contredit)"),
    ("Croisements de moyennes et MACD", "Proches du simple fait de garder, parfois pires, selon l'échantillon. Utiles contre les replis, pas pour entrer.", "C"),
    ("Facteur de tendance à 28 indicateurs (CTREND)", "Résultat contesté : le Sharpe passe de 2,08 à 0,01 après correction, net de frais négatif.", "C (contesté)"),
    ("Effet du quart d'heure", "Environ 0,5 point de base à gagner : il ne survivrait pas aux frais.", "C"),
    ("Liquidations massives", "Elles coïncident avec les chutes, elles ne les annoncent pas.", "Non prédictif"),
    ("Positions des fonds (COT, CME)", "Elles reflètent surtout le basis trade depuis les ETF, sans lecture baissière.", "C"),
    ("Options : volatilité implicite, skew, put/call", "Lecture descriptive, aucun test de prédictivité.", "C (non démontré)"),
    ("Réserves de stablecoins sur les plateformes", "Environ 94 % sont de la marge sur des plateformes de dérivés : la lecture « poudre sèche » ne tient pas.", "C"),
    ("Hash Ribbons", "Cinq signaux d'achat en 2025, puis des replis de plus de 50 %.", "C (à déclasser)"),
    ("Dollar (DXY) et rendements américains", "Corrélation instable en 2026, de −0,90 à −0,16 selon la mesure.", "C"),
    ("Google Trends", "Une seule étude, sur 2013-2017, jamais testée sur 2021-2026.", "C"),
    ("Sentiment des réseaux sociaux", "Exactitude de 51,2 % à 3 heures : compatible avec un marché presque efficient.", "C"),
    ("Stock-to-Flow, rainbow, Pi Cycle", "Modèles ajustés après coup ; les projections du Stock-to-Flow pour 2021-2022 ne se sont pas réalisées.", "C provisoire"),
    ("Chandeliers, figures chartistes, Bollinger isolé", "Aucune preuve hors échantillon trouvée.", "Non évalué"),
    ("Volume (OBV, VWAP) et ETH/BTC", "Aucune étude rigoureuse ; retirer les indicateurs de volume ne change presque pas la performance.", "Non évalué"),
    ("Ratios long/short des comptes, open interest seul", "Aucune étude de prédictivité trouvée.", "Non évalué"),
)


def ecartes() -> list[dict]:
    return [{"nom": n, "pourquoi": p, "niveau": lv} for n, p, lv in ECARTES]


def catalogue() -> list[dict]:
    return [{"id": i, "nom": n, "famille": f, "role": r, "preuve": p, "niveau": NIVEAU} for i, n, f, r, p in CATALOGUE]
