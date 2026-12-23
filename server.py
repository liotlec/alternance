"""
liotlec alternative - serveur de recherche d'alternances (multi-sources).

- Sert l'interface (dossier public/).
- /api/search : interroge en parallele toutes les sources configurees
  (France Travail, La bonne alternance, Adzuna, Jooble, Arbeitnow, Himalayas, Remotive, Jobicy, et pour le
  jeu video l'AFJV et les pages carrieres des studios), fusionne et dedoublonne les offres.
  Aucune offre fictive : sans source configuree pour une recherche, la reponse est vide
  et indique quelles cles ajouter ("missing").
- /api/account : comptes (profil, preferences, CV, favoris, suivi), voir accounts.py ; alertes : alerts.py.
- Avec un compte, chaque offre recoit un score "fait pour toi" (score.py), qui sert aussi a les trier.
- Sur ce PC, le serveur n'ecoute que ce PC. Pour le mettre en ligne (prive, sur invitation) : online.py et MISE-EN-LIGNE.md.
- Aucune dependance : Python 3.8+ suffit.

Lancement :  python server.py   puis http://localhost:8000
"""

import errno
import json
import mimetypes
import os
import re
import shutil
import socket
import sqlite3
import sys
import time
import urllib.parse
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "public"


def load_env():
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env()  # avant l'import des sources, qui lisent les cles
import alerts  # noqa: E402
import online  # noqa: E402
from accounts import DATA, PREFIX, AccountRoutes, db, find_user  # noqa: E402
from score import Me  # noqa: E402
from sources import COUNTRIES, DOMAINS, GAME_KINDS, GAME_ZONES, SOURCES, complete, fold, game_in_france, locate, same_ad  # noqa: E402

PORT = int(os.environ.get("PORT", "8000"))
POOL = ThreadPoolExecutor(max_workers=12)


# --------------------------------------------------------------------------- agregation

def base_params(**kw):
    p = {"scope": "fr", "q": "", "domain": "", "page": 0, "commune": "", "ville": "", "lat": None, "lon": None,
         "distance": 30, "contrat": "apprentissage", "country": "de", "city": "", "kind": "stage", "zone": "fr",
         "stages": False, "spont": True}
    p.update(kw)
    return p


def active_sources(p):
    return [s for s in SOURCES if s.covers(p) and s.enabled()]


def missing_sources(p):
    """Sources qui couvriraient cette recherche si on ajoutait leur cle dans .env."""
    return [{"label": s.label, "needs": s.needs_for(p), "signup": s.signup}
            for s in SOURCES if s.could_cover(p) and not (s.covers(p) and s.enabled())]


def is_spont(o):
    return o["contract"] == "Candidature spontanée"


def ask(s, p):
    """Interroge une source. p["page"] = None : toutes les offres (s.paged pages au plus pour les API qui decoupent elles-memes)."""
    if p["page"] is not None or not s.paged:
        return s.search(p)
    r = s.search(dict(p, page=0))
    for page in range(1, s.paged):
        if not r["hasMore"]:
            break
        more = s.search(dict(p, page=page))
        r = dict(more, total=r["total"], offers=r["offers"] + more["offers"])
    return dict(r, hasMore=False)


