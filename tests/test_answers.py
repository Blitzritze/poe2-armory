"""The message when the AI has answered. Run: python -m unittest discover tests"""
import re
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_app"))
import ai  # noqa: E402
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


class FixedVerdicts(unittest.TestCase):
    """The app read the verdicts out of the text in eleven languages. Now an answer ends with one line for each item, which the app takes out."""
    BLOCK = "[VERDICTS]\n1: Equip\n2: Discard\n[/VERDICTS]"

    def test_ways_to_write_it(self):
        good, B = ["Equip", "Discard"], self.BLOCK
        for answer, text, found in (
                (f"### A\n**Equip**\n- x\n\n{B}", "### A\n**Equip**\n- x", good), (B, "", good), (f"text\n\n---\n```\n{B}\n```", "text", good), (f"text\n\n```text\n{B}\n```\n", "text", good),
                ("text\n\n**[VERDICTS]**\n1: **Equip**\n2: **Discard**\n**[/VERDICTS]**", "text", good), (f"text\n\n## {B}", "text", good), (f"text\n\n**Verdicts:**\n{B}", "text", good),
                ("text\n[VERDICTS]\n1: Equip\n2: Discard", "text", good), ("text\n[VERDICTS]\n1: Equip\n2: Discard\n\nGood luck!", "text\n\nGood luck!", good),
                ("text [VERDICTS] 1: Equip, 2: Discard [/VERDICTS]", "text", good), ("text\n[verdicts]\n1: EQUIP\n2: discard\n[/verdicts]", "text", good),
                ("text\n[VERDICTS]\n1 Equip\n\n2 – Discard\n[/VERDICTS]", "text", good), ("text\n[VERDICTS]\n| 1 | Equip |\n| 2 | Discard |\n[/VERDICTS]", "text", good),
                ("text\n[VERDICTS]\n2: Discard (Murky Loop)\n1: Equip (Storm Crown)\n[/VERDICTS]", "text", good), ("text\n[VERDICTS]\n1：装备：Equip\n1: Equip\n2: Discard\n[/VERDICTS]", "text", good),
                ("text\n[VERDICTS]\n1: Anlegen\n2: Weg\n[/VERDICTS]", "text", good), ("text\n\n1: Equip\n2: Discard", "text", good), ("text\n\n[URTEILE]\n1: Equip\n2: Discard\n", "text", good),
                (f"a\n[VERDICTS]\n1: Keep\n2: Keep\n[/VERDICTS]\nb\n{B}", "a\n\nb", good), (f"```\nx\n```\n\n{B}", "```\nx\n```", good), (f"- **good**\n{B}", "- **good**", good),
                # It does not fit: the text counts, but nobody sees the block
                ("text\n[VERDICTS]\n1: Equip\n[/VERDICTS]", "text", None), ("text\n[VERDICTS]\n1: Equip\n1: Discard\n[/VERDICTS]", "text", None), ("text\n[VERDICTS]\n1: Equip\n2: Maybe\n[/VERDICTS]", "text", None),
                ("text\n[VERDICTS]\n1: Equip\n2: Discard\n3: Keep\n[/VERDICTS]", "text", None), ("text\n[VERDICTS]\n1: <verdict of A>\n2: <verdict of B>\n[/VERDICTS]", "text", None),
                ("text\n[VERDICTS]\n[/VERDICTS]", "text", None), ("text\n[VERDICTS]\n1: Equip\n2: None\n[/VERDICTS]", "text", None),
                # No block at all
                ("text", "text", None), ("text\n\n1. Equip the crown\n2. Discard the rest", "text\n\n1. Equip the crown\n2. Discard the rest", None), ("1. Equip\n2. Keep\n3. Craft", "1. Equip\n2. Keep\n3. Craft", None)):
            with self.subTest(answer):
                self.assertEqual(ai.read_block(answer, 2), (text, found))
        self.assertEqual(ai.read_block("t\n[VERDICTS]\n1: None\n2: Keep\n[/VERDICTS]", 2, none=True), ("t", [None, "Keep"]))
        self.assertEqual(ai.read_block("t\n[VERDICTS]\n7: Run\n[/VERDICTS]", 1, first=7), ("t", ["Run"]))
        begin = time.process_time()
        for long in ("1: x " * 20000 + "\n" + "- 1\n" * 20000, "[VERDICTS]" + "\n1: x" * 20000 + "\nend", "[VERDICTS]\n" * 300):
            ai.read_block(long, 2)
        self.assertLess(time.process_time() - begin, 3)

    def test_the_question(self):
        block = ai.verdict_block(["Storm Crown", "Murky Loop"])
        self.assertTrue(block.endswith("[VERDICTS]\n1: <verdict of Storm Crown>\n2: <verdict of Murky Loop>\n[/VERDICTS]"))
        self.assertNotIn("Reroll", block)
        self.assertNotIn("None", block)
        self.assertIn("Run, Reroll", ai.verdict_block(["A"], waystones=True))
        self.assertIn("5: <verdict of A>", ai.verdict_block(["A"], 5, none=True))

    def test_the_block_counts(self):
        """If the text says something else, it gets the word of the block, only below the heading of this item."""
        names = ["Storm Crown", "Murky Loop"]
        text = "### Storm Crown\n**Keep**\n- good, unlike the **Discard** of today\n\n### Murky Loop\n**Discard:** no Life"
        self.assertEqual(ai.with_verdicts(text, names, ["Equip", "Discard"]), text.replace("**Keep**", "**Equip**"))
        self.assertEqual(ai.with_verdicts(text, names, ["Keep", "Craft"]), text.replace("**Discard:**", "**Craft:**"))
        for same in (["Keep", "Discard"], ["Keep", None]):
            self.assertEqual(ai.with_verdicts(text, names, same), text)
        line = "**Discard:** Storm Crown (weak), Murky Loop"
        self.assertEqual(ai.with_verdicts(line, names, ["Keep", "Discard"]), line, "the word belongs to both")

    def test_kept_with_the_answer(self):
        pairs = [["Storm --> Crown", "Equip"], ["Ring \"x\"", None], ["Topaz Ring", "Keep"], ["Topaz Ring", "Discard"], ["Same", "Keep"], ["Same", "Keep"]]
        text = "### Storm\n- x" + ai.stored_verdicts(pairs)
        self.assertEqual(text.count("-->"), 1)
        self.assertEqual(ai.without_stored(text + "\n\n"), ("### Storm\n- x\n\n", {"Storm --> Crown": "Equip", "Ring \"x\"": None, "Same": "Keep"}), "of two with one name nobody knows which it is")
        self.assertEqual(ai.stored_verdicts([]), "")
        for broken in ("<!-- verdicts: [[1 -->", "<!-- verdicts: 5 -->", '<!-- verdicts: [["A", "Steal"]] -->', '<!-- verdicts: [["A"]] -->'):
            self.assertEqual(ai.without_stored(f"a\n\n{broken}"), ("a", {}))



if __name__ == "__main__":
    unittest.main()
