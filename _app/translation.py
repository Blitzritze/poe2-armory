"""Sprache für alles, was die KI schreibt und was der Server selbst an festen Wörtern in Dateien ablegt.

Englisch ist die Standardsprache und der Ersatz für alles, was in einer anderen Sprache fehlt. Im Code stehen die Texte
auf Deutsch, sie dienen als Schlüssel. Die Oberfläche übersetzt static/language.js, beide benutzen die Dateien in static/languages/. Die Fragen an die KI
bleiben deutsch, damit sie in jeder Sprache nach denselben Regeln urteilt. Für andere Sprachen kommen nur die Urteilswörter
dieser Sprache und die Anweisung zur Antwortsprache dazu. Intern rechnet die App immer mit den deutschen Urteilen,
gelesen werden sie in allen Sprachen: So bleiben alte Antworten nach einem Sprachwechsel gültig.
"""
from __future__ import annotations

import functools
import json
import re
from datetime import datetime
from pathlib import Path

ORDNER = Path(__file__).resolve().parent / "static" / "languages"
STANDARD = "en"
URTEILE = ("Anlegen", "Kaufen", "Craften", "Aufheben", "Weg")
URTEILE_WAYSTONE = ("Laufen", "Umrollen")
# Begriffe der App, die in Antworten immer gleich heißen sollen (Übersetzung aus der Sprachdatei)
BEGRIFFE = ("Waffe", "Offhand", "Helm", "Brust", "Handschuhe", "Stiefel", "Gürtel", "Amulett", "Lebens-Flask", "Mana-Flask", "Präfix", "Suffix",
            "Leben", "Feuer", "Kälte", "Blitz", "Stärke", "Geschick", "Intelligenz", "Resistenzen", "ungekappt", "Attribut-Falle", "Akt", "Lager",
            "Beute", "Händler", "Passivbaum", "Ist-Baum", "Ziel-Baum", "Aszendenz", "zerlegen", "Als Nächstes")
_aktiv: dict = {"code": "de", "katalog": {}}


