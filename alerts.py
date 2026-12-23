"""
liotlec alternative - alertes : relance les recherches choisies et previent quand une offre apparait.

- Un seul fil tourne en arriere-plan, tant que la fenetre de lancer.bat est ouverte : chaque alerte est relancee toutes les heures.
- La premiere fois, tout ce qui existe deja est note comme "vu" : seules les offres suivantes donnent une notification.
- En ligne (online.py) : pas de notification Windows, les nouvelles offres s'affichent sur la cloche de la page.
- Notification Windows : outil integre a Windows (PowerShell), sans rien installer. Rien ne sort de ce PC.
"""

import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

import online
from accounts import Refused, _text, clean_prefs, db
from score import Me
from sources import city_of, fold

ROOT = Path(__file__).resolve().parent
EVERY = 3600            # secondes entre deux passages
MAX_ALERTS = 10         # par compte
MAX_HITS = 100          # nouvelles offres gardees par alerte
RECENT = 10             # jours : une offre plus vieille qui "apparait" vient d'une source ajoutee ou reparee, pas d'un recruteur

_wake = threading.Event()
_retry = {}             # alerte -> heure du prochain essai, apres un echec
_run = {}               # fonctions donnees par server.py : search(recherche), finish(offres)


# --------------------------------------------------------------------------- passage en revue

def keys_of(o):
    """Une offre remise en ligne sous un autre numero n'est pas nouvelle."""
    return [f"i:{o['id']}"[:300], f"k:{fold(o['title'])[:90]}|{fold(o['company'])[:40]}|{city_of(o['location'])[:40]}"]


def check(alert):
    """Relance une alerte. Renvoie ses nouvelles offres, ou None si les sources finissent de charger."""
    result = _run["search"](json.loads(alert["search"]))
    alive = {s["id"] for s in result["sources"] if not s.get("error")}
    if result["loading"]:
        return None
    if not alive:
        raise RuntimeError("aucune source ne répond")
    known, now = set(json.loads(alert["sources"])), time.time()
    limit = datetime.fromtimestamp(min(now, alert["checked"] or now), timezone.utc) - timedelta(days=RECENT)
    limit = limit.strftime("%Y-%m-%dT%H:%M:%SZ")
    with db() as con:
        seen = {r["key"] for r in con.execute("SELECT key FROM alert_seen WHERE alert_id = ?", (alert["id"],))}
    fresh, add = [], set()
    for o in result["offers"]:
        keys = keys_of(o)
        if not seen.intersection(keys) and not add.intersection(keys) and o["source"] in known and (not o["date"] or o["date"] >= limit):
            fresh.append(o)
        add.update(keys)
    fresh = _run["finish"](fresh[:MAX_HITS])
    with db() as con:
        if not con.execute("SELECT 1 FROM alerts WHERE id = ?", (alert["id"],)).fetchone():
            return []                   # supprimee pendant la recherche
        con.executemany("INSERT OR IGNORE INTO alert_seen VALUES (?, ?)", [(alert["id"], k) for k in add - seen])
        con.executemany("INSERT OR IGNORE INTO alert_hits VALUES (?, ?, ?, ?, 0)",
                        [(alert["id"], o["id"], json.dumps(o, ensure_ascii=False), now) for o in fresh])
        con.execute("DELETE FROM alert_hits WHERE alert_id = ? AND offer_id NOT IN "
                    "(SELECT offer_id FROM alert_hits WHERE alert_id = ? ORDER BY found DESC, rowid LIMIT ?)", (alert["id"], alert["id"], MAX_HITS))
        con.execute("UPDATE alerts SET checked = ?, sources = ? WHERE id = ?", (now, json.dumps(sorted(known | alive)), alert["id"]))
    return fresh


def tick():
    """Relance les alertes qui doivent l'etre, puis envoie une seule notification par compte."""
    now, found = time.time(), {}
    with db() as con:
        rows = con.execute("SELECT * FROM alerts WHERE active = 1 AND checked < ? ORDER BY checked", (now - EVERY,)).fetchall()
    for alert in rows:
        if _retry.get(alert["id"], 0) > time.time():
            continue
        try:
            fresh = check(alert)
        except Exception as e:          # une alerte en panne ne bloque pas les autres
            sys.stderr.write(f"  alertes : {e or e.__class__.__name__}\n")
            _retry[alert["id"]] = time.time() + 300
            continue
        if fresh is None:
            continue
        _retry.pop(alert["id"], None)
        for o in fresh:
            found.setdefault(alert["user_id"], {})[o["id"]] = o
    for user_id, offers in found.items():
        with db() as con:
            user = con.execute("SELECT profile, prefs FROM users WHERE id = ?", (user_id,)).fetchone()
        if user:
            notify(*message(list(offers.values()), Me(json.loads(user["profile"]), json.loads(user["prefs"]))))


