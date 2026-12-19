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

FOLDER = Path(__file__).resolve().parent / "static" / "languages"
DEFAULT = "en"
VERDICTS = ("Anlegen", "Kaufen", "Craften", "Aufheben", "Weg")
VERDICTS_WAYSTONE = ("Laufen", "Umrollen")
# terms of the app that should always be called the same in answers (translation from the language file)
TERMS = ("Waffe", "Offhand", "Helm", "Brust", "Handschuhe", "Stiefel", "Gürtel", "Amulett", "Lebens-Flask", "Mana-Flask", "Präfix", "Suffix",
         "Leben", "Feuer", "Kälte", "Blitz", "Stärke", "Geschick", "Intelligenz", "Resistenzen", "ungekappt", "Attribut-Falle", "Akt", "Lager",
         "Beute", "Händler", "Passivbaum", "Ist-Baum", "Ziel-Baum", "Aszendenz", "zerlegen", "Als Nächstes")
_active: dict = {"code": "de", "katalog": {}}


@functools.cache
def catalog(code: str) -> dict:
    """Language file; what is missing or empty there comes from the English one."""
    try:
        k = json.loads((FOLDER / f"{code}.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    if code != DEFAULT:
        base = catalog(DEFAULT)
        for part in ("texte", "server"):
            k[part] = {**base.get(part, {}), **{a: b for a, b in k.get(part, {}).items() if b}}
    return k


def languages() -> list[dict]:
    """All languages, German first: canonical() and in_all_languages() rely on that."""
    return [{"code": "de", "name": "Deutsch"}] + [{"code": p.stem, "name": catalog(p.stem).get("_name") or p.stem} for p in sorted(FOLDER.glob("*.json"))]


def activate(code: str) -> None:
    _active.update(code=code, katalog={} if code == "de" else catalog(code))


def code() -> str:
    return _active["code"]


def name() -> str:
    """Name of the language in an instruction to the AI, e.g. “Englisch (English)”."""
    return "Deutsch" if code() == "de" else _active["katalog"].get("_ki_name") or _active["katalog"].get("_name") or code()


def _look_up(k: dict, text: str) -> str:
    return k.get("server", {}).get(text) or k.get("texte", {}).get(text) or ""


def word(text: str) -> str:
    """Fixed text in the selected language, German without a translation."""
    return _look_up(_active["katalog"], text) or text


def _insert(target: str, value) -> str:
    """Fills in placeholders, same rules as in language.js: {0}, {0=} unchanged, {0?s} and {0!s} only with or without a value."""
    def replace(m: re.Match) -> str:
        if m.group(2):
            return m.group(3) if (m.group(2) == "?") == bool(value(int(m.group(1)), False)) else ""
        return value(int(m.group(4)), bool(m.group(5)))
    return re.sub(r"\{(\d+)([?!])([^{}]*)\}|\{(\d+)(=?)\}", replace, target)


@functools.cache
def _patterns(code: str) -> list[tuple[re.Pattern, list[int], str]]:
    out = []
    for text, target in catalog(code).get("server", {}).items():
        if numbers := [int(n) for n in re.findall(r"\{(\d+)\}", text)]:
            out.append((re.compile("(.*?)".join(map(re.escape, re.split(r"\{\d+\}", text))), re.S), numbers, target, len(re.sub(r"\{\d+\}", "", text))))
    return [x[:3] for x in sorted(out, key=lambda x: -x[3])]


def ls(text: str, inner: bool = False) -> str:
    """A message with inserted values in the selected language, like LS() in language.js. Unknown texts stay as they are."""
    if code() == "de" or not text.strip():
        return text
    if t := _look_up(_active["katalog"], text):
        return t

    def by_pattern(only_player_texts: bool) -> str | None:
        for rx, numbers, target in _patterns(code()):
            if ("=}" in target or not only_player_texts) and (m := rx.fullmatch(text)):
                return _insert(target, lambda n, raw: (lambda w: w if raw else ls(w, True))(m.group(numbers.index(n) + 1) if n in numbers else ""))
        return None
    if (t := by_pattern(True)) is not None:
        return t
    if ", " in text:  # enumeration: only if every part can be translated
        parts = [(x, ls(x, True)) for x in text.split(", ")]
        if all(a != b for a, b in parts):
            return ", ".join(b for _, b in parts)
    if (t := by_pattern(False)) is not None:
        return t
    if " · " in text:
        return " · ".join(ls(x, True) for x in text.split(" · "))
    if inner and " oder " in text and not re.search(r"[.!?] ", text):  # “A oder B” only in inserted values, never in whole sentences
        return f" {word('oder')} ".join(ls(x, True) for x in text.split(" oder "))
    return text


def report(text: str, stamp: bool = True) -> None:
    """A line in the log (armory.log or console), in the selected language."""
    print((f"{datetime.now():%Y-%m-%d %H:%M:%S}  " if stamp else "") + ls(text))


def in_all_languages(text: str) -> list[str]:
    """German and all translations, to find headings that were written earlier."""
    return list(dict.fromkeys([text, *(t for s in languages()[1:] if (t := _look_up(catalog(s["code"]), text)))]))


# --- Reading verdicts ------------------------------------------------------------------------------------------

@functools.cache
def _verdict_words() -> dict[str, str]:
    """Word for a verdict in lower case → German verdict that the app works with."""
    out = {u.lower(): u for u in VERDICTS + VERDICTS_WAYSTONE}
    for s in languages()[1:]:
        for u in VERDICTS + VERDICTS_WAYSTONE:
            if w := catalog(s["code"]).get("server", {}).get(u):
                out.setdefault(w.lower(), u)
    return out


@functools.cache
def verdict_group(waystones: bool = False) -> str:
    """Regex part for all words for verdicts. Never match words of other languages before a hyphen: “**Craft-Hinweis**” is not a verdict."""
    allowed = VERDICTS + (VERDICTS_WAYSTONE if waystones else ())
    foreign = [w for w, u in _verdict_words().items() if u in allowed and w != u.lower()]
    return "|".join([rf"{u}\b" for u in allowed] + [rf"{re.escape(w[:1].upper() + w[1:])}(?![\w-])" for w in sorted(foreign, key=len, reverse=True)])


def canonical(w: str) -> str:
    return _verdict_words().get(w.lower(), w)


# --- Request to the AI --------------------------------------------------------------------------------------------

def to_ai(prompt: str, system: str) -> tuple[str, str]:
    """A request for the selected language. Unchanged in German."""
    if code() == "de":
        return prompt, system
    n = name()
    bold = re.compile(r"\*\*(" + "|".join(VERDICTS + VERDICTS_WAYSTONE) + r")(:?)\*\*")
    prompt, system = (bold.sub(lambda m: f"**{word(m.group(1))}{m.group(2)}**", t) for t in (prompt, system))
    terms = ", ".join(f"{b} = {word(b)}" for b in TERMS if word(b) != b)
    system = system.replace("Antworte auf Deutsch", f"Antworte auf {n}") + (
        f"\n\n# Antwortsprache: {n}\nDer Spieler liest {n}, nicht Deutsch. Schreib alles, was er zu sehen bekommt, auf {n}: Überschriften, Urteile, "
        "Stichpunkte, Begründungen und freie Texte in JSON-Feldern. Das gilt auch, wenn Wissen, Verlauf oder frühere Antworten deutsch sind oder dort "
        "deutsche Antworten verlangt werden. An den Regeln und an deinen Urteilen ändert die Sprache nichts. Unverändert bleiben JSON-Schlüssel, "
        "vorgegebene Auswahlwerte und alle Namen von Items, Mods, Skills, Quests und Gebieten."
        + (f"\nFeste Begriffe: {terms}." if terms else ""))
    return f"{prompt}\n\n(Alle Texte in deiner Antwort auf {n}.)", system
