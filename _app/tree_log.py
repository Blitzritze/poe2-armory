# -*- coding: utf-8 -*-
"""Passive points and points from quests out of the game log (Client.txt).

The game writes a line for every click on a node of the passive tree: “Successfully allocated passive skill id: physical14, name: …”. A click is only a
plan, it counts when you confirm it, and the log says nothing about confirming or cancelling. Therefore:

- A new point next to your tree is taken over at once. If you take it back in the same sitting, it goes again.
- Taking back older points is a rebuild. It stays open until a later click proves what happened, or until you answer the question of the app.
- What does not fit is never hidden: a point without a connection or more points than your level allows lead to a hint.

The log does not contain the weapon set and the attribute you choose. Chat is thrown away while reading.
"""
from __future__ import annotations

import difflib
import re
from pathlib import Path

_LINE = re.compile(r"^(\d{4})/(\d\d)/(\d\d) (\d\d:\d\d:\d\d) (\d+) \w+ \[\w+ Client \d+\] (.*)$")
_CLICK = re.compile(r"^Successfully (un)?allocated passive skill id: (\w+)")
_LOGIN = re.compile(r"^Async connecting to \S*login|^\[SCENE\] Set Source \[\(unknown\)\]$")  # back at the selection of the characters
_AREA = re.compile(r'^Generating level \d+ area "([^"]+)"')
_PLACE = re.compile(r"^\[SCENE\] Set Source \[(.+)\]$")
_LEVEL = re.compile(r"^: (\S+?) ?[(（][^()（）]+[)）]\D*?\d+\D*$")  # the same in every language
_LIMIT = 64_000_000


# --- Reading ---------------------------------------------------------------------------------------

def _key(m: re.Match) -> str:
    """Time of a line, in the format of the app and then the running milliseconds: several clicks can be in the same second."""
    return f"{m[1]}-{m[2]}-{m[3]} {m[4]} {int(m[5]):012d}"


def _tail(path: Path, since: str) -> list[str]:
    """The lines after “since” and enough before them to know which character was playing."""
    size, amount = path.stat().st_size, 1_000_000
    while True:
        start = max(0, size - amount)
        with open(path, "rb") as f:
            f.seek(start)
            lines = f.read(size - start).decode("utf-8", "replace").splitlines()[1 if start else 0:]
        if not start or amount >= _LIMIT:
            return lines
        for z in lines:
            if m := _LINE.match(z):
                if _key(m) > since:
                    break
                if _LOGIN.match(m[6]):
                    return lines
        amount *= 4


def last_key(path: Path) -> str:
    """Time of the newest line."""
    with open(path, "rb") as f:
        f.seek(max(0, path.stat().st_size - 200_000))
        lines = f.read().decode("utf-8", "replace").splitlines()
    return next((_key(m) for z in reversed(lines) if (m := _LINE.match(z))), "")


def read(path: Path, since: str, own: str, named=lambda message: None) -> dict:
    """What happened after “since” while this character was playing:
    {"clicks": [(time, "+" or "-", id of the node, sitting)], "points": [(time, amount, id of the area, its name)], "last": time of the last line,
    "sitting": the current one}. A sitting ends with a new area, a level-up or the selection of the characters.

    named: gives the name if a message of the game is about one of the characters of the app. After the selection of the characters it is open who
    plays, the first level-up says it. Without one the clicks count, because they also have to fit the tree. If only others level up, they do not."""
    clicks, points, sitting, area, place, before, last = [], [], "", "", "", None, since
    kept, seen = {"clicks": [], "points": []}, {"own": False, "other": False}

    def end() -> None:
        if seen["own"] or not seen["other"]:
            kept["clicks"] += clicks
            kept["points"] += points
        clicks.clear()
        points.clear()
        seen.update(own=False, other=False)
    for z in _tail(path, since):
        if not (m := _LINE.match(z)):
            continue
        key, text = _key(m), m[6]
        last = max(last, key)
        if c := _CLICK.match(text):
            if key > since:
                clicks.append((key, "-" if c[1] else "+", c[2], sitting))
        elif _LOGIN.match(text):
            end()
            sitting = key
        elif a := _AREA.match(text):
            area, sitting = a[1], key
        elif (a := _PLACE.match(text)) and a[1] != "(null)":
            place = a[1]
        elif text.startswith(": "):
            level = _LEVEL.match(text)
            if who := named(text) or (level and level[1]):
                seen["own" if who == own else "other"] = True  # others can be in your party
                if level:
                    sitting = key
                before = None
            elif amount := _two_lines(before, key, text):
                if key > since:
                    points.append((key, amount, area, place))
                before = None
            else:
                before = (key, text)
    end()
    return {**kept, "last": last, "sitting": sitting}


