/* Écran de bienvenue : le logo seul, plein écran, au lancement.
   Le dessin, la durée et la disparition sont dans app.css : l'écran s'efface seul, même si ce fichier ne se charge pas.
   Ici : un toucher ou Échap le fait passer, un navigateur piloté (tests, contrôles) ne l'attend pas, et il est retiré de la page une fois fini. */
(function () {
  "use strict";
  const ecran = document.getElementById("bienvenue");
  if (!ecran) return;
  let minuteur = 0;

  function retirer() {
    clearTimeout(minuteur);
    document.removeEventListener("keydown", surTouche);
    if (ecran.parentNode) ecran.parentNode.removeChild(ecran);
  }
  function surTouche(e) { if (e.key === "Escape") retirer(); }

  if (navigator.webdriver === true) { retirer(); return; } // navigateur piloté par un programme : rien à attendre
  // Le retrait se fait au « click » (après le toucher) et non au début du toucher : le clic tombe ainsi sur l'écran de bienvenue
  // et ne se retrouve pas sur le bouton qui était dessous.
  ecran.addEventListener("click", retirer);
  ecran.addEventListener("animationend", (e) => { if (e.target === ecran) retirer(); });
  document.addEventListener("keydown", surTouche);
  minuteur = setTimeout(retirer, 3500); // filet : si les animations sont coupées ou suspendues, l'écran ne reste jamais
})();
