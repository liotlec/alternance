"""
Sources d'offres de liotlec alternative.

Chaque source sait :
  - si elle est configuree (cles presentes dans .env) -> enabled()
  - si elle couvre la recherche demandee (France / pays)  -> covers(p)
  - chercher et renvoyer des offres au format commun      -> search(p)

p (parametres de recherche) contient :
  scope ("fr" | "intl" | "game"), q, domain, page,
  France : commune, ville, lat, lon, distance, contrat ("apprentissage" | "pro" | "tous"),
           stages (ajoute les stages), spont (ajoute les entreprises a contacter)
  International : country, city, kind ("stage" | "all")
  Jeu video : zone ("fr" | "world" | code pays), kind ("alt" | "stage" | "all"), et selon la zone
              le lieu en France (commune, lat, lon, distance) ou city (ville a l'etranger)
"""

import html
import json
import math
import os
import re
import subprocess
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache

PAGE_SIZE = 20
UA = "job-search-client/1.0"   # nom neutre : rien de personnel n'est envoye aux sites interroges


class ApiError(Exception):
    pass


# =========================================================================== utilitaires

def env(name):
    return os.environ.get(name, "").strip()


def fold(s):
    s = str(s or "")
    if s.isascii():             # cas le plus frequent, bien plus rapide
        return s.lower()
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def strip_html(s):
    s = re.sub(r"<(br|/p|/li|/h\d)[^>]*>", "\n", str(s or ""), flags=re.I)
    s = html.unescape(re.sub(r"<[^>]+>", "", s))
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def iso(v):
    """Normalise une date (timestamp, ISO avec ou sans fuseau...) en 'YYYY-MM-DDTHH:MM:SSZ'."""
    if v in (None, ""):
        return ""
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    m = re.match(r"(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}(?::\d{2})?))?", str(v).strip())
    if not m:
        return ""
    t = m.group(2) or "00:00:00"
    return f"{m.group(1)}T{t if len(t) == 8 else t + ':00'}Z"


def haversine(lat1, lon1, lat2, lon2):
    try:
        lat1, lon1, lat2, lon2 = map(float, (lat1, lon1, lat2, lon2))
    except (TypeError, ValueError):
        return None
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * 6371.0 * math.asin(math.sqrt(a)), 1)


# sans les adresses masquees par certains sites (emxxx@xxx.fr)
EMAIL_RE = re.compile(r"(?i)(?<![\w.+-])(?![\w.+-]*xxx)[\w.+-]+@(?!xx+\.|ex[ae]mple\.)[\w-]+\.[\w.-]*\w")
URL_RE = re.compile(r"https?://[^\s<>\"')]+")
PHONE_RE = re.compile(r"(?:\+33\s?|0)[1-9](?:[\s.-]?\d{2}){4}")


def contact_from_text(text):
    """Cherche un mail / telephone ecrits dans le texte d'une offre."""
    m_mail, m_phone = EMAIL_RE.search(text or ""), PHONE_RE.search(text or "")
    return {"name": "", "phone": m_phone.group(0) if m_phone else "",
            "email": m_mail.group(0) if m_mail else "", "applyUrl": ""}


def offer(**kw):
    """Offre au format commun (toutes les cles presentes)."""
    o = {"id": "", "title": "Offre sans titre", "company": "Entreprise non communiquée", "logo": "",
         "companyUrl": "", "location": "", "lat": None, "lon": None, "distance": None, "date": "",
         "contract": "", "duration": "", "schedule": "", "salary": "", "experience": "", "sector": "",
         "description": "", "url": "", "country": None,
         "contact": {"name": "", "phone": "", "email": "", "applyUrl": ""}}
    o.update({k: v for k, v in kw.items() if v not in (None, "")})
    o["date"] = iso(o["date"])
    if len(o["description"]) > 2500:
        o["description"] = o["description"][:2500].rsplit(" ", 1)[0] + "…"
    return o


# --- cache HTTP : evite de depasser les quotas (Jooble 100/jour, Remotive 4/jour...) ---
_cache = {}
_swept = [0.0]


def remember(key, ttl, value):
    """Garde une reponse, et jette de temps en temps les perimees : le serveur peut tourner des semaines sans grossir."""
    now = time.time()
    if now - _swept[0] > 300:
        _swept[0] = now
        for k in [k for k, (end, _) in list(_cache.items()) if end < now]:
            _cache.pop(k, None)
    _cache[key] = (now + ttl, value)


def http_json(url, *, method="GET", json_body=None, form=None, headers=None, ttl=600, name="API"):
    key = (method, url, json.dumps(json_body, sort_keys=True) if json_body is not None else None,
           json.dumps(form, sort_keys=True) if form else None)
    hit = _cache.get(key)
    if ttl and hit and hit[0] > time.time():
        return hit[1]
    h = {"Accept": "application/json", "User-Agent": UA}
    h.update(headers or {})
    data = None
    if json_body is not None:
        data = json.dumps(json_body).encode()
        h["Content-Type"] = "application/json"
    elif form is not None:
        data = urllib.parse.urlencode(form).encode()
        h["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            result = (resp.status, dict(resp.headers), json.loads(raw) if raw.strip() else None)
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:200]
        if e.code in (401, 403):
            raise ApiError(f"{name} : clé refusée ({e.code}). Vérifie ta clé dans .env.") from e
        if e.code == 429:
            raise ApiError(f"{name} : quota de requêtes dépassé, réessaie plus tard.") from e
        raise ApiError(f"{name} a répondu {e.code} : {detail}") from e
    except urllib.error.URLError as e:
        raise ApiError(f"{name} injoignable ({e.reason}).") from e
    if ttl:
        remember(key, ttl, result)
    return result