def message(offers, me):
    """Titre et lignes de la notification, les offres les plus proches du profil d'abord."""
    ranked = [((me.score(o) or {}).get("score"), o) for o in offers]
    ranked.sort(key=lambda x: -(x[0] or 0))
    lines = [f"{o['title'][:70]} · {o['company'][:40]}" + (f" ({s} %)" if s is not None else "") for s, o in ranked[:2]]
    if len(offers) > 2:
        lines[1] += f" et {len(offers) - 2} de plus"
    return (f"{len(offers)} nouvelles offres pour toi" if len(offers) > 1 else "Une nouvelle offre pour toi"), lines


def _loop():
    time.sleep(5)
    while True:
        try:
            tick()
        except Exception as e:
            sys.stderr.write(f"  alertes : {e or e.__class__.__name__}\n")
        _wake.wait(20)
        _wake.clear()


def start(search, finish, port):
    _run.update(search=search, finish=finish, port=port)
    threading.Thread(target=_loop, daemon=True, name="alertes").start()


# --------------------------------------------------------------------------- notification Windows

# Le texte passe par des variables d'environnement : il ne peut pas etre pris pour une commande.
_TOAST = r"""
$ErrorActionPreference = 'Stop'
$null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
$null = [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
$id = 'liotlec.alternative'
$key = "HKCU:\Software\Classes\AppUserModelId\$id"
if (-not (Test-Path $key)) { $null = New-Item $key -Force }
Set-ItemProperty $key DisplayName 'liotlec alternative'
Set-ItemProperty $key IconUri $env:LIOTLEC_ICON
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml($env:LIOTLEC_TOAST)
$toast = New-Object Windows.UI.Notifications.ToastNotification $xml
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($id).Show($toast)
"""


def notify(title, lines):
    """Affiche une notification Windows (un clic ouvre les nouvelles offres). Renvoie True si Windows l'a acceptee."""
    if os.name != "nt" or online.URL:
        return False
    texts = "".join(f"<text>{escape(t)}</text>" for t in [title, *lines][:3])
    link = f"http://localhost:{_run.get('port', 8000)}/?alertes=1"
    xml = (f'<toast activationType="protocol" launch="{link}"><visual><binding template="ToastGeneric">{texts}</binding></visual></toast>')
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _TOAST], capture_output=True, timeout=30,
                           stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                           env=dict(os.environ, LIOTLEC_TOAST=xml, LIOTLEC_ICON=str(ROOT / "public" / "logo.png")))
    except (OSError, subprocess.SubprocessError) as e:
        sys.stderr.write(f"  notification : {e}\n")
        return False
    if r.returncode:
        sys.stderr.write(f"  notification : {r.stderr.decode(errors='replace')[:300]}\n")
    return not r.returncode


# --------------------------------------------------------------------------- lancement avec Windows (au choix, depuis l'onglet Alertes)

def startup_file():
    if online.URL:
        return None
    base = os.environ.get("LIOTLEC_STARTUP")
    if not base and os.name == "nt" and os.environ.get("APPDATA"):
        base = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    return Path(base) / "liotlec alternative.cmd" if base else None


def set_startup(on):
    path = startup_file()
    if not path or not path.parent.is_dir():
        raise Refused("Le dossier de démarrage de Windows est introuvable.")
    try:
        if on:
            bat = str(ROOT / "lancer.bat").replace("%", "%%")
            path.write_bytes(("@echo off\r\nrem Cree par liotlec alternative (onglet Alertes). Supprime ce fichier pour l'annuler.\r\n"
                              f"chcp 65001 >nul\r\nstart \"liotlec alternative\" /min \"{bat}\" discret\r\n").encode("utf-8"))
        elif path.exists():
            path.unlink()
    except OSError as e:
        raise Refused(f"Windows a refusé : {e.strerror or e}")


