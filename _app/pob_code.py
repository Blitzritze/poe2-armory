"""Export codes of Path of Building 2: gear, gems and passives of a build (https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2, MIT).

A code is XML, packed with zlib and written as Base64 with - and _. The items in it are texts of their own kind. This file turns them into the
text the game gives for the same item, so that poeitem reads them like a copied one. The code does not contain everything: tiers, the names of
the modifiers and what a charm does are missing. What a weapon or a flask does is calculated from its base and its modifiers, as in the game.

A code comes from somewhere else, so nothing in it is trusted. Whatever is unknown or unclear is reported, nothing is guessed.
"""
from __future__ import annotations

import base64
import binascii
import http.client
import re
import ssl
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zlib
from xml.parsers import expat

import poeitem
import translation
import updates

MAX_CODE, MAX_XML = 2_000_000, 16_000_000  # characters of the code, bytes of the content. Large builds have 100 000 and 1 000 000
MAX_DEPTH, MAX_NODES = 40, 200_000
MAX_ROWS, MAX_ROW = 1000, 1500  # lines of an item and characters of a line. The longest ones of real items are 240 lines and 240 characters
MAX_GROUPS, MAX_GEMS, MAX_SOCKETS = 100, 30, 10

# Names of the slots in the code. Life flasks and mana flasks have the same ones, see gear()
SLOTS = {"Weapon 1": "weapon", "Weapon 2": "offhand", "Weapon 1 Swap": "weapon2", "Weapon 2 Swap": "offhand2", "Weapon 1 Set 3": "weapon3", "Weapon 2 Set 3": "offhand3",
         "Helmet": "helmet", "Body Armour": "body", "Gloves": "gloves", "Boots": "boots", "Belt": "belt", "Amulet": "amulet", "Ring 1": "ring1", "Ring 2": "ring2", "Ring 3": "ring3",
         "Flask 1": "flask1", "Flask 2": "flask2", **{f"Charm {n}": f"charm{n}" for n in range(1, 7)}}

UA = {"User-Agent": "PoE2-Armory-local/1.0 (private tool)"}
CONTACT = {"User-Agent": f"PoE2-Armory/{updates.VERSION} (contact: https://github.com/{updates.REPOSITORY})"}
# Sites that offer the plain code under an address they describe themselves: {name: (link a player has, address of the code, header)}. Others stay out until
# it is clear that they agree. pobb.in asks every program for its name and a way to contact the author (https://github.com/Dav1dde/pasteofexile#public-api)
SITES = {"pobb.in": (r"(?:https?://)?(?:www\.)?pobb\.in/((?:u/[\w%-]{1,80}/)?[A-Za-z0-9_-]{5,40})(?:/raw)?/?", "https://pobb.in/{}/raw", CONTACT),
         "pastebin.com": (r"(?:https?://)?(?:www\.)?pastebin\.com/(?:raw/)?([A-Za-z0-9]{6,12})/?", "https://pastebin.com/raw/{}", UA)}


# --- The code ------------------------------------------------------------------------------------

def is_link(text: str) -> bool:
    """What the player has pasted: a link or a code?"""
    return bool(re.match(r"\s*(?:https?://|www\.|[a-z0-9-]+(?:\.[a-z0-9-]+)+/)", text or "", re.I)) and len(text) < 500


class _SameSite(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, newurl) if newurl.startswith(f"https://{req.host}/") else None


def fetch(link: str) -> str:
    """The code behind a link. Only called after a click, and only for the sites above."""
    site, address, header = next(((n, a.format(urllib.parse.quote(m[1], safe="/%")), h) for n, (rx, a, h) in SITES.items() if (m := re.fullmatch(rx, link.strip(), re.I))), (None, None, None))
    if not address:
        raise RuntimeError(f"The app can only open links of {', '.join(SITES)}. Copy the code there and paste it here.")
    try:
        with urllib.request.build_opener(_SameSite).open(urllib.request.Request(address, headers=header), timeout=20) as r:
            raw = r.read(MAX_CODE + 1)
    except (OSError, http.client.HTTPException) as e:
        translation.report(f"The link could not be opened: {e}")
        raise RuntimeError(why_not(e, site))
    if len(raw) > MAX_CODE:
        raise RuntimeError("This build is too large.")
    text = raw.decode("utf-8", "replace").strip()
    unpack(text)  # says what is wrong if it is something else
    return text


def why_not(e: Exception, site: str) -> str:
    """One sentence for the player. What Python says about it is only in the log."""
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (404, 410):
            return "There is nothing at this link any more."
        if e.code in (401, 403, 429, 451):
            return f"{site} does not give the code to the app. Open the link in your browser, copy the code there and paste it here."
    cause = e.reason if isinstance(e, urllib.error.URLError) else e
    if isinstance(cause, TimeoutError) or isinstance(e, urllib.error.HTTPError) and e.code in (408, 504):
        return f"{site} did not answer in time. Please try again in a moment."
    if isinstance(cause, OSError) and not isinstance(cause, (urllib.error.HTTPError, ssl.SSLError)):
        return f"The app cannot reach {site}. Is there an internet connection?"
    return f"{site} gave an answer the app did not expect. Please try again later, or copy the code there and paste it here."


