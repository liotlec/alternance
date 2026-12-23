"""
liotlec alternative - comptes : profil, preferences de recherche, CV, favoris, suivi des candidatures et alertes.

- Tout reste sur l'ordinateur qui fait tourner le site, dans data/liotlec.db (SQLite). Ce dossier n'est jamais publie (.gitignore).
- Mots de passe : seule une empreinte scrypt est gardee, on ne peut pas retrouver le mot de passe.
- Session : jeton aleatoire dans un cookie HttpOnly + SameSite=Strict ; la base n'en garde que l'empreinte.
- Aucune dependance : modules standard de Python.

Mot de passe oublie (a lancer dans ce dossier) :  python accounts.py mot-de-passe adresse@exemple.fr
"""

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import urllib.parse
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import online

DATA = Path(os.environ.get("LIOTLEC_DATA") or Path(__file__).resolve().parent / "data")
SESSION_DAYS = 30
MAX_CV = 5 * 1024 * 1024
MAX_JSON = 1024 * 1024
MAX_FAVS = 1000
MAX_TRACK = 1000
MIN_PASSWORD = 8

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL UNIQUE, password TEXT NOT NULL,
  profile TEXT NOT NULL DEFAULT '{}', prefs TEXT NOT NULL DEFAULT '{}', created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
  token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS cvs (
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  name TEXT NOT NULL, size INTEGER NOT NULL, added REAL NOT NULL, content BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS favs (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  offer_id TEXT NOT NULL, offer TEXT NOT NULL, added REAL NOT NULL, PRIMARY KEY (user_id, offer_id));
CREATE TABLE IF NOT EXISTS track (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  offer_id TEXT NOT NULL, offer TEXT NOT NULL, status TEXT NOT NULL, sent TEXT NOT NULL, date TEXT NOT NULL,
  note TEXT NOT NULL, added REAL NOT NULL, PRIMARY KEY (user_id, offer_id));
CREATE TABLE IF NOT EXISTS alerts (
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name TEXT NOT NULL, search TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, created REAL NOT NULL,
  checked REAL NOT NULL DEFAULT 0, sources TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS alert_seen (
  alert_id INTEGER NOT NULL REFERENCES alerts(id) ON DELETE CASCADE, key TEXT NOT NULL, PRIMARY KEY (alert_id, key)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS alert_hits (
  alert_id INTEGER NOT NULL REFERENCES alerts(id) ON DELETE CASCADE, offer_id TEXT NOT NULL, offer TEXT NOT NULL,
  found REAL NOT NULL, read INTEGER NOT NULL, PRIMARY KEY (alert_id, offer_id));
"""


class Refused(Exception):
    """Demande refusee : message affiche tel quel dans l'interface."""

    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


# --------------------------------------------------------------------------- base

_ready = set()
_setup = threading.Lock()


@contextmanager
def db():
    with _setup:
        if DATA not in _ready:
            DATA.mkdir(parents=True, exist_ok=True)
            (DATA / ".gitignore").write_text("*\n", encoding="utf-8")   # deuxieme securite : rien ici ne part sur GitHub
    con = sqlite3.connect(str(DATA / "liotlec.db"), timeout=10)
    try:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        con.execute("PRAGMA secure_delete = ON")     # un CV supprime est vraiment efface du fichier
        with _setup:
            if DATA not in _ready:
                con.executescript(SCHEMA)
                _ready.add(DATA)
        with con:
            yield con
    finally:
        con.close()


# --------------------------------------------------------------------------- mots de passe

_hashing = threading.Semaphore(2)      # chaque calcul prend 32 Mo : pas plus de deux a la fois


def _scrypt(password, salt, n, r, p):
    with _hashing:
        return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=128 * n * r * 2, dklen=32)


def hash_password(password):
    n, r, p, salt = 2 ** 15, 8, 3, secrets.token_bytes(16)
    return f"scrypt${n}${r}${p}${salt.hex()}${_scrypt(password, salt, n, r, p).hex()}"


def check_password(password, stored):
    _, n, r, p, salt, digest = stored.split("$")
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt), int(n), int(r), int(p)).hex(), digest)


