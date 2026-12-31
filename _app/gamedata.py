"""Game data from poe2db.tw: mod tiers, essences, runes. Stored locally, checked regularly.

Source: poe2db.tw (content CC BY-NC-SA 3.0, game content © Grinding Gear Games). The data is not shipped with the app,
every installation loads it itself. Pages are requested one by one with a pause, at most once a day.
The game is always right: every copied item text names tier and value range and so checks the data.
"""
from __future__ import annotations

import contextlib
import gzip
import hashlib
import html
import itertools
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

import network
import poeitem
import translation
import trouble

DIR = Path(__file__).resolve().parent / "game-data"
BASE_URL = "https://poe2db.tw/us/"
UA = {"User-Agent": "PoE2-Armory-local/1.0 (private tool)", "Accept-Encoding": "gzip"}
PAUSE_S = 0.5          # between two pages
INDEX_PAGE = "Modifiers"  # this page lists all pages with mods
FORMAT = 2             # raise this when the structure of the stored data changes
READER = 7             # raise this when more or something else is read from the pages: everything is loaded again once, and the old data stays until then
SHORTER_DAYS = 3       # a page with far fewer modifiers than before counts if it still says the same after so many days
SOCKETABLE = ("socketable", "Rune", "SoulCore", "UniqueRune", "Idol", "AbyssalEye")  # until 22 December 2026 poe2db had all of them in the first list. There are more: see read_page()
OPENED = ("soul", "chronomancy", "destruction", "marksman", "decay", "berserking")  # modifiers that only come as long as the item has a rune with “Can roll Soul modifiers”
_OPENS = re.compile(rf"^Can roll ({'|'.join(OPENED)}) modifiers$", re.I)
OWN_LISTS = {"Grasping Mail": "Body Armours", "Trarthan Cannon": "Crossbows"}  # bases with other modifiers than the rest of their type, so each has a page of its own
_MARK = re.compile(r"no_\w+_spell_mods|\w+_implicit_skill")  # staves and wands have such marks, and modifiers bring them: some others cannot come then
BLOOD = {"karui": "Komaki", "ezomyte": "Eldra", "maraketh": "Rithva", "vampire": "Sevira"}  # {tag on poe2db: the name in “Bloodvial of …”}
ARMOUR = {"Gloves", "Boots", "Helmets", "Body Armours"}
BASE_PAGES = ("Gloves", "Boots", "Helmets", "Body_Armours")  # for the other types the bases are on the page with the mods
BASES_COMPARED = ARMOUR | {"Targes", "Bucklers", "Tower Shields", "Crest Shields", "Foci"}
SUPPORTS_DAYS = 7
GEM_NAMES_DAYS = 7
CHARMS_DAYS = 30
NAMES_FORMAT = 3  # raise this when the structure of names.json changes
GEM_NAMES_URL = "https://repoe-fork.github.io/poe2/base_items.min.json"
AREAS_URL = "https://repoe-fork.github.io/poe2/world_areas.min.json"
MONSTERS_URL = "https://repoe-fork.github.io/poe2/default_monster_stats.min.json"
CURRENCIES_URL = "https://raw.githubusercontent.com/Kvan7/Exiled-Exchange-2/master/renderer/public/data/en/items.ndjson"
GEM_ID = re.compile(r"/(?:SkillGem|Support)\w+$")  # two supports have no “Gem” in it: SupportEnervation and SupportOlrothsConviction
# Desecration (poe2db and wiki): kind of bone per item type, Gnawed only up to this item level, Ancient only from this mod level on
GNAWED_UP_TO, ANCIENT_FROM = 64, 40
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
_LOCK = threading.Lock()
FILES = threading.RLock()  # several threads write, and whoever changes a part of status.json must not lose what another one has just added
_CACHE: dict = {"key": None, "data": None, "index": {}}


# --- Loading and reading pages -------------------------------------------------------------------

def fetch(page: str) -> str:
    with network.urlopen(urllib.request.Request(BASE_URL + page, headers=UA), timeout=20) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
    return raw.decode("utf-8", "replace")


def plain(x) -> str:
    x = re.sub(r"<br\s*/?>", " / ", str(x))
    x = html.unescape(re.sub(r"<[^>]+>", "", x)).replace("—", "-").replace("–", "-")
    return re.sub(r"\s+", " ", x).strip()


_NO_TEXT = re.compile(r" \[-?\d+(?:,-?\d+)*\]$")  # the game has no words for this effect, so poe2db shows its internal name: “companions gain onslaught when you parry [1]”


def _in_words(lines: list[str]) -> list[str]:
    """Internal names only stay if there is nothing else."""
    return [z for z in lines if not _NO_TEXT.search(z)] or lines


def _mod(x) -> str:
    """The text of a modifier as the game shows it. “[Impales]” is its own mark for a word it explains."""
    return re.sub(r"\[([A-Z]\w*)\]", r"\1", " / ".join(_in_words(plain(x).split(" / "))))


def page_list(catalog: str) -> list[str]:
    return sorted(set(re.findall(r'href="/us/([^"#]+)#ModifiersCalc"', catalog)))


def read_page(text: str) -> dict:
    """Mods of a page, compact: [name, 1 prefix/2 suffix, required item level, groups, text].

    weights: how often every entry of "normal" comes compared with the others. The game keeps this to itself. The community measured it in Early Access, nobody knows whether it is still right, and 1 stands for “not estimated yet”.
    marks: for every entry of "normal" [with which marks on the item it cannot come, which ones it brings], empty for most. Only staves and wands have them: a modifier for fire spells brings “no_cold_spell_mods”."""
    m = re.search(r"new ModsView\((\{.*?\})\);", text, re.S)
    if not m:
        raise ValueError("no mod data on the page")
    j = json.loads(m.group(1))
    for x in j.get("bloodmark") or []:  # all of them have the same name. Whose Bloodvial brings it is in the tags, and a few come from two
        x["Name"] = ", ".join(who for tag, who in BLOOD.items() if f"conquerors_{tag}_mod" in (x.get("fossil_no") or []))

    if (j.get("baseitem") or {}).get("Code") == "Grasping Mail":  # the page also has what the Genesis Tree gives to rings, and no currency brings that
        j["normal"] = [x for x in j.get("normal") or [] if "ring" in (tags := x.get("spawn_no") or []) or not any(t.startswith("genesis_tree") for t in tags)]
    weights: list[int] = []
    marks: list[list] = []

    def entries(*kinds: str) -> list:
        out = []
        for a in kinds:
            for x in j.get(a) or []:
                e = [plain(x["Name"]), int(x["ModGenerationTypeID"]), int(x["Level"]), list(x["ModFamilyList"]), _mod(x["str"])]
                if e not in out:
                    out.append(e)
                    if a == "normal":
                        weights.append(int(w) if (w := str(x.get("DropChance") or 0)).isdigit() else 0)
                        found = [[t for t in x.get(tags) or [] if _MARK.fullmatch(t)] for tags in ("spawn_no", "adds_no")]
                        marks.append(found if any(found) else [])
        return out

    d = {"normal": entries("normal"), "essence": entries("essence"), "perfect": entries("perfect_essence"),
         "desecrated": entries("desecrated"), "corrupted": entries("corrupted"), "upgraded": entries("corruption_upgrade"), "bloodmark": entries("bloodmark"),
         "otherworldly": entries("breach_otherworldly"), **{k: entries(k) for k in OPENED}}
    d.update(weights=weights, marks=marks)
    # Each kind has a list of its own, the Raven-Touched Shard is alone in “CongealedMist”. The type says what goes into a socket, no matter what the list is called
    d["sockets"] = [[plain(x["Name"]), plain(x["str"])] for k, mods in j.items() if isinstance(mods, list) for x in mods if isinstance(x, dict) and (k in SOCKETABLE or x.get("type") == "socketable")]
    if not d["normal"]:
        raise ValueError("no normal mods on the page")
    return d


def read_bases(text: str, page: str) -> list:
    """Bases of an item type: [name, level, requirements, values, implicits]. Runeforged variants and bases the game does not use do not count."""
    i = text.find(f'id="{page.replace("_", "")}Item"')
    if i < 0:
        return []
    j = text.find('class="tab-pane', i + 40)
    out = []
    for s in text[i:j if j > 0 else len(text)].split('<div class="col">')[1:]:
        n = re.search(r'<a class="whiteitem[^"]*"[^>]*>([^<]+)</a>', s)
        if not n or n.group(1).startswith(("Runeforged ", "Runemastered ", "[DNT")):
            continue
        r = re.search(r'<div class="requirements">(.*?)</div>', s, re.S)
        r = plain(r.group(1)) if r else ""
        lv = re.search(r"Level (\d+)", r)
        values = [plain(p).split(":", 1) for p in re.findall(r'<div class="property">(.*?)</div>', s, re.S) if ":" in plain(p)]
        out.append([html.unescape(n.group(1)), int(lv.group(1)) if lv else 1,
                    sorted(a.lower() for a in re.findall(r"\d+ (Str|Dex|Int)\b", r)), {k.strip(): v.strip() for k, v in values},
                    [plain(x) for x in re.findall(r'<div class="implicitMod">(.*?)</div>', s, re.S)]])
    return out


