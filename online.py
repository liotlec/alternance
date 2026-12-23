"""
liotlec alternative - mode "en ligne" : ce qui change quand le site n'est plus seulement sur ton PC.

Il s'active avec deux lignes dans .env (voir MISE-EN-LIGNE.md) :
  LIOTLEC_ONLINE=https://ton-adresse     adresse publique du site
  LIOTLEC_INVITE=...                     code a donner aux personnes qui peuvent creer un compte

Sans ces lignes, rien ne change : le serveur n'ecoute que sur ce PC.
En ligne, le site est prive : il faut un compte pour chercher, et le code d'invitation pour creer un compte.

Preparer les deux lignes :  python online.py https://ton-adresse
"""

import base64
import hashlib
import os
import re
import secrets
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
URL = os.environ.get("LIOTLEC_ONLINE", "").strip().rstrip("/").lower()
INVITE = os.environ.get("LIOTLEC_INVITE", "").strip()
MIN_INVITE = 16
NAME = URL.partition("://")[2]          # nom du site, tel que le navigateur l'envoie dans Host


def problem():
    """Raison de ne pas demarrer en ligne, ou "" : mieux vaut un site arrete qu'un site ouvert a tous par erreur."""
    if not URL:
        return ""
    if not re.fullmatch(r"https://[a-z0-9.-]+(:\d+)?", URL):
        return "LIOTLEC_ONLINE doit être une adresse complète en https, par exemple https://mon-site.fr"
    if len(INVITE) < MIN_INVITE:
        return f"LIOTLEC_INVITE doit faire au moins {MIN_INVITE} caractères. Pour en créer un : python online.py {URL}"
    return ""


def bind_address():
    """Adresse a ecouter. Sur internet, l'hebergeur la donne dans IP ; sinon un relais HTTPS tourne sur la meme machine."""
    return (os.environ.get("IP", "").strip() or "127.0.0.1") if URL else "127.0.0.1"


# --------------------------------------------------------------------------- limites

_hits, _hits_lock = {}, threading.Lock()


def allowed(key, count, seconds):
    """Au plus `count` demandes par periode. Sur ton PC : pas de limite."""
    if not URL:
        return True
    now = time.time()
    with _hits_lock:
        if len(_hits) > 5000:
            for k in [k for k, (_, end) in _hits.items() if end < now]:
                del _hits[k]
        n, end = _hits.get(key, (0, 0))
        if end < now:
            n, end = 0, now + seconds
        _hits[key] = (n + 1, end)
        return n < count


def visitor(headers, address):
    """Adresse du visiteur. Le relais HTTPS de l'hebergeur ajoute la vraie en dernier : c'est la seule a croire."""
    return (headers.get("X-Forwarded-For") or "").split(",")[-1].strip()[:60] or address


# --------------------------------------------------------------------------- en-tetes de securite

_INLINE = re.compile(rb"<script>(.*?)</script>", re.S)


def page_headers(body):
    """Une page n'execute que nos scripts : meme si une annonce contenait du code, le navigateur le refuserait."""
    # le navigateur calcule l'empreinte avec des fins de ligne simples
    inline = " ".join(f"'sha256-{base64.b64encode(hashlib.sha256(s.replace(bytes([13, 10]), bytes([10]))).digest()).decode()}'" for s in _INLINE.findall(body))
    rules = ["default-src 'self'", f"script-src 'self' 'wasm-unsafe-eval' {inline}".strip(), "style-src 'self' 'unsafe-inline'",
             "img-src 'self' https: data:", "connect-src 'self' https://geo.api.gouv.fr https://storage.googleapis.com",
             "object-src 'none'", "base-uri 'none'", "form-action 'self'", "frame-ancestors 'none'"]
    out = [("Content-Security-Policy", "; ".join(rules)), ("Referrer-Policy", "strict-origin-when-cross-origin")]
    if URL:
        out += [("Strict-Transport-Security", "max-age=15552000"), ("X-Robots-Tag", "noindex, nofollow")]
    return out


# --------------------------------------------------------------------------- dictionnaires de traduction

# Mozilla ne laisse que les pages locales telecharger ses dictionnaires : en ligne, le serveur en garde une copie.
# Seuls les fichiers cites dans translate.js sont servis, et le navigateur verifie leur empreinte.
MOZILLA = "https://storage.googleapis.com/moz-fx-translations-data--303e-prod-translations-data/models/"
_dico_lock = threading.Lock()


def dictionary(name, folder):
    """Fichier de dictionnaire (telecharge au premier besoin), ou None si le nom n'est pas dans la liste."""
    text = (ROOT / "public" / "translate.js").read_text(encoding="utf-8")
    sizes = dict(re.findall(r'\["([a-z]{2}-[a-z]{2}/[\w/.-]+\.gz)", (\d+),', text))
    if name not in sizes or ".." in name:
        return None
    path = Path(folder) / name.replace("/", "_")
    with _dico_lock:
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            with urllib.request.urlopen(urllib.request.Request(MOZILLA + name, headers={"User-Agent": "job-search-client/1.0"}), timeout=30) as r:
                data = r.read(int(sizes[name]) + 1)
            if len(data) != int(sizes[name]):
                raise OSError("dictionnaire incomplet")
            part = path.with_suffix(".part")
            part.write_bytes(data)
            part.replace(path)
    return path


# --------------------------------------------------------------------------- preparation

def main(args):
    url = args[0].strip().rstrip("/").lower() if len(args) == 1 else ""
    if not re.fullmatch(r"https://[a-z0-9.-]+(:\d+)?", url):
        sys.exit("Usage : python online.py https://ton-adresse")
    print("\nColle ces deux lignes à la fin du fichier .env du serveur en ligne (pas celui de ton PC) :\n\n"
          f"LIOTLEC_ONLINE={url}\nLIOTLEC_INVITE={secrets.token_urlsafe(18)}\n\n"
          "Le code d'invitation permet de créer un compte : ne le donne qu'aux personnes concernées, et jamais sur GitHub.\n")


if __name__ == "__main__":
    main(sys.argv[1:])
