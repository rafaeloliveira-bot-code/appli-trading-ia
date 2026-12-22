"use strict";
/* Écran « Apprendre » : « Simuler le risque » (même générateur et même modèle que la maquette, vérifiés bit à bit)
   et « Rejouer une semaine » (sept jours inventés). Illustrations, pas des prévisions. */

function simuler(risque, marche, graine) {
  let a = graine >>> 0;
  const rnd = () => {
    a = (a + 0x6D2B79F5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const normal = () => Math.sqrt(-2 * Math.log(1 - rnd())) * Math.cos(2 * Math.PI * rnd());
  const gainR = ((marche ? 0.15 : -0.05) + 0.05 + 0.65) / 0.35;
  const runs = [];
  for (let p = 0; p < 500; p++) {
    let cap = 100, pic = 100, repli = 0;
    const chemin = [cap];
    for (let g = 0; g < 25; g++) {
      const commun = normal();
      const trou = rnd() < 0.1;
      let r = 0;
      for (let k = 0; k < 4; k++) {
        const gagne = Math.sqrt(0.6) * commun + Math.sqrt(0.4) * normal() > 0.38532;
        r += (gagne ? gainR : (trou ? -1.5 : -1)) - 0.05;
      }
      cap = Math.max(0, cap * (1 + (risque / 100) * r));
      pic = Math.max(pic, cap);
      repli = Math.max(repli, 1 - cap / pic);
      chemin.push(cap);
    }
    runs.push({ chemin, fin: cap, repli });
  }
  const mediane = (l) => l.slice().sort((x, y) => x - y)[Math.floor(l.length / 2)];
  const montres = runs.slice(0, 30);
  const tout = montres.reduce((acc, r) => acc.concat(r.chemin), []);
  const lo = Math.min.apply(null, tout.concat([95])), hi = Math.max.apply(null, tout.concat([105]));
  const x = (i) => (4 + i * (318 / 25)).toFixed(1);
  const y = (v) => (152 - ((v - lo) / (hi - lo)) * 144).toFixed(1);
  const ligne = (chemin) => chemin.map((v, i) => (i ? "L" : "M") + x(i) + " " + y(v)).join(" ");
  return {
    cheminsD: montres.map((r) => ligne(r.chemin)).join(" "),
    medianeD: ligne(runs[0].chemin.map((_, i) => mediane(runs.map((r) => r.chemin[i])))),
    baseY: y(100),
    echelle: `Échelle de ${Math.round(lo)} à ${Math.round(hi)} €. Pointillé : la mise de départ.`,
    fin: Math.round(mediane(runs.map((r) => r.fin))) + " €",
    repli: MOINS + Math.round(mediane(runs.map((r) => r.repli)) * 100) + " %",
    enPerte: Math.round(runs.filter((r) => r.fin < 100).length / 5) + " / 100",
  };
}

function carteRisque(P) {
  const idR = nouvelId("risque");
  const valeur = h("strong", {});
  const curseur = h("input", { type: "range", id: idR, min: P.risque_min, max: P.risque_max, step: P.pas, value: ETAT.risque });
  const chemins = hs("path", { class: "sim-chemins" }), mediane = hs("path", { class: "sim-mediane" });
  const base = hs("line", { class: "sim-base", x1: 0, x2: 326, y1: 80, y2: 80 });
  const svg = hs("svg", { class: "graphique", viewBox: "0 0 326 160", role: "img", "aria-label": "Trente parcours simulés du capital et le parcours médian" }, chemins, base, mediane);
  const echelle = h("p", { class: "etiquette" });
  const sFin = h("span", { class: "valeur" }), sRepli = h("span", { class: "valeur orange" }), sPerte = h("span", { class: "valeur orange" });
  const hyp = [[true, "Le signal marche"], [false, "Il ne marche pas"]].map(([v, lib]) =>
    h("button", { type: "button", class: "puce", "aria-pressed": "false", onclick: () => { ETAT.marche = v; maj(); } }, lib));
  function maj() {
    const r = simuler(ETAT.risque, ETAT.marche, ETAT.graine);
    valeur.textContent = String(ETAT.risque).replace(".", ",") + NB + "%";
    chemins.setAttribute("d", r.cheminsD);
    mediane.setAttribute("d", r.medianeD);
    base.setAttribute("y1", r.baseY); base.setAttribute("y2", r.baseY);
    echelle.textContent = r.echelle;
    sFin.textContent = r.fin; sRepli.textContent = r.repli; sPerte.textContent = r.enPerte;
    hyp.forEach((b, i) => b.setAttribute("aria-pressed", String((i === 0) === ETAT.marche)));
  }
  curseur.addEventListener("input", () => { ETAT.risque = Number(curseur.value); maj(); });
  maj();
  const stat = (lib, el) => h("div", { class: "bloc" }, h("span", { class: "etiquette" }, lib), el);
  return [
    h("section", { class: "carte" },
      h("h2", {}, P.titre),
      h("label", { for: idR }, "Risque par trade : ", valeur), curseur,
      h("div", { class: "puces", role: "group", "aria-label": "Hypothèse sur le signal" }, hyp),
      svg, echelle,
      h("div", { class: "grille3" }, stat("Fin typique", sFin), stat("Repli typique", sRepli), stat("En perte", sPerte)),
      h("button", { type: "button", class: "bouton", onclick: () => { ETAT.graine += 1; maj(); } }, "Tirer d'autres parcours")),
    h("p", { class: "petit discret" }, P.note),
  ];
}

function carteRejeu(A) {
  const jours = A.replay, n = ETAT.rejeu;
  const rx = (i) => 8 + i * (310 / 6), ry = (v) => 140 - ((v - 96) / 17) * 130;
  const vus = jours.slice(0, n);
  const prixD = vus.map((d, i) => (i ? "L" : "M") + rx(i).toFixed(1) + " " + ry(d.prix).toFixed(1)).join(" ");
  const stops = vus.map((d, i) => (d.stop === null ? "" : i === 2 ? "M" + rx(i).toFixed(1) + " " + ry(d.stop).toFixed(1) : "H" + rx(i).toFixed(1) + " V" + ry(d.stop).toFixed(1))).join(" ").trim();
  const entreeD = n >= 3 ? `M${rx(2).toFixed(1)} ${ry(jours[2].prix).toFixed(1)} H${Math.max(rx(n - 1), rx(2) + 14).toFixed(1)}` : "";
  const dernier = vus[n - 1];
  const svg = hs("svg", { class: "graphique", viewBox: "0 0 326 150", role: "img", "aria-label": "Prix de la semaine rejouée, avec l'entrée et le stop" },
    hs("path", { class: "rj-entree", d: entreeD }), hs("path", { class: "rj-stop", d: stops ? stops + " h8" : "" }), hs("path", { class: "rj-prix", d: prixD }),
    hs("circle", { class: "rj-point", cx: rx(n - 1), cy: ry(dernier.prix), r: 5 }));
  return [
    h("section", { class: "carte" },
      h("h2", {}, `Jour ${n} sur ${jours.length}`), svg,
      h("p", { class: "etiquette" }, "Trait épais : prix · bleu pointillé : entrée · orange : stop"),
      h("p", { style: "min-height:64px", "aria-live": "polite" }, dernier.texte),
      h("button", { type: "button", class: "bouton bleu", "data-cle": "rejeu-suite",
        onclick: () => { ETAT.rejeu = n < jours.length ? n + 1 : 1; App.rendre(); } }, n < jours.length ? "Jour suivant" : "Recommencer")),
    h("p", { class: "petit discret" }, A.replay_note),
  ];
}

App.ecrans.learn = {
  rendre(ct) {
    const A = App.D.apprendre;
    ct.append(h("section", { class: "carte" }, h("h2", {}, "Apprendre"),
      h("p", { class: "petit" }, "Deux petits outils pour comprendre le risque, avec des données inventées."),
      h("div", { class: "puces", role: "group", "aria-label": "Outil" }, [["risque", "Simuler le risque"], ["rejeu", "Rejouer une semaine"]].map(([id, lib]) =>
        h("button", { type: "button", class: "puce", "data-cle": "ap-" + id, "aria-pressed": String(ETAT.appVue === id),
          onclick: () => { ETAT.appVue = id; App.rendre(); } }, lib)))));
    ct.append(...(ETAT.appVue === "risque" ? carteRisque(A.simulateur) : carteRejeu(A)));
  },
};