def windows_fetch(url):
    """Lit une page avec le curl de Windows : il verifie aussi le certificat du site, mais sait telecharger une autorite
    de certification que Windows ne connait pas encore (Python, lui, refuse alors le site)."""
    curl = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "curl.exe")
    if os.name != "nt" or not os.path.exists(curl) or not url.startswith("https://"):
        return None
    r = subprocess.run([curl, "-sSfL", "--proto", "=https", "--proto-redir", "=https", "-m", "20", "-A", UA, "--", url],
                       capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.stdout.decode("utf-8", errors="replace") if r.returncode == 0 else None


def http_text(url, *, ttl=3600, name="Flux"):
    """Comme http_json, pour un texte brut (flux RSS, page web)."""
    key = ("TEXT", url)
    hit = _cache.get(key)
    if ttl and hit and hit[0] > time.time():
        return hit[1]
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/rss+xml, application/xml, text/xml, text/html"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            text = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        raise ApiError(f"{name} a répondu {e.code}.") from e
    except urllib.error.URLError as e:
        text = windows_fetch(url) if "CERTIFICATE_VERIFY_FAILED" in str(e.reason) else None
        if text is None:
            raise ApiError(f"{name} injoignable ({e.reason}).") from e
    if ttl:
        remember(key, ttl, text)
    return text


def rss_items(text, name):
    """Annonces d'un flux RSS (un flux avec des entites XML declarees est refuse)."""
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise ApiError(f"{name} : flux inattendu.")
    try:
        return ET.fromstring(text).findall(".//item")
    except ET.ParseError as e:
        raise ApiError(f"{name} : flux illisible.") from e


def rss_date(it):
    try:
        return parsedate_to_datetime(it.findtext("pubDate")).astimezone(timezone.utc).isoformat()
    except (TypeError, ValueError):
        return ""


def city_of(location):
    """Ville d'une adresse, pour comparer deux offres ('la Défense 92800 Puteaux', 'Puteaux · hybride' -> 'puteaux')."""
    t = re.split(r"[(,·]", fold(location))[0]
    m = re.search(r"\b\d{5}\s+(.+)", t)
    return re.sub(r"\b(\d+(er|e|eme)?|cedex|arrondissement)\b", "", m.group(1) if m else t).strip()


def same_ad(o):
    """Cle d'une annonce au titre precis, publiee par plusieurs filiales ou sur plusieurs sites (None si titre trop court)."""
    t = re.sub(r"\(?\b[hfmwx]\s*/\s*[hfmwx](\s*/\s*\w+)?\b\)?|[^a-z0-9]+", " ", fold(o["title"])).strip()
    return f"{t[:70]}|{city_of(o['location'])}" if len(t) > 30 else None


def within(o, p):
    """Filtre local par distance, pour les rayons que l'API ne sait pas gerer.
    p["distance"] = None -> toute la France. Une offre sans coordonnees est gardee."""
    d = p["distance"]
    return d is None or o.get("distance") is None or o["distance"] <= d


def page_slice(items, page):
    if page is None:            # toutes les offres d'un coup : tri "faites pour toi", alertes
        return {"total": len(items), "hasMore": False, "offers": items}
    start = page * PAGE_SIZE
    return {"total": len(items), "hasMore": start + PAGE_SIZE < len(items),
            "offers": items[start:start + PAGE_SIZE]}


def has_words(text, p):
    """Tous les mots-cles tapes (q) sont presents dans le texte."""
    t = fold(text)
    return all(w in t for w in fold(p.get("q")).split())


def keep(head, body, p):
    """Filtre local commun a toutes les sources :
    - tous les mots de q presents dans le titre ou le texte ;
    - le titre (+ tags eventuels) doit correspondre a un metier de sortie de 42 (du domaine choisi)."""
    return has_words(head + " " + body, p) and is_42(head, p.get("domain"))


# =========================================================================== referentiels

# Domaines = metiers de sortie de 42 (tronc commun + specialisations : web, mobile, DevOps/cloud/reseau,
# data/IA, securite, graphisme/jeu video, systemes embarques / kernel).
# "rome" : codes metier envoyes a France Travail ; "kw" : mots-cles pour les autres API.
DOMAINS = {
    "dev": {"label": "Développement web & logiciel", "rome": "M1805", "kw": "développeur"},
    "sysres": {"label": "DevOps, cloud & réseaux", "rome": "M1801,M1810", "kw": "devops"},
    "data": {"label": "Data & IA", "kw": "data"},
    "cyber": {"label": "Cybersécurité", "kw": "cybersécurité"},
    "game": {"label": "Jeu vidéo & 3D", "kw": "jeu vidéo"},
    "embedded": {"label": "Embarqué & bas niveau", "kw": "embarqué"},
}
# Sans domaine choisi : tous les metiers de l'informatique (France Travail, ROME)
FT_IT_ROMES = "M1801,M1802,M1803,M1804,M1805,M1806,M1810"


def _rx(*parts):
    return re.compile("|".join(parts))


# Reconnaissance des metiers 42 dans le TITRE d'une offre (texte sans accents, en minuscules).
PATTERNS_42 = {
    "dev": _rx(
        r"developpeu", r"\bdeveloper", r"\bdevelopment\b",
        r"developpement (logiciel|informatique|web|d.applications?|mobile|de solutions|d.un code|d.outils|full)",
        r"\bsoftware", r"logiciel", r"programm(eu|ing|ier|er\b|ation (informatique|web|logiciel))",
        r"full.?stack", r"front.?end", r"back.?end", r"\bweb ?dev", r"(integrateur|concepteur) web",
        r"\bjava", r"\bpython", r"typescript", r"\breact\b", r"angular", r"\bnode", r"\bphp\b", r"c\+\+", r"\bc#",
        r"\brust\b", r"golang", r"kotlin", r"\bswift\b", r"flutter", r"\bios\b", r"android", r"\bmobile\b",
        r"\bapi\b", r"\bqa\b", r"testeu", r"\bcod(eur|euse|ing)\b", r"informati", r"\bit\b", r"entwickler",
        r"tech lead", r"(software|backend|frontend|full.?stack|mobile|web|qa|test) engineer",
        r"ingenieur (logiciel|informatique|developpement|d.etudes? informatique|test|qa)",
        r"analyste (programmeur|developpeur)"),
    "sysres": _rx(
        r"devops", r"\bsre\b", r"site reliability", r"\bcloud", r"kubernetes", r"docker", r"\blinux",
        r"\bsys ?admin", r"system ?admin", r"administrat\w* (systemes?|reseaux?|bases? de donnees|cloud|infrastructure|linux|windows)",
        r"reseaux? informatique", r"systemes? et reseaux", r"infrastructure (it|informatique|cloud|systeme)",
        r"(network|platform|infrastructure|cloud|devops|systems?) engineer",
        r"ingenieur (systemes?|reseaux?|cloud|devops|infrastructure)", r"technicien\S* (informatique|reseaux?|systemes?)",
        r"netzwerk"),
    "data": _rx(
        r"\bdata\b", r"intelligence artificielle", r"\bia\b", r"\bai\b", r"\bki\b", r"machine learning",
        r"deep learning", r"\bml\b", r"\bllm", r"\bnlp\b", r"computer vision", r"vision par ordinateur",
        r"reseaux? de neurones", r"neural", r"big data", r"data ?scien", r"statisticien"),
    "cyber": _rx(
        r"cyber", r"pentest", r"\bsoc\b", r"\brssi\b", r"infosec", r"red team", r"blue team", r"forensic",
        r"securite (informatique|des systemes|des si|du si|si|it|reseaux?|cloud|applicative|offensive|defensive|numerique|de l.information)",
        r"(it|cloud|application|network) security", r"security (engineer|analyst|consultant|researcher)",
        r"threat (intel|hunt|detect|analy)",
        r"it-sicherheit"),
    "game": _rx(
        r"jeux? video", r"\bgame", r"gameplay", r"\bunity\b", r"unreal", r"\b3d\b", r"moteur (3d|de jeu|de rendu)",
        r"graphics", r"rendering", r"\bshader"),
    "embedded": _rx(
        r"embarque", r"embedded", r"firmware", r"\biot\b", r"kernel", r"noyau linux", r"\bfpga", r"microcontr",
        r"\brtos", r"bas niveau", r"low.level"),
}
# Faux amis a exclure meme si un mot ci-dessus apparait (developpement commercial, agent de securite...)
NOT_42 = _rx(
    r"commercia", r"\bvente", r"vendeu", r"business develop", r"developpeur (foncier|commercial|d.affaires)",
    r"developpement (commercial|rh|durable|foncier|des ventes|international|de la clientele|de reseau)",
    r"reseaux? sociaux", r"social media", r"community manag", r"agent de securite",
    r"securite (incendie|au travail|privee|des biens|des personnes)", r"\bq?hse\b", r"back.?office", r"front.?office",
    r"comptab", r"teleprospect", r"marketing", r"vertrieb", r"\bsales\b", r"account manager", r"recrut", r"recruit",
    r"ressources humaines", r"\brh\b", r"charge\S* de communication", r"communication interne", r"growth", r"e-commerce", r"webmaster",
    r"(ingenieur\S*|technicien\S*|charge\S*) (en |de |du )?developpement (de |des )?(nouveaux )?(produits?|procedes?)\b(?!.*(logiciel|software|web))",
    r"(corporate|talent|people|organi[sz]ational|product|clinical|drug|process|partnerships?) development\b(?!.*(software|engineer))",
    r"\bai (trainer|training project)", r"bilingual", r"\btutor", r"puzzle", r"translat", r"linguist",      # missions en ligne a la tache
    r"\bachats?\b", r"reparat", r"3d industriel", r"dessinat", r"\bbim\b", r"projeteu", r"scrum master", r"product manager", r"chef de produit",
    r"jurist", r"auditeur", r"escape game", r"reseaux? electrique", r"developpement (des |de )?competences", r"\bseo\b")


# Dans le jeu video, un titre peut contenir un mot technique sans etre un poste de dev :
# "Environment Artist - Unreal Engine 5", "Level Designer / Scripter", "Chef de projet - IA"...
# (les technical artists, eux, sont gardes : scripts, shaders, outils)
GAME_NOT_TECH = _rx(
    r"(?<!technical )(?<!tech )artist(?!e? techni)", r"(?<!technical )(?<!tech )designer",
    r"(game|level|narrative|sound|audio|chara(cter)?|ui|ux) ?design\b(?! tools)", r"design (manager|director|lead)",
    r"animat(?!ion\w*( systems?| tools?)? (program|engineer|develop))",
    r"\bmodel(l)?er\b", r"modeleu", r"infographist", r"graphist", r"generalist", r"illustrat", r"concept art", r"sculpt",
    r"video (creator|editor)", r"produc(er|teur|trice)", r"narrative (writer|director|lead)", r"writer", r"scenarist",
    r"composer", r"sound engineer", r"community (manager|developer|lead|specialist|support)", r"user acquisition",
    r"monetization (manager|specialist|lead)", r"business (develop|partner|operations|manager|analyst|affairs|strateg)",
    r"financial (planning|analyst|controller)", r"\bcounsel\b", r"\blegal\b", r"data protection",
    r"brand (manager|director|lead|strateg)", r"\bpartner\b(?! (engineer|solutions|integration))",
    r"linguisti", r"\blqa\b", r"locali[sz]ation q", r"\bart qa\b", r"product support", r"consumer products",
    r"program(me)? (manag|lead)", r"project manag", r"chef\S* de projet", r"product (owner|director)",
    r"motion graphics", r"(?<!technical )(?<!tech )\bart (intern|director|lead|manager|outsourc)",
    r"procurement", r"mechanical", r"electrical", r"security (guard|officer)")
# Postes techniques d'un studio, en plus des motifs "metier 42" ci-dessus (dev, sysres, data, cyber, embedded)
GAME_TECH = _rx(
    r"programm(er|eur|euse|ing|ation)", r"developpement (3d|unity|unreal|de jeu|gameplay|moteur|d.outils)",
    r"\bengineer", r"ingenieu", r"\bcoder", r"script(er|eur|euse)\b", r"\bengine\b", r"moteur", r"\btools?\b", r"outils?\b",
    r"\bunity\b", r"unreal", r"\bue ?[45]\b", r"\bgraphics\b", r"render(ing|er)?\b", r"rendu\b", r"shader", r"\bgpu\b",
    r"vulkan", r"directx", r"opengl", r"technical artist", r"tech art", r"artiste technique", r"technical (director|lead)",
    r"directeur\S* technique", r"lead tech\b", r"technicien", r"technician", r"network", r"reseau", r"netcode", r"server",
    r"serveu?r", r"infrastructure", r"\bbuild\b", r"\brelease\b", r"pipeline", r"\bsecur", r"anti.?cheat", r"scientist",
    r"business intelligence", r"\bbi\b", r"\btest(er|eur|euse|ing)?s?\b", r"quality assurance",
    r"assurance qualite", r"\b(x|v|a)r\b")


# Secteurs d'activite (NAF) d'entreprises du numerique, pour les candidatures spontanees
IT_SECTORS = _rx(r"traitement de donnees", r"hebergement", r"portails internet", r"telecommunication",
                 r"edition de jeux", r"edition de logiciels", r"programmation", r"conseil en systemes",
                 r"technologies de l.information", r"gestion d.installations informatiques")


def is_42(title, domain=""):
    """Vrai si le titre correspond a un metier de sortie de 42 (et au domaine choisi, s'il y en a un)."""
    t = f" {fold(title)} "
    if NOT_42.search(t):
        return False
    if domain in PATTERNS_42 and domain != "game":
        return bool(PATTERNS_42[domain].search(t))
    # jeu video : le titre doit parler de jeu / 3D sans etre un poste artistique ou de game design
    game = bool(PATTERNS_42["game"].search(t)) and not GAME_NOT_TECH.search(t)
    if domain == "game":
        return game
    return game or any(rx.search(t) for k, rx in PATTERNS_42.items() if k != "game")


def is_game_tech(title):
    """Poste technique (42) dans un studio de jeu video, ou toutes les offres parlent deja de jeu."""
    t = f" {fold(title)} "
    if NOT_42.search(t) or GAME_NOT_TECH.search(t):
        return False
    return bool(GAME_TECH.search(t)) or any(rx.search(t) for k, rx in PATTERNS_42.items() if k != "game")
# La bonne alternance utilise le ROME 4.0 : les metiers de l'informatique sont repartis sur
# toute la famille M18xx (ex. M1839, M1852...). On demande toute la famille, puis on trie par mots du titre.
LBA_IT_ROMES = ",".join(f"M18{i:02d}" for i in range(1, 100))

# Mots-cles anglais envoyes aux API etrangeres (Adzuna, Jooble) ; "" = tous les metiers 42.
INTL_DOMAINS = {"dev": "developer", "sysres": "devops", "data": "data", "cyber": "security",
                "game": "game developer", "embedded": "embedded", "": "software"}

_EN = "internship intern apprenticeship apprentice graduate trainee"
# Pays : nom, devise, terme "stage" principal, et mots-cles "stage / alternance" dans la langue locale.
COUNTRIES = {
    "de": {"name": "Allemagne", "cur": "€", "main": "praktikum", "kw": "ausbildung werkstudent praktikum duales " + _EN},
    "gb": {"name": "Royaume-Uni", "cur": "£", "main": "apprenticeship", "kw": _EN + " placement"},
    "ch": {"name": "Suisse", "cur": "CHF", "main": "praktikum", "kw": "lehrstelle praktikum werkstudent apprentissage stage stagiaire " + _EN},
    "be": {"name": "Belgique", "cur": "€", "main": "stage", "kw": "stage stagiaire alternance stagiair " + _EN},
    "ca": {"name": "Canada", "cur": "$ CA", "main": "stage", "kw": "stage stagiaire coop " + _EN},
    "es": {"name": "Espagne", "cur": "€", "main": "prácticas", "kw": "prácticas practicas becario " + _EN},
    "it": {"name": "Italie", "cur": "€", "main": "tirocinio", "kw": "tirocinio stage apprendistato " + _EN},
    "nl": {"name": "Pays-Bas", "cur": "€", "main": "stage", "kw": "stage stagiair werkstudent " + _EN},
    "at": {"name": "Autriche", "cur": "€", "main": "praktikum", "kw": "lehre praktikum werkstudent " + _EN},
    "pl": {"name": "Pologne", "cur": "zł", "main": "staż", "kw": "staż praktyki stażysta " + _EN},
    "us": {"name": "États-Unis", "cur": "$", "main": "internship", "kw": _EN},
    "au": {"name": "Australie", "cur": "$ AU", "main": "internship", "kw": _EN},
    "nz": {"name": "Nouvelle-Zélande", "cur": "$ NZ", "main": "internship", "kw": _EN},
    "sg": {"name": "Singapour", "cur": "$ SG", "main": "internship", "kw": _EN},
    "remote": {"name": "Télétravail (monde)", "cur": "$", "main": "junior", "kw": ""},
}
# Nom du pays tel que les sites d'emploi locaux le comprennent (champ "location" de Jooble).
LOCAL_NAMES = {"de": "Deutschland", "gb": "United Kingdom", "ch": "Schweiz", "be": "Belgique", "ca": "Canada",
               "es": "España", "it": "Italia", "nl": "Nederland", "at": "Österreich", "pl": "Polska",
               "us": "United States", "au": "Australia", "nz": "New Zealand", "sg": "Singapore"}
STAGE_WORDS = ["intern", "praktik", "werkstudent", "working student", "ausbildung", "apprenti", "trainee",
               "graduate", "duales", "stage", "stagiair", "junior", "entry level", "entry-level", "student"]


# =========================================================================== sources

_LBA_POOL = ThreadPoolExecutor(max_workers=6, thread_name_prefix="lba")


def game_in_france(p):
    return p["scope"] == "game" and p.get("zone") == "fr"


class Source:
    id = ""
    label = ""
    scope = "fr"
    home = ""          # site de la source (attribution)
    needs = ""         # variables .env necessaires (affichage)
    signup = ""        # page ou creer la cle
    key_note = ""      # condition pour avoir la cle (payante, sur demande...)
    note = ""          # precision affichee dans la fenetre "Sources"
    paged = 0          # l'API decoupe elle-meme ses pages : nombre de pages lues quand il faut tout trier (score, alertes)

    def enabled(self):
        return True

    def covers(self, p):
        # les sources France servent aussi a l'espace jeu video (avec le domaine "game")
        return p["scope"] == self.scope or (self.scope == "fr" and game_in_france(p))

    def could_cover(self, p):
        """Couvrirait cette recherche si elle etait configuree (pour dire quelle cle ajouter)."""
        return self.covers(p)

    def needs_for(self, p):
        return self.needs

    def warm(self):
        """Prepare la source en arriere-plan au demarrage du serveur (facultatif)."""

    def search(self, p):
        raise NotImplementedError


# --------------------------------------------------------------------------- France Travail

class FranceTravail(Source):
    id, label, scope, home = "francetravail", "France Travail", "fr", "https://www.francetravail.fr"
    needs, signup = "FT_CLIENT_ID, FT_CLIENT_SECRET", "https://francetravail.io"
    paged = 5
    key_note = "Sur demande, réservé aux sites déjà en ligne"
    TOKEN_URL = "https://entreprise.francetravail.fr/connexion/oauth2/access_token?realm=%2Fpartenaire"
    BASE = "https://api.francetravail.io/partenaire/offresdemploi/v2"
    natures = {"apprentissage": "E2", "pro": "FS"}
    MAX_KM = 200   # au-dela : recherche nationale filtree localement

    def __init__(self):
        self._token, self._exp = None, 0.0
        self._natures_checked = False

    def enabled(self):
        return bool(env("FT_CLIENT_ID") and env("FT_CLIENT_SECRET"))

    def token(self):
        if self._token and time.time() < self._exp - 60:
            return self._token
        _, _, data = http_json(self.TOKEN_URL, method="POST", ttl=0, name="France Travail", form={
            "grant_type": "client_credentials", "client_id": env("FT_CLIENT_ID"),
            "client_secret": env("FT_CLIENT_SECRET"), "scope": "api_offresdemploiv2 o2dsoffre"})
        self._token, self._exp = data["access_token"], time.time() + int(data.get("expires_in", 1499))
        return self._token

    def get(self, path, params):
        url = f"{self.BASE}{path}?{urllib.parse.urlencode(params)}"
        return http_json(url, headers={"Authorization": f"Bearer {self.token()}"}, ttl=300, name="France Travail")

    def check_natures(self):
        """Lit les vrais codes 'apprentissage' / 'professionnalisation' dans le referentiel (une fois)."""
        if self._natures_checked:
            return
        self._natures_checked = True
        try:
            _, _, items = self.get("/referentiel/naturesContrats", {})
            for it in items or []:
                label = fold(it.get("libelle"))
                if "apprentissage" in label:
                    self.natures["apprentissage"] = it["code"]
                elif "professionnalisation" in label:
                    self.natures["pro"] = it["code"]
        except Exception:
            pass

    def normalize(self, o, p):
        lieu, ent = o.get("lieuTravail") or {}, o.get("entreprise") or {}
        c, origine = o.get("contact") or {}, o.get("origineOffre") or {}
        free = " ".join(str(c.get(k) or "") for k in ("coordonnees1", "coordonnees2", "coordonnees3", "commentaire"))
        email = c.get("courriel") or ""
        if email and not EMAIL_RE.search(email):  # parfois une phrase "Pour postuler..."
            free, email = free + " " + email, ""
        found = contact_from_text(free)
        m_url = URL_RE.search(free)
        return offer(
            id=f"ft-{o.get('id')}", title=o.get("intitule"), company=ent.get("nom"), logo=ent.get("logo"),
            companyUrl=ent.get("url"), location=lieu.get("libelle"),
            lat=lieu.get("latitude"), lon=lieu.get("longitude"),
            distance=haversine(p.get("lat"), p.get("lon"), lieu.get("latitude"), lieu.get("longitude")),
            date=o.get("dateActualisation") or o.get("dateCreation"),
            contract=o.get("natureContrat") or o.get("typeContratLibelle"), duration=o.get("typeContratLibelle"),
            schedule=o.get("dureeTravailLibelle"), salary=(o.get("salaire") or {}).get("libelle"),
            experience=o.get("experienceLibelle"), sector=o.get("secteurActiviteLibelle"),
            description=o.get("description"),
            url=origine.get("urlOrigine") or f"https://candidat.francetravail.fr/offres/recherche/detail/{o.get('id')}",
            contact={"name": c.get("nom") or "", "phone": c.get("telephone") or found["phone"],
                     "email": email or found["email"],
                     "applyUrl": c.get("urlPostulation") or (m_url.group(0) if m_url else "")})

    def search(self, p):
        self.check_natures()
        n = self.natures
        natures = [n["apprentissage"], n["pro"]] if p["contrat"] == "tous" else [n.get(p["contrat"], n["apprentissage"])]
        dom = DOMAINS.get(p["domain"]) or {}
        base = {}
        kws = [k for k in (p["q"], None if dom.get("rome") else dom.get("kw")) if k]
        if kws:
            base["motsCles"] = ",".join(kws)
        if dom.get("rome"):
            base["codeROME"] = dom["rome"]
        elif not p["domain"]:
            base["codeROME"] = FT_IT_ROMES          # tous les metiers 42 : uniquement l'informatique
        # Grand rayon : France Travail ne le gere peut-etre pas -> recherche nationale + filtre local
        local_filter = False
        if p["commune"] and p["distance"] is not None:
            if p["distance"] <= self.MAX_KM:
                base.update(commune=p["commune"], distance=p["distance"])
            else:
                local_filter = True
        start = p["page"] * PAGE_SIZE
        offers, total, more = [], 0, False
        for nature in natures:
            params = dict(base, natureContrat=nature, range=f"{start}-{start + PAGE_SIZE - 1}", sort=1)
            try:
                status, headers, data = self.get("/offres/search", params)
            except ApiError as e:
                if " 400 " not in str(e) or "distance" not in params:
                    raise
                # rayon refuse par l'API : on repasse en national et on filtre ici
                params.pop("commune"), params.pop("distance")
                local_filter = True
                status, headers, data = self.get("/offres/search", params)
            if status == 204 or not data:
                continue
            res = data.get("resultats") or []
            offers += [o for o in (self.normalize(o, p) for o in res)
                       if (not local_filter or within(o, p)) and is_42(o["title"], p["domain"])]
            m = re.search(r"/(\d+)", headers.get("Content-Range") or "")
            cnt = int(m.group(1)) if m else len(res)
            total += cnt
            more = more or start + PAGE_SIZE < cnt
        return {"total": total, "hasMore": more, "offers": offers}


# --------------------------------------------------------------------------- La bonne alternance

class LaBonneAlternance(Source):
    id, label, scope, home = "lba", "La bonne alternance", "fr", "https://labonnealternance.apprentissage.beta.gouv.fr"
    needs, signup = "LBA_API_KEY", "https://api.apprentissage.beta.gouv.fr/compte/profil"
    URL = "https://api.apprentissage.beta.gouv.fr/api/job/v1/search"

    def enabled(self):
        return bool(env("LBA_API_KEY"))

    @staticmethod
    def point(loc):
        g = (loc or {}).get("geopoint") or {}
        coords = g.get("coordinates")
        if isinstance(coords, list) and len(coords) == 2:
            return coords[1], coords[0]          # GeoJSON : [lon, lat]
        return g.get("latitude") or g.get("lat"), g.get("longitude") or g.get("lon")

    # L'API plafonne a 150 entreprises par requete, tous secteurs melanges. En demandant un metier precis
    # (developpeur, systemes et reseaux...), presque toutes sont du numerique : on en trouve bien plus.
    DEV_ROMES = ("M1805", "M1806", "M1810")
    # Offres tech rangees ailleurs que dans la famille M18 (R&D, etudes et data, support, formation)
    OTHER_ROMES = ",".join(f"{f}{i:02d}" for f in ("H12", "M14", "I14", "K21") for i in range(1, 25))
    # Points de depart de la recherche nationale, chargee en arriere-plan une fois toutes les 12 h
    HUBS = [(48.8566, 2.3522), (48.8924, 2.2360), (48.9362, 2.3574), (48.8397, 2.2399), (48.8638, 2.4485),
            (48.7309, 2.2713), (48.8014, 2.1301), (45.7640, 4.8357), (43.6045, 1.4440), (47.2184, -1.5536),
            (50.6292, 3.0573), (44.8378, -0.5792), (43.6108, 3.8767), (48.1173, -1.6778), (43.2965, 5.3698),
            (43.6163, 7.0552), (45.1885, 5.7245), (48.5734, 7.7521), (49.4432, 1.0999), (47.9030, 1.9093),
            (47.3220, 5.0415), (45.7772, 3.0870), (48.6921, 6.1844), (48.3904, -4.4861)]
    POOL_TTL = 12 * 3600

    def __init__(self):
        self._pool, self._pool_at = {}, 0.0      # entreprises de toute la France : cle -> fiche
        self._pool_job, self._lock = None, threading.Lock()

    def query(self, ttl=900, **params):
        return http_json(f"{self.URL}?{urllib.parse.urlencode(params)}", ttl=ttl, name="La bonne alternance",
                         headers={"Authorization": f"Bearer {env('LBA_API_KEY')}"})[2] or {}

    def try_query(self, **params):
        """Recherche complementaire : si elle echoue, les autres resultats suffisent."""
        try:
            return self.query(**params)
        except Exception:
            return {}

    def _fill_pool(self):
        found = {}
        for lat, lon in self.HUBS:
            for rome in self.DEV_ROMES[:2]:
                t0 = time.time()
                for r in self.try_query(ttl=0, romes=rome, latitude=lat, longitude=lon, radius=100).get("recruiters") or []:
                    found[self.recruiter_key(r)] = r
                self._pool = {**self._pool, **found}          # utilisable au fur et a mesure
                time.sleep(max(0.0, 1.8 - (time.time() - t0)))   # quota : 60 requetes par minute
        if found:                       # hors connexion : on garde l'ancienne liste et on reessaie plus tard
            self._pool = found
        self._pool_at = time.time() if found else time.time() - self.POOL_TTL + 300

    def warm(self):
        if not self.enabled():
            return
        with self._lock:
            if time.time() - self._pool_at > self.POOL_TTL and not (self._pool_job and self._pool_job.is_alive()):
                self._pool_job = threading.Thread(target=self._fill_pool, daemon=True, name="lba-entreprises")
                self._pool_job.start()

    @staticmethod
    def recruiter_key(r):
        """Une entreprise a souvent plusieurs etablissements : un seul par ville."""
        wp = r.get("workplace") or {}
        m = re.search(r"\b(\d{5})\b", (wp.get("location") or {}).get("address") or "")
        return fold(wp.get("brand") or wp.get("name") or wp.get("legal_name")).strip() + "|" + (m.group(1)[:2] if m else "")

    def job_offer(self, j, p):
        wp, ct, of = j.get("workplace") or {}, j.get("contract") or {}, j.get("offer") or {}
        types = [str(t) for t in (ct.get("type") or [])]
        ftypes = fold(" ".join(types))
        if p["contrat"] == "pro" and "profession" not in ftypes:
            return None
        if p["contrat"] == "apprentissage" and types and "apprenti" not in ftypes:
            return None
        lat, lon = self.point(wp.get("location"))
        desc = strip_html(of.get("description"))
        apply = j.get("apply") or {}
        contact = contact_from_text(desc)
        naf = (wp.get("domain") or {}).get("naf")
        return offer(
            id=f"lba-{(j.get('identifier') or {}).get('id') or (j.get('identifier') or {}).get('partner_job_id')}",
            title=strip_html(of.get("title")), company=wp.get("brand") or wp.get("name") or wp.get("legal_name"),
            companyUrl=wp.get("website"), location=(wp.get("location") or {}).get("address"),
            lat=lat, lon=lon, distance=haversine(p["lat"], p["lon"], lat, lon),
            date=(of.get("publication") or {}).get("creation"),
            contract=" / ".join(types) or "Alternance",
            duration=f"{ct['duration']} mois" if ct.get("duration") else "",
            sector=naf.get("label") if isinstance(naf, dict) else "",
            description=desc, url=apply.get("url") or "",
            contact=dict(contact, phone=apply.get("phone") or contact["phone"], applyUrl=apply.get("url") or ""))

    def recruiter_offer(self, r, p):
        """Entreprise du numerique qui recrute souvent des alternants : candidature spontanee."""
        wp = r.get("workplace") or {}
        naf = (wp.get("domain") or {}).get("naf")
        naf_label = naf.get("label") if isinstance(naf, dict) else ""
        fnaf = fold(naf_label)
        if p["domain"] == "game":
            naf_ok = "jeux" in fnaf                                # editeurs de jeux video uniquement
        else:                                                      # secteur du numerique, sauf boutiques et reparation
            naf_ok = (not naf_label or is_42(naf_label) or IT_SECTORS.search(fnaf)) \
                and not re.search(r"commerce|magasin|reparation", fnaf)
        if not naf_ok:
            return None
        lat, lon = self.point(wp.get("location"))
        name = wp.get("brand") or wp.get("name") or wp.get("legal_name") or "Entreprise"
        apply = r.get("apply") or {}
        return offer(
            id=f"lba-r-{(r.get('identifier') or {}).get('id')}",
            title=f"Candidature spontanée – {name}", company=name, companyUrl=wp.get("website"),
            location=(wp.get("location") or {}).get("address"), lat=lat, lon=lon,
            distance=haversine(p["lat"], p["lon"], lat, lon),
            contract="Candidature spontanée", sector=naf_label,
            description=(wp.get("description") or "") or
                        f"Cette entreprise ({naf_label or 'secteur non précisé'}, {wp.get('size') or 'taille non précisée'} salariés) "
                        f"recrute régulièrement des alternants. Envoie-lui une candidature spontanée.",
            url=apply.get("url") or "",
            contact={"name": "", "phone": apply.get("phone") or "", "email": "", "applyUrl": apply.get("url") or ""})

    def search(self, p):
        self.warm()
        where = {}
        # l'API accepte 200 km max : au-dela (ou toute la France) -> recherche nationale + filtre local
        if p["lat"] and p["lon"] and p["distance"] is not None and p["distance"] <= 200:
            where = {"latitude": p["lat"], "longitude": p["lon"], "radius": p["distance"]}
        spont = p.get("spont", True) and p["contrat"] != "pro"
        extra = [dict(where, romes=self.OTHER_ROMES)] + [dict(where, romes=r) for r in self.DEV_ROMES if spont and where]
        jobs = [_LBA_POOL.submit(self.try_query, **x) for x in extra]
        # LBA_IT_ROMES : on ne veut que les metiers de l'informatique (42)
        found = [self.query(romes=LBA_IT_ROMES, **where)] + [f.result() for f in jobs]
        offers, seen = [], set()
        for j in (j for d in found for j in d.get("jobs") or []):
            o = self.job_offer(j, p)
            # le titre decide si c'est un metier 42 (et lequel)
            if o and not {o["id"], same_ad(o)} & seen and within(o, p) and keep(o["title"], o["description"], p):
                seen |= {o["id"], same_ad(o)} - {None}
                offers.append(o)
        companies = []
        if spont:
            pool = dict(self._pool)
            for d in found:
                pool.update((self.recruiter_key(r), r) for r in d.get("recruiters") or [])
            for r in pool.values():
                o = self.recruiter_offer(r, p)
                if o and within(o, p) and has_words(f"{o['title']} {o['sector']} {o['description']}", p):
                    companies.append(o)
        # les offres publiees d'abord, puis les entreprises ; autour d'une ville, les plus proches d'abord
        by_dist = lambda o: o["distance"] if o["distance"] is not None else 1e9
        if p["lat"]:
            companies.sort(key=by_dist)
        if p["lat"] and not where:
            offers.sort(key=by_dist)
        else:
            offers.sort(key=lambda o: o["date"], reverse=True)
        return dict(page_slice(offers + companies, p["page"]), spont=len(companies),
                    loading=spont and bool(self._pool_job and self._pool_job.is_alive()))


# --------------------------------------------------------------------------- Adzuna

class Adzuna(Source):
    label, home, needs = "Adzuna", "https://www.adzuna.fr", "ADZUNA_APP_ID, ADZUNA_APP_KEY"
    signup = "https://developer.adzuna.com"
    key_note = "Payant : 25 essais gratuits, puis abonnement"
    paged = 1          # appels comptes ou payants
    BASE = "https://api.adzuna.com/v1/api/jobs"
    CONTRACT_FR = {"permanent": "CDI", "contract": "CDD / contrat", "full_time": "Temps plein", "part_time": "Temps partiel"}
    FR_KW = {"apprentissage": "alternance alternant apprentissage apprenti",
             "pro": "alternance alternant professionnalisation",
             "tous": "alternance alternant apprentissage apprenti professionnalisation"}

    def __init__(self, scope):
        self.scope, self.id = scope, f"adzuna-{scope}"

    def enabled(self):
        return bool(env("ADZUNA_APP_ID") and env("ADZUNA_APP_KEY"))

    def covers(self, p):
        return super().covers(p) and (self.scope == "fr" or p["country"] in COUNTRIES and p["country"] != "remote")

    def get(self, country, p, params):
        url = f"{self.BASE}/{country}/search/{p['page'] + 1}?{urllib.parse.urlencode(params)}"
        return http_json(url, ttl=600, name="Adzuna")[2]

    def search(self, p):
        country = "fr" if self.scope == "fr" else p["country"]
        params = {"app_id": env("ADZUNA_APP_ID"), "app_key": env("ADZUNA_APP_KEY"),
                  "results_per_page": PAGE_SIZE, "sort_by": "date", "content-type": "application/json"}
        if self.scope == "fr":
            dom_kw = (DOMAINS.get(p["domain"]) or {}).get("kw")
            params["what_or"] = self.FR_KW.get(p["contrat"], self.FR_KW["tous"])
            if p["ville"] and p["distance"] is not None:   # sinon : toute la France
                params.update(where=p["ville"], distance=p["distance"])
        else:
            dom_kw = INTL_DOMAINS.get(p["domain"]) if p["domain"] else None
            if p["kind"] == "stage":
                params["what_or"] = COUNTRIES[country]["kw"]
            if p["city"]:
                params["where"] = p["city"]
        what = " ".join(k for k in (p["q"], dom_kw) if k)
        if what:
            params["what"] = what
        params["category"] = "it-jobs"   # categorie Adzuna "Informatique" : metiers 42 uniquement
        try:
            data = self.get(country, p, params)
        except ApiError as e:
            if " 400 " not in str(e):
                raise
            params.pop("category")           # categorie inconnue pour ce pays : le filtre par titre suffit
            data = self.get(country, p, params)
        cur = "€" if country == "fr" else COUNTRIES[country]["cur"]
        offers = []
        for o in (data or {}).get("results") or []:
            desc = strip_html(o.get("description"))
            smin, smax = o.get("salary_min"), o.get("salary_max")
            salary = ""
            if smin:
                fmt = lambda v: f"{int(v):,}".replace(",", " ")
                salary = f"{fmt(smin)}{' – ' + fmt(smax) if smax and smax != smin else ''} {cur} / an"
                if str(o.get("salary_is_predicted")) == "1":
                    salary += " (estimé)"
            loc = (o.get("location") or {}).get("display_name") or ""
            offers.append(offer(
                id=f"adz-{country}-{o.get('id')}", title=strip_html(o.get("title")),
                company=(o.get("company") or {}).get("display_name"),
                location=loc if country == "fr" else (f"{loc} · {COUNTRIES[country]['name']}" if loc else COUNTRIES[country]["name"]),
                lat=o.get("latitude"), lon=o.get("longitude"),
                distance=haversine(p.get("lat"), p.get("lon"), o.get("latitude"), o.get("longitude")),
                date=o.get("created"),
                contract=" · ".join(self.CONTRACT_FR[k] for k in (o.get("contract_type"), o.get("contract_time")) if k in self.CONTRACT_FR),
                salary=salary, sector=(o.get("category") or {}).get("label"), description=desc,
                url=o.get("redirect_url"), country=None if country == "fr" else country,
                contact=contact_from_text(desc)))
        offers = [o for o in offers if is_42(o["title"], p["domain"])]
        total = int((data or {}).get("count") or 0)
        return {"total": total, "hasMore": (p["page"] + 1) * PAGE_SIZE < total, "offers": offers}


# --------------------------------------------------------------------------- Jooble

class Jooble(Source):
    """Une cle par pays : JOOBLE_KEY_FR, JOOBLE_KEY_DE, JOOBLE_KEY_GB...
    (cle a creer sur le site Jooble du pays, ex. fr.jooble.org/api/about)."""
    label, home, signup = "Jooble", "https://jooble.org", "https://jooble.org/api/about"
    paged = 1          # appels comptes ou payants
    RADII = [0, 4, 8, 16, 26, 40, 80]
    HOSTS = {"us": "jooble.org", "gb": "uk.jooble.org"}

    def __init__(self, scope):
        self.scope, self.id = scope, f"jooble-{scope}"
        self.needs = "JOOBLE_KEY_FR" if scope == "fr" else "JOOBLE_KEY_<PAYS> (ex. JOOBLE_KEY_DE)"

    @staticmethod
    def key_for(cc):
        return env(f"JOOBLE_KEY_{cc.upper()}")

    def enabled(self):
        if self.scope == "fr":
            return bool(self.key_for("fr"))
        return any(self.key_for(cc) for cc in COUNTRIES if cc != "remote")

    def covers(self, p):
        cc = "fr" if self.scope == "fr" else p["country"]
        return super().covers(p) and cc != "remote" and bool(self.key_for(cc))

    def could_cover(self, p):
        cc = "fr" if self.scope == "fr" else p["country"]
        return super().covers(p) and cc != "remote"

    def needs_for(self, p):
        return f"JOOBLE_KEY_{('fr' if self.scope == 'fr' else p['country']).upper()}"

    def search(self, p):
        cc = "fr" if self.scope == "fr" else p["country"]
        host = env(f"JOOBLE_HOST_{cc.upper()}") or self.HOSTS.get(cc, f"{cc}.jooble.org")
        if self.scope == "fr":
            dom_kw = (DOMAINS.get(p["domain"]) or {}).get("kw") or ("" if p["q"] else "informatique")
            words = ["alternance", p["q"], dom_kw]
            national = not p["ville"] or p["distance"] is None
            body = {"keywords": " ".join(w for w in words if w), "location": "France" if national else p["ville"]}
            if not national:
                # Jooble plafonne a 80 km : au-dela on prend le maximum
                body["radius"] = str(next((r for r in self.RADII if r >= p["distance"]), 80))
        else:
            dom_kw = INTL_DOMAINS.get(p["domain"]) if (p["domain"] or not p["q"]) else ""
            words = [COUNTRIES[cc]["main"] if p["kind"] == "stage" else "", p["q"], dom_kw]
            body = {"keywords": " ".join(w for w in words if w) or "developer",
                    "location": p["city"] or LOCAL_NAMES.get(cc, COUNTRIES[cc]["name"])}
        body.update(page=p["page"] + 1, ResultOnPage=PAGE_SIZE)
        _, _, data = http_json(f"https://{host}/api/{self.key_for(cc)}", method="POST",
                               json_body=body, ttl=900, name="Jooble")
        offers = []
        for j in (data or {}).get("jobs") or []:
            desc = strip_html(j.get("snippet"))
            offers.append(offer(
                id=f"jbl-{cc}-{j.get('id')}", title=strip_html(j.get("title")), company=j.get("company"),
                location=j.get("location") if self.scope == "fr" else f"{j.get('location') or ''} · {COUNTRIES[cc]['name']}".strip(" ·"),
                date=j.get("updated"), contract=j.get("type"), salary=j.get("salary"),
                description=desc, url=j.get("link"), country=None if self.scope == "fr" else cc,
                sector=f"Source : {j['source']}" if j.get("source") else "",
                contact=contact_from_text(desc)))
        offers = [o for o in offers if is_42(o["title"], p["domain"])]
        total = int((data or {}).get("totalCount") or 0)
        return {"total": total, "hasMore": (p["page"] + 1) * PAGE_SIZE < total, "offers": offers}


# --------------------------------------------------------------------------- Arbeitnow (sans cle)

class Arbeitnow(Source):
    id, label, scope, home = "arbeitnow", "Arbeitnow", "intl", "https://www.arbeitnow.com"
    URL = "https://www.arbeitnow.com/api/job-board-api"
    PAGES = 3   # 300 offres par page, mises a jour toutes les heures
    ZONES = {"europe", "eu", "emea", "worldwide", "monde", "allemagne", "germany", "deutschland"}

    def covers(self, p):
        return p["scope"] == "intl"

    def fetch_all(self):
        jobs = []
        for page in range(1, self.PAGES + 1):
            _, _, data = http_json(f"{self.URL}?page={page}", ttl=3600, name="Arbeitnow")
            jobs += (data or {}).get("data") or []
            if not ((data or {}).get("links") or {}).get("next"):
                break
        return jobs

    def search(self, p):
        items = []
        for j in self.fetch_all():
            if p["country"] == "remote" and not j.get("remote"):
                continue
            loc = j.get("location") or ""
            codes = countries_in(loc) or {"de"}      # surtout allemand, mais publie aussi ailleurs en Europe
            if p["country"] != "remote" and p["country"] not in codes:
                continue
            # en teletravail, "ville" = zone (Europe, Allemagne...) : les offres Arbeitnow sont basees en Allemagne
            zone_ok = p["country"] == "remote" and fold(p["city"]) in self.ZONES
            if p["city"] and not zone_ok and fold(p["city"]) not in fold(loc):
                continue
            types = " ".join(j.get("job_types") or [])
            head = f"{j.get('title')} {types} {' '.join(j.get('tags') or [])}"
            if p["kind"] == "stage" and not any(w in fold(head) for w in STAGE_WORDS):
                continue
            desc = strip_html(j.get("description"))
            if not keep(j.get("title") or "", desc, p):   # metier 42 reconnu dans le titre
                continue
            items.append(offer(
                id=f"abn-{j.get('slug')}", title=j.get("title"), company=j.get("company_name"),
                location=f"{loc or 'Lieu non précisé'}{' · télétravail possible' if j.get('remote') else ''}",
                date=j.get("created_at"), contract=", ".join((j.get("job_types") or [])[:2]),
                sector=", ".join((j.get("tags") or [])[:3]), description=desc, url=j.get("url"),
                country=next((c for c in (p["country"], *sorted(codes)) if c in COUNTRIES and c != "remote"), "de"), contact=contact_from_text(desc)))
        items.sort(key=lambda o: o["date"], reverse=True)
        return page_slice(items, p["page"])


# --------------------------------------------------------------------------- Remotive (sans cle)

class Remotive(Source):
    """Offres en teletravail. Conditions Remotive : citer Remotive et renvoyer vers l'URL Remotive,
    max ~4 appels par jour -> on telecharge toute la liste une fois toutes les 6 h et on filtre ici."""
    id, label, scope, home = "remotive", "Remotive", "intl", "https://remotive.com"
    URL = "https://remotive.com/api/remote-jobs"

    def covers(self, p):
        return p["scope"] == "intl" and p["country"] == "remote"

    def search(self, p):
        _, _, data = http_json(self.URL, ttl=6 * 3600, name="Remotive")
        items = []
        for j in (data or {}).get("jobs") or []:
            zone = j.get("candidate_required_location") or ""
            if p["city"] and fold(p["city"]) not in fold(zone) and "worldwide" not in fold(zone):
                continue
            if p["kind"] == "stage" and not any(w in fold(j.get("title")) for w in STAGE_WORDS):
                continue
            desc = strip_html(j.get("description"))
            if not keep(j.get("title") or "", desc, p):   # metier 42 reconnu dans le titre
                continue
            items.append(offer(
                id=f"rmt-{j.get('id')}", title=j.get("title"), company=j.get("company_name"),
                logo=j.get("company_logo"), location=f"Télétravail · {zone}" if zone else "Télétravail",
                date=j.get("publication_date"),
                contract={"full_time": "Temps plein", "part_time": "Temps partiel", "contract": "Freelance / contrat",
                          "internship": "Stage"}.get(j.get("job_type") or "", j.get("job_type") or ""),
                salary=j.get("salary"), sector=j.get("category"), description=desc, url=j.get("url"),
                country="remote", contact=contact_from_text(desc)))
        return page_slice(items, p["page"])


# --------------------------------------------------------------------------- Himalayas (sans cle)

class Himalayas(Source):
    """Offres a distance, pays par pays. Conditions Himalayas : lien "applicationLink" inchange pour postuler,
    source citee, offres expirees retirees, pas de transmission a d'autres sites d'emploi."""
    id, label, scope, home = "himalayas", "Himalayas", "intl", "https://himalayas.app"
    note = "Offres à distance dans chaque pays, sans clé"
    URL = "https://himalayas.app/jobs/api/search"
    WORDS = {"dev": ("software", "developer"), "sysres": ("devops", "cloud"), "data": ("data", "machine learning"), "cyber": ("security",),
             "game": ("game",), "embedded": ("embedded", "firmware"), "": ("software", "data", "security")}
    TYPES = {"Intern": "Stage", "Full Time": "Temps plein", "Part Time": "Temps partiel", "Contractor": "Freelance / contrat", "Temporary": "CDD"}
    pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="himalayas")

    def ask(self, params):
        """Une ou deux pages de 20 offres (sans cle, Himalayas limite vite le nombre d'appels)."""
        jobs = []
        for page in (1, 2):
            try:
                d = http_json(f"{self.URL}?{urllib.parse.urlencode({**params, 'page': page})}", ttl=6 * 3600, name="Himalayas")[2] or {}
            except ApiError as e:
                return jobs or e
            jobs += d.get("jobs") or []
            if (d.get("totalCount") or 0) <= 20 * page:
                break
        return jobs

    def search(self, p):
        remote = p["country"] == "remote"
        where = {"worldwide": "true"} if remote else {"country": p["country"].upper()}
        # peu de stages ouverts au monde entier : on y ajoute les postes debutants
        levels = [{}] if p["kind"] == "all" else [{"employment_type": "Intern"}] + ([{"seniority": "Entry-level"}] if remote else [])
        asks = [{"q": w, **where, **level} for level in levels
                for w in ([p["q"]] if p["q"] else self.WORDS.get(p["domain"], self.WORDS[""]))]
        answers = list(self.pool.map(self.ask, asks))
        if all(isinstance(a, ApiError) for a in answers):
            raise answers[0]
        items, now = {}, time.time()
        for j in (j for a in answers if not isinstance(a, ApiError) for j in a):
            desc = strip_html(j.get("description"))
            if j.get("guid") in items or (j.get("expiryDate") or now) < now or not keep(j.get("title") or "", desc, p):
                continue
            if p["kind"] == "stage" and j.get("employmentType") == "Contractor":      # missions freelance
                continue
            zones = j.get("locationRestrictions") or []
            place = COUNTRIES[p["country"]]["name"] if not remote else "monde entier"
            low, high = j.get("minSalary"), j.get("maxSalary")
            period = {"annual": "an", "hourly": "heure", "monthly": "mois"}.get(j.get("salaryPeriod") or "annual", "")
            items[j.get("guid")] = offer(
                id=f"him-{fold(j.get('companySlug'))}-{str(j.get('guid')).rstrip('/').rsplit('/', 1)[-1]}", title=j.get("title"), company=j.get("companyName"),
                logo=j.get("companyLogo"), date=j.get("pubDate"), contract=self.TYPES.get(j.get("employmentType"), j.get("employmentType")),
                location=f"Télétravail · {place}" + (f" et {len(zones) - 1} autres pays" if len(zones) > 2 else ""),
                salary=(f"{low:,} à {high:,} {j.get('currency') or ''}".replace(",", " ") + (f" / {period}" if period else "")) if low and high else "",
                description=desc, url=j.get("applicationLink") or j.get("guid"), country=p["country"], contact=contact_from_text(desc))
        return page_slice(sorted(items.values(), key=lambda o: o["date"], reverse=True), p["page"])


