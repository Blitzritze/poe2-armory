"""The list of everything there is in the app. Nothing on it may stay without a result.

    ledger.py update                       reads the code, the page and the guide: new things are added, gone ones leave, what has changed since its check is open again
    ledger.py                              how much is open, for every feature. Ends with 1 as long as something is
    ledger.py open <feature> [kind]        what is open there
    ledger.py set <state> "<evidence>" <id> [<id> …]   at most 20 at once, * at the end of an id stands for the rest
    ledger.py move <feature> <id> [<id> …] something belongs to another feature
    ledger.py texts <feature> <language>   every text of the interface there next to its translation, for reading
    ledger.py ran <coverage.json>          functions that no check has run, with the lines (coverage json -o …)

states: ok (checked, right) · fixed (evidence names the commit) · finding (evidence names the row of the report) · windows (not possible here, evidence says why)
evidence: what was done and how much of it, so that somebody else can do it again. “Looks good” is none."""
from __future__ import annotations

import ast
import collections
import hashlib
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP, FILE = ROOT / "_app", Path(__file__).with_name("ledger.tsv")
STATES = ("ok", "fixed", "finding", "windows")
FEATURES = {1: "Setup, characters, imports", 2: "Items, comparison, card", 3: "Crafting", 4: "Character, weapon sets, damage numbers", 5: "Skills", 6: "Passive tree", 7: "Stash",
            8: "Campaign, search strings, what killed me", 9: "Endgame", 10: "Advisor, AI, archive", 11: "Settings, languages, introduction, overlay", 12: "Start, updates, files, security"}
FILES = {"ai.py": 10, "ai_accounts.py": 10, "build_file.py": 1, "campaign.py": 8, "characters.py": 1, "crafts.py": 3, "death_image.py": 8, "deaths.py": 8, "endgame.py": 9, "game_keys.py": 11,
         "game_language.py": 2, "gamedata.py": 3, "images.py": 12, "introduction.py": 11, "item_card.py": 2, "item_summary.py": 2, "loading.py": 12, "network.py": 12, "next_steps.py": 8, "pob_calc.py": 4,
         "pob_code.py": 1, "poeitem.py": 2, "quests.py": 8, "search_builder.py": 8, "self_test.py": 12, "translation.py": 11, "tree.py": 6, "tree_image.py": 6, "tree_log.py": 6, "updates.py": 12, "wanted.py": 4,
         "tools/ai_test_image.py": 10, "tools/build_frames.py": 11, "tools/example.py": 11, "tools/languages.py": 11, "tools/languages_js.mjs": 11, "tools/package.py": 12, "tools/try_package.py": 12,
         "path_of_building/bridge.lua": 4, "path_of_building/engine.py": 4, "path_of_building/window.lua": 4, "path_of_building/worker.py": 4,
         "static/ai.js": 10, "static/app.js": 2, "static/build-file.js": 1, "static/campaign.js": 8, "static/character.js": 4, "static/craft.js": 3, "static/death.js": 8, "static/dialog.js": 11, "static/endgame.js": 9,
         "static/fold.js": 11, "static/intro.js": 11, "static/language.js": 11, "static/loading.js": 12, "static/loot.js": 2, "static/overlay.js": 11, "static/pob-calc.js": 4, "static/pob-code.js": 1, "static/pob-more.js": 6,
         "static/search.js": 8, "static/self-test.js": 12, "static/settings.js": 11, "static/setup.js": 1, "static/skills.js": 5, "static/theme.js": 11, "static/tree.js": 6, "static/updates.js": 12, "static/wanted.js": 4,
         "static/index.html": 11, "static/answer.html": 10, "static/card.html": 2, "static/tracker.html": 8, "overlay/main.js": 11, "overlay/preload.js": 11, "overlay/answer-preload.js": 10, "overlay/card-preload.js": 2, "overlay/tracker-preload.js": 8}
