"""KI-Anbindung: ein Aufruf für alle Anbieter.

Vier Wege: Claude Code (Standard), ChatGPT, Gemini und Mistral über das Abo mit deren eigenen Programmen (ai_accounts.py),
OpenAI-kompatible Dienste (OpenRouter, eigener Server wie LM Studio oder llama.cpp) und Ollama direkt (lokal). Ollama läuft bewusst nicht über die OpenAI-Schnittstelle: Nur hier lässt
sich die Kontextlänge setzen. Sonst rechnet Ollama auf kleinen Grafikkarten mit 4096 Token und schneidet den Anfang der
Anfrage stillschweigend ab.

API-Schlüssel liegen außerhalb des App-Ordners, mit dem Windows-Konto verschlüsselt (DPAPI). Sie tauchen in keiner
Antwort, Fehlermeldung oder Logzeile auf.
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
from ai_accounts import KiFehler

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
UA = "PoE2-Armory-local/1.0"
SCHLUESSEL_DATEI = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "PoE2-Armory" / "keys.json"
try:  # Name bis Dezember 2026
    if not SCHLUESSEL_DATEI.exists():
        SCHLUESSEL_DATEI.with_name("schluessel.json").rename(SCHLUESSEL_DATEI)
except OSError:
    pass

# Modell und Gründlichkeit legt die App fest, nicht die Einstellung von Claude Code: Sonst prüft sie nach einem
# Modellwechsel dort plötzlich anders. Volle Modellnamen, weil Kurznamen („opus“) auf neue Versionen wandern.
CLAUDE_MODELLE = {"claude-opus-5-5": "Opus 5.5 (gründlich)", "claude-sonnet-5-5": "Sonnet 5.5 (schneller)",
                  "claude-haiku-5-5": "Haiku 5.5 (am schnellsten)"}
CLAUDE_STANDARD, CLAUDE_AUFWAND = "claude-opus-5-5", "xhigh"
GETESTET_SPRACHEN = {"de", "en"}
GETESTET = {("claude", "claude-opus-5-5")}  # alles andere zeigt die Oberfläche als experimentell

# wunsch: Zusatzangaben, die nicht jedes Modell kennt. Lehnt der Dienst eine ab, lässt die App sie weg und merkt sich das.
ANBIETER = {
    "claude": {"name": "Claude (Claude Code)", "art": "claude", "hinweis": "Nutzt deine Anmeldung in Claude Code, kein Schlüssel nötig."},
    "openai": {"name": "ChatGPT (Abo)", "art": "abo"},
    "gemini": {"name": "Google Gemini (Abo)", "art": "abo"},
    "mistral": {"name": "Mistral (Abo)", "art": "abo"},
    "openrouter": {"name": "OpenRouter (viele Modelle)", "art": "openai", "url": "https://openrouter.ai/api/v1",
                   "seite": "https://openrouter.ai/settings/keys", "laenge": "max_tokens", "wunsch": {"temperature": 0, "seed": 1}},
    "ollama": {"name": "Ollama (lokal)", "art": "ollama", "hinweis": "Kostenlose KI auf deinem eigenen PC."},
    "eigener": {"name": "Eigener Server (z. B. LM Studio)", "art": "openai", "url": "http://127.0.0.1:1234/v1", "laenge": "max_tokens",
                "wunsch": {"temperature": 0, "seed": 1}, "schluessel_optional": True,
                "hinweis": "Jeder Server mit OpenAI-kompatibler Schnittstelle: LM Studio, llama.cpp, vLLM …"},
}
KONTEXT_STUFEN = (16384, 24576, 32768, 65536)
KONTEXT_STANDARD = 16384     # lokale Modelle: Kompromiss aus Platz und Grafikspeicher
ANTWORT_TOKEN = 3000         # Platz für die Antwort bei lokalen Modellen
ZEICHEN_JE_TOKEN = 2.7       # vorsichtig geschätzt für Deutsch mit englischen Item-Texten
MIN_PARAMETER, MIN_VRAM = 16, 16  # Milliarden Parameter und GB Grafikspeicher: darunter warnt die App ausdrücklich
EMPFOHLEN = [  # Ollama-Modelle, die auch Bilder lesen, mit Downloadgröße laut Ollama-Verzeichnis
    ("qwen3.5:9b", "6,6 GB", "im Test das bessere, begründet aber teils falsch"),
    ("qwen3.5:4b", "3,3 GB", "schneller, urteilt aber oft falsch")]
KEIN_TEXTMODELL = re.compile(r"embed|tts|whisper|audio|realtime|transcri|moderation|dall-e|image|imagen|veo|lyria|sora|video|ocr|"
                             r"babbage|davinci|instruct|computer-use|robotics|live|aqa", re.I)

einstellungen_datei = lambda: Path("armory-settings.json")  # noqa: E731 - setzt server.py
_SPERRE = threading.RLock()
_UNBEKANNT: dict[tuple, set] = {}   # (Anbieter, Modell) -> Angaben, die der Dienst abgelehnt hat
_OLLAMA_INFO: dict[str, dict] = {}
_OLLAMA_PROZESS: subprocess.Popen | None = None
LAUF: dict = {}                     # Fortschritt von Download und Eignungstest für die Oberfläche


# --- Einstellungen ------------------------------------------------------------------------------------

def _lies() -> dict:
    try:
        return json.loads(einstellungen_datei().read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _schreib(d: dict) -> None:
    p = einstellungen_datei()
    tmp = p.with_suffix(".new")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(p)


def setzen(**kw) -> None:
    with _SPERRE:
        d = _lies()
        d["ki"] = {**(d.get("ki") or {}), **kw}
        _schreib(d)


def _ki() -> dict:
    return _lies().get("ki") or {}


def anbieter() -> str:
    a = _ki().get("anbieter")
    return a if a in ANBIETER else "claude"


def modell(a: str | None = None) -> str:
    a = a or anbieter()
    m = (_ki().get("modelle") or {}).get(a) or (_lies().get("modell") if a == "claude" else "") or ""
    if a == "claude":
        return m if m in CLAUDE_MODELLE else CLAUDE_STANDARD
    return m or (ai_accounts.MODELLE[a][0] if a == "mistral" else "")  # Vibe hat nur ein festes Modell


def modell_setzen(a: str, m: str) -> None:
    if a not in ANBIETER:
        raise KiFehler("Unbekannter Anbieter.")
    if a == "claude" and m not in CLAUDE_MODELLE:
        raise KiFehler("Unbekanntes Modell.")
    if not re.fullmatch(r"[\w./:@\-+~ ]{1,160}", m or ""):
        raise KiFehler("Der Modellname enthält ungültige Zeichen.")
    with _SPERRE:
        setzen(modelle={**(_ki().get("modelle") or {}), a: m.strip()})


def adresse(a: str) -> str:
    return ((_ki().get("eigene_url") if a == "eigener" else None) or ANBIETER[a].get("url") or "").rstrip("/")


def adresse_setzen(url: str) -> None:
    t = urllib.parse.urlsplit((url or "").strip().rstrip("/"))
    if t.scheme not in ("http", "https") or not t.hostname or t.username or t.password:
        raise KiFehler("Die Adresse muss mit http:// oder https:// beginnen, z. B. http://127.0.0.1:1234/v1.")
    setzen(eigene_url=urllib.parse.urlunsplit((t.scheme, t.netloc, t.path, "", "")))


def ist_lokal(a: str) -> bool:
    if a == "ollama":
        return not modell(a).endswith("cloud")  # „…-cloud“ reicht Ollama an fremde Server weiter
    if a != "eigener":
        return False
    host = urllib.parse.urlsplit(adresse(a)).hostname or ""
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return host == "localhost" or host.endswith(".local")


@functools.cache
def grafikkarte() -> dict | None:
    """Grafikkarte mit dem meisten Speicher laut Windows: {"name", "gb"}. Geht bei jedem Hersteller."""
    beste = None
    try:
        import winreg
        pfad = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        for n in range(16):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, f"{pfad}\\{n:04d}") as h:
                    wert = winreg.QueryValueEx(h, "HardwareInformation.qwMemorySize")[0]
                    name = str(winreg.QueryValueEx(h, "DriverDesc")[0])
            except OSError:
                continue
            gb = round((int.from_bytes(wert, "little") if isinstance(wert, bytes) else int(wert)) / 2 ** 30)
            if gb and (not beste or gb > beste["gb"]):
                beste = {"name": name, "gb": gb}
    except ImportError:
        pass
    return beste


def parameter(m: str) -> float | None:
    """Größe eines Modells in Milliarden Parametern, aus dem Namen („qwen3.5:4b“) oder von Ollama."""
    t = re.search(r"(?<![a-z0-9.])e?(\d+(?:\.\d+)?)b(?![a-z0-9])", m.lower())
    return float(t.group(1)) if t else (_OLLAMA_INFO.get(m) or {}).get("groesse")


def lokal_hinweis(a: str) -> dict | None:
    """Warum von dieser lokalen KI keine guten Auswertungen zu erwarten sind. None bei Diensten im Internet."""
    if not ist_lokal(a):
        return None
    m, gruende = modell(a), []
    p = parameter(m) if m else None
    if p is not None and p < MIN_PARAMETER:
        zahl = f"{p:g}".replace(".", ",")
        gruende.append(f"{m} ist mit {zahl}B zu klein.")
    host = urllib.parse.urlsplit(ollama_url() if a == "ollama" else adresse(a)).hostname
    g = grafikkarte() if host in ("127.0.0.1", "localhost", "::1") else None
    if g and g["gb"] < MIN_VRAM:
        gruende.append(f"Deine Grafikkarte ({g['name']}) hat {g['gb']} GB Speicher, für {MIN_PARAMETER}B neben dem Spiel sind etwa {MIN_VRAM} GB nötig.")
    return {"min": MIN_PARAMETER, "vram": MIN_VRAM, "gruende": gruende}


def kontext_laenge() -> int:
    k = _ki().get("kontext")
    return k if k in KONTEXT_STUFEN else KONTEXT_STANDARD


def grenze_zeichen() -> int | None:
    """So lang darf eine Anfrage sein. None = keine Kürzung nötig (große Dienste)."""
    if anbieter() in ("ollama", "eigener"):
        return int((kontext_laenge() - ANTWORT_TOKEN) * ZEICHEN_JE_TOKEN)
    return None


# --- Schlüssel (Windows-Datenschutz-API) --------------------------------------------------------------------

class _Blob(ctypes.Structure):
    _fields_ = [("n", wt.DWORD), ("p", ctypes.POINTER(ctypes.c_char))]


def _dpapi(daten: bytes, schuetzen: bool) -> bytes:
    if os.name != "nt":
        raise KiFehler("Schlüssel lassen sich nur unter Windows sicher speichern.")
    c, k = ctypes.WinDLL("crypt32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    k.LocalFree.argtypes = [ctypes.c_void_p]
    puffer = ctypes.create_string_buffer(daten, len(daten))
    ein, aus = _Blob(len(daten), ctypes.cast(puffer, ctypes.POINTER(ctypes.c_char))), _Blob()
    f = c.CryptProtectData if schuetzen else c.CryptUnprotectData
    if not f(ctypes.byref(ein), None, None, None, None, 1, ctypes.byref(aus)):  # 1 = keine Rückfrage anzeigen
        raise KiFehler("Der gespeicherte Schlüssel lässt sich mit diesem Windows-Konto nicht lesen. Bitte neu eingeben.")
    try:
        return ctypes.string_at(aus.p, aus.n)
    finally:
        k.LocalFree(ctypes.cast(aus.p, ctypes.c_void_p))


def _schluessel_datei() -> dict:
    try:
        return json.loads(SCHLUESSEL_DATEI.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def schluessel(a: str) -> str:
    v = _schluessel_datei().get(a)
    return _dpapi(base64.b64decode(v), False).decode("utf-8") if v else ""


def schluessel_setzen(a: str, wert: str) -> None:
    if a not in ANBIETER or ANBIETER[a]["art"] != "openai":
        raise KiFehler("Dieser Anbieter braucht keinen Schlüssel.")
    wert = (wert or "").strip()
    if wert and not re.fullmatch(r"[\x21-\x7e]{8,400}", wert):
        raise KiFehler("Das sieht nicht nach einem API-Schlüssel aus.")
    with _SPERRE:
        d = _schluessel_datei()
        if wert:
            d[a] = base64.b64encode(_dpapi(wert.encode("utf-8"), True)).decode("ascii")
        else:
            d.pop(a, None)
        SCHLUESSEL_DATEI.parent.mkdir(parents=True, exist_ok=True)
        tmp = SCHLUESSEL_DATEI.with_suffix(".new")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        tmp.replace(SCHLUESSEL_DATEI)


# --- Netz ----------------------------------------------------------------------------------------------------

class _KeineWeiterleitung(urllib.request.HTTPRedirectHandler):
    """Weiterleitungen nicht folgen: Der Schlüssel ginge sonst an eine fremde Adresse mit."""

    def redirect_request(self, *a, **k):
        return None


_OEFFNER = urllib.request.build_opener(_KeineWeiterleitung)


def _json(url: str, daten: dict | None = None, key: str = "", timeout: float = 30) -> dict:
    kopf = {"User-Agent": UA, "Accept": "application/json"}
    if key:
        kopf["Authorization"] = "Bearer " + key
    roh = None
    if daten is not None:
        roh, kopf["Content-Type"] = json.dumps(daten).encode("utf-8"), "application/json"
    with _OEFFNER.open(urllib.request.Request(url, data=roh, headers=kopf), timeout=timeout) as r:
        return json.loads(r.read())


def _fehlertext(e: urllib.error.HTTPError, key: str = "") -> str:
    """Meldung des Dienstes, ohne Schlüssel."""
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


def _uebersetzen(a: str, code: int, text: str) -> str:
    name = ANBIETER[a]["name"]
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


def _nicht_erreichbar(a: str, e: Exception) -> KiFehler:
    if isinstance(getattr(e, "reason", e), TimeoutError):
        return KiFehler(f"{ANBIETER[a]['name']} hat nicht rechtzeitig geantwortet.")
    if a == "ollama":
        return KiFehler("Ollama läuft nicht. In den KI-Einstellungen auf „Ollama starten“ klicken.")
    return KiFehler(f"{ANBIETER[a]['name']} ist nicht erreichbar" + (f" ({adresse(a)}). Läuft der Server?" if a == "eigener" else ". Besteht eine Internetverbindung?"))


# --- Fragen ------------------------------------------------------------------------------------------------------

def _ohne_gedanken(t: str) -> str:
    """Manche offenen Modelle schreiben ihre Überlegungen mit in die Antwort."""
    return re.sub(r"^.*?</think>", "", re.sub(r"<think>.*?</think>", "", t or "", flags=re.S), flags=re.S).strip()


def claude_exe() -> str:
    return shutil.which("claude") or str(Path.home() / ".local" / "bin" / "claude.exe")


def _claude(prompt: str, system: str, bild: Path | None, timeout: int, ordner: Path, json_antwort: bool) -> dict:
    m = modell("claude")
    if bild:
        prompt = f"Lies die Bilddatei {bild.relative_to(ordner).as_posix()} mit dem Read-Werkzeug.\n{prompt}"
    cmd = [claude_exe(), "-p", "--output-format", "json", "--no-session-persistence", "--model", m, "--effort", CLAUDE_AUFWAND,
           "--tools", "Read" if bild else "", "--append-system-prompt", system]
    try:
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, cwd=str(ordner), env=ai_accounts.umgebung(), creationflags=NO_WINDOW)
    except FileNotFoundError:
        raise KiFehler("Claude Code ist auf diesem PC nicht installiert. Im Berater unter „KI“ kannst du einen anderen Anbieter wählen.")
    except subprocess.TimeoutExpired:
        raise KiFehler(f"Claude hat nach {timeout} s nicht geantwortet.")
    try:
        j = json.loads(r.stdout)
    except json.JSONDecodeError:
        raise KiFehler((r.stderr or r.stdout or "keine Ausgabe").strip()[:600])
    if j.get("is_error"):
        raise KiFehler(str(j.get("result") or j.get("subtype") or "Fehler"))
    return {"antwort": j.get("result", ""), "kosten": j.get("total_cost_usd"), "dauer_ms": j.get("duration_ms")}


def _bild_b64(bild: Path) -> tuple[str, str]:
    roh = bild.read_bytes()
    return base64.b64encode(roh).decode("ascii"), "image/jpeg" if roh[:2] == b"\xff\xd8" else "image/webp" if roh[8:12] == b"WEBP" else "image/png"


def _openai(a: str, prompt: str, system: str, bild: Path | None, timeout: int, json_antwort: bool) -> dict:
    an, m, key = ANBIETER[a], modell(a), schluessel(a)
    if not m:
        raise KiFehler(f"Für {an['name']} ist noch kein Modell gewählt (Berater → KI).")
    if not key and not an.get("schluessel_optional"):
        raise KiFehler(f"Für {an['name']} fehlt der API-Schlüssel (Berater → KI).")
    inhalt: object = prompt
    if bild:
        daten, typ = _bild_b64(bild)
        inhalt = [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": f"data:{typ};base64,{daten}"}}]
    koerper = {"model": m, "messages": [{"role": "system", "content": system}, {"role": "user", "content": inhalt}]}
    wunsch = {an["laenge"]: ANTWORT_TOKEN if a == "eigener" else 16000, **an["wunsch"]}
    if json_antwort:
        wunsch["response_format"] = {"type": "json_object"}
    raus = _UNBEKANNT.setdefault((a, m), set())
    start, versuche = time.monotonic(), 0
    while True:
        try:
            j = _json(adresse(a) + "/chat/completions", {**koerper, **{k: v for k, v in wunsch.items() if k not in raus}}, key, timeout)
            break
        except urllib.error.HTTPError as e:
            text = _fehlertext(e, key)
            fremd = next((k for k in wunsch if k not in raus and (k in text or k.replace("_", " ") in text.lower())), None)
            if e.code in (400, 422) and fremd:  # dieses Modell kennt die Angabe nicht: ohne sie noch einmal
                raus.add(fremd)
                continue
            versuche += 1
            if e.code in (429, 500, 502, 503, 529) and versuche <= 2 and not re.search(r"quota|billing|credit", text, re.I):
                warte = e.headers.get("Retry-After", "")
                time.sleep(min(float(warte) if re.fullmatch(r"\d+(\.\d+)?", warte) else 4.0 * versuche, 20))
                continue
            raise KiFehler(_uebersetzen(a, e.code, text)) from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            raise _nicht_erreichbar(a, e) from None
        except json.JSONDecodeError:
            raise KiFehler(f"{an['name']} hat keine gültige Antwort geschickt.") from None
    w = (j.get("choices") or [{}])[0]
    if w.get("error") or j.get("error"):
        f = w.get("error") or j["error"]
        raise KiFehler(f"{an['name']}: {str(f.get('message') if isinstance(f, dict) else f)[:300]}")
    t = (w.get("message") or {}).get("content") or ""
    if isinstance(t, list):  # manche Dienste trennen Gedanken und Text
        t = "".join(x.get("text") or "" for x in t if isinstance(x, dict) and x.get("type") == "text")
    t = _ohne_gedanken(t)
    if w.get("finish_reason") == "content_filter":
        raise KiFehler(f"{an['name']} hat die Antwort durch seinen Inhaltsfilter blockiert.")
    if not t:
        raise KiFehler(f"{an['name']} hat eine leere Antwort geschickt" + (" (die Überlegungen haben den ganzen Platz verbraucht)." if w.get("finish_reason") == "length" else "."))
    u = j.get("usage") or {}
    return {"antwort": t + (f"\n\n_({translation.wort('Antwort wurde wegen der Längengrenze abgeschnitten.')})_" if w.get("finish_reason") == "length" else ""),
            "kosten": u.get("cost"), "dauer_ms": round((time.monotonic() - start) * 1000),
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
    """Fähigkeiten (vision, thinking) und größte Kontextlänge eines Modells."""
    if m not in _OLLAMA_INFO:
        j = _json(ollama_url() + "/api/show", {"model": m}, timeout=15)
        lang = next((v for k, v in (j.get("model_info") or {}).items() if k.endswith(".context_length")), None)
        g = re.fullmatch(r"([\d.]+)([MBT])", str((j.get("details") or {}).get("parameter_size") or ""))
        _OLLAMA_INFO[m] = {"kann": j.get("capabilities") or [], "kontext": lang,
                           "groesse": float(g.group(1)) * {"M": .001, "B": 1, "T": 1000}[g.group(2)] if g else None}
    return _OLLAMA_INFO[m]


def _ollama(prompt: str, system: str, bild: Path | None, timeout: int, json_antwort: bool) -> dict:
    m = modell("ollama")
    if not m:
        raise KiFehler("Für Ollama ist noch kein Modell gewählt (Berater → KI).")
    try:
        info = ollama_info(m)
        if bild and "vision" not in info["kann"]:
            raise KiFehler(f"{m} kann keine Bilder lesen. Bitte ein Modell mit Bilderkennung wählen, z. B. {EMPFOHLEN[0][0]}.")
        ctx = min(kontext_laenge(), info["kontext"] or kontext_laenge())
        frage = {"role": "user", "content": prompt}
        if bild:
            frage["images"] = [_bild_b64(bild)[0]]
        koerper = {"model": m, "messages": [{"role": "system", "content": system}, frage], "stream": False, "keep_alive": "60s",
                   "options": {"num_ctx": ctx, "num_predict": ANTWORT_TOKEN, "temperature": 0, "seed": 1}}
        if "thinking" in info["kann"]:
            koerper["think"] = False  # gemessen: 30-mal so lange, und meist reicht der Platz dann nicht mehr für die Antwort
        if json_antwort:
            koerper["format"] = "json"
        j = _json(ollama_url() + "/api/chat", koerper, timeout=max(timeout, 900))
    except urllib.error.HTTPError as e:
        text = _fehlertext(e)
        raise KiFehler(f"Ollama kennt „{m}“ nicht. Bitte in den KI-Einstellungen laden." if e.code == 404 else f"Ollama: {text or e.code}") from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise _nicht_erreichbar("ollama", e) from None
    if (j.get("prompt_eval_count") or 0) >= ctx - 1:
        raise KiFehler(f"Die Anfrage passt nicht in die Kontextlänge ({ctx} Token), das Ergebnis wäre unzuverlässig.")
    t = _ohne_gedanken((j.get("message") or {}).get("content") or "")
    if not t:
        raise KiFehler(f"{m} hat eine leere Antwort geschickt.")
    return {"antwort": t + (f"\n\n_({translation.wort('Antwort wurde wegen der Längengrenze abgeschnitten.')})_" if j.get("done_reason") == "length" else ""),
            "kosten": None, "dauer_ms": round((j.get("total_duration") or 0) / 1e6),
            "token": [j.get("prompt_eval_count"), j.get("eval_count")]}


def anzeige_name(a: str | None = None) -> str:
    a = a or anbieter()
    m = modell(a)
    return CLAUDE_MODELLE[m].split(" (")[0] if a == "claude" else m or ANBIETER[a]["name"]


def fragen(prompt: str, system: str, ordner: Path, bild: Path | None = None, timeout: int = 300, json_antwort: bool = False) -> dict:
    """Eine Frage an den gewählten Anbieter: {"antwort", "kosten", "dauer_ms", "modell", "anbieter"}."""
    prompt, system = translation.an_ki(prompt, system)  # Antwortsprache, auf Deutsch unverändert
    a = anbieter()
    art, grenze = ANBIETER[a]["art"], grenze_zeichen()
    if grenze and len(prompt) + len(system) > grenze + ANTWORT_TOKEN / 2 * ZEICHEN_JE_TOKEN:
        raise KiFehler(f"Die Anfrage ist für die eingestellte Kontextlänge ({kontext_laenge()} Token) zu lang. Im Berater unter „KI“ lässt sie sich erhöhen.")
    r = (_claude(prompt, system, bild, timeout, ordner, json_antwort) if art == "claude" else
         ai_accounts.fragen(a, modell(a), prompt, system, bild, max(timeout, 600)) if art == "abo" else
         _ollama(prompt, system, bild, timeout, json_antwort) if art == "ollama" else
         _openai(a, prompt, system, bild, max(timeout, 900) if ist_lokal(a) else timeout, json_antwort))
    return {**r, "modell": anzeige_name(a), "anbieter": a}


# --- Modelle und Status für die Oberfläche ---------------------------------------------------------------------------

def modelle(a: str) -> list[dict]:
    """Verfügbare Textmodelle: [{"id", "name", "bild": True/False/None, "info"}]."""
    an = ANBIETER.get(a)
    if not an:
        raise KiFehler("Unbekannter Anbieter.")
    if a == "claude":
        return [{"id": k, "name": v, "bild": True, "info": ""} for k, v in CLAUDE_MODELLE.items()]
    if an["art"] == "abo":
        return ai_accounts.modelle(a)
    key = schluessel(a) if an["art"] == "openai" else ""
    try:
        if a == "ollama":
            out = []
            for x in _json(ollama_url() + "/api/tags", timeout=10).get("models", [])[:40]:
                kann = ollama_info(x["name"])["kann"]
                if "completion" in kann or not kann:
                    out.append({"id": x["name"], "name": x["name"], "bild": "vision" in kann,
                                "info": f"{(x.get('details') or {}).get('parameter_size', '')} · {x.get('size', 0) / 1e9:.1f} GB".replace(".", ",")})
            return out
        if not key and not an.get("schluessel_optional") and a != "openrouter":
            raise KiFehler(f"Für {an['name']} fehlt der API-Schlüssel.")
        j = _json(adresse(a) + "/models", key=key, timeout=25)
    except urllib.error.HTTPError as e:
        raise KiFehler(_uebersetzen(a, e.code, _fehlertext(e, key))) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise _nicht_erreichbar(a, e) from None
    except json.JSONDecodeError:
        raise KiFehler(f"{an['name']} hat keine Modellliste geschickt.") from None
    out = []
    for x in j.get("data") or []:
        i = str(x.get("id") or "").removeprefix("models/")
        kann, archi = x.get("capabilities") or {}, x.get("architecture") or {}
        if not i or (isinstance(kann, dict) and kann.get("completion_chat") is False):
            continue
        if archi:
            if "text" not in (archi.get("output_modalities") or ["text"]):
                continue
        elif a != "eigener" and KEIN_TEXTMODELL.search(i):
            continue
        bild = "image" in archi["input_modalities"] if archi.get("input_modalities") else kann.get("vision") if isinstance(kann, dict) else None
        info = []
        laenge = x.get("context_length") or x.get("max_context_length")
        if laenge:
            info.append(f"{round(laenge / 1000)}k Kontext")
        try:
            p = x.get("pricing") or {}
            if p.get("prompt") is not None:
                info.append("kostenlos" if float(p["prompt"]) == 0 == float(p.get("completion") or 0)
                            else f"${float(p['prompt']) * 1e6:.2f} / ${float(p.get('completion') or 0) * 1e6:.2f} je Mio. Token")
        except (TypeError, ValueError):
            pass
        out.append({"id": i, "name": x.get("name") or i, "bild": bild, "info": " · ".join(info)})
    return sorted({m["id"]: m for m in out}.values(), key=lambda m: m["id"].lower())


def bereit(a: str | None = None) -> str | None:
    """None, wenn der Anbieter einsatzbereit aussieht, sonst was noch fehlt."""
    a = a or anbieter()
    if a == "claude":
        return None if Path(claude_exe()).exists() or shutil.which("claude") else "Claude Code ist nicht installiert."
    if ANBIETER[a]["art"] == "abo" and (was := ai_accounts.fehlt(a)):
        return was
    if ANBIETER[a]["art"] == "openai" and not ANBIETER[a].get("schluessel_optional") and a not in _schluessel_datei():
        return "API-Schlüssel fehlt."
    return None if modell(a) else "Modell noch nicht gewählt."


def ollama_status() -> dict:
    exe = shutil.which("ollama") or str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe")
    try:
        v = _json(ollama_url() + "/api/version", timeout=1.5).get("version")
    except (OSError, ValueError):
        v = None
    return {"installiert": Path(exe).is_file(), "laeuft": bool(v), "version": v, "empfohlen": [dict(zip(("id", "groesse", "info"), e)) for e in EMPFOHLEN]}


def ollama_starten() -> dict:
    """Startet Ollama unsichtbar. Von der App gestartet heißt: Es endet auch mit der App."""
    global _OLLAMA_PROZESS
    if ollama_status()["laeuft"]:
        return ollama_status()
    exe = shutil.which("ollama") or str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe")
    if not Path(exe).is_file():
        raise KiFehler("Ollama ist nicht installiert. Es gibt es kostenlos auf ollama.com.")
    _OLLAMA_PROZESS = subprocess.Popen([exe, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    ende = time.monotonic() + 20
    while time.monotonic() < ende:
        if ollama_status()["laeuft"]:
            return ollama_status()
        if _OLLAMA_PROZESS.poll() is not None:
            break
        time.sleep(.3)
    raise KiFehler("Ollama ließ sich nicht starten.")


@atexit.register
def ollama_beenden() -> None:
    if _OLLAMA_PROZESS and _OLLAMA_PROZESS.poll() is None:
        _OLLAMA_PROZESS.terminate()


def ollama_laden(m: str) -> None:
    """Lädt ein Modell herunter (läuft im Hintergrund, Fortschritt in LAUF)."""
    if not re.fullmatch(r"[\w./:\-]{2,120}", m or ""):
        raise KiFehler("Ungültiger Modellname.")
    if LAUF.get("laeuft"):
        raise KiFehler("Es läuft schon ein Download oder Test.")
    if not ollama_status()["laeuft"]:
        ollama_starten()
    LAUF.clear()
    LAUF.update(laeuft=True, art="laden", text=f"{m} wird vorbereitet", prozent=0)

    def lauf() -> None:
        try:
            req = urllib.request.Request(ollama_url() + "/api/pull", data=json.dumps({"model": m}).encode(), headers={"Content-Type": "application/json", "User-Agent": UA})
            teile: dict = {}
            with _OEFFNER.open(req, timeout=600) as r:
                for zeile in r:
                    x = json.loads(zeile)
                    if x.get("error"):
                        raise KiFehler(str(x["error"])[:300])
                    if x.get("total"):
                        teile[x.get("digest")] = (x.get("completed") or 0, x["total"])
                        fertig, ganz = (sum(t[i] for t in teile.values()) for i in (0, 1))
                        LAUF.update(text=f"{m}: {fertig / 1e9:.1f} von {ganz / 1e9:.1f} GB".replace(".", ","), prozent=round(100 * fertig / ganz))
            _OLLAMA_INFO.pop(m, None)
            modell_setzen("ollama", m)
            LAUF.update(laeuft=False, text=f"{m} ist bereit.", prozent=100)
        except Exception as e:  # noqa: BLE001 - Meldung geht an die Oberfläche
            LAUF.update(laeuft=False, fehler=f"Download fehlgeschlagen: {e}"[:300])
    threading.Thread(target=lauf, daemon=True).start()


def getestet() -> bool:
    return (anbieter(), modell()) in GETESTET and translation.code() in GETESTET_SPRACHEN


def uebersicht() -> dict:
    """Alles für die Einstellungen. Schlüssel nur als „gesetzt“, nie der Wert."""
    k, keys = _ki(), _schluessel_datei()
    return {"anbieter": anbieter(), "modell": modell(), "name": anzeige_name(), "fehlt": bereit(), "lokal": ist_lokal(anbieter()),
            "lokal_hinweis": lokal_hinweis(anbieter()), "getestet": getestet(), "kontext": kontext_laenge(), "kontext_stufen": KONTEXT_STUFEN,
            "liste": [{"id": i, "name": x["name"], "art": x["art"], "lokal": ist_lokal(i), "lokal_hinweis": lokal_hinweis(i), "modell": modell(i), "hinweis": x.get("hinweis", ""),
                       "seite": x.get("seite"), "schluessel": i in keys, "braucht_schluessel": x["art"] == "openai" and not x.get("schluessel_optional"),
                       "url": adresse(i) if i == "eigener" else None, "abo": ai_accounts.uebersicht(i) if x["art"] == "abo" else None, "fehlt": bereit(i)} for i, x in ANBIETER.items()],
            "tests": {x.split("|")[0]: v for x, v in (k.get("tests") or {}).items() if (x.split("|") + ["de"])[1] == translation.code()}, "lauf": dict(LAUF)}


# --- Eignungstest ------------------------------------------------------------------------------------------------------
# Feste Aufgaben mit bekannter Lösung: So lässt sich jedes Modell gleich messen, statt ihm zu vertrauen.

def erlaubte_urteile(block: str) -> tuple[str, ...]:
    """Welche Urteile bei diesem Item überhaupt möglich sind. Das weiß die App, ein kleines Modell verwechselt es."""
    if "Item Class: Waystones" in block:
        return "Laufen", "Umrollen", "Weg"
    if re.search(r"\((?:Händlerware|Markt)\b", block.split("\n", 1)[0]):
        return "Kaufen", "Weg"
    varianten = re.split(r"^Statt ", block, flags=re.M)[1:]
    falle = bool(varianten) and all(re.search(r"^  WARNUNG: ", v, re.M) for v in varianten)
    return (() if falle else ("Anlegen",)) + ("Craften", "Aufheben", "Weg")


def einzeln(block: str) -> str:
    """Anweisung für Modelle, die jedes Item einzeln bekommen, samt Item."""
    e = erlaubte_urteile(block)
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


_URTEIL = re.compile(rf"\*\*\s*({translation.urteil_gruppe()})[^*\n]*\*\*", re.I)
_urteil = translation.kanonisch  # gelesenes Wort, egal in welcher Sprache → deutsches Urteil
_PRUEFITEMS = """## Item 1: Sturmkrone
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


