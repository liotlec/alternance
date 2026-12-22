/* Le bureau du rat : il tape quand tu ecris, se rejouit quand tu cherches, et la lampe change le theme. */
"use strict";
(() => {
  const scene = document.getElementById("scene"), form = document.getElementById("search-form");
  let calm = 0;
  const act = (name, ms) => { scene.classList.add(name); clearTimeout(calm); calm = setTimeout(() => scene.classList.remove("typing", "happy"), ms); };
  form.addEventListener("input", () => act("typing", 320));
  form.addEventListener("submit", () => act("happy", 520));
  document.getElementById("lamp").addEventListener("click", () => document.getElementById("theme-toggle").click());
  // hors de l'ecran, le rat se repose : aucune animation ne tourne pour rien
  new IntersectionObserver(([e]) => scene.classList.toggle("rest", !e.isIntersecting)).observe(scene);
})();