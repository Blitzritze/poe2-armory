"""Items from a game that is not in English.

Every copied item is turned into its English form before anything else sees it. The comparison, the stored data and the AI only know
English. For the display the same dictionary works in the other direction: the cards show the texts as they are in the game.

The dictionary of a language is loaded once and kept on this PC. The first item of a type and every skill gem load their own page once, after
that there are no requests.
Sources: Exiled Exchange 2 (github.com/Kvan7/Exiled-Exchange-2, MIT licence) for names, modifiers and the fixed words of an item text,
poe2db.tw (CC BY-NC-SA 3.0) for item classes, tags, flasks, charms, gems and the passive tree. Nothing is guessed: what is not in the dictionary stays as
it is and is reported.
"""
from __future__ import annotations

import contextlib
import difflib
import functools
import gzip
import html
import json
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import gamedata
import network
import poeitem
import translation
import trouble

EE2_URL = "https://raw.githubusercontent.com/Kvan7/Exiled-Exchange-2/master/renderer/public/data/"
DB_URL = "https://poe2db.tw/"
TREE_FORMAT = 1       # the same for the texts of the passive tree
PAUSE_S = 0.4         # between two pages in the background
REWARD_PAGE = "Book_of_Specialisation"  # what most quests give
PLACE_PAGES = ("Quest", "Act_1", "Act_2", "Act_3", "Act_4", "Act_5", "Act_6", "Interlude", REWARD_PAGE)
ITEM_PAGES = ("Stackable_Currency", "Augment", "Vault_Keys", "Unique_item", "Skill_Gems")  # they have some names that are missing in the list of Exiled Exchange 2
FORMAT = 2            # raise this when the structure of the stored dictionary changes
RELOAD_DAYS = 7       # patches add items and change texts
RETRY_HOURS = 24      # an unknown line reloads an older dictionary at most this often

# start: first words of a copied item. code: folder at Exiled Exchange 2, db: folder at poe2db, tree: its name in the files of the tree if that is another one
LANGUAGES = {
    "de": {"name": "Deutsch", "english": "German", "code": "de", "db": "de", "start": "Gegenstandsklasse"},
    "fr": {"name": "Français", "english": "French", "code": "fr", "db": "fr", "start": "Classe d'objet"},
    "es": {"name": "Español", "english": "Spanish", "code": "es", "db": "es", "tree": "sp", "start": "Clase de objeto"},
    "pt": {"name": "Português (Brasil)", "english": "Portuguese", "code": "pt", "db": "br", "tree": "pt", "start": "Classe do Item"},
    "ru": {"name": "Русский", "english": "Russian", "code": "ru", "db": "ru", "start": "Класс предмета"},
    "th": {"name": "ไทย", "english": "Thai", "code": "th", "db": "th", "start": "ชนิดไอเทม"},
    "ko": {"name": "한국어", "english": "Korean", "code": "ko", "db": "kr", "start": "아이템 종류"},
    "ja": {"name": "日本語", "english": "Japanese", "code": "ja", "db": "jp", "start": "アイテムクラス"},
    "zh": {"name": "繁體中文", "english": "Traditional Chinese", "code": "cmn-Hant", "db": "tw", "start": "物品種類"},
}
CHECKED = {"de", "fr", "es"}  # the same real items were copied in several languages and gave the same English text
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

_LOCK, _TREE_LOCK, _TREE_LOADING = threading.Lock(), threading.Lock(), threading.Lock()
_READING = threading.RLock()  # the page asks for several things at once: the first one reads the file, the others wait
_CACHE: dict[str, "Dictionary"] = {}
_NUM = r"\d+(?:[.,]\d+)*"
_RANGE = rf"\([+-]?{_NUM}-[+-]?{_NUM}\)"
# A value of a line: “28(26-30)”, “+12”, “(26-30)” or the # of a pattern
_VALUE = re.compile(rf"[+-]?(?:{_NUM}(?:{_RANGE})?|{_RANGE}|#)")
_SUFFIX = re.compile(r"((?:\s*\((?:rune|augmented|unmet|enchant|implicit|crafted|fractured|desecrated|corrupted)\))+)\s*$")
_DIRECTION = re.compile(r"%? (?:increased|reduced|more|less)\b")  # behind a value
# French and Russian add where English says “increased”: “+14% au Bonus de Dégâts critiques”, “+14% к бонусу критического урона”. The list of the trade site has no signs
_ADDITION = re.compile(r"%? (?:aux?|à la|à l'|ко?)(?!\w)")
# Sentences with lines of an item in them: of the comparison, and what Path of Building 2 does not have or count
_COMPARED = [re.compile(x) for x in (r"(?:New|Lost|Drawback|Drawback no longer applies): (.+)$", r"New effect: (.+) · so far: (.+)$", r"Effect: (.+) → (.+)$",
                                     r"Trigger: (.+) \(so far: (.+)\)$", r"Different charm: (.+) → (.+) \(different", r"[^:]+: Path of Building 2 does not have “(.+)”\.$",
                                     r"Lines of your (?:gear|passives) that Path of Building 2 does not count: (.+)$", r"Path of Building 2 does not know these gems, they are not counted: (.+)\.$",
                                     r"Behind a point of one weapon set your tree has other points, which the game does not allow: (.+)\. Please correct your tree\.$")]
_COLON = re.compile(r"\s*[:：]\s*")
_TAGS = re.compile(r"\s*[,、，]\s*")


# --- Small helpers -------------------------------------------------------------------------------

_MARKUP = re.compile(r"<\w+(?::[\w.]+)?>\{([^{}]*)\}")


def squeeze(text: str) -> str:
    """One line with normal spaces and normal dashes between numbers."""
    text = re.sub(r"(?<=\d)[–—](?=[+-]?\d)", "-", text or "")
    return re.sub(r"\s+", " ", text).strip()  # \s includes the protected spaces of the game


def squeeze_lines(text: str) -> str:
    return "\n".join(squeeze(z) for z in text.replace("\\'", "'").split("\n"))


def _key(text: str) -> str:
    """Pattern of a line: every value becomes #. Capital letters do not matter."""
    return _VALUE.sub("#", squeeze_lines(text)).casefold()


def _bare(text: str) -> str:
    """Without accents and capital letters: the game writes “Résistance”, the list “Resistance”."""
    return re.sub(r"[\u0300-\u036f]", "", unicodedata.normalize("NFD", squeeze(text))).casefold()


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


def _own_signs(pattern: str, values: list[str]) -> list[bool | None]:
    """For every value: does the pattern write the same sign in front of it? None if the pattern has no sign there."""
    return [None if p[0] not in "+-" or v[0] not in "+-" else p[0] == v[0] for p, v in zip(_VALUE.findall(pattern), values)]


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

def no_page(site: str) -> str:
    return f"{site} did not answer with its own page. Do you still have to sign in to the Wi-Fi?"


def _fetch(url: str) -> str:
    with network.urlopen(urllib.request.Request(url, headers=gamedata.UA), timeout=20) as r:
        raw = r.read()
        text = (gzip.decompress(raw) if r.headers.get("Content-Encoding") == "gzip" else raw).decode("utf-8", "replace")
    if url.startswith(DB_URL) and not url.endswith(".json") and "poe2db.tw" not in text:
        raise trouble.Said(no_page("poe2db.tw"))  # for example the login page of a Wi-Fi. It must not count as loaded
    return text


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


# What the game writes before the name of a base, and the pattern for it in each language
_BEFORE_A_BASE = {"Superior ": "ITEM_SUPERIOR", "Exceptional ": "ITEM_EXCEPTIONAL"}
# First words of bases in French, Spanish and Portuguese: one thing although it ends with an s, and male in French although it ends with an e
_ONE_WITH_S = {"brise-mailles", "carquois", "focus", "harnois", "kopis", "kriss", "pardessus", "pavois", "perce-plaques", "kris", "rompemallas", "cutlass", "cópis", "fura-malhas"}
_MALE_WITH_E = {"casque", "charme", "cimeterre", "diadème", "heaume", "masque", "piège", "sabre", "sceptre", "visage", "brise-mailles", "perce-plaques"}


def without_markup(text: str) -> str:
    """“<size:37>{Lightning Arrow}” → “Lightning Arrow”. The Thai texts of the game still have some of these marks."""
    return _MARKUP.sub(r"\1", text)


def _json_lines(raw: str) -> list[dict]:
    return [json.loads(z) for z in without_markup(raw).split("\n") if z.strip()]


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
    return squeeze(without_markup(html.unescape(re.sub(r"<[^>]+>", "", without_markup(part)))))


def _text_lines(part: str) -> list[str]:
    return [z for z in map(_plain, re.sub(r"<br\s*/?>|</(?:div|li|p)>", "\n", part).split("\n")) if z]


def read_cards(page: str) -> dict[str, list[str]]:
    """Item lists of poe2db: {page of the item: [name, line, line, …]}. The pages of all languages have the same structure."""
    out: dict[str, list[str]] = {}
    for m in re.finditer(r'<a class="whiteitem[^"]*"[^>]*href="(?:/\w+/)?([^"#]+)"[^>]*>([^<]+)</a>(.*?)(?=<a class="whiteitem|class="tab-pane|</body|$)', page, re.S):
        out.setdefault(m[1], [_plain(m[2]), *_text_lines(m[3])])
    return out


def read_items(page: str) -> dict[str, tuple[str, str, str]]:
    """Items and skills on a list of poe2db: {page of the item: (name, kind, category or base of the unique)} in the words of Exiled Exchange 2."""
    out = {}
    for address, name, base in re.findall(r'<a class="UniqueItem"[^>]*?href="(?:/\w+/)?([^"#?/]+)"[^>]*><span class="uniqueName">([^<]+)</span>\s*<span class="uniqueTypeLine">([^<]+)</span>', page):
        out.setdefault(address, (_plain(name), "UNIQUE", _plain(base)))
    for kind, more, address, text in re.findall(r'<a class="(whiteitem|item_currency|gemitem)(?: (\w+))?[^"]*"[^>]*?href="(?:/\w+/)?([^"#?/]+)"[^>]*>((?:(?!</a>).)*)</a>', page, re.S):
        if (name := _plain(text)) and not name.startswith("[DNT]"):  # “do not translate”, not in the game
            out.setdefault(address, (name, *{"gemitem": ("GEM", ""), "item_currency": ("ITEM", "Currency")}.get(kind, ("ITEM", more))))
    return out


def read_links(page: str) -> dict[str, str]:
    links = {a: _plain(b) for a, b in re.findall(r'href="(?:/\w+/)?([A-Z]\w+)"[^>]*>((?:(?!</a>).)*)</a>', page, re.S)}
    return {a: b for a, b in links.items() if b}


def read_places(local: str, english: str) -> dict[str, str]:
    """Areas, quests and bosses of a page of poe2db: {English name: name in the game}. The same thing has the same address in every language."""
    def links(page: str) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for address, text in re.findall(r'href="(?:/\w+/)?([A-Z][^"#?/]+)"[^>]*>((?:(?!</a>).)*)</a>', page, re.S):
            if text := _plain(text):
                out.setdefault(address, []).append(text)
        return out

    ours, theirs, out = links(local), links(english), {}
    for address, names in theirs.items():
        # some links of the page are English in every language, for example in the menu
        name = next((z for z in ours.get(address, ()) if z not in names), None)
        for n in names if name else ():
            out.setdefault(n, name)
    return out