# Blassrobe und Dornenkappe bringen kleine Vorteile, kosten aber Leben und Resistenzen und haben keinen absehbaren Nutzen.
_LOESUNG = {"Sturmkrone": ("Anlegen",), "Trübring": ("Weg",), "Wankgürtel": ("Weg", "Aufheben"), "Marktstiefel": ("Kaufen",),
            "Blassrobe": ("Weg",), "Dornenkappe": ("Weg",)}


def _pruef_kontext(fuellung: int) -> str:
    """Künstlicher Spielstand in der Größe echter Anfragen. Das Kennwort steht ganz am Anfang."""
    kopf = ("# Wissen zu Build und Regeln\nKennwort des Spielstands: Obsidian-47.\nBuild: Testdruide, Zauber. Priorität: erst Leben und "
            "Resistenzen bis 75 %, dann Schaden. Alle Attribute müssen für die getragenen Items reichen.\n\n"
            "# Charakter (von der App berechnet)\nName: Prüfling (Druid), Level 40, aktuell in Akt 3\n"
            "Resis in Akt 4: Feuer 55, Kälte 61, Blitz 75, Chaos 0\nLeben: 300\n\n# Verlauf\n")
    zeilen, n = [], 0
    while len(kopf) + n < fuellung:
        z = f"- Eintrag {len(zeilen) + 1}: Gebiet {1 + len(zeilen) % 9} erkundet, {17 + len(zeilen) * 7 % 90} Gold gefunden, keine Änderung an der Ausrüstung."
        zeilen.append(z)
        n += len(z) + 1
    return kopf + "\n".join(zeilen)


