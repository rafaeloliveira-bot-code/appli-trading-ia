"""Un faux Coinbase Exchange, un faux KuCoin et un faux alternative.me, bâtis sur les bougies d'un marché fictif.

`FauxCoinbase` imite ce que la documentation de Coinbase décrit et ce que `appli.donnees.reel` suppose : au plus 300 bougies par
requête, de la plus récente à la plus ancienne, une ligne [heure, bas, haut, ouverture, clôture, volume] par heure ayant eu des
échanges. KuCoin : {"code": "200000", "data": [[heure, ouverture, clôture, haut, bas, volume, chiffre], ...]}, au plus 1500 bougies,
en chaînes de caractères. Il sert de `lire(url, params)`. Aucun réseau. Ce n'est PAS la vraie API : il ne prouve que la logique d'ici.
"""
from __future__ import annotations

import math

import pandas as pd

from appli.donnees.marche import UNE_HEURE
from appli.donnees.reel import COINBASE, FEAR_GREED, KUCOIN, ErreurSource, ProduitIntrouvable


class FauxCoinbase:
    def __init__(self, marche, *, maintenant=None, trous=(), absents=(), debut_tardif=None, fin_ancienne=None, fin_incluse=True,
                 sans_fear_greed=False, absents_kucoin=()):
        self.m = marche
        self.maintenant = pd.Timestamp(maintenant) if maintenant is not None else marche.idx[-1]
        self.trous = {pd.Timestamp(t) for t in trous}  # heures sans bougie, pour tous les produits
        self.absents = set(absents)  # symboles que Coinbase ne cote pas
        self.absents_kucoin = set(absents_kucoin)  # symboles que KuCoin ne cote pas
        self.debut_tardif = {s: pd.Timestamp(t) for s, t in (debut_tardif or {}).items()}  # symbole -> premier relevé
        self.fin_ancienne = pd.Timestamp(fin_ancienne) if fin_ancienne is not None else None  # plus aucune bougie après cet instant
        self.fin_incluse = fin_incluse  # `end` compris dans la réponse, ou non
        self.sans_fear_greed = sans_fear_greed
        self.appels: list[tuple] = []

    def __call__(self, url, params=None):
        params = dict(params or {})
        self.appels.append((url, params))
        if url == f"{COINBASE}/products":
            return [{"id": f"{s}-USD", "base_currency": s, "quote_currency": "USD", "status": "online"}
                    for s in self.m.symboles if s not in self.absents]
        if url == FEAR_GREED:
            return self._fear_greed(int(params["limit"]))
        if url == KUCOIN:
            return self._kucoin(params)
        if "/products/" not in url:  # une source que ce faux ne joue pas (indicateurs hors prix, sauf si le test les ajoute) : elle ne répond pas
            raise ErreurSource(f"{url} : source non simulée dans ce test")
        symbole = url.split("/products/")[1].split("-")[0]
        if symbole in self.absents:
            raise ProduitIntrouvable(f"{url} : introuvable (HTTP 404)")
        debut, fin = pd.Timestamp(params["start"]), pd.Timestamp(params["end"])
        if int(params["granularity"]) == 86400:
            return self._a_la_journee(symbole, debut, fin)
        assert fin - debut <= 299 * UNE_HEURE, "Coinbase refuse plus de 300 bougies par requête"
        k = self.m.col(symbole)
        i0 = self.m.idx.searchsorted(debut, side="left")
        i1 = self.m.idx.searchsorted(fin, side="right" if self.fin_incluse else "left")
        premier = self.debut_tardif.get(symbole)
        lignes = []
        for i in range(i0, i1):
            t = self.m.idx[i]
            if t in self.trous or (premier is not None and t < premier) or (self.fin_ancienne is not None and t > self.fin_ancienne):
                continue
            o, h, l, c, v = (float(a[i, k]) for a in (self.m.o, self.m.h, self.m.l, self.m.c, self.m.v))
            lignes.append([int(t.timestamp()), l, h, o, c, v / c])
        return lignes[::-1]

    def _a_la_journee(self, symbole, debut, fin):
        """Bougies d'une journée, de la plus récente à la plus ancienne ; seul `debut_tardif` est imité."""
        assert fin - debut <= 299 * pd.Timedelta(days=1), "Coinbase refuse plus de 300 bougies par requête"
        k, premier = self.m.col(symbole), self.debut_tardif.get(symbole)
        lignes, jour = [], debut.normalize()
        while jour < fin:
            i0 = self.m.idx.searchsorted(jour, side="left")
            i1 = self.m.idx.searchsorted(jour + pd.Timedelta(days=1), side="left")
            heures = [i for i in range(i0, i1) if premier is None or self.m.idx[i] >= premier]
            if heures:
                bas = min(float(self.m.l[i, k]) for i in heures)
                haut = max(float(self.m.h[i, k]) for i in heures)
                volume = sum(float(self.m.v[i, k]) / float(self.m.c[i, k]) for i in heures)
                lignes.append([int(jour.timestamp()), bas, haut, float(self.m.o[heures[0], k]), float(self.m.c[heures[-1], k]), volume])
            jour += pd.Timedelta(days=1)
        return lignes[::-1]

    def _kucoin(self, params):
        symbole = params["symbol"].split("-")[0]
        if symbole in self.absents_kucoin:
            return {"code": "400100", "msg": "This pair is not provided at present"}
        debut = pd.Timestamp(int(params["startAt"]), unit="s", tz="UTC")
        fin = pd.Timestamp(int(params["endAt"]), unit="s", tz="UTC")
        if params["type"] == "1day":
            assert fin - debut <= 1499 * pd.Timedelta(days=1), "KuCoin refuse plus de 1500 bougies par requête"
            return {"code": "200000", "data": [[str(x[0]), str(x[3]), str(x[4]), str(x[2]), str(x[1]), str(x[5]), str(x[5] * x[4])]
                                                for x in self._a_la_journee(symbole, debut, fin)]}
        assert params["type"] == "1hour" and fin - debut <= 1499 * UNE_HEURE, "KuCoin refuse plus de 1500 bougies par requête"
        k, premier = self.m.col(symbole), self.debut_tardif.get(symbole)
        i0 = self.m.idx.searchsorted(debut, side="left")
        i1 = self.m.idx.searchsorted(fin, side="right" if self.fin_incluse else "left")
        lignes = []
        for i in range(i0, i1):
            t = self.m.idx[i]
            if t in self.trous or (premier is not None and t < premier) or (self.fin_ancienne is not None and t > self.fin_ancienne):
                continue
            o, h, l, c, v = (float(a[i, k]) for a in (self.m.o, self.m.h, self.m.l, self.m.c, self.m.v))
            lignes.append([str(int(t.timestamp())), repr(o), repr(c), repr(h), repr(l), repr(v / c), repr(v)])
        return {"code": "200000", "data": lignes[::-1]}

    @staticmethod
    def valeur_fear_greed(jour: pd.Timestamp) -> int:
        return int(round(50 + 40 * math.sin(jour.toordinal() / 5)))

    def _fear_greed(self, limite: int) -> dict:
        if self.sans_fear_greed:
            raise ErreurSource(f"{FEAR_GREED} : HTTP 503 après 5 essais")
        dernier = self.maintenant.normalize()
        jours = [dernier - pd.Timedelta(days=k) for k in range(limite)]
        return {"name": "Fear and Greed Index", "metadata": {"error": None},
                "data": [{"value": str(self.valeur_fear_greed(j)), "value_classification": "Neutral", "timestamp": str(int(j.timestamp()))}
                         for j in jours]}
