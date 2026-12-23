"""Calcul quotidien sur données réelles (prix de Coinbase Exchange, indice Fear & Greed d'alternative.me).

    python -m appli.mise_a_jour --db donnees/journal.db --json instantane.json
    python -m appli.mise_a_jour --verifier
    python -m appli.mise_a_jour --essai        # rejoue hier à blanc, sans rien enregistrer

À chaque passage : télécharge les bougies à l'heure des 420 derniers jours (Coinbase, et KuCoin pour TRX), ouvre le journal (le crée au premier passage), fait les
calculs de 09:00 (heure de Paris) qui manquent, fait avancer les trades en cours, vérifie la chaîne du journal, puis écrit l'instantané
que la page lit. Le journal ne se récrit jamais : ce programme n'y ajoute que de nouvelles lignes.

Le premier calcul est celui du jour du premier passage, s'il est après 09:00 à Paris. Rien n'est rejoué dans le passé : ce journal
commence le jour où il est ouvert, et les calculs de la simulation n'y figurent pas (mode « direct », règle « v1.0-prix »).

`--verifier` ne calcule rien : il dit si les sources répondent depuis cette machine, quelles bourses cotent les 20 actifs suivis
et depuis quand la source de chaque actif remonte.

Codes de sortie : 0 tout va bien · 1 une source ne répond pas comme prévu · 3 la chaîne du journal est altérée.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import timedelta
from pathlib import Path

import pandas as pd

from .config import FUSEAU, MODE_DIRECT, REGLE_PRIX, SYMBOLES
from .donnees import reel
from .donnees.reel import COINBASE, PRODUITS, ErreurSource, FournisseurReel, lire_http
from .instantane import construire, en_json
from .journal import Journal
from .service import Application

# `jours_historique_min` (400) : les indicateurs ont besoin de ce recul, plus 20 jours de marge pour rattraper des passages manqués.
# BNB fixe la limite : ses bougies à la journée chez Coinbase commencent le 22 octobre 2025 (426 jours le 22 décembre 2026), et 460
# puis 430 jours de recul faisaient échouer le passage ou signaler l'actif. Sa marge grandit chaque jour, puisque son historique s'allonge.
JOURS_DE_BOUGIES = 420


class JournalAltere(RuntimeError):
    """La chaîne d'empreintes du journal ne se vérifie plus : rien n'est publié."""


def _ecrire(chemin: str, texte: str) -> None:
    """Écrit d'un bloc : un lecteur ne voit jamais un fichier à moitié écrit."""
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(texte)
    os.replace(tmp, chemin)


def executer(db: str, sortie_json: str | None, *, maintenant=None, lire=lire_http, jours: int = JOURS_DE_BOUGIES,
             pause: float = 0.12, dormir=time.sleep, avertir=print, premier_jour=None) -> dict:
    """Un passage. Lève `ErreurSource` si les prix manquent, `JournalAltere` si la chaîne ne se vérifie plus.

    `premier_jour` : le jour (à Paris) du premier calcul si le journal est vide. Par défaut, aujourd'hui ; l'essai à blanc le recule."""
    maintenant = pd.Timestamp.now(tz="UTC") if maintenant is None else pd.Timestamp(maintenant).tz_convert("UTC")
    fin = maintenant.floor("h")
    debut = (fin - pd.Timedelta(days=jours)).normalize()
    try:
        indice = reel.fear_greed(lire)
        indice_ok = True
    except ErreurSource as e:  # un indice qui manque ne bloque pas le calcul : le signal sera « Indisponible »
        avertir(f"Avertissement : Fear & Greed indisponible ({e}). Le signal n'entre pas dans le calcul.")
        indice, indice_ok = pd.Series([], index=pd.DatetimeIndex([], tz="UTC"), dtype=float), False
    marche = reel.marche_reel(debut, fin, lire, pause=pause, dormir=dormir)

    if db != ":memory:":
        Path(db).parent.mkdir(parents=True, exist_ok=True)
    journal = Journal(db)
    app = Application(marche, FournisseurReel(marche, indice), journal, mode=MODE_DIRECT, regle=REGLE_PRIX)
    avant = len(journal.calculs)
    app.tick(fin, premier_jour=premier_jour or maintenant.tz_convert(FUSEAU).date())
    ok, lignes, erreur = journal.verifier()
    if not ok:
        raise JournalAltere(f"journal altéré : {erreur}")

    ecrit = False
    if journal.calculs and sortie_json:
        _ecrire(sortie_json, en_json(construire(app)))
        ecrit = True
    return {"calculs_faits": len(journal.calculs) - avant, "calculs": len(journal.calculs), "propositions": len(journal.propositions),
            "dernier_calcul": journal.calculs[-1]["instant"] if journal.calculs else None, "ecrit": ecrit, "journal_lignes": lignes,
            "heures_sans_bougie": sum(marche.manquantes.values()), "manquantes_par_actif": {a: n for a, n in marche.manquantes.items() if n},
            "fear_greed": indice_ok, "journal": journal, "app": app}


