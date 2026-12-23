"""
liotlec alternative - score "fait pour toi" : compare une offre au profil et a la recherche enregistree du compte.

Pas d'IA : quatre criteres simples, toujours expliques a l'ecran.
- competences (45) : technos citees par l'annonce et presentes dans le profil ;
- metier (20), lieu (20) : ceux de "Ma recherche", ignores s'ils n'y sont pas remplis ;
- contrat (20) : une alternance passe avant un stage.
La liste des technos est dans public/technos.js : le message de candidature (mail.js) utilise la meme.
"""

import json
import re
from pathlib import Path

from sources import DOMAINS, fold, haversine, is_42

WEIGHTS = {"skills": 45, "job": 20, "place": 20, "contract": 20}
NEUTRAL = 0.35          # annonce sans techno : ni bon ni mauvais signe

_AROUND = r"(?<![^\W_])(?:{})(?![^\W_]|[+#])"
_LETTER = r"(?<![^\W_])(?<![.&'’\-])"
# noms d'une ou deux lettres : on ecarte "C'est", "R&D", "16 Go", "Go to market" (memes regles que mail.js)
TINY = {
    "C": re.compile(_LETTER + r"C(?![^\W_]|[+#&'’.\-])"),
    "R": re.compile(_LETTER + r"R(?![^\W_]|[+#&'’.\-])"),
    "Go": re.compile(_LETTER + r"(?<!\d\s)(?:Golang|Go(?=\s*(?:[,;/)(\n]|$|(?:et|ou|and|or)\s)))"),
}


def _hints(expr):
    """Debut fixe de chaque ecriture ("mongo(?:db)?" -> "mongo") : si aucun n'est dans l'annonce, inutile d'aller plus loin."""
    out = []
    for alt in expr.split("|"):
        m = re.match(r"(?:\\?[\w#.+ ](?![?*]))+", alt)
        out.append(re.sub(r"\\(.)", r"\1", m.group(0)).lower() if m else "")
    return out


def _load():
    text = (Path(__file__).resolve().parent / "public" / "technos.js").read_text(encoding="utf-8")
    techs = []
    for name, *more in json.loads(text[text.index("= [") + 2:text.rindex("]") + 1]):
        expr, strict = (more + ["", ""])[:2]
        expr = expr or re.escape(name)
        flags = 0 if strict else re.I
        techs.append((name, re.compile(_AROUND.format(expr), flags), re.compile(f"(?:{expr}|{re.escape(name)})", re.I), _hints(expr)))
    return techs


TECHS = _load()


def skill_list(text):
    """"python, k8s ,C" -> [("Python", motif), ("Kubernetes", motif), ("C", motif)]"""
    out = {}
    for raw in re.split(r"[,;•|\n]+", str(text or "")):
        raw = re.sub(r"\.$", "", raw.strip())
        if not raw:
            continue
        known = next(((n, rx) for n, rx, whole, _ in TECHS if whole.fullmatch(raw)), None)
        tiny = next((k for k in TINY if k.lower() == raw.lower() or (k == "Go" and raw.lower() == "golang")), None)
        name, rx = known or ((tiny, TINY[tiny]) if tiny else (raw, re.compile(_AROUND.format(re.escape(raw)), re.I if len(raw) > 2 else 0)))
        out.setdefault(fold(name), (name, rx))
    return list(out.values())


_techs_of = {}


def ad_techs(o, text):
    """Technos citees par une annonce (gardees en memoire : elles ne dependent pas du compte)."""
    key = (o["id"], len(text))
    if key not in _techs_of:
        if len(_techs_of) > 20000:
            _techs_of.clear()
        low = text.lower()
        _techs_of[key] = [n for n, rx, _, hints in TECHS if any(h in low for h in hints) and rx.search(text)]
    return _techs_of[key]


def _few(items, n=6):
    return ", ".join(items[:n]) + (f" et {len(items) - n} de plus" if len(items) > n else "")