def read_marks(local: str, english: str) -> dict[str, str]:
    """What the pages of the acts mark on the map of an area: {English name: name in the game}. These names have no address. The pictures in front of them are the same in every language."""
    def marks(page: str) -> dict[str, list[tuple[str, str]]]:
        out: dict[str, list[tuple[str, str]]] = {}
        for row in re.findall(r"<tr>(.*?)</tr>", page, re.S):
            if area := re.search(r'class="WorldAreas"[^>]*href="(?:/\w+/)?([^"#?/]+)"', row):
                out.setdefault(area[1], []).extend((a, _plain(b)) for a, b in re.findall(r'<img src="[^"]*/WorldMap/([^"]+)"[^>]*>((?:(?!</span>|<img).)*)</span>', row, re.S))
        return out

    ours, out = marks(local), {}
    for area, theirs in marks(english).items():
        mine = ours.get(area, [])
        if [a for a, _ in mine] == [a for a, _ in theirs]:
            out |= {n: x for (_, n), (_, x) in zip(theirs, mine) if n and x and n != x}
    return out


def read_tags(page: str) -> dict[str, str]:
    return {a: _plain(b) for a, b in re.findall(r'data-tag=\\?"(\w+)\\?"[^>]*>([^<]+)<', page)}


GEM_READER = 1  # higher as soon as the pages of the skill gems are read differently
_INTERNAL = re.compile(r" \[[-\d.,]+\]$")  # “is area damage [1]” is only on the page, not in the game


def gem_blocks(page: str) -> list[list[tuple[bool, list[str]]]]:
    """A skill gem on its page, in the sections between the dividing lines: [[(whether it is the name of a part of the skill, its lines)]]. Several lines are one text that is too long."""
    i = page.find('class="newItemPopup')
    if i < 0:
        return []
    part = page[page.index(">", i) + 1:]
    stop = re.search(r'Show hidden stats|<table|class="(?:card|tab-pane|page-header)', part)
    return [[("gemTabs" in x, lines) for x in re.split(r"</(?:div|li|p)>", z) if (lines := _text_lines(x))]
            for z in re.split(r'<div class="separator">', part[:stop.start()] if stop else part[:9000])]


def gem_box(page: str) -> list[list[str]]:
    """Only the lines."""
    return [[z for _, lines in section for z in lines] for section in gem_blocks(page)]


def _values(text: str) -> list[str]:
    return [_number(x) for x in _VALUE.findall(text)]


def _unsigned(text: str) -> list[str]:
    """The values without their sign: some texts have “+12%” in one language and “12%” in another."""
    return [x.lstrip("+-") for x in _values(text)]


def _mod_entries(page: str) -> dict:
    """The modifiers of a page of poe2db in their groups."""
    m = re.search(r"new ModsView\((\{.*?\})\);", page, re.S)
    if found := {k: v for k, v in json.loads(m[1]).items() if isinstance(v, list)} if m else {}:
        return found
    # The page of the waystones has tables instead, in the same order in every language. Without them only the list of the trade site was known, and that one can write a modifier in another way
    parts = re.split(r'<div[^>]*\bid="([^"]*)"', page)
    tables = [t for name, t in zip(parts[1::2], parts[2::2]) if name.endswith("Mods")]
    return {str(i): [{"str": z} for z in re.findall(r"<td[^>]*>((?:(?!<td).)*)</td>\s*</tr>", t, re.S)] for i, t in enumerate(tables)}  # the last column


def mod_names(local: str, english: str) -> dict[str, str]:
    """{“of the Fox”: “des Fuchses”}. All languages have the same entries in the same place."""
    ours, theirs = _mod_entries(local), _mod_entries(english)
    plain = lambda x: squeeze(gamedata.plain(str(x.get("Name") or ""))).removeprefix("- ")  # noqa: E731 - Korean has a dash before a suffix
    pairs = [(plain(b), plain(a)) for k, v in theirs.items() if len(ours.get(k) or []) == len(v) for a, b in zip(ours[k], v) if isinstance(a, dict) and isinstance(b, dict)]
    return {b: a for b, a in pairs if a and b}


def mod_pairs(local: str, english: str) -> list:
    """Modifiers of a page of poe2db in two languages. All languages have the same entries in the same place.

    A line of a longer modifier is marked with “part”: it can be a modifier of its own in this language and needs another English text then."""
    ours, theirs, out = _mod_entries(local), _mod_entries(english), {}
    for k, v in theirs.items():
        mine = ours.get(k) or []
        if len(mine) != len(v):
            continue
        for a, b in zip(mine, v):
            if isinstance(b, dict) and b.get("str") and a.get("str"):
                x, y = _text_lines(a["str"]), _text_lines(b["str"])
                out.update({(*z, *["part"] * (len(y) > 1)): 1 for z in _pair(x, y)})
    return [list(x) for x in out]


def _pair(local: list[str], english: list[str]) -> list:
    """Puts the lines of the same text in two languages next to each other.

    Some pages have the lines in another order. As soon as the values of one line differ, only lines count whose values are there once."""
    if len(local) != len(english):
        return []
    a, b = ([tuple(sorted(_values(z))) for z in side] for side in (local, english))
    if a == b or len(local) == 1 and _unsigned(local[0]) == _unsigned(english[0]):
        pairs = zip(local, english)
    else:
        pairs = [(x, english[b.index(v)]) for x, v in zip(local, a) if v and a.count(v) == b.count(v) == 1]
    return [[x, y] for x, y in pairs if x != y]


def _section(local: list[tuple], english: list[tuple]) -> list:
    """Pairs of lines for a section of a skill gem, see gem_blocks(). Its page can have another number in one language, a sign less or a line more, and then the rest is still clear.

    First come the texts that can only belong together: the names of the parts, what has the same values and is there once on both sides, and what the pages have in English in every
    language. Between two of them everything belongs together if it is as much, or if something is the only one of its kind there. What could belong to two texts is left out."""
    a, b = [["name" if name else tuple(tuple(sorted(_unsigned(z))) for z in lines) for name, lines in side] for side in (local, english)]
    sure = {(a.index(v), b.index(v)) for v in set(a) if v != "name" and any(v) and a.count(v) == b.count(v) == 1}
    texts = [[("", "name") if name else tuple(lines) for name, lines in side] for side in (local, english)]
    for text in set(texts[0]) & set(texts[1]):
        if texts[0].count(text) == texts[1].count(text):
            sure |= set(zip(*([i for i, z in enumerate(side) if z == text] for side in texts)))
    sure = sorted(sure)
    if len({i for i, _ in sure}) == len({j for _, j in sure}) == len(sure) and [j for _, j in sure] == sorted(j for _, j in sure):  # otherwise the page has another order
        for (i, j), (k, l) in zip([(-1, -1), *sure], [*sure, (len(a), len(b))]):
            x, y = range(i + 1, k), range(j + 1, l)
            other = [n for n, m in zip(x, y) if a[n] != b[m]]
            if len(x) == len(y) and len(other) < 2:
                sure += [(n, m) for n, m in zip(x, y) if n not in other]
            else:
                sure += [(n, m) for n in x for m in y if a[n] == b[m] and [a[z] for z in x].count(a[n]) == [b[z] for z in y].count(b[m]) == 1]
    minus = lambda z: any(x.startswith("-") for x in _values(z))  # noqa: E731
    return [[x, y] for i, j in sorted(sure) for x, y in zip(local[i][1], english[j][1])
            if x != y and minus(x) >= minus(y) and not _INTERNAL.search(y)]  # “-0.6 metres” is a mistake of the page


# --- Loading -------------------------------------------------------------------------------------

def _together(source, urls: list[str]) -> list[str]:
    with ThreadPoolExecutor(len(urls)) as pool:
        return list(pool.map(source, urls))


def _both(d: dict, page: str, source) -> list[str]:
    """A page of poe2db in the language of the game and in English."""
    return _together(source, [f"{DB_URL}{LANGUAGES[d['code']]['db']}/{page}", f"{DB_URL}us/{page}"])


def build(code: str, source=_fetch) -> dict:
    """Loads what every item needs and puts the dictionary together. The rest comes with the first item of a type (load_type)."""
    ours, theirs = EE2_URL + LANGUAGES[code]["code"] + "/", EE2_URL + "en/"
    d = {"format": FORMAT, "code": code, "loaded": datetime.now().strftime(gamedata.TIME_FORMAT)}
    a, b, names, stats, stats_en = _together(source, [ours + "client_strings.js", theirs + "client_strings.js", ours + "items.ndjson",
                                                      ours + "stats.ndjson", theirs + "stats.ndjson"])
    d.update(words=read_words(a), words_en=read_words(b), names=read_names(names), stats=read_stats(stats, stats_en),
             tags={}, lines=[], mods=[], pages=[], skills={}, gems={}, gem_reader=GEM_READER, magic={})
    d["sizes"] = [len(_json_lines(x)) for x in (names, stats, stats_en)]  # an empty English list would go unnoticed, the pairs are then made of the other language alone
    if min(len(d["names"]), len(d["stats"]), *d["sizes"]) < 2000 or d["sizes"][2] < .8 * d["sizes"][1]:
        raise ValueError(f"incomplete: {len(d['names'])} names, {d['sizes'][1]} modifiers, {d['sizes'][2]} in English")
    a, b = map(read_links, _both(d, "Items", source))
    d["classes"] = {a[k]: b[k] for k in b if k in a and k == b[k].replace(" ", "_")}
    if len(d["classes"]) < 20:
        raise ValueError(f"only {len(d['classes'])} item classes")
    return d


def _file(code: str) -> str:
    return f"language-{code}.json"


def stored(code: str | None) -> "Dictionary | None":
    """The dictionary if it is on this PC already. Never loads anything."""
    if code not in LANGUAGES:
        return None
    if code not in _CACHE:
        with _READING:
            if code in _CACHE:
                return _CACHE[code]
            d = gamedata._read(_file(code), {})
            if d.get("format") != FORMAT:
                return None
            if d.get("gem_reader", 0) < GEM_READER:  # in use until they are loaded again
                d.update(gem_reader=GEM_READER, gems_old=list(d.get("gems") or {}))
            _CACHE.setdefault(code, Dictionary(d))  # the ones that load() has put there in the meantime are newer
    return _CACHE[code]


old_ones_stay = lambda code, e: None  # noqa: E731 - set by server.py: tells the player, once