def valid_password(password, email=""):
    if not isinstance(password, str) or len(password) < MIN_PASSWORD:
        raise Refused(f"Le mot de passe doit faire au moins {MIN_PASSWORD} caractères.")
    if len(password) > 200:
        raise Refused("Le mot de passe est trop long (200 caractères au maximum).")
    if len(set(password)) < 4 or password.lower() in ("12345678", "123456789", "1234567890", "password", "motdepasse",
                                                      "azertyuiop", "qwertyuiop", "azerty123", email.lower()):
        raise Refused("Ce mot de passe est trop facile à deviner.")
    return password


def valid_email(email):
    email = str(email or "").strip().lower()
    if len(email) > 200 or not re.fullmatch(r"[^@\s<>\"',;]+@[^@\s<>\"',;]+\.[^@\s<>\"',;.]+", email):
        raise Refused("Cette adresse mail n'est pas valide.")
    return email


# essais rates : au bout de 5, il faut attendre une minute
_failures, _failures_lock = {}, threading.Lock()


def check_attempts(key):
    with _failures_lock:
        count, last = _failures.get(key, (0, 0))
        if count >= 5 and time.time() - last < 60:
            raise Refused("Trop d'essais ratés. Attends une minute, puis réessaie.", 429)


def note_attempt(key, ok):
    with _failures_lock:
        if ok:
            _failures.pop(key, None)
            return
        now = time.time()
        for k in [k for k, (_, last) in _failures.items() if now - last > 900]:
            del _failures[k]
        _failures[key] = (_failures.get(key, (0, 0))[0] + 1, now)


# --------------------------------------------------------------------------- contenu du profil

TEXTS = {"firstName": 60, "lastName": 60, "phone": 30, "school": 80, "rhythm": 80, "skills": 400,
         "languages": 200, "about": 800}
LINKS = {"linkedin": 200, "github": 200, "website": 200}


def _text(value, limit, lines=False):
    value = value if isinstance(value, str) else ""
    value = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]" if lines else r"[\x00-\x1f\x7f]+", "" if lines else " ", value)
    return value.strip()[:limit]


def clean_profile(raw):
    raw = raw if isinstance(raw, dict) else {}
    out = {k: _text(raw.get(k), n, lines=k == "about") for k, n in TEXTS.items()}
    if out["phone"] and not re.fullmatch(r"\+?[\d\s().-]{6,30}", out["phone"]):
        raise Refused("Ce numéro de téléphone n'est pas valide.")
    for k, n in LINKS.items():
        url = _text(raw.get(k), n)
        if url and not re.match(r"(?i)https?://", url):
            if re.match(r"(?i)[a-z][a-z0-9+.-]*:(?!\d)", url):
                raise Refused("Un lien doit commencer par https://")
            url = "https://" + url
        if url and not re.fullmatch(r"(?i)https?://[^\s<>\"'/]+\.[^\s<>\"']+", url):
            raise Refused(f"Ce lien n'est pas valide : {url}")
        out[k] = url
    start = _text(raw.get("start"), 7)
    out["start"] = start if re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", start) else "2027-11"
    return out


def clean_prefs(raw):
    raw = raw if isinstance(raw, dict) else {}
    distance = raw.get("distance")
    out = {"q": _text(raw.get("q"), 100), "domain": _text(raw.get("domain"), 20),
           "contrat": raw.get("contrat") if raw.get("contrat") in ("apprentissage", "pro", "tous", "stage") else "apprentissage",
           "distance": distance if distance == "all" or (type(distance) is int and 1 <= distance <= 500) else 30,
           "published": raw.get("published") is True, "loc": None}
    loc = raw.get("loc")
    if isinstance(loc, dict) and loc.get("nom") and loc.get("code"):
        try:
            lat, lon = float(loc.get("lat")), float(loc.get("lon"))
        except (TypeError, ValueError):
            raise Refused("Choisis la ville dans la liste proposée.")
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise Refused("Choisis la ville dans la liste proposée.")
        out["loc"] = {"nom": _text(loc["nom"], 80), "code": _text(loc["code"], 5), "cp": _text(loc.get("cp"), 5),
                      "dep": _text(loc.get("dep"), 60), "lat": lat, "lon": lon}
    return out


