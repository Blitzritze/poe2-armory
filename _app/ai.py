"""Connection to the AI: one call for all providers.

Four ways: Claude Code (default), ChatGPT, Gemini and Mistral via the subscription with their own programs (ai_accounts.py),
OpenAI-compatible services (OpenRouter, your own server such as LM Studio or llama.cpp) and Ollama directly (local). Ollama does not
use the OpenAI interface on purpose: only its own one allows setting the context length. Otherwise Ollama works with 4096 tokens on
small graphics cards and silently cuts off the beginning of the request.

API keys are stored outside the app folder, encrypted with the Windows account (DPAPI). They never show up in an
answer, an error message or a log line.
"""
from __future__ import annotations

import atexit
import base64
import collections
import contextlib
import ctypes
import ctypes.wintypes as wt
import functools
import http.client
import ipaddress
import itertools
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import ai_accounts
import translation
import trouble
from ai_accounts import AiError

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
UA = "PoE2-Armory-local/1.0"
KEY_FILE = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "PoE2-Armory" / "keys.json"
try:  # name until December 2026
    if not KEY_FILE.exists():
        KEY_FILE.with_name("schluessel.json").rename(KEY_FILE)
except OSError:
    pass

# The app decides on model and thoroughness, not the setting of Claude Code: otherwise it would suddenly check
# differently after a change of the model there. Full model names, because short names (“opus”) move on to new versions.
MODEL_KINDS = {"Fable": "{0} (most capable)", "Opus": "{0} (thorough)", "Sonnet": "{0} (faster)", "Haiku": "{0} (fastest)"}
CLAUDE_DEFAULT, CLAUDE_EFFORT = "claude-opus-5-6", "xhigh"
TESTED_LANGUAGES = {"de", "en"}  # for the answers. The questions are English in every language
TEST_VERSION = "2"  # raise this when the tasks of the suitability test change: old results do not count any more
TESTED = {("claude", "claude-opus-5-5"), ("claude", "claude-opus-5-6")}  # the interface shows everything else as experimental

# extras: settings that not every model knows. If the service refuses one, the app leaves it out and remembers that.
PROVIDERS = {
    "claude": {"name": "Claude (Claude Code)", "kind": "claude", "note": "Uses your Claude Code sign-in, no key needed."},
    "openai": {"name": "ChatGPT (subscription)", "kind": "subscription"},
    "gemini": {"name": "Google Gemini (subscription)", "kind": "subscription"},
    "mistral": {"name": "Mistral (subscription)", "kind": "subscription"},
    "openrouter": {"name": "OpenRouter (many models)", "kind": "openai", "url": "https://openrouter.ai/api/v1",
                   "page": "https://openrouter.ai/settings/keys", "length": "max_tokens", "extras": {"temperature": 0, "seed": 1}},
    "ollama": {"name": "Ollama (local)", "kind": "ollama", "note": "Free AI on your own PC."},
    "own": {"name": "Own server (e.g. LM Studio)", "kind": "openai", "url": "http://127.0.0.1:1234/v1", "length": "max_tokens",
                "extras": {"temperature": 0, "seed": 1}, "key_optional": True,
                "note": "Any server with an OpenAI-compatible interface: LM Studio, llama.cpp, vLLM …"},
}
CONTEXT_STEPS = (16384, 24576, 32768, 65536)
CONTEXT_DEFAULT = 16384     # local models: a compromise between room and graphics memory
ANSWER_TOKENS = 3000         # room for the answer of local models
CHARS_PER_TOKEN = 2.7       # a careful estimate for German with English item texts
MIN_PARAMETER, MIN_VRAM = 16, 16  # billions of parameters and GB of graphics memory: below this the app gives an explicit warning
RECOMMENDED = [  # Ollama models that also read images, with the download size according to the Ollama library
    ("qwen3.5:9b", "6.6 GB", "the better one in our test, but its reasons are sometimes wrong"),
    ("qwen3.5:4b", "3.3 GB", "faster, but its verdicts are often wrong")]
NOT_A_TEXT_MODEL = re.compile(r"embed|tts|whisper|audio|realtime|transcri|moderation|dall-e|image|imagen|veo|lyria|sora|video|ocr|"
                              r"babbage|davinci|instruct|computer-use|robotics|live|aqa", re.I)

settings_file = lambda: Path("armory-settings.json")  # noqa: E731 - set by server.py
words_of_game = lambda system, prompt: system  # noqa: E731 - set by server.py: the words of a game that is not in English, those of this question
_LOCK = threading.RLock()
_UNKNOWN: dict[tuple, set] = {}   # (provider, model) -> extras that the service refused
_OLLAMA_INFO: dict[str, dict] = {}
_OWN_CONTEXT: dict[tuple[str, str], int | None] = {}  # {(address, model): what your own server says it takes}
_OLLAMA_PROCESS: subprocess.Popen | None = None
PROGRESS: dict = {}                     # progress of download and suitability test for the interface


# --- Settings -----------------------------------------------------------------------------------------

def _read() -> dict:
    try:
        d = json.loads(translation.read_text(settings_file()))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return d if isinstance(d, dict) else {}


def _write(d: dict) -> None:
    translation.save(settings_file(), json.dumps(d, ensure_ascii=False, indent=2) + "\n")


def save_settings(**kw) -> None:
    with _LOCK:
        d = _read()
        d["ai"] = {**(d.get("ai") or {}), **kw}
        _write(d)


def _ai_settings() -> dict:
    return _read().get("ai") or {}


def declined() -> bool:
    """The player wants to use the app without an AI. Forgotten as soon as there is one."""
    return bool(_ai_settings().get("declined")) and not_ready() is not None


def off() -> bool:
    """No AI is set up, so the interface does not show what needs one. An AI that was ready before and is not at the moment (signed out, for
    example) does not count: its buttons stay and say what is missing."""
    if not_ready() is None:
        if not _ai_settings().get("set_up"):
            with contextlib.suppress(OSError):  # on a full disk it is remembered the next time
                save_settings(set_up=True)
        return False
    return not _ai_settings().get("set_up")


def provider() -> str:
    a = _ai_settings().get("provider")
    return a if a in PROVIDERS else "claude"


def model(a: str | None = None) -> str:
    a = a or provider()
    m = (_ai_settings().get("models") or {}).get(a) or (_read().get("model") if a == "claude" else "") or ""
    if a == "claude":
        return m if "claude-" in m else CLAUDE_DEFAULT  # short names are from before December 2026
    return m or (ai_accounts.MODELS[a][0] if a == "mistral" else "")  # the one that is built into Vibe


def set_model(a: str, m: str) -> None:
    if a not in PROVIDERS:
        raise AiError("Unknown provider.")
    if a == "claude" and "claude-" not in (m or ""):
        raise AiError("Unknown model.")
    if not re.fullmatch(r"[\w./:@\-+~ ]{1,160}", m or ""):
        raise AiError("The model name contains invalid characters.")
    with _LOCK:
        save_settings(models={**(_ai_settings().get("models") or {}), a: m.strip()})


def address(a: str) -> str:
    return ((_ai_settings().get("own_url") if a == "own" else None) or PROVIDERS[a].get("url") or "").rstrip("/")


def set_address(url: str) -> None:
    t = urllib.parse.urlsplit((url or "").strip().rstrip("/"))
    if t.scheme not in ("http", "https") or not t.hostname or t.username or t.password:
        raise AiError("The address must start with http:// or https://, e.g. http://127.0.0.1:1234/v1.")
    save_settings(own_url=urllib.parse.urlunsplit((t.scheme, t.netloc, t.path, "", "")))
    keep_models("own", None)


def is_local(a: str) -> bool:
    if a == "ollama":
        return not model(a).endswith("cloud")  # Ollama passes “…-cloud” on to other servers
    if a != "own":
        return False
    host = urllib.parse.urlsplit(address(a)).hostname or ""
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return host == "localhost" or host.endswith(".local")


@functools.cache
def graphics_card() -> dict | None:
    """Graphics card with the most memory according to Windows: {"name", "gb"}. Works with every manufacturer."""
    best = None
    try:
        import winreg
        path = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        for n in range(16):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, f"{path}\\{n:04d}") as h:
                    value = winreg.QueryValueEx(h, "HardwareInformation.qwMemorySize")[0]
                    name = str(winreg.QueryValueEx(h, "DriverDesc")[0])
            except OSError:
                continue
            gb = round((int.from_bytes(value, "little") if isinstance(value, bytes) else int(value)) / 2 ** 30)
            if gb and (not best or gb > best["gb"]):
                best = {"name": name, "gb": gb}
    except ImportError:
        pass
    return best


def _sizes(text: str) -> str:
    """With the decimal sign of the language, as the page writes its numbers: “6.6 GB”, in German “6,6 GB”."""
    return text.replace(".", ",") if translation.code() in ("de", "es", "fr", "pt", "ru", "tr") else text


def parameters(m: str) -> float | None:
    """Size of a model in billions of parameters, from its name (“qwen3.5:4b”) or from Ollama."""
    t = re.search(r"(?<![a-z0-9.])e?(\d+(?:\.\d+)?)b(?![a-z0-9])", m.lower())
    return float(t.group(1)) if t else (_OLLAMA_INFO.get(m) or {}).get("size")


def local_note(a: str) -> dict | None:
    """Why no good results can be expected from this local AI. None for services on the internet."""
    if not is_local(a):
        return None
    m, reasons = model(a), []
    p = parameters(m) if m else None
    if p is not None and p < MIN_PARAMETER:
        number = _sizes(f"{p:g}")
        reasons.append(f"{m} is too small at {number}B.")
    host = urllib.parse.urlsplit(ollama_url() if a == "ollama" else address(a)).hostname
    g = graphics_card() if host in ("127.0.0.1", "localhost", "::1") else None
    if g and g["gb"] < MIN_VRAM:
        reasons.append(f"Your graphics card ({g['name']}) has {g['gb']} GB of memory, {MIN_PARAMETER}B next to the game needs about {MIN_VRAM} GB.")
    return {"min": MIN_PARAMETER, "vram": MIN_VRAM, "reasons": reasons}


def context_length() -> int:
    k = _ai_settings().get("context")
    return k if k in CONTEXT_STEPS else CONTEXT_DEFAULT


def know_context() -> None:
    """Asks how much the chosen model of this PC or of your own server can take. Before every question: a server can load it anew with another length."""
    a = provider()
    m = model(a)
    if not m or a not in ("ollama", "own"):
        return
    try:
        if a == "ollama":
            ollama_info(m)
        else:
            _OWN_CONTEXT[address(a), m] = _own_context(address(a), m)
    except (OSError, ValueError, http.client.HTTPException, AiError):
        pass  # nobody knows it then, and if it cannot be reached the question itself says so


def _own_context(at: str, m: str) -> int | None:
    """No standard says it: LM Studio does it on a page of its own, others in the list of models, llama.cpp in its settings."""
    base, key = at.removesuffix("/v1"), api_key("own")

    def page(url: str) -> dict:
        try:
            return _json(url, key=key, timeout=3)
        except (urllib.error.HTTPError, json.JSONDecodeError):
            return {}
    number = lambda *n: next((x for x in n if isinstance(x, int) and x > 0), None)  # noqa: E731
    for url in (base + "/api/v0/models", at + "/models"):
        x = next((x for x in _dicts(page(url).get("data")) if x.get("id") == m), {})
        if n := number(*(x.get(k) for k in ("loaded_context_length", "max_context_length", "context_length", "max_model_len"))):
            return n
    return number(_dict(page(base + "/props").get("default_generation_settings")).get("n_ctx"))


def model_context() -> int | None:
    """How much the chosen model can take, as far as know_context() has learned it."""
    a = provider()
    m = model(a)
    n = (_OLLAMA_INFO.get(m) or {}).get("context") if a == "ollama" else _OWN_CONTEXT.get((address(a), m)) if a == "own" else None
    return n if isinstance(n, int) and n > 0 else None


def room() -> int:
    """Tokens for a question and its answer: the length chosen in the settings, or less if the model cannot take that much."""
    return min(context_length(), model_context() or context_length())


