"""KI über das Abo: Die App ruft das offizielle Programm des Anbieters auf, so wie bei Claude Code.

Bezahlt wird mit dem Konto, mit dem der Spieler dort angemeldet ist. Zugangsdaten sieht die App nie.
API-Schlüssel aus Umgebungsvariablen bekommen die Programme nicht zu sehen, sonst würden sie pro Anfrage abrechnen.
Die Programme laufen in einem leeren Ordner, ohne Befehle, Websuche oder Zugriff auf andere Dateien.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NEUES_FENSTER = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)

PROGRAMME = {
    "openai": {
        "programm": "Codex CLI", "firma": "OpenAI", "konto": "ChatGPT", "exe": "codex.exe", "anmelden": ["login"],
        "orte": [r"%LOCALAPPDATA%\Programs\OpenAI\Codex\bin\codex.exe", r"%APPDATA%\npm\node_modules\@openai\**\bin\codex.exe"],
        "befehl": "irm https://chatgpt.com/codex/install.ps1 | iex", "seite": "https://github.com/openai/codex",
        "plan": "Ab ChatGPT Plus. Nach dem Limit pausiert es, außer du hast Credits gekauft: Die verbraucht ChatGPT dann von selbst."},
    "gemini": {
        "programm": "Antigravity CLI", "firma": "Google", "konto": "Google", "exe": "agy.exe", "anmelden": ["login"],
        "orte": [r"%LOCALAPPDATA%\agy\bin\agy.exe"],
        "befehl": "irm https://antigravity.google/cli/install.ps1 | iex", "seite": "https://antigravity.google/docs/install",
        "plan": "Geht kostenlos mit Wochenlimit, mehr gibt es mit Google AI Pro oder Ultra. Gekauftes KI-Guthaben nutzt die App nie."},
    "mistral": {
        "programm": "Vibe CLI", "firma": "Mistral", "konto": "Mistral", "exe": "vibe.exe", "anmelden": ["--setup"],
        "orte": [r"%USERPROFILE%\.local\bin\vibe.exe"],
        "befehl": 'irm https://astral.sh/uv/install.ps1 | iex; $env:Path = "$env:USERPROFILE\\.local\\bin;$env:Path"; uv tool install --python 3.14 mistral-vibe',
        "seite": "https://docs.mistral.ai/vibe/code/cli",
        "plan": "Kostenlos begrenzt, mehr mit Pro. Lass Pay-as-you-go in deinem Mistral-Konto aus, sonst kostet es nach dem Limit."},
}
# Falls das Programm seine Liste nicht nennt: Modelle aus der Anleitung des Anbieters (Stand Dezember 2026)
MODELLE = {"openai": ["gpt-6.2-sol", "gpt-6.3-astra", "gpt-6-luna"], "gemini": ["gemini-4-neon-xhigh", "gemini-4-hydrogen-medium"],
           "mistral": ["mistral-large-4-0"]}
SCHLUESSEL_VARIABLEN = {"OPENAI_API_KEY", "OPENAI_BASE_URL", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN", "GEMINI_API_KEY", "GOOGLE_API_KEY",
                        "GOOGLE_GENAI_USE_VERTEXAI", "MISTRAL_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"}
_STATUS: dict[str, tuple[float, str | None]] = {}  # Anbieter -> (geprüft um, was fehlt)


class KiFehler(RuntimeError):
    """Verständliche Meldung für die Oberfläche."""


def umgebung() -> dict[str, str]:
    """Umgebung ohne API-Schlüssel: Mit einem Schlüssel rechnen die Programme pro Anfrage ab statt über das Abo."""
    return {k: v for k, v in os.environ.items() if k.upper() not in SCHLUESSEL_VARIABLEN}


# --- Installation und Anmeldung --------------------------------------------------------------------------------

def exe(a: str) -> str | None:
    p = PROGRAMME[a]
    for ort in p["orte"]:
        voll = os.path.expandvars(ort)
        if "**" in voll:
            wurzel, rest = voll.split("**", 1)
            treffer = sorted(Path(wurzel).glob("**" + rest.replace("\\", "/"))) if Path(wurzel).is_dir() else []
            if treffer:
                return str(treffer[0])
        elif Path(voll).is_file():
            return voll
    return shutil.which(p["exe"])  # nur echte .exe: Bei .cmd-Dateien deutet Windows Sonderzeichen im Text als Befehle


def _start(a: str) -> list[str]:
    e = exe(a)
    if not e:
        raise KiFehler(f"{PROGRAMME[a]['programm']} ist nicht installiert (Berater → KI).")
    return [e]


def installiert(a: str) -> bool:
    try:
        return bool(_start(a))
    except KiFehler:
        return False


def fehlt(a: str, frisch: bool = False) -> str | None:
    """None, wenn installiert und mit einem Abo-Konto angemeldet, sonst was noch fehlt."""
    p = PROGRAMME[a]
    if not installiert(a):
        return f"{p['programm']} ist nicht installiert."
    if a == "mistral":
        return None  # Vibe hat keine Abfrage dafür, eine fehlende Anmeldung zeigt die erste Anfrage
    alt = _STATUS.get(a)
    if alt and not frisch and time.monotonic() - alt[0] < (60 if alt[1] else 600):
        return alt[1]
    nicht = f"Bei {p['konto']} nicht angemeldet."
    try:
        r = subprocess.run([*_start(a), "login", "status" if a == "openai" else "--status"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=25, stdin=subprocess.DEVNULL, env=umgebung(), creationflags=NO_WINDOW)
        text = r.stdout + r.stderr
        if a == "gemini":
            was = None if r.returncode == 0 else nicht
        elif "Logged in using ChatGPT" in text:
            was = None
        elif re.search(r"api key", text, re.I):
            was = "Codex ist mit einem API-Schlüssel angemeldet, der pro Anfrage kostet. Bitte mit ChatGPT anmelden."
        else:
            was = nicht
    except (OSError, subprocess.TimeoutExpired):
        was = f"{p['programm']} antwortet nicht."
    _STATUS[a] = (time.monotonic(), was)
    return was


def anmelden(a: str) -> None:
    """Öffnet die Anmeldung des Anbieters in einem eigenen Fenster."""
    _STATUS.pop(a, None)
    subprocess.Popen([*_start(a), *PROGRAMME[a]["anmelden"]], env=umgebung(), cwd=str(Path.home()), creationflags=NEUES_FENSTER)


def installieren(a: str) -> None:
    """Startet den offiziellen Installationsbefehl sichtbar in einem eigenen Fenster, nur auf Klick."""
    _STATUS.pop(a, None)
    ps = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    subprocess.Popen([str(ps), "-NoProfile", "-ExecutionPolicy", "Bypass", "-NoExit", "-Command", PROGRAMME[a]["befehl"]],
                     cwd=str(Path.home()), creationflags=NEUES_FENSTER)


def uebersicht(a: str) -> dict:
    p = PROGRAMME[a]
    return {**{k: p[k] for k in ("programm", "firma", "konto", "befehl", "seite", "plan")}, "installiert": installiert(a), "fehlt": fehlt(a),
            "status_unbekannt": a == "mistral"}


def modelle(a: str) -> list[dict]:
    """Modelle laut Programm, sonst die aus der Anleitung: [{"id", "name", "bild", "info"}]."""
    out: list[dict] = []
    if a in ("openai", "gemini"):
        try:
            r = subprocess.run([*_start(a), *(["debug", "models"] if a == "openai" else ["models"])], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=45, stdin=subprocess.DEVNULL, env=umgebung(), creationflags=NO_WINDOW)
            if a == "openai":
                for m in sorted(json.loads(r.stdout)["models"], key=lambda m: m.get("priority") or 0):
                    if m.get("visibility") == "list":
                        arten = m.get("input_modalities")
                        out.append({"id": m["slug"], "name": m.get("display_name") or m["slug"], "bild": "image" in arten if arten else None, "info": ""})
            else:  # „Orchestrator“ startet weitere Agenten, das braucht hier niemand
                for i in dict.fromkeys(re.findall(r"\bgemini-[\w.\-]*\w", r.stdout)):
                    if "orchestrator" not in i:
                        out.append({"id": i, "name": i, "bild": None, "info": ""})
        except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError, AttributeError):
            out = []
    return out or [{"id": i, "name": i, "bild": True if a == "mistral" else None, "info": ""} for i in MODELLE[a]]


# --- Fragen ----------------------------------------------------------------------------------------------------

def _fehler(a: str, text: str) -> KiFehler:
    p = PROGRAMME[a]
    text = re.sub(r"(sk|key|AIza|eyJ)[-_\w.*]{12,}", "•••", re.sub(r"\s+", " ", text or "")).strip()[-400:]
    if re.search(r"usage limit|rate.?limit|quota|too many requests|\b429\b|out of credits", text, re.I):
        return KiFehler(f"Das Kontingent deines {p['konto']}-Kontos ist gerade aufgebraucht. Bitte später noch einmal. ({text})")
    if re.search(r"not (logged|signed) in|log ?in|sign ?in|unauthori[sz]ed|authenticat|\b401\b|api key", text, re.I):
        _STATUS.pop(a, None)
        return KiFehler(f"Bei {p['konto']} nicht angemeldet. Berater → KI → „Anmelden“. ({text})")
    if re.search(r"model", text, re.I) and re.search(r"not (found|supported|available|exist)|unknown|unsupported|does not exist|invalid", text, re.I):
        return KiFehler(f"{p['konto']} kennt dieses Modell nicht oder dein Abo enthält es nicht. ({text})")
    return KiFehler(f"{p['programm']} meldet einen Fehler: {text or 'keine Ausgabe'}")


def _zeilen(text: str) -> list[dict]:
    out = []
    for z in text.splitlines():
        try:
            j = json.loads(z)
        except ValueError:
            continue
        if isinstance(j, dict):
            out.append(j)
    return out


def _codex(m: str, prompt: str, system: str, bild: Path | None, arbeit: Path) -> tuple[list[str], str]:
    toml = lambda t: json.dumps(t, ensure_ascii=False)  # noqa: E731 - JSON-Text ist auch gültiges TOML
    cmd = [*_start("openai"), "exec", "--json", "--ephemeral", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules",
           "--sandbox", "read-only", "--cd", str(arbeit), "--model", m, "-c", 'model_reasoning_effort="high"', "-c", 'web_search="disabled"',
           "-c", "project_doc_max_bytes=0", "-c", "developer_instructions=" + toml(system)]
    for f in ("shell_tool", "apps", "plugins", "multi_agent", "image_generation"):  # nur antworten, nichts ausführen und keine verbundenen Konten lesen
        cmd += ["-c", f"features.{f}=false"]
    if bild:
        cmd += ["--image", str(bild)]
    return cmd + ["--color", "never", "-"], prompt  # „-“: Frage über die Eingabe, sie ist zu lang für eine Befehlszeile


def _codex_lesen(aus: str) -> tuple[str, str, list]:
    text, fehler, token = "", "", [None, None]
    for e in _zeilen(aus):
        art, item = e.get("type"), e.get("item") or {}
        if art == "item.completed" and item.get("type") == "agent_message":
            text = item.get("text") or text  # die letzte Nachricht ist die Antwort
        elif art == "turn.failed":
            text, fehler = "", (e.get("error") or {}).get("message") or "abgebrochen"
        elif art == "error":
            fehler = e.get("message") or fehler
        elif art == "turn.completed":
            u = e.get("usage") or {}
            token = [u.get("input_tokens"), u.get("output_tokens")]
    return text, fehler, token


def _agy(m: str, prompt: str, system: str, bild: Path | None, arbeit: Path, timeout: int) -> tuple[list[str], str]:
    regeln = arbeit.parent / "einstellungen.json"
    regeln.write_text(json.dumps({
        "useG1Credits": False, "modelProvider": "", "toolPermission": "request-review", "allowNonWorkspaceAccess": False,  # Abo statt Guthaben oder Schlüssel
        "permissions": {"deny": [f"{x}(*)" for x in ("command", "mcp", "read_url", "execute_url", "download_url", "write_file")]}}), encoding="utf-8")
    auftrag = f"# Regeln für deine Antwort\n{system}\nAntworte direkt mit dem fertigen Text.\n\n"
    if bild:
        auftrag += f"Sieh dir zuerst die Bilddatei {bild.name} im Arbeitsordner an.\n\n"
    cmd = [*_start("gemini"), "--input-format", "stream-json", "--output-format", "stream-json", "--disable-slash-commands",
           "--model", m, "--settings", str(regeln), "--print-timeout", f"{timeout}s"]
    return cmd, json.dumps({"event": "user", "message": {"content": auftrag + prompt}}) + "\n"


def _agy_lesen(aus: str) -> tuple[str, str, list]:
    r = next((e.get("result") or {} for e in reversed(_zeilen(aus)) if e.get("event") == "result"), {})
    u = r.get("usage") or {}
    gut = r.get("status") == "SUCCESS"
    return (r.get("response") or "") if gut else "", "" if gut else r.get("error") or r.get("status") or "", [u.get("input_tokens"), u.get("output_tokens")]


def _vibe(m: str, prompt: str, system: str, bild: Path | None, arbeit: Path, timeout: int) -> tuple[list[str], str]:
    frage, regeln = arbeit.parent / "frage.md", arbeit.parent / "regeln.md"
    frage.write_text((f"Sieh dir zuerst die Bilddatei {bild.name} im Arbeitsordner mit read_file an.\n\n" if bild else "") + prompt, encoding="utf-8")
    regeln.write_text(system, encoding="utf-8")
    return [*_start("mistral"), "--prompt-file", str(frage), "--system-prompt-file", str(regeln), "--model", m, "--thinking", "high",
            "--enabled-tools", "read_file", "--output", "text", "--max-turns", "4", "--time-limit", str(timeout)], ""


def fragen(a: str, m: str, prompt: str, system: str, bild: Path | None, timeout: int) -> dict:
    """Eine Frage über das Abo: {"antwort", "kosten", "dauer_ms", "token"}."""
    p = PROGRAMME[a]
    if was := fehlt(a):  # auch bei jeder Anfrage: nie mit einem API-Schlüssel
        raise KiFehler(f"{was} (Berater → KI)")
    if not m:
        raise KiFehler(f"Für {p['konto']} ist noch kein Modell gewählt (Berater → KI).")
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="armory-ki-", ignore_cleanup_errors=True) as tmp:
        arbeit = Path(tmp) / "arbeit"  # leerer Ordner: Mehr als das Bild bekommt das Programm nicht zu sehen
        arbeit.mkdir()
        if bild:
            bild = Path(shutil.copy2(bild, arbeit / ("bild" + bild.suffix.lower())))
        cmd, eingabe = (_codex(m, prompt, system, bild, arbeit) if a == "openai" else
                        _agy(m, prompt, system, bild, arbeit, timeout) if a == "gemini" else _vibe(m, prompt, system, bild, arbeit, timeout))
        try:
            r = subprocess.run(cmd, input=eingabe.encode("utf-8"), capture_output=True, timeout=timeout + 15,  # Bytes: Windows ändert sonst Zeilenumbrüche
                               cwd=str(arbeit), env=umgebung(), creationflags=NO_WINDOW)
        except subprocess.TimeoutExpired:
            raise KiFehler(f"{p['konto']} hat nach {timeout} s nicht geantwortet.") from None
        except OSError as e:
            raise KiFehler(f"{p['programm']} ließ sich nicht starten: {e}") from None
    aus, err = (x.decode("utf-8", "replace").replace("\r\n", "\n") for x in (r.stdout, r.stderr))
    text, fehler, token = (_codex_lesen(aus) if a == "openai" else _agy_lesen(aus) if a == "gemini" else
                           (aus if r.returncode == 0 else "", "", [None, None]))
    if not text.strip():
        raise _fehler(a, fehler or err or (aus if a == "mistral" else ""))
    return {"antwort": text.strip(), "kosten": None, "dauer_ms": round((time.monotonic() - start) * 1000), "token": token}
