"""Items from a game that is not in English.

Every copied item is turned into its English form before anything else sees it. The comparison, the stored data and the AI only know
English. For the display the same dictionary works in the other direction: the cards show the texts as they are in the game.

The dictionary of a language is loaded once and kept on this PC. There is no request for an item, only a skill gem loads its own page once.
Sources: Exiled Exchange 2 (github.com/Kvan7/Exiled-Exchange-2, MIT licence) for names, modifiers and the fixed words of an item text,
poe2db.tw (CC BY-NC-SA 3.0) for item classes, tags, flasks, charms and gems. Nothing is guessed: what is not in the dictionary stays as
it is and is reported.
"""
from __future__ import annotations

import gzip
import html
import json
import re
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime

import gamedata
import poeitem

EE2_URL = "https://raw.githubusercontent.com/Kvan7/Exiled-Exchange-2/master/renderer/public/data/"
DB_URL = "https://poe2db.tw/"
FORMAT = 1            # raise this when the structure of the stored dictionary changes
RELOAD_DAYS = 7       # patches add items and change texts
RETRY_HOURS = 24      # an unknown line reloads an older dictionary at most this often
PAUSE_S = 0.4
LIST_PAGES = ("Items", "Life_Flasks", "Mana_Flasks", "Charms", "Rings", "Staves", "Body_Armours")

# start: first words of a copied item. code: folder at Exiled Exchange 2, db: folder at poe2db
LANGUAGES = {
    "de": {"name": "Deutsch", "english": "German", "code": "de", "db": "de", "start": "Gegenstandsklasse"},
    "fr": {"name": "Français", "english": "French", "code": "fr", "db": "fr", "start": "Classe d'objet"},
    "es": {"name": "Español", "english": "Spanish", "code": "es", "db": "sp", "start": "Clase de objeto"},
    "pt": {"name": "Português (Brasil)", "english": "Portuguese", "code": "pt", "db": "pt", "start": "Classe do Item"},
    "ru": {"name": "Русский", "english": "Russian", "code": "ru", "db": "ru", "start": "Класс предмета"},
    "th": {"name": "ไทย", "english": "Thai", "code": "th", "db": "th", "start": "ชนิดไอเทม"},
    "ko": {"name": "한국어", "english": "Korean", "code": "ko", "db": "kr", "start": "아이템 종류"},
    "ja": {"name": "日本語", "english": "Japanese", "code": "ja", "db": "jp", "start": "アイテムクラス"},
    "zh": {"name": "繁體中文", "english": "Traditional Chinese", "code": "cmn-Hant", "db": "tw", "start": "物品種類"},
}
CHECKED = {"de"}      # compared with real items that were copied in both languages
UNKNOWN = "(untranslated)"  # stands behind a line that is not in the dictionary
MAGIC_NAMES = 2000    # so many names of magic items are kept for the display

# Kind of an item at Exiled Exchange 2 → item class, for classes that are missing on the list of poe2db
CLASS_OF_KIND = {
    "Active Skill Gem": "Skill Gems", "MetaSkillGem": "Skill Gems", "Support Skill Gem": "Support Gems", "Currency": "Stackable Currency",
    "SoulCore": "Augment", "Omen": "Omen", "Map": "Waystones", "Focus": "Foci", "Staff": "Staves", "Warstaff": "Quarterstaves",
    "Gloves": "Gloves", "Boots": "Boots", "CrestShield": "Crest Shields", "Shield": "Tower Shields", "Body Armour": "Body Armours",
    **{x: x + "s" for x in ("Helmet", "Ring", "Amulet", "Belt", "Wand", "Sceptre", "Bow", "Crossbow", "Spear", "Flail", "Quiver", "Charm",
                            "Jewel", "Talisman", "Buckler", "Targe", "One Hand Mace", "Two Hand Mace")},
}
# Word at Exiled Exchange 2 → what the English item text says in the line above a modifier
KINDS = (("IMPLICIT_MODIFIER", "Implicit Modifier"), ("VAAL_UNIQUE_MODIFIER", "Vaal Unique Modifier"), ("UNIQUE_MODIFIER", "Unique Modifier"),
         ("PREFIX_MODIFIER", "Prefix Modifier"), ("SUFFIX_MODIFIER", "Suffix Modifier"), ("CORRUPTED_MODIFIER", "Corruption Enhancement"),
         ("ENCHANT_MODIFIER", "Enhancement"))
STATES = (("FRACTURED_MODIFIER", "Fractured"), ("DESECRATED_MODIFIER", "Desecrated"), ("CRAFTED_MODIFIER", "Crafted"))
FLAGS = ("CORRUPTED", "MIRRORED", "FRACTURED_ITEM", "SANCTIFIED", "UNMODIFIABLE", "DOUBLE_CORRUPTED", "SECTION_SYNTHESISED")

_LOCK = threading.Lock()
_CACHE: dict[str, "Dictionary"] = {}
_NUM = r"\d+(?:[.,]\d+)*"
_RANGE = rf"\([+-]?{_NUM}-[+-]?{_NUM}\)"
# A value of a line: “28(26-30)”, “+12”, “(26-30)” or the # of a pattern
_VALUE = re.compile(rf"[+-]?(?:{_NUM}(?:{_RANGE})?|{_RANGE}|#)")
_SUFFIX = re.compile(r"((?:\s*\((?:rune|augmented|unmet|enchant|implicit|crafted|fractured|desecrated|corrupted)\))+)\s*$")
_COLON = re.compile(r"\s*[:：]\s*")


# --- Small helpers -------------------------------------------------------------------------------

def squeeze(text: str) -> str:
    """One line with normal spaces and normal dashes between numbers."""
    text = re.sub(r"(?<=\d)[–—](?=[+-]?\d)", "-", text or "")
    return re.sub(r"\s+", " ", text).strip()  # \s includes the protected spaces of the game


def squeeze_lines(text: str) -> str:
    return "\n".join(squeeze(z) for z in text.split("\n"))


def _key(text: str) -> str:
    """Pattern of a line: every value becomes #. Capital letters do not matter."""
    return _VALUE.sub("#", squeeze_lines(text)).casefold()


