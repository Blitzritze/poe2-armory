# -*- coding: utf-8 -*-
"""The short answer above a comparison in the loot: what gets better and what gets worse, the biggest effect first.

It only contains what the app has calculated. The weight of a point is a rule of thumb for how many per cent stronger or weaker it makes a character. It decides the order
and whether something is “mostly better” or “mostly worse”, and it is never shown as a number. The verdict on an item comes from the AI."""
from __future__ import annotations

import re

import pob_calc
from item_card import EXTRA, PARTS, SPELLS, WEAPON, unused

ONE_SIDED = 5  # so many times heavier is “mostly”
FIXED = {"ms": 1.2, "lvl_all": 8, "lvl_phys": 8, "cast_speed": 1, "spell_more": 1, "spell_inc": .3, **dict.fromkeys(EXTRA, .6), "crit_spell": .3,
         "charm_slots": 5, "spirit": .2, "block": .5}  # for each point
RELATIVE = {"evasion": 6, "armour": 6, "mana": 4, "regen": 3, "dps": 100, "aps": 5, "crit_weapon": 5, "reload": 5,
            "quantity": 10, "per_s": 10, "uses": 10, "charges_per_s": 10, "duration": 8, "instant": 6, "cost": 4, "max": 4, "quality": 2}  # if it doubles or is gone


def _delta(d: dict, pool: float) -> float:
    change = abs(d["after"] - d["before"])
    if d["key"] in ("life_eq", "es", "ward"):
        return change / max(pool, 1) * 100
    if d["key"] in FIXED:
        return change * FIXED[d["key"]]
    if d["key"] in RELATIVE:
        return change / max(abs(d["before"]), abs(d["after"]), .01) * RELATIVE[d["key"]]
    return 1


def _damage(pob: dict) -> list[dict]:
    """Damage per hit and speed together, as in the passive tree. Every skill counts, minions only for somebody who has nothing else."""
    skills = [s for s in pob["skills"] if not s["minion"]] or pob["skills"]
    out = [{"kind": "skill", "name": s["name"], "good": s["works"], "weight": 30} for s in skills if "works" in s]
    totals = {s["name"]: t for s in skills if "works" not in s and (t := round(pob_calc.total(s)))}
    if not totals:
        return out
    low, high = min(totals.values()), max(totals.values())
    if low < 0 < high:  # one skill gains, another one loses: both are named
        return out + [{"kind": "damage", "name": next(n for n, t in totals.items() if t == x), "low": x, "high": x, "good": x > 0, "weight": abs(x) * 1.5} for x in (high, low)]
    return out + [{"kind": "damage", "low": low, "high": high, "good": high > 0, "weight": max(-low, high) * 1.5}]


def points(va: dict, act: int, pool: float, focus: list[str] = ()) -> list[dict]:
    """Everything that changes: {"kind", "good", "weight", …}, the heaviest first. pool: Life and Energy Shield of the character. focus: what the build uses."""
    pob = va.get("pob") or {}
    out = _damage(pob) if pob.get("skills") else []
    skip = PARTS | (SPELLS | EXTRA | WEAPON if pob.get("skills") else unused(focus))  # part of the damage, or of no use for the build
    out += [{"kind": "value", **{k: d[k] for k in ("key", "label", "before", "after", "unit")}, "good": (d["after"] > d["before"]) != bool(d.get("lower_is_better")), "weight": _delta(d, pool)}
            for d in va["deltas"] if d["key"] not in skip]
    now, later = ({r["element"]: r for r in va["resi"] if r["act"] == a} for a in (act, act + 1))
    for e in {**later, **now}:
        n = act + 1 if e in later and later[e]["before"] != later[e]["after"] else act
        r = (later if n > act else now).get(e)
        if r and r["before"] != r["after"]:  # above the limit nothing changes
            out.append({"kind": "resistance", "element": e, "act": n, "before": r["before"], "after": r["after"], "good": r["after"] > r["before"],
                        "weight": abs(r["after"] - r["before"]) * (.4 if e == "chaos" else .8)})
    hit = next((d.get("percent") for d in pob.get("defence") or [] if d["key"] == "physical"), None)
    if hit and round(hit):
        out.append({"kind": "physical", "percent": round(hit), "good": hit > 0, "weight": abs(hit) * .5})
    return sorted(out, key=lambda p: -p["weight"])


# A line that can only help, as it stands in “More stats”. Everything else could be a drawback
_GAIN = re.compile(r"\+?x%? |(?:Adds|Gain|Leeches|Attacks|Minions|Allies) ")
_DOUBT = re.compile(r"-x|\b(?:reduced|less|slower|lose|no|cannot|on you|requirements|charges (?:used|per use)|taken(?! recouped)|costs?(?! efficiency)|reservation(?! efficiency))\b", re.I)


def _unsure(va: dict) -> bool:
    """Are there lines the app cannot weigh? In an empty slot only those that could be a drawback count, there nothing is lost."""
    if va.get("drawback"):
        return True
    if va.get("old_name"):
        return bool(va.get("more") or va.get("infos"))
    return not all(z.startswith("New: ") for z in va.get("infos") or []) or not all(
        _GAIN.match(x["label"]) and not _DOUBT.search(x["label"]) and all(b >= a for a, b in zip(x["before"], x["after"])) for x in va.get("more") or [])


def summary(va: dict, act: int, pool: float, focus: list[str] = ()) -> dict:
    """{"tone", "gains", "losses", "blocked", "effect", "score"}. tone: blocked, unknown (the values do not fit together), effect (another kind of charm), none, better, mostly_better, mixed, mostly_worse, worse."""
    found = points(va, act, pool, focus)
    up, down = [p for p in found if p["good"]], [p for p in found if not p["good"]]
    gain, loss = sum(p["weight"] for p in up), sum(p["weight"] for p in down)
    unsure = _unsure(va)
    blocked = (va.get("blocked") or [None])[0]
    if blocked:
        tone = "blocked"
    elif va.get("incomparable"):
        tone = "unknown"
    elif va.get("effect"):
        tone = "effect"
    elif not found:
        tone = "none"
    elif not down or loss * ONE_SIDED < gain:
        tone = "better" if not down and not unsure else "mostly_better"
    elif not up or gain * ONE_SIDED < loss:
        tone = "worse" if not up and not unsure else "mostly_worse"
    else:
        tone = "mixed"
    big = lambda side: [p for p in side if p["weight"] >= 1] or side[:1]  # noqa: E731 - the small ones are in the list of all numbers
    return {"tone": tone, "gains": big(up), "losses": big(down), "blocked": blocked, "effect": va.get("effect") or "", "effect_before": va.get("effect_before") or "", "score": round(gain - loss, 1)}


def add(comparison: dict | None, act: int, pool: float, focus: list[str] = ()) -> None:
    """Every slot gets its "summary", the comparison the slot that suits the item "best"."""
    variants = (comparison or {}).get("variants") or []
    for va in variants:
        va["summary"] = summary(va, act, pool, focus)
    own = [v for v in variants if not v.get("also")] or variants
    if own:  # charms are sorted already: the slot with the same kind comes first
        comparison["best"] = (own[0] if comparison["category"] == "charm" else max(own, key=lambda v: (not v["summary"]["blocked"], v["summary"]["score"])))["slot"]
