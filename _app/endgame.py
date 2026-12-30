# -*- coding: utf-8 -*-
"""Endgame: waystone check (map mods that are dangerous for this build) and map tracker (from the game log).

The rules are an estimate by the app. Rules with a focus only apply if the build of the profile has this
focus (from the setup, e.g. “crit”). The AI rates it in more detail.
"""
from __future__ import annotations

import re
from datetime import datetime

# (pattern, level, reason[, focus]). Level: red = dangerous for this build, yellow = be careful
# Based on the real waystone mods of 1.0 (poe2db); the regular check reports when a rule does not match any mod any more.
WAYSTONE_RULES = [
    (r"less Recovery Rate of Life and Energy Shield|reduced Recovery Rate|cannot Regenerate|cannot Recharge",
     "red", "less recovery of life/ES"),
    (r"maximum Player Resistances|maximum .*Resistances?", "red", "lower maximum resistances"),
    (r"Cursed with (Elemental Weakness|Vulnerability|Despair)", "red", "curse on you (lower resistances/defences)"),
    (r"reduced Extra Damage from Critical Hits", "red",
     "enemies take less crit damage (your build relies on crits)", {"crit"}),
    (r"increased Ailment Threshold", "red", "ailments are harder to apply (your build needs them)", {"ailments", "dot"}),
    (r"Monsters are Armoured", "red", "enemies reduce physical damage (your main damage)", {"physical"}),
    (r"Damage as Extra", "yellow", "enemies deal extra elemental/chaos damage"),
    (r"increased Monster Damage", "yellow", "enemies deal more damage"),
    (r"deal no damage for", "red", "you deal no damage for some seconds again and again"),
    (r"Marked for Death", "red", "you take far more damage after killing a rare or unique enemy"),
    (r"less Movement and Skill Speed for each", "red", "every skill you use slows you down"),
    (r"inflict .*Grasping Vines", "yellow", "enemies slow you down with every hit"),
    (r"Eat the Souls", "yellow", "rare enemies grow stronger with every enemy that dies near them"),
    (r"Rare Monsters .*(additional|extra).* Modifier", "yellow", "rare enemies have one more modifier"),
    (r"Abyssal Boss", "yellow", "an additional boss"),
    (r"overrun by the Abyssal|Abyss.* as at least Magic|Abyssal Monsters have increased Difficulty", "yellow", "more or stronger enemies"),
    (r"less Cooldown Recovery Rate", "yellow", "your cooldowns take longer"),
    (r"increased Stun Buildup", "yellow", "enemies stun you more easily"),
    (r"Monsters have .*increased Area of Effect", "yellow", "enemies hit a larger area"),
    (r"Monsters Break Armour", "yellow", "enemies break your armour"),
    (r"Monsters are Evasive", "yellow", "enemies evade your attacks", {"attacks"}),
    (r"increased Attack, Cast and Movement Speed|Monsters have .*(Attack|Cast|Movement) Speed", "yellow", "enemies are faster"),
    (r"Monsters have .*(Critical Hit Chance|Critical Damage Bonus)", "yellow", "enemies crit more often/harder"),
    (r"Monster Damage Penetrates", "yellow", "enemies penetrate your resistances"),
    (r"Monster Elemental Resistances", "yellow", "enemies have more resistances", {"fire", "cold", "lightning"}),
    (r"patches of .*Ground", "yellow", "harmful ground"),
    (r"additional Projectiles", "yellow", "additional projectiles"),
    (r"less effect of Curses on Monsters", "yellow", "curses are weaker on enemies", {"curses"}),
    (r"Cursed with", "yellow", "curse on you (slower or less damage)"),
    (r"more Monster Life|maximum Life as Extra", "yellow", "enemies have more life/ES"),
    (r"Elemental Ailment Application|chance to (Poison|inflict Bleeding) on Hit", "yellow", "enemies inflict ailments more easily"),
    (r"reduced Flask Charges", "yellow", "flasks gain charges more slowly"),
]
# Modifiers that make no map dangerous: more loot, more enemies, a little more accuracy, and enemies that are harder to stun
_HARMLESS = re.compile(r"(more|increased) (Rarity|Quantity|Pack size|Waystones|Effectiveness|Magic and Rare Monsters|Magic Monsters|Rare Monsters|Experience|Accuracy Rating|Stun Threshold)"
                       r"|chance of Monster Modifiers|additional Abysses|spawned from Abysses|Abysses spawn|Abyssal Depths|Incubator Queen|always have Rewards"
                       r"|steal the Eaten Souls|final from map|^map ", re.I)
WAYSTONE_BONUSES = ("Item Quantity", "Item Rarity", "Monster Pack Size", "Pack Size", "Rare Monsters", "Magic Monsters", "Monster Rarity",
                    "Monster Effectiveness", "Monster Level", "Waystone Drop Chance", "Revives Available", "Waystone Tier")


def rules(focus: list[str] | None = None) -> list[tuple]:
    """Rules that apply to this build. Without a focus (build not set up yet) all of them apply."""
    sp = set(focus or [])
    return [r for r in WAYSTONE_RULES if len(r) < 4 or not sp or sp & r[3]]


def dangerous(focus: list[str] | None = None) -> dict[str, str]:
    """What is red for this build: {pattern: the words of the game, “Cursed with Elemental Weakness/Vulnerability/Despair”}."""
    return {r[0]: re.sub(r"\((.+?)\)", lambda m: m[1].replace("|", "/"), re.split(r"\|(?![^(]*\))", r[0])[0]) for r in rules(focus) if r[1] == "red"}


def unknown(mod: str) -> bool:
    """No rule knows it, not even one for another build: a new modifier, the app cannot say whether it is dangerous."""
    return not _HARMLESS.search(mod) and not any(re.search(r[0], mod, re.I) for r in WAYSTONE_RULES)


