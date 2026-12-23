/* liotlec alternative · interface (recherche, filtres, panneau de detail, favoris) */
(() => {
  "use strict";

  /* ================================================================ outils */
  const $ = (sel, el = document) => el.querySelector(sel);
  const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
  const root = document.documentElement;
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const wide = matchMedia("(min-width: 1100px)");   // liste + panneau de detail cote a cote
  const DEFAULT_TITLE = document.title;

  const icon = (name, cls = "") => `<svg class="i${cls ? " " + cls : ""}" aria-hidden="true"><use href="#i-${name}"/></svg>`;
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
  const fold = (s) => String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const fmtInt = (n) => Number(n || 0).toLocaleString("fr-FR");
  const fmtKm = (d) => `${d < 10 ? String(Math.round(d * 10) / 10).replace(".", ",") : Math.round(d)} km`;
  const hashStr = (s) => { let h = 0; for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) >>> 0; return h; };
  const DISTANCES = [10, 20, 30, 50, 100, 150, 200, 300, 500];
  const parseDist = (v) => (v === "all" ? "all" : DISTANCES.includes(+v) ? +v : 30);

  // transitions animees entre l'accueil et les resultats (View Transitions API, si disponible)
  const canAnimate = () => !!document.startViewTransition && !reduceMotion.matches;
  function transition(fn) {
    if (canAnimate()) {
      try {
        const t = document.startViewTransition(fn);
        // fenetre redimensionnee ou onglet cache pendant l'animation : elle est coupee, l'affichage est quand meme fait
        t.ready.catch(() => {});
        return t;
      } catch { /* repli */ }
    }
    fn();
    return null;
  }

  const DOMAIN_META = {
    dev: { icon: "code", hue: 258, short: "Dev", sub: "Web, logiciel, mobile", label: "Développement web & logiciel" },
    sysres: { icon: "cloud", hue: 214, short: "DevOps & cloud", sub: "Cloud, infra, réseaux", label: "DevOps, cloud & réseaux" },
    data: { icon: "sparkles", hue: 188, short: "Data & IA", sub: "Data science, ML, IA", label: "Data & IA" },
    cyber: { icon: "shield", hue: 152, short: "Cyber", sub: "SOC, pentest, sécurité", label: "Cybersécurité" },
    game: { icon: "gamepad", hue: 322, short: "Jeu vidéo", sub: "Gameplay, moteurs, 3D", label: "Jeu vidéo & 3D", badge: "Studios" },
    embedded: { icon: "cpu", hue: 32, short: "Embarqué", sub: "Firmware, IoT, kernel", label: "Embarqué & bas niveau" },
  };
  // espace jeu video : specialites = mots-cles (le serveur connait aussi leurs equivalents anglais)
  // les 6 premieres sont aussi les tuiles de l'accueil
  const GAME_TOPICS = [
    { q: "gameplay", icon: "gamepad", hue: 322, short: "Gameplay", label: "Gameplay", sub: "Personnages, règles du jeu" },
    { q: "moteur", icon: "cpu", hue: 32, short: "Moteur", label: "Moteur de jeu", sub: "C++, performances" },
    { q: "rendu", icon: "sparkles", hue: 188, short: "Rendu", label: "Rendu & shaders", sub: "GPU, lumière, effets" },
    { q: "réseau", icon: "cloud", hue: 214, short: "Online", label: "Online & réseau", sub: "Multijoueur, serveurs" },
    { q: "outils", icon: "code", hue: 258, short: "Outils", label: "Outils & pipeline", sub: "Éditeurs, automatisation" },
    { q: "qa", icon: "shield", hue: 152, short: "QA & tests", label: "QA & tests", sub: "Qualité, tests automatisés" },
    { q: "unity", icon: "layers", hue: 232, short: "Unity" },
    { q: "unreal", icon: "layers", hue: 286, short: "Unreal" },
    { q: "ia", icon: "sparkle", hue: 176, short: "IA" },
    { q: "data", icon: "target", hue: 52, short: "Data" },
  ];
  const NO_CONTACT = new Set(["studios", "companies", "afjv"]);   // sources qui ne publient ni telephone ni mail
  const FRENCH_SPEAKING = ["be", "ch", "ca"];

  const state = {
    q: "", loc: null, distance: 30, domain: "", contrat: "apprentissage",
    contactOnly: false, published: false, newOnly: false,
    mine: "", trackFilter: "",               // mine : "favs" (favoris), "track" (suivi) ou "alerts" (alertes) a la place des resultats
      // published : sans les entreprises a contacter
    page: 0, offers: [], total: 0, spont: 0, partial: false, hasMore: false, elapsed: 0,
    scope: "fr", country: "de", city: "", cityFor: "", kind: "stage",
    zone: "fr", zones: {}, gkind: "stage", gkinds: {},   // espace jeu video (gkinds : nombre d'offres par type)
    lastSources: [], missing: [], hiddenSources: new Set(),
    sort: "", sorted: "date",                // sort : tri choisi ("" : automatique) ; sorted : ordre donne par le serveur
    domains: {}, countries: {}, coverage: {}, status: null,
    view: [], selectedId: null, animateFrom: 0, reqId: 0, error: "", searched: false,
  };

  /* ================================================================ petits utilitaires d'affichage */
  function toast(msg, ic = "check") {
    const el = $("#toast"), host = document.activeElement?.closest("dialog[open]") || $("dialog[open]") || document.body;
    if (el.parentNode !== host) { el.classList.remove("show"); host.append(el); el.getBoundingClientRect(); }   // sinon cache derriere la fenetre
    el.innerHTML = `${icon(ic)}<span>${esc(msg)}</span>`;
    el.classList.add("show");
    clearTimeout(toast.t);
    toast.t = setTimeout(() => el.classList.remove("show"), 2300);
  }

  const toDate = (iso) => { const d = iso ? new Date(iso) : null; return d && !isNaN(d) ? d : null; };
  function relDate(iso) {
    const d = toDate(iso);
    if (!d) return "";
    const days = Math.floor((Date.now() - d.getTime()) / 86400000);
    if (days <= 0) return "Aujourd'hui";
    if (days === 1) return "Hier";
    if (days < 7) return `Il y a ${days} j`;
    if (days < 31) return `Il y a ${Math.floor(days / 7)} sem.`;
    const opts = { day: "numeric", month: "short" };
    if (d.getFullYear() !== new Date().getFullYear()) opts.year = "numeric";
    return d.toLocaleDateString("fr-FR", opts);
  }
  const fullDate = (iso) => { const d = toDate(iso); return d ? d.toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" }) : ""; };
  const isFresh = (iso) => { const d = toDate(iso); return !!d && Date.now() - d.getTime() < 3 * 86400000; };

  // surligne les mots cherches (insensible aux accents et a la casse)
  function highlight(text, q) {
    const html = esc(text);
    const words = String(q || "").split(/\s+/).filter((w) => w.length > 1);
    if (!words.length) return html;
    const folded = fold(html);
    const marks = [];
    for (const w of words) {
      const fw = fold(esc(w));
      let i = folded.indexOf(fw);
      while (i !== -1) { marks.push([i, i + fw.length]); i = folded.indexOf(fw, i + fw.length); }
    }
    if (!marks.length) return html;
    marks.sort((a, b) => a[0] - b[0]);
    let out = "", pos = 0;
    for (const [s, e] of marks) {
      if (s < pos) continue;
      if (html.lastIndexOf("&", s) > html.lastIndexOf(";", s)) continue;   // ne coupe pas une entite HTML
      out += html.slice(pos, s) + "<mark>" + html.slice(s, e) + "</mark>";
      pos = e;
    }
    return out + html.slice(pos);
  }
  const linkify = (html) => html.replace(/\bhttps?:\/\/[^\s<>"]+[^\s<>".,;:!?)\]]/g,
    (u) => `<a href="${u}" target="_blank" rel="noopener noreferrer">${u}</a>`);

  const isSpont = (o) => o.contract === "Candidature spontanée";
  // entreprise qui prend des alternants sans offre publiee : on affiche son nom a la place du titre
  // (les studios de jeu video, eux, publient une vraie annonce de candidature libre)
  const byCompany = (o) => isSpont(o) && !NO_CONTACT.has(o.source);
  // "Apprentissage / Professionnalisation" -> "Apprentissage ou pro" (etiquette courte des cartes)
  const shortContract = (c) => {
    const f = fold(c);
    if (f.includes("apprentissage") && f.includes("professionnalisation")) return "Apprentissage ou pro";
    return f.trim() === "professionnalisation" ? "Contrat pro" : c;
  };
  const displayTitle = (o) => (byCompany(o) ? o.company : o.title);
  const hasContact = (o) => !!(o.contact && (o.contact.phone || o.contact.email));
  // "8 RUE X 75008 PARIS" -> "Paris (75)"
  function shortPlace(o) {
    const loc = String(o.location || "").trim();
    const m = loc.match(/\b(\d{5})\s+([^\d,]+?)\s*$/);
    if (m) return `${m[2].toLowerCase().replace(/(^|[\s'-])\S/g, (c) => c.toUpperCase())} (${m[1].slice(0, 2)})`;
    return loc || "Lieu non précisé";
  }
  function initials(name) {
    const words = String(name || "").replace(/[^\p{L}\p{N}\s&'-]/gu, " ").split(/[\s&'-]+/).filter(Boolean);
    if (!words.length) return "?";
    return (words[0][0] + (words.length > 1 ? words[1][0] : words[0][1] || "")).toUpperCase();
  }
  function avatarHtml(o, big = false) {
    const name = String(o.company || "?").trim();
    const img = o.logo ? `<img src="${esc(o.logo)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : "";
    return `<span class="avatar${big ? " lg" : ""}" style="--h:${hashStr(name) % 360}" aria-hidden="true">${esc(initials(name))}${img}</span>`;
  }

  /* ================================================================ theme */
  const THEME_KEY = "liotlec:theme";
  const syncThemeMeta = () => $('meta[name="theme-color"]').setAttribute("content", root.dataset.theme === "light" ? "#dad5fb" : "#1f1946");
  // Les couleurs changent d'un coup, sous un voile de l'ancienne couleur qui s'efface : seule son opacite est animee.
  // (un cercle qui s'ouvre, ou des centaines d'elements qui changent de couleur chacun a leur rythme, figeaient la page)
  $("#theme-toggle").addEventListener("click", () => {
    const next = root.dataset.theme === "light" ? "dark" : "light";
    try { localStorage.setItem(THEME_KEY, next); } catch { /* stockage indisponible */ }
    $(".theme-veil")?.remove();
    if (!reduceMotion.matches) {
      const veil = document.createElement("div");
      veil.className = "theme-veil";
      veil.style.background = getComputedStyle(document.body).backgroundColor;
      veil.addEventListener("animationend", () => veil.remove());
      document.body.append(veil);
    }
    root.classList.add("theme-swap");
    root.dataset.theme = next;
    syncThemeMeta();
    requestAnimationFrame(() => requestAnimationFrame(() => root.classList.remove("theme-swap")));
  });

  // hauteur de l'en-tete (pour coller le panneau de detail juste dessous)
  const topEl = $("#top");
  new ResizeObserver(() => root.style.setProperty("--header-h", `${topEl.offsetHeight}px`)).observe(topEl);

  // halo qui suit la souris sur les cartes : souris seulement, au plus une mise a jour par image
  if (matchMedia("(hover: hover) and (pointer: fine)").matches) {
    let glowEl = null, glowX = 0, glowY = 0, glowRaf = 0;
    document.addEventListener("pointermove", (e) => {
      glowEl = e.target.closest?.(".card, .dtile, .feature") || null;
      if (!glowEl || glowRaf) { glowX = e.clientX; glowY = e.clientY; return; }
      glowX = e.clientX; glowY = e.clientY;
      glowRaf = requestAnimationFrame(() => {
        glowRaf = 0;
        if (!glowEl) return;
        const r = glowEl.getBoundingClientRect();
        glowEl.style.setProperty("--mx", `${Math.round(glowX - r.left)}px`);
        glowEl.style.setProperty("--my", `${Math.round(glowY - r.top)}px`);
      });
    }, { passive: true });
  }

  /* ================================================================ favoris */
  const FAV_KEY = "liotlec:favoris";
  const OLD_FAV_KEY = "alterno:favoris";   // ancien nom du site
  let account = null;                      // compte connecte (voir account.js) : ses favoris sont alors sur le serveur
  function browserFavs() {
    try { return new Map(JSON.parse(localStorage.getItem(FAV_KEY) || localStorage.getItem(OLD_FAV_KEY) || "[]").map((o) => [o.id, o])); }
    catch { return new Map(); }
  }
  let favs = browserFavs();
  function saveFavs() {
    if (!account) {
      try { localStorage.setItem(FAV_KEY, JSON.stringify([...favs.values()])); } catch { /* stockage plein ou bloque */ }
    }
    const b = $("#fav-count");
    b.textContent = favs.size;
    b.hidden = !favs.size;
  }
  const isFavs = () => state.mine === "favs", isTrack = () => state.mine === "track", isAlerts = () => state.mine === "alerts";
  const findOffer = (id) => (isAlerts() && alerts.offer(id)) || state.offers.find((o) => o.id === id) || favs.get(id) || track.offer(id) || alerts.offer(id);
  function toggleFav(id) {
    const found = findOffer(id);
    if (!found) return;
    const { match, ...o } = found;         // le score depend du profil du moment : pas enregistre
    const adding = !favs.has(id);
    if (adding) favs.set(id, o); else favs.delete(id);
    saveFavs();
    if (account) {
      window.liotlec.saveFavs(adding ? { add: [o] } : { remove: id }).catch((err) => {
        if (account) { if (adding) favs.delete(id); else favs.set(id, o); saveFavs(); renderResults(); refreshDetail(); }
        toast(err.message, "info");
      });
    }
    toast(adding ? "Ajouté aux favoris" : "Retiré des favoris", "star");
    renderResults();
    refreshDetail();
    if (adding) $$(`[data-fav-id="${CSS.escape(id)}"]`).forEach((b) => b.classList.add("pop"));
  }
  // connexion, deconnexion ou profil modifie
  function setAccount(acc) {
    const arriving = acc && !account;
    account = acc;
    if (acc) {
      favs = new Map(acc.favs.map((o) => [o.id, o]));
      const local = browserFavs();
      if (arriving && local.size) {        // favoris ajoutes avant de se connecter : ils rejoignent le compte
        local.forEach((o, id) => { if (!favs.has(id)) favs.set(id, o); });
        acc.favs = [...favs.values()];
        window.liotlec.saveFavs({ add: [...local.values()] })
          .then(() => { localStorage.removeItem(FAV_KEY); localStorage.removeItem(OLD_FAV_KEY); })
          .catch((err) => toast(err.message, "info"));
      }
    } else favs = browserFavs();
    track.setAccount(acc, arriving);
    alerts.setAccount(acc);
    saveFavs();
    syncTrack();
    renderMySearch();
    // le score vient du serveur : nouveau profil, nouvelle recherche
    const me = acc ? JSON.stringify([acc.profile.skills, acc.prefs]) : "", rescored = setAccount.me !== undefined && setAccount.me !== me;
    setAccount.me = me;
    if (arriving && isResults() && state.error) runSearch({ push: false, animate: false });      // recherche en attente de la connexion
    else if (rescored && isResults() && !state.mine && state.searched && inFrance()) runSearch({ push: false, animate: false });
    else if (state.mine || (isResults() && state.offers.length)) renderResults();   // pas pendant un premier chargement
    refreshDetail();
    mail.refresh();
  }
  const syncMine = () => {
    $("#fav-only").setAttribute("aria-pressed", String(isFavs()));
    $("#track-only").setAttribute("aria-pressed", String(isTrack()));
    $("#alert-only").setAttribute("aria-pressed", String(isAlerts()));
  };

  /* ================================================================ suivi des candidatures, nouvelles offres (voir track.js) */
  const news = window.liotlecNews();
  const track = window.liotlecTrack({
    icon, esc, toast,
    changed() { syncTrack(); renderMySearch(); if (isResults()) renderResults(); refreshDetail(); },
  });
  // alertes sur les nouvelles offres (voir alerts.js)
  const alerts = window.liotlecAlerts({
    $, icon, esc, toast,
    showing: () => isAlerts(),
    changed() { syncAlertAdd(); renderMySearch(); if (isAlerts()) { renderResults(); refreshDetail(); } },
    // recherche affichee, au format de "Ma recherche"
    current: () => ({ name: `${contextLabel()} · ${isGame() ? (state.gkind === "alt" ? "alternance" : "alternance et stages") : CONTRAT_LABEL[state.contrat]}`,
      search: { q: state.q, domain: isGame() ? "game" : state.domain, contrat: isGame() ? (state.gkind === "alt" ? "apprentissage" : "stage") : state.contrat,
        distance: state.loc ? state.distance : "all", loc: state.loc && { ...state.loc, lat: +state.loc.lat, lon: +state.loc.lon } } }),
    run(p) { if (p.domain === "game") state.gkind = p.contrat === "stage" ? "stage" : "alt"; syncKind(); searchWith(p); },
  });
  function syncAlertAdd() {
    const b = $("#alert-add"), on = !!alerts.active();
    b.setAttribute("aria-pressed", String(on));
    $("span", b).textContent = on ? "Alerte active" : "M'alerter";
  }
  // message de candidature ou de relance (voir mail.js)
  const mail = window.liotlecMail({ $, icon, esc, toast, track, account: () => account, foreign: (o) => !!o.country && o.country !== "fr" && !FRENCH_SPEAKING.includes(o.country) });
  // traduction des descriptions (voir translate.js) : seule la carte "Description" est redessinee
  const translate = window.liotlecTranslate({
    icon,
    render: (text) => linkify(highlight(text, state.q)),
    changed() {
      const el = $("#detail-body [data-desc]"), o = el && findOffer(state.selectedId);
      if (o) el.innerHTML = translate.html(o);
    },
  });
  function syncTrack() {
    const due = track.count("due"), b = $("#track-count"), label = `Mon suivi de candidatures${due ? ` : ${due} à relancer` : ""}`;
    b.textContent = due;
    b.hidden = !due;
    $("#track-only").title = label;
    $("#track-only").setAttribute("aria-label", label);
  }

  /* ================================================================ communes (geo.api.gouv.fr) */
  const ONLINE = "online" in document.documentElement.dataset;      // site en ligne (online.py), ou sur ce PC
  const NO_SERVER = ONLINE ? "Le site ne répond pas. Vérifie ta connexion, puis réessaie." : "Le serveur ne répond pas. Vérifie que la fenêtre de lancer.bat est bien ouverte, puis réessaie.";
  const GEO = "https://geo.api.gouv.fr/communes";
  const GEO_FIELDS = "fields=nom,code,codesPostaux,centre,departement&format=json";
  const locInput = $("#loc"), suggest = $("#loc-suggest");
  let suggestions = [], activeIdx = -1, geoSeq = 0;

  async function fetchCommunes(text) {
    const t = text.trim();
    if (t.length < 2) return [];
    const param = /^\d{5}$/.test(t) ? `codePostal=${t}` : `nom=${encodeURIComponent(t)}&boost=population`;
    const res = await fetch(`${GEO}?${param}&${GEO_FIELDS}&limit=6`);
    if (!res.ok) return [];
    return (await res.json()).map(toLoc);
  }
  function toLoc(c) {
    const [lon, lat] = c.centre?.coordinates || [];
    return { nom: c.nom, code: c.code, cp: (c.codesPostaux || [])[0] || "", dep: c.departement?.nom || "", lat, lon };
  }
  const locLabel = (l) => (l.cp ? `${l.nom} (${l.cp.slice(0, 2)})` : l.nom);

  function renderSuggest() {
    if (!suggestions.length) {
      suggest.hidden = true;
      locInput.setAttribute("aria-expanded", "false");
      locInput.removeAttribute("aria-activedescendant");
      return;
    }
    suggest.innerHTML = suggestions.map((s, i) =>
      `<li role="option" id="sug-${i}" data-i="${i}" aria-selected="${i === activeIdx}"><span class="s-ic">${icon("pin")}</span><b>${esc(s.nom)}</b><small>${esc(s.cp)}${s.dep ? " · " + esc(s.dep) : ""}</small></li>`).join("");
    suggest.hidden = false;
    locInput.setAttribute("aria-expanded", "true");
    if (activeIdx >= 0) locInput.setAttribute("aria-activedescendant", `sug-${activeIdx}`);
    else locInput.removeAttribute("aria-activedescendant");
  }
  function pickLoc(l) {
    state.loc = l;
    locInput.value = l ? locLabel(l) : "";
    suggestions = []; activeIdx = -1; renderSuggest();
  }
  locInput.addEventListener("input", debounce(async () => {
    state.loc = null;
    const seq = ++geoSeq;
    const list = await fetchCommunes(locInput.value).catch(() => []);
    if (seq !== geoSeq) return;   // une frappe plus recente a deja relance la recherche
    suggestions = list; activeIdx = -1; renderSuggest();
  }, 160));
  locInput.addEventListener("keydown", (e) => {
    if (suggest.hidden) return;
    if (e.key === "ArrowDown") { activeIdx = (activeIdx + 1) % suggestions.length; renderSuggest(); e.preventDefault(); }
    else if (e.key === "ArrowUp") { activeIdx = (activeIdx - 1 + suggestions.length) % suggestions.length; renderSuggest(); e.preventDefault(); }
    else if (e.key === "Enter" && activeIdx >= 0) { pickLoc(suggestions[activeIdx]); e.preventDefault(); runSearch(); }
    else if (e.key === "Escape") { suggestions = []; renderSuggest(); e.stopPropagation(); }
  });
  suggest.addEventListener("mousedown", (e) => {
    const li = e.target.closest("li");
    if (li) { e.preventDefault(); pickLoc(suggestions[+li.dataset.i]); runSearch(); }
  });
  locInput.addEventListener("blur", () => setTimeout(() => { suggestions = []; renderSuggest(); }, 120));

  $("#geoloc").addEventListener("click", () => {
    if (!navigator.geolocation) return toast("Géolocalisation indisponible", "info");
    toast("Localisation en cours…", "locate");
    navigator.geolocation.getCurrentPosition(async (pos) => {
      const { latitude, longitude } = pos.coords;
      try {
        const res = await fetch(`${GEO}?lat=${latitude}&lon=${longitude}&${GEO_FIELDS}&limit=1`);
        const [c] = await res.json();
        if (!c) throw new Error();
        pickLoc(toLoc(c));
        toast(`Autour de ${c.nom}`, "pin");
        runSearch();
      } catch { toast("Commune introuvable", "info"); }
    }, () => toast("Localisation refusée", "info"), { timeout: 10000 });
  });

  /* ================================================================ filtres */
  const isGame = () => state.scope === "game";
  // en France : ville + rayon ; a l'etranger : pays + ville
  const inFrance = () => state.scope === "fr" || (isGame() && state.zone === "fr");

  // raccourcis : metiers de 42, ou specialites du jeu video dans son espace
  const chipHtml = (m, attr, on, title) =>
    `<button type="button" class="chip${m.all ? " all" : ""}${on ? " on" : ""}" ${attr} style="--h:${m.hue}" aria-pressed="${on}" title="${esc(title)}">${icon(m.icon)}${esc(m.short)}</button>`;
  const tileHtml = (m, attr, i) => `<button type="button" class="dtile" ${attr} style="--h:${m.hue};--i:${i}">
      <span class="dtile-ic">${icon(m.icon)}</span><b>${esc(m.label)}</b><small>${esc(m.sub || "")}</small>${m.badge ? `<span class="dtile-badge">${esc(m.badge)}</span>` : icon("arrow-up-right", "go-ic")}</button>`;
  const domainMeta = (k, label) => ({ icon: "grid", hue: 250, short: label, ...DOMAIN_META[k], label });

  function renderChips() {
    const all = { icon: "grid", hue: 250, short: "Tous", all: true };
    const q = fold($("#q").value.trim());
    $("#domain-chips").innerHTML = isGame()
      ? chipHtml(all, 'data-topic=""', !q, "Tous les métiers techniques") +
        GAME_TOPICS.map((t) => chipHtml(t, `data-topic="${esc(t.q)}"`, q === fold(t.q), t.label || t.short)).join("")
      : chipHtml(all, 'data-domain=""', !state.domain, "Tous les métiers 42") +
        Object.entries(state.domains).filter(([k]) => k !== "game")   // le jeu video a son propre espace, juste a cote
          .map(([k, label]) => chipHtml(domainMeta(k, label), `data-domain="${esc(k)}"`, state.domain === k, label)).join("");
  }
  function renderTiles() {
    const box = $("#home-domains"), set = isGame() ? "game" : "42";
    if (box.dataset.set === set) return;
    box.classList.toggle("swap", !!box.dataset.set);   // changement d'espace : apparition plus rapide
    box.dataset.set = set;
    box.innerHTML = isGame()
      ? GAME_TOPICS.slice(0, 6).map((t, i) => tileHtml(t, `data-topic="${esc(t.q)}"`, i)).join("")
      : Object.entries(state.domains).map(([k, label], i) => tileHtml(domainMeta(k, label), `data-domain="${esc(k)}"`, i)).join("");
  }
  function pickShortcut(e) {
    const b = e.target.closest("[data-domain], [data-topic]");
    if (!b) return;
    if ("topic" in b.dataset) $("#q").value = b.dataset.topic;
    else if (b.dataset.domain === "game") switchScope("game");
    else state.domain = b.dataset.domain;
    runSearch();
  }
  $("#domain-chips").addEventListener("click", pickShortcut);
  $("#home-domains").addEventListener("click", pickShortcut);
  // molette : fait defiler les raccourcis qui depassent (puis la page, une fois au bout)
  $("#domain-chips").addEventListener("wheel", (e) => {
    const el = e.currentTarget, before = el.scrollLeft;
    if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) return;
    el.scrollLeft += e.deltaY;
    if (el.scrollLeft !== before) e.preventDefault();
  }, { passive: false });

  const syncContrat = () => $$("[data-contrat]").forEach((b) => b.classList.toggle("on", b.dataset.contrat === state.contrat));
  const syncKind = () => {
    $$("[data-kind]").forEach((b) => b.classList.toggle("on", b.dataset.kind === state.kind));
    $$("[data-gkind]").forEach((b) => {
      const n = state.gkinds[b.dataset.gkind];
      b.classList.toggle("on", b.dataset.gkind === state.gkind);
      $(".n", b).textContent = n == null ? "" : fmtInt(n);
    });
  };
  const syncToggles = () => {
    $("#contact-only").setAttribute("aria-pressed", String(state.contactOnly));
    $("#published-only").setAttribute("aria-pressed", String(state.published));
  };
  // les studios ne publient pas de contact direct : ce filtre n'existe pas dans l'espace jeu video
  const contactFilter = () => state.contactOnly && !isTrack() && !isAlerts() && (isFavs() || !isGame());
  const newFilter = () => state.newOnly && !state.mine;
  $$("[data-contrat]").forEach((b) => b.addEventListener("click", () => {
    if (state.contrat === b.dataset.contrat) return;
    state.contrat = b.dataset.contrat; syncContrat(); runSearch();
  }));
  $$("[data-kind]").forEach((b) => b.addEventListener("click", () => {
    if (state.kind === b.dataset.kind) return;
    state.kind = b.dataset.kind; syncKind(); runSearch();
  }));
  function setGameKind(kind) {
    if (state.gkind === kind) return;
    state.gkind = kind; syncKind(); runSearch();
  }
  $$("[data-gkind]").forEach((b) => b.addEventListener("click", () => setGameKind(b.dataset.gkind)));
  $("#distance").addEventListener("change", (e) => {
    state.distance = parseDist(e.target.value);
    // toute la France : d'abord les offres les plus proches de la ville choisie
    if (state.distance === "all" && state.loc) state.sort = "distance";
    runSearch();
  });
  // tri : "faites pour toi" et "plus recentes" sont gardes d'une visite a l'autre
  const SORT_KEY = "liotlec:tri";
  const savedSort = () => { try { return ["date", "match"].find((s) => s === localStorage.getItem(SORT_KEY)) || ""; } catch { return ""; } };
  const autoSort = () => (state.distance === "all" && state.loc ? "distance" : savedSort());
  function syncSort() {
    $("#sort-box").hidden = !inFrance();
    $('#sort [value="distance"]').hidden = $('#sort [value="distance"]').disabled = !state.loc;
    $("#sort").value = state.sort === "distance" ? "distance" : state.sorted;
  }
  $("#sort").addEventListener("change", (e) => {
    const to = e.target.value, from = state.sort === "distance" ? "distance" : state.sorted;
    if (to === "match" && !account?.profile.skills) {
      syncSort();
      toast(account ? "Ajoute tes compétences pour trier selon ton profil" : "Crée ton compte pour trier selon ton profil", "target");
      return window.liotlec.openAccount(account ? "profile" : "register");
    }
    state.sort = to;
    if (to !== "distance") { try { localStorage.setItem(SORT_KEY, to); } catch { /* stockage indisponible */ } }
    if (to === "match" || from === "match") runSearch({ push: false, animate: false }); else { state.sorted = "date"; renderResults(); }
  });
  $("#contact-only").addEventListener("click", () => { state.contactOnly = !state.contactOnly; syncToggles(); renderResults(); });
  $("#published-only").addEventListener("click", () => { state.published = !state.published; syncToggles(); runSearch(); });
  $("#new-only").addEventListener("click", () => { state.newOnly = !state.newOnly; renderResults(); });
  $("#source-chips").addEventListener("click", (e) => {
    const step = e.target.closest("[data-track-filter]");
    if (step) { state.trackFilter = step.dataset.trackFilter; state.selectedId = null; return renderResults(); }
    const b = e.target.closest("[data-source]");
    if (!b) return;
    const id = b.dataset.source;
    if (state.hiddenSources.has(id)) state.hiddenSources.delete(id); else state.hiddenSources.add(id);
    renderResults();
  });
  // affiche les favoris ou le suivi a la place des resultats ; un deuxieme clic revient a la recherche
  function openMine(kind, filter = "") {
    state.mine = state.mine === kind && !filter ? "" : kind;
    state.trackFilter = filter;
    syncMine();
    closeSheet({ silent: true });
    state.selectedId = null;
    state.animateFrom = 0;
    if (!state.mine && !state.searched) { goHome(); return; }
    if (isAlerts()) alerts.load();
    setMode(true);
    window.scrollTo({ top: 0, behavior: "instant" });
    document.title = `${isFavs() ? "Mes favoris" : isTrack() ? "Mon suivi" : isAlerts() ? "Mes alertes" : contextLabel()} · liotlec alternative`;
    renderResults();
  }
  $("#fav-only").addEventListener("click", () => openMine("favs"));
  $("#track-only").addEventListener("click", () => openMine("track"));
  $("#alert-only").addEventListener("click", () => openMine("alerts"));

  /* ================================================================ espaces : France / International / Jeu vidéo */
  const SCOPES = {   // espace -> exemple affiche dans le champ de recherche
    fr: "Métier, techno, entreprise…", intl: "Métier, techno… (en anglais)", game: "Gameplay, moteur, studio…",
  };
  function setScope(scope) {
    state.scope = scope in SCOPES ? scope : "fr";
    $$("[data-scope]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.scope === state.scope)));
    $("#q").placeholder = SCOPES[state.scope];
    syncPlace();
    renderTiles();
    renderChips();
  }
  // champs de lieu affiches (voir les classes de <body> dans index.html)
  function syncPlace() {
    const cl = document.body.classList;
    for (const s of Object.keys(SCOPES)) cl.toggle(`scope-${s}`, s === state.scope);
    cl.toggle("use-loc", inFrance());
    cl.toggle("use-city", !inFrance());
    $("#city").placeholder = state.scope === "intl" && state.country === "remote" ? "Zone (ex. Europe)" : "Ville (optionnel)";
  }
  const placeCode = () => (state.scope === "intl" ? state.country : isGame() ? state.zone : "fr");
  function setZone(zone) {
    state.zone = zone in state.zones ? zone : "fr";
    $("#zone").value = state.zone;
  }
  function switchScope(scope) {
    // "gameplay", "moteur"... ne servent que dans l'espace jeu video
    if (isGame() && GAME_TOPICS.some((t) => fold(t.q) === fold($("#q").value.trim()))) $("#q").value = "";
    // on continue a chercher au meme endroit, si l'autre espace y a des offres
    if (scope === "game") setZone(state.scope === "fr" ? "fr" : state.zones[state.country] ? state.country : "world");
    else if (scope === "intl" && (state.coverage[state.zone] || []).length) $("#country").value = state.country = state.zone;
    setScope(scope);
    if (!inFrance() && state.cityFor !== placeCode()) $("#city").value = "";   // ville d'un autre pays
  }
  $$("[data-scope]").forEach((b) => b.addEventListener("click", () => {
    if (state.scope === b.dataset.scope) return;
    switchScope(b.dataset.scope);
    if (isResults()) runSearch();
    else if (!isGame()) (state.scope === "intl" ? $("#country") : locInput).focus();
    else if (wide.matches) $("#q").focus();
  }));
  $("#country").addEventListener("change", (e) => {
    state.country = e.target.value;
    $("#city").value = "";
    syncPlace();
    if (isResults()) runSearch();
  });
  $("#zone").addEventListener("change", (e) => {
    setZone(e.target.value);
    $("#city").value = "";
    syncPlace();
    if (isResults()) runSearch();
  });
  $("#city").addEventListener("input", () => { state.cityFor = placeCode(); });
  function renderZones() {
    const { fr = "France", world, ...others } = state.zones;
    const opt = ([c, n]) => `<option value="${esc(c)}">${esc(n)}</option>`;
    $("#zone").innerHTML = opt(["fr", fr]) + (world ? opt(["world", world]) : "") +
      `<optgroup label="Par pays">${Object.entries(others).map(opt).join("")}</optgroup>`;
    $("#zone").value = state.zone;
  }
  function renderCountries() {
    const live = [], later = [];
    for (const [code, name] of Object.entries(state.countries)) ((state.coverage[code] || []).length ? live : later).push([code, name]);
    const opt = ([c, n]) => `<option value="${esc(c)}">${esc(n)}</option>`;
    $("#country").innerHTML =
      (live.length ? `<optgroup label="Disponibles maintenant">${live.map(opt).join("")}</optgroup>` : "") +
      (later.length ? `<optgroup label="Avec une clé (Adzuna, Jooble)">${later.map(opt).join("")}</optgroup>` : "");
    if (!state.countries[state.country]) state.country = (live[0] || later[0] || ["de"])[0];
    $("#country").value = state.country;
  }

  // encadres "Partir a l'etranger" / "Trouver une alternance dans le jeu video" :
  // ouverts au depart (sauf sur petit ecran), puis comme on les a laisses
  const INFO_KEY = "liotlec:infos";
  let infos = {};
  try { infos = JSON.parse(localStorage.getItem(INFO_KEY) || "{}") || {}; } catch { /* valeur illisible */ }
  $$(".intl-info").forEach((d) => {
    d.open = infos[d.id] ?? innerWidth > 760;
    $("summary", d).addEventListener("click", () => {
      infos[d.id] = !d.open;
      try { localStorage.setItem(INFO_KEY, JSON.stringify(infos)); } catch { /* stockage indisponible */ }
    });
  });

  /* ================================================================ accueil <-> resultats */
  const isResults = () => document.body.classList.contains("is-results");
  function setMode(results, animate = true) {
    if (isResults() === results) return;
    const apply = () => {
      document.body.classList.toggle("is-results", results);
      document.body.classList.toggle("is-home", !results);
    };
    if (animate) transition(apply); else apply();
    if (!results) closeSheet({ silent: true });
  }
  function goHome() {
    state.mine = "";
    syncMine();
    if (location.search) history.pushState(null, "", "/");
    setMode(false);
    window.scrollTo({ top: 0, behavior: "instant" });
    document.title = DEFAULT_TITLE;
  }
  $("#brand").addEventListener("click", (e) => {
    if (e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault();
    if (isResults()) goHome();
  });

  /* ================================================================ recherche */
  $("#search-form").addEventListener("submit", (e) => { e.preventDefault(); runSearch(); });
  $("#more").addEventListener("click", () => { state.page += 1; runSearch({ append: true, push: false }); });

  function setLoading(on, append = false) {
    $("#progress").classList.toggle("on", on);
    $("#go").classList.toggle("busy", on && !append);
    const more = $("#more");
    more.disabled = on;
    more.classList.toggle("busy", on && append);
  }

  async function runSearch({ append = false, push = true, animate = true } = {}) {
    state.q = $("#q").value.trim();
    state.country = $("#country").value || state.country;
    state.city = $("#city").value.trim();
    renderChips();
    // lieu tape mais pas choisi dans la liste : on prend la premiere commune trouvee
    if (inFrance() && !state.loc && locInput.value.trim()) {
      const [first] = await fetchCommunes(locInput.value).catch(() => []);
      if (first) pickLoc(first);
      else { toast("Lieu introuvable : recherche dans toute la France", "info"); locInput.value = ""; }
    }
    suggestions = []; renderSuggest();
    // rayon et tri par distance n'ont de sens qu'autour d'une ville
    $("#distance").closest("label").hidden = !state.loc;
    if (!state.loc && state.sort === "distance") state.sort = savedSort();
    syncSort();
    if (!append) { state.page = 0; state.offers = []; state.selectedId = null; state.hiddenSources.clear(); state.newOnly = false; }
    if (state.mine) { state.mine = ""; syncMine(); }
    state.searched = true;
    setMode(true, animate);
    if (!append) window.scrollTo({ top: 0, behavior: "instant" });
    if (push) pushUrl();
    document.title = `${contextLabel()} · liotlec alternative`;

    const params = new URLSearchParams({ q: state.q, page: state.page });
    if (isGame()) {
      params.set("scope", "game"); params.set("zone", state.zone); params.set("kind", state.gkind);
    } else {
      params.set("domain", state.domain);
      if (state.scope === "intl") { params.set("scope", "intl"); params.set("country", state.country); params.set("kind", state.kind); }
      else { params.set("contrat", state.contrat); if (state.published) params.set("spont", "0"); }
    }
    if (!inFrance()) {
      params.set("city", state.city);
    } else {
      params.set("distance", state.distance);
      if (state.loc) {
        params.set("commune", state.loc.code); params.set("ville", state.loc.nom);
        params.set("lat", state.loc.lat); params.set("lon", state.loc.lon);
      }
    }

    if (inFrance() && state.sort) params.set("sort", state.sort);
    syncAlertAdd();

    const id = ++state.reqId;
    setLoading(true, append);
    if (!append) renderSkeleton();
    try {
      if (isGame() && state.status && !state.status.zones) {   // page a jour, mais ancien serveur encore ouvert
        throw new Error("L'espace jeu vidéo vient d'être ajouté : ferme la fenêtre noire de lancer.bat, relance lancer.bat, puis recharge cette page.");
      }
      const res = await fetch(`/api/search?${params}`);
      const data = await res.json().catch(() => ({}));
      if (id !== state.reqId) return;   // une recherche plus recente est en cours
      if (data.login) window.liotlec.openAccount("login");
      if (!res.ok) throw new Error(data.error || `Erreur ${res.status}`);
      const before = state.offers.length;
      if (append) {
        const ids = new Set(state.offers.map((o) => o.id));
        state.offers = state.offers.concat((data.offers || []).filter((o) => !ids.has(o.id)));
      } else {
        state.offers = data.offers || [];
      }
      news.mark(data.offers || []);
      state.lastSources = data.sources || [];
      state.missing = data.missing || [];
      state.gkinds = data.kinds || {};
      syncKind();
      // les entreprises a contacter ne sont pas des offres publiees : comptees a part
      state.spont = data.spont && state.scope === "fr" ? data.spont : 0;
      state.total = (data.total || 0) - state.spont;
      state.partial = !!data.loading && state.scope === "fr";
      state.hasMore = !!data.hasMore;
      state.elapsed = data.elapsed || 0;
      state.sorted = data.sorted || "date";
      syncSort();
      state.error = "";
      state.animateFrom = append ? before : 0;
      renderResults({ animateCount: !append });
    } catch (err) {
      if (id !== state.reqId) return;
      const msg = err instanceof TypeError
        ? NO_SERVER
        : err.message || String(err);
      if (append) {
        state.page = Math.max(0, state.page - 1);
        toast("Impossible de charger plus d'offres", "info");
      } else {
        state.error = msg;
        state.offers = []; state.total = 0; state.spont = 0; state.partial = false; state.hasMore = false;
        renderResults();
      }
    } finally {
      if (id === state.reqId) setLoading(false);
    }
  }

  const GKIND_URL = { alt: "alternance", all: "tous" };   // stage : valeur par defaut, absente de l'adresse
  function pushUrl() {
    const p = new URLSearchParams();
    if (isGame()) p.set("espace", "jeu-video");
    if (state.q) p.set("q", state.q);
    if (state.domain && !isGame()) p.set("domaine", state.domain);
    if (state.scope === "intl") {
      p.set("espace", "international");
      p.set("pays", state.country);
      if (state.kind !== "stage") p.set("type", state.kind);
    } else if (isGame()) {
      if (state.zone !== "fr") p.set("zone", state.zone);
      if (state.gkind !== "stage") p.set("type", GKIND_URL[state.gkind]);
    } else {
      if (state.contrat !== "apprentissage") p.set("contrat", state.contrat);
      if (state.published) p.set("offres", "publiees");
    }
    if (!inFrance()) {
      if (state.city) p.set("ville", state.city);
    } else {
      if (state.loc) {
        p.set("ville", state.loc.nom); p.set("commune", state.loc.code); p.set("cp", state.loc.cp);
        p.set("lat", state.loc.lat); p.set("lon", state.loc.lon);
      }
      if (state.distance !== 30) p.set("rayon", state.distance);
    }
    if (!p.toString()) p.set("espace", "france");   // recherche sans critere : l'URL garde la trace des resultats
    history.pushState(null, "", `/?${p}`);
  }

  function readUrl() {
    const p = new URLSearchParams(location.search);
    if (![...p.keys()].length) return false;
    const pays = p.get("pays");
    let scope = { international: "intl", "jeu-video": "game" }[p.get("espace")] || "fr", zone = p.get("zone") || "fr";
    if (p.get("domaine") === "game" && scope !== "game") {   // anciens liens : le jeu video a maintenant son espace
      if (scope === "intl") zone = state.zones[pays] ? pays : "world";
      scope = "game";
    }
    $("#q").value = p.get("q") || "";
    if (scope === "intl") {
      if (pays && state.countries[pays]) { state.country = pays; $("#country").value = pays; }
      state.kind = p.get("type") === "all" ? "all" : "stage";
    } else if (scope === "game") {
      setZone(zone);
      state.gkind = Object.keys(GKIND_URL).find((k) => GKIND_URL[k] === p.get("type")) || "stage";
    }
    syncKind();
    setScope(scope);
    if (!inFrance()) {
      $("#city").value = p.get("ville") || "";
      state.cityFor = placeCode();
    } else if (p.get("commune")) {
      pickLoc({ nom: p.get("ville") || "", code: p.get("commune"), cp: p.get("cp") || "", dep: "", lat: p.get("lat"), lon: p.get("lon") });
    } else {
      pickLoc(null);
    }
    state.domain = p.get("domaine") || "";
    if (state.domain === "game" || !(state.domain in state.domains)) state.domain = "";   // jeu video, ou ancien domaine (ex. support)
    state.contrat = ["pro", "tous", "stage"].includes(p.get("contrat")) ? p.get("contrat") : "apprentissage";
    state.published = p.get("offres") === "publiees";
    syncToggles();
    state.distance = parseDist(p.get("rayon"));
    $("#distance").value = String(state.distance);
    state.sort = autoSort();
    syncContrat();
    return true;
  }

  let ignorePop = false;
  window.addEventListener("popstate", () => {
    if (ignorePop) { ignorePop = false; return; }
    if ($("#detail").classList.contains("open")) { closeSheet({ silent: true }); return; }   // "retour" ferme la feuille
    if (readUrl()) runSearch({ push: false });
    else { state.mine = ""; syncMine(); setMode(false); document.title = DEFAULT_TITLE; }
  });

  /* ================================================================ recherche enregistree dans le compte */
  function searchWith(p) {
    if (p.domain === "game") { setZone("fr"); setScope("game"); state.domain = ""; }
    else { setScope("fr"); state.domain = p.domain in state.domains ? p.domain : ""; }
    $("#q").value = p.q || "";
    pickLoc(p.loc || null);
    state.distance = parseDist(p.distance);
    $("#distance").value = String(state.distance);
    state.sort = autoSort();
    state.contrat = p.contrat; state.published = !!p.published; state.contactOnly = false;
    syncContrat(); syncToggles();
    runSearch();
  }
  const CONTRAT_LABEL = { apprentissage: "apprentissage", pro: "contrat pro", tous: "alternance", stage: "alternance et stages" };
  function renderMySearch() {
    const p = account?.prefs, el = $("#my-search");
    if (!account) {
      el.innerHTML = `<button type="button" class="link-btn" data-open-account="register">Crée ton compte</button><span>pour garder ton CV, ton profil et ta recherche.</span>`;
    } else if (!p) {
      el.innerHTML = `<span>Salut ${esc(account.profile.firstName)} !</span><button type="button" class="link-btn" data-open-account="search">Enregistre ta recherche</button><span>pour la lancer en un clic.</span>`;
    } else {
      const parts = [p.q, DOMAIN_META[p.domain]?.short || (p.q ? "" : "Tous les métiers"),
        p.loc ? `${p.loc.nom}${p.distance === "all" ? " et toute la France" : ` · ${p.distance} km`}` : "Toute la France", p.domain === "game" ? "" : CONTRAT_LABEL[p.contrat]];
      el.innerHTML = `<button type="button" class="chip-btn" id="run-mine">${icon("sparkle")}<b>Ma recherche</b><span>${esc(parts.filter(Boolean).join(" · "))}</span></button>
        <button type="button" class="link-btn" data-open-account="search">Modifier</button>`;
    }
    const n = alerts.unread();
    if (n) el.insertAdjacentHTML("beforeend", `<button type="button" class="chip-btn todo-chip" data-open-alerts>${icon("bell")}<b>${n} ${n > 1 ? "nouvelles offres" : "nouvelle offre"}</b></button>`);
    const due = track.count("due"), coming = track.coming();
    const chip = (filter, ic, n, text) => (n ? `<button type="button" class="chip-btn todo-chip" data-open-track="${filter}">${icon(ic)}<b>${n} ${text}</b></button>` : "");
    el.insertAdjacentHTML("beforeend", chip("due", "bell", due, due > 1 ? "candidatures à relancer" : "candidature à relancer") + chip("interview", "calendar", coming, coming > 1 ? "entretiens à venir" : "entretien à venir"));
  }
  $("#my-search").addEventListener("click", (e) => {
    if (e.target.closest("#run-mine")) searchWith(account.prefs);
    const mine = e.target.closest("[data-open-track]");
    if (mine) openMine("track", mine.dataset.openTrack);
    if (e.target.closest("[data-open-alerts]")) openMine("alerts");
  });

  /* ================================================================ rendu de la liste */
  function contextLabel() {
    const dom = isGame() ? "Jeu vidéo" : state.domain ? (DOMAIN_META[state.domain]?.short || state.domains[state.domain]) : "";
    let where;
    if (!inFrance()) {
      const country = isGame() ? state.zones[state.zone] : state.countries[state.country];
      where = [country || placeCode(), state.city].filter(Boolean).join(", ");
    } else if (!state.loc) where = "Toute la France";
    else where = state.distance === "all" ? `Toute la France, autour de ${state.loc.nom}` : `${state.loc.nom} · ${state.distance} km`;
    return [state.q && `« ${state.q} »`, dom, where].filter(Boolean).join(" · ");
  }

  function visibleList() {
    if (isTrack()) return track.list(state.trackFilter).map((t) => t.offer);
    if (isAlerts()) return alerts.offers();
    let list = isFavs() ? [...favs.values()] : state.offers.filter((o) => !state.hiddenSources.has(o.source));
    if (newFilter()) list = list.filter(news.isNew);
    if (contactFilter()) list = list.filter(hasContact);
    if (!inFrance() || isFavs() || (state.sort !== "distance" && state.sorted === "match")) return list;     // deja tries par le serveur
    const order = state.sort === "distance"
      ? (a, b) => (a.distance ?? 1e9) - (b.distance ?? 1e9)
      : (a, b) => (b.date || "").localeCompare(a.date || "");
    // les offres publiees passent avant les entreprises a contacter
    const last = (o) => (state.scope === "fr" && isSpont(o) ? 1 : 0);
    return [...list].sort((a, b) => last(a) - last(b) || order(a, b));
  }

  function countUp(el, to, animate) {
    cancelAnimationFrame(countUp.raf);
    if (!animate || reduceMotion.matches || to < 2) { el.textContent = fmtInt(to); return; }
    const t0 = performance.now(), dur = 750;
    const step = (t) => {
      const k = Math.min(1, (t - t0) / dur);
      el.textContent = fmtInt(Math.round(to * (1 - Math.pow(1 - k, 3))));
      if (k < 1) countUp.raf = requestAnimationFrame(step);
    };
    countUp.raf = requestAnimationFrame(step);
  }

  function renderHead(list, animate) {
    const countEl = $("#count");
    if (isFavs()) {
      countUp(countEl, list.length, false);
      $("#count-label").textContent = list.length > 1 ? "favoris" : "favori";
      $("#stats").textContent = "Enregistrés sur cet ordinateur";
      return;
    }
    if (isTrack()) {
      countUp(countEl, list.length, false);
      $("#count-label").textContent = list.length > 1 ? "candidatures" : "candidature";
      const due = track.count("due"), coming = track.coming();
      $("#stats").textContent = [due && `${due} à relancer`, coming && `${coming} entretien${coming > 1 ? "s" : ""} à venir`,
        track.inAccount() ? "Enregistrées dans ton compte" : "Enregistrées sur cet ordinateur"].filter(Boolean).join(" · ");
      return;
    }
    if (isAlerts()) {
      countUp(countEl, list.length, false);
      $("#count-label").textContent = list.length > 1 ? "offres trouvées" : "offre trouvée";
      $("#stats").textContent = alerts.stats();
      return;
    }
    countUp(countEl, state.total, animate);
    $("#count-label").textContent = state.total > 1 ? "offres" : "offre";
    const parts = [contextLabel()];
    if (state.spont) parts.unshift(`+ ${fmtInt(state.spont)} entreprise${state.spont > 1 ? "s" : ""} à contacter`);
    if (state.partial) parts.push("chargement en cours, relance dans une minute pour tout voir");
    if (state.lastSources.length) parts.push(`${Math.max(state.elapsed || 0, 0.01).toFixed(2).replace(".", ",")} s`);
    if (contactFilter() || newFilter() || state.hiddenSources.size) {
      parts.push(`${list.length} affichée${list.length > 1 ? "s" : ""} sur ${state.offers.length} chargée${state.offers.length > 1 ? "s" : ""}`);
    }
    $("#stats").textContent = parts.join(" · ");
  }

  function renderSourceChips() {
    const el = $("#source-chips");
    el.setAttribute("aria-label", isTrack() ? "Étapes" : "Sources");
    if (isTrack()) {
      el.innerHTML = !track.size() ? "" : track.FILTERS.map(([k, label]) => [k, label, track.count(k)])
        .filter(([k, , n]) => n || k === state.trackFilter || !["", "due"].includes(k))
        .map(([k, label, n]) => `<button type="button" class="src step-chip${k === "due" ? " due" : ""}" data-track-filter="${k}" aria-pressed="${k === state.trackFilter}"><span class="lbl">${label}</span><span class="n">${n}</span></button>`).join("");
      return;
    }
    if (isAlerts()) { el.innerHTML = alerts.chipsHtml(); return; }
    if (isFavs() || state.error) { el.innerHTML = ""; return; }
    const chips = state.lastSources.map((s) => {
      if (s.error) return `<span class="src err" title="${esc(s.error)}"><span class="dot err"></span>${esc(s.label)} · indisponible</span>`;
      const off = state.hiddenSources.has(s.id);
      const n = state.offers.filter((o) => o.source === s.id).length;
      return `<button type="button" class="src${off ? " off" : ""}" data-source="${esc(s.id)}" aria-pressed="${!off}" title="${off ? "Afficher" : "Masquer"} les offres ${esc(s.label)}"><span class="dot live"></span><span class="lbl">${esc(s.label)}</span><span class="n">${n}</span></button>`;
    });
    if (state.lastSources.length && state.missing.length) {
      const n = state.missing.length;
      chips.push(`<button type="button" class="src add" data-open-sources title="Sources activables avec une clé">${icon("plus")}${n} source${n > 1 ? "s" : ""} de plus</button>`);
    }
    el.innerHTML = chips.join("");
  }

  function cardHtml(o, i) {
    const c = o.contact || {};
    const isFav = favs.has(o.id);
    const spont = isSpont(o);
    const enter = i >= state.animateFrom;
    const step = track.tagHtml(o.id);
    const tags = [
      matchTag(o), step, isAlerts() && !step && alerts.isNew(o.id) ? `<span class="tag tag-new"><span>Nouveau</span></span>` : "", news.isNew(o) && !step && !state.mine ? `<span class="tag tag-new" title="Apparue depuis ta dernière visite"><span>Nouveau</span></span>` : "",
      spont ? `<span class="tag tag-spont">${icon("send")}<span>Candidature spontanée</span></span>`
        : o.contract ? `<span class="tag" title="${esc(o.contract)}"><span>${esc(shortContract(o.contract))}</span></span>` : "",
      o.distance != null ? `<span class="tag tag-dist">${icon("pin")}<span>${fmtKm(o.distance)}</span></span>` : "",
      o.salary ? `<span class="tag">${icon("coin")}<span>${esc(o.salary)}</span></span>` : "",
    ].join("");
    const sub = [byCompany(o) ? o.sector : o.company, shortPlace(o)].filter(Boolean).map(esc).join('<span class="sep">·</span>');
    return `<article class="card${enter ? " enter" : ""}${o.id === state.selectedId ? " selected" : ""}" data-id="${esc(o.id)}"${enter ? ` style="--i:${Math.min(i - state.animateFrom, 14)}"` : ""}>
      <button type="button" class="card-hit" aria-label="${esc(displayTitle(o))}, ${esc(o.company)}"></button>
      ${avatarHtml(o)}
      <h3 class="card-title">${highlight(displayTitle(o), state.q)}</h3>
      <p class="card-sub">${sub}</p>
      <div class="card-tags">${tags}</div>
      <button type="button" class="fav-btn${isFav ? " on" : ""}" data-fav data-fav-id="${esc(o.id)}" aria-pressed="${isFav}" aria-label="Favori" title="${isFav ? "Retirer des favoris" : "Ajouter aux favoris"}">${icon("star")}</button>
      ${isTrack() ? `<span class="card-date">${esc(track.whenHtml(o.id))}</span>` : `<span class="card-date${isFresh(o.date) ? " fresh" : ""}"${isFresh(o.date) ? ' title="Publiée il y a moins de 3 jours"' : ""}>${esc(relDate(o.date))}</span>`}
      ${NO_CONTACT.has(o.source) ? "" : `<span class="card-contact">
        <span class="ci${c.phone ? " on" : ""}" title="${c.phone ? "Téléphone publié" : "Pas de téléphone publié"}">${icon("phone")}</span>
        <span class="ci${c.email ? " on" : ""}" title="${c.email ? "Mail publié" : "Pas de mail publié"}">${icon("mail")}</span>
      </span>`}
    </article>`;
  }

  /* ---------------------------------------------------------------- score "fait pour toi" (calcule par score.py) */
  const matchLevel = (n) => (n >= 70 ? "good" : n >= 45 ? "mid" : "low");
  const matchTag = (o) => (o.match ? `<span class="tag tag-match m-${matchLevel(o.match.score)}" title="Fait pour toi à ${o.match.score} %">${icon("target")}<span>${o.match.score} %</span></span>` : "");
  function matchHtml(o) {
    const m = o.match;
    if (!m) {
      return account && !account.profile.skills && !isSpont(o) && inFrance()
        ? `<section class="d-card match"><h3>${icon("target")}Fait pour toi ?</h3><p class="d-note"><button type="button" class="link-btn" data-open-account="profile">Ajoute tes compétences</button> pour voir le score de chaque offre et les trier selon ton profil.</p></section>` : "";
    }
    const level = matchLevel(m.score), say = { good: "Cette offre te va bien", mid: "À regarder", low: "Assez loin de ton profil" }[level];
    return `<section class="d-card match m-${level}"><h3>${icon("target")}Fait pour toi</h3>
      <div class="m-head"><b>${m.score} %</b><div><span>${say}</span><div class="m-bar"><i style="transform:scaleX(${m.score / 100})"></i></div></div></div>
      <ul class="m-why">${m.why.map((w) => `<li class="w-${w.level}">${icon(w.level === "good" ? "check" : w.level === "mid" ? "info" : "x")}<span>${esc(w.text)}</span></li>`).join("")}</ul>
      ${m.more.length ? `<p class="d-note">L'annonce cite aussi : ${esc(m.more.join(", "))}. Tu en connais ? <button type="button" class="link-btn" data-open-account="profile">Complète ton profil</button></p>` : ""}</section>`;
  }

  function stateHtml(ic, title, text, acts = [], extra = "") {
    const buttons = acts.map(([a, label, i]) => `<button type="button" class="chip-btn" data-action="${a}">${icon(i)}${esc(label)}</button>`).join("");
    return `<div class="state"><div class="state-art">${icon(ic)}</div><h3>${esc(title)}</h3><p>${text}</p>${extra}${buttons ? `<div class="state-actions">${buttons}</div>` : ""}</div>`;
  }
  function emptyHtml() {
    const acts = [], n = state.gkinds;
    let text = "Essaie d'élargir ta recherche :";
    if (contactFilter()) acts.push(["contact-off", "Afficher aussi sans contact", "phone"]);
    if (newFilter()) acts.push(["new-off", "Afficher toutes les offres", "layers"]);
    if (state.hiddenSources.size) acts.push(["show-sources", "Réafficher toutes les sources", "layers"]);
    if (isGame()) {
      if (state.gkind === "alt" && n.stage) acts.push(["game-stage", `Avec les stages (${fmtInt(n.stage)})`, "plus"]);
      if (state.gkind !== "all" && n.all) {
        acts.push(["game-all", `Voir les CDI et CDD (${fmtInt(n.all)})`, "briefcase"]);
        text = `Pas ${state.gkind === "alt" ? "d'alternance" : "de stage ni d'alternance"} en ce moment, mais des studios recrutent sur d'autres contrats : un bon moyen de savoir à qui envoyer une candidature spontanée.`;
      }
    }
    if (state.q) acts.push(["clear-q", `Sans « ${state.q} »`, "x"]);
    if (state.domain && !isGame()) acts.push(["all-domains", "Tous les métiers 42", "grid"]);
    if (state.scope === "fr") {
      text = "Les offres d'alternance tech sont surtout publiées entre mars et juillet. En attendant, élargis ta recherche :";
      if (state.contrat !== "stage") acts.push(["contract-stage", "Avec les stages", "plus"]);
      if (state.contrat !== "tous" && state.contrat !== "stage") acts.push(["contract-all", "Apprentissage + contrat pro", "briefcase"]);
      if (state.published) acts.push(["published-off", "Voir les entreprises à contacter", "send"]);
    }
    if (inFrance() && state.loc && state.distance !== "all") {
      if (state.distance < 100) acts.push(["radius-100", "Rayon 100 km", "locate"]);
      acts.push(["radius-all", "Toute la France", "pin"]);
    }
    if (isGame()) acts.push(state.zone === "world" ? ["zone-fr", "Chercher en France", "pin"] : ["zone-world", "Chercher à l'étranger", "globe"]);
    if (state.scope === "intl" && state.kind === "stage") acts.push(["kind-all", "Tous les postes", "briefcase"]);
    return stateHtml("search", "Aucune offre pour cette recherche", text, acts);
  }
  function noSourceHtml() {
    const where = state.scope === "intl" ? (state.countries[state.country] || state.country.toUpperCase()) : "la France";
    const keys = state.missing.map((m) =>
      `<li><span class="k-name">${esc(m.label)}</span><code>${esc(m.needs)}</code>${m.signup ? `<a class="k-link" href="${esc(m.signup)}" target="_blank" rel="noopener">Créer une clé${icon("arrow-up-right")}</a>` : ""}</li>`).join("");
    const avail = state.scope === "intl"
      ? Object.entries(state.coverage).filter(([, v]) => v.length).map(([cc]) =>
        `<button type="button" class="chip-btn" data-country="${esc(cc)}">${icon(cc === "remote" ? "globe" : "pin")}${esc(state.countries[cc] || cc)}</button>`).join("")
      : "";
    const text = `${state.scope === "intl" ? "Les offres de ce pays viennent d'Adzuna ou de Jooble." : "Aucune source France n'est configurée."} ${ONLINE ? "Pour en avoir, la personne qui gère le site peut ajouter une de ces clés :" : "Ajoute une de ces clés dans <code>.env</code>, puis relance <code>lancer.bat</code> :"}`;
    const extra = (keys ? `<ul class="keys">${keys}</ul>` : "") +
      (avail ? `<p class="state-sub">Déjà disponible sans clé :</p><div class="state-actions">${avail}</div>` : "");
    return stateHtml("key", `Aucune source pour ${where} pour l'instant`, text, [], extra);
  }
  const favEmptyHtml = () => (favs.size && state.contactOnly
    ? stateHtml("phone", "Aucun favori avec contact", "Tes favoris n'ont ni téléphone ni mail publié.", [["contact-off", "Afficher tous mes favoris", "star"]])
    : stateHtml("star", "Aucun favori pour l'instant", "Clique sur l'étoile d'une offre pour la retrouver ici, même après avoir fermé l'appli."));
  const trackEmptyHtml = () => (track.size()
    ? stateHtml("clipboard", "Rien à cette étape", "Tes autres candidatures sont toujours là.", [["track-all", "Voir toutes mes candidatures", "clipboard"]])
    : stateHtml("clipboard", "Aucune candidature suivie", "Ouvre une offre ou une entreprise, puis clique sur « J'ai postulé ». Tu la retrouveras ici, avec un rappel pour relancer au bout de 10 jours."));
  const errorHtml = () => ONLINE && !account
    ? stateHtml("user", "Connecte-toi pour chercher", "Ce site est privé : il faut un compte, et un code d'invitation pour le créer.", [["login", "Me connecter", "user"]])
    : stateHtml("info", "La recherche a échoué", esc(state.error), [["retry", "Réessayer", "refresh"]]);

  function renderSkeleton() {
    $("#results").innerHTML = Array.from({ length: 6 }, (_, i) =>
      `<div class="skel" style="--i:${i}" aria-hidden="true"><span class="sk-av"></span><span class="sk-l1"></span><span class="sk-l2"></span><span class="sk-l3"></span></div>`).join("");
    $("#results").setAttribute("aria-busy", "true");
    $("#source-chips").innerHTML = "";
    $("#more").hidden = true;
    cancelAnimationFrame(countUp.raf);
    $("#count").textContent = "…";
    $("#count-label").textContent = "offres";
    $("#stats").textContent = `Recherche en cours · ${contextLabel()}`;
    document.body.classList.remove("fav-view", "track-view");
    $("#new-only").hidden = true;
    if (wide.matches) {
      $("#detail-body").innerHTML = `<div class="d-wrap d-skel" aria-hidden="true">
        <div class="ds-head"><span class="ds-av"></span><div><span class="ds-l1"></span><span class="ds-l2"></span><span class="ds-l3"></span></div></div>
        <span class="ds-btn"></span><span class="ds-block"></span><span class="ds-block tall"></span></div>`;
    }
  }

  function renderResults({ animateCount = false } = {}) {
    document.body.classList.toggle("fav-view", !!state.mine);
    document.body.classList.toggle("track-view", isTrack() || isAlerts());
    const fresh = state.mine ? 0 : state.offers.filter(news.isNew).length, nb = $("#new-only");
    nb.hidden = !fresh && !newFilter();
    nb.setAttribute("aria-pressed", String(newFilter()));
    $(".n", nb).textContent = fresh;
    renderSourceChips();
    const list = visibleList();
    state.view = list;
    renderHead(list, animateCount);
    const box = $("#results");
    if (state.error && !state.mine) box.innerHTML = errorHtml();
    else if (!state.mine && !state.lastSources.length) box.innerHTML = noSourceHtml();
    else if (!list.length) box.innerHTML = isAlerts() ? alerts.emptyHtml(stateHtml) : isTrack() ? trackEmptyHtml() : isFavs() ? favEmptyHtml() : emptyHtml();
    else box.innerHTML = list.map(cardHtml).join("");
    box.setAttribute("aria-busy", "false");
    $("#more").hidden = !!state.mine || !!state.error || !state.hasMore;
    state.animateFrom = Infinity;
    // panneau de detail : garde l'offre choisie si elle est encore visible
    syncSort();
    if (state.selectedId && list.some((o) => o.id === state.selectedId)) return;
    state.selectedId = null;
    if (list.length && wide.matches) select(list[0].id);
    else { showDetailEmpty(); closeSheet({ silent: true }); }
  }

  $("#results").addEventListener("click", (e) => {
    const act = e.target.closest("[data-action]");
    if (act) return doAction(act.dataset.action);
    const cc = e.target.closest("[data-country]");
    if (cc) {
      state.country = cc.dataset.country;
      $("#country").value = state.country;
      $("#city").value = "";
      syncPlace();
      return runSearch();
    }
    const card = e.target.closest(".card");
    if (!card) return;
    if (e.target.closest("[data-fav]")) return toggleFav(card.dataset.id);
    select(card.dataset.id);
  });

  function doAction(a) {
    switch (a) {
      case "contact-off": state.contactOnly = false; syncToggles(); renderResults(); break;
      case "new-off": state.newOnly = false; renderResults(); break;
      case "login": window.liotlec.openAccount("login"); break;
      case "alerts-manage": window.liotlec.openAccount("alerts"); break;
      case "alerts-join": window.liotlec.openAccount("register"); break;
      case "track-all": state.trackFilter = ""; renderResults(); break;
      case "show-sources": state.hiddenSources.clear(); renderResults(); break;
      case "clear-q": $("#q").value = ""; runSearch(); break;
      case "all-domains": state.domain = ""; runSearch(); break;
      case "contract-all": state.contrat = "tous"; syncContrat(); runSearch(); break;
      case "contract-stage": state.contrat = "stage"; syncContrat(); runSearch(); break;
      case "published-off": state.published = false; syncToggles(); runSearch(); break;
      case "radius-100": state.distance = 100; $("#distance").value = "100"; runSearch(); break;
      case "radius-all":
        state.distance = "all"; $("#distance").value = "all";
        if (state.loc) state.sort = "distance";
        runSearch(); break;
      case "kind-all": state.kind = "all"; syncKind(); runSearch(); break;
      case "game-stage": setGameKind("stage"); break;
      case "game-all": setGameKind("all"); break;
      case "zone-fr": case "zone-world":
        setZone(a.slice(5)); $("#city").value = ""; syncPlace();
        runSearch(); break;
      case "retry": runSearch({ push: false }); break;
      default: break;
    }
  }

  /* ================================================================ panneau de detail */
  // message de candidature (voir mail.js) et CV, sous le contact du recruteur
  function dossierHtml(o) {
    const cv = account?.cv;
    return `<section class="d-card"><h3>${icon("send")}Mon message</h3>
      <div class="dossier">
        <button type="button" class="btn btn-sm" data-mail="apply">${icon("sparkle")}Préparer mon message</button>
        ${cv ? `<a class="btn btn-sm" href="/api/account/cv?telecharger" download title="${esc(cv.name)}">${icon("download")}Mon CV</a>`
          : account ? `<button type="button" class="btn btn-sm" data-open-account="cv">${icon("plus")}Ajouter mon CV</button>` : ""}
        ${account ? `<button type="button" class="link-btn" data-open-account="profile">Modifier mon profil</button>` : ""}
      </div>
      <p class="d-note">${o.contact?.email ? "Un mail adapté à cette offre, à relire avant de l'envoyer." : "Un message adapté à cette offre, à coller sur le site de l'annonce."}</p></section>`;
  }

  function detailHtml(o) {
    const c = o.contact || {};
    const spont = isSpont(o);
    const isFav = favs.has(o.id);
    const apply = c.applyUrl || o.url;
    const tel = c.phone ? c.phone.replace(/[^\d+]/g, "") : "";
    const facts = [
      ["Contrat", o.contract, "briefcase"],
      ["Durée", o.duration && o.duration !== o.contract ? o.duration : "", "clock"],
      ["Rythme", o.schedule, "calendar"],
      ["Salaire", o.salary, "coin"],
      ["Expérience", o.experience, "user"],
      ["Secteur", o.sector, "building"],
      ["Publiée le", fullDate(o.date), "calendar"],
    ].filter(([, v]) => v);
    const company = o.companyUrl
      ? `<a href="${esc(o.companyUrl)}" target="_blank" rel="noopener">${esc(o.company)}${icon("arrow-up-right")}</a>`
      : esc(o.company);
    const rows = [
      c.name ? `<div class="c-row"><span class="c-ic">${icon("user")}</span><span class="c-val">${esc(c.name)}</span></div>` : "",
      c.phone ? `<div class="c-row"><span class="c-ic">${icon("phone")}</span><a class="c-val" href="tel:${esc(tel)}">${esc(c.phone)}</a><button type="button" class="mini-btn" data-copy="${esc(c.phone)}" title="Copier le numéro" aria-label="Copier le numéro">${icon("copy")}</button></div>` : "",
      c.email ? `<div class="c-row"><span class="c-ic">${icon("mail")}</span><a class="c-val" href="mailto:${esc(c.email)}" data-mail="apply">${esc(c.email)}</a><button type="button" class="mini-btn" data-copy="${esc(c.email)}" title="Copier l'adresse" aria-label="Copier l'adresse">${icon("copy")}</button></div>` : "",
    ].join("");
    const studio = o.source === "studios", afjv = o.source === "afjv", firm = o.source === "companies";
    const note = byCompany(o)
      ? "Cette entreprise recrute régulièrement des alternants, sans offre publiée en ce moment. Envoie-lui une candidature spontanée avec le bouton ci-dessus."
      : spont ? "Ce studio accepte les candidatures spontanées : postule avec le bouton ci-dessus, en précisant que tu cherches une alternance à partir de novembre 2027."
        : studio ? "Ce studio reçoit les candidatures sur son site : postule avec le bouton ci-dessus."
          : firm ? "Cette entreprise reçoit les candidatures sur son site : postule avec le bouton ci-dessus." + (fold(o.contract) === "stage" ? " C'est un stage : demande si le poste peut se faire en alternance." : "")
          : afjv ? "Les missions et la façon de postuler sont dans l'annonce complète, sur le site de l'AFJV."
            : "Pas de téléphone ni de mail publié pour cette offre : postule via l'annonce d'origine.";
    const contact = hasContact(o) ? rows : `<p class="d-note">${note}</p>`;
    const via = studio ? "le site du studio" : firm ? "le site de l'entreprise" : o.sourceLabel;
    const map = o.lat && o.lon
      ? `<a href="https://www.openstreetmap.org/?mlat=${encodeURIComponent(o.lat)}&mlon=${encodeURIComponent(o.lon)}#map=14/${encodeURIComponent(o.lat)}/${encodeURIComponent(o.lon)}" target="_blank" rel="noopener">${icon("map")}Voir sur la carte</a>`
      : "<span></span>";
    return `<div class="d-wrap">
      <div class="d-head">
        ${avatarHtml(o, true)}
        <div>
          <p class="d-company">${company}</p>
          <h2 class="d-title">${highlight(displayTitle(o), state.q)}</h2>
          <p class="d-place">${icon("pin")}<span>${esc(o.location || "Lieu non précisé")}</span>${o.distance != null ? `<b>${fmtKm(o.distance)}</b>` : ""}</p>
        </div>
      </div>
      <div class="d-badges">
        ${spont ? `<span class="tag tag-spont">${icon("send")}<span>Candidature spontanée</span></span>` : ""}
        ${news.isNew(o) ? `<span class="tag tag-new" title="Apparue depuis ta dernière visite"><span>Nouveau</span></span>` : ""}
        ${o.date ? `<span class="tag">${icon("clock")}<span>${esc(relDate(o.date))}</span></span>` : ""}
        ${via ? `<span class="tag">${icon("layers")}<span>via ${esc(via)}</span></span>` : ""}
      </div>
      <div class="d-actions">
        ${apply ? `<a class="btn btn-primary" href="${esc(apply)}" target="_blank" rel="noopener">${spont ? "Candidater" : afjv ? "Voir l'annonce complète" : c.applyUrl ? "Postuler" : "Voir l'offre"}${icon("arrow-up-right")}</a>` : ""}
        ${c.email ? `<button type="button" class="btn" data-mail="apply">${icon("mail")}Écrire</button>` : ""}
        ${c.phone ? `<a class="btn" href="tel:${esc(tel)}">${icon("phone")}Appeler</a>` : ""}
        <button type="button" class="fav-btn${isFav ? " on" : ""}" data-fav data-fav-id="${esc(o.id)}" aria-pressed="${isFav}" aria-label="Favori" title="${isFav ? "Retirer des favoris" : "Ajouter aux favoris"}">${icon("star")}</button>
      </div>
      ${matchHtml(o)}
      <section class="d-card"><h3>${icon("phone")}Contact recruteur</h3>${contact}</section>
      ${track.cardHtml(o)}
      ${dossierHtml(o)}
      ${facts.length ? `<section class="d-facts">${facts.map(([k, v, ic]) => `<div class="fact">${icon(ic)}<div><span>${k}</span><b>${esc(v)}</b></div></div>`).join("")}</section>` : ""}
      ${o.description ? `<section class="d-card"><h3>${icon("info")}Description</h3><div data-desc>${translate.html(o)}</div></section>`
        : firm ? `<section class="d-card"><h3>${icon("info")}Description</h3><p class="d-note">Le site de l'entreprise n'a pas donné le texte cette fois : lis l'annonce complète avec le bouton « Postuler ».</p></section>` : ""}
      <footer class="d-foot">${map}${o.url && via ? `<a href="${esc(o.url)}" target="_blank" rel="noopener">Annonce sur ${esc(via)}${icon("arrow-up-right")}</a>` : ""}</footer>
    </div>`;
  }

  const detailEmptyHtml = () => `<div class="d-empty">
      <div class="d-empty-art" aria-hidden="true"><span></span><span></span><span></span></div>
      ${state.view.length
        ? `<b>Sélectionne une offre</b><p>Son détail, le contact du recruteur et le lien pour postuler s'affichent ici.</p>`
        : `<b>Rien à afficher ici</b><p>Dès qu'une recherche trouve des offres, leur détail et le contact du recruteur s'affichent ici.</p>`}
      <p class="kbd-hint"><kbd>J</kbd> <kbd>K</kbd> pour passer d'une offre à l'autre · <kbd>/</kbd> pour chercher</p>
    </div>`;
  const showDetailEmpty = () => { $("#detail-body").innerHTML = detailEmptyHtml(); };

  function select(id, { scroll = false } = {}) {
    const o = findOffer(id);
    if (!o) return;
    state.selectedId = id;
    $$("#results .card.selected").forEach((c) => c.classList.remove("selected"));
    const card = $(`#results .card[data-id="${CSS.escape(id)}"]`);
    if (card) {
      card.classList.add("selected");
      if (scroll) card.scrollIntoView({ block: "nearest", behavior: reduceMotion.matches ? "auto" : "smooth" });
    }
    const body = $("#detail-body");
    translate.open(o);
    body.innerHTML = detailHtml(o);
    body.scrollTop = 0;
    if (!wide.matches) openSheet();
  }
  function refreshDetail() {
    if (!state.selectedId) return;
    const o = findOffer(state.selectedId);
    if (!o) return;
    const body = $("#detail-body"), top = body.scrollTop;
    body.innerHTML = detailHtml(o);
    body.querySelector(".d-wrap")?.style.setProperty("animation", "none");
    body.scrollTop = top;
  }

  // feuille coulissante (ecrans etroits)
  let lastFocus = null;
  function openSheet() {
    const d = $("#detail");
    if (d.classList.contains("open")) return;
    lastFocus = document.activeElement;
    d.classList.add("open");
    const b = $("#sheet-backdrop");
    b.hidden = false;
    requestAnimationFrame(() => b.classList.add("show"));
    document.body.classList.add("sheet-open");
    history.pushState({ sheet: true }, "", location.href);   // le bouton "retour" ferme la feuille
    $(".d-close").focus({ preventScroll: true });
  }
  function closeSheet({ silent = false } = {}) {
    const d = $("#detail");
    if (!d.classList.contains("open")) return;
    d.classList.remove("open");
    const b = $("#sheet-backdrop");
    b.classList.remove("show");
    setTimeout(() => { if (!b.classList.contains("show")) b.hidden = true; }, 350);
    document.body.classList.remove("sheet-open");
    if (!silent && history.state?.sheet) { ignorePop = true; history.back(); }
    if (lastFocus?.isConnected) lastFocus.focus({ preventScroll: true });
  }
  $("#sheet-backdrop").addEventListener("click", () => closeSheet());
  $("#detail").addEventListener("click", (e) => {
    if (e.target.closest("[data-close]")) return closeSheet();
    const fav = e.target.closest("[data-fav]");
    if (fav) toggleFav(fav.dataset.favId);
    if (e.target.closest("[data-tr]")) translate.click();
    const write = e.target.closest("[data-mail]"), offer = write && findOffer(state.selectedId);
    if (offer) { e.preventDefault(); mail.open(offer, write.dataset.mail); }
  });
  track.listen($("#detail-body"), () => state.selectedId && findOffer(state.selectedId));
  wide.addEventListener("change", () => {
    if (!wide.matches) return;
    closeSheet({ silent: true });
    if (isResults() && !state.selectedId && state.view.length) select(state.view[0].id);
  });

  // copier un numero / une adresse
  document.addEventListener("click", async (e) => {
    const b = e.target.closest("[data-copy]");
    if (!b) return;
    try { await navigator.clipboard.writeText(b.dataset.copy); toast("Copié dans le presse-papiers", "copy"); }
    catch { toast(b.dataset.copy.length > 80 ? "Copie impossible dans ce navigateur" : b.dataset.copy, "copy"); }
  });

  /* ================================================================ clavier */
  function moveSelection(delta) {
    const list = state.view || [];
    if (!list.length) return;
    let i = list.findIndex((o) => o.id === state.selectedId);
    i = i < 0 ? 0 : Math.max(0, Math.min(list.length - 1, i + delta));
    select(list[i].id, { scroll: true });
    $(`#results .card[data-id="${CSS.escape(list[i].id)}"] .card-hit`)?.focus({ preventScroll: true });
  }
  document.addEventListener("keydown", (e) => {
    const t = e.target, tag = (t.tagName || "").toLowerCase();
    const typing = tag === "input" || tag === "textarea" || tag === "select" || t.isContentEditable;
    if (e.ctrlKey || e.metaKey || e.altKey || $("dialog[open]")) return;
    if (e.key === "/" && !typing) { e.preventDefault(); $("#q").focus(); $("#q").select(); return; }
    if (e.key === "Escape") {
      if ($("#detail").classList.contains("open")) closeSheet();
      else if (typing) t.blur();
      return;
    }
    if (typing || !isResults()) return;
    const onCard = t.classList?.contains("card-hit");
    if (e.key === "j" || (onCard && e.key === "ArrowDown")) { e.preventDefault(); moveSelection(1); }
    else if (e.key === "k" || (onCard && e.key === "ArrowUp")) { e.preventDefault(); moveSelection(-1); }
  });

  /* ================================================================ sources */
  const dlg = $("#sources-dialog");
  function sourceSummary() {
    const st = state.status;
    if (!st) return null;
    const byLabel = new Map();
    for (const s of [...st.sources.fr, ...st.sources.intl, ...(st.sources.game || [])]) {
      const prev = byLabel.get(s.label);
      byLabel.set(s.label, prev ? { ...prev, live: prev.live || s.live } : { ...s });
    }
    const all = [...byLabel.values()];
    return { live: all.filter((s) => s.live), off: all.filter((s) => !s.live) };
  }
  function renderHomeStatus() {
    const el = $("#home-status"), dot = $("#sources-dot");
    const sum = sourceSummary();
    if (!sum) {
      dot.className = "dot err";
      el.innerHTML = `<span class="dot err"></span><span>${ONLINE ? "Site injoignable : vérifie ta connexion, puis recharge la page." : "Serveur injoignable : lance <code>lancer.bat</code>, puis recharge la page."}</span>`;
      return;
    }
    const n = sum.live.length;
    dot.className = `dot ${n ? "live" : "err"}`;
    el.innerHTML = `<span class="dot ${n ? "live" : "err"}"></span><span><b>${n} source${n > 1 ? "s" : ""} active${n > 1 ? "s" : ""}</b> : ${sum.live.map((s) => (s.id === "studios" ? "studios de jeu vidéo" : s.id === "companies" ? "pages carrières d'entreprises" : esc(s.label))).join(", ") || "aucune"}</span>` +
      (sum.off.length ? `<button type="button" class="link-btn" data-open-sources>+ ${sum.off.length} à activer avec une clé</button>` : "");
  }
  function renderSourcesDialog() {
    const st = state.status, box = $("#sources-list");
    if (!st) { box.innerHTML = `<p class="d-note">${NO_SERVER}</p>`; return; }
    const row = (s) => {
      const right = s.live
        ? `<span class="src-state">${icon("check")}Active</span>`
        : s.signup ? `<a class="btn btn-sm" href="${esc(s.signup)}" target="_blank" rel="noopener">Créer une clé${icon("arrow-up-right")}</a>` : "";
      const sub = s.note ? esc(s.note)
        : s.live ? (s.needs ? "Clé configurée" : "Sans clé, toujours active") : `${s.keyNote ? `${esc(s.keyNote)}<br>` : ""}${s.needs ? `À ajouter dans .env : <code>${esc(s.needs)}</code>` : "Coupée sur le site en ligne"}`;
      return `<li><span class="dot${s.live ? " live" : ""}"></span><div><b>${s.id === "studios" ? "Studios de jeu vidéo" : esc(s.label)}</b><small>${sub}</small></div>${right}</li>`;
    };
    box.innerHTML = [["France", st.sources.fr], ["International", st.sources.intl], ["Jeu vidéo", st.sources.game || []]]
      .filter(([, rows]) => rows.length)
      .map(([title, rows]) => `<div class="src-group"><h3>${title}</h3><ul class="src-list">${rows.map(row).join("")}</ul></div>`).join("");
  }
  document.addEventListener("click", (e) => {
    if (!e.target.closest("[data-open-sources]")) return;
    renderSourcesDialog();
    dlg.showModal();
  });
  dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });

  function renderCountdown() {
    const days = Math.ceil((new Date(2027, 10, 1) - new Date()) / 86400000);
    if (days > 0) { $("#countdown").textContent = `J-${fmtInt(days)}`; $("#eyebrow-cd").hidden = false; }
  }

  /* ================================================================ demarrage */
  // logo introuvable : retire, les initiales restent
  document.addEventListener("error", (e) => { if (e.target.matches?.("img[referrerpolicy]")) e.target.remove(); }, true);

  async function init() {
    if (ONLINE) { $("#sources-hint").hidden = true; $("#private-link").hidden = false; }
    saveFavs();
    syncTrack();
    renderMySearch();
    syncThemeMeta();
    renderCountdown();
    try {
      const st = await (await fetch("/api/status")).json();
      state.status = st;
      state.domains = st.domains || {};
      state.countries = st.countries || {};
      state.coverage = st.coverage || {};
      state.zones = st.zones || {};
    } catch { state.status = null; }
    if (!Object.keys(state.domains).length) {
      state.domains = Object.fromEntries(Object.entries(DOMAIN_META).map(([k, m]) => [k, m.label]));
    }
    renderCountries();
    renderZones();
    renderHomeStatus();
    setScope("fr");
    if (new URLSearchParams(location.search).has("alertes")) { history.replaceState(null, "", "/"); openMine("alerts"); }    // clic sur une notification
    else if (readUrl()) runSearch({ push: false, animate: false });
    else if (wide.matches) $("#q").focus({ preventScroll: true });
  }
  // outils partages avec account.js
  window.liotlec = { ONLINE, NO_SERVER, $, $$, icon, esc, debounce, initials, hashStr, fmtInt, fetchCommunes, locLabel, DOMAIN_META, DISTANCES, setAccount, searchWith, alerts, account: () => account };
  init();
})();
