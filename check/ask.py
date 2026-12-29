"""ask.py <5.5|5.6> <what> [text] [--dry] [--no-pob] [--lang de] [--game de] [--case <name>]: one real question of the app about a copy of the demo character.

what: every kind of question the app has. The question and the answer go to .work/ai/.
      check, kept, skills, overall, endgame, patch, suitability
      question "<text>", search "<what somebody is looking for>", build "<file with the text of a guide>"
      panel "<picture>" (character panel), gems "<picture>" and gear "<picture>" (guide). Draw the pictures yourself
case: a harder situation from cases.json: "drops" instead of the items of the tests, "gear", "stash", "kept", "deaths", "skills", "guide" (its gems), "tree" and "character" (some of its values) that are different, "new" (another character made for it), "panel" (values of the character panel), and "replace", which tries out
another wording of the question without changing the app.
Every request to an AI counts, also in later runs: after LIMIT there are no more. Do not raise it, the player allowed 20."""
import argparse, base64, json, os, re, shutil, sys, tempfile, time
from pathlib import Path

LIMIT = 20
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / ".work/ai"


def count(add: bool) -> int:
    """Requests so far. One file for each, created exclusively, so two runs at the same time cannot count the same one."""
    OUT.mkdir(parents=True, exist_ok=True)
    n = len(list(OUT.glob("request-*")))
    while add:
        if n >= LIMIT:
            raise SystemExit(f"{n} of {LIMIT} requests are used up. No more.")
        try:
            os.close(os.open(OUT / f"request-{n + 1:02}", os.O_CREAT | os.O_EXCL))
            return n + 1
        except FileExistsError:
            n += 1
    return n


ap = argparse.ArgumentParser()
ap.add_argument("model", choices=("5.5", "5.6"))
ap.add_argument("what", choices=("check", "kept", "skills", "overall", "endgame", "patch", "question", "search", "build", "panel", "gems", "gear", "suitability"))
ap.add_argument("text", nargs="?", default="")
ap.add_argument("--dry", action="store_true", help="only write down the question, no request")
ap.add_argument("--no-pob", action="store_true")
ap.add_argument("--lang", default="en")
ap.add_argument("--game", default="en", help="language of the game, for pictures of it")
ap.add_argument("--case")
o = ap.parse_args()
case = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))[o.case] if o.case else {}

base = ROOT / ".work/app"
if not (base / "_app/tree-data/compact.json").exists():
    raise SystemExit("Run numbers.py first, it loads the passive tree and the game data.")
shutil.copytree(os.environ.get("ARMORY_SOURCE") or ROOT / "_app", base / "_app", dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "node_modules"))
T = Path(tempfile.mkdtemp()).resolve()
shutil.copytree(ROOT / "tests/demo/Briarwen", T / "Briarwen")
pob = ROOT / ".work/pob"
settings = {"language": o.lang, "game_language": o.game, "ai": {"provider": "claude", "models": {"claude": f"claude-opus-{o.model.replace('.', '-')}"}}}
if pob.exists() and not o.no_pob:
    settings["path_of_building"] = {"on": True, "folder": str(pob)}
(T / "armory-settings.json").write_text(json.dumps(settings), encoding="utf-8")
(T / "armory-profiles.json").write_text(json.dumps({"active": "Briarwen", "profiles": [{"folder": "Briarwen", "created": ""}]}), encoding="utf-8")
sys.path.insert(0, str(base / "_app"))
import ai, pob_calc, poeitem, server  # noqa: E402

ai.settings_file = lambda: T / "armory-settings.json"
server.BASE, server.C, server.OFFLINE, server.GAME_LOG = T, server.Paths(T / "Briarwen"), True, None
server.language()
if o.what == "check":  # the loot of the demo and the items of the tests, two of them at a vendor
    server.C.drops.unlink(missing_ok=True)
    texts = case.get("drops") or [x if isinstance(x, str) else x["text"] for x in json.loads((ROOT / "tests/items.json").read_text(encoding="utf-8"))]
    for i, t in enumerate(t for t in texts if poeitem.parse(t)):
        server.STATUS["vendor_mode"] = i in (case.get("vendor", []) if case else (1, 4))
        server.new_drop(t)
    server.STATUS["vendor_mode"] = False
if case.get("new"):  # a character that has just been made, with nothing but what the case gives it
    server.setup_action({"action": "character", "new": True, **case["new"]})
if case.get("gear"):
    server.set_slots(case["gear"])
if case.get("panel"):  # the values of the character panel, entered with this gear
    server.sync_character(case["panel"])
if case.get("stash"):
    server.write_json(server.C.stash, {"items": case["stash"]})
if case.get("kept"):
    server.write_json(server.C.kept, {"items": [{"id": f"case{i}", "time": "2026-12-17 14:22:38", "found": "", "vendor": None, "reason": "", **x} for i, x in enumerate(case["kept"])]})
if case.get("maps"):
    server.write_json(server.C.maps, case["maps"])
if case.get("deaths"):
    server.write_json(server.C.deaths, case["deaths"])
