# -*- coding: utf-8 -*-
"""Reads PoE 2 item texts (Ctrl+C / Ctrl+Alt+C) and calculates values for the Armory.

Everything here is plain arithmetic without AI: totals, resistances per act, attribute requirements,
comparison of a drop with the equipped item.
"""
from __future__ import annotations

import re

SEP = "--------"
_RANGE = re.compile(r"(?<=[\d.,])\(-?[\d.,]+--?[\d.,]+\)")
_FLAGS = re.compile(r"\s*\((?:augmented|unmet|rune|enchant)\)", re.I)
_MOD_HDR = re.compile(
    r'^\{\s*(?P<kind>[A-Za-z ]*?Modifier)\s*(?:"(?P<name>[^"]*)")?\s*'
    r"(?:\(Tier:\s*(?P<tier>\d+)\))?\s*(?:\u2014\s*(?P<tags>[^}]*?))?\s*\}$"
)
_FLAG_LINES = {"Fractured Item", "Corrupted", "Mirrored", "Unidentified", "Sanctified"}

GEAR_SLOTS = ["weapon", "offhand", "helmet", "body", "gloves", "boots", "belt", "amulet", "ring1", "ring2"]
SLOT_LABEL = {
    "weapon": "Waffe", "offhand": "Offhand", "helmet": "Helm", "body": "Brust", "gloves": "Handschuhe",
    "boots": "Stiefel", "belt": "Gürtel", "amulet": "Amulett", "ring1": "Ring 1", "ring2": "Ring 2",
    "flask1": "Lebens-Flask", "flask2": "Mana-Flask", "charm1": "Charm 1", "charm2": "Charm 2", "charm3": "Charm 3",
    "gem": "Skill-Gem",
}
ARMOUR_CLASSES = {"Helmets", "Body Armours", "Gloves", "Boots"}
SLOT_FOR_CLASS = {
    "Helmets": "helmet", "Body Armours": "body", "Gloves": "gloves", "Boots": "boots", "Belts": "belt",
    "Amulets": "amulet", "Rings": "ring", "Foci": "offhand", "Shields": "offhand", "Tower Shields": "offhand",
    "Bucklers": "offhand", "Quivers": "offhand", "Life Flasks": "flask", "Mana Flasks": "flask", "Charms": "charm",
}
TWO_HANDED = {"Staves", "Quarterstaves", "Bows", "Crossbows", "Talismans", "Two Hand Maces", "Two Hand Swords", "Two Hand Axes"}
_WEAPON_WORDS = ("Staves", "Wands", "Sceptres", "Quarterstaves", "Bows", "Crossbows", "Talismans", "Spears",
                 "Maces", "Swords", "Axes", "Flails", "Daggers", "Claws", "Traps")
ELEMENTS = ("fire", "cold", "lightning", "chaos")
ATTRS = ("str", "dex", "int")
_ATTR_KEY = {"Strength": "str", "Dexterity": "dex", "Intelligence": "int"}
_RES_KEY = {"Fire": "fire", "Cold": "cold", "Lightning": "lightning", "Chaos": "chaos"}
RESI_CAP = 75


def slot_type(class_: str) -> str:
    if class_ in SLOT_FOR_CLASS:
        return SLOT_FOR_CLASS[class_]
    if any(w in class_ for w in _WEAPON_WORDS):
        return "weapon"
    return "sonstiges"


def _num(s: str) -> float:
    m = re.search(r"-?\d+(?:[.,]\d+)?", s or "")
    return float(m.group(0).replace(",", ".")) if m else 0.0


def clean(line: str) -> str:
    return _FLAGS.sub("", _RANGE.sub("", line)).strip()


# Market (trade between players): the copy button of the market appends the price note, e.g. “Note: ~b/o 1 exalted”.
MARKET_CURRENCY = {
    "transmute": "Orb of Transmutation", "aug": "Orb of Augmentation", "alch": "Orb of Alchemy", "regal": "Regal Orb",
    "exalted": "Exalted Orb", "chaos": "Chaos Orb", "vaal": "Vaal Orb", "annul": "Orb of Annulment",
    "divine": "Divine Orb", "mirror": "Mirror of Kalandra",
}


def read_price(note: str) -> dict | None:
    """“~b/o 1 exalted” / “~price 0.5 divine” / “~b/o 1/2 divine” → amount and currency."""
    m = re.match(r"^~(b/o|price)\s+(\d+(?:[.,]\d+)?)(?:/(\d+))?\s+(.+?)\s*$", (note or "").strip(), re.I)
    if not m:
        return None
    amount = _decimal(m.group(2)) / (int(m.group(3)) if m.group(3) else 1)
    short = m.group(4).lower()
    return {"art": m.group(1).lower(), "menge": round(amount, 3), "kurz": short, "name": MARKET_CURRENCY.get(short), "roh": note.strip()}


