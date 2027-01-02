"use strict";
/* Feuilles (assistant IA, notifications) et colonne de l'assistant sur grand écran.
   L'assistant n'appelle aucun réseau : il répond avec les textes de l'instantané. Il explique les calculs, il ne conseille pas. */
let feuilleOuverte = null;
let colonneAssistant = null;

function ouvrirFeuille(titre, construire) {
  if (feuilleOuverte) feuilleOuverte.fermer();
  const declencheur = document.activeElement;
  const app = document.getElementById("app");
  const idTitre = nouvelId("ft");
  const corps = h("div", { class: "feuille-corps" });
  const fond = h("div", { class: "fond-feuille" });
  const surTouche = (e) => { if (e.key === "Escape") { e.stopPropagation(); fermer(); } };
  function fermer() {
    document.removeEventListener("keydown", surTouche, true);
    fond.remove();
    app.removeAttribute("inert");
    feuilleOuverte = null;
    App.majCloche();
    if (declencheur && declencheur.isConnected) declencheur.focus({ preventScroll: true });
  }
  const bouton = h("button", { type: "button", class: "icone-bouton", "aria-label": "Fermer", onclick: fermer }, icone("fermer", 20));
  fond.append(h("div", { class: "feuille", role: "dialog", "aria-modal": "true", "aria-labelledby": idTitre },
    h("div", { class: "feuille-entete" }, h("h2", { id: idTitre }, titre), bouton), corps));
  fond.addEventListener("mousedown", (e) => { if (e.target === fond) fermer(); });
  document.body.append(fond);
  app.setAttribute("inert", "");
  document.addEventListener("keydown", surTouche, true);
  construire(corps, fermer);
  (corps.querySelector("[data-focus]") || bouton).focus({ preventScroll: true });
  feuilleOuverte = { fermer };
  return feuilleOuverte;
}

/* ---------- assistant ---------- */
let motifsCompiles = null;
function classerQuestion(texte) {
  if (!motifsCompiles) {
    motifsCompiles = App.D.assistant.motifs.map(([id, p]) => { try { return [id, new RegExp(p)]; } catch (e) { return null; } }).filter(Boolean);
  }
  const t = normaliser(texte);
  for (const [id, re] of motifsCompiles) if (re.test(t)) return id;
  return null;
}
function reponseAssistant(ctx, motif) {
  const R = App.D.assistant.reponses;
  let r = null;
  if (ctx.type === "proposal") r = (R.trade[ctx.id] || {})[motif];
  else if (ctx.type === "today") r = (R.jour[ctx.jour] || {})[motif];
  else if (ctx.type === "history") r = (R.bilan[ctx.periode] || {})[motif];
  return r || (R.bilan.all || {})[motif] || null;
}
function cleContexte(ctx) { return ctx.type + ":" + (ctx.id || ctx.jour || ctx.periode || ""); }
function titreContexte(ctx) {
  if (ctx.type === "proposal") {
    const t = App.trade(ctx.id);
    return t ? `Sur : ${t.actif} · ${libSens(t)}, ${t.cree_txt.split(" à ")[0]}` : "Sur : cette proposition";
  }
  if (ctx.type === "history") return "Sur : le bilan (" + ((App.D.bilans[ctx.periode] || {}).libelle || "") + ")";
  const j = App.jourParDate[ctx.jour];
  return "Sur : le calcul du " + (j ? j.jour_txt : "jour");
}
function bulle(m) {
  return m.role === "moi" ? h("div", { class: "bulle bulle-moi" }, m.texte) : h("div", { class: "bulle bulle-ia" }, h("span", { class: "qui" }, "IA"), m.texte);
}

