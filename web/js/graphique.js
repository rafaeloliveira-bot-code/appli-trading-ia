"use strict";
/* Graphiques en SVG pur. Bleu et orange, jamais rouge ni vert ; entrée en trait plein, stop en pointillé, aucun objectif de gain.
   Bougie creuse = journée de hausse, bougie pleine = journée de baisse. Chaque graphique a un titre et une description en texte. */

function descriptionGraphique(t, avant) {
  const dist = fmtPct((t.entree - t.stop_initial) / t.entree, 1);
  let s = `${t.nom} : bougies journalières, entrée à ${fmtPrix(t.entree)}, stop de sécurité à ${fmtPrix(t.stop_initial)} (${MOINS}${dist}). ` +
    "Zones : gain au-dessus de l'entrée, perte possible entre l'entrée et le stop, sous le stop le trade est terminé.";
  if (!avant) {
    if (t.sortie) s += ` Sortie à ${fmtPrix(t.sortie.prix)} : ${fmtR(t.sortie.r_net)}, frais compris.`;
    else if (t.statut === "expiree") s += " Proposition expirée : le prix d'entrée n'a pas été atteint.";
  }
  return s;
}

/* Les dessins sont des SVG de 640 unités de large, réduits à la largeur de leur colonne : environ 320 px sur un téléphone, 280 px dans la liste d'une tablette.
   Un texte de 11 unités y tomberait à 5 ou 6 px. On part donc de la taille voulue à l'écran (11,5 px) et on la ramène en unités du dessin (variable CSS --taille-etiq). */
const LARGEUR_DESSIN = 640, TEXTE_VOULU_PX = 11.5;

/* Largeur, en pixels, que prendra le dessin : celle de sa colonne moins les marges de la carte (app.css : carte 2 × 18 px ; colonne du détail 2 × 16 px en plein écran
   sur téléphone, 2 × 2 px à côté de la liste). Si la colonne n'est pas encore mesurable, on part de la largeur de l'écran. */
function largeurDuDessin(compact) {
  const colonne = document.getElementById(compact ? "principal" : "detail");
  const large = window.matchMedia("(min-width: 600px)").matches;
  const w = colonne && colonne.clientWidth > 0 ? colonne.clientWidth : window.innerWidth;
  return Math.max(160, w - (compact ? 36 : large ? 40 : 68));
}

function tailleDuTexte(largeurPx) {
  return Math.min(34, Math.max(11, Math.round((TEXTE_VOULU_PX * LARGEUR_DESSIN) / largeurPx)));
}

