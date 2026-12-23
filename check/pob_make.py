"""pob_make.py <first seed> <last seed> [out.json]: characters made at random by the real Path of Building 2 in .work/pob, with what the program itself says about them: the export code, the
build file for the game, every item with its lines and values, gems, passives, the numbers of the character panel. Runs the program in this process."""
import json, os, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
first, last = int(sys.argv[1]), int(sys.argv[2]); out = Path(sys.argv[3] if len(sys.argv) > 3 else ROOT / f".work/pobmade/{first}-{last}.json").resolve(); out.parent.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT / "_app/path_of_building")); import engine  # noqa: E402, E401
# every kind of weapon comes up at least once within nine characters
WEAPONS = ["Wand", "Sceptre", "One Hand Mace", "One Hand Sword", "One Hand Axe", "Dagger", "Claw", "Flail", "Spear", "Staff", "Bow", "Crossbow", "Two Hand Mace", "Two Hand Sword", "Two Hand Axe", "Talisman", "Warstaff", "Staff"]
began, log = time.monotonic(), []
lua = engine.start(ROOT / ".work/pob", str(ROOT / ".work/pob/lua51.dll"), str(ROOT / ".work/pob/?.dll"), log.append)
info = json.loads(lua.call("CALL", "start")); print("Path of Building", info, f"{time.monotonic() - began:.0f} s")
lua.run((ROOT / "check/pob_driver.lua").read_text(encoding="utf-8"), "pob_driver.lua")
if "--types" in sys.argv: print(lua.call("TYPES").decode()); sys.exit()
made = []
for seed in range(first, last + 1):
    t = time.monotonic()
    try: d = json.loads(lua.call("MAKE", str(seed), ",".join(WEAPONS[(seed * 2 + i) % len(WEAPONS)] for i in range(3))))
    except engine.LuaError as e: print(seed, "ERROR", str(e)[:1200]); continue
    made.append(d); print(seed, d["class"], d.get("ascendancy"), d["level"], len(d["items"]), "items", len(d["nodes"]), "passives", len(d["skills"]), "groups", f"{time.monotonic() - t:.1f} s", d["problems"][:3])
out.write_text(json.dumps(made, ensure_ascii=False), encoding="utf-8"); print(len(made), "characters", out.stat().st_size, "bytes", f"{time.monotonic() - began:.0f} s")
