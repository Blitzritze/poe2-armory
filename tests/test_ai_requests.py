"""What the app asks the AI: always English, the same question in every language of the app. No real AI is called."""
import base64
import contextlib
import io
import itertools
import json
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import ai  # noqa: E402
import characters  # noqa: E402
import server  # noqa: E402
import translation  # noqa: E402

GERMAN = re.compile(r"[äöüßÄÖÜ„]|\b(?:und|oder|nicht|kein|keine|mit|ist|für|Akt|Auftrag|Antworte|Vergleich|Ausrüstung|Leben|Feuer|Stufe|laut|Stand|Lager|Waffe|Weg|Aufheben|Anlegen)\b")
ANSWERS = {"is_character_panel": {"is_character_panel": True, "level": 41, "life": 905, "resi_uncapped": {"fire": 84}},
           "is_gem_list": {"is_gem_list": True, "act_in_picture": None, "skills": [{"skill": "Entangle", "supports": ["Heft"]}], "notes": "n"},
           "is_gear": {"is_gear": True, "act_in_picture": None, "slots": [{"slot": "Belt", "item": "Headhunter", "values": ["Life"]}], "notes": ""},
           "build_name": {"build_name": "Thorns", "section": "## Build: Thorns\n- Entangle", "relevant_weapons": ["Staves", "Nothing"], "focus": ["spells", "fire", "zauber"],
                          "keywords": ["Oracle"], "vendor_regex": None, "unsure": ["Belt?"]},
           '"points"': {"points": [{"text": "Cap Chaos Resistance", "why": "Maps hit hard.", "important": True}]},
           "search string": {"name": "Rings", "string": '"Rings"', "explanation": "Finds rings."}}