def unpack(text: str) -> str:
    """The XML in a code. The XML itself is accepted as well."""
    t = (text or "").lstrip("\ufeff").strip()
    if not t:
        raise RuntimeError("There is no code.")
    if t.startswith("<"):
        if len(t) > MAX_XML:
            raise RuntimeError("This build is too large.")
        return t
    if len(t) > MAX_CODE:
        raise RuntimeError("This build is too large.")
    t = re.sub(r"\s", "", t).rstrip("=").replace("-", "+").replace("_", "/")
    if not re.fullmatch(r"[A-Za-z0-9+/]{16,}", t):
        raise RuntimeError("This is not an export code of Path of Building 2.")
    try:
        t = t[:-1] if len(t) % 4 == 1 else t  # cut off: zlib notices that something is missing
        packed = base64.b64decode(t + "=" * (-len(t) % 4))
    except binascii.Error:
        raise RuntimeError("This is not an export code of Path of Building 2.")
    if len(packed) < 2 or packed[0] & 15 != 8 or (packed[0] * 256 + packed[1]) % 31:  # the first two bytes of everything zlib has packed
        raise RuntimeError("This is not an export code of Path of Building 2.")
    d = zlib.decompressobj()
    try:
        out = d.decompress(packed, MAX_XML + 1)
    except zlib.error:
        raise RuntimeError("The code is damaged or not complete. Please copy it again.")
    if len(out) > MAX_XML:
        raise RuntimeError("This build is too large.")
    if not d.eof:
        raise RuntimeError("The code is damaged or not complete. Please copy it again.")
    return out.decode("utf-8", "replace")


class Node:
    __slots__ = ("tag", "at", "children", "texts")

    def __init__(self, tag: str, at: dict[str, str]):
        self.tag, self.at, self.children, self.texts = tag, at, [], []

    def all(self, tag: str) -> list[Node]:
        return [c for c in self.children if c.tag == tag]

    def first(self, tag: str) -> Node:
        return next((c for c in self.children if c.tag == tag), Node(tag, {}))


def read_xml(text: str) -> Node:
    """Only elements, attributes and texts. A document type could define entities that grow without an end, so it is refused."""
    top, count = Node("", {}), 0
    stack = [top]

    def start(tag, at):
        nonlocal count
        count += 1
        if len(stack) > MAX_DEPTH or count > MAX_NODES:
            raise RuntimeError("This build is too large.")
        n = Node(tag, at)
        stack[-1].children.append(n)
        stack.append(n)

    def refuse(*_):
        raise RuntimeError("This is not a build of Path of Building 2.")

    def content(t):
        here = stack[-1]
        if not here.texts or here.texts[-1][0] != len(here.children):  # a new text starts behind every element
            here.texts.append((len(here.children), []))
        here.texts[-1][1].append(t)
    p = expat.ParserCreate("utf-8")
    p.StartElementHandler, p.EndElementHandler, p.CharacterDataHandler = start, lambda tag: stack.pop(), content
    p.StartDoctypeDeclHandler = p.EntityDeclHandler = refuse
    try:
        p.Parse(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text).encode("utf-8", "replace"), True)
    except expat.ExpatError:
        raise RuntimeError("The content of the code is damaged, it cannot be read.")
    root = top.children[0]
    if root.tag == "PathOfBuilding":
        raise RuntimeError("This build is for the first Path of Exile.")
    if root.tag != "PathOfBuilding2":
        raise RuntimeError("This is not a build of Path of Building 2.")
    return root


def number(s, default: int = 0) -> int:
    return int(s) if isinstance(s, str) and re.fullmatch(r"-?\d{1,9}", s) else default


def line(s, length: int = 120) -> str:
    """One line of text from the code, without the colours of Path of Building."""
    return re.sub(r"\s+", " ", re.sub(r"\^(?:x[0-9A-Fa-f]{6}|\d)", "", s or "")).strip()[:length]


def decimal(s) -> float | None:
    return float(s) if isinstance(s, str) and re.fullmatch(r"-?\d{1,9}(?:\.\d{1,17})?", s) else None


def read(text: str) -> dict:
    """What is in a code, still in the words of Path of Building 2:
    {"level", "class", "ascendancy", "items": {number: Node}, "item_sets", "skill_sets", "trees": [{"id", "title", "active", …}]}. The active one comes first.
    "stats": {name: value} that it has calculated for the active ones, "penalty": what it has taken off the resistances."""
    root = read_xml(unpack(text))
    b, items, skills, specs = root.first("Build").at, root.first("Items"), root.first("Skills"), root.first("Tree")
    config = root.first("Config")
    settings = next((s for s in config.all("ConfigSet") if s.at.get("id") == config.at.get("activeConfigSet", "1")), config)
    penalty = next((decimal(x.at.get("number")) for x in settings.all("Input") if x.at.get("name") == "resistancePenalty"), None)

    def ordered(found: list[dict], active: str) -> list[dict]:
        for x in found:
            x["active"] = x["id"] == active
        return sorted(found, key=lambda x: not x["active"])
    return {
        "level": min(100, max(0, number(b.get("level")))), "class": line(b.get("className")), "ascendancy": line(b.get("ascendClassName")).removeprefix("None"),
        "items": {n.at["id"]: n for n in items.all("Item") if n.at.get("id")},
        "item_sets": ordered([{"id": s.at.get("id", ""), "title": line(s.at.get("title")), "slots": {x.at.get("name", ""): x.at.get("itemId", "0") for x in s.all("Slot") if x.at.get("itemId", "0") != "0"}}
                              for s in items.all("ItemSet")], items.at.get("activeItemSet", "1")),
        "skill_sets": ordered([{"id": s.at.get("id", ""), "title": line(s.at.get("title")), "groups": s.all("Skill")} for s in skills.all("SkillSet")], skills.at.get("activeSkillSet", "1")),
        "trees": ordered([{"id": str(i), "title": line(s.at.get("title")), "node": s} for i, s in enumerate(specs.all("Spec"), 1)], specs.at.get("activeSpec", "1")),
        "stats": {x.at["stat"]: v for x in root.first("Build").all("PlayerStat") if x.at.get("stat") and (v := decimal(x.at.get("value"))) is not None},
        "penalty": -60 if penalty is None else int(penalty), "weapon_set": number(items.at.get("weaponSet"), 1),
        "switched_on": [name for s in items.all("ItemSet") if s.at.get("id") == items.at.get("activeItemSet", "1") for x in s.all("Slot")
                        if x.at.get("active") == "true" and re.match(r"Flask|Charm", name := x.at.get("name", ""))],
    }


# --- Items ---------------------------------------------------------------------------------------

