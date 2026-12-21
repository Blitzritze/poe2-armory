"""Which weapon a skill needs: read from its page, compared with the worn ones, and told to the AI. The pages are made up."""
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import gamedata  # noqa: E402
import server  # noqa: E402


def page(*needs: str) -> str:
    return ('<div class="requirements">Requires: something of the menu</div><div class="newItemPopup GemPopup">Name' + "".join(f'<div class="requirements">Requires: <span>{x}</span></div>' for x in needs) +
            '<div class="secDescrText">Fires.</div></div><div class="requirements">Requires: Spears</div>')


LEVEL = 'Level (1<span class="ndash">—</span>90)</span>, <span>(4<span>—</span>157) Dex'
PAGES = {"Lightning_Arrow": page(LEVEL, ' <a href="Bows">Bows</a>'), "Leap_Slam": page(LEVEL, "<a>One Hand Maces</a> , <a>Two Hand Maces</a>"), "Contagion": page(LEVEL),
         "Ancestral_Cry": page(LEVEL, "Any Melee Martial Weapon or Unarmed"), "Entangle": page(LEVEL)}


def source(name: str) -> str:
    if name not in PAGES:
        raise urllib.error.HTTPError(name, 404, "Not Found", {}, None)
    return PAGES[name]


class Weapons(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        shutil.copytree(ROOT / "tests" / "demo" / "Briarwen", self.dir / "A")
        self.addCleanup(setattr, server, "C", server.C)
        server.C = server.Paths(self.dir / "A")
        for p in (mock.patch.object(gamedata, "DIR", self.dir / "data"), mock.patch.object(gamedata, "fetch", source), mock.patch.object(server, "dictionary", lambda: None), mock.patch.object(server, "OFFLINE", False),
                  mock.patch.dict(server.STATUS, {"_supports_tried": {}})):
            p.start()
            self.addCleanup(p.stop)
        gems = {"SkillGemLightningArrow": "Lightning Arrow", "SkillGemContagion": "Contagion", "SkillGemIceShot": "Ice Shot", "SkillGemIce": "Ice", "SupportGemRapid": "Rapid Casting I", "SkillGemEntangle": "Entangle"}
        gamedata._write("names.json", {"format": gamedata.NAMES_FORMAT, "time": datetime.now().strftime(gamedata.TIME_FORMAT), "gems": gems, "bases": [], "values": {}})

    def test_reading(self):
        self.assertEqual({k: gamedata.read_weapon(v) for k, v in PAGES.items()},
                         {"Lightning_Arrow": "Bows", "Leap_Slam": "One Hand Maces, Two Hand Maces", "Contagion": "", "Ancestral_Cry": "Any Melee Martial Weapon or Unarmed", "Entangle": ""})
        for text in ("", "<html>something else</html>", page()):
            self.assertIsNone(gamedata.read_weapon(text), "it does not say, so nothing is claimed")

    def test_loading(self):
        """Entries of an older version have no weapon and are loaded again. A page that has changed does not delete what is known."""
        now = datetime.now().strftime(gamedata.TIME_FORMAT)
        gamedata._write("supports.json", {"Contagion": {"time": now, "tiers": [[1, ["Unleash"]]]}})
        self.assertEqual(gamedata.supports_missing(["Contagion"]), ["Contagion"])
        gamedata.load_supports(["Contagion", "Lightning Arrow", "Nowhere"], pause=0)
        self.assertEqual({n: (e["weapon"], e["tiers"]) for n, e in gamedata.supports().items()}, {"Contagion": ("", [[1, ["Unleash"]]]), "Lightning Arrow": ("Bows", []), "Nowhere": (None, [])})
        self.assertEqual(gamedata.supports_missing(["Contagion", "Lightning Arrow", "Nowhere"]), [])
        gamedata._write("supports.json", {"Lightning Arrow": {"time": "2020-01-01 00:00:00", "tiers": [], "weapon": "Bows"}})
        gamedata.load_supports(["Lightning Arrow"], lambda name: "<html></html>", pause=0)
        self.assertEqual(gamedata.supports()["Lightning Arrow"]["weapon"], "Bows")

    def test_compared_with_the_worn_weapons(self):
        gamedata.load_supports(["Lightning Arrow", "Leap Slam", "Contagion", "Ancestral Cry", "Nowhere"], pause=0)
        need = lambda skill, **worn: server.weapon_needed(skill, {k: {"class": v} for k, v in worn.items()})  # noqa: E731
        self.assertEqual(need("Lightning Arrow", weapon="Staves"), "needs a weapon: Bows (NOT worn)")
        self.assertEqual(need("Lightning Arrow", weapon="Staves", weapon2="Bows"), "needs a weapon: Bows (worn in weapon set 2)")
        self.assertEqual(need("Leap Slam", weapon="Two Hand Maces", offhand2="One Hand Maces"), "needs a weapon: One Hand Maces, Two Hand Maces (worn in weapon set 1 and 2)")
        self.assertEqual(need("Contagion", weapon="Staves"), "needs no particular weapon")
        self.assertEqual(need("Ancestral Cry", weapon="Staves"), "needs a weapon: Any Melee Martial Weapon or Unarmed", "this is for the AI to decide")
        self.assertEqual((need("Nowhere", weapon="Staves"), need("Never Loaded")), ("", ""))

    def test_names_in_a_question(self):
        find = gamedata.skills_named
        self.assertEqual(find("Is lightning arrow better than Contagion? And Rapid Casting I?"), ["Lightning Arrow", "Contagion"])
        self.assertEqual((find("Ice Shot"), find("Icecold or Contagions"), find("Nothing here")), (["Ice Shot"], [], []))
        self.assertEqual(find("Taugt der Blitzpfeil etwas?", lambda n: "Blitzpfeil" if n == "Lightning Arrow" else n), ["Lightning Arrow"])

    def test_what_the_ai_gets(self):
        sent = []
        with mock.patch.object(server, "ask_ai", lambda prompt, *a, **k: sent.append(prompt) or {"answer": "ok"}), mock.patch.object(server, "ai_history", lambda *a: None):
            gamedata.load_supports(server.own_skills(), pause=0)
            server.ai_question("Can I use Lightning Arrow or Entangle?")
            server.ai_question("What next?")
        self.assertIn("(from the game data)\n- Lightning Arrow: needs a weapon: Bows (NOT worn)\n", sent[0])
        self.assertNotIn("- Entangle: needs", sent[0], "a recorded skill has it in its own section")
        self.assertIn("## Entangle", sent[0])
        self.assertIn("\nNeeds no particular weapon\n", sent[0])
        self.assertNotIn("Skills in the question", sent[1])

    def test_the_language_of_the_app_counts_too(self):
        """The game is in English, the app and the question are not."""
        words = mock.Mock(local_name=lambda name, kinds: {"Lightning Arrow": "Blitzpfeil"}.get(name))
        with mock.patch.object(server, "language", lambda: "de"), mock.patch.object(server.game_language, "stored", {"de": words}.get):
            self.assertIn("- Lightning Arrow: needs a weapon: Bows", server.skills_in_question("Taugt Blitzpfeil?", server.state()))

    def test_without_a_connection(self):
        with mock.patch.object(gamedata, "fetch", side_effect=OSError("offline")), mock.patch.object(server.translation, "report", lambda *a, **k: None):
            self.assertEqual(server.skills_in_question("Lightning Arrow?", server.state()), "")

    def test_a_question_does_not_wait_for_a_slow_page(self):
        go_on, asked = threading.Event(), []
        slow = lambda name: asked.append(name) or go_on.wait(20) and PAGES[name]  # noqa: E731
        with mock.patch.object(gamedata, "fetch", slow), mock.patch.object(server, "QUESTION_WAIT_S", .1):
            start = time.monotonic()
            self.assertEqual([server.skills_in_question("Lightning Arrow?", server.state()) for _ in range(2)], ["", ""])
            self.assertLess(time.monotonic() - start, 5)
            loading = [t for t in threading.enumerate() if t.name.endswith("(run)")]
            go_on.set()
            for t in loading:
                t.join(10)
        self.assertEqual(asked, ["Lightning_Arrow"], "one attempt, not one for each question")
        self.assertIn("Bows", server.skills_in_question("Lightning Arrow?", server.state()), "it came later and is there for the next question")


if __name__ == "__main__":
    unittest.main()
