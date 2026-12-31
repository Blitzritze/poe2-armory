"""Check the language files or start a new one. Needs Node.js (only for this tool, not for the app).

    python tools/languages.py                     check all languages: what is missing, what is no longer used
    python tools/languages.py new fr "Français"   new language: creates static/languages/fr.json, prefilled with the English texts

The English texts come from the code, de.json is complete and shows which texts of the server exist. Replace the English texts
on the right with your translation. Whatever is missing or still English shows up in English in the app. The new language appears in the app after a restart ("Design and language"). See docs/languages.md.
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
INTERFACE = ["static/index.html", "static/tracker.html", "static/card.html", "static/answer.html", "static/keys.js", "static/dialog.js", "static/fold.js", "static/build-file.js", "static/pob-code.js", "static/pob-calc.js", "static/pob-more.js", "static/wanted.js", "static/craft.js", "static/loot.js", "static/character.js", "static/app.js", "static/tree.js", "static/setup.js", "static/endgame.js",
             "static/campaign.js", "static/death.js", "static/search.js", "static/skills.js", "static/ai.js", "static/updates.js", "static/settings.js", "static/intro.js", "static/loading.js", "static/self-test.js", "static/theme.js", "static/overlay.js", "overlay/main.js"]
PYTHON = ["server.py", "deaths.py", "death_image.py", "poeitem.py", "pob_code.py", "pob_calc.py", "endgame.py", "campaign.py", "quests.py", "tree.py", "loading.py", "build_file.py", "tree_image.py", "gamedata.py", "game_language.py", "updates.py", "trouble.py", "images.py", "ai.py", "ai_accounts.py", "characters.py", "next_steps.py", "self_test.py", "search_builder.py", "item_card.py", "introduction.py"]
FIELDS = {"error", "tip", "why", "info", "note", "plan", "title", "reason", "problem", "addition", "affixes", "topic", "source"}  # dict keys whose values are displayed
LISTS = {"warn", "infos", "problems", "notes"}
CALLS = {"set_notification", "step", "point", "idea", "_fc_delta", "add_to_history", "ai_history", "word", "w", "ls", "report"}
CONSTANTS = {"SLOT_LABEL": None, "SHORTEN_ORDER": None, "DELTA_KEYS": 1, "WAYSTONE_RULES": 2, "FACTS": 0, "RECOMMENDED": 2, "MODEL_KINDS": None, "BAR": 1, "STEPS": None,
             "GOALS": 0, "CHECKLIST": None, "SEARCHES": 1, "QUESTION": None, "ANSWERS": 1, "KEPT": None, "BUILD": None, "WHOLE_ITEM": None, "CHANGED_GLOVES": None, "NOT_SAVED": None, "NO_MEMORY": None, "MISTAKE": None}  # column with the displayed text
# Built from parts in the code; the language file contains the finished versions
COMPOSED = {"{0}{1} equipped as {2}{3}{4}", "{0} kept (in the stash){1}", "Passive tree ({0}) {1}", "Waystone{0}: {1}", "{0} · {1} · Level {2}",
            "Ollama: {0}", "Profile: {0}{1}", "{0} per use", "{0} per second", "Block", "Inventory", "Notable", "Keystone", "fractured", "Unique", "saved: {0}{1}", "Check: {0}{1}", "Check kept items: {0}{1}"}
VERDICTS = ("Equip", "Buy", "Craft", "Keep", "Discard", "Run", "Reroll")  # the app reads these words from the AI's answers
CONTEXT = "\x04"  # separates the context in a server text, see translation.py. In the language files it is written as “|”
INTERNAL = re.compile(r"[a-z_]+|[\w.]+\.(?:net|tw|com)|GGG")  # identifiers and sources, nothing to translate
SKIP = {"ai_screenshot"}
SENTENCES = {"why_not", "no_page"}  # functions that return a text for the player, as all of trouble.py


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
            elif isinstance(n, ast.BoolOp):
                for x in n.values:
                    add(x)
            elif (t := pattern(n)) and re.search(r"[^\W\d_]{2}", t) and not INTERNAL.fullmatch(t) and t.strip() not in COMPOSED:
                out.setdefault(t.strip().replace(CONTEXT, "|"), f"{file}:{n.lineno}")  # noqa: B023 - only called in this turn of the loop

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
                                                         isinstance(target, ast.Subscript) and pattern(target.slice) == "notes"):
                    for a in n.args[2:] if name == "step" else n.args[:1] if name == "idea" else n.args:  # id and weight of a step, items of an idea are no texts
                        add(a)
            elif isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name) and n.target.id in LISTS:
                add(n.value)
            elif isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id in CONSTANTS:
                column = CONSTANTS[n.targets[0].id]
                for x in [n.value] if column is None else [row.elts[column] for row in n.value.elts]:
                    add(x)
            elif isinstance(n, ast.Return) and n.value and (file == "trouble.py" or fn in SENTENCES):  # noqa: B023 - only called in this turn of the loop
                add(n.value)
            elif isinstance(n, ast.Dict):
                for k, v in zip(n.keys, n.values):
                    if isinstance(k, ast.Constant) and k.value in FIELDS | LISTS:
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
    german = json.loads((LANGUAGES / "de.json").read_text(encoding="utf-8"))
    problems = 0
    for p in sorted(LANGUAGES.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        texts, srv = d.get("texts", {}), d.get("server", {})
        unknown = {t: server[t] for t in node("server", APP.as_posix(), p.as_posix(), stdin=json.dumps(list(server)))}
        game = {part: d.get("_same_as_game", {}).get(part, {}) for part in ("texts", "server")}  # for players whose game is in this language too
        unknown_words = [k for part, known in (("texts", texts), ("server", srv)) for k in game[part] if k not in known]
        wrong = [k for x in (texts, srv, *game.values()) for k, v in x.items() if set(re.findall(r"\{(\d+)", v)) - set(re.findall(r"\{(\d+)", k))]
        tags = [k for k, v in texts.items() if v and sorted(re.findall(r"</?\w+>", k)) != sorted(re.findall(r"</?\w+>", v))]
        unused = [k for k in texts if k not in interface] + [k for k in srv if k not in COMPOSED and any(w not in source for w in re.findall(r"\w{4,}", re.sub(r"\{\d+\}", " ", k).split("|")[0]))]
        print(f"{p.stem} ({d.get('_name', '?')}): {sum(bool(texts.get(k)) for k in interface)} of {len(interface)} interface texts, {sum(map(bool, srv.values()))} server texts")
        fields = [f for f, kind in (("_name", str), ("_locale", str), ("_ai_name", str), ("_reviewed", bool)) if not isinstance(d.get(f), kind)]
        for title, items in (("missing at the top of the file", fields), ("missing verdict word", [u for u in VERDICTS if not srv.get(u)]),
                             ("missing", [f"{k}   [{o}]" for k, o in interface.items() if not texts.get(k)]),
                             ("missing server text", [f"{k}   [{o}]" for k, o in unknown.items()] + [k for k in german["server"] if not srv.get(k) and k not in unknown]),
                             ("placeholder that the source does not have", wrong), ("only under _same_as_game", unknown_words), ("tags differ from the source", tags), ("no longer used", unused)):
            for x in items:
                print(f"  {title}: {x}")
            problems += len(items) if title != "no longer used" else 0
        if p.stem != "de":
            same = sum(v.replace("=}", "}") == k.split("|")[0] and bool(re.search(r"[^\W\d_]{3}", v)) for x in (texts, srv) for k, v in x.items())
            print(f"  still identical to English: {same} (fine for names like “Mana”)")
    print(f"{problems} problem(s)." if problems else "Everything is translated.")
    return 1 if problems else 0


def new(code: str, name: str) -> int:
    target = LANGUAGES / f"{code}.json"
    if not re.fullmatch(r"[a-z]{2,3}(-[A-Z]{2})?", code) or code == "en":
        sys.exit("Use a language code like “fr” or “pt-BR”. English is in the code itself.")
    if target.exists():
        sys.exit(f"{target} already exists.")
    german = json.loads((LANGUAGES / "de.json").read_text(encoding="utf-8"))

    def english(key: str, translation: str) -> str:
        text = key.split("|")[0]
        for n in re.findall(r"\{(\d+)=\}", translation):  # text by the player
            text = text.replace(f"{{{n}}}", f"{{{n}=}}")
        return text
    d = {"_name": name, "_locale": code, "_ai_name": name, "_reviewed": False, "texts": {k: k.split("|")[0] for k in node("texts", APP.as_posix(), *INTERFACE)},
         "server": {k: english(k, v) for k, v in german["server"].items()}}
    target.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Created {target}: {len(d['texts']) + len(d['server'])} texts to translate (the right-hand side of each line).")
    print("Translate the seven verdict words first: " + ", ".join(VERDICTS))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    sys.exit(new(a[1], a[2] if len(a) > 2 else a[1]) if a[:1] == ["new"] and len(a) > 1 else check() if not a else __doc__)