if case.get("skills"):
    server.write_json(server.C.skills, {"weapon": {"supports": []}, "changed": "2026-12-24 12:00:00", "skills": [{"id": f"case{i}", "name": x["text"].split("\n")[2], "text": x["text"], "supports": [{"name": y.split("\n")[2], "text": y} for y in x["supports"]]} for i, x in enumerate(case["skills"])]})
if case.get("character"):  # class, level, act …
    server.write_json(server.C.character, {**server.read_char(), **case["character"]})
if case.get("tree"):
    server.write_json(server.C.tree, case["tree"])
if "guide" in case:
    server.write_json(server.C.guide_gems, case["guide"])
if o.what == "patch" and o.text:  # a file with the notes of a version, as gamedata.patch_parts() makes them out of the page: nothing is loaded
    notes = Path(o.text).read_text(encoding="utf-8"); version = re.search(r"\d+\.\d+\.\d+[a-z]?", notes)[0]
    server.check_patch = lambda: server.STATUS.update(patch_web={"found": [("1.0.0c", 2), (version, 0)], "live": {}, "time": ""})
    server.patch_notes = lambda n: notes
    server.write(server.C.patch_md, "# Patch status\n\n**Status: 1.0.0c Hotfix 2** The notes of 1.0.0 up to 1.0.0c Hotfix 2 were evaluated.\n\n## For the build (Plant Oracle)\n- ⚠ Thrashing Vines deal 10% less damage (1.0.0b)\n\n"
                 "## Items & Crafting\n- Greater Exalted Orbs need an item of level 35 (1.0.0)\n\n## Other\n- Fixed a crash in Act 2 (1.0.0c)\n")
if "path_of_building" in settings:  # in the app everything is calculated long before somebody asks
    started = time.monotonic()
    server.CALCULATOR.file = pob_calc.COPIES / "results.json.gz"  # kept for the next question, like in the app until the next start
    server.preload()
    print(f"calculated for {time.monotonic() - started:.0f} s, {len(server.CALCULATOR.results)} results" + ("" if server.CALCULATOR.results else f": {json.dumps(server.pob_more()[2], ensure_ascii=False)[:600]}"))
real, seen = ai.ask, []


def ask(prompt, *a, **k):
    for old, new in case.get("replace", []):
        assert re.search(old, prompt), old
        prompt = re.sub(old, new, prompt)
    if o.dry:
        seen.append((0, prompt, ""))
        raise ai.AiError("dry run")
    n = count(True)
    started = time.monotonic()
    try:
        r = real(prompt, *a, **k)
        seen.append((n, prompt, r["answer"]))
        return r
    except Exception as e:
        seen.append((n, prompt, f"ERROR {type(e).__name__}: {e}"))
        raise
    finally:
        print(f"request {n} of {LIMIT}, {time.monotonic() - started:.0f} s")


ai.ask = ask
try:
    if o.what == "suitability":
        r = ai.suitability_test(server.SYSTEM_CHECK, server.check_instruction(False, False, False), server.STATIC / "ai-test.png", server.C.dir)
        answer = json.dumps(r, ensure_ascii=False, indent=1)
    else:
        picture = {"image": "data:image/png;base64," + base64.b64encode(Path(o.text).read_bytes()).decode(), "name": Path(o.text).name} if o.what in ("panel", "gems", "gear") else {}
        r = {"check": lambda: server.ai_check([]), "kept": server.ai_kept, "skills": server.ai_skills, "overall": server.ai_overall, "question": lambda: server.ai_question(o.text),
             "endgame": server.ai_endgame, "patch": server.evaluate_patch, "search": lambda: server.ai_search(o.text), "build": lambda: server.setup_build(Path(o.text).read_text(encoding="utf-8"), "", ""),
             "panel": lambda: server.ai_screenshot(picture), "gems": lambda: server.read_guide_gems(None, picture), "gear": lambda: server.read_guide_gear(None, picture)}[o.what]()
        answer = r.get("answer") or json.dumps(r, ensure_ascii=False, indent=1)  # what the app has made of it, the answer itself is in the file
except (ai.AiError, RuntimeError) as e:
    answer = f"no answer: {e}"
finally:
    if server.CALCULATOR.unsaved:
        server.CALCULATOR._save()
    if server.CALCULATOR.process:  # not stop() of the calculator, it forgets the results
        server.CALCULATOR.process.stop()
    time.sleep(.3)
    shutil.rmtree(T, ignore_errors=True)
OUT.mkdir(parents=True, exist_ok=True)
for n, prompt, text in seen:
    name = f"{n:02}-{o.model}-{o.what}{'-' + o.case if o.case else ''}{'-' + o.lang if o.lang != 'en' else ''}{'-dry' if o.dry else ''}"
    (OUT / f"{name}-question.txt").write_text(prompt, encoding="utf-8")
    if text:
        (OUT / f"{name}-answer.md").write_text(text, encoding="utf-8")
    print(f"{name}: {len(prompt)} characters, {len(re.findall('Calculated by Path of Building 2', prompt))} items with numbers of Path of Building 2")
print(answer)