def _similar(a: str, b: str) -> bool:
    """The same words, at most with another ending: “Sekunde” and “Sekunden”."""
    a, b = a.split(), b.split()
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if x != y and (min(len(x), len(y)) < 4 or abs(len(x) - len(y)) > 2 or x[:-2] != y[:len(x) - 2] and y[:-2] != x[:len(y) - 2]):
            return False
    return True


def _number(text: str) -> str:
    """“3,50” → “3.50”. Three digits after a comma are thousands and stay as they are."""
    return re.sub(r"(?<=\d),(?=\d{1,2}(?!\d))", ".", text)


def _signed(sign: str, value: str) -> str:
    return value if not sign or value[:1] in "+-" else sign + value


def code_of(text: str | None) -> str | None:
    """Language of a copied item: “en”, another code, or None if it is no item text."""
    first = squeeze((text or "").lstrip("\ufeff \r\n").split("\n", 1)[0])
    label = _COLON.split(first, maxsplit=1)
    if len(label) < 2:
        return None
    if label[0] == "Item Class":
        return "en"
    word = label[0].replace("’", "'").casefold()
    return next((c for c, l in LANGUAGES.items() if l["start"].casefold() == word), None)


def is_unknown_language(text: str | None) -> bool:
    """It looks like a copied item, but the app does not know the language: “word: value” twice, then the dividing line."""
    lines = [squeeze(z) for z in (text or "").strip().replace("\r", "").split("\n")]
    return poeitem.SEP in lines[2:8] and all(len(_COLON.split(z, maxsplit=1)) == 2 for z in lines[:2]) and code_of(text) is None


# --- Reading the sources -------------------------------------------------------------------------

def _fetch(url: str) -> str:
    with urllib.request.urlopen(urllib.request.Request(url, headers=gamedata.UA), timeout=45) as r:
        raw = r.read()
        return (gzip.decompress(raw) if r.headers.get("Content-Encoding") == "gzip" else raw).decode("utf-8", "replace")


def read_words(script: str) -> dict:
    """The fixed words of an item text: {"RARITY": "Seltenheit: ", …}. The file is only read, never executed."""
    words = {m[1]: m[2].replace("\\'", "'") for m in re.finditer(r"^\s*([A-Z_0-9]+): '((?:[^'\\]|\\.)*)'", script, re.M)}
    rules = {m[1]: m[2] for m in re.finditer(r"^\s*([A-Z_0-9]+): /(.*)/[a-z]*,", script, re.M)}
    if m := re.search(r"\\\(([^()\\]*?)\s*\(\?<tier>", rules.get("MODIFIER_LINE", "")):
        words["TIER"] = m[1].strip()
    line = rules.get("REQUIRES_LINE", "")
    if m := re.search(r"\(\?:([^\[(]+)\[\^", line):
        words["LEVEL"] = m[1].strip()
    for a in ("str", "dex", "int"):
        if m := re.search(rf"\(\?<{a}>\\d\+\)\[\^\\d,\]\*\(([^()]*)\)", line):
            words[a.upper()] = [x.strip() for x in m[1].split("|") if x.strip()]
    if m := re.match(r"\^([^(\\$]+)", rules.get("UNIDENTIFIED", "")):
        words["UNIDENTIFIED"] = m[1].strip()
    words.update({k: rules[k] for k in ("ITEM_SUPERIOR", "ITEM_EXCEPTIONAL") if k in rules})  # “^(.*) \(hochwertig\)$”
    missing = [k for k in ("ITEM_CLASS", "RARITY", "ITEM_LEVEL", "REQUIRES", "SOCKETS", "QUALITY", "PREFIX_MODIFIER", "SUFFIX_MODIFIER",
                           "TIER", "LEVEL", "STR", "DEX", "INT") if not words.get(k)]
    if missing:
        raise ValueError(f"fixed words are missing: {', '.join(missing)}")
    return words


def _json_lines(raw: str) -> list[dict]:
    return [json.loads(z) for z in raw.split("\n") if z.strip()]


def read_stats(local: str, english: str) -> list:
    """Pairs [text in the game, English text], both with # for the values."""
    def entries(raw: str) -> dict:
        out: dict[str, list] = {}
        for x in _json_lines(raw):
            for y in [x, *(x.get("stats") or [])]:
                if y.get("ref"):
                    out.setdefault(y["ref"], []).extend(y.get("matchers") or [])
        return out

    kind = lambda m: (bool(m.get("negate")), m.get("value"))  # noqa: E731 - “reduced” instead of “increased”, or a text for one value
    en, pairs = entries(english), []
    for ref, matchers in entries(local).items():
        theirs = en.get(ref) or []
        # Some texts are only there as “reduced” although they say “increased”. Then the mark is wrong, not the text
        if theirs and all(m.get("negate") for m in matchers) and not all(m.get("negate") for m in theirs):
            matchers = [{**m, "negate": False} for m in matchers]
        texts = {kind(m): m for m in reversed(theirs)}
        if any(m["string"] == ref for m in theirs):  # English has two wordings, this language one
            texts[False, None] = {"string": ref}
        for m in matchers:
            mine, same = ([x for x in side if kind(x) == kind(m)] for side in (matchers, theirs))
            target = (same[mine.index(m)] if len(mine) == len(same) else texts.get(kind(m))) or \
                ({"string": ref} if kind(m) == (False, None) else texts.get((kind(m)[0], None)) if "#" in m["string"] else None)
            if not target:
                continue
            pairs.append([squeeze_lines(m["string"]), squeeze_lines(target["string"])])
            if m.get("advanced") and target.get("advanced"):
                pairs.append([squeeze_lines(m["advanced"]), squeeze_lines(target["advanced"])])
        # “1 metre”: English has its own text for one, this language has not
        for k, m in texts.items():
            if k[1] in (10, 100, 1) and "#" in m["string"] and k not in {kind(x) for x in matchers} and (x := next((x for x in matchers if kind(x) == (k[0], None)), None)):
                pairs.append([squeeze_lines(x["string"]), squeeze_lines(m["string"]), "one"])
    return pairs