# ---------------------------------------------------------------------------------------------------------------- vérification

LISTES = {
    "Coinbase": lambda lire: {p["base_currency"] for p in lire(f"{COINBASE}/products")
                              if p.get("quote_currency") == "USD" and not p.get("trading_disabled") and p.get("status", "online") == "online"},
    "Kraken": lambda lire: {w.split("/")[0].replace("XBT", "BTC") for w in
                            (p.get("wsname", "") for p in lire("https://api.kraken.com/0/public/AssetPairs")["result"].values())
                            if w.endswith("/USD")},
    "Bitstamp": lambda lire: {p["name"].split("/")[0] for p in lire("https://www.bitstamp.net/api/v2/trading-pairs-info/")
                              if p["name"].endswith("/USD") and p.get("trading") == "Enabled"},
    "OKX": lambda lire: {x["baseCcy"] for x in lire("https://www.okx.com/api/v5/public/instruments", {"instType": "SPOT"})["data"]
                         if x["quoteCcy"] in ("USDT", "USD") and x.get("state") == "live"},
    "KuCoin": lambda lire: {x["baseCurrency"] for x in lire("https://api.kucoin.com/api/v2/symbols")["data"]
                            if x["quoteCurrency"] in ("USDT", "USD") and x.get("enableTrading")},
    "Binance": lambda lire: {x["baseAsset"] for x in lire("https://api.binance.com/api/v3/exchangeInfo")["symbols"]
                             if x["quoteAsset"] == "USDT" and x["status"] == "TRADING"},
}


def _cotes(nom: str, lire):
    """(ensemble des actifs cotés, None) ou (None, motif de l'échec)."""
    try:
        return LISTES[nom](lire), None
    except ErreurSource as e:
        return None, str(e)[:110]
    except (KeyError, TypeError, AttributeError, ValueError, IndexError) as e:
        return None, f"réponse inattendue ({type(e).__name__})"


def _profondeur(symbole: str, lire, debut: pd.Timestamp, maintenant: pd.Timestamp, jours: int) -> str:
    """« ok » si la source de cet actif remonte jusqu'à `debut`, sinon le premier jour qu'elle donne. Bougies à la journée, pour ne
    faire qu'une ou deux requêtes : des fenêtres de 299 jours (Coinbase ne donne pas plus de 300 bougies par requête)."""
    def fenetre(t, fin):
        if symbole in reel.PARTICULIERES:
            produit = reel.PARTICULIERES[symbole][1]
            rep = lire(reel.KUCOIN, {"symbol": produit, "type": "1day", "startAt": int(t.timestamp()), "endAt": int(fin.timestamp())})
            return reel._donnees_kucoin(rep, produit)
        rep = lire(f"{COINBASE}/products/{PRODUITS[symbole]}/candles", {"granularity": 86400, "start": reel._iso(t), "end": reel._iso(fin)})
        return rep if isinstance(rep, list) else []

    t = debut
    try:
        while t < maintenant:
            fin = min(t + pd.Timedelta(days=299), maintenant)
            rep = fenetre(t, fin)
            if rep:
                premier = pd.Timestamp(min(int(x[0]) for x in rep), unit="s", tz="UTC")
                if premier - debut <= reel.TOLERANCE_DEBUT:
                    return "ok"
                return f"COURT : depuis le {premier:%Y-%m-%d} ({(maintenant - premier).days} j sur {jours})"
            t = fin
    except ErreurSource as e:
        return f"erreur ({str(e)[-30:]})"
    except (TypeError, ValueError, IndexError):
        return "réponse inattendue"
    return "absent"