def load(code: str, wanted: bool = False, source=_fetch) -> "Dictionary":
    """The dictionary of a language. It is loaded when it is missing or old (wanted: a line was unknown, so an older one is renewed
    earlier). Without a connection the stored one stays in use, and also if the new lists are empty or much shorter."""
    with _LOCK:
        entry = stored(code)
        since = lambda k: (datetime.now() - datetime.strptime(entry.data[k], gamedata.TIME_FORMAT)).total_seconds() / 3600  # noqa: E731
        if not entry or since("loaded") >= (RETRY_HOURS if wanted else RELOAD_DAYS * 24) and (not entry.data.get("failed") or since("failed") >= RETRY_HOURS):
            try:
                fresh = build(code, source)
                for k in ("names", "stats"):
                    if entry and entry.data[k]:  # build() has a lowest number of its own
                        gamedata._enough(fresh[k], entry.data[k])
            except (OSError, ValueError, KeyError) as e:
                if not entry:
                    translation.report(f"Texts of the game ({LANGUAGES[code]['name']}) not loaded: {e}")
                    raise RuntimeError(f"Texts of the game ({LANGUAGES[code]['name']}) not loaded: {trouble.text(e, 'poe2db.tw')}") from e
                if not isinstance(e, OSError):  # there was an answer, but it is of no use. Asked again tomorrow
                    first, entry.data["failed"] = not entry.data.get("failed"), datetime.now().strftime(gamedata.TIME_FORMAT)
                    gamedata._write(_file(code), entry.data)
                    if first:
                        old_ones_stay(code, e)
                return entry
            old = gamedata._read(_file(code), {})
            fresh["magic"] = old.get("magic") or {}
            if old.get("format") == FORMAT:
                fresh.update({k: old[k] for k in ("gems", "places", "more_names", "mod_names") if old.get(k)})  # in use until they are loaded again, a patch can change them
                fresh["gems_old"] = list(fresh["gems"])
            gamedata._write(_file(code), fresh)
            entry = _CACHE[code] = Dictionary(fresh)
        return entry


def type_page(item: dict | None) -> str | None:
    """The page of poe2db with the modifiers and bases of this type of item."""
    if not item or poeitem.slot_type(item["class"]) == "other" and item["class"] not in ("Jewels", "Waystones"):
        return None
    return gamedata.page_name(item)


def load_type(d: "Dictionary", page: str | None, source=_fetch, names: bool = False) -> bool:
    """Loads the official texts of a type of item once: modifiers, tags and the lines of its bases. True if there is something new.
    names: the names of the modifiers are wanted, the app did not keep them until December 2026."""
    if not page or page in d.data["pages"] and (not names or page in d.data.get("named", ())):
        return False
    try:
        local, english = _both(d.data, page, source)
        pairs, called = mod_pairs(local, english), mod_names(local, english)
    except (OSError, ValueError):
        return False  # tried again with the next item
    with _LOCK:
        a, b = read_tags(local), read_tags(english)
        d.data["tags"].update({a[k]: b[k] for k in a if k in b})
        a, b = read_cards(local), read_cards(english)
        d.add_names([[a[k][0], lines[0], "ITEM", ""] for k, lines in b.items() if k in a])
        cards = []
        for k, lines in b.items():
            # some cards have the line about the skill in one language only, then the lines do not belong together
            cards += [x for x in _pair((a.get(k) or [])[1:], lines[1:]) if x[1].startswith("Grants Skill:") == x[0].startswith(d.local_labels["Grants Skill"])]
            if skill := next((z.split(": ", 1)[1] for z in lines if z.startswith("Grants Skill: ")), None):
                d.data["skills"][lines[0]] = re.sub(r"^Level \S+ ", "", skill)
        d.data["pages"] += [page] if page not in d.data["pages"] else []
        d.data["named"] = [*d.data.get("named", ()), page]
        d.data["mod_names"] = {**d.data.get("mod_names", {}), **called}
        whole, parts = ([x[:2] for x in pairs if len(x) == n] for n in (2, 3))
        # The parts are named in a list of their own. “mods” stays as it was: the version you go back to reads this file too, and with anything else in it that one cannot do anything with an item
        d.data["parts"] = [x for x in [*(d.data.get("parts") or []), *(x for x in parts if x not in d.data["mods"])] if x not in whole]
        _add(d.data["mods"], whole + parts)
        _add(d.data["lines"], cards)
        d.learn()
        gamedata._write(_file(d.code), d.data)
    return True


def _add(known: list, new: list, first: bool = False) -> None:
    """Adds pairs that are not there yet."""
    there = {tuple(x) for x in known}
    place = 0 if first else len(known)
    known[place:place] = [list(x) for x in dict.fromkeys(map(tuple, new)) if x not in there]


def _place(known: dict, name: str) -> str | None:
    """Lists write some of the names with and some without “The”."""
    return known.get(name) or known.get(name.removeprefix("The ") if name.startswith("The ") else f"The {name}")


def load_places(d: "Dictionary", wanted: list[str] = (), source=_fetch, pause: float = PAUSE_S) -> None:
    """The names of areas, quests and bosses and the texts of the quest rewards. Loaded once, a missing page is tried again next time.

    wanted: names of your own quest list. What is not on the lists can have a page of its own. Guides also use names that the game does not know."""
    there, marks = d.data.setdefault("place_pages", []), d.data.setdefault("marks", {})
    old = set(d.data.setdefault("places_old", [] if there else list(d.data.get("places") or {})))  # from last week, in use until they are loaded again
    found = {n: x for n, x in (d.data.get("places") or {}).items() if n not in old}  # what an earlier page says counts
    for page in PLACE_PAGES:
        if page in there:
            continue
        try:
            local, english = _both(d.data, page, source)
        except OSError:
            continue
        with _LOCK:
            found = {**read_places(local, english), **found}
            marks.update({**read_marks(local, english), **marks})
            d.data["places"] = {**(d.data.get("places") or {}), **found}
            d.data["places_old"] = [n for n in d.data["places_old"] if n not in found]
            if page == REWARD_PAGE:
                rows = [[z for part in gem_box(x) for z in part] for x in (local, english)]
                _add(d.data["lines"], [[a, b] for a, b in zip(*rows) if b.startswith("Grants ") and a != b])
            there.append(page)
            d.learn()
            gamedata._write(_file(d.code), d.data)
        time.sleep(pause)
    wanted = [x for x in dict.fromkeys(wanted) if x and not _place(found, x)]
    if marked := {n: x for n in wanted if (x := _place(marks, n))}:  # before a page with this name, which can be about a skill
        with _LOCK:
            d.data["places"].update(marked)
            d.data["places_old"] = [n for n in d.data["places_old"] if n not in marked]
            d.seen.clear()
            gamedata._write(_file(d.code), d.data)
    tried = d.data.setdefault("place_tried", [])
    for name in [x for x in wanted if x not in marked and x not in tried]:
        address = urllib.parse.quote(name.replace("'", "").replace(" ", "_"), safe="_")
        try:
            title = re.search(r"<title>(.*?) - (?:PoE2DB|流亡2編年史)", source(f"{DB_URL}{LANGUAGES[d.code]['db']}/{address}"))
        except urllib.error.HTTPError as e:
            if e.code != 404:
                return
            title = None
        except OSError:
            return
        with _LOCK:
            tried.append(name)
            if title and "_" not in title[1] and _plain(title[1]) != name:
                d.data["places"][name] = _plain(title[1])
                d.seen.clear()
            gamedata._write(_file(d.code), d.data)
        time.sleep(pause)


def load_items(d: "Dictionary", source=_fetch, pause: float = PAUSE_S) -> None:
    """The names of items and skills that are missing in the list, “Lesser Charging Rune” for example. Loaded once, a missing page is tried again next time."""
    there = d.data.setdefault("item_pages", [])
    for page in ITEM_PAGES:
        if page in there:
            continue
        try:
            local, english = map(read_items, _both(d.data, page, source))
        except OSError:
            continue
        with _LOCK:
            d.add_names([[local[k][0], *e] for k, e in english.items() if k in local])
            there.append(page)
            gamedata._write(_file(d.code), d.data)
        time.sleep(pause)


def gem_lines(d: "Dictionary", name: str, source=_fetch) -> list:
    """Pairs of lines of a skill gem. Their texts are only on the page of the gem, which is loaded once and again with every new dictionary."""
    gems, old = d.data["gems"], d.data.setdefault("gems_old", [])
    if name in gems and name not in old:
        return gems[name]
    try:
        local, english = map(gem_blocks, _both(d.data, urllib.parse.quote(name.replace("'", "").replace(" ", "_"), safe="_"), source))
    except OSError:
        return gems.get(name, [])  # tried again with the next copy
    if local and local[-1] and local[-1][-1][1] == [name] != local[0][0][1]:  # the other languages show the English name as well
        local[-1].pop()
    with _LOCK:
        gems[name] = ([x for a, b in zip(local, english) for x in _section(a, b)] if len(local) == len(english) else []) or gems.get(name, [])
        if name in old:
            old.remove(name)
        d.learn()
        gamedata._write(_file(d.code), d.data)
    return gems[name]


def read_tree(raw: str, ours: dict, english: str) -> dict:
    """The passive tree of poe2db in one language → {"nodes": {key: [name, [values]]}, "by_class": the same for the passives that are different for a class
    or an ascendancy, "classes": {English: name in the game}}.

    The keys of the nodes are the ones of the official tree. english: the same file in English. After a patch poe2db.tw has the old tree for some days,
    so a name or values that are different there stay English, otherwise the tree would show old numbers. "behind": how many nodes this concerns."""
    def plain(text: str) -> str:
        text = re.sub(r"\[(?:[^\[\]|]*\|)?([^\[\]|]*)\]", r"\1", text or "")  # “[Hit|Treffer]”
        while (short := re.sub(r"<[^<>]+>\{([^{}]*)\}", r"\1", text)) != text:  # “<underline>{…}”
            text = short
        return text

    def same(a: list, b: list) -> bool:
        return [" ".join(plain(z).split()) for z in a] == [" ".join(plain(z).split()) for z in b]

    def read(mine: dict, found, known) -> dict:
        nonlocal behind
        out = {}
        for k, n in mine.items():
            x, e, begins = found(k), known(k) or {}, n.get("t") == "asc-start"
            fits = same([e.get("name") or ""], [n["n"]]), same(e.get("stats") or [], n["s"])
            behind += not begins and not all(fits)
            if x and x.get("name"):
                values = [plain(z) for z in x.get("stats") or []]
                out[k] = [plain(x["name"]) if fits[0] or begins else n["n"], values if fits[1] and len(values) == len(n["s"]) else None]
        return out

    def version(who: dict, of: dict, k: str) -> dict | None:  # how a passive reads for this class or ascendancy
        return (of.get("skillOverrides") or {}).get(str((who.get("overridePairs") or {}).get(k)))

    theirs, eng, by_class, behind = json.loads(raw), json.loads(english), {}, 0
    nodes = read(ours["nodes"], theirs["nodes"].get, eng["nodes"].get)
    beside = {id(p): q for x, y in zip(theirs.get("classes") or [], eng.get("classes") or []) for p, q in [(x, y), *zip(x.get("ascendancies") or [], y.get("ascendancies") or [])]}
    if len(nodes) < 0.9 * sum(bool(n["n"]) for n in ours["nodes"].values()):
        raise ValueError(f"the passive tree is incomplete: {len(nodes)} nodes")
    classes = {}
    for a, b in zip(ours.get("classes") or [], theirs.get("classes") or []):
        for x, y in [(a, b), *zip(a.get("ascendancies") or [], b.get("ascendancies") or [])]:
            named = {x["start"]: [y["name"], []]} if x.get("start") and x is not a and y.get("name") else {}  # their start has a working title too: “Barbar” for the Warbringer
            if x.get("name") and y.get("name"):
                classes[x["name"]] = y["name"]
            if mine := (ours.get("by_class") or {}).get(x.get("id") or x["name"]):
                texts = read(mine, lambda k: version(y, theirs, k), lambda k: version(beside.get(id(y)) or {}, eng, k))  # noqa: B023 - used right away
                by_class[x.get("id") or x["name"]] = texts | {k: v for k, v in named.items() if k in mine}
            nodes.update((k, v) for k, v in named.items() if k in nodes and ours["nodes"][k]["n"] == x["name"])
    return {"nodes": nodes, "classes": classes, "by_class": by_class, "behind": behind}


