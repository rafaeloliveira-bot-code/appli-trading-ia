"use strict";
/* Écran « Accueil » : bienvenue, état du dernier calcul, raccourcis vers les autres écrans, mode d'emploi en trois étapes et ce que
   l'application ne fait pas. Il ne calcule rien : tout vient de l'instantané déjà chargé, avec les mêmes textes que l'écran « Aujourd'hui ». */

/* Typographie française : espace insécable avant « : ; ! ? » et dans les guillemets, pour qu'un signe ne reste jamais seul en début de ligne.
   Réservé aux textes écrits ici ; ceux de l'instantané arrivent déjà composés. */
function typo(texte) {
  return texte.replace(/ ([:;!?»])/g, NB + "$1").replace(/« /g, "«" + NB);
}

/* Toujours le dernier calcul, quel que soit le jour choisi dans la démonstration de l'écran « Aujourd'hui ». */
function jourDeLAccueil() {
  return App.jourParDate[App.D.meta.jour_courant] || App.D.jours[App.D.jours.length - 1];
}

/* Change d'écran depuis un bouton de la page : le bouton disparaît au rendu, le focus passe donc au contenu (lecteurs d'écran, clavier). */
function allerDepuisAccueil(onglet) {
  App.aller(onglet);
  const principal = document.getElementById("principal");
  if (principal) principal.focus({ preventScroll: true });
}

/* Ouvre l'écran « Aujourd'hui » sur le dernier calcul, puis le détail d'une proposition si on en donne une. */
function allerAuDernierCalcul(idProposition) {
  ETAT.jour = App.D.meta.jour_courant;
  allerDepuisAccueil("today");
  if (idProposition && App.trade(idProposition)) App.ouvrirDetail(idProposition, "today");
}

/* Bloc bleu : le message de bienvenue et, en grand, ce que dit le dernier calcul. Rien n'y est présenté comme étant du jour si les données sont en retard. */
function blocBienvenue(jour, retard) {
  const n = jour.propositions.length;
  const quand = retard ? "au dernier calcul" : "aujourd'hui";
  const titre = n ? `${pluriel(n, "proposition", "propositions")} ${quand}` : `Aucun trade ${quand}`;
  const texte = retard ? null : typo(n
    ? "Chaque proposition vient avec son entrée, son stop de sécurité et ses raisons. Aucune n'est une promesse de gain."
    : "La tendance, qui déclenche les propositions, ne donne rien. Un jour sans trade est un résultat normal.");
  const bouton = retard ? "Voir le dernier calcul" : n ? "Voir le détail du jour" : "Voir pourquoi";
  return h("section", { class: "hero", "aria-labelledby": "hero-titre" },
    h("p", { class: "hero-intro" }, "Bienvenue sur Wikitrade"),
    h("h2", { id: "hero-titre" }, titre),
    texte ? h("p", { class: "hero-texte" }, texte) : null,
    h("p", { class: "hero-meta" }, jour.calcule_txt),
    h("button", { type: "button", class: "bouton", "data-cle": "accueil-jour", onclick: () => allerAuDernierCalcul(null) }, bouton));
}

/* Résumé d'une proposition du jour : l'essentiel, puis « Voir pourquoi » ouvre le détail complet. */
function resumeProposition(t) {
  const dist = (t.entree - t.stop_initial) / t.entree;
  const res = resultatTrade(t);
  return h("article", { class: "carte", "aria-label": `${t.actif}, ${libSens(t)}` },
    h("div", { class: "rangee espace entete-carte" },
      h("div", { class: "titre-actif" }, avatarActif(t.actif), h("h2", {}, `${t.actif} · ${libSens(t)}`)), pastilleNiveau(t.niveau)),
    h("div", { class: "grille2" },
      h("div", { class: "bloc" }, h("span", { class: "etiquette" }, t.entree_immediate ? "Entrée" : "Entrée à partir de"), h("span", { class: "valeur" }, fmtPrix(t.entree))),
      h("div", { class: "bloc" }, h("span", { class: "etiquette" }, "Stop de sécurité"), h("span", { class: "valeur" }, fmtPrix(t.stop_initial)),
        h("span", { class: "tres-petit discret" }, MOINS + fmtPct(dist, 0)))),
    h("div", { class: "rangee espace" },
      h("span", { class: "res " + res.classe }, res.texte),
      h("button", { type: "button", class: "bouton", "data-cle": "accueil-voir-" + t.id, onclick: () => allerAuDernierCalcul(t.id) }, "Voir pourquoi")));
}