def read_supports(text: str) -> list:
    """“Recommended Support Gems” of a skill page: [[tier, [names]], …]."""
    i = text.find("Recommended Support Gems")
    if i < 0:
        return []
    return [[int(plain(a)), [plain(x) for x in re.findall(r"<a [^>]*>(.*?)</a>", b, re.S) if plain(x)]]
            for a, b in re.findall(r"<tr><td>(.*?)</td><td>(.*?)</td></tr>", text[i:text.find("</table>", i)], re.S)]


def read_weapon(text: str) -> str | None:
    """Which weapon the skill of this page needs: “Bows”, “One Hand Maces, Two Hand Maces”, “Any Melee Martial Weapon”. Empty if it needs none, None if the page
    does not say. The gem comes first on its page and has up to two lines “Requires:”, one with the level and the attributes, one with the weapon."""
    i = text.find("GemPopup")
    needs = [plain(x).removeprefix("Requires:").strip() for x in re.findall(r'<div class="requirements">(.*?)</div>', text[i:text.find("secDescrText", i)], re.S)] if i >= 0 else []
    if not any(x.startswith("Level") for x in needs):
        return None
    return re.sub(r"\s+,", ",", next((x for x in needs if not x.startswith("Level")), ""))[:120]


def read_tags(text: str) -> str:
    """The tags of the skill gem of this page as the game writes them: “Spell, AoE, Physical”."""
    i = text.find("GemPopup")
    head = text[i:text.find("secDescrText", i)] if i >= 0 else ""
    return ", ".join(x for m in re.findall(r'<span class="GemTags">((?:<[^>]*>)*[^<]*)', head) if (x := plain(m)))[:200]


# --- Patch notes ---------------------------------------------------------------------------------

def parse_patch(name: str | None) -> tuple[str, int] | None:
    """“1.0.0c Hotfix 5” → ("1.0.0c", 5). The first hotfix has no number."""
    m = re.search(r"\b(\d+\.\d+\.\d+[a-z]?)\b(?:\W*(Hotfix)\b(?:\W*(\d+))?)?", name or "", re.I)
    return (m.group(1).lower(), int(m.group(3) or 1) if m.group(2) else 0) if m else None


def patch_name(version: str, hotfix: int, after: int = 0) -> str:
    """“1.0.0c Hotfix 5”; with the last known hotfix all new ones: “1.0.0c Hotfix 3–5”."""
    return version + ("" if not hotfix else " Hotfix" if hotfix == 1 else f" Hotfix {after + 1}–{hotfix}" if after and hotfix > after + 1 else f" Hotfix {hotfix}")


def patch_order(patch: tuple[str, int]) -> tuple:
    m = re.match(r"(\d+)\.(\d+)\.(\d+)([a-z]?)", patch[0])
    return (*map(int, m.groups()[:3]), m.group(4), patch[1])


def patch_page(version: str) -> str:
    return "Version_" + version.upper()


def patch_versions(home: str) -> list[str]:
    """The versions the start page links to, oldest first."""
    return sorted({v.lower() for v in re.findall(r'href="(?:/us/)?Version_(\d+\.\d+\.\d+[A-Za-z]?)"', home)}, key=lambda v: patch_order((v, 0)))


def patch_parts(text: str, version: str) -> list[tuple[int, str]]:
    """The notes of a version page: [(0, notes of the version), (1, first hotfix), …]."""
    out: list[tuple[int, list[str]]] = []
    for tag, inner in re.findall(r"<(h[1-6]|li|p)\b[^>]*>(.*?)</\1>", text, re.S):
        line = plain(inner)
        if tag[0] == "h":
            patch = parse_patch(line)
            if tag == "h1" or patch and patch[0] == version.lower() and patch[1]:
                out.append((patch[1] if patch else 0, [f"## {line}"]))
                continue
            if tag == "h5":  # the boxes below the notes
                break
        if out and line:
            out[-1][1].append(f"### {line}" if tag[0] == "h" else f"- {line}")
    return [(h, "\n".join(rows)) for h, rows in out]


def goes_live(text: str) -> int:
    """When the patch of a version page comes, in seconds since 1970. 0 if nobody says so, then it is there.

    Its notes can be out before it. poe2db then counts down between the heading and the notes."""
    above = re.search(r"<h1\b[^>]*>.*?</h1>(.*?)(?:<h[1-6]\b|$)", text, re.S)
    at = re.search(r'\bdata-countdown="(\d{10})"', above[1]) if above else None
    return int(at[1]) if at else 0


# --- Storage ------------------------------------------------------------------------------------

def _read(name: str, default: dict) -> dict:
    try:
        d = json.loads(translation.read_bytes(DIR / name))
    except (FileNotFoundError, ValueError):
        return default
    return d if isinstance(d, dict) else default  # damaged: load it again


def _write(name: str, content) -> None:
    with FILES:
        DIR.mkdir(parents=True, exist_ok=True)
        translation.save(DIR / name, json.dumps(content, ensure_ascii=False, separators=(",", ":")))


def data() -> dict:
    """{"loaded", "patch", "pages": {page: …}}; empty as long as nothing is loaded."""
    try:
        st = translation.stat(DIR / "mods.json")
        key = (st.st_mtime_ns, st.st_size)
    except FileNotFoundError:
        key = None
    if _CACHE["key"] != key or _CACHE["data"] is None:
        d = _read("mods.json", {}) if key else {}
        _CACHE.update(key=key, data=d if d.get("format") == FORMAT else {}, index={})
    return _CACHE["data"]


# --- Item ↔ data --------------------------------------------------------------------------------

def page_for(item: dict) -> str | None:
    """Which page applies to this item, None if it is not in the loaded data."""
    pages = data().get("pages") or {}
    return next((p for p in (page_name(item), page_name(item, False)) if p in pages), None)


def page_name(item: dict, own: bool = True) -> str | None:
    """Name of the page with the modifiers of this item. The mods of armour depend on Str/Dex/Int of the base. own: a few bases have a page of their own."""
    cl = item.get("class", "")
    if own and (base := next((b for b, c in OWN_LISTS.items() if c == cl and b in f"{item.get('name', '')} {item.get('base', '')}"), None)):
        return base.replace(" ", "_")
    if cl == "Jewels":
        header = f"{item.get('name', '')} {item.get('base', '')}"
        j = next((x for x in ("Ruby", "Emerald", "Sapphire", "Diamond") if x in header), None)
        return j and ("Time-Lost_" if "Time-Lost" in header else "") + j
    page = cl.replace(" ", "_")
    if cl in ARMOUR:
        reqs = [a for a in ("str", "dex", "int") if (item.get("requirements") or {}).get(a)]
        if not reqs:  # low bases do not require an attribute yet: use the type of defence instead
            names = " ".join(l for l, _ in item.get("properties", []))
            reqs = [a for a, word in (("str", "Armour"), ("dex", "Evasion"), ("int", "Energy Shield")) if word in names]
        if not reqs:
            return None
        page += "_" + "_".join(reqs)
    return page


_RANGE = re.compile(r"-?\d+(?:\.\d+)?\((-?\d+(?:\.\d+)?)-(-?\d+(?:\.\d+)?)\)")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def _counted(text: str) -> str:
    """“an additional Attack” → “1 additional Attack”. The game has its own words for one, the lists only sometimes."""
    return re.sub(r"\ban additional\b", "1 additional", text)


def _numbers(text: str) -> tuple:
    return tuple(sorted(float(x) for x in _NUMBER.findall(_counted(text))))


def _template(text: str) -> str:
    """The text without its numbers, only for comparing: “+1 Cooldown Use” and “+2 Cooldown Uses” are the same modifier."""
    return re.sub(r"(?<=\w)s\b", "", re.sub(r"[+-]?\(?\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?\))?", "#", _counted(text)))


def _mod_text(mod: dict) -> str:
    z = " / ".join(x.strip() for x in mod["lines"] if not x.strip().startswith("("))
    return _RANGE.sub(r"(\1-\2)", z.replace("—", "-")).replace(" - Unscalable Value", "").strip()