SECTIONS = {"Files": 12, "drops.txt": 2, "Game log": 8, "Following": 8, "What to do next": 8, "Introduction": 11, "Passive points": 6, "Search strings": 8, "Recognising crafts": 3, "Kept items": 2, "gear.txt": 4, "Character, stash": 4,
            "Clipboard": 2, "Language of the game": 2, "Images": 12, "Patch notes": 11, "Game data": 3, "AI": 10, "Language of the interface": 11, "Skills": 5, "Build files": 1, "Export codes": 1, "Calculating": 4, "Passive tree": 6,
            "Overlay": 11, "Backup": 12, "Updates": 12, "Self-test": 12, "Only one": 12, "Sync": 4, "HTTP": 12, "Profiles": 1}
WORDS = ((r"question|overall|/api/ai$|/ai/check|ai_check|archive", 10), (r"craft|omen|essence|rune|socket", 3), (r"stash|currency", 7), (r"skill|gem|support", 5), (r"tree|passive|node|target", 6), (r"waystone|endgame|\bmap|maps|checklist", 9), (r"quest|death|search|tracker|campaign|boss|act\b", 8),
         (r"goal|answer|advisor|archive|history|question|ai_|askAi", 10), (r"patch|language|overlay|intro|tour|notification", 11), (r"build|guide|profile|setup|code|screenshot|picture", 1), (r"pob|calc|wanted|weapon|charm|resi|attribute|sync|gear", 4),
         (r"backup|update|quit|token|instance|image|icon", 12), (r"drop|loot|item|kept|keep|vendor|market|compar", 2))
TABS = {"character": 4, "campaign": 8, "endgame": 9, "skills": 5, "tree": 6, "stash": 7, "loot": 2, "advisor": 10, "archive": 10, "settings": 11, "setup": 1}
GUIDE = {"Starting and quitting": 12, "Characters and setup": 1, "Introduction": 11, "Overlay": 11, "Loot": 2, "The comparison": 2, "Damage and the largest hits you survive": 4, "Modifier tiers": 3, "Crafting": 3, "Verdicts": 10,
         "Answers of the AI": 10, "Vendors and market": 2, "Character": 4, "Build files": 1, "Path of Building 2": 1, "Reading screenshots": 1, "Skills": 5, "Passive tree": 6, "Points from the game": 6, "Stash": 7, "Campaign": 8,
         "What killed me?": 8, "Search strings": 8, "Endgame": 9, "Advisor": 10, "Archive": 10, "AI providers": 10, "Without an AI": 10, "Game data and images": 12, "Language of the game": 2, "Settings": 11, "Updates": 12,
         "Self-test": 12, "Your files": 12, "Command line": 12}


def short(text: str) -> str:
    return hashlib.sha256(re.sub(r"\s+", " ", text).encode()).hexdigest()[:8]


def by_words(text: str, else_: int) -> int:
    return next((f for words, f in WORDS if re.search(words, text)), else_)


def python(file: str) -> dict[str, tuple[int, str]]:
    source, out = (APP / file).read_text(encoding="utf-8"), {}
    lines = source.splitlines()
    heads = [(i, m[1]) for i, z in enumerate(lines, 1) if (m := re.match(r"# --- (.+?) -*$", z))] if file == "server.py" else []

    def feature(line: int, name: str) -> int:
        if file != "server.py":
            return FILES[file]
        head = next((h for i, h in reversed(heads) if i <= line), "Files")
        section = next(f for start, f in SECTIONS.items() if head.startswith(start))
        # these sections have parts of several features by now, the name says more
        return by_words(name, section) if section in (8, 10, 11) or head.startswith(("Introduction", "HTTP", "Calculating", "Character, stash")) else section

    def walk(n: ast.AST, before: str) -> None:
        for c in ast.iter_child_nodes(n):
            if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = f"{before}{c.name}"
                if not isinstance(c, ast.ClassDef):
                    out[f"py {file} {name}"] = feature(c.lineno, name), short(ast.get_source_segment(source, c))
                walk(c, name + ".")
            elif not isinstance(c, ast.expr):
                walk(c, before)
    tree = ast.parse(source)
    walk(tree, "")
    for n in tree.body:
        for t in n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []:
            for x in t.elts if isinstance(t, ast.Tuple) else [t]:
                if isinstance(x, ast.Name) and re.fullmatch(r"_?[A-Z][A-Z0-9_]+", x.id):
                    out[f"const {file} {x.id}"] = feature(n.lineno, x.id), short(ast.get_source_segment(source, n))
    return out