function composantAssistant() {
  const A = App.D.assistant;
  const contexte = h("p", { class: "petit gras" });
  const questions = h("div", { class: "questions-pretes", role: "group", "aria-label": "Questions prêtes" });
  const journal = h("div", { class: "conversation", role: "log", "aria-live": "polite", "aria-label": "Conversation avec l'IA" });
  const champ = h("input", { type: "text", class: "champ", maxlength: 300, autocomplete: "off", "aria-label": "Votre question", placeholder: "Posez une question sur les calculs…", "data-focus": "oui" });
  const conv = () => { const k = cleContexte(contexteAssistant()); return (ETAT.conversations[k] = ETAT.conversations[k] || []); };
  function ajouter(role, texte) {
    conv().push({ role, texte });
    journal.append(bulle({ role, texte }));
    journal.scrollTop = journal.scrollHeight;
  }
  function poserQuestion(motif, libelle) {
    ajouter("moi", libelle);
    ajouter("ia", reponseAssistant(contexteAssistant(), motif) || A.inconnue);
  }
  function poserLibre(texte) {
    ajouter("moi", texte);
    const motif = classerQuestion(texte);
    ajouter("ia", (motif && reponseAssistant(contexteAssistant(), motif)) || A.inconnue);
  }
  const form = h("form", { class: "saisie", onsubmit: (e) => { e.preventDefault(); const v = champ.value.trim(); if (v) { champ.value = ""; poserLibre(v); } } },
    champ, h("button", { type: "submit", class: "bouton bleu" }, "Envoyer"));
  const racine = h("div", { class: "assistant" }, h("p", { class: "bandeau-ia" }, A.avertissement), contexte, questions, journal, form, h("p", { class: "tres-petit discret" }, A.note));
  racine.dessiner = function () {
    const ctx = contexteAssistant();
    contexte.textContent = titreContexte(ctx);
    vider(questions);
    for (const id of A.contextes[ctx.type === "proposal" ? "proposal" : ctx.type === "history" ? "history" : "today"]) {
      if (!reponseAssistant(ctx, id)) continue;
      questions.append(h("button", { type: "button", class: "question-prete", onclick: () => poserQuestion(id, A.questions[id]) }, A.questions[id]));
    }
    vider(journal);
    for (const m of conv()) journal.append(bulle(m));
  };
  racine.poserQuestion = poserQuestion;
  racine.dessiner();
  return racine;
}

App.ouvrirAssistant = function (opts = {}) {
  const A = App.D.assistant;
  const colonne = document.getElementById("assistant-colonne");
  if (colonneAssistant && window.getComputedStyle(colonne).display !== "none") {
    colonneAssistant.dessiner();
    if (opts.question) colonneAssistant.poserQuestion(opts.question, A.questions[opts.question]);
    const champ = colonne.querySelector("input");
    if (champ) champ.focus();
    return;
  }
  ouvrirFeuille("Assistant IA", (corps) => {
    const c = composantAssistant();
    corps.append(c);
    if (opts.question) c.poserQuestion(opts.question, A.questions[opts.question]);
  });
};

App.rendreAssistantColonne = function () {
  const colonne = document.getElementById("assistant-colonne");
  if (document.getElementById("corps").dataset.assistant !== "oui") return;
  if (!colonneAssistant) {
    colonneAssistant = composantAssistant();
    colonne.append(h("h2", { class: "etiquette" }, "Assistant IA"), colonneAssistant);
  } else {
    colonneAssistant.dessiner();
  }
};