def _index(page: str) -> dict:
    data()
    ix = _CACHE["index"].get(page)
    if ix is None:
        ix, d = {"name": {}, "order": {}, "marks": {}}, _CACHE["data"]["pages"][page]
        for part in ("normal", *OPENED):  # what a rune opens has tiers of its own, even if a normal modifier says the same
            for e, marks in itertools.zip_longest(d.get(part) or [], part == "normal" and d.get("marks") or []):
                key = (e[1], tuple(e[3]), _template(e[4]), part)
                ix["name"].setdefault((e[1], e[0]), []).append((e, part))
                ix["order"].setdefault(key, []).append(e)
                if marks:
                    ix["marks"][key] = marks
        for r in ix["order"].values():
            r.sort(key=lambda e: -e[2])
        _CACHE["index"][page] = ix
    return ix


def opened(item: dict) -> tuple[str, ...]:
    """Which lists the runes of an item open: “Can roll Marksman modifiers” → ("marksman",)"""
    return tuple(dict.fromkeys(m[1].lower() for z in item.get("runes") or [] if (m := _OPENS.match(poeitem.clean(z)))))


def _by_text(ix: dict, g: int, mod: dict) -> list[tuple[list, str]]:
    """(entry, its list) with the same text and the same range of values, whatever the modifier is called."""
    text = _mod_text(mod)
    return [(e, part) for (g2, _, t, part), entries in ix["order"].items() if g2 == g and t == _template(text) for e in entries if _numbers(e[4]) == _numbers(text)]


def affix_names() -> tuple[set[str], set[str]]:
    """The English names of all prefixes and suffixes: “Caster's”, “of Havoc”."""
    pages = data().get("pages") or {}
    if "affixes" not in _CACHE["index"]:
        _CACHE["index"]["affixes"] = tuple({e[0] for p in pages.values() for e in p["normal"] if e[1] == g} for g in (1, 2))
    return _CACHE["index"]["affixes"]


def affix_name(item: dict, mod: dict, page: str) -> str | None:
    """English name of a modifier from a game in another language. None if the text does not settle it."""
    found = {e[0] for e, _ in _by_text(_index(page), 1 if mod["kind"] == "prefix" else 2, mod)}
    return found.pop() if len(found) == 1 else None


def mod_info(item: dict, mod: dict, page: str) -> dict | None:
    """Classification of a mod: tier, number of tiers, best tier for this item level. None if it does not match."""
    if mod["kind"] not in ("prefix", "suffix") or not mod.get("name"):
        return None
    ix, g = _index(page), 1 if mod["kind"] == "prefix" else 2
    candidates = ix["name"].get((g, mod["name"]), []) or _by_text(ix, g, mod)
    if not candidates:
        return None
    text = _mod_text(mod)
    candidates = [x for x in candidates if _template(x[0][4]) == _template(text)] or candidates  # all that Thrud's Might opens has the same two names
    hit = [x for x in candidates if _numbers(x[0][4]) == _numbers(text)]
    e, part = (hit or candidates)[0]
    order = ix["order"][(g, tuple(e[3]), _template(e[4]), part)]
    tiers = sorted({x[2] for x in order}, reverse=True)  # the same tier can appear several times
    tier = tiers.index(e[2]) + 1
    info = {"tier": tier, "of": len(tiers), "groups": e[3], "fits": bool(hit) and mod.get("tier") in (None, tier), **({"opened": part} if part in OPENED else {})}
    if not info["fits"]:
        info["data"], info["game"] = e[4], text
    il = item.get("ilvl")
    if il:
        possible = [i for i, l in enumerate(tiers) if l <= il]
        if possible:
            b = min(possible[0] + 1, tier)
            info["best"] = b
            info["best_text"] = next(x[4] for x in order if x[2] == tiers[b - 1])
            if b > 1:
                info["next_from"] = tiers[b - 2]  # the tier above would need this item level
    return info


def groups_of(mod: dict, page: str) -> list[str] | None:
    """The groups of a prefix or suffix on an item, also of one that only a bone or an essence brings. Two modifiers of the same group never come together. None if the data does not have it."""
    if mod["kind"] not in ("prefix", "suffix") or mod.get("info"):
        return (mod.get("info") or {}).get("groups")
    kind, text, d = 1 if mod["kind"] == "prefix" else 2, _template(_mod_text(mod)), data()["pages"][page]
    return next((e[3] for part in ("desecrated", "otherworldly", "essence", "perfect", "bloodmark") for e in d.get(part) or [] if e[1] == kind and _template(e[4]) == text), None)


# --- Tiers of an item that only has values -----------------------------------------------------------

_SPAN = re.compile(r"\((-?\d+(?:\.\d+)?)-(-?\d+(?:\.\d+)?)\)|(\d+(?:\.\d+)?)")
_HEADER = re.compile(r"^\{ ((?:\w+ )*)(Prefix|Suffix) Modifier(?: \"([^\"]*)\")? \}$")
MAX_WAYS = 4000


def _in_range(part: str, line: str) -> bool:
    """“20% increased Physical Damage” is within “(20-24)% increased Physical Damage”."""
    if re.sub(r"\s+", " ", _SPAN.sub("#", part)).strip().lower() != re.sub(r"\s+", " ", _SPAN.sub("#", line)).strip().lower():
        return False
    spans = [sorted((abs(float(a or c)), abs(float(b or c)))) for a, b, c in _SPAN.findall(part)]
    values = [float(x) for x in _NUMBER.findall(line)]
    return len(values) == len(spans) and all(low - .005 <= v <= high + .005 for v, (low, high) in zip(values, spans))


def recognise(page: str, lines: list[tuple[str, str]], ilvl: int | None, limit: dict[str, int], fractured: set[int] = frozenset(),
              names: dict[int, str] | None = None, special: set[int] = frozenset(), opened: tuple[str, ...] = ()) -> dict[int, tuple]:
    """Which modifiers the lines of an item come from: {number of the line: (numbers of all lines of this modifier in its order, entry)}.

    lines: [("prefix" or "suffix", text without ranges)]. A modifier can have two lines, and two modifiers can have the same line. So all ways to explain
    the whole item are compared, and only what is the same in all of them counts. With 744 modifiers of real items it was right for 740 and gave no answer for 4,
    with 850 000 of random items it was never wrong and gave no answer for 3 of 100.

    Modifiers that only come from essences, alloys, desecration and Bloodvials are possible explanations as well, but they have no tier.

    limit: how many prefixes and suffixes the item can have. fractured: lines that can be better than the item level allows, as the special ones. names: what the modifier of a line is called, where it is known (magic items).
    special: lines that are marked as crafted or desecrated. opened: lists that a rune of the item opens, see opened(). Without the rune they are still possible, it can have been replaced since."""
    ways: list[list] = [[] for _ in lines]
    d = data()["pages"][page]
    usual = [e for part in ("normal", *opened) for e in d.get(part) or []]
    normal, free = {(e[1], e[4]) for e in usual}, {*fractured, *special}
    others = [e for part in ("essence", "perfect", "desecrated", "otherworldly", "bloodmark", *(x for x in OPENED if x not in opened)) for e in d.get(part) or [] if part != "essence" or (e[1], e[4]) not in normal]  # most essences give a normal modifier
    for e, is_normal in itertools.chain(((e, True) for e in usual), ((e, False) for e in others)):
        same_text = not is_normal and (e[1], e[4]) in normal
        if same_text and not special:
            continue
        too_high = is_normal and ilvl and e[2] > ilvl
        if too_high and not free:
            continue
        kind = {1: "prefix", 2: "suffix"}.get(e[1])
        places = [[i for i, (k, t) in enumerate(lines) if k == kind and _in_range(part, t)] for part in e[4].split(" / ")]
        if all(places):
            for chosen in itertools.product(*places):
                if len(set(chosen)) == len(chosen) and (not too_high or free.issuperset(chosen)) and all((names or {}).get(i, e[0]) == e[0] for i in chosen) \
                        and not (same_text and not special.issuperset(chosen)):
                    for i in chosen:
                        ways[i].append((chosen, e, is_normal))
    found: list[dict] = []

    def explain(i: int, used: frozenset, groups: frozenset, count: dict, so_far: dict) -> None:
        while i < len(lines) and i in used:
            i += 1
        if len(found) >= MAX_WAYS:
            return
        if i == len(lines):
            found.append(so_far)
            return
        k = lines[i][0]
        for chosen, e, is_normal in ways[i]:
            if not used & set(chosen) and not groups & set(e[3]) and count[k] < limit[k]:
                explain(i + 1, used | set(chosen), groups | set(e[3]), {**count, k: count[k] + 1}, {**so_far, **dict.fromkeys(chosen, (chosen, e, is_normal))})
        if not ways[i]:  # not in the list, for example from an essence or a desecration
            explain(i + 1, used | {i}, groups, {**count, k: min(limit[k], count[k] + 1)}, so_far)
    explain(0, frozenset(), frozenset(), {"prefix": 0, "suffix": 0}, {})
    if len(found) >= MAX_WAYS:
        return {}
    key = lambda x: x and (x[0], x[1][0], x[1][2], tuple(x[1][3]))  # noqa: E731
    return {i: found[0][i][:2] for i in range(len(lines)) if found and found[0].get(i) and found[0][i][2] and len({key(f.get(i)) for f in found}) == 1}