def collect(p):
    """Interroge toutes les sources, retire les doublons et trie."""
    chosen = active_sources(p)
    futures = [(s, POOL.submit(ask, s, p)) for s in chosen]
    offers, seen, total, has_more, report = [], set(), 0, False, []
    spont, loading = 0, False      # entreprises a contacter (comptees a part) ; premier chargement en cours
    kinds = dict.fromkeys(GAME_KINDS, 0) if p["scope"] == "game" else {}   # jeu video : nombre d'offres par type
    for s, fut in futures:  # ordre = priorite de dedoublonnage
        info = {"id": s.id, "label": s.label, "home": s.home}
        try:
            r = fut.result(timeout=35)
        except Exception as e:  # une source en panne ne bloque pas les autres
            info["error"] = str(e) or e.__class__.__name__
            report.append(info)
            continue
        kept = 0
        for o in r["offers"]:
            key = fold(o["title"])[:70] + "|" + fold(o["company"])[:40]
            if p["scope"] == "game" or is_spont(o):   # meme poste, ou meme entreprise, dans plusieurs villes
                key += "|" + re.split(r"[(,·]", fold(o["location"]))[0].strip()
            keys = {key, same_ad(o) if p["scope"] == "fr" and not is_spont(o) else None} - {None}
            if keys & seen:
                continue
            seen |= keys
            o["source"] = s.id
            o.setdefault("sourceLabel", s.label)   # une offre de studio garde le nom du studio
            offers.append(o)
            kept += 1
        info.update(count=kept, total=r["total"])
        total += r["total"]
        spont += r.get("spont", 0)
        loading = loading or r.get("loading", False)
        for k in kinds:                # les sources qui n'ont que de l'alternance comptent dans chaque type
            kinds[k] += r.get("kinds", {}).get(k, r["total"])
        has_more = has_more or r["hasMore"]
        report.append(info)
    # Toute la France avec une ville : les plus proches d'abord ; sinon les plus recentes
    if p["scope"] in ("fr", "game") and p["distance"] is None and p["lat"]:
        offers.sort(key=lambda o: o.get("distance") if o.get("distance") is not None else 1e9)
    else:
        offers.sort(key=lambda o: o.get("date") or "", reverse=True)
    if p["scope"] == "fr":
        offers.sort(key=is_spont)      # les offres publiees avant les entreprises a contacter
    return {"total": total, "hasMore": has_more, "offers": offers, "sources": report, "kinds": kinds,
            "spont": spont, "loading": loading,
            "missing": missing_sources(p)}


BEST = 40                       # offres par page, triees par score
_ranked = OrderedDict()         # dernieres recherches triees par score : "Afficher plus" n'a pas a tout refaire


def ranked(p, me):
    """Toutes les offres de la recherche, celles qui vont le mieux au profil d'abord."""
    key = json.dumps([{k: v for k, v in p.items() if k != "page"}, me.key], sort_keys=True)
    hit = _ranked.get(key)
    if hit and p["page"] and time.time() - hit[0] < 900:
        return hit[1]
    data = collect(dict(p, page=None))
    if me.loc:
        locate(data["offers"])
    for o in data["offers"]:
        o["match"] = me.score(o)
    # le tri garde l'ordre precedent (plus recentes d'abord) entre deux scores egaux
    data["offers"].sort(key=lambda o: (is_spont(o), -(o["match"] or {"score": 0})["score"]))
    _ranked[key] = (time.time(), data)
    while len(_ranked) > 4:
        _ranked.popitem(last=False)
    return data


def aggregate(p, me=None, sort=""):
    """Reponse a une recherche. Avec un profil rempli, les offres sont triees par score, sauf si un autre tri est demande."""
    me = me if me and me.skills and (p["scope"] == "fr" or game_in_france(p)) else None
    if me and sort in ("", "match"):
        start = (p["page"] or 0) * BEST
        data = ranked(p, me)
        shown = complete(data["offers"][start:start + BEST], 2)
        data = dict(data, offers=shown, hasMore=start + BEST < len(data["offers"]), sorted="match")
    else:
        data = collect(p)
        shown = data["offers"]
        if me and me.loc:
            locate(shown)
        data = dict(data, offers=complete(shown, 2), sorted="date")
    if me:
        for o in data["offers"]:            # avec le texte complet, le score est plus precis
            o["match"] = me.score(o)
    return data


def read_params(get):
    """Parametres d'une recherche, lus dans l'adresse. get(nom, valeur par defaut) -> texte."""
    # rayon : 1 a 500 km, ou "all" = toute la France (distance None)
    raw_dist = get("distance", "30") or "30"
    distance = None if raw_dist == "all" else max(1, min(int(raw_dist), 500))
    p = base_params(
        scope=get("scope") if get("scope") in ("intl", "game") else "fr",
        q=get("q"), domain=get("domain") if get("domain") in DOMAINS else "",
        page=max(0, int(get("page", "0") or 0)),
        commune=get("commune"), ville=get("ville"),
        lat=get("lat") or None, lon=get("lon") or None,
        distance=distance,
        contrat=get("contrat", "apprentissage") if get("contrat") in ("apprentissage", "pro", "tous") else "apprentissage",
        country=get("country", "de").lower(), city=get("city"),
        kind="all" if get("kind") == "all" else "stage",
        spont=get("spont") != "0",
    )
    if get("contrat") == "stage":      # alternance (toutes formes) + stages
        p.update(contrat="tous", stages=True)
    if p["scope"] == "game":
        # alternance (toutes formes) dans les sources France, metiers techniques des studios
        zone = get("zone", "fr").lower()
        p.update(domain="game", contrat="tous", zone=zone if zone in GAME_ZONES else "fr",
                 kind=get("kind") if get("kind") in ("alt", "stage", "all") else "stage")
        if p["zone"] != "fr":      # a l'etranger : pas de commune ni de rayon
            p.update(commune="", ville="", lat=None, lon=None)
    return p


