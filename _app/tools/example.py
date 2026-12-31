# -*- coding: utf-8 -*-
"""Calculates the numbers of Path of Building 2 for the example character of the introduction and writes them to example/pob.json.

    python _app/tools/example.py [folder of Path of Building 2]

Needed after a change in the folder “example”. The passive tree and the game data have to be there already, the app loads them at its start.
Nothing of your own characters is read or changed."""
from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ai  # noqa: E402
import gamedata  # noqa: E402
import introduction  # noqa: E402
import poeitem  # noqa: E402
import server  # noqa: E402
import wanted  # noqa: E402

WAIT_S = 1200
SHOWN = 6


def finished(ask, waits) -> dict:
    """Asks again until everything is calculated."""
    until = time.monotonic() + WAIT_S
    while waits(out := ask()):
        if time.monotonic() > until:
            sys.exit("Path of Building 2 does not answer.")
        time.sleep(.5)
    return out


def rounded(x):
    if isinstance(x, dict):
        return {k: rounded(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [rounded(v) for v in x]
    return round(x, 2) if isinstance(x, float) else x


def nearby(near: list[dict], choices: list[str]) -> list[dict]:
    """Only the notables the page shows, the best ones per point for every choice."""
    worth = lambda x, c: max(wanted.value(w["effect"], c) / len(w["way"]) for w in x["ways"])  # noqa: E731
    keep = {x["id"] for c in choices for x in sorted(near, key=lambda x: -worth(x, c))[:SHOWN]}
    return [x for x in near if x["id"] in keep]


def modifiers(slot: dict) -> dict:
    """Only the first modifiers of a slot. The whole list would be a copy of the game data."""
    rows = list(dict.fromkeys([0, *(f["row"] for f in slot["first"].values() if f)]))
    return {**slot, "rows": [slot["rows"][i] for i in rows if i < len(slot["rows"])], "limits": [], "first": {c: f and {**f, "row": rows.index(f["row"])} for c, f in slot["first"].items()}}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory() as folder:
        ai._read = lambda: {"path_of_building": {"on": True, "folder": sys.argv[1] if len(sys.argv) > 1 else ""}}
        server.language = lambda: "en"
        server.C = server.Paths(introduction.build(Path(folder)))
        status = finished(server.pob_status, lambda s: s["checking"])
        if not status["ok"]:
            sys.exit("\n".join(status["problems"]) or "Path of Building 2 was not found.")
        pending = lambda r: r.get("pending")  # noqa: E731
        out = {"pob_status": {k: status[k] for k in ("ok", "version", "enemy", "enemies", "hits", "next_hits", "skills", "next_act")},
               "pob_tree": finished(server.pob_tree, pending), "pob_supports": finished(server.pob_supports, pending), "pob_wanted": finished(server.pob_wanted, pending), "items": {}}
        out["pob_tree"]["near"] = nearby(out["pob_tree"]["near"], ["", "survive", *(s["name"] for s in out["pob_tree"]["skills"])])
        out["pob_wanted"]["slots"] = [modifiers(s) for s in out["pob_wanted"]["slots"]]
        equip, asked = server.read_gear()[0], server.pob_asked()
        ring = gamedata.enrich(poeitem.parse(server.read_drops()[-1]["text"]))  # what the tour says about it, see INTRO_STEPS in intro.js
        if [m["info"]["tier"] == m["info"]["best"] for m in ring["mods"] if m["kind"] in ("prefix", "suffix")] != [True, True, False]:
            sys.exit(f"{ring['name']}: only the last modifier may have a better tier at its item level.")
        for text in [d["text"] for d in server.read_drops()] + [x["text"] for x in server.read_kept()]:
            item, char = poeitem.parse(text), server.read_char()

            def ask() -> dict:
                comparison = poeitem.compare(item, equip, char)  # noqa: B023 - only called in this turn of the loop
                server.pob_for(item, text, comparison, equip, asked)  # noqa: B023 - only called in this turn of the loop
                return {va["slot"]: va["pob"] for va in comparison.get("variants", []) if va.get("pob")}
            if found := finished(ask, lambda r: any(p.get("pending") for p in r.values())):
                out["items"][item["name"]] = found
        server.CALCULATOR.stop()
    for x in out.values():
        for k in ("pob", "pending"):
            x.pop(k, None)
    target = introduction.EXAMPLE / "pob.json"
    target.write_bytes(("{\n" + ",\n".join(f"{json.dumps(k)}: {json.dumps(rounded(v), ensure_ascii=False, separators=(',', ':'))}" for k, v in out.items()) + "\n}\n").encode())
    print(target, f"{target.stat().st_size // 1024} KB", {k: len(json.dumps(v)) // 1024 for k, v in out.items()})


if __name__ == "__main__":
    main()
