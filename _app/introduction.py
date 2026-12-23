# -*- coding: utf-8 -*-
"""The introduction: a tour after the first character has been set up, and a short word on every feature that is switched on later for the first time.
The page draws it (static/intro.js). What has already been shown is in the settings of the app, because browser and overlay are two pages.

The tour shows an example character, so that there is something to see everywhere, also for somebody who has just begun. It is in the folder “example”
and what is written about it is here, because it is translated. build() makes a profile of it like any other, in a folder for temporary files."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path

import campaign
import characters
import poeitem
import translation

FEATURES = ("ai", "pob", "log_tree", "log_quests", "overlay", "room", "endgame", "gear", "vendor", "keep", "stash", "gem")
OFF_AT_FIRST = {"ai", "pob", "log_tree", "log_quests", "room"}  # what somebody has to switch on in the settings


def first(known: bool, active: set[str]) -> dict:
    """What the app stores when it does not know anything about the introduction yet. known: somebody already plays with the app, after an update.
    They get the tour with their next new character, and only what they have not switched on so far will be new to them."""
    return {"tour": "done", "seen": [f for f in FEATURES if f in active or f not in OFF_AT_FIRST]} if known else {"tour": "due", "seen": []}


def shown(stored: dict, active: set[str], ready: bool) -> dict:
    """For the page. ready: the character has been set up. As long as nobody has answered whether they want the tour, nothing is introduced on its own.
    offer: this has not been answered yet, so it is asked after a character has been created."""
    due, hints = stored.get("tour") == "due", stored.get("hints") is not False
    new = [f for f in FEATURES if f in active and f not in (stored.get("seen") or [])] if hints and not due else []
    return {"tour": due and ready, "offer": not stored.get("answered"), "new": new, "hints": hints, "active": [f for f in FEATURES if f in active], "place": stored.get("place") or ""}


def after(stored: dict, d: dict) -> dict:
    """The page has shown something, or the hints have been switched. tour: somebody has answered whether they want it. What was not active then is new later.
    place: the tab at which the tour was stopped, empty if it was not."""
    out = {"tour": stored.get("tour", "done"), "seen": list(stored.get("seen") or []), "hints": stored.get("hints") is not False}
    if d.get("tour") or stored.get("answered"):
        out["answered"] = True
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


# --- The example character -----------------------------------------------------------------------------

EXAMPLE = Path(__file__).resolve().parent / "example"
NAME = "Briarwen"
RING = "Storm Loop"  # the newest item in its loot
AREA = "The Azak Bog"  # where it is right now. There is a reward it does not have yet
MOMENT = datetime(2026, 12, 18, 14, 6)  # “now” in its files. All times move with it, so that it has always just played
_NUMBERS: dict = {}
_TIME = re.compile(r"\b2026-12-\d\d(?: \d\d:\d\d(?::\d\d)?)?")

# (text, whether it is done)
GOALS = (("Find a better amulet, it is the weakest item.", False), ("Raise Cold Resistance before Act 4.", False), ("Put runes into gloves and boots.", True))
# (what to do, why)
CHECKLIST = (("Get Fire, Cold and Lightning Resistance to 75%.", "In the endgame you lose 60% of each."),
             ("Find boots with at least 25% Movement Speed.", "It is easier to get out of dangerous attacks."),
             ("Do the third trial for your ascendancy.", "It gives you two more ascendancy points."))
# (string, (name, what it finds))
SEARCHES = (('"boots" "movement speed"', ("Boots with Movement Speed", "All boots that make you faster.")),
            ('"level of all .* spell"', ("Spell levels", "Staves, wands, foci and amulets with levels for your spells.")))
# (time, lines of the answer, item, verdict). Without an item it answers the question. The app reads the verdict in English from it, in every language
QUESTION = "What should I do before Act 4?"
ANSWERS = (("2026-12-17 21:30:12", ("Kill Ignagduk in the Azak Bog, that gives you 30 more Spirit.", "Look for a better amulet. Yours gives the least of all your items.",
                                    "Raise your Cold Resistance: in Act 4 you lose another 10% of it."), "", ""),
           ("2026-12-18 14:00:31", ("It gives you much more Life, and more Fire and Cold Resistance than your ring.", "You lose a little Lightning Resistance, but not before Act 4."), RING, "Equip"))
KEPT = {"Entropy Vise": "It has much more Life than your gloves, but you would lose too much Lightning Resistance.", "Blight Grip": "It has much more Life than your rings, but you would lose too many resistances.",
        "Valako's Roar": "Wear it against bosses that deal a lot of lightning damage."}
BUILD = ("Entangle and Thrashing Vines do the damage, Thunderstorm lets the plants grow.", "What counts: levels of physical spells, Spell Damage, Cast Speed.", "Life and resistances come before more damage.")
# In the words of the app, see add_to_history() in server.py
HISTORY = (("2026-12-18 13:20", "Reached level 40 (from the game log)"), ("2026-12-17 20:18", "Quest reward ticked off (from the game log): Blackjaw"), ("2026-12-17 14:22", "Entropy Vise kept (in the stash)"),
           ("2026-12-17 12:40", "Behemoth Post recorded as Weapon."))


def build(base: Path, now: datetime | None = None) -> Path:
    """Makes the profile of the example character in this folder, in the language of the app. now: the moment its times are moved to."""
    word, moved = translation.ls, (now or datetime.now()) - MOMENT

    def later(m: re.Match) -> str:
        stamp = "%Y-%m-%d %H:%M:%S"[:{10: 8, 16: 14, 19: 17}[len(m[0])]]
        return (datetime.strptime(m[0], stamp) + (moved if len(m[0]) > 10 else timedelta(days=round(moved / timedelta(days=1))))).strftime(stamp)
    folder = characters.create(base, NAME, None)
    for p in sorted(EXAMPLE.rglob("*")):
        if p.is_file():
            target = folder / _TIME.sub(later, p.relative_to(EXAMPLE).as_posix())
            target.parent.mkdir(exist_ok=True)
            if p.name not in ("character.json", "pob.json"):
                target.write_text(_TIME.sub(later, p.read_text(encoding="utf-8")), encoding="utf-8")

    def store(name: str, d: dict) -> None:
        (folder / name).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    char = json.loads(_TIME.sub(later, (EXAMPLE / "character.json").read_text(encoding="utf-8")))
    done, quests = set(char.pop("quests_done")), json.loads((folder / "character.json").read_text(encoding="utf-8"))["quests"]
    quests, _ = campaign.apply_choices([{**q, "done": q["id"] in done} for q in quests], (folder / "guide.txt").read_text(encoding="utf-8"))
    store("character.json", {**char, "quests": quests})
    time = lambda text: _TIME.sub(later, text)  # noqa: E731
    lines = lambda texts, verdict="": (f"**{verdict}**\n" if verdict else "") + "\n".join(f"- {word(t)}" for t in texts)  # noqa: E731
    store("goals.json", {"goals": [{"id": f"example-{i}", "text": word(t), "done": done_, "created": time("2026-12-17 21:35")} for i, (t, done_) in enumerate(GOALS)]})
    store("endgame.json", {"checklist": [{"id": f"example-{i}", "text": word(t), "why": word(why), "important": not i, "done": False} for i, (t, why) in enumerate(CHECKLIST)], "status": time("2026-12-17 21:40:00")})
    store("search-strings.json", {"strings": [{"id": f"example-{i}", "name": word(n), "string": s, "source": "Guide", "explanation": word(e), "created": time("2026-12-17 21:45:00")} for i, (s, (n, e)) in enumerate(SEARCHES)]})
    kept = json.loads((folder / "kept.json").read_text(encoding="utf-8"))
    for x in kept["items"]:
        x["reason"] = f"({x['time'][:16]})\n{lines([KEPT[poeitem.parse(x['text'])['name']]], 'Keep')}"
    store("kept.json", kept)
    heading = lambda item: f"Check: {item}" if item else word(f"Question: {word(QUESTION)}")  # noqa: E731
    (folder / "ai-history.md").write_text("".join(f"## {time(at)} · {heading(item)}\n\n{f'### {item}' + chr(10) if item else ''}{lines(answer, verdict)}\n\n" for at, answer, item, verdict in ANSWERS), encoding="utf-8")
    history = folder / "history.md"
    history.write_text(history.read_text(encoding="utf-8").split("\n- ")[0] + "".join(f"\n- {time(at)} (App) {word(t)}" for at, t in HISTORY) + "\n", encoding="utf-8")
    knowledge = folder / "knowledge.md"
    knowledge.write_text(characters.set_knowledge_build(knowledge.read_text(encoding="utf-8"), f"## Build: {char['build']['name']}\n{lines(BUILD)}"), encoding="utf-8")
    return folder


def numbers(what: str) -> dict:
    """What Path of Building 2 has calculated for the example character, written by tools/example.py."""
    if not _NUMBERS:
        try:
            _NUMBERS.update(json.loads((EXAMPLE / "pob.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):  # the tour also works without them
            pass
    return _NUMBERS.get(what, {})


def messages(shows: tuple) -> list[str]:
    """Which examples of messages there are. shows: what the overlay says it has switched on, nothing if it is not running."""
    there = {"level": True, "card": "card" in shows, "kept": True, "ai": "answers" in shows, "tracker": "tracker" in shows}
    return [k for k, on in there.items() if on] if "messages" in shows else []