# Class in the data of the game: as the game writes it into an item text
CLASS = {"Body Armour": "Body Armours", "Helmet": "Helmets", "Gloves": "Gloves", "Boots": "Boots", "Belt": "Belts", "Amulet": "Amulets", "Ring": "Rings", "Quiver": "Quivers",
         "Focus": "Foci", "TowerShield": "Tower Shields", "CrestShield": "Crest Shields", "Targe": "Targes", "Buckler": "Bucklers", "Staff": "Staves", "Wand": "Wands", "Sceptre": "Sceptres",
         "Warstaff": "Quarterstaves", "Bow": "Bows", "Crossbow": "Crossbows", "Spear": "Spears", "Talisman": "Talismans", "Flail": "Flails", "Dagger": "Daggers", "Claw": "Claws",
         "TrapTool": "Traps", **{f"{h} Hand {w}": f"{h} Hand {w}s" for h in ("One", "Two") for w in ("Mace", "Sword", "Axe")},
         "LifeFlask": "Life Flasks", "ManaFlask": "Mana Flasks", "UtilityFlask": "Charms"}
RARITY = {"NORMAL": "Normal", "MAGIC": "Magic", "RARE": "Rare", "UNIQUE": "Unique", "RELIC": "Unique"}
# What the quality of jewellery does, by the name of the catalyst
CATALYST = {"Flesh": "Life", "Neural": "Mana", "Carapace": "Defence", "Uul-Netol's": "Physical", "Xoph's": "Fire", "Tul's": "Cold", "Esh's": "Lightning", "Chayula's": "Chaos",
            "Reaver": "Attack", "Sibilant": "Caster", "Skittering": "Speed", "Adaptive": "Attribute", "Necrotic": "Minion"}

_LABEL = re.compile(r"^([A-Za-z][A-Za-z ]*?): ?(.*)$")
_TAG = re.compile(r"^\{(\w+)(?::([^{}]*))?\}")
_ROLL = re.compile(r"([+-]?)\((-?\d{1,9}(?:\.\d{1,9})?)-(-?\d{1,9}(?:\.\d{1,9})?)\)")
_STATE = re.compile(r"^(?:Recovers .+ over .+ Seconds?|Consumes \d.* of \d.* Charges on use|Currently has \d+ Charges|Lasts .+ Seconds?)$")
# Explanations of the game and the price of the player. An item that was pasted into Path of Building as a text can still have them
_HELP = re.compile(r"^(?:Right click to |Used automatically when |Can only hold charges |Refill at |Note: )")
_FLAGS = {"Corrupted": "Corrupted", "Twice Corrupted": "Twice Corrupted", "Mirrored": "Mirrored", "Sanctified": "Sanctified", "Unidentified": "Unidentified"}
_ORDER = ("fractured", "desecrated", "crafted")  # words of the game in front of “Prefix Modifier”


# The game calculates these values with decimals, also where the range is written with whole numbers: “+7.48(5-10)% to Critical Hit Chance”
_TWO_DECIMALS = re.compile(r"% to [\w' ]*Critical Hit Chance|additional Critical Hit Chance|Leech(?:es)? \(|Damage Leeched as|^(?:Regenerate|Lose) \S+% of [\w ]+ per second$|"
                           r"charges per second|seconds (?:to|later)|(?:older than|once every) \(|^Recover \(\d+\.|equal to \(.* Item Armour on Equipped", re.I)
_ONE_DECIMAL = re.compile(r"Life Regeneration per second|(?:Regenerate|Lose) \((?:\S+% of|\S+ (?:Life|Mana)) .*per second", re.I)
_PER_MINUTE = re.compile(r"per second", re.I)  # stored as a whole number per minute: 0.59 charges per second do not exist, only 35 (0.58) or 36 (0.6) per minute


def rolled(text: str, part: float) -> str:
    """“+(10-20) to maximum Life” with 0.5 → “+15 to maximum Life”."""
    def value(m) -> str:
        low, high = float(m[2]), float(m[3])
        digits = 2 if _TWO_DECIMALS.search(text) else 1 if _ONE_DECIMAL.search(text) else max(len(x.partition(".")[2]) for x in (m[2], m[3]))
        v = low + part * (high - low)
        if digits and _PER_MINUTE.search(text):
            v = int(abs(v) * 60 + 0.5 + 1e-4) / 60 * (-1 if v < 0 else 1)
        v = int(abs(v) * 10 ** digits + 0.5 + 1e-4) / 10 ** digits * (-1 if (v < 0) != (m[1] == "-") else 1)  # 0.0001: the share in the code is rounded
        return ("+" if m[1] == "+" and v >= 0 else "") + f"{v + 0:g}"
    t = _ROLL.sub(value, text)
    return re.sub(r"(?<![\w.])-(\d+(?:\.\d+)?%) (increased|reduced|more|less)\b", lambda m: f"{m[1]} {dict(increased='reduced', reduced='increased', more='less', less='more')[m[2]]}", t)


def ids(s: str) -> set[str]:
    return set(re.findall(r"\d+", s or ""))


class Variants:
    """Uniques from the list of Path of Building have the lines of all their versions, and the numbers of the chosen ones."""

    def __init__(self, node: Node, specs: list[tuple[str, str]]):
        one = lambda name: next((v for k, v in specs if k == name), None)  # noqa: E731
        amount = lambda name: sum(k == name for k, _ in specs)  # noqa: E731
        self.versions, self.variants, self.bases = amount("Version"), amount("Variant"), amount("Base Variant")
        self.version, self.base = one("Selected Version"), one("Selected Base Variant")
        # Some uniques have several at once. They stand in the text, older versions wrote them into the element
        self.chosen = [v for k, v in specs if re.fullmatch(r"Selected (?:Alt )?Variant(?: \w+)?", k) and v.isdigit()] or [v for k, v in node.at.items() if k.startswith("variant")]
        self.repeated = one("Allow Duplicate Variants") == "true"  # Mageblood can have the same legacy several times
        self.groups = dict(v.replace(" ", "").split("=", 1) for k, v in specs if k == "Selected Variant Group" and "=" in v)

    def applies(self, tags: dict[str, str]) -> int | None:
        """How often the item has this line. None: the code does not say which variant is chosen."""
        if "version" in tags:
            if not self.version:
                return None
            if self.version not in ids(tags["version"]):
                return 0
        if "base" in tags:
            if not self.base:
                return None
            if self.base not in ids(tags["base"]):
                return 0
        if "variant" not in tags:
            return 1
        wanted = ids(tags["variant"])
        if "group" in tags:
            groups = ids(tags["group"])
            return None if not groups <= set(self.groups) else int(any(self.groups[g] in wanted for g in groups))
        times = sum(v in wanted for v in self.chosen)
        return None if not self.chosen else times if self.repeated else min(times, 1)


