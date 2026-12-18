# -*- coding: utf-8 -*-
"""PoE 2 Armory: lokale Web-App, lauscht nur auf 127.0.0.1.

Start: "Armory starten.cmd" im Ordner "Path of Exile 2". Das Konsolenfenster offen lassen,
Schließen beendet die App. Daten bleiben in den Textdateien des Charakter-Ordners, damit
sie auch im Chat mit Claude weiter funktionieren.
"""
from __future__ import annotations

import argparse
import base64
import ctypes
import ctypes.wintypes as wt
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import baum
import bilder
import charaktere
import endgame
import kampagne
import ki
import poeitem
import spieldaten
import uebersetzung

APP_DIR = Path(__file__).resolve().parent
STATIC = APP_DIR / "static"
LOCK = threading.RLock()
TOKEN = secrets.token_hex(16)
INSTANZ = secrets.token_hex(4)  # ändert sich bei jedem Start: Overlay und Seite merken so einen Neustart
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
STATUS = {"logger": False, "alter_logger": False, "lager_modus": False, "gem_modus": False, "gem_ziel": None,
          "letztes": None, "port": None, "gebiet": None, "hinweis": None}

SLOT_HEADERS = {
    "waffe": "weapon", "offhand": "offhand", "kopf": "helmet", "brust": "body", "amulett": "amulet",
    "ring1": "ring1", "ring2": "ring2", "hände": "gloves", "füße": "boots", "gürtel": "belt",
    "leben flask": "flask1", "mana flask": "flask2", "charm1": "charm1", "charm2": "charm2",
    "charm3": "charm3", "gold": "gold",
}
ARCHIV_ALT = "before the app"  # Unterordner im Archiv für Notizen aus der Zeit vor der App
HEADER_FOR_SLOT = {slot: kopf + ":" for kopf, slot in SLOT_HEADERS.items()}  # neue Blöcke mit der Überschrift, die der Leser kennt

C = None  # Pfade des Charakter-Ordners, siehe main()


class Pfade:
    def __init__(self, ordner: Path):
        self.dir = ordner.resolve()
        self.ausruestung = self.dir / "gear.txt"
        self.drops = self.dir / "drops.txt"
        self.verlauf = self.dir / "history.md"
        self.ziele = self.dir / "goals.json"
        self.patch_md = self.dir / "patch-status.md"
        self.patch_json = self.dir / "patch-status.json"
        self.wissen = self.dir / "knowledge.md"
        self.charakter = self.dir / "character.json"
        self.lager = self.dir / "stash.json"
        self.baum = self.dir / "passive-tree.json"
        self.aufbewahrt = self.dir / "kept.json"
        self.skills = self.dir / "skills.json"
        self.suchen = self.dir / "search-strings.json"
        self.guide_gems = self.dir / "guide-gems.json"
        self.guide = self.dir / "guide.txt"
        self.tode = self.dir / "deaths.json"
        self.maps = self.dir / "maps.json"
        self.endgame = self.dir / "endgame.json"
        self.guide_gear = self.dir / "guide-gear.json"
        self.ki = self.dir / "ai-history.md"
        self.archiv = self.dir / "archive"
        self.bilder = self.dir / "images"


# --- Dateien -------------------------------------------------------------------------------