def alert_search(prefs):
    """Offres publiees correspondant a une recherche enregistree (meme format que "Ma recherche"), sans les entreprises a contacter."""
    q = {k: str(prefs.get(k) or "") for k in ("q", "domain", "contrat", "distance")}
    q["spont"] = "0"
    if prefs["domain"] == "game":
        q.update(scope="game", kind="stage" if prefs["contrat"] == "stage" else "alt")
    if prefs["loc"]:
        q.update(commune=prefs["loc"]["code"], ville=prefs["loc"]["nom"], lat=str(prefs["loc"]["lat"]), lon=str(prefs["loc"]["lon"]))
    data = collect(dict(read_params(lambda k, d="": q.get(k) or d), page=None))
    return dict(data, offers=[o for o in data["offers"] if not is_spont(o)])


def alert_finish(offers):
    locate(offers)
    return complete(offers)


def status():
    def describe(scope):
        rows = []
        for s in SOURCES:
            if s.scope == scope:
                rows.append({"id": s.id, "label": s.label, "home": s.home, "live": s.enabled(),
                             "needs": s.needs, "signup": s.signup, "note": s.note, "keyNote": s.key_note})
        return rows
    # pays -> sources actives qui le couvrent (liste vide = il faut une cle Adzuna ou Jooble)
    coverage = {cc: [s.label for s in active_sources(base_params(scope="intl", country=cc))] for cc in COUNTRIES}
    return {"domains": {k: v["label"] for k, v in DOMAINS.items()},
            "countries": {k: v["name"] for k, v in COUNTRIES.items()},
            "coverage": coverage,
            "zones": GAME_ZONES,     # espace jeu video
            "frLive": [s.label for s in active_sources(base_params())],
            "sources": {"fr": describe("fr"), "intl": describe("intl"), "game": describe("game")}}


# --------------------------------------------------------------------------- http