def find_bases(name: str, rarity: str, bases: dict, id_: str | None) -> list[dict]:
    """bases: {name: [{"id", "class", "level", …}]}. The name of a magic item contains its base. Several ones: the code does not say which of them it is."""
    found = bases.get(name) or []
    if not found and rarity in ("Magic", "Normal"):
        words = name.split()
        parts = [" ".join(words[i:j]) for i in range(len(words)) for j in range(i + 1, len(words) + 1)]
        found = bases.get(max((p for p in parts if p in bases), key=len, default="")) or []
    if chosen := [b for b in found if b["id"] == id_]:
        return chosen
    values = lambda b: {k: v for k, v in b.items() if k not in ("id", "level", "effect", "marks", "unique")}  # noqa: E731 - the code has the level, and the last two do not change the text of the item
    return [b for i, b in enumerate(found) if values(b) not in [values(x) for x in found[:i]]]


def affix_names(name: str, bases: dict) -> dict[str, str]:
    """The name of a magic item is made of the names of its modifiers: “Hearty Gargantuan Mana Flask of the Mixologist”. {"prefix": "Hearty", "suffix": "of the Mixologist"}"""
    words = name.split()
    parts = [(i, j) for i in range(len(words)) for j in range(i + 1, len(words) + 1) if " ".join(words[i:j]) in bases]
    if not parts:
        return {}
    i, j = max(parts, key=lambda p: len(" ".join(words[p[0]:p[1]])))
    return {k: v for k, v in (("prefix", " ".join(words[:i])), ("suffix", " ".join(words[j:]))) if v and '"' not in v}


def harmless(row: str) -> bool:
    """The files of the app and the texts of the game have lines with a meaning: “helmet:” begins a slot in gear.txt, “=====” an entry in the archive, dashes a
    part of an item, “{ …” a modifier. A name or a modifier from a code must not look like one of them."""
    return bool(row) and not re.search(r"^\S+(?: \S+)?:$|^gold:|^={3,}|^-{3,}|^\{|^(?:Item Class|Rarity|Requires|Sockets|Item Level|Quality|Stack Size|Note):|\d{10}", row, re.I)


def rounded(x: float) -> int:
    return int(x + 0.5 + 1e-9)


def short(x: float) -> str:
    return f"{x:.2f}" if x % 1 else str(int(x))


class Sums:
    """Adds up the modifiers of an item that only work on the item itself."""

    def __init__(self, lines: list[str]):
        self.lines = lines

    def one(self, pattern: str) -> float:
        """“25% increased Attack Speed”, “30% reduced …” counts as negative. The pattern has one group for the number."""
        total = 0.0
        for z in self.lines:
            if m := re.fullmatch(pattern, z):
                total += float(m[1]) * (-1 if "reduced" in z or "less" in z else 1)
        return total

    def added(self, kind: str) -> tuple[float, float]:
        found = [m for z in self.lines if (m := re.fullmatch(rf"Adds (\d+) to (\d+) {kind} Damage", z, re.I))]
        return sum(float(m[1]) for m in found), sum(float(m[2]) for m in found)


N = r"\+?(-?\d+(?:\.\d+)?)"


def weapon_lines(b: dict, lines: list[str], quality: int) -> list[str]:
    """Damage, critical hits and attacks of a weapon, from its base and its local modifiers. The order is the one of the game."""
    s, out = Sums(lines), []
    elemental = s.one(rf"Has {N}% increased Elemental Damage")  # “15% increased Fire Damage” applies to the character and not only to this weapon
    for kind in ("Physical", "Fire", "Cold", "Lightning", "Chaos"):
        low, high = s.added(kind)
        if kind == "Physical":
            low, high = low + b.get("low", 0), high + b.get("high", 0)
            more = (1 + s.one(rf"{N}% (?:increased|reduced) Physical Damage") / 100) * (1 + quality / 100)
        else:
            more = 1 + elemental / 100 if kind != "Chaos" else 1
        low, high = rounded(low * more), rounded(high * more)
        if low > 0 and high > 0 and "No Physical Damage" not in (lines if kind == "Physical" else ()):
            out.append(f"{kind} Damage: {low}-{high}" + (" (augmented)" if (low, high) != (b.get("low"), b.get("high")) else ""))
    crit = s.one(rf"This Weapon's Critical Hit Chance is {N}%") or \
        (b.get("crit", 0) + s.one(rf"{N}% to Critical Hit Chance")) * (1 + s.one(rf"{N}% (?:increased|reduced) Critical Hit Chance") / 100)
    # The game cuts the time of an attack to whole milliseconds: 741 ms with 7% increased Attack Speed are 692 ms and 1.45, not 1.44 as in Path of Building
    time = max(1, int(b["time"] / max(.01, 1 + s.one(rf"{N}% (?:increased|reduced) Attack Speed") / 100) + 1e-9))
    return out + [f"Critical Hit Chance: {round(crit + 1e-9, 2):.2f}%", f"Attacks per Second: {round(1000 / time + 1e-9, 2):.2f}"]