SCRIPT = re.compile(r"""^\s*(?:(?:async\s+)?function\s+(?P<f>\w+)|(?:window\.(?P<w>\w+)|(?:const|let|var)\s+(?P<c>\w+))\s*=\s*(?:async\s*)?(?:\([^)\n]*\)|\w+)\s*=>|(?:const|let)\s+(?P<k>[A-Z][A-Z0-9_]{2,})\s*=|(?:local\s+)?function\s+(?P<l>[\w.:]+)\()"""
                    r"""|(?:\$\((?P<q>['"`])(?P<on>.+?)(?P=q)\)|(?P<o>\w+))\??\.addEventListener\(['"](?P<e>\w+)|(?P<ipc>ipcMain|app|tray|\w*[wW]in(?:dow)?)\.(?:on|handle|once)\(['"](?P<i>[\w-]+)""", re.M)


def script(file: str) -> dict[str, tuple[int, str]]:
    source, out = (APP / file).read_text(encoding="utf-8"), {}
    found = list(SCRIPT.finditer(source))
    for m, following in zip(found, [*found[1:], None]):
        g = m.groupdict()
        name = g["f"] or g["w"] or g["c"] or g["k"] or g["l"] or (f"on {g['on'] or g['o']} {g['e']}" if g["e"] else f"on {g['ipc']} {g['i']}")
        nr, text = 1, source[m.start():following.start() if following else len(source)]
        while (key := f"js {file} {name}" + (f" #{nr}" if nr > 1 else "")) in out:
            nr += 1
        out[key] = by_words(name.lower(), FILES[file]) if file in ("static/app.js", "overlay/main.js") else FILES[file], short(text)
    return out


CONTROLS = ("button", "input", "select", "textarea", "summary", "a")


class Page(HTMLParser):
    """Everything somebody can click or fill in, with the tab or dialog it is in."""
    def __init__(self):
        super().__init__()
        self.at, self.out, self.last = [], [], None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("section", "dialog", "nav", "header", "aside", "footer") or tag == "div" and a.get("id") in ("setup", "banner"):
            self.at.append((tag, a.get("id") or a.get("class") or tag))
        if tag in CONTROLS:
            self.last = [self.at[-1][1] if self.at else "page", tag, a, ""]
            self.out.append(self.last)

    def handle_endtag(self, tag):
        if self.at and self.at[-1][0] == tag:
            self.at.pop()
        if self.last and self.last[1] == tag:
            self.last = None

    def handle_data(self, text):
        if self.last:
            self.last[3] += text


def controls() -> dict[str, tuple[int, str]]:
    out: dict[str, tuple[int, str]] = {}
    page = Page()
    page.feed((APP / "static/index.html").read_text(encoding="utf-8"))
    for place, tag, a, text in page.out:
        name = a.get("id") or next((f"{k}={v}" for k, v in a.items() if k.startswith("data-") and k != "data-ai"), "") or " ".join(text.split())[:40] or a.get("class") or ""
        out[f"ui index.html {place} {tag} {name}"] = TABS.get(place.removeprefix("tab-"), by_words(name.lower(), 11)), ""
    for p in [*sorted((APP / "static").glob("*.js")), *(APP / "static" / f"{n}.html" for n in ("answer", "card", "tracker"))]:
        for m in re.finditer(r"<(button|input|select|textarea|summary|a)\b([^>]*)>([^<`$]*)", p.read_text(encoding="utf-8")):
            what = re.search(r'\bid="([^"$]+)"|\b(data-[\w-]+(?:="[^"$]*")?)|\bname="([^"$]+)"|\bvalue="([^"$]+)"', m[2])
            name = next(filter(None, what.groups()), "") if what else " ".join(m[3].split())[:40] or (re.search(r'class="([^"$]*)', m[2]) or ["", ""])[1]
            file = f"static/{p.name}"
            out[f"ui {p.name} {m[1]} {name}"] = by_words(name.lower(), FILES[file]) if p.name == "app.js" else FILES[file], ""
    return out


