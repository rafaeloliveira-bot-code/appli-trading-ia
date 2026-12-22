"""Assistant : il explique les calculs de l'écran, il ne donne jamais de conseil personnel.

Cette version n'appelle aucun modèle de langage : les réponses sont composées à partir des données du jour (signaux, stop,
bilan). Si un modèle est branché plus tard, `verifier_reponse` doit filtrer sa sortie, et l'avertissement ci-dessous reste affiché.
"""
from __future__ import annotations

import re
import unicodedata

from .formats import fmt_nombre, fmt_pct, fmt_prix

AVERTISSEMENT = "Vous parlez à une IA. Elle explique les calculs, elle ne donne pas de conseil personnel."
NOTE_SOURCE = "Réponses composées à partir des données du jour, sans modèle de langage connecté."
CONSEIL_REFUSE = ("Je ne peux pas vous dire quoi faire de votre argent. La proposition est la même pour tout le monde. "
                  "Lisez aussi ce qui la contredit avant de décider.")

QUESTIONS = {
    "why": "Pourquoi cette proposition ?",
    "fail": "Qu'est-ce qui la ferait échouer ?",
    "level": "C'est quoi « preuve B » ?",
    "buy": "Est-ce que je dois acheter ?",
    "none": "Pourquoi aucun trade ?",
    "suspend": "Quand un signal est-il suspendu ?",
    "keep": "Une perte peut-elle être effacée ?",
    "bilan": "Fais-moi le bilan",
}
CONTEXTES = {"today": ["none", "level", "buy"], "proposal": ["why", "fail", "level", "buy"], "history": ["bilan", "suspend", "keep", "level"]}
INTRO = {"today": "Posez une question sur la journée.", "proposal": "Posez une question sur cette proposition.",
         "history": "Posez une question sur l'historique."}

FIXES = {
    "level": "Des études soutiennent ces signaux, mais de façon partielle. Un trade de niveau B peut très bien perdre.",
    "buy": CONSEIL_REFUSE,
    "suspend": "S'il perd plus de 41 R sur 100 trades. Ce frein détecte une casse, pas une faiblesse : il laisse passer la plupart des signaux sans valeur.",
    "keep": "Non. Chaque proposition est enregistrée à sa création, puis ni modifiée ni effacée.",
}

# Classement des questions libres, dans l'ordre de priorité. Texte normalisé : minuscules, sans accents, apostrophes en espaces.
# Ces motifs sont aussi lus par l'interface (même liste, même ordre).
MOTIFS = (
    ("buy", r"\b(dois ?je|devrais ?je|faut ?il|conseill\w*|recommand\w*|acheter|achete|vendre|vends|investir|miser|mon argent|mon capital|"
            r"combien (investir|miser|mettre|acheter)|quel montant|all ?in|je mets|prendre ce trade|suivre ce trade)\b"),
    ("levier", r"\b(levier|marge|liquidation|perpetuel|effet de levier|x ?[0-9])\b"),
    ("suspend", r"\b(suspend\w*|suspendu|frein|41 ?r)\b"),
    ("keep", r"\b(effac\w*|supprim\w*|modifi\w*|cach\w*|trafiqu\w*|reecri\w*)\b"),
    ("bilan", r"\b(bilan|resultats?|performance|rentab\w*|gagn\w*|perdu\w*|statistiques?)\b"),
    ("level", r"\b(preuve|niveau|fiab\w*|etude\w*)\b"),
    ("none", r"\b(aucun trade|pas de trade|rien aujourd\w*|pourquoi (rien|aucun)|pas de proposition)\b"),
    ("fail", r"\b(echou\w*|rater|rate|invalid\w*|stop|perdre|risque\w*|se tromp\w*)\b"),
    ("why", r"\b(pourquoi|raison|explique\w*|comment)\b"),
)

INTERDITS = (
    r"\bachetez\b", r"\bvendez\b", r"\bje (vous )?(conseille|recommande)\b", r"\bvous devriez\b", r"\bil faut (acheter|vendre)\b",
    r"\bgaranti\w*\b", r"\bsans risque\b", r"\bcertain\w* de gagner\b", r"\ballez-y\b", r"\bfoncez\b", r"\bne (ratez|manquez) pas\b",
    r"\bc'est le moment (d'|de )(acheter|vendre)\b", r"\bgagnant à coup sûr\b",
)

