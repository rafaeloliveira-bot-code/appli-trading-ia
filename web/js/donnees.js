"use strict";
/* Chargement de l'instantané : bloc embarqué, puis /api/instantane (serveur), puis donnees/instantane.json (fichiers statiques). */
async function chargerInstantane() {
  const bloc = document.getElementById("donnees-instantane");
  if (bloc && bloc.textContent.trim()) {
    try { return { d: JSON.parse(bloc.textContent), mode: "instantane" }; } catch (e) { /* on essaie la suite */ }
  }
  const marque = (nom) => (document.querySelector(`meta[name="${nom}"]`) || {}).content;
  const essais = [["/api/instantane", "serveur"], ["donnees/instantane.json", "statique"]];
  if (marque("ati-source") === "statique") essais.reverse(); // page publiée seule : pas de serveur à interroger d'abord
  for (const [url, mode] of essais) {
    try {
      const r = await fetch(url, { cache: "no-cache" });
      if (r.ok) return { d: await r.json(), mode };
    } catch (e) { /* suivant */ }
  }
  return null;
}

function initDonnees(d, mode) {
  App.D = d;
  App.mode = mode;
  App.catalogue = Object.fromEntries(d.catalogue.map((c) => [c.id, c]));
  App.trade = (id) => d.trades[id] || null;
  App.jourParDate = Object.fromEntries(d.jours.map((j) => [j.jour, j]));
  App.listeTrades = Object.values(d.trades).sort((a, b) => (a.cree_le < b.cree_le ? 1 : a.cree_le > b.cree_le ? -1 : a.id < b.id ? 1 : -1));
}

/* Le dernier jour dont une proposition a réellement été entrée (sinon le dernier jour avec une proposition). */
function jourAvecTrade() {
  const jours = App.D.jours;
  for (let i = jours.length - 1; i >= 0; i--) {
    if (jours[i].propositions.some((id) => App.trade(id) && App.trade(id).entre_le)) return jours[i];
  }
  for (let i = jours.length - 1; i >= 0; i--) if (jours[i].propositions.length) return jours[i];
  return null;
}

function debutPeriode(periode) {
  if (periode === "all") return null;
  const jours = periode === "30" ? 30 : 92;
  return new Date(new Date(App.D.meta.genere_le).getTime() - jours * 864e5).toISOString().slice(0, 19) + "Z";
}
function nomSignal(id) { return (App.catalogue[id] || { nom: id }).nom; }
function etiquetteDonnees() {
  return estFictif() ? "Données fictives · simulation" : "Données réelles · règle non validée";
}

/* La page n'a pas d'horloge à elle : « aujourd'hui » vient de l'instantané. Si la date réelle (Paris, d'après l'appareil) est plus tardive que
   son dernier jour, on le dit au lieu d'appeler « aujourd'hui » un jour passé. */
const JOUR_PARIS = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Paris", year: "numeric", month: "2-digit", day: "2-digit" });
const JOUR_LONG_PARIS = new Intl.DateTimeFormat("fr-FR", { timeZone: "Europe/Paris", day: "numeric", month: "long" });
function joursDeRetard() {
  try {
    const p = Object.fromEntries(JOUR_PARIS.formatToParts(new Date()).map((x) => [x.type, x.value]));
    const ms = (a, m, j) => Date.UTC(+a, +m - 1, +j);
    const [a, m, j] = App.D.meta.jour_courant.split("-");
    return Math.max(0, Math.round((ms(p.year, p.month, p.day) - ms(a, m, j)) / 864e5));
  } catch (e) { return 0; }
}

/* Données fictives (simulation) ou réelles (calcul quotidien) ? Tout le vocabulaire de l'interface en dépend. */
function estFictif() { return App.D.meta.donnees === "fictives"; }
function suiteDe() { return estFictif() ? "Suite de la simulation" : "Suite"; }

/* En retard ? Une simulation ne se met jamais à jour : dès le lendemain, c'est un retard. Avec des données réelles, le calcul de 09:00 (Paris)
   n'existe qu'après minuit et peut tarder un peu : un jour d'écart est normal le matin, on ne le signale qu'à partir de midi. */
function enRetard() {
  const j = joursDeRetard();
  if (estFictif() || App.D.meta.mode === "simulation") return j > 0;
  if (j >= 2) return true;
  if (j < 1) return false;
  try {
    return Number(new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Paris", hour: "2-digit", hourCycle: "h23" }).format(new Date())) >= 12;
  } catch (e) { return true; }
}
