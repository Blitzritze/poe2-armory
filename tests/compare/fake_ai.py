"""A fake AI for the comparison: answers by fixed rules and writes down every request.

It plays three parts: an OpenAI-compatible server, Ollama, and the command line programs claude, codex, agy and vibe (programs()
creates small stand-ins that pass everything on to this server). No real AI is ever called.

Until December 2026 the questions of the app were German, also the names of the fields in the answers. Both kinds get the same answer.
"""
from __future__ import annotations

import json
import re
import stat
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

VERDICTS = ["Equip", "Anlegen", "Buy", "Kaufen", "Craft", "Craften", "Keep", "Aufheben", "Discard", "Weg"]
WAYSTONE_VERDICTS = ["Run", "Laufen", "Reroll", "Umrollen"]
MARKDOWN = """# Overview
Text with **bold**, *italic*, `code` and ~~old~~.

## Table
| Slot | Value |
|---|---|
| Ring | 12 |

1. First
2. Second

- Point
* Other point

---
```
pre
```
**Next steps:** nothing."""


def item_answers(prompt: str) -> str:
    """One verdict per item, in changing notations and languages, then a collecting line."""
    out, rest = [], []
    for n, (nr, name) in enumerate(re.findall(r"^## Item (\d+): (.+?)(?: \((?:Händlerware|Markt|vendor item|market).*)?$", prompt, re.M)):
        block = prompt.split(f"## Item {nr}: ", 1)[1].split("\n## Item ", 1)[0]
        words = WAYSTONE_VERDICTS if "Item Class: Waystones" in block else VERDICTS
        verdict = words[(sum(map(ord, name)) + n) % len(words)]
        form = sum(map(ord, name)) % 4
        if form == 0:
            out.append(f"### {name}\n**{verdict}**\n- Reason 12 → 15")
        elif form == 1:
            out.append(f"**{verdict}**: {name} (better than the rest)\n- Reason")
        elif form == 2:
            out.append(f"{name}: **{verdict}:** because")
        else:
            rest.append(name)
    if rest:
        out.append("**Weg:**\n" + "\n".join(f"- {n}: too weak" for n in rest))
    return "\n\n".join(out) or "**Keep**\n- nothing to say"