def flask_lines(b: dict, lines: list[str], quality: int) -> list[str]:
    """“Recovers 788 Life over 4 Seconds”, “Consumes 10 of 75 Charges on use”, “Lasts 3.50 Seconds”."""
    s, out = Sums(lines), []
    longer = 1 + s.one(rf"{N}% (?:increased|reduced) Duration") / 100
    for z in lines:
        if m := re.fullmatch(rf"{N}% (more|less) Duration", z):
            longer *= 1 + float(m[1]) / 100 * (1 if m[2] == "more" else -1)
    for kind in ("Life", "Mana"):
        if b.get(kind.lower()):
            amount = b[kind.lower()] * (1 + quality / 100) * (1 + s.one(rf"{N}% (?:increased|reduced) (?:Amount|{kind}|Life and Mana|Recovery) ?Recovered") / 100)
            time = b["duration"] * longer / max(.01, 1 + s.one(rf"{N}% (?:increased|reduced) Recovery rate") / 100)
            out.append(f"Recovers {rounded(amount)} {kind} over {short(round(time + 1e-9, 1))} Seconds")
    if not out and b.get("duration"):
        time = b["duration"] * longer * (1 + quality / 100)
        out.append(f"Lasts {short(round(time + 1e-9, 1))} Seconds")
    if b.get("charges"):
        most = int((b["charges"] + s.one(rf"{N} to maximum Charges")) * (1 + s.one(rf"{N}% (?:increased|reduced) maximum Charges") / 100) + 1e-9)
        use = int(b["use"] * (1 + s.one(rf"{N}% (?:increased|reduced) Charges per use") / 100) + 1e-9)
        out += [f"Consumes {use} of {most} Charges on use", f"Currently has {most} Charges"]
    return out


def requirements(b: dict, level: int, lines: list[str]) -> str:
    s = Sums(lines)
    out = [f"Level {level}"] if level > 1 else []
    attributes = (("str", "Strength"), ("dex", "Dexterity"), ("int", "Intelligence"))
    moved = {a: s.one(rf"Convert {N}% of Requirements to {name}") / 100 for a, name in attributes}  # some runes do that
    for a, name in attributes:
        base = sum((b.get(x, 0) * moved[a] for x, _ in attributes if x != a), b.get(a, 0) * (1 - sum(moved[x] for x, _ in attributes if x != a)))
        more = s.one(rf"{N}% (?:increased|reduced) Attribute Requirements") + s.one(rf"{N}% (?:increased|reduced) {name} Requirement")
        need = int((base + s.one(rf"{N} {name} Requirement")) * (1 + more / 100) + 1e-9)
        if need > 0 and "Has no Attribute Requirements" not in lines:
            out.append(f"{need} {a.title()}")
    return f"Requires: {', '.join(out)}" if out else ""


def rows_of(node: Node) -> list[str]:
    """The lines of an item. A space is the only white space in them: some other characters would be a new line for the reader of gear.txt."""
    raw = "".join(next((t for _, t in node.texts if "".join(t).strip()), []))
    return [re.sub(r"\s+", " ", z) for r in raw[:MAX_ROWS * MAX_ROW].split("\n") if (z := r.strip())]


def item(node: Node, bases: dict) -> dict:
    """An item of the code as a text of the game: {"name", "text", "unread": [lines the app cannot use], "problem"}. Without a text it cannot be taken over."""
    rows = rows_of(node)
    broken = {"name": line(rows[1][:MAX_ROW]) if len(rows) > 1 else "?", "text": None, "unread": [], "problem": "The text of this item cannot be read."}
    if len(rows) > MAX_ROWS or any(len(r) > MAX_ROW for r in rows):
        return broken
    try:
        return _item(node, rows, bases, broken)
    except (ArithmeticError, LookupError, TypeError, ValueError):  # one strange item must not hold up the others
        return broken


