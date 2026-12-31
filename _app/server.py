# -*- coding: utf-8 -*-
"""PoE 2 Armory: local web app, listens on 127.0.0.1 only.

Start it with "Start Armory.cmd" in the main folder. The data stays in the text files of the character folder, so it can also
be used in a chat with an AI.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import ctypes
import ctypes.wintypes as wt
import functools
import hashlib
import io
import json
import os
import platform
import queue
import re
import secrets
import shutil
import socket
import struct
import subprocess
import tempfile
import sys
import threading
import time
import webbrowser
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import updates

if __name__ == "__main__" and (found := updates.repair(Path(__file__).resolve().parent.parent)):  # before anything else is loaded, it can be of two versions
    if found == "restart":
        updates.start_again(Path(__file__).resolve().parent.parent)
    sys.exit("The app is being updated right now and starts by itself.")

import tree
import tree_log
import build_file
import images
import introduction
import loading
import characters
import deaths
import pob_calc
import pob_code
import endgame
import campaign
import ai
import poeitem
import quests
import gamedata
import game_keys
import game_language
import item_card
import item_summary
import network
import next_steps
import search_builder
import self_test
import translation
import trouble
import wanted
import crafts

APP_DIR = Path(__file__).resolve().parent
MAIN_DIR = APP_DIR.parent  # here lie its programs and its updates. The characters can be somewhere else, see BASE
STATIC = APP_DIR / "static"
LOCK = threading.RLock()
TOKEN = secrets.token_hex(16)
INSTANCE = secrets.token_hex(4)  # changes with every start: this is how the overlay and the page notice a restart
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
STATUS = {"logger": False, "stash_mode": False, "vendor_mode": False, "keep_mode": False, "gem_mode": False, "gem_target": None,
          "last": None, "port": None, "area": None, "note": None, "translating": 0}
LOADING = loading.Loading()

SLOT_HEADERS = {
    "weapon": "weapon", "offhand": "offhand", "helmet": "helmet", "body": "body", "amulet": "amulet",
    "ring1": "ring1", "ring2": "ring2", "ring3": "ring3", "gloves": "gloves", "boots": "boots", "belt": "belt",
    "life flask": "flask1", "mana flask": "flask2", "charm1": "charm1", "charm2": "charm2",
    "charm3": "charm3", "charm4": "charm4", "charm5": "charm5", "charm6": "charm6", "gold": "gold",
    **{s: s for s in poeitem.SET_SLOTS},
}
# Header lines in gear.txt until December 2026. They stay in the file and are still read
OLD_SLOT_HEADERS = {"waffe": "weapon", "kopf": "helmet", "brust": "body", "amulett": "amulet", "hände": "gloves", "füße": "boots",
                    "gürtel": "belt", "leben flask": "flask1"}
ARCHIVE_OLD = "before the app"  # subfolder of the archive for notes from the time before the app
HEADER_FOR_SLOT = {slot: header + ":" for header, slot in SLOT_HEADERS.items()}  # new blocks get the header that the reader knows

C = None  # paths of the character folder, see main()
ASKED = threading.local()  # example: the paths of the example character, as long as this thread answers for the tour. other: of a character that is not the active one any more


class Paths:
    def __getattribute__(self, name: str):
        """The tour shows another character. Only its own requests see it, everything else goes on with the real one: the game log, copied items, the other window."""
        return object.__getattribute__(getattr(ASKED, "example", None) or getattr(ASKED, "other", None) or self, name)

    def __init__(self, folder: Path):
        self.dir = folder.resolve()
        self.gear = self.dir / "gear.txt"
        self.drops = self.dir / "drops.txt"
        self.history = self.dir / "history.md"
        self.goals = self.dir / "goals.json"
        self.patch_md = self.dir / "patch-status.md"
        self.patch_json = self.dir / "patch-status.json"
        self.knowledge = self.dir / "knowledge.md"
        self.character = self.dir / "character.json"
        self.stash = self.dir / "stash.json"
        self.tree = self.dir / "passive-tree.json"
        self.kept = self.dir / "kept.json"
        self.skills = self.dir / "skills.json"
        self.searches = self.dir / "search-strings.json"
        self.guide_gems = self.dir / "guide-gems.json"
        self.guide = self.dir / "guide.txt"
        self.deaths = self.dir / "deaths.json"
        self.maps = self.dir / "maps.json"
        self.endgame = self.dir / "endgame.json"
        self.guide_gear = self.dir / "guide-gear.json"
        self.before_build = self.dir / "before-build-file.json"
        self.before_code = self.dir / "before-pob-code.json"
        self.at_sync = self.dir / "at-last-sync.json"
        self.ai = self.dir / "ai-history.md"
        self.archive = self.dir / "archive"
        self.images = self.dir / "images"


@contextlib.contextmanager
def as_character(paths: Paths | None):
    """Everything in here is about this character. None: the real one, also while the tour is answered."""
    before, ASKED.example = getattr(ASKED, "example", None), paths
    try:
        yield
    finally:
        ASKED.example = before


def is_example() -> bool:
    return getattr(ASKED, "example", None) is not None


@contextlib.contextmanager
def ai_at_work():
    """No change of the character while the AI works for it, from the first look at its data until the answer is stored. With Path of Building 2 a question alone takes seconds."""
    with LOCK:
        STATUS["ai_active"] = active = STATUS.get("ai_active", 0) + 1
    try:
        if active == 1:
            ai.know_context()  # everything below is shortened to what the model can take
        yield
    finally:
        with LOCK:
            STATUS["ai_active"] -= 1
            change = not STATUS["ai_active"] and STATUS.get("waiting_for")
        if change:
            threading.Thread(target=make_the_change, daemon=True).start()


# --- Files ---------------------------------------------------------------------------------

def read(p: Path) -> str:
    try:
        return translation.read_text(p)
    except FileNotFoundError:
        return ""


def write(p: Path, text: str) -> None:
    translation.save(p, text)


def append(p: Path, text: str, newline: str | None = "") -> None:
    """Adds something at the end. A file that an editor has saved as UTF-16 becomes UTF-8 first, otherwise nobody could read the rest.
    If its last line is not complete, the new text gets a line of its own: otherwise it would belong to the entry before. If the disk is full, nothing half stays behind."""
    if translation.exists(p) and translation.read_bytes(p)[:2] in translation.UTF16:
        write(p, read(p))
    old = translation.read_bytes(p) if translation.exists(p) else b""
    try:
        with translation.patiently(lambda: open(p, "a", encoding="utf-8", newline=newline)) as f:
            f.write("\n" * (old[-1:] not in (b"", b"\n")) + text)
    except OSError:
        if p.exists():
            os.truncate(p, len(old))
        raise


def read_json(p: Path, default):
    try:
        return json.loads(read(p)) if translation.exists(p) else default
    except json.JSONDecodeError:
        return default


def write_json(p: Path, data) -> None:
    write(p, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def archive_file() -> Path:
    C.archive.mkdir(exist_ok=True)
    return C.archive / f"{datetime.now():%Y-%m-%d}_app.txt"


def put_in_archive(entries: list[tuple[str, str]]) -> None:
    if not entries:
        return
    append(archive_file(), "".join(f"===== {header} =====\r\n{text.strip()}\r\n\r\n" for header, text in entries))


def remove_from_archive(file: Path, entries: list[tuple[str, str]]) -> None:
    """Items that are worn again are not in the archive any more."""
    if not entries or not file.is_file():
        return
    content = file.read_bytes().decode("utf-8", "surrogateescape")  # your own notes in another encoding stay as they are
    for header, text in entries:
        content = content.replace(f"===== {header} =====\r\n{text.strip()}\r\n\r\n", "", 1)
    if content.strip():
        file.write_bytes(content.encode("utf-8", "surrogateescape"))
    else:
        file.unlink()


# --- drops.txt -------------------------------------------------------------------------------

_DROP_HDR = re.compile(r"^===== (.+?) =====[ \t]*\r?$", re.M)


def _split_header(header: str) -> tuple[str, bool]:
    """'2026-12-17 00:15:48 · Vendor' -> (time, is it a vendor item). Older entries also name the vendor: 'Vendor: Servi'."""
    stamp, _, rest = header.strip().partition(" · ")
    return stamp, rest.startswith(tuple(translation.in_all_languages("Vendor")))


def drop_header(e: dict) -> str:
    return e["time"] + (f" · {translation.word('Vendor')}" if e.get("vendor") else "")


def read_drops() -> list[dict]:
    parts = _DROP_HDR.split(read(C.drops))
    out = []
    for i in range(1, len(parts), 2):
        (stamp, vendor), text = _split_header(parts[i]), parts[i + 1].replace("\r\n", "\n").strip()
        if text:
            eid = hashlib.sha1(f"{stamp}\n{text}".encode()).hexdigest()[:12]
            out.append({"id": eid, "time": stamp, "text": text, "vendor": vendor})
    return out


def write_drops(entries: list[dict]) -> None:
    if not entries:
        C.drops.unlink(missing_ok=True)
        return
    write(C.drops, "".join(f"===== {drop_header(e)} =====\r\n{e['text'].replace(chr(10), chr(13) + chr(10))}\r\n\r\n"
                           for e in entries))


def new_drop(text: str, vendor_mode: bool | None = None) -> bool:
    """Saves a copied item. Returns whether it counts as a vendor item (vendor mode, None: as it is now)."""
    # The clipboard has Windows line endings; inside the app texts are compared with \n, as when reading drops.txt.
    e = {"time": now(), "text": text.replace("\r\n", "\n").strip()}
    e["vendor"] = (STATUS["vendor_mode"] if vendor_mode is None else vendor_mode) and not re.search(r"(?m)^Note: ~(b/o|price) ", e["text"])  # with a price note it is a market offer
    with LOCK:
        append(C.drops, f"===== {drop_header(e)} =====\r\n{e['text'].replace(chr(10), chr(13) + chr(10))}\r\n\r\n")
    return e["vendor"]


# --- Game log (Client.txt): area --------------------------------------------------------------------
# The game writes area changes to logs\Client.txt. Everything is only read locally; the AI gets at most the area, never lines of the chat.

GAME_LOG: Path | None = None
_LOG_LINE = re.compile(r"^(\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2}) \d+ \w+ \[(?:INFO|DEBUG) Client \d+\] (.*)$")
_LOG_TIME = re.compile(r"^(\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2}) (?:.*(LOG FILE OPENING))?")  # the game writes it at every start
_LOG_CACHE: dict = {"key": None, "place": None}


def find_game_log() -> Path | None:
    candidates = [Path(r"C:\Program Files (x86)\Steam\steamapps\common\Path of Exile 2\logs\Client.txt"),
                  Path(r"C:\Program Files (x86)\Grinding Gear Games\Path of Exile 2\logs\Client.txt"),
                  Path(r"C:\Program Files\Grinding Gear Games\Path of Exile 2\logs\Client.txt")]
    for lw in "CDEFGH":
        candidates += [Path(f"{lw}:/SteamLibrary/steamapps/common/Path of Exile 2/logs/Client.txt"),
                       Path(f"{lw}:/Games/Path of Exile 2/logs/Client.txt")]
    vdf = Path(r"C:\Program Files (x86)\Steam\steamapps\libraryfolders.vdf")
    for m in re.finditer(r'"path"\s+"([^"]+)"', read(vdf)):
        candidates.append(Path(m.group(1).replace("\\\\", "\\")) / "steamapps/common/Path of Exile 2/logs/Client.txt")
    found = [k for k in candidates if k.exists()]
    return max(found, key=lambda k: k.stat().st_mtime) if found else None


def game_log_place() -> str | None:
    """Current area from the end of Client.txt (cached)."""
    try:
        st = GAME_LOG.stat() if GAME_LOG else None
    except OSError:
        st = None
    if not st:
        return None
    key = (st.st_size, st.st_mtime_ns)
    if _LOG_CACHE["key"] != key:
        with open(GAME_LOG, "rb") as f:
            f.seek(max(0, st.st_size - 400_000))
            lines = log_text(f.read())
        place = area_id = None
        for z in lines:
            if m := re.search(r' Client \d+\] Generating level \d+ area "([^"]+)"', z):
                area_id = m.group(1)
            elif (m := re.search(r" Client \d+\] \[SCENE\] Set Source \[(.+)\]$", z)) and m.group(1) not in ("(null)", "(unknown)"):
                name = area_in_english(m.group(1), area_id)
                place = place if re.fullmatch(r"Act \d+", name) else name
        _LOG_CACHE.update(key=key, place=place)
    return _LOG_CACHE["place"]


def area_in_english(name: str, area_id: str | None, live: bool = False) -> str:
    """The log names an area in the language of the game, its internal name is the same everywhere. English names stay as they are.

    live: the line was just written, so it is in the current language. Older lines can be from a time when the game ran in another one."""
    if act := game_language.act_named(name):
        return f"Act {act}"
    if language_of_game() == "en":
        return name
    known = gamedata.areas()
    english = known.get(area_id or "", name) if name not in known.values() else name
    if live and english != name:
        _GAME["areas"][english] = name  # for the display
    return english


# --- Following the game log: level-ups, area, act ----------------------------------------------------

_LEVEL_LINE = re.compile(r"^: (.+?) \(([^()]+)\) is now level (\d+)$")  # “(Blood Mage)”


def set_notification(kind: str, title: str, text: str) -> None:
    """Notification for the overlay (small window on top of the game) and the interface."""
    old, d = STATUS.get("note") or {}, dictionary()
    title = d.shown(title) if d else title
    STATUS["note"] = {"id": old.get("id", 0) + 1, "kind": kind, "title": title, "text": text, "time": now()}


def shown_target(target: str, d: "game_language.Dictionary") -> str:
    """Where a copied item has gone, with the names of the game in it: “Gear: Ring 1 (instead of Ruby Ring)”."""
    return re.sub(r"(?<=\(instead of ).+(?=\)$)|(?<=^Support for ).+", lambda m: d.shown(m[0]), target)


def shown_status() -> dict:
    """STATUS for the page: the item you copied last and the one it has replaced are called there as in the game."""
    if is_example():
        return {**STATUS, **dict.fromkeys(("vendor_mode", "keep_mode", "stash_mode", "gem_mode", "gear_mode", "last", "note", "waiting_for")), "area": introduction.AREA}
    if not (d := dictionary()):
        return STATUS
    last, worn = STATUS["last"], STATUS.get("gear_last")
    return {**STATUS, "last": last and {**last, "name": d.shown(last["name"]), "target": shown_target(last["target"], d)},
            "gear_last": worn and {**worn, "old": worn["old"] and d.shown(worn["old"])}}


def next_point() -> dict | None:
    """Next passive point towards the target tree (next to the current tree)."""
    try:
        if not tree.there():
            return None
        status, char = tree.read(C.tree), read_char()
        info = tree_overview(status, char, tree.active_target_key(status, int(char.get("act") or 1)))
        if not (k := info["next_point"]):
            return None
        n = tree.passives(*tree.find_class(char.get("class", "")))[k]
        name, values = tree_texts().get("nodes", {}).get(k) or (n["n"], None)
        whole = lambda x: "; ".join(z for v in x for z in v.split("\n") if z)  # noqa: E731 - some values have several lines
        return {"id": k, "name": n["n"], "value": whole(n["s"]), "type": n["t"], "shown": [name, whole(values or n["s"])]}  # as it is in the game
    except Exception:  # noqa: BLE001 - only a hint
        return None


NOTE_S = 9  # so long the overlay shows a message


def level_message(level: int) -> tuple[str, str]:
    p = next_point()
    text = (f"New passive point. Next towards the target: {p['shown'][0]}" + (f" ({p['shown'][1]})" if p["shown"][1] else "")
            if p else "New passive point: set it in the game (P)." if follows("log_tree")
            else "New passive point: allocate it in the game (P), then add it to the passive tree.")
    return f"Level {level}", text + " · Vendors have new items (search strings: overlay → Campaign)."


def level_reached(level: int, live: bool) -> None:
    with LOCK:
        char = read_char()
        before = int(char.get("level") or 0)
        if level <= before:
            return
        char["level"] = level
        write_json(C.character, char)
    add_to_history(f"Reached level {level} (from the game log)")
    if live:
        set_notification("level", *level_message(level))
        threading.Thread(target=announce_kept, args=(before,), daemon=True).start()


def class_in_log(message: str) -> str:
    """The English name of the class in a level-up of a game in another language."""
    d = dictionary()
    return (d and d.classes.get(game_language.class_named(message).casefold())) or "Class"


def ascended(called: str) -> None:
    """A level-up names the class, and after the ascension the ascendancy instead: “Tamsin (Deadeye) is now level 26”.
    Only fills in what is missing: whoever has chosen one knows it better than an old line of the log."""
    with LOCK:
        char = read_char()
        cl, asc = class_parts(char)
        if not cl or asc or called not in next((k["ascendancies"] for k in class_list() if k["name"] == cl), []):
            return
        char["class"] = class_text(cl, called, (char.get("build") or {}).get("name") or "")
        write_json(C.character, char)
    add_to_history(f"Ascendancy: {called} (from the game log)")


def area_entered(area: str, live: bool) -> None:
    m = re.fullmatch(r"Act (\d+)", area)  # no area: you are still where you were
    if not m:
        STATUS["area"] = area
    ROOM.everything_closed()
    char = read_char()
    quests = char.get("quests", [])
    act_old = int(char.get("act") or 1)
    act_new = int(m.group(1)) if m else campaign.TOWN_ACT.get(area)
    # Only the next act: the log does not name the character, a trip with another one must not change anything
    if act_new == act_old + 1:
        with LOCK:
            char = read_char()
            char["act"] = act_new
            write_json(C.character, char)
        end = act_new >= poeitem.LAST_ACT  # the game has no “Act 7”
        add_to_history(f"Reached the endgame (from the game log: {area})" if end else f"Reached Act {act_new} (from the game log: {area})")
        if live:
            set_notification("act", "Endgame" if end else f"Act {act_new}", resi_warning())
        act_old = act_new
    if not live:
        return
    here = [q for q in quests if q.get("area") == area and not q.get("done") and q.get("act") == act_old]
    if here:
        set_notification("area", area, " · ".join(f"{translation.ls(q['name'])}: {', '.join(map(translation.ls, q['reward'].split(', ')))}" for q in map(quest_in_game, here)))


def resi_warning() -> str:
    """After a change of the act: which resistances fell below 75% and which kept item helps most."""
    z = state()
    b = z["calculated"]
    low = {e: b["resi"][e]["value"] for e in ("fire", "cold", "lightning") if b["resi"][e]["value"] < 75}
    if not low:
        return "All elemental resistances are at 75% despite the higher penalty."
    parts = ["Below 75%: " + ", ".join(f"{poeitem.ELEM_NAME[e]} {w}%" for e, w in low.items())]
    for e in low:
        best = None
        for a in read_kept():
            it = poeitem.parse(a["text"])
            v = poeitem.compare(it, z["equip"], z["char"]) if it else None
            for va in (x for x in (v or {}).get("variants", []) if not x.get("blocked")):
                for r in va["resi"] if va["slot"] not in poeitem.SET_SLOTS else ():  # these values are about the first weapon set
                    if r["act"] == b["act"] and r["element"] == e and r["after"] - r["before"] > (best or (0, 0, ""))[0]:
                        best = (r["after"] - r["before"], va["slot_label"], it["name"])
        if best:
            parts.append(f"{poeitem.ELEM_NAME[e]}: {best[2]} as {best[1]} (+{best[0]})")
    return " · ".join(parts)


# --- What to do next ----------------------------------------------------------------------------------

def best_kept(z: dict, element: str, act: int) -> tuple[int, str, str] | None:
    """The kept item that helps this resistance most and can be worn: (by how much, slot, name)."""
    best = None
    for it in filter(None, (poeitem.parse(a["text"]) for a in read_kept())):
        for va in (x for x in poeitem.compare(it, z["equip"], z["char"])["variants"] if not x.get("blocked")):
            for r in va["resi"] if va["slot"] not in poeitem.SET_SLOTS else ():  # these values are about the first weapon set
                if r["act"] == act and r["element"] == element and r["after"] - r["before"] > (best or (0,))[0]:
                    best = (r["after"] - r["before"], va["slot_label"], it["name"])
    return best


def kept_better(z: dict, above: int = 0) -> list[dict] | None:
    """Kept items that can be worn and are clearly better than what is worn, the best one first: [{"id", "name", "label"}]. above: only those that needed more than this level.
    None as long as Path of Building 2 is still calculating one of them."""
    out, asked, pending, level = [], pob_ready(), False, int(z["char"].get("level") or 1)
    for a in read_kept():
        item = poeitem.parse(a["text"])
        if not item or not above < (item["requirements"].get("level") or 1) <= level:
            continue
        comparison = poeitem.compare(item, z["equip"], z["char"])
        pob_for(item, a["text"], comparison, z["equip"], asked)
        add_summary(comparison, z)
        if not comparison or comparison.get("category") != "gear" or not comparison.get("best"):  # flasks, charms and jewels are a matter of taste
            continue
        pending = pending or any((va.get("pob") or {}).get("pending") for va in comparison["variants"])
        best = next(va for va in comparison["variants"] if va["slot"] == comparison["best"])
        if best["summary"]["tone"] in ("better", "mostly_better"):
            out.append((best["summary"]["score"], {"id": a["id"], "name": item["name"], "label": best["slot_label"]}))
    return None if pending else [x for _, x in sorted(out, key=lambda k: -k[0])]


KEPT_WAIT_S = 31  # with NOTE_S 40 seconds. With a full list of loot the numbers of a new level take 20
_LEVELLED: dict[Path, int] = {}  # for every character with a message about kept items on its way: the level before


def announce_kept(before: int) -> None:
    """After a level-up: which kept item can be worn from now on and is better. Comes after the message about the passive point, not instead of it.
    One message for several levels at once, because the overlay only shows the last one, and only while the character with the new level is open."""
    here, found = C.dir, None
    try:
        if not any(before < ((poeitem.parse(a["text"]) or {}).get("requirements") or {}).get("level", 0) for a in read_kept()):
            return
        with LOCK:
            _LEVELLED[here] = min(before, _LEVELLED.get(here, before))
        time.sleep(NOTE_S)
        with LOCK:
            before = _LEVELLED.pop(here, None)
        if before is None:
            return  # the message of an earlier level is about this one as well
        until = time.monotonic() + KEPT_WAIT_S
        while C.dir == here and (found := kept_better(state(), before)) is None and time.monotonic() < until:
            CALCULATOR.wait(1)
            with LOCK:
                if C.dir == here and _LEVELLED.pop(here, None) is not None:  # another level in the meantime: the next look is about it as well, and it gets its time
                    until = time.monotonic() + NOTE_S + KEPT_WAIT_S
        if found and C.dir == here:
            d = dictionary()
            shown = d.shown(found[0]["name"]) if d else found[0]["name"]
            set_notification("kept", shown, kept_message(found[0]["label"]))
    except Exception as e:  # noqa: BLE001 - only a hint
        translation.problem(e, "announce_kept")


def kept_message(label: str) -> str:
    return f"You can wear it now, and it is better than your {label}. You find it under Kept."


# --- Introduction (introduction.py) ------------------------------------------------------------------

EXAMPLE: dict = {"id": 0, "kind": "", "title": "", "text": ""}  # a message on top of the game that somebody wants to see, the overlay looks for a new id


def overlay_runs() -> bool:
    return OVERLAY["at"] is not None and time.monotonic() - OVERLAY["at"] < 6


def active_features() -> set[str]:
    on = {"ai": not ai.off(), "pob": pob_settings()["on"], "log_tree": follows("log_tree"), "log_quests": follows("log_quests"), "room": bool(OVERLAY["room"]), "overlay": overlay_runs(),
          "endgame": int(read_char().get("act") or 1) >= 7, "gear": STATUS.get("gear_mode") and not STATUS.get("_gear_setup"),
          "vendor": STATUS["vendor_mode"], "keep": STATUS["keep_mode"], "stash": STATUS["stash_mode"], "gem": STATUS["gem_mode"]}
    return {f for f, x in on.items() if x}


def begin_introduction() -> None:
    """At the start. Whoever already has a character does not get the tour after an update."""
    if "introduction" in ai._read():
        return
    known, active = any(p["class"] for p in characters.profiles(BASE)), active_features()
    if read_json(APP_DIR / "overlay" / "settings.json", {}).get("room"):  # the overlay is not running yet
        active.add("room")
    with ai._LOCK:
        ai._write({**ai._read(), "introduction": introduction.first(known, active)})


_EXAMPLE: dict = {"of": None, "at": 0.0, "paths": None}
EXAMPLE_DIR = APP_DIR / "example-profile"  # made again after every start
EXAMPLE_S = 6 * 3600  # so long its times look as if it had just played


def example_character() -> Paths:
    """The example character of the tour, in a folder of its own next to the program."""
    with LOCK, as_character(None):
        old = _EXAMPLE["paths"]
        if not old or _EXAMPLE["of"] != language_key() or time.monotonic() - _EXAMPLE["at"] > EXAMPLE_S or not old.character.exists():
            shutil.rmtree(EXAMPLE_DIR, ignore_errors=True)
            _EXAMPLE.update(of=language_key(), at=time.monotonic(), paths=Paths(introduction.build(EXAMPLE_DIR)))
        return _EXAMPLE["paths"]


def area_now() -> str | None:
    return introduction.AREA if is_example() else STATUS.get("area")


def introduction_shown() -> dict:
    with as_character(None):
        stored, char, active = ai._read().get("introduction"), read_char(), active_features()
    d = introduction.shown(stored if isinstance(stored, dict) else {}, active, bool(char.get("name") and char.get("class")))
    return {**d, "examples": introduction.messages(OVERLAY["shows"] if overlay_runs() else ()), "key": OVERLAY["key"]}


def introduction_action(d: dict) -> dict:
    if d.get("example"):
        show_example(str(d["example"]))
    else:
        with ai._LOCK:
            stored = ai._read().get("introduction")
            ai._write({**ai._read(), "introduction": introduction.after(stored if isinstance(stored, dict) else {}, d)})
    return introduction_shown()


def show_example(kind: str) -> None:
    """With the texts of the real messages, so that you recognise them later. The overlay marks them as an example."""
    d = dictionary()
    ring = d.shown(introduction.RING) if d else introduction.RING
    texts = {"level": lambda: level_message(int(read_char().get("level") or 1) + 1), "kept": lambda: (ring, kept_message(poeitem.SLOT_LABEL["ring1"])),
             "ai": lambda: ("The AI has answered", f"Equip: {ring}"), "card": lambda: ("", ""), "tracker": lambda: ("", "")}
    if kind not in texts:
        raise RuntimeError("Unknown action.")
    with as_character(example_character()):
        title, text = texts[kind]()
    EXAMPLE.update(id=EXAMPLE["id"] + 1, kind=kind, title=title, text=text)
    _EXAMPLE["tracker_until"] = time.monotonic() + 10 if kind == "tracker" else 0


def example_card() -> dict:
    """The card on top of the game for the newest item of the example character."""
    with as_character(example_character()):
        return {**card_content(poeitem.parse(read_drops()[-1]["text"])), "example": True}


def tracker_answer() -> dict:
    """Quest tracker on top of the game: open rewards of the act, the current area first."""
    char, area = read_char(), area_now()
    act = int(char.get("act") or 1)
    remaining = [{**q, **({"options": [c["reward"] for c in campaign.CHOICES[q["id"]]]} if q["id"] in campaign.CHOICES and not q.get("guide") else {})}
                 for q in char.get("quests", []) if not q.get("done") and q.get("act") == act]
    m = None if is_example() else map_current()  # it is in the campaign at the moment, its maps are for the endgame tab
    return {"language": language_key(), "profile": C.dir.name, "area": place_in_game(area or "") or None, "act": act, "example": is_example(),
            "here": [quest_in_game(q) for q in remaining if q.get("area") == area],
            "rest": [quest_in_game(q) for q in remaining if q.get("area") != area],
            "map": {k: place_in_game(m[k]) if k == "name" else m[k] for k in ("name", "level", "seconds_now", "inside", "deaths")} | {"items": len(m["items"])} if m else None}


def step_facts() -> dict:
    z, stash = state(), read_stash()["items"]
    char, b, equip = z["char"], z["calculated"], z["equip"]
    level, act = int(char.get("level") or 1), int(b["act"])
    shown = (lambda t: d.shown(t)) if (d := dictionary()) else (lambda t: t)
    open_quests = [q for q in char.get("quests", []) if not q.get("done") and q["act"] <= act]
    now, then = ({e: b[k][e]["value"] for e in next_steps.ELEMENT} for k in ("resi", "resi_next"))
    gear, help_ = {}, {}
    for slot, it in equip.items():
        if it and slot in poeitem.WORN_SLOTS and not slot.startswith("charm"):
            fits = [r["name"] for r in gamedata.fitting_runes(it, stash)] if (empty := gamedata.free_sockets(it)[0]) else []
            low = next((e for e in next_steps.ELEMENT if now[e] < next_steps.RESI_GOAL), None)
            rune = next((r["name"] for r in gamedata.fitting_runes(it, stash) if low and f"{next_steps.ELEMENT[low]} Resistance" in r["text"]), None) if fits else None
            regal = next((n for n in ("Regal Orb", "Greater Regal Orb", "Perfect Regal Orb") if (stash.get(n) or {}).get("amount")), None)
            gear[slot] = {"level": it["requirements"].get("level"), "empty": empty, "unique": it["rarity"] == "Unique",
                          "fits": shown(rune or fits[0]) if fits else "", "craft": shown(regal) if regal and it["rarity"] == "Magic" and slot in (*next_steps.NEEDED, "ring3") and "Corrupted" not in it["flags"] else ""}
    for e in next_steps.ELEMENT:
        if min(now[e], then[e]) >= next_steps.RESI_GOAL:
            continue
        if kept := best_kept(z, e, act if now[e] < next_steps.RESI_GOAL else act + 1):
            help_[e] = f"You have kept “{shown(kept[2])}”: as {kept[1]} it gives {kept[0]}% more.", "loot"
        elif q := next((q for q in open_quests if (q.get("resi") or {}).get(e)), None):
            help_[e] = f"The quest {quest_in_game(q)['name']} gives {q['resi'][e]}%.", "campaign"
    needs = [x for x in b["requirements"] if not x["ok"]] + [x for s in b.get("sets") or [] for x in s["missing"]]
    charms, free = poeitem.charm_count(equip, char), 0
    try:
        status = tree.read(C.tree)
        if status["current"]["nodes"] and tree.there():
            free = possible_points(char, status["current"]["nodes"]) - tree_log.spent(status["current"]["nodes"], tree.compact()["nodes"])
    except (OSError, ValueError, KeyError):
        pass
    point = next_point() if 0 < free <= 6 else None  # more only means that the tree is not kept up to date
    try:
        groups = skills_answer()
        missing = (groups.get("guide") or {}).get("missing_skills") or [] if groups.get("groups") else []
    except Exception:  # noqa: BLE001 - only a hint
        missing = []
    quest = lambda q: {"id": q["id"], "act": q["act"], "area": q["area"], "name": q["name"], "reward": " / ".join(q["options"]) if q.get("options") and not q.get("guide") else q["reward"]}  # noqa: E731
    return {"level": level, "act": act, "resi": now, "resi_next": then, "resi_help": help_, "gear": gear, "label": poeitem.SLOT_LABEL,
            "attribute": {a: d.words[a.upper()][-1] if d else name for a, name in next_steps.ATTRIBUTE.items()},
            "requirements": [{**x, "label": shown(x["name"]) if x["slot"] == "gem" else poeitem.SLOT_LABEL[x["slot"]]} for x in needs],
            "charm_slots": charms["count"], "charms": charms["worn"], "more_rings": poeitem.ring_slots()[2:], "kept": kept_better(z) or [], "free_points": free if 0 < free <= 6 else 0, "next_point": point["shown"][0] if point else "",
            "quests": [quest(quest_in_game(q)) for q in open_quests], "guide_gems": [shown(g) for g in missing]}


def steps() -> dict:
    """{"steps", "later": how many are put off}"""
    try:
        facts, later = step_facts(), read_char().get("later_steps")
        return {"steps": next_steps.find(facts, later), "later": len(next_steps.hidden(facts, later))}
    except Exception as e:  # noqa: BLE001 - only a hint, the rest of the page works without it
        translation.report(f"Next steps: {e}")
        return {"steps": [], "later": 0}


def life_now() -> int:
    """Life and Energy Shield of the character as they are now, 0 if they are not known."""
    c = state()["calculated"]
    return round((c.get("life_estimated") or 0) + (c.get("es_estimated") or 0))


def remember_death(stamp: str, area: str | None, live: bool = False, level: int | None = None) -> None:
    """live: it has just happened. Otherwise nobody knows how much Life the character had. level: at that time, if the log says it"""
    with LOCK:
        d = read_json(C.deaths, {"deaths": []})
        if any(t["time"] == stamp for t in d["deaths"]):
            return
        char = read_char()
        d["deaths"].append({"time": stamp, "area": area, "level": level or char.get("level"), "act": char.get("act"), **({"pool": life_now()} if live else {})})
        write_json(C.deaths, d)


def deaths_text() -> str:
    from collections import Counter
    d = read_json(C.deaths, {"deaths": []}) if translation.exists(C.deaths) else {"deaths": []}
    offer = "The player has not read in a Death Summary of the game yet. It shows what killed them, and the app can read it from a screenshot: Campaign tab, “What killed me?”."
    if not d["deaths"] and not d.get("summaries"):
        return "None recorded. " + offer
    out = ""
    if known := d["deaths"]:
        places = Counter(t["area"] or "?" for t in known)
        last = "; ".join(f"{t['time'][5:16]} {t['area'] or '?'} (Level {t['level']})" for t in known[-5:])
        out = (f"{len(known)} deaths since {known[0]['time'][:10]}. By area: " + ", ".join(f"{o} ×{n}" for o, n in places.most_common(6)) + f". Latest: {last}.")
    if read := d.get("summaries"):
        out += "\nWhat the Death Summary of the game showed:\n" + "\n".join(f"- {x['time'][5:16]} {x['area'] or '?'} (Level {x['level']}): {deaths.line(x)}" for x in read[-5:])
    else:
        out += "\n" + offer
    return out.strip()


DEATH_MIN = 30        # minutes between the death in the game log and the picture
DEATHS_KEPT = 30


def read_death(d: dict) -> dict:
    """Reads the window “Death Summary” from the chosen screenshot. The picture itself is not kept."""
    here, char, pool = C, read_char(), life_now()  # reading takes a few seconds, by then another character can be chosen
    shot = None if d.get("image") else find_screenshot(d.get("screenshot"))
    now = taken = datetime.now()
    if at := shot.stat().st_mtime if shot else d["time"] / 1000 if d.get("name") and isinstance(d.get("time"), (int, float)) else 0:  # a pasted picture has no time
        taken = min(taken, datetime.fromtimestamp(max(at, 0)))
    with tempfile.TemporaryDirectory() as folder:
        picture = Path(folder) / "picture.png"
        take_picture(d, picture)
        result = read_picture("death_image.py", picture, folder, seconds=60)
        found = deaths.summary(result["bars"], deaths.read_texts(Path(folder), NO_WINDOW))
    with LOCK:
        all_ = read_json(here.deaths, {"deaths": []})
        minutes = timedelta(minutes=DEATH_MIN)
        same = next((x for x in all_.get("summaries", []) if x.get("picture") and x["picture"] == result.get("picture")), None)
        near = [t for t in all_["deaths"] if timedelta(0) <= taken - datetime.strptime(t["time"], _TIME_FORMAT) <= minutes]
        of = near[-1] if near else {"time": f"{taken:{_TIME_FORMAT}}", "area": None, "level": char.get("level"), "act": char.get("act")}
        if same and not at:  # pasted once more, so its time says nothing
            of = same
        if of.get("pool") is None:  # Life as it is now only says something about a death that has just happened
            of = {**of, "pool": pool if now - datetime.strptime(of["time"], _TIME_FORMAT) <= minutes else 0}
        entry = {**{k: of.get(k) for k in ("time", "area", "level", "act", "pool")}, "picture": result.get("picture"), **found}
        others = [x for x in all_.get("summaries", []) if x["time"] != entry["time"] and x is not same]
        all_["summaries"] = sorted([*others[1 - DEATHS_KEPT:], entry], key=lambda x: x["time"])  # the one you have just read stays, however old it is
        write_json(here.deaths, all_)
    return death_answer(entry["time"])


def death_answer(time_: str | None = None) -> dict:
    """The death summary of this time, without one the latest, with what would have helped: {"summary", "latest", "main", "how", "help", "earlier", "pob", "pending"}"""
    read = (read_json(C.deaths, {"deaths": []}) if translation.exists(C.deaths) else {}).get("summaries") or []
    one = next((x for x in read if x["time"] == time_), read[-1] if read else None)
    if not one:
        return {"summary": None, "pending": 0}
    main = deaths.main_kind(one)
    help_, out = death_help(main or one["kinds"][0]["kind"])
    return {**out, "summary": one, "latest": read[-1]["time"], "main": main, "how": deaths.how(one, one.get("pool") or 0), "help": help_, "earlier": [deaths.main_kind(x) for x in read[-10:]]}


def death_help(kind: str) -> tuple[dict, dict]:
    """What helps against this kind of damage, as the character is now: ({"kind", "resistance", "mods", "kept"}, {"pob", "pending"}).

    mods and kept only with Path of Building 2: how much the largest hit of this kind that the character survives would grow."""
    z = state()
    resi = z["calculated"]["resi"].get(kind)
    help_: dict = {"kind": kind, "resistance": resi["value"] if resi else None, "mods": [], "kept": []}
    r = pob_wanted()
    gain = lambda effect: next((d["percent"] or 0 for d in (effect or {}).get("defence", []) if d["key"] == kind), 0)  # noqa: E731
    mods: dict[str, dict] = {}
    asked, known, _ = pob_more()
    for s in r.get("slots", []):
        # Those numbers are for an item without its other modifiers. More of a resistance helps nothing if the worn items already fill it up, a higher limit only then
        for row in (x for x in s["rows"] + s["limits"] if not x["taken"] and (gain(x["effect"]) >= 1 or any(wanted.LIMIT.match(g) for g in x["groups"]))):
            effect = pob_added(s["slot"], row, asked, known)
            r["pending"] = r.get("pending", 0) + (effect is None)
            if (more := gain(effect)) >= 1:
                m = mods.setdefault(row["text"], {"text": row["text"], "slots": [], "percent": 0})
                m["slots"].append(s["label"])
                m["percent"] = max(m["percent"], more)
    help_["mods"] = sorted(mods.values(), key=lambda m: -m["percent"])[:4]
    if asked := pob_ready():
        level = int(z["char"].get("level") or 1)
        for a in read_kept():
            item = poeitem.parse(a["text"])
            if not item or (item["requirements"].get("level") or 1) > level:
                continue
            comparison = poeitem.compare(item, z["equip"], z["char"])
            pob_for(item, a["text"], comparison, z["equip"], asked)
            r["pending"] = r.get("pending", 0) + sum(bool((va.get("pob") or {}).get("pending")) for va in comparison["variants"])
            add_summary(comparison, z)
            best = max((va for va in comparison["variants"] if "defence" in (va.get("pob") or {}) and (va.get("summary") or {}).get("tone") != "blocked"), key=lambda va: gain(va["pob"]), default=None)
            if best and gain(best["pob"]) >= 1:
                help_["kept"].append({"id": a["id"], "name": item["name"], "label": best["slot_label"], "percent": gain(best["pob"])})
        help_["kept"] = sorted(help_["kept"], key=lambda k: -k["percent"])[:3]
    return help_, {"pob": r.get("pob"), "pending": r.get("pending", 0)}


def map_area(stamp: str, area_id: str, level: int, seed: str) -> None:
    """“Generating level N area "ID" with seed S” comes every time you enter: start a new map, return to the running one
    (same seed) or leave it (hideout/town)."""
    STATUS["area_id"], STATUS["area_level"] = area_id, level
    with LOCK:
        d = read_json(C.maps, {"runs": []})
        if stamp < d.get("log_until", ""):
            return  # read again at the start, already processed
        if not endgame.is_map(area_id) and not d.get("inside_since"):
            return  # campaign/hideout without a running map: nothing to do
        d["log_until"] = stamp
        if endgame.is_map(area_id):
            if any(l["start"] == stamp and l["id"] == area_id for l in d.get("runs", [])):
                return
            if endgame.is_running(d, area_id, seed):
                if d.get("inside_since") or d["runs"][-1]["end"] >= stamp:
                    return
                endgame.enter_map(d, stamp)
            else:
                endgame.leave_map(d, stamp)
                endgame.new_map(d, area_id, level, stamp, seed)
        elif d.get("inside_since") and re.search(r"hideout|town|refuge", area_id, re.I):
            endgame.leave_map(d, stamp)  # parts of a map (e.g. abysses) still count as the map
        write_json(C.maps, d)


def map_quit(started: str, last: str) -> None:
    """The game was started again. last: when it wrote its last line before that. Until then you were in the map, the time after it does not count."""
    with LOCK:
        d = read_json(C.maps, {"runs": []})
        if not d.get("inside_since") or started < d["inside_since"]:
            return  # not in a map, or this start was before it and is only read again
        last = max(last, d["inside_since"])  # the line can be missing if the log was emptied
        endgame.leave_map(d, last)
        d["log_until"] = max(d.get("log_until", ""), last)
        write_json(C.maps, d)


def map_scene(stamp: str, name: str, in_game: str = "") -> None:
    """Remembers the display name of the map (the first scene after entering). in_game: how it is called in the language of the game, if that is certain."""
    with LOCK:
        d = read_json(C.maps, {"runs": []})
        if not d.get("inside_since") or not d.get("runs") or d["runs"][-1].get("scene") or stamp < d["runs"][-1]["start"]:
            return  # at the start the app reads the areas before this map again
        run = d["runs"][-1]
        run["scene"] = run["name"] = name
        if in_game and in_game != name:
            run["in_game"] = {"game": language_of_game(), "name": in_game}
        write_json(C.maps, d)


def map_death_or_item(kind: str, name: str = "", stamp: str = "") -> None:
    with LOCK:
        d = read_json(C.maps, {"runs": []})
        if not d.get("inside_since") or not d.get("runs"):
            return
        if kind == "death":
            if stamp <= d.get("log_until", ""):
                return  # read again at the start
            d["log_until"] = stamp
            d["runs"][-1]["deaths"] += 1
        else:
            d["runs"][-1]["items"].append(name)
        write_json(C.maps, d)


def endgame_checks() -> list[dict]:
    """Automatic checks before maps, from what the app knows."""
    z = state()
    char, b = z["char"], z["calculated"]
    r7 = poeitem.resi_in_act(b["total"], char, 7)
    p = []
    known = bool(z["equip"])  # without gear the 0% would be wrong
    if not known:
        p.append({"text": "Resistances, Movement Speed and Life: the app does not know your gear yet", "ok": False,
                  "tip": "Click “Overwrite gear” in the Character tab, then copy every item you wear with Ctrl+Alt+C. An export code of Path of Building 2 brings your gear as well."})
    goal, usual = next_steps.RESI_GOAL, poeitem.RESI_CAP
    others = {n: poeitem.resi_in_act(poeitem.total(poeitem.in_set(z["equip"], n)), char, 7) for n in poeitem.sets_in_use(z["equip"])[1:]}

    def in_other_sets(e: str) -> list[str]:
        """A shield or a focus can have resistances and a higher maximum."""
        return [f"Weapon set {n}: {r[e]['value']}%" + ("" if r[e]["max"] == usual else f" (at most {r[e]['max']}%)")
                for n, r in others.items() if (r[e]["value"], r[e]["max"]) != (r7[e]["value"], r7[e]["max"])]
    for e in ("fire", "cold", "lightning") if known else ():
        v, highest = r7[e]["value"], r7[e]["max"]
        p.append({"text": f"{poeitem.ELEM_NAME[e]} res in the endgame: {v}% (uncapped {r7[e]['uncapped']}%" + (")" if highest == usual else f", at most {highest}%)"), "ok": v >= goal,
                  "tip": " · ".join(([] if v >= goal else [f"{goal - v}% missing. The full penalty applies in the endgame."]) + in_other_sets(e))})
    if known:
        v, highest = r7["chaos"]["value"], r7["chaos"]["max"]
        p.append({"text": f"Chaos res in the endgame: {v}%" + ("" if highest == usual else f" (at most {highest}%)"), "ok": v > 0,
                  "tip": " · ".join((["Not a must, but any chaos resistance helps against chaos damage."] if v <= 0 else []) + in_other_sets("chaos"))})
        ms = b["total"].get("ms", 0)
        p.append({"text": f"Movement Speed: {ms}%", "ok": ms >= 25, "tip": "" if ms >= 25 else "Goal before maps: 25–30% (boots)."})
    lv = int(char.get("level") or 1)
    p.append({"text": f"Level {lv}", "ok": lv >= 65, "tip": "" if lv >= 65 else "The first waystones have area level 65."})
    asc = ascendancy_points()
    p.append({"text": f"Ascendancy points: {asc} of 8", "ok": asc >= 6,
              "tip": "" if asc >= 6 else campaign.next_trial(asc)})
    try:
        status = tree.read(C.tree)
        key = tree.final_target_key(status)
        if tree.get_target(status, key)["nodes"]:  # without a target nobody knows what is missing
            remaining, name = tree_overview(status, char, key).get("open", 0), tree.quoted_name(status, key)
            p.append({"text": f"Passive tree: 1 point missing to the final target ({name})" if remaining == 1 else f"Passive tree: {remaining} points missing to the final target ({name})",
                      "ok": remaining == 0, "tip": ""})
    except Exception:  # noqa: BLE001
        pass
    if known and b.get("life_estimated"):
        es = b.get("es_estimated") or b["total"].get("es", 0)
        p.append({"text": f"Life (estimated): {b['life_estimated']}, Energy Shield: {es}", "ok": None, "tip": ""})
    return p


@ai_at_work()
def ai_endgame() -> dict:
    """The AI creates a checklist for the step into maps (saved in endgame.json)."""
    z = state()
    auto = "\n".join(f"- {'OK' if p['ok'] else 'OPEN' if p['ok'] is False else 'INFO'}: {p['text']}" for p in endgame_checks())
    instruction = (
        "# Automatic checks of the app\n" + auto + "\n\n# Task: checklist for maps\n"
        "Create a checklist of what the player should do or get before or at the beginning of maps: gear (resistances with the full endgame penalty, "
        "Life/ES, Movement Speed), weapon according to the guide, passive tree, gems and supports, ascendancy, and what to do first in the Atlas. "
        "At most 12 points, concrete and for exactly this character. “text” is a short task (at most 12 words), “why” is the reason with the details "
        "(at most 2 sentences). Do not repeat what the app already checks as OK. "
        'Answer only with JSON: {"points": [{"text": "…", "why": "…", "important": true}]}'
    )
    r = ask_ai(context(z) + "\n\n" + instruction, json_answer=True)
    points = [(shortened(text, 300), shortened(" ".join(texts_of(x.get("why"))), 600), bool(x.get("important")))
              for x in objects_of(json_of(r["answer"]).get("points")) if (text := " ".join(texts_of(x.get("text"))))]
    if not points:
        raise RuntimeError("The AI did not deliver a checklist.")
    listed = "\n".join(f"- {text} ({why})" for text, why, _ in points[:15])
    with storing(listed), LOCK:
        d = read_json(C.endgame, {"checklist": []})
        old = {x["text"]: x for x in d.get("checklist", [])}
        d["checklist"] = [{"id": secrets.token_hex(3), "text": text, "why": why, "important": important,
                           "done": bool(old.get(text, {}).get("done"))}
                          for text, why, important in points[:15]]
        d["status"] = now()
        write_json(C.endgame, d)
    ai_history("Endgame checklist", listed)
    return endgame_answer()


def map_current(maps: dict | None = None) -> dict | None:
    """The running map; a paused one for 30 minutes only, then it counts as finished."""
    if maps is None:
        maps = read_json(C.maps, {"runs": []}) if translation.exists(C.maps) else {"runs": []}
    runs = maps.get("runs", [])
    if not (maps.get("active") and runs and (maps.get("inside_since") or endgame._seconds(runs[-1]["end"], now()) < 1800)):
        return None
    l = runs[-1]
    extra = endgame._seconds(maps["inside_since"], now()) if maps.get("inside_since") else 0
    return {**l, "seconds_now": l["seconds"] + min(extra, 3 * 3600), "inside": bool(maps.get("inside_since"))}


def endgame_answer() -> dict:
    maps = read_json(C.maps, {"runs": []}) if translation.exists(C.maps) else {"runs": []}
    runs = maps.get("runs", [])
    current = map_current(maps)
    d = read_json(C.endgame, {"checklist": []}) if translation.exists(C.endgame) else {"checklist": []}
    goals = {x["text"] for x in read_goals()["goals"]}  # a goal can be deleted, and a new list can have the same point
    return {"checks": endgame_checks(), "checklist": [{**x, "as_goal": x["text"] in goals} for x in d.get("checklist", [])], "checklist_status": d.get("status"),
            "maps": {"current": current, "statistics": endgame.statistics(maps, datetime.now().strftime("%Y-%m-%d")),
                     "runs": runs[-25:][::-1]},
            "rules": [{"level": r[1], "reason": r[2]} for r in endgame.rules(focus())]}


def maps_text() -> str:
    d = read_json(C.maps, {"runs": []}) if translation.exists(C.maps) else {"runs": []}
    if not d.get("runs"):
        return "No maps run yet."
    st = endgame.statistics(d, datetime.now().strftime("%Y-%m-%d"))
    last = "; ".join(f"{l['name']} (level {l['level']}, {l['seconds'] // 60}:{l['seconds'] % 60:02d}, {l['deaths']} deaths, "
                     f"{len(l['items'])} items copied)" for l in d["runs"][-8:])
    return (f"{st['total']} maps in total, {st['today']} today (average {st['average_s'] // 60}:{st['average_s'] % 60:02d}, "
            f"{st['deaths']} deaths). Latest: {last}.")


# The game reports another character while the AI still answers for the old one. The change comes after the last answer. Until then everything from the game belongs to
# the new character and waits here in its order: ("log", lines, None) and ("item", text, copied_now())
WAITING: list[tuple] = []
CHANGING = threading.Lock()


def logged_message(z: str, names: list[str]) -> str:
    """What the game says in this line of the log, a level-up and a death always as in an English game."""
    if not (m := _LOG_LINE.match(z)):
        return ""
    if language_of_game() != "en" and (x := game_language.log_message(m.group(2), names)):
        return f": {x[1]} ({class_in_log(m.group(2))}) is now level {x[2]}" if x[0] == "level" else f": {x[1]} has been slain."
    return m.group(2)


def reported_character(msg: str) -> str | None:
    """Whose level-up or death it is."""
    m = _LEVEL_LINE.match(msg) or re.match(r"^: (\S+) has been slain\.$", msg)
    return m and m.group(1)


def wait_for_character(name: str, lines: list[str]) -> None:
    """lines: the rest of the log from the line that reports it. The modes were for the old character."""
    with LOCK:
        first = not STATUS.get("waiting_for")
        WAITING.insert(0, ("log", lines, None))
        STATUS["waiting_for"] = name
        if first:
            modes_off()
        done = not STATUS.get("ai_active")  # it has finished in this moment
    if first:
        set_notification("profile", f"Character: {name}", "The app changes as soon as the AI has answered. What you copy until then belongs to this character.")
    if done:
        threading.Thread(target=make_the_change, daemon=True).start()


def comes_later(kind: str, what) -> bool:
    """While the app waits for the change: keeps lines of the log or the text of a copied item until then."""
    with LOCK:
        if not STATUS.get("waiting_for"):
            return False
        if kind == "log":  # the last one reported counts
            names = character_names()
            STATUS["waiting_for"] = next((n for z in reversed(what) if (n := reported_character(logged_message(z, names))) in names), STATUS["waiting_for"])
        WAITING.append((kind, what, None if kind == "log" else {**copied_now(), "paths": Paths(BASE / (profile_for_name(STATUS["waiting_for"]) or C.dir.name))}))
        return True


def make_the_change() -> None:
    """The last answer is stored: now everything that has waited comes in its order, the change of the character first."""
    with CHANGING:
        modes = {k: STATUS[k] for k in MODES}  # switched on while it has waited
        try:
            while True:
                with LOCK:
                    if STATUS.get("ai_active"):
                        return
                    if not WAITING:
                        STATUS["waiting_for"] = None
                        return
                    kind, what, copied = WAITING.pop(0)
                try:
                    if kind == "log":
                        read_log_lines(what, True)
                    elif copied["paths"].dir != C.dir:
                        take_for_another(poeitem.parse(what), what, copied)
                    else:
                        STATUS.update({k: copied[k] for k in MODES})
                        take_copied(what)
                except Exception as e:  # noqa: BLE001 - the rest must not be lost
                    translation.report(f"ERROR while saving: {e}")
        finally:
            STATUS.update(modes)


def keep_waiting_items() -> None:
    """The app ends before the AI has answered. The items still go to the character they belong to."""
    with LOCK:
        items = [(what, copied) for kind, what, copied in WAITING if kind == "item"]
        WAITING.clear()
    for text, copied in items:
        try:
            take_for_another(poeitem.parse(text), text, copied)
        except Exception as e:  # noqa: BLE001
            translation.report(f"ERROR while saving: {e}")


def game_log_lines(lines: list[str], live: bool) -> None:
    if not live or not comes_later("log", lines):
        read_log_lines(lines, live)


def read_log_lines(lines: list[str], live: bool) -> None:
    name = read_char().get("name") or ""
    names = [name, *character_names()] if language_of_game() != "en" else []
    last_level, last_area = None, None
    area_id = STATUS.get("area_id") if live else None  # the name follows after the loading screen, often in the next reading
    died = []  # while the app was off: [time, area, level]
    place = STATUS.get("area")
    before = STATUS.get("_log_time", "") if live else ""  # the time of the line before
    for i, z in enumerate(lines):
        m = _LOG_LINE.match(z)
        if t := _LOG_TIME.match(z):
            time_ = t.group(1).replace("/", "-")
            if t.group(2) and not m:  # a message in the chat can have the same words
                map_quit(time_, before)
            before = time_
        if not m:
            continue
        msg = logged_message(z, names)
        stamp = m.group(1).replace("/", "-")
        if live:  # Level-up or death of another character that is set up: switch to its profile
            foreign = reported_character(msg)
            if foreign and foreign != name and profile_for_name(foreign):
                try:
                    switch_profile(profile_for_name(foreign), "detected in the game")
                    name = foreign
                except AiAtWork as e:
                    translation.report(f"Profile switch postponed: {e}")
                    STATUS["_log_time"] = before
                    return wait_for_character(foreign, lines[i:])
                except RuntimeError as e:
                    translation.report(f"Profile switch postponed: {e}")
        if name and msg == f": {name} has been slain.":
            if live:
                remember_death(stamp, place, True)
            else:
                died.append([stamp, place, last_level])
            map_death_or_item("death", stamp=stamp)
            continue
        generated = re.match(r'Generating level (\d+) area "([^"]+)"(?: with seed (\d+))?', msg)
        if generated:
            area_id = generated.group(2)
            map_area(stamp, generated.group(2), int(generated.group(1)), generated.group(3) or "")
            continue
        lv = _LEVEL_LINE.match(msg)
        if lv and lv.group(1) == name:
            ascended(lv.group(2))
            if live:
                level_reached(int(lv.group(3)), True)
            else:
                last_level = int(lv.group(3))
                for death in died:
                    death[2] = death[2] or last_level - 1
            continue
        sc = re.match(r"\[SCENE\] Set Source \[(.+)\]$", msg)
        if sc and sc.group(1) not in ("(null)", "(unknown)"):
            scene = area_in_english(sc.group(1), area_id, live)
            if not re.fullmatch(r"Act \d+", scene):
                place = scene
                map_scene(stamp, place, sc.group(1) if live else "")  # an older line can be in another language
            if live:
                area_entered(scene, True)
            else:
                last_area = scene
    STATUS["_log_time"] = before
    for stamp, area, level in died:
        remember_death(stamp, area, level=level)
    if last_level:  # at the start: catch up on what happened while the app was off (without a notification)
        level_reached(last_level, False)
    if last_area:
        area_entered(last_area, False)
        STATUS["area"] = place  # an act can be the last line


def game_log_loop() -> None:
    """Reads new lines of Client.txt every 2 seconds. Chat lines of other players are discarded, never stored."""
    if language_of_game() != "en":
        gamedata.areas(load=not OFFLINE)
        _LOG_CACHE["key"] = None
    pos = followed = None
    while True:
        try:
            if GAME_LOG and GAME_LOG.exists():
                size = GAME_LOG.stat().st_size
                live = pos is not None and size >= pos
                if not live:
                    pos = max(0, size - 1_000_000)
                if size > pos:
                    with open(GAME_LOG, "rb") as f:
                        f.seek(pos)
                        data = f.read(size - pos)
                    end = data.rfind(b"\n")
                    if end >= 0:
                        pos += end + 1
                        game_log_lines(log_text(data[:end]), live)
                        if b"passive skill id" in data or b"Generating level" in data or b"] : " in data:
                            followed = None
                if time.monotonic() > _ASK_AT[0]:
                    _ASK_AT[0], followed = float("inf"), None
                if C.dir != followed:  # also after switching the character: what happened to it in the meantime
                    followed = C.dir
                    follow_log()
        except Exception as e:  # noqa: BLE001 - keep reading
            translation.report(f"Game log: {e}")
        if STATUS["logger"]:
            read_game_settings()
        time.sleep(2)


# --- Passive points and points from quests out of the game log ----------------------------------------

def follows(what: str) -> bool:
    """“log_tree” and “log_quests”. Off until you switch them on: the log does not say whether you confirmed a change or cancelled it."""
    return ai._read().get(what) is True


def set_follows(what: str, on: bool) -> None:
    """Switched on, the app goes on from now, for every character. What was before is entered by hand or with the button."""
    with ai._LOCK:
        ai._write({**ai._read(), what: on, f"{what}_since": tree_log.last_key(GAME_LOG) if on and GAME_LOG else ""})


def read_game_log(since: str) -> dict:
    names = character_names()
    return tree_log.read(GAME_LOG, since, read_char().get("name") or "", lambda text: (x := game_language.log_message(text, names)) and x[1])


def follow_log() -> None:
    """Takes over what is new in the game log, also from the time when the app was not running."""
    char = read_char()
    if not GAME_LOG or not char.get("name") or not tree.there() or not (follows("log_tree") or follows("log_quests")):
        return
    current, settings = tree.read(C.tree)["current"], ai._read()
    of_tree = max((current.get("log") or {}).get("until") or current.get("changed") or "", settings.get("log_tree_since") or "")
    of_quests = max(char.get("quest_log") or "", settings.get("log_quests_since") or "")
    found = read_game_log(min([x for x, what in ((of_tree, "log_tree"), (of_quests, "log_quests")) if follows(what)]))
    if follows("log_tree"):
        points_from_log([c for c in found["clicks"] if c[0] > of_tree], found["sitting"])
    if follows("log_quests"):
        for p in found["points"]:
            if p[0] > of_quests:
                quest_from_log(*p)


def node_name(k: str) -> str:
    return (tree_texts().get("nodes", {}).get(k) or [own_passives()[k]["n"]])[0]


def own_passives() -> dict:
    """The passives with the names and values they have for your class."""
    return tree.passives(*tree.find_class(read_char().get("class", "")))


def follower(status: dict, char: dict) -> tree_log.Follower:
    class_ = tree.find_class(char.get("class", ""))[0]
    target = tree.get_target(status, tree.active_target_key(status, int(char.get("act") or 1)))
    now = tree.at_level(target, int(char.get("level") or 1))[0]  # a guide with level ranges can have another weapon set at the end
    return tree_log.Follower(status["current"], tree.compact()["nodes"], tree.graph(), class_ and class_["start"], {**target, "nodes": {**target["nodes"], **now}})


def own_nodes(clicks: list) -> list:
    ids = tree.node_ids()
    return [(t, sign, ids[k], sitting) for t, sign, k, sitting in clicks if k in ids]


ASK_AFTER_S = 12
_ASK_AT = [float("inf")]


def points_from_log(clicks: list, sitting: str) -> None:
    clicks = own_nodes(clicks)
    with LOCK:
        status, char = tree.read(C.tree), read_char()
        b = status["current"]
        before, old = json.dumps(b), dict(b["nodes"])
        f = follower(status, char)
        f.follow(clicks)
        q = f.question()
        ask = bool(q and q["ask"] and b["log"].get("asked") != q["time"])
        look = bool(set(b["log"].get("unsure") or ()) - set(json.loads(before).get("log", {}).get("unsure") or ()))
        if ask and b["log"].get("sitting") == sitting and (datetime.now() - datetime.strptime(q["time"], "%Y-%m-%d %H:%M:%S")).total_seconds() < ASK_AFTER_S:
            ask, _ASK_AT[0] = False, time.monotonic() + ASK_AFTER_S  # perhaps you are still clicking
        if ask:
            b["log"]["asked"] = q["time"]
        if json.dumps(b) == before:
            return
        if b["nodes"] != old:
            b["changed"] = b["from_log"] = now()
        write_json(C.tree, status)
        target = tree.get_target(status, tree.active_target_key(status, int(char.get("act") or 1)))["nodes"]
        txt = tree.change_text(old, b["nodes"], char.get("class", ""))
    if txt:
        add_to_history(f"Passive tree (from the game log) {txt}")
        add_quests_from_guide()  # ascendancy points → tick off the ascendancy trials
    if f.new:
        names = ", ".join(dict.fromkeys(map(node_name, f.new[-3:])))
        text = f"{len(f.new)} points are in your tree now" if len(f.new) > 1 else "The point is in your tree now"
        if target and not any(k in target for k in f.new):
            text += " · not in the target of your guide"
        if p := next_point():
            text += f" · next point: {p['shown'][0]}"
        set_notification("points", names, text)
    if look:
        set_notification("points", "Passive tree", "Your tree needs a look: the game log does not say what you have confirmed. Please compare it with the game in the Passive Tree tab.")
    if ask:
        set_notification("points", "Passive tree", f"You took back {len(q['gone'])} point{'' if len(q['gone']) == 1 else 's'} and set {len(q['new'])}. Did you confirm that in the game? Please answer in the Passive Tree tab.")


def tree_from_log() -> dict:
    """Builds the current tree from everything the log has about this character. → {"before", "added", "removed"} for the page"""
    if not GAME_LOG:
        raise RuntimeError("Game log not found")
    char, clicks = read_char(), own_nodes(read_game_log("")["clicks"])
    with LOCK:
        status = tree.read(C.tree)
        old = status["current"]
        status["current"] = {"nodes": {}, "attributes": {}}
        f = follower(status, char)
        f.wish["nodes"].update(old["nodes"])  # the log does not know the weapon sets
        f.follow(clicks)
        b = status["current"]
        if not b["nodes"]:
            set_ = {k: sign for _, sign, k, _ in clicks}
            if not (apart := sum(sign == "+" for sign in set_.values())):
                raise RuntimeError("The game log has no passive points of this character.")
            if not (class_ := tree.find_class(char.get("class", ""))[0]):
                raise RuntimeError("The class of your character is not known yet.")
            raise RuntimeError(f"The game log only has {apart} passive point{'' if apart == 1 else 's'} without a connection to the start of the class {class_['name']}. "
                               "The beginning is missing in the log, or the class of this character is another one. Your tree stays as it is.")
        f.choose(old["attributes"])  # nor the attributes
        b.update(changed=now(), from_log=now(), source="the game log")
        b["log"]["until"] = tree_log.last_key(GAME_LOG)
        write_json(C.tree, status)
    add_to_history("Passive tree: 1 point read from the game log" if len(b["nodes"]) == 1 else f"Passive tree: {len(b['nodes'])} points read from the game log")
    add_quests_from_guide()
    return {"before": {x: old[x] for x in ("nodes", "attributes")}, "recognised": len(b["nodes"]), "added": [k for k in b["nodes"] if k not in old["nodes"]],
            "removed": [k for k in old["nodes"] if k not in b["nodes"]]}


def tree_is_right() -> None:
    """You have compared the current tree with the game: nothing about it is open any more."""
    with LOCK:
        status = tree.read(C.tree)
        follower(status, read_char()).edited(dict(status["current"]["nodes"]), everything=True)
        write_json(C.tree, status)


def answer_rebuild(confirmed: bool) -> None:
    with LOCK:
        status = tree.read(C.tree)
        b = status["current"]
        old = dict(b["nodes"])
        f = follower(status, read_char())
        if not f.question():
            return
        f.answer(confirmed)
        if b["nodes"] != old:
            b["changed"] = b["from_log"] = now()
        write_json(C.tree, status)
        txt = tree.change_text(old, b["nodes"], read_char().get("class", ""))
    if txt:
        add_to_history(f"Passive tree (from the game log) {txt}")
        add_quests_from_guide()


def point_numbers(status: dict, char: dict) -> dict:
    """How many points are used, free now and still possible until the maximum: {"passive": {...}, "ascendancy": {...}}."""
    nodes, K = status["current"]["nodes"], tree.compact()["nodes"]
    count = tree.count_nodes(nodes)
    trials = sum(1 for q in char.get("quests", []) if q.get("done") and "scendancy points" in translation.english(q.get("reward") or ""))
    out = {}
    for kind, used, now_, most in (("passive", tree_log.spent(nodes, K), possible_points(char, nodes), count["most"]), ("ascendancy", count["ascendancy"], 2 * trials, tree.MAX_ASCENDANCY)):
        out[kind] = {"used": used, "free": max(0, min(now_, most) - used), "left": most - used, "most": most}
    return out


def tree_overview(status: dict, char: dict, key: str) -> dict:
    """tree.overview() for this character: its class, its level and its free ascendancy points."""
    return tree.overview(status, char.get("class", ""), key, int(char.get("level") or 1), point_numbers(status, char)["ascendancy"]["free"])


def possible_points(char: dict, nodes: dict) -> int:
    """Passive points by level, by the quests that are ticked off and by the passives that bring one."""
    amount = {"two": 2, "2": 2, "four": 4, "4": 4}
    won = [re.search(r"(\w+) Weapon Set Passive Skill Points", translation.english(q.get("reward") or "")) for q in char.get("quests", []) if q.get("done")]
    return int(char.get("level") or 1) - 1 + sum(amount.get(m[1].lower(), 0) for m in won if m) + tree.count_nodes(nodes)["most"] - tree.MAX_POINTS


def log_answer(status: dict, char: dict) -> dict:
    """What the tree page shows about the game log."""
    b, K = status["current"], tree.compact()["nodes"]
    f = follower(status, char)
    return {"there": bool(GAME_LOG), "on": follows("log_tree"), "question": f.question(), "unsure": [k for k in (b.get("log") or {}).get("unsure") or [] if k in K], "doubtful": [k for k in f.doubtful if k in K], "lost": [k for k in (b.get("log") or {}).get("lost") or [] if k in K],
            "open_choice": [k for k in b["nodes"] if K[k]["t"] == "attribute" and k not in b["attributes"]] if b.get("from_log") else [],
            "spent": tree_log.spent(b["nodes"], K), "possible": possible_points(char, b["nodes"])}


def gives_points(q: dict) -> bool:
    return "Weapon Set Passive Skill Points" in translation.english(q.get("reward") or "")


def quest_from_log(stamp: str, amount: int, area_id: str, place: str) -> None:
    """You got passive points from a quest. Which one, the log does not say: it is the one of this area, or in a town an open one of its act whose
    area you have visited. If several are possible, the app asks."""
    known = gamedata.areas()
    area = known.get(area_id) or area_in_english(place or "", area_id)
    with LOCK:
        char = read_char()
        char["quest_log"] = stamp
        points = [q for q in char.get("quests", []) if gives_points(q)]
        here = [q for q in points if q.get("area") == area]
        if not here:
            act = campaign.area_act(area, char.get("quests", [])) or int(char.get("act") or 1)  # you can be further by now, or back in an older act
            visited = {known.get(i) or area_in_english(n, i) for i, n in tree_log.places(GAME_LOG)}
            here = [q for q in points if q["act"] == act and (q.get("done") or q.get("area") in visited)]
        hits, certain = [q["id"] for q in here if not q.get("done")], []
        if yours := next((q for q in here if q.get("done") and (q.get("done_at") or "") > hour_before(stamp) and not q.get("from_log")), None):
            yours["from_log"], hits = stamp[:19], []  # you were faster and have ticked it off yourself: these points are from that one, the next ones are not
        elif hits:
            certain = settle_points(char, [*points_open(char), {"time": stamp[:19], "points": amount, "ids": hits}])
        write_json(C.character, char)
    tell_points(certain)
    if hits and not certain:
        set_notification("quest", "Quest rewards", f"You got {amount} passive points. From which quest? Please answer in the Campaign tab.")


def hour_before(stamp: str) -> str:
    return (datetime.strptime(stamp[:19], "%Y-%m-%d %H:%M:%S") - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")


def points_open(char: dict) -> list[dict]:
    """Points from the game log whose quest is not certain, the oldest first: [{"time", "points", "ids": [possible quests]}]. The page asks about the first."""
    q = char.get("quest_question")
    return [{k: v for k, v in q.items() if k != "more"}, *q.get("more", [])] if q else []


def settle_points(char: dict, open_: list[dict], yours: list[str] | tuple = ()) -> list[tuple[dict, int]]:
    """Finds the quests for these points. yours: the ones you have just ticked off, each of them is an answer, or corrects the last one. If there are
    points for every quest that is possible, all of them are done. The rest stays a question. → [(quest the app has ticked off, points)]"""
    quests, certain = {q["id"]: q for q in char.get("quests", [])}, []
    for k in yours:
        if x := next((x for x in open_ if k in x["ids"]), None):
            quests[k]["from_log"], open_ = x["time"], [y for y in open_ if y is not x]
        elif k in quests and gives_points(quests[k]) and char.pop("points_back", "") > hour_before(now()):  # of a quest you have just unticked
            quests[k]["from_log"] = now()
    while True:
        open_ = [{**x, "ids": ids} for x in open_ if (ids := [k for k in x["ids"] if k in quests and not quests[k].get("done")])]
        for x in open_:
            same = [y for y in open_ if set(y["ids"]) <= set(x["ids"])]
            if len(same) >= len(x["ids"]):
                break
        else:
            break
        for k, y in zip(x["ids"], same):
            quests[k].update(done=True, done_at=now(), from_log=y["time"])
            certain.append((quests[k], y["points"]))
    char.pop("quest_question", None)
    if open_:
        char["quest_question"] = {**open_[0], **({"more": open_[1:]} if open_[1:] else {})}
    return certain


def tell_points(certain: list[tuple[dict, int]]) -> None:
    for q, _ in certain:
        add_to_history(f"Quest reward ticked off (from the game log): {q['name']}")
    if certain:
        name = quest_in_game(certain[0][0])["name"] if len(certain) == 1 else "Quest rewards"
        set_notification("quest", name, f"Ticked off: you got {sum(n for _, n in certain)} passive points.")


def add_quests_from_guide() -> None:
    """Adds missing quest rewards from the guide (guide.txt) to character.json, with their area."""
    guide = campaign.quests_from_guide(read(C.guide))
    with LOCK:
        char = read_char()
        new, changed = campaign.merge_quests(char.get("quests", []), guide) if guide else (char.get("quests", []), False)
        new, g2 = campaign.add_trials(new, ascendancy_points())
        if (sync := char.get("sync")) and "unknown_rewards" not in sync:  # until 1.15 the app did not keep that
            then = read_json(C.at_sync, {})  # for Path of Building 2 it did, and a reward without a name there has been named later
            unnamed = [q["id"] for q in then["character"].get("quests") or [] if not q.get("pick")] if then.get("time") == sync.get("time") and then.get("character") else []
            before = [q for q in new if (q.get("done_at") or "") <= (sync.get("time") or "")]
            sync["unknown_rewards"] = campaign.unknown_rewards([{**q, "pick": None, "guide": None} if q["id"] in unnamed else q for q in before if "guide" in q])
            if "quest_at_sync" in sync:  # it only kept their Life and Spirit
                had = poeitem.quest_bonuses({"quests": before, "sync": sync})
                sync["quest_at_sync"] = {**{a: had[a] for a in poeitem.ATTRS}, **sync["quest_at_sync"]}
            changed = True
        done = {q["id"] for q in new if q.get("done")}
        new, g3 = campaign.apply_choices(new, read(C.guide), translation.english)
        if sync:  # only the second entry of a quest was ticked off then: your values have the reward, the app did not know it
            sync["unknown_rewards"] = [*sync["unknown_rewards"], *(q["id"] for q in new if q.get("done") and q["id"] not in {*done, *sync["unknown_rewards"]} and (q.get("done_at") or "") <= (sync.get("time") or ""))]
        changed = changed or g2 or g3
        if changed:
            char["quests"] = new
            write_json(C.character, char)
            translation.report(f"Quest rewards added from the guide: now {len(new)} entries.")


# --- Search strings (search field of vendors and the stash) ----------------------------------------

def read_searches() -> list[dict]:
    if not translation.exists(C.searches):
        start = [{"id": secrets.token_hex(4), "name": "Vendor: gear for the build (from the guide)", "string": s,
                  "source": "Guide", "explanation": "Regex from the guide (Build.txt).", "created": now()}
                 for s in campaign.regex_from_guide(read(C.guide))]
        write_json(C.searches, {"strings": start})
    return read_json(C.searches, {"strings": []}).get("strings", [])


SEARCH_NAME = 80  # characters, as in the fields of the page
SEARCH_STORED = 5000  # characters of a stored search string. More than search_builder.LIMIT do not fit into the field of the game: the page says so, half a string would find something else
SEARCH_PARTS = 100  # at most so many conditions in one search, and modifiers in one of them. A string for the game never has more

SYSTEM_SEARCH = "You create search strings for the search field at vendors and in the stash of Path of Exile 2. Answer only with JSON."


@ai_at_work()
def ai_search(wish: str, adapt: str | None = None, waystones: bool = False) -> dict:
    """adapt: id of a search string for a game in another language, it is replaced by one for the current language. waystones: the ones without a modifier that is dangerous for this build."""
    if waystones:
        red = endgame.dangerous(focus())
        wish = f"Highlight waystones without: {', '.join(red.values())}"
    old = next((s for s in read_searches() if s["id"] == adapt), None) if adapt else None
    if old:
        wish = f"Exactly the same items as this search string finds in a game in another language: {old['string']}"
    wish = wish.strip()[:400]
    if not wish:
        raise RuntimeError("What should be searched for?")
    code, d = language_of_game(), dictionary()
    examples = "\n".join(f"- {s['string']}  ({translation.english(s['name'])})" for s in [s for s in read_searches() if s.get("game", "en") == code][:3])
    prompt = (context(state(), ("knowledge", "character", "gear", "goals")) +
              "\n\n# Task\nCreate a search string for the search field in Path of Exile 2 (vendor window or stash). "
              "Rules: terms in quotation marks are combined with AND; inside a term regex applies "
              "(| or, . any character, * + repetition, ^ start of a line, $ end of a line, \\d digit); a ! at the beginning of a "
              "term excludes it. The text of the item is searched (e.g. “Rarity: Rare”, “+25% to Fire Resistance”, "
              "“Item Class: Rings”). At most 250 characters, as short as possible." + (" Examples from the guide:\n" + examples if examples else "") +
              (f"\n\nThe player's game runs in {game_language.LANGUAGES[code]['english']}. The search field only finds the texts of that language, so the "
               "search string must use them and no English text. These are the official texts (English = in the game). Use a short part of a text that "
               f"is the same for every value. If a text is missing here, leave it out and say so in the explanation, never guess it. “ / ” is a new line:\n{game_language.glossary(d, wish, list(red) if waystones else None)}" if d else "") +
              f"\n\nWhat the player wants: {wish}\n\nAnswer only with JSON: "
              '{"name": "short title", "string": "the search string", "explanation": "one sentence about what it finds"}')
    r = ask_ai(prompt, system=SYSTEM_SEARCH, json_answer=True)
    d = json_of(r["answer"])
    s = str(d.get("string") or "").strip()
    if not s:
        raise RuntimeError("The AI did not deliver a search string.")
    entry = {"id": secrets.token_hex(4), "name": shortened(d.get("name") or wish, SEARCH_NAME), "string": s[:SEARCH_STORED],
             "source": "AI", "explanation": shortened(d.get("explanation"), 300), "wish": wish, "created": now(), "game": code}
    with storing(f"**{entry['name']}**\n\n`{s}`\n\n{entry['explanation']}"), LOCK:
        everything = read_searches()
        if old:
            entry.update(name=old["name"], explanation=entry["explanation"], id=old["id"])
            everything = [s for s in everything if s["id"] != old["id"]]
        everything.insert(0, entry)
        write_json(C.searches, {"strings": everything})
    return {"strings": read_searches(), "new": entry, "length": len(s)}


_SEARCH_WORDS: dict = {"key": None, "words": None}


def search_words(code: str | None = None) -> search_builder.Words:
    """The words of the game in its language, kept until other texts, other game data or the names of the gems are loaded."""
    code = code or language_of_game()
    d = None if code == "en" else game_language.stored(code)
    if code != "en" and not d:
        raise RuntimeError("The texts of the game in your language are not loaded yet. Please try again in a moment.")
    gems = gamedata.DIR / "names.json"  # comes with the first build that is read in
    key = (code, id(d), len(d.data["mods"]) if d else 0, gamedata.data().get("loaded"), translation.stat(gems).st_mtime_ns if translation.exists(gems) else 0)
    if _SEARCH_WORDS["key"] != key:
        _SEARCH_WORDS.update(key=key, words=search_builder.Words(d))
    return _SEARCH_WORDS["words"]


def search_options() -> dict:
    """Everything there is to click: items, rarities, modifiers with their range, suggestions for this character."""
    if not gamedata.data().get("pages"):
        raise RuntimeError("The game data are not loaded yet. Please try again in a few minutes.")
    words, z = search_words(), state()
    names, relevant = search_builder.classes(), [w for x in z["char"].get("relevant_weapons") or [] for w in (search_builder.SHIELDS if x == "Shields" else (x,))]
    short = lambda line, label: line[len(label):]  # noqa: E731
    number = lambda v: f"{v:g}"  # noqa: E731
    mods = []
    for t, m in search_builder.everything().items():
        if words.known(t):
            shown = words.modifier(t)
            mods.append({"text": t, "shown": shown, "low": f"{shown} {t}".casefold(), "classes": [names.index(c) for c in m["classes"]],
                         "range": "" if m["to"] is None else number(m["to"]) if m["from"] == m["to"] else f"{number(m['from'])}–{number(m['to'])}"})
    b, boots = z["calculated"], z["equip"].get("boots")
    missing = [e for e in next_steps.ELEMENT if min(b["resi"][e]["value"], b["resi_next"][e]["value"]) < next_steps.RESI_GOAL] if z["equip"] else []
    guide = (guide_gear_for(b["act"]) or {}).get("slots", [])
    return {"game": language_of_game(), "limit": search_builder.LIMIT, "kinds": names, "modifiers": mods,  # not “names”: that is the dictionary of the game's language for every page
            "classes": [{"name": c, "shown": short(words.item_class(c), words.class_label), "first": c in relevant or poeitem.slot_type(c) not in ("weapon", "offhand", "other")} for c in names],
            "rarities": [{"name": r, "shown": short(words.rarity(r), words.rarity_label)} for r in search_builder.RARITIES],
            "suggestions": search_builder.suggestions(missing, relevant, focus(), int(poeitem.total({"boots": boots}).get("ms", 0)) if boots else 0, guide)}


def search_choice(d) -> dict:
    """What comes from the page, only with the parts and sizes the builder knows."""
    d = d if isinstance(d, dict) else {}
    texts = lambda x, n, most=300: [str(y)[:most] for y in x or [] if isinstance(y, (str, int))][:n]  # noqa: E731
    least = lambda v: float(v) if isinstance(v, (int, float)) and 0 < v < 1e6 else None  # noqa: E731
    rows = [{"mods": [{"text": str(m.get("text"))[:300], "min": least(m.get("min"))} for m in r.get("mods") or [] if isinstance(m, dict)][:SEARCH_PARTS], "not": bool(r.get("not"))}
            for r in d.get("rows") or [] if isinstance(r, dict)][:SEARCH_PARTS]
    return {"classes": texts(d.get("classes"), 60), "rarities": texts(d.get("rarities"), 4), "level": int(least(d.get("level")) or 0), "rows": rows, "rest": texts(d.get("rest"), SEARCH_STORED, SEARCH_STORED)}


# --- Recognising crafts ------------------------------------------------------------------------
# If an item with the same class, base and item level as a drop archived shortly before (or as an equipped item) is
# copied again with Ctrl+Alt+C, it is almost certainly the same item after a craft.
# The AI then gets the item as it was before and its own recommendation, otherwise it would judge the result out of context.

CRAFT_WINDOW_H = 12
_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


def _key(item: dict | None) -> tuple | None:
    """Class, base type and item level. The base of a magic item is part of its name (the names of the mods are removed)."""
    if not item or item.get("ilvl") is None or item.get("rarity") == "Unique":
        return None
    base = item["base"] or (poeitem.icon_names(item) or [item["name"]])[0]
    return (item["class"], base, item["ilvl"]) if base else None


def same_piece(a: dict | None, b: dict | None) -> bool:
    """Whether both are one item that was crafted on in between: the same name, base and item level."""
    return bool(a and b) and a["name"] == b["name"] and _key(a) is not None and _key(a) == _key(b)


def archived_drops() -> list[dict]:
    """Archived drops (only blocks with a plain time stamp) from the app's archives of yesterday and today."""
    out = []
    for day in (datetime.now() - timedelta(days=1), datetime.now()):
        parts = _DROP_HDR.split(read(C.archive / f"{day:%Y-%m-%d}_app.txt"))
        for i in range(1, len(parts), 2):
            header, text = parts[i].strip(), parts[i + 1].replace("\r\n", "\n").strip()
            stamp, vendor = _split_header(header)
            if text and re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", stamp) and (header == stamp or vendor):
                out.append({"time": stamp, "text": text})
    return out


def _mods(item: dict) -> set[str]:
    return {" / ".join(m["lines"]) for m in item["mods"] if m["kind"] not in ("implicit", "enchant", "rune")}


def _signature(item: dict) -> tuple:
    """What a craft can change. Same signature = the same item, just copied again (requirement lines such as “(augmented)”
    or line endings do not count)."""
    return (item["rarity"], item["name"], tuple(sorted(" / ".join(m["lines"]) for m in item["mods"])),
            item.get("quality"), str(item.get("sockets")), str(item.get("runes")))


def craft_origin(drop: dict, equip: dict, archive: list[dict] | None = None) -> dict | None:
    """The item before the craft, if a drop is the result of one.

    The same base and item level alone are not enough: all drops of an area have the same item level. So in addition: all old
    mods are still on the new item (Augmentation, Regal, Exalted, essence, rune, quality …), or the AI recommended crafting for
    the archived item (Alchemy/Chaos reroll everything). At least 90 seconds lie between before and after (drops of the same
    batch are not crafts). If the item is unchanged (copied again, e.g. a vendor item or an equipped one), it is not a craft."""
    it = poeitem.parse(drop["text"].replace("\r\n", "\n"))
    key = _key(it)
    if not key:
        return None
    new_mods, new_sig = _mods(it), _signature(it)
    for old in equip.values():
        if old and _key(old) == key and _signature(old) == new_sig:
            return None  # the equipped item, just copied again
    try:
        dz = datetime.strptime(drop["time"], _TIME_FORMAT)
    except ValueError:  # the line above the entry was changed in an editor
        archive = []
    for a in reversed(archive if archive is not None else archived_drops()):
        distance = (dz - datetime.strptime(a["time"], _TIME_FORMAT)).total_seconds()
        if not 90 <= distance < CRAFT_WINDOW_H * 3600:
            continue
        old = poeitem.parse(a["text"])
        if _key(old) != key:
            continue
        if _signature(old) == new_sig:
            return None  # seen before without a change: not a craft
        old_mods = _mods(old)
        keeps = bool(old_mods) and old_mods <= new_mods
        if keeps or "craft" in ai_advice(old["name"]).lower():
            return {"kind": "archive", "name": old["name"], "time": a["time"], "text": a["text"]}
    for slot, old in equip.items():
        if old and _key(old) == key:
            old_mods = _mods(old)
            if old_mods and old_mods <= new_mods:
                return {"kind": "equipped", "name": old["name"], "slot": slot, "time": None, "text": old.get("text", "")}
    return None


def ai_advice(name: str) -> str:
    """The AI's last statement about an item from ai-history.md (the section with its name as the heading, otherwise the line)."""
    return last_advice(name)[0]


@functools.lru_cache(maxsize=1)  # the loot list asks twice for every item, and the file grows with every answer
def _answers(history: str) -> tuple[tuple[str, str, dict], ...]:
    """The answers in ai-history.md, the oldest first: title, text and the verdicts the AI has given in a fixed form. Older answers have none of these."""
    parts = (e.partition("\n") for e in re.split(r"^(?=## \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} · )", history, flags=re.M))
    return tuple((header, *ai.without_stored(body)) for header, _, body in parts)


def last_advice(name: str) -> tuple[str, str | None]:
    """→ statement, verdict. An answer without a verdict only counts if no other one has a verdict: it does not take back what was said before."""
    unjudged = None
    for header, body, fixed in reversed(_answers(read(C.ai))):
        about = name in fixed or _is_about(header, body, name)
        others = checked_items(header, name, body if about else "")
        judged = body
        if (asked := _ASKED.match(header)) and "(+" not in header and name not in asked[1].split(", "):  # “**Discard:** all others” are those you have asked about
            judged = "\n".join(z for z in body.splitlines() if not ((t := ai.FOR_ALL.match(z)) and t[2] is not None))
        rx = ai.name_rx(name, others)
        verdict = fixed[name] if name in fixed else ai.read_verdicts(_with_heading(header, judged, name), [name, *others])[name] if about else None
        # Lines about this item; in brackets it is only mentioned to compare another one with it
        lines = [z for z in body.splitlines() if re.search(rx, ai.without_brackets(z))]
        if name not in fixed and name not in f"{header}\n{body}".replace("’", "'"):
            # A shortened name (“Topaz Ring”) can also mean something else: it only counts with an unambiguous verdict
            if not verdict or not lines:
                continue
            line = lines[0].strip()
            return f"({header[3:19]})\n" + (line if _VERDICT.match(line) else f"**{verdict}** {line}")[:1500], verdict
        said = {z: translation.canonical(t[1]) for z in lines if (t := _VERDICT.search(z))}  # “**Equip** Storm Crown instead of …” is said about the other one
        own = [z for z in lines if z not in said or said[z] == verdict]
        part = ai.section(body, name, others) or next((z for z in own if z in said), own[0] if own else "")
        if verdict and part and not ((t := _VERDICT.search(part)) and translation.canonical(t[1]) == verdict):
            # It is only in the heading of the list or in the line before, or another word comes first: “… it would be worth a **Buy**”
            head, _, rest = part.strip().partition("\n") if part.startswith("#") else ("", "", part.strip())
            part = f"{part[:t.start(1)]}{verdict}{part[t.end(1):]}" if t and name in fixed else f"{head}\n**{verdict}** {rest.lstrip()}"  # the fixed form counts, not the text
        elif verdict and not part:  # “**Discard:** all others”
            part = next((z for z in body.splitlines() if (t := ai.FOR_ALL.match(z)) and translation.canonical(t[1]) == verdict), "")
        if (one := _ONE.match(header)) and one[1] == name and (not part or _with_heading(header, body, name) != body):
            part = body  # check of a single item: the whole answer is about this item
        if name in fixed and verdict and not part.strip():
            part = f"**{verdict}**"
        if not part.strip():
            continue  # name only mentioned in the title, but not judged: look for an older answer
        found = f"({header[3:19]})\n{part.strip()[:1500]}", verdict
        if verdict:
            return found
        unjudged = unjudged or found
    return unjudged or ("", None)


_VERDICT = re.compile(rf"\*\*({translation.verdict_group(waystones=True)})[^*\n]*\*\*", re.I)
_JUDGED = re.compile(rf"(?m)^#{{2,6}}\W*(?:\d{{1,2}}[.)]\W*)?([^\W\d_][^\n*(（]*?)\** *(?:[(（][^\n]*)?\n+[\W_]*(?:{translation.verdict_group(waystones=True)})(?!\w|[\s*]*[:：]\W*$)", re.I)


_CHECKED = re.compile(r" · Check(?: kept items)?: (.*?)(?: \(\+\d+\))?(?= · |\s*$)")
_ASKED = re.compile(rf"## [\d-]+ [\d:]+{_CHECKED.pattern}")


def checked_items(header: str, name: str, body: str = "") -> list[str]:
    """The other items an answer is about, from its title: “… · Check: Storm Crown, Murky Loop · …”. Up to 1.12.1 it only had the first four: “(+3)”.
    Those of a full check and of a question named none up to 1.15.0, but the answer does: “### Storm Crown” and below it the verdict, not “**Discard:**” above
    a list."""
    found = [x for m in _CHECKED.findall(header) for x in m.split(", ")]
    if not found:  # “### Storm Crown – Helmet” is no other item than the Storm Crown. Its name goes first: there is an “and” in “Hand of Wisdom and Action”
        rx = ai.name_rx(name, [])
        found = [x for x in _JUDGED.findall(body) if not any(re.fullmatch(r"(?:(?:the|die|der|das|le|la|el|o|a)\s+)?\0", y, re.I) for y in re.split(
            r"\s*[:：,，、;&/|·\[\]]\s*|\s+[–—-]+\s+|\s+(?:and|und|vs\.?|versus|gegen|or|oder)\s+", re.sub(rx, "\0", x, flags=re.I)))]
    return [x for x in dict.fromkeys(found) if x and x != name]


def named_too(answer: str, z: dict, asked: list[str] = ()) -> list[str]:
    """The other items of the player an answer names, worn and kept ones. With them in the title “**Murky Loop**”, “**Discard**”, “- Storm Crown is better” is no list
    with the Storm Crown."""
    known = [n for x in (*z["equip"].values(), *(poeitem.parse(a["text"]) for a in read_kept())) if x and (n := x.get("name")) and n not in asked]
    return [n for n in dict.fromkeys(known) if re.search(ai.name_rx(n, [*known, *asked]), answer)]


_ONE = re.compile(r"## [\d-]+ [\d:]+ · Check: ([^,]+?)(?: · |\s*$)")
_FIRST = re.compile(rf"^(?:.*?\*\*|#+[\W\d]*)(?:\w[^\n:：*]{{0,38}}[:：]\W*)?(?:{translation.verdict_group(waystones=True)})(?!\w)", re.I | re.M)


def _with_heading(header: str, body: str, name: str) -> str:
    """The answer to a check of a single item can leave out whom its verdict is about. The app has asked for a heading, so it adds that itself: “- Entropy Vise has
    less Life” below “**Equip**” is a reason then, and no list of items to equip. `name`: the item you want to know something about."""
    one = _ONE.match(header)
    if not one or any(ai.section(body, x) for x in {one[1], name}) or not (t := _FIRST.search(body)):
        return body
    first, *more = body[t.start():].splitlines()
    named = lambda z: re.search(ai.name_rx(one[1], []), z)  # noqa: E731
    if not named(first) and any(named(z) and _FIRST.match(z) for z in more) and ai.read_verdicts(body, [one[1], *checked_items(header, one[1], body)])[one[1]]:
        return body  # “**Keep:** Entropy Vise (cold resistance)”, then “**Equip:** Storm Crown”
    return f"# {one[1]}\n{body[t.start():]}"


def _is_about(header: str, body: str, name: str) -> bool:
    """The answer names the item, or you have asked about it: then “**Discard:** all others” can mean it. Not in a full check, which says that about currency, too."""
    asked = _ASKED.match(header)
    return bool(asked and name in asked[1].split(", ") or re.search(ai.name_rx(name, checked_items(header, name)), body))


def replaced_advice(new: str, old: str) -> str | None:
    """What the AI says about the equipped item that `new` replaces: its reason if you should keep the old one, otherwise None.

    Only the latest answer that judges the new item counts. An older “Keep” for the old item was about something else."""
    for header, body, fixed in reversed(_answers(read(C.ai))):
        if new not in fixed and not _is_about(header, body, new):
            continue
        body = _with_heading(header, body, new)
        others = checked_items(header, new, body)
        verdicts = {n: fixed.get(n, v) for n, v in ai.read_verdicts(body, [new, old, *(x for x in others if x != old)]).items()}
        if not verdicts[new]:
            continue
        if verdicts[old] is None and verdicts[new] == "Keep":  # “### Entropy Vise”, “**Keep**”, “- Victory Nails stay on, …”: the new one is only for the stash
            part, start = ai.section(body, new, [old, *others]), rf"\s*[-*•]\s+(?:\*\*)?{ai.name_rx(old, [new])}"
            reason = next((z.strip() for z in part.splitlines() if re.match(start, z)), None)
            return reason and f"({header[3:19]})\n**Keep**: {reason[:700]}"
        if verdicts[old] != "Keep":
            return None
        return f"({header[3:19]})\n**Keep**: {_reason_to_keep(body, old, [new, *others])[:700]}"
    return None


@functools.cache
def _slot_names() -> str:
    """“Ring 1” and “Ring” in all languages, as a pattern. In brackets behind an item this is where it is worn, not a reason."""
    names = {y for label in poeitem.SLOT_LABEL.values() for x in translation.in_all_languages(label) for y in (x, re.sub(r"\s*\d$", "", x))}
    return "|".join(re.escape(x) for x in sorted(names, key=len, reverse=True))


def _reason_to_keep(body: str, name: str, others: list[str]) -> str:
    """“**Keep:** Victory Nails (spare for Act 4), Doom Bind (…)”: only what is about this item. “Better than Victory Nails (12 Life)” is said about the new one."""
    rx, lines, point = ai.name_rx(name, others), body.splitlines(), r"\s*(?:[-*•]|\d+[.)])\s+"
    verdict = rf"^\W*(?:[^\W\d_][^\n:：]{{0,38}}[:：]\W*)?(?:{translation.verdict_group(waystones=True)})\W*"
    said = lambda z: [t.end(1) for t in _VERDICT.finditer(z) if translation.canonical(t[1]) == "Keep"]
    # “**Keep:** …”, “**Keep** (for later): …” or “**Keep** Victory Nails”, not “**Keep** in mind: you need level 45, wear Victory Nails until then”
    clear = lambda z: not said(z) or any(re.match(rf"[\s*]*(?:[(（][^()（）]*[)）][\s*]*)?(?:[:：–—-]|$|{rx})", z[k:]) for k in said(z))
    named = [k for k, z in enumerate(lines) if re.search(rx, ai.without_brackets(z))]

    # The line that says it, or a point of the list below “**Keep:**”. The last one, because the AI is asked for it at the end
    own, line = ai.section(body, name, others).splitlines(), None
    for k in named:
        above = next((z.strip() for z in reversed(lines[:k]) if z.strip() and not re.match(point, z)), "")
        if lines[k] not in own[:1] and (said(lines[k]) or lines[k] not in own and re.match(rf"{point}\W*{rx}", lines[k]) and _VERDICT.match(above) and said(above)):
            line = lines[k] if line is None or clear(lines[k]) or not clear(line) else line
    # “### Old Ring”, “**Keep**”, “- cold resistance for Act 4”, or the name without a heading
    alone = [k for k in named if re.fullmatch(rf"[\W\d_]*{rx}\W*", ai.without_brackets(lines[k]))]
    below, text = [], (own or lines[alone[-1]:] if own or alone else [])[1:]
    for before, z, after in zip(["", *text], text, [*text[1:], ""]):
        next_one = re.match(r"\W*\d+[.)]\s|[-*•\s]*\*\*[^*]+\*\*\s*$", z) and _VERDICT.match(after.strip()) and not ai.FOR_ALL.match(after)  # “**Murky Loop**” and below it its verdict
        if re.match(r"\s*(?:---|#)", z) or below and (next_one or _VERDICT.match(z.strip()) or z.strip() and not before.strip() and not re.match(point, z)):
            break  # “**Discard:** all others”, or another paragraph
        z = re.sub(verdict, "", z, flags=re.I) if said(z) else z
        below += [z] if re.search(r"\w", z) else []

    line = line if line and (clear(line) or not below) else lines[named[-1]] if named and not below else ""
    signs = r"[*:：\s”“\"'`_]*"
    m = re.search(rf"{rx}(?:{signs}[(（]\s*(?:{_slot_names()})\s*[)）])?{signs}[(（](?!\s*(?:{_slot_names()})\s*[)）])((?:[^()（）]|[(（][^()（）]*[)）])*)[)）]", line, re.I)
    return (m[1] if m else "\n".join(below) or re.sub(rf"^{point}", "", line)).strip()


def keep_replaced(old: str, new: str) -> None:
    """Equipping with “keep the old item”: it goes on the list, with the reason of the AI if there is one."""
    name = poeitem.parse(old)["name"]
    keep(same_text(old), replaced_advice(new, name) or "")
    add_to_history(f"{name} kept (in the stash)")


def with_replaced(comparison: dict | None, item: dict | None) -> dict | None:
    """Adds to every slot of a comparison whether the AI wants to keep what is in there now."""
    for va in (comparison or {}).get("variants", []):
        va["keep_old"] = replaced_advice(item["name"], va["old_name"]) if item and va.get("old_name") else None
    return comparison


def ai_verdict(name: str, since: str | None = None) -> str | None:
    """The AI's last verdict on an item (Anlegen/Kaufen/Craften/Aufheben/Weg), only if it came after `since`."""
    e, verdict = last_advice(name)
    return None if since and e[1:17] < since[:16] else verdict


# --- Kept items (they are in the player's stash) ---------------------------------------------------

def read_kept() -> list[dict]:
    return read_json(C.kept, {"items": []}).get("items", [])


def write_kept(items: list[dict]) -> None:
    write_json(C.kept, {"items": items})


def kept_text(z: dict | None = None, until: float | None = None) -> str:
    """For the AI: what is in the stash, why (its own reason from back then) and what the app calculates for equipping it. until: also what crafting would bring, waits so long for the numbers."""
    items = read_kept()
    if not items:
        return "none"
    z = z or state()
    parsed = [poeitem.parse(a["text"]) or {} for a in items]
    blocks, offhands = [], [(x, "also kept") for x in parsed if x and poeitem.slot_type(x["class"]) == "offhand"]
    compared = [poeitem.compare(it, z["equip"], z["char"]) if it else {"category": "?", "notes": [], "variants": []} for it in parsed]
    if not ai.limit_chars():  # there is no room for these numbers in a small context
        pob_wait([(it, a["text"], v) for a, it, v in zip(items, parsed, compared)], z["equip"], time.monotonic() + POB_WAIT_S)
    made = craft_texts([(a["id"], it, a["text"], best_slot(v)) for a, it, v in zip(items, parsed, compared) if it], "kept", until)
    for a, it, v in zip(items, parsed, compared):
        new = ai_advice(it.get("name", "")) if it else ""
        reason = new if new and new[1:17] > a["time"][:16] else (a.get("reason") or "")
        reason = said_before(re.sub(r"\s+", " ", reason).strip()[:700], z["equip"])
        together = poeitem.pairs(it, z["equip"], z["char"], offhands) if it and poeitem.slot_type(it["class"]) == "weapon" else None  # the pair is listed once, with the weapon
        comparison = poeitem.comparison_text(it, v, together or None) if it else ""
        blocks.append(f"## {it.get('name', '?')} (kept since {a['time'][:16]})\n```\n{a['text']}\n```" +
                      (f"\nComparison by the app (if equipped now):\n{comparison}" if comparison else "") + pob_text(v) + item_data_text(it, int(z["char"].get("level") or 1)) + (f"\n{made[a['id']]}" if made.get(a["id"]) else "") +
                      (f"\n{reason}" if reason else ""))
    return "\n\n".join(blocks)


def said_before(reason: str, equip: dict) -> str:
    """For the AI: its last statement about a kept item, with the time and whether you have changed your gear since then. Otherwise it takes over its old numbers."""
    m = re.match(r"\((\d{4}-\d\d-\d\d \d\d:\d\d)\) ", reason)
    if not m:
        return reason and f"Your last assessment: {reason}"
    worn = lambda e: {s: it["text"] for s, it in e.items() if it}  # noqa: E731
    changed = worn(gear_at(m[1])) != worn(equip)
    return f"What you said on {m[1]}{', before the gear changed, so its numbers may be out of date' if changed else ''}: {reason[m.end():]}"


def kept_with_comparison() -> list[dict]:
    z, stash, asked = state(), read_stash()["items"], pob_ready()
    out = []
    for a in read_kept():
        item = poeitem.parse(a["text"])
        comparison = with_replaced(poeitem.compare(item, z["equip"], z["char"]), item) if item else None
        pob_for(item, a["text"], comparison, z["equip"], asked)
        add_summary(comparison, z)
        new = ai_advice(item["name"]) if item else ""
        current = new if new and new[1:17] > a["time"][:16] else ""
        out.append({**a, "item": gamedata.enrich(item), "crafting": crafts.short(crafts.steps(item, stash, False)),
                    "base": gamedata.better_base(item, int(z["char"].get("level") or 1)),
                    "comparison": comparison,
                    "verdict": ai_verdict(item["name"], a["time"]) if current else None, "reason_now": current})
    return out


# --- gear.txt ------------------------------------------------------------------------------------

def read_gear_blocks(file: Path | None = None):
    raw = read(file or C.gear)
    nl = "\r\n" if "\r\n" in raw else "\n"
    blocks, cur = [], None  # [header line, slot, lines]
    for line in raw.splitlines():
        s = line.strip()
        key = s[:-1].lower() if s.endswith(":") else None
        slot = SLOT_HEADERS.get(key) or OLD_SLOT_HEADERS.get(key)
        if slot:
            cur = [line, slot, []]
            blocks.append(cur)
        elif s.lower().startswith("gold:") and s.lower() != "gold:":
            cur = [line, "gold", []]
            blocks.append(cur)
        elif cur is not None:
            cur[2].append(line)
    return blocks, nl


def read_gear(file: Path | None = None) -> tuple[dict, dict]:
    blocks, _ = read_gear_blocks(file)
    equip, raw = {}, {}
    for _header, slot, lines in blocks:
        text = "\n".join(lines).strip()
        raw[slot] = text
        equip[slot] = poeitem.parse(text)
    for slot in poeitem.SET_SLOTS:  # the weapon of the first set is used in this one as well
        if raw.get(slot) == poeitem.SAME:
            equip[slot] = equip.get(slot.rstrip("23"))
    for slot in closed_slots(raw):
        equip[slot] = None
    return equip, raw


def gives_ring_slot(nodes) -> bool:
    K = tree.compact()["nodes"] if nodes else {}
    return any("+1 Ring Slot" in z.split("\n") for k in nodes for z in K[k].get("s") or ())


def closed_slots(raw: dict) -> list[str]:
    """The ring of the third slot, if the notable for this slot is not allocated any more. It stays in the file and counts again as soon as you take the notable back."""
    return ["ring3"] if raw.get("ring3") and "ring3" not in poeitem.ring_slots() else []


def gear_at(time: str) -> dict:
    """The items you were wearing then. set_slots() copies the gear before every change, so the first copy after that time still has them."""
    stamp = re.sub(r"[-:]", "", time).replace(" ", "_")
    return read_gear(next((p for p in sorted((C.archive / "backups").glob("gear_*.txt")) if p.stem[5:] > stamp), None))[0]


def set_slot(slot: str, text: str) -> str | None:
    """Replaces a slot in gear.txt, returns the old item text."""
    return set_slots({slot: text})[slot]


def set_slots(texts: dict[str, str]) -> dict[str, str | None]:
    """Replaces slots in gear.txt, returns the old item texts."""
    blocks, nl = read_gear_blocks()
    backup = C.archive / "backups"
    backup.mkdir(parents=True, exist_ok=True)
    copy = backup / f"gear_{datetime.now():%Y%m%d_%H%M%S}.txt"
    if translation.exists(C.gear) and not copy.exists():  # a two-handed weapon also takes off the shield: the first copy has both
        shutil.copy2(C.gear, copy)
        for old in sorted(backup.glob("gear_*.txt"))[:-30]:
            old.unlink()
    replaced = {}
    for slot, text in texts.items():
        replaced[slot] = None
        for b in blocks:
            if b[1] == slot:
                replaced[slot] = "\n".join(b[2]).strip() or None
                b[2] = text.strip().split("\n") + [""]
                break
        else:
            new = [HEADER_FOR_SLOT.get(slot, slot + ":"), slot, text.strip().split("\n") + [""]]
            idx = next((i for i, b in enumerate(blocks) if b[1] == "flask1"), len(blocks))
            blocks.insert(idx, new)
    lines = []
    for header, _, content in blocks:
        lines.append(header)
        lines.extend(content)
    write(C.gear, nl.join(lines).rstrip() + nl)
    return {slot: old if game_language.code_of(old) else None for slot, old in replaced.items()}


def no_place(item: dict | None, slot: str) -> str:
    """Why the game does not let you wear the item there. The page does not offer it, but it can be older than your new weapon."""
    if slot == "ring3" and slot not in poeitem.ring_slots():
        return "You only have this ring slot while the passive that gives it is allocated."
    n, hand = next(((n, h) for n, pair in poeitem.WEAPON_SETS.items() for h, s in zip(("weapon", "offhand"), pair) if s == slot), (0, ""))
    return poeitem.no_place(item, read_gear()[0], n, hand) if item and n else ""


def empty_other_hand(slot: str) -> list[tuple[str, str]]:
    """The game takes off the offhand when a two-handed weapon goes into the main hand, and a quiver without a bow. → [(slot, text of the item)]"""
    for n, (hand, other) in poeitem.WEAPON_SETS.items():
        if slot == hand:
            gear = poeitem.in_set(read_gear()[0], n)
            main, off = gear.get("weapon"), gear.get("offhand")
            if main and off and not poeitem.together(main, off, gear):
                raw = read_gear()[1]
                old = set_slots({other: "", **same_in_other_sets(raw, other)})[other]
                return [(other, old)] if old and not in_another_set(other, old) else []
    return []


def same_in_other_sets(raw: dict, slot: str) -> dict[str, str]:
    """The other sets that use what is in this slot of the first set. If it changes there, they keep the old item: “the same as in set 1” becomes its text."""
    return {s: raw.get(slot) or "" for s in poeitem.SET_SLOTS if s[:-1] == slot and raw.get(s) == poeitem.SAME}


def in_another_set(slot: str, text: str) -> bool:
    """Whether another weapon set still uses what has been taken out of this slot. Then it is still worn."""
    raw = read_gear()[1]
    return slot in poeitem.HAND_SLOTS and any(same_text(raw.get(s) or "") == same_text(text) for pair in poeitem.WEAPON_SETS.values() if slot not in pair for s in pair)


def put_on(slot: str, text: str, same_item: bool = False) -> list[tuple[str, str]]:
    """Puts an item into its slot. → [(slot, text)] of everything that is not worn any more, in no weapon set.
    same_item: it is the one that is in there already, only its text is another one."""
    old = set_slots({slot: text, **({} if same_item else same_in_other_sets(read_gear()[1], slot))})[slot]
    return [(slot, old)] * bool(old and not same_item and not in_another_set(slot, old)) + empty_other_hand(slot)


# --- Character, stash ---------------------------------------------------------------------------

def add_to_history(line: str) -> None:
    """New entry at the top of the history (history.md), with date and time."""
    with LOCK:
        lines = read(C.history).splitlines() or [f"# {translation.word('History')}", "", translation.word("The app writes this file (newest entries at the top)."), ""]
        idx = next((i for i, z in enumerate(lines) if z.startswith("- ")), len(lines))
        lines.insert(idx, f"- {datetime.now():%Y-%m-%d %H:%M} (App) {line}")  # in English, the page translates it
        write(C.history, "\n".join(lines) + "\n")


def history_last(n: int = 20) -> list[str]:
    return [z for z in read(C.history).splitlines() if z.startswith("- ")][:n]


_BY_THE_APP = re.compile(r"(- [\d: -]{16} \(App\) )(.*)$")


def history_english(n: int) -> list[str]:
    """For the AI: entries by the app in English. Until December 2026 they were stored in the language of the app."""
    return [m[1] + translation.english(m[2]) if (m := _BY_THE_APP.match(z)) else z for z in history_last(n)]


def history_shown() -> str:
    """For the page, which translates the messages: with the names of items, quests, areas and passives as they are in the game."""
    text, d = read(C.history), dictionary()
    if not d:
        return text
    tree_texts()  # reads the names of the passives, if they are on this PC
    return "\n".join(m[1] + translation.with_names(m[2], names_in_message(m[2], d)) if (m := _BY_THE_APP.match(z)) else z for z in text.split("\n"))


def names_in_message(message: str, d: "game_language.Dictionary"):
    """What stands in a message → the same with the names of the game: “Captain Hartlin (Journey's End)”, “new: Momentum, Lucky Rabbit Foot”. Only a whole name counts."""
    if message.startswith("Build "):  # the name of a build is by the player or a guide
        return lambda t: t
    areas, classes = areas_in_game(), tree_texts().get("classes") or {}
    tree_ = translation.english(message).startswith("Passive tree")  # a gem can have the same name as a passive

    def name(t: str) -> str:
        return d.passives.get(t, t) if tree_ else areas.get(t) or classes.get(t) or d.shown(t)

    def shown(t: str, between=(r"( \(|\)|; | · |: | → |[“”])", r"(, )")) -> str:
        if not re.search(r"[A-Za-z]{2}", t) or t in translation.messages(translation.DEFAULT):
            return t  # a word of the app, the page translates it
        if (whole := name(t)) != t or not between:
            return whole
        parts = re.split(between[0], t)
        return shown(t, between[1:]) if len(parts) == 1 else "".join(x if i % 2 else shown(x, between) for i, x in enumerate(parts))
    return shown


def read_goals() -> dict:
    return read_json(C.goals, {"goals": []})


def read_char() -> dict:
    return without_gaps(read_json(C.character, {"name": C.dir.name, "level": 1, "act": 1, "base_attributes": {}}))


GAPS: set[tuple[str, ...]] = set()  # already in the log


def without_gaps(char: dict) -> dict:
    """An entry without a value, which only somebody can write who changes the file by hand, counts as not there. Every page would end with an error otherwise."""
    gone = []

    def clean(d: dict, where: str) -> None:
        for k in [k for k, v in d.items() if v is None]:
            d.pop(k)
            gone.append(f"{where}{k}")
    clean(char, "")
    for part in ("base_attributes", "other_resi", "resi_penalty", "enchants_then"):
        clean(char.get(part) or {}, f"{part}.")
    clean((char.get("enchants_then") or {}).get("gave") or {}, "enchants_then.gave.")
    if sync := char.get("sync"):
        for part in ("gear_at_sync", "quest_at_sync"):
            clean(sync.get(part) or {}, f"sync.{part}.")
        if "level" in sync and sync["level"] is None:  # the others can be unknown
            clean(sync, "sync.")
    for q in char.get("quests") or []:
        known = next((r for r in campaign.REWARDS if q and r["id"] == q.get("id")), {})
        for d in (q or {}, (q or {}).get("resi") or {}, (q or {}).get("attributes") or {}):
            for k in [k for k in ("act", "name", "life", "spirit", *poeitem.ELEMENTS, *poeitem.ATTRS) if k in d and d[k] is None]:
                d.pop(k)
                d.update({k: known[k]} if d is q and k in known else {})
                gone.append(f"quests.{q.get('id')}.{k}")
    if any(not q or "id" in q and q["id"] is None for q in char.get("quests") or []):
        char["quests"] = [q for q in char["quests"] if q and q.get("id") is not None]
        gone.append("quests")
    report_gaps(C.character, gone)
    return char


def report_gaps(file: Path, gone: list[str]) -> None:
    if gone and (str(file), *gone) not in GAPS:
        GAPS.add((str(file), *gone))
        translation.report(f"{file.name}: entries without a value are left out: {', '.join(gone)}")


def read_stash() -> dict:
    return {"items": {}, **read_json(C.stash, {})}


def set_stash(name: str, amount: int, class_: str = "") -> None:
    with LOCK:
        stash = read_stash()
        entry = stash["items"].get(name, {})
        entry.update({"amount": max(0, int(amount)), "class": class_ or entry.get("class", ""),
                      "updated": now(), "estimated": False})
        stash["items"][name] = entry
        stash["updated"] = now()
        write_json(C.stash, stash)


def from_enchants(equip: dict) -> dict[str, float]:
    """What the mods of corruption and other enchantments give, and what catalysts add (without the tags of a modifier nobody knows that)."""
    without = poeitem.total({s: it and {**it, "mods": [{**m, "tags": ""} for m in it["mods"] if m["kind"] != "enchant"]} for s, it in equip.items()})
    return {k: v - without.get(k, 0) for k, v in poeitem.total(equip).items() if isinstance(v, (int, float)) and v != without.get(k, 0)}


def worked_out(char: dict, change) -> dict:
    """The character with something the app has found out about its old file. It is saved, so that this only happens once.
    On a full disk it is worked out again the next time, the page still has to show something."""
    change(char)
    with LOCK:
        saved = read_char()  # it can have changed since it was read, or it is another character by now
        if (saved.get("sync") or {}).get("time") == (char.get("sync") or {}).get("time"):
            change(saved)
            with contextlib.suppress(OSError):
                write_json(C.character, saved)
    return char


def with_enchants(char: dict) -> dict:
    """Until 1.12.1 the app did not know these mods and catalysts. What they gave when the character panel was read is in the base and comes out of it here,
    not in the values themselves: “Undo” of an export code compares them with those of the import."""
    sync = char.get("sync") or {}
    if not sync or sync.get("enchants"):
        return char
    if (before := char.get("enchants_then") or {}).get("time") != sync.get("time") or "gave" not in before:
        then = {"time": sync.get("time"), "gave": from_enchants(gear_at(sync.get("time") or ""))}  # only the last 30 copies are kept
        char = worked_out(char, lambda c: c.update(enchants_then=then))
    gave = char["enchants_then"]["gave"]
    return {**char, "base_attributes": {a: v - gave.get(a, 0) for a, v in char.get("base_attributes", {}).items()},
            "other_resi": {e: v - gave.get("res_" + e, 0) for e, v in char.get("other_resi", {}).items()},
            "sync": {**sync, "life_from_gear": sync.get("life_from_gear", 0) + gave.get("life_eq", 0),
                     "gear_at_sync": {k: v + gave.get(k, 0) for k, v in (sync.get("gear_at_sync") or {}).items()}}}


def right_ascendancy(char: dict) -> dict:
    """Until 1.12.1 the app had the working titles of some ascendancies: a character that is a Warbringer still says “Brute”."""
    try:
        asc = tree.find_class(char.get("class") or "")[1] if tree.there() else None
    except (OSError, ValueError):  # the short form has to be made again, but its data is gone and cannot be loaded
        asc = None
    old = f"/ {asc['title']}" if asc and asc.get("title") else None
    if not old or old not in char["class"]:
        return char
    return worked_out(char, lambda c: c.update({"class": (c.get("class") or "").replace(old, f"/ {asc['name']}", 1)}))


def state() -> dict:
    equip, _ = read_gear()
    char = read_char()
    sync = char.get("sync") or {}
    if sync.get("life") is not None and sync.get("life_from_gear") is None:
        life = poeitem.total(equip)["life_eq"] - from_enchants(equip).get("life_eq", 0)
        char = worked_out(char, lambda c: c["sync"].update(life_from_gear=life) if c.get("sync") and c["sync"].get("life_from_gear") is None else None)
    char = with_enchants(right_ascendancy(char))
    char = {**char, "_gems": gem_requirements(), "_guide_sets": guide_sets(char)}
    c = poeitem.calculate(equip, char)
    return {"equip": equip, "char": char, "calculated": {**c, **gamedata.defence(c["armour"], c["evasion"], int(char.get("level") or 1)), "sets": poeitem.other_sets(equip, char)}}


# --- Clipboard (built-in logger) --------------------------------------------------------------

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
    """None = the clipboard is in use right now, '' = no text."""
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


def beep(high=False):
    try:
        import winsound
        winsound.Beep(1200 if high else 880, 70)
    except Exception:
        pass


# --- Language of the game --------------------------------------------------------------------------------------------
# An item from a game that is not in English is translated before it is saved (game_language.py), everything behind it only knows English.
# The pages show the texts of the game again: every answer of the server brings the ones it needs along ("in_game").

FOREIGN: queue.Queue = queue.Queue()
_GAME: dict = {"code": None, "areas": {}}  # areas: {English: in the game} since the start, see areas_in_game()


def language_of_game() -> str:
    """Language of the last copied item, at the start of the app the one from the settings of the game."""
    if _GAME["code"] is None:
        code = ai._read().get("game_language")
        _GAME["code"] = code if code in game_language.LANGUAGES else "en"
    return _GAME["code"]


def knows_language_of_game() -> bool:
    """Whether the game has said it, in its settings file or with an item. As long as it has not, language_of_game() is English."""
    # Until December 2026 it was only stored if it was another language than English, but who has loot has copied something
    _GAME["known"] = _GAME.get("known") or bool(ai._read().get("game_language")) or C is not None and bool(read(C.drops).strip())
    return _GAME["known"]


def set_language_of_game(code: str) -> None:
    if code == language_of_game() and ai._read().get("game_language"):
        return
    with ai._LOCK:
        ai._write({**ai._read(), "game_language": code})
    if code == _GAME["code"]:
        return
    global _LANGUAGE
    _GAME.update(code=code, areas={})
    _LOG_CACHE["key"] = None  # read the area again
    _LANGUAGE = None  # the language of the app can depend on it
    language()
    translation.report(f"Language of the game: {'English' if code == 'en' else game_language.LANGUAGES[code]['name']}")
    if code != "en" and STATUS["port"]:  # at the start of the app main() does it
        LOADING.plan("language")
        threading.Thread(target=prepare_language, daemon=True).start()


def dictionary() -> "game_language.Dictionary | None":
    """For the display and for search strings. None if the game is in English or nothing is loaded yet."""
    return game_language.stored(language_of_game())


def stored_item_in_english(text: str) -> str | None:
    """Items from another language that were saved before the app could read them."""
    d = game_language.stored(game_language.code_of(text))
    return game_language.english(text, d, None)["text"] if d else None


poeitem.to_english = stored_item_in_english


def character_names() -> list[str]:
    return [p["name"] for p in characters.profiles(BASE) if p.get("name")]


def _windows_folder(key: str, default: Path) -> Path:
    """Where Windows really keeps a folder: Pictures and Documents are often in OneDrive."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as h:
            return Path(os.path.expandvars(winreg.QueryValueEx(h, key)[0]))
    except (ImportError, OSError):
        return default


def game_folder() -> Path:
    """The folder of the game in Documents: settings, build files, screenshots."""
    return _windows_folder("Personal", Path.home() / "Documents") / "My Games" / "Path of Exile 2"


GAME_SETTINGS = game_folder() / "poe2_production_Config.ini"


def read_game_settings() -> None:
    """In which language does the game run? Read at the start and when the game has written its settings file again."""
    try:
        changed = GAME_SETTINGS.stat().st_mtime_ns if GAME_SETTINGS.exists() else None
        if changed == _GAME.get("settings"):
            return
        _GAME["settings"] = changed
        code = game_language.code_of_config(read(GAME_SETTINGS))
        if code:
            set_language_of_game(code)  # the game is still starting, so the texts are there before the first item
    except Exception as e:  # noqa: BLE001 - then the first copied item decides
        translation.report(f"Language of the game: {e}")


def tree_texts(load: bool = False) -> dict:
    """The texts of the passive tree in the language of the game, as your class has them. {} if the game is in English or they are not loaded."""
    d = dictionary()
    if not d or not tree.there():
        return {}
    ours = tree.compact()
    known = game_language.tree_texts(d, ours, ours.get("version", tree.VERSION), load and not OFFLINE)
    own, both = tree.find_class(read_char().get("class", "")), (ours.get("by_class"), known.get("by_class"))
    different, there = (tree.own_versions(x, *own) for x in both)
    return {**known, "nodes": {**{k: v for k, v in known["nodes"].items() if k not in different}, **there}} if different and known else known


def charm_passives() -> tuple[dict[str, int], list[str]]:
    """The notables that give charm slots, and which of them are allocated in the current tree."""
    if not tree.there():
        return {}, []
    nodes = tree.compact()["nodes"]
    if _CHARM_NODES.get("of") is not nodes:
        _CHARM_NODES.update(of=nodes, found={k: int(m[1]) for k, n in nodes.items() for z in n.get("s") or [] if (m := re.match(r"\+(\d+) Charm Slots?$", z))})
    found = _CHARM_NODES["found"]
    try:
        current = set(map(str, tree.read(C.tree)["current"]["nodes"]))
    except Exception:  # noqa: BLE001 - no tree read in yet
        current = set()
    return {nodes[k]["n"]: n for k, n in found.items()}, [nodes[k]["n"] for k in found if k in current]


_CHARM_NODES: dict = {}
poeitem.charm_passives = charm_passives
_ALLOCATED: dict[Path, tuple[int, tuple[frozenset, tuple]]] = {}  # for every tree: when it was saved, its notables, and the lines of its passives


def allocated_passives() -> tuple[frozenset, tuple]:
    """(names of the allocated notables and keystones, lines of the passives that count with every weapon set)"""
    nothing = frozenset(), ()
    try:
        path = C.tree
        saved, (of, found) = translation.stat(path).st_mtime_ns, _ALLOCATED.get(path, (None, nothing))
        if of != saved and tree.there():
            nodes = tree.compact()["nodes"]
            yours = tree.read(path)["current"]["nodes"]
            found = (frozenset(nodes[k]["n"] for k in yours if nodes[k]["t"] in ("notable", "keystone")),
                     tuple(x for k, n in yours.items() if n == "main" for z in nodes[k].get("s") or () for x in z.split("\n")))
            _ALLOCATED[path] = saved, found
        return found if _ALLOCATED.get(path, (None,))[0] == saved else nothing
    except (OSError, ValueError, KeyError, AttributeError):  # no tree read in yet
        return nothing


def allocated_names() -> frozenset:
    """Names of the allocated notables and keystones. Some of them change which weapons you can use."""
    return allocated_passives()[0]


poeitem.allocated, poeitem.passive_lines = allocated_names, lambda: allocated_passives()[1]


def all_quests() -> dict:
    """Every quest of the game, also those without a permanent reward. They are ticked off separately, the others together with the reward."""
    guide = read(C.guide) + "\n" + "\n".join(x.get("item") or "" for g in read_json(C.guide_gear, {"acts": {}}).get("acts", {}).values() for x in g.get("slots", []))
    rewards = {(q["quest"], q["act"]): q["id"] for q in campaign.REWARDS if "quest" in q}
    char = read_char()
    for q in char.get("quests", []):  # where the guide only says what you get, the item for it is known as well
        guide += "\n" + next((c["item"] for c in campaign.CHOICES.get(q["id"], ()) if c["key"] == q.get("guide") and "item" in c), "")
    found = quests.load(language_of_game(), OFFLINE)
    return {"list": [{**quests.recommended(q, guide), "reward_id": rewards.get((q["english"], q["act"]))} for q in found["quests"]],
            "from": found["time"], "renewing": found["renewing"], "failed": found["failed"], "done": quests.ticked(char.get("side_quests") or [], found["quests"])}


def quest_in_game(q: dict) -> dict:
    """A quest with the names as they are in the game, for the display."""
    name, reward, area = q["name"].split(" (")[0], q.get("reward") or "", q.get("area") or ""
    d = dictionary()
    if not d:
        return {**q, "name": name, "reward": reward}
    if (shown := d.place(name) or d.shown(name)) == name:  # “Ascension 1: Trial of the Sekhemas”
        for english, local in game_language.names_in(name, d).items():
            shown = shown.replace(english, local)
    return {**q, "name": shown, "reward": d.reward(reward), "area": place_in_game(area), **({"options": [d.reward(x) for x in q["options"]]} if "options" in q else {})}


def areas_in_game() -> dict[str, str]:
    """{English: in the game}: the areas the log has named since the start, and the ones stored with the maps of this character."""
    if _GAME.get("read") != (key := (C and C.maps, language_of_game())):
        runs = read_json(C.maps, {"runs": []}).get("runs", []) if C and translation.exists(C.maps) else []
        _GAME.update(read=key, maps={r["name"]: x["name"] for r in runs if (x := r.get("in_game")) and x["game"] == key[1]})
    return {**_GAME["maps"], **_GAME["areas"]}


def place_in_game(area: str) -> str:
    d = dictionary()
    return areas_in_game().get(area) or (d.shown(area) if d and area else area)


def place_in_english(name: str) -> str:
    """“Zikkurat-Lager” → “Ziggurat Encampment”."""
    d = dictionary()
    known = {**(d.data.get("places") or {} if d else {}), **areas_in_game()}
    return next((english for english, local in known.items() if local.casefold() == name.casefold()), name)


def quest_texts(quests: list[dict]) -> dict[str, str]:
    """{English: in the game} for the quest lists of the pages."""
    out = {}
    for q in quests:
        x = quest_in_game(q)
        out.update({q["name"].split(" (")[0]: x["name"], q.get("reward") or "": x["reward"], q.get("area") or "": x["area"]})
        for c in campaign.CHOICES.get(q.get("id"), ()) if (d := dictionary()) else ():
            out.update({c["reward"]: d.reward(c["reward"]), c.get("item") or "": d.shown(c.get("item") or "")})
    return {a: b for a, b in out.items() if a and a != b}


def words_for_ai(system: str, prompt: str = "") -> str:
    """If the AI answers in the language of the game, it uses the words of the game. The other names stay English, the display replaces them."""
    d = dictionary()
    if not d or translation.answer_code() != d.code:
        return system
    system += ("\n\nThe player's game runs in the language of your answer. Write about stats, modifiers and types of items with the words of the game, never with the "
               "English ones or a translation of your own. Currency has its name of the game here as well (English = in the game):\n")
    limit = ai.limit_chars()
    return system + game_language.game_words(d, prompt, limit and max(0, limit - len(system) - len(prompt)))


def texts_ready() -> str:
    """Language of the game and what is there of its texts: “en”, “de” (nothing yet), “de+items”, “de+items+tree”. The pages draw again when it changes."""
    return language_of_game() + ("+items" if dictionary() else "") + ("+tree" if tree_texts() else "")


def old_texts_stay(code: str, e: Exception) -> None:
    translation.report(f"Texts of the game ({game_language.LANGUAGES[code]['name']}) not loaded: {e}")
    set_notification("game_data", "Game data not up to date", "The texts of your game could not be read. The app uses the last loaded data.")


game_language.old_ones_stay = old_texts_stay


def prepare_language(pause: float = 0.5) -> None:
    """Loads the dictionary, so that it is there before the first item is copied. Then, one after the other, the texts of the types of items
    you wear and of your recorded gems: you copy these most often, and gems recorded in another language are shown in the current one."""
    code, failed = language_of_game(), False
    if code == "en" or OFFLINE:
        return LOADING.done("language")
    LOADING.step("language")
    try:
        gamedata.areas(load=True)
        _LOG_CACHE["key"] = None
        d = game_language.load(code)
        tree_texts(load=True)
        game_language.load_places(d, [x for q in read_char().get("quests", []) for x in (q["name"].split(" (")[0], q.get("area"))])
        game_language.load_items(d)
        skills = read_skills()
        gems = [x["name"] for g in gem_groups(skills) for x in (g, *g.get("supports", [])) if x.get("name") and x.get("text")]
        jobs = [(game_language.load_type, game_language.type_page(it)) for it in read_gear()[0].values() if isinstance(it, dict)]
        jobs = list(dict.fromkeys(jobs + [(game_language.gem_lines, n) for n in gems]))
        for i, (job, what) in enumerate(jobs):
            LOADING.step("language", i, len(jobs))
            if language_of_game() != code or game_language.stored(code) is not d:
                return
            if what and what not in d.data["pages"] and (what not in d.data["gems"] or what in d.data.get("gems_old", ())):
                job(d, what)
                time.sleep(pause)
        read_gems_again()
    except Exception as e:  # noqa: BLE001 - tried again with the first copied item
        failed = True
        translation.report(f"Language of the game: {e}")
    finally:
        LOADING.done("language", failed)


def read_gems_again() -> None:
    """The gems recorded by an earlier version, or while there was no network, have lines the app did not know then. Once for each gem and reader."""
    d = dictionary()
    if not d or C is None or not translation.exists(C.skills):
        return
    mark = f"{d.code}{game_language.GEM_READER}"
    with LOCK:
        skills, changed = read_skills(), False
        for x in [x for g in gem_groups(skills) for x in (g, *g.get("supports", []))]:
            lines = d.data["gems"].get(x.get("name"))
            if x.get("text") and lines and x.get("read") != mark and x["name"] not in d.data.get("gems_old", ()):
                x.update(text=game_language.read_again(x["text"], d, lines), read=mark)
                changed = True
        if changed:
            write_json(C.skills, skills)


def no_downloads(url: str) -> str:
    raise OSError(url)  # the app was started with --offline


MODES = ("vendor_mode", "keep_mode", "stash_mode")


def copied_now() -> dict:
    """For an item that has to wait for its translation: whose it is, and which mode is on."""
    return {"paths": C, **{k: bool(STATUS[k]) for k in MODES}}


def take_for_another(item: dict, text: str, copied: dict) -> None:
    """You have switched to another character while the item was translated. It belongs to the one that was active when you copied it, with the mode of that moment.
    Gear and gems go to the loot, because recording them goes on in steps, and these are over with the switch."""
    if not object.__getattribute__(copied["paths"], "dir").is_dir():
        return translation.report(f"{item['name']}: not saved, its character is deleted.")
    ASKED.other = copied["paths"]
    try:
        text, stack = same_text(text), poeitem.stack_amount(item)
        if copied["keep_mode"] and stack is None:
            keep_copied(item, text)
        elif copied["stash_mode"] and stack is not None:
            set_stash(item["name"], stack, item["class"])
        elif loot_again(text, copied["vendor_mode"]) is None:
            new_drop(text, copied["vendor_mode"])
        name = read_char().get("name") or C.dir.name
    finally:
        ASKED.other = None
    translation.report(f"{item['name']} → {name}")
    set_notification("language", item["name"], f"Saved for {name}, the character you had when you copied it.")


def one_more_from_gear(gem: dict, copied: dict | None) -> bool:
    """Whether what the character wears and has allocated gives the gem exactly one level."""
    if copied and copied["paths"].dir != C.dir:
        return False
    equip, info = read_gear()[0], gem_data(gem["text"])
    return any(gem_level_bonus(info, level_bonuses(equip, n) + level_passives(equip, n)) == 1 for n in poeitem.WEAPON_SETS)


def take_foreign(code: str, text: str, copied: dict | None = None) -> None:
    """Translates a copied item and saves it. If the dictionary is still missing, the items wait until it is loaded. copied: from copied_now()"""
    if not game_language.stored(code):
        title = f"Language of the game: {game_language.LANGUAGES[code]['name']}"
        if code in game_language.CHECKED:
            set_notification("language", title, "The app loads its texts once. Your items will be there in a moment.")
        else:
            set_notification("language", title, "The app loads its texts once. This language has not been checked with real items yet, please compare the first ones with the game.")
    try:
        found = game_language.read(text, code, no_downloads if OFFLINE else game_language._fetch)
        gamedata.areas(load=not OFFLINE)
    except RuntimeError as e:
        translation.report(str(e))
        set_notification("language", "Item not saved", "The texts of your game could not be loaded. Check the connection and copy the item again.")
        return
    set_language_of_game(code)
    item = poeitem.parse(found["text"])
    if not item:
        return
    if plus_one := game_language.unclear_level(found["text"]) and not one_more_from_gear(item, copied):
        found["text"] = game_language.from_corruption(found["text"])
        item = poeitem.parse(found["text"])
    if copied and (copied["paths"].dir != C.dir or STATUS.get("waiting_for")):  # the modes are off by now
        return take_for_another(item, found["text"], copied)
    take_item(item, found["text"])
    if found["unknown"]:
        translation.report(f"{item['name']}: not in the dictionary: {' | '.join(found['unknown'])[:300]}")
        set_notification("language", item["name"], f"Lines the app does not know yet: {len(found['unknown'])}. They are marked on the card and missing from the comparison.")
    elif found.get("either"):
        translation.report(f"{item['name']}: one name for {' | '.join(found['either'])}")
        set_notification("language", item["name"], f"One name in your game stands for: {', '.join(found['either'])}. The app cannot tell which one this is and took the first.")
    elif plus_one:
        translation.report(f"{item['name']}: +1 level, from the corruption or from the gear")
        set_notification("language", item["name"], "The +1 to its level can be from the corruption or from your gear. The app counts it for the corruption.")


def foreign_loop() -> None:
    while True:
        try:
            take_foreign(*FOREIGN.get())
        except Exception as e:  # noqa: BLE001 - one item must never stop the others
            translation.report(f"ERROR while translating: {e}")
            set_notification("language", "Item not saved", "It could not be translated.")
        finally:
            STATUS["translating"] = max(0, STATUS["translating"] - 1)


CARD: dict = {"id": 0, "content": None}  # the card on top of the game after copying, see item_card.py


ANSWERED: dict = {"id": 0, "title": "", "text": "", "card": False}  # the last answer of the AI, for the message on top of the game
_ITEM_VERDICT = re.compile(r"(?m)^#{2,4} +(.+?) *\n+(?!#)\**([^*\n]+?)\** *$")


def answer_text(answer: str, verdicts: list | None = None) -> str:
    """The most important things of an answer in one or two lines: the verdicts, otherwise how it begins.

    The verdicts are already in the language of the app."""
    by_verdict, d = {}, dictionary()
    for name, word in [(n, v) for n, v in verdicts or () if v] or _ITEM_VERDICT.findall(answer):
        v = translation.canonical(word.strip(" .:。："))
        if v in (*translation.VERDICTS, *translation.VERDICTS_WAYSTONE):
            by_verdict.setdefault(v, []).append(d.shown(name.strip("*_` ")) if d else name.strip("*_` "))
    parts = [translation.ls(f"{v}: {', '.join(by_verdict[v])}") for v in (*translation.VERDICTS, *translation.VERDICTS_WAYSTONE) if v in by_verdict]
    if parts:
        return " · ".join(parts)[:260]
    plain = re.sub(r"[*_`#>]|^\s*[-\d.]+\s+", "", answer, flags=re.M)
    return re.sub(r"\s+", " ", plain).strip()[:160]


def answered(r: dict, card: bool = False) -> dict:
    """The overlay looks for a new id. card: the verdict is on the card as well."""
    ANSWERED.update(id=ANSWERED["id"] + 1, title="The AI has answered", text=answer_text(r.get("answer") or "", r.get("verdicts")), card=card)
    return r


def show_card(item: dict, target: str = "", compared: bool = True, vendor: bool = False, answer: str = "") -> None:
    """Makes the card for the overlay. It never gets in the way of saving an item."""
    try:
        CARD.update(content=card_content(item, target, compared, vendor, answer), id=CARD["id"] + 1)
    except Exception as e:  # noqa: BLE001 - only a display
        translation.report(f"Card on top of the game: {e}")


def card_content(item: dict, target: str = "", compared: bool = True, vendor: bool = False, answer: str = "") -> dict:
    d, market, z = dictionary(), market_info(item), state()
    waystone = endgame.waystone_check(item, focus()) if compared and endgame.is_waystone(item) else None
    v = poeitem.compare(item, z["equip"], z["char"], vendor or bool(market)) if compared and not waystone else None
    tag = f"Market · {market['display']}" if market else "Vendor item" if vendor else ""
    shown = item_card.content(item, v, z["calculated"]["act"], focus=focus(), tag=tag, target=target, waystone=waystone)
    if market and market["affordable"] is False:
        shown["notes"] = [f"You have {market['has']:g} {market['name']}, that is not enough.", *shown["notes"]]
    if answer:
        shown.update(ai=answer, verdict=ai_verdict(item["name"]))
    if d:
        shown["target"] = shown_target(shown["target"], d)
        for x in (shown, *shown["variants"]):
            x.update({k: d.shown(x[k]) for k in ("name", "base", "class", "old_name") if x.get(k)})
            x.update({k: [d.compared(t) for t in x[k]] for k in ("infos", "warnings") if x.get(k)})
        if market and market["name"]:
            shown["tag"] = shown["tag"].replace(market["name"], d.shown(market["name"]))
        shown["notes"] = [re.sub(rf"^{re.escape(item['class'])}(?=:)", lambda m: d.shown(m[0]), t) for t in shown["notes"]]  # “Bows: not a weapon for your build …”
        for level in ("red", "yellow") if waystone else ():
            shown["waystone"][level] = [d.local(t) for t in shown["waystone"][level]]
    return shown


COPY_AGAIN_S = 1.0


def same_text(text: str) -> str:
    return text.replace("\r\n", "\n").strip()


def take_from_loot(text: str) -> dict | None:
    """The same item was in the loot and now belongs somewhere else (gems, gear, stash, kept items): it moves instead of being there twice."""
    with LOCK:
        everything = read_drops()
        e = next((x for x in everything if x["text"] == same_text(text)), None)
        if e:
            put_in_archive([(drop_header(e), e["text"])])  # craft recognition still finds it there
            write_drops([x for x in everything if x["id"] != e["id"]])
    return e


def take_from_kept(item: dict, text: str) -> list[dict]:
    """The item is worn now, so it is not in the stash any more, also if something was crafted on it since. → the entries that are gone from the list"""
    items = read_kept()
    gone = [a for a in items if a["text"] == same_text(text) or same_piece(item, poeitem.parse(a["text"]))]
    if gone:
        write_kept([a for a in items if a not in gone])
    return gone


def loot_again(text: str, vendor_mode: bool | None = None) -> str | None:
    """Exactly this item is still in the loot: no second entry, only the vendor switch is applied. None if it is not there."""
    with LOCK:
        everything = read_drops()
        e = next((x for x in everything if x["text"] == same_text(text)), None)
        if not e:
            return None
        vendor = (STATUS["vendor_mode"] if vendor_mode is None else vendor_mode) and not poeitem.parse(e["text"]).get("price")
        if vendor == e["vendor"]:
            return "already in the loot"
        e["vendor"] = vendor
        write_drops(everything)
    return "Vendor" if vendor else "Drops"


def keep(text: str, reason: str, found: str = "", vendor: bool = False, id_: str | None = None) -> None:
    """Puts an item on the list of kept items. It is there only once: a new entry replaces the old one, and without a new reason the old one stays."""
    with LOCK:
        id_, items = id_ or hashlib.sha1(f"{now()}\n{text}".encode()).hexdigest()[:12], read_kept()
        reason = reason or next((a.get("reason") or "" for a in items if a["text"] == text), "")
        write_kept([a for a in items if a["id"] != id_ and a["text"] != text] + [{"id": id_, "time": now(), "found": found or now(), "text": text, "vendor": vendor, "reason": reason}])


def keep_copied(item: dict, text: str) -> str:
    """Keep mode: a copied item goes on the list. If it is there already and you have crafted on it, the entry is updated."""
    text = same_text(text)
    with LOCK, all_or_nothing(C.kept, C.drops, C.history, archive_file()):
        items = read_kept()
        if any(a["text"] == text for a in items):
            return "already kept"
        moved = take_from_loot(text)
        for a in items:
            if same_piece(item, poeitem.parse(a["text"])):
                a["text"] = text
                write_kept(items)
                add_to_history(f"{item['name']} updated (in the stash)")
                return "Kept, updated"
        keep(text, ai_advice(item["name"]), found=moved["time"] if moved else "")
        add_to_history(f"{item['name']} kept (in the stash)")
    return "Kept"


def logger_loop():
    """Waits for items copied in the game. The rules of Grinding Gear Games (pathofexile.com/developer/docs#policy) allow one look at the
    clipboard per key press. What you copy in another program is none of our business: without the game in front it is not read at all."""
    u, k = _clip_api()
    seq, last, last_at = u.GetClipboardSequenceNumber(), None, 0.0
    STATUS["logger"] = True
    while True:
        time.sleep(0.15)
        n = u.GetClipboardSequenceNumber()
        if n == seq:
            continue
        if not foreground()["game"]:
            seq = n
            continue
        time.sleep(0.06)
        text = clip_text(u, k)
        if text is None:
            continue  # in use, try again in the next round
        seq = n
        # Windows can report one copy several times. Later the same item counts again, for example because you have switched on a mode
        if not text or text == last and time.time() - last_at < COPY_AGAIN_S:
            continue
        last, last_at = text, time.time()
        try:
            if game_language.code_of(text) and comes_later("item", text):
                beep()
            else:
                take_copied(text)
        except Exception as e:  # noqa: BLE001 - one item must never stop the logger
            translation.report(f"ERROR while saving: {e}")


def take_copied(text: str) -> None:
    code = game_language.code_of(text)
    if code == "en":
        set_language_of_game("en")
        take_item(poeitem.parse(text), text)
    elif code:
        STATUS["translating"] += 1
        FOREIGN.put((code, text, copied_now()))
    elif game_language.is_unknown_language(text):
        translation.report(f"Unknown language of the game: {text.strip().splitlines()[0][:80]}")
        set_notification("language", "Item not saved", "The app cannot read the language of your game yet. These work: English, "
                         f"{', '.join(x['name'] for x in game_language.LANGUAGES.values())}.")


def modes_off() -> None:
    with contextlib.suppress(OSError):  # only a line in the history
        gem_mode(False)
    for k in MODES:
        STATUS[k] = False
    gear_mode(False)


def gem_mode(on: bool) -> None:
    """Copied gems go to the skills. When it ends, the history says which ones, so this comes before another character."""
    recorded = STATUS["gem_mode"] and STATUS.get("gem_session")
    STATUS["gem_mode"], STATUS["gem_target"], STATUS["gem_session"] = on, None, []
    if recorded:
        add_to_history("Skills recorded: " + ", ".join(recorded[:12]))


def gear_mode(on: bool, setup: bool = False, weapon_set: int = 1) -> None:
    """Copied items go straight to the gear, in the setup and with the button in the Character tab. There you choose the weapon set, the setup fills one after the other."""
    STATUS["gear_mode"], STATUS["_gear_done"], STATUS["_gear_setup"] = on, [], setup
    STATUS["gear_set"] = weapon_set if weapon_set in poeitem.WEAPON_SETS else 1
    if on:
        STATUS["stash_mode"] = STATUS["keep_mode"] = STATUS["vendor_mode"] = False
        gem_mode(False)
    else:
        STATUS.pop("gear_last", None)
        STATUS.pop("_gear_before", None)


def wear_copied(item: dict, text: str) -> str:
    """Puts a copied item into its slot. What was there goes to the archive. Returns what is shown for it."""
    with LOCK, all_or_nothing(C.gear, C.kept, C.drops, C.history, archive_file()):
        slot = setup_slot(item)
        return _wear_copied(item, text, slot) if slot else "already recorded"


def _wear_copied(item: dict, text: str, slot: str) -> str:
    equip, raw = read_gear()
    there, text = equip.get(slot), text.replace("\r\n", "\n")
    copied = text
    if slot in poeitem.SET_SLOTS and same_text(raw.get(slot[:-1]) or "") == same_text(text):  # one weapon in both sets
        if raw.get(slot) == poeitem.SAME:
            return "already recorded"
        text = poeitem.SAME
    before = {s: raw.get(s) or "" for s in poeitem.WORN_SLOTS}
    # The same item: its text says more, or something was crafted on it. With two that fit nobody knows, so it counts as another one and the message offers the other slot
    off = put_on(slot, text, pob_code.alike(item, there) or [s for s in poeitem.WORN_SLOTS if raw.get(s) != poeitem.SAME and same_piece(item, equip.get(s))] == [slot])
    after = read_gear()[1]
    headers = [(f"{now()} · {translation.ls(f'taken off ({poeitem.SLOT_LABEL[s]})')}", t) for s, t in off]
    put_in_archive(headers)
    take_from_loot(copied)
    kept = take_from_kept(item, copied)
    label, old = poeitem.SLOT_LABEL.get(slot, slot), there["name"] if off and there else None
    add_to_history(f"{item['name']} recorded as {label}." if not old else f"{item['name']} recorded as {label}, {old} taken off.")
    STATUS.setdefault("_gear_done", []).append(slot)
    # With two rings or several charms the app cannot know which one is gone. So it says what it has done, and it can be the other one
    similar = [s for s in (weapon_slots(item, equip) if slot.startswith(("weapon", "offhand")) else [s for s in (*poeitem.ring_slots(), *poeitem.CHARM_SLOTS) if s[:4] == slot[:4] and equip.get(s)]) if s != slot] if old else []
    STATUS["gear_last"] = {"slot": slot, "label": label, "name": item["name"], "old": old, "others": [{"slot": s, "label": poeitem.SLOT_LABEL[s], "name": (equip.get(s) or {}).get("name")} for s in similar]}
    STATUS["_gear_before"] = {"before": {s: t for s, t in before.items() if (after.get(s) or "") != t}, "after": {s: after.get(s) or "" for s, t in before.items() if (after.get(s) or "") != t},
                              "archive": [archive_file().name, headers], "text": copied, "kept": kept}
    return f"Gear: {label} (instead of {old})" if old else f"Gear: {label}"


def undo_gear(other: str | None = None) -> None:
    """Puts back what the last copied item has replaced. other: the slot it belongs to instead."""
    with LOCK:
        b, last = STATUS.get("_gear_before"), STATUS.get("gear_last")
        raw = read_gear()[1]
        if not b or any((raw.get(s) or "").strip() != t.strip() for s, t in b["after"].items()):
            raise RuntimeError("There is nothing to undo.")
        if other and other not in [x["slot"] for x in last["others"]]:
            raise RuntimeError("Unknown slot.\x04setup")
        archive = C.archive / Path(b["archive"][0]).name
        with all_or_nothing(C.gear, C.kept, C.drops, C.history, archive_file(), archive):
            set_slots(b["before"])
            remove_from_archive(archive, b["archive"][1])
            if b["kept"]:
                write_kept(read_kept() + b["kept"])
            if other:
                _wear_copied(poeitem.parse(b["text"]), b["text"], other)
            else:
                add_to_history(f"{last['name']} is not worn after all.")
        STATUS["_gear_done"] = [s for s in STATUS.get("_gear_done", []) if s != last["slot"]]
        if STATUS.get("_gear_before") is b:  # in the other slot there is something new to undo
            STATUS.pop("gear_last", None)
            STATUS.pop("_gear_before", None)


def take_item(item: dict, text: str) -> None:
    """Saves a copied item. Where it belongs depends on the mode that is switched on. What else changes with it comes last, the item is saved then."""
    before = STATUS["last"]
    try:
        # Gem mode: a skill gem starts a group, the supports that follow belong to it
        if STATUS["gem_mode"] and gem_kind(item):
            target = record_gem(item, text)
            STATUS["last"] = {"time": now(), "name": item["name"], "target": target}
            show_card(item, target, compared=False)
            translation.report(f"Gem: {item['name']} → {target}")
            beep(high=not target.startswith("not assigned"))
            if not target.startswith("not assigned"):
                take_from_loot(text)
        # Gear mode: equipped items go straight to the right slot. An item with a price is an offer, nobody wears it
        elif STATUS.get("gear_mode") and poeitem.slot_type(item["class"]) != "other" and not item.get("price"):
            target = wear_copied(item, text)
            STATUS["last"] = {"time": now(), "name": item["name"], "target": target}
            show_card(item, target, compared=False)
            translation.report(f"Gear: {item['name']} → {target}")
            beep(high=target != "already recorded")
        # Keep mode: items that are in the stash for later. Stackable things are stock, they do not belong here
        elif STATUS["keep_mode"] and poeitem.stack_amount(item) is None:
            target = keep_copied(item, text)
            STATUS["last"] = {"time": now(), "name": item["name"], "target": target}
            show_card(item, target)
            translation.report(f"Keep: {item['name']} → {target}")
            beep(high=target != "already kept")
        # Stash mode: everything stackable (currency, omens, splinters, catalysts, fragments …) counts as stock
        elif STATUS["stash_mode"] and poeitem.stack_amount(item) is not None:
            set_stash(item["name"], poeitem.stack_amount(item), item["class"])
            STATUS["last"] = {"time": now(), "name": item["name"], "target": "Stash"}
            show_card(item, f"Stash: {poeitem.stack_amount(item)}", compared=False)
            translation.report(f"Stash: {item['name']} = {poeitem.stack_amount(item)}")
            beep(high=True)
            take_from_loot(text)
        elif (known := loot_again(text)) is not None:
            STATUS["last"] = {"time": now(), "name": item["name"], "target": known}
            show_card(item, vendor=STATUS["vendor_mode"])
            translation.report(f"Loot: {item['name']} → {known}")
            beep(high=known != "already in the loot")
        else:
            vendor = new_drop(text)
            try:
                if gamedata.remember_conflict(item) and (d := dictionary()) and not OFFLINE:  # what these modifiers are called in the game, for the report in the settings
                    threading.Thread(target=game_language.load_type, args=(d, gamedata.page_for(item)), kwargs={"names": True}, daemon=True).start()
            except (OSError, KeyError, ValueError) as e:  # must never get in the way of saving the item
                translation.report(f"Check against the game data skipped: {e}")
            STATUS["last"] = {"time": now(), "name": item["name"], "target": "Market" if item.get("price") else "Vendor" if vendor else "Drops"}
            if endgame.is_waystone(item):
                w = endgame.waystone_check(item, focus())
                set_notification("waystone", f"Waystone{' Tier ' + str(w['tier']) if w['tier'] else ''}: "
                                 + {"dangerous": "danger!", "caution": "be careful", "ok": "ok"}[w["verdict"]], endgame.waystone_short(w))
            show_card(item, vendor=vendor)
            translation.report(f"saved: {item['name']}{' (vendor item)' if vendor else ''}")
            beep()
            if not endgame.is_waystone(item):
                map_death_or_item("item", item["name"])
    except Exception as e:  # noqa: BLE001 - one item must never stop the logger
        translation.report(f"ERROR while saving: {e}")
        if isinstance(e, OSError) and STATUS["last"] is before:  # the disk is full, or another program holds the file
            set_notification("language", "Item not saved", trouble.text(e))


# --- Images (images.py downloads and remembers them) ----------------------------------------------

WIKI_UA = images.UA


def portrait_names() -> list[str]:
    """Portrait of the ascendancy, otherwise of the class."""
    cl, asc = class_parts(read_char())
    return [f"{n}|portrait" for n in (asc, cl) if n]


def images_own() -> list[str]:
    """Images that are visible in this profile right away: portrait, items, skills, supports, stash."""
    out = portrait_names()
    for it in [it for _, it in own_items()] + [poeitem.parse(d["text"]) for d in read_drops()]:
        out += it["icon_names"][:1] if it else []
    equip, sk = read_gear()[0], read_skills()
    out += [g["name"] + "|skill" for g in sk["skills"]]
    for g in gem_groups(sk):
        out += [(poeitem.parse(s.get("text") or "") or {}).get("name") or "" for s in g.get("supports", [])]
    out += [n + "|skill" for n in item_skills(equip)]
    out += [n for n, v in read_stash()["items"].items() if v.get("amount")]
    for e in gamedata.supports().values():
        out += [n for _, names in e["tiers"] for n in names]
    return [n for n in out if n]


def images_all() -> list[str]:
    """Order = importance: your own things, portraits for the setup, quests, then the whole stash."""
    portraits = [f"{n}|portrait" for k in class_list() for n in (k["name"], *k["ascendancies"])]
    stash: list[str] = []

    def run(x) -> None:
        if isinstance(x, dict):
            if isinstance(x.get("item"), str) and x["item"]:
                stash.append(x["item"])
            for v in x.values():
                run(v)
        elif isinstance(x, list):
            for v in x:
                run(v)
    run(read_json(STATIC / "layout" / "stash.json", {}))
    with as_character(example_character()):
        example = images_own()
    return images_own() + example + portraits + [n for _, n in campaign.QUEST_IMAGES] + [campaign.BOOK] + stash


def load_images() -> None:
    """In the background: create the catalog if it is missing, then download all missing images."""
    def show(i: int, n: int) -> None:
        STATUS["images"] = {"running": True}
        LOADING.step("images", i, n)
    failed = False
    try:
        if not images.catalog()["items"]:
            for f in images.load_catalog(lambda i, n: LOADING.step("images", text=f"Page {i} of {n}")):
                translation.report(f"Image index, page skipped: {f}")
        e = images.preload(images_all(), show)
        failed = bool(e["total"]) and e["errors"] == e["total"]
        if e["total"]:
            translation.report(f"Images: {e['loaded']} loaded, {e['missing']} without an image, {e['errors']} to retry later")
    except Exception as e:  # noqa: BLE001 - images are a bonus, they are loaded on display anyway
        failed = True
        translation.report(f"Images not preloaded: {e}")
    finally:
        STATUS["images"] = {"running": False}
        LOADING.done("images", failed)


# --- Patch notes: version pages of poe2db (with all hotfixes) and the folder "patchnotes" ----------

PATCH_DIR = APP_DIR.parent / "patchnotes"
PATCH_WORDS_GENERAL = (r"rune|essence|desecrat|bone|sanguar|crimson|forgemark|reforg|flux|omen|\borb\b|charm|flask|resist|"
                       r"exposure|critical|spirit|quality|artificer|jeweller|campaign|\bact\b")


def skills_with_supports() -> dict[str, list[str]]:
    """Your skills, also those of the weapon and the other items, with their supports."""
    out: dict[str, list[str]] = {}
    for g in gem_groups(read_skills()):
        if g.get("name"):
            out.setdefault(g["name"], []).extend(x["name"] for x in g.get("supports", []) if x.get("name"))
    return out


def patch_words() -> re.Pattern:
    """Filter for very long patch notes: general terms plus the class, weapons and keywords of the build, your skills and supports."""
    char = read_char()
    b = char.get("build") or {}
    own = list(b.get("keywords", [])) + list(char.get("relevant_weapons", []))
    cl, asc = tree.find_class(char.get("class", "")) if tree.there() else (None, None)
    own += [x["name"] for x in (cl, asc) if x]
    own += [re.sub(r" [IVX]+$", "", n) for skill, supports in skills_with_supports().items() for n in (skill, *supports)]
    return re.compile("|".join([PATCH_WORDS_GENERAL] + [re.escape(w.lower()) for w in own if str(w).strip()]), re.I)


def build_name() -> str:
    char = read_char()
    n = (char.get("build") or {}).get("name")
    if n:
        return n
    m = re.search(r"\((.+)\)\s*$", char.get("class", ""))
    return m.group(1) if m else (char.get("class") or "not set up yet")


def patch_evaluated(info: dict) -> tuple[str, int] | None:
    """Newest version and hotfix the AI has evaluated: from the last check, the status text and the names of the files."""
    known = [gamedata.parse_patch(t) for t in (info.get("status"), info.get("status_text"), *(Path(f).stem for f in info.get("evaluated_files", [])))]
    known = [p for p in known if p] + ([(info["status"], info["hotfix"])] if info.get("status") and info.get("hotfix") else [])
    return max(known, key=gamedata.patch_order, default=None)


def check_patch() -> None:
    """Asks poe2db for newer versions and for new hotfixes of the evaluated one, or for the newest version if none has been evaluated yet.
    A version can have its notes there before the game has it, see patches_live()."""
    done = patch_evaluated(read_json(C.patch_json, {}) if C else {})
    LOADING.step("patch")
    try:
        versions, live = gamedata.patch_versions(gamedata.fetch("")), {}
        older = [v for v in versions if gamedata.patch_order((v, 0)) < gamedata.patch_order((done[0], 0))] if done else versions[:-1]

        def look(v: str) -> tuple[str, int]:
            time.sleep(gamedata.PAUSE_S)
            text = gamedata.fetch(gamedata.patch_page(v))
            if not (parts := gamedata.patch_parts(text, v)):
                raise LookupError
            live[v] = gamedata.goes_live(text)
            return v, max(h for h, _ in parts)
        if not versions:
            raise LookupError
        found = [look(v) for v in versions[len(older):] or ([done[0]] if done else [])]
        while older and all(at > time.time() for at in live.values()):  # it was evaluated before the game has it
            found.insert(0, look(older.pop()))
        STATUS["patch_web"] = {"found": found, "live": live, "time": now()}
        STATUS.pop("patch_error", None)
    except Exception as e:  # noqa: BLE001
        translation.report(f"poe2db.tw not reachable: {str(e) or type(e).__name__}")
        STATUS["patch_error"] = game_language.no_page("poe2db.tw") if isinstance(e, LookupError) and not e.args else trouble.text(e, "poe2db.tw")
        LOADING.done("patch", failed=True)


def patches_live() -> list[tuple[str, int]]:
    """The versions on poe2db the game has by now, oldest first: [(version, hotfix)]"""
    w = STATUS.get("patch_web") or {}
    return [(v, h) for v, h in w.get("found", []) if w.get("live", {}).get(v, 0) <= time.time()]


def patch_status() -> dict:
    info = read_json(C.patch_json, {})
    new = []
    if PATCH_DIR.exists() and not is_example():
        new += [{"source": "file", "name": f.name} for f in sorted(PATCH_DIR.iterdir())
                if f.suffix.lower() in (".md", ".txt") and f.name not in info.get("evaluated_files", [])]
    w, done, found = STATUS.get("patch_web") or {}, patch_evaluated(info), patches_live()
    coming = next(((v, h) for v, h in w.get("found", []) if (v, h) not in found), None)
    if is_example():  # it knows every patch, or it would have a long list of what is new
        done = found[-1] if found else None
    if done:
        new += [{"source": "web", "name": gamedata.patch_name(v, h, done[1] if v == done[0] else 0), "version": v, "hotfix": h, "after": done[1] if v == done[0] else None}
                for v, h in found if gamedata.patch_order((v, h)) > gamedata.patch_order(done)]
    elif found and not is_example():  # nothing has been evaluated so far: only the version the game has, not every one before it
        v, h = found[-1]
        new.append({"source": "web", "name": gamedata.patch_name(v, h), "version": v, "hotfix": h, "after": None})
    return {"status": gamedata.patch_name(*done) if done else None, "latest": gamedata.patch_name(*found[-1]) if found else None, "new": new,
            "coming": {"name": gamedata.patch_name(*coming), "time": f"{datetime.fromtimestamp(w['live'][coming[0]]):{_TIME_FORMAT}}"} if coming else None, "checked": w.get("time"), "error": STATUS.get("patch_error")}


def patch_notes(n: dict) -> str:
    """Text of new patch notes. Of a version that has been evaluated before only the new hotfixes."""
    if n["source"] == "file":
        return read(PATCH_DIR / n["name"])
    parts = gamedata.patch_parts(gamedata.fetch(gamedata.patch_page(n["version"])), n["version"])
    return "\n\n".join(text for h, text in parts if n["after"] is None or h > n["after"])


def system_patch() -> str:
    return (f"You maintain the file patch-status.md for a Path of Exile 2 player (build: {build_name()}). "
            f"Answer only with the complete new content of the file in Markdown, starting with '# {translation.word('Patch status')}', without an introduction.")


@ai_at_work()
def evaluate_patch() -> dict:
    check_patch()
    st = patch_status()
    if not st["new"]:
        raise RuntimeError(st["error"] or "No new patch notes found.")
    texts, words, w = [], patch_words(), translation.word
    for n in st["new"]:
        t = patch_notes(n)
        if len(t) > 40000:
            t = "(only lines that concern the build or crafting)\n" + "\n".join(
                z for z in t.splitlines() if z.startswith("#") or words.search(z))
        texts.append(f"## Source: {n['name']}{' (only consider the new hotfixes)' if n.get('after') is not None else ''}\n{t[:60000]}")
    instruction = (
        "# Task\nUpdate patch-status.md with the new patch notes. Rules:\n"
        f"- First line after the heading: **{w('Status')}: <latest version including the hotfix>** and one sentence about what was evaluated.\n"
        f"- Keep the sections: '{w('For the build')} ({build_name()})', 'Items & Crafting', '{w('Other')}'.\n"
        f"- Changes of the skills and supports of the player belong into the section '{w('For the build')}'.\n"
        "- Every change with its version in brackets. Nerfs that weaken or break the build with ⚠ at the start of the line.\n"
        "- Correct or remove outdated entries. Do not make anything up, only what is in the notes.\n"
        f"- At most about 70 lines, {translation.name()}, concise. Translate earlier entries and headings in other languages."
    )
    gems = "\n".join(f"- {skill}{': ' + ', '.join(dict.fromkeys(supports)) if supports else ''}" for skill, supports in skills_with_supports().items())
    prompt = (f"# Patch status so far\n{read(C.patch_md)}\n\n# Build and rules\n{knowledge_for_ai()}\n\n"
              f"# Skills of the player: their supports\n{gems or 'not recorded yet'}\n\n"
              f"# New patch notes\n" + "\n\n".join(texts) + "\n\n" + instruction)
    r = ask_ai(prompt, system=system_patch(), timeout=600)
    new_md = r["answer"].strip()
    if new_md.startswith("```"):
        new_md = re.sub(r"^```\w*\n|\n```$", "", new_md).strip()
    if not new_md.startswith(tuple(f"# {x}" for x in translation.in_all_languages("Patch status"))):
        raise RuntimeError("Unexpected answer from the AI: " + new_md[:200])
    with storing(new_md), LOCK, all_or_nothing(C.patch_md, C.patch_json):
        if translation.exists(C.patch_md):
            C.archive.mkdir(exist_ok=True)
            shutil.copy2(C.patch_md, C.archive / f"patch-status_{datetime.now():%Y%m%d_%H%M}.md")
        write(C.patch_md, new_md + "\n")
        info = read_json(C.patch_json, {})
        info.setdefault("evaluated_files", [])
        info["evaluated_files"] += [n["name"] for n in st["new"] if n["source"] == "file"]
        for n in st["new"]:
            if n["source"] == "web":
                info["status"], info["hotfix"] = n["version"], n["hotfix"]
        done = patch_evaluated({**info, "status_text": None})
        info["status_text"] = gamedata.patch_name(*done) if done else info.get("status_text")
        write_json(C.patch_json, info)
    with contextlib.suppress(OSError):  # only a line in the history
        add_to_history("Patch notes evaluated: " + ", ".join(n["name"] for n in st["new"]) + f". New status: {info['status_text']}")
    return {"ok": True, "status": info["status_text"], "duration_ms": r.get("duration_ms")}


# --- Game data (poe2db): check regularly, report changes ------------------------------------------

OFFLINE = False  # --offline: no automatic downloads

def patch_key() -> str:
    """How to recognise a new patch. Hotfixes do not count: they hardly ever change items, and all pages would be loaded again."""
    found = patches_live()
    return found[-1][0] if found else gamedata.status().get("patch") or ""


def own_items() -> list[tuple[str, dict]]:
    """Equipped and kept items with their place."""
    equip, raw = read_gear()
    out = [(poeitem.SLOT_LABEL.get(s, s), it) for s, it in equip.items() if it and raw.get(s) != poeitem.SAME]
    return out + [("kept", it) for it in (poeitem.parse(a["text"]) for a in read_kept()) if it]


def own_skills() -> list[str]:
    return [s["name"] for s in read_skills()["skills"]] if translation.exists(C.skills) else []


def load_missing_supports(names: list[str] | None = None) -> threading.Thread | None:
    """Newly recorded skills, or these: download the recommended supports and the weapon in the background (at most one attempt per hour and skill)."""
    tried = STATUS.setdefault("_supports_tried", {})
    missing = [n for n in gamedata.supports_missing(own_skills() if names is None else names) if time.time() - tried.get(n, 0) > 3600]
    if OFFLINE or not missing:
        return None
    tried.update(dict.fromkeys(missing, time.time()))

    def run() -> None:
        try:
            gamedata.load_supports(missing)
        except Exception as e:  # noqa: BLE001 - it also works without recommendations
            translation.report(f"Recommended supports not loaded: {e}")
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread


def complete_gear() -> None:
    """Items from an export code get the names and tiers of their modifiers, also if the game data were not there yet when they were read."""
    with LOCK:
        raw = read_gear()[1]
        new = {s: n for s in poeitem.WORN_SLOTS if (t := raw.get(s)) and t != poeitem.SAME and (n := gamedata.with_tiers(t)) != t}
        if not new:
            return
        set_slots(new)
        last = read_json(C.before_code, {})  # still the items of the last import for “Undo”
        gear = (last.get("after") or {}).get("gear") or {}
        if changed := {s: n.strip() for s, n in new.items() if gear.get(s) == raw[s].strip()}:
            gear.update(changed)
            write_json(C.before_code, last)


def load_game_data(reason: str) -> None:
    """Loads and checks the data. Changes to your own items also show up in the overlay."""
    facts = 5  # the rest after the pages counts like this many

    def progress(i: int, n: int) -> None:
        STATUS["game_data"] = {"running": True, "text": f"Page {i} of {n}"}
        LOADING.step("game_data", i, n + facts)

    if reason == "by hand":
        LOADING.plan("game_data")
    LOADING.step("game_data")
    STATUS["game_data"] = {"running": True, "text": "starting"}
    before = gamedata.status()
    try:
        sample = [it for _, it in own_items()] + [it for it in (poeitem.parse(a["text"]) for a in archived_drops()) if it]
        found = []

        def source(page: str) -> str:  # the same pages also name the images of bases and uniques
            text = gamedata.fetch(page)
            found.append(images.evaluate_page(text))
            return text

        b = gamedata.update(patch_key(), sample, progress, source)
        images.add_to_catalog(found)
        complete_gear()
        if not b["first_time"]:
            images.load_catalog()
        own = gamedata.affected(b["changes"], own_items())
        gamedata.set_status(affected=own if b["changes"] else gamedata.status().get("affected", []))
        if (d := dictionary()) and not OFFLINE:  # what these modifiers are called in the game
            for page in dict.fromkeys(x["page"] for x in [*own, *(before.get("conflicts") or [])]):
                game_language.load_type(d, page, names=True)
        if own:
            set_notification("game_data", "Game data changed", "1 mod on your items has a new value. Details in the settings." if len(own) == 1 else f"{len(own)} mods on your items have new values. Details in the settings.")
        STATUS["game_data"] = {"running": True, "text": "fixed lists and skills"}
        LOADING.step("game_data", b["pages"], b["pages"] + facts, "fixed lists and skills")
        check_facts()
        gamedata.load_supports(own_skills())
        translation.report(f"Game data checked ({reason}): {b['pages']} pages, {b['amount']} changes, sample {b['sample'][0]}/{b['sample'][1]}")
        STATUS["game_data"] = {"running": False}
        LOADING.done("game_data")
    except Exception as e:  # noqa: BLE001 - the old data stays, next attempt in the loop
        STATUS["game_data"] = {"running": False, "error": trouble.text(e, "poe2db.tw")[:300]}
        LOADING.done("game_data", failed=True)
        translation.report(f"Game data not updated ({reason}): {e}")
        # Without a connection the settings say it. If poe2db has changed its pages, the player should know at once, but only once
        if gamedata.status().get("failed") and before.get("checked") and not before.get("failed") and not isinstance(e, OSError):
            set_notification("game_data", "Game data not up to date", "poe2db.tw could not be read. The app uses the last loaded data. Details in the settings.")


# Game knowledge that is fixed in the code is never changed silently, only checked against the sources and reported.


def _facts_page(name: str) -> str:
    time.sleep(gamedata.PAUSE_S)
    return gamedata.fetch(name)


def _without_article(place: str) -> str:
    return re.sub(r"^The ", "", place).strip().lower()


# Profiles from the time before December 2026 have the rewards in German. The first one that fits counts
_QUEST_WORDS = {"Life Recovery": "Life Recovery from Flasks", "Mana Recovery": "Mana Recovery from Flasks", "all Elemental": "all Elemental Resistances", "Ailment": "Elemental Ailment Threshold", "Armour also": "Armour also applies to Elemental Damage",
                "Deflection": "Deflection Rating", "Recharge": "Energy Shield Recharge", "Mana Reg": "Mana Regeneration Rate", "Armour, Evasion": "Armour, Evasion and Energy Shield",
                "Cold|Kälte": "Cold Resistance", "Fire|Feuer": "Fire Resistance", "Lightning|Blitz": "Lightning Resistance", "Chaos": "Chaos Resistance",
                "Spirit": "Spirit", "Life|Leben": "maximum Life", "Mana": "maximum Mana", "Charm": "Charm Slot", "Stun": "Stun Threshold",
                "Strength": "Strength", "Dexterity": "Dexterity", "Intelligence": "Intelligence"}


def _quests_to_check() -> list[dict]:
    """The quest list of this profile (it can contain entries from the guide), otherwise the template."""
    return read_char().get("quests") or campaign.REWARDS


def facts_quests() -> list[str]:
    """Rewards with a number (resistances, Spirit, Life …) against the quest list. It has no points of any kind, and the settings say so."""
    t = _facts_page("Quest")
    i = t.find('id="QuestChoicePassive"')
    entries = []  # (its name, where it is, every line of the reward)
    for s in t[i:t.find('class="tab-pane', i + 40)].split('<div class="col">')[1:]:
        name, place = re.search(r"<a\b[^>]*>([^<]+)</a>", s), gamedata.plain(" ".join(re.findall(r'class="text-secondary">(.*?)</div>', s, re.S)))
        entries.append((gamedata.plain(name[1]).lower() if name else "", place.lower(), [z for z in (gamedata.plain(x) for x in re.findall(r'class="implicitMod">(.*?)</div>', s, re.S)) if z]))
    if len(entries) < 15:
        raise RuntimeError("The quest list has a different structure now")
    out = []
    for q in _quests_to_check():
        there = [z for _, place, lines in entries if q.get("area") and _without_article(q["area"]) in place for z in lines]
        # The Goddess of Justice is in another area there, and the Boons of the Grand Expedition have none
        there = there or [z for name, _, lines in entries if name == re.sub(r"\s*\(.*", "", q["name"]).lower() for z in lines]
        for part in re.split(r" or | oder |, (?=[+\d]|Gain )", q.get("reward") or "") if there else ():  # what you can choose from, or everything you get
            m, word = re.search(r"\+?\s*(\d+)\s*%?", part), next((e for d, e in _QUEST_WORDS.items() if re.search(d, part)), None)
            fitting = [z for z in there if word and word.lower() in z.lower()]
            if m and word and not any(re.search(rf"(?<!\d){m[1]}(?!\d)", z) for z in fitting):
                out.append(f"{q['name']}: app “{part}”, according to the data you get {translation.OR.join(dict.fromkeys(fitting or there))} there")
    return out


def facts_places() -> list[str]:
    """Area names of the quests against the area lists of the acts."""
    levels = set()
    for act in range(1, 7):
        t = _facts_page(f"Act_{act}")
        for r in re.findall(r"<tr[^>]*>(.*?)</tr>", t, re.S):
            z = [gamedata.plain(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", r, re.S)]
            m = re.match(r"(\d+)\b", z[1]) if len(z) >= 2 else None  # there are symbols after the level
            if m and 0 < int(m.group(1)) <= 100:
                levels.add(_without_article(z[0]))
    if len(levels) < 60:
        raise RuntimeError(f"only {len(levels)} areas found, has the page structure changed?")
    return [f"{q['name']}: area “{q['area']}” does not exist according to the data" for q in _quests_to_check()
                  if q.get("area") and q.get("act", 9) <= 6 and not re.search(r"points|Punkte", q.get("reward") or "") and _without_article(q["area"]) not in levels]


def facts_waystones() -> list[str]:
    """Does every waystone rule still match a real mod? Reports new or changed mods since the last check."""
    t = _facts_page("Waystones")
    i = t.find('id="WaystonesMods"')
    def listed(part: str) -> list[str]:
        return sorted({re.sub(r"\((\d+(?:\.\d+)?)-\d+(?:\.\d+)?\)", r"\1", gamedata.plain(z[-1]))
                       for z in (re.findall(r"<td[^>]*>(.*?)</td>", r, re.S) for r in re.findall(r"<tr[^>]*>(.*?)</tr>", part, re.S))
                       if len(z) >= 3 and gamedata.plain(z[1]) in ("Prefix", "Suffix")})
    mods, d = listed(t[i:]), t.find('id="DesecratedWaystoneMods"')
    desecrated = listed(t[d:i]) if 0 <= d < i else []
    if len(mods) < 30 or len(desecrated) < 10:
        raise RuntimeError("The list of waystone mods has a different structure now")
    out = [f"Rule “{r[2]}” no longer matches any mod" for r in endgame.WAYSTONE_RULES if not any(re.search(r[0], m, re.I) for m in mods + desecrated)]
    out += [f"map modifier without a rating: {x}" for x in dict.fromkeys(x for m in mods + desecrated for x in m.split(" / ") if re.match(r"[A-Z\d+(-]", x) and endgame.unknown(x))][:10]
    old = gamedata.status().get("waystone_mods")
    gamedata.set_status(waystone_mods=mods)
    if old and (new := [m for m in mods if m not in old]):
        out += [f"new or changed waystone mod: {m}" for m in new[:10]]
    return out


def facts_bones() -> list[str]:
    """Limits of the desecration bones: highest item level for Gnawed, lowest mod level for Ancient."""
    out = []
    for page, pattern, expected in (("Gnawed_Rib", r"Maximum Item Level\s*:\s*(\d+)", gamedata.GNAWED_UP_TO),
                                    ("Ancient_Rib", r"Minimum Modifier Level\s*:\s*(\d+)", gamedata.ANCIENT_FROM)):
        t = gamedata.plain(_facts_page(page))
        if "Desecrates a Rare" not in t:
            raise RuntimeError(f"Page {page} has a different structure now")
        m = re.search(pattern, t)
        if not m or int(m.group(1)) != expected:
            out.append(f"{page.replace('_', ' ')}: app {expected}, according to the data {m.group(1) if m else 'no limit'}")
    return out


def facts_tree() -> list[str]:
    """GGG names the version in the text of the commit. Only some of them get a tag, 1.0.0c and 1.0.1 have none."""
    import urllib.request
    page = "poe2-skilltree-export"
    with network.urlopen(urllib.request.Request(f"https://api.github.com/repos/grindinggear/{page}/commits", headers=WIKI_UA), timeout=15) as r:
        found = [m[0] for x in json.loads(r.read()) if (m := re.match(r"\d+\.\d+\.\d+[a-z]?\b", x["commit"]["message"]))]
    if not found:
        raise RuntimeError(f"Page {page} has a different structure now")
    number = lambda v: gamedata.patch_order((v, 0))  # noqa: E731
    new = max(found, key=number)
    gamedata.set_status(tree_checked={"version": tree.VERSION, "time": now()})
    return [f"GGG has released version {new}, the app uses {tree.VERSION}"] if number(new) > number(tree.VERSION) else []


FACTS = [("Quest rewards", "poe2db.tw", facts_quests), ("Areas", "poe2db.tw", facts_places),
         ("Rules for waystones", "poe2db.tw", facts_waystones), ("Desecration bones", "poe2db.tw", facts_bones),
         ("Passive Tree", "GGG", facts_tree)]


def check_facts(*only: str) -> list[dict]:
    """[{"topic", "source", "ok": True/False/None, "points"}]; None = could not be checked. only: these topics, the others stay as they are."""
    found = {}
    for topic, source, f in FACTS:
        if only and topic not in only:
            continue
        try:
            points = f()
            found[topic] = {"topic": topic, "source": source, "ok": not points, "points": points[:20]}
        except Exception as e:  # noqa: BLE001 - one source must not hold up the others
            found[topic] = {"topic": topic, "source": source, "ok": None, "points": [f"could not be checked: {trouble.text(e, 'GitHub' if source == 'GGG' else source)[:200]}"]}
            translation.problem(e, topic)
    with gamedata.FILES:
        all_ = {**{f["topic"]: f for f in gamedata.status().get("facts") or []}, **found}
        out = [all_[topic] for topic, *_ in FACTS if topic in all_]
        gamedata.set_status(facts=out, **({} if only else {"facts_time": now()}))
    return out


def recheck_facts() -> None:
    """What could not be checked the last time, for example without a connection. It used to wait for the next game data, up to a week."""
    if not OFFLINE and (failed := [f["topic"] for f in gamedata.status().get("facts") or [] if f["ok"] is None]):
        check_facts(*failed)


def tree_version() -> dict:
    """Which passive tree is in use, and whether it is the newest one of GGG. "ok" is None as long as this has not been compared, "failed": it was tried."""
    s, version = gamedata.status(), tree.stored_version()
    checked = s.get("tree_checked") or {}
    fact = next((f for f in s.get("facts") or [] if f["topic"] == "Passive Tree"), None)
    failed = bool(fact) and fact["ok"] is None
    if checked.get("version") != version or version != tree.VERSION:
        fact = None
    return {"version": version, "wanted": tree.VERSION, "ok": fact and fact["ok"], "failed": failed, "points": fact["points"] if fact and fact["ok"] is False else [], "time": checked.get("time") if fact else None}


def game_data_short() -> dict:
    s = gamedata.status()
    known = {**(gamedata.data().get("pages") or {}), **(gamedata.data().get("bases") or {})}
    unread = {old: [p for p in s.get("unreadable") or {} if (p in known) == old] for old in (True, False)}
    marks = gamedata.marks(s)
    return {"checked": s.get("checked"), "failed": s.get("failed"), "old_pages": unread[True], "missing_pages": unread[False], "tree": tree_version(),
            "unchecked": [{"topic": f["topic"], "why": f["points"][0]} for f in s.get("facts") or [] if f["ok"] is None],
            "marks": len(marks), "warnings": sum(m not in (s.get("seen") or []) for m in marks), **(STATUS.get("game_data") or {"running": False})}


def load_tree() -> None:
    """The passive tree with the pictures of your class, also a newer one after an update of the app. Without a connection the old one stays in use."""
    if OFFLINE:
        return
    failed, show = False, lambda i, n: LOADING.step("tree", i, n)
    try:
        if not tree.there():
            tree.ensure(progress=show)  # it knows the classes
        tree.ensure((tree.find_class(read_char().get("class", ""))[0] or {}).get("name", "Druid"), show)
        tree_texts(load=True)
        s = gamedata.status()
        if s.get("facts") and (s.get("tree_checked") or {}).get("version") != tree.VERSION == tree.stored_version():  # an update of the app has brought this tree, the last comparison was about the old one
            check_facts("Passive Tree")
    except Exception as e:  # noqa: BLE001 - next attempt in the loop
        failed = True
        translation.report(f"Passive tree: {e}")
    finally:
        LOADING.done("tree", failed)


def load_skill_names() -> None:
    """At the start and once a week. Without them a search string can also find an item by the name of the skill it grants: “all l” of “+# to Level of all Lightning Spell Skills” is in “Ball Lightning”."""
    try:
        gamedata.names([])
    except RuntimeError as e:  # no connection, next attempt in the loop
        translation.report(str(e))


def check_loop() -> None:
    """Every 6 hours: missing images, new patch notes, then the game data if needed."""
    def game_data() -> None:
        if reason := gamedata.is_due(patch_key()):
            load_game_data(reason)
    while True:
        LOADING.plan("tree", "images", "patch", "game_data")
        for part, job in ((None, lambda: gamedata.monsters(load=True)),  # a small file a week, for armour and evasion in per cent
                          (None, load_skill_names), (None, lambda: gamedata.currencies(load=True)),
                          (None, complete_gear), ("tree", load_tree), (None, lambda: C is None or load_missing_supports()), ("patch", check_patch), ("game_data", game_data),
                          ("images", load_images),  # late, because the tour waits for the others and an image is also loaded when it is shown
                          (None, recheck_facts), (None, look_for_pob)):
            try:
                job()
            except Exception as e:  # noqa: BLE001 - for example another program has a file open: next time, and the others go on
                translation.problem(e, "check_loop")
            finally:
                LOADING.done(part)
        time.sleep(6 * 3600)


# --- AI ----------------------------------------------------------------------------------------

SYSTEM_CHECK = (
    "You are the Path of Exile 2 gear companion for exactly this character and work inside a local armory app. "
    "Answer in concise Markdown without an introduction. The app has already calculated totals, resistances per act and "
    "attribute requirements correctly: use these numbers, do not recalculate them. What counts is always the current state "
    "of the app (equipped gear, character, stash). The history is dated and describes the past. If something contradicts, the "
    "state of the app applies, without you pointing it out. If you are unsure about a game mechanic, say so instead of guessing.\n"
    "Fixed rules, always apply them in the same way (same state = same verdict):\n"
    "1. Numbers only from the app: “Comparison by the app”, character, resistances per act, requirements, flask and charm values, "
    "weapon DPS, “Other values”, waystone rating, “Mod tiers”, “Crafting with the stash”. Do not recalculate or "
    "estimate anything; if a number is missing, say so.\n"
    "2. **Equip**: better in the priorities of the build (knowledge) according to the app’s comparison and no WARNING from the app, "
    "or you say explicitly how the warning is resolved (e.g. resistance from a kept item).\n"
    "3. **Keep**: not better now, but foreseeably useful (level requirement, next act, good crafting base, "
    "replacement for a weak spot). **Craft**: can realistically be improved with currency from the stash, name the steps. "
    "**Discard**: everything else.\n"
    "4. If an earlier verdict of yours is given, stick to it as long as the app’s numbers have not changed. "
    "If you deviate from it, say in half a sentence what has changed.\n"
    "5. If you deviate from a rating by the app (e.g. waystone red/yellow), explain it briefly.\n"
    "6. If a new item takes the place of an equipped one and the player should put the old one into the stash for now (e.g. as a spare for "
    "resistances or requirements, or as a crafting base), write a separate line for it at the end: **Keep:** <name of the old item> (reason). "
    "Without this line the old item counts as no longer needed.\n"
    "7. Crafting: only recommend steps from “Crafting with the stash” of the item, and follow the crafting tips in the knowledge (what to save for later). Name the chance that a step helps, and "
    "for a step that can make the item worse this chance as well. The chances are estimates of the community from Early Access, nobody knows whether they are still right: write “about”, say once that they are estimates, "
    "and never estimate one yourself. If a step has no chance there, say that it is not known."
)


def settings_file() -> Path:
    return BASE / characters.SETTINGS  # applies to all profiles


ai.settings_file = settings_file
ai.words_of_game = lambda system, prompt: words_for_ai(system, prompt)


# --- Language of the interface ----------------------------------------------------------------------------------------
# The texts in the code are English, every other language is a file in static/languages/. The interface translates the texts of the
# server (static/language.js). In which language the AI writes and how the app reads that is up to translation.py.

_LANGUAGE: str | None = None
AUTOMATIC = "auto"  # as in the game. This is the default, a language you choose yourself counts more
language_list = translation.languages


def language_choice() -> str:
    """What is selected: “auto” or a language."""
    return ai._read().get("language") or AUTOMATIC


def language() -> str:
    """The language of the app. English if the app does not have the one of the game yet."""
    global _LANGUAGE
    if _LANGUAGE is None:
        code = language_of_game() if language_choice() == AUTOMATIC else language_choice()
        _LANGUAGE = code if code in [s["code"] for s in language_list()] else translation.DEFAULT
        translation.activate(_LANGUAGE)
        translation.answers_english(bool(ai._read().get("answers_english")))
    return _LANGUAGE


def set_language(code: str) -> None:
    global _LANGUAGE
    if code not in [AUTOMATIC] + [s["code"] for s in language_list()]:
        raise RuntimeError("Unknown language.")
    with ai._LOCK:
        ai._write({**ai._read(), "language": code})
    _LANGUAGE = None
    language()


def same_as_game() -> bool:
    """App and game in the same language: then the app uses the words of the game, for example “Bewegungsgeschwindigkeit” instead of “Movement Speed”."""
    if not knows_language_of_game():  # most people have both in the same language. Only for what is shown, nothing else goes by it
        return language() in game_language.LANGUAGES
    return language() == language_of_game() != translation.DEFAULT


def language_key() -> str:
    """Changes when the pages have to load their texts again."""
    return language() + ("+game" if same_as_game() else "")


def language_for_page() -> bytes:
    code, own = language(), translation.catalog(language())
    words = own.get("_same_as_game") or {} if same_as_game() else {}
    own = {**{k: v for k, v in own.items() if k != "_same_as_game"}, **{part: {**own.get(part, {}), **words.get(part, {})} for part in ("texts", "server")}}
    data = {"version": updates.VERSION, "code": code, "key": language_key(), "choice": language_choice(), "list": language_list(), "own": None if code == translation.DEFAULT else own,
            "german": None if code == "de" and not words else {k: v for k, v in translation.catalog("de").items() if k != "_same_as_game"}}  # for texts that the app stored until December 2026
    return json.dumps(data, ensure_ascii=False).replace("</", "<\\/").encode("utf-8")


_SHORT = threading.local()  # what context() left out for small models


def ask_ai(prompt: str, system: str = SYSTEM_CHECK, image: Path | None = None, timeout: int = 300, json_answer: bool = False) -> dict:
    """A question to the selected AI (provider and model: Settings → AI)."""
    with ai_at_work():
        r = ai.ask(prompt, system, C.dir, image, timeout, json_answer)
    r["shortened"], _SHORT.left_out = getattr(_SHORT, "left_out", []), []
    r["experimental"] = not ai.tested()
    return r


def json_of(answer: str) -> dict:
    """The JSON object in an answer. Empty if there is none or it is damaged, as small models sometimes write it."""
    m = re.search(r"\{.*\}", answer, re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except ValueError:
        return {}


def objects_of(x) -> list[dict]:
    """The objects of a list in such an answer. If there is nothing to say, the AI may write null instead of an empty list."""
    return [y for y in x if isinstance(y, dict)] if isinstance(x, list) else []


def texts_of(x) -> list[str]:
    """The texts of a list in such an answer. A single one may stand there without a list."""
    return [z for y in (x if isinstance(x, list) else [x]) if isinstance(y, (str, int, float)) and (z := str(y).strip())]


def shortened(text, most: int) -> str:
    """At most so many characters of what an AI has written, never the first half of a word. Without blanks, as in Japanese, it ends wherever that is."""
    text = str(text or "").strip()
    if len(text) <= most:
        return text
    head = text[:most - 1]
    return (re.sub(r"\s+\S*$", "", head) if not text[most - 1].isspace() and re.search(r"\s\S{,39}$", head) else head).rstrip(" \n,;:–-") + "…"


def quest_reward_text(q: dict, act: int) -> str:
    """For the AI: the reward, and with a choice in your act all of them and what the guide says. Small models need the room for other things."""
    choices = campaign.CHOICES.get(q.get("id"))
    advice = next((c["reward"] for c in choices or () if c["key"] == q.get("guide")), None)
    if choices and not q.get("pick") and (q.get("act") != act or ai.limit_chars()):
        return advice or "a choice"
    if not choices or q.get("pick"):
        return translation.english(q.get("reward", ""))
    return "choose one: " + " / ".join(c["reward"] for c in choices) + (f"; the guide takes {advice}" if advice else "")


def char_text(z: dict) -> str:
    char, b = z["char"], z["calculated"]
    lines = [f"Name: {char.get('name')} ({char.get('class', '')}), level {char.get('level')}, currently {poeitem.in_act(b['act'])}"]
    a = b["attributes"]
    lines.append(f"Attributes: Str {a['str']}, Dex {a['dex']}, Int {a['int']}" if b["attributes_known"] else
                 f"Attributes: unknown, the player has not entered the values of the character panel yet. The gear alone gives Str {a['str']}, Dex {a['dex']}, Int {a['int']}. "
                 "Never say that the attributes are too low for an item or a gem.")
    tight = sorted((x for x in b["requirements"] if x["attr"] != "level"), key=lambda x: x["margin"])[:4]
    for x in tight:
        lines.append(f"  Requirement {poeitem.SLOT_LABEL[x['slot']]}: {x['needs']} {x['attr']} (margin {x['margin']})")
    for key, act in (("resi", b["act"]), ("resi_next", b["act"] + 1))[:1 if b["act"] >= poeitem.LAST_ACT else 2]:
        r = b[key]
        lines.append(f"Resistances {poeitem.in_act(act)}: " + ", ".join(
            f"{poeitem.ELEM_NAME[e]} {r[e]['value']} (uncapped {r[e]['uncapped']}{'' if r[e]['max'] == poeitem.RESI_CAP else ', at most ' + str(r[e]['max'])})" for e in poeitem.ELEMENTS))
    if b["life_estimated"]:
        lines.append(f"Life (estimated): {b['life_estimated']}")
    s = b["total"]
    sp = focus()
    lines.append(f"Spirit: {b['spirit_estimated']}" if b["spirit_estimated"] is not None else "Spirit: unknown, the player has not entered it yet")
    lines.append(f"From gear: Life {s.get('life', 0)}, ES {s.get('es', 0)}, Movement Speed {s.get('ms', 0)}%"
                 + (f", +Level Physical {s.get('lvl_phys', 0)}, +Level all {s.get('lvl_all', 0)}, "
                    f"increased Spell Damage {s.get('spell_inc', 0)}%, Cast Speed {s.get('cast_speed', 0)}%"
                    if not sp or "spells" in sp else ""))
    for x in b.get("sets") or []:
        r = x["resi"]
        lines.append(f"With weapon set {x['set']} active: Str {x['attributes']['str']}, Dex {x['attributes']['dex']}, Int {x['attributes']['int']}; resistances "
                     + ", ".join(f"{poeitem.ELEM_NAME[e]} {r[e]['value']}" for e in poeitem.ELEMENTS)
                     + "".join(f"; WARNING: {poeitem.SLOT_LABEL[m['slot']]} needs {m['needs']} {m['attr']}, only {m['has']} there" for m in x["missing"]))
    charms = poeitem.charm_count(z["equip"], char)
    lines.append(f"Charm slots: {charms['count']} of at most {charms['max']}, {charms['worn']} in use")
    modes = char.get("mode") or {}
    lines.append("Game mode: " + ("trade with other players is possible" if modes.get("trade", True)
                                  else "SSF, no trade with players (only vendors, own drops and crafting)")
                 + (", Hardcore: one death ends the character, defence comes first" if modes.get("hardcore") else ", Softcore"))
    remaining = [f"{translation.english(q['name'])} ({quest_reward_text(q, b['act'])})" for q in char.get("quests", [])
                 if not q.get("done") and q.get("act", 0) >= b["act"]]
    if remaining:
        lines.append("Open quest rewards: " + "; ".join(remaining[:8]))
    return "\n".join(lines)


CONTEXT_PARTS = ("knowledge", "character", "deaths", "maps", "gear", "crafts", "guide_gear", "skills", "tree", "kept", "stash", "patch", "goals", "history")


# If a local model has too little room, sections are dropped in this order. Knowledge, character, gear
# and stash always stay.
SHORTEN_ORDER = {"history": "History", "deaths": "Deaths", "maps": "maps", "patch": "Patch status", "guide_gear": "guide gear",
                 "tree": "Passive Tree", "skills": "Skills", "goals": "Goals", "kept": "kept items"}


SETS_FOR_AI = ("The player has several weapon sets. Only one is active at a time, each skill can be assigned to one of them. The other gear is the same in all sets. "
               "The comparison by the app has every set that a weapon or an offhand fits into. Judge each set separately, and if it should be equipped, "
               "name the set and the hand. The build decides what each set is for: if the guide, the guide gear or the build rules say what belongs into a set, "
               "that comes before better values. For example, do not put a shield into a set that the build plays with two weapons, but check whether it belongs into "
               "the other one. If the guide names a set that the player has not recorded yet, the comparison shows it as empty.\n\n")


_EXPLAINS = re.compile(r"Right click |Used automatically |Place into |Currently has \d")  # what every flask, charm and jewel says about itself


def gear_short(z: dict) -> str:
    """Equipped gear in short form for models with little room: name, item level and mods."""
    out = []
    for s, it in z["equip"].items():
        if it:
            least, most = gamedata.free_sockets(it)
            texts = [x for m in it["mods"] for x in m["lines"]] or [x for x in it["other"] if not _EXPLAINS.match(x)]  # Ctrl+C without Alt: no header line, as in poeitem.values()
            mods = [re.sub(r"\([\d.\-]+\)", "", x) for x in texts if not x.startswith("(")]
            out.append(f"- {poeitem.SLOT_LABEL.get(s, s)}: {it['name']} ({it['base'] or it['class']}, item level {it['ilvl'] or '?'}"
                       f"{', sockets: ' + str(it['sockets']) if it['sockets'] else ''}{f' ({least} empty)' if least else ' (perhaps one empty)' if most else ''}): " + "; ".join(mods + [r + " (rune)" for r in it["runes"]]))
    return "\n".join(out)


NO_BUILD = ("\n\n# No build is set up\nThe player uses the app without a build. That is fine, do not ask for a guide. Work out how the character fights from the skills, the equipped weapon "
            "with its modifiers and the passive tree, and judge by that. If they do not show it, or only partly: say in half a sentence what you assume, judge by what helps every character "
            "(Life, resistances, attributes, movement speed, defences, requirements), and for modifiers that only help one way to fight, name what the verdict depends on.")


def knowledge_for_ai() -> str:
    """The rules of the app are English like every question to the AI, the lines of the player stay as they are."""
    return characters.knowledge_shown(read(C.knowledge), translation.DEFAULT)


def has_build(char: dict) -> bool:
    return bool((char.get("build") or {}).get("name")) or bool(re.search(r"(?m)^## Build:", read(C.knowledge)))


def context(z: dict, only: tuple[str, ...] = CONTEXT_PARTS, share: float = .85, crafting: bool = False) -> str:
    """Everything the AI has to know about the player. `only` selects sections for specific checks. `crafting`: with the chances for the equipped gear and the kept items, that takes a moment.

    With local models the context may take up at most `share` of the room, the rest is for the question."""
    _, raw = read_gear()
    stash, until = read_stash()["items"], time.monotonic() + POB_WAIT_S if crafting else None
    stash_txt = ", ".join(f"{n} {v.get('amount')}{' (estimated)' if v.get('estimated') else ''}"
                          for n, v in sorted(stash.items())) or "unknown"
    parts = {
        "knowledge": lambda: "# Knowledge about the build and rules\n" + knowledge_for_ai() + ("" if has_build(z["char"]) else NO_BUILD),
        "character": lambda: "# Character (calculated by the app)\n" + char_text(z),
        "gear": lambda: "# Equipped gear\n" + SETS_FOR_AI * (len(poeitem.sets_in_use(z["equip"])) > 1 or bool(z["char"].get("_guide_sets"))) + "\n\n".join(
            f"## {poeitem.SLOT_LABEL.get(s, s)}\n{t}" + (lambda x: f"\n{x}" if x else "")(gamedata.tiers_text(z["equip"].get(s)))
            for s, t in raw.items() if t and s not in ("gold", *closed_slots(raw))),
        "deaths": lambda: "# Deaths (from the game log; the log does not say what killed the player)\n" + deaths_text(),
        "guide_gear": lambda: "# Gear according to the guide\n" + guide_gear_text(z["calculated"]["act"]),
        "maps": lambda: "# Maps (tracker from the game log)\n" + maps_text(),
        "skills": lambda: "# Skills and supports (recorded by the player from the skill panel)\n" + skills_text(z),
        "tree": lambda: ("# Passive tree (maintained in the app)\nThe player keeps the current tree up to date in the app "
                         "(screenshot or clicks), it is the current state. Only ask to read it in again if something "
                         "obviously does not fit.\n" + tree_text(z)),
        "kept": lambda: "# Kept items (the player has put them into the stash for later)\n" + kept_text(z, until),
        "crafts": lambda: (lambda x: "# What the stash can do for the equipped gear\n" + x if x else "")(crafts_worn_text(until) if crafting and not ai.limit_chars() else ""),
        "stash": lambda: "# Stash\n" + stash_txt + (lambda x: f"\n\n{x}" if x else "")(gamedata.effect_text(stash, z["equip"])) + "\n\n" + crafts.RULES,
        "patch": lambda: "# Patch status (relevant changes since 1.0.0)\n" + read(C.patch_md),
        "goals": lambda: "# Open goals of the player\n" + ("\n".join(
            "- " + x["text"] for x in read_goals()["goals"] if not x.get("done")) or "none"),
        "history": lambda: "# History (latest entries, newest first)\n" + ("\n".join(history_english(20)) or "empty"),
    }
    limit, _SHORT.left_out = ai.limit_chars(), []
    if limit:
        parts["gear"] = lambda: "# Equipped gear (short form)\n" + gear_short(z)
    texts = {k: parts[k]() for k in only}
    for k, name in SHORTEN_ORDER.items() if limit else ():
        if sum(map(len, texts.values())) <= limit * share:
            break
        if texts.pop(k, None):
            _SHORT.left_out.append(name)
    if limit and _SHORT.left_out:
        texts["note"] = "# Note by the app\nLeft out here for lack of room: " + ", ".join(_SHORT.left_out) + ". Do not make any statements about these."
    return "\n\n".join(x for x in texts.values() if x)


def ai_action(d: dict) -> dict:
    """AI settings from the interface. Keys only come in, they never go out again."""
    a, act = str(d.get("provider") or ai.provider()), d.get("action")
    if a not in ai.PROVIDERS:
        raise RuntimeError("Unknown provider.")
    if (act == "use" or act == "model" and a == ai.provider()) and STATUS.get("ai_active"):
        raise RuntimeError("A request is still running. Please wait a moment.")  # otherwise two models would answer within one check
    if act in ("use", "model") and not ai.PROGRESS.get("running"):
        ai.PROGRESS.clear()  # the result of the last test belongs to the previous model
    if act == "use":
        if ai.not_ready(a):
            raise RuntimeError(f"Not ready yet: {ai.not_ready(a)}")
        ai.save_settings(provider=a, declined=False)
    elif act == "decline":
        ai.save_settings(declined=bool(d.get("on", True)), set_up=False)
    elif act == "model":
        ai.set_model(a, str(d.get("model") or ""))
    elif act == "key":
        ai.set_api_key(a, str(d.get("key") or ""))
        if not d.get("key") and a == ai.provider():
            ai.save_settings(set_up=False)  # deleted on purpose
    elif act == "url":
        ai.set_address(str(d.get("url") or ""))
    elif act == "context":
        if d.get("context") not in ai.CONTEXT_STEPS:
            raise RuntimeError("Unknown context length.")
        ai.save_settings(context=d["context"])
    elif act == "answers_english":
        with ai._LOCK:
            ai._write({**ai._read(), "answers_english": bool(d.get("on"))})
        translation.answers_english(bool(d.get("on")))
    elif act in ("subscription_install", "subscription_sign_in", "subscription_check"):
        if a not in ai.ai_accounts.PROGRAMS:
            raise RuntimeError("This provider does not use a subscription.")
        if act == "subscription_sign_in":  # it can be for another account
            ai.keep_models(a, None)
            ai._SIGNING_IN[a] = time.time()
        {"subscription_install": ai.ai_accounts.install, "subscription_sign_in": ai.ai_accounts.sign_in}.get(act, lambda x: ai.ai_accounts.missing(x, fresh=True))(a)
    elif act == "models":
        found, renew = ai.known_models(a) if d.get("known") else (ai.models(a), False)
        return {"models": found, "renew": renew}
    elif act == "start_ollama":
        ai.start_ollama()
    elif act == "pull_ollama":
        ai.pull_ollama(str(d.get("model") or ""))
    elif act == "test":
        test_ai()
    else:
        raise RuntimeError("Unknown action.")
    if a == ai.provider() and act in ("use", "model", "url", "context"):
        ai.know_context()
    return {**ai.overview(), "ollama": ai.ollama_status()}


def test_ai() -> None:
    """Suitability test for the selected model, in the background."""
    if ai.PROGRESS.get("running"):
        raise RuntimeError("A download or test is already running.")
    if ai.not_ready():
        raise RuntimeError(f"Not ready yet: {ai.not_ready()}")
    ai.PROGRESS.clear()
    ai.PROGRESS.update(running=True, kind="test", text="Suitability test starting", percent=0)

    def run() -> None:
        with LOCK:
            STATUS["ai_active"] = STATUS.get("ai_active", 0) + 1
        try:
            e = ai.suitability_test(SYSTEM_CHECK, check_instruction(False, False, False), STATIC / "ai-test.png", C.dir)
            ai.PROGRESS.update(running=False, text=f"Suitability test {ai.display_name()}: {e['passed']} of {e['total']} passed", percent=100)
        except Exception as e:  # noqa: BLE001 - the message goes to the interface
            if not isinstance(e, ai.AiError):
                translation.problem(e, "Suitability test")
            ai.PROGRESS.update(running=False, error=f"Suitability test aborted: {trouble.text(e)}"[:300])
        finally:
            with LOCK:
                STATUS["ai_active"] -= 1
    threading.Thread(target=run, daemon=True).start()


NOT_SAVED = {"answer": "The answer of the AI could not be saved. The disk may be full, or another program has a file open. Copy the answer if you still need it."}


class NotSaved(RuntimeError):
    """The request is used up and its answer cannot be stored. do_POST sends it along, and the page shows it."""

    def __init__(self, answer: str):
        super().__init__(NOT_SAVED["answer"])
        self.answer = answer


@contextlib.contextmanager
def storing(answer: str):
    """Around everything that stores an answer in a place of its own."""
    try:
        yield
    except OSError as e:
        translation.report(f"An answer of the AI could not be saved: {e}")
        raise NotSaved(answer) from e


def with_history(r: dict, title: str, others: list[str] | None = None) -> dict:
    """An answer that is only text. If it cannot be saved, the page still shows it and says so."""
    return r if ai_history(title, r["answer"], others, r.get("verdicts")) else {**r, "not_saved": NOT_SAVED["answer"]}


def ai_history(title: str, answer: str, others: list[str] | None = None, verdicts: list | None = None) -> bool:
    """`others`: items the answer is about as well, for ai_advice(). verdicts: [(item, verdict)] in the fixed form. The page does not show them. Returns whether it is saved."""
    checks = ("Check: ", "Check kept items: ")  # these stay as they are: ai_advice() reads in them which items the answer is about. The page translates them
    title = " · ".join(x if x.startswith(checks) else translation.ls(x) for x in title.split(" · ")) if title.startswith(checks) else translation.ls(title)
    title += f" · Check kept items: {', '.join(others)}" if others else ""
    with LOCK:
        try:
            append(C.ai, f"## {now()} · {title}\n\n{ai.without_stored(answer)[0].strip()}{ai.stored_verdicts(verdicts or [])}\n\n", None)
        except OSError as e:
            translation.report(f"An answer of the AI could not be saved: {e}")
            return False
    return True


def waystone_text(w: dict) -> str:
    """The app's rating of a waystone, for the AI."""
    z = [f"Waystone rating by the app: {w['verdict']} (tier {w['tier'] or '?'}, {w['red']} red, {w['yellow']} yellow)."]
    z += [f"  {'RED' if m['level'] == 'red' else 'YELLOW'}: {m['text']} ({m['reason']})" for m in w["mods"] if m["level"]]
    z += [f"  NOT RATED, the app does not know it: {m['text']}" for m in w["mods"] if m["unknown"]]
    if w["bonuses"]:
        z.append("  Bonuses: " + ", ".join(f"{k} {v}" for k, v in w["bonuses"].items()))
    return "\n".join(z)


def item_data_text(item: dict | None, level: int) -> str:
    """Mod tiers and better bases for an item, for the AI."""
    return "".join("\n" + x for x in (gamedata.base_text(gamedata.better_base(item, level)), gamedata.tiers_text(item)) if x) if item else ""


def check_instruction(market: bool, kept: bool, crafts: bool) -> str:
    """The rules for a loot check. The suitability test for AI models uses exactly this text as well."""
    return (
        "# Task\nJudge the following items (drops or vendor items). For every useful item: a heading `### <name>`, below it "
        "only the verdict in bold (**Equip**, **Buy**, **Craft**, **Keep** or **Discard**), then 1–3 short "
        "bullet points with the reason. For crafting name the concrete steps from “Crafting with the stash”. "
        "Put everything useless at the end into one line **Discard:** with every name and a short reason in brackets (items with sockets or quality: "
        "salvage). Pay special attention to attribute traps and to the resistances in the next act.\n"
        "Items with “(vendor item)” are at a vendor and cost gold: verdict **Buy** (also for crafting) or **Discard**. "
        "The player already has all the others: never **Buy**.\n"
        + ("Items with “(market, price …)” are offered by another player: verdict **Buy** or **Discard** (= do not buy). "
           "Weigh the improvement according to the app’s comparison against the price: price, amount in the stash and whether it is affordable "
           "are given with the item (calculated by the app). Not affordable means **Discard**, unless you name a concrete way to the currency. An unknown amount does not mean that it is not affordable: "
           "judge the improvement and say that you do not know the amount. Mind "
           "currency that is reserved for goals. You do not know market values: do not estimate a market price and do not say whether the "
           "price is “cheap”, but whether buying is worth it for this character.\n" if market else "")
        + "Waystones (Item Class: Waystones): verdict **Run**, **Reroll** (with what exactly) or **Discard**; name the mods "
        "that are dangerous for this build and what the bonuses (Quantity, Rarity, Pack Size) bring.\n"
        + ("“Kept items” lists what the player has put into the stash for later. Compare the new items with them "
           "as well: if a new item is better, say which kept one can go then. If a kept item should be "
           "equipped now, say that too.\n" if kept else "")
        + ("If an item has a note on crafting, first say whether the craft has reached its goal (before → after), "
           "and then what makes sense now: equip, continue crafting (with what exactly) or give up. Keep in mind: the stash "
           "is from before the craft, the used currency is not deducted there yet.\n" if crafts else "") + "\n"
    )


def ask_verdicts(prompt: str, names: list[str], first: int = 1, waystones: bool = False, none: bool = False) -> dict:
    """A question that wants a verdict for each of these items. r["verdicts"]: [(item, verdict)] if the answer has them in the fixed form, which the player never sees. Otherwise the text is read, as
    the one of older answers."""
    r = ask_ai(prompt + ai.verdict_block(names, first, waystones, none))
    text, found = ai.read_block(r["answer"], len(names), first, none)
    if found:
        text = ai.with_verdicts(text, names, found) or "\n\n".join(f"### {n}\n**{v}**" for n, v in zip(names, found) if v)
    return {**r, "answer": text, "verdicts": list(zip(names, found or []))}


@ai_at_work()
def ai_check(ids: list[str]) -> dict:
    z = state()
    z["stash"] = read_stash()["items"]
    drops = [d for d in read_drops() if not ids or d["id"] in ids]
    if not drops:
        raise RuntimeError("No drops to check.")
    blocks, crafts, markets = [], [], []
    archive = archived_drops()
    hand = lambda texts, place: [(x, place) for x in map(poeitem.parse, texts) if x and poeitem.slot_type(x["class"]) in ("weapon", "offhand")]  # noqa: E731
    partners = hand([a["text"] for a in read_kept()], "kept item") + hand([d["text"] for d in drops if not d["vendor"] and not market_info(poeitem.parse(d["text"]))], "among these items")
    items = [poeitem.parse(d["text"]) for d in drops]
    names = [(x or {}).get("name", "?") for x in items]
    compared = [poeitem.compare(it, z["equip"], z["char"], d["vendor"] or bool(market_info(it))) if it else {"category": "?", "notes": [], "variants": []} for d, it in zip(drops, items)]
    until = time.monotonic() + POB_WAIT_S
    pob_wait([(it, d["text"], v) for d, it, v in zip(drops, items, compared)], z["equip"], until)
    made = craft_texts([(d["id"], it, d["text"], best_slot(v)) for d, it, v in zip(drops, items, compared) if it], "loot", until)
    for i, (d, item, v) in enumerate(zip(drops, items, compared), 1):
        market = market_info(item)
        where = (f" (market, price {market['display']})" if market else
                 " (vendor item)" if d["vendor"] else "")
        block = (f"## Item {i}: {item['name'] if item else '?'}{where}\n```\n{d['text']}\n```\n"
                 f"Comparison by the app:\n{poeitem.comparison_text(item, v, poeitem.pairs(item, z['equip'], z['char'], [x for x in partners if x[0]['name'] != item['name']])) if item else ''}")
        block += pob_text(v)
        if market:
            block += "\n" + market_text(market)
            markets.append(item["name"])
        block += item_data_text(item, int(z["char"].get("level") or 1)) + (f"\n{made[d['id']]}" if made.get(d["id"]) else "")
        if item and endgame.is_waystone(item):
            block += "\n" + waystone_text(endgame.waystone_check(item, focus()))
        earlier = ai_advice(item["name"]) if item else ""
        if earlier and earlier[1:17] >= d["time"][:16]:  # given after this drop was copied, so about exactly this item
            block += f"\n\nYour earlier verdict on exactly this item {earlier[:900]}"
        h = craft_origin(d, z["equip"], archive) if item and not market else None
        if h:
            crafts.append(item["name"])
            if h["kind"] == "archive":
                block += (f"\n\n**Note of the app on crafting:** Same base and same item level as “{h['name']}”, "
                          f"which was archived at {h['time'][11:16]}. This is almost certainly the same item after "
                          f"a craft. Before:\n```\n{h['text']}\n```")
                advice = ai_advice(h["name"])
                if advice:
                    block += f"\nYour recommendation for this item back then {advice}"
            else:
                block += (f"\n\n**Note of the app on crafting:** Same base and same item level as the equipped item "
                          f"“{h['name']}” ({poeitem.SLOT_LABEL.get(h['slot'], h['slot'])}). It is probably this item after "
                          f"a craft. How it was before is given above under “Equipped gear”.")
        blocks.append(block)
    instruction = check_instruction(bool(markets), bool(read_kept()), bool(crafts))
    r = None
    limit = ai.limit_chars()
    context_text = context(z, share=.6)
    gone = list(_SHORT.left_out)
    if not limit:
        r = ask_verdicts(context_text + "\n\n" + instruction + "\n\n".join(blocks), names, waystones=any(map(endgame.is_waystone, items)))
    else:  # small local models mix up several items: ask about each one separately, the app adds the heading
        parts, unclear, fixed = [], [], []
        for i, (n, b, item) in enumerate(zip(names, blocks, items), 1):
            r = ask_verdicts(context_text + "\n\n" + instruction + ai.single(b), [n], i, endgame.is_waystone(item))
            said = [(n, v) for _, v in r["verdicts"] if v in ai.allowed_verdicts(b)]
            text = re.sub(rf"^\s*(?:[#*\s]|Item \d+:?)*{re.escape(n)}[*:\s]*\n", "", r["answer"]).strip()
            u = _VERDICT.search(text)
            if said and not u:
                text = f"**{said[0][1]}**\n{text}"
            parts.append((f"### {n}\n{text}", r["duration_ms"] or 0))
            fixed += said
            if not said and (not u or translation.canonical(u.group(1)) not in ai.allowed_verdicts(b)):
                unclear.append(n)
        r = {**r, "verdicts": fixed, "answer": "\n\n".join(x for x, _ in parts), "duration_ms": sum(ms for _, ms in parts), "shortened": gone}
        if unclear:
            r["answer"] += f"\n\n_{translation.word('No valid verdict for:')} " + ", ".join(unclear) + "_"
    title = "Check: " + ", ".join(names)
    if crafts:
        title += " · Crafting result: " + ", ".join(crafts)
    return with_history(r, title, named_too(r["answer"], z, names))


@ai_at_work()
def ai_kept() -> dict:
    """Only the kept items: against the equipped gear and with the currency in the stash."""
    items = read_kept()
    if not items:
        raise RuntimeError("There are no kept items.")
    z = state()
    names = [(poeitem.parse(a["text"]) or {}).get("name", "?") for a in items]
    instruction = (
        "# Task: check the kept items\nOnly check the kept items against the equipped gear and the "
        "stash. Judge every item anew from the comparison above, as if you had not said anything before. Only then look at what you said earlier: if the verdict is another one now, "
        "name the number that has changed. If there are numbers of Path of Building 2, name the most important one. For every item a heading `### <name>`, below it the verdict in bold (**Equip**, **Craft**, "
        "**Keep** = leave it in the stash, or **Discard**) and 1–2 bullet points:\n"
        "- Is it still needed, or is the equipped item better by now?\n"
        "- Is (more) crafting worth it, and with which step from “Crafting with the stash”?\n"
        "- If it beats an equipped item: instead of which one, and what changes (resistances now and in the next act, Life, "
        "attribute requirements)?\n"
        "No overall summary, no other topics. At the end one line **Discard:** with everything that can go (or “nothing”).\n"
    )
    r = ask_verdicts(context(z, ("knowledge", "character", "gear", "guide_gear", "kept", "stash", "patch", "goals"), crafting=True) + "\n\n" + instruction, names)
    return with_history(r, "Check kept items: " + ", ".join(names), named_too(r["answer"], z, names))


@ai_at_work()
def ai_overall() -> dict:
    """Judges everything again without new drops: kept items, gear, passive tree, currency, goals."""
    z = state()
    kept = read_kept()
    instruction = (
        "# Task: full check\nThere are no new drops. Check the current state again completely, with everything given "
        "above: equipped gear, kept items, stash with currency, passive tree (current and target), open goals and "
        "patch status. Structure it like this:\n"
        + ("1. **Kept items:** for every item a heading `### <name>`, below it the verdict in bold (**Equip**, "
           "**Craft**, **Keep** = leave it in the stash, or **Discard**) and 1–2 bullet points. For crafting concrete "
           "steps with currency from the stash.\n" if kept else "1. **Kept items:** there are none, leave this section out.\n")
        + "2. **Gear:** the biggest weak spots (resistances now and in the next act, Life, attribute requirements) "
          "and how to fix them (stash, kept items, crafting).\n"
          "3. **Passive tree:** deviations from the target, the next points, and whether respeccing is worth it.\n"
          "4. **Currency:** what to use now and what to save.\n"
          "5. **Next steps:** 1–3 concrete steps, most important first.\n"
          "Be brief. One sentence is enough for sections where nothing needs to be done.\n"
    )
    names, prompt = [(poeitem.parse(a["text"]) or {}).get("name", "?") for a in kept], context(z, crafting=True) + "\n\n" + instruction
    r = ask_verdicts(prompt, names) if names else ask_ai(prompt)
    return with_history(r, "Full check", names + named_too(r["answer"], z, names))


QUESTION_WAIT_S = 8


def skills_in_question(question: str, z: dict) -> str:
    """Which weapon the skills need that the player asks about, also if they are not recorded."""
    d = dictionary() or game_language.stored(language())  # the game can be English and the player still ask in the language of the app
    names = [n for n in gamedata.skills_named(question, lambda n: (d and d.local_name(n, ("GEM",))) or n) if n not in own_skills()][:8]
    if not names:
        return ""
    if loading := load_missing_supports(names):
        loading.join(QUESTION_WAIT_S)  # what is there by then is used, the question does not wait for a slow page
    lines = [f"- {n}: {w}" for n in names if (w := weapon_needed(n, z["equip"]))]
    return "\n\n# Skills in the question that the player has not recorded (from the game data)\n" + "\n".join(lines) if lines else ""


def passives_in_question(question: str, z: dict) -> str:
    """The notables and keystones the player asks about, with their English names, what they do and whether they are allocated."""
    if not tree.there():
        return ""
    if d := dictionary() or game_language.stored(language()):  # reads the names of the passives, if they are on this PC
        ours = tree.compact()
        game_language.tree_texts(d, ours, ours.get("version", tree.VERSION))
    class_, asc = tree.find_class(z["char"].get("class", ""))
    K, local = tree.passives(class_, asc), d.passives if d else {}
    nodes: dict[str, list[str]] = {}
    for k, n in K.items():
        if n["t"] in ("notable", "keystone") and n["n"] and (not n.get("a") or asc and n["a"] == asc["id"]):
            nodes.setdefault(n["n"], []).append(k)
    # One word can be a normal one, “momentum”. As a name it starts with a capital letter
    names = [n for n in gamedata.named(question, list(nodes), lambda n: local.get(n) or n) if " " in n or n in question or local.get(n, n) in question][:8]
    if not names:
        return ""
    status = tree.read(C.tree)
    mine = tree.with_given(status["current"]["nodes"], asc)
    target = tree.get_target(status, tree.active_target_key(status, z["calculated"]["act"]))
    later = tree.at_level(target, int(z["char"].get("level") or 1))[1]

    def line(n: str) -> str:
        where = "allocated" if any(k in mine for k in nodes[n]) else next(
            (f"in the target{f' from level {later[k]}' if k in later else ''}, not allocated yet" for k in nodes[n] if k in target["nodes"]), "neither allocated nor in the target")
        here = f" (“{local[n]}”)" if local.get(n, n) != n else ""
        return f"- {n}{here}: {'; '.join(K[nodes[n][0]]['s'])} [{where}]"
    return "\n\n# Passives in the question (from the game data)\n" + "\n".join(map(line, names))


def items_in_question(question: str, z: dict) -> list[dict]:
    """The player's items the question names, worn, kept or in the loot. In the language of the game as well."""
    texts = [x["text"] for x in (*read_kept(), *read_drops())]
    known = {x["name"]: x for x in (*z["equip"].values(), *map(poeitem.parse, texts)) if x and x.get("name")}
    d = dictionary()
    shown = {n: d.shown(n) if d else n for n in known}
    return [known[n] for n in gamedata.named(question, list(known), shown.get) if " " in n or n in question or shown[n] in question][:8]  # one word can be a normal one, “momentum”


@ai_at_work()
def ai_question(question: str) -> dict:
    z = state()
    more = pob_more_text()  # first, otherwise it would wait behind the numbers for crafting
    prompt = context(z, crafting=True) + skills_in_question(question, z) + passives_in_question(question, z) + more + "\n\n# Question of the player\n" + question.strip()
    items = items_in_question(question, z)
    r = ask_verdicts(prompt, [x["name"] for x in items], waystones=any(map(endgame.is_waystone, items)), none=True) if items else ask_ai(prompt)
    return with_history(r, "Question: " + " ".join(question.split())[:80], named_too(r["answer"], z))  # the title is one line, the answer begins below it


IMAGE_MAX = 25 * 1024 * 1024


def screenshot_folders() -> list[Path]:
    """Screenshots of Windows (Win+Shift+S) and of the game (F8)."""
    pictures = _windows_folder("My Pictures", Path.home() / "Pictures")
    return [_windows_folder("{B7BEDE81-DF94-4682-A7D8-57A52620B86F}", pictures / "Screenshots"), pictures / "Screenshots",
            pictures / "Path of Exile 2", game_folder() / "Screenshots"]


def screenshot_id(p: Path) -> str:
    """The interface only gets this instead of a path, and can only ask for files from these folders."""
    return hashlib.sha1(str(p).encode()).hexdigest()[:16]


def find_screenshot(wanted: str | None = None) -> Path | None:
    """The screenshot with this id, without one the latest."""
    found = [p for d in dict.fromkeys(screenshot_folders()) if d.is_dir() for p in d.iterdir()
             if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp") and p.is_file()]
    if wanted:
        return next((p for p in found if screenshot_id(p) == wanted), None)
    return max(found, key=lambda p: p.stat().st_mtime, default=None)


def latest_screenshot() -> dict | None:
    p = find_screenshot()
    return {"id": screenshot_id(p), "name": p.name, "time": f"{datetime.fromtimestamp(p.stat().st_mtime):{_TIME_FORMAT}}"} if p else None


def still(character: Path) -> None:
    """Reading a picture can take minutes. What it shows must not end up in another character that was chosen in the meantime. Ask with LOCK."""
    if C.dir != character:
        raise RuntimeError("You have changed the character while the picture was being read, so nothing was saved. Please try again.")


def read_picture(program: str, *arguments, seconds: int = 180) -> dict:
    """What tree_image.py or death_image.py finds in a picture. They run on their own, because they need numpy and Pillow."""
    try:
        r = subprocess.run([str(image_python()), "-I", str(APP_DIR / program), *map(str, arguments)], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=seconds, creationflags=NO_WINDOW)
        result = json.loads(r.stdout)
    except subprocess.TimeoutExpired:
        translation.report(f"Image analysis failed: {program}: no answer within {seconds} seconds")
        raise RuntimeError("Reading the picture took too long. Please choose a smaller part of the screen.") from None
    except json.JSONDecodeError:
        why = self_test.end_of(r.stderr or r.stdout or "no output")
        translation.report(f"Image analysis failed: {why}")
        raise RuntimeError("Image analysis is not set up: run Install.cmd." if "ModuleNotFoundError" in why else trouble.MISTAKE) from None
    except OSError as e:
        translation.report(f"Image analysis failed: {e}")
        raise RuntimeError(trouble.text(e)) from None
    if result.get("error"):
        raise RuntimeError(result["error"])
    return result


def take_picture(d: dict, target: Path) -> str:
    """Copies the picture you have chosen to target and returns where it comes from.

    d contains "image" (data URL, with "name" if it is a file) or "screenshot" (id); without both it is the latest screenshot."""
    target.parent.mkdir(exist_ok=True)
    if d.get("image"):
        raw = base64.b64decode(str(d["image"]).split(",", 1)[-1])
        if len(raw) > IMAGE_MAX:
            raise RuntimeError("The image is too large.")
        target.write_bytes(raw)
        name = Path(str(d.get("name") or "")).name[:80]
        return f"File {name}" if name else f"pasted image from {datetime.now():%d.%m.%Y %H:%M}"
    p = find_screenshot(d.get("screenshot"))
    if not p:
        raise RuntimeError("No screenshot found. Press Win+Shift+S in the game or choose a file.")
    shutil.copy2(p, target)
    name = p.name.removeprefix("Screenshot ")  # this is what Windows calls them
    return f"Screenshot {name} from {datetime.fromtimestamp(p.stat().st_mtime):%d.%m.%Y %H:%M}"


def ai_screenshot(picture: dict) -> dict:
    target = C.images / "_import.png"
    source = take_picture(picture, target)
    prompt = (
        "The picture should show the character panel of Path of Exile 2. "
        "Answer only with a JSON object, without any text before or after it:\n"
        '{"is_character_panel": true, "level": 0, "place": "", "act": null, "life": 0, "es": 0, "mana": 0, '
        '"spirit": 0, "str": 0, "dex": 0, "int": 0, "armour_pct": 0, "evasion_pct": 0, "block_pct": 0, '
        '"resi": {"fire": 0, "cold": 0, "lightning": 0, "chaos": 0}, '
        '"resi_uncapped": {"fire": 0, "cold": 0, "lightning": 0, "chaos": 0}}\n'
        f"resi_uncapped is the value in brackets. Act from the place: {', '.join(f'{town} = {act}' for town, act in campaign.TOWN_ACT.items())}, "
        "otherwise null. If it is not a character panel, set "
        "is_character_panel to false."
    )
    if language_of_game() != "en":
        prompt += f" The game runs in {game_language.LANGUAGES[language_of_game()]['english']}, so the labels on the panel are in that language."
    r = ask_ai(prompt, system="You read values from a screenshot and answer only with JSON.", image=target, json_answer=True)
    if not (v := json_of(r["answer"])):
        raise RuntimeError("The AI did not deliver any values: " + r["answer"][:300])
    if language_of_game() != "en":  # the panel names the place in the language of the game
        v["place"] = place_in_english(str(v.get("place") or "").strip())
        v["act"] = v.get("act") or PLACE_ACT.get(v["place"].lower())
    return {"values": v, "source": source, "image": "images/_import.png"}


# --- Skills and supports -----------------------------------------------------------------------

def gem_kind(item: dict | None) -> str | None:
    """'skill', 'support' or None. Uncut gems are currency and do not count."""
    k = (item or {}).get("class", "")
    if not k.endswith("Gems") or "Uncut" in k:
        return None
    return "support" if k == "Support Gems" else "skill"


def read_skills() -> dict:
    d = read_json(C.skills, {})
    d.setdefault("skills", [])
    d.setdefault("weapon", {}).setdefault("supports", [])
    return d


def gem_groups(d: dict) -> list[dict]:
    """Everything that can have supports: the skill of the weapon, those of the other items and your gems. d: from read_skills()"""
    return [d["weapon"], *d.get("items", {}).values(), *d["skills"]]


def gem_data(text: str) -> dict:
    """Level, quality, support sockets, requirements, tags, colour and effect from a copied gem."""
    t = (text or "").replace("\r\n", "\n").strip()
    it = poeitem.parse(t) or {}
    parts = [[z.strip() for z in s.strip().split("\n") if z.strip()] for s in re.split(r"^-{8}\s*$", t, flags=re.M)]

    def search(pattern):
        m = re.search(pattern, t, re.M)
        return m.group(1) if m else None

    sup_attr = [a.lower() for _, a in re.findall(r"\+(\d+) (Str|Dex|Int)", search(r"^Support Requirements: (.+)$") or "")]
    reqs = it.get("requirements", {})
    if sup_attr:
        colour = sup_attr[0]
    else:
        at = {a: reqs.get(a, 0) for a in ("str", "dex", "int")}
        colour = max(at, key=at.get) if any(at.values()) else None
    sockets = search(r"^Sockets: (.+)$")
    effect = [z for s in parts[3:] if s and not s[0].startswith(("Place into", "Skills can be managed", "Category:"))
              for z in s if not z.startswith("Sockets:")]
    level = int(search(r"^(\d+) Levels? from Gem") or search(r"^Level: (\d+)") or 0) + int(search(r"^([+-]\d+) Levels? from Corruption") or 0)
    tags = parts[1][0] if len(parts) > 1 and parts[1] else ""
    return {"name": it.get("name") or "?", "tags": tags or gamedata.gem_tags(it.get("name") or "") if it.get("class") == "Skill Gems" else tags, "level": level or None, "corrupted": "Corrupted" in it.get("flags", []),
            "quality": int(search(r"^Quality: \+(\d+)%") or 0) or None,
            "sockets": len(sockets.split()) if sockets else 0, "requirements": reqs, "colour": colour, "effect": effect[:8]}


_LEVEL_MOD = re.compile(r"^\+(\d+) to Level of all (?:(.+?) )??(?:Skills|(?:Skill )?Gems)(?: with an? (Str|Dex|Int)\w+ requirement)?$")


def level_bonuses(equip: dict, number: int = 1) -> list[tuple[int, str, str]]:
    """What the gear adds with this weapon set: “+2 to Level of all Physical Spell Skills” is (2, "physical spell", ""), “… Skills with a Strength requirement” is (2, "", "str")."""
    return [found for z in gear_lines(equip, number) if (found := level_bonus(z))]


def gear_lines(equip: dict, number: int = 1) -> list[str]:
    """The lines of everything you wear with this weapon set, without ranges and without what the game writes behind them."""
    others = {s for n, pair in poeitem.WEAPON_SETS.items() if n != number for s in pair}
    lines = [z.strip() for slot, it in equip.items() if slot not in others for z in (it or {}).get("text", "").replace("\r\n", "\n").split("\n")]
    return [re.sub(r"\s*\((?:implicit|enchant|rune|desecrated|fractured|crafted|augmented)\)$", "", re.sub(r"\(-?[\d.]+-[\d.]+\)", "", z)) for z in lines]


def level_bonus(line: str) -> tuple[int, str, str] | None:
    m = _LEVEL_MOD.match(line)
    return (int(m[1]), (m[2] or "").lower(), (m[3] or "").lower()) if m else None


def level_passives(equip: dict, number: int = 1) -> list[tuple[int, str, str]]:
    """The same for your passives: Endless Blizzard gives “+1 to Level of all Cold Skills”. A point of one weapon set only counts with it, and a notable can also be instilled into an amulet."""
    if not tree.there():
        return []
    nodes = tree.compact()["nodes"]
    try:
        yours = {k for k, kind in tree.read(C.tree)["current"]["nodes"].items() if k in nodes and kind in ("main", f"set{number}")}
    except Exception:  # noqa: BLE001 - no tree read in yet
        yours = set()
    instilled = {z.removeprefix("Allocates ") for z in gear_lines(equip, number) if z.startswith("Allocates ")}
    yours |= {k for k, n in nodes.items() if n["n"] in instilled and n["t"] == "notable"} if instilled else set()
    return [found for k in sorted(yours) for z in nodes[k].get("s") or () if (found := level_bonus(z))]


def gem_level_bonus(gem: dict, bonuses: list[tuple[int, str, str]]) -> int:
    """As in the game: a bonus counts if the gem has all tags of the category (Physical + Spell …), or if it is the name of the skill. gem: from gem_data()."""
    tags = {x.strip().lower() for x in gem["tags"].split(",")}
    tags |= {k for k, there in (("elemental", tags & {"fire", "cold", "lightning"}), ("corrupted", gem["corrupted"])) if there}
    return sum(n for n, category, attribute in bonuses if (category == gem["name"].lower() or tags.issuperset(category.split())) and (not attribute or gem["requirements"].get(attribute)))


def gem_requirements() -> list[dict]:
    """Attribute requirements of the recorded skill gems, to check for attribute traps."""
    if C is None or not translation.exists(C.skills):
        return []
    d = read_skills()
    out = [{"name": s["name"], "requirements": gem_data(s["text"])["requirements"]} for s in d["skills"] if s.get("text")]
    needs = d.get("needs") or {}  # from an export code, which does not say which gem it is. Only for the skills it was made for
    if needs.get("skills") == sorted(s["name"] for s in d["skills"]):
        more = {a: n for a, n in needs["attributes"].items() if n > max([0, *(g["requirements"].get(a, 0) for g in out)])}
        out += [{"name": "Skill gems", "requirements": more}] if more else []
    return out


def item_skills(equip: dict) -> dict[str, str]:
    """{skill: slot of the item that gives it}, each once: first those of every weapon set, then those of the other gear. A weapon without one has its basic attack."""
    weapons = [main for main, _ in poeitem.WEAPON_SETS.values()]
    found = {} if any(equip.get(s) for s in weapons) else {"Punch": "weapon"}
    for slot in dict.fromkeys((*(s for pair in poeitem.WEAPON_SETS.values() for s in pair), *poeitem.GEAR_SLOTS)):
        if it := equip.get(slot):
            for n in [re.sub(r"^Level \d+\s+", "", s) for s in it.get("skills", [])] or ([f"Basic attack ({it['name']})"] if slot in weapons else []):
                found.setdefault(n, slot)
    return found


ITEM_SKILL = "item:"  # before the name of a skill that is not from the first weapon: what the page calls it


def item_group(d: dict, name: str, names: list[str]) -> dict:
    """The entry with the supports of a skill that comes from an item. names: all of them. Up to version 1.18 only the first one had one, d["weapon"]. It stays with the skill it was recorded for."""
    recorded_for, others = d["weapon"].get("skill"), d.get("items", {})
    if name not in others and (recorded_for == name or name == names[0] and recorded_for not in names):
        return d["weapon"]
    return others.get(name) or {"supports": []}


def group_with(d: dict, id_: str) -> tuple[dict | None, str]:
    """(entry of read_skills(), name of the skill) for the id of the page."""
    if id_ == "weapon" or id_.startswith(ITEM_SKILL):
        names = list(item_skills(read_gear()[0]))
        if id_ == "weapon":
            return d["weapon"], next((n for n in names if item_group(d, n, names) is d["weapon"]), names[0])
        name = id_.removeprefix(ITEM_SKILL)
        return (d.setdefault("items", {}).setdefault(name, item_group(d, name, names)), name) if name in names else (None, "")
    s = next((s for s in d["skills"] if s["id"] == id_), None)
    return s, s["name"] if s else ""


def support_families(name: str, text: str) -> set[str]:
    """The categories of a support, some have two. In the game a skill takes only one support of each, so another tier takes the place of the old one."""
    m = re.search(r"^Category: (.+)$", text, re.M)
    return {gem_norm(name), *(gem_norm(x) for x in (m[1].split(",") if m else ()))}


def record_gem(item: dict, text: str) -> str:
    """Skill gem: create or update a group and remember it as the target. Support: goes to the target group.
    After a skill has been copied (again), the supports that follow replace its old ones."""
    text = text.replace("\r\n", "\n").strip()
    with LOCK:
        d = read_skills()
        if gem_kind(item) == "support":
            z = STATUS.get("gem_target")
            group = None
            if z:
                group, name = group_with(d, z["id"])
                if group is d["weapon"]:
                    group["skill"] = name
            if group is None:
                return "not assigned: copy the skill first"
            if z.get("new"):
                group["supports"] = []
            families = support_families(item["name"], text)
            group["supports"] = [s for s in group["supports"] if not families & support_families(s["name"], s["text"])]
            group["supports"].append({"name": item["name"], "text": text, "recorded": now()})
            target = f"Support for {z['name']}"
        else:
            s = next((s for s in d["skills"] if s["name"].lower() == item["name"].lower()), None)
            if s:
                s.update({"text": text, "recorded": now()})
                s.pop("read", None)  # see read_gems_again()
            else:
                s = {"id": secrets.token_hex(4), "name": item["name"], "text": text, "recorded": now(), "supports": []}
                d["skills"].append(s)
            STATUS["gem_target"] = {"id": s["id"], "name": s["name"], "new": True}
            target = "Skill (now copy the supports)"
        d["changed"] = now()
        write_json(C.skills, d)
        if gem_kind(item) == "support":
            z["new"] = False  # only now: if the disk was full, the next copy still takes the place of the old supports
        STATUS.setdefault("gem_session", [])
        if item["name"] not in STATUS["gem_session"]:
            STATUS["gem_session"].append(item["name"])
    return target


def skills_answer() -> dict:
    d = read_skills()
    z = state()

    bonuses = {n: (level_bonuses(z["equip"], n), level_passives(z["equip"], n)) for n in poeitem.WEAPON_SETS}

    def group(g: dict, name: str, slot: str = "") -> dict:
        info = gem_data(g["text"]) if g.get("text") else {"name": name, "sockets": 0, "level": None, "quality": None,
                                                            "requirements": {}, "colour": None, "tags": gamedata.gem_tags(name), "effect": []}
        gear, passives = (gem_level_bonus(info, x) if info.get("level") else 0 for x in bonuses[weapon_set_of(name, z["equip"])])
        info.update(bonus=gear + passives, from_passives=passives)
        info["gem_level"] = info["level"]
        if info["level"]:
            info["level"] += info["bonus"]  # effective level, as the skill panel shows it
        return {"id": g["id"] if not slot else "weapon" if g is d["weapon"] else ITEM_SKILL + name, "name": name, "weapon": bool(slot), "from": poeitem.SLOT_LABEL.get(slot, ""), "text": g.get("text"),
                "recorded": g.get("recorded"), "info": info,
                "supports": [{**gem_data(s["text"]), "text": s["text"]} for s in g["supports"]]}

    granted = item_skills(z["equip"])
    groups = [group(item_group(d, n, list(granted)), n, slot) for n, slot in granted.items()] + [group(s, s["name"]) for s in d["skills"]]
    advice = gamedata.supports()
    for g in groups:
        own = {gem_norm(s["name"]): s["name"] for s in sorted(g["supports"], key=lambda s: gem_tier(s["name"]))}  # the highest tier of each
        g["recommended"] = [{"tier": st, "supports": [advised(n, own.get(gem_norm(n))) for n in names]}
                          for st, names in (advice.get(g["name"]) or {}).get("tiers", [])]
    capacity = {"str": 0, "dex": 0, "int": 0}
    for g in groups:
        for s in g["supports"]:
            if s["colour"] in capacity:
                capacity[s["colour"]] += 1
    attr = z["calculated"]["attributes"]
    return {"groups": groups, "capacity": capacity, "guide": guide_comparison(groups, z["calculated"]["act"], int(z["char"].get("level") or 1)), "capacity_max": {a: attr.get(a, 0) // 5 if z["calculated"]["attributes_known"] else None for a in capacity},  # in the game: Str 54 → 10, Dex 42 → 8, Int 56 → 11
            "gem_mode": STATUS["gem_mode"], "target": STATUS["gem_target"], "changed": d.get("changed")}


_TIER = re.compile(r"\s+(?:I|II|III|IV|V)$")


def gem_norm(name: str) -> str:
    """For the comparison with the guide: without tier and “Support”, in lower case. “Rapid Casting I” = “Rapid Casting”, “Spectre: Quill Crab” = “Spectre”."""
    return _TIER.sub("", re.sub(r"\s+Support$|: .*$", "", (name or "").strip())).lower()


def gem_tier(name: str) -> int:
    """Rapid Casting II → 2. Without a number it is the only one, or the first."""
    return ("I", "II", "III", "IV", "V").index(m[0].strip()) + 1 if (m := _TIER.search(name or "")) else 1


def advised(name: str, own: str | None) -> dict:
    """A support the game recommends. A higher tier of it is there as well, for a lower one the page says which you have."""
    has = bool(own) and gem_tier(own) >= gem_tier(name)
    return {"name": name, "has": has, **({"yours": own} if own and not has else {})}


def read_guide_gem_file() -> dict:
    return read_json(C.guide_gems, {"acts": {}})


CAMPAIGN_BACKWARDS = build_file.CAMPAIGN[::-1]


def guide_keys(act: int) -> list[str]:
    """Where to look for guide data: the act, the earlier acts, then your final target and the final tree (build files for the endgame or the whole build)."""
    status = tree.read(C.tree)
    final = list(dict.fromkeys([tree.final_target_key(status), "final"]))
    if act > 6:
        return final + CAMPAIGN_BACKWARDS
    # A guide with a tree for this act but without gems or gear says nothing about them. What it wants in the endgame would be wrong here
    return CAMPAIGN_BACKWARDS[6 - int(act):] + ([] if tree.active_target_key(status, act) == tree.key_for_act(act) else final)


def guide_name(key: str) -> str:
    """Name of your own target, otherwise empty: acts and the endgame are named by the interface."""
    return tree.target_name(tree.read(C.tree), key) if tree.is_own(key) else ""


def guide_label(key: str) -> str:
    """What messages and the AI call it: the act, the endgame or the name of your own target."""
    return tree.quoted_name(tree.read(C.tree), key) if tree.is_own(key) else "Endgame" if key == "final" else f"Act {key}"


def guide_gems_for(act: int) -> tuple[str | None, dict | None]:
    """Guide gems of the act, otherwise of the last earlier act that has some."""
    acts = read_guide_gem_file().get("acts", {})
    return next(((a, acts[a]) for a in guide_keys(act) if a in acts), (None, None))


def guide_comparison(groups: list[dict], act: int, level: int) -> dict:
    a, g = guide_gems_for(act)
    if not g:
        return {"act": None}
    own = {gem_norm(x["name"]): x for x in groups}
    skills, missing_skills, later = {}, [], {}
    for gs in g.get("skills", []):
        if not build_file.applies(gs.get("levels"), level):
            if level < gs["levels"][0]:
                later[gs["skill"]] = min(gs["levels"][0], later.get(gs["skill"], 999))
            continue
        if gs.get("note") and not gs.get("supports") and not gs.get("contains"):
            if gem_norm(gs["skill"]) not in own:
                missing_skills.append(gs["skill"])
            continue  # the supports are only there as text
        n = gem_norm(gs["skill"])
        expected = {gem_norm(s): s for s in gs.get("supports", []) if build_file.applies(gs.get("support_levels", {}).get(s), level)}
        inside = [own.get(gem_norm(c["skill"])) for c in gs.get("contains", []) if build_file.applies(c.get("levels"), level)]
        missing_skills += [c["skill"] for c in gs.get("contains", []) if build_file.applies(c.get("levels"), level) and gem_norm(c["skill"]) not in own]
        x = own.get(n)
        if not x:
            missing_skills.append(gs["skill"])
            continue
        # A skill inside a meta gem is recorded as a skill of its own, the supports can be with either of them
        actual = {gem_norm(s["name"]): s["name"] for y in [x, *filter(None, inside)] for s in y["supports"]}
        # The app knows every skill once. If the guide has one twice for this level, the last one counts everywhere
        skills[x["name"]] = {"skill": x["name"], "missing": [expected[k] for k in expected if k not in actual], "extra": [actual[k] for k in actual if k not in expected]}
    return {"act": a, "name": guide_name(a), "source": g.get("source"), "status": g.get("status"), "skills": list(skills.values()),
            "missing_skills": list(dict.fromkeys(missing_skills)), "notes": g.get("notes") or "", "description": g.get("description") or "",
            "later": [{"skill": n, "level": v} for n, v in sorted(later.items(), key=lambda x: x[1]) if n not in {s["skill"] for s in g["skills"] if build_file.applies(s.get("levels"), level)}],
            "hints": [{"skill": s["skill"], "text": s["note"]} for s in g.get("skills", []) if s.get("note") and build_file.applies(s.get("levels"), level)]}


def act_of_picture(d: dict, act: int | None) -> int:
    """The act a picture of the guide is for: the one that is chosen on it, otherwise yours."""
    m = re.search(r"[1-6]", str(d.get("act_in_picture") or ""))
    return int(m[0]) if m else int(act or read_char().get("act") or 1)


def read_guide_gems(act: int | None, picture: dict) -> dict:
    """The AI reads the list of gems from a screenshot of the guide (skill gems of an act)."""
    here, target = C.dir, C.images / "_guide_gems.png"
    source = take_picture(picture, target)
    prompt = (
        "The picture should show the skill gems of a build guide for Path of Exile 2 "
        "(skill gems with their support gems, often for a certain act). "
        "Answer only with a JSON object, without any text before or after it:\n"
        '{"is_gem_list": true, "act_in_picture": null, "skills": [{"skill": "Entangle", "supports": ["Rapid Casting"]}], '
        '"notes": ""}\n'
        "Names exactly as in the picture. Leave out names you cannot read, do not make anything up. act_in_picture: a number if a tab "
        "for an act (e.g. “Act 3”) is clearly selected, otherwise null. If it is not a list of gems, is_gem_list = false."
    )
    r = ask_ai(prompt, system="You read names of gems from a screenshot and answer only with JSON.", image=target, json_answer=True)
    if not (d := json_of(r["answer"])):
        raise RuntimeError("The AI did not deliver anything: " + r["answer"][:200])
    skills = [{"skill": names[0], "supports": texts_of(s.get("supports"))} for s in objects_of(d.get("skills")) if (names := texts_of(s.get("skill")))]
    if not d.get("is_gem_list") or not skills:
        raise RuntimeError("No gem list recognised in the image.")
    a = act_of_picture(d, act)
    entry = {"skills": skills, "notes": shortened(d.get("notes"), 300), "source": source, "status": now()}
    with LOCK:
        still(here)
        key = guide_keys(a)[0]  # where the app looks first: in the endgame that is your final target
        gg = read_guide_gem_file()
        gg.setdefault("acts", {})[key] = entry
        write_json(C.guide_gems, gg)
    add_to_history(f"Guide gems for {guide_label(key)} read in: " + ", ".join(s["skill"] for s in entry["skills"][:8]))
    return {**skills_answer(), "read_in": {"act": key, "name": guide_name(key), "amount": len(entry["skills"])}}


def guide_sets(char: dict) -> list[int]:
    """The second and third weapon set, if the guide has something for them at this level."""
    try:
        g, level = guide_gear_for(int(char.get("act") or 1)), int(char.get("level") or 1)
        named = {translation.english(x["slot"]) for x in (g or {}).get("slots", []) if build_file.applies(x.get("levels"), level)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):  # only an addition to the comparison
        return []
    return [n for n, slots in poeitem.WEAPON_SETS.items() if n > 1 and any(poeitem.SLOT_LABEL[s] in named for s in slots)]


def guide_gear_for(act: int) -> dict | None:
    """Guide gear for the act (keys as in the passive tree: 1–4, “5” = acts 5 & 6), otherwise that of the last earlier one."""
    acts = read_json(C.guide_gear, {"acts": {}}).get("acts", {})
    level = int(read_char().get("level") or 1)
    return next(({"act": a, "name": guide_name(a), **acts[a], "slots": build_file.current(acts[a].get("slots", []), level)} for a in guide_keys(act) if a in acts), None)


def guide_gear_text(act: int) -> str:
    g = guide_gear_for(act)
    if not g:
        return "Not read in."
    return (f"According to the guide for {guide_label(g['act'])}:\n" +
            "\n".join(f"- {translation.english(s['slot'])}{build_file.span(s.get('levels'))}: {s.get('item') or '?'}" + (f" — {', '.join(s['values'])}" if s.get("values") else "") + (f"; optional: {', '.join(s['optional'])}" if s.get("optional") else "") + (f" ({' '.join(s['note'].split())})" if s.get("note") else "")
                      for s in g.get("slots", [])) + (f"\nNotes: {g['notes']}" if g.get("notes") else ""))


def read_guide_gear(act: int | None, picture: dict) -> dict:
    """The AI reads the recommended gear from a screenshot of the guide (section Equipment of an act)."""
    here, target = C.dir, C.images / "_guide_gear.png"
    source = take_picture(picture, target)
    prompt = (
        "The picture should show the recommended gear of a build guide for Path of Exile 2 "
        "(slots with an item type or unique and the wanted mods, often for one act). "
        "Answer only with a JSON object, without any text before or after it:\n"
        '{"is_gear": true, "act_in_picture": null, "slots": [{"slot": "Weapon", "item": "Rare Staff", '
        '"values": ["+Level of all Physical Spell Skills", "Spell Damage"]}], "notes": ""}\n'
        "Slots: Weapon, Offhand, Helmet, Body Armour, Gloves, Boots, Belt, Amulet, Ring, Charm, Flask. If the guide shows a second weapon set "
        "(weapon swap), its slots are “Weapon (set 2)” and “Offhand (set 2)”. Item and "
        "values as in the picture. Do not make anything up, leave out what you cannot read. act_in_picture: a number if a tab for an act is "
        "clearly selected (5 for a shared tab “Acts 5 & 6”), otherwise null. No gear in the picture: "
        "is_gear = false."
    )
    r = ask_ai(prompt, system="You read gear from a screenshot and answer only with JSON.", image=target, json_answer=True)
    if not (d := json_of(r["answer"])):
        raise RuntimeError("The AI did not deliver anything: " + r["answer"][:200])
    slots = [{"slot": names[0], "item": str(s.get("item") or "").strip(), "values": texts_of(s.get("values"))[:8]} for s in objects_of(d.get("slots")) if (names := texts_of(s.get("slot")))]
    if not d.get("is_gear") or not slots:
        raise RuntimeError("No gear recognised in the image.")
    a = act_of_picture(d, act)
    entry = {"slots": slots, "notes": shortened(d.get("notes"), 300), "source": source, "status": now()}
    with LOCK:
        still(here)
        key = guide_keys(a)[0]  # where the app looks first: in the endgame that is your final target
        gg = read_json(C.guide_gear, {"acts": {}})
        gg.setdefault("acts", {})[key] = entry
        write_json(C.guide_gear, gg)
    add_to_history(f"Guide gear for {guide_label(key)} read in ({len(entry['slots'])} slots)")
    return {"guide_gear": guide_gear_for(int(read_char().get("act") or 1)), "read_in": {"act": key, "name": guide_name(key), "amount": len(entry["slots"])}}


# --- Build files of the build planner in the game ---------------------------------------------------

BUILD_PARTS = ("tree", "skills", "gear")


def build_folder() -> Path:
    return game_folder() / "BuildPlanner"


def build_files() -> dict:
    """Files in the folder of the game, and the last import for “Undo”."""
    folder = build_folder()
    found = sorted((p for p in folder.glob("*.build") if p.is_file()), key=lambda p: p.name.lower()) if folder.is_dir() else []
    last = read_json(C.before_build, {})
    return {"files": [{"id": screenshot_id(p), "name": p.stem, "time": f"{datetime.fromtimestamp(p.stat().st_mtime):{_TIME_FORMAT}}"} for p in found[:60]],
            "last": {"time": last["time"], "files": last["files"]} if last else None}


def read_build_files(chosen: list[dict]) -> list[dict]:
    """Content of the chosen files. chosen: {"id"} from the folder of the game or {"name", "text"}, each with the "target" you have set."""
    texts = []
    for c in chosen[:40]:
        if c.get("id"):
            p = next((p for p in build_folder().glob("*.build") if screenshot_id(p) == c["id"]), None)
            if not p:
                raise RuntimeError("This file is not there any more.")
            texts.append((p.stem, p.read_text(encoding="utf-8", errors="replace"), c))
        else:
            texts.append((Path(str(c.get("name") or "")).stem[:120], str(c.get("text") or ""), c))
    raw = []
    for name, text, c in texts:
        try:
            raw.append((name, build_file.load(text), c))
        except RuntimeError as e:
            raise RuntimeError(f"{name}: {e}") from e
    tree.node_ids()  # in the setup of the first character the tree is not there yet: this loads it
    gems, bases = gamedata.names([i for _, d, _ in raw for i in build_file.gem_ids(d)])
    own_class, own_asc = tree.find_class(read_char().get("class", ""))
    suggested = build_file.suggest([(d, build_file.plain(d.get("name"), 120), name) for name, d, _ in raw])
    out = []
    for (name, d, c), suggestion in zip(raw, suggested):
        class_, asc = build_file.class_of(d, own_class)
        t = build_file.passives(d, class_, asc or own_asc)
        skills, unknown = build_file.skills(d, gems)
        title = build_file.plain(d.get("name"), 120) or name
        target = str(c.get("target") or suggestion)
        if target != "skip" and not re.fullmatch(r"level:(?:[1-9]\d?|100)", target) and any(k not in tree.TARGET_NAMES for k in target.split(",")):
            target = "new"
        infos = []
        if class_ and own_class and class_["name"] != own_class["name"]:
            infos.append(f"This build is for the class {class_['name']}, your character is a {own_class['name']}.")
        if t and t["leftover"]:
            infos.append(f"Left out, because they are only left over in the file and not part of the tree: attribute nodes ({t['leftover']})")
        if t and t["open_attributes"]:
            infos.append(f"The file does not say which attribute the attribute nodes should give ({t['open_attributes']} in this tree).")
        if t and t["loose"]:
            infos.append(f"Not connected to the start: {', '.join(dict.fromkeys(t['loose'][:12]))} ({len(t['loose'])} in total). The file may be from an older version of the game.")
        if t and t["instilled"]:
            infos.append(f"Left out, because they are not connected to the tree and probably come from an amulet: {', '.join(t['instilled'])}")
        if t and t["third"]:
            infos.append(f"The app does not know passive points of a third weapon set. Left out: {t['third']}")
        if not t:
            infos.append("There is no passive tree in this file. Use a screenshot of the guide for it.")
        if t and t["unknown"]:
            infos.append(f"Unknown passives, skipped: {', '.join(t['unknown'][:8])}")
        if unknown:
            infos.append(f"Unknown gems, skipped: {', '.join(unknown[:8])}")
        if skills and all(s.get("note") and not s["supports"] for s in skills):
            infos.append("The supports are only there as text. The app shows the text, but cannot compare it with your gems.")
        link = str(d.get("link") or "")[:300]
        out.append({"name": title, "file": name, "author": build_file.plain(d.get("author"), 60), "link": link if re.match(r"https?://", link) else "",
                    "description": build_file.plain(d.get("description"), 4000), "ascendancy": asc["name"] if asc else "", "target": target,
                    "tree": t, "skills": skills, "gear": build_file.gear(d, bases), "infos": infos})
    return out


def build_plan(builds: list[dict]) -> tuple[list[tuple[dict, list[str]]], list[str]]:
    """What goes where: [(build, targets)], and the targets that give way. Files for different levels (“level:31”) become one build, which
    changes with your level. It takes the place of the final tree, and of the acts if it starts in the campaign: the app uses it for every act without a target."""
    parts = [(int(b["target"][6:]), b) for b in builds if b["target"].startswith("level:")]
    plan = [(b, b["target"].split(",")) for b in builds if b["target"] != "skip" and not b["target"].startswith("level:")]
    if parts:
        plan.append((build_file.combine(parts, int(read_char().get("level") or 1)), ["final"]))
    taken = [k for _, keys in plan for k in keys if k != "new"]
    give_way = build_file.CAMPAIGN if parts and min(a for a, _ in parts) < build_file.CAMPAIGN_LEVEL else []
    if len({a for a, _ in parts}) != len(parts) or len(taken) != len(set(taken)) or set(taken) & set(give_way):
        raise RuntimeError("Two files have the same target. Please choose a different one for each file.")
    return plan, give_way


def check_build_files(chosen: list[dict]) -> dict:
    """What would be read in, and what is there now. Changes nothing."""
    builds = read_build_files(chosen)
    status, gems, gear = tree.read(C.tree), read_guide_gem_file().get("acts", {}), read_json(C.guide_gear, {"acts": {}}).get("acts", {})
    plan, give_way = build_plan(builds)

    def there_now(b: dict, keys: list[str]) -> dict:
        out = {}
        for part, there, field, new in (("tree", {**status["targets"], "final": status["target"]}, "nodes", (b["tree"] or {}).get("nodes")),
                                        ("skills", gems, "skills", b["skills"]), ("gear", gear, "slots", b["gear"])):
            old = [there[k] for k in keys + give_way * (keys == ["final"]) if there.get(k, {}).get(field)]
            if old and new:
                same = len(old) == len(keys) and all(list(o[field]) == list(new) if part != "tree" else set(o[field]) == set(new) and o.get("levels", {}) == b["tree"]["levels"] for o in old)
                out[part] = {"amount": len(old[-1][field]) if part == "tree" else len({x.get("skill") or x.get("slot") for x in old[-1][field]}), "source": old[-1].get("source") or "", "same": same}
        return out
    parts = {id(b): there_now(b, keys) for b, keys in plan if keys[0] in tree.TARGET_NAMES}
    combined = next((there_now(b, keys) for b, keys in plan if not any(b is x for x in builds)), {})
    out = []
    for b in builds:
        t = b["tree"]
        out.append({**b, "now": combined if b["target"].startswith("level:") else parts.get(id(b), {}), "tree": t and {
            "amount": len(t["nodes"]), "notables": t["notables"]}})
    return {"builds": out, "give_way": bool(give_way)}


def import_build_files(chosen: list[dict], parts: list[str]) -> dict:
    """Stores the files as target trees, guide gems and guide gear. The previous state is kept for “Undo”."""
    builds = [b for b in read_build_files(chosen) if b["target"] != "skip"]  # may load the names of the gems
    with LOCK, all_or_nothing(C.tree, C.guide_gems, C.guide_gear, C.before_build, C.history):
        plan, give_way = build_plan(builds)
        status, gems, gear = tree.read(C.tree), read_guide_gem_file(), read_json(C.guide_gear, {"acts": {}})
        before, after = {p: {} for p in BUILD_PARTS}, {p: {} for p in BUILD_PARTS}
        places = {"tree": status["targets"], "skills": gems.setdefault("acts", {}), "gear": gear.setdefault("acts", {})}
        for b, keys in plan:
            source = f"Build file {b['name']}"
            for k in keys:
                name = None
                if k == "new":  # a target of its own needs a tree
                    if "tree" not in parts or not b["tree"]:
                        continue
                    k, name = "e-" + secrets.token_hex(3), b["name"][:40]
                if "tree" in parts and b["tree"] and b["tree"]["nodes"]:
                    old = status["target"] if k == "final" else status["targets"].get(k)
                    # The attributes you have chosen stay where the file does not say anything
                    kn, at = tree.check(b["tree"]["nodes"], {**((old or {}).get("attributes") or {}), **b["tree"]["attributes"]})
                    entry = {"nodes": kn, "attributes": at, "changed": now(), "source": source, **({"name": name} if name else {}),
                             **{f: b["tree"][f] for f in tree.GUIDE_FIELDS if b["tree"][f]}}
                    if k == "final":
                        status["target"] = entry
                    else:
                        status["targets"][k] = entry
                    before["tree"][k], after["tree"][k] = old, entry
                for part, field in (("skills", "skills"), ("gear", "slots")):
                    if part in parts and b[part]:
                        entry = {field: b[part], "notes": "", "source": source, "status": now()}
                        if part == "skills":
                            entry.update({"description": b["description"]} if b["description"] else {}, **({} if b["tree"] else {"no_tree": True}))
                        before[part][k], after[part][k] = places[part].get(k), entry
                        places[part][k] = entry
        for part in BUILD_PARTS:
            for k in give_way if after[part] else []:
                if k in places[part]:
                    before[part][k], after[part][k] = places[part].pop(k), None
        if not any(after.values()):
            raise RuntimeError("There is nothing to read in.")
        write_json(C.before_build, {"time": now(), "files": [b["name"] for b in builds], "before": before, "after": after})
        _write_guide(status, gems, gear, after)
        add_to_history(f"Build files read in: {', '.join(b['name'] for b in builds)}")
    return {**build_files(), "text": build_file.as_text(builds), "link": next((b["link"] for b in builds if b["link"]), "")}


def _write_guide(status: dict, gems: dict, gear: dict, changed: dict) -> None:
    for part, file, d in (("tree", C.tree, status), ("skills", C.guide_gems, gems), ("gear", C.guide_gear, gear)):
        if changed[part]:
            write_json(file, d)


def undo_build_files() -> dict:
    """Puts back what the last import replaced. Whatever you have changed since then stays."""
    with LOCK, all_or_nothing(C.tree, C.guide_gems, C.guide_gear, C.before_build, C.history):
        last = read_json(C.before_build, {})
        if not last:
            raise RuntimeError("There is nothing to undo.")
        status, gems, gear = tree.read(C.tree), read_guide_gem_file(), read_json(C.guide_gear, {"acts": {}})
        kept, undone = [], {p: {} for p in BUILD_PARTS}
        for part, d in (("tree", status["targets"]), ("skills", gems.setdefault("acts", {})), ("gear", gear.setdefault("acts", {}))):
            for k, old in last["before"][part].items():
                final_tree = part == "tree" and k == "final"
                there = status["target"] if final_tree else d.get(k)
                if there != last["after"][part][k]:
                    kept.append(tree.quoted_name(status, k))
                    continue
                undone[part][k] = True
                if final_tree:
                    status["target"] = old
                elif old is None:
                    del d[k]
                    if part == "tree" and status.get("final_target") == k:
                        status["final_target"] = "final"
                else:
                    d[k] = old
        _write_guide(status, gems, gear, undone)
        C.before_build.unlink(missing_ok=True)
        add_to_history(f"Build files undone: {', '.join(last['files'])}")
    return {**build_files(), "kept": list(dict.fromkeys(kept))}


# --- Export codes of Path of Building 2 -----------------------------------------------------------

def pob_last() -> dict:
    """The last import for “Undo”, and the sites whose links can be opened."""
    last = read_json(C.before_code, {})
    return {"last": {"time": last["time"], "title": last["title"]} if last else None, "sites": list(pob_code.SITES)}


def read_pob_code(d: dict) -> dict:
    """The parts of a code that are chosen, in the words of the app. d: {"code", "item_set", "skill_set", "tree"}, without a choice it is the active one."""
    code = pob_code.read(str(d.get("code") or ""))
    if pob_code.is_empty(code):
        raise RuntimeError("This build is empty: no items, no gems and no passives. Import your character in Path of Building 2 first (“Passive Tree and Jewels” and “Items and Skills”), then generate and copy the code again.")

    def chosen(key: str, found: str) -> dict | None:
        return next((x for x in code[found] if x["id"] == str(d.get(key))), code[found][0] if code[found] else None)
    item_set, skill_set, tree_ = chosen("item_set", "item_sets"), chosen("skill_set", "skill_sets"), chosen("tree", "trees")
    infos, gear, left, passives, quests = [], {}, [], None, {}
    if item_set and item_set["slots"]:
        bases = gamedata.base_values(pob_code.base_names(code))
        if any(b["class"] == "UtilityFlask" for x in code["items"].values() for b in pob_code.find_bases(pob_code.title_of(x), "Magic", bases, None)):
            bases = {**bases, **{n: [{**b, "effect": e} for b in bases[n]] for n, e in gamedata.charm_effects().items() if n in bases}}
        gear, left = pob_code.gear(code, item_set, bases)
        for x in gear.values():
            x["text"] = x["text"] and gamedata.with_tiers(x["text"])
    names, _ = gamedata.names(pob_code.gem_ids(skill_set)) if skill_set and skill_set["groups"] else ({}, None)
    skills = pob_code.skills(code, skill_set, names, item_set["slots"].get("Weapon 1") if item_set else None)
    own_class, own_asc = class_parts(read_char())
    if code["class"] and own_class and code["class"] != own_class:
        infos.append(f"This build is for the class {code['class']}, your character is a {own_class}.")
    if tree_ and (t := pob_code.passives(tree_))["nodes"]:
        if not tree.VERSION.startswith(t["version"] + "."):
            infos.append(f"The passive tree in the code is from version {t['version']} of the game, the app uses {tree.VERSION}. It is left out.")
        else:
            quests = pob_code.quests(tree_)
            try:
                nodes, attributes = tree.check(t["nodes"], t["attributes"])
                K = tree.compact()["nodes"]
                if t["third"]:
                    infos.append(f"The app does not know passive points of a third weapon set. Left out: {len(t['third'])}")
                passives = nodes and {"nodes": nodes, "attributes": attributes, "open": sum(K[k]["t"] == "attribute" and k not in attributes for k in nodes)}
            except (OSError, ValueError, KeyError) as e:
                translation.report(f"The data of the passive tree could not be loaded: {e}")
                infos.append(f"The data of the passive tree could not be loaded: {trouble.text(e, 'GitHub')}")
    if "ring3" in gear and "ring3" not in poeitem.ring_slots() and not gives_ring_slot((passives or {}).get("nodes") or ()):
        left.append(f"{gear.pop('ring3')['name']} (Ring 3)")
    if left:
        infos.append(f"Not taken over, the app has no place for: {', '.join(left)}")
    if n := pob_code.jewels(code, tree_):
        infos.append(f"The app does not record jewels. Left out: {n}")
    if gear and not gamedata.data().get("pages"):
        infos.append("The tiers of the modifiers are added by themselves as soon as the game data are loaded.")
    if skills["unknown"]:
        infos.append(f"Unknown gems, skipped: {', '.join(skills['unknown'][:8])}")
    if skills["off"]:
        infos.append(f"Switched off in Path of Building 2 and left out: {', '.join(skills['off'][:12])}")
    if not gear and not skills["skills"] and not passives:
        raise RuntimeError("There is nothing in this build that the app can read.")
    if passives and passives["open"]:
        infos.append(f"The code does not say which attribute the attribute nodes give ({passives['open']} in this tree).")
    values = pob_code.panel(code)
    if values:
        gamedata.monsters(load=True)  # for armour and evasion in per cent
    if values and tree_ and pob_code.passives(tree_)["version"] and not tree.VERSION.startswith(pob_code.passives(tree_)["version"] + "."):
        values = None  # calculated with the rules of an older version of the game
    return {"code": code, "gear": gear, "skills": skills, "passives": passives, "infos": infos, "quests": quests, "values": values, "values_problem": pob_values_problem(code, item_set, skill_set, tree_).get("problem"),
            "chosen": {"item_set": (item_set or {}).get("id"), "skill_set": (skill_set or {}).get("id"), "tree": (tree_ or {}).get("id")}}


def no_tier(item: dict | None) -> bool:
    """Whether the tier of a modifier is missing on this rare item, and will not come by itself."""
    return bool(item and gamedata.data().get("pages")) and item["rarity"] == "Rare" and any(m["kind"] in ("prefix", "suffix") and not m["tier"] for m in item["mods"])


def pob_values_problem(code: dict, *sets) -> dict:
    """Why the values of a code are not the ones of the character panel, although it has some."""
    if not all(x is None or x["active"] for x in sets):
        return {"problem": "Path of Building 2 has only calculated them for the sets that are active there."}
    if code["weapon_set"] != 1:
        return {"problem": f"They are for weapon set {code['weapon_set']}. Choose set 1 in Path of Building 2, then generate and copy the code again."}
    if code["switched_on"]:
        return {"problem": "A flask or charm is switched on in Path of Building 2, so they are higher than in the game. Switch it off there, then generate and copy the code again."}
    return {}


def has_reward(q: dict, pick: str | None) -> bool:
    """Whether this quest is ticked off with this reward. If you only ticked it, it has the one of your guide (campaign.apply_choices)."""
    return bool(q.get("done")) and (not pick or q.get("pick") == pick)


def own_gems() -> tuple[dict, dict]:
    """The recorded skills and all recorded supports by their name."""
    d = read_skills()
    return {s["name"]: s for s in d["skills"]}, {x["name"]: x for g in gem_groups(d) for x in g["supports"]}


def is_gem(info: dict, s: dict) -> bool:
    """Whether a skill gem you have recorded is the one of the code. info: from gem_data(), {} without one. Old codes do not say whether it is corrupted."""
    return (info.get("level"), info.get("quality") or 0) == (s["level"], s["quality"]) and s.get("corrupted") in (None, bool(info.get("corrupted")))


def check_pob_code(d: dict) -> dict:
    """What is in the code and what it would replace. Changes nothing. Instead of the code it can be a link, then the answer contains the code."""
    link = str(d.get("code") or "")
    if pob_code.is_link(link):
        d = {**d, "code": pob_code.fetch(link)}
    r, (equip, _), (skills, _), char = read_pob_code(d), read_gear(), own_gems(), with_enchants(read_char())
    items = []
    for slot, x in r["gear"].items():
        item, worn = poeitem.parse(x["text"]) if x["text"] else None, equip.get(slot)
        items.append({"slot": slot, "label": poeitem.SLOT_LABEL[slot], "title": x["name"], "item": gamedata.enrich(item), "unread": x["unread"], "problem": x["problem"],
                      "now": worn["name"] if worn else None, "same": (same := pob_code.alike(item, worn)),
                      "no_tier": no_tier(worn if same else item)})
    gems = []
    for s in r["skills"]["skills"]:
        old = skills.get(s["name"])
        info = gem_data(old["text"]) if old and old.get("text") else {}
        gems.append({**s, "now": bool(old), "same": bool(old) and [x["name"] for x in old["supports"]] == s["supports"] and is_gem(info, s)})
    p, current = r["passives"], tree.read(C.tree)["current"] if r["passives"] else {}
    own_class, own_asc = class_parts(char)
    c = r["code"]
    values = None
    if v := r["values"]:
        own = poeitem.calculate(equip, {**char, "act": v["place_act"]}) if char.get("sync") else None
        now_ = {**own["attributes"], **{k: own[f"{k}_estimated"] for k in ("life", "es", "mana", "spirit")}, **{e: x["uncapped"] for e, x in own["resi"].items()}} if own else {}
        rows = [{"key": k, "value": x, "now": now_.get(k)} for k, x in {**{k: v[k] for k in pob_code.PANEL}, **v["resi_uncapped"]}.items()]
        values = {"rows": rows, "same": bool(own) and all(x["value"] == x["now"] for x in rows), "problem": r["values_problem"], "armour": v.get("armour"), "evasion": v.get("evasion"),
                  **gamedata.defence(v.get("armour"), v.get("evasion"), v["level"])}
    known_quests = {q["id"]: q for q in campaign.apply_choices(char.get("quests") or [], read(C.guide), translation.english)[0]}  # with the guide, as everywhere else: it settles the rewards you have not chosen yourself
    quests = [{"name": q["name"], "reward": next((o["reward"] for o in campaign.CHOICES.get(i) or [] if o["key"] == pick), q["reward"]), "same": has_reward(q, pick)}
              for i, pick in r["quests"].items() if (q := known_quests.get(i))]
    # Passive points and unlocked crafting are not in the code. Only worth a hint for a character whose quests are read for the first time
    open_quests = [q["name"].split(" (")[0] for i, q in known_quests.items() if not q.get("done") and i not in pob_code.QUESTS.values() and not i.startswith("trial")
                   and q.get("act", 99) <= int(char.get("act") or 1)] if any(not q["same"] for q in quests) else []
    known = {k["name"]: k["ascendancies"] for k in class_list()} if c["class"] else {}
    who = {"level": c["level"], "class": c["class"] if c["class"] in known else "", "ascendancy": c["ascendancy"] if c["ascendancy"] in known.get(c["class"], []) else "", "act": pob_code.act_of(c),
           "now": {"level": int(char.get("level") or 1), "class": own_class, "ascendancy": own_asc}, "level_stays": level_stays(c, char)}
    return {**({"code": d["code"]} if pob_code.is_link(link) else {}), "sets": {k: [{"id": x["id"], "title": x["title"], "active": x["active"]} for x in c[f]] for k, f in (("item_set", "item_sets"), ("skill_set", "skill_sets"), ("tree", "trees"))},
            "chosen": r["chosen"], "items": items, "missing": [{"label": poeitem.SLOT_LABEL[s], "now": equip[s]["name"]} for s in poeitem.WORN_SLOTS if equip.get(s) and s not in r["gear"]],
            "skills": gems, "weapon_supports": r["skills"]["weapon"], "missing_skills": [n for n in skills if n not in {s["name"] for s in gems}] if gems else [],
            "passives": p and {"amount": len(p["nodes"]), "now": len(current["nodes"]), "same": p["nodes"] == current["nodes"]}, "who": who if c["level"] or who["class"] else None,
            "values": values, "quests": quests, "open_quests": open_quests, "infos": r["infos"]}


class all_or_nothing:
    """If something goes wrong in between, for example because the disk is full or another program has a file open, these files get their old content back.
    They are copied before: on a full disk there is no space left to write them again. One of these must not run inside another."""

    def __init__(self, *files: Path):
        self.copies = {p: p.with_name(p.name + ".old") for p in files}

    def __enter__(self):
        try:
            for p, copy in self.copies.items():
                copy.unlink(missing_ok=True)
                if translation.exists(p):
                    translation.patiently(shutil.copy2, p, copy)
        except OSError:
            self._remove(self.copies.values())
            raise

    def __exit__(self, kind, *_):
        done = []
        for p, copy in self.copies.items():
            try:
                if kind and not copy.exists():
                    p.unlink(missing_ok=True)
                elif kind and (not translation.exists(p) or translation.read_bytes(p) != copy.read_bytes()):
                    translation.patiently(os.replace, copy, p)
                done.append(copy)
            except OSError as e:
                kept = p.with_name(f"{p.name}.{datetime.now():%Y-%m-%d_%H%M%S}.old")
                try:
                    copy.rename(kept)  # the next action would replace it
                except OSError:
                    kept = copy
                translation.report(f"{p.name} could not be restored, the old content is in {kept.name}: {e}")
        self._remove(done)
        return False

    @staticmethod
    def _remove(copies) -> None:
        for copy in copies:
            try:
                copy.unlink(missing_ok=True)
            except OSError:  # another program looks at it, the next action removes it
                pass


def worn_text(raw: dict, slot: str) -> str:
    """The text of a slot, also if it is the weapon of the first set."""
    return raw.get(slot.rstrip("23") if raw.get(slot) == poeitem.SAME else slot) or ""


def import_pob_code(d: dict) -> dict:
    """Takes over the chosen parts: {"slots": [slots], "skills", "passives", "quests", "values", "who": yes or no}. The previous state is kept for “Undo”."""
    r = read_pob_code(d)  # may load the names of the gems and the passive tree
    with LOCK, all_or_nothing(C.gear, C.skills, C.character, C.tree, C.before_code, C.history, archive_file()):
        done = _import_pob_code(r, d.get("parts") or {})
        for kind, n in done.items():
            if kind == "gear":
                add_to_history(f"Items read from Path of Building 2: {n}")
            elif kind == "skills":
                add_to_history(f"Skills read from Path of Building 2: {n}")
            elif kind == "who":
                add_to_history("Level and class read from Path of Building 2.")
            elif kind == "quests":
                add_to_history(f"Quest rewards read from Path of Building 2: {n}")
            elif kind == "values":
                add_to_history(f"Character panel read from Path of Building 2: level {r['values']['level']}, {r['values']['life']} Life.")
    if "skills" in done:
        load_missing_supports()
    if "values" in done:
        remember_sync()
    return {**pob_last(), "done": list(done)}


def level_stays(code: dict, char: dict) -> bool:
    """The code can be older than the character, whose level the game log knows. Only for another class the lower level is meant."""
    return code["level"] < int(char.get("level") or 1) and code["class"] in ("", class_parts(char)[0])


def _import_pob_code(r: dict, parts: dict) -> dict[str, int]:
    before: dict = {"gear": {}, "skills": {}, "who": {}, "quests": read_char().get("quests")}
    after: dict = {"gear": {}, "skills": {}, "who": {}}
    done = {}

    def write_char(char: dict, change: dict) -> int:
        """Writes these keys and remembers what was there."""
        change = {k: v for k, v in change.items() if char.get(k) != v}
        before["who"].update({k: char[k] for k in change if k in char and k not in after["who"]})
        after["who"].update(change)
        if change:
            write_json(C.character, {**char, **change})
        return len(change)
    wanted = [s for s in parts.get("slots") or [] if (r["gear"].get(s) or {}).get("text")]
    if "ring3" in wanted and "ring3" not in poeitem.ring_slots() and not parts.get("passives"):
        raise RuntimeError("Ring 3 only has a slot together with the passives of the code. Take them over as well, or leave out this ring.")
    equip, raw = read_gear()
    new = {}
    for slot in wanted:
        x, item = r["gear"][slot], poeitem.parse(r["gear"][slot]["text"])
        if pob_code.alike(item, equip.get(slot)):
            continue  # the text of the game says more than the code
        # The same item can be in another slot now, for example the other ring. Its text says more as well
        new[slot] = next((worn_text(raw, s) for s, it in equip.items() if pob_code.alike(item, it)), x["text"])
        if x.get("same") and slot[:-1] in wanted:
            new[slot] = poeitem.SAME
    taken = len(new)
    for slot in poeitem.SET_SLOTS:  # “the same as in set 1” means the old weapon here
        if raw.get(slot) == poeitem.SAME and slot[:-1] in new and slot not in new:
            new[slot] = raw.get(slot[:-1]) or ""
    if new:
        old = set_slots(new)
        for hand, other in poeitem.WEAPON_SETS.values():  # the code has a two-handed weapon, and here is still a shield
            if hand in new and other not in wanted:
                old.update(empty_other_hand(hand))
        new.update({s: t for s in poeitem.SET_SLOTS + ["offhand"] if s not in new and (t := read_gear()[1].get(s) or "") != (raw.get(s) or "")})
        before["gear"], after["gear"] = {s: raw.get(s) or "" for s in new}, {s: t.strip() for s, t in new.items()}
        now_worn = read_gear()[1]
        still = {worn_text(now_worn, s) for s in now_worn}
        # One weapon in both sets is one item, two equal rings are two
        gone = {(s[:-1] if s in poeitem.SET_SLOTS else s, t): s for s, t in reversed(old.items()) if t and t not in still}
        entries = [(s, f"{now()} · {translation.ls(f'taken off ({poeitem.SLOT_LABEL[s]})')}", t) for (_, t), s in reversed(gone.items())]
        put_in_archive([e[1:] for e in entries])
        before["archive"] = [archive_file().name, entries]
        done["gear"] = taken
    if parts.get("skills") and (r["skills"]["skills"] or r["skills"]["weapon"]):
        g, (known, supports) = read_skills(), own_gems()
        # The same support can be in several skills. The one of this skill comes first, otherwise it would look like a change
        of = lambda name, own=(): next((x for x in own if x["name"] == name), None) or supports.get(name) or {"name": name, "text": pob_code.gem_text({"name": name}), "recorded": now()}  # noqa: E731
        for s in r["skills"]["skills"]:
            there = known.get(s["name"])
            info = gem_data(there["text"]) if there and there.get("text") else {}
            same = there and is_gem(info, s)
            entry = {"id": there["id"] if there else secrets.token_hex(4), "name": s["name"], "text": there["text"] if same else pob_code.gem_text(s, info.get("tags", "")),
                     "recorded": there["recorded"] if same else now(), "supports": [of(n, there["supports"] if there else ()) for n in s["supports"]]}
            if there == entry:
                continue
            before["skills"][s["name"]], after["skills"][s["name"]] = there, entry
            g["skills"] = [entry if x["name"] == s["name"] else x for x in g["skills"]] + ([] if there else [entry])
        if r["skills"]["weapon"] and [x["name"] for x in g["weapon"]["supports"]] != r["skills"]["weapon"]:
            before["weapon"] = g["weapon"]["supports"]
            after["weapon"] = g["weapon"]["supports"] = [of(n, g["weapon"]["supports"]) for n in r["skills"]["weapon"]]
        needs = None if r["values_problem"] or not r["values"] else {"skills": sorted(x["name"] for x in g["skills"]), "attributes": pob_code.gem_needs(r["code"], [i for x in r["gear"].values() if x["text"] and (i := poeitem.parse(x["text"]))])}
        if needs and any(not x["text"] for x in r["gear"].values()):
            needs = None  # the highest need could be the one of an item the app cannot read
        if needs != g.get("needs") and (needs or after["skills"]):
            before["needs"], after["needs"] = g.get("needs"), needs
            g.update(needs=needs) if needs else g.pop("needs", None)
        if after["skills"] or "weapon" in after or "needs" in after:
            before["changed"], g["changed"] = g.get("changed"), now()
            after["changed"] = g["changed"]
            write_json(C.skills, g)
            if after["skills"] or "weapon" in after:
                done["skills"] = len(after["skills"])
            else:
                done["needs"] = 1
    if parts.get("who"):
        char, c = read_char(), r["code"]
        change = {"level": c["level"]} if c["level"] and not level_stays(c, char) else {}
        classes = {k["name"]: k["ascendancies"] for k in class_list()}
        if c["class"] in classes:
            change["class"] = class_text(c["class"], c["ascendancy"] if c["ascendancy"] in classes[c["class"]] else "", (char.get("build") or {}).get("name") or "")
        if n := write_char(char, change):
            done["who"] = n
    if parts.get("passives") and r["passives"]:
        current, p = tree.read(C.tree)["current"], r["passives"]
        attributes = {**current.get("attributes", {}), **p["attributes"]}  # attributes you have chosen stay where the code says nothing
        if current["nodes"] != p["nodes"] or attributes != current.get("attributes", {}):
            save_tree("current", p["nodes"], attributes, source="Path of Building 2")  # also ticks the trials off whose points are set
            before["tree"], after["tree"] = current, tree.read(C.tree)["current"]
            done["passives"] = len(p["nodes"])
    if parts.get("quests") and r["quests"]:
        char = read_char()
        new_ones = campaign.apply_choices(char.get("quests") or [], read(C.guide), translation.english)[0]
        fresh = [q for q in new_ones if q["id"] in r["quests"] and not has_reward(q, r["quests"][q["id"]])]
        for q in fresh:
            q.update({"done": True, "done_at": q.get("done_at") or now()}, **({"pick": r["quests"][q["id"]]} if r["quests"][q["id"]] else {}))
        if fresh:
            write_json(C.character, {**char, "quests": campaign.apply_choices(new_ones, read(C.guide), translation.english)[0]})
            done["quests"] = len(fresh)
    if parts.get("values") and r["values"] and not r["values_problem"]:  # last, because gear and quests are taken off to get the base
        char, equip = read_char(), read_gear()[0]
        if missing := [s for s, x in r["gear"].items() if not pob_code.alike(poeitem.parse(x["text"]) if x["text"] else None, equip.get(s)) and s not in wanted
                       and (equip.get(s) or {}).get("name") != x["name"]]:
            raise RuntimeError(f"The character panel only fits together with the gear of the code. Missing: {', '.join(poeitem.SLOT_LABEL[s] for s in missing)}")
        own_level = int(char.get("level") or 1)
        changed = json.loads(json.dumps(char))
        sync_values(changed, {s: it for s, it in equip.items() if s in r["gear"]}, {**r["values"], "source": "Path of Building 2"})
        changed["level"] = max(own_level, changed["level"])  # the game log may be ahead of the code
        same = {k: v for k, v in (char.get("sync") or {}).items() if k != "time"} == {k: v for k, v in changed["sync"].items() if k != "time"}
        if n := 0 if same else write_char(char, {k: changed[k] for k in ("base_attributes", "other_resi", "sync", "level")}):
            done["values"] = n
    if read_char().get("quests") != before["quests"]:
        after["quests"] = read_char().get("quests")
    if not done:
        raise RuntimeError("Nothing has changed: everything you have chosen is the same already.")
    title = next((s["title"] for s in r["code"]["item_sets"] if s["id"] == r["chosen"]["item_set"]), "")
    write_json(C.before_code, {"time": now(), "title": title, "before": before, "after": after})
    return done


# --- Calculating with Path of Building 2 -----------------------------------------------------------

def _pob_changed() -> None:
    STATUS["pob_results"] = STATUS.get("pob_results", 0) + 1  # the page fetches the loot again


CALCULATOR = pob_calc.Calculator(_pob_changed, lambda text: translation.report(text))


def pob_settings() -> dict:
    s = ai._read().get("path_of_building")
    return {"on": False, "folder": "", "enemy": pob_calc.ENEMIES[0], "seen": "", **(s if isinstance(s, dict) else {})}


POB_NEWEST = {"version": "", "failed": False, "looking": False}


def look_for_pob() -> None:
    """The newest version of Path of Building 2. It says itself when there is one, but only to those who open it. Nothing is asked if the app does not calculate with it."""
    s = pob_settings()
    try:
        if not OFFLINE and s["on"] and pob_calc.find(s["folder"]):
            POB_NEWEST["looking"] = True
            POB_NEWEST.update(version=pob_calc.newest(), failed=False)
    except Exception:  # noqa: BLE001 - it is only a hint, next attempt in the loop
        POB_NEWEST["failed"] = True
    finally:
        POB_NEWEST["looking"] = False


def pob_news() -> dict | None:
    """{"newest", "seen"} if there is a newer version than the installed one. The mark on the settings tab stays until the player has seen the line about it there."""
    s = pob_settings()
    if is_example() or not s["on"] or not POB_NEWEST["version"]:
        return None
    try:
        u = (folder := pob_calc.find(s["folder"])) and pob_calc.compare_versions(pob_calc.version(folder), POB_NEWEST["version"])
    except OSError:  # it is just being updated
        return None
    return {"newest": u["newest"], "seen": s["seen"] == u["newest"]} if u and u["older"] else None


def pob_character(char: dict | None = None) -> dict:
    """The character as pob_calc needs it. Raises RuntimeError with what is still missing."""
    char = char or read_char()
    if not (char.get("sync") or {}).get("life"):
        raise RuntimeError("Read your character panel first. The app compares its values with the ones of Path of Building 2.")
    if char.get("class") and not tree.there():
        raise RuntimeError("The passive tree is not loaded yet. The app downloads it by itself, once it has a connection.")
    cl, asc = tree.find_class(char["class"]) if char.get("class") else (None, None)
    if not cl:
        raise RuntimeError("The class of your character is not known yet.")
    status = tree.read(C.tree)
    current = {"nodes": tree.with_given(status["current"]["nodes"], asc), "attributes": status["current"]["attributes"]}
    if apart := tree.apart(current["nodes"], {x.get("start") for x in (cl, asc) if x}):
        current["apart"] = apart
    k = tree.compact()
    act = lambda n: poeitem.penalty(char, min(int(n), 7))  # noqa: E731
    skills = []
    for s in read_skills()["skills"]:
        d = gem_data(s["text"])
        skills.append({"name": s["name"], "level": d["level"], "quality": d["quality"], "corrupted": d["corrupted"], "supports": [x["name"] for x in s["supports"]]})
    n = int(char.get("act") or 1)
    return {"level": int(char.get("level") or 1), "penalty": act(n), "next_penalty": act(n + 1) if n < 7 else None, "class": {"number": [c["name"] for c in k["classes"]].index(cl["name"]), "name": cl["name"]},
            "act": n, "ascendancy": {"id": asc["id"], "name": asc["name"]} if asc else None, "tree": {"version": "_".join(tree.VERSION.split(".")[:2]), **current},
            "quests": [{k: q.get(k) for k in ("id", "pick", "done")} for q in char.get("quests", []) if q.get("done")], "skills": skills,
            "sync": {**{k: char["sync"].get(k) for k in ("time", "resi_uncapped", *pob_calc.IN_GAME)}, "penalty": act(char["sync"].get("place_act") or char.get("act") or 1)}}


def pob_asked() -> pob_calc.Asked | None:
    """What the numbers are calculated for. None if the player has not switched it on, or Path of Building 2 is not there."""
    s = pob_settings()
    folder = pob_calc.find(s["folder"]) if s["on"] else None
    if not folder or pob_calc.unfinished(folder):
        return None
    c, gear = pob_character(), pob_gear()
    then = read_json(C.at_sync, {})
    if then.get("time") == c["sync"]["time"] and then.get("character"):
        report_gaps(C.at_sync, ["quests"] if None in (then["character"].get("quests") or []) else [])
        there = (read_char().get("sync") or {}).get("unknown_rewards") or ()  # you had these rewards then, even if the app only learned later which ones they are
        known = {q["id"]: q["pick"] for q in c["quests"] if q["id"] in there}
        then["character"]["quests"] = [{**q, "pick": q.get("pick") or known.get(q["id"])} for q in then["character"].get("quests") or [] if q]
        if c["ascendancy"] and (then["character"].get("ascendancy") or {}).get("id") == c["ascendancy"]["id"]:
            then["character"]["ascendancy"] = c["ascendancy"]  # until 1.12.1 some had another name
        if then != at_sync(c, gear):  # something has changed since the panel was read
            c["then"] = {"character": then["character"], "gear": then["gear"]}
    return pob_calc.Asked(folder, c, gear, s["enemy"])


def pob_gear() -> dict[str, str]:
    raw = read_gear()[1]
    return {k: v for k, v in raw.items() if v and k not in ("gold", *closed_slots(raw))}


def at_sync(c: dict, gear: dict) -> dict:
    return {"time": c["sync"]["time"], "character": {k: v for k, v in c.items() if k not in ("sync", "act", "next_penalty")} | {"penalty": c["sync"]["penalty"]}, "gear": gear}


def remember_sync() -> None:
    """Keeps the character as it is right now, because its values are the ones of the character panel. Gear and level change later, the values of the panel do not."""
    if not pob_settings()["on"]:
        return
    try:
        c = pob_character()
    except (RuntimeError, OSError, ValueError, KeyError):
        return  # without a class or a tree there is nothing to calculate either
    write_json(C.at_sync, at_sync(c, pob_gear()))


def recorded(f):
    """For the example character Path of Building 2 has already calculated everything (tools/example.py), so that nobody needs it to see the tour."""
    @functools.wraps(f)
    def answer(*args):
        if not is_example():
            return f(*args)
        return {"pob": pob_note(), "pending": 0, **introduction.numbers(f.__name__)}
    return answer


NOTE = ("ok", "checking", "version", "enemy", "problems")


def pob_status() -> dict:
    """The numbers for the page. app: what the settings show, also while the tour is there."""
    if is_example():
        with as_character(None):
            real = pob_status()
        return {**real, "problems": [], "notes": [], "checking": False, "same_since": None, "unfinished": False, "retry": False, "on": True, "found": "Path of Building 2", "update": {}, **introduction.numbers("pob_status"), "app": real}
    return pob_real()


def pob_real() -> dict:
    """For the page: is it there, is it on, can its numbers be believed for this character?"""
    s, here = pob_settings(), C
    folder = pob_calc.find(s["folder"])
    out = {**s, "found": str(folder) if folder else "", "version": pob_calc.version(folder) if folder else "", "problems": [], "notes": [], "checking": False, "same_since": None, "unfinished": False, "retry": False,
           "enemies": list(pob_calc.ENEMIES), "ok": False}
    if not s["on"] or not folder:
        return out
    if pob_calc.unfinished(folder):
        return {**out, "unfinished": True, "problems": ["Path of Building 2 is not completely installed yet. Start it once and wait until it is finished. The app goes on by itself."]}
    out["update"] = {**(pob_calc.compare_versions(out["version"], POB_NEWEST["version"]) or {}), **{k: POB_NEWEST[k] for k in ("failed", "looking")}}
    try:
        asked = pob_asked()
    except (RuntimeError, OSError, ValueError, KeyError) as e:
        if STATUS.get("pob_error") != (why := f"Path of Building 2: {type(e).__name__}: {e}"):  # the page asks all the time
            STATUS["pob_error"] = why
            translation.report(why)
        return {**out, "problems": [trouble.text(e)]}
    if not asked:  # switched off in the meantime
        return {**out, "on": False}
    known = CALCULATOR.character(asked)
    if not known:
        return {**out, "checking": True}
    if not known["problems"] and not known["same_since"] and C is here and read_json(here.at_sync, {}).get("time") != asked.character["sync"]["time"]:
        with LOCK:  # several pages can ask at once, and by now another character can be chosen or something else be worn
            write_json(here.at_sync, at_sync(asked.character, asked.gear))  # everything is the same as in the panel, so this is the character the panel belongs to
    out |= {**{k: known[k] for k in ("version", "problems", "notes", "same_since", "detail") if k in known}, "ok": not known["problems"], "retry": "again" in known}
    if out["ok"]:
        out |= {"hits": pob_calc.largest_hits(pob_calc.stats_of(known)), "next_hits": pob_calc.largest_hits(known["next"]) if known.get("next") else None, "skills": pob_calc.own_skills(known["sets"], known["parts"]),
                "next_act": int(asked.character.get("act") or 0) + 1}
    return out


def pob_note() -> dict | None:
    """For the loot. None if it is switched off or Path of Building 2 is not there."""
    s = pob_status()
    return {k: s[k] for k in NOTE} if s["on"] and s["found"] else None


def pob_action(d: dict) -> dict:
    s, a = pob_settings(), d.get("action")
    if a == "on":
        s["on"] = bool(d.get("on"))
    elif a == "enemy" and d.get("enemy") in pob_calc.ENEMIES:
        s["enemy"] = d["enemy"]
    elif a == "folder":
        folder = str(d.get("folder") or "").strip()[:400]
        if folder and not pob_calc.find(folder):
            raise RuntimeError("Path of Building 2 is not in this folder. It is the one with “Launch.lua” and “lua51.dll”.")
        s["folder"] = folder
    elif a == "seen":
        s["seen"] = str(d.get("version") or "")[:20]
    elif a != "again":
        raise RuntimeError("Unknown action.")
    with ai._LOCK:
        ai._write({**ai._read(), "path_of_building": {k: s[k] for k in ("on", "folder", "enemy", "seen")}})
    if a == "seen":  # no number changes
        return pob_status()
    if a != "enemy":
        CALCULATOR.stop()
    if a in ("on", "folder") and s["on"] and not POB_NEWEST["version"]:
        POB_NEWEST["looking"] = not OFFLINE and bool(pob_calc.find(s["folder"]))  # already for this answer, so that the page asks again
        threading.Thread(target=look_for_pob, daemon=True).start()
    _pob_changed()
    return pob_status()


def pob_for(item: dict | None, text: str, comparison: dict | None, equip: dict, asked: pob_calc.Asked | None) -> None:
    """Adds to every slot of a comparison what Path of Building 2 calculates for it: "pob" with the changes, or {"pending": True}."""
    if is_example() and item and comparison:
        found = introduction.numbers("items").get(item["name"], {})
        for va in comparison["variants"]:
            va.update({"pob": found[va["slot"]]} if va["slot"] in found else {})
    if not asked or not item or (comparison or {}).get("category") != "gear" or "Unidentified" in item["flags"] or poeitem.changed_gloves(item):
        return
    for va in comparison["variants"]:
        slot = va["slot"]
        n = next((k for k, pair in poeitem.WEAPON_SETS.items() if slot in pair), None)
        gear = None
        if n:  # a new weapon can take away the offhand
            hand = ("weapon", "offhand")[slot in poeitem.WEAPON_SETS[n][1:]]
            if hand == "offhand" and hand not in poeitem.hands(item, poeitem.in_set(equip, n), True):
                continue
            gear = {**asked.gear, slot: text}
            if not poeitem.with_item(poeitem.in_set(equip, n), hand, item).get("offhand"):
                gear.pop(poeitem.WEAPON_SETS[n][1], None)
        va["pob"] = CALCULATOR.item(asked, slot, text, gear) or {"pending": True}


POB_WAIT_S = 12


def pob_wait(items: list[tuple[dict | None, str, dict]], equip: dict, until: float) -> None:
    """The same for the AI, which cannot be told later: waits a moment for the numbers. [(item, its text, comparison)]"""
    if not (asked := pob_ready()):
        return
    while True:
        for item, text, comparison in items:
            pob_for(item, text, comparison, equip, asked)
        if not any((va.get("pob") or {}).get("pending") for *_, c in items for va in c["variants"]) or time.monotonic() > until:
            return
        CALCULATOR.wait(.3)


def side_words(s: dict) -> list[str]:
    """For the AI: what changes about a skill apart from its damage."""
    return [f"{label} {s[k]:+g}{unit}" for k, (label, unit, _) in sorted(pob_calc.FACTS_SKILL.items(), key=lambda x: "cost" not in x[0]) if s.get(k)]


def pob_text(comparison: dict) -> str:
    """What Path of Building 2 has calculated, for the AI. Empty if there is nothing."""
    lines, percent = [], lambda x: f"{x:+g}%"  # noqa: E731
    for va in comparison["variants"]:
        p = va.get("pob") or {}
        if "skills" not in p:
            continue
        parts = []
        for s in p["skills"]:
            name = s["name"] + (" (minions)" if s["minion"] else "")
            if "works" in s:
                parts.append(f"{name}: {'works' if s['works'] else 'does NOT work'} with this weapon")
            elif what := [f"{label} {percent(s[k])}" for k, label in (("hit", "damage per hit"), ("over_time", "damage over time"), ("speed", "speed")) if s.get(k)] + side_words(s):
                parts.append(f"{name}: {', '.join(what)}" + (f" (against the enemy {percent(s['enemy'])} per hit)" if s.get("enemy") is not None else ""))
        if p["skills"] and not parts:
            parts.append("damage of the skills unchanged")
        parts += [f"largest {d['key']} hit survived {d['before'] or 'immune'} → {d['after'] or 'immune'}" for d in p["defence"]]
        parts += [f"not counted: {'; '.join(p['not_counted'])}"] if p["not_counted"] else []
        parts += [f"weapon set 1 is empty, so this is compared with the weapons of set {p['against']}"] if p.get("against") else []
        lines.append(f"- as {va['slot_label']}: {'; '.join(parts) or 'no change'}")
    enemy = {"None": "normal monsters of the player’s level", "Boss": "a boss", "Pinnacle": "a pinnacle boss"}[pob_settings()["enemy"]]
    return (f"\nCalculated by Path of Building 2, without charges and ailments. Damage as in the skill window of the game, largest hits against {enemy}. Its values for this "
            f"character are the ones of the game, so rely on them instead of estimating damage. Requirements are not part of it:\n" + "\n".join(lines)) if lines else ""


POB_REACH = 5  # points
_FULL = re.compile(r"\b(?:when|while|if)\b.*\b(?:Full|High) (?:Life|Mana)", re.I)


def pob_more() -> tuple[pob_calc.Asked | None, dict | None, dict]:
    """(what to ask for, the checked character, the answer so far) for the tree and the skills tab. Without a character the answer says why there are no numbers."""
    if is_example():
        return None, None, {"pob": None, "pending": 0}
    note = pob_note()
    asked = pob_ready() if note and not note["problems"] else None
    known = CALCULATOR.character(asked) if asked else None
    if known and known["problems"]:  # they can have come since then, and without them the page would show neither numbers nor a reason
        note = pob_note()
    return asked, known, {"pob": note, "pending": int(bool(asked and not known))}


def pob_choices(asked: pob_calc.Asked, known: dict) -> list[dict]:
    """The own skills with damage, for “Best for” in the page."""
    own = {d["name"] for d in pob_calc.own_skills(known["sets"], known["parts"]) if not d["minion"]}
    return [{"name": s["name"], "supports": len(s["supports"])} for s in asked.character["skills"] if s["name"] in own]


@recorded
def pob_tree(target_key: str | None = None) -> dict:
    """What the next points of the target and the notables nearby would change. Every notable with the whole way to it, some only work together."""
    asked, known, out = pob_more()
    if not known or known["problems"] or not tree.there():
        return out
    char, status = read_char(), tree.read(C.tree)
    key = target_key if tree.valid_key(status, target_key) else tree.active_target_key(status, int(char.get("act") or 1))
    info, K = tree_overview(status, char, key), own_passives()
    target = set(tree.get_target(status, key)["nodes"])
    now, effect = {k: known.get(k) for k in ("stats", "stats_of", "sets")}, pob_effect
    full = lambda ids: any(_FULL.search(line) for k in ids for line in K[k]["s"])  # noqa: E731 - the app calculates with full Life and Mana
    ignored = lambda ids: list(dict.fromkeys(line for k in ids for line in known["ignored"].get(k, [])))  # noqa: E731
    steps, before, there = {}, now, tree.get_target(status, key)["nodes"]
    sets = {k: set_number(info["kinds"].get(k, there.get(k))) for k in info["next"]}
    ids = [f"{k}:{sets[k]}" if sets[k] else k for k in info["next"]]  # “1:2” only counts in weapon set 2
    for i, k in enumerate(info["next"]):
        after = CALCULATOR.more(asked, "nodes", tuple(ids[:i + 1]))
        out["pending"] += after is None
        steps[k], before = {"effect": effect(before, after, sets[k]), "full": full([k]), "ignored": ignored([k])}, after
    near, mine = [], status["current"]["nodes"]
    for k, ways in tree.ways(set(mine), info["start"], POB_REACH).items():
        answers = [(way, tree.only_set(way, mine, {info["start"]}), CALCULATOR.more(asked, "nodes", pob_way(way, mine, {info["start"]}))) for way in ways]
        out["pending"] += sum(after is None for _, _, after in answers)
        if found := [{"way": way, "set": n, "full": full(way), "ignored": ignored(way), "effect": what} for way, n, after in answers if (what := effect(now, after, n))]:
            near.append({"id": k, "target": k in target, "ways": found})
    return {**out, "next": steps, "near": near, "reach": POB_REACH,
            "skills": pob_choices(asked, known)}


@recorded
def pob_wanted() -> dict:
    """Which modifiers would help most, for every slot with an item: {"slots", "skills", "level"}. See wanted.py."""
    asked, known, out = pob_more()
    if not known or known["problems"]:
        return out
    if not gamedata.data().get("pages"):
        return {**out, "missing": "The game data are not loaded yet. Please try again in a few minutes."}
    (equip, raw), level = read_gear(), int(read_char().get("level") or 1)
    now = {k: known.get(k) for k in ("stats", "stats_of", "sets")}
    skills = pob_choices(asked, known)
    slots, choices = [], ["", "survive", *dict.fromkeys(s["name"] for s in skills)]
    for slot in (s for s in poeitem.WORN_SLOTS if equip.get(s) and raw.get(s) != poeitem.SAME):
        item, n = equip[slot], next((n for n, pair in poeitem.WEAPON_SETS.items() if slot in pair), None)
        if poeitem.changed_gloves(item):
            out["left_out"] = poeitem.CHANGED_GLOVES
            continue
        mods = wanted.possible(item, level)
        if not mods:
            continue
        base, all_ = crafts.bare(raw[slot], item)
        before, *after = (CALCULATOR.more(asked, "like", (slot, t), base=base) for t in (base, *(wanted.with_modifier(base, m) for m in mods)))
        own = pob_effect(before, now, n)
        missing = sum(x is None for x in (before, *after))
        out["pending"] += missing
        if missing or not own:
            continue
        mine, taken = wanted.worn(gamedata.enrich(item))
        rows = [{**{k: m[k] for k in ("kind", "name", "groups", "text")}, "have": mine.get((tuple(m["groups"]), gamedata._template(m["text"])), ""), "taken": bool(taken & set(m["groups"])), "effect": effect, "search": search_builder.template(m["text"])}
                for m, x in zip(mods, after) if not x.get("unknown") and (effect := pob_effect(before, x, n))]
        found = wanted.slot(rows, own, choices)
        on_top = functools.cache(lambda k: pob_added(slot, found["rows"][k], asked, known))  # noqa: B023 - only called in the next line. The same modifier is often the first one for several choices
        first = {c: wanted.missing_most(found["rows"], c, on_top) for c in choices}
        if not all(done for _, done in first.values()):
            out["pending"] += sum(not done for _, done in first.values())
            continue
        slots.append({"slot": slot, "label": poeitem.SLOT_LABEL[slot], "class": item["class"], "item": item["name"], "unique": item["rarity"] == "Unique", "more": not all_, **found, "first": {c: f for c, (f, _) in first.items()}})
    return {**out, "slots": slots, "skills": skills, "level": level}


def pob_added(slot: str, row: dict, asked, known: dict | None) -> dict | None:
    """What a modifier of pob_wanted() changes on top of everything that is worn now. None as long as it is not calculated, {} if that is not possible. asked, known: from pob_more()"""
    if not known or known["problems"] or not asked.gear.get(slot):  # another character by now
        return {}
    after = CALCULATOR.more(asked, "like", (slot, wanted.with_modifier(asked.gear[slot], row)), base=asked.gear[slot])
    return after and (pob_effect(known, after, next((n for n, pair in poeitem.WEAPON_SETS.items() if slot in pair), None)) or {})


def craft_item(where: str, id_: str) -> tuple[dict | None, str, str | None]:
    """(item, its text, the slot it is for). where: “worn” with the slot as id, “loot” or “kept”."""
    if where == "worn":
        equip, raw = read_gear()
        same = raw.get(id_) == poeitem.SAME  # the weapon of set 1 is also in set 2
        return (equip.get(id_) if not same else None), raw.get(id_) or "", id_
    d = next((x for x in (read_drops() if where == "loot" else read_kept()) if x["id"] == id_), None)
    item = poeitem.parse(d["text"]) if d else None
    if not item:
        return None, "", None
    z = state()
    return item, d["text"], best_slot(poeitem.compare(item, z["equip"], z["char"]))


def best_slot(comparison: dict) -> str | None:
    slots = [va["slot"] for va in comparison.get("variants", []) if not va.get("also")]
    return comparison.get("best") if comparison.get("best") in slots else next(iter(slots), None)


def craft_worn() -> dict:
    """What you wear and what of your stash works on it, without numbers: {"slots": [{"slot", "label", "item", "short"}]}"""
    (equip, raw), stash = read_gear(), read_stash()["items"]
    slots = [{"slot": s, "label": poeitem.SLOT_LABEL[s], "item": equip[s]["name"], "short": crafts.short(crafts.steps(equip[s], stash, False))}
             for s in poeitem.WORN_SLOTS if equip.get(s) and raw.get(s) != poeitem.SAME]
    slots = [s for s in slots if s["short"]]
    return with_words({"slots": slots}, *(x for s in slots for x in (s["item"], *s["short"]["names"])))


def craft_advice(where: str, id_: str) -> dict:
    """For the page: craft_steps() with the words of the game."""
    item, text, slot = craft_item(where, id_)
    if not item:
        raise RuntimeError("This item is no longer there.")
    out = craft_steps(item, text, slot, where)
    found, way = out["steps"], out["way"]
    texts = [z for s in found for m in (*s["mods"], *s["loses"]) for x in (m["text"], m.get("old", ""), m.get("span", ""), *(t["text"] for t in m.get("tiers") or [])) for z in x.split(" / ")]
    return with_words({**out, "item": item["name"], "level": item.get("ilvl")}, *texts, item["name"], *(o["name"] for s in found for o in (*s["orbs"], *(m for m in s["mods"] if m["kind"] in ("rune", "quality")))), *(w["name"] for w in way),
                      *(o["name"] for s in found for o in s["omens"]), "Artificer's Orb", crafts.BENCH)


def craft_steps(item: dict, text: str, slot: str | None, where: str) -> dict:
    """The steps of crafts.py for one item, with what every modifier would change for the character: {"steps", "way", "pob", "pending"}. slot: where it is worn or would be worn."""
    stash, own = read_stash()["items"], crafts.affixes(item)
    found = crafts.steps(item, stash)
    asked, known, out = pob_more()
    if known and not known["problems"] and slot and (worn_ := read_gear()[0].get(slot)) and poeitem.slot_type(item["class"]) in ("weapon", "offhand") and worn_["class"] != item["class"]:
        known, out["other_weapon"] = None, True  # another kind of weapon can take the offhand away, and skills that need yours
    if poeitem.changed_gloves(item):
        known, out["pob"] = None, None
    n = next((n for n, pair in poeitem.WEAPON_SETS.items() if slot in pair), None)
    if known and not known["problems"] and n and n not in known["sets"]:
        known, out["pob"] = None, None  # you wear nothing in this weapon set yet, so there is nothing to compare with
    if known and not known["problems"] and slot and found:
        base, now = crafts.loose(text), {k: known.get(k) for k in ("stats", "stats_of", "sets")}
        before = CALCULATOR.more(asked, "like", (slot, base))
        out["pending"] += before is None

        def effect(changed: str, without: str = "") -> tuple[dict | None, bool]:
            """(what it changes, whether the item is then better than the one that is worn). without: the item without what is new, if that is a modifier"""
            if not (changed := crafts.with_effect(changed, base)):
                return None, False
            after = CALCULATOR.more(asked, "like", (slot, changed), base=without)
            out["pending"] += after is None
            if not before or not after or set(after.get("unknown") or []) - set(before.get("unknown") or []):  # a line that it does not understand has no number
                return None, False
            all_ = pob_effect(now, after, n)
            return pob_effect(before, after, n), bool(where != "worn" and all_ and wanted.value(all_) >= wanted.LEAST)
        out["better"] = bool(where != "worn" and before and (all_ := pob_effect(now, before, n)) and wanted.value(all_) >= wanted.LEAST)
        removed = {k: effect(crafts.without(base, k))[0] for k in sorted({k for s in found for k in s["loses"]})}
        lost = {k: wanted.value(e) for k, e in removed.items() if e}
        for s in found:
            for m in (t for x in s["mods"] for t in x.get("tiers") or [x]):
                rest = crafts.without(base, m["n"]) if "n" in m else base
                changed = crafts.with_enchantment(base, m["old"], m["text"]) if m["kind"] == "enchant" else crafts.with_rune(base, m["name"], m["text"]) if m["kind"] == "rune" else crafts.with_quality(base, m["word"], m["percent"]) if m["kind"] == "quality" else wanted.with_modifier(rest, m)
                m["effect"], better = effect(changed, rest)
                m["better"] = better and s["sort"] in ("sure", "open")  # the numbers are with everything the item has now, and here something of it goes
                m["value"] = round(wanted.value(m["effect"]), 1) if m["effect"] else None
            for m in s["mods"]:
                if m.get("tiers"):  # the line of a modifier says what its best tier does
                    m.update({k: m["tiers"][0][k] for k in ("effect", "better", "value")})
            if not out["pending"] and before:
                s["odds"] = crafts.outcome(s, lost)
                for o in s["omens"]:
                    gone = [n for n in s["loses"] if o["does"] == f"removes {own[n]['kind']}" or o["does"] == "removes desecrated" and "desecrated" in own[n]["flags"]]
                    o["odds"] = crafts.outcome(s, lost, omen=o["name"]) if o["does"] in crafts.KINDS else crafts.outcome(s, lost, gone) if gone else None
            s["loses"] = [{"n": k, "text": " / ".join(own[k]["lines"]), "effect": removed[k], "value": round(wanted.value(removed[k]), 1) if removed[k] else None} for k in s["loses"]]
    else:
        for s in found:
            s["loses"] = [{"n": k, "text": " / ".join(own[k]["lines"])} for k in s["loses"]]
    for m in (m for s in found for m in s["mods"] if m["kind"] == "rune"):  # the page shows what it gives in this item, the calculation needs what it gives elsewhere
        m["text"] = crafts.rune_here(text, m["name"], m["text"])
    for t in (t for s in found for m in s["mods"] for t in m.get("tiers") or []):  # only for the calculation above
        for k in ("after", "with", "groups", "name", "kind"):
            t.pop(k, None)
    return {**out, "steps": found, "way": crafts.way(item, stash), "places": crafts.places(item)}



def effect_words(e: dict | None) -> str:
    """For the AI: the two biggest effects of a modifier in a few words, as the page shows them, and what gets worse by it. Empty if there is no number."""
    if not e:
        return ""
    facts, out = {"damage": ("damage", "%", 1), "hits": ("largest hits survived", "%", 1), **pob_calc.FACTS_CHARACTER, **pob_calc.FACTS_SKILL}, []
    better, worse = wanted.changes(e), wanted.changes(e, -1)
    worse.sort(key=lambda p: p["key"] not in ("damage", "hits"))  # as craftLoss() of the page
    for p, sign in [(p, 1) for p in better[:2]] + [(p, -1) for p in worse[:1 if better else 2]]:
        name, unit, worth = facts[p["key"]]
        low, high = (x * (sign if worth >= 0 else -sign) for x in (p["low"], p["high"]))
        out.append(f"{name} " + (f"{low:+g} to " if low != high else "") + f"{high:+g}{unit}")
    return ", ".join(out)


def chance_words(c: list | tuple | None) -> str:
    if not c:
        return ""
    low, high = (100 if x > 1 - 1e-9 else min(99, round(x * 100)) for x in c)  # only what is certain is called 100%
    return "0%" if not c[1] else "under 1%" if high < 1 else "over 99%" if low < 100 and c[0] >= .995 else f"{low}%" if low == high else f"{low}-{high}%"


CRAFT_MODS, CRAFT_RUNES = 3, 5  # so many modifiers of a step and so many runes the AI gets, each modifier only at the first step


def craft_text(a: dict, briefly: bool = False) -> str:
    """craft_steps() for the AI. briefly: only what works, without modifiers and numbers. Empty if nothing in the stash works on the item."""
    if not a["steps"]:
        return ""
    lines, gone, named, numbers = [], {}, set(), not a["pending"]
    effect = lambda m: effect_words(m.get("effect")) if numbers else ""  # noqa: E731
    behind = lambda *words: f" ({', '.join(w for w in words if w)})" if any(words) else ""  # noqa: E731
    for s in a["steps"]:
        only = f", only a {s['kinds'][0]} can come" if len(s["kinds"]) == 1 else ""
        line = f"- {' or '.join(o['name'] + ' (' + str(o['amount']) + 'x)' for o in s['orbs']) or ('Catalysts' if s['do'] == 'quality' else 'Runes')} [{crafts.SORTS[s['sort']]}{only}]" + (f": {crafts.SAYS[s['do']]}" if briefly else "")  # crafts.RULES explain it
        if s.get("first"):
            line += f"; it needs a socket first ({s['first']})"
        if s.get("maybe"):
            line += "; only if a socket is still empty, the text of the item does not say it"
        lines.append(line)
        if briefly:
            continue
        if odds := s.get("odds"):
            line += f": helps the build: {chance_words(odds['helps'])}" + (f", makes it worse: {chance_words(odds['worse'])}" if s["sort"] == "loses" else "") + (f", better than the worn one: {chance_words(odds['beats'])}" if odds["beats"][1] else "")
        if s["sort"] == "sure" or s["do"] in ("perfect", "sacrifice"):  # exactly these
            best = s["mods"] if s["do"] != "rune" else sorted(s["mods"], key=lambda m: -(m.get("value") or 0))[:CRAFT_RUNES]
            line += (": " if s["mods"] else "") + "; ".join((m["name"] + " " if m["kind"] in ("rune", "quality") else "") + (f"{m['old']} → " if m.get("old") else "") + m["text"] + behind(effect(m)) for m in best)
            line += f"; and {len(s['mods']) - len(best)} more runes of the stash" if len(best) < len(s["mods"]) else ""
        elif s["mods"]:
            known = numbers and any(m.get("value") is not None for m in s["mods"])
            help_ = [m for m in s["mods"] if (m.get("value") or 0) >= crafts.NOTICEABLE] if known else s["mods"]
            best = [m for m in sorted(help_, key=lambda m: -(m.get("value") or 0) if known else -(m.get("chance") or [0])[0]) if (m.get("span") or m["text"]) not in named][:CRAFT_MODS * (1 if known else 2)]
            named |= {m.get("span") or m["text"] for m in best}
            line += (f"; {len(help_)} of {len(s['mods'])} possible modifiers help" if known else f"; {len(s['mods'])} modifiers are possible") + (", e.g. " if best else "")
            line += "; ".join((m.get("span") or m["text"]) + behind(chance_words(m.get("chance")), effect(m)) for m in best)
        if s.get("unsure"):
            line += "; check in the game whether the item already has a modifier of this group"
        for o in s["omens"]:
            line += f"; with {o['name']} ({o['amount']}x): {'only a ' + o['does'] if o['does'] in crafts.KINDS else 'a modifier of ' + o['lord'] + ' is certain' if o['does'] == 'lord' else crafts.OMEN_SAYS.get(o['does'], o['does'])}" + (" (it is not known whether the desecrated modifier counts for that)" if o.get("unsure") else "") + (f", helps {chance_words(o['odds']['helps'])}" if o.get("odds") else "")
        lines[-1] = line
        gone.update({m["n"]: m for m in s["loses"]})
    if gone and not briefly:
        lines.append("- A random loss takes one of these, each equally likely: " + "; ".join(re.sub(r"\([\d.\-]+\)", "", m["text"]) + behind(effect(m)) for m in gone.values()))
    note = "" if briefly else ", effects are for the best tier" if numbers and a.get("pob") and not a.get("other_weapon") else ", the effect on the build is not known" + (" yet" if a["pending"] else "")
    if not briefly and any(m.get("chance") for s in a["steps"] for m in s["mods"]):
        note += ", chances are estimates of the community from Early Access"
    return f"Crafting with the stash (calculated by the app{note}):\n" + "\n".join(lines)


def craft_texts(items: list[tuple[str, dict, str, str | None]], where: str, until: float | None) -> dict[str, str]:
    """For the AI: [(key, item, its text, its slot)] → {key: craft_text()}. The numbers come in the background, it waits for them until this time. None, and with small models: without numbers."""
    if until is None or ai.limit_chars():
        stash = read_stash()["items"]
        return {k: craft_text({"steps": crafts.steps(item, stash, False), "pending": 0}, True) for k, item, *_ in items}
    found = {k: craft_steps(item, text, slot, where) for k, item, text, slot in items}  # all at once first, so everything is in the queue
    for k, item, text, slot in items:
        while found[k]["pending"] and time.monotonic() < until:
            CALCULATOR.wait(.3)
            time.sleep(.1)
            found[k] = craft_steps(item, text, slot, where)
    return {k: craft_text(a) for k, a in found.items()}


def crafts_worn_text(until: float) -> str:
    """For the AI: what the stash can do for the equipped gear."""
    equip, raw = read_gear()
    texts = craft_texts([(s, equip[s], raw[s], s) for s in poeitem.WORN_SLOTS if equip.get(s) and raw.get(s) not in (None, poeitem.SAME)], "worn", until)
    return "\n\n".join(f"## {poeitem.SLOT_LABEL[s]}: {equip[s]['name']}\n{t}" for s, t in texts.items() if t)


def pob_way(way: list[str], nodes: dict, begin: set) -> tuple[str, ...]:
    """The passives of a way for Path of Building 2. Behind a point of one weapon set they only count in this set."""
    n = tree.only_set(way, nodes, begin)
    return tuple(f"{k}:{n}" if n else k for k in way)


def pob_words(x) -> list[str]:
    """Names of skills and supports and the lines of passives in an answer about Path of Building 2, wherever they are."""
    if isinstance(x, list):
        return [w for y in x for w in pob_words(y)]
    if not isinstance(x, dict):
        return []
    return [w for k, y in x.items() for w in ([y] if k == "name" else y if k in ("replaces", "ignored", "hidden") and isinstance(y, list) else
                                              [*y, *pob_words(list(y.values()))] if k == "own" else pob_words(y))]


def with_words(answer: dict, *texts) -> dict:
    """Adds how the game writes these names and lines, if it does not run in English: "in_game", see G() of the page."""
    d = dictionary()
    words = {t: d.shown(t) for t in dict.fromkeys(x for x in texts if isinstance(x, str) and x)} if d else {}
    return {**answer, "in_game": {k: v for k, v in words.items() if v != k}} if d else answer


def with_parts(skills: list[dict]) -> list[dict]:
    """The same skills. Their parts get the name that the game has for them."""
    if d := dictionary():
        for s in skills:
            if s["part"] and (name := d.part(s["name"], s["part"])) != s["part"]:
                s["part_in_game"] = name
    return skills


def pob_effect(before: dict | None, after: dict | None, only: int | None = None) -> dict | None:
    """only: the weapon set to compare, for passives that count in no other. Otherwise every skill with the first one it works with, and Life and defences with the first."""
    if not before or not after or "sets" not in before or "sets" not in after:
        return None
    only = only if only in before["sets"] else None
    a, b = (pob_calc.stats_of(x, only) for x in (before, after))
    return {"skills": pob_calc.skill_changes(before["sets"], after["sets"], only), "defence": pob_calc.defence_changes(a, b), "other": pob_calc.other_changes(a, b)}


def death_shown(r: dict) -> dict:
    help_ = r.get("help") or {"mods": [], "kept": []}
    return with_words(r, *(z for m in help_["mods"] for z in m["text"].split(" / ")), *(k["name"] for k in help_["kept"]), (r["summary"] or {}).get("area"))


def set_number(kind: str | None) -> int | None:
    """“set2” → 2. Points for both weapon sets have none."""
    return int(kind[3:]) if kind and kind.startswith("set") else None


def pob_cost(e: dict | None) -> str:
    """For the AI: what a passive or a support costs."""
    parts = side_words(e or {})
    return f" ({', '.join(parts)})" if parts else ""


def pob_node(k: str) -> dict:
    """For the tooltip of a passive: what it gives if it is allocated, otherwise what it would change alone and with every way to it."""
    asked, known, out = pob_more()
    if not known or known["problems"] or not tree.there() or k not in (K := tree.compact()["nodes"]):
        return out
    cl, asc = tree.find_class(read_char().get("class", ""))
    kinds = tree.with_given(tree.read(C.tree)["current"]["nodes"], asc)
    nodes, begin = set(kinds), {x["start"] for x in (cl, asc) if x}
    if K[k]["t"] in ("start", "asc-start") or K[k].get("a") and (not asc or K[k]["a"] != K[asc["start"]]["a"]):
        return out
    now = {k: known.get(k) for k in ("stats", "stats_of", "sets")}

    def ask(*ids: str) -> dict | None:
        after = CALCULATOR.more(asked, "nodes", ids, urgent=True)
        out["pending"] += after is None
        return after
    if k in nodes:
        only = set_number(kinds[k])
        alone = pob_effect(ask(f"-{k}"), now, only)
        return {**out, "taken": True, "alone": alone, "set": only, "ignored": known["ignored"].get(k, [])}  # out last: it counts what is still missing
    ways = [] if K[k].get("a") else tree.ways(nodes, (cl or {}).get("start"), POB_REACH).get(k, [])
    ways = ways or [w for w in [tree.shortest(nodes, begin, k)] if w]
    sets = [tree.only_set(w, kinds, begin) for w in ways]
    only = sets[0] if len(set(sets)) == 1 else None  # the same weapon set, no matter which way
    alone = pob_effect(now, ask(f"{k}:{only}" if only else k), only)
    found = [{"way": w, "set": n, "effect": pob_effect(now, ask(*pob_way(w, kinds, begin)), n)} for w, n in zip(ways, sets) if len(w) > 1]
    return {**out, "taken": False, "ways": found, "alone": alone, "set": only, "ignored": known["ignored"].get(k, [])}


# Lines whose effect the numbers cannot show: they need something to happen first. Full Life and Mana count as given
_CONDITION = re.compile(r"\b(?:Recently|while|when|whenever|if|against|per|for each|for every|on (?:Kill|Hit|Death|Block|Critical)|Arcane Surge|Onslaught|Charges?|Rage|Infusions?|Glory|Archon|chance (?:to|for)|"
                        r"Presence|Trigger(?:s|ed)?|Passive Skill|"
                        r"within [\d.]+ metres|during|after|next|every|Empowered|Boosted|Invocat(?:ed|ion)|Consum(?:e|ed|es|ing)|Successfully|on (?:Killing|Freezing|Shocking)|"
                        r"(?:Targets|Enemies) (?:you|that are|(?:Cursed|Blinded|Frozen|Ignited|Pinned|Shocked|Chilled) by you)|(?:Pinned|Frozen|Heavy Stunned) Enem(?:y|ies)|Fully Broken Armour|"
                        r"from Hits is taken from)\b", re.I)


def nothing_changes(effect: dict | None) -> bool:
    return effect is not None and not effect["defence"] and not effect["other"] and not any(
        s.get(k) for s in effect["skills"] for k in ("hit", "speed", "over_time", "enemy", *pob_calc.WORTH_SKILL)) and not any("works" in s for s in effect["skills"])


def not_shown(ids, K: dict, ignored: dict, alone: dict) -> list[str]:
    """What these passives do and their numbers do not say: lines Path of Building 2 does not understand, lines with a condition, and all of a passive that changes nothing.
    alone: {passive: its own effect}, otherwise one with an effect would hide that the others of its group have none."""
    lines = [x for k in ids if K[k]["t"] != "attribute" for x in K[k]["s"]
             if nothing_changes(alone.get(k)) or any(z in ignored.get(k, []) for z in x.split("\n")) or _CONDITION.search(x) and not _FULL.search(x)]
    return list(dict.fromkeys(lines))


def pob_swap(way: list[str], skill: str = "") -> dict:
    """Whether there are enough points for a way, and which allocated ones are the easiest to do without if there are not."""
    status, char = tree.read(C.tree), read_char()
    K, nodes = own_passives(), status["current"]["nodes"]
    way = [k for k in way if k in K and k not in nodes][:60]
    if not way:
        raise RuntimeError("Unknown passive.")
    kind = "ascendancy" if K[way[0]].get("a") else "passive"
    numbers = point_numbers(status, char)[kind]
    price = tree.points(way)
    need = price - numbers["free"]
    level = int(char.get("level") or 1)
    out = {"need": price, "kind": kind, **numbers, "missing": max(0, need), "over": max(0, price - numbers["left"]),
           "level": level + need if kind == "passive" and need > 0 and price <= numbers["left"] and level + need <= tree.MAX_LEVEL else None, "pending": 0}
    asked, known, more = pob_more()
    out |= more
    if need <= 0 or not known or known["problems"]:
        return out
    cl, asc = tree.find_class(char.get("class", ""))
    begin = {x["start"] for x in (cl, asc) if x} | tree.given(asc)
    mine = {k for k in nodes if bool(K[k].get("a")) == (kind == "ascendancy")} - begin
    # Points of weapon sets share their number, and what is in a jewel socket is not known: these stay
    removable = {k for k in mine if nodes[k] == "main" and not tree.holds_jewel(k)}
    now = {k: known.get(k) for k in ("stats", "stats_of", "sets")}
    target = set(tree.get_target(status, tree.active_target_key(status, int(char.get("act") or 1)))["nodes"])
    margins = {}
    for x in state()["calculated"]["requirements"]:
        margins[x["attr"]] = min(margins.get(x["attr"], 999), x["margin"])

    def ask(add: list[str], remove) -> dict | None:
        after = CALCULATOR.more(asked, "nodes", (*add, *(f"-{k}" for k in sorted(remove))), urgent=True)
        out["pending"] += after is None
        return after

    def too_few(after: dict) -> list[str]:
        """Attributes that would not be enough for the gear and the gems any more."""
        return [a for a, label in (("str", "Str"), ("dex", "Dex"), ("int", "Int")) if a in margins and margins[a] >= 0 > margins[a] + pob_calc.stats_of(after).get(label, 0) - pob_calc.stats_of(known).get(label, 0)]
    n = tree.only_set(way, nodes, begin)
    kinds = {**nodes, **{k: f"set{n}" if n else "main" for k in way}}
    whole, loss = tree.connected(set(kinds), begin, kinds), {}  # some jewels allow passives without a connection. They hold nothing
    groups = list(tree.branches(whole, begin, removable & whole, need + 2, kinds))
    alone = {k: pob_effect(now, ask([], {k})) for k in sorted(set().union(*groups)) if K[k]["t"] != "attribute"}
    for group in groups:
        after = ask([], group)
        if after and "stats" in after and not too_few(after):
            effect = pob_effect(now, after)
            loss[group] = -pob_calc.worth(effect, skill) + 3 * len(not_shown(group, K, known["ignored"], alone)) + .5 * len(group & target)
    if out["pending"]:
        return out
    try:
        chosen = tree.cheapest(whole, begin, loss, need, kinds=kinds)
    except tree.TooManyWays:
        return out  # the page says nothing about it then
    if not chosen:
        return {**out, "remove": None}
    single, together = [(g, ask([], g)) for g in chosen], ask(list(pob_way(way, nodes, begin)), frozenset().union(*chosen))
    if out["pending"]:
        return out
    order = lambda g: sorted(g, key=lambda k: (K[k]["t"] != "notable", K[k]["n"]))  # noqa: E731
    return {**out, "remove": [{"nodes": order(g), "effect": pob_effect(now, after), "hidden": not_shown(order(g), K, known["ignored"], alone)} for g, after in single],
            "effect": pob_effect(now, together), "too_few": too_few(together)}


def pob_ignored() -> dict:
    """Everything Path of Building 2 does not understand: on the passives of this character and in the whole tree. In the language of the game."""
    _, known, out = pob_more()
    if not known or known["problems"] or not tree.there():
        return out
    K, texts, mine = own_passives(), tree_texts().get("nodes", {}), tree.read(C.tree)["current"]["nodes"]

    def row(k: str) -> dict:
        name, values = texts.get(k) or (K[k]["n"], K[k]["s"])
        shown = {}
        for parts in (list, lambda x: "\n".join(x).split("\n")):  # one value can have several lines, and Path of Building 2 names single ones
            if values and len(english := parts(K[k]["s"])) == len(translated := parts(values)):
                shown |= zip(english, translated)
        return {"name": name or K[k]["n"], "lines": [shown.get(x, x) for x in known["ignored"][k]], "mine": k in mine}
    rows = sorted((row(k) for k in known["ignored"] if k in K), key=lambda r: r["name"])
    jewels = sum(tree.holds_jewel(k) for k in mine if k in K)  # the app does not record them, so no number contains one
    return {**out, "passives": rows, "of": sum(len(x.split("\n")) for v in K.values() for x in v["s"]), "gear": known["gear"], "gems": known["gems"], "jewels": jewels, "version": known["version"]}


@recorded
def pob_supports() -> dict:
    """What every support does for its skill, and what others would do: the ones the game recommends and the ones of the guide."""
    asked, known, out = pob_more()
    if not known or known["problems"]:
        return out
    answer, out["skills"] = skills_answer(), {}
    guide = {s["skill"]: s["missing"] for s in (answer.get("guide") or {}).get("skills", [])}
    for place, g in enumerate((g for g in answer["groups"] if not g["weapon"]), 1):
        own = [s["name"] for s in g["supports"]]
        others = [n for n in dict.fromkeys([*guide.get(g["name"], []), *(s["name"] for t in g["recommended"] for s in t["supports"] if not s["has"])]) if n not in own]
        r = CALCULATOR.more(asked, "supports", (place, tuple(others)))
        out["pending"] += r is None
        if r and "base" in r:
            out["skills"][g["id"]] = {
                "own": {n: pob_calc.skill_change(x, r["base"]) for n, x in zip(own, r["without"])},
                "others": [{"name": n, "replaces": [own[k - 1] for k in x["instead"]], "guide": n in guide.get(g["name"], []), "effect": pob_calc.skill_change(r["base"], x)}
                           for n, x in zip(others, r["with"]) if x["known"]]}
    return out


def pob_more_text(tree_too: bool = True) -> str:
    """What supports and nearby notables would change, for questions to the AI. Waits a moment for the numbers. Empty if there are none."""
    if ai.limit_chars() or not pob_ready():
        return ""  # small models have no room for it
    until = time.monotonic() + POB_WAIT_S
    while (s := pob_supports()).get("pending") and time.monotonic() < until:
        CALCULATOR.wait(.3)
    while tree_too and (t := pob_tree()).get("pending") and time.monotonic() < until:
        CALCULATOR.wait(.3)
    names, lines, percent = {g["id"]: g["name"] for g in skills_answer()["groups"]}, [], lambda x: f"{x:+.1f}%"  # noqa: E731
    for id_, x in (s.get("skills") or {}).items():
        if not any(x["own"].values()) and not any(o["effect"] for o in x["others"]):
            continue  # a skill without damage
        own = ", ".join(f"{n} {percent(pob_calc.total(e)) if pob_calc.total(e) else 'no damage'}{pob_cost(e)}" for n, e in x["own"].items())
        others = sorted((o for o in x["others"] if pob_calc.total(o["effect"]) >= 1), key=lambda o: -pob_calc.total(o["effect"]))[:4]
        lines.append(f"- {names[id_]}: {own or 'no supports'}" + ("; not used, would add " + ", ".join(
            f"{o['name']} {percent(pob_calc.total(o['effect']))}{pob_cost(o['effect'])}" + (f" instead of {' and '.join(o['replaces'])}" if o["replaces"] else "") for o in others) if others else ""))
    near, K = (t.get("near") or []) if tree_too else [], own_passives() if tree_too else {}
    if near:
        main = max(t["skills"], key=lambda k: k["supports"], default=None)
        ranks = [(f"damage of {main['name']}", lambda x: pob_calc.total(next((k for k in x["effect"]["skills"] if k["name"] == main["name"]), None)))] if main else []
        ranks.append(("the largest hits you survive, average of all kinds", lambda x: round(sum(d["percent"] or 0 for d in x["effect"]["defence"]) / 5, 1)))
        for label, value in ranks:
            best = [{**x, **max(x["ways"], key=lambda w: value(w) / len(w["way"]))} for x in near]
            best = sorted((x for x in best if value(x) >= .5), key=lambda x: -value(x) / len(x["way"]))[:5]
            if best:
                lines.append(f"- Notables within {POB_REACH} points for {label}, best per point first: " + "; ".join(
                    f"{K[x['id']]['n']} {percent(value(x))} for {len(x['way'])} point{'s' if len(x['way']) > 1 else ''}" + (" (in the target tree)" if x["target"] else "")
                    + (pob_cost(next((k for k in x["effect"]["skills"] if k["name"] == main["name"]), None)) if main else "") + (" (only with full Life or Mana)" if x["full"] else "") + (f" (only in weapon set {x['set']})" if x["set"] else "") + f" [{' / '.join(K[x['id']]['s'])}]"
                    + (f" (not counted on the way: {' / '.join(x['ignored'])})" if x["ignored"] else "") for x in best))
    return ("\n\n# Supports and passives, calculated by Path of Building 2\nDamage per hit and hits per second together, with full Life and Mana. “no damage” only means that the support "
            "does something else, for example duration or area. The guide knows what comes later, so weigh both.\n" + "\n".join(lines)) if lines else ""


def pob_ready() -> pob_calc.Asked | None:
    """The same as pob_asked(), but whatever is missing is no reason to stop: the comparison also works without it. For the example there are only the
    recorded numbers, also if you use Path of Building 2 yourself."""
    if is_example():
        return None
    try:
        return pob_asked()
    except (RuntimeError, OSError, ValueError, KeyError):
        return None


def craft_pending(where: str, id_: str) -> int:
    item, text, slot = craft_item(where, id_)
    return craft_steps(item, text, slot, where)["pending"] if item else 0


def preload_key() -> tuple:
    """Everything the numbers in the tabs depend on."""
    asked = pob_ready()
    files = (C.gear, C.drops, C.kept, C.stash, C.skills, C.tree, C.guide_gems, tree.DIR / "compact.json", gamedata.DIR / "mods.json", gamedata.DIR / "supports.json")
    char = read_char()
    return (C.dir, language_of_game(), char.get("class"), char.get("act"), asked.key if asked else None, *(translation.stat(p).st_mtime_ns if translation.exists(p) else 0 for p in files))


STUCK_S = 60
CRAFTING_LATER = "Crafting follows when the game is not in front."
NO_NUMBERS = "There are no damage numbers for this character, the settings say why."


def preload() -> bool:
    """What the tabs would otherwise only ask for when they are opened: the tree, the quests and all numbers of Path of Building 2. Whatever a tab asks for in the meantime comes first.
    False: crafting is still to be done. It takes longer than everything else together, so it does not begin while the player is in the game. Who opens it gets it at once."""
    LOADING.plan(*(() if OFFLINE else ("tree", "quests")), *(("calculations",) if pob_ready() else ()))
    try:
        load_tree()
        LOADING.step("quests")
        LOADING.done("quests", failed=not all_quests()["list"])
        with CALCULATOR.ahead():
            everything = preload_calculations()
        s = pob_status()
        LOADING.done("calculations", failed=s["retry"] or s["unfinished"], note=NO_NUMBERS if s["problems"] else "" if everything else CRAFTING_LATER)
    finally:
        nothing_loaded()
    return everything and not s["retry"]


def nothing_loaded() -> None:
    """After an error. Without this the bar would wait forever for what was not finished."""
    LOADING.done("quests", failed=True)
    LOADING.done("calculations", failed=True)


def preload_calculations() -> bool:
    own, loot, passives, skills, look_for, craft = loading.STEPS
    LOADING.step("calculations", text=own)
    while pob_status()["checking"]:
        CALCULATOR.wait(.5)
    asked, key = pob_ready(), preload_key()
    if not asked or not pob_status()["ok"]:
        return True
    CALCULATOR.not_now()  # from the last time: an item can be gone since then
    items = lambda: sum(bool((va.get("pob") or {}).get("pending")) for d in (*drops_with_comparison(), *kept_with_comparison()) for va in (d["comparison"] or {}).get("variants", []))  # noqa: E731
    jobs = [(loot, items), (passives, lambda: pob_tree()["pending"]), (skills, lambda: pob_supports()["pending"]), (look_for, lambda: pob_wanted()["pending"])]
    crafting = [(craft, lambda where=where, id_=id_: craft_pending(where, id_)) for where, ids in
                (("worn", [s["slot"] for s in craft_worn()["slots"]]), ("loot", [d["id"] for d in read_drops()]), ("kept", [d["id"] for d in read_kept()])) for id_ in ids]
    put_off = playing() and any(job() for _, job in crafting)
    if put_off:
        CALCULATOR.not_now()
    jobs += [] if put_off else crafting
    left = [0 if CALCULATOR.full(asked) else job() for _, job in jobs]  # asks for everything once, so it is known how much it is
    total = CALCULATOR.waiting()
    for (text, job), before in zip(jobs, left):
        moved = time.monotonic()
        while before and (now_ := job()) and time.monotonic() - moved < STUCK_S:
            if text == craft and (playing() or preload_key() != key):  # it begins again as soon as nothing changes any more
                CALCULATOR.not_now()
                return False
            if now_ != before:
                before, moved = now_, time.monotonic()
            LOADING.step("calculations", total - CALCULATOR.waiting(), total, text)
            CALCULATOR.wait(.5)
            time.sleep(.3)
    return not put_off


def preload_loop() -> None:
    """At the start, and again whenever something has changed and nothing else has for a moment. What was put off follows as soon as the player has been out of the game for a moment."""
    done = before = None
    everything, away = True, 0
    while True:
        try:
            key = preload_key()
            if key != done and (key == before or done is None):
                done = key  # before it, whatever changes meanwhile counts again
                everything, away = preload(), 0
            elif not everything and key == done:
                away = 0 if playing() else away + 1
                if away > 1:
                    everything, away = preload(), 0
            before = key
        except Exception as e:  # noqa: BLE001 - for example another program has a file open: next time
            translation.problem(e, "preload_loop")
            nothing_loaded()
        time.sleep(5)


def undo_pob_code() -> dict:
    """Puts back what the last import replaced. Whatever you have changed since then stays."""
    with LOCK:
        last = read_json(C.before_code, {})
        if not last:
            raise RuntimeError("There is nothing to undo.")
        file = C.archive / Path((last["before"].get("archive") or ["-"])[0]).name
        with all_or_nothing(C.gear, C.skills, C.character, C.tree, C.before_code, C.history, file):
            kept = _undo_pob_code(last["before"], last["after"], file)
            C.before_code.unlink(missing_ok=True)
            add_to_history("Path of Building 2: the last import is undone.")
    return {**pob_last(), "kept": list(dict.fromkeys(kept))}


def _undo_pob_code(before: dict, after: dict, archive: Path) -> list[str]:
    kept, back = [], {}
    _, raw = read_gear()
    for slot, text in before["gear"].items():
        if (raw.get(slot) or "") == after["gear"][slot]:
            back[slot] = text
        else:
            kept.append(poeitem.SLOT_LABEL[slot])
    if back:
        set_slots(back)
        remove_from_archive(archive, [(header, text) for slot, header, text in before["archive"][1] if slot in back] if archive.is_file() else [])
    if after["skills"] or "weapon" in after or "needs" in after:
        g = read_skills()
        if "needs" in after and g.get("needs") == after["needs"]:
            g.update(needs=before["needs"]) if before["needs"] else g.pop("needs", None)
        for name, entry in after["skills"].items():
            there = next((s for s in g["skills"] if s["name"] == name), None)
            if there != entry:
                kept.append(name)
            elif before["skills"][name]:
                g["skills"] = [before["skills"][name] if s is there else s for s in g["skills"]]
            else:
                g["skills"].remove(there)
        if "weapon" in after:
            if g["weapon"]["supports"] == after["weapon"]:
                g["weapon"]["supports"] = before["weapon"]
            else:
                kept.append("Weapon")
        g["changed"] = before["changed"] if g.get("changed") == after["changed"] else now()
        write_json(C.skills, g)
    char = read_char()
    for k, v in after["who"].items():
        if char.get(k) != v:
            kept.append({"level": "Level", "class": "Class"}.get(k, "Character panel"))
        elif k in before["who"]:
            char[k] = before["who"][k]
        else:
            del char[k]  # a new character did not have it yet
    if "tree" in after:
        status = tree.read(C.tree)
        current = status["current"]
        if any(current.get(k) != after["tree"].get(k) for k in ("nodes", "attributes")):
            kept.append("Passive Tree")
        else:
            if current.get("log") != after["tree"].get("log"):  # the game log has been read since then, that stays
                follower(status, read_char()).edited(before["tree"]["nodes"], everything=True)
                before["tree"]["log"] = current.get("log")
            status["current"] = before["tree"]
            write_json(C.tree, status)
    if "quests" in after and after["quests"] != before["quests"]:  # also the trials that were ticked off with the points
        if char.get("quests") != after["quests"]:
            kept.append("Quest rewards")
        elif before["quests"] is None:
            del char["quests"]
        else:
            char["quests"] = before["quests"]
    if after["who"] or "quests" in after:
        write_json(C.character, char)
    if "Passive Tree" in kept:
        add_quests_from_guide()  # the ascendancy points are still there, so their trials are done
    return kept


def guide_skill_text(g: dict, level: int) -> str:
    """Guide gems for the AI: only what applies at this level."""
    rows = []
    for s in g["skills"]:
        if build_file.applies(s.get("levels"), level):
            supports = [x for x in s["supports"] if build_file.applies(s.get("support_levels", {}).get(x), level)]
            inside = f" with {', '.join(c['skill'] for c in s['contains'])}" if s.get("contains") else ""
            rows.append(f"- {s['skill']}{inside}: {', '.join(supports) or ' / '.join((s.get('note') or 'no supports').splitlines())}")
    return "\n".join(rows)


@ai_at_work()
def ai_skills() -> dict:
    z = state()
    act = z["calculated"]["act"]
    a, g = guide_gems_for(act)
    guide = (guide_skill_text(g, int(z["char"].get("level") or 1))
             if g else "No gems of the guide have been read in for this act. Use the knowledge about the build.")
    instruction = (
        f"# Gems of the guide ({guide_label(a) if a else 'none'})\n{guide}\n\n# Task: compare the skills with the guide\n"
        f"Compare the recorded skills and supports with the guide for {'the endgame' if act >= poeitem.LAST_ACT else f'Act {act}'}. For every skill a heading "
        "`### <skill>` and 1–3 bullet points: missing or wrong supports (and what to replace them with), whether the tier fits "
        "(name uncut gems in the stash). After that missing skills, support gem capacity and Spirit. "
        "At the end **Next steps:** with 1–3 steps. Be brief."
    )
    r = ask_ai(context(z, ("knowledge", "character", "gear", "skills", "stash", "patch", "goals")) + pob_more_text(tree_too=False) + "\n\n" + instruction)
    return with_history(r, "Skills compared with the guide")


def weapon_sets_for(skill: str, equip: dict) -> list[int] | None:
    """The weapon sets with a weapon this skill works with. None if it needs no particular one, or if the game data do not say which."""
    kinds = {x.strip() for x in ((gamedata.supports().get(skill) or {}).get("weapon") or "").split(",")}
    if not kinds <= {*WEAPON_CLASSES, "Traps"}:  # “Any Melee Martial Weapon”, “Armoured Shield”
        return None
    return [n for n, both in poeitem.WEAPON_SETS.items() if any((equip.get(s) or {}).get("class") in kinds for s in both)]


def weapon_set_of(skill: str, equip: dict) -> int:
    """The weapon set that counts for this skill, because you only hold the weapons of one. As for the damage it is the first one the skill works with."""
    worn = [n for n, both in poeitem.WEAPON_SETS.items() if any(equip.get(s) for s in both)] or [1]
    words = ((gamedata.supports().get(skill) or {}).get("weapon") or "").replace(" or ", ",").split(",")
    kinds = {c for x in map(str.strip, words) if x for c in WEAPON_GROUPS.get(x, (x,))}
    hands = {n: [(equip.get(s) or {}).get("class", "") for s in poeitem.WEAPON_SETS[n]] for n in worn}
    return next((n for n, (main, other) in hands.items() if main in kinds or other and other in kinds), worn[0])


def weapon_needed(skill: str, equip: dict) -> str:
    """“needs a weapon: Bows (worn in weapon set 2)”. Empty if the game data do not say it."""
    weapon, sets = (gamedata.supports().get(skill) or {}).get("weapon"), weapon_sets_for(skill, equip)
    if weapon is None:
        return ""
    if not weapon:
        return "needs no particular weapon"
    if sets is None:  # the AI has to see for itself
        return f"needs a weapon: {weapon}"
    return f"needs a weapon: {weapon} ({'worn in weapon set ' + ' and '.join(map(str, sets)) if sets else 'NOT worn'})"


_RESERVES = re.compile(r"^Reservation: (.+)$", re.M)


def spirit_text(z: dict, groups: list[dict]) -> str:
    """For the AI: what the skills need of your Spirit, as far as their texts say it."""
    asked = {g["name"]: m[1] for g in groups if (m := _RESERVES.search(g.get("text") or ""))}
    flat = [int(m[1]) for x in asked.values() if (m := re.fullmatch(r"(\d+) Spirit(?: \(.*\))?", x))]
    has = z["calculated"]["spirit_estimated"]
    if not asked:
        return f"Spirit: {'unknown' if has is None else has}. None of the recorded skills reserves any according to its text."
    return (f"Spirit: {'unknown' if has is None else has}. Reserved, if all of these are switched on: " + ", ".join(f"{n} {x}" for n, x in asked.items())
            + (f", together {sum(flat)}" if len(flat) == len(asked) > 1 else "") + ". What their supports add to it and which of them are switched on is unknown to the app.")


def support_text(s: dict) -> str:
    """For the AI: “Magnified Area I [Increased Area of Effect] (Cost Multiplier: 130%; Supported Skills have 35% increased Area of Effect)”"""
    m = re.search(r"^Category: (.+)$", s["text"], re.M)
    other = [x.strip() for x in m[1].split(",") if not gem_norm(s["name"]).startswith(gem_norm(x))] if m else []
    costs = re.findall(r"^[\w ]*(?:Cost|Reservation|Spirit)[\w ]*: .+$", s["text"].partition("\nSupport Requirements:")[0], re.M)
    return f"{s['name']}{' [' + ', '.join(other) + ']' if other else ''} ({'; '.join([*costs, *s['effect'][:3]])})"


def skills_text(z: dict) -> str:
    if C is None or not translation.exists(C.skills):
        return "Not recorded yet."
    a = skills_answer()
    k, m = a["capacity"], a["capacity_max"]
    lines = [f"As of {a.get('changed') or '?'}. Support gem capacity used (1 per support in its colour): "
             f"Str {k['str']}, Dex {k['dex']}, Int {k['int']}; maximum (attribute/5 rounded down, as in the game): "
             + (f"Str {m['str']}, Dex {m['dex']}, Int {m['int']}." if z["calculated"]["attributes_known"] else "unknown."),
             spirit_text(z, a["groups"]),
             "A skill takes only one support of each category, so two of the same category exclude each other. All tiers of a support (I, II, III) are one category, which has the name of the "
             "support unless another one stands in [ ]. The category of supports that are not recorded is unknown apart from that."]
    for g in a["groups"]:
        i = g["info"]
        if g["weapon"]:
            lines.append(f"## Skill of an item ({g['from']}): {g['name']}" + ("" if g["name"].startswith(("Basic attack", "Punch")) else " (whether it reserves Spirit is unknown to the app)"))
        else:
            reqs = ", ".join(f"{v} {k.title()}" if k != "level" else f"Level {v}" for k, v in i["requirements"].items())
            tier = f"Level {i['level']} (gem {i['gem_level']} + {i['bonus']} from gear and passives)" if i["bonus"] else f"Level {i['level'] or '?'}"
            lines.append(f"## {g['name']} ({tier}, quality {i['quality'] or 0}%, "
                         f"{i['sockets']} support sockets, needs {reqs or 'nothing'}; {i['tags']}{'; reserves ' + r[1] if (r := _RESERVES.search(g.get('text') or '')) else ''})")
            if weapon := weapon_needed(g["name"], z["equip"]):
                lines.append(weapon[0].upper() + weapon[1:])
            if i["effect"]:
                lines.append("Values: " + "; ".join(i["effect"][:5]))
        if g["supports"]:
            lines.append("Supports: " + " | ".join(map(support_text, g["supports"])))
        else:
            lines.append("Supports: none recorded")
        if g.get("recommended"):
            lines.append("Recommended by the game (the guide comes first): " + "; ".join(
                f"Tier {e['tier']}: {', '.join(s['name'] for s in e['supports'])}" for e in g["recommended"]))
    gv = a.get("guide") or {}
    if gv.get("act"):
        lines.append(f"## Comparison with the gems of the guide ({guide_label(gv['act'])})")
        for s in gv["skills"]:
            if s["missing"] or s["extra"]:
                lines.append(f"- {s['skill']}: missing according to the guide: {', '.join(s['missing']) or 'nothing'}; "
                             f"not in the guide: {', '.join(s['extra']) or 'nothing'}")
        if gv["missing_skills"]:
            lines.append("- In the guide, but not recorded: " + ", ".join(gv["missing_skills"]))
    return "\n".join(lines)


# --- Passive tree -------------------------------------------------------------------------------

def image_python() -> Path:
    """The Python with numpy and Pillow: in a package the one the app runs with, otherwise the environment that Install.cmd creates."""
    own = updates.python_of(MAIN_DIR, window=True)
    return own if updates.kind(MAIN_DIR) == "package" and own.exists() else APP_DIR / ".venv" / "Scripts" / "python.exe"


def tree_text(z: dict) -> str:
    if not tree.there():
        return "Not recorded yet."
    try:
        status = tree.read(C.tree)
        points = point_numbers(status, z["char"])
        return tree.summary(status, z["char"].get("class", ""), z["calculated"]["act"], int(z["char"].get("level") or 1), not ai.limit_chars(), points["ascendancy"]["free"], points["passive"]["free"])
    except Exception as e:  # noqa: BLE001 - the tree must never prevent a question to the AI
        return f"Not available ({e})."


def ascendancy_points() -> int:
    """Allocated ascendancy points in the current tree (for the ascendancy trials)."""
    try:
        if not tree.there():
            return 0
        return tree.count_nodes(tree.read(C.tree)["current"]["nodes"])["ascendancy"]
    except Exception:  # noqa: BLE001
        return 0


def tree_answer(target_key: str | None = None) -> dict:
    status = tree.read(C.tree)
    if not tree.there():
        return {"status": status, "data": False}
    char = read_char()
    active = tree.active_target_key(status, int(char.get("act") or 1))
    key = target_key if tree.valid_key(status, target_key) else active
    _, g = guide_gems_for(int(char.get("act") or 1))  # a build file without a tree: show what the guide writes about it
    return {"guide_text": g.get("description", "") if g and g.get("no_tree") else "", "status": status, "data": True, "points": point_numbers(status, char), "version": tree.compact().get("version", tree.VERSION), "pictures": tree.pictures(char.get("class", "")), "target_active": active, "log": log_answer(status, char), **tree_overview(status, char, key)}


def changed_target(status: dict, key: str | None) -> str:
    """The target the page wants to change, without one the target of your act. Never another one instead of a target you have deleted in the meantime."""
    if key and not tree.valid_key(status, key):
        raise RuntimeError("Unknown tree.")
    return key or tree.key_for_act(int(read_char().get("act") or 1))


def save_tree(kind: str, nodes: dict, attributes: dict, source: str | None = None, target_key: str | None = None, clicks: bool = False) -> dict:
    """clicks: only what you have changed, as in tree.clicked. The rest stays as it is now: from the game log, a screenshot or another window."""
    if kind not in ("current", "target"):
        raise RuntimeError("Unknown tree.")
    with LOCK:
        status = tree.read(C.tree)
        if kind == "target":
            target_key = changed_target(status, target_key)
            b = tree.get_target(status, target_key)
        else:
            b = status["current"]
        old, old_at = b["nodes"], b.get("attributes", {})
        kn, at = tree.check(*((tree.clicked(old, nodes), tree.clicked(old_at, attributes)) if clicks else (nodes, attributes)))
        if kind == "current" and kn != old:
            follower(status, read_char()).edited(kn, everything=bool(source))
        b.update({"nodes": kn, "attributes": at, "changed": now()})
        if source:  # import from a screenshot: new basis
            b["source"] = source
            for f in ("edited", *tree.GUIDE_FIELDS):
                b.pop(f, None)
        elif kn != old or at != old_at:  # clicks in the app
            b["edited"] = now()
        write_json(C.tree, status)
        txt = tree.change_text(old, kn, read_char().get("class", ""))
    if txt:
        add_to_history(f"Passive tree ({'current' if kind == 'current' else 'target ' + tree.quoted_name(tree.read(C.tree), target_key)}) {txt}")
    if kind == "current":
        add_quests_from_guide()  # ascendancy points → tick off the ascendancy trials
    return tree_answer(target_key if kind == "target" else None)


def is_jpeg(picture: Path) -> bool:
    """The copy is always called .png, so its first bytes say it."""
    try:
        with open(picture, "rb") as f:
            return f.read(2) == b"\xff\xd8"
    except OSError:
        return False


def tree_screenshot(kind: str, picture: dict, target_key: str | None = None) -> dict:
    """Recognises allocated nodes in a screenshot and puts them into the current or the target tree."""
    if kind not in ("current", "target"):
        raise RuntimeError("Unknown tree.")
    if not image_python().exists():
        raise RuntimeError("Image analysis is not set up: run Install.cmd.")
    class_, asc = tree.find_class(read_char().get("class", ""))
    if not class_:
        raise RuntimeError("The character’s class is unknown.")
    here, target, NODES = C.dir, C.images / "_tree.png", tree.compact()["nodes"]
    source = take_picture(picture, target)
    result = read_picture("tree_image.py", tree.DIR / "compact.json", target, class_["start"], *sorted({NODES[a["start"]]["a"] for a in ([asc] if asc else class_["ascendancies"])}))
    if not result.get("nodes"):
        raise RuntimeError("The screenshot shows no path from the class start, nothing was changed. Please capture the "
                           "tree so that the centre with the starting point is visible.")
    with LOCK:
        still(here)
        status = tree.read(C.tree)
        if kind == "target":
            target_key = changed_target(status, target_key)
            b = tree.get_target(status, target_key)
        else:
            b = status["current"]
        old, before = set(b["nodes"]), {f: dict(b[f]) for f in ("nodes", "attributes")}
        _, asc = tree.find_class(read_char().get("class", ""))
        # Target: if the screenshot shows (almost) the whole tree so far, it is authoritative and replaces the target completely
        # (only the ascendancy stays). A partial view only replaces its own area, so that it does not overwrite everything.
        # Current: screenshots of the game are often zoomed in, the visible area is replaced. Cut-off branches are always dropped.
        x0, y0, x1, y1 = result["area_rect"]
        old_main = [k for k in b["nodes"] if not NODES[k].get("a")]
        inside = sum(1 for k in old_main if x0 <= NODES[k]["x"] <= x1 and y0 <= NODES[k]["y"] <= y1)
        whole = kind == "target" and (not old_main or inside / len(old_main) >= 0.9)
        area = [-1e9, -1e9, 1e9, 1e9] if whole else result["area_rect"]
        new = tree.take_over(b, result["nodes"], area, class_["start"], asc["start"] if asc else None)
        answer = save_tree(kind, new, b["attributes"], source=source, target_key=target_key)
    answer["import"] = {"added": sorted(set(new) - old), "removed": sorted(old - set(new)), "whole": whole,
                        "recognised": len(result["nodes"]), "source": source, "before": before, "jpeg": is_jpeg(target),
                        "guessed": [k for k in result.get("guessed") or () if k in new], "apart": n if (n := len(result.get("separated") or ())) > 2 else 0}  # a single golden line can also be something else
    return answer


# --- Overlay ----------------------------------------------------------------------------------------

def foreground() -> dict:
    """Is the game in the foreground right now? The overlay asks for this to claim its key only then
    and to close as soon as another window becomes active (pid). Does not reveal any window titles."""
    if os.name != "nt":
        return {"game": False, "pid": 0}
    u = ctypes.windll.user32
    h = u.GetForegroundWindow()
    pid = wt.DWORD()
    u.GetWindowThreadProcessId(h, ctypes.byref(pid))
    title = ctypes.create_unicode_buffer(128)
    u.GetWindowTextW(h, title, 128)
    class_ = ctypes.create_unicode_buffer(64)
    u.GetClassNameW(h, class_, 64)
    game = title.value == "Path of Exile 2" or class_.value == "POEWindowClass"
    if not game:
        return {"game": False, "pid": pid.value}
    r = wt.RECT()
    u.GetWindowRect(h, ctypes.byref(r))
    return {"game": True, "pid": pid.value, "rect": [r.left, r.top, r.right, r.bottom]}


def playing() -> bool:
    """The game is in front, or the overlay on top of it."""
    front = foreground()
    return front["game"] or bool(front["pid"]) and front["pid"] == OVERLAY["pid"] and game_window() == "open"


def focus_game() -> bool:
    """Gives the keyboard focus back to the game window (overlay closed). Windows only lets the program in front
    change the foreground: so attach briefly to its input thread (the overlay).
    No keys are simulated, the game does not receive any input."""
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
    front = u.GetForegroundWindow()
    if front == hwnd:
        return True
    foreign = u.GetWindowThreadProcessId(front, None) if front else 0
    own = k.GetCurrentThreadId()
    attached = bool(foreign and foreign != own and u.AttachThreadInput(own, foreign, True))
    try:
        if u.IsIconic(hwnd):
            u.ShowWindow(hwnd, 9)  # SW_RESTORE
        u.BringWindowToTop(hwnd)
        ok = bool(u.SetForegroundWindow(hwnd))
    finally:
        if attached:
            u.AttachThreadInput(own, foreign, False)
    return ok and u.GetForegroundWindow() == hwnd


def overlay_program() -> Path | None:
    places = [MAIN_DIR / updates.PROGRAMS / (updates.current_programs(MAIN_DIR) or "-") / "electron", APP_DIR / "overlay" / "node_modules" / "electron" / "dist"]
    return next((p / "electron.exe" for p in places if (p / "electron.exe").exists()), None)


def start_overlay() -> bool:
    """False if it is not installed."""
    exe = overlay_program()
    if not exe:
        translation.report("Overlay not installed: run Install.cmd.", stamp=False)
        return False
    stop_old_overlays()
    fl = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([str(exe), str(APP_DIR / "overlay"), f"--port={STATUS['port']}"], cwd=str(APP_DIR / "overlay"),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=fl)
    translation.report("Overlay started: press F2 in the game (can be changed in the overlay under ⚙).", stamp=False)
    return True


def stop_old_overlays() -> None:
    """An overlay from the previous start would block the new one (only one can run) and would still have the
    old token: reading would work, saving would not (403). So it is closed before the start."""
    folder = str(APP_DIR / "overlay").replace("'", "''")
    command = ("Get-CimInstance Win32_Process -Filter \"Name='electron.exe'\" | Where-Object { $_.CommandLine -like "
               f"('*' + [WildcardPattern]::Escape('{folder}') + '*') -and $_.CommandLine -notlike '*--type=*' }} | ForEach-Object {{ $_.ProcessId }}")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", command], capture_output=True, text=True,
                             encoding="oem", errors="replace", timeout=20, creationflags=NO_WINDOW).stdout or ""
    except (OSError, subprocess.SubprocessError, LookupError):
        return
    pids = [p for p in out.split() if p.isdigit()]
    for pid in pids:
        subprocess.run(["taskkill", "/PID", pid, "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
    if pids:
        translation.report("Old overlay stopped.", stamp=False)
        time.sleep(0.8)


# --- Backup, autostart, quitting -------------------------------------------------------------------

BACKUP_DAYS = 14


def common_files() -> list[Path]:
    """What belongs to all characters: the settings and the list of the characters."""
    return [settings_file(), BASE / characters.INDEX_NAME]


def make_backup() -> Path | None:
    """Once a day: copies all data files of the character folder to archive\\backups\\daily\\<date>, and the settings and the list of the characters with them.
    The last 14 days are kept."""
    target = C.archive / "backups" / "daily" / f"{datetime.now():%Y-%m-%d}"
    mark = target.with_name(target.name + ".unfinished")  # is there as long as files are being copied
    if target.exists() and not mark.exists():
        return None
    for old in target.parent.glob("*.unfinished"):  # interrupted, with only some of the files
        shutil.rmtree(old.with_suffix(""), ignore_errors=True)
        if not old.with_suffix("").exists():
            old.unlink()
    target.parent.mkdir(parents=True, exist_ok=True)
    mark.touch()
    target.mkdir(exist_ok=True)
    for p in [*C.dir.iterdir(), *common_files()]:
        if p.is_file() and p.suffix.lower() in (".json", ".md", ".txt") and not p.name.endswith(".tmp"):
            shutil.copy2(p, target / p.name)
    mark.unlink()
    days = sorted(x for x in target.parent.iterdir() if x.is_dir())
    for old in days[:-BACKUP_DAYS]:
        shutil.rmtree(old, ignore_errors=True)
    return target


def backup_before_update(version: str) -> None:
    """Copies the data files of all characters to archive\\backups\\before <version>, and what belongs to all of them next to it."""
    for p in characters.profiles(BASE):
        folder = BASE / p["folder"]
        target = folder / "archive" / "backups" / f"before {version}"
        target.mkdir(parents=True, exist_ok=True)
        for f in [*folder.iterdir(), *common_files()]:
            if f.is_file() and f.suffix.lower() in (".json", ".md", ".txt") and not f.name.endswith(".tmp"):
                shutil.copy2(f, target / f.name)


# --- Updates ----------------------------------------------------------------------------------------

UPDATE: dict = {"found": None, "checked": None, "step": None, "percent": 0, "error": None}
UPDATE_CHECK_H = 24


# --- Self-test ---------------------------------------------------------------------------------------

OVERLAY: dict = {"at": None, "key": "F2", "taken": False, "version": "", "game_seen": False, "room": (), "shows": (), "pid": 0}  # what the overlay says about itself with every look at the window
ROOM = game_keys.Room()
_KEYS: dict = {"of": None, "found": {}}


def keys_of_game() -> dict:
    """The keys that open windows in the game. Read again when the game has written its settings file."""
    changed = GAME_SETTINGS.stat().st_mtime_ns if GAME_SETTINGS.exists() else None
    if changed != _KEYS["of"]:
        _KEYS.update(of=changed, found=game_keys.bindings(read(GAME_SETTINGS)) if changed else {})
    return _KEYS["found"]


def room_loop() -> None:
    """Follows the keys that open a window in the game, only if the overlay asks for it and only while the game is in front."""
    keys, read_at = {}, 0.0
    while True:
        try:
            if not OVERLAY["room"] or time.monotonic() - (OVERLAY["at"] or 0) > 3:
                ROOM.pause()
                ROOM.everything_closed()
                time.sleep(.5)
                continue
            if not foreground()["game"]:
                ROOM.pause()
                time.sleep(.1)
                continue
            if time.monotonic() - read_at > 5:
                keys, read_at = keys_of_game(), time.monotonic()
            ROOM.look(keys, OVERLAY["room"])
            time.sleep(.025)
        except Exception as e:  # noqa: BLE001 - the overlay stays where it is then
            translation.report(f"Keys of the game: {e}")
            time.sleep(5)


def game_window() -> str:
    """open, minimised or closed. Only asks Windows for the window, nothing in the game is touched."""
    if os.name != "nt":
        return "unknown"
    u = ctypes.WinDLL("user32")
    u.FindWindowW.argtypes, u.FindWindowW.restype, u.IsIconic.argtypes = [wt.LPCWSTR, wt.LPCWSTR], wt.HWND, [wt.HWND]
    h = u.FindWindowW("POEWindowClass", None) or u.FindWindowW(None, "Path of Exile 2")
    return "closed" if not h else "minimised" if u.IsIconic(h) else "open"


def can_write(folder: Path) -> bool:
    p = folder / f"self-test-{secrets.token_hex(4)}.tmp"
    try:
        p.write_text("ok", encoding="ascii")
        return p.read_text(encoding="ascii") == "ok"
    except OSError:
        return False
    finally:
        try:
            p.unlink(missing_ok=True)
        except OSError:
            pass


def self_test_facts() -> dict:
    data, running, last = gamedata.status(), STATUS.get("game_data") or {}, STATUS.get("last") or {}
    try:
        log = f"{datetime.fromtimestamp(GAME_LOG.stat().st_mtime):%Y-%m-%d %H:%M}" if GAME_LOG else ""
    except OSError:
        log = ""
    try:
        nodes = len(tree.compact()["nodes"]) if tree.there() else 0
    except (OSError, ValueError, KeyError):
        nodes = 0
    code = language_of_game()
    chosen = not ai.off()
    return {"version": updates.VERSION, "kind": updates.kind(MAIN_DIR), "system": f"{platform.system()} {platform.release()} ({platform.version()})", "python": platform.python_version(),
            "language": language(), "game_language": "English" if code == "en" else game_language.LANGUAGES[code]["name"], "window": game_window(), "offline": OFFLINE,
            "admin": os.name == "nt" and bool(ctypes.windll.shell32.IsUserAnAdmin()), "log": log, "logger": STATUS["logger"], "last_item": last.get("time") or "",
            "data_running": bool(running.get("running")), "data_checked": data.get("checked") or "", "data_error": running.get("error") or (data.get("failed") or {}).get("error") or "", "tree": nodes,
            "writable": can_write(BASE) and can_write(C.dir) and can_write(APP_DIR),
            "overlay": {**OVERLAY, "installed": overlay_runs() or bool(overlay_program()), "running": overlay_runs()},
            "ai": {"chosen": chosen, "provider": f"{ai.provider()} {ai.model()}".strip() if chosen else "", "name": ai.display_name() if chosen else "", "missing": ai.not_ready() if chosen else None}}


def self_test_answer(page: list[str]) -> dict:
    """page: errors of the interface. What is private is taken out of the text: names of the characters and of the PC, folders, addresses, keys."""
    facts = self_test_facts()
    points = self_test.check(facts)
    env = os.environ
    folders = [str(p) for p in (BASE, APP_DIR, Path.home(), *([GAME_LOG.parent] if GAME_LOG else []))] + [env.get(k, "") for k in ("LOCALAPPDATA", "APPDATA", "TEMP", "OneDrive")]
    classes = {"druid", "duelist", "huntress", "marauder", "mercenary", "monk", "ranger", "shadow", "sorceress", "templar", "warrior", "witch"}  # a folder is often called like the class, that is not private
    names = [n for n in (*character_names(), *(p["folder"] for p in characters.profiles(BASE)), C.dir.name) if n and n.lower() not in classes]
    names += [env.get(k, "") for k in ("USERNAME", "COMPUTERNAME", "USERDOMAIN")] + [Path.home().name]
    return {"points": points, "report": self_test.text(facts, points, [*translation.RECENT, *(f"Page: {x}" for x in page)], folders, names)}


def update_status() -> dict:
    """For every page: the hint at the top and what the dialog needs to know."""
    found = UPDATE["found"]
    return {"version": updates.VERSION, "available": found and found["version"], "failed": updates.failed(MAIN_DIR), "step": UPDATE["step"], "percent": UPDATE["percent"],
            "error": UPDATE["error"], "result": updates.result(MAIN_DIR)}


def update_details() -> dict:
    """For the dialog: what has changed since the installed version, and how big the download is."""
    found, how = UPDATE["found"], updates.kind(MAIN_DIR)
    d = {**update_status(), "kind": how, "checked": UPDATE["checked"], "at_start": ai._read().get("update_check", True) is not False}
    if found:
        info = found["info"]
        d.update(changes=updates.changes(info.get("changelog") or {}, language(), updates.VERSION, found["version"], info.get("all_changes")), page=found["page"],
                 size=info[updates.download_kind(MAIN_DIR, info)]["size"])
    return d


def own_changelog() -> list[dict]:
    """What is new in the installed version and the ones before."""
    logs = {"en": read(APP_DIR.parent / "CHANGELOG.md")}  # English is the source and has no file of its own
    if language() != "en":
        logs[language()] = read(APP_DIR.parent / f"CHANGELOG.{language()}.md")
    return updates.changes(logs, language(), "0.0.0", updates.VERSION, updates.all_changes(APP_DIR.parent))


def look_for_update() -> None:
    UPDATE["error"] = None
    try:
        UPDATE["found"] = updates.look()
        UPDATE["checked"] = now()
    except gamedata.UNREADABLE as e:
        UPDATE["error"] = "GitHub cannot be reached. Please try again later."
        translation.report(f"Looking for updates: {e}")


def update_loop() -> None:
    """Looks shortly after the start and then once a day, if it is not switched off."""
    time.sleep(8)
    while True:
        try:
            if ai._read().get("update_check", True) is not False:
                look_for_update()
        except Exception as e:  # noqa: BLE001 - tomorrow again
            translation.problem(e, "update_loop")
        time.sleep(UPDATE_CHECK_H * 3600)


def update_runs() -> None:
    """The app has got as far as this, so an update is done. More than once, because another program can have the file open: without this note the next start would bring the old version back."""
    for wait in (0, 10, 60):
        time.sleep(wait)
        updates.it_runs(MAIN_DIR)


def install_update() -> None:
    """After a click on “Update now”. Runs in its own thread, the dialog shows the progress."""
    found = UPDATE["found"]
    if updates.kind(MAIN_DIR) == "git":
        raise RuntimeError("This folder was cloned with Git. Get the new version with “git pull”.")
    if not found:
        raise RuntimeError("There is no newer version.")
    if UPDATE["step"]:
        raise RuntimeError("The update is already running.")
    UPDATE.update(step="download", percent=0, error=None)

    def run() -> None:
        placed = False
        try:
            updates.undo(MAIN_DIR)  # before anything else: a new backup of a mixture would be the end of the old files
            info = found["info"]
            entry = info[updates.download_kind(MAIN_DIR, info)]
            archive = MAIN_DIR / updates.WORK / "download" / entry["name"]
            updates.download(found["files"][entry["name"]], archive, entry, lambda p: UPDATE.update(percent=p))
            UPDATE.update(step="check", percent=100)
            root = updates.unpack(archive, MAIN_DIR / updates.WORK / "new")
            UPDATE["step"] = "backup"
            backup_before_update(found["version"])
            UPDATE["step"] = "replace"
            updates.put_in_place(MAIN_DIR, root)
            placed = True
            UPDATE["step"] = "restart"
            translation.report(f"Update to {found['version']} installed, restarting.")
            args = [a for a in sys.argv[1:] if a not in ("--no-browser", "--kein-browser")] + ["--no-browser"]
            updates.restart(MAIN_DIR, STATUS["port"], found["version"], args)
            time.sleep(1.5)  # so that the page still gets this step
            end_app()
        except Exception as e:  # noqa: BLE001 - the old version is still there and goes on running
            updates.give_up(MAIN_DIR, placed)
            translation.report(f"Update failed: {e}")
            UPDATE.update(step=None, error=str(e) if isinstance(e, RuntimeError) else f"The update did not work: {trouble.text(e, 'GitHub')}")
    threading.Thread(target=run, daemon=True).start()


def backup_loop() -> None:
    while True:
        try:
            s = make_backup()
            if s:
                translation.report(f"Backup: {s}")
        except Exception as e:  # noqa: BLE001
            translation.report(f"Backup failed: {e}")
        time.sleep(3600)


AUTOSTART_LNK = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "PoE 2 Armory.lnk"


def read_shortcut(content: bytes) -> tuple[str, str]:
    """(program, arguments) of a .lnk, see [MS-SHLLINK]. Empty: it does not say."""
    try:
        flags, at, texts = struct.unpack_from("<I", content, 20)[0], 0x4C, {}
        if content[:4] != b"\x4c\0\0\0" or not flags & 0x80:  # Windows writes its texts as UTF-16
            return "", ""
        if flags & 1:  # a list of ids
            at += 2 + struct.unpack_from("<H", content, at)[0]
        program = ""
        if flags & 2:
            size, head, kinds, _, path, _, rest, *_ = struct.unpack_from("<7I", content, at)
            if kinds & 1:  # on a drive of this PC
                wide = head >= 0x24
                path, rest = struct.unpack_from("<2I", content, at + 28) if wide else (path, rest)
                info = content[at:at + size]
                program = "".join(info[x:].decode("utf-16-le", "ignore").split("\0")[0] if wide else info[x:].split(b"\0")[0].decode("mbcs" if os.name == "nt" else "latin-1", "replace") for x in (path, rest))
            at += size
        for bit in (4, 8, 0x10, 0x20):  # description, relative path, folder, arguments
            if flags & bit:
                n = 2 * struct.unpack_from("<H", content, at)[0]
                texts[bit] = content[at + 2:at + 2 + n].decode("utf-16-le", "replace")
                at += 2 + n
        return program, texts.get(0x20, "")
    except (struct.error, ValueError):
        return "", ""


def autostart_leads_to() -> tuple[str, str, str]:
    """(“ours”, “other” or “gone”, program, arguments) of the shortcut that is there. “other”: another Armory on this PC, “gone”: nothing is there any more.
    One that does not name a server.py was made by hand and counts as ours."""
    program, arguments = read_shortcut(AUTOSTART_LNK.read_bytes())
    app = m[1] if (m := re.search(r'"([^"]*server\.py)"', arguments)) else ""
    if not app:
        return "ours", program, arguments
    if not os.path.exists(app):
        return "other" if "?" in app else "gone", program, arguments  # letters that could not be written. It would be the same after every start
    return "ours" if os.path.samefile(app, APP_DIR / "server.py") else "other", program, arguments


def autostart_on() -> bool:
    return AUTOSTART_LNK.exists() and autostart_leads_to()[0] == "ours"


def set_autostart(on: bool) -> bool:
    """Shortcut in the startup folder: starts the app invisibly (pythonw) when you sign in, without a browser."""
    if not on:
        if AUTOSTART_LNK.exists() and autostart_leads_to()[0] != "other":
            AUTOSTART_LNK.unlink(missing_ok=True)
        return False
    pyw = updates.python_of(MAIN_DIR)
    quoted = lambda path: '"' + re.sub(r"\\$", r"\\\\", str(path)) + '"'  # noqa: E731 - “D:\”: a single one would take the quotation mark behind it as a letter
    args = f'-X utf8 {quoted(APP_DIR / "server.py")} --base {quoted(BASE)} --no-browser'
    if GAME_LOG and GAME_LOG != find_game_log():
        args += f' --game-log "{GAME_LOG}"'  # the app would not find it by itself
    ps = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:TARGET); $s.TargetPath = $env:PROG; "
          "$s.Arguments = $env:ARGS; $s.WorkingDirectory = $env:FOLDER; $s.Description = 'PoE 2 Armory'; $s.Save()")
    environment = {**os.environ, "TARGET": str(AUTOSTART_LNK), "PROG": str(pyw), "ARGS": args, "FOLDER": str(APP_DIR)}
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], env=environment, capture_output=True, timeout=30, creationflags=NO_WINDOW)
    return autostart_on()


def refresh_autostart() -> None:
    """The shortcut follows the app: after its folder was moved, and after an update that brings another Python in another folder. One of another Armory stays as it is."""
    if not AUTOSTART_LNK.exists():
        return
    leads_to, program, arguments = autostart_leads_to()
    programs, now = str(MAIN_DIR / updates.PROGRAMS).lower(), (updates.current_programs(MAIN_DIR) or "").lower()
    old = program.lower().startswith(programs) and now not in program.lower() or program and "?" not in program and not os.path.exists(program)
    broken = re.search(r'--base "[^"]*[^"\\]\\" ', arguments)  # in the root of a drive, up to 1.19.0
    if leads_to == "gone" or leads_to == "ours" and (old or broken):
        set_autostart(True)


def end_app() -> None:
    """Ollama too, if the app has started it: what belongs to the end of Python does not run with _exit, and the version after an update no longer knows that it is its own."""
    try:
        keep_waiting_items()
        ai.stop_ollama()
    finally:
        os._exit(0)


def quit_soon() -> None:
    """Quits the app shortly after the answer (tray icon “Quit Armory”)."""
    def gone():
        time.sleep(0.4)
        end_app()
    threading.Thread(target=gone, daemon=True).start()


# --- Only one instance ------------------------------------------------------------------------------

PORTS = 20  # so many the app tries, one after the other


class SingleServer(ThreadingHTTPServer):
    """With SO_REUSEADDR Windows would allow two servers on the same port: requests would then go to the old
    or the new one at random, and both clipboard loggers would save every item."""
    allow_reuse_address = False
    request_queue_size = 128  # a browser opens several connections at once; with the default of 5 Windows refuses some of them

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request, client_address):
        # Browser or overlay cut the connection (e.g. when quitting): harmless, do not report it.
        # All other errors still show up in the console window.
        if isinstance(sys.exc_info()[1], (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


def _is_armory(port: int) -> bool:
    """Does the program on this port answer with the page of this app?"""
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=3) as r:
            return b"<title>PoE 2 Armory</title>" in r.read(4000)
    except (OSError, ValueError):
        return False


def folder_mark() -> str:
    """Says which folder with characters this app uses, without naming it."""
    return hashlib.sha256(os.path.normcase(BASE.resolve()).encode("utf-8", "surrogatepass")).hexdigest()[:16]


def armory_here(ports) -> int | None:
    """The port on which an Armory with the same folder already runs. A second one would save every item twice.
    Whatever this app could take itself is free, so usually nobody has to be asked. The others are asked all at the same time."""
    def taken(port: int) -> bool:
        try:
            SingleServer(("127.0.0.1", port), Handler).server_close()
        except OSError:
            return True
        return False

    def ask(port: int) -> bool:
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{port}/api/version", timeout=1.5) as r:
                return json.loads(r.read(1000)).get("folder") == folder_mark()
        except (OSError, ValueError, AttributeError, http.client.HTTPException):
            return False
    import http.client
    import urllib.request
    from concurrent.futures import ThreadPoolExecutor
    busy = [p for p in ports if taken(p)]
    if not busy:
        return None
    with ThreadPoolExecutor(len(busy)) as pool:
        return next((p for p, same in zip(busy, pool.map(ask, busy)) if same), None)


ALONE_S = 20  # the first one can still be starting
_MARKS: dict[Path, io.IOBase] = {}  # open as long as the app runs


def mark_folder(port: int) -> int | None:
    """None: from now on this app is the one that uses these characters. Otherwise the port of the one that already does, 0 if that is not known. armory_here() only finds one
    that answers on a port it asks. The mark is not in the folder, a program that keeps it in a cloud would stumble over it. It ends with the process, also if that is killed."""
    p = Path(tempfile.gettempdir()) / f"poe2-armory-{folder_mark()}.lock"
    if p in _MARKS:
        return None
    try:
        f = open(p, "a+b", buffering=0)
    except OSError:  # better two apps than none
        return None
    try:
        f.seek(1000)  # behind the port, which the others have to read
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        with f, contextlib.suppress(OSError):
            f.seek(0)
            number = f.read(5)
            return int(number) if number.isdigit() else 0
        return 0
    _MARKS[p] = f
    with contextlib.suppress(OSError):  # a full disk
        f.truncate(0)
        f.write(b"%d" % port)
    return None


def another_one(port: int, first: bool) -> int | None:
    """The port of an Armory that uses the same characters, for example one with another --port. first: the version before an update may still be ending, and it must not stop this one."""
    until = time.monotonic() + ALONE_S
    while (used := mark_folder(port)) is not None:
        if used and not first and armory_here([used]):
            return used
        if time.monotonic() > until:
            if first:
                return None
            sys.exit(translation.ls("Another Armory is using these characters, but it does not answer. Quit it first: tray icon → “Quit Armory”. If there is no icon, restart your PC."))
        time.sleep(.2)
    return None


def open_running(port: int) -> None:
    language()
    url = f"http://127.0.0.1:{port}/"
    translation.report(f"PoE 2 Armory is already running: {url}", stamp=False)
    webbrowser.open(url)


def stop_old_instances(port: int) -> list[int]:
    """If an Armory is still running on the port (e.g. in an old console window), it is closed together with its overlay.
    Only what is proven to be the server.py of this app is closed."""
    if os.name != "nt":
        return []
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, encoding="oem",
                             errors="replace", timeout=15, creationflags=NO_WINDOW).stdout or ""
    except (OSError, subprocess.SubprocessError, LookupError):
        return []
    pids = {int(m.group(1)) for m in re.finditer(rf"^\s*TCP\s+127\.0\.0\.1:{port}\s+0\.0\.0\.0:0\s+\S+\s+(\d+)\s*$", out, re.M)}
    pids.discard(os.getpid())
    stopped = []
    for pid in sorted(pids):
        try:
            cmd = subprocess.run(["powershell", "-NoProfile", "-Command",
                                  f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}').CommandLine"],
                                 capture_output=True, text=True, encoding="oem", errors="replace", timeout=20,
                                 creationflags=NO_WINDOW).stdout or ""
        except (OSError, subprocess.SubprocessError, LookupError):
            continue
        if "server.py" in cmd and _is_armory(port):
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
            stopped.append(pid)
    if stopped:
        time.sleep(1.0)
    return stopped


# --- Sync with the character panel -------------------------------------------------------------

PLACE_ACT = {**{town.lower(): act for town, act in campaign.TOWN_ACT.items()}, "ardura caravan": 2}


def change_character(d: dict) -> None:
    """Level, act, charm slots and quests that you have changed in the app. picks: {quest: which of several rewards you have taken}.
    earlier: the setup, it is not known when you did these quests"""
    with LOCK:
        char = read_char()
        for k in ("level", "act"):
            if d.get(k) is not None:
                char[k] = int(d[k])
        if "charm_slots" in d:  # None: the app counts them
            char["charm_slots"] = max(1, min(len(poeitem.CHARM_SLOTS), int(d["charm_slots"]))) if d["charm_slots"] else None
        yours = [k for k, v in (d.get("quests") or {}).items() if v]
        for q in char.get("quests", []):
            if q["id"] in (d.get("quests") or {}):
                q["done"] = bool(d["quests"][q["id"]])
                q["done_at"] = now()
                if not q["done"]:
                    if q.pop("from_log", None):
                        char["points_back"] = now()
                    there = (char.get("sync") or {}).get("unknown_rewards") or []
                    if not q.pop("pick", None) and q["id"] in there:  # nobody has named a reward: you did not have one when you entered your values
                        there.remove(q["id"])
                if d.get("earlier") or not q["done"]:
                    q.pop("done_at")
            if q["id"] in (d.get("picks") or {}):
                q["pick"], q["done"] = str(d["picks"][q["id"]]), True
        if d.get("quests") or d.get("picks"):
            char["quests"] = campaign.apply_choices(char.get("quests", []), read(C.guide), translation.english)[0]
        if d.get("side_quests"):
            char["side_quests"] = sorted({*quests.ticked(char.get("side_quests") or [], quests.load(language_of_game(), True)["quests"]), *(k for k, v in d["side_quests"].items() if v)} - {k for k, v in d["side_quests"].items() if not v})
        certain = settle_points(char, points_open(char), yours)
        write_json(C.character, char)
    tell_points(certain)


def sync_values(char: dict, equip: dict, d: dict) -> None:
    """Puts the values of the character panel into char. equip: the gear they belong to. What comes neither from it nor from quests is the base.
    A field that was left empty says nothing: its value stays what the app had, and unknown if it had none."""
    t, before = poeitem.total(equip), poeitem.calculate(equip, char) if char.get("sync") else {}
    place_act = int(d.get("place_act") or PLACE_ACT.get(str(d.get("place") or "").strip().lower()) or char.get("act", 1))
    char["base_attributes"] = {a: int(d[a]) - t.get(a, 0) for a in poeitem.ATTRS}
    q = poeitem.quest_bonuses({"quests": char.get("quests", [])})  # without the last sync, this is a new one
    entered = lambda k: int(d[k]) if d.get(k) is not None else before.get(f"{k}_estimated")  # noqa: E731
    pen = poeitem.penalty(char, place_act)
    uncapped = d.get("resi_uncapped") or d.get("resi") or {}
    known = {e: t.get("res_" + e, 0) + q[e] + (pen if e != "chaos" else 0) for e in poeitem.ELEMENTS}
    char["other_resi"] = {e: int(uncapped[e]) - known[e] if uncapped.get(e) is not None else (char.get("other_resi") or {}).get(e, 0) for e in poeitem.ELEMENTS}
    if d.get("level"):
        char["level"] = int(d["level"])
    if d.get("act"):
        char["act"] = int(d["act"])
    char["sync"] = {
        "time": now(), "place_act": place_act, "level": char["level"], **{k: entered(k) for k in ("life", "es", "mana", "spirit")},
        "life_from_gear": t["life_eq"], "enchants": True,
        "gear_at_sync": {k: t.get(k, 0) for k in ("life_eq", "es", "mana", "spirit", "armour", "evasion")},
        "quest_at_sync": {k: q.get(k, 0) for k in ("life", "spirit", *poeitem.ATTRS)}, "unknown_rewards": campaign.unknown_rewards(char.get("quests", [])),
        "str": int(d["str"]), "dex": int(d["dex"]), "int": int(d["int"]),
        "resi_uncapped": {e: known[e] + char["other_resi"][e] if before or uncapped.get(e) is not None else None for e in poeitem.ELEMENTS},
        "place": str(d.get("place") or (char.get("sync") or {}).get("place") or "").strip()[:60],
        **{k: int(d[k]) for k in ("armour_pct", "evasion_pct", "block_pct", "armour", "evasion") if d.get(k) is not None},
        **({"source": d["source"]} if d.get("source") else {}),
    }


def sync_character(d: dict) -> dict:
    with LOCK:
        char = read_char()
        if d.get("place"):  # read from a screenshot or typed in the language of the game
            d = {**d, "place": place_in_english(str(d["place"]).strip())}
        sync_values(char, read_gear()[0], {k: v for k, v in d.items() if k != "source"})
        write_json(C.character, char)
        image = C.images / "_import.png"
        if d.get("use_image") and image.exists():
            current = C.images / "character-panel.png"
            if current.exists():
                C.archive.mkdir(exist_ok=True)
                file_stamp = datetime.fromtimestamp(current.stat().st_mtime).strftime("%Y-%m-%d_%H%M")
                translation.patiently(os.replace, current, C.archive / f"character-panel_{file_stamp}.png")
            translation.patiently(os.replace, image, current)
        remember_sync()
        return char


# --- HTTP ----------------------------------------------------------------------------------------

def market_info(item: dict | None) -> dict | None:
    """Price of a market offer, checked against the stash (how much you have, whether it is enough, which share)."""
    p = (item or {}).get("price")
    if not p:
        return None
    has = None
    if p["name"]:
        has = read_stash()["items"].get(p["name"], {}).get("amount")  # never copied: nobody knows how many there are
    name = p["name"] or p["short"]
    return {**p, "display": f"{p['quantity']:g} {name}", "has": has,
            "affordable": None if has is None else has >= p["quantity"],
            "share": round(100 * p["quantity"] / has) if has else None}


def market_bought(text: str) -> tuple[str, str]:
    """Market item bought: removes the price note from the text and takes the price off the stock.
    Returns (text without the note, addition for the history); unchanged for items that are not from the market."""
    item = poeitem.parse(text) or {}
    p = item.get("price")
    if not p:
        return text, ""
    without = re.sub(r"(?m)^-{8}\s*\nNote: .*(?:\n|$)", "", text).rstrip()
    without = re.sub(r"(?m)^Note: ~(?:b/o|price) .*(?:\n|$)", "", without).rstrip().rstrip("-").rstrip()
    addition = f" (bought on the market for {p['quantity']:g} {p['name'] or p['short']}"
    entry = read_stash()["items"].get(p["name"]) if p["name"] else None
    if entry and entry.get("amount") is not None:
        rest = max(0, round(entry["amount"] - p["quantity"]))
        set_stash(p["name"], rest, entry.get("class", ""))
        addition += f", now {rest} in the stash"
    return without, addition + ")"


def market_text(m: dict) -> str:
    """For the AI: price and whether you can afford it, calculated by the app."""
    if m["has"] is None:
        status = f"Amount of {m['name']} in the stash: unknown, the player has not copied it." if m["name"] else f"The app does not know the currency “{m['short']}”, amount unknown."
    elif not m["affordable"]:
        status = f"In the stash: {m['has']:g} {m['name']} → NOT affordable."
    else:
        status = f"In the stash: {m['has']:g} {m['name']} → affordable, costs {m['share']}% of this currency."
    return f"Market offer by another player: price {m['display']} ({'buyout' if m['kind'] == 'b/o' else 'asking price'}). {status}"


def add_summary(comparison: dict | None, z: dict) -> None:
    """The short answer above the comparison, after the numbers of Path of Building 2 are in it."""
    now_ = z["calculated"]
    item_summary.add(comparison, now_["act"], (now_.get("life_estimated") or 0) + (now_.get("es_estimated") or 0), focus())


def drops_with_comparison() -> list[dict]:
    z, stash = state(), read_stash()["items"]
    archive, asked = archived_drops(), pob_ready()
    return [drop_with_comparison(d, z, stash, archive, asked) for d in read_drops()]


def drop_with_comparison(d: dict, z: dict, stash: dict, archive: list[dict], asked: pob_calc.Asked | None) -> dict:
    item = poeitem.parse(d["text"])
    market = market_info(item)
    comparison = with_replaced(poeitem.compare(item, z["equip"], z["char"], d["vendor"] or bool(market)), item) if item else None
    pob_for(item, d["text"], comparison, z["equip"], asked)
    add_summary(comparison, z)
    h = craft_origin(d, z["equip"], archive) if item and not market else None
    return {**d, "item": gamedata.enrich(item), "market": market, "crafting": crafts.short(crafts.steps(item, stash, False)),
            "base": gamedata.better_base(item, int(z["char"].get("level") or 1)),
            "comparison": comparison,
            "craft": {k: h[k] for k in ("kind", "name", "time")} if h else None,
            "verdict": ai_verdict(item["name"], d["time"]) if item else None,
            "waystone": endgame.waystone_check(item, focus()) if endgame.is_waystone(item) else None}


def stash_names() -> list[str]:
    """Everything that has a place in the stash tabs of the app."""
    return sorted({x["item"] for p in (STATIC / "layout").glob("*.json") for t in json.loads(p.read_text(encoding="utf-8")).get("tabs", [])
                   for x in t.get("slots", []) if x.get("item")})


def as_they_are(*files: Path) -> str:
    """Another text as soon as one of these files has changed."""
    parts = []
    for p in files:
        try:
            st = translation.stat(p)
            parts.append(f"{st.st_size}-{st.st_mtime_ns}")
        except FileNotFoundError:
            parts.append("empty")
    return "/".join(parts)


def drops_hash() -> str:
    return "/".join((texts_ready(), str(STATUS.get("pob_results", 0)), as_they_are(C.drops, C.kept, C.ai, C.gear, C.stash, C.character, C.tree, C.skills, gamedata.DIR / "mods.json")))


def archive_status() -> str:
    """What the archive tab shows: the history and the files of the archive."""
    return as_they_are(C.history, *(sorted(C.archive.glob("*.txt")) if C.archive.is_dir() else ()))


def skills_status() -> str:
    """What the skills tab shows: the levels count the gear, the guide goes by act and level, and the supports the game recommends are loaded in the background."""
    return as_they_are(C.skills, C.gear, C.character, C.tree, C.guide_gems, gamedata.DIR / "supports.json")


MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".bmp": "image/bmp",
        ".svg": "image/svg+xml"}


# Parts of an answer with items, gems or currency. Their texts are shown as they are in the game
IN_GAME = {"equip", "drops", "kept", "stash", "groups", "guide", "guide_gear", "items", "upgrades", "plan", "skills", "calculated", "maps", "quests", "area", "deaths", "pob", "notes", "problems"}


# Texts of the AI. It only knows the English names, the player sees the ones of the game
AI_TEXTS = {"answer", "knowledge", "patch_md", "ai", "reason", "reason_now", "keep_old", "checklist", "notes", "warnings", "steps"}


def names_of_game(data: dict, d: "game_language.Dictionary") -> dict[str, str]:
    texts: list[str] = []
    rare: set[str] = set()

    def walk(x, inside: bool = False) -> None:
        if isinstance(x, str):
            if inside:
                texts.append(x)
        elif isinstance(x, dict):
            if x.get("rarity") == "Rare" and x.get("base") != "":  # not identified yet: its name is only its base
                rare.add(x.get("name"))
            for k, v in x.items():
                walk(v, inside or k in AI_TEXTS)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v, inside)

    walk(data)
    if not any(texts):
        return {}
    own = None
    if translation.answer_code() == "en":
        own = set()
        with contextlib.suppress(OSError):  # a file another program has locked: the answer of the AI is worth more than its names
            s = read_skills()
            own = {g["name"] for g in s["skills"]} | {x["name"] for g in gem_groups(s) for x in g.get("supports", [])}
    with contextlib.suppress(OSError):
        rare |= {i["name"] for i in read_gear()[0].values() if i and i["rarity"] == "Rare" and i["base"]}
        known = "\n".join((read(C.drops), read(C.archive / f"{datetime.now():%Y-%m-%d}_app.txt"), *(x["text"] for x in read_kept())))
        rare.update(re.findall(r"^Rarity: Rare\n(.+)\n(?!-)", known, re.M))  # an answer names items that do not come with it
    text = "\n".join(texts)
    # Earlier answers are about items you do not have any more. The title of a check names all of them, in other answers they are headings. But “Rapid Casting” is the beginning of a name
    gone = [x for title in re.findall(r"^## \d{4}-\d\d-\d\d .+", text, re.M) for x in checked_items(title, "")]
    beginnings = {" ".join(n.split(" ")[:2]) for n in d.local_names if n.count(" ") > 1}
    gone += [x for x in re.findall(r"^#{2,4} +([A-Z][\w'’-]+ [A-Z][\w'’-]+) *$", text, re.M) if x not in beginnings]
    rare.update(x for x in set(gone) if x and not game_language.names_in(x, d).get(x))
    return game_language.names_in(text, d, own, rare, translation.answer_code())


def file_in(folder: Path, name: str) -> Path | None:
    """The file with this name in the folder, None if the name leads out of it. Names are checked before the disk is touched: on Windows
    //computer/share/x.png would already open a connection to that computer, and any web page can ask for /static///computer/share/x.png."""
    if not name or re.search(r"[\\:]|^/|//|(?:^|/)\.\.(?:/|$)", name):
        return None
    p = (folder / name).resolve()
    return p if folder in p.parents else None


def log_text(data: bytes) -> list[str]:
    """Lines of the game log. Only a line break ends one: other characters that Python also counts as one can be in a chat message."""
    return [z.rstrip("\r") for z in data.decode("utf-8", "replace").split("\n")]


# Requests that are about the app and not about the character the page shows
FOR_THE_APP = {"/api/profiles", "/api/introduction", "/api/game-focus", "/api/language", "/api/autostart", "/api/update", "/api/quit", "/api/ai", "/api/answer/sound", "/api/self-test"}


class Line:
    """Questions to the AI that a page has asked. At most three run at a time, the others wait here and not in the browser: it only opens six connections, and with six questions the whole page
    stood still. Whoever closes the page loses none, and the character stays the same until the last one has its answer."""
    AT_ONCE, KEPT_S = 3, 900

    def __init__(self) -> None:
        self.jobs: dict[str, dict] = {}  # {id: {"answer": (code, body, type) or None, "until": seconds}}
        self.moved = threading.Condition()

    def add(self, u: str, d: dict) -> str:
        i, work = secrets.token_hex(8), ai_at_work()
        work.__enter__()  # from now on, not only when it is its turn
        with self.moved:
            self.jobs = {k: x for k, x in self.jobs.items() if not x["answer"] or time.monotonic() < x["until"]}
            self.jobs[i] = {"answer": None, "until": 0}
        threading.Thread(target=self._run, args=(i, u, d, work), daemon=True).start()
        return i

    def ahead(self, i: str) -> int | None:
        """How many questions have to be answered before it is its turn. None: it has its answer, or nobody knows it."""
        open_ = [k for k, x in self.jobs.items() if not x["answer"]]
        return max(0, open_.index(i) - self.AT_ONCE + 1) if i in open_ else None

    def _run(self, i: str, u: str, d: dict, work) -> None:
        with self.moved:
            self.moved.wait_for(lambda: self.ahead(i) == 0)
        answer = _Answer()
        try:
            Handler.answer_post(answer, u, d)
        finally:
            work.__exit__(None, None, None)
            with self.moved:
                self.jobs[i].update(answer=answer.sent or (500, b'{"error": "No answer."}', "application/json"), until=time.monotonic() + self.KEPT_S)
                self.moved.notify_all()


class Handler(BaseHTTPRequestHandler):
    server_version = "PoE2Armory"

    def end_headers(self):
        self.send_header("X-Frame-Options", "DENY")  # no web page can show the app in a frame and have you click in it
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        super().end_headers()

    def log_message(self, fmt, *args):
        pass

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        return host in (f"127.0.0.1:{STATUS['port']}", f"localhost:{STATUS['port']}")

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        # With “no-store” and “max-age” in one answer the browser keeps nothing
        for k, v in {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Cross-Origin-Resource-Policy": "same-origin", **(extra or {})}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, code=200):
        if isinstance(data, dict) and not (IN_GAME | AI_TEXTS).isdisjoint(data) and (d := dictionary()):
            char = data["char"] if isinstance(data.get("char"), dict) else {}
            quests = char.get("quests") or data.get("quests") or []
            if place := (char.get("sync") or {}).get("place"):
                quests = [*quests, {"name": "", "area": place}]
            data = {**data, "names": names_of_game(data, d), "in_game": {**(data.get("in_game") or {}), **game_language.texts_for({k: data[k] for k in IN_GAME if k in data}, d),
                                                                          **(tree_texts().get("classes") or {} if "char" in data else {}), **areas_in_game(), **quest_texts(quests)}}
        self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _file(self, p: Path):
        if not p.is_file():
            return self._send(404, b"not found", "text/plain")
        body = p.read_bytes()
        if p.suffix == ".html":
            body = body.replace(b"__TOKEN__", TOKEN.encode()).replace(b"__LANGUAGE__", language_for_page())
        self._send(200, body, MIME.get(p.suffix.lower(), "application/octet-stream"))

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, b"forbidden", "text/plain")
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            tour = self.headers.get("X-Example") or "example" in q or u.path == "/api/tracker" and time.monotonic() < _EXAMPLE.get("tracker_until", 0)
            ASKED.example = example_character() if tour else None
            if u.path == "/":
                return self._file(STATIC / "index.html")
            if u.path.startswith("/static/"):
                p = file_in(STATIC, u.path[len("/static/"):])
                return self._file(p) if p else self._send(403, b"", "text/plain")
            if u.path == "/api/state":
                z = state()
                return self._json({
                    "char": z["char"], "calculated": z["calculated"], "stands_out": next_steps.stands_out(z["equip"], z["char"], z["calculated"]),
                    "equip": {s: gamedata.enrich(it) for s, it in z["equip"].items() if it},
                    "values": {s: poeitem.values(it) for s, it in z["equip"].items() if it},
                    "weapon_sets": {"possible": poeitem.sets_possible(z["equip"]), "used": poeitem.sets_in_use(z["equip"]),
                                    "same": [s for s, t in read_gear()[1].items() if t == poeitem.SAME]},
                    "slot_label": poeitem.SLOT_LABEL, "charm_slots": poeitem.charm_count(z["equip"], z["char"]), "ring_slots": len(poeitem.ring_slots()), "status": shown_status(), "drops_hash": drops_hash(),
                    "game": {"log": bool(GAME_LOG) or is_example(), "place": introduction.AREA if is_example() else game_log_place()},
                    "drops_count": len(read_drops()), "stash": read_stash(), "folder": str(C.dir),
                    "goals": read_goals()["goals"], "patch": patch_status(), "instance": INSTANCE,
                    "profile": C.dir.name, "profiles": characters.profiles(BASE) if not is_example() else [{"folder": C.dir.name, "active": True, **{k: z["char"].get(k) for k in ("name", "class", "level")}}],
                    "found": [] if is_example() else characters.found(BASE), "setup": setup_short(),
                    "game_data": game_data_short(), "pob_update": pob_news(), "images": {**(STATUS.get("images") or {"running": False}), "again": images.again()}, "loading": LOADING.running(),
                    "portrait": portrait_names(), "quest_images": campaign.quest_images(z["char"].get("quests", [])), "quest_choices": campaign.CHOICES, "log_quests": follows("log_quests"), "log_tree": follows("log_tree"),
                    "ai": {"name": ai.display_name(), "provider": ai.PROVIDERS[ai.provider()]["name"], "missing": ai.not_ready(), "local": ai.is_local(ai.provider()), "local_note": ai.local_note(ai.provider()),
                           "tested": ai.tested(), "language_tested": ai.language_tested(), "progress": dict(ai.PROGRESS), "declined": ai.declined(), "off": ai.off(),
                           **({"missing": None, "off": False, "declined": False} if is_example() else {})},  # the tour shows everything, also what is not set up yet
                    "introduction": introduction_shown(), "update": update_status(), "repaired": characters.REPAIRED, "language": language_key(), "game_language": texts_ready(), "skills_status": skills_status(), "archive_status": archive_status(),
                    "guide_gear": guide_gear_for(z["calculated"]["act"]),
                })
            if u.path == "/api/ai/line":  # how many are before each of them, null: it is answered
                with AI_LINE.moved:
                    return self._json({"ahead": {i: AI_LINE.ahead(i) for i in q.get("id", [])}})
            if u.path == "/api/ai/answer":
                job = AI_LINE.jobs.get(q.get("id", [""])[0])
                return self._send(*job["answer"]) if job and job["answer"] else self._json({"error": "The app was restarted in the meantime. Please ask again."}, 500)
            if u.path == "/api/loading":
                return self._json(LOADING.shown())
            if u.path == "/api/drops":
                seen = drops_hash()  # before reading: what is copied in the meantime is not in the list yet, so the page has to ask again
                return self._json({"drops": drops_with_comparison(), "kept": kept_with_comparison(), "pob": pob_note(), "drops_hash": seen})
            if u.path == "/api/notes":
                return self._json({"goals": read_goals()["goals"], "history": history_shown() if "history" in q else "", "knowledge": characters.knowledge_shown(read(C.knowledge)),
                                   "ai": ai.without_stored(read(C.ai))[0], "patch_md": read(C.patch_md)})
            if u.path == "/api/archive":
                C.archive.mkdir(exist_ok=True)
                files = sorted((p.name for p in C.archive.iterdir() if p.suffix == ".txt"), reverse=True)
                old = C.archive / ARCHIVE_OLD
                if old.is_dir():
                    files += sorted((f"{ARCHIVE_OLD}/{p.name}" for p in old.iterdir() if p.suffix == ".txt"), reverse=True)
                return self._json({"files": files})
            if u.path == "/api/archive/file":
                raw = q.get("name", [""])[0]
                folder, _, file = raw.rpartition("/")
                p = (C.archive / ARCHIVE_OLD if folder == ARCHIVE_OLD else C.archive) / Path(file).name
                return self._json({"name": raw, "text": d.item(read(p)) if (d := dictionary()) else read(p)})
            if u.path == "/api/ai":
                return self._json({**ai.overview(), "ollama": ai.ollama_status()})
            if u.path == "/api/game-data":
                s = gamedata.status()
                return self._json({**(d.game_data(s) if (d := dictionary()) else s), "marks": gamedata.marks(s), "progress": STATUS.get("game_data") or {"running": False}})
            if u.path == "/api/icon":
                names = [n for n in q.get("name", []) if n and len(n) < 120][:4]
                try:
                    p = images.path_for(names) if names else None
                except images.Later:
                    return self._send(200, images.LATER, "image/gif")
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
            if u.path == "/api/build-files":
                return self._json(build_files())
            if u.path == "/api/pob-code":
                return self._json(pob_last())
            if u.path == "/api/skills":
                load_missing_supports()
                return self._json(skills_answer())
            if u.path == "/api/autostart":
                return self._json({"on": autostart_on()})
            if u.path == "/api/tracker":
                return self._json(tracker_answer())
            if u.path == "/api/endgame":
                return self._json(endgame_answer())
            if u.path == "/api/setup":
                return self._json({**setup_status(), "classes": class_list()})
            if u.path == "/api/profiles":
                return self._json({"profiles": characters.profiles(BASE), "active": C.dir.name})
            if u.path == "/api/campaign":
                deaths = read_json(C.deaths, {"deaths": []})["deaths"] if translation.exists(C.deaths) else []
                return self._json({"area": area_now(), "next_point": next_point(), **steps(),
                                   "note": None if is_example() else STATUS.get("note"), "log": bool(GAME_LOG) or is_example(),
                                   "deaths": {"amount": len(deaths), "last": deaths[-1] if deaths else None}})
            if u.path == "/api/death":
                return self._json(death_shown(death_answer(q.get("time", [None])[0])))
            if u.path == "/api/craft":
                return self._json(craft_advice(q["from"][0], q["id"][0]) if q.get("id") and q.get("from") else craft_worn())
            if u.path == "/api/quests":
                return self._json(all_quests())
            if u.path == "/api/search/options":
                return self._json(search_options())
            if u.path == "/api/searches":
                return self._json({"strings": read_searches()})
            if u.path == "/api/version":
                return self._json({"version": updates.VERSION, "folder": folder_mark()})
            if u.path == "/api/update":
                return self._json(update_details())
            if u.path == "/api/changelog":
                return self._json({"version": updates.VERSION, "versions": own_changelog()})
            if u.path == "/api/stash-names":
                return self._json({"stash": stash_names() if dictionary() else []})
            if u.path == "/api/tree":
                return self._json(tree_answer(q.get("target", [None])[0]))
            if u.path == "/api/tree/texts":
                return self._json(tree_texts() or tree_texts(load=True))  # what is there, also if it is old. Newer ones are loaded at the start
            if u.path == "/api/pob-calc/tree":
                return self._json(with_words(r := pob_tree(q.get("target", [None])[0]), *pob_words(r)))
            if u.path == "/api/pob-calc/swap":
                return self._json(with_words(r := pob_swap(q.get("way", [""])[0].split(",")[:60], q.get("skill", [""])[0]), *pob_words(r)))
            if u.path == "/api/pob-calc/ignored":
                return self._json(with_words(r := pob_ignored(), *r.get("gear", []), *r.get("gems", [])))
            if u.path == "/api/pob-calc/node":
                return self._json(with_words(r := pob_node(q.get("id", [""])[0]), *pob_words(r)))
            if u.path == "/api/pob-calc/wanted":
                r = pob_wanted()
                return self._json(with_words(r, *pob_words(r), *(x for s in r.get("slots", []) for x in (s["item"], *(z for row in s["rows"] for z in f"{row['text']} / {row['have']}".split(" / "))))))
            if u.path == "/api/pob-calc/skills":
                return self._json(with_words(r := pob_supports(), *pob_words(r)))
            if u.path == "/api/pob-calc":
                return self._json(with_words(r := pob_status(), *(s["name"] for s in with_parts(r.get("skills", [])))))
            if u.path == "/api/tree/data":
                class_ = (tree.find_class(read_char().get("class", ""))[0] or {}).get("name", "Druid") \
                    if tree.there() else "Druid"
                try:
                    tree.ensure(class_)
                except Exception:  # noqa: BLE001 - without a network
                    if not tree.existing():
                        raise  # the page says it. If only the picture of another class is missing, the tree is drawn without it
                return self._send(200, tree.compact_bytes(), "application/json; charset=utf-8",
                                  {"Cache-Control": "no-cache"})
            if u.path == "/api/tree/file":
                name = q.get("name", [""])[0]
                class_ = (tree.find_class(read_char().get("class", ""))[0] or {}).get("name", "Druid")
                if name not in tree.image_files(class_):
                    return self._send(404, b"", "text/plain")
                p = tree.DIR / "assets" / name
                if not p.exists():
                    tree.ensure(class_)
                type_ = "image/webp" if name.endswith(".webp") else "application/json; charset=utf-8"
                # The address has the state of the file in it, see tree.pictures(). So the browser can keep it, and gets a new one at once
                return self._send(200, p.read_bytes(), type_, {"Cache-Control": "max-age=31536000, immutable"} if "of" in q else None)
            if u.path == "/api/window":
                if "key" in q:  # the overlay says that it is there
                    OVERLAY.update(at=time.monotonic(), key=q["key"][0][:40], taken="taken" in q, version=q.get("electron", [""])[0][:20], pid=int(q["pid"][0]) if q.get("pid", [""])[0].isdecimal() else 0,
                                   room=tuple(x for x in q.get("room", [""])[0].split(",") if x in game_keys.WINDOWS), shows=tuple(q.get("shows", [""])[0][:80].split(",")))
                front = foreground()
                OVERLAY["game_seen"] = OVERLAY["game_seen"] or front["game"]
                return self._json({**front, "language": language(), "instance": INSTANCE, "profile": C.dir.name, "note": STATUS.get("note"), "card": CARD["id"], "answer": ANSWERED, "example": EXAMPLE, "away": ROOM.away})
            if u.path == "/api/room":  # answers as soon as something changes, so that the overlay is gone when the window opens
                return self._json(ROOM.wait(int(q.get("seen", ["-1"])[0]), 10))
            if u.path == "/api/game-keys":
                keys = keys_of_game()
                return self._json({"windows": [{"id": i, "keys": [game_keys.key_name(k) for k in keys.get(i, [])]} for i in game_keys.WINDOWS],
                                   "close": [game_keys.key_name(k) for k in keys.get("close", [])]})
            if u.path == "/api/card":
                return self._json({"id": CARD["id"], "language_key": language_key(), **(example_card() if "example" in q else CARD["content"] or {})})
            if u.path == "/api/screenshot":  # the latest one, for the preview
                return self._json({"screenshot": latest_screenshot()})
            if u.path == "/api/screenshot/image":
                p = find_screenshot(q.get("id", ["-"])[0])
                return self._file(p) if p else self._send(404, b"not found", "text/plain")
            if u.path == "/api/image":
                p = file_in(C.dir, q.get("name", [""])[0])
                if not p or p.suffix.lower() not in (".png", ".jpg", ".jpeg"):
                    return self._send(403, b"", "text/plain")
                return self._file(p)
            return self._send(404, b"not found", "text/plain")
        except Exception as e:  # noqa: BLE001
            translation.problem(e, urlparse(self.path).path)
            return self._json({"error": trouble.text(e)}, 500)

    def _read_refused(self) -> None:
        """What a refused request has sent. If it stays unread, the connection is cut, and Windows throws away the answer that the other side has not read yet."""
        try:
            self.connection.settimeout(1)  # for one that announces more than it sends
            self.rfile.read(max(0, min(int(self.headers.get("Content-Length") or 0), 64 * 1024)))
        except (ValueError, OSError):
            pass

    def do_POST(self):
        if not self._host_ok() or self.headers.get("X-Token") != TOKEN:
            self._read_refused()
            return self._send(403, b"forbidden", "text/plain")
        try:
            length = int(self.headers.get("Content-Length") or 0)
            d = json.loads(self.rfile.read(length) or b"{}")
            u, ASKED.example = urlparse(self.path).path, None
            if self.headers.get("X-Example") and u not in ("/api/introduction", "/api/game-focus"):
                raise RuntimeError("This is the example of the introduction. Nothing can be changed here.")
            if (seen := self.headers.get("X-Character")) and unquote(seen) != C.dir.name and u not in FOR_THE_APP:
                return self._json({"error": "Another character is active by now, so nothing was changed."}, 409)
            if self.headers.get("X-In-Line"):
                return self._json({"in_line": AI_LINE.add(u, d)}, 202)
        except Exception as e:  # noqa: BLE001
            translation.problem(e, urlparse(self.path).path)
            return self._json({"error": trouble.text(e)}, 500)
        self.answer_post(u, d)

    def answer_post(self, u: str, d: dict):
        """Also for questions that wait in line, then self is only an _Answer."""
        try:
            if u == "/api/drops/archive":
                with LOCK, all_or_nothing(C.drops, C.history, archive_file()):
                    everything = read_drops()
                    ids = set(d.get("ids") or [e["id"] for e in everything])
                    gone = [e for e in everything if e["id"] in ids]
                    put_in_archive([(drop_header(e), e["text"]) for e in gone])
                    write_drops([e for e in everything if e["id"] not in ids])
                    if gone:
                        names = [(poeitem.parse(e["text"]) or {}).get("name", "?") for e in gone]
                        nh = sum(1 for e in gone if e["vendor"])
                        kind = " and ".join(x for x in (f"{len(gone) - nh} drop(s)" if len(gone) > nh else "",
                                                        f"{nh} vendor item(s)" if nh else "") if x)
                        add_to_history(f"{kind} archived: " + ", ".join(names[:8]) + (" …" if len(names) > 8 else ""))
                return self._json({"ok": True})
            if u == "/api/drops/keep":
                with LOCK, all_or_nothing(C.kept, C.drops, C.stash, C.history, archive_file()):
                    everything = read_drops()
                    e = next((x for x in everything if x["id"] == d.get("id")), None)
                    if not e:
                        return self._json({"error": "Item not found."}, 400)
                    item = poeitem.parse(e["text"]) or {}
                    name = item.get("name", "?")
                    text_stash, purchase = market_bought(e["text"])
                    keep(text_stash, ai_advice(name), e["time"], e["vendor"], e["id"])
                    put_in_archive([(drop_header(e), e["text"])])  # as if archived: craft recognition still finds it
                    write_drops([x for x in everything if x["id"] != e["id"]])
                    add_to_history(f"{name} kept (in the stash){purchase}")
                return self._json({"ok": True})
            if u == "/api/kept":
                with LOCK, all_or_nothing(C.gear, C.kept, C.history, archive_file()):
                    items = read_kept()
                    a = next((x for x in items if x["id"] == d.get("id")), None)
                    if not a:
                        return self._json({"error": "Item not found."}, 400)
                    item = poeitem.parse(a["text"]) or {}
                    name, action, slot, old_it = item.get("name", "?"), d.get("action"), d.get("slot"), None
                    if action not in ("equip", "remove"):
                        return self._json({"error": "Unknown action."}, 400)
                    if action == "equip" and slot not in poeitem.WORN_SLOTS:
                        return self._json({"error": "Unknown slot."}, 400)
                    if action == "equip" and (why := no_place(item, slot)):
                        return self._json({"error": why}, 400)
                    text = f"{name} removed from the stash (sold or salvaged)"
                    if action == "equip":
                        both = put_on(slot, a["text"])
                        old = dict(both).get(slot)
                        label = poeitem.SLOT_LABEL.get(slot, slot)
                        entries = [(f"{now()} · {translation.ls(f'equipped ({label})')}", a["text"])]
                        entries += [(f"{now()} · {translation.ls(f'taken off ({poeitem.SLOT_LABEL[s]})')}", t) for s, t in both]
                        put_in_archive(entries)
                        old_it = poeitem.parse(old) if old else None
                        text = f"{name} equipped from the stash as {label}" + (f", {old_it['name']} taken off." if old_it else ".")
                    write_kept([x for x in items if x["id"] != a["id"]])  # after it has been put on: if the PC is switched off right now, it is there twice and not gone
                    add_to_history(text)
                    if d.get("keep_old") and action == "equip":
                        for _, t in both:
                            keep_replaced(t, name)
                return self._json({"ok": True})
            if u == "/api/ai":
                return self._json(ai_action(d))
            if u == "/api/drops/source":
                with LOCK:
                    everything = read_drops()
                    e = next((x for x in everything if x["id"] == d.get("id")), None)
                    if not e:
                        return self._json({"error": "Item not found."}, 400)
                    e["vendor"] = bool(d.get("vendor"))
                    write_drops(everything)
                return self._json({"ok": True})
            if u == "/api/drops/equip":
                with LOCK, all_or_nothing(C.gear, C.kept, C.drops, C.stash, C.history, archive_file()):
                    everything = read_drops()
                    e = next((x for x in everything if x["id"] == d.get("id")), None)
                    slot = d.get("slot")
                    if not e or slot not in poeitem.WORN_SLOTS:
                        return self._json({"error": "Unknown item or slot."}, 400)
                    if why := no_place(poeitem.parse(e["text"]), slot):
                        return self._json({"error": why}, 400)
                    text_new, purchase = market_bought(e["text"])
                    both = put_on(slot, text_new)
                    old = dict(both).get(slot)
                    label = poeitem.SLOT_LABEL.get(slot, slot)
                    entries = [(f"{e['time']} · {translation.ls(f'equipped ({label})')}", text_new)]
                    entries += [(f"{now()} · {translation.ls(f'taken off ({poeitem.SLOT_LABEL[s]})')}", t) for s, t in both]
                    put_in_archive(entries)
                    write_drops([x for x in everything if x["id"] != e["id"]])
                    new_it, old_it = poeitem.parse(e["text"]), poeitem.parse(old) if old else None
                    add_to_history(f"{new_it['name'] if new_it else '?'}" +
                                  (f" ({new_it['base']})" if new_it and new_it['base'] and new_it['base'] != new_it['name'] else "") +
                                  f" equipped as {label}{purchase}" + (f", {old_it['name']} taken off." if old_it else "."))
                    if d.get("keep_old") and new_it:
                        for _, t in both:
                            keep_replaced(t, new_it["name"])
                return self._json({"ok": True})
            if u == "/api/character":
                change_character(d)
                return self._json({"ok": True})
            if u == "/api/sync":
                char = sync_character(d)
                a = char["sync"]
                there = a.get("place") or ("Endgame" if a["place_act"] >= poeitem.LAST_ACT else f"Act {a['place_act']}")
                shown = lambda x: "?" if x is None else x  # noqa: E731
                add_to_history(f"Synced with the character panel: level {a['level']}, {there}, "
                               f"{shown(a['life'])} Life, Str/Dex/Int {a['str']}/{a['dex']}/{a['int']}, resistances (uncapped) "
                               + "/".join(str(shown(a["resi_uncapped"][e])) for e in poeitem.ELEMENTS))
                return self._json({"ok": True, "char": char})
            if u == "/api/goals":
                with LOCK:
                    z = read_goals()
                    if d.get("action") == "new" and str(d.get("text") or "").strip():
                        z["goals"].append({"id": secrets.token_hex(4), "text": str(d["text"]).strip()[:300],
                                           "done": False, "created": now()})
                    for target in z["goals"]:
                        if target["id"] == d.get("id") and d.get("action") == "done":
                            target["done"] = bool(d.get("done"))
                            target["done_at"] = now() if target["done"] else None
                            if target["done"]:
                                add_to_history("Goal completed: " + target["text"])
                    if d.get("action") == "delete":
                        z["goals"] = [x for x in z["goals"] if x["id"] != d.get("id")]
                    write_json(C.goals, z)
                return self._json(z)
            if u == "/api/game-focus":  # overlay closed: focus back to the game
                return self._json({"ok": focus_game()})
            if u == "/api/setup":
                return self._json(setup_action(d))
            if u == "/api/introduction":
                return self._json(introduction_action(d))
            if u == "/api/profiles":
                if d.get("action") == "switch":
                    switch_profile(str(d.get("folder") or ""))
                elif d.get("action") == "delete":
                    delete_profile(str(d.get("folder") or ""))
                elif d.get("action") == "add":
                    add_profile(str(d.get("folder") or ""))
                else:
                    return self._json({"error": "Unknown action."}, 400)
                return self._json({"profiles": characters.profiles(BASE), "active": C.dir.name})
            if u == "/api/ai/endgame":
                return self._json(ai_endgame())
            if u == "/api/endgame":
                with LOCK:
                    eg = read_json(C.endgame, {"checklist": []})
                    entry = next((p for p in eg.get("checklist", []) if p["id"] == d.get("id")), None)
                    if not entry:
                        return self._json({"error": "Entry not found."}, 400)
                    if d.get("action") == "tick":
                        entry["done"] = bool(d.get("done"))
                    elif d.get("action") == "goal":
                        z = read_goals()
                        if all(x["text"] != entry["text"] for x in z["goals"]):  # a double click, or another page
                            z["goals"].append({"id": secrets.token_hex(4), "text": entry["text"], "done": False, "created": now()})
                            write_json(C.goals, z)
                    elif d.get("action") == "delete":
                        eg["checklist"] = [p for p in eg["checklist"] if p["id"] != entry["id"]]
                    else:
                        return self._json({"error": "Unknown action."}, 400)
                    write_json(C.endgame, eg)
                return self._json(endgame_answer())
            if u == "/api/language":
                set_language(str(d.get("code") or ""))
                return self._json({"language": language()})
            if u == "/api/autostart":
                return self._json({"on": set_autostart(bool(d.get("on")))})
            if u == "/api/update":
                action = d.get("action")
                if action == "check":
                    look_for_update()
                elif action == "install":
                    install_update()
                elif action == "at_start":
                    with ai._LOCK:
                        ai._write({**ai._read(), "update_check": bool(d.get("on"))})
                elif action == "seen":
                    updates.mark_seen(MAIN_DIR)
                return self._json(update_details())
            if u == "/api/repaired":  # the player has read it
                characters.REPAIRED.clear()
                return self._json({"ok": True})
            if u == "/api/quit":
                translation.report("Quit.")
                quit_soon()
                return self._json({"ok": True})
            if u == "/api/guide/gear":
                return self._json(read_guide_gear(d.get("act"), d))
            if u == "/api/build-file":
                chosen = [c for c in d.get("files") or [] if isinstance(c, dict)]
                if d.get("action") == "check":
                    return self._json(check_build_files(chosen))
                if d.get("action") == "import":
                    return self._json(import_build_files(chosen, d.get("parts") or []))
                if d.get("action") == "undo":
                    return self._json(undo_build_files())
                return self._json({"error": "Unknown action."}, 400)
            if u == "/api/pob-calc":
                return self._json(pob_action(d))
            if u == "/api/pob-code":
                actions = {"check": lambda: check_pob_code(d), "import": lambda: import_pob_code(d), "undo": undo_pob_code}
                return self._json(actions[d["action"]]()) if d.get("action") in actions else self._json({"error": "Unknown action."}, 400)
            if u == "/api/skills/guide":
                return self._json(read_guide_gems(d.get("act"), d))
            if u == "/api/ai/skills":
                return self._json(answered(ai_skills()))
            if u == "/api/searches":
                with LOCK:
                    everything = read_searches()
                    old = next((s for s in everything if s["id"] == d.get("id")), None) if d.get("action") == "change" else None
                    if d.get("action") in ("new", "change") and not old and str(d.get("string") or "").strip():  # also one that another window has deleted meanwhile
                        everything.insert(0, {"id": secrets.token_hex(4), "name": shortened(d.get("name") or "Own search", SEARCH_NAME),
                                              "string": str(d["string"]).strip()[:SEARCH_STORED], "source": "your own", "explanation": "",
                                              "created": now(), "game": language_of_game(), **({"choice": search_choice(d["choice"])} if d.get("choice") else {})})
                    elif old and str(d.get("string") or "").strip():
                        old.update(name=shortened(d.get("name") or old["name"], SEARCH_NAME), string=str(d["string"]).strip()[:SEARCH_STORED], game=language_of_game(), choice=search_choice(d.get("choice")))
                    elif d.get("action") == "delete":
                        everything = [s for s in everything if s["id"] != d.get("id")]
                    else:
                        return self._json({"error": "Unknown action."}, 400)
                    write_json(C.searches, {"strings": everything})
                return self._json({"strings": everything})
            if u == "/api/search/build":
                return self._json(search_builder.build(search_choice(d.get("choice")), search_words()))
            if u == "/api/search/read":
                return self._json({"choice": search_builder.read(str(d.get("string") or "")[:SEARCH_STORED], search_words(d.get("game") if d.get("game") in game_language.LANGUAGES or d.get("game") == "en" else None))})
            if u == "/api/ai/search":
                return self._json(ai_search(str(d.get("extras") or ""), d.get("adapt"), d.get("waystones") is True))
            if u == "/api/tree/log":
                result = None
                if "on" in d:
                    set_follows("log_tree", bool(d["on"]))
                elif "confirmed" in d:
                    answer_rebuild(bool(d["confirmed"]))
                elif d.get("right"):
                    tree_is_right()
                elif d.get("rebuild"):
                    result = tree_from_log()
                return self._json({**tree_answer(d.get("target")), **({"import": result} if result else {})})
            if u == "/api/self-test":
                return self._json(self_test_answer([str(x)[:2000] for x in d.get("page") or []][-5:]))
            if u == "/api/steps":  # put off until later, or show all of them again
                with LOCK:
                    char = read_char()
                    later = {} if d.get("all") else {**(char.get("later_steps") or {}), str(d.get("later"))[:80]: [int(char.get("level") or 1), int(char.get("act") or 1)]}
                    write_json(C.character, {**char, "later_steps": later})
                return self._json(steps())
            if u == "/api/quests/log":
                if "on" in d:
                    set_follows("log_quests", bool(d["on"]))
                else:  # none of the quests
                    with LOCK:
                        char = read_char()
                        settle_points(char, points_open(char)[1:])
                        write_json(C.character, char)
                return self._json({"on": follows("log_quests")})
            if u == "/api/tree/point":  # enter the next point towards the target as allocated (button in Campaign/notification)
                with LOCK:
                    status = tree.read(C.tree)
                    char = read_char()
                    key = tree.active_target_key(status, int(char.get("act") or 1))
                    info, target = tree_overview(status, char, key), tree.get_target(status, key)
                    k = str(d.get("nodes") or "")
                    if k not in [*info["next"], info["next_point"]]:
                        return self._json({"error": "This node is not connected to your tree."}, 400)
                    target = {**target, "nodes": {**target["nodes"], **info["kinds"]}}  # with its weapon set at your level and its attribute, as from the game log
                    nodes, attributes = ({**status["current"][f], **{x: v for x, v in target[f].items() if x == k}} for f in ("nodes", "attributes"))
                    result = save_tree("current", nodes, attributes)
                return self._json({**result, "next_point": next_point()})
            if u == "/api/skills/mode":
                if d.get("on"):
                    gear_mode(False)
                gem_mode(bool(d.get("on")))
                return self._json(skills_answer())
            if u == "/api/skills":
                with LOCK:
                    sk = read_skills()
                    sid = str(d.get("id") or "")
                    group, name = group_with(sk, sid)
                    if group is None:
                        return self._json({"error": "Skill not found."}, 400)
                    if d.get("action") == "target":  # the next supports you copy belong to this skill
                        gear_mode(False)
                        STATUS["gem_mode"] = True
                        STATUS.setdefault("gem_session", [])
                        STATUS["gem_target"] = {"id": sid, "name": name, "new": True}
                    elif d.get("action") == "delete" and group in sk["skills"]:
                        sk["skills"] = [s for s in sk["skills"] if s["id"] != sid]
                        if (STATUS.get("gem_target") or {}).get("id") == sid:
                            STATUS["gem_target"] = None
                        add_to_history(f"Skill {group['name']} removed")
                    elif d.get("action") == "remove_support":
                        group["supports"] = [s for s in group["supports"] if s["name"] != d.get("name")]
                    else:
                        return self._json({"error": "Unknown action."}, 400)
                    sk["changed"] = now()
                    write_json(C.skills, sk)
                return self._json(skills_answer())
            if u == "/api/vendor/mode":
                STATUS["vendor_mode"] = bool(d.get("on"))
                if d.get("on"):
                    gear_mode(False)
                STATUS["keep_mode"] = STATUS["keep_mode"] and not STATUS["vendor_mode"]  # what a vendor sells is not in your stash
                return self._json({"ok": True, "vendor_mode": STATUS["vendor_mode"]})
            if u == "/api/keep/mode":
                STATUS["keep_mode"] = bool(d.get("on"))
                if d.get("on"):
                    gear_mode(False)
                STATUS["vendor_mode"] = STATUS["vendor_mode"] and not STATUS["keep_mode"]
                return self._json({"ok": True, "keep_mode": STATUS["keep_mode"]})
            if u == "/api/gear/mode":
                if d.get("on") and STATUS.get("gear_mode") and d.get("set") in poeitem.WEAPON_SETS:  # only the other weapon set
                    STATUS["gear_set"] = d["set"]
                else:
                    gear_mode(bool(d.get("on")), weapon_set=d.get("set") or 1)
                return self._json({"ok": True, "gear_mode": STATUS["gear_mode"], "gear_set": STATUS["gear_set"]})
            if u == "/api/gear/undo":
                undo_gear(d.get("slot"))
                return self._json({"ok": True})
            if u == "/api/stash/mode":
                STATUS["stash_mode"] = bool(d.get("on"))
                if d.get("on"):
                    gear_mode(False)
                return self._json({"ok": True, "stash_mode": STATUS["stash_mode"]})
            if u == "/api/stash/set":
                set_stash(str(d["name"]), int(d["amount"]))
                return self._json({"ok": True})
            if u == "/api/ai/check":
                r, ids, card = ai_check(d.get("ids") or []), d.get("ids") or [], False
                if len(ids) == 1 and (e := next((x for x in read_drops() if x["id"] == ids[0]), None)):  # you may be back in the game by now
                    show_card(poeitem.parse(e["text"]), vendor=e["vendor"], answer=r["answer"])
                    card = True
                return self._json(answered(r, card))
            if u == "/api/ai/kept":
                return self._json(answered(ai_kept()))
            if u == "/api/ai/overall":
                return self._json(answered(ai_overall()))
            if u == "/api/ai/question":
                return self._json(answered(ai_question(str(d.get("question") or ""))))
            if u == "/api/answer/sound":
                beep(True)
                beep(True)
                return self._json({"ok": True})
            if u == "/api/patch/check":
                check_patch()
                return self._json(patch_status())
            if u == "/api/game-data/check":
                if (STATUS.get("game_data") or {}).get("running"):
                    return self._json({"error": "The check is already running."}, 400)
                threading.Thread(target=load_game_data, args=("by hand",), daemon=True).start()
                return self._json({"ok": True})
            if u == "/api/game-data/seen":
                gamedata.look_at([m for m in d.get("marks") or [] if isinstance(m, str)][:200])
                return self._json({"ok": True})
            if u == "/api/ai/patch":
                return self._json(evaluate_patch())
            if u == "/api/ai/screenshot":
                return self._json(ai_screenshot(d))
            if u == "/api/tree":
                c = d.get("clicks") or {}
                return self._json(save_tree(str(d.get("kind")), c.get("nodes") or {}, c.get("attributes") or {}, target_key=d.get("target"), clicks=True))
            if u == "/api/tree/targets":  # own targets: new (empty or as a copy), rename, delete, set the final target
                with LOCK, all_or_nothing(C.tree, C.guide_gems, C.guide_gear, C.history):
                    status = tree.read(C.tree)
                    key, action = d.get("key"), d.get("action")
                    name = str(d.get("name") or "").strip()[:40]
                    if action == "new":
                        if not name:
                            return self._json({"error": "Please enter a name."}, 400)
                        key = "e-" + secrets.token_hex(3)
                        template = tree.get_target(status, d["copy_of"]) if tree.valid_key(status, d.get("copy_of")) else None
                        status["targets"][key] = {"name": name, "nodes": dict(template["nodes"]) if template else {},
                                                "attributes": dict(template["attributes"]) if template else {}, "changed": now(),
                                                "source": f"Copy of {tree.quoted_name(status, d['copy_of'])}" if template else "your own target",
                                                **{f: template[f] for f in tree.GUIDE_FIELDS if template and f in template}}
                        add_to_history(f"Passive tree: own target “{name}” created")
                    elif action == "rename" and tree.is_own(key) and key in status["targets"] and name:
                        status["targets"][key]["name"] = name
                    elif action == "delete" and tree.is_own(key) and key in status["targets"]:
                        add_to_history(f"Passive tree: own target “{status['targets'][key].get('name')}” deleted")
                        del status["targets"][key]
                        for file in (C.guide_gems, C.guide_gear):  # its gems and gear from a build file
                            d_ = read_json(file, {"acts": {}})
                            if d_.get("acts", {}).pop(key, None):
                                write_json(file, d_)
                        if status.get("final_target") == key:
                            status["final_target"] = "final"
                        key = None
                    elif action == "final_target" and (key == "final" or (tree.is_own(key) and key in status["targets"])):
                        status["final_target"] = key
                        add_to_history("Passive tree: the final target is now “Final tree”" if key == "final" else f"Passive tree: the final target is now “{tree.target_name(status, key)}”")
                    else:
                        return self._json({"error": "Unknown action."}, 400)
                    write_json(C.tree, status)
                return self._json(tree_answer(key))
            if u == "/api/death":
                return self._json(death_shown(read_death(d)))
            if u == "/api/tree/screenshot":
                return self._json(tree_screenshot(str(d.get("kind")), d, d.get("target")))
            return self._send(404, b"not found", "text/plain")
        except Exception as e:  # noqa: BLE001
            translation.problem(e, u)
            return self._json({"error": trouble.text(e), **({"unsaved": e.answer} if isinstance(e, NotSaved) else {})}, 500)


class _Answer:
    """What a question in the line gets as an answer, until its page asks for it."""
    sent: tuple | None = None
    _json = Handler._json

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.sent = code, body, ctype


AI_LINE = Line()


class LogFile(io.TextIOWrapper):
    """On a full disk the log cannot grow either. That must not stop what wanted to write a line, for example the loop that looks for copied items."""

    def write(self, text: str) -> int:
        with contextlib.suppress(OSError):
            super().write(text)
        return len(text)

    def flush(self) -> None:
        with contextlib.suppress(OSError):
            super().flush()


def output_to_file() -> None:
    """Without a console window (pythonw) there is no stdout: messages and errors go to _app\\armory.log."""
    if sys.stdout is not None and sys.stderr is not None and Path(sys.executable).stem.lower() != "pythonw":  # after an update it has one that leads nowhere
        return
    log = APP_DIR / "armory.log"
    if log.exists() and log.stat().st_size > 2_000_000:
        with contextlib.suppress(OSError):  # in use as long as another Armory runs. This start is about to stop it, and the next one begins the log anew
            log.replace(log.with_name("armory.old.log"))
    try:
        file = open(log, "ab")
    except OSError:  # better without messages than no start at all
        file = open(os.devnull, "ab")
    sys.stdout = sys.stderr = LogFile(file, encoding="utf-8", line_buffering=True)
    print(f"\n===== {now()} PoE 2 Armory =====")



# --- Profiles (one folder per character) and setup --------------------------------------------------

BASE: Path = APP_DIR.parent  # folder with the character folders and armory-profiles.json (set by main)
# Focus of a build → the word for it in the question to the AI
FOCUS = ("spells", "attacks", "minions", "totems", "crit", "physical", "fire", "cold", "lightning", "chaos", "ailments", "dot", "curses")
WEAPON_CLASSES = ("Staves", "Wands", "Sceptres", "Foci", "Quarterstaves", "Bows", "Crossbows", "Quivers", "Talismans",
                  "Spears", "One Hand Maces", "Two Hand Maces", "One Hand Swords", "Two Hand Swords", "One Hand Axes",
                  "Two Hand Axes", "Flails", "Daggers", "Claws", "Shields", "Bucklers", "Traps")
# What poe2db calls a group of weapons, and the classes Path of Building 2 has for those skills. "" is a hand without a weapon
MARTIAL = frozenset(WEAPON_CLASSES) - {"Staves", "Wands", "Sceptres", "Foci", "Quivers", "Shields", "Bucklers", "Traps"}
WEAPON_GROUPS = {"Any Martial Weapon": MARTIAL, "Any Melee Martial Weapon": MARTIAL - {"Bows", "Crossbows"}, "Unarmed": {""}, "Armoured Shield": {"Shields"}}
STEP_IDS = ("character", "ai", "build", "gear", "character_panel", "quests", "tree", "skills", "stash")


def focus() -> list[str]:
    return (read_char().get("build") or {}).get("focus") or []


class AiAtWork(RuntimeError):
    pass


def not_while_the_ai_is_working() -> None:
    if STATUS.get("ai_active"):
        raise AiAtWork("The AI is working for the current character right now. Please wait for the answer.")


def switch_profile(folder: str, reason: str = "", new: bool = False) -> None:
    """new: this folder has just been created and comes into the list in the same step."""
    global C
    not_while_the_ai_is_working()
    p = BASE / folder
    if not p.is_dir() or not new and folder not in {x["folder"] for x in characters.profiles(BASE)}:
        raise RuntimeError("Profile not found.")
    with LOCK:
        d = characters.index(BASE)
        if new:
            d["profiles"].append({"folder": folder, "created": now()})
        d["active"] = folder
        try:
            characters.write_index(BASE, d)
        except OSError:
            if new:  # for example a full disk: a folder in no list would only take the name
                shutil.rmtree(p, ignore_errors=True)
            raise
        modes_off()
        C = Paths(p)
    try:
        add_quests_from_guide()
    except Exception as e:  # noqa: BLE001
        translation.report(f"Quest rewards from the guide not added: {e}")
    try:
        read_gems_again()
    except Exception as e:  # noqa: BLE001 - they stay as they are
        translation.report(f"Language of the game: {e}")
    name = read_char().get("name") or folder
    translation.report(f"Profile: {name}" + (f" ({translation.ls(reason)})" if reason else ""))
    set_notification("profile", f"Character: {name}", reason or "Profile switched.")


def delete_profile(folder: str) -> None:
    """Moves the folder of a character to the recycle bin. If it is the active one, the app switches to another one first."""
    with LOCK:  # another page can delete one at the same time
        everything = characters.profiles(BASE)
        p = next((p for p in everything if p["folder"] == folder), None)
        if not p:
            raise RuntimeError("Profile not found.")
        if len(everything) < 2:
            raise RuntimeError("This is your only character. Create another one first.")
        if p["active"]:
            switch_profile(next(x["folder"] for x in everything if not x["active"]))
        problem = None
        try:
            characters.delete(BASE, folder)
        except OSError as e:  # the list on the disk still has it. It is only shown with a folder, so it is right all the same
            if (BASE / folder).exists():
                raise
            problem = e
    translation.report(f"Profile deleted, its folder is in the recycle bin: {p['name']}")
    if problem:
        translation.problem(problem, "List of characters")
        raise RuntimeError(f"“{p['name']}” is in the recycle bin and gone from the list. The app only could not save that: {trouble.text(problem)}")


def add_profile(folder: str) -> None:
    """A folder that somebody copied into the folder of the app comes into the list. The app stays with the character it has."""
    with LOCK:
        characters.add(BASE, folder)
    translation.report(f"Profile added: {folder}")


def profile_for_name(name: str) -> str | None:
    """Folder of another profile with this character name (to switch via the game log)."""
    return next((p["folder"] for p in characters.profiles(BASE) if p["name"] == name and not p["active"]), None)


def class_list() -> list[dict]:
    try:
        if not tree.there():
            tree.ensure()
        cl = tree.compact()["classes"]
    except Exception:  # noqa: BLE001 - without tree data the list stays empty
        cl = []
    return [{"name": k["name"], "ascendancies": [a["name"] for a in k["ascendancies"] if not re.search(r"\d$", a["name"])]}
            for k in cl if k["ascendancies"]]


def class_parts(char: dict) -> tuple[str, str]:
    if not tree.there():  # what the setup has written, see class_text(). Otherwise it would ask a finished character for the class again
        own, _, asc = (char.get("class") or "").split("(")[0].partition("/")
        return own.strip(), asc.strip()
    cl, asc = tree.find_class(char.get("class", ""))
    return (cl or {}).get("name", ""), (asc or {}).get("name", "")


def class_text(class_: str, asc: str, build: str) -> str:
    return class_ + (f" / {asc}" if asc else "") + (f" ({build})" if build else "")


def setup_status() -> dict:
    char = read_char()
    e = char.get("setup") or {}
    ok = e.get("confirmed") or {}
    equip, _ = read_gear()
    gear = [s for s in poeitem.GEAR_SLOTS if equip.get(s)]
    cl, asc = class_parts(char)
    build_title = (char.get("build") or {}).get("name") or ""
    known = has_build(char)
    a = char.get("sync") or {}
    try:
        status = tree.read(C.tree)
        current_n, target_n = len(status["current"]["nodes"]), len(status["target"]["nodes"])
    except Exception:  # noqa: BLE001
        current_n = target_n = 0
    skills_n = len(read_json(C.skills, {}).get("skills", [])) if translation.exists(C.skills) else 0
    stash_n = len(read_stash()["items"])
    quests_n = sum(1 for q in char.get("quests", []) if q.get("done"))
    lv = int(char.get("level") or 1)
    modes = char.get("mode") or {}
    no_ai = ai.off()
    s = [
        {"id": "character", "title": "Character", "required": True, "done": bool(char.get("name") and cl),
         "info": f"{char.get('name')} · {class_text(cl, asc, '')} · Level {lv}" if char.get("name") else "",
         "why": "The name links the game log to this profile (level-ups, deaths, act). The class determines the passive tree."},
        {"id": "ai", "title": "AI", "required": False, "done": not ai.not_ready() or ai.declined(),
         "info": "" if ai.not_ready() else f"{ai.PROVIDERS[ai.provider()]['name']} · {ai.display_name()}",
         "why": "It explains what an item means for your build, reads guides and screenshots, and answers questions."},
        {"id": "build", "title": "Build", "required": False, "done": known or bool(ok.get("build")), "info": build_title or build_name() if known else "",
         "why": "With it the app points out weapons that do not fit and rates waystones for your build." if no_ai else
                "With it the AI knows exactly which mods matter to you. Without one it goes by your skills, your weapon and your passive tree."},
        {"id": "gear", "title": "Gear", "required": False,
         "done": bool(gear) and bool(ok.get("gear") or len(gear) >= 8), "info": f"{len(gear)} of 10 slots",
         "why": "Every drop is compared with what you are wearing: resistances, life, attribute requirements."},
        {"id": "quests", "title": "Quest rewards", "required": False, "done": bool(ok.get("quests") or lv <= 2 or quests_n),
         "info": f"{quests_n} done", "why": "Resistance, life and spirit rewards are part of the calculation."},
        {"id": "character_panel", "title": "Character panel", "required": False, "done": bool(a),
         "info": f"Synced {a['time'][8:10]}.{a['time'][5:7]}.{a['time'][:4]} {a['time'][11:16]} at level {a.get('level')}" if a else "",
         "why": "The app calculates your base attributes and resistances from the values in the game. Only then are requirements and resistances correct."},
        {"id": "tree", "title": "Passive Tree", "required": False, "done": bool(current_n or ok.get("tree")),
         "info": f"Current 1 point, target {target_n}" if current_n == 1 else f"Current {current_n} points, target {target_n}", "why": "The app shows what is missing according to your guide and which point comes next." if no_ai else
                "The AI sees what you have allocated and what is missing according to the guide."},
        {"id": "skills", "title": "Skills", "required": False, "done": bool(skills_n or ok.get("skills")),
         "info": "1 skill" if skills_n == 1 else f"{skills_n} skills", "why": "Gem requirements count towards your attributes, +level mods are rated per skill."},
        {"id": "stash", "title": "Stash", "required": False, "done": bool(stash_n or ok.get("stash")),
         "info": "1 kind" if stash_n == 1 else f"{stash_n} kinds", "why": "The app shows for every item which essences, runes and bones from your stash fit." if no_ai else "The AI only suggests crafts with currency you actually have."},
    ]
    for x in s:
        x["skipped"] = not x["done"] and not x["required"] and x["id"] in (e.get("skipped") or [])
    remaining = [x for x in s if x["required"] and not x["done"]]
    return {"steps": s, "open": bool(remaining), "later": bool(e.get("later")), "new": not char.get("name"), "pob": C.before_code.exists(),
            "folder": C.dir.name,
            "character": {"name": char.get("name", ""), "class": cl, "ascendancy": asc, "level": lv, "act": int(char.get("act") or 1),
                          "trade": modes.get("trade", True), "hardcore": bool(modes.get("hardcore"))},
            "build": ({**(char.get("build") or {"name": build_name()}), "weapons": char.get("relevant_weapons", [])} if known else None),
            "build_text": (re.search(r"(?ms)^## Build:.*?(?=^## |\Z)", read(C.knowledge)) or [""])[0].strip(),
            "gear": {sl: equip[sl]["name"] for sl in poeitem.WORN_SLOTS
                            if equip.get(sl)},
            "weapon_classes": list(WEAPON_CLASSES), "sync": a, "mode": bool(STATUS.get("gear_mode")),
            "quests": [{**{k: q.get(k) for k in ("id", "act", "name", "reward", "done")}, "settled": bool(q.get("pick") or q.get("guide"))} for q in char.get("quests", [])]}


def setup_short() -> dict:
    """For /api/state: whether required steps are missing, and how many are finished. One you have left out counts as well: the button would stay for ever."""
    try:
        st = setup_status()
    except Exception:  # noqa: BLE001
        return {"open": False}
    return {"open": st["open"], "later": st["later"], "done": sum(1 for x in st["steps"] if x["done"] or x["skipped"]),
            "total": len(st["steps"])}


def weapon_slots(item: dict, equip: dict) -> list[str]:
    """Where this weapon, shield or quiver can go: in the chosen weapon set, in the setup in all of them."""
    sets = range(1, poeitem.sets_possible(equip) + 1) if STATUS.get("_gear_setup") else [STATUS.get("gear_set") or 1]
    return [poeitem.WEAPON_SETS[n][h == "offhand"] for n in sets for h in poeitem.hands(item, poeitem.in_set(equip, n))]


def setup_slot(item: dict) -> str | None:
    """Slot for an item copied in gear mode; None if exactly this item is already recorded.

    “_gear_done”: slots whose item was copied since the mode is on. With two rings the second one therefore goes to the other slot, whatever comes first."""
    equip, raw = read_gear()
    done = STATUS.setdefault("_gear_done", [])
    norm = lambda t: (t or "").replace("\r\n", "\n").strip()  # noqa: E731
    other_set = closed_slots(raw) + ([] if STATUS.get("_gear_setup") else [s for n, both in poeitem.WEAPON_SETS.items() if n != (STATUS.get("gear_set") or 1) for s in both])
    if there := next((s for s in raw if s not in other_set and norm(worn_text(raw, s)) == norm(item.get("text"))), None):
        done.append(there)
        return None
    type_, cl = poeitem.slot_type(item["class"]), item["class"]
    if same := next((s for s in poeitem.WORN_SLOTS if equip.get(s) and s not in done and s not in other_set and pob_code.alike(item, equip[s])), None):
        return same  # the same item from an export code, the text of the game says more
    # Crafted on since. Two magic rings can have the same name, so one that was copied just now is another one. If two fit, the app cannot know which one it is
    crafted = {s[:-1] if raw.get(s) == poeitem.SAME else s for s in poeitem.WORN_SLOTS if s not in other_set and same_piece(item, equip.get(s)) and (item["rarity"] == "Rare" or s not in done)}
    if len(crafted) == 1:
        return crafted.pop()

    def free(*slots):
        return next((x for x in slots if not equip.get(x)), None) or next((x for x in slots if x not in done), slots[0])
    if type_ == "ring":
        return free(*poeitem.ring_slots())
    if type_ == "charm":
        return free(*poeitem.CHARM_SLOTS[:max(1, poeitem.charm_count(equip, read_char())["count"])])
    if type_ == "flask":
        return "flask2" if "Mana" in cl else "flask1"
    if type_ in ("weapon", "offhand"):
        every = weapon_slots(item, equip) or [poeitem.WEAPON_SETS[STATUS.get("gear_set") or 1][type_ == "offhand"]]  # a shield next to the old staff: the new weapon is copied next
        empty = next((s for s in every if not equip.get(s)), None)
        alike = next((s for s in every if equip.get(s) and equip[s]["class"] == cl and s not in done), None)
        if not STATUS.get("_gear_setup"):  # the button in the Character tab: a new weapon is worn instead of the old one, also if it is of another kind
            return alike or next((s for s in every if equip.get(s) and s not in done), None) or empty or every[0]
        recorded = ((read_char().get("setup") or {}).get("confirmed") or {}).get("gear")  # afterwards a copied weapon is a better one, not one for the next set
        return (alike or empty if recorded else empty or alike) or every[0]
    return type_


SYSTEM_BUILD = ("You set up a character in a local app for Path of Exile 2 (version 1.0). From the guide or the player’s "
                "description you summarise the rules by which the app and you will judge items later. "
                "Answer only with JSON.")


@ai_at_work()
def setup_build(guide: str, description: str, link: str, from_file: bool = False) -> dict:
    guide, description, link = guide.strip()[:80000], description.strip()[:3000], link.strip()[:300]
    if len(guide) < 200 and len(description) < 15:
        raise RuntimeError("Please paste the guide text or describe the build in a few sentences.")
    char = read_char()
    cl, asc = class_parts(char)
    modes = char.get("mode") or {}
    instruction = (
        f"# Character\nClass: {cl or char.get('class') or 'unknown'}, ascendancy: {asc or 'none yet'}, level {char.get('level')}, "
        f"game mode: {'trade' if modes.get('trade', True) else 'SSF (no trade)'}, {'Hardcore' if modes.get('hardcore') else 'Softcore'}\n\n"
        + (f"# Guide (pasted by the player)\n{guide}\n\n" if guide else "")
        + (f"# Description by the player\n{description}\n\n" if description else "")
        + "# Task\nSummarise the build for judging items. Answer only with JSON:\n"
        '{"build_name": "short name", "section": "Markdown, starts with ## Build: <name>", "relevant_weapons": [], '
        '"focus": [], "keywords": [], "vendor_regex": null, "unsure": []}\n'
        f"Rules for “section” ({translation.name()}, concise bullet points, at most about 25 lines):\n"
        "- Main skills and playstyle, order of the ascendancy if it is given.\n"
        "- Offensive priorities as a numbered order (which mods count).\n"
        "- Defensive priorities (Life/ES/Armour/Evasion, resistances, Movement Speed).\n"
        "- Weapon and offhand (which bases), important uniques, goals per act if the guide gives any.\n"
        "- If the build uses two weapon sets: what belongs into set 1 and into set 2, and which skills use which set.\n"
        "- Which attributes the gems mainly need.\n"
        "- What is useless for the build (mods, item classes).\n"
        "- Do not make anything up: what neither the guide nor the description says belongs in “unsure”.\n"
        f"relevant_weapons: weapon and offhand classes of the build, from both weapon sets, only values from {list(WEAPON_CLASSES)}.\n"
        f"focus: only values from {list(FOCUS)}.\n"
        "keywords: up to 30 names of skills, supports, ascendancy nodes, keystones and uniques of the build (as in the game).\n"
        "vendor_regex: a search regex for vendors if the guide gives one (copy it exactly), otherwise null."
    )
    r = ask_ai(instruction, system=SYSTEM_BUILD, timeout=420, json_answer=True)
    if not (j := json_of(r["answer"])):
        raise RuntimeError("The AI did not deliver a build summary. Please try again.")
    name = str(j.get("build_name") or "").strip()[:80] or "Build"
    section = str(j.get("section") or "").strip()
    if not section.startswith("## Build"):
        section = f"## Build: {name}\n{section}"
    with storing(section), LOCK, all_or_nothing(C.guide, C.knowledge, C.character, C.searches):
        if guide and not (from_file and translation.exists(C.guide)):  # a guide you have pasted says more: quest rewards and search strings come from it
            write(C.guide, guide)
        write(C.knowledge, characters.set_knowledge_build(read(C.knowledge), section))
        char = read_char()
        char["build"] = {"name": name, "focus": [x for x in texts_of(j.get("focus")) if x in FOCUS],
                         "keywords": [x[:60] for x in texts_of(j.get("keywords"))][:30], "link": link,
                         "status": now(), "unsure": [shortened(x, 400) for x in texts_of(j.get("unsure"))][:20]}
        char["relevant_weapons"] = [w for w in texts_of(j.get("relevant_weapons")) if w in WEAPON_CLASSES]
        cl, asc = class_parts(char)
        if cl:
            char["class"] = class_text(cl, asc, name)
        write_json(C.character, char)
        rx = str(j.get("vendor_regex") or "").strip()
        if rx:
            strings = read_searches()
            if rx not in {x["string"] for x in strings}:
                strings.append({"id": secrets.token_hex(4), "name": "Vendor: gear for the build (from the guide)", "string": rx[:SEARCH_STORED],
                                "source": "Guide", "explanation": "Taken from the guide by the AI.", "created": now()})
                write_json(C.searches, {"strings": strings})
    try:
        add_quests_from_guide()
    except Exception as e:  # noqa: BLE001
        translation.report(f"Quest rewards from the guide not added: {e}")
    ai_history("Setup: build", section)
    with contextlib.suppress(OSError):  # only a line in the history
        add_to_history(f"Build set up: {name}.")
    return {"section": section, "name": name, "unsure": char["build"]["unsure"],
            "focus": char["build"]["focus"], "weapons": char["relevant_weapons"]}


def setup_build_by_hand(d: dict) -> None:
    """The build without an AI: what the comparison and the waystone check need. A summary that an AI has written stays."""
    name = re.sub(r"\s+", " ", str(d.get("name") or "")).strip()[:80]
    if not name:
        raise RuntimeError("Please give the build a name.")
    weapons, chosen = [w for w in WEAPON_CLASSES if w in (d.get("weapons") or [])], [x for x in FOCUS if x in (d.get("focus") or [])]
    with LOCK:
        char = read_char()
        old = char.get("build") or {}
        by_hand = bool(old.get("by_hand")) if old else not re.search(r"(?m)^## Build:", read(C.knowledge))
        char["build"] = {"keywords": [], "link": "", "unsure": [], **old, "by_hand": by_hand, "name": name, "focus": chosen, "status": now()}
        char["relevant_weapons"] = weapons
        cl, asc = class_parts(char)
        if cl:
            char["class"] = class_text(cl, asc, name)
        write_json(C.character, char)
        if by_hand:
            section = [f"## Build: {name}", "- Entered by the player, without a guide."]
            section += [f"- Weapons: {', '.join(weapons)}"] if weapons else []
            section += [f"- Focus: {', '.join(chosen)}"] if chosen else []
            write(C.knowledge, characters.set_knowledge_build(read(C.knowledge), "\n".join(section)))
    add_to_history(f"Build set up: {name}.")


def setup_action(d: dict) -> dict:
    a = d.get("action")
    if a == "character":
        name = re.sub(r"\s+", "", str(d.get("name") or ""))[:40]
        classes = {k["name"]: k["ascendancies"] for k in class_list()}
        cl, asc = str(d.get("class") or ""), str(d.get("ascendancy") or "")
        if not name:
            raise RuntimeError("Please enter the character name exactly as in the game.")
        if classes and cl not in classes:
            raise RuntimeError("Please choose a class.")
        if asc and asc not in classes.get(cl, []):
            asc = ""
        with LOCK:  # also from the check of the name to the new entry in the list: two pages can ask at the same time
            others = profile_for_name(name) or (C.dir.name if d.get("new") and read_char().get("name") == name else None)
            if others:
                raise RuntimeError(f"There is already a profile for “{name}” (folder “{others}”).")
            char = {} if d.get("new") else read_char()
            values = {"name": name, "class": class_text(cl, asc, (char.get("build") or {}).get("name") or ""),
                      "level": max(1, min(100, int(d.get("level") or 1))), "act": max(1, min(7, int(d.get("act") or 1))),
                      "mode": {"trade": bool(d.get("trade", True)), "hardcore": bool(d.get("hardcore"))}}
            if d.get("new"):
                not_while_the_ai_is_working()  # before anything is created: a profile nobody sees would be left, and the name taken
                switch_profile(characters.create(BASE, name, C.dir, values).name, "newly created", new=True)
            else:
                write_json(C.character, {**char, **values, "setup": char.get("setup") or {}})
        add_to_history(f"Character details changed: {name}, {class_text(cl, asc, '')}." if char.get("name")
                       else f"Character set up: {name}, {class_text(cl, asc, '')}, level {values['level']}, endgame." if values["act"] >= poeitem.LAST_ACT
                       else f"Character set up: {name}, {class_text(cl, asc, '')}, level {values['level']}, Act {values['act']}.")
    elif a == "build":
        result = setup_build(str(d.get("guide") or ""), str(d.get("description") or ""), str(d.get("link") or ""), bool(d.get("from_file")))
        return {**setup_status(), "build_result": result}
    elif a == "build_by_hand":
        setup_build_by_hand(d)
    elif a == "mode":
        gear_mode(bool(d.get("on")), setup=True)
    elif a in ("confirm", "skip", "later", "clear_slot", "same_slot", "quests_until"):
        with LOCK:
            char = read_char()
            e = char.setdefault("setup", {})
            if a == "confirm" and d.get("id") in STEP_IDS:
                e.setdefault("confirmed", {})[d["id"]] = bool(d.get("value", True))
            elif a == "skip":
                e["skipped"] = [x for x in STEP_IDS if x in (*(e.get("skipped") or []), *(d.get("ids") or []))]
            elif a == "later":
                e["later"] = bool(d.get("value", True))
            elif a == "clear_slot":
                if d.get("slot") not in poeitem.WORN_SLOTS:
                    raise RuntimeError("Unknown slot.\x04setup")  # context for the translation, see translation.CONTEXT
                set_slot(d["slot"], "")
            elif a == "same_slot":  # the weapon of the first set is used in this one as well
                if d.get("slot") not in poeitem.SET_SLOTS:
                    raise RuntimeError("Unknown slot.\x04setup")
                set_slot(d["slot"], poeitem.SAME)
            elif a == "quests_until":
                until = int(d.get("act") or 0)
                yours = [q["id"] for q in char.get("quests", []) if not q.get("done") and q.get("act", 99) < until]
                for q in char.get("quests", []):
                    if not q["id"].startswith("trial"):
                        q["done"] = q.get("act", 99) < until or (q.get("done") and q.get("act", 99) >= until)
                char["quests"] = campaign.apply_choices(char.get("quests", []), read(C.guide), translation.english)[0]
                tell_points(settle_points(char, points_open(char), yours))
            write_json(C.character, char)
    else:
        raise RuntimeError("Unknown action.")
    return setup_status()


class Options(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        """The one of Python only writes to the console, and mostly there is none, see tell_why()."""
        language()
        sys.exit(translation.ls(f"The app does not understand how it was started: {message}"))


def start_options() -> argparse.Namespace:
    """The options of the start, and BASE. With a wrong one the app ends and says why, before it has changed anything."""
    global BASE
    ap = Options(prog="server.py", description="PoE 2 Armory: local web app and overlay for Path of Exile 2")
    ap.add_argument("--folder", "--ordner", dest="folder", help="use this character folder (default: the last active profile)")
    ap.add_argument("--base", "--basis", dest="base", help="folder that holds the character folders (default: next to _app)")
    ap.add_argument("--port", default="8737", help="port on 127.0.0.1 (default: 8737, the next free one if taken)")
    ap.add_argument("--no-browser", "--kein-browser", dest="no_browser", action="store_true", help="do not open the browser")
    ap.add_argument("--no-logger", "--kein-logger", dest="no_logger", action="store_true", help="do not watch Ctrl+Alt+C")
    ap.add_argument("--no-overlay", "--kein-overlay", dest="no_overlay", action="store_true", help="do not start the overlay")
    ap.add_argument("--offline", action="store_true", help="no automatic downloads (patch notes, game data, images)")
    ap.add_argument("--game-data", "--spieldaten", dest="game_data", help="other folder for the game data (for tests)")
    ap.add_argument("--releases", help="other address for the list of versions (for tests)")
    ap.add_argument("--game-log", "--spiel-log", dest="game_log", help="path to Path of Exile 2\\logs\\Client.txt (default: found automatically)")
    args = ap.parse_args()
    if args.base:
        BASE = Path(args.base).resolve()
        if not BASE.is_dir():
            BASE, missing = MAIN_DIR, BASE  # here are the settings with the language
            language()
            sys.exit(translation.ls(f"Folder not found: {missing}"))
    else:
        BASE = MAIN_DIR
    if args.folder:
        there = lambda p: p.is_dir() and p.name not in characters.RESERVED and not p.is_relative_to(APP_DIR)  # noqa: E731
        p = Path(args.folder).resolve()
        if not there(p) and Path(args.folder).name == args.folder:  # only its name. “Start Armory.cmd” starts in _app, so it would never be found there
            p = BASE / args.folder
        if not args.base and characters.folders(p.parent):
            BASE = p.parent
        if there(p):
            args.folder = str(p)
            BASE = BASE if args.base else p.parent
        elif updates.just_replaced(MAIN_DIR):  # with the options of the version before, and its character can be deleted by now. If this one ended, the update would be taken back
            args.folder = None
        else:
            language()
            names = ", ".join(characters.folders(BASE))
            sys.exit(translation.ls(f"There is no character folder “{args.folder}”. In {BASE} there are: {names}." if names else
                                    f"There is no character folder “{args.folder}”, and there is none at all in {BASE}."))
    if not re.fullmatch(r"[0-9]{1,5}", args.port) or not 1 <= int(args.port) <= 65535:
        language()
        sys.exit(translation.ls(f"--port needs a number from 1 to 65535, not “{args.port}”."))
    args.port = int(args.port)
    return args


def remove_leftovers() -> None:
    """What stays if the PC goes off while a file is being written. Only by the names the app gives them, only where nothing of the player is, and never in the folder of a character."""
    for folder, name in ((BASE, r"self-test-[0-9a-f]{8}\.tmp|armory-(?:settings|profiles)\.json\.tmp"), (APP_DIR, r"self-test-[0-9a-f]{8}\.tmp"), (images.DIR, r"(?:catalog|index)\.json\.tmp|.+\.(?:png|webp)\.\d+\.tmp"),
                         (APP_DIR / "game-data", r"[\w-]+\.json\.tmp"), (tree.DIR, r"(?:data|compact)\.json\.tmp"), (tree.DIR / "assets", r"[\w-]+\.(?:json|webp)\.tmp"), (pob_calc.COPIES, r"results\.json\.gz\.new")):
        for p in folder.iterdir() if folder.is_dir() else ():
            with contextlib.suppress(OSError):
                if re.fullmatch(name, p.name) and p.is_file() and time.time() - p.stat().st_mtime > 600:  # the version before an update can still be at one
                    p.unlink()


def ports_from(first: int) -> range:
    """What the app tries, one after the other."""
    return range(first, min(first + PORTS, 65536))


def main():
    global C, OFFLINE
    output_to_file()
    args = start_options()
    CALCULATOR.file = pob_calc.COPIES / "results.json.gz"
    first = updates.just_replaced(MAIN_DIR)  # the version before may still be ending
    if first and (other := updates.wait_for_first(MAIN_DIR)):  # a second start while an update restarts the app
        if other == "back":
            return
        first = False
        if running := armory_here(ports_from(args.port)):
            return open_running(running)
    if not first and (running := armory_here(ports_from(args.port)[1:])):
        return open_running(running)
    damaged = characters.rename_settings(BASE)
    watch = not args.no_logger and os.name == "nt"
    if watch:
        read_game_settings()
    language()  # before the first profile: it is created in this language
    C = Paths(characters.set_up(BASE, args.folder, damaged))
    global GAME_LOG
    GAME_LOG = Path(args.game_log) if args.game_log else find_game_log()
    translation.report(f"Game log: {GAME_LOG or 'not found'}", stamp=False)
    if not C.dir.is_dir():
        sys.exit(translation.ls(f"Folder not found: {C.dir}"))
    for x in characters.REPAIRED:
        line = translation.ls(f"{x['file']} was damaged. In its place is now the backup with the content of {x['backup']}." if x["backup"] else
                              f"{x['file']} was damaged, and there was no backup of it.")
        translation.report(f"{x['character']}: {line}" if x["character"] else line)
        if x["character"] in ("", C.dir.name):
            add_to_history(line)

    try:
        old_ones = stop_old_instances(args.port)
    except Exception as e:  # noqa: BLE001 - this check must never prevent the start
        translation.report(f"Could not check for a running Armory: {e}", stamp=False)
        old_ones = []
    if old_ones:
        translation.report(f"An older Armory was still running (process {', '.join(map(str, old_ones))}) and has been "
                            "stopped. You can close its old console window.", stamp=False)
    elif not first and armory_here([args.port]):
        return open_running(args.port)
    server = None
    for port in ports_from(args.port):
        try:
            server = SingleServer(("127.0.0.1", port), Handler)
            STATUS["port"] = port
            break
        except OSError:
            continue
    if not server:
        sys.exit(translation.ls("No free port found."))
    if running := another_one(STATUS["port"], first):
        server.server_close()
        return open_running(running)

    try:
        begin_introduction()
    except Exception as e:  # noqa: BLE001 - the start must not fail because of this
        translation.problem(e, "begin_introduction")
    if watch:
        threading.Thread(target=foreign_loop, daemon=True).start()
        threading.Thread(target=logger_loop, daemon=True).start()
        threading.Thread(target=room_loop, daemon=True).start()
    if args.game_data:
        gamedata.DIR = Path(args.game_data).resolve()
    threading.Thread(target=dictionary, daemon=True).start()  # so that the first answer does not wait for it
    OFFLINE = images.OFFLINE = tree.OFFLINE = args.offline
    if args.releases:
        updates.RELEASES = args.releases
    try:
        remove_leftovers()
        updates.tidy_up(MAIN_DIR)
        refresh_autostart()
    except (OSError, subprocess.SubprocessError) as e:
        translation.report(f"Cleaning up after the update: {e}")
    if not args.offline:
        threading.Thread(target=update_loop, daemon=True).start()
    in_english = language_of_game() == "en"
    LOADING.plan(*(() if args.offline else ("tree", "images", "quests", "patch", "game_data")), *(() if args.offline or in_english else ("language",)), *(("calculations",) if pob_settings()["on"] else ()))
    if not args.offline and not in_english:
        threading.Thread(target=prepare_language, daemon=True).start()
    if not args.offline:
        threading.Thread(target=check_loop, daemon=True).start()
    threading.Thread(target=preload_loop, daemon=True).start()
    try:
        add_quests_from_guide()
    except Exception as e:  # noqa: BLE001 - the start must not fail because of this
        translation.report(f"Quest rewards from the guide not added: {e}")
    if GAME_LOG:
        threading.Thread(target=game_log_loop, daemon=True).start()
    threading.Thread(target=backup_loop, daemon=True).start()
    url = f"http://127.0.0.1:{STATUS['port']}/"
    translation.report(f"PoE 2 Armory is running: {url}", stamp=False)
    translation.report(f"Character folder: {C.dir}", stamp=False)
    translation.report("Press Ctrl+Alt+C in the game and items show up in the loot tab. To quit: tray icon → “Quit Armory”.", stamp=False)
    # Without the overlay there is no tray icon either: show the browser then
    without_overlay = not args.no_overlay and os.name == "nt" and not start_overlay()
    if not args.no_browser or without_overlay:
        webbrowser.open(url)
    threading.Thread(target=update_runs, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def tell_why(e: BaseException) -> None:
    """Without a console window nobody sees why the app does not start. A program of its own shows it, so this one can end: after an update the old version waits for that."""
    reason = e.code if isinstance(e, SystemExit) else translation.ls(trouble.text(e)) if isinstance(e, OSError) else f"{type(e).__name__}: {e}"  # nobody can look at the self-test now
    if not isinstance(reason, str) or os.name != "nt" or Path(sys.executable).stem.lower() != "pythonw":
        return
    text = [translation.ls("PoE 2 Armory could not start."), reason]
    if isinstance(e, PermissionError):
        text.append(translation.ls("Windows does not let the app write into its folder. Move the whole folder to a place of your own, for example Documents, and start it again."))
    subprocess.Popen([sys.executable, "-I", "-c", "import ctypes, sys; ctypes.windll.user32.MessageBoxW(None, sys.argv[1], 'PoE 2 Armory', 0x10030)", "\n\n".join(text)])


if __name__ == "__main__":
    try:
        main()
    except (SystemExit, Exception) as problem:
        if isinstance(problem, SystemExit):
            updates.not_counted(MAIN_DIR)
        tell_why(problem)
        raise
    updates.not_counted(MAIN_DIR)