def lies(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return ""


def schreib(p: Path, text: str) -> None:
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_bytes(text.encode("utf-8"))
    os.replace(tmp, p)


def lies_json(p: Path, default):
    try:
        return json.loads(lies(p)) if p.exists() else default
    except json.JSONDecodeError:
        return default


def schreib_json(p: Path, data) -> None:
    schreib(p, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def jetzt() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def archiv_datei() -> Path:
    C.archiv.mkdir(exist_ok=True)
    return C.archiv / f"{datetime.now():%Y-%m-%d}_app.txt"


def archiviere(eintraege: list[tuple[str, str]]) -> None:
    if not eintraege:
        return
    with open(archiv_datei(), "a", encoding="utf-8", newline="") as f:
        for kopf, text in eintraege:
            f.write(f"===== {kopf} =====\r\n{text.strip()}\r\n\r\n")


# --- drops.txt -------------------------------------------------------------------------------

_DROP_HDR = re.compile(r"^===== (.+?) =====[ \t]*\r?$", re.M)


def _kopf_teilen(kopf: str) -> tuple[str, str | None]:
    """'2026-12-17 00:15:48 · Händler: Servi' -> (Zeit, Händlername); Händler ohne Namen -> ''."""
    zeit, _, rest = kopf.strip().partition(" · ")
    return zeit, (rest.partition(": ")[2] if rest.startswith(tuple(uebersetzung.in_allen_sprachen("Händler"))) else None)


def drop_kopf(e: dict) -> str:
    h = e.get("haendler")
    return e["zeit"] + ("" if h is None else f" · {uebersetzung.wort('Händler')}" + (f": {h}" if h else ""))


def lies_drops() -> list[dict]:
    teile = _DROP_HDR.split(lies(C.drops))
    out = []
    for i in range(1, len(teile), 2):
        (zeit, haendler), text = _kopf_teilen(teile[i]), teile[i + 1].replace("\r\n", "\n").strip()
        if text:
            eid = hashlib.sha1(f"{zeit}\n{text}".encode()).hexdigest()[:12]
            out.append({"id": eid, "zeit": zeit, "text": text, "haendler": haendler})
    return out


def schreib_drops(eintraege: list[dict]) -> None:
    if not eintraege:
        C.drops.unlink(missing_ok=True)
        return
    schreib(C.drops, "".join(f"===== {drop_kopf(e)} =====\r\n{e['text'].replace(chr(10), chr(13) + chr(10))}\r\n\r\n"
                             for e in eintraege))


def neuer_drop(text: str) -> str | None:
    """Speichert ein kopiertes Item. Gibt den Händler zurück, wenn es laut Spiel-Log Händlerware ist."""
    # Die Zwischenablage liefert Windows-Zeilenenden; intern wird wie beim Lesen von drops.txt mit \n verglichen.
    e = {"zeit": jetzt(), "text": text.replace("\r\n", "\n").strip(), "haendler": None}
    item = poeitem.parse(e["text"])
    # Eine Preisnotiz heißt Markt-Angebot, kein NPC-Händler. Ein Craft-Ergebnis ist immer ein eigenes Item.
    if item and not re.search(r"(?m)^Note: ~(b/o|price) ", e["text"]) and not craft_herkunft(e, lies_ausruestung()[0]):
        e["haendler"] = haendler_erkennen(item, e["text"], e["zeit"])
    with LOCK, open(C.drops, "a", encoding="utf-8", newline="") as f:
        f.write(f"===== {drop_kopf(e)} =====\r\n{e['text'].replace(chr(10), chr(13) + chr(10))}\r\n\r\n")
    return e["haendler"]


# --- Spiel-Log (Client.txt): Ort und Händler ------------------------------------------------------
# Das Spiel schreibt Gebietswechsel und NPC-Sätze in logs\Client.txt. Nicht jeder Händler spricht beim Öffnen (Oswald
# schweigt meist). Jedes NPC-Fenster hinterlässt aber eine technische Zeile („Atlas input suspension …“), Truhe und
# Inventar nicht. Daraus, aus der Item-Art und aus dem Item-Level leitet haendler_erkennen() Händlerware und Namen ab.
# Gelesen wird nur lokal; an Claude gehen höchstens Händlername und Ort, nie Chat-Zeilen.

STAEDTE = {"Clearfell Encampment", "The Ardura Caravan", "Ziggurat Encampment", "Kingsmarch", "The Hideaway",
           "All That Remains", "The Ziggurat Refuge", "The Khari Bazaar", "The Refuge", "The Glade"}
# Händler in den Städten (laut poe2wiki „Vendor“). Einige reden auch in Quest-Gebieten, deshalb zählen sie nur in der Stadt.
STADT_HAENDLER = {"Renly", "Una", "Finn", "Shambrin", "Zarka", "Risu", "Oswald", "Servi", "Alva", "Dannig", "Rog", "Tujen",
                  "Cedrus", "Elwynian", "The Hooded One", "Tavakai", "Doryani", "Sekhema Asala", "Ange"}
# Händler außerhalb der Städte: Sie sprechen nur, wenn man sie anklickt.
FELD_HAENDLER = {"Torbik", "Gwendolyn Albright", "Sebastian Carroway", "Cauldron Keeper", "Servitor Marius", "Ruhaki"}
# Glücksspiel-Händler zeigen nur verdeckte Basen: Was man dort kopiert, ist schon gekauft und damit ein eigenes Item.
ZOCKER = {("Clearfell Encampment", "Finn"), ("The Ardura Caravan", "Risu"), ("Ziggurat Encampment", "Alva"),
          ("Kingsmarch", "Tujen"), ("The Hideaway", "The Hooded One"), ("All That Remains", "Sekhema Asala")}
# Stadt → (Waffen und Rüstung, Zauberwaffen/Schmuck/Flasks/Charms, höchstes Item-Level der Ware), laut poe2wiki „Vendor“
STADT_ANGEBOT = {
    "Clearfell Encampment": ("Renly", "Una", 15), "The Ardura Caravan": ("Shambrin", "Zarka", 32),
    "Ziggurat Encampment": ("Oswald", "Servi", 44), "Kingsmarch": ("Dannig", "Rog", 53),
    "The Hideaway": ("Cedrus", "Elwynian", 60), "All That Remains": ("Tavakai", "Doryani", 64),
    "The Ziggurat Refuge": ("Oswald", "Sebastian Carroway", 65)}
WARE_ZAUBER = {"Wands", "Staves", "Sceptres", "Foci", "Rings", "Amulets", "Belts", "Life Flasks", "Mana Flasks", "Charms"}
WARE_NIE = {"Jewels", "Augment", "Skill Gems", "Support Gems", "Omen"}  # verkauft kein Stadt-Händler
WARE_OFFEN = {"Quivers", "Stackable Currency", "Waystones", "Traps"}  # keinem der beiden sicher zuzuordnen
HAENDLER_FENSTER_S = 300  # Händler hat gesprochen und danach ging kein weiteres Fenster auf oder zu
SIGNAL_FENSTER_S = 20     # nur das Fenster-Signal: Ware wird erfahrungsgemäß nach 3 bis 13 s kopiert
ANKUNFT_S = 3             # beim Betreten eines Gebiets kommt das Signal auch ohne Händler
WARE_ILVL_ABSTAND = 12    # Händlerware liegt nahe am Charakterlevel, deutlich ältere Items sind eigene
SPIEL_LOG: Path | None = None
_LOG_ZEILE = re.compile(r"^(\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2}) \d+ \w+ \[(?:INFO|DEBUG) Client \d+\] (.*)$")
_SIGNAL_ZEILE = re.compile(r"^(\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2}) \d+ \w+ \[\w+ Client \d+\] Atlas input suspension ")
_LOG_CACHE: dict = {"key": None, "wert": None}
_KETTE: dict = {}  # zuletzt kopierte Händlerware in einem Rutsch: ort, art, sicher, letzte (datetime), eintraege


def finde_spiel_log() -> Path | None:
    kand = [Path(r"C:\Program Files (x86)\Steam\steamapps\common\Path of Exile 2\logs\Client.txt"),
            Path(r"C:\Program Files (x86)\Grinding Gear Games\Path of Exile 2\logs\Client.txt"),
            Path(r"C:\Program Files\Grinding Gear Games\Path of Exile 2\logs\Client.txt")]
    for lw in "CDEFGH":
        kand += [Path(f"{lw}:/SteamLibrary/steamapps/common/Path of Exile 2/logs/Client.txt"),
                 Path(f"{lw}:/Games/Path of Exile 2/logs/Client.txt")]
    vdf = Path(r"C:\Program Files (x86)\Steam\steamapps\libraryfolders.vdf")
    for m in re.finditer(r'"path"\s+"([^"]+)"', lies(vdf)):
        kand.append(Path(m.group(1).replace("\\\\", "\\")) / "steamapps/common/Path of Exile 2/logs/Client.txt")
    da = [k for k in kand if k.exists()]
    return max(da, key=lambda k: k.stat().st_mtime) if da else None


def ist_stadt(ort: str | None) -> bool:
    return bool(ort) and (ort in STAEDTE or "Hideout" in ort)


def spiel_log_zustand() -> dict:
    """Ort, letzter Händler-Satz und letztes Fenster-Signal im aktuellen Gebiet, aus dem Ende von Client.txt
    (zwischengespeichert)."""
    leer = {"ort": None, "haendler": None, "haendler_zeit": None, "signal_zeit": None}
    if not SPIEL_LOG:
        return leer
    try:
        st = SPIEL_LOG.stat()
    except OSError:
        return leer
    key = (st.st_size, st.st_mtime_ns)
    if _LOG_CACHE["key"] == key:
        return _LOG_CACHE["wert"]
    with open(SPIEL_LOG, "rb") as f:
        f.seek(max(0, st.st_size - 400_000))
        zeilen = f.read().decode("utf-8", "replace").splitlines()
    ort = haendler = haendler_zeit = ankunft = signal = None
    for z in zeilen:
        sg = _SIGNAL_ZEILE.match(z)
        if sg:
            if not ankunft or (_log_zeit(sg.group(1)) - _log_zeit(ankunft)).total_seconds() > ANKUNFT_S:
                signal = sg.group(1)
            continue
        m = _LOG_ZEILE.match(z)
        if not m or "[DEBUG " in z[:70]:  # DEBUG-Zeilen braucht nur der Map-Tracker
            continue
        zeit, msg = m.groups()
        sc = re.match(r"\[SCENE\] Set Source \[(.+)\]$", msg)
        if sc:
            name = sc.group(1)
            ankunft = zeit
            if name not in ("(null)", "(unknown)") and not re.fullmatch(r"Act \d+", name) and name != ort:
                ort, haendler, haendler_zeit, signal = name, None, None, None  # Gebiet gewechselt: Handelsfenster ist zu
            continue
        npc = re.match(r"([A-Z][\w' ,-]{1,40}): ", msg)
        if npc and (npc.group(1) in FELD_HAENDLER or (npc.group(1) in STADT_HAENDLER and ist_stadt(ort))):
            haendler, haendler_zeit = npc.group(1), zeit
    wert = {"ort": ort, "haendler": haendler, "haendler_zeit": haendler_zeit, "signal_zeit": signal}
    _LOG_CACHE.update(key=key, wert=wert)
    return wert


def _log_zeit(zeit: str) -> datetime:
    return datetime.strptime(zeit, "%Y/%m/%d %H:%M:%S")


def ware_art(klasse: str) -> str:
    """Wer verkauft diese Item-Art: 'waffen' (Waffen und Rüstung), 'zauber', 'offen' (unklar) oder 'nie'."""
    return ("zauber" if klasse in WARE_ZAUBER else "nie" if klasse in WARE_NIE or "Gem" in klasse
            else "offen" if klasse in WARE_OFFEN else "waffen")


def haendler_name(ort: str | None, klasse: str, sprecher: str | None) -> str:
    """Wer verkauft diese Ware hier? In Städten entscheidet die Item-Art, sonst der letzte Sprecher ('' = unbekannt)."""
    angebot, art = STADT_ANGEBOT.get(ort or ""), ware_art(klasse)
    if angebot and art in ("waffen", "zauber"):
        return angebot[0 if art == "waffen" else 1]
    return sprecher if sprecher and (ort, sprecher) not in ZOCKER else ""


def handelsfenster(jetzt_: datetime) -> str | None:
    """'sicher': ein Händler hat gesprochen und seitdem ging kein Fenster auf oder zu. 'signal': gerade eben ging ein
    NPC-Fenster auf oder zu, der Händler hat dabei nicht gesprochen. None: kein Handel."""
    z = spiel_log_zustand()
    if not z["ort"]:
        return None
    sprach = _log_zeit(z["haendler_zeit"]) if z["haendler"] else None
    signal = _log_zeit(z["signal_zeit"]) if z["signal_zeit"] else None
    spaeter = bool(signal and (not sprach or (signal - sprach).total_seconds() > ANKUNFT_S))
    if sprach and not spaeter:
        if (z["ort"], z["haendler"]) in ZOCKER:
            return None
        return "sicher" if -60 <= (jetzt_ - sprach).total_seconds() <= HAENDLER_FENSTER_S else None
    # Schweigende Händler gibt es nur in Städten mit bekanntem Angebot; anderswo muss vorher jemand gesprochen haben.
    if spaeter and (z["ort"] in STADT_ANGEBOT or sprach) and -60 <= (jetzt_ - signal).total_seconds() <= SIGNAL_FENSTER_S:
        return "signal"
    return None


def haendler_erkennen(item: dict, text: str, zeit: str) -> str | None:
    """Händlername zu einem gerade kopierten Item, '' = unbekannter Händler, None = eigenes Item."""
    z, dt = spiel_log_zustand(), datetime.strptime(zeit, _ZEIT)
    k = _KETTE
    neu_signal = bool(k and z["signal_zeit"] and _log_zeit(z["signal_zeit"]) > k["letzte"])
    laeuft = bool(k) and k["ort"] == z["ort"] and not neu_signal and (dt - k["letzte"]).total_seconds() <= SIGNAL_FENSTER_S
    fenster = handelsfenster(dt)
    if not fenster and not laeuft:
        k.clear()
        return None
    if eigenes_item(text):
        return None
    if laeuft and k.get("eigen"):
        if fenster != "sicher":
            k["letzte"] = dt  # derselbe Stapel eigener Items geht weiter
            return None
        laeuft = False  # inzwischen hat ein Händler gesprochen: neuer Stapel
    art, angebot = ware_art(item["klasse"]), STADT_ANGEBOT.get(z["ort"] or "")
    grenze = min(int(lies_char().get("level") or 0), angebot[2]) - WARE_ILVL_ABSTAND if angebot else 0
    passt = art != "nie" and not (item.get("ilvl") and item["ilvl"] < grenze)
    if passt and fenster == "sicher" and angebot and art != "offen":
        # Wer gerade gesprochen hat, hat das Fenster offen: Er verkauft nur seine eigene Art von Ware.
        passt = z["haendler"] not in angebot[:2] or haendler_name(z["ort"], item["klasse"], None) == z["haendler"]
    if passt and laeuft and art != "offen" and k["art"] not in ("offen", art):
        passt = not angebot
    if not passt:
        if fenster != "sicher" and not (laeuft and k["sicher"]):
            # Gemischter Stapel ohne Händler-Satz: Das sind eigene Items, kopiert kurz nach dem Schließen eines Fensters.
            if laeuft:
                kette_aufloesen()
            k.clear()
            k.update(ort=z["ort"], art="", eigen=True, sicher=False, letzte=dt, eintraege=[])
        return None
    if not laeuft:
        k.clear()
        k.update(ort=z["ort"], art=art, sicher=fenster == "sicher", eintraege=[])
    elif k["art"] == "offen":
        k["art"] = art
    k["letzte"] = dt
    k["eintraege"].append((zeit, text))
    return haendler_name(z["ort"], item["klasse"], z["haendler"])


def eigenes_item(text: str) -> bool:
    """Genau dieses Item trägst du oder hast es aufbewahrt."""
    gleich = text.strip()
    return any(it and it["text"].strip() == gleich for it in lies_ausruestung()[0].values()) or \
        any(str(a.get("text", "")).replace("\r\n", "\n").strip() == gleich for a in lies_aufbewahrt())


def kette_aufloesen() -> None:
    """Die gerade als Händlerware gemerkten Items sind doch eigene."""
    weg = set(_KETTE.get("eintraege", []))
    _KETTE.clear()
    with LOCK:
        alle = lies_drops()
        if any((e["zeit"], e["text"]) in weg for e in alle):
            for e in alle:
                if (e["zeit"], e["text"]) in weg:
                    e["haendler"] = None
            schreib_drops(alle)


def haendler_jetzt() -> str | None:
    """Händler für die Kopfzeile: der Sprecher bei offenem Fenster, sonst der Verkäufer der gerade kopierten Ware."""
    z, dt = spiel_log_zustand(), datetime.now()
    if handelsfenster(dt) == "sicher":
        return z["haendler"]
    k = _KETTE
    if k and k["ort"] == z["ort"] and (dt - k["letzte"]).total_seconds() <= SIGNAL_FENSTER_S and z["ort"] in STADT_ANGEBOT \
            and k["art"] in ("waffen", "zauber"):
        return STADT_ANGEBOT[z["ort"]][0 if k["art"] == "waffen" else 1]
    return None


# --- Spiel-Log mitlesen: Level-ups, Gebiet, Akt ------------------------------------------------------

_LEVEL_ZEILE = re.compile(r"^: (.+?) \((\w+)\) is now level (\d+)$")


def hinweis_setzen(art: str, titel: str, text: str) -> None:
    """Meldung fürs Overlay (kleines Fenster über dem Spiel) und die Oberfläche."""
    alt = STATUS.get("hinweis") or {}
    STATUS["hinweis"] = {"id": alt.get("id", 0) + 1, "art": art, "titel": titel, "text": text, "zeit": jetzt()}


def naechster_punkt() -> dict | None:
    """Nächster Passivpunkt laut Ziel-Baum (an den Ist-Baum angrenzend)."""
    try:
        if not (baum.DIR / "kompakt.json").exists():
            return None
        stand, char = baum.lies(C.baum), lies_char()
        info = baum.uebersicht(stand, char.get("klasse", ""), baum.aktiver_ziel_key(stand, int(char.get("akt") or 1)))
        if not info.get("naechste"):
            return None
        k = info["naechste"][0]
        n = baum.kompakt()["knoten"][k]
        return {"id": k, "name": n["n"], "wert": (n["s"] or [""])[0].split("\n")[0], "typ": n["t"]}
    except Exception:  # noqa: BLE001 - nur ein Hinweis
        return None


def level_erreicht(level: int, live: bool) -> None:
    with LOCK:
        char = lies_char()
        if level <= int(char.get("level") or 0):
            return
        char["level"] = level
        schreib_json(C.charakter, char)
    verlauf_eintrag(f"Level {level} erreicht (laut Spiel-Log)")
    if live:
        p = naechster_punkt()
        text = (f"Neuer Passivpunkt. Nächster laut Ziel: {p['name']}" + (f" ({p['wert']})" if p["wert"] else "")
                if p else "Neuer Passivpunkt: im Spiel verteilen (P), dann im Passivbaum eintragen.")
        hinweis_setzen("level", f"Level {level}", text + " · Händler haben neue Ware (Such-Strings: Overlay → Kampagne).")


def gebiet_betreten(gebiet: str, live: bool) -> None:
    STATUS["gebiet"] = gebiet
    char = lies_char()
    quests = char.get("quests", [])
    akt_alt = int(char.get("akt") or 1)
    m = re.fullmatch(r"Act (\d+)", gebiet)
    akt_neu = int(m.group(1)) if m else kampagne.STADT_AKT.get(gebiet)
    # Nur der nächste Akt: Das Log nennt den Charakter nicht, ein Ausflug mit einem anderen soll nichts verstellen
    if akt_neu == akt_alt + 1:
        with LOCK:
            char = lies_char()
            char["akt"] = akt_neu
            schreib_json(C.charakter, char)
        verlauf_eintrag(f"Akt {akt_neu} erreicht (laut Spiel-Log: {gebiet})")
        if live:
            hinweis_setzen("akt", f"Akt {akt_neu}", resi_warnung())
        akt_alt = akt_neu
    if not live:
        return
    hier = [q for q in quests if q.get("gebiet") == gebiet and not q.get("erledigt") and q.get("akt") == akt_alt]
    if hier:
        hinweis_setzen("gebiet", gebiet, " · ".join(f"{q['name'].split(' (')[0]}: {q.get('belohnung', '')}" for q in hier))


def resi_warnung() -> str:
    """Nach dem Aktwechsel: welche Resis unter 75 % gefallen sind und welches aufbewahrte Item am meisten hilft."""
    z = zustand()
    b = z["berechnet"]
    tief = {e: b["resi"][e]["wert"] for e in ("fire", "cold", "lightning") if b["resi"][e]["wert"] < 75}
    if not tief:
        return "Alle Elementar-Resis sind trotz höherem Malus auf 75 %."
    teile = [f"Unter 75 %: " + ", ".join(f"{poeitem.ELEM_NAME[e]} {w} %" for e, w in tief.items())]
    for e in tief:
        best = None
        for a in lies_aufbewahrt():
            it = poeitem.parse(a["text"])
            v = poeitem.vergleich(it, z["equip"], z["char"]) if it else None
            for va in (v or {}).get("varianten", []):
                for r in va["resi"]:
                    if r["akt"] == b["akt"] and r["element"] == e and r["nachher"] - r["vorher"] > (best or (0, 0, ""))[0]:
                        best = (r["nachher"] - r["vorher"], va["slot_label"], it["name"])
        if best:
            teile.append(f"{poeitem.ELEM_NAME[e]}: {best[2]} als {best[1]} (+{best[0]})")
    return " · ".join(teile)


def tod_merken(zeit: str, gebiet: str | None) -> None:
    with LOCK:
        d = lies_json(C.tode, {"tode": []})
        if any(t["zeit"] == zeit for t in d["tode"]):
            return
        char = lies_char()
        d["tode"].append({"zeit": zeit, "gebiet": gebiet, "level": char.get("level"), "akt": char.get("akt")})
        schreib_json(C.tode, d)


def tode_text() -> str:
    from collections import Counter
    tode = lies_json(C.tode, {"tode": []})["tode"] if C.tode.exists() else []
    if not tode:
        return "Keine erfasst."
    orte = Counter(t["gebiet"] or "?" for t in tode)
    letzte = "; ".join(f"{t['zeit'][5:16]} {t['gebiet'] or '?'} (Level {t['level']})" for t in tode[-5:])
    return (f"{len(tode)} Tode seit {tode[0]['zeit'][:10]}. Nach Gebiet: " +
            ", ".join(f"{o} ×{n}" for o, n in orte.most_common(6)) + f". Zuletzt: {letzte}.")


def map_gebiet(zeit: str, area_id: str, stufe: int, seed: str) -> None:
    """„Generating level N area "ID" with seed S“ kommt bei jedem Betreten: neue Map starten, in die laufende
    zurückkehren (gleicher Seed) oder sie verlassen (Versteck/Stadt)."""
    STATUS["gebiet_id"], STATUS["gebiet_stufe"] = area_id, stufe
    with LOCK:
        d = lies_json(C.maps, {"laeufe": []})
        if zeit < d.get("log_bis", ""):
            return  # beim Start erneut gelesen, schon verarbeitet
        if not endgame.ist_map(area_id) and not d.get("drin_seit"):
            return  # Kampagne/Versteck ohne laufende Map: nichts zu tun
        d["log_bis"] = zeit
        if endgame.ist_map(area_id):
            if any(l["start"] == zeit and l["id"] == area_id for l in d.get("laeufe", [])):
                return
            if endgame.ist_laufende(d, area_id, seed):
                if d.get("drin_seit") or d["laeufe"][-1]["ende"] >= zeit:
                    return
                endgame.betreten(d, zeit)
            else:
                endgame.verlassen(d, zeit)
                endgame.neue_map(d, area_id, stufe, zeit, seed)
        elif d.get("drin_seit") and re.search(r"hideout|town|refuge", area_id, re.I):
            endgame.verlassen(d, zeit)  # Teilgebiete einer Map (z. B. Abgründe) zählen weiter zur Map
        schreib_json(C.maps, d)


def map_szene(zeit: str, name: str) -> None:
    """Anzeigename der Map merken (die erste Szene nach dem Betreten)."""
    with LOCK:
        d = lies_json(C.maps, {"laeufe": []})
        if not d.get("drin_seit") or not d.get("laeufe") or d["laeufe"][-1].get("szene"):
            return
        lauf = d["laeufe"][-1]
        lauf["szene"] = lauf["name"] = name
        schreib_json(C.maps, d)


def map_tod_oder_item(art: str, name: str = "", zeit: str = "") -> None:
    with LOCK:
        d = lies_json(C.maps, {"laeufe": []})
        if not d.get("drin_seit") or not d.get("laeufe"):
            return
        if art == "tod":
            if zeit <= d.get("log_bis", ""):
                return  # beim Start erneut gelesen
            d["log_bis"] = zeit
            d["laeufe"][-1]["tode"] += 1
        else:
            d["laeufe"][-1]["items"].append(name)
        schreib_json(C.maps, d)


def endgame_pruefungen() -> list[dict]:
    """Automatische Prüfungen vor den Maps, aus dem, was die App weiß."""
    z = zustand()
    char, b = z["char"], z["berechnet"]
    r7 = poeitem.resi_im_akt(b["summe"], char, 7)
    p = []
    for e in ("fire", "cold", "lightning"):
        v = r7[e]["wert"]
        p.append({"text": f"{poeitem.ELEM_NAME[e]}-Resi im Endgame: {v} % (ungekappt {r7[e]['ungekappt']} %)", "ok": v >= 75,
                  "tipp": "" if v >= 75 else f"Es fehlen {75 - v} %. Im Endgame gilt der volle Malus."})
    p.append({"text": f"Chaos-Resi im Endgame: {r7['chaos']['wert']} %", "ok": r7["chaos"]["wert"] > 0,
              "tipp": "Kein Muss, aber jede Chaos-Resi hilft gegen Chaos-Schaden." if r7["chaos"]["wert"] <= 0 else ""})
    ms = b["summe"].get("ms", 0)
    p.append({"text": f"Movement Speed: {ms} %", "ok": ms >= 25, "tipp": "" if ms >= 25 else "Ziel vor den Maps: 25–30 % (Stiefel)."})
    lv = int(char.get("level") or 1)
    p.append({"text": f"Level {lv}", "ok": lv >= 65, "tipp": "" if lv >= 65 else "Die ersten Waystones haben Gebietsstufe 65."})
    asz = aszendenz_punkte()
    p.append({"text": f"Aszendenz-Punkte: {asz} von 8", "ok": asz >= 6,
              "tipp": "" if asz >= 6 else "Stufe 3: Trial of Chaos mit 7 Räumen (ab Level 55) oder Sekhemas ab Gebietsstufe 60."})
    try:
        stand = baum.lies(C.baum)
        info = baum.uebersicht(stand, char.get("klasse", ""), baum.endziel_key(stand))
        offen = info.get("offen", 0)
        p.append({"text": f"Passivbaum: {offen} Punkte fehlen bis zum Endziel ({info.get('ziel_name')})", "ok": offen == 0, "tipp": ""})
    except Exception:  # noqa: BLE001
        pass
    if b.get("leben_geschaetzt"):
        es = b.get("es_geschaetzt") or b["summe"].get("es", 0)
        p.append({"text": f"Leben (geschätzt): {b['leben_geschaetzt']}, Energy Shield: {es}", "ok": None, "tipp": ""})
    return p


def ki_endgame() -> dict:
    """Claude erstellt eine Checkliste für den Übergang in die Maps (gespeichert in endgame.json)."""
    z = zustand()
    auto = "\n".join(f"- {'OK' if p['ok'] else 'OFFEN' if p['ok'] is False else 'INFO'}: {p['text']}" for p in endgame_pruefungen())
    auftrag = (
        "# Automatische Prüfungen der App\n" + auto + "\n\n# Auftrag: Checkliste für die Maps\n"
        "Erstelle eine Checkliste, was der Spieler vor bzw. zu Beginn der Maps erledigen oder besorgen sollte: Ausrüstung "
        "(Resis mit vollem Endgame-Malus, Leben/ES, Movement Speed), Waffe laut Guide, Passivbaum, Gems und Supports, "
        "Aszendenz, und was er im Atlas zuerst tun sollte. Höchstens 12 Punkte, konkret und für genau diesen Charakter. „text“ ist ein kurzer Auftrag (höchstens 12 Wörter), "
        "„warum“ die Begründung mit den Details (höchstens 2 Sätze). Was die App schon als OK prüft, nicht wiederholen. "
        "Antworte nur mit JSON: {\"punkte\": [{\"text\": \"…\", \"warum\": \"…\", \"wichtig\": true}]}"
    )
    r = frag_ki(kontext(z) + "\n\n" + auftrag, json_antwort=True)
    m = re.search(r"\{.*\}", r["antwort"], re.S)
    if not m:
        raise RuntimeError("Die KI hat keine Checkliste geliefert.")
    punkte = json.loads(m.group(0)).get("punkte", [])
    with LOCK:
        d = lies_json(C.endgame, {"checkliste": []})
        erledigt = {x["text"]: x.get("erledigt") for x in d.get("checkliste", [])}
        d["checkliste"] = [{"id": secrets.token_hex(3), "text": str(x.get("text", ""))[:300], "warum": str(x.get("warum", ""))[:600],
                            "wichtig": bool(x.get("wichtig")), "erledigt": bool(erledigt.get(str(x.get("text", ""))))}
                           for x in punkte if str(x.get("text", "")).strip()][:15]
        d["stand"] = jetzt()
        schreib_json(C.endgame, d)
    ki_verlauf("Endgame-Checkliste", "\n".join(f"- {x['text']} ({x['warum']})" for x in d["checkliste"]))
    return endgame_antwort()


def map_aktuell(maps: dict | None = None) -> dict | None:
    """Laufende Map; eine pausierte nur 30 Minuten lang, danach gilt sie als fertig."""
    if maps is None:
        maps = lies_json(C.maps, {"laeufe": []}) if C.maps.exists() else {"laeufe": []}
    laeufe = maps.get("laeufe", [])
    if not (maps.get("aktiv") and laeufe and (maps.get("drin_seit") or endgame._sek(laeufe[-1]["ende"], jetzt()) < 1800)):
        return None
    l = laeufe[-1]
    extra = endgame._sek(maps["drin_seit"], jetzt()) if maps.get("drin_seit") else 0
    return {**l, "sekunden_jetzt": l["sekunden"] + min(extra, 3 * 3600), "drin": bool(maps.get("drin_seit"))}


def endgame_antwort() -> dict:
    maps = lies_json(C.maps, {"laeufe": []}) if C.maps.exists() else {"laeufe": []}
    laeufe = maps.get("laeufe", [])
    aktuell = map_aktuell(maps)
    d = lies_json(C.endgame, {"checkliste": []}) if C.endgame.exists() else {"checkliste": []}
    return {"pruefungen": endgame_pruefungen(), "checkliste": d.get("checkliste", []), "checkliste_stand": d.get("stand"),
            "maps": {"aktuell": aktuell, "statistik": endgame.statistik(maps, datetime.now().strftime("%Y-%m-%d")),
                     "laeufe": laeufe[-25:][::-1]},
            "regeln": [{"stufe": r[1], "grund": r[2]} for r in endgame.regeln(schwerpunkte())]}


def maps_text() -> str:
    d = lies_json(C.maps, {"laeufe": []}) if C.maps.exists() else {"laeufe": []}
    if not d.get("laeufe"):
        return "Noch keine Maps gelaufen."
    st = endgame.statistik(d, datetime.now().strftime("%Y-%m-%d"))
    letzte = "; ".join(f"{l['name']} (Stufe {l['stufe']}, {l['sekunden'] // 60}:{l['sekunden'] % 60:02d}, {l['tode']} Tode, "
                       f"{len(l['items'])} Items kopiert)" for l in d["laeufe"][-8:])
    return (f"{st['gesamt']} Maps insgesamt, heute {st['heute']} (Schnitt {st['schnitt_s'] // 60}:{st['schnitt_s'] % 60:02d}, "
            f"{st['tode']} Tode). Zuletzt: {letzte}.")


def spiel_log_zeilen(zeilen: list[str], live: bool) -> None:
    name = lies_char().get("name") or ""
    letztes_level, letztes_gebiet = None, None
    ort = STATUS.get("gebiet")
    for z in zeilen:
        m = _LOG_ZEILE.match(z)
        if not m:
            continue
        msg = m.group(2)
        zeit = m.group(1).replace("/", "-")
        if live:  # Level-up oder Tod eines anderen eingerichteten Charakters: zu dessen Profil wechseln
            fremd = _LEVEL_ZEILE.match(msg) or re.match(r"^: (\S+) has been slain\.$", msg)
            if fremd and fremd.group(1) != name and profil_fuer_name(fremd.group(1)):
                try:
                    profil_wechseln(profil_fuer_name(fremd.group(1)), "im Spiel erkannt")
                    name = fremd.group(1)
                except RuntimeError as e:
                    uebersetzung.melden(f"Profilwechsel verschoben: {e}")
        if name and msg == f": {name} has been slain.":
            tod_merken(zeit, ort)
            map_tod_oder_item("tod", zeit=zeit)
            continue
        gen = re.match(r'Generating level (\d+) area "([^"]+)"(?: with seed (\d+))?', msg)
        if gen:
            map_gebiet(zeit, gen.group(2), int(gen.group(1)), gen.group(3) or "")
            continue
        lv = _LEVEL_ZEILE.match(msg)
        if lv and lv.group(1) == name:
            if live:
                level_erreicht(int(lv.group(3)), True)
            else:
                letztes_level = int(lv.group(3))
            continue
        sc = re.match(r"\[SCENE\] Set Source \[(.+)\]$", msg)
        if sc and sc.group(1) not in ("(null)", "(unknown)"):
            if not re.fullmatch(r"Act \d+", sc.group(1)):
                ort = sc.group(1)
                map_szene(zeit, ort)
            if live:
                gebiet_betreten(sc.group(1), True)
            else:
                letztes_gebiet = sc.group(1)
    if letztes_level:  # beim Start: nachholen, was während die App aus war passiert ist (ohne Meldung)
        level_erreicht(letztes_level, False)
    if letztes_gebiet:
        gebiet_betreten(letztes_gebiet, False)


def spiel_log_schleife() -> None:
    """Liest neue Zeilen von Client.txt alle 2 Sekunden. Fremde Chat-Zeilen werden nur verworfen, nie gespeichert."""
    pos = None
    while True:
        try:
            if SPIEL_LOG and SPIEL_LOG.exists():
                groesse = SPIEL_LOG.stat().st_size
                live = pos is not None and groesse >= pos
                if not live:
                    pos = max(0, groesse - 1_000_000)
                if groesse > pos:
                    with open(SPIEL_LOG, "rb") as f:
                        f.seek(pos)
                        daten = f.read(groesse - pos)
                    ende = daten.rfind(b"\n")
                    if ende >= 0:
                        pos += ende + 1
                        spiel_log_zeilen(daten[:ende].decode("utf-8", "replace").splitlines(), live)
        except Exception as e:  # noqa: BLE001 - weiterlesen
            uebersetzung.melden(f"Spiel-Log: {e}")
        time.sleep(2)


def quests_aus_guide_ergaenzen() -> None:
    """Fehlende Quest-Belohnungen aus dem Guide (Build.txt) in charakter.json übernehmen, mit Gebiet."""
    guide = kampagne.quests_aus_guide(lies(C.guide))
    with LOCK:
        char = lies_char()
        neu, geaendert = kampagne.quests_zusammenfuehren(char.get("quests", []), guide) if guide else (char.get("quests", []), False)
        neu, g2 = kampagne.aufstieg_ergaenzen(neu, aszendenz_punkte())
        geaendert = geaendert or g2
        if geaendert:
            char["quests"] = neu
            schreib_json(C.charakter, char)
            uebersetzung.melden(f"Quest-Belohnungen aus dem Guide ergänzt: jetzt {len(neu)} Einträge.")


# --- Such-Strings (Händler- und Lager-Suche) -------------------------------------------------------

def lies_suchen() -> list[dict]:
    if not C.suchen.exists():
        start = [{"id": secrets.token_hex(4), "name": "Händler: Gear für den Build (aus dem Guide)", "string": s,
                  "quelle": "Guide", "erklaerung": "Regex aus dem Guide (Build.txt).", "erstellt": jetzt()}
                 for s in kampagne.regex_aus_guide(lies(C.guide))]
        schreib_json(C.suchen, {"strings": start})
    return lies_json(C.suchen, {"strings": []}).get("strings", [])


SYSTEM_SUCHE = ("Du erstellst Suchtexte für das Suchfeld bei Händlern und im Lager von Path of Exile 2. "
                "Antworte nur mit JSON.")


def ki_suche(wunsch: str) -> dict:
    wunsch = wunsch.strip()[:300]
    if not wunsch:
        raise RuntimeError("Was soll gesucht werden?")
    beispiele = "\n".join(f"- {s['string']}  ({s['name']})" for s in lies_suchen()[:3])
    prompt = (kontext(zustand(), ("wissen", "charakter", "ausruestung")) +
              "\n\n# Auftrag\nErstelle einen Suchtext für das Suchfeld in Path of Exile 2 (Händlerfenster oder Lager). "
              "Regeln: Begriffe in Anführungszeichen werden UND-verknüpft; innerhalb eines Begriffs gilt Regex "
              "(| oder, . beliebig, * + Wiederholung, ^ Zeilenanfang, $ Zeilenende, \\d Ziffer); ein ! am Anfang eines "
              "Begriffs schließt aus. Gesucht wird im Item-Text (z. B. „Rarity: Rare“, „+25% to Fire Resistance“, "
              "„Item Class: Rings“). Höchstens 250 Zeichen, möglichst kurz. Beispiel aus dem Guide:\n" + beispiele +
              f"\n\nWunsch des Spielers: {wunsch}\n\nAntworte nur mit JSON: "
              '{"name": "kurzer Titel", "string": "der Suchtext", "erklaerung": "ein Satz, was er findet"}')
    r = frag_ki(prompt, system=SYSTEM_SUCHE, json_antwort=True)
    m = re.search(r"\{.*\}", r["antwort"], re.S)
    if not m:
        raise RuntimeError("Die KI hat keinen Suchtext geliefert.")
    d = json.loads(m.group(0))
    s = str(d.get("string") or "").strip()
    if not s:
        raise RuntimeError("Die KI hat keinen Suchtext geliefert.")
    eintrag = {"id": secrets.token_hex(4), "name": str(d.get("name") or wunsch)[:80], "string": s[:250],
               "quelle": "KI", "erklaerung": str(d.get("erklaerung") or "")[:300], "wunsch": wunsch, "erstellt": jetzt()}
    with LOCK:
        alle = lies_suchen()
        alle.insert(0, eintrag)
        schreib_json(C.suchen, {"strings": alle})
    return {"strings": lies_suchen(), "neu": eintrag, "laenge": len(s)}


# --- Craft-Erkennung ---------------------------------------------------------------------------
# Kommt ein Item mit gleicher Klasse, Basis und gleichem Item-Level wie ein kurz zuvor archivierter Drop
# (oder wie ein getragenes Item) erneut per Strg+Alt+C, ist es fast sicher dasselbe Item nach einem Craft.
# Claude bekommt dann das Vorher und seine eigene Empfehlung dazu, sonst bewertet es das Ergebnis ohne Bezug.

CRAFT_FENSTER_H = 12
_ZEIT = "%Y-%m-%d %H:%M:%S"


def _schluessel(item: dict | None) -> tuple | None:
    """Klasse, Basis-Typ und Item-Level. Bei magischen Items steckt die Basis im Namen (Mod-Namen werden abgezogen)."""
    if not item or item.get("ilvl") is None or item.get("seltenheit") == "Unique":
        return None
    basis = item["basis"] or (poeitem.icon_namen(item) or [item["name"]])[0]
    return (item["klasse"], basis, item["ilvl"]) if basis else None


def archivierte_drops() -> list[dict]:
    """Archivierte Drops (nur Blöcke mit reinem Zeitstempel) aus den App-Archiven von gestern und heute."""
    out = []
    for tag in (datetime.now() - timedelta(days=1), datetime.now()):
        teile = _DROP_HDR.split(lies(C.archiv / f"{tag:%Y-%m-%d}_app.txt"))
        for i in range(1, len(teile), 2):
            kopf, text = teile[i].strip(), teile[i + 1].replace("\r\n", "\n").strip()
            zeit, haendler = _kopf_teilen(kopf)
            if text and re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", zeit) and (kopf == zeit or haendler is not None):
                out.append({"zeit": zeit, "text": text})
    return out


def _mods(item: dict) -> set[str]:
    return {" / ".join(m["zeilen"]) for m in item["mods"] if m["art"] not in ("implicit", "enchant", "rune")}


def _signatur(item: dict) -> tuple:
    """Was ein Craft ändern kann. Gleiche Signatur = dasselbe Item, nur noch einmal kopiert
    (Anforderungszeilen wie „(augmented)“ oder Zeilenenden zählen nicht)."""
    return (item["seltenheit"], item["name"], tuple(sorted(" / ".join(m["zeilen"]) for m in item["mods"])),
            item.get("qualitaet"), str(item.get("sockel")), str(item.get("runen")))


def craft_herkunft(drop: dict, equip: dict, archiv: list[dict] | None = None) -> dict | None:
    """Vorher-Item zu einem Drop, falls es ein Craft-Ergebnis ist.

    Gleiche Basis und gleiches Item-Level allein reichen nicht: Alle Drops einer Zone haben dasselbe Item-Level.
    Deshalb zusätzlich: Die alten Mods stecken alle noch im neuen Item (Augmentation, Regal, Exalted, Essenz,
    Rune, Qualität …), oder Claude hat beim archivierten Item zum Craften geraten (Alchemy/Chaos würfeln alles neu).
    Zwischen Vorher und Nachher liegen mindestens 90 Sekunden (Drops desselben Stapels sind keine Crafts).
    Ist das Item unverändert (erneut kopiert, z. B. Händlerware oder getragenes Item), ist es kein Craft."""
    it = poeitem.parse(drop["text"].replace("\r\n", "\n"))
    key = _schluessel(it)
    if not key:
        return None
    neu_mods, neu_sig = _mods(it), _signatur(it)
    for alt in equip.values():
        if alt and _schluessel(alt) == key and _signatur(alt) == neu_sig:
            return None  # das getragene Item, nur noch einmal kopiert
    dz = datetime.strptime(drop["zeit"], _ZEIT)
    for a in reversed(archiv if archiv is not None else archivierte_drops()):
        abstand = (dz - datetime.strptime(a["zeit"], _ZEIT)).total_seconds()
        if not 90 <= abstand < CRAFT_FENSTER_H * 3600:
            continue
        alt = poeitem.parse(a["text"])
        if _schluessel(alt) != key:
            continue
        if _signatur(alt) == neu_sig:
            return None  # schon einmal unverändert gesehen: kein Craft
        alt_mods = _mods(alt)
        behalten = bool(alt_mods) and alt_mods <= neu_mods
        if behalten or "craft" in ki_empfehlung(alt["name"]).lower():
            return {"art": "archiv", "name": alt["name"], "zeit": a["zeit"], "text": a["text"]}
    for slot, alt in equip.items():
        if alt and _schluessel(alt) == key:
            alt_mods = _mods(alt)
            if alt_mods and alt_mods <= neu_mods:
                return {"art": "getragen", "name": alt["name"], "slot": slot, "zeit": None, "text": alt.get("text", "")}
    return None


def ki_empfehlung(name: str) -> str:
    """Claudes letzte Aussage zu einem Item aus ki-verlauf.md (Abschnitt mit dem Namen als Überschrift, sonst die Zeile)."""
    eintraege = re.split(r"^(?=## \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} · )", lies(C.ki), flags=re.M)
    rx = ki.name_rx(name)
    for e in reversed(eintraege):
        kopf, _, rumpf = e.partition("\n")
        if name not in e:
            # Abgekürzter Name („Topaz Ring“) kann auch etwas anderes meinen: zählt nur mit eindeutigem Urteil
            urteil = ki.urteile_lesen(rumpf, [name])[name] if re.search(rx, rumpf) else None
            zeile = next((z.strip() for z in rumpf.splitlines() if re.search(rx, ki.ohne_klammern(z))), "")
            if not urteil or not zeile:
                continue
            return f"({kopf[3:19]})\n" + (zeile if _URTEIL.match(zeile) else f"**{uebersetzung.wort(urteil)}** {zeile}")[:1500]
        m = re.search(rf"^#{{2,4}} [^\n]*{rx}[^\n]*\n(.*?)(?=^#{{2,4}} |^---|\Z)", rumpf, re.M | re.S)
        # Zeilen über dieses Item; in Klammern steht es nur zum Vergleich mit einem anderen
        zeilen = [] if m else [z for z in rumpf.splitlines() if re.search(rx, ki.ohne_klammern(z))]
        teil = m.group(0) if m else next((z for z in zeilen if _URTEIL.search(z)), zeilen[0] if zeilen else "")
        sammel = ki.urteile_lesen(rumpf, [name])[name] if teil and not _URTEIL.search(teil) else None
        if sammel:  # Das Urteil steht nur in der Überschrift der Liste oder in der Zeile davor
            teil = f"**{uebersetzung.wort(sammel)}** {teil.strip()}"
        if not teil and re.search(rf"· Check: {re.escape(name)}(?: ·|\s*$)", kopf):
            teil = rumpf  # Einzel-Check: die ganze Antwort gehört zu diesem Item
        if not teil.strip():
            continue  # Name nur im Titel erwähnt, aber nicht bewertet: ältere Antwort suchen
        zeit = kopf[3:19]
        return f"({zeit})\n{teil.strip()[:1500]}"
    return ""


_URTEIL = re.compile(rf"\*\*({uebersetzung.urteil_gruppe(waystones=True)})[^*\n]*\*\*")


def ki_urteil(name: str, seit: str | None = None) -> str | None:
    """Claudes letztes Urteil zu einem Item (Anlegen/Kaufen/Craften/Aufheben/Weg), nur wenn es nach `seit` fiel."""
    e = ki_empfehlung(name)
    if not e or (seit and e[1:17] < seit[:16]):
        return None
    m = _URTEIL.search(e)
    return uebersetzung.kanonisch(m.group(1)) if m else None


# --- Aufbewahrte Items (liegen im Lager des Spielers) ----------------------------------------------

def lies_aufbewahrt() -> list[dict]:
    return lies_json(C.aufbewahrt, {"items": []}).get("items", [])


def schreib_aufbewahrt(items: list[dict]) -> None:
    schreib_json(C.aufbewahrt, {"items": items})


def aufbewahrt_text(z: dict | None = None) -> str:
    """Für Claude: was im Lager liegt, warum (seine Begründung von damals) und was die App beim Anlegen errechnet."""
    items = lies_aufbewahrt()
    if not items:
        return "keine"
    z = z or zustand()
    lager = lies_lager()["items"]
    bloecke = []
    for a in items:
        it = poeitem.parse(a["text"]) or {}
        neu = ki_empfehlung(it.get("name", "")) if it else ""
        grund = neu if neu and neu[1:17] > a["zeit"][:16] else (a.get("grund") or "")
        grund = re.sub(r"\s+", " ", grund).strip()[:700]
        vgl = poeitem.vergleich_text(it, poeitem.vergleich(it, z["equip"], z["char"])) if it else ""
        bloecke.append(f"## {it.get('name', '?')} (aufbewahrt seit {a['zeit'][:16]})\n```\n{a['text']}\n```" +
                       (f"\nVergleich der App (falls jetzt angelegt):\n{vgl}" if vgl else "") + item_daten_text(it, lager, z["equip"], int(z["char"].get("level") or 1)) +
                       (f"\nDeine letzte Einschätzung: {grund}" if grund else ""))
    return "\n\n".join(bloecke)


def aufbewahrt_mit_vergleich() -> list[dict]:
    z, lager = zustand(), lies_lager()["items"]
    out = []
    for a in lies_aufbewahrt():
        item = poeitem.parse(a["text"])
        neu = ki_empfehlung(item["name"]) if item else ""
        aktuell = neu if neu and neu[1:17] > a["zeit"][:16] else ""
        out.append({**a, "item": spieldaten.anreichern(item), "crafting": spieldaten.crafting(item, lager),
                    "basis": spieldaten.bessere_basis(item, int(z["char"].get("level") or 1)),
                    "vergleich": poeitem.vergleich(item, z["equip"], z["char"]) if item else None,
                    "urteil": ki_urteil(item["name"], a["zeit"]) if aktuell else None, "grund_aktuell": aktuell})
    return out


# --- ausruestung.txt -----------------------------------------------------------------------------

def lies_ausruestung_bloecke():
    raw = lies(C.ausruestung)
    nl = "\r\n" if "\r\n" in raw else "\n"
    bloecke, cur = [], None  # [kopfzeile, slot, zeilen]
    for line in raw.splitlines():
        s = line.strip()
        key = s[:-1].lower() if s.endswith(":") else None
        if key in SLOT_HEADERS:
            cur = [line, SLOT_HEADERS[key], []]
            bloecke.append(cur)
        elif s.lower().startswith("gold:") and s.lower() != "gold:":
            cur = [line, "gold", []]
            bloecke.append(cur)
        elif cur is not None:
            cur[2].append(line)
    return bloecke, nl


def lies_ausruestung() -> tuple[dict, dict]:
    bloecke, _ = lies_ausruestung_bloecke()
    equip, roh = {}, {}
    for kopf, slot, zeilen in bloecke:
        text = "\n".join(zeilen).strip()
        roh[slot] = text
        equip[slot] = poeitem.parse(text)
    return equip, roh


def setze_slot(slot: str, text: str) -> str | None:
    """Ersetzt einen Slot in ausruestung.txt, gibt den alten Item-Text zurück."""
    bloecke, nl = lies_ausruestung_bloecke()
    sicherung = C.archiv / "backups"
    sicherung.mkdir(parents=True, exist_ok=True)
    if C.ausruestung.exists():
        shutil.copy2(C.ausruestung, sicherung / f"ausruestung_{datetime.now():%Y%m%d_%H%M%S}.txt")
        for alt in sorted(sicherung.glob("ausruestung_*.txt"))[:-30]:
            alt.unlink()
    alt_text = None
    for b in bloecke:
        if b[1] == slot:
            alt_text = "\n".join(b[2]).strip() or None
            b[2] = text.strip().split("\n") + [""]
            break
    else:
        neu = [HEADER_FOR_SLOT.get(slot, slot + ":"), slot, text.strip().split("\n") + [""]]
        idx = next((i for i, b in enumerate(bloecke) if b[1] == "flask1"), len(bloecke))
        bloecke.insert(idx, neu)
    zeilen = []
    for kopf, _, inhalt in bloecke:
        zeilen.append(kopf)
        zeilen.extend(inhalt)
    schreib(C.ausruestung, nl.join(zeilen).rstrip() + nl)
    return alt_text if alt_text and alt_text.startswith(("Item Class", "Gegenstandsklasse")) else None


# --- Charakter, Lager ---------------------------------------------------------------------------

def verlauf_eintrag(zeile: str) -> None:
    """Neuer Eintrag oben im Verlauf (verlauf.md), mit Datum und Uhrzeit."""
    with LOCK:
        zeilen = lies(C.verlauf).splitlines() or [f"# {uebersetzung.wort('Verlauf')}", "", uebersetzung.wort("Diese Datei schreibt die App (neueste Einträge oben)."), ""]
        idx = next((i for i, z in enumerate(zeilen) if z.startswith("- ")), len(zeilen))
        zeilen.insert(idx, f"- {datetime.now():%Y-%m-%d %H:%M} (App) {uebersetzung.ls(zeile)}")
        schreib(C.verlauf, "\n".join(zeilen) + "\n")


def verlauf_letzte(n: int = 20) -> list[str]:
    return [z for z in lies(C.verlauf).splitlines() if z.startswith("- ")][:n]


def lies_ziele() -> dict:
    return lies_json(C.ziele, {"ziele": []})


def lies_char() -> dict:
    return lies_json(C.charakter, {"name": C.dir.name, "level": 1, "akt": 1, "basis_attribute": {}})


def lies_lager() -> dict:
    return lies_json(C.lager, {"items": {}})


def lager_setzen(name: str, anzahl: int, klasse: str = "") -> None:
    with LOCK:
        lager = lies_lager()
        eintrag = lager["items"].get(name, {})
        eintrag.update({"anzahl": int(anzahl), "klasse": klasse or eintrag.get("klasse", ""),
                        "aktualisiert": jetzt(), "geschaetzt": False})
        lager["items"][name] = eintrag
        lager["aktualisiert"] = jetzt()
        schreib_json(C.lager, lager)


def zustand() -> dict:
    equip, _ = lies_ausruestung()
    char = lies_char()
    sync = char.get("abgleich") or {}
    if sync.get("leben") is not None and sync.get("leben_aus_ausruestung") is None:
        sync["leben_aus_ausruestung"] = poeitem.summe(equip)["life_eq"]
        char["abgleich"] = sync
        schreib_json(C.charakter, char)
    char = {**char, "_gems": gem_anforderungen()}
    return {"equip": equip, "char": char, "berechnet": poeitem.berechne(equip, char)}


# --- Zwischenablage (eingebauter Logger) ------------------------------------------------------

def _clip_api():
    u = ctypes.WinDLL("user32", use_last_error=True)
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    u.GetClipboardSequenceNumber.restype = wt.DWORD
    u.OpenClipboard.argtypes, u.OpenClipboard.restype = [wt.HWND], wt.BOOL
    u.CloseClipboard.restype = wt.BOOL
    u.GetClipboardData.argtypes, u.GetClipboardData.restype = [wt.UINT], wt.HANDLE
    k.GlobalLock.argtypes, k.GlobalLock.restype = [wt.HGLOBAL], ctypes.c_void_p
    k.GlobalUnlock.argtypes, k.GlobalUnlock.restype = [wt.HGLOBAL], wt.BOOL
    return u, k


def clip_text(u, k):
    """None = Zwischenablage gerade belegt, '' = kein Text."""
    if not u.OpenClipboard(None):
        return None
    try:
        h = u.GetClipboardData(13)  # CF_UNICODETEXT
        if not h:
            return ""
        p = k.GlobalLock(h)
        if not p:
            return ""
        try:
            return ctypes.wstring_at(p)
        finally:
            k.GlobalUnlock(h)
    finally:
        u.CloseClipboard()


def piep(hoch=False):
    try:
        import winsound
        winsound.Beep(1200 if hoch else 880, 70)
    except Exception:
        pass


def logger_schleife():
    u, k = _clip_api()
    seq = u.GetClipboardSequenceNumber()
    letzter = clip_text(u, k)
    STATUS["logger"] = True
    while True:
        time.sleep(0.15)
        n = u.GetClipboardSequenceNumber()
        if n == seq:
            continue
        time.sleep(0.06)
        text = clip_text(u, k)
        if text is None:
            continue  # belegt, nächste Runde erneut
        seq = n
        if not text or text == letzter:
            continue
        letzter = text
        item = poeitem.parse(text)
        if not item:
            continue
        try:
            # Gem-Modus: Skill-Gem startet eine Gruppe, die folgenden Supports gehören dazu
            if STATUS["gem_modus"] and gem_art(item):
                ziel = gem_erfassen(item, text)
                STATUS["letztes"] = {"zeit": jetzt(), "name": item["name"], "ziel": ziel}
                uebersetzung.melden(f"Gem: {item['name']} → {ziel}")
                piep(hoch=not ziel.startswith("nicht"))
            # Ausrüstungs-Modus (Einrichtung): getragene Items landen direkt im passenden Slot
            elif STATUS.get("ausruestung_modus") and poeitem.slot_typ(item["klasse"]) != "sonstiges":
                slot = einrichtung_slot(item)
                if slot:
                    with LOCK:
                        setze_slot(slot, text.replace("\r\n", "\n"))
                    verlauf_eintrag(f"{item['name']} bei der Einrichtung als {poeitem.SLOT_LABEL.get(slot, slot)} erfasst.")
                ziel = f"Ausrüstung: {poeitem.SLOT_LABEL.get(slot, slot)}" if slot else "schon erfasst"
                STATUS["letztes"] = {"zeit": jetzt(), "name": item["name"], "ziel": ziel}
                uebersetzung.melden(f"Einrichtung: {item['name']} → {ziel}")
                piep(hoch=bool(slot))
            # Lager-Modus: alles Stapelbare (Währung, Omen, Splitter, Katalysatoren, Fragmente …) zählt als Lagerbestand
            elif STATUS["lager_modus"] and poeitem.stack_anzahl(item) is not None:
                lager_setzen(item["name"], poeitem.stack_anzahl(item), item["klasse"])
                STATUS["letztes"] = {"zeit": jetzt(), "name": item["name"], "ziel": "Lager"}
                uebersetzung.melden(f"Lager: {item['name']} = {poeitem.stack_anzahl(item)}")
                piep(hoch=True)
            else:
                h = neuer_drop(text)
                try:
                    spieldaten.abweichung_merken(item)
                except (OSError, KeyError, ValueError) as e:  # darf das Speichern des Items nie stören
                    uebersetzung.melden(f"Abgleich mit den Spieldaten übersprungen: {e}")
                STATUS["letztes"] = {"zeit": jetzt(), "name": item["name"],
                                     "ziel": "Markt" if item.get("preis") else f"Händler {h}".strip() if h is not None else "Drops"}
                if endgame.ist_waystone(item):
                    w = endgame.waystone_check(item, schwerpunkte())
                    hinweis_setzen("waystone", f"Waystone{' Tier ' + str(w['tier']) if w['tier'] else ''}: "
                                   + {"gefährlich": "Vorsicht!", "vorsicht": "aufpassen", "ok": "ok"}[w["urteil"]], endgame.waystone_kurz(w))
                else:
                    map_tod_oder_item("item", item["name"])
                uebersetzung.melden(f"gespeichert: {item['name']}" + (f" (Händler {h})" if h else ""))
                piep()
        except OSError as e:
            uebersetzung.melden(f"FEHLER beim Speichern: {e}")


def alter_logger_pruefen():
    while True:
        try:
            r = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 # Nur PowerShell-Prozesse, die das Skript per -File ausführen. $PID ausnehmen: diese Abfrage
                 # enthält den Dateinamen selbst und würde sich sonst immer selbst finden.
                 "(Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and "
                 "$_.Name -match '^(powershell|pwsh)\\.exe$' -and "
                 "$_.CommandLine -match '-File\\s+\\S*.*poe-clip\\.ps1' } | Measure-Object).Count"],
                capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW)
            STATUS["alter_logger"] = int((r.stdout or "0").strip() or 0) > 0
        except Exception:
            pass
        time.sleep(60)


