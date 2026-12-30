"""The setup without an AI: going on without one, entering the build by hand, and what the app knows about Claude Code."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import ai  # noqa: E402
import ai_accounts  # noqa: E402
import server  # noqa: E402

BY_HAND = {"action": "build_by_hand", "name": " Lightning  Arrow ", "weapons": ["Bows", "Frying Pans"], "focus": ["lightning", "nonsense", "crit"]}


class Setup(unittest.TestCase):
    def setUp(self):
        self.old = (server.BASE, server.C, ai.settings_file)
        self.base = Path(tempfile.mkdtemp())
        shutil.copytree(ROOT / "tests" / "demo" / "Briarwen", self.base / "A")
        server.BASE, server.C = self.base, server.Paths(self.base / "A")
        ai.settings_file = lambda: self.base / "armory-settings.json"
        self.missing = mock.patch.object(ai_accounts, "missing", lambda a, fresh=False: "Claude Code is not installed.")
        self.missing.start()

    def tearDown(self):
        self.missing.stop()
        server.BASE, server.C, ai.settings_file = self.old
        shutil.rmtree(self.base)

    def step(self, name):
        return next(s for s in server.setup_status()["steps"] if s["id"] == name)

    def without_build(self):
        c = json.loads(server.C.character.read_text(encoding="utf-8"))
        c.pop("build", None)
        c["relevant_weapons"] = []
        server.C.character.write_text(json.dumps(c), encoding="utf-8")
        server.C.knowledge.write_text("# Knowledge\n\n## Build (not set up yet)\n- nothing\n\n## Mechanics\n- stays\n", encoding="utf-8")

    def test_quests_come_before_the_character_panel(self):
        """The app takes their rewards off the values of the panel. Ticked off afterwards they would count twice."""
        order = [s["id"] for s in server.setup_status()["steps"]]
        self.assertLess(order.index("quests"), order.index("character_panel"))
        steps = re.search(r"const SETUP_STEPS = \[(.*?)\]", (ROOT / "_app/static/setup.js").read_text(encoding="utf-8"))[1]
        self.assertEqual([x for x in re.findall(r"'(\w+)'", steps) if x in order], order)

    def test_a_finished_character_without_the_data_of_the_tree(self):
        """They are loaded from the internet once. Without them the app did not know the class any more and opened the setup."""
        with mock.patch.object(server.tree, "DIR", self.base / "nothing"):
            self.assertFalse(server.setup_status()["open"])
            for text, parts in (("Druid / Oracle (Thorns)", ("Druid", "Oracle")), ("Witch (Blood Mage Comet)", ("Witch", "")), ("Druid", ("Druid", "")), ("", ("", "")), (None, ("", ""))):
                self.assertEqual(server.class_parts({"class": text}), parts)

    def test_a_step_that_was_left_out(self):
        """“Setup 8/9” stayed for ever. A step you leave out counts as finished for the button, the required one cannot be left out. In the setup it is still open."""
        self.without_build()
        server.write_json(server.C.skills, {"skills": []})
        server.setup_action({"action": "skip", "ids": ["ai"]})  # it is not installed here
        total = len(server.STEP_IDS)
        self.assertEqual({k: server.setup_short()[k] for k in ("done", "total")}, {"done": total - 2, "total": total})
        server.setup_action({"action": "skip", "ids": ["build", "gear", "nonsense"]})
        self.assertEqual((self.step("build")["done"], self.step("build")["skipped"], self.step("gear")["skipped"]), (False, True, False), "the gear is there, that is more than left out")
        self.assertEqual(server.setup_short()["done"], total - 1)
        server.setup_action({"action": "skip", "ids": ["skills"]})
        self.assertEqual(server.setup_short()["done"], total)
        server.write_json(server.C.character, {**server.read_char(), "name": ""})
        server.setup_action({"action": "skip", "ids": ["character"]})
        self.assertEqual((server.setup_short()["open"], server.setup_short()["done"]), (True, total - 1))

    def test_the_date_of_the_last_sync(self):
        """The page writes a date the way the language does, but only together with the time."""
        self.assertRegex(self.step("character_panel")["info"], r"^Synced \d\d\.\d\d\.\d{4} \d\d:\d\d at level \d+$")

    def test_an_empty_resistance_of_the_character_panel(self):
        """The page sends null for a field without a number. It counted as 0, and the app warned of 0% Lightning Resistance. It means that you do not know it:
        what the app had stays, and before the first time it is unknown."""
        values = {"level": 40, "str": 50, "dex": 40, "int": 120, "life": 900, "es": 0, "mana": 300, "spirit": 60}
        shown = lambda: (z := server.state()["calculated"], [z["resi"][e]["uncapped"] for e in ("fire", "cold", "lightning", "chaos")], [z[f"{k}_estimated"] for k in ("life", "es", "mana", "spirit")])[1:]  # noqa: E731
        server.sync_character({**values, "resi_uncapped": {"fire": 40, "cold": 30, "lightning": 20, "chaos": 10}})
        self.assertEqual(shown(), ([40, 30, 20, 10], [900, 0, 300, 60]))
        some = server.sync_character({**values, "life": 950, "mana": None, "spirit": None, "resi_uncapped": {"fire": 45, "cold": 30, "lightning": None, "chaos": None}})
        self.assertEqual(shown(), ([45, 30, 20, 10], [950, 0, 300, 60]))
        self.assertEqual(some["sync"]["resi_uncapped"], {"fire": 45, "cold": 30, "lightning": 20, "chaos": 10})
        c = server.read_char()
        server.write_json(server.C.character, {**{k: v for k, v in c.items() if k not in ("sync", "other_resi")}, "base_attributes": {}})
        first = server.sync_character({**values, "life": None, "resi_uncapped": {"fire": 45, "cold": 30, "lightning": None, "chaos": 10}})
        self.assertEqual((first["sync"]["life"], first["sync"]["resi_uncapped"]["lightning"], first["other_resi"]["lightning"]), (None, None, 0))
        self.assertIsNone(shown()[1][0], "never 0 Life")

    def test_only_the_character_is_required(self):
        """Quests, tree and maps work without gear, and the comparison works without a build."""
        self.without_build()
        known = mock.patch.object(server, "class_parts", lambda char: ("Druid", "Oracle"))  # the classes are in the passive tree, which is not there everywhere
        known.start()
        self.addCleanup(known.stop)
        self.assertEqual([s["id"] for s in server.setup_status()["steps"] if s["required"]], ["character"])
        self.assertFalse(server.setup_status()["open"])
        self.assertFalse(self.step("build")["done"])
        server.setup_action({"action": "confirm", "id": "build"})  # “Continue without a build”
        self.assertTrue(self.step("build")["done"])
        self.assertIsNone(server.setup_status()["build"])

    def test_the_ai_knows_that_there_is_no_build(self):
        text = lambda: server.context(server.state(), ("knowledge",))  # noqa: E731
        self.assertNotIn("No build is set up", text())
        self.without_build()
        self.assertIn("No build is set up", text())
        self.assertIn("say in half a sentence what you assume", text())
        server.setup_action(BY_HAND)
        self.assertNotIn("No build is set up", text())

    def test_going_on_without_an_ai(self):
        self.assertFalse(self.step("ai")["done"])
        self.assertFalse(self.step("ai")["required"])
        server.ai_action({"action": "decline"})
        self.assertTrue(self.step("ai")["done"])
        with mock.patch.object(ai_accounts, "missing", lambda a, fresh=False: None):  # installed later: the decision is history
            self.assertFalse(ai.declined())
            self.assertIn("Claude", self.step("ai")["info"])
            server.ai_action({"action": "use", "provider": "claude"})
        self.assertFalse(ai.declined())

    def test_without_an_ai_the_page_does_not_show_what_needs_one(self):
        ready, missing = (lambda a, fresh=False: None), (lambda a, fresh=False: "Not signed in to Claude.")
        why = lambda: " ".join(s["why"] for s in server.setup_status()["steps"] if s["id"] != "ai")  # noqa: E731
        with mock.patch.object(ai_accounts, "missing", missing):
            self.assertTrue(ai.off())
            self.assertNotRegex(why(), r"\bAI\b")
        with mock.patch.object(ai_accounts, "missing", ready):
            self.assertFalse(ai.off())
            self.assertIn("The AI only suggests crafts", why())
        with mock.patch.object(ai_accounts, "missing", missing):  # signed out: the buttons stay and say so
            self.assertFalse(ai.off())
            server.ai_action({"action": "decline"})
            self.assertTrue(ai.off())
        with mock.patch.object(ai_accounts, "missing", ready):
            self.assertFalse(ai.off())
        with mock.patch.object(ai_accounts, "missing", missing):
            self.assertFalse(ai.off())
        with mock.patch.object(ai, "KEY_FILE", server.C.dir / "keys.json"):  # never the real ones
            ai.save_settings(provider="openrouter", set_up=True)
            self.assertFalse(ai.off())
            server.ai_action({"action": "key", "provider": "openrouter", "key": ""})  # deleted on purpose
            self.assertTrue(ai.off())

    def test_build_by_hand(self):
        self.without_build()
        self.assertFalse(self.step("build")["done"])
        server.setup_action(BY_HAND)
        c = json.loads(server.C.character.read_text(encoding="utf-8"))
        self.assertEqual((c["build"]["name"], c["build"]["focus"], c["relevant_weapons"]), ("Lightning Arrow", ["crit", "lightning"], ["Bows"]))
        self.assertTrue(self.step("build")["done"])
        server.setup_action({**BY_HAND, "name": "Other", "weapons": ["Spears"]})
        text = server.C.knowledge.read_text(encoding="utf-8")
        self.assertEqual((text.count("## Build"), "Spears" in text, "Bows" in text, "- stays" in text), (1, True, False, True))

    def test_the_summary_of_an_ai_stays(self):
        before = "# Knowledge\n\n## Build: Plant Oracle\n- What the AI has read in the guide\n\n## Mechanics\n- stays\n"
        server.C.knowledge.write_text(before, encoding="utf-8")
        server.setup_action(BY_HAND)
        self.assertEqual(server.C.knowledge.read_text(encoding="utf-8"), before)
        self.assertFalse(server.setup_status()["build"]["by_hand"])

    def test_a_build_needs_a_name(self):
        with self.assertRaises(RuntimeError):
            server.setup_action({**BY_HAND, "name": "  "})


class ClaudeCode(unittest.TestCase):
    def ask(self, output, installed=True):
        with mock.patch.object(ai_accounts, "exe", lambda a: "claude" if installed else None), mock.patch.dict(ai_accounts._STATUS, clear=True), \
                mock.patch.object(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, output, "")):
            return ai_accounts.missing("claude")

    def test_sign_in(self):
        self.assertIsNone(self.ask('{"loggedIn": true, "email": "somebody"}'))
        self.assertEqual(self.ask('{"loggedIn": false}'), "Not signed in to Claude.")
        self.assertEqual(self.ask("", installed=False), "Claude Code is not installed.")

    def test_an_account_that_pays_per_request(self):
        """Somebody with an API key or a Console account was “signed in”, and the app said that there are no costs. The answers are the ones of Claude Code 2.1."""
        said = lambda **d: self.ask(json.dumps({"loggedIn": True, "apiProvider": "firstParty", "subscriptionType": None, **d}))  # noqa: E731
        for method in ("api_key", "api_key_helper"):
            self.assertEqual(said(authMethod=method), ai_accounts.CLAUDE_COSTS, method)
        for other in ("bedrock", "vertex", "foundry", "anthropicAws"):
            self.assertEqual(said(authMethod="third_party", apiProvider=other), ai_accounts.CLAUDE_COSTS, other)
        for fine in ({"authMethod": "claude.ai", "subscriptionType": "pro"}, {"authMethod": "claude.ai"}, {"authMethod": "oauth_token"}, {"authMethod": "something new", "subscriptionType": "max"}):
            self.assertIsNone(said(**fine), fine)
        with mock.patch.dict(ai_accounts.os.environ, {"CLAUDE_CODE_USE_BEDROCK": "1", "ANTHROPIC_BASE_URL": "http://x", "Path": "p"}, clear=True):
            self.assertEqual({k.upper() for k in ai_accounts.environment()}, {"PATH"}, "nothing sends the question somewhere else")

    def test_an_old_version_is_not_locked_out(self):
        for output in ("error: unknown command 'auth'", "", "[]"):
            self.assertIsNone(self.ask(output))


if __name__ == "__main__":
    unittest.main()