def _load_tree(d: "Dictionary", ours: dict, version: str, name: str, source) -> dict | None:
    """The texts of the passive tree from the website, if they are missing or old. None: they are new enough, or not to be read right now."""
    with _TREE_LOCK:
        known = d.tree or gamedata._read(name, {})
    fits = known.get("format") == TREE_FORMAT and known.get("version") == version and "by_class" in known
    if fits and (datetime.now() - datetime.strptime(known["loaded"], gamedata.TIME_FORMAT)).days < (1 if known.get("behind") else RELOAD_DAYS):
        return None
    try:
        files = [source(f"{DB_URL}data/passive-skill-tree/{'.'.join(version.split('.')[:2])}/data_{x}.json") for x in (LANGUAGES[d.code].get("tree") or LANGUAGES[d.code]["db"], "us")]
        found = read_tree(files[0], ours, files[1])
        for part, mine in ((found["nodes"], ours["nodes"]), *((x, ours["by_class"][own]) for own, x in found["by_class"].items())):
            for k, (_, values) in part.items():  # what is still English there can be in the dictionary
                part[k][1] = values and [d.local(z) if z == e and "\n" not in z else z for z, e in zip(values, mine[k]["s"])]
        return {"format": TREE_FORMAT, "version": version, "loaded": datetime.now().strftime(gamedata.TIME_FORMAT), **found}
    except gamedata.UNREADABLE:
        return None  # the old one stays, without one the tree is English


def tree_texts(d: "Dictionary", ours: dict, version: str, load: bool = False, source=_fetch) -> dict:
    """The texts of the passive tree in the language of the game, {} as long as they are not there. ours: the tree of the app.

    Only one loads at a time. Meanwhile everybody else goes on with what is there: the page asks for them every two seconds, and it
    must not stand still until the website answers."""
    name = f"tree-{d.code}.json"
    with _TREE_LOADING if load else contextlib.nullcontext():
        new = _load_tree(d, ours, version, name, source) if load else None
        with _TREE_LOCK:
            known = new or d.tree or gamedata._read(name, {})
            if known.get("format") != TREE_FORMAT or known.get("version") != version:
                return {}
            if new:
                with contextlib.suppress(OSError):  # a full disk: they are used all the same, and loaded again after the next start
                    gamedata._write(name, new)
            for a in (a for c in ours["classes"] for a in c.get("ascendancies", []) if a.get("title") in known["classes"]):
                known["classes"][a["name"]] = known["classes"].pop(a["title"])  # loaded before the app knew the right names
            if d.tree is not known:
                parts = [((ours.get("by_class") or {}).get(own) or {}, x) for own, x in (known.get("by_class") or {}).items()] + [(ours["nodes"], known["nodes"])]
                d.passives = {mine[k]["n"]: n for mine, x in parts for k, (n, _) in x.items() if k in mine and k in ours["nodes"] and ours["nodes"][k]["t"] in ("notable", "keystone")}
                d.tree = known
            return known


# --- Translating ---------------------------------------------------------------------------------

class Patterns:
    """Lines with values in one direction: “#% zu Feuerwiderstand” → “#% to Fire Resistance”, the values move to their place."""

    def __init__(self, pairs: list = (), samples: list = (), cards: list = ()):
        self.by_key: dict[str, list] = {}
        self.loose: set[str] = set()  # poe2db always writes the singular: “4 Sekunde”
        for source, target, *only in pairs:
            self._add(source, target, None, bool(only))
        # Real lines with numbers show the order of the values: “150 Leben über 4 Sekunden” ↔ “4초 동안 150 생명력 회복”
        for i, (source, target, *part) in enumerate([*samples, *cards]):
            a, b = _values(source), _values(target)
            distinct = len(set(a)) == len(a) and sorted(a) == sorted(b)
            if distinct or a == b and _key(source) not in self.by_key:
                if i >= len(samples):
                    self.loose.add(_key(source))
                self._add(_VALUE.sub("#", source), _VALUE.sub("#", target), [a.index(x) for x in b] if distinct else None, False, distinct and not part)
            elif not a or not b:  # “Grants two …” ↔ “2…を付与”: one language has a number where the other has a word
                self._add(source, target, None)
            elif a != b and sorted(a) == sorted(b):  # “4 … 4 … 20” ↔ “4 … 20 … 4”: which 4 is which? Only a text with exactly these numbers is the same
                self._add(source, target, None, False, True)
            elif a != b and _unsigned(source) == _unsigned(target):  # the sign belongs to the text
                self._add(*(_VALUE.sub(lambda m: m[0][:m[0][0] in "+-"] + "#", z) for z in (source, target)), None, False, True)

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
        entries = self.by_key.get(key, ())
        # In Portuguese only the sign says which text it is: “+#% de dano” is “more”, “-#% de dano” is “less”
        entries = [e for e in entries if False not in _own_signs(e[0], values)] or entries

        def rank(e: tuple) -> tuple:
            """“1 metre” comes before “# metres”, a text for exactly these numbers before one for all. The lists forget signs: “1 to Armour per Strength”."""
            same = {x for x in _values(f"{e[0]} | {e[1]}") if "#" not in x} <= set(_values(line))
            return not e[3], e[0].count("#") if same else len(values)
        for source, target, order, one in sorted(entries, key=rank):
            places = _VALUE.findall(source)
            # the numbers of the pattern itself (“pro 25 Stärke”) have to be the same
            if len(places) != len(values) or any("#" not in p and _number(p) != _number(v) for p, v in zip(places, values)):
                continue
            mine = [_number(v) for p, v in zip(places, values) if "#" in p]
            if one and mine[0].lstrip("+-").split("(")[0] != "1" or target.count("#") > len(mine):
                continue
            # A sign that belongs to the text does not go with the value where English has a word for it: “34% more”, not “+34% more”
            own = [x for p, x in zip(places, _own_signs(source, values)) if "#" in p]
            rest = iter(order or range(len(mine)))

            def put(m: re.Match) -> str:
                i = next(rest)  # noqa: B023 - only called in this turn of the loop
                direction = _DIRECTION.match(m.string, m.end())
                word = not m[1] and (own[i] and (mine[i][0] == "-" or direction) or own[i] is None and mine[i][0] == "+" and direction)  # noqa: B023 - only called in this turn of the loop
                add = "+" if mine[i][0].isdigit() and _ADDITION.match(m.string, m.end()) else ""  # noqa: B023 - only called in this turn of the loop
                return mine[i][1:] if word else _signed(m[1] or add, mine[i])  # noqa: B023 - only called in this turn of the loop
            text = re.sub(r"([+-]?)#", put, target)
            if key in self.loose:
                text = re.sub(r"(?<![\d.])((?!1 )[\d.]+) (Second|Charge)\b", r"\1 \2s", text)
            if text not in out:
                out.append(text)
        return out


_OPEN = re.compile(r"(?<![A-Za-z])x(?![A-Za-z])")  # the value in a line of “More stats”
_SUMS = re.compile(r"[+#%]+ (?:total |(?:\w+ ){0,2}Modifiers$)")  # “+# total maximum Life”, “# Empty Prefix Modifiers”