# --- Bilder (bilder.py holt und merkt sie) --------------------------------------------------------

WIKI_API, WIKI_UA = bilder.WIKI_API, bilder.UA


def portraet_namen() -> list[str]:
    """Porträt der Aszendenz, sonst der Klasse."""
    kl, asz = klasse_teile(lies_char())
    return [f"{n}|portrait" for n in (asz, kl) if n]


def bilder_eigene() -> list[str]:
    """Bilder, die in diesem Profil sofort zu sehen sind: Porträt, Items, Skills, Supports, Lagerbestand."""
    out = portraet_namen()
    for it in [it for _, it in eigene_items()] + [poeitem.parse(d["text"]) for d in lies_drops()]:
        out += it["icon_namen"][:1] if it else []
    equip, sk = lies_ausruestung()[0], lies_skills()
    for g in sk["skills"]:
        out += [g["name"] + "|skill", g["name"]]
    for g in [sk["waffe"], *sk["skills"]]:
        out += [(poeitem.parse(s.get("text") or "") or {}).get("name") or "" for s in g.get("supports", [])]
    waffe = waffen_skill(equip)
    out += [waffe + "|skill"] if waffe else []
    out += [n for n, v in lies_lager()["items"].items() if v.get("anzahl")]
    for akt in lies_guide_gems().get("akte", {}).values():
        for s in akt.get("skills", []):
            out += [s.get("skill") or "", *s.get("supports", [])]
    for e in spieldaten.supports().values():
        out += [n for _, namen in e["stufen"] for n in namen]
    return [n for n in out if n]


def bilder_alle() -> list[str]:
    """Reihenfolge = Wichtigkeit: eigene Sachen, Porträts für die Einrichtung, Quests, dann der ganze Stash."""
    portraets = [f"{n}|portrait" for k in klassen_liste() for n in (k["name"], *k["aszendenzen"])]
    stash: list[str] = []

    def lauf(x) -> None:
        if isinstance(x, dict):
            if isinstance(x.get("item"), str) and x["item"]:
                stash.append(x["item"])
            for v in x.values():
                lauf(v)
        elif isinstance(x, list):
            for v in x:
                lauf(v)
    lauf(lies_json(STATIC / "stash-layout.json", {}))
    return bilder_eigene() + portraets + [n for _, n in kampagne.QUEST_BILDER] + [kampagne.BUCH] + stash


def bilder_laden() -> None:
    """Im Hintergrund: Verzeichnis anlegen, falls es fehlt, dann alle noch fehlenden Bilder holen."""
    def zeige(text: str):
        return lambda i, n: STATUS.update(bilder={"laeuft": True, "text": text, "fertig": i, "gesamt": n})
    try:
        if not bilder.verzeichnis()["items"]:
            for f in bilder.verzeichnis_laden(zeige("Bilderverzeichnis")):
                uebersetzung.melden(f"Bilderverzeichnis, Seite übersprungen: {f}")
        e = bilder.vorladen(bilder_alle(), zeige("Bilder"))
        if e["gesamt"]:
            uebersetzung.melden(f"Bilder: {e['geladen']} geladen, {e['fehlt']} ohne Bild, {e['fehler']} später erneut")
    except Exception as e:  # noqa: BLE001 - Bilder sind Beiwerk, beim Anzeigen wird ohnehin nachgeladen
        uebersetzung.melden(f"Bilder nicht vorgeladen: {e}")
    finally:
        STATUS["bilder"] = {"laeuft": False}


# --- Patch Notes: Wiki-Versionsseiten und Ordner "patchnotes" --------------------------------------

PATCH_DIR = APP_DIR.parent / "patchnotes"
PATCH_WORTE_ALLGEMEIN = (r"rune|essence|desecrat|bone|sanguar|crimson|forgemark|reforg|flux|omen|\borb\b|charm|flask|resist|"
                         r"exposure|critical|spirit|quality|artificer|jeweller|campaign|\bact\b")


def patch_worte() -> re.Pattern:
    """Filter für sehr lange Patch Notes: allgemeine Begriffe plus Klasse, Waffen und Schlüsselwörter des Builds."""
    char = lies_char()
    b = char.get("build") or {}
    eigene = list(b.get("schluesselwoerter", [])) + list(char.get("relevante_waffen", []))
    kl, asz = baum.klasse_finden(char.get("klasse", "")) if (baum.DIR / "kompakt.json").exists() else (None, None)
    eigene += [x["name"] for x in (kl, asz) if x]
    return re.compile("|".join([PATCH_WORTE_ALLGEMEIN] + [re.escape(w.lower()) for w in eigene if str(w).strip()]), re.I)


def build_name() -> str:
    char = lies_char()
    n = (char.get("build") or {}).get("name")
    if n:
        return n
    m = re.search(r"\((.+)\)\s*$", char.get("klasse", ""))
    return m.group(1) if m else (char.get("klasse") or "noch nicht eingerichtet")


def wiki_seite(titel: str) -> tuple[str, int | None]:
    import urllib.parse
    import urllib.request
    q = urllib.parse.urlencode({"action": "parse", "page": titel, "prop": "wikitext|revid", "format": "json", "formatversion": "2"})
    with urllib.request.urlopen(urllib.request.Request(f"{WIKI_API}?{q}", headers=WIKI_UA), timeout=15) as r:
        j = json.loads(r.read())
    if "parse" not in j:
        raise RuntimeError(f"Wiki-Seite {titel} nicht gefunden")
    return j["parse"]["wikitext"], j["parse"].get("revid")


def wikitext_zu_text(t: str) -> str:
    t = re.sub(r"<ref[^>]*/>", "", t)
    t = re.sub(r"<ref[^>]*>.*?</ref>", "", t, flags=re.S)
    for _ in range(4):
        t = re.sub(r"\{\{[^{}]*\}\}", "", t)
    t = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]", r"\1", t)
    t = re.sub(r"'{2,3}", "", t)
    t = re.sub(r"^=+\s*(.*?)\s*=+\s*$", r"## \1", t, flags=re.M)
    return re.sub(r"<[^>]+>", "", t).strip()


def wiki_hotfixes(wt: str) -> int:
    return len(re.findall(r"^=+[^=\n]*hotfix", wt, re.I | re.M))


def patch_wiki_pruefen() -> None:
    """Fragt im Wiki nach einer neueren Version bzw. neuen Hotfixes zum aktuellen Stand."""
    info = lies_json(C.patch_json, {})
    stand = info.get("stand")
    if not stand:
        return
    try:
        wt, rev = wiki_seite(f"Version {stand}")
        m = re.search(r"\|\s*after\s*=\s*([^\n|}]*)", wt)
        nach = m.group(1).strip() if m else ""
        hf = wiki_hotfixes(wt)
        if info.get("wiki_hotfixes") is None:  # erster Check: aktuellen Seitenstand als ausgewertet merken
            info["wiki_hotfixes"] = hf
            schreib_json(C.patch_json, info)
        STATUS["patch_wiki"] = {"nach": nach, "hotfixes": hf, "zeit": jetzt()}
        STATUS.pop("patch_fehler", None)
    except Exception as e:  # noqa: BLE001
        STATUS["patch_fehler"] = f"Wiki nicht erreichbar: {e}"


def patch_status() -> dict:
    info = lies_json(C.patch_json, {})
    neu = []
    if PATCH_DIR.exists():
        neu += [{"quelle": "datei", "name": f.name} for f in sorted(PATCH_DIR.iterdir())
                if f.suffix.lower() in (".md", ".txt") and f.name not in info.get("ausgewertet_dateien", [])]
    w = STATUS.get("patch_wiki") or {}
    if w.get("nach"):
        neu.append({"quelle": "wiki", "name": f"Version {w['nach']}", "version": w["nach"]})
    elif info.get("stand") and w.get("hotfixes", 0) > (info.get("wiki_hotfixes") or 0):
        neu.append({"quelle": "wiki", "name": f"Version {info['stand']}", "version": info["stand"], "nur_hotfix": True})
    return {"stand": info.get("stand_text") or info.get("stand"), "neu": neu,
            "geprueft": w.get("zeit"), "fehler": STATUS.get("patch_fehler")}


def system_patch() -> str:
    return (f"Du pflegst die Datei patch-stand.md für einen Path-of-Exile-2-Spieler (Build: {build_name()}). "
            f"Antworte ausschließlich mit dem vollständigen neuen Inhalt der Datei in Markdown, beginnend mit '# {uebersetzung.wort('Patch-Stand')}', ohne Einleitung.")


def patch_auswerten() -> dict:
    patch_wiki_pruefen()
    st = patch_status()
    if not st["neu"]:
        raise RuntimeError("Keine neuen Patch Notes gefunden.")
    texte, worte, w = [], patch_worte(), uebersetzung.wort
    for n in st["neu"]:
        t = lies(PATCH_DIR / n["name"]) if n["quelle"] == "datei" else wikitext_zu_text(wiki_seite(n["name"])[0])
        if len(t) > 40000:
            t = "(gefiltert auf Zeilen, die Build oder Crafting betreffen)\n" + "\n".join(
                z for z in t.splitlines() if z.startswith("#") or worte.search(z))
        texte.append(f"## Quelle: {n['name']}{' (nur neue Hotfixes beachten)' if n.get('nur_hotfix') else ''}\n{t[:60000]}")
    auftrag = (
        "# Auftrag\nAktualisiere patch-stand.md mit den neuen Patch Notes. Regeln:\n"
        f"- Erste Zeile nach der Überschrift: **{w('Stand')}: <neueste Version inkl. Hotfix>** und ein Satz, was ausgewertet wurde.\n"
        f"- Abschnitte beibehalten: '{w('Für den Build')} ({build_name()})', 'Items & Crafting', '{w('Sonstiges')}'.\n"
        "- Jede Änderung mit Version in Klammern. Nerfs, die den Build schwächen oder brechen, mit ⚠ am Zeilenanfang.\n"
        "- Überholte Einträge korrigieren oder entfernen. Nichts erfinden, nur was in den Notes steht.\n"
        f"- Höchstens etwa 70 Zeilen, {uebersetzung.name()}, knapp."
        + ("" if uebersetzung.code() == "de" else f" Bisherige Einträge und Überschriften in anderen Sprachen übersetzt du nach {uebersetzung.name()}.")
    )
    prompt = (f"# Bisheriger Patch-Stand\n{lies(C.patch_md)}\n\n# Build und Regeln\n{lies(C.wissen)}\n\n"
              f"# Neue Patch Notes\n" + "\n\n".join(texte) + "\n\n" + auftrag)
    r = frag_ki(prompt, system=system_patch(), timeout=600)
    neu_md = r["antwort"].strip()
    if neu_md.startswith("```"):
        neu_md = re.sub(r"^```\w*\n|\n```$", "", neu_md).strip()
    if not neu_md.startswith(tuple(f"# {x}" for x in uebersetzung.in_allen_sprachen("Patch-Stand"))):
        raise RuntimeError("Unerwartete Antwort der KI: " + neu_md[:200])
    with LOCK:
        if C.patch_md.exists():
            C.archiv.mkdir(exist_ok=True)
            shutil.copy2(C.patch_md, C.archiv / f"patch-status_{datetime.now():%Y%m%d_%H%M}.md")
        schreib(C.patch_md, neu_md + "\n")
        info = lies_json(C.patch_json, {})
        info.setdefault("ausgewertet_dateien", [])
        info["ausgewertet_dateien"] += [n["name"] for n in st["neu"] if n["quelle"] == "datei"]
        for n in st["neu"]:
            if n["quelle"] == "wiki":
                info["stand"] = n["version"]
                info["wiki_hotfixes"] = wiki_hotfixes(wiki_seite(n["name"])[0])
        m = re.search(rf"\*\*(?:{'|'.join(map(re.escape, uebersetzung.in_allen_sprachen('Stand')))}):\s*([^*]+)\*\*", neu_md)
        info["stand_text"] = m.group(1).strip() if m else info.get("stand")
        schreib_json(C.patch_json, info)
        STATUS.pop("patch_wiki", None)
    patch_wiki_pruefen()
    verlauf_eintrag("Patch Notes ausgewertet: " + ", ".join(n["name"] for n in st["neu"]) + f". Neuer Stand: {info['stand_text']}")
    return {"ok": True, "stand": info["stand_text"], "dauer_ms": r.get("dauer_ms")}


# --- Spieldaten (poe2db): regelmäßig prüfen, Änderungen melden ------------------------------------

OFFLINE = False  # --offline: keine Abrufe von selbst

def patch_schluessel() -> str:
    """Woran ein neuer Patch zu erkennen ist: Version und Zahl der Hotfixes laut Wiki."""
    w = STATUS.get("patch_wiki")
    if not w:
        return spieldaten.stand().get("patch") or ""
    return w["nach"] or f"{lies_json(C.patch_json, {}).get('stand')}#{w.get('hotfixes', 0)}"


def eigene_items() -> list[tuple[str, dict]]:
    """Getragene und aufbewahrte Items mit Ort."""
    out = [(poeitem.SLOT_LABEL.get(s, s), it) for s, it in lies_ausruestung()[0].items() if it]
    return out + [("aufbewahrt", it) for it in (poeitem.parse(a["text"]) for a in lies_aufbewahrt()) if it]


def eigene_skills() -> list[str]:
    return [s["name"] for s in lies_skills()["skills"]] if C.skills.exists() else []


def supports_nachladen() -> None:
    """Neu erfasste Skills: empfohlene Supports im Hintergrund holen (höchstens ein Versuch pro Stunde und Skill)."""
    versucht = STATUS.setdefault("_supports_versucht", {})
    fehlt = [n for n in spieldaten.supports_fehlen(eigene_skills()) if time.time() - versucht.get(n, 0) > 3600]
    if OFFLINE or not fehlt:
        return
    versucht.update(dict.fromkeys(fehlt, time.time()))

    def lauf() -> None:
        try:
            spieldaten.supports_laden(fehlt)
        except Exception as e:  # noqa: BLE001 - ohne Empfehlung geht es auch
            uebersetzung.melden(f"Empfohlene Supports nicht geladen: {e}")
    threading.Thread(target=lauf, daemon=True).start()


def spieldaten_laden(grund: str) -> None:
    """Lädt und prüft die Daten. Änderungen an eigenen Items erscheinen auch im Overlay."""
    def fortschritt(i: int, n: int) -> None:
        STATUS["spieldaten"] = {"laeuft": True, "text": f"Seite {i} von {n}"}

    STATUS["spieldaten"] = {"laeuft": True, "text": "startet"}
    try:
        probe = [it for _, it in eigene_items()] + [it for it in (poeitem.parse(a["text"]) for a in archivierte_drops()) if it]
        gefunden = []

        def quelle(seite: str) -> str:  # dieselben Seiten nennen auch die Bilder der Basen und Uniques
            text = spieldaten.holen(seite)
            gefunden.append(bilder.seite_auswerten(text))
            return text

        b = spieldaten.aktualisieren(patch_schluessel(), probe, fortschritt, quelle)
        bilder.verzeichnis_ergaenzen(gefunden)
        if not b["erstmals"]:
            bilder.verzeichnis_laden()
        eigene = spieldaten.betroffen(b["aenderungen"], eigene_items())
        spieldaten.stand_setzen(betroffen=eigene if b["aenderungen"] else spieldaten.stand().get("betroffen", []))
        if eigene:
            hinweis_setzen("spieldaten", "Spieldaten geändert", f"{len(eigene)} Mod(s) auf deinen Items haben neue Werte. Details im Berater.")
        STATUS["spieldaten"] = {"laeuft": True, "text": "feste Listen und Skills"}
        fakten_pruefen()
        spieldaten.supports_laden(eigene_skills())
        uebersetzung.melden(f"Spieldaten geprüft ({grund}): {b['seiten']} Seiten, {b['anzahl']} Änderungen, Probe {b['probe'][0]}/{b['probe'][1]}")
        STATUS["spieldaten"] = {"laeuft": False}
    except Exception as e:  # noqa: BLE001 - alter Stand bleibt, nächster Versuch in der Schleife
        STATUS["spieldaten"] = {"laeuft": False, "fehler": str(e)[:300]}
        uebersetzung.melden(f"Spieldaten nicht aktualisiert ({grund}): {e}")


# Fest eingetragenes Spielwissen wird nie still geändert, sondern nur gegen die Quellen geprüft und gemeldet.
RUNEN_IM_WISSEN = [  # Werte, die wissen.md nennt
    ("Gloves_str", "Lesser Desert Rune", "+10% to Fire Resistance"), ("Gloves_str", "Lesser Glacial Rune", "+10% to Cold Resistance"),
    ("Gloves_str", "Lesser Storm Rune", "+10% to Lightning Resistance"), ("Gloves_str", "Storm Rune", "+14% to Lightning Resistance"),
    ("Gloves_str", "Lesser Body Rune", "+30 to maximum Life"), ("Staves", "Lesser Iron Rune", "25% increased Spell Damage"),
    ("Staves", "Iron Rune", "40% increased Spell Damage"), ("Staves", "Lesser Essence of Sorcery", "(38-43)% more Spell Damage")]


def fakten_haendler() -> list[str]:
    wt = wiki_seite("Vendor")[0]
    ort, wiki, feld = None, {}, set()
    for z in wt.splitlines():
        m = re.match(r"In (?:the )?\[\[([^\]|]+)", z)
        if m:
            ort = m.group(1)[0].upper() + m.group(1)[1:]
            continue
        if z.startswith("==") or z.startswith("Other vendors"):
            ort = None
        m = re.match(r"\*\s*\[\[([^\]|]+)\]\].*?- (.+)", z)
        if m and ort:
            art = "waffen" if "Weapon" in m.group(2) else "zauber" if "Caster" in m.group(2) else "zocker" if "Gambler" in m.group(2) else ""
            wiki.setdefault(ort, {})[art] = m.group(1)
        elif m:
            feld.add(m.group(1))
    if len(wiki) < 5:
        raise RuntimeError("Wiki-Seite „Vendor“ ist anders aufgebaut")
    stufe = {n: int(l) for n, l in re.findall(r"\|\|\s*\[\[([^\]|]+)\]\]\s*\|\|\s*(\d+)", wt)}
    zocker, out = dict(ZOCKER), []
    for stadt, (waffen, zauber, ilvl) in STADT_ANGEBOT.items():
        w = wiki.get(stadt)
        if not w:
            out.append(f"{stadt} fehlt im Wiki")
            continue
        for art, app in (("waffen", waffen), ("zauber", zauber), ("zocker", zocker.get(stadt))):
            if w.get(art) != app:
                out.append(f"{stadt}: App {app or 'niemand'}, Wiki {w.get(art) or 'niemand'}")
        if zocker.get(stadt) in stufe and stufe[zocker[stadt]] != ilvl:
            out.append(f"{stadt}: Item-Level-Grenze App {ilvl}, Wiki {stufe[zocker[stadt]]}")
    out += [f"{n}: neuer Händler außerhalb der Städte" for n in sorted(feld - FELD_HAENDLER - STADT_HAENDLER)]
    return out + [f"{n}: neue Stadt mit Händlern" for n in sorted(set(wiki) - set(STADT_ANGEBOT))]


