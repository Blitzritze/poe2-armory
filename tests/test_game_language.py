"""Items from a game that is not in English. german-items.json has real items, copied once in German and once in English, and the part of
the dictionary they need. Nothing is loaded from the internet."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import game_language as gl  # noqa: E402
import gamedata  # noqa: E402
import poeitem  # noqa: E402
import server  # noqa: E402
import translation  # noqa: E402

DATA = json.loads((ROOT / "tests" / "german-items.json").read_text(encoding="utf-8"))
NOT_NEEDED = re.compile(r"^(Right click|Used automatically|Place into|The sea|Flashes|Natural grace|\{)")  # descriptions, and the lines above the modifiers


def lines(text):
    return [re.sub(r"(?<=\d),(?=\d\d? )", ".", z.strip()) for z in text.split("\n") if z.strip() and z.strip() != poeitem.SEP]


class Dictionary(unittest.TestCase):
    def setUp(self):
        self.old, gamedata.DIR = gamedata.DIR, Path(tempfile.mkdtemp())
        gamedata._CACHE["key"] = "?"
        self.d = gl.Dictionary(json.loads(json.dumps(DATA["dictionary"])))

    def tearDown(self):
        shutil.rmtree(gamedata.DIR, ignore_errors=True)
        gamedata.DIR = self.old
        gamedata._CACHE["key"] = "?"

    def test_real_items(self):
        for german, english in DATA["items"]:
            found = gl.english(german, self.d, None)
            a, b = poeitem.parse(found["text"]), poeitem.parse(english)
            with self.subTest(b["name"]):
                self.assertEqual(found["unknown"], [])
                for k in ("class", "rarity", "ilvl", "requirements", "sockets", "skills", "runes", "flags", "quality"):
                    self.assertEqual(a[k], b[k], k)
                self.assertEqual([p[0] for p in a["properties"]], [p[0] for p in b["properties"]])
                if b["rarity"] == "Unique":
                    self.assertEqual((a["name"], a["base"]), (b["name"], b["base"]))
                if b["rarity"] == "Rare":
                    self.assertEqual(a["base"], b["base"])  # the invented name of a rare item stays German
                for k in ("kind", "flags", "tier", "lines", "tags"):
                    self.assertEqual([m[k] for m in a["mods"]], [m[k] for m in b["mods"]], k)
                here = lines(found["text"])
                skip = 4 if b["rarity"] in ("Rare", "Unique") else 3
                self.assertEqual([z for z in lines(english)[skip:] if z not in here and not NOT_NEEDED.match(z)], [])

    def test_and_back_for_the_display(self):
        for german, _ in DATA["items"]:
            found = gl.english(german, self.d, None)
            shown = {self.d.shown(z) for m in poeitem.parse(found["text"])["mods"] for z in m["lines"]}
            original = {gl.squeeze(z) for z in german.split("\n")}
            self.assertEqual(shown - original, set())
        self.assertEqual(self.d.shown("Evasion Rating"), "Ausweichwert")
        self.assertEqual(self.d.shown("Exalted Orb"), "Erhabene Sphäre")
        self.assertEqual(self.d.shown("Something else"), "Something else")

    def test_the_words_of_a_question(self):
        """The AI only got the usual values and made up the rest: “Präzisionswert”, the game says “Treffgenauigkeit”."""
        self.d.data["names"] += [["Größere Erhabene Sphäre", "Greater Exalted Orb", "ITEM", "Currency"], ["Göttliche Sphäre", "Divine Orb", "ITEM", "Currency"]]
        self.d.know_names()
        self.d.to_local._add("# to Accuracy Rating", "# zu Treffgenauigkeit", None)
        usual = gl.game_words(self.d)
        question = ("Item Class: Rings\nEvade 12%, Accuracy 84%\n--------\nGain 28(26-30)% of Damage as Extra Cold Damage\n  P 31% of nothing / 12(8-14)% increased Charges gained: T4/5\n"
                    "+(8-14)% increased maximum Charges (rune)\nGain 31% of Damage as Extra Lightning Damage\n- Greater Exalted Orb (2x)\nTrapsetter")
        more = gl.game_words(self.d, question).removeprefix(usual).strip().split("\n")
        self.assertEqual(more, ["- # to Accuracy Rating = # zu Treffgenauigkeit", "- Gain #% of Damage as Extra Cold Damage = Verursacht #% des Schadens als extra Kälteschaden",
                                "- #% increased Charges gained = #% erhöhte erhaltene Füllungen", "- Rings = Ringe", "- Greater Exalted Orb = Größere Erhabene Sphäre"],
                         "each with a new word, and nothing that is not in the question")
        for most in (0, len(usual) + 60, len(usual) + 200):
            short = gl.game_words(self.d, question, most)
            self.assertTrue(short.startswith(usual) and len(short) <= max(most, len(usual)), "a small model has little room")

    def test_a_wish_without_spaces(self):
        """The app looked for the first letters of every word. Japanese and Chinese have no spaces, and Korean words have endings, so most wishes found nothing."""
        stats = {"ja": (("移動スピードが#%増加する", "#% increased Movement Speed"), ("カオス耐性 +#%", "#% to Chaos Resistance"), ("アタックスピードが#%増加する", "#% increased Attack Speed"), ("最大ライフ +#", "# to maximum Life")),
                 "zh": (("增加#%移動速度", "#% increased Movement Speed"), ("+#%混沌抗性", "#% to Chaos Resistance"), ("增加#%攻擊速度", "#% increased Attack Speed"), ("+#最大生命", "# to maximum Life")),
                 "ko": (("이동 속도 #% 증가", "#% increased Movement Speed"), ("카오스 저항 +#%", "#% to Chaos Resistance"), ("공격 속도 #% 증가", "#% increased Attack Speed"), ("생명력 최대치 +#", "# to maximum Life")),
                 "th": (("ความเร็วการเคลื่อนที่ เพิ่มขึ้น #%", "#% increased Movement Speed"), ("+#% ค่าต้านทาน เคออส", "#% to Chaos Resistance"), ("ความเร็วการโจมตี เพิ่มขึ้น #%", "#% increased Attack Speed"), ("+# พลังชีวิต สูงสุด", "# to maximum Life"))}
        wishes = {"ja": "靴で移動スピードとカオス耐性が付いたものが欲しい", "zh": "我想要有移動速度和混沌抗性的靴子", "ko": "이동속도랑 카오스저항이 붙은 신발", "th": "อยากได้รองเท้าที่มีความเร็วการเคลื่อนที่และเคออส"}
        for code, pairs in stats.items():
            d = gl.Dictionary({**json.loads(json.dumps(DATA["dictionary"])), "code": code, "stats": [list(x) for x in pairs]})
            found = [english for english, _ in gl._matching(d, wishes[code])]
            self.assertLessEqual({"#% increased Movement Speed", "#% to Chaos Resistance"}, set(found[:2] if code != "th" else found), code)
            self.assertNotIn("# to maximum Life", found, code)
            self.assertEqual([x for x, _ in gl._matching(d, "chaos resistance")], ["#% to Chaos Resistance"], "English words are found as before")
        glossary = gl.glossary(self.d, "")
        self.assertIn("- Corrupted = Verderbt\n", glossary)
        self.assertIn("- Unidentified = Nicht identifiziert\n", glossary)

    def test_the_type_of_item_that_was_loaded_first(self):
        """In Thai “+11 to all Attributes” of an amulet was read as another modifier if a helmet was copied before it: one of theirs has this line, and eight more."""
        helmets, amulets = (("+5 zu allen Attributen<br>Und noch eine Zeile", "+5 to all Attributes<br>And one more line"),), (("+(10-12) zu allen Attributen", "+(10-12) to all Attributes"),)
        pages = dict(zip(("de/Helmets", "us/Helmets", "de/Amulets", "us/Amulets"), Lines.pages(*helmets) + Lines.pages(*amulets)))
        for order in (("Helmets", "Amulets"), ("Amulets", "Helmets")):
            d = gl.Dictionary({**json.loads(json.dumps(DATA["dictionary"])), "code": "de", "stats": [["+# zu allen Attributen", "+# to all Attributes of your Minions"]], "mods": [], "pages": []})
            for page in order:
                self.assertTrue(gl.load_type(d, page, lambda url: pages[url.removeprefix(gl.DB_URL)]))
            stored = json.loads((gamedata.DIR / "language-de.json").read_text(encoding="utf-8"))
            for x in (d, gl.Dictionary(stored)):
                self.assertEqual(x.line("+11 zu allen Attributen")[0], "+11 to all Attributes", order)
                self.assertEqual(x.line("Und noch eine Zeile"), ["And one more line"])
            self.assertEqual({len(x) for x in stored["mods"]}, {2}, "1.15.0 reads this file after going back, and it only knows pairs")

    def test_what_only_the_trade_website_adds_up(self):
        """In Thai the sum “+# total to all Attributes” reads like the modifier, and the item lost its attributes. An AI that writes a search string must not get such a text either."""
        stats = [["+# zu allen Attributen", "+# total to all Attributes"], ["# zu allen Attributen", "# to all Attributes"], ["#% Feuerwiderstand insgesamt", "#% total to Fire Resistance"],
                 ["# leere Präfixmodifikatoren", "# Empty Prefix Modifiers"], ["# Suffixmodifikator erlaubt", "# Suffix Modifier allowed"], ["Noch # Verwendungen", "# uses remaining"]]
        d = gl.Dictionary({**json.loads(json.dumps(DATA["dictionary"])), "code": "de", "stats": stats, "mods": []})
        self.assertEqual(d.line("+11 zu allen Attributen"), ["+11 to all Attributes"])
        self.assertEqual([d.line(z) for z in ("Noch 10 Verwendungen", "+1 Suffixmodifikator erlaubt")], [["10 uses remaining"], ["+1 Suffix Modifier allowed"]])
        glossary = gl.glossary(d, "total attributes, fire resistance, empty prefix, suffix")
        self.assertIn("Suffix Modifier allowed", glossary)
        for text in ("total", "insgesamt", "Empty"):
            self.assertNotIn(text, glossary)

    def test_bases_with_the_same_name(self):
        """The game has the same name for some bases, in Portuguese for example for Vaal Gloves and Vaal Mitts."""
        gloves = [["Vaal Gloves", 75, ["int"], {}, []], ["Vaal Mitts", 75, ["str"], {}, []], ["Fine Bracers", 45, ["dex"], {}, []], ["Refined Bracers", 54, ["dex"], {}, []]]
        names = [["Vaal-Handschuhe", "Vaal Gloves", "ITEM", ""], ["Vaal-Handschuhe", "Vaal Mitts", "ITEM", ""], ["Feine Armschienen", "Refined Bracers", "ITEM", ""], ["Feine Armschienen", "Fine Bracers", "ITEM", ""],
                 ["Malgaros Kunstfertigkeit", "Maligaro's Virtuosity", "UNIQUE", "Fine Bracers"]]
        d = gl.Dictionary({**json.loads(json.dumps(DATA["dictionary"])), "names": names})
        item = lambda rarity, name, base, needs: f"Gegenstandsklasse: Handschuhe\nSeltenheit: {rarity}\n{name}\n{base}\n--------\nErfordert: {needs}\n--------\nGegenstandsstufe: 80"  # noqa: E731
        with mock.patch.object(gamedata, "data", lambda: {"bases": {"Gloves": gloves}}):
            for rarity, name, base, needs, expected in (("Selten", "X Y", "Vaal-Handschuhe", "Stufe 75, 120 Str", "Vaal Mitts"), ("Selten", "X Y", "Vaal-Handschuhe", "Stufe 80, 120 (unmet) Int", "Vaal Gloves"),
                                                        ("Selten", "X Y", "Feine Armschienen", "Stufe 45, 60 Ges", "Fine Bracers"), ("Selten", "X Y", "Feine Armschienen", "Stufe 50, 60 Ges", "Fine Bracers"),
                                                        ("Selten", "X Y", "Feine Armschienen", "Stufe 54, 60 Ges", "Refined Bracers"),
                                                        ("Einzigartig", "Malgaros Kunstfertigkeit", "Feine Armschienen", "Stufe 54, 60 Ges", "Fine Bracers")):
                self.assertEqual(poeitem.parse(gl.english(item(rarity, name, base, needs), d, None)["text"])["base"], expected, (name, base, needs))

    def test_a_raised_level_does_not_change_the_base(self):
        """A modifier had raised the required level to 60, and boots with the 45 Armour of the lower base were read as the higher one. Defence and damage tell them apart."""
        names = [["Gebundene Sandalen", n, "ITEM", ""] for n in ("Laced Boots", "Bound Sandals")] + [["Straffe Armbrust", n, "ITEM", ""] for n in ("Taut Crossbow", "Tense Crossbow")]
        d = gl.Dictionary({**json.loads(json.dumps(DATA["dictionary"])), "names": names, "classes": {"Stiefel": "Boots", "Armbrüste": "Crossbows"},
                           "stats": [["#% erhöhter Ausweichwert", "#% increased Evasion Rating"], ["Fügt # bis # physischen Schaden hinzu", "Adds # to # Physical Damage"], ["#% erhöhter physischer Schaden", "#% increased Physical Damage"]],
                           "lines": [["Ausweichwert: #", "Evasion Rating: #"], ["Physischer Schaden: #-#", "Physical Damage: #-#"]]})
        bases = {"Boots": [["Laced Boots", 16, ["dex"], {"Evasion Rating": "63"}, []], ["Bound Sandals", 54, ["dex"], {"Evasion Rating": "186"}, []]],
                 "Crossbows": [["Tense Crossbow", 5, ["str", "dex"], {"Physical Damage": "9-16"}, []], ["Taut Crossbow", 45, ["str", "dex"], {"Physical Damage": "16-75"}, []]]}
        with mock.patch.object(gamedata, "data", lambda: {"bases": bases}):
            for cl, base, value, needs, lines, expected in (
                    ("Stiefel", "Gebundene Sandalen", "Ausweichwert: 151", "Stufe 60, 23 Ges", "100% erhöhter Ausweichwert", "Laced Boots"),
                    ("Stiefel", "Gebundene Sandalen", "Ausweichwert: 223", "Stufe 60, 72 Ges", "", "Bound Sandals"),
                    ("Armbrüste", "Straffe Armbrust", "Physischer Schaden: 45-66", "Stufe 60, 20 Str, 20 Ges", "Fügt 10 bis 11 physischen Schaden hinzu\n100% erhöhter physischer Schaden", "Tense Crossbow"),
                    ("Armbrüste", "Straffe Armbrust", "Physischer Schaden: 19-90", "Stufe 60, 20 Str, 20 Ges", "", "Taut Crossbow")):
                text = f"Gegenstandsklasse: {cl}\nSeltenheit: Selten\nX Y\n{base}\n--------\nQualität: +20% (augmented)\n{value} (augmented)\n--------\nErfordert: {needs}\n--------\nGegenstandsstufe: 80\n--------\n{lines}"
                found = gl.english(text, d, None)
                self.assertEqual((poeitem.parse(found["text"])["base"], found["unknown"]), (expected, []), (base, value))

    def test_bases_of_two_classes_with_the_same_name(self):
        """“Schmiedehammer” is a mace for one hand and one for both. A modifier had raised the required level, and the one for both hands was taken although the class is on the item."""
        names = [["Schmiedehammer", "Blacksmith Maul", "ITEM", "Two Hand Mace"], ["Schmiedehammer", "Smithing Hammer", "ITEM", "One Hand Mace"]]
        d = gl.Dictionary({**json.loads(json.dumps(DATA["dictionary"])), "names": names, "classes": {"Einhandstreitkolben": "One Hand Maces", "Zweihandstreitkolben": "Two Hand Maces"}})
        bases = {"One_Hand_Maces": [["Smithing Hammer", 4, ["str"], {}, []]], "Two_Hand_Maces": [["Blacksmith Maul", 33, ["str"], {}, []]]}
        with mock.patch.object(gamedata, "data", lambda: {"bases": bases}):
            for cl, rarity, name, base in (("Einhandstreitkolben", "Selten", "X Y\nSchmiedehammer", "Smithing Hammer"), ("Zweihandstreitkolben", "Selten", "X Y\nSchmiedehammer", "Blacksmith Maul"),
                                           ("Einhandstreitkolben", "Magisch", "Schwerer Schmiedehammer des Bären", "Smithing Hammer")):
                text = f"Gegenstandsklasse: {cl}\nSeltenheit: {rarity}\n{name}\n--------\nErfordert: Stufe 60, 60 Str\n--------\nGegenstandsstufe: 80"
                self.assertIn(base, gl.english(text, d, None)["text"], (cl, name))

    def test_skill_gem(self):
        """A support that brings its own skill: its level has no number, and its tags decide which bonuses count."""
        german, english = DATA["gem"]
        found = gl.english(german, self.d, lambda d, name: d.data["gems"][name])
        self.assertEqual(found["unknown"], [])
        self.assertEqual([z.strip() for z in found["text"].split("\n")], [z.strip() for z in english.split("\n")])
        self.assertEqual(self.d.shown("Level: Copies parent gem level"), "Level: Copies parent gem level")
        self.d.data["lines"] = self.d.heard
        self.d.learn()  # as read() does it
        self.assertEqual(self.d.shown("Level: Copies parent gem level"), "Stufe: Kopiert die Stufe der übergeordneten Gemme")

    def test_level_of_a_gem_with_bonuses(self):
        text = ("Gegenstandsklasse: Unterstützungsgemmen\nSeltenheit: Gemme\nUmschlingung\n--------\nZauber, Physisch\nStufe: 12 (augmented)\n"
                "{} Stufen A\n+2 Stufen B (augmented)\n--------\nMaximal 6 Spalten")
        good = gl.english(text.format(10), self.d, None)
        self.assertIn("Spell, Physical\nLevel: 12 (augmented)\n10 Levels from Gem\n+2 Levels from Global Modifiers (augmented)", good["text"])
        self.assertIn("Maximal 6 Spalten", good["text"])  # the effect is only a text to read
        self.assertEqual(good["unknown"], [])
        self.assertNotIn("from Gem", gl.english(text.format(9), self.d, None)["text"])  # the numbers do not add up, so nothing is claimed

    def test_level_of_a_corrupted_gem(self):
        """The corruption comes right behind the level of the gem. What the gear adds is counted by the app itself, so the two must not be mixed up."""
        text = "Gegenstandsklasse: Fertigkeitengemmen\nSeltenheit: Gemme\nUmschlingung\n--------\nZauber, Physisch\nStufe: {} (augmented)\n20 Stufen A{}\n--------\nMaximal 6 Spalten{}"
        end = "\n--------\nVerderbt"
        for level, parts, corrupted, own in ((24, "\n+1 Stufe B (augmented)\n+3 Stufen C (augmented)", end, 21), (19, "\n-1 Stufe B", end, 19), (22, "\n-1 Stufe B\n+3 Stufen C (augmented)", end, 19),
                                             (24, "\n+1 Stufe C (augmented)\n+3 Stufen D (augmented)", "", 20), (23, "\n+3 Stufen C (augmented)", end, 20), (20, "", end, 20)):
            found = gl.english(text.format(level, parts, corrupted), self.d, None)
            self.assertEqual((server.gem_data(found["text"])["level"], found["unknown"]), (own, []), (level, parts))
        self.assertIn("20 Levels from Gem\n+1 Level from Corruption (augmented)\n+3 Levels from Global Modifiers (augmented)", gl.english(text.format(24, "\n+1 Stufe B (augmented)\n+3 Stufen C (augmented)", end), self.d, None)["text"])

    def test_a_corrupted_gem_with_a_single_level_more(self):
        """“+1” with nothing behind it: from the corruption or from the gear. The word in its line decides, and it was always taken for the gear."""
        words = {"de": ("Verderbt", "Verderbnis-Verstärkung"), "fr": ("Corrompu", "Amélioration de Corruption"), "es": ("Corrupto", "Mejoría de corrupción"), "pt": ("Corrompido", "Melhoria de Corrupção"),
                 "ru": ("Осквернено ", "Улучшение от осквернения"), "th": ("มีมลทิน", "เอนแชนท์มลทิน"), "ko": ("타락", "타락 향상"), "ja": ("コラプト状態", "コラプトエンハンス"), "zh": ("已汙染", "汙染附魔")}
        lines = {"de": "+1 Stufe durch Verderbtheit", "fr": "+1 Niveau de la Corruption", "es": "+1 nivel de corrupción", "pt": "+1 nível de Corrupção", "ru": "+1 уровень от осквернения", "th": "+1 เลเวลจากมลทิน",
                 "ko": "타락으로 +1 레벨", "ja": "コラプトによる+1レベル", "zh": "+1 等級來自汙染"}
        for code, (flag, more) in words.items():
            d = gl.Dictionary({**json.loads(json.dumps(DATA["dictionary"])), "code": code})
            d.words.update(CORRUPTED=flag, CORRUPTED_MODIFIER=more)
            self.assertEqual([d.about_corruption(z) for z in (lines[code], "+1 Stufe durch Globale Modifikatoren", "+1 레벨 (글로벌)", "+1 レベル", "")], [True] + [False] * 4, code)
        self.assertFalse(gl.Dictionary({**json.loads(json.dumps(DATA["dictionary"])), "words": {**DATA["dictionary"]["words"], "CORRUPTED": ""}}).about_corruption("+1 Stufe"))
        text = "Gegenstandsklasse: Fertigkeitengemmen\nSeltenheit: Gemme\nUmschlingung\n--------\nZauber, Physisch\nStufe: 21 (augmented)\n20 Stufen A\n+1 Stufe {} (augmented)\n--------\nMaximal 6 Spalten{}"
        self.d.words["CORRUPTED_MODIFIER"] = "Verderbnis-Verstärkung"
        taken, end = [], "\n--------\nVerderbt"
        with mock.patch.object(server, "take_item", lambda item, t: taken.append(server.gem_data(t)["level"])), mock.patch.object(server, "set_language_of_game"), mock.patch.object(gamedata, "areas"), \
                mock.patch.object(server, "read_gear", lambda: ({}, {})), mock.patch.object(gl, "read", lambda t, code, source: {**gl.english(t, self.d, None), "unknown": []}), mock.patch.object(gl, "stored", lambda code: self.d):
            for line, flag, gear, level, said in (("durch Verderbtheit", end, [], 21, False), ("durch Globale", end, [(1, "physical spell", "")], 20, False), ("durch Globale", "", [], 20, False),
                                                  ("durch Globale", end, [], 21, True), ("durch Globale", end, [(2, "physical spell", "")], 21, True), ("durch Globale", end, [(1, "cold", "")], 21, True)):
                with self.subTest(line=line, gear=gear), mock.patch.object(server, "level_bonuses", lambda equip, n: gear), mock.patch.object(server, "level_passives", lambda equip, n: []), \
                        mock.patch.object(server, "set_notification") as note:
                    server.take_foreign("de", text.format(line, flag))
                    self.assertEqual((taken[-1], "from the corruption or from your gear" in str(note.call_args)), (level, said))

    def test_a_gem_recorded_by_an_earlier_version_is_read_again(self):
        """Its lines stayed in the language of the game until the gem was copied again."""
        german, right = (z.strip() for z in DATA["gem"])
        lines, name = DATA["dictionary"]["gems"]["Accelerated Growth"], "Accelerated Growth"
        before = gl.english(german, self.d, lambda d, n: [])["text"]
        self.assertIn("Explosionsradius beträgt 1.8 Meter", before)
        plain = lambda t: [z.strip() for z in t.split("\n")]  # noqa: E731
        self.assertEqual(plain(gl.read_again(before, self.d, lines)), plain(right))
        self.assertEqual(gl.read_again(right, self.d, lines), right)  # what is English stays
        strange = before.replace("Explosionsradius beträgt", "Etwas ganz Neues mit")
        self.assertIn("Etwas ganz Neues mit 1.8 Meter", gl.read_again(strange, self.d, lines))
        level = "Item Class: Skill Gems\nRarity: Gem\nEntangle\n--------\nSpell, Physical\nLevel: 12 (augmented)\n10 Stufen A\n+2 Stufen B (augmented)\n--------\nMana Cost: 9"
        self.assertEqual(server.gem_data(gl.read_again(level, self.d, lines))["level"], 10)

        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        with mock.patch.object(server, "C", server.Paths(folder)), mock.patch.object(server, "dictionary", lambda: self.d):
            old = {"skills": [{"id": "1", "name": "Entangle", "text": "Entangle\n--------\nUnbekannt", "supports": [{"name": name, "text": before, "recorded": "2026-01-01"}]}], "weapon": {"skill": "Mace Strike", "supports": []}}
            server.write_json(server.C.skills, old)
            self.d.data["gems_old"] = [name]  # its page is not loaded again yet
            server.read_gems_again()
            self.assertEqual(server.read_json(server.C.skills, {}), old)
            self.d.data["gems_old"] = []
            server.read_gems_again()
            new = server.read_json(server.C.skills, {})
            support = new["skills"][0]["supports"][0]
            self.assertEqual((plain(support["text"]), support["recorded"], new["weapon"]["skill"]), (plain(right), "2026-01-01", "Mace Strike"))
            self.assertEqual(new["skills"][0]["text"], old["skills"][0]["text"])
            support["text"] = before
            server.write_json(server.C.skills, new)
            server.read_gems_again()
            self.assertEqual(server.read_json(server.C.skills, {}), new, "only once")

    def test_effect_of_a_gem_is_only_a_text(self):
        """Two lines with the same value cannot be told apart. The effect is only there to read, so nobody is told that something is missing from the comparison."""
        text = ("Gegenstandsklasse: Unterstützungsgemmen\nSeltenheit: Gemme\nUmschlingung\n--------\nZauber, Physisch\nStufe: 12\n--------\nErfordert: Stufe 41, 86 Int\n--------\n"
                "Lässt den Boden aufreißen.\n--------\nLänge der Risse: 8 Meter\nDauer der Risse: 8 Sekunden")
        found = gl.english(text, self.d, None)
        self.assertEqual((found["unknown"], found["text"].split("\n")[-2:]), ([], ["Länge der Risse: 8 Meter", "Dauer der Risse: 8 Sekunden"]))
        self.assertEqual(gl.english(text.replace("Stufe: 12", "Stufe: 12\nUnbekannt: 12"), self.d, None)["unknown"], ["Unbekannt: 12"])  # a property is something else
        self.assertEqual(gl.english(text.replace("Lässt", "--------\nLässt"), self.d, None)["unknown"], [])  # an empty part

    def test_skill_of_a_base(self):
        text = "Gegenstandsklasse: Fallen\nSeltenheit: Normal\n%s\n--------\nGewährt Fertigkeit: Unbekannte Falle" % self.d.local_name("Spike Trap")
        found = gl.english(text, self.d, None)
        self.assertIn("Grants Skill: Shrapnel Trap", found["text"])
        self.assertEqual(found["unknown"], [])

    def test_name_of_a_skill_without_its_level(self):
        """The name of a skill is only known from the line “Grants Skill: Level 7 …”. Every language puts the level somewhere else."""
        for word, line, name in (("Уровень", "Дарует умение: Сокрушающая земля # уровня", "Сокрушающая земля"), ("Nivel", "Otorga la habilidad: Tierra aplastante de nivel #", "Tierra aplastante"),
                                 ("Niveau", "Octroie : Écrasement de niveau #", "Écrasement"), ("레벨", "스킬 부여: #레벨 타쇄하는 대지", "타쇄하는 대지"), ("レベル", "スキルを付与: レベル# クラッシングアース", "クラッシングアース")):
            data = json.loads(json.dumps(DATA["dictionary"]))
            known = [x for x in data["stats"] if x[1] == "Grants Skill: Level # Crushing Earth"]
            data["stats"] = [x for x in data["stats"] if x not in known] + [[line, *known[0][1:]]]
            data["words"]["LEVEL"] = word
            d = gl.Dictionary(data)
            self.assertEqual(d.shown("Crushing Earth"), name)
            self.assertIn("12", d.shown("Level 12 Crushing Earth"))
            self.assertEqual(d.granted("Crushing Earth"), [(name, line)])
        data["stats"].append(["スキルを付与: 大地粉砕", "Grants Skill: Crushing Earth"])  # the sources can have two names, and not every item shows the level
        self.assertEqual(gl.Dictionary(data).granted("Crushing Earth"), [(name, line), ("大地粉砕", "スキルを付与: 大地粉砕")])
        self.assertEqual(d.granted("Unheard Of"), [])
        data["stats"].append(["スキルを付与: レベル# スケルトンミニオン", "Grants Skill: Level # Skeletal Warrior Minion"])  # only the line of the sceptre calls it a minion
        self.assertEqual(gl.Dictionary(data).shown("Skeletal Warrior"), "スケルトンミニオン")

    def test_two_labels_with_the_same_word(self):
        """Korean has “아이템 희귀도: ” for the rarity of an item and for “Item Rarity” of a waystone. Its value was taken for the rarity and left out."""
        data = json.loads(json.dumps(DATA["dictionary"]))
        data["words"]["WAYSTONE_RARITY"], data["words_en"]["WAYSTONE_RARITY"] = data["words"]["RARITY"], "Item Rarity: "
        found = gl.english("Gegenstandsklasse: Ringe\nSeltenheit: Selten\nErfundener Ring\nSaphirring\n--------\nSeltenheit: +59% (augmented)", gl.Dictionary(data), None)
        self.assertEqual((found["text"].split("\n")[1], found["text"].split("\n")[-1], found["unknown"]), ("Rarity: Rare", "Item Rarity: +59% (augmented)", []))

    def test_unknown_lines_are_marked(self):
        text = ("Gegenstandsklasse: Ringe\nSeltenheit: Selten\nErfundener Ring\nSaphirring\n--------\nGegenstandsstufe: 30\n--------\n"
                "{ Suffix-Modifikator \"des Unbekannten\" (Level: 3) }\n12(10-15)% mehr Glück beim Würfeln")
        found = gl.english(text, self.d, None)
        self.assertEqual(found["unknown"], ["12(10-15)% mehr Glück beim Würfeln"])
        self.assertIn("12(10-15)% mehr Glück beim Würfeln (untranslated)", found["text"])
        self.assertEqual(poeitem.parse(found["text"])["base"], "Sapphire Ring")

    def test_unknown_lines_outside_of_modifiers(self):
        text = "Gegenstandsklasse: Ringe\nSeltenheit: Normal\nSaphirring\n--------\nNeue Eigenschaft: 12\n--------\nNur eine Geschichte."
        self.assertEqual(gl.english(text, self.d, None)["unknown"], ["Neue Eigenschaft: 12"])

    def test_names_of_a_text(self):
        text = "Entangle mit Rapid Casting, dazu ein Exalted Orb. Blink"
        self.assertEqual(gl.names_in(text, self.d), {"Entangle": "Umschlingung", "Rapid Casting": "Schnelles Zaubern", "Exalted Orb": "Erhabene Sphäre"})
        self.assertNotIn("Entangle", gl.names_in(text, self.d, set()))

    def test_several_of_something(self):
        """“3 Exalted Orbs” stayed English."""
        self.assertEqual(gl.names_in("Nimm 3 Exalted Orbs, zwei Entangles und Life Flasks.", self.d), {"Exalted Orbs": "Erhabene Sphäre"})
        for name, several in {"Scroll of Wisdom": ["Scrolls of Wisdom"], "Bone Focus": ["Bone Foci", "Bone Focuses"], "Ashen Staff": ["Ashen Staves", "Ashen Staffs"], "Skinning Knife": ["Skinning Knives"],
                              "Time-Lost Ruby": ["Time-Lost Rubies"], "Champion Cuirass": ["Champion Cuirasses"], "Tempest Flurry": ["Tempest Flurries"], "Prospero's Coin": ["Prospero's Coins"],
                              "Leather Boots": [], "Breach Splinters": [], "Spark": [], "Rapid Casting II": []}.items():
            self.assertEqual(gl.plurals(name), several)
        with mock.patch.dict(self.d.local_names, {"Life Flask": [("Lebensfläschchen", "ITEM")], "Ice Shard": [("Eissplitter", "GEM")], "Ice Shards": [("Eissplitter-Salve", "GEM")]}):
            self.d.__dict__.pop("plurals", None)
            self.addCleanup(self.d.__dict__.pop, "plurals", None)
            with mock.patch.dict(self.d.classes, {"fläschchen des lebens": "Life Flasks"}):
                self.assertEqual(gl.names_in("Life Flasks, Ice Shards", self.d), {"Ice Shards": "Eissplitter-Salve"}, "a type of item, and a name of its own")

    def test_values_of_a_better_base(self):
        """“Armour 80, Evasion Rating 70” is no line of an item, so it stayed English."""
        bases = [["Rusted Cuirass", 1, "str_dex", {"Armour": "20", "Evasion Rating": "15"}, []], ["Mail Vestments", 26, "str_dex", {"Armour": "80", "Evasion Rating": "70"}, []]]
        with mock.patch.object(gamedata, "data", lambda: {"bases": {"Body_Armours": bases}}):
            b = gamedata.better_base({"class": "Body Armours", "rarity": "Rare", "name": "Storm Shell", "base": "Rusted Cuirass"}, 30)
        self.assertEqual(gamedata.base_text(b), "Base: Rusted Cuirass (from level 1: Armour 20, Evasion Rating 15). Strongest base of the same kind for your level: "
                                                "Mail Vestments (from level 26: Armour 80, Evasion Rating 70).")
        shown = gl.texts_for({"base": b}, self.d)
        self.assertEqual([(shown.get(k), v) for k, v in b["best_values"]], [("Rüstung", "80"), ("Ausweichwert", "70")])

    def test_a_base_of_a_unique_item_is_not_better(self):
        """The Ornate Ringmail only exists as Loreweave. From level 43 on it was the strongest base for every body armour with armour and energy shield."""
        bases = [["Pilgrim Vestments", 1, [], {"Armour": "25", "Energy Shield": "16"}, []], ["Sacrificial Mantle", 36, ["int", "str"], {"Armour": "160", "Energy Shield": "48"}, []],
                 ["Ornate Ringmail", 43, ["int", "str"], {"Armour": "749", "Energy Shield": "220"}, []], ["Cleric Vestments", 45, ["int", "str"], {"Armour": "195", "Energy Shield": "57"}, []]]
        source = {f"Metadata/Items/Armours/BodyArmours/{i}": {"name": n, "tags": []} for i, n in (("FourBodyStrInt1", "Pilgrim Vestments"), ("FourBodyStrInt6", "Sacrificial Mantle"), ("FourBodyStrIntUnique1", "Ornate Ringmail"))}
        source["Metadata/Items/Gems/SkillGemEntangle"] = {"name": "Entangle"}
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(gamedata, "DIR", Path(folder)), mock.patch.object(gamedata, "data", lambda: {"bases": {"Body_Armours": bases}}):
            best = lambda level: gamedata.better_base({"class": "Body Armours", "rarity": "Rare", "name": "Storm Shell", "base": "Pilgrim Vestments"}, level)["best"]  # noqa: E731
            self.assertEqual(best(44), "Ornate Ringmail", "nothing is known about the bases yet")
            gamedata.base_values([], lambda: json.dumps(source).encode())
            self.assertEqual([best(level) for level in (44, 90)], ["Sacrificial Mantle", "Cleric Vestments"], "the last one is new in the game, so it counts")

    def test_better_base_of_two_with_the_same_name(self):
        """There are Studded Boots from level 28 and from level 54. The app always took the first ones for those that are worn."""
        bases = [["Studded Boots", 28, ["dex"], {"Evasion Rating": "102"}, []], ["Studded Boots", 54, ["dex"], {"Evasion Rating": "186"}, []], ["Embroidered Boots", 61, ["dex"], {"Evasion Rating": "209"}, []]]
        boots = "Item Class: Boots\nRarity: Rare\nStorm Span\nStudded Boots\n--------\nQuality: +20% (augmented)\nEvasion Rating: {} (augmented)\n--------\nRequires: Level 60, 72 Dex\n--------\nItem Level: 70\n--------\n{}"
        with mock.patch.object(gamedata, "data", lambda: {"bases": {"Boots": bases}}):
            for shown, line, level, expected in ((223, "+80 to maximum Life", 60, None), (223, "+80 to maximum Life", 61, (54, "Embroidered Boots")), (335, "50(43-55)% increased Evasion Rating", 61, (54, "Embroidered Boots")),
                                                 (220, "80(74-79)% increased Evasion Rating", 61, (28, "Embroidered Boots")), (300, "+48 to Evasion Rating\n40% increased Evasion and Energy Shield\n26% increased Armour, Evasion and Energy Shield (rune)", 60, (28, "Studded Boots"))):
                b = gamedata.better_base(poeitem.parse(boots.format(shown, line)), level)
                self.assertEqual(b and (b["own_level"], b["best"]), expected, (shown, line))
            self.assertTrue(gamedata.better_base(poeitem.parse(boots.format(0, "100% reduced Evasion Rating")), 61))

    def test_item_classes_in_a_text(self):
        """“Rings” is also a German word: “das Leben des Rings” became “das Leben des Ringe”."""
        self.assertEqual(gl.names_in("Das Leben des Rings ist besser. Rings: für den zweiten Ringslot.", self.d), {})

    def test_names_in_a_text_without_spaces(self):
        """In Japanese, Korean, Chinese and Thai the next word stands directly behind a name, so no name in an answer was found. “Cast on Freeze” and “Waystone (Tier 15)” never were."""
        base = next(n for n, x in self.d.local_names.items() if x and x[0][1] == "ITEM" and " " in n and self.d.local_name(n) != n)
        for text in (f"{base}で", f"まず{base}を使い", f"{base}를 두 번", f"ใช้{base}กับ", f"l’{base}", f"L’{base}", f"D'{base}", base):
            self.assertEqual(gl.names_in(text, self.d), {base: self.d.local_name(base)}, text)
        for name in ("Cast on Freeze", "Waystone (Tier 15)", "Uncut Skill Gem (Level 14)", "Gifts from Above", "Mórrigan's Insight"):
            self.d.local_names[name] = [("Übersetzt", "ITEM")]
            self.assertEqual(gl.names_in(f"Nimm {name}, dann {name}.", self.d), {name: "Übersetzt"})

    def test_names_with_something_behind_them(self):
        """“Exalted Orb-Wurf” and 'Exalted Orb' stayed English if the name stood nowhere else in the answer."""
        for text in ("Ein Exalted Orb-Wurf lohnt sich.", "Nimm 'Exalted Orb'.", "'Exalted Orb'를", "Exalted Orb-빌드", "Exalted Orb-Wurf-Chance"):
            self.assertEqual(gl.names_in(text, self.d), {"Exalted Orb": "Erhabene Sphäre"}, text)
        self.assertEqual(gl.names_in("Dein Entangle-Schaden", self.d), {"Entangle": "Umschlingung"})
        self.assertEqual(gl.names_in("Storm Entangle-Vergleich", self.d, None, {"Storm Entangle"}), {"Storm Entangle": "Storm Entangle"})
        self.d.local_names.update({"Two-Stone Ring": [("Zweisteinring", "ITEM")], "Water Goddess": [("Wassergöttin", "UNIQUE")]})
        self.assertEqual(gl.names_in("Der Two-Stone Ring-Platz", self.d), {"Two-Stone Ring": "Zweisteinring"})
        with mock.patch.dict(self.d.data, {"places": {"Halani, the Water Goddess": "Halani, die Wassergöttin"}}):
            self.assertEqual(gl.names_in("Gegen Halani, the Water Goddess.", self.d), {"Halani, the Water Goddess": "Halani, die Wassergöttin"})

    def test_lines_of_the_comparison(self):
        for text, shown in {"Lost: 15% increased Duration": "Lost: 15% verlängerte Dauer",
                            "Drawback no longer applies: 12% increased Life Recovered": "Drawback no longer applies: 12% erhöhte Lebenswiederherstellung",
                            "New effect: +25% to Lightning Resistance; 15% increased Duration · so far: –": "New effect: +25% zu Blitzwiderstand; 15% verlängerte Dauer · so far: –",
                            "Effect: 10% increased Duration → 15% increased Duration": "Effect: 10% verlängerte Dauer → 15% verlängerte Dauer",
                            "Different charm: Topaz Charm → Antidote Charm (different effect, values only partly comparable)": "Different charm: Topas-Phiole → Gegengift-Phiole (different effect, values only partly comparable)",
                            "Dex trap: Body (Grim Shroud) requires 31, you would only have 27 left.": "Ges trap: Body (Grim Shroud) requires 31, you would only have 27 left.",
                            "Requires 60 Dex, you would only have 56.": "Requires 60 Ges, you would only have 56.",
                            "x% increased Lightning Damage": "x% erhöhter Blitzschaden", "x% increased Spell Damage (local to the weapon)": "x% erhöhter Zauberschaden (local to the weapon)"}.items():
            self.assertEqual(self.d.compared(text), shown)
        for text in ("Requires level 51 (you: 40).", "New: Something nobody knows", "x to Nothing"):
            self.assertEqual(self.d.compared(text), text)
        variant = {"warnings": ["Drawback: 10% increased Duration"], "infos": ["New: 10% increased Duration"], "more": [{"label": "x% increased Lightning Damage", "before": [0], "after": [5]}]}
        shown = gl.texts_for({"drops": [{"comparison": {"variants": [variant]}}]}, self.d)
        self.assertEqual([shown[x] for x in (variant["warnings"][0], variant["infos"][0], variant["more"][0]["label"])], ["Drawback: 10% verlängerte Dauer", "New: 10% verlängerte Dauer", "x% erhöhter Blitzschaden"])

    def test_an_addition_has_a_plus(self):
        """The list of the trade site has no signs. French and Russian write a plus where English says “increased”, and it was only there after the page of this type of item was loaded."""
        for code, local, plain, shown in (("fr", "#% au Bonus de Dégâts critiques", "#% d'Augmentation des Dégâts", ("+14% au Bonus de Dégâts critiques", "14% d'Augmentation des Dégâts")),
                                          ("ru", "#% к бонусу критического урона", "#% увеличение урона", ("+14% к бонусу критического урона", "14% увеличение урона")),
                                          ("de", "#% erhöhter kritischer Schadensbonus", "#% erhöhter Schaden", ("14% erhöhter kritischer Schadensbonus", "14% erhöhter Schaden"))):
            d = gl.Dictionary({**json.loads(json.dumps(DATA["dictionary"])), "code": code, "mods": [], "stats": [[local, "#% increased Critical Damage Bonus"], [plain, "#% increased Damage"]]})
            self.assertEqual((d.shown("14% increased Critical Damage Bonus"), d.shown("14% increased Damage")), shown)
            self.assertEqual(d.to_english.options(shown[0]), ["14% increased Critical Damage Bonus"])
            self.assertEqual(d.compared("x% increased Critical Damage Bonus", [14]), local.replace("#", "x"))

    def test_a_line_that_the_game_only_has_with_its_number(self):
        """“1% … per 30” is in the list like this, so it stayed English among “More stats”, but not on the item."""
        d = gl.Dictionary({**json.loads(json.dumps(DATA["dictionary"])), "stats": [
            ["1% erhöhte Wiederaufladungsrate pro # Runenschutz", "1% increased Recharge Rate per # Runic Ward"], ["Projektile verursachen #% erhöhten Schaden gegen Gegner, die weiter entfernt sind als 6m", "Projectiles deal #% increased Damage against Enemies further than 6m"],
            ["Nach dem Verbrauch von 200 Mana überwachsen", "Overgrown after spending 200 mana"]]})
        for text, values, shown in (("x% increased Recharge Rate per 30 Runic Ward", [1.0], "x% erhöhte Wiederaufladungsrate pro 30 Runenschutz"),
                                    ("x% increased Recharge Rate per 30 Runic Ward", [3.0], "x% erhöhte Wiederaufladungsrate pro 30 Runenschutz"),
                                    ("Projectiles deal x% increased Damage against Enemies further than 6m", [-20.0], "Projektile verursachen x% erhöhten Schaden gegen Gegner, die weiter entfernt sind als 6m"),
                                    ("Overgrown after spending x mana", [200.0], "Nach dem Verbrauch von x Mana überwachsen"), ("Overgrown after spending x mana", [300.0], "Overgrown after spending x mana")):
            self.assertEqual(d.compared(text, values, [0]), shown)

    def test_lines_that_path_of_building_does_not_have(self):
        """They stood there in English: “Gürtel: Path of Building 2 hat „15% increased Duration“ nicht”."""
        self.d.local_names.update({"Arc": [("Lichtbogen", "GEM")]})
        texts = {"Belt: Path of Building 2 does not have “15% increased Duration; +25% to Lightning Resistance”.": "Belt: Path of Building 2 does not have “15% verlängerte Dauer; +25% zu Blitzwiderstand”.",
                 "Lines of your gear that Path of Building 2 does not count: 15% increased Duration; Something nobody knows": "Lines of your gear that Path of Building 2 does not count: 15% verlängerte Dauer; Something nobody knows",
                 "Lines of your passives that Path of Building 2 does not count: 15% increased Duration": "Lines of your passives that Path of Building 2 does not count: 15% verlängerte Dauer",
                 "Path of Building 2 does not know these gems, they are not counted: Arc, Echo.": "Path of Building 2 does not know these gems, they are not counted: Lichtbogen, Echo."}
        self.assertEqual({a: self.d.compared(a) for a in texts}, texts)
        shown = gl.texts_for({"pob": {"problems": list(texts)[:1]}, "notes": list(texts)[1:]}, self.d)
        self.assertEqual({a: shown.get(a) for a in texts}, texts)
        self.assertLessEqual({"pob", "notes", "problems"}, server.IN_GAME)

    def test_a_skill_that_is_a_normal_word(self):
        """In French “l’Arc du marchand” is his bow, and it became “l’Arc électrique”."""
        self.d.local_names.update({"Arc": [("Lichtbogen", "GEM")], "Spar": [("Rauferei", "GEM")]})
        self.assertEqual((gl.names_in("Garde l’Arc actuel.", self.d, code="fr"), gl.names_in("Spar dir das Gold.", self.d, code="de")), ({}, {}))
        self.assertEqual((gl.names_in("Dein Arc trifft.", self.d, code="de"), gl.names_in("Your Arc hits.", self.d, {"Arc"}, code="en")), ({"Arc": "Lichtbogen"},) * 2)

    def test_names_of_magic_items_stay_whole(self):
        """“Caster's Bone Wand of Havoc”: not only the part in the middle is replaced."""
        old, gamedata.affix_names = gamedata.affix_names, lambda: ({"Humming", "Sapphire"}, {"of Speed"})
        try:
            self.assertEqual(gl.names_in("Keep Humming Sapphire Ring of Speed", self.d), {"Humming Sapphire Ring of Speed": "Humming Sapphire Ring of Speed"})
            self.assertEqual(gl.names_in("Superior Sapphire Ring, Sapphire Ring", self.d), {"Superior Sapphire Ring": "Saphirring (hochwertig)", "Sapphire Ring": "Saphirring"})
        finally:
            gamedata.affix_names = old

    def test_names_of_rare_items_stay_whole(self):
        """The example of the tour wears “Grim Shroud”, and there is a skill called “Shroud”: the remark about it said “Grim Schleier”."""
        text = "Dex-Falle: Körperrüstung (Grim Entangle) braucht 31, du hättest nur noch 27. Entangle"
        self.assertEqual(gl.names_in(text, self.d, None, {"Grim Entangle"}), {"Grim Entangle": "Grim Entangle", "Entangle": "Umschlingung"})
        worn = {"body": poeitem.parse("Item Class: Body Armours\nRarity: Rare\nGrim Entangle\nRusted Cuirass"), "boots": None}
        with tempfile.TemporaryDirectory() as t, mock.patch.multiple(server, C=server.Paths(Path(t)), read_gear=lambda: (worn, {})), mock.patch.object(server.translation, "answer_code", lambda: "de"):
            self.assertEqual(server.names_of_game({"warnings": ["(Grim Entangle)"]}, self.d), {"Grim Entangle": "Grim Entangle"})
            kept = [{"item": {"name": "Storm Entangle", "rarity": "Rare"}, "ai": "Storm Entangle, Entangle"}]
            self.assertEqual(server.names_of_game({"kept": kept}, self.d), {"Storm Entangle": "Storm Entangle", "Entangle": "Umschlingung"})
            for n, save in enumerate((server.new_drop, lambda x: server.write_kept([{"id": "1", "text": x}]), lambda x: server.put_in_archive([("2026-12-24 01:00:00", x)]))):
                name = f"Gale{'e' * n} Entangle"  # an answer of the AI comes without the item it is about
                save(f"Item Class: Gloves\nRarity: Rare\n{name}\nFirm Bracers")
                self.assertEqual(server.names_of_game({"answer": f"{name}, Entangle"}, self.d), {name: name, "Entangle": "Umschlingung"})
            base, local = next((n, x) for n, x in ((n, self.d.local_name(n, ("ITEM",))) for n in self.d.local_names) if x and x != n and " " in n)
            ring = f"Item Class: Rings\nRarity: Rare\n{base}\n--------\nItem Level: 45\n--------\nUnidentified"  # its only name is the one of its base
            server.new_drop(ring)
            for more in ({}, {"drops": [{"item": poeitem.parse(ring)}]}):
                self.assertEqual(server.names_of_game({"answer": base, **more}, self.d), {base: local})
            earlier = f"## 2026-01-02 03:04:05 · Check: Past Entangle, {base}, Rage Entangle (+3) · Opus\n\n### 1. Past Entangle\n**Keep**\n- Entangle\n\n### {base}\n**Keep**\n\n**Discard:** Rage Entangle"  # not there any more
            self.assertEqual(server.names_of_game({"ai": earlier}, self.d), {"Past Entangle": "Past Entangle", "Rage Entangle": "Rage Entangle", "Entangle": "Umschlingung", base: local})
            advice = "## 2026-01-02 03:04:05 · Question · Opus\n\n### Rapid Casting\nReplace Rapid Casting I.\n\n### Gone Entangle\nIt stays."  # a heading can also be the beginning of a name
            found = server.names_of_game({"ai": advice}, self.d)
            self.assertEqual((found["Rapid Casting I"], found["Gone Entangle"]), ("Schnelles Zaubern I", "Gone Entangle"))
            with mock.patch.object(server, "read", side_effect=PermissionError(13, "used by another process")):  # the answer comes all the same
                self.assertEqual(server.names_of_game({"answer": "Entangle"}, self.d), {"Entangle": "Umschlingung"})
                with mock.patch.object(server.translation, "answer_code", lambda: "en"), mock.patch.object(server, "read_skills", side_effect=PermissionError(13, "used by another process")):
                    self.assertEqual(server.names_of_game({"answer": "Exalted Orb"}, self.d), {"Exalted Orb": "Erhabene Sphäre"})

    def test_a_base_with_quality(self):
        """“Superior Sapphire Ring” was only “Saphirring” in a German game. The forms are the ones of the game, their order is male and female, first of one and then of several."""
        self.assertEqual((self.d.shown("Superior Sapphire Ring"), self.d.shown("Superior Unknown Ring")), ("Saphirring (hochwertig)", "Superior Unknown Ring"))
        french = "^(.*) (?:supérieur|supérieure|supérieurs|supérieures)$"
        for pattern, base, expected in ((french, "Heaume de goliath", "Heaume de goliath supérieur"), (french, "Bague de saphir", "Bague de saphir supérieure"), (french, "Gants en cuir", "Gants en cuir supérieurs"),
                                        (french, "Bottes en cuir", "Bottes en cuir supérieures"), (french, "Focus d'os", "Focus d'os supérieur"), (french, "Épée longue", "Épée longue supérieure"),
                                        ("^(.*) (?:Superior|Superior|Superiores|Superiores)$", "Botas de cuero", "Botas de cuero Superiores"), ("^(.*) de Qualidade Superior$", "Anel", "Anel de Qualidade Superior"),
                                        ("^Superior (.*)$", "Sapphire Ring", "Superior Sapphire Ring"), ("^上質な (.*)$", "サファイアの指輪", "上質な サファイアの指輪"),
                                        ("^(?:Exceptionnel|Exceptionnelle|Exceptionnels|Exceptionnelles) (.*)$", "Bague de saphir", "Exceptionnelle Bague de saphir"),
                                        ("^(?:Der|Die|Das|Die|Die|Die) (.*)$", "Ring", "Ring"), ("^(.*$", "Ring", "Ring"), ("", "Ring", "Ring"), (None, "Ring", "Ring")):  # not certain: only the base
            with self.subTest(pattern=pattern, base=base):
                self.d.words["ITEM_SUPERIOR"] = pattern
                self.assertEqual(self.d.with_quality("Superior ", base), expected)
                if expected != base:
                    self.assertEqual(self.d.without_quality(expected), (base, "Superior "))

    def test_the_name_of_the_last_copied_item(self):
        """The hint of the light at the top said “Last copied: Sapphire Ring” in a German game."""
        with mock.patch.dict(server.STATUS, {"last": {"time": "2026-12-23 20:00:00", "name": "Sapphire Ring", "target": "Drops"}}):
            for d, name in ((self.d, "Saphirring"), (None, "Sapphire Ring")):
                with mock.patch.object(server, "dictionary", lambda d=d: d):
                    self.assertEqual(server.shown_status()["last"]["name"], name)
            self.assertEqual(server.STATUS["last"]["name"], "Sapphire Ring")
            server.STATUS["last"] = None
            self.assertIsNone(server.shown_status()["last"])

    def test_the_name_of_the_item_that_was_replaced(self):
        """“Last copied: Saphirring → Ausrüstung: Ring 1 (statt Ruby Ring)”, also on the card."""
        for target, shown in (("Gear: Ring 1 (instead of Sapphire Ring)", "Gear: Ring 1 (instead of Saphirring)"), ("Support for Entangle", "Support for Umschlingung"), ("Kept", "Kept")):
            with self.subTest(target), mock.patch.object(server, "dictionary", lambda: self.d), \
                    mock.patch.dict(server.STATUS, {"last": {"time": "2026-12-23 20:00:00", "name": "X", "target": target}, "gear_last": {"slot": "ring1", "name": "X", "old": "Sapphire Ring"}}):
                self.assertEqual((server.shown_status()["last"]["target"], server.shown_status()["gear_last"]["old"]), (shown, "Saphirring"))
                with mock.patch.multiple(server, state=lambda: {"calculated": {"act": 1}, "equip": {}, "char": {}}, focus=lambda: [], market_info=lambda i: None):
                    ring = poeitem.parse("Item Class: Rings\nRarity: Normal\nRing\n--------\nItem Level: 1")
                    self.assertEqual(server.card_content(ring, target, compared=False)["target"], shown)

    def test_words_for_search_strings(self):
        self.assertIn("Item Class: Rings = Gegenstandsklasse: Ringe", gl.glossary(self.d))