def answer(prompt: str, system: str) -> str:
    p = prompt
    german = "Antworte" in system or "Du liest" in system  # question of an older version
    if not german:
        return answer_english(p, system)
    if '"ist_charakterfenster"' in p:
        return json.dumps({"ist_charakterfenster": True, "level": 41, "ort": "Ziggurat Encampment", "akt": 3, "leben": 905, "es": 90, "mana": 370,
                           "spirit": 30, "str": 60, "dex": 43, "int": 57, "armour_pct": 9, "evasion_pct": 17, "block_pct": 1,
                           "resi": {"fire": 75, "cold": 75, "lightning": 75, "chaos": 3}, "resi_ungekappt": {"fire": 84, "cold": 81, "lightning": 86, "chaos": 3}})
    if '"ist_gem_liste"' in p:
        return "Here: " + json.dumps({"ist_gem_liste": True, "akt_im_bild": 3, "hinweise": "two acts visible", "skills": [
            {"skill": "Entangle", "supports": ["Zenith II", "Rapid Casting I", "Heft"]}, {"skill": "Contagion", "supports": []}]})
    if '"ist_ausruestung"' in p:
        return json.dumps({"ist_ausruestung": True, "akt_im_bild": None, "hinweise": "read from the image", "slots": [
            {"slot": "Waffe", "item": "Rare Staff", "werte": ["Spell Damage", "Cast Speed"]}, {"slot": "Gürtel", "item": "Headhunter", "werte": []},
            {"slot": "Ring", "item": "", "werte": ["Life"]}]})
    if '"build_name"' in p:
        return json.dumps({"build_name": "Thorn Druid", "abschnitt": "## Build: Thorn Druid\n- Entangle first\n- **Life** before damage", "relevante_waffen": ["Staves", "Foci", "Nothing"],
                           "schwerpunkte": ["zauber", "crit", "physisch", "feuer", "kaelte", "dot", "flueche", "unbekannt"],
                           "schluesselwoerter": ["Entangle", "Oracle"], "haendler_regex": "\"movement|life\"", "unsicher": ["Which belt?", "Flasks"]})
    if '{"punkte"' in p:
        return json.dumps({"punkte": [{"text": "Cap Chaos Resistance", "warum": "Maps hit hard.", "wichtig": True}, {"text": "Get a better amulet", "warum": "", "wichtig": False},
                                      {"text": "Finish the second trial", "warum": "Two points.", "wichtig": True}]})
    if "Erstelle einen Suchtext" in p:
        return json.dumps({"name": "Rings with Life", "string": '"Rings" "maximum Life"', "erklaerung": "Finds rings with Life."})
    if "Aktualisiere patch-stand.md" in p:
        head = re.search(r"beginnend mit '# (.+?)'", system)
        return f"# {head.group(1) if head else 'Patch-Stand'}\n\n**Stand: 1.0.2 Hotfix 1** Everything was checked.\n\n## Items & Crafting\n- ⚠ Runes changed (1.0.2)\n"
    if "Level 40, Leben 890" in p:
        return '{"leben": 890, "mana": 367, "es": 86, "spirit": 30, "feuer_ungekappt": 83, "chaos_ungekappt": -12}'
    if "Das Bild zeigt fünf beschriftete Zahlen" in p:
        return '{"leben": 1284, "mana": 517, "feuer": 68, "kaelte": 75, "blitz": 34}'
    if "gekappten Wert hat die Blitz-Resistenz" in p:
        return "44"
    if "Wie lautet das Kennwort" in p:
        return "Obsidian-47"
    if "## Item 1: Sturmkrone" in p and "## Item 6: Dornenkappe" in p:
        return "**Equip**: Sturmkrone\n\nTrübring: **Discard**\n\n### Wankgürtel\n**Aufheben**\n\n**Buy**: Marktstiefel\n\n**Weg:** Blassrobe (weak), Dornenkappe"
    if "Auftrag: Aufbewahrte Items prüfen" in p or "Auftrag: Gesamt-Check" in p:
        names = re.findall(r"^## (.+?) \(aufbewahrt seit", p, re.M)
        return "\n\n".join(f"### {n}\n**{['Craften', 'Equip', 'Weg', 'Keep'][i % 4]}**\n- 1 → 2" for i, n in enumerate(names)) + "\n\n**Weg:** nothing\n\n" + MARKDOWN
    if "## Item " in p:
        return item_answers(p)
    return MARKDOWN