/* ---------- notifications ---------- */
const FMT_PARIS = new Intl.DateTimeFormat("fr-FR", { timeZone: "Europe/Paris", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
function quandTxt(iso) {
  const p = Object.fromEntries(FMT_PARIS.formatToParts(new Date(iso)).map((x) => [x.type, x.value]));
  return `${p.day === "1" ? "1er" : p.day} ${p.month} à ${p.hour}:${p.minute}`;
}

function allerVers(m) {
  const v = m.vers || {};
  if (v.onglet === "today" || v.onglet === "home") { // « today » : nom gardé dans les messages déjà enregistrés ; le jour s'affiche dans l'Accueil
    if (v.jour && App.jourParDate[v.jour]) ETAT.jour = v.jour;
    App.aller("home");
    if (v.trade && App.trade(v.trade)) App.ouvrirDetail(v.trade, "home");
  } else if (v.onglet === "history") {
    ETAT.histVue = v.vue === "bilan" ? "bilan" : "liste";
    if (v.periode) ETAT.histPeriode = v.periode;
    ETAT.histFiltre = "tous"; ETAT.histPages = 1;
    App.aller("history");
    if (v.trade && App.trade(v.trade)) App.ouvrirDetail(v.trade, "history");
  }
}

App.ouvrirNotifications = function (vue = "recues") {
  ouvrirFeuille("Notifications", (corps, fermer) => {
    let onglet = vue;
    const barre = h("div", { class: "onglets-feuille", role: "tablist", "aria-label": "Notifications" });
    const zone = h("div", { class: "pile" });
    function dessinerRecues() {
      const msgs = boite();
      const n = nonLus();
      zone.append(h("div", { class: "rangee espace" }, h("p", { class: "petit" }, "Les messages restent ici même si les alertes du téléphone sont coupées."),
        n ? h("button", { type: "button", class: "bouton-mini", "data-focus": "oui", onclick: () => { marquerLu(msgs.map((m) => m.id)); App.majCloche(); dessiner(); } }, "Tout marquer comme lu") : null));
      if (!msgs.length) zone.append(h("p", { class: "discret" }, "Aucun message pour l'instant."));
      for (const m of msgs) {
        const nouveau = !App.lus.has(m.id);
        zone.append(h("button", { type: "button", class: "message" + (nouveau ? " nouveau" : ""), onclick: () => { marquerLu([m.id]); fermer(); allerVers(m); } },
          h("span", { class: "corps-msg" }, h("span", { class: "titre-msg" }, m.titre), h("span", { class: "texte-msg" }, m.corps),
            h("span", { class: "quand" }, quandTxt(m.cree_le) + (nouveau ? " · non lu" : "")))));
      }
    }
    function dessinerReglages() {
      const perm = etatPermission();
      const textePerm = { default: "Autorisation du navigateur : pas encore demandée. Elle ne le sera qu'à la première alerte que vous activez.",
        granted: "Autorisation du navigateur : accordée.",
        denied: "Autorisation du navigateur : refusée. Les messages restent dans « Reçues ».",
        indisponible: "Les alertes du téléphone ne sont pas disponibles ici : les messages restent dans « Reçues »." }[perm] || "";
      zone.append(h("p", {}, "Sur le téléphone, tout est coupé au départ. Vous choisissez."));
      const interrupteur = (cle, nom, note, actif, action) => {
        const b = h("button", { type: "button", role: "switch", class: "interrupteur", "data-cle": cle, "aria-checked": String(actif) },
          h("span", { class: "textes" }, h("span", { class: "nom" }, nom), h("span", { class: "tres-petit discret" }, note)),
          h("span", { class: "piste", "aria-hidden": "true" }), h("span", { class: "etat-texte" }, actif ? "Activé" : "Désactivé"));
        const redessiner = () => {
          dessiner();
          const r = corps.querySelector(`[data-cle="${cle}"]`);
          if (r && corps.contains(document.activeElement) === false) r.focus({ preventScroll: true });
        };
        b.addEventListener("click", async () => {
          const suite = action(!actif);
          redessiner();
          await suite;
          redessiner();
        });
        return b;
      };
      for (const t of App.D.alertes.types) {
        zone.append(interrupteur("al-" + t.id, t.label, t.note + (t.portee === "suivis" ? " · seulement les trades que vous suivez" : ""),
          App.prefs.alertes[t.id], (oui) => reglerAlerte(t.id, oui)));
      }
      zone.append(interrupteur("al-calme", "Heures calmes", "De 22:00 à 08:00, une alerte attend 08:00", App.prefs.calme, async (oui) => reglerCalme(oui)));
      zone.append(h("p", { class: "petit" }, textePerm), noteServeurPush() ? h("p", { class: "petit" }, noteServeurPush()) : null,
        h("p", { class: "petit discret" }, "Aucune alerte « le prix bouge » : dans une expérience de la FCA, de tels messages, envoyés toutes les 15 secondes, ont augmenté le nombre de trades de 11 %."),
        h("p", { class: "petit discret" }, "Sur iPhone, ajoutez d'abord l'application à l'écran d'accueil."),
        App.mode !== "serveur" ? h("p", { class: "petit discret" }, (estFictif() ? "Démonstration sans serveur" : "Sans serveur") + " : aucune alerte n'est envoyée au téléphone. « Reçues » montre ce que vous recevriez.") : null,
        h("p", { class: "petit discret" }, App.D.meta.textes.retard));
    }
    function dessiner() {
      vider(barre); vider(zone);
      for (const [id, lib] of [["recues", "Reçues"], ["reglages", "Réglages"]]) {
        barre.append(h("button", { type: "button", role: "tab", class: "onglet-feuille", "aria-selected": String(onglet === id),
          onclick: () => { onglet = id; dessiner(); } }, lib + (id === "recues" && nonLus() ? ` (${nonLus()})` : "")));
      }
      if (onglet === "recues") dessinerRecues(); else dessinerReglages();
    }
    corps.append(barre, zone);
    dessiner();
  });
};

App.majCloche = function () {
  const b = document.getElementById("cloche");
  const n = nonLus();
  vider(b);
  b.append(icone("cloche", 24));
  if (n) b.append(h("span", { class: "badge", "aria-hidden": "true" }, String(n)));
  b.setAttribute("aria-label", n ? `Notifications, ${n} non lues` : "Notifications");
};