class Lines(unittest.TestCase):
    def test_values_move_to_their_place(self):
        p = gl.Patterns(samples=[["4초 동안 150 생명력 회복", "Recovers 150 Life over 4 Seconds"]])
        self.assertEqual(p.options("3초 동안 920 생명력 회복"), ["Recovers 920 Life over 3 Seconds"])

    def test_ranges_signs_and_decimals(self):
        p = gl.Patterns([["#% zu Feuerwiderstand", "#% to Fire Resistance"], ["Fügt # bis # Feuerschaden pro 25 Stärke hinzu", "Adds # to # Fire Damage per 25 Strength"]])
        self.assertEqual(p.options("+24(20-25)% zu Feuerwiderstand"), ["+24(20-25)% to Fire Resistance"])
        self.assertEqual(p.options("-12(-15--10)% zu Feuerwiderstand"), ["-12(-15--10)% to Fire Resistance"])
        self.assertEqual(p.options("3,5% zu Feuerwiderstand"), ["3.5% to Fire Resistance"])
        self.assertEqual(p.options("Fügt 1 bis 2 Feuerschaden pro 25 Stärke hinzu"), ["Adds 1 to 2 Fire Damage per 25 Strength"])
        self.assertEqual(p.options("Fügt 1 bis 2 Feuerschaden pro 20 Stärke hinzu"), [])  # another modifier

    def test_lines_in_another_order(self):
        """A page has the same lines in another order. Only what is unique by its values belongs together."""
        german = ["Länge beträgt 2.5 Meter", "Ranken sind 50% größer", "Ranken verursachen 50% mehr Schaden", "Maximal 1 Bereich"]
        english = ["Vines deal 50% more damage", "Vine length is 2.5 metres", "Vines are 50% larger", "Limit 1 area"]
        self.assertEqual(gl._pair(german, english), [["Länge beträgt 2.5 Meter", "Vine length is 2.5 metres"], ["Maximal 1 Bereich", "Limit 1 area"]])

    @staticmethod
    def skill(name: str, *blocks) -> str:
        """A page as poe2db writes it. A text in brackets is the name of a part, a tuple is one text in two lines."""
        name_of = lambda z: f'</div><div class="hybridHeader gemTabs"><div class="TitleBar"><span class="ItemType align-middle">{z[1:-1]}</span></div></div><div class="Stats">'  # noqa: E731
        return (f'<div class="newItemPopup x"><p>{name}</p><div class="separator"></div><div class="Stats">' +
                "".join(name_of(z) if z[0][0] == "[" else f'<div class="explicitMod">{"<br/>".join([z] if isinstance(z, str) else z)}</div>' for z in blocks) + '</div><div class="card">')

    def test_a_skill_with_a_line_less_in_one_language(self):
        """The German page of Entangle has no line for the damage of the vines. All 34 other lines stayed English, and so did the names of the parts."""
        english = self.skill("Entangle", "Conjures a rootbound fissure", "[Fissures]", "Deals (4-111) to (6-167) Physical Damage", "Limit (4-8) Fissures", "is area damage [1]", "Additional Effects From Quality:",
                             "+(0-4) to Fissure Limit", "[Vines]", "Deals (1-29) to (1-43) Physical Damage", "Each attached Vine Slows enemy by 15%", "is area damage [1]", "Additional Effects From Quality:")
        german = self.skill("Umschlingung", "Beschwört eine Spalte", "[Spalten]", "Verursacht (4-111) bis (6-167) physischen Schaden", "Maximal (4-8) Spalten", "is area damage [1]", "Zusätzliche Effekte durch Qualität:",
                            "+(0-4) zu maximalen Spalten", "[Ranken]", "Jede Ranke verlangsamt um 15%", "is area damage [1]", "Zusätzliche Effekte durch Qualität:")
        d = gl.Dictionary({**json.loads(json.dumps(DATA["dictionary"])), "gems": {}})
        with mock.patch.object(gamedata, "_write"):
            pairs = gl.gem_lines(d, "Entangle", lambda url: german if "/de/" in url else english)
        self.assertEqual(pairs, [["Umschlingung", "Entangle"], ["Beschwört eine Spalte", "Conjures a rootbound fissure"], ["Spalten", "Fissures"],
                                 ["Verursacht (4-111) bis (6-167) physischen Schaden", "Deals (4-111) to (6-167) Physical Damage"], ["Maximal (4-8) Spalten", "Limit (4-8) Fissures"],
                                 ["Zusätzliche Effekte durch Qualität:", "Additional Effects From Quality:"], ["+(0-4) zu maximalen Spalten", "+(0-4) to Fissure Limit"], ["Ranken", "Vines"],
                                 ["Jede Ranke verlangsamt um 15%", "Each attached Vine Slows enemy by 15%"], ["Zusätzliche Effekte durch Qualität:", "Additional Effects From Quality:"]])
        self.assertEqual([d.part("Entangle", x) for x in ("Fissures", "Vines", "Explosion")], ["Spalten", "Ranken", "Explosion"])
        self.assertEqual(d.part("Volcano", "Fissures"), "Fissures", "another skill can have another word for it")
        with mock.patch.object(server, "dictionary", lambda: d):
            self.assertEqual(server.with_parts([{"name": "Entangle", "part": "Vines"}, {"name": "Entangle", "part": "Beam"}, {"name": "Frostbolt", "part": None}]),
                             [{"name": "Entangle", "part": "Vines", "part_in_game": "Ranken"}, {"name": "Entangle", "part": "Beam"}, {"name": "Frostbolt", "part": None}])

    def test_what_is_clear_in_a_section_of_a_skill(self):
        def pairs(german, english):
            return [(x, y) for x, y in gl._section(*([(z[0][0] == "[", [z] if isinstance(z, str) else list(z)) for z in side] for side in (german, english)))]
        for name, german, english, left_out in (
                ("a sign", ["A", "12% B", "C"], ["a", "+12% b", "c"], []),
                ("a sign that is only a mistake of the English page", ["A", "0.6 Meter", "C"], ["a", "-0.6 metres", "c"], ["0.6 Meter"]),
                ("a word for the sign", ["A", "-30% B"], ["a", "b 30% less"], []),
                ("another number", ["A", "3 B", "C", "5 D"], ["a", "2 b", "c", "5 d"], ["3 B"]),
                ("a line less, nobody knows which one", ["A", "C", "5 D"], ["a", "b", "c", "5 d"], ["A", "C"]),
                ("a line less next to one of its kind", ["A", "5 D"], ["a", "7 b", "5 d"], []),
                ("the same values twice and a line less", ["1 A", "5 B", "5 C", "7 D"], ["1 a", "5 b", "7 d"], ["5 B", "5 C"]),
                ("the same values twice", ["1 A", "+5 B", "5 C", "7 D"], ["1 a", "5 b", "5 c", "7 d"], []),
                ("two others", ["A", "3 B", "4 C", "D"], ["a", "5 b", "6 c", "d"], ["A", "3 B", "4 C", "D"]),
                ("another order", ["1 A", "B", "2 C", "D"], ["2 c", "b", "1 a", "d"], ["B", "D"]),
                ("a text in two lines", [("mit beiden Waffen", "und 30% weniger"), "2 B"], [("with both weapons with 30%", "less damage"), "2 b"], ["mit beiden Waffen", "und 30% weniger"]),
                ("in two lines in both languages", [("Vines", "3 B"), "2 C"], [("v", "3 b"), "2 c"], []),
                ("a part more", ["[X]", "A", "[Y]", "B"], ["[x]", "a"], ["[X]", "A", "[Y]", "B"])):
            with self.subTest(name):
                found, flat = pairs(german, english), lambda side: [y for z in side for y in ([z] if isinstance(z, str) else z)]
                self.assertEqual([x for x in flat(german) if x not in [a for a, _ in found]], left_out)
                for x, y in found:
                    letter = lambda z: next(c for c in z.lower() if c.isalpha())  # noqa: E731
                    self.assertEqual(letter(x), letter(y), found)

    def test_pages_of_an_earlier_version_are_read_again(self):
        old = {"format": gl.FORMAT, **json.loads(json.dumps(DATA["dictionary"])), "gems": {"Entangle": [["Alt", "Old"]]}}
        with mock.patch.object(gamedata, "_read", lambda *_: json.loads(json.dumps(old))), mock.patch.dict(gl._CACHE, clear=True):
            self.assertEqual((gl.stored("de").data["gems_old"], gl.stored("de").data["gems"]), (["Entangle"], old["gems"]))
            old.update(gem_reader=gl.GEM_READER, gems_old=[])
            gl._CACHE.clear()
            self.assertEqual(gl.stored("de").data["gems_old"], [])

    def test_a_sign_that_is_part_of_the_text(self):
        """Portuguese writes “+34%” and “-34%” where English has the words “more” and “less”. The sign decides which text it is, and it does not go with the value."""
        p = gl.Patterns([["ㅤ+#% de dano mágico", "#% more Spell Damage"], ["ㅤ+#% de armadura", "#% more Armour"], ["ㅤ-#% de armadura", "#% less Armour"],
                         ["#% de resistência a fogo", "#% to Fire Resistance"], ["+# de vida máxima", "+# to maximum Life"], ["dano de #%-#%", "#% - #% damage"]])
        for text, expected in (("ㅤ+34(32-37)% de dano mágico", "34(32-37)% more Spell Damage"), ("ㅤ+12% de armadura", "12% more Armour"), ("ㅤ-57% de armadura", "57% less Armour"),
                               ("+17% de resistência a fogo", "+17% to Fire Resistance"), ("-5% de resistência a fogo", "-5% to Fire Resistance"),
                               ("+38(30-39) de vida máxima", "+38(30-39) to maximum Life"), ("dano de 50%-4%", "50% - 4% damage")):
            self.assertEqual(p.options(text), [expected], text)
        self.assertEqual(gl.Patterns([["#% less Armour", "ㅤ-#% de armadura"]]).options("57% less Armour"), ["ㅤ-57% de armadura"])

    @staticmethod
    def pages(*mods):
        """The page of a type of item in two languages: (text in the game, English text)"""
        return [f"new ModsView({json.dumps({'normal': [{'str': m[i]} for m in mods]}, ensure_ascii=False)});" for i in (0, 1)]

    def test_the_report_about_the_game_data(self):
        """“Check game data” said “Hale: +(10-19) to maximum Life” in every game. What is stored stays English, the same marks are used for what you have read."""
        page = lambda i: "new ModsView(" + json.dumps({"normal": [{"Name": m[i], "str": t[i]} for m, t in ((("Gesunder", "Hale"), ("+(10—19) zu maximalem Leben", "+(10—19) to maximum Life")), (("des Fuchses", "of the Fox"), ("+(5—8) zu Geschick", "+(5—8) to Dexterity")))]}, ensure_ascii=False) + ");"  # noqa: E731
        self.assertEqual(gl.mod_names(page(0), page(1)), {"Hale": "Gesunder", "of the Fox": "des Fuchses"})
        self.assertEqual(gl.mod_names(*(f'new ModsView({json.dumps({"normal": [{"Name": n, "str": "x"}]})});' for n in ("- 여우", "of the Fox"))), {"of the Fox": "여우"})
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        elsewhere = mock.patch.object(gamedata, "DIR", Path(folder.name))  # otherwise it replaces the texts that the app has loaded for a German game
        elsewhere.start()
        self.addCleanup(elsewhere.stop)
        asked, pages = [], {"de/Boots": page(0), "us/Boots": page(1)}
        source = lambda url: asked.append(url) or pages[url.removeprefix(gl.DB_URL)]  # noqa: E731
        d = gl.Dictionary({**json.loads(json.dumps(DATA["dictionary"])), "code": "de", "pages": ["Boots"], "classes": {"Stiefel": "Boots"}})
        self.assertFalse(gl.load_type(d, "Boots", source), "copying an item does not wait for the names")
        self.assertTrue(gl.load_type(d, "Boots", source, names=True))
        self.assertFalse(gl.load_type(d, "Boots", source, names=True))
        self.assertEqual((len(asked), d.data["pages"]), (2, ["Boots"]))
        life = "+(10-19) to maximum Life (from item level 1)"
        report = {"checked": "x", "conflicts": [{"page": "Boots", "item": "Gale League", "mod": "Hale", "game": "T9 +12 to maximum Life", "data": "unknown"}],
                  "affected": [{"place": "Boots", "item": "Gale League", "page": "Boots", "mod": "of the Fox", "old": "+(5-8) to Dexterity (from item level 1)", "new": ""}],
                  "facts": [{"topic": "Rules for waystones", "ok": False, "points": ["new or changed waystone mod: +12 to maximum Life", "Rule “x” no longer matches any mod"]}],
                  "reports": [{"time": "x", "errors": {"Boots_dex": "?"}, "changes": [{"name": "Hale", "kind": "changed", "old": life, "new": f"{life}; {life}", "pages": ["Boots_str_int"]}, {"name": "Unheard-of", "kind": "new", "old": "", "new": life, "pages": []}]}]}
        before, shown = json.dumps(report), d.game_data(report)
        self.assertEqual(json.dumps(report), before)
        own = "+(10-19) zu maximalem Leben (from item level 1)"
        self.assertEqual(shown["conflicts"][0], {"page": "Boots", "item": "Gale League", "mod": "Gesunder", "game": "T9 +12 zu maximalem Leben", "data": "unknown"})
        self.assertEqual([shown["affected"][0][k] for k in ("mod", "old", "new")], ["des Fuchses", "+(5-8) zu Geschick (from item level 1)", ""])
        self.assertEqual(shown["facts"][0]["points"], ["new or changed waystone mod: +12 zu maximalem Leben", "Rule “x” no longer matches any mod"])
        r = shown["reports"][0]
        self.assertEqual((list(r["errors"]), r["changes"][0]), (["Stiefel (Ges)"], {"name": "Gesunder", "kind": "changed", "old": own, "new": f"{own}; {own}", "pages": ["Stiefel (Str/Int)"]}))
        self.assertEqual((r["changes"][1]["name"], r["changes"][1]["new"]), ("", own), "a name nobody has seen in the game says less than the modifier")

    def test_a_line_is_more_than_a_part_of_another_modifier(self):
        """In Korean the second line of one modifier is the same as another modifier. In English it is not."""
        one = ("튕겨낸 피해 방지 +(3—5)%", "Prevent +(3—5)% of Damage from Deflected Hits")
        two = ("최근 4초 이내 명중을 튕겨내지 않은 경우<br>튕겨낸 피해 방지 +5%", "Prevent +5% of Damage from Deflected Hits if you've<br>Deflected no Hits Recently")
        for mods in ((one, two), (two, one)):
            self.assertEqual(gl.Patterns([], gl.mod_pairs(*self.pages(*mods))).options("튕겨낸 피해 방지 +4(3-5)%")[0], "Prevent +4(3-5)% of Damage from Deflected Hits", mods)

    def test_the_modifiers_of_a_waystone_in_both_spellings(self):
        """The page of the waystones has tables, and in the other languages nothing was read out of them. Where the trade site writes a modifier in another way, it was not known."""
        table = lambda name, *rows: f'<div id="{name}Mods"><table><tr><th>Level</th><th>Text</th></tr>' + "".join(f"<tr><td>1</td><td><div class='x'><div class=\"explicitMod\">{r}</div></div></td></tr>" for r in rows) + "</table></div>"  # noqa: E731
        num = '<span class="mod-value">(12<span class="ndash">—</span>25)</span>'
        chinese = table("DesecratedWaystone", f"怪物獲得等同於最大生命{num}%的額外最大能量護盾<br>map pack size +% final from map [12]", "怪物擊中時造成1層緩速藤蔓") + table("換界石", "玩家定期受到<b>脆弱</b>詛咒") + '<div id="地圖"><table><tr><td>別的</td></tr></table></div>'
        english = (table("DesecratedWaystone", f"Monsters gain {num}% of maximum Life as Extra maximum Energy Shield<br>map pack size +% final from map [12]", "Monsters inflict 1 Grasping Vine on Hit")
                   + table("Waystones", "Players are periodically Cursed with Vulnerability") + '<div id="Map"><table><tr><td>Another</td></tr></table></div>')
        pairs = gl.mod_pairs(chinese, english)
        self.assertEqual([x[1] for x in pairs], ["Monsters gain (12-25)% of maximum Life as Extra maximum Energy Shield", "Monsters inflict 1 Grasping Vine on Hit", "Players are periodically Cursed with Vulnerability"])
        p = gl.Patterns([["怪物獲得等同於#%最大生命的額外最大能量護盾", "Monsters gain #% of maximum Life as Extra maximum Energy Shield"]], pairs)
        for line in ("怪物獲得等同於18(12-25)%最大生命的額外最大能量護盾", "怪物獲得等同於最大生命18(12-25)%的額外最大能量護盾"):
            self.assertEqual(p.options(line)[:1], ["Monsters gain 18(12-25)% of maximum Life as Extra maximum Energy Shield"], line)
        self.assertEqual(gl.mod_pairs(chinese, english.replace("Monsters inflict 1 Grasping Vine on Hit", "</td></tr><tr><td>").replace("Waystones", "Other")), [["玩家定期受到脆弱詛咒", "Players are periodically Cursed with Vulnerability"]],
                         "a list with more rows in one language: nobody knows which belong together")

    def test_a_sign_in_one_language_only(self):
        p = gl.Patterns([], gl.mod_pairs(*self.pages(("(12—18)% Chance, einen Gegner zu durchbohren", "+(12—18)% Surpassing chance to Pierce a target"))))
        self.assertEqual(p.options("14(12-18)% Chance, einen Gegner zu durchbohren"), ["+14(12-18)% Surpassing chance to Pierce a target"])

    def test_the_same_number_twice_in_another_order(self):
        """Nobody can say which 4 is which, but it is the text of exactly these numbers."""
        p = gl.Patterns([], gl.mod_pairs(*self.pages(("Gewährt 4 Sekunden lang 4% als Wache, höchstens 20%", "Gain 4% as Guard, up to 20%, for 4 seconds"))))
        self.assertEqual(p.options("Gewährt 4 Sekunden lang 4% als Wache, höchstens 20%"), ["Gain 4% as Guard, up to 20%, for 4 seconds"])
        self.assertEqual(p.options("Gewährt 5 Sekunden lang 4% als Wache, höchstens 20%"), [])

    def test_a_text_for_one_number_comes_first(self):
        p = gl.Patterns([["볼트 #개 추가 장전", "Loads # additional bolts"], ["볼트 1개 추가 장전", "Loads an additional bolt"]])
        self.assertEqual([p.options(f"볼트 {n}개 추가 장전")[0] for n in (1, 2)], ["Loads an additional bolt", "Loads 2 additional bolts"])

    def test_the_list_without_the_sign_of_the_game(self):
        """The list has “1 to Armour per Strength”, the item “+1 to Armour per Strength”."""
        for local, listed in (("+1 zu Rüstung pro Stärke", "1 zu Rüstung pro Stärke"), ("ค่าเกราะ +1 ต่อ Strength", "ค่าเกราะ +1 ต่อ Strength")):
            p = gl.Patterns([[listed, "1 to Armour per Strength"]], [[local, "+1 to Armour per Strength"]])
            self.assertEqual(p.options(local)[0], "+1 to Armour per Strength")

    def test_pages_with_marks_of_the_game(self):
        """The Thai pages still have marks such as “<size:37>{…}”, written as they are or as “&lt;…&gt;”. The size is no value of the line."""
        page = lambda name, tags, time: f'<div class="newItemPopup x"><p>{name}</p><p>{tags}</p><p>{time}: 0.90 sec</p>'  # noqa: E731
        local, english = (gl.gem_box(x)[0] for x in (page("&lt;size:37&gt;{พายุฟ้าผ่า}", "พื้นที่, สายฟ้า", "<size:38>{เวลาร่าย}"), page("Thunderstorm", "AoE, Lightning", "Cast Time")))
        self.assertEqual(local, ["พายุฟ้าผ่า", "พื้นที่, สายฟ้า", "เวลาร่าย: 0.90 sec"])
        self.assertEqual([x[1] for x in gl._pair(local, english)], english)
        card = '<a class="whiteitem x" href="Ashen_Staff">Ashen Staff</a><div>ให้สกิล: <size:37>{ลูกพลังไฟ}</div>'
        self.assertEqual(gl.read_cards(card)["Ashen_Staff"], ["Ashen Staff", "ให้สกิล: ลูกพลังไฟ"])
        self.assertEqual(gl.read_places('<a href="/th/Blood_Sacrifice">&lt;size:37&gt;{สังเวยโลหิต}</a>', '<a href="/us/Blood_Sacrifice">Blood Sacrifice</a>'), {"Blood Sacrifice": "สังเวยโลหิต"})

    def test_wrong_mark_of_the_source(self):
        """“increased” that is marked as “reduced” there must not turn around."""
        local = json.dumps({"ref": "#% increased Damage", "matchers": [{"string": "#% erhöhter Schaden", "negate": True}]}, ensure_ascii=False)
        english = json.dumps({"ref": "#% increased Damage", "matchers": [{"string": "#% increased Damage"}, {"string": "#% reduced Damage", "negate": True}]})
        self.assertEqual(gl.read_stats(local, english), [["#% erhöhter Schaden", "#% increased Damage"]])

    def test_tags_with_and_without_accents(self):
        d = gl.Dictionary({**json.loads(json.dumps(DATA["dictionary"])), "tags": {"Resistance": "Resistance", "Élémentaire": "Elemental"}})
        self.assertEqual(d.header('{ Suffix-Modifikator "x" (Level: 7) — Élémentaire, Résistance }'), '{ Suffix Modifier "x" (Tier: 7) — Elemental, Resistance }')

    def test_singular_and_plural(self):
        p = gl.Patterns(cards=[["Hält 3 Sekunde an", "Lasts 3 Second"]])
        self.assertEqual(p.options("Hält 4 Sekunden an"), ["Lasts 4 Seconds"])
        self.assertEqual(p.options("Hält 4 Stunden an"), [])


