"use strict";
/* Écran « Signaux » : les dix signaux pour la crypto choisie, et ceux qu'on a écartés (avec la raison). */
const FILTRES_SIGNAUX = [["tous", "Tous"], ["Pour", "Pour"], ["Contre", "Contre"], ["neutres", "Neutres"]];
const dansFiltre = (l, f) => f === "tous" || (f === "neutres" ? l.etat !== "Pour" && l.etat !== "Contre" : l.etat === f);

App.ecrans.signals = {
  rendre(ct) {
    const D = App.D;
    const actif = D.signaux_actifs[ETAT.sigActif] ? ETAT.sigActif : "BTC";
    const sa = D.signaux_actifs[actif];
    const dernier = D.jours[D.jours.length - 1];
    const calcule = `calculé le ${dernier.jour_txt} à ${D.meta.heures.calcul}`;
    const choix = h("select", { class: "champ", id: "choix-actif", "data-cle": "choix-actif", "aria-label": "Crypto",
      onchange: (e) => { ETAT.sigActif = e.target.value; App.rendre(); } },
    D.actifs.map((a) => h("option", { value: a.symbole, selected: a.symbole === actif }, `${a.symbole} · ${a.nom}`)));
    ct.append(h("section", { class: "carte" },
      h("h2", {}, "Signaux"),
      h("p", { class: "petit" }, "Dix signaux à preuve partielle (niveau B). Aucun n'a une preuve robuste (niveau A). Touchez un signal."),
      h("label", { class: "etiquette", for: "choix-actif" }, "Signaux calculés pour"), choix,
      barreCompte(sa.compte),
      h("div", { class: "puces", role: "group", "aria-label": "Filtre" }, FILTRES_SIGNAUX.map(([id, lib]) =>
        h("button", { type: "button", class: "puce", "data-cle": "fs-" + id, "aria-pressed": String(ETAT.sigFiltre === id),
          onclick: () => { ETAT.sigFiltre = id; App.rendre(); } }, `${lib} (${sa.lectures.filter((l) => dansFiltre(l, id)).length})`)))));
    const liste = sa.lectures.filter((l) => dansFiltre(l, ETAT.sigFiltre));
    ct.append(h("div", { class: "liste-signaux" }, liste.length ? liste.map((l) => carteSignal(l, { calcule })) : h("p", { class: "petit discret" }, "Aucun signal dans ce filtre.")));
    ct.append(h("button", { type: "button", class: "bouton contour", "data-cle": "ecartes", "aria-expanded": String(ETAT.sigEcartes),
      onclick: () => { ETAT.sigEcartes = !ETAT.sigEcartes; App.rendre(); } }, "Voir les signaux écartés, et pourquoi"));
    if (ETAT.sigEcartes) {
      ct.append(h("section", { class: "carte" }, h("h3", {}, "Signaux écartés"),
        h("p", { class: "petit discret" }, "Étudiés puis laissés de côté : aucun ne déclenche ni ne filtre une proposition."),
        D.ecartes.map((e) => h("div", { class: "ecarte" }, h("div", { class: "rangee" }, h("strong", {}, e.nom), h("span", { class: "pastille orange" }, e.niveau)), h("p", { class: "petit" }, e.pourquoi)))));
    }
  },
};