# --------------------------------------------------------------------------- Jobicy (sans cle)

class Jobicy(Source):
    """Offres en teletravail. Conditions Jobicy : citer Jobicy et renvoyer vers l'annonce sur Jobicy."""
    id, label, scope, home = "jobicy", "Jobicy", "intl", "https://jobicy.com"
    URL = "https://jobicy.com/api/v2/remote-jobs?count=100"

    def covers(self, p):
        return p["scope"] == "intl" and p["country"] == "remote"

    def search(self, p):
        items = []
        for j in (http_json(self.URL, ttl=6 * 3600, name="Jobicy")[2] or {}).get("jobs") or []:
            title, zone = html.unescape(j.get("jobTitle") or ""), j.get("jobGeo") or ""
            zone = ", ".join(zone) if isinstance(zone, list) else zone
            types = j.get("jobType") if isinstance(j.get("jobType"), list) else [j.get("jobType") or ""]
            if p["city"] and fold(p["city"]) not in fold(zone) and fold(zone) not in ("anywhere", "worldwide"):
                continue
            if p["kind"] == "stage" and not any(w in fold(f"{title} {' '.join(types)} {j.get('jobLevel')}") for w in STAGE_WORDS):
                continue
            desc = strip_html(j.get("jobDescription"))
            if keep(title, desc, p):
                items.append(offer(
                    id=f"jcy-{j.get('id')}", title=title, company=html.unescape(j.get("companyName") or ""), logo=j.get("companyLogo"),
                    location=f"Télétravail · {zone}" if zone else "Télétravail", date=j.get("pubDate"),
                    contract=" / ".join({"Full-Time": "Temps plein", "Part-Time": "Temps partiel", "Internship": "Stage", "Contract": "Freelance / contrat"}.get(t, t) for t in types),
                    description=desc, url=j.get("url"), country="remote", contact=contact_from_text(desc)))
        items.sort(key=lambda o: o["date"], reverse=True)
        return page_slice(items, p["page"])