class Dictionary:
    def __init__(self, data: dict):
        # The list of stats also has what only the trade website adds up. No item says so, but in Thai “+# total to all Attributes” reads like the modifier “+# to all Attributes”
        data["stats"] = [x for x in data["stats"] if not _SUMS.match(x[1])]
        self.data, self.code = data, data["code"]
        self.tree: dict = {}  # texts of the passive tree and the names of its notables
        self.passives: dict[str, str] = {}
        w, e = self.words, self.words_en = data["words"], data["words_en"]
        self.know_names()
        self.classes = {k.casefold(): v for k, v in data["classes"].items()}
        self.local_classes = {v: k for k, v in data["classes"].items()}
        self.flags = {squeeze(w[k]).casefold(): squeeze(e[k]) for k in FLAGS if w.get(k) and e.get(k)}
        self.local_flags = {squeeze(e[k]): squeeze(w[k]) for k in (*FLAGS, "UNIDENTIFIED") if w.get(k) and e.get(k)}
        self.learn()

    def know_names(self) -> None:
        """The names of the list. Another source fills the gaps. If it has another name for the same thing, that one is only understood, what is shown stays."""
        listed, others = {tuple(x[1:3]) for x in self.data["names"]}, self.data.get("more_names") or []
        self.every_name = [*self.data["names"], *(x for x in others if tuple(x[1:3]) not in listed)]
        names: dict[str, list] = {}
        local_names: dict[str, list] = {}
        for local, english, kind, more in self.every_name:
            for n in {local.casefold(), english.casefold()}:  # the game can show the names of items and skills in English
                names.setdefault(n, []).append((english, kind, more))
            local_names.setdefault(english, []).append((local, kind))
        second = [x for x in others if tuple(x[1:3]) in listed and not any(y[1] == x[2] for y in names.get(x[0].casefold(), ()))]
        for local, *thing in second:
            names.setdefault(local.casefold(), []).append(tuple(thing))
        self.names, self.local_names, self.seen = names, local_names, {}
        self.__dict__.pop("plurals", None)
        self.bases = sorted({n for x in [*self.every_name, *second] if x[2] == "ITEM" for n in x[:2]}, key=len, reverse=True)

    @functools.cached_property
    def plurals(self) -> dict[str, str]:
        """{“Exalted Orbs”: “Exalted Orb”} for every name. Not what is a name itself or a type of item, as “Life Flasks”."""
        out, types = {x: name for name in self.local_names for x in plurals(name)}, set(self.classes.values())
        return {x: name for x, name in out.items() if x not in self.local_names and x not in types and x not in self.passives}

    def add_names(self, found: list[list[str]]) -> None:
        """What another source says about names: [[name in the game, English name, kind, category or base], …]."""
        there, listed = {tuple(x[:3]) for x in self.data["names"]}, {tuple(x[1:3]) for x in self.data["names"]}
        new = {tuple(x[1:3]): x for x in found if tuple(x[:3]) not in there and (x[0] != x[1] or tuple(x[1:3]) not in listed)}
        if new:
            self.data["more_names"] = [x for x in self.data.get("more_names") or [] if tuple(x[1:3]) not in new] + list(new.values())
            self.know_names()

    def learn(self) -> None:
        """Everything that grows when the texts of another type of item or of a gem are loaded."""
        d, w, e = self.data, self.words, self.words_en
        gems = [x for lines in d["gems"].values() for x in lines]
        back = lambda pairs: [[b, a] for a, b, *only in pairs]  # noqa: E731
        parts = {tuple(x) for x in d.get("parts") or []}
        mods = sorted(([*x, "part"] if tuple(x) in parts else x for x in d["mods"]), key=len)  # a modifier of its own comes first, no matter which type of item was loaded first
        to_english, to_local = Patterns(d["stats"], mods, d["lines"]), Patterns(back(d["stats"]), back(d["mods"] + gems), back(d["lines"]))
        tags = {squeeze(w[k]): squeeze(e[k]) for k in w if k.endswith("_TAG") and e.get(k)} | d["tags"]
        for a, b in gems:  # “Wirkungsbereich, Anhaltend, Physisch” ↔ “AoE, Sustained, Physical”
            x, y = _TAGS.split(a), b.split(", ")
            if len(x) == len(y) and not re.search(r"[\d:：.]", a + b) and len(x) > 1 or b in ("Spell", "Attack", "Support", "Buff", "Persistent"):
                tags.update(zip(x, y))
        # “Ausweichwert: ” → “Evasion Rating: ”
        labels: dict[str, str] = {}
        local_labels: dict[str, str] = {}
        # Korean calls the rarity of an item and “Item Rarity: +59%” of a waystone the same. Only that one can stand below the head of an item
        fixed = [(w[k], e[k]) for k in sorted(w, key=lambda k: k == "RARITY") if k in e and isinstance(w[k], str) and w[k].rstrip().endswith((":", "：")) and e[k].rstrip().endswith(":")]
        more = [(a[:x.end()], b[:y.end()]) for a, b in d["lines"] if (x := re.match(r"[^:：\d]+[:：]", a)) and (y := re.match(r"[^:\d]+:", b))]
        for local, english in fixed + more:
            labels.setdefault(squeeze(local).rstrip(":： ").casefold(), squeeze(english).rstrip(": "))
            local_labels.setdefault(squeeze(english).rstrip(": "), squeeze(local))
        self.tags, self.local_tags = {_bare(k): v for k, v in tags.items()}, {v: k for k, v in tags.items()}
        self.labels, self.local_labels, self.to_english, self.to_local = labels, local_labels, to_english, to_local
        self.seen: dict[str, str] = {}
        self.heard: list[list[str]] = []

    # --- names ---

    def name(self, text: str, kinds: tuple = ("ITEM",), more: str = "") -> str | None:
        """English name."""
        return next(iter(self.possible(text, kinds, more)), None)

    def possible(self, text: str, kinds: tuple = ("ITEM",), more: str = "", needs: str | None = None, unique: str = "", cl: str = "") -> list[str]:
        """English names, the most likely one first. If the game uses one name for several things, the base of the unique decides, or the class of the item and what it requires: “Level 65, 43 Str”.

        An item needs the same attributes as its base and at least the same level, a modifier can raise it."""
        hits = [x for x in self.names.get(squeeze(text).casefold(), ()) if x[1] in kinds]
        found = list(dict.fromkeys(x[0] for x in hits if more and x[2] == more)) or list(dict.fromkeys(x[0] for x in hits))
        if len(found) > 1 and needs is not None:
            of = {x[2] for x in self.names.get(squeeze(unique).casefold(), ()) if x[1] == "UNIQUE"}
            found = [n for n in found if n in of] or found
            level = int(m[1]) if (m := re.search(r"Level (\d+)", needs)) else 1
            bases = {b[0]: (b[1], set(b[2]), page) for page, rows in (gamedata.data().get("bases") or {}).items() for b in rows}
            base = lambda n: bases.get(gamedata.plain_base(n)) or (0, None, "")  # noqa: E731
            found = [n for n in found if base(n)[2] == cl.replace(" ", "_")] or [n for n in found if any(x[0] == n and CLASS_OF_KIND.get(x[2]) == cl for x in hits)] or found
            found = [n for n in found if base(n)[1] == {a.lower() for a in re.findall(r"Str|Dex|Int", needs)}] or found
            found = [n for n in found if base(n)[2] and base(n)[0] <= level] or found
            found.sort(key=lambda n: base(n)[0] != level)
        return found

    def without_quality(self, text: str) -> tuple[str, str]:
        """“Druidischer Stab (hochwertig)” → (“Druidischer Stab”, “Superior ”)."""
        for word, k in _BEFORE_A_BASE.items():
            try:
                m = re.match(self.words.get(k) or r"(?!)", text)
            except re.error:
                continue
            if m and m.groups():
                return next(g for g in m.groups() if g), word
        return text, ""

    def with_quality(self, word: str, base: str) -> str:
        """The other way round. Some languages have several forms, “Bottes supérieures”. Which one it is depends on the base: if that is not certain, the name of the base has to do."""
        m = re.fullmatch(r"\^(.*?)\(\.\*\)(.*?)\$", self.words.get(_BEFORE_A_BASE[word]) or "")
        if not m:
            return base
        forms = next((x[1].split("|") for x in map(re.compile(r"\(\?:(.*?)\)").search, m.groups()) if x), [""])
        first = re.match(r"[\w-]*", base)[0].casefold()
        several = first.endswith("s") and first not in _ONE_WITH_S
        female = first.rstrip("s").endswith("e") and first not in _MALE_WITH_E
        form = forms[0] if len(set(forms)) == 1 else forms[several * 2 + female] if len(forms) == 4 else None  # one and several, each male and female. German and Russian have neuter as well
        if form is None:
            return base
        name = re.sub(r"\\(.)", r"\1", "".join((re.sub(r"\(\?:.*?\)", form, m[1]), base, re.sub(r"\(\?:.*?\)", form, m[2]))))
        return name if self.without_quality(name) == (base, word) else base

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
        known = [t for t in (self.tags.get(_bare(x)) for x in re.split(r"[,、，]", tags)) if t]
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

    def granted(self, skill: str) -> list[tuple[str, str]]:
        """A skill that an item grants: [(its name in the game, a line that an item can have for it)], # stands for its level. The name is only known from this line, and
        every language puts the level somewhere else, some with another ending and a small word before it: “… # уровня”, “… de nivel #”. The sources can have different names.
        The item says “Skeletal Warrior Minion”, everything else “Skeletal Warrior”."""
        level = re.escape(self.words["LEVEL"][:4]) + r"\w*"
        find = lambda name: [z.strip() for x in ("Level # ", "") for z in self.to_local.options(f"Grants Skill: {x}{name}")]  # noqa: E731
        lines = find(skill) or find(f"{skill} Minion")
        names = [squeeze(re.sub(rf"(?: (?:de|du))? ?{level} ?#|# ?{level}", "", _COLON.split(z, maxsplit=1)[-1], flags=re.I)) for z in lines]
        return [x for x in zip(names, lines) if x[0]]

    def shown(self, text: str) -> str:
        """Any text of an item, a gem or the stash as the player knows it: names, classes, properties, modifiers. Otherwise unchanged."""
        if text not in self.seen:
            if len(self.seen) > 20_000:
                self.seen.clear()
            self.seen[text] = self._shown(text)
        return self.seen[text]

    def after(self, z: str, k: str) -> str | None:
        """Text behind a fixed beginning, None if the line begins differently."""
        plain = lambda t: re.sub(r"\s+(?=[:：])", "", t.replace("’", "'")).casefold()  # noqa: E731
        begin = plain(squeeze(self.words.get(k) or "\0"))
        if not plain(z).startswith(begin):
            return None
        return _COLON.split(z, maxsplit=1)[1].strip() if begin.endswith((":", "：")) else z[len(begin):].strip()

    def about_corruption(self, line: str) -> bool:
        """Whether the word for it is in this line. The game has it in several forms, “Verderbt” and “Verderbnis-Verstärkung”, so what they have in common counts."""
        a, b = (squeeze(self.words.get(k) or "").casefold() for k in ("CORRUPTED", "CORRUPTED_MODIFIER"))
        m = difflib.SequenceMatcher(None, a, b, False).find_longest_match(0, len(a), 0, len(b))
        same = a[m.a:m.a + m.size].strip()
        return len(same) >= (2 if ord(same[0]) > 0x2E80 else 4) and same in line.casefold() if same else False

    def part(self, skill: str, name: str) -> str:
        """A part of a skill, “Fissures” of Entangle. The page of the skill says it. Other skills can have another word for the same one."""
        return next((local for local, english in self.data["gems"].get(skill, ()) if english == name), None) or self.shown(name)

    def item_type(self, page: str) -> str:
        """“Body_Armours_str_int”, a page of poe2db."""
        name, needs = re.fullmatch(r"(.+?)((?:_(?:str|dex|int))*)", page).groups()
        return self.shown(name.replace("_", " ")) + (f" ({'/'.join(self.words[x.upper()][-1] for x in needs[1:].split('_'))})" if needs else "")

    def game_data(self, report: dict) -> dict:
        """What “Check game data” has found, as the player knows it from the game. The name of a modifier is only known for the types of items that were loaded."""
        names = self.data.get("mod_names", {})
        name = lambda n: names.get(n) or self.shown(n)  # noqa: E731
        known = lambda n: name(n) if n in names or name(n) != n else ""  # noqa: E731 - a name nobody has seen in the game says less than the modifier

        def mod(z: str) -> str:  # “T5 +(25-29) to maximum Life”, “+(25-29) to maximum Life (from item level 16)”
            tier, text, level = re.fullmatch(r"(T\d+ )?(.*?)( \(from item level \d+\))?", z, re.S).groups("")
            return tier + self.shown(text) + level
        mods = lambda t: "; ".join(map(mod, t.split("; "))) if t else t  # noqa: E731

        def fact(z: str) -> str:
            if m := re.fullmatch(r"((?:map modifier without a rating|new or changed waystone mod): )(.+)", z, re.S):
                return m[1] + self.shown(m[2])
            if m := re.fullmatch(r"(.+?)(: app “)(.+?)(”, according to the data you get )(.+)( there)", z, re.S):
                return f"{self.place(m[1]) or m[1]}{m[2]}{self.reward(m[3])}{m[4]}{translation.OR.join(map(self.shown, m[5].split(translation.OR)))}{m[6]}"
            if m := re.fullmatch(r"(.+?)(: area “)(.+?)(” does not exist according to the data)", z):
                return f"{self.place(m[1]) or m[1]}{m[2]}{self.place(m[3]) or m[3]}{m[4]}"
            return re.sub(r"^(?:Gnawed|Ancient) Rib(?=: )", lambda m: self.shown(m[0]), z)
        return {**report, "conflicts": [{**x, "item": self.shown(x["item"]), "mod": name(x["mod"]), "game": mod(x["game"]), "data": mod(x["data"])} for x in report.get("conflicts") or []],
                "affected": [{**x, "item": self.shown(x["item"]), "mod": name(x["mod"]), "old": mods(x["old"]), "new": mods(x["new"])} for x in report.get("affected") or []],
                "facts": [{**x, "points": [fact(z) for z in x["points"]]} for x in report.get("facts") or []],
                "reports": [{**r, "errors": {self.item_type(p): e for p, e in (r.get("errors") or {}).items()},
                             "changes": [{**c, "name": known(c["name"]), "old": mods(c.get("old") or ""), "new": mods(c.get("new") or ""), "pages": list(map(self.item_type, c.get("pages") or []))} for c in (r.get("changes") or [])[:30]]}
                            for r in report.get("reports") or []]}

    def compared(self, text: str, *values: list) -> str:
        """A line of the comparison: “Lost: 10% increased Duration”, or a stat with x for its value, “x% increased Rarity of Items found”. values: what the items have there."""
        if m := next((m for rx in _COMPARED if (m := rx.match(text))), None):
            between = ", " if "these gems" in m[0] else "; "
            for i in range(m.lastindex, 0, -1):
                text = text[:m.start(i)] + between.join(self.shown(z) for z in m[i].split(between)) + text[m.end(i):]
            return text
        if m := re.match(r"(?:Requires \d+ )?(Str|Dex|Int)(?: trap: |, you would only have )", text):
            return text[:m.start(1)] + self.words[m[1].upper()][-1] + text[m.end(1):]
        line, own, _ = text.partition(" (local to the weapon)")
        places = len(_OPEN.findall(line))
        for numbers in (["#"] * places, *([f"{abs(v):g}" for v in side] for side in values if any(side)), ["1"] * places):  # some lines are only in the list with their number, “1% … per 30 maximum Runic Ward”
            if len(numbers) != places:
                continue
            rest = iter(numbers)
            filled = _OPEN.sub(lambda m: next(rest), line)  # noqa: B023 - only called in this turn of the loop
            if (out := self.shown(filled)) != filled:
                for n in numbers:
                    out = re.sub(rf"(?<![\d.,]){re.escape(n)}(?![.,]?\d)", "x", out, count=1)
                return out + own
        return text

    def place(self, name: str) -> str | None:
        """An area, a quest or a boss."""
        return _place(self.data.get("places", {}), name)

    def reward(self, text: str) -> str:
        """Reward of a quest. Guides list several with a comma: “+30 Spirit, Skill Gem(Lv 13)”. What is unknown stays."""
        if (whole := self.shown(text)) != text:
            return whole.removesuffix(".")
        out = []
        for part in text.split(", "):
            forms = [part, f"Grants {part}", re.sub(r"^(\+\d+ ?%?) ", r"\1 to ", part), re.sub(r"^Skill Gem ?\(Lv ?(\d+)\)$", r"Uncut Skill Gem (Level \1)", part)]
            out.append(next((z for f in forms if (z := self.shown(f)) != f), part).removesuffix("."))
        return ", ".join(out)

    def item(self, text: str) -> str:
        """A stored item as the game writes it, for the archive. Invented names stay, and so do the lines above the modifiers: a part of their words is not known."""
        w, e = self.words, self.words_en
        labels = {e[k].strip(" :："): squeeze(w[k]).rstrip(" :：") for k in ("ITEM_CLASS", "RARITY", "REQUIRES", "SOCKETS", "ITEM_LEVEL", "QUALITY", "STACK_SIZE", "GRANTS_SKILL") if w.get(k) and e.get(k)}

        def line(z: str) -> str:
            z = z.rstrip()
            if z.startswith(("{", "=====")) or not re.search(r"[A-Za-z]", z):
                return z
            if (whole := self.shown(z)) != z:
                return whole
            label, between, value = z.partition(": ")
            if not between or not (name := labels.get(label) or self.local_labels.get(label)):
                return z
            if label == "Item Class":
                value = self.local_classes.get(value, value)
            elif label == "Rarity":
                value = next((w[k] for k, v in e.items() if k.startswith("RARITY_") and v == value and w.get(k)), value)
            elif label == "Requires":
                value = re.sub(r"\b(Level|Str|Dex|Int)\b", lambda m: w["LEVEL"] if m[1] == "Level" else w[m[1].upper()][-1], value)
            return f"{name.rstrip(' :：')}: {value}"
        return "\n".join(map(line, text.split("\n")))

    def _shown(self, text: str) -> str:
        fixed = self.data.get("magic", {}).get(text) or self.local_name(text) or self.local_classes.get(text) or self.local_flags.get(text)
        if not fixed and (place := self.place(text)):
            fixed = next((name for name, _ in self.granted(text)), place)  # “Blood Sacrifice” is an altar and a skill
        if fixed:
            return fixed
        if text in self.local_labels:
            return re.sub(r"\s*[:：]$", "", self.local_labels[text])
        if (word := next((x for x in _BEFORE_A_BASE if text.startswith(x)), "")) and (n := self.local_name(text[len(word):], ("ITEM",))):
            return self.with_quality(word, n)
        if m := re.match(r"(?:Level (\d+) )?([A-Z][\w'’ -]+)$", text):  # a skill of an item is only known together with “Grants Skill: Level 7”
            whole = f"Grants Skill: {text}"
            if m[1] and (z := self.local(whole)) != whole:
                return _COLON.split(z, maxsplit=1)[-1]
            if not m[1] and (known := self.granted(text)):
                return known[0][0]
            if m[1] and (n := self.local_name(m[2], ("GEM",))):
                return f"{self.words['LEVEL']} {m[1]} {n}"
        if text.endswith(" ( )"):  # a part of a support that brings its own skill
            return f"{self.shown(text[:-4])} ( )"
        if " / " in text:  # several lines of a modifier in one
            return " / ".join(self.shown(z) for z in text.split(" / "))
        return self.local(text) if _VALUE.search(text) or " " in text else text


