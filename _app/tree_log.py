# -*- coding: utf-8 -*-
"""Passive points and points from quests out of the game log (Client.txt).

The game writes a line for every click on a node of the passive tree: “Successfully allocated passive skill id: physical14, name: …”. A click is only a
plan, it counts when you confirm it, and the log says nothing about confirming or cancelling. Therefore:

- Every change has two possibilities, confirmed and cancelled. Both are followed until a later click is impossible in one of them, or until you answer.
- New points are shown at once, because you nearly always confirm them. The page offers to take the last change back.
- Points you take back stay in the tree until it is certain that they are gone. The app asks.
- What does not fit is never hidden: a point without a connection or more points than your level allows lead to a hint.

The log does not contain the weapon set and the attribute you choose. Chat is thrown away while reading.
"""
from __future__ import annotations

import difflib
import re
from pathlib import Path

import game_language

_LINE = re.compile(r"^(\d{4})/(\d\d)/(\d\d) (\d\d:\d\d:\d\d) (\d+) \w+ \[\w+ Client \d+\] (.*)$")
_CLICK = re.compile(r"^Successfully (un)?allocated passive skill id: (\w+)")
_LOGIN = re.compile(r"^Async connecting to \S*login|^\[SCENE\] Set Source \[\(unknown\)\]$")  # back at the selection of the characters
_WINDOW = "Atlas input suspension DISABLED"  # some window was closed. Between two clicks it shows that you were not in the tree all the time
_AREA = re.compile(r'^Generating level \d+ area "([^"]+)"')
_PLACE = re.compile(r"^\[SCENE\] Set Source \[(?!\(null\)\]|\(unknown\)\])(.+)\]$")
_LEVEL = re.compile(r"^: (\S+?) ?[(（][^()（）]+[)）]\D*?\d+\D*$")  # the same in every language
_LIMIT = 64_000_000


# --- Reading ---------------------------------------------------------------------------------------

def _key(m: re.Match) -> str:
    """Time of a line, in the format of the app and then the running milliseconds: several clicks can be in the same second."""
    return f"{m[1]}-{m[2]}-{m[3]} {m[4]} {int(m[5]):012d}"


def _lines(data: bytes) -> list[str]:
    """Only a line break ends a line: other characters that Python also counts as one can be in a chat message."""
    return [z.rstrip("\r") for z in data.decode("utf-8", "replace").split("\n")]


def _tail(path: Path, since: str) -> list[str]:
    """The lines after “since” and enough before them to know which character was playing."""
    size, amount = path.stat().st_size, 1_000_000
    while True:
        start = max(0, size - amount)
        with open(path, "rb") as f:
            f.seek(start)
            lines = _lines(f.read(size - start))[1 if start else 0:]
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
        lines = _lines(f.read())
    return next((_key(m) for z in reversed(lines) if (m := _LINE.match(z))), "")