# =========================================================================== jeu video (sans cle)
#
# Espace "Jeu video" : AFJV (site d'emploi du jeu video en France et en Belgique) + pages carrieres des studios,
# lues avec les API publiques de leurs outils de recrutement (SmartRecruiters, Greenhouse, Lever, Ashby).
# Seuls les postes techniques (metiers 42) sont gardes : ni artistes, ni game designers, ni marketing.

# Zones de recherche : la France, tout l'etranger, ou un pays ou des studios recrutent
GAME_ZONES = {"fr": "France", "world": "Tout l'étranger", "de": "Allemagne", "au": "Australie",
              "be": "Belgique", "ca": "Canada", "cn": "Chine", "kr": "Corée du Sud", "es": "Espagne",
              "us": "États-Unis", "fi": "Finlande", "in": "Inde", "ie": "Irlande", "jp": "Japon", "pl": "Pologne",
              "ro": "Roumanie", "gb": "Royaume-Uni", "sg": "Singapour", "se": "Suède"}
COUNTRY_FR = {**{k: v for k, v in GAME_ZONES.items() if k != "world"},
              "it": "Italie", "nl": "Pays-Bas", "ch": "Suisse", "at": "Autriche", "pt": "Portugal", "bg": "Bulgarie",
              "ua": "Ukraine", "cz": "Tchéquie", "hu": "Hongrie", "dk": "Danemark", "no": "Norvège", "rs": "Serbie",
              "ae": "Émirats arabes unis", "my": "Malaisie", "vn": "Vietnam", "ph": "Philippines", "br": "Brésil",
              "mx": "Mexique", "lu": "Luxembourg", "nz": "Nouvelle-Zélande", "tr": "Turquie", "il": "Israël"}
