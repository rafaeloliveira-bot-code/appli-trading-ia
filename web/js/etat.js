"use strict";
/* État de l'interface, réglages, suivis et boîte de réception.
   Tout est gardé dans localStorage (protégé) ; en mode serveur, suivis et réglages sont aussi envoyés à l'API (échec silencieux). */
const ETAT = {
  onglet: "home", jour: null, detail: null,
  histVue: "liste", histPeriode: "all", histFiltre: "tous", histPages: 1,
  sigActif: "BTC", sigFiltre: "tous", sigEcartes: false,
  appVue: "risque", risque: 0.25, marche: true, graine: 1, rejeu: 1,
  conversations: {},
};

function genererCid() {
  const a = new Uint8Array(12);
  try { crypto.getRandomValues(a); } catch (e) { for (let i = 0; i < a.length; i++) a[i] = Math.floor(Math.random() * 256); }
  return Array.from(a, (b) => b.toString(16).padStart(2, "0")).join("");
}
function validerPrefs(p) {
  const base = JSON.parse(JSON.stringify(App.D.alertes.prefs_defaut));
  if (p && typeof p === "object") {
    for (const k of Object.keys(base.alertes)) if (p.alertes && typeof p.alertes[k] === "boolean") base.alertes[k] = p.alertes[k];
    if (typeof p.calme === "boolean") base.calme = p.calme;
  }
  return base;
}
function initEtat() {
  ETAT.jour = App.D.meta.jour_courant;
  App.prefs = validerPrefs(lireLocal("prefs", null));
  const suivis = lireLocal("suivis", []);
  App.suivis = new Set(Array.isArray(suivis) ? suivis.filter((x) => typeof x === "string") : []);
  const lus = lireLocal("lus", []);
  App.lus = new Set(Array.isArray(lus) ? lus : []);
  let cid = lireLocal("cid", null);
  if (typeof cid !== "string" || !/^[A-Za-z0-9_-]{8,64}$/.test(cid)) { cid = genererCid(); ecrireLocal("cid", cid); }
  App.cid = cid;
}

/* ---------- API (mode serveur seulement) ---------- */
function api(methode, chemin, corps) {
  if (App.mode !== "serveur") return Promise.resolve(null);
  const opts = { method: methode, headers: {} };
  if (corps !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(corps); }
  return fetch(chemin, opts).then((r) => (r.ok ? (r.status === 204 ? true : r.json()) : null)).catch(() => null);
}
async function synchroServeur() {
  const r = await api("GET", "/api/client/" + App.cid);
  if (r && Array.isArray(r.suivis)) {
    App.suivis = new Set(r.suivis.filter((x) => typeof x === "string"));
    App.prefs = validerPrefs(r.reglages);
    ecrireLocal("suivis", [...App.suivis]);
    ecrireLocal("prefs", App.prefs);
    return true;
  }
  return false;
}

/* ---------- suivis ---------- */
function estSuivi(id) { return App.suivis.has(id); }
function suivre(id, oui) {
  if (oui) App.suivis.add(id); else App.suivis.delete(id);
  ecrireLocal("suivis", [...App.suivis]);
  api(oui ? "PUT" : "DELETE", "/api/client/" + App.cid + "/suivis/" + encodeURIComponent(id));
}

/* ---------- réglages d'alerte : tout est désactivé au départ ---------- */
function etatPermission() {
  try { return "Notification" in window ? Notification.permission : "indisponible"; } catch (e) { return "indisponible"; }
}
function base64urlVersOctets(s) {
  const b = atob(s.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (s.length % 4)) % 4));
  return Uint8Array.from(b, (c) => c.charCodeAt(0));
}
async function abonnerPush() {
  if (App.mode !== "serveur" || !("serviceWorker" in navigator) || !("PushManager" in window)) return false;
  try {
    const cle = await api("GET", "/api/push/cle");
    if (!cle || !cle.cle_publique) return false;
    const reg = await navigator.serviceWorker.ready;
    let ab = await reg.pushManager.getSubscription();
    if (!ab) ab = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: base64urlVersOctets(cle.cle_publique) });
    await api("POST", "/api/client/" + App.cid + "/push", ab.toJSON());
    return true;
  } catch (e) { return false; }
}
/* La permission du navigateur n'est demandée qu'ici, et cette fonction n'est appelée que depuis un geste (clic sur un interrupteur). */
async function demanderPermission() {
  try {
    if (!("Notification" in window)) return "indisponible";
    if (Notification.permission === "default") return await Notification.requestPermission();
    return Notification.permission;
  } catch (e) { return "indisponible"; }
}
function enregistrerPrefs() {
  ecrireLocal("prefs", App.prefs);
  api("PUT", "/api/client/" + App.cid + "/reglages", App.prefs);
}
function alerteActive() { return Object.values(App.prefs.alertes).some(Boolean); }
async function reglerAlerte(type, oui) {
  const premiere = oui && !alerteActive();
  App.prefs.alertes[type] = oui;
  enregistrerPrefs();
  if (!premiere) return etatPermission();
  const p = await demanderPermission();
  if (p === "granted") { abonnerPush(); return p; }
  // pas d'autorisation : aucune alerte ne peut partir sur le téléphone, l'interrupteur revient sur « coupé » (les messages restent dans « Reçues »)
  App.prefs.alertes[type] = false;
  enregistrerPrefs();
  return p;
}
/* Le serveur dit s'il sait envoyer des alertes (sans la bibliothèque d'envoi, il les garde de côté) : on ne promet pas ce qui ne partira pas. */
function noteServeurPush() {
  if (App.mode === "serveur" && String(App.pushServeur || "").startsWith("indisponible")) {
    return "Ce serveur n'envoie pas encore d'alertes sur le téléphone : les messages arrivent dans « Reçues » (la cloche).";
  }
  return "";
}
function noteAlertes() {
  const p = etatPermission();
  if (p === "denied") return "Autorisation refusée par le navigateur : les messages arrivent seulement dans « Reçues » (la cloche).";
  if (p === "indisponible") return "Les alertes du téléphone ne sont pas disponibles ici : les messages arrivent dans « Reçues » (la cloche).";
  return "";
}
function reglerCalme(oui) { App.prefs.calme = oui; enregistrerPrefs(); }

/* ---------- boîte de réception ---------- */
function boite() {
  return App.D.messages.filter((m) => m.portee !== "suivis" || estSuivi(m.trade))
    .sort((a, b) => (a.cree_le < b.cree_le ? 1 : a.cree_le > b.cree_le ? -1 : a.id < b.id ? 1 : -1));
}
function nonLus() { return boite().filter((m) => !App.lus.has(m.id)).length; }
function marquerLu(ids) {
  for (const i of ids) App.lus.add(i);
  ecrireLocal("lus", [...App.lus]);
}

/* ---------- contexte de l'assistant ---------- */
function contexteAssistant() {
  if (ETAT.detail) return { type: "proposal", id: ETAT.detail.id };
  if (ETAT.onglet === "history") return { type: "history", periode: ETAT.histPeriode === "tous" ? "all" : ETAT.histPeriode };
  const jour = ETAT.onglet === "home" ? App.D.meta.jour_courant : ETAT.jour; // l'Accueil parle toujours du dernier calcul
  const j = App.jourParDate[jour];
  if ((ETAT.onglet === "today" || ETAT.onglet === "home") && j && j.propositions.length) return { type: "proposal", id: j.propositions[0] };
  return { type: "today", jour };
}