def parse(text: str) -> dict | None:
    """Takes a copied item text apart. Returns None if it is not a PoE item text."""
    text = (text or "").replace("\r\n", "\n").strip()
    if not re.match(r"^(Item Class|Gegenstandsklasse):", text):
        return None
    sections, cur = [], []
    for line in text.split("\n"):
        if line.strip() == SEP:
            sections.append(cur)
            cur = []
        else:
            cur.append(line.rstrip())
    sections.append(cur)

    item = {
        "klasse": "", "seltenheit": "", "name": "", "basis": "", "ilvl": None, "qualitaet": None,
        "anforderungen": {}, "sockel": 0, "eigenschaften": [], "skills": [], "runen": [], "mods": [],
        "flags": [], "stack": None, "sonstiges": [], "text": text, "preis": None,
    }
    names = []
    for line in (l.strip() for l in sections[0] if l.strip()):
        if line.startswith(("Item Class:", "Gegenstandsklasse:")):
            item["klasse"] = line.split(":", 1)[1].strip()
        elif line.startswith(("Rarity:", "Seltenheit:")):
            item["seltenheit"] = line.split(":", 1)[1].strip()
        else:
            names.append(line)
    if item["seltenheit"] in ("Rare", "Unique") and len(names) >= 2:
        item["name"], item["basis"] = names[0], names[1]
    else:
        item["name"] = names[0] if names else "?"
        item["basis"] = item["name"] if item["seltenheit"] == "Normal" else ""

    for sec in sections[1:]:
        mod = None
        for raw in sec:
            line = raw.strip()
            if not line:
                continue
            m = _MOD_HDR.match(line)
            if m:
                header_kind = m.group("kind").lower()
                kind = ("implicit" if "implicit" in header_kind else "prefix" if "prefix" in header_kind
                        else "suffix" if "suffix" in header_kind else "unique" if "unique" in header_kind else "mod")
                mod = {
                    "art": kind,
                    "flags": [f for f in ("fractured", "desecrated", "crafted") if f in header_kind],
                    "name": m.group("name") or "",
                    "tier": int(m.group("tier")) if m.group("tier") else None,
                    "tags": (m.group("tags") or "").strip(),
                    "zeilen": [],
                }
                item["mods"].append(mod)
                continue
            if mod is not None:
                mod["zeilen"].append(line)
                continue
            if line.startswith("Requires:"):
                req = _FLAGS.sub("", line)
                lv = re.search(r"Level (\d+)", req)
                if lv:
                    item["anforderungen"]["level"] = int(lv.group(1))
                for n, a in re.findall(r"(\d+) (Str|Dex|Int)\b", req):
                    item["anforderungen"][a.lower()] = int(n)
            elif line.startswith("Sockets:"):
                item["sockel"] = len(line.split(":", 1)[1].split())
            elif line.startswith("Item Level:"):
                item["ilvl"] = int(_num(line))
            elif line.startswith("Quality:"):
                item["qualitaet"] = int(_num(line))
            elif line.startswith("Stack Size:"):
                item["stack"] = line.split(":", 1)[1].strip()
            elif line.startswith("Grants Skill:"):
                item["skills"].append(line.split(":", 1)[1].strip())
            elif line.endswith("(rune)"):
                item["runen"].append(line[: -len("(rune)")].strip())
            elif line in _FLAG_LINES:
                item["flags"].append(line)
            elif line.startswith("Note:"):
                item["preis"] = read_price(line.split(":", 1)[1])
            elif re.match(r"^[A-Z][A-Za-z ]+: \S", line):
                label, val = line.split(":", 1)
                item["eigenschaften"].append([label.strip(), val.strip()])
            else:
                item["sonstiges"].append(line)
    item["icon_namen"] = icon_names(item)
    return item