# Reperer le pays dans un lieu ecrit librement ("Cary,North Carolina,United States", "Dublin, Ireland; Paris, France"...)
_PLACES = {k: re.compile(rx) for k, rx in {
    "fr": r"\bfrance\b|\bparis\b|\blyon\b|\bmontpellier\b|\bannecy\b|\bbordeaux\b|\blille\b|\bnantes\b|\btoulouse\b|\bmarseille\b|\brennes\b|\bgrenoble\b|\bcaen\b",
    "ca": r"\bcanada\b|\bmontreal\b|\bquebec\b|\btoronto\b|\bvancouver\b|\bedmonton\b|\bburnaby\b|\bontario\b|\bbritish columbia\b|\balberta\b|\bhalifax\b",
    "us": r"\bunited states\b|\busa?\b|\bu\.s\.|\bcalifornia\b|\btexas\b|\bnew york\b|\bwashington\b|\bflorida\b|\bmassachusetts\b|\bnorth carolina\b|\billinois\b|\bcolorado\b|\boregon\b|\butah\b|\bnevada\b|\barizona\b|\bvirginia\b|\bmaryland\b|\bwisconsin\b|\blos angeles\b|\bsan (mateo|francisco|diego|jose)\b|\bseattle\b|\baustin\b|\bbellevue\b|\bnovato\b|etats-unis",
    "gb": r"\bunited kingdom\b|\buk\b|\bengland\b|\bscotland\b|\bwales\b|\blondon\b|\bguildford\b|\bdundee\b|\bedinburgh\b|\bleamington\b|\bmanchester\b|\bliverpool\b|\bbrighton\b|\bnewcastle\b|royaume-uni",
    "ie": r"\bireland\b|\bdublin\b|\bcork\b|\bgalway\b|\birlande\b",
    "de": r"\bgermany\b|\bberlin\b|\bmunich\b|\bmunchen\b|\bhamburg\b|\bfrankfurt\b|\bcologne\b|\bkoln\b|\bdusseldorf\b|\bmainz\b|deutschland|allemagne",
    "es": r"\bspain\b|\bbarcelona\b|\bmadrid\b|\bvalencia\b|\bmalaga\b|espana|espagne",
    "pl": r"\bpoland\b|\bwarsaw\b|\bkrakow\b|\bwroclaw\b|\bgdansk\b|polska|pologne",
    "se": r"\bsweden\b|\bstockholm\b|\bmalmo\b|\bgothenburg\b|\bgoteborg\b|\bsuede\b",
    "fi": r"\bfinland\b|\bhelsinki\b|\bespoo\b|finlande",
    "it": r"\bitaly\b|\bmilan\b|\brome\b|\bitalie\b",
    "nl": r"\bnetherlands\b|\bamsterdam\b|\butrecht\b|pays-bas",
    "be": r"\bbelgium\b|\bgh?ent\b|\bbrussels\b|\bliege\b|belgique|bruxelles",
    "ch": r"\bswitzerland\b|\bzurich\b|\bgeneva\b|\blausanne\b|\bsuisse\b",
    "at": r"\baustria\b|\bvienna\b|\bwien\b",
    "pt": r"\bportugal\b|\blisbon\b|\bporto\b(?! alegre)",
    "ro": r"\bromania\b|\bbucharest\b|\bcraiova\b|roumanie",
    "bg": r"\bbulgaria\b|\bsofia\b",
    "ua": r"\bukraine\b|\bkyiv\b|\bkiev\b|\blviv\b|\bodesa\b",
    "cz": r"\bczech|\bprague\b|\bbrno\b",
    "hu": r"\bhungary\b|\bbudapest\b",
    "dk": r"\bdenmark\b|\bcopenhagen\b",
    "no": r"\bnorway\b|\boslo\b",
    "rs": r"\bserbia\b|\bbelgrade\b",
    "ae": r"\buae\b|\bdubai\b|\babu dhabi\b",
    "in": r"\bindia\b|\bbangalore\b|\bbengaluru\b|\bmumbai\b|\bpune\b|\bhyderabad\b|\bgurugram\b|\bgurgaon\b|\binde\b",
    "cn": r"\bchina\b|\bshanghai\b|\bbeijing\b|\bguangzhou\b|\bshenzhen\b|\bchengdu\b|\bchine\b",
    "jp": r"\bjapan\b|\btokyo\b|\bosaka\b|\bfukuoka\b|\bjapon\b",
    "kr": r"\bkorea\b|\bseoul\b|\bcoree\b",
    "sg": r"\bsingapo(re|ur)\b",
    "my": r"\bmalaysia\b|\bkuala lumpur\b",
    "vn": r"\bvietnam\b|\bho chi minh\b|\bhanoi\b",
    "ph": r"\bphilippines\b|\bmanila\b",
    "au": r"\baustralia\b|\bsydney\b|\bmelbourne\b|\bbrisbane\b|australie",
    "nz": r"\bnew zealand\b|\bauckland\b|\bwellington\b",
    "br": r"\bbrazil\b|\bbrasil\b|\bsao paulo\b|\bporto alegre\b",
    "mx": r"(?<!new )\bmexico\b|\bguadalajara\b",
    "tr": r"\bturkey\b|\bturkiye\b|\bistanbul\b",
    "il": r"\bisrael\b|\btel aviv\b",
    "lu": r"\bluxembourg\b",
}.items()}
# "Londres" doit trouver "London, UK"
CITY_ALIASES = {"londres": "london", "varsovie": "warsaw", "barcelone": "barcelona", "bruxelles": "brux|brussel",
                "gand": "gh?ent", "munich": "munich|munchen", "pekin": "beijing", "singapour": "singapore",
                "cologne": "cologne|koln", "berne": "bern"}

# "apprentissage automatique" (Quebec) = machine learning, pas un contrat d'apprentissage
ALT_RX = re.compile(r"alternan|apprenti(?!ssage (automatique|profond|machine|par renforcement))|professionnalisation"
                    r"|work.?study|work and study")
STAGE_RX = re.compile(r"\bstages?\b|stagiaire|\bintern(s|ship|ships)?\b|trainee|praktik|werkstudent|working student"
                      r"|placement year|industrial placement")
SPONT_RX = re.compile(r"candidatures? (spontanee|libre)s?|(spontaneous|general|open) application|initiativbewerbung")
SPONT_NOISE = re.compile(r"\b(f|h|m|w|x|nb|all|studios?|genders?|cdi|cdd)\b|[^a-z]+")   # "F/H/X", tirets...

# Mots-cles du jeu video, en francais ou en anglais -> cherches des deux facons,
# dans l'intitule ("head") ou dans toute l'offre ("body")
GAME_WORDS = {w: (where, re.compile(rx)) for where, words, rx in (
    ("head", ("gameplay",), r"gameplay|game ?play|\b3c\b|\bcombat\b"),
    ("head", ("moteur", "engine"), r"moteur|\bengine\b"),
    ("head", ("outil", "outils", "tool", "tools"), r"outils?\b|\btools?\b|pipeline"),
    ("head", ("reseau", "network", "online", "multijoueur", "multiplayer"),
     r"reseau|network|online|multi.?(joueur|player)|netcode|back.?end|serveu?r|\bservers?\b"),
    ("head", ("rendu", "render", "rendering", "graphics", "shader", "shaders"),
     r"rendu\b|render|\bgraphics\b|shader|\bgpu\b|vulkan|directx|technical artist|tech art"),
    ("head", ("qa", "test", "testeur", "tester"), r"\bqa\b|\btest(er|eur|euse|ing)?s?\b|quality assurance|assurance qualite"),
    ("head", ("ia", "ai"), r"\bia\b|\bai\b|machine learning|\bml\b|deep learning|scientist"),
    ("head", ("data",), r"\bdata\b|donnees|analytics|business intelligence"),
    ("body", ("unreal", "ue5"), r"unreal|\bue ?[45]\b"),
) for w in words}


@lru_cache(maxsize=256)
def word_rx(w):
    """Mot entier s'il est court ("go" ne trouve pas "good"), sinon debut de mot ("unity" ne trouve pas "community")."""
    return re.compile((r"(?<![a-z0-9])" if w[0].isalnum() else "") + re.escape(w) + (r"(?![a-z0-9])" if len(w) < 4 else ""))
LEVELS_FR = {"entry level": "Débutant accepté", "associate": "Junior ou confirmé", "mid-senior level": "Confirmé",
             "director": "Direction", "executive": "Direction"}

_GAME_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="jeu-video")   # details, geocodage
_LOAD_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="studios")     # listes d'offres des studios
_TEXT_POOL = ThreadPoolExecutor(max_workers=3, thread_name_prefix="textes")      # textes complets charges d'avance


def countries_in(*texts):
    """Codes des pays cites dans un ou plusieurs lieux (texte libre, nom ou code a 2 lettres)."""
    codes = set()
    for text in texts:
        t = fold(text).strip()
        if re.fullmatch(r"[a-z]{2}", t):
            codes.add("gb" if t == "uk" else t)
        elif t:
            codes |= {k for k, rx in _PLACES.items() if rx.search(t)}
    return codes


def clean_places(text):
    """'ES - Barcelona, Spain; Cary,North Carolina,United States' -> 'Barcelona, Spain · Cary, North Carolina, United States'"""
    places = []
    for seg in re.split(r"[;|\n]", str(text or "")):
        seg = re.sub(r"^\s*[A-Z]{2}\s+-\s+", "", seg).strip()
        seg = re.sub(r"\s*,\s*", ", ", seg)
        if "BLANK" in seg or "multiple locations" in seg.lower():
            seg = "Plusieurs lieux"
        if seg and seg not in places:
            places.append(seg)
    return " · ".join(places[:2]) + (f" · +{len(places) - 2}" if len(places) > 2 else "")


def french_city(text):
    """Premiere ville francaise d'un lieu en texte libre ('Dublin, Ireland; Paris, France' -> 'Paris')."""
    for seg in re.split(r"[;|\n]", str(text or "")):
        if countries_in(seg) == {"fr"}:
            return seg.split(",")[0].strip()
    return ""


def tidy_city(text):
    """Ville telle qu'on l'ecrit : "LILLE" -> "Lille", "Puteaux La Défense" -> "Puteaux", "AL Paris HO" (siege) -> "Paris"."""
    city = re.sub(r"^AL\s+|\s+HO$|(?<=\w)\s+La Défense$", "", " ".join(str(text or "").split()))
    city = re.sub(r"(?i)^(paris|lyon|marseille)\s+\d+\s*(er|e|[èe]me)?$|^(elancourt|massy)\s.*", lambda m: m.group(1) or m.group(3), city)
    if fold(city) == "vlizy villacoublay":      # accents perdus dans l'adresse de l'offre
        city = "Vélizy-Villacoublay"
    return city.title() if city.isupper() else city


def city_in_address(text):
    """Ville d'une adresse : "8 allée X 87280 limoges" -> "Limoges", "Toulouse - La Barigoude" -> "Toulouse"."""
    text = " ".join(str(text or "").split())
    m = re.search(r"\b\d{5}\s+([^\d,;()]+)", text)
    if m:
        text = re.sub(r"(?i)\s+cedex\b.*", "", m.group(1)).strip()
    elif re.search(r"(?i)\d|\b(rue|avenue|av|allee|allée|place|boulevard|bd|site|centre)\b", text):
        return ""                       # adresse sans ville reconnaissable
    city = tidy_city(re.split(r"\s+-\s+", text)[0])
    return city.title() if city.islower() else city


# lieux qui ne sont pas des communes (ou plus) -> commune
CITY_OF = {"aubevoye": "Le Val d'Hazey", "sophia antipolis": "Valbonne", "sophia-antipolis": "Valbonne", "la defense": "Puteaux",
           "becon les bruyeres": "Courbevoie", "roissy siege": "Roissy-en-France", "roissy charles de gaulle": "Roissy-en-France"}


def geocode_fr(city, dep=""):
    """Centre d'une commune francaise (geo.api.gouv.fr), garde en memoire."""
    city = re.sub(r"(?i)^france\s*-\s*|(?<!-en)\s*[,-]\s*france$", "", city).replace("sss", "ss")
    city = re.sub(r"(?i)-lez-", "-lès-", CITY_OF.get(fold(city), city))
    params = {"nom": city, "fields": "centre", "boost": "population", "limit": 1}
    if re.fullmatch(r"\d{2,3}|2[AB]", dep):
        params["codeDepartement"] = dep
    try:
        data = http_json(f"https://geo.api.gouv.fr/communes?{urllib.parse.urlencode(params)}",
                         ttl=30 * 86400, name="geo.api.gouv.fr")[2]
        lon, lat = data[0]["centre"]["coordinates"]
        return lat, lon
    except (ApiError, IndexError, KeyError, TypeError, ValueError):
        return None, None


def game_record(*, title, raw="", level="", date="", tech=None, desc="", **kw):
    """Offre de studio allegee, gardee en memoire puis filtree a chaque recherche."""
    title = re.sub(r"\s+", " ", str(title or "")).strip()
    r = {"title": title, "raw": raw or "", "level": level or "", "date": iso(date), "desc": desc or "",
         "company": "", "place": "", "codes": set(), "lat": None, "lon": None, "city_fr": "", "dep": "",
         "dept": "", "extra": "", "remote": False, "hybrid": False, "url": "", "home": "", "detail": None, "via": ""}
    r.update({k: v for k, v in kw.items() if v is not None})
    t, terms = fold(title), fold(f"{raw} {level} {r['extra']}")
    r["spont"] = bool(SPONT_RX.search(t))
    r["alt"] = bool(ALT_RX.search(t) or ALT_RX.search(terms))
    r["stage"] = bool(STAGE_RX.search(t) or STAGE_RX.search(terms))
    r["tech"] = is_game_tech(title) if tech is None else tech
    if r["spont"]:
        # candidature libre sans metier precise : gardee ; "Animator - Open Application" : filtree comme les autres
        if not SPONT_NOISE.sub("", SPONT_RX.sub(" ", t)).strip():
            r["tech"] = True
        r["date"] = ""             # toujours ouverte : la date de mise en ligne (parfois 2024) n'apprend rien
    r["head"] = fold(f"{title} {r['company']} {r['dept']}")
    r["where"] = fold(r["place"])
    r["body"] = f"{r['head']} {r['where']} {fold(r['desc'])}"
    return r


def game_contract(r):
    if r["spont"]:
        return "Candidature spontanée"
    if r["alt"]:
        return "Stage ou alternance" if r["stage"] else "Alternance"
    if r["stage"]:
        return "Stage"
    raw = fold(r["raw"])
    for rx, label in ((r"permanent|\bcdi\b|unbefristet|indefinido", "CDI"), (r"fixed|\bcdd\b|tempor|befristet", "CDD"),
                      (r"contractor|freelance|^contract$", "Freelance / contrat"), (r"full", "Temps plein"), (r"part", "Temps partiel")):
        if re.search(rx, raw):
            return label
    return r["raw"]


