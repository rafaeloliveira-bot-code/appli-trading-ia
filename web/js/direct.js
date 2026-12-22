"use strict";
/* Prix « en direct » : SIMULÉ (marche aléatoire reproductible, graine = identifiant du trade).
   Une mise à jour par seconde au plus, arrêtée quand la page est cachée ou en pause. Ne modifie jamais l'entrée ni le stop. */
const DIRECTS = new Map();

class Direct {
  constructor(t, depart) {
    this.t = t;
    this.depart = depart;
    this.p = depart;
    this.pause = false;
    this.rng = mulberry32(hashTexte("direct:" + t.id));
    this.sigma = Math.min(0.004, Math.max(0.0004, ((t.atr || depart * 0.04) / depart) * 0.02));
    this.abonnes = new Set();
  }
  normal() { return Math.sqrt(-2 * Math.log(1 - this.rng())) * Math.cos(2 * Math.PI * this.rng()); }
  pas() {
    const rappel = ((this.depart - this.p) / this.depart) * 0.02; // rappel doux vers le prix du calcul
    this.p = Math.max(this.depart * 0.7, Math.min(this.depart * 1.3, this.p * (1 + this.sigma * this.normal() + rappel)));
    this.diffuser();
  }
  diffuser() {
    for (const f of [...this.abonnes]) {
      if (!f.el.isConnected) { this.abonnes.delete(f); continue; }
      f.maj(this.p, this.pause);
    }
  }
  abonner(el, maj) { this.abonnes.add({ el, maj }); maj(this.p, this.pause); }
  basculer() { this.pause = !this.pause; this.diffuser(); }
}

/* Avec des données réelles, aucun prix n'est inventé : le « direct » reste figé au prix du calcul (pas de marche aléatoire, pas de ligne « prix simulé »). */
class DirectFixe extends Direct {
  pas() {}
  basculer() {}
}

function directDe(t) {
  if (!DIRECTS.has(t.id)) DIRECTS.set(t.id, new (estFictif() ? Direct : DirectFixe)(t, t.prix_au_calcul || t.entree));
  return DIRECTS.get(t.id);
}

setInterval(() => {
  if (document.hidden) return;
  for (const d of DIRECTS.values()) if (!d.pause && d.abonnes.size) d.pas();
}, 1000);

/* Ligne « prix simulé » : point, étiquette, prix, écart à l'entrée, bouton Pause / Reprendre. Pas d'aria-live : le prix ne s'annonce pas. */
function ligneDirect(t) {
  if (!estFictif()) return null;
  const d = directDe(t);
  const prix = h("span", { class: "prix-direct" });
  const ecart = h("span", { class: "discret petit" });
  const bouton = h("button", { type: "button", class: "bouton-mini", "aria-pressed": "false", onclick: () => d.basculer() }, "Pause");
  const el = h("div", { class: "direct" }, h("span", { class: "point-direct", "aria-hidden": "true" }),
    h("span", { class: "etiq-direct" }, "Prix simulé"), prix, ecart, bouton);
  d.abonner(el, (p, pause) => {
    prix.textContent = fmtPrix(p);
    const e = (p - t.entree) / t.entree;
    ecart.textContent = Math.abs(e) < 0.0005 ? "à l'entrée" : fmtPct(Math.abs(e), 1) + (e > 0 ? " au-dessus de l'entrée" : " sous l'entrée");
    bouton.textContent = pause ? "Reprendre" : "Pause";
    bouton.setAttribute("aria-pressed", pause ? "true" : "false");
    el.classList.toggle("en-pause", pause);
  });
  return el;
}
