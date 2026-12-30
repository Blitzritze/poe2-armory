# -*- coding: utf-8 -*-
"""The card on top of the game after you have copied an item: the comparison of the app in short. It only contains what the app has calculated,
it is not a verdict."""
from __future__ import annotations

import poeitem

PARTS = {"dps_phys", "dps_ele", "dps_chaos"}  # already in the total
WEAPON = {"dps", "aps", "crit_weapon", "reload"}
SPELLS = {"lvl_all", "lvl_phys", "spell_more", "spell_inc", "cast_speed", "crit_spell"}
EXTRA = {"extra_lightning", "extra_cold", "extra_fire", "extra_chaos", "extra_physical"}  # of all damage, also of attacks
FIRST = ["dps", "life_eq", "es", "ward", "ms", "spirit", "armour", "evasion"]  # these come first, the others as in the comparison


def unused(focus: list[str]) -> set[str]:
    """Values that do nothing for the build. The weapon is for attacks, extra damage for all hits of the character, and neither for those of its minions."""
    if not focus:
        return set()
    if "spells" in focus:
        return set() if "attacks" in focus else WEAPON
    return SPELLS | (EXTRA | WEAPON if "minions" in focus and "attacks" not in focus and "totems" not in focus else set())


def variant(va: dict, act: int, skip: set[str] = frozenset(), most: int = 8) -> dict:
    """One possible slot: what gets better, what gets worse, resistances now and in the next act."""
    keys = [d["key"] for d in va["deltas"]]
    place = lambda d: FIRST.index(d["key"]) if d["key"] in FIRST else len(FIRST) + keys.index(d["key"])  # noqa: E731
    rows = [{"label": d["label"], "before": d["before"], "after": d["after"], "unit": d["unit"], "good": (d["after"] > d["before"]) != bool(d.get("lower_is_better"))}
            for d in sorted(va["deltas"], key=place) if d["key"] not in PARTS and d["key"] not in skip]
    resi: dict[str, dict] = {}
    for r in va["resi"]:
        e = resi.setdefault(r["element"], {"element": r["element"]})
        e["now" if r["act"] == act else "next"] = [r["before"], r["after"]]
    resi = {e: r for e, r in resi.items() if any(a != b for a, b in (r.get("now") or (0, 0), r.get("next") or (0, 0)))}  # above the limit nothing changes
    change = lambda r: (b - a for a, b in (r.get("now") or (0, 0), r.get("next") or (0, 0)))  # noqa: E731
    good = [r["good"] for r in rows] + [max(change(r), key=abs) > 0 for r in resi.values()]
    return {"slot_label": va["slot_label"], "old_name": va["old_name"], "rows": rows[:most], "more": max(0, len(rows) - most), "resi": list(resi.values()),
            "better": sum(good), "worse": len(good) - sum(good), "incomparable": bool(va.get("incomparable")), "warnings": va["warnings"], "infos": [i for i in va.get("infos") or [] if i.startswith(("New", "Lost"))][:2]}


def content(item: dict, comparison: dict | None, act: int, *, focus: list[str] = (), tag: str = "", target: str = "", waystone: dict | None = None) -> dict:
    """What the card shows. tag: vendor item or price. target: where the item has gone."""
    variants = [v for v in (comparison or {}).get("variants") or [] if not v.get("also")]  # what else it could replace is in the loot tab
    few = len(variants) > 2
    card = {"name": item["name"], "base": item["base"] if item["base"] != item["name"] else "", "class": item["class"], "rarity": item["rarity"], "tag": tag, "target": target,
            "act": act, "notes": (comparison or {}).get("notes") or [], "variants": [variant(v, act, unused(focus), 3 if few else 8) for v in variants[:3]]}
    if waystone:
        mods = {level: [m["text"] for m in waystone["mods"] if m["level"] == level] for level in ("red", "yellow")}
        card["waystone"] = {"tier": waystone["tier"], "verdict": waystone["verdict"], **mods, "unknown": [m["text"] for m in waystone["mods"] if m["unknown"]]}
    card["warnings"] = [w for v in card["variants"] for w in v["warnings"]]  # for the names in the language of the game
    return card
