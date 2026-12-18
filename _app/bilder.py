"""Bilder für Items, Gems, Skills und Klassen: einmal holen, lokal behalten.

Quellen: poe2db.tw (Items und Skill-Symbole, über ein Verzeichnis „Name → Bild“ aus wenigen Übersichtsseiten) und
poe2wiki.net (Gems, Porträts und alles, was dort fehlt). Die Bilder gehören Grinding Gear Games und werden nicht mit
der App ausgeliefert: Jede Installation lädt sie selbst, jedes Bild nur einmal.

Namen: „Lesser Storm Rune“ = Inventarbild, „Entangle|skill“ = eckiges Skill-Symbol, „Oracle|portrait“ = Porträt.
"""
from __future__ import annotations

import html
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import uebersetzung

DIR = Path(__file__).resolve().parent / "icons"
UA = {"User-Agent": "PoE2-Armory-local/1.0 (private tool)"}
WIKI_API = "https://www.poe2wiki.net/w/api.php"
POE2DB = "https://poe2db.tw/us/"
CDN = "https://cdn.poe2db.tw/image/"
ZEIT = "%Y-%m-%d %H:%M:%S"
NEU_SUCHEN_TAGE = 14   # nicht gefundene Bilder werden nach so vielen Tagen erneut gesucht
PAUSE_S = 0.5          # zwischen zwei Übersichtsseiten
WIKI_PAKET = 50        # so viele Titel nimmt das Wiki in einer Anfrage
PORTRAIT_PX = 200
# Übersichtsseiten zusätzlich zu den Seiten, die die Spieldaten ohnehin laden (Basen und Uniques je Item-Art)
UEBERSICHTEN = ("Stackable_Currency", "Augment", "Omen", "Essence", "Skill_Gems", "Unique_item", "Waystones", "Map_Fragments",
                "Tablet", "Incubators", "Splinter", "Vault_Keys", "Catalysts", "Liquid_Emotions", "Jewels", "Quest")

_INDEX_SPERRE = threading.RLock()      # schützt nur den Index, nie während eines Downloads gehalten
_NETZ = threading.BoundedSemaphore(4)  # höchstens vier Downloads gleichzeitig, Anzeige und Vorladen zusammen
_WIKI = threading.Lock()               # Suchanfragen ans Wiki einzeln
_LAUFEND: dict[str, threading.Lock] = {}
_index: dict | None = None
_gespeichert = 0.0
_verzeichnis: dict | None = None


def _jetzt() -> str:
    return datetime.now().strftime(ZEIT)


