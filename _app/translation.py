"""Language for everything the AI writes and for fixed words that the server itself stores in files.

The texts in the code are English. Every other language is a file in static/languages/, and what is missing there appears in English.
static/language.js translates the interface by the same rules and with the same files. Until December 2026 the texts in the code were
German, and the app stored them in the files of the profiles. They are recognised in every language with the help of de.json.

The questions to the AI are always English, whatever the language of the app is, so that it judges by the same rules for everybody. It answers
in the language of the app right away (for_answer), or in English if the player prefers that. The verdicts are fixed English words, the
interface translates them. When reading answers, the app knows the verdicts in all languages: this way old answers stay valid.
"""
from __future__ import annotations

import codecs
import collections
import functools
import json
import os
import re
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

FOLDER = Path(__file__).resolve().parent / "static" / "languages"
DEFAULT = "en"
ENGLISH = {"_name": "English", "_locale": "en-GB", "_ai_name": "English", "texts": {}, "server": {}}
CONTEXT = "\x04"  # "Unknown slot.\x04setup": what follows tells two equal English texts apart. In the language files it is written as "|"
VERDICTS = ("Equip", "Buy", "Craft", "Keep", "Discard")
VERDICTS_WAYSTONE = ("Run", "Reroll")
# Terms of the app that should always be called the same in answers (translation from the language file)
TERMS = ("Weapon", "Offhand", "Helmet", "Body Armour", "Gloves", "Boots", "Belt", "Amulet", "Life Flask", "Mana Flask", "Prefix", "Suffix",
         "Life", "Fire", "Cold", "Lightning", "Strength", "Dexterity", "Intelligence", "Resistances", "uncapped", "attribute trap", "Act", "Stash",
         "Loot", "Vendor", "Passive Tree", "current tree", "target tree", "Ascendancy", "salvage", "Next steps")
_active: dict = {"code": DEFAULT, "answers_english": False}


def _old_windows(e: UnicodeError) -> tuple[str, int]:
    return e.object[e.start:e.end].decode("cp1252", "replace"), e.end


codecs.register_error("old windows", _old_windows)


UTF16 = (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)
PATIENCE_S = 1.0


def patiently(job, *arguments):
    """Windows refuses to replace a file while somebody reads it, and to open one that is just being replaced. Both only take a moment."""
    until = time.monotonic() + PATIENCE_S
    while True:
        try:
            return job(*arguments)
        except PermissionError:
            if time.monotonic() > until:
                raise
            time.sleep(.005)


def _between(p: Path) -> bool:
    """While Windows replaces a file, the old one can be gone before the new one has its name. Measured up to a tenth of a second, a few times in ten thousand."""
    try:
        if time.time() - p.with_suffix(p.suffix + ".tmp").stat().st_mtime < 5:  # an older one was left behind by a crash
            return True
    except OSError:
        pass
    return p.exists()


def _there(p: Path, job):
    while True:
        try:
            return patiently(job)
        except FileNotFoundError:
            if not _between(p):
                raise
            time.sleep(.005)


def read_bytes(p: Path) -> bytes:
    """FileNotFoundError only if the file is really not there, and not just being replaced."""
    return _there(p, p.read_bytes)


def stat(p: Path) -> os.stat_result:
    return _there(p, p.stat)


def exists(p: Path) -> bool:
    """For files the app writes. Whoever believes too early that there is none would start with an empty one."""
    try:
        return bool(stat(p))
    except OSError:
        return False


def save(p: Path, text: str) -> None:
    """Replaces a file in one step. The new one is really on the disk before it gets the name: after a power failure there is the old or the new content, never an empty file."""
    tmp = p.with_suffix(p.suffix + ".tmp")
    with open(tmp, "wb") as f:
        f.write(text.encode("utf-8"))
        f.flush()
        os.fsync(f.fileno())
    patiently(os.replace, tmp, p)


def read_text(p: Path) -> str:
    """A file the player can have changed, whatever their editor makes of it: a mark at the start, UTF-16, or letters in the old encoding of Windows."""
    raw = read_bytes(p)
    text = raw.decode("utf-16" if raw[:2] in UTF16 else "utf-8-sig", "old windows")
    return text.replace("\r\n", "\n").replace("\r", "\n")