def read_names(local: str) -> list:
    """[[name in the game, English name, kind, category or base of the unique], …]."""
    return [[squeeze(x["name"]), x["refName"], x.get("namespace") or "ITEM",
             (x.get("unique") or {}).get("base") or (x.get("craftable") or {}).get("category") or ""]
            for x in _json_lines(local) if x.get("name") and x.get("refName")]


def _plain(part: str) -> str:
    return squeeze(html.unescape(re.sub(r"<[^>]+>", "", part)))


def _text_lines(part: str) -> list[str]:
    return [z for z in map(_plain, re.sub(r"<br\s*/?>|</(?:div|li|p)>", "\n", part).split("\n")) if z]


def read_cards(page: str) -> dict[str, list[str]]:
    """Item lists of poe2db: {page of the item: [name, line, line, …]}. The pages of all languages have the same structure."""
    out: dict[str, list[str]] = {}
    for m in re.finditer(r'<a class="whiteitem[^"]*"[^>]*href="(?:/\w+/)?([^"#]+)"[^>]*>([^<]+)</a>(.*?)(?=<a class="whiteitem|class="tab-pane|</body|$)', page, re.S):
        out.setdefault(m[1], [_plain(m[2]), *_text_lines(m[3])])
    return out


def read_links(page: str) -> dict[str, str]:
    links = {a: _plain(b) for a, b in re.findall(r'href="(?:/\w+/)?([A-Z]\w+)"[^>]*>((?:(?!</a>).)*)</a>', page, re.S)}
    return {a: b for a, b in links.items() if b}


def read_tags(page: str) -> dict[str, str]:
    return {a: _plain(b) for a, b in re.findall(r'data-tag=\\?"(\w+)\\?"[^>]*>([^<]+)<', page)}


def gem_box(page: str) -> list[str]:
    """The lines of a skill gem on its page."""
    i = page.find('class="newItemPopup')
    if i < 0:
        return []
    part = page[page.index(">", i) + 1:]
    stop = re.search(r'Show hidden stats|<table|class="(?:card|tab-pane|page-header)', part)
    return _text_lines(part[:stop.start()] if stop else part[:9000])


def _values(text: str) -> list[str]:
    return [_number(x) for x in _VALUE.findall(text)]


def mod_pairs(local: str, english: str) -> list:
    """Modifiers of a page of poe2db in two languages. All languages have the same entries in the same place."""
    def entries(page: str) -> dict:
        m = re.search(r"new ModsView\((\{.*?\})\);", page, re.S)
        return {k: v for k, v in json.loads(m[1]).items() if isinstance(v, list)} if m else {}

    ours, theirs, out = entries(local), entries(english), {}
    for k, v in theirs.items():
        mine = ours.get(k) or []
        if len(mine) != len(v):
            continue
        for a, b in zip(mine, v):
            if isinstance(b, dict) and b.get("str") and a.get("str"):
                out.update({tuple(x): 1 for x in _pair(_text_lines(a["str"]), _text_lines(b["str"]))})
    return [list(x) for x in out]


def _pair(local: list[str], english: list[str]) -> list:
    """Puts the lines of the same card in two languages next to each other. Lines whose values differ do not belong together."""
    if len(local) != len(english):
        return []
    return [[a, b] for a, b in zip(local, english) if a != b and sorted(_values(a)) == sorted(_values(b))]


# --- Loading -------------------------------------------------------------------------------------

def build(code: str, source=_fetch, pause: float = PAUSE_S) -> dict:
    """Loads everything for one language and puts the dictionary together."""
    lang = LANGUAGES[code]
    ours = EE2_URL + lang["code"] + "/"
    d = {"format": FORMAT, "code": code, "loaded": datetime.now().strftime(gamedata.TIME_FORMAT),
         "words": read_words(source(ours + "client_strings.js")), "words_en": read_words(source(EE2_URL + "en/client_strings.js")),
         "names": read_names(source(ours + "items.ndjson")), "stats": read_stats(source(ours + "stats.ndjson"), source(EE2_URL + "en/stats.ndjson")),
         "classes": {}, "tags": {}, "lines": [], "mods": [], "pages": [], "gems": {}, "magic": {}}
    if len(d["names"]) < 2000 or len(d["stats"]) < 2000:
        raise ValueError(f"incomplete: {len(d['names'])} names, {len(d['stats'])} modifiers")
    seen = set()
    for page in LIST_PAGES:
        time.sleep(pause)
        local, english = source(f"{DB_URL}{lang['db']}/{page}"), source(f"{DB_URL}us/{page}")
        if page == "Items":
            a, b = read_links(local), read_links(english)
            d["classes"] = {a[k]: b[k] for k in b if k in a and k == b[k].replace(" ", "_")}
            continue
        a, b = read_tags(local), read_tags(english)
        d["tags"].update({a[k]: b[k] for k in a if k in b})
        d["mods"] += [x for x in mod_pairs(local, english) if x not in d["mods"]]
        d["pages"].append(page)
        a, b = read_cards(local), read_cards(english)
        for k in b:
            for pair in _pair((a.get(k) or [])[1:], b[k][1:]):
                if tuple(pair) not in seen:
                    seen.add(tuple(pair))
                    d["lines"].append(pair)
    if len(d["classes"]) < 20 or not d["lines"]:
        raise ValueError(f"only {len(d['classes'])} item classes and {len(d['lines'])} lines")
    return d


def _file(code: str) -> str:
    return f"language-{code}.json"


def stored(code: str | None) -> "Dictionary | None":
    """The dictionary if it is on this PC already. Never loads anything."""
    if code not in LANGUAGES:
        return None
    if code not in _CACHE:
        d = gamedata._read(_file(code), {})
        if d.get("format") != FORMAT:
            return None
        _CACHE[code] = Dictionary(d)
    return _CACHE[code]


