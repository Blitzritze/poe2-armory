# -*- coding: utf-8 -*-
"""Passive tree: official tree data from GGG (github.com/grindinggear/poe2-skilltree-export),
current and target tree of the character, summary for the AI.

Data and graphics belong to GGG. They are only cached locally (folder tree-data\\)
and not passed on.
"""
from __future__ import annotations

import contextlib
import functools
import heapq
import itertools
import json
import math
import re
import shutil
import threading
import time
import urllib.request
from collections import deque
from pathlib import Path

import network
import translation
import trouble

VERSION = "1.0.1"  # a newer tree comes with an update of the app: raise this and COMMIT, then every installation loads it and keeps the old one until it is there
COMMIT = "1a72b08b75823aae3110523a81f164a99511e7e7"  # of this version in GGG's export. Not every version has a tag there
FORMAT = 5  # raise this when the structure of compact.json changes
DIR = Path(__file__).resolve().parent / "tree-data"
SOURCE = f"https://raw.githubusercontent.com/grindinggear/poe2-skilltree-export/{COMMIT}/"
UA = {"User-Agent": "PoE2-Armory-local/1.0 (private tool)"}
SPRITES = ("skills", "skills-disabled", "frame", "jewel")
KINDS = ("main", "set1", "set2")
_LOCK, _SHORT = threading.Lock(), threading.Lock()
_COMPACT: dict | None = None
_GRAPH: dict | None = None
_OWN: tuple[dict | None, dict] = None, {}  # the tree that is loaded, and its passives as some classes have them
_RETRY = {"at": 0.0}  # after a failed attempt to load a newer tree


# --- Loading and compressing the data ----------------------------------------------------------

OFFLINE = False  # --offline


def _whole(head: bytes, size: int) -> bool:
    """A picture says at its beginning how long it is."""
    return head[:4] == b"RIFF" and size >= int.from_bytes(head[4:8], "little") + 8


def _load(rel: str, target: Path) -> None:
    if OFFLINE:
        raise trouble.Said("not loaded yet, and the app was started with --offline")
    req = urllib.request.Request(SOURCE + rel, headers=UA)
    with network.urlopen(req, timeout=30) as r:
        data = r.read()
    if rel.endswith(".webp") and not _whole(data, len(data)) or rel.endswith(".json") and not isinstance(json.loads(data), dict):
        raise ValueError(f"{rel}: not the expected file")  # for example the login page of a Wi-Fi
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_bytes(data)
    translation.patiently(tmp.replace, target)


def image_files(class_: str) -> list[str]:
    names = [f"{s}.{e}" for s in SPRITES for e in ("json", "webp")]
    return names + [f"background-{class_.lower()}.json", f"background-{class_.lower()}.webp"]


def pictures(class_text: str) -> dict[str, str]:
    """{name: state of the file} of the pictures that are on this PC. It becomes a part of their address."""
    out = {}
    for n in image_files((find_class(class_text)[0] or {}).get("name", "Druid")):
        with contextlib.suppress(OSError):
            s = (DIR / "assets" / n).stat()
            out[n] = f"{s.st_mtime_ns:x}-{s.st_size:x}"
    return out


def ensure(class_: str = "Druid", progress=lambda i, n: None) -> None:
    """Loads missing files once from GGG's export on GitHub, and everything again when the app wants a newer version of the tree."""
    with _LOCK:
        if outdated():
            if time.monotonic() < _RETRY["at"]:
                return
            try:
                _renew(class_, progress)
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
                _RETRY["at"] = time.monotonic() + 3600
                translation.report(f"The new passive tree could not be loaded, the old one stays: {e}")
                return
        files = [] if _readable(DIR / "data.json") else [("data.json", DIR / "data.json")]
        files += [("assets/" + n, p) for n in image_files(class_) if not _readable(p := DIR / "assets" / n)]
        for i, (name, target) in enumerate(files):
            progress(i, len(files))
            _load(name, target)


def _readable(p: Path) -> bool:
    """A file that was cut off is loaded again."""
    try:
        with open(p, "rb") as f:
            if p.suffix == ".webp":
                return _whole(f.read(8), p.stat().st_size)
            f.seek(-1, 2)
            return f.read(1) == b"}"
    except OSError:
        return False


def _stored() -> dict:
    try:
        d = json.loads(translation.read_bytes(DIR / "compact.json"))
        return d if d.get("nodes") and d.get("classes") and d.get("edges") else {}
    except (OSError, ValueError, AttributeError):
        return {}


def outdated() -> bool:
    return (DIR / "compact.json").exists() and (_COMPACT or _stored()).get("version", VERSION) != VERSION


def _renew(class_: str, progress=lambda i, n: None) -> None:
    """Loads all files of the new version next to the old ones and only replaces them when they are complete and can be read."""
    global _COMPACT, _GRAPH
    new = DIR / "new"
    shutil.rmtree(new, ignore_errors=True)
    old_backgrounds, files = {p.name for p in (DIR / "assets").glob("background-*")}, image_files(class_)
    progress(0, len(files) + 1)
    _load("data.json", new / "data.json")
    compressed = _compress(json.loads((new / "data.json").read_text(encoding="utf-8")))
    if len(compressed["nodes"]) < 2000 or not any(c["ascendancies"] for c in compressed["classes"]):
        raise ValueError(f"incomplete: {len(compressed['nodes'])} nodes")
    for i, n in enumerate(files, 1):
        progress(i, len(files) + 1)
        _load("assets/" + n, new / "assets" / n)
    (DIR / "assets").mkdir(parents=True, exist_ok=True)
    for n in old_backgrounds - set(image_files(class_)):
        (DIR / "assets" / n).unlink()  # loaded again when you play this class
    for p in (new / "assets").iterdir():
        translation.patiently(p.replace, DIR / "assets" / p.name)
    translation.patiently((new / "data.json").replace, DIR / "data.json")
    _write_compact(compressed)
    shutil.rmtree(new, ignore_errors=True)
    _COMPACT, _GRAPH = compressed, None
    node_ids.cache_clear()
    translation.report(f"New passive tree: version {VERSION}")


