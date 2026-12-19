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
import ctypes
import ctypes.wintypes as wt
import functools
import ipaddress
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
CLAUDE_MODELS = {"claude-opus-5-5": "Opus 5.5 (gründlich)", "claude-sonnet-5-5": "Sonnet 5.5 (schneller)",
                 "claude-haiku-5-5": "Haiku 5.5 (am schnellsten)"}
CLAUDE_DEFAULT, CLAUDE_EFFORT = "claude-opus-5-5", "xhigh"
TESTED_LANGUAGES = {"de", "en"}
TESTED = {("claude", "claude-opus-5-5")}  # the interface shows everything else as experimental

# extras: settings that not every model knows. If the service refuses one, the app leaves it out and remembers that.
PROVIDERS = {
    "claude": {"name": "Claude (Claude Code)", "kind": "claude", "note": "Nutzt deine Anmeldung in Claude Code, kein Schlüssel nötig."},
    "openai": {"name": "ChatGPT (Abo)", "kind": "subscription"},
    "gemini": {"name": "Google Gemini (Abo)", "kind": "subscription"},
    "mistral": {"name": "Mistral (Abo)", "kind": "subscription"},
    "openrouter": {"name": "OpenRouter (viele Modelle)", "kind": "openai", "url": "https://openrouter.ai/api/v1",
                   "page": "https://openrouter.ai/settings/keys", "length": "max_tokens", "extras": {"temperature": 0, "seed": 1}},
    "ollama": {"name": "Ollama (lokal)", "kind": "ollama", "note": "Kostenlose KI auf deinem eigenen PC."},
    "own": {"name": "Eigener Server (z. B. LM Studio)", "kind": "openai", "url": "http://127.0.0.1:1234/v1", "length": "max_tokens",
                "extras": {"temperature": 0, "seed": 1}, "key_optional": True,
                "note": "Jeder Server mit OpenAI-kompatibler Schnittstelle: LM Studio, llama.cpp, vLLM …"},
}
CONTEXT_STEPS = (16384, 24576, 32768, 65536)
CONTEXT_DEFAULT = 16384     # local models: a compromise between room and graphics memory
ANSWER_TOKENS = 3000         # room for the answer of local models
CHARS_PER_TOKEN = 2.7       # a careful estimate for German with English item texts
MIN_PARAMETER, MIN_VRAM = 16, 16  # billions of parameters and GB of graphics memory: below this the app gives an explicit warning
RECOMMENDED = [  # Ollama models that also read images, with the download size according to the Ollama library
    ("qwen3.5:9b", "6,6 GB", "im Test das bessere, begründet aber teils falsch"),
    ("qwen3.5:4b", "3,3 GB", "schneller, urteilt aber oft falsch")]
NOT_A_TEXT_MODEL = re.compile(r"embed|tts|whisper|audio|realtime|transcri|moderation|dall-e|image|imagen|veo|lyria|sora|video|ocr|"
                              r"babbage|davinci|instruct|computer-use|robotics|live|aqa", re.I)

settings_file = lambda: Path("armory-settings.json")  # noqa: E731 - set by server.py
_LOCK = threading.RLock()
_UNKNOWN: dict[tuple, set] = {}   # (provider, model) -> extras that the service refused
_OLLAMA_INFO: dict[str, dict] = {}
_OLLAMA_PROCESS: subprocess.Popen | None = None
PROGRESS: dict = {}                     # progress of download and suitability test for the interface


# --- Settings -----------------------------------------------------------------------------------------

