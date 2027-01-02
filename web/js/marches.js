"use strict";
/* Écran « Marchés » : les cryptos suivies, au prix du dernier calcul (jamais un prix en direct), avec leur variation sur 24 h ou 7 jours.
   Toucher une ligne ouvre les signaux de cette crypto. Il ne calcule rien : prix et variations viennent de l'instantané (actifs). */
const PERIODES_MARCHE = [["24h", "24 h", "var_24h"], ["7j", "7 jours", "var_7j"]];

function periodeMarche(id) { return PERIODES_MARCHE.find((p) => p[0] === id) || PERIODES_MARCHE[0]; }
function variationDe(actif, periode) {
  const v = actif[periodeMarche(periode)[2]];
  return Number.isFinite(v) ? v : null;
}
function jourDesPrix() { return App.jourParDate[App.D.meta.jour_courant] || App.D.jours[App.D.jours.length - 1]; }
function quandLesPrix() { return `Prix du calcul du ${jourDesPrix().jour_txt} à ${App.D.meta.heures.calcul}, pas en direct.`; }

/* Variation : bleu en hausse, orange en baisse, gris sans mouvement. La flèche et le signe disent le sens : la couleur ne le dit jamais seule. */
function pastilleVariation(v) {
  if (v === null) return h("span", { class: "var neutre" }, "—");
  const sens = Math.abs(v * 100) < 0.05 ? "neutre" : v > 0 ? "haut" : "bas";
  return h("span", { class: "var " + sens }, h("span", { "aria-hidden": "true" }, sens === "haut" ? "▲" : sens === "bas" ? "▼" : "●"), fmtPctSigne(v, 1));
}

function dire(v, libelle) {
  if (v === null) return `variation sur ${libelle} indisponible`;
  if (Math.abs(v * 100) < 0.05) return `stable sur ${libelle}`;
  return `${v > 0 ? "en hausse" : "en baisse"} de ${fmtPct(Math.abs(v), 1)} sur ${libelle}`;
}

function voirSignauxDe(symbole) {
  ETAT.sigActif = symbole;
  ETAT.sigFiltre = "tous";
  App.aller("signals");
  const principal = document.getElementById("principal");
  if (principal) principal.focus({ preventScroll: true }); // le bouton touché disparaît au rendu : le focus passe au contenu
}

function actifsAvecProposition() {
  const ids = (jourDesPrix().propositions || []).map((id) => (App.trade(id) || {}).actif);
  return new Set(ids.filter(Boolean));
}

function ligneMarche(a, periode, avecProposition) {
  const v = variationDe(a, periode), libelle = periodeMarche(periode)[1];
  return h("button", { type: "button", class: "ligne-marche", "data-cle": "marche-" + a.symbole,
    "aria-label": `${a.nom} (${a.symbole}), ${fmtPrix(a.prix)}, ${dire(v, libelle)}. Voir ses signaux.`, onclick: () => voirSignauxDe(a.symbole) },
  avatarActif(a.symbole),
  h("span", { class: "principal" },
    h("span", { class: "gras" }, a.nom),
    h("span", { class: "rangee petit discret" }, a.symbole, avecProposition.has(a.symbole) ? h("span", { class: "pastille bleu" }, "Proposition") : null)),
  h("span", { class: "droite" }, h("span", { class: "prix-ligne mono" }, fmtPrix(a.prix)), pastilleVariation(v)));
}

/* Aperçu de l'Accueil : les cryptos qui ont le plus bougé en 24 h, puis le lien vers la liste complète. */
function blocApercuMarches() {
  const D = App.D, avec = D.actifs.filter((a) => variationDe(a, "24h") !== null);
  if (!avec.length) return null;
  const plusMobiles = avec.slice().sort((x, y) => Math.abs(y.var_24h) - Math.abs(x.var_24h)).slice(0, 5), propositions = actifsAvecProposition();
  return h("section", { class: "carte", "aria-labelledby": "titre-apercu-marches" },
    h("h2", { id: "titre-apercu-marches" }, "Marchés"),
    h("p", { class: "petit discret" }, `Les cryptos qui ont le plus bougé en 24 h. ${quandLesPrix()}`),
    h("div", { class: "liste-marches" }, plusMobiles.map((a) => ligneMarche(a, "24h", propositions))),
    h("button", { type: "button", class: "bouton contour", "data-cle": "marches-tout", onclick: () => allerDepuisAccueil("markets") },
      `Voir les ${D.actifs.length} cryptos`));
}

App.ecrans.markets = {
  rendre(ct) {
    const D = App.D, T = D.meta.textes, propositions = actifsAvecProposition();
    const periode = periodeMarche(ETAT.marchePeriode)[0];
    ct.append(h("section", { class: "carte" },
      h("h2", {}, "Marchés"),
      h("p", { class: "petit" }, `Les ${D.actifs.length} cryptos suivies. ${quandLesPrix()} Toucher une crypto ouvre ses signaux.`),
      h("div", { class: "puces", role: "group", "aria-label": "Période de la variation" }, PERIODES_MARCHE.map(([id, lib]) =>
        h("button", { type: "button", class: "puce", "data-cle": "mp-" + id, "aria-pressed": String(periode === id),
          onclick: () => { ETAT.marchePeriode = id; App.rendre(); } }, lib)))));
    ct.append(h("section", { class: "carte", "aria-label": "Prix et variations" },
      h("div", { class: "liste-marches" }, D.actifs.map((a) => ligneMarche(a, periode, propositions)))));
    ct.append(h("p", { class: "petit discret" }, estFictif() ? T.donnees_fictives : `Prix réels (${D.meta.source_marche}).`));
  },
};