def _item(node: Node, rows: list[str], bases: dict, broken: dict) -> dict:
    if rows and rows[0].startswith("Item Class:"):  # put in as the game gives it
        found = poeitem.parse("\n".join(rows))
        known = found["class"] in CLASS.values() and found["name"] != "?"
        if not known or any(re.search(r"^\S+(?: \S+)?:$|^gold:|^={3,}", r, re.I) for r in rows):
            return {**broken, "name": line(found["name"])}
        return {"name": found["name"], "text": "\n".join(rows), "unread": [], "problem": None}
    rarity = RARITY.get(rows[0].removeprefix("Rarity:").strip().upper()) if rows and rows[0].startswith("Rarity:") else None
    title = line(rows[1]) if len(rows) > 1 else ""
    if not rarity or not harmless(title):
        return broken
    two_names = rarity in ("Rare", "Unique")
    base_name = line(rows[2]) if two_names and len(rows) > 2 else title
    at = 3 if two_names else 2
    # Everything up to “Implicits: 2” describes the item, what follows are modifiers. The first two of them are the implicit ones, with the runes
    start = next((i for i, r in enumerate(rows) if re.fullmatch(r"Implicits: \d{1,3}", r)), None)
    if start is None:
        return broken
    implicit, unread = int(rows[start][11:]), []
    specs = [(m[1], m[2].strip()) for r in rows[at:start] if (m := _LABEL.match(r))]
    one = lambda name: next((v for k, v in specs if k == name), None)  # noqa: E731
    variants = Variants(node, specs)
    found = find_bases(base_name, rarity, bases, next((v.partition("=")[2] for k, v in specs if k == "Base Type Id" and v.startswith(f"{variants.base}=")), one("Base Type Id")))
    b = found[0] if found else {}
    if len(found) > 1:
        return {"name": title, "text": None, "unread": [], "problem": f"Several bases are called “{base_name}”, and the code does not say which one this is. Copy this item in the game."}
    if b.get("class") not in CLASS:
        return {"name": title, "text": None, "unread": [], "problem": f"“{base_name}” is not in the data of the app. Copy this item in the game."}
    if b.get("more"):
        return {"name": title, "text": None, "unread": [], "problem": "This kind of weapon has elemental damage of its own, and the code does not say how much. Copy this item in the game."}

    runes, mods, skills, state, flags, part = [], [], [], [], [], ""
    marked = rarity == "Normal" or any(re.match(r"\{(?:prefix|suffix)\}", r) for r in rows[start + 1:])  # every modifier says what it is
    after_state = False
    for i, row in enumerate(rows[start + 1:]):
        tags, text = {}, row
        while m := _TAG.match(text):
            tags[m[1]], text = m[2] or "", text[m.end():]
        text = line(text, 400)
        if not text or text in bases and not set(tags) - {"variant", "version", "group", "base"}:
            continue
        if not tags and _HELP.match(text):
            continue
        after_state = not tags and (after_state or bool(_STATE.match(text)))
        if not tags and text in _FLAGS:
            flags.append(_FLAGS[text])
            continue
        if unknown := set(tags) - {"crafted", "custom", "enchant", "fractured", "implicit", "desecrated", "mutated", "rune", "unscalable", "prefix", "suffix", "disabled",
                                   "tags", "range", "corruptedRange", "variant", "version", "group", "base"}:
            unread.append(f"{text} ({', '.join(sorted(unknown))})"[:400])
            continue
        applies = variants.applies(tags)
        if applies is None:
            unread.append(text)
            continue
        if not applies or text.startswith("Bonded:"):  # a bonus of the rune that only some characters get. The game does not write it into the text
            continue
        part = tags.get("range", "") if tags else part  # a second line has no tags, the share of the first one applies
        if _ROLL.search(text):
            if not re.fullmatch(r"-?\d{1,3}(?:\.\d{1,17})?", part):
                unread.append(text)  # only the range, not the value
                continue
            text = rolled(text, float(part))
        if "disabled" in tags or tags.get("corruptedRange", "1") not in ("1", "1.0") or not harmless(text):
            unread.append(text)  # switched off there, or changed by a corruption in a way the text does not show
            continue
        if applies > 1:
            mods += [{"head": "Unique Modifier", "lines": [text]}] * (applies - 1)
        if _STATE.match(text) or after_state and marked and b["class"] == "UtilityFlask":  # what the charm does: “Grants Immunity to Poison”
            state.append(text)
        elif text.startswith("Grants Skill:"):
            skills.append(text)
        elif "rune" in tags:
            runes.append(text)
        elif not tags and mods and text[0].islower():  # second line of the modifier before
            mods[-1]["lines"].append(text)
            implicit += i < implicit
        else:
            words = [w for w in _ORDER if w in tags]
            kind = "enchant" if "enchant" in tags else "implicit" if "implicit" in tags or i < implicit else "prefix" if "prefix" in tags else "suffix" if "suffix" in tags \
                else "unique" if rarity == "Unique" else ""
            if kind in ("enchant", "implicit"):
                words = []
            head = " ".join(w.title() for w in [*words, kind, "modifier"] if w)
            mods.append({"head": head, "lines": [text + (" (enchant)" if kind == "enchant" else "")], "about": re.findall(r"[a-z_]+", tags.get("tags") or "")[:20]})

    if rarity == "Magic":  # it has one prefix and one suffix at most, so all lines of a kind are one modifier
        names, merged = affix_names(title, bases), {}
        for m in mods:
            kind = m["head"].lower().split()[-2] if " " in m["head"] else ""
            if kind in merged:
                merged[kind]["lines"] += m["lines"]
                merged[kind]["about"] = list(dict.fromkeys(merged[kind]["about"] + m["about"]))
            elif kind in ("prefix", "suffix"):
                merged[kind] = m = {"head": m["head"], "lines": [*m["lines"]], "name": names.get(kind), "about": m["about"]}
        mods = [m for m in mods if m["head"].lower().split()[-2:-1] not in (["prefix"], ["suffix"])] + [m for m in merged.values() if m]
    mods.sort(key=lambda m: "Suffix" in m["head"])  # the game has the prefixes first
    quality = number(one("Quality"))
    own = [poeitem.clean(z) for m in mods for z in m["lines"]]
    local = own + runes
    class_ = CLASS[b["class"]]
    properties = [f"Quality: +{quality}% (augmented)"] if quality else []
    catalyst = number(one("CatalystQuality")) if one("Catalyst") in CATALYST else 0
    if catalyst:
        properties.append(f"Quality ({CATALYST[one('Catalyst')]} Modifiers): +{catalyst}% (augmented)")
    for name, label in (("Armour", "Armour"), ("Evasion", "Evasion Rating"), ("Energy Shield", "Energy Shield"), ("Runic Ward", "Runic Ward"), ("Spirit", "Spirit")):
        if number(one(name)) > 0:
            properties.append(f"{label}: {number(one(name))}")
    if b.get("time"):
        if any(re.search(r"Modifier magnitudes|effect of (?:Prefix|Suffix)es", z, re.I) for z in local):  # “12% increased Explicit Speed Modifier magnitudes”
            return {**broken, "name": title, "problem": "A modifier of this weapon makes others stronger, and the code does not say what the game shows then. Copy this item in the game."}
        properties += weapon_lines(b, local, quality)
    if b.get("charges"):
        told = {z.split()[0]: z for z in state if _STATE.match(z)}
        effect = [z for z in state if not _STATE.match(z)] or [z for z in b.get("effect", []) if harmless(z) and z not in own]
        properties += [told.get(x.split()[0], x) for x in flask_lines(b, own, quality)] + effect
        unread += [z for z in own if re.search(r"% (?:more|less) \w+ Recovered", z)]  # only one unique has it, and it is not known what the game shows then
    level = number(one("LevelReq"), b.get("level", 0))
    sockets = min(MAX_SOCKETS, (one("Sockets") or "").count("S"))
    if any(m["head"].startswith("Fractured") for m in mods):
        flags.insert(0, "Fractured Item")

    def header(m: dict) -> str:
        """As in the game. What a modifier is about only matters for a catalyst: it counts for some of them."""
        about = ", ".join(x.replace("_", " ").title() for x in m.get("about", [])) if catalyst else ""
        return f"{{ {m['head']}" + (f' "{m["name"]}"' if m.get("name") else "") + (f" — {about}" if about else "") + " }"
    sections = [[f"Item Class: {class_}", f"Rarity: {rarity}", title, *([base_name] if two_names else [])], properties, [requirements(b, level, local)],
                [f"Sockets: {'S ' * sockets}"] if sockets else [], [f"Item Level: {one('Item Level')}"] if number(one("Item Level")) else [], [f"{r} (rune)" for r in runes], skills,
                [z for m in mods if m["head"].startswith(("Implicit", "Enchant")) for z in (header(m), *m["lines"])],
                [z for m in mods if not m["head"].startswith(("Implicit", "Enchant")) for z in (header(m), *m["lines"])], *([f] for f in dict.fromkeys(flags))]
    return {"name": title, "text": f"\n{poeitem.SEP}\n".join("\n".join(s) for s in sections if any(s)), "unread": unread, "problem": None}