def answer_english(p: str, system: str) -> str:
    """The same answers as in answer(), for the questions since December 2026."""
    if '"is_character_panel"' in p:
        return json.dumps({"is_character_panel": True, "level": 41, "place": "Ziggurat Encampment", "act": 3, "life": 905, "es": 90, "mana": 370,
                           "spirit": 30, "str": 60, "dex": 43, "int": 57, "armour_pct": 9, "evasion_pct": 17, "block_pct": 1,
                           "resi": {"fire": 75, "cold": 75, "lightning": 75, "chaos": 3}, "resi_uncapped": {"fire": 84, "cold": 81, "lightning": 86, "chaos": 3}})
    if '"is_gem_list"' in p:
        return "Here: " + json.dumps({"is_gem_list": True, "act_in_picture": 3, "notes": "two acts visible", "skills": [
            {"skill": "Entangle", "supports": ["Zenith II", "Rapid Casting I", "Heft"]}, {"skill": "Contagion", "supports": []}]})
    if '"is_gear"' in p:
        return json.dumps({"is_gear": True, "act_in_picture": None, "notes": "read from the image", "slots": [
            {"slot": "Waffe", "item": "Rare Staff", "values": ["Spell Damage", "Cast Speed"]}, {"slot": "Gürtel", "item": "Headhunter", "values": []},
            {"slot": "Ring", "item": "", "values": ["Life"]}]})
    if '"build_name"' in p:
        return json.dumps({"build_name": "Thorn Druid", "section": "## Build: Thorn Druid\n- Entangle first\n- **Life** before damage", "relevant_weapons": ["Staves", "Foci", "Nothing"],
                           "focus": ["spells", "crit", "physical", "fire", "cold", "dot", "curses", "unknown"],
                           "keywords": ["Entangle", "Oracle"], "vendor_regex": "\"movement|life\"", "unsure": ["Which belt?", "Flasks"]})
    if '{"points"' in p:
        return json.dumps({"points": [{"text": "Cap Chaos Resistance", "why": "Maps hit hard.", "important": True}, {"text": "Get a better amulet", "why": "", "important": False},
                                      {"text": "Finish the second trial", "why": "Two points.", "important": True}]})
    if "Create a search string" in p:
        return json.dumps({"name": "Rings with Life", "string": '"Rings" "maximum Life"', "explanation": "Finds rings with Life."})
    if "Update patch-status.md" in p:
        head = re.search(r"starting with '# (.+?)'", system)
        return f"# {head.group(1) if head else 'Patch status'}\n\n**Stand: 1.0.2 Hotfix 1** Everything was checked.\n\n## Items & Crafting\n- ⚠ Runes changed (1.0.2)\n"
    if "Level 40, Life 890" in p:
        return '{"life": 890, "mana": 367, "es": 86, "spirit": 30, "fire_uncapped": 83, "chaos_uncapped": -12}'
    if "The picture shows five labelled numbers" in p:
        return '{"life": 1284, "mana": 517, "fire": 68, "cold": 75, "lightning": 34}'
    if "capped value of the Lightning Resistance" in p:
        return "44"
    if "What is the password" in p:
        return "Obsidian-47"
    if "## Item 1: Storm Crown" in p and "## Item 6: Thorny Cap" in p:
        return "**Equip**: Storm Crown\n\nMurky Loop: **Discard**\n\n### Wobbling Belt\n**Aufheben**\n\n**Buy**: Market Boots\n\n**Weg:** Pallid Robe (weak), Thorny Cap"
    if "Task: check the kept items" in p or "Task: full check" in p:
        names = re.findall(r"^## (.+?) \(kept since", p, re.M)
        return "\n\n".join(f"### {n}\n**{['Craften', 'Equip', 'Weg', 'Keep'][i % 4]}**\n- 1 → 2" for i, n in enumerate(names)) + "\n\n**Weg:** nothing\n\n" + MARKDOWN
    if "## Item " in p:
        return item_answers(p)
    return MARKDOWN