# --------------------------------------------------------------------------- compte (voir account_route dans accounts.py)

def summary(con, user_id):
    rows = con.execute("SELECT a.*, (SELECT COUNT(*) FROM alert_hits h WHERE h.alert_id = a.id AND NOT h.read) AS fresh, "
                       "(SELECT COUNT(*) FROM alert_hits h WHERE h.alert_id = a.id) AS hits FROM alerts a WHERE user_id = ? ORDER BY id", (user_id,)).fetchall()
    unread = con.execute("SELECT COUNT(DISTINCT offer_id) FROM alert_hits JOIN alerts ON alerts.id = alert_id WHERE user_id = ? AND NOT read",
                         (user_id,)).fetchone()[0]
    path = startup_file()
    return {"list": [{"id": r["id"], "name": r["name"], "search": json.loads(r["search"]), "active": bool(r["active"]),
                      "checked": r["checked"], "fresh": r["fresh"], "hits": r["hits"]} for r in rows],
            "unread": unread, "startup": path.exists() if path else None}


def hits(con, user):
    """Offres trouvees par les alertes, les dernieres d'abord, avec leur score du moment."""
    me, out = Me(json.loads(user["profile"]), json.loads(user["prefs"])), {}
    for r in con.execute("SELECT h.*, a.name FROM alert_hits h JOIN alerts a ON a.id = h.alert_id WHERE user_id = ? ORDER BY found DESC, h.rowid", (user["id"],)):
        if r["offer_id"] not in out and len(out) < 200:
            o = json.loads(r["offer"])
            out[r["offer_id"]] = {"offer": dict(o, match=me.score(o)), "found": r["found"], "alert": r["name"], "read": bool(r["read"])}
    return list(out.values())


def route(user, method, action, read_json):
    """GET alerts : resume ; GET alerts/hits : offres trouvees ; POST alerts : ajouter, couper, retirer, verifier, tester..."""
    extra = {}
    if (method, action) == ("GET", "alerts/hits"):
        with db() as con:
            return {"hits": hits(con, user), **summary(con, user["id"])}
    if (method, action) == ("POST", "alerts"):
        body = read_json()
        number = body.get("id") if type(body.get("id")) is int else 0
        do = body.get("do")
        if do == "add":
            search = json.dumps(dict(clean_prefs(body.get("search")), published=True), ensure_ascii=False)
            with db() as con:
                rows = con.execute("SELECT search FROM alerts WHERE user_id = ?", (user["id"],)).fetchall()
                if any(r["search"] == search for r in rows):
                    raise Refused("Tu as déjà une alerte pour cette recherche.", 409)
                if len(rows) >= MAX_ALERTS:
                    raise Refused(f"Tu as déjà {MAX_ALERTS} alertes : supprimes-en une d'abord.")
                con.execute("INSERT INTO alerts (user_id, name, search, created) VALUES (?, ?, ?, ?)",
                            (user["id"], _text(body.get("name"), 120) or "Ma recherche", search, time.time()))
            _wake.set()
        elif do == "remove":
            with db() as con:
                con.execute("DELETE FROM alerts WHERE id = ? AND user_id = ?", (number, user["id"]))
        elif do == "active":
            with db() as con:
                con.execute("UPDATE alerts SET active = ? WHERE id = ? AND user_id = ?", (int(body.get("on") is True), number, user["id"]))
            _wake.set()
        elif do == "check":             # au plus une fois par minute
            with db() as con:
                con.execute("UPDATE alerts SET checked = MIN(checked, ?) WHERE user_id = ? AND checked > 0 AND checked < ?",
                            (time.time() - EVERY - 1, user["id"], time.time() - 60))
            _retry.clear()
            _wake.set()
        elif do == "read":
            with db() as con:
                con.execute("UPDATE alert_hits SET read = 1 WHERE alert_id IN (SELECT id FROM alerts WHERE user_id = ?)", (user["id"],))
        elif do == "test":
            extra["shown"] = notify("Les notifications marchent", ["Tu verras ici les nouvelles offres de tes alertes."])
        elif do == "startup":
            set_startup(body.get("on") is True)
        else:
            raise Refused("Demande invalide.")
    elif (method, action) != ("GET", "alerts"):
        raise Refused("Adresse inconnue.", 404)
    with db() as con:
        return {**summary(con, user["id"]), **extra}