def _mark(original: str, text: str) -> str:
    """Puts “(augmented)” behind the same values as in the original."""
    for m in re.finditer(rf"({_NUM}) \(augmented\)", original):
        n = _number(m[1])
        text = re.sub(rf"(?<![\d.]){re.escape(n)}(?![\d.]| \(aug)", n + " (augmented)", text, count=1)
    return text


# --- Whole items ---------------------------------------------------------------------------------

def english(text: str, d: Dictionary, gem_page=gem_lines, sure: str = "") -> dict:
    """The English form of a copied item: {"text", "name", "unknown": [lines that are not in the dictionary], "either": [several things with this name, if nothing decides]}.
    sure: which of the bases with this name it is."""
    w, e, unknown, sections = d.words, d.words_en, [], [[]]
    for z in text.lstrip("\ufeff").replace("\r\n", "\n").strip().split("\n"):
        if z.strip() == poeitem.SEP:
            sections.append([])
        elif z.strip():
            sections[-1].append(squeeze(z))

    after = d.after
    # What is it? The same name can stand for several bases, then the class and what it requires decide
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
    needs = d.requirements(needs) or ""
    gem, stack = rarity == "Gem", any(after(z, "STACK_SIZE") is not None for s in sections[1:] for z in s)

    base, base_local, title, class_, possible = None, "", [], d.classes.get(class_local.casefold()), []
    if names:
        base_local, quality = d.without_quality(names[-1])
        possible = d.possible(base_local, ("GEM",) if gem else ("ITEM",), needs=needs, unique=names[0] if rarity == "Unique" else "", cl=class_ or "")
        if not possible and rarity == "Magic" and (inside := d.base_in(base_local)):
            base_local, possible = inside, d.possible(inside, needs=needs, cl=class_ or "")
        base = sure or next(iter(possible), None)
        if not base:
            unknown.append(names[-1])
        title = [quality + base if base else names[-1]]
        if len(names) > 1:  # the invented name of a rare item means nothing, it stays as it is in the game
            unique = rarity == "Unique" and d.name(names[0], ("UNIQUE",), more=base or "")
            title.insert(0, unique or names[0])
            if rarity == "Unique" and not unique:
                unknown.append(names[0])
    kind = next((x[2] for x in d.names.get(base_local.casefold(), ()) if x[0] == base and x[1] != "UNIQUE"), "")
    class_ = class_ or CLASS_OF_KIND.get(kind)
    if not class_:
        unknown.append(sections[0][0])

    out = [[f"Item Class: {class_ or class_local}"] + ([f"Rarity: {rarity}"] if rarity else []) + title]
    lines = gem_page(d, base) if gem and base and gem_page else []
    extra = Patterns(samples=lines) if lines else None
    effect = False  # the description of a skill gem and everything below it
    corrupted = any(d.flags.get(z.casefold()) == "Corrupted" for s in sections[1:] for z in s)
    for number, s in enumerate(sections[1:]):
        effect = effect or gem and number > 0 and bool(s) and not _COLON.search(s[0])
        done, i, in_mod = _gem_head(d, s, after, corrupted) if gem and not number else [], 0, False
        s = s[len(done):]
        while i < len(s):
            z = s[i]
            if z.startswith("{"):
                in_mod, h = True, d.header(z)
                done.append(h or z)
                unknown += [] if h else [z]
                i += 1
                continue
            fixed = None if in_mod else _fixed(d, z, after) or gem and _gem_line(d, z, lines, after)
            if fixed:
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
                if (v := after(z, "GRANTS_SKILL")) is not None and (skill := d.data["skills"].get(base)):  # a base always has the same skill
                    stage = re.search(r"\d+", v)
                    done.append(f"Grants Skill: {f'Level {stage[0]} ' if stage else ''}{skill}")
                    d.heard.append([z, done[-1]])
                    continue
                # Descriptions and stories do not matter for equipment. Modifiers, properties and values do
                # For a skill gem only its properties count, its effect is a text to read
                if not effect and (in_mod or _SUFFIX.search(z) or not stack and (re.match(r"[^:：]{2,40}[:：]\s*\S", z) or not gem and _VALUE.search(z))):
                    unknown.append(z)
                    done.append(f"{z} {UNKNOWN}")
                elif gem or stack:
                    done.append(z)
        if done:
            out.append(done)
    result = _affix_names("\n--------\n".join("\n".join(s) for s in out), rarity, base)
    item = poeitem.parse(result) or {}
    if item and not sure and len(possible) > 1:
        bases = {b[0]: b for b in (gamedata.data().get("bases") or {}).get((class_ or "").replace(" ", "_")) or []}
        same = {n: bases[gamedata.plain_base(n)] for n in possible if gamedata.plain_base(n) in bases}
        ward, added = "Runic Ward" in dict(item["properties"]), any("Runic Ward" in z for z in poeitem.counted(item) + item["runes"] + item["other"])
        if not ward or not added:  # every runeforged base has some, on another one it comes from a modifier
            same = {n: b for n, b in same.items() if (n != b[0] or "Runic Ward" in b[3]) == ward} or same
        fits = gamedata.fitting_bases(item, list(same.values())) if same else []
        either = [n for n, b in same.items() if b in fits] or possible
        found = [english(text, d, gem_page, n) for n in either]
        least = min(len(f["unknown"]) for f in found)  # the lines of the other gem are not known
        either = [n for n, f in zip(either, found) if len(f["unknown"]) == least]
        return {**next(f for f in found if len(f["unknown"]) == least), **({"either": either} if len(either) > 1 else {})}
    return {"text": result, "name": item.get("name") or "?", "unknown": list(dict.fromkeys(unknown))}