def load(code: str, wanted: bool = False, source=_fetch, pause: float = PAUSE_S) -> "Dictionary":
    """The dictionary of a language. It is loaded when it is missing or old (wanted: a line was unknown, so an older one is renewed
    earlier). Without a connection the stored one stays in use."""
    with _LOCK:
        entry = stored(code)
        hours = (datetime.now() - datetime.strptime(entry.data["loaded"], gamedata.TIME_FORMAT)).total_seconds() / 3600 if entry else None
        if hours is None or hours >= (RETRY_HOURS if wanted else RELOAD_DAYS * 24):
            try:
                fresh = build(code, source, pause)
            except (OSError, ValueError, KeyError) as e:
                if not entry:
                    raise RuntimeError(f"Texts of the game ({LANGUAGES[code]['name']}) not loaded: {e}") from e
                return entry
            fresh["magic"] = entry.data.get("magic", {}) if entry else {}
            gamedata._write(_file(code), fresh)
            entry = _CACHE[code] = Dictionary(fresh)
        return entry


def more_mods(d: "Dictionary", page: str | None, source=_fetch) -> bool:
    """A modifier is unknown: loads the modifiers of this type of item once. True if there is something new."""
    if not page or page in d.data.setdefault("pages", []):
        return False
    try:
        pairs = mod_pairs(source(f"{DB_URL}{LANGUAGES[d.code]['db']}/{page}"), source(f"{DB_URL}us/{page}"))
    except (OSError, ValueError):
        return False  # tried again with the next item
    with _LOCK:
        d.data["pages"].append(page)
        d.data["mods"] += [x for x in pairs if x not in d.data["mods"]]
        d.learn()
        gamedata._write(_file(d.code), d.data)
    return bool(pairs)


def gem_lines(d: "Dictionary", name: str, source=_fetch) -> list:
    """Pairs of lines of a skill gem. Their texts are only on the page of the gem, which is loaded once."""
    gems = d.data.setdefault("gems", {})
    if name in gems:
        return gems[name]
    page = urllib.parse.quote(name.replace("'", "").replace(" ", "_"), safe="_")
    try:
        local, english = (gem_box(source(f"{DB_URL}{c}/{page}")) for c in (LANGUAGES[d.code]["db"], "us"))
    except OSError:
        return []  # tried again with the next copy
    local = [z for z in local if z != name]  # the other languages show the English name as well
    gems[name] = [[a, b] for a, b in zip(local, english) if a != b] if len(local) == len(english) else []
    with _LOCK:
        gamedata._write(_file(d.code), d.data)
    return gems[name]


# --- Translating ---------------------------------------------------------------------------------

class Patterns:
    """Lines with values in one direction: “#% zu Feuerwiderstand” → “#% to Fire Resistance”, the values move to their place."""

    def __init__(self, pairs: list = (), samples: list = (), cards: list = ()):
        self.by_key: dict[str, list] = {}
        self.loose: set[str] = set()  # poe2db always writes the singular: “4 Sekunde”
        for source, target, *only in pairs:
            self._add(source, target, None, bool(only))
        # Real lines with numbers show the order of the values: “150 Leben über 4 Sekunden” ↔ “4초 동안 150 생명력 회복”
        for i, (source, target) in enumerate([*samples, *cards]):
            a, b = _values(source), _values(target)
            distinct = len(set(a)) == len(a) and sorted(a) == sorted(b)
            if distinct or a == b and _key(source) not in self.by_key:
                if i >= len(samples):
                    self.loose.add(_key(source))
                self._add(_VALUE.sub("#", source), _VALUE.sub("#", target), [a.index(x) for x in b] if distinct else None, False, distinct)

    def _add(self, source: str, target: str, order: list | None, one: bool = False, first: bool = False) -> None:
        entries = self.by_key.setdefault(_key(source), [])
        e = (source, target, order, one)
        if e not in entries:
            entries.insert(0, e) if first or one else entries.append(e)

    def options(self, line: str) -> list[str]:
        """All translations of a line. Usually one, several if the game uses the same words for different things."""
        line = squeeze_lines(line)
        values, out, key = _VALUE.findall(line), [], _key(line)
        if key not in self.by_key and "#" in key:
            key = next((k for k in self.loose if _similar(key, k)), key)
        for source, target, order, one in self.by_key.get(key, ()):
            places = _VALUE.findall(source)
            # the numbers of the pattern itself (“pro 25 Stärke”) have to be the same
            if len(places) != len(values) or any("#" not in p and _number(p) != _number(v) for p, v in zip(places, values)):
                continue
            mine = [_number(v) for p, v in zip(places, values) if "#" in p]
            if one and mine[0].lstrip("+-").split("(")[0] != "1" or target.count("#") > len(mine):
                continue
            rest = iter([mine[i] for i in order] if order else mine)
            text = re.sub(r"([+-]?)#", lambda m: _signed(m[1], next(rest)), target)
            if key in self.loose:
                text = re.sub(r"(?<![\d.])((?!1 )[\d.]+) (Second|Charge)\b", r"\1 \2s", text)
            if text not in out:
                out.append(text)
        return out