function ligneMenu(nomIcone, titre, sous, action, cle) {
  return h("button", { type: "button", class: "ligne-menu", "data-cle": cle, onclick: action },
    h("span", { class: "icone-menu", "aria-hidden": "true" }, icone(nomIcone, 22)),
    h("span", { class: "textes" }, h("span", { class: "nom" }, titre), h("span", { class: "sous-texte" }, sous)),
    h("span", { class: "suite", "aria-hidden": "true" }, icone("suite", 20)));
}

/* Un raccourci par écran, plus les deux outils qui n'ont pas d'onglet : les alertes et l'assistant. */
function blocRaccourcis() {
  const nbSignaux = App.D.catalogue.length, nbPropositions = App.listeTrades.length;
  return h("section", { class: "carte", "aria-labelledby": "titre-explorer" },
    h("h2", { id: "titre-explorer" }, "Explorer"),
    h("div", { class: "menu" },
      ligneMenu("signals", "Signaux", `${pluriel(nbSignaux, "signal", "signaux")}, crypto par crypto`, () => allerDepuisAccueil("signals"), "menu-signaux"),
      ligneMenu("history", "Historique", nbPropositions ? `${pluriel(nbPropositions, "proposition", "propositions")} et ${nbPropositions > 1 ? "leur" : "son"} bilan` : "Aucune proposition pour l'instant",
        () => allerDepuisAccueil("history"), "menu-historique"),
      ligneMenu("learn", "Apprendre", "Deux petits outils pour comprendre le risque", () => allerDepuisAccueil("learn"), "menu-apprendre"),
      ligneMenu("cloche", "Alertes", alerteActive() ? "Activées · toucher pour régler" : "Être prévenu d'une proposition", () => App.ouvrirNotifications("reglages"), "menu-alertes"),
      ligneMenu("chat", "Demander à l'IA", "Elle explique les calculs, sans conseil personnel", () => App.ouvrirAssistant(), "menu-ia")));
}

/* Les trois temps de la journée, dans l'ordre : c'est une vraie suite, d'où la numérotation. */
function blocEtapes() {
  const D = App.D, nbSignaux = D.catalogue.length;
  const etapes = [
    [`Chaque matin, ${pluriel(nbSignaux, "signal est lu", "signaux sont lus")}`,
      typo(`À ${D.meta.heures.calcul} (heure de Paris), Wikitrade lit ces signaux pour chacune des ${D.actifs.length} cryptos suivies. Leur preuve est partielle (niveau B) : aucun ne donne de certitude.`)],
    [typo("Une proposition, ou « Aucun trade »"),
      typo("Quand la tendance se déclenche, Wikitrade propose une entrée, un stop de sécurité qui ne descend jamais et les raisons du choix. Sinon, c'est « Aucun trade » : un résultat normal.")],
    ["Vous décidez, le journal garde la trace",
      typo("Wikitrade ne passe aucun ordre : la décision vous revient. Chaque proposition est enregistrée à sa création, puis ni modifiée ni effacée.")],
  ];
  return h("section", { class: "carte", "aria-labelledby": "titre-etapes" },
    h("h2", { id: "titre-etapes" }, "Comment ça marche"),
    h("ol", { class: "pas", role: "list" }, etapes.map(([titre, texte], i) =>
      h("li", {}, h("span", { class: "num", "aria-hidden": "true" }, String(i + 1)), h("div", {}, h("h3", {}, titre), h("p", {}, texte))))));
}

function blocLimites() {
  return h("section", { class: "carte", "aria-labelledby": "titre-limites" },
    h("h2", { id: "titre-limites" }, "Ce que l'application ne fait pas"),
    h("ul", { class: "liste-points", role: "list" },
      h("li", {}, App.D.meta.textes.aucun_ordre),
      h("li", {}, typo("Elle ne donne pas de conseil personnel : elle ne connaît ni votre situation ni votre capital.")),
      h("li", {}, typo("Une proposition n'est pas une promesse : une perte est toujours possible."))));
}

App.ecrans.home = {
  rendre(ct) {
    const jour = jourDeLAccueil(), retard = enRetard(), T = App.D.meta.textes;
    const avis = blocRetard();
    if (avis) ct.append(avis);
    ct.append(blocBienvenue(jour, retard));
    if (!retard) {
      ct.append(blocRegime(jour));
      for (const id of jour.propositions) { const t = App.trade(id); if (t) ct.append(resumeProposition(t)); }
    }
    ct.append(blocRaccourcis(), blocEtapes(), blocLimites());
    ct.append(h("p", { class: "petit discret" }, (T.donnees_note || T.donnees_fictives) + " " + T.journal));
  },
};