def _two_lines(before: tuple[str, str] | None, key: str, text: str) -> int | None:
    """A quest with passive points writes two lines at once, in every language: “You have received 2 Passive Skill Points.” and the same with “Weapon
    Set”. → number of points"""
    if not before or before[0][:19] != key[:19] or before[1] == text:
        return None
    a, b = re.findall(r"\d+", before[1]), re.findall(r"\d+", text)
    if len(a) != 1 or a != b or difflib.SequenceMatcher(None, before[1], text).ratio() < 0.6:
        return None
    return int(a[0])


def places(path: Path) -> set[tuple[str, str]]:
    """(id, name) of all areas in the log."""
    out, area = set(), ""
    for z in _tail(path, ""):
        if m := _LINE.match(z):
            if a := _AREA.match(m[6]):
                area = a[1]
            elif (a := _PLACE.match(m[6])) and a[1] not in ("(null)", "(unknown)"):
                out.add((area, a[1]))
    return out


# --- Following the clicks ----------------------------------------------------------------------------

def spent(nodes: dict, K: dict) -> int:
    """Passive points in use. The two weapon sets share theirs."""
    kinds = [v for k, v in nodes.items() if not K[k].get("a")]
    return kinds.count("main") + max(kinds.count("set1"), kinds.count("set2"))


def planned(nodes: dict, clicks: list) -> dict:
    """The tree after these clicks. Taking back a point that is gone already shows: everything before was cancelled."""
    plan = dict(nodes)
    for sign, k, kind in clicks:
        if sign == "+":
            plan.setdefault(k, kind)
        elif k in plan:
            del plan[k]
        elif k in nodes:
            plan = {x: v for x, v in nodes.items() if x != k}
    return plan