class Dictionary:
    def __init__(self, data: dict):
        self.data, self.code = data, data["code"]
        w, e = self.words, self.words_en = data["words"], data["words_en"]
        self.learn()
        self.names: dict[str, list] = {}
        self.local_names: dict[str, list] = {}
        for local, english, kind, more in data["names"]:
            for n in {local.casefold(), english.casefold()}:  # the game can show the names of items and skills in English
                self.names.setdefault(n, []).append((english, kind, more))
            self.local_names.setdefault(english, []).append((local, kind))
        self.bases = sorted({n for x in data["names"] if x[2] == "ITEM" for n in x[:2]}, key=len, reverse=True)
        self.classes = {k.casefold(): v for k, v in data["classes"].items()}
        self.local_classes = {v: k for k, v in data["classes"].items()}
        self.tags = {squeeze(w[k]).casefold(): squeeze(e[k]) for k in w if k.endswith("_TAG") and e.get(k)}
        self.tags.update({k.casefold(): v for k, v in data["tags"].items()})
        self.flags = {squeeze(w[k]).casefold(): squeeze(e[k]) for k in FLAGS if w.get(k) and e.get(k)}
        self.local_flags = {squeeze(e[k]): squeeze(w[k]) for k in (*FLAGS, "UNIDENTIFIED") if w.get(k) and e.get(k)}
        # “Ausweichwert: ” → “Evasion Rating: ”
        self.labels: dict[str, str] = {}
        self.local_labels: dict[str, str] = {}
        fixed = [(w[k], e[k]) for k in w if k in e and isinstance(w[k], str) and w[k].rstrip().endswith((":", "：")) and e[k].rstrip().endswith(":")]
        more = [(a[:x.end()], b[:y.end()]) for a, b in data["lines"] if (x := re.match(r"[^:：\d]+[:：]", a)) and (y := re.match(r"[^:\d]+:", b))]
        for local, english in fixed + more:
            self.labels.setdefault(squeeze(local).rstrip(":： ").casefold(), squeeze(english).rstrip(": "))
            self.local_labels.setdefault(squeeze(english).rstrip(": "), squeeze(local))

    def learn(self) -> None:
        d = self.data
        self.seen: dict[str, str] = {}
        self.heard: list[list[str]] = []
        self.to_english = Patterns(d["stats"], d["mods"], d["lines"])
        self.to_local = Patterns(*([[b, a] for a, b, *only in d[k]] for k in ("stats", "mods", "lines")))

    # --- names ---

    def name(self, text: str, kinds: tuple = ("ITEM",), more: str = "", level: int | None = None) -> str | None:
        """English name. If the game uses one name for several things, the base of the unique or the required level decides."""
        hits = [x for x in self.names.get(squeeze(text).casefold(), ()) if x[1] in kinds]
        found = list(dict.fromkeys(x[0] for x in hits if more and x[2] == more)) or list(dict.fromkeys(x[0] for x in hits))
        if len(found) > 1 and level is not None:
            levels = {b[0]: b[1] for rows in (gamedata.data().get("bases") or {}).values() for b in rows}
            found = [n for n in found if levels.get(n) == level] or found
        return found[0] if found else None

    def without_quality(self, text: str) -> tuple[str, str]:
        """“Druidischer Stab (hochwertig)” → (“Druidischer Stab”, “Superior ”)."""
        for k, word in (("ITEM_SUPERIOR", "Superior "), ("ITEM_EXCEPTIONAL", "Exceptional ")):
            try:
                m = re.match(self.words.get(k) or r"(?!)", text)
            except re.error:
                continue
            if m and m.groups():
                return next(g for g in m.groups() if g), word
        return text, ""

    def base_in(self, text: str) -> str | None:
        """The base inside the name of a magic item: “Summender Smaragd der Geschwindigkeit” → “Smaragd”."""
        low = squeeze(text).casefold()
        return next((b for b in self.bases if b.casefold() in low), None)

    # --- game → English ---

    def line(self, text: str, extra: Patterns | None = None) -> list[str]:
        """English forms of a modifier or property line, [] if it is unknown."""
        text = squeeze_lines(text)
        end = _SUFFIX.search(text)
        suffix, core = (" " + end[1].strip(), text[:end.start()]) if end else ("", text)
        tail, mark = "", squeeze(self.words.get("UNSCALABLE_VALUE") or "")
        if mark and core.endswith(mark):
            core, tail = core[: -len(mark)].rstrip(), self.words_en["UNSCALABLE_VALUE"]
        inner = core.replace(" (augmented)", "")  # also in the middle: “Hält 3,50 (augmented) Sekunden an”
        out = (extra.options(inner) if extra else []) or self.to_english.options(inner)
        if out and not extra and _key(inner) not in self.to_english.by_key:  # “4 Sekunden”, the list only has “4 Sekunde”
            self.heard.append([_number(inner), out[0]])
        if not out and (n := self.name(inner, ("ITEM", "GEM", "UNIQUE"))):
            out = [n]
        return [_mark(core, x) + tail + suffix for x in out]

    def requirements(self, text: str) -> str | None:
        """“Stufe 17, 31 Ges , 23 Int (unmet)” → “Level 17, 31 Dex, 23 Int (unmet)”."""
        out = []
        for part in re.split(r"[,、，]", text):
            m = re.search(r"\d+", part)
            if not m:
                return None
            mark = "".join(f" ({x})" for x in re.findall(r"\((augmented|unmet)\)", part))
            word = squeeze(re.sub(r"\((?:augmented|unmet)\)", "", part).replace(m[0], " ", 1)).strip(":： ").casefold()
            if word == self.words["LEVEL"].casefold():
                out.append(f"Level {m[0]}{mark}")
            elif a := next((a for a in ("Str", "Dex", "Int") if word in (x.casefold() for x in self.words[a.upper()])), None):
                out.append(f"{m[0]}{mark} {a}")
            else:
                return None
        return ", ".join(out)

    def header(self, text: str) -> str | None:
        """“{ Brüchig Präfix-Modifikator "Quälender" (Level: 4) — Physisch }” → the same in English. The name stays for now."""
        head, _, tags = squeeze(text).strip("{} ").partition("—")
        name = re.search(r"[\"“«„]\s*(.*?)\s*[\"”»“]", head)
        rest = head[:name.start()] + " " + head[name.end():] if name else head
        word = lambda k: re.sub(r"[:：«»]", "", self.words.get(k) or "").strip().casefold()  # noqa: E731
        there = lambda k: bool(word(k)) and word(k) in rest.casefold()  # noqa: E731
        kind = next((e for k, e in KINDS if there(k)), None)
        if not kind:
            return None
        tier = re.search(rf"[(（]\s*{re.escape(self.words['TIER'])}\s*(\d+)\s*[)）]", rest)
        known = [t for t in (self.tags.get(squeeze(x).casefold()) for x in re.split(r"[,、，]", tags)) if t]
        return ("{ " + " ".join([e for k, e in STATES if there(k)] + [kind]) + (f' "{name[1]}"' if name else "")
                + (f" (Tier: {tier[1]})" if tier else "") + (" — " + ", ".join(known) if known else "") + " }")

    # --- English → game, only for the display ---

    def local(self, text: str) -> str:
        """A line of an English item as the player sees it in the game. Unknown lines stay English."""
        text = squeeze_lines(text)
        end = _SUFFIX.search(text)
        suffix, core = (" " + end[1].strip(), text[:end.start()]) if end else ("", text)
        tail, mark = "", squeeze(self.words_en.get("UNSCALABLE_VALUE") or "")
        if mark and core.endswith(mark):
            core, tail = core[: -len(mark)].rstrip(), self.words.get("UNSCALABLE_VALUE") or ""
        found = self.to_local.options(core.replace(" (augmented)", ""))
        return _mark(core, found[0]) + tail + suffix if found else text

    def local_name(self, name: str, kinds: tuple = ("ITEM", "UNIQUE", "GEM")) -> str | None:
        return next((n for n, k in self.local_names.get(name, ()) if k in kinds), None)

    def shown(self, text: str) -> str:
        """Any text of an item, a gem or the stash as the player knows it: names, classes, properties, modifiers. Otherwise unchanged."""
        if text not in self.seen:
            if len(self.seen) > 20_000:
                self.seen.clear()
            self.seen[text] = self._shown(text)
        return self.seen[text]

    def _shown(self, text: str) -> str:
        fixed = self.data.get("magic", {}).get(text) or self.local_name(text) or self.local_classes.get(text) or self.local_flags.get(text)
        if fixed:
            return fixed
        if text in self.local_labels:
            return re.sub(r"\s*[:：]$", "", self.local_labels[text])
        if text.startswith("Superior ") and (n := self.local_name(text[9:])):
            return n
        if m := re.match(r"(?:Level (\d+) )?([A-Z][\w'’ -]+)$", text):  # a skill of an item is only known together with “Grants Skill: Level 7”
            whole = f"Grants Skill: Level {m[1] or 1} {m[2]}"
            if (z := self.local(whole)) != whole:
                z = _COLON.split(z, maxsplit=1)[-1]
                return z if m[1] else squeeze(re.sub(rf"{re.escape(self.words['LEVEL'])} ?1(?!\d)|1 ?{re.escape(self.words['LEVEL'])}", "", z, flags=re.I))
            if m[1] and (n := self.local_name(m[2], ("GEM",))):
                return f"{self.words['LEVEL']} {m[1]} {n}"
        return self.local(text) if _VALUE.search(text) or " " in text else text