def routes() -> dict[str, tuple[int, str]]:
    """What the server answers, and with which actions."""
    source, out = (APP / "server.py").read_text(encoding="utf-8"), {}
    for method in ("GET", "POST"):
        body = re.search(rf"^    def do_{method}\(self\).*?(?=^    def |^\S)", source, re.M | re.S)[0]
        for r in sorted(set(re.findall(r'"(/(?:api/)?[\w./-]*)"', body))):
            out[f"api {method} {r}"] = by_words(r, 12), ""
    return out


def documents() -> dict[str, tuple[int, str]]:
    """Every sentence that promises something, as the bullet, row or paragraph it is in."""
    out = {}
    for file in ("docs/guide.md", "README.md", "docs/languages.md", "CONTRIBUTING.md"):
        feature, head, code = 11 if "languages" in file else 12, "", False
        for line in (ROOT / file).read_text(encoding="utf-8").splitlines():
            z = line.strip()
            code ^= z.startswith("```")
            if m := re.match(r"#+ (.+)", z):
                head = m[1]
                feature = GUIDE.get(head, feature) if "guide" in file else feature
            elif not code and re.search(r"\w{3}", re.sub(r"<[^>]*>|\([^)]*\)", "", z)) and not re.fullmatch(r"[|\-: ]+", z) and not z.startswith(("- [", "```")):
                out[f"doc {Path(file).name} {short(z)} {re.sub(r'[*`|>]', '', z).strip()[:60]}"] = feature, ""
    return out


def languages():
    sys.path.insert(0, str(APP / "tools"))
    import languages as tool
    return tool


