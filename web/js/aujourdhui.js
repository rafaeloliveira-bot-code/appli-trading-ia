"use strict";
/* Blocs du jour : régime du marché, démonstration (choix du jour), propositions ou « Pourquoi pas de trade ? », invitation aux alertes.
   L'ancien écran « Aujourd'hui » a été fusionné dans l'Accueil (js/accueil.js), qui assemble ces blocs. */

function choisirJour(date) {
  ETAT.jour = date;
  ETAT.detail = null;
  App.rendre();
}

function blocRegime(jour) {
  const b = jour.bandeau;
  const corps = h("span", { class: "petit", hidden: true }, b.detail);
  const bouton = h("button", { type: "button", class: "regime " + (b.regime === "baissier" || b.regime === "haussier" ? b.regime : ""), "aria-expanded": "false", "data-cle": "regime" },
    h("span", { class: "titre-regime" }, h("span", {}, b.titre), h("span", { class: "chevron" }, icone("bas", 18))),
    h("span", { class: "petit" }, b.ligne), corps, h("span", { class: "souligne" }, "Qu'est-ce que ça change ?"));
  bouton.addEventListener("click", () => {
    const ouvert = bouton.getAttribute("aria-expanded") === "true";
    bouton.setAttribute("aria-expanded", String(!ouvert));
    corps.hidden = ouvert;
  });
  return bouton;
}

function blocDemo() {
  const D = App.D, courant = D.meta.jour_courant, avecTrade = jourAvecTrade(), retard = enRetard(); // en retard, le dernier calcul n'est plus « aujourd'hui »
  const choix = h("select", { class: "champ", id: "choix-jour", "data-cle": "choix-jour", "aria-label": "Jour affiché", onchange: (e) => choisirJour(e.target.value) },
    D.jours.slice().reverse().map((j) => h("option", { value: j.jour, selected: j.jour === ETAT.jour },
      `${j.jour_txt}${j.jour === courant ? (retard ? " (dernier calcul)" : " (aujourd'hui)") : ""} · ${j.propositions.length ? pluriel(j.propositions.length, "proposition", "propositions") : "aucun trade"}`)));
  if (!estFictif()) return D.jours.length > 1 ? h("section", { class: "carte" }, h("label", { class: "etiquette", for: "choix-jour" }, "Jour affiché"), choix) : null;
  return h("section", { class: "carte demo" },
    h("h2", {}, "Démonstration"),
    h("p", { class: "petit" }, "Les prix sont fictifs. Parcourez les calculs de la simulation : un jour sans trade, ou un jour où une proposition a été faite."),
    h("div", { class: "puces", role: "group", "aria-label": "Scénario" },
      h("button", { type: "button", class: "puce", "data-cle": "sc-auj", "aria-pressed": String(ETAT.jour === courant), onclick: () => choisirJour(courant) },
        `${retard ? "Dernier calcul" : "Aujourd'hui"} (${App.jourParDate[courant].jour_txt})`),
      avecTrade ? h("button", { type: "button", class: "puce", "data-cle": "sc-trade", "aria-pressed": String(ETAT.jour === avecTrade.jour), onclick: () => choisirJour(avecTrade.jour) },
        `Jour avec trade (${avecTrade.jour_txt})`) : null),
    h("label", { class: "etiquette", for: "choix-jour" }, "Ou choisissez un jour"), choix);
}

/* Avis en tête de l'écran quand la date réelle a dépassé le dernier calcul : rien n'est présenté comme étant du jour. */
function blocRetard() {
  if (!enRetard()) return null;
  const dernier = App.jourParDate[App.D.meta.jour_courant].jour_txt;
  const maintenant = JOUR_LONG_PARIS.format(new Date());
  const [a, m, j] = App.D.meta.jour_courant.split("-");
  const dernierLong = JOUR_LONG_PARIS.format(new Date(Date.UTC(+a, +m - 1, +j, 12))); // « 30 juillet » : sans point d'abréviation avant celui de la phrase
  const texte = App.D.meta.mode === "simulation"
    ? `Nous sommes le ${maintenant}. La simulation s'est arrêtée au ${dernier} et ne se met pas à jour toute seule : il n'y a ni nouveau jour ni nouveau trade ici.`
    : `Nous sommes le ${maintenant}. Les données n'ont pas été mises à jour depuis le ${dernierLong}. Ne vous fiez pas à ce calcul.`;
  return h("section", { class: "carte attention", role: "status", "data-cle": "retard" }, h("h2", {}, `Dernier calcul : ${dernier}`), h("p", {}, texte));
}