def _mark(original: str, text: str) -> str:
    """Puts “(augmented)” behind the same values as in the original."""
    for m in re.finditer(rf"({_NUM}) \(augmented\)", original):
        n = _number(m[1])
        text = re.sub(rf"(?<![\d.]){re.escape(n)}(?![\d.]| \(aug)", n + " (augmented)", text, count=1)
    return text


# --- Whole items ---------------------------------------------------------------------------------

def english(text: str, d: Dictionary, gem_page=gem_lines) -> dict:
    """The English form of a copied item: {"text", "name", "unknown": [lines that are not in the dictionary]}."""
    w, e, unknown, sections = d.words, d.words_en, [], [[]]
    for z in text.lstrip("\ufeff").replace("\r\n", "\n").strip().split("\n"):
        if z.strip() == poeitem.SEP:
            sections.append([])
        elif z.strip():
            sections[-1].append(squeeze(z))

    def after(z: str, k: str) -> str | None:
        """Text behind a fixed beginning, None if the line begins differently."""
        plain = lambda t: re.sub(r"\s+(?=[:：])", "", t.replace("’", "'")).casefold()  # noqa: E731
        begin = plain(squeeze(w.get(k) or "\0"))
        if not plain(z).startswith(begin):
            return None
        return _COLON.split(z, maxsplit=1)[1].strip() if begin.endswith((":", "：")) else z[len(begin):].strip()

    # What is it? The same name can stand for several bases, then the required level decides
    class_local, rarity, names = after(sections[0][0], "ITEM_CLASS") or "", "", []
    for z in sections[0][1:]:
        v = after(z, "RARITY")
        if v is None:
            names.append(z)
            continue
        rarity = next((e[k] for k in w if k.startswith("RARITY_") and squeeze(w[k]).casefold() == v.casefold() and k in e), "")
        if not rarity:
            unknown.append(z)
    needs = next((v for s in sections[1:] for z in s if (v := after(z, "REQUIRES")) is not None), "")
    level = int(m[1]) if (m := re.search(r"Level (\d+)", d.requirements(needs) or "")) else 1
    gem, stack = rarity == "Gem", any(after(z, "STACK_SIZE") is not None for s in sections[1:] for z in s)

    base, base_local, title = None, "", []
    if names:
        base_local, quality = d.without_quality(names[-1])
        base = d.name(base_local, ("GEM",) if gem else ("ITEM",), level=level)
        if not base and rarity == "Magic" and (inside := d.base_in(base_local)):
            base_local, base = inside, d.name(inside, level=level)
        if not base:
            unknown.append(names[-1])
        title = [quality + base if base else names[-1]]
        if len(names) > 1:  # the invented name of a rare item means nothing, it stays as it is in the game
            unique = rarity == "Unique" and d.name(names[0], ("UNIQUE",), more=base or "")
            title.insert(0, unique or names[0])
            if rarity == "Unique" and not unique:
                unknown.append(names[0])
    kind = next((x[2] for x in d.names.get(base_local.casefold(), ()) if x[0] == base and x[1] != "UNIQUE"), "")
    class_ = d.classes.get(class_local.casefold()) or CLASS_OF_KIND.get(kind)
    if not class_:
        unknown.append(sections[0][0])

    out = [[f"Item Class: {class_ or class_local}"] + ([f"Rarity: {rarity}"] if rarity else []) + title]
    lines = gem_page(d, base) if gem and base and gem_page else []
    extra = Patterns(samples=lines) if lines else None
    for s in sections[1:]:
        done, i, in_mod = [], 0, False
        while i < len(s):
            z = s[i]
            if z.startswith("{"):
                in_mod, h = True, d.header(z)
                done.append(h or z)
                unknown += [] if h else [z]
                i += 1
                continue
            fixed = None if in_mod else _fixed(d, z, after)
            if fixed is not None:
                done.append(fixed)
                i += 1
                continue
            # a modifier can have several lines that only make sense together
            for n in range(min(6, len(s) - i), 0, -1):
                found = None if any(x.startswith("{") for x in s[i + 1:i + n]) else d.line("\n".join(s[i:i + n]), extra)
                if found:
                    done += found[0].split("\n")
                    i += n
                    break
            else:
                i += 1
                if in_mod and z.startswith("("):  # explanation of a word in brackets
                    continue
                if gem and (label := _gem_label(z, lines)):
                    done.append(label)
                    continue
                # Descriptions and stories do not matter for equipment. Modifiers, properties and values do
                if in_mod or _SUFFIX.search(z) or not stack and (re.match(r"[^:：]{2,40}[:：]\s*\S", z) or _VALUE.search(z)):
                    unknown.append(z)
                    done.append(f"{z} {UNKNOWN}")
                elif gem or stack:
                    done.append(z)
        if done:
            out.append(done)
    result = _affix_names("\n--------\n".join("\n".join(s) for s in out), rarity, base)
    return {"text": result, "name": (poeitem.parse(result) or {}).get("name") or "?", "unknown": list(dict.fromkeys(unknown))}