def fakten_runen() -> list[str]:
    seiten, out = spieldaten.daten().get("seiten") or {}, []
    for seite, name, soll in RUNEN_IM_WISSEN:
        ist = [e[-1] for teil in ("sockel", "essenz") for e in (seiten.get(seite) or {}).get(teil, []) if e[0] == name]
        if soll not in ist:
            out.append(f"{name}: im Wissen {soll}, laut Daten {' oder '.join(ist) or 'nicht mehr vorhanden'}")
    return out


def _fakten_seite(name: str) -> str:
    time.sleep(spieldaten.PAUSE_S)
    return spieldaten.holen(name)


def _ohne_artikel(ort: str) -> str:
    return re.sub(r"^The ", "", ort).strip().lower()


_QUEST_WORTE = {"Kälte": "Cold Resistance", "Feuer": "Fire Resistance", "Blitz": "Lightning Resistance", "Chaos": "Chaos Resistance",
                "Spirit": "Spirit", "Leben": "maximum Life", "Charm": "Charm Slot", "Stun": "Stun Threshold",
                "Maximum Mana": "maximum Mana", "Mana Recovery": "Mana Recovery", "Armour, Evasion": "Armour, Evasion and Energy Shield"}


def _quests_zum_pruefen() -> list[dict]:
    """Die Quest-Liste dieses Profils (sie kann Einträge aus dem Guide enthalten), sonst die Vorlage."""
    return lies_char().get("quests") or lies_json(charaktere.VORLAGE / "quests.json", [])


def fakten_quests() -> list[str]:
    """Belohnungen mit Zahl (Resis, Spirit, Leben …) gegen die Quest-Liste; Passivpunkte nennt die Quelle ohne Ort."""
    t = _fakten_seite("Quest")
    i = t.find('id="QuestChoicePassive"')
    liste = [(spieldaten.klartext(" / ".join(re.findall(r'class="implicitMod">(.*?)</div>', s, re.S))),
              spieldaten.klartext(" ".join(re.findall(r'class="text-secondary">(.*?)</div>', s, re.S))).lower())
             for s in t[i:t.find('class="tab-pane', i + 40)].split('<div class="col">')[1:]]
    if len(liste) < 15:
        raise RuntimeError("Quest-Liste ist anders aufgebaut")
    out = []
    for q in _quests_zum_pruefen():
        m = re.search(r"\+?\s*(\d+)\s*%?", q.get("belohnung") or "")
        wort = next((e for d, e in _QUEST_WORTE.items() if d in (q.get("belohnung") or "")), None)
        wo = [w for w, ort in liste if q.get("gebiet") and _ohne_artikel(q["gebiet"]) in ort]
        if m and wort and wo and not any(wort.lower() in w.lower() and re.search(rf"(?<!\d){m.group(1)}(?!\d)", w) for w in wo):
            passend = [w for w in wo if wort.lower() in w.lower()] or wo
            out.append(f"{q['name']}: App „{q['belohnung']}“, laut Daten gibt es dort {' oder '.join(dict.fromkeys(w for w in passend if w))}")
    return out