def with_tiers(text: str) -> str:
    """The text of an item with names, tiers and ranges of the modifiers, as the game writes them. Nothing is changed where they are not certain."""
    item = poeitem.parse(text)
    if not item or item["rarity"] not in ("Magic", "Rare") or {"Corrupted", "Twice Corrupted", "Mirrored"} & set(item["flags"]) or re.search(r"(?m)^Quality \(", text):
        return text  # a corruption or the quality of jewellery changes values, so they could be in the range of another tier
    page = page_for(item)
    if not page:
        return text
    rows, heads, lines, at, names = text.split("\n"), [], [], [], {}
    head = None
    for n, row in enumerate(rows):
        if m := _HEADER.match(row):
            head = (m[2].lower(), m[1], m[3])
            heads.append(n)
        elif row.startswith(("{", "---")):
            head = None
        elif head and row.strip():
            lines.append((head[0], poeitem.clean(row)))
            at.append((n, head[1]))
            if head[2]:
                names[len(lines) - 1] = head[2]
    usual, d, parts = 1 if item["rarity"] == "Magic" else 3, data()["pages"][page], ("normal", *opened(item))
    limit = {k: max(usual, n) for k, n in most_affixes(item, item["rarity"]).items()}  # “-1 Suffix Modifier allowed” rules nothing out: what is there is there
    known = recognise(page, lines, item.get("ilvl"), limit, {i for i, (_, flags) in enumerate(at) if "Fractured" in flags}, names,
                      {i for i, (_, flags) in enumerate(at) if "Crafted" in flags or "Desecrated" in flags}, parts[1:])
    out, gone = {}, set()
    for i, (chosen, e) in known.items():
        if i != min(chosen) or len({at[c][1] for c in chosen}) > 1:  # “Fractured” belongs to the whole modifier
            continue
        its = next(p for p in parts if e in (d.get(p) or []))
        tiers = sorted({x[2] for x in _index(page)["order"][(e[1], tuple(e[3]), _template(e[4]), its)]}, reverse=True)
        block = [f'{{ {at[i][1]}{lines[i][0].title()} Modifier "{e[0]}" (Tier: {tiers.index(e[2]) + 1}) }}']
        for part, c in zip(e[4].split(" / "), chosen):
            spans = iter(_SPAN.findall(part))

            def shown(m, spans=spans) -> str:
                a, b, _ = next(spans)
                return f"{m[0]}({a}-{b})" if a else m[0]
            block.append(_NUMBER.sub(shown, rows[at[c][0]]))
            gone.add(at[c][0])
        out[at[i][0]] = block
    result, pending = [], None
    for n, row in enumerate(rows):
        if n in heads or row.startswith(("---", "{")):
            pending = row if n in heads else None  # a header is only written if a line of its own is left
            if n not in heads:
                result.append(row)
        elif n in out:
            result += out[n]
        elif n not in gone:
            if pending and row.strip():
                result.append(pending)
                pending = None
            result.append(row)
    return "\n".join(result)


def most_affixes(item: dict, rarity: str) -> dict[str, int]:
    """How many prefixes and suffixes the item can have with this rarity. Some rings and amulets and a rune change it: “+1 Suffix Modifier allowed”."""
    each = {"Magic": 1, "Rare": 2 if item.get("class") == "Jewels" else 3}.get(rarity, 0)
    out = {"prefix": each, "suffix": each}
    for n, kind in re.findall(r"(?m)^([+-]\d+) (Prefix|Suffix) Modifiers? allowed\b", item.get("text") or ""):
        out[kind.lower()] += int(n)
    return {k: min(max(n, 0), 2 * each) for k, n in out.items()}


def without_modifiers(item: dict) -> bool:
    """Whether an Orb of Annulment has taken the last one. Everything that is left is in its header, a rune, an implicit modifier or an enchantment."""
    return all(m["kind"] in ("implicit", "enchant") or all(z.endswith("(enchant)") for z in m["lines"]) for m in item["mods"]) and all(z.endswith(("(implicit)", "(enchant)")) or z.startswith("Quality (") for z in item["other"])


def open_affixes(item: dict) -> dict | None:
    """Open prefixes and suffixes (only for identified magic and rare items). None if it was copied without Alt: then its modifiers have no names, and nobody knows which is which."""
    if item.get("rarity") not in ("Magic", "Rare") or "Unidentified" in item.get("flags", []) or not any(m.get("name") for m in item["mods"]) and not without_modifiers(item):
        return None
    return {k: max(0, most - sum(m["kind"] == k for m in item["mods"])) for k, most in most_affixes(item, item["rarity"]).items()}


def marks_of(item: dict) -> set[str]:
    """Marks of this base that rule out modifiers. A Frigid Wand only gets some for cold spells, an Attuned Wand has no mark and gets them for every kind."""
    if item["class"] not in ("Staves", "Wands"):
        return set()
    header, bases = f"{item.get('name', '')} {item.get('base') or ''}", known_bases()
    name = max((n for n in bases if n in header), key=len, default=None)
    return set.intersection(*(set(b.get("marks") or []) for b in bases[name])) if name else set()


def enrich(item: dict | None) -> dict | None:
    """Adds the classification to every mod (mod["info"]) and the open affixes to the item."""
    if not item or item.get("rarity") not in ("Magic", "Rare"):
        return item
    item["open_affixes"] = open_affixes(item)
    page = page_for(item)
    if page:
        for m in item["mods"]:
            m["info"] = mod_info(item, m, page)
            m["groups"] = groups_of(m, page)
            if m["info"] and (marks := _index(page)["marks"].get((1 if m["kind"] == "prefix" else 2, tuple(m["groups"]), _template(_mod_text(m)), m["info"].get("opened", "normal")))):
                m["marks"] = marks
    return item


def tiers_text(item: dict | None) -> str:
    """Mod tiers for the AI. Empty if there is no data."""
    if not item or not page_for(item):
        return ""
    enrich(item)
    z = []
    for m in item["mods"]:
        i = m.get("info")
        if not i or not i["fits"]:
            continue
        t = f"  {'P' if m['kind'] == 'prefix' else 'S'} {_mod_text(m)}: T{i['tier']}/{i['of']}"
        if i.get("best") == i["tier"]:
            t += ", maximum" + (f" (T{i['tier'] - 1} from item level {i['next_from']})" if i.get("next_from") else "")
        elif i.get("best"):
            t += f", possible up to T{i['best']}: {i['best_text']}"
        z.append(t)
    p = item.get("open_affixes")
    if p:
        z.append(f"  Open: {p['prefix']} prefix, {p['suffix']} suffix")
    return "\n".join([f"Mod tiers (data of the app; T1 = best, T5/9 = tier 5 of 9, maximum = no better tier possible at item level {item.get('ilvl')}):"] + z) if z else ""


def conflicts(item: dict | None) -> list[dict]:
    """Mods where the item text from the game does not match the data."""
    page = page_for(item) if item and item.get("rarity") in ("Magic", "Rare") else None
    if not page:
        return []
    out = []
    for m in item["mods"]:
        if m.get("tier") and not m["flags"]:
            i = mod_info(item, m, page)
            if i is None or not i["fits"]:
                out.append({"page": page, "mod": m["name"], "game": f"T{m['tier']} {_mod_text(m)}",
                            "data": f"T{i['tier']} {i['data']}" if i else "unknown"})
    return out


def sample(items: list[dict], pages: dict | None = None) -> tuple[int, int]:
    """(matching, checked) mods of your own items, optionally against data that has not been adopted yet."""
    if pages is not None:
        old = dict(_CACHE)
        data()
        _CACHE.update(data={"pages": pages}, index={})
    try:
        ok = n = 0
        for it in items:
            page = page_for(it) if it and it.get("rarity") in ("Magic", "Rare") else None
            for m in it["mods"] if page else []:
                if m.get("tier") and not m["flags"] and m["kind"] in ("prefix", "suffix"):
                    i = mod_info(it, m, page)
                    n += 1
                    ok += bool(i and i["fits"])
        return ok, n
    finally:
        if pages is not None:
            _CACHE.clear()
            _CACHE.update(old if "data" in old else {"key": None, "data": None, "index": {}})
            _CACHE["index"] = {}


def _defence(values: dict) -> float:
    return sum(float(m.group()) for k in ("Armour", "Evasion Rating", "Energy Shield") if (m := _NUMBER.search(str(values.get(k, "")))))


def plain_base(name: str) -> str:
    """“Runeforged Grim Gloves” → “Grim Gloves”: the same base, with Runic Ward as well."""
    return re.sub(r"^(?:Runeforged|Runemastered) ", "", name)


