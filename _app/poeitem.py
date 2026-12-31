# -*- coding: utf-8 -*-
"""Reads PoE 2 item texts (Ctrl+C / Ctrl+Alt+C) and calculates values for the Armory.

Everything here is plain arithmetic without AI: totals, resistances per act, attribute requirements,
comparison of a drop with the equipped item.
"""
from __future__ import annotations

import re


SEP = "--------"
_RANGE = re.compile(r"(?<=[\d.,])\(-?[\d.,]+--?[\d.,]+\)")
_FLAGS = re.compile(r"\s*\((?:augmented|unmet|rune|enchant|implicit|crafted|fractured|desecrated|corrupted|untranslated)\)", re.I)
_MOD_HDR = re.compile(
    r'^\{\s*(?P<kind>[A-Za-z ]*?(?:Modifier|Enhancement))\s*(?:"(?P<name>[^"]*)")?\s*'
    r"(?:\(Tier:\s*(?P<tier>\d+)\))?\s*(?:\u2014\s*(?P<tags>[^}]*?))?\s*\}$"
)
_GAP = re.compile(r"\s{2,}")  # the game only writes two spaces before “— 20% Increased”. Hundreds of them would keep the expressions above busy for minutes
_FLAG_LINES = {"Fractured Item", "Corrupted", "Twice Corrupted", "Mirrored", "Unidentified", "Sanctified"}
_TIERED = re.compile(r"^(Unidentified) \(Tier \d+\)$")  # better drops say how good they are

GEAR_SLOTS = ["weapon", "offhand", "helmet", "body", "gloves", "boots", "belt", "amulet", "ring1", "ring2", "ring3"]  # the last one: ring_slots()
CHARM_SLOTS = [f"charm{n}" for n in range(1, 7)]  # 6 at most since 1.0, most players have fewer: charm_count()
# Weapon sets: (main hand, offhand). The other gear is the same in all of them. The third one comes with the notable Manifold Master
WEAPON_SETS = {1: ("weapon", "offhand"), 2: ("weapon2", "offhand2"), 3: ("weapon3", "offhand3")}
SET_SLOTS = [s for n in (2, 3) for s in WEAPON_SETS[n]]
HAND_SLOTS = [s for pair in WEAPON_SETS.values() for s in pair]
SAME = "(same as in set 1)"  # instead of an item: one weapon can be used in several sets
WORN_SLOTS = [*GEAR_SLOTS, *SET_SLOTS, "flask1", "flask2", *CHARM_SLOTS]
SLOT_LABEL = {
    "weapon": "Weapon", "offhand": "Offhand", "helmet": "Helmet", "body": "Body Armour", "gloves": "Gloves",
    "boots": "Boots", "belt": "Belt", "amulet": "Amulet", "ring1": "Ring 1", "ring2": "Ring 2", "ring3": "Ring 3",
    "flask1": "Life Flask", "flask2": "Mana Flask", "charm1": "Charm 1", "charm2": "Charm 2", "charm3": "Charm 3",
    "charm4": "Charm 4", "charm5": "Charm 5", "charm6": "Charm 6",
    "gem": "Skill Gem",
    "weapon2": "Weapon (set 2)", "offhand2": "Offhand (set 2)", "weapon3": "Weapon (set 3)", "offhand3": "Offhand (set 3)",
}
ARMOUR_CLASSES = {"Helmets", "Body Armours", "Gloves", "Boots"}
SHIELDS = {"Tower Shields", "Crest Shields", "Targes", "Bucklers", "Shields"}  # the game has four kinds. “Shields” is what builds and older files say
SLOT_FOR_CLASS = {
    "Helmets": "helmet", "Body Armours": "body", "Gloves": "gloves", "Boots": "boots", "Belts": "belt",
    "Amulets": "amulet", "Rings": "ring", "Foci": "offhand", **dict.fromkeys(SHIELDS, "offhand"),
    "Quivers": "offhand", "Life Flasks": "flask", "Mana Flasks": "flask", "Charms": "charm",
}
TWO_HANDED = {"Staves", "Quarterstaves", "Bows", "Crossbows", "Talismans", "Traps", "Two Hand Maces", "Two Hand Swords", "Two Hand Axes"}
PAIRS = {"One Hand Maces", "One Hand Swords", "One Hand Axes", "Daggers", "Claws", "Flails"}  # two of them can be used at once, also two different ones. A spear only goes into the main hand (as in Path of Building 2)
IN_ONE_HAND = {"Two Hand Maces", "Two Hand Swords", "Two Hand Axes"}  # with Giant’s Blood
CASTER = {"Staves", "Wands", "Sceptres"}  # all other weapons are martial weapons
_WEAPON_WORDS = ("Staves", "Wands", "Sceptres", "Quarterstaves", "Bows", "Crossbows", "Talismans", "Spears",
                 "Maces", "Swords", "Axes", "Flails", "Daggers", "Claws", "Traps")
ELEMENTS = ("fire", "cold", "lightning", "chaos")
ATTRS = ("str", "dex", "int")
_ATTR_KEY = {"Strength": "str", "Dexterity": "dex", "Intelligence": "int"}
_RES_KEY = {"Fire": "fire", "Cold": "cold", "Lightning": "lightning", "Chaos": "chaos"}
RESI_CAP, HIGHEST_CAP = 75, 90  # what everybody has, and what no modifier gets past
LAST_ACT = 7  # the endgame. The penalty to the resistances does not rise any further
in_act = lambda n: "in the endgame" if n >= LAST_ACT else f"in Act {n}"  # noqa: E731 - for the AI. The game has no “Act 7”


def slot_type(class_: str) -> str:
    if class_ in SLOT_FOR_CLASS:
        return SLOT_FOR_CLASS[class_]
    if any(w in class_ for w in _WEAPON_WORDS):
        return "weapon"
    return "other"


def _num(s: str) -> float:
    m = re.search(r"-?\d+(?:[.,]\d+)?", s or "")
    return float(m.group(0).replace(",", ".")) if m else 0.0


def clean(line: str) -> str:
    return _FLAGS.sub("", _RANGE.sub("", line)).strip()


_SHARE = re.compile(r"(\d+)% Increased$")
_WITH_SHARE = re.compile(r"\d+(?:\.\d+)?")


def counted(item: dict) -> list[str]:
    """All lines of the modifiers as they count. With a catalyst the game writes “— 20% Increased” above a modifier, and the line below it still shows the value without that."""
    out = []
    for m in item["mods"]:
        share = _SHARE.search(m["tags"])
        out += [stronger(line, int(share[1])) if share else line for line in m["lines"]]
    return out


def stronger(line: str, percent: int) -> str:
    """The line of a modifier with this share more. Explanations and what the game calls unscalable stay."""
    if line.startswith("(") or line.endswith("Unscalable Value"):
        return line
    return _WITH_SHARE.sub(lambda x: _more(x[0], percent), _RANGE.sub("", line))


def _more(number: str, percent: int) -> str:
    """Cut off, with as many decimals as the game shows: 97 with 19% is 115."""
    places = len(number.partition(".")[2])
    whole = int(number.replace(".", "")) * (100 + percent) // 100
    return str(whole) if not places else f"{whole / 10 ** places:.{places}f}"


# Market (trade between players): the copy button of the market appends the price note, e.g. “Note: ~b/o 1 exalted”.
MARKET_CURRENCY = {
    "transmute": "Orb of Transmutation", "aug": "Orb of Augmentation", "alch": "Orb of Alchemy", "regal": "Regal Orb",
    "exalted": "Exalted Orb", "chaos": "Chaos Orb", "vaal": "Vaal Orb", "annul": "Orb of Annulment",
    "divine": "Divine Orb", "mirror": "Mirror of Kalandra",
}
short_forms = dict  # set by gamedata.py: all others, as soon as they are loaded


def read_price(note: str) -> dict | None:
    """“~b/o 1 exalted” / “~price 0.5 divine” / “~b/o 1/2 divine” → amount and currency."""
    m = re.match(r"^~(b/o|price)\s+(\d{1,9}(?:[.,]\d{1,30})?)(?:/(\d{1,9}))?\s+(.+?)\s*$", (note or "").strip(), re.I)
    if not m or m.group(3) and not int(m.group(3)):  # the seller has written the note: 1/0 is no price
        return None
    amount = _decimal(m.group(2)) / (int(m.group(3)) if m.group(3) else 1)
    short = m.group(4).lower()
    return {"kind": m.group(1).lower(), "quantity": round(amount, 3), "short": short, "name": MARKET_CURRENCY.get(short) or short_forms().get(short), "raw": note.strip()}


