"""The general rules in knowledge.md: a profile from another language or an older version shows them in the language of the app, what the player wrote stays."""
import json
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import characters  # noqa: E402
import server  # noqa: E402

TEXTS = {p.name.split(".")[1]: p.read_text(encoding="utf-8") for p in characters.TEMPLATES.glob("knowledge.*.md")}
OLD = json.loads((characters.TEMPLATES / "knowledge-old.json").read_text(encoding="utf-8"))


class Knowledge(unittest.TestCase):
    def language(self, code: str) -> None:
        p = mock.patch.object(characters.translation, "code", lambda: code)
        p.start()
        self.addCleanup(p.stop)

    def test_the_templates_have_the_same_lines(self):
        """Otherwise a rule would turn into another one. Whoever changes a line adds the old ones to knowledge-old.json."""
        kinds = {c: [z[:2] if z[:2] in ("# ", "##", "- ") else bool(z) for z in t.splitlines()] for c, t in TEXTS.items()}
        self.assertEqual({c for c in kinds if kinds[c] != kinds["en"]}, set())
        where = {}
        for t in TEXTS.values():
            for i, z in enumerate(t.splitlines()):
                self.assertEqual(where.setdefault(z, i) if z else i, i, z)
        self.assertEqual(set(OLD.values()) - {""} - set(TEXTS["en"].splitlines()), set(), "“” is for a rule that the app does not need any more")
        self.assertEqual(set(OLD) & set(where), set())

    def test_every_language_into_every_other(self):
        for to in TEXTS:
            self.language(to)
            for t in TEXTS.values():
                self.assertEqual(characters.knowledge_shown(t), TEXTS[to])

    def test_older_rules_are_replaced(self):
        self.language("en")
        for old, now in OLD.items():
            self.assertEqual(characters.knowledge_shown(f"{old}\r\n- mine\n"), (f"{now}\n" if now else "") + "- mine\n")

    def test_whole_names(self):
        """“Exalted”, “Whetstone” and “Alchemy” were short forms that nobody can look up, so they stayed English in a game in another language."""
        names = ("Orb of Alchemy", "Exalted Orb", "Chaos Orb", "Divine Orb", "Orb of Annulment", "Fracturing Orb", "Vaal Orb", "Blacksmith's Whetstone", "Armourer's Scrap")
        for code, text in TEXTS.items():
            with self.subTest(code):
                self.assertEqual([n for n in names if n not in text], [])
                self.assertNotRegex(re.sub("|".join(names), "", text), "Alchemy|Exalted|Chaos(?! )|Divine|Annulment|Fracturing|Vaal|Whetstone|Scrap")
        d = types.SimpleNamespace(data={}, local_names={"Exalted Orb": 1}, plurals={}, passives={}, local_name=lambda n, kinds=(): {"Exalted Orb": "Erhabene Sphäre"}.get(n), place=lambda n: None)
        with mock.patch.object(server, "read_gear", return_value=({}, {})), mock.patch.object(server, "read_skills", return_value={"skills": [], "gems": []}), \
                mock.patch.object(server, "gem_groups", return_value=[]), mock.patch.object(server, "read_kept", return_value=[]), mock.patch.object(server, "read", return_value=""), \
                mock.patch.object(server, "C", mock.MagicMock()):
            self.assertEqual(server.names_of_game({"knowledge": TEXTS["de"], "patch_md": ""}, d), {"Exalted Orb": "Erhabene Sphäre"})

    def test_the_first_character(self):
        """The German file said that its rules come from “the profile so far”, also for the first one."""
        for code, text in TEXTS.items():
            self.assertNotRegex(text.splitlines()[2], "(?i)profil", code)
        self.language("de")
        self.assertEqual(characters.knowledge_shown("Allgemeine Regeln aus dem bisherigen Profil übernommen; den Build-Abschnitt schreibt die Einrichtung.\n"), "Allgemeine Regeln; den Build-Abschnitt schreibt die Einrichtung.\n")

    def test_the_app_knows_what_currency_does(self):
        """These rules are in crafts.py now, a second version in the profile could contradict them. The tips stay, and so does what the player has changed."""
        self.language("en")
        gone = [k for k, v in OLD.items() if not v]
        self.assertEqual(len(gone), len(TEXTS) * 8, "seven lines in every language, one of them in two versions")
        shown = characters.knowledge_shown("## Crafting rules 1.0\n" + "\n".join(gone) + "\n- **Regal**: my own rule\n")
        self.assertEqual(shown, "## Crafting rules 1.0\n- **Regal**: my own rule\n")
        self.assertIn("**trade currency**", TEXTS["en"])

    def test_the_ai_gets_the_rules_in_english(self):
        self.language("de")
        with tempfile.TemporaryDirectory() as d, mock.patch.object(server, "C", server.Paths(Path(d))):
            server.C.knowledge.write_text(TEXTS["fr"] + "- Mag keine Bögen.\n", encoding="utf-8")
            self.assertEqual(server.knowledge_for_ai(), TEXTS["en"] + "- Mag keine Bögen.\n")
            self.assertEqual(characters.knowledge_shown(server.read(server.C.knowledge)), TEXTS["de"] + "- Mag keine Bögen.\n")
            self.assertEqual(server.C.knowledge.read_text(encoding="utf-8"), TEXTS["fr"] + "- Mag keine Bögen.\n", "the file stays")

    def test_own_lines_stay(self):
        self.language("en")
        lines = TEXTS["de"].splitlines()
        lines[8] += " Selbst geprüft."
        lines[5:6] = ["## Build: Dornen", "- **Leben** zuerst"]
        lines.append("- Mag keine Bögen.")
        shown = characters.knowledge_shown("\n".join(lines)).splitlines()
        self.assertEqual({z for z in shown if z not in TEXTS["en"].splitlines()}, {lines[9], "## Build: Dornen", "- **Leben** zuerst", "- Mag keine Bögen."})
        self.assertEqual(len(shown), len(lines))

    def test_a_new_character_from_a_profile_in_another_language(self):
        self.language("en")
        with tempfile.TemporaryDirectory() as d:
            before = characters.create(Path(d), "Alt", None)
            now = {v: k for k, v in OLD.items() if "Gürtel-Slots" in k}
            text = TEXTS["de"].replace("## Build (noch nicht eingerichtet)", "## Build: Dornen")
            for new, old in now.items():
                text = text.replace(TEXTS["de"].splitlines()[TEXTS["en"].splitlines().index(new)], old)
            self.assertIn("(maximal 6 Charm-Slots)", text)
            (before / "knowledge.md").write_text(text + "- Mag keine Bögen.\n", encoding="utf-8")
            new = characters.create(Path(d), "Neu", before)
            self.assertEqual((new / "knowledge.md").read_text(encoding="utf-8"), TEXTS["en"].rstrip("\n") + "\n- Mag keine Bögen.\n")
            self.assertIn("Dornen", (before / "knowledge.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
