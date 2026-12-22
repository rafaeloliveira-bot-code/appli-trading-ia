"use strict";
/* Détail d'une proposition : prix simulé, graphique, « Et si le prix allait à… », signaux, instrument, suivi.
   Aucune taille de position, aucun levier à régler, aucun objectif de gain. L'application ne passe aucun ordre. */

function legendeGraphique(avant) {
  return h("div", { class: "legende" },
    h("span", {}, h("span", { class: "sw g" }), "Gain : au-dessus de l'entrée · ", h("span", { class: "sw p" }), "Perte possible : entre l'entrée et le stop · ",
      h("span", { class: "sw s" }), "Sous le stop : le trade est terminé"),
    h("span", {}, "Bougie creuse : journée de hausse · bougie pleine : journée de baisse · trait plein : entrée · pointillé : stop"),
    avant ? h("span", {}, estFictif() ? "▶ prix simulé · ○ prix testé (curseur ci-dessous)" : "▶ prix au calcul · ○ prix testé (curseur ci-dessous)") : h("span", {}, "● entrée et ● sortie, étiquetées sur le graphique"));
}

function blocQuoiSi(t, svg) {
  const dist = t.entree - t.stop_initial;
  const choix = [["Il chute", t.stop_initial], ["Il stagne", t.entree], ["Il monte", t.entree + dist * 2]];
  const idCurseur = nouvelId("qs");
  const curseur = h("input", { type: "range", id: idCurseur, min: t.stop_initial - dist * 0.3, max: t.entree + dist * 3, step: dist / 50, value: t.entree });
  const valeur = h("strong", { class: "mono" });
  const sortie = h("p", { class: "resume-quoi-si" });
  const puces = choix.map(([lib, v]) => h("button", { type: "button", class: "puce", "aria-pressed": "false", onclick: () => { curseur.value = v; maj(v); } }, lib));
  function maj(v) {
    v = Number(v);
    valeur.textContent = fmtPrix(v);
    let texte;
    if (v <= t.stop_initial) {
      texte = `Le prix est au stop ou dessous : le trade est terminé à ${fmtPrix(t.stop_initial)}. Perte prévue : ${fmtR(-1 - t.frais_r)} (1 R de risque, plus les frais).`;
    } else {
      const brut = (v - t.entree) / dist;
      texte = `Si l'entrée est prise : ${fmtR(brut)} avant frais, ${fmtR(brut - t.frais_r)} après frais. ` +
        (v < t.entree ? "Le trade reste ouvert tant que le stop n'est pas touché. " : "") +
        `Le stop suiveur serait à ${fmtPrix(Math.max(t.stop_initial, v - dist))} : il ne descend jamais.`;
    }
    sortie.textContent = `${fmtPctSigne((v - t.entree) / t.entree)} par rapport à l'entrée. ${texte}`;
    if (svg.majTeste) svg.majTeste(v);
    puces.forEach((p, i) => p.setAttribute("aria-pressed", String(Math.abs(choix[i][1] - v) < dist / 100)));
  }
  curseur.addEventListener("input", () => maj(curseur.value));
  maj(t.entree);
  return h("div", { class: "carte quoi-si" },
    h("h3", {}, "Et si le prix allait à…"),
    h("div", { class: "puces", role: "group", "aria-label": "Hypothèses de prix" }, puces),
    h("label", { for: idCurseur }, "Prix testé : ", valeur), curseur, sortie,
    h("p", { class: "petit discret" }, `Sortie : un stop qui suit la hausse, sans objectif fixe. Ici, il suit le prix à ${fmtPrix(dist)} de distance. ` +
      "Dans l'application, cette distance dépend de la volatilité."));
}

function sectionSignaux(t) {
  const lectures = t.lectures || t.signaux.map(([id, etat]) => ({ id, etat, detail: null, source: null }));
  const pour = lectures.filter((x) => x.etat === "Pour"), contre = lectures.filter((x) => x.etat === "Contre");
  const autres = lectures.filter((x) => x.etat !== "Pour" && x.etat !== "Contre");
  const bloc = (titre, liste, vide) => h("section", { class: "carte" }, h("h3", {}, titre),
    liste.length ? h("div", { class: "liste-signaux" }, liste.map((x) => carteSignal(x))) : h("p", { class: "petit discret" }, vide));
  return [
    bloc(`Ce qui soutient (${pour.length})`, pour, "Aucun signal ne soutient cette proposition."),
    bloc(`Ce qui contredit (${contre.length})`, contre, "Aucun signal ne contredit cette proposition."),
    autres.length ? h("details", { class: "carte" }, h("summary", {}, `Neutres, risque et indisponibles (${autres.length})`),
      h("div", { class: "liste-signaux" }, autres.map((x) => carteSignal(x)))) : null,
  ];
}