class PassiveTree(unittest.TestCase):
    OURS = {"nodes": {"1": {"n": "Critical Overload", "s": ["15% increased Critical Hit Chance", "Second line"], "t": "notable"},
                      "2": {"n": "Mana", "s": ["10% increased Mana Regeneration Rate"], "t": "normal"},
                      "3": {"n": "", "s": [], "t": "normal"}},
            "classes": [{"name": "Druid", "ascendancies": [{"name": "Oracle"}]}]}
    THEIRS = {"nodes": {"1": {"name": "Kritische Überlastung", "stats": ["15% erhöhte [Critical|kritische Trefferchance]", "Zweite <underline>{<size:37>{Zeile}}"]},
                        "2": {"name": "Mana", "stats": ["eine", "zwei"]}, "3": {"stats": []}},
              "classes": [{"name": "Druide", "ascendancies": [{"name": "Orakel"}]}]}

    ENGLISH = {"nodes": {"1": {"name": "Critical Overload", "stats": ["15% increased [Critical|Critical Hit Chance]", "Second <underline>{<size:37>{line}}"]},
                         "2": {"name": "Mana", "stats": ["10% increased Mana Regeneration Rate"]}, "3": {"stats": []}}}

    def test_reading(self):
        t = gl.read_tree(json.dumps(self.THEIRS), self.OURS, json.dumps(self.ENGLISH))
        self.assertEqual(t["behind"], 0)
        self.assertEqual(t["nodes"], {"1": ["Kritische Überlastung", ["15% erhöhte kritische Trefferchance", "Zweite Zeile"]],
                                      "2": ["Mana", None]})  # another number of values: they stay English
        self.assertEqual(t["classes"], {"Druid": "Druide", "Oracle": "Orakel"})
        with self.assertRaises(ValueError):
            gl.read_tree(json.dumps({"nodes": {}}), self.OURS, json.dumps(self.ENGLISH))

    def test_an_old_tree_after_a_patch_shows_no_old_numbers(self):
        ours = json.loads(json.dumps(self.OURS))
        ours["nodes"]["1"]["s"][0] = "20% increased Critical Hit Chance"  # another number
        t = gl.read_tree(json.dumps(self.THEIRS), ours, json.dumps(self.ENGLISH))
        self.assertEqual((t["nodes"]["1"], t["behind"]), (["Kritische Überlastung", None], 1))
        ours["nodes"]["1"]["n"], ours["nodes"]["4"] = "Critical Overload and Mana", {"n": "Quite New", "s": ["1% more"], "t": "normal"}
        theirs = {**self.THEIRS, "nodes": {**self.THEIRS["nodes"], "5": {"name": "Nur dort", "stats": []}}}
        with self.assertRaises(ValueError):
            gl.read_tree(json.dumps(theirs), {**ours, "nodes": {"4": ours["nodes"]["4"]}}, json.dumps(self.ENGLISH))
        del ours["nodes"]["4"]
        self.assertEqual(gl.read_tree(json.dumps(theirs), ours, json.dumps(self.ENGLISH))["nodes"]["1"], ["Critical Overload and Mana", None])

    OURS_BY_CLASS = {**OURS, "by_class": {"Druid": {"1": {"n": "Harbinger of Disaster", "s": ["10% increased Damage"]}, "2": {"n": "Life", "s": ["x"]}}}}
    THEIRS_BY_CLASS = {**THEIRS, "skillOverrides": {"9": {"name": "Vorbote des Unglücks", "stats": ["10% erhöhter Schaden"]}}, "classes": [{**THEIRS["classes"][0], "overridePairs": {"1": 9, "2": 10}}]}

    ENGLISH_BY_CLASS = {**ENGLISH, "skillOverrides": {"9": {"name": "Harbinger of Disaster", "stats": ["10% increased Damage"]}}, "classes": [{"name": "Druid", "overridePairs": {"1": 9}, "ascendancies": [{"name": "Oracle"}]}]}

    def files(self, theirs, english=None):
        """The website: the file of a language, and the English one"""
        return lambda url: json.dumps((english or self.ENGLISH_BY_CLASS) if url.endswith("_us.json") else theirs)

    def test_passives_that_are_different_for_a_class(self):
        self.assertEqual(gl.read_tree(json.dumps(self.THEIRS_BY_CLASS), self.OURS_BY_CLASS, json.dumps(self.ENGLISH_BY_CLASS))["by_class"], {"Druid": {"1": ["Vorbote des Unglücks", ["10% erhöhter Schaden"]]}})
        self.assertEqual(gl.read_tree(json.dumps(self.THEIRS), self.OURS_BY_CLASS, json.dumps(self.ENGLISH_BY_CLASS))["by_class"], {"Druid": {}})
        old = {**self.ENGLISH_BY_CLASS, "skillOverrides": {"9": {"name": "Harbinger of Disaster", "stats": ["8% increased Damage"]}}}  # the website still has the numbers of the last version
        t = gl.read_tree(json.dumps(self.THEIRS_BY_CLASS), self.OURS_BY_CLASS, json.dumps(old))
        self.assertEqual((t["by_class"]["Druid"], t["behind"]), ({"1": ["Vorbote des Unglücks", None]}, 2))  # it knows nothing of the second one
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(gamedata, "DIR", Path(folder)):
            d = gl.Dictionary(json.loads(json.dumps(DATA["dictionary"])))
            stored = {k: v for k, v in gl.tree_texts(d, self.OURS, "1.0.0", True, self.files(self.THEIRS)).items() if k != "by_class"}  # of version 1.15.0
            gamedata._write("tree-de.json", stored)
            d.tree = None
            self.assertEqual(gl.tree_texts(d, self.OURS_BY_CLASS, "1.0.0", True, mock.Mock(side_effect=OSError))["nodes"]["1"][0], "Kritische Überlastung", "the old ones stay until the new ones are there")
            d.tree = None
            self.assertEqual(gl.tree_texts(d, self.OURS_BY_CLASS, "1.0.0", True, self.files(self.THEIRS_BY_CLASS))["by_class"]["Druid"]["1"][0], "Vorbote des Unglücks")
            self.assertEqual(gl.names_in("Nimm Critical Overload und Harbinger of Disaster.", d), {"Critical Overload": "Kritische Überlastung", "Harbinger of Disaster": "Vorbote des Unglücks"})

    def test_the_start_of_an_ascendancy(self):
        """It has a working title in every language: “Barbar” for the Warbringer. In English the app already shows the right name."""
        ours = {"nodes": {"1": {"n": "Warbringer", "s": [], "t": "asc-start"}, "2": {"n": "Warbringer", "s": [], "t": "notable"}}, "by_class": {"W2b": {"1": {"n": "Dark Warbringer", "s": []}}},
                "classes": [{"name": "Warrior", "start": "2", "ascendancies": [{"id": "W2", "name": "Warbringer", "start": "1"}, {"id": "W2b", "name": "Dark Warbringer", "start": "1"}]}]}
        theirs = {"nodes": {"1": {"name": "Barbar"}, "2": {"name": "Kriegsbringer (klein)"}}, "classes": [{"name": "Krieger", "ascendancies": [{"name": "Kriegsbringer"}, {"name": "Dunkler Kriegsbringer"}]}]}
        english = {"nodes": {"1": {"name": "Warbringer"}, "2": {"name": "Warbringer"}}}
        t = gl.read_tree(json.dumps(theirs), ours, json.dumps(english))
        self.assertEqual((t["nodes"], t["by_class"]), ({"1": ["Kriegsbringer", []], "2": ["Kriegsbringer (klein)", []]}, {"W2b": {"1": ["Dunkler Kriegsbringer", []]}}))

    def test_nobody_waits_for_the_website(self):
        """The page asks for these texts every two seconds. While they are loaded it goes on with what is there."""
        seen = []

        def source(url):
            other = threading.Thread(target=lambda: seen.append(gl.tree_texts(d, ours, "1.0.0")), daemon=True)
            other.start()
            other.join(3)
            return self.files(self.THEIRS)(url)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(gamedata, "DIR", Path(folder)):
            d, ours = gl.Dictionary(json.loads(json.dumps(DATA["dictionary"]))), self.OURS
            gl.tree_texts(d, ours, "1.0.0", True, source)
            self.assertEqual(seen, [{}, {}], "nothing is there yet")  # two files: the one of the language and the English one
            with mock.patch.object(gl, "RELOAD_DAYS", 0):
                gl.tree_texts(d, ours, "1.0.0", True, source)
            self.assertEqual([x["nodes"]["1"][0] for x in seen[2:]], ["Kritische Überlastung"] * 2, "the old ones stay until the new ones are there")

    def test_a_full_disk(self):
        """What was loaded is used all the same."""
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(gamedata, "DIR", Path(folder)), mock.patch.object(gamedata, "_write", side_effect=OSError(28, "No space left on device")):
            d = gl.Dictionary(json.loads(json.dumps(DATA["dictionary"])))
            gl.tree_texts(d, self.OURS, "1.0.0", True, self.files(self.THEIRS))
            self.assertEqual(gl.tree_texts(d, self.OURS, "1.0.0")["nodes"]["1"][0], "Kritische Überlastung")

    def test_the_folders_of_the_website(self):
        """poe2db.tw has moved its Spanish pages from /sp/ to /es/ and the Portuguese ones from /pt/ to /br/, but not the files of the tree."""
        for code, folder, tree in (("es", "es", "sp"), ("pt", "br", "pt"), ("ko", "kr", "kr")):
            asked = []
            gl._both({"code": code}, "Items", lambda url: asked.append(url) or "")
            with mock.patch.object(gamedata, "_read", lambda name, default: default):
                gl.tree_texts(gl.Dictionary({**json.loads(json.dumps(DATA["dictionary"])), "code": code}), self.OURS, "1.0.0", True, lambda url: asked.append(url) or "{")
            self.assertEqual({u.removeprefix(gl.DB_URL) for u in asked if "us" not in u}, {f"{folder}/Items", f"data/passive-skill-tree/1.0/data_{tree}.json"})

    def test_loading_once(self):
        old, gamedata.DIR = gamedata.DIR, Path(tempfile.mkdtemp())
        calls = []

        def source(url):
            calls.append(url)
            return json.dumps(self.ENGLISH if url.endswith("_us.json") else self.THEIRS)
        try:
            d = gl.Dictionary(json.loads(json.dumps(DATA["dictionary"])))
            self.assertEqual(gl.tree_texts(d, self.OURS, "1.0.0", False, source), {})
            self.assertEqual(gl.tree_texts(d, self.OURS, "1.0.0", True, source)["nodes"]["1"][0], "Kritische Überlastung")
            gl.tree_texts(d, self.OURS, "1.0.0", True, source)
            self.assertEqual(calls, [f"https://poe2db.tw/data/passive-skill-tree/1.0/data_{x}.json" for x in ("de", "us")])
            for behind, days, again in ((0, 2, False), (0, 8, True), (3, 0, False), (3, 2, True)):  # after a patch it looks every day
                with self.subTest(behind=behind, days=days):
                    calls.clear()
                    d.tree |= {"behind": behind, "loaded": (datetime.now() - timedelta(days=days, minutes=1)).strftime(gamedata.TIME_FORMAT)}
                    gl.tree_texts(d, self.OURS, "1.0.0", True, source)
                    self.assertEqual(bool(calls), again)
            self.assertEqual(gl.names_in("Nimm Critical Overload und Mana.", d), {"Critical Overload": "Kritische Überlastung"})
            self.assertEqual(gl.tree_texts(d, self.OURS, "1.1.0", False, source), {}, "texts of an older tree do not count")
            ours = {**self.OURS, "classes": [{"name": "Druid", "ascendancies": [{"name": "Shaman", "title": "Oracle"}]}]}  # stored with the working title of an ascendancy
            for _ in range(2):
                self.assertEqual(gl.tree_texts(d, ours, "1.0.0", False, source)["classes"], {"Druid": "Druide", "Shaman": "Orakel"})
        finally:
            shutil.rmtree(gamedata.DIR, ignore_errors=True)
            gamedata.DIR = old