to_english = lambda text: None  # noqa: E731 - set by server.py: English form of an item from a game in another language


MAX_ROWS, MAX_ROW, MAX_NUMBERS = 120, 500, 30  # of an item, in any language. The longest real ones have 40 lines, and 270 characters and 8 numbers in a line


def like_the_game(row: str) -> bool:
    """Whether the game could have written this line. Its numbers never have ten digits."""
    return len(row) <= MAX_ROW and len(digits := re.findall(r"\d+", row)) <= MAX_NUMBERS and all(len(x) < 10 for x in digits)


def parse(text: str) -> dict | None:
    """Takes a copied item text apart. Returns None if it is not a PoE item text. Lines that cannot be from the game are left out."""
    text = (text or "").replace("\r\n", "\n").strip()
    if not text.startswith("Item Class:"):
        text = to_english(text)  # only stored texts from before 1.0.0, new ones are translated when they are copied
        if not text:
            return None
    sections, cur = [], []
    for line in text.split("\n")[:MAX_ROWS]:
        if not like_the_game(_GAP.sub(" ", line)):
            continue
        if line.strip() == SEP:
            sections.append(cur)
            cur = []
        else:
            cur.append(line.rstrip())
    sections.append(cur)

    item = {
        "class": "", "rarity": "", "name": "", "base": "", "ilvl": None, "quality": None,
        "requirements": {}, "sockets": 0, "properties": [], "skills": [], "runes": [], "mods": [],
        "flags": [], "stack": None, "other": [], "text": text, "price": None,
    }
    names = []
    for line in (l.strip() for l in sections[0] if l.strip()):
        if line.startswith("Item Class:"):
            item["class"] = line.split(":", 1)[1].strip()
        elif line.startswith("Rarity:"):
            item["rarity"] = line.split(":", 1)[1].strip()
        else:
            names.append(line)
    if item["rarity"] in ("Rare", "Unique") and len(names) >= 2:
        item["name"], item["base"] = names[0], names[1]
    else:
        item["name"] = names[0] if names else "?"
        item["base"] = item["name"] if item["rarity"] == "Normal" else ""

    for sec in sections[1:]:
        mod = None
        for raw in sec:
            line = _GAP.sub(" ", raw.strip())
            if not line:
                continue
            m = _MOD_HDR.match(line)
            if m:
                header_kind = m.group("kind").lower()
                kind = ("implicit" if "implicit" in header_kind else "prefix" if "prefix" in header_kind
                        else "suffix" if "suffix" in header_kind else "unique" if "unique" in header_kind
                        else "enchant" if "enhancement" in header_kind else "mod")
                mod = {
                    "kind": kind,
                    "flags": [f for f in ("fractured", "desecrated", "crafted") if f in header_kind],
                    "name": m.group("name") or "",
                    "tier": int(m.group("tier")) if m.group("tier") else None,
                    "tags": (m.group("tags") or "").strip(),
                    "lines": [],
                }
                item["mods"].append(mod)
                continue
            if mod is not None:
                mod["lines"].append(line)
                continue
            if line.startswith("Requires:"):
                req = _FLAGS.sub("", line)
                lv = re.search(r"Level (\d+)", req)
                if lv:
                    item["requirements"]["level"] = int(lv.group(1))
                for n, a in re.findall(r"(\d+) (Str|Dex|Int)\b", req):
                    item["requirements"][a.lower()] = int(n)
            elif line.startswith("Sockets:"):
                item["sockets"] = len(line.split(":", 1)[1].split())
            elif line.startswith("Item Level:"):
                item["ilvl"] = int(_num(line))
            elif line.startswith("Quality:"):
                item["quality"] = int(_num(line))
            elif line.startswith("Stack Size:"):
                item["stack"] = line.split(":", 1)[1].strip()
            elif line.startswith("Grants Skill:"):
                item["skills"].append(line.split(":", 1)[1].strip())
            elif line.endswith("(rune)"):
                item["runes"].append(line[: -len("(rune)")].strip())
            elif (state := _TIERED.sub(r"\1", line)) in _FLAG_LINES:
                item["flags"].append(state)
            elif line.startswith("Note:"):
                item["price"] = read_price(line.split(":", 1)[1])
            elif re.match(r"^[A-Z][A-Za-z ]+: \S", line):
                label, val = line.split(":", 1)
                item["properties"].append([label.strip(), val.strip()])
            else:
                item["other"].append(line)
    item["icon_names"] = icon_names(item)
    return item


def icon_names(item: dict) -> list[str]:
    """Names under which the wiki has an inventory icon (the most likely one first)."""
    rarity, name, base = item["rarity"], item["name"], item["base"]
    if rarity == "Unique":
        return [n for n in (name, base) if n]
    if rarity == "Rare":
        return [base] if base else [name]
    if rarity != "Magic":
        return [name]
    candidates = []
    rest = name
    for m in item["mods"]:
        if m["kind"] == "prefix" and m["name"] and rest.startswith(m["name"] + " "):
            rest = rest[len(m["name"]) + 1:]
        if m["kind"] == "suffix" and m["name"] and rest.endswith(" " + m["name"]):
            rest = rest[: -len(m["name"]) - 1]
    if rest != name:
        candidates.append(rest)
    else:  # Ctrl+C without Alt: no names of mods, so guess
        without_suffix = re.sub(r" of (?:the )?[A-Z].*$", "", name)
        words = without_suffix.split()
        candidates += [" ".join(words[i:]) for i in range(min(2, len(words) - 1) + 1)]
    return candidates


def stack_amount(item: dict) -> int | None:
    if not item or not item.get("stack"):
        return None
    m = re.match(r"\s*(\d+)", item["stack"].replace(".", "").replace(",", ""))
    return int(m.group(1)) if m else None


# --- Values --------------------------------------------------------------------------------

def _add(w, k, v):
    w[k] = w.get(k, 0) + v


def _p_res(m, w):
    _add(w, "res_" + _RES_KEY[m[2]], int(m[1]))


def _p_res2(m, w):
    for e in (m[2], m[3]):
        _add(w, "res_" + _RES_KEY[e], int(m[1]))


def _p_res_all(m, w):
    for e in ("fire", "cold", "lightning"):
        _add(w, "res_" + e, int(m[1]))


def _p_attr(m, w):
    _add(w, _ATTR_KEY[m[2]], int(m[1]))


def _p_attr2(m, w):
    for a in (m[2], m[3]):
        _add(w, _ATTR_KEY[a], int(m[1]))


def _p_attr_all(m, w):
    for a in ATTRS:
        _add(w, a, int(m[1]))


def _p_ms(m, w):
    _add(w, "ms", int(m[1]) * (1 if m[2] == "increased" else -1))


_PATTERNS = [(re.compile(rx), f) for rx, f in [
    (r"^([+-]?\d+) to maximum Life$", lambda m, w: _add(w, "life", int(m[1]))),
    (r"^([+-]?\d+) to maximum Mana$", lambda m, w: _add(w, "mana", int(m[1]))),
    (r"^([+-]?\d+)% to (Fire|Cold|Lightning|Chaos) Resistance$", _p_res),
    (r"^([+-]?\d+)% to all Elemental Resistances$", _p_res_all),
    (r"^([+-]?\d+)% to (Fire|Cold|Lightning|Chaos) and (Fire|Cold|Lightning|Chaos) Resistances$", _p_res2),
    (r"^([+-]?\d+) to (Strength|Dexterity|Intelligence)$", _p_attr),
    (r"^([+-]?\d+) to all Attributes$", _p_attr_all),
    (r"^([+-]?\d+) to (Strength|Dexterity|Intelligence) and (Strength|Dexterity|Intelligence)$", _p_attr2),
    (r"^([+-]?\d+) to Spirit$", lambda m, w: _add(w, "spirit", int(m[1]))),
    (r"^(\d+)% (increased|reduced) Movement Speed$", _p_ms),
    (r"^\+?(\d+) to Level of all Spell Skills$", lambda m, w: _add(w, "lvl_all", int(m[1]))),
    (r"^\+?(\d+) to Level of all Physical Spell Skills$", lambda m, w: _add(w, "lvl_phys", int(m[1]))),
    (r"^(\d+)% increased Spell Damage$", lambda m, w: _add(w, "spell_inc", int(m[1]))),
    (r"^\+?(\d+)% more Spell Damage$", lambda m, w: _add(w, "spell_more", int(m[1]))),
    (r"^Gain (\d+)% of Damage as Extra (Lightning|Cold|Fire|Chaos|Physical) Damage$",
     lambda m, w: _add(w, "extra_" + m[2].lower(), int(m[1]))),
    (r"^(\d+)% (increased|reduced) Cast Speed$", lambda m, w: _add(w, "cast_speed", int(m[1]) * (1 if m[2] == "increased" else -1))),
    (r"^(\d+)% increased Critical Hit Chance for Spells$", lambda m, w: _add(w, "crit_spell", int(m[1]))),
    (r"^([\d.,]+) Life Regeneration per second$", lambda m, w: _add(w, "regen", _num(m[1]))),
    (r"^(?:Has )?\+?(\d+) Charm Slots?$", lambda m, w: _add(w, "charm_slots", int(m[1]))),
]]
# On armour these mods are local and already part of the base value; only elsewhere they count globally.
_GLOBAL_DEF = [(re.compile(rx), k) for rx, k in [
    (r"^([+-]?\d+) to maximum Energy Shield$", "es"),
    (r"^([+-]?\d+) to maximum Runic Ward$", "ward"),
    (r"^([+-]?\d+) to Evasion Rating$", "evasion"),
    (r"^([+-]?\d+) to Armour$", "armour"),
]]


