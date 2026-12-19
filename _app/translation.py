"""Language for everything the AI writes and for fixed words that the server itself stores in files.

English is the default language and the fallback for everything that is missing in another language. The texts in the code
are German, they serve as keys. static/language.js translates the interface, both use the files in static/languages/. The questions
to the AI stay German, so that it judges by the same rules in every language. For other languages only the words for the verdicts
in that language and the instruction about the language of the answer are added. Inside the app the verdicts are always German,
they are read in all languages: this way old answers stay valid after a change of the language.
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
# terms of the app that should always be called the same in answers (translation from the language file)
BEGRIFFE = ("Waffe", "Offhand", "Helm", "Brust", "Handschuhe", "Stiefel", "Gürtel", "Amulett", "Lebens-Flask", "Mana-Flask", "Präfix", "Suffix",
            "Leben", "Feuer", "Kälte", "Blitz", "Stärke", "Geschick", "Intelligenz", "Resistenzen", "ungekappt", "Attribut-Falle", "Akt", "Lager",
            "Beute", "Händler", "Passivbaum", "Ist-Baum", "Ziel-Baum", "Aszendenz", "zerlegen", "Als Nächstes")
_aktiv: dict = {"code": "de", "katalog": {}}


@functools.cache
def katalog(code: str) -> dict:
    """Language file; what is missing or empty there comes from the English one."""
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
    """All languages, German first: kanonisch() and in_allen_sprachen() rely on that."""
    return [{"code": "de", "name": "Deutsch"}] + [{"code": p.stem, "name": katalog(p.stem).get("_name") or p.stem} for p in sorted(ORDNER.glob("*.json"))]


def aktivieren(code: str) -> None:
    _aktiv.update(code=code, katalog={} if code == "de" else katalog(code))


def code() -> str:
    return _aktiv["code"]


def name() -> str:
    """Name of the language in an instruction to the AI, e.g. “Englisch (English)”."""
    return "Deutsch" if code() == "de" else _aktiv["katalog"].get("_ki_name") or _aktiv["katalog"].get("_name") or code()


def _nachschlagen(k: dict, text: str) -> str:
    return k.get("server", {}).get(text) or k.get("texte", {}).get(text) or ""


def wort(text: str) -> str:
    """Fixed text in the selected language, German without a translation."""
    return _nachschlagen(_aktiv["katalog"], text) or text


def _einsetzen(ziel: str, wert) -> str:
    """Fills in placeholders, same rules as in language.js: {0}, {0=} unchanged, {0?s} and {0!s} only with or without a value."""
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
    """A message with inserted values in the selected language, like LS() in language.js. Unknown texts stay as they are."""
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
    if ", " in text:  # enumeration: only if every part can be translated
        teile = [(x, ls(x, True)) for x in text.split(", ")]
        if all(a != b for a, b in teile):
            return ", ".join(b for _, b in teile)
    if (t := nach_muster(False)) is not None:
        return t
    if " · " in text:
        return " · ".join(ls(x, True) for x in text.split(" · "))
    if innen and " oder " in text and not re.search(r"[.!?] ", text):  # “A oder B” only in inserted values, never in whole sentences
        return f" {wort('oder')} ".join(ls(x, True) for x in text.split(" oder "))
    return text


def melden(text: str, zeit: bool = True) -> None:
    """A line in the log (armory.log or console), in the selected language."""
    print((f"{datetime.now():%Y-%m-%d %H:%M:%S}  " if zeit else "") + ls(text))


def in_allen_sprachen(text: str) -> list[str]:
    """German and all translations, to find headings that were written earlier."""
    return list(dict.fromkeys([text, *(t for s in liste()[1:] if (t := _nachschlagen(katalog(s["code"]), text)))]))


# --- Reading verdicts ------------------------------------------------------------------------------------------

@functools.cache
def _urteil_woerter() -> dict[str, str]:
    """Word for a verdict in lower case → German verdict that the app works with."""
    out = {u.lower(): u for u in URTEILE + URTEILE_WAYSTONE}
    for s in liste()[1:]:
        for u in URTEILE + URTEILE_WAYSTONE:
            if w := katalog(s["code"]).get("server", {}).get(u):
                out.setdefault(w.lower(), u)
    return out


@functools.cache
def urteil_gruppe(waystones: bool = False) -> str:
    """Regex part for all words for verdicts. Never match words of other languages before a hyphen: “**Craft-Hinweis**” is not a verdict."""
    erlaubt = URTEILE + (URTEILE_WAYSTONE if waystones else ())
    fremd = [w for w, u in _urteil_woerter().items() if u in erlaubt and w != u.lower()]
    return "|".join([rf"{u}\b" for u in erlaubt] + [rf"{re.escape(w[:1].upper() + w[1:])}(?![\w-])" for w in sorted(fremd, key=len, reverse=True)])


def kanonisch(w: str) -> str:
    return _urteil_woerter().get(w.lower(), w)


# --- Request to the AI --------------------------------------------------------------------------------------------

def an_ki(prompt: str, system: str) -> tuple[str, str]:
    """A request for the selected language. Unchanged in German."""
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