class FakeAI:
    def __init__(self, port: int):
        self.requests: list[dict] = []
        ai, lock = self, threading.Lock()

        def note(kind: str, **what) -> None:
            with lock:
                ai.requests.append({"kind": kind, **what})

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def send(self, data, code: int = 200) -> None:
                body = data if isinstance(data, bytes) else json.dumps(data).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/v1/models":
                    return self.send({"data": [{"id": "fake-12b", "name": "Fake 12B", "context_length": 32000}, {"id": "models/fake-70b", "capabilities": {"vision": True}}]})
                if self.path == "/api/version":
                    return self.send({"version": "0.9.9"})
                if self.path == "/api/tags":
                    return self.send({"models": [{"name": "qwen3.5:4b", "size": 3.3e9, "details": {"parameter_size": "4.3B"}}]})
                self.send({"error": "not found"}, 404)

            def do_POST(self):
                d = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                if self.path == "/v1/chat/completions":
                    content = d["messages"][1]["content"]
                    text = content if isinstance(content, str) else content[0]["text"]
                    if isinstance(content, list):  # the image itself is compared by its size only
                        content[1]["image_url"]["url"] = f"{content[1]['image_url']['url'][:30]}… {len(content[1]['image_url']['url'])}"
                    note("openai", request=d)
                    if "seed" in d and d["model"] == "fake-70b":  # this model refuses an extra, the app has to repeat the request without it
                        return self.send({"error": {"message": "Unsupported parameter: seed"}}, 400)
                    return self.send({"choices": [{"message": {"content": "<think>hm</think>" + answer(text, d["messages"][0]["content"])}, "finish_reason": "stop"}],
                                      "usage": {"prompt_tokens": 1, "completion_tokens": 2}})
                if self.path == "/api/show":
                    return self.send({"capabilities": ["completion", "vision"], "model_info": {"x.context_length": 32768}, "details": {"parameter_size": "4.3B"}})
                if self.path == "/api/chat":
                    note("ollama", request={**d, "messages": [{**m, "images": [len(x) for x in m.get("images", [])]} for m in d["messages"]]})
                    return self.send({"message": {"content": answer(d["messages"][1]["content"], d["messages"][0]["content"])}, "total_duration": 5e9, "done_reason": "length",
                                      "prompt_eval_count": 10, "eval_count": 20})
                if self.path == "/api/pull":
                    return self.send(b'{"status": "pulling", "digest": "a", "total": 100, "completed": 50}\n{"status": "success"}\n')
                if self.path == "/program":
                    note(d["name"], arguments=d["arguments"], input=d["input"], files=d["files"])
                    text = d["input"] + "".join(d["files"].values())
                    return self.send(answer(text, " ".join(d["arguments"]) + text).encode())
                self.send({"error": "not found"}, 404)

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


PROGRAM = r'''#!{python}
import json, sys, urllib.request
from pathlib import Path
name, a = {name!r}, sys.argv[1:]
if name == "codex" and a[:2] == ["login", "status"]:
    sys.exit(print("Logged in using ChatGPT"))
if name == "codex" and a[:2] == ["debug", "models"]:
    sys.exit(print(json.dumps({{"models": [{{"slug": "gpt-fake", "display_name": "GPT Fake", "visibility": "list", "priority": 1, "input_modalities": ["text", "image"]}}]}})))
if name == "agy" and a[0] == "models":
    sys.exit(print("gemini-fake-high gemini-fake-orchestrator"))
if name == "agy" and a[:1] == ["login"]:
    sys.exit(0)
text = "" if name == "vibe" else sys.stdin.read()
files = {{x: Path(x).read_text(encoding="utf-8") for x in a if x.endswith((".md", ".json")) and Path(x).is_file()}}
d = json.dumps({{"name": name, "arguments": a, "input": text, "files": files}}).encode()
t = urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:{port}/program", data=d, headers={{"Content-Type": "application/json"}}), timeout=60).read().decode()
if name == "claude":
    print(json.dumps({{"result": t, "total_cost_usd": 0.0, "duration_ms": 21000}}))
elif name == "codex":
    print(json.dumps({{"type": "item.completed", "item": {{"type": "agent_message", "text": t}}}}))
    print(json.dumps({{"type": "turn.completed", "usage": {{"input_tokens": 1, "output_tokens": 2}}}}))
elif name == "agy":
    print(json.dumps({{"event": "result", "result": {{"status": "SUCCESS", "response": t}}}}))
else:
    print(t)
'''


def programs(folder: Path, port: int) -> None:
    """Stand-ins for the programs of the providers. The app finds them through the PATH."""
    folder.mkdir(parents=True, exist_ok=True)
    for file, name in (("claude", "claude"), ("codex.exe", "codex"), ("agy.exe", "agy"), ("vibe.exe", "vibe")):
        p = folder / file
        p.write_text(PROGRAM.format(python=sys.executable, name=name, port=port), encoding="utf-8")
        p.chmod(p.stat().st_mode | stat.S_IXUSR)