@functools.cache
def catalog(code: str) -> dict:
    """Language file as it is. English has none, its texts are in the code."""
    if code == DEFAULT:
        return ENGLISH
    try:
        k = json.loads(read_text(FOLDER / f"{code}.json"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {"texts": {}, "server": {}}
    return {**k, **{part: {a: b for a, b in k.get(part, {}).items() if b} for part in ("texts", "server")}}


@functools.cache
def messages(code: str) -> dict[str, str]:
    """Server texts for ls() and LS(): {text as the app made it: text in this language}. Besides the English texts of the code there are
    the German ones that the app stored until December 2026."""
    own, out = catalog(code), {}

    def target(part: str, english: str, german: str) -> str:
        t = own[part].get(english) or english.split("|")[0]
        for n in re.findall(r"\{(\d+)=\}", german):  # text by the player: never translate it, whatever the file says
            t = t.replace(f"{{{n}}}", f"{{{n}=}}")
        return t
    for part in ("texts", "server") if code != "de" else ():
        for english, german in catalog("de")[part].items():
            if not re.search(r"\{\d+[?!]|<" if part == "server" else r"[{<]", german):
                out[german.replace("=}", "}")] = target(part, english, german)
    for english, german in catalog("de")["server"].items():
        out[english.replace("|", CONTEXT)] = target("server", english, german)
    return out


def languages() -> list[dict]:
    """All languages, English first. An en.json can be left over from an older version."""
    codes = [DEFAULT, *sorted(p.stem for p in FOLDER.glob("*.json") if p.stem != DEFAULT)]
    return [{"code": c, "name": catalog(c).get("_name") or c} for c in codes]


def activate(code: str) -> None:
    _active["code"] = code


def answers_english(on: bool | None = None) -> bool:
    """Setting “AI answers in English”: for models that write other languages badly."""
    if on is not None:
        _active["answers_english"] = on
    return _active["answers_english"]


def answer_code() -> str:
    """Language the AI writes in."""
    return DEFAULT if answers_english() else code()


def code() -> str:
    return _active["code"]


def name() -> str:
    """Name of the language the AI writes in, for the instruction to it, e.g. “German (Deutsch)”."""
    k = catalog(answer_code())
    return k.get("_ai_name") or k.get("_name") or answer_code()


def word(text: str, language: str | None = None) -> str:
    """Fixed text in the selected language, English without a translation."""
    k = catalog(language or code())
    return k["server"].get(text) or k["texts"].get(text) or text


def _insert(target: str, value) -> str:
    """Fills in placeholders, same rules as in language.js: {0}, {0=} unchanged, {0?s} and {0!s} only with or without a value."""
    def replace(m: re.Match) -> str:
        if m.group(2):
            return m.group(3) if (m.group(2) == "?") == bool(value(int(m.group(1)), False)) else ""
        return value(int(m.group(4)), bool(m.group(5)))
    return re.sub(r"\{(\d+)([?!])([^{}]*)\}|\{(\d+)(=?)\}", replace, target)


# Texts of the game and of the app are both English. After “+” and before “%” or “skills” only a number counts as an inserted value,
# otherwise “+{0} Life” would match “+20 to maximum Life”
BEFORE_UNIT = re.compile(r" ?%| [Ss]kills$")


@functools.cache
def _patterns(code: str) -> list[tuple[re.Pattern, list[int], str]]:
    out = []
    for text, target in messages(code).items():
        if numbers := [int(n) for n in re.findall(r"\{(\d+)\}", text)]:
            fixed = re.split(r"\{\d+\}", text)
            values = [r"(-?[\d.,]+)" if a.endswith("+") or BEFORE_UNIT.match(b) else "(.*?)" for a, b in zip(fixed, fixed[1:])]
            rx = "".join(re.escape(a) + b for a, b in zip(fixed, [*values, ""]))
            out.append((re.compile(rx, re.S), numbers, target, len("".join(fixed))))
    return [x[:3] for x in sorted(out, key=lambda x: -x[3])]


@functools.lru_cache(5000)
def _translate(text: str, code: str) -> str | None:
    """None if the text is unknown."""
    if not text.strip():
        return text
    if t := messages(code).get(text) or catalog(code)["texts"].get(text):
        return t

    def by_pattern(only_player_texts: bool) -> str | None:
        for rx, numbers, target in _patterns(code):
            if ("=}" in target or not only_player_texts) and (m := rx.fullmatch(text)):
                def value(n: int, raw: bool) -> str:
                    w = m.group(numbers.index(n) + 1) if n in numbers else ""  # noqa: B023 - used right away
                    return w if raw else _translate(w, code) or w
                return _insert(target, value)
        return None
    if (t := by_pattern(True)) is not None:
        return t
    if ", " in text:  # enumeration: only if every part can be translated
        parts = [_translate(x, code) for x in text.split(", ")]
        if None not in parts:
            return ", ".join(parts)
    if (t := by_pattern(False)) is not None:
        return t
    for between in (" · ", OR):
        if between in text:
            return (between if between != OR else f" {word('or', code)} ").join(_translate(x, code) or x for x in text.split(between))
    return text.split(CONTEXT)[0] if CONTEXT in text else None


def ls(text: str) -> str:
    """A message with inserted values in the selected language, like LS() in language.js. Unknown texts stay as they are."""
    t = _translate(text, code())
    return text if t is None else t


def english(text: str) -> str:
    """The English text of a message that the app stored in another language, for the questions to the AI. Texts by the player stay as they are."""
    t = _translate(text, DEFAULT)
    return text if t is None else t


def with_names(text: str, shown) -> str:
    """The English text of a message, and what was inserted there as shown() gives it back: “Reached Act 3 (from the game log: Giftgruft)”. Texts by the player stay as they are."""
    text = english(text)
    if text in messages(DEFAULT):
        return text
    for only_player_texts in (True, False):  # the same order as above
        for rx, numbers, target in _patterns(DEFAULT):
            if ("=}" in target or not only_player_texts) and (m := rx.fullmatch(text)):
                def value(n: int, raw: bool) -> str:
                    w = m.group(numbers.index(n) + 1) if n in numbers else ""  # noqa: B023 - used right away
                    return w if raw or not w.strip() else with_names(w, shown)
                return _insert(target, value)
    return shown(text)


OR = " \u2060or "  # between alternatives in a message. The invisible character tells it apart from an “or” in a text of the game


RECENT: collections.deque = collections.deque(maxlen=40)  # the last messages about something that did not work, in English, for the self-test
_PROBLEM = re.compile(r"(?i)\berror\b|\bnot (?:loaded|updated|reachable|found|installed|saved|added|available|possible)|could not|cannot|failed|postponed|skipped|unknown")


def problem(e: Exception, what: str) -> None:
    """An error nobody has expected: what it was and where in the code. Only for the log and the self-test, so it stays in English."""
    if isinstance(e, ConnectionError):  # the page was closed or loaded again before the answer was there
        return
    frames = [f for f in traceback.extract_tb(e.__traceback__) if Path(f.filename).parent == Path(__file__).resolve().parent]
    place = f" in {Path(frames[-1].filename).name}:{frames[-1].lineno} ({frames[-1].name})" if frames else ""
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {what}: {type(e).__name__}: {e}{place}"
    RECENT.append(line)
    print(line.encode("ascii", "replace").decode("ascii"))


def report(text: str, stamp: bool = True) -> None:
    """A line in the log (armory.log or console), in the selected language."""
    if _PROBLEM.search(text) or sys.exc_info()[1]:  # whoever writes a line while an error is being handled writes about that error: “Card on top of the game: …”
        if RECENT and RECENT[-1][21:] == text:  # the same every few seconds would push out all others
            RECENT.pop()
        RECENT.append(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {text}")
    line = (f"{datetime.now():%Y-%m-%d %H:%M:%S}  " if stamp else "") + ls(text)
    try:
        print(line)
    except UnicodeEncodeError:  # a console without these characters, for example an item from a Japanese game
        print(line.encode("ascii", "replace").decode("ascii"))


def in_all_languages(text: str) -> list[str]:
    """English and all translations, to find headings that were written earlier."""
    return list(dict.fromkeys([text, *(word(text, s["code"]) for s in languages()[1:])]))


# --- Reading verdicts ------------------------------------------------------------------------------------------

@functools.cache
def _verdict_words() -> dict[str, str]:
    """Word for a verdict in lower case → English verdict that the app works with."""
    out = {u.lower(): u for u in VERDICTS + VERDICTS_WAYSTONE}
    for s in languages()[1:]:
        for u in VERDICTS + VERDICTS_WAYSTONE:
            if w := catalog(s["code"])["server"].get(u):
                out.setdefault(w.lower(), u)
    return out


@functools.cache
def verdict_group(waystones: bool = False) -> str:
    """Regex part for all words for verdicts. Never before a hyphen: “**Craft-Hinweis**” is not a verdict, and neither is “**Keep in mind**”. Only the
    German words may be followed by one, the AI always wrote them that way."""
    allowed = VERDICTS + (VERDICTS_WAYSTONE if waystones else ())
    german_words = [word(u, "de") for u in allowed]
    others = [w for w, u in _verdict_words().items() if u in allowed and w not in {g.lower() for g in german_words}]
    return "|".join([rf"{g}\b" for g in german_words] + [rf"{re.escape(w[:1].upper() + w[1:])}(?![\w-]|\s+in\s+mind\b)" for w in sorted(others, key=len, reverse=True)])


def canonical(w: str) -> str:
    words, w_ = _verdict_words(), w.replace("İ", "i").lower()  # “EQUİP”
    return words.get(w_) or next((u for x, u in words.items() if x.replace("ı", "i") == w_), w)  # “SATIN AL”: the small letter of the Turkish I is ı


# --- Request to the AI --------------------------------------------------------------------------------------------

def for_answer(prompt: str, system: str) -> tuple[str, str]:
    """Adds the language of the answer to a request. The request itself is always English."""
    if answer_code() == DEFAULT:
        return prompt, system + "\n\nAnswer in English, even if the knowledge, the history or earlier answers are in another language."
    n = name()
    terms = ", ".join(f"{b} = {word(b)}" for b in TERMS if word(b) != b)
    system += (f"\n\n# Language of your answer: {n}\nThe player reads {n}. Write everything the player gets to see in {n}: headings, bullet points, reasons and "
               "free texts in JSON fields. The language changes nothing about the rules and your verdicts. Some things stay in English exactly as they are: "
               f"the verdicts ({', '.join(f'**{u}**' for u in VERDICTS + VERDICTS_WAYSTONE)}), JSON keys, given choices, and all names of items, modifiers, "
               "skills, quests and areas." + (f"\nFixed terms: {terms}." if terms else ""))
    return f"{prompt}\n\n(Write all texts of your answer in {n}. Verdicts and names stay in English.)", system