_MOTS = ["aucun", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix"]


def normaliser(texte: str) -> str:
    t = unicodedata.normalize("NFD", texte.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"[’'`\-]", " ", t)


def classer(texte: str) -> str:
    """Identifiant de la question reconnue ('why', 'buy', ..., 'levier') ou 'inconnu'. Un conseil personnel passe avant tout."""
    t = normaliser(texte)
    for i, motif in MOTIFS:
        if re.search(motif, t):
            return i
    return "inconnu"


def verifier_reponse(texte: str) -> tuple[bool, list]:
    """Garde-fou pour toute réponse venue d'un modèle : pas de consigne d'achat ou de vente, pas de promesse de gain."""
    trouves = [m for m in INTERDITS if re.search(m, texte.lower())]
    return (not trouves), trouves


def _mot(n: int) -> str:
    return _MOTS[n] if n < len(_MOTS) else str(n)


def _pluriel(n: int, un: str, plusieurs: str) -> str:
    return un if n <= 1 else plusieurs


# ------------------------------------------------------------------ réponses calculées
GROUPE_NOMINAL = {  # identifiant : (quand il va dans le sens du trade, quand il s'y oppose)
    "trend": ("la tendance", "la tendance"), "momentum": ("le momentum", "le momentum"),
    "rank": ("le classement sur deux semaines", "le classement sur deux semaines"),
    "sth": ("le prix au-dessus du coût moyen des détenteurs récents", "le marché baissier (prix sous le coût moyen des détenteurs récents)"),
    "mvrv": ("le prix réalisé et le MVRV", "le prix réalisé et le MVRV"), "losses": ("les pertes réalisées", "les pertes réalisées"),
    "fund": ("le funding et l'open interest", "le funding et l'open interest"), "basis": ("le basis des futures CME", "le basis des futures CME"),
    "fear": ("Fear & Greed lu à l'envers", "Fear & Greed lu à l'envers"),
}


def _nominal(x: dict) -> str:
    return GROUPE_NOMINAL[x["id"]][0 if x["etat"] == "Pour" else 1]


def _enumerer(noms: list) -> str:
    return noms[0] if len(noms) == 1 else ", ".join(noms[:-1]) + " et " + noms[-1]


def reponse_pourquoi(trade: dict) -> str:
    lect = trade["lectures"]
    decl = "trend" if trade["declencheur"] == "T" else "momentum"
    pour = [x for x in lect if x["etat"] == "Pour" and x["id"] != decl]
    contre = [x for x in lect if x["etat"] == "Contre"]
    if trade["declencheur"] == "T":
        debut = f"La tendance vient de sortir du haut de son canal de 20 jours : {trade['actif']} déclenche la proposition."
    else:
        debut = f"Le mouvement des 30 derniers jours de {trade['actif']} vient de franchir le seuil d'élan, au regard de la volatilité."
    if pour:
        n = len(pour)
        sujet = f"{_mot(n).capitalize()} autre signal va" if n == 1 else f"{_mot(n).capitalize()} autres signaux vont"
        a = f"{sujet} dans le même sens : {_enumerer([_nominal(x) for x in pour])}."
    else:
        a = "Aucun autre signal ne va dans le même sens."
    if contre:
        n = len(contre)
        b = f"{_mot(n).capitalize()} s'y {'oppose' if n == 1 else 'opposent'} : {_enumerer([_nominal(x) for x in contre])}."
    else:
        b = "Aucun signal ne s'y oppose."
    risque = f"Le risque prévu est de {fmt_pct(trade['risque'], 2)} du capital"
    if trade["reducteurs"]:
        risque += ", réduit de moitié pour chaque raison suivante : " + _enumerer(trade["reducteurs"])
    return f"{debut} {a} {b} {risque}."


def reponse_echec(trade: dict) -> str:
    stop = fmt_prix(trade["stop_initial"])
    if trade["declencheur"] == "T":
        cause = "Une fausse sortie de canal, qui retombe aussitôt."
    else:
        cause = "Un élan qui retombe aussitôt après l'entrée."
    return (f"{cause} Si le prix touche {stop}, la proposition est terminée : c'est la perte prévue, soit 1 R, frais en plus. "
            "Le stop se remonte avec le prix, jamais vers le bas. Un trade de niveau B peut perdre.")


def reponse_aucun(jour: dict) -> str:
    if jour["nb_declencheurs"] == 0:
        base = "Les deux signaux qui déclenchent, la tendance et le momentum, ne donnent rien aujourd'hui. "
    else:
        base = "Un signal s'est déclenché, mais aucune proposition n'a passé les contrôles. "
    base += "Les autres signaux servent de filtres et ne créent pas de trade à eux seuls."
    details = [r["label"] for r in jour.get("raisons", []) if jour["nb_declencheurs"] > 0 and r["etat"] == "Contre"]
    if details:
        base += " Ce qui a bloqué : " + " ; ".join(details) + "."
    return base


def reponse_levier(trade: dict | None) -> str:
    base = ("Le levier n'est pas un réglage de l'application et rien n'est pré-rempli : la taille d'un trade vient du risque, "
            "pas du levier. Le levier n'ajoute pas de rendement, il multiplie le risque et il se paie.")
    if trade and trade.get("instrument"):
        base += " Pour cette proposition : " + trade["instrument"]["raison"]
    return base


def reponse_inconnue() -> str:
    return ("Je ne réponds qu'aux questions sur les calculs affichés : les signaux, le stop, le niveau de preuve, le bilan. "
            "Choisissez une question sous la conversation, ou reformulez.")


def repondre(identifiant: str, *, trade: dict | None = None, jour: dict | None = None, bilan: dict | None = None) -> str:
    """Réponse à une question prête (ou à une question libre déjà classée)."""
    if identifiant in FIXES:
        return FIXES[identifiant]
    if identifiant == "why" and trade:
        return reponse_pourquoi(trade)
    if identifiant == "fail" and trade:
        return reponse_echec(trade)
    if identifiant == "none" and jour:
        return reponse_aucun(jour)
    if identifiant == "bilan" and bilan:
        return bilan["texte_bilan"]
    if identifiant == "levier":
        return reponse_levier(trade)
    return reponse_inconnue()


def repondre_libre(texte: str, *, trade: dict | None = None, jour: dict | None = None, bilan: dict | None = None) -> dict:
    """Question libre : classée par mots-clés, jamais envoyée à un modèle. Renvoie {id, reponse}."""
    i = classer(texte)
    if i == "none" and not jour:
        i = "inconnu"
    return {"id": i, "reponse": repondre(i, trade=trade, jour=jour, bilan=bilan)}


def questions_pretes(contexte: str, *, trade: dict | None = None, jour: dict | None = None, bilan: dict | None = None) -> list:
    """Les questions proposées dans un contexte, avec leur réponse calculée."""
    sortie = []
    for i in CONTEXTES[contexte]:
        if i == "bilan" and not bilan:
            continue
        sortie.append({"id": i, "question": QUESTIONS[i], "reponse": repondre(i, trade=trade, jour=jour, bilan=bilan)})
    return sortie