def fitting_bases(item: dict, bases: list) -> list:
    """Those of these bases that the item can have, only one if its text decides. A few have the same name, for example the Studded Boots from level 28 and from level 54, and in other
    languages of the game there are more. The level does not decide, a modifier can raise it. The implicit modifier does, then the defence or the damage of the base."""
    has, pattern = poeitem.base_values(item), lambda z: poeitem.mod_template(poeitem.clean(z).split(" — ")[0])[0].casefold()
    own = lambda b, k: [float(x) for x in _NUMBER.findall(str(b[3].get(k, "")))] or [0, 0]  # noqa: E731
    lines = [z for m in item["mods"] if m["kind"] == "implicit" for z in m["lines"]] or [z for z in item["other"] if z.endswith("(implicit)")]
    mine = {pattern(z) for z in lines}
    other = lambda b: len(mine ^ {pattern(re.sub(r"\(([\d.]+)[-–—][\d.]+\)", r"\1", x)) for z in b[4] if not z.startswith("Grants Skill") and "[" not in z for x in z.split(" / ")})  # noqa: E731
    lacks = lambda b: sum(own(b, k)[0] for k in ("Armour", "Evasion Rating", "Energy Shield") if k not in has) if has or "Runic Ward" in dict(item["properties"]) else 0  # noqa: E731
    far = [(other(b), round(sum(abs(x - y) for k in has for x, y in zip(has[k], own(b, k))) + lacks(b), 3)) for b in bases]
    return [b for b, f in zip(bases, far) if f == min(far)]


def base_of(item: dict, bases: list) -> list:
    return fitting_bases(item, bases)[0]


def better_base(item: dict | None, level: int) -> dict | None:
    """Strongest base of the same type (same attributes) for this character level, if it is better than that of the item. Some bases only exist as unique items, they do not count."""
    if not item or item.get("class") not in BASES_COMPARED or item.get("rarity") not in ("Normal", "Magic", "Rare"):
        return None
    entries = (data().get("bases") or {}).get(item["class"].replace(" ", "_")) or []
    header = f"{item.get('name', '')} {item.get('base') or ''}"
    if "Runeforged " in header or "Runemastered " in header:
        return None
    name = max((b[0] for b in entries if b[0] in header), key=len, default=None)
    if not name:
        return None
    same = [b for b in entries if b[0] == name]
    own = base_of(item, same) if len(same) > 1 else same[0]
    kind = lambda b: {k for k in ("Armour", "Evasion Rating", "Energy Shield") if k in b[3]}  # noqa: E731
    known = known_bases()
    rare = lambda b: not all(v.get("unique") for v in known.get(b[0]) or [{}])  # noqa: E731
    best = max((b for b in entries if b[1] <= level and kind(b) == kind(own) and rare(b)), key=lambda b: (_defence(b[3]), b[1]), default=None)
    if not best or _defence(best[3]) <= _defence(own[3]):
        return None
    values = lambda b: [[k, b[3][k]] for k in ("Armour", "Evasion Rating", "Energy Shield") if k in b[3]]  # noqa: E731
    return {"own": own[0], "own_level": own[1], "own_values": values(own), "own_implicit": own[4],
            "best": best[0], "best_level": best[1], "best_values": values(best), "best_implicit": best[4]}


def base_text(b: dict | None) -> str:
    if not b:
        return ""
    z = lambda a: f"{b[a]} (from level {b[a + '_level']}: {', '.join(f'{k} {v}' for k, v in b[a + '_values'])}{'; ' + ', '.join(b[a + '_implicit']) if b[a + '_implicit'] else ''})"  # noqa: E731
    return f"Base: {z('own')}. Strongest base of the same kind for your level: {z('best')}."


# --- Recommended supports --------------------------------------------------------------------------

def supports() -> dict:
    return {n: e for n, e in _read("supports.json", {}).items() if "tiers" in e}  # entries in an older format are loaded again


def supports_missing(names: list[str]) -> list[str]:
    s, now = supports(), datetime.now()
    return [n for n in names if n not in s or not {"weapon", "tags"} <= s[n].keys() or (now - datetime.strptime(s[n]["time"], TIME_FORMAT)).days >= SUPPORTS_DAYS]


_SUPPORTS_LOCK = threading.Lock()  # recorded skills and those of a question can be loaded at the same time


def load_supports(names: list[str], source=None, pause: float = PAUSE_S) -> None:
    """Loads the supports the game recommends for these skills, the weapon they need and their tags. Pages that do not exist are remembered as empty."""
    for n in supports_missing(names)[:15]:
        time.sleep(pause)
        page = urllib.parse.quote(n.replace("'", "").replace(" ", "_"), safe="_")
        try:
            text = (source or fetch)(page)
            tiers, weapon, tags = read_supports(text), read_weapon(text), read_tags(text)
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            tiers, weapon, tags = [], None, ""
        with _SUPPORTS_LOCK:
            known = supports().get(n) or {}  # a page that says nothing any more does not delete what is known
            _write("supports.json", {**supports(), n: {"time": datetime.now().strftime(TIME_FORMAT), "tiers": tiers or known.get("tiers") or [],
                                                       "weapon": known.get("weapon") if weapon is None else weapon, "tags": tags or known.get("tags") or ""}})


def gem_tags(name: str) -> str:
    """The tags of one of your skills, if its page is loaded. An export code does not have them."""
    return (supports().get(name) or {}).get("tags") or ""


# Thai, Japanese and Chinese have no spaces between words, and in Korean the ending of a word follows its name: “火球比閃電箭好嗎？”, “파이어볼은”
_KOREAN = re.compile(r"[\uAC00-\uD7AF]")
_LETTER = re.compile(r"[^\W\u0E00-\u0E7F\u3040-\u30FF\u3400-\u9FFF\uAC00-\uD7AF]")


def _place_of(name: str, text: str) -> int:
    """Where this name stands in the text, which has a space at both ends. Only as a word of its own: “Ice”, but not in “Icecold”. -1 if it does not.
    There are 700 names, so no pattern is built for each of them: that took seconds."""
    at = text.find(name)
    while at >= 0 and (any(same.match(name) and same.match(text[at - 1]) for same in (_LETTER, _KOREAN)) or _LETTER.match(name[-1]) and _LETTER.match(text[at + len(name)])):
        at = text.find(name, at + 1)
    return at


def skills_named(text: str, shown=lambda n: n) -> list[str]:
    """Skill gems whose name is in this text. shown: the name in the language of the game."""
    return named(text, [n for i, n in (_read("names.json", {}).get("gems") or {}).items() if i.startswith("SkillGem")], shown)


def named(text: str, all_: list[str], shown=lambda n: n) -> list[str]:
    """Which of these English names are in the text, in the order they stand there."""
    low, found = f" {text.lower()} ", {}
    names = {(x.lower(), n) for n in all_ for x in (n, shown(n)) if x}
    for x, n in sorted(names, key=lambda y: (-len(y[0]), y)):
        while (at := _place_of(x, low)) >= 0:  # everywhere: “Ice Shot” is not in “Ice Shot of the Tempest” as well
            found[n] = min(at, found.get(n, at))
            low = low[:at] + "\0" * len(x) + low[at + len(x):]
    return sorted(found, key=found.get)


# --- Names for build files ------------------------------------------------------------------------

UNREADABLE = (OSError, ValueError, AttributeError, TypeError, KeyError)  # no connection, or the source has a different structure now


def _enough(new, old) -> None:
    """A list that suddenly is empty or much shorter is an error of the source, not a patch."""
    if not new or len(new) < 0.8 * len(old):
        raise ValueError(f"incomplete: {len(new)} instead of {len(old)} entries")


def names(wanted: list[str], source=None) -> tuple[dict[str, str], set[str]]:
    """Names of the gems, {end of the id: name}, for example {"SupportGemArcaneTempo": "Rapid Casting I"}, and of all item bases. wanted: ids of gems.
    The names cannot be derived from the ids.

    They come from the data of the game that RePoE exports after every patch (the wiki was behind for 21 gems). It is loaded when a gem
    is unknown or after a week, because patches rename gems. Without a connection the stored names stay in use."""
    d = _names(lambda d: {i.rsplit("/", 1)[-1] for i in wanted} - set(d.get("gems") or {}), source)
    return d["gems"], set(d["bases"])


def base_values(wanted: list[str], source=None) -> dict[str, list[dict]]:
    """{name of a base: [{"id", "class", "level", "str", "dex", "int", …}]}, for export codes of Path of Building. Some names belong to several bases.
    Weapons also have “low”, “high” (damage), “crit” (%) and “time” (ms per attack), flasks and charms “life”, “mana”, “duration” (s), “charges” and “use”.
    “more”: the base of this weapon has elemental or chaos damage, and the source does not say how much. “marks”: see read_page(). “unique”: only unique items have it."""
    d = _names(lambda d: "values" not in d or {n for n in wanted if n not in d["values"]}, source)
    if "values" not in d:
        raise RuntimeError("The item bases could not be loaded. Is there a connection to the internet?")
    return d["values"]