function carteTrade(t, jour) {
  const d = directDe(t);
  const svg = graphiqueTrade(t, { mode: "avant", compact: true, direct: d.p });
  d.abonner(svg, (p) => svg.majDirect(p));
  const dist = (t.entree - t.stop_initial) / t.entree;
  const suite = t.statut === "termine" ? `${suiteDe()} : terminé, ${fmtR(t.r_net)}.` : t.statut === "expiree" ? suiteDe() + " : proposition expirée, sans entrée." : null;
  return h("article", { class: "carte trade", "aria-label": `${t.actif}, ${libSens(t)}` },
    h("div", { class: "rangee espace entete-carte" }, h("div", { class: "titre-actif" }, avatarActif(t.actif), h("h2", {}, `${t.actif} · ${libSens(t)}`)), pastilleNiveau(t.niveau)),
    h("div", { class: "grille2" },
      h("div", { class: "bloc" }, h("span", { class: "etiquette" }, t.entree_immediate ? "Entrée" : "Entrée à partir de"), h("span", { class: "valeur" }, fmtPrix(t.entree))),
      h("div", { class: "bloc" }, h("span", { class: "etiquette" }, "Stop de sécurité"), h("span", { class: "valeur" }, fmtPrix(t.stop_initial)),
        h("span", { class: "tres-petit discret" }, MOINS + fmtPct(dist, 0)))),
    ligneDirect(t), svg, barreCompte(t.compte),
    h("p", { class: "petit discret" }, jour.calcule_txt),
    suite ? h("p", { class: "petit" }, suite) : null,
    h("div", { class: "rangee" },
      h("button", { type: "button", class: "bouton", "data-id": t.id, "data-cle": "voir-" + t.id, "aria-label": `Voir pourquoi · ${t.actif}, ${libSens(t)}`,
        onclick: () => App.ouvrirDetail(t.id, "home") }, "Voir pourquoi"),
      h("button", { type: "button", class: "bouton contour", onclick: () => App.ouvrirAssistant() }, "Demander à l'IA")));
}

/* Un jour sans trade : les raisons, une seule invitation aux alertes (le bloc bleu au-dessus dit déjà « Aucun trade » et la date du calcul). */
function carteAucunTrade(jour) {
  const actif = App.prefs.alertes.new;
  const veille = h("button", { type: "button", class: "bouton bleu bascule", "aria-pressed": String(actif), "data-cle": "veille",
    onclick: async () => { await reglerAlerte("new", !App.prefs.alertes.new); App.rendre(); } },
  actif ? "Alerte activée · toucher pour couper" : "Me prévenir à la prochaine proposition");
  const noteVeille = actif ? noteServeurPush() : (noteAlertes() || noteServeurPush());
  return h("section", { class: "carte", "aria-labelledby": "titre-pourquoi" },
    h("h2", { id: "titre-pourquoi" }, "Pourquoi pas de trade ?"),
    h("div", { class: "raisons" }, jour.raisons.map((r) => h("div", { class: "raison" }, pastilleEtat(r.etat), h("span", {}, r.label)))),
    veille,
    noteVeille ? h("p", { class: "petit discret" }, noteVeille) : null,
    h("button", { type: "button", class: "bouton contour", onclick: () => App.ouvrirAssistant({ question: "none" }) }, "Demander à l'IA pourquoi"));
}

/* Invitation aux alertes les jours où une proposition est affichée (un jour sans trade a déjà son bouton dans « Pourquoi pas de trade ? »). */
function blocInvitationAlertes() {
  if (alerteActive()) return null;
  return h("section", { class: "carte info" },
    h("p", {}, h("strong", {}, "Soyez prévenu du prochain trade."), " Votre téléphone vous demandera l'autorisation."),
    h("button", { type: "button", class: "bouton bleu", "data-cle": "invitation-alertes", onclick: () => App.ouvrirNotifications("reglages") }, "Activer les notifications"));
}

/* Ce que dit un jour de calcul : propositions ou raisons du « Aucun trade », puis la proposition écartée s'il y en a une (elle éclaire ce qui précède : elle passe
   après, pour que l'écran s'ouvre sur l'essentiel), puis les propositions expirées. */
function blocsDuJour(ct, jour) {
  if (jour.aucun_trade) ct.append(carteAucunTrade(jour));
  else for (const id of jour.propositions) { const t = App.trade(id); if (t) ct.append(carteTrade(t, jour)); }
  if (jour.blocages.length) {
    ct.append(h("section", { class: "carte", "data-cle": "ecartee" }, h("h3", {}, "Proposition écartée"), jour.blocages.map((b) => h("p", { class: "petit" }, b))));
  }
  for (const id of jour.expirees) {
    const t = App.trade(id);
    if (t) ct.append(h("div", { class: "expiree" }, h("span", { class: "gras" }, `${t.actif} · ${libSens(t)}`), h("span", {}, `Expirée le ${t.expiree_txt}`),
      h("span", { class: "petit" }, "Prix d'entrée non atteint. Aucun trade.")));
  }
}