class Me:
    """Ce que le compte sait faire et cherche."""

    def __init__(self, profile, prefs):
        self.skills = skill_list((profile or {}).get("skills"))
        prefs = prefs or {}
        self.domain = prefs.get("domain") if prefs.get("domain") in DOMAINS else ""
        self.contrat = prefs.get("contrat") or "tous"
        self.loc = prefs.get("loc")
        self.radius = prefs.get("distance") if isinstance(prefs.get("distance"), int) else None
        self.key = json.dumps([[n for n, _ in self.skills], self.domain, self.contrat, self.loc, self.radius])

    # chaque critere : (note de 0 a 1, explication)
    def _skills(self, o):
        text = f"{o['title']}\n{o['description']}"
        both = [n for n, rx in self.skills if rx.search(text)]
        mine = {n for n, _ in self.skills}
        more = [n for n in ad_techs(o, text) if n not in mine]
        if not both and not more:
            say = "L'annonce ne cite aucune techno précise" if o["description"] else "Le texte de l'annonce n'est pas encore lu"
            return NEUTRAL, say, both, more
        value = len(both) / min(max(len(both) + len(more), 2), 5)
        if any(rx.search(o["title"]) for _, rx in self.skills):      # la techno principale du poste
            value += 0.25
        say = (f"{len(both)} de tes compétences : {_few(both)}" if len(both) > 1 else f"1 de tes compétences : {both[0]}" if both
               else "Aucune de tes compétences n'est citée")
        return min(1, value), say, both, more

    def _job(self, o):
        label = DOMAINS[self.domain]["label"]
        return (1, f"Ton métier : {label}") if is_42(o["title"], self.domain) else (0.2, f"Pas vraiment ton métier ({label})")

    def _place(self, o):
        remote = "teletravail" in fold(o["location"])
        km = haversine(self.loc["lat"], self.loc["lon"], o["lat"], o["lon"]) if o["lat"] and o["lon"] else None
        if km is None:
            return (0.8, "En télétravail") if remote else (0.4, "Lieu non précisé")
        radius, city = self.radius or 100, self.loc["nom"]
        value = 1 - 0.25 * km / radius if km <= radius else max(0, 0.6 - 0.2 * (km - radius) / radius)
        say = f"À {round(km)} km de {city}" if km >= 1 else f"À {city}"
        if self.radius and km > radius:
            say += ", hors de ton rayon"
        return (max(value, 0.8), say + ", télétravail possible") if remote else (value, say)

    def _contract(self, o):
        c = fold(o["contract"])
        pro, app = "profession" in c, "apprenti" in c
        if pro or app or "alternan" in c:
            if (self.contrat == "pro" and app and not pro) or (self.contrat == "apprentissage" and pro and not app):
                return 0.6, "Alternance, mais pas le contrat que tu cherches"
            if re.search(r"\b(?:stage|stagiaire|internship)\b", fold(o["title"])) and "alternan" not in fold(o["title"]):
                return 0.6, "Publiée en alternance, mais le titre parle d'un stage"
            return 1, "C'est une alternance"
        if "stage" in c:
            return (0.6 if self.contrat == "stage" else 0.3), "C'est un stage : demande si le poste peut se faire en alternance"
        return 0.3, "Ce n'est ni une alternance ni un stage"

    def score(self, o):
        """Score de 0 a 100 avec ses explications, ou None (profil sans competences, ou entreprise sans offre)."""
        if not self.skills or o["contract"] == "Candidature spontanée":
            return None
        value, say, both, more = self._skills(o)
        rows = [("skills", value, say)]
        if self.domain:
            rows.append(("job", *self._job(o)))
        if self.loc:
            rows.append(("place", *self._place(o)))
        rows.append(("contract", *self._contract(o)))
        total = sum(WEIGHTS[k] * v for k, v, _ in rows) / sum(WEIGHTS[k] for k, _, _ in rows)
        return {"score": round(100 * total), "more": more[:8],
                "why": [{"level": "good" if v >= 0.7 else "mid" if v >= NEUTRAL else "low", "text": t} for _, v, t in rows]}
