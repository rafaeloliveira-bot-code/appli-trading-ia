"use strict";
/* Écran « Historique » : les propositions (jamais modifiées ni effacées) et le bilan, en R net de frais.
   Le taux de réussite s'affiche toujours avec sa marge, et « Trop peu de trades pour conclure » tant qu'il y en a moins de 100. */
const PERIODES = [["30", "30 jours"], ["90", "3 mois"], ["all", "Tout"]];
const FILTRES_HIST = [["tous", "Toutes"], ["cours", "En cours"], ["gagnees", "Gagnées"], ["perdues", "Perdues"], ["expirees", "Expirées"], ["suivies", "Suivies"]];
const PAGE_HIST = 30;

function filtreHist(t, f) {
  switch (f) {
    case "cours": return t.statut === "proposee" || t.statut === "ouvert";
    case "gagnees": return t.statut === "termine" && t.r_net > 0;
    case "perdues": return t.statut === "termine" && t.r_net <= 0;
    case "expirees": return t.statut === "expiree";
    case "suivies": return estSuivi(t.id);
    default: return true;
  }
}
function nomDeclencheur(code) {
  const s = (App.D.bilans.all.sante || []).find((x) => x.declencheur === code);
  return s ? s.nom : code;
}
function resumeTrade(t) {
  if (t.statut === "termine") return `Entrée ${fmtPrix(t.prix_entree)} → sortie ${fmtPrix(t.sortie.prix)} · ${t.compte.pour} pour, ${t.compte.contre} contre`;
  if (t.statut === "expiree") return `Entrée prévue ${fmtPrix(t.entree)}, jamais atteinte · ${t.compte.pour} pour, ${t.compte.contre} contre`;
  return `Entrée prévue ${fmtPrix(t.entree)} · stop ${fmtPrix(t.stop_actuel || t.stop_initial)}`;
}

function ligneRegistre() {
  const r = App.D.meta.registre;
  return h("p", { class: "registre" + (r.ok ? "" : " alerte"), role: r.ok ? null : "alert" },
    r.ok ? `Registre intact · ${fmtNombre(r.lignes)} lignes · empreinte ${String(r.tete).slice(0, 8)}…` : `Registre altéré : ${r.erreur || "à vérifier"}`);
}

function ligneProp(t) {
  const r = resultatTrade(t);
  return h("button", { type: "button", class: "ligne-prop", "data-id": t.id, "aria-current": String(!!ETAT.detail && ETAT.detail.id === t.id),
    onclick: () => App.ouvrirDetail(t.id, "history") },
  avatarActif(t.actif),
  h("span", { class: "principal" }, h("span", { class: "gras" }, `${t.actif} · ${libSens(t)}`),
    h("span", { class: "petit discret" }, `${t.cree_txt} · ${nomDeclencheur(t.declencheur)}`), h("span", { class: "tres-petit discret" }, resumeTrade(t))),
  h("span", { class: "res " + r.classe }, r.texte));
}

function vueListe(ct) {
  const debut = debutPeriode(ETAT.histPeriode);
  const tous = App.listeTrades.filter((t) => (!debut || t.cree_le >= debut) && filtreHist(t, ETAT.histFiltre));
  const visibles = tous.slice(0, PAGE_HIST * ETAT.histPages);
  ct.append(h("div", { class: "puces", role: "group", "aria-label": "Filtre des propositions" }, FILTRES_HIST.map(([id, lib]) =>
    h("button", { type: "button", class: "puce", "data-cle": "fh-" + id, "aria-pressed": String(ETAT.histFiltre === id),
      onclick: () => { ETAT.histFiltre = id; ETAT.histPages = 1; App.rendre(); } }, lib))));
  ct.append(h("p", { class: "petit discret" }, `${pluriel(tous.length, "proposition", "propositions")} sur la période.`));
  ct.append(tous.length ? h("div", { class: "liste-prop" }, visibles.map(ligneProp)) : h("section", { class: "carte" }, h("p", {}, "Aucune proposition ne correspond à ce filtre.")));
  if (visibles.length < tous.length) {
    ct.append(h("button", { type: "button", class: "bouton contour", "data-cle": "plus", onclick: () => { ETAT.histPages += 1; App.rendre(); } },
      `Voir plus (${tous.length - visibles.length} restantes)`));
  }
}