/* mode « avant » : les 23 jours clos, puis les zones à venir ; mode « complet » : toute l'histoire du trade. */
function graphiqueTrade(t, o = {}) {
  const S = t.serie, avant = (o.mode || "avant") === "avant", compact = !!o.compact;
  const id = nouvelId("g");
  const W = LARGEUR_DESSIN, H = compact ? 210 : 330;
  const taille = tailleDuTexte(largeurDuDessin(compact));
  const reduit = taille > 14; // dessin fortement réduit (téléphone, liste d'une tablette) : pas de noms de zones dans le tracé
  const ligne = Math.ceil(taille * 1.22), sep = 2 * ligne + 2;
  const m = { g: 8, d: Math.max(compact ? 72 : 100, Math.round(taille * 5.75)), h: Math.max(12, Math.round(taille * 0.8)), b: compact ? 10 : Math.max(24, Math.round(taille * 1.15)) };
  const x0 = m.g, x1 = W - m.d, y0 = m.h, y1 = H - m.b;
  const ic = Number.isInteger(S.i_creation) ? S.i_creation : S.bougies.length;
  const jours = avant ? S.bougies.slice(0, ic) : S.bougies;
  const futur = avant ? (compact ? 6 : 9) : 0;
  const pas = (x1 - x0) / (jours.length + futur);
  const X = (i) => x0 + pas * (i + 0.5);
  const dist = t.entree - t.stop_initial;
  const stops = (S.stops || []).filter((s) => Number.isInteger(s[0]));

  let lo = t.stop_initial, hi = t.entree;
  for (const b of jours) if (b) { lo = Math.min(lo, b[2]); hi = Math.max(hi, b[1]); }
  if (avant) {
    hi = Math.max(hi, t.entree + dist * 1.5);
    lo = Math.min(lo, t.stop_initial - dist * 0.35);
  } else {
    for (const s of stops) { lo = Math.min(lo, s[1]); hi = Math.max(hi, s[1]); }
    if (t.sortie) { lo = Math.min(lo, t.sortie.prix); hi = Math.max(hi, t.sortie.prix); }
  }
  if (o.plage) { lo = Math.min(lo, o.plage[0]); hi = Math.max(hi, o.plage[1]); }
  const marge = (hi - lo) * 0.05;
  lo -= marge; hi += marge;
  const Y = (v) => y1 - ((v - lo) / (hi - lo)) * (y1 - y0);
  const zx = x0 + pas * ic;
  const yE = Y(t.entree), yS = Y(t.stop_initial);

  const svg = hs("svg", { class: "graphique graphique-trade", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-labelledby": id + "t " + id + "d" });
  svg.style.setProperty("--taille-etiq", taille + "px");
  svg.append(hs("title", { id: id + "t" }, "Graphique de " + t.nom), hs("desc", { id: id + "d" }, descriptionGraphique(t, avant)));
  svg.append(hs("defs", {}, hs("pattern", { id: id + "h", width: 7, height: 7, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" },
    hs("line", { x1: 0, y1: 0, x2: 0, y2: 7, stroke: "var(--hachure)", "stroke-width": 1.6 }))));

  /* zones */
  const lz = Math.max(0, x1 - zx);
  svg.append(
    hs("rect", { class: "zone-gain", x: zx, y: y0, width: lz, height: Math.max(0, yE - y0) }),
    hs("rect", { class: "zone-perte", x: zx, y: yE, width: lz, height: Math.max(0, yS - yE) }),
    hs("rect", { class: "zone-stop", x: zx, y: yS, width: lz, height: Math.max(0, y1 - yS) }),
    hs("rect", { x: zx, y: yS, width: lz, height: Math.max(0, y1 - yS), fill: `url(#${id}h)`, opacity: 0.55 }));

  /* entrée : trait plein ; stop : pointillé (et son chemin quand il remonte) */
  svg.append(hs("line", { class: "ligne-entree", x1: x0, x2: x1, y1: yE, y2: yE }));
  let stopAffiche = t.stop_initial;
  if (!avant && stops.length) {
    let d = "";
    stops.forEach(([i, v], k) => { d += (k === 0 ? "M" : " H") + (x0 + pas * i).toFixed(1) + (k === 0 ? " " : " V") + Y(v).toFixed(1); });
    d += " H" + (Number.isInteger(S.i_sortie) ? X(S.i_sortie) : x1).toFixed(1);
    svg.append(hs("path", { class: "ligne-stop", d }));
    stopAffiche = stops[stops.length - 1][1];
  } else {
    svg.append(hs("line", { class: "ligne-stop", x1: x0, x2: x1, y1: yS, y2: yS }));
  }

  /* bougies */
  jours.forEach((b, i) => {
    if (!b) return;
    const [ov, hv, lv, cv] = b, x = X(i), w = Math.max(2.5, pas * 0.58);
    const partielle = !avant && S.derniere_partielle && i === jours.length - 1;
    svg.append(hs("g", { class: partielle ? "partielle" : null },
      hs("line", { class: "meche", x1: x, x2: x, y1: Y(hv), y2: Y(lv) }),
      hs("rect", { class: cv >= ov ? "corps-hausse" : "corps-baisse", x: x - w / 2, y: Math.min(Y(ov), Y(cv)), width: w, height: Math.max(1.5, Math.abs(Y(ov) - Y(cv))) })));
  });

  /* étiquettes d'entrée et de stop (décalées si les deux lignes sont proches) */
  const yA = Y(stopAffiche);
  let yt1 = yE, yt2 = yA;
  if (yA - yE < sep) { const e = (sep - (yA - yE)) / 2; yt1 = yE - e; yt2 = yA + e; }
  const haut = Math.ceil(taille) + 1, bas = H - Math.ceil(taille * 0.3); // les étiquettes restent entières dans le dessin (le haut d'un texte monte d'environ 1 em au-dessus de sa ligne de base)
  if (yt1 < haut) { yt2 += haut - yt1; yt1 = haut; }
  if (yt2 + ligne > bas) { yt1 -= yt2 + ligne - bas; yt2 = bas - ligne; }
  const etq = (y, l1, l2, cls) => svg.append(hs("text", { class: "etiq " + cls, x: x1 + 6, y: y - 1 }, l1), hs("text", { class: "etiq " + cls, x: x1 + 6, y: y - 1 + ligne }, l2));
  etq(yt1, "Entrée", fmtPrix(t.entree), "etiq-bleu");
  etq(yt2, !avant && stops.length > 1 ? "Stop final" : "Stop", fmtPrix(stopAffiche), "etiq-orange");

  /* noms des zones : avant l'entrée et sur un dessin assez large (le trade terminé porte déjà ses étiquettes d'entrée et de sortie) */
  if (!compact && !reduit && avant) {
    const gz = (y, txt, cls) => svg.append(hs("text", { class: "etiq etiq-z " + cls, x: x1 - 6, y, "text-anchor": "end" }, txt));
    if (yE - y0 > 24) gz(y0 + 16, "Gain", "g");
    if (yS - yE > 20) gz((yE + yS) / 2 + 4, "Perte possible", "p");
    if (y1 - yS > 24) gz(yS + 17, "Sous le stop", "s");
  }

  if (!avant) {
    /* Un texte centré sur un point ne sort jamais du tracé : trop près d'un bord, il s'y aligne (largeur estimée à 0,56 em par caractère), et ne mord donc pas
       sur les étiquettes de prix de la marge de droite. */
    const placer = (x, texte) => {
      const demi = (texte.length * taille * 0.56) / 2;
      if (x - demi < x0) return { x: x0, "text-anchor": "start" };
      if (x + demi > x1 - 2) return { x: x1 - 2, "text-anchor": "end" };
      return { x, "text-anchor": "middle" };
    };
    /* Si la sortie est au-dessus de l'entrée, « Entrée » passe sous son point et « Sortie » au-dessus du sien : les deux étiquettes s'écartent l'une de l'autre. */
    const sortieHaute = !!t.sortie && t.prix_entree != null && t.sortie.prix > t.prix_entree;
    const borner = (y) => Math.min(bas, Math.max(haut, y)); // le texte reste entier dans le dessin, même pour un point collé au bord
    const dessus = (y) => borner(y - Math.round(8 + taille * 0.3)), dessous = (y) => borner(y + Math.round(8 + taille * 0.72));
    const xc = X(ic);
    svg.append(hs("line", { class: "rep", x1: xc, x2: xc, y1: y0, y2: y1 }));
    if (!compact) svg.append(hs("text", { class: "etiq", y: H - Math.round(taille * 0.3), ...placer(xc, "Proposition") }, "Proposition"));
    if (Number.isInteger(S.i_entree) && t.prix_entree != null) {
      svg.append(hs("circle", { class: "pt-entree", cx: X(S.i_entree), cy: Y(t.prix_entree), r: 5.5 }));
      if (!compact) svg.append(hs("text", { class: "etiq etiq-halo", y: (sortieHaute ? dessous : dessus)(Y(t.prix_entree)), ...placer(X(S.i_entree), "Entrée") }, "Entrée"));
    }
    if (Number.isInteger(S.i_sortie) && t.sortie) {
      svg.append(hs("circle", { class: "pt-sortie", cx: X(S.i_sortie), cy: Y(t.sortie.prix), r: 5.5 }));
      if (!compact) svg.append(hs("text", { class: "etiq etiq-halo", y: (sortieHaute ? dessus : dessous)(Y(t.sortie.prix)), ...placer(X(S.i_sortie), "Sortie") }, "Sortie"));
    } else if (Number.isInteger(S.i_sortie) && t.statut === "expiree" && !compact) {
      svg.append(hs("text", { class: "etiq etiq-halo", y: y0 + Math.round(taille * 0.8), ...placer(X(S.i_sortie), "Expirée") }, "Expirée"));
    }
  } else {
    /* triangle du prix simulé (à la frontière entre le passé et les zones) et cercle du prix testé */
    const tri = hs("path", { class: "direct-marque", d: "" });
    const teste = hs("circle", { class: "teste", r: 6, cx: zx + pas * (futur / 2), cy: -30 });
    svg.append(tri, teste);
    const borne = (p) => Math.min(y1 - 4, Math.max(y0 + 4, Y(p)));
    svg.majDirect = (p) => { const y = borne(p); tri.setAttribute("d", `M${zx - 12} ${y - 6.5}L${zx} ${y}L${zx - 12} ${y + 6.5}Z`); };
    svg.majTeste = (p) => teste.setAttribute("cy", p === null || p === undefined ? -30 : borne(p));
    if (o.direct !== undefined) svg.majDirect(o.direct);
    if (o.prixTeste !== undefined && o.prixTeste !== null) svg.majTeste(o.prixTeste);
  }
  return svg;
}

/* Résultat cumulé en R, trade après trade. */
function graphiqueCourbe(b) {
  const pts = b.courbe || [];
  const W = LARGEUR_DESSIN, H = 220, taille = tailleDuTexte(largeurDuDessin(true));
  const g = Math.max(48, Math.round(taille * 3.6)), d = 16, hh = Math.max(14, Math.round(taille * 0.8)), bb = Math.max(26, Math.round(taille * 1.3));
  const id = nouvelId("c");
  const total = pts.length ? pts[pts.length - 1].cum : 0;
  const svg = hs("svg", { class: "graphique", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-labelledby": id });
  svg.style.setProperty("--taille-etiq", taille + "px");
  svg.append(hs("title", { id }, `Résultat cumulé en R, trade après trade : ${Math.max(0, pts.length - 1)} trades terminés, total ${fmtR(total)}.`));
  if (pts.length < 2) {
    svg.append(hs("text", { class: "etiq", x: W / 2, y: H / 2, "text-anchor": "middle" }, "Aucun trade terminé sur cette période."));
    return svg;
  }
  const vals = pts.map((p) => p.cum);
  let lo = Math.min(0, ...vals), hi = Math.max(0, ...vals);
  if (hi - lo < 1) { hi += 0.5; lo -= 0.5; }
  const n = pts.length - 1;
  const X = (i) => g + ((W - g - d) * i) / n;
  const Y = (v) => H - bb - ((v - lo) / (hi - lo)) * (H - bb - hh);
  for (const v of new Set([lo, 0, hi])) {
    svg.append(hs("line", { class: v === 0 ? "ligne-zero" : "grille", x1: g, x2: W - d, y1: Y(v), y2: Y(v) }),
      hs("text", { class: "etiq", x: g - 6, y: Y(v) + Math.round(taille * 0.35), "text-anchor": "end" }, fmtNombre(v, Math.abs(v) < 10 ? 1 : 0)));
  }
  svg.append(hs("path", { class: "courbe", d: pts.map((p, k) => (k ? "L" : "M") + X(p.i).toFixed(1) + " " + Y(p.cum).toFixed(1)).join(" ") }));
  const dernier = pts[pts.length - 1];
  svg.append(hs("circle", { class: "pt-entree", cx: X(dernier.i), cy: Y(dernier.cum), r: 5 }),
    hs("text", { class: "etiq etiq-halo", x: X(dernier.i) - 8, y: Y(dernier.cum) - Math.round(8 + taille * 0.3), "text-anchor": "end" }, fmtR(dernier.cum)),
    hs("text", { class: "etiq", x: g, y: H - Math.round(taille * 0.3) }, "Début"), hs("text", { class: "etiq", x: W - d, y: H - Math.round(taille * 0.3), "text-anchor": "end" }, pluriel(n, "trade", "trades")));
  return svg;
}