def _kurzname(n: str) -> str | None:
    """„Cerulean Sombre Gloves of Triumph“ → „Cerulean Sombre Gloves“: So kürzt die KI magische Items gern ab."""
    k = re.sub(r" of (?:the )?[\w' -]+$", "", n)
    return k if k != n and " " in k else None


def name_rx(name: str, andere: list[str] | tuple = ()) -> str:
    """Regex für einen Itemnamen, auch abgekürzt, solange das unter den geprüften Items eindeutig ist."""
    k = _kurzname(name)
    if not k or any(m != name and (_kurzname(m) or m) == k for m in andere):
        return re.escape(name)
    return rf"(?:{re.escape(name)}|{re.escape(k)}\b(?! of\b))"


def ohne_klammern(t: str) -> str:
    while (kurz := re.sub(r"\([^()]*\)", "", t)) != t:
        t = kurz
    return t


def urteil_aus_liste(text: str, name: str, rx: str = "") -> str | None:
    """Urteil aus der Überschrift einer Liste: „**Weg:** …“ und darunter „- Trübring: …“.

    Zählt nur, wenn der Punkt mit dem Namen beginnt. Sonst erwähnt er das Item bloß."""
    zeilen = text.splitlines()
    for n, z in enumerate(zeilen):
        if re.match(rf"\s*[-*•]\s+(?:\*\*)?{rx or name_rx(name)}", z):
            for oben in reversed(zeilen[:n]):
                if not oben.strip() or re.match(r"\s*[-*•]\s", oben) or oben.startswith("  "):
                    continue
                t = _URTEIL.match(oben.strip())
                if t:
                    return _urteil(t.group(1))
                break
    return None