def fakten_orte() -> list[str]:
    """Stadt-Level und Gebietsnamen der Quests gegen die Gebietslisten der Akte."""
    stufe, out = {}, []
    for akt in range(1, 7):
        t = _fakten_seite(f"Act_{akt}")
        for r in re.findall(r"<tr[^>]*>(.*?)</tr>", t, re.S):
            z = [spieldaten.klartext(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", r, re.S)]
            m = re.match(r"(\d+)\b", z[1]) if len(z) >= 2 else None  # hinter dem Level stehen Symbole
            if m and 0 < int(m.group(1)) <= 100:
                stufe.setdefault(_ohne_artikel(z[0]), int(m.group(1)))
    if len(stufe) < 60:
        raise RuntimeError(f"nur {len(stufe)} Gebiete gefunden, Seitenaufbau geändert?")
    for stadt, (_, _, ilvl) in STADT_ANGEBOT.items():
        ist = stufe.get(_ohne_artikel(stadt))
        if ist and ist != ilvl:
            out.append(f"{stadt}: App Level {ilvl}, laut Daten {ist}")
    return out + [f"{q['name']}: Gebiet „{q['gebiet']}“ gibt es laut Daten nicht" for q in _quests_zum_pruefen()
                  if q.get("gebiet") and q.get("akt", 9) <= 6 and "Punkte" not in (q.get("belohnung") or "") and _ohne_artikel(q["gebiet"]) not in stufe]


def fakten_waystones() -> list[str]:
    """Passt jede Waystone-Regel noch auf einen echten Mod? Neue oder geänderte Mods seit der letzten Prüfung melden."""
    t = _fakten_seite("Waystones")
    i = t.find('id="WaystonesMods"')
    mods = sorted({re.sub(r"\((\d+(?:\.\d+)?)-\d+(?:\.\d+)?\)", r"\1", spieldaten.klartext(z[-1]))
                   for z in (re.findall(r"<td[^>]*>(.*?)</td>", r, re.S) for r in re.findall(r"<tr[^>]*>(.*?)</tr>", t[i:], re.S))
                   if len(z) >= 3 and spieldaten.klartext(z[1]) in ("Prefix", "Suffix")})
    if len(mods) < 30:
        raise RuntimeError("Liste der Waystone-Mods ist anders aufgebaut")
    out = [f"Regel „{r[2]}“ passt auf keinen Mod mehr" for r in endgame.WAYSTONE_REGELN if not any(re.search(r[0], m, re.I) for m in mods)]
    alt = spieldaten.stand().get("waystone_mods")
    spieldaten.stand_setzen(waystone_mods=mods)
    if alt and (neu := [m for m in mods if m not in alt]):
        out += [f"neuer oder geänderter Waystone-Mod: {m}" for m in neu[:10]]
    return out


def fakten_knochen() -> list[str]:
    """Grenzen der Desecration-Knochen: höchstes Item-Level für Gnawed, niedrigste Mod-Stufe für Ancient."""
    out = []
    for seite, muster, soll in (("Gnawed_Rib", r"Maximum Item Level\s*:\s*(\d+)", spieldaten.GNAWED_BIS),
                                ("Ancient_Rib", r"Minimum Modifier Level\s*:\s*(\d+)", spieldaten.ANCIENT_AB)):
        t = spieldaten.klartext(_fakten_seite(seite))
        if "Desecrates a Rare" not in t:
            raise RuntimeError(f"Seite {seite} ist anders aufgebaut")
        m = re.search(muster, t)
        if not m or int(m.group(1)) != soll:
            out.append(f"{seite.replace('_', ' ')}: App {soll}, laut Daten {m.group(1) if m else 'keine Grenze'}")
    return out


def fakten_baum() -> list[str]:
    import urllib.request
    url = "https://api.github.com/repos/grindinggear/poe2-skilltree-export/tags"
    with urllib.request.urlopen(urllib.request.Request(url, headers=WIKI_UA), timeout=15) as r:
        namen = [x["name"] for x in json.loads(r.read())]
    zahl = lambda v: tuple(int(x) for x in re.findall(r"\d+", v))  # noqa: E731
    neu = [n for n in namen if re.fullmatch(r"\d+(\.\d+)+", n) and zahl(n) > zahl(baum.VERSION)]
    return [f"GGG hat Version {max(neu, key=zahl)} veröffentlicht, die App nutzt {baum.VERSION}"] if neu else []


FAKTEN = [("Händler und Städte", "poe2wiki.net", fakten_haendler), ("Runen und Essenzen im Wissen", "poe2db.tw", fakten_runen),
          ("Quest-Belohnungen", "poe2db.tw", fakten_quests), ("Städte und Gebiete", "poe2db.tw", fakten_orte),
          ("Regeln für Waystones", "poe2db.tw", fakten_waystones), ("Desecration-Knochen", "poe2db.tw", fakten_knochen),
          ("Passivbaum", "GGG", fakten_baum)]


def fakten_pruefen() -> list[dict]:
    """[{"thema", "quelle", "ok": True/False/None, "punkte"}]; None = gerade nicht prüfbar."""
    out = []
    for thema, quelle, f in FAKTEN:
        try:
            punkte = f()
            out.append({"thema": thema, "quelle": quelle, "ok": not punkte, "punkte": punkte[:20]})
        except Exception as e:  # noqa: BLE001 - eine Quelle darf die anderen nicht aufhalten
            out.append({"thema": thema, "quelle": quelle, "ok": None, "punkte": [f"nicht prüfbar: {str(e)[:200]}"]})
    spieldaten.stand_setzen(fakten=out, fakten_zeit=jetzt())
    return out


def spieldaten_kurz() -> dict:
    s = spieldaten.stand()
    return {"geprueft": s.get("geprueft"), "warnungen": len(s.get("abweichungen") or []) + len(s.get("betroffen") or [])
            + sum(1 for f in s.get("fakten") or [] if f["ok"] is False), **(STATUS.get("spieldaten") or {"laeuft": False})}


def pruef_schleife() -> None:
    """Alle 6 Stunden: fehlende Bilder, Patch Notes im Wiki, danach bei Bedarf die Spieldaten."""
    while True:
        bilder_laden()
        patch_wiki_pruefen()
        grund = spieldaten.ist_faellig(patch_schluessel())
        if grund:
            spieldaten_laden(grund)
        time.sleep(6 * 3600)


# --- Claude ------------------------------------------------------------------------------------

SYSTEM_CHECK = (
    "Du bist der Path-of-Exile-2-Ausrüstungs-Companion für genau diesen Charakter und arbeitest in einer "
    "lokalen Armory-App. Antworte auf Deutsch in knappem Markdown, ohne Einleitung. Die App hat Summen, "
    "Resistenzen pro Akt und Attribut-Anforderungen bereits korrekt berechnet: übernimm diese Zahlen, rechne "
    "sie nicht neu. Maßgeblich ist immer der aktuelle Stand der App (getragene Ausrüstung, Charakter, Lager). "
    "Der Verlauf ist datiert und beschreibt Vergangenes. Bei Widersprüchen gilt der App-Stand, "
    "ohne dass du darauf hinweist. Wenn du bei einer Spielmechanik unsicher bist, sag das statt zu raten.\n"
    "Feste Regeln, immer gleich anwenden (gleicher Stand = gleiches Urteil):\n"
    "1. Zahlen nur von der App: „Vergleich der App“, Charakter, Resis pro Akt, Anforderungen, Flask-/Charm-Werte, "
    "Waffen-DPS, „Weitere Werte“, Waystone-Einschätzung, „Mod-Stufen“, „Essenzen, Runen und Knochen aus dem Lager“. Nichts nachrechnen, "
    "nichts schätzen; fehlt eine Zahl, sag das. Nenne keine Crafting-Wahrscheinlichkeiten, die Gewichte sind nicht bekannt.\n"
    "2. **Anlegen**: laut App-Vergleich besser bei den Prioritäten des Builds (Wissen) und keine WARNUNG der App, "
    "oder du sagst ausdrücklich, wie die Warnung aufgelöst wird (z. B. Resi durch ein aufbewahrtes Item).\n"
    "3. **Aufheben**: jetzt nicht besser, aber absehbar nützlich (Level-Anforderung, nächster Akt, gute Crafting-Basis, "
    "Ersatz für eine Schwachstelle). **Craften**: mit Währung aus dem Lager realistisch zu verbessern, Schritte nennen. "
    "**Weg**: alles andere.\n"
    "4. Steht ein früheres Urteil von dir dabei, bleib dabei, solange sich die App-Zahlen nicht geändert haben. "
    "Weichst du ab, nenne in einem Halbsatz, was sich geändert hat.\n"
    "5. Weichst du von einer Einschätzung der App ab (z. B. Waystone rot/gelb), begründe das kurz."
)


def einstellungen_datei() -> Path:
    return BASIS / charaktere.EINSTELLUNGEN  # gilt für alle Profile


ki.einstellungen_datei = einstellungen_datei


# --- Sprache der Oberfläche -------------------------------------------------------------------------------------------
# Standard ist Englisch. Jede Sprache ist eine Datei in static/languages/, nur Deutsch steht als Schlüssel im Code. Texte des Servers übersetzt die Anzeige
# (static/sprache.js). In welcher Sprache die KI schreibt und wie die App das liest, regelt uebersetzung.py.

_SPRACHE: str | None = None
sprachen_liste = uebersetzung.liste


def sprache() -> str:
    """Eingestellte Sprache. Standard ist Englisch, umstellen lässt sie sich schon in der Einrichtung."""
    global _SPRACHE
    if _SPRACHE is None:
        da = [s["code"] for s in sprachen_liste()]
        code = ki._lies().get("sprache")
        if not code:
            code = uebersetzung.STANDARD
        _SPRACHE = code if code in da else "de"
        uebersetzung.aktivieren(_SPRACHE)
    return _SPRACHE


def sprache_setzen(code: str) -> None:
    global _SPRACHE
    if code not in [s["code"] for s in sprachen_liste()]:
        raise RuntimeError("Unbekannte Sprache.")
    with ki._SPERRE:
        ki._schreib({**ki._lies(), "sprache": code})
    _SPRACHE = code
    uebersetzung.aktivieren(code)


def sprache_fuer_seite() -> bytes:
    code = sprache()
    liste = sorted(sprachen_liste(), key=lambda x: x["code"] != uebersetzung.STANDARD)  # Standard zuerst
    daten = {"code": code, "liste": liste, "katalog": None if code == "de" else uebersetzung.katalog(code)}
    return json.dumps(daten, ensure_ascii=False).replace("</", "<\\/").encode("utf-8")


_KURZ = threading.local()  # was kontext() für kleine Modelle weggelassen hat


def frag_ki(prompt: str, system: str = SYSTEM_CHECK, bild: Path | None = None, timeout: int = 300, json_antwort: bool = False) -> dict:
    """Eine Frage an die gewählte KI (Anbieter und Modell: Berater → KI)."""
    with LOCK:
        STATUS["ki_aktiv"] = STATUS.get("ki_aktiv", 0) + 1  # solange läuft, kein Profilwechsel
    try:
        r = ki.fragen(prompt, system, C.dir, bild, timeout, json_antwort)
    finally:
        with LOCK:
            STATUS["ki_aktiv"] -= 1
    r["gekuerzt"], _KURZ.weg = getattr(_KURZ, "weg", []), []
    r["experimentell"] = not ki.getestet()
    return r


def char_text(z: dict) -> str:
    char, b = z["char"], z["berechnet"]
    zeilen = [f"Name: {char.get('name')} ({char.get('klasse', '')}), Level {char.get('level')}, aktuell in Akt {b['akt']}"]
    a = b["attribute"]
    zeilen.append(f"Attribute: Str {a['str']}, Dex {a['dex']}, Int {a['int']}")
    knapp = sorted((x for x in b["anforderungen"] if x["attr"] != "level"), key=lambda x: x["marge"])[:4]
    for x in knapp:
        zeilen.append(f"  Anforderung {poeitem.SLOT_LABEL[x['slot']]}: {x['braucht']} {x['attr']} (Spielraum {x['marge']})")
    for key, akt in (("resi", b["akt"]), ("resi_naechster", b["akt"] + 1)):
        r = b[key]
        zeilen.append(f"Resis in Akt {akt}: " + ", ".join(
            f"{poeitem.ELEM_NAME[e]} {r[e]['wert']} (ungekappt {r[e]['ungekappt']})" for e in poeitem.ELEMENTE))
    if b["leben_geschaetzt"]:
        zeilen.append(f"Leben (geschätzt): {b['leben_geschaetzt']}")
    s = b["summe"]
    sp = schwerpunkte()
    zeilen.append(f"Aus Ausrüstung: Leben {s.get('life', 0)}, ES {s.get('es', 0)}, Movement Speed {s.get('ms', 0)} %"
                  + (f", +Level Physical {s.get('lvl_phys', 0)}, +Level alle {s.get('lvl_all', 0)}, "
                     f"Increased Spell Damage {s.get('spell_inc', 0)} %, Cast Speed {s.get('cast_speed', 0)} %"
                     if not sp or "zauber" in sp else ""))
    modus = char.get("modus") or {}
    zeilen.append("Spielmodus: " + ("Handel mit anderen Spielern möglich" if modus.get("handel", True)
                                    else "SSF, kein Handel mit Spielern (nur Händler, eigene Drops und Crafting)")
                  + (", Hardcore: ein Tod beendet den Charakter, Verteidigung hat Vorrang" if modus.get("hardcore") else ", Softcore"))
    offen = [f"{q['name']} ({q.get('belohnung', '')})" for q in char.get("quests", [])
             if not q.get("erledigt") and q.get("akt", 0) >= b["akt"]]
    if offen:
        zeilen.append("Offene Quest-Belohnungen: " + "; ".join(offen[:8]))
    return "\n".join(zeilen)


KONTEXT_TEILE = ("wissen", "charakter", "tode", "maps", "ausruestung", "guide_gear", "skills", "baum", "aufbewahrt", "lager", "patch", "ziele", "verlauf")


# Reicht der Platz eines lokalen Modells nicht, fallen Abschnitte in dieser Reihenfolge weg. Wissen, Charakter, Ausrüstung
# und Lager bleiben immer.
KURZ_REIHE = {"verlauf": "Verlauf", "tode": "Tode", "maps": "Maps", "patch": "Patch-Stand", "guide_gear": "Guide-Ausrüstung",
              "baum": "Passivbaum", "skills": "Skills", "ziele": "Ziele", "aufbewahrt": "aufbewahrte Items"}


def ausruestung_kurz(z: dict) -> str:
    """Getragene Ausrüstung in Kurzform für Modelle mit wenig Platz: Name, Item-Level und Mods."""
    out = []
    for s, it in z["equip"].items():
        if it:
            mods = [re.sub(r"\([\d.\-]+\)", "", x) for m in it["mods"] for x in m["zeilen"] if not x.startswith("(")]
            out.append(f"- {poeitem.SLOT_LABEL.get(s, s)}: {it['name']} ({it['basis'] or it['klasse']}, Item-Level {it['ilvl'] or '?'}"
                       f"{', ' + str(it['sockel']) + ' Sockel' if it['sockel'] else ''}): " + "; ".join(mods + [r + " (Rune)" for r in it["runen"]]))
    return "\n".join(out)


def kontext(z: dict, nur: tuple[str, ...] = KONTEXT_TEILE, anteil: float = .85) -> str:
    """Alles, was die KI über den Spieler wissen muss. `nur` wählt Abschnitte für gezielte Prüfungen.

    Bei lokalen Modellen darf der Kontext höchstens `anteil` des Platzes belegen, der Rest ist für die Frage da."""
    _, roh = lies_ausruestung()
    lager = lies_lager()["items"]
    lager_txt = ", ".join(f"{n} {v.get('anzahl')}{' (geschätzt)' if v.get('geschaetzt') else ''}"
                          for n, v in sorted(lager.items())) or "unbekannt"
    teile = {
        "wissen": lambda: "# Wissen zu Build und Regeln\n" + lies(C.wissen),
        "charakter": lambda: "# Charakter (von der App berechnet)\n" + char_text(z),
        "ausruestung": lambda: "# Getragene Ausrüstung\n" + "\n\n".join(
            f"## {poeitem.SLOT_LABEL.get(s, s)}\n{t}" + (lambda x: f"\n{x}" if x else "")(spieldaten.stufen_text(z["equip"].get(s)))
            for s, t in roh.items() if t and s != "gold"),
        "tode": lambda: "# Tode (aus dem Spiel-Log; das Log nennt nicht, woran)\n" + tode_text(),
        "guide_gear": lambda: "# Ausrüstung laut Guide\n" + guide_gear_text(z["berechnet"]["akt"]),
        "maps": lambda: "# Maps (Tracker aus dem Spiel-Log)\n" + maps_text(),
        "skills": lambda: "# Skills und Supports (vom Spieler im Skill-Fenster erfasst)\n" + skills_text(z),
        "baum": lambda: ("# Passivbaum (von der App gepflegt)\nDer Spieler pflegt den Ist-Baum laufend in der App "
                         "(Screenshot oder Klicks), er ist der aktuelle Stand. Bitte nur um neues Einlesen, wenn etwas "
                         "offensichtlich nicht passt.\n" + baum_text(z)),
        "aufbewahrt": lambda: "# Aufbewahrte Items (liegen auf deinen Rat im Lager des Spielers)\n" + aufbewahrt_text(z),
        "lager": lambda: "# Lager\n" + lager_txt + (lambda x: f"\n\n{x}" if x else "")(spieldaten.wirkung_text(lager, z["equip"])),
        "patch": lambda: "# Patch-Stand (relevante Änderungen seit 1.0.0)\n" + lies(C.patch_md),
        "ziele": lambda: "# Offene Ziele des Spielers\n" + ("\n".join(
            "- " + x["text"] for x in lies_ziele()["ziele"] if not x.get("erledigt")) or "keine"),
        "verlauf": lambda: "# Verlauf (letzte Einträge, neueste zuerst)\n" + ("\n".join(verlauf_letzte(20)) or "leer"),
    }
    grenze, _KURZ.weg = ki.grenze_zeichen(), []
    if grenze:
        teile["ausruestung"] = lambda: "# Getragene Ausrüstung (Kurzform)\n" + ausruestung_kurz(z)
    texte = {k: teile[k]() for k in nur}
    for k, name in KURZ_REIHE.items() if grenze else ():
        if sum(map(len, texte.values())) <= grenze * anteil:
            break
        if texte.pop(k, None):
            _KURZ.weg.append(name)
    if grenze and _KURZ.weg:
        texte["hinweis"] = "# Hinweis der App\nAus Platzgründen fehlen hier: " + ", ".join(_KURZ.weg) + ". Triff dazu keine Aussagen."
    return "\n\n".join(texte.values())


def ki_aktion(d: dict) -> dict:
    """Einstellungen der KI aus der Oberfläche. Schlüssel kommen nur herein, nie wieder hinaus."""
    a, akt = str(d.get("anbieter") or ki.anbieter()), d.get("aktion")
    if a not in ki.ANBIETER:
        raise RuntimeError("Unbekannter Anbieter.")
    if (akt == "benutzen" or akt == "modell" and a == ki.anbieter()) and STATUS.get("ki_aktiv"):
        raise RuntimeError("Gerade läuft noch eine Anfrage. Bitte kurz warten.")  # sonst antworten zwei Modelle in einer Prüfung
    if akt in ("benutzen", "modell") and not ki.LAUF.get("laeuft"):
        ki.LAUF.clear()  # Ergebnis des letzten Tests gehört zum vorigen Modell
    if akt == "benutzen":
        if ki.bereit(a):
            raise RuntimeError(f"Noch nicht bereit: {ki.bereit(a)}")
        ki.setzen(anbieter=a)
    elif akt == "modell":
        ki.modell_setzen(a, str(d.get("modell") or ""))
    elif akt == "schluessel":
        ki.schluessel_setzen(a, str(d.get("schluessel") or ""))
    elif akt == "url":
        ki.adresse_setzen(str(d.get("url") or ""))
    elif akt == "kontext":
        if d.get("kontext") not in ki.KONTEXT_STUFEN:
            raise RuntimeError("Unbekannte Kontextlänge.")
        ki.setzen(kontext=d["kontext"])
    elif akt in ("abo_installieren", "abo_anmelden", "abo_pruefen"):
        if ki.ANBIETER[a]["art"] != "abo":
            raise RuntimeError("Dieser Anbieter läuft nicht über ein Abo.")
        {"abo_installieren": ki.ki_abo.installieren, "abo_anmelden": ki.ki_abo.anmelden}.get(akt, lambda x: ki.ki_abo.fehlt(x, frisch=True))(a)
    elif akt == "modelle":
        return {"modelle": ki.modelle(a)}
    elif akt == "ollama_starten":
        ki.ollama_starten()
    elif akt == "ollama_laden":
        ki.ollama_laden(str(d.get("modell") or ""))
    elif akt == "testen":
        ki_testen()
    else:
        raise RuntimeError("Unbekannte Aktion.")
    return {**ki.uebersicht(), "ollama": ki.ollama_status()}


def ki_testen() -> None:
    """Eignungstest für das gewählte Modell, im Hintergrund."""
    if ki.LAUF.get("laeuft"):
        raise RuntimeError("Es läuft schon ein Download oder Test.")
    if ki.bereit():
        raise RuntimeError(f"Noch nicht bereit: {ki.bereit()}")
    ki.LAUF.clear()
    ki.LAUF.update(laeuft=True, art="test", text="Eignungstest startet", prozent=0)

    def lauf() -> None:
        with LOCK:
            STATUS["ki_aktiv"] = STATUS.get("ki_aktiv", 0) + 1
        try:
            e = ki.eignungstest(SYSTEM_CHECK, check_auftrag(False, False, False), STATIC / "ki-test.png", C.dir)
            ki.LAUF.update(laeuft=False, text=f"Eignungstest {ki.anzeige_name()}: {e['bestanden']} von {e['gesamt']} bestanden", prozent=100)
        except Exception as e:  # noqa: BLE001 - Meldung geht an die Oberfläche
            ki.LAUF.update(laeuft=False, fehler=f"Eignungstest abgebrochen: {e}"[:300])
        finally:
            with LOCK:
                STATUS["ki_aktiv"] -= 1
    threading.Thread(target=lauf, daemon=True).start()


def ki_verlauf(titel: str, antwort: str) -> None:
    teile = titel.split(" · ")  # „Check: …“ bleibt: Daran erkennt ki_empfehlung() die Prüfung eines einzelnen Items
    titel = " · ".join(x if x.startswith("Check: ") else uebersetzung.ls(x) for x in teile) if titel.startswith("Check: ") else uebersetzung.ls(titel)
    with LOCK, open(C.ki, "a", encoding="utf-8") as f:
        f.write(f"## {jetzt()} · {titel}\n\n{antwort.strip()}\n\n")


def waystone_text(w: dict) -> str:
    """Einschätzung der App zu einem Waystone, für Claude."""
    z = [f"Waystone-Einschätzung der App: {w['urteil']} (Tier {w['tier'] or '?'}, {w['rot']} rot, {w['gelb']} gelb)."]
    z += [f"  {'ROT' if m['stufe'] == 'rot' else 'GELB'}: {m['text']} ({m['grund']})" for m in w["mods"] if m["stufe"]]
    if w["boni"]:
        z.append("  Boni: " + ", ".join(f"{k} {v}" for k, v in w["boni"].items()))
    return "\n".join(z)


def item_daten_text(item: dict | None, lager: dict, equip: dict, level: int) -> str:
    """Mod-Stufen und passende Essenzen/Runen zu einem Item, für Claude. Runen nur, wenn der Lager-Abschnitt sie nicht schon nennt."""
    runen = bool(item) and (item.get("sockel") or 0) > 0 and item["klasse"] not in {x["klasse"] for x in equip.values() if x}
    teile = [spieldaten.basis_text(spieldaten.bessere_basis(item, level)), spieldaten.stufen_text(item),
             spieldaten.crafting_text(item, lager, runen)] if item else []
    return "".join("\n" + x for x in teile if x)


def check_auftrag(markt: bool, aufbewahrt: bool, crafts: bool) -> str:
    """Die Regeln für eine Beute-Prüfung. Auch der Eignungstest für KI-Modelle benutzt genau diesen Text."""
    return (
        "# Auftrag\nBewerte die folgenden Items (Drops oder Händlerware). Für jedes brauchbare Item: erste Zeile "
        "fett das Urteil (**Anlegen**, **Kaufen**, **Craften**, **Aufheben** oder **Weg**), danach 1–3 kurze "
        "Stichpunkte mit Grund. Beim Craften nenne konkrete Schritte mit Orbs, Runen oder Essenzen aus dem Lager. "
        "Fasse alles Unbrauchbare am Ende in einer Zeile **Weg:** zusammen (Items mit Sockel oder Qualität: "
        "zerlegen). Achte besonders auf Attribut-Fallen und auf die Resis im nächsten Akt.\n"
        "Items mit „(Händlerware)“ liegen beim Händler und kosten Gold: Urteil **Kaufen** (auch zum Craften) oder **Weg**. "
        "Alle anderen hat der Spieler schon: nie **Kaufen**.\n"
        + ("Items mit „(Markt, Preis …)“ bietet ein anderer Spieler an: Urteil **Kaufen** oder **Weg** (= nicht kaufen). "
           "Wäge die Verbesserung laut App-Vergleich gegen den Preis ab: Preis, Bestand und Bezahlbarkeit stehen beim Item "
           "(von der App berechnet). Nicht bezahlbar heißt **Weg**, außer du nennst einen konkreten Weg zur Währung. Achte auf "
           "Währung, die für Ziele reserviert ist. Marktwerte kennst du nicht: schätze keinen Marktpreis und sag nicht, ob der "
           "Preis „günstig“ ist, sondern ob der Kauf für diesen Charakter lohnt.\n" if markt else "")
        + "Waystones (Item Class: Waystones): Urteil **Laufen**, **Umrollen** (womit genau) oder **Weg**; nenne die Mods, "
        "die für diesen Build gefährlich sind, und was die Boni (Quantity, Rarity, Pack Size) bringen.\n"
        + ("Unter „Aufbewahrte Items“ steht, was der Spieler auf deinen Rat im Lager hat. Vergleiche die neuen Items auch "
           "damit: Ist ein neues Item besser, sag, welches aufbewahrte dann weg kann. Sollte ein aufbewahrtes Item jetzt "
           "angelegt werden, sag das ebenfalls.\n" if aufbewahrt else "")
        + ("Hat ein Item einen Craft-Hinweis, sag zuerst, ob der Craft sein Ziel erreicht hat (Vorher → Nachher), "
           "und dann, was jetzt sinnvoll ist: anlegen, weiter craften (womit genau) oder aufgeben. Bedenke: Der Lagerbestand "
           "ist von vor dem Craft, die verbrauchte Währung fehlt dort noch.\n" if crafts else "") + "\n"
    )


def ki_check(ids: list[str]) -> dict:
    z = zustand()
    z["lager"] = lies_lager()["items"]
    drops = [d for d in lies_drops() if not ids or d["id"] in ids]
    if not drops:
        raise RuntimeError("Keine Drops zum Prüfen.")
    bloecke, crafts, maerkte = [], [], []
    archiv = archivierte_drops()
    for i, d in enumerate(drops, 1):
        item = poeitem.parse(d["text"])
        markt = markt_info(item)
        v = poeitem.vergleich(item, z["equip"], z["char"], d["haendler"] is not None or bool(markt)) if item else {"kategorie": "?", "hinweise": [], "varianten": []}
        wo = (f" (Markt, Preis {markt['anzeige']})" if markt else
              (" (Händlerware" + (f" bei {d['haendler']}" if d["haendler"] else "") + ")") if d["haendler"] is not None else "")
        block = (f"## Item {i}: {item['name'] if item else '?'}{wo}\n```\n{d['text']}\n```\n"
                 f"Vergleich der App:\n{poeitem.vergleich_text(item, v) if item else ''}")
        if markt:
            block += "\n" + markt_text(markt)
            maerkte.append(item["name"])
        block += item_daten_text(item, z["lager"], z["equip"], int(z["char"].get("level") or 1))
        if item and endgame.ist_waystone(item):
            block += "\n" + waystone_text(endgame.waystone_check(item, schwerpunkte()))
        frueher = ki_empfehlung(item["name"]) if item else ""
        if frueher and frueher[1:17] >= d["zeit"][:16]:  # nach dem Kopieren dieses Drops gefallen, also zu genau diesem Item
            block += f"\n\nDein früheres Urteil zu genau diesem Item {frueher[:900]}"
        h = craft_herkunft(d, z["equip"], archiv) if item and not markt else None
        if h:
            crafts.append(item["name"])
            if h["art"] == "archiv":
                block += (f"\n\n**Craft-Hinweis der App:** Gleiche Basis und gleiches Item-Level wie „{h['name']}“, "
                          f"das um {h['zeit'][11:16]} archiviert wurde. Das ist mit ziemlicher Sicherheit dasselbe Item nach "
                          f"einem Craft. Vorher:\n```\n{h['text']}\n```")
                empf = ki_empfehlung(h["name"])
                if empf:
                    block += f"\nDeine Empfehlung zu diesem Item damals {empf}"
            else:
                block += (f"\n\n**Craft-Hinweis der App:** Gleiche Basis und gleiches Item-Level wie dein getragenes Item "
                          f"„{h['name']}“ ({poeitem.SLOT_LABEL.get(h['slot'], h['slot'])}). Vermutlich ist es dieses Item nach "
                          f"einem Craft. Vorher steht es oben unter „Getragene Ausrüstung“.")
        bloecke.append(block)
    auftrag = check_auftrag(bool(maerkte), bool(lies_aufbewahrt()), bool(crafts))
    r = None
    grenze = ki.grenze_zeichen()
    kon = kontext(z, anteil=.6)
    weg = list(_KURZ.weg)
    if not grenze:
        r = frag_ki(kon + "\n\n" + auftrag + "\n\n".join(bloecke))
    else:  # kleine lokale Modelle verwechseln mehrere Items miteinander: jedes einzeln fragen, die Überschrift setzt die App
        namen = [(poeitem.parse(d["text"]) or {}).get("name", "?") for d in drops]
        teile, unklar = [], []
        for n, b in zip(namen, bloecke):
            r = frag_ki(kon + "\n\n" + auftrag + ki.einzeln(b))
            text = re.sub(rf"^\s*(?:[#*\s]|Item \d+:?)*{re.escape(n)}[*:\s]*\n", "", r["antwort"]).strip()
            teile.append((f"### {n}\n{text}", r["dauer_ms"] or 0))
            u = _URTEIL.search(text)
            if not u or uebersetzung.kanonisch(u.group(1)) not in ki.erlaubte_urteile(b):
                unklar.append(n)
        r = {**r, "antwort": "\n\n".join(x for x, _ in teile), "dauer_ms": sum(ms for _, ms in teile), "gekuerzt": weg}
        if unklar:
            r["antwort"] += f"\n\n_{uebersetzung.wort('Kein gültiges Urteil zu:')} " + ", ".join(unklar) + "_"
    titel = "Check: " + ", ".join((poeitem.parse(d["text"]) or {}).get("name", "?") for d in drops[:4]) + \
            (f" (+{len(drops) - 4})" if len(drops) > 4 else "")
    if crafts:
        titel += " · Craft-Ergebnis: " + ", ".join(crafts)
    ki_verlauf(titel, r["antwort"])
    return r


def ki_aufbewahrt() -> dict:
    """Nur die aufbewahrten Items: gegen die getragene Ausrüstung und mit der Währung im Lager."""
    items = lies_aufbewahrt()
    if not items:
        raise RuntimeError("Es sind keine Items aufbewahrt.")
    z = zustand()
    namen = [(poeitem.parse(a["text"]) or {}).get("name", "?") for a in items]
    auftrag = (
        "# Auftrag: Aufbewahrte Items prüfen\nPrüfe nur die aufbewahrten Items gegen die getragene Ausrüstung und das "
        "Lager. Für jedes Item eine Überschrift `### <Name>`, darunter fett das Urteil (**Anlegen**, **Craften**, "
        "**Aufheben** = weiter im Lager lassen, oder **Weg**) und 1–2 Stichpunkte:\n"
        "- Wird es noch gebraucht, oder ist das getragene Item inzwischen besser?\n"
        "- Lohnt sich (weiteres) Craften, und womit genau aus dem Lager? Halte dich an die Crafting-Regeln im Wissen.\n"
        "- Schlägt es ein getragenes Item: statt welchem, und was ändert sich (Resis jetzt und im nächsten Akt, Leben, "
        "Attribut-Anforderungen)?\n"
        "Kein Gesamtüberblick, keine anderen Themen. Am Ende eine Zeile **Weg:** mit allem, was raus kann (oder „nichts“).\n"
    )
    r = frag_ki(kontext(z, ("wissen", "charakter", "ausruestung", "guide_gear", "aufbewahrt", "lager", "patch")) + "\n\n" + auftrag)
    ki_verlauf("Aufbewahrte prüfen: " + ", ".join(namen[:4]) + (f" (+{len(namen) - 4})" if len(namen) > 4 else ""),
               r["antwort"])
    return r


def ki_gesamt() -> dict:
    """Ohne neue Drops alles neu bewerten: aufbewahrte Items, Ausrüstung, Passivbaum, Währung, Ziele."""
    z = zustand()
    auf = lies_aufbewahrt()
    auftrag = (
        "# Auftrag: Gesamt-Check\nEs gibt keine neuen Drops. Prüfe den aktuellen Stand komplett neu, mit allem, was oben "
        "steht: getragene Ausrüstung, aufbewahrte Items, Lager mit Währung, Passivbaum (Ist und Ziel), offene Ziele und "
        "Patch-Stand. Gliedere so:\n"
        + ("1. **Aufbewahrte Items:** pro Item eine Überschrift `### <Name>`, darunter fett das Urteil (**Anlegen**, "
           "**Craften**, **Aufheben** = weiter im Lager lassen, oder **Weg**) und 1–2 Stichpunkte. Beim Craften konkrete "
           "Schritte mit Währung aus dem Lager.\n" if auf else "1. **Aufbewahrte Items:** Es sind keine aufbewahrt, Abschnitt weglassen.\n")
        + "2. **Ausrüstung:** die größten Schwachstellen (Resis jetzt und im nächsten Akt, Leben, Attribut-Anforderungen) "
          "und womit du sie behebst (Lager, aufbewahrte Items, Craften).\n"
          "3. **Passivbaum:** Abweichungen vom Ziel, die nächsten Punkte, und ob sich Umskillen lohnt.\n"
          "4. **Währung:** was du jetzt einsetzen und was du sparen solltest.\n"
          "5. **Als Nächstes:** 1–3 konkrete Schritte, nach Wichtigkeit.\n"
          "Knapp bleiben. Abschnitte ohne Handlungsbedarf mit einem Satz abhaken.\n"
    )
    r = frag_ki(kontext(z) + "\n\n" + auftrag)
    ki_verlauf("Gesamt-Check", r["antwort"])
    return r


def ki_frage(frage: str) -> dict:
    z = zustand()
    r = frag_ki(kontext(z) + "\n\n# Frage des Spielers\n" + frage.strip())
    ki_verlauf("Frage: " + frage.strip()[:80], r["antwort"])
    return r


def neuester_screenshot() -> Path | None:
    """Neuester Screenshot aus dem Windows-Screenshot-Ordner oder direkt im Charakter-Ordner.
    Die Bilder unter bilder\\ (Skilltree, Lager …) werden bewusst nicht genommen, nur als Notlösung
    das zuletzt übernommene Charakterfenster."""
    kandidaten = []
    for d in (C.dir, Path.home() / "Pictures" / "Screenshots"):
        if d.exists():
            kandidaten += [p for p in d.iterdir() if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg")]
    if kandidaten:
        return max(kandidaten, key=lambda p: p.stat().st_mtime)
    alt = C.bilder / "characterfenster.png"
    return alt if alt.exists() else None


def ki_screenshot() -> dict:
    quelle = neuester_screenshot()
    if not quelle:
        raise RuntimeError("Kein Screenshot gefunden.")
    C.bilder.mkdir(exist_ok=True)
    ziel = C.bilder / "_einlesen.png"
    shutil.copy2(quelle, ziel)
    prompt = (
        "Das Bild sollte das Charakterfenster aus "
        "Path of Exile 2 sein. Antworte ausschließlich mit einem JSON-Objekt, ohne Text davor oder danach:\n"
        '{"ist_charakterfenster": true, "level": 0, "ort": "", "akt": null, "leben": 0, "es": 0, "mana": 0, '
        '"spirit": 0, "str": 0, "dex": 0, "int": 0, "armour_pct": 0, "evasion_pct": 0, "block_pct": 0, '
        '"resi": {"fire": 0, "cold": 0, "lightning": 0, "chaos": 0}, '
        '"resi_ungekappt": {"fire": 0, "cold": 0, "lightning": 0, "chaos": 0}}\n'
        "resi_ungekappt ist der Wert in Klammern. Akt aus dem Ort: Clearfell Encampment = 1, The Ardura Caravan = 2, "
        "Ziggurat Encampment = 3, Kingsmarch = 4, sonst null. Ist es kein Charakterfenster, setze "
        "ist_charakterfenster auf false."
    )
    r = frag_ki(prompt, system="Du liest Werte aus einem Screenshot und antwortest nur mit JSON.", bild=ziel, json_antwort=True)
    m = re.search(r"\{.*\}", r["antwort"], re.S)
    if not m:
        raise RuntimeError("Die KI hat keine Werte geliefert: " + r["antwort"][:300])
    werte = json.loads(m.group(0))
    return {"werte": werte, "quelle": str(quelle), "bild": "images/_einlesen.png"}


# --- Skills und Supports -----------------------------------------------------------------------

def gem_art(item: dict | None) -> str | None:
    """'skill', 'support' oder None. Ungeschliffene Gems sind Währung und zählen nicht."""
    k = (item or {}).get("klasse", "")
    if not k.endswith("Gems") or "Uncut" in k:
        return None
    return "support" if k == "Support Gems" else "skill"


def lies_skills() -> dict:
    d = lies_json(C.skills, {})
    d.setdefault("skills", [])
    d.setdefault("waffe", {}).setdefault("supports", [])
    return d


def gem_daten(text: str) -> dict:
    """Level, Qualität, Support-Sockel, Anforderungen, Tags, Farbe und Wirkung aus einem kopierten Gem."""
    t = (text or "").replace("\r\n", "\n").strip()
    it = poeitem.parse(t) or {}
    teile = [[z.strip() for z in s.strip().split("\n") if z.strip()] for s in re.split(r"^-{8}\s*$", t, flags=re.M)]

    def such(muster):
        m = re.search(muster, t, re.M)
        return m.group(1) if m else None

    sup_attr = [a.lower() for _, a in re.findall(r"\+(\d+) (Str|Dex|Int)", such(r"^Support Requirements: (.+)$") or "")]
    anf = it.get("anforderungen", {})
    if sup_attr:
        farbe = sup_attr[0]
    else:
        at = {a: anf.get(a, 0) for a in ("str", "dex", "int")}
        farbe = max(at, key=at.get) if any(at.values()) else None
    sockel = such(r"^Sockets: (.+)$")
    wirkung = [z for s in teile[3:] if s and not s[0].startswith(("Place into", "Category:"))
               for z in s if not z.startswith("Sockets:")]
    return {"name": it.get("name") or "?", "tags": teile[1][0] if len(teile) > 1 and teile[1] else "",
            "level": int(such(r"^(\d+) Levels? from Gem") or such(r"^Level: (\d+)") or 0) or None,
            "qualitaet": int(such(r"^Quality: \+(\d+)%") or 0) or None,
            "sockel": len(sockel.split()) if sockel else 0, "anforderungen": anf, "farbe": farbe, "wirkung": wirkung[:8]}


_LEVEL_MOD = re.compile(r"^\+(\d+) to Level of all (?:(.+?) )?Skills$")


def level_boni(equip: dict) -> list[tuple[int, list[str]]]:
    """„+2 to Level of all Physical Spell Skills“ aus der Ausrüstung: (2, ["physical", "spell"])."""
    boni = []
    for it in equip.values():
        for z in (it or {}).get("text", "").replace("\r\n", "\n").split("\n"):
            z = re.sub(r"\(-?[\d.]+-[\d.]+\)", "", z.strip())
            z = re.sub(r"\s*\((?:implicit|enchant|rune|desecrated|fractured|crafted|augmented)\)$", "", z)
            m = _LEVEL_MOD.match(z)
            if m:
                boni.append((int(m.group(1)), (m.group(2) or "").lower().split()))
    return boni


def gem_level_bonus(tags: str, boni: list[tuple[int, list[str]]]) -> int:
    """Wie im Spiel: Ein Bonus zählt, wenn der Gem alle Tags der Kategorie hat (Physical + Spell …)."""
    t = {x.strip().lower() for x in tags.split(",")}
    return sum(n for n, kat in boni if all(k in t for k in kat))


def gem_anforderungen() -> list[dict]:
    """Attribut-Anforderungen der erfassten Skill-Gems, für die Attribut-Fallen-Prüfung."""
    if C is None or not C.skills.exists():
        return []
    return [{"name": s["name"], "anforderungen": gem_daten(s["text"])["anforderungen"]}
            for s in lies_skills()["skills"] if s.get("text")]


def waffen_skill(equip: dict) -> str:
    w = equip.get("weapon")
    if not w:
        return "Punch"
    for s in w.get("skills", []):
        return re.sub(r"^Level \d+\s+", "", s)
    return f"Standardangriff ({w['name']})"


def gem_erfassen(item: dict, text: str) -> str:
    """Skill-Gem: Gruppe anlegen oder aktualisieren und als Ziel merken. Support: zur Ziel-Gruppe.
    Nach einem (erneut) kopierten Skill ersetzen die folgenden Supports dessen alte."""
    text = text.replace("\r\n", "\n").strip()
    with LOCK:
        d = lies_skills()
        if gem_art(item) == "support":
            z = STATUS.get("gem_ziel")
            gruppe = None
            if z:
                gruppe = d["waffe"] if z["id"] == "waffe" else next((s for s in d["skills"] if s["id"] == z["id"]), None)
            if gruppe is None:
                return "nicht zugeordnet: erst den Skill kopieren"
            if z.get("neu"):
                gruppe["supports"] = []
                z["neu"] = False
            gruppe["supports"] = [s for s in gruppe["supports"] if s["name"] != item["name"]]
            gruppe["supports"].append({"name": item["name"], "text": text, "erfasst": jetzt()})
            ziel = f"Support für {z['name']}"
        else:
            s = next((s for s in d["skills"] if s["name"].lower() == item["name"].lower()), None)
            if s:
                s.update({"text": text, "erfasst": jetzt()})
            else:
                s = {"id": secrets.token_hex(4), "name": item["name"], "text": text, "erfasst": jetzt(), "supports": []}
                d["skills"].append(s)
            STATUS["gem_ziel"] = {"id": s["id"], "name": s["name"], "neu": True}
            ziel = "Skill (jetzt die Supports kopieren)"
        d["geaendert"] = jetzt()
        schreib_json(C.skills, d)
        STATUS.setdefault("gem_sitzung", [])
        if item["name"] not in STATUS["gem_sitzung"]:
            STATUS["gem_sitzung"].append(item["name"])
    return ziel


def skills_antwort() -> dict:
    d = lies_skills()
    z = zustand()

    boni = level_boni(z["equip"])

    def gruppe(g: dict, name: str, waffe: bool = False) -> dict:
        info = gem_daten(g["text"]) if g.get("text") else {"name": name, "sockel": 0, "level": None, "qualitaet": None,
                                                            "anforderungen": {}, "farbe": None, "tags": "", "wirkung": []}
        info["bonus"] = gem_level_bonus(info["tags"], boni) if info.get("level") else 0
        info["gem_level"] = info["level"]
        if info["level"]:
            info["level"] += info["bonus"]  # wirksame Stufe, wie das Skill-Fenster sie zeigt
        return {"id": "waffe" if waffe else g["id"], "name": name, "waffe": waffe, "text": g.get("text"),
                "erfasst": g.get("erfasst"), "info": info,
                "supports": [{**gem_daten(s["text"]), "text": s["text"]} for s in g["supports"]]}

    gruppen = [gruppe(d["waffe"], waffen_skill(z["equip"]), True)] + [gruppe(s, s["name"]) for s in d["skills"]]
    empf = spieldaten.supports()
    for g in gruppen:
        hat = {s["name"] for s in g["supports"]}
        g["empfohlen"] = [{"stufe": st, "supports": [{"name": n, "hat": n in hat} for n in namen]}
                          for st, namen in (empf.get(g["name"]) or {}).get("stufen", [])]
    kap = {"str": 0, "dex": 0, "int": 0}
    for g in gruppen:
        for s in g["supports"]:
            if s["farbe"] in kap:
                kap[s["farbe"]] += 1
    attr = z["berechnet"]["attribute"]
    return {"gruppen": gruppen, "kapazitaet": kap, "guide": guide_vergleich(gruppen, z["berechnet"]["akt"]), "kapazitaet_max": {a: attr.get(a, 0) // 5 for a in kap},  # im Spiel: Str 54 → 10, Dex 42 → 8, Int 56 → 11
            "gem_modus": STATUS["gem_modus"], "ziel": STATUS["gem_ziel"], "geaendert": d.get("geaendert")}


_STUFE = re.compile(r"\s+(?:I|II|III|IV|V)$")


def gem_norm(name: str) -> str:
    """Für den Vergleich mit dem Guide: Stufe und „Support“ weg, klein. „Rapid Casting I“ = „Rapid Casting“."""
    return _STUFE.sub("", re.sub(r"\s+Support$", "", (name or "").strip())).lower()


def lies_guide_gems() -> dict:
    return lies_json(C.guide_gems, {"akte": {}})


def guide_gems_fuer(akt: int) -> tuple[str | None, dict | None]:
    """Guide-Gems des Akts, sonst des letzten früheren Akts, für den es welche gibt."""
    akte = lies_guide_gems().get("akte", {})
    for a in range(int(akt), 0, -1):
        if str(a) in akte:
            return str(a), akte[str(a)]
    return None, None


def guide_vergleich(gruppen: list[dict], akt: int) -> dict:
    a, g = guide_gems_fuer(akt)
    if not g:
        return {"akt": None}
    eigene = {gem_norm(x["name"]): x for x in gruppen}
    skills, fehlende_skills = [], []
    for gs in g.get("skills", []):
        n = gem_norm(gs["skill"])
        soll = {gem_norm(s): s for s in gs.get("supports", [])}
        x = eigene.get(n)
        if not x:
            fehlende_skills.append(gs["skill"])
            continue
        ist = {gem_norm(s["name"]): s["name"] for s in x["supports"]}
        skills.append({"skill": x["name"], "fehlt": [soll[k] for k in soll if k not in ist],
                       "extra": [ist[k] for k in ist if k not in soll]})
    return {"akt": a, "quelle": g.get("quelle"), "stand": g.get("stand"), "skills": skills,
            "fehlende_skills": fehlende_skills, "hinweise": g.get("hinweise") or ""}


def guide_gems_einlesen(akt: int | None, bild_b64: str | None) -> dict:
    """Claude liest die Gem-Liste aus einem Screenshot des Guides (Skill Gems eines Akts)."""
    C.bilder.mkdir(exist_ok=True)
    ziel = C.bilder / "_guide_gems.png"
    if bild_b64:
        roh = base64.b64decode(bild_b64.split(",", 1)[-1])
        if len(roh) > BAUM_BILD_MAX:
            raise RuntimeError("Das Bild ist zu groß.")
        ziel.write_bytes(roh)
        quelle = f"eingefügtes Bild vom {datetime.now():%d.%m. %H:%M}"
    else:
        q = neuester_baum_screenshot()
        if not q:
            raise RuntimeError("Kein Screenshot gefunden.")
        shutil.copy2(q, ziel)
        quelle = f"Screenshot {q.name}"
    prompt = (
        "Das Bild sollte die Skill-Gems eines Build-Guides "
        "für Path of Exile 2 zeigen (Skill-Gems mit ihren Support-Gems, oft für einen bestimmten Akt). "
        "Antworte ausschließlich mit einem JSON-Objekt, ohne Text davor oder danach:\n"
        '{"ist_gem_liste": true, "akt_im_bild": null, "skills": [{"skill": "Entangle", "supports": ["Rapid Casting"]}], '
        '"hinweise": ""}\n'
        "Namen genau wie im Bild (englisch). Nicht lesbare Namen weglassen, nichts erfinden. akt_im_bild: Zahl, wenn ein "
        "Akt-Reiter (z. B. „Act 3“) erkennbar ausgewählt ist, sonst null. Ist es keine Gem-Liste, ist_gem_liste = false."
    )
    r = frag_ki(prompt, system="Du liest Gem-Namen aus einem Screenshot und antwortest nur mit JSON.", bild=ziel, json_antwort=True)
    m = re.search(r"\{.*\}", r["antwort"], re.S)
    if not m:
        raise RuntimeError("Die KI hat nichts geliefert: " + r["antwort"][:200])
    d = json.loads(m.group(0))
    if not d.get("ist_gem_liste") or not d.get("skills"):
        raise RuntimeError("Im Bild wurde keine Gem-Liste erkannt.")
    a = int(akt or d.get("akt_im_bild") or lies_char().get("akt") or 1)
    eintrag = {"skills": [{"skill": str(s.get("skill", "")).strip(), "supports": [str(x).strip() for x in s.get("supports", []) if str(x).strip()]}
                          for s in d["skills"] if str(s.get("skill", "")).strip()],
               "hinweise": str(d.get("hinweise") or "")[:300], "quelle": quelle, "stand": jetzt()}
    with LOCK:
        gg = lies_guide_gems()
        gg.setdefault("akte", {})[str(a)] = eintrag
        schreib_json(C.guide_gems, gg)
    verlauf_eintrag(f"Guide-Gems für Akt {a} eingelesen: " + ", ".join(s["skill"] for s in eintrag["skills"][:8]))
    return {**skills_antwort(), "eingelesen": {"akt": a, "anzahl": len(eintrag["skills"])}}


def guide_gear_fuer(akt: int) -> dict | None:
    """Guide-Ausrüstung für den Akt (Schlüssel wie beim Passivbaum: 1–4, „5“ = Akte 5 & 6), sonst die des letzten früheren."""
    akte = lies_json(C.guide_gear, {"akte": {}}).get("akte", {})
    k = baum.ziel_schluessel(akt)
    for kk in ([k] if k != "ende" else []) + [str(a) for a in range(6, 0, -1)]:
        if kk in akte and (k == "ende" or int(kk) <= int(k)):
            return {"akt": kk, **akte[kk]}
    return None


def guide_gear_text(akt: int) -> str:
    g = guide_gear_fuer(akt)
    if not g:
        return "Nicht eingelesen."
    return (f"Laut Guide-Reiter {baum.ZIEL_NAMEN.get(g['akt'], g['akt'])}:\n" +
            "\n".join(f"- {s['slot']}: {s.get('item') or '?'}" + (f" — {', '.join(s['werte'])}" if s.get("werte") else "")
                      for s in g.get("slots", [])) + (f"\nHinweise: {g['hinweise']}" if g.get("hinweise") else ""))


def guide_gear_einlesen(akt: int | None, bild_b64: str | None) -> dict:
    """Claude liest die empfohlene Ausrüstung aus einem Screenshot des Guides (Bereich Equipment eines Akts)."""
    C.bilder.mkdir(exist_ok=True)
    ziel = C.bilder / "_guide_gear.png"
    if bild_b64:
        roh = base64.b64decode(bild_b64.split(",", 1)[-1])
        if len(roh) > BAUM_BILD_MAX:
            raise RuntimeError("Das Bild ist zu groß.")
        ziel.write_bytes(roh)
        quelle = f"eingefügtes Bild vom {datetime.now():%d.%m. %H:%M}"
    else:
        q = neuester_baum_screenshot()
        if not q:
            raise RuntimeError("Kein Screenshot gefunden.")
        shutil.copy2(q, ziel)
        quelle = f"Screenshot {q.name}"
    prompt = (
        "Das Bild sollte die empfohlene Ausrüstung eines "
        "Build-Guides für Path of Exile 2 zeigen (Slots mit Item-Art oder Unique und gewünschten Werten, oft für einen Akt). "
        "Antworte ausschließlich mit einem JSON-Objekt, ohne Text davor oder danach:\n"
        '{"ist_ausruestung": true, "akt_im_bild": null, "slots": [{"slot": "Waffe", "item": "Rare Staff", '
        '"werte": ["+Level of all Physical Spell Skills", "Spell Damage"]}], "hinweise": ""}\n'
        "Slots auf Deutsch (Waffe, Offhand, Helm, Brust, Handschuhe, Stiefel, Gürtel, Amulett, Ring, Charm, Flask). Item und "
        "Werte so wie im Bild (englisch). Nichts erfinden, Unlesbares weglassen. akt_im_bild: Zahl, wenn ein Akt-Reiter "
        "erkennbar ausgewählt ist (bei einem gemeinsamen Reiter „Acts 5 & 6“: 5), sonst null. Keine Ausrüstung im Bild: "
        "ist_ausruestung = false."
    )
    r = frag_ki(prompt, system="Du liest Ausrüstung aus einem Screenshot und antwortest nur mit JSON.", bild=ziel, json_antwort=True)
    m = re.search(r"\{.*\}", r["antwort"], re.S)
    if not m:
        raise RuntimeError("Die KI hat nichts geliefert: " + r["antwort"][:200])
    d = json.loads(m.group(0))
    if not d.get("ist_ausruestung") or not d.get("slots"):
        raise RuntimeError("Im Bild wurde keine Ausrüstung erkannt.")
    a = int(akt or d.get("akt_im_bild") or lies_char().get("akt") or 1)
    key = baum.ziel_schluessel(a)
    key = "6" if key == "ende" else key
    eintrag = {"slots": [{"slot": str(s.get("slot", "")).strip(), "item": str(s.get("item") or "").strip(),
                          "werte": [str(w).strip() for w in s.get("werte", []) if str(w).strip()][:8]}
                         for s in d["slots"] if str(s.get("slot", "")).strip()],
               "hinweise": str(d.get("hinweise") or "")[:300], "quelle": quelle, "stand": jetzt()}
    with LOCK:
        gg = lies_json(C.guide_gear, {"akte": {}})
        gg.setdefault("akte", {})[key] = eintrag
        schreib_json(C.guide_gear, gg)
    verlauf_eintrag(f"Guide-Ausrüstung für {baum.ZIEL_NAMEN[key]} eingelesen ({len(eintrag['slots'])} Slots)")
    return {"guide_gear": guide_gear_fuer(int(lies_char().get("akt") or 1)), "eingelesen": {"akt": baum.ZIEL_NAMEN[key], "anzahl": len(eintrag["slots"])}}


def ki_skills() -> dict:
    z = zustand()
    akt = z["berechnet"]["akt"]
    a, g = guide_gems_fuer(akt)
    guide = ("\n".join(f"- {s['skill']}: {', '.join(s['supports']) or 'keine Supports'}" for s in g["skills"])
             if g else "Für diesen Akt sind keine Guide-Gems eingelesen. Nutze das Wissen zum Build.")
    auftrag = (
        f"# Guide-Gems (Akt {a or '?'})\n{guide}\n\n# Auftrag: Skills mit dem Guide abgleichen\n"
        f"Vergleiche die erfassten Skills und Supports mit dem Guide für Akt {akt}. Pro Skill eine Überschrift "
        "`### <Skill>` und 1–3 Stichpunkte: fehlende oder falsche Supports (und womit ersetzen), ob die Stufe passt "
        "(ungeschliffene Gems im Lager nennen). Danach fehlende Skills, Support-Gem-Kapazität und Spirit. "
        "Am Ende **Als Nächstes:** mit 1–3 Schritten. Knapp bleiben."
    )
    r = frag_ki(kontext(z, ("wissen", "charakter", "ausruestung", "skills", "lager", "patch")) + "\n\n" + auftrag)
    ki_verlauf("Skills mit Guide abgeglichen", r["antwort"])
    return r


def skills_text(z: dict) -> str:
    if C is None or not C.skills.exists():
        return "Noch nicht erfasst."
    a = skills_antwort()
    k, m = a["kapazitaet"], a["kapazitaet_max"]
    zeilen = [f"Stand {a.get('geaendert') or '?'}. Support-Gem-Kapazität belegt (je Support 1 in seiner Farbe): "
              f"Str {k['str']}, Dex {k['dex']}, Int {k['int']}; Obergrenze (Attribut/5 abgerundet, wie im Spiel): "
              f"Str {m['str']}, Dex {m['dex']}, Int {m['int']}."]
    for g in a["gruppen"]:
        i = g["info"]
        if g["waffe"]:
            zeilen.append(f"## Waffen-Skill: {g['name']}")
        else:
            anf = ", ".join(f"{v} {k.title()}" if k != "level" else f"Level {v}" for k, v in i["anforderungen"].items())
            stufe = f"Level {i['level']} (Gem {i['gem_level']} + {i['bonus']} von Ausrüstung)" if i["bonus"] else f"Level {i['level'] or '?'}"
            zeilen.append(f"## {g['name']} ({stufe}, Qualität {i['qualitaet'] or 0} %, "
                          f"{i['sockel']} Support-Sockel, braucht {anf or 'nichts'}; {i['tags']})")
            if i["wirkung"]:
                zeilen.append("Werte: " + "; ".join(i["wirkung"][:5]))
        if g["supports"]:
            zeilen.append("Supports: " + " | ".join(f"{s['name']} ({'; '.join(s['wirkung'][:3])})" for s in g["supports"]))
        else:
            zeilen.append("Supports: keine erfasst")
        if g.get("empfohlen"):
            zeilen.append("Vom Spiel empfohlen (der Guide geht vor): " + "; ".join(
                f"Stufe {e['stufe']}: {', '.join(s['name'] for s in e['supports'])}" for e in g["empfohlen"]))
    gv = a.get("guide") or {}
    if gv.get("akt"):
        zeilen.append(f"## Abgleich mit den Guide-Gems (Akt {gv['akt']})")
        for s in gv["skills"]:
            if s["fehlt"] or s["extra"]:
                zeilen.append(f"- {s['skill']}: laut Guide fehlt {', '.join(s['fehlt']) or 'nichts'}; "
                              f"nicht im Guide: {', '.join(s['extra']) or 'nichts'}")
        if gv["fehlende_skills"]:
            zeilen.append("- Skills laut Guide, aber nicht erfasst: " + ", ".join(gv["fehlende_skills"]))
    return "\n".join(zeilen)


# --- Passivbaum ---------------------------------------------------------------------------------

BILD_PY = APP_DIR / ".venv" / "Scripts" / "python.exe"
BAUM_BILD_MAX = 25 * 1024 * 1024


def baum_text(z: dict) -> str:
    if not (baum.DIR / "kompakt.json").exists():
        return "Noch nicht erfasst."
    try:
        return baum.zusammenfassung(baum.lies(C.baum), z["char"].get("klasse", ""), z["berechnet"]["akt"])
    except Exception as e:  # noqa: BLE001 - der Baum darf eine Claude-Frage nie verhindern
        return f"Nicht verfügbar ({e})."


def aszendenz_punkte() -> int:
    """Verteilte Aszendenz-Punkte im Ist-Baum (für die Aufstiegsprüfungen)."""
    try:
        if not (baum.DIR / "kompakt.json").exists():
            return 0
        return baum.zaehler(baum.lies(C.baum)["ist"]["knoten"])["aszendenz"]
    except Exception:  # noqa: BLE001
        return 0


def baum_antwort(ziel_key: str | None = None) -> dict:
    stand = baum.lies(C.baum)
    if not (baum.DIR / "kompakt.json").exists():
        return {"stand": stand, "daten": False}
    char = lies_char()
    aktiv = baum.aktiver_ziel_key(stand, int(char.get("akt") or 1))
    key = ziel_key if baum.gueltiger_key(stand, ziel_key) else aktiv
    return {"stand": stand, "daten": True, "ziel_aktiv": aktiv, **baum.uebersicht(stand, char.get("klasse", ""), key)}


def baum_speichern(art: str, knoten: dict, attribute: dict, quelle: str | None = None, ziel_key: str | None = None) -> dict:
    if art not in ("ist", "ziel"):
        raise RuntimeError("Unbekannter Baum.")
    with LOCK:
        stand = baum.lies(C.baum)
        if art == "ziel":
            ziel_key = ziel_key if baum.gueltiger_key(stand, ziel_key) else baum.ziel_schluessel(int(lies_char().get("akt") or 1))
            b = baum.ziel_holen(stand, ziel_key)
        else:
            b = stand["ist"]
        alt, alt_at = b["knoten"], b.get("attribute", {})
        kn, at = baum.pruefen(knoten, attribute)
        b.update({"knoten": kn, "attribute": at, "geaendert": jetzt()})
        if quelle:  # Screenshot-Import: neue Grundlage
            b["quelle"] = quelle
            b.pop("bearbeitet", None)
        elif kn != alt or at != alt_at:  # Klicks in der App
            b["bearbeitet"] = jetzt()
        schreib_json(C.baum, stand)
        txt = baum.aenderung_text(alt, kn)
    if txt:
        verlauf_eintrag(f"Passivbaum ({'Ist' if art == 'ist' else 'Ziel ' + baum.ziel_name(baum.lies(C.baum), ziel_key)}) {txt}")
    if art == "ist":
        quests_aus_guide_ergaenzen()  # Aszendenz-Punkte → Aufstiegsprüfungen abhaken
    return baum_antwort(ziel_key if art == "ziel" else None)


def neuester_baum_screenshot() -> Path | None:
    """Windows-Screenshots (Win+Shift+S) und Spiel-Screenshots (F8)."""
    ordner = [Path.home() / "Pictures" / "Screenshots", Path.home() / "Pictures" / "Path of Exile 2",
              Path.home() / "Documents" / "My Games" / "Path of Exile 2" / "Screenshots"]
    kandidaten = [p for d in ordner if d.is_dir() for p in d.iterdir()
                  if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp")]
    return max(kandidaten, key=lambda p: p.stat().st_mtime) if kandidaten else None


def baum_screenshot(art: str, bild_b64: str | None = None, ziel_key: str | None = None) -> dict:
    """Erkennt verteilte Knoten in einem Screenshot und übernimmt sie in Ist- oder Zielbaum."""
    if art not in ("ist", "ziel"):
        raise RuntimeError("Unbekannter Baum.")
    if not BILD_PY.exists():
        raise RuntimeError("Die Bildauswertung ist nicht eingerichtet: Install.cmd ausführen.")
    klasse, _ = baum.klasse_finden(lies_char().get("klasse", ""))
    if not klasse:
        raise RuntimeError("Die Klasse des Charakters ist unbekannt.")
    C.bilder.mkdir(exist_ok=True)
    ziel = C.bilder / "_baum.png"
    if bild_b64:
        roh = base64.b64decode(bild_b64.split(",", 1)[-1], validate=False)
        if len(roh) > BAUM_BILD_MAX:
            raise RuntimeError("Das Bild ist zu groß.")
        ziel.write_bytes(roh)
        quelle = f"eingefügtes Bild vom {datetime.now():%d.%m. %H:%M}"
    else:
        q = neuester_baum_screenshot()
        if not q:
            raise RuntimeError("Kein Screenshot gefunden. Im Spiel den Baum öffnen (P) und Win+Shift+S drücken.")
        shutil.copy2(q, ziel)
        quelle = f"Screenshot {q.name} vom {datetime.fromtimestamp(q.stat().st_mtime):%d.%m. %H:%M}"
    r = subprocess.run([str(BILD_PY), "-I", str(APP_DIR / "baum_bild.py"), str(baum.DIR / "kompakt.json"),
                        str(ziel), klasse["start"]], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=180, creationflags=NO_WINDOW)
    try:
        erg = json.loads(r.stdout)
    except json.JSONDecodeError:
        raise RuntimeError("Bildauswertung fehlgeschlagen: " + (r.stderr or r.stdout or "keine Ausgabe").strip()[-400:])
    if erg.get("fehler"):
        raise RuntimeError(erg["fehler"])
    if not erg.get("knoten"):
        raise RuntimeError("Im Screenshot ist kein Weg vom Klassenstart zu sehen, nichts geändert. Bitte den Baum so "
                           "aufnehmen, dass die Mitte mit dem Startpunkt mit drauf ist.")
    with LOCK:
        stand = baum.lies(C.baum)
        if art == "ziel":
            ziel_key = ziel_key if baum.gueltiger_key(stand, ziel_key) else baum.ziel_schluessel(int(lies_char().get("akt") or 1))
            b = baum.ziel_holen(stand, ziel_key)
        else:
            b = stand["ist"]
        alt = set(b["knoten"])
        _, asz = baum.klasse_finden(lies_char().get("klasse", ""))
        # Ziel: Zeigt der Screenshot (fast) den ganzen bisherigen Baum, ist er maßgeblich und ersetzt das Ziel ganz
        # (nur die Aszendenz bleibt). Ein Teilausschnitt ersetzt nur seinen Bereich, damit er nicht alles überschreibt.
        # Ist: Spiel-Screenshots sind oft gezoomt, ersetzt wird der Bildausschnitt. Abgehängte Äste fallen immer weg.
        KK = baum.kompakt()["knoten"]
        x0, y0, x1, y1 = erg["bereich"]
        alt_haupt = [k for k in b["knoten"] if not KK[k].get("a")]
        drin = sum(1 for k in alt_haupt if x0 <= KK[k]["x"] <= x1 and y0 <= KK[k]["y"] <= y1)
        ganz = art == "ziel" and (not alt_haupt or drin / len(alt_haupt) >= 0.9)
        bereich = [-1e9, -1e9, 1e9, 1e9] if ganz else erg["bereich"]
        neu = baum.uebernehmen(b, erg["knoten"], bereich, klasse["start"], asz["start"] if asz else None)
        antwort = baum_speichern(art, neu, b["attribute"], quelle=quelle, ziel_key=ziel_key)
    antwort["import"] = {"dazu": sorted(set(neu) - alt), "weg": sorted(alt - set(neu)), "ganz": ganz,
                         "erkannt": len(erg["knoten"]), "quelle": quelle, "vorher": sorted(alt)}
    return antwort


# --- Overlay ----------------------------------------------------------------------------------------

def vordergrund() -> dict:
    """Ist gerade das Spiel im Vordergrund? Das Overlay fragt das ab, um seine Taste nur dann zu belegen
    und sich zu schließen, sobald ein anderes Fenster aktiv wird (pid). Gibt keine Fenstertitel heraus."""
    if os.name != "nt":
        return {"spiel": False, "pid": 0}
    u = ctypes.windll.user32
    h = u.GetForegroundWindow()
    pid = wt.DWORD()
    u.GetWindowThreadProcessId(h, ctypes.byref(pid))
    titel = ctypes.create_unicode_buffer(128)
    u.GetWindowTextW(h, titel, 128)
    klasse = ctypes.create_unicode_buffer(64)
    u.GetClassNameW(h, klasse, 64)
    spiel = titel.value == "Path of Exile 2" or klasse.value == "POEWindowClass"
    if not spiel:
        return {"spiel": False, "pid": pid.value}
    r = wt.RECT()
    u.GetWindowRect(h, ctypes.byref(r))
    return {"spiel": True, "pid": pid.value, "rechteck": [r.left, r.top, r.right, r.bottom]}


def spiel_fokussieren() -> bool:
    """Gibt dem Spielfenster den Tastaturfokus zurück (Overlay geschlossen). Windows erlaubt das Wechseln des
    Vordergrunds nur dem vorderen Programm: deshalb kurz an dessen Eingabe-Thread (das Overlay) anhängen.
    Es werden keine Tasten simuliert, das Spiel bekommt keine Eingabe."""
    if os.name != "nt":
        return False
    u, k = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    u.FindWindowW.argtypes, u.FindWindowW.restype = [wt.LPCWSTR, wt.LPCWSTR], wt.HWND
    u.GetForegroundWindow.restype = wt.HWND
    u.GetWindowThreadProcessId.argtypes, u.GetWindowThreadProcessId.restype = [wt.HWND, ctypes.POINTER(wt.DWORD)], wt.DWORD
    u.AttachThreadInput.argtypes, u.AttachThreadInput.restype = [wt.DWORD, wt.DWORD, wt.BOOL], wt.BOOL
    for f in ("SetForegroundWindow", "BringWindowToTop", "IsIconic"):
        getattr(u, f).argtypes, getattr(u, f).restype = [wt.HWND], wt.BOOL
    u.ShowWindow.argtypes, u.ShowWindow.restype = [wt.HWND, ctypes.c_int], wt.BOOL
    hwnd = u.FindWindowW("POEWindowClass", None) or u.FindWindowW(None, "Path of Exile 2")
    if not hwnd:
        return False
    vorne = u.GetForegroundWindow()
    if vorne == hwnd:
        return True
    fremd = u.GetWindowThreadProcessId(vorne, None) if vorne else 0
    eigen = k.GetCurrentThreadId()
    angehaengt = bool(fremd and fremd != eigen and u.AttachThreadInput(eigen, fremd, True))
    try:
        if u.IsIconic(hwnd):
            u.ShowWindow(hwnd, 9)  # SW_RESTORE
        u.BringWindowToTop(hwnd)
        ok = bool(u.SetForegroundWindow(hwnd))
    finally:
        if angehaengt:
            u.AttachThreadInput(eigen, fremd, False)
    return ok and u.GetForegroundWindow() == hwnd


def overlay_starten() -> bool:
    """False, wenn es nicht installiert ist."""
    exe = APP_DIR / "overlay" / "node_modules" / "electron" / "dist" / "electron.exe"
    if not exe.exists():
        uebersetzung.melden("Overlay nicht installiert: Install.cmd ausführen.", zeit=False)
        return False
    alte_overlays_beenden()
    fl = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([str(exe), str(APP_DIR / "overlay"), f"--port={STATUS['port']}"], cwd=str(APP_DIR / "overlay"),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=fl)
    uebersetzung.melden("Overlay gestartet: im Spiel F2 drücken (änderbar im Overlay unter ⚙).", zeit=False)
    return True


def alte_overlays_beenden() -> None:
    """Ein Overlay vom vorigen Start würde das neue blockieren (es läuft immer nur eins) und hätte noch das
    alte Token: Lesen ginge, Speichern nicht (403). Deshalb vor dem Start beenden."""
    ordner = str(APP_DIR / "overlay").replace("'", "''")
    befehl = ("Get-CimInstance Win32_Process -Filter \"Name='electron.exe'\" | Where-Object { $_.CommandLine -like "
              f"'*{ordner}*' -and $_.CommandLine -notlike '*--type=*' }} | ForEach-Object {{ $_.ProcessId }}")
    try:
        aus = subprocess.run(["powershell", "-NoProfile", "-Command", befehl], capture_output=True, text=True,
                             encoding="oem", errors="replace", timeout=20, creationflags=NO_WINDOW).stdout or ""
    except (OSError, subprocess.SubprocessError, LookupError):
        return
    pids = [p for p in aus.split() if p.isdigit()]
    for pid in pids:
        subprocess.run(["taskkill", "/PID", pid, "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
    if pids:
        uebersetzung.melden("Altes Overlay beendet.", zeit=False)
        time.sleep(0.8)


# --- Sicherung, Autostart, Beenden -----------------------------------------------------------------

SICHERUNG_TAGE = 14


def sicherung_machen() -> Path | None:
    """Einmal pro Tag alle Datendateien des Charakter-Ordners nach archive\\backups\\daily\\<Datum> kopieren.
    Die letzten 14 Tage bleiben erhalten."""
    ziel = C.archiv / "backups" / "daily" / f"{datetime.now():%Y-%m-%d}"
    if ziel.exists():
        return None
    ziel.mkdir(parents=True)
    for p in C.dir.iterdir():
        if p.is_file() and p.suffix.lower() in (".json", ".md", ".txt") and not p.name.endswith(".tmp"):
            shutil.copy2(p, ziel / p.name)
    tage = sorted(x for x in ziel.parent.iterdir() if x.is_dir())
    for alt in tage[:-SICHERUNG_TAGE]:
        shutil.rmtree(alt, ignore_errors=True)
    return ziel


def sicherung_schleife() -> None:
    while True:
        try:
            s = sicherung_machen()
            if s:
                uebersetzung.melden(f"Sicherung: {s}")
        except Exception as e:  # noqa: BLE001
            uebersetzung.melden(f"Sicherung fehlgeschlagen: {e}")
        time.sleep(3600)


AUTOSTART_LNK = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "PoE 2 Armory.lnk"


def autostart_setzen(an: bool) -> bool:
    """Verknüpfung im Autostart-Ordner: startet die App unsichtbar (pythonw) beim Anmelden, ohne Browser."""
    if not an:
        AUTOSTART_LNK.unlink(missing_ok=True)
        return False
    pyw = Path(sys.executable).with_name("pythonw.exe")
    args = f'-X utf8 "{APP_DIR / "server.py"}" --base "{BASIS}" --no-browser'
    ps = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:ZIEL); $s.TargetPath = $env:PROG; "
          "$s.Arguments = $env:ARGS; $s.WorkingDirectory = $env:ORDNER; $s.Description = 'PoE 2 Armory'; $s.Save()")
    umg = {**os.environ, "ZIEL": str(AUTOSTART_LNK), "PROG": str(pyw), "ARGS": args, "ORDNER": str(APP_DIR)}
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], env=umg, capture_output=True, timeout=30, creationflags=NO_WINDOW)
    return AUTOSTART_LNK.exists()


def beenden_bald() -> None:
    """Beendet die App kurz nach der Antwort (Taskleisten-Symbol „Armory beenden“)."""
    def weg():
        time.sleep(0.4)
        os._exit(0)
    threading.Thread(target=weg, daemon=True).start()


# --- Nur eine Instanz -------------------------------------------------------------------------------

class EinzelServer(ThreadingHTTPServer):
    """Windows erlaubt sonst mit SO_REUSEADDR zwei Server auf demselben Port: Anfragen landen dann
    zufällig beim alten oder neuen, und beide Zwischenablage-Logger speichern jedes Item."""
    allow_reuse_address = False

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request, client_address):
        # Browser oder Overlay hat die Verbindung hart getrennt (z. B. beim Beenden): harmlos, nicht melden.
        # Alle anderen Fehler erscheinen weiter im Konsolenfenster.
        if isinstance(sys.exc_info()[1], (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


def alte_instanzen_beenden(port: int) -> list[int]:
    """Läuft auf dem Port noch eine Armory (z. B. altes Konsolenfenster offen), wird sie samt Overlay beendet.
    Beendet wird nur, was nachweislich server.py dieser App ist."""
    if os.name != "nt":
        return []
    try:
        aus = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, encoding="oem",
                             errors="replace", timeout=15, creationflags=NO_WINDOW).stdout or ""
    except (OSError, subprocess.SubprocessError, LookupError):
        return []
    pids = {int(m.group(1)) for m in re.finditer(rf"^\s*TCP\s+127\.0\.0\.1:{port}\s+0\.0\.0\.0:0\s+\S+\s+(\d+)\s*$", aus, re.M)}
    pids.discard(os.getpid())
    beendet = []
    for pid in sorted(pids):
        try:
            cmd = subprocess.run(["powershell", "-NoProfile", "-Command",
                                  f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}').CommandLine"],
                                 capture_output=True, text=True, encoding="oem", errors="replace", timeout=20,
                                 creationflags=NO_WINDOW).stdout or ""
        except (OSError, subprocess.SubprocessError, LookupError):
            continue
        if "server.py" in cmd and "--ordner" in cmd:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
            beendet.append(pid)
    if beendet:
        time.sleep(1.0)
    return beendet


# --- Abgleich mit dem Charakterfenster ---------------------------------------------------------

ORT_AKT = {"clearfell encampment": 1, "the ardura caravan": 2, "ardura caravan": 2, "ziggurat encampment": 3,
           "kingsmarch": 4}


def abgleich(d: dict) -> dict:
    with LOCK:
        equip, _ = lies_ausruestung()
        char = lies_char()
        t = poeitem.summe(equip)
        akt_ort = int(d.get("akt_ort") or ORT_AKT.get(str(d.get("ort") or "").strip().lower()) or char.get("akt", 1))
        char["basis_attribute"] = {a: int(d[a]) - t.get(a, 0) for a in poeitem.ATTRS}
        q = poeitem.quest_boni(char)
        pen = poeitem.malus(char, akt_ort)
        ungekappt = d.get("resi_ungekappt") or d.get("resi") or {}
        char["sonstige_resi"] = {
            e: int(ungekappt.get(e, 0)) - t.get("res_" + e, 0) - q.get(e, 0) - (pen if e != "chaos" else 0)
            for e in poeitem.ELEMENTE
        }
        if d.get("level"):
            char["level"] = int(d["level"])
        if d.get("akt"):
            char["akt"] = int(d["akt"])
        char["abgleich"] = {
            "zeit": jetzt(), "akt_ort": akt_ort, "level": char["level"], "leben": int(d.get("leben") or 0),
            "es": int(d.get("es") or 0), "mana": int(d.get("mana") or 0), "spirit": int(d.get("spirit") or 0),
            "leben_aus_ausruestung": t["life_eq"],
            "ausruestung_bei_abgleich": {k: t.get(k, 0) for k in ("life_eq", "es", "mana", "spirit")},
            "quest_bei_abgleich": {k: q.get(k, 0) for k in ("life", "spirit")},
            "str": int(d["str"]), "dex": int(d["dex"]), "int": int(d["int"]),
            "resi_ungekappt": {e: int(ungekappt.get(e, 0)) for e in poeitem.ELEMENTE},
            "ort": str(d.get("ort") or (char.get("abgleich") or {}).get("ort") or "").strip()[:60],
            **{k: int(d[k]) for k in ("armour_pct", "evasion_pct", "block_pct") if d.get(k) is not None},
        }
        schreib_json(C.charakter, char)
        bild = C.bilder / "_einlesen.png"
        if d.get("bild_uebernehmen") and bild.exists():
            aktuell = C.bilder / "characterfenster.png"
            if aktuell.exists():
                C.archiv.mkdir(exist_ok=True)
                stempel = datetime.fromtimestamp(aktuell.stat().st_mtime).strftime("%Y-%m-%d_%H%M")
                os.replace(aktuell, C.archiv / f"characterfenster_{stempel}.png")
            os.replace(bild, aktuell)
            quelle = Path(d.get("quelle") or "")
            if quelle.parent == C.dir and quelle.exists():
                quelle.unlink()
        return char


# --- HTTP ----------------------------------------------------------------------------------------

def markt_info(item: dict | None) -> dict | None:
    """Preis eines Markt-Angebots, abgeglichen mit dem Lager (wie viel hast du, reicht es, welcher Anteil)."""
    p = (item or {}).get("preis")
    if not p:
        return None
    hat = None
    if p["name"]:
        eintrag = lies_lager()["items"].get(p["name"])
        hat = (eintrag or {}).get("anzahl") or 0
    name = p["name"] or p["kurz"]
    return {**p, "anzeige": f"{p['menge']:g} {name}", "hat": hat,
            "bezahlbar": None if hat is None else hat >= p["menge"],
            "anteil": round(100 * p["menge"] / hat) if hat else None}


def markt_gekauft(text: str) -> tuple[str, str]:
    """Markt-Item gekauft: Preisnotiz aus dem Text entfernen und den Preis vom Lagerbestand abziehen.
    Gibt (Text ohne Notiz, Zusatz für den Verlauf) zurück; bei Nicht-Markt-Items unverändert."""
    item = poeitem.parse(text) or {}
    p = item.get("preis")
    if not p:
        return text, ""
    ohne = re.sub(r"(?m)^-{8}\s*\nNote: .*(?:\n|$)", "", text).rstrip()
    ohne = re.sub(r"(?m)^Note: ~(?:b/o|price) .*(?:\n|$)", "", ohne).rstrip().rstrip("-").rstrip()
    zusatz = f" (auf dem Markt für {p['menge']:g} {p['name'] or p['kurz']} gekauft"
    eintrag = lies_lager()["items"].get(p["name"]) if p["name"] else None
    if eintrag and eintrag.get("anzahl") is not None:
        rest = max(0, round(eintrag["anzahl"] - p["menge"]))
        lager_setzen(p["name"], rest, eintrag.get("klasse", ""))
        zusatz += f", im Lager jetzt {rest}"
    return ohne, zusatz + ")"


def markt_text(m: dict) -> str:
    """Für Claude: Preis und Bezahlbarkeit, von der App berechnet."""
    if m["hat"] is None:
        stand = f"Die Währung „{m['kurz']}“ kennt die App nicht, Bestand unbekannt."
    elif not m["bezahlbar"]:
        stand = f"Im Lager: {m['hat']:g} {m['name']} → NICHT bezahlbar."
    else:
        stand = f"Im Lager: {m['hat']:g} {m['name']} → bezahlbar, kostet {m['anteil']} % des Bestands dieser Währung."
    return f"Markt-Angebot eines anderen Spielers: Preis {m['anzeige']} ({'Sofortkauf' if m['art'] == 'b/o' else 'Preisvorstellung'}). {stand}"


def drops_mit_vergleich() -> list[dict]:
    z, lager = zustand(), lies_lager()["items"]
    archiv = archivierte_drops()
    out = []
    for d in lies_drops():
        item = poeitem.parse(d["text"])
        markt = markt_info(item)
        h = craft_herkunft(d, z["equip"], archiv) if item and not markt else None
        out.append({**d, "item": spieldaten.anreichern(item), "markt": markt, "crafting": spieldaten.crafting(item, lager),
                    "basis": spieldaten.bessere_basis(item, int(z["char"].get("level") or 1)),
                    "vergleich": poeitem.vergleich(item, z["equip"], z["char"], d["haendler"] is not None or bool(markt)) if item else None,
                    "craft": {k: h[k] for k in ("art", "name", "zeit")} if h else None,
                    "urteil": ki_urteil(item["name"], d["zeit"]) if item else None,
                    "waystone": endgame.waystone_check(item, schwerpunkte()) if endgame.ist_waystone(item) else None})
    return out


def drops_hash() -> str:
    teile = []
    for p in (C.drops, C.aufbewahrt, C.ki, C.ausruestung, C.lager, spieldaten.DIR / "mods.json"):
        try:
            st = p.stat()
            teile.append(f"{st.st_size}-{st.st_mtime_ns}")
        except FileNotFoundError:
            teile.append("leer")
    return "/".join(teile)


MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".svg": "image/svg+xml"}


class Handler(BaseHTTPRequestHandler):
    server_version = "PoE2Armory"

    def log_message(self, fmt, *args):
        pass

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        return host in (f"127.0.0.1:{STATUS['port']}", f"localhost:{STATUS['port']}")

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, code=200):
        self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _datei(self, p: Path):
        if not p.is_file():
            return self._send(404, b"not found", "text/plain")
        body = p.read_bytes()
        if p.suffix == ".html":
            body = body.replace(b"__TOKEN__", TOKEN.encode()).replace(b"__SPRACHE__", sprache_fuer_seite())
        self._send(200, body, MIME.get(p.suffix.lower(), "application/octet-stream"))

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, b"forbidden", "text/plain")
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path == "/":
                return self._datei(STATIC / "index.html")
            if u.path.startswith("/static/"):
                p = (STATIC / u.path[len("/static/"):]).resolve()
                return self._datei(p) if STATIC in p.parents else self._send(403, b"", "text/plain")
            if u.path == "/api/state":
                z = zustand()
                return self._json({
                    "char": z["char"], "berechnet": z["berechnet"],
                    "equip": {s: spieldaten.anreichern(it) for s, it in z["equip"].items() if it},
                    "werte": {s: poeitem.werte(it) for s, it in z["equip"].items() if it},
                    "slot_label": poeitem.SLOT_LABEL, "status": STATUS, "drops_hash": drops_hash(),
                    "spiel": {"log": bool(SPIEL_LOG), "ort": spiel_log_zustand()["ort"], "haendler": haendler_jetzt()},
                    "drops_anzahl": len(lies_drops()), "lager": lies_lager(), "ordner": str(C.dir),
                    "ziele": lies_ziele()["ziele"], "patch": patch_status(), "instanz": INSTANZ,
                    "profil": C.dir.name, "profile": charaktere.liste(BASIS), "einrichtung": einrichtung_kurz(),
                    "spieldaten": spieldaten_kurz(), "bilder": STATUS.get("bilder") or {"laeuft": False},
                    "portraet": portraet_namen(), "quest_bilder": kampagne.quest_bilder(z["char"].get("quests", [])),
                    "ki": {"name": ki.anzeige_name(), "anbieter": ki.ANBIETER[ki.anbieter()]["name"], "fehlt": ki.bereit(), "lokal": ki.ist_lokal(ki.anbieter()), "lokal_hinweis": ki.lokal_hinweis(ki.anbieter()),
                           "getestet": ki.getestet(), "lauf": dict(ki.LAUF)},
                    "sprache": sprache(), "skills_stand": (C.skills.stat().st_mtime_ns if C.skills.exists() else 0),
                    "guide_gear": guide_gear_fuer(z["berechnet"]["akt"]),
                })
            if u.path == "/api/drops":
                return self._json({"drops": drops_mit_vergleich(), "aufbewahrt": aufbewahrt_mit_vergleich(),
                                   "drops_hash": drops_hash()})
            if u.path == "/api/notes":
                return self._json({"ziele": lies_ziele()["ziele"], "verlauf": lies(C.verlauf), "wissen": lies(C.wissen),
                                   "ki": lies(C.ki), "patch_md": lies(C.patch_md)})
            if u.path == "/api/archive":
                C.archiv.mkdir(exist_ok=True)
                files = sorted((p.name for p in C.archiv.iterdir() if p.suffix == ".txt"), reverse=True)
                alt = C.archiv / ARCHIV_ALT
                if alt.is_dir():
                    files += sorted((f"{ARCHIV_ALT}/{p.name}" for p in alt.iterdir() if p.suffix == ".txt"), reverse=True)
                return self._json({"dateien": files})
            if u.path == "/api/archive/file":
                roh = q.get("name", [""])[0]
                ordner, _, datei = roh.rpartition("/")
                p = (C.archiv / ARCHIV_ALT if ordner == ARCHIV_ALT else C.archiv) / Path(datei).name
                return self._json({"name": roh, "text": lies(p)})
            if u.path == "/api/ki":
                return self._json({**ki.uebersicht(), "ollama": ki.ollama_status()})
            if u.path == "/api/spieldaten":
                return self._json({**spieldaten.stand(), "lauf": STATUS.get("spieldaten") or {"laeuft": False}})
            if u.path == "/api/icon":
                namen = [n for n in q.get("name", []) if n and len(n) < 120][:4]
                p = bilder.pfad(namen) if namen else None
                if not p:
                    return self._send(404, b"", "text/plain", {"Cache-Control": "no-store"})
                body = p.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/webp" if p.suffix.lower() == ".webp" else "image/png")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "max-age=86400")
                self.end_headers()
                self.wfile.write(body)
                return None
            if u.path == "/api/skills":
                supports_nachladen()
                return self._json(skills_antwort())
            if u.path == "/api/autostart":
                return self._json({"an": AUTOSTART_LNK.exists()})
            if u.path == "/api/tracker":  # Quest-Tracker über dem Spiel: offene Belohnungen des Akts, Gebiet zuerst
                char = lies_char()
                akt, gebiet = int(char.get("akt") or 1), STATUS.get("gebiet")
                offen = [q for q in char.get("quests", []) if not q.get("erledigt") and q.get("akt") == akt]
                m = map_aktuell()
                return self._json({"sprache": sprache(), "gebiet": gebiet, "akt": akt, "hier": [q for q in offen if q.get("gebiet") == gebiet],
                                   "rest": [q for q in offen if q.get("gebiet") != gebiet],
                                   "map": {k: m[k] for k in ("name", "stufe", "sekunden_jetzt", "drin", "tode")} | {"items": len(m["items"])} if m else None})
            if u.path == "/api/endgame":
                return self._json(endgame_antwort())
            if u.path == "/api/einrichtung":
                return self._json({**einrichtung_status(), "klassen": klassen_liste()})
            if u.path == "/api/profile":
                return self._json({"profile": charaktere.liste(BASIS), "aktiv": C.dir.name})
            if u.path == "/api/kampagne":
                tode = lies_json(C.tode, {"tode": []})["tode"] if C.tode.exists() else []
                return self._json({"gebiet": STATUS.get("gebiet"), "naechster": naechster_punkt(),
                                   "hinweis": STATUS.get("hinweis"), "log": bool(SPIEL_LOG),
                                   "tode": {"anzahl": len(tode), "letzter": tode[-1] if tode else None}})
            if u.path == "/api/suchen":
                return self._json({"strings": lies_suchen()})
            if u.path == "/api/baum":
                return self._json(baum_antwort(q.get("ziel", [None])[0]))
            if u.path == "/api/baum/daten":
                klasse = (baum.klasse_finden(lies_char().get("klasse", ""))[0] or {}).get("name", "Druid") \
                    if (baum.DIR / "kompakt.json").exists() else "Druid"
                baum.sicherstellen(klasse)
                return self._send(200, baum.kompakt_bytes(), "application/json; charset=utf-8",
                                  {"Cache-Control": "max-age=3600"})
            if u.path == "/api/baum/datei":
                name = q.get("name", [""])[0]
                klasse = (baum.klasse_finden(lies_char().get("klasse", ""))[0] or {}).get("name", "Druid")
                if name not in baum.bild_dateien(klasse):
                    return self._send(404, b"", "text/plain")
                p = baum.DIR / "assets" / name
                if not p.exists():
                    baum.sicherstellen(klasse)
                typ = "image/webp" if name.endswith(".webp") else "application/json; charset=utf-8"
                return self._send(200, p.read_bytes(), typ, {"Cache-Control": "max-age=86400"})
            if u.path == "/api/fenster":
                return self._json({**vordergrund(), "sprache": sprache(), "instanz": f"{INSTANZ}-{C.dir.name}", "hinweis": STATUS.get("hinweis")})
            if u.path == "/api/image":
                p = (C.dir / q.get("name", [""])[0]).resolve()
                if C.dir not in p.parents or p.suffix.lower() not in (".png", ".jpg", ".jpeg"):
                    return self._send(403, b"", "text/plain")
                return self._datei(p)
            return self._send(404, b"not found", "text/plain")
        except Exception as e:  # noqa: BLE001
            return self._json({"fehler": str(e)}, 500)

    def do_POST(self):
        if not self._host_ok() or self.headers.get("X-Token") != TOKEN:
            return self._send(403, b"forbidden", "text/plain")
        try:
            laenge = int(self.headers.get("Content-Length") or 0)
            d = json.loads(self.rfile.read(laenge) or b"{}")
            u = urlparse(self.path).path
            if u == "/api/drops/archive":
                with LOCK:
                    alle = lies_drops()
                    ids = set(d.get("ids") or [e["id"] for e in alle])
                    weg = [e for e in alle if e["id"] in ids]
                    archiviere([(drop_kopf(e), e["text"]) for e in weg])
                    schreib_drops([e for e in alle if e["id"] not in ids])
                    if weg:
                        namen = [(poeitem.parse(e["text"]) or {}).get("name", "?") for e in weg]
                        nh = sum(1 for e in weg if e["haendler"] is not None)
                        art = " und ".join(x for x in (f"{len(weg) - nh} Drop(s)" if len(weg) > nh else "",
                                                        f"{nh} Händler-Item(s)" if nh else "") if x)
                        verlauf_eintrag(f"{art} archiviert: " + ", ".join(namen[:8]) + (" …" if len(namen) > 8 else ""))
                return self._json({"ok": True})
            if u == "/api/drops/aufbewahren":
                with LOCK:
                    alle = lies_drops()
                    e = next((x for x in alle if x["id"] == d.get("id")), None)
                    if not e:
                        return self._json({"fehler": "Item nicht gefunden."}, 400)
                    item = poeitem.parse(e["text"]) or {}
                    name = item.get("name", "?")
                    text_lager, kauf = markt_gekauft(e["text"])
                    items = [a for a in lies_aufbewahrt() if a["id"] != e["id"]]
                    items.append({"id": e["id"], "zeit": jetzt(), "gefunden": e["zeit"], "text": text_lager,
                                  "haendler": e["haendler"], "grund": ki_empfehlung(name)})
                    schreib_aufbewahrt(items)
                    archiviere([(drop_kopf(e), e["text"])])  # wie archiviert: Craft-Erkennung findet es weiter
                    schreib_drops([x for x in alle if x["id"] != e["id"]])
                verlauf_eintrag(f"{name} aufbewahrt (liegt im Lager){kauf}")
                return self._json({"ok": True})
            if u == "/api/aufbewahrt":
                with LOCK:
                    items = lies_aufbewahrt()
                    a = next((x for x in items if x["id"] == d.get("id")), None)
                    if not a:
                        return self._json({"fehler": "Item nicht gefunden."}, 400)
                    item = poeitem.parse(a["text"]) or {}
                    name = item.get("name", "?")
                    if d.get("aktion") == "anlegen":
                        slot = d.get("slot")
                        if slot not in poeitem.GEAR_SLOTS + ["flask1", "flask2", "charm1", "charm2", "charm3"]:
                            return self._json({"fehler": "Slot unbekannt."}, 400)
                        alt = setze_slot(slot, a["text"])
                        label = poeitem.SLOT_LABEL.get(slot, slot)
                        eintraege = [(f"{jetzt()} · {uebersetzung.ls(f'angelegt ({label})')}", a["text"])]
                        if alt:
                            eintraege.append((f"{jetzt()} · {uebersetzung.ls(f'abgelegt ({label})')}", alt))
                        archiviere(eintraege)
                        alt_it = poeitem.parse(alt) if alt else None
                        text = f"{name} aus dem Lager als {label} angelegt" + (f", {alt_it['name']} abgelegt." if alt_it else ".")
                    elif d.get("aktion") == "weg":
                        text = f"{name} aus dem Lager entfernt (verkauft oder zerlegt)"
                    else:
                        return self._json({"fehler": "Unbekannte Aktion."}, 400)
                    schreib_aufbewahrt([x for x in items if x["id"] != a["id"]])
                verlauf_eintrag(text)
                return self._json({"ok": True})
            if u == "/api/ki":
                return self._json(ki_aktion(d))
            if u == "/api/drops/quelle":
                with LOCK:
                    alle = lies_drops()
                    e = next((x for x in alle if x["id"] == d.get("id")), None)
                    if not e:
                        return self._json({"fehler": "Item nicht gefunden."}, 400)
                    it, sz = poeitem.parse(e["text"]), spiel_log_zustand()
                    e["haendler"] = haendler_name(sz["ort"], it["klasse"] if it else "", sz["haendler"]) if d.get("haendler") else None
                    _KETTE.clear()  # deine Korrektur gilt, die App ändert diesen Stapel nicht mehr
                    schreib_drops(alle)
                return self._json({"ok": True})
            if u == "/api/drops/equip":
                with LOCK:
                    alle = lies_drops()
                    e = next((x for x in alle if x["id"] == d.get("id")), None)
                    slot = d.get("slot")
                    if not e or slot not in poeitem.GEAR_SLOTS + ["flask1", "flask2", "charm1", "charm2", "charm3"]:
                        return self._json({"fehler": "Item oder Slot unbekannt."}, 400)
                    text_neu, kauf = markt_gekauft(e["text"])
                    alt = setze_slot(slot, text_neu)
                    label = poeitem.SLOT_LABEL.get(slot, slot)
                    eintraege = [(f"{e['zeit']} · {uebersetzung.ls(f'angelegt ({label})')}", text_neu)]
                    if alt:
                        eintraege.append((f"{jetzt()} · {uebersetzung.ls(f'abgelegt ({label})')}", alt))
                    archiviere(eintraege)
                    schreib_drops([x for x in alle if x["id"] != e["id"]])
                    neu_it, alt_it = poeitem.parse(e["text"]), poeitem.parse(alt) if alt else None
                    verlauf_eintrag(f"{neu_it['name'] if neu_it else '?'}" +
                                  (f" ({neu_it['basis']})" if neu_it and neu_it['basis'] and neu_it['basis'] != neu_it['name'] else "") +
                                  f" als {label} angelegt{kauf}" + (f", {alt_it['name']} abgelegt." if alt_it else "."))
                return self._json({"ok": True})
            if u == "/api/character":
                with LOCK:
                    char = lies_char()
                    for k in ("level", "akt"):
                        if d.get(k) is not None:
                            char[k] = int(d[k])
                    for q in char.get("quests", []):
                        if q["id"] in (d.get("quests") or {}):
                            q["erledigt"] = bool(d["quests"][q["id"]])
                    schreib_json(C.charakter, char)
                return self._json({"ok": True})
            if u == "/api/sync":
                char = abgleich(d)
                a = char["abgleich"]
                verlauf_eintrag(f"Abgleich mit dem Charakterfenster: Level {a['level']}, {a.get('ort') or 'Akt ' + str(a['akt_ort'])}, "
                                f"{a['leben']} Leben, Str/Dex/Int {a['str']}/{a['dex']}/{a['int']}, Resis (ungekappt) "
                                + "/".join(str(a["resi_ungekappt"][e]) for e in poeitem.ELEMENTE))
                return self._json({"ok": True, "char": char})
            if u == "/api/ziele":
                with LOCK:
                    z = lies_ziele()
                    if d.get("aktion") == "neu" and str(d.get("text") or "").strip():
                        z["ziele"].append({"id": secrets.token_hex(4), "text": str(d["text"]).strip()[:300],
                                           "erledigt": False, "erstellt": jetzt()})
                    for ziel in z["ziele"]:
                        if ziel["id"] == d.get("id") and d.get("aktion") == "erledigt":
                            ziel["erledigt"] = bool(d.get("erledigt"))
                            ziel["erledigt_am"] = jetzt() if ziel["erledigt"] else None
                            if ziel["erledigt"]:
                                verlauf_eintrag("Ziel erledigt: " + ziel["text"])
                    if d.get("aktion") == "loeschen":
                        z["ziele"] = [x for x in z["ziele"] if x["id"] != d.get("id")]
                    schreib_json(C.ziele, z)
                return self._json(z)
            if u == "/api/spiel-fokus":  # Overlay geschlossen: Fokus zurück ins Spiel
                return self._json({"ok": spiel_fokussieren()})
            if u == "/api/einrichtung":
                return self._json(einrichtung_aktion(d))
            if u == "/api/profile":
                if d.get("aktion") == "wechseln":
                    profil_wechseln(str(d.get("ordner") or ""))
                elif d.get("aktion") == "entfernen":
                    if d.get("ordner") == C.dir.name:
                        return self._json({"fehler": "Das aktive Profil kann nicht entfernt werden."}, 400)
                    idx = charaktere.index(BASIS)
                    idx["profile"] = [p for p in idx["profile"] if p["ordner"] != d.get("ordner")]
                    charaktere.index_schreiben(BASIS, idx)
                else:
                    return self._json({"fehler": "Unbekannte Aktion."}, 400)
                return self._json({"profile": charaktere.liste(BASIS), "aktiv": C.dir.name})
            if u == "/api/ai/endgame":
                return self._json(ki_endgame())
            if u == "/api/endgame":
                with LOCK:
                    eg = lies_json(C.endgame, {"checkliste": []})
                    eintrag = next((p for p in eg.get("checkliste", []) if p["id"] == d.get("id")), None)
                    if not eintrag:
                        return self._json({"fehler": "Punkt nicht gefunden."}, 400)
                    if d.get("aktion") == "abhaken":
                        eintrag["erledigt"] = bool(d.get("erledigt"))
                    elif d.get("aktion") == "ziel":
                        z = lies_ziele()
                        z["ziele"].append({"id": secrets.token_hex(4), "text": eintrag["text"][:300], "erledigt": False, "erstellt": jetzt()})
                        schreib_json(C.ziele, z)
                        eintrag["als_ziel"] = True
                    elif d.get("aktion") == "loeschen":
                        eg["checkliste"] = [p for p in eg["checkliste"] if p["id"] != eintrag["id"]]
                    else:
                        return self._json({"fehler": "Unbekannte Aktion."}, 400)
                    schreib_json(C.endgame, eg)
                return self._json(endgame_antwort())
            if u == "/api/sprache":
                sprache_setzen(str(d.get("code") or ""))
                return self._json({"sprache": sprache()})
            if u == "/api/autostart":
                return self._json({"an": autostart_setzen(bool(d.get("an")))})
            if u == "/api/beenden":
                uebersetzung.melden("Beendet.")
                beenden_bald()
                return self._json({"ok": True})
            if u == "/api/guide/ausruestung":
                return self._json(guide_gear_einlesen(d.get("akt"), d.get("bild")))
            if u == "/api/skills/guide":
                return self._json(guide_gems_einlesen(d.get("akt"), d.get("bild")))
            if u == "/api/ai/skills":
                return self._json(ki_skills())
            if u == "/api/suchen":
                with LOCK:
                    alle = lies_suchen()
                    if d.get("aktion") == "neu" and str(d.get("string") or "").strip():
                        alle.insert(0, {"id": secrets.token_hex(4), "name": str(d.get("name") or "Eigene Suche")[:80],
                                        "string": str(d["string"]).strip()[:250], "quelle": "eigene", "erklaerung": "",
                                        "erstellt": jetzt()})
                    elif d.get("aktion") == "loeschen":
                        alle = [s for s in alle if s["id"] != d.get("id")]
                    else:
                        return self._json({"fehler": "Unbekannte Aktion."}, 400)
                    schreib_json(C.suchen, {"strings": alle})
                return self._json({"strings": alle})
            if u == "/api/ai/suche":
                return self._json(ki_suche(str(d.get("wunsch") or "")))
            if u == "/api/baum/punkt":  # nächsten Punkt laut Ziel als verteilt eintragen (Knopf in Kampagne/Hinweis)
                with LOCK:
                    stand = baum.lies(C.baum)
                    char = lies_char()
                    info = baum.uebersicht(stand, char.get("klasse", ""), baum.aktiver_ziel_key(stand, int(char.get("akt") or 1)))
                    k = str(d.get("knoten") or "")
                    if k not in (info.get("naechste") or []):
                        return self._json({"fehler": "Dieser Knoten grenzt nicht an deinen Baum."}, 400)
                    kn = dict(stand["ist"]["knoten"])
                    kn[k] = "haupt"
                    erg = baum_speichern("ist", kn, stand["ist"]["attribute"])
                return self._json({**erg, "naechster": naechster_punkt()})
            if u == "/api/skills/modus":
                STATUS["gem_modus"] = bool(d.get("an"))
                STATUS["gem_ziel"] = None
                if STATUS["gem_modus"]:
                    STATUS["gem_sitzung"] = []
                elif STATUS.get("gem_sitzung"):
                    verlauf_eintrag("Skills erfasst: " + ", ".join(STATUS["gem_sitzung"][:12]))
                    STATUS["gem_sitzung"] = []
                return self._json(skills_antwort())
            if u == "/api/skills":
                with LOCK:
                    sk = lies_skills()
                    sid = str(d.get("id") or "")
                    gruppe = sk["waffe"] if sid == "waffe" else next((s for s in sk["skills"] if s["id"] == sid), None)
                    if gruppe is None:
                        return self._json({"fehler": "Skill nicht gefunden."}, 400)
                    if d.get("aktion") == "ziel":  # die nächsten kopierten Supports gehören zu diesem Skill
                        name = waffen_skill(lies_ausruestung()[0]) if sid == "waffe" else gruppe["name"]
                        STATUS["gem_modus"] = True
                        STATUS.setdefault("gem_sitzung", [])
                        STATUS["gem_ziel"] = {"id": sid, "name": name, "neu": True}
                    elif d.get("aktion") == "loeschen" and sid != "waffe":
                        sk["skills"] = [s for s in sk["skills"] if s["id"] != sid]
                        if (STATUS.get("gem_ziel") or {}).get("id") == sid:
                            STATUS["gem_ziel"] = None
                        verlauf_eintrag(f"Skill {gruppe['name']} entfernt")
                    elif d.get("aktion") == "support_weg":
                        gruppe["supports"] = [s for s in gruppe["supports"] if s["name"] != d.get("name")]
                    else:
                        return self._json({"fehler": "Unbekannte Aktion."}, 400)
                    sk["geaendert"] = jetzt()
                    schreib_json(C.skills, sk)
                return self._json(skills_antwort())
            if u == "/api/lager/mode":
                STATUS["lager_modus"] = bool(d.get("an"))
                return self._json({"ok": True, "lager_modus": STATUS["lager_modus"]})
            if u == "/api/lager/set":
                lager_setzen(str(d["name"]), int(d["anzahl"]))
                return self._json({"ok": True})
            if u == "/api/ai/check":
                return self._json(ki_check(d.get("ids") or []))
            if u == "/api/ai/aufbewahrt":
                return self._json(ki_aufbewahrt())
            if u == "/api/ai/gesamt":
                return self._json(ki_gesamt())
            if u == "/api/ai/frage":
                return self._json(ki_frage(str(d.get("frage") or "")))
            if u == "/api/patch/pruefen":
                patch_wiki_pruefen()
                return self._json(patch_status())
            if u == "/api/spieldaten/pruefen":
                if (STATUS.get("spieldaten") or {}).get("laeuft"):
                    return self._json({"fehler": "Die Prüfung läuft schon."}, 400)
                threading.Thread(target=spieldaten_laden, args=("von Hand",), daemon=True).start()
                return self._json({"ok": True})
            if u == "/api/ai/patch":
                return self._json(patch_auswerten())
            if u == "/api/ai/screenshot":
                return self._json(ki_screenshot())
            if u == "/api/baum":
                return self._json(baum_speichern(str(d.get("art")), d.get("knoten") or {}, d.get("attribute") or {},
                                                 ziel_key=d.get("ziel")))
            if u == "/api/baum/ziele":  # eigene Ziele: neu (leer oder als Kopie), umbenennen, löschen, Endziel festlegen
                with LOCK:
                    stand = baum.lies(C.baum)
                    key, aktion = d.get("key"), d.get("aktion")
                    name = str(d.get("name") or "").strip()[:40]
                    if aktion == "neu":
                        if not name:
                            return self._json({"fehler": "Bitte einen Namen angeben."}, 400)
                        key = "e-" + secrets.token_hex(3)
                        vorlage = baum.ziel_holen(stand, d["kopie_von"]) if baum.gueltiger_key(stand, d.get("kopie_von")) else None
                        stand["ziele"][key] = {"name": name, "knoten": dict(vorlage["knoten"]) if vorlage else {},
                                               "attribute": dict(vorlage["attribute"]) if vorlage else {}, "geaendert": jetzt(),
                                               "quelle": f"Kopie von {baum.ziel_name(stand, d['kopie_von'])}" if vorlage else "eigenes Ziel"}
                        verlauf_eintrag(f"Passivbaum: eigenes Ziel „{name}“ angelegt")
                    elif aktion == "umbenennen" and baum.ist_eigenes(key) and key in stand["ziele"] and name:
                        stand["ziele"][key]["name"] = name
                    elif aktion == "loeschen" and baum.ist_eigenes(key) and key in stand["ziele"]:
                        verlauf_eintrag(f"Passivbaum: eigenes Ziel „{stand['ziele'][key].get('name')}“ gelöscht")
                        del stand["ziele"][key]
                        if stand.get("endziel") == key:
                            stand["endziel"] = "ende"
                        key = None
                    elif aktion == "endziel" and (key == "ende" or (baum.ist_eigenes(key) and key in stand["ziele"])):
                        stand["endziel"] = key
                        verlauf_eintrag(f"Passivbaum: Endziel ist jetzt „{baum.ziel_name(stand, key)}“")
                    else:
                        return self._json({"fehler": "Unbekannte Aktion."}, 400)
                    schreib_json(C.baum, stand)
                return self._json(baum_antwort(key))
            if u == "/api/baum/screenshot":
                return self._json(baum_screenshot(str(d.get("art")), d.get("bild"), d.get("ziel")))
            return self._send(404, b"not found", "text/plain")
        except Exception as e:  # noqa: BLE001
            return self._json({"fehler": str(e)}, 500)