GAME_KINDS = ("alt", "stage", "all")   # alternance ; + stages ; + CDI, CDD...


def has_kind(r, kind):
    """Type de contrat demande. Une candidature spontanee sert toujours a demander une alternance."""
    return kind == "all" or r["alt"] or r["spont"] or (kind == "stage" and r["stage"])


def game_match(r, p):
    """L'offre correspond-elle au metier, a la zone, aux mots-cles et a la ville (a l'etranger) ?"""
    zone = p["zone"]
    if not r["tech"]:
        return False
    if zone == "world":
        if r["codes"] == {"fr"}:
            return False
    elif zone not in r["codes"]:
        return False
    for w in fold(p["q"]).split():
        where, rx = GAME_WORDS.get(w) or ("body", word_rx(w))
        if not rx.search(r[where]):
            return False
    city = fold(p.get("city")).strip() if zone != "fr" else ""
    return not city or bool(re.search(CITY_ALIASES.get(city, re.escape(city)), r["where"]))


def inner_span(page, css):
    """Contenu du premier <span class="css"> d'une page, spans imbriques compris."""
    m = re.search(rf'<span[^>]*class="{css}"[^>]*>', page)
    if not m:
        return ""
    depth = 1
    for tag in re.finditer(r"<(/?)span\b[^>]*>", page[m.end():]):
        depth += -1 if tag.group(1) else 1
        if not depth:
            return page[m.end():m.end() + tag.start()]
    return ""


def game_details(r):
    """Texte complet d'une offre (les listes SmartRecruiters / Greenhouse ne le contiennent pas)."""
    ats, key, jid = r["detail"]
    try:
        if ats == "sr":
            d = http_json(f"https://api.smartrecruiters.com/v1/companies/{key}/postings/{jid}", ttl=6 * 3600, name=r["company"])[2] or {}
            secs = (d.get("jobAd") or {}).get("sections") or {}
            texts = [strip_html((secs.get(k) or {}).get("text")) for k in ("jobDescription", "qualifications", "additionalInformation")]
            return "\n\n".join(x for x in texts if x), d.get("postingUrl")
        if ats == "wd":
            tenant, (host, site) = key.split(".")[0], key.split("/")
            d = http_json(f"https://{host}.myworkdayjobs.com/wday/cxs/{tenant}/{site}{jid}", ttl=6 * 3600, name=r["company"])[2] or {}
            info = d.get("jobPostingInfo") or {}
            r["date"] = iso(info.get("startDate")) or r["date"]      # la liste ne dit que "il y a plus de 30 jours"
            return strip_html(info.get("jobDescription")), info.get("externalUrl")
        if ats == "sf":
            return strip_html(inner_span(http_text(jid, ttl=6 * 3600, name=r["company"]), "jobdescription")), None
        d = http_json(f"https://boards-api.greenhouse.io/v1/boards/{key}/jobs/{jid}", ttl=6 * 3600, name=r["company"])[2] or {}
        return strip_html(html.unescape(d.get("content") or "")), d.get("absolute_url")
    except ApiError:
        return "", None


def fill_details(r):
    """Ajoute son texte complet a une offre (et le rend cherchable)."""
    if r["detail"] and not r["desc"]:
        desc, url = game_details(r)
        r["desc"], r["url"], r["body"] = desc, url or r["url"], f"{r['body']} {fold(desc)}"


def game_results(recs, p):
    """Filtre, trie et decoupe les offres de studios, puis les convertit au format commun."""
    fr = p["zone"] == "fr"
    items = [r for r in recs if game_match(r, p)]
    if fr:
        items = near(items, p)
    kinds = {k: sum(bool(has_kind(r, k)) for r in items) for k in GAME_KINDS}   # nombre d'offres par type
    items = [r for r in items if has_kind(r, p["kind"])]
    page = board_page(items, p, fr)
    page["kinds"] = kinds
    return page


def near(items, p):
    """Offres en France : calcule la distance a la ville choisie et applique le rayon."""
    if not p["lat"]:
        return items
    items = [dict(r) for r in items]        # copie : les offres en memoire servent aux autres recherches
    todo = sorted({(r["city_fr"], r["dep"]) for r in items if not r["lat"] and r["city_fr"]})
    coords = dict(zip(todo, _GAME_POOL.map(lambda c: geocode_fr(*c), todo)))
    for r in items:
        if not r["lat"] and r["city_fr"]:
            r["lat"], r["lon"] = coords[(r["city_fr"], r["dep"])]
        r["distance"] = haversine(p["lat"], p["lon"], r["lat"], r["lon"]) if r["lat"] else None
    return [r for r in items if within(r, p)]


def board_page(items, p, fr, sector="Jeu vidéo"):
    """Trie et decoupe des offres de pages carrieres, puis les convertit au format commun."""
    if fr and p["lat"] and p["distance"] is None:
        items.sort(key=lambda r: r["distance"] if r["distance"] is not None else 1e9)
    else:
        items.sort(key=lambda r: r["date"], reverse=True)
    page = page_slice(items, p["page"])
    if p["page"] is not None:
        list(_GAME_POOL.map(fill_details, page["offers"]))
    page["offers"] = [dict(game_offer(r, fr, sector), _rec=(r, fr, sector)) for r in page["offers"]]
    return page


def complete(offers, timeout=None):
    """Avant l'affichage : charge les textes manquants des pages carrieres, et retire ce qui ne sert qu'au serveur.
    Passe le delai, on affiche sans attendre : les textes finissent de charger pour la recherche suivante."""
    wait([_GAME_POOL.submit(fill_details, o["_rec"][0]) for o in offers if "_rec" in o], timeout)
    out = []
    for o in offers:
        o = dict(o)
        rec = o.pop("_rec", None)
        if rec and not o["description"] and rec[0]["desc"]:
            new = game_offer(*rec)
            o.update(description=new["description"], url=new["url"], contact=new["contact"], date=new["date"])
        out.append(o)
    return out


def locate(offers):
    """Ajoute les coordonnees des offres de pages carrieres qui n'ont qu'un nom de ville."""
    todo = {(o["_rec"][0]["city_fr"], o["_rec"][0]["dep"]) for o in offers if not o["lat"] and "_rec" in o and o["_rec"][0]["city_fr"]}
    coords = dict(zip(todo, _GAME_POOL.map(lambda c: geocode_fr(*c), todo)))
    for o in offers:
        if not o["lat"] and "_rec" in o:
            o["lat"], o["lon"] = coords.get((o["_rec"][0]["city_fr"], o["_rec"][0]["dep"])) or (None, None)


def game_offer(r, fr, sector="Jeu vidéo"):
    place = " · ".join([r["place"] or "Lieu non précisé"] + (["télétravail"] if r["remote"] else ["hybride"] if r["hybrid"] else []))
    abroad = sorted(r["codes"] - {"fr"}) or ["world"]
    return offer(
        id=r["id"], title=r["title"], company=r["company"], companyUrl=r["home"], location=place,
        lat=r["lat"], lon=r["lon"], distance=r.get("distance"), date=r["date"], contract=game_contract(r),
        experience=LEVELS_FR.get(fold(r["level"]), ""),
        sector=" · ".join(x for x in (sector, r["dept"]) if x and fold(x) not in ("other", "autre")),
        description=r["desc"], url=r["url"], country=None if fr else abroad[0], sourceLabel=r["via"] or r["company"],
        contact={"name": "", "phone": "", "email": "", "applyUrl": r["url"]})


_slow, _refused = {}, {}      # site Workday -> sa file d'attente ; -> heure de son dernier refus


def fill_later(r):
    """fill_details en arriere-plan. Les sites Workday limitent le nombre de lectures : une offre a la fois par employeur,
    et on s'arrete des que l'un d'eux refuse. Les textes manquants sont lus quand l'offre est affichee."""
    if r["detail"][0] != "wd":
        return _TEXT_POOL.submit(fill_details, r)
    host = r["detail"][1].split("/")[0]
    if host not in _slow:
        _slow[host] = ThreadPoolExecutor(max_workers=1, thread_name_prefix=host)
    _slow[host].submit(fill_slowly, r, host)


def fill_slowly(r, host):
    if r["desc"] or time.time() - _refused.get(host, 0) < 1800:
        return
    fill_details(r)
    if not r["desc"]:
        _refused[host] = time.time()
    time.sleep(2)


# --------------------------------------------------------------------------- pages carrieres des studios

STUDIOS = [   # nom, outil de recrutement, identifiant public, recrute (parfois) en France
    ("Ubisoft", "sr", "Ubisoft2", True), ("Don't Nod", "sr", "dontnod", True), ("Voodoo", "ashby", "voodoo", True),
    ("Riot Games", "gh", "riotgames", True), ("CD PROJEKT RED", "sr", "CDPROJEKTRED", False),
    ("Larian Studios", "lever", "larian", False), ("Epic Games", "gh", "epicgames", False),
    ("Supercell", "ashby", "supercell", False), ("PlayStation", "gh", "sonyinteractiveentertainmentglobal", False),
    ("Rockstar Games", "gh", "rockstargames", False), ("2K", "gh", "2k", False), ("Scopely", "gh", "scopely", False),
    ("Tripledot Studios", "gh", "tripledotstudios", False), ("Roblox", "gh", "roblox", False),
    ("Kabam", "lever", "kabam", False), ("Crytek", "lever", "crytek", False), ("Jam City", "lever", "jamcity", False),
    ("Kolibri Games", "lever", "kolibrigames", False), ("Housemarque", "gh", "housemarque", False),
    ("Wooga", "gh", "wooga", False), ("Naughty Dog", "gh", "naughtydog", False), ("Firesprite", "gh", "firesprite", False),
    ("Bungie", "gh", "bungie", False)]


