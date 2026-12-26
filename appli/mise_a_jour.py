"""Calcul quotidien sur données réelles : prix de Coinbase Exchange, indice Fear & Greed d'alternative.me, et les cinq autres signaux
sur des sources publiques gratuites (BGeometrics, Deribit, OKX, archives de Binance : voir `donnees/indicateurs.py`).

    python -m appli.mise_a_jour --db donnees/journal.db --json instantane.json
    python -m appli.mise_a_jour --verifier
    python -m appli.mise_a_jour --essai        # rejoue hier à blanc, sans rien enregistrer (ni lire les sources hors prix)
    python -m appli.mise_a_jour --lire-hors-prix   # lit les cinq signaux hors prix maintenant, sans rien calculer ni enregistrer

À chaque passage : télécharge les bougies à l'heure des 420 derniers jours (Coinbase, et KuCoin pour TRX), ouvre le journal (le crée au premier passage), fait les
calculs de 09:00 (heure de Paris) qui manquent, fait avancer les trades en cours, vérifie la chaîne du journal, puis écrit l'instantané
que la page lit. Le journal ne se récrit jamais : ce programme n'y ajoute que de nouvelles lignes.

Le premier calcul est celui du jour du premier passage, s'il est après 09:00 à Paris. Rien n'est rejoué dans le passé : ce journal
commence le jour où il est ouvert, et les calculs de la simulation n'y figurent pas (mode « direct », règle « v1.1-gratuit » depuis le
25 décembre 2026, « v1.0-prix » avant).

Les sources hors prix sont lues une fois par jour (UTC), au premier passage qui en a besoin, et la lecture est gardée dans
donnees/hors_prix.json : les passages suivants du même jour la reprennent sans rien demander (l'offre gratuite de BGeometrics est limitée
à 15 requêtes par jour). Un signal qui manquait à la première lecture est relu aux passages suivants ; les autres ne le sont pas.
Le fichier ne contient que les valeurs de ce jour et leur source, jamais une série.

`--verifier` ne calcule rien : il dit si les sources répondent depuis cette machine, quelles bourses cotent les 20 actifs suivis
et depuis quand la source de chaque actif remonte.

Codes de sortie : 0 tout va bien · 1 une source ne répond pas comme prévu · 2 (--lire-hors-prix) un signal manque · 3 la chaîne du journal est altérée.
"""
from __future__ import annotations

import argparse
import functools
import json
import os
import sys
import time
from datetime import timedelta
from pathlib import Path

import pandas as pd

from .config import FUSEAU, MODE_DIRECT, REGLE_REELLE, SYMBOLES
from .donnees import indicateurs, reel
from .donnees.reel import COINBASE, PRODUITS, ErreurSource, FournisseurReel, lire_http, lire_octets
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


