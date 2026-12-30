# -*- coding: utf-8 -*-
"""Campaign: quest rewards per area from the copied guide (guide.txt), act from the town,
search strings from the guide."""
from __future__ import annotations

import json
import re
from pathlib import Path

# Town → act (towns according to poe2wiki; the Ziggurat Refuge is the epilogue = endgame)
TOWN_ACT = {"Clearfell Encampment": 1, "The Ardura Caravan": 2, "Ziggurat Encampment": 3, "Kingsmarch": 4,
            "The Hideaway": 5, "All That Remains": 6, "The Ziggurat Refuge": 7}


def quests_from_guide(text: str) -> list[dict]:
    """Section “Quest Rewards” of the guide: lines “area — quest”, followed by the reward(s)."""
    i = text.find("Quest Rewards")
    if i < 0:
        return []
    j = text.find("How it Plays", i)
    out, act, current = [], None, None
    for z in text[i:j if j > 0 else None].splitlines():
        z = z.strip()
        m = re.fullmatch(r"Act (\d+)", z)
        if m:
            act, current = int(m.group(1)), None
            continue
        if act is None or not z:
            continue
        if " — " in z:
            area, quest = (s.strip() for s in z.split(" — ", 1))
            current = {"act": act, "area": area, "quest": quest, "reward": []}
            out.append(current)
        elif current is not None:
            current["reward"].append(z)
    for q in out:
        q["reward"] = ", ".join(q["reward"])
    return out


# --- Rewards to choose from ----------------------------------------------------------------------------

# All permanent rewards of the game. When a patch changes one, it is enough to change this file: every character takes it over. The id stays the same.
# An entry that the game no longer has becomes {"id": "…", "gone": true}, then it is taken out of the lists of the characters as well.
_TEMPLATE = json.loads((Path(__file__).resolve().parent / "templates" / "quests.json").read_text(encoding="utf-8"))
REWARDS = [q for q in _TEMPLATE if not q.get("gone")]
GONE = {q["id"] for q in _TEMPLATE if q.get("gone")}
CHOICES = {q["id"]: q["choices"] for q in REWARDS if "choices" in q}
VALUES = ("resi", "attributes", "spirit", "life")
QUEST = {q["id"]: q["quest"].lower() for q in REWARDS if "quest" in q}  # its name in the game, where ours is that of the boss or the item


def _same(q: dict, g: dict) -> bool:
    """Whether the guide means this quest. Some guides name the boss, some the quest, some both."""
    return q.get("act") == g["act"] and (g["quest"].lower() in q["name"].lower() or QUEST.get(q["id"]) == g["quest"].lower())


def _one_entry_each(quests: list[dict]) -> list[dict]:
    """Until 1.18.0 a guide with the name of the quest made a second entry. Its tick goes to ours."""
    ours, out = {(q.get("act"), QUEST[q["id"]]): q for q in quests if q["id"] in QUEST}, []
    for q in quests:
        first = ours.get((q.get("act"), q["name"].split(" (")[0].lower())) if q.get("from_guide") else None
        if first is None or first is q:
            out.append(q)
        elif q.get("done") and not first.get("done"):
            first.pop("guide", None)  # so that the reward it had says which one you took
            first.update({"done": True, "reward": q["reward"]}, **({"done_at": q["done_at"]} if q.get("done_at") else {}))
    return out


def _fitting(choices: list[dict], reward: str) -> str | None:
    hits = [c["key"] for c in choices if re.search(c["match"], reward, re.I)]
    return hits[0] if len(hits) == 1 else None


