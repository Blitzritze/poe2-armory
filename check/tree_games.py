# -*- coding: utf-8 -*-
"""Made-up games for the part that follows the passive tree in the game log (_app/tree_log.py). Run: python check/tree_games.py [games] [first number]

The log names every click and never says whether you confirmed or cancelled. Here the truth is known: a player plans points, confirms or cancels,
does that several times with the tree open, closes it and comes back. Two kinds of games:

- simple: one decision, then the tree is closed. The player answers what the app asks. Every tree has to be right in the end. Only if points were set
  and taken back in one plan that was cancelled, the app may name points that are not certain instead: the log looks the same as after a wrong click.
- several: more decisions before it is closed, and nobody answers. A tree can be wrong then, but never without a word: the app asks, or says that the
  tree needs a look, or names every point that is not certain.

Ends with 1 if one of that is not true. Needs no data of the game and no network."""
from __future__ import annotations

import collections
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_app"))
import tree_log  # noqa: E402


def made_up_tree(r: random.Random) -> tuple[dict, dict]:
    """Passives that hang together, with a few circles and dead ends as in the game."""
    K, nb = {"start": {"t": "start"}}, collections.defaultdict(set)
    for n in range(r.randint(18, 40)):
        k = f"p{n}"
        beside = r.choice(["start"] * (n < 3) + [f"p{x}" for x in range(max(0, n - 9), n)])
        K[k] = {"t": r.choice(["normal"] * 4 + ["attribute"]), "n": k, "s": []}
        others = [beside] + ([f"p{r.randrange(n)}"] if n and r.random() < .2 else [])
        for y in others:
            nb[k].add(y)
            nb[y].add(k)
    return K, dict(nb)


def holds(nodes: set, nb: dict) -> bool:
    """Whether everything still hangs on the start."""
    seen, todo = {"start"}, ["start"]
    while todo:
        for y in nb.get(todo.pop(), ()):
            if y in nodes and y not in seen:
                seen.add(y)
                todo.append(y)
    return nodes <= seen


def clicks_of(r: random.Random, plan: set, nb: dict, amount: int) -> list[tuple[str, str]]:
    """Clicks the game allows one after the other. Changes the plan."""
    out = []
    for _ in range(amount):
        new = sorted({y for x in plan | {"start"} for y in nb.get(x, ()) if y not in plan and y != "start"})
        old = sorted(k for k in plan if holds(plan - {k}, nb))
        if old and (r.random() < .3 or not new):
            k = r.choice(old)
            plan.remove(k)
            out.append(("-", k))
        elif new:
            k = r.choice(new)
            plan.add(k)
            out.append(("+", k))
    return out


def says(f: tree_log.Follower, current: dict, truth: set) -> str:
    """How the app says that the tree could be wrong. Empty if it does not."""
    log, q = current.get("log") or {}, f.question()
    if log.get("unsure"):
        return "needs a look"
    if q and q["ask"]:
        return "asks"
    if log.get("lost"):
        return "no connection"
    named = {*getattr(f, "doubtful", ()), *((q["gone"] + q["new"]) if q else ())}
    return "names the points" if set(current["nodes"]) ^ truth <= named else ""


def game(number: int, several: bool) -> tuple[str, str, bool]:
    """→ (“right” or “wrong”, what the app says about it, whether a plan with new points and ones that were taken back was cancelled)"""
    r = random.Random(f"{number} {several}")
    K, nb = made_up_tree(r)
    truth: set = set()
    clicks_of(r, truth, nb, r.randint(4, 12))
    current, n, mixed = {"nodes": dict.fromkeys(sorted(truth), "main"), "attributes": {}}, 0, False
    follower = lambda: tree_log.Follower(current, K, nb, "start")  # noqa: E731 - a new one every time, as in the app: everything has to be in the file
    for sitting in range(r.randint(1, 4)):
        for _ in range(r.randint(2, 4) if several else 1):
            plan = set(truth)
            for sign, k in (clicks := clicks_of(r, plan, nb, r.randint(1, 4))):
                n += 1
                follower().follow([(f"2026-12-20 10:00:00 {n:012d}", sign, k, str(sitting))])
            if r.random() < .65:
                truth = plan
            else:
                mixed |= len({sign for sign, _ in clicks}) > 1
        while not several and (q := follower().question()):  # answers, and takes back what the app shows as the last change if it was cancelled
            done = set(q["new"]) <= truth and not set(q["gone"]) & truth
            if not q["ask"] and done:
                break
            follower().answer(done)
    f = follower()
    return "right" if set(current["nodes"]) == truth else "wrong", says(f, current, truth), mixed


def main() -> int:
    amount, first = (int(x) for x in (sys.argv[1:] + ["2500", "0"][len(sys.argv) - 1:])[:2])
    bad = 0
    for several in (False, True):
        found = collections.Counter()
        for number in range(first, first + amount):
            *what, mixed = game(number, several)
            found[tuple(what)] += 1
            if what[0] == "wrong" and (not what[1] or not several and not mixed):
                bad += 1
                if bad <= 5:
                    print(f"  game {number} ({'several' if several else 'simple'}): {', '.join(what)}")
        print(f"{'Several decisions' if several else 'One decision'}: {amount} games")
        for (end, how), n in sorted(found.items()):
            print(f"  {n:5}  {end}{', ' + how if how else ', says nothing' if end == 'wrong' else ''}")
    print("Everything as it should be." if not bad else f"{bad} games are wrong.")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