def icon_names(item: dict) -> list[str]:
    """Names under which the wiki has an inventory icon (the most likely one first)."""
    rarity, name, base = item["seltenheit"], item["name"], item["basis"]
    if rarity == "Unique":
        return [n for n in (name, base) if n]
    if rarity == "Rare":
        return [base] if base else [name]
    if rarity != "Magic":
        return [name]
    candidates = []
    rest = name
    for m in item["mods"]:
        if m["art"] == "prefix" and m["name"] and rest.startswith(m["name"] + " "):
            rest = rest[len(m["name"]) + 1:]
        if m["art"] == "suffix" and m["name"] and rest.endswith(" " + m["name"]):
            rest = rest[: -len(m["name"]) - 1]
    if rest != name:
        candidates.append(rest)
    else:  # Ctrl+C without Alt: no names of mods, so guess
        without_suffix = re.sub(r" of [A-Z].*$", "", name)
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
    (r"^(\d+)% more Spell Damage$", lambda m, w: _add(w, "spell_more", int(m[1]))),
    (r"^Gain (\d+)% of Damage as Extra (Lightning|Cold|Fire|Chaos|Physical) Damage$",
     lambda m, w: _add(w, "extra_" + m[2].lower(), int(m[1]))),
    (r"^(\d+)% increased Cast Speed$", lambda m, w: _add(w, "cast_speed", int(m[1]))),
    (r"^(\d+)% increased Critical Hit Chance for Spells$", lambda m, w: _add(w, "crit_spell", int(m[1]))),
    (r"^([\d.,]+) Life Regeneration per second$", lambda m, w: _add(w, "regen", _num(m[1]))),
    (r"^Has (\d+) Charm Slots?$", lambda m, w: _add(w, "charm_slots", int(m[1]))),
]]
# On armour these mods are local and already part of the base value; only elsewhere they count globally.
_GLOBAL_DEF = [(re.compile(rx), k) for rx, k in [
    (r"^([+-]?\d+) to maximum Energy Shield$", "es"),
    (r"^([+-]?\d+) to Evasion Rating$", "evasion"),
    (r"^([+-]?\d+) to Armour$", "armour"),
]]


def values(item: dict | None) -> dict:
    """Numbers an item adds to the character (flasks, charms and currency do not count)."""
    w: dict = {}
    if not item:
        return w
    cl = item["klasse"]
    type_ = slot_type(cl)
    if type_ in ("flask", "charm", "sonstiges"):
        return w
    local = cl in ARMOUR_CLASSES or type_ == "offhand"
    if local:
        for label, val in item["eigenschaften"]:
            key = {"Armour": "armour", "Evasion Rating": "evasion", "Energy Shield": "es"}.get(label)
            if key:
                w[key] = int(_num(val))
    if cl == "Sceptres":
        for label, val in item["eigenschaften"]:
            if label == "Spirit":
                w["spirit"] = w.get("spirit", 0) + int(_num(val))
    if type_ == "weapon":
        w.update({k: v for k, v in weapon_values(item).items() if v})
    lines = [l for m in item["mods"] for l in m["zeilen"]] + item["runen"]
    if not item["mods"]:
        lines += item["sonstiges"]  # Ctrl+C without Alt: the mods have no header line
    for raw in lines:
        line = clean(raw)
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


WEAPON_KEYS = ("dps", "dps_phys", "dps_ele", "dps_chaos", "aps", "crit_waffe")


def weapon_values(item: dict) -> dict:
    """Damage of an attack weapon from its properties (they already include the local mods). Caster weapons have none."""
    phys = ele = chaos = 0.0
    aps = crit = 0.0
    for label, val in item.get("eigenschaften", []):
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
    if not aps or not (phys or ele or chaos):
        return {}
    return {"dps_phys": round(phys * aps, 1), "dps_ele": round(ele * aps, 1), "dps_chaos": round(chaos * aps, 1),
            "dps": round((phys + ele + chaos) * aps, 1), "aps": round(aps, 2), "crit_waffe": round(crit, 2)}


# --- More stats: every mod line that is not a fixed stat, added up by its pattern ---------------------
_NUMBER_RX = re.compile(r"[+-]?\d+(?:[.,]\d+)?")
_LOCAL_ARMOUR = re.compile(r"(increased|reduced) (Armour|Evasion Rating|Energy Shield|Armour and Evasion|Armour and Energy Shield|"
                           r"Evasion and Energy Shield|Armour, Evasion and Energy Shield)$|to (maximum Energy Shield|Evasion Rating|Armour)$")
_LOCAL_WEAPON = re.compile(r"^Adds # to # .*Damage$|increased Physical Damage$|increased Attack Speed$|to Critical Hit Chance$|"
                           r"increased Critical Hit Chance$|to Accuracy Rating$|increased Critical Damage Bonus$|to Critical Damage Bonus$")


def mod_template(line: str) -> tuple[str, list[float]]:
    """“12% reduced Mana Cost” → (“#% increased Mana Cost”, [-12]). Without a number: (line, [1])."""
    values_ = [_decimal(x) for x in _NUMBER_RX.findall(line)]
    t = _NUMBER_RX.sub("#", line)
    if len(values_) == 1 and "#% reduced " in t:
        t, values_ = t.replace("#% reduced ", "#% increased "), [-values_[0]]
    if len(values_) == 1 and "#% less " in t:
        t, values_ = t.replace("#% less ", "#% more "), [-values_[0]]
    return t, (values_ or [1.0])