_MAX_RESI = re.compile(r"^([+-]?\d+)% to (?:all )?maximum (?:(Fire|Cold|Lightning|Chaos|Elemental) )?Resistances?$", re.I)


def max_resi(line: str) -> dict[str, int]:
    """“+1% to all Maximum Elemental Resistances” → {"fire": 1, "cold": 1, "lightning": 1}. Lines with a condition (“… while Shapeshifted”) do not count."""
    m = _MAX_RESI.match(line)
    which = (m[2] or "").lower() if m else None
    return {e: int(m[1]) for e in ELEMENTS if which in ("", e) or which == "elemental" and e != "chaos"} if m else {}


def effects(item: dict) -> list[str]:
    """What the modifiers and the runes of an item say."""
    return [clean(z) for z in counted(item) + item["runes"] + ([] if item["mods"] else item["other"])]  # Ctrl+C without Alt: the mods have no header line


def values(item: dict | None) -> dict:
    """Numbers an item adds to the character (flasks, charms and currency do not count)."""
    w: dict = {}
    if not item:
        return w
    cl = item["class"]
    type_ = slot_type(cl)
    if type_ in ("flask", "charm", "other"):
        return w
    local = cl in ARMOUR_CLASSES or type_ == "offhand"
    if local:
        for label, val in item["properties"]:
            key = {"Armour": "armour", "Evasion Rating": "evasion", "Energy Shield": "es", "Runic Ward": "ward", "Block chance": "block"}.get(label)
            if key:
                w[key] = int(_num(val))
    if cl == "Sceptres":
        for label, val in item["properties"]:
            if label == "Spirit":
                w["spirit"] = w.get("spirit", 0) + int(_num(val))
    if type_ == "weapon":
        w.update({k: v for k, v in weapon_values(item).items() if v})
    for line in effects(item):
        for e, x in max_resi(line).items():
            _add(w, "max_res_" + e, x)
        for rx, f in _PATTERNS:
            m = rx.match(line)
            if m:
                f(m, w)
                break
        else:
            if not local:
                for rx, k in _GLOBAL_DEF:
                    m = rx.match(line)
                    if m:
                        _add(w, k, int(m[1]))
                        break
    return w


WEAPON_KEYS = ("dps", "dps_phys", "dps_ele", "dps_chaos", "aps", "crit_weapon", "reload")


def weapon_values(item: dict) -> dict:
    """Damage of an attack weapon from its properties (they already include the local mods). Caster weapons have none."""
    phys = ele = chaos = 0.0
    aps = crit = reload = 0.0
    for label, val in item.get("properties", []):
        if label.endswith("Damage"):
            total_avg = sum((_decimal(a) + _decimal(b)) / 2 for a, b in re.findall(r"(\d+(?:[.,]\d+)?)-(\d+(?:[.,]\d+)?)", val))
            if label.startswith("Physical"):
                phys += total_avg
            elif label.startswith("Chaos"):
                chaos += total_avg
            else:
                ele += total_avg
        elif label == "Attacks per Second":
            aps = _num(val)
        elif label == "Critical Hit Chance":
            crit = _num(val)
        elif label == "Reload Time":  # only crossbows
            reload = _num(val)
    if not aps or not (phys or ele or chaos):
        return {}
    return {"dps_phys": round(phys * aps, 1), "dps_ele": round(ele * aps, 1), "dps_chaos": round(chaos * aps, 1),
            "dps": round((phys + ele + chaos) * aps, 1), "aps": round(aps, 2), "crit_weapon": round(crit, 2), "reload": round(reload, 2)}


# --- More stats: every mod line that is not a fixed stat, added up by its pattern ---------------------
_NUMBER_RX = re.compile(r"[+-]?\d+(?:[.,]\d+)?")
# The whole line: “Break #% increased Armour” or “Allies in your Presence have #% increased Attack Speed” are not local
_LOCAL_ARMOUR = re.compile(r"#% increased (Armour|Evasion Rating|Energy Shield|Runic Ward|Armour and Evasion|Armour and Energy Shield|"
                           r"Evasion and Energy Shield|Armour, Evasion and Energy Shield)|# to (maximum Energy Shield|maximum Runic Ward|Evasion Rating|Armour)")
_LOCAL_WEAPON = re.compile(r"Adds # to # (\w+ )?Damage|#% increased (Physical Damage|Attack Speed|Critical Hit Chance|Critical Damage Bonus|Reload speed)|"
                           r"#% to Critical (Hit Chance|Damage Bonus)|# to Accuracy Rating")
_LOCAL_SHIELD = re.compile(r"#% increased Block chance|#% Chance to Block|#% to Block chance")


# A number that belongs to the text: “… further than 6m”, “… per 25 Strength”, “10% chance to … for 4 seconds”. Checked with the lists of the game and of poe2db.tw,
# there no value that differs from item to item is taken for one
_IN_THE_TEXT = re.compile(r"\b(?:(?:per|past|first|within|further than|greater than|instead of|at least|every|each|after|reach(?:ing)?|up to(?: a (?:maximum|total) of)?) \+?$|chance\b.*$)", re.I)
_TIME_OR_WAY = re.compile(r"m\b| (?:seconds?|metres?)\b")


def mod_template(line: str) -> tuple[str, list[float]]:
    """“12% reduced Mana Cost” → (“#% increased Mana Cost”, [-12]). Without a number: (line, [1]). Only values are left open, a number of the text stays."""
    found = list(_NUMBER_RX.finditer(line))
    open_ = [m for m in found if not _IN_THE_TEXT.search(line[:m.start()]) and not _TIME_OR_WAY.match(line[m.end():])] or found[:1]
    values_, t = [_decimal(m[0]) for m in open_], line
    for m in reversed(open_):
        t = t[:m.start()] + "#" + t[m.end():]
    if len(values_) == 1 and "#% reduced " in t:
        t, values_ = t.replace("#% reduced ", "#% increased "), [-values_[0]]
    if len(values_) == 1 and "#% less " in t:
        t, values_ = t.replace("#% less ", "#% more "), [-values_[0]]
    return t, (values_ or [1.0])


def base_values(item: dict) -> dict[str, list[float]]:
    """What the base has without quality and modifiers: {"Evasion Rating": [186.0]} or {"Physical Damage": [16.0, 75.0]}. The item shows (base + added) × (1 + increased) × (1 + quality)."""
    lines = [mod_template(clean(z)) for z in counted(item) + item["runes"] + ([] if item["mods"] else item["other"])]
    out = {}
    for label, shown in item["properties"]:
        if label in ("Armour", "Evasion Rating", "Energy Shield", "Physical Damage"):
            word, both = label.removesuffix(" Rating"), label == "Physical Damage"
            added = [v for t, v in lines if t in ((f"Adds # to # {label}",) if both else (f"# to {label}", f"# to maximum {label}"))]
            more = sum(v[0] for t, v in lines if t.startswith("#% increased ") and word in t and (_LOCAL_WEAPON if both else _LOCAL_ARMOUR).fullmatch(t))
            values_ = [_decimal(x) for x in re.findall(r"\d+(?:[.,]\d+)?", shown)]
            share = max(.01, 1 + more / 100) * max(.01, 1 + (item["quality"] or 0) / 100)
            out[label] = [x / share - sum(v[i] for v in added) for i, x in enumerate(values_[:2 if both else 1])]
    return out