def executer(db: str, sortie_json: str | None, *, maintenant=None, lire=lire_http, octets=None, jours: int = JOURS_DE_BOUGIES,
             pause: float = 0.12, dormir=time.sleep, avertir=print, premier_jour=None, hors_prix: bool = True,
             cache_hors_prix: str | None = "auto") -> dict:
    """Un passage. Lève `ErreurSource` si les prix manquent, `JournalAltere` si la chaîne ne se vérifie plus.

    `premier_jour` : le jour (à Paris) du premier calcul si le journal est vide. Par défaut, aujourd'hui ; l'essai à blanc le recule.
    `hors_prix` : lire aussi les cinq signaux qui ne viennent pas du prix. Une source qui manque ne bloque jamais le calcul.
    `cache_hors_prix` : le fichier où la lecture du jour est gardée. « auto » : à côté du journal (aucun si le journal est en mémoire) ;
    `None` : aucun, chaque passage relit tout."""
    maintenant = pd.Timestamp.now(tz="UTC") if maintenant is None else pd.Timestamp(maintenant).tz_convert("UTC")
    octets = lire_octets if octets is None else octets  # résolu ici : les tests remplacent `lire_octets` pour ne jamais toucher au réseau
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
    jour_ref = marche.dernier_jour_clos(fin)  # le jour dont le prochain calcul lira les indicateurs : lus maintenant, ils ne valent que pour lui
    if cache_hors_prix == "auto":
        cache_hors_prix = None if db == ":memory:" else str(Path(db).parent / "hors_prix.json")
    gardee = None  # (jour, lecture) gardée par un passage précédent : celle du dernier jour lu
    if hors_prix and cache_hors_prix:
        try:
            gardee = indicateurs.lecture_gardee(Path(cache_hors_prix).read_text(encoding="utf-8"))
        except (OSError, ValueError):  # absent, illisible : on lit tout
            gardee = None
    deja = gardee[1] if gardee is not None and gardee[0] == jour_ref else None  # la lecture du jour d'aujourd'hui, déjà faite
    charge = None
    if hors_prix:
        # BGeometrics limite l'offre gratuite à 10 requêtes par heure et 15 par jour : deux essais au plus, au lieu des cinq par défaut
        lire_prudent = functools.partial(lire_http, essais=2, attente=4.0) if lire is lire_http else lire
        btc_ref = float(marche.j_c["BTC"][jour_ref])

        def charge():
            return indicateurs.lire_hors_prix(lire_prudent, octets, jour_ref, fin, btc_ref, avertir=avertir, deja=deja)
    fournisseur = FournisseurReel(marche, indice, charge, jour_hors_prix=jour_ref, gardee=gardee if hors_prix else None)
    app = Application(marche, fournisseur, journal, mode=MODE_DIRECT, regle=REGLE_REELLE)
    avant = len(journal.calculs)
    app.tick(fin, premier_jour=premier_jour or maintenant.tz_convert(FUSEAU).date())
    ok, lignes, erreur = journal.verifier()
    if not ok:
        raise JournalAltere(f"journal altéré : {erreur}")

    ecrit = False
    if journal.calculs and sortie_json:
        _ecrire(sortie_json, en_json(construire(app)))
        ecrit = True
    lecture, servie = fournisseur.hors_prix(), fournisseur.lecture_servie()
    if lecture is not None and cache_hors_prix and lecture != deja:  # une première lecture du jour, ou des signaux relus
        Path(cache_hors_prix).parent.mkdir(parents=True, exist_ok=True)
        _ecrire(cache_hors_prix, indicateurs.lecture_en_texte(jour_ref, maintenant, lecture))
    return {"calculs_faits": len(journal.calculs) - avant, "calculs": len(journal.calculs), "propositions": len(journal.propositions),
            "dernier_calcul": journal.calculs[-1]["instant"] if journal.calculs else None, "ecrit": ecrit, "journal_lignes": lignes,
            "heures_sans_bougie": sum(marche.manquantes.values()), "manquantes_par_actif": {a: n for a, n in marche.manquantes.items() if n},
            "fear_greed": indice_ok, "hors_prix": None if servie is None else servie[1].bilan,
            "hors_prix_repris": [] if servie is None else list(servie[1].repris), "hors_prix_jour": None if servie is None else servie[0],
            "journal": journal, "app": app}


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

def _lignes_hors_prix(bilan: dict | None, repris=(), jour=None) -> list[str]:
    """Pour le compte rendu : ce que chacune des cinq sources hors prix a donné, ou pourquoi elle manque."""
    if bilan is None:
        return ["Signaux hors prix : non lus dans ce passage (ni calcul ni page à produire)."]
    noms = {"sth": "coût des détenteurs récents", "mvrv": "prix réalisé (MVRV)", "losses": "pertes réalisées", "fund": "funding et open interest",
            "basis": "basis"}
    lignes = [f"- {k} ({noms[k]}) : {bilan.get(k, 'non lu')}" + (" [repris du fichier, source non relue]" if k in repris else "")
              for k in ("sth", "mvrv", "losses", "fund", "basis")]
    return [f"Signaux hors prix{'' if jour is None else f' (jour clos {pd.Timestamp(jour):%d/%m/%Y})'} :"] + lignes


def essai_a_blanc(jours_en_arriere: int = 1, *, lire=lire_http, maintenant=None, ecrire=print, hors_prix: bool = False, **options) -> int:
    """Rejoue le calcul des derniers jours sur les prix réels, avec un journal en mémoire : rien n'est enregistré ni publié.

    Les signaux hors prix n'y sont lus que si `hors_prix` : leur source gratuite est limitée à 15 requêtes par jour et l'essai n'a pas accès à
    la lecture gardée par le passage quotidien. C'est ce passage qui les lit, et son compte rendu (donnees/dernier_calcul.txt) les détaille.

    Il montre ce que le moteur fait des vraies données (régime, signaux, propositions) sans rien inscrire au journal, qui doit
    rester le compte rendu de ce qui a été calculé en direct. Le premier calcul rejoué est celui d'il y a `jours_en_arriere` jours."""
    maintenant = pd.Timestamp.now(tz="UTC") if maintenant is None else pd.Timestamp(maintenant).tz_convert("UTC")
    premier = maintenant.tz_convert(FUSEAU).date() - timedelta(days=jours_en_arriere)
    r = executer(":memory:", None, maintenant=maintenant, lire=lire, premier_jour=premier, hors_prix=hors_prix, **options)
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
    if hors_prix:
        lignes += ["", *_lignes_hors_prix(r["hors_prix"], r["hors_prix_repris"], r["hors_prix_jour"])]
    else:
        lignes += ["", "Signaux hors prix : non lus dans cet essai (leur source gratuite est limitée à 15 requêtes par jour). "
                       "Le passage quotidien les lit et les détaille dans donnees/dernier_calcul.txt."]
    lignes += ["Un signal « Indisponible » n'entre pas dans le calcul ce jour-là."]
    ecrire("\n".join(lignes))
    return 0