def more_stats(item: dict | None) -> dict[str, list[float]]:
    """All mod lines of a piece of gear that are not already part of the fixed stats (werte)."""
    out: dict[str, list[float]] = {}
    if not item or slot_type(item["klasse"]) in ("flask", "charm", "sonstiges"):
        return out
    cl, type_ = item["klasse"], slot_type(item["klasse"])
    local_def = cl in ARMOUR_CLASSES or type_ == "offhand"
    lines = [l for m in item["mods"] for l in m["zeilen"]] + item["runen"]
    if not item["mods"]:
        lines += item["sonstiges"]
    for raw in lines:
        line = re.sub(r"\s+—\s+Unscalable Value$", "", clean(raw))
        if not line or line.endswith(".") or any(rx.match(line) for rx, _ in _PATTERNS) or any(rx.match(line) for rx, _ in _GLOBAL_DEF):
            continue
        t, v = mod_template(line)
        if local_def and _LOCAL_ARMOUR.search(t):
            continue  # already part of the base value of the armour
        if type_ == "weapon" and _LOCAL_WEAPON.search(t):
            t += " (lokal auf der Waffe)"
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
                continue  # second one-handed weapon: attacks alternate, its DPS does not add up
            _add(t, k, v)
    t["life_eq"] = t.get("life", 0) + 2 * t.get("str", 0)  # PoE 2: 1 Str = +2 Life (checked in the game)
    return t


def penalty(char: dict, act: int) -> int:
    return int(char.get("resi_malus", {}).get(str(act), -10 * (act - 1)))


def quest_bonuses(char: dict) -> dict:
    out = {e: 0 for e in ELEMENTS}
    out["spirit"] = 0
    out["life"] = 0
    for q in char.get("quests", []):
        if q.get("erledigt"):
            for k, v in (q.get("resi") or {}).items():
                out[k] = out.get(k, 0) + v
            out["spirit"] += q.get("spirit", 0)
            out["life"] += q.get("leben", 0)
    return out


def resi_in_act(t: dict, char: dict, act: int) -> dict:
    q = quest_bonuses(char)
    extra = char.get("sonstige_resi", {})
    pen = penalty(char, act)
    out = {}
    for e in ELEMENTS:
        unc = t.get("res_" + e, 0) + q.get(e, 0) + extra.get(e, 0) + (pen if e != "chaos" else 0)
        out[e] = {"wert": min(RESI_CAP, unc), "ungekappt": unc}
    return out


def calculate(equip: dict, char: dict) -> dict:
    t = total(equip)
    base = char.get("basis_attribute", {})
    attr = {a: base.get(a, 0) + t.get(a, 0) for a in ATTRS}
    level = char.get("level", 1)
    reqs = []
    for slot in GEAR_SLOTS:
        it = equip.get(slot)
        if not it:
            continue
        for a, need in it.get("anforderungen", {}).items():
            have = level if a == "level" else attr.get(a, 0)
            reqs.append({"slot": slot, "name": it["name"], "attr": a, "braucht": need, "hat": have,
                         "ok": have >= need, "marge": have - need})
    # Skill gems have attribute requirements as well (passed on by the server as char["_gems"]).
    # Their level requirement grows with the gem and is always met in the game, so only attributes.
    for g in char.get("_gems", []):
        for a, need in g.get("anforderungen", {}).items():
            if a in ATTRS:
                have = attr.get(a, 0)
                reqs.append({"slot": "gem", "name": g["name"], "attr": a, "braucht": need, "hat": have,
                             "ok": have >= need, "marge": have - need})
    act = int(char.get("akt", 1))
    sync = char.get("abgleich") or {}
    q = quest_bonuses(char)
    gear_then = sync.get("ausruestung_bei_abgleich") or {}
    q_old = sync.get("quest_bei_abgleich") or {}
    life = None
    if sync.get("leben") is not None and sync.get("leben_aus_ausruestung") is not None:
        # +12 Life per level-up: confirmed in the game (level 36 → 37: 862 → 874)
        life = (sync["leben"] + (t["life_eq"] - sync["leben_aus_ausruestung"])
                + 12 * (level - sync.get("level", level)) + (q["life"] - q_old.get("life", q["life"])))

    def carry_on(field, delta):
        return sync[field] + delta if sync.get(field) is not None else None

    return {
        "summe": t, "attribute": attr, "anforderungen": reqs, "akt": act,
        "resi": resi_in_act(t, char, act), "resi_naechster": resi_in_act(t, char, act + 1),
        "leben_geschaetzt": life, "quest": q,
        "es_geschaetzt": carry_on("es", t.get("es", 0) - gear_then.get("es", t.get("es", 0))),
        "mana_geschaetzt": carry_on("mana", t.get("mana", 0) - gear_then.get("mana", t.get("mana", 0))),
        "spirit_geschaetzt": carry_on("spirit", t.get("spirit", 0) - gear_then.get("spirit", t.get("spirit", 0))
                                      + q["spirit"] - q_old.get("spirit", q["spirit"])),
    }