def _lies(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _schreib(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".neu")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


# --- Index: was schon da ist -------------------------------------------------------------------------

def index() -> dict:
    global _index
    with _INDEX_SPERRE:
        if _index is None:
            _index = _lies(DIR / "index.json", {})
        return _index


def speichern() -> None:
    global _gespeichert
    with _INDEX_SPERRE:
        _schreib(DIR / "index.json", index())
        _gespeichert = time.monotonic()


def _merken(name: str, datei: str | None, quelle: str | None, sofort: bool = True) -> None:
    with _INDEX_SPERRE:
        index()[name] = {"datei": datei, "zeit": _jetzt(), "v": 2, "quelle": quelle if datei else None}
        if sofort or time.monotonic() - _gespeichert > 2:
            speichern()


def vorhanden(name: str) -> Path | None:
    with _INDEX_SPERRE:
        e = index().get(name)
    p = DIR / e["datei"] if e and e.get("datei") else None
    return p if p and p.is_file() else None


def _gibt_es_nicht(name: str) -> bool:
    """Schon vergeblich gesucht, und das ist noch nicht zu lange her."""
    with _INDEX_SPERRE:
        e = index().get(name)
    try:
        return bool(e) and not e.get("datei") and e.get("v") == 2 and \
            datetime.strptime(e["zeit"], ZEIT) > datetime.now() - timedelta(days=NEU_SUCHEN_TAGE)
    except (KeyError, ValueError):
        return False


# --- Verzeichnis: Name → Bildadresse --------------------------------------------------------------------

def norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def seite_auswerten(text: str) -> dict:
    """Alle Bilder einer poe2db-Seite mit ihrem Namen: {"items": {…}, "skills": {…}}.

    Gems fehlen absichtlich: poe2db zeigt sie nur als runde Scheibe, das Wiki wie im Spiel."""
    items, skills = {}, {}
    for ziel, pfad in re.findall(r'<a [^>]*href="([^"]+)"[^>]*>\s*<img[^>]+src="https://cdn\.poe2db\.tw/image/([\w/\-]+\.(?:webp|png))"', text):
        n = norm(urllib.parse.unquote(html.unescape(ziel.split("/")[-1])))
        klein = pfad.lower()
        if not n:
            continue
        if klein.startswith("art/2ditems/"):
            items.setdefault(n, pfad)
        elif klein.startswith("art/2dart/skillicons/") and "/support/" not in klein and "/passives/" not in klein:
            if n not in skills or ("/4k/" in klein and "/4k/" not in skills[n]):  # die große Fassung ist schärfer
                skills[n] = pfad
    return {"items": items, "skills": skills}


def verzeichnis() -> dict:
    global _verzeichnis
    if _verzeichnis is None:
        _verzeichnis = _lies(DIR / "verzeichnis.json", {"items": {}, "skills": {}})
    return _verzeichnis


def verzeichnis_ergaenzen(auswertungen: list[dict]) -> None:
    """Nimmt Ergebnisse von seite_auswerten() auf und speichert das Verzeichnis."""
    global _verzeichnis
    v = verzeichnis()
    neu = {"zeit": _jetzt(), "items": dict(v["items"]), "skills": dict(v["skills"])}
    for a in auswertungen:
        for art in ("items", "skills"):
            neu[art].update(a[art])
    _schreib(DIR / "verzeichnis.json", neu)
    _verzeichnis = neu


def verzeichnis_laden(fortschritt=lambda i, n: None) -> list[str]:
    """Übersichtsseiten nacheinander holen. Gibt nicht lesbare Seiten zurück, der Rest gilt trotzdem."""
    gefunden, fehler = [], []
    for i, s in enumerate(UEBERSICHTEN, 1):
        fortschritt(i, len(UEBERSICHTEN))
        time.sleep(PAUSE_S)
        try:
            gefunden.append(seite_auswerten(_text(POE2DB + s)))
        except (OSError, ValueError) as e:
            fehler.append(f"{s}: {e}")
    if gefunden:
        verzeichnis_ergaenzen(gefunden)
    return fehler


# --- Holen --------------------------------------------------------------------------------------------

def _hol(url: str, timeout: int = 20) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read(8_000_000)


def _text(url: str) -> str:
    return _hol(url, 45).decode("utf-8", "replace")


def _herunterladen(url: str, datei: str) -> str:
    if not url.startswith((CDN, "https://www.poe2wiki.net/")):
        raise ValueError(f"unerwartete Bildadresse {url[:80]}")
    with _NETZ:
        roh = _hol(url)
    if not (roh[:8] == b"\x89PNG\r\n\x1a\n" or (roh[:4] == b"RIFF" and roh[8:12] == b"WEBP")):
        raise ValueError("kein Bild erhalten")
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = DIR / f"{datei}.{threading.get_ident()}.tmp"
    tmp.write_bytes(roh)
    tmp.replace(DIR / datei)
    return datei


def _aus_verzeichnis(name: str) -> str | None:
    """Bildpfad laut Verzeichnis."""
    v = verzeichnis()
    if name.endswith("|skill"):
        return v["skills"].get(norm(name[:-6]))
    return None if "|" in name else v["items"].get(norm(name))


def _cdn_datei(pfad: str) -> str:
    return "p2_" + re.sub(r"(?i)^art/2d(items|art)/", "", pfad).replace("/", "_")


_ROEMISCH = re.compile(r"\s+(?:I|II|III|IV|V)$")


def _titel(name: str) -> list[str]:
    """Dateititel im Wiki in Vorrang-Reihenfolge. Support-Stufen haben oft nur ein Bild für Stufe I („Zenith II“ →
    „Zenith I“), manche Namen sind doppelt belegt („Shock“ → „Shock (support gem)“)."""
    name, _, art = name.partition("|")
    if art == "portrait":
        return [f"File:{n} portrait.png" for n in dict.fromkeys((name, name.replace(" at ", "-at-")))]  # „Master-at-Arms“
    b = _ROEMISCH.sub("", name)
    namen = [name, f"{b} I", b, f"{name} (support gem)", f"{b} (support gem)", f"{name} (skill gem)"]
    return [f"File:{n} {'skill' if art == 'skill' else 'inventory'} icon.png" for n in dict.fromkeys(namen)]


def wiki_adressen(namen: list[str]) -> dict[str, str]:
    """Bildadressen für viele Namen, bis zu 50 Titel je Anfrage. Erst der Haupttitel, dann für den Rest die Varianten."""
    out: dict[str, str] = {}

    def fragen(paare: list[tuple[str, str]], breite: int | None) -> None:
        for i in range(0, len(paare), WIKI_PAKET):
            teil = paare[i:i + WIKI_PAKET]
            q = {"action": "query", "titles": "|".join(dict.fromkeys(t for _, t in teil)), "prop": "imageinfo", "iiprop": "url",
                 "format": "json", "formatversion": "2"}
            if breite:
                q["iiurlwidth"] = str(breite)
            with _WIKI:
                antwort = json.loads(_hol(f"{WIKI_API}?{urllib.parse.urlencode(q)}"))["query"]
            um = {x["from"]: x["to"] for x in antwort.get("normalized", [])}
            url = {p["title"]: p["imageinfo"][0].get("thumburl") or p["imageinfo"][0]["url"]
                   for p in antwort.get("pages", []) if p.get("imageinfo")}
            for n, t in teil:  # Reihenfolge = Vorrang
                if n not in out and url.get(um.get(t, t)):
                    out[n] = url[um.get(t, t)]

    for breite, gruppe in ((PORTRAIT_PX, [n for n in namen if n.endswith("|portrait")]),
                           (None, [n for n in namen if not n.endswith("|portrait")])):
        fragen([(n, _titel(n)[0]) for n in gruppe], breite)
        fragen([(n, t) for n in gruppe if n not in out for t in _titel(n)[1:]], breite)
    return out


def _wiki_datei(name: str, url: str) -> str:
    """Dateiname fürs lokale Bild; Thumbnails heißen „200px-X.png“."""
    d = re.sub(r"^\d+px-", "", urllib.parse.unquote(urllib.parse.urlsplit(url).path.rsplit("/", 1)[1]))
    return d if re.fullmatch(r"[\w\-. '()&,!]+\.(?:png|webp)", d) else "w_" + norm(name) + ".png"


def _poe2db_einzeln(name: str) -> str | None:
    """Letzter Versuch: die eigene Seite des Namens bei poe2db (Hauptbild, bei Skills das erste Skill-Symbol)."""
    if name.endswith("|portrait"):
        return None
    skill = name.endswith("|skill")
    n = name[:-6] if skill else name
    try:
        t = _text(POE2DB + urllib.parse.quote(n.replace("'", "").replace(" ", "_"), safe="_()"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    m = re.search(r'src="https://cdn\.poe2db\.tw/image/(Art/2DArt/SkillIcons/(?!Support/)[\w/\-]+\.(?:webp|png))"', t) if skill else \
        re.search(r'<meta property="og:image" content="https://cdn\.poe2db\.tw/image/([\w/\-]+\.(?:webp|png))"', t)
    return m.group(1) if m else None


def holen(name: str) -> Path | None:
    """Ein Bild besorgen: lokal, Verzeichnis, Wiki, Einzelseite. None = gibt es nicht. Netzfehler werden nicht gemerkt."""
    with _INDEX_SPERRE:
        sperre = _LAUFEND.setdefault(name, threading.Lock())
    with sperre:  # dasselbe Bild nie zweimal gleichzeitig
        p = vorhanden(name)
        if p or _gibt_es_nicht(name):
            return p
        pfad = _aus_verzeichnis(name)
        if pfad:
            try:
                _merken(name, _herunterladen(CDN + pfad, _cdn_datei(pfad)), "poe2db")
                return vorhanden(name)
            except (urllib.error.HTTPError, ValueError):
                pass  # Verzeichnis veraltet: normale Suche
        url = wiki_adressen([name]).get(name)
        if url:
            _merken(name, _herunterladen(url, _wiki_datei(name, url)), "wiki")
            return vorhanden(name)
        pfad = _poe2db_einzeln(name)
        _merken(name, _herunterladen(CDN + pfad, _cdn_datei(pfad)) if pfad else None, "poe2db")
        return vorhanden(name)


def pfad(namen: list[str]) -> Path | None:
    """Namen in Vorrang-Reihenfolge: der erste, für den es ein Bild gibt, gewinnt."""
    for n in namen:
        p = vorhanden(n)
        if p:
            return p
    for n in namen[:3]:
        try:
            p = holen(n)
        except (OSError, ValueError, KeyError) as e:  # offline, überlastet …: später erneut
            uebersetzung.melden(f"Bild für {n} nicht geladen: {e}")
            return None
        if p:
            return p
    return None


# --- Vorladen -------------------------------------------------------------------------------------------

def fehlende(namen: list[str]) -> list[str]:
    return [n for n in dict.fromkeys(namen) if n and not vorhanden(n) and not _gibt_es_nicht(n)]


def vorladen(namen: list[str], fortschritt=lambda i, n: None) -> dict:
    """Holt alle fehlenden Bilder in der gegebenen Reihenfolge, drei gleichzeitig. Was nicht klappt, kommt später wieder dran."""
    offen = fehlende(namen)
    erg = {"gesamt": len(offen), "geladen": 0, "fehlt": 0, "fehler": 0}
    fertig = 0
    zaehler = threading.Lock()

    def einer(n: str, url: str, datei: str, quelle: str) -> None:
        nonlocal fertig
        ok = True
        try:
            if not vorhanden(n):
                _merken(n, _herunterladen(url, datei), quelle, sofort=False)
        except (OSError, ValueError):
            ok = False
        with zaehler:
            erg["geladen" if ok else "fehler"] += 1
            fertig += 1
            fortschritt(fertig, len(offen))

    if not offen:
        return erg
    fortschritt(0, len(offen))
    with ThreadPoolExecutor(3) as pool:
        for i in range(0, len(offen), WIKI_PAKET):  # paketweise, damit die Reihenfolge ungefähr gilt
            teil, jobs, suchen = offen[i:i + WIKI_PAKET], [], []
            for n in teil:
                p = _aus_verzeichnis(n)
                if p:
                    jobs.append((n, CDN + p, _cdn_datei(p), "poe2db"))
                else:
                    suchen.append(n)
            try:
                adressen = wiki_adressen(suchen) if suchen else {}
            except (OSError, ValueError, KeyError) as e:
                uebersetzung.melden(f"Bildersuche im Wiki übersprungen: {e}")
                adressen = None
            for n in suchen:
                if adressen and n in adressen:
                    jobs.append((n, adressen[n], _wiki_datei(n, adressen[n]), "wiki"))
                else:  # beim Anzeigen sucht holen() noch auf der Einzelseite, nur Porträts gibt es dort nie
                    if adressen is not None and n.endswith("|portrait"):
                        _merken(n, None, None, sofort=False)
                    with zaehler:
                        erg["fehlt" if adressen is not None else "fehler"] += 1
                        fertig += 1
            list(pool.map(lambda j: einer(*j), jobs))
    fortschritt(len(offen), len(offen))
    speichern()
    return erg