_KNOWN: dict = {}


def known_bases() -> dict[str, list[dict]]:
    """The same without loading anything. The file is only read again if it has changed."""
    try:
        st = translation.stat(DIR / "names.json")
    except OSError:
        return {}
    key = (str(DIR), st.st_mtime_ns, st.st_size)
    if _KNOWN.get("now", (None,))[0] != key:
        _KNOWN["now"] = (key, _read("names.json", {}).get("values") or {})
    return _KNOWN["now"][1]


def _names(missing, source=None) -> dict:
    """The content of names.json. missing(content): whether something is not in there that should be."""
    d, now = _read("names.json", {}), datetime.now()
    d = d if d.get("format") in (1, 2, NAMES_FORMAT) else {}  # the first format has no values of the bases, the second one has no marks and does not say which ones are unique
    gems = d.get("gems") or {}
    age = now - datetime.strptime(d["time"], TIME_FORMAT) if d.get("time") else None
    if age is None or age.days >= GEM_NAMES_DAYS or d["format"] != NAMES_FORMAT or age.total_seconds() > 3600 and missing(d):
        try:
            everything = json.loads((source or _base_items)())
            _enough({i for i, x in everything.items() if x.get("name") and GEM_ID.search(i)}, gems)
        except UNREADABLE as e:
            if not gems:
                translation.report(f"The names of the gems could not be loaded: {e}")
                raise RuntimeError(f"The names of the gems could not be loaded: {trouble.text(e, 'GitHub')}") from e
            return d
        everything = {i: {**x, "name": x["name"].removesuffix(": {0}")} for i, x in everything.items() if x.get("name") and not x["name"].startswith("[DNT")}  # “Spectre: {0}”
        items = {i: x for i, x in everything.items() if re.match(r"Metadata/Items/(?:Armours|Weapons|Wands|Staves|Amulets?|Rings?|Belts?|Flasks|Charms|Quivers|Jewels)\b", i)}
        values: dict[str, list[dict]] = {}
        for i, x in items.items():
            values.setdefault(x["name"], []).append(_base_value(i, x))
        for name, found in values.items():  # a few names are also the ones of old items from the first game. The new ones start with “Four”
            values[name] = [b for b in found if b["id"].rsplit("/", 1)[-1].startswith("Four")] or found
        d = {"format": NAMES_FORMAT, "time": now.strftime(TIME_FORMAT), "gems": {i.rsplit("/", 1)[-1]: x["name"] for i, x in everything.items() if GEM_ID.search(i)},
             "bases": sorted({x["name"] for x in items.values()}), "values": values}
        _write("names.json", d)
    return d


def _base_value(id_: str, x: dict) -> dict:
    r, p = x.get("requirements") or {}, x.get("properties") or {}
    out = {"level": r.get("level"), "str": r.get("strength"), "dex": r.get("dexterity"), "int": r.get("intelligence"), "low": p.get("physical_damage_min"), "high": p.get("physical_damage_max"),
           "crit": (p.get("critical_strike_chance") or 0) / 100, "time": p.get("attack_time"), "life": p.get("life_per_use"), "mana": p.get("mana_per_use"),
           "duration": (p.get("duration") or 0) / 10, "charges": p.get("charges_max"), "use": p.get("charges_per_use"),
           "marks": [t for t in x.get("tags") or [] if _MARK.fullmatch(t)], "unique": bool(re.search(r"Unique|Demigod", id_)) or x.get("release_state") == "unique_only",
           "more": bool(p.get("attack_time")) and any(re.search(r"(?:Fire|Cold|Lightning|Chaos)(?:Damage(?!Per)|Convert|To[A-Z])|DamageIs", m) for m in x.get("implicits") or [])}
    return {"id": id_, "class": x.get("item_class") or "", **{k: v for k, v in out.items() if v}}


def areas(load: bool = False, source=None) -> dict[str, str]:
    """{internal name of an area: English name}. The game log has the internal name in every language. Only loaded if asked to."""
    d = _read("areas.json", {})
    age = (datetime.now() - datetime.strptime(d["time"], TIME_FORMAT)).days if d.get("time") else None
    if load and (age is None or age >= GEM_NAMES_DAYS):
        try:
            found = {i: x["name"] for i, x in json.loads((source or _base_items)(AREAS_URL)).items() if x.get("name") and i != "NULL"}
            _enough(found, d.get("areas") or {})
        except UNREADABLE:
            return d.get("areas") or {}
        d = {"time": datetime.now().strftime(TIME_FORMAT), "areas": found}
        _write("areas.json", d)
    return d.get("areas") or {}


def currencies(load: bool = False, source=None) -> dict[str, str]:
    """{short form in the price note of a market offer: English name}, for example {"greater-chaos-orb": "Greater Chaos Orb"}. Only loaded if asked to."""
    try:
        saved = translation.stat(DIR / "currencies.json").st_mtime_ns
    except OSError:
        saved = None
    if _SHORT_FORMS["of"] != (DIR, saved):
        _SHORT_FORMS.update(of=(DIR, saved), now=_read("currencies.json", {}))
    d = _SHORT_FORMS["now"]
    age = (datetime.now() - datetime.strptime(d["time"], TIME_FORMAT)).days if d.get("time") else None
    if load and (age is None or age >= GEM_NAMES_DAYS):
        try:
            items = [json.loads(z) for z in (source or _base_items)(CURRENCIES_URL).splitlines() if b'"tradeTag"' in z]
            found = {x["tradeTag"].lower(): x["refName"] for x in items}
            _enough(found, d.get("names") or {})
        except UNREADABLE:
            return d.get("names") or {}
        d = {"time": datetime.now().strftime(TIME_FORMAT), "names": found}
        _write("currencies.json", d)
    return d.get("names") or {}


_SHORT_FORMS: dict = {"of": None, "now": {}}
poeitem.short_forms = currencies


def monsters(load: bool = False, source=None) -> dict[str, list[float]]:
    """{level: [accuracy, physical damage]} of normal monsters. Only loaded if asked to, and again after a week, because patches change them."""
    d = _read("monsters.json", {})
    age = (datetime.now() - datetime.strptime(d["time"], TIME_FORMAT)).days if d.get("time") else None
    if load and (age is None or age >= GEM_NAMES_DAYS):
        try:
            found = {k: [float(x["accuracy"]), float(x["physical_damage"])] for k, x in json.loads((source or _base_items)(MONSTERS_URL)).items()}
            _enough(found, d.get("levels") or {})
        except UNREADABLE:
            return d.get("levels") or {}
        d = {"time": datetime.now().strftime(TIME_FORMAT), "levels": found}
        _write("monsters.json", d)
    return d.get("levels") or {}


def defence(armour: int | None, evasion: int | None, level: int) -> dict[str, int]:
    """{"armour_pct", "evasion_pct"} as the character panel of the game shows them: against a normal monster of your level. Checked with 14 values of the game
    from level 39 to 44. Empty if the values of the monsters are not there."""
    m = monsters().get(str(level)) if armour is not None and evasion is not None else None
    if not m:
        return {}
    accuracy, damage = m
    return {"armour_pct": min(90, int(100 * armour / (armour + 10 * damage) + .5)), "evasion_pct": min(95, int(95 * evasion / (evasion + 4 * accuracy) + .5))}


def charm_effects(source=None) -> dict[str, list[str]]:
    """{“Antidote Charm”: [“Grants Immunity to Poison”]}. It belongs to the base, and export codes of Path of Building do not say it. Without a connection
    the stored ones stay in use, or the effect is missing as before."""
    d, now = _read("charms.json", {}), datetime.now()
    age = now - datetime.strptime(d["time"], TIME_FORMAT) if d.get("time") else None
    if age is None or age.days >= CHARMS_DAYS:
        try:
            page = (source or fetch)("Charms")
            found = {name: [plain(x) for x in re.findall(r"class=['\"]utilityMod['\"]>(.*?)</div>", rest)]
                     for name, rest in re.findall(r'href="[^"]+_Charm">([^<>]+ Charm)</a>((?:(?!href="[^"]+_Charm">).)*?class="requirements")', page, re.S)}
            found = {n: x for n, x in found.items() if x and all(0 < len(z) < 120 for z in x)}
            _enough(found, d.get("effects") or {})
        except UNREADABLE:
            return d.get("effects") or {}
        d = {"time": now.strftime(TIME_FORMAT), "effects": found}
        _write("charms.json", d)
    return d["effects"]


def _base_items(url: str = GEM_NAMES_URL) -> bytes:
    with network.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        raw = r.read()
        return gzip.decompress(raw) if r.headers.get("Content-Encoding") == "gzip" else raw


# --- Essences and runes --------------------------------------------------------------------------