function blocInstrument(t) {
  const ins = t.instrument;
  if (!ins) return null;
  const comptant = ins.instrument === "comptant";
  return h("section", { class: "carte" }, h("h3", {}, "Instrument"),
    h("p", {}, h("strong", {}, comptant ? "Comptant, sans levier" : "Contrat à effet de levier"), ins.raison ? " · " + ins.raison : ""),
    ins.duree_prevue_jours ? h("p", { class: "petit discret" }, `Durée prévue : environ ${ins.duree_prevue_jours} jours.`) : null,
    comptant ? null : h("p", { class: "petit" }, `Levier maximal selon la règle : ${fmtNombre(ins.levier_max, 1)}×. Aucun levier n'est préréglé : ce n'est pas un réglage de l'application.`),
    h("details", {}, h("summary", {}, "Règles sur le levier"), h("ul", { class: "petit" }, App.D.levier_regles.map((r) => h("li", {}, r)))));
}

function blocResultat(t) {
  const r = resultatTrade(t);
  const titre = t.statut === "termine" ? "Comment ça s'est terminé" : t.statut === "expiree" ? "Proposition expirée" : "Où en est ce trade";
  const phrase = t.statut === "termine" ? "frais compris" : t.statut === "expiree" ? "ni gain ni perte : sans entrée, rien n'est compté" : "pas encore de résultat";
  return h("section", { class: "carte" }, h("h3", {}, titre),
    h("p", { class: "rangee" }, h("span", { class: "res " + r.classe }, r.texte), h("span", { class: "petit discret" }, phrase)),
    h("div", { class: "etapes" }, t.etapes.map((e) => h("div", { class: "etape" }, h("time", {}, e.quand), h("span", {}, e.texte)))));
}

function boutonSuivre(t) {
  const b = h("button", { type: "button", class: "bouton bleu bascule", "aria-pressed": "false" });
  const maj = () => { const s = estSuivi(t.id); b.setAttribute("aria-pressed", String(s)); b.textContent = s ? "Suivi · toucher pour ne plus suivre" : "Suivre ce trade"; };
  b.addEventListener("click", () => {
    suivre(t.id, !estSuivi(t.id));
    maj();
    App.majCloche();
    if (ETAT.onglet === "history" && ETAT.histFiltre === "suivies") App.rendre();
  });
  maj();
  return b;
}

