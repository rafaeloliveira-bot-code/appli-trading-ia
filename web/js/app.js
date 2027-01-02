"use strict";
/* Démarrage : charge l'instantané, construit la navigation et gère les trois mises en page
   (< 600 px : cinq onglets en bas ; 600–1 024 px : liste + détail ; > 1 024 px : liste + détail + assistant). */
const ONGLETS = [["home", "Accueil"], ["markets", "Marchés"], ["signals", "Signaux"], ["history", "Historique"], ["learn", "Apprendre"]];

App.aller = function (onglet) {
  if (onglet === "today") onglet = "home"; // l'ancien écran « Aujourd'hui » vit dans l'Accueil
  ETAT.onglet = onglet;
  ETAT.detail = null;
  App.rendre();
  window.scrollTo(0, 0);
};

App.majOnglets = function () {
  document.querySelectorAll("#onglets [data-onglet]").forEach((b) => b.setAttribute("aria-current", b.dataset.onglet === ETAT.onglet ? "page" : "false"));
};

App.majMiseEnPage = function () {
  const corps = document.getElementById("corps");
  const large = window.matchMedia("(min-width: 600px)").matches;
  const tresLarge = window.matchMedia("(min-width: 1024px)").matches;
  const avecDetail = ETAT.onglet === "home" || ETAT.onglet === "history";
  corps.dataset.detail = large && avecDetail ? "oui" : "non";
  corps.dataset.assistant = tresLarge ? "oui" : "non";
  const plein = !large && !!ETAT.detail; // sur téléphone le détail couvre l'écran : le reste est mis de côté
  for (const sel of [".entete", "#onglets", "#principal"]) {
    const el = document.querySelector(sel);
    if (el) { if (plein) el.setAttribute("inert", ""); else el.removeAttribute("inert"); }
  }
  document.documentElement.style.overflow = plein ? "hidden" : "";
};

App.rendre = function () {
  const ct = document.getElementById("principal");
  const focus = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.cle : null;
  const large = window.matchMedia("(min-width: 600px)").matches;
  if (large && ETAT.onglet === "home" && !ETAT.detail) { // sur grand écran, le détail de la proposition du jour s'affiche d'emblée
    const j = App.jourParDate[ETAT.jour];
    if (j && j.propositions.length) ETAT.detail = { id: j.propositions[0], origine: "home" };
  }
  vider(ct);
  App.ecrans[ETAT.onglet].rendre(ct);
  App.majOnglets();
  App.majCloche();
  App.majMiseEnPage();
  App.rendreDetail();
  App.rendreAssistantColonne();
  if (focus) { const el = ct.querySelector(`[data-cle="${focus}"]`); if (el) el.focus({ preventScroll: true }); }
};

function construireOnglets() {
  const nav = document.getElementById("onglets");
  for (const [id, lib] of ONGLETS) {
    nav.append(h("button", { type: "button", class: "onglet", "data-onglet": id, "aria-current": "false", onclick: () => App.aller(id) }, icone(id), h("span", {}, lib)));
  }
}

function enregistrerSW(mode) {
  try {
    const sansSW = (document.querySelector('meta[name="ati-sw"]') || {}).content === "non";
    if (sansSW || mode === "instantane" || !("serviceWorker" in navigator) || !/^https?:$/.test(location.protocol)) return;
    navigator.serviceWorker.register("sw.js").catch(() => { /* sans service worker, l'application marche quand même */ });
  } catch (e) { /* cadre isolé : l'accès à serviceWorker peut lever une erreur */ }
}

async function demarrer() {
  const zone = document.getElementById("chargement");
  const r = await chargerInstantane();
  if (!r) {
    vider(zone);
    zone.append(h("div", { class: "erreur-page" }, h("h1", {}, "Les données ne se chargent pas"),
      h("p", {}, "Ouvrez la page autonome « application.html », ou lancez le serveur (python -m appli.serveur) puis rouvrez cette page.")));
    return;
  }
  initDonnees(r.d, r.mode);
  initEtat();
  document.getElementById("sous-titre").textContent = etiquetteDonnees();
  construireOnglets();
  document.getElementById("cloche").addEventListener("click", () => App.ouvrirNotifications("recues"));
  zone.remove();
  document.getElementById("app").hidden = false;
  App.rendre();
  for (const q of ["(min-width: 600px)", "(min-width: 1024px)"]) window.matchMedia(q).addEventListener("change", () => App.rendre());
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && ETAT.detail && !grandEcran() && !feuilleOuverte) App.fermerDetail();
  });
  if (r.mode === "serveur") {
    synchroServeur().then((ok) => { if (ok) App.rendre(); });
    api("GET", "/api/sante").then((s) => { if (s && s.push) { App.pushServeur = s.push.envoi; App.rendre(); } });
  }
  enregistrerSW(r.mode);
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", demarrer); else demarrer();