def bone_kind(class_: str) -> str | None:
    if class_ in ("Amulets", "Rings", "Belts"):
        return "Collarbone"
    if class_ in BASES_COMPARED:
        return "Rib"
    return {"Jewels": "Cranium", "Life Flasks": None, "Mana Flasks": None, "Charms": None}.get(class_, "Jawbone")


def bones_for(item: dict, has: dict) -> list[dict]:
    """The bones in the stash that work on this item: [{"name", "amount"}]. An item can only have one desecrated modifier."""
    kind = bone_kind(item["class"])
    if not kind or item["rarity"] != "Rare" or any("desecrated" in m["flags"] for m in item["mods"]):
        return []
    level = item.get("ilvl") or 0
    return [{"name": n, "amount": has[n]} for n in sorted(has) if n.endswith(" " + kind) and not (n.startswith("Gnawed") and level > GNAWED_UP_TO or n.startswith("Ancient") and level < ANCIENT_FROM)]


def runes_for(page: str) -> dict[str, str]:
    """{rune: what it does on this kind of item}, in the words of the game. poe2db has two entries for the same one if a buckler is a shield as well."""
    found: dict[str, list[str]] = {}
    for n, text in data()["pages"][page]["sockets"]:
        found.setdefault(n, []).extend(text.split(" / "))
    return {n: " / ".join(dict.fromkeys(_in_words(lines))) for n, lines in found.items()}


def _amounts(lines: list[str]) -> dict[str, tuple[float, ...]]:
    """{line without its numbers: the numbers}"""
    return {_template(z): tuple(float(x) for x in re.findall(r"\d+(?:\.\d+)?", z)) for z in lines}


def _together(runes: tuple[dict, ...]) -> dict[str, tuple[float, ...]]:
    """What several runes give: the game adds up equal lines."""
    out: dict[str, tuple[float, ...]] = {}
    for z, new in (x for r in runes for x in r.items()):
        out[z] = tuple(round(a + b, 3) for a, b in zip(out[z], new)) if z in out else new
    return out


def free_sockets(item: dict) -> tuple[int, int]:
    """How many sockets are empty: (at least, at most). The text of an item has the number of all sockets and what its runes give together, but not how many runes there are.
    They have fixed values, so it mostly follows from them: +24% to Lightning Resistance are two, 10% and 14%. But +60 to maximum Life can be one or two."""
    n = item.get("sockets") or 0
    if n < 2 or not item["runes"]:
        return (0, 0) if item["runes"] else (n, n)
    page, there = page_for(item), _amounts(item["runes"])
    known = [_amounts(text.split(" / ")) for text in runes_for(page).values() if not NO_RUNE.match(text)] if page else []
    fits = {str(sorted(r.items())): r for r in known if all(z in there and all(a <= b for a, b in zip(v, there[z])) for z, v in r.items())}.values()
    counts = [k for k in range(1, n + 1) if any(_together(r) == there for r in itertools.combinations_with_replacement(fits, k))]
    if not counts or "effect of Socketed" in item["text"]:  # an unknown rune, or they give more than usual
        return 0, n - 1
    return n - counts[-1], n - counts[0]


_SOUL_CORE, _NO_KIND = re.compile(r"\bSoul Core\b|'s Thesis$"), re.compile(r"\bIdol\b|^Carved |'s Gaze$|^Raven-Touched ")


def socket_kind(name: str) -> str | None:
    """“Runes” or “Soul Cores” in the words of the uniques that only have more effect for one of them. None for idols and everything else."""
    return "Soul Cores" if _SOUL_CORE.search(name) else None if _NO_KIND.search(name) else "Runes"


def goes_in(item: str, name: str) -> bool:
    """False for a soul core and an item with “Only Runes can be Socketed in this item”."""
    only = re.search(r"^Only (Runes|Soul Cores) can be Socketed in this item", item, re.M)
    return not only or socket_kind(name) == only[1]


NO_RUNE = re.compile(r"Upgrades a socketed Rune|When socketed into a Unique ")  # the first one needs a rune in the socket, the other one destroys a unique item


def fitting_runes(item: dict | None, stash: dict) -> list[dict]:
    """The runes in your stash that work in an empty socket of exactly this item: [{"name", "amount", "text"}]"""
    page = page_for(item) if item else None
    if not page or item.get("rarity") not in ("Normal", "Magic", "Rare", "Unique") or {"Mirrored", "Unidentified", "Sanctified"} & set(item.get("flags", [])):
        return []  # corrupted items still take runes. Nobody has said it for mirrored and sanctified ones
    return [{"name": n, "amount": stash[n]["amount"], "text": text} for n, text in runes_for(page).items()
            if (stash.get(n) or {}).get("amount") and not NO_RUNE.match(text) and goes_in(item["text"], n)]


def effect_text(stash: dict, equip: dict) -> str:
    """What the runes and essences in the stash do on the item types you wear (for the AI)."""
    d, lines = data().get("pages") or {}, {}
    for it in equip.values():
        page = page_for(it) if it else None
        if not page:
            continue
        for part, kinds in (("sockets", 0), ("essence", 1), ("perfect", 1)):
            for e in runes_for(page).items() if part == "sockets" else d[page][part]:
                if (stash.get(e[0]) or {}).get("amount"):
                    text = e[-1] + (" (prefix)" if kinds and e[1] == 1 else " (suffix)" if kinds else "")
                    places = lines.setdefault(e[0], {}).setdefault(text, [])
                    if it["class"] not in places:
                        places.append(it["class"])
    if not lines:
        return ""
    return "Essences and runes from the stash, effect on the item types the player wears (data of the app):\n" + "\n".join(
        f"- {n} ({stash[n]['amount']}x): " + "; ".join(f"{', '.join(o)}: {t}" for t, o in w.items()) for n, w in sorted(lines.items()))


# --- Updating -------------------------------------------------------------------------------------

def _key(e: list) -> tuple:
    return e[0], e[1], tuple(e[3]), _template(e[4])


def _no_runes(pages: dict) -> bool:
    """1.12.1 and older read the pages like this since poe2db has changed them: no rune was there any more, for any item type."""
    return bool(pages) and not any(p.get("sockets") for p in pages.values())


def _runes(page: dict) -> dict[str, str]:
    """{name: text}. The order on the page does not matter."""
    out: dict = {}
    for n, t in page.get("sockets") or []:
        out.setdefault(n, set()).add(t)
    return {n: "; ".join(sorted(t)) for n, t in out.items()}


# Modifiers of a corruption have no name in the game, only an internal one, and those of a Bloodvial are only known by whose it is
_NAMED = {"corrupted": "Corrupted", "upgraded": "Orb of Sacrifice", "bloodmark": "Bloodvial of {}"}


def compare_data(old: dict, new: dict) -> list[dict]:
    """Changes between two versions, the same change on several item types is combined."""
    collection: dict = {}
    missing = _no_runes(old)  # otherwise every rune would be new
    for page in sorted(set(old) & set(new)):
        for part in ("normal", "essence", "perfect", "desecrated", "otherworldly", "corrupted", "upgraded", "bloodmark", *OPENED):
            if part not in old[page] or part not in new[page]:  # an older version of the app has not read it yet, so it is not new in the game
                continue
            a, b = {}, {}
            for target, source in ((a, old[page]), (b, new[page])):
                for *e, text in source.get(part, []):
                    e.append(_mod(text))  # data from before still has the internal names
                    target.setdefault(_key(e), []).append((e[4], e[2]))
            for k in sorted(set(a) | set(b)):
                va, vb = sorted(a.get(k, [])), sorted(b.get(k, []))
                if va != vb:
                    z = lambda v: "; ".join(f"{t} (from item level {l})" for t, l in v)  # noqa: E731
                    pages = collection.setdefault((part, _NAMED.get(part, "{}").format(k[0]), z(va), z(vb)), [])
                    if page not in pages:
                        pages.append(page)
        a, b = ({}, {}) if missing else (_runes(old[page]), _runes(new[page]))
        for n in sorted(set(a) | set(b)):
            if a.get(n) != b.get(n):
                collection.setdefault(("sockets", n, a.get(n, ""), b.get(n, "")), []).append(page)
    return [{"part": t, "name": n, "old": a, "new": b, "pages": s,
             "kind": "new" if not a else "removed" if not b else "changed"} for (t, n, a, b), s in collection.items()]