def existing() -> bool:
    """Whether the tree can be drawn without loading anything."""
    try:
        return bool(compact(load=False))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


_MARKUP = re.compile(r"\[([^\]|]+)\|([^\]]+)\]|\[([^\]]+)\]")


def clean(t: str) -> str:
    t = re.sub(r"<\w+>\{([^{}]*)\}", r"\1", t)  # <underline>{Into The Shadows}
    return _MARKUP.sub(lambda m: m.group(2) or m.group(3) or m.group(1), t)


def _texts(n: dict) -> dict:
    """How a passive is called, its picture and what it does."""
    return {"n": clean(n.get("name") or ""), "i": n.get("icon") or "", "s": [clean(s) for s in n.get("stats", [])]}


def _compress(d: dict) -> dict:
    N, G = d["nodes"], d["groups"]
    nodes, edges, seen_edges = {}, [], set()
    for k, n in N.items():
        if k == "root" or "x" not in n or n.get("isMastery"):
            continue
        if n.get("classStartIndex") is not None:
            t = "start"
        elif n.get("isAscendancyStart"):
            t = "asc-start"
        elif n.get("isKeystone"):
            t = "keystone"
        elif n.get("isNotable"):
            t = "notable"
        elif n.get("isJewelSocket"):
            t = "jewel"
        elif n.get("isGenericAttribute"):
            t = "attribute"
        else:
            t = "normal"
        e = {"x": round(n["x"], 1), "y": round(n["y"], 1), "t": t, **_texts(n)}
        if n.get("ascendancyId"):
            e["a"] = n["ascendancyId"]
        if n.get("classStartIndex") is not None:
            e["k"] = n["classStartIndex"]
        if n.get("isJewelSocket") and t != "jewel":
            e["j"] = 1  # a notable that holds a jewel: Crystalline Phylactery of the Lich
        if n.get("grantedPassivePoints"):
            e["p"] = n["grantedPassivePoints"]
        if n.get("isFree") or n.get("isMultipleChoiceOption"):
            e["f"] = 1  # costs no point
        nodes[k] = e
    for k, n in N.items():
        if k not in nodes:
            continue
        conn = {c["to"]: c for c in n.get("connections", [])}
        for o in n["out"] + n["in"]:
            if o not in nodes or o == k or (min(k, o), max(k, o)) in seen_edges:  # “Grenade Damage” is connected with itself there
                continue
            m = N[o]
            if bool(n.get("ascendancyId")) != bool(m.get("ascendancyId")):
                continue  # the game does not draw class start -> ascendancy start as a line
            if nodes[k]["t"] == "start" and nodes[o]["t"] == "start":
                continue
            seen_edges.add((min(k, o), max(k, o)))
            c = conn.get(o) or {cc["to"]: cc for cc in m.get("connections", [])}.get(k)
            edge = [k, o]
            if c and c.get("orbit", 0) != 0:
                edge += [round(c["orbitX"], 1), round(c["orbitY"], 1)]
            elif not c and n["group"] == m["group"] and n["orbit"] == m["orbit"] and n["orbit"] > 0:
                g = G[str(n["group"])]
                edge += [round(g["x"], 1), round(g["y"], 1)]
            edges.append(edge)
    # The game does not show nodes without any connection (notables for anointing, special sockets) in the tree
    connected = {x for e in edges for x in e[:2]}
    nodes = {k: v for k, v in nodes.items() if k in connected or v["t"] in ("start", "asc-start")}
    for k, v in nodes.items():  # only there while these are allocated. A number that is no passive stands for a choice inside of one, and nobody knows what you have chosen
        if (needs := [str(x) for x in (N[k].get("unlockConstraint") or {}).get("nodes") or []]) and all(x in nodes for x in needs):
            v["u"] = needs
    classes, by_class, other = [], {}, d.get("skillOverrides") or {}
    starts = {tuple(n.get("classStartIndex")): k for k, n in N.items() if n.get("classStartIndex") is not None}
    asc_starts = {n.get("ascendancyId"): k for k, n in N.items() if n.get("isAscendancyStart")}
    for i, c in enumerate(d["classes"]):
        start = next((k for idx, k in starts.items() if i in idx), None)
        asc = []
        for a in c.get("ascendancies", []):
            aid = a.get("id") or a.get("name")
            if s := asc_starts.get(aid):
                title = clean(N[s].get("name") or "")  # the start has a working title for some: “Brute” for the Warbringer, “Master of the Elements” for the Invoker
                name = clean(a.get("name") or "") or title or aid
                nodes[s]["n"] = name
                asc.append({"id": aid, "name": name, "start": s, **({"title": title} if title not in ("", name) else {})})
            elif s := next((asc_starts[of] for k in a.get("overridePairs") or {} if (of := N.get(k, {}).get("ascendancyId")) in asc_starts), None):
                asc.append({"id": aid, "name": (name := clean(a.get("name") or "") or aid), "start": s})  # the Abyssal Lich has the passives of the Lich, some of them changed
                by_class[aid] = {s: {**_texts(N[s]), "n": name}}
        classes.append({"name": c["name"], "start": start, "ascendancies": asc})
    for own in (x for c in d["classes"] for x in (c, *c.get("ascendancies", []))):  # a Witch has “Raw Destruction” instead of “Raw Power”
        pairs = ((k, _texts(other[str(o)])) for k, o in (own.get("overridePairs") or {}).items() if k in nodes and str(o) in other)
        if changed := {k: x for k, x in pairs if any(x[f] != nodes[k][f] for f in x)}:
            by_class.setdefault(own.get("id") or own["name"], {}).update(changed)
    return {"version": VERSION, "format": FORMAT, "bounds": [d["min_x"], d["min_y"], d["max_x"], d["max_y"]],
            "classes": classes, "nodes": nodes, "edges": edges, "by_class": by_class}