class Requests(unittest.TestCase):
    def setUp(self):
        self.old = (server.BASE, server.C, server._LANGUAGE, ai._claude, ai.settings_file, server.OFFLINE, dict(translation._active), server.PATCH_DIR)
        self.dir = Path(tempfile.mkdtemp())
        shutil.copytree(ROOT / "tests" / "demo" / "Briarwen", self.dir / "Briarwen")
        server.BASE, server.C, server.OFFLINE, server.PATCH_DIR = self.dir, server.Paths(self.dir / "Briarwen"), True, self.dir / "patchnotes"
        offline = mock.patch.object(server.tree, "OFFLINE", True)
        offline.start()
        self.addCleanup(offline.stop)
        self.requests = []

        def claude(prompt, system, image, timeout, folder, json_answer):
            self.requests.append((prompt, system))
            text = next((json.dumps(v) for k, v in ANSWERS.items() if json_answer and k in prompt), "# Patch status\n\n**Equip**: nothing")
            return {"answer": text, "costs": 0, "duration_ms": 1}
        ai._claude = claude
        items = json.loads((ROOT / "tests" / "items.json").read_text(encoding="utf-8"))
        for i, text in enumerate(items):
            server.STATUS["vendor_mode"] = i == 1
            server.new_drop(text + ("\nNote: ~b/o 2 exalted" if i == 2 else ""))
        server.STATUS["vendor_mode"] = False

    def tearDown(self):
        server.BASE, server.C, server._LANGUAGE, ai._claude, ai.settings_file, server.OFFLINE, active, server.PATCH_DIR = self.old
        translation._active.update(active)
        shutil.rmtree(self.dir)

    def ask(self, code, what, answers_english=False):
        translation.activate(code)
        translation.answers_english(answers_english)
        server._LANGUAGE = code
        self.requests.clear()
        what()
        return list(self.requests)

    def everything(self):
        picture = {"image": "data:image/png;base64," + base64.b64encode(b"x").decode()}
        instruction = lambda: ai.suitability_test(server.SYSTEM_CHECK, server.check_instruction(True, True, True), ROOT / "_app/static/ai-test.png", self.dir)  # noqa: E731
        return {"check": lambda: server.ai_check([]), "kept": server.ai_kept, "full check": server.ai_overall, "question": lambda: server.ai_question("Which ring?"),
                "skills": server.ai_skills, "search": lambda: server.ai_search("rings with life"), "endgame": server.ai_endgame, "panel": lambda: server.ai_screenshot(dict(picture)),
                "gems": lambda: server.read_guide_gems(3, dict(picture)), "gear": lambda: server.read_guide_gear(3, dict(picture)), "suitability test": instruction,
                "build": lambda: server.setup_build("A guide. " * 40, "Entangle druid with a staff", "")}

    def test_a_small_model_that_writes_in_capital_letters(self):
        """It is asked for each item alone. The card showed “Discard”, but below the answer the app said that there was no valid verdict."""
        name = server.poeitem.parse(server.read_drops()[0]["text"])["name"]
        for code, said in (("en", "DISCARD"), ("tr", "ÇÖPE AT"), ("de", "WEG")):
            with self.subTest(code), mock.patch.object(ai, "limit_chars", lambda: 40_000), mock.patch.object(ai, "ask", lambda *a, **k: {"answer": f"**{said}**\n- +72 Life", "duration_ms": 1}):
                translation.activate(code)
                answer = server.ai_check([])["answer"]
                self.assertNotIn(translation.word("No valid verdict for:"), answer)
                self.assertEqual((server.ai_verdict(name), server.ai_advice(name).split("\n")[1:]), ("Discard", [f"### {name}", f"**{said}**", "- +72 Life"]))

    def test_the_character_stays_while_a_question_is_prepared(self):
        """With Path of Building 2 this takes seconds. In this time you could change the character, and the answer was stored for the other one."""
        shutil.copytree(self.dir / "Briarwen", self.dir / "Other")
        characters.write_index(self.dir, {"active": "Briarwen", "profiles": [{"folder": n, "created": ""} for n in ("Briarwen", "Other")]})
        everything, context, prepared = self.everything(), server.context, []

        def slowly(*args, **kwargs):
            with self.assertRaisesRegex(RuntimeError, "working for the current character"):
                server.switch_profile("Other")
            prepared.append(1)
            return context(*args, **kwargs)
        with mock.patch.object(server, "context", slowly):
            for what in ("check", "kept", "full check", "question", "skills", "search", "endgame"):
                everything[what]()
        self.assertEqual(len(prepared), 7)
        server.switch_profile("Other")
        self.assertEqual((server.C.dir.name, server.STATUS["ai_active"]), ("Other", 0), "and afterwards it works")

    def answers(self, what, *answers):
        """The result of a question if the AI answers this. The question it got is in self.asked."""
        given, self.asked = iter(answers), []
        with mock.patch.object(ai, "ask", lambda prompt, *a, **k: self.asked.append(prompt) or {"answer": next(given), "duration_ms": 1}):
            return what()

    def test_the_verdicts_in_a_fixed_form(self):
        names = [server.poeitem.parse(d["text"])["name"] for d in server.read_drops()]
        block = lambda words: "\n\n[VERDICTS]\n" + "\n".join(f"{i}: {w}" for i, w in enumerate(words, 1)) + "\n[/VERDICTS]"  # noqa: E731
        words = [("Equip", "Discard", "Keep")[i % 3] for i in range(len(names))]
        prose = "これは装備しましょう。残りは要りません。"  # nobody can read a verdict in it
        r = self.answers(lambda: server.answered(server.ai_check([])), prose + block(words))
        self.assertEqual((r["answer"], len(set(names))), (prose, len(names)))
        self.assertTrue(self.asked[0].endswith("\n".join(f"{i}: <verdict of {n}>" for i, n in enumerate(names, 1)) + "\n[/VERDICTS]"))
        self.assertEqual([server.ai_verdict(n) for n in names], words)
        self.assertTrue(server.ai_advice(names[0]).endswith("**Equip**"), "only the verdict: the text says nothing that can be found")
        self.assertIn(f"Equip: {names[0]}", server.ANSWERED["text"])
        self.assertIn("<!-- verdicts: ", server.read(server.C.ai))

        # The text says something else: the block counts, and the page shows the same
        r = self.answers(lambda: server.ai_check([]), f"### {names[0]}\n**Keep**\n- for later\n\n**Discard:** all others" + block(["Craft", *["Discard"] * (len(names) - 1)]))
        self.assertTrue(r["answer"].startswith(f"### {names[0]}\n**Craft**\n- for later"))
        self.assertEqual((server.ai_verdict(names[0]), server.ai_verdict(names[1])), ("Craft", "Discard"))
        self.assertIn("- for later", server.ai_advice(names[0]))
        # In a line with others the word stays, but not for this one
        self.answers(lambda: server.ai_check([]), f"**Discard:** {', '.join(names)}" + block(["Keep", *["Discard"] * (len(names) - 1)]))
        self.assertEqual((server.ai_verdict(names[0]), server.ai_verdict(names[1])), ("Keep", "Discard"))
        self.assertTrue(server.ai_advice(names[0]).endswith(")\n**Keep**"), server.ai_advice(names[0]))
        self.answers(lambda: server.ai_check([]), f"**{names[0]}**\n**Discard** (weak)\n- no Life" + block(["Keep", *["Discard"] * (len(names) - 1)]))
        self.assertEqual(server.ai_advice(names[0]).partition("\n")[2], f"**{names[0]}**\n**Keep** (weak)\n- no Life")
        # It does not fit: the text is read as before, and nobody sees the block
        for wrong in (block(words[:-1]), block([*words, "Keep"]), "", block(["Maybe"] * len(names))):
            r = self.answers(lambda: server.ai_check([]), f"### {names[0]}\n**Craft**\n- x\n\n**Discard:** all others" + wrong)
            self.assertNotIn("VERDICTS", r["answer"])
            self.assertEqual((server.ai_verdict(names[0]), server.ai_verdict(names[1]), r["verdicts"]), ("Craft", "Discard", []))

    def test_the_fixed_form_in_the_other_questions(self):
        kept = [server.poeitem.parse(a["text"])["name"] for a in server.read_kept()]
        lines = "\n".join(f"{i}: Craft" for i in range(1, len(kept) + 1))
        for what in (server.ai_kept, server.ai_overall):
            r = self.answers(what, f"Nothing to see here.\n[VERDICTS]\n{lines}\n[/VERDICTS]")
            self.assertEqual((r["answer"], {server.ai_verdict(n) for n in kept}), ("Nothing to see here.", {"Craft"}))
        with mock.patch.object(server, "read_kept", lambda: []):
            self.answers(server.ai_overall, "Fine.")
        self.assertNotIn("[VERDICTS]", self.asked[0], "a full check without kept items asks for no verdicts")
        helmet = server.state()["equip"]["helmet"]["name"]
        r = self.answers(lambda: server.ai_question(f"Is {kept[0].lower()} better than my {helmet}?"), f"No, wear the {helmet}.\n\n[VERDICTS]\n1: Discard\n2: None\n[/VERDICTS]")
        self.assertTrue(self.asked[0].endswith(f"1: <verdict of {kept[0]}>\n2: <verdict of {helmet}>\n[/VERDICTS]"))
        self.assertIn("Write None", self.asked[0])
        self.assertEqual((r["answer"], server.ai_verdict(kept[0]), server.ai_verdict(helmet)), (f"No, wear the {helmet}.", "Discard", None))
        self.answers(lambda: server.ai_question("What next?"), "Level up.")
        self.assertNotIn("[VERDICTS]", self.asked[0])

    def test_the_fixed_form_of_a_small_model(self):
        """It is asked about each item alone. Its verdict only counts if it is possible for this item."""
        names = [server.poeitem.parse(d["text"])["name"] for d in server.read_drops()]
        with mock.patch.object(ai, "limit_chars", lambda: 40_000):
            r = self.answers(lambda: server.ai_check([]), *(f"It is weak.\n\n[VERDICTS]\n{i}: Discard\n[/VERDICTS]" for i in range(1, len(names))), f"Nice.\n[VERDICTS]\n{len(names)}: Run\n[/VERDICTS]")
        self.assertTrue(r["answer"].startswith(f"### {names[0]}\n**Discard**\nIt is weak.\n\n### "))
        self.assertTrue(r["answer"].endswith(f"### {names[-1]}\nNice.\n\n_No valid verdict for: {names[-1]}_"), r["answer"][-200:])
        self.assertEqual([server.ai_verdict(n) for n in names[:-1]], ["Discard"] * (len(names) - 1))

    def test_the_reason_to_keep_the_old_item_with_the_fixed_form(self):
        name, old = server.poeitem.parse(server.read_drops()[0]["text"])["name"], server.state()["equip"]["helmet"]["name"]
        n = len(server.read_drops())
        self.answers(lambda: server.ai_check([]), f"### {name}\n**Equip**\n- better\n\n**Keep:** {old} (cold resistance for Act 4)\n\n[VERDICTS]\n1: Equip\n" + "\n".join(f"{i}: Discard" for i in range(2, n + 1)) + "\n[/VERDICTS]")
        self.assertIn("cold resistance for Act 4", server.replaced_advice(name, old))

    def test_the_goals_go_along_with_every_question(self):
        """The guide says so. They were missing in the check of the kept items and of the skills, and for the search strings."""
        server.write_json(server.C.goals, {"goals": [{"id": "1", "text": "Reach 75% Chaos Resistance", "done": False}, {"id": "2", "text": "Get a new staff", "done": True}]})
        for what in ("check", "kept", "full check", "question", "skills", "search", "endgame"):
            question = self.ask("en", self.everything()[what])[0][0]
            self.assertEqual((question.count("# Open goals of the player\n- Reach 75% Chaos Resistance\n"), "Get a new staff" in question.partition("# Open goals")[2].partition("\n#")[0]), (1, False), what)

    def test_waystones_without_what_is_dangerous_for_this_build(self):
        """The wish was the same for every build. In another language the texts of these modifiers were often missing, so the AI had to leave them out."""
        E, seen = server.endgame, []
        stats = [["Spieler sind dem Tod geweiht,\nwenn sie töten", "Players are Marked for Death for # seconds\nafter killing"], ["Monster haben Rüstung", "Monsters are Armoured"],
                 ["Teilt „Marked for Death“ zu", "Allocates Marked for Death"], ["#% erhöhtes Leben", "#% increased Life"]]
        game = server.game_language.Dictionary({**json.loads((ROOT / "tests" / "german-items.json").read_text(encoding="utf-8"))["dictionary"], "code": "de", "stats": stats})
        for build, armoured in ((["spells", "fire"], False), (["physical", "attacks"], True), ([], True)):
            with mock.patch.object(server, "focus", lambda b=build: b), mock.patch.object(server, "dictionary", lambda: game), mock.patch.object(server, "language_of_game", lambda: "de"):
                (question, _), = self.ask("en", lambda: server.ai_search("", None, True))
            wish = question.partition("What the player wants: ")[2].partition("\n")[0]
            seen.append(wish)
            self.assertLess(len(wish), 400, "the app cuts longer ones")
            self.assertTrue(all(re.search(pattern, wish) for pattern in E.dangerous(build)), wish)
            self.assertEqual("Monsters are Armoured" in wish, armoured)
            self.assertEqual("- Monsters are Armoured = Monster haben Rüstung\n" in question, armoured)
            self.assertIn("- Players are Marked for Death for # seconds / after killing = Spieler sind dem Tod geweiht, / wenn sie töten", question)
            self.assertNotIn("Allocates", question)
        self.assertEqual(seen[1].count("Cursed with Elemental Weakness/Vulnerability/Despair"), 1)
        self.assertNotEqual(seen[0], seen[1])

    def test_the_town_tells_the_act(self):
        """The resistances on the panel already have the penalty of this act, and the app can still have an older one stored."""
        (question, _), = self.ask("en", self.everything()["panel"])
        page = (ROOT / "_app/static/app.js").read_text(encoding="utf-8")
        for town, act in server.campaign.TOWN_ACT.items():
            self.assertIn(f"{town} = {act}", question)
            self.assertRegex(page, rf"const PLACE_ACT = [^;]*'{town.lower()}': {act}\b")
            server.change_character({"act": 1})
            self.assertEqual(server.sync_character({"place": town, "str": 60, "dex": 50, "int": 70})["sync"]["place_act"], act, town)

    def test_only_english(self):
        for name, what in self.everything().items():
            for code, english in (("en", False), ("de", False), ("de", True)):
                for prompt, system in self.ask(code, what, english):
                    question = prompt.split("\n\n(Write all texts of your answer in ")[0] + system.split("\n\n# Language of your answer")[0]
                    found = [z.strip()[:120] for z in question.replace("Maelström", "").splitlines() if GERMAN.search(z) and "German (Deutsch)" not in z]
                    self.assertEqual(found, [], f"{name} ({code})")
                    self.assertNotRegex(question, "[\x04\u2060]", name)

    def test_language_of_the_answer(self):
        for code, english, expected in (("en", False, False), ("de", False, True), ("de", True, False)):
            prompt, system = self.ask(code, lambda: server.ai_question("Which ring?"), english)[0]
            self.assertEqual("# Language of your answer: German (Deutsch)" in system, expected)
            self.assertEqual(prompt.endswith("(Write all texts of your answer in German (Deutsch). Verdicts and names stay in English.)"), expected)
            self.assertEqual("Answer in English" in system, not expected)
            self.assertEqual("Weapon = Waffe" in system, expected)

    def test_a_question_of_several_lines(self):
        """The title of an answer is one line. The other lines of the question stood in the answer, as if the AI had written them."""
        question = "Which ring?\r\n\r\nI have\ttwo of them."
        self.assertIn(question, self.ask("en", lambda: server.ai_question(question + "\n"))[0][0], "the AI gets it as it was written")
        title, _, answer = server.read(server.C.ai).rpartition("\n## ")[2].partition("\n")
        self.assertEqual((title.partition(" · ")[2], answer.strip()), ("Question: Which ring? I have two of them.", "# Patch status\n\n**Equip**: nothing"))

    def test_stored_texts_in_another_language(self):
        """Entries by the app that were written while it was set to German reach the AI in English. What the player wrote stays."""
        server.write(server.C.history, "# Verlauf\n\n- 2026-12-17 20:18 (App) Level 40 erreicht (laut Spiel-Log)\n- 2026-12-17 20:00 Mein eigener Eintrag\n")
        self.assertEqual(server.history_english(5), ["- 2026-12-17 20:18 (App) Reached level 40 (from the game log)", "- 2026-12-17 20:00 Mein eigener Eintrag"])

    def test_the_history_is_stored_in_english(self):
        """In a German app it was German, so the AI got two languages. The page translates it."""
        translation.activate("de")
        server.write(server.C.history, "# Verlauf\n\n- 2026-12-17 20:18 (App) Level 40 erreicht (laut Spiel-Log)\n")
        server.add_to_history("Reached level 41 (from the game log)")
        self.assertEqual([z.split(" (App) ")[1] for z in server.history_last(5)], ["Reached level 41 (from the game log)", "Level 40 erreicht (laut Spiel-Log)"])
        self.assertEqual([translation.ls(z.split(" (App) ")[1]) for z in server.history_last(5)], ["Level 41 erreicht (laut Spiel-Log)", "Level 40 erreicht (laut Spiel-Log)"])
        self.assertEqual(server.history_shown(), server.read(server.C.history), "the game is in English")

    def test_short_gear_of_items_copied_without_alt(self):
        """Models with little room get the gear in short form. Copied without Alt the modifiers have no header lines: the ring looked as if it had none."""
        ring = "Item Class: Rings\nRarity: Rare\nStorm Loop\nTopaz Ring\n--------\nItem Level: 40\n--------\n+24% to Lightning Resistance\n--------\n+72 to maximum Life\n8% increased Cast Speed"
        self.assertEqual(server.gear_short({"equip": {"ring1": server.poeitem.parse(ring), "ring2": None}}),
                         "- Ring 1: Storm Loop (Topaz Ring, item level 40): +24% to Lightning Resistance; +72 to maximum Life; 8% increased Cast Speed")
        charm = ("Item Class: Charms\nRarity: Normal\nRuby Charm\n--------\nLasts 4 Seconds\nConsumes 80 of 80 Charges on use\nCurrently has 80 Charges\nGrants 25% increased Fire Resistance\n--------\n"
                 "Requires: Level 5\n--------\nItem Level: 40\n--------\nUsed when you take Fire damage from a Hit\n--------\nUsed automatically when condition is met. Can only hold charges while in belt. "
                 "Refill at Wells or by killing monsters.")  # what every charm says about itself only takes up room
        self.assertEqual(server.gear_short({"equip": {"charm1": server.poeitem.parse(charm)}}),
                         "- Charm 1: Ruby Charm (Ruby Charm, item level 40): Lasts 4 Seconds; Consumes 80 of 80 Charges on use; Grants 25% increased Fire Resistance; Used when you take Fire damage from a Hit")

    def test_the_verdict_the_app_shows(self):
        """It is about the item itself: neither about the one it is compared with nor a word in an explanation. Real answers have the first three forms."""
        crown, loop = "Storm Crown", "Murky Loop"
        for title, answer, expected in (
                (f"Check: {loop}", f"With more Life, {loop} would be worth a **Buy**.\n\n**Discard:** {loop} (no Life)\n\n- **Price:** too much", "Discard"),
                (f"Check: {loop}", "**Equip** as Ring 2\n- +59 Life", "Equip"),  # it does not even name it
                (f"Check: {loop}", "**Keep in mind** that it needs 60 Dexterity.\n\n**Equip** at level 40", "Equip"),
                (f"Check: {crown}", f"### {crown}\n**Equip** instead of {loop}\n- better\n\n**Keep:** {loop} (spare for Act 4)", "Keep"),
                (f"Check: {crown}", f"### {crown}\n**Equip**, but only together with {loop}\n- better", None),
                (f"Check: {crown}", f"### {crown}\n**Equip** – better than your helmet:\n- +72 Life\n- {loop} can go then", None),
                (f"Check: {crown}", f"### {crown}\n**Discard**: too weak.\n- {loop} — still the better one, keep it", None),
                (f"Check: {crown}", f"**Discard:** {crown} (weak)\n- {loop} → keep it in your stash", None),
                (f"Check: {crown}", f"**Discard: {crown}**\n- {loop}: keep it", None),
                (f"Check kept items: {crown}, Old Rag, Pale Coil, Dusk Grip (+2)", f"**Equip** {crown}, because:\n- {loop} loses 59 Life", None),
                (f"Check: {loop}, Old Rag, Pale Coil, Dusk Grip, {crown}", f"**Equip** {crown}, because:\n- {loop} loses 59 Life", None),
                (f"Check: {loop}", f"### {loop}\nWith more Life it would be worth a **Buy**.\n\n**Discard** – no Life", "Discard"),
                ("Full check", f"### {crown}\n**Craft**\n- {loop} can go then", None),
                ("Full check", f"## Kept items\n**Discard:**\n- **{loop}:** weak", "Discard"),
                ("Question: which helmet?", f"**Equip** {crown}:\n- {loop} is weaker", None),
                (f"Check: {crown}, {loop} · Crafting result: {crown}", f"**Discard** – no sockets and no quality:\n- {loop} is weaker than your ring", "Discard"),
                (f"Check: Cerulean {loop}, {loop}", f"### Cerulean {loop}\n**Equip**\n\n### {loop}\n**Discard**", "Discard"),
                ("Check: Waystone (Tier 5)", f"**Run:** {loop} (easy)", "Run")):
            with self.subTest(answer):
                server.write(server.C.ai, f"# AI history\n\n## 2026-12-17 20:18:00 · {title}\n\n{answer}\n")
                self.assertEqual(server.ai_verdict(loop), expected)

    def test_an_answer_that_begins_with_a_list_of_one_item(self):
        """In the history an empty line stands above every answer. With such a list right below it the loot tab stayed empty, also after a restart."""
        for answer, second in (("**Craft:**\n\n- **Storm Crown** – one free suffix\n\n**Equip:**\n\n- **Murky Loop** – more Life than your ring\n\n**Discard:** nothing this time", "Equip"),
                               ("## Craft\n\n- **Storm Crown**\n\n- **Craft:** Regal Orb\n\n**Discard:** all others", "Discard")):
            with self.subTest(answer):
                server.write(server.C.ai, f"# AI history\n\n## 2026-12-17 20:18:00 · Check: Storm Crown, Murky Loop\n\n{answer}\n")
                self.assertEqual([server.ai_verdict(n) for n in ("Storm Crown", "Murky Loop")], ["Craft", second])

    def test_an_answer_nobody_can_read(self):
        """A mistake in reading the verdicts must not take the whole loot tab away: then the items just have none."""
        names = lambda: [d["item"]["name"] for d in server.drops_with_comparison()]  # noqa: E731
        loot = names()
        server.write(server.C.ai, f"# AI history\n\n## 2026-12-17 20:18:00 · Check: {', '.join(loot)}\n\n### {loot[0]}\n**Equip**\n- an answer the app cannot read\n")
        with mock.patch.object(ai, "_above", side_effect=KeyError(0)), mock.patch.object(translation, "RECENT", []) as log, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual((names(), server.ai_verdict(loot[0])), (loot, None))
        self.assertTrue(any("KeyError: 0 in ai.py" in z for z in log), log)

    def test_the_section_of_an_item_counts(self):
        """What the AI says below the heading of an item is its verdict, wherever it stands there. “Everything else” is about the others."""
        crown, loop, rag, map_ = "Storm Crown", "Murky Loop", "Old Rag", "Chilling Waystone (Tier 5) of Smothering"
        for answer, expected in (
                (f"### {map_}\n**Run**\n- Quantity +30%\n\n**Discard:** all others (no sockets)", {map_: "Run", loop: "Discard", rag: "Discard"}),
                (f"### {map_}\n**Reroll:** Chaos Orb\n- reflects damage\n\n**Discard:** everything else", {map_: "Reroll", loop: "Discard"}),
                (f"**Run:** {map_} (easy)\n\n**Discard:** {loop} (weak)", {map_: "Run", loop: "Discard", rag: None}),
                (f"**Discard:** {map_} (reflects damage), {loop} (weak)", {map_: "Discard", loop: "Discard", rag: None}),
                (f"### {loop}\n- +20 Life\n- costs 12% Fire Resistance\n\n**Keep** – for act 4\n\n**Discard:** everything else", {loop: "Keep", rag: "Discard"}),
                (f"### {loop}\n- +59 Life\n- **Equip** as Ring 2\n\n**Discard:** all others", {loop: "Equip", rag: "Discard"}),
                (f"### {loop}\nBetter in every way: **Equip** as Ring 2.\n- +59 Life\n\n**Discard:** everything else", {loop: "Equip", rag: "Discard"}),
                (f"### {crown}\n**Craft**\n- {loop} – **Discard** it if this works\n\n### {loop}\n**Keep**\n- Life", {crown: "Craft", loop: "Keep"}),
                (f"**Discard:** {loop} unless you need Cold Resistance\n\n### {loop}\n**Keep** for act 4\n- Cold Resistance", {loop: "Keep"}),
                (f"### {loop}\n- weak\n- **Equip** {crown} instead\n\n**Discard:** everything else", {loop: None, rag: "Discard"}),
                (f"### {loop}\n**Equip**\n\n**Discard:** everything without sockets", {loop: "Equip", rag: None}),
                (f"### {crown}\n**Equip**\n\n**Discard:** All others. None has sockets", {crown: "Equip", loop: "Discard", rag: "Discard"}),
                (f"### {crown}\n**Anlegen**\n\n**Weg:** Alles andere", {crown: "Equip", loop: "Discard", rag: "Discard"}),
                (f"### {crown}\n**Equip**\n\n**Discard:** Everything without sockets", {crown: "Equip", loop: None}),
                (f"### {loop}\n### {crown}\n**Equip**\n\n**Discard:** all others", {crown: "Equip", loop: None, rag: "Discard"})):
            server.write(server.C.ai, f"# AI history\n\n## 2026-12-17 20:18:00 · Check: {map_}, {crown}, {loop}, {rag}\n\n{answer}\n")
            for name, verdict in expected.items():
                with self.subTest(answer, item=name):
                    self.assertEqual(server.ai_verdict(name), verdict)
        self.assertEqual(server.ai_advice(loop), f"(2026-12-17 20:18)\n### {loop}")
        server.write(server.C.ai, "# AI history\n\n## 2026-12-17 20:18:00 · Check: Cerulean Topaz Ring, Old Rag\n\n### Old Rag\n**Keep**\n\n**Discard:** all others\n")
        self.assertEqual([server.ai_verdict(n) for n in ("Cerulean Topaz Ring", "Topaz Ring", "Old Rag")], ["Discard", None, "Keep"], "the ring with the shorter name was not part of it")

    def test_remarks_in_the_section_of_an_item(self):
        """There can be more bold words below its heading: about the item you wear now, or what to do under a condition. They are not its verdict."""
        loop, map_, keep = "Murky Loop", "Chilling Waystone (Tier 5) of Smothering", "- +59 Life\n- **Keep** the old ring for act 4"
        for name, section, verdict in (
                (loop, f"**Equip:** as Ring 2\n{keep}", "Equip"),
                (loop, f"Better than your ring: **Equip** as Ring 2.\n{keep}", "Equip"),
                (loop, f"{keep}\n\n**Equip**", "Equip"),
                (loop, "- +59 Life\n- **Equip** as Ring 2\n\n**Keep** Doom Hold for act 4", "Equip"),
                (loop, "Better than your ring: **Equip** as Ring 2.\n\n**Discard:** what you wear now", "Equip"),
                (loop, "Better than your ring: **Equip** as Ring 2.\n\n**Discard** everything else", "Equip"),
                (loop, "**Equip** as Ring 2\n- +59 Life\n\n**Keep** – your old ring, for act 4", "Equip"),
                (loop, f"With more Life it would be worth a **Buy**.\n\n**Discard:** {loop} (no Life)", "Discard"),
                (loop, "**Craft:** Regal Orb, then an Exalted Orb\n- **Discard** it if no resistance comes", "Craft"),
                (map_, "**Reroll**: Chaos Orb\n- reflects damage\n- **Run** it only with a Life Flask", "Reroll"),
                (loop, "指輪2より良い：**Equip**\n- ライフ +59\n\n**Discard：** 残りすべて", "Equip"),
                (loop, f"- +59 Life\n\n---\n**Craft** – only with the runes you have\n\n**Discard:** {loop}", "Discard")):
            with self.subTest(section):
                server.write(server.C.ai, f"# AI history\n\n## 2026-12-17 20:18:00 · Check: {name}, Old Rag\n\n### {name}\n{section}\n\n**Discard:** Old Rag (weak)\n")
                self.assertEqual(server.ai_verdict(name), verdict)
        server.write(server.C.ai, f"# AI history\n\n## 2026-12-17 20:18:00 · Check: {loop}, Old Rag\n\n### {loop} – **Equip**\n{keep}\n\n**Discard:** Old Rag\n")
        self.assertEqual(server.ai_advice(loop), f"(2026-12-17 20:18)\n### {loop} – **Equip**\n{keep}\n\n**Discard:** Old Rag", "without another verdict in it")

    def test_the_line_below_the_heading_counts(self):
        """There the AI is asked to write the verdict. Whatever comes later, also in the lines about all items at the end, it is about something else."""
        crown, loop, rag = "Storm Crown", "Murky Loop", "Old Rag"
        for section, end in (
                ("**Equip:** all resistances go up\n- +59 Life", "**Keep:** Doom Hold (spare for act 4)"),
                ("**Equip:** everything is better than on Doom Hold", "**Discard:** all others"),
                ("**Anlegen:** alle Resistenzen steigen", "**Aufheben:** Doom Hold (Ersatz)"),
                ("- **Equip** as Ring 2\n- +59 Life", "**Keep** – Doom Hold (spare for act 4)"),
                ("- +59 Life\n- **Equip** as Ring 2", "**Keep** “Doom Hold” (spare for act 4)"),
                ("Verdict: **Equip**\n- +59 Life", "**Keep** – Doom Hold (spare for act 4)"),
                ("✅ **Equip**\n- +59 Life", "**Keep:** Doom Hold (spare for act 4)"),
                ("Verdict: **Equip**\n- +59 Life", "**Keep** it until act 4"),
                ("1) **Equip:** more Life\n- +59 Life", "**Keep** it until act 4"),
                ("- **Equip:** as Ring 2\n- +59 Life", "**Keep** it until act 4"),
                ("**Equip:** more Life\n- +59 Life", "**Discard**\nDoom Hold (weaker)"),
                ("As long as you need Life **Equip** it.\n- +59 Life\n- **Keep** it for act 4", "**Discard:** all others"),
                ("- +59 Life\n- **Equip** as Ring 2", f"**Discard:**\n{loop} (weak), {rag}"),
                ("- +59 Life\n- so **Equip** it\n\n**Keep:** your ring for act 4", "**Discard:** all others"),
                ("- **Keep** Victory Nails for act 4\n- **Equip** as Ring 2", "**Discard:** all others"),
                ("- **Keep** the old one as a spare\n- **Equip** as Ring 2", "**Discard:** all others"),
                ("- with a free suffix it would be a **Craft**\n- **Equip** as Ring 2", "**Discard:** all others"),
                ("Not worth a **Buy**, but you have it:\n- **Equip** as Ring 2", "**Discard:** all others"),
                ("- +59 Life\n\n**Equip:** as Ring 2", "**Discard:** all others"),
                ("- later **Craft** with a Regal Orb\n- **Equip** as Ring 2", "**Discard:** all others"),
                ("- **Craft** it later with a Regal Orb\n- +59 Life\n\n**Equip**", "**Discard:** all others"),
                ("#### Verdict\n**Equip**\n\n#### Reasons\n- +59 Life\n- **Discard** Doom Hold", "**Discard:** all others"),
                ("#### Verdict\n**Equip:** more Life\n\n#### Later\n**Keep** it for act 4", "**Discard:** all others"),
                (f"- +59 Life\n\n### {crown} – what to do\n**Equip**", "**Discard:** all others"),
                (f"{loop}: **Discard**\n\n**Equip**", "**Discard:** all others"),
                ("**Equip**\n- +59 Life", "**Discard:** nothing")):
            with self.subTest(section, end=end):
                server.write(server.C.ai, f"# AI history\n\n## 2026-12-17 20:18:00 · Check: {crown}, {loop}, {rag}\n\n### {crown}\n{section}\n\n{end}\n")
                self.assertEqual(server.ai_verdict(crown), "Equip")
                self.assertEqual([server.ai_verdict(n) for n in (loop, rag)], ["Discard"] * 2 if end.startswith(("**Discard:** all", "**Discard:**\n")) else [None] * 2)
                if end.endswith("all others"):
                    self.assertEqual(server.ai_advice(rag), f"(2026-12-17 20:18)\n{end}")
                self.assertEqual(server.replaced_advice(crown, "Doom Hold"), "(2026-12-17 20:18)\n**Keep**: " + end.split("(")[1][:-1] if "Doom Hold" in end and "Discard" not in end else None)

    def test_headings_of_items(self):
        """The AI decorates them, or puts several items or the verdict into one. An item with a heading is never one of “all others”."""
        crown, loop, rag = "Storm Crown", "Murky Loop", "Old Rag"
        for heading in ("# {}", "### ✅ {}", "### “{}”", "### `{}`", "### [{}]", "### 1) {}", "### Item 1 – {}", "### Drop 1: {}", "### Helmet: {}", "### New helmet {}", "### Body Armour: {}", "### Body Armour – {}", "### _{}_"):
            with self.subTest(heading):
                server.write(server.C.ai, f"# AI history\n\n## 2026-12-17 20:18:00 · Check: {crown}, {loop}, {rag}\n\n{heading.format(crown)}\n- +72 Life\n- **Equip** it for act 4\n\n**Discard:** all others\n")
                self.assertEqual([server.ai_verdict(n) for n in (crown, loop, rag)], ["Equip", "Discard", "Discard"])
        for answer, expected in (
                (f"### {crown}, {loop}\n**Equip** both\n\n**Discard:** all others", ["Equip", "Equip", "Discard"]),
                (f"### Equip: {crown}\n- +72 Life\n\n### Discard: {loop}, {rag}\n- weak", ["Equip", "Discard", "Discard"]),
                (f"### {crown} (Equip)\n- +72 Life\n\n**Discard:** nothing", ["Equip", None, None]),
                (f"| Item | Verdict |\n|---|---|\n| {crown} | **Equip** |\n| {loop} | Keep |\n\n**Discard:** all others", ["Equip", "Keep", "Discard"]),
                (f"### {crown}\n**Equip**\n\n**Discard:** “{loop}” (weak), “{rag}”", ["Equip", "Discard", "Discard"]),
                (f"### {crown} instead of {loop}\n**Equip**\n\n**Discard:** {loop}", ["Equip", "Discard", None]),
                (f"### Keep for later: {crown}\n- +72 Life\n\n**Discard:** all others", [None, "Discard", "Discard"]),
                (f"### Victory Nails instead of {loop}\n**Equip**\n\n**Discard:** {rag}", [None, None, "Discard"]),
                (f"### {crown}\n- +72 Life\n\n### Kept items\n**Keep**\n- Doom Hold", [None, None, None]),
                (f"### {crown}\nMore Life than your helmet.\n\n**Discard:** nothing", [None, None, None]),
                (f"1. {crown}: Equip\n2. {loop}: Discard", ["Equip", "Discard", None]),
                (f"### {crown}\n**Discard:** too weak\n\n**Keep:** Doom Hold (spare)", ["Discard", None, None]),
                (f"| Helmet | {crown} | +72 Life | Equip |\n\n**Discard:** all others", [None, "Discard", "Discard"]),
                (f"### {loop}\n**Equip**\n- {crown} is weaker here\n\n**Discard:** all others", ["Discard", "Equip", "Discard"]),
                (f"### {crown}\n**Equip**\n\n{crown} (best of them)\n**Discard:** all others", ["Equip", "Discard", "Discard"]),
                (f"{crown} is the best of them.\n\n**Discard:** all others", [None, "Discard", "Discard"]),
                (f"**{crown}** (Helmet)\n**Equip:** everything is better than on Doom Hold\n\n**Discard:** all others", ["Equip", "Discard", "Discard"]),
                (f"**Discard:**\n{loop} (weak)\n\n**Keep:** Doom Hold (spare)", [None, "Discard", None]),
                (f"**Discard:** {crown} unless you need Cold Resistance\n\n### {crown}\n- +30 Life\n- **Keep** it for act 4", ["Keep", None, None]),
                (f"### {crown}\n- **Craft** Greater Essence of Ice on it\n- **Keep** it until then", ["Craft", None, None]),
                (f"## {crown}\n**Equip**\n\n#### {loop}\n**Discard**", ["Equip", "Discard", None])):
            with self.subTest(answer):
                server.write(server.C.ai, f"# AI history\n\n## 2026-12-17 20:18:00 · Check: {crown}, {loop}, {rag}\n\n{answer}\n")
                self.assertEqual([server.ai_verdict(n) for n in (crown, loop, rag)], expected)
        self.assertEqual(server.ai_advice(crown), f"(2026-12-17 20:18)\n## {crown}\n**Equip**", "without the other item")

    def test_who_is_meant_by_all(self):
        """“All others” is a verdict for every item the answer does not name. With “all rings” the app cannot know which ones that are, and what the rest is."""
        crown, loop, rag, map_ = "Storm Crown", "Murky Loop", "Old Rag", "Burning Waystone (Tier 4)"
        for line, verdict in (("**Discard:** all others (no sockets)", "Discard"), ("**Discard:** all three have no sockets", "Discard"), ("**Discard:** everything else, because it is weak", "Discard"),
                              ("**Weg:** alle anderen", "Discard"), ("**Discard:** all rings (no Life)", None), ("**Run:** all waystones\n\n**Discard:** everything else", None),
                              ("**Discard:** everything else\n\n**Run:** all waystones", None), ("**Discard:** all other drops", "Discard"), ("**Discard:** everything else in the list", "Discard"),
                              ("**Discard:** all others lack Life", "Discard"), ("**Discard:** all remaining pieces", "Discard"), ("**Weg:** alle anderen Funde", "Discard"),
                              ("**Weg:** alles andere bringt nichts", "Discard"), ("**Discard:** all other rings", None), ("**Weg:** alle anderen Ringe", None),
                              ("**Discard:** all others with sockets", None), ("**Discard:** everything, except the ring", None), ("**Weg:** alle, die keinen Sockel haben", None)):
            server.write(server.C.ai, f"# AI history\n\n## 2026-12-17 20:18:00 · Check: {crown}, {loop}, {rag}, {map_}\n\n### {crown}\n**Equip**\n- **Discard** your helmet\n\n{line}\n")
            for name in (crown, loop, rag, map_):
                with self.subTest(line, item=name):
                    self.assertEqual(server.ai_verdict(name), "Equip" if name == crown else verdict)
            if verdict:  # the text is this line, not one that is about another item
                self.assertEqual(server.ai_advice(loop), f"(2026-12-17 20:18)\n{line}")

    def test_what_is_said_about_another_item(self):
        """The line with the verdict of the item, not one in which it only appears."""
        server.write(server.C.ai, "# AI history\n\n## 2026-12-17 20:18:00 · Check: Storm Crown, Murky Loop, Old Rag\n\n**Equip** Storm Crown instead of Murky Loop.\n\n**Discard:** Murky Loop, Old Rag\n")
        self.assertEqual((server.ai_verdict("Murky Loop"), server.ai_advice("Murky Loop")), ("Discard", "(2026-12-17 20:18)\n**Discard:** Murky Loop, Old Rag"))

    def test_the_verdict_is_in_the_text(self):
        """Also if it stands above the list or in the heading. The text goes to the kept items and into the next question."""
        for answer, text in (("**Discard:**\n- Murky Loop: weak\n- Old Rag: no Life", "**Discard** - Murky Loop: weak"),
                             ("### Discard: Murky Loop, Old Rag\n- no Life", "### Discard: Murky Loop, Old Rag\n**Discard** - no Life")):
            server.write(server.C.ai, f"# AI history\n\n## 2026-12-17 20:18:00 · Check: Storm Crown, Murky Loop, Old Rag\n\n{answer}\n")
            self.assertEqual((server.ai_verdict("Murky Loop"), server.ai_advice("Murky Loop")), ("Discard", f"(2026-12-17 20:18)\n{text}"))

    def test_a_full_check_says_which_items_it_is_about(self):
        """Without them the app had to find the names in the answer, and an item it was only compared with got the verdict. “All others” can be the currency there."""
        server.write_kept([])
        self.ask("de", server.ai_overall)
        self.assertRegex(server.read(server.C.ai), r"(?m)^## [\d: -]{19} · Gesamt-Check$")
        rings = [f"Item Class: Rings\nRarity: Rare\n{name}\nTopaz Ring\n--------\nItem Level: 40\n--------\n+{n} to maximum Life" for n, name in enumerate(("Storm Crown", "Murky Loop", "Old Rag"), 40)]
        for ring in rings:
            server.keep(ring, "")
        self.ask("de", server.ai_overall)
        title = re.findall(r"(?m)^## [\d: -]{19} · (.*)$", server.read(server.C.ai))[-1]
        self.assertEqual(title.partition(": ")[0], "Gesamt-Check · Check kept items")
        self.assertEqual(sorted(title.partition(": ")[2].split(", ")), ["Murky Loop", "Old Rag", "Storm Crown"])
        for answer, expected in (("**Storm Crown**\n**Discard**\n- Murky Loop is better\n- Doom Hold is better", ("Discard", None, None, None)),
                                 ("- **Storm Crown** – **Keep**: more Life than Doom Hold\n- **Murky Loop** – **Discard**: Storm Crown is better", ("Keep", "Discard", None, None)),
                                 ("**Discard:**\n- Storm Crown (weaker than Doom Hold)\n\n**Equip:**\n- Murky Loop", ("Discard", "Equip", None, None)),
                                 ("### Storm Crown\n**Keep**\n- for act 4\n\n3. **Currency:**\n**Keep:** everything else", ("Keep", None, None, None))):
            with self.subTest(answer):
                server.write(server.C.ai, f"# AI history\n\n## 2026-12-17 20:18:00 · {title}\n\n{answer}\n")
                self.assertEqual(tuple(server.ai_verdict(n) for n in ("Storm Crown", "Murky Loop", "Old Rag", "Doom Hold")), expected)

    def test_a_full_check(self):
        """Up to 1.15.0 its title named no items. What stands below the heading of one is not about the one it is compared with."""
        for verdict, better in (("**Discard**", "- Storm Crown has more Life"), ("**Weg**\n- kein Leben", "- Storm Crown ist besser"), ("**Discard** – Storm Crown is better", ""), ("\n**Discard**", "\n- Storm Crown is better"),
                                ("1", "- Storm Crown has more Life")):
            section = f"### 1. Murky Loop\n**Discard**\n{better}" if verdict == "1" else f"### Murky Loop\n{verdict}\n{better}".rstrip()
            server.write(server.C.ai, f"# AI history\n\n## 2026-12-17 20:18:00 · Full check\n\n1. **Kept items:**\n{section}\n\n### Old Rag (Belt)\n**Keep**\n- for act 4\n\n2. **Gear:** Storm Crown is fine.\n")
            self.assertEqual([server.ai_verdict(n) for n in ("Storm Crown", "Murky Loop", "Old Rag")], [None, "Discard", "Keep"], section)
            self.assertEqual(server.ai_advice("Murky Loop"), f"(2026-12-17 20:18)\n{section}")

    def test_a_heading_with_more_than_the_name(self):
        """“### Storm Crown – Helmet” in an answer to a question counted as another item, and the app went on showing its older verdict"""
        older = "# AI history\n\n## 2026-12-16 10:00:00 · Check: Storm Crown\n\n### Storm Crown\n**Discard**\n- weak\n\n"
        for title in ("Question: What should I wear now?", "Full check"):
            for heading in ("Storm Crown – Helmet", "Storm Crown: Helmet", "Helmet: Storm Crown", "Storm Crown [Helmet]", "Storm Crown vs. Old Cap", "The Storm Crown", "1. Storm Crown, Helmet", "Storm Crown (Helmet)"):
                server.write(server.C.ai, f"{older}## 2026-12-17 20:18:00 · {title}\n\n### {heading}\n**Equip**\n- +72 Life\n")
                self.assertEqual(server.ai_verdict("Storm Crown"), "Equip", heading)
            for heading in ("Pale Crown – Helmet", "Helmet: Pale Crown", "Pale Crown vs. Storm Crown Band"):
                server.write(server.C.ai, f"{older}## 2026-12-17 20:18:00 · {title}\n\n### {heading}\n**Equip**\n- Storm Crown is weaker\n")
                self.assertEqual(server.ai_verdict("Storm Crown"), "Discard", f"{heading}: the verdict is about the other item, so the older one of this item still counts")
        hand = "Hand of Wisdom and Action"  # the “and” is part of its name
        for heading in (hand, f"{hand} – Gloves", f"Gloves: {hand}", f"{hand} and Old Cap"):
            server.write(server.C.ai, f"{older.replace('Storm Crown', hand)}## 2026-12-17 20:18:00 · Full check\n\n### {heading}\n**Equip**\n- +72 Life\n")
            self.assertEqual(server.ai_verdict(hand), "Equip", heading)

    def test_an_answer_without_a_verdict_does_not_hide_the_older_one(self):
        """The loot tab and Kept lost the verdict, and the AI was told this sentence as what it had said before."""
        question = "## 2026-12-17 20:18:00 · Question: Which ring is worse?\n\nStorm Crown has no Life, but that is fine for now.\n"
        history = "# AI history\n\n## 2026-12-16 10:00:00 · Check: Storm Crown\n\n### Storm Crown\n**Discard**\n- weak\n\n"
        server.write(server.C.ai, history + question)
        self.assertEqual(server.last_advice("Storm Crown"), ("(2026-12-16 10:00)\n### Storm Crown\n**Discard**\n- weak", "Discard"))
        server.write(server.C.ai, "# AI history\n\n" + question + "\n" + question.replace("20:18", "21:18").replace("no Life", "no resistances"))
        said, verdict = server.last_advice("Storm Crown")
        self.assertEqual((verdict, "no resistances" in said), (None, True), "without any verdict the last answer counts")

    def test_the_reason_for_an_item_with_an_apostrophe(self):
        for sign in "'’":
            answer = f"### Thief{sign}s Torment\n**Discard**\n- no Life"
            server.write(server.C.ai, f"# AI history\n\n## 2026-12-17 20:18:00 · Full check\n\n{answer}\n")
            self.assertEqual(server.ai_advice("Thief's Torment"), f"(2026-12-17 20:18)\n{answer}")

    def test_names_that_begin_the_same(self):
        """“Topaz Ring of the Fox” is not the “Topaz Ring”, neither the verdict nor the text."""
        for longer, name in (("Topaz Ring of the Fox", "Topaz Ring"), ("Waystone (Tier 5) of Smothering", "Waystone (Tier 5)")):
            title = f"# AI history\n\n## 2026-12-17 20:18:00 · Check: {longer}, {name}, Old Rag\n\n### {longer}\n**Keep**\n- +30 Life\n\n"
            server.write(server.C.ai, f"{title}### {name}\n**Discard**\n- nothing on it\n")
            self.assertEqual([server.ai_verdict(n) for n in (longer, name)], ["Keep", "Discard"])
            self.assertEqual(server.ai_advice(name), f"(2026-12-17 20:18)\n### {name}\n**Discard**\n- nothing on it")
            server.write(server.C.ai, f"{title}**Discard:** all others\n".replace(f", {name}, ", ", "))
            self.assertEqual([server.ai_verdict(n) for n in (longer, name, "Old Rag")], ["Keep", None, "Discard"], "it was not part of the check")
        for longer in ("Topaz Ring of the Fox", "Cerulean Topaz Ring"):
            server.write(server.C.ai, f"# AI history\n\n## 2026-12-17 20:18:00 · Check: Storm Crown, {longer}\n\n### {longer}\n**Equip** (more Life)\n\n### Storm Crown\n**Equip**\n\n**Keep:** Topaz Ring – spare for act 4\n")
            self.assertEqual(server.replaced_advice(longer, "Topaz Ring"), "(2026-12-17 20:18)\n**Keep**: **Keep:** Topaz Ring – spare for act 4", "the reason for keeping the old ring")

    def test_many_items_in_one_answer(self):
        """The answer is read once, not again for every item in the loot list."""
        names = [f"Pale Coil {a}{b}" for a in "abcdef" for b in "abcdef"]
        server.write(server.C.ai, f"# AI history\n\n## 2026-12-17 20:18:00 · Check: {', '.join(names)}\n\n### {names[0]}\n**Equip**\n\n**Discard:** {', '.join(names[1:])}\n")
        before = ai._verdicts.cache_info().misses
        self.assertEqual([server.ai_verdict(n) for n in names], ["Equip"] + ["Discard"] * 35)
        self.assertEqual(ai._verdicts.cache_info().misses - before, 1)

    def test_only_answers_about_the_item(self):
        """What the AI said about the item you would take off. Answers in which the new one does not appear do not count and cost no time."""
        others, answer = [f"Pale Coil {i}" for i in range(8)], "### Storm Crown\n**Equip**\n- better\n\n**Keep:** Old Rag (spare for act 4)"
        later = "".join(f"## 2026-12-18 10:{i:02}:00 · Check: {', '.join(others)}\n\n**Discard:** all eight\n\n" for i in range(20))
        server.write(server.C.ai, f"# AI history\n\n## 2026-12-17 20:18:00 · Check: Storm Crown, Old Rag\n\n{answer}\n\n{later}")
        with mock.patch.object(ai, "read_verdicts", wraps=ai.read_verdicts) as read:
            self.assertEqual(server.replaced_advice("Storm Crown", "Old Rag"), "(2026-12-17 20:18)\n**Keep**: spare for act 4")
        self.assertEqual(read.call_count, 1)

    def test_a_check_of_one_item_that_does_not_name_it(self):
        """The title says what it is about, the answer can be “**Equip**” and the reasons: below that, “- Entropy Vise has less Life” is no list of items to equip."""
        for answer in ("**Equip**\n- Entropy Vise has less Life\n- +72 Life", "**Equip** (+72 Life)\n- Entropy Vise: less Life\n\n**Keep:** Entropy Vise (cold resistance for Act 4)", "**Equip:**\n- Entropy Vise (your ring) has no Life\n\n**Keep:** Entropy Vise",
                       "It is clearly better than Entropy Vise.\n\n**Equip**\n- +72 Life", "**Verdict: Equip**\nEntropy Vise has less Life."):
            server.write(server.C.ai, f"# AI history\n\n## 2026-12-17 20:18:00 · Check: Storm Crown\n\n{answer}\n")
            self.assertEqual(server.last_advice("Storm Crown"), (f"(2026-12-17 20:18)\n{answer}", "Equip"))
            self.assertEqual(server.ai_verdict("Entropy Vise"), "Keep" if "**Keep:**" in answer else None, answer)
            self.assertEqual(server.replaced_advice("Storm Crown", "Entropy Vise") is not None, "**Keep:**" in answer, answer)
        server.write(server.C.ai, "# AI history\n\n## 2026-12-17 20:18:00 · Check: Storm Crown\n\n**Keep:** Entropy Vise\n\n**Storm Crown**\n**Discard**\n- no Life\n")
        self.assertEqual([server.ai_verdict(n) for n in ("Storm Crown", "Entropy Vise")], ["Discard", "Keep"])

    def test_what_it_said_before_about_a_kept_item(self):
        """It judges anew: its old numbers are only valid as long as the gear is the same."""
        text = json.loads((ROOT / "tests" / "items.json").read_text(encoding="utf-8"))[0]

        def question(reason):
            server.write_kept([{"id": "1", "text": text, "time": "2026-12-17 20:00:00", "reason": reason}])
            return self.ask("en", server.ai_kept)[0][0]
        q = question(f"({server.now()[:16]}) **Keep**: +12% cold resistance")
        self.assertRegex(q, r"(?m)^What you said on \d{4}-\d\d-\d\d \d\d:\d\d: \*\*Keep\*\*: \+12% cold resistance$")
        self.assertIn("Judge every item anew from the comparison above", q)
        server.set_slots({"gloves": ""})
        self.assertRegex(question("(2026-12-17 20:18) **Keep**: x"), r"(?m)^What you said on 2026-12-17 20:18, before the gear changed, so its numbers may be out of date: \*\*Keep\*\*: x$")
        self.assertIn("\nYour last assessment: my own note", question("my own note"))
        self.assertNotRegex(question(""), "What you said on|Your last assessment")

    def test_a_check_of_one_item_that_begins_with_another(self):
        """“**Keep:** Entropy Vise (cold resistance)”, then “**Equip:** Storm Crown”: the new item got “Keep”, the first verdict of the answer."""
        for title in ("Check: Storm Crown", "Check: Storm Crown · Check kept items: Entropy Vise"):
            for answer, worn in (("**Keep:** Entropy Vise (cold resistance for Act 4)\n\n**Equip:** Storm Crown (+72 Life)", "Keep"),
                                 ("Entropy Vise: **Keep** (cold resistance)\nStorm Crown: **Equip**\n- +72 Life", "Keep"),
                                 ("| Item | Verdict |\n|---|---|\n| Entropy Vise | **Keep** |\n| Storm Crown | **Equip** |", "Keep"),
                                 ("### Entropy Vise\n**Discard** – only 12 Life\n\n**Storm Crown: Equip**", "Discard"),
                                 ("Storm Crown is better than your ring.\n\n**Equip**\n- Entropy Vise: less Life\n\n**Keep:** Entropy Vise", "Keep")):  # this one is still about the Storm Crown
                with self.subTest(answer, title=title):
                    server.write(server.C.ai, f"# AI history\n\n## 2026-12-17 20:18:00 · {title}\n\n{answer}\n")
                    self.assertEqual([server.ai_verdict(n) for n in ("Storm Crown", "Entropy Vise")], ["Equip", worn])

    def test_the_reason_to_keep_the_old_item_ends_at_the_next_one(self):
        """“- cold resistance for Act 4”, “3. **Murky Loop**”, “**Discard**”: the last item of the answer stood in the reason, too."""
        for heading in ("**{}**", "{i}. **{}**", "**Item {i}: {}**", "Item {i}: {}", "- **{}**", "### {}"):
            for blank, why in itertools.product(("\n", "\n\n"), ("- cold resistance for Act 4", "1. cold resistance for Act 4\n2. no better one yet")):
                parts = (("Storm Crown", "Equip", "- +72 Life"), ("Entropy Vise", "Keep", why), ("Murky Loop", "Discard", "- no Life"))
                answer = blank.join(f"{heading.replace('{i}', str(i)).replace('{}', name)}\n**{verdict}**\n{reason}" for i, (name, verdict, reason) in enumerate(parts, 1))
                server.write(server.C.ai, f"# AI history\n\n## 2026-12-17 20:18:00 · Full check\n\n{answer}\n")
                self.assertEqual(server.replaced_advice("Storm Crown", "Entropy Vise"), f"(2026-12-17 20:18)\n**Keep**: {why}", answer)

    def test_all_others_are_the_ones_you_have_asked_about(self):
        """“**Discard:** everything else” below “Gale Coil stays on until then”: the kept Gale Coil got “Discard”. It was not one of the items in the question."""
        for more, worn in (("", None), (" · Check kept items: Gale Coil", None), (" (+2)", "Discard")):  # up to 1.12.1 the title had only the first four
            for answer in ("### Storm Crown\n**Keep**\n- needs level 48, Gale Coil stays on until then\n\n**Discard:** everything else", "Gale Coil is still your best ring.\n\n### Storm Crown\n**Keep**\n\n**Discard** all others.",
                           "### Storm Crown\n**Keep**\n- better than Gale Coil\n\n**Discard:** all others (no Life)", "### Storm Crown\n**Keep**\n\n**Discard:** all two. Gale Coil is better than each of them."):
                with self.subTest(answer, more=more):
                    server.write(server.C.ai, f"# AI history\n\n## 2026-12-17 20:18:00 · Check: Storm Crown, Murky Loop, Old Rag{more}\n\n{answer}\n")
                    self.assertEqual([server.ai_verdict(n) for n in ("Storm Crown", "Murky Loop", "Old Rag")], ["Keep", "Discard", "Discard"])
                    self.assertIn(server.ai_verdict("Gale Coil"), (None, worn))

    def test_the_title_names_what_the_answer_compares_with(self):
        """“**Murky Loop**”, “**Discard**”, “- Doom Hold is better”: only who knows that Doom Hold is an item sees a reason in it. In a question nobody has named any."""
        ring = "Item Class: Rings\nRarity: Rare\n{}\nTopaz Ring\n--------\nItem Level: 40\n--------\n+{} to maximum Life"
        server.write_kept([]), server.keep(ring.format("Murky Loop", 40), ""), server.keep(ring.format("Pale Coil", 41), "")
        worn = server.state()["equip"]["ring1"]["name"]
        answer = f"**Murky Loop**\n\n**Discard**\n- {worn} is better\n\n**Next step**\n- Regal Orb"
        for ask, title in ((lambda: server.ai_question("Which ring?"), "Question: Which ring?"), (server.ai_kept, "Check kept items: Murky Loop, Pale Coil"), (server.ai_overall, "Full check")):
            with mock.patch.object(ai, "_claude", lambda *a, **k: {"answer": answer, "costs": 0, "duration_ms": 1}):
                ask()
            header = server.read(server.C.ai).split("\n## ")[-1].split("\n")[0]
            self.assertTrue(header.partition(" · ")[2].startswith(title), header)
            self.assertIn(worn, header.split(" · Check kept items: ")[-1].split(", "), header)
            self.assertEqual([server.ai_verdict(n) for n in ("Murky Loop", worn)], ["Discard", None], header)
        server.write(server.C.ai, "# AI history\n\n")
        server.ai_history("Question: Which ring?", "Nothing to do.", server.named_too("Nothing to do.", server.state()))
        self.assertRegex(server.read(server.C.ai), r"(?m)^## [\d: -]{19} · Question: Which ring\?$")

    def test_the_title_has_every_item(self):
        """The app needs all names to see which item a verdict is about, in every language. The page shortens the title."""
        names = ["Storm Crown", "Old Rag", "Pale Coil", "Dusk Grip", "Murky Loop", "Grim Loop"]
        texts = [f"Item Class: Rings\nRarity: Rare\n{n}\nRuby Ring\n--------\nItem Level: 40\n--------\n+{i + 5} to maximum Life" for i, n in enumerate(names)]
        for code in ("en", "de"):
            server.write_kept([{"id": str(i), "text": t, "time": "2026-12-17 20:00:00", "reason": ""} for i, t in enumerate(texts)])
            server.write_drops([{"id": str(i), "text": t, "time": f"2026-12-17 20:00:0{i}", "vendor": False} for i, t in enumerate(texts)])
            for what in (server.ai_kept, lambda: server.ai_check([])):
                with self.subTest(code=code):
                    server.write(server.C.ai, "# AI history\n\n")
                    self.ask(code, what)
                    header = server.read(server.C.ai).split("\n## ")[1].split("\n")[0]
                    self.assertEqual(server.checked_items(" " + header, "Murky Loop"), [n for n in names if n != "Murky Loop"], header)

    def test_values_from_the_answers(self):
        p = {"image": "data:image/png;base64,eA=="}
        self.assertEqual(server.ai_screenshot(dict(p))["values"]["resi_uncapped"], {"fire": 84})
        self.assertEqual(server.read_guide_gear(3, dict(p))["read_in"]["amount"], 1)
        self.assertEqual(server.read_json(server.C.guide_gear, {})["acts"]["3"]["slots"], [{"slot": "Belt", "item": "Headhunter", "values": ["Life"]}])
        server.setup_build("", "Entangle druid with a staff", "")
        char = server.read_char()
        self.assertEqual((char["build"]["focus"], char["relevant_weapons"], char["build"]["unsure"]), (["spells", "fire"], ["Staves"], ["Belt?"]))
        server.ai_endgame()
        self.assertEqual([(x["why"], x["important"]) for x in server.read_json(server.C.endgame, {})["checklist"]], [("Maps hit hard.", True)])

    def test_lists_with_nothing_in_them(self):
        """“supports”: null ended with “'NoneType' object is not iterable”, a name with null became a skill called None, and no points at all deleted the old checklist."""
        answer, p = {}, {"image": "data:image/png;base64,eA=="}
        ask = mock.patch.object(server, "ask_ai", lambda *a, **k: {"answer": json.dumps(answer)})
        ask.start()
        self.addCleanup(ask.stop)
        answer.update(is_gem_list=True, skills=[{"skill": "Spark", "supports": None}, {"skill": None, "supports": ["Heft"]}, {"skill": "Arc", "supports": "Heft"}, {"skill": "Comet", "supports": [None, "Heft", {"a": 1}]}, "Orb"])
        server.read_guide_gems(3, dict(p))
        self.assertEqual({s["skill"]: s["supports"] for s in server.guide_gems_for(3)[1]["skills"]}, {"Spark": [], "Arc": ["Heft"], "Comet": ["Heft"]})
        answer.update(is_gear=True, slots=[{"slot": "Belt", "item": None, "values": None}, {"slot": None, "item": "Ring"}, {"slot": "Boots", "item": "Rare Boots", "values": "30% Movement Speed"}, "Helmet"])
        server.read_guide_gear(3, dict(p))
        self.assertEqual([(s["slot"], s["item"], s["values"]) for s in server.guide_gear_for(3)["slots"]], [("Belt", "", []), ("Boots", "Rare Boots", ["30% Movement Speed"])])
        answer["points"] = [{"text": "Cap Chaos Resistance", "why": None}, {"text": None, "why": "?"}, "Buy boots"]
        server.ai_endgame()
        kept = lambda: ([(x["text"], x["why"]) for x in server.read_json(server.C.endgame, {})["checklist"]], server.guide_gems_for(3)[1]["skills"], server.guide_gear_for(3)["slots"])  # noqa: E731
        before = kept()
        self.assertEqual(before[0], [("Cap Chaos Resistance", "")])
        for nothing in (None, [], "Spark", {}, [None], [{}]):
            answer.update(skills=nothing, slots=nothing, points=nothing)
            for read, message in ((lambda: server.read_guide_gems(3, dict(p)), "No gem list recognised in the image."), (lambda: server.read_guide_gear(3, dict(p)), "No gear recognised in the image."),
                                  (server.ai_endgame, "The AI did not deliver a checklist.")):
                with self.subTest(nothing), self.assertRaisesRegex(RuntimeError, message):
                    read()
        self.assertEqual(kept(), before, "what was there stays")

    def test_a_build_with_single_texts_and_nothing_in_the_lists(self):
        """One doubt without a list became “N”, “o”, “ ”, “w” …, null became a keyword called None, and a single focus or weapon was lost."""
        for given, found in (({"unsure": "No weapon is named", "focus": "spells", "relevant_weapons": "Staves", "keywords": "Entangle"}, (["No weapon is named"], ["spells"], ["Staves"], ["Entangle"])),
                             ({"unsure": [None, "Which ring?"], "focus": ["spells", None, "magic"], "relevant_weapons": ["Staves", "Clubs"], "keywords": [None, "Entangle", {"a": 1}]}, (["Which ring?"], ["spells"], ["Staves"], ["Entangle"])),
                             ({"unsure": None, "focus": None, "relevant_weapons": None, "keywords": None}, ([], [], [], []))):
            answer = json.dumps({"build_name": "Vines", "section": "## Build: Vines", **given})
            with self.subTest(given), mock.patch.object(server, "ask_ai", lambda *a, _x=answer, **k: {"answer": _x}):
                r = server.setup_build("", "Entangle druid with a staff", "")
                self.assertEqual((r["unsure"], r["focus"], r["weapons"], server.read_char()["build"]["keywords"]), found)

    def test_a_long_text_ends_at_a_word(self):
        """What the AI was not sure about ended after 200 characters in the middle of a word, and only 8 of them were kept."""
        long = "The guide names no weapon for the levels before 30, so " + "the app cannot say which one fits best " * 12
        answer = json.dumps({"build_name": "Vines", "section": "## Build: Vines", "unsure": [long] + [f"Question {i}?" for i in range(25)]})
        with mock.patch.object(server, "ask_ai", lambda *a, **k: {"answer": answer}):
            unsure = server.setup_build("", "Entangle druid with a staff", "")["unsure"]
        self.assertEqual((len(unsure), unsure[1]), (20, "Question 0?"))
        self.assertTrue(200 < len(unsure[0]) <= 400 and long.startswith(unsure[0][:-1] + " "), unsure[0])
        for text, most, short in (("", 5, ""), (None, 5, ""), ("one two", 7, "one two"), ("one two three", 8, "one two…"), ("one two three", 10, "one two…"), ("one, two", 5, "one…"),
                                  ("護符のスロットがいくつあるか", 8, "護符のスロット…"), ("ok " + "x" * 60, 50, "ok " + "x" * 46 + "…")):
            self.assertEqual(server.shortened(text, most), short)

    def test_spirit_and_the_categories_of_supports(self):
        """The AI gave advice for persistent skills without knowing your Spirit and what they reserve, and named two supports that exclude each other."""
        text = server.skills_text(server.state())
        self.assertIn("Spirit: 30. Reserved, if all of these are switched on: Ravenous Swarm 30 Spirit, Attrition 30 Spirit, together 60. What their supports add to it", text)
        self.assertIn("Buff, Persistent; reserves 30 Spirit)", text)
        self.assertIn("## Skill of an item (Weapon): Crushing Earth (whether it reserves Spirit is unknown to the app)", text)
        self.assertIn("| Magnified Area I [Increased Area of Effect] (Cost Multiplier: 130%; Supports any Skill", text)
        self.assertIn("Supports: Zenith II (Supports Spell Skills.", text, "the category is its name")
        self.assertIn("Spirit: 30\n", server.char_text(server.state()))
        z = {"calculated": {"spirit_estimated": None}}
        self.assertEqual(server.spirit_text(z, [{"name": "A", "text": "Reservation: 25% Spirit"}, {"name": "B", "text": "Reservation: 30 Spirit"}, {"name": "C", "text": None}])[:98],
                         "Spirit: unknown. Reserved, if all of these are switched on: A 25% Spirit, B 30 Spirit. What their ", "nothing is added up that is no number")
        self.assertEqual(server.spirit_text(z, []), "Spirit: unknown. None of the recorded skills reserves any according to its text.")

    def test_a_picture_of_the_guide_shows_where_you_read_it(self):
        """In the endgame too, where your final target comes before the acts: it stayed without gems, and showed older gear."""
        p, lists = {"image": "data:image/png;base64,eA=="}, (server.C.guide_gems, server.C.guide_gear)
        for act, final, older, name in ((3, None, True, "Act 3"), (6, None, True, "Act 6"), (7, None, False, "Endgame"), (7, None, True, "Endgame"), (7, "e-1", True, "“My bosses”")):
            with self.subTest(act=act, final=final, older=older):
                server.change_character({"act": act})
                status = server.tree.read(server.C.tree)
                status.update({"targets": {**status["targets"], "e-1": {"name": "My bosses", "nodes": {}}}, "final_target": final})
                server.write_json(server.C.tree, status)
                for file, there in zip(lists, ({"skills": [{"skill": "Old", "supports": []}]}, {"slots": [{"slot": "Belt", "item": "Old", "values": []}]})):
                    server.write_json(file, {"acts": {k: there for k in ("final", "e-1")} if older else {}})
                gems, gear = server.read_guide_gems(act, dict(p)), server.read_guide_gear(act, dict(p))
                self.assertEqual(([s["skill"] for s in server.guide_gems_for(act)[1]["skills"]], [s["item"] for s in server.guide_gear_for(act)["slots"]]), (["Entangle"], ["Headhunter"]))
                self.assertEqual([(x["read_in"]["name"], x["read_in"]["act"]) for x in (gems, gear)], [("My bosses", "e-1") if final else ("", server.tree.key_for_act(act))] * 2)
                for said in (f"Guide gems for {name} read in: Entangle", f"Guide gear for {name} read in (1 slots)"):
                    self.assertIn(said, server.read(server.C.history))


    def test_the_act_that_is_chosen_on_the_picture(self):
        """A picture of act 3, read in the endgame, took the place of your final target."""
        p = {"image": "data:image/png;base64,eA=="}
        for said, yours, key in ((3, 7, "3"), ("Act 2", 5, "2"), (None, 5, "5"), ("", 7, "final"), ("Endgame", 7, "final"), (9, 4, "4")):
            with self.subTest(said=said, yours=yours), mock.patch.dict(ANSWERS["is_gem_list"], act_in_picture=said), mock.patch.dict(ANSWERS["is_gear"], act_in_picture=said):
                server.change_character({"act": yours})
                self.assertEqual([f(yours, dict(p))["read_in"]["act"] for f in (server.read_guide_gems, server.read_guide_gear)], [key, key])