def is_waystone(item: dict | None) -> bool:
    return bool(item) and "Waystone" in (item.get("class") or "")


def waystone_check(item: dict, focus: list[str] | None = None) -> dict:
    """Tier, bonuses and all lines with a rating. Reads the whole text, so that it works with Ctrl+C and Ctrl+Alt+C."""
    text = (item.get("text") or "").replace("\r\n", "\n")
    tier = None
    m = re.search(r"Waystone Tier:\s*(\d+)|\(Tier (\d+)\)", text)
    if m:
        tier = int(m.group(1) or m.group(2))
    bonuses, mods = {}, []
    lines = text.split("\n")
    for z in lines:
        z = re.sub(r"\s*\((augmented|implicit|rune|desecrated|fractured|crafted|enchant)\)$", "", z.strip())
        if not z or z.startswith(("Item Class", "Rarity", "--------", "{", "Item Level", "Requires", "Waystone (", "Note:")):
            continue
        b = re.match(r"^(" + "|".join(WAYSTONE_BONUSES) + r"):\s*(.+)$", z)
        if b:
            bonuses[b.group(1)] = b.group(2)
            continue
        if (not re.search(r"\d|Monsters|Players|Area|Map|Abyss", z) or z in (item.get("name"), item.get("base"))
                or z.endswith(".") or z == "Corrupted" or z.startswith("Unidentified")):
            continue
        level, reason = None, None
        for r in rules(focus):
            if re.search(r[0], z, re.I):
                level, reason = r[1], r[2]
                break
        mods.append({"text": z, "level": level, "reason": reason, "unknown": level is None and unknown(z)})
    red = sum(1 for x in mods if x["level"] == "red")
    yellow = sum(1 for x in mods if x["level"] == "yellow")
    verdict = "dangerous" if red else "caution" if yellow >= 2 or any(x["unknown"] for x in mods) else "ok"
    return {"tier": tier, "bonuses": bonuses, "mods": mods, "red": red, "yellow": yellow, "verdict": verdict}


def waystone_short(w: dict) -> str:
    """One line for the notification on top of the game."""
    reasons = list(dict.fromkeys(x["reason"] for x in w["mods"] if x["level"] == "red"))
    if reasons:
        return f"{w['red']} dangerous: " + " · ".join(reasons)
    if w["yellow"]:
        return f"{w['yellow']}× be careful: " + " · ".join(dict.fromkeys(x["reason"] for x in w["mods"] if x["level"] == "yellow"))
    if unrated := sum(1 for x in w["mods"] if x["unknown"]):
        return f"Modifiers without a rating: {unrated}"
    return "No mods recognised that are dangerous for your build."


# --- Map tracker -----------------------------------------------------------------------------------

# What the data of the game call a map: “MapBurialBog”, but not The Realmgate and the hideout of act 4, and also “Conquerors_Prison_Endgame”,
# Kalguuran Tomb and Crux of Nothingness. The four left out here are no maps
_MAP = re.compile(r"Map(?!LeaguePortal$|HideoutShoreline_Claimable$)[A-Z_]"
                  r"|Conquerors_(?!Karui_Defence|Village_Defence|WaterTemple|Ziggurat)\w+_Endgame|(Expedition|Ritual)LeagueBoss$")


def is_map(area_id: str) -> bool:
    """Is it a map? The IDs of areas are in the log (campaign: “G3_6_1”, hideout: “Hideout…”)."""
    return bool(_MAP.match(area_id or ""))


def new_map(d: dict, area_id: str, level: int, stamp: str, seed: str = "") -> dict:
    name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", re.sub(r"^(Map|Conquerors_)|(_Endgame|LeagueBoss).*$", "", area_id)).replace("_", " ").strip()
    run = {"id": area_id, "seed": seed, "name": name, "level": level, "start": stamp, "end": stamp, "seconds": 0,
           "deaths": 0, "items": []}
    d.setdefault("runs", []).append(run)
    d["runs"] = d["runs"][-500:]
    d["active"] = True
    d["inside_since"] = stamp
    return run


def _seconds(a: str, b: str) -> int:
    f = "%Y-%m-%d %H:%M:%S"
    try:
        return max(0, int((datetime.strptime(b, f) - datetime.strptime(a, f)).total_seconds()))
    except ValueError:
        return 0


def leave_map(d: dict, stamp: str) -> None:
    """Map left (hideout, town, another map): add the time spent in it."""
    if d.get("inside_since") and d.get("runs"):
        run = d["runs"][-1]
        run["seconds"] += min(_seconds(d["inside_since"], stamp), 3 * 3600)
        run["end"] = stamp
    d["inside_since"] = None


def enter_map(d: dict, stamp: str) -> None:
    """Back in the running map (e.g. portal from the hideout)."""
    if d.get("runs") and d.get("active") and not d.get("inside_since"):
        d["inside_since"] = stamp


def is_running(d: dict, area_id: str, seed: str) -> bool:
    """Same map with the same seed = the same instance (return through a portal), not a new run."""
    l = d.get("runs") or []
    return bool(l) and d.get("active") and l[-1]["id"] == area_id and l[-1].get("seed") == seed


def statistics(d: dict, today: str) -> dict:
    l = [x for x in d.get("runs", []) if x["start"].startswith(today)]
    n = len(l)
    finished = [x["seconds"] for x in l if x["seconds"] > 0 and not (d.get("inside_since") and x is d["runs"][-1])]
    return {"today": n, "average_s": int(sum(finished) / len(finished)) if finished else 0,
            "deaths": sum(x["deaths"] for x in l), "items": sum(len(x["items"]) for x in l),
            "total": len(d.get("runs", []))}
