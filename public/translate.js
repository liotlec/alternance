/* Traduction automatique en francais des descriptions etrangeres, dans le navigateur.
   Moteur : Bergamot (Mozilla, licence MPL-2.0, dossier vendor/bergamot). Aucun texte n'est envoye a un service en ligne.
   Les dictionnaires viennent du serveur de Mozilla au premier besoin, puis restent dans le navigateur. */
"use strict";
window.liotlecTranslate = ({ icon, render, changed }) => {
  const ENGINE = "/vendor/bergamot/translator.js";
  // espace public de Mozilla (licence MPL-2.0). Il n'accepte que les pages locales : en ligne, notre serveur en garde
  // une copie (voir online.py).
  const ONLINE = "online" in document.documentElement.dataset;
  const BASE = ONLINE ? "/dico/" : "https://storage.googleapis.com/moz-fx-translations-data--303e-prod-translations-data/models/";
  const CACHE = "liotlec-traduction-1";
  const AUTO = ["en", "de"];              // les autres langues : au clic, car chacune demande son dictionnaire
  const IDLE = 2 * 60 * 1000;             // le moteur occupe de la memoire : arrete apres 2 min sans traduction
  const STALL = 30 * 1000;                // telechargement abandonne s'il n'avance plus

  // dictionnaires vers l'anglais, puis anglais -> francais : fichier compresse, taille, empreinte SHA-256 une fois decompresse
  const MODELS = {
    enfr: {
      model: ["en-fr/retrain_hr_NLIxDbE1TBGyOTI-zwZagw/exported/model.enfr.intgemm.alphas.bin.gz", 23045432, "6322e296d4fecfe395a8d5723da4ec37ecbe6d7613bb1dfcf4b28e2a47498b68"],
      lex: ["en-fr/retrain_hr_NLIxDbE1TBGyOTI-zwZagw/exported/lex.50.50.enfr.s2t.bin.gz", 2297334, "2585ed98d3af0bc949865aedeb390493d591f56870814376e73e4144c41ed059"],
      vocab: ["en-fr/retrain_hr_NLIxDbE1TBGyOTI-zwZagw/exported/vocab.enfr.spm.gz", 409706, "783abf3abe075afdf8d85d233994bef2c3a064e935ab1bed946820aff6ac002a"],
    },
    deen: {
      model: ["de-en/retrain_hr2_WZOW24i4QJmIib61LeHfwg/exported/model.deen.intgemm.alphas.bin.gz", 22403755, "3e6f7c2c2425d10824797270b382bee718ff34af2cab9308841c82ca46dc6f20"],
      lex: ["de-en/retrain_hr2_WZOW24i4QJmIib61LeHfwg/exported/lex.50.50.deen.s2t.bin.gz", 2626658, "113b98460468360cca68c042e1cddf49c4e1931cbb975ed04349c9a3bd607010"],
      vocab: ["de-en/retrain_hr2_WZOW24i4QJmIib61LeHfwg/exported/vocab.deen.spm.gz", 413879, "69f730becafa48e3bb2c244eab66456877c08959a02f2bd5519b5a3088b62f9c"],
    },
    nlen: {
      model: ["nl-en/retrain_hr_JbTCb42HREGvK8d6aOCjFQ/exported/model.nlen.intgemm.alphas.bin.gz", 22647743, "ff987741ff15a5d94fff16cbef28f2b0a85a6e9547d982fad60ac09d16d11270"],
      lex: ["nl-en/retrain_hr_JbTCb42HREGvK8d6aOCjFQ/exported/lex.50.50.nlen.s2t.bin.gz", 2616098, "811ac8f9dcbd12706e2d73a7057a7bbe6b9f0607d15170ffe9439977e8229b41"],
      vocab: ["nl-en/retrain_hr_JbTCb42HREGvK8d6aOCjFQ/exported/vocab.nlen.spm.gz", 410222, "c09588ca5662b230ed65bd39a07f58d9f7dd21c3a19e4aeb1bff39bf3b297c56"],
    },
    esen: {
      model: ["es-en/retrain_hr_HbNjJ60BTwmVTbhfFxuduA/exported/model.esen.intgemm.alphas.bin.gz", 23288494, "4aed7734152ae0045d1a69ae49c86cfda18f53c61f90e95e1d1de1c7c7c3b033"],
      lex: ["es-en/retrain_hr_HbNjJ60BTwmVTbhfFxuduA/exported/lex.50.50.esen.s2t.bin.gz", 2543246, "e2610211d3b9577d012638fe7e7e74ed7b4b708ce96b9e792e67c282a6492daa"],
      vocab: ["es-en/retrain_hr_HbNjJ60BTwmVTbhfFxuduA/exported/vocab.esen.spm.gz", 409312, "5ae254fa9b15aa182e70fd2a6186b1333c63a29a48043a9224c6aa4fcac058ad"],
    },
    iten: {
      model: ["it-en/retrain_hr_d1nPDwVeSD6t-HdtWA4xNg/exported/model.iten.intgemm.alphas.bin.gz", 23301774, "21b70978ce2f3b4da7a06b5de86a09abe3acd30b9eee1b2ebb3582b9bad790bf"],
      lex: ["it-en/retrain_hr_d1nPDwVeSD6t-HdtWA4xNg/exported/lex.50.50.iten.s2t.bin.gz", 2532929, "0700d6d70b30490e68ff9deca0b45b80310745b491855bde3a13e1692d0cbce1"],
      vocab: ["it-en/retrain_hr_d1nPDwVeSD6t-HdtWA4xNg/exported/vocab.iten.spm.gz", 407598, "3ef0211d4ae6db21440892f180f2019fe2bfc110a330ffa9d2eca9665e4f2bc5"],
    },
    plen: {
      model: ["pl-en/retrain_hr_HLLa6ZwsSomB0kyBr7Iz6w/exported/model.plen.intgemm.alphas.bin.gz", 22630393, "06dbab3baa3bbceab746bc6a3bba807878f38536382c03acddf59d3edf3b5d94"],
      lex: ["pl-en/retrain_hr_HLLa6ZwsSomB0kyBr7Iz6w/exported/lex.50.50.plen.s2t.bin.gz", 2489764, "b295dfefa7022a62e105276e8c39fdfd67bffe588f4fd78583edd4e04ee0cb3b"],
      vocab: ["pl-en/retrain_hr_HLLa6ZwsSomB0kyBr7Iz6w/exported/vocab.plen.spm.gz", 413194, "2000f182efa8ce5f69bc3f9e574666b5bc2c0af684eedd32f69d15aa9021ea85"],
    },
    pten: {
      model: ["pt-en/retrain_hr_drxrs5bGSsOWvfK9lyZISw/exported/model.pten.intgemm.alphas.bin.gz", 22700409, "7b854f1ec5a485dd33efd7c1bc01dd7d5a57f566957c5e47722af333f0ce9157"],
      lex: ["pt-en/retrain_hr_drxrs5bGSsOWvfK9lyZISw/exported/lex.50.50.pten.s2t.bin.gz", 2487847, "2685d8b6530be92a4db4cc61f15a097eb114552be15cb6c1699e9d2d99d24470"],
      vocab: ["pt-en/retrain_hr_drxrs5bGSsOWvfK9lyZISw/exported/vocab.pten.spm.gz", 408686, "d9f46182823d5bbc84201252b2dfcac28f63e561f0ec827ed858f241864c9def"],
    },
  };

  const FROM = { en: "de l'anglais", de: "de l'allemand", nl: "du néerlandais", es: "de l'espagnol",
    it: "de l'italien", pl: "du polonais", pt: "du portugais" };

  /* ---------------------------------------------------------------- langue d'un texte : ses petits mots */
  const WORDS = {
    fr: "le la les des du un une et est vous nous pour dans avec sur qui que votre notre nos vos au aux ce cette ou par sont être",
    en: "the and with you for our are your will this that we to of in is have be as on an or from",
    de: "und der die das mit für wir du ist ein eine von zu den im dich sie auf bei deine als dein oder werden",
    nl: "het een van voor wij jij en met je is op bij ons naar aan zijn wordt jouw dat te",
    es: "el los las para una con del que y en tu por se es nuestro como más o su al",
    it: "il che della per con una gli di e nel sono la un del al le nostro tuo come più",
    pl: "oraz się jest dla na w z do i że od nie jako twoje nasz przez lub ci",
    pt: "você uma para com não do da em os as que e nosso sua por ou mais um ao",
  };
  const SETS = Object.entries(WORDS).map(([k, v]) => [k, new Set(v.split(" "))]);
  function scores(text) {
    const words = text.toLowerCase().match(/\p{L}+/gu) || [];
    return Object.fromEntries(SETS.map(([k, set]) => [k, words.reduce((n, w) => n + set.has(w), 0)]));
  }
  function detect(text) {
    const s = scores(text), best = Object.keys(s).reduce((a, b) => (s[b] > s[a] ? b : a));
    return s[best] >= 4 && s[best] > s.fr ? best : "";      // "" : francais, ou trop court pour savoir
  }
  // une annonce melange parfois les langues : chaque ligne est traduite depuis la sienne
  function lineLang(line, main) {
    const s = scores(line);
    if (s.fr > 1 && s.fr > s[main]) return "";
    return s.en > 1 && s.en > s[main] ? "en" : main;
  }

  /* ---------------------------------------------------------------- moteur */
  const usable = !!(window.Worker && window.WebAssembly && window.DecompressionStream && window.crypto?.subtle);
  let engine = null, idleTimer = 0, progress = null;
  const hex = (buf) => Array.from(new Uint8Array(buf), (b) => b.toString(16).padStart(2, "0")).join("");
  const openCache = () => (window.caches ? caches.open(CACHE).catch(() => null) : Promise.resolve(null));

  async function download(name, size, sha) {
    const url = BASE + name, cache = await openCache();
    const kept = await cache?.match(url).catch(() => null);
    if (kept) return kept.arrayBuffer();
    progress ||= { done: 0, total: 0 };
    progress.total += size;
    const ctl = new AbortController();
    let timer = setTimeout(() => ctl.abort(), STALL);
    try {
      const res = await fetch(url, { credentials: ONLINE ? "same-origin" : "omit", referrerPolicy: "no-referrer", signal: ctl.signal });
      if (!res.ok) throw new Error("HTTP " + res.status);
      const reader = res.body.getReader(), parts = [];
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        clearTimeout(timer);
        timer = setTimeout(() => ctl.abort(), STALL);
        parts.push(value);
        progress.done += value.length;
        paintStatus();
      }
      const data = await new Response(new Blob(parts).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer();
      if (hex(await crypto.subtle.digest("SHA-256", data)) !== sha) throw new Error("fichier abime : " + name);
      await cache?.put(url, new Response(data)).catch(() => {});      // plus de place : on s'en passe
      return data;
    } finally { clearTimeout(timer); }
  }

  function start() {
    if (engine) return engine;
    const mine = engine = {};
    mine.failed = new Promise((_, reject) => { mine.fail = reject; });
    mine.failed.catch(() => {});
    mine.ready = import(ENGINE).then(({ BatchTranslator, TranslatorBacking }) => {
      class Backing extends TranslatorBacking {
        async loadModelRegistery() {
          return Object.entries(MODELS).map(([pair, files]) => ({ from: pair.slice(0, 2), to: pair.slice(2),
            files: Object.fromEntries(Object.entries(files).map(([part, [name, size, sha]]) => [part, { name, size, expectedSha256Hash: sha }])) }));
        }
        fetch(name, sha) {
          const file = Object.values(MODELS).flatMap((f) => Object.values(f)).find((f) => f[0] === name);
          return download(name, file[1], sha);
        }
      }
      const backing = new Backing({ cacheSize: 0 });
      const translator = mine.translator = new BatchTranslator({ batchSize: 4 }, backing);
      backing.onerror = translator.onerror = (err) => mine.fail(err);   // sinon l'attente ne finirait jamais
      return translator;
    });
    return mine;
  }
  function stop() {
    clearTimeout(idleTimer);
    engine?.translator?.delete();
    engine = null;
    progress = null;
  }

  // puce, titre markdown ou emoji de debut de ligne : garde tel quel
  const LINE = /^([\s\-–—•·*▪●◦‣►➤✓✔#>\p{Extended_Pictographic}\uFE0F]*)(.*?)(\s*)$/su;
  const FRAGILE = /https?:\/\/[^\s<>"]+|[\w.+-]+@[\w-]+\.[\w.-]*\w/g;
  // "2.530 €" (allemand) ou "2,530" (anglais) : separateur de milliers retire avant la traduction, puis ecrit
  // a la francaise. Sinon le moteur peut rendre "2,530 €", soit 2 euros 53.
  const THOUSANDS = /(?<![\d.,'’])\d{1,3}(?:([.,'’])\d{3})(?:\1\d{3})*(?![\d'’]|[.,]\d{3})/g;
  const digits = (n) => n.replace(/\D/g, "");
  function plainNumbers(text, from) {
    const own = from === "en" ? "," : ".";
    return text.replace(THOUSANDS, (n, sep, at) => {
      const money = /[€$£]|EUR|CHF|USD|GBP/.test(text.slice(Math.max(0, at - 5), at) + text.slice(at + n.length, at + n.length + 5));
      return sep === own || money || /['’]/.test(sep) ? digits(n) : n;
    });
  }
  // tournures que le moteur comprend mal : abreviations allemandes (leur point coupe la phrase), jargon
  const HELP = {
    de: [[/\bz\.\s?B\./g, "zum Beispiel"], [/\bd\.\s?h\./g, "das heißt"], [/\bu\.\s?a\./g, "unter anderem"],
      [/\b(\d{1,2})\. (?=(Fach)?semester)/gi, "$1ten "]],
    en: [[/\b(our|the|your) stack\b/gi, "$1 technologies"]],
  };
  const helped = (text, from) => (HELP[from] || []).reduce((t, [rx, by]) => t.replace(rx, by), text);
  // noms d'outils pris pour des mots courants ("Unreal Engine" -> "moteur irreel") : remis d'aplomb
  const NAMES = [["Unreal Engine", /moteur irréel/gi], ["Databricks", /(les |des )?briques de données/gi],
    ["Dart", /(les |des )?fléchettes/gi], ["Vulkan", /(le |du )?volcan\b/gi], ["Selenium", /sélénium/gi], ["Rust", /(la |de la )?rouille/gi]];
  const named = (text, source) => NAMES.reduce((t, [name, rx]) => (source.includes(name) ? t.replace(rx, name) : t), text);
  const big = (text) => (text.match(/\d{3,}/g) || []);
  const frenchStyle = (text, source) => {
    const amounts = new Set((source.match(THOUSANDS) || []).map(digits));
    return text.replace(/\d{4,}/g, (n) => (amounts.has(n) ? n.replace(/\B(?=(\d{3})+$)/g, "\u202f") : n))
      .replace(/([\p{L})»]):(?=\s|$)/gu, "$1\u00a0:");
  };
  async function translateText(text, main) {
    const mine = start();
    const work = mine.ready.then((translator) => Promise.all(text.split("\n").map(async (line) => {
      const [, head, body, tail] = line.match(LINE);
      const from = /\p{L}{2}/u.test(body.replace(FRAGILE, "")) ? lineLang(body, main) : "";
      if (!from) return line;
      const plain = helped(plainNumbers(body, from), from);
      const out = (await translator.translate({ from, to: "fr", text: plain, html: false })).target.text.trim();
      // adresse, mail ou nombre deforme par la traduction : on garde la ligne d'origine
      const safe = [...(plain.match(FRAGILE) || []), ...big(plain)].every((x) => out.includes(x));
      return out && safe ? head + named(frenchStyle(out, body), body) + tail : line;
    })));
    try { return (await Promise.race([work, mine.failed])).join("\n"); }
    finally { progress = null; clearTimeout(idleTimer); idleTimer = setTimeout(stop, IDLE); }
  }

  /* ---------------------------------------------------------------- annonces */
  const jobs = new Map();      // texte d'origine -> { lang, state: "ask" | "wait" | "done" | "error", out, original }
  let current = null, openTimer = 0;
  function jobOf(o) {
    const text = String(o?.description || "");
    if (!jobs.has(text)) {
      const lang = usable ? detect(text) : "";
      jobs.set(text, lang ? { text, lang, state: AUTO.includes(lang) ? "wait" : "ask", out: "", original: false } : null);
    }
    return jobs.get(text);
  }
  async function run(job) {
    if (job.busy || job.state === "done") return;
    job.busy = true;
    job.state = "wait";
    try {
      job.out = await translateText(job.text, job.lang);
      job.state = "done";
    } catch (err) {
      if (err?.message === "removed by filter") job.state = "wait";     // annonce quittee avant son tour
      else { console.warn("Traduction :", err); job.state = "error"; stop(); }
    }
    job.busy = false;
    if (job === current) {
      if (job.state === "wait") return run(job);                        // revenue a l'ecran entre-temps
      changed();
    }
  }

  const sizeOf = (lang) => Math.round(Object.values(MODELS[lang + "en"]).reduce((n, f) => n + f[1], 0) / 1e6);
  function statusText(job) {
    if (!progress?.total) return `Traduction ${FROM[job.lang]} en cours…`;
    const pct = Math.min(99, Math.floor((100 * progress.done) / progress.total));
    return `Première traduction : téléchargement du dictionnaire, ${pct} % (une seule fois)`;
  }
  function paintStatus() {
    const el = document.querySelector("[data-tr-status]");
    if (el && current?.state === "wait") { const t = statusText(current); if (el.textContent !== t) el.textContent = t; }
  }
  const button = (label) => `<button type="button" class="link-btn" data-tr>${label}</button>`;
  function barHtml(job) {
    const line = job.state === "done" ? `<span>Traduit automatiquement ${FROM[job.lang]}</span>${button(job.original ? "Voir la traduction" : "Voir l'original")}`
      : job.state === "error" ? `<span>Traduction impossible : vérifie ta connexion.</span>${button("Réessayer")}`
        : job.state === "ask" ? `<span>Annonce à traduire ${FROM[job.lang]}</span>${button(`Traduire (${sizeOf(job.lang)} Mo à télécharger une fois)`)}`
          : `<span data-tr-status>${statusText(job)}</span>`;
    return `<p class="tr-bar" role="status">${icon("globe")}${line}</p>`;
  }

  return {
    // contenu de la carte "Description"
    html(o) {
      const job = jobOf(o), fr = job?.state === "done" && !job.original;
      return `${job ? barHtml(job) : ""}<div class="d-text"${job && !fr ? ` lang="${job.lang}"` : ""}>${render(fr ? job.out : o.description)}</div>`;
    },
    // annonce affichee : sa traduction passe devant les autres
    open(o) {
      const job = jobOf(o);
      if (job === current) return;
      current = job;
      clearTimeout(openTimer);
      engine?.translator?.remove(() => true);
      if (job?.state === "wait") openTimer = setTimeout(() => run(job), 250);   // laisse defiler la liste au clavier
    },
    // bouton de la barre de traduction
    click() {
      if (!current) return;
      if (current.state === "done") current.original = !current.original;
      else { current.state = "wait"; run(current); }
      changed();
    },
  };
};