# --------------------------------------------------------------------------- operations

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def open_session(con, user_id):
    token = secrets.token_urlsafe(32)
    con.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))
    con.execute("INSERT INTO sessions VALUES (?, ?, ?)", (digest(token), user_id, time.time() + SESSION_DAYS * 86400))
    return token


def find_user(con, token):
    return token and con.execute(
        "SELECT users.* FROM sessions JOIN users ON users.id = sessions.user_id WHERE token = ? AND expires > ?",
        (digest(token), time.time())).fetchone()


def describe(con, user):
    """Tout ce que l'interface doit savoir du compte (jamais l'empreinte du mot de passe, ni le contenu du CV)."""
    cv = con.execute("SELECT name, size, added FROM cvs WHERE user_id = ?", (user["id"],)).fetchone()
    favs = con.execute("SELECT offer FROM favs WHERE user_id = ? ORDER BY added, rowid", (user["id"],)).fetchall()
    track = con.execute("SELECT * FROM track WHERE user_id = ? ORDER BY added, rowid", (user["id"],)).fetchall()
    prefs = json.loads(user["prefs"])
    import alerts               # ici seulement : alerts.py a besoin de ce fichier
    return {"user": {"email": user["email"], "created": user["created"]}, "profile": json.loads(user["profile"]),
            "prefs": prefs or None, "alerts": alerts.summary(con, user["id"]), "cv": dict(cv) if cv else None, "favs": [json.loads(f["offer"]) for f in favs],
            "track": [{"id": t["offer_id"], "offer": json.loads(t["offer"]), **{k: t[k] for k in ("status", "sent", "date", "note")}}
                      for t in track]}


def register(body, visitor=""):
    if online.URL:
        if not online.allowed(f"inscription:{visitor}", 10, 3600):
            raise Refused("Trop d'essais. Réessaie dans une heure.", 429)
        code = body.get("invite")
        if not hmac.compare_digest((code.strip() if isinstance(code, str) else "").encode(), online.INVITE.encode()):
            raise Refused("Ce code d'invitation n'est pas valable. Demande-le à la personne qui gère le site.", 403)
    email = valid_email(body.get("email"))
    password = valid_password(body.get("password"), email)
    profile = clean_profile({"firstName": body.get("firstName"), "school": "42"})
    if not profile["firstName"]:
        raise Refused("Indique ton prénom.")
    hashed = hash_password(password)
    with db() as con:
        try:
            cur = con.execute("INSERT INTO users (email, password, profile, created) VALUES (?, ?, ?, ?)",
                              (email, hashed, json.dumps(profile, ensure_ascii=False), time.time()))
        except sqlite3.IntegrityError:
            raise Refused("Un compte existe déjà avec cette adresse : connecte-toi.", 409)
        return open_session(con, cur.lastrowid)


_DUMMY = []


def login(body, visitor=""):
    if not online.allowed(f"connexion:{visitor}", 20, 600):
        raise Refused("Trop d'essais. Attends dix minutes, puis réessaie.", 429)
    email, password = str(body.get("email") or "").strip().lower()[:200], body.get("password")
    password = password[:200] if isinstance(password, str) else ""
    check_attempts(email)
    with db() as con:
        user = con.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if not user and not _DUMMY:
        _DUMMY.append(hash_password(secrets.token_hex(8)))
    # meme duree de reponse que le compte existe ou non
    ok = check_password(password, user["password"] if user else _DUMMY[0]) and bool(user)
    note_attempt(email, ok)
    if not ok:
        raise Refused("Adresse ou mot de passe incorrect.", 401)
    with db() as con:
        return open_session(con, user["id"])