class CareerPages(Source):
    """Offres publiees par des entreprises sur leur page carrieres (memes outils de recrutement pour toutes)."""
    boards = []            # nom, outil, identifiant, ...
    TTL = 3600
    SR_COUNTRY = ""        # limite SmartRecruiters a un pays ("fr")
    loaders = _LOAD_POOL
    BOARDS = {"sr": "https://careers.smartrecruiters.com/{}", "gh": "https://boards.greenhouse.io/{}",
              "lever": "https://jobs.lever.co/{}", "ashby": "https://jobs.ashbyhq.com/{}",
              "sf": "https://{}", "tt": "https://{}.teamtailor.com/jobs", "ts": "https://{}"}

    def __init__(self):
        self._boards = {}      # identifiant -> (expiration, offres)
        self._jobs = {}        # identifiant -> chargement en cours
        self._errors = {}      # identifiant -> derniere erreur
        self._lock = threading.Lock()

    def keep(self, r):
        """Offres a garder en memoire."""
        return True

    @staticmethod
    def smartrecruiters(name, key, country=""):
        out, offset = [], 0
        while True:
            d = http_json(f"https://api.smartrecruiters.com/v1/companies/{key}/postings?limit=100&offset={offset}"
                          + (f"&country={country}" if country else ""), ttl=0, name=name)[2] or {}
            for j in d.get("content") or []:
                loc = j.get("location") or {}
                code, city = str(loc.get("country") or "").lower(), loc.get("city") or ""
                fields = {f.get("fieldLabel"): f.get("valueLabel") for f in j.get("customField") or []}
                out.append(game_record(
                    id=f"sr-{key.lower()}-{j.get('id')}", title=j.get("name"), date=j.get("releasedDate"),
                    raw=fields.get("Contract") or (j.get("typeOfEmployment") or {}).get("label"),
                    level=(j.get("experienceLevel") or {}).get("label"), extra=(j.get("typeOfEmployment") or {}).get("label"),
                    dept=(j.get("function") or {}).get("label"),
                    codes={code} if code else set(), city_fr=city if code == "fr" else "",
                    place=city if code == "fr" else ", ".join(x for x in (city, COUNTRY_FR.get(code, code.upper())) if x),
                    lat=loc.get("latitude"), lon=loc.get("longitude"), remote=bool(loc.get("remote")), hybrid=bool(loc.get("hybrid")),
                    url=f"https://jobs.smartrecruiters.com/{(j.get('company') or {}).get('identifier') or key}/{j.get('id')}",
                    detail=("sr", key, j.get("id"))))
            offset += 100
            if not d.get("content") or offset >= (d.get("totalFound") or 0):
                return out

    @staticmethod
    def greenhouse(name, key):
        d = http_json(f"https://boards-api.greenhouse.io/v1/boards/{key}/jobs", ttl=0, name=name)[2] or {}
        out = []
        for j in d.get("jobs") or []:
            loc = (j.get("location") or {}).get("name") or ""
            offices = "; ".join(o.get("name") or "" for o in j.get("offices") or [])
            out.append(game_record(
                id=f"gh-{key}-{j.get('id')}", title=j.get("title"), date=j.get("first_published") or j.get("updated_at"),
                dept=", ".join(x.get("name") or "" for x in (j.get("departments") or [])[:1]),
                codes=countries_in(loc) or countries_in(offices), place=clean_places(loc or offices), city_fr=french_city(loc),
                remote="remote" in fold(loc), url=j.get("absolute_url"), detail=("gh", key, j.get("id"))))
        return out

    @staticmethod
    def lever(name, key):
        out = []
        for j in http_json(f"https://api.lever.co/v0/postings/{key}?mode=json", ttl=0, name=name)[2] or []:
            cat = j.get("categories") or {}
            places = "; ".join(cat.get("allLocations") or [cat.get("location") or ""])
            lists = [f"{x.get('text') or ''}\n{strip_html(x.get('content'))}" for x in j.get("lists") or []]
            out.append(game_record(
                id=f"lv-{key}-{j.get('id')}", title=j.get("text"), date=(j.get("createdAt") or 0) / 1000 or "",
                raw=cat.get("commitment"), dept=cat.get("team") or cat.get("department"),
                codes=countries_in(j.get("country")) | countries_in(places), place=clean_places(places), city_fr=french_city(places),
                remote=j.get("workplaceType") == "remote", hybrid=j.get("workplaceType") == "hybrid", url=j.get("hostedUrl"),
                desc="\n\n".join(x for x in (j.get("descriptionPlain"), *lists, j.get("additionalPlain")) if x)))
        return out

    @staticmethod
    def ashby(name, key):
        d = http_json(f"https://api.ashbyhq.com/posting-api/job-board/{key}", ttl=0, name=name)[2] or {}
        out = []
        for j in d.get("jobs") or []:
            if j.get("isListed") is False:
                continue
            others = j.get("secondaryLocations") or []
            places = "; ".join(x for x in [j.get("location")] + [s.get("location") for s in others] if x)
            countries = [((a or {}).get("postalAddress") or {}).get("addressCountry") for a in [j.get("address")] + [s.get("address") for s in others]]
            out.append(game_record(
                id=f"ash-{key}-{j.get('id')}", title=j.get("title"), date=j.get("publishedAt"), raw=j.get("employmentType"),
                dept=j.get("team") or j.get("department"), codes=countries_in(places) | countries_in(*countries),
                place=clean_places(places), city_fr=french_city(places), url=j.get("jobUrl"), desc=j.get("descriptionPlain"),
                remote=fold(j.get("workplaceType")) == "remote", hybrid=fold(j.get("workplaceType")) == "hybrid"))
        return out

    WD_FRANCE = "54c5b6971ffb4bf0b116fe7651ec789a"      # identifiant de la France, le meme chez tous les employeurs Workday

    @classmethod
    def workday(cls, name, key):
        """Stagiaires et apprentis en France d'un espace carrieres Workday (key = "ag.wd3/Airbus").
        Seulement des sites dont le robots.txt autorise la lecture : le verifier avant d'en ajouter un."""
        tenant, (host, site) = key.split(".")[0], key.split("/")

        def ask(facets, offset=0, limit=20):
            return http_json(f"https://{host}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs", method="POST", ttl=0, name=name,
                             json_body={"appliedFacets": facets, "limit": limit, "offset": offset, "searchText": ""})[2] or {}
        country, kinds = "", {}         # nom du filtre "pays" ; (filtre, "Alternance" ou "Intern") -> valeurs a cocher
        todo = list(ask({}, limit=1).get("facets") or [])
        while todo:
            f = todo.pop()
            for v in f.get("values") or []:
                label = fold(v.get("descriptor"))
                if "values" in v:
                    todo.append(v)
                elif v.get("id") == cls.WD_FRANCE:
                    country = f["facetParameter"]
                elif "type" in fold(f.get("facetParameter")) and re.search(r"trainee|student|\bintern\b|apprent|\bstage|alternan", label):
                    apprentice = re.search(r"apprent|alternan", label) and "intern" not in label
                    kinds.setdefault((f["facetParameter"], "Alternance" if apprentice else "Intern"), []).append(v["id"])
        out = []
        if not country:                 # aucune offre en France en ce moment
            return out
        for (param, raw), ids in kinds.items():
            offset, total = 0, 1
            while offset < min(total, 800):
                d = ask({country: [cls.WD_FRANCE], param: ids}, offset)
                total = d.get("total") or total if offset == 0 else total
                for j in d.get("jobPostings") or []:
                    path, bullets = j.get("externalPath") or "", j.get("bulletFields") or [""]
                    if not path:
                        continue
                    where = j.get("locationsText") or bullets[0]
                    if re.match(r"\d+ ", where) or re.search(r"\d{4}", where):      # "3 Locations", reference de l'offre
                        where = path.split("/")[2].replace("---", " - ").replace("-", " ")
                    city = tidy_city(re.sub(r"^(france|fr)\s*[,-]\s*|\s+area$", "", where.split(" - ")[0].strip(), flags=re.I))
                    posted = fold(j.get("postedOn"))
                    age = 0 if "today" in posted else 1 if "yesterday" in posted else int((re.search(r"(\d+) days", posted) or [0, -1])[1])
                    out.append(game_record(
                        id=f"wd-{tenant}-{path.rsplit('_', 1)[-1].lower()}", title=j.get("title"), raw=raw, codes={"fr"}, place=city, city_fr=city,
                        date=(datetime.now(timezone.utc) - timedelta(days=age)).isoformat() if age >= 0 else "",
                        remote=fold(j.get("remoteType")) == "remote", hybrid=fold(j.get("remoteType")) == "hybrid",
                        url=f"https://{host}.myworkdayjobs.com/{site}{path}", detail=("wd", key, path)))
                offset += 20
        return out

    @staticmethod
    def successfactors(name, key):
        """Page de recherche publique d'un site carrieres SuccessFactors (key = nom du site), 25 offres par page.
        Leurs flux RSS (/services/) sont interdits aux robots : ne pas les utiliser."""
        out = {}
        for word in ("stage", "alternance"):
            start = 0
            while start < 100:
                page = http_text(f"https://{key}/search/?q={word}&locationsearch=FR&sortColumn=referencedate&sortDirection=desc&startrow={start}", ttl=0, name=name)
                rows = re.findall(r'(?s)<tr class="data-row.*?</tr>', page)
                for row in rows:
                    a = re.search(r'(?s)<a href="(/job/[^"]+)"[^>]*>(.*?)</a>', row)
                    where = [x.strip() for x in strip_html((re.search(r'(?s)class="jobLocation">(.*?)</span>', row) or ["", ""])[1]).split(",")]
                    if not a or "FR" not in where:
                        continue
                    day = strip_html((re.search(r'(?s)class="jobDate[^>]*>(.*?)</span>', row) or ["", ""])[1])
                    date = ""
                    for form in ("%b %d, %Y", "%d %b %Y", "%d/%m/%Y"):
                        try:
                            date = datetime.strptime(day, form).strftime("%Y-%m-%d")
                        except ValueError:
                            pass
                    city = tidy_city(where[0])
                    url = f"https://{key}{html.unescape(html.unescape(a.group(1)))}"      # adresses echappees deux fois
                    out[url] = game_record(
                        id=f"sf-{key}-{url.rstrip('/').rsplit('/', 1)[-1]}", title=strip_html(a.group(2)), date=date, codes={"fr"},
                        place=city, city_fr=city, url=url, detail=("sf", key, url))
                start += 25
                if len(rows) < 20:
                    break
        return list(out.values())

    @staticmethod
    def teamtailor(name, key):
        out = []
        for it in rss_items(http_text(f"https://{key}.teamtailor.com/jobs.rss", ttl=0, name=name), name):
            tags = {}
            for x in it.iter():            # <tt:city>, <tt:country>... quel que soit l'espace de noms
                if x.text and "}" in x.tag:
                    tags.setdefault(x.tag.split("}")[1], []).append(x.text.strip())
            countries, cities = tags.get("country", []), tags.get("city", [])
            fr = [c for c, land in zip(cities, countries) if countries_in(land) == {"fr"}] if len(cities) == len(countries) else []
            link = it.findtext("link") or ""
            remote = fold(it.findtext("remoteStatus"))
            out.append(game_record(
                id=f"tt-{key}-{link.rsplit('/', 1)[-1].split('-')[0]}", title=it.findtext("title"), date=rss_date(it),
                dept=(tags.get("department") or [""])[0], codes=countries_in(*countries), place=" · ".join(dict.fromkeys(fr or cities)),
                city_fr=fr[0] if fr else "", remote=remote == "fully", hybrid=remote == "hybrid", url=link, desc=strip_html(it.findtext("description"))))
        return out

    @staticmethod
    def talentsoft(name, key):
        """Flux RSS proposes par un site carrieres Talentsoft (key = "site?flux 1;flux 2" : voir sa page "Tous les flux RSS")."""
        host, feeds = key.split("?", 1)
        out = {}
        for feed in feeds.split(";"):
            for it in rss_items(http_text(f"https://{host}/handlers/offerRss.ashx?LCID=1036&{feed}", ttl=0, name=name), name):
                cats, link = [" ".join((c.text or "").split()) for c in it.findall("category")], it.findtext("link") or ""
                ref = re.search(r"idOffre=(\d+)", link)
                title = (it.findtext("title") or "").strip()
                if name == "EDF" and title.startswith("FRA-REC"):      # offres de Framatome, qui a son propre site
                    continue
                city = city_in_address(cats[-1]) if len(cats) > 2 else ""
                out[link] = game_record(
                    id=f"ts-{host}-{ref.group(1) if ref else link}", title=re.sub(r"^(\d{4}-\d+|[A-Z][A-Z0-9/]*/[A-Z0-9/-]*\d{3,})\s*-\s*", "", title),
                    date=rss_date(it), raw=next((c for c in cats if ALT_RX.search(fold(c)) or STAGE_RX.search(fold(c))), ""),
                    dept=re.split(r"(?<!F)/(?!H\b)", cats[0])[-1].strip() if len(cats) > 2 else "", codes={"fr"}, place=city, city_fr=city, url=link, desc=strip_html(it.findtext("description")))
        return list(out.values())

    _ts_city = {}               # adresse de l'offre -> (lieu affiche, ville)

    def talentsoft_city(self, r):
        """Le flux ne dit pas toujours ou est le poste : on le lit sur la page de l'offre (une seule fois)."""
        if r["url"] not in self._ts_city:
            try:
                page = http_text(r["url"], ttl=0, name=r["company"])
            except ApiError:
                return
            towns = [t for t in re.findall(r'"addressLocality"\s*:\s*"([^"]*)"', page) if t and "SPÉCIFIÉ" not in t]
            area, own = (strip_html((re.search(rf'(?is)id="fldlocation_{f}"[^>]*>(.*?)</', page) or ["", ""])[1])
                         for f in ("location_geographicalareacollection", "customcodetablevalue1"))
            last = area.split(",")[-1].strip()                      # "France, Ile-de-France, Hauts-de-Seine (92)"
            if towns or (own and r["company"] == "Framatome"):
                city = city_in_address((towns or [own])[0])
                place = city
            else:
                region = "," in area and (re.search(r"\(\d\w\)$", last) or countries_in(area.split(",")[-2]))
                place, city = last, "" if region and fold(last) not in CITY_OF else re.sub(r"\s*\(.*", "", last)
            self._ts_city[r["url"]] = place, city
        r["place"], r["city_fr"] = self._ts_city[r["url"]]
        r["where"] = fold(r["place"])
        r["body"] += " " + r["where"]

    def home_of(self, ats, key):
        if ats == "wd":
            return "https://" + key.replace("/", ".myworkdayjobs.com/")
        return self.BOARDS[ats].format(key.split("?")[0])

    def _fetch(self, studio):
        name, ats, key = studio[:3]
        load = {"sr": lambda n, k: self.smartrecruiters(n, k, self.SR_COUNTRY), "gh": self.greenhouse, "lever": self.lever, "ashby": self.ashby,
                "wd": self.workday, "sf": self.successfactors, "tt": self.teamtailor, "ts": self.talentsoft}[ats]
        try:
            recs, ttl = [r for r in load(name, key) if self.keep(r)], self.TTL
            for r in recs:
                r["company"], r["home"] = name, self.home_of(ats, key)
                r["head"], r["body"] = f"{r['head']} {fold(name)}", f"{r['body']} {fold(name)}"
                if ats == "ts" and not r["place"]:
                    self.talentsoft_city(r)
            self._errors.pop(key, None)
        except Exception as e:   # injoignable : on garde l'ancienne liste et on reessaie dans 5 minutes
            recs, ttl = (self._boards.get(key) or (0, []))[1], 300
            self._errors[key] = str(e) or e.__class__.__name__
        self._boards[key] = (time.time() + ttl, recs)
        for city in {(r["city_fr"], r["dep"]) for r in recs if r["city_fr"] and not r["lat"]}:
            _TEXT_POOL.submit(geocode_fr, *city)      # villes situees d'avance : la premiere recherche n'attend pas
        # postes en France : textes complets charges d'avance, pour chercher "C++" ou "Python" dans l'annonce
        for r in recs:
            if r["tech"] and "fr" in r["codes"] and r["detail"] and not r["desc"]:
                fill_later(r)
        return recs

    def _load(self, studio):
        """Lance le chargement d'un studio (un seul a la fois, meme si plusieurs recherches le demandent)."""
        with self._lock:
            job = self._jobs.get(studio[2])
            if job is None or job.done():
                job = self._jobs[studio[2]] = self.loaders.submit(self._fetch, studio)
            return job

    def warm(self):
        for s in self.boards:
            self._load(s)

    def records(self, studio):
        """Offres d'un studio : liste en memoire, relue en arriere-plan apres une heure."""
        hit = self._boards.get(studio[2])
        if hit and hit[0] > time.time():
            return hit[1]
        job = self._load(studio)
        return hit[1] if hit else job.result(timeout=30)


class GameStudios(CareerPages):
    id, label, scope = "studios", "Studios", "game"
    boards = STUDIOS
    note = "Offres publiées par " + ", ".join(s[0] for s in STUDIOS[:6]) + f"… ({len(STUDIOS)} studios)"

    def search(self, p):
        studios = [s for s in STUDIOS if s[3] or p["zone"] != "fr"]
        for s in studios:                      # lance tous les chargements avant d'attendre le premier
            if s[2] not in self._boards:
                self._load(s)
        recs, missing = [], 0
        for s in studios:
            try:
                recs += self.records(s)
            except Exception:                  # trop lent : la recherche suivante l'aura
                missing += 1
        if not recs and missing + sum(s[2] in self._errors for s in studios) >= len(studios):
            raise ApiError("Pages carrières des studios injoignables. Vérifie ta connexion internet.")
        return game_results(recs, p)


# --------------------------------------------------------------------------- pages carrieres des entreprises tech

def talentsoft_key(site, contracts, fields="", country=""):
    """Flux RSS d'un site Talentsoft : chaque contrat (alternance, stage), seul puis croise avec les metiers du numerique
    (un flux ne donne que les 20 dernieres offres). Numeros : page "Tous les flux RSS" du site."""
    end = f"&Rss_JobCountry={country}" if country else ""
    feeds = [f"Rss_Contract={c}{extra}{end}" for c in contracts.split() for extra in ["", *(f"&Rss_{f}" for f in fields.split())]]
    return f"{site}.talent-soft.com?" + ";".join(feeds)


