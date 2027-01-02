"use strict";
/* Écran « Historique » : les propositions (jamais modifiées ni effacées), regroupées par mois, et le bilan, en R net de frais.
   Le taux de réussite s'affiche toujours avec sa marge, et « Trop peu de trades pour conclure » tant qu'il y en a moins de 100.
   Tant qu'aucune proposition n'a été faite, l'écran montre à la place les jours calculés, un par ligne. */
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

const MOIS_PARIS = new Intl.DateTimeFormat("fr-FR", { timeZone: "Europe/Paris", month: "long", year: "numeric" });
function moisDe(t) {
  const m = MOIS_PARIS.format(new Date(t.cree_le));
  return m.charAt(0).toUpperCase() + m.slice(1);
}

/* Les chiffres de la période choisie, en haut de la liste : de quoi savoir où l'on est avant de filtrer. */
function resumeHist(periode) {
  const n = (f) => periode.filter(f).length;
  return h("div", { class: "resume-hist", "data-cle": "resume-hist" },
    h("span", { class: "valeur" }, pluriel(periode.length, "proposition", "propositions")),
    h("span", { class: "petit discret" }, [pluriel(n((t) => t.statut === "termine"), "terminée", "terminées"),
      pluriel(n((t) => t.statut === "expiree"), "expirée", "expirées"), `${n((t) => t.statut === "proposee" || t.statut === "ouvert")} en cours`].join(" · ")));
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

/* Les propositions visibles, un groupe par mois (le titre donne le nombre de propositions du mois pour le filtre choisi). */
function listeParMois(tous, visibles) {
  const total = new Map();
  for (const t of tous) total.set(moisDe(t), (total.get(moisDe(t)) || 0) + 1);
  const racine = h("div", { class: "historique-mois" });
  let groupe = null, courant = null;
  for (const t of visibles) {
    const m = moisDe(t);
    if (m !== courant) {
      courant = m;
      racine.append(h("h3", { class: "mois" }, `${m} · ${pluriel(total.get(m), "proposition", "propositions")}`));
      groupe = h("div", { class: "liste-prop" });
      racine.append(groupe);
    }
    groupe.append(ligneProp(t));
  }
  return racine;
}

function vueListe(ct, periode) {
  const tous = periode.filter((t) => filtreHist(t, ETAT.histFiltre));
  const visibles = tous.slice(0, PAGE_HIST * ETAT.histPages);
  ct.append(h("div", { class: "puces", role: "group", "aria-label": "Filtre des propositions" }, FILTRES_HIST.map(([id, lib]) =>
    h("button", { type: "button", class: "puce", "data-cle": "fh-" + id, "aria-pressed": String(ETAT.histFiltre === id),
      onclick: () => { ETAT.histFiltre = id; ETAT.histPages = 1; App.rendre(); } }, lib))));
  if (ETAT.histFiltre !== "tous") ct.append(h("p", { class: "petit discret" }, `${pluriel(tous.length, "proposition affichée", "propositions affichées")} avec ce filtre.`));
  ct.append(tous.length ? listeParMois(tous, visibles) : h("section", { class: "carte" }, h("p", {}, "Aucune proposition ne correspond à ce filtre.")));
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

/* Une ligne par jour calculé : ce qui s'affiche tant que la tendance n'a rien déclenché. Un toucher ouvre ce jour dans l'Accueil. */
function ligneJour(j) {
  const n = j.propositions.length, bilan = n ? pluriel(n, "proposition", "propositions") : "Aucun trade";
  return h("button", { type: "button", class: "ligne-prop", "data-cle": "jour-" + j.jour, "aria-label": `${j.jour_txt}, ${j.bandeau.titre}, ${bilan.toLowerCase()}. Voir ce jour.`,
    onclick: () => { ETAT.jour = j.jour; App.aller("home"); } },
  h("span", { class: "principal" }, h("span", { class: "gras" }, j.jour_txt), h("span", { class: "petit discret" }, j.bandeau.titre)),
  h("span", { class: "res" }, bilan));
}

function vueJoursCalcules(ct) {
  const jours = App.D.jours, depuis = jours[0].jour_txt, jusqua = jours[jours.length - 1].jour_txt;
  ct.append(h("section", { class: "carte", "data-cle": "aucune-proposition" }, h("h2", {}, "Historique"),
    h("p", {}, `Aucune proposition pour l'instant. ${pluriel(jours.length, "jour calculé", "jours calculés")}${jours.length > 1 ? `, du ${depuis} au ${jusqua}` : `, le ${depuis}`}, sans aucun trade.`),
    h("p", { class: "petit discret" }, "C'est un résultat normal : une proposition n'apparaît que quand la tendance se déclenche. Elle viendra s'inscrire ici, mois par mois.")));
  ct.append(h("h3", { class: "mois" }, "Jours calculés"), h("div", { class: "liste-prop" }, jours.slice().reverse().map(ligneJour)));
}

App.ecrans.history = {
  rendre(ct) {
    const pied = () => ct.append(ligneRegistre(), h("p", { class: "petit discret" }, App.D.meta.textes.journal + (estFictif() ? " Exemples fictifs : prix simulés." : "")));
    if (!App.listeTrades.length) { vueJoursCalcules(ct); pied(); return; } // rien à filtrer ni à comparer : les jours calculés tiennent lieu d'historique
    const debut = debutPeriode(ETAT.histPeriode), periode = App.listeTrades.filter((t) => !debut || t.cree_le >= debut);
    const vue = (id, lib) => h("button", { type: "button", class: "puce", "data-cle": "hv-" + id, "aria-pressed": String(ETAT.histVue === id),
      onclick: () => { ETAT.histVue = id; ETAT.detail = null; App.rendre(); } }, lib);
    ct.append(h("section", { class: "carte" }, h("h2", {}, "Historique"),
      h("div", { class: "puces", role: "group", "aria-label": "Vue" }, vue("liste", "Propositions"), vue("bilan", "Bilan")),
      h("div", { class: "puces", role: "group", "aria-label": "Période" }, PERIODES.map(([id, lib]) =>
        h("button", { type: "button", class: "puce", "data-cle": "hp-" + id, "aria-pressed": String(ETAT.histPeriode === id),
          onclick: () => { ETAT.histPeriode = id; ETAT.histPages = 1; App.rendre(); } }, lib))),
      ETAT.histVue === "bilan" ? null : resumeHist(periode)));
    if (ETAT.histVue === "bilan") vueBilan(ct); else vueListe(ct, periode);
    pied();
  },
};