def texts(rows: dict) -> dict[int, dict[str, tuple[str, str]]]:
    """{feature: {English text: (part of the language file, place)}}"""
    tool, out = languages(), collections.defaultdict(dict)
    page, source = (APP / "static/index.html").read_text(encoding="utf-8"), ast.parse((APP / "server.py").read_text(encoding="utf-8"))
    spans = [(n.lineno, n.end_lineno, n.name) for n in source.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
    sections = [(m.start(), TABS.get(m[1], 11)) for m in re.finditer(r'<section id="tab-(\w+)"', page)]
    for part, found in (("texts", tool.node("texts", APP.as_posix(), *tool.INTERFACE)), ("server", tool.server_texts())):
        for text, place in found.items():
            file, _, line = place.partition(":")
            feature = FILES.get(file, 11)
            if file == "server.py":
                name = next((n for a, b, n in spans if a <= int(line) <= b), "")
                feature = next((int(r[0]) for k, r in rows.items() if k == f"py server.py {name}"), by_words(text.lower(), 12))
            elif file == "static/index.html":
                at = page.find(re.split(r"<|\{|\|", text)[0].strip()[:30] or "\0")
                feature = next((f for start, f in reversed(sections) if 0 <= start <= at), 11)
            out[feature][text] = part, place
    return out


def everything(rows: dict, with_texts: bool = True) -> dict[str, tuple[int, str]]:
    out: dict[str, tuple[int, str]] = {}
    for p in sorted([*APP.glob("*.py"), *(APP / "tools").glob("*.py"), *(APP / "path_of_building").glob("*.py")]):
        out |= python(p.relative_to(APP).as_posix())
    for p in sorted([*(APP / "static").glob("*.js"), *(APP / "static").glob("*.html"), *(APP / "overlay").glob("*.js"), *(APP / "path_of_building").glob("*.lua"), APP / "tools/languages_js.mjs"]):
        out |= script(p.relative_to(APP).as_posix())
    out |= controls() | routes() | documents()
    source = (APP / "server.py").read_text(encoding="utf-8")
    for name in re.findall(r'self\.\w+ = self\.dir / "([\w.-]+)"', source) + ["armory-settings.json", "armory-profiles.json", "overlay/settings.json", "path-of-building/results.json.gz"]:
        out[f"file {name}"] = 12, ""  # damaged, half, empty, from an older version, open in another program, two writers at once
    for n in ast.parse(source).body:
        if isinstance(n, ast.FunctionDef) and any(isinstance(c, ast.Call) and getattr(c.func, "id", "") == "ask_ai" for c in ast.walk(n)):
            out[f"ai {n.name}"] = by_words(n.name.removeprefix("ai_"), 10), short(ast.get_source_segment(source, n))
    out["ai suitability_test"] = 10, ""
    for step in re.findall(r"^  (\w+): \(\) => \(\{", (APP / "static/intro.js").read_text(encoding="utf-8"), re.M):
        out[f"tour {step}"] = 11, ""
    for p in sorted((APP / "static/layout").glob("*.json")):
        out[f"layout {p.name}"] = by_words(p.stem, 11), short(p.read_text(encoding="utf-8"))
    for p in sorted((APP / "static").glob("*.css")):
        out[f"css {p.name}"] = 11, short(p.read_text(encoding="utf-8"))
    for p in sorted((APP / "templates").iterdir()):
        out[f"template {p.name}"] = 8 if p.name == "quests.json" else 10, short(p.read_text(encoding="utf-8"))
    for p in sorted((APP / "example").rglob("*.*")):
        out[f"example {p.name}"] = 11, short(p.read_text(encoding="utf-8"))
    for p in sorted([*ROOT.glob("*.cmd"), *(ROOT / ".github").rglob("*.yml")]):
        out[f"script {p.name}"] = 12, short(p.read_text(encoding="utf-8"))
    if not with_texts:
        return out
    known = {**{k: [str(f), "", "", h] for k, (f, h) in out.items()}, **rows}
    for feature, found in sorted(texts(known).items()):
        for p in sorted((APP / "static/languages").glob("*.json")):
            d = json.loads(p.read_text(encoding="utf-8"))
            out[f"lang {p.stem} {feature:02}"] = feature, short(json.dumps([[t, d[part].get(t)] for t, (part, _) in sorted(found.items())], ensure_ascii=False))
    return out


def load() -> dict[str, list[str]]:
    """{id: [feature, state, evidence, fingerprint]}"""
    return {r[1]: [r[0], r[2], r[3], r[4]] for z in FILE.read_text(encoding="utf-8").splitlines() if len(r := z.split("\t")) == 5} if FILE.exists() else {}


def save(rows: dict) -> None:
    new = FILE.with_suffix(".new")
    new.write_text("".join("\t".join((r[0], k, *r[1:])) + "\n" for k, r in sorted(rows.items(), key=lambda x: (int(x[1][0]), x[0]))), encoding="utf-8", newline="\n")
    new.replace(FILE)


def choose(rows: dict, wanted: list[str]) -> list[str]:
    out = []
    for w in wanted:
        found = [k for k in rows if k.startswith(w[:-1])] if w.endswith("*") else [w] if w in rows else []
        if not found:
            sys.exit(f"Not in the list: {w}")
        out += found
    return list(dict.fromkeys(out))


def main(task: str = "", *a: str) -> int:
    rows = load()
    if task == "update":
        now, new, again = everything(rows), 0, 0
        gone = [k for k in rows if k not in now]
        for k, (feature, mark) in now.items():
            if k not in rows:
                rows[k], new = [str(feature), "", "", mark], new + 1
            elif rows[k][3] != mark:
                again += bool(rows[k][1])
                rows[k] = [rows[k][0], "", f"changed since: {rows[k][1]} {rows[k][2]}"[:200] if rows[k][1] else rows[k][2], mark]
        save({k: r for k, r in rows.items() if k in now})
        print(f"{len(now)} in the list, {new} new, {len(gone)} gone, {again} changed since their check and open again")
        return 0
    if task == "open":
        for k, r in rows.items():
            if r[0] == a[0].lstrip("0") and not r[1] and (len(a) < 2 or k.startswith(a[1] + " ")):
                print(k + (f"   ({r[2]})" if r[2] else ""))
        return 0
    if task == "set":
        state, evidence, ids = a[0], " ".join(a[1].split()), choose(rows, list(a[2:]))
        if state not in STATES or len(evidence) < 15 or len(ids) > 20:
            sys.exit(f"The state is one of {', '.join(STATES)}, the evidence has at least 15 characters, and at most 20 at once (these are {len(ids)}).")
        if state == "fixed" and not re.search(r"\b[0-9a-f]{7,}\b", evidence):
            sys.exit("Name the commit.")
        now = everything(rows, any(k.startswith("lang ") for k in ids))
        for k in ids:
            rows[k][1:] = [state, evidence, now[k][1] if k in now else rows[k][3]]
        save(rows)
        print(len(ids), state)
        return 0
    if task == "move":
        for k in choose(rows, list(a[1:])):
            rows[k][0] = str(int(a[0]))
        save(rows)
        return 0
    if task == "texts":
        d = json.loads((APP / "static/languages" / f"{a[1]}.json").read_text(encoding="utf-8"))
        for t, (part, place) in sorted(texts(rows)[int(a[0])].items(), key=lambda x: x[1][1]):
            print(f"[{place}] {t}\n   = {d[part].get(t) or '(missing)'}")
        return 0
    if task == "ran":
        report = {Path(f).as_posix().split("_app/")[-1]: set(x["executed_lines"]) for f, x in json.loads(Path(a[0]).read_text(encoding="utf-8"))["files"].items()}
        never = 0
        for file, ran in sorted(report.items()):
            if (APP / file).suffix == ".py" and (APP / file).exists():
                tree = ast.parse((APP / file).read_text(encoding="utf-8"))
                for n in ast.walk(tree):
                    if isinstance(n, ast.FunctionDef):
                        body = {c.lineno for s in n.body for c in ast.walk(s) if isinstance(c, ast.stmt) and not (isinstance(c, ast.Expr) and isinstance(c.value, ast.Constant))}
                        if body and (left := sorted(body - ran)) and (len(left) == len(body) or len(left) > 2):
                            never += len(left) == len(body)
                            print(f"{file}:{n.lineno} {n.name}: {'never' if len(left) == len(body) else f'{len(left)} of {len(body)} statements never, lines ' + ', '.join(map(str, left[:12]))}")
        print(f"{never} functions never")
        return 0
    if task:
        sys.exit(__doc__)
    total = collections.Counter()
    for f, name in FEATURES.items():
        c = collections.Counter(r[1] or "open" for r in rows.values() if r[0] == str(f))
        total += c
        print(f"{f:2} {name:45} {sum(c.values()):5}   " + "  ".join(f"{s} {c[s]}" for s in ("open", *STATES) if c[s]))
    print(f"   {'':45} {sum(total.values()):5}   " + "  ".join(f"{s} {total[s]}" for s in ("open", *STATES) if total[s]))
    often = [(n, e) for e, n in collections.Counter(r[2] for r in rows.values() if r[1]).most_common(8) if n > 20]
    for n, e in often:
        print(f"   the same evidence {n} times, is it true for each of them? {e[:110]}")
    return 1 if total["open"] or not rows else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
