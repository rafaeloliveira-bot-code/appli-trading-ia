"use strict";
/* Wikitrade · interface.
   Aucun appel réseau vers un tiers. Tout texte affiché vient de l'instantané (JSON) ou de ces fichiers.
   Les données sont toujours insérées avec textContent / createTextNode, jamais avec innerHTML. */
const App = { ecrans: {}, mode: "instantane", D: null };
const SVGNS = "http://www.w3.org/2000/svg";
const NB = "\u00a0", FIN = "\u202f", MOINS = "\u2212";

/* ---------- construction du DOM ---------- */
function ajouterEnfants(el, enfants) {
  for (const c of enfants.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
}
function poserAttrs(el, attrs) {
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : String(v));
  }
}
function fabrique(creer) {
  return function (tag, a, ...enfants) {
    const el = creer(tag);
    if (a !== null && typeof a === "object" && !(a instanceof Node) && !Array.isArray(a)) poserAttrs(el, a);
    else if (a !== null && a !== undefined) enfants.unshift(a);
    ajouterEnfants(el, enfants);
    return el;
  };
}
const h = fabrique((t) => document.createElement(t));
const hs = fabrique((t) => document.createElementNS(SVGNS, t));
function vider(el) { el.replaceChildren(); return el; }
let compteurId = 0;
function nouvelId(prefixe) { compteurId += 1; return prefixe + compteurId; }

/* ---------- icônes (tracés simples, héritent de la couleur du texte) ---------- */
const ICONES = {
  home: "M3 11.5L12 4l9 7.5M5.5 10v10h13V10M10 20v-5.5h4V20",
  today: "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4",
  signals: "M5 20V10M12 20V4M19 20v-7",
  history: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7v5l3 2",
  learn: "M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2V5zM19 19v2H6",
  cloche: "M6 16v-5a6 6 0 0 1 12 0v5l2 2H4l2-2zM10 21h4",
  chat: "M4 5h16v11H9l-5 4V5z",
  fermer: "M6 6l12 12M18 6L6 18",
  retour: "M15 5l-7 7 7 7",
  suite: "M9 5l7 7-7 7",
  bas: "M6 9l6 6 6-6",
};
function icone(nom, taille = 22) {
  return hs("svg", { width: taille, height: taille, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": 1.8,
    "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true", focusable: "false" }, hs("path", { d: ICONES[nom] }));
}

/* ---------- formats français (mêmes règles que appli/formats.py) ---------- */
function fmtNombre(v, dec = 0) {
  const [ent, frac] = Math.abs(v).toFixed(dec).split(".");
  return (v < 0 ? MOINS : "") + ent.replace(/\B(?=(\d{3})+(?!\d))/g, FIN) + (frac ? "," + frac : "");
}
function fmtPrix(v) {
  if (v === null || v === undefined || !Number.isFinite(v)) return "—";
  if (v >= 1000) return fmtNombre(Math.round(v)) + NB + "$";
  return v.toFixed(v >= 5 ? 2 : v >= 1 ? 3 : 4).replace(".", ",") + NB + "$";
}
function fmtR(v) {
  const a = Math.round(Math.abs(v) * 100) / 100;
  return (a === 0 ? "" : v > 0 ? "+" : MOINS) + a.toFixed(2).replace(".", ",") + NB + "R";
}
function fmtPct(v, dec = 0) { return (v * 100).toFixed(dec).replace(".", ",") + NB + "%"; }
function fmtPctSigne(v, dec = 1) {
  const a = Math.abs(v * 100);
  return (a < 0.05 ? "" : v > 0 ? "+" : MOINS) + a.toFixed(dec).replace(".", ",") + NB + "%";
}
function pluriel(n, un, plusieurs) { return n + " " + (n > 1 ? plusieurs : un); }
function libSens(t) { return t.sens === "achat" ? "Achat" : "Vente"; }

/* ---------- stockage local : toujours protégé (peut être absent ou refusé) ---------- */
function lireLocal(cle, defaut) {
  try { const v = localStorage.getItem("ati." + cle); return v === null ? defaut : JSON.parse(v); } catch (e) { return defaut; }
}
function ecrireLocal(cle, valeur) {
  try { localStorage.setItem("ati." + cle, JSON.stringify(valeur)); } catch (e) { /* sans stockage, l'état reste en mémoire */ }
}

/* ---------- hasard reproductible et texte ---------- */
function mulberry32(graine) {
  let a = graine >>> 0;
  return function () {
    a = (a + 0x6D2B79F5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
function hashTexte(s) {
  let x = 2166136261 >>> 0;
  for (let i = 0; i < s.length; i++) { x ^= s.charCodeAt(i); x = Math.imul(x, 16777619) >>> 0; }
  return x >>> 0;
}
/* Même normalisation que appli/assistant.py::normaliser : minuscules, sans accents, apostrophes et traits d'union en espaces. */
function normaliser(texte) {
  return texte.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[’'`\-]/g, " ");
}

/* ---------- pastilles communes ---------- */
const GLYPHES = { Pour: "▲", Contre: "▼", Neutre: "●", Risque: "◆", Indisponible: "○" };
const CLASSES_ETAT = { Pour: "etat-pour", Contre: "etat-contre", Neutre: "etat-neutre", Risque: "etat-risque", Indisponible: "etat-indispo" };
function pastilleEtat(etat) {
  return h("span", { class: "pastille " + (CLASSES_ETAT[etat] || "etat-neutre") }, h("span", { "aria-hidden": "true" }, GLYPHES[etat] || "●"), etat);
}
function pastilleNiveau(niveau) { return h("span", { class: "pastille" }, "Preuve " + niveau); }
/* Pastille ronde avec le symbole de l'actif (décor : le texte voisin dit déjà de quel actif il s'agit). */
function avatarActif(actif) { return h("span", { class: "avatar", "aria-hidden": "true" }, String(actif).slice(0, 5)); }
function resultatTrade(t) {
  if (t.statut === "termine") return { texte: fmtR(t.r_net), classe: t.r_net > 0 ? "res-gain" : "res-perte" };
  if (t.statut === "expiree") return { texte: "Expirée", classe: "res-exp" };
  return { texte: t.statut === "ouvert" ? "En cours" : "En attente", classe: "" };
}
