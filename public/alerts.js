/* liotlec alternative · alertes : recherches surveillees par le serveur (alerts.py), nouvelles offres, onglet du compte (utilise par app.js) */
"use strict";

// outils : $, icon, esc, toast ; showing() : les offres trouvees sont-elles a l'ecran ;
// changed() : a appeler quand les alertes changent ; current() : recherche affichee ; run(recherche) : la relance
window.liotlecAlerts = ({ $, icon, esc, toast, showing, changed, current, run }) => {
  const POLL = 60000, ONLINE = "online" in document.documentElement.dataset;
  let data = null;             // { list, unread, startup }, ou null (pas de compte, ou ancien serveur)
  let found = [], fresh = new Set(), loading = false, seq = 0;

  const send = (path, body) => window.liotlec.api(body ? "POST" : "GET", path, body);
  // meme recherche : on compare ce qui compte, pas l'ordre des champs
  const keyOf = (s) => JSON.stringify([String(s.q || "").trim().toLowerCase(), s.domain || "", s.contrat, s.loc ? [s.loc.code, s.distance] : "fr"]);
  const active = () => data && data.list.find((a) => keyOf(a.search) === keyOf(current().search));

  function apply(next) {
    const more = data && next && next.unread > data.unread;
    data = next;
    const n = data?.unread || 0, b = $("#alert-count"), btn = $("#alert-only"), label = `Mes alertes${n ? ` : ${n} nouvelle${n > 1 ? "s" : ""} offre${n > 1 ? "s" : ""}` : ""}`;
    b.textContent = n > 99 ? "99+" : n;
    b.hidden = !n;
    btn.title = label;
    btn.setAttribute("aria-label", label);
    if (data) window.liotlec.refreshAlerts?.(data);
    if (more && showing()) load();
    else {
      if (more) toast(`${data.unread} nouvelle${data.unread > 1 ? "s" : ""} offre${data.unread > 1 ? "s" : ""} dans tes alertes`, "bell");
      changed();
    }
  }
  function setAccount(acc) {
    if (!acc?.alerts) { found = []; fresh = new Set(); seq++; loading = false; return apply(null); }
    const arriving = !data;
    apply(acc.alerts);
    if (arriving && showing()) load();
  }
  // tout de suite apres une creation, puis chaque minute quand la page est visible
  async function poll() {
    if (!data || document.hidden) return;
    try { apply((await send("/alerts"))); } catch { /* serveur arrete : on reessaiera */ }
  }
  setInterval(poll, POLL);
  document.addEventListener("visibilitychange", poll);
  const waiting = () => data?.list.some((a) => a.active && !a.checked);
  setInterval(() => { if (waiting()) poll(); }, 6000);

  async function act(body, say) {
    try {
      const res = await send("/alerts", body);
      const { shown, ...next } = res;
      apply(next);
      if (say) toast(...say(res));
      return res;
    } catch (err) { toast(err.message, "info"); return null; }
  }

  /* ---------------------------------------------------------------- offres trouvees */
  async function load() {
    if (!data) return;
    const n = ++seq;
    loading = !found.length;
    try {
      const { hits, ...next } = await send("/alerts/hits");
      if (n !== seq) return;
      found = hits;
      hits.filter((h) => !h.read).forEach((h) => fresh.add(h.offer.id));     // gardent leur badge "Nouveau" tant que la page est ouverte
      loading = false;
      data = next;
      if (next.unread) await act({ do: "read" }); else apply(next);
    } catch (err) { loading = false; toast(err.message, "info"); changed(); }
  }
  function stats() {
    if (!data) return "";
    const on = data.list.filter((a) => a.active), last = Math.max(0, ...on.map((a) => a.checked));
    return [`${on.length} alerte${on.length > 1 ? "s" : ""} active${on.length > 1 ? "s" : ""}`, last && `vérifié ${ago(last)}`].filter(Boolean).join(" · ");
  }
  const chipsHtml = () => (data ? `<button type="button" class="src add" data-open-account="alerts">${icon("bell")}Gérer mes alertes</button>` : "");
  function emptyHtml(stateHtml) {
    if (!data) {
      return stateHtml("bell", "Sois prévenu des nouvelles offres", "Avec un compte, tu choisis tes recherches et l'appli t'avertit dès qu'une offre apparaît.", [["alerts-join", "Créer mon compte", "user"]]);
    }
    if (loading) return stateHtml("bell", "Chargement…", "");
    return data.list.length
      ? stateHtml("bell", "Rien de nouveau pour l'instant", "Tes alertes sont relancées toutes les heures. Les nouvelles offres arriveront ici.", [["alerts-manage", "Gérer mes alertes", "bell"]])
      : stateHtml("bell", "Aucune alerte pour l'instant", "Lance une recherche en France, puis clique sur « M'alerter » au-dessus des offres.");
  }

  /* ---------------------------------------------------------------- onglet du compte */
  function ago(t) {
    const min = Math.max(0, Math.round((Date.now() / 1000 - t) / 60));
    return min < 1 ? "à l'instant" : min < 60 ? `il y a ${min} min` : min < 1440 ? `il y a ${Math.round(min / 60)} h` : `il y a ${Math.round(min / 1440)} j`;
  }
  function rowHtml(a) {
    const info = !a.active ? "En pause" : !a.checked ? "Première lecture des offres en cours…"
      : `Vérifiée ${ago(a.checked)} · ${a.hits ? `${a.hits} offre${a.hits > 1 ? "s" : ""} trouvée${a.hits > 1 ? "s" : ""}` : "rien de nouveau"}`;
    return `<li class="al-row${a.active ? "" : " off"}"><div><b>${esc(a.name)}</b><small>${info}</small></div>
      <div class="al-acts"><button type="button" class="link-btn" data-alert="run" data-id="${a.id}">Voir</button>
        <button type="button" class="link-btn" data-alert="active" data-id="${a.id}">${a.active ? "Pause" : "Réactiver"}</button>
        <button type="button" class="link-btn" data-alert="remove" data-id="${a.id}">Supprimer</button></div></li>`;
  }
  function tabHtml() {
    if (!data) return `<p class="d-note">Les alertes viennent d'être ajoutées : ferme la fenêtre noire de lancer.bat, relance lancer.bat, puis recharge cette page.</p>`;
    return `${data.list.length ? `<ul class="al-list">${data.list.map(rowHtml).join("")}</ul>` : `<p class="d-note">Aucune alerte. Lance une recherche en France, puis clique sur « M'alerter » au-dessus des offres.</p>`}
      <div class="al-foot">${data.list.length ? `<button type="button" class="btn btn-sm" data-alert="check">${icon("refresh")}Vérifier maintenant</button>` : ""}
        ${data.startup === null ? "" : `<button type="button" class="btn btn-sm" data-alert="test">${icon("bell")}Tester la notification</button>`}</div>
      ${data.startup === null ? "" : `<label class="f-check"><input type="checkbox" data-alert-startup${data.startup ? " checked" : ""}><span>Démarrer liotlec avec Windows<small>dans une fenêtre réduite, pour ne rater aucune offre</small></span></label>`}
      <p class="acc-tip">${icon("info")}<span>${ONLINE ? "Tes alertes sont relancées toutes les heures par le site, même quand ton PC est éteint. Les nouvelles offres t'attendent sur la cloche, en haut de la page : pas encore de notification sur téléphone ni sur PC."
        : "Tes alertes sont relancées toutes les heures, tant que la fenêtre noire de lancer.bat est ouverte (tu peux la réduire). Les offres parues pendant que ton PC était éteint sont signalées au lancement suivant."}</span></p>`;
  }

  /* ---------------------------------------------------------------- actions */
  $("#alert-add").addEventListener("click", () => {
    if (!data) {
      if (!window.liotlec.account()) toast("Crée ton compte pour recevoir des alertes", "bell");
      return window.liotlec.openAccount("alerts");
    }
    if (active()) return window.liotlec.openAccount("alerts");
    act({ do: "add", ...current() }, () => ["Alerte créée : je te préviens dès qu'une offre apparaît", "bell"]);
  });
  document.addEventListener("change", (e) => {
    if (e.target.matches("[data-alert-startup]")) {
      act({ do: "startup", on: e.target.checked }, (r) => [r.startup ? "liotlec démarrera avec Windows" : "liotlec ne démarrera plus avec Windows", "check"])
        .then((r) => { if (!r) e.target.checked = !e.target.checked; });
    }
  });
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-alert]");
    if (!b || !data) return;
    const a = data.list.find((x) => x.id === +b.dataset.id);
    switch (b.dataset.alert) {
      case "run": b.closest("dialog").close(); run(a.search); break;
      case "active": act({ do: "active", id: a.id, on: !a.active }, () => [a.active ? "Alerte en pause" : "Alerte réactivée", "bell"]); break;
      case "remove":
        if (!b.classList.contains("sure")) {          // il faut cliquer deux fois
          b.classList.add("sure"); b.textContent = "Confirmer ?";
          setTimeout(() => { if (b.isConnected) { b.classList.remove("sure"); b.textContent = "Supprimer"; } }, 4000);
        } else act({ do: "remove", id: a.id }, () => ["Alerte supprimée", "x"]).then(() => showing() && load());
        break;
      case "check": act({ do: "check" }, () => ["Vérification lancée", "refresh"]); setTimeout(poll, 8000); break;
      case "test": act({ do: "test" }, (r) => (r.shown ? ["Notification envoyée : regarde en bas à droite de l'écran", "bell"] : ["Windows n'a pas affiché la notification", "info"])); break;
    }
  });

  return { setAccount, active, load, offers: () => found.map((h) => h.offer), offer: (id) => found.find((h) => h.offer.id === id)?.offer,
    isNew: (id) => fresh.has(id), stats, chipsHtml, emptyHtml, tabHtml, unread: () => data?.unread || 0 };
};