def confirm_password(user, password):
    check_attempts(user["email"])
    ok = isinstance(password, str) and check_password(password[:200], user["password"])
    note_attempt(user["email"], ok)
    if not ok:
        raise Refused("Mot de passe actuel incorrect.", 403)


def change_password(user, body):
    confirm_password(user, body.get("current"))
    hashed = hash_password(valid_password(body.get("password"), user["email"]))
    with db() as con:
        con.execute("UPDATE users SET password = ? WHERE id = ?", (hashed, user["id"]))
        con.execute("DELETE FROM sessions WHERE user_id = ?", (user["id"],))    # deconnecte les autres navigateurs
        return open_session(con, user["id"])


def change_email(user, body):
    email = valid_email(body.get("email"))
    confirm_password(user, body.get("current"))
    with db() as con:
        try:
            con.execute("UPDATE users SET email = ? WHERE id = ?", (email, user["id"]))
        except sqlite3.IntegrityError:
            raise Refused("Un autre compte utilise déjà cette adresse.", 409)


def change_favs(user, body):
    add = [o for o in (body.get("add") or []) if isinstance(o, dict) and isinstance(o.get("id"), str) and o["id"]]
    with db() as con:
        for o in add[:MAX_FAVS]:
            con.execute("INSERT OR IGNORE INTO favs VALUES (?, ?, ?, ?)",
                        (user["id"], o["id"][:300], json.dumps(o, ensure_ascii=False), time.time()))
        if isinstance(body.get("remove"), str):
            con.execute("DELETE FROM favs WHERE user_id = ? AND offer_id = ?", (user["id"], body["remove"][:300]))
        if con.execute("SELECT COUNT(*) FROM favs WHERE user_id = ?", (user["id"],)).fetchone()[0] > MAX_FAVS:
            raise Refused(f"Tu as atteint la limite de {MAX_FAVS} favoris.")     # annule aussi l'ajout


# etapes d'une candidature : a faire, envoyee, relancee, entretien, acceptee, refusee
STATUSES = ("todo", "sent", "followed", "interview", "yes", "no")


def _day(value):
    """Date "AAAA-MM-JJ", ou vide."""
    if value in (None, ""):
        return ""
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        raise Refused("Cette date n'est pas valide.")


def change_track(user, body):
    """Ajoute, modifie ou retire des candidatures. "merge" : n'ecrase pas celles deja dans le compte."""
    rows = body.get("set") if isinstance(body.get("set"), list) else []
    with db() as con:
        for t in rows[:MAX_TRACK]:
            offer = t.get("offer") if isinstance(t, dict) else None
            if not isinstance(offer, dict) or not isinstance(offer.get("id"), str) or not offer["id"] or t.get("status") not in STATUSES:
                raise Refused("Candidature invalide.")
            con.execute(
                "INSERT INTO track VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (user_id, offer_id) DO "
                + ("NOTHING" if body.get("merge") is True else
                   "UPDATE SET status = excluded.status, sent = excluded.sent, date = excluded.date, note = excluded.note"),
                (user["id"], offer["id"][:300], json.dumps(offer, ensure_ascii=False), t["status"], _day(t.get("sent")), _day(t.get("date")),
                 _text(t.get("note"), 2000, lines=True), time.time()))
        if isinstance(body.get("remove"), str):
            con.execute("DELETE FROM track WHERE user_id = ? AND offer_id = ?", (user["id"], body["remove"][:300]))
        if con.execute("SELECT COUNT(*) FROM track WHERE user_id = ?", (user["id"],)).fetchone()[0] > MAX_TRACK:
            raise Refused(f"Tu as atteint la limite de {MAX_TRACK} candidatures.")     # annule aussi l'ajout


