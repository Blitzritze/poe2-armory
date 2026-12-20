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


class World:
    """One possibility of what the tree in the game looks like.

    nodes: the tree before the current sitting. clicks: [sign, node, kind] of this sitting, as far as they can still be true. yes: the rebuilds
    that were confirmed in this possibility."""

    def __init__(self, nodes: dict, clicks: list | None = None, yes: list | None = None):
        self.nodes, self.clicks, self.yes = nodes, clicks or [], yes or []

    def states(self, tree: "Follower") -> list[dict]:
        """The tree at the beginning of the sitting and after each click."""
        out = [self.nodes]
        for c in self.clicks:
            out.append(tree.step(out[-1], *c) or out[-1])
        return out

    def shown(self, tree: "Follower") -> dict:
        """What is certain: new points count at once. With the first older point you take back, it is open whether you confirm it."""
        states = self.states(tree)
        if tree.nothing_gone(self.nodes, states[-1]):
            return states[-1]
        return states[next(n for n, x in enumerate(states) if not tree.nothing_gone(self.nodes, x)) - 1]


class Follower:
    """Brings the current tree up to date. current: part of passive-tree.json, is changed in place. Its field “log” keeps what is not settled:
    {"until": time of the last click, "sitting", "lost": [points without a connection], "rebuilds": [{"id", "time", "gone", "new"}] that are open,
    "worlds": all possibilities, the first one is shown}.

    A rebuild makes two possibilities out of one: confirmed and cancelled. Both are followed, and as soon as a click is impossible in one of them,
    it is dropped."""
    MOST = 16

    def __init__(self, current: dict, K: dict, nb: dict, start: str | None, target: dict | None = None):
        self.current, self.K, self.nb, self.start = current, K, nb, start
        self.wish = target or {}
        self.log = current.setdefault("log", {})
        self.before = dict(current["nodes"])
        self.worlds = [World(self._nodes(w), w.get("clicks"), w.get("yes")) for w in self.log.get("worlds") or [{}]]

    # what is stored: only the differences to the tree that is shown
    def _nodes(self, w: dict) -> dict:
        gone = set(w.get("gone") or ())
        return {**{k: v for k, v in self.current["nodes"].items() if k not in gone}, **dict(w.get("new") or ())}

    def _store(self) -> None:
        shown = self.worlds[0].shown(self)
        old, attributes = self.current["nodes"], self.current["attributes"]
        self.current["nodes"] = shown
        for k in [k for k in attributes if k not in shown]:
            del attributes[k]
        for k in shown:
            if k not in old and self.K[k]["t"] == "attribute" and (choice := (self.wish.get("attributes") or {}).get(k)):
                attributes[k] = choice
        worlds = [{"gone": [k for k in shown if k not in w.nodes], "new": [[k, v] for k, v in w.nodes.items() if shown.get(k) != v], "clicks": w.clicks, "yes": w.yes}
                  for w in self.worlds]
        self.log["worlds"] = [{k: v for k, v in w.items() if v} for w in worlds]
        for k in ("worlds", "rebuilds", "lost"):
            if not self.log.get(k) or self.log[k] == [{}]:
                self.log.pop(k, None)

    @property
    def new(self) -> list[str]:
        return [k for k in self.current["nodes"] if k not in self.before]

    @property
    def gone(self) -> list[str]:
        return [k for k in self.before if k not in self.current["nodes"]]

    def linked(self, k: str, nodes: dict) -> bool:
        asc = self.K[k].get("a")
        return any(y in nodes or y == self.start or asc and y in self.K and self.K[y]["t"] == "asc-start" and self.K[y].get("a") == asc for y in self.nb.get(k, ()))

    def kind(self, k: str) -> str:
        return (self.wish.get("nodes") or {}).get(k) or "main"  # the log does not know the weapon set, the target of the guide does

    def nothing_gone(self, before: dict, after: dict) -> bool:
        """Points of an earlier ascendancy do not count, they are gone as soon as you have another one."""
        now = {a for k in after if (a := self.K[k].get("a"))}
        return all(k in after or now and self.K[k].get("a") not in (None, *now) for k in before)

    def step(self, nodes: dict, sign: str, k: str, kind: str) -> dict | None:
        """The tree after a click, None if the click is not possible there."""
        if sign == "-":
            return {x: v for x, v in nodes.items() if x != k} if k in nodes else None
        if k in nodes:
            return nodes if self.K[k]["t"] == "attribute" else None  # an attribute can be chosen again without taking the point back
        if asc := self.K[k].get("a"):  # there is only one ascendancy: the points of an earlier one are gone
            nodes = {x: v for x, v in nodes.items() if self.K[x].get("a") in (None, asc)}
        return {**nodes, k: kind} if self.linked(k, nodes) else None

    def click(self, w: World, c: list) -> World | None:
        """If the click is not possible now, you have cancelled in between: back to the last moment of this sitting in which it is."""
        states = w.states(self)
        n = next((n for n in range(len(states) - 1, -1, -1) if self.step(states[n], *c) is not None), None)
        return None if n is None else World(w.nodes, [*w.clicks[:n], c], w.yes)

    def end_of_sitting(self, time: str) -> None:
        out, rebuild = [], None
        for w in self.worlds:
            last, sure = w.states(self)[-1], w.shown(self)
            if last.keys() == sure.keys():
                out.append(World(last, yes=w.yes))
                continue
            if not rebuild:
                rebuild = {"id": max([r["id"] for r in self.log.get("rebuilds") or []], default=0) + 1, "time": time,
                           "gone": [k for k in sure if k not in last], "new": [k for k in last if k not in sure]}
            out += [World(sure, yes=w.yes), World(last, yes=[*w.yes, rebuild["id"]])]
        if rebuild:
            self.log.setdefault("rebuilds", []).append(rebuild)
        out.sort(key=lambda w: len(w.yes))  # what is shown has as little as possible that is not certain
        self.keep(out[:self.MOST])

    def keep(self, worlds: list[World]) -> None:
        """Drops possibilities that are the same and questions that are settled."""
        out = {}
        for w in worlds:
            out.setdefault((frozenset(w.nodes), tuple(map(tuple, w.clicks))), w)
        self.worlds = list(out.values())
        answers = [{r["id"] in w.yes for w in self.worlds} for r in self.log.get("rebuilds") or []]
        self.log["rebuilds"] = [r for r, a in zip(self.log.get("rebuilds") or [], answers) if len(a) > 1]
        left = {r["id"] for r in self.log["rebuilds"]}
        for w in self.worlds:
            w.yes = [x for x in w.yes if x in left]

    def follow(self, clicks: list[tuple]) -> None:
        for key, sign, k, sitting in clicks:
            if self.log.get("sitting") != sitting:
                self.end_of_sitting((self.log.get("until") or key)[:19])
                self.log["sitting"] = sitting
            self.log["until"] = max(key, self.log.get("until") or "")
            if k in self.K and self.K[k]["t"] not in ("start", "asc-start"):
                self.take(sign, k)
        self._store()

    def take(self, sign: str, k: str) -> None:
        c = [sign, k, self.kind(k)]
        if sign == "+" and self.K[k]["t"] == "attribute" and any(x[:2] == ["-", k] for x in self.worlds[0].clicks):
            self.current["attributes"].pop(k, None)  # taken back and set again: that is how you change an attribute, and the log does not say to which
        if possible := [x for w in self.worlds if (x := self.click(w, c))]:
            self.keep(possible)
        elif sign == "+" and any(w.nodes for w in self.worlds) and not any(k in w.states(self)[-1] for w in self.worlds) and k not in (self.log.get("lost") or []):
            self.log.setdefault("lost", []).append(k)
            return
        for x in list(self.log.get("lost") or []):  # perhaps this was the missing link
            if sign == "+" and any(self.linked(x, w.states(self)[-1]) for w in self.worlds):
                self.log["lost"].remove(x)
                self.take("+", x)

    def answer(self, confirmed: bool) -> None:
        """Your answer to the oldest open question."""
        if r := next(iter(self.log.get("rebuilds") or []), None):
            self.keep([w for w in self.worlds if (r["id"] in w.yes) == confirmed] or self.worlds)
        else:
            self.keep([World(w.states(self)[-1] if confirmed else w.shown(self), yes=w.yes) for w in self.worlds])
        self._store()

    def edited(self, nodes: dict, everything: bool = False) -> None:
        """You have changed the tree yourself. What is open about these points is settled with that, after a screenshot all of it.

        The time of the last click stays as it is: perhaps there is one in the log that has not been read yet."""
        shown = self.current["nodes"]
        changed = set(shown) ^ set(nodes)
        asked = {k for r in self.log.get("rebuilds") or [] for k in (*r["gone"], *r["new"])} | {c[1] for w in self.worlds for c in w.clicks if w.shown(self).keys() != w.states(self)[-1].keys()}
        if everything or changed & asked or len(self.worlds) == 1 and not asked:
            self.worlds = [World(dict(nodes))]
            self.log.pop("rebuilds", None)
        else:
            for w in self.worlds:
                w.nodes = {**{k: v for k, v in w.nodes.items() if k not in changed}, **{k: v for k, v in nodes.items() if k in changed}}
        self.current["nodes"] = dict(nodes)
        self.log["lost"] = [] if everything else [k for k in self.log.get("lost") or [] if k not in nodes]
        self._store()

    def question(self) -> dict | None:
        """The oldest open rebuild: what would go and what would come."""
        if r := next(iter(self.log.get("rebuilds") or []), None):
            return {x: r[x] for x in ("time", "gone", "new")}
        sure, last = self.worlds[0].shown(self), self.worlds[0].states(self)[-1]
        if sure.keys() == last.keys():
            return None
        return {"time": self.log["until"][:19], "gone": [k for k in sure if k not in last], "new": [k for k in last if k not in sure]}