COMPANIES = [   # nom, outil de recrutement, identifiant public : elles recrutent toutes en France
    ("Airbus", "wd", "ag.wd3/Airbus"), ("Renault Group", "wd", "alliancewd.wd3/renault-group-careers"), ("Valeo", "wd", "valeo.wd3/valeo_jobs"),
    ("Air Liquide", "wd", "airliquidehr.wd3/AirLiquideExternalCareer"), ("Sanofi", "wd", "sanofi.wd3/SanofiCareers"),
    ("Amadeus", "wd", "amadeus.wd502/jobs"), ("Michelin", "wd", "michelinhr.wd3/Michelin"), ("HP", "wd", "hp.wd5/ExternalCareerSite"),
    ("Alstom", "sf", "jobsearch.alstom.com"), ("Atos", "sf", "jobs.atos.net"), ("Arkema", "sf", "jobs.arkema.com"),
    ("CEA", "ts", "www.emploi.cea.fr?Rss_Contract=1292;Rss_Contract=579&Rss_Profile=1898;Rss_Contract=579&Rss_Profile=1909;"
                  "Rss_Contract=579&Rss_Profile=1908;Rss_Contract=579"),
    ("Matmut", "ts", "recrutement.matmut.fr?Rss_Contract=4536;Rss_Contract=4542"), ("MAIF", "ts", "recrutement.maif.fr?Rss_Contract=3599;Rss_Contract=3434"),
    ("EDF", "ts", talentsoft_key("edf-recrute", "34948 34952", "Specialisation=35015 Specialisation=35001 Specialisation=35002 Specialisation=35024")),
    ("Enedis", "ts", talentsoft_key("enedis-recrute", "34948 34952", "JobFamily=35124")),
    ("Framatome", "ts", talentsoft_key("framatome-career", "13109", "JobFamily=12969", "79")),
    ("Orange", "ts", talentsoft_key("orange-career", "4653 4655", "JobFamily=4417 JobFamily=4418")),
    ("Air France", "ts", talentsoft_key("airfrance-recrute", "3441 3442", "JobFamily=3387 JobFamily=3377")),
    ("Groupe ADP", "ts", talentsoft_key("groupeadp-recrute", "10417 10418", "JobFamily=11933")),
    ("Sagemcom", "ts", talentsoft_key("sagemcom-career", "3667 3663", "JobFamily=3410")),
    ("Geodis", "ts", talentsoft_key("geodis-recrute", "20982", "Profile=20886", "12880")),
    ("Fnac Darty", "ts", talentsoft_key("fnacdarty-recrute", "2094 2097", "JobFamily=2678")),
    ("Groupama", "ts", talentsoft_key("groupama-recrute", "657 656", "JobFamily=339")),
    ("Macif", "ts", talentsoft_key("macif-career", "7291 7288", "JobFamily=7635")),
    ("MGEN", "ts", talentsoft_key("mgen-career", "11628 11627", "JobFamily=6947 JobFamily=13338 JobFamily=13339")),
    ("AP-HP", "ts", talentsoft_key("aphp-career", "3521 3524", "JobFamily=4393")),
    ("ASNR", "ts", talentsoft_key("asnr-career", "3543 3479", "JobFamily=3590 JobFamily=3599 JobFamily=3600")),
    ("CSTB", "ts", talentsoft_key("cstb-recrute", "1292 579")), ("BRGM", "ts", talentsoft_key("brgm-recrute", "1314 561", "JobFamily=1457 JobFamily=1377")),
    ("Lynred", "ts", talentsoft_key("lynred-career", "3425 2758 2760")),
    ("Thales", "wd", "thales.wd3/Careers"), ("Criteo", "wd", "criteo.wd3/Criteo_Career_Site"), ("Chanel", "wd", "cc.wd3/ChanelCareers"),
    ("Pernod Ricard", "wd", "pernodricard.wd3/pernod-ricard"), ("Salesforce", "wd", "salesforce.wd12/External_Career_Site"),
    ("EssilorLuxottica", "sf", "careers.essilorluxottica.com"), ("OPmobility", "sf", "careers.opmobility.com"),
    ("Niji", "tt", "niji"), ("SiPearl", "tt", "sipearl"), ("Symbio", "tt", "symbio"), ("HarfangLab", "tt", "harfanglab"), ("Pasqal", "tt", "pasqal"),
    ("Aqemia", "tt", "aqemia"), ("Prophesee", "tt", "prophesee"), ("Consort Group", "tt", "consortgroup"), ("Softway Medical", "tt", "softwaymedical"),
    ("Botify", "tt", "botify"), ("Payplug", "tt", "payplug"), ("Ringover", "tt", "ringover"), ("Meilisearch", "tt", "meilisearch"),
    ("Netatmo", "sr", "Netatmo"), ("Akuo", "sr", "Akuo"), ("Alter Solutions", "sr", "AlterSolutions"), ("Meilleurtaux", "sr", "Meilleurtaux"),
    ("Decathlon Technology", "gh", "decathlontechnology"), ("Anthropic", "gh", "anthropic"),
    ("Outsight", "lever", "outsight"), ("Alice & Bob", "lever", "alice-bob"), ("Loft Orbital", "lever", "loftorbital"), ("Equativ", "lever", "equativ"),
    ("Scaleway", "lever", "scaleway"), ("Ekimetrics", "lever", "ekimetrics"), ("Younited", "lever", "younited"), ("Vestiaire Collective", "lever", "vestiairecollective"),
    ("Doctolib", "ashby", "doctolib"), ("The Exploration Company", "ashby", "the-exploration-company"), ("Helsing", "ashby", "helsing"),
    ("Yubo", "ashby", "yubo"), ("Comand AI", "ashby", "comand-ai"), ("SeLoger", "ashby", "seloger"),
    ("Almond", "tt", "almond"), ("GitGuardian", "tt", "gitguardian"), ("Stormshield", "tt", "stormshield"), ("Wallix", "tt", "wallix"),
    ("Yousign", "tt", "yousign"), ("Deezer", "tt", "deezer"), ("PayFit", "tt", "payfit"), ("Converteo", "tt", "converteo"),
    ("Adeo", "tt", "adeo"), ("Exotrail", "tt", "exotrail"), ("Ornikar", "tt", "ornikar"), ("Skello", "tt", "skello"),
    ("Akeneo", "tt", "akeneo"), ("Shine", "tt", "shine"), ("Esker", "tt", "esker"), ("Leocare", "tt", "leocare"),
    ("Implicity", "tt", "implicity"), ("Vidal", "tt", "vidal"), ("Batch", "tt", "batch"),
    ("Sopra Steria", "sr", "SopraSteria1"), ("Bosch", "sr", "BoschGroup"), ("Alten", "sr", "Alten"), ("Inetum", "sr", "Inetum2"),
    ("Devoteam", "sr", "Devoteam"), ("Talan", "sr", "Talan"), ("Scalian", "sr", "Scalian"), ("Assystem", "sr", "Assystem"),
    ("Artelia", "sr", "Artelia"), ("Octo Technology", "sr", "OCTOTechnology"), ("Advens", "sr", "Advens"), ("Meritis", "sr", "Meritis"),
    ("Nexton", "sr", "Nexton"), ("Septeo", "sr", "Septeo"), ("Forvis Mazars", "sr", "Mazars"), ("Veolia", "sr", "Veolia"),
    ("Socotec", "sr", "Socotec"), ("Eurofins", "sr", "Eurofins"), ("SGS", "sr", "SGS"), ("Sogetrel", "sr", "Sogetrel"),
    ("Kiabi", "sr", "Kiabi"), ("Boulanger", "sr", "Boulanger"), ("Accor", "sr", "AccorHotel"), ("Lesaffre", "sr", "Lesaffre"),
    ("Believe", "sr", "Believe"), ("InPost", "sr", "InPost"), ("Ayming", "sr", "Ayming"), ("Segula Technologies", "sr", "SEGULATechnologies"),
    ("Datadog", "gh", "datadog"), ("Dataiku", "gh", "dataiku"), ("Algolia", "gh", "algolia"), ("Shift Technology", "gh", "shifttechnology"),
    ("Artefact", "gh", "artefact"), ("Dashlane", "gh", "dashlane"), ("Valtech", "gh", "valtech"), ("Ivalua", "gh", "ivalua"),
    ("Celonis", "gh", "celonis"), ("Databricks", "gh", "databricks"), ("Mirakl", "gh", "mirakl"), ("Stripe", "gh", "stripe"),
    ("GitLab", "gh", "gitlab"), ("Elastic", "gh", "elastic"), ("MongoDB", "gh", "mongodb"), ("SumUp", "gh", "sumup"),
    ("Theodo", "lever", "theodo"), ("Ippon Technologies", "lever", "ippon"), ("SFEIR", "lever", "sfeir"), ("Pigment", "lever", "pigment"),
    ("Doctrine", "lever", "doctrine"), ("Brevo", "lever", "brevo"), ("Palantir", "lever", "palantir"), ("Swile", "lever", "swile"),
    ("Veepee", "lever", "veepee"), ("Malt", "lever", "malt"), ("360Learning", "lever", "360learning"), ("BlaBlaCar", "lever", "blablacar"),
    ("Agicap", "lever", "agicap"), ("LumApps", "lever", "lumapps"), ("Contentsquare", "lever", "contentsquare"), ("Heetch", "lever", "heetch"),
    ("Verkor", "lever", "verkor"), ("Gojob", "lever", "gojob"), ("Alma", "ashby", "alma"), ("Alan", "ashby", "alan"),
    ("Pennylane", "ashby", "pennylane"), ("Qonto", "ashby", "qonto"), ("Back Market", "ashby", "backmarket"), ("Dust", "ashby", "dust"),
    ("H Company", "ashby", "hcompany"), ("Nabla", "ashby", "nabla"), ("Ledger", "ashby", "ledger"), ("Filigran", "ashby", "filigran"),
    ("Photoroom", "ashby", "photoroom"), ("Sorare", "ashby", "sorare"), ("Lifen", "ashby", "lifen"), ("Gorgias", "ashby", "gorgias"),
    ("Finary", "ashby", "finary"), ("Owkin", "ashby", "owkin"), ("Akur8", "ashby", "akur8"), ("Amo", "ashby", "amo"),
    ("Linkup", "ashby", "linkup"), ("Hexa", "ashby", "hexa"), ("OpenAI", "ashby", "openai"), ("Cohere", "ashby", "cohere"),
    ("ElevenLabs", "ashby", "elevenlabs")]


class TechCompanies(CareerPages):
    """Alternances (et stages, si demandes) des employeurs tech. Le reste (CDI...) n'est pas garde en memoire."""
    id, label, scope = "companies", "Entreprises", "fr"
    boards = sorted(COMPANIES, key=lambda s: ("ts", "wd", "sf", "tt", "ashby", "lever", "gh", "sr").index(s[1]))   # les plus longues d'abord
    note = "Pages carrières de " + "Airbus, Thales, Orange, EDF, Renault Group, Air France" + f"… ({len(COMPANIES)} entreprises)"
    TTL, SR_COUNTRY = 6 * 3600, "fr"
    WAIT = 6               # secondes : on n'attend pas la fin du premier chargement
    loaders = ThreadPoolExecutor(max_workers=20, thread_name_prefix="entreprises")

    def covers(self, p):
        return p["scope"] == "fr"          # les studios de jeu video ont leur propre source

    # certains employeurs cochent "stage" sur des postes confirmes : le titre fait foi
    CONFIRMED = re.compile(r"\b(senior|lead|confirme\S*|experimente\S*|principal|staff|manager|directeur|directrice|head of)\b")

    def keep(self, r):
        t = fold(r["title"])
        if self.CONFIRMED.search(t) and not (ALT_RX.search(t) or STAGE_RX.search(t)):
            return False
        years = re.findall(r"\b20\d\d\b", r["title"])
        if years and int(max(years)) < datetime.now().year:      # "Alternance - Septembre 2023", jamais retiree du site
            return False
        r["tech"] = "fr" in r["codes"] and is_42(r["title"]) and (r["alt"] or r["stage"]) and not r["spont"]
        return r["tech"]

    def search(self, p):
        end = time.time() + self.WAIT
        for s in self.boards:
            if (self._boards.get(s[2]) or (0,))[0] < time.time():
                self._load(s)
        while time.time() < end and any(s[2] not in self._boards for s in self.boards):
            time.sleep(0.1)
        recs = [r for s in self.boards for r in (self._boards.get(s[2]) or (0, []))[1]]
        if not recs and len(self._errors) >= len(self.boards) / 2:
            raise ApiError("Pages carrières injoignables. Vérifie ta connexion internet.")
        items = [r for r in recs if (r["alt"] or p.get("stages")) and keep(r["title"], r["body"], p)]
        return dict(board_page(near(items, p), p, True, ""), loading=any(s[2] not in self._boards for s in self.boards))


# --------------------------------------------------------------------------- AFJV

class AFJV(Source):
    """Flux RSS public du site d'emploi de l'AFJV (Agence francaise pour le jeu video), lu comme dans un lecteur RSS :
    titre, studio, lieu, contrat et lien vers l'annonce complete sur le site de l'AFJV.
    Usage personnel uniquement : l'AFJV interdit toute reutilisation de ses contenus sans autorisation, notamment sur un
    autre site (https://afjv.com/a_propos.php). En ligne, la source est donc coupee ; avec leur accord : LIOTLEC_AFJV=1 dans .env."""
    id, label, scope, home = "afjv", "AFJV", "game", "https://emploi.afjv.com"
    note = "Le site d'emploi du jeu vidéo : studios français et belges"
    URL = "https://emploi.afjv.com/rss.xml"
    CONTRACTS = {"cdi", "cdd", "stage", "alternance", "freelance", "interim"}
    TECH = {"programmation", "technique", "test / qa"}   # rubriques AFJV correspondant aux metiers 42

    def enabled(self):
        return not env("LIOTLEC_ONLINE") or env("LIOTLEC_AFJV") == "1"

    def could_cover(self, p):
        return self.enabled() and self.covers(p)        # il n'y a pas de cle a ajouter

    def warm(self):
        if self.enabled():
            _LOAD_POOL.submit(http_text, self.URL, ttl=3600, name="AFJV")

    def records(self):
        text = http_text(self.URL, ttl=3600, name="AFJV")
        out = []
        for it in rss_items(text, "AFJV"):
            title, desc = it.findtext("title") or "", it.findtext("description") or ""
            cats = [c.text or "" for c in it.findall("category")]
            raw = next((c for c in cats if fold(c) in self.CONTRACTS), "")
            field = next((c for c in cats if fold(c) not in self.CONTRACTS and not countries_in(c)), "")
            m = re.search(r"Poste basé à\s*(.*?)\s*(?:\(([^()]*)\))?\s*$", desc)
            city, where = (re.sub(r"\s*\([^)]*\)", "", m.group(1)).strip(), m.group(2) or "") if m else ("", "")
            remote = where == "00" or fold(city) in ("remote", "teletravail")
            codes = countries_in(where) or countries_in(*cats)
            dep = where if re.fullmatch(r"\d{2,3}|2[AB]", where) and where != "00" else ""
            company = desc.split(" recrute", 1)[0].strip() if " recrute" in desc else ""
            link = it.findtext("link") or ""
            out.append(game_record(
                id=f"afjv-{link.rstrip('/').rsplit('/', 1)[-1]}", title=title, company=company or "Studio non communiqué",
                date=rss_date(it), raw=raw, dept=field, codes=codes, url=link, via="AFJV", dep=dep,
                tech=fold(field) in self.TECH or bool(re.search(r"technical artist|tech art|artiste technique", fold(title))),
                city_fr=city if codes == {"fr"} and not remote else "",
                place="Télétravail" if remote else f"{city} ({dep})" if dep else ", ".join(x for x in (city, where) if x),
                desc=f"{desc}\n\nContrat : {raw or 'non précisé'}. Domaine : {field or 'non précisé'}.\n"
                     f"Missions, profil recherché et candidature : sur l'annonce complète, chez l'AFJV."))
        return out

    def search(self, p):
        return game_results(self.records(), p)


# Ordre = priorite pour le dedoublonnage (la 1re source qui a l'offre la garde).
SOURCES = [FranceTravail(), LaBonneAlternance(), TechCompanies(), Adzuna("fr"), Jooble("fr"),
           Adzuna("intl"), Jooble("intl"), Arbeitnow(), Himalayas(), Remotive(), Jobicy(), GameStudios(), AFJV()]
