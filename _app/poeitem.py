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
ELEMENTE = ("fire", "cold", "lightning", "chaos")
ATTRS = ("str", "dex", "int")
_ATTR_KEY = {"Strength": "str", "Dexterity": "dex", "Intelligence": "int"}
_RES_KEY = {"Fire": "fire", "Cold": "cold", "Lightning": "lightning", "Chaos": "chaos"}
RESI_CAP = 75


def slot_typ(klasse: str) -> str:
    if klasse in SLOT_FOR_CLASS:
        return SLOT_FOR_CLASS[klasse]
    if any(w in klasse for w in _WEAPON_WORDS):
        return "weapon"
    return "sonstiges"


def _num(s: str) -> float:
    m = re.search(r"-?\d+(?:[.,]\d+)?", s or "")
    return float(m.group(0).replace(",", ".")) if m else 0.0


def clean(line: str) -> str:
    return _FLAGS.sub("", _RANGE.sub("", line)).strip()


# Market (trade between players): the copy button of the market appends the price note, e.g. “Note: ~b/o 1 exalted”.
MARKT_WAEHRUNG = {
    "transmute": "Orb of Transmutation", "aug": "Orb of Augmentation", "alch": "Orb of Alchemy", "regal": "Regal Orb",
    "exalted": "Exalted Orb", "chaos": "Chaos Orb", "vaal": "Vaal Orb", "annul": "Orb of Annulment",
    "divine": "Divine Orb", "mirror": "Mirror of Kalandra",
}