def _write_compact(d: dict) -> None:
    translation.save(DIR / "compact.json", json.dumps(d, ensure_ascii=False, separators=(",", ":")))


def compact(load: bool = True) -> dict:
    """load: files that are missing or damaged are loaded, otherwise it raises OSError."""
    global _COMPACT
    if _COMPACT is None:
        with _SHORT:  # the page asks for several things at once: the first request does the work, the others wait
            if _COMPACT is None:
                _COMPACT = _short_form(load)
    return _COMPACT


_DAMAGED: dict = {"files": None}


def there() -> bool:
    """Whether the tree is on this PC and can be read. A damaged file is as good as none: only what needs the tree does without it, until it is loaded again."""
    if not (DIR / "compact.json").exists():
        return False
    if _COMPACT is not None:
        return True
    files = [(str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in (DIR / "compact.json", DIR / "data.json") if p.exists()]
    if files == _DAMAGED["files"]:
        return False
    try:
        return bool(compact(load=False))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        _DAMAGED["files"] = files
        translation.report(f"The files of the passive tree cannot be read, the app loads them again: {e}")
        return False


def _whole_data(load: bool = True) -> dict:
    """The file of Grinding Gear Games. One that cannot be read is loaded again."""
    for again in (load, False):
        if _readable(DIR / "data.json"):
            try:
                d = json.loads((DIR / "data.json").read_text(encoding="utf-8"))
                if d["nodes"]:
                    return d
            except (ValueError, KeyError, TypeError):
                pass
        if again:
            (DIR / "data.json").unlink(missing_ok=True)
            ensure()
    raise OSError(DIR / "data.json")


def _short_form(load: bool = True) -> dict:
    known = _stored()
    if known.get("format") == FORMAT:
        return known
    d = _compress(_whole_data(load))
    d["version"] = known.get("version", VERSION)  # the stored data can be from an older version
    _write_compact(d)
    return d


@functools.cache
def node_ids() -> dict[str, str]:
    """{id as build files and the game log use it: key of the node}, e.g. {"strength89": "32194"}."""
    return {n["id"]: k for k, n in _whole_data()["nodes"].items() if n.get("id")}


def stored_version() -> str | None:
    """Of the tree that is in use, None without one. It is an older one than VERSION as long as the new one could not be loaded."""
    try:
        return compact().get("version") if existing() else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def compact_bytes() -> bytes:
    compact()
    return translation.read_bytes(DIR / "compact.json")


# --- Class, graph -----------------------------------------------------------------------------

def _first(things: list[dict], text: str) -> dict | None:
    """The one that is named first, as a whole word: a Witchhunter is not a Witch."""
    places = [(m.start(), i) for i, x in enumerate(things) if (m := re.search(rf"\b{re.escape(x['name'].lower())}\b", text))]
    return things[min(places)[1]] if places else None


def find_class(text: str) -> tuple[dict | None, dict | None]:
    """Finds class and ascendancy of the tree data in “Druid / Oracle (…)”. In brackets is the name of the build, and “Witch (Blood Mage Comet)” is no Blood Mage yet."""
    own = (text or "").lower().split("(")[0].rstrip()
    class_ = _first([c for c in compact()["classes"] if c["ascendancies"]], own)
    asc = None
    if class_:  # until 1.12.1 the app used the working titles
        asc = _first(class_["ascendancies"], own) or next((a for a in class_["ascendancies"] if a.get("title") and own.endswith(f"/ {a['title'].lower()}")), None)
    return class_, asc


def in_name(text: str) -> str | None:
    """The ascendancy of the class that is only in the name of the build: the player has not chosen one in the app yet."""
    class_, asc = find_class(text)
    found = _first(class_["ascendancies"], text.lower().partition("(")[2]) if class_ and not asc else None
    return found and found["name"]


def own_versions(by_class: dict | None, class_: dict | None, asc: dict | None) -> dict:
    """The passives that are different for this class or this ascendancy, out of {name of the class or id of the ascendancy: {passive: …}}."""
    return {k: x for own in (class_, asc) if own for k, x in ((by_class or {}).get(own.get("id") or own["name"]) or {}).items()}


def passives(class_: dict | None, asc: dict | None) -> dict:
    """All passives with the names, pictures and values they have for this class and this ascendancy. Everything else about them is the same for everybody."""
    global _OWN
    d, who = compact(), tuple(x["name"] for x in (class_, asc) if x)
    if _OWN[0] is not d:
        _OWN = d, {}
    known = _OWN[1]
    if who not in known:
        known[who] = {**d["nodes"], **{k: {**d["nodes"][k], **x} for k, x in own_versions(d.get("by_class"), class_, asc).items()}}
    return known[who]


def graph() -> dict:
    global _GRAPH
    if _GRAPH is None:
        nb: dict[str, set] = {}
        for e in compact()["edges"]:
            nb.setdefault(e[0], set()).add(e[1])
            nb.setdefault(e[1], set()).add(e[0])
        _GRAPH = nb
    return _GRAPH


def locked(k: str, nodes) -> bool:
    """Some passives are only there while others are allocated: the “Paths Not Taken” of an Oracle, and the last one of some groups."""
    return any(x not in nodes for x in compact()["nodes"].get(k, {}).get("u", ()))


def connected_nodes(nodes: set, start: str, asc_start: str | None) -> set:
    """Keeps only nodes that can be reached from the class start (or the ascendancy start)."""
    nb, K = graph(), compact()["nodes"]
    ok = set()
    for begin in ({start} - {None}, begin_of(asc_start)):
        q, seen = deque(begin), set(begin)
        while q:
            x = q.popleft()
            for y in nb.get(x, ()):
                if y in nodes and y not in seen and K[y]["t"] != "start":
                    seen.add(y)
                    q.append(y)
        ok |= seen & nodes
    return ok


def apart(nodes: dict, begin: set) -> dict[str, str]:
    """Passives the game does not allow where they are, with their names: behind a point of one weapon set and not of the same set. Path of Building 2 leaves them out."""
    K = compact()["nodes"]
    return {k: K[k]["n"] for k in sorted(connected(set(nodes), begin) - connected(set(nodes), begin, nodes), key=lambda k: K[k]["t"] == "attribute")}


def _holds(kinds: dict, x: str, y: str) -> bool:
    """Whether y can hang on x: behind a point of one weapon set there are only points of the same set."""
    return kinds.get(x, "main") in ("main", kinds.get(y, "main"))


def next_nodes(current: set, target: set, start: str, asc_start: str | None, n: int = 8, steps: dict | None = None, free: int = 0, kinds: dict | None = None) -> list[str]:
    """Order of the target nodes that are still missing: always only nodes next to the current tree;
    first those that lead to the next missing notable the fastest. steps: order of the guide, if it gives one.
    free: ascendancy points that can be used now. As many of the ascendancy come first and the others last, every level-up brings a point for the tree.
    kinds: what the passives of both trees count for. A main point does not hang on one of a weapon set, unless nothing else is left.
    What is not there yet comes last, because something else of the target makes it appear. What costs nothing is no suggestion for a point, it only holds others."""
    nb, K = graph(), compact()["nodes"]
    missing = {k for k in target - current if not K[k].get("f")}
    costs_nothing = target - current - missing
    important = {k for k in missing if K[k]["t"] in ("notable", "keystone", "jewel")}

    def distance(k: str) -> int:
        if k in important:
            return 0
        q, seen = deque([(k, 0)]), {k}
        while q:
            x, d = q.popleft()
            for y in nb.get(x, ()):
                if y in missing and y not in seen:
                    if y in important:
                        return d + 1
                    seen.add(y)
                    q.append((y, d + 1))
        return 99

    owned = set(current) | {start} | begin_of(asc_start)
    order = []
    while missing - set(order) and len(order) < n:
        while beside := {k for k in costs_nothing - owned if not locked(k, owned) and not owned.isdisjoint(nb.get(k, ()))}:
            owned |= beside
        beside = {k: {y for y in nb.get(k, ()) if y in owned} for k in missing - set(order)}
        border = [k for k, ys in beside.items() if any(_holds(kinds or {}, y, k) for y in ys)] or [k for k, ys in beside.items() if ys]
        if not border:
            break
        now = [k for k in border if K[k].get("a") and points([k]) <= free]
        border.sort(key=lambda k: (locked(k, owned), 0 if k in now else 2 if K[k].get("a") else 1, (steps or {}).get(k, 999), distance(k), K[k]["t"] != "notable", K[k]["n"]))
        order.append(border[0])
        owned.add(border[0])
        free -= points(border[:1]) if border[0] in now else 0
    return order


MAX_LEVEL, MAX_POINTS, MAX_ASCENDANCY = 100, 123, 8  # 99 passive points from levels and 24 from quests, 2 ascendancy points from each of four trials


def points(passives) -> int:
    """What they cost. Some of an ascendancy are free."""
    K = compact()["nodes"]
    return sum(not K.get(k, {}).get("f") for k in passives)


def given(asc: dict | None) -> set:
    """What you get together with an ascendancy, for example “Sanguimancy” as a Blood Mage. Everything else hangs on it, and nobody can take it back."""
    K = compact()["nodes"]
    return {k for k in graph().get(asc.get("start"), ()) if K[k].get("f") and not K[k].get("u")} if asc else set()


def begin_of(asc_start: str | None) -> set:
    """Where the points of an ascendancy begin: its start and what you get together with it."""
    return {asc_start} | given({"start": asc_start}) if asc_start else set()


def with_given(nodes: dict, asc: dict | None) -> dict:
    """The allocated passives with what you get together with the ascendancy: neither a picture nor the game log has to name it."""
    return {**dict.fromkeys(sorted(given(asc)), "main"), **nodes}


def connected(nodes: set, begin: set, kinds: dict | None = None) -> set:
    """begin and everything of `nodes` that can be reached from there without leaving them. kinds: “set1” and “set2” only hold points of the same weapon set."""
    nb, kinds, reached, q = graph(), kinds or {}, set(begin), deque(begin)
    while q:
        x = q.popleft()
        for y in nb.get(x, ()):
            if y not in reached and y in nodes and _holds(kinds, x, y):
                reached.add(y)
                q.append(y)
    return reached


def branches(nodes: set, begin: set, removable: set, most: int, kinds: dict | None = None) -> dict[frozenset, str]:
    """What is lost with a passive: itself and everything that is only connected through it, as {group: passive}. Only groups of at most `most` points that may all be taken back."""
    nb, kinds = graph(), kinds or {}
    holds = lambda x, y: kinds.get(x, "main") in ("main", kinds.get(y, "main"))  # noqa: E731
    reached, before, q = list(begin), {}, deque(begin)  # one way to every passive
    while q:
        x = q.popleft()
        for y in nb.get(x, ()):
            if y in nodes and y not in before and y not in begin and holds(x, y):
                before[y] = x
                reached.append(y)
                q.append(y)
    behind = {k: set() for k in reached}  # whose way leads through it: nothing else can lose its connection
    for y in reversed(reached):
        if y in before:
            behind[before[y]] |= behind[y] | {y}
    loose, out = nodes - behind.keys() - begin, {}
    for k in removable:
        lost = behind.get(k, set())
        q = deque(y for y in lost if any(x != k and x in behind and x not in lost and holds(x, y) for x in nb.get(y, ())))
        other = set(q)  # there is another way to them
        while q:
            x = q.popleft()
            for y in nb.get(x, ()):
                if y in lost and y not in other and holds(x, y):
                    other.add(y)
                    q.append(y)
        group = frozenset((lost - other | loose | {k}) & nodes - begin)
        if points(group) <= most and group <= removable:
            out[group] = k
    return dict(sorted(out.items(), key=lambda x: (len(x[0]), sorted(x[0]))))


TRIES = 1000  # of one search, a few seconds at most. Trees with up to two rings of passives needed at most a hundred, with four or more and many points to take back it can be thousands
_LAST, _SEARCH = [], threading.Lock()


class TooManyWays(Exception):
    """The search has given up, so nobody knows the best answer."""


def cheapest(nodes: set, begin: set, loss: dict[frozenset, float], need: int, more: int = 2, kinds: dict | None = None) -> list[frozenset] | None:
    """The branches that are the easiest to do without, None if there are not enough. The page asks for the same again whenever it draws, so the last answer is kept."""
    question = (graph(), compact()["nodes"], frozenset(nodes), frozenset(begin), frozenset(loss.items()), need, more, frozenset((kinds or {}).items()))
    with _SEARCH:  # who asks the same at the same time waits for the answer
        if not _LAST or _LAST[0] != question:
            try:
                answer = _cheapest(nodes, begin, loss, need, more, kinds)
            except TooManyWays:
                answer = TooManyWays
            _LAST[:] = question, answer
        answer = _LAST[1]
    if answer is TooManyWays:
        raise TooManyWays
    return answer


def _cheapest(nodes: set, begin: set, loss: dict[frozenset, float], need: int, more: int, kinds: dict | None) -> list[frozenset] | None:
    """The branches with at least `need` points in total (at most `more` above) that cost the least together, and without which everything else stays connected. loss: what each branch costs.
    In a ring any passive can go alone, but two of them take the connection of the ones between them. Then each of these has to stay in turn, or what is between them goes as well: the cheapest first, so the first that fits is the best."""
    cost, most, heap, count, tries = {}, need + more, [], itertools.count(), itertools.count()
    there = [k for k in nodes if not locked(k, nodes)]  # and gone together with a passive they need
    for g in sorted(loss, key=len):  # of every passive alone
        if len(top := [k for k in g if k not in cost]) == 1:
            cost[top[0]] = loss[g] - sum(cost[k] for k in g if k in cost)

    def apart(gone: frozenset) -> set:
        stay = connected(nodes - gone, begin, kinds)
        while lost := {k for k in there if k in stay and locked(k, stay)}:
            stay = connected(stay - lost, begin, kinds)
        return nodes - gone - stay

    def add(gone: frozenset, stay: frozenset) -> None:
        gone |= apart(gone)
        if gone <= cost.keys() - stay and (n := points(gone)) <= most:
            if next(tries) == TRIES:
                raise TooManyWays
            groups = branches(nodes - gone, begin, cost.keys() - gone - stay, most - n, kinds)
            if (best := _least({g: sum(cost[k] for k in g) for g in groups}, need - n, most - n)) is not None:
                heapq.heappush(heap, (sum(cost[k] for k in gone.union(*best)), next(count), gone, stay, [(g, groups[g]) for g in best]))
    add(frozenset(), frozenset())
    while heap:
        _, _, gone, stay, best = heapq.heappop(heap)
        if not apart(all_ := gone.union(*(g for g, _ in best))):
            return [g for g in loss if g <= all_ and not any(g < h <= all_ for h in loss)]
        for x in best[:]:  # what is not to blame
            if apart(gone.union(*(g for g, _ in best if g is not x[0]))):
                best.remove(x)
        for i, (_, k) in enumerate(best):
            add(gone.union(*(g for g, _ in best[:i])), stay | {k})
        add(gone.union(*(g for g, _ in best)), stay)
    return None


def _least(loss: dict[frozenset, float], need: int, limit: int) -> list[frozenset] | None:
    """The groups with `need` to `limit` points in total that cost the least together. Groups contain each other or have nothing in common."""
    groups, inside = sorted(loss, key=len), {}
    for i, g in enumerate(groups):  # every group belongs into the smallest one that contains it
        inside.setdefault(next((h for h in groups[i + 1:] if g < h), None), []).append(g)

    def best(g: frozenset | None) -> dict[int, tuple[float, list[frozenset]]]:
        table: dict[int, tuple[float, list[frozenset]]] = {0: (0.0, [])}
        for child in inside.get(g, []):
            new, theirs = dict(table), best(child)
            for n, (cost, chosen) in table.items():
                for m, (cost2, chosen2) in theirs.items():
                    if m and n + m <= limit and (n + m not in new or cost + cost2 < new[n + m][0]):
                        new[n + m] = (cost + cost2, chosen + chosen2)
            table = new
        if g is not None and 0 < (n := points(g)) <= limit and (n not in table or loss[g] < table[n][0]):
            table[n] = (loss[g], [g])
        return table
    found = [(cost, n, chosen) for n, (cost, chosen) in best(None).items() if n >= need]
    return min(found, key=lambda x: (round(x[0], 3), x[1]))[2] if found else None


MAX_WAYS = 12  # for one notable. Usually there are one to three


def ways(current: set, start: str | None, reach: int) -> dict[str, list[list[str]]]:
    """Notables that are not allocated and at most `reach` points away: {notable: [every way to it, the shortest first]}. A way is all its passives, the notable last.
    Ways that pass next to the allocated tree again are left out: whoever goes there would begin there. So are passives that are not there yet."""
    nb, K = graph(), compact()["nodes"]
    owned = set(current) | ({start} if start else set())
    free = lambda k: k not in owned and not K[k].get("a") and K[k]["t"] not in ("start", "asc-start")  # noqa: E731
    found: dict[str, dict[frozenset, list[str]]] = {}

    def go(way: list[str]) -> None:
        k = way[-1]
        if K[k]["t"] == "notable":
            found.setdefault(k, {}).setdefault(frozenset(way), way)
        if len(way) < reach:
            for y in sorted(nb.get(k, ())):
                if free(y) and y not in way and not any(z in owned for z in nb.get(y, ())) and not locked(y, owned.union(way)):
                    go([*way, y])
    for k in sorted({y for x in owned for y in nb.get(x, ()) if free(y) and not locked(y, owned)}):
        go([k])
    return {k: sorted(v.values(), key=len)[:MAX_WAYS] for k, v in found.items()}


def only_set(way: list[str], nodes: dict, begin: set) -> int | None:
    """The weapon set for which you can take this way: it begins at points of one set only. None if it counts for both. nodes: {allocated passive: main, set1 or set2}"""
    beside = {"main" if k in begin else nodes[k] for k in graph().get(way[0], ()) if k in nodes or k in begin} if way else set()
    return int(kind[3:]) if len(beside) == 1 and (kind := next(iter(beside))) != "main" else None


def shortest(current: set, begin: set, goal: str, reach: int = 25) -> list[str] | None:
    """The shortest way to a passive, itself last. begin: where the tree starts. An ascendancy is only reached inside of it. None if it is too far away or not there yet."""
    nb, K = graph(), compact()["nodes"]
    came: dict[str, str | None] = dict.fromkeys(k for k in current | begin if K.get(k, {}).get("a") == K[goal].get("a"))
    q = deque((k, 0) for k in came)
    while q:
        k, d = q.popleft()
        if k == goal:
            way: list[str] = []
            while k is not None and k not in current and k not in begin:
                way.append(k)
                k = came[k]
            return way[::-1]
        for y in sorted(nb.get(k, ())) if d < reach else ():
            if y not in came and K[y].get("a") == K[goal].get("a") and (y == goal or K[y]["t"] not in ("start", "asc-start")) and not locked(y, current):
                came[y] = k
                q.append((y, d + 1))
    return None


# --- Status of the character --------------------------------------------------------------------

def empty() -> dict:
    return {"version": VERSION, "current": {"nodes": {}, "attributes": {}}, "target": {"nodes": {}, "attributes": {}}, "targets": {}}


# Target trees: one per act (1–6), the final tree (“final” = status["target"]) and your own targets (“e-…”, with a name,
# e.g. “Endgame budget” / “Endgame expensive”). status["final_target"] says which target applies if the act has none.
TARGET_NAMES = {"1": "Act 1", "2": "Act 2", "3": "Act 3", "4": "Act 4", "5": "Act 5", "6": "Act 6", "final": "Final tree"}


def key_for_act(act: int) -> str:
    act = int(act or 1)
    return str(act) if 1 <= act <= 6 else "final"


def is_own(key: str | None) -> bool:
    return bool(key) and str(key).startswith("e-")


def valid_key(status: dict, key: str | None) -> bool:
    return key in TARGET_NAMES or (is_own(key) and key in status.get("targets", {}))


def target_name(status: dict, key: str) -> str:
    if is_own(key):
        return status.get("targets", {}).get(key, {}).get("name") or "Your own target"
    return TARGET_NAMES.get(key, "Final tree")


def quoted_name(status: dict, key: str) -> str:
    """For texts that get translated: a name you have typed yourself is in quotes, and what is in quotes stays as it is (“{0}” in the language files)."""
    name = target_name(status, key)
    return f"“{name}”" if is_own(key) and name != "Your own target" else name


def final_target_key(status: dict) -> str:
    k = status.get("final_target") or "final"
    return k if valid_key(status, k) else "final"


def active_target_key(status: dict, act: int) -> str:
    """Target of the current act if it has been read in, otherwise the final target (final tree or one of your own)."""
    k = key_for_act(act)
    if k != "final" and status.get("targets", {}).get(k, {}).get("nodes"):
        return k
    return final_target_key(status)


def get_target(status: dict, key: str) -> dict:
    if key == "final" or not valid_key(status, key):
        return status["target"]
    return status.setdefault("targets", {}).setdefault(key, {"nodes": {}, "attributes": {}})


def target_list(status: dict) -> list[dict]:
    """All targets to choose from: acts, final tree, your own."""
    keys = list(TARGET_NAMES) + [k for k in status.get("targets", {}) if is_own(k)]
    return [{"key": k, "name": target_name(status, k), "own": is_own(k), "filled": bool(get_target(status, k)["nodes"])}
            for k in keys]


def read(p: Path) -> dict:
    try:
        d = json.loads(translation.read_text(p))
    except (FileNotFoundError, json.JSONDecodeError):
        return empty()
    for kind in ("current", "target"):
        d.setdefault(kind, {}).setdefault("nodes", {})
        d[kind].setdefault("attributes", {})
    for z in d.setdefault("targets", {}).values():
        z.setdefault("nodes", {})
        z.setdefault("attributes", {})
    if there():  # a patch can remove nodes, then the saved trees still have them
        try:
            K = compact()["nodes"]
        except (OSError, ValueError):
            return d
        for z in (d["current"], d["target"], *d["targets"].values()):
            if any(k not in K for k in z["nodes"]):
                z["nodes"] = {k: v for k, v in z["nodes"].items() if k in K}
        log = d["current"].get("log") or {}
        if any(k not in K for w in log.get("worlds") or [] for k in (*w.get("gone", []), *(x[0] for x in w.get("new", [])), *(c[1] for c in w.get("clicks", [])))):
            log.pop("worlds", None)
            log.pop("open", None)
        if any(k not in K for k in log.get("lost") or []):
            log["lost"] = [k for k in log["lost"] if k in K]
    return d


def check(nodes: dict, attributes: dict) -> tuple[dict, dict]:
    K = compact()["nodes"]
    kn = {str(k): (v if v in KINDS else "main") for k, v in (nodes or {}).items()
          if str(k) in K and K[str(k)]["t"] not in ("start", "asc-start")}
    at = {str(k): v for k, v in (attributes or {}).items() if str(k) in kn and v in ("str", "dex", "int")}
    return kn, at


def clicked(part: dict, clicks: dict) -> dict:
    """The nodes or the attributes of a tree after your clicks: {node: [weapon set or attribute]}, an empty list takes it back."""
    return {**{k: v for k, v in part.items() if k not in clicks}, **{k: v[0] for k, v in clicks.items() if v}}


def _important(nodes: dict) -> set:
    K = compact()["nodes"]
    return {k for k in nodes if K[k]["t"] in ("notable", "keystone") or (K[k].get("a") and K[k]["t"] == "notable")}


def change_text(old: dict, new: dict, class_text: str) -> str:
    """Short text for the history about new or removed notables/keystones."""
    K = passives(*find_class(class_text))
    a, n = _important(old), _important(new)
    parts = []
    if n - a:
        parts.append("new: " + ", ".join(sorted(K[k]["n"] for k in n - a)))
    if a - n:
        parts.append("removed: " + ", ".join(sorted(K[k]["n"] for k in a - n)))
    return "; ".join(parts)


_NUMBER = re.compile(r"[+-]?\d+(?:\.\d+)?")


def _totals(ids: list[str], K: dict) -> list[str]:
    """Adds up the values of small nodes: “+10% increased Spell Damage” ×3 -> “+30% increased Spell Damage”."""
    total: dict[str, dict] = {}
    for k in ids:
        for s in K[k]["s"]:
            numbers = _NUMBER.findall(s)
            if len(numbers) != 1:
                e = total.setdefault(s, {"value": None, "count": 0})
                e["count"] += 1
                continue
            pattern = _NUMBER.sub("#", s, count=1)
            e = total.setdefault(pattern, {"value": 0.0, "count": 0, "plus": numbers[0].startswith("+")})
            e["value"] += float(numbers[0])
            e["count"] += 1
    out = []
    for pattern, e in sorted(total.items(), key=lambda x: -x[1]["count"]):
        if e["value"] is None:
            out.append(pattern + (f" (×{e['count']})" if e["count"] > 1 else ""))
        else:
            w = e["value"]
            w = int(w) if w.is_integer() else round(w, 1)
            out.append(pattern.replace("#", f"{w:+}" if e["plus"] else str(w), 1))
    return out


def holds_jewel(k: str) -> bool:
    v = compact()["nodes"][k]
    return v["t"] == "jewel" or "j" in v


def count_nodes(nodes: dict) -> dict:
    """How many points are in use, and how many passive points this tree can have at most: a few passives of an ascendancy bring one."""
    K = compact()["nodes"]
    z = {"main": 0, "set1": 0, "set2": 0, "ascendancy": 0, "most": MAX_POINTS}
    for k, v in nodes.items():
        z["ascendancy" if K[k].get("a") else v] += points([k])
        z["most"] += K[k].get("p", 0)
    return z


GUIDE_FIELDS = ("levels", "steps", "notes")  # what a target from a build file has in addition: level ranges, order and notes of the nodes


def at_level(target: dict, level: int | None) -> tuple[dict, dict, set]:
    """Splits a target by the level ranges of a build file ({node: [[from, to, weapon set], …]}): what applies now ({node: weapon set}), what comes
    later ({node: level}) and what is over."""
    ranges, due, later, over = target.get("levels") or {}, {}, {}, set()
    for k, kind in target["nodes"].items():
        if level is None or k not in ranges:
            due[k] = kind
        elif kinds := {x for a, b, x in ranges[k] if a <= level <= b}:
            due[k] = kinds.pop() if len(kinds) == 1 else "main"
        elif start := min((a for a, _, _ in ranges[k] if a > level), default=None):
            later[k] = start
        else:
            over.add(k)
    return due, later, over


def steps_at(target: dict, level: int | None) -> dict:
    """Order of the nodes according to the guide ({node: number}). Files for different levels each have their own: [[from, to, order], …]"""
    parts = target.get("steps") or []
    return next((s for a, b, s in parts if level is not None and a <= level <= b), parts[-1][2] if parts else {})


def overview(status: dict, class_text: str, target_key: str = "final", level: int | None = None, free: int = 0) -> dict:
    """Everything the interface shows next to the tree (next points, missing notables …), for one target. free: ascendancy points that are not used yet."""
    class_, asc = find_class(class_text)
    K = passives(class_, asc)
    start = class_["start"] if class_ else None
    asc_start = asc["start"] if asc else None
    free_ones = given(asc)
    current, target = with_given(status["current"]["nodes"], asc), get_target(status, target_key)["nodes"]
    due, later, over = at_level(get_target(status, target_key), level)
    later = {k: v for k, v in later.items() if k not in current}
    order = lambda wanted, n: next_nodes(set(current), wanted, start, asc_start, n, steps_at(get_target(status, target_key), level), free, {**due, **current}) if start and wanted else []  # noqa: E731
    missing = sorted((x for x in set(due) - set(current) if K[x]["t"] in ("notable", "keystone")), key=lambda x: K[x]["n"])
    extra = sorted((x for x in set(current) - (set(target) - over) - free_ones if target), key=lambda x: (K[x]["t"] != "notable", K[x]["n"]))
    return {
        "class": class_["name"] if class_ else None, "start": start,
        "ascendancy": asc, "in_name": in_name(class_text), "next": order(set(due), 8), "missing": missing, "extra": extra,
        "next_point": next((k for k in order({k for k in due if not K[k].get("a")}, 1) if not locked(k, current)), None),  # what a passive point can buy: an ascendancy has points of its own, and some passives are not there yet
        "counts": {"current": count_nodes(current), "target": count_nodes(due)},
        "open": points(set(due) - set(current)), "given": sorted(free_ones),
        "later": {"amount": len(later), "level": min(later.values()), "nodes": sorted(later)} if later else None, "over": sorted(over),
        "kinds": {k: kind for k, kind in due.items() if kind != target[k]},  # at this level in another weapon set than at the end
        "target_key": target_key, "target_name": target_name(status, target_key),
        "target_list": target_list(status), "final_target": final_target_key(status),
    }


def summary(status: dict, class_text: str, act: int = 0, level: int | None = None, limits: bool = True, free: int = 0, points: int | None = None) -> str:
    """Text for the AI: what is allocated, what is missing from the target (of the current act, otherwise the final tree), what comes next. limits: not for models with little room. free: ascendancy points that are not used yet, points: the same for passive points, None if nobody knows."""
    K = passives(*find_class(class_text))
    key = active_target_key(status, act)
    current, target = status["current"], get_target(status, key)
    if not current["nodes"] and not target["nodes"]:
        return "Not recorded yet."
    u = overview(status, class_text, key, level, free)
    current = {**current, "nodes": with_given(current["nodes"], u["ascendancy"])} if current["nodes"] else current
    lines = []

    def named(k: str) -> str:
        needs = [K[x]["n"] for x in K[k].get("u", ()) if x not in current["nodes"]]
        return K[k]["n"] + (f" (only appears with {' and '.join(needs)})" if needs else "")

    def tree_text(title: str, b: dict) -> None:
        kn, later = b["nodes"], at_level(b, level)[1]
        z = count_nodes(kn)
        info = f", as of {b['changed']}" if b.get("changed") else ""
        source = f", based on: {translation.english(b['source'])}" if b.get("source") else ""
        if b.get("edited"):
            source += f", edited in the app afterwards (last on {b['edited']})"
        lines.append(f"## {title}: {z['main']} main points, weapon set 1: {z['set1']}, weapon set 2: {z['set2']}, "
                     f"ascendancy: {z['ascendancy']}{info}{source}")
        for kind, label in (("keystone", "Keystones"), ("notable", "Notables")):
            ids = sorted((k for k in kn if K[k]["t"] == kind and not K[k].get("a")), key=lambda k: K[k]["n"])
            if ids:
                lines.append(f"{label}:")
                lines.extend([f"- {K[k]['n']}{' [weapon set ' + kn[k][-1] + ']' if kn[k] != 'main' else ''}{f' [only from level {later[k]}]' if k in later else ''}: "
                           f"{'; '.join(K[k]['s'])}" for k in ids])
        asc = sorted((k for k in kn if K[k].get("a") and K[k]["t"] == "notable"), key=lambda k: K[k]["n"])
        if asc:
            lines.append("Ascendancy notables:")
            lines.extend([f"- {K[k]['n']}{f' [only from level {later[k]}]' if k in later else ''}: {'; '.join(K[k]['s'])}" for k in asc])
        for kind, only in (("main", ""), ("set1", " that only count with weapon set 1"), ("set2", " that only count with weapon set 2")):  # nobody has the points of both sets at once
            if small := [k for k in kn if K[k]["t"] == "normal" and not K[k].get("a") and kn[k] == kind]:
                lines.append(f"Small nodes in total{only}: " + "; ".join(_totals(small, K)))
            if not (attr := [k for k in kn if K[k]["t"] == "attribute" and kn[k] == kind]):
                continue
            chosen = {"str": 0, "dex": 0, "int": 0}
            for k in attr:
                if b["attributes"].get(k) in chosen:
                    chosen[b["attributes"][k]] += 5
            remaining = sum(1 for k in attr if k not in b["attributes"])
            lines.append(f"Attribute nodes{only}: {len(attr)} (Str +{chosen['str']}, Dex +{chosen['dex']}, "
                         f"Int +{chosen['int']}" + (f", {remaining} with an unknown choice" if remaining else "") + ")")
        if jewels := sum(map(holds_jewel, kn)):
            lines.append(f"Jewel sockets allocated: {jewels}")

    if limits:
        most = max(count_nodes(b["nodes"])["most"] for b in (current, target))
        lines.append(f"Limits of the game: level {MAX_LEVEL}, {most} passive points including the ones from quests{' and from the ascendancy' if most > MAX_POINTS else ''}, {MAX_ASCENDANCY} ascendancy points. If they are not enough, name what to take back.")
    if current["nodes"]:
        tree_text("Current tree (actually allocated)", current)
    else:
        lines.append("## Current tree: not recorded yet")
    if points is not None:
        lines.append(f"Free right now according to level, ticked quests and trials: {points} passive points, {free} ascendancy points")
    if target["nodes"]:
        tree_text(f"Target tree ({target_name(status, key)})", target)
        lines.append(f"Target nodes still missing: {u['open']}")
        if u["missing"]:
            lines.append("Missing notables/keystones of the target: " + ", ".join(map(named, u["missing"])))
        if u["extra"]:
            lines.append("Allocated, but not in the target: " + ", ".join(K[k]["n"] for k in u["extra"][:20]))
        if u["next"]:
            lines.append("Next points towards the target, in this order:")
            lines.extend(f"- {named(k)}{' [ascendancy point]' if K[k].get('a') else ''}: {'; '.join(K[k]['s']) or 'only on the way'}" for k in u["next"])
        if u["later"]:
            lines.append(f"Only later according to the guide: {u['later']['amount']} more target nodes, the first from level {u['later']['level']}")
    return "\n".join(lines)


# --- Taking over a screenshot ---------------------------------------------------------------------

def take_over(b: dict, recognised: list[str], area: list[float], start: str | None = None,
              asc_start: str | None = None) -> dict:
    """Recognised nodes in the visible area replace what was there; outside of it everything stays, but only as long as it
    is still connected to the class start (as in the game). So if the new tree takes another path, the old branches outside
    the image are dropped. Ascendancy nodes are arranged differently in the screenshot and stay unchanged."""
    K = compact()["nodes"]
    x0, y0, x1, y1 = area
    new = {}
    for k, v in b["nodes"].items():
        visible = x0 <= K[k]["x"] <= x1 and y0 <= K[k]["y"] <= y1
        if K[k].get("a") or not visible:
            new[k] = v
    for k in recognised:
        if k in K and K[k]["t"] not in ("start", "asc-start") and not K[k].get("a"):
            new[k] = b["nodes"].get(k, "main")
    if start:
        ok = connected_nodes(set(new), start, asc_start)
        new = {k: v for k, v in new.items() if k in ok}
    return new
