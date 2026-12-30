# -*- coding: utf-8 -*-
"""What to do next: the most important steps for the character, found by fixed rules from what the app knows. No AI.

Every rule only says something that can be checked: a requirement, a resistance, an empty slot. Each step has a reason, and the player can put it off."""
from __future__ import annotations

MOST = 5
LATER_LEVELS = 2          # a step that was put off comes back after two level-ups or in the next act
RESI_GOAL = 75
OLD = {"weapon": 9, "weapon2": 9, "weapon3": 9, "flask1": 13, "flask2": 13}  # so many levels behind you an item is old, armour later
OLD_ARMOUR = 16
ARMOUR = ("body", "helmet", "gloves", "boots", "offhand", "offhand2", "offhand3")
NEEDED = ("weapon", "helmet", "body", "gloves", "boots", "belt", "amulet", "ring1", "ring2")
ELEMENT = {"fire": "Fire", "cold": "Cold", "lightning": "Lightning"}
ATTRIBUTE = {"str": "Str", "dex": "Dex", "int": "Int"}


def step(id_: str, weight: float, title: str, why: str, tab: str = "") -> dict:
    return {"id": id_, "weight": weight, "title": title, "reason": why, "tab": tab}


def requirements(f: dict) -> list[dict]:
    out, words = [], f.get("attribute", ATTRIBUTE)  # as the game writes them
    for x in f["requirements"]:
        if not x["ok"] and x["attr"] in ATTRIBUTE:
            out.append(step(f"needs-{x['slot']}-{x['attr']}", 100, f"{x['label']}: {x['needs']} {words[x['attr']]} needed, you have {x['has']}",
                            "Without it you cannot use the item.", "character"))
    return out[:2]


def resistances(f: dict) -> list[dict]:
    """The help is something you have already, if there is anything: a kept item, a rune from the stash or a quest reward."""
    out = []
    if not f["gear"]:  # nothing recorded yet, the 0% would be wrong
        return out
    for e, name in ELEMENT.items():
        now, then = f["resi"][e], f["resi_next"][e]
        help_, tab = f["resi_help"].get(e) or ("Rings, belt, boots and gloves are the easiest places for it.", "campaign")
        if now < RESI_GOAL:
            out.append(step(f"resi-{e}", 60 + min(35, (RESI_GOAL - now) * .8) if f["act"] > 1 else 36, f"{name} Resistance is at {now}%, the goal is {RESI_GOAL}%", help_, tab))
        elif then < RESI_GOAL and f["act"] < 7:
            out.append(step(f"resi-next-{e}", 42 + min(15, (RESI_GOAL - then) * .5), f"{name} Resistance falls to {then}% in the next act", help_, tab))
    return sorted(out, key=lambda s: -s["weight"])[:2]


def gear(f: dict) -> list[dict]:
    out = []
    for slot in (*NEEDED, *f.get("more_rings", ())):
        if slot not in f["gear"] and f["gear"]:
            out.append(step(f"empty-{slot}", 88, f"{f['label'][slot]}: nothing recorded", "Is the slot empty, or does the app not know the item yet? Copy it with Ctrl+Alt+C.", "character"))
    for slot, it in f["gear"].items():
        behind = f["level"] - (it["level"] or f["level"])
        if slot in OLD and behind >= OLD[slot]:
            weapon = slot.startswith("weapon")
            out.append(step(f"old-{slot}", (70 if weapon else 38) + min(14, behind - OLD[slot]), f"{f['label'][slot]}: from level {it['level']}, you are level {f['level']}",
                            "A newer weapon is usually the biggest step in damage." if weapon else "A newer flask recovers much more.", "campaign"))
        elif slot in ARMOUR and behind >= OLD_ARMOUR and not it["unique"]:
            out.append(step(f"old-{slot}", 34 + min(8, (behind - OLD_ARMOUR) * .5), f"{f['label'][slot]}: from level {it['level']}, you are level {f['level']}",
                            "Newer bases have much more defence.", "campaign"))
        if it["empty"]:
            rune = it["fits"]
            out.append(step(f"socket-{slot}", 64 if rune else 48, f"{f['label'][slot]}: an empty socket" if it["empty"] == 1 else f"{f['label'][slot]}: {it['empty']} empty sockets",
                            f"From your stash: {rune}." if rune else "Any rune is better than none.", "stash"))
        if it["craft"]:
            out.append(step(f"craft-{slot}", 50, f"{f['label'][slot]}: only magic", f"{it['craft']} from your stash makes it rare.", "stash"))
    if f["charm_slots"] > f["charms"]:
        out.append(step("charm", 62, "A charm slot is empty" if f["charm_slots"] - f["charms"] == 1 else f"{f['charm_slots'] - f['charms']} charm slots are empty",
                        "Every charm protects you against something by itself.", "character"))
    return out


