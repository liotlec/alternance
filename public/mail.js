/* liotlec alternative · message de candidature et de relance, adapte a l'offre (utilise par app.js)
   Tout se passe dans la page : pas d'IA, rien n'est envoye. On n'ecrit que ce qui est dans le profil. */
"use strict";

/* ================================================================ redaction */
window.liotlecCompose = (() => {
  const fold = (s) => String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

  /* ---------------------------------------------------------------- technologies
     [nom, autres ecritures (expressions), "s" : respecter les majuscules (le nom est aussi un mot courant)] */
  const TECH = [
    ["C++", "c\\+\\+"], ["C#", "c#|c sharp"], [".NET", "\\.net|dotnet"], ["Python"], ["JavaScript", "javascript|js"], ["TypeScript"],
    ["Java"], ["Kotlin"], ["Swift", "Swift", "s"], ["Rust", "Rust", "s"], ["PHP"], ["Ruby"], ["Scala"], ["Perl"], ["Lua"], ["Bash", "bash|shell"], ["PowerShell"],
    ["SQL"], ["HTML", "html5?"], ["CSS", "css3?"], ["Assembleur", "assembleur|assembly"],
    ["React", "React(?:\\.?js)?|REACT", "s"], ["React Native"], ["Vue.js", "vue\\.?js|vue 3"], ["Angular"], ["Svelte"], ["Next.js", "next\\.?js"], ["Node.js", "node\\.?js|nodejs"],
    ["NestJS", "nest\\.?js"], ["Django"], ["Flask"], ["FastAPI"], ["Symfony"], ["Laravel"], ["Spring Boot"], ["Ruby on Rails", "ruby on rails|rails"], ["Flutter"], ["Android"], ["iOS"], ["Tailwind"],
    ["Docker"], ["Kubernetes", "kubernetes|k8s"], ["Terraform"], ["Ansible"], ["Jenkins"], ["GitLab CI", "gitlab[ -]?ci"], ["GitHub Actions"], ["CI/CD", "ci ?/ ?cd"],
    ["Git"], ["Linux"], ["AWS", "aws|amazon web services"], ["Azure"], ["GCP", "gcp|google cloud"], ["OpenStack"], ["VMware"], ["Nginx"], ["Grafana"], ["Prometheus"],
    ["PostgreSQL", "postgres(?:ql)?"], ["MySQL"], ["MongoDB", "mongo(?:db)?"], ["Redis"], ["Elasticsearch"], ["Oracle"], ["Kafka"], ["GraphQL"], ["API REST", "api rest|rest api|restful"],
    ["Pandas"], ["NumPy"], ["TensorFlow"], ["PyTorch"], ["scikit-learn", "scikit[ -]learn|sklearn"], ["Spark"], ["Airflow"], ["dbt"], ["Snowflake"], ["Databricks"], ["Power BI", "power ?bi"], ["Tableau", "Tableau Software|Tableau Desktop", "s"], ["LLM", "llms?"],
    ["Unity", "Unity(?: ?3D)?", "s"], ["Unreal Engine", "unreal(?: engine)?|ue[45]"], ["Godot"], ["OpenGL"], ["Vulkan"], ["DirectX"], ["HLSL"], ["Blender"],
    ["STM32"], ["FreeRTOS"], ["RTOS"], ["FPGA"], ["VHDL"], ["Arduino"], ["Raspberry Pi"], ["Qt"], ["ROS", "ROS2?", "s"], ["CMake"], ["MATLAB"],
    ["Wireshark"], ["Burp Suite"], ["Metasploit"], ["Splunk"], ["Active Directory"], ["SIEM"], ["Jira"], ["Agile", "agile|scrum"], ["Figma"],
  ];
  const around = (re, flags) => new RegExp(`(?<![\\p{L}\\p{N}])(?:${re})(?![\\p{L}\\p{N}+#])`, `u${flags}`);
  const literal = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const KNOWN = TECH.map(([name, re, strict]) => ({ name, test: around(re || literal(name), strict ? "" : "i"), whole: new RegExp(`^(?:${re || literal(name)}|${literal(name)})$`, "i") }));
  // noms d'une ou deux lettres : on ecarte "C'est", "R&D", "16 Go", "Go to market"
  const TINY = {
    C: /(?<![\p{L}\p{N}.&'’-])C(?![\p{L}\p{N}+#&'’.-])/u,
    R: /(?<![\p{L}\p{N}.&'’-])R(?![\p{L}\p{N}+#&'’.-])/u,
    Go: /(?<![\p{L}\p{N}.&'’-]|\d\s)(?:Golang|Go(?=\s*(?:[,;/)(\n]|$|(?:et|ou|and|or)\s)))/u,
  };

  // "python, k8s ,C" -> [{ name: "Python", test }, ...]
  function skillList(text) {
    const seen = new Set();
    return String(text || "").split(/[,;•|\n]+/).map((s) => s.trim().replace(/\.$/, "")).filter(Boolean).map((raw) => {
      const known = KNOWN.find((k) => k.whole.test(raw));
      if (known) return known;
      const tiny = Object.keys(TINY).find((k) => k.toLowerCase() === raw.toLowerCase() || (k === "Go" && /^golang$/i.test(raw)));
      return tiny ? { name: tiny, test: TINY[tiny] } : { name: raw, test: raw.length > 2 ? around(literal(raw), "i") : around(literal(raw), "") };
    }).filter((s) => !seen.has(fold(s.name)) && seen.add(fold(s.name)));
  }
  // ce que l'annonce cite : deja dans le profil / en plus
  function match(o, profile) {
    const ad = `${o.title || ""}\n${o.description || ""}`, mine = skillList(profile.skills);
    const both = mine.filter((s) => s.test.test(ad)), names = new Set(mine.map((s) => s.name));
    return { both: both.map((s) => s.name), rest: mine.filter((s) => !both.includes(s)).map((s) => s.name),
      more: KNOWN.filter((k) => !names.has(k.name) && k.test.test(ad)).map((k) => k.name) };
  }

  /* ---------------------------------------------------------------- morceaux de phrases */
  // "Développeur web (H/F)" -> "Développeur web"
  const GENDER = /[\s([\-–|]*(?<![\p{L}\p{N}])(?:[hfmwdx](?:\s*[/|]\s*(?:[hfmwdxn]|nb|div|gn))+|all genders|gn)(?![\p{L}\p{N}])[)\]]*/giu;
  const tidy = (s) => s.replace(/\s+/g, " ").replace(/^[\s\-–—:|,/]+|[\s\-–—:|,/]+$/g, "");
  const title = (o) => tidy(String(o.title || "").replace(GENDER, " ")) || o.title || "";
  // sans "Alternance -" au debut ou a la fin : l'objet du mail le dit deja
  const shortTitle = (o) => tidy(title(o).replace(/^[[(]?(?:alternance|apprentissage|stage)[\])]?\s*[-–—:|]\s*/i, "").replace(/\s*[-–—:|(]\s*(?:alternance|apprentissage|stage)\)?$/i, "")) || title(o);
  const monthOf = (ym, lang) => new Date(+ym.slice(0, 4), +ym.slice(5) - 1, 1).toLocaleDateString(lang, { month: "long", year: "numeric" });
  const list = (items, and) => (items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} ${and} ${items.at(-1)}`);
  const sentence = (s) => { const t = String(s || "").trim(); return t && t[0].toUpperCase() + t.slice(1) + (/[.!?…]$/.test(t) ? "" : "."); };
  const paragraphs = (...parts) => parts.map((p) => (Array.isArray(p) ? p.filter(Boolean).join(" ") : p)).filter(Boolean).join("\n\n");
  const lines = (...parts) => parts.filter(Boolean).join("\n");
  const EN = { francais: "French", anglais: "English", allemand: "German", espagnol: "Spanish", italien: "Italian", portugais: "Portuguese", arabe: "Arabic", chinois: "Chinese",
    japonais: "Japanese", russe: "Russian", neerlandais: "Dutch", natif: "native", native: "native", maternelle: "native", "langue maternelle": "native", courant: "fluent", bilingue: "bilingual", notions: "basic", debutant: "beginner", intermediaire: "intermediate" };
  const inEnglish = (s) => String(s || "").replace(/langue maternelle|\p{L}+/giu, (w) => EN[fold(w)] || w);

  const known = (o) => (o.company && !/non (communiqu|pr[ée]cis)|confidentiel/i.test(o.company) ? o.company : "");
  const is42 = (school) => /^(?:[ée]cole )?42\b/i.test(school);
  const farAway = (start) => (new Date(+start.slice(0, 4), +start.slice(5) - 1, 1) - Date.now()) / 86400000 > 150;
  function kindOf(o) {
    const c = fold(o.contract);
    if (c === "candidature spontanee") return "spont";
    if (o.country && o.country !== "fr") return "abroad";
    if (!c || /alternance|apprentissage|professionnalisation|apprentice/.test(c)) return "alt";
    return /stage|intern/.test(c) ? "stage" : "job";
  }
  const signature = (p, email) => lines([p.firstName, p.lastName].filter(Boolean).join(" "), p.phone, email, p.linkedin, p.github, p.website);
  const name = (p) => [p.firstName, p.lastName].filter(Boolean).join(" ");

  /* ---------------------------------------------------------------- messages */
  // opts : lang "fr" | "en", long, why (phrase personnelle), sent (relance : date d'envoi)
  function apply(o, p, email, { lang, long, why }) {
    const kind = kindOf(o), start = p.start || "2027-11", school = p.school || "42", m = match(o, p), hello = o.contact?.name;
    const early = long && kind !== "spont" && farAway(start), by = name(p) ? ` – ${name(p)}` : "";
    if (lang === "en") {
      const month = monthOf(start, "en-GB");
      return { subject: (kind === "spont" ? `Application – work-study from ${month}` : `Application – ${shortTitle(o)}`) + by,
        body: paragraphs(`Dear ${hello || "Hiring Team"},`,
          [kind === "spont" ? `I would like to apply for a work-study position at ${known(o) || "your company"}.` : `I am writing about your opening "${title(o)}".`,
            `I am a software engineering student at ${school}${is42(school) ? ", a project-based coding school in France," : ""} and I am looking for ${kind === "abroad" ? "an international experience" : "a work-study position (alternance)"} starting in ${month}.`],
          sentence(why),
          [m.both.length && `I already know ${list(m.both, "and")}, which your ad mentions.`, m.rest.length && `${m.both.length ? "Other skills" : "Skills"}: ${m.rest.join(", ")}.`],
          long && p.languages && `Languages: ${inEnglish(p.languages)}`,
          ["My CV is attached to this application.", early && "If the position starts earlier, I would be grateful if you could keep my profile in mind for that period.", "I would be glad to discuss it with you."],
          `Kind regards,\n${signature(p, email)}`).trim() };
    }
    const month = monthOf(start, "fr-FR"), from = (/^[aoé]/.test(month) ? "d'" : "de ") + month;      // "d'octobre", "de novembre"
    const label = /alternan|apprenti|\bstag(?:e|iaire)s?\b|\bintern(?:ship)?\b/i.test(shortTitle(o)) || kind === "abroad" ? "Candidature" : "Candidature alternance";
    return { subject: (kind === "spont" ? `Candidature spontanée – alternance à partir ${from}` : `${label} – ${shortTitle(o)}`) + by,
      body: paragraphs(`Bonjour${hello ? ` ${hello}` : ""},`,
        [kind === "spont" ? `Je vous adresse ma candidature spontanée pour rejoindre ${known(o) || "votre entreprise"}.` : `Votre offre « ${title(o)} » a retenu mon attention.`,
          `Actuellement en formation ${is42(school) ? `à ${school}${long ? ", école d'informatique où l'on apprend en réalisant des projets" : ""}` : `(${school})`}, je recherche ${kind === "abroad" ? "une expérience à l'international" : "une alternance"} à partir ${from}.`,
          kind === "stage" && "Votre annonce porte sur un stage : serait-il possible d'en faire une alternance ?",
          kind === "job" && "Votre annonce ne porte pas sur une alternance, mais ces missions m'intéressent : accueillez-vous aussi des alternants ?"],
        sentence(why),
        [m.both.length && `Je connais déjà ${list(m.both, "et")}, ${m.both.length > 1 ? "cités" : "cité"} dans votre annonce.`, m.rest.length && `${m.both.length ? "Autres compétences" : "Mes compétences"} : ${m.rest.join(", ")}.`],
        long && p.about,
        long && lines(p.languages && `Langues : ${p.languages}`, p.rhythm && `Rythme souhaité : ${p.rhythm}`),
        ["Mon CV est joint à cette candidature.", early && "Si le poste est à pourvoir plus tôt, je vous remercie de garder mon profil pour cette période.", "Je reste disponible pour un échange, par téléphone ou en visio."],
        `Bien cordialement,\n${signature(p, email)}`).trim() };
  }
  function followUp(o, p, email, { lang, why, sent }) {
    const spont = kindOf(o) === "spont", hello = o.contact?.name, at = known(o), day = window.liotlecDays?.label, by = name(p) ? ` – ${name(p)}` : "";
    if (lang === "en") {
      return { subject: `Follow-up: application – ${spont ? "work-study position" : shortTitle(o)}${by}`,
        body: paragraphs(`Dear ${hello || "Hiring Team"},`,
          [`I am following up on my application${spont ? "" : ` for the position "${title(o)}"`}${sent ? `, sent on ${day(sent, "en-GB")}` : ""}.`, `I am still very interested in this opportunity${at ? ` at ${at}` : ""} and would be glad to discuss it with you.`],
          sentence(why), "Thank you for your time.", `Kind regards,\n${signature(p, email)}`).trim() };
    }
    return { subject: (spont ? "Relance – candidature spontanée en alternance" : `Relance – candidature ${shortTitle(o)}`) + by,
      body: paragraphs(`Bonjour${hello ? ` ${hello}` : ""},`,
        [`Je me permets de revenir vers vous au sujet de ma candidature ${spont ? "spontanée" : `« ${title(o)} »`}${sent ? `, envoyée le ${day(sent)}` : ""}.`, `Cette opportunité${at ? ` chez ${at}` : ""} m'intéresse toujours beaucoup et je reste disponible pour un échange.`],
        sentence(why), "Je vous remercie par avance de votre retour.", `Bien cordialement,\n${signature(p, email)}`).trim() };
  }
  return { apply, followUp, match, sentence, title };
})();