def read(text: str, code: str, source=_fetch) -> dict:
    """A copied item → its English form, as english(). Loads what is still missing: the dictionary and the modifiers of this type of item."""
    d = load(code, source=source)
    pages = lambda d, name: gem_lines(d, name, source)  # noqa: E731
    found = english(text, d, pages)
    item = poeitem.parse(found["text"])
    # The wording of the modifier lists comes first. The other source has a few mistakes
    if more_mods(d, item and gamedata.page_for(item), source):
        found = english(text, d, pages)
    if found["unknown"]:
        newer = load(code, wanted=True, source=source)
        if newer is not d:
            return read(text, code, source)
    if d.heard:  # the game writes a line a little differently than the list: remembered, the display then uses its wording
        with _LOCK:
            d.data["lines"] = d.heard + d.data["lines"]
            d.learn()
            gamedata._write(_file(code), d.data)
    item = poeitem.parse(found["text"]) or {}
    local = next((squeeze(z) for z in text.replace("\r\n", "\n").strip().split("\n")[2:3]), "")
    if item.get("rarity") == "Magic" and local and d.data.setdefault("magic", {}).get(item["name"]) != local:
        with _LOCK:  # the name of a magic item is put together in the game, so it is remembered for the display
            d.data["magic"] = dict(list({**d.data["magic"], item["name"]: local}.items())[-MAGIC_NAMES:])
            d.seen.clear()
            gamedata._write(_file(code), d.data)
    return found


def texts_for(data, d: Dictionary) -> dict[str, str]:
    """{English text: text in the game} for everything in an answer to the interface that has another form in the game."""
    w = d.words
    out = {a: squeeze(w[k]).rstrip(":： ") for a, k in (("Requires", "REQUIRES"), ("Item Level", "ITEM_LEVEL"), ("Sockets", "SOCKETS"), ("Quality", "QUALITY"),
                                                        ("Stack Size", "STACK_SIZE"), ("Grants Skill", "GRANTS_SKILL"), ("Level", "LEVEL")) if w.get(k)}
    out.update({a: w[a.upper()][-1] for a in ("Str", "Dex", "Int")})

    def walk(x) -> None:
        if isinstance(x, str):
            if 2 < len(x) < 400 and x not in out and (z := d.shown(x)) != x:
                out[x] = z
        elif isinstance(x, dict):
            for k, v in x.items():
                if k not in ("text", "ai", "history"):
                    walk(v)
                if isinstance(k, str) and k[:1].isupper():  # {"Regal Orb": 12}
                    walk(k)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v)

    walk(data)
    return out


_CAPITALS = re.compile(r"[A-Z][\w'’-]*(?:\s+(?:(?:of|the|and|to|in|for|with)\s+)*[A-Z][\w'’-]*)*")


def names_in(text: str, d: Dictionary, single: set[str] | None = None) -> dict[str, str]:
    """{English name: name in the game} for the names of gems, currency and items in a text of the AI.

    single: only these names of one word count, because “Blink” or “Sacrifice” can also be normal words of an English sentence.
    None: the text is in another language, then every skill and unique of one word counts."""
    out: dict[str, str] = {}
    for part in {m[0] for m in _CAPITALS.finditer(text.replace("’", "'"))}:
        words, i = part.split(" ") if "\n" not in part else part.split(), 0
        while i < len(words):
            for n in range(min(8, len(words) - i), 0, -1):
                name = " ".join(words[i:i + n])
                if n == 1 and single is not None and name not in single:
                    continue
                local = d.data.get("magic", {}).get(name) or d.local_name(name, ("ITEM", "UNIQUE", "GEM") if n > 1 else ("UNIQUE", "GEM"))
                if not local and (first := d.local_name(name + " I", ("GEM",))):  # “Rapid Casting” for all its tiers
                    local = first.removesuffix(" I")
                if local:
                    if local != name:
                        out[name] = local
                    i += n - 1
                    break
            i += 1
    return out


# What players look for at vendors and in the stash, for search strings in the language of the game
_SEARCHED = ("#% to Fire Resistance", "#% to Cold Resistance", "#% to Lightning Resistance", "#% to Chaos Resistance", "#% to all Elemental Resistances",
             "# to maximum Life", "# to maximum Mana", "# to maximum Energy Shield", "# to Spirit", "# to Strength", "# to Dexterity", "# to Intelligence",
             "#% increased Movement Speed", "#% increased Attack Speed", "#% increased Cast Speed", "#% increased Physical Damage", "#% increased Spell Damage",
             "#% increased Energy Shield", "#% increased Evasion Rating", "#% increased Armour", "#% increased Rarity of Items found",
             "# to Level of all Spell Skills", "# to Level of all Minion Skills", "# to Level of all Melee Skills", "# to Level of all Projectile Skills",
             "Adds # to # Physical Damage", "Adds # to # Fire Damage", "Adds # to # Cold Damage", "Adds # to # Lightning Damage",
             "# Life Regeneration per second", "#% increased Mana Regeneration Rate", "#% to Critical Hit Chance")