def more_stats(item: dict | None) -> dict[str, list[float]]:
    """All mod lines of a piece of gear that are not already part of the fixed stats (values)."""
    out: dict[str, list[float]] = {}
    if not item or slot_type(item["class"]) in ("flask", "charm", "other"):
        return out
    cl, type_ = item["class"], slot_type(item["class"])
    local_def = cl in ARMOUR_CLASSES or type_ == "offhand"
    lines = counted(item) + item["runes"]
    if not item["mods"]:
        lines += item["other"]
    for raw in lines:
        line = re.sub(r"\s+—\s+Unscalable Value$", "", clean(raw))
        if not line or line.endswith(".") or any(rx.match(line) for rx, _ in _PATTERNS) or any(rx.match(line) for rx, _ in _GLOBAL_DEF):
            continue
        t, v = mod_template(line)
        if local_def and _LOCAL_ARMOUR.fullmatch(t) or type_ == "offhand" and _LOCAL_SHIELD.fullmatch(t):
            continue  # already part of the base value of the armour
        if t in ("#% increased Attribute Requirements", "Has no Attribute Requirements"):
            continue  # “Requires” has it already
        if type_ == "weapon" and (_LOCAL_WEAPON.fullmatch(t) or cl == "Sceptres" and t == "#% increased Spirit"):  # a rune in a bow changes the Spirit of the character
            t += " (local to the weapon)"
        old = out.get(t)
        out[t] = [a + b for a, b in zip(old, v)] if old and len(old) == len(v) else (old or v if old else v)
    return out


def more_total(equip: dict) -> dict[str, list[float]]:
    t: dict[str, list[float]] = {}
    for slot in GEAR_SLOTS:
        for k, v in more_stats(equip.get(slot)).items():
            t[k] = [a + b for a, b in zip(t[k], v)] if k in t and len(t[k]) == len(v) else (t.get(k) or v)
    return t


def total(equip: dict) -> dict:
    t: dict = {}
    for slot in GEAR_SLOTS:
        for k, v in values(equip.get(slot)).items():
            if slot == "offhand" and k in WEAPON_KEYS:
                continue
            _add(t, k, v)
    one, two = (values(equip.get(s)) for s in ("weapon", "offhand"))
    if one.get("dps") and two.get("dps"):  # two weapons: the attacks alternate, so it is the average and not the sum
        t.update({k: round((one.get(k, 0) + two.get(k, 0)) / 2, 2) for k in WEAPON_KEYS if k in one or k in two})
    t["life_eq"] = t.get("life", 0) + life_per_str() * t.get("str", 0)
    return t


def life_per_str() -> int:
    """PoE 2: 1 Str = +2 Life (checked in the game)"""
    return 1 if "Giant's Blood" in allocated() else 2


# --- Weapon sets ------------------------------------------------------------------------------------

allocated = lambda: set()  # noqa: E731 - set by server.py: names of the allocated notables and keystones
passive_lines = lambda: ()  # noqa: E731 - set by server.py: what the allocated passives do that count with every weapon set


def sets_in_use(equip: dict) -> list[int]:
    return [n for n, slots in WEAPON_SETS.items() if n == 1 or any(equip.get(s) for s in slots)]


def sets_possible(equip: dict) -> int:
    return max(3 if "Manifold Master" in allocated() else 2, *sets_in_use(equip))


def in_set(equip: dict, n: int) -> dict:
    """The gear while this weapon set is active."""
    return equip if n == 1 else {**equip, "weapon": equip.get(WEAPON_SETS[n][0]), "offhand": equip.get(WEAPON_SETS[n][1])}


def with_item(now: dict, slot: str, item: dict) -> dict:
    """The gear with this item. The offhand is taken off if there is no place for it next to the new weapon."""
    new = {**now, slot: item}
    if slot == "weapon" and new.get("offhand") and not together(item, new["offhand"], new):
        new["offhand"] = None
    return new


def two_handed(item: dict | None, equip: dict) -> bool:
    if not item or item["class"] not in TWO_HANDED:
        return False
    if item["class"] not in IN_ONE_HAND:
        return True
    helmet = equip.get("helmet")
    return not ("Giant's Blood" in allocated() or helmet and "in one hand" in helmet.get("text", ""))


def beside_two_handed(main: dict, off: dict) -> bool:
    """Three passives allow something in the other hand next to a weapon that needs both."""
    names, cl = allocated(), off["class"]
    return (main["class"] == "Bows" and cl == "Wands" and "Arcane Archery" in names
            or main["class"] == "Talismans" and cl == "Sceptres" and off["rarity"] != "Unique" and "Lord of the Wilds" in names
            or main["class"] == "Staves" and cl == "Foci" and "Instruments of Power" in names)


def together(main: dict, off: dict, equip: dict) -> bool:
    """Whether what is in the other hand can stay there next to this weapon."""
    if off["class"] == "Quivers":
        return main["class"] == "Bows"
    return not two_handed(main, equip) or beside_two_handed(main, off)


def hands(item: dict, equip: dict, swap: bool = False) -> list[str]:
    """In which hand of this set the item can go, next to what is in the other one. swap: a second weapon can also replace a shield or a focus."""
    cl, main, off = item["class"], equip.get("weapon"), equip.get("offhand")
    if slot_type(cl) == "offhand":
        return ["offhand"] if not main or together(main, item, equip) else []
    if two_handed(item, equip):
        return ["weapon"]
    if main and beside_two_handed(main, item):
        return ["offhand", "weapon"] if swap else ["offhand"]
    second = main and not two_handed(main, equip) and (not off or swap or slot_type(off["class"]) == "weapon")
    if cl == "Sceptres":  # in either hand, but not in both
        if swap and second and main["class"] != "Sceptres":
            return ["offhand"] if off and off["class"] == "Sceptres" else ["offhand", "weapon"]
        return ["weapon"] if not second or main["class"] == "Sceptres" else ["offhand"] if off else ["offhand", "weapon"]
    return ["weapon", "offhand"] if second and cl in PAIRS | IN_ONE_HAND and main["class"] in PAIRS | IN_ONE_HAND | {"Spears"} else ["weapon"]  # with Giant’s Blood also one- with two-handed


TWO_HANDED_WORN, NO_BOW = "Not possible: your weapon is two-handed.", "Quiver: only usable with a bow."


def no_place(item: dict, equip: dict, n: int, hand: str) -> str:
    """Why the item cannot go into this hand of set n, next to the weapon there. Empty if it can."""
    if hand != "offhand" or slot_type(item["class"]) != "offhand" or hands(item, in_set(equip, n)):
        return ""
    return NO_BOW if item["class"] == "Quivers" else TWO_HANDED_WORN


def places(item: dict, equip: dict, every_set: bool = True, planned: list[int] = ()) -> tuple[list[tuple[int, str]], list[tuple[int, str]], list[str]]:
    """What a weapon or an offhand is compared with: ([(set, hand)], the same for what else it could replace, the slots nothing is compared with).

    It belongs to the set that has something of the same kind. If there is none, it belongs to every set it fits. What else it could replace is
    for example the focus of the other set, for a new shield. every_set=False leaves that out (not a weapon of the build).
    planned: sets the guide wants now, they count even if nothing has been recorded for them yet."""
    sets = sorted({*sets_in_use(equip), *(n for n in planned if n in WEAPON_SETS)})
    fits = [(n, h) for n in sets for h in hands(item, in_set(equip, n))]
    group = lambda cl: "Shields" if cl in SHIELDS else cl  # noqa: E731 - a targe replaces a tower shield
    kind, mine = lambda n, h: group((in_set(equip, n).get(h) or {}).get("class")), group(item["class"])  # noqa: E731
    same = [(n, h) for n, h in fits if kind(n, h) == mine or h == "offhand" and not kind(n, h) and kind(n, "weapon") == mine]
    best = same or fits or [(1, slot_type(item["class"]))]
    also = [x for n in sets for h in sorted(hands(item, in_set(equip, n), True), reverse=True) if (x := (n, h)) not in best] if every_set else []
    slot = lambda n, h: WEAPON_SETS[n][h == "offhand"]  # noqa: E731
    every = [slot(n, h) for n in range(1, sets_possible(equip) + 1) for h in hands(item, in_set(equip, n))]
    return best, also, [s for s in every if s not in {slot(*x) for x in best + also}]


need_of = lambda x: (x["slot"], x["name"], x["attr"], x["needs"])  # noqa: E731 - one requirement. All gems have the same slot


