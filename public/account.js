/* liotlec alternative · compte (inscription, profil, recherche enregistree, CV) */
(() => {
  "use strict";
  const { ONLINE, NO_SERVER, $, $$, icon, esc, debounce, initials, hashStr, fmtInt, fetchCommunes, locLabel, DOMAIN_META, DISTANCES, setAccount, searchWith, alerts } = window.liotlec;

  const API = "/api/account";
  const MAX_CV = 5 * 1024 * 1024;
  const OLD_SERVER = ONLINE ? NO_SERVER : "Les comptes viennent d'être ajoutés : ferme la fenêtre noire de lancer.bat, relance lancer.bat, puis recharge cette page.";
  const dlg = $("#account-dialog"), body = $("#account-body");
  let me = null;               // compte connecte, ou null
  let prefLoc = null;          // ville choisie dans "Ma recherche"
  let ready = false, problem = "";

  /* ================================================================ serveur */
  async function api(method, path = "", data, headers = {}) {
    let res;
    try {
      res = await fetch(API + path, {
        method, credentials: "same-origin",
        headers: method === "GET" ? {} : { "X-Liotlec": "1", ...(data instanceof Blob ? {} : { "Content-Type": "application/json" }), ...headers },
        body: method === "GET" ? undefined : data instanceof Blob ? data : JSON.stringify(data || {}),
      });
    } catch { throw new Error(NO_SERVER); }
    const json = await res.json().catch(() => null);
    if (!json) throw new Error(OLD_SERVER);
    if (res.status === 401 && me) { apply(null); render(); throw new Error(json.error); }
    if (!res.ok) throw new Error(json.error || `Erreur ${res.status}`);
    return json;
  }

  function apply(data) {
    me = data && data.user ? data : null;
    prefLoc = me?.prefs?.loc || null;
    const btn = $("#account-btn");
    btn.classList.toggle("signed", !!me);
    btn.title = me ? `Mon compte (${me.user.email})` : "Se connecter ou créer un compte";
    btn.setAttribute("aria-label", me ? "Mon compte" : "Se connecter ou créer un compte");
    btn.innerHTML = me ? avatar() : icon("user");
    setAccount(me);
  }
  const fullName = () => [me.profile.firstName, me.profile.lastName].filter(Boolean).join(" ") || me.user.email;
  const avatar = () => `<span class="acc-avatar" style="--h:${hashStr(me.user.email) % 360}" aria-hidden="true">${esc(initials(fullName()))}</span>`;

  /* ================================================================ elements de formulaire */
  const field = (name, label, value = "", { type = "text", max = 100, ph = "", auto = "off", wide = false, hint = "", req = false, mode = "" } = {}) =>
    `<label class="f${wide ? " wide" : ""}"><span>${label}${hint ? `<small>${hint}</small>` : ""}</span>
      <input name="${name}" type="${type}" value="${esc(value)}" maxlength="${max}" placeholder="${esc(ph)}" autocomplete="${auto}"${mode ? ` inputmode="${mode}"` : ""}${req ? " required" : ""}></label>`;
  const password = (name, label, auto, wide = true) =>
    `<label class="f${wide ? " wide" : ""}"><span>${label}</span><span class="f-pass"><input name="${name}" type="password" maxlength="200" autocomplete="${auto}"${auto === "new-password" ? ' minlength="8"' : ""} required><button type="button" class="link-btn" data-show>Afficher</button></span></label>`;
  const select = (name, label, options, value) =>
    `<label class="f"><span>${label}</span><select name="${name}">${options.map(([v, t]) => `<option value="${esc(v)}"${String(v) === String(value) ? " selected" : ""}>${esc(t)}</option>`).join("")}</select></label>`;
  const submit = (label, ic = "check") => `<div class="f-foot wide"><button class="btn btn-primary">${icon(ic)}${label}</button><p class="f-msg" role="status"></p></div>`;

  function say(form, text, ok = false) {
    const el = $(".f-msg", form);
    el.textContent = text;
    el.classList.toggle("ok", ok);
    clearTimeout(el.t);
    if (ok) el.t = setTimeout(() => { el.textContent = ""; }, 3500);
  }

  /* ================================================================ connexion / inscription */
  let authMode = "register";
  function authHtml() {
    const reg = authMode === "register";
    return `<span class="dialog-ic">${icon("user")}</span>
      <h2 id="account-title">${reg ? "Crée ton compte" : "Content de te revoir"}</h2>
      <p class="dialog-lede">${reg ? "Ton profil, ton CV et ta recherche, prêts pour chaque candidature." : "Retrouve ton profil, ton CV, tes favoris et ton suivi."}</p>
      <div class="seg acc-seg" role="group" aria-label="Compte">
        <button type="button" data-auth="register" class="${reg ? "on" : ""}">Créer un compte</button>
        <button type="button" data-auth="login" class="${reg ? "" : "on"}">Se connecter</button>
      </div>
      <form class="f-grid" data-form="${authMode}">
        ${reg ? field("firstName", "Prénom", "", { max: 60, auto: "given-name", wide: true, req: true }) : ""}
        ${field("email", "Adresse mail", "", { type: "email", max: 200, auto: "username", wide: true, req: true })}
        ${password("password", reg ? "Mot de passe <small>8 caractères au moins</small>" : "Mot de passe", reg ? "new-password" : "current-password")}
        ${reg && ONLINE ? field("invite", "Code d'invitation", "", { max: 100, wide: true, req: true, hint: "donné par la personne qui gère le site" }) : ""}
        ${submit(reg ? "Créer mon compte" : "Me connecter", "arrow-right")}
      </form>
      ${reg ? "" : `<details class="acc-forgot"><summary>Mot de passe oublié ?</summary><p>${ONLINE ? "Écris à la personne qui gère le site : elle peut t'en donner un nouveau, sans jamais voir l'ancien."
        : "Ouvre un terminal dans le dossier <code>alternance-finder</code> et lance :<br><code>python accounts.py mot-de-passe ton@adresse.fr</code>"}</p></details>`}
      <p class="acc-private">${icon("shield")}<span>${ONLINE ? "Site privé, sur invitation. Ton profil et ton CV ne sont visibles que par toi dans l'appli. <a href=\"/confidentialite\">Ce qui est enregistré</a>"
        : "Ton compte est enregistré sur ce PC seulement, dans le dossier <code>data</code>. Il n'est jamais publié sur GitHub."}</span></p>`;
  }

  /* ================================================================ profil */
  // ce qui rend une candidature complete : sert a la barre de progression
  function steps() {
    const p = me.profile;
    return [
      [true, "", ""],      // le compte lui-meme
      [me.cv, "ajoute ton CV", "cv"], [p.lastName, "ajoute ton nom", "profile"], [p.phone, "ajoute ton téléphone", "profile"],
      [p.skills, "ajoute tes compétences", "profile"], [p.github || p.linkedin || p.website, "ajoute un lien (GitHub, LinkedIn…)", "profile"],
      [p.about, "présente-toi en quelques lignes", "profile"], [me.prefs, "enregistre ta recherche", "search"],
      [!me.alerts || me.alerts.list.length, "crée une alerte", "alerts"],
    ];
  }
  function headHtml() {
    const all = steps(), done = all.filter(([ok]) => ok).length, next = all.find(([ok]) => !ok);
    const pct = Math.round((done / all.length) * 100);
    return `${avatar()}
      <div class="acc-who"><h2 id="account-title">${esc(fullName())}</h2><p>${esc(me.user.email)}</p></div>
      <div class="acc-progress"><div class="bar" role="progressbar" aria-label="Profil complet" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"><i style="width:${pct}%"></i></div>
        <p><b>${pct} %</b> ${next ? `· prochaine étape : <button type="button" class="link-btn" data-tab="${next[2]}">${next[1]}</button>` : "· ton dossier est complet"}</p></div>`;
  }

  function startOptions(value) {
    const now = new Date(), list = [];
    for (let i = 1; i <= 30; i++) {
      const d = new Date(now.getFullYear(), now.getMonth() + i, 1);
      list.push(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`);
    }
    if (value && !list.includes(value)) list.unshift(value);
    return list.map((v) => {
      const t = new Date(+v.slice(0, 4), +v.slice(5) - 1, 1).toLocaleDateString("fr-FR", { month: "long", year: "numeric" });
      return [v, t[0].toUpperCase() + t.slice(1)];
    });
  }
  function profileHtml() {
    const p = me.profile;
    return `<form class="f-grid" data-form="profile">
      ${field("firstName", "Prénom", p.firstName, { max: 60, auto: "given-name", req: true })}
      ${field("lastName", "Nom", p.lastName, { max: 60, auto: "family-name" })}
      ${field("phone", "Téléphone", p.phone, { type: "tel", max: 30, auto: "tel" })}
      ${field("school", "École", p.school, { max: 80, ph: "42" })}
      ${select("start", "Début souhaité", startOptions(p.start), p.start)}
      ${field("rhythm", "Rythme", p.rhythm, { max: 80, ph: "Ex. 3 semaines / 1 semaine" })}
      ${field("skills", "Compétences", p.skills, { max: 400, wide: true, hint: "servent au score « fait pour toi »", ph: "C, C++, Python, Docker, Git…" })}
      ${field("languages", "Langues", p.languages, { max: 200, wide: true, ph: "Français, anglais B2…" })}
      ${field("github", "GitHub", p.github, { max: 200, wide: true, ph: "github.com/ton-pseudo", mode: "url" })}
      ${field("linkedin", "LinkedIn", p.linkedin, { max: 200, wide: true, ph: "linkedin.com/in/ton-nom", mode: "url" })}
      ${field("website", "Site ou portfolio", p.website, { max: 200, wide: true, mode: "url" })}
      <label class="f wide"><span>Présentation<small>ajoutée à tes mails de candidature</small></span>
        <textarea name="about" rows="4" maxlength="800" placeholder="Deux ou trois phrases : ce que tu sais faire, un projet dont tu es fier, ce que tu cherches.">${esc(p.about)}</textarea></label>
      ${submit("Enregistrer")}
    </form>`;
  }

  /* ================================================================ recherche enregistree */
  const CONTRATS = [["apprentissage", "Apprentissage"], ["pro", "Contrat pro"], ["tous", "Les deux"], ["stage", "Les deux + stages"]];
  function searchHtml() {
    const p = me.prefs || { q: "", domain: "", contrat: "apprentissage", distance: 30, published: false };
    const domains = [["", "Tous les métiers de 42"], ...Object.entries(DOMAIN_META).map(([k, m]) => [k, m.label])];
    return `<form class="f-grid" data-form="prefs">
      ${select("domain", "Métier", domains, p.domain)}
      ${field("q", "Mots-clés", p.q, { ph: "Python, React… (facultatif)" })}
      <div class="f"><label for="pref-loc"><span>Ville<small>vide : toute la France</small></span></label>
        <input id="pref-loc" type="text" value="${esc(prefLoc ? locLabel(prefLoc) : "")}" placeholder="Ville ou code postal" autocomplete="off" spellcheck="false"
          role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="pref-suggest">
        <ul class="suggest acc-suggest" id="pref-suggest" role="listbox" hidden></ul></div>
      ${select("distance", "Rayon", [...DISTANCES.map((d) => [d, `${d} km`]), ["all", "Toute la France"]], p.distance)}
      ${select("contrat", "Contrat", CONTRATS, p.contrat)}
      <label class="f-check"><input type="checkbox" name="published"${p.published ? " checked" : ""}><span>Seulement les offres publiées<small>sans les entreprises à contacter</small></span></label>
      <div class="f-foot wide"><button class="btn btn-primary">${icon("check")}Enregistrer</button>
        <button type="submit" class="btn" value="run">${icon("search")}Enregistrer et chercher</button><p class="f-msg" role="status"></p></div>
    </form>`;
  }
  const readPrefs = (form) => {
    const d = new FormData(form), dist = d.get("distance");
    return { q: d.get("q"), domain: d.get("domain"), contrat: d.get("contrat"), distance: dist === "all" ? "all" : +dist, published: d.has("published"), loc: prefLoc };
  };

  // ville : memes suggestions que la recherche principale
  let sugg = [], active = -1, seq = 0;
  function renderSugg() {
    const ul = $("#pref-suggest"), input = $("#pref-loc");
    if (!ul) return;
    ul.hidden = !sugg.length;
    input.setAttribute("aria-expanded", String(!!sugg.length));
    ul.innerHTML = sugg.map((s, i) => `<li role="option" id="psug-${i}" data-i="${i}" aria-selected="${i === active}"><span class="s-ic">${icon("pin")}</span><b>${esc(s.nom)}</b><small>${esc(s.cp)}</small></li>`).join("");
    if (active >= 0) input.setAttribute("aria-activedescendant", `psug-${active}`); else input.removeAttribute("aria-activedescendant");
  }
  function pickPref(l) { prefLoc = l; $("#pref-loc").value = locLabel(l); seq++; sugg = []; active = -1; renderSugg(); }
  const lookup = debounce(async (text) => {
    const n = ++seq, list = await fetchCommunes(text).catch(() => []);
    if (n === seq) { sugg = list.slice(0, 5); active = -1; renderSugg(); }
  }, 160);
  body.addEventListener("input", (e) => { if (e.target.id === "pref-loc") { prefLoc = null; lookup(e.target.value); } });
  body.addEventListener("keydown", (e) => {
    if (e.target.id !== "pref-loc" || !sugg.length) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      active = (active + (e.key === "ArrowDown" ? 1 : -1) + sugg.length) % sugg.length;
      renderSugg();
    } else if (e.key === "Enter" && active >= 0) { e.preventDefault(); pickPref(sugg[active]); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); sugg = []; renderSugg(); }
  });
  body.addEventListener("mousedown", (e) => {
    const li = e.target.closest("#pref-suggest li");
    if (li) { e.preventDefault(); pickPref(sugg[+li.dataset.i]); }
  });
  body.addEventListener("focusout", (e) => { if (e.target.id === "pref-loc") setTimeout(() => { sugg = []; renderSugg(); }, 120); });

  /* ================================================================ CV */
  const size = (n) => (n < 1024 * 1024 ? `${fmtInt(Math.max(1, Math.round(n / 1024)))} Ko` : `${(n / 1048576).toFixed(1).replace(".", ",")} Mo`);
  function cvHtml() {
    const cv = me.cv;
    return `${cv ? `<div class="cv-card"><span class="cv-ic">PDF</span>
        <div><b>${esc(cv.name)}</b><small>${size(cv.size)} · ajouté le ${new Date(cv.added * 1000).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" })}</small></div></div>
      <div class="cv-actions"><a class="btn btn-sm" href="${API}/cv" target="_blank" rel="noopener">${icon("arrow-up-right")}Ouvrir</a>
        <a class="btn btn-sm" href="${API}/cv?telecharger" download>${icon("download")}Télécharger</a>
        <button type="button" class="btn btn-sm danger" data-confirm="cv">Supprimer</button></div>` : ""}
      <label class="cv-drop" id="cv-drop"><input type="file" id="cv-file" class="vh" accept="application/pdf,.pdf">
        <span class="spinner" aria-hidden="true"></span>${icon("upload")}<b>${cv ? "Remplacer mon CV" : "Choisis ton CV"}</b><small>ou dépose-le ici · PDF, 5 Mo au maximum</small></label>
      <p class="f-msg" id="cv-msg" role="status"></p>
      <p class="acc-tip">${icon("info")}<span>Ton CV est à portée de main dans chaque offre, dans « Mon message ». Un lien mail ne peut pas joindre un fichier tout seul : tu l'ajoutes au moment d'envoyer.</span></p>`;
  }
  async function sendCv(file) {
    const drop = $("#cv-drop"), msg = (t, ok) => { const el = $("#cv-msg"); if (el) { el.textContent = t; el.classList.toggle("ok", !!ok); } };
    if (!file || drop.classList.contains("busy")) return;
    if (file.size > MAX_CV) return msg("Ce fichier est trop lourd : 5 Mo au maximum.");
    if (!(await file.slice(0, 1024).text()).includes("%PDF-")) return msg("Ton CV doit être un fichier PDF. Depuis Word ou Google Docs : Fichier, puis Enregistrer au format PDF.");
    drop.classList.add("busy"); msg("");
    try {
      apply(await api("PUT", "/cv", file.slice(0, file.size, "application/pdf"), { "X-File-Name": encodeURIComponent(file.name) }));
      refresh("cv"); msg("CV enregistré.", true);
    } catch (err) { msg(err.message); }
    finally { $("#cv-drop")?.classList.remove("busy"); if ($("#cv-file")) $("#cv-file").value = ""; }
  }
  body.addEventListener("change", (e) => { if (e.target.id === "cv-file") sendCv(e.target.files[0]); });
  // un fichier lache a cote de la zone ne doit pas remplacer la page
  for (const type of ["dragover", "drop"]) dlg.addEventListener(type, (e) => {
    if (![...(e.dataTransfer?.types || [])].includes("Files")) return;
    e.preventDefault();
    const drop = $("#cv-drop"), over = !!e.target.closest?.("#cv-drop");
    drop?.classList.toggle("over", type === "dragover" && over);
    if (type === "drop" && over) sendCv(e.dataTransfer.files[0]);
  });
  dlg.addEventListener("dragleave", (e) => { if (e.target.closest?.("#cv-drop")) $("#cv-drop").classList.remove("over"); });

  /* ================================================================ compte */
  const securityHtml = () => `
      <section class="acc-block"><h3>Adresse mail</h3><form class="f-grid" data-form="email">
        ${field("email", "Nouvelle adresse", me.user.email, { type: "email", max: 200, auto: "username", req: true })}
        ${password("current", "Mot de passe actuel", "current-password", false)}${submit("Changer l'adresse", "mail")}</form></section>
      <section class="acc-block"><h3>Mot de passe</h3><form class="f-grid" data-form="password">
        <input type="email" class="vh" value="${esc(me.user.email)}" autocomplete="username" tabindex="-1" aria-hidden="true" readonly>
        ${password("current", "Actuel", "current-password", false)}${password("password", "Nouveau", "new-password", false)}${submit("Changer le mot de passe", "key")}</form></section>
      <section class="acc-block"><h3>Supprimer le compte</h3><p class="d-note">Ton profil, ton CV, tes favoris, tes alertes et ton suivi de candidatures seront effacés ${ONLINE ? "du site" : "de ce PC"}, sans retour en arrière.</p><form class="f-grid" data-form="delete">
        ${password("current", "Mot de passe actuel", "current-password")}
        <div class="f-foot wide"><button class="btn danger" data-confirm="delete">Supprimer mon compte</button><p class="f-msg" role="status"></p></div></form></section>
      <button type="button" class="btn acc-out" data-logout>${icon("logout")}Me déconnecter</button>`;

  /* ================================================================ affichage */
  const TABS = { profile: ["Profil", profileHtml], search: ["Recherche", searchHtml], alerts: ["Alertes", () => alerts.tabHtml()], cv: ["CV", cvHtml], security: ["Compte", securityHtml] };
  let tab = "profile";
  function render() {
    if (!ready || problem) {
      body.innerHTML = `<span class="dialog-ic">${icon("user")}</span><h2 id="account-title">Mon compte</h2><p class="dialog-lede">${esc(problem || "Chargement…")}</p>`;
    } else if (!me) {
      body.innerHTML = authHtml();
    } else {
      body.innerHTML = `<div class="acc-head">${headHtml()}</div>
        <div class="seg acc-seg" role="tablist" aria-label="Mon compte">${Object.entries(TABS).map(([k, [label]]) => `<button type="button" role="tab" id="tab-${k}" aria-controls="panel-${k}" data-tab="${k}">${label}</button>`).join("")}</div>
        ${Object.entries(TABS).map(([k, [, html]]) => `<div role="tabpanel" id="panel-${k}" aria-labelledby="tab-${k}">${html()}</div>`).join("")}`;
      showTab(tab);
    }
  }
  function showTab(k) {
    tab = k in TABS ? k : "profile";
    for (const name of Object.keys(TABS)) {
      $(`#panel-${name}`).hidden = name !== tab;
      const b = $(`#tab-${name}`);
      b.classList.toggle("on", name === tab);
      b.setAttribute("aria-selected", String(name === tab));
    }
  }
  // apres un enregistrement : on ne touche pas aux autres onglets, ou une saisie est peut-etre en cours
  function refresh(panel) {
    $(".acc-head", body).innerHTML = headHtml();
    if (panel) $(`#panel-${panel}`).innerHTML = TABS[panel][1]();
  }

  // onglet Alertes redessine quand elles changent
  window.liotlec.refreshAlerts = (data) => {
    if (!me) return;
    me.alerts = data;
    if ($(".acc-head", body)) refresh("alerts");
  };
  window.liotlec.openAccount = (where) => open(where);
  window.liotlec.api = api;
  function open(where) {
    if (where in TABS) tab = where;
    if (where === "login" || where === "register") authMode = where;
    if (!me || !$(".acc-head", body)) render(); else showTab(tab);
    if (!dlg.open) dlg.showModal();
    if (!me && !problem) $("form input", body)?.focus();
    if (problem) load();          // le serveur a peut-etre ete relance entre-temps
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-open-account]");
    if (b) open(b.dataset.openAccount);
  });
  // clic a cote de la fenetre : la ferme (mais pas une selection de texte qui finit dehors)
  let downOutside = false;
  dlg.addEventListener("pointerdown", (e) => { downOutside = e.target === dlg; });
  dlg.addEventListener("click", (e) => { if (e.target === dlg && downOutside) dlg.close(); });

  /* ================================================================ actions */
  const ACTIONS = {
    async register(d) { apply(await api("POST", "/register", d)); tab = "cv"; render(); },
    async login(d) { apply(await api("POST", "/login", d)); tab = "profile"; render(); },
    async profile(d, form) {
      apply(await api("POST", "/profile", d));
      for (const [k, v] of Object.entries(me.profile)) if (form.elements[k]) form.elements[k].value = v;   // liens completes par https://
      refresh(); say(form, "Profil enregistré.", true);
    },
    async prefs(_, form, run) {
      const typed = $("#pref-loc").value.trim();
      if (typed && !prefLoc) {        // ville tapee sans etre choisie : on prend la premiere proposee
        const [first] = await fetchCommunes(typed).catch(() => []);
        if (!first) throw new Error("Ville introuvable : choisis-la dans la liste.");
        pickPref(first);
      }
      const prefs = readPrefs(form);
      apply(await api("POST", "/prefs", prefs));
      refresh();
      if (run) { dlg.close(); searchWith(me.prefs); } else say(form, "Recherche enregistrée.", true);
    },
    async email(d, form) {
      apply(await api("POST", "/email", d));
      form.elements.current.value = ""; refresh(); say(form, "Adresse changée.", true);
    },
    async password(d, form) { apply(await api("POST", "/password", d)); form.reset(); say(form, "Mot de passe changé.", true); },
    async delete(d) { await api("POST", "/delete", d); apply(null); authMode = "register"; render(); },
  };
  // suppression : il faut cliquer deux fois
  function confirmed(b) {
    if (b.classList.contains("sure")) return true;
    const label = b.textContent;
    b.classList.add("sure"); b.textContent = "Clique encore pour confirmer";
    setTimeout(() => { if (b.isConnected) { b.classList.remove("sure"); b.textContent = label; } }, 4000);
    return false;
  }
  body.addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = e.target, kind = form.dataset.form, btn = e.submitter || $("button.btn", form);
    if (form.classList.contains("sending") || (kind === "delete" && !confirmed(btn))) return;
    form.classList.add("sending"); say(form, "");
    try { await ACTIONS[kind](Object.fromEntries(new FormData(form)), form, btn.value === "run"); }
    catch (err) { if (form.isConnected) say(form, err.message); else { const f = $("form", body); if (f) say(f, err.message); } }
    finally { form.classList.remove("sending"); }
  });
  body.addEventListener("click", async (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.auth && b.dataset.auth !== authMode) {
      const mail = $('[name="email"]', body).value;
      authMode = b.dataset.auth; render();
      $('[name="email"]', body).value = mail;
      $("form input", body).focus();
    } else if (b.dataset.tab) showTab(b.dataset.tab);
    else if ("show" in b.dataset) {
      const input = b.previousElementSibling, hidden = input.type === "password";
      input.type = hidden ? "text" : "password";
      b.textContent = hidden ? "Masquer" : "Afficher";
    } else if ("logout" in b.dataset) {
      try { await api("POST", "/logout"); apply(null); authMode = "login"; render(); dlg.close(); } catch (err) { problem = err.message; render(); problem = ""; }
    } else if (b.dataset.confirm === "cv" && confirmed(b)) {
      try { apply(await api("DELETE", "/cv")); refresh("cv"); } catch (err) { if ($("#cv-msg")) $("#cv-msg").textContent = err.message; }
    }
  });

  /* ================================================================ favoris du compte */
  window.liotlec.saveFavs = (change) => api("POST", "/favs", change);
  window.liotlec.saveTrack = (change) => api("POST", "/track", change);      // suivi des candidatures

  async function load() {
    try { apply(await api("GET")); problem = ""; } catch (err) { problem = err.message; }
    ready = true;
    if (dlg.open) render();
    else if (ONLINE && !me && !problem) open("login");      // site prive : rien a faire sans compte
  }
  load();
})();