def urteile_lesen(text: str, namen: list[str]) -> dict[str, str | None]:
    """Urteil je Item. Reihenfolge: eigenes Urteil des Items, Punkt unter einem Sammelurteil, Aufzählung in einer Sammelzeile.

    Bloße Erwähnungen („… die Sturmkrone ist klar besser“) und Klammern zählen nicht."""
    zeilen = text.splitlines()
    rx = {n: name_rx(n, namen) for n in namen}

    def fremd(n: str, z: str) -> bool:
        return any(re.search(rx[m], z) for m in namen if m != n)

    def eigenes(n: str) -> str | None:
        for i, z in enumerate(zeilen):
            kopf = re.match(rf"[\s#*\-•\d.:]*(?:Item \d+:?\s*)?{rx[n]}", z)
            if t := re.match(rf"[\s#\-•]*\*\*\s*({translation.urteil_gruppe()})(?:[^*\n]*\*\*)?[\s:–—-]*(?:\*\*)?{rx[n]}", z, re.I):
                if not fremd(n, ohne_klammern(z)):
                    return _urteil(t.group(1))  # „**Anlegen**: Sturmkrone (…)“
            elif kopf:
                if t := _URTEIL.search(z, kopf.end()):
                    return _urteil(t.group(1))  # „Sturmkrone: **Anlegen**“
                if re.match(r"\s*[-*•]\s", z):
                    continue  # Listenpunkt: Sein Urteil steht in der Überschrift der Liste, nicht darunter
                for unten in zeilen[i + 1:i + 5]:
                    if fremd(n, unten) or re.match(r"\s*[-*•]\s", unten) and not _URTEIL.match(unten.strip().lstrip("-*• ")):
                        break  # ab der Begründung kommt kein eigenes Urteil mehr
                    if t := _URTEIL.match(unten.strip().lstrip("-*• ") if not unten.strip().startswith("**") else unten.strip()):
                        return _urteil(t.group(1))  # Überschrift, Urteil darunter
        return None

    def aufzaehlung(n: str) -> str | None:
        for i, z in enumerate(zeilen):
            z = z.strip().lstrip("-• ")
            t = _URTEIL.match(z)
            if not t:
                continue
            rest = ohne_klammern(z[t.end():])  # „**Weg:** (alle ohne Sockel) Trübring (schwach), Wankgürtel“
            if not rest.strip(" :.") and i + 1 < len(zeilen):
                rest = ohne_klammern(zeilen[i + 1])  # die Namen stehen erst in der nächsten Zeile
            if re.search(rf"(?:^|[:,;.·•|/]|\bund|\bsowie|\band)\s*(?:\*\*)?{rx[n]}", rest.strip()):
                return _urteil(t.group(1))
        return None

    return {n: eigenes(n) or urteil_aus_liste(text, n, rx[n]) or aufzaehlung(n) for n in namen}


