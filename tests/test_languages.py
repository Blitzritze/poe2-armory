"""The language files and how the pages use them. Needs Node.js for the parts of the interface. Run: python -m unittest discover tests"""
import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.path.insert(0, str(ROOT / "_app" / "tools"))
sys.dont_write_bytecode = True
import languages as tool  # noqa: E402
import translation  # noqa: E402

FILES = sorted((ROOT / "_app/static/languages").glob("*.json"))
VERDICTS = translation.VERDICTS + translation.VERDICTS_WAYSTONE
# Runs the scripts of the page without a browser and prints what the settings show for a language
PANEL = r"""
const fs = require('fs'), vm = require('vm'), [app, code, reviewed] = process.argv.slice(1);
const read = c => JSON.parse(fs.readFileSync(`${app}/static/languages/${c}.json`, 'utf8')), german = read('de');
const own = code === 'en' ? null : { ...read(code === 'de' || reviewed === 'file' ? code : 'de'), ...(reviewed === 'file' ? {} : { _reviewed: reviewed === 'true' }) };
const element = { dataset: {}, textContent: '' }, html = { dataset: {} }, nothing = () => {};
const window = { LANGUAGE: { code, own, german, choice: code, version: '1.0.0', list: ['en', 'de', 'pt', 'zh'].map(c => ({ code: c, name: c })) }, addEventListener: nothing, dispatchEvent: nothing };
const page = vm.createContext({ window, document: { documentElement: html, addEventListener: nothing, getElementById: () => element, querySelectorAll: () => [] },
  localStorage: { getItem: () => null, setItem: nothing }, esc: s => String(s ?? ''), fillUpdateChoice: nothing, redraw: nothing, Event: class {} });
for (const f of ['language.js', 'theme.js']) vm.runInContext(fs.readFileSync(`${app}/static/${f}`, 'utf8'), page);
console.log(JSON.stringify({ lang: html.lang, panel: vm.runInContext('languageChoiceHtml()', page) }));
"""