class Handler(AccountRoutes, BaseHTTPRequestHandler):
    timeout = 60 if online.URL else None        # en ligne : une connexion muette ne reste pas ouverte

    def log_message(self, fmt, *args):
        text = fmt % args
        if online.URL:                          # en ligne : le journal ne garde pas ce que chacun recherche
            text = re.sub(r"\?\S*", "", text)
        sys.stderr.write("  %s\n" % text)

    def send_json(self, payload, code=200, headers=()):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        if online.URL and self.headers.get("X-Forwarded-Proto") == "http":     # toujours en https
            self.send_response(301)
            self.send_header("Location", online.URL + "/")
            self.send_header("Content-Length", "0")
            return self.end_headers()
        if url.path == "/api/status":
            return self.send_json(status())
        if url.path == "/api/search":
            return self.handle_search(urllib.parse.parse_qs(url.query))
        if self.is_account(url.path):
            return self.handle_account("GET", url.path)
        if online.URL and url.path.startswith("/dico/"):
            return self.serve_dictionary(url.path[len("/dico/"):])
        return self.serve_static(url.path)

    def user(self):
        """Compte connecte, ou None."""
        token = self.session_token()
        if not token or not self.from_our_page(False):
            return None
        try:
            with db() as con:
                return find_user(con, token)
        except sqlite3.Error:
            return None

    @staticmethod
    def is_account(path):
        return path == PREFIX or path.startswith(PREFIX + "/")

    def write_request(self):
        path = urllib.parse.urlparse(self.path).path
        if self.is_account(path):
            return self.handle_account(self.command, path)
        self.send_json({"error": "Adresse inconnue."}, 404)

    do_POST = do_PUT = do_DELETE = write_request

    def handle_search(self, qs):
        user = self.user()
        if online.URL and not user:         # site prive : les sources et leurs quotas sont reserves aux invites
            return self.send_json({"error": "Connecte-toi pour lancer une recherche.", "login": True}, 401)
        if user and not online.allowed(f"recherche:{user['id']}", 40, 60):
            return self.send_json({"error": "Beaucoup de recherches d'un coup : attends une minute, puis réessaie."}, 429)
        get = lambda k, d="": (qs.get(k) or [d])[0].strip()
        try:
            p = read_params(get)
        except ValueError:
            return self.send_json({"error": "Paramètres invalides."}, 400)
        if p["scope"] == "intl" and p["country"] not in COUNTRIES:
            return self.send_json({"error": "Pays non pris en charge."}, 400)
        t0 = time.time()
        me = Me(json.loads(user["profile"]), json.loads(user["prefs"])) if user else None      # pour le score
        result = aggregate(p, me, get("sort"))
        result["elapsed"] = round(time.time() - t0, 2)
        failed = [s for s in result["sources"] if s.get("error")]
        if failed and len(failed) == len(result["sources"]):
            return self.send_json({"error": " · ".join(s["error"] for s in failed), "sources": result["sources"]}, 502)
        self.send_json(result)

    def serve_dictionary(self, name):
        """Dictionnaire de traduction (voir online.py), pour les comptes connectes."""
        if not self.user():
            return self.send_json({"error": "Connecte-toi pour traduire une annonce."}, 401)
        try:
            path = online.dictionary(name, DATA / "dico")
        except OSError as e:
            sys.stderr.write(f"  dictionnaire : {e}\n")
            return self.send_json({"error": "Dictionnaire indisponible pour le moment."}, 502)
        if not path:
            return self.send_json({"error": "Adresse inconnue."}, 404)
        with path.open("rb") as f:
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(path.stat().st_size))
            self.send_header("Cache-Control", "private, no-store")     # la page le garde elle-meme, une fois decompresse
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            shutil.copyfileobj(f, self.wfile, 65536)

    def serve_static(self, path):
        rel = {"": "index.html", "confidentialite": "confidentialite.html"}.get(path.strip("/"), path.lstrip("/"))
        target = (PUBLIC / rel).resolve()
        if PUBLIC not in target.parents or not target.is_file():
            target = PUBLIC / "index.html"
        body = target.read_bytes()
        if online.URL and target.name == "index.html":      # la page sait qu'elle est en ligne : textes et connexion adaptes
            body = body.replace(b"<html ", b"<html data-online ", 1)
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")      # aucun autre site ne peut afficher l'appli dans un cadre
        for name, value in online.page_headers(body if target.suffix == ".html" else b""):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)


class Server(ThreadingHTTPServer):
    # Sous Windows, deux serveurs pourraient sinon ecouter sur le meme port : l'ancien continuerait a repondre
    allow_reuse_address = os.name != "nt"
    daemon_threads = True
    request_queue_size = 64      # 5 par defaut : le navigateur ouvre plus de connexions que ca, et Windows refusait les autres


if __name__ == "__main__":
    mimetypes.add_type("text/javascript", ".js")
    mimetypes.add_type("application/wasm", ".wasm")
    if online.problem():
        sys.exit(f"\n  /!\\ Mise en ligne impossible : {online.problem()}\n")
    host = online.bind_address()
    if ":" in host:
        Server.address_family = socket.AF_INET6
    try:
        httpd = Server((host, PORT), Handler)
    except OSError as e:
        if e.errno != errno.EADDRINUSE:
            raise
        sys.exit(f"\n  /!\\ L'appli tourne déjà dans une autre fenêtre noire, peut-être réduite (port {PORT} occupé).\n"
                 "      Tu peux utiliser le site. Après une mise à jour, ferme cette autre fenêtre puis relance.\n")
    print(f"\n  liotlec alternative  ->  {online.URL or f'http://localhost:{PORT}'}\n")
    for scope, title in (("fr", "France"), ("intl", "International"), ("game", "Jeu vidéo")):
        print(f"  {title} :")
        for s in status()["sources"][scope]:
            state = "OK" if s["live"] else f"désactivée (ajoute {s['needs']} dans .env)"
            print(f"    - {s['label']:<20} {state}")
    if not active_sources(base_params()):
        print("\n  /!\\ Aucune source France active : ajoute au moins LBA_API_KEY dans .env (voir README).")
    print()
    alerts.start(alert_search, alert_finish, PORT)
    for s in SOURCES:
        s.warm()       # jeu video : charge les offres des studios en arriere-plan
    httpd.serve_forever()
