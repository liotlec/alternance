/* liotlec alternative · suivi des candidatures et nouvelles offres (utilise par app.js) */
"use strict";

/* ================================================================ dates "AAAA-MM-JJ", a l'heure locale */
window.liotlecDays = (() => {
  const str = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const parse = (s) => new Date(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10));
  const today = () => str(new Date());
  const add = (s, n) => { const d = parse(s); d.setDate(d.getDate() + n); return str(d); };
  const until = (s) => Math.round((parse(s) - parse(today())) / 86400000);      // nombre de jours (negatif : passe)
  const label = (s, lang = "fr-FR") => {
    const d = parse(s), opts = { day: "numeric", month: "long" };
    if (lang !== "fr-FR" || d.getFullYear() !== new Date().getFullYear()) opts.year = "numeric";
    return d.toLocaleDateString(lang, opts);
  };
  const near = (s) => { const n = until(s); return n === 0 ? "aujourd'hui" : n === 1 ? "demain" : n > 1 ? `dans ${n} jours` : `le ${label(s)}`; };
  return { today, add, until, label, near };
})();

/* ================================================================ candidatures */
// outils : icon, esc, toast ; changed() : a appeler quand le suivi change ; followUp(offre, candidature) : message de relance
window.liotlecTrack = ({ icon, esc, toast, changed, followUp }) => {
  const KEY = "liotlec:suivi";
  const REMIND = 10;      // jours sans reponse avant de proposer une relance
  const days = window.liotlecDays;
  const STAGES = {
    todo: { label: "À faire", icon: "clipboard" },
    sent: { label: "Envoyée", icon: "send", when: "Envoyée le" },
    followed: { label: "Relancée", icon: "refresh", when: "Relancée le" },
    interview: { label: "Entretien", icon: "calendar", when: "Date de l'entretien" },
    yes: { label: "Acceptée", icon: "check", when: "Réponse reçue le" },
    no: { label: "Refusée", icon: "x", when: "Réponse reçue le" },
  };
  const FILTERS = [["", "Toutes"], ["due", "À relancer"], ["todo", "À faire"], ["sent", "Envoyées"], ["followed", "Relancées"],
    ["interview", "Entretiens"], ["answer", "Réponses"]];

  let items = new Map(), onServer = false, queue = Promise.resolve(), pending = 0, noteTimer = 0;

  const readLocal = () => {
    try { return new Map(JSON.parse(localStorage.getItem(KEY) || "[]").filter((t) => t?.offer?.id && STAGES[t.status]).map((t) => [t.id, t])); }
    catch { return new Map(); }
  };
  const writeLocal = () => {
    try { localStorage.setItem(KEY, JSON.stringify([...items.values()])); }
    catch { toast("Suivi non enregistré : la mémoire du navigateur est pleine", "info"); }
  };
  items = readLocal();

  // envois l'un apres l'autre : le dernier etat choisi est toujours celui qui reste
  function save(id, before) {
    if (!onServer) return writeLocal();
    const now = items.get(id), change = now ? { set: [now] } : { remove: id };
    pending += 1;
    queue = queue.then(() => window.liotlec.saveTrack(change)).catch((err) => {
      if (items.get(id) === now) { if (before) items.set(id, before); else items.delete(id); changed(); }
      toast(err.message, "info");
    }).finally(() => { pending -= 1; });
  }
  function put(id, change) {
    const before = items.get(id);
    items.set(id, { ...before, ...change });
    save(id, before);
  }

  function setStage(offer, status) {
    const t = items.get(offer.id), today = days.today();
    const sent = status === "todo" ? "" : t?.sent || (status === "sent" ? today : "");
    const date = status === "todo" || status === "interview" ? "" : status === "sent" ? sent : today;
    const slim = t?.offer || { ...offer, description: String(offer.description || "").slice(0, 6000) };
    put(offer.id, { id: offer.id, offer: slim, note: t?.note || "", status, sent, date });
    const say = { todo: "Ajoutée à ton suivi", sent: `Envoyée : rappel de relance ${days.near(days.add(date || today, REMIND))}`,
      followed: "Relance notée", interview: "Entretien décroché : note la date", yes: "Bravo, candidature acceptée !", no: "Réponse notée" };
    toast(say[status], STAGES[status].icon);
    changed();
  }
  function setDate(id, date) {
    const t = items.get(id);
    if (!t || (date && !/^20\d\d-\d\d-\d\d$/.test(date))) return;      // date en cours de saisie
    put(id, t.status === "sent" ? { date, sent: date } : { date });
    changed();
  }
  const setNote = (id, note) => {
    clearTimeout(noteTimer);
    if (items.has(id) && items.get(id).note !== note) put(id, { note });
  };
  function remove(id) {
    const before = items.get(id);
    if (!before) return;
    clearTimeout(noteTimer);
    items.delete(id);
    save(id, before);
    toast("Retirée de ton suivi", "x");
    changed();
  }

  const waiting = (t) => (t.status === "sent" || t.status === "followed") && !!t.date;
  const isDue = (t) => waiting(t) && days.until(t.date) <= -REMIND;
  const isComing = (t) => t.status === "interview" && !!t.date && days.until(t.date) >= 0;
  const inFilter = (t, f) => !f || (f === "due" ? isDue(t) : f === "answer" ? t.status === "yes" || t.status === "no" : t.status === f);
  const count = (f) => [...items.values()].filter((t) => inFilter(t, f)).length;

  // a relancer, puis entretiens a venir, puis le reste du plus recent au plus ancien ; les refus a la fin
  function list(f) {
    const rank = (t) => (isDue(t) ? 0 : isComing(t) ? 1 : t.status === "no" ? 4 : t.status === "todo" ? 2 : 3);
    return [...items.values()].filter((t) => inFilter(t, f)).sort((a, b) => rank(a) - rank(b)
      || (rank(a) < 2 ? a.date.localeCompare(b.date) : b.date.localeCompare(a.date)));
  }

  // connexion ou deconnexion : le suivi garde sur ce PC rejoint le compte
  function setAccount(acc, arriving) {
    if (acc && !arriving && onServer && pending) return;      // une modification est en route : ne pas revenir en arriere
    onServer = !!acc?.track;                                   // absent : ancien serveur encore ouvert, on garde le suivi ici
    if (!onServer) { items = readLocal(); return; }
    items = new Map(acc.track.map((t) => [t.id, t]));
    const local = arriving ? readLocal() : new Map();
    if (!local.size) return;
    local.forEach((t, id) => { if (!items.has(id)) items.set(id, t); });
    const all = [...local.values()];
    (async () => {
      for (let i = 0; i < all.length; i += 30) await window.liotlec.saveTrack({ merge: true, set: all.slice(i, i + 30) });
      localStorage.removeItem(KEY);
    })().catch((err) => toast(err.message, "info"));
  }

  /* ---------------------------------------------------------------- affichage */
  function tagHtml(id) {
    const t = items.get(id);
    if (!t) return "";
    const due = isDue(t), s = STAGES[t.status];
    return `<span class="tag tag-step st-${due ? "due" : t.status}">${icon(due ? "bell" : s.icon)}<span>${due ? "À relancer" : s.label}</span></span>`;
  }
  // date affichee sur la carte, dans la liste du suivi
  function whenHtml(id) {
    const t = items.get(id);
    return t?.date ? (isComing(t) ? days.near(t.date) : days.label(t.date)) : "";
  }
  function reminder(t) {
    const n = t.date ? -days.until(t.date) : 0;
    if (isDue(t)) return ["due", "bell", `${n} jours sans réponse : c'est le moment de relancer.`];
    if (waiting(t)) return ["", "bell", `Sans réponse, je te rappelle de relancer ${days.near(days.add(t.date, REMIND))}.`];
    if (t.status === "todo") return ["", "info", "Clique sur « Envoyée » dès que tu as postulé."];
    if (t.status === "interview") {
      return !t.date ? ["", "calendar", "Indique la date pour la retrouver en haut de ton suivi."]
        : isComing(t) ? ["good", "calendar", `Entretien ${days.near(t.date)}. Relis l'annonce et prépare deux ou trois questions.`]
          : ["", "mail", "Entretien passé : un court mail de remerciement fait bonne impression."];
    }
    if (t.status === "yes") return ["good", "check", "Félicitations ! Pense à prévenir les autres entreprises."];
    if (t.status === "no") return ["", "info", "Un refus n'enlève rien à ton profil. Demande un retour, il servira pour la suite."];
    return ["", "info", "Indique la date pour recevoir un rappel de relance."];
  }
  function cardHtml(o) {
    const t = items.get(o.id);
    if (!t) {
      return `<section class="d-card track"><h3>${icon("clipboard")}Ma candidature</h3>
        <div class="dossier"><button type="button" class="btn btn-sm track-main" data-stage="sent">${icon("check")}J'ai postulé</button>
          <button type="button" class="btn btn-sm" data-stage="todo">${icon("plus")}À faire plus tard</button></div>
        <p class="d-note">Garde une trace de tes candidatures : tu auras un rappel pour relancer au bout de ${REMIND} jours.</p></section>`;
    }
    const s = STAGES[t.status], [tone, ic, text] = reminder(t);
    const mail = waiting(t) && followUp(o, t);
    return `<section class="d-card track"><h3>${icon("clipboard")}Ma candidature</h3>
      <div class="steps" role="group" aria-label="Étape de la candidature">${Object.entries(STAGES).map(([k, x]) =>
        `<button type="button" class="step st-${k}${k === t.status ? " on" : ""}" data-stage="${k}" aria-pressed="${k === t.status}">${icon(x.icon)}${x.label}</button>`).join("")}</div>
      <p class="t-remind ${tone}">${icon(ic)}<span>${text}</span></p>
      ${mail ? `<div class="dossier">
        ${mail.href ? `<a class="btn btn-sm" href="${esc(mail.href)}">${icon("mail")}Écrire ma relance</a>` : `<button type="button" class="btn btn-sm" data-copy="${esc(mail.body)}">${icon("copy")}Copier ma relance</button>`}
        ${isDue(t) ? `<button type="button" class="btn btn-sm track-main" data-stage="followed" data-again>${icon("check")}J'ai relancé</button>` : ""}</div>` : ""}
      <div class="f-grid">
        ${s.when ? `<label class="f wide"><span>${s.when}</span><input type="date" data-track-date value="${esc(t.date)}" min="2026-01-01"${t.status === "interview" ? "" : ` max="${days.today()}"`}></label>` : ""}
        <label class="f wide"><span>Mes notes</span><textarea data-track-note rows="2" maxlength="2000" placeholder="Nom du recruteur, choses à préparer, réponse reçue…">${esc(t.note)}</textarea></label>
      </div>
      <button type="button" class="link-btn track-off" data-track-remove>Retirer du suivi</button></section>`;
  }

  // actions du panneau de detail ; current() : offre affichee
  function listen(panel, current) {
    panel.addEventListener("click", (e) => {
      const o = current(), stage = e.target.closest("[data-stage]");
      if (!o) return;
      if (stage) {
        const same = items.get(o.id)?.status === stage.dataset.stage;
        if (!same || "again" in stage.dataset) setStage(o, stage.dataset.stage);
      } else if (e.target.closest("[data-track-remove]")) remove(o.id);
    });
    panel.addEventListener("change", (e) => {
      const o = current();
      if (!o) return;
      if (e.target.matches("[data-track-date]")) setDate(o.id, e.target.value);
      if (e.target.matches("[data-track-note]")) setNote(o.id, e.target.value);
    });
    panel.addEventListener("input", (e) => {
      if (!e.target.matches("[data-track-note]")) return;
      const o = current(), text = e.target.value;
      clearTimeout(noteTimer);
      if (o) noteTimer = setTimeout(() => setNote(o.id, text), 600);      // pas besoin de sortir du champ pour enregistrer
    });
  }

  return { FILTERS, list, count, tagHtml, whenHtml, cardHtml, listen, setAccount,
    offer: (id) => items.get(id)?.offer, coming: () => [...items.values()].filter(isComing).length, size: () => items.size, inAccount: () => onServer };
};

