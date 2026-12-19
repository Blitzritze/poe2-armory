# -*- coding: utf-8 -*-
"""Endgame: waystone check (map mods that are dangerous for this build) and map tracker (from the game log).

The rules are an estimate by the app. Rules with a focus only apply if the build of the profile has this
focus (from the setup, e.g. “crit”). The AI rates it in more detail.
"""
from __future__ import annotations

import re
from datetime import datetime

# (pattern, level, reason[, focus]). Level: rot = dangerous for this build, gelb = be careful
# Based on the real waystone mods of 1.0 (poe2db); the regular check reports when a rule does not match any mod any more.
WAYSTONE_RULES = [
    (r"less Recovery Rate of Life and Energy Shield|reduced Recovery Rate|cannot Regenerate|cannot Recharge",
     "rot", "weniger Erholung von Leben/ES"),
    (r"maximum Player Resistances|maximum .*Resistances?", "rot", "niedrigere maximale Resistenzen"),
    (r"Cursed with (Elemental Weakness|Vulnerability|Despair)", "rot", "Fluch auf dir (Resis/Verteidigung sinken)"),
    (r"reduced Extra Damage from Critical Hits", "rot",
     "Gegner nehmen weniger Crit-Schaden (dein Build setzt auf Crits)", {"crit"}),
    (r"increased Ailment Threshold", "rot", "Gegner schwerer mit Ailments zu treffen (dein Build braucht sie)", {"ailments", "dot"}),
    (r"Monsters are Armoured", "rot", "Gegner reduzieren physischen Schaden (dein Hauptschaden)", {"physisch"}),
    (r"Damage as Extra", "gelb", "Gegner machen zusätzlichen Elementar-/Chaos-Schaden"),
    (r"increased Monster Damage", "gelb", "Gegner machen mehr Schaden"),
    (r"increased Attack, Cast and Movement Speed|Monsters have .*(Attack|Cast|Movement) Speed", "gelb", "Gegner sind schneller"),
    (r"Monsters have .*(Critical Hit Chance|Critical Damage Bonus)", "gelb", "Gegner critten öfter/härter"),
    (r"Monster Damage Penetrates", "gelb", "Gegner durchdringen deine Resistenzen"),
    (r"Monster Elemental Resistances", "gelb", "Gegner haben mehr Resistenzen", {"feuer", "kaelte", "blitz"}),
    (r"patches of .*Ground", "gelb", "schädlicher Boden"),
    (r"additional Projectiles", "gelb", "zusätzliche Projektile"),
    (r"less effect of Curses on Monsters", "gelb", "Flüche wirken schwächer auf Gegner", {"flueche"}),
    (r"Cursed with", "gelb", "Fluch auf dir (langsamer oder weniger Schaden)"),
    (r"more Monster Life|maximum Life as Extra", "gelb", "Gegner haben mehr Leben/ES"),
    (r"Elemental Ailment Application|chance to (Poison|inflict Bleeding) on Hit", "gelb", "Gegner verursachen leichter Ailments"),
    (r"reduced Flask Charges", "gelb", "Flasks laden langsamer"),
]
WAYSTONE_BONUSES = ("Item Quantity", "Item Rarity", "Monster Pack Size", "Rare Monsters", "Magic Monsters",
                    "Waystone Drop Chance", "Revives Available", "Waystone Tier")


def rules(focus: list[str] | None = None) -> list[tuple]:
    """Rules that apply to this build. Without a focus (build not set up yet) all of them apply."""
    sp = set(focus or [])
    return [r for r in WAYSTONE_RULES if len(r) < 4 or not sp or sp & r[3]]