function vueBilan(ct) {
  const b = App.D.bilans[ETAT.histPeriode] || App.D.bilans.all;
  const stat = (etiq, val, note, cls) => h("div", { class: "bloc" }, h("span", { class: "etiquette" }, etiq),
    h("span", { class: "valeur " + (cls || "") }, val), note ? h("span", { class: "tres-petit discret" }, note) : null);
  ct.append(h("section", { class: "carte" },
    h("h2", {}, b.libelle), h("p", {}, b.texte_resume),
    b.n ? h("div", { class: "stats" },
      stat("Total", fmtR(b.total_r), "net de frais"),
      stat("Trades gagnants", fmtPct(b.taux), b.marge_texte),
      stat("Gain moyen", b.gagnes ? fmtR(b.gain_moyen_r) : "—"),
      stat("Perte moyenne", b.perdus ? fmtR(b.perte_moyenne_r) : "—", null, "orange"),
      stat("Pire repli", fmtR(-b.pire_repli_r), "du sommet au creux", "orange"),
      stat("Expirées", String(b.expirees), "ni gain ni perte")) : null));
  ct.append(h("section", { class: "carte " + (b.trop_peu ? "attention" : "info") },
    h("h3", {}, b.trop_peu ? "Trop peu de trades pour conclure" : "Une première lecture, pas une preuve"), h("p", {}, b.texte_trop_peu)));
  ct.append(h("section", { class: "carte" }, h("h3", {}, "Résultat cumulé, trade après trade"), graphiqueCourbe(b),
    h("p", { class: "petit discret" }, "En R : 1 R = le montant risqué sur un trade, frais compris.")));
  ct.append(h("section", { class: "carte" }, h("h3", {}, "Santé de chaque signal déclencheur"),
    h("p", { class: "petit discret" }, `Plus la barre se remplit, plus on approche du seuil de suspension (${fmtR(App.D.regle.seuil_suspension_r)} sur ${App.D.regle.trades_pour_conclure} trades).`),
    (b.sante || []).map((s) => h("div", { class: "sante" },
      h("div", { class: "rangee espace" }, h("strong", {}, s.nom), h("span", { class: "mono petit" }, fmtR(s.total_r))),
      h("div", { class: "barre", role: "meter", "aria-valuemin": 0, "aria-valuemax": 1, "aria-valuenow": s.barre, "aria-label": `Santé de ${s.nom}` },
        h("span", { style: `width:${Math.round(s.barre * 100)}%` })),
      h("p", { class: "tres-petit discret" }, s.note + (s.suspendu ? " · SUSPENDU" : ""))))));
  ct.append(h("section", { class: "carte" }, h("h3", {}, "En clair"), h("p", {}, b.texte_bilan),
    h("button", { type: "button", class: "bouton contour", onclick: () => App.ouvrirAssistant({ question: "bilan" }) }, "Demander à l'IA")));
}

App.ecrans.history = {
  rendre(ct) {
    const vue = (id, lib) => h("button", { type: "button", class: "puce", "data-cle": "hv-" + id, "aria-pressed": String(ETAT.histVue === id),
      onclick: () => { ETAT.histVue = id; ETAT.detail = null; App.rendre(); } }, lib);
    ct.append(h("section", { class: "carte" }, h("h2", {}, "Historique"),
      h("div", { class: "puces", role: "group", "aria-label": "Vue" }, vue("liste", "Propositions"), vue("bilan", "Bilan")),
      h("div", { class: "puces", role: "group", "aria-label": "Période" }, PERIODES.map(([id, lib]) =>
        h("button", { type: "button", class: "puce", "data-cle": "hp-" + id, "aria-pressed": String(ETAT.histPeriode === id),
          onclick: () => { ETAT.histPeriode = id; ETAT.histPages = 1; App.rendre(); } }, lib)))));
    if (ETAT.histVue === "bilan") vueBilan(ct); else vueListe(ct);
    ct.append(ligneRegistre(), h("p", { class: "petit discret" }, App.D.meta.textes.journal + (estFictif() ? " Exemples fictifs : prix simulés." : "")));
  },
};