def alike(a: dict | None, b: dict | None) -> bool:
    """Whether two parsed items are the same one. A text from the game says more (tiers, names of the modifiers), that does not count.
    Path of Building writes names without accents, “Maelstrom Nail”, and numbers without zeros at the end: “0.2” is “0.20” in the game."""
    if not a or not b:
        return False
    letters = lambda z: "".join(c for c in unicodedata.normalize("NFKD", z) if not unicodedata.combining(c))  # noqa: E731
    plain = lambda z: re.sub(r"(\d\.\d*?)0+(?!\d)", lambda m: m[1].rstrip("."), letters(re.sub(r"\s+—\s+Unscalable Value$", "", poeitem.clean(z))).lower())  # noqa: E731

    def what(i: dict) -> tuple:
        rows = [poeitem.clean(z) for z in i["text"].split("\n")]
        flags = {"Corrupted" if z == "Twice Corrupted" else z for z in rows if z in _FLAGS}
        return (i["class"], i["rarity"], letters(i["name"]), letters(i["base"]), i["quality"] or 0, i["sockets"], sorted(map(plain, i["runes"])), flags,
                [z for z in rows if z.startswith("Quality (")], sorted(plain(z) for m in i["mods"] for z in m["lines"] if not z.startswith("(")))
    return what(a) == what(b)


def title_of(node: Node) -> str:
    rows = rows_of(node)
    return line(rows[2] if rows[0] in ("Rarity: RARE", "Rarity: UNIQUE") and len(rows) > 2 else rows[1]) if len(rows) > 1 else ""


def base_names(code: dict) -> list[str]:
    """Names of the bases of all rare and unique items, to notice one that is new in the game."""
    out = []
    for n in code["items"].values():
        rows = rows_of(n)
        if len(rows) > 2 and rows[0] in ("Rarity: RARE", "Rarity: UNIQUE"):
            out.append(line(rows[2]))
    return out


# --- What the app takes over -----------------------------------------------------------------------

def gear(code: dict, item_set: dict, bases: dict) -> tuple[dict[str, dict], list[str]]:
    """({slot of the app: item}, what has no place here). An item has {"name", "text", "unread", "problem"} and, if it is the one of the first set, "same"."""
    out, left, ids_ = {}, [], {}
    for name, id_ in item_set["slots"].items():
        if id_ not in code["items"] or len(left) >= 10:
            continue
        x, slot = item(code["items"][id_], bases), SLOTS.get(name)
        class_ = poeitem.parse(x["text"])["class"] if x["text"] else ""
        if class_ in ("Life Flasks", "Mana Flasks"):
            slot = "flask1" if class_ == "Life Flasks" else "flask2"
        if not slot or slot in out or class_ and not fits(slot, class_):
            left.append(f"{x['name']} ({line(name, 40)})")
            continue
        ids_[slot], out[slot] = id_, x
    for slot in poeitem.SET_SLOTS:  # the same weapon can be used in several sets
        if slot in out and ids_[slot] == ids_.get(slot[:-1]):
            out[slot]["same"] = True
    return {s: out[s] for s in poeitem.WORN_SLOTS if s in out}, left


def fits(slot: str, class_: str) -> bool:
    kind = poeitem.slot_type(class_)
    if slot.startswith(("weapon", "offhand")):
        return kind == "weapon" or slot.startswith("offhand") and kind == "offhand"
    return kind == slot.rstrip("123456")


def is_empty(code: dict) -> bool:
    """A new build into which no character has been imported yet. Its tree only has the start of the class."""
    return not code["items"] and not any(s["groups"] for s in code["skill_sets"]) and all(len(passives(t)["nodes"]) < 2 for t in code["trees"])


def gem_ids(skill_set: dict | None) -> list[str]:
    return [x.at["gemId"] for g in (skill_set or {}).get("groups", []) for x in g.all("Gem") if x.at.get("gemId")]


def jewels(code: dict, tree: dict | None) -> int:
    return len([s for s in (tree["node"].first("Sockets").all("Socket") if tree else []) if s.at.get("itemId") in code["items"]])


def skills(code: dict, skill_set: dict | None, names: dict[str, str], weapon: str | None) -> dict:
    """{"skills": [{"name", "level", "quality", "supports"}], "weapon": [supports of the skill of the weapon], "unknown", "off"}. names: {end of the id: name of the gem}.
    weapon: number of the item in the main hand"""
    out: dict = {"skills": [], "weapon": [], "unknown": [], "off": []}
    by_name = {n: i for i, n in names.items()}
    for g in skill_set["groups"][:MAX_GROUPS] if skill_set else []:
        source, active, supports = g.at.get("source") or "", [], []
        if g.at.get("removed") == "true":  # deleted there, the code only remembers it
            continue
        for x in g.all("Gem")[:MAX_GEMS]:
            told = line(x.at.get("nameSpec"), 80)
            short_id = (x.at.get("gemId") or "").rsplit("/", 1)[-1] or by_name.get(told, "")
            name = names.get(short_id)
            if not name:
                if not source and told:
                    out["unknown"].append(told)
                continue
            if x.at.get("enabled") == "false" or g.at.get("enabled") == "false":
                out["off"].append(name)
                continue
            if short_id.startswith("Support"):
                supports.append(name)
            else:
                level = number(x.at.get("level"), 1) + number(x.at.get("corruptLevel"))  # a corrupted gem can have a level more or less
                active.append({"name": name, "level": min(40, max(1, level)), "quality": min(100, max(0, number(x.at.get("quality")))), "supports": [], **({"corrupted": x.at["corrupted"] == "true"} if x.at.get("corrupted") else {})})
        if source:  # a skill that comes from an item. Only the supports of the weapon are taken over
            if weapon and source.startswith(f"Item:{weapon}:"):
                out["weapon"] += supports
        elif active:
            active[0]["supports"] = supports  # further ones are in a meta gem such as Cast on Critical
            out["skills"] += active
    seen: dict = {}
    for s in out["skills"]:  # the app knows every skill once
        seen.setdefault(s["name"], s)
    out["skills"] = list(seen.values())
    return {k: list(dict.fromkeys(v)) if k != "skills" else v for k, v in out.items()}


