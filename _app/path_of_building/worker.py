"""The process of its own in which Path of Building 2 calculates. Nobody imports it, pob_calc.py starts it.

Protocol: one JSON object per line. In: {"id": 1, "command": "swap", "arguments": ["Ring 1", "Item Class: …"]}. Out: {"id": 1, "ok": {…}}
or {"id": 1, "error": "…"}. The first line comes by itself when the program is ready. The process ends when its input is closed, also in the
middle of a calculation, so it cannot stay behind when the app ends.
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import sys
import threading
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))  # the Python of the package does not look there by itself


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path, help="folder of Path of Building 2, the one with Launch.lua")
    ap.add_argument("library", help="LuaJIT: the copy of lua51.dll")
    ap.add_argument("modules", help="search path for libraries written in C (lua-utf8)")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()
    out = os.fdopen(os.dup(1), "w", encoding="utf-8", buffering=1, newline="\n")
    os.dup2(2, 1)  # whatever the library prints itself must not get between the answers

    def answer(**x) -> None:
        out.write(json.dumps(x, ensure_ascii=False) + "\n")
        out.flush()
    questions: queue.Queue = queue.Queue()

    def listen() -> None:
        for line in sys.stdin:
            questions.put(line)
        os._exit(0)  # the app is gone. Lua may be in an endless loop, so this must not wait for it
    threading.Thread(target=listen, daemon=True).start()
    import engine
    try:
        lua = engine.start(a.folder, a.library, a.modules, lambda text: a.verbose and print(text, file=sys.stderr))
        info = json.loads(lua.call("CALL", "start"))
    except Exception as e:  # noqa: BLE001 - whatever it is, the app has to hear about it
        answer(id=0, error=f"{type(e).__name__}: {e}")
        return
    answer(id=0, ok=info)
    while True:
        try:
            d = json.loads(questions.get())
        except ValueError:
            continue
        try:
            answer(id=d["id"], ok=json.loads(lua.call("CALL", d["command"], *d.get("arguments", []))))
        except Exception as e:  # noqa: BLE001
            answer(id=d.get("id"), error=str(e))


if __name__ == "__main__":
    main()