def other_sets(equip: dict, char: dict) -> list[dict]:
    """The second and third weapon set: what is different from the first one, and what you would not meet the requirements of."""
    first, out = calculate(equip, char), []
    fine = {need_of(x) for x in first["requirements"] if x["ok"]}
    for n in sets_in_use(equip)[1:]:
        b = calculate(in_set(equip, n), char)
        missing = [{**x, "slot": WEAPON_SETS[n][x["slot"] == "offhand"] if x["slot"] in ("weapon", "offhand") else x["slot"]}
                   for x in b["requirements"] if not x["ok"] and (x["slot"] in ("weapon", "offhand") or need_of(x) in fine)]
        out.append({"set": n, "attributes": b["attributes"], "resi": b["resi"], "resi_next": b["resi_next"], "life": b["life_estimated"],
                    "spirit": b["spirit_estimated"], "total": b["total"], "missing": missing,
                    "lower": [e for e in ELEMENTS if b["resi"][e]["value"] < first["resi"][e]["value"]]})
    return out


def penalty(char: dict, act: int) -> int:
    return int(char.get("resi_penalty", {}).get(str(act), -10 * (act - 1)))


def quest_bonuses(char: dict) -> dict:
    out = {e: 0 for e in ELEMENTS}
    out["spirit"] = 0
    out["life"] = 0
    out.update({a: 0 for a in ATTRS})
    there_already = (char.get("sync") or {}).get("unknown_rewards") or ()  # in the values you have entered, even if the app only learned later which one it is
    for q in char.get("quests", []):
        if q.get("done") and q.get("id") not in there_already:
            for k, v in {**(q.get("resi") or {}), **(q.get("attributes") or {})}.items():
                out[k] = out.get(k, 0) + v
            out["spirit"] += q.get("spirit", 0)
            out["life"] += q.get("life", 0)
    return out


def highest_resi(t: dict) -> dict[str, int]:
    """How high each resistance can get, with your gear and your passives."""
    more = [max_resi(z) for z in passive_lines()]
    return {e: min(HIGHEST_CAP, RESI_CAP + t.get("max_res_" + e, 0) + sum(x.get(e, 0) for x in more)) for e in ELEMENTS}


def resi_in_act(t: dict, char: dict, act: int) -> dict:
    q = quest_bonuses(char)
    extra = char.get("other_resi", {})
    pen, highest = penalty(char, act), highest_resi(t)
    out = {}
    for e in ELEMENTS:
        unc = t.get("res_" + e, 0) + q.get(e, 0) + extra.get(e, 0) + (pen if e != "chaos" else 0)
        out[e] = {"value": min(highest[e], unc), "uncapped": unc, "max": highest[e]}
    return out


_EASIER = re.compile(r"^(Equipment and Skill Gems|Martial Weapons|Equipment|Skill Gems) ha(?:ve|s) (?:(\d+)% reduced|no) Attribute Requirements$")


def easier(equip: dict) -> dict[str, int]:
    """By how much your passives and your gear lower the attribute requirements: {"gear", "martial", "gems"} in percent."""
    out = {"gear": 0, "martial": 0, "gems": 0}
    for line in [*passive_lines(), *(z for s in GEAR_SLOTS if equip.get(s) for z in effects(equip[s]))]:
        if m := _EASIER.match(line):
            for k in {"Equipment and Skill Gems": ("gear", "gems"), "Equipment": ("gear",), "Skill Gems": ("gems",), "Martial Weapons": ("martial",)}[m[1]]:
                out[k] += int(m[2] or 100)
    return out


def attributes_known(char: dict) -> bool:
    """Without the character panel the app only knows the attributes of the gear, and nearly everything would be too heavy for you."""
    return bool(char.get("sync") or char.get("base_attributes"))


def requirement(slot: str, name: str, attr: str, needs: int, has: int, less: int = 0) -> dict:
    """less: by how many percent something of yours lowers it. No source says whether the text of the item has that already, so in between it counts as met,
    and the comparison says so ("eased")."""
    low = int(needs * max(0, 100 - less) / 100 + 1e-9)
    return {"slot": slot, "name": name, "attr": attr, "needs": needs, "has": has, "ok": has >= low, "margin": has - low, **({"eased": less} if low <= has < needs else {})}


def calculate(equip: dict, char: dict) -> dict:
    t = total(equip)
    base, q_now, q_then = char.get("base_attributes", {}), quest_bonuses(char), (char.get("sync") or {}).get("quest_at_sync")
    # At the last sync the attributes from quests became part of the base, only what came after it is added. Older syncs do not say what there was
    attr = {a: base.get(a, 0) + t.get(a, 0) + q_now[a] - (0 if q_then is None else q_then.get(a, q_now[a])) for a in ATTRS}
    level, known, less = char.get("level", 1), attributes_known(char), easier(equip)
    reqs = []
    for slot in GEAR_SLOTS:
        it = equip.get(slot)
        if not it:
            continue
        martial = slot_type(it["class"]) == "weapon" and it["class"] not in CASTER
        heavy = "Giant's Blood" in allocated() and martial
        lifted = slot == "gloves" and "Way of the Stonefist" in allocated()  # “Ignore Attribute Requirements to equip Gloves”
        for a, need in it.get("requirements", {}).items():
            if a == "level":
                reqs.append(requirement(slot, it["name"], a, need, level))
            elif known and not lifted:
                reqs.append(requirement(slot, it["name"], a, need * 3 if heavy else need, attr.get(a, 0), less["gear"] + (less["martial"] if martial else 0)))
    # Skill gems have attribute requirements as well (passed on by the server as char["_gems"]).
    # Their level requirement grows with the gem and is always met in the game, so only attributes.
    highest = "Adaptive Capability" in allocated()  # “Attribute Requirements of Gems can be satisfied by your highest Attribute”
    for g in char.get("_gems", []) if known else ():
        for a, need in g.get("requirements", {}).items():
            if a in ATTRS:
                have = max(attr.values()) if highest else attr.get(a, 0)
                reqs.append(requirement("gem", g["name"], a, need, have, less["gems"]))
    act = int(char.get("act", 1))
    sync = char.get("sync") or {}
    q = quest_bonuses(char)
    gear_then = sync.get("gear_at_sync") or {}
    q_old = sync.get("quest_at_sync") or {}
    life = None
    if sync.get("life") is not None and sync.get("life_from_gear") is not None:
        # +12 Life per level-up: confirmed in the game (level 36 → 37: 862 → 874)
        life = (sync["life"] + (t["life_eq"] - sync["life_from_gear"])
                + 12 * (level - sync.get("level", level)) + (q["life"] - q_old.get("life", q["life"])) + life_per_str() * (q["str"] - q_old.get("str", q["str"])))

    def carry_on(field, delta):
        return sync[field] + delta if sync.get(field) is not None else None

    return {
        "total": t, "attributes": attr, "attributes_known": known, "requirements": reqs, "act": act,
        "resi": resi_in_act(t, char, act), "resi_next": resi_in_act(t, char, min(act + 1, LAST_ACT)),
        "life_estimated": life, "quest": q,
        "es_estimated": carry_on("es", t.get("es", 0) - gear_then.get("es", t.get("es", 0))),
        # 2 Mana for every Intelligence and 4 for every level, before increases. Passives with “increased maximum Mana” or Energy Shield make both more: the page says “estimated”
        "mana_estimated": carry_on("mana", t.get("mana", 0) - gear_then.get("mana", t.get("mana", 0)) + 2 * (attr["int"] - int(sync.get("int") or attr["int"]))
                                   + 4 * (level - sync.get("level", level))),
        "armour": carry_on("armour", t.get("armour", 0) - gear_then.get("armour", t.get("armour", 0))),  # ratings, only known from an export code
        "evasion": carry_on("evasion", t.get("evasion", 0) - gear_then.get("evasion", t.get("evasion", 0))),
        "spirit_estimated": carry_on("spirit", t.get("spirit", 0) - gear_then.get("spirit", t.get("spirit", 0))
                                      + q["spirit"] - q_old.get("spirit", q["spirit"])),
    }