def apply_choices(quests: list[dict], guide: str = "", english=lambda t: t) -> tuple[list[dict], bool]:
    """Brings the list up to date with the template (new, changed and removed rewards, your ticks stay) and settles the ones with a choice. What you
    have taken counts, then what your guide says.

    guide: text of the guide. english: turns a stored reward of an old profile into English. Returns (list, changed)."""
    out, ours = [dict(q) for q in quests if q["id"] not in GONE], {t["id"]: t for t in REWARDS}
    for q in out:
        if t := ours.get(q["id"]):
            for k in (*VALUES, *(("reward",) if "choices" not in t else ())):
                q.pop(k, None) if k not in t else q.update({k: t[k]})
            q.update({k: t[k] for k in ("act", "name", "area") if t.get(k)})
    names = {q["name"].split(" (")[0].lower() for q in out}
    for t in REWARDS:
        if not any(q["id"] == t["id"] for q in out) and t["name"].split(" (")[0].lower() not in names:
            out.append({k: v for k, v in t.items() if k not in ("choices", "quest")})
    out = _one_entry_each(out)
    listed = quests_from_guide(guide)
    for q in out:
        choices = CHOICES.get(q["id"])
        if not choices:
            continue
        there = next((g["reward"] for g in listed if _same(q, g)), None)
        advice = _fitting(choices, there) if there else None
        if not advice:  # guides without such a list name the item
            named = [c["key"] for c in choices if c.get("item") and re.search(rf"\b{re.escape(c['item'])}\b", guide, re.I)]
            advice = named[0] if len(named) == 1 else None
        taken = q.get("pick") if q.get("pick") in {c["key"] for c in choices} else None
        if not taken and q.get("done") and "guide" not in q:
            taken = _fitting(choices, english(q.get("reward") or ""))
        if not taken and q.get("done"):  # only ticked off: it is the one of your guide, and another guide does not change what you took
            taken = advice
        chosen = next((c for c in choices if c["key"] == (taken or advice)), None)
        for k in (*VALUES, "pick", "guide"):
            q.pop(k, None)
        q["guide"] = advice
        if taken:
            q["pick"] = taken
        q["reward"] = chosen["reward"] if chosen else next(t["reward"] for t in REWARDS if t["id"] == q["id"])
        q.update({k: chosen[k] for k in VALUES if chosen and k in chosen})
    rank = {t["id"]: n for n, t in enumerate(REWARDS)}
    if {q["id"] for q in out} - {q["id"] for q in quests}:  # new ones at their place, your own order stays
        out.sort(key=lambda q: (q.get("act", 99), 0 if any(x["id"] == q["id"] for x in quests) else 1, rank.get(q["id"], 999)))
    return out, out != quests


def unknown_rewards(quests: list[dict]) -> list[str]:
    """Quests you have done, and neither you nor your guide has said which reward it was. The values of the character panel have it nevertheless."""
    return [q["id"] for q in quests if q.get("done") and q["id"] in CHOICES and not q.get("pick") and not q.get("guide")]


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40]


def merge_quests(existing: list[dict], guide: list[dict]) -> tuple[list[dict], bool]:
    """Keeps known quests (with their values for resistances, Spirit, Life) and adds the area;
    appends those that are missing from the guide. Order as in the guide. Returns (list, changed)."""
    out = [dict(q) for q in existing]
    changed = False
    rank = {}
    for n, g in enumerate(guide):
        hit = next((q for q in out if _same(q, g)), None)
        if hit is None:
            hit = {"id": _slug(g["quest"]), "act": g["act"], "name": f"{g['quest']} ({g['area']})",
                   "reward": g["reward"], "done": False, "from_guide": True}
            while any(q["id"] == hit["id"] for q in out):
                hit["id"] += "-2"
            out.append(hit)
            changed = True
        if hit.get("area") != g["area"] and not next((t.get("area") for t in REWARDS if t["id"] == hit["id"]), None):
            hit["area"] = g["area"]
            changed = True
        rank.setdefault(hit["id"], n)
    in_order = sorted(out, key=lambda q: (q.get("act", 99), rank.get(q["id"], 999)))
    return in_order, changed or [q["id"] for q in in_order] != [q["id"] for q in existing]