/* ================================================================ fenetre "Mon message" */
// outils : $, icon, esc, toast, foreign(offre) : pays non francophone ; account() ; track : suivi (voir track.js)
window.liotlecMail = ({ $, icon, esc, toast, foreign, account, track }) => {
  const compose = window.liotlecCompose;
  const KEY = "liotlec:brouillons", LONG_KEY = "liotlec:message-long", MAX = 40;
  const MAX_LINK = 2000;      // au-dela, Windows coupe les liens mail
  const dlg = $("#mail-dialog"), box = $("#mail-body");
  let o = null, mode = "apply", d = null, undo = null, timer = 0;      // d : brouillon affiche

  /* ---------------------------------------------------------------- brouillons, gardes dans ce navigateur */
  const draftId = () => `${account()?.user.email || ""}|${mode}|${o.id}`;
  const readDrafts = () => { try { const v = JSON.parse(localStorage.getItem(KEY)); return Array.isArray(v) ? v : []; } catch { return []; } };
  let openedAs = "";
  function save() {
    clearTimeout(timer);
    if (!o || !openedAs) return;
    const others = readDrafts().filter(([id]) => id !== openedAs);
    if (d.edited || d.why) others.push([openedAs, d]);
    try { localStorage.setItem(KEY, JSON.stringify(others.slice(-MAX))); } catch { /* memoire pleine : tant pis */ }
  }
  const later = () => { clearTimeout(timer); timer = setTimeout(save, 400); };

  function write() {
    const acc = account(), sent = track.get(o.id)?.sent;
    return compose[mode](o, acc?.profile || {}, acc?.user.email || "", { lang: d.lang, long: d.long, why: d.why, sent });
  }
  function rewrite() { Object.assign(d, write(), { edited: false }); }

  /* ---------------------------------------------------------------- affichage */
  const chips = (names, cls = "") => names.map((n) => `<span class="tag ${cls}"><span>${esc(n)}</span></span>`).join("");
  function tipsHtml() {
    const acc = account();
    if (!acc) return `<p class="acc-tip">${icon("info")}<span><button type="button" class="link-btn" data-open-account="register">Crée ton compte</button> pour que ton nom, tes compétences et tes liens s'ajoutent tout seuls.</span></p>`;
    const p = acc.profile, m = compose.match(o, p);
    const missing = [[p.lastName, "ton nom"], [p.phone, "ton téléphone"], [p.skills, "tes compétences"], [p.about, "ta présentation"]].filter(([v]) => !v).map(([, t]) => t);
    return (mode === "apply" && (m.both.length || m.more.length) ? `<div class="m-match">
        ${m.both.length ? `<p><b>Tes points communs avec l'annonce</b>${chips(m.both, "m-yes")}</p>` : ""}
        ${m.more.length ? `<p><b>L'annonce cite aussi</b>${chips(m.more.slice(0, 8))}</p><small>Tu en connais ? <button type="button" class="link-btn" data-open-account="profile">Ajoute-les à ton profil</button>, ton message les citera.</small>` : ""}</div>` : "")
      + (missing.length ? `<p class="acc-tip">${icon("info")}<span>Il manque dans ton profil : ${missing.join(", ")}. <button type="button" class="link-btn" data-open-account="profile">Compléter</button></span></p>` : "")
      + (mode === "apply" && d.lang === "en" && d.long && p.about ? `<p class="acc-tip">${icon("info")}<span>Ta présentation est en français : elle n'est pas ajoutée au message en anglais.</span></p>` : "");
  }
  const seg = (key, label, options) => `<div class="seg" role="group" aria-label="${label}">${options.map(([v, t]) => `<button type="button" data-set="${key}" data-value="${v}" class="${String(d[key]) === String(v) ? "on" : ""}" aria-pressed="${String(d[key]) === String(v)}">${t}</button>`).join("")}</div>`;
  function footHtml() {
    const c = o.contact || {}, site = c.applyUrl || o.url, cv = account()?.cv;
    const attach = cv ? `<a class="btn" href="/api/account/cv?telecharger" download title="${esc(cv.name)}">${icon("download")}Mon CV</a>`
      : account() ? `<button type="button" class="btn" data-open-account="cv">${icon("plus")}Ajouter mon CV</button>` : "";
    return `${c.email ? `<a class="btn btn-primary" data-go="app">${icon("mail")}Ouvrir ma messagerie</a>
        <a class="btn" data-go="gmail" target="_blank" rel="noopener noreferrer">Ouvrir Gmail${icon("arrow-up-right")}</a>
        <button type="button" class="btn" data-go="copy">${icon("copy")}Copier</button>`
      : `<button type="button" class="btn btn-primary" data-go="copy">${icon("copy")}Copier le message</button>
        ${site ? `<a class="btn" data-go="site" href="${esc(site)}" target="_blank" rel="noopener">Aller postuler${icon("arrow-up-right")}</a>` : ""}`}
      ${mode === "apply" ? attach : ""}`;
  }
  function render() {
    const c = o.contact || {}, company = o.company || "";
    box.innerHTML = `<span class="dialog-ic">${icon(mode === "apply" ? "send" : "refresh")}</span>
      <h2 id="mail-title">${mode === "apply" ? "Mon message de candidature" : "Mon message de relance"}</h2>
      <p class="dialog-lede">${esc(compose.title(o))}${company ? ` · ${esc(company)}` : ""}</p>
      <div class="m-opts">${mode === "apply" ? seg("long", "Longueur", [[true, "Complet"], [false, "Court"]]) : ""}${seg("lang", "Langue", [["fr", "Français"], ["en", "Anglais"]])}</div>
      <div class="f-grid">
        <label class="f wide"><span>Ta touche perso<small>une phrase, ça change tout</small></span>
          <input type="text" id="mail-why" maxlength="300" autocomplete="off" value="${esc(d.why)}" placeholder="${mode === "apply" ? "Ce qui te plaît chez eux, un de tes projets proche du poste…" : "Une nouveauté depuis ta candidature…"}"></label>
        ${c.email ? `<p class="m-to wide"><span>À</span><b>${esc(c.email)}</b><button type="button" class="mini-btn" data-copy="${esc(c.email)}" title="Copier l'adresse" aria-label="Copier l'adresse">${icon("copy")}</button></p>` : ""}
        <label class="f wide"><span>Objet</span><input type="text" id="mail-subject" maxlength="250" autocomplete="off"></label>
        <label class="f wide"><span>Message<small>modifiable</small></span><textarea id="mail-text" rows="14" maxlength="6000" spellcheck="true"></textarea></label>
      </div>
      <p class="m-undo" id="mail-undo" hidden></p>
      <div id="mail-tips">${tipsHtml()}</div>
      <div class="f-foot m-foot">${footHtml()}</div>
      <p class="acc-tip">${icon("info")}<span>${c.email ? "Rien ne part sans toi : relis ton message, joins ton CV, puis envoie." : "Pas de mail publié pour cette offre : colle ce message sur le site de l'annonce et ajoute ton CV."}</span></p>
      <div class="m-done" id="mail-done" hidden></div>`;
    fill();
  }
  // remet le texte et les liens a jour sans toucher au champ en cours de saisie
  function fill() {
    const subject = $("#mail-subject"), text = $("#mail-text");
    if (subject.value !== d.subject) subject.value = d.subject;
    if (text.value !== d.body) text.value = d.body;
    links();
    const el = $("#mail-undo");
    el.hidden = !(undo || d.edited);
    el.innerHTML = undo ? `Ton texte a été réécrit. <button type="button" class="link-btn" data-undo>Reprendre mon texte</button>`
      : d.edited ? `Texte modifié par toi. <button type="button" class="link-btn" data-reset>Repartir du modèle</button>` : "";
  }
  let mustPaste = { app: false, gmail: false };
  function links() {
    const to = o.contact?.email;
    if (!to) return;
    const q = encodeURIComponent, body = q(d.body.replace(/\r?\n/g, "\r\n")), subject = q(d.subject);
    const app = `mailto:${q(to).replace(/%40/g, "@")}?subject=${subject}`, gmail = `https://mail.google.com/mail/?view=cm&fs=1&to=${q(to)}&su=${subject}`;
    mustPaste = { app: app.length + body.length + 6 > MAX_LINK, gmail: gmail.length + body.length + 6 > 7000 };
    $('[data-go="app"]', box).href = mustPaste.app ? app : `${app}&body=${body}`;
    $('[data-go="gmail"]', box).href = mustPaste.gmail ? gmail : `${gmail}&body=${body}`;
  }

  /* ---------------------------------------------------------------- ouverture */
  function load() {
    openedAs = draftId();
    const saved = readDrafts().find(([id]) => id === openedAs)?.[1];
    let long = true;
    try { long = localStorage.getItem(LONG_KEY) !== "non"; } catch { /* stockage indisponible */ }
    d = { lang: foreign(o) ? "en" : "fr", long, why: "", edited: false, subject: "", body: "", ...saved };
    undo = null;
    if (!d.edited) rewrite();
  }
  function open(offer, how = "apply") {
    if (dlg.open) return;
    o = offer; mode = how;
    load(); render();
    dlg.showModal();
    $(".dialog-inner", dlg).scrollTop = 0;
    $("#mail-why").focus({ preventScroll: true });
  }
  // profil, CV ou connexion changes pendant que la fenetre est ouverte
  function refresh() {
    if (!dlg.open) return;
    openedAs = draftId();         // si on vient de se connecter, le brouillon suit
    if (!d.edited) rewrite();
    render(); save();
  }

  /* ---------------------------------------------------------------- actions */
  function setOption(key, value) {
    const v = key === "long" ? value === "true" : value;
    if (d[key] === v) return;
    if (d.edited) undo = { ...d };
    d[key] = v;
    if (key === "long") { try { localStorage.setItem(LONG_KEY, v ? "oui" : "non"); } catch { /* stockage indisponible */ } }
    rewrite();
    box.querySelectorAll(`[data-set="${key}"]`).forEach((b) => { const on = b.dataset.value === value; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); });
    $("#mail-tips").innerHTML = tipsHtml();
    fill(); save();
  }
  // phrase personnelle : dans un texte deja modifie, on ne change que cette phrase
  function setWhy(value) {
    const before = compose.sentence(d.why), after = compose.sentence(value);
    d.why = value;
    if (!d.edited) rewrite();
    else if (before && d.body.includes(before)) d.body = after ? d.body.replace(before, () => after) : d.body.replace(new RegExp(`${before.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\n*`), "");
    else if (after) {
      const parts = d.body.split("\n\n");
      parts.splice(Math.min(2, parts.length), 0, after);      // apres "Bonjour" et la premiere phrase
      d.body = parts.join("\n\n");
    }
    fill(); later();
  }
  async function copy(text, said) {
    try { await navigator.clipboard.writeText(text); toast(said, "copy"); return true; }
    catch { /* refuse par le navigateur : ancienne methode ci-dessous */ }
    const el = $("#mail-text"), focus = document.activeElement;
    el.select();
    const ok = document.execCommand("copy");
    if (ok) { el.setSelectionRange(0, 0); focus?.focus({ preventScroll: true }); toast(said, "copy"); }
    else { toast("Copie impossible : fais Ctrl + C, le texte est sélectionné", "info"); }
    return ok;
  }
  // une fois le message parti, une ligne propose de le noter dans le suivi
  function askDone() {
    const status = track.get(o.id)?.status, el = $("#mail-done");
    if (mode === "apply" ? status && status !== "todo" : !status) return;
    el.innerHTML = `<b>${mode === "apply" ? "Candidature envoyée ?" : "Relance envoyée ?"}</b><span>Je te rappellerai de relancer dans 10 jours.</span>
      <button type="button" class="btn btn-sm" data-done>${icon("check")}Oui, noter dans mon suivi</button>`;
    el.hidden = false;
    el.scrollIntoView({ block: "nearest" });
  }
  box.addEventListener("click", (e) => {
    const b = e.target.closest("button, a");
    if (!b) return;
    if (b.dataset.set) setOption(b.dataset.set, b.dataset.value);
    else if ("undo" in b.dataset) {
      const now = undo; undo = null; d = now;
      render(); save();
    } else if ("reset" in b.dataset) { undo = { ...d }; rewrite(); fill(); save(); }
    else if ("done" in b.dataset) { const offer = o; save(); dlg.close(); track.mark(offer, mode === "apply" ? "sent" : "followed"); }
    else if (b.dataset.go) {
      const go = b.dataset.go;
      if (go === "copy") copy(d.body, "Message copié");
      else if (mustPaste[go]) copy(d.body, "Message long : il est copié, colle-le dans le mail");
      askDone();
    }
  });
  box.addEventListener("input", (e) => {
    if (e.target.id === "mail-why") return setWhy(e.target.value);
    if (e.target.id !== "mail-subject" && e.target.id !== "mail-text") return;
    d.subject = $("#mail-subject").value; d.body = $("#mail-text").value;
    d.edited = true; undo = null;
    fill(); later();
  });
  let downOutside = false;
  dlg.addEventListener("pointerdown", (e) => { downOutside = e.target === dlg; });
  dlg.addEventListener("click", (e) => { if (e.target === dlg && downOutside) dlg.close(); });
  dlg.addEventListener("close", save);
  return { open, refresh };
};