def answer_tokens() -> int:
    """For the answer of a local model. In a very small one the question needs the most of it."""
    return min(ANSWER_TOKENS, room() // 3)


def limit_chars() -> int | None:
    """Maximum length of a request. None = no need to shorten it (large services)."""
    if provider() in ("ollama", "own"):
        return int((room() - answer_tokens()) * CHARS_PER_TOKEN)
    return None


# --- Keys (Windows data protection API) ---------------------------------------------------------------------

class _Blob(ctypes.Structure):
    _fields_ = [("n", wt.DWORD), ("p", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    if os.name != "nt":
        raise AiError("Keys can only be stored securely on Windows.")
    c, k = ctypes.WinDLL("crypt32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    k.LocalFree.argtypes = [ctypes.c_void_p]
    buffer = ctypes.create_string_buffer(data, len(data))
    source, out = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), _Blob()
    f = c.CryptProtectData if protect else c.CryptUnprotectData
    if not f(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(out)):  # 1 = do not show a prompt
        raise AiError("The saved key cannot be read with this Windows account. Please enter it again.")
    try:
        return ctypes.string_at(out.p, out.n)
    finally:
        k.LocalFree(ctypes.cast(out.p, ctypes.c_void_p))


def _key_file() -> dict:
    try:
        d = json.loads(translation.read_text(KEY_FILE))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    if "eigener" in d:  # name until December 2026
        d.setdefault("own", d.pop("eigener"))
    return d


def api_key(a: str) -> str:
    v = _key_file().get(a)
    return _dpapi(base64.b64decode(v), False).decode("utf-8") if v else ""


def set_api_key(a: str, value: str) -> None:
    if a not in PROVIDERS or PROVIDERS[a]["kind"] != "openai":
        raise AiError("This provider does not need a key.")
    value = (value or "").strip()
    if value and not re.fullmatch(r"[\x21-\x7e]{8,400}", value):
        raise AiError("That does not look like an API key.")
    with _LOCK:
        d = _key_file()
        if value:
            d[a] = base64.b64encode(_dpapi(value.encode("utf-8"), True)).decode("ascii")
        else:
            d.pop(a, None)
        KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        translation.save(KEY_FILE, json.dumps(d))
    keep_models(a, None)


# --- Network -------------------------------------------------------------------------------------------------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Do not follow redirects: otherwise the key would go to another address as well."""

    def redirect_request(self, *a, **k):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _dict(x) -> dict:
    """Part of an answer that should be an object. Services can send anything there."""
    return x if isinstance(x, dict) else {}


def _dicts(x) -> list[dict]:
    return [z for z in x if isinstance(z, dict)] if isinstance(x, list) else []


def _json(url: str, data: dict | None = None, key: str = "", timeout: float = 30) -> dict:
    header = {"User-Agent": UA, "Accept": "application/json"}
    if key:
        header["Authorization"] = "Bearer " + key
    raw = None
    if data is not None:
        raw, header["Content-Type"] = json.dumps(data).encode("utf-8"), "application/json"
    with _OPENER.open(urllib.request.Request(url, data=raw, headers=header), timeout=timeout) as r:
        try:
            j = json.loads(r.read())
        except (http.client.HTTPException, ValueError):  # the connection broke off in the middle, or it is no text at all
            j = None
    if not isinstance(j, dict):
        raise json.JSONDecodeError("", "", 0)  # every caller has its own words for it
    return j


_UNEXPECTED = (ArithmeticError, AttributeError, LookupError, TypeError, ValueError)  # what happens in the code when an answer is not as its description says


def _not_understood(a: str, e: Exception) -> AiError:
    """Services can send anything anywhere. The player gets a message, the line of Python only goes into the log."""
    translation.problem(e, f"Answer of {a}")
    return AiError(f"{PROVIDERS[a]['name']} did not send a valid answer.")


def _error_text(e: urllib.error.HTTPError, key: str = "") -> str:
    """Message of the service, without the key."""
    try:
        t = e.read(20_000).decode("utf-8", "replace")
    except (OSError, http.client.HTTPException):
        t = ""
    try:
        j = json.loads(t)
        j = j[0] if isinstance(j, list) and j else j
        f = j.get("error") or j.get("detail") or j.get("message") or ""
        f = f.get("message", f) or "" if isinstance(f, dict) else f
        t = f if isinstance(f, str) else json.dumps(f)
    except (json.JSONDecodeError, AttributeError):
        t = re.sub(r"<[^>]+>", " ", t)
    if key:
        t = t.replace(key, "•••")
    return re.sub(r"(sk|key|AIza)[-_\w*]{12,}", "•••", re.sub(r"\s+", " ", t)).strip()[:300]


def _explain(a: str, code: int, text: str) -> str:
    name = PROVIDERS[a]["name"]
    if code in (401, 403) or (code in (400, 404) and re.search(r"api key|credential|requested entity was not found", text, re.I)):
        return f"{name} rejects the API key or it has no permission. ({text or code})"
    if code == 404:
        return f"{name} does not know this model. Please choose another one in the AI settings. ({text or code})"
    if code == 402 or re.search(r"quota|billing|credit|insufficient", text, re.I):
        return f"No credit or quota left at {name}. ({text or code})"
    if code == 429:
        return f"{name} is throttling (too many requests). Please try again in a minute. ({text or code})"
    if code == 413 or re.search(r"context.{0,20}(length|window)|too (long|large)|maximum.{0,20}tokens", text, re.I):
        return f"The request is too long for this model. ({text or code})"
    if code >= 500:
        return f"{name} is having an outage right now. ({text or code})"
    if text:
        return f"{name} reports error {code}: {text}"
    if code == 408:
        return f"{name} did not answer in time."
    if code == 400:
        return f"{name} does not understand the request and gives no reason. ({code})"
    return f"{name} reports error {code} and gives no reason."


def _not_reachable(a: str, e: Exception) -> AiError:
    if isinstance(getattr(e, "reason", e), TimeoutError):
        return AiError(f"{PROVIDERS[a]['name']} did not answer in time.")
    if a == "ollama":
        return AiError("Ollama is not running. Click “Start Ollama” in the AI settings.")
    return AiError(f"{PROVIDERS[a]['name']} is not reachable" + (f" ({address(a)}). Is the server running?" if a == "own" else ". Is there an internet connection?"))


# --- Asking ------------------------------------------------------------------------------------------------------

def _without_reasoning(t) -> str:
    """Some open models write their reasoning into the answer."""
    return re.sub(r"^.*?</think>", "", re.sub(r"<think>.*?</think>", "", t if isinstance(t, str) else "", flags=re.S), flags=re.S).strip()


def claude_exe() -> str:
    return shutil.which("claude") or str(Path.home() / ".local" / "bin" / "claude.exe")


def _claude(prompt: str, system: str, image: Path | None, timeout: int, folder: Path, json_answer: bool) -> dict:
    m = model("claude")
    if image:
        prompt = f"Read the image file {image.relative_to(folder).as_posix()} with the Read tool.\n{prompt}"
    cmd = [claude_exe(), "-p", "--output-format", "json", "--no-session-persistence", "--model", m, "--effort", CLAUDE_EFFORT,
           "--tools", "Read" if image else ""]
    if cmd[0].lower().endswith((".cmd", ".bat")):  # installed with npm: Windows cuts the arguments of such a file at the first line break
        prompt = f"{system}\n\n{prompt}"
    else:
        cmd += ["--append-system-prompt", system]
    try:
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, cwd=str(folder), env=ai_accounts.environment(), creationflags=NO_WINDOW)
    except FileNotFoundError as e:
        raise AiError("Claude Code is not installed on this PC. You can choose another provider in the settings under “AI”.") from e
    except subprocess.TimeoutExpired as e:
        raise AiError(f"Claude did not answer within {timeout} s.") from e
    try:
        j = json.loads(r.stdout)
    except json.JSONDecodeError as e:
        raise AiError((r.stderr.strip() or r.stdout.strip() or "no output")[:600]) from e
    if isinstance(j, list):  # with “verbose” switched on in Claude Code it prints every step, and the result is the last one
        j = next((x for x in reversed(j) if isinstance(x, dict) and x.get("type") == "result"), None)
    j = j if isinstance(j, dict) else {}
    if j.get("is_error"):
        text = str(j.get("result") or j.get("subtype") or "Error")
        if "issue with the selected model" in text:
            raise AiError(f"Claude does not know this model or your subscription does not include it. ({m})")
        raise AiError(text)
    if not isinstance(j.get("result"), str) or not j["result"].strip():
        raise AiError("Claude sent an empty answer.")
    return {"answer": j["result"], "costs": j.get("total_cost_usd"), "duration_ms": j.get("duration_ms")}


def _image_b64(image: Path) -> tuple[str, str]:
    raw = image.read_bytes()
    return base64.b64encode(raw).decode("ascii"), "image/jpeg" if raw[:2] == b"\xff\xd8" else "image/webp" if raw[8:12] == b"WEBP" else "image/png"


def _openai(a: str, prompt: str, system: str, image: Path | None, timeout: int, json_answer: bool) -> dict:
    on, m, key = PROVIDERS[a], model(a), api_key(a)
    if not m:
        raise AiError(f"No model chosen for {on['name']} yet (Settings → AI).")
    if not key and not on.get("key_optional"):
        raise AiError(f"The API key for {on['name']} is missing (Settings → AI).")
    content: object = prompt
    if image:
        data, type_ = _image_b64(image)
        content = [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": f"data:{type_};base64,{data}"}}]
    body = {"model": m, "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}]}
    extras = {on["length"]: answer_tokens() if a == "own" else 16000, **on["extras"]}
    if json_answer:
        extras["response_format"] = {"type": "json_object"}
    left_out = _UNKNOWN.setdefault((a, m), set())
    start, attempts = time.monotonic(), 0
    while True:
        try:
            j = _json(address(a) + "/chat/completions", {**body, **{k: v for k, v in extras.items() if k not in left_out}}, key, timeout)
            break
        except urllib.error.HTTPError as e:
            text = _error_text(e, key)
            foreign = next((k for k in extras if k not in left_out and (k in text or k.replace("_", " ") in text.lower())), None)
            if e.code in (400, 422) and foreign:  # this model does not know the extra: once more without it
                left_out.add(foreign)
                continue
            attempts += 1
            if e.code in (429, 500, 502, 503, 529) and attempts <= 2 and not re.search(r"quota|billing|credit", text, re.I):
                wait = e.headers.get("Retry-After", "")
                time.sleep(min(float(wait) if re.fullmatch(r"\d+(\.\d+)?", wait) else 4.0 * attempts, 20))
                continue
            raise AiError(_explain(a, e.code, text)) from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            raise _not_reachable(a, e) from None
        except json.JSONDecodeError:
            raise AiError(f"{on['name']} did not send a valid answer.") from None
    w = (_dicts(j.get("choices")) or [{}])[0]
    if w.get("error") or j.get("error"):
        f = w.get("error") or j["error"]
        raise AiError(f"{on['name']}: {str(f.get('message') if isinstance(f, dict) else f)[:300]}")
    t = _dict(w.get("message")).get("content")
    if isinstance(t, list):  # some services separate reasoning and text
        t = "".join(x["text"] for x in _dicts(t) if x.get("type") == "text" and isinstance(x.get("text"), str))
    t = _without_reasoning(t)
    if w.get("finish_reason") == "content_filter":
        raise AiError(f"{on['name']} blocked the answer with its content filter.")
    if not t:
        raise AiError(f"{on['name']} sent an empty answer" + (" (its reasoning used up all the space)." if w.get("finish_reason") == "length" else "."))
    u = _dict(j.get("usage"))
    return {"answer": t + (f"\n\n_({translation.word('Answer was cut off at the length limit.')})_" if w.get("finish_reason") == "length" else ""),
            "costs": u.get("cost"), "duration_ms": round((time.monotonic() - start) * 1000),
            "token": [u.get("prompt_tokens"), u.get("completion_tokens")]}


def ollama_url() -> str:
    h = (os.environ.get("OLLAMA_HOST") or "").strip()
    if not h:
        return "http://127.0.0.1:11434"
    h = h if "//" in h else "http://" + h
    t = urllib.parse.urlsplit(h)
    host = "127.0.0.1" if t.hostname in ("0.0.0.0", None) else t.hostname
    return f"{t.scheme}://{host}:{t.port or 11434}"


def ollama_info(m: str) -> dict:
    """Capabilities (vision, thinking) and maximum context length of a model."""
    if m not in _OLLAMA_INFO:
        j = _json(ollama_url() + "/api/show", {"model": m}, timeout=15)
        lang = next((v for k, v in _dict(j.get("model_info")).items() if k.endswith(".context_length")), None)
        g = re.fullmatch(r"([\d.]+)([MBT])", str(_dict(j.get("details")).get("parameter_size") or ""))
        _OLLAMA_INFO[m] = {"capabilities": j.get("capabilities") or [], "context": lang,
                           "size": float(g.group(1)) * {"M": .001, "B": 1, "T": 1000}[g.group(2)] if g else None}
    return _OLLAMA_INFO[m]


def _ollama(prompt: str, system: str, image: Path | None, timeout: int, json_answer: bool) -> dict:
    m = model("ollama")
    if not m:
        raise AiError("No model chosen for Ollama yet (Settings → AI).")
    try:
        info = ollama_info(m)
        if image and "vision" not in info["capabilities"]:
            raise AiError(f"{m} cannot read images. Please choose a model with image recognition, e.g. {RECOMMENDED[0][0]}.")
        ctx = room()
        question = {"role": "user", "content": prompt}
        if image:
            question["images"] = [_image_b64(image)[0]]
        body = {"model": m, "messages": [{"role": "system", "content": system}, question], "stream": False, "keep_alive": "60s",
                "options": {"num_ctx": ctx, "num_predict": answer_tokens(), "temperature": 0, "seed": 1}}
        if "thinking" in info["capabilities"]:
            body["think"] = False  # measured: takes 30 times as long, and then there is mostly not enough room left for the answer
        if json_answer:
            body["format"] = "json"
        j = _json(ollama_url() + "/api/chat", body, timeout=max(timeout, 900))
    except urllib.error.HTTPError as e:
        text = _error_text(e)
        raise AiError(f"Ollama does not know “{m}”. Please download it in the AI settings." if e.code == 404 else f"Ollama: {text}" if text else _explain("ollama", e.code, "")) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise _not_reachable("ollama", e) from None
    except json.JSONDecodeError:
        raise AiError("Ollama did not send a valid answer.") from None
    if (j.get("prompt_eval_count") or 0) >= ctx - 1:
        raise AiError(f"The request does not fit into the context length ({ctx} tokens), the result would be unreliable.")
    t = _without_reasoning(_dict(j.get("message")).get("content"))
    if not t:
        raise AiError(f"{m} sent an empty answer.")
    return {"answer": t + (f"\n\n_({translation.word('Answer was cut off at the length limit.')})_" if j.get("done_reason") == "length" else ""),
            "costs": None, "duration_ms": round((j.get("total_duration") or 0) / 1e6),
            "token": [j.get("prompt_eval_count"), j.get("eval_count")]}


def display_name(a: str | None = None) -> str:
    a = a or provider()
    m = model(a)
    return ai_accounts.claude_name(m) if a == "claude" else m or PROVIDERS[a]["name"]


def ask(prompt: str, system: str, folder: Path, image: Path | None = None, timeout: int = 300, json_answer: bool = False) -> dict:
    """A question to the selected provider: {"answer", "costs", "duration_ms", "model", "provider"}."""
    prompt, system = translation.for_answer(prompt, system)  # adds the language of the answer
    system = words_of_game(system, prompt)
    a = provider()
    kind, limit = PROVIDERS[a]["kind"], limit_chars()
    if limit and len(prompt) + len(system) > limit + answer_tokens() / 2 * CHARS_PER_TOKEN:
        if room() < context_length():
            raise AiError(f"“{model()}” only takes {room()} tokens at once, and even the shortened question needs more. Choose a model with more context in the settings under “AI”, or give it more in the program it runs in.")
        raise AiError(f"The request is too long for the chosen context length ({context_length()} tokens). You can increase it in the settings under “AI”.")
    try:
        r = (_claude(prompt, system, image, timeout, folder, json_answer) if kind == "claude" else
             ai_accounts.ask(a, model(a), prompt, system, image, max(timeout, 600)) if kind == "subscription" else
             _ollama(prompt, system, image, timeout, json_answer) if kind == "ollama" else
             _openai(a, prompt, system, image, max(timeout, 900) if is_local(a) else timeout, json_answer))
    except _UNEXPECTED as e:
        raise _not_understood(a, e) from None
    return {**r, "model": display_name(a), "provider": a}


# --- Models and status for the interface -----------------------------------------------------------------------------

MODELS_RENEWED_S = 24 * 3600
_LISTS, _SIGNING_IN = threading.Lock(), {}  # {provider: when the player has opened the window for it}


def _lists() -> dict:
    """The last list of models of each provider: {"claude": {"time": seconds, "models": [...]}}. On this PC only, as the accounts and keys are."""
    try:
        return {a: x for a, x in _dict(json.loads(translation.read_text(KEY_FILE.with_name("ai-models.json")))).items() if isinstance(x, dict) and isinstance(x.get("time"), (int, float)) and _dicts(x.get("models"))}
    except (OSError, ValueError):
        return {}


def keep_models(a: str, found: list[dict] | None) -> None:
    """None: forget them, they belong to another account, key or address."""
    with _LISTS, contextlib.suppress(OSError):  # without the file they are asked for again
        lists = _lists()
        if found:
            lists[a] = {"time": 0 if time.time() - _SIGNING_IN.get(a, 0) < 900 else time.time(), "models": found}  # perhaps still the account from before
        elif a not in lists:
            return
        else:
            lists.pop(a)
        KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        translation.save(KEY_FILE.with_name("ai-models.json"), json.dumps(lists, ensure_ascii=False))


def known_models(a: str) -> tuple[list[dict], bool]:
    """The last list, without asking the provider, and whether it is time for a new one. That is once a day: programs of the subscriptions take seconds to answer.
    Ollama runs on this PC, and the player can load and delete models without the app."""
    x = _lists().get(a)
    if not x or not all(isinstance(m.get("id"), str) and isinstance(m.get("name"), str) for m in x["models"]):
        return [], True
    return _shown(a, x["models"]), a == "ollama" or not 0 <= time.time() - x["time"] < MODELS_RENEWED_S


def _shown(a: str, found: list[dict]) -> list[dict]:
    if a != "claude":
        return found
    return [{**m, "name": m["name"] if m.get("older") else MODEL_KINDS.get(m["name"].split()[0], "{0}").format(m["name"]), "tested": (a, m["id"]) in TESTED} for m in found]


def models(a: str) -> list[dict]:
    """Available text models, asked for now: [{"id", "name", "image": True/False/None, "info"}]."""
    on = PROVIDERS.get(a)
    if not on:
        raise AiError("Unknown provider.")
    program = on["kind"] in ("claude", "subscription")
    try:
        found = ai_accounts.listed(a) if program else _models(a, on)
    except _UNEXPECTED as e:
        raise _not_understood(a, e) from None
    if found or not program:
        keep_models(a, found)
    elif old := _lists().get(a):
        keep_models(a, old["models"])  # a program that does not answer is not asked again with every page either
    return _shown(a, found) or (known_models(a)[0] or _shown(a, ai_accounts.manual(a)) if program else [])


def _models(a: str, on: dict) -> list[dict]:
    key = api_key(a) if on["kind"] == "openai" else ""
    try:
        if a == "ollama":
            out = []
            for x in [m for m in _dicts(_json(ollama_url() + "/api/tags", timeout=10).get("models")) if m.get("name")][:40]:
                capable = ollama_info(x["name"])["capabilities"]
                if "completion" in capable or not capable:
                    out.append({"id": x["name"], "name": x["name"], "image": "vision" in capable,
                                "info": _sizes(f"{_dict(x.get('details')).get('parameter_size', '')} · {(x.get('size') or 0) / 1e9:.1f} GB")})
            return out
        if not key and not on.get("key_optional") and a != "openrouter":
            raise AiError(f"The API key for {on['name']} is missing.")
        j = _json(address(a) + "/models", key=key, timeout=25)
    except urllib.error.HTTPError as e:
        raise AiError(_explain(a, e.code, _error_text(e, key))) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise _not_reachable(a, e) from None
    except json.JSONDecodeError:
        raise AiError(f"{on['name']} did not send a model list.") from None
    out = []
    for x in _dicts(j.get("data")):
        i = str(x.get("id") or "").removeprefix("models/")
        capable, architecture = x.get("capabilities") or {}, x.get("architecture") or {}
        if not i or (isinstance(capable, dict) and capable.get("completion_chat") is False):
            continue
        if architecture:
            if "text" not in (architecture.get("output_modalities") or ["text"]):
                continue
        elif a != "own" and NOT_A_TEXT_MODEL.search(i):
            continue
        image = "image" in architecture["input_modalities"] if architecture.get("input_modalities") else capable.get("vision") if isinstance(capable, dict) else None
        info = []
        length = x.get("context_length") or x.get("max_context_length")
        if length:
            info.append(f"{round(length / 1000)}k context")
        try:
            p = x.get("pricing") or {}
            if p.get("prompt") is not None:
                info.append("free" if float(p["prompt"]) == 0 == float(p.get("completion") or 0)
                            else f"${float(p['prompt']) * 1e6:.2f} / ${float(p.get('completion') or 0) * 1e6:.2f} per million tokens")
        except (TypeError, ValueError):
            pass
        out.append({"id": i, "name": x.get("name") or i, "image": image, "info": " · ".join(info)})
    return sorted({m["id"]: m for m in out}.values(), key=lambda m: m["id"].lower())


def not_ready(a: str | None = None) -> str | None:
    """None if the provider looks ready, otherwise what is still missing."""
    a = a or provider()
    if a == "claude":
        return ai_accounts.missing(a)
    if PROVIDERS[a]["kind"] == "subscription" and (what := ai_accounts.missing(a)):
        return what
    if PROVIDERS[a]["kind"] == "openai" and not PROVIDERS[a].get("key_optional") and a not in _key_file():
        return "API key missing."
    return None if model(a) else "No model chosen yet."


def ollama_status() -> dict:
    exe = shutil.which("ollama") or str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe")
    try:
        v = _json(ollama_url() + "/api/version", timeout=1.5).get("version")
    except (OSError, ValueError):
        v = None
    return {"installed": Path(exe).is_file(), "running": bool(v), "version": v, "recommended": [{"id": m, "size": _sizes(size), "info": info} for m, size, info in RECOMMENDED]}


def start_ollama() -> dict:
    """Starts Ollama invisibly. Started by the app means: it also ends with the app."""
    global _OLLAMA_PROCESS
    if ollama_status()["running"]:
        return ollama_status()
    exe = shutil.which("ollama") or str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe")
    if not Path(exe).is_file():
        raise AiError("Ollama is not installed. It is available for free at ollama.com.")
    _OLLAMA_PROCESS = subprocess.Popen([exe, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    end = time.monotonic() + 20
    while time.monotonic() < end:
        if ollama_status()["running"]:
            return ollama_status()
        if _OLLAMA_PROCESS.poll() is not None:
            break
        time.sleep(.3)
    raise AiError("Ollama could not be started.")


@atexit.register
def stop_ollama() -> None:
    if _OLLAMA_PROCESS and _OLLAMA_PROCESS.poll() is None:
        _OLLAMA_PROCESS.terminate()


def pull_ollama(m: str) -> None:
    """Downloads a model (runs in the background, progress in PROGRESS)."""
    if not re.fullmatch(r"[\w./:\-]{2,120}", m or ""):
        raise AiError("Invalid model name.")
    if PROGRESS.get("running"):
        raise AiError("A download or test is already running.")
    if not ollama_status()["running"]:
        start_ollama()
    PROGRESS.clear()
    PROGRESS.update(running=True, kind="download", text=f"{m} is being prepared", percent=0)

    def run() -> None:
        try:
            req = urllib.request.Request(ollama_url() + "/api/pull", data=json.dumps({"model": m}).encode(), headers={"Content-Type": "application/json", "User-Agent": UA})
            parts, x = {}, {}
            try:
                with _OPENER.open(req, timeout=600) as r:
                    for line in r:
                        x = _dict(json.loads(line))
                        if x.get("error"):
                            raise AiError(str(x["error"])[:300])
                        if x.get("total"):
                            parts[x.get("digest")] = (x.get("completed") or 0, x["total"])
                            finished, whole = (sum(t[i] for t in parts.values()) for i in (0, 1))
                            sizes = _sizes(f"{finished / 1e9:.1f} of {whole / 1e9:.1f} GB")
                            PROGRESS.update(text=f"{m}: {sizes}", percent=round(100 * finished / whole))
            except urllib.error.HTTPError as e:
                raise AiError(f"Ollama: {text}" if (text := _error_text(e)) else _explain("ollama", e.code, "")) from None
            except (http.client.HTTPException, ConnectionError, ValueError):
                x = {}
            except _UNEXPECTED as e:
                raise _not_understood("ollama", e) from None
            except OSError as e:
                raise _not_reachable("ollama", e) from None
            if x.get("status") != "success":  # the last line of a complete download. Between two lines a connection breaks off without an error
                raise AiError("Ollama: the connection broke off")
            _OLLAMA_INFO.pop(m, None)
            set_model("ollama", m)
            PROGRESS.update(running=False, text=f"{m} is ready.", percent=100)
        except Exception as e:  # noqa: BLE001 - the message goes to the interface
            PROGRESS.update(running=False, error=f"Download failed: {trouble.text(e)}"[:300])
    threading.Thread(target=run, daemon=True).start()


def tested() -> bool:
    return (provider(), model()) in TESTED


def language_tested() -> bool:
    return translation.answer_code() in TESTED_LANGUAGES


def overview() -> dict:
    """Everything for the settings. Keys only as “set”, never the value."""
    k, keys = _ai_settings(), _key_file()
    return {"provider": provider(), "model": model(), "name": display_name(), "missing": not_ready(), "local": is_local(provider()),
            "local_note": local_note(provider()), "tested": tested(), "language_tested": language_tested(), "answers_english": translation.answers_english(), "context": context_length(), "context_steps": CONTEXT_STEPS, "room": room(),
            "list": [{"id": i, "name": x["name"], "kind": x["kind"], "local": is_local(i), "local_note": local_note(i), "model": model(i), "note": x.get("note", ""),
                       "page": x.get("page"), "key": i in keys, "needs_key": x["kind"] == "openai" and not x.get("key_optional"),
                       "url": address(i) if i == "own" else None, "subscription": ai_accounts.overview(i) if i in ai_accounts.PROGRAMS else None, "missing": not_ready(i)} for i, x in PROVIDERS.items()],
            "tests": {x.split("|")[0]: v for x, v in (k.get("tests") or {}).items() if x.split("|")[1:] == [TEST_VERSION, translation.answer_code()]}, "progress": dict(PROGRESS)}


# --- Suitability test --------------------------------------------------------------------------------------------------
# Fixed tasks with a known solution: this way every model can be measured in the same way instead of being trusted.

def allowed_verdicts(block: str) -> tuple[str, ...]:
    """Which verdicts are possible for this item at all. The app knows, a small model mixes them up."""
    if "Item Class: Waystones" in block:
        return "Run", "Reroll", "Discard"
    if re.search(r"\((?:vendor item|market)\b", block.split("\n", 1)[0]):
        return "Buy", "Discard"
    variants = re.split(r"^(?:Instead of|As a pair with) ", block, flags=re.M)[1:]
    trap = bool(variants) and all(re.search(r"^  WARNING: ", v, re.M) for v in variants)
    return (() if trap else ("Equip",)) + ("Craft", "Keep", "Discard")


def single(block: str) -> str:
    """Instruction for models that get every item separately, together with the item."""
    e = allowed_verdicts(block)
    t = ("Exactly one item follows. Answer only about this one and leave out the collecting line. Start with the verdict in bold. "
         "For this item only these are possible: " + ", ".join(f"**{u}**" for u in e) + ". Decide like this:\n")
    if "Run" not in e:
        t += "- If it costs Life or resistances according to the comparison and the gain is not a priority of the build: **Discard**.\n"
    if "Buy" in e:
        t += "- If it is better than the equipped item in the priorities of the build according to the comparison: **Buy**, otherwise **Discard**.\n"
    if "Keep" in e:
        t += "- **Keep** only if you can name a concrete later use from the comparison.\n"
    if "Equip" in e and "WARNING: " in block:
        t += "- Do not equip the variant with a WARNING.\n"
    return t + "Only name numbers and items that are given above.\n\n" + block


_WORDS = translation.verdict_group(waystones=True)  # also Run and Reroll
_VERDICT = re.compile(rf"\*\*\s*({_WORDS})[^*\n]*\*\*", re.I)
_verdict = translation.canonical  # the word that was read, no matter in which language → English verdict
_TEST_ITEMS = """## Item 1: Storm Crown
Comparison by the app:
Category: gear
Instead of Helmet (Old Cap):
  Life (incl. 2× Str): 300 -> 372 (+72)
  Fire Resistance in Act 4: 55 -> 75 (uncapped 55 -> 81)
  Cold Resistance in Act 4: 61 -> 75 (uncapped 61 -> 78)

## Item 2: Murky Loop
Comparison by the app:
Category: gear
Instead of Ring 1 (Shining Band):
  Life (incl. 2× Str): 300 -> 241 (-59)
  Fire Resistance in Act 4: 55 -> 31 (uncapped 55 -> 31)
  Lightning Resistance in Act 4: 75 -> 44 (uncapped 75 -> 44)

## Item 3: Wobbling Belt
Comparison by the app:
Category: gear
Instead of Belt (Firm Strap):
  Life (incl. 2× Str): 300 -> 304 (+4)
  Cold Resistance in Act 4: 61 -> 40 (uncapped 61 -> 40)
  WARNING: Str trap: Weapon (Test Rod) needs 60, you would only have 38 left.

## Item 4: Market Boots (vendor item)
Comparison by the app:
Category: gear
Instead of Boots (Holey Shoes):
  Life (incl. 2× Str): 300 -> 351 (+51)
  Movement Speed: 10 -> 25 (+15%)
  Fire Resistance in Act 4: 55 -> 72 (uncapped 55 -> 72)

## Item 5: Pallid Robe
Comparison by the app:
Category: gear
Instead of Body Armour (Grim Shirt):
  Life (incl. 2× Str): 300 -> 208 (-92)
  Energy Shield: 86 -> 113 (+27)
  Fire Resistance in Act 4: 55 -> 43 (uncapped 55 -> 43)
  Lightning Resistance in Act 4: 75 -> 55 (uncapped 75 -> 55)
Mod tiers (data of the app; T1 = best, T5/9 = tier 5 of 9, maximum = no better tier possible at item level 35):
  P 7 to 10 Physical Thorns damage: T6/8, possible up to T5
  S +17% to Lightning Resistance: T6/8, maximum
  Open: 0 prefix, 0 suffix

## Item 6: Thorny Cap
Comparison by the app:
Category: gear
Instead of Helmet (Old Cap):
  Life (incl. 2× Str): 300 -> 288 (-12)
  Mana: 65 -> 128 (+63)
  Cold Resistance in Act 4: 61 -> 44 (uncapped 61 -> 44)
  Other values (sum of all equipped items; whether they matter depends on the build):
    Gain x Life per enemy killed: 0 -> 18"""


# Pallid Robe and Thorny Cap have small advantages, but cost Life and resistances and have no foreseeable use.
_SOLUTION = {"Storm Crown": ("Equip",), "Murky Loop": ("Discard",), "Wobbling Belt": ("Discard", "Keep"), "Market Boots": ("Buy",),
             "Pallid Robe": ("Discard",), "Thorny Cap": ("Discard",)}


def _test_context(fill: int) -> str:
    """Artificial game status as long as real requests. The password is right at the beginning."""
    header = ("# Knowledge about the build and rules\nPassword of this save: Obsidian-47.\nBuild: test druid, spells. Priority: first Life and "
              "resistances up to 75%, then damage. All attributes must suffice for the equipped items.\n\n"
              "# Character (calculated by the app)\nName: Candidate (Druid), level 40, currently in Act 3\n"
              "Resistances in Act 4: Fire 55, Cold 61, Lightning 75, Chaos 0\nLife: 300\n\n# History\n")
    lines, n = [], 0
    while len(header) + n < fill:
        z = f"- Entry {len(lines) + 1}: explored area {1 + len(lines) % 9}, found {17 + len(lines) * 7 % 90} gold, no change to the gear."
        lines.append(z)
        n += len(z) + 1
    return header + "\n".join(lines)


def _short_name(n: str) -> str | None:
    """“Cerulean Sombre Gloves of Triumph” → “Cerulean Sombre Gloves”: this is how the AI likes to shorten magic items."""
    k = re.sub(r" of (?:the )?[\w' -]+$", "", n)
    return k if k != n and " " in k else None


def name_rx(name: str, others: list[str] | tuple = ()) -> str:
    """Regex for the name of an item, also shortened as long as it is unambiguous among the checked items."""
    k, before, behind = _short_name(name), "", ""
    for m in others:
        if m != name and name in m:  # “Cerulean Topaz Ring” and “Topaz Ring of the Fox” are other ones than “Topaz Ring”
            i = m.index(name)
            before, behind = (before + f"(?<!{re.escape(m[:i])})", behind) if i else (before, behind + f"(?!{re.escape(m[len(name):])})")
    if not k or any(m != name and (_short_name(m) or m) == k for m in others):
        out = before + re.escape(name) + behind
    else:
        out = rf"{before}(?:{re.escape(name)}|{re.escape(k)}\b(?! of\b))"
    return re.sub("['’]", "['’]", out)  # many AI programs write “Thief’s Torment”


# “**Keep → Equip**”: the verdict has changed. But “**Buy → Craft**” is a way, and so is “**Keep → Equip** at level 45”
_CHANGED = re.compile(rf"(\*\*\s*)({_WORDS})[\s*]*(?:→|⇒|➜|➔|➡️?|[-=]>)[\s*]*(?=(?:{_WORDS})\s*\*\*(?!\s*\w))", re.I)


# “**Equip:** No, Doom Hold has more Life”, then “**Keep:** Yes, …”
_NO = re.compile(r"[\s*]*[:：–—-][\s*]*(?:no|nein|non|não|нет|hayır|いいえ|아니[요오]|不|否|ไม่)[\s*]*(?:[^\w\s.]|\.(?!\s*\d)|$)", re.I)


def names_out(t: str, rxs: list[str]) -> str:
    """“**Buy**（Storm Crown）” → “**Buy** Storm Crown”: brackets with nothing but names say whom the verdict is about, they are no reason."""
    while (short := re.sub(r"([(（][^()（）]*)[(（](?!Tier \d+\))[^()（）]*[)）]", r"\1", t)) != t:  # “（Murky Loop（weak）、Old Rag）”
        t = short
    return re.sub(rf"[(（]((?:[\s*,，、；;&/+]|\b(?:and|und|sowie)\b|[と和與와과]|{'|'.join(rxs)})+)[)）]", r" \1 ", t)


def without_brackets(t: str) -> str:
    """The “(Tier 5)” of a waystone belongs to its name. In Chinese and Japanese brackets can be wide ones."""
    while (short := re.sub(r"[(（](?!Tier \d+\))(?:[^()（）]|\(Tier \d+\))*[)）]", "", t)) != t:
        t = short
    return t


_BULLET = r"\s*(?:[-*•]|\d{1,2}[.)])\s"  # also “1. ”
_NUMBERED = re.compile(r"(\s*)(#+\s+|[-*•]\s+|\d{1,2}[.)]\s+)?(\*\*)?(?:Item\s*|#)(\d{1,2})(?!\d)[\s:,.：，、()（）–—-]*(\*\*)?[\s:,.：，、()（）–—-]*", re.I)


def _plain_number(z: str, one_of_them: re.Pattern) -> str:
    """The question names the items like “Item 3: Storm Crown”, and many answers as well. “**Item 3: Storm Crown**” and “#3 (Storm Crown)” are “3. **Storm Crown**”, and
    behind a bullet or the signs of a heading the number says nothing."""
    t = _NUMBERED.match(z)
    name = t and one_of_them.match(z, re.compile(r"[“„«「『\"'`\[]*").match(z, t.end()).end())
    if t and not name and _perhaps_item(z[t.end():]):
        name = re.compile("").match(z, t.end())
    if not name:
        return z
    rest = re.sub(r"[)）]", "", z[name.end():], count=1) if re.search(r"[(（]", t[0]) else z[name.end():]
    return f"{t[1]}{t[2] or f'{t[4]}. '}{'**' if t[3] and not t[5] else ''}{z[t.end():name.end()]}{rest}"


def _shared_bullet(line: str, rx: str, others: list[str]) -> bool:
    """“- **Hypnotic Pole, Hate Song:** both …”: the bullet starts with several names."""
    lead = re.match(rf"{_BULLET}\s*([^:：]+)", without_brackets(line))
    if not lead or not re.search(rx, lead[1]):
        return False
    rest = lead[1]
    for x in (rx, *others):
        rest = re.sub(x, "", rest)
    return not re.sub(r"[\s*,，、&/+]|\b(?:and|und|as well as|sowie)\b", "", rest)


def _grouped_bullet(line: str, above: tuple[str, str, int], rx: str) -> str | None:
    """“**Discard:**” followed by “- **Gloves:** Storm Cuffs (weak), Dusk Grip (…)”: names sorted by the kind of item.

    Only below a line that says nothing but the verdict and does not belong to the heading of an item: there a bullet like
    “- **Alternatives:** Storm Cuffs” is part of the reasons."""
    label = re.match(rf"{_BULLET}\s*\*\*([^*:：\n]{{1,40}})(?:[:：]\*\*|\*\*[:：])", line)
    if not label or re.fullmatch(_WORDS, label[1].strip(), re.I):
        return None
    if not re.search(rf"(?:^|[,;，、；]|\b(?:and|und|sowie)\b)\s*(?:\*\*)?{rx}(?:\*\*)?\s*(?=[,;.，、；。]|$|(?:and|und|sowie)\b)", without_brackets(line[label.end():]).strip()):
        return None
    top, before, _ = above
    return _verdict(t.group(1)) if (t := _ONLY_VERDICT.fullmatch(top)) and not before.startswith("#") else None


def _above(lines: list[str]) -> list[tuple[str, str, int]]:
    """For every line: the one it belongs to if it is a bullet, what stands before that one, and its number."""
    out, top, last = [], ("", "", -1), ""
    for i, z in enumerate(lines):
        out.append(top)
        if z.strip():
            if not re.match(_BULLET, z) and not z.startswith("  "):
                top = z.strip(), last, i
            last = z.strip()
    return out


def _reasons(lines: list[str], rxs: list[str]) -> set[int]:
    """The bullets below the bullet of an item: “- **Market Boots**” and, further in, “- Thorny Cap is better”"""
    out, above = set(), []  # the bullets this one stands below: [indent, whether it begins with a name]
    for i, z in enumerate(lines):
        if not re.match(_BULLET, z):
            above = above if not z.strip() or z.startswith("  ") else []
            continue
        indent = len(z) - len(z.lstrip())
        above = [x for x in above if x[0] < indent]
        if any(named for _, named in above):
            out.add(i)
        above.append((indent, any(re.match(rf"{_BULLET}\s*(?:\*\*)?{x}", z) for x in rxs)))
    return out


_ONLY_VERDICT = re.compile(rf"\*\*\s*({_WORDS})\s*(?:[:：]\s*\*\*|\*\*\s*[:：])", re.I)  # “**Weg:**”
# “**Discard:** all seven. None has sockets …”. Group 2 is there if it is certain that all others are meant, not for “all rings” or “everything without sockets”
_THINGS = r"(?:items?|ones|drops?|finds?|pieces?|things?|stuff|loot|gear|gegenständen?|funden?|teilen?|stücken?|sachen|dingen?)\b"
_ONLY_SOME = r"(?!\s*,?\s*(?:except|but|apart|with|without|that|which|whose|who|außer|bis|mit|ohne|was|die|deren)\b)"
FOR_ALL = re.compile(rf"\s*\*\*\s*({_WORDS})\s*(?:[:：]\s*)?\*\*[:：]?\s*(?:all|everything|alles?)\b"
                     r"((?:\s+(?:of|the|them|these|those|de[nr]|\d+|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn|elf|zwölf)\b)*"
                     rf"(?:(?P<rest>\s+(?:others|else|rest|(?:other|remaining)\s+{_THINGS}|(?:andere|übrige|restliche|weitere)[ns]?\b(?:\s+{_THINGS})?(?!\s+(?-i:[A-ZÄÖÜ])))\b{_ONLY_SOME})|"
                     rf"(?:\s+{_THINGS})?\s*(?:(?:is|are|has|have|can|because|since|as|ist|sind|hat|haben|kann|können|weil|da)\b|{_ONLY_SOME}(?=$|[^\w\s]))))?", re.I)
_COUNT = {w: n for n, words in enumerate(("two zwei", "three drei", "four vier", "five fünf", "six sechs", "seven sieben", "eight acht", "nine neun", "ten zehn", "eleven elf", "twelve zwölf"), 2)
          for w in words.split()}
# Before a verdict or a name there can be signs, numbers and a label: “- ”, “✅ ”, “1) ”, “Item 2: ”, “Verdict: ”, “Helmet – ”
_SIGNS = r"[\W\d_]*"
_LABEL = rf"{_SIGNS}(?:[^\W\d_][^\n:：]{{0,38}}(?:[:：]|\s[–—-]){_SIGNS})??"
# At its place a verdict also counts without bold: “Equip – +72 Life”, “**Verdict:** Equip”
_HERE = rf"({_WORDS})(?=[\s*_]*(?:[^\w\s]|$))"
_SAYS = (rf"{_SIGNS}(?:Verdict|Recommendation|Conclusion|Urteil|Empfehlung|Fazit|Recommandation|Veredicto|Recomendación|Conclusión|Veredito|Recomendação|Conclusão|Вердикт|Рекомендация|Вывод|"
         rf"คำตัดสิน|คำแนะนำ|สรุป|판정|결론|추천|判定|結論|おすすめ|推奨|建議|推薦|Karar|Öneri|Sonuç)[\s*]*[:：]{_SIGNS}")
# Behind a verdict on another item: “**Equip** the Storm Crown instead”, “**Keep** Doom Hold”, “**Keep** your old ring”, but not “**Equip** as Ring 2” or
# “**Craft:** Regal Orb”
_TO = r"[^\w,;.，；。、]*(?:(?:the|den|die|das)\s+)?"
_ANOTHER = re.compile(r"[^\w,;.，；。、]*(?:(?:(?:the|de[nrm]|die|das)\s+)?(?:old|current|alte[nrsm]?|bisherige[nrsm]?)\s+\w|(?:your|deine?[nrs]?|Ihre?[nrs]?)\s+(?!new\b|neue)|"
                      r"(?!(?:[\w'’-]+\s+){0,2}(?:Orbs?|Essences?|Omens?|Runes?)\b)"
                      r"(?!(?:an?|and|any|all|as|at|before|below|both|by|everything|for|from|if|immediately|in|it|less|more|no|not|now|on|only|or|right|safe|salvage|sell|since|spare|straight|"
                      r"the (?:following|rest|others?)|these|this|those|to|until|vendor|with|without|your)\b)"  # “**Equip Right Now:**”
                      r"(?-i:[A-ZÄÖÜ][\w'’-]+\s+(?:of\s+(?:the\s+)?)?[A-ZÄÖÜ][\w'’-]+))", re.I)
# “**Keep:** nothing”, “**Discard:** the rest”: not about the item above
_NOTHING = re.compile(r"[\W_]*(?:(?:all |tout |todo )?(?:the|de[nr]|le|el|o) (?:rest[eo]?|others?)|tou(?:s|tes) les autres|tod[oa]s (?:l[oa]s demás|l[oa]s otr[oa]s|[oa]s outr[oa]s|[oa]s demais)|todo lo demás|"
                      r"(?:вс[её] )?остальн\w+|(?:残り|(?:その)?他)の?(?:全て|すべて|全部)?|(?:나머지|그 외|다른 것)\s*(?:는|은)?\s*(?:전부|모두)?|(?:其餘|其他|剩下)的?(?:全部|所有|都)?|"
                      r"(?:ชิ้น)?(?:ที่เหลือ|อื่น\s*ๆ?)(?:ทั้งหมด)?|(?:geri kalan\w*|diğer\w*|kalan\w*|gerisi)(?: (?:hepsi|tümü|her şey|eşyalar))?|nothing|none|nichts|keine?s?|rien|aucune?|nada|ningun[oa]?|ningún|nenhuma?|ничего|なし|無し|없음|無|沒有|ไม่มี|hiçbiri?|yok)(?:\s+(?:else|more|weiter\w*|sonst|de plus|más|mais))?[\W_]*", re.I)
_NAME = re.compile(r"(?<![\w'’-])[A-ZÄÖÜ][\w'’-]+\s+(?:of\s+(?:the\s+)?)?[A-ZÄÖÜ]")
_OLD = re.compile(rf"[\W\d_]*{_NAME.pattern}[\w'’-]*[\s*]*(?:[:：(（–—-]|$)")  # “Old Cap – for Act 4”
# Before a verdict that does not count: “not worth a **Buy**”, “with more Life it would be a **Keep**”
_NOT = re.compile(r"(?:\b(?:not|never|no|would|could|might|if|unless|kein\w*|nicht|nie|wäre|würde|könnte|wenn|falls|pas|não|не)\b|n['’]t\b)[^.:;,–—→|]*$", re.I)
# What gets rid of an item: “Salvage the Murky Loop, it has quality”
_RID = re.compile(r"salvag|\bsell|vendor|disenchant|scrap|recycl|\bsat\b|zerleg|verkauf|entzauber|verwert|vend[aers]|désenchant|démont|recicl|desencant|desguaz|desmont|"
                  r"прода|разбер|разобр|распыл|売|分解|解体|판매|팔|분해|ขาย|แยก|ย่อย|賣|卖|拆解|parçala", re.I)
# What compares it. It has to stand on the right side of its name: “put it on instead of the Murky Loop”, “Murky Loop is worse than your ring”, but not
# “wear the Murky Loop instead of your ring once you reach level 45”
_THAN = (r"(?:instead of|\b(?:than|over|als|anstelle)\b|statt\b|au lieu|en lugar|em vez|вместо|\bчем\b|而不是|比|แทน|กว่า|"
         r"\b(?:meilleur\w*|mieux|plus \w+|mejor\w*|más \w+|melhor\w*|mais \w+)\s+(?:do\s+)?qu[e'’])")
_THAN_IT = r"(?:の?代わり|より|대신|보다|yerine|['’]?[dt][ae]n daha)"
_WORSE = (r"(?:\b(?:worse|weaker|less|fewer|lower|schlechter|schwächer|weniger|geringer|pire|moins|peor|pior|menos|kötü|zayıf|хуже|слабее|меньше)\b|弱|劣|差|약하|약한|나쁘|แย่|ด้อย|น้อย)")
# What keeps it: “hold on to it until level 45”, “do not sell it yet”
_KEPT = re.compile(r"\b(?:hold|keep|stash|save|until|heb(?:e|t|st)?|leg(?:e|t|st)?|truhe|lager|bis|coffre|guard[ae]|cofre|baúl|hasta|até|пока)\b|"
                   r"\b(?:beh[aä]lt|auf(?:zu)?heb|garde|conserv|jusqu|mant[eé]n|остав|сохран|sakla)|取って|残[しす]|保管|보관|남겨|留|เก็บ", re.I)
_NEGATED = re.compile(r"\b(?:not|never|nicht|nie|pas|não|не)\b|n['’]t\b|(?:instead of|rather than) (?:\w+ ){0,2}(?:sell|salvag|vendor|disenchant)|statt (?:\w+ ){0,3}ver(?:kauf|wert)|\bno (?:l[oa]s? )?vend|ない|ません|마세요|지 마|不要|別|别|อย่า", re.I)
_SLOT = r"(?:[^\W\d_][\w'’]*)(?:[ -][^\W\d_][\w'’]*){0,2}(?:\s\d)?"  # “Helmet”, “Body Armour”, “Ring 1”
_IN_FRONT = re.compile(_SIGNS)  # of the name of an item that stands alone in its line, and behind it: “1. **Storm Crown** – Helmet”
_BEHIND = re.compile(rf"[\s*_”“»」』\"'`\]]*(?:(?:[:：]|\s[–—-]|[·|,])[\s*]*(?!(?:{_WORDS})\b){_SLOT})?[\s*_.:：]*", re.I)
_ALONE = re.compile(rf"{_IN_FRONT.pattern}{_NAME.pattern}[\w'’-]*(?:\s+(?:of|the|[A-ZÄÖÜ][\w'’-]*))*{_BEHIND.pattern}")  # the same with an item nobody has asked about
_CURRENCY = re.compile(r"\b(?:Orb|Essence|Omen|Rune|Catalyst|Alloy)s?(?:$| of\b|[^\w\s])")
_REMARK = re.compile(r"(?:(?:more|less|fewer|no|not|too|much|very|better|best|worse|higher|lower|good|bad|weaker|stronger|only|same|mehr|weniger|kein\w*|nicht|zu|viel|sehr|besser\w*|beste\w*|schlecht\w*|"
                     r"höher\w*|niedriger\w*|gut\w*|schwächer\w*|stärker\w*|nur|plus|moins|pas|aucune?|trop|très|meilleure?s?|bonne?s?|bien|beaucoup|más|menos|sin|demasiad[oa]s?|muy|mejor(?:es)?|"
                     r"peor(?:es)?|buen[oa]?s?|much[oa]s?|mais|sem|não|muit[oa]s?|melhor(?:es)?|pior(?:es)?|bo[am]s?|больше|меньше|нет|без|не|слишком|очень|лучше|хуже|хорош\w*|намного|более|менее|"
                     r"высок\w*|низк\w*|daha|çok|az|iyi|hiç|en)(?![\w'’-])|더|너무|매우|좋은|낮은|높은|もっと|より|とても|良い|低い|高い|更|很|沒有|没有|較|ไม่|มาก|ดี)", re.I)  # “More Life”, “Zu schwach”: no item is called that
_NEAR = 1000  # letters: whom a verdict is about stands right behind it. Without a limit a long line would be read again for every verdict in it
# What stands behind a name in a list. If it is certain that the heading does not belong to another item: any sign, or an “and” in the language of the
# answer. The apostrophe is a “Trübring's”
_LISTED = re.compile(r"[\s*]*(?:[:,;.(–—/&+：、（-]|(?:and|und|sowie)\b|$)")
_WITH_REASON = re.compile(r"[\s*]*(?:[:：(（–—-]|$)")
_LISTED_SOMEHOW = re.compile(r"[\s*]*(?:[^\w\s'’*]|(?:and|und|sowie|et|y|e|и|ve|และ)\b|[と和與와과]|$)")

# “Murky Loop, Old Rag, Doom Hold have no Life”: it is about all of them, but “Murky Loop, Doom Hold is better” is not
_THEY = (r"(?:(?:(?:because|since|as) they|have|are|were|all|both|each|too|as well|(?:weil|da) sie|haben|sind|alle|beide|taugen|sont|ont|tous|toutes|son|están|tienen|todos|todas|ambos|ambas|são|estão|têm|"
         r"все|оба|обе|hepsi|ikisi)\b|都|全|皆|均|모두|전부|둘 다|すべて|どれも|両方|ทั้งหมด|ทั้งสอง|ทั้งคู่)")


_REASON = re.compile(rf"[+−–-]?\s?\d|(?-i:[a-zà-ÿа-яё])|{_REMARK.pattern}", re.I)  # “+72 Life”, “better than Old Cap”: no item is called that


def _of_an_item(rest: str) -> bool:
    """What stands behind a verdict: “Old Cap (cold resistance for Act 4)” is the name of an item with a reason, “More Life (+72)” is a reason"""
    t = re.fullmatch(r"[\s*:：–—-]*([^\W\d_][^()（）:：→%+\d]*?)[\s*]*[(（]\s*(?![+−–-]?\d)[^()（）]*[)）][\W_]*", rest)
    words = t[1].split() if t else []
    if _CURRENCY.search(" ".join(words)):
        return False  # “**Craft:** Regal Orb (one free suffix)”
    return bool(words) and (t[1].lower() == t[1].upper() or len(words) > 1 and words[0][:1].isupper() and words[-1][:1].isupper())


def _perhaps_item(z: str) -> str:
    """The name of an item nobody has asked about, if the line can be one: “- Blackheart (for Act 4)”, “Barrière de sang”, “黒き心”, not “more Life”, “Life: 300 → 372” or “It has no Life.”"""
    t = re.fullmatch(r"[^\w+−%]*(?:\d{1,2}[.)]\s[^\w+−%]*)?([^\W\d_][^\d*%+→|.,;:!?，。；：！？、()（）]*?)[\s*]*(?:[(（][^()（）]*[)）][\W_]*|(?:[:：]|\s[–—-])(?![\s*]*$)[^→]*)?", re.sub(r"\s+", " ", z))
    return t[1] if t and not t[1][0].islower() and len(t[1].split()) < 7 and not _CURRENCY.search(t[1]) and not _REMARK.match(t[1]) else ""


def verdict_from_list(text: str, name: str, rx: str = "", others: list[str] | tuple = (), taken: set | tuple = ()) -> str | None:
    """Verdict from the heading of a list: “**Weg:** …” followed by “- Trübring: …”.

    Only counts if the bullet starts with the name. Otherwise it merely mentions the item. Below the verdict of another item, no matter if its name is in
    the same line or in the heading above, there are only the reasons for that one. If the heading of the list goes on with other words, a sentence like
    “- Trübring stays in your stash” is a remark, unless it is certain that these words do not name an item and they end with a colon.

    `taken`: lines with the verdict of an item, also if its name is not in a heading or something stands between them. Below there are its reasons."""
    rxs = [rx or name_rx(name), *others]
    lines = text.splitlines()
    reasons = _reasons(lines, rxs)
    for i, (z, above) in enumerate(zip(lines, _above(lines))):
        if i in reasons or FOR_ALL.match(above[0]) and _KEPT.search(re.sub("|".join(rxs), "", z)):
            continue  # “**Discard:** all others”, “- Murky Loop: hold on to it until level 45”
        lead, shared = re.match(rf"{_BULLET}\s*(?:\*\*)?{rx or name_rx(name)}", z), _shared_bullet(z, rx or name_rx(name), list(others))
        if lead or shared:
            top, before, number = above
            if number in taken:
                continue
            t, heading = _VERDICT.match(top), before if before.startswith("#") else ""
            if not t or _ANOTHER.match(top[t.end(1):]) or re.match(r"\s*[:：]\s*(?![a-zà-ÿа-яё])[^\W\d_][\w'’-]*\s*\*\*", top[t.end(1):]) or heading and not _ONLY_VERDICT.fullmatch(top) or any(re.search(o, without_brackets(names_out(top, rxs))) or re.search(o, heading) for o in others):
                continue
            listed = _LISTED_SOMEHOW.match(z[lead.end():]) if lead else shared
            if not listed and number and re.fullmatch(r"\s*(?:\d{1,2}[.)]\s)?\*\*[^*:：]+\*\*\W*", without_brackets(lines[number - 1])):
                continue  # “**Old Cap**”, “**Keep:**”, “- Storm Crown is better for now”
            more = without_brackets(top[t.end():])
            if shared or not more.strip(" :.：。") or (_LISTED_SOMEHOW if others else _LISTED).match(z[lead.end():]) or others and more.rstrip().endswith((":", "：")):
                return _verdict(t.group(1))
        elif above[2] not in taken and (t := _grouped_bullet(z, above, rx or name_rx(name))):
            return t
    return None


# Whatever language an answer has and however it is written: at its end there is one line for each item, with its number and one English word. The app reads these lines first, takes them out and
# keeps them with the answer. If they are missing or do not fit, it reads the text itself, as it does with older answers.
_TAG, _LINE = r"\[\s*verdicts\s*\]", rf"\d{{1,3}}\s*[\s.:=：)|*_–—-]\W*(?:{_WORDS}|None)(?!\w)"
_ONE_LINE = re.compile(rf"(?<!\d)(\d{{1,3}})\s*[\s.:=：)|*_–—-]\W*({_WORDS}|None)(?!\w)", re.I)
_WHOLE_BLOCK = re.compile(rf"{_TAG}(.*?)\[\s*/\s*verdicts\s*\]", re.I | re.S)
_OPEN_BLOCK = re.compile(rf"{_TAG}[*_` \t]*((?:\n[ \t>*_`•-]*(?:\d{{1,3}}\W[^\n]*)?(?=\n|$))*)", re.I)  # without its last line
_ONLY_LINE = re.compile(rf"[\s>*_`•-]*{_LINE}[\s*_`.]*", re.I)  # a line that is nothing else
_STORED = re.compile(r"\s*<!-- verdicts: (.*?) -->")


def verdict_block(names: list[str], first: int = 1, waystones: bool = False, none: bool = False) -> str:
    """What a question that wants verdicts asks for at its end. none: the player has asked something about these items, that does not need to be a verdict."""
    words = ", ".join(translation.VERDICTS + (translation.VERDICTS_WAYSTONE if waystones else ()))
    return ("\n\nVery last in your answer, after everything else, write this block for the app, complete and exactly in this form. The app takes it out, so do not mention it and give no reasons there. "
            f"For each item its number and one word, the same verdict as in your text. The words are {words}, always in English, whatever language your answer has."
            + (" Write None if your answer has no verdict about the item." if none else "") +
            "\n[VERDICTS]\n" + "\n".join(f"{i}: <verdict of {n}>" for i, n in enumerate(names, first)) + "\n[/VERDICTS]")


def read_block(text: str, amount: int, first: int = 1, none: bool = False) -> tuple[str, list[str | None] | None]:
    """→ the answer without the block, and the verdict of each item. None if one is missing, there twice or no verdict: then only the text can tell."""
    text, found = _STORED.sub("", text).rstrip(), None
    for rx in (_WHOLE_BLOCK, _OPEN_BLOCK):
        while blocks := list(rx.finditer(text)):
            t = blocks[-1]  # an answer that begins again has two, the last one counts
            found = _ONE_LINE.findall(t[1]) if found is None else found
            before, after = text[:t.start()].rstrip(" \t>*_`#").split("\n"), text[t.end():].split("\n")
            fence = "\n".join(before).count("```") % 2  # the whole block can stand in one
            while before and (re.fullmatch(r"[^\w`]*|\W*verdicts\W*", before[-1], re.I) or fence and re.fullmatch(r"\s*```\w*\s*", before[-1])):
                before.pop()
            while after and re.fullmatch(r"\W*", after[0]):
                after.pop(0)
            text = "\n\n".join(x for x in ("\n".join(before).rstrip(), "\n".join(after).strip()) if x)
    numbers = [str(i) for i in range(first, first + amount)]
    if found is None:  # without its first line, or with another word there
        lines, k = text.split("\n"), 0
        while k < len(lines) and _ONLY_LINE.fullmatch(lines[-1 - k]):
            k += 1
        alone = _ONE_LINE.findall("\n".join(lines[len(lines) - k:]))
        if k and [n for n, _ in alone] == numbers:
            above = lines[:len(lines) - k]
            text, found = "\n".join(above[:-1] if above and re.fullmatch(r"\W*\[[^\]]{1,30}\]\W*", above[-1]) else above).rstrip(), alone
    if found is None or sorted(n for n, _ in found) != sorted(numbers):
        return text, None
    words = {n: None if w.lower() == "none" else _verdict(w) for n, w in found}
    return text, [words[n] for n in numbers] if none or all(words.values()) else None


def with_verdicts(text: str, names: list[str], verdicts: list[str | None]) -> str:
    """The block counts. If the line below the heading of an item says something else, it gets the word of the block."""
    lines = text.split("\n")
    for name, verdict in zip(names, verdicts):
        if not verdict or names.count(name) > 1 or read_verdicts(text, names)[name] in (None, verdict):
            continue
        rx = name_rx(name, names)
        at = next((i for i, z in enumerate(lines) if z.lstrip().startswith("#") and re.search(rx, z)), None)
        for i in range(at + 1, len(lines)) if at is not None else ():
            if lines[i].lstrip().startswith("#"):
                break
            if t := _VERDICT.search(lines[i]):
                lines[i] = f"{lines[i][:t.start(1)]}{verdict}{lines[i][t.end(1):]}"
                break
    return "\n".join(lines)


def stored_verdicts(pairs: list) -> str:
    """For the file with the answers. An editor shows it as a comment, the app does not show it at all."""
    return "\n\n<!-- verdicts: " + json.dumps(pairs, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e") + " -->" if pairs else ""


def without_stored(text: str) -> tuple[str, dict[str, str | None]]:
    """→ an earlier answer as the player sees it, and the verdicts that were kept with it. Two items with the same name and different verdicts are left to the text."""
    out: dict[str, set] = {}
    for t in _STORED.finditer(text):
        with contextlib.suppress(ValueError, TypeError):
            for name, verdict in json.loads(t[1]):
                if verdict is None or verdict in translation.VERDICTS + translation.VERDICTS_WAYSTONE:
                    out.setdefault(name, set()).add(verdict)
    return _STORED.sub("", text) if "<!-- verdicts: " in text else text, {n: x.copy().pop() for n, x in out.items() if len(x) == 1}


def read_verdicts(text: str, names: list[str]) -> dict[str, str | None]:
    """Verdict per item. Order: the section of the item, its own verdict elsewhere, enumeration in a line with a verdict, line below a shared verdict, a sentence
    about it, a sentence in its section, “all others”. If nobody can tell which of two verdicts it is, there is none.

    Mere mentions (“… die Sturmkrone ist klar besser”) and brackets do not count."""
    found = _verdicts(text, tuple(sorted(set(names))))[0]
    return {n: found[n] for n in names}


def section(text: str, name: str, others: list[str] | tuple = ()) -> str:
    """What stands below the heading of an item, with the heading. Empty if it has none."""
    return _verdicts(text, tuple(sorted({name, *others})))[1][name]


@functools.lru_cache(maxsize=256)  # two for every item in the loot
def _verdicts(text: str, names: tuple[str, ...]) -> tuple[dict[str, str | None], dict[str, str]]:
    """Verdicts and sections. Is remembered: the loot list asks for every single item of an answer, and again after every change."""
    try:
        return _judged(text, names)
    except Exception as e:  # noqa: BLE001 - an answer that cannot be read must never take the whole loot list away
        translation.problem(e, "Verdicts of an answer")
        return dict.fromkeys(names), dict.fromkeys(names, "")


def _judged(text: str, names: tuple[str, ...]) -> tuple[dict[str, str | None], dict[str, str]]:
    if not names:
        return {}, {}
    rx, by_length = {n: name_rx(n, names) for n in names}, sorted(names, key=len, reverse=True)
    one_of_them = re.compile("|".join(rf"(?P<n{i}>{rx[n]})" for i, n in enumerate(by_length)))
    lines = [_plain_number(_CHANGED.sub(lambda t: t[1] if _verdict(t[2]) in ("Equip", "Keep", "Discard") else t[0], z), one_of_them) for z in text.splitlines()]
    text, clean, above = "\n".join(lines), [without_brackets(z) for z in lines], _above(lines)

    def opened(z: str) -> str:
        """Without brackets, but with the names in them"""
        return without_brackets(names_out(z, list(rx.values())))

    def foreign(n: str, z: str) -> bool:
        return any(re.search(rx[m], z) for m in names if m != n)

    def for_the_rest(z: str) -> bool:
        return bool((t := FOR_ALL.match(z)) and t["rest"])

    def only_names(z: str) -> bool:
        """“- Murky Loop (for later)”, “Murky Loop, Old Rag”: begins a list of items, not “Murky Loop has less Life”"""
        return any((t := re.match(rf"(?:{_BULLET})?\s*(?:\*\*)?{x}", z)) and _LISTED_SOMEHOW.match(z[t.end():]) for x in rx.values())

    def next_two(k: int) -> list[str]:
        """The next two lines with something in them"""
        return [*itertools.islice((lines[x] for x in range(k + 1, len(lines)) if lines[x].strip()), 2), "", ""][:2]

    def heads_list(k: int, right_below: bool = False) -> bool:
        """“**Keep** (for later):” with “- Murky Loop” below it is about the items in the list, not about the one above it. If its name stands right there,
        “**Keep:** +72 Life” is about that one, and the names below are part of the reasons unless they stand there alone and without a verdict of their own."""
        z, (below, second) = clean[k].strip(), next_two(k)
        if right_below and (t := _ONLY_VERDICT.match(z)) and z[t.end():].strip():
            if not any(re.fullmatch(rf"{_BULLET}[\s*]*{x}[\s*.]*", without_brackets(below)) for x in rx.values()) or re.match(rf"{_LABEL}{_HERE}", second, re.I):
                return False
        if not (z.rstrip(" *").endswith((":", "：")) or _ONLY_VERDICT.match(z)):
            return False
        return only_names(below) or not lines[k - 1].strip() and any(re.match(rf"{_BULLET}\s*(?:\*\*)?{x}", below) for x in rx.values())  # “- Murky Loop has …”

    def names_other(n: str, z: str) -> bool:
        """“**Murky Loop** (Ring)”: nothing but the name of another item, so what follows is about that one"""
        return any(m != n and re.fullmatch(rf"{_SIGNS}{rx[m]}[\W_]*", z) for m in names)

    def counts(n: str, z: str, t: re.Match, place: bool = False) -> bool:
        """Is it a verdict on this item? Not “not worth a **Buy**”, “**Equip** the Storm Crown instead”, “Murky Loop: **Discard**” or “**Discard:** Murky Loop,
        Old Rag”. At its place a sign is followed by the reason: “**Discard:** Storm Crown is better”"""
        before, rest = z[:t.start(1)], z[t.end(1):t.end(1) + _NEAR]
        more = re.match(r"\s+\w[^*:：]{0,40}[:：]\s*\*\*", rest)  # “**Keep in the stash:** Old Cap”
        rest = rest[more.end():] if more else rest
        reason, named = more or place and re.match(r"[\s*]*[^\w\s*]", rest), opened(rest)
        if _NOT.search(before[-80:]) or _NOTHING.fullmatch(rest) or _NO.match(rest):
            return False
        # “**Equip** – Doom Hold: 40 less Life” or “**Equip now:** Doom Hold: 40 less Life” right below the heading, unless there is nothing but names, and the
        # next cell of a table
        why = re.match(r"[\s*]*\|", rest) or (place == "heading" if more else place and re.match(r"[\s*]*[–—-]", rest)) and re.search(r"\w", re.sub("|".join(rx.values()), "", named))
        for m in names:
            if m != n and (re.fullmatch(rf"{_SIGNS}{rx[m]}[\W_]*", before) or not why and (x := re.match(rf"{_TO}{rx[m]}", named)) and (not reason or _LISTED_SOMEHOW.match(named[x.end():])) or not why and (
                    _ANOTHER.match(named) and re.search(rf"[,;、，；]\s*[*“„\"']*{rx[m]}[\s*”“\"'.]*(?:[,;、，；]|$)", named))):
                return False  # also “**Discard:** Old Cap, Murky Loop” with an item nobody has asked about
        if more or not reason and re.match(r"[\s*]*[–—(（-]", rest):  # “**Equip now:** Doom Hold has less Life”, “**Equip** – your old ring has less Life”: a reason
            return not _OLD.match(re.sub(r"[)）]", " ", rest))
        return bool(reason or not _ANOTHER.match(rest))

    def behind(n: str, z: str, name_end: int) -> str | None:
        """“**Storm Crown: Equip**”, “Sturmkrone: **Anlegen**”, “**Storm Crown** (Helmet) → Equip”, “| Storm Crown | Equip |”"""
        t = re.match(rf"[\s*_”\"'`\]>)]*(?:[(（][^()（）]*[)）][\s*_]*)?[:：–—|→(（-]+[\s*_>]*{_HERE}", z[name_end:], re.I)
        t = t or next((t for t in _VERDICT.finditer(z, name_end) if counts(n, z, t)), None)
        return _verdict(t[1]) if t else None

    def heading(n: str, z: str, there: list[str]) -> str | None:
        """A heading of this item: “### Storm Crown”, “### ✅ 1) Helmet: Storm Crown”, “### Storm Crown, Murky Loop”, not “### Storm Crown instead of Murky Loop”
        for the second one. → verdict in it, empty if there is none"""
        t = re.match(rf"\s*#+(.*?){rx[n]}", z)
        before = t[1]
        for m in there:
            before = re.sub(rx[m], ",", before) if m != n else before
        several = before != t[1]
        if v := re.match(rf"{_SIGNS}{_HERE}[\s*]*[:：–—-]", before):  # “### Discard: Old Cap, Murky Loop”, the first one is an item nobody has asked about
            before = before[:v.end()] + re.sub(rf"{_NAME.pattern}[\w'’-]*(?:\s+[A-ZÄÖÜ][\w'’-]*)*\s*(?=[,;&/+]|\b(?:and|und|sowie)\b)", "", before[v.end():])
            several = True
        if several:
            before = re.sub(r"[,;&/+]|\b(?:and|und|sowie)\b", " ", before)
        if v := re.fullmatch(rf"{_SIGNS}({_WORDS}){_SIGNS}", before):
            return _verdict(v[1])  # “### Discard: Murky Loop, Old Rag”
        mine = re.fullmatch(r"[\s*\d.)]*", before) if several else (  # “### Helmet: Storm Crown”, not “### Old Cap: Storm Crown is better”
            (re.fullmatch(_LABEL, before) and (not _NAME.search(before) or _LISTED_SOMEHOW.match(z[t.end():]))) or not _NAME.search(before) or before.rstrip(" *").endswith("→"))
        # “### Old Cap (better than Storm Crown)”, “### Old Cap: Storm Crown has less Life”, but not “### 3 (Storm Crown)”
        inside = re.search(r"[(（]([^()（）]*)$", before)
        goes_on = not several and re.search(r"[^\W\d_]", before) and re.search(r"[(（:：–—-][\s*]*$", before) and re.match(r"\s+[^\W\d_A-ZÄÖÜ]", z[t.end():])
        return behind(n, z, t.end()) or "" if mine and not goes_on and not (inside and re.search(r"\w", inside[1])) else None

    def size(i: int) -> int:
        return 9 if i in alone else len(re.match(r"\s*(#+)", lines[i])[1])

    def below(i: int, n: str) -> list[int]:
        """The lines of a section: up to the next heading that is not a smaller one, a heading of another item or “---”"""
        out = []
        for k in range(i + 1, len(lines)):
            if lines[k].startswith("---") and any(lines[x].strip() for x in out) or k in over or k in headings and (size(k) <= size(i) or headings[k].keys() - {n}):
                break
            out.append(k)
        return out

    def verdicts_over() -> dict[int, str]:
        """“**Discard:**” or “2. **Discard:** no use”, and in the next line “### Murky Loop”: verdicts above the headings they are about. Only if the first one stands
        above all items and no item has one of its own, otherwise they are the verdicts on the items above"""
        items, heads = [i for i in headings if not re.fullmatch(rf"{_SIGNS}{_HERE}.*", clean[i], re.I)], {}
        if named := next((i for i in items if headings[i]), None):  # “## Loot check” is the title of the answer, no item
            items = [i for i in items if i >= named or size(i) >= size(named)]
        for i in rows:
            if only(i) is not None or i not in headings and (clean[i].rstrip(" *").endswith((":", "：")) or re.match(r"\s*\d", lines[i])) and not foreign("", clean[i]):
                if t := re.match(rf"{_SIGNS}{_HERE}", clean[i], re.I):
                    heads[i] = _verdict(t[1])
        out = {i: v for i, v in heads.items() if line_after.get(i) in headings}
        if not out or not items or min(out) > items[0] or begins[line_before[min(out)]] or any(k in heads for k in below(items[-1], "")):
            return {}
        for i, k in ((i, line_after.get(i)) for i in items):
            own = verdict_in(lines[k]) if k and k not in headings and k not in out else None  # not “**Keep:** Old Cap (cold resistance for Act 4)” at the end
            if any(headings[i].values()) or own and not _of_an_item(lines[k][own.end(1):]) and not for_the_rest(lines[k]):
                return {}
        return out

    def inherited(i: int) -> str | None:
        """The verdict above a heading: “## Discard”, and below it “### Murky Loop”"""
        deep = size(i)
        for k in range(i - 1, -1, -1):
            if k in over:
                return over[k]
            if k in headings and size(k) < deep:
                if headings[k] or (t := re.fullmatch(rf"{_SIGNS}{_HERE}(?:{_SIGNS}|[\s*]*[:：–—-].*)", clean[k], re.I)):
                    return None if headings[k] or foreign("", clean[k]) else _verdict(t[1])
                deep = size(k)
        return None

    def in_section(n: str, i: int) -> tuple[int, str | None, int, int | None]:
        """What the section below a heading of the item says → how certain (0 to 2: it is the verdict, more: only if there is nothing better), verdict, heading,
        line.

        The AI is asked for the verdict right below the heading, so that line counts whatever comes later."""
        found = []
        rows = [k for k in below(i, n) if lines[k].strip() and (k not in headings or re.match(rf"{_LABEL}{_HERE}", lines[k], re.I))]
        if rows and re.fullmatch(r"\s*\*[^*]+\*\s*", lines[rows[0]]) and not re.match(rf"{_SIGNS}{_HERE}", lines[rows[0]], re.I):
            del rows[0]  # “*Ring · Level 40*”
        for k in rows:
            z, first, bullet = lines[k], k == rows[0], re.match(_BULLET, lines[k])
            said = re.match(rf"{_SAYS}{_HERE}", z, re.I)
            plain = said or first and re.match(rf"{_SIGNS if bullet else _LABEL}{_HERE}", z, re.I)  # not “- Old helmet: Discard”
            for t in [*filter(None, [plain]), *(t for t in _VERDICT.finditer(z) if not plain or t.start(1) != plain.start(1))]:
                before, rest, says = z[:t.start(1)], z[t.end(1):t.end(1) + _NEAR], _verdict(t[1])
                begins, colon = re.fullmatch(_SIGNS, before), re.match(r"[\s*]*[:：]", without_brackets(rest)) or re.search(r"[:：]\s*\*\*$", t[0])
                place = first and re.fullmatch(_LABEL, before)
                closing = says == "Discard" and (begins and colon and not first or for_the_rest(z))
                if closing or not lines[k - 1].strip() and _of_an_item(rest) or not counts(n, z, t, place and "heading") or not first and (not lines[k - 1].strip() and heads_list(k) or names_other(n, clean[k - 1])):
                    continue  # the line at the end of the answer, a list after the section, or about something else
                if place and not bullet:
                    rank = 0
                elif t is said or begins and not re.search(r"\w", rest):
                    rank = 1  # nothing but a verdict
                else:  # “- **Craft:** Regal Orb, then Exalted Orb” among the reasons is a step
                    rank = 2 if first and not bullet or begins and (first or not (bullet and colon)) else 3
                found.append((rank, says, k))
        rank, says, k = min(found, key=lambda x: x[0], default=(5, None, None))
        return rank, says, i, k

    def verdict_in(z: str) -> re.Match | None:
        return re.match(rf"{_LABEL}{_HERE}", z, re.I) or _VERDICT.match(z)

    def begins_with(z: str) -> str | None:
        t = one_of_them.match(z, re.match(rf"[\s#*]*(?:{_BULLET})?[\s*]*", z).end())
        return by_length[int(t.lastgroup[1:])] if t and t.lastgroup else None

    def only(i: int) -> str | None:
        """“:” for “**Discard:**”, “” for “**Discard**”, “–” for “**Discard – no use**”, None if there is more in the line"""
        t = None if i in headings else re.match(rf"{_SIGNS}{_HERE}", clean[i], re.I)
        rest = clean[i][t.end():].strip(" *").replace("：", ":") if t else None
        return rest if rest in ("", ":") else "–" if rest and re.fullmatch(r"[^*]*\*\*[^*]+\*\*\W*", clean[i]) and not foreign("", clean[i]) else None

    def form_of(i: int) -> tuple:
        return lines[i].lstrip().startswith("#"), lead(lines[i])[0], clean[i].rstrip(" *").endswith((":", "："))

    def unknown(i: int) -> bool:
        """Can line i be an item nobody has asked about? Not “Then salvage Storm Crown”, nor “- Open Prefix” in one list with “- +72 Life”"""
        name = "" if begins[i] else _perhaps_item(clean[i].rstrip(" *:："))
        return bool(name) and not one_of_them.search(name) and i not in no_items

    def another(i: int, like: int) -> bool:
        """The same if it is written like the one in the other line, and there is no verdict in it"""
        return not verdict_in(clean[i]) and form_of(i) == form_of(like) and unknown(i)

    def in_row(i: int) -> list[str] | None:
        """The items in a line that is nothing but names, “Murky Loop (weak), Blackheart”, without the ones nobody has asked about"""
        out = []
        for part in re.split(r"[,;、，；&/+]|\b(?:and|und|sowie)\b", clean[i]):
            if t := re.fullmatch(rf"(?:{_BULLET})?[^\w+−%]*({'|'.join(rx.values())})[\W_]*", part):
                out += [n for n in names if re.fullmatch(rx[n], t[1])]
            elif one_of_them.search(part) or not _perhaps_item(part):
                return None
        return out

    def lists_one(k: int) -> bool | None:
        """Is this verdict the heading of a list, with “- Murky Loop (for later)” in the next line? None: perhaps, but that item has another place, too, so it can be a
        reason, or the verdict has other words behind it, “**Keep** – for later”, or it is an item that nobody knows, “**Keep:** Old Cap – for Act 4”"""
        x = line_after.get(k, k)
        if not begins[x] or only(k) is None and not only_names(lines[x]):
            return None if (_OLD.match(clean[k][verdict_in(clean[k]).end(1):]) if only(k) is None else _OLD.match(clean[x]) or another(x, line_before[k])) else False
        return only_names(lines[x]) and (only(k) is not None and placed[begins[x]] < 2 or None)

    def indent(i: int) -> int:
        return len(lines[i]) - len(lines[i].lstrip())

    def item_alone(i: int) -> str | None:
        """The item if a line is nothing but its name, perhaps with the slot: “1. **Storm Crown** – Helmet”"""
        t = one_of_them.match(clean[i], _IN_FRONT.match(clean[i]).end())
        n = by_length[int(t.lastgroup[1:])] if t else None
        return n if t and n in lines[i] and _BEHIND.fullmatch(clean[i], t.end()) and not foreign(n, clean[i]) else None

    def its_verdict(n: str, i: int, k: int, among: bool) -> bool:
        """Is the verdict in line k, the next one with something in it, that of the name in line i? `among`: directly below the reasons for another item"""
        z, (below, second, *_), short = lines[k], [*clean[k + 1:k + 3], "", ""], re.match(r"\s*[-*•]\s+(?!\*\*)", lines[i])
        t = k not in headings and indent(k) >= indent(i) and verdict_in(z)  # further out it is the heading of the next list
        rest = z[t.end():].strip(" *") if t else ""
        if not t or for_the_rest(z) or not counts(n, z, t, True) or _of_an_item(z[t.end(1):]) or rest[:-1].strip() and rest.endswith((":", "：")):
            return False  # it is about something else: “**Keep:** Old Cap (…)”, “**Buy** (right now):”
        if any(re.fullmatch(rf"{_BULLET}[\s*]*{x}[\s*.]*", below) for x in rx.values()) and not verdict_in(second):
            return False  # “**Discard:**”, “2. Murky Loop”, “3. Old Rag”: the heading of a list
        if k == i + 1:
            return True
        # After a blank line: not right below a line about another item, and not for “- Murky Loop: weaker” or “- Murky Loop (weak)”, which are reasons and
        # remarks, if the heading of a list could follow
        return not (among or i and (begins[i - 1] or another(i - 1, i)) or short and (re.search(rf"{rx[n]}.*\w", clean[i]) or only_names(next_two(k)[0])))

    def lead(z: str) -> tuple[tuple[str | None, bool, bool], int]:
        """What stands before the name: the bullet, is there a number, is it bold? And the number"""
        t = re.match(r"\s*(\*\*)?(?:([-*•])\s|(\d{1,2})[.)]\s)?\s*(\*\*)?", z)
        return (t[2], bool(t[3]), bool(t[1] or t[4])), int(t[3] or 0)

    def lists_of_reasons() -> set[int]:
        """The lines of “- +72 Life”, “- Open Prefix”: if one line of a list cannot be an item, the others are none either, unless the app knows one of them"""
        out, together = set(), []
        for i in [*rows, len(lines)]:
            if together and i == together[-1] + 1 < len(lines) and indent(i) == indent(together[-1]):
                (a, one), (b, two) = lead(lines[i - 1]), lead(lines[i])
                if a[:2] == b[:2] and two == (one and one + 1):
                    together.append(i)
                    continue
            if any(_REASON.match(clean[k], re.match(r"[\s*]*(?:\d{1,2}[.)]\s|[-•]\s)?[\s*“„\"']*", clean[k]).end()) for k in together) and not any(begins[k] and only_names(lines[k]) for k in together):
                out.update(together)
            together = [i] if i < len(lines) and any(lead(lines[i])[0][:2]) else []
        return out

    def in_order() -> tuple[dict[int, int], set[int]]:
        """What the order of the whole answer says. “Name, verdict, name, verdict”, all written the same way: each verdict is about the name above. “Verdict, name,
        verdict, name, name”: they are headings of lists. Only where nothing is left over. The numbers say nothing, often they are those of the question.
        → line of a name: line of its verdict, and all lines of these lists"""
        def alike(some: list[int], more: bool = False) -> bool:
            """Are they written the same way? `more`: also with or without something behind the name"""
            return len({(i in headings, lead(lines[i])[0], more and bool(re.search(r"(?:[:：|,·]|\s[–—-])[\s*]*\w", clean[i]))) for i in some}) == 1

        def lists(t: re.Match) -> bool:
            """Are all names written the same way? And “**Verdict:** Equip” is never the heading of a list"""
            some = [*zip(at[t.start():t.end()], t[0])]
            above = at[t.start() - 1] if kinds[t.start() - 1:t.start()] in ("v", "s") else None  # not “**Craft:** Regal Orb” below the verdict of a section, nor this verdict once more
            sure = above is None or len(re.findall("sw*[nNh]", t[0])) > 1 and clean[above] != clean[some[0][0]]
            return alike([i for i, c in some if c not in "vs"]) and (sure or t[0][0] == "v") and all(re.match(rf"{_SIGNS}{_HERE}", clean[i], re.I) for i, c in some if c in "vs")

        at, kinds, forms = [], "", {form_of(i) for i in rows if headings.get(i) or begins[i] and only_names(lines[i])}
        for i in rows:
            z, t = clean[i], verdict_in(clean[i])
            rest = z[t.end(1):] if t else ""
            if i in headings and headings[i]:
                kind = "|" if any(headings[i].values()) else "h"  # “### Storm Crown” also ends a list above it
            elif _ALONE.fullmatch(z) and not _CURRENCY.search(z) and not _REMARK.match(z, _IN_FRONT.match(z).end()):
                bullet, number, bold = lead(lines[i])[0]
                if not begins[i] and (i in no_items or one_of_them.search(z) and in_row(i) is None or forms and form_of(i) not in forms and (bullet or number) and not bold):
                    continue  # “- Spell Damage” is a reason if the items are “### Storm Crown” or “1. Murky Loop”, and “Then Salvage Murky Loop” is no item
                kind = "n" if begins[i] or not forms or form_of(i) in forms else "x"
            elif begins[i] and only_names(lines[i]) and not t:
                kind = "n" if item_alone(i) else "N"  # “Murky Loop, Old Rag”, “- Murky Loop: weak”
            elif t and (begins[i] or for_the_rest(z) or _NAME.search(z[:t.start(1)]) or _of_an_item(rest) or _OLD.match(rest) and not _CURRENCY.search(rest) or _NOTHING.fullmatch(rest) or any(
                    (x := re.match(rf"{_TO}{m}", opened(rest))) and _LISTED_SOMEHOW.match(opened(rest)[x.end():]) for m in rx.values())):
                kind = "|"  # “**Discard:** Murky Loop, Old Rag” is complete, “**Equip** – Murky Loop is weaker” is not
            elif only(i) is not None or i in headings and re.fullmatch(rf"{_SIGNS}{_HERE}(?:{_SIGNS}|[\s*]*[:：–—-].*)", z, re.I):
                kind = "v"
            elif i in headings:
                kind = "w" if form_of(i) in forms and unknown(i) else "|"
            elif t and not (kinds[-1:] in ("v", "s") and re.match(_BULLET, lines[i])):  # not “- **Craft:** Regal Orb” among the reasons
                kind = "?" if re.match(r"\W*(?:your|the|dein\w*|Ihr\w*|de[nr]|die|das)\b", rest, re.I) else "s"  # “**Keep:** your old ring”, “**Equip** – +72 Life”
            elif form_of(i) in forms and (unknown(i) or in_row(i) is not None):
                kind = "N" if in_row(i) else "w"  # or a reason that looks like one
            else:
                continue
            at.append(i)
            kinds += kind
        pairs, listed, everything = {}, set(), (at, kinds)
        for at, kinds in ([x for x, c in zip(*everything) if c != "w"], everything[1].replace("w", "")), everything:  # first without the lines that can be a reason or an item
            rows_of = [at[t.start():t.end()] for t in re.finditer(r"(?<![vsnNh?wx])(?:[nhw][vs]){2,}(?![nNhsw?])", kinds)]
            pairs.update({i: k for x in rows_of if alike(x[::2], True) and alike(x[1::2]) for i, k in zip(x[::2], x[1::2]) if i not in listed and k not in listed})
            listed |= {i for t in re.finditer(r"(?<![nNh?wx])(?:(?:v(?:[nNw]+|w*h[hw]*))+|(?:s(?:[nNw]+|w*h[hw]*)){2,})(?![vsnN?])", kinds) if lists(t) for i in at[t.start():t.end()] if i not in pairs and i not in pairs.values()}
        return pairs, listed

    def names_alone() -> tuple[dict[int, str], set[int], dict[str, str], set[str]]:
        """A name that stands alone in its line is a heading if its verdict comes next, and part of a list if a verdict or another name of the same list stands
        above it. → these headings with their item, the lines of lists, the items in them with the verdict above, the items nobody can tell about"""
        alone, listed, from_list, doubtful = {}, set(), {}, set()
        group, top, last = None, 0, 0  # below the heading of a list: its verdict, or “” if it is not clear; the lines of this heading and of the last item so far
        name = said = unclear = form = None  # the line above if it is a name, too, the one with the verdict of the last heading, and one that could be the heading of a list or a verdict
        among, waiting = False, False  # still in the paragraph of that verdict? A heading whose verdict is still to come?
        pairs, lists = in_order()
        for i, k in pairs.items():
            if not begins[i] and not headings.get(i) and not one_of_them.search(lines[k]):
                use(k)  # the verdict on an item nobody has asked about
        places = [i for i in rows if only(i) is not None or begins[i] and only_names(lines[i])]
        # It begins with a verdict, ends with a name, no item stands in it twice, and nowhere the verdict of a section is followed by the one above the next list
        lists_only = (places and only(places[0]) is not None and begins[places[-1]] and max(collections.Counter(begins[i] for i in places if begins[i]).values()) == 1
                      and not any(only(i) is not None and only(k) is not None for i, k in zip(places, places[1:])))

        def next_list(i: int) -> bool:
            """“2. **Discard:** no use” after “1. **Keep:** for later”"""
            (a, one), (b, two) = lead(lines[top]), lead(lines[i])
            return group is not None and one > 0 and (a, one + 1, indent(top)) == (b, two, indent(i))

        def nested(i: int, k: int | None) -> bool:
            """“- **Discard** – no use” and further in “- Old Rag”: the heading of the next list, not a step like “- **Craft:** Regal Orb”"""
            return next_list(i) or k is not None and indent(k) > indent(i) and bool(begins[k])

        def goes_on(i: int, k: int) -> bool:
            """The next name of the same list: right below, or with the same bullet and the next number"""
            (a, one), (b, two) = lead(lines[i]), lead(lines[k])
            return k == i + 1 or a == b and two == (one and one + 1)

        def section_above(i: int) -> bool:
            """Does the verdict above the list belong to an item nobody has asked about? “Blackheart”, “**Keep:**”, “Storm Crown”, “**Equip:**”"""
            k = line_before[top]
            over, (bullet, number) = line_before[k], (lead(lines[k])[0][0], lead(lines[k])[1])  # “1. Murky Loop”, “2. Blackheart”: that one is in a list, too
            return top != rows[0] and another(k, i) and (k == rows[0] or only(over) is None and not another(over, i) and not (begins[over] and form_of(over) == form_of(i))
                                                         and not (k == over + 1 and verdict_in(clean[over]) and (bullet or number == 1)))  # nor “- Better Rolls” below “**Equip** – right now”

        def begins_anew(i: int, k: int) -> bool | None:
            """A name below a list, and a verdict comes next. Does a section begin here? Or is the name still in the list, and the verdict the heading of another
            one? None: nobody can tell"""
            if lines[i - 1].strip() or next_list(k):
                return False
            heads, below = lists_one(k), next_two(k)[0]
            alike = only(k) is not None and (only(k), lead(lines[k])[0]) == (only(top), lead(lines[top])[0])  # “**Discard:**” and “**Keep:**”
            # “**Craft:** nothing right now” is no reason to leave the list, unless this could be a section: “**Old Rag**”, a blank line, “**Craft:**” and its steps
            ends = line_before[i] == top and (top in headings or only(top) is not None) and (only(k) in (None, "–") or only(k) and (re.match(_BULLET, lines[i]) or i == top + 1))
            if last == top and k > i + 1 and (heads is not False or ends) and not section_above(i):  # the first one below the heading
                return None if only(top) == "" and not re.match(_BULLET, lines[i]) else False
            (a, _), (b, two), (c, _) = lead(lines[last]), lead(lines[i]), lead(below)
            if heads and alike and lists_only:
                return False
            if k == i + 1 or heads is False:
                return True  # right above its verdict. “**Craft:** Regal Orb”, or “**Equip**” and then “- Murky Loop has less Life”: what else should it be about?
            if heads is None or a != b:  # “- Old Rag”, “- Doom Hold”, a blank line and “**Storm Crown**”
                return None if alike and a == c and (heads or a == b) else True
            return None if alike and (two or last == top + 1 or not lines[last - 1].strip()) else True

        def like_before(n: str, i: int, k: int) -> bool:
            """“### Storm Crown”, “**Craft**”, “Murky Loop: less Life”, “- **Craft:** Regal Orb”: in the section of another item a name with a remark is a reason, unless
            it is written like the sections before"""
            said = clean[i] if any(lead(lines[i])[0][1:]) and not lines[i - 1].strip() else lines[i]  # “**Entropy Vise** (your old ring)” is one
            return form is None or not re.search(rf"{rx[n]}.*\w", said) or form == (lead(lines[i])[0], lead(lines[k])[0])

        def in_list(i: int) -> bool | None:
            """“- Murky Loop – worse than the Storm Crown”. Without a bullet only right below “**Discard:**” or another line like that, otherwise nobody can tell"""
            bullet = re.match(_BULLET, lines[i])
            if bullet and last != top and not re.match(_BULLET, lines[last]) or not any((x := re.match(rf"(?:{_BULLET})?\s*(?:\*\*)?{m}", lines[i])) and (_LISTED_SOMEHOW if bullet else _WITH_REASON).match(lines[i][x.end():])
                       for m in rx.values()):
                return False
            return None if not bullet and (only(top) == "" or last != top and (last != i - 1 or re.match(_BULLET, lines[last]))) else True

        for i, k in zip(rows, [*rows[1:], None]):
            z, blank, bullet = clean[i], not i or not lines[i - 1].strip(), re.match(_BULLET, lines[i])
            t, n, among = verdict_in(z), None if i in reasons else item_alone(i), among and not blank or i == said
            rest = z[t.end():].strip(" *") if t else ""
            if i in lists and t and not n and not begins[i]:
                group, top, last, name, said, form, waiting = _verdict(t[1]), i, i, None, None, None, False
            elif i in headings and (headings[i] or i != said):
                verdict = re.fullmatch(rf"{_SIGNS}({_WORDS}){_SIGNS}", z, re.I)  # “### Discard”
                group = None if headings[i] or not re.search(rf"(?<![\w-])(?:{_WORDS})(?![\w-])", z, re.I) else _verdict(verdict[1]) if verdict else ""
                top = last = i
                name, waiting = None, bool(headings[i]) and not all(headings[i].values())
                form = "#" if headings[i] else None
                said = k if waiting else None
            elif n:
                own = k is not None and (pairs.get(i) == k or i not in lists and its_verdict(n, i, k, among) and (blank and k == i + 1 or like_before(n, i, k)))
                anew = own and (group is None or pairs.get(i) == k or begins_anew(i, k))
                if group is not None and not anew or group is None and name is not None and goes_on(name, i):
                    last, unclear = i, k if anew is None else None
                    listed.add(i)
                    if group and anew is not None:
                        from_list.setdefault(n, group)
                    if anew is None:
                        doubtful.add(n)
                else:
                    group, said = None, k if own else None
                    if own:
                        alone[i], form = n, (lead(lines[i])[0], lead(lines[k])[0])
                name = i
            elif i == said or i in pairs.values() or waiting and t and not rest:  # “**Keep**” can also be at the end of its section
                group, name, among = None, None, True
                waiting = waiting and not (t and not (bullet and rest))  # not “- **Craft** the old one again”
            elif begins[i] and (group is None or blank and not bullet) and behind(begins[i], lines[i], one_of_them.search(lines[i]).end()):
                group, name, form = None, None, "in one line"  # “**Storm Crown** – **Equip**”
            elif t and (blank or group is not None or i - 1 in listed or headings.get(i - 1) == {} or only(i) is not None and i - 1 != said and verdict_in(clean[i - 1])) and not (rest.strip(":：") and group is not None and bullet and not nested(i, k)):
                heads = not rest or rest.endswith((":", "：")) or next_list(i) or k and begins[k] and re.match(_BULLET, lines[k]) and (k == i + 1 or only(i)) or (
                    k and (only(i) and (only_names(lines[k]) or not begins[k] and _OLD.match(clean[k])) or not (form and form[0] == lead(lines[k])[0]) and any(  # not “2. **Old Rag**”
                        re.fullmatch(rf"[\W\d_]*{x}[\W_]*", clean[k]) for x in rx.values())))
                clear = i != unclear and re.fullmatch(_SIGNS, z[:t.start(1)]) and (blank or i - 1 not in headings or re.search(r"[:：][\s*]*$", z))  # below “### Old Cap” it can be its verdict
                group = (_verdict(t[1]) if clear else "") if heads and not foreign("", opened(lines[i])) and not for_the_rest(z) and not _ANOTHER.match(z[t.end(1):]) else None
                top, last, name, form = i, i, None, None
            elif group is not None and i not in reasons and (entry := i in lists or in_list(i)) is not False:
                last = i
                if group and entry:
                    listed.add(i)
                    for x in filter(None, in_row(i) or [begins[i]]):
                        from_list.setdefault(x, group)
            elif group is not None and ((row := re.fullmatch(rf"(?:[\W\d_]|\b(?:and|und|sowie)\b|{'|'.join(rx.values())})+", z)) or _OLD.match(z) and (last == top or lead(lines[last])[0] == lead(lines[i])[0])):
                name, last = None, i  # “Murky Loop, Old Rag”, or an item nobody has asked about
                for x in names if row and group and i not in reasons else ():
                    if re.search(rx[x], z):
                        from_list.setdefault(x, group)
            else:
                name = None
                if blank and not re.match(rf"{_BULLET}|\s", lines[i]) or last == top and (bullet or only(top) != ":" and not z.rstrip(" *").endswith((":", "："))):
                    group = None  # also if the first line below “**Equip**” is a reason
        return alone, listed, from_list, doubtful

    def among_reasons(n: str, i: int) -> bool:
        """In the section of another item, or below its verdict without a blank line"""
        return n not in reasons_of[i] if i in reasons_of else first_used.get(block[i], i) < i

    def use(k: int) -> None:
        """This verdict belongs to an item, so it says nothing about others"""
        used.add(k)
        first_used[block[k]] = min(k, first_used.get(block[k], k))

    def own_verdict(n: str, i: int) -> str | None:
        """Outside of its section, in the line that begins with its name: behind the name or in the lines below"""
        header, bullet = re.match(rf"{_SIGNS}{rx[n]}", lines[i]), re.match(_BULLET, lines[i])
        if not header:
            return None
        if v := behind(n, lines[i], header.end()):
            use(i)  # “**Storm Crown:** **Equip** – Murky Loop has less Life”
            return v
        if i in listed:
            return None  # see below: “**Keep:** Murky Loop” in another line is clearer
        of_another = among_reasons(n, i)
        if of_another and re.match(r"[\s*_]*\w", without_brackets(lines[i][header.end():])):
            return None  # “Murky Loop has less Life”
        top, before, number = above[i]  # “1. **Old Rag**” with its verdict in the next line is no list, although a “2. **Murky Loop**” may follow
        in_list = bullet and number not in used and not re.match(_BULLET, before) and (_VERDICT.match(top) or re.match(rf"{_SIGNS}{_HERE}", top, re.I))
        if foreign(n, clean[i]) or lines[i].lstrip().startswith("|") or (in_list and _ONLY_VERDICT.fullmatch(without_brackets(top)) if bullet else i and only(i - 1) is not None):
            return None  # a list, a comparison or a row of a table: its verdict is not below
        more = re.search(r"\w", without_brackets(lines[i][header.end():]))
        for k in range(i + 1, min(i + 5, len(lines))):
            z, sub = lines[k].strip(), re.match(_BULLET, lines[k])
            if z and indent(k) < indent(i):
                break  # further out the next list begins
            z = z if z.startswith("**") else z.lstrip("-*• ")
            right_below = k == i + 1 and not (more or sub)  # as below a heading: “**Storm Crown**” and in the next line “結論：**裝備**”
            t = re.match(rf"{_LABEL if right_below else f'(?:{_SAYS})?'}{_HERE}", z, re.I) or _VERDICT.match(z)
            following = z and bullet and indent(k) <= indent(i) and not (t and right_below and not in_list)
            if (more or k > i + 1) and (o := _ONLY_VERDICT.match(z)) and not re.search(rx[n], z) and (more and not all(x.strip() for x in lines[i + 1:k]) or _of_an_item(z[o.end():])):
                break  # “Storm Crown is clearly better.” and then “**Keep:** Old Cap (cold resistance for Act 4)”
            if more and not all(x.strip() for x in lines[i + 1:k]) and (i and begins[i - 1] or only(k) is not None and (only(line_before[i]) is not None or begins[line_before[i]] and only_names(lines[line_before[i]]) or lists_one(k))):
                break  # “**Equip**”, “Murky Loop – +72 Life”, a blank line and “**Discard**”: nobody can tell which of the two it is
            if of_another and t and (k > i + 1 or lines[i - 1].strip()) and re.search(r"\w", lines[i][header.end():]):
                break  # “Murky Loop: less Life”, and then “- **Craft:** Regal Orb” is the next step for the item above
            if following or for_the_rest(z) or (more or k > i + 1) and (k in used or heads_list(k, not (more or in_list) and not any(x.strip() for x in lines[i + 1:k])) or t and re.search(rx[n], opened(lines[k]))) or (not counts(n, z, t, True) if t else sub or foreign(n, clean[k])):
                break  # something else, the verdict of another item, or the reasons start
            if t and not (more and _verdict(t[1]) == "Discard" and re.match(r"[\s*]*[:：]", without_brackets(z[t.end(1):]))):  # “**Discard** (no Life): …”
                use(k)
                return _verdict(t[1])  # name, verdict below
        return None

    def below_another(i: int) -> bool:
        """Is this line the first one below the heading of an item nobody has asked about? Then “**Keep.** Murky Loop is better for now” is a reason"""
        k = line_before.get(i, 0)
        return k < i and (headings.get(k) == {} or not begins[k] and re.match(rf"(?:{_BULLET}\s*)?\*\*|\s*(?:\d{{1,2}}[.)]\s)?\w", lines[k]) is not None and (_OLD.match(clean[k]) is not None or any(another(k, x) for x in alone)))

    def enumeration(n: str, sure: bool) -> str | None:
        """“**Discard:** Murky Loop (weak), Old Rag”. Not sure: “**Equip:** Murky Loop has less Life”, that can be the reason for an item nobody has asked about"""
        each = "|".join(rx.values())
        some = rf"[\s*“„”\"'`_]*(?:(?:{each})[\s*“„”\"'`_,，、;；&/+]*)+"
        joined = rf"{some}(?:\b(?:and|und|sowie|et|y|e|и|ve|และ|및)\b|[と和與와과])[\s*“„”\"'`_]*{rx[n]}|{some}(?<=[,，、;；&/+\s*“„”\"'`_]){rx[n]}[\s*”\"'`_]*{_THEY}"  # “Murky Loop, Old Rag and Doom Hold have no Life”
        for i, z in enumerate(lines):
            said = list(_VERDICT.finditer(z))
            if i in used or not said or not re.fullmatch(_SIGNS, z[:said[0].start()]):
                continue
            for t, end in zip(said, [*(x.start() for x in said[1:]), len(z)]):
                bold, rest = opened(t[0]), opened(re.match(r"\W*[^|]*" if z.lstrip().startswith("|") else ".*", z[t.end():end])[0]).lstrip(" –—→-")  # “**Weg:** (alle ohne Sockel) Trübring (schwach), Wankgürtel”
                if not rest.strip(" :：.。") and end == len(z) and i + 1 < len(lines) and not foreign(n, bold):  # not below “**Buy: Storm Crown**”
                    said_more, rest = rest, clean[i + 1]  # the names only come in the next line
                    if not re.fullmatch(rf"\*\*\s*(?:{_WORDS})\s*\*\*|.*[:：]\W*", bold + said_more, re.I) and not only_names(rest):
                        continue  # “**Keep: your old ring**” and then a sentence
                    if re.match(_BULLET, rest):
                        if not any(re.match(rf"{_BULLET}\s*(?:\*\*)?{x}", rest) for x in rx.values()):
                            continue  # “- Worse than the Murky Loop, Pallid Robe: …” is a reason, not a list of names
                        # “- Murky Loop: Pallid Robe is better”, “- Murky Loop – …”, “- Murky Loop, no Life, …”: there the reason begins
                        rest = re.split(rf"[:：→]|\s[–—-]+\s|[,;，、；](?!\s*(?:(?:and|und|sowie|et|y|e|и|ve|และ)\s+)?[*“„\"'`_]*(?:{'|'.join(rx.values())}))", rest)[0]
                first = "(?!)" if below_another(i) else "^"
                if sure and first == "^" or i and re.match(r"\s*(?:\d{1,2}[.)]\s)?\*\*[^*:：]+\*\*", lines[i - 1]) and not verdict_in(clean[i - 1]):
                    first = rf"^(?=[\s*“„\"'`_]*{rx[n]}{_LISTED_SOMEHOW.pattern})"  # a sentence below “**Hassgesang** – Stiefel”, “**Anlegen**” is a reason
                if re.match(joined, rest) or re.search(rf"(?:(?P<first>{first})|(?:^|[:,;·•|/&+：，、；]|\b(?:and|und|sowie|et|y|e|и|ve|และ)\b|[と和與와과]))\s*[*“„\"'`_]*{rx[n]}"
                             rf"(?(first)|(?=[*”“\"'`_]*{_LISTED_SOMEHOW.pattern}))"  # “Doom Hold – no Life, Hate Song is better”: the second one is a reason
                             rf"|\.\s*[*“„\"'`_]*{rx[n]}(?=[\s*]*(?:[^\w\s]|$))", rest.strip()):  # “…, Old Rag. Storm Crown is your only upgrade”
                    return _verdict(t[1])
        return None

    def sentence(n: str) -> str | None:
        """“Take it: **Equip** Storm Crown right away”"""
        for i, z in enumerate(lines):
            for t in re.finditer(rf"\*\*\s*({_WORDS})([^*\n.。]*\*\*)?({_TO}){rx[n]}", z, re.I):
                if i not in used and "|" not in t[3] and not (below_another(i) and re.search(r"[^\w\s]", t[3])) and not _NOT.search(z[:t.start()][-80:]):
                    return _verdict(t[1])
        return None

    headings, used, first_used = {i: {} for i, z in enumerate(lines) if z.lstrip().startswith("#")}, set(), {}
    block = [0] * len(lines)  # where the paragraph of a line begins
    for i in range(1, len(lines)):
        block[i] = block[i - 1] if lines[i - 1].strip() else i
    for i in headings:
        there = [n for n in names if re.search(rx[n], lines[i])]
        headings[i] = {n: h for n in there if (h := heading(n, lines[i], there)) is not None}
    reasons = _reasons(lines, list(rx.values()))
    rows = [i for i, z in enumerate(lines) if z.strip()]
    line_before, line_after = dict(zip(rows, [*rows[:1], *rows])), dict(zip(rows, rows[1:]))  # the next one with something in it
    begins = [begins_with(z) for z in lines]
    no_items = lists_of_reasons()
    placed, below_one = collections.Counter(), False  # how often there is a verdict above or below that line, not in a ranking
    for i, k in zip(rows, [*rows[1:], -1]):
        if begins[i]:
            placed[begins[i]] += bool(item_alone(i) or only_names(lines[i])) and (below_one or not (i and begins[i - 1]) and k > 0 and bool(verdict_in(clean[k])))
        else:
            below_one = only(i) is not None or i in headings and bool(verdict_in(clean[i]))  # below “**Equip** – +72 Life” there are only reasons
    alone, over = {}, {}
    over = verdicts_over()
    alone, listed, from_list, doubtful = names_alone()
    headings.update({i: {n: ""} for i, n in alone.items()})
    reasons_of = {k: h for i, h in headings.items() for n in h for k in below(i, n)}
    said, sections = {}, {}
    for n in names:
        found = [(0, h[n], i, None) if h[n] else in_section(n, i) for i, h in headings.items() if n in h]
        rank, says, i, k = min(found, key=lambda x: x[0], default=(5, None, None, None))
        if rank > 1 and i is not None and i not in alone and (v := inherited(i)):
            rank, says, k = 1, v, None
        if k is not None:
            use(k)
        said[n], sections[n] = (rank, says), "" if i is None else "\n".join(lines[k] for k in (i, *below(i, n))).strip()
    own = dict.fromkeys(n for n in names if said[n][0] > 2)
    for i, n in ((i, n) for i in range(len(lines)) if i not in headings for n in own):  # line by line: “used” grows with the text
        own[n] = own[n] or own_verdict(n, i)
    for_all = [t for i, z in enumerate(lines) if i not in used and (t := FOR_ALL.match(z))]  # after “**Run:** all waystones” nobody knows what “everything else” is
    others = _verdict(for_all[0][1]) if for_all and all(t[2] is not None for t in for_all) else None
    # “**Discard:** all seven” of seven items: nobody is left out, also if there is more about them below, without a verdict (“Closest calls: …”)
    number = re.search(r"\d+|[^\W\d_]+$", for_all[0][2].strip()) if others and len(for_all) == 1 and not for_all[0]["rest"] else None
    everyone = number and (int(number[0]) if number[0].isdigit() else _COUNT.get(number[0].lower())) == len(names)
    # Whom a line is about: the items in the heading above, or the one whose name it begins with, and then the reasons below it
    about, section_of = [], None
    for i, z in enumerate(lines):
        if i in headings or z.startswith("---"):
            section_of = now = set(headings.get(i, ()))
        elif section_of and i not in used and _VERDICT.match(z) and not lines[i - 1].strip():
            section_of = now = set()  # “**Craft:** …” after the section of an item: a list of others
        elif not section_of:
            now = {n for n in names if re.match(rf"{_SIGNS}{rx[n]}", z)} or (now if about and re.match(_BULLET, z) else set())
        about.append(now)
    the_rest = next((i for i, z in enumerate(lines) if others and for_the_rest(z)), len(lines))

    def tip(n: str, i: int, z: str) -> bool:
        """Below “**Discard:** all others”: “Salvage the Murky Loop, it has quality”. It is still one of them, unless there is another verdict in that line, or it
        says in other words that you should keep it."""
        if i <= the_rest:
            return False
        said = re.sub("|".join(rx.values()), "", lines[i])  # a “Doom Hold” is no “hold”
        loses = re.search(rf"{rx[n]}[^.,;:!?，。；]*?{_WORSE}", lines[i], re.I) or not re.search(_WORSE, said, re.I) and re.search(rf"{_THAN}[^.,;:!?，。；]*?{rx[n]}|{rx[n]}[\s*”“\"']*{_THAN_IT}", lines[i], re.I)
        return (bool(_RID.search(said) or loses) and not _KEPT.search(said) and not _NEGATED.search(said)
                and all(_verdict(t[1]) == others for t in re.finditer(rf"(?<![\w-])({_WORDS})", z, re.I)))

    out = {}
    for n in names:
        rank, says = said[n]
        # Named somewhere, and not only compared with another one: something is said about it, only not what. So it is not one of the “others”
        unclear = any((not about[i] or n in about[i]) and re.search(rx[n], z) and not FOR_ALL.match(z) and not tip(n, i, z) for i, z in enumerate(clean))
        elsewhere = rank > 2 and (own[n] or enumeration(n, True) or from_list.get(n) or n not in doubtful and verdict_from_list(text, n, rx[n], [rx[m] for m in names if m != n], used)
                                  or enumeration(n, False) or sentence(n))
        out[n] = elsewhere or says or (None if unclear and not everyone else others)
    return out, sections


def suitability_test(system_check: str, instruction: str, test_image: Path, folder: Path) -> dict:
    """Six tasks for the selected model. The result is saved per model."""
    know_context()
    a, m = provider(), model()
    points: list[dict] = []
    limit = limit_chars() or 60_000
    context = _test_context(min(int(limit * .62), 45_000))
    names, word = list(_SOLUTION), translation.word

    def task(name: str, check_it) -> None:
        PROGRESS.update(text=f"Task {len(points) + 1} of 6: {name}", percent=round(100 * len(points) / 6))
        start = time.monotonic()
        try:
            ok, detail = check_it()
        except AiError as e:
            ok, detail = False, str(e)
        points.append({"name": name, "ok": bool(ok), "detail": str(detail)[:240], "seconds": round(time.monotonic() - start)})

    def question(text: str, system: str = system_check, **kw) -> str:
        return ask(text, system, folder, **kw)["answer"]

    def as_json(t: str) -> dict:
        x = re.search(r"\{.*\}", t, re.S)
        try:
            return json.loads(x.group(0)) if x else {}
        except json.JSONDecodeError:
            return {}

    def clean_data():
        t = question("Text: “Level 40, Life 890, Mana 367, Energy Shield 86, Spirit 30, Fire 75 (83), Chaos 0 (-12)”. The value in brackets is the uncapped one.\n"
                     'Answer only with JSON: {"life": 0, "mana": 0, "es": 0, "spirit": 0, "fire_uncapped": 0, "chaos_uncapped": 0}',
                     "You read values from a text and answer only with JSON.", json_answer=True)
        expected = {"life": 890, "mana": 367, "es": 86, "spirit": 30, "fire_uncapped": 83, "chaos_uncapped": -12}
        actual = as_json(t)
        return actual == expected, "all values correct" if actual == expected else f"delivered: {json.dumps(actual, ensure_ascii=False) if actual else t[:120]}"

    def app_numbers():
        t = question(f"{context}\n\n{_TEST_ITEMS}\n\n# Question\nWhat is the capped value of the Lightning Resistance in Act 4 if the player equips the "
                     "Murky Loop? Answer only with the number.")
        z = re.findall(r"\d+", t)
        return z[:1] == ["44"] and len(z) <= 2, f"expected 44, delivered: {t[:80]}"

    first: dict = {}

    def rate() -> dict:
        if not limit_chars():
            return read_verdicts(question(f"{context}\n\n{instruction}\n{_TEST_ITEMS}"), names)
        out = {}  # as in the real check: local models get every item separately
        for n, b in zip(names, re.split(r"\n\n(?=## Item )", _TEST_ITEMS)):
            t = _VERDICT.search(question(f"{context}\n\n{instruction}\n{single(b)}"))
            out[n] = _verdict(t.group(1)) if t else None
        return out

    def verdicts():
        first.update(rate())
        errors = [f"{n}: {word(first[n] or 'no verdict')} {word('instead of')} {word(expected[0])}" for n, expected in _SOLUTION.items() if first[n] not in expected]
        return not errors, "all six correct" if not errors else f"{len(errors)} of {len(names)} wrong: " + ", ".join(errors)

    def same_verdicts():
        if not any(first.values()):
            return False, "cannot be checked without the first verdicts"
        z = rate()
        different = [f"{n}: {word(first[n] or 'no verdict')} → {word(z[n] or 'no verdict')}" for n in names if z[n] != first[n]]
        return not different, "same verdicts twice" if not different else "different: " + ", ".join(different)

    def long_text():
        t = question(f"{context}\n\n# Question\nWhat is the password of this save? Answer only with the password.")
        return "obsidian-47" in t.lower().replace(" ", ""), f"{len(context) // 1000}k characters, delivered: {t[:60]}"

    def read_image():
        expected = {"life": 1284, "mana": 517, "fire": 68, "cold": 75, "lightning": 43}
        target = folder / "images" / "_ai_test.png"
        target.parent.mkdir(exist_ok=True)
        shutil.copy2(test_image, target)
        try:
            t = question('The picture shows five labelled numbers. Answer only with JSON: {"life": 0, "mana": 0, "fire": 0, "cold": 0, "lightning": 0}',
                         "You read values from a picture and answer only with JSON.", image=target, json_answer=True)
        finally:
            target.unlink(missing_ok=True)
        actual = as_json(t)
        return actual == expected, "all numbers correct" if actual == expected else f"delivered: {json.dumps(actual, ensure_ascii=False) if actual else t[:120]}"

    for name, f in (("Clean data", clean_data), ("Use the app’s numbers", app_numbers), ("Verdicts according to the rules", verdicts),
                    ("Same question, same verdict", same_verdicts), ("Long text without loss", long_text), ("Read an image", read_image)):
        task(name, f)
    result = {"time": time.strftime("%Y-%m-%d %H:%M"), "passed": sum(p["ok"] for p in points), "total": len(points),
              "seconds": sum(p["seconds"] for p in points), "points": points, "context": room() if limit_chars() else None}
    with _LOCK:
        tests = dict(_ai_settings().get("tests") or {})
        tests[f"{a}/{m}|{TEST_VERSION}|{translation.answer_code()}"] = result  # a separate result per language
        save_settings(tests=dict(list(tests.items())[-30:]))
    return result