DELTA_KEYS = [
    ("life_eq", "Life (incl. {0}× Str)", ""), ("es", "Energy Shield", ""), ("ward", "Runic Ward", ""), ("evasion", "Evasion", ""),
    ("armour", "Armour", ""), ("block", "Block chance", "%"), ("mana", "Mana", ""), ("spirit", "Spirit", ""), ("ms", "Movement Speed", "%"),
    ("lvl_all", "+Level all Spells", ""), ("lvl_phys", "+Level Physical Spells", ""),
    ("spell_more", "More Spell Damage", "%"), ("spell_inc", "Increased Spell Damage", "%"),
    ("extra_lightning", "Extra Lightning", "%"), ("extra_cold", "Extra Cold", "%"),
    ("extra_fire", "Extra Fire", "%"), ("extra_chaos", "Extra Chaos", "%"), ("extra_physical", "Extra Physical", "%"),
    ("cast_speed", "Cast Speed", "%"), ("crit_spell", "Spell crit", "%"),
    ("regen", "Life regeneration/s", ""), ("str", "Strength", ""), ("dex", "Dexterity", ""),
    ("int", "Intelligence", ""), ("charm_slots", "Charm slots", ""),
    ("dps", "Total weapon DPS", ""), ("dps_phys", "Physical DPS", ""), ("dps_ele", "Elemental DPS", ""),
    ("dps_chaos", "Chaos DPS", ""), ("aps", "Attacks per second", ""), ("reload", "Reload time", " s"), ("crit_weapon", "Weapon crit chance", "%"),
]
LOWER_IS_BETTER = {"reload"}  # nobody without a crossbow has one, so it is only compared between two of them
ATTR_NAME = {"str": "Str", "dex": "Dex", "int": "Int", "level": "Level"}
ELEM_NAME = {"fire": "Fire", "cold": "Cold", "lightning": "Lightning", "chaos": "Chaos"}


def category_of(item: dict) -> str:
    type_ = slot_type(item["class"])
    if type_ in ("flask", "charm"):
        return type_
    if type_ == "other":
        return "currency" if item.get("stack") or item["rarity"] == "Currency" else "other"
    return "gear"


# --- Flasks and charms ------------------------------------------------------------------------------
# The header lines (“Recovers 788 Life over 4 Seconds”, “Consumes 10 of 75 Charges”) already include all mods,
# so the app compares exactly these values. Decimal numbers come with a point or a comma.
_DECIMAL = r"(\d+(?:[.,]\d+)?)(?: \(augmented\))?"
_FC_OWN = re.compile(r"^(Recovers |Consumes |Currently has |Lasts |Right click|Can only hold|Refill at|Used when |Used automatically)")
_FC_DRAWBACK = re.compile(r"^Removes |reduced (Amount|Life|Mana) Recovered|reduced Recovery|increased Charges per use|"
                          r"reduced maximum Charges|reduced (Effect|Duration)|less ", re.I)


def _decimal(s: str) -> float:
    return float(s.replace(",", "."))


def _fc_lines(item: dict) -> tuple[list[str], list[str]]:
    """(lines with properties/effects without a mod header, mod lines). With Ctrl+C without Alt the mods are among the free lines."""
    without = lambda z: re.sub(r"\s+—\s+Unscalable Value$", "", clean(z))  # noqa: E731 - an addition of the advanced copy
    # Sentences with a full stop at the end are hints or lore (uniques), not an effect
    free = [without(z) for z in item["other"] if not clean(z).endswith(".")]
    mods = [without(z) for m in item["mods"] for z in m["lines"]]
    return free, mods


