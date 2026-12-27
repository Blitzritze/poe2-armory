"""The message when the AI has answered. Run: python -m unittest discover tests"""
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_app"))
import server  # noqa: E402
import translation  # noqa: E402

CHECK = """### Frosted Pearl Ring of the Newt
**Craft**
- The base your guide wants. **Step:** use 1 of your 2 Orbs of Alchemy.

### Goldcast Cuffs

**Craft**
- Use an Orb of Transmutation.

### *Dizzying Gargantuan Life Flask*
**Equip**
- 1235 Life instead of 788.

**Discard:** Withered Wand (only 5 Int), Siphoning Wand (nothing)
"""


class Answers(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(server, "dictionary", lambda: None)
        p.start()
        self.addCleanup(p.stop)

    def test_verdicts_come_first(self):
        self.assertEqual(server.answer_text(CHECK), "Equip: Dizzying Gargantuan Life Flask · Craft: Frosted Pearl Ring of the Newt, Goldcast Cuffs")

    def test_in_the_language_of_the_app(self):
        self.assertEqual(server.answer_text("### Ring\n**Anlegen**\n- gut"), "Equip: Ring")
        self.assertEqual(server.answer_text("### Ring\n**裝備：**\n- 生命 +72\n\n### Belt\n**Discard。**\n- 沒有生命"), "Equip: Ring · Discard: Belt")

    def test_a_section_above_the_first_item(self):
        """The heading of the section took the heading of the item for its verdict: the first item of every section was missing in the message on top of the game."""
        answer = "## 1. Kept items\n\n### Entropy Vise\n**Keep**\n- weak\n\n### Blight Grip\n**Discard**\n- weaker\n\n## 2. Gear\n### Rapture Coil\n**Buy**\n\n## 3. Passives\n- five points are missing\n"
        self.assertEqual(server.answer_text(answer), "Buy: Rapture Coil · Keep: Entropy Vise · Discard: Blight Grip")

    def test_every_verdict_is_translated(self):
        """“Discard: …” was in none of the language files. The overlay showed it in English next to the others."""
        self.addCleanup(translation.activate, translation.code())
        verdicts = (*translation.VERDICTS, *translation.VERDICTS_WAYSTONE)
        answer = "\n\n".join(f"### Item {n}\n**{v}**\n- why" for n, v in enumerate(verdicts))
        for code in ("en", "de", "es", "fr", "ja", "ko", "pt", "ru", "th", "tr", "zh"):
            translation.activate(code)
            with self.subTest(code):
                found = [re.split(r"\s?[:：]\s?", part) for part in server.answer_text(answer).split(" · ")]
                self.assertEqual(found, [[translation.word(v), f"Item {n}"] for n, v in enumerate(verdicts)])

    def test_the_history_is_taken_apart_once(self):
        """Twice for every item in the loot: with 60 items and a megabyte of answers this was three quarters of the time the list took."""
        history = "".join(f"## 2026-12-{day:02} 10:00:00 · Check: Storm Crown\n\n### Storm Crown\n**Keep**\n- better than Old Cap\n\n" for day in range(1, 21))
        real, seen = re.split, []
        with (mock.patch.object(server, "read", lambda p: history), mock.patch.object(server, "C", mock.Mock()),
              mock.patch.object(server.re, "split", lambda rx, text, *a, **k: seen.append(text == history) or real(rx, text, *a, **k))):
            for _ in range(5):
                self.assertEqual(server.last_advice("Storm Crown")[1], "Keep")
                server.replaced_advice("Storm Crown", "Old Cap")
        self.assertLessEqual(sum(seen), 1)

    def test_without_verdicts(self):
        self.assertEqual(server.answer_text("## Next\n1. **Do** this:\n- first `a`"), "Next Do this: first a")
        self.assertEqual(server.answer_text(""), "")
        self.assertLessEqual(len(server.answer_text("word " * 200)), 160)

    def test_every_answer_has_a_new_number(self):
        with mock.patch.dict(server.ANSWERED, {"id": 4}):
            r = {"answer": CHECK}
            self.assertIs(server.answered(r, card=True), r)
            self.assertEqual((server.ANSWERED["id"], server.ANSWERED["card"], server.ANSWERED["title"]), (5, True, "The AI has answered"))


if __name__ == "__main__":
    unittest.main()