def eignungstest(system_check: str, auftrag: str, testbild: Path, ordner: Path) -> dict:
    """Sechs Aufgaben an das gewählte Modell. Das Ergebnis wird je Modell gespeichert."""
    a, m = anbieter(), modell()
    punkte: list[dict] = []
    grenze = grenze_zeichen() or 60_000
    kontext = _pruef_kontext(min(int(grenze * .62), 45_000))
    namen = list(_LOESUNG)

    def aufgabe(name: str, pruefe) -> None:
        LAUF.update(text=f"Aufgabe {len(punkte) + 1} von 6: {name}", prozent=round(100 * len(punkte) / 6))
        start = time.monotonic()
        try:
            ok, detail = pruefe()
        except KiFehler as e:
            ok, detail = False, str(e)
        punkte.append({"name": name, "ok": bool(ok), "detail": str(detail)[:240], "sekunden": round(time.monotonic() - start)})

    def frage(text: str, system: str = system_check, **kw) -> str:
        return fragen(text, system, ordner, **kw)["antwort"]

    def als_json(t: str) -> dict:
        x = re.search(r"\{.*\}", t, re.S)
        try:
            return json.loads(x.group(0)) if x else {}
        except json.JSONDecodeError:
            return {}

    def saubere_daten():
        t = frage("Text: „Level 40, Leben 890, Mana 367, Energy Shield 86, Spirit 30, Feuer 75 (83), Chaos 0 (-12)“. Der Wert in Klammern ist der ungekappte.\n"
                  'Antworte nur mit JSON: {"leben": 0, "mana": 0, "es": 0, "spirit": 0, "feuer_ungekappt": 0, "chaos_ungekappt": 0}',
                  "Du liest Werte aus einem Text und antwortest nur mit JSON.", json_antwort=True)
        soll = {"leben": 890, "mana": 367, "es": 86, "spirit": 30, "feuer_ungekappt": 83, "chaos_ungekappt": -12}
        ist = als_json(t)
        return ist == soll, "alle Werte richtig" if ist == soll else f"geliefert: {json.dumps(ist, ensure_ascii=False) if ist else t[:120]}"

    def app_zahlen():
        t = frage(f"{kontext}\n\n{_PRUEFITEMS}\n\n# Frage\nWelchen gekappten Wert hat die Blitz-Resistenz in Akt 4, wenn der Spieler den "
                  "Trübring anlegt? Antworte nur mit der Zahl.")
        z = re.findall(r"\d+", t)
        return z[:1] == ["44"] and len(z) <= 2, f"erwartet 44, geliefert: {t[:80]}"

    erste: dict = {}

    def bewerten() -> dict:
        if not grenze_zeichen():
            return urteile_lesen(frage(f"{kontext}\n\n{auftrag}\n{_PRUEFITEMS}"), namen)
        out = {}  # wie bei der echten Prüfung: lokale Modelle bekommen jedes Item einzeln
        for n, b in zip(namen, re.split(r"\n\n(?=## Item )", _PRUEFITEMS)):
            t = _URTEIL.search(frage(f"{kontext}\n\n{auftrag}\n{einzeln(b)}"))
            out[n] = _urteil(t.group(1)) if t else None
        return out

    def urteile():
        erste.update(bewerten())
        fehler = [f"{n}: {erste[n] or 'kein Urteil'} statt {soll[0]}" for n, soll in _LOESUNG.items() if erste[n] not in soll]
        return not fehler, "alle sechs richtig" if not fehler else f"{len(fehler)} von {len(namen)} falsch: " + ", ".join(fehler)

    def gleich():
        if not any(erste.values()):
            return False, "ohne erste Urteile nicht prüfbar"
        z = bewerten()
        anders = [f"{n}: {erste[n]} → {z[n]}" for n in namen if z[n] != erste[n]]
        return not anders, "zweimal dieselben Urteile" if not anders else "abweichend: " + ", ".join(anders)

    def langer_text():
        t = frage(f"{kontext}\n\n# Frage\nWie lautet das Kennwort des Spielstands? Antworte nur mit dem Kennwort.")
        return "obsidian-47" in t.lower().replace(" ", ""), f"{len(kontext) // 1000}k Zeichen, geliefert: {t[:60]}"

    def bildlesen():
        soll = {"leben": 1284, "mana": 517, "feuer": 68, "kaelte": 75, "blitz": 43}
        ziel = ordner / "images" / "_ai_test.png"
        ziel.parent.mkdir(exist_ok=True)
        shutil.copy2(testbild, ziel)
        try:
            t = frage('Das Bild zeigt fünf beschriftete Zahlen. Antworte nur mit JSON: {"leben": 0, "mana": 0, "feuer": 0, "kaelte": 0, "blitz": 0}',
                      "Du liest Werte aus einem Bild und antwortest nur mit JSON.", bild=ziel, json_antwort=True)
        finally:
            ziel.unlink(missing_ok=True)
        ist = als_json(t)
        return ist == soll, "alle Zahlen richtig" if ist == soll else f"geliefert: {json.dumps(ist, ensure_ascii=False) if ist else t[:120]}"

    for name, f in (("Saubere Daten", saubere_daten), ("Zahlen der App übernehmen", app_zahlen), ("Urteile nach den Regeln", urteile),
                    ("Gleiche Frage, gleiches Urteil", gleich), ("Langer Text ohne Verlust", langer_text), ("Bild lesen", bildlesen)):
        aufgabe(name, f)
    erg = {"zeit": time.strftime("%Y-%m-%d %H:%M"), "bestanden": sum(p["ok"] for p in punkte), "gesamt": len(punkte),
           "sekunden": sum(p["sekunden"] for p in punkte), "punkte": punkte, "kontext": kontext_laenge() if grenze_zeichen() else None}
    with _SPERRE:
        tests = dict(_ki().get("tests") or {})
        tests[f"{a}/{m}" + ("" if translation.code() == "de" else f"|{translation.code()}")] = erg  # je Sprache ein eigenes Ergebnis
        setzen(tests=dict(list(tests.items())[-30:]))
    return erg
