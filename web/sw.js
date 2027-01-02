/* Service worker : garde l'interface (et le dernier instantané) pour qu'elle s'ouvre sans réseau.
   Réseau d'abord, copie en cache en secours : une mise à jour s'affiche dès que le serveur répond.
   Les alertes poussées (si le serveur sait les envoyer) arrivent ici : texte neutre, rien d'autre. */
const NOM = "wikitrade-v4";
const FICHIERS = ["./", "index.html", "app.css", "manifest.webmanifest", "icones/icone-192.png", "icones/icone-512.png",
  "js/bienvenue.js", "js/commun.js", "js/donnees.js", "js/etat.js", "js/direct.js", "js/graphique.js", "js/signaux_ui.js", "js/detail.js", "js/aujourdhui.js", "js/marches.js", "js/accueil.js",
  "js/signaux.js", "js/historique.js", "js/apprendre.js", "js/feuilles.js", "js/app.js"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(NOM).then((c) => c.addAll(FICHIERS)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== NOM).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== self.location.origin) return;
  if (u.pathname.startsWith("/api/") && u.pathname !== "/api/instantane") return; // le reste de l'API ne se met jamais en cache
  e.respondWith(fetch(e.request).then((r) => {
    if (r.ok) { const copie = r.clone(); caches.open(NOM).then((c) => c.put(e.request, copie)); }
    return r;
  }).catch(() => caches.match(e.request)));
});
self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (x) { d = {}; }
  e.waitUntil(self.registration.showNotification(d.titre || "Wikitrade", { body: d.corps || "", tag: d.tag || undefined, data: d.vers || null }));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({ type: "window" }).then((l) => (l.length ? l[0].focus() : self.clients.openWindow("./"))));
});