def affected(changes: list[dict], items: list[tuple[str, dict]]) -> list[dict]:
    """Which of your own items (place, item) have a changed mod or a changed rune."""
    out = []
    for place, it in items:
        page = page_for(it) if it else None
        if not page:
            continue
        affixes = {(m["kind"], m.get("name") or "", _template(_mod_text(m))) for m in it["mods"] if m["kind"] in ("prefix", "suffix")}
        lines = [poeitem.clean(z) for z in [*it["other"], *(z for m in it["mods"] if m["kind"] not in ("prefix", "suffix", "implicit") for z in m["lines"])]]

        def has(a: dict) -> bool:
            texts = [re.sub(r" \(from item level \d+\)$", "", z) for z in a["old"].split("; ")]  # many have the same name, so the text decides
            if a["part"] == "normal":  # a wording that is not in the data: the name is enough if only one modifier has it
                own = {t for _, n, t in affixes if n == a["name"]}  # noqa: B023 - only called in this turn of the loop
                same = {(e[1], tuple(e[3])): _template(e[4]) for e in (data().get("pages") or {}).get(page, {}).get("normal") or [] if e[0] == a["name"]}  # noqa: B023 - only called in this turn of the loop
                return bool(own & set(map(_template, texts))) or bool(own) and len(same) < 2 and not own & set(same.values())
            if a["part"] in ("corrupted", "upgraded"):  # only the values say which of the two it is
                return any(all(any(_in_range(part, z) for z in lines) for part in t.split(" / ")) for t in texts)  # noqa: B023 - only called in this turn of the loop
            return any(t in map(_template, texts) and (n == a["name"] or a["part"] == "bloodmark" and kind == "suffix") for kind, n, t in affixes)  # noqa: B023 - only called in this turn of the loop
        for a in changes:
            if page in a["pages"] and a["part"] not in ("essence", "perfect", "sockets") and a["kind"] != "new" and has(a):
                out.append({"place": place, "item": it["name"], "page": page, "mod": a["name"], "old": a["old"], "new": a["new"]})
    return out


def update(patch: str, items: list[dict], progress=lambda i, n: None, source=fetch, pause: float = PAUSE_S) -> dict:
    """Loads all pages, checks them and only then adopts them. Faulty pages keep the old data."""
    if not _LOCK.acquire(blocking=False):
        raise RuntimeError("The game data is already being loaded.")
    try:
        old = data().get("pages") or {}
        pages = page_list(source(INDEX_PAGE))
        if len(pages) < max(40, len(old) * 0.8):
            raise RuntimeError(f"Index incomplete ({len(pages)} pages), old data stays.")
        pages += [p for b in OWN_LISTS if (p := b.replace(" ", "_")) not in pages]  # the index only has the types
        new, errors, bases = {}, {}, dict(data().get("bases") or {})
        same_reader, before_that, shorter = status().get("reader", 1) == READER, status().get("shorter") or {}, {}
        for i, s in enumerate(pages + list(BASE_PAGES), 1):
            progress(i, len(pages) + len(BASE_PAGES))
            time.sleep(pause)
            try:
                text = source(s)
                b = read_bases(text, s)
                if b:
                    bases[s] = b
                if s in BASE_PAGES:
                    if not b:
                        raise ValueError("no bases on the page")
                    continue
                d = read_page(text)
                for part, mods in d.items():  # a whole list is gone or has another name: the page has changed, not the game
                    before = len((old.get(s) or {}).get(part) or [])
                    if before >= 8 and len(mods) < before * 0.7:
                        since = known[1] if (known := before_that.get(f"{s} {part}")) and known[0] == len(mods) else datetime.now().strftime(TIME_FORMAT)
                        shorter[f"{s} {part}"] = [len(mods), since]
                        # Whoever loaded the data while the website had a mistake would keep it for good otherwise
                        trusted = not same_reader or datetime.now() - datetime.strptime(since, TIME_FORMAT) >= timedelta(days=SHORTER_DAYS)
                        if not mods or not trusted:
                            raise ValueError(f"only {len(mods)} instead of {before} mods")
                new[s] = d
            except Exception as e:  # noqa: BLE001 - one broken page must not hold up the others
                errors[s] = (str(e) if type(e) is ValueError else trouble.text(e, "poe2db.tw"))[:160]  # a ValueError is one of ours and says what is wrong with the page
                if s in old:
                    new[s] = old[s]
            if len(errors) > 10:
                raise RuntimeError(f"Too many pages not readable (e.g. {s}: {errors[s]}), old data stays.")
        for s in set(old) - set(new):
            new[s] = old[s]
        ok, n = sample(items, new)
        if n >= 20 and ok / n < 0.8:
            raise RuntimeError(f"New data only matches {ok} of {n} mods on your items, old data stays.")
        changes = compare_data(old, new) if old else []
        if not same_reader:  # the app finds more on the pages than before, so a rune that was not there is not new in the game
            changes = [c for c in changes if (c["part"], c["kind"]) != ("sockets", "new")]
        stamp = datetime.now().strftime(TIME_FORMAT)
        _write("mods.json", {"format": FORMAT, "source": "poe2db.tw", "loaded": stamp, "pages": new, "bases": bases})
        report = {"time": stamp, "patch": patch, "pages": len(new), "errors": errors, "sample": [ok, n], "first_time": not old,
                  "changes": changes[:400], "amount": len(changes)}
        with FILES:
            meta = status()
            reports = meta.get("reports") or []
            if _no_runes(old) and not _no_runes(new):  # they were never gone, so the report about it goes
                for r in reports:
                    kept = [c for c in r.get("changes") or [] if (c["part"], c["kind"]) != ("sockets", "removed")]
                    if len(kept) < len(r.get("changes") or []):
                        r.update(changes=kept, amount=len(kept))
                reports = [r for r in reports if r.get("changes") or r.get("errors") or r.get("first_time")]
            meta["reports"] = ([report] if changes or errors or not old else []) + reports[:9]
            meta.update(format=FORMAT, reader=READER, checked=stamp, pages=len(new), sample=[ok, n], unreadable=errors, conflicts=[], due=False)
            if meta.get("patch") != patch:
                meta.update(patch=patch, patch_since=stamp)
            meta.pop("failed", None)
            meta.pop("shorter", None)
            if left := {k: x for k, x in shorter.items() if k.rsplit(" ", 1)[0] in errors}:
                meta["shorter"] = left
            _write("status.json", meta)
        return report
    except Exception as e:  # the app keeps its data and says so, also after a restart
        with contextlib.suppress(OSError):
            set_status(failed={"time": datetime.now().strftime(TIME_FORMAT), "error": trouble.text(e, "poe2db.tw")[:300]})
        raise
    finally:
        _LOCK.release()


def status() -> dict:
    s = _read("status.json", {})
    return s if s.get("format") == FORMAT else {}


def set_status(**kw) -> None:
    with FILES:
        _write("status.json", {**status(), **kw, "format": FORMAT})


def marks(s: dict) -> list[str]:
    """One mark for everything the player should look at once: conflicts with the game, own items with changed modifiers, fixed lists that no longer match."""
    found = [["conflict", a["page"], a["mod"], a["game"]] for a in s.get("conflicts") or []]
    found += [["affected", a["place"], a["item"], a["mod"], a["new"]] for a in s.get("affected") or []]
    found += [["facts", f["topic"], *f["points"]] for f in s.get("facts") or [] if f["ok"] is False]
    return [hashlib.sha1(json.dumps(x, ensure_ascii=False).encode()).hexdigest()[:12] for x in found]


def look_at(shown: list) -> None:
    """The player has seen these. The marks of things that are gone are forgotten."""
    with FILES:
        s = status()
        known = {x for x in [*shown, *(s.get("seen") or [])] if isinstance(x, str)}
        set_status(seen=[m for m in marks(s) if m in known])


def is_due(patch: str) -> str | None:
    """Reason for a check or None: no data, new patch, conflict with the game or too old.

    After a patch poe2db often needs a few days, so for four days the app looks every day."""
    s = status()
    if not (data().get("pages")) or not s.get("checked"):
        return "no data yet"
    if s.get("reader", 1) < READER:
        return "the app now reads more"
    days = lambda z: (datetime.now() - datetime.strptime(z, TIME_FORMAT)).total_seconds() / 86400  # noqa: E731
    if s.get("patch") != patch:
        return "new patch"
    age = days(s["checked"])
    if age < 1:
        return None
    if s.get("due"):
        return "an item from the game does not match the data"
    if s.get("unreadable"):
        return "some pages could not be read"
    if s.get("patch_since") and days(s["patch_since"]) < 4:
        return "follow-up check after the patch"
    return "weekly check" if age >= 7 else None


def remember_conflict(item: dict) -> list[dict]:
    """When copying: if the game contradicts the data, this is remembered and the next check comes earlier."""
    new = conflicts(item)
    if new:
        with FILES:
            s = status()
            entries = s.get("conflicts") or []
            known = {(a["page"], a["mod"], a["game"]) for a in entries}
            added = [{**a, "item": item["name"], "time": datetime.now().strftime(TIME_FORMAT)} for a in new
                     if (a["page"], a["mod"], a["game"]) not in known]
            if added:
                set_status(conflicts=(added + entries)[:20], due=True)
    return new