def _matching(d: Dictionary, wish: str, amount: int = 100) -> list[tuple[str, str]]:
    """Modifiers that share words with a wish, in English or in the language of the game. Rare words count more than common ones."""
    words = {w.casefold()[:7] for w in re.findall(r"[^\W\d_]{4,}", wish)}
    pairs = {(x[1], x[0]): f"{x[0]} {x[1]}".casefold() for x in d.data["stats"] if "\n" not in x[0] and len(x[0]) < 120}
    amounts = {w: sum(w in t for t in pairs.values()) for w in words}
    points = {p: sum(1 / amounts[w] ** 0.5 for w in words if w in t) for p, t in pairs.items()}
    return [p for p in sorted(points, key=lambda p: (-points[p], len(p[0]))) if points[p]][:amount]


def glossary(d: Dictionary, wish: str = "") -> str:
    """The texts of the game in its own language, as a list for the AI: the usual ones and those that fit the wish."""
    w, e = d.words, d.words_en
    rows = [(e[k], w[k]) for k in ("ITEM_CLASS", "RARITY", "ITEM_LEVEL", "REQUIRES", "SOCKETS", "QUALITY") if w.get(k) and e.get(k)]
    rows += [(f"{e['RARITY']}{e[k]}", f"{w['RARITY']}{w[k]}") for k in ("RARITY_NORMAL", "RARITY_MAGIC", "RARITY_RARE", "RARITY_UNIQUE") if w.get(k) and e.get(k)]
    rows += [(f"Item Class: {a}", f"{w['ITEM_CLASS']}{b}") for a, b in d.local_classes.items()]
    rows += [(x, y) for x in _SEARCHED if (y := next((z for s, t, o, one in d.to_local.by_key.get(_key(x), ()) if (z := t)), None))]
    rows += _matching(d, wish)
    return "\n".join(dict.fromkeys(f"- {a.strip()} = {b.strip()}" for a, b in rows))


# --- Messages of the game log ----------------------------------------------------------------------

_SYSTEM_LEVEL = re.compile(r"^: (\S+?) ?[(（][^()（）]+[)）]\D*?(\d+)\D*$")


def log_message(message: str, names: list[str]) -> tuple[str, str, int] | None:
    """(“level” or “death”, name, level) from a system message in any language, for one of these characters.

    The game writes exactly two messages that begin with the own name. One has the class in brackets and the new level, the other, about
    a death, has no number. Chat never begins with “: ”."""
    if not message.startswith(": "):
        return None
    if (m := _SYSTEM_LEVEL.match(message)) and m[1] in names:
        return "level", m[1], int(m[2])
    for name in sorted(names, key=len, reverse=True):
        rest = message[2 + len(name):]
        if message[2:].startswith(name) and rest and not re.match(r"[A-Za-z0-9_]", rest) and not re.search(r"[\d:(（]", rest):
            return "death", name, 0
    return None


def code_of_config(text: str) -> str | None:
    """Language of the game from its settings file, None if it is not one the app knows."""
    m = re.search(r"^\[LANGUAGE\][^\[]*?^language=([\w-]+)", text.replace("\r", ""), re.M | re.S)
    code = (m[1] if m else "").lower()
    return "en" if code == "en" else next((c for c in LANGUAGES if code and (code == c or code.split("-")[0] == c)), None)


def _fixed(d: Dictionary, z: str, after) -> str | None:
    """Lines with a fixed beginning: requirements, sockets, quality, skills, properties, states."""
    w = d.words
    if (v := after(z, "REQUIRES")) is not None:
        r = d.requirements(v)
        return f"Requires: {r}" if r else None
    if (v := after(z, "GRANTS_SKILL")) is not None:
        level = re.search(rf"{re.escape(w['LEVEL'])}\s*(\d+)", v, re.I)
        n = d.name(v.replace(level[0], "") if level else v, ("GEM",))
        return f"Grants Skill: {f'Level {level[1]} ' if level else ''}{n}" if n else None
    if (v := after(z, "PRICE_NOTE")) is not None:
        return f"Note: {v}"
    if after(z, "UNIDENTIFIED") is not None:
        return "Unidentified"
    if z.casefold() in d.flags:
        return d.flags[z.casefold()]
    label, *value = _COLON.split(z, maxsplit=1)
    name = value and d.labels.get(label.casefold())
    if not name:
        return None
    if name == "Stack Size":  # “1.234/5.000”
        return f"{name}: " + re.sub(r"(?<=\d)[.\s](?=\d{3}\b)", ",", value[0])
    # A value is a number, a range or the sockets. Other words, for example “32 Mana”, are no fixed text
    words = squeeze(re.sub(r"\([^)]*\)|[\d.,%+\-/\s]|\b[A-Z]\b|\bs\b", "", value[0]))
    return None if words else f"{name}: {_number(value[0])}"


def _gem_label(z: str, lines: list) -> str | None:
    """“Zauberzeit: 0.90s”: the page of the gem has the same property with another unit (“0.90 sec”)."""
    label, *value = _COLON.split(z, maxsplit=1)
    m = re.match(rf"({_NUM})\s*[^\W\d]{{0,5}}\.?$", value[0]) if value else None
    english = m and next((b.split(":", 1)[0] for a, b in lines if ":" in b and _COLON.split(a, maxsplit=1)[0].casefold() == label.casefold()), None)
    return f"{english}: {_number(m[1])}s" if english else None


def _affix_names(text: str, rarity: str, base: str | None) -> str:
    """The names of the modifiers come from the game data on this PC: the same text with the same range of values."""
    item = poeitem.parse(text)
    page = item and gamedata.page_for(item)
    if not page:
        return text
    mods = [m for m in item["mods"] if m["kind"] in ("prefix", "suffix") and m["name"]]
    names = {m["kind"]: n for m in mods if (n := gamedata.affix_name(item, m, page))}
    for m in mods:
        if n := gamedata.affix_name(item, m, page):
            text = text.replace(f'"{m["name"]}"', f'"{n}"', 1)
    if rarity == "Magic" and base and len(names) == len(mods) > 0:  # the name of a magic item consists of them
        text = text.replace(f"\n{item['name']}\n", "\n" + " ".join(x for x in (names.get("prefix"), base, names.get("suffix")) if x) + "\n", 1)
    return text