# Ascendancy trials (poe2wiki “Ascendancy class”, “Trial of the Sekhemas”, “Trial of Chaos”): 4 stages with 2 points each.
# Stages 1 and 2 in the campaign (the first trial, then the other one), 3 and 4 in the endgame.
TRIALS = [
    {"id": "trial-1", "act": 2, "area": "Trial of the Sekhemas", "kind": "trial",
     "name": "Ascension 1: Trial of the Sekhemas (Balbala's Barya from the Traitor's Passage) or Trial of Chaos in Act 3",
     "reward": "2 ascendancy points"},
    {"id": "trial-2", "act": 3, "area": "The Temple of Chaos", "kind": "trial",
     "name": "Ascension 2: the other trial, e.g. Trial of Chaos (Chimeral Inscribed Ultimatum from Xyclucian in the Chimeral Wetlands)",
     "reward": "2 ascendancy points"},
    {"id": "trial-3", "act": 7, "area": None, "kind": "trial",
     "name": "Ascension 3: Trial of Chaos with 7 rooms (from level 55) or Trial of the Sekhemas from area level 60",
     "reward": "2 ascendancy points"},
    {"id": "trial-4", "act": 7, "area": None, "kind": "trial",
     "name": "Ascension 4: Trial of Chaos with 10 rooms (from level 65) or Trial of the Sekhemas from area level 75",
     "reward": "2 ascendancy points"},
]


def next_trial(asc_points: int) -> str:
    """The trial that gives the next two ascendancy points."""
    return TRIALS[min(asc_points // 2, len(TRIALS) - 1)]["name"]


def add_trials(quests: list[dict], asc_points: int) -> tuple[list[dict], bool]:
    """Adds the trials and marks them as done based on the allocated ascendancy points (never resets them)."""
    out = [dict(q) for q in quests]
    changed = False
    for i, a in enumerate(TRIALS, 1):
        q = next((x for x in out if x["id"] == a["id"]), None)
        if q is None:
            q = {**a, "done": False}
            out.append(q)
            changed = True
        if asc_points >= 2 * i and not q.get("done"):
            q["done"] = True
            changed = True
    if changed:
        out.sort(key=lambda q: q.get("act", 99))  # stable: the order within the act stays
    return out, changed


def area_act(area: str, quests: list[dict]) -> int | None:
    """Act of an area: a town or a quest area from the guide."""
    if area in TOWN_ACT:
        return TOWN_ACT[area]
    return next((q["act"] for q in quests if q.get("area") == area), None)


def regex_from_guide(text: str) -> list[str]:
    """Lines “Regex: …” from the guide (search for vendors)."""
    return [m.group(1).strip() for m in re.finditer(r"^Regex:\s*(.+)$", text, re.M)]


# --- Images for the quest rewards ---------------------------------------------------------------------
# (word in the name of the quest, quest item that gives the reward). Only reliable matches (poe2db “Quest”).
QUEST_IMAGES = [
    ("Beira", "Head of the Winter Wolf"), ("King in the Mists", "Gembloom Skull"), ("Candlemass", "Candlemass' Essence"),
    ("Medallion", "Kabala Clan Relic"), ("Venom Draught", "Venom Draught of Stone"), ("Blackjaw", "The Flame Core"),
    ("Ignagduk", "Gemrot Skull"), ("Great White One", "Kaom's Lesson"), ("Tawhoa", "Lightning Tattoo of Tawhoa"),
    ("Tasalio", "Cold Tattoo of Tasalio"), ("Ngamahu", "Fire Tattoo of Ngamahu"), ("Source of the Blight", "Gemcrust Skull"),
    ("Trial of the Sekhemas", "Balbala's Barya"), ("Trial of Chaos", "Chimeral Inscribed Ultimatum")]
BOOK = "Book of Specialisation"  # gives the passive points


def quest_images(quests: list[dict]) -> dict[str, str]:
    """Quest ID → name of the image. If a name mentions two trials, the one mentioned first counts."""
    out = {}
    for q in quests:
        hit = sorted((q["name"].find(w), b) for w, b in QUEST_IMAGES if w in q["name"])
        if hit:
            out[q["id"]] = hit[0][1]
        elif "Passive Skill Points" in (q.get("reward") or ""):
            out[q["id"]] = BOOK
    return out