def verifier_sources(lire=lire_http, *, maintenant=None, jours: int = JOURS_DE_BOUGIES, ecrire=print, pause: float = 0.12,
                     dormir=time.sleep) -> int:
    """Dit quelles sources répondent d'ici et quelles bourses cotent les actifs suivis. Renvoie 0 si Coinbase suffit, 1 sinon."""
    maintenant = pd.Timestamp.now(tz="UTC") if maintenant is None else pd.Timestamp(maintenant).tz_convert("UTC")
    debut = (maintenant.floor("h") - pd.Timedelta(days=jours)).normalize()
    cotes, motifs = {}, {}
    for nom in LISTES:
        cotes[nom], motifs[nom] = _cotes(nom, lire)

    def bourse_de(s):
        return reel.PARTICULIERES[s][0] if s in reel.PARTICULIERES else "Coinbase"

    profondeur = {}
    for s in SYMBOLES:
        if cotes[bourse_de(s)] is None or s not in cotes[bourse_de(s)]:
            profondeur[s] = "—"
            continue
        profondeur[s] = _profondeur(s, lire, debut, maintenant, jours)
        dormir(pause)

    try:
        fg = reel.fear_greed(lire, jours=3)
        fg_txt = f"répond (dernière valeur : {int(fg.iloc[-1])} le {fg.index[-1]:%Y-%m-%d})"
        fg_ok = True
    except ErreurSource as e:
        fg_txt, fg_ok = f"ne répond pas : {str(e)[:110]}", False

    def case(nom, s):
        if cotes[nom] is None:
            return "inaccessible"
        return "oui" if s in cotes[nom] else "non"

    lignes = [f"### Sources de données, essai du {maintenant:%Y-%m-%d %H:%M} UTC", "",
              "| Actif | " + " | ".join(LISTES) + " | Historique |", "|---|" + "---|" * (len(LISTES) + 1)]
    for s in SYMBOLES:
        lignes.append(f"| {s} | " + " | ".join(case(n, s) for n in LISTES) + f" | {profondeur[s]} |")
    lignes += ["", "Prix : " + reel.libelle_source() + ".", "", "Bourses :"]
    for nom in LISTES:
        lignes.append(f"- {nom} : " + (f"répond, {len(cotes[nom])} actifs cotés en dollars ou en USDT" if cotes[nom] is not None
                                       else f"inaccessible depuis cette machine ({motifs[nom]})"))
    lignes.append(f"- Fear & Greed (alternative.me) : {fg_txt}")
    manquants = [s for s in SYMBOLES if case(bourse_de(s), s) != "oui" or profondeur[s] != "ok"]
    lignes += ["", (f"Les sources suffisent pour les {len(SYMBOLES)} actifs." if not manquants and fg_ok
                    else "À régler avant le premier calcul : " + (", ".join(manquants) if manquants else "Fear & Greed")
                    + (" (Fear & Greed ne répond pas)." if manquants and not fg_ok else "."))]
    texte = "\n".join(lignes)
    ecrire(texte)
    resume = os.environ.get("GITHUB_STEP_SUMMARY")
    if resume:
        with open(resume, "a", encoding="utf-8") as f:
            f.write(texte + "\n")
    return 0 if not manquants and fg_ok else 1


# ------------------------------------------------------------------------------------------------------------------ essai à blanc