DELTA_KEYS = [
    ("life_eq", "Leben (inkl. 2× Str)", ""), ("es", "Energy Shield", ""), ("evasion", "Evasion", ""),
    ("armour", "Armour", ""), ("mana", "Mana", ""), ("spirit", "Spirit", ""), ("ms", "Movement Speed", "%"),
    ("lvl_all", "+Level alle Spells", ""), ("lvl_phys", "+Level Physical Spells", ""),
    ("spell_more", "More Spell Damage", "%"), ("spell_inc", "Increased Spell Damage", "%"),
    ("extra_lightning", "Extra Lightning", "%"), ("extra_cold", "Extra Cold", "%"),
    ("extra_fire", "Extra Fire", "%"), ("cast_speed", "Cast Speed", "%"), ("crit_spell", "Spell-Crit", "%"),
    ("regen", "Leben-Regeneration/s", ""), ("str", "Stärke", ""), ("dex", "Geschick", ""),
    ("int", "Intelligenz", ""), ("charm_slots", "Charm-Slots", ""),
    ("dps", "Waffen-DPS gesamt", ""), ("dps_phys", "Physischer DPS", ""), ("dps_ele", "Elementar-DPS", ""),
    ("dps_chaos", "Chaos-DPS", ""), ("aps", "Angriffe pro Sekunde", ""), ("crit_waffe", "Krit-Chance der Waffe", "%"),
]
ATTR_NAME = {"str": "Str", "dex": "Dex", "int": "Int", "level": "Level"}
ELEM_NAME = {"fire": "Feuer", "cold": "Kälte", "lightning": "Blitz", "chaos": "Chaos"}


def category_of(item: dict) -> str:
    type_ = slot_type(item["klasse"])
    if type_ in ("flask", "charm"):
        return type_
    if type_ == "sonstiges":
        return "waehrung" if item.get("stack") or item["seltenheit"] == "Currency" else "sonstiges"
    return "ausruestung"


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
    free = [without(z) for z in item["sonstiges"] if not clean(z).endswith(".")]
    mods = [without(z) for m in item["mods"] for z in m["zeilen"]]
    return free, mods


