"use strict";
/* Carte de signal : nom, preuve, famille, source et état (avec un glyphe : la couleur n'est jamais le seul indice). */
function carteSignal(lect, opts = {}) {
  const meta = App.catalogue[lect.id] || { nom: lect.id, famille: "", niveau: "B", role: "", preuve: "" };
  const source = lect.source === "simulé" ? "donnée simulée" : lect.source;
  const infos = ["Preuve " + meta.niveau, meta.famille, source, lect.etat === "Risque" ? "ne vote pas" : null, opts.calcule].filter(Boolean).join(" · ");
  const titre = h("span", { class: "signal-titre" }, h("span", { class: "signal-nom" }, meta.nom), h("span", { class: "signal-meta" }, infos));
  const aDetail = !!(lect.detail || meta.preuve);
  if (!aDetail) return h("div", { class: "signal" }, h("div", { class: "signal-tete fixe" }, titre, pastilleEtat(lect.etat)));
  const tete = h("button", { type: "button", class: "signal-tete", "aria-expanded": "false" }, titre, pastilleEtat(lect.etat), h("span", { class: "chevron" }, icone("bas", 18)));
  const corps = h("div", { class: "signal-corps", hidden: true },
    lect.detail ? h("p", {}, lect.detail) : h("p", { class: "discret" }, "Le texte de détail n'est conservé que pour les 70 derniers jours."),
    h("p", { class: "etiquette" }, "Rôle : " + meta.role),
    meta.preuve ? h("p", { class: "etiquette" }, "Preuve : " + meta.preuve) : null);
  tete.addEventListener("click", () => {
    const ouvert = tete.getAttribute("aria-expanded") === "true";
    tete.setAttribute("aria-expanded", String(!ouvert));
    corps.hidden = ouvert;
  });
  return h("div", { class: "signal" }, tete, corps);
}

function barreCompte(c) {
  let s = `${pluriel(c.pour, "signal", "signaux")} pour · ${pluriel(c.neutre, "neutre", "neutres")} · ${c.contre} contre`;
  if (c.indisponible) s += ` · ${pluriel(c.indisponible, "indisponible", "indisponibles")}`;
  return h("p", { class: "compte" }, s);
}