def lire_signaux_hors_prix(*, lire=lire_http, octets=None, maintenant=None, ecrire=print, avertir=print, dormir=time.sleep) -> int:
    """Lit les cinq signaux hors prix pour le dernier jour clos, comme le fera le prochain calcul : un contrôle des sources réelles.

    Rien n'est calculé, enregistré ni gardé : le passage quotidien fait sa propre lecture. Celle-ci dépense 4 des 15 requêtes gratuites du
    jour de BGeometrics, donc à ne lancer qu'au besoin. Elle écrit, pour chaque signal, ce qui a été lu, de quelle source et de quelle date."""
    maintenant = pd.Timestamp.now(tz="UTC") if maintenant is None else pd.Timestamp(maintenant).tz_convert("UTC")
    octets = lire_octets if octets is None else octets
    fin = maintenant.floor("h")
    jour_ref = fin.normalize() - pd.Timedelta(days=1)  # la règle de `Marche.dernier_jour_clos`
    try:
        btc = float(reel.bougies_coinbase("BTC-USD", fin - pd.Timedelta(hours=24), fin, lire, dormir=dormir)["c"].iloc[-1])
    except ErreurSource as e:
        ecrire(f"ÉCHEC : le prix du bitcoin manque ({e}) : le basis ne peut pas être contrôlé.")
        return 1
    lire_prudent = functools.partial(lire_http, essais=2, attente=4.0) if lire is lire_http else lire
    requetes = []

    def compter(url, params=None):
        if "bitcoin-data.com" in url:
            requetes.append(url)
        return lire_prudent(url, params)

    debut = time.monotonic()
    lecture = indicateurs.lire_hors_prix(compter, octets, jour_ref, fin, btc, avertir=avertir)
    lignes = [f"### Lecture des signaux hors prix du {maintenant:%Y-%m-%d %H:%M} UTC, pour le jour clos {jour_ref:%Y-%m-%d} (rien n'est calculé ni enregistré)", "",
              f"BTC {btc:,.0f} $ chez Coinbase · {len(requetes)} requête(s) à bitcoin-data.com · {time.monotonic() - debut:.0f} s".replace(",", " "), "",
              *_lignes_hors_prix(lecture.bilan), "", "Valeurs lues :"]
    lignes += [f"- {champ} = {valeur:.6g}" for champ, valeur in sorted(lecture.valeurs.items())]
    lignes += ["", "Source affichée pour chaque signal :"]
    par_source: dict[str, list[str]] = {}
    for champ, texte in sorted(lecture.sources.items()):
        par_source.setdefault(texte, []).append(champ)
    lignes += [f"- {', '.join(champs)} : {texte}" for texte, champs in par_source.items()]
    ecrire("\n".join(lignes))
    return 0 if all(v.startswith("ok") for v in lecture.bilan.values()) else 2


# -------------------------------------------------------------------------------------------------------------------- commande

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="donnees/journal.db", help="fichier SQLite du journal (créé au premier passage)")
    ap.add_argument("--json", default="instantane.json", help="instantané que la page lit")
    ap.add_argument("--jours", type=int, default=JOURS_DE_BOUGIES, help="jours de bougies à télécharger")
    ap.add_argument("--verifier", action="store_true", help="vérifie les sources sans rien calculer")
    ap.add_argument("--essai", type=int, nargs="?", const=1, default=None, metavar="JOURS",
                    help="rejoue à blanc le calcul des JOURS derniers jours (1 par défaut) ; rien n'est enregistré")
    ap.add_argument("--lire-hors-prix", action="store_true",
                    help="lit les cinq signaux hors prix maintenant (4 des 15 requêtes gratuites du jour de BGeometrics), sans rien calculer ni enregistrer")
    ap.add_argument("--avec-hors-prix", action="store_true",
                    help="avec --essai : lit aussi les cinq signaux hors prix (BGeometrics : 4 des 15 requêtes gratuites du jour)")
    a = ap.parse_args(argv)
    if a.verifier:
        return verifier_sources(jours=a.jours)
    if a.lire_hors_prix:
        return lire_signaux_hors_prix()
    if a.essai is not None:
        try:
            return essai_a_blanc(a.essai, jours=a.jours, hors_prix=a.avec_hors_prix)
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
    print("\n".join(_lignes_hors_prix(r["hors_prix"], r["hors_prix_repris"], r["hors_prix_jour"])))
    if r["ecrit"]:
        print("instantané écrit :", a.json)
    else:
        print("Pas encore de calcul : le premier se fait à 09:00 (heure de Paris). Aucun instantané écrit.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
