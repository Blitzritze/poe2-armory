# -*- coding: utf-8 -*-
"""The introduction: a tour after the first character has been set up, and a short word on every feature that is switched on later for the first time.
The page draws it (static/intro.js). What has already been shown is in the settings of the app, because browser and overlay are two pages."""
from __future__ import annotations

FEATURES = ("ai", "pob", "log_tree", "log_quests", "overlay", "room", "endgame", "gear", "vendor", "keep", "stash", "gem")
OFF_AT_FIRST = {"ai", "pob", "log_tree", "log_quests", "room"}  # what somebody has to switch on in the settings


def first(known: bool, active: set[str]) -> dict:
    """What the app stores when it does not know anything about the introduction yet. known: somebody already plays with the app, after an update.
    They get no tour, and only what they have not switched on so far will be new to them."""
    return {"tour": "done", "seen": [f for f in FEATURES if f in active or f not in OFF_AT_FIRST]} if known else {"tour": "due", "seen": []}


def shown(stored: dict, active: set[str], ready: bool) -> dict:
    """For the page. ready: the character has been set up. As long as the tour has not been there, nothing is introduced on its own."""
    due, hints = stored.get("tour") == "due", stored.get("hints") is not False
    new = [f for f in FEATURES if f in active and f not in (stored.get("seen") or [])] if hints and not due else []
    return {"tour": due and ready, "new": new, "hints": hints, "active": [f for f in FEATURES if f in active], "place": stored.get("place") or ""}


def after(stored: dict, d: dict) -> dict:
    """The page has shown something, or the hints have been switched. place: the tab at which the tour was stopped, empty if it was not. A tour begins from the start: what was not part of it is new again."""
    out = {"tour": stored.get("tour", "done"), "seen": list(stored.get("seen") or []), "hints": stored.get("hints") is not False}
    if "hints" in d:
        out["hints"] = bool(d["hints"])
    if place := (d.get("place") if "place" in d else stored.get("place")):
        out["place"] = str(place)[:20]
    if "seen" in d:
        seen = set(d["seen"] if isinstance(d["seen"], list) else [])
        if d.get("tour"):
            out["tour"] = "done"
        else:
            seen |= set(out["seen"])
        out["seen"] = [f for f in FEATURES if f in seen]
    return out


# --- Examples of what appears on top of the game -------------------------------------------------------

RING = "Sapphire Ring"
# An item for the loot tab, because nobody has loot right after the setup. Without a level it needs, and with room for more, so that something can be crafted
ITEM = """Item Class: Rings
Rarity: Rare
Storm Loop
Sapphire Ring
--------
Item Level: 40
--------
{ Implicit Modifier — Elemental, Cold, Resistance }
+25(20-30)% to Cold Resistance
--------
{ Prefix Modifier "Sanguine" (Tier: 6) — Life }
+35(30-39) to maximum Life
{ Suffix Modifier "of the Fox" (Tier: 6) — Attribute }
+14(13-16) to Dexterity"""
STASH = {"Flesh Catalyst": 3, "Exalted Orb": 2, "Chaos Orb": 1, "Vaal Orb": 1}  # one for each group of the crafting help, from certain to risky
CARD = {"name": "Storm Loop", "base": RING, "class": "Rings", "rarity": "Rare", "tag": "", "example": True, "target": "", "act": 1, "notes": [], "warnings": [], "variants": [
    {"slot_label": "Ring 1", "old_name": "Iron Ring", "more": 0, "better": 3, "worse": 1, "warnings": [], "infos": [],
     "rows": [{"label": "Life (incl. 2× Str)", "before": 210, "after": 245, "unit": "", "good": True}, {"label": "Mana", "before": 120, "after": 102, "unit": "", "good": False},
              {"label": "Dexterity", "before": 40, "after": 54, "unit": "", "good": True}],
     "resi": [{"element": "cold", "now": [12, 37]}]}]}


def messages(shows: tuple, ai: bool, quests: bool) -> list[str]:
    """Which examples there are. shows: what the overlay says it has switched on, nothing if it is not running."""
    if "messages" not in shows:
        return []
    there = {"level": True, "card": "card" in shows, "kept": True, "ai": ai and "answers" in shows, "tracker": quests and "tracker" in shows}
    return [k for k, on in there.items() if on]