class Verdicts(unittest.TestCase):
    def test_old_and_new_answers(self):
        names = ["Storm Crown", "Murky Loop", "Pallid Robe", "Wobbling Belt"]
        new = "## Storm Crown\n**Equip**\n- besser\n\n**Craft**: Murky Loop (mit Essenz)\n\n**Discard:** Pallid Robe (zu schwach), Wobbling Belt"
        old = "## Storm Crown\n**Anlegen**\n- besser\n\n**Craften**: Murky Loop (mit Essenz)\n\n**Weg:** Pallid Robe (zu schwach), Wobbling Belt"
        for text in (new, old):
            self.assertEqual(ai.read_verdicts(text, names), dict(zip(names, ("Equip", "Craft", "Discard", "Discard"))))

    def test_other_ways_to_write_it(self):
        names = ["Storm Crown", "Murky Loop", "Pallid Robe"]
        for text, expected in (("**Storm Crown: Equip**\n- better\n\n**Item 2: Murky Loop: Keep** (later)", ("Equip", "Keep", None)),
                               ("**Discard:**\n- **Murky Loop, Pallid Robe:** both cost Life", (None, "Discard", "Discard")),
                               ("**Discard:**\n- **Murky Loop** and **Pallid Robe**: both cost Life", (None, "Discard", "Discard")),
                               ("**Discard:** none has sockets\n- **Item 2, Murky Loop:** no Life\n- **Item 3, Pallid Robe:** costs Life", (None, "Discard", "Discard")),
                               ("**Discard:**\n- Worse than the Murky Loop, Pallid Robe: no", (None, None, None)),
                               ("### Storm Crown\n**Keep**\n\n**Discard:** all the others, none has sockets", ("Keep", "Discard", "Discard")),
                               ("Storm Crown: keep in mind that it needs Dex\n- Discard nothing", (None, None, None)),
                               ("### Storm Crown\n**Keep in mind:** it needs 60 Dexterity\n- **Equip** it at level 40", ("Equip", None, None)),
                               ("### Storm Crown\n**Equip** (instead of Murky Loop)", ("Equip", None, None)),
                               ("### Item 1: Storm Crown (Helmet)\n**Equip**, but only together with Murky Loop\n- better", ("Equip", None, None)),
                               ("### Storm Crown\n**Discard:** Murky Loop, Pallid Robe", (None, "Discard", "Discard")),
                               ("### Storm Crown\n**Keep**\n- good\n\n**Discard:**\n- **Rings:** Murky Loop (weak, unlike Storm Crown)\n- **Body armour:** Old Rag (white), Pallid Robe (costs Life)", ("Keep", "Discard", "Discard")),
                               ("**Discard:** all three. None has sockets.\n\nClosest calls:\n- **Storm Crown** and **Murky Loop**: too little Life", ("Discard",) * 3),
                               ("**Discard:** all 3 (none has sockets)\n\nClosest calls:\n- **Storm Crown**: too little Life", ("Discard",) * 3),
                               ("**Discard:** all two. None has sockets.\n\nClosest calls:\n- **Storm Crown**: too little Life", (None, "Discard", "Discard")),
                               ("**Discard:**\n- **Rings:** worse than Murky Loop", (None, None, None)),
                               ("**Discard:** nothing\n- **Rings:** Murky Loop", (None, None, None)),
                               ("### Storm Crown\n**Keep:**\n- **Alternatives:** Murky Loop, Pallid Robe", ("Keep", None, None))):
            self.assertEqual(tuple(ai.read_verdicts(text, names).values()), expected, text)

    def test_all_others_are_not_the_ones_with_an_unclear_verdict(self):
        """If something is said about an item, but the app cannot read the verdict, it shows none. “Discard” would be wrong for the best find."""
        names = ["Storm Crown", "Murky Loop", "Old Rag"]
        for text, verdict in (("The clear winner is **Storm Crown** — put it on immediately.\n\n**Discard:** everything else", None),
                              ("Top find: Storm Crown (put it on right now).\n\n**Discard:** all others", None),
                              ("- **Storm Crown** — your best helmet so far\n\n**Discard:** all others", None),
                              ("| Helmet | Storm Crown | +72 Life | put it on |\n\n**Discard:** all others", None),
                              ("### Storm Crown\nMore Life than your helmet.\n\n**Discard** all others.", None),
                              ("### Storm Crown\n**Equip**\n- Murky Loop is weaker here\n\n**Discard** everything else.", "Equip"),
                              ("**Storm Crown**: **Equip**\n- better than the Murky Loop\n\n**Discard:** all others", "Equip"),
                              ("Storm Crown is your best find.\n**Discard** everything else.", None)):
            with self.subTest(text):
                self.assertEqual(ai.read_verdicts(text, names), dict(zip(names, (verdict, "Discard", "Discard"))))
        for text, expected in (("### Storm Crown\n**Equip**\n\n---\nMurky Loop is nice, too.\n\n**Discard:** all others", ("Equip", None, "Discard")),
                               ("**Storm Crown**: **Equip**\n\n**Discard:** all others. Murky Loop is the weakest.", ("Equip", "Discard", "Discard")),
                               ("- **Equip**\n  - Storm Crown: +72 Life\n- **Discard**\n  - Murky Loop: no Life\n  - Old Rag: weak", ("Equip", "Discard", "Discard")),
                               ("**Storm Crown**\n**Discard:** all three suffixes are weak", ("Discard", None, None)),
                               ("Storm Crown gives more Life.\n\n**Discard:** the rest", (None, None, None)),
                               ("**Storm Crown**\n- +72 Life\n\n**Discard:** the rest", (None, None, None))):
            with self.subTest(text):
                self.assertEqual(tuple(ai.read_verdicts(text, names).values()), expected)

    def test_a_tip_below_all_others(self):
        """The AI is asked to say what is worth salvaging. The item is one of the others all the same, unless the tip says something else about it"""
        a, b, c = names = ["Storm Crown", "Murky Loop", "Old Rag"]
        for tip, want in ((f"\nSalvage the {b}, it has quality.", "Discard"), (f"- {b} has a socket: salvage it", "Discard"), (f"\n**Next steps:** put on {a} instead of {b}.", "Discard"),
                          (f"\nDen {b} zerlegen, er hat einen Sockel.", "Discard"), (f"\nKeep the {b} for act 4, it may fit then.", None), (f"\nHebe den {b} auf. Er passt später: Aufheben.", None)):
            self.assertEqual(ai.read_verdicts(f"### {a}\n**Equip**\n- +72 Life\n\n**Discard:** all others\n{tip}", names), {a: "Equip", b: want, c: "Discard"}, tip)

    def test_a_tip_to_keep_it_below_all_others(self):
        """“Stash the Murky Loop for Act 4” contradicts “**Discard:** all others”: no verdict is better than “Discard” for an item you should keep"""
        a, b, c = names = ["Storm Crown", "Murky Loop", "Doom Hold"]
        for tip, want in ((f"Stash the {b} for Act 4.", None), (f"Hold on to the {b} until level 45.", None), (f"But do not sell the {b} yet, you need its Cold Resistance.", None),
                          (f"- {b}: keep it until level 45", None), (f"Den {b} solltest du für Akt 4 behalten.", None), (f"Verkauf den {b} noch nicht.", None),
                          (f"Garde le {b} au lieu de le vendre.", None), (f"No vendas el {b}.", None), (f"Guarde o {b} para o ato 4.", None), (f"Не продавай {b}.", None),
                          (f"{b} は売らないでください。", None), (f"{b}은 팔지 마세요.", None), (f"不要賣 {b}。", None), (f"อย่าขาย {b}", None), (f"{b}'u sakla.", None),
                          (f"You could salvage the {b}, it has quality.", "Discard"), (f"{b} (salvage, it has a socket)", "Discard"), (f"- {b}: no Life", "Discard"),
                          (f"Verkaufe den {b} beim Händler.", "Discard"), (f"Vends le {b}.", "Discard"), (f"Vende el {b}.", "Discard"), (f"Venda o {b}.", "Discard"), (f"Продай {b}.", "Discard"),
                          (f"{b} は分解しましょう。", "Discard"), (f"{b}은 분해하세요.", "Discard"), (f"拆解 {b}。", "Discard"), (f"ขาย {b}", "Discard"), (f"{b}'u parçala.", "Discard")):
            text = f"### {a}\n**Equip**\n- +72 Life\n\n**Discard:** all others\n\n{tip}"
            self.assertEqual(ai.read_verdicts(text, names), {a: "Equip", b: want, c: "Discard"}, text)
        text = f"### {a}\n**Equip**\n\n**Discard:** all others\n\nSalvage the {c}, it has quality."
        self.assertEqual(ai.read_verdicts(text, names)[c], "Discard", "the “Hold” in its name does not count")

    def test_a_verdict_on_something_else(self):
        """“**Keep** your old ring” in the section of an item, or one that does not hold: “not worth a **Buy**”."""
        names = ["Storm Crown", "Murky Loop"]
        for text, expected in (("### Storm Crown\n**Equip** – Murky Loop is weaker here\n\n**Discard:** all others", ("Equip", "Discard")),
                               ("### Storm Crown\nNot an upgrade now, but **Keep** it for act 5.\n- **Craft** it later", ("Keep", None)),
                               ("### Storm Crown\nWorse than yours, not worth a **Buy**.", (None, None)),
                               ("### Storm Crown\nDon't **discard** it yet.", (None, None)),
                               ("### Murky Loop\n- weaker\n- **Equip** the Storm Crown instead", ("Equip", None)),
                               ("### Storm Crown\n- weaker\n\n**Keep** your current helmet.", (None, None)),
                               ("### Storm Crown\n- weaker\n- **Keep** Doom Hold", (None, None)),
                               ("### Storm Crown\n- weaker\n\n**Keep:** Doom Hold (spare for act 4)", (None, None)),
                               ("### Storm Crown\n- +72 Life\n- Old helmet: Discard", (None, None)),
                               ("### Storm Crown\n- Old helmet: Discard\n- +72 Life", (None, None)),
                               ("### Storm Crown\n- later **Craft** it with a Regal Orb\n\n---\n**Keep:** Storm Crown", ("Keep", None)),
                               ("I would not **Buy** Storm Crown.", (None, None)),
                               ("Storm Crown is your best find.\n**Discard** Murky Loop.", (None, "Discard")),
                               ("Storm Crown is better, so **Discard** Murky Loop.", (None, "Discard")),
                               ("Murky Loop is weaker than Storm Crown.\n**Equip** the first one.", (None, None)),
                               ("| Storm Crown | +72 Life |\n| Murky Loop | +10 Life |\n\n**Equip** the first one.", (None, None)),
                               ("**Murky Loop**\n**Discard:** Storm Crown is better in every way", (None, "Discard")),
                               ("**Storm Crown**\n**Discard:** Murky Loop is better in every way", ("Discard", None)),
                               ("Storm Crown is your best find.\nMurky Loop is weaker.\n**Discard** it.", (None, "Discard")),
                               ("### Storm Crown\n- **Craft** it later with a Regal Orb\n- +72 Life\n\n**Verdict:** Equip", ("Equip", None)),
                               ("### Storm Crown\n**Equip**\n- then **Discard** Murky Loop\n\n**Keep** – Murky Loop (spare for act 4)", ("Equip", "Keep")),
                               ("- Storm Crown is your best find\n**Discard** your old helmet", (None, None)),
                               ("Storm Crown **Equip**, Murky Loop **Discard**.", ("Equip", None)),
                               ("### Storm Crown\n- one free suffix\n- **Craft** Greater Essence of Ice", ("Craft", None)),
                               ("### Storm Crown\n**Discard:** Murky Loop is better in every way", ("Discard", None))):
            with self.subTest(text):
                self.assertEqual(tuple(ai.read_verdicts(text, names).values()), expected)

    def test_forms_of_an_answer(self):
        """The AI is asked for headings with the verdict below. It does not always do that."""
        names = ["Storm Crown", "Murky Loop"]
        for text in ("- **Storm Crown:** Equip – +72 Life\n- **Murky Loop:** Discard – no Life", "- **Storm Crown: Equip.** +72 Life\n- **Murky Loop: Discard.** no Life",
                     "- **Storm Crown**\n  - **Equip**\n  - +72 Life\n- **Murky Loop**\n  - **Discard**", "**Storm Crown – Iron Hat**\n**Equip**\n\n**Murky Loop – Ring**\n**Discard**",
                     "1. **Storm Crown** – Helmet\n   **Equip** – +72 Life\n2. **Murky Loop** – Ring\n   **Discard** – no Life", "1. Storm Crown: **Equip**\n2. Murky Loop: **Discard**",
                     "Storm Crown is clearly better than your helmet.\n**Equip** it right away.\n\n**Discard:** Murky Loop", "**Equip** Storm Crown, **Discard** Murky Loop.",
                     "In short: **Equip** Storm Crown right away, **Discard** Murky Loop.", "### Storm Crown\n*Helmet · from the vendor*\n**Equip:** +72 Life\n\n### Murky Loop\n*Ring*\n**Discard:** no Life",
                     "# Storm Crown\n---\n**Equip**\n\n# Murky Loop\n---\n**Discard**", "### Old Cap → Storm Crown\n**Equip**\n\n**Discard:** Murky Loop", "### **Equip now:** Storm Crown\n- +72 Life\n\n### **Discard:** Murky Loop",
                     "### Storm Crown\n**Verdict: Equip**\n- +72 Life\n\n### Murky Loop\n**Verdict:** Discard", "### Storm Crown\nEquip – +72 Life\n\n### Murky Loop\nDiscard",
                     "### Storm Crown\n- +72 Life\n- Fire at 75%\n\n**Verdict:** Equip\n\n### Murky Loop\n- no Life\n\nVerdict: Discard", "**Storm Crown** (Helmet) → Equip\n**Murky Loop** (Ring) → Discard",
                     "## Storm Crown\n### Equip\n- +72 Life\n\n## Murky Loop\n### Verdict: Discard\n- no Life", "### Storm Crown\n#### Verdict\nEquip\n#### Reasons\n- +72 Life\n\n### Murky Loop\n#### Verdict\nDiscard",
                     "**Storm Crown** gives +72 Life, so **Equip** it.\n**Murky Loop** has no Life: **Discard**",
                     "### Storm Crown\n- Equip – +72 Life\n\n**Murky Loop** has no Life – **Discard**", "### Storm Crown\n- not only more Life → **Equip**\n\n### Murky Loop\nno Life — **Discard**", "### Storm Crown\n**Equip** your new helmet right away\n\n**Murky Loop** (Ring)\n**Discard:** no Life"):
            with self.subTest(text):
                self.assertEqual(tuple(ai.read_verdicts(text, names).values()), ("Equip", "Discard"))

    def test_forms_of_a_list_of_names(self):
        names = ["Storm Crown", "Murky Loop", "Old Rag"]
        for line in ("*   **Discard:** Murky Loop, Old Rag", "3. **Discard**: Murky Loop, Old Rag", "🗑️ **Discard:** Murky Loop, Old Rag", "- **Discard** → Murky Loop, Old Rag", "**Discard:** Murky Loop & Old Rag",
                     "**Discard:** Murky Loop et Old Rag", "**Discard:** Murky Loop y Old Rag", "**Discard:** Murky Loop и Old Rag", "**Discard:** Murky Loop、Old Rag", "**Discard:** Murky Loop，Old Rag",
                     "**Discard:**\n1. Murky Loop: weak\n2. Old Rag: no Life", "**Discard:** Murky Loop, Old Rag. Storm Crown is your only upgrade.", "**Discard** – Murky Loop, Old Rag",
                     "**Discard:**\n\n- Murky Loop: weak\n  and no Life\n- Old Rag: no Life", "**Discard:** none has sockets\n- **Murky Loop** and **Old Rag**: weak"):
            with self.subTest(line):
                self.assertEqual(ai.read_verdicts(f"### Storm Crown\n- +72 Life\n\n{line}", names), dict(zip(names, (None, "Discard", "Discard"))))
        for text in ("**Equip:**\n1. Storm Crown: +72 Life\n\n**Discard:**\n1. Murky Loop: weak\n2. Old Rag: no Life", "**Discard:** Murky Loop, Old Rag, **Equip:** Doom Hold, Storm Crown"):
            self.assertEqual(tuple(ai.read_verdicts(text, names).values()), ("Equip", "Discard", "Discard"), text)

    def test_long_answers_take_no_time(self):
        """A search that starts anew at every sign or line takes minutes. An answer of double length must not take much more than double the time, however busy the PC is."""
        def seconds(text: str) -> float:
            start = time.process_time()
            ai.read_verdicts(text, ["Storm Crown", "Murky Loop"])
            return time.process_time() - start
        for begin, piece, times, end in (("- Storm Crown -", " ", 10000, "x"), ("### ", "A", 10000, " Storm Crown\n**Equip**"), ("### (", "a", 10000, ") Storm Crown\n**Equip**"), ("### Storm Crown\n", "**Equip ", 5000, ""),
                                         ("**Discard:**\n", "- Storm Crown\n", 2500, ""), ("", "Storm Crown is weak\n", 3000, ""), ("**Discard:** nothing\n", "- Storm Crown is weak\n", 4500, ""),
                                         ("**Equip:**\n- Storm Crown\n\n", "**Keep:**\n- Blackheart\n\n", 12, "**Discard:**"), ("**Equip:**\n- Storm Crown\n- Blackheart", " ", 5000, "|\n\n**Discard:**"),
                                         # small models sometimes write the same sign until they are stopped
                                         ("### ", "-", 8000, "\n**Equip**\n\n### Storm Crown\n**Keep**"), ("### Storm Crown\n**Equip**\n", ".", 8000, "\nMurky Loop"), ("### Storm Crown\n**Equip", " ", 10000, "**\n- Murky Loop is worse")):
            one, two = (seconds(begin + piece * n + end) for n in (times, 2 * times))
            self.assertLess(two, 3 * one + .3, f"{begin}{piece} × {times}: {one:.2f} s, twice as many: {two:.2f} s")

    def test_a_remark_below_a_verdict(self):
        """A line that only begins with the name of another item is not part of the list. The first one is a real answer: the app showed the kept ring as “Discard”."""
        names = ["Storm Crown", "Murky Loop"]
        for text, expected in (("**Discard:** Storm Crown (don't buy it)\n\n- Murky Loop stays the better ring in your stash. It still stays there for now.", ("Discard", None)),
                               ("**Equip:** Storm Crown\n- Murky Loop can go then", ("Equip", None)),
                               ("**Discard:** nothing\n- Murky Loop stays in the stash", (None, None)),
                               ("**Discard:**\n- Murky Loop is weaker than what you wear", (None, "Discard")),
                               ("**Discard:** Storm Crown (weak)\n- Murky Loop: keep it in your stash", ("Discard", None)),
                               ("**Discard:** none has sockets\n- **Murky Loop** (weak)", (None, "Discard")),
                               ("**Discard:** none has sockets\n- **Murky Loop** and **Old Rag**: weak", (None, "Discard")),
                               ("**Discard:** どれもソケットなし\n- Murky Loop（弱い）", (None, "Discard"))):
            self.assertEqual(tuple(ai.read_verdicts(text, names).values()), expected, text)

    def test_a_reason_below_an_item_nobody_has_asked_about(self):
        """The app only knows the names of the items it has asked about. Below the verdict on another one, like the helmet you wear, they are compared with it."""
        a, b = names = ["Storm Crown", "Murky Loop"]
        for text in (f"### Old Cap\n**Keep.** {b} is better for now.", f"### 2. Attuned Wand (worn)\n**Equip.** {b} has less Life.\n- +20% Fire Resistance", f"**Attuned Wand** (worn)\n**Equip.** {b} has less Life.",
                     f"**Buy: Old Cap**\n- {b} is no replacement", f"**Equip: Old Cap** (Helmet)\n\n- {b}: less Life", f"**Keep Old Cap**\n- {b} has less Life", f"### Old Cap\n**Keep** – {b} is better for now"):
            for end, expected in (("", (None,)), ("\n\n**Discard:** all others", (None, "Discard")), (f"\n\n**Discard: {b}**", ("Discard",))):
                got = ai.read_verdicts(f"### {a}\n**Equip**\n- +72 Life\n\n{text}{end}", names)
                self.assertTrue(got[a] == "Equip" and got[b] in expected, f"{got} {text}{end}")
        self.assertEqual(ai.read_verdicts(f"### Summary\n**Equip** {a} right away.", names), {a: "Equip", b: None})
        for text, expected in ((f"**Hassgesang** – Stiefel\n**Anlegen**\n{b} hat weniger Leben.\n\n**{a}** – Helm\n**Anlegen**", ("Equip", None)), (f"### Old Cap: {b} is better for now\n**Discard**", (None, None)),
                               (f"### Discard: Old Cap, {b}\n- no Life", (None, "Discard")), (f"### Discard: Old Cap and {b}\n- no Life", (None, "Discard")), (f"### Helmet: {b}\n**Discard**", (None, "Discard"))):
            self.assertEqual(tuple(ai.read_verdicts(text, names).values()), expected, text)

    def test_reasons_that_name_another_item(self):
        """The verdict belongs to the item above it, also if its name is only bold or a line stands between them. A reason below it that begins with the name of
        another item gave that one the same verdict."""
        names = ["Storm Crown", "Murky Loop"]
        for head in ("**Storm Crown**", "### Storm Crown\n*Helmet · Level 40*", "### Storm Crown\nMuch more Life than your helmet.", "### Storm Crown\n*Murky Loop is the weaker one*"):
            for end, expected in (("", None), ("\n\n**Discard:** Murky Loop (no Life)", "Discard"), ("\n\n**Discard:**\n- Murky Loop: no Life", "Discard")):
                text = f"{head}\n**Keep**\n- Murky Loop has more Cold Resistance{end}"
                self.assertEqual(tuple(ai.read_verdicts(text, names).values()), ("Keep", expected), text)
        text = "### Storm Crown\nGood values, no free suffix.\n\n**Keep:**\n- Murky Loop: for the next act"  # with a colon it is the heading of a list
        self.assertEqual(ai.read_verdicts(text, names)["Murky Loop"], "Keep")

    def test_a_sentence_below_a_verdict_with_a_name(self):
        names = ["Storm Crown", "Murky Loop"]
        for text in ("**Buy: Storm Crown**\nMurky Loop has less Life.", "**Buy: Storm Crown**\nMurky Loop has less Life.\n\n**Discard:** Murky Loop"):
            self.assertEqual(tuple(ai.read_verdicts(text, names).values()), ("Buy", "Discard" if "Discard" in text else None), text)
        self.assertEqual(tuple(ai.read_verdicts("**Discard (salvage):**\nStorm Crown, Murky Loop", names).values()), ("Discard", "Discard"))

    def test_a_word_behind_the_last_name_of_a_list(self):
        """“**Discard:** Murky Loop, Old Rag and Doom Hold have no Life”: the last one had no verdict, because in “Murky Loop, Doom Hold is better” it is part of the reason"""
        a, b, c = names = ["Murky Loop", "Old Rag", "Doom Hold"]
        for text in (f"**Discard:** {a}, {b} and {c} have no Life.", f"**Discard:** {a}, {b}, {c} have no Life.", f"**Discard:** {a}, {b} and {c} for lack of Life", f"**Discard:** {a}, {b}, {c} – all weak", f"**Discard:** {a}, {b}, {c} as well",
                     f"**Weg:** {a}, {b} und {c} taugen nichts", f"**Weg:** {a}, {b}, {c} haben kein Leben", f"**Jeter :** {a}, {b} et {c} sont faibles", f"**Descartar:** {a}, {b} y {c} no tienen Vida",
                     f"**Descartar:** {a}, {b} e {c} são fracos", f"**Выбросить:** {a}, {b} и {c} слабые", f"**破棄：** {a}、{b}と{c}は弱い", f"**丟棄：** {a}、{b}、{c}都太弱", f"**버리기:** {a}, {b}, {c} 모두 약함"):
            self.assertEqual(ai.read_verdicts(text, names), dict.fromkeys(names, "Discard"), text)
        for text in (f"**Discard:** {a}, {c} is better", f"**Discard:** {a} (weak), {c} has more Life", f"**Weg:** {a}, {c} ist besser"):
            self.assertEqual(ai.read_verdicts(text, names), {a: "Discard", b: None, c: None}, text)

    def test_a_reason_behind_a_name_in_a_list(self):
        """“- Doom Hold: Hate Song is better” gave Hate Song the verdict of the list, although its own one stands above"""
        names = ["Doom Hold", "Hate Song", "Old Rag"]
        for reason, sign in itertools.product(("Hate Song is better", "no Life, Hate Song is better", "**Hate Song** is better"), (": ", " – ", " - ", " — ", " → ")):
            answer = f"**Craft: Hate Song**\n\n**Discard:**\n- Doom Hold{sign}{reason}\n- Old Rag{sign}no Life"
            self.assertEqual(ai.read_verdicts(answer, names), {"Doom Hold": "Discard", "Hate Song": "Craft", "Old Rag": "Discard"}, reason + sign)
        self.assertEqual(ai.read_verdicts("**Craft: Hate Song**\n\n**Discard:**\n- Doom Hold, no Life, Hate Song is better\n- Old Rag, no Life", names)["Hate Song"], "Craft")
        for several in ("- Doom Hold, Hate Song: both are weak\n- Old Rag", "- Doom Hold, **Hate Song** and Old Rag", "- Doom Hold; Hate Song; and Old Rag – no Life"):
            self.assertEqual(ai.read_verdicts(f"**Discard:**\n{several}", names), dict.fromkeys(names, "Discard"), several)

    def test_a_reason_with_a_name_behind_a_comma(self):
        """“**Discard:** Murky Loop – no Life, Storm Crown is better” is about the first one only. The app showed the better one as “Discard”, too."""
        a, b = names = ["Storm Crown", "Murky Loop"]
        for text, expected in ((f"**Discard:** {b} – no Life, {a} is better\n\n**Craft:** {a} – one free suffix", ("Craft", "Discard")),
                               (f"**Discard:**\n{b} – no Life, {a} is better", (None, "Discard")),
                               (f"**Weg:** {b}: kein Leben, {a} ist besser", (None, "Discard")),
                               (f"**Discard:** {b}, no Life; {a} has more", (None, "Discard")),
                               (f"**Discard:** {b} – no Life, {a} – white", ("Discard", "Discard")),
                               (f"**Discard:** {b}, {a} (weak)", ("Discard", "Discard")),
                               (f"**Discard:** {b} (weak), {a}, both without sockets", ("Discard", "Discard")),
                               (f"**Weg:** {b} und **{a}**", ("Discard", "Discard")),
                               (f"**丟棄：** {b}、{a}。", ("Discard", "Discard"))):
            self.assertEqual(tuple(ai.read_verdicts(text, names).values()), expected, text)

    def test_verdicts_in_capital_letters(self):
        for verdict, own in (("Buy", "SATIN AL"), ("Discard", "ÇÖPE AT"), ("Equip", "ÉQUIPER"), ("Buy", "КУПИТЬ"), ("Keep", "KEEP"), ("Equip", "EQUİP"), ("Discard", "DİSCARD")):
            self.assertEqual(ai.read_verdicts(f"### Storm Crown\n**{own}**", ["Storm Crown"]), {"Storm Crown": verdict})

    def test_a_list_below_a_verdict_with_a_reason(self):
        """The heading says why, the lines below it belong to it: after a colon, and with every sign or “and” behind the name."""
        names = ["Storm Crown", "Murky Loop"]
        for text in ("**Discard** – no sockets and no quality:\n- Murky Loop is weaker than your ring", "**Weg:** keiner hat Sockel:\n- **Murky Loop** hat keine Resistenzen",
                     "**Discard:** none has sockets\n- **Murky Loop** → weaker than your ring", "**Discard:** none has sockets\n- Murky Loop [ring]: weaker",
                     "**Discard:** aucun n’a de châsse\n- **Murky Loop** et **Old Rag** : faibles", "**Discard:** ninguno tiene engarces\n- **Murky Loop** y **Old Rag**: débiles",
                     "**Discard:** nenhum tem encaixes\n- **Murky Loop** e **Old Rag**: fracos", "**Discard:** ни у одного нет гнёзд\n- **Murky Loop** и **Old Rag**: слабые",
                     "**Discard:** hiçbirinde yuva yok\n- **Murky Loop** ve **Old Rag**: zayıf", "**Discard:** ไม่มีซ็อกเก็ต\n- **Murky Loop** และ **Old Rag**: อ่อน",
                     "**Discard:** どれもソケットなし\n- **Murky Loop**と**Old Rag**：弱い", "**Discard:** 소켓 없음\n- **Murky Loop**와 **Old Rag**: 약함", "**Discard:** 都沒有插槽\n- **Murky Loop** 和 **Old Rag**：太弱"):
            self.assertEqual(tuple(ai.read_verdicts(text, names).values()), (None, "Discard"), text)
        for text, expected in (("**Equip** Storm Crown:\n- Murky Loop is weaker", ("Equip", None)), ("**Discard:** nothing\n- **Murky Loop** stays in the stash", (None, None)),
                               ("**Discard:** Storm Crown (weak)\n- Murky Loop's resistances are better, it stays", ("Discard", None))):
            self.assertEqual(tuple(ai.read_verdicts(text, names).values()), expected, text)

    def test_reasons_further_in_below_a_name_in_a_list(self):
        """“- Thorny Cap is better” below “- **Market Boots**” is a reason, not the next item of the list"""
        a, b = names = ["Storm Crown", "Murky Loop"]
        for text, expected in ((f"**Discard:**\n1. **{b}**\n  - white\n  - {a} is better\n\n**Equip:**\n1. **{a}**\n  - {b} is weaker", ("Equip", "Discard")),
                               (f"**Keep:**\n- {b}\n  - for Act 4\n  - {a}: more Life\n\n**Equip:**\n- {a}\n  - more Life", ("Equip", "Keep")),
                               (f"**Weg:**\n- **{b}**\n    - **{a}** ist besser", (None, "Discard")),
                               (f"**Discard:**\n- **Rings:**\n  - {a}: weak\n  - {b}: weak", ("Discard", "Discard"))):  # below the kind of item they are names
            self.assertEqual(tuple(ai.read_verdicts(text, names).values()), expected, text)

    def test_lists_with_wide_signs(self):
        """In Chinese and Japanese an AI writes “：”, “、” and “（）”. An item in such brackets got the verdict of the one in front of them, and a list sorted by
        the kind of item was only read with “:” and “,”."""
        names = ["末日之握", "混濁之環", "海怪念珠"]
        for answer in ("**Discard:**\n- **戒指:** 混濁之環 (太弱), 海怪念珠\n- **手套:** 末日之握", "**Discard：**\n- **戒指：** 混濁之環（太弱）、海怪念珠\n- **手套：** 末日之握", "**丟棄**：\n- **戒指**：混濁之環，海怪念珠。\n- **手套**：末日之握",
                       "**丟棄：**\n- **混濁之環、海怪念珠：** 兩件都太弱\n- 末日之握：沒有生命"):
            self.assertEqual(ai.read_verdicts(answer, names), dict.fromkeys(names, "Discard"), answer)
        for answer in ("**丟棄：** 混濁之環（太弱、末日之握 比較好）、海怪念珠", "**Discard:** 混濁之環 (太弱, 末日之握 比較好), 海怪念珠"):
            self.assertEqual(ai.read_verdicts(answer, names), {"末日之握": None, "混濁之環": "Discard", "海怪念珠": "Discard"}, answer)
        self.assertEqual(ai.read_verdicts("**末日之握**（手套）→ 裝備\n混濁之環（丟棄）", names), {"末日之握": "Equip", "混濁之環": "Discard", "海怪念珠": None})
        self.assertEqual(ai.read_verdicts("### 末日之握\n**製作**\n- **其他：** 混濁之環、海怪念珠", names), {"末日之握": "Craft", "混濁之環": None, "海怪念珠": None}, "a reason, no list")

    def test_wide_signs_right_behind_a_verdict(self):
        """A comma, a full stop or a colon as wide as a letter, as in Chinese and Japanese"""
        a, b, c = names = ["Storm Crown", "Murky Loop", "Old Rag"]
        for text, *want in ((f"### {a}\n**裝備**，{b}、{c} 可以丟掉。", "Equip", None, None), (f"### {a}\n生命較多。\n**裝備**。{b} 可以丟掉。", "Equip", None, None),
                            (f"### {b}\n比現在的戒指弱。\n**丟棄**，{a} 比較好", None, "Discard", None),
                            (f"**Item 1：{a}：Equip**\n\n**丟棄**\n- Item 2：{b}：太弱", "Equip", "Discard", None),
                            (f"### {a}\n**裝備**\n\n**Discard：** all others", "Equip", "Discard", "Discard")):
            self.assertEqual(list(ai.read_verdicts(text, names).values()), want, text)

    def test_names_in_brackets_behind_a_verdict(self):
        """Brackets with nothing but names say whom it is about, all others are a reason"""
        a, b, c = names = ["Storm Crown", "Murky Loop", "Old Rag"]
        for text, *want in ((f"**購入**（{a}）\n{b} はライフが少ない。", "Buy", None, None), (f"**Discard** ({b}, {c})\n{a} is your only upgrade", None, "Discard", "Discard"),
                            (f"**裝備**（{a}）\n- 生命 +72\n- {b}：比較弱", "Equip", None, None),
                            (f"### {a}\n**裝備**\n\n**保留**（{b}（以後用）、{c}（備用））\n\n**Discard:** all others", "Equip", "Keep", "Keep"),
                            (f"### {a}\n**Equip**\n- +72 Life\n\n**Keep (until {a} is crafted):**\n{b}\n\n**Discard:** all others", "Equip", "Keep", "Discard"),
                            (f"### {a}\n**Equip**\n- +72 Life\n\n**Discard (all worse than {a}):**\n{b}, {c}", "Equip", "Discard", "Discard"),
                            (f"**Buy ({a})**\n{b} is worse", "Buy", None, None),
                            (f"### {a}\n*兜・レベル40*\n**装備：**\n- **交換対象：** {b}\n- **ライフ：** +72", "Equip", None, None)):
            self.assertEqual(list(ai.read_verdicts(text, names).values()), want, text)

    def test_a_list_is_not_about_the_item_above_it(self):
        """The line above the list looks like the verdict of an item, but is about the ones in the list"""
        a, b, c = names = ["Storm Crown", "Murky Loop", "Old Rag"]
        keep = f"**Keep** (for later):\n- {b} (Cold Resistance for act 4)"
        for text, *want in ((f"### {a}\n**Craft**\n- one free suffix\n\n### Next steps for {a}\n1. Use a Regal Orb\n\n{keep}\n\n**Discard:** all others", "Craft", "Keep", "Discard"),
                            (f"### {a}\n**Craft**\n- one free suffix\n\n### Next steps for {a}\n1. Use a Regal Orb\n\n**Keep** (for later): {b}\n\n**Discard:** all others", "Craft", "Keep", "Discard"),
                            (f"### {a}\n- +72 Life\n- put it on now\n\n{keep}\n\n**Discard:** all others", None, "Keep", "Discard"),
                            (f"### {a}\n**Equip**\n{c} has less Life and no resistances.\n\n{keep}\n\n**Discard:** all others", "Equip", "Keep", "Discard"),
                            (f"### {a}\n**Craft**\n\n### Next steps for {a}\n1. Use a Regal Orb\n\n**Discard** (no sockets):\n- {b} (weak)\n- {c}", "Craft", "Discard", "Discard"),
                            (f"**{a}**\n**Craft** it\n{b} has less Life.\n\n**Keep** ({b}, {c})\n\n**Discard:** all others", "Craft", "Keep", "Keep"),
                            (f"### {a}\n**Equip**\n\n#### Crafting {a}\n- Regal Orb first\n\n**{b}** (Ring)\n**Buy**\n\n**Discard:** all others", "Equip", "Buy", "Discard")):
            self.assertEqual(list(ai.read_verdicts(text, names).values()), want, text)

    def test_the_verdict_in_the_line_below_a_name(self):
        """“1. **Storm Crown**” is like a heading, and its verdict is no list for the next number"""
        a, b, c = names = ["Storm Crown", "Murky Loop", "Old Rag"]
        for text, *want in ((f"1. **{a}**\n**Equip**\n- +72 Life\n\n2. **{b}**\n**Discard**\n- no Life", "Equip", "Discard", None),
                            (f"1. **{a}**\n**Equip – more Life**\n{b} has less Life.", "Equip", None, None),
                            (f"1. **{a}**\n\n**Equip**\n- +72 Life\n\n2. **{b}** (Ring)\n\n**Keep**\n\nFor later.\n\n3. {c}\n\nVerdict: **Discard**", "Equip", "Keep", "Discard"),
                            (f"1. **{a}**\n\n**Equip**\n\n2. **{b}**\n\n**Keep**\n\n3. **{c}**\n\n**Discard**", "Equip", "Keep", "Discard"),
                            (f"1. {a}\n2. {b}\n3. {c}\n\n**Equip**\n1. {a}\n\n**Discard**\n2. {b}\n3. {c}", "Equip", "Discard", "Discard"),
                            (f"**Equip:** this one\n1. {a}\n\n**Keep:** these two\n2. {b}\n3. {c}", "Equip", "Keep", "Keep"),
                            (f"**Equip:** this one\n1. {a}\n\n**Keep:** this one\n2. {b}\n\n**Discard:** this one\n3. {c}", "Equip", "Keep", "Discard"),
                            (f"**{a}**\n\n**Keep:** +72 Life\n\n2. {b} (Helmet)\n\n**Buy**\n\n3. {c}\n\n**Discard**", "Keep", "Buy", "Discard"),
                            (f"1. **{a}**\n\n**Craft**\n- {c} is weaker\n**Craft:** Regal Orb, Exalted Orb.\n\n2. **{b}**\n\n**Keep**\n\n3. **{c}**\n\n**Discard**", "Craft", "Keep", "Discard"),
                            (f"1. **{a}**\n\n**Equip**\n1. +72 Life\n2. {c} is weaker\n\n2. **{b}**\n\n**Keep**\n\n3. **{c}**\n\n**Discard**", "Equip", "Keep", "Discard"),
                            (f"**{a}**\n\n**Keep:** +72 Life\n\n**{b}** (Ring)\n\n**Craft:** one free suffix\n- {c} can go then\n\n**{c}**\n\n**Discard:** no Life", "Keep", "Craft", "Discard"),
                            (f"**{a}**\n\n**Keep:** for later\n- {b}\n- {c}", None, "Keep", "Keep"),
                            (f"### {a}\n*Helmet · Level 40*\n**Keep:**\n- {b}: weaker, but more Cold Resistance\n- **Alternatives:** {c}", "Keep", None, None),
                            (f"**{a}**\n結論：**裝備**\n\n**Discard:** all others", "Equip", "Discard", "Discard"),
                            (f"**Discard:**\n- {a}\n- {b}\n**Keep:**\n- {c}", "Discard", "Discard", "Keep"),
                            (f"**Keep: your old ring**\n{b} is worse in every value.", None, None, None)):
            self.assertEqual(list(ai.read_verdicts(text, names).values()), want, text)

    def test_a_sentence_about_another_item(self):
        """The crafting steps of an item stand below a sentence that begins with another name"""
        a, b, c = names = ["Storm Crown", "Murky Loop", "Old Rag"]
        for text, *want in ((f"### {a}\n**Craft**\n{b} has less Life.\n- **Craft:** Regal Orb, then Exalted Orb\n\n**Discard:** {b} (no Life), {c}", "Craft", "Discard", "Discard"),
                            (f"### {a}\n**Equip**\n→ {b} can go\n- **Craft:** Regal Orb later\n\n**Discard:** {b}, {c}", "Equip", "Discard", "Discard"),
                            (f"### {a}\n**Craft**\n**{b}** (Ring) is no help here.\n- **Craft:** Regal Orb", "Craft", None, None),
                            (f"### {a}\n**Craft**\n{b}: less Life than it.\n- **Craft:** Regal Orb, then Exalted Orb\n\n**Discard:** {b}", "Craft", "Discard", None),
                            (f"### {a}\n- +72 Life\n- **Craft:** Regal Orb, then Exalted Orb\n\n**Equip** – better in every value\n\n**Discard:** {b}", "Equip", "Discard", None),
                            (f"**{a}**\n**Craft**\n{b} has less Life.\n- **Craft:** Regal Orb, then Exalted Orb\n\n**Discard:** {b}", "Craft", "Discard", None),
                            (f"### {a}\n**Equip**\n- +72 Life\n\n**{b}** (Ring)\n**Keep**\n\n**{c}** – Belt\n**Discard** – no Life", "Equip", "Keep", "Discard"),
                            (f"### {a}\n**Equip**\n\n---\n{b} is your best ring:\n**Buy**", "Equip", "Buy", None)):
            self.assertEqual(list(ai.read_verdicts(text, names).values()), want, text)

    def test_the_list_at_the_end_is_not_about_the_reason_above_it(self):
        """A reason can begin with the name of another item. The list behind it then went to that item, and nobody on the list had a verdict"""
        names = ["Storm Crown", "Doom Hold", "Murky Loop", "Old Rag"]
        for end in ("**Discard:** Murky Loop, Old Rag", "**Discard** (no Life): Murky Loop, Old Rag", "**Discard**（no Life）：Murky Loop、Old Rag"):
            answer = f"### Storm Crown\n**Craft**\nDoom Hold is replaced by it.\nLightning Resistance falls to 44%.\n\n{end}"
            self.assertEqual(ai.read_verdicts(answer, names), {"Storm Crown": "Craft", "Doom Hold": None, "Murky Loop": "Discard", "Old Rag": "Discard"}, end)
        self.assertEqual(ai.read_verdicts("Doom Hold\n**Discard** (no Life): two better rings", names)["Doom Hold"], "Discard", "its own verdict")

    def test_a_name_alone_with_its_verdict_below(self):
        """“1. **Storm Crown** – Helmet” with “**Equip**” in the next line is like a heading. If one name of the list is missed, all others get the verdict of the
        item before them."""
        a, b, c = names = ["Storm Crown", "Murky Loop", "Old Rag"]
        for one, two in (("1. **{}** – Helmet", "\n**{}**\n- +72 Life\n\n"), ("**{}** (Ring 1)", "\n\n**{}**\n\n"), ("- **{}**", "\n\n**{}**\n- +72 Life\n\n"), ("**{}** – Body Armour", "\n\n→ **{}**\n+72 Life\n\n"),
                         ("1. {}", "\n\n**{}:** +72 Life\n\n"), ("### {}", "\n**{}**\n- +72 Life\n\n"), ("**{}:** Helmet", "\n**{}** – +72 Life\n\n"), ("2) **{}**", "\nVerdict: **{}**\n\n")):
            for end, last in (("", None), ("**Discard:** " + c, "Discard"), (f"### Discard\n- {c} (weak)", "Discard"), (f"**Ranking:**\n1. {b}\n2. {a}\n3. {c}", None), ("**Keep:** Old Cap (cold resistance for Act 4)", None)):
                text = (one.format(a) + two.format("Equip") + one.format(b) + two.format("Buy") + end).strip()
                self.assertEqual(ai.read_verdicts(text, names), {a: "Equip", b: "Buy", c: last}, text)

    def test_names_alone_in_a_list(self):
        """Below a verdict they are its list, whatever comes behind the list. In a ranking they say nothing."""
        a, b, c = names = ["Storm Crown", "Murky Loop", "Old Rag"]
        for text, expected in ((f"**Discard:**\n1. {a}\n2. {b}\n\n**Keep:** Old Cap (cold resistance for Act 4)", ("Discard", "Discard", None)),
                               (f"**Craft**\n1. {b}\n2. {a}\n\n**Discard**\n3. {c}", ("Craft", "Craft", "Discard")),
                               (f"**Ranking:**\n1. {a}\n2. {b}\n3. {c}\n\n**Keep:** Old Cap (spare)", (None, None, None)),
                               (f"**Use this:**\n1. {a}\n\n**Discard:**\n2. {b}\n3. {c}", (None, "Discard", "Discard")),
                               (f"### Discard\n- {a} (weak)\n- {b}: no Life\n\n### Buy\n- {c}", ("Discard", "Discard", "Buy")),
                               (f"- {a}: weak\n\n**Discard:**\n- {b}\n- {c}", (None, "Discard", "Discard")),
                               (f"### {a}\n- With more Life it would be a **Buy**\n\n**Keep**\n\n**{b}**\n\n**Equip:** +72 Life", ("Keep", "Equip", None))):
            self.assertEqual(tuple(ai.read_verdicts(text, names).values()), expected, text)

    def test_lists_and_sections_in_any_order(self):
        """“**Discard:**” with two items below it, and then “**Storm Crown**” with “**Equip**” below the name: the crown went into the list, and the loop behind it got
        the “Equip”."""
        a, b, c, d = names = ["Storm Crown", "Murky Loop", "Old Rag", "Doom Hold"]
        lists = (f"**Discard:**\n- {c} (no Life)\n- {d} (weak)", f"**Discard:** {c} (no Life), {d} (weak)", f"### Discard\n- {c}: no Life\n- {d}: weak", f"**Discard**\n\n1. {c}\n2. {d}",
                 f"**Discard:**\n{c} – no Life, no resistances\n{d} – weak", f"Discard:\n\n- **{c}** – no Life, no resistances\n- **{d}** – weak")
        for at_first, name, below, reasons in itertools.product(lists, ("### {}", "**{}**", "**{}** (Helmet)", "1. **{}**", "- **{}**"), ("\n**{}**", "\n\n**{}**", "\n\n**{}:** +72 Life"), ("", "\n- Doom Hold has less Life\n- Fire Resistance 75%")):
            one, two = (name.format(n) + below.format(says) + reasons for n, says in ((a, "Equip"), (b, "Craft")))
            for order in ((at_first, one, two), (one, at_first, two), (one, two, at_first)):
                text = "\n\n".join(order)
                self.assertEqual(ai.read_verdicts(text, names), {a: "Equip", b: "Craft", c: "Discard", d: "Discard"}, text)

    def test_groups_of_plain_lines(self):
        """The last item of every group got the verdict of the next one: “Topaz Ring – weak” was a “Craft”."""
        rows = {"Buy": [("Dusk Grip", "better than your ring")], "Discard": [("Grim Shelter", "no Life, no resistances"), ("Topaz Ring of the Fox", "no Life"), ("Topaz Ring", "weak")], "Craft": [("Bramble Turn", "Regal Orb, then Exalted Orb")],
                "Keep": [("Rune Spark", "for Act 4"), ("Thorny Cap", "spare")]}
        want = {n: says for says, some in rows.items() for n, _ in some}
        for head, row, end in itertools.product(("**{}:**\n\n", "**{}:**\n", "### {}\n", "**{}**\n"), ("{} – {}", "{}: {}", "{} ({})"), ("", "\n\n**Keep:** Old Cap – spare for Act 4", "\n\n**Ranking:**\n1. Dusk Grip\n2. Rune Spark\n3. Topaz Ring")):
            text = "\n\n".join(head.format(says) + "\n".join(row.format(*x) for x in some) for says, some in rows.items()) + end
            got = ai.read_verdicts(text, list(want))
            self.assertEqual({n: v for n, v in got.items() if v != want[n] and (v or ":" in head or "#" in head)}, {}, text)  # below “**Buy**” without a colon there can be none

    def test_a_list_in_a_list(self):
        """“1. **Discard:**” and further in “- **Murky Loop**”, then “2. **Equip:**”: all items had the verdict of the first group"""
        a, b, c = names = ["Storm Crown", "Murky Loop", "Old Rag"]
        for text in (f"1. **Equip:**\n   - **{a}** – +72 Life\n2. **Discard:**\n   - **{b}** – no Life\n   - **{c}** – weak", f"1. **Equip:**\n   1. **{a}**\n\n2. **Discard:**\n   1. **{b}**\n   2. **{c}**",
                     f"- **Equip** – right now\n  - {a} (+72 Life)\n- **Discard** – no use\n  - {b} (no Life)\n  - {c}", f"- **Equip**\n  - {a}\n- **Discard**\n  - {b}\n  - {c}", f"* **Equip:**\n    * {a}: +72 Life\n\n* **Discard:**\n    * {b}: no Life\n    * {c}: white",
                     f"1. **Equip:** right now\n{a}\n2. **Discard:** no use\n{b}, {c}", f"- **Anlegen**\n  - {a}\n    +72 Leben.\n- **Weg**\n  - {b}\n    {a} ist besser.\n  - {c}"):
            self.assertEqual(ai.read_verdicts(text, names), {a: "Equip", b: "Discard", c: "Discard"}, text)
        # a blank line above the items, and other names in the reasons
        text = ("1. **Anlegen** – jetzt\n\nHassgesang (Sturmkrone hat weniger Leben)\n\n2. **Craften** – mit deinen Kugeln\n\nSturmkrone (Regalkugel, dann Erhabene Kugel)\n\n"
                "3. **Aufheben** – für später\n\nDämmergriff (für Akt 4)\n\n4. **Weg** – unbrauchbar\n\nTrübring (Sturmkrone ist besser)")
        want = {"Hassgesang": "Equip", "Sturmkrone": "Craft", "Dämmergriff": "Keep", "Trübring": "Discard"}
        self.assertEqual(ai.read_verdicts(text, list(want)), want)
        # the first one in the list is an item nobody has asked about
        text = ("**Equip – right now**\n- **Woe Shell:** +72 Life and +20% Fire Resistance\n- **Gale Trail:** replaces Holey Shoes\n\n**Craft – with your orbs**\n"
                "- **Carrion Stride:** open prefix: Orb of Augmentation\n\n**Discard – no use**\n- **Honour Clasp:** worse than Gale Trail")
        want = {"Gale Trail": "Equip", "Carrion Stride": "Craft", "Honour Clasp": "Discard"}
        self.assertEqual(ai.read_verdicts(text, list(want)), want)

    def test_a_list_or_a_section(self):
        """A number that goes on or not, a verdict with a reason, an item that has a place of its own: that tells a list from a section. If nobody can tell, there is
        no verdict."""
        a, b, c, d = names = ["Storm Crown", "Murky Loop", "Old Rag", "Doom Hold"]
        for text, expected in ((f"**Keep:**\n- {d}\n\n1. **{a}**\n\n**Equip**\n- {b} – worse than this one\n\n2. **{b}**\n\n**Discard**\n- {a} is better", ("Equip", "Discard", None, "Keep")),
                               (f"**Keep**:\n\n1. {d}\n\n3. {a}\n\n**Equip**: +72 Life\n\n**Discard**:\n\n1. {b}\n\n2. {c}", ("Equip", "Discard", "Discard", "Keep")),
                               (f"**Keep**:\n1. {d}\n\n2. {a}\n\n**Craft:** one free suffix\n- 75%\n\n3. {b}\n\n**Equip:** +72 Life", ("Craft", "Equip", None, "Keep")),
                               (f"**Equip:**\n{a}: +72 Life\n{b}: better than your ring\n\n**Discard:**\n{c}: no Life", ("Equip", "Equip", "Discard", None)),
                               (f"**Equip**\n{a}: +72 Life\n{b}: better than your ring\n\n**Discard**\n{c}: no Life", ("Equip", "Equip", "Discard", None)),
                               (f"**Discard:**\n\n{c} – no Life, no resistances\n\n{d} – weak\n\n**Craft:**\n\n{b} – Regal Orb, then Exalted Orb", (None, "Craft", "Discard", "Discard")),
                               (f"**Discard:**\n\n{c} has no Life.\n{d} – weak\n\n**Craft:**\n\n{b} – Regal Orb, then Exalted Orb", (None, "Craft", None, None))):
            self.assertEqual(tuple(ai.read_verdicts(text, names).values()), expected, text)

    def test_reasons_in_plain_lines(self):
        """“Murky Loop: less Life” below the verdict on another item looks like the next item, if “- **Craft:** Regal Orb” follows. So does an entry of a list."""
        a, b, c = names = ["Storm Crown", "Murky Loop", "Old Rag"]
        for head in (f"### {a}\n**Equip**", f"**{a}**\n**Equip**", f"**{a}** – **Equip**", f"1. **{a}**\n**Equip** – +72 Life"):
            for why in (f"{b}: less Life", f"{b} – less Life", f"{b} (less Life)", f"{b} has less Life."):
                for step in ("- **Craft:** Regal Orb", "**Craft:** Regal Orb"):
                    self.assertEqual(ai.read_verdicts(f"{head}\n{why}\n{step}", names), {a: "Equip", b: None, c: None}, f"{head}\n{why}\n{step}")
        for text, expected in ((f"### {a}\n**Equip**\n- +72 Life\n\n**{b}** (your old ring)\n\n**Keep** – cold resistance for Act 4", ("Equip", "Keep", None)),
                               (f"**Discard:**\n{c} (no Life)\n**Keep** it only if you have room", (None, None, "Discard")), (f"**Discard**\n{c}\n**Equip**\n{a}", ("Equip", None, "Discard")),
                               (f"**Discard:** {b} – {a} is better, {c} – no Life", (None, "Discard", "Discard")),
                               (f"# {a}\n### Equip\n- {b}: less Life", ("Equip", None, None)), (f"**Equip** – +72 Life\n- {b}: less Life\n\n{b}: **Keep** for Act 4", (None, "Keep", None))):
            self.assertEqual(tuple(ai.read_verdicts(text, names).values()), expected, text)

    def test_a_list_or_reasons_nobody_can_tell(self):
        """A verdict between two names can stand below the first or above the second one. Then there is none, unless another place says it."""
        a, b, c = names = ["Storm Crown", "Murky Loop", "Old Rag"]
        for text, expected in ((f"**Equip**\n\n- **{a}** – +72 Life\n\n- **{b}**\n\n**Craft**\n\n- **{c}**\n\n**Equip**", ("Equip", None, "Equip")),
                               (f"My order:\n1. **{a}**\n2. **{b}**\n\n**Equip**\n- +72 Life", (None, None, None)), (f"**{a}**\n**{b}**\n\n**Equip:** the first one", (None, None, None)),
                               (f"**Equip**\n- {b} has less Life\n\n**Keep:** {b} (cold resistance for Act 4)", (None, "Keep", None)),
                               (f"**Equip**\n- Fire Resistance 75%\n- {b} (less Life)\n\n**Old ring ({b}):** Keep", (None, "Keep", None)),
                               (f"### Equip\n- Fire Resistance 75%\n\n**{b}**\n\n**Keep:** cold resistance for Act 4", (None, "Keep", None)),
                               (f"**Equip** – it has more Life\n{b}: less Life", (None, None, None))):
            self.assertEqual(tuple(ai.read_verdicts(text, names).values()), expected, text)
        # An answer with an item in two places is no list of items: the second “Murky Loop” is a reason
        d, text = "Doom Hold", f"**Equip**\n{a}: +72 Life\n\n{b}\n\n**Craft**\n- {c}: 40 less Life\n- Regal Orb first\n\nDoom Hold\n\n**Craft**\n- {b}: 40 less Life\n- one free suffix\n\n**Discard:** {c}"
        self.assertEqual(ai.read_verdicts(text, [*names, d]), {a: "Equip", b: None, c: "Discard", d: "Craft"})

    def test_the_order_of_the_whole_answer(self):
        """“Name, verdict, name, verdict” are sections, “verdict, name, verdict, name, name” are lists. If nothing is left over that is clear, whatever stands between"""
        a, b, c, d = names = ["Storm Crown", "Murky Loop", "Old Rag", "Rune Spark"]
        for text in (f"**1. {a}**\n\n**Equip**\n**2. {b}**\n\n**Discard**\n**3. {c}**\n\n**Discard**\n**4. {d}**\n\n**Keep**",
                     f"**{a}** – Helmet\n\n**Equip**\n- Regal Orb, then Exalted Orb\n**{b}** – Ring\n\n**Discard**\n- white\n**{c}** – Belt\n\n**Discard**\n**{d}** – Ring 2\n\n**Keep**\nFor Act 4. {b} is weaker.",
                     f"**{a}**\n\n**Equip**\n**{b}**\n\n**Discard**\n**Onslaught Knot**\n\n**Keep**\n**{c}**\n\n**Discard**\n**{d}**\n\n**Keep**\n\n**Discard:** Old Cap",
                     f"Here is my check.\n\n**Equip:**\n- {a}\n\n**Discard:**\n- {b}\n\n- {c}\n\n**Keep:**\n- {d}\n\n**Buy:**\n- Entropy Vise",
                     f"**Equip**\n\n{a}\n\n**Discard**\n\nOnslaught Knot\n{b}\n{c}\n\n**Keep**\n\n{d}\n\n**Keep:** Corpse Knuckle (cold resistance for Act 4)",
                     f"1. **Equip:** {a}\n2. **Discard:**\n{b}\n{c}\n3. **Keep:**\n{d}\n\n**Keep:** Holey Shoes (cold resistance for Act 4)",
                     f"### Equip – do it now\n{a}\n### Discard – no use\n{b}\n{c}\n### Keep – in the stash\n{d}\n\n**Keep:** Golem Bite (cold resistance for Act 4)",
                     f"**Equip Right Now:**\n- {a}: +72 Life\n\n**Discard Or Vendor:**\n- {b}\n- {c}: no Life\n\n**Keep For Later:**\n- {d}"):
            self.assertEqual(ai.read_verdicts(text, names), {a: "Equip", b: "Discard", c: "Discard", d: "Keep"}, text)
        self.assertEqual(ai.read_verdicts(f"**Craft – one step each**\n**Thorny Cap**\n**{b}**\n**Keep – in the stash**\nNothing this time.", names)[b], "Craft")  # nor does the last one have to have an item

    def test_the_numbers_of_the_question(self):
        """The question names the items “Item 3: Storm Crown”. Many answers keep that, so the numbers of a list have gaps, and they can also fall"""
        a, b, c, d, e = names = ["Storm Crown", "Murky Loop", "Old Rag", "Doom Hold", "Woe Shell"]
        expected = {a: "Keep", b: "Craft", c: "Keep", d: "Craft", e: "Equip"}
        for number, head, gap, more, section in itertools.product(("{}. ", "{}) ", "Item {}: ", "#{} ", "**Item {}:** "), ("**{}:**", "**{}**", "### {}", "**{}** – right now"), ("\n", "\n\n"), ("", ": no Life", " (later)"),
                                                                  ("### Item 5: {}\n**Equip**\n- +72 Life", "### 5. {}\n**Equip** – better")):
            line = lambda n: number.format(names.index(n) + 1) + n + more
            lists = gap.join([head.format("Keep"), line(a), line(c)]) + "\n\n" + gap.join([head.format("Craft"), line(d), line(b)])
            for text in (f"{lists}\n\n{section.format(e)}", f"{section.format(e)}\n\n{lists}"):
                self.assertEqual(ai.read_verdicts(text, names), expected, text)
        for form in ("Item {}: {}", "**Item {}: {}**", "### Item {} ({})", "**#{} {}**", "- Item {} – {}", "**Item {}** – {}", "Item {}: “{}”"):
            for gap in ("\n", "\n\n"):
                text = "\n\n".join(f"{form.format(names.index(n) + 1, n)}{gap}**{expected[n]}**\n- {a if n != a else b} is worse" for n in (c, a, e, b, d))
                self.assertEqual(ai.read_verdicts(text, names), expected, text)
        # Other words behind the verdict: still the heading of a list if there are several, but not if they name another item
        self.assertEqual(ai.read_verdicts(f"**Equip** the first one\n- {a}: +72 Life\n\n**Discard** these two\n- {b}\n- {c}: no Life", [a, b, c]), {a: "Equip", b: "Discard", c: "Discard"})
        self.assertEqual(ai.read_verdicts(f"**Equip** the new helmet:\n- {a}: +72 Life\n\n**Keep** your old ring:\n- {b}: less Life\n- {c}: no Life", [a, b, c]), {a: "Equip", b: None, c: None})

    def test_a_list_with_items_nobody_has_asked_about(self):
        """An AI also names items that the question does not, or that the app has no name for in this language. If they are written like the ones it knows, they
        belong to the order of the answer: “**Discard:**” below “Storm Crown” is the heading of the list with “Blackheart”."""
        a, b, c = names = ["Storm Crown", "Murky Loop", "Old Rag"]
        for x in ("Blackheart", "The Raven's Flock", "Barrière de sang", "Алый покров", "黒き心"):
            for bullet in ("", "- ", "* "):
                for text, expected in ((f"**Equip:**\n\n{bullet}{a}\n\n**Discard:**\n\n{bullet}{x}", ("Equip", None, None)),
                                       (f"**Craft:**\n\n{bullet}{a}\n\n**Equip:**\n\n{bullet}{x}\n\n**Discard:**\n\n{bullet}{b}\n\n{bullet}{x}", ("Craft", "Discard", None)),
                                       (f"**Equip**\n\n{bullet}{x}, {a}\n\n**Keep**\n\n{bullet}{b}, {x}\n\n**Discard**\n\n{bullet}{c}", ("Equip", "Keep", "Discard"))):
                    self.assertEqual(tuple(ai.read_verdicts(text, names).values()), expected, text)
        for text, expected in ((f"**Loot check**\n\n**Equip:**\n\n**{a}**\n\n**Discard:**\n\n**{b}**", ("Equip", "Discard", None)),  # a title is no item
                               (f"**Equip:**\n- **{a}:**\n\n**Craft:**\n- **Blackheart:**\n- **{b}:**\n\n**Discard:**\n- **{c}:**", ("Equip", "Craft", "Discard")),
                               (f"**Equip**\n\n**Item 2:** Blackheart\n\n**Item 1:** {a}\n\n**Discard**\n\n**Item 3:** {b}", ("Equip", "Discard", None)),
                               (f"1) **Buy:** Nightfall\n2) **Craft:**\nBlackheart, {a}\n3) **Equip:**\n{b}\n4) **Discard:** Veilpiercer, {c}", ("Craft", "Equip", "Discard")),
                               (f"1) **Buy:** {a}\n2) **Craft:**\nPallid Robe, {b}\n3) **Equip:**\n{c}\n4) **Discard:** Viper Scratch, Woe Shell", ("Buy", "Craft", "Equip")),
                               (f"## Keep\n\n**{c}** – {b} is better for now\n\n## Discard\n\n**{a}** – no Life\n\n**{b}** – worse than {c}\n\n**Blackheart** – too weak\n\n**Next steps:**\n1. Take {a}\n2. Look at {b}",
                                ("Discard", "Discard", "Keep")),
                               (f"1. {a}\n\n**Discard:** Pallid Robe, {b}\n\n**Equip:**\n- {a}", ("Equip", "Discard", None)),
                               (f"**Discard:**\n\n1. {a}\n2. Blackheart\n\n**Equip:**\n\n3. {b}\n\n**Keep:**\n- Pallid Robe (spare)", ("Discard", "Equip", None)),
                               (f"**Ranking:**\n1. Blackheart\n2. {a}\n\n**Equip:**\nBlackheart (+72 Life)\n\n**Keep:**\n{a} (for Act 4)\n\n**Keep:** Old Cap (cold resistance)\n\nSell the rest.", ("Keep", None, None)),
                               (f"Discard:\n#### {a} ({b} is better)\n#### {b} (no Life)\n\nEquip:\n#### Blackheart (beats {c} and your ring)\n\nKeep:\n#### {c} (for Act 4)", ("Discard", "Discard", "Keep"))):
            self.assertEqual(tuple(ai.read_verdicts(text, names).values()), expected, text)

    def test_a_section_of_an_item_nobody_has_asked_about(self):
        """The verdict on such an item is not the one on the item in its reasons, and not the heading of the next items"""
        a, b, c = names = ["Storm Crown", "Murky Loop", "Old Rag"]
        for x in ("Blackheart", "Barrière de sang", "Алый покров", "黒き心"):
            for text, expected in ((f"{x}\n\n**Keep**\n\n{a}\n\n**Equip**\n\n{b}\n\n**Discard**", ("Equip", "Discard", None)),
                                   (f"{a}\n\n**Equip**\n\n{x}\n\n**Keep**\n\n{b}\n\n**Discard**", ("Equip", "Discard", None)),
                                   (f"{x}\n\n**Keep:**\n\n{a}\n\n**Equip:**\n\nGood base", ("Equip", None, None)),
                                   (f"### {x}\n**Equip:** more Life\n- {a} has less Life\n\n### {a}\n**Keep:** for Act 4", ("Keep", None, None))):
                self.assertEqual(tuple(ai.read_verdicts(text, names).values()), expected, text)
        for text, expected in ((f"1. **Blackheart**\n**Keep:**\n   - {a} is better for now\n\n**Discard:** all the other items.\n- Salvage the {a}, it has quality", (None, "Discard", "Discard")),
                               (f"**{a}** – Ring\n\n**Keep**\n- for Act 4\n**Blackheart** – Amulet\n\n**Keep**\n- {b} is better for now\n\n**Discard:** all others (no Life)", ("Keep", "Discard", "Discard")),
                               (f"1. **{a}** – Helmet\n\n**Craft** – Regal Orb\n**Craft:** Regal Orb\n\n2. **Astramentis** – Amulet\n\n**Keep** – {b} is better for now\ngood base\n\n**Discard:**\n- **{b}:** weak",
                                ("Craft", "Discard", None)),
                               (f"### Boots: {a} → **Discard**\n\n**Discard:**\n* **Blackheart** – no Life\n* **{b}** – too weak", ("Discard", "Discard", None)),
                               (f"**Buy: {a}**\n\n- more Life\n\n**Keep: Blackheart** (Belt)\n\n- {a} is better for now", ("Buy", None, None)),
                               (f"**{a}** (Gloves)\n**Verdict:** Buy\nmore Life than Corpse Knuckle\n\n**{b}** (Belt)\n**Verdict:** Craft\nthen better than **{c}**\n**Craft:** Regal Orb, then Exalted Orb\n\n"
                                f"**{c}** (Ring)\n**Verdict:** Equip\nmore Life\n\n**Next steps:** Put on {c}.", ("Buy", "Craft", "Equip")),
                               (f"1. {a}\n\n**Craft:** Regal Orb\n\none free suffix\n**Craft:** Regal Orb\n\n2. {b}\n\n**Equip:** beats your ring\n\nmore Life\n\n**Ranking:**\n1. {b}\n2. {a}", ("Craft", "Equip", None)),
                               (f"### {a}\nEquip – beats {b}\n\n**Craft:**\n\n{b} (good base)\n\n**Keep:**\n\n{c}", ("Equip", "Craft", "Keep")),  # a verdict and a reason are no items
                               (f"Blackheart\n\n**Keep:**\n\nToo weak for now\n\n{a}\n\n**Equip:**\n\nMore Life\n\n{b}\n\n**Discard:**\n\nNo Life", ("Equip", "Discard", None)),
                               (f"Blackheart\n\n**Aufheben**\n\nZu schwach\n\n{a}\n\n**Anlegen**\n\nMehr Leben\n\n{b}\n\n**Weg**\n\nKein Leben", ("Equip", "Discard", None))):
            self.assertEqual(tuple(ai.read_verdicts(text, names).values()), expected, text)

    def test_reasons_that_read_like_a_name(self):
        """“3. Replaces Firm Strap” or “- Spell Damage” in one list with “- +72 Life” is no item that nobody has asked about, and no heading of the next section"""
        a, b, c, d = names = ["Storm Crown", "Murky Loop", "Old Rag", "Doom Hold"]
        lists = f"**Discard** – right now\n\n1) {a}\n\n**Equip** – right now\n\n3) {c}\n4) {d}"
        for text, expected in ((f"### {a}\n\n**Verdict:** Equip\n1. clearly beats Firm Strap\n2. +26% Fire Resistance\n3. Replaces Firm Strap\n\n**Discard:**\n\n1. {b} – weak\n\n**Keep:** Firm Strap – for Act 4", ("Equip", "Discard", None, None)),
                               (f"### {a}\n\n**Equip** – better\n1. Replaces Firm Strap\n\n**Discard:**\n\n1. {b} – weak\n\n**Keep:** Firm Strap – for Act 4", ("Equip", "Discard", None, None)),
                               (f"### {a}\n\n**Equip** – better\n- Replaces Firm Strap\n\n**Discard:**\n\n- {b} – weak\n\n**Keep:** Firm Strap – for Act 4", ("Equip", "Discard", None, None)),
                               (f"2) {b}\n**Keep**\n\n- fire resistance for Act 4\n- Spell Damage\n\n{lists}", ("Discard", "Keep", "Equip", "Equip")),
                               (f"2) {b}\n**Keep**\n- Spell Damage\n\n{lists}", ("Discard", "Keep", "Equip", "Equip")),
                               (f"**{b}** – Gloves\n\n**Equip**\n- fixes Strength for Act 4\n**{c}** – Amulet\n\n**Discard**\n- Beats Firm Strap\n- white\n\n**Discard:**\n- {a} – Strength 48 of 60\n- Missing Life", ("Discard", "Equip", "Discard", None)),
                               (f"1. {a}\n\n**Equip**\n\n2. {b}\n\n**Discard**\n\n**Next steps:**\n1. Then Salvage {b}\n2. Use a Regal Orb", ("Equip", "Discard", None, None)),
                               # but a list with one item nobody has asked about, and a row of names
                               (f"**Equip:**\n\n- {a}\n\n**Discard:**\n\n- Blackheart\n- all white items", ("Equip", None, None, None)),
                               (f"## Keep\nBlackheart, {b}\n\n## Equip\n{a}", ("Equip", "Keep", None, None))):
            self.assertEqual(tuple(ai.read_verdicts(text, names).values()), expected, text)

    def test_an_entry_in_a_list_counts_before_a_sentence(self):
        """“**Equip:** Murky Loop has less Life” is the reason for an item nobody has asked about. What a list says about Murky Loop is clear"""
        a, b = names = ["Storm Crown", "Murky Loop"]
        for text, expected in ((f"### Blackheart\n\n**Equip:** {b} has less Life\n- +72 Life\n\n**Keep:**\n- {b} (for Act 4)", (None, "Keep")),
                               (f"### Blackheart\n**Equip:**\n{b} has less Life.\n\n**Keep:**\n- {b} (for Act 4)", (None, "Keep")),
                               (f"**Discard**:\n- {a}\n\n1. Astramentis\n**Buy:** {b} is weaker\n\n**Keep**:\n- {b}: spare", ("Discard", "Keep")),
                               (f"**Equip** (+72 Life)\n{b} has less Life.\n\n**Keep:** {b} (cold resistance for Act 4)", (None, "Keep")),
                               (f"**Equip:** {a} right away, it is better\n\n**Discard:**\n- {b}", ("Equip", "Discard")),  # but if no list names it
                               (f"**Equip:** {a} is clearly better.\n**Discard:** {b} has no Life.", ("Equip", "Discard"))):
            self.assertEqual(tuple(ai.read_verdicts(text, names).values()), expected, text)

    def test_an_item_that_is_the_reason_in_the_heading_of_another_one(self):
        a, b = names = ["Storm Crown", "Murky Loop"]
        for text in (f"**Equip:**\n\n#### Blackheart (better than {a})\n\n**Keep:**\n\n#### {a}: for Act 4", f"**Equip:**\n\n#### Blackheart ({a} has less Life)\n\n**Keep:**\n\n#### {a} (for Act 4)",
                     f"**Equip**\n#### Blackheart: {a} has less Life\n\n**Keep**\n#### {a}: for Act 4", f"1. **Equip**\n#### Blackheart – {a} is no replacement\n\n2. **Keep**\n#### {a} – for Act 4"):
            self.assertEqual(ai.read_verdicts(text, names), {a: "Keep", b: None}, text)
        for heading in (f"### Helmet: {a}", f"### Item 3 ({a})", f"### 3 ({a})", f"### {a} (better than {b})"):
            self.assertEqual(ai.read_verdicts(f"{heading}\n**Equip**", names), {a: "Equip", b: None}, heading)

    def test_the_next_list_after_a_plain_name(self):
        """“2. **Craft:**” after “1. **Equip:**” is the heading of the next list, not the verdict on the only item of the first one"""
        a, b = names = ["Storm Crown", "Murky Loop"]
        for name in ("Old Cap", "Trübring"):
            for text in (f"**1. Equip:**\n\n{b} (better than Corpse Knuckle)\n\n**2. Craft:**\n\n{a} (Regal Orb, then Exalted Orb)\n\n**3. Discard:**\n\n{name} (worse than {b})",
                         f"1. **Equip**\n\n{b}\n\n2. **Craft**\n\n{a}\n\n3. **Discard**\n\n{name}"):
                self.assertEqual(ai.read_verdicts(text, names), {a: "Craft", b: "Equip"}, text)
        for name in ("Blackheart", "Schwarzherz", "黒き心"):  # a single word, and nobody has asked about it: that is no Storm Crown with its verdict below
            for more, verdict in (("", None), (f"\n\n**Keep:**\n\n{b}", "Keep")):
                self.assertEqual(ai.read_verdicts(f"**Equip:**\n\n{a}\n\n**Discard:**\n\n{name}{more}", names), {a: "Equip", b: verdict}, name)

    def test_a_reason_that_begins_with_the_worn_item(self):
        """“**Equip now:** Doom Hold has less Life”: the worn item got “Equip”, and the one in the heading nothing."""
        a, b, worn = names = ["Storm Crown", "Murky Loop", "Doom Hold"]
        for text, want in ((f"### {a}\n**Equip now:** {worn} has less Life.", ("Equip", None, None)),
                           (f"### {a}\n**Keep for later:** {worn} is still better.", ("Keep", None, None)),
                           (f"**{a}** – **Equip now:** {worn} has less Life.", ("Equip", None, None)),
                           (f"### {a}\n**Equip** – {worn}: 40 less Life", ("Equip", None, None)),
                           (f"### {a}\n**Equip** – {worn}, 40 less Life", ("Equip", None, None)),
                           (f"| Item | Verdict | Reason |\n|---|---|---|\n| {a} | **Equip** | {worn} has less Life |\n| {b} | **Discard** | no Life |", ("Equip", "Discard", None)),
                           (f"| Verdict | Item | Reason |\n|---|---|---|\n| **Equip** | {a} | {worn}: 40 less Life |\n| **Discard** | {b} | no Life |", ("Equip", "Discard", None)),
                           (f"### Equip\n**{a}**\n- {worn}: 40 less Life\n\n### Discard\n**{b}**\n- no Life", ("Equip", "Discard", None)),
                           (f"**Equip:**\n{a} (+72 Life)\n- {worn} has less\n\n**Discard:**\n{b}\n- no Life", ("Equip", "Discard", None)),
                           (f"**Equip now:** {a}, {b}\n\n**Discard:** {worn}", ("Equip", "Equip", "Discard")),  # these are lists
                           (f"### Equip\n- **{a}**\n- {worn}: 40 Life\n\n### Discard\n- **{b}**", ("Equip", "Discard", "Equip")),
                           (f"### {a}\n**Equip**\n\n**Keep for later:** {worn} (cold resistance)", ("Equip", None, "Keep")),
                           (f"### Verdicts\n**Equip** – {a}: +72 Life\n**Discard** – {b}: no Life", ("Equip", "Discard", None))):
            self.assertEqual(tuple(ai.read_verdicts(text, names).values()), want, text)

    def test_a_verdict_that_has_changed(self):
        """“**Discard** (before: Keep)” was read as “Keep”, “**Keep → Equip**” too. For the kept items the app asks what is different now."""
        a, b = names = ["Storm Crown", "Murky Loop"]
        for said, want in (("**Discard** (before: Keep)", "Discard"), ("**Equip** (so far: **Keep**)", "Equip"), ("**Weg** (vorher: Aufheben)", "Discard"), ("**Keep** (not: Equip)", "Keep"),
                           ("**Discard** – previously: Keep.", "Discard"), ("**Keep → Equip**", "Equip"), ("**Keep** → **Equip**", "Equip"), ("**Aufheben → Anlegen**", "Equip"), ("**Keep -> Discard** – no Life", "Discard"),
                           ("**Buy → Craft**", "Buy"), ("**Keep → Equip** at level 45", "Keep")):  # these are ways, not changes
            for text in (f"### {a}\n{said}\n- 40 less Life\n\n### {b}\n**Keep**", f"- {a}: {said}\n- {b}: **Keep**"):
                self.assertEqual(tuple(ai.read_verdicts(text, names).values()), (want, "Keep"), text)

    def test_a_verdict_in_italics(self):
        """“**Storm Crown**”, “*Equip*”: a line in italics below a name is usually its kind and level, but this one is the verdict"""
        a, b = names = ["Storm Crown", "Murky Loop"]
        for one, two in (("*Equip*", "*Discard*"), ("*Equip – +72 Life*", "*Discard – no Life*"), ("*Anlegen*", "*Weg*")):
            text = f"**{a}**\n{one}\n- +72 Life\n\n**{b}**\n{two}\n- no Life"
            self.assertEqual(ai.read_verdicts(text, names), {a: "Equip", b: "Discard"}, text)
        text = f"**{a}**\n*Helmet · Level 40*\n**Equip**\n\n**{b}**\n*Ring · Level 38*\n**Discard**"
        self.assertEqual(ai.read_verdicts(text, names), {a: "Equip", b: "Discard"}, text)

    def test_names_with_an_apostrophe(self):
        """The game writes “Thief's Torment”, many AI programs “Thief’s Torment”: no form of an answer gave such an item a verdict."""
        a, b = names = ["Thief's Torment", "Chemist's Ruby Ring of the Fox"]
        for text in ("### {}\n**Equip**\n- more Life\n\n### {}\n**Discard**", "- **{}** – **Equip**\n- **{}** – **Discard**", "**Equip:** {}\n\n**Discard:** {}", "| {} | **Equip** |\n| {} | **Discard** |"):
            for one, two in ((a, b), (a.replace("'", "’"), b.replace("'", "’")), (a.replace("'", "’"), "Chemist’s Ruby Ring")):
                self.assertEqual(ai.read_verdicts(text.format(one, two), names), {a: "Equip", b: "Discard"}, text.format(one, two))

    def test_a_question_and_its_answer(self):
        """“**Equip:** No, Doom Hold has more Life”, then “**Keep:** Yes”"""
        a, b = names = ["Storm Crown", "Murky Loop"]
        for text, want in ((f"### {a}\n**Equip:** No, your helmet has more Life.\n**Keep:** Yes, for level 48.", "Keep"), (f"### {a}\n**Anlegen:** Nein.\n**Aufheben:** Ja, für Level 48.", "Keep"),
                           (f"### {a}\n**Discard:** No Life on it.", "Discard"), (f"### {a}\n**Equip:** No. 3 of your list is worse.", "Equip")):
            self.assertEqual(ai.read_verdicts(text, names), {a: want, b: None}, text)

    def test_the_only_item_of_a_list(self):
        """“**Equip:**”, one item, then “**Craft:** use the Regal Orb”: a tip below the list, not the verdict of its only item."""
        a, b = names = ["Storm Crown", "Murky Loop"]
        for text, want in ((f"**Equip:**\n\n- **{a}** (more Life)\n\n**Craft:** use the Regal Orb", ("Equip", None)),
                           (f"### Equip\n\n1. **{a}** (more Life)\n\n**Craft:** use the Regal Orb", ("Equip", None)),
                           (f"**Craft (1):**\n\n- **{b}** (30%)\n\n**Equip (1):**\n\n- **{a}** (more Life)\n\n**Discard:** nothing this time", ("Equip", "Craft")),
                           (f"### Keep\n\n- **{b}** (for later)\n\n### Equip\n\n- **{a}** (more Life)\n\n**Keep farming** in this area.", ("Equip", "Keep")),
                           (f"### Keep\n\n- **{b}** (for later)\n\n### Equip\n\n- **{a}** (more Life)\n\n**Summary:** 1 × Keep, 1 × Equip", ("Equip", "Keep")),
                           (f"**Discard:**\n\n- **{b}**\n\n**Keep:** your old ring (cold resistance)", (None, "Discard")),
                           (f"**{a}**\n\n**Craft:**\n1. Regal Orb\n2. Exalted Orb", ("Craft", None)),  # a section, no list
                           (f"**{a}** – Helmet\n\n**Equip**\n- +72 Life\n\n**{b}** – Ring\n\n**Discard**\n- no Life", ("Equip", "Discard"))):
            for above in ("", "\n"):  # in the history an empty line stands above it
                self.assertEqual(tuple(ai.read_verdicts(above + text, names).values()), want, text)

    def test_the_word_for_the_verdict_in_every_language(self):
        """Below the reasons only a line that calls itself the verdict counts. Of the words for it the app knew the English and the German ones."""
        a, b = names = ["Storm Crown", "Murky Loop"]
        for code, word in (("de", "Urteil"), ("fr", "Recommandation"), ("es", "Veredicto"), ("pt", "Veredito"), ("ru", "Вердикт"), ("th", "คำตัดสิน"), ("ko", "판정"), ("ja", "判定"), ("zh", "建議"), ("tr", "Karar")):
            equip, discard = (translation.word(v, code) for v in ("Equip", "Discard"))
            for text in (f"### {a}\n- +72\n- 75%\n\n**{word}:** {equip}\n\n### {b}\n- -20\n\n{word}: {discard}", f"### {a}\n- +72\n- **{word}：** **{equip}**\n\n### {b}\n- -20\n- **{word}：** **{discard}**"):
                self.assertEqual(tuple(ai.read_verdicts(text, names).values()), ("Equip", "Discard"), text)
            self.assertEqual(tuple(ai.read_verdicts(f"### {a}\n- +72\n- {word} {equip}", names).values()), (None, None), code)

    def test_a_verdict_above_the_headings_of_its_items(self):
        """“**Discard:**”, “#### Murky Loop”, “#### Old Rag”: the items had no verdict, or the one of the next group as if it stood below them"""
        a, b, c = names = ["Storm Crown", "Murky Loop", "Old Rag"]
        for first, second in (("**Equip**", "**Discard**"), ("**Equip:**", "**Discard:**"), ("## Equip", "## Discard"), ("## Equip – right now", "## Discard – no use"), ("**Equip – right now**", "**Discard – no use**"),
                              ("**Equip** – right now:", "**Discard** – salvage or vendor:"), ("1. **Equip:** right now", "2. **Discard:** no use"), ("✅ **Anlegen**", "🗑️ **Weg**")):
            for blank, why, end in itertools.product(("\n", "\n\n"), ("", " (+72 Life)", f" – better than {b}"), ("", "\n\n**Keep:** Old Cap (cold resistance for Act 4)")):
                text = f"My check:\n\n{first}{blank}#### {a}{why}{blank}{second}{blank}#### {b}{blank}#### {c}{end}"
                self.assertEqual(ai.read_verdicts(text, names), {a: "Equip", b: "Discard", c: "Discard"}, text)
        for text in (f"**{a}**\n**Equip**\n\n### {b}\n**Discard** – no Life\n\n### {c}\n**Discard**", f"### {a}\n**Equip**\n### {b}\n**Discard**\n### {c}\n**Discard**", f"**{a}**\n\n**Equip**\n\n### {b}: Discard\n\n### {c}: Discard",
                     f"### Kept items\n### {a}\n**Equip**\n\n### {b}\n**Discard**\n\n### {c}\n**Discard**"):  # here they stand below
            self.assertEqual(ai.read_verdicts(text, names), {a: "Equip", b: "Discard", c: "Discard"}, text)
        for title in ("## Loot check", "# Your three items", "## 1. New loot"):  # the title of the answer is no item
            for above in ("", "\n"):
                text = f"{above}{title}\n\n**Equip**\n### {a}\n- +72 Life\n\n**Discard**\n### {b}\n- no Life\n\n### {c}\n- nothing on it"
                self.assertEqual(ai.read_verdicts(text, names), {a: "Equip", b: "Discard", c: "Discard"}, text)

    def test_a_list_right_below_the_heading_of_a_section(self):
        """“### Kept items” and “**Discard:**” without a blank line between them: the ring got the “Keep” of the next list. Without a colon it could be the verdict of
        an item the app does not know, so there is none."""
        a, b, c = names = ["Storm Crown", "Murky Loop", "Old Rag"]
        for text, expected in ((f"### Kept items\n**Discard:**\n\n- **{a}**\n\n**Keep:**\n\n- **{b}**\n- **{c}**", ("Discard", "Keep", "Keep")),
                               (f"### Kept items\n**Keep** (weak):\n- {a}: more Life\n\n**Craft** (weak):\n- {b}: one free suffix", ("Keep", "Craft", None)),
                               (f"## 1. Kept items\nKeep:\n- **{a}**\n\nDiscard:\n- **{b}**", ("Keep", "Discard", None)),
                               (f"### Old Cap\n**Keep**\n- **{a}** (better, but no Cold Resistance)\n- **{b}**", (None, None, None)),
                               (f"### {a}\n**Discard:**\n- {b} is better", ("Discard", None, None))):
            self.assertEqual(tuple(ai.read_verdicts(text, names).values()), expected, text)

    def test_what_is_kept_at_the_end_in_other_words(self):
        """“**Keep in the stash:** Old Cap”, “**Keep:** nothing” and “**Keep:** old helmet for Act 4” are not about the item above them"""
        a = "Storm Crown"
        for said in ("**Keep in the stash:** Old Cap", "**Keep:** nothing", "**Keep:** nothing else", "**Keep:** old helmet for Act 4", "**Keep:** the current ring for Act 4", "**Aufheben:** nichts", "**Aufheben:** alten Helm für Akt 4",
                     "**Garder:** rien", "**Guardar:** nada más", "**Оставить:** ничего", "**保管：** なし", "**보관:** 없음", "**保留：** 沒有", "**เก็บไว้:** ไม่มี", "**Sakla:** yok",
                     "**Discard:** the rest", "**Weg:** der Rest", "**Jeter :** le reste", "**Descartar:** el resto", "**Выбросить:** остальное", "**破棄：** 残り", "**버리기:** 나머지", "**丟棄：** 其餘"):
            for above, expected in ((f"### {a}\n- +72 Life", None), (f"{a} is clearly better.", None), (f"### {a}\n**Equip**\n- +72 Life", "Equip")):
                self.assertEqual(ai.read_verdicts(f"{above}\n\n{said}", [a]), {a: expected}, f"{above}\n\n{said}")
        for text in (f"### {a}\n**Keep in the stash:** +72 Life in Act 4", f"### {a}\n**Keep:** no better one for Act 4", f"### {a}\n**Aufheben:** keine bessere für Akt 4"):
            self.assertEqual(ai.read_verdicts(text, [a]), {a: "Keep"}, text)

    def test_the_old_item_at_the_end_is_not_the_one_above_it(self):
        """The app asks for “**Keep:** <old item> (reason)” at the end. That says nothing about the item in the sentence above it."""
        a, b = names = ["Storm Crown", "Murky Loop"]
        for text, expected in ((f"{a} is clearly better than your helmet.\n\n**Keep:** Old Cap (cold resistance for Act 4)", (None, None)),
                               (f"{a} is clearly better than your helmet.\n**Keep:** Old Cap (spare)", (None, None)),
                               (f"**Equip:**\n{a} – +72 Life\n\n**Keep:** Old Cap – spare for Act 4", ("Equip", None)),
                               (f"**Equip:**\n{a} – +72 Life\n\n**Keep:**\n- Old Cap (spare)", ("Equip", None)),
                               (f"{a} – Helmet\n**Keep:** more Life (+72)", ("Keep", None)),
                               (f"{a}\n**Keep:** cold resistance (for Act 4)", ("Keep", None))):
            self.assertEqual(tuple(ai.read_verdicts(text, names).values()), expected, text)

    def test_a_tip_to_wear_it_later(self):
        """Below “**Discard:** all others” every “instead of” got rid of the items in that line, also of the one that takes the place of another. In all languages"""
        a, b = names = ["Storm Crown", "Murky Loop"]
        for now, later in ((f"Wear {a} instead of {b}.", f"Wear {b} instead of your ring once you reach level 45."), (f"{a} statt {b} anlegen.", f"{b} ab Stufe 45 statt deines Rings tragen."),
                           (f"Porte {a} au lieu de {b}.", f"Porte {b} au lieu de ton anneau dès le niveau 45."), (f"Usa {a} en lugar de {b}.", f"Usa {b} en lugar de tu anillo a partir del nivel 45."),
                           (f"Use {a} em vez de {b}.", f"Use {b} em vez do seu anel a partir do nível 45."), (f"Надень {a} вместо {b}.", f"Надень {b} вместо своего кольца с 45 уровня."),
                           (f"{b}の代わりに{a}を装備。", f"レベル45から指輪の代わりに{b}を装備。"), (f"{b} 대신 {a}을 착용하세요.", f"레벨 45부터 반지 대신 {b}을 착용하세요."), (f"用 {a} 而不是 {b}。", f"45 級起用 {b} 而不是你的戒指。"),
                           (f"ใส่ {a} แทน {b}", f"ใส่ {b} แทนแหวนของคุณตั้งแต่เลเวล 45"), (f"{b} yerine {a} tak.", f"45. seviyeden itibaren yüzüğünün yerine {b} tak."),
                           (f"{b} is worse than your ring.", f"{b} is better than your ring at level 45."), (f"{b} hat weniger Leben als dein Ring.", f"{b} ist ab Stufe 45 besser als dein Ring."),
                           (f"Salvage {b}, it has quality.", f"Put {b} on instead of selling it.")):
            for tip, expected in ((now, "Discard"), (later, None)):
                text = f"### {a}\n**Equip**\n- +72 Life\n\n**Discard:** all others\n\n- {tip}"
                self.assertEqual(ai.read_verdicts(text, names), {a: "Equip", b: expected}, text)

    def test_possible_verdicts(self):
        self.assertEqual(ai.allowed_verdicts("## Item 1: X (vendor item)\n"), ("Buy", "Discard"))
        self.assertEqual(ai.allowed_verdicts("## Item 1: X (market, price 2 Exalted Orb)\n"), ("Buy", "Discard"))
        self.assertEqual(ai.allowed_verdicts("## Item 1: X\nInstead of Belt (A):\n  WARNING: Str trap"), ("Craft", "Keep", "Discard"))
        self.assertEqual(ai.allowed_verdicts("## Item 1: X\nInstead of Ring 1 (A):\n  WARNING: Str trap\nInstead of Ring 2 (B):\n  Life: 1 -> 2"), ("Equip", "Craft", "Keep", "Discard"))


if __name__ == "__main__":
    unittest.main()
