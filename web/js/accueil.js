"use strict";
/* Écran « Accueil » : c'est l'écran du jour. Bienvenue et résultat du calcul, régime du marché, propositions (ou raisons du « Aucun trade »),
   aperçu des marchés, alertes et assistant, mode d'emploi en trois étapes et ce que l'application ne fait pas.
   Il ne calcule rien : tout vient de l'instantané déjà chargé. Les blocs du jour sont dans js/aujourdhui.js, l'aperçu des marchés dans js/marches.js. */

/* Typographie française : espace insécable avant « : ; ! ? » et dans les guillemets, pour qu'un signe ne reste jamais seul en début de ligne.
   Réservé aux textes écrits ici ; ceux de l'instantané arrivent déjà composés. */
function typo(texte) {
  return texte.replace(/ ([:;!?»])/g, NB + "$1").replace(/« /g, "«" + NB);
}

/* Change d'écran depuis un bouton de la page : le bouton disparaît au rendu, le focus passe donc au contenu (lecteurs d'écran, clavier). */
function allerDepuisAccueil(onglet) {
  App.aller(onglet);
  const principal = document.getElementById("principal");
  if (principal) principal.focus({ preventScroll: true });
}

/* Bloc bleu : le message de bienvenue et, en grand, ce que dit le calcul affiché. Rien n'y est présenté comme étant du jour si les données sont en retard
   ou si l'on regarde un autre jour. */
function blocBienvenue(jour, retard) {
  const n = jour.propositions.length, courant = jour.jour === App.D.meta.jour_courant;
  const quand = !courant ? "ce jour-là" : retard ? "au dernier calcul" : "aujourd'hui";
  const titre = n ? `${pluriel(n, "proposition", "propositions")} ${quand}` : `Aucun trade ${quand}`;
  const texte = !courant || retard ? null : typo(n
    ? "Chaque proposition vient avec son entrée, son stop de sécurité et ses raisons. Aucune n'est une promesse de gain."
    : "La tendance, qui déclenche les propositions, ne donne rien. Un jour sans trade est un résultat normal.");
  return h("section", { class: "hero", "aria-labelledby": "hero-titre" },
    h("p", { class: "hero-intro" }, courant ? "Bienvenue sur Wikitrade" : "Un calcul passé"),
    h("h2", { id: "hero-titre" }, titre),
    texte ? h("p", { class: "hero-texte" }, texte) : null,
    h("p", { class: "hero-meta" }, jour.calcule_txt));
}

function ligneMenu(nomIcone, titre, sous, action, cle) {
  return h("button", { type: "button", class: "ligne-menu", "data-cle": cle, onclick: action },
    h("span", { class: "icone-menu", "aria-hidden": "true" }, icone(nomIcone, 22)),
    h("span", { class: "textes" }, h("span", { class: "nom" }, titre), h("span", { class: "sous-texte" }, sous)),
    h("span", { class: "suite", "aria-hidden": "true" }, icone("suite", 20)));
}

/* Les deux outils qui n'ont pas d'onglet : les alertes et l'assistant. Les autres écrans sont dans la barre du bas. */
function blocOutils() {
  return h("section", { class: "carte", "aria-labelledby": "titre-outils" },
    h("h2", { id: "titre-outils" }, "Outils"),
    h("div", { class: "menu" },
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
    const D = App.D, T = D.meta.textes;
    const jour = App.jourParDate[ETAT.jour] || D.jours[D.jours.length - 1], retard = enRetard();
    const avis = blocRetard();
    if (avis) ct.append(avis);
    ct.append(blocBienvenue(jour, retard), blocRegime(jour));
    const demo = blocDemo();
    if (demo) ct.append(demo);
    blocsDuJour(ct, jour);
    if (!jour.aucun_trade) { const invitation = blocInvitationAlertes(); if (invitation) ct.append(invitation); }
    if (jour.jour === D.meta.jour_courant) { const apercu = blocApercuMarches(); if (apercu) ct.append(apercu); } // les prix n'existent que pour le dernier calcul
    ct.append(blocOutils(), blocEtapes(), blocLimites());
    ct.append(h("p", { class: "petit discret" }, (T.donnees_note || T.donnees_fictives) + " " + T.journal));
  },
};