class FirstAnswers(unittest.TestCase):
    """The page asks for several things at once. Each of them read the texts of the game on its own, which took two seconds and the memory of all of them."""
    def setUp(self):
        for p in (mock.patch.dict(gl._CACHE, clear=True), mock.patch.object(gamedata, "_read", lambda p, default: json.loads(json.dumps({"format": gl.FORMAT, "gem_reader": gl.GEM_READER, **DATA["dictionary"]})))):
            p.start()
            self.addCleanup(p.stop)

    def test_only_once(self):
        made, real = [], gl.Dictionary

        def slowly(d):
            made.append(1)
            time.sleep(.05)
            return real(d)
        with mock.patch.object(gl, "Dictionary", slowly), ThreadPoolExecutor(6) as pool:
            got = list(pool.map(lambda _: gl.stored("de"), range(6)))
        self.assertEqual((len(made), len({id(d) for d in got}), got[0] is gl._CACHE["de"]), (1, 1, True))

    def test_loaded_meanwhile(self):
        """What has just come from the internet is newer than the file that is being read."""
        real, new = gl.Dictionary, object()

        def slowly(d):
            gl._CACHE["de"] = new
            return real(d)
        with mock.patch.object(gl, "Dictionary", slowly):
            self.assertIs(gl.stored("de"), new)