function construireDetail(t, origine) {
  const histoire = origine === "history";
  const vivant = t.statut === "proposee" || t.statut === "ouvert";
  const avecDirect = !histoire || vivant;
  const dist = (t.entree - t.stop_initial) / t.entree;
  const d = avecDirect ? directDe(t) : null;
  const plage = [t.stop_initial - (t.entree - t.stop_initial) * 0.3, t.entree + (t.entree - t.stop_initial) * 3];
  const svg = graphiqueTrade(t, { mode: histoire ? "complet" : "avant", plage: histoire ? undefined : plage, direct: d ? d.p : undefined });
  if (d && svg.majDirect) d.abonner(svg, (p) => svg.majDirect(p));

  const racine = h("div", { class: "detail" });
  racine.append(h("div", { class: "detail-entete" },
    h("button", { type: "button", class: "retour", onclick: () => App.fermerDetail() }, icone("retour", 20), "Retour"),
    h("h2", { id: "titre-detail" }, `${t.actif} · ${libSens(t)}`), pastilleNiveau(t.niveau)));

  racine.append(h("section", { class: "carte trade" },
    h("p", { class: "petit discret" }, `Calculée le ${t.cree_txt} · valable jusqu'à ${t.expire_txt}`),
    h("div", { class: "grille2" },
      h("div", { class: "bloc" }, h("span", { class: "etiquette" }, t.entree_immediate ? "Entrée, au prix du calcul" : "Entrée, si le prix atteint ce niveau"), h("span", { class: "valeur" }, fmtPrix(t.entree))),
      h("div", { class: "bloc" }, h("span", { class: "etiquette" }, "Stop de sécurité"), h("span", { class: "valeur" }, fmtPrix(t.stop_initial)),
        h("span", { class: "tres-petit discret" }, MOINS + fmtPct(dist, 1)))),
    d ? ligneDirect(t) : null, svg, legendeGraphique(!histoire),
    h("p", { class: "petit discret" }, "Une bougie, c'est une journée : le corps va de l'ouverture à la clôture, la mèche montre le plus haut et le plus bas. " +
      (estFictif() ? "Le prix en direct ne change ni l'entrée ni le stop, calculés à 09:00. Les prix sont simulés." : "Le prix ne change ni l'entrée ni le stop, calculés à 09:00.")),
    barreCompte(t.compte)));

  if (!histoire) racine.append(blocQuoiSi(t, svg));
  if (!histoire && (t.statut === "termine" || t.statut === "expiree")) {
    racine.append(h("section", { class: "carte" }, h("h3", {}, "Ce qui s'est passé ensuite"),
      h("p", {}, t.statut === "termine" ? `Le trade a été pris puis s'est terminé : ${fmtR(t.r_net)}, frais compris.` : "Le prix d'entrée n'a pas été atteint avant 15:00 : aucun trade."),
      h("button", { type: "button", class: "bouton contour", onclick: () => App.ouvrirDetail(t.id, "history") }, "Voir comment ça s'est terminé")));
  }
  if (histoire) racine.append(blocResultat(t));
  racine.append(...sectionSignaux(t));
  const ins = blocInstrument(t);
  if (ins) racine.append(ins);

  racine.append(h("section", { class: "carte" },
    h("p", {}, h("strong", {}, App.D.meta.textes.taille_position)),
    h("p", { class: "petit" }, App.D.meta.textes.aucun_ordre),
    t.statut === "expiree" ? null : boutonSuivre(t),
    h("p", { class: "tres-petit discret" }, "Si vous suivez un trade, ses stops remontés et sa fin arrivent dans « Reçues » (cloche en haut)."),
    h("div", { class: "actions" },
      h("button", { type: "button", class: "bouton contour", onclick: () => App.ouvrirAssistant() }, "Demander à l'IA"),
      h("button", { type: "button", class: "bouton contour", onclick: () => { ETAT.histFiltre = "tous"; App.aller("history"); } }, "Voir comment ont fini les précédentes"))));
  return racine;
}

/* ---------- ouverture et fermeture (volet à droite sur grand écran, plein écran sur téléphone) ---------- */
let declencheurDetail = null;
const grandEcran = () => window.matchMedia("(min-width: 600px)").matches;

App.rendreDetail = function () {
  const ct = document.getElementById("detail");
  const avecDetail = ETAT.onglet === "today" || ETAT.onglet === "history";
  ct.hidden = grandEcran() ? !avecDetail : !ETAT.detail;
  vider(ct);
  if (ct.hidden) return;
  const t = ETAT.detail ? App.trade(ETAT.detail.id) : null;
  if (!t) {
    const j = App.jourParDate[ETAT.jour];
    const msg = ETAT.onglet === "today" && j && j.aucun_trade ? "Aucune proposition ce jour-là : rien à détailler." : "Choisissez une proposition pour voir son détail.";
    ct.append(h("div", { class: "carte detail-vide" }, h("p", {}, msg)));
    return;
  }
  ct.append(construireDetail(t, ETAT.detail.origine));
  ct.scrollTop = 0;
};

App.ouvrirDetail = function (id, origine) {
  declencheurDetail = document.activeElement;
  ETAT.detail = { id, origine };
  App.rendreDetail();
  App.majMiseEnPage();
  App.rendreAssistantColonne();
  document.querySelectorAll("[data-id]").forEach((el) => el.setAttribute("aria-current", String(el.dataset.id === id)));
  if (!grandEcran()) { const r = document.querySelector("#detail .retour"); if (r) r.focus({ preventScroll: true }); }
};

App.fermerDetail = function () {
  ETAT.detail = null;
  App.rendreDetail();
  App.majMiseEnPage();
  App.rendreAssistantColonne();
  document.querySelectorAll("[data-id]").forEach((el) => el.setAttribute("aria-current", "false"));
  if (declencheurDetail && declencheurDetail.isConnected) declencheurDetail.focus({ preventScroll: true });
  declencheurDetail = null;
};