def _read() -> dict:
    try:
        return json.loads(settings_file().read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _write(d: dict) -> None:
    p = settings_file()
    tmp = p.with_suffix(".new")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(p)


def save_settings(**kw) -> None:
    with _LOCK:
        d = _read()
        d["ai"] = {**(d.get("ai") or {}), **kw}
        _write(d)


def _ai_settings() -> dict:
    return _read().get("ai") or {}


def provider() -> str:
    a = _ai_settings().get("provider")
    return a if a in PROVIDERS else "claude"


def model(a: str | None = None) -> str:
    a = a or provider()
    m = (_ai_settings().get("models") or {}).get(a) or (_read().get("model") if a == "claude" else "") or ""
    if a == "claude":
        return m if m in CLAUDE_MODELS else CLAUDE_DEFAULT
    return m or (ai_accounts.MODELS[a][0] if a == "mistral" else "")  # Vibe only has one fixed model


def set_model(a: str, m: str) -> None:
    if a not in PROVIDERS:
        raise AiError("Unbekannter Anbieter.")
    if a == "claude" and m not in CLAUDE_MODELS:
        raise AiError("Unbekanntes Modell.")
    if not re.fullmatch(r"[\w./:@\-+~ ]{1,160}", m or ""):
        raise AiError("Der Modellname enthält ungültige Zeichen.")
    with _LOCK:
        save_settings(models={**(_ai_settings().get("models") or {}), a: m.strip()})


def address(a: str) -> str:
    return ((_ai_settings().get("own_url") if a == "own" else None) or PROVIDERS[a].get("url") or "").rstrip("/")


def set_address(url: str) -> None:
    t = urllib.parse.urlsplit((url or "").strip().rstrip("/"))
    if t.scheme not in ("http", "https") or not t.hostname or t.username or t.password:
        raise AiError("Die Adresse muss mit http:// oder https:// beginnen, z. B. http://127.0.0.1:1234/v1.")
    save_settings(own_url=urllib.parse.urlunsplit((t.scheme, t.netloc, t.path, "", "")))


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
        number = f"{p:g}".replace(".", ",")
        reasons.append(f"{m} ist mit {number}B zu klein.")
    host = urllib.parse.urlsplit(ollama_url() if a == "ollama" else address(a)).hostname
    g = graphics_card() if host in ("127.0.0.1", "localhost", "::1") else None
    if g and g["gb"] < MIN_VRAM:
        reasons.append(f"Deine Grafikkarte ({g['name']}) hat {g['gb']} GB Speicher, für {MIN_PARAMETER}B neben dem Spiel sind etwa {MIN_VRAM} GB nötig.")
    return {"min": MIN_PARAMETER, "vram": MIN_VRAM, "reasons": reasons}


def context_length() -> int:
    k = _ai_settings().get("context")
    return k if k in CONTEXT_STEPS else CONTEXT_DEFAULT


def limit_chars() -> int | None:
    """Maximum length of a request. None = no need to shorten it (large services)."""
    if provider() in ("ollama", "own"):
        return int((context_length() - ANSWER_TOKENS) * CHARS_PER_TOKEN)
    return None


# --- Keys (Windows data protection API) ---------------------------------------------------------------------

class _Blob(ctypes.Structure):
    _fields_ = [("n", wt.DWORD), ("p", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    if os.name != "nt":
        raise AiError("Schlüssel lassen sich nur unter Windows sicher speichern.")
    c, k = ctypes.WinDLL("crypt32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    k.LocalFree.argtypes = [ctypes.c_void_p]
    buffer = ctypes.create_string_buffer(data, len(data))
    source, out = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), _Blob()
    f = c.CryptProtectData if protect else c.CryptUnprotectData
    if not f(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(out)):  # 1 = do not show a prompt
        raise AiError("Der gespeicherte Schlüssel lässt sich mit diesem Windows-Konto nicht lesen. Bitte neu eingeben.")
    try:
        return ctypes.string_at(out.p, out.n)
    finally:
        k.LocalFree(ctypes.cast(out.p, ctypes.c_void_p))


def _key_file() -> dict:
    try:
        d = json.loads(KEY_FILE.read_text(encoding="utf-8"))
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
        raise AiError("Dieser Anbieter braucht keinen Schlüssel.")
    value = (value or "").strip()
    if value and not re.fullmatch(r"[\x21-\x7e]{8,400}", value):
        raise AiError("Das sieht nicht nach einem API-Schlüssel aus.")
    with _LOCK:
        d = _key_file()
        if value:
            d[a] = base64.b64encode(_dpapi(value.encode("utf-8"), True)).decode("ascii")
        else:
            d.pop(a, None)
        KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = KEY_FILE.with_suffix(".new")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        tmp.replace(KEY_FILE)


# --- Network -------------------------------------------------------------------------------------------------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Do not follow redirects: otherwise the key would go to another address as well."""

    def redirect_request(self, *a, **k):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _json(url: str, data: dict | None = None, key: str = "", timeout: float = 30) -> dict:
    header = {"User-Agent": UA, "Accept": "application/json"}
    if key:
        header["Authorization"] = "Bearer " + key
    raw = None
    if data is not None:
        raw, header["Content-Type"] = json.dumps(data).encode("utf-8"), "application/json"
    with _OPENER.open(urllib.request.Request(url, data=raw, headers=header), timeout=timeout) as r:
        return json.loads(r.read())


def _error_text(e: urllib.error.HTTPError, key: str = "") -> str:
    """Message of the service, without the key."""
    try:
        t = e.read(20_000).decode("utf-8", "replace")
    except OSError:
        t = ""
    try:
        j = json.loads(t)
        j = j[0] if isinstance(j, list) and j else j
        f = j.get("error") or j.get("detail") or j.get("message") or ""
        t = f.get("message") or json.dumps(f) if isinstance(f, dict) else f if isinstance(f, str) else json.dumps(f)
    except (json.JSONDecodeError, AttributeError):
        t = re.sub(r"<[^>]+>", " ", t)
    if key:
        t = t.replace(key, "•••")
    return re.sub(r"(sk|key|AIza)[-_\w*]{12,}", "•••", re.sub(r"\s+", " ", t)).strip()[:300]


def _explain(a: str, code: int, text: str) -> str:
    name = PROVIDERS[a]["name"]
    if code in (401, 403) or (code in (400, 404) and re.search(r"api key|credential|requested entity was not found", text, re.I)):
        return f"{name} lehnt den API-Schlüssel ab oder er hat keine Berechtigung. ({text or code})"
    if code == 404:
        return f"{name} kennt dieses Modell nicht. Bitte in den KI-Einstellungen ein anderes wählen. ({text or code})"
    if code == 402 or re.search(r"quota|billing|credit|insufficient", text, re.I):
        return f"Bei {name} ist kein Guthaben oder Kontingent mehr frei. ({text or code})"
    if code == 429:
        return f"{name} bremst gerade (zu viele Anfragen). Bitte in einer Minute noch einmal. ({text or code})"
    if code == 413 or re.search(r"context.{0,20}(length|window)|too (long|large)|maximum.{0,20}tokens", text, re.I):
        return f"Die Anfrage ist für dieses Modell zu lang. ({text or code})"
    if code >= 500:
        return f"{name} hat gerade eine Störung. ({text or code})"
    return f"{name} meldet Fehler {code}: {text}"


def _not_reachable(a: str, e: Exception) -> AiError:
    if isinstance(getattr(e, "reason", e), TimeoutError):
        return AiError(f"{PROVIDERS[a]['name']} hat nicht rechtzeitig geantwortet.")
    if a == "ollama":
        return AiError("Ollama läuft nicht. In den KI-Einstellungen auf „Ollama starten“ klicken.")
    return AiError(f"{PROVIDERS[a]['name']} ist nicht erreichbar" + (f" ({address(a)}). Läuft der Server?" if a == "own" else ". Besteht eine Internetverbindung?"))


# --- Asking ------------------------------------------------------------------------------------------------------

def _without_reasoning(t: str) -> str:
    """Some open models write their reasoning into the answer."""
    return re.sub(r"^.*?</think>", "", re.sub(r"<think>.*?</think>", "", t or "", flags=re.S), flags=re.S).strip()


def claude_exe() -> str:
    return shutil.which("claude") or str(Path.home() / ".local" / "bin" / "claude.exe")


def _claude(prompt: str, system: str, image: Path | None, timeout: int, folder: Path, json_answer: bool) -> dict:
    m = model("claude")
    if image:
        prompt = f"Lies die Bilddatei {image.relative_to(folder).as_posix()} mit dem Read-Werkzeug.\n{prompt}"
    cmd = [claude_exe(), "-p", "--output-format", "json", "--no-session-persistence", "--model", m, "--effort", CLAUDE_EFFORT,
           "--tools", "Read" if image else "", "--append-system-prompt", system]
    try:
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, cwd=str(folder), env=ai_accounts.environment(), creationflags=NO_WINDOW)
    except FileNotFoundError:
        raise AiError("Claude Code ist auf diesem PC nicht installiert. Im Berater unter „KI“ kannst du einen anderen Anbieter wählen.")
    except subprocess.TimeoutExpired:
        raise AiError(f"Claude hat nach {timeout} s nicht geantwortet.")
    try:
        j = json.loads(r.stdout)
    except json.JSONDecodeError:
        raise AiError((r.stderr or r.stdout or "keine Ausgabe").strip()[:600])
    if j.get("is_error"):
        raise AiError(str(j.get("result") or j.get("subtype") or "Fehler"))
    return {"answer": j.get("result", ""), "costs": j.get("total_cost_usd"), "duration_ms": j.get("duration_ms")}


def _image_b64(image: Path) -> tuple[str, str]:
    raw = image.read_bytes()
    return base64.b64encode(raw).decode("ascii"), "image/jpeg" if raw[:2] == b"\xff\xd8" else "image/webp" if raw[8:12] == b"WEBP" else "image/png"


def _openai(a: str, prompt: str, system: str, image: Path | None, timeout: int, json_answer: bool) -> dict:
    on, m, key = PROVIDERS[a], model(a), api_key(a)
    if not m:
        raise AiError(f"Für {on['name']} ist noch kein Modell gewählt (Berater → KI).")
    if not key and not on.get("key_optional"):
        raise AiError(f"Für {on['name']} fehlt der API-Schlüssel (Berater → KI).")
    content: object = prompt
    if image:
        data, type_ = _image_b64(image)
        content = [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": f"data:{type_};base64,{data}"}}]
    body = {"model": m, "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}]}
    extras = {on["length"]: ANSWER_TOKENS if a == "own" else 16000, **on["extras"]}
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
            raise AiError(f"{on['name']} hat keine gültige Antwort geschickt.") from None
    w = (j.get("choices") or [{}])[0]
    if w.get("error") or j.get("error"):
        f = w.get("error") or j["error"]
        raise AiError(f"{on['name']}: {str(f.get('message') if isinstance(f, dict) else f)[:300]}")
    t = (w.get("message") or {}).get("content") or ""
    if isinstance(t, list):  # some services separate reasoning and text
        t = "".join(x.get("text") or "" for x in t if isinstance(x, dict) and x.get("type") == "text")
    t = _without_reasoning(t)
    if w.get("finish_reason") == "content_filter":
        raise AiError(f"{on['name']} hat die Antwort durch seinen Inhaltsfilter blockiert.")
    if not t:
        raise AiError(f"{on['name']} hat eine leere Antwort geschickt" + (" (die Überlegungen haben den ganzen Platz verbraucht)." if w.get("finish_reason") == "length" else "."))
    u = j.get("usage") or {}
    return {"answer": t + (f"\n\n_({translation.word('Antwort wurde wegen der Längengrenze abgeschnitten.')})_" if w.get("finish_reason") == "length" else ""),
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
        lang = next((v for k, v in (j.get("model_info") or {}).items() if k.endswith(".context_length")), None)
        g = re.fullmatch(r"([\d.]+)([MBT])", str((j.get("details") or {}).get("parameter_size") or ""))
        _OLLAMA_INFO[m] = {"capabilities": j.get("capabilities") or [], "context": lang,
                           "size": float(g.group(1)) * {"M": .001, "B": 1, "T": 1000}[g.group(2)] if g else None}
    return _OLLAMA_INFO[m]


def _ollama(prompt: str, system: str, image: Path | None, timeout: int, json_answer: bool) -> dict:
    m = model("ollama")
    if not m:
        raise AiError("Für Ollama ist noch kein Modell gewählt (Berater → KI).")
    try:
        info = ollama_info(m)
        if image and "vision" not in info["capabilities"]:
            raise AiError(f"{m} kann keine Bilder lesen. Bitte ein Modell mit Bilderkennung wählen, z. B. {RECOMMENDED[0][0]}.")
        ctx = min(context_length(), info["context"] or context_length())
        question = {"role": "user", "content": prompt}
        if image:
            question["images"] = [_image_b64(image)[0]]
        body = {"model": m, "messages": [{"role": "system", "content": system}, question], "stream": False, "keep_alive": "60s",
                "options": {"num_ctx": ctx, "num_predict": ANSWER_TOKENS, "temperature": 0, "seed": 1}}
        if "thinking" in info["capabilities"]:
            body["think"] = False  # measured: takes 30 times as long, and then there is mostly not enough room left for the answer
        if json_answer:
            body["format"] = "json"
        j = _json(ollama_url() + "/api/chat", body, timeout=max(timeout, 900))
    except urllib.error.HTTPError as e:
        text = _error_text(e)
        raise AiError(f"Ollama kennt „{m}“ nicht. Bitte in den KI-Einstellungen laden." if e.code == 404 else f"Ollama: {text or e.code}") from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise _not_reachable("ollama", e) from None
    if (j.get("prompt_eval_count") or 0) >= ctx - 1:
        raise AiError(f"Die Anfrage passt nicht in die Kontextlänge ({ctx} Token), das Ergebnis wäre unzuverlässig.")
    t = _without_reasoning((j.get("message") or {}).get("content") or "")
    if not t:
        raise AiError(f"{m} hat eine leere Antwort geschickt.")
    return {"answer": t + (f"\n\n_({translation.word('Antwort wurde wegen der Längengrenze abgeschnitten.')})_" if j.get("done_reason") == "length" else ""),
            "costs": None, "duration_ms": round((j.get("total_duration") or 0) / 1e6),
            "token": [j.get("prompt_eval_count"), j.get("eval_count")]}


def display_name(a: str | None = None) -> str:
    a = a or provider()
    m = model(a)
    return CLAUDE_MODELS[m].split(" (")[0] if a == "claude" else m or PROVIDERS[a]["name"]


def ask(prompt: str, system: str, folder: Path, image: Path | None = None, timeout: int = 300, json_answer: bool = False) -> dict:
    """A question to the selected provider: {"answer", "costs", "duration_ms", "model", "provider"}."""
    prompt, system = translation.to_ai(prompt, system)  # language of the answer, unchanged in German
    a = provider()
    kind, limit = PROVIDERS[a]["kind"], limit_chars()
    if limit and len(prompt) + len(system) > limit + ANSWER_TOKENS / 2 * CHARS_PER_TOKEN:
        raise AiError(f"Die Anfrage ist für die eingestellte Kontextlänge ({context_length()} Token) zu lang. Im Berater unter „KI“ lässt sie sich erhöhen.")
    r = (_claude(prompt, system, image, timeout, folder, json_answer) if kind == "claude" else
         ai_accounts.ask(a, model(a), prompt, system, image, max(timeout, 600)) if kind == "subscription" else
         _ollama(prompt, system, image, timeout, json_answer) if kind == "ollama" else
         _openai(a, prompt, system, image, max(timeout, 900) if is_local(a) else timeout, json_answer))
    return {**r, "model": display_name(a), "provider": a}


# --- Models and status for the interface -----------------------------------------------------------------------------

def models(a: str) -> list[dict]:
    """Available text models: [{"id", "name", "image": True/False/None, "info"}]."""
    on = PROVIDERS.get(a)
    if not on:
        raise AiError("Unbekannter Anbieter.")
    if a == "claude":
        return [{"id": k, "name": v, "image": True, "info": ""} for k, v in CLAUDE_MODELS.items()]
    if on["kind"] == "subscription":
        return ai_accounts.models(a)
    key = api_key(a) if on["kind"] == "openai" else ""
    try:
        if a == "ollama":
            out = []
            for x in _json(ollama_url() + "/api/tags", timeout=10).get("models", [])[:40]:
                capable = ollama_info(x["name"])["capabilities"]
                if "completion" in capable or not capable:
                    out.append({"id": x["name"], "name": x["name"], "image": "vision" in capable,
                                "info": f"{(x.get('details') or {}).get('parameter_size', '')} · {x.get('size', 0) / 1e9:.1f} GB".replace(".", ",")})
            return out
        if not key and not on.get("key_optional") and a != "openrouter":
            raise AiError(f"Für {on['name']} fehlt der API-Schlüssel.")
        j = _json(address(a) + "/models", key=key, timeout=25)
    except urllib.error.HTTPError as e:
        raise AiError(_explain(a, e.code, _error_text(e, key))) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise _not_reachable(a, e) from None
    except json.JSONDecodeError:
        raise AiError(f"{on['name']} hat keine Modellliste geschickt.") from None
    out = []
    for x in j.get("data") or []:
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
            info.append(f"{round(length / 1000)}k Kontext")
        try:
            p = x.get("pricing") or {}
            if p.get("prompt") is not None:
                info.append("kostenlos" if float(p["prompt"]) == 0 == float(p.get("completion") or 0)
                            else f"${float(p['prompt']) * 1e6:.2f} / ${float(p.get('completion') or 0) * 1e6:.2f} je Mio. Token")
        except (TypeError, ValueError):
            pass
        out.append({"id": i, "name": x.get("name") or i, "image": image, "info": " · ".join(info)})
    return sorted({m["id"]: m for m in out}.values(), key=lambda m: m["id"].lower())


def not_ready(a: str | None = None) -> str | None:
    """None if the provider looks ready, otherwise what is still missing."""
    a = a or provider()
    if a == "claude":
        return None if Path(claude_exe()).exists() or shutil.which("claude") else "Claude Code ist nicht installiert."
    if PROVIDERS[a]["kind"] == "subscription" and (what := ai_accounts.missing(a)):
        return what
    if PROVIDERS[a]["kind"] == "openai" and not PROVIDERS[a].get("key_optional") and a not in _key_file():
        return "API-Schlüssel fehlt."
    return None if model(a) else "Modell noch nicht gewählt."


def ollama_status() -> dict:
    exe = shutil.which("ollama") or str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe")
    try:
        v = _json(ollama_url() + "/api/version", timeout=1.5).get("version")
    except (OSError, ValueError):
        v = None
    return {"installed": Path(exe).is_file(), "running": bool(v), "version": v, "recommended": [dict(zip(("id", "size", "info"), e)) for e in RECOMMENDED]}


def start_ollama() -> dict:
    """Starts Ollama invisibly. Started by the app means: it also ends with the app."""
    global _OLLAMA_PROCESS
    if ollama_status()["running"]:
        return ollama_status()
    exe = shutil.which("ollama") or str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe")
    if not Path(exe).is_file():
        raise AiError("Ollama ist nicht installiert. Es gibt es kostenlos auf ollama.com.")
    _OLLAMA_PROCESS = subprocess.Popen([exe, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    end = time.monotonic() + 20
    while time.monotonic() < end:
        if ollama_status()["running"]:
            return ollama_status()
        if _OLLAMA_PROCESS.poll() is not None:
            break
        time.sleep(.3)
    raise AiError("Ollama ließ sich nicht starten.")


@atexit.register
def stop_ollama() -> None:
    if _OLLAMA_PROCESS and _OLLAMA_PROCESS.poll() is None:
        _OLLAMA_PROCESS.terminate()


def pull_ollama(m: str) -> None:
    """Downloads a model (runs in the background, progress in PROGRESS)."""
    if not re.fullmatch(r"[\w./:\-]{2,120}", m or ""):
        raise AiError("Ungültiger Modellname.")
    if PROGRESS.get("running"):
        raise AiError("Es läuft schon ein Download oder Test.")
    if not ollama_status()["running"]:
        start_ollama()
    PROGRESS.clear()
    PROGRESS.update(running=True, kind="download", text=f"{m} wird vorbereitet", percent=0)

    def run() -> None:
        try:
            req = urllib.request.Request(ollama_url() + "/api/pull", data=json.dumps({"model": m}).encode(), headers={"Content-Type": "application/json", "User-Agent": UA})
            parts: dict = {}
            with _OPENER.open(req, timeout=600) as r:
                for line in r:
                    x = json.loads(line)
                    if x.get("error"):
                        raise AiError(str(x["error"])[:300])
                    if x.get("total"):
                        parts[x.get("digest")] = (x.get("completed") or 0, x["total"])
                        finished, whole = (sum(t[i] for t in parts.values()) for i in (0, 1))
                        PROGRESS.update(text=f"{m}: {finished / 1e9:.1f} von {whole / 1e9:.1f} GB".replace(".", ","), percent=round(100 * finished / whole))
            _OLLAMA_INFO.pop(m, None)
            set_model("ollama", m)
            PROGRESS.update(running=False, text=f"{m} ist bereit.", percent=100)
        except Exception as e:  # noqa: BLE001 - the message goes to the interface
            PROGRESS.update(running=False, error=f"Download fehlgeschlagen: {e}"[:300])
    threading.Thread(target=run, daemon=True).start()


def tested() -> bool:
    return (provider(), model()) in TESTED and translation.code() in TESTED_LANGUAGES


def overview() -> dict:
    """Everything for the settings. Keys only as “set”, never the value."""
    k, keys = _ai_settings(), _key_file()
    return {"provider": provider(), "model": model(), "name": display_name(), "missing": not_ready(), "local": is_local(provider()),
            "local_note": local_note(provider()), "tested": tested(), "context": context_length(), "context_steps": CONTEXT_STEPS,
            "list": [{"id": i, "name": x["name"], "kind": x["kind"], "local": is_local(i), "local_note": local_note(i), "model": model(i), "note": x.get("note", ""),
                       "page": x.get("page"), "key": i in keys, "needs_key": x["kind"] == "openai" and not x.get("key_optional"),
                       "url": address(i) if i == "own" else None, "subscription": ai_accounts.overview(i) if x["kind"] == "subscription" else None, "missing": not_ready(i)} for i, x in PROVIDERS.items()],
            "tests": {x.split("|")[0]: v for x, v in (k.get("tests") or {}).items() if (x.split("|") + ["de"])[1] == translation.code()}, "progress": dict(PROGRESS)}


# --- Suitability test --------------------------------------------------------------------------------------------------
# Fixed tasks with a known solution: this way every model can be measured in the same way instead of being trusted.

def allowed_verdicts(block: str) -> tuple[str, ...]:
    """Which verdicts are possible for this item at all. The app knows, a small model mixes them up."""
    if "Item Class: Waystones" in block:
        return "Laufen", "Umrollen", "Weg"
    if re.search(r"\((?:Händlerware|Markt)\b", block.split("\n", 1)[0]):
        return "Kaufen", "Weg"
    variants = re.split(r"^Statt ", block, flags=re.M)[1:]
    trap = bool(variants) and all(re.search(r"^  WARNUNG: ", v, re.M) for v in variants)
    return (() if trap else ("Anlegen",)) + ("Craften", "Aufheben", "Weg")


def single(block: str) -> str:
    """Instruction for models that get every item separately, together with the item."""
    e = allowed_verdicts(block)
    t = ("Es folgt genau ein Item. Antworte nur zu diesem und lass die Sammelzeile weg. Beginne mit dem fett geschriebenen Urteil. "
         "Möglich sind bei diesem Item nur: " + ", ".join(f"**{u}**" for u in e) + ". Entscheide so:\n")
    if "Laufen" not in e:
        t += "- Kostet es laut Vergleich Leben oder Resistenzen und der Gewinn gehört nicht zu den Prioritäten des Builds: **Weg**.\n"
    if "Kaufen" in e:
        t += "- Ist es laut Vergleich bei den Prioritäten des Builds besser als das getragene Teil: **Kaufen**, sonst **Weg**.\n"
    if "Aufheben" in e:
        t += "- **Aufheben** nur, wenn du im Vergleich einen konkreten späteren Nutzen nennen kannst.\n"
    if "Anlegen" in e and "WARNUNG: " in block:
        t += "- Die Variante mit WARNUNG nicht anlegen.\n"
    return t + "Nenne nur Zahlen und Items, die oben stehen.\n\n" + block


_VERDICT = re.compile(rf"\*\*\s*({translation.verdict_group()})[^*\n]*\*\*", re.I)
_verdict = translation.canonical  # the word that was read, no matter in which language → German verdict
_TEST_ITEMS = """## Item 1: Sturmkrone
Vergleich der App:
Kategorie: ausruestung
Statt Helm (Alte Kappe):
  Leben (inkl. 2× Str): 300 -> 372 (+72)
  Feuer in Akt 4: 55 -> 75 (ungekappt 55 -> 81)
  Kälte in Akt 4: 61 -> 75 (ungekappt 61 -> 78)

## Item 2: Trübring
Vergleich der App:
Kategorie: ausruestung
Statt Ring 1 (Glanzband):
  Leben (inkl. 2× Str): 300 -> 241 (-59)
  Feuer in Akt 4: 55 -> 31 (ungekappt 55 -> 31)
  Blitz in Akt 4: 75 -> 44 (ungekappt 75 -> 44)

## Item 3: Wankgürtel
Vergleich der App:
Kategorie: ausruestung
Statt Gürtel (Fester Gurt):
  Leben (inkl. 2× Str): 300 -> 304 (+4)
  Kälte in Akt 4: 61 -> 40 (ungekappt 61 -> 40)
  WARNUNG: Str-Falle: Waffe (Prüfstab) braucht 60, du hättest nur noch 38.

## Item 4: Marktstiefel (Händlerware bei Oswald)
Vergleich der App:
Kategorie: ausruestung
Statt Stiefel (Löcherschuhe):
  Leben (inkl. 2× Str): 300 -> 351 (+51)
  Movement Speed: 10 -> 25 (+15%)
  Feuer in Akt 4: 55 -> 72 (ungekappt 55 -> 72)

## Item 5: Blassrobe
Vergleich der App:
Kategorie: ausruestung
Statt Brust (Grimmhemd):
  Leben (inkl. 2× Str): 300 -> 208 (-92)
  Energy Shield: 86 -> 113 (+27)
  Feuer in Akt 4: 55 -> 43 (ungekappt 55 -> 43)
  Blitz in Akt 4: 75 -> 55 (ungekappt 75 -> 55)
Mod-Stufen (Daten der App; T1 = beste, T5/9 = Stufe 5 von 9, Maximum = mehr geht bei Item-Level 35 nicht):
  P 7 to 10 Physical Thorns damage: T6/8, möglich bis T5
  S +17% to Lightning Resistance: T6/8, Maximum
  Frei: 0 Präfix, 0 Suffix

## Item 6: Dornenkappe
Vergleich der App:
Kategorie: ausruestung
Statt Helm (Alte Kappe):
  Leben (inkl. 2× Str): 300 -> 288 (-12)
  Mana: 65 -> 128 (+63)
  Kälte in Akt 4: 61 -> 44 (ungekappt 61 -> 44)
  Weitere Werte (Summe über alle getragenen Teile; ob sie zählen, hängt vom Build ab):
    Gain x Life per enemy killed: 0 -> 18"""


# Blassrobe and Dornenkappe have small advantages, but cost Life and resistances and have no foreseeable use.
_SOLUTION = {"Sturmkrone": ("Anlegen",), "Trübring": ("Weg",), "Wankgürtel": ("Weg", "Aufheben"), "Marktstiefel": ("Kaufen",),
             "Blassrobe": ("Weg",), "Dornenkappe": ("Weg",)}


def _test_context(fill: int) -> str:
    """Artificial game status as long as real requests. The password is right at the beginning."""
    header = ("# Wissen zu Build und Regeln\nKennwort des Spielstands: Obsidian-47.\nBuild: Testdruide, Zauber. Priorität: erst Leben und "
              "Resistenzen bis 75 %, dann Schaden. Alle Attribute müssen für die getragenen Items reichen.\n\n"
              "# Charakter (von der App berechnet)\nName: Prüfling (Druid), Level 40, aktuell in Akt 3\n"
              "Resis in Akt 4: Feuer 55, Kälte 61, Blitz 75, Chaos 0\nLeben: 300\n\n# Verlauf\n")
    lines, n = [], 0
    while len(header) + n < fill:
        z = f"- Eintrag {len(lines) + 1}: Gebiet {1 + len(lines) % 9} erkundet, {17 + len(lines) * 7 % 90} Gold gefunden, keine Änderung an der Ausrüstung."
        lines.append(z)
        n += len(z) + 1
    return header + "\n".join(lines)


def _short_name(n: str) -> str | None:
    """“Cerulean Sombre Gloves of Triumph” → “Cerulean Sombre Gloves”: this is how the AI likes to shorten magic items."""
    k = re.sub(r" of (?:the )?[\w' -]+$", "", n)
    return k if k != n and " " in k else None


def name_rx(name: str, others: list[str] | tuple = ()) -> str:
    """Regex for the name of an item, also shortened as long as it is unambiguous among the checked items."""
    k = _short_name(name)
    if not k or any(m != name and (_short_name(m) or m) == k for m in others):
        return re.escape(name)
    return rf"(?:{re.escape(name)}|{re.escape(k)}\b(?! of\b))"


def without_brackets(t: str) -> str:
    while (short := re.sub(r"\([^()]*\)", "", t)) != t:
        t = short
    return t


def verdict_from_list(text: str, name: str, rx: str = "") -> str | None:
    """Verdict from the heading of a list: “**Weg:** …” followed by “- Trübring: …”.

    Only counts if the bullet starts with the name. Otherwise it merely mentions the item."""
    lines = text.splitlines()
    for n, z in enumerate(lines):
        if re.match(rf"\s*[-*•]\s+(?:\*\*)?{rx or name_rx(name)}", z):
            for top in reversed(lines[:n]):
                if not top.strip() or re.match(r"\s*[-*•]\s", top) or top.startswith("  "):
                    continue
                t = _VERDICT.match(top.strip())
                if t:
                    return _verdict(t.group(1))
                break
    return None


def read_verdicts(text: str, names: list[str]) -> dict[str, str | None]:
    """Verdict per item. Order: the item's own verdict, bullet under a shared verdict, enumeration in a shared line.

    Mere mentions (“… die Sturmkrone ist klar besser”) and brackets do not count."""
    lines = text.splitlines()
    rx = {n: name_rx(n, names) for n in names}

    def foreign(n: str, z: str) -> bool:
        return any(re.search(rx[m], z) for m in names if m != n)

    def own_verdict(n: str) -> str | None:
        for i, z in enumerate(lines):
            header = re.match(rf"[\s#*\-•\d.:]*(?:Item \d+:?\s*)?{rx[n]}", z)
            if t := re.match(rf"[\s#\-•]*\*\*\s*({translation.verdict_group()})(?:[^*\n]*\*\*)?[\s:–—-]*(?:\*\*)?{rx[n]}", z, re.I):
                if not foreign(n, without_brackets(z)):
                    return _verdict(t.group(1))  # “**Anlegen**: Sturmkrone (…)”
            elif header:
                if t := _VERDICT.search(z, header.end()):
                    return _verdict(t.group(1))  # “Sturmkrone: **Anlegen**”
                if re.match(r"\s*[-*•]\s", z):
                    continue  # bullet: its verdict is in the heading of the list, not below
                for below in lines[i + 1:i + 5]:
                    if foreign(n, below) or re.match(r"\s*[-*•]\s", below) and not _VERDICT.match(below.strip().lstrip("-*• ")):
                        break  # once the reasons start, no verdict of its own follows
                    if t := _VERDICT.match(below.strip().lstrip("-*• ") if not below.strip().startswith("**") else below.strip()):
                        return _verdict(t.group(1))  # heading, verdict below
        return None

    def enumeration(n: str) -> str | None:
        for i, z in enumerate(lines):
            z = z.strip().lstrip("-• ")
            t = _VERDICT.match(z)
            if not t:
                continue
            rest = without_brackets(z[t.end():])  # “**Weg:** (alle ohne Sockel) Trübring (schwach), Wankgürtel”
            if not rest.strip(" :.") and i + 1 < len(lines):
                rest = without_brackets(lines[i + 1])  # the names only come in the next line
            if re.search(rf"(?:^|[:,;.·•|/]|\bund|\bsowie|\band)\s*(?:\*\*)?{rx[n]}", rest.strip()):
                return _verdict(t.group(1))
        return None

    return {n: own_verdict(n) or verdict_from_list(text, n, rx[n]) or enumeration(n) for n in names}


def suitability_test(system_check: str, instruction: str, test_image: Path, folder: Path) -> dict:
    """Six tasks for the selected model. The result is saved per model."""
    a, m = provider(), model()
    points: list[dict] = []
    limit = limit_chars() or 60_000
    context = _test_context(min(int(limit * .62), 45_000))
    names = list(_SOLUTION)

    def task(name: str, check_it) -> None:
        PROGRESS.update(text=f"Aufgabe {len(points) + 1} von 6: {name}", percent=round(100 * len(points) / 6))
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
        t = question("Text: „Level 40, Leben 890, Mana 367, Energy Shield 86, Spirit 30, Feuer 75 (83), Chaos 0 (-12)“. Der Wert in Klammern ist der ungekappte.\n"
                     'Antworte nur mit JSON: {"leben": 0, "mana": 0, "es": 0, "spirit": 0, "feuer_ungekappt": 0, "chaos_ungekappt": 0}',
                     "Du liest Werte aus einem Text und antwortest nur mit JSON.", json_answer=True)
        expected = {"leben": 890, "mana": 367, "es": 86, "spirit": 30, "feuer_ungekappt": 83, "chaos_ungekappt": -12}
        actual = as_json(t)
        return actual == expected, "alle Werte richtig" if actual == expected else f"geliefert: {json.dumps(actual, ensure_ascii=False) if actual else t[:120]}"

    def app_numbers():
        t = question(f"{context}\n\n{_TEST_ITEMS}\n\n# Frage\nWelchen gekappten Wert hat die Blitz-Resistenz in Akt 4, wenn der Spieler den "
                     "Trübring anlegt? Antworte nur mit der Zahl.")
        z = re.findall(r"\d+", t)
        return z[:1] == ["44"] and len(z) <= 2, f"erwartet 44, geliefert: {t[:80]}"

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
        errors = [f"{n}: {first[n] or 'kein Urteil'} statt {expected[0]}" for n, expected in _SOLUTION.items() if first[n] not in expected]
        return not errors, "alle sechs richtig" if not errors else f"{len(errors)} von {len(names)} falsch: " + ", ".join(errors)

    def same_verdicts():
        if not any(first.values()):
            return False, "ohne erste Urteile nicht prüfbar"
        z = rate()
        different = [f"{n}: {first[n]} → {z[n]}" for n in names if z[n] != first[n]]
        return not different, "zweimal dieselben Urteile" if not different else "abweichend: " + ", ".join(different)

    def long_text():
        t = question(f"{context}\n\n# Frage\nWie lautet das Kennwort des Spielstands? Antworte nur mit dem Kennwort.")
        return "obsidian-47" in t.lower().replace(" ", ""), f"{len(context) // 1000}k Zeichen, geliefert: {t[:60]}"

    def read_image():
        expected = {"leben": 1284, "mana": 517, "feuer": 68, "kaelte": 75, "blitz": 43}
        target = folder / "images" / "_ai_test.png"
        target.parent.mkdir(exist_ok=True)
        shutil.copy2(test_image, target)
        try:
            t = question('Das Bild zeigt fünf beschriftete Zahlen. Antworte nur mit JSON: {"leben": 0, "mana": 0, "feuer": 0, "kaelte": 0, "blitz": 0}',
                         "Du liest Werte aus einem Bild und antwortest nur mit JSON.", image=target, json_answer=True)
        finally:
            target.unlink(missing_ok=True)
        actual = as_json(t)
        return actual == expected, "alle Zahlen richtig" if actual == expected else f"geliefert: {json.dumps(actual, ensure_ascii=False) if actual else t[:120]}"

    for name, f in (("Saubere Daten", clean_data), ("Zahlen der App übernehmen", app_numbers), ("Urteile nach den Regeln", verdicts),
                    ("Gleiche Frage, gleiches Urteil", same_verdicts), ("Langer Text ohne Verlust", long_text), ("Bild lesen", read_image)):
        task(name, f)
    result = {"time": time.strftime("%Y-%m-%d %H:%M"), "passed": sum(p["ok"] for p in points), "total": len(points),
              "seconds": sum(p["seconds"] for p in points), "points": points, "context": context_length() if limit_chars() else None}
    with _LOCK:
        tests = dict(_ai_settings().get("tests") or {})
        tests[f"{a}/{m}" + ("" if translation.code() == "de" else f"|{translation.code()}")] = result  # a separate result per language
        save_settings(tests=dict(list(tests.items())[-30:]))
    return result
