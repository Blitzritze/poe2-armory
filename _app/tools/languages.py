"""Check the language files or start a new one. Needs Node.js (only for this tool, not for the app).

    python tools/languages.py                     check all languages: what is missing, what is no longer used
    python tools/languages.py new fr "Français"   new language: creates static/languages/fr.json, prefilled with the English texts

Then replace the English texts on the right with your translation. Whatever is missing or still English shows up in English
in the app. The new language appears in the app after a restart ("Design and language"). See docs/languages.md.
"""
from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
LANGUAGES = APP / "static" / "languages"
INTERFACE = ["static/index.html", "static/tracker.html", "static/app.js", "static/tree.js", "static/setup.js", "static/endgame.js",
             "static/campaign.js", "static/skills.js", "static/ai.js", "static/theme.js", "static/overlay.js", "overlay/main.js"]
PYTHON = ["server.py", "poeitem.py", "endgame.py", "campaign.py", "tree.py", "tree_image.py", "gamedata.py", "images.py", "ai.py", "ai_accounts.py", "characters.py"]
FIELDS = {"fehler", "tipp", "warum", "info", "hinweis", "plan", "titel", "grund", "zusatz", "platz", "thema"}  # dict keys whose values are displayed
LISTS = {"warn", "infos"}
CALLS = {"hinweis_setzen", "_fc_delta", "verlauf_eintrag", "ki_verlauf", "wort", "ls", "melden"}
CONSTANTS = {"SLOT_LABEL": None, "KURZ_REIHE": None, "DELTA_KEYS": 1, "WAYSTONE_REGELN": 2, "FAKTEN": 0, "EMPFOHLEN": 2}  # column with the displayed text
# Built from parts in the code; the language file contains the finished versions
COMPOSED = {"{0}{1} als {2} angelegt{3}{4}", "{0} aufbewahrt (liegt im Lager){1}", "Passivbaum ({0}) {1}", "Waystone{0}: {1}", "{0} · {1} · Level {2}",
            "Ollama: {0}", "Profil: {0}{1}", "gespeichert: {0}{1}", "Check: {0}{1}", "Aufbewahrte prüfen: {0}{1}"}
VERDICTS = ("Anlegen", "Kaufen", "Craften", "Aufheben", "Weg", "Laufen", "Umrollen")  # the app reads these words from the AI's answers
INTERNAL = re.compile(r"[a-z_]+|[\w.]+\.(?:net|tw|com)|GGG")  # identifiers and sources, nothing to translate
SKIP = {"argumente", "main_test", "ki_screenshot"}


def pattern(n: ast.AST) -> str | None:
    """Text of an expression, inserted values as {0}, {1} …"""
    nr = iter(range(99))

    def walk(x) -> str | None:
        if isinstance(x, ast.Constant) and isinstance(x.value, str):
            return x.value
        if isinstance(x, ast.JoinedStr):
            return "".join(v.value if isinstance(v, ast.Constant) else f"{{{next(nr)}}}" for v in x.values)
        if isinstance(x, ast.BinOp) and isinstance(x.op, ast.Add):
            a, b = walk(x.left), walk(x.right)
            return None if a is None and b is None else (a if a is not None else f"{{{next(nr)}}}") + (b if b is not None else f"{{{next(nr)}}}")
        return None
    return walk(n)


def server_texts() -> dict[str, str]:
    """Texts in the Python files that end up on screen or in the log: {text: location}."""
    out: dict[str, str] = {}
    for file in PYTHON:
        def add(n: ast.AST) -> None:
            if isinstance(n, ast.IfExp):
                add(n.body), add(n.orelse)
            elif isinstance(n, (ast.List, ast.Tuple, ast.Dict)):
                for x in n.values if isinstance(n, ast.Dict) else n.elts:
                    add(x)
            elif isinstance(n, ast.ListComp):
                add(n.elt)
            elif (t := pattern(n)) and re.search(r"[^\W\d_]{2}", t) and not INTERNAL.fullmatch(t) and t.strip() not in COMPOSED:
                out.setdefault(t.strip(), f"{file}:{n.lineno}")

        def walk(n: ast.AST, fn: str) -> None:
            fn = n.name if isinstance(n, ast.FunctionDef) else fn
            if fn in SKIP:
                return
            if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call):
                for a in n.exc.args:
                    add(a)
            elif isinstance(n, ast.Call):
                name = n.func.id if isinstance(n.func, ast.Name) else n.func.attr if isinstance(n.func, ast.Attribute) else ""
                target = n.func.value if isinstance(n.func, ast.Attribute) else None
                if name in CALLS or name == "append" and (isinstance(target, ast.Name) and target.id in LISTS or
                                                         isinstance(target, ast.Subscript) and pattern(target.slice) == "hinweise"):
                    for a in n.args:
                        add(a)
            elif isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name) and n.target.id in LISTS:
                add(n.value)
            elif isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id in CONSTANTS:
                column = CONSTANTS[n.targets[0].id]
                for x in [n.value] if column is None else [row.elts[column] for row in n.value.elts]:
                    add(x)
            elif isinstance(n, ast.Dict):
                for k, v in zip(n.keys, n.values):
                    if isinstance(k, ast.Constant) and k.value in FIELDS:
                        add(v)
            for c in ast.iter_child_nodes(n):
                walk(c, fn)
        walk(ast.parse((APP / file).read_text(encoding="utf-8")), "")
    return out