class NewLists(unittest.TestCase):
    """The names and modifiers of a language are loaded again after a week."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.told = []
        for x in (mock.patch.object(gamedata, "DIR", Path(folder.name)), mock.patch.dict(gl._CACHE, clear=True), mock.patch.object(gl, "read_words", lambda script: DATA["dictionary"]["words"]),
                  mock.patch.object(gl, "read_names", lambda raw: [[f"Ding {z}", f"Thing {z}", "ITEM", ""] for z in raw.splitlines()]), mock.patch.object(gl, "read_links", lambda page: {f"C_{i}": f"C {i}" for i in range(30)}),
                  mock.patch.object(gl, "old_ones_stay", lambda code, e: self.told.append(str(e)))):
            x.start()
            self.addCleanup(x.stop)

    def source(self, names: int = 3000, local: int = 3000, english: int = 3000):
        lists = {"de/items": [str(i) for i in range(names)], "de/stats": [json.dumps({"ref": f"#% to Thing {i}", "matchers": [{"string": f"#% zu Ding {i}"}]}) for i in range(local)],
                 "en/stats": [json.dumps({"ref": f"#% to Thing {i}", "matchers": [{"string": f"#% to Thing {i}"}]}) for i in range(english)]}
        self.asked = 0

        def load(url: str) -> str:
            self.asked += 1
            return next(("\n".join('{"a": 1}' if k == "de/items" else z for z in x) for k, x in lists.items() if k in url), "")
        return load

    def later(self, **age) -> None:
        d = gl._CACHE["de"].data
        for k, hours in age.items():
            d[k] = (datetime.now() - timedelta(hours=hours)).strftime(gamedata.TIME_FORMAT)

    def test_an_empty_or_a_short_list_is_a_failed_download(self):
        """The list of modifiers from GitHub was empty in English. The app made its pairs of the other language alone, saved them and said nothing."""
        for size in ({"names": 0}, {"local": 0}, {"english": 0}, {"english": 1000}, {"english": 2100}, {"local": 2100, "english": 2100}, {"names": 2100}):
            with self.subTest(size):
                first = gl.load("de", source=self.source())
                self.assertEqual((len(first.data["names"]), len(first.data["stats"])), (3000, 3000))
                self.told.clear()
                self.later(loaded=8 * 24)
                self.assertIs(gl.load("de", source=self.source(**size)), first)
                self.assertEqual((len(self.told), "incomplete" in self.told[0]), (1, True))
                self.assertEqual(len(gamedata._read("language-de.json", {})["stats"]), 3000)
                gl.load("de", True, self.source(**size))
                self.assertEqual(self.asked, 0, "not with every item")
                self.later(failed=25)
                gl.load("de", True, self.source(**size))
                self.assertEqual((self.asked > 0, len(self.told)), (True, 1), "the player knows it already")
                self.later(failed=25)
                self.assertIsNot(gl.load("de", source=self.source(names=2900)), first)
                self.assertNotIn("failed", gl._CACHE["de"].data)
                gl._CACHE.clear()
                (gamedata.DIR / "language-de.json").unlink()

    def test_the_first_time_and_without_a_connection(self):
        with mock.patch.object(translation, "report") as log:
            self.assertRaisesRegex(RuntimeError, "an answer the app did not expect", gl.load, "de", False, self.source(english=0))
        self.assertIn("0 in English", log.call_args[0][0])
        first = gl.load("de", source=self.source())
        self.later(loaded=8 * 24)
        with mock.patch.object(gl, "build", side_effect=OSError("no connection")):
            self.assertIs(gl.load("de"), first)
        self.assertEqual((self.told, "failed" in first.data), ([], False), "the settings say that there is no connection")


class Places(unittest.TestCase):
    """Areas, quests and bosses. The same thing has the same address in every language."""

    def setUp(self):
        self.old, gamedata.DIR = gamedata.DIR, Path(tempfile.mkdtemp())
        self.d = gl.Dictionary(json.loads(json.dumps(DATA["dictionary"])))

    def tearDown(self):
        shutil.rmtree(gamedata.DIR, ignore_errors=True)
        gamedata.DIR = self.old

    def source(self, url):
        german, page = "/de/" in url, url.rsplit("/", 1)[1]
        if page == "Act_3":
            menu = '<a href="/x/Jungle_Ruins">Jungle Ruins</a>'  # in the menu English in every language
            return menu.replace("/x/", "/de/" if german else "/us/") + ('<a href="/de/Jungle_Ruins">Dschungelruinen</a>' if german else "")
        if page == gl.REWARD_PAGE:
            return 'class="newItemPopup">' + ("Gewährt zwei Waffenset-Fertigkeitspunkte." if german else "Grants two Weapon Set Passive Skill Points")
        if page == "The_King_in_the_Mists":
            return "<title>Der König in den Nebeln - PoE2DB, Path of Exile Wiki de</title>"
        if page in gl.PLACE_PAGES:
            return ""
        raise urllib.error.HTTPError(url, 404, "", {}, None)

    def test_names_and_rewards(self):
        gl.load_places(self.d, ["The King in the Mists", "Una's Hut", "Jungle Ruins"], self.source, 0)
        self.assertEqual(self.d.data["places"], {"Jungle Ruins": "Dschungelruinen", "The King in the Mists": "Der König in den Nebeln"})
        self.assertEqual(self.d.shown("The Jungle Ruins"), "Dschungelruinen")
        self.assertEqual(self.d.shown("Una's Hut"), "Una's Hut")
        self.assertEqual(self.d.reward("Grants Two Weapon Set Passive Skill Points"), "Gewährt zwei Waffenset-Fertigkeitspunkte")
        self.assertEqual(self.d.reward("Two Weapon Set Passive Skill Points, Delirium Drop"), "Gewährt zwei Waffenset-Fertigkeitspunkte, Delirium Drop")
        with self.subTest("Thai, Korean, Japanese and Chinese write a number where English has a word"):
            d = gl.Dictionary({**json.loads(json.dumps(DATA["dictionary"])), "lines": [["2武器セットパッシブスキルポイントを付与", "Grants two Weapon Set Passive Skill Points"]]})
            self.assertEqual(d.reward("Grants Two Weapon Set Passive Skill Points"), "2武器セットパッシブスキルポイントを付与")
            self.assertEqual((d.line("2武器セットパッシブスキルポイントを付与"), d.line("3武器セットパッシブスキルポイントを付与")), (["Grants two Weapon Set Passive Skill Points"], []))
        gl.load_places(self.d, ["Una's Hut", "The King in the Mists"], lambda url: self.fail("asked again"), 0)

    def test_items_and_skills_that_are_missing_in_the_list(self):
        """“Lesser Charging Rune” and “Parry” stayed English in every language, because one of the two sources does not have them."""
        link = lambda cl, address, name: f'<a class="{cl}" data-hover="https://cdn/x?a" href="{address}"><img src="https://cdn/x.webp" alt="X"/>{name}</a>'  # noqa: E731
        unique = lambda address, name, base: f'<a class="UniqueItems UniqueItem" href="{address}"><img src="x"/></a><a class="UniqueItem" data-hover="x" href="/us/{address}"><span class="uniqueName">{name}</span> <span class="uniqueTypeLine">{base}</span></a>'  # noqa: E731
        pages = {"us/Augment": link("whiteitem SoulCore", "Lesser_Charging_Rune", "Lesser Charging Rune") + link("whiteitem SoulCore", "Only_English", "Only English"),
                 "de/Augment": link("whiteitem SoulCore", "/de/Lesser_Charging_Rune", "Kleine Laderune") + '<a href="Only_English">Nur im Menü</a>',
                 "us/Stackable_Currency": link("item_currency", "Starlit_Ore", "Starlit Ore") + link("item_currency", "Exalted_Orb", "Exalted Orb"),
                 "de/Stackable_Currency": link("item_currency", "Starlit_Ore", "Sternenlichterz") + link("item_currency", "Exalted_Orb", "Anderer Name"),
                 "us/Skill_Gems": link("gemitem", "Parry", "Parry") + link("gemitem", "Test", "[DNT] Test"), "de/Skill_Gems": link("gemitem", "Parry", "Parieren") + link("gemitem", "Test", "[DNT] Probe"),
                 "us/Unique_item": unique("Reverie", "Reverie", "Stellar Amulet") + unique("Astramentis", "Astramentis", "Stellar Amulet"),
                 "de/Unique_item": unique("Reverie", "Träumerei", "Sternamulett") + unique("Astramentis", "Reverie", "Sternamulett")}
        asked, known = [], self.d.shown("Exalted Orb")
        self.d.data["names"].append(["Astramentis", "Astramentis", "UNIQUE", "Stellar Amulet"])
        self.d.know_names()

        def source(url):
            asked.append(url)
            if "Vault_Keys" in url:
                raise OSError("no connection")
            return pages[url.split("poe2db.tw/")[1]]
        self.assertEqual(self.d.shown("Lesser Charging Rune"), "Lesser Charging Rune")
        gl.load_items(self.d, source, 0)
        self.assertEqual([self.d.shown(x) for x in ("Lesser Charging Rune", "Starlit Ore", "Parry", "Exalted Orb", "Only English")],
                         ["Kleine Laderune", "Sternenlichterz", "Parieren", known, "Only English"], "what the list says counts")
        self.assertEqual((self.d.possible("Kleine Laderune"), self.d.possible("Parieren", ("GEM",))), (["Lesser Charging Rune"], ["Parry"]))
        self.assertEqual((self.d.possible("Anderer Name"), self.d.base_in("Schöner Anderer Name")), (["Exalted Orb"], "Anderer Name"), "nobody knows which name the game shows, so both are understood")
        self.assertEqual((self.d.shown("Reverie"), self.d.possible("Reverie", ("UNIQUE",))), ("Träumerei", ["Reverie"]), "a second name never takes the place of a right one")
        self.assertIn(["Kleine Laderune", "Lesser Charging Rune", "ITEM", "SoulCore"], self.d.data["more_names"])
        asked.clear()
        gl.load_items(self.d, source, 0)
        self.assertEqual({x.rsplit("/", 1)[1] for x in asked}, {"Vault_Keys"}, "only what is missing is asked for again")
        self.assertEqual(gl.Dictionary(json.loads(json.dumps(self.d.data))).shown("Parry"), "Parieren", "also after the next start")

    def test_names_that_are_only_a_mark_on_the_map(self):
        """Some quests have no link of their own. The page of the act shows them next to the picture of the mark, in every language."""
        mark = lambda picture, name: f'<span style="top"><img src="https://cdn/InGame/WorldMap/{picture}.webp" height="24"/> <span class="UniqueItem">{name}</span></span>'  # noqa: E731
        area = lambda address, *marks: f'<tr><td><a class="WorldAreas" data-hover="?s=x" href="{address}">{address}</a></td><td>{"".join(mark(*m) for m in marks)}</td></tr>'  # noqa: E731
        pages = {"/us/Act_1": area("Ogham_Farmlands", ("Boss", "The Crowbell"), ("Lute", "Una's Hut"), ("Chest", "A Warning")) + area("The_Cisterns", ("Quest", "Medallion"), ("Quest", "Theater of Flesh")),
                 "/de/Act_1": area("Ogham_Farmlands", ("Boss", "Die Glockenkrähe"), ("Lute", "Unas Hütte"), ("Chest", "Eine Warnung")) + area("The_Cisterns", ("Quest", "Theater des Fleisches"))}
        source = lambda url: next((v for k, v in pages.items() if url.endswith(k)), None) or self.source(url)  # noqa: E731
        gl.load_places(self.d, ["Una's Hut", "Medallion", "Theater of Flesh"], source, 0)
        self.assertEqual((self.d.place("Una's Hut"), self.d.place("A Warning")), ("Unas Hütte", None), "only what somebody has asked for")
        self.assertEqual((self.d.place("Medallion"), self.d.place("Theater of Flesh")), (None, None), "another number of marks: nobody knows which is which")
        gl.load_places(self.d, ["Crowbell", "A Warning"], None, 0)  # another character with a guide of its own: nothing has to be loaded again
        self.assertEqual((self.d.place("The Crowbell"), self.d.place("A Warning")), ("Die Glockenkrähe", "Eine Warnung"))

    def test_an_altar_and_a_skill_with_the_same_name(self):
        """“Blood Sacrifice”: the altar in Aggorat has no page of its own. What is found under its name is a skill, and German has another word for it."""
        line = ["Gewährt Fertigkeit: Stufe # Blutzoll", "Grants Skill: Level # Blood Sacrifice"]
        mark = lambda name: f'<tr><td><a class="WorldAreas" href="Aggorat">Aggorat</a><span><img src="https://cdn/WorldMap/Mark.webp"/> {name}</span></td></tr>'  # noqa: E731
        source = lambda url: mark("Blutopfer") if url.endswith("/de/Act_3") else mark("Blood Sacrifice") if url.endswith("/us/Act_3") else "<title>Blutzoll - PoE2DB</title>" if url.endswith("Blood_Sacrifice") else self.source(url)  # noqa: E731
        d = gl.Dictionary({**json.loads(json.dumps(DATA["dictionary"])), "lines": [line]})
        gl.load_places(d, ["Blood Sacrifice"], source, 0)
        self.assertEqual(d.shown("Blood Sacrifice"), "Blutzoll", "a skill in the list of skills")
        with mock.patch.object(server, "dictionary", lambda: d):
            self.assertEqual(server.quest_in_game({"name": "Blood Sacrifice (Aggorat)", "area": "Aggorat"})["name"], "Blutopfer")

    def test_a_name_with_its_own_page_is_asked_again_with_every_new_dictionary(self):
        """It stayed for ever as it was found first, in Thai with the marks for the size of the letters."""
        self.d.data["places"] = {"The King in the Mists": "<size:37>{Der alte König}", "Una's Hut": "Unas Hütte"}  # from last week, when the lists were loaded again
        gl.load_places(self.d, ["King in the Mists", "Una's Hut"], lambda url: self.source(url.replace("/King", "/The_King")), 0)
        self.assertEqual((self.d.place("King in the Mists"), self.d.place("Una's Hut")), ("Der König in den Nebeln", "Unas Hütte"), "what is not found any more stays")

    def test_a_name_with_its_own_page_is_asked_again_after_the_connection_was_lost(self):
        """The lists were loaded, then the connection was gone: at the next start the name from last week counted as found."""
        self.d.data["places"] = {"The King in the Mists": "Der alte König", "Jungle Ruins": "Alte Ruinen"}

        def cut_off(url):
            if url.endswith("/The_King_in_the_Mists"):
                raise OSError("no connection")
            return self.source(url)
        for source, name in ((cut_off, "Der alte König"), (self.source, "Der König in den Nebeln"), (lambda url: self.fail("asked again"), "Der König in den Nebeln")):
            gl.load_places(self.d, ["The King in the Mists", "Jungle Ruins"], source, 0)
            self.assertEqual((self.d.place("The King in the Mists"), self.d.place("Jungle Ruins")), (name, "Dschungelruinen"))


class Recognising(unittest.TestCase):
    def test_marks_of_the_game(self):
        """The Thai texts of the game still have marks for the size of the letters."""
        self.assertEqual(gl.without_markup("<size:37>{ศรสายฟ้า}\nเลเวลของ สกิล<size:37>{บอลไฟ} ทุกสกิล +2"), "ศรสายฟ้า\nเลเวลของ สกิลบอลไฟ ทุกสกิล +2")
        for same in ("{ Prefix Modifier \"Hale\" (Tier: 1) — Life }", "<<set:MS>><<set:M>>", "+(10-20)% to Fire Resistance", "a < b {c}"):
            self.assertEqual(gl.without_markup(same), same)
        self.assertEqual(gl.read_names('{"name":"<size:37>{ศรสายฟ้า}","refName":"Lightning Arrow","namespace":"GEM"}\n')[0][:2], ["ศรสายฟ้า", "Lightning Arrow"])

    def test_language_of_an_item(self):
        self.assertEqual(gl.code_of("Item Class: Rings\nRarity: Rare"), "en")
        self.assertEqual(gl.code_of("Gegenstandsklasse: Ringe\r\nSeltenheit: Selten"), "de")
        self.assertEqual(gl.code_of("Classe d’objet : Bagues\nRareté: Rare"), "fr")
        self.assertEqual(gl.code_of("物品種類: 戒指"), "zh")
        self.assertIsNone(gl.code_of("just a text"))
        self.assertIsNone(gl.code_of(""))

    def test_unknown_language(self):
        self.assertTrue(gl.is_unknown_language("Eşya Sınıfı: Yüzükler\nNadirlik: Nadir\nAd\n--------\nx"))
        self.assertFalse(gl.is_unknown_language("Item Class: Rings\nRarity: Rare\nName\n--------\nx"))
        self.assertFalse(gl.is_unknown_language("a: b\nno item\n--------"))

    def test_settings_of_the_game(self):
        self.assertEqual(gl.code_of_config("[DISPLAY]\r\nwidth=1\r\n[LANGUAGE]\r\nshow=true\r\nlanguage=de\r\n"), "de")
        self.assertEqual(gl.code_of_config("[LANGUAGE]\nlanguage=pt-BR\n"), "pt")
        self.assertEqual(gl.code_of_config("[LANGUAGE]\nlanguage=en\n[X]\nlanguage=de"), "en")
        self.assertIsNone(gl.code_of_config("[LANGUAGE]\nlanguage=xx\n"))
        self.assertIsNone(gl.code_of_config(""))

    def test_messages_of_the_log(self):
        self.assertEqual(gl.log_message(": Briarwen (Druidin) ist jetzt Stufe 47", ["Briarwen"]), ("level", "Briarwen", 47))
        self.assertEqual(gl.log_message(": Briarwen（ドルイド）がレベル47になりました", ["Briarwen"]), ("level", "Briarwen", 47))
        self.assertEqual(gl.log_message(": Briarwen wurde getötet.", ["Briarwen"]), ("death", "Briarwen", 0))
        for other in (": Briarwen2 wurde getötet.", "Jemand: Briarwen wurde getötet.", ": Jemand (Hexe) ist jetzt Stufe 5", "@Von Briarwen: hallo", ": AFK"):
            self.assertIsNone(gl.log_message(other, ["Briarwen"]), other)


class Log(unittest.TestCase):
    def test_console_without_the_characters(self):
        import io
        old, sys.stdout = sys.stdout, io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
        try:
            translation.report("指輪", stamp=False)
            sys.stdout.flush()
            self.assertEqual(sys.stdout.buffer.getvalue().strip(), b"??")
        finally:
            sys.stdout = old


class Copying(unittest.TestCase):
    """A German item on its way into the loot."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        shutil.copytree(ROOT / "tests" / "demo" / "Briarwen", self.dir / "Briarwen")
        self.old = {n: getattr(server, n) for n in ("BASE", "C", "OFFLINE", "beep", "_LANGUAGE")}
        self.data, self.active = gamedata.DIR, dict(translation._active)
        server.BASE, server.C, server.OFFLINE, server.beep = self.dir, server.Paths(self.dir / "Briarwen"), True, lambda high=False: None
        server.C.drops.unlink(missing_ok=True)
        gamedata.DIR = self.dir / "game-data"
        gamedata._CACHE["key"] = "?"
        server._GAME.update(code="en", areas={})
        gl._CACHE["de"] = gl.Dictionary({**json.loads(json.dumps(DATA["dictionary"])), "loaded": "2999-01-01 00:00:00", "pages": ["Rings"]})

    def tearDown(self):
        gl._CACHE.clear()
        for n, v in self.old.items():
            setattr(server, n, v)
        translation._active.update(self.active)  # the app follows the language of the game
        gamedata.DIR = self.data
        gamedata._CACHE["key"] = "?"
        server._GAME.update(code=None, areas={})
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_the_history_with_the_names_of_the_game(self):
        """The Archive showed items, quests, areas and passives in English."""
        d = gl._CACHE["de"]
        d.data["places"] = {"Journey's End": "Ende der Reise", "Captain Hartlin": "Kapitän Hartlin", "Geonor, the Putrid Wolf": "Geonor, der Faulige Wolf", "The Venom Crypts": "Die Giftgrüfte"}
        d.passives.update({"Momentum": "Schwung", "Lucky Rabbit Foot": "Hasenpfote", "Entangle": "Verstrickung"})
        cases = {"Reached Act 3 (from the game log: The Venom Crypts)": "Akt 3 erreicht (laut Spiel-Log: Die Giftgrüfte)",
                 "Passive tree (from the game log) new: Lucky Rabbit Foot, Momentum; removed: Entangle": "Passivbaum (aus dem Spiel-Log) neu: Hasenpfote, Schwung; entfernt: Verstrickung",
                 "Quest reward ticked off (from the game log): Captain Hartlin (Journey's End)": "Quest-Belohnung abgehakt (aus dem Spiel-Log): Kapitän Hartlin (Ende der Reise)",
                 "Quest reward ticked off (from the game log): Geonor, the Putrid Wolf (Ogham Manor)": "Quest-Belohnung abgehakt (aus dem Spiel-Log): Geonor, der Faulige Wolf (Ogham Manor)",
                 "Superior Sapphire Ring kept (in the stash)": "Saphirring (hochwertig) aufbewahrt (liegt im Lager)", "Behemoth Post kept (in the stash)": "Behemoth Post aufbewahrt (liegt im Lager)",
                 "Saphirring aufbewahrt (liegt im Lager)": "Saphirring aufbewahrt (liegt im Lager)",  # an entry of an earlier version
                 "Sapphire Ring aufbewahrt (liegt im Lager)": "Saphirring aufbewahrt (liegt im Lager)",
                 "Skills recorded: Entangle, Spark": "Skills erfasst: Umschlingung, Spark",  # here it is the skill and not the passive
                 "Passive tree: own target “Momentum” created": "Passivbaum: eigenes Ziel „Momentum“ angelegt", "Build set up: Momentum.": "Build eingerichtet: Momentum."}  # names by the player
        own = "- 2026-12-17 20:00 My own line about the Sapphire Ring"
        server.set_language_of_game("de")
        translation.activate("de")
        server.write(server.C.history, "# Verlauf\n\n" + "\n".join([*(f"- 2026-12-17 20:18 (App) {x}" for x in cases), own]) + "\n")
        shown = server.history_shown().split("\n")
        self.assertEqual((shown[:2], shown[-2:]), (["# Verlauf", ""], [own, ""]))
        for line, (stored, expected) in zip(shown[2:], cases.items()):
            with self.subTest(stored):
                self.assertEqual(translation.ls(line.split(" (App) ")[1]), expected)

    def test_an_item_of_the_archive(self):
        """Stored in English, shown as in the game. What the dictionary does not know stays as it is."""
        text = ("===== 2026-12-17 20:18:00 · Archived =====\nItem Class: Rings\nRarity: Rare\nBlight Grip\nSapphire Ring\n--------\nRequires: Level 20, 30 Int\n--------\nItem Level: 40\n--------\n"
                "{ Prefix Modifier \"Hale\" (Tier: 4) — Life }\nSomething nobody knows\n--------\nHinweis: Rarity: Rare\n")
        self.assertEqual(gl._CACHE["de"].item(text), "===== 2026-12-17 20:18:00 · Archived =====\nGegenstandsklasse: Ringe\nSeltenheit: Selten\nBlight Grip\nSaphirring\n--------\nErfordert: Stufe 20, 30 Int\n--------\n"
                         "Gegenstandsstufe: 40\n--------\n{ Prefix Modifier \"Hale\" (Tier: 4) — Life }\nSomething nobody knows\n--------\nHinweis: Rarity: Rare\n")

    def test_the_message_about_a_reward(self):
        """Entering an area says what there is to get. “Delirium Drop” has no text in the game, so the app has its own."""
        char = {**server.read_char(), "act": 4, "quests": [{"id": "captain-hartlin", "act": 4, "name": "Captain Hartlin (Journey's End)", "area": "Journey's End", "done": False,
                                                            "reward": "Skill Gem(Lv 13), Delirium Drop"}]}
        with mock.patch.object(server, "read_char", lambda: char), mock.patch.dict(server.STATUS, {"note": None}):
            for code, text in (("en", "Captain Hartlin: Skill Gem(Lv 13), Delirium Drop"), ("de", "Captain Hartlin: Skill Gem(Lv 13), Delirium-Beute")):
                translation.activate(code)
                server.area_entered("Journey's End", True)
                self.assertEqual(server.STATUS["note"]["text"], text)

    def test_a_base_with_quality_keeps_its_name(self):
        """As the game writes it, also if its form cannot be told from the base."""
        d = gl._CACHE["de"]
        d.words["ITEM_EXCEPTIONAL"] = "^(?:Außergewöhnlicher|Außergewöhnliche|Außergewöhnliches|Außergewöhnliche|Außergewöhnliche|Außergewöhnliche) (.*)$"
        for name, english in (("Saphirring (hochwertig)", "Superior Sapphire Ring"), ("Außergewöhnlicher Saphirring", "Exceptional Sapphire Ring")):
            found = gl.read(f"Gegenstandsklasse: Ringe\nSeltenheit: Normal\n{name}\n--------\nGegenstandsstufe: 40", "de", source=None)
            self.assertEqual((found["name"], found["unknown"]), (english, []))
            self.assertEqual((d.shown(english), d.shown("Sapphire Ring")), (name, "Saphirring"))
        self.assertEqual(gamedata._read(gl._file("de"), {})["magic"]["Exceptional Sapphire Ring"], "Außergewöhnlicher Saphirring")

    def test_two_bases_with_one_name(self):
        """In Portuguese two amulets differ only in their implicit modifier, and the app always took the first one. A runeforged base can have the name of the plain one."""
        d = gl._CACHE["de"]
        implicit = "{ Impliziter Modifikator }\n"
        bases = {"Amulets": [["Twisted Amulet", 1, [], {}, ["-1 Prefix Modifier allowed"]], ["Distorted Amulet", 1, [], {}, ["-1 Suffix Modifier allowed"]]],
                 "Rings": [["Old Ring", 1, [], {}, ["+(5-10) to Strength"]], ["Aged Ring", 1, [], {}, ["+(5-10) to Strength"]]],
                 "Helmets": [["Holy Crown", 1, [], {"Armour": "50"}, []], ["Runemother's Crown", 1, [], {"Runic Ward": "80"}, []]]}
        names = [["Verzerrtes Amulett", "Distorted Amulet"], ["Verzerrtes Amulett", "Twisted Amulet"], ["Alter Ring", "Old Ring"], ["Alter Ring", "Aged Ring"],
                 ["Heilige Krone", "Holy Crown"], ["Heilige Krone", "Runeforged Holy Crown"], ["Krone", "Runemother's Crown"], ["Krone", "Runemastered Holy Crown"]]
        for local, english in names:
            d.names.setdefault(local.casefold(), []).append((english, "ITEM", ""))
        for x in (["# Präfix-Modifikator erlaubt", "# Prefix Modifier allowed"], ["# Suffix-Modifikator erlaubt", "# Suffix Modifier allowed"], ["+# zu Stärke", "+# to Strength"], ["+# zu maximalem Runenschutz", "+# to maximum Runic Ward"]):
            d.to_english._add(*x, None)
        d.labels["runenschutz"] = "Runic Ward"
        real, gamedata.data = gamedata.data, lambda: {"bases": bases, "pages": {}}
        try:
            for cl, name, more, expected, either in (
                    ("Amulette", "Verzerrtes Amulett", implicit + "-1 Präfix-Modifikator erlaubt", "Twisted Amulet", None), ("Amulette", "Verzerrtes Amulett", implicit + "-1 Suffix-Modifikator erlaubt", "Distorted Amulet", None),
                    ("Amulette", "Verzerrtes Amulett", "-1 Präfix-Modifikator erlaubt (implicit)", "Twisted Amulet", None), ("Amulette", "Verzerrtes Amulett", "Nicht identifiziert", "Distorted Amulet", ["Distorted Amulet", "Twisted Amulet"]),
                    ("Ringe", "Alter Ring", implicit + "+7 zu Stärke", "Old Ring", ["Old Ring", "Aged Ring"]),
                    ("Helme", "Heilige Krone", "Rüstung: 50", "Holy Crown", None), ("Helme", "Heilige Krone", "Rüstung: 50\nRunenschutz: 30", "Runeforged Holy Crown", None),
                    ("Helme", "Krone", "Runenschutz: 80", "Runemother's Crown", None), ("Helme", "Krone", "Rüstung: 50\nRunenschutz: 30", "Runemastered Holy Crown", None)):
                d.classes.update({"amulette": "Amulets", "ringe": "Rings", "helme": "Helmets"})
                found = gl.english(f"Gegenstandsklasse: {cl}\nSeltenheit: Normal\n{name}\n--------\n{more}\n--------\nGegenstandsstufe: 40", d)
                self.assertEqual((found["name"], found.get("either")), (expected, either), more)
            server.take_foreign("de", f"Gegenstandsklasse: Ringe\nSeltenheit: Normal\nAlter Ring\n--------\nGegenstandsstufe: 40\n--------\n{implicit}+7 zu Stärke")
            self.assertEqual(server.STATUS["note"]["text"], "One name in your game stands for: Old Ring, Aged Ring. The app cannot tell which one this is and took the first.")
        finally:
            gamedata.data = real

    def test_stored_in_english_shown_in_german(self):
        real, gamedata.areas = gamedata.areas, lambda load=False, source=None: {"G3_town": "Ziggurat Encampment"}
        try:
            server.take_foreign("de", DATA["items"][1][0])
            self.assertEqual(server.language_of_game(), "de")
            text = server.read_drops()[0]["text"]
            self.assertTrue(text.startswith("Item Class: Body Armours\nRarity: Rare\n"))
            self.assertIn("Anchorite Garb", text)
            shown = gl.texts_for({"drops": server.drops_with_comparison()}, server.dictionary())
            self.assertEqual((shown["Anchorite Garb"], shown["Requires"]), ("Anachoret-Gewandung", "Erfordert"))
            self.assertEqual(server.area_in_english("Campamento", "G3_town"), "Ziggurat Encampment")
            self.assertEqual(server._GAME["areas"], {}, "an older line can be in another language")
            server.area_in_english("Zikkurat-Lager", "G3_town", live=True)
            self.assertEqual(server.place_in_game("Ziggurat Encampment"), "Zikkurat-Lager")
            self.assertEqual((server.place_in_english("zikkurat-lager"), server.place_in_english("Elsewhere")), ("Ziggurat Encampment", "Elsewhere"))
            q = server.quest_in_game({"name": "Somebody (Ziggurat Encampment)", "area": "Ziggurat Encampment", "reward": "+12 Intelligence"})
            self.assertEqual((q["name"], q["area"], q["reward"]), ("Somebody", "Zikkurat-Lager", "+12 zu Intelligenz"))
        finally:
            gamedata.areas = real

    def test_another_character_while_the_language_is_loading(self):
        """The item went to the character that was active when the texts were there."""
        first, german = server.C, DATA["items"][1][0]
        base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, base, True)
        for mode, where in ((None, "drops"), ("vendor_mode", "drops"), ("keep_mode", "kept")):
            with self.subTest(mode):
                server.C = one = server.Paths(base / f"One {mode}")
                two = server.Paths(base / f"Two {mode}")
                for p in (one, two):
                    p.dir.mkdir()
                    server.write_json(p.character, {"name": p.dir.name, "level": 1, "act": 1})
                with mock.patch.dict(server.STATUS, {k: k == mode for k in server.MODES}):
                    copied = server.copied_now()
                with mock.patch.dict(server.STATUS, {"gear_mode": True}):  # what the other character does now
                    server.C = two
                    server.take_foreign("de", german, copied)
                    self.assertIn(one.dir.name, server.STATUS["note"]["text"])
                self.assertEqual(sorted(f.name for f in two.dir.iterdir()), ["character.json"])
                server.C = one
                items = server.read_kept() if where == "kept" else server.read_drops()
                self.assertEqual([("Anchorite Garb" in x["text"], bool(x["vendor"])) for x in items], [(True, mode == "vendor_mode")])
        shutil.rmtree(one.dir)
        server.C = two
        server.take_foreign("de", german, copied)
        self.assertFalse(one.dir.exists(), "its character is deleted")
        server.C = first

    def test_the_attribute_an_item_still_needs(self):
        """The Campaign tab said “65 Dex needed” in a German game, the Character tab “Ges”."""
        z = server.state()
        z["calculated"]["requirements"] = [{"slot": "boots", "attr": "dex", "needs": 65, "has": 50, "ok": False}]
        for code, word in (("de", "Ges"), ("en", "Dex")):
            server.set_language_of_game(code)
            with self.subTest(code), mock.patch.object(server, "state", lambda: z):
                self.assertEqual(server.steps()["steps"][0]["title"], f"Boots: 65 {word} needed, you have 50")

    def test_words_named_for_an_answer_arrive(self):
        """Other parts of the same answer, such as the skills, bring words of their own. They come on top."""
        server.set_language_of_game("de")
        sent = []
        answer = server.with_words({"slots": [], "skills": [{"name": "Entangle"}]}, "+12 to Intelligence")
        server.Handler._json(types.SimpleNamespace(_send=lambda code, body, *more: sent.append(json.loads(body))), answer)
        self.assertEqual(sent[0]["in_game"].get("+12 to Intelligence"), "+12 zu Intelligenz")
        self.assertIn("Requires", sent[0]["in_game"])

    def test_items_of_a_map(self):
        """The Endgame tab shows what you have copied in a map."""
        server.set_language_of_game("de")
        sent = []
        server.Handler._json(types.SimpleNamespace(_send=lambda code, body, *more: sent.append(json.loads(body))), {"checklist": [], "maps": {"current": None, "runs": [{"name": "Burial Bog", "items": ["Anchorite Garb"]}]}})
        self.assertEqual(sent[0]["in_game"].get("Anchorite Garb"), "Anachoret-Gewandung")

    def test_language_changed_in_the_game(self):
        """The game writes its settings file when the player changes the language. The app notices it without a copied item."""
        old, server.GAME_SETTINGS = server.GAME_SETTINGS, self.dir / "Config.ini"
        try:
            for n, code in enumerate(("de", "fr", "en"), 1):
                server.GAME_SETTINGS.write_text(f"[LANGUAGE]\nlanguage={code}\n", encoding="utf-8")
                os.utime(server.GAME_SETTINGS, (n, n))
                server.read_game_settings()
                self.assertEqual(server.language_of_game(), code)
            server.set_language_of_game("de")  # an item says something else: it counts until the file changes again
            server.read_game_settings()
            self.assertEqual(server.language_of_game(), "de")
        finally:
            server.GAME_SETTINGS = old

    def test_settings_of_the_game_in_onedrive(self):
        """Windows often keeps Documents in OneDrive. The build files and screenshots of the game were found there, its settings were not."""
        documents = self.dir / "OneDrive" / "Documents"
        program = (f"import sys, types; from unittest import mock; sys.path.insert(0, {str(ROOT / '_app')!r}); registry = sys.modules['winreg'] = types.ModuleType('winreg'); registry.HKEY_CURRENT_USER = 0; "
                   "registry.OpenKey = lambda *a: mock.MagicMock(); registry.QueryValueEx = lambda h, name: ({'Personal': sys.argv[1], 'ProxyEnable': 0}.get(name, 'elsewhere'), 1); "
                   "import server; print(server.GAME_SETTINGS); print(server.build_folder())")
        r = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", program, str(documents)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.stdout.splitlines(), [str(documents / "My Games" / "Path of Exile 2" / name) for name in ("poe2_production_Config.ini", "BuildPlanner")], r.stderr)

    def test_as_long_as_the_game_has_not_said_its_language(self):
        """Without the settings file of the game a German app wrote “Charm 1” until the first item was copied. Until then it uses its own language, if the game has it."""
        old, languages, known = server._LANGUAGE, server.language_list, dict(server._GAME)
        game = lambda **kw: (server.settings_file().unlink(missing_ok=True), server._GAME.update({"code": None, "known": False, **kw}), server.C.drops.unlink(missing_ok=True))  # noqa: E731
        charm = lambda: json.loads(server.language_for_page())["own"]["server"]["Charm 1"]  # noqa: E731
        try:
            game()
            server.set_language("de")
            self.assertEqual((charm(), server.language_key()), ("Phiole 1", "de+game"))
            self.assertEqual((server.language_of_game(), "game_language" in server.ai._read()), ("en", False), "only for what is shown")
            server.take_copied("Item Class: Rings\nRarity: Normal\nIron Ring\n--------\nItem Level: 5")
            self.assertEqual((charm(), server.language_key(), server.ai._read()["game_language"]), ("Charm 1", "de", "en"))
            server._GAME.update(code=None, known=False)
            self.assertEqual(server.language_key(), "de", "after a new start as well")
            game()
            server.set_language("de")
            server.C.drops.write_text("===== 2026-12-01 10:00:00 =====\nItem Class: Rings\n", encoding="utf-8")
            self.assertEqual(server.language_key(), "de", "somebody who has copied items with an earlier version plays in English")
            for choice, key in (("tr", "tr"), ("auto", "en")):  # the game is not in Turkish
                game()
                server.set_language(choice)
                self.assertEqual(server.language_key(), key)
        finally:
            server._LANGUAGE, server.language_list = old, languages
            server._GAME.clear()
            server._GAME.update(known)
            translation.activate(old or "en")

    def test_language_of_the_app(self):
        """Automatic: as in the game, English if the app does not have that language. A language you choose yourself counts more."""
        old, languages = server._LANGUAGE, server.language_list
        try:
            server.language_list = lambda: [{"code": "en", "name": "English"}, {"code": "de", "name": "Deutsch"}]  # so that there is always a game in a language the app does not have
            server.settings_file().unlink(missing_ok=True)
            server._LANGUAGE = None
            self.assertEqual((server.language_choice(), server.language()), ("auto", "en"))
            for game, app in (("de", "de"), ("es", "en"), ("de", "de"), ("en", "en")):
                server.set_language_of_game(game)
                self.assertEqual(server.language(), app, game)
            server.set_language("de")
            server.set_language_of_game("fr")
            self.assertEqual((server.language_choice(), server.language()), ("de", "de"))
            server.set_language("auto")
            self.assertEqual(server.language(), "en")
            server.set_language_of_game("de")
            page = json.loads(server.language_for_page())
            self.assertEqual((server.language(), page["choice"], page["key"]), ("de", "auto", "de+game"))
            self.assertEqual(page["own"]["texts"]["Movement Speed"], "Bewegungsgeschwindigkeit")
            server.set_language("de")
            server.set_language_of_game("en")  # a German app next to an English game uses the English words
            page = json.loads(server.language_for_page())
            self.assertEqual((page["key"], page["own"]["texts"]["Movement Speed"]), ("de", "Movement Speed"))
            self.assertEqual(server.words_for_ai("x"), "x")
            server.set_language_of_game("de")
            self.assertIn("# to Intelligence = # zu Intelligenz", server.words_for_ai("x"))
            self.assertIn("Exalted Orb = Erhabene Sphäre", server.words_for_ai("x", "- Exalted Orb (3x)"))
            with mock.patch.object(server.ai, "limit_chars", lambda: 900):
                self.assertNotIn("Exalted Orb = ", server.words_for_ai("x", "- Exalted Orb (3x)" + "." * 800))
            with self.assertRaises(RuntimeError):
                server.set_language("xx")
        finally:
            server._LANGUAGE, server.language_list = old, languages
            translation.activate(old or "en")

    def test_old_german_items_are_readable(self):
        self.assertEqual(poeitem.parse(DATA["items"][0][0])["class"], "Staves")
        gl._CACHE.clear()
        self.assertIsNone(poeitem.parse(DATA["items"][0][0]))  # without the dictionary it is no item, but nothing breaks


class GameLog(unittest.TestCase):
    def test_the_world_map_of_an_act(self):
        """The names of the areas “G1_WorldMap” to “G6_WorldMap” in the languages of the game"""
        names = {2: ("Act 2", "Akt 2", "Acte 2", "Acto 2", "Ato 2", "Акт 2", "บทที่ 2", "アクト2", "アクト 2", "2장", "액트 2", "第二章", "第 2 章"), 6: ("Act 6", "アクト6 ", "6장", "第六章")}
        for act, texts in names.items():
            for text in texts:
                self.assertEqual(gl.act_named(text), act, text)
        for area in ("Keth", "Mawdun-Steinbruch", "ExileCon 2023 Hideout", "The Trial of Chaos", "Act", "Actual 2", "第一次審判"):
            self.assertIsNone(gl.act_named(area), area)


if __name__ == "__main__":
    unittest.main()
