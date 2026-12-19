# -*- coding: utf-8 -*-
"""Passive tree: official tree data from GGG (github.com/grindinggear/poe2-skilltree-export),
current and target tree of the character, summary for the AI.

Data and graphics belong to GGG. They are only cached locally (folder tree-data\\)
and not passed on.
"""
from __future__ import annotations

import json
import math
import re
import threading
import urllib.request
from collections import deque
from pathlib import Path

VERSION = "1.0.0"
DIR = Path(__file__).resolve().parent / "tree-data"
SOURCE = f"https://raw.githubusercontent.com/grindinggear/poe2-skilltree-export/{VERSION}/"
UA = {"User-Agent": "PoE2-Armory-local/1.0 (private tool)"}
SPRITES = ("skills", "skills-disabled", "frame", "jewel")
KINDS = ("haupt", "set1", "set2")
_LOCK = threading.Lock()
_COMPACT: dict | None = None
_GRAPH: dict | None = None


# --- Loading and compressing the data ----------------------------------------------------------

def _load(rel: str, target: Path) -> None:
    req = urllib.request.Request(SOURCE + rel, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(target)


def image_files(class_: str) -> list[str]:
    names = [f"{s}.{e}" for s in SPRITES for e in ("json", "webp")]
    return names + [f"background-{class_.lower()}.json", f"background-{class_.lower()}.webp"]


def ensure(class_: str = "Druid") -> None:
    """Loads missing files once from GGG's export on GitHub."""
    with _LOCK:
        if not (DIR / "data.json").exists():
            _load("data.json", DIR / "data.json")
        for n in image_files(class_):
            if not (DIR / "assets" / n).exists():
                _load("assets/" + n, DIR / "assets" / n)


def existing() -> bool:
    return (DIR / "compact.json").exists() or (DIR / "data.json").exists()


_MARKUP = re.compile(r"\[([^\]|]+)\|([^\]]+)\]|\[([^\]]+)\]")


def clean(t: str) -> str:
    return _MARKUP.sub(lambda m: m.group(2) or m.group(3) or m.group(1), t)


def _compress(d: dict) -> dict:
    N, G = d["nodes"], d["groups"]
    nodes, edges, seen_edges = {}, [], set()
    for k, n in N.items():
        if k == "root" or "x" not in n or n.get("isMastery"):
            continue
        if n.get("classStartIndex") is not None:
            t = "start"
        elif n.get("isAscendancyStart"):
            t = "asz-start"
        elif n.get("isKeystone"):
            t = "keystone"
        elif n.get("isJewelSocket"):
            t = "jewel"
        elif n.get("isNotable"):
            t = "notable"
        elif n.get("isGenericAttribute"):
            t = "attribut"
        else:
            t = "normal"
        e = {"x": round(n["x"], 1), "y": round(n["y"], 1), "n": clean(n.get("name") or ""), "t": t,
             "i": n.get("icon") or "", "s": [clean(s) for s in n.get("stats", [])]}
        if n.get("ascendancyId"):
            e["a"] = n["ascendancyId"]
        if n.get("classStartIndex") is not None:
            e["k"] = n["classStartIndex"]
        if n.get("grantedPassivePoints") or n.get("passivePointsGranted"):
            e["p"] = n.get("grantedPassivePoints") or n.get("passivePointsGranted")
        nodes[k] = e
    for k, n in N.items():
        if k not in nodes:
            continue
        conn = {c["to"]: c for c in n.get("connections", [])}
        for o in n["out"] + n["in"]:
            if o not in nodes or (min(k, o), max(k, o)) in seen_edges:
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
    nodes = {k: v for k, v in nodes.items() if k in connected or v["t"] in ("start", "asz-start")}
    classes = []
    starts = {tuple(n.get("classStartIndex")): k for k, n in N.items() if n.get("classStartIndex") is not None}
    for i, c in enumerate(d["classes"]):
        start = next((k for idx, k in starts.items() if i in idx), None)
        asc = []
        for a in c.get("ascendancies", []):
            aid = a.get("id") or a.get("name")
            s = next((k for k, n in N.items() if n.get("isAscendancyStart") and n.get("ascendancyId") == aid), None)
            if s:
                asc.append({"id": aid, "name": clean(N[s].get("name") or aid), "start": s})
        classes.append({"name": c["name"], "start": start, "aszendenzen": asc})
    return {"version": VERSION, "grenzen": [d["min_x"], d["min_y"], d["max_x"], d["max_y"]],
            "klassen": classes, "knoten": nodes, "kanten": edges}


def compact() -> dict:
    global _COMPACT
    if _COMPACT is None:
        p = DIR / "compact.json"
        if p.exists():
            _COMPACT = json.loads(p.read_text(encoding="utf-8"))
        else:
            d = json.loads((DIR / "data.json").read_text(encoding="utf-8"))
            _COMPACT = _compress(d)
            p.write_text(json.dumps(_COMPACT, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return _COMPACT


def compact_bytes() -> bytes:
    compact()
    return (DIR / "compact.json").read_bytes()


# --- Class, graph -----------------------------------------------------------------------------

def find_class(text: str) -> tuple[dict | None, dict | None]:
    """Finds class and ascendancy of the tree data in “Druid / Oracle (…)”."""
    k = compact()
    t = (text or "").lower()
    class_ = next((c for c in k["klassen"] if c["name"].lower() in t and c["aszendenzen"]), None)
    asc = None
    if class_:
        asc = next((a for a in class_["aszendenzen"] if a["name"].lower() in t), None)
    return class_, asc


def graph() -> dict:
    global _GRAPH
    if _GRAPH is None:
        nb: dict[str, set] = {}
        for e in compact()["kanten"]:
            nb.setdefault(e[0], set()).add(e[1])
            nb.setdefault(e[1], set()).add(e[0])
        _GRAPH = nb
    return _GRAPH


def connected_nodes(nodes: set, start: str, asc_start: str | None) -> set:
    """Keeps only nodes that can be reached from the class start (or the ascendancy start)."""
    nb, K = graph(), compact()["knoten"]
    ok = set()
    for s in (start, asc_start):
        if not s:
            continue
        q = deque([s])
        seen = {s}
        while q:
            x = q.popleft()
            for y in nb.get(x, ()):
                if y in nodes and y not in seen and K[y]["t"] != "start":
                    seen.add(y)
                    q.append(y)
        ok |= seen - {s}
    return ok


def next_nodes(current: set, target: set, start: str, asc_start: str | None, n: int = 8) -> list[str]:
    """Order of the target nodes that are still missing: always only nodes next to the current tree;
    first those that lead to the next missing notable the fastest."""
    nb, K = graph(), compact()["knoten"]
    missing = target - current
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

    owned = set(current) | {start} | ({asc_start} if asc_start else set())
    order = []
    while missing - set(order) and len(order) < n:
        border = [k for k in missing - set(order) if any(y in owned for y in nb.get(k, ()))]
        if not border:
            break
        border.sort(key=lambda k: (distance(k), K[k]["t"] != "notable", K[k]["n"]))
        order.append(border[0])
        owned.add(border[0])
    return order


# --- Status of the character --------------------------------------------------------------------

def empty() -> dict:
    return {"version": VERSION, "ist": {"knoten": {}, "attribute": {}}, "ziel": {"knoten": {}, "attribute": {}}, "ziele": {}}


# Target trees: one per act (1–6), the final tree (“ende” = stand["ziel"]) and your own targets (“e-…”, with a name,
# e.g. “Endgame budget” / “Endgame expensive”). stand["endziel"] says which target applies if the act has none.
TARGET_NAMES = {"1": "Akt 1", "2": "Akt 2", "3": "Akt 3", "4": "Akt 4", "5": "Akt 5", "6": "Akt 6", "ende": "Endbaum"}


def key_for_act(act: int) -> str:
    act = int(act or 1)
    return str(act) if 1 <= act <= 6 else "ende"


def is_own(key: str | None) -> bool:
    return bool(key) and str(key).startswith("e-")


def valid_key(status: dict, key: str | None) -> bool:
    return key in TARGET_NAMES or (is_own(key) and key in status.get("ziele", {}))


def target_name(status: dict, key: str) -> str:
    if is_own(key):
        return status.get("ziele", {}).get(key, {}).get("name") or "Eigenes Ziel"
    return TARGET_NAMES.get(key, "Endbaum")


def final_target_key(status: dict) -> str:
    k = status.get("endziel") or "ende"
    return k if valid_key(status, k) else "ende"


def active_target_key(status: dict, act: int) -> str:
    """Target of the current act if it has been read in, otherwise the final target (final tree or one of your own)."""
    k = key_for_act(act)
    if k != "ende" and status.get("ziele", {}).get(k, {}).get("knoten"):
        return k
    return final_target_key(status)


def get_target(status: dict, key: str) -> dict:
    if key == "ende" or not valid_key(status, key):
        return status["ziel"]
    return status.setdefault("ziele", {}).setdefault(key, {"knoten": {}, "attribute": {}})


def target_list(status: dict) -> list[dict]:
    """All targets to choose from: acts, final tree, your own."""
    keys = list(TARGET_NAMES) + [k for k in status.get("ziele", {}) if is_own(k)]
    return [{"key": k, "name": target_name(status, k), "eigen": is_own(k), "gefuellt": bool(get_target(status, k)["knoten"])}
            for k in keys]


def read(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return empty()
    for kind in ("ist", "ziel"):
        d.setdefault(kind, {}).setdefault("knoten", {})
        d[kind].setdefault("attribute", {})
    for z in d.setdefault("ziele", {}).values():
        z.setdefault("knoten", {})
        z.setdefault("attribute", {})
    return d


def check(nodes: dict, attributes: dict) -> tuple[dict, dict]:
    K = compact()["knoten"]
    kn = {str(k): (v if v in KINDS else "haupt") for k, v in (nodes or {}).items()
          if str(k) in K and K[str(k)]["t"] not in ("start", "asz-start")}
    at = {str(k): v for k, v in (attributes or {}).items() if str(k) in kn and v in ("str", "dex", "int")}
    return kn, at


def _important(nodes: dict) -> set:
    K = compact()["knoten"]
    return {k for k in nodes if K[k]["t"] in ("notable", "keystone") or (K[k].get("a") and K[k]["t"] == "notable")}


def change_text(old: dict, new: dict) -> str:
    """Short text for the history about new or removed notables/keystones."""
    K = compact()["knoten"]
    a, n = _important(old), _important(new)
    parts = []
    if n - a:
        parts.append("neu: " + ", ".join(sorted(K[k]["n"] for k in n - a)))
    if a - n:
        parts.append("entfernt: " + ", ".join(sorted(K[k]["n"] for k in a - n)))
    return "; ".join(parts)


_NUMBER = re.compile(r"[+-]?\d+(?:\.\d+)?")


def _totals(ids: list[str]) -> list[str]:
    """Adds up the values of small nodes: “+10% increased Spell Damage” ×3 -> “+30% increased Spell Damage”."""
    K = compact()["knoten"]
    total: dict[str, dict] = {}
    for k in ids:
        for s in K[k]["s"]:
            numbers = _NUMBER.findall(s)
            if len(numbers) != 1:
                e = total.setdefault(s, {"wert": None, "anz": 0})
                e["anz"] += 1
                continue
            pattern = _NUMBER.sub("#", s, count=1)
            e = total.setdefault(pattern, {"wert": 0.0, "anz": 0, "plus": numbers[0].startswith("+")})
            e["wert"] += float(numbers[0])
            e["anz"] += 1
    out = []
    for pattern, e in sorted(total.items(), key=lambda x: -x[1]["anz"]):
        if e["wert"] is None:
            out.append(pattern + (f" (×{e['anz']})" if e["anz"] > 1 else ""))
        else:
            w = e["wert"]
            w = int(w) if w.is_integer() else round(w, 1)
            out.append(pattern.replace("#", f"{w:+}" if e["plus"] else str(w), 1))
    return out


def count_nodes(nodes: dict) -> dict:
    K = compact()["knoten"]
    z = {"haupt": 0, "set1": 0, "set2": 0, "aszendenz": 0}
    for k, v in nodes.items():
        z["aszendenz" if K[k].get("a") else v] += 1
    return z


def overview(status: dict, class_text: str, target_key: str = "ende") -> dict:
    """Everything the interface shows next to the tree (next points, missing notables …), for one target."""
    k = compact()
    K = k["knoten"]
    class_, asc = find_class(class_text)
    start = class_["start"] if class_ else None
    asc_start = asc["start"] if asc else None
    current, target = status["ist"]["knoten"], get_target(status, target_key)["knoten"]
    order = next_nodes(set(current), set(target), start, asc_start) if start and target else []
    missing = sorted((x for x in set(target) - set(current) if K[x]["t"] in ("notable", "keystone")), key=lambda x: K[x]["n"])
    extra = sorted((x for x in set(current) - set(target) if target), key=lambda x: (K[x]["t"] != "notable", K[x]["n"]))
    return {
        "klasse": class_["name"] if class_ else None, "start": start,
        "aszendenz": asc, "naechste": order, "fehlend": missing, "extra": extra,
        "zaehler": {"ist": count_nodes(current), "ziel": count_nodes(target)},
        "offen": len(set(target) - set(current)),
        "ziel_key": target_key, "ziel_name": target_name(status, target_key),
        "ziele_liste": target_list(status), "endziel": final_target_key(status),
    }


def summary(status: dict, class_text: str, act: int = 0) -> str:
    """Text for the AI: what is allocated, what is missing from the target (of the current act, otherwise the final tree), what comes next."""
    K = compact()["knoten"]
    key = active_target_key(status, act)
    current, target = status["ist"], get_target(status, key)
    if not current["knoten"] and not target["knoten"]:
        return "Noch nicht erfasst."
    u = overview(status, class_text, key)
    lines = []

    def tree_text(title: str, b: dict) -> None:
        kn = b["knoten"]
        z = count_nodes(kn)
        info = f", Stand {b['geaendert']}" if b.get("geaendert") else ""
        source = f", Grundlage: {b['quelle']}" if b.get("quelle") else ""
        if b.get("bearbeitet"):
            source += f", danach in der App angepasst (zuletzt {b['bearbeitet']})"
        lines.append(f"## {title}: {z['haupt']} Hauptpunkte, Waffenset 1: {z['set1']}, Waffenset 2: {z['set2']}, "
                     f"Aszendenz: {z['aszendenz']}{info}{source}")
        for kind, label in (("keystone", "Keystones"), ("notable", "Notables")):
            ids = sorted((k for k in kn if K[k]["t"] == kind and not K[k].get("a")), key=lambda k: K[k]["n"])
            if ids:
                lines.append(f"{label}:")
                lines.extend([f"- {K[k]['n']}{' [Waffenset ' + kn[k][-1] + ']' if kn[k] != 'haupt' else ''}: "
                           f"{'; '.join(K[k]['s'])}" for k in ids])
        asc = sorted((k for k in kn if K[k].get("a") and K[k]["t"] == "notable"), key=lambda k: K[k]["n"])
        if asc:
            lines.append("Aszendenz-Notables:")
            lines.extend([f"- {K[k]['n']}: {'; '.join(K[k]['s'])}" for k in asc])
        small = [k for k in kn if K[k]["t"] in ("normal",) and not K[k].get("a")]
        if small:
            lines.append("Kleine Knoten zusammen: " + "; ".join(_totals(small)))
        attr = [k for k in kn if K[k]["t"] == "attribut"]
        if attr:
            chosen = {"str": 0, "dex": 0, "int": 0}
            for k in attr:
                if b["attribute"].get(k) in chosen:
                    chosen[b["attribute"][k]] += 5
            remaining = sum(1 for k in attr if k not in b["attribute"])
            lines.append(f"Attributknoten: {len(attr)} (Str +{chosen['str']}, Dex +{chosen['dex']}, "
                         f"Int +{chosen['int']}" + (f", {remaining} ohne bekannte Wahl" if remaining else "") + ")")
        jw = [k for k in kn if K[k]["t"] == "jewel"]
        if jw:
            lines.append(f"Juwel-Sockel verteilt: {len(jw)}")

    if current["knoten"]:
        tree_text("Ist-Baum (tatsächlich verteilt)", current)
    else:
        lines.append("## Ist-Baum: noch nicht erfasst")
    if target["knoten"]:
        tree_text(f"Ziel-Baum ({target_name(status, key)})", target)
        lines.append(f"Noch fehlende Ziel-Knoten: {u['offen']}")
        if u["fehlend"]:
            lines.append("Fehlende Ziel-Notables/Keystones: " + ", ".join(K[k]["n"] for k in u["fehlend"]))
        if u["extra"]:
            lines.append("Verteilt, aber nicht im Ziel: " + ", ".join(K[k]["n"] for k in u["extra"][:20]))
        if u["naechste"]:
            lines.append("Nächste Punkte entlang des Ziels: " + ", ".join(K[k]["n"] for k in u["naechste"]))
    return "\n".join(lines)


# --- Taking over a screenshot ---------------------------------------------------------------------

def take_over(b: dict, recognised: list[str], area: list[float], start: str | None = None,
              asc_start: str | None = None) -> dict:
    """Recognised nodes in the visible area replace what was there; outside of it everything stays, but only as long as it
    is still connected to the class start (as in the game). So if the new tree takes another path, the old branches outside
    the image are dropped. Ascendancy nodes are arranged differently in the screenshot and stay unchanged."""
    K = compact()["knoten"]
    x0, y0, x1, y1 = area
    new = {}
    for k, v in b["knoten"].items():
        visible = x0 <= K[k]["x"] <= x1 and y0 <= K[k]["y"] <= y1
        if K[k].get("a") or not visible:
            new[k] = v
    for k in recognised:
        if k in K and K[k]["t"] not in ("start", "asz-start") and not K[k].get("a"):
            new[k] = b["knoten"].get(k, "haupt")
    if start:
        ok = connected_nodes(set(new), start, asc_start)
        new = {k: v for k, v in new.items() if k in ok}
    return new