def panel(code: str, reviewed: str = "file") -> dict:
    r = subprocess.run(["node", "-e", PANEL, (ROOT / "_app").as_posix(), code, reviewed], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


class Files(unittest.TestCase):
    def test_fields(self):
        for p in FILES:
            d = json.loads(p.read_text(encoding="utf-8"))
            for field, kind in (("_name", str), ("_locale", str), ("_ai_name", str), ("_reviewed", bool), ("texts", dict), ("server", dict)):
                self.assertIsInstance(d.get(field), kind, f"{p.name}: {field}")
        self.assertIs(translation.catalog("de")["_reviewed"], True)

    def test_the_guide_names_the_part_of_the_settings(self):
        guide, page = (ROOT / "docs/languages.md").read_text(encoding="utf-8"), (ROOT / "_app/static/index.html").read_text(encoding="utf-8")
        named = re.findall(r"under \*\*([^*]+)\*\*", guide)
        self.assertIn("Look and language", named)
        for name in set(named):
            self.assertIn(name, page)

    def test_new_file_is_not_reviewed(self):
        folder = Path(tempfile.mkdtemp())
        try:
            shutil.copy2(ROOT / "_app/static/languages/de.json", folder)
            with mock.patch.object(tool, "LANGUAGES", folder), mock.patch.object(tool, "node", lambda *a, **k: {"Save": "x"}), contextlib.redirect_stdout(io.StringIO()):
                tool.new("xx", "Test")
            d = json.loads((folder / "xx.json").read_text(encoding="utf-8"))
            self.assertEqual((d["_name"], d["_reviewed"], d["texts"]), ("Test", False, {"Save": "Save"}))
        finally:
            shutil.rmtree(folder)

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_a_wrong_placeholder_is_named(self):
        """The text has {0}, its translation {7}. The page took the whole message for the value and translated it again and again. The tool broke off at the same place and could not say which line is wrong."""
        folder, key, out = Path(tempfile.mkdtemp()), "Language of the game: {0}", io.StringIO()
        try:
            for name in ("de.json", "fr.json"):
                shutil.copy2(ROOT / "_app/static/languages" / name, folder)
            d = json.loads((folder / "fr.json").read_text(encoding="utf-8"))
            d["server"][key] = "Langue du jeu : {7}"
            (folder / "fr.json").write_text(json.dumps(d), encoding="utf-8")
            with mock.patch.object(tool, "LANGUAGES", folder), contextlib.redirect_stdout(out):
                self.assertEqual(tool.check(), 1)
            self.assertIn(f"placeholder that the source does not have: {key}\n", out.getvalue())
            self.assertTrue(out.getvalue().endswith("\n1 problem(s).\n"), out.getvalue()[-200:])
        finally:
            shutil.rmtree(folder)

    def test_words_that_the_game_writes_on_items(self):
        """Whoever plays in their own language reads the word that stands on the item, not the English one or another translation of it."""
        german = translation.catalog("de")
        for part in ("texts", "server"):
            for key, text in german[part].items():
                if re.search(r"\b(rare|magic|unique|fractured|sanctified|corrupted|desecrated|Reforging Bench|Well of Souls)\b", text, re.I):
                    self.assertIn(key, german["_same_as_game"][part], text)
                    self.assertNotEqual(german["_same_as_game"][part][key], text)
        for code, words in {"de": {"Corrupts it.": "verderb", "it sanctifies": "heilig", "desecrated": "entweiht", "replaces every modifier with": "verderb"}, "zh": {"Corrupts it.": "汙染"},
                            "th": {"Corrupts it.": "มลทิน", "it sanctifies": "พิสุทธิ์", "only the implicit": "แฝง", "replaces every modifier with": "มลทิน"}}.items():
            own = translation.catalog(code)
            for start, word in words.items():
                key = next(k for k in own["texts"] if k.startswith(start))
                self.assertIn(word, own["_same_as_game"]["texts"].get(key, own["texts"][key]).lower(), f"{code}: {key[:40]}")

    def test_words_of_the_game_on_the_page_as_well(self):
        """The same text can come from the server or stand on the page. The word of the game has to be known in both parts."""
        for f in sorted(translation.FOLDER.glob("*.json")):
            own = json.loads(f.read_text(encoding="utf-8"))
            if words := own.get("_same_as_game"):
                for part, other in (("texts", "server"), ("server", "texts")):
                    self.assertEqual([k for k in words[other] if k in own[part] and own[part][k] == own[other].get(k) and words[part].get(k) != words[other][k]], [], f"{f.stem}, {part}")

    def test_acts_as_in_the_game(self):
        """The game writes “第 1 章”, “บทที่ 1” and “액트 1”."""
        for code, wrong in {"zh": r"章節 [{\d]", "th": "องก์", "ko": r"[\d}]\s?막"}.items():
            own = translation.catalog(code)
            found = [t for part in ("texts", "server") for t in [*own[part].values(), *own["_same_as_game"][part].values()] if re.search(wrong, t)]
            self.assertEqual(found, [], code)

    def test_damage_and_defences_as_in_the_game(self):
        """“Chance to deflect” was a chance of refraction in Korean. The words here are those of the modifiers in each language of the game."""
        ailments = {"de": "Beeinträchtigungen", "es": "estados alterados", "pt": "afecções", "th": "สถานะเจ็บป่วย"}
        for code, words in {"de": {"Chance to deflect": "abzuwenden", "(minions)": "Kreaturen"}, "fr": {"Chance to evade": "évasion"},
                            "es": {"Without charges and": "quemadura", "Damage over time {0}": "degenerativo"},
                            "pt": {"Chance to deflect": "defletir", "Stun Threshold": "Resistência-limite", "Damage over time {0}": "degenerativo", "Damage over time": "degenerativo"},
                            "ru": {"Damage over time {0}": "Постепенный урон", "In brackets: against {0}": "враг: {0}"}, "ko": {"Chance to deflect": "튕겨낼"}, "ja": {"Chance to deflect": "受け流し"},
                            "th": {"Chance to deflect": "ปัดป้อง", "Chance to evade": "หลบหลีก", "Stun Threshold": "สตัน", "(minions)": "มิเนียน",
                                   "Life and defences": "พลังชีวิต", "As in the skill window": "พลังชีวิตและมานาเต็ม", "A single hit up to": "พลังชีวิตเต็ม"}}.items():
            texts = translation.catalog(code)["texts"]
            for start in ("Without charges and without ailments", "Ailments, stunning enemies", "It can still be good: area, duration, ailments") if code in ailments else ():
                self.assertIn(ailments[code], next(t for k, t in texts.items() if k.startswith(start)).replace("Afecções", "afecções"), f"{code}: {start}")
            for start, word in words.items():
                self.assertIn(word, texts.get(start) or next(t for k, t in texts.items() if k.startswith(start)), f"{code}: {start}")

    def test_a_support_has_one_name_in_a_skill(self):
        """If the game runs in the same language, the button says “asistencia” like the game, but the heading above the buttons still said “support” in Spanish, French, Korean, Portuguese and Thai."""
        for code in sorted(p.stem for p in (ROOT / "_app/static/languages").glob("*.json")):
            own = translation.catalog(code).get("_same_as_game", {}).get("texts", {})
            self.assertEqual("Remove a support:" in own, "Remove support" in own, code)

    def test_the_tab_has_one_name(self):
        """In Portuguese a text sent the player to a tab “saque”, but the tab is called “Loot”."""
        texts = translation.catalog("pt")["texts"]
        self.assertIn(f"aba {texts['Loot']}", next(t for k, t in texts.items() if k.startswith("Copy an item in the game: the loot tab")))

    def test_tabs_of_the_stash(self):
        """Their names come from a layout file, which the tool for the languages does not read. “Augments” and “Wombgifts” were in none of the languages."""
        tabs = json.loads((ROOT / "_app/static/layout/stash.json").read_text(encoding="utf-8"))["tabs"]
        names = sorted({n for t in tabs for n in (t["title"], t.get("group")) if n})
        for p in FILES:
            d = translation.catalog(p.stem)
            self.assertEqual([n for n in names if n not in d["server"] and n not in d["texts"]], [], p.name)

    def test_a_sentence_added_to_another_one(self):
        """“250 characters” + “. That is too long …”: in Thai a blank separates two sentences, and it was missing."""
        for p in FILES:
            d = json.loads(p.read_text(encoding="utf-8"))
            together = [v for part in ("texts", "server") for k, v in d[part].items() if v and k[0] in ".,;:·" and (v[0].isalnum() or unicodedata.category(v[0]) == "Lo")]
            self.assertEqual(together, [], p.name)

    def test_one_word_for_the_archive(self):
        """“Items you have archived” had the words for the kept items in Korean and for the stash in Thai."""
        for code, word in {"ko": "아카이브", "th": "เก็บถาวร"}.items():
            texts = translation.catalog(code)["texts"]
            self.assertIn(word, texts["Archive"])
            for t in ("Items you have archived", next(k for k in texts if k.startswith("<b>Your gear is being overwritten."))):
                self.assertIn(word, texts[t], code)

    # One name for one thing: the word on its button, tab or switch. These are the other ones that were in use, mostly in the introduction
    OTHER_NAMES = {
        "de": "Loot-Tab|Suchtext|Charm-Pl[aä]tz|Resistenz-Abzug|der Abzug|Item dieser Stufe",
        "fr": "les paramètres|malus|planque|compétences|profané|\\b[Aa]ppli(cation)?\\b",
        "es": "[Aa]plicación|rastreador|ventana fijada|ventana sobre el juego|puntos? pasivos?|refugio|habilidades|profanado|tu moneda|en tu zona",
        "pt": "rastreador|pontos? passivos?|esconderijo|habilidades|profanado|opções da IA|personagens e opções|Notas de atualização|[Aa]plicativo",
        "ru": "журнал\\w* игры|[Сс]наряжени|панел\\w+ персонажа|Ступень|окне умений|записанных умений|значимые|очернённый",
        "th": "บันทึกของเกม|พ่อค้า|แมป|คลาสขั้นสูง|สามานย์",
        "ko": "죽은 횟수|지도를 돌|주요 (노드|패시브)|훼손된|이유와 함께 판단|한꺼번에 판단|^판단은",
        "ja": "エクスポートコード|ゲームのログ|ハイドアウト|死亡数|ノータブル|冒涜|[^\\x00-\\x7f]:|: ?[^\\x00-\\x7f]",
        "zh": "覆蓋層|疊加介面|紀錄|更新檔|改版說明|工藝|核心天賦|褻瀆|[給次][^。]*評價|^評價會|應用程式|\\bApp\\b",
        "tr": "(bu|sonraki) bölümde|[Bb]ulunduğun bölüm|[Bb]ölüm, seviye|Seviye(,| ve) bölüm|bir bölümün tam|oyun kaydı|Kademe|beceri|Paraların|Sığınağ"}

    def test_one_name_for_one_thing(self):
        """The introduction sent a French player to the “paramètres”, but the tab is called “Réglages”. In Turkish an act was a “perde” in one text and a “bölüm” in the next."""
        self.assertEqual({p.stem for p in FILES}, set(self.OTHER_NAMES))
        for code, other in self.OTHER_NAMES.items():
            own = translation.catalog(code)
            self.assertEqual([t for part in ("texts", "server") for t in own[part].values() if re.search(other, t)], [], code)
        self.assertEqual(translation.catalog("pt")["texts"]["Tier {0}"], "Tier {0}")  # it was “Nível”, the word for a level

    def test_nothing_is_said_twice_for_the_other_game(self):
        """Under “_same_as_game” stands only what reads differently if the game is in the language of the app."""
        for f in sorted(translation.FOLDER.glob("*.json")):
            own = json.loads(f.read_text(encoding="utf-8")); words = own.get("_same_as_game", {})
            self.assertEqual([k for part in ("texts", "server") for k, t in words.get(part, {}).items() if own[part].get(k) == t], [], f.stem)

    def test_a_word_of_the_game_in_both_games(self):
        """Whoever plays in English reads “desecrated” on the item, whoever plays in French “profané”."""
        for code in {p.stem for p in FILES} - {"tr"}:
            own = translation.catalog(code)
            for key in ("removes only the desecrated modifier", "item already has a desecrated mod"):
                part = "texts" if key in own["texts"] else "server"
                self.assertRegex(own[part][key].lower(), "desecrat", code)
                self.assertNotRegex(own["_same_as_game"][part][key].lower(), "desecrat", code)

    def test_the_word_of_the_game_in_every_text(self):
        """With a German game one text said “Phiole” and the next one “Charm”. Every text with such a word needs a line for players whose game is in the same language."""
        words = {"de": "ailments?", "fr": "skills?", "es": "skills?|currency", "pt": "skills?", "ru": r"скилл\w*|саппорт\w*|чарм\w*|фласк\w*", "ja": "サポートを|サポートの|サポート$"}
        for code in {p.stem for p in FILES} - {"tr"}:
            own, word = translation.catalog(code), re.compile(rf"(?<![A-Za-z])(flasks?|charms?|spirit|(?<!forma )notables?|skill gems?|{words.get(code, 'flasks?')})(?![A-Za-z])", re.I)
            left = [k for part in ("texts", "server") for k, t in own[part].items() if k not in own["_same_as_game"][part] and word.search(re.sub("“[^”]*”|«[^»]*»|„[^“]*“|「[^」]*」", "", t))]
            self.assertEqual(left, [], code)
            # And that line must have it everywhere: “ventana de habilidades”, but then “las skills”. German players say “Skills” anyway
            english = re.compile(rf"(?<![A-Za-z])(flasks?|charms?|spirit|waystones?|tiers?{'' if code == 'de' else '|skills?|skill gems?'})(?![A-Za-z])", re.I)
            self.assertEqual([k for part in ("texts", "server") for k, t in own["_same_as_game"][part].items() if english.search(re.sub("“[^”]*”|«[^»]*»|„[^“]*“|「[^」]*」", "", t))], [], code)

    def test_the_tier_of_a_waystone(self):
        """“Wegstein (Level 5)” was “Stufe 5” on the card and “Wegstein Tier 5” in the loot tab."""
        for code, name in (("de", "Level 5"), ("fr", "Palier 5"), ("es", "Grado 5"), ("pt", "Nível 5"), ("ja", "ティア5"), ("ko", "5등급"), ("th", "ระดับ 5"), ("zh", "階級 5")):  # as on the item
            own = translation.catalog(code); same = {**own["texts"], **own["_same_as_game"]["texts"]}
            self.assertEqual(same["Tier {0}"].replace("{0}", "5"), name, code)
            self.assertIn(same["Tier"].lower(), name.lower(), code)
        self.assertEqual([translation.catalog("de")["texts"][k] for k in ("Tier", "Tier {0}")], ["Tier", "Tier {0}"], "with an English game: “Waystone (Tier 5)”")

    def test_another_slot_is_not_a_better_one(self):
        """The button “Ring 2 instead” said “Mejor Anillo 2” and “Лучше Кольцо 2”, and in the comparison the same word stands for “Better:”."""
        for p in FILES:
            texts = translation.catalog(p.stem)["texts"]
            self.assertNotIn(texts["Better:"].strip(" :：").lower(), texts["{0} instead"].lower(), p.stem)

    def test_an_error_inside_a_message(self):
        """What the network says about a host stands behind what the app wanted from it. Both parts are in the language of the player."""
        self.addCleanup(translation.activate, translation.code())
        for p in FILES:
            translation.activate(p.stem)
            for inside in ("poe2db.tw does not answer", "poe2db.tw: the connection broke off"):
                shown = translation.ls(f"The names of the gems could not be loaded: {inside}")
                with self.subTest(p.stem, inside=inside):
                    self.assertIn("poe2db.tw", shown)
                    self.assertNotRegex(shown, "could not|answer|broke")

    def test_an_item_that_path_of_building_does_not_know(self):
        """“Gürtel: Path of Building 2 hat „the whole item“ nicht.” in every language."""
        self.addCleanup(translation.activate, translation.code())
        for p in FILES:
            translation.activate(p.stem)
            shown = translation.ls("Belt: Path of Building 2 does not have “the whole item”.")
            self.assertIn(translation.ls("the whole item"), shown, p.stem)
            self.assertNotRegex(shown, "whole item|does not have|Belt", p.stem)

    def test_what_a_step_can_bring(self):
        """In Korean the word in front was “at most”. “Damage +2%” became the maximum damage, and in front of the largest hits the same word stood twice."""
        for p in FILES:
            texts = translation.catalog(p.stem)["texts"]
            for effect in ("Damage {0}", "Largest hits {0}", "Mana cost {0}"):
                words = texts["can bring {0}"].replace("{0}", texts[effect]).split()
                self.assertFalse([a for a, b in zip(words, words[1:]) if a == b], f"{p.stem}: {' '.join(words)}")

    def test_second_trial_with_a_name_from_the_game(self):
        """The name of the trial is replaced first, the sentence around it has to be found anyway."""
        old = translation._active["code"]
        try:
            for p in FILES:
                translation.activate(p.stem)
                text = translation.ls("Ascension 2: the other trial, e.g. ＜name＞")
                self.assertIn("＜name＞", text, p.name)
                self.assertNotIn("other trial", text, p.name)
        finally:
            translation.activate(old)

    def test_a_word_of_the_game_is_not_translated_again(self):
        """Strength is “For” in a French and a Brazilian game. The interface has a text “For” as well, so “190 For” became “190 Pour”."""
        old = translation._active["code"]
        try:
            for p in FILES:
                translation.activate(p.stem)
                for text in ("Requires 190 For, you would only have 102.", "For trap: Body armour (Grim Shroud) requires 60, you would only have 42 left."):
                    self.assertIn("For", translation.ls(text), p.stem)
                    self.assertNotIn("you would", translation.ls(text), p.stem)
        finally:
            translation.activate(old)

    def test_your_own_name_for_a_target(self):
        """A target called “Boss” was “a boss” in the English archive, and one called “Life” was “Leben” in the German one."""
        self.addCleanup(translation.activate, translation.code())
        for code in ("en", *(p.stem for p in FILES)):
            translation.activate(code)
            for what in ("created", "deleted"):
                for name in ("Boss", "Life"):
                    shown = translation.ls(f"Passive tree: own target “{name}” {what}")
                    with self.subTest(code, shown=shown):
                        self.assertRegex(shown, rf"\W{name}\W")
                        self.assertEqual("own target" in shown, code == "en")

    def test_only_one_point(self):
        """Whoever takes back a single point in the game was asked about “1 Punkte”."""
        self.addCleanup(translation.activate, translation.code())
        words = {"de": ("Punkt", "Punkte"), "es": ("punto", "puntos"), "pt": ("ponto", "pontos")}
        for p in FILES:
            translation.activate(p.stem)
            one, many = (translation.ls(f"You took back {n} and set 7. Did you confirm that in the game? Please answer in the Passive Tree tab.") for n in ("1 point", "3 points"))
            with self.subTest(p.stem):
                self.assertNotRegex(one + many, "took|point and|points and")
                self.assertTrue("1" in one and "3" in many and "7" in one and "7" in many, one + many)
                if p.stem in words:
                    self.assertRegex(one, rf"1 {words[p.stem][0]}\b")
                    self.assertRegex(many, rf"3 {words[p.stem][1]}\b")

    def test_verdicts(self):
        """The app reads the verdicts of every language from older answers. One word must not stand for two of them, not even in two languages."""
        words = {}
        for p in FILES:
            own = [translation.catalog(p.stem)["server"][u].lower() for u in VERDICTS]
            self.assertEqual(len(set(own)), len(VERDICTS), p.name)
            for u, w in zip(VERDICTS, own):
                self.assertEqual(words.setdefault(w, u), u, f"“{w}” in {p.name}")
                self.assertEqual(translation.canonical(w[:1].upper() + w[1:]), u, p.name)
                self.assertRegex(f"**{w[:1].upper() + w[1:]}:** x", rf"\*\*({translation.verdict_group(True)})[^*\n]*\*\*", p.name)


@unittest.skipUnless(shutil.which("node"), "needs Node.js")
class Panel(unittest.TestCase):
    """The note below the languages in the settings."""

    def test_note_only_without_a_review(self):
        for code, reviewed, there in (("en", "file", False), ("de", "file", False), ("de", "true", False), ("de", "false", True)):
            html = panel(code, reviewed)["panel"]
            self.assertIn('data-language="de"', html)
            self.assertEqual("dw-translation" in html, there, (code, reviewed))

    def test_every_language(self):
        for p in FILES:
            reviewed = json.loads(p.read_text(encoding="utf-8"))["_reviewed"]
            self.assertEqual("dw-translation" in panel(p.stem)["panel"], not reviewed, p.name)

    def test_link(self):
        html = panel("de", "false")["panel"]
        self.assertIn("<span>Von einer KI übersetzt und noch nicht Korrektur gelesen.</span>", html)
        link = re.search(r'<a href="([^"]+)" target="_blank" rel="noopener">Fehler melden</a>', html)  # _blank: the overlay gives it to the browser
        self.assertEqual(link[1], "https://github.com/Blitzritze/poe2-armory/issues/new?title=Translation%20into%20German%20(Deutsch)%3A%20")

    def test_language_of_the_page(self):
        """“zh” alone would show the letters of simplified Chinese."""
        for code, lang in (("en", "en"), ("de", "de"), ("zh", "zh-Hant"), ("pt", "pt-BR")):
            r = panel(code, "true")
            self.assertEqual(r["lang"], lang)
            self.assertIn(f'data-language="{code}" lang="{lang}"', r["panel"])


if __name__ == "__main__":
    unittest.main()
