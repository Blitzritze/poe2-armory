"""runtests.py [--modes net,nonet] [--jobs 2] [--no-cover] [module …]
Every test module in a process of its own and in its own copy of the app, so that they cannot disturb each other. Longest first.
net: Python of the venv (numpy, Pillow), under coverage. nonet: Python of the system, in a network namespace that only has the loopback."""
import argparse, json, os, re, shutil, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".work"
ap = argparse.ArgumentParser()
ap.add_argument("--modes", default="net,nonet")
ap.add_argument("--jobs", type=int, default=2)
ap.add_argument("--no-cover", action="store_true")
ap.add_argument("modules", nargs="*")
o = ap.parse_args()
out = WORK / "tests"; out.mkdir(parents=True, exist_ok=True)
times_file = out / "times.json"
times = json.loads(times_file.read_text()) if times_file.exists() else {}
modules = o.modules or sorted(p.stem for p in (ROOT / "tests").glob("test_*.py"))
jobs = sorted(((m, k) for m in modules for k in o.modes.split(",")), key=lambda x: -times.get("/".join(x), (ROOT / "tests" / f"{x[0]}.py").stat().st_size / 4000))
venv = WORK / "venv/bin/python"
if not o.no_cover:
    for f in out.glob("cover.*"):
        f.unlink()
(out / "coveragerc").write_text(f"[run]\nparallel = true\ndata_file = {out}/cover\npatch = subprocess\nsource_pkgs =\nsource = _app\n[paths]\napp =\n  {ROOT}/_app\n  */_app\n")


def run(job):
    module, mode = job
    here = WORK / "t" / f"{module}-{mode}"
    shutil.rmtree(here, ignore_errors=True)
    here.mkdir(parents=True)
    for x in ("_app", "tests", "docs", ".github", "README.md", "CHANGELOG.md", "CONTRIBUTING.md", "LICENSE", ".gitignore", ".gitattributes", "Install.cmd", "Start Armory.cmd", "Start Armory (console).cmd"):
        a = ROOT / x
        shutil.copytree(a, here / x, ignore=shutil.ignore_patterns("__pycache__", "node_modules", "game-data", "tree-data", "icons", "path-of-building", "example-profile")) if a.is_dir() else shutil.copy2(a, here / x)
    env = {**os.environ, "TMPDIR": str(here / "tmp"), "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}
    (here / "tmp").mkdir()
    if mode == "net":
        cmd = [str(venv), *(["-m", "coverage", "run", f"--rcfile={out / 'coveragerc'}"] if not o.no_cover else []), "-m", "unittest", "-v", f"tests.{module}"]
    else:
        py = str(venv) if module == "test_deaths" else sys.executable if "venv" not in sys.executable else "/usr/bin/python3"
        uid, gid = os.getuid(), os.getgid()
        # only the loopback, then back to the own user, because root ignores the rights of files
        cmd = ["unshare", "-rn", "bash", "-c", 'ip link set lo up && exec unshare --user --map-user=%d --map-group=%d "$@"' % (uid, gid), "x", py, "-m", "unittest", "-v", f"tests.{module}"]
    start = time.monotonic()
    try:
        r = subprocess.run(cmd, cwd=here, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900)
        text, code = r.stdout.decode("utf-8", "replace"), r.returncode
    except subprocess.TimeoutExpired as e:
        text, code = (e.stdout or b"").decode("utf-8", "replace") + "\nTIMEOUT", -1
    took = time.monotonic() - start
    (out / f"{module}-{mode}.log").write_text(text, encoding="utf-8")
    shutil.rmtree(here, ignore_errors=True)
    n = re.search(r"^Ran (\d+) test", text, re.M)
    skipped = re.findall(r"^(\w+) \(.*?\).*? \.\.\. skipped '?(.*?)'?$", text, re.M)
    return module, mode, code, int(n[1]) if n else 0, skipped, took


began = time.monotonic()
with ThreadPoolExecutor(o.jobs) as pool:
    done = list(pool.map(run, jobs))
for m, k, code, n, skipped, took in done:
    times[f"{m}/{k}"] = round(took, 1)
times_file.write_text(json.dumps(times, indent=1, sort_keys=True))
for mode in o.modes.split(","):
    mine = [d for d in done if d[1] == mode]
    print(f"{mode}: {sum(d[3] for d in mine)} tests in {len(mine)} modules, {sum(len(d[4]) for d in mine)} skipped, failed modules: {[d[0] for d in mine if d[2]] or 'none'}, modules without a test: {[d[0] for d in mine if not d[3]] or 'none'}")
reasons = {}
for m, k, _, _, skipped, _ in done:
    for name, why in skipped:
        reasons.setdefault((m, why[:110]), set()).add(f"{name}/{k}")
for (m, why), names in sorted(reasons.items()):
    print(f"  skipped {m}: {why}: {len(names)}")
print("slowest:", ", ".join(f"{m}/{k} {t:.0f} s" for m, k, *_, t in sorted(done, key=lambda d: -d[-1])[:6]))
print(f"{time.monotonic() - began:.0f} s in all")
sys.exit(any(d[2] or not d[3] for d in done))
