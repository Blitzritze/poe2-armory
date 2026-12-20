"""The message when the AI has answered. Run: python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_app"))
import server  # noqa: E402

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