def read(text: str, code: str, source=_fetch) -> dict:
    """A copied item → its English form, as english(). Loads what is still missing: the dictionary and the modifiers of this type of item."""
    text = without_markup(text)
    d = load(code, source=source)
    pages = lambda d, name: gem_lines(d, name, source)  # noqa: E731
    found = english(text, d, pages)
    # The official texts of this type of item come first. The other source has a few mistakes and no flasks and charms
    if load_type(d, type_page(poeitem.parse(found["text"])), source):
        found = english(text, d, pages)
    if found["unknown"]:
        newer = load(code, wanted=True, source=source)
        if newer is not d:
            return read(text, code, source)
    if d.heard:  # the game writes a line a little differently than the list: remembered, the display then uses its wording
        with _LOCK:
            _add(d.data["lines"], d.heard, first=True)
            d.learn()
            gamedata._write(_file(code), d.data)
    item = poeitem.parse(found["text"]) or {}
    local = next((squeeze(z) for z in text.replace("\r\n", "\n").strip().split("\n")[2:3]), "")
    if (item.get("rarity") == "Magic" or item.get("name", "").startswith(tuple(_BEFORE_A_BASE))) and local and d.data.setdefault("magic", {}).get(item["name"]) != local:
        with _LOCK:  # the name of a magic item, or of a base with quality, is put together in the game, so it is remembered for the display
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
                if k == "tags" and isinstance(v, str):  # “Spell, AoE, Physical” of a gem
                    out.update({t: d.local_tags[t] for t in v.split(", ") if d.local_tags.get(t, t) != t})
                elif k in ("more", "infos", "warnings", "notes", "problems") and isinstance(v, list):  # of a comparison, and of Path of Building 2
                    lines = [(z["label"], z["after"], z["before"]) if isinstance(z, dict) else (z,) for z in v]
                    out.update({t[0]: z for t in lines if isinstance(t[0], str) and (z := d.compared(*t)) != t[0]})
                elif k not in ("ai", "history") and not (k == "text" and poeitem.SEP in str(v)):  # not the raw text of an item
                    walk(v)
                if isinstance(k, str) and k[:1].isupper():  # {"Regal Orb": 12}
                    walk(k)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v)

    walk(data)
    return out


# English names in a text of any language: “Cast on Freeze”, “Waystone (Tier 15)”, “Exalted Orbで”, “L’Exalted Orb”. A letter of another script ends a name, there is not always a space
_LATIN = "(?:[A-Za-z0-9À-ÖØ-öø-ÿ-]|['’](?![A-Z]))"
_CAPITALS = re.compile(rf"[A-Z]{_LATIN}*(?:\s+(?:(?:of|the|and|to|in|for|with|on|at|by|from|de)\s+)*[A-Z]{_LATIN}*)*(?: \((?:Level|Tier) \d+\))?")


def _magic_name(words: list[str], d: Dictionary) -> str | None:
    """Is this the whole name of a magic item, “Caster's Bone Wand of Havoc”? Its invented parts are only known in the language it was copied in,
    so the base in the middle must not be replaced on its own."""
    text, (prefixes, suffixes) = " ".join(words), gamedata.affix_names()
    if known := d.data.get("magic", {}).get(text):
        return known
    if d.local_name(text):  # “Sapphire Ring” is a base, although there is a modifier called “Sapphire”
        return None
    end = next((len(words) - i for i in range(1, len(words)) if " ".join(words[i:]) in suffixes), 0)
    for start in (0, 1, 2):
        base = " ".join(words[start:len(words) - end])
        before = " ".join(words[:start])
        if base and (start or end) and (not start or before in prefixes or before == "Superior") and d.local_name(base, ("ITEM",)):
            return d.shown(text) if before == "Superior" and not end else text
    return None


# Skills that are a normal word in another language: “ton Arc” is your bow, “Spar dir das Gold” means save it, “Salvo que …” unless
_ORDINARY = {"de": {"Muster", "Spar"}, "fr": {"Arc", "Barrage"}, "es": {"Salvo"}, "pt": {"Salvo"}}


def _without_end(name: str) -> list[str]:
    """“Exalted Orb-Wurf”, “Exalted Orb'” in quotation marks → also “Exalted Orb”. The whole one comes first, a name can have a hyphen as well."""
    last = name.rfind(" ")
    return [name, *(name[:i] for i in range(len(name) - 1, last + 1, -1) if name[i] in "-'")]


_OWN_PLURAL = {"Staff": ("Staves", "Staffs"), "Quarterstaff": ("Quarterstaves", "Quarterstaffs"), "Knife": ("Knives",), "Focus": ("Foci", "Focuses")}


def plurals(name: str) -> list[str]:
    """“Exalted Orbs”, “Scrolls of Wisdom”, “Bone Foci”. Nothing for names of one word: “Sparks” and “Sacrifices” are words like any other. “Leather Boots” already is one."""
    head, of, rest = next((x for x in (name.partition(z) for z in (" of ", " for ")) if x[1]), (name, "", ""))
    first, word = (" " + head).rsplit(" ", 1)
    if " " not in name or not re.fullmatch(r"[A-Z][a-z]+", word) or re.search(r"(?<![sui])s$", word):
        return []
    several = _OWN_PLURAL.get(word) or [word[:-1] + "ies" if re.search(r"[^aeiou]y$", word) else word + "es" if re.search(r"(?:s|x|z|ch|sh)$", word) else word + "s"]
    return [f"{first} {x}{of}{rest}".strip() for x in several]


def names_in(text: str, d: Dictionary, single: set[str] | None = None, rare: set[str] = frozenset(), code: str = "") -> dict[str, str]:
    """{English name: name in the game} for the names of gems, currency and items in a text of the AI.

    single: only these names of one word count, because “Blink” or “Sacrifice” can also be normal words of an English sentence.
    None: the text is in another language (code), then every skill and unique of one word counts that is no word of that language.
    rare: invented names of rare items. They stay whole like those of magic items, “Grim Shroud” although there is a skill called “Shroud”."""
    out: dict[str, str] = {}
    text = text.replace("’", "'")
    for name in [n for n in d.data.get("places", {}) if ", " in n and n in text]:  # “Geonor, the Putrid Wolf”
        out[name], text = d.place(name) or name, text.replace(name, "")
    for part in {m[0] for m in _CAPITALS.finditer(text)}:
        words, i = part.split(" ") if "\n" not in part else part.split(), 0
        while i < len(words):
            parts = lambda most, least: ((n, x) for n in range(min(most, len(words) - i), least - 1, -1) for x in _without_end(" ".join(words[i:i + n])))  # noqa: B023, E731 - used right away
            whole = next(((n, x) for n, x in parts(9, 2) if x in rare or _magic_name(x.split(" "), d)), None)
            if whole:
                n, name = whole
                out[name] = name if name in rare else _magic_name(name.split(" "), d)
                i += n
                continue
            for n, name in parts(8, 1):
                if n == 1 and (name in _ORDINARY.get(code, ()) if single is None else name not in single):
                    continue
                local = d.data.get("magic", {}).get(name) or d.local_name(name, ("ITEM", "UNIQUE", "GEM") if n > 1 else ("UNIQUE", "GEM")) \
                    or n > 1 and (d.passives.get(name) or d.place(name))
                if not local and (first := d.local_name(name + " I", ("GEM",))):  # “Rapid Casting” for all its tiers
                    local = first.removesuffix(" I")
                if not local and (one := d.plurals.get(name)):  # “3 Exalted Orbs” → “3 Erhabene Sphäre”: no source knows the plural of the other language
                    local = d.local_name(one)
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


_THAI, _DENSE = "\u0E00-\u0E7F", "\u3040-\u30FF\u3400-\u9FFF\uAC00-\uD7AF"  # Japanese, Chinese and Korean: two or three characters are a word
_WISHED = re.compile(rf"[{_THAI}]+|[{_DENSE}]+|[^\W\d_{_THAI}{_DENSE}]{{4,}}")


def _matching(d: Dictionary, wish: str, amount: int = 100) -> list[tuple[str, str]]:
    """Modifiers that share words with a wish, in English or in the language of the game. Rare words count more than common ones.

    Where nothing stands between the words, or every word has an ending of its own as in Korean, all short runs of characters are looked for. Of 150 wishes in whole sentences that finds 138
    in Korean and more in Japanese and Chinese, 112 in Thai. There most modifiers share some characters with the wish, so the ones that hardly fit are left out."""
    words, least = set(), 0.0
    for run in _WISHED.findall(wish.casefold()):
        if sizes := (4, 5) if re.match(f"[{_THAI}]", run) else (2, 3) if re.match(f"[{_DENSE}]", run) else ():
            words |= {run[i:i + n] for n in sizes for i in range(len(run) - n + 1)}
            least = .2 if 2 in sizes else least
        else:
            words.add(run[:7])
    pairs = {(x[1], x[0]): f"{x[0]} {x[1]}".casefold() for x in d.data["stats"] if "\n" not in x[0] and len(x[0]) < 120}
    amounts = {w: sum(w in t for t in pairs.values()) for w in words}
    points = {p: sum(1 / amounts[w] ** 0.5 for w in words if w in t) for p, t in pairs.items()}
    least *= max(points.values(), default=0)
    return [p for p in sorted(points, key=lambda p: (-points[p], len(p[0]))) if points[p] > least][:amount]


# Values that a question can name outside of a modifier, “Evade 20%, Deflect 10%”, and a modifier that has their words
_NAMED_VALUES = {
    "Accuracy": "# to Accuracy Rating", "Evade|Evasion": "#% increased Evasion Rating", "Deflect": "#% increased Deflection Rating", "Block": "#% increased Block chance",
    "Runic Ward": "#% increased Runic Ward", "Stun Threshold": "# to Stun Threshold", "Stun Buildup": "#% increased Stun Buildup", "Ailment Threshold": "#% increased Elemental Ailment Threshold",
    "Crit": "#% increased Critical Hit Chance", "Critical Damage|Crit(ical)? Bonus": "#% increased Critical Damage Bonus", "Projectile": "#% increased Projectile Damage",
    "Area of Effect|AoE": "#% increased Area of Effect", "Mana [Cc]ost|Cost": "#% reduced Mana Cost of Skills", "Cost Efficiency": "#% increased Mana Cost Efficiency",
    "Reload": "#% increased Reload Speed", "Cooldown": "#% increased Cooldown Recovery Rate", "Duration": "#% increased Skill Effect Duration", "Presence": "#% increased Presence Area of Effect",
    "Leech": "Leech #% of Physical Attack Damage as Life", "Thorns": "#% increased Thorns damage", "Armour Break": "Break #% increased Armour", "Damage over Time": "#% increased Damage over Time",
    "Freeze": "#% increased Freeze Buildup", "Chill": "#% increased Chill Duration on Enemies", "Ignite": "#% increased Ignite Magnitude", "Shock": "#% increased chance to Shock",
    "Poison": "#% increased Chance to Poison", "Bleed": "#% increased Magnitude of Bleeding you inflict", "Curse": "#% increased Curse Magnitudes", "Totem": "#% increased Totem Damage",
    "Minion": "Minions deal #% increased Damage", "Warcr(y|ies)": "#% increased Warcry Speed", "Charm": "#% increased Charm Effect Duration", "Life [Rr]egeneration": "#% increased Life Regeneration rate"}