def flask_values(item: dict) -> dict:
    free, mods = _fc_lines(item)
    w = {"kind": "mana" if "Mana" in item["class"] else "life", "quantity": None, "duration": None, "per_s": None,
         "cost": None, "max": None, "uses": None, "charges_per_s": 0.0, "instant": 0,
         "quality": item.get("quality") or 0, "level": item["requirements"].get("level"), "mods": [], "drawbacks": []}
    for z in free + mods:
        if m := re.match(rf"Recovers {_DECIMAL} (?:Life|Mana) (?:over {_DECIMAL} Seconds?|instantly)", z, re.I):  # both lines if only a part of it comes at once
            w["quantity"] = (w["quantity"] or 0) + _decimal(m.group(1))
            w["duration"] = _decimal(m.group(2)) if m.group(2) else w["duration"]
        elif m := re.match(rf"Consumes {_DECIMAL} of {_DECIMAL} Charges", z):
            w["cost"], w["max"] = _decimal(m.group(1)), _decimal(m.group(2))
        elif m := re.search(r"Gains (\d+(?:[.,]\d+)?) Charges? per Second", z):
            w["charges_per_s"] += _decimal(m.group(1))
        if m := re.search(r"(\d+)% of (?:the )?Recovery (?:is )?applied Instantly", z, re.I):
            w["instant"] = int(m.group(1))
        elif re.search(r"\bInstant Recovery\b|Recovery is Instant", z, re.I):
            w["instant"] = 100
    if w["quantity"] and w["duration"]:
        w["per_s"] = round(w["quantity"] / w["duration"], 1)
    if w["cost"] and w["max"]:
        w["uses"] = int(w["max"] // w["cost"])
    rest = [z for z in (mods if mods else free) if z and not _FC_OWN.match(z)]
    w["mods"] = [z for z in rest if not _FC_DRAWBACK.search(z)]
    w["drawbacks"] = [z for z in rest if _FC_DRAWBACK.search(z)]
    return w


def charm_type(item: dict) -> str:
    for s in (item.get("base") or "", item["name"]):
        if m := re.search(r"\b([A-Z][a-z]+) Charm\b", s):
            return m.group(1) + " Charm"
    return item.get("base") or item["name"]


def charm_values(item: dict) -> dict:
    free, mods = _fc_lines(item)
    w = {"type": charm_type(item), "duration": None, "cost": None, "max": None, "uses": None, "charges_per_s": 0.0,
         "trigger": "", "effect": [], "mods": [], "drawbacks": [], "level": item["requirements"].get("level")}
    for z in free + mods:
        if m := re.match(rf"Lasts {_DECIMAL} Seconds?", z):
            w["duration"] = _decimal(m.group(1))
        elif m := re.match(rf"Consumes {_DECIMAL} of {_DECIMAL} Charges", z):
            w["cost"], w["max"] = _decimal(m.group(1)), _decimal(m.group(2))
        elif m := re.search(r"Gains (\d+(?:[.,]\d+)?) Charges? per Second", z):
            w["charges_per_s"] += _decimal(m.group(1))
        elif z.startswith("Used when ") and not w["trigger"]:
            w["trigger"] = z
    if w["cost"] and w["max"]:
        w["uses"] = int(w["max"] // w["cost"])
    # Effect = property lines in the header (e.g. “+25% to Fire Resistance”); mods = everything from the mod blocks
    w["effect"] = [z for z in free if z and not _FC_OWN.match(z) and z not in mods]
    rest = [z for z in mods if z and not _FC_OWN.match(z)]
    w["mods"] = [z for z in rest if not _FC_DRAWBACK.search(z)]
    w["drawbacks"] = [z for z in rest if _FC_DRAWBACK.search(z)]
    return w


def _fc_delta(deltas: list, key: str, label: str, a, b, unit: str = "", lower_is_better: bool = False) -> None:
    """a is 0 for an empty slot. None is a value the app cannot read."""
    if a is None or b is None or round(b - a, 2) == 0 or lower_is_better and not a:  # an empty slot has no charges and no duration that could get worse
        return
    deltas.append({"key": key, "label": label, "before": a, "after": b, "delta": round(b - a, 2),
                   "unit": unit, "lower_is_better": lower_is_better})


def _fc_compare_mods(new: list[str], old: list[str]) -> list[str]:
    """Which mods only the new or only the old item has (lines of the same kind with another number count as equal)."""
    pattern = lambda z: re.sub(r"\d+(?:[.,]\d+)?", "#", z)  # noqa: E731
    old_m, new_m = {pattern(z) for z in old}, {pattern(z) for z in new}
    return ([f"New: {z}" for z in new if pattern(z) not in old_m] + [f"Lost: {z}" for z in old if pattern(z) not in new_m])


def _fc_level(warn: list, w: dict, char: dict) -> list[dict]:
    lv = int(char.get("level", 1) or 1)
    if w.get("level") and w["level"] > lv:
        warn.append(f"Requires level {w['level']} (you: {lv}).")
        return [{"own": True, "attr": "level", "needs": w["level"], "has": lv, "text": warn[-1]}]
    return []


def compare_flask(item: dict, equip: dict, char: dict) -> list[dict]:
    new = flask_values(item)
    slot = "flask2" if new["kind"] == "mana" else "flask1"
    old_item = equip.get(slot)
    old = flask_values(old_item) if old_item and slot_type(old_item["class"]) == "flask" else None
    a = old or {}
    deltas, warn, infos = [], [], []
    resource = "Mana" if new["kind"] == "mana" else "Life"
    _fc_delta(deltas, "quantity", f"{resource} per use", a.get("quantity", 0), new["quantity"])
    _fc_delta(deltas, "duration", "Duration", a.get("duration", 0), new["duration"], " s", lower_is_better=True)
    _fc_delta(deltas, "per_s", f"{resource} per second", a.get("per_s", 0), new["per_s"])
    _fc_delta(deltas, "instant", "Recovered instantly", a.get("instant", 0), new["instant"], "%")
    _fc_delta(deltas, "cost", "Charges per use", a.get("cost", 0), new["cost"], lower_is_better=True)
    _fc_delta(deltas, "max", "Max. charges", a.get("max", 0), new["max"])
    _fc_delta(deltas, "uses", "Uses (full flask)", a.get("uses", 0), new["uses"])
    _fc_delta(deltas, "charges_per_s", "Charges per second", a.get("charges_per_s", 0), new["charges_per_s"])
    _fc_delta(deltas, "quality", "Quality", a.get("quality", 0), new["quality"], "%")
    warn += [f"Drawback: {z}" for z in new["drawbacks"]]
    infos += [f"Drawback no longer applies: {z}" for z in a.get("drawbacks", []) if z not in new["drawbacks"]]
    infos += _fc_compare_mods(new["mods"], a.get("mods", []))
    blocked = _fc_level(warn, new, char)
    return [{"slot": slot, "slot_label": SLOT_LABEL[slot], "old_name": old_item["name"] if old_item else None,
             "deltas": deltas, "resi": [], "warnings": warn, "infos": infos, "values": new, "blocked": blocked, "drawback": any(z not in a.get("drawbacks", []) for z in new["drawbacks"])}]


charm_passives = lambda: ({}, [])  # noqa: E731 - set by server.py: {notable: charm slots it gives}, [allocated ones]


def ring_slots() -> list[str]:
    """Everybody has two. One notable gives a third one, and Path of Building 2 does not count a ring in there without it either."""
    return ["ring1", "ring2", *(["ring3"] if "+1 Ring Slot" in passive_lines() else [])]


def charm_count(equip: dict, char: dict) -> dict:
    """How many charm slots the character has and where they come from. A number the player has chosen counts more."""
    known, allocated = charm_passives()
    sources = [{"kind": "gear", "name": SLOT_LABEL[s], "n": n} for s in GEAR_SLOTS if (n := values(equip.get(s)).get("charm_slots"))]
    other = [{"kind": "passive", "name": name, "n": known[name]} for name in allocated if known.get(name)]
    for it in filter(None, (equip.get(s) for s in GEAR_SLOTS)):  # instilled: the notable stands on the amulet
        for line in map(clean, [z for m in it["mods"] for z in m["lines"]] or it["other"]):  # Ctrl+C without Alt: no header line, as in values()
            name = line.removeprefix("Allocates ")
            if name != line and known.get(name) and name not in allocated:
                other.append({"kind": "passive", "name": name, "n": known[name]})
    for q in char.get("quests") or []:
        if q.get("done") and (m := re.search(r"\+(\d+) charm[ -]slots?\b", q.get("reward") or "", re.I)):  # “+1 Charm-Slot” in profiles from German versions
            other.append({"kind": "quest", "name": q["name"].split(" (")[0], "n": int(m[1])})
    rest = int(char.get("charm_slots_extra") or 0) - sum(x["n"] for x in other)  # entered by hand in old versions
    if rest > 0:
        other.append({"kind": "other", "name": "", "n": rest})
    sources += other
    found, chosen = min(len(CHARM_SLOTS), sum(x["n"] for x in sources)), char.get("charm_slots")
    return {"count": chosen or found, "found": found, "chosen": chosen, "max": len(CHARM_SLOTS), "sources": sources,
            "worn": sum(1 for s in CHARM_SLOTS if equip.get(s))}


def compare_charm(item: dict, equip: dict, char: dict) -> list[dict]:
    new = charm_values(item)
    slots = max(1, charm_count(equip, char)["count"])
    equipped = {s: equip.get(s) for s in CHARM_SLOTS}
    same = [s for s, it in equipped.items() if it and charm_type(it) == new["type"]]
    variants = []
    for slot in CHARM_SLOTS[:slots]:
        old_item = equipped[slot]
        old = charm_values(old_item) if old_item else None
        a = old or {}
        deltas, warn, infos = [], [], []
        _fc_delta(deltas, "duration", "Duration", a.get("duration", 0), new["duration"], " s")
        _fc_delta(deltas, "cost", "Charges per use", a.get("cost", 0), new["cost"], lower_is_better=True)
        _fc_delta(deltas, "max", "Max. charges", a.get("max", 0), new["max"])
        _fc_delta(deltas, "uses", "Uses (full)", a.get("uses", 0), new["uses"])
        _fc_delta(deltas, "charges_per_s", "Charges per second", a.get("charges_per_s", 0), new["charges_per_s"])
        if old and a.get("type") != new["type"]:
            infos.append(f"Different charm: {a.get('type')} → {new['type']} (different effect, values only partly comparable)")
            infos.append(f"New effect: {'; '.join(new['effect']) or '–'} · so far: {'; '.join(a.get('effect', [])) or '–'}")
        elif new["effect"] != a.get("effect", new["effect"]):
            infos.append(f"Effect: {'; '.join(a.get('effect', [])) or '–'} → {'; '.join(new['effect']) or '–'}")
        if old and new["trigger"] != a.get("trigger"):
            infos.append(f"Trigger: {new['trigger'] or '–'} (so far: {a.get('trigger') or '–'})")
        warn += [f"Drawback: {z}" for z in new["drawbacks"]]
        infos += [f"Drawback no longer applies: {z}" for z in a.get("drawbacks", []) if z not in new["drawbacks"]]
        infos += _fc_compare_mods(new["mods"], a.get("mods", []))
        others_same = [s for s in same if s != slot]
        if others_same:
            warn.append(f"You already have a {new['type']} ({', '.join(SLOT_LABEL[s] for s in others_same)}): two "
                        "identical charms trigger at the same time.")
        blocked = _fc_level(warn, new, char)
        variants.append({"slot": slot, "slot_label": SLOT_LABEL[slot], "old_name": old_item["name"] if old_item else None,
                         "deltas": deltas, "resi": [], "warnings": warn, "infos": infos, "values": new, "blocked": blocked, "drawback": any(z not in a.get("drawbacks", []) for z in new["drawbacks"]),
                         **({"effect": "; ".join(new["effect"]), "effect_before": "; ".join(a["effect"])} if old and a["type"] != new["type"] else {})})
    # matching slot first: same type, otherwise an empty slot
    variants.sort(key=lambda v: (0 if v["slot"] in same else 1 if not equipped[v["slot"]] else 2))
    return variants



NOT_CHECKED = "Attribute requirements not checked: the app does not know your attributes yet. Enter your values in the Character tab."


CHANGED_GLOVES = ("Cannot be compared: with Way of the Stonefist the gloves you wear have changed modifiers. "
                  "The text of the ones you wear shows the changed ones, the text of all others the original ones.")


def changed_gloves(item: dict | None) -> bool:
    """Way of the Stonefist: “Gloves you equip have their Base Type transformed to Fists of Stone while equipped, and their Explicit Modifiers are transformed”"""
    return bool(item) and item["class"] == "Gloves" and "Way of the Stonefist" in allocated()


def compare(item: dict, equip: dict, char: dict, vendor: bool = False) -> dict:
    """What happens if the drop is equipped instead of the current item. vendor: the item is still with the vendor."""
    category = category_of(item)
    res = {"category": category, "notes": [], "variants": []}
    if item["rarity"] == "Normal" and category == "gear":
        res["notes"].append("White base: only interesting as a crafting base.")
    if (item["sockets"] or item.get("quality")) and category == "gear" and not vendor:
        res["notes"].append("Has sockets/quality: salvage instead of selling.")
    if category == "flask":
        res["variants"] = compare_flask(item, equip, char)
        res["values"] = res["variants"][0]["values"]
        return res
    if category == "charm":
        res["variants"] = compare_charm(item, equip, char)
        res["values"] = res["variants"][0]["values"] if res["variants"] else charm_values(item)
        return res
    if category != "gear":
        return res

    type_ = slot_type(item["class"])
    cl = item["class"]
    relevant = set(char.get("relevant_weapons", []))
    if type_ == "weapon" and relevant and cl not in relevant:
        if cl == "Sceptres":
            res["notes"].append("Sceptre: one-handed weapon with Spirit, not your build’s weapon according to the guide.")
        else:
            res["notes"].append(f"{cl}: not a weapon for your build according to the guide.")
    where, also, res["other_slots"] = [(1, s) for s in (ring_slots() if type_ == "ring" else [type_])], [], []
    if type_ in ("weapon", "offhand"):
        where, also, res["other_slots"] = places(item, equip, type_ == "offhand" or not relevant or cl in relevant, char.get("_guide_sets") or [])
    if cl == "Quivers" and any(hands(item, in_set(equip, n)) for n, _ in where):  # otherwise it is said where it would go
        res["notes"].append(NO_BOW)
    if not attributes_known(char) and set(item["requirements"]) - {"level"}:
        res["notes"].append(NOT_CHECKED)
    if changed_gloves(item):
        res["notes"].append(CHANGED_GLOVES)

    for n, slot in where + also:
        now = in_set(equip, n)
        new = with_item(now, slot, item)
        old = now.get(slot)
        res["variants"].append({"slot": WEAPON_SETS[n][slot == "offhand"] if slot in ("weapon", "offhand") else slot, "slot_label": set_label(n, slot),
                                "old_name": old["name"] if old else None, **({"also": True} if (n, slot) in also else {}), **change(now, new, char, n, {slot})})
        if why := no_place(item, equip, n, slot):  # the first thing to know, whatever else is missing
            va = res["variants"][-1]
            va.update(impossible=True, warnings=[why, *va["warnings"]], blocked=[{"own": True, "slot": slot, "name": item["name"], "attr": "place", "needs": 0, "has": 0, "text": why}, *va["blocked"]])
        if changed_gloves(item):  # only whether you can wear them is certain
            va = res["variants"][-1]
            own = [b for b in va["blocked"] if b["own"]]
            va.update(incomparable=True, deltas=[], resi=[], more=[], blocked=own, warnings=[b["text"] for b in own])
    return res


def set_label(n: int, slot: str) -> str:
    return SLOT_LABEL[WEAPON_SETS[n][slot == "offhand"] if slot in ("weapon", "offhand") else slot]


def change(now: dict, new: dict, char: dict, n: int, own: set[str]) -> dict:
    """What is different with the new gear. n: the weapon set that both belong to, own: the slots of the new items."""
    before, after, level = calculate(now, char), calculate(new, char), char.get("level", 1)
    deltas = []
    for k, label, unit in DELTA_KEYS:
        a, b = before["total"].get(k, 0), after["total"].get(k, 0)
        if round(b - a, 2) != 0 and (k not in LOWER_IS_BETTER or a and b):
            deltas.append({"key": k, "label": label.format(life_per_str()), "before": a, "after": b,
                           "delta": round(b - a, 2), "unit": unit, **({"lower_is_better": True} if k in LOWER_IS_BETTER else {})})
    resi = []
    for act_key, act in (("resi", before["act"]), ("resi_next", before["act"] + 1)):
        for e in ELEMENTS if act <= LAST_ACT else ():
            a, b = before[act_key][e]["value"], after[act_key][e]["value"]
            ua, ub = before[act_key][e]["uncapped"], after[act_key][e]["uncapped"]
            if (ua, a) != (ub, b):  # a higher maximum changes only what counts
                resi.append({"act": act, "element": e, "name": ELEM_NAME[e], "before": a, "after": b,
                             "uncapped_before": ua, "uncapped_after": ub})
    warn, blocked = [], []  # blocked: the same as data, for the short answer above the comparison
    old_ok = {need_of(x) for x in before["requirements"] if x["ok"]}
    for x in after["requirements"]:
        if x["ok"]:
            if x.get("eased") and x["slot"] in own:
                warn.append(f"Requires {x['needs']} {ATTR_NAME[x['attr']]}, you would have {x['has']}. Something of yours lowers requirements by {x['eased']}%, so it should fit.")
            continue
        if x["slot"] in own:
            if x["attr"] == "level":
                warn.append(f"Requires level {x['needs']} (you: {level}).")
            else:
                warn.append(f"Requires {x['needs']} {ATTR_NAME[x['attr']]}, you would only have {x['has']}.")
        elif need_of(x) in old_ok:
            warn.append(f"{ATTR_NAME[x['attr']]} trap: {set_label(n, x['slot'])} ({x['name']}) requires "
                        f"{x['needs']}, you would only have {x['has']} left.")
        else:
            continue
        blocked.append({"own": x["slot"] in own, "slot": x["slot"], "name": x["name"], "attr": x["attr"], "needs": x["needs"], "has": level if x["attr"] == "level" else x["has"], "text": warn[-1]})
    c_before, c_after = charm_count(now, char), charm_count(new, char)  # not only belts: runes, idols and instilled amulets give slots as well
    slots_new = max(0, c_before["count"] + c_after["found"] - c_before["found"])
    if slots_new < c_before["count"] and c_before["worn"] > slots_new:
        warn.append(f"Charm slots: only {slots_new}, you are using {c_before['worn']} charms.")
    w_before, w_after = more_total(now), more_total(new)
    more = [{"label": k.replace("#", "x"), "before": w_before.get(k, [0] * len(w_after.get(k, [0]))),
             "after": w_after.get(k, [0] * len(w_before.get(k, [0])))}
            for k in sorted(set(w_before) | set(w_after)) if w_before.get(k) != w_after.get(k)]
    return {"deltas": deltas, "resi": resi, "warnings": warn, "more": more, "blocked": sorted(blocked, key=lambda b: not b["own"])}


def pairs(item: dict, equip: dict, char: dict, others: list[tuple[dict, str]], most: int = 3) -> list[dict] | None:
    """Instead of a two-handed weapon: the item together with one the player has already, [(item, where it is)]. Only for the AI.

    None if the item has nothing to do with this, an empty list if there is no partner for it."""
    relevant, off_type = set(char.get("relevant_weapons", [])), slot_type(item["class"]) == "offhand"
    sets = [n for n in sets_in_use(equip) if two_handed(w := in_set(equip, n).get("weapon"), in_set(equip, n)) and not beside_two_handed(w, item)]
    if not sets or item["class"] == "Quivers" or not off_type and (slot_type(item["class"]) != "weapon" or two_handed(item, equip) or relevant and item["class"] not in relevant):
        return None
    out = []
    for other, place in sorted(others, key=lambda x: -(x[0]["requirements"].get("level") or 0)):
        if slot_type(other["class"]) not in ("weapon", "offhand"):
            continue
        for main, off in ((item, other), (other, item)):
            empty = {**equip, "weapon": main, "offhand": None}
            if slot_type(main["class"]) == "weapon" and not two_handed(main, equip) and "offhand" in hands(off, empty) and not (relevant and main["class"] not in relevant):
                out += [{"with": other["name"], "place": place, "slot_label": set_label(n, "weapon"), "old_name": in_set(equip, n)["weapon"]["name"],
                         **change(in_set(equip, n), {**in_set(equip, n), "weapon": main, "offhand": off}, char, n, {"weapon", "offhand"})} for n in sets]
                break
    if not out and off_type and any(hands(item, in_set(equip, n)) for n in sets_in_use(equip)):
        return None  # it has its place in another set
    return out[:most]


def comparison_text(item: dict, v: dict, together: list[dict] | None = None) -> str:
    """Short version for the prompt of the AI. together: what pairs() has found."""
    out = [f"Category: {v['category']}"] + [f"Note: {h}" for h in v["notes"]]
    if together == []:
        out.append("Note: Only a one-handed weapon and an offhand together can replace the two-handed weapon. The player has no partner for this item "
                   "among the kept items and the new ones.")
    for var in v["variants"] + (together or []):  # ai.allowed_verdicts() looks for these two beginnings
        out.append(f"As a pair with “{var['with']}” ({var['place']}) instead of {var['slot_label']} ({var['old_name']}), both have to be equipped:" if "with" in var else
                   f"Instead of {var['slot_label']} ({var['old_name'] or 'empty'}):")
        for d in var["deltas"]:
            out.append(f"  {d['label']}: {d['before']:g} -> {d['after']:g} ({d['delta']:+g}{d['unit']})"
                       + (" (lower is better)" if d.get("lower_is_better") else ""))
        for i in var.get("infos", []):
            out.append(f"  {i}")
        if var.get("more"):
            out.append("  Other values (sum of all equipped items; whether they matter depends on the build):")
            fmt = lambda xs: "–".join(f"{x:g}" for x in xs)  # noqa: E731
            for x in var["more"]:
                out.append(f"    {x['label']}: {fmt(x['before'])} -> {fmt(x['after'])}")
        for r in var["resi"]:
            out.append(f"  {r['name']} Resistance {in_act(r['act'])}: {r['before']} -> {r['after']} "
                       f"(uncapped {r['uncapped_before']} -> {r['uncapped_after']})")
        for w in var["warnings"]:
            out.append(f"  WARNING: {w}")
    return "\n".join(out)