def save_cv(user, name, content):
    if len(content) > MAX_CV:
        raise Refused("Ce fichier est trop lourd : 5 Mo au maximum.", 413)
    if b"%PDF-" not in content[:1024]:
        raise Refused("Ton CV doit être un fichier PDF.")
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]+', " ", name).strip(" .")[-120:] or "CV.pdf"
    if not name.lower().endswith(".pdf"):
        name += ".pdf"
    with db() as con:
        con.execute("INSERT OR REPLACE INTO cvs VALUES (?, ?, ?, ?, ?)",
                    (user["id"], name, len(content), time.time(), content))


# --------------------------------------------------------------------------- http

PREFIX = "/api/account"


class AccountRoutes:
    """Ajoute les adresses /api/account... au serveur (voir Handler dans server.py)."""

    def cookie_name(self):
        if online.URL:
            return "__Host-liotlec"         # le navigateur refuse ce nom sans https, ou pose par un sous-domaine voisin
        return f"liotlec_{self.server.server_address[1]}"     # un cookie par port : deux serveurs ne se genent pas

    def session_token(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            key, _, value = part.strip().partition("=")
            if key == self.cookie_name():
                return value
        return ""

    def set_session(self, token):
        age = SESSION_DAYS * 86400 if token else 0
        return ("Set-Cookie", f"{self.cookie_name()}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}{'; Secure' if online.URL else ''}")

    def from_our_page(self, writing):
        """Refuse les demandes venues d'un autre site ouvert dans le meme navigateur."""
        host = (self.headers.get("Host") or "").lower()
        port = self.server.server_address[1]
        if host not in ((online.NAME,) if online.URL else (f"localhost:{port}", f"127.0.0.1:{port}")):
            return False
        if not writing:
            return True
        origin = self.headers.get("Origin")
        return self.headers.get("X-Liotlec") == "1" and origin in (None, online.URL or f"http://{host}")

    def read_body(self, limit):
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = -1
        if size < 0:
            raise Refused("Demande invalide.")
        if size > limit:
            # on lit quand meme un envoi un peu trop gros, sinon le navigateur n'affiche pas notre message
            left = min(size, 30 * 1024 * 1024)
            while left > 0:
                chunk = self.rfile.read(min(left, 65536))
                if not chunk:
                    break
                left -= len(chunk)
            raise Refused("Envoi trop lourd.", 413)
        body = self.rfile.read(size)
        if len(body) != size:
            raise Refused("Envoi interrompu, réessaie.")
        return body

    def read_json(self):
        try:
            body = json.loads(self.read_body(MAX_JSON) or b"{}")
        except ValueError:
            raise Refused("Demande invalide.")
        if not isinstance(body, dict):
            raise Refused("Demande invalide.")
        return body

    def handle_account(self, method, path):
        try:
            if not self.from_our_page(method != "GET"):
                raise Refused("Demande refusée.", 403)
            self.account_route(method, path[len(PREFIX):].strip("/"))
        except Refused as e:
            self.send_json({"error": str(e)}, e.code)
        except sqlite3.Error as e:
            sys.stderr.write(f"  comptes : {e}\n")
            self.send_json({"error": "Les données du compte sont inaccessibles pour le moment. Réessaie."}, 500)

    def account_route(self, method, action):
        token = self.session_token()
        visitor = online.visitor(self.headers, self.client_address[0])
        with db() as con:
            user = find_user(con, token)

        if (method, action) == ("GET", ""):
            if not user:
                return self.send_json({"user": None})
            return self.reply_account(token)
        if (method, action) == ("POST", "register"):
            return self.reply_account(register(self.read_json(), visitor), new=True)
        if (method, action) == ("POST", "login"):
            return self.reply_account(login(self.read_json(), visitor), new=True)
        if (method, action) == ("POST", "logout"):
            with db() as con:
                con.execute("DELETE FROM sessions WHERE token = ?", (digest(token),))
            return self.send_json({"user": None}, headers=[self.set_session("")])

        if not user:
            raise Refused("Ta session a expiré : reconnecte-toi.", 401)
        if (method, action) == ("GET", "cv"):
            return self.send_cv(user)
        if (method, action) == ("PUT", "cv"):
            content = self.read_body(MAX_CV)
            save_cv(user, urllib.parse.unquote(self.headers.get("X-File-Name") or ""), content)
        elif (method, action) == ("DELETE", "cv"):
            with db() as con:
                con.execute("DELETE FROM cvs WHERE user_id = ?", (user["id"],))
        elif (method, action) in (("POST", "profile"), ("POST", "prefs")):
            clean = (clean_profile if action == "profile" else clean_prefs)(self.read_json())
            with db() as con:
                con.execute(f"UPDATE users SET {action} = ? WHERE id = ?",
                            (json.dumps(clean, ensure_ascii=False), user["id"]))
        elif (method, action) in (("POST", "favs"), ("POST", "track")):
            (change_favs if action == "favs" else change_track)(user, self.read_json())
            return self.send_json({"ok": True})
        elif action.split("/")[0] == "alerts":
            import alerts               # ici seulement : alerts.py a besoin de ce fichier
            return self.send_json(alerts.route(user, method, action, self.read_json))
        elif (method, action) == ("POST", "email"):
            change_email(user, self.read_json())
        elif (method, action) == ("POST", "password"):
            return self.reply_account(change_password(user, self.read_json()), new=True)
        elif (method, action) == ("POST", "delete"):
            confirm_password(user, self.read_json().get("current"))
            with db() as con:
                con.execute("DELETE FROM users WHERE id = ?", (user["id"],))     # et, en cascade, CV, favoris, suivi, sessions
            return self.send_json({"user": None}, headers=[self.set_session("")])
        else:
            raise Refused("Adresse inconnue.", 404)
        self.reply_account(token)

    def reply_account(self, token, new=False):
        with db() as con:
            user = find_user(con, token)
            if not user:
                raise Refused("Ta session a expiré : reconnecte-toi.", 401)
            data = describe(con, user)
        self.send_json(data, headers=[self.set_session(token)] if new else [])

    def send_cv(self, user):
        with db() as con:
            cv = con.execute("SELECT name, content FROM cvs WHERE user_id = ?", (user["id"],)).fetchone()
        if not cv:
            raise Refused("Aucun CV enregistré.", 404)
        kind = "attachment" if self.path.endswith("?telecharger") else "inline"
        self.send_response(200)
        self.send_header("Content-Type", "application/pdf")
        self.send_header("Content-Length", str(len(cv["content"])))
        self.send_header("Content-Disposition", f"{kind}; filename*=UTF-8''{urllib.parse.quote(cv['name'])}")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(cv["content"])


# --------------------------------------------------------------------------- mot de passe oublie

def main(args):
    if len(args) != 2 or args[0] != "mot-de-passe":
        sys.exit("Usage : python accounts.py mot-de-passe adresse@exemple.fr")
    import getpass
    email = args[1].strip().lower()
    with db() as con:
        if not con.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
            sys.exit("Aucun compte avec cette adresse sur ce PC.")
    try:
        password = valid_password(getpass.getpass("Nouveau mot de passe (rien ne s'affiche, c'est normal) : "), email)
    except Refused as e:
        sys.exit(str(e))
    if getpass.getpass("Encore une fois : ") != password:
        sys.exit("Les deux mots de passe sont différents.")
    with db() as con:
        con.execute("UPDATE users SET password = ? WHERE email = ?", (hash_password(password), email))
        con.execute("DELETE FROM sessions WHERE user_id = (SELECT id FROM users WHERE email = ?)", (email,))
    print("C'est fait : tu peux te connecter avec ton nouveau mot de passe.")


if __name__ == "__main__":
    main(sys.argv[1:])
