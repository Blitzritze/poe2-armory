"""AI via the subscription: the app calls the official program of the provider, just like with Claude Code.

It is paid for with the account the player is signed in with there. The app never sees any credentials.
The programs do not get to see API keys from environment variables, otherwise they would charge per request.
They run in an empty folder, without commands, web search or access to other files.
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

import self_test
import trouble

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NEW_WINDOW = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)

PROGRAMS = {
    "claude": {  # ai.py asks it, here it is only installed and signed in
        "program": "Claude Code", "company": "Anthropic", "account": "Claude", "exe": "claude", "sign_in": ["auth", "login", "--claudeai"],
        "places": [r"%USERPROFILE%\.local\bin\claude.exe"],
        "command": "irm https://claude.ai/install.ps1 | iex", "page": "https://code.claude.com/docs/en/setup",
        "plan": "Needs Claude Pro or higher, the free plan is not enough."},
    "openai": {
        "program": "Codex CLI", "company": "OpenAI", "account": "ChatGPT", "exe": "codex.exe", "sign_in": ["login"],
        "places": [r"%LOCALAPPDATA%\Programs\OpenAI\Codex\bin\codex.exe", r"%APPDATA%\npm\node_modules\@openai\**\bin\codex.exe"],
        "command": "irm https://chatgpt.com/codex/install.ps1 | iex", "page": "https://github.com/openai/codex",
        "plan": "Needs ChatGPT Plus or higher. It pauses after the limit unless you have bought credits: ChatGPT then uses those automatically."},
    "gemini": {
        "program": "Antigravity CLI", "company": "Google", "account": "Google", "exe": "agy.exe", "sign_in": ["login"],
        "places": [r"%LOCALAPPDATA%\agy\bin\agy.exe"],
        "command": "irm https://antigravity.google/cli/install.ps1 | iex", "page": "https://antigravity.google/docs/install",
        "plan": "Free with a weekly limit, more with Google AI Pro or Ultra. The app never uses purchased AI credits."},
    "mistral": {
        "program": "Vibe CLI", "company": "Mistral", "account": "Mistral", "exe": "vibe.exe", "sign_in": ["--setup"],
        "places": [r"%USERPROFILE%\.local\bin\vibe.exe"],
        "command": 'irm https://astral.sh/uv/install.ps1 | iex; $env:Path = "$env:USERPROFILE\\.local\\bin;$env:Path"; uv tool install --python 3.14 mistral-vibe',
        "page": "https://docs.mistral.ai/vibe/code/cli",
        "plan": "Limited for free, more with Pro. Keep pay-as-you-go off in your Mistral account, otherwise it costs money after the limit."},
}
# In case the program does not list its models: the ones from the provider's manual (as of December 2026)
MODELS = {"claude": ["claude-opus-5-6", "claude-fable-5-2", "claude-sonnet-5-6", "claude-haiku-5-5", "claude-opus-5-5"],
          "openai": ["gpt-6.2-sol", "gpt-6.3-astra", "gpt-6-luna"], "gemini": ["gemini-4-neon-xhigh", "gemini-4-hydrogen-medium"],
          "mistral": ["mistral-large-4-0"]}
KEY_VARIABLES = {"OPENAI_API_KEY", "OPENAI_BASE_URL", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN", "GEMINI_API_KEY", "GOOGLE_API_KEY",
                 "GOOGLE_GENAI_USE_VERTEXAI", "MISTRAL_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "ANTHROPIC_AWS_API_KEY",
                 "ANTHROPIC_FOUNDRY_API_KEY", "AWS_BEARER_TOKEN_BEDROCK", "CLAUDE_CODE_USE_ANTHROPIC_AWS", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_FOUNDRY",
                 "CLAUDE_CODE_USE_VERTEX"}
_STATUS: dict[str, tuple[float, str | None]] = {}  # provider -> (checked at, what is missing)


class AiError(RuntimeError):
    """A message for the interface that is easy to understand."""


def environment() -> dict[str, str]:
    """Environment without API keys: with a key the programs charge per request instead of using the subscription."""
    return {k: v for k, v in os.environ.items() if k.upper() not in KEY_VARIABLES}


# --- Installation and sign-in ----------------------------------------------------------------------------------

def exe(a: str) -> str | None:
    p = PROGRAMS[a]
    if a == "claude" and (found := shutil.which("claude")):
        return found
    for place in p["places"]:
        full = os.path.expandvars(place)
        if "**" in full:
            root, rest = full.split("**", 1)
            hit = sorted(Path(root).glob("**" + rest.replace("\\", "/"))) if Path(root).is_dir() else []
            if hit:
                return str(hit[0])
        elif Path(full).is_file():
            return full
    return shutil.which(p["exe"])  # only real .exe files: with .cmd files Windows treats special characters in the text as commands


def _start(a: str) -> list[str]:
    e = exe(a)
    if not e:
        raise AiError(f"{PROGRAMS[a]['program']} is not installed (Settings → AI).")
    return [e]


def installed(a: str) -> bool:
    try:
        return bool(_start(a))
    except AiError:
        return False


def missing(a: str, fresh: bool = False) -> str | None:
    """None if installed and signed in with a subscription account, otherwise what is still missing."""
    p = PROGRAMS[a]
    if not installed(a):
        return f"{p['program']} is not installed."
    if a == "mistral":
        return None  # Vibe cannot be asked for this, the first request shows whether the sign-in is missing
    old = _STATUS.get(a)
    if old and not fresh and time.monotonic() - old[0] < (60 if old[1] else 600):
        return old[1]
    not_signed_in = f"Not signed in to {p['account']}."
    if a == "claude":
        account = _claude_account()
        _STATUS[a] = (time.monotonic(), not_signed_in if account == "none" else CLAUDE_COSTS if account == "costs" else None)
        return _STATUS[a][1]
    try:
        r = subprocess.run([*_start(a), "login", "status" if a == "openai" else "--status"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=25, stdin=subprocess.DEVNULL, env=environment(), creationflags=NO_WINDOW)
        text = r.stdout + r.stderr
        if a == "gemini":
            what = None if r.returncode == 0 else not_signed_in
        elif "Logged in using ChatGPT" in text:
            what = None
        elif re.search(r"api key", text, re.I):
            what = "Codex is signed in with an API key, which costs money per request. Please sign in with ChatGPT."
        else:
            what = not_signed_in
    except (OSError, subprocess.TimeoutExpired):
        what = f"{p['program']} is not responding."
    _STATUS[a] = (time.monotonic(), what)
    return what


CLAUDE_COSTS = "Claude Code is signed in with an API key or a cloud provider, which costs money per request. Please sign in with your Claude subscription."


def _claude_account() -> str:
    """“none”, “costs” (paid per request: an API key, also the one of a Console account, or another provider) or “fine”. Only a clear answer counts:
    older versions do not know the question, and the first request shows a missing sign-in as well.
    The answer also contains the account of the player. Nothing of it is kept."""
    try:
        r = subprocess.run([*_start("claude"), "auth", "status"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
                           stdin=subprocess.DEVNULL, env=environment(), creationflags=NO_WINDOW)
        d = json.loads(r.stdout)
        if d.get("loggedIn") is False:
            return "none"
        paid = d.get("apiProvider") not in (None, "firstParty") or str(d.get("authMethod") or "").startswith(("api_key", "third_party"))
        return "costs" if paid and not d.get("subscriptionType") else "fine"
    except (OSError, subprocess.TimeoutExpired, ValueError, AttributeError):
        return "fine"


def sign_in(a: str) -> None:
    """Opens the sign-in of the provider in its own window."""
    _STATUS.pop(a, None)
    subprocess.Popen([*_start(a), *PROGRAMS[a]["sign_in"]], env=environment(), cwd=str(Path.home()), creationflags=NEW_WINDOW)


def install(a: str) -> None:
    """Starts the official installation command visibly in its own window, only on a click."""
    _STATUS.pop(a, None)
    ps = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    subprocess.Popen([str(ps), "-NoProfile", "-ExecutionPolicy", "Bypass", "-NoExit", "-Command", PROGRAMS[a]["command"]],
                     cwd=str(Path.home()), creationflags=NEW_WINDOW)


def overview(a: str) -> dict:
    p = PROGRAMS[a]
    return {**{k: p[k] for k in ("program", "company", "account", "command", "page", "plan")}, "installed": installed(a), "missing": missing(a),
            "status_unknown": a == "mistral"}


def claude_name(m: str) -> str:
    """“claude-opus-5-6” → “Opus 5.6”"""
    x = re.search(r"claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?!\d)", m)
    return f"{x[1].capitalize()} {x[2]}{'.' + x[3] if x[3] else ''}" if x else m


def _listed(cmd: list[str], question: str | None = None, **more: str) -> str:
    asked = {"input": question} if question else {"stdin": subprocess.DEVNULL}
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45, cwd=str(Path.home()),
                          env={**environment(), **more}, creationflags=NO_WINDOW, **asked).stdout


def _claude_models() -> list[dict]:
    """Claude Code has no command for this. It lists its models when a program connects to it, as the Agent SDK does: no request to the AI, no
    costs. The answer also contains the account of the player. Nothing of it is kept."""
    out: dict[str, dict] = {}
    question = json.dumps({"type": "control_request", "request_id": "models", "request": {"subtype": "initialize"}}) + "\n"
    for line in _json_lines(_listed([*_start("claude"), "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
                                     "--no-session-persistence", "--tools", ""], question, CLAUDE_CODE_SAFE_MODE="1")):  # without the player's hooks and plugins
        if line.get("type") == "control_response":
            for m in line["response"]["response"]["models"]:
                i = re.sub(r"\[\w+\]$", "", m.get("resolvedModel") or m.get("value") or "")  # full names, because “opus” moves on to new versions
                if "claude-" in i:
                    out.setdefault(i, {"id": i, "name": claude_name(i), "image": True, "info": "", "older": bool(m.get("overflow"))})
    return list(out.values())


def _codex_models() -> list[dict]:
    out = []
    for m in sorted(json.loads(_listed([*_start("openai"), "debug", "models"]))["models"], key=lambda m: m.get("priority") or 0):
        if m.get("visibility") == "list":
            kinds = m.get("input_modalities")
            out.append({"id": m["slug"], "name": m.get("display_name") or m["slug"], "image": "image" in kinds if kinds else None, "info": ""})
    return out


def _agy_models() -> list[dict]:
    """Depending on the account there are models of other companies as well. “Orchestrator” starts further agents, nobody needs that here."""
    found = dict.fromkeys(re.findall(r"\b(?:gemini|claude|gpt)-[\w.\-]*\w", _listed([*_start("gemini"), "models"])))
    return [{"id": i, "name": i, "image": None, "info": ""} for i in found if "orchestrator" not in i]


def _vibe_models() -> list[dict]:
    """Vibe has no command for this either, but keeps the list for the account in a file. It is there after the first start."""
    home = Path(os.environ.get("VIBE_HOME") or Path.home() / ".vibe").expanduser()
    accounts = json.loads((home / "model_catalog_cache.json").read_text(encoding="utf-8")).values()
    newest = max(accounts, key=lambda x: x["stored_at_timestamp"])["payload"]["models"]
    return [{"id": m["id"], "name": m.get("label") or m["id"], "image": bool(m["capabilities"].get("vision")), "info": ""} for m in newest
            if m["capabilities"].get("function_calling") and not m.get("requires") and m.get("provider") in (None, "mistral")]  # the others Vibe does not run


def listed(a: str) -> list[dict]:
    """Models according to the program: [{"id", "name", "image", "info"}], with Claude also "older". [] if it does not say."""
    try:
        return {"claude": _claude_models, "openai": _codex_models, "gemini": _agy_models, "mistral": _vibe_models}[a]()
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError, AiError):
        return []


def manual(a: str) -> list[dict]:
    """The models from the manual, as long as the program does not say which there are."""
    return [{"id": i, "name": claude_name(i), "image": True if a in ("claude", "mistral") else None, "info": ""} for i in MODELS[a]]


# --- Asking ----------------------------------------------------------------------------------------------------

def _error(a: str, text: str) -> AiError:
    p = PROGRAMS[a]
    text = re.sub(r"(sk|key|AIza|eyJ)[-_\w.*]{12,}", "•••", text or "")
    end, text = re.sub(r"\s+", " ", text).strip()[-400:], re.sub(r"\s+", " ", self_test.end_of(text))
    if re.search(r"usage limit|rate.?limit|quota|too many requests|\b429\b|out of credits", end, re.I):
        return AiError(f"The quota of your {p['account']} account is used up right now. Please try again later. ({text})")
    if re.search(r"not (logged|signed) in|log ?in|sign ?in|unauthori[sz]ed|authenticat|\b401\b|api key", end, re.I):
        _STATUS.pop(a, None)
        return AiError(f"Not signed in to {p['account']}. Settings → AI → “Sign in”. ({text})")
    if re.search(r"model", end, re.I) and re.search(r"not (found|supported|available|exist)|unknown|unsupported|does not exist|invalid", end, re.I):
        return AiError(f"{p['account']} does not know this model or your subscription does not include it. ({text})")
    return AiError(f"{p['program']} reports an error: {text or 'no output'}")


def _json_lines(text: str) -> list[dict]:
    out = []
    for z in text.splitlines():
        try:
            j = json.loads(z)
        except ValueError:
            continue
        if isinstance(j, dict):
            out.append(j)
    return out


def _codex(m: str, prompt: str, system: str, image: Path | None, work: Path) -> tuple[list[str], str]:
    toml = lambda t: json.dumps(t, ensure_ascii=False)  # noqa: E731 - JSON text is also valid TOML
    cmd = [*_start("openai"), "exec", "--json", "--ephemeral", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules",
           "--sandbox", "read-only", "--cd", str(work), "--model", m, "-c", 'model_reasoning_effort="high"', "-c", 'web_search="disabled"',
           "-c", "project_doc_max_bytes=0", "-c", "developer_instructions=" + toml(system)]
    for f in ("shell_tool", "apps", "plugins", "multi_agent", "image_generation"):  # only answer, do not run anything and do not read any connected accounts
        cmd += ["-c", f"features.{f}=false"]
    if image:
        cmd += ["--image", str(image)]
    return cmd + ["--color", "never", "-"], prompt  # “-”: the question comes through the input, it is too long for a command line


def _read_codex(out: str) -> tuple[str, str, list]:
    text, errors, token = "", "", [None, None]
    for e in _json_lines(out):
        kind, item = e.get("type"), e.get("item") or {}
        if kind == "item.completed" and item.get("type") == "agent_message":
            text = item.get("text") or text  # the last message is the answer
        elif kind == "turn.failed":
            text, errors = "", (e.get("error") or {}).get("message") or "aborted"
        elif kind == "error":
            errors = e.get("message") or errors
        elif kind == "turn.completed":
            u = e.get("usage") or {}
            token = [u.get("input_tokens"), u.get("output_tokens")]
    return text, errors, token


def _agy(m: str, prompt: str, system: str, image: Path | None, work: Path, timeout: int) -> tuple[list[str], str]:
    rules = work.parent / "settings.json"
    rules.write_text(json.dumps({
        "useG1Credits": False, "modelProvider": "", "toolPermission": "request-review", "allowNonWorkspaceAccess": False,  # subscription instead of credits or a key
        "permissions": {"deny": [f"{x}(*)" for x in ("command", "mcp", "read_url", "execute_url", "download_url", "write_file")]}}), encoding="utf-8")
    instruction = f"# Rules for your answer\n{system}\nAnswer directly with the finished text.\n\n"
    if image:
        instruction += f"First look at the image file {image.name} in the working folder.\n\n"
    cmd = [*_start("gemini"), "--input-format", "stream-json", "--output-format", "stream-json", "--disable-slash-commands",
           "--model", m, "--settings", str(rules), "--print-timeout", f"{timeout}s"]
    return cmd, json.dumps({"event": "user", "message": {"content": instruction + prompt}}) + "\n"


def _read_agy(out: str) -> tuple[str, str, list]:
    r = next((e.get("result") or {} for e in reversed(_json_lines(out)) if e.get("event") == "result"), {})
    u = r.get("usage") or {}
    good = r.get("status") == "SUCCESS"
    return (r.get("response") or "") if good else "", "" if good else r.get("error") or r.get("status") or "", [u.get("input_tokens"), u.get("output_tokens")]


def _vibe(m: str, prompt: str, system: str, image: Path | None, work: Path, timeout: int) -> tuple[list[str], str]:
    question, rules = work.parent / "question.md", work.parent / "rules.md"
    question.write_text((f"First look at the image file {image.name} in the working folder with read_file.\n\n" if image else "") + prompt, encoding="utf-8")
    rules.write_text(system, encoding="utf-8")
    return [*_start("mistral"), "--prompt-file", str(question), "--system-prompt-file", str(rules), "--model", m, "--thinking", "high",
            "--enabled-tools", "read_file", "--output", "text", "--max-turns", "4", "--time-limit", str(timeout)], ""


def ask(a: str, m: str, prompt: str, system: str, image: Path | None, timeout: int) -> dict:
    """A question via the subscription: {"answer", "costs", "duration_ms", "token"}."""
    p = PROGRAMS[a]
    if what := missing(a):  # with every request as well: never with an API key
        raise AiError(f"{what} (Settings → AI)")
    if not m:
        raise AiError(f"No model chosen for {p['account']} yet (Settings → AI).")
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="armory-ai-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp) / "work"  # empty folder: the program gets to see nothing but the image
        work.mkdir()
        if image:
            image = Path(shutil.copy2(image, work / ("image" + image.suffix.lower())))
        cmd, stdin_text = (_codex(m, prompt, system, image, work) if a == "openai" else
                           _agy(m, prompt, system, image, work, timeout) if a == "gemini" else _vibe(m, prompt, system, image, work, timeout))
        try:
            r = subprocess.run(cmd, input=stdin_text.encode("utf-8"), capture_output=True, timeout=timeout + 15,  # bytes: otherwise Windows changes the line breaks
                               cwd=str(work), env=environment(), creationflags=NO_WINDOW)
        except subprocess.TimeoutExpired:
            raise AiError(f"{p['account']} did not answer within {timeout} s.") from None
        except OSError as e:
            raise AiError(f"{p['program']} could not be started: {trouble.text(e)}") from None
    out, err = (x.decode("utf-8", "replace").replace("\r\n", "\n") for x in (r.stdout, r.stderr))
    text, errors, token = (_read_codex(out) if a == "openai" else _read_agy(out) if a == "gemini" else
                           (out if r.returncode == 0 else "", "", [None, None]))
    if not text.strip():
        raise _error(a, errors or err or (out if a == "mistral" else ""))
    return {"answer": text.strip(), "costs": None, "duration_ms": round((time.monotonic() - start) * 1000), "token": token}