/* ================================================================ nouvelles offres depuis la derniere visite */
// "Nouveau" : publiee recemment et jamais affichee ici avant cette visite. Rien n'est nouveau a la toute premiere visite.
window.liotlecNews = () => {
  const VISIT_KEY = "liotlec:visite", SEEN_KEY = "liotlec:vues";
  const PAUSE = 2 * 3600000;           // apres 2 h sans recherche, c'est une nouvelle visite
  const MARGIN = 3 * 86400000;         // certaines sources publient une offre avec quelques jours de retard
  const MAX = 6000;
  const read = (key, empty) => { try { return JSON.parse(localStorage.getItem(key)) || empty; } catch { return empty; } };
  const write = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* memoire pleine : tant pis */ } };
  const now = Date.now();
  let visit = read(VISIT_KEY, null), seen = read(SEEN_KEY, {});
  if (!visit) visit = { prev: 0, start: now, last: now };
  else if (now - visit.last > PAUSE) visit = { prev: visit.last, start: now, last: now };
  write(VISIT_KEY, visit);

  const isNew = (o) => {
    if (!visit.prev || !o.date || o.contract === "Candidature spontanée") return false;
    const date = Date.parse(o.date), first = seen[o.id];
    return date >= visit.prev - MARGIN && !(first && first < visit.start);
  };
  function mark(offers) {
    visit.last = Date.now();
    write(VISIT_KEY, visit);
    let added = false;
    for (const o of offers) if (!seen[o.id] && o.contract !== "Candidature spontanée") { seen[o.id] = visit.last; added = true; }
    if (!added) return;
    const ids = Object.entries(seen);
    if (ids.length > MAX) seen = Object.fromEntries(ids.sort((a, b) => b[1] - a[1]).slice(0, MAX));
    write(SEEN_KEY, seen);
  }
  return { isNew, mark };
};