def _values_in(question: str, d: Dictionary) -> list[str]:
    """The modifiers and values in a question without their numbers. One is enough for all with the same words: each has at least one word that none before it has."""
    pieces = (re.sub(r"^[-PS•] | \((?:rune|implicit|enchant|crafted|fractured|desecrated)\)$|: T\d.*$", "", z.strip()) for x in question.split("\n") if "#" not in x for z in (x, *re.split(r" / |; ", x)))
    lines = [_VALUE.sub("#", z) for z in dict.fromkeys(pieces) if 5 < len(z) < 160 and not z.startswith("Grants Skill:")]
    named = [x for k, x in _NAMED_VALUES.items() if re.search(rf"\b(?:{k})", question)]
    words = lambda t: {w.casefold().rstrip("s") for w in re.findall(r"[A-Za-z]{3,}", t)} - {"the", "and", "you", "your", "with", "from", "for", "when", "increased"}  # noqa: E731
    known, out = set().union(*map(words, _SEARCHED)), []
    for x in dict.fromkeys([*named, *lines]):
        if words(x) - known and d.local(x) != x:
            known |= words(x)
            out.append(x)
    return out


def game_words(d: Dictionary, question: str = "", most: int | None = None) -> str:
    """How the game calls things in its own language, for the answers of the AI: the usual values and every value, type of item and currency that stands in the question.
    most: so many characters at most, for a model with little room. The usual values always come along."""
    line = lambda a, b: f"- {a} = {b}"  # noqa: E731
    rows = [line(x, y) for x in _SEARCHED if (y := d.local(x)) != x]
    named = lambda name: re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", question)  # noqa: E731
    more = [(x, d.local(x)) for x in _values_in(question, d)]
    more += [(a, b) for a, b in d.local_classes.items() if a != b and (poeitem.slot_type(a) != "other" or a in ("Jewels", "Waystones", "Skill Gems", "Support Gems")) and named(a)]
    for name, local in sorted({(x[1], x[0]) for x in d.every_name if x[2:] in (["ITEM", "Currency"], ["ITEM", "Omen"]) and x[0] != x[1] and x[1] in question}, key=lambda x: -len(x[0])):
        if named(name):
            more.append((name, local))
            question = question.replace(name, "")  # “Essence of Command” is not meant by “Lesser Essence of Command”
    for x in dict.fromkeys(line(*x) for x in more):
        if most is not None and sum(map(len, rows)) + len(rows) + len(x) > most:
            break
        rows.append(x)
    return "\n".join(rows)


def glossary(d: Dictionary, wish: str = "", maps: list[str] | None = None) -> str:
    """The texts of the game in its own language, as a list for the AI: the usual ones and those that fit the wish. maps: patterns of modifiers of a map, then only these."""
    w, e = d.words, d.words_en
    rows = [(e[k], w[k]) for k in ("ITEM_CLASS", "RARITY", "ITEM_LEVEL", "REQUIRES", "SOCKETS", "QUALITY") if w.get(k) and e.get(k)]
    rows += [(f"{e['RARITY']}{e[k]}", f"{w['RARITY']}{w[k]}") for k in ("RARITY_NORMAL", "RARITY_MAGIC", "RARITY_RARE", "RARITY_UNIQUE") if w.get(k) and e.get(k)]
    rows += [(a, d.local_flags[a]) for a in ("Corrupted", "Mirrored", "Unidentified") if a in d.local_flags]
    rows += [(f"Item Class: {a}", f"{w['ITEM_CLASS']}{b}") for a, b in d.local_classes.items()]
    rows += [(x, y) for x in _SEARCHED if (y := next((z for s, t, o, one in d.to_local.by_key.get(_key(x), ()) if (z := t)), None))]
    rows += [(x[1].replace("\n", " / "), x[0].replace("\n", " / ")) for x in d.data["stats"] if re.search("Player|Monster", x[1]) and any(re.search(m, x[1], re.I) for m in maps)] if maps else _matching(d, wish)
    return "\n".join(dict.fromkeys(f"- {a.strip()} = {b.strip()}" for a, b in rows))


# --- Messages of the game log ----------------------------------------------------------------------

_SYSTEM_LEVEL = re.compile(r"^: (\S+?) ?[(（][^()（）]+[)）]\D*?(\d+)\D*$")


def class_named(message: str) -> str:
    """What a level-up calls the class, in the language of the game."""
    m = re.match(r"^: \S+? ?[(（]([^()（）]+)[)）]", message)
    return m[1].strip() if m else ""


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


# The world map of an act is an area of its own (“G2_WorldMap”), so the log names it like one: “Act 2”, “Akt 2”, “第二章”. In Korean it is “2장” on
# poe2db.tw and “액트 2” in the texts of this app. Nobody has seen the line itself, and no area has either name
_WORLD_MAP = re.compile(r"(?:Act|Akt|Acte|Acto|Ato|Акт|บทที่|アクト|액트)\s*(\d+)\s*|(\d+)\s*장|第\s*(\d+|[一二三四五六七八九])\s*章")


def act_named(name: str) -> int | None:
    """2 for “Act 2”, in any language. It is no area you are in: you are still where you were."""
    if not (m := _WORLD_MAP.fullmatch(name)):
        return None
    n = m[m.lastindex]
    return int(n) if n.isdecimal() else "一二三四五六七八九".index(n) + 1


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


_ONE_MORE = re.compile(r"(?m)^(\d+ Levels? from Gem(?: \(augmented\))?\n\+1 Level from )Global Modifiers\b")


def _gem_head(d: Dictionary, s: list[str], after, corrupted: bool) -> list[str]:
    """The first lines of a skill gem: its tags and where its level comes from. [] if they look different than expected.

    “12 (augmented)” is followed by lines such as “10 Levels from Gem” and “+2 Levels from Global Modifiers”. Their words are not in any
    source, but the numbers have to add up to the level. A corruption gives or takes one level and stands before what the gear adds. With nothing
    behind it a “+1” could be either, unless its line has the word for corruption in it. See unclear_level()."""
    tags = [d.tags.get(_bare(t)) for t in _TAGS.split(s[0])]
    if not all(tags):
        return []
    out = [", ".join(tags)]
    if len(s) < 2 or (v := after(s[1], "GEM_LEVEL")) is None:
        return out
    levels = _gem_levels(d, s, v, corrupted)
    return out + ([f"Level: {v}", *levels] if levels else [])


def _gem_levels(d: Dictionary, s: list[str], v: str, corrupted: bool) -> list[str]:
    """Where the level comes from, the lines below the first two of s. v: “12 (augmented)”"""
    if not (level := re.match(r"\d+", v)):
        return []
    out, parts = [], []
    for z in s[2:]:
        numbers = re.findall(r"[+-]?\d+", z)
        if _COLON.search(z) or len(numbers) != 1:
            break
        parts.append((numbers[0], "(augmented)" in z))
    if parts and sum(int(n) for n, _ in parts) == int(level[0]):
        for i, (n, mark) in enumerate(parts):
            corruption = corrupted and i == 1 and (n == "-1" or n == "+1" and (len(parts) > 2 or d.about_corruption(s[2 + i])))
            source = "Corruption" if corruption else "Global Modifiers" if n[0] in "+-" else "Gem"
            out.append(f"{n} Level{'' if n.strip('+-') == '1' else 's'} from {source}" + (" (augmented)" if mark else ""))
    return out


def unclear_level(text: str) -> bool:
    """A corrupted gem, from english(), with one “+1” of which nobody knows whether it comes from the corruption or from the gear."""
    return "\nCorrupted" in text and bool(_ONE_MORE.search(text))


def read_again(text: str, d: Dictionary, lines: list) -> str:
    """A recorded gem, from english(), whose other lines are still in the language of the game: an earlier version did not know them yet. lines: from gem_lines()

    What is English stays exactly as it is, and so does everything that is still unknown."""
    extra, known = Patterns(samples=lines), {_key(b) for _, b in lines}
    # The label counts as well: German calls the tier of a support “Level”, so “Level: 12” would become “Tier: 12”
    english = lambda z: _key(z) in known or _key(z) in d.to_local.by_key or _COLON.split(z, maxsplit=1)[0] in d.local_labels and ":" in z  # noqa: E731
    sections = [s.split("\n") for s in text.replace("\r\n", "\n").split(f"\n{poeitem.SEP}\n")]
    for s in sections[1:]:
        i = 0
        while i < len(s):
            plain = [squeeze(z.removesuffix(f" {UNKNOWN}")) for z in s[i:i + 6]]
            for n in range(next((k for k, z in enumerate(plain) if not z or english(z)), len(plain)), 0, -1):
                if (found := d.line("\n".join(plain[:n]), extra)) and found[0] != "\n".join(plain[:n]):
                    s[i:i + n] = found[0].split("\n")
                    i += len(found[0].split("\n"))
                    break
            else:
                if plain[0] and not english(plain[0]) and (found := _fixed(d, plain[0], d.after) or _gem_line(d, plain[0], lines, d.after)):
                    s[i] = found
                i += 1
    if len(sections) > 1 and len(s := sections[1]) > 2 and s[1].startswith("Level: ") and not re.match(r"\d+ Levels? from ", s[2]):
        levels = _gem_levels(d, s, s[1][7:], "\nCorrupted" in text)
        s[2:2 + len(levels)] = levels
    return f"\n{poeitem.SEP}\n".join("\n".join(s) for s in sections)


def from_corruption(text: str) -> str:
    """The same gem with the “+1” of unclear_level() from the corruption."""
    return _ONE_MORE.sub(r"\1Corruption", text)


def _gem_line(d: Dictionary, z: str, lines: list, after) -> str | None:
    """Lines of a skill gem that its page writes differently than the game."""
    if z.endswith("( )"):  # a part of a support that brings its own skill
        n = d.name(z[:-3], ("GEM",))
        return f"{n} ( )" if n else None
    if (v := after(z, "GEM_LEVEL")) and not re.search(r"\d", v):  # the only level without a number
        d.heard.append([z, "Level: Copies parent gem level"])
        return "Level: Copies parent gem level"
    label, *value = _COLON.split(z, maxsplit=1)
    english = value and next((b.split(":", 1)[0] for a, b in lines if ":" in b and _COLON.split(a, maxsplit=1)[0].casefold() == label.casefold()), None)
    if not english:
        return None
    if m := re.match(rf"({_NUM})\s*[^\W\d]{{1,5}}\.?$", value[0]):  # “0.90s”, the page has “0.90 sec”
        return f"{english}: {_number(m[1])}s" if "Time" in english else None
    return f"{english}: {_number(value[0])}" if re.match(rf"(?:{_NUM}|{_RANGE})%?$", value[0]) else None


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