def essai_a_blanc(jours_en_arriere: int = 1, *, lire=lire_http, maintenant=None, ecrire=print, **options) -> int:
    """Rejoue le calcul des derniers jours sur les prix réels, avec un journal en mémoire : rien n'est enregistré ni publié.

    Il montre ce que le moteur fait des vraies données (régime, signaux, propositions) sans rien inscrire au journal, qui doit
    rester le compte rendu de ce qui a été calculé en direct. Le premier calcul rejoué est celui d'il y a `jours_en_arriere` jours."""
    maintenant = pd.Timestamp.now(tz="UTC") if maintenant is None else pd.Timestamp(maintenant).tz_convert("UTC")
    premier = maintenant.tz_convert(FUSEAU).date() - timedelta(days=jours_en_arriere)
    r = executer(":memory:", None, maintenant=maintenant, lire=lire, premier_jour=premier, **options)
    d = construire(r["app"])
    lignes = [f"### Essai à blanc du {maintenant:%Y-%m-%d %H:%M} UTC (rien n'est enregistré ni publié)", "",
              f"{r['calculs']} calcul(s) rejoué(s) à partir du {premier:%Y-%m-%d} · {r['propositions']} proposition(s) · "
              f"{r['heures_sans_bougie']} heure(s) sans bougie · Fear & Greed : {'lu' if r['fear_greed'] else 'indisponible'}"]
    if r["manquantes_par_actif"]:
        lignes.append("Heures sans bougie, par actif : " + " · ".join(f"{a} {n}" for a, n in sorted(r["manquantes_par_actif"].items(), key=lambda x: -x[1])))
    for j in d["jours"]:
        m = j["marche"]
        lignes += ["", f"**{j['jour']}** · {j['calcule_txt']} · régime : {m['regime']} · BTC {m['btc']:,.0f} $ · "
                       f"Fear & Greed {m['fear_greed']} · {j['nb_declencheurs']} déclencheur(s)".replace(",", " ")]
        for tid in j["propositions"]:
            t = d["trades"][tid]
            lignes.append(f"- {t['actif']} ({t['declencheur']}, {t['statut']}) : entrée {t['entree']:.6g}, stop {t['stop_initial']:.6g} "
                          f"(distance {t['distance_stop']:.1%}), risque {t['risque']:.2%}, réducteurs : {', '.join(map(str, t['reducteurs'])) or 'aucun'}")
        if not j["propositions"]:
            lignes.append("Aucun trade. " + (json.dumps(j["raisons"], ensure_ascii=False)[:400] if j["raisons"] else ""))
    lectures = d["signaux_actifs"]["BTC"]["lectures"]
    lignes += ["", "Signaux de BTC au dernier calcul : " + " · ".join(f"{x['id']} {x['etat']}" for x in lectures)]
    lignes += ["", "Les 5 signaux sans source gratuite sont « Indisponibles » et n'entrent pas dans le calcul."]
    ecrire("\n".join(lignes))
    return 0


# -------------------------------------------------------------------------------------------------------------------- commande

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="donnees/journal.db", help="fichier SQLite du journal (créé au premier passage)")
    ap.add_argument("--json", default="instantane.json", help="instantané que la page lit")
    ap.add_argument("--jours", type=int, default=JOURS_DE_BOUGIES, help="jours de bougies à télécharger")
    ap.add_argument("--verifier", action="store_true", help="vérifie les sources sans rien calculer")
    ap.add_argument("--essai", type=int, nargs="?", const=1, default=None, metavar="JOURS",
                    help="rejoue à blanc le calcul des JOURS derniers jours (1 par défaut) ; rien n'est enregistré")
    a = ap.parse_args(argv)
    if a.verifier:
        return verifier_sources(jours=a.jours)
    if a.essai is not None:
        try:
            return essai_a_blanc(a.essai, jours=a.jours)
        except ErreurSource as e:
            print("ÉCHEC :", e, file=sys.stderr)
            return 1
    try:
        r = executer(a.db, a.json, jours=a.jours)
    except JournalAltere as e:
        print("ARRÊT :", e, file=sys.stderr)
        return 3
    except ErreurSource as e:
        print("ÉCHEC :", e, file=sys.stderr)
        return 1
    dernier = pd.Timestamp(r["dernier_calcul"]).tz_convert(FUSEAU).strftime("%d/%m/%Y %H:%M") if r["dernier_calcul"] else "aucun"
    print(f"{r['calculs_faits']} nouveau(x) calcul(s) · {r['calculs']} au total (dernier : {dernier}) · {r['propositions']} proposition(s) · "
          f"journal intact ({r['journal_lignes']} lignes) · {r['heures_sans_bougie']} heure(s) sans bougie remplacée(s) par un prix plat")
    if r["manquantes_par_actif"]:
        detail = " · ".join(f"{a} {n}" for a, n in sorted(r["manquantes_par_actif"].items(), key=lambda x: -x[1])[:10])
        print(f"heures sans bougie, par actif (les plus nombreuses) : {detail}")
    if r["ecrit"]:
        print("instantané écrit :", a.json)
    else:
        print("Pas encore de calcul : le premier se fait à 09:00 (heure de Paris). Aucun instantané écrit.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