def flask_values(item: dict) -> dict:
    free, mods = _fc_lines(item)
    w = {"art": "mana" if "Mana" in item["klasse"] else "life", "menge": None, "dauer": None, "pro_sek": None,
         "verbrauch": None, "max": None, "nutzungen": None, "laden_pro_sek": 0.0, "sofort": 0,
         "qualitaet": item.get("qualitaet") or 0, "level": item["anforderungen"].get("level"), "mods": [], "nachteile": []}
    for z in free + mods:
        if m := re.match(rf"Recovers {_DECIMAL} (Life|Mana) over {_DECIMAL} Seconds?", z):
            w["menge"], w["dauer"] = _decimal(m.group(1)), _decimal(m.group(3))
        elif m := re.match(rf"Consumes {_DECIMAL} of {_DECIMAL} Charges", z):
            w["verbrauch"], w["max"] = _decimal(m.group(1)), _decimal(m.group(2))
        elif m := re.search(r"Gains (\d+(?:[.,]\d+)?) Charges? per Second", z):
            w["laden_pro_sek"] += _decimal(m.group(1))
        if m := re.search(r"(\d+)% of (?:the )?Recovery (?:is )?applied Instantly", z, re.I):
            w["sofort"] = int(m.group(1))
        elif re.search(r"\bInstant Recovery\b|Recovery is Instant", z, re.I):
            w["sofort"] = 100
    if w["menge"] and w["dauer"]:
        w["pro_sek"] = round(w["menge"] / w["dauer"], 1)
    if w["verbrauch"] and w["max"]:
        w["nutzungen"] = int(w["max"] // w["verbrauch"])
    rest = [z for z in (mods if mods else free) if z and not _FC_OWN.match(z)]
    w["mods"] = [z for z in rest if not _FC_DRAWBACK.search(z)]
    w["nachteile"] = [z for z in rest if _FC_DRAWBACK.search(z)]
    return w


def charm_type(item: dict) -> str:
    for s in (item.get("basis") or "", item["name"]):
        if m := re.search(r"\b([A-Z][a-z]+) Charm\b", s):
            return m.group(1) + " Charm"
    return item.get("basis") or item["name"]


def charm_values(item: dict) -> dict:
    free, mods = _fc_lines(item)
    w = {"typ": charm_type(item), "dauer": None, "verbrauch": None, "max": None, "nutzungen": None, "laden_pro_sek": 0.0,
         "ausloeser": "", "wirkung": [], "mods": [], "nachteile": [], "level": item["anforderungen"].get("level")}
    for z in free + mods:
        if m := re.match(rf"Lasts {_DECIMAL} Seconds?", z):
            w["dauer"] = _decimal(m.group(1))
        elif m := re.match(rf"Consumes {_DECIMAL} of {_DECIMAL} Charges", z):
            w["verbrauch"], w["max"] = _decimal(m.group(1)), _decimal(m.group(2))
        elif m := re.search(r"Gains (\d+(?:[.,]\d+)?) Charges? per Second", z):
            w["laden_pro_sek"] += _decimal(m.group(1))
        elif z.startswith("Used when ") and not w["ausloeser"]:
            w["ausloeser"] = z
    if w["verbrauch"] and w["max"]:
        w["nutzungen"] = int(w["max"] // w["verbrauch"])
    # Effect = property lines in the header (e.g. “+25% to Fire Resistance”); mods = everything from the mod blocks
    w["wirkung"] = [z for z in free if z and not _FC_OWN.match(z) and z not in mods]
    rest = [z for z in mods if z and not _FC_OWN.match(z)]
    w["mods"] = [z for z in rest if not _FC_DRAWBACK.search(z)]
    w["nachteile"] = [z for z in rest if _FC_DRAWBACK.search(z)]
    return w


def _fc_delta(deltas: list, key: str, label: str, a, b, unit: str = "", lower_is_better: bool = False) -> None:
    if a is None and b is None:
        return
    a, b = a or 0, b or 0
    if round(b - a, 2) != 0:
        deltas.append({"key": key, "label": label, "vorher": a, "nachher": b, "delta": round(b - a, 2),
                       "einheit": unit, "niedriger_besser": lower_is_better})


def _fc_compare_mods(new: list[str], old: list[str]) -> list[str]:
    """Which mods only the new or only the old item has (lines of the same kind with another number count as equal)."""
    pattern = lambda z: re.sub(r"\d+(?:[.,]\d+)?", "#", z)  # noqa: E731
    old_m, new_m = {pattern(z) for z in old}, {pattern(z) for z in new}
    return ([f"Neu: {z}" for z in new if pattern(z) not in old_m] + [f"Fällt weg: {z}" for z in old if pattern(z) not in new_m])


def _fc_level(warn: list, w: dict, char: dict) -> None:
    lv = int(char.get("level", 1) or 1)
    if w.get("level") and w["level"] > lv:
        warn.append(f"Braucht Level {w['level']} (du: {lv}).")


def compare_flask(item: dict, equip: dict, char: dict) -> list[dict]:
    new = flask_values(item)
    slot = "flask2" if new["art"] == "mana" else "flask1"
    old_item = equip.get(slot)
    old = flask_values(old_item) if old_item and slot_type(old_item["klasse"]) == "flask" else None
    a = old or {}
    deltas, warn, infos = [], [], []
    resource = "Mana" if new["art"] == "mana" else "Leben"
    _fc_delta(deltas, "menge", f"{resource} pro Nutzung", a.get("menge"), new["menge"])
    _fc_delta(deltas, "dauer", "Dauer", a.get("dauer"), new["dauer"], " s", lower_is_better=True)
    _fc_delta(deltas, "pro_sek", f"{resource} pro Sekunde", a.get("pro_sek"), new["pro_sek"])
    _fc_delta(deltas, "sofort", "Sofort erholt", a.get("sofort"), new["sofort"], "%")
    _fc_delta(deltas, "verbrauch", "Ladungen pro Nutzung", a.get("verbrauch"), new["verbrauch"], lower_is_better=True)
    _fc_delta(deltas, "max", "Max. Ladungen", a.get("max"), new["max"])
    _fc_delta(deltas, "nutzungen", "Nutzungen (volle Flask)", a.get("nutzungen"), new["nutzungen"])
    _fc_delta(deltas, "laden_pro_sek", "Ladungen pro Sekunde", a.get("laden_pro_sek"), new["laden_pro_sek"])
    _fc_delta(deltas, "qualitaet", "Qualität", a.get("qualitaet"), new["qualitaet"], "%")
    warn += [f"Nachteil: {z}" for z in new["nachteile"]]
    infos += [f"Nachteil fällt weg: {z}" for z in a.get("nachteile", []) if z not in new["nachteile"]]
    infos += _fc_compare_mods(new["mods"], a.get("mods", []))
    _fc_level(warn, new, char)
    return [{"slot": slot, "slot_label": SLOT_LABEL[slot], "alt_name": old_item["name"] if old_item else None,
             "deltas": deltas, "resi": [], "warnungen": warn, "infos": infos, "werte": new}]


def compare_charm(item: dict, equip: dict, char: dict) -> list[dict]:
    new = charm_values(item)
    belt = equip.get("belt")
    slots = (values(belt).get("charm_slots", 0) if belt else 0) + int(char.get("charm_slots_extra", 0) or 0)
    slots = max(1, min(3, slots))
    equipped = {s: equip.get(s) for s in ("charm1", "charm2", "charm3")}
    same = [s for s, it in equipped.items() if it and charm_type(it) == new["typ"]]
    variants = []
    for slot in ("charm1", "charm2", "charm3")[:slots]:
        old_item = equipped[slot]
        old = charm_values(old_item) if old_item else None
        a = old or {}
        deltas, warn, infos = [], [], []
        _fc_delta(deltas, "dauer", "Dauer", a.get("dauer"), new["dauer"], " s")
        _fc_delta(deltas, "verbrauch", "Ladungen pro Nutzung", a.get("verbrauch"), new["verbrauch"], lower_is_better=True)
        _fc_delta(deltas, "max", "Max. Ladungen", a.get("max"), new["max"])
        _fc_delta(deltas, "nutzungen", "Nutzungen (voll)", a.get("nutzungen"), new["nutzungen"])
        _fc_delta(deltas, "laden_pro_sek", "Ladungen pro Sekunde", a.get("laden_pro_sek"), new["laden_pro_sek"])
        if old and a.get("typ") != new["typ"]:
            infos.append(f"Anderer Charm: {a.get('typ')} → {new['typ']} (andere Wirkung, Werte nur bedingt vergleichbar)")
            infos.append(f"Wirkung neu: {'; '.join(new['wirkung']) or '–'} · bisher: {'; '.join(a.get('wirkung', [])) or '–'}")
        elif new["wirkung"] != a.get("wirkung", new["wirkung"]):
            infos.append(f"Wirkung: {'; '.join(a.get('wirkung', [])) or '–'} → {'; '.join(new['wirkung']) or '–'}")
        if old and new["ausloeser"] != a.get("ausloeser"):
            infos.append(f"Auslöser: {new['ausloeser'] or '–'} (bisher: {a.get('ausloeser') or '–'})")
        warn += [f"Nachteil: {z}" for z in new["nachteile"]]
        infos += [f"Nachteil fällt weg: {z}" for z in a.get("nachteile", []) if z not in new["nachteile"]]
        infos += _fc_compare_mods(new["mods"], a.get("mods", []))
        others_same = [s for s in same if s != slot]
        if others_same:
            warn.append(f"Du trägst schon einen {new['typ']} ({', '.join(SLOT_LABEL[s] for s in others_same)}): "
                        "zwei gleiche Charms lösen gleichzeitig aus.")
        _fc_level(warn, new, char)
        variants.append({"slot": slot, "slot_label": SLOT_LABEL[slot], "alt_name": old_item["name"] if old_item else None,
                         "deltas": deltas, "resi": [], "warnungen": warn, "infos": infos, "werte": new})
    # matching slot first: same type, otherwise an empty slot
    variants.sort(key=lambda v: (0 if v["slot"] in same else 1 if not equipped[v["slot"]] else 2))
    return variants



def compare(item: dict, equip: dict, char: dict, vendor: bool = False) -> dict:
    """What happens if the drop is equipped instead of the current item. haendler: the item is still with the vendor."""
    category = category_of(item)
    res = {"kategorie": category, "hinweise": [], "varianten": []}
    if item["seltenheit"] == "Normal" and category == "ausruestung":
        res["hinweise"].append("Weiße Basis: nur als Crafting-Basis interessant.")
    if (item["sockel"] or item.get("qualitaet")) and category == "ausruestung" and not vendor:
        res["hinweise"].append("Hat Sockel/Qualität: zerlegen statt verkaufen.")
    if category == "flask":
        res["varianten"] = compare_flask(item, equip, char)
        res["werte"] = res["varianten"][0]["werte"]
        return res
    if category == "charm":
        res["varianten"] = compare_charm(item, equip, char)
        res["werte"] = res["varianten"][0]["werte"] if res["varianten"] else charm_values(item)
        return res
    if category != "ausruestung":
        return res

    type_ = slot_type(item["klasse"])
    cl = item["klasse"]
    relevant = set(char.get("relevante_waffen", []))
    weapon = equip.get("weapon")
    if type_ == "weapon" and relevant and cl not in relevant:
        if cl == "Sceptres":
            res["hinweise"].append("Sceptre: Einhand-Waffe mit Spirit, laut Guide nicht die Waffe deines Builds.")
        else:
            res["hinweise"].append(f"{cl}: laut Guide keine Waffe deines Builds.")
    if cl == "Quivers":
        res["hinweise"].append("Köcher: nur zusammen mit einem Bogen nutzbar.")
    elif type_ == "offhand" and weapon and weapon["klasse"] in TWO_HANDED:
        res["hinweise"].append("Geht nicht: deine Waffe ist zweihändig.")

    before = calculate(equip, char)
    level = char.get("level", 1)
    for slot in (["ring1", "ring2"] if type_ == "ring" else [type_]):
        new = dict(equip)
        new[slot] = item
        if slot == "weapon" and item["klasse"] in TWO_HANDED:
            new["offhand"] = None
        after = calculate(new, char)
        deltas = []
        for k, label, unit in DELTA_KEYS:
            a, b = before["summe"].get(k, 0), after["summe"].get(k, 0)
            if round(b - a, 2) != 0:
                deltas.append({"key": k, "label": label, "vorher": a, "nachher": b,
                               "delta": round(b - a, 2), "einheit": unit})
        resi = []
        for act_key, act in (("resi", before["akt"]), ("resi_naechster", before["akt"] + 1)):
            for e in ELEMENTS:
                a, b = before[act_key][e]["wert"], after[act_key][e]["wert"]
                ua, ub = before[act_key][e]["ungekappt"], after[act_key][e]["ungekappt"]
                if ua != ub:
                    resi.append({"akt": act, "element": e, "name": ELEM_NAME[e], "vorher": a, "nachher": b,
                                 "ungekappt_vorher": ua, "ungekappt_nachher": ub})
        warn = []
        old_ok = {(x["slot"], x["attr"]) for x in before["anforderungen"] if x["ok"]}
        for x in after["anforderungen"]:
            if x["ok"]:
                continue
            if x["slot"] == slot:
                if x["attr"] == "level":
                    warn.append(f"Braucht Level {x['braucht']} (du: {level}).")
                else:
                    warn.append(f"Braucht {x['braucht']} {ATTR_NAME[x['attr']]}, du hättest nur {x['hat']}.")
            elif (x["slot"], x["attr"]) in old_ok:
                warn.append(f"{ATTR_NAME[x['attr']]}-Falle: {SLOT_LABEL[x['slot']]} ({x['name']}) braucht "
                            f"{x['braucht']}, du hättest nur noch {x['hat']}.")
        if type_ == "belt":
            charms = sum(1 for s in ("charm1", "charm2", "charm3") if equip.get(s))
            slots_new = values(item).get("charm_slots", 0) + int(char.get("charm_slots_extra", 1))
            if charms > slots_new:
                warn.append(f"Nur {slots_new} Charm-Slots, du trägst {charms} Charms.")
        old = equip.get(slot)
        w_before, w_after = more_total(equip), more_total(new)
        more = [{"label": k.replace("#", "x"), "vorher": w_before.get(k, [0] * len(w_after.get(k, [0]))),
                 "nachher": w_after.get(k, [0] * len(w_before.get(k, [0])))}
                for k in sorted(set(w_before) | set(w_after)) if w_before.get(k) != w_after.get(k)]
        res["varianten"].append({
            "slot": slot, "slot_label": SLOT_LABEL[slot], "alt_name": old["name"] if old else None,
            "deltas": deltas, "resi": resi, "warnungen": warn, "weitere": more,
        })
    return res


def comparison_text(item: dict, v: dict) -> str:
    """Short version for the prompt of the AI."""
    out = [f"Kategorie: {v['kategorie']}"] + [f"Hinweis: {h}" for h in v["hinweise"]]
    for var in v["varianten"]:
        out.append(f"Statt {var['slot_label']} ({var['alt_name'] or 'leer'}):")
        for d in var["deltas"]:
            out.append(f"  {d['label']}: {d['vorher']:g} -> {d['nachher']:g} ({d['delta']:+g}{d['einheit']})"
                       + (" (weniger ist besser)" if d.get("niedriger_besser") else ""))
        for i in var.get("infos", []):
            out.append(f"  {i}")
        if var.get("weitere"):
            out.append("  Weitere Werte (Summe über alle getragenen Teile; ob sie zählen, hängt vom Build ab):")
            fmt = lambda xs: "–".join(f"{x:g}" for x in xs)  # noqa: E731
            for x in var["weitere"]:
                out.append(f"    {x['label']}: {fmt(x['vorher'])} -> {fmt(x['nachher'])}")
        for r in var["resi"]:
            out.append(f"  {r['name']} in Akt {r['akt']}: {r['vorher']} -> {r['nachher']} "
                       f"(ungekappt {r['ungekappt_vorher']} -> {r['ungekappt_nachher']})")
        for w in var["warnungen"]:
            out.append(f"  WARNUNG: {w}")
    return "\n".join(out)