class Follower:
    """Brings the current tree up to date. current: part of passive-tree.json, is changed in place. Its field “log” keeps what is not settled:
    {"until": time of the last click, "sitting", "fresh": [taken over in this sitting], "open": {"time", "clicks"}, "lost": [without a connection]}"""

    def __init__(self, current: dict, K: dict, nb: dict, start: str | None, target: dict | None = None):
        self.current, self.K, self.nb, self.start = current, K, nb, start
        self.wish = target or {}
        self.log = current.setdefault("log", {})
        self.new, self.gone, self.settled = [], [], None

    @property
    def nodes(self) -> dict:
        return self.current["nodes"]

    def linked(self, k: str, nodes: dict) -> bool:
        asc = self.K[k].get("a")
        return any(y in nodes or y == self.start or asc and y in self.K and self.K[y]["t"] == "asc-start" and self.K[y].get("a") == asc for y in self.nb.get(k, ()))

    def kind(self, k: str) -> str:
        return (self.wish.get("nodes") or {}).get(k) or "main"  # the log does not know the weapon set, the target of the guide does

    def add(self, k: str) -> None:
        if k in self.nodes:
            return
        if asc := self.K[k].get("a"):  # there is only one ascendancy: the points of an earlier one are gone
            for x in [x for x in self.nodes if self.K[x].get("a") not in (None, asc)]:
                self.drop(x)
        if not self.linked(k, self.nodes):
            if self.nodes and k not in self.log.setdefault("lost", []):
                self.log["lost"].append(k)
            return
        self.nodes[k] = self.kind(k)
        if self.K[k]["t"] == "attribute" and (choice := (self.wish.get("attributes") or {}).get(k)):
            self.current["attributes"][k] = choice
        self.new.append(k)
        self.log["fresh"].append(k)
        for x in list(self.log.get("lost") or []):  # perhaps this was the missing link
            if x in self.nodes or self.linked(x, self.nodes):
                self.log["lost"].remove(x)
                self.add(x)

    def drop(self, k: str) -> None:
        self.nodes.pop(k, None)
        self.current["attributes"].pop(k, None)
        if k in self.new:
            self.new.remove(k)
        else:
            self.gone.append(k)
        for part in ("fresh", "lost"):
            if k in self.log.get(part, ()):
                self.log[part].remove(k)

    def settle(self, confirmed: bool) -> None:
        """The end of an open rebuild."""
        plan = planned(self.nodes, self.log.pop("open")["clicks"])
        self.settled = confirmed
        if confirmed:
            for k in [k for k in self.nodes if k not in plan]:
                self.drop(k)
            for k, kind in plan.items():
                if k not in self.nodes:
                    self.nodes[k] = kind
                    self.new.append(k)

    def proof(self, sign: str, k: str, plan: dict) -> bool | None:
        """What a click in a later sitting says about an open rebuild: True = it was confirmed, False = it was cancelled."""
        old, new = k in self.nodes, k in plan
        if sign == "-":
            return None if old == new else new
        if old or new:  # an attribute can be chosen again without taking the point back
            return None if old == new or self.K[k]["t"] == "attribute" else old
        a, b = self.linked(k, self.nodes), self.linked(k, plan)
        return None if a == b else b

    def follow(self, clicks: list[tuple]) -> None:
        for key, sign, k, sitting in clicks:
            self.log["until"] = max(key, self.log.get("until") or "")
            if k not in self.K or self.K[k]["t"] in ("start", "asc-start"):
                continue
            later = self.log.get("sitting") != sitting
            if later:
                self.log.update(sitting=sitting, fresh=[])
            self.log.setdefault("fresh", [])
            if (o := self.log.get("open")) and o["sitting"] != sitting:
                verdict = self.proof(sign, k, planned(self.nodes, o["clicks"]))
                if verdict is not None:
                    self.settle(verdict)
            o = self.log.get("open")
            if sign == "+" and (not o or o["sitting"] != sitting):
                self.add(k)
            elif o:
                o["clicks"].append([sign, k, self.kind(k)])
                o["sitting"] = sitting
                if planned(self.nodes, o["clicks"]).keys() == self.nodes.keys():  # everything is as it was
                    del self.log["open"]
                    if self.K[k]["t"] == "attribute":  # taken back and set again: that is how you change an attribute, and the log does not say to which
                        self.current["attributes"].pop(k, None)
            elif k in self.log["fresh"]:
                self.drop(k)
            elif k in self.nodes:
                self.log["open"] = {"time": key[:19], "sitting": sitting, "clicks": [[sign, k, self.kind(k)]]}


def edited(current: dict, changed: set, everything: bool = False) -> None:
    """You have changed the tree yourself. What the log left open about these points is settled with that, after a screenshot all of it.

    The time of the last click stays as it is: perhaps there is one in the log that has not been read yet."""
    log = current.get("log") or {}
    if everything or changed & {c[1] for c in (log.get("open") or {}).get("clicks", [])}:
        log.pop("open", None)
    log["lost"] = [] if everything else [k for k in log.get("lost") or [] if k not in current["nodes"]]
    log["fresh"] = [k for k in log.get("fresh") or [] if k in current["nodes"]]
    current["log"] = {k: v for k, v in log.items() if v}


def question(current: dict) -> dict | None:
    """The open rebuild for the question: what would go and what would come."""
    if not (o := (current.get("log") or {}).get("open")):
        return None
    plan = planned(current["nodes"], o["clicks"])
    return {"time": o["time"], "gone": [k for k in current["nodes"] if k not in plan], "new": [k for k in plan if k not in current["nodes"]]}
