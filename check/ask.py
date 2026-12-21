"""ask.py <5.5|5.6> <what> [text] [--dry] [--no-pob] [--lang de]: one real question of the app about a copy of the demo character.

what: check, kept, skills, overall, question "<text>", suitability. The question and the answer go to .work/ai/.
Every request to an AI counts, also in later runs: after LIMIT there are no more. Do not raise it, the player allowed 40."""
import argparse, json, os, re, shutil, sys, tempfile, time
from pathlib import Path

LIMIT = 40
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
ap.add_argument("what", choices=("check", "kept", "skills", "overall", "question", "suitability"))
ap.add_argument("text", nargs="?", default="")
ap.add_argument("--dry", action="store_true", help="only write down the question, no request")
ap.add_argument("--no-pob", action="store_true")
ap.add_argument("--lang", default="en")
o = ap.parse_args()

base = ROOT / ".work/app"
if not (base / "_app/tree-data/compact.json").exists():
    raise SystemExit("Run numbers.py first, it loads the passive tree and the game data.")
shutil.copytree(ROOT / "_app", base / "_app", dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "node_modules"))
T = Path(tempfile.mkdtemp()).resolve()
shutil.copytree(ROOT / "tests/demo/Briarwen", T / "Briarwen")
pob = ROOT / ".work/pob"
settings = {"language": o.lang, "ai": {"provider": "claude", "models": {"claude": f"claude-opus-{o.model.replace('.', '-')}"}}}
if pob.exists() and not o.no_pob:
    settings["path_of_building"] = {"on": True, "folder": str(pob)}
(T / "armory-settings.json").write_text(json.dumps(settings), encoding="utf-8")
(T / "armory-profiles.json").write_text(json.dumps({"active": "Briarwen", "profiles": [{"folder": "Briarwen", "created": ""}]}), encoding="utf-8")
sys.path.insert(0, str(base / "_app"))
import ai, poeitem, server  # noqa: E402

ai.settings_file = lambda: T / "armory-settings.json"
server.BASE, server.C, server.OFFLINE, server.GAME_LOG = T, server.Paths(T / "Briarwen"), True, None
server.language()
if o.what == "check":  # the loot of the demo and the items of the tests, two of them at a vendor
    server.C.drops.unlink(missing_ok=True)
    texts = [x if isinstance(x, str) else x["text"] for x in json.loads((ROOT / "tests/items.json").read_text(encoding="utf-8"))]
    for i, t in enumerate(t for t in texts if poeitem.parse(t)):
        server.STATUS["vendor_mode"] = i in (1, 4)
        server.new_drop(t)
    server.STATUS["vendor_mode"] = False
real, seen = ai.ask, []


def ask(prompt, *a, **k):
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
        r = {"check": lambda: server.ai_check([]), "kept": server.ai_kept, "skills": server.ai_skills, "overall": server.ai_overall, "question": lambda: server.ai_question(o.text)}[o.what]()
        answer = r["answer"]
except (ai.AiError, RuntimeError) as e:
    answer = f"no answer: {e}"
finally:
    server.CALCULATOR.stop()
    time.sleep(.3)
    shutil.rmtree(T, ignore_errors=True)
OUT.mkdir(parents=True, exist_ok=True)
for n, prompt, text in seen:
    name = f"{n:02}-{o.model}-{o.what}{'-dry' if o.dry else ''}"
    (OUT / f"{name}-question.txt").write_text(prompt, encoding="utf-8")
    if text:
        (OUT / f"{name}-answer.md").write_text(text, encoding="utf-8")
    print(f"{name}: {len(prompt)} characters, {len(re.findall('Calculated by Path of Building 2', prompt))} items with numbers of Path of Building 2")
print(answer)