def preis_lesen(note: str) -> dict | None:
    """“~b/o 1 exalted” / “~price 0.5 divine” / “~b/o 1/2 divine” → amount and currency."""
    m = re.match(r"^~(b/o|price)\s+(\d+(?:[.,]\d+)?)(?:/(\d+))?\s+(.+?)\s*$", (note or "").strip(), re.I)
    if not m:
        return None
    menge = _z(m.group(2)) / (int(m.group(3)) if m.group(3) else 1)
    kurz = m.group(4).lower()
    return {"art": m.group(1).lower(), "menge": round(menge, 3), "kurz": kurz, "name": MARKT_WAEHRUNG.get(kurz), "roh": note.strip()}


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
                kind = m.group("kind").lower()
                art = ("implicit" if "implicit" in kind else "prefix" if "prefix" in kind
                       else "suffix" if "suffix" in kind else "unique" if "unique" in kind else "mod")
                mod = {
                    "art": art,
                    "flags": [f for f in ("fractured", "desecrated", "crafted") if f in kind],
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
                item["preis"] = preis_lesen(line.split(":", 1)[1])
            elif re.match(r"^[A-Z][A-Za-z ]+: \S", line):
                label, val = line.split(":", 1)
                item["eigenschaften"].append([label.strip(), val.strip()])
            else:
                item["sonstiges"].append(line)
    item["icon_namen"] = icon_namen(item)
    return item


def icon_namen(item: dict) -> list[str]:
    """Names under which the wiki has an inventory icon (the most likely one first)."""
    sel, name, basis = item["seltenheit"], item["name"], item["basis"]
    if sel == "Unique":
        return [n for n in (name, basis) if n]
    if sel == "Rare":
        return [basis] if basis else [name]
    if sel != "Magic":
        return [name]
    kandidaten = []
    rest = name
    for m in item["mods"]:
        if m["art"] == "prefix" and m["name"] and rest.startswith(m["name"] + " "):
            rest = rest[len(m["name"]) + 1:]
        if m["art"] == "suffix" and m["name"] and rest.endswith(" " + m["name"]):
            rest = rest[: -len(m["name"]) - 1]
    if rest != name:
        kandidaten.append(rest)
    else:  # Ctrl+C without Alt: no names of mods, so guess
        ohne_suffix = re.sub(r" of [A-Z].*$", "", name)
        woerter = ohne_suffix.split()
        kandidaten += [" ".join(woerter[i:]) for i in range(min(2, len(woerter) - 1) + 1)]
    return kandidaten


def stack_anzahl(item: dict) -> int | None:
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


def werte(item: dict | None) -> dict:
    """Numbers an item adds to the character (flasks, charms and currency do not count)."""
    w: dict = {}
    if not item:
        return w
    kl = item["klasse"]
    typ = slot_typ(kl)
    if typ in ("flask", "charm", "sonstiges"):
        return w
    lokal = kl in ARMOUR_CLASSES or typ == "offhand"
    if lokal:
        for label, val in item["eigenschaften"]:
            key = {"Armour": "armour", "Evasion Rating": "evasion", "Energy Shield": "es"}.get(label)
            if key:
                w[key] = int(_num(val))
    if kl == "Sceptres":
        for label, val in item["eigenschaften"]:
            if label == "Spirit":
                w["spirit"] = w.get("spirit", 0) + int(_num(val))
    if typ == "weapon":
        w.update({k: v for k, v in waffen_werte(item).items() if v})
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
            if not lokal:
                for rx, k in _GLOBAL_DEF:
                    m = rx.match(line)
                    if m:
                        _add(w, k, int(m[1]))
                        break
    return w


WAFFEN_KEYS = ("dps", "dps_phys", "dps_ele", "dps_chaos", "aps", "crit_waffe")


def waffen_werte(item: dict) -> dict:
    """Damage of an attack weapon from its properties (they already include the local mods). Caster weapons have none."""
    phys = ele = chaos = 0.0
    aps = crit = 0.0
    for label, val in item.get("eigenschaften", []):
        if label.endswith("Damage"):
            summe_avg = sum((_z(a) + _z(b)) / 2 for a, b in re.findall(r"(\d+(?:[.,]\d+)?)-(\d+(?:[.,]\d+)?)", val))
            if label.startswith("Physical"):
                phys += summe_avg
            elif label.startswith("Chaos"):
                chaos += summe_avg
            else:
                ele += summe_avg
        elif label == "Attacks per Second":
            aps = _num(val)
        elif label == "Critical Hit Chance":
            crit = _num(val)
    if not aps or not (phys or ele or chaos):
        return {}
    return {"dps_phys": round(phys * aps, 1), "dps_ele": round(ele * aps, 1), "dps_chaos": round(chaos * aps, 1),
            "dps": round((phys + ele + chaos) * aps, 1), "aps": round(aps, 2), "crit_waffe": round(crit, 2)}


# --- More stats: every mod line that is not a fixed stat, added up by its pattern ---------------------
_ZAHL_RX = re.compile(r"[+-]?\d+(?:[.,]\d+)?")
_LOKAL_RUESTUNG = re.compile(r"(increased|reduced) (Armour|Evasion Rating|Energy Shield|Armour and Evasion|Armour and Energy Shield|"
                             r"Evasion and Energy Shield|Armour, Evasion and Energy Shield)$|to (maximum Energy Shield|Evasion Rating|Armour)$")
_LOKAL_WAFFE = re.compile(r"^Adds # to # .*Damage$|increased Physical Damage$|increased Attack Speed$|to Critical Hit Chance$|"
                          r"increased Critical Hit Chance$|to Accuracy Rating$|increased Critical Damage Bonus$|to Critical Damage Bonus$")


def mod_vorlage(line: str) -> tuple[str, list[float]]:
    """“12% reduced Mana Cost” → (“#% increased Mana Cost”, [-12]). Without a number: (line, [1])."""
    werte_ = [_z(x) for x in _ZAHL_RX.findall(line)]
    t = _ZAHL_RX.sub("#", line)
    if len(werte_) == 1 and "#% reduced " in t:
        t, werte_ = t.replace("#% reduced ", "#% increased "), [-werte_[0]]
    if len(werte_) == 1 and "#% less " in t:
        t, werte_ = t.replace("#% less ", "#% more "), [-werte_[0]]
    return t, (werte_ or [1.0])


def weitere_werte(item: dict | None) -> dict[str, list[float]]:
    """All mod lines of a piece of gear that are not already part of the fixed stats (werte)."""
    out: dict[str, list[float]] = {}
    if not item or slot_typ(item["klasse"]) in ("flask", "charm", "sonstiges"):
        return out
    kl, typ = item["klasse"], slot_typ(item["klasse"])
    lokal_def = kl in ARMOUR_CLASSES or typ == "offhand"
    lines = [l for m in item["mods"] for l in m["zeilen"]] + item["runen"]
    if not item["mods"]:
        lines += item["sonstiges"]
    for raw in lines:
        line = re.sub(r"\s+—\s+Unscalable Value$", "", clean(raw))
        if not line or line.endswith(".") or any(rx.match(line) for rx, _ in _PATTERNS) or any(rx.match(line) for rx, _ in _GLOBAL_DEF):
            continue
        t, v = mod_vorlage(line)
        if lokal_def and _LOKAL_RUESTUNG.search(t):
            continue  # already part of the base value of the armour
        if typ == "weapon" and _LOKAL_WAFFE.search(t):
            t += " (lokal auf der Waffe)"
        alt = out.get(t)
        out[t] = [a + b for a, b in zip(alt, v)] if alt and len(alt) == len(v) else (alt or v if alt else v)
    return out


def weitere_summe(equip: dict) -> dict[str, list[float]]:
    t: dict[str, list[float]] = {}
    for slot in GEAR_SLOTS:
        for k, v in weitere_werte(equip.get(slot)).items():
            t[k] = [a + b for a, b in zip(t[k], v)] if k in t and len(t[k]) == len(v) else (t.get(k) or v)
    return t


def summe(equip: dict) -> dict:
    t: dict = {}
    for slot in GEAR_SLOTS:
        for k, v in werte(equip.get(slot)).items():
            if slot == "offhand" and k in WAFFEN_KEYS:
                continue  # second one-handed weapon: attacks alternate, its DPS does not add up
            _add(t, k, v)
    t["life_eq"] = t.get("life", 0) + 2 * t.get("str", 0)  # PoE 2: 1 Str = +2 Life (checked in the game)
    return t


def malus(char: dict, akt: int) -> int:
    return int(char.get("resi_malus", {}).get(str(akt), -10 * (akt - 1)))


def quest_boni(char: dict) -> dict:
    out = {e: 0 for e in ELEMENTE}
    out["spirit"] = 0
    out["life"] = 0
    for q in char.get("quests", []):
        if q.get("erledigt"):
            for k, v in (q.get("resi") or {}).items():
                out[k] = out.get(k, 0) + v
            out["spirit"] += q.get("spirit", 0)
            out["life"] += q.get("leben", 0)
    return out


def resi_im_akt(t: dict, char: dict, akt: int) -> dict:
    q = quest_boni(char)
    extra = char.get("sonstige_resi", {})
    pen = malus(char, akt)
    out = {}
    for e in ELEMENTE:
        unc = t.get("res_" + e, 0) + q.get(e, 0) + extra.get(e, 0) + (pen if e != "chaos" else 0)
        out[e] = {"wert": min(RESI_CAP, unc), "ungekappt": unc}
    return out


def berechne(equip: dict, char: dict) -> dict:
    t = summe(equip)
    basis = char.get("basis_attribute", {})
    attr = {a: basis.get(a, 0) + t.get(a, 0) for a in ATTRS}
    level = char.get("level", 1)
    anf = []
    for slot in GEAR_SLOTS:
        it = equip.get(slot)
        if not it:
            continue
        for a, need in it.get("anforderungen", {}).items():
            have = level if a == "level" else attr.get(a, 0)
            anf.append({"slot": slot, "name": it["name"], "attr": a, "braucht": need, "hat": have,
                        "ok": have >= need, "marge": have - need})
    # Skill gems have attribute requirements as well (passed on by the server as char["_gems"]).
    # Their level requirement grows with the gem and is always met in the game, so only attributes.
    for g in char.get("_gems", []):
        for a, need in g.get("anforderungen", {}).items():
            if a in ATTRS:
                have = attr.get(a, 0)
                anf.append({"slot": "gem", "name": g["name"], "attr": a, "braucht": need, "hat": have,
                            "ok": have >= need, "marge": have - need})
    akt = int(char.get("akt", 1))
    sync = char.get("abgleich") or {}
    q = quest_boni(char)
    ausr = sync.get("ausruestung_bei_abgleich") or {}
    q_alt = sync.get("quest_bei_abgleich") or {}
    leben = None
    if sync.get("leben") is not None and sync.get("leben_aus_ausruestung") is not None:
        # +12 Life per level-up: confirmed in the game (level 36 → 37: 862 → 874)
        leben = (sync["leben"] + (t["life_eq"] - sync["leben_aus_ausruestung"])
                 + 12 * (level - sync.get("level", level)) + (q["life"] - q_alt.get("life", q["life"])))

    def fort(feld, delta):
        return sync[feld] + delta if sync.get(feld) is not None else None

    return {
        "summe": t, "attribute": attr, "anforderungen": anf, "akt": akt,
        "resi": resi_im_akt(t, char, akt), "resi_naechster": resi_im_akt(t, char, akt + 1),
        "leben_geschaetzt": leben, "quest": q,
        "es_geschaetzt": fort("es", t.get("es", 0) - ausr.get("es", t.get("es", 0))),
        "mana_geschaetzt": fort("mana", t.get("mana", 0) - ausr.get("mana", t.get("mana", 0))),
        "spirit_geschaetzt": fort("spirit", t.get("spirit", 0) - ausr.get("spirit", t.get("spirit", 0))
                                  + q["spirit"] - q_alt.get("spirit", q["spirit"])),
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


def kategorie(item: dict) -> str:
    typ = slot_typ(item["klasse"])
    if typ in ("flask", "charm"):
        return typ
    if typ == "sonstiges":
        return "waehrung" if item.get("stack") or item["seltenheit"] == "Currency" else "sonstiges"
    return "ausruestung"


# --- Flasks and charms ------------------------------------------------------------------------------
# The header lines (“Recovers 788 Life over 4 Seconds”, “Consumes 10 of 75 Charges”) already include all mods,
# so the app compares exactly these values. Decimal numbers come with a point or a comma.
_Z = r"(\d+(?:[.,]\d+)?)(?: \(augmented\))?"
_FC_EIGEN = re.compile(r"^(Recovers |Consumes |Currently has |Lasts |Right click|Can only hold|Refill at|Used when |Used automatically)")
_FC_NACHTEIL = re.compile(r"^Removes |reduced (Amount|Life|Mana) Recovered|reduced Recovery|increased Charges per use|"
                          r"reduced maximum Charges|reduced (Effect|Duration)|less ", re.I)


def _z(s: str) -> float:
    return float(s.replace(",", "."))


def _fc_zeilen(item: dict) -> tuple[list[str], list[str]]:
    """(lines with properties/effects without a mod header, mod lines). With Ctrl+C without Alt the mods are among the free lines."""
    ohne = lambda z: re.sub(r"\s+—\s+Unscalable Value$", "", clean(z))  # noqa: E731 - an addition of the advanced copy
    # Sentences with a full stop at the end are hints or lore (uniques), not an effect
    frei = [ohne(z) for z in item["sonstiges"] if not clean(z).endswith(".")]
    mods = [ohne(z) for m in item["mods"] for z in m["zeilen"]]
    return frei, mods


def flask_werte(item: dict) -> dict:
    frei, mods = _fc_zeilen(item)
    w = {"art": "mana" if "Mana" in item["klasse"] else "life", "menge": None, "dauer": None, "pro_sek": None,
         "verbrauch": None, "max": None, "nutzungen": None, "laden_pro_sek": 0.0, "sofort": 0,
         "qualitaet": item.get("qualitaet") or 0, "level": item["anforderungen"].get("level"), "mods": [], "nachteile": []}
    for z in frei + mods:
        if m := re.match(rf"Recovers {_Z} (Life|Mana) over {_Z} Seconds?", z):
            w["menge"], w["dauer"] = _z(m.group(1)), _z(m.group(3))
        elif m := re.match(rf"Consumes {_Z} of {_Z} Charges", z):
            w["verbrauch"], w["max"] = _z(m.group(1)), _z(m.group(2))
        elif m := re.search(r"Gains (\d+(?:[.,]\d+)?) Charges? per Second", z):
            w["laden_pro_sek"] += _z(m.group(1))
        if m := re.search(r"(\d+)% of (?:the )?Recovery (?:is )?applied Instantly", z, re.I):
            w["sofort"] = int(m.group(1))
        elif re.search(r"\bInstant Recovery\b|Recovery is Instant", z, re.I):
            w["sofort"] = 100
    if w["menge"] and w["dauer"]:
        w["pro_sek"] = round(w["menge"] / w["dauer"], 1)
    if w["verbrauch"] and w["max"]:
        w["nutzungen"] = int(w["max"] // w["verbrauch"])
    rest = [z for z in (mods if mods else frei) if z and not _FC_EIGEN.match(z)]
    w["mods"] = [z for z in rest if not _FC_NACHTEIL.search(z)]
    w["nachteile"] = [z for z in rest if _FC_NACHTEIL.search(z)]
    return w


def charm_typ(item: dict) -> str:
    for s in (item.get("basis") or "", item["name"]):
        if m := re.search(r"\b([A-Z][a-z]+) Charm\b", s):
            return m.group(1) + " Charm"
    return item.get("basis") or item["name"]


def charm_werte(item: dict) -> dict:
    frei, mods = _fc_zeilen(item)
    w = {"typ": charm_typ(item), "dauer": None, "verbrauch": None, "max": None, "nutzungen": None, "laden_pro_sek": 0.0,
         "ausloeser": "", "wirkung": [], "mods": [], "nachteile": [], "level": item["anforderungen"].get("level")}
    for z in frei + mods:
        if m := re.match(rf"Lasts {_Z} Seconds?", z):
            w["dauer"] = _z(m.group(1))
        elif m := re.match(rf"Consumes {_Z} of {_Z} Charges", z):
            w["verbrauch"], w["max"] = _z(m.group(1)), _z(m.group(2))
        elif m := re.search(r"Gains (\d+(?:[.,]\d+)?) Charges? per Second", z):
            w["laden_pro_sek"] += _z(m.group(1))
        elif z.startswith("Used when ") and not w["ausloeser"]:
            w["ausloeser"] = z
    if w["verbrauch"] and w["max"]:
        w["nutzungen"] = int(w["max"] // w["verbrauch"])
    # Effect = property lines in the header (e.g. “+25% to Fire Resistance”); mods = everything from the mod blocks
    w["wirkung"] = [z for z in frei if z and not _FC_EIGEN.match(z) and z not in mods]
    rest = [z for z in mods if z and not _FC_EIGEN.match(z)]
    w["mods"] = [z for z in rest if not _FC_NACHTEIL.search(z)]
    w["nachteile"] = [z for z in rest if _FC_NACHTEIL.search(z)]
    return w


def _fc_delta(deltas: list, key: str, label: str, a, b, einheit: str = "", niedriger_besser: bool = False) -> None:
    if a is None and b is None:
        return
    a, b = a or 0, b or 0
    if round(b - a, 2) != 0:
        deltas.append({"key": key, "label": label, "vorher": a, "nachher": b, "delta": round(b - a, 2),
                       "einheit": einheit, "niedriger_besser": niedriger_besser})


def _fc_mods_vergleich(neu: list[str], alt: list[str]) -> list[str]:
    """Which mods only the new or only the old item has (lines of the same kind with another number count as equal)."""
    muster = lambda z: re.sub(r"\d+(?:[.,]\d+)?", "#", z)  # noqa: E731
    alt_m, neu_m = {muster(z) for z in alt}, {muster(z) for z in neu}
    return ([f"Neu: {z}" for z in neu if muster(z) not in alt_m] + [f"Fällt weg: {z}" for z in alt if muster(z) not in neu_m])


def _fc_level(warn: list, w: dict, char: dict) -> None:
    lv = int(char.get("level", 1) or 1)
    if w.get("level") and w["level"] > lv:
        warn.append(f"Braucht Level {w['level']} (du: {lv}).")


def vergleich_flask(item: dict, equip: dict, char: dict) -> list[dict]:
    neu = flask_werte(item)
    slot = "flask2" if neu["art"] == "mana" else "flask1"
    alt_item = equip.get(slot)
    alt = flask_werte(alt_item) if alt_item and slot_typ(alt_item["klasse"]) == "flask" else None
    a = alt or {}
    deltas, warn, infos = [], [], []
    stoff = "Mana" if neu["art"] == "mana" else "Leben"
    _fc_delta(deltas, "menge", f"{stoff} pro Nutzung", a.get("menge"), neu["menge"])
    _fc_delta(deltas, "dauer", "Dauer", a.get("dauer"), neu["dauer"], " s", niedriger_besser=True)
    _fc_delta(deltas, "pro_sek", f"{stoff} pro Sekunde", a.get("pro_sek"), neu["pro_sek"])
    _fc_delta(deltas, "sofort", "Sofort erholt", a.get("sofort"), neu["sofort"], "%")
    _fc_delta(deltas, "verbrauch", "Ladungen pro Nutzung", a.get("verbrauch"), neu["verbrauch"], niedriger_besser=True)
    _fc_delta(deltas, "max", "Max. Ladungen", a.get("max"), neu["max"])
    _fc_delta(deltas, "nutzungen", "Nutzungen (volle Flask)", a.get("nutzungen"), neu["nutzungen"])
    _fc_delta(deltas, "laden_pro_sek", "Ladungen pro Sekunde", a.get("laden_pro_sek"), neu["laden_pro_sek"])
    _fc_delta(deltas, "qualitaet", "Qualität", a.get("qualitaet"), neu["qualitaet"], "%")
    warn += [f"Nachteil: {z}" for z in neu["nachteile"]]
    infos += [f"Nachteil fällt weg: {z}" for z in a.get("nachteile", []) if z not in neu["nachteile"]]
    infos += _fc_mods_vergleich(neu["mods"], a.get("mods", []))
    _fc_level(warn, neu, char)
    return [{"slot": slot, "slot_label": SLOT_LABEL[slot], "alt_name": alt_item["name"] if alt_item else None,
             "deltas": deltas, "resi": [], "warnungen": warn, "infos": infos, "werte": neu}]


def vergleich_charm(item: dict, equip: dict, char: dict) -> list[dict]:
    neu = charm_werte(item)
    guertel = equip.get("belt")
    slots = (werte(guertel).get("charm_slots", 0) if guertel else 0) + int(char.get("charm_slots_extra", 0) or 0)
    slots = max(1, min(3, slots))
    getragen = {s: equip.get(s) for s in ("charm1", "charm2", "charm3")}
    gleich = [s for s, it in getragen.items() if it and charm_typ(it) == neu["typ"]]
    varianten = []
    for slot in ("charm1", "charm2", "charm3")[:slots]:
        alt_item = getragen[slot]
        alt = charm_werte(alt_item) if alt_item else None
        a = alt or {}
        deltas, warn, infos = [], [], []
        _fc_delta(deltas, "dauer", "Dauer", a.get("dauer"), neu["dauer"], " s")
        _fc_delta(deltas, "verbrauch", "Ladungen pro Nutzung", a.get("verbrauch"), neu["verbrauch"], niedriger_besser=True)
        _fc_delta(deltas, "max", "Max. Ladungen", a.get("max"), neu["max"])
        _fc_delta(deltas, "nutzungen", "Nutzungen (voll)", a.get("nutzungen"), neu["nutzungen"])
        _fc_delta(deltas, "laden_pro_sek", "Ladungen pro Sekunde", a.get("laden_pro_sek"), neu["laden_pro_sek"])
        if alt and a.get("typ") != neu["typ"]:
            infos.append(f"Anderer Charm: {a.get('typ')} → {neu['typ']} (andere Wirkung, Werte nur bedingt vergleichbar)")
            infos.append(f"Wirkung neu: {'; '.join(neu['wirkung']) or '–'} · bisher: {'; '.join(a.get('wirkung', [])) or '–'}")
        elif neu["wirkung"] != a.get("wirkung", neu["wirkung"]):
            infos.append(f"Wirkung: {'; '.join(a.get('wirkung', [])) or '–'} → {'; '.join(neu['wirkung']) or '–'}")
        if alt and neu["ausloeser"] != a.get("ausloeser"):
            infos.append(f"Auslöser: {neu['ausloeser'] or '–'} (bisher: {a.get('ausloeser') or '–'})")
        warn += [f"Nachteil: {z}" for z in neu["nachteile"]]
        infos += [f"Nachteil fällt weg: {z}" for z in a.get("nachteile", []) if z not in neu["nachteile"]]
        infos += _fc_mods_vergleich(neu["mods"], a.get("mods", []))
        andere_gleich = [s for s in gleich if s != slot]
        if andere_gleich:
            warn.append(f"Du trägst schon einen {neu['typ']} ({', '.join(SLOT_LABEL[s] for s in andere_gleich)}): "
                        "zwei gleiche Charms lösen gleichzeitig aus.")
        _fc_level(warn, neu, char)
        varianten.append({"slot": slot, "slot_label": SLOT_LABEL[slot], "alt_name": alt_item["name"] if alt_item else None,
                          "deltas": deltas, "resi": [], "warnungen": warn, "infos": infos, "werte": neu})
    # matching slot first: same type, otherwise an empty slot
    varianten.sort(key=lambda v: (0 if v["slot"] in gleich else 1 if not getragen[v["slot"]] else 2))
    return varianten



def vergleich(item: dict, equip: dict, char: dict, haendler: bool = False) -> dict:
    """What happens if the drop is equipped instead of the current item. haendler: the item is still with the vendor."""
    kat = kategorie(item)
    res = {"kategorie": kat, "hinweise": [], "varianten": []}
    if item["seltenheit"] == "Normal" and kat == "ausruestung":
        res["hinweise"].append("Weiße Basis: nur als Crafting-Basis interessant.")
    if (item["sockel"] or item.get("qualitaet")) and kat == "ausruestung" and not haendler:
        res["hinweise"].append("Hat Sockel/Qualität: zerlegen statt verkaufen.")
    if kat == "flask":
        res["varianten"] = vergleich_flask(item, equip, char)
        res["werte"] = res["varianten"][0]["werte"]
        return res
    if kat == "charm":
        res["varianten"] = vergleich_charm(item, equip, char)
        res["werte"] = res["varianten"][0]["werte"] if res["varianten"] else charm_werte(item)
        return res
    if kat != "ausruestung":
        return res

    typ = slot_typ(item["klasse"])
    kl = item["klasse"]
    relevant = set(char.get("relevante_waffen", []))
    waffe = equip.get("weapon")
    if typ == "weapon" and relevant and kl not in relevant:
        if kl == "Sceptres":
            res["hinweise"].append("Sceptre: Einhand-Waffe mit Spirit, laut Guide nicht die Waffe deines Builds.")
        else:
            res["hinweise"].append(f"{kl}: laut Guide keine Waffe deines Builds.")
    if kl == "Quivers":
        res["hinweise"].append("Köcher: nur zusammen mit einem Bogen nutzbar.")
    elif typ == "offhand" and waffe and waffe["klasse"] in TWO_HANDED:
        res["hinweise"].append("Geht nicht: deine Waffe ist zweihändig.")

    vor = berechne(equip, char)
    level = char.get("level", 1)
    for slot in (["ring1", "ring2"] if typ == "ring" else [typ]):
        neu = dict(equip)
        neu[slot] = item
        if slot == "weapon" and item["klasse"] in TWO_HANDED:
            neu["offhand"] = None
        nach = berechne(neu, char)
        deltas = []
        for k, label, einheit in DELTA_KEYS:
            a, b = vor["summe"].get(k, 0), nach["summe"].get(k, 0)
            if round(b - a, 2) != 0:
                deltas.append({"key": k, "label": label, "vorher": a, "nachher": b,
                               "delta": round(b - a, 2), "einheit": einheit})
        resi = []
        for akt_key, akt in (("resi", vor["akt"]), ("resi_naechster", vor["akt"] + 1)):
            for e in ELEMENTE:
                a, b = vor[akt_key][e]["wert"], nach[akt_key][e]["wert"]
                ua, ub = vor[akt_key][e]["ungekappt"], nach[akt_key][e]["ungekappt"]
                if ua != ub:
                    resi.append({"akt": akt, "element": e, "name": ELEM_NAME[e], "vorher": a, "nachher": b,
                                 "ungekappt_vorher": ua, "ungekappt_nachher": ub})
        warn = []
        alt_ok = {(x["slot"], x["attr"]) for x in vor["anforderungen"] if x["ok"]}
        for x in nach["anforderungen"]:
            if x["ok"]:
                continue
            if x["slot"] == slot:
                if x["attr"] == "level":
                    warn.append(f"Braucht Level {x['braucht']} (du: {level}).")
                else:
                    warn.append(f"Braucht {x['braucht']} {ATTR_NAME[x['attr']]}, du hättest nur {x['hat']}.")
            elif (x["slot"], x["attr"]) in alt_ok:
                warn.append(f"{ATTR_NAME[x['attr']]}-Falle: {SLOT_LABEL[x['slot']]} ({x['name']}) braucht "
                            f"{x['braucht']}, du hättest nur noch {x['hat']}.")
        if typ == "belt":
            charms = sum(1 for s in ("charm1", "charm2", "charm3") if equip.get(s))
            slots_neu = werte(item).get("charm_slots", 0) + int(char.get("charm_slots_extra", 1))
            if charms > slots_neu:
                warn.append(f"Nur {slots_neu} Charm-Slots, du trägst {charms} Charms.")
        alt = equip.get(slot)
        w_vor, w_nach = weitere_summe(equip), weitere_summe(neu)
        weitere = [{"label": k.replace("#", "x"), "vorher": w_vor.get(k, [0] * len(w_nach.get(k, [0]))),
                    "nachher": w_nach.get(k, [0] * len(w_vor.get(k, [0])))}
                   for k in sorted(set(w_vor) | set(w_nach)) if w_vor.get(k) != w_nach.get(k)]
        res["varianten"].append({
            "slot": slot, "slot_label": SLOT_LABEL[slot], "alt_name": alt["name"] if alt else None,
            "deltas": deltas, "resi": resi, "warnungen": warn, "weitere": weitere,
        })
    return res


def vergleich_text(item: dict, v: dict) -> str:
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
