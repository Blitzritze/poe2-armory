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
QUELLE = f"https://raw.githubusercontent.com/grindinggear/poe2-skilltree-export/{VERSION}/"
UA = {"User-Agent": "PoE2-Armory-local/1.0 (private tool)"}
SPRITES = ("skills", "skills-disabled", "frame", "jewel")
ARTEN = ("haupt", "set1", "set2")
_LOCK = threading.Lock()
_KOMPAKT: dict | None = None
_GRAPH: dict | None = None


# --- Loading and compressing the data ----------------------------------------------------------

def _laden(rel: str, ziel: Path) -> None:
    req = urllib.request.Request(QUELLE + rel, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        daten = r.read()
    ziel.parent.mkdir(parents=True, exist_ok=True)
    tmp = ziel.with_suffix(ziel.suffix + ".tmp")
    tmp.write_bytes(daten)
    tmp.replace(ziel)


def bild_dateien(klasse: str) -> list[str]:
    namen = [f"{s}.{e}" for s in SPRITES for e in ("json", "webp")]
    return namen + [f"background-{klasse.lower()}.json", f"background-{klasse.lower()}.webp"]


def sicherstellen(klasse: str = "Druid") -> None:
    """Loads missing files once from GGG's export on GitHub."""
    with _LOCK:
        if not (DIR / "data.json").exists():
            _laden("data.json", DIR / "data.json")
        for n in bild_dateien(klasse):
            if not (DIR / "assets" / n).exists():
                _laden("assets/" + n, DIR / "assets" / n)


def vorhanden() -> bool:
    return (DIR / "compact.json").exists() or (DIR / "data.json").exists()


_MARKUP = re.compile(r"\[([^\]|]+)\|([^\]]+)\]|\[([^\]]+)\]")


def sauber(t: str) -> str:
    return _MARKUP.sub(lambda m: m.group(2) or m.group(3) or m.group(1), t)


def _verdichten(d: dict) -> dict:
    N, G = d["nodes"], d["groups"]
    knoten, kanten, gesehen = {}, [], set()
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
        e = {"x": round(n["x"], 1), "y": round(n["y"], 1), "n": sauber(n.get("name") or ""), "t": t,
             "i": n.get("icon") or "", "s": [sauber(s) for s in n.get("stats", [])]}
        if n.get("ascendancyId"):
            e["a"] = n["ascendancyId"]
        if n.get("classStartIndex") is not None:
            e["k"] = n["classStartIndex"]
        if n.get("grantedPassivePoints") or n.get("passivePointsGranted"):
            e["p"] = n.get("grantedPassivePoints") or n.get("passivePointsGranted")
        knoten[k] = e
    for k, n in N.items():
        if k not in knoten:
            continue
        conn = {c["to"]: c for c in n.get("connections", [])}
        for o in n["out"] + n["in"]:
            if o not in knoten or (min(k, o), max(k, o)) in gesehen:
                continue
            m = N[o]
            if bool(n.get("ascendancyId")) != bool(m.get("ascendancyId")):
                continue  # the game does not draw class start -> ascendancy start as a line
            if knoten[k]["t"] == "start" and knoten[o]["t"] == "start":
                continue
            gesehen.add((min(k, o), max(k, o)))
            c = conn.get(o) or {cc["to"]: cc for cc in m.get("connections", [])}.get(k)
            kante = [k, o]
            if c and c.get("orbit", 0) != 0:
                kante += [round(c["orbitX"], 1), round(c["orbitY"], 1)]
            elif not c and n["group"] == m["group"] and n["orbit"] == m["orbit"] and n["orbit"] > 0:
                g = G[str(n["group"])]
                kante += [round(g["x"], 1), round(g["y"], 1)]
            kanten.append(kante)
    # The game does not show nodes without any connection (notables for anointing, special sockets) in the tree
    verbunden = {x for e in kanten for x in e[:2]}
    knoten = {k: v for k, v in knoten.items() if k in verbunden or v["t"] in ("start", "asz-start")}
    klassen = []
    starts = {tuple(n.get("classStartIndex")): k for k, n in N.items() if n.get("classStartIndex") is not None}
    for i, c in enumerate(d["classes"]):
        start = next((k for idx, k in starts.items() if i in idx), None)
        asz = []
        for a in c.get("ascendancies", []):
            aid = a.get("id") or a.get("name")
            s = next((k for k, n in N.items() if n.get("isAscendancyStart") and n.get("ascendancyId") == aid), None)
            if s:
                asz.append({"id": aid, "name": sauber(N[s].get("name") or aid), "start": s})
        klassen.append({"name": c["name"], "start": start, "aszendenzen": asz})
    return {"version": VERSION, "grenzen": [d["min_x"], d["min_y"], d["max_x"], d["max_y"]],
            "klassen": klassen, "knoten": knoten, "kanten": kanten}


def kompakt() -> dict:
    global _KOMPAKT
    if _KOMPAKT is None:
        p = DIR / "compact.json"
        if p.exists():
            _KOMPAKT = json.loads(p.read_text(encoding="utf-8"))
        else:
            d = json.loads((DIR / "data.json").read_text(encoding="utf-8"))
            _KOMPAKT = _verdichten(d)
            p.write_text(json.dumps(_KOMPAKT, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return _KOMPAKT


def kompakt_bytes() -> bytes:
    kompakt()
    return (DIR / "compact.json").read_bytes()


# --- Class, graph -----------------------------------------------------------------------------

def klasse_finden(text: str) -> tuple[dict | None, dict | None]:
    """Finds class and ascendancy of the tree data in “Druid / Oracle (…)”."""
    k = kompakt()
    t = (text or "").lower()
    klasse = next((c for c in k["klassen"] if c["name"].lower() in t and c["aszendenzen"]), None)
    asz = None
    if klasse:
        asz = next((a for a in klasse["aszendenzen"] if a["name"].lower() in t), None)
    return klasse, asz


def graph() -> dict:
    global _GRAPH
    if _GRAPH is None:
        nb: dict[str, set] = {}
        for e in kompakt()["kanten"]:
            nb.setdefault(e[0], set()).add(e[1])
            nb.setdefault(e[1], set()).add(e[0])
        _GRAPH = nb
    return _GRAPH


def zusammenhaengend(knoten: set, start: str, asz_start: str | None) -> set:
    """Keeps only nodes that can be reached from the class start (or the ascendancy start)."""
    nb, K = graph(), kompakt()["knoten"]
    ok = set()
    for s in (start, asz_start):
        if not s:
            continue
        q = deque([s])
        seen = {s}
        while q:
            x = q.popleft()
            for y in nb.get(x, ()):
                if y in knoten and y not in seen and K[y]["t"] != "start":
                    seen.add(y)
                    q.append(y)
        ok |= seen - {s}
    return ok


def naechste(ist: set, ziel: set, start: str, asz_start: str | None, n: int = 8) -> list[str]:
    """Order of the target nodes that are still missing: always only nodes next to the current tree;
    first those that lead to the next missing notable the fastest."""
    nb, K = graph(), kompakt()["knoten"]
    fehlt = ziel - ist
    wichtig = {k for k in fehlt if K[k]["t"] in ("notable", "keystone", "jewel")}

    def abstand(k: str) -> int:
        if k in wichtig:
            return 0
        q, seen = deque([(k, 0)]), {k}
        while q:
            x, d = q.popleft()
            for y in nb.get(x, ()):
                if y in fehlt and y not in seen:
                    if y in wichtig:
                        return d + 1
                    seen.add(y)
                    q.append((y, d + 1))
        return 99

    besitz = set(ist) | {start} | ({asz_start} if asz_start else set())
    reihe = []
    while fehlt - set(reihe) and len(reihe) < n:
        rand = [k for k in fehlt - set(reihe) if any(y in besitz for y in nb.get(k, ()))]
        if not rand:
            break
        rand.sort(key=lambda k: (abstand(k), K[k]["t"] != "notable", K[k]["n"]))
        reihe.append(rand[0])
        besitz.add(rand[0])
    return reihe


# --- Status of the character --------------------------------------------------------------------

def leer() -> dict:
    return {"version": VERSION, "ist": {"knoten": {}, "attribute": {}}, "ziel": {"knoten": {}, "attribute": {}}, "ziele": {}}


# Target trees: one per act (1–6), the final tree (“ende” = stand["ziel"]) and your own targets (“e-…”, with a name,
# e.g. “Endgame budget” / “Endgame expensive”). stand["endziel"] says which target applies if the act has none.
ZIEL_NAMEN = {"1": "Akt 1", "2": "Akt 2", "3": "Akt 3", "4": "Akt 4", "5": "Akt 5", "6": "Akt 6", "ende": "Endbaum"}


def ziel_schluessel(akt: int) -> str:
    akt = int(akt or 1)
    return str(akt) if 1 <= akt <= 6 else "ende"


def ist_eigenes(key: str | None) -> bool:
    return bool(key) and str(key).startswith("e-")


def gueltiger_key(stand: dict, key: str | None) -> bool:
    return key in ZIEL_NAMEN or (ist_eigenes(key) and key in stand.get("ziele", {}))


def ziel_name(stand: dict, key: str) -> str:
    if ist_eigenes(key):
        return stand.get("ziele", {}).get(key, {}).get("name") or "Eigenes Ziel"
    return ZIEL_NAMEN.get(key, "Endbaum")


def endziel_key(stand: dict) -> str:
    k = stand.get("endziel") or "ende"
    return k if gueltiger_key(stand, k) else "ende"


def aktiver_ziel_key(stand: dict, akt: int) -> str:
    """Target of the current act if it has been read in, otherwise the final target (final tree or one of your own)."""
    k = ziel_schluessel(akt)
    if k != "ende" and stand.get("ziele", {}).get(k, {}).get("knoten"):
        return k
    return endziel_key(stand)


def ziel_holen(stand: dict, key: str) -> dict:
    if key == "ende" or not gueltiger_key(stand, key):
        return stand["ziel"]
    return stand.setdefault("ziele", {}).setdefault(key, {"knoten": {}, "attribute": {}})


def ziele_liste(stand: dict) -> list[dict]:
    """All targets to choose from: acts, final tree, your own."""
    keys = list(ZIEL_NAMEN) + [k for k in stand.get("ziele", {}) if ist_eigenes(k)]
    return [{"key": k, "name": ziel_name(stand, k), "eigen": ist_eigenes(k), "gefuellt": bool(ziel_holen(stand, k)["knoten"])}
            for k in keys]


def lies(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return leer()
    for art in ("ist", "ziel"):
        d.setdefault(art, {}).setdefault("knoten", {})
        d[art].setdefault("attribute", {})
    for z in d.setdefault("ziele", {}).values():
        z.setdefault("knoten", {})
        z.setdefault("attribute", {})
    return d


def pruefen(knoten: dict, attribute: dict) -> tuple[dict, dict]:
    K = kompakt()["knoten"]
    kn = {str(k): (v if v in ARTEN else "haupt") for k, v in (knoten or {}).items()
          if str(k) in K and K[str(k)]["t"] not in ("start", "asz-start")}
    at = {str(k): v for k, v in (attribute or {}).items() if str(k) in kn and v in ("str", "dex", "int")}
    return kn, at


def _wichtige(knoten: dict) -> set:
    K = kompakt()["knoten"]
    return {k for k in knoten if K[k]["t"] in ("notable", "keystone") or (K[k].get("a") and K[k]["t"] == "notable")}


def aenderung_text(alt: dict, neu: dict) -> str:
    """Short text for the history about new or removed notables/keystones."""
    K = kompakt()["knoten"]
    a, n = _wichtige(alt), _wichtige(neu)
    teile = []
    if n - a:
        teile.append("neu: " + ", ".join(sorted(K[k]["n"] for k in n - a)))
    if a - n:
        teile.append("entfernt: " + ", ".join(sorted(K[k]["n"] for k in a - n)))
    return "; ".join(teile)


_ZAHL = re.compile(r"[+-]?\d+(?:\.\d+)?")


def _summen(ids: list[str]) -> list[str]:
    """Adds up the values of small nodes: “+10% increased Spell Damage” ×3 -> “+30% increased Spell Damage”."""
    K = kompakt()["knoten"]
    summe: dict[str, dict] = {}
    for k in ids:
        for s in K[k]["s"]:
            zahlen = _ZAHL.findall(s)
            if len(zahlen) != 1:
                e = summe.setdefault(s, {"wert": None, "anz": 0})
                e["anz"] += 1
                continue
            muster = _ZAHL.sub("#", s, count=1)
            e = summe.setdefault(muster, {"wert": 0.0, "anz": 0, "plus": zahlen[0].startswith("+")})
            e["wert"] += float(zahlen[0])
            e["anz"] += 1
    aus = []
    for muster, e in sorted(summe.items(), key=lambda x: -x[1]["anz"]):
        if e["wert"] is None:
            aus.append(muster + (f" (×{e['anz']})" if e["anz"] > 1 else ""))
        else:
            w = e["wert"]
            w = int(w) if w.is_integer() else round(w, 1)
            aus.append(muster.replace("#", f"{w:+}" if e["plus"] else str(w), 1))
    return aus


def zaehler(knoten: dict) -> dict:
    K = kompakt()["knoten"]
    z = {"haupt": 0, "set1": 0, "set2": 0, "aszendenz": 0}
    for k, v in knoten.items():
        z["aszendenz" if K[k].get("a") else v] += 1
    return z


def uebersicht(stand: dict, klasse_text: str, ziel_key: str = "ende") -> dict:
    """Everything the interface shows next to the tree (next points, missing notables …), for one target."""
    k = kompakt()
    K = k["knoten"]
    klasse, asz = klasse_finden(klasse_text)
    start = klasse["start"] if klasse else None
    asz_start = asz["start"] if asz else None
    ist, ziel = stand["ist"]["knoten"], ziel_holen(stand, ziel_key)["knoten"]
    reihe = naechste(set(ist), set(ziel), start, asz_start) if start and ziel else []
    fehl = sorted((x for x in set(ziel) - set(ist) if K[x]["t"] in ("notable", "keystone")), key=lambda x: K[x]["n"])
    extra = sorted((x for x in set(ist) - set(ziel) if ziel), key=lambda x: (K[x]["t"] != "notable", K[x]["n"]))
    return {
        "klasse": klasse["name"] if klasse else None, "start": start,
        "aszendenz": asz, "naechste": reihe, "fehlend": fehl, "extra": extra,
        "zaehler": {"ist": zaehler(ist), "ziel": zaehler(ziel)},
        "offen": len(set(ziel) - set(ist)),
        "ziel_key": ziel_key, "ziel_name": ziel_name(stand, ziel_key),
        "ziele_liste": ziele_liste(stand), "endziel": endziel_key(stand),
    }


def zusammenfassung(stand: dict, klasse_text: str, akt: int = 0) -> str:
    """Text for the AI: what is allocated, what is missing from the target (of the current act, otherwise the final tree), what comes next."""
    K = kompakt()["knoten"]
    key = aktiver_ziel_key(stand, akt)
    ist, ziel = stand["ist"], ziel_holen(stand, key)
    if not ist["knoten"] and not ziel["knoten"]:
        return "Noch nicht erfasst."
    u = uebersicht(stand, klasse_text, key)
    zeilen = []

    def baum_text(titel: str, b: dict) -> None:
        kn = b["knoten"]
        z = zaehler(kn)
        info = f", Stand {b['geaendert']}" if b.get("geaendert") else ""
        quelle = f", Grundlage: {b['quelle']}" if b.get("quelle") else ""
        if b.get("bearbeitet"):
            quelle += f", danach in der App angepasst (zuletzt {b['bearbeitet']})"
        zeilen.append(f"## {titel}: {z['haupt']} Hauptpunkte, Waffenset 1: {z['set1']}, Waffenset 2: {z['set2']}, "
                      f"Aszendenz: {z['aszendenz']}{info}{quelle}")
        for art, label in (("keystone", "Keystones"), ("notable", "Notables")):
            ids = sorted((k for k in kn if K[k]["t"] == art and not K[k].get("a")), key=lambda k: K[k]["n"])
            if ids:
                zeilen.append(f"{label}:")
                zeilen.extend([f"- {K[k]['n']}{' [Waffenset ' + kn[k][-1] + ']' if kn[k] != 'haupt' else ''}: "
                           f"{'; '.join(K[k]['s'])}" for k in ids])
        asz = sorted((k for k in kn if K[k].get("a") and K[k]["t"] == "notable"), key=lambda k: K[k]["n"])
        if asz:
            zeilen.append("Aszendenz-Notables:")
            zeilen.extend([f"- {K[k]['n']}: {'; '.join(K[k]['s'])}" for k in asz])
        klein = [k for k in kn if K[k]["t"] in ("normal",) and not K[k].get("a")]
        if klein:
            zeilen.append("Kleine Knoten zusammen: " + "; ".join(_summen(klein)))
        attr = [k for k in kn if K[k]["t"] == "attribut"]
        if attr:
            gewaehlt = {"str": 0, "dex": 0, "int": 0}
            for k in attr:
                if b["attribute"].get(k) in gewaehlt:
                    gewaehlt[b["attribute"][k]] += 5
            offen = sum(1 for k in attr if k not in b["attribute"])
            zeilen.append(f"Attributknoten: {len(attr)} (Str +{gewaehlt['str']}, Dex +{gewaehlt['dex']}, "
                          f"Int +{gewaehlt['int']}" + (f", {offen} ohne bekannte Wahl" if offen else "") + ")")
        jw = [k for k in kn if K[k]["t"] == "jewel"]
        if jw:
            zeilen.append(f"Juwel-Sockel verteilt: {len(jw)}")

    if ist["knoten"]:
        baum_text("Ist-Baum (tatsächlich verteilt)", ist)
    else:
        zeilen.append("## Ist-Baum: noch nicht erfasst")
    if ziel["knoten"]:
        baum_text(f"Ziel-Baum ({ziel_name(stand, key)})", ziel)
        zeilen.append(f"Noch fehlende Ziel-Knoten: {u['offen']}")
        if u["fehlend"]:
            zeilen.append("Fehlende Ziel-Notables/Keystones: " + ", ".join(K[k]["n"] for k in u["fehlend"]))
        if u["extra"]:
            zeilen.append("Verteilt, aber nicht im Ziel: " + ", ".join(K[k]["n"] for k in u["extra"][:20]))
        if u["naechste"]:
            zeilen.append("Nächste Punkte entlang des Ziels: " + ", ".join(K[k]["n"] for k in u["naechste"]))
    return "\n".join(zeilen)


# --- Taking over a screenshot ---------------------------------------------------------------------

def uebernehmen(b: dict, erkannt: list[str], bereich: list[float], start: str | None = None,
                asz_start: str | None = None) -> dict:
    """Recognised nodes in the visible area replace what was there; outside of it everything stays, but only as long as it
    is still connected to the class start (as in the game). So if the new tree takes another path, the old branches outside
    the image are dropped. Ascendancy nodes are arranged differently in the screenshot and stay unchanged."""
    K = kompakt()["knoten"]
    x0, y0, x1, y1 = bereich
    neu = {}
    for k, v in b["knoten"].items():
        sichtbar = x0 <= K[k]["x"] <= x1 and y0 <= K[k]["y"] <= y1
        if K[k].get("a") or not sichtbar:
            neu[k] = v
    for k in erkannt:
        if k in K and K[k]["t"] not in ("start", "asz-start") and not K[k].get("a"):
            neu[k] = b["knoten"].get(k, "haupt")
    if start:
        ok = zusammenhaengend(set(neu), start, asz_start)
        neu = {k: v for k, v in neu.items() if k in ok}
    return neu