def kept(f: dict) -> list[dict]:
    """What was put aside and is better than what is worn. The most common reason is that the level was not enough until now."""
    return [step(f"kept-{k['id']}", 78, f"You can wear “{k['name']}” now", f"You have kept it, and it is better than your {k['label']}.", "loot") for k in f["kept"][:2]]


def progress(f: dict) -> list[dict]:
    out = []
    if f["free_points"] > 0:
        out.append(step("points", 85, "A passive point is free" if f["free_points"] == 1 else f"{f['free_points']} passive points are free",
                        f"Next towards your target: {f['next_point']}." if f["next_point"] else "Set it in the game (P).", "tree"))
    for q in f["quests"]:
        behind = q["act"] < f["act"]
        if behind or q["act"] == f["act"]:
            s = step(f"quest-{q['id']}", 80 if behind else 40, q["name"], "Still open in the endgame." if q["act"] >= LAST_ACT
                     else f"Still open in Act {q['act']}, {q['area']}." if q["area"] else f"Still open in Act {q['act']}.", "campaign")
            out.append({**s, "reward": q["reward"]})
    for g in f["guide_gems"][:1]:
        out.append(step(f"gem-{g}", 33, f"Your guide uses {g} in this act", "It is not among your recorded skills.", "skills"))
    return out


def every(facts: dict) -> list[dict]:
    return [s for rule in (requirements, resistances, gear, kept, progress) for s in rule(facts)]


def hidden(facts: dict, later: dict | None) -> set[str]:
    """What is put off and would be shown otherwise. later: {id of a step: [level, act] when it was put off}."""
    still = {i for i, (level, act) in (later or {}).items() if facts["level"] < level + LATER_LEVELS and facts["act"] == act}
    return still & {s["id"] for s in every(facts)} if still else still


def find(facts: dict, later: dict | None = None) -> list[dict]:
    """The steps, most important first."""
    off, out, quests = hidden(facts, later), [], 0
    for s in sorted(every(facts), key=lambda s: -s["weight"]):
        if s["id"] in off:
            continue
        if s["id"].startswith("quest-"):  # the list of quests is right below, two of them are enough here
            quests += 1
            if quests > 2:
                continue
        out.append({k: s[k] for k in ("id", "title", "reason", "tab", "reward") if k in s})
    return out[:MOST]


CHAOS_LOW = 20    # Chaos Resistance is low for a long time, only worth a word below this
LITTLE = 4        # attributes to spare
LAST_ACT = 7      # endgame


def stands_out(equip: dict, char: dict, b: dict) -> list[dict]:
    """For the character tab: what is weak right now or soon, as data. An empty list means that nothing stands out."""
    out: list[dict] = []
    if not (char.get("sync") or {}).get("time"):
        out.append({"kind": "no_values"})
    if empty := [s for s in NEEDED if not equip.get(s)]:
        out.append({"kind": "empty", "slots": empty})
    out += [{"kind": "needs", **{k: x[k] for k in ("slot", "name", "attr", "needs", "has")}} for x in b["requirements"] if not x["ok"]][:3]
    if equip:  # without gear the 0% would be wrong
        now, then = ({e: b[k][e]["value"] for e in (*ELEMENT, "chaos")} for k in ("resi", "resi_next"))
        listed = lambda values, wanted: [{"element": e, "value": values[e]} for e in sorted(values, key=values.get) if wanted(e)]  # noqa: E731
        if low := listed(now, lambda e: now[e] < (CHAOS_LOW if e == "chaos" else RESI_GOAL)):
            out.append({"kind": "low", "resi": low})
        if b["act"] < LAST_ACT and (falls := listed(then, lambda e: then[e] < now[e] and e != "chaos")):
            out.append({"kind": "next", "act": b["act"] + 1, "resi": falls})
    tight = [min((x for x in b["requirements"] if x["attr"] == a and x["ok"]), key=lambda x: x["margin"], default=None) for a in ATTRIBUTE]
    if tight := [{k: x[k] for k in ("slot", "name", "attr", "margin")} for x in tight if x and x["margin"] <= LITTLE]:
        out.append({"kind": "tight", "items": tight})
    return out