def is_waystone(item: dict | None) -> bool:
    return bool(item) and "Waystone" in (item.get("klasse") or "")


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
        if not z or z.startswith(("Item Class", "Rarity", "--------", "{", "Item Level", "Requires", "Waystone (")):
            continue
        b = re.match(r"^(" + "|".join(WAYSTONE_BONUSES) + r"):\s*(.+)$", z)
        if b:
            bonuses[b.group(1)] = b.group(2)
            continue
        if (not re.search(r"\d|Monsters|Players|Area|Map", z) or z in (item.get("name"), item.get("basis"))
                or z.endswith(".") or z in ("Corrupted", "Unidentified")):
            continue
        level, reason = None, None
        for r in rules(focus):
            if re.search(r[0], z, re.I):
                level, reason = r[1], r[2]
                break
        mods.append({"text": z, "stufe": level, "grund": reason})
    red = sum(1 for x in mods if x["stufe"] == "rot")
    yellow = sum(1 for x in mods if x["stufe"] == "gelb")
    verdict = "gefährlich" if red else "vorsicht" if yellow >= 2 else "ok"
    return {"tier": tier, "boni": bonuses, "mods": mods, "rot": red, "gelb": yellow, "urteil": verdict}


def waystone_short(w: dict) -> str:
    """One line for the notification on top of the game."""
    reasons = list(dict.fromkeys(x["grund"] for x in w["mods"] if x["stufe"] == "rot"))
    if reasons:
        return f"{w['rot']} gefährlich: " + " · ".join(reasons)
    if w["gelb"]:
        return f"{w['gelb']}× aufpassen: " + " · ".join(dict.fromkeys(x["grund"] for x in w["mods"] if x["stufe"] == "gelb"))
    return "Keine gefährlichen Mods für deinen Build erkannt."


# --- Map tracker -----------------------------------------------------------------------------------

def is_map(area_id: str) -> bool:
    """Map areas have IDs such as “MapBurialBog” in the log (campaign: “G3_6_1”, hideout: “Hideout…”)."""
    return bool(re.match(r"^Map[A-Z_]", area_id or ""))


def new_map(d: dict, area_id: str, level: int, stamp: str, seed: str = "") -> dict:
    name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", area_id[3:]).replace("_", " ").strip()
    run = {"id": area_id, "seed": seed, "name": name, "stufe": level, "start": stamp, "ende": stamp, "sekunden": 0,
           "tode": 0, "items": []}
    d.setdefault("laeufe", []).append(run)
    d["laeufe"] = d["laeufe"][-500:]
    d["aktiv"] = True
    d["drin_seit"] = stamp
    return run


def _seconds(a: str, b: str) -> int:
    f = "%Y-%m-%d %H:%M:%S"
    try:
        return max(0, int((datetime.strptime(b, f) - datetime.strptime(a, f)).total_seconds()))
    except ValueError:
        return 0


def leave_map(d: dict, stamp: str) -> None:
    """Map left (hideout, town, another map): add the time spent in it."""
    if d.get("drin_seit") and d.get("laeufe"):
        run = d["laeufe"][-1]
        run["sekunden"] += min(_seconds(d["drin_seit"], stamp), 3 * 3600)
        run["ende"] = stamp
    d["drin_seit"] = None


def enter_map(d: dict, stamp: str) -> None:
    """Back in the running map (e.g. portal from the hideout)."""
    if d.get("laeufe") and d.get("aktiv") and not d.get("drin_seit"):
        d["drin_seit"] = stamp


def is_running(d: dict, area_id: str, seed: str) -> bool:
    """Same map with the same seed = the same instance (return through a portal), not a new run."""
    l = d.get("laeufe") or []
    return bool(l) and d.get("aktiv") and l[-1]["id"] == area_id and l[-1].get("seed") == seed


def statistics(d: dict, today: str) -> dict:
    l = [x for x in d.get("laeufe", []) if x["start"].startswith(today)]
    n = len(l)
    finished = [x["sekunden"] for x in l if x["sekunden"] > 0 and not (d.get("drin_seit") and x is d["laeufe"][-1])]
    return {"heute": n, "schnitt_s": int(sum(finished) / len(finished)) if finished else 0,
            "tode": sum(x["tode"] for x in l), "items": sum(len(x["items"]) for x in l),
            "gesamt": len(d.get("laeufe", []))}