def read(path: Path, since: str, own: str, named=lambda message: None) -> dict:
    """What happened after “since” while this character was playing:
    {"clicks": [(time, "+" or "-", id of the node, sitting)], "points": [(time, amount, id of the area, its name)], "last": time of the last line,
    "sitting": the current one}. A sitting ends with a new area, a level-up of yours, the selection of the characters and sometimes when you close a window.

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
        elif text == _WINDOW:
            sitting = key
        elif a := _AREA.match(text):
            area, sitting = a[1], key
        elif (a := _PLACE.match(text)) and not game_language.act_named(a[1]):
            place = a[1]
        elif text.startswith(": "):
            level = _LEVEL.match(text)
            if who := named(text) or (level and level[1]):
                seen["own" if who == own else "other"] = True  # others can be in your party
                if level and who == own:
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
            elif (a := _PLACE.match(m[6])) and not game_language.act_named(a[1]):
                out.add((area, a[1]))
    return out


# --- Following the clicks ----------------------------------------------------------------------------

def spent(nodes: dict, K: dict) -> int:
    """Passive points in use. The two weapon sets share theirs."""
    kinds = [v for k, v in nodes.items() if not K[k].get("a")]
    return kinds.count("main") + max(kinds.count("set1"), kinds.count("set2"))


class World:
    """One possibility of what the tree in the game looks like.

    nodes: the tree before the current sitting. clicks: [sign, node, kind] of this sitting, as far as they can still be true. yes: the changes
    that are the other way round here than shown. means: the changes that are something else here than “open” says, {id: {"gone", "new", "ask"}}."""

    def __init__(self, nodes: dict, clicks: list | None = None, yes: list | None = None, means: dict | None = None):
        self.nodes, self.clicks, self.yes, self.means = nodes, clicks or [], yes or [], means or {}

    def states(self, tree: "Follower") -> list[dict]:
        """The tree at the beginning of the sitting and after each click."""
        out = [self.nodes]
        for c in self.clicks:
            out.append(out[-1] if (after := tree.step(out[-1], *c)) is None else after)  # without the last point the tree is empty
        return out

    def shown(self, tree: "Follower") -> dict:
        """What is certain: new points count at once. With the first older point you take back, it is open whether you confirm it."""
        states = self.states(tree)
        if tree.nothing_gone(self.nodes, states[-1]):
            return states[-1]
        return states[next(n for n, x in enumerate(states) if not tree.nothing_gone(self.nodes, x)) - 1]

    def otherwise(self, tree: "Follower") -> tuple[dict, bool] | None:
        """What it could be instead of what is shown, and whether the app has to ask: not for new points."""
        states, shown = self.states(tree), self.shown(tree)
        if shown.keys() != states[-1].keys():
            return states[-1], True
        n = len(self.clicks)  # the last clicks of the same kind could have been cancelled, and with them what you had taken back before and set again
        while n and (self.clicks[n - 1][0] == self.clicks[-1][0] or not tree.nothing_gone(self.nodes, states[n])):
            n -= 1
        return (states[n], False) if states[n].keys() != shown.keys() else None

    def decided(self, tree: "Follower") -> tuple[dict, dict]:
        """The tree if you have confirmed the change, and if you have cancelled it. New points are shown as confirmed, points you take back are not."""
        shown, (other, ask) = self.shown(tree), self.otherwise(tree) or (self.shown(tree), False)
        return (other, shown) if ask else (shown, other)


class Follower:
    """Brings the current tree up to date. current: part of passive-tree.json, is changed in place. Its field “log” keeps what is not settled:
    {"until": time of the last click, "sitting", "lost": [points without a connection], "open": [{"id", "time", "gone", "new", "ask"}] the changes
    that are not certain, "worlds": all possibilities, the first one is shown, "attributes": what you have chosen for points that are only in another one}.

    A change makes two possibilities out of one. As soon as a click is impossible in one of them, it is dropped. World.yes has the changes that are
    the other way round than shown."""
    MOST = 16

    def __init__(self, current: dict, K: dict, nb: dict, start: str | None, target: dict | None = None):
        self.current, self.K, self.nb, self.start = current, K, nb, start
        self.wish = target or {}
        self.log = current.setdefault("log", {})
        self.before = dict(current["nodes"])
        self.worlds = [World(self._nodes(w), w.get("clicks"), w.get("yes"), w.get("means")) for w in self.log.get("worlds") or [{}]]

    # what is stored: only the differences to the tree that is shown
    def _nodes(self, w: dict) -> dict:
        gone = set(w.get("gone") or ())
        return {**{k: v for k, v in self.current["nodes"].items() if k not in gone}, **dict(w.get("new") or ())}

    def _store(self) -> None:
        shown = self.worlds[0].shown(self)
        old, attributes = self.current["nodes"], self.current["attributes"]
        self.current["nodes"] = shown
        chosen = self.log["attributes"] = {**(self.log.get("attributes") or {}), **{k: attributes.pop(k) for k in list(attributes) if k not in shown}}
        for k in shown:
            if k not in old and self.K[k]["t"] == "attribute" and (choice := chosen.get(k) or (self.wish.get("attributes") or {}).get(k)):
                attributes[k] = choice
        possible = {k for w in self.worlds for k in (*w.nodes, *(c[1] for c in w.clicks))}
        for k in [k for k in chosen if k in shown or k not in possible]:
            del chosen[k]
        worlds = [{"gone": [k for k in shown if k not in w.nodes], "new": [[k, v] for k, v in w.nodes.items() if shown.get(k) != v], "clicks": w.clicks, "yes": w.yes, "means": w.means}
                  for w in self.worlds]
        self.log["worlds"] = [{k: v for k, v in w.items() if v} for w in worlds]
        for k in ("worlds", "open", "lost", "attributes"):
            if not self.log.get(k) or self.log[k] == [{}]:
                self.log.pop(k, None)

    def choose(self, attributes: dict) -> None:
        """Takes over the attributes you have chosen, also for points that only come with your answer."""
        self.current["attributes"].update(attributes)
        self._store()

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
        if self.linked(k, nodes):
            return {**nodes, k: kind}
        # Some ascendancies begin with a passive that costs nothing (“Sanguimancy”). You have it from the start, whether the log says so or not
        free = next((y for y in self.nb.get(k, ()) if self.K.get(y, {}).get("f") and not self.K[y].get("u") and self.linked(y, nodes)), None)
        return {**nodes, free: "main", k: kind} if free else None

    def fits(self, k: str, nodes: dict) -> bool:
        """Whether a point has a connection there and nothing else goes, for example what you have in another ascendancy since then."""
        after = self.step(nodes, "+", k, "main")
        return k in nodes or after is not None and nodes.keys() <= after.keys()

    def click(self, w: World, c: list) -> World | None:
        """If the click is not possible now, you have cancelled in between: back to the last moment of this sitting in which it is."""
        states = w.states(self)
        n = next((n for n in range(len(states) - 1, -1, -1) if self.step(states[n], *c) is not None), None)
        return None if n is None else World(w.nodes, [*w.clicks[:n], c], w.yes, w.means)

    def end_of_sitting(self, time: str) -> None:
        certain = [r for r in self.log.get("open") or [] if not r["ask"]]  # new points from the time before: nothing speaks against them
        if certain:  # where you have also taken something back with them, the app still has to ask
            self.keep([w for w in self.worlds if not any(r["id"] in w.yes and not self.here(r, w)["ask"] for r in certain)] or self.worlds)
        out, change = [], None
        for w in self.worlds:
            shown, other = w.shown(self), w.otherwise(self)
            if not other:
                out.append(World(shown, yes=w.yes, means=w.means))
                continue
            if not change:
                change = {"id": max([r["id"] for r in self.log.get("open") or []], default=0) + 1, "time": time, **self.difference(shown, *other)}
            confirmed, cancelled = w.decided(self)  # the same clicks can be new points in one possibility and a rebuild in another, but your answer means the same in all of them
            first, second = (cancelled, confirmed) if change["ask"] else (confirmed, cancelled)
            here = {"gone": [k for k in cancelled if k not in confirmed], "new": [k for k in confirmed if k not in cancelled], "ask": change["ask"] or other[1]}
            means = w.means if {**change, **here} == change else {**w.means, str(change["id"]): here}
            out += [World(first, yes=w.yes, means=means), World(second, yes=[*w.yes, change["id"]], means=means)]
        if change:
            self.log.setdefault("open", []).append(change)
        out.sort(key=self.unlikely)
        self.keep(out[:self.MOST])

    @staticmethod
    def here(r: dict, w: World) -> dict:
        """What this change is in this possibility. The same clicks can only bring new points in one and take some back in another."""
        return {**r, **w.means.get(str(r["id"]), {})}

    def unlikely(self, w: World) -> int:
        """How many changes are different from what is shown until you have answered: new points count at once, points you take back stay."""
        return sum((r["id"] in w.yes) == (self.here(r, w)["ask"] == r["ask"]) for r in self.log.get("open") or [])

    @staticmethod
    def difference(shown: dict, other: dict, ask: bool) -> dict:
        """What the player has done: for a question what would change, for new points what has changed."""
        old, new = (shown, other) if ask else (other, shown)
        return {"gone": [k for k in old if k not in new], "new": [k for k in new if k not in old], "ask": ask}

    def keep(self, worlds: list[World]) -> None:
        """Drops changes that are certain or make no difference any more, and possibilities that are the same. Two ways to the same tree stay as long as an answer can tell them apart."""
        open_ = list(self.log.get("open") or [])
        same = lambda w, without=None: (frozenset(w.nodes), tuple(map(tuple, w.clicks)), frozenset(w.yes) - {without})  # noqa: E731
        for r in list(open_):
            yes, no = ({same(w, r["id"]) for w in worlds if (r["id"] in w.yes) == answer} for answer in (True, False))
            if not yes or not no or yes == no:
                open_.remove(r)
                for w in worlds:
                    w.yes, w.means = [x for x in w.yes if x != r["id"]], {k: x for k, x in w.means.items() if k != str(r["id"])}
        self.log["open"] = open_
        self.worlds = sorted(list({same(w): w for w in reversed(worlds)}.values())[::-1], key=self.unlikely)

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
            if sign == "+" and x in self.log["lost"] and any(self.fits(x, w.states(self)[-1]) for w in self.worlds):  # not one that has already come with another
                self.log["lost"].remove(x)
                self.take("+", x)

    def asked(self) -> dict | None:
        """What to ask first: what is not shown yet, the oldest first. Otherwise the last change."""
        open_, w = self.log.get("open") or [], self.worlds[0]
        other = w.otherwise(self)
        now = other and {"id": None, "time": (self.log.get("until") or "")[:19], **self.difference(w.shown(self), *other)}
        open_ = [self.here(r, w) for r in open_]  # in the possibility that is shown: the one it was written for can be impossible by now
        return next((r for r in open_ if r["ask"]), None) or now or (open_[-1] if open_ else None)

    def answer(self, confirmed: bool) -> None:
        """Your answer to question()."""
        if not (r := self.asked()):
            return
        if r["id"] is None:
            self.keep([World(w.decided(self)[not confirmed], yes=w.yes, means=w.means) for w in self.worlds])
        else:  # new points are shown already, points you take back are not
            yes = confirmed == next(x["ask"] for x in self.log["open"] if x["id"] == r["id"])
            self.keep([w for w in self.worlds if (r["id"] in w.yes) == yes] or self.worlds)
        self._store()

    def edited(self, nodes: dict, everything: bool = False) -> None:
        """You have changed the tree yourself. What is open about these points is settled with that, after a screenshot all of it.

        The time of the last click stays as it is: perhaps there is one in the log that has not been read yet."""
        shown = self.current["nodes"]
        changed = set(shown) ^ set(nodes)
        kinds = {k: v for k, v in nodes.items() if shown.get(k) != v}  # the weapon set is not in the log: what you choose has to stay, also for the point you have just set
        asked = {k for r in (*(self.log.get("open") or []), *(m for w in self.worlds for m in w.means.values())) for k in (*r["gone"], *r["new"])} | {c[1] for w in self.worlds for c in w.clicks}
        if everything or changed & asked or len(self.worlds) == 1 and not asked:
            self.worlds = [World(dict(nodes))]
            self.log.pop("open", None)
        else:
            for w in self.worlds:
                w.nodes = {**{k: kinds.get(k, v) for k, v in w.nodes.items() if k not in changed}, **{k: v for k, v in nodes.items() if k in changed}}
                w.clicks = [[sign, k, kinds.get(k, v)] for sign, k, v in w.clicks]
        self.current["nodes"] = dict(nodes)
        self.log["lost"] = [] if everything else [k for k in self.log.get("lost") or [] if k not in nodes]
        self._store()

    def question(self) -> dict | None:
        """{"time", "gone", "new", "ask"}: what you have done in the game and whether the app needs your answer."""
        return (r := self.asked()) and {x: r[x] for x in ("time", "gone", "new", "ask")}