def gem_text(gem: dict, tags: str = "") -> str:
    """Text of a gem with what the code knows. The game would also give tags, costs and requirements."""
    if "level" not in gem:
        return f"Item Class: Support Gems\nRarity: Gem\n{gem['name']}"
    return (f"Item Class: Skill Gems\nRarity: Gem\n{gem['name']}\n{poeitem.SEP}\n{tags}\n{poeitem.SEP}\nLevel: {gem['level']}" +
            (f"\nQuality: +{gem['quality']}% (augmented)" if gem["quality"] else "") + (f"\n{poeitem.SEP}\nCorrupted" if gem.get("corrupted") else ""))


# Permanent rewards of quests are passives without a connection: {passive: id of the quest}, and where there is a choice {what was chosen: our name for it}
QUESTS = {"34570": "beira", "46213": "king", "17386": "candlemass", "49308": "sisters", "49123": "blackjaw", "14354": "ignagduk", "55625": "blight", "9654": "navali-s-rest",
          "48343": "mysterious-vial", "44745": "vorana", "7753": "uhtred", "57906": "medved", "61559": "tasalio", "30762": "tawhoa", "7855": "ngamahu", "52660": "venom-draught",
          "61963": "great-white-one", "64768": "goddess-of-justice", "22820": "medallion"}
CHOSEN = {"37405": "cold", "29191": "int", "24890": "lightning", "27836": "dex", "47471": "fire", "28411": "str", "51539": "stone", "1322": "veil", "23584": "clarity", "53541": "kaom",
          "28333": "rakiata", "57480": "mana", "37114": "life", "53229": "duration", "59392": "charges"}


def quests(tree: dict) -> dict[str, str | None]:
    """{id of a quest whose reward the character has: which of several rewards, or None}. Quests for passive points are not in the code."""
    n = tree["node"]
    chosen = {x.at.get("nodeId"): CHOSEN.get(x.at.get("effectId", "")) for x in n.first("Overrides").all("VariantOverride")}
    return {QUESTS[x]: chosen.get(x) for x in re.findall(r"\d+", n.at.get("nodes") or "")[:2000] if x in QUESTS}


PANEL = {"str": "Str", "dex": "Dex", "int": "Int", "life": "Life", "es": "EnergyShield", "mana": "Mana", "spirit": "Spirit"}


def act_of(code: dict) -> int:
    """Path of Building estimates the act from the level and chooses the penalty for it: 0 in Act 1, −10 % more in every act, −60 % in the endgame."""
    return min(7, max(1, 1 - code["penalty"] // 10))


def panel(code: dict) -> dict | None:
    """The values of the character panel, as Path of Building has calculated them. None if there are none.
    Its chances to evade and to take less damage are for enemies of level 82, the game shows them for your level. Only the ratings are the same."""
    s = code["stats"]
    resi = {e: (s.get(f"{e.title()}Resist"), s.get(f"{e.title()}ResistOverCap", 0)) for e in poeitem.ELEMENTS}
    if any(k not in s for k in PANEL.values()) or any(v is None for v, _ in resi.values()) or s["Life"] < 1:
        return None
    return {"level": code["level"], "place_act": act_of(code), **{k: rounded(s[v]) for k, v in PANEL.items()}, "resi_uncapped": {e: int(v + more) for e, (v, more) in resi.items()},
            **{k: rounded(s[n]) for k, n in (("armour", "Armour"), ("evasion", "Evasion"), ("block_pct", "EffectiveBlockChance")) if n in s}}


def gem_needs(code: dict, items: list[dict]) -> dict[str, int]:
    """What the skill gems need of the attributes: the code only has the highest need of all, so it is known for the attributes in which it is not the one of an item."""
    need = {a: rounded(code["stats"].get(f"Req{a.title()}", 0)) for a in poeitem.ATTRS}
    return {a: n for a, n in need.items() if n > max([0, *((i.get("requirements") or {}).get(a, 0) for i in items)])}


def passives(tree: dict) -> dict:
    """{"version": "1.0", "nodes": {key: "main" | "set1" | "set2"}, "attributes": {key: "str" | "dex" | "int"}, "third": [passives of the third weapon set]}"""
    n = tree["node"]
    nodes = dict.fromkeys(re.findall(r"\d+", n.at.get("nodes") or "")[:2000], "main")
    third = [x for x in re.findall(r"\d+", n.first("WeaponSet3").at.get("nodes") or "") if nodes.pop(x, None)]  # the app only knows points of two sets
    for k in (1, 2):
        nodes.update({x: f"set{k}" for x in re.findall(r"\d+", n.first(f"WeaponSet{k}").at.get("nodes") or "") if x in nodes})
    chosen = n.first("Overrides").first("AttributeOverride").at
    return {"version": (n.at.get("treeVersion") or "").replace("_", "."), "nodes": nodes, "third": third,
            "attributes": {x: a for a in poeitem.ATTRS for x in re.findall(r"\d+", chosen.get(f"{a}Nodes") or "") if x in nodes}}