def ausgabe_in_datei() -> None:
    """Ohne Konsolenfenster (pythonw) gibt es kein stdout: Meldungen und Fehler landen in _app\\armory.log."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    log = APP_DIR / "armory.log"
    if log.exists() and log.stat().st_size > 2_000_000:
        log.replace(log.with_name("armory.old.log"))
    f = open(log, "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = f
    print(f"\n===== {jetzt()} PoE 2 Armory =====")



# --- Profile (ein Ordner pro Charakter) und Einrichtung ---------------------------------------------

BASIS: Path = APP_DIR.parent  # Ordner mit den Charakter-Ordnern und armory-profile.json (main setzt ihn)
SCHWERPUNKTE = ("zauber", "angriffe", "minions", "totems", "crit", "physisch", "feuer", "kaelte", "blitz", "chaos",
                "ailments", "dot", "flueche")
WAFFEN_KLASSEN = ("Staves", "Wands", "Sceptres", "Foci", "Quarterstaves", "Bows", "Crossbows", "Quivers", "Talismans",
                  "Spears", "One Hand Maces", "Two Hand Maces", "One Hand Swords", "Two Hand Swords", "One Hand Axes",
                  "Two Hand Axes", "Flails", "Daggers", "Claws", "Shields", "Bucklers", "Traps")
SCHRITT_IDS = ("charakter", "build", "ausruestung", "charakterfenster", "quests", "baum", "skills", "lager")


def schwerpunkte() -> list[str]:
    return (lies_char().get("build") or {}).get("schwerpunkte") or []


def profil_wechseln(ordner: str, grund: str = "") -> None:
    global C
    if STATUS.get("ki_aktiv"):
        raise RuntimeError("Die KI arbeitet gerade für den aktuellen Charakter. Bitte warten, bis die Antwort da ist.")
    p = BASIS / ordner
    if ordner not in {x["ordner"] for x in charaktere.liste(BASIS)} or not p.is_dir():
        raise RuntimeError("Profil nicht gefunden.")
    with LOCK:
        C = Pfade(p)
        d = charaktere.index(BASIS)
        d["aktiv"] = ordner
        charaktere.index_schreiben(BASIS, d)
        for k in ("lager_modus", "gem_modus", "ausruestung_modus"):
            STATUS[k] = False
        STATUS["gem_ziel"] = None
    try:
        quests_aus_guide_ergaenzen()
    except Exception as e:  # noqa: BLE001
        uebersetzung.melden(f"Quest-Belohnungen aus dem Guide nicht übernommen: {e}")
    name = lies_char().get("name") or ordner
    uebersetzung.melden(f"Profil: {name}" + (f" ({uebersetzung.ls(grund)})" if grund else ""))
    hinweis_setzen("profil", f"Charakter: {name}", grund or "Profil gewechselt.")


def profil_fuer_name(name: str) -> str | None:
    """Ordner eines anderen Profils mit diesem Charakternamen (für den Wechsel per Spiel-Log)."""
    return next((p["ordner"] for p in charaktere.liste(BASIS) if p["name"] == name and not p["aktiv"]), None)


def klassen_liste() -> list[dict]:
    try:
        if not (baum.DIR / "kompakt.json").exists():
            baum.sicherstellen()
        kl = baum.kompakt()["klassen"]
    except Exception:  # noqa: BLE001 - ohne Baumdaten bleibt die Liste leer
        kl = []
    return [{"name": k["name"], "aszendenzen": [a["name"] for a in k["aszendenzen"] if not re.search(r"\d$", a["name"])]}
            for k in kl if k["aszendenzen"]]


def klasse_teile(char: dict) -> tuple[str, str]:
    if not (baum.DIR / "kompakt.json").exists():
        return "", ""
    kl, asz = baum.klasse_finden(char.get("klasse", ""))
    return (kl or {}).get("name", ""), (asz or {}).get("name", "")


def klasse_text(klasse: str, asz: str, build: str) -> str:
    return klasse + (f" / {asz}" if asz else "") + (f" ({build})" if build else "")


def einrichtung_status() -> dict:
    char = lies_char()
    e = char.get("einrichtung") or {}
    ok = e.get("bestaetigt") or {}
    equip, _ = lies_ausruestung()
    gear = [s for s in poeitem.GEAR_SLOTS if equip.get(s)]
    kl, asz = klasse_teile(char)
    bname = (char.get("build") or {}).get("name") or ""
    build_da = bool(bname) or bool(re.search(r"(?m)^## Build:", lies(C.wissen)))
    a = char.get("abgleich") or {}
    try:
        stand = baum.lies(C.baum)
        ist_n, ziel_n = len(stand["ist"]["knoten"]), len(stand["ziel"]["knoten"])
    except Exception:  # noqa: BLE001
        ist_n = ziel_n = 0
    skills_n = len(lies_json(C.skills, {}).get("skills", [])) if C.skills.exists() else 0
    lager_n = len(lies_lager()["items"])
    quests_n = sum(1 for q in char.get("quests", []) if q.get("erledigt"))
    lv = int(char.get("level") or 1)
    modus = char.get("modus") or {}
    s = [
        {"id": "charakter", "titel": "Charakter", "pflicht": True, "erledigt": bool(char.get("name") and kl),
         "info": f"{char.get('name')} · {klasse_text(kl, asz, '')} · Level {lv}" if char.get("name") else "",
         "warum": "Der Name verbindet das Spiel-Log mit diesem Profil (Level-ups, Tode, Akt). Die Klasse bestimmt den Passivbaum."},
        {"id": "build", "titel": "Build", "pflicht": True, "erledigt": build_da, "info": bname or build_name() if build_da else "",
         "warum": "Ohne Build weiß die KI nicht, welche Mods für dich zählen und welche Items nutzlos sind."},
        {"id": "ausruestung", "titel": "Ausrüstung", "pflicht": True,
         "erledigt": bool(gear) and bool(ok.get("ausruestung") or len(gear) >= 8), "info": f"{len(gear)} von 10 Plätzen",
         "warum": "Jeder Drop wird mit dem verglichen, was du trägst: Resis, Leben, Attribut-Anforderungen."},
        {"id": "charakterfenster", "titel": "Charakterfenster", "pflicht": True, "erledigt": bool(a),
         "info": f"Abgleich {a['zeit'][8:10]}.{a['zeit'][5:7]}. bei Level {a.get('level')}" if a else "",
         "warum": "Aus den Werten im Spiel berechnet die App deine Grund-Attribute und Resis. Erst damit stimmen Anforderungen und Resis."},
        {"id": "quests", "titel": "Quest-Belohnungen", "pflicht": False, "erledigt": bool(ok.get("quests") or lv <= 2 or quests_n),
         "info": f"{quests_n} abgehakt", "warum": "Resi-, Leben- und Spirit-Belohnungen fließen in die Berechnung ein."},
        {"id": "baum", "titel": "Passivbaum", "pflicht": False, "erledigt": bool(ist_n or ok.get("baum")),
         "info": f"Ist {ist_n} Punkte, Ziel {ziel_n}", "warum": "Die KI sieht, was du geskillt hast und was laut Guide fehlt."},
        {"id": "skills", "titel": "Skills", "pflicht": False, "erledigt": bool(skills_n or ok.get("skills")),
         "info": f"{skills_n} Skills", "warum": "Gem-Anforderungen zählen bei den Attributen mit, +Level-Mods werden pro Skill bewertet."},
        {"id": "lager", "titel": "Lager", "pflicht": False, "erledigt": bool(lager_n or ok.get("lager")),
         "info": f"{lager_n} Sorten", "warum": "Die KI schlägt Crafts nur mit Währung vor, die du wirklich hast."},
    ]
    offen = [x for x in s if x["pflicht"] and not x["erledigt"]]
    return {"schritte": s, "offen": bool(offen), "spaeter": bool(e.get("spaeter")), "neu": not char.get("name"),
            "ordner": C.dir.name,
            "charakter": {"name": char.get("name", ""), "klasse": kl, "aszendenz": asz, "level": lv, "akt": int(char.get("akt") or 1),
                          "handel": modus.get("handel", True), "hardcore": bool(modus.get("hardcore"))},
            "build": ({**(char.get("build") or {"name": build_name()}), "waffen": char.get("relevante_waffen", [])} if build_da else None),
            "build_text": (re.search(r"(?ms)^## Build:.*?(?=^## |\Z)", lies(C.wissen)) or [""])[0].strip(),
            "ausruestung": {sl: equip[sl]["name"] for sl in poeitem.GEAR_SLOTS + ["flask1", "flask2", "charm1", "charm2", "charm3"]
                            if equip.get(sl)},
            "abgleich": a, "modus": bool(STATUS.get("ausruestung_modus")),
            "quests": [{k: q.get(k) for k in ("id", "akt", "name", "belohnung", "erledigt")} for q in char.get("quests", [])]}


def einrichtung_kurz() -> dict:
    """Für /api/state: nur, ob Pflichtschritte fehlen."""
    try:
        st = einrichtung_status()
    except Exception:  # noqa: BLE001
        return {"offen": False}
    return {"offen": st["offen"], "spaeter": st["spaeter"], "erledigt": sum(1 for x in st["schritte"] if x["erledigt"]),
            "gesamt": len(st["schritte"])}


def einrichtung_slot(item: dict) -> str | None:
    """Slot für ein im Ausrüstungs-Modus kopiertes Item; None, wenn genau dieses Item schon erfasst ist."""
    equip, roh = lies_ausruestung()
    norm = lambda t: (t or "").replace("\r\n", "\n").strip()  # noqa: E731
    if any(norm(t) == norm(item.get("text")) for t in roh.values()):
        return None
    typ, kl = poeitem.slot_typ(item["klasse"]), item["klasse"]

    def frei(*slots):
        return next((x for x in slots if not equip.get(x)), slots[0])
    if typ == "ring":
        return frei("ring1", "ring2")
    if typ == "charm":
        return frei("charm1", "charm2", "charm3")
    if typ == "flask":
        return "flask2" if "Mana" in kl else "flask1"
    if typ == "weapon":
        w = equip.get("weapon")
        if w and kl not in poeitem.TWO_HANDED and w["klasse"] not in poeitem.TWO_HANDED and not equip.get("offhand"):
            return "offhand"  # zweite Einhandwaffe
        return "weapon"
    return typ


SYSTEM_BUILD = ("Du richtest in einer lokalen Path-of-Exile-2-App (Version 1.0) einen Charakter ein. Aus dem Guide bzw. der "
                "Beschreibung des Spielers fasst du die Regeln zusammen, nach denen die App und du später Items bewerten. "
                "Antworte nur mit JSON.")


def einrichtung_build(guide: str, beschreibung: str, link: str) -> dict:
    guide, beschreibung, link = guide.strip()[:80000], beschreibung.strip()[:3000], link.strip()[:300]
    if len(guide) < 200 and len(beschreibung) < 15:
        raise RuntimeError("Bitte den Guide-Text einfügen oder den Build in ein paar Sätzen beschreiben.")
    char = lies_char()
    kl, asz = klasse_teile(char)
    modus = char.get("modus") or {}
    auftrag = (
        f"# Charakter\nKlasse: {kl or char.get('klasse') or 'unbekannt'}, Aszendenz: {asz or 'noch keine'}, Level {char.get('level')}, "
        f"Spielmodus: {'Handel' if modus.get('handel', True) else 'SSF (kein Handel)'}, {'Hardcore' if modus.get('hardcore') else 'Softcore'}\n\n"
        + (f"# Guide (vom Spieler eingefügt)\n{guide}\n\n" if guide else "")
        + (f"# Beschreibung des Spielers\n{beschreibung}\n\n" if beschreibung else "")
        + "# Auftrag\nFasse den Build für die Item-Bewertung zusammen. Antworte nur mit JSON:\n"
        '{"build_name": "kurzer Name", "abschnitt": "Markdown, beginnt mit ## Build: <Name>", "relevante_waffen": [], '
        '"schwerpunkte": [], "schluesselwoerter": [], "haendler_regex": null, "unsicher": []}\n'
        f"Regeln für „abschnitt“ ({uebersetzung.name()}, knappe Stichpunkte, höchstens etwa 25 Zeilen):\n"
        "- Hauptskills und Spielweise, Aszendenz-Reihenfolge, wenn genannt.\n"
        "- Offensive Prioritäten als nummerierte Reihenfolge (welche Mods zählen).\n"
        "- Defensive Prioritäten (Leben/ES/Armour/Evasion, Resis, Movement Speed).\n"
        "- Waffe und Offhand (welche Basen), wichtige Uniques, Ziele pro Akt, wenn der Guide welche nennt.\n"
        "- Welche Attribute die Gems vor allem brauchen.\n"
        "- Was für den Build nutzlos ist (Mods, Itemklassen).\n"
        "- Nichts erfinden: Was weder Guide noch Beschreibung hergeben, gehört in „unsicher“.\n"
        f"relevante_waffen: Waffen- und Offhand-Klassen des Builds, nur Werte aus {list(WAFFEN_KLASSEN)}.\n"
        f"schwerpunkte: nur Werte aus {list(SCHWERPUNKTE)}.\n"
        "schluesselwoerter: bis 30 Namen von Skills, Supports, Aszendenz-Knoten, Keystones und Uniques des Builds (englisch, wie im Spiel).\n"
        "haendler_regex: ein Such-Regex für Händler, wenn der Guide einen nennt (genau übernehmen), sonst null."
    )
    r = frag_ki(auftrag, system=SYSTEM_BUILD, timeout=420, json_antwort=True)
    m = re.search(r"\{.*\}", r["antwort"], re.S)
    if not m:
        raise RuntimeError("Die KI hat keine Build-Zusammenfassung geliefert. Bitte noch einmal versuchen.")
    j = json.loads(m.group(0))
    name = str(j.get("build_name") or "").strip()[:80] or "Build"
    abschnitt = str(j.get("abschnitt") or "").strip()
    if not abschnitt.startswith("## Build"):
        abschnitt = f"## Build: {name}\n{abschnitt}"
    with LOCK:
        if guide:
            schreib(C.guide, guide)
        schreib(C.wissen, charaktere.wissen_build_setzen(lies(C.wissen), abschnitt))
        char = lies_char()
        char["build"] = {"name": name, "schwerpunkte": [x for x in j.get("schwerpunkte") or [] if x in SCHWERPUNKTE],
                         "schluesselwoerter": [str(x)[:60] for x in j.get("schluesselwoerter") or []][:30], "link": link,
                         "stand": jetzt(), "unsicher": [str(x)[:200] for x in j.get("unsicher") or []][:8]}
        char["relevante_waffen"] = [w for w in j.get("relevante_waffen") or [] if w in WAFFEN_KLASSEN]
        kl, asz = klasse_teile(char)
        if kl:
            char["klasse"] = klasse_text(kl, asz, name)
        schreib_json(C.charakter, char)
        rx = str(j.get("haendler_regex") or "").strip()
        if rx:
            strings = lies_suchen()
            if rx not in {x["string"] for x in strings}:
                strings.append({"id": secrets.token_hex(4), "name": "Händler: Gear für den Build (aus dem Guide)", "string": rx[:250],
                                "quelle": "Guide", "erklaerung": "Von der KI aus dem Guide übernommen.", "erstellt": jetzt()})
                schreib_json(C.suchen, {"strings": strings})
    try:
        quests_aus_guide_ergaenzen()
    except Exception as e:  # noqa: BLE001
        uebersetzung.melden(f"Quest-Belohnungen aus dem Guide nicht übernommen: {e}")
    ki_verlauf("Einrichtung: Build", abschnitt)
    verlauf_eintrag(f"Build eingerichtet: {name}.")
    return {"abschnitt": abschnitt, "name": name, "unsicher": char["build"]["unsicher"],
            "schwerpunkte": char["build"]["schwerpunkte"], "waffen": char["relevante_waffen"]}


def einrichtung_aktion(d: dict) -> dict:
    a = d.get("aktion")
    if a == "charakter":
        name = re.sub(r"\s+", "", str(d.get("name") or ""))[:40]
        klassen = {k["name"]: k["aszendenzen"] for k in klassen_liste()}
        kl, asz = str(d.get("klasse") or ""), str(d.get("aszendenz") or "")
        if not name:
            raise RuntimeError("Bitte den Charakternamen eintragen, genau wie im Spiel.")
        if klassen and kl not in klassen:
            raise RuntimeError("Bitte eine Klasse wählen.")
        if asz and asz not in klassen.get(kl, []):
            asz = ""
        andere = profil_fuer_name(name) or (C.dir.name if d.get("neu") and lies_char().get("name") == name else None)
        if andere:
            raise RuntimeError(f"Für „{name}“ gibt es schon ein Profil (Ordner „{andere}“).")
        if d.get("neu"):
            ordner = charaktere.anlegen(BASIS, name, C.dir).name
            idx = charaktere.index(BASIS)
            idx["profile"].append({"ordner": ordner, "erstellt": jetzt()})
            charaktere.index_schreiben(BASIS, idx)
            profil_wechseln(ordner, "neu angelegt")
        with LOCK:
            char = lies_char()
            alt_name = char.get("name")
            char["name"] = name
            char["klasse"] = klasse_text(kl, asz, (char.get("build") or {}).get("name") or "")
            char["level"] = max(1, min(100, int(d.get("level") or 1)))
            char["akt"] = max(1, min(7, int(d.get("akt") or 1)))
            char["modus"] = {"handel": bool(d.get("handel", True)), "hardcore": bool(d.get("hardcore"))}
            char.setdefault("einrichtung", {})
            schreib_json(C.charakter, char)
        verlauf_eintrag(f"Charakter eingerichtet: {name}, {klasse_text(kl, asz, '')}, Level {char['level']}, Akt {char['akt']}."
                        if not alt_name else f"Charakterdaten geändert: {name}, {klasse_text(kl, asz, '')}.")
    elif a == "build":
        erg = einrichtung_build(str(d.get("guide") or ""), str(d.get("beschreibung") or ""), str(d.get("link") or ""))
        return {**einrichtung_status(), "build_ergebnis": erg}
    elif a == "modus":
        STATUS["ausruestung_modus"] = bool(d.get("an"))
        if STATUS["ausruestung_modus"]:
            STATUS["lager_modus"] = STATUS["gem_modus"] = False
    elif a in ("bestaetigen", "spaeter", "slot_leeren", "quests_bis"):
        with LOCK:
            char = lies_char()
            e = char.setdefault("einrichtung", {})
            if a == "bestaetigen" and d.get("id") in SCHRITT_IDS:
                e.setdefault("bestaetigt", {})[d["id"]] = bool(d.get("wert", True))
            elif a == "spaeter":
                e["spaeter"] = bool(d.get("wert", True))
            elif a == "slot_leeren":
                if d.get("slot") not in poeitem.GEAR_SLOTS + ["flask1", "flask2", "charm1", "charm2", "charm3"]:
                    raise RuntimeError("Unbekannter Slot.")
                setze_slot(d["slot"], "")
            elif a == "quests_bis":
                bis = int(d.get("akt") or 0)
                for q in char.get("quests", []):
                    if not q["id"].startswith("aufstieg"):
                        q["erledigt"] = q.get("akt", 99) < bis or (q.get("erledigt") and q.get("akt", 99) >= bis)
            schreib_json(C.charakter, char)
    else:
        raise RuntimeError("Unbekannte Aktion.")
    return einrichtung_status()


def main():
    global C, BASIS, OFFLINE
    ausgabe_in_datei()
    ap = argparse.ArgumentParser(prog="server.py", description="PoE 2 Armory: local web app and overlay for Path of Exile 2")
    ap.add_argument("--folder", "--ordner", dest="ordner", help="use this character folder (default: the last active profile)")
    ap.add_argument("--base", "--basis", dest="basis", help="folder that holds the character folders (default: next to _app)")
    ap.add_argument("--port", type=int, default=8737, help="port on 127.0.0.1 (default: 8737, the next free one if taken)")
    ap.add_argument("--no-browser", "--kein-browser", dest="kein_browser", action="store_true", help="do not open the browser")
    ap.add_argument("--no-logger", "--kein-logger", dest="kein_logger", action="store_true", help="do not watch Ctrl+Alt+C")
    ap.add_argument("--no-overlay", "--kein-overlay", dest="kein_overlay", action="store_true", help="do not start the overlay")
    ap.add_argument("--offline", action="store_true", help="no automatic downloads (patch notes, game data, images)")
    ap.add_argument("--game-data", "--spieldaten", dest="spieldaten", help="other folder for the game data (for tests)")
    ap.add_argument("--game-log", "--spiel-log", dest="spiel_log", help="path to Path of Exile 2\\logs\\Client.txt (default: found automatically)")
    args = ap.parse_args()
    BASIS = Path(args.basis).resolve() if args.basis else (Path(args.ordner).resolve().parent if args.ordner else APP_DIR.parent)
    charaktere.einstellungen_umbenennen(BASIS)
    sprache()  # vor dem ersten Profil: Es wird in dieser Sprache angelegt
    C = Pfade(charaktere.einrichten(BASIS, args.ordner))
    global SPIEL_LOG
    SPIEL_LOG = Path(args.spiel_log) if args.spiel_log else finde_spiel_log()
    uebersetzung.melden(f"Spiel-Log: {SPIEL_LOG or 'nicht gefunden (Händler-Erkennung aus)'}", zeit=False)
    if not C.dir.is_dir():
        sys.exit(uebersetzung.ls(f"Ordner nicht gefunden: {C.dir}"))

    try:
        alte = alte_instanzen_beenden(args.port)
    except Exception as e:  # noqa: BLE001 - die Prüfung darf den Start nie verhindern
        uebersetzung.melden(f"Prüfung auf eine laufende Armory fehlgeschlagen: {e}", zeit=False)
        alte = []
    if alte:
        uebersetzung.melden(f"Eine ältere Armory lief noch (Prozess {', '.join(map(str, alte))}) und wurde beendet. "
                            "Ihr altes Konsolenfenster kannst du schließen.", zeit=False)
    server = None
    for port in range(args.port, args.port + 20):
        try:
            server = EinzelServer(("127.0.0.1", port), Handler)
            STATUS["port"] = port
            break
        except OSError:
            continue
    if not server:
        sys.exit(uebersetzung.ls("Kein freier Port gefunden."))

    if not args.kein_logger and os.name == "nt":
        threading.Thread(target=logger_schleife, daemon=True).start()
        threading.Thread(target=alter_logger_pruefen, daemon=True).start()
    if args.spieldaten:
        spieldaten.DIR = Path(args.spieldaten).resolve()
    OFFLINE = args.offline
    if not args.offline:
        threading.Thread(target=pruef_schleife, daemon=True).start()
    try:
        quests_aus_guide_ergaenzen()
    except Exception as e:  # noqa: BLE001 - der Start darf daran nicht scheitern
        uebersetzung.melden(f"Quest-Belohnungen aus dem Guide nicht übernommen: {e}")
    if SPIEL_LOG:
        threading.Thread(target=spiel_log_schleife, daemon=True).start()
    threading.Thread(target=sicherung_schleife, daemon=True).start()
    url = f"http://127.0.0.1:{STATUS['port']}/"
    uebersetzung.melden(f"PoE 2 Armory läuft: {url}", zeit=False)
    uebersetzung.melden(f"Charakter-Ordner: {C.dir}", zeit=False)
    uebersetzung.melden("Im Spiel Strg+Alt+C drücken, Items landen in der Beute. Beenden: Taskleisten-Symbol → „Armory beenden“.", zeit=False)
    # Ohne Overlay gibt es auch kein Taskleisten-Symbol: dann den Browser zeigen
    ohne_overlay = not args.kein_overlay and os.name == "nt" and not overlay_starten()
    if not args.kein_browser or ohne_overlay:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