def node(*args: str, stdin: str = "") -> dict | list:
    r = subprocess.run(["node", str(APP / "tools" / "languages_js.mjs"), *args], input=stdin, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        sys.exit("Node.js reports: " + r.stderr[-800:])
    return json.loads(r.stdout)


def check() -> int:
    interface, server = node("texts", APP.as_posix(), *INTERFACE), server_texts()
    source = "\n".join(p.read_text(encoding="utf-8") for p in [APP / f for f in PYTHON] + [APP / "static" / "layout" / "stash.json", APP / "templates" / "quests.json"])
    english = json.loads((LANGUAGES / "en.json").read_text(encoding="utf-8"))
    problems = 0
    for p in sorted(LANGUAGES.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        texts, srv = d.get("texte", {}), d.get("server", {})
        unknown = {t: server[t] for t in node("server", APP.as_posix(), p.as_posix(), stdin=json.dumps(list(server)))}
        wrong = [k for k, v in {**texts, **srv}.items() if set(re.findall(r"\{(\d+)", v)) - set(re.findall(r"\{(\d+)", k))]
        tags = [k for k, v in texts.items() if v and sorted(re.findall(r"</?\w+>", k)) != sorted(re.findall(r"</?\w+>", v))]
        unused = [k for k in texts if k not in interface] + [k for k in srv if any(w not in source for w in re.findall(r"\w{4,}", re.sub(r"\{\d+\}", " ", k)))]
        print(f"{p.stem} ({d.get('_name', '?')}): {sum(bool(texts.get(k)) for k in interface)} of {len(interface)} interface texts, {sum(map(bool, srv.values()))} server texts")
        for title, items in (("missing verdict word", [u for u in VERDICTS if not srv.get(u)]),
                             ("missing", [f"{k}   [{o}]" for k, o in interface.items() if not texts.get(k)]),
                             ("missing server text", [f"{k}   [{o}]" for k, o in unknown.items()] + [k for k, v in srv.items() if not v]),
                             ("placeholder that the source does not have", wrong), ("tags differ from the source", tags), ("no longer used", unused)):
            for x in items:
                print(f"  {title}: {x}")
            problems += len(items) if title != "no longer used" else 0
        if p.stem != "en":
            same = sum(v == english[part].get(k) and bool(re.search(r"[^\W\d_]{3}", v)) for part, x in (("texte", texts), ("server", srv)) for k, v in x.items())
            print(f"  still identical to English: {same} (fine for names like “Mana”)")
    print(f"{problems} problem(s)." if problems else "Everything is translated.")
    return 1 if problems else 0


def new(code: str, name: str) -> int:
    target = LANGUAGES / f"{code}.json"
    if not re.fullmatch(r"[a-z]{2,3}(-[A-Z]{2})?", code) or code == "de":
        sys.exit("Use a language code like “fr” or “pt-BR”.")
    if target.exists():
        sys.exit(f"{target} already exists.")
    english = json.loads((LANGUAGES / "en.json").read_text(encoding="utf-8"))
    d = {"_name": name, "_locale": code, "_ki_name": name, "texte": english["texte"], "server": english["server"]}
    target.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Created {target}: {len(d['texte']) + len(d['server'])} texts to translate (the right-hand side of each line).")
    print("Translate the seven verdict words first: " + ", ".join(english["server"][v] for v in VERDICTS))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    sys.exit(new(a[1], a[2] if len(a) > 2 else a[1]) if a[:1] == ["new"] and len(a) > 1 else check() if not a else __doc__)