@functools.cache
def katalog(code: str) -> dict:
    """Sprachdatei; was dort fehlt oder leer ist, kommt aus der englischen."""
    try:
        k = json.loads((ORDNER / f"{code}.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    if code != STANDARD:
        basis = katalog(STANDARD)
        for teil in ("texte", "server"):
            k[teil] = {**basis.get(teil, {}), **{a: b for a, b in k.get(teil, {}).items() if b}}
    return k


def liste() -> list[dict]:
    """Alle Sprachen, Deutsch zuerst: kanonisch() und in_allen_sprachen() verlassen sich darauf."""
    return [{"code": "de", "name": "Deutsch"}] + [{"code": p.stem, "name": katalog(p.stem).get("_name") or p.stem} for p in sorted(ORDNER.glob("*.json"))]


def aktivieren(code: str) -> None:
    _aktiv.update(code=code, katalog={} if code == "de" else katalog(code))


def code() -> str:
    return _aktiv["code"]


def name() -> str:
    """Name der Sprache in einer Anweisung an die KI, z. B. „Englisch (English)“."""
    return "Deutsch" if code() == "de" else _aktiv["katalog"].get("_ki_name") or _aktiv["katalog"].get("_name") or code()


def _nachschlagen(k: dict, text: str) -> str:
    return k.get("server", {}).get(text) or k.get("texte", {}).get(text) or ""


def wort(text: str) -> str:
    """Fester Text in der eingestellten Sprache, ohne Übersetzung der deutsche."""
    return _nachschlagen(_aktiv["katalog"], text) or text


def _einsetzen(ziel: str, wert) -> str:
    """Platzhalter füllen, gleiche Regeln wie in language.js: {0}, {0=} unverändert, {0?s} und {0!s} nur mit bzw. ohne Wert."""
    def ersetze(m: re.Match) -> str:
        if m.group(2):
            return m.group(3) if (m.group(2) == "?") == bool(wert(int(m.group(1)), False)) else ""
        return wert(int(m.group(4)), bool(m.group(5)))
    return re.sub(r"\{(\d+)([?!])([^{}]*)\}|\{(\d+)(=?)\}", ersetze, ziel)


@functools.cache
def _muster(code: str) -> list[tuple[re.Pattern, list[int], str]]:
    out = []
    for text, ziel in katalog(code).get("server", {}).items():
        if nummern := [int(n) for n in re.findall(r"\{(\d+)\}", text)]:
            out.append((re.compile("(.*?)".join(map(re.escape, re.split(r"\{\d+\}", text))), re.S), nummern, ziel, len(re.sub(r"\{\d+\}", "", text))))
    return [x[:3] for x in sorted(out, key=lambda x: -x[3])]


def ls(text: str, innen: bool = False) -> str:
    """Meldung mit eingesetzten Werten in der eingestellten Sprache, wie LS() in language.js. Unbekanntes bleibt stehen."""
    if code() == "de" or not text.strip():
        return text
    if t := _nachschlagen(_aktiv["katalog"], text):
        return t

    def nach_muster(nur_spielertexte: bool) -> str | None:
        for rx, nummern, ziel in _muster(code()):
            if ("=}" in ziel or not nur_spielertexte) and (m := rx.fullmatch(text)):
                return _einsetzen(ziel, lambda n, roh: (lambda w: w if roh else ls(w, True))(m.group(nummern.index(n) + 1) if n in nummern else ""))
        return None
    if (t := nach_muster(True)) is not None:
        return t
    if ", " in text:  # Aufzählung: nur, wenn sich jeder Teil übersetzen lässt
        teile = [(x, ls(x, True)) for x in text.split(", ")]
        if all(a != b for a, b in teile):
            return ", ".join(b for _, b in teile)
    if (t := nach_muster(False)) is not None:
        return t
    if " · " in text:
        return " · ".join(ls(x, True) for x in text.split(" · "))
    if innen and " oder " in text and not re.search(r"[.!?] ", text):  # „A oder B“ nur in eingesetzten Werten, nie in ganzen Sätzen
        return f" {wort('oder')} ".join(ls(x, True) for x in text.split(" oder "))
    return text


def melden(text: str, zeit: bool = True) -> None:
    """Zeile im Protokoll (armory.log oder Konsole), in der eingestellten Sprache."""
    print((f"{datetime.now():%Y-%m-%d %H:%M:%S}  " if zeit else "") + ls(text))


def in_allen_sprachen(text: str) -> list[str]:
    """Deutsch und alle Übersetzungen, um geschriebene Überschriften wiederzufinden."""
    return list(dict.fromkeys([text, *(t for s in liste()[1:] if (t := _nachschlagen(katalog(s["code"]), text)))]))


# --- Urteile lesen ---------------------------------------------------------------------------------------------

@functools.cache
def _urteil_woerter() -> dict[str, str]:
    """Urteilswort in Kleinschreibung → deutsches Urteil, mit dem die App rechnet."""
    out = {u.lower(): u for u in URTEILE + URTEILE_WAYSTONE}
    for s in liste()[1:]:
        for u in URTEILE + URTEILE_WAYSTONE:
            if w := katalog(s["code"]).get("server", {}).get(u):
                out.setdefault(w.lower(), u)
    return out


@functools.cache
def urteil_gruppe(waystones: bool = False) -> str:
    """Regex-Teil für alle Urteilswörter. Fremde Wörter nie vor einem Bindestrich: „**Craft-Hinweis**“ ist kein Urteil."""
    erlaubt = URTEILE + (URTEILE_WAYSTONE if waystones else ())
    fremd = [w for w, u in _urteil_woerter().items() if u in erlaubt and w != u.lower()]
    return "|".join([rf"{u}\b" for u in erlaubt] + [rf"{re.escape(w[:1].upper() + w[1:])}(?![\w-])" for w in sorted(fremd, key=len, reverse=True)])


def kanonisch(w: str) -> str:
    return _urteil_woerter().get(w.lower(), w)


# --- Anfrage an die KI --------------------------------------------------------------------------------------------

def an_ki(prompt: str, system: str) -> tuple[str, str]:
    """Anfrage für die eingestellte Sprache. Auf Deutsch unverändert."""
    if code() == "de":
        return prompt, system
    n = name()
    fett = re.compile(r"\*\*(" + "|".join(URTEILE + URTEILE_WAYSTONE) + r")(:?)\*\*")
    prompt, system = (fett.sub(lambda m: f"**{wort(m.group(1))}{m.group(2)}**", t) for t in (prompt, system))
    begriffe = ", ".join(f"{b} = {wort(b)}" for b in BEGRIFFE if wort(b) != b)
    system = system.replace("Antworte auf Deutsch", f"Antworte auf {n}") + (
        f"\n\n# Antwortsprache: {n}\nDer Spieler liest {n}, nicht Deutsch. Schreib alles, was er zu sehen bekommt, auf {n}: Überschriften, Urteile, "
        "Stichpunkte, Begründungen und freie Texte in JSON-Feldern. Das gilt auch, wenn Wissen, Verlauf oder frühere Antworten deutsch sind oder dort "
        "deutsche Antworten verlangt werden. An den Regeln und an deinen Urteilen ändert die Sprache nichts. Unverändert bleiben JSON-Schlüssel, "
        "vorgegebene Auswahlwerte und alle Namen von Items, Mods, Skills, Quests und Gebieten."
        + (f"\nFeste Begriffe: {begriffe}." if begriffe else ""))
    return f"{prompt}\n\n(Alle Texte in deiner Antwort auf {n}.)", system
