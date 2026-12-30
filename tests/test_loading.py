"""The bar and everything the app loads before somebody asks for it. Run: python -m unittest discover tests"""
import gzip
import json
import shutil
import sys
import tempfile
import threading
import time
import tracemalloc
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "_app"), str(ROOT / "tests")]
import loading  # noqa: E402
import pob_calc  # noqa: E402
import server  # noqa: E402
from test_crafts import DATA  # noqa: E402
from test_page import Page  # noqa: E402
from test_pob_calc import RING, STAFF, Calculating, WithApp  # noqa: E402


class Bar(unittest.TestCase):
    def setUp(self):
        self.x = loading.Loading()

    def states(self) -> dict:
        return {p["id"]: p["state"] for p in self.x.shown()["parts"]}

    def test_a_run(self):
        self.assertEqual(self.x.shown(), {"running": False, "parts": []})
        self.x.plan("images", "tree")
        self.x.step("images", 3, 12)
        self.assertEqual([(p["id"], p["state"], p["finished"], p["total"]) for p in self.x.shown()["parts"]], [("tree", "waiting", 0, 0), ("images", "working", 3, 12)], "always in the same order")
        self.x.done("images")
        self.assertTrue(self.x.running())
        self.x.done("tree")
        self.assertEqual((self.x.running(), self.states()), (False, {"tree": "done", "images": "done"}))

    def test_what_has_failed_stays_failed(self):
        self.x.plan("patch")
        self.x.done("patch", failed=True)
        self.x.done("patch"), self.x.step("patch", 1, 2)
        self.assertEqual((self.x.running(), self.states()), (False, {"patch": "failed"}))

    def test_what_nobody_has_planned_is_not_shown(self):
        self.x.step("images", 1, 2), self.x.done("images"), self.x.plan()
        self.assertEqual((self.x.shown(), self.x.runs), ({"running": False, "parts": []}, 0))

    def test_a_part_can_join(self):
        self.x.plan("tree", "images")
        self.x.done("tree")
        self.x.plan("game_data")
        self.assertEqual(self.states(), {"tree": "done", "images": "waiting", "game_data": "waiting"})
        self.x.done("images"), self.x.done("game_data"), self.x.plan("calculations")
        self.assertEqual(self.states(), {"calculations": "waiting"}, "a new run")

    def test_later_runs_are_only_shown_if_they_take_a_while(self):
        self.x.plan("tree")
        self.assertTrue(self.x.running(), "at the start of the app at once")
        self.x.done("tree"), self.x.plan("calculations")
        self.assertFalse(self.x.running())
        with mock.patch.object(loading, "QUIET_S", 0):
            self.assertTrue(self.x.running())

    def test_every_part_is_known(self):
        code = (ROOT / "_app" / "server.py").read_text(encoding="utf-8")
        self.assertEqual([i for i, *_ in loading.BAR if f'"{i}"' not in code], [])


class Order(Calculating):
    """What is only wanted for later does not hold up anybody."""

    def test_ahead_is_last(self):
        a, order, real = self.asked(), [], self.process.ask
        self.until(lambda: self.c.character(a))

        def ask(p, c, *x):
            order.append(x[1] if c == "nodes" else c)
            time.sleep(.01)
            return real(p, c, *x)
        with mock.patch.object(self.process, "ask", ask):
            with self.c.ahead():
                for k in range(8):
                    self.c.more(a, "nodes", (f"later{k}",))
                self.c.item(a, "ring2", RING)
            self.assertEqual(self.c.waiting(), 9)
            self.c.more(a, "nodes", ("now",)), self.c.more(a, "nodes", ("later6",))  # a tab was opened
            self.until(lambda: not self.c.waiting() or None)
        self.assertLessEqual(order.index("now"), 1)
        self.assertLessEqual(order.index("later6"), 2, "somebody is waiting for it now")
        self.assertLess(order.index("item"), order.index("later1"), "items first, here as well")
        self.assertEqual((len([x for x in order if x.startswith("later")]), self.c.waiting(), self.c.later), (8, 0, set()))

    def test_the_character_you_look_at_comes_first(self):
        """After a change of the character the loot of the one before can wait."""
        before, now, order, real = self.asked(), self.asked(level=41), [], self.c._calculate
        for a in (before, now):
            self.until(lambda a=a: self.c.character(a))

        def calculate(asked, *x, **more):
            order.append(asked.key)
            time.sleep(.01)
            return real(asked, *x, **more)
        with mock.patch.object(self.c, "_calculate", calculate):
            for slot in ("ring2", "amulet", "belt"):
                self.c.item(before, slot, RING)
            with self.c.ahead():
                self.c.item(now, "ring2", RING), self.c.more(now, "nodes", ("1",))
            self.until(lambda: not self.c.waiting() or None)
        self.assertEqual((order[:3].count(now.key), order.count(before.key)), (2, 3), "at most the one that has begun comes before them")

    def test_only_this_thread(self):
        a = self.asked()
        self.until(lambda: self.c.character(a))
        with mock.patch.object(self.process, "ask", lambda *x: time.sleep(.05) or {}), self.c.ahead():
            t = threading.Thread(target=lambda: self.c.more(a, "nodes", ("page",)))
            t.start(), t.join()
            self.c.more(a, "nodes", ("ahead",))
            self.assertEqual([k[2] for k in self.c.later], [("ahead",)])

    def test_room_for_results(self):
        a = self.asked()
        with mock.patch.object(pob_calc, "KNOWN_RESULTS", 4):
            self.c.results = {(a.key, "nodes", (str(k),)): {} for k in range(3)}
            self.assertFalse(self.c.full(a))
            self.c.results[a.key, "nodes", ("3",)] = {}
            self.assertTrue(self.c.full(a))
            self.assertFalse(self.c.full(self.asked(level=41)), "results of another character are the first to go")

    def test_not_now(self):
        a = self.asked()
        self.until(lambda: self.c.character(a))
        with mock.patch.object(self.process, "ask", lambda *x: time.sleep(.05) or {}):
            with self.c.ahead():
                for k in range(6):
                    self.c.more(a, "nodes", (f"later{k}",))
            self.c.more(a, "nodes", ("page",)), self.c.more(a, "nodes", ("later5",))
            self.c.not_now()
            left = {k[2][0] for k in self.c.jobs}
        self.assertLessEqual({"page", "later5"}, left, "somebody is waiting for these")
        self.assertLessEqual(left, {"page", "later5", "later0"}, "only the one that has begun goes on")


class Kept(Calculating):
    """The results are still there after the next start."""

    def setUp(self):
        super().setUp()
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        self.c.file = self.file = d / "new" / "results.json.gz"
        self.questions = (lambda c, a: c.character(a), lambda c, a: c.item(a, "ring2", RING), lambda c, a: c.item(a, "weapon", STAFF), lambda c, a: c.more(a, "nodes", ("1", "-2", "3:2")),
                          lambda c, a: c.more(a, "supports", (1, ("X", "Y:Z"))), lambda c, a: c.more(a, "like", ("ring1", RING)))

    def ask(self, a) -> list:
        return [self.until(lambda q=q: q(self.c, a)) for q in self.questions]

    def next_start(self):
        c = pob_calc.Calculator(lambda: None, self.reports.append)
        c.file = self.file
        self.addCleanup(c.stop)
        return c

    def test_everything_is_the_same(self):
        a = self.asked()
        before, n = self.ask(a), self.process.started
        self.c._save()
        c = self.next_start()
        self.assertEqual([q(c, self.asked()) for q in self.questions], before)
        self.assertEqual((self.process.started, c.waiting(), c.thread), (n, 0, None), "Path of Building 2 is not even started")
        self.assertIsNone(c.character(self.asked(level=41)), "another character")

    def test_it_saves_by_itself(self):
        a = self.asked()
        with mock.patch.object(pob_calc, "SAVE_S", .05):
            self.until(lambda: self.c.item(a, "ring2", RING))
            self.assertTrue(self.until(lambda: self.file.is_file() or None), "as soon as there is nothing left to do")
        self.c.stop()
        real = self.process.ask
        with mock.patch.object(pob_calc, "SAVE_BUSY_S", 0), mock.patch.object(self.process, "ask", lambda p, *x: time.sleep(.02) or real(p, *x)):
            for n in range(20):
                self.c.more(a, "nodes", (str(n),))
            self.assertTrue(self.until(lambda: self.file.is_file() or None))
            self.assertGreater(self.c.waiting(), 0, "and now and then before that")

    def test_it_needs_no_room_for_everything_at_once(self):
        """After a day there are thousands of results. Every time they were saved the app needed 90 MB more, and most of it was never given back."""
        a = self.asked()
        self.until(lambda: self.c.character(a))
        with self.c.lock:
            self.c.results = {(a.key, "ring2", str(n)): {"notes": [f"{n} " + "ф" * 2000]} for n in range(1000)}
        tracemalloc.start()
        self.addCleanup(tracemalloc.stop)
        self.c._save()
        self.assertLess(tracemalloc.get_traced_memory()[1], 2_000_000, "2 million letters, all at once needs several times that")
        self.assertEqual(self.next_start().item(a, "ring2", "999"), {"notes": ["999 " + "ф" * 2000]})

    def test_what_went_wrong_is_tried_again(self):
        a = self.asked()
        self.until(lambda: self.c.item(a, "ring1", RING))
        with mock.patch.object(self.process, "problem", {"item": pob_calc.Gone("no answer within 10 seconds")}):
            self.assertIn("problems", self.until(lambda: self.c.item(a, "ring2", RING)))
        with mock.patch.object(self.process, "stats", {}):
            self.assertTrue(self.until(lambda: self.c.character(self.asked(level=41)))["problems"])
        self.c._save()
        c = self.next_start()
        self.assertIsNotNone(c.item(a, "ring1", RING))
        self.assertIsNone(c.item(a, "ring2", RING))
        self.assertEqual(list(c.characters), [a.key])

    def test_only_from_the_same_app(self):
        a = self.asked()
        self.ask(a)
        self.c._save()
        with mock.patch.object(pob_calc, "_code", lambda: "of the next version"):
            self.assertIsNone(self.next_start().character(a))
        good = self.file.read_bytes()
        for damaged in (b"", b"no archive", good[:-30], gzip.compress(b"[]"), gzip.compress(b"{"), gzip.compress(json.dumps({"code": pob_calc._code(), "characters": {"x": 1}}).encode())):
            with self.subTest(damaged[:20]):
                self.file.write_bytes(damaged)
                self.assertIsNone(self.next_start().character(a))

    def test_nothing_stays_when_it_is_switched_off(self):
        a = self.asked()
        self.ask(a)
        self.c._save()
        self.c.stop()
        self.assertFalse(self.file.exists())
        self.ask(a)
        real = gzip.open
        with mock.patch.object(pob_calc.gzip, "open", lambda *x, **k: self.c.stop() or real(*x, **k)):  # while it is saving
            self.c._save()
        self.assertEqual(list(self.file.parent.iterdir()), [])

    def test_a_disk_that_is_full(self):
        self.until(lambda: self.c.item(self.asked(), "ring2", RING))
        with mock.patch.object(pob_calc.os, "replace", mock.Mock(side_effect=OSError(28, "No space left on device"))):
            self.c._save()
        self.assertEqual(len(self.reports), 1)

    def test_the_last_characters(self):
        people = [self.asked(level=n) for n in range(40, 46)]
        for a in people:
            self.until(lambda a=a: self.c.item(a, "ring2", RING))
        self.c.character(people[0])  # the old ring is on again
        self.c._save()
        c = self.next_start()
        c.character(people[0])
        self.assertEqual(set(c.characters), {people[i].key for i in (0, 3, 4, 5)})
        with mock.patch.object(pob_calc, "KNOWN_RESULTS", 3):
            c._make_room(people[0].key)
        self.assertEqual({k[0] for k in c.results}, {people[i].key for i in (0, 4, 5)}, "the one nobody has asked for the longest")
        with mock.patch.object(pob_calc, "KNOWN_RESULTS", 0):
            c._make_room(people[0].key)
        self.assertEqual(c.results, {})


for name in [n for n in dir(Calculating) if n.startswith("test_")]:
    setattr(Order, name, None)  # they run in test_pob_calc
    setattr(Kept, name, None)


class Ahead(WithApp):
    def setUp(self):
        super().setUp()
        self.x, self.game = loading.Loading(), False  # game: it is in front
        nodes = {k: {"n": k, "t": t, "s": s, "x": 0, "y": 0} for k, t, s in (("start", "start", []), ("1", "normal", []), ("a", "normal", []), ("N", "notable", ["10% increased Cast Speed"]))}
        for p in (mock.patch.multiple(server, LOADING=self.x, OFFLINE=True, playing=lambda: self.game), mock.patch.object(server.translation, "problem"), mock.patch.object(server.tree, "_GRAPH", None),
                  mock.patch.object(server.gamedata, "data", lambda: {"pages": {"Gloves_str": DATA}}), mock.patch.object(server.gamedata, "page_for", lambda item: "Gloves_str"),
                  mock.patch.dict(server.gamedata._CACHE, {"data": {"pages": {"Gloves_str": DATA}}, "index": {}}),
                  mock.patch.dict(server.tree.compact(), {"nodes": nodes, "edges": [["start", "1"], ["1", "a"], ["a", "N"]]}),
                  mock.patch.object(server.tree, "find_class", lambda text: ({"name": "Druid", "start": "start"}, {"id": "Druid1", "name": "Oracle", "start": "x"}))):
            p.start()
            self.addCleanup(p.stop)
        server.write_json(server.C.tree, {"current": {"nodes": {"1": "main"}, "attributes": {}}, "target": {"nodes": {"1": "main", "a": "main"}, "attributes": {}}, "targets": {}})

    def on(self):
        server.pob_action({"action": "on", "on": True})

    def test_the_numbers_are_there_before_a_tab_asks(self):
        self.on()
        texts, step = [], self.x.step
        with mock.patch.object(self.x, "step", lambda *a, **k: (step(*a, **k), texts.append(k.get("text") or (a[3] if len(a) > 3 else "")))):
            server.preload()
        self.assertEqual((texts[0] or texts[1], self.x.running(), server.CALCULATOR.waiting()), ("Your character", False, 0))
        self.assertLessEqual(set(filter(None, texts)), set(loading.STEPS))
        n = len(self.process.asked)
        self.assertEqual([server.pob_supports()["pending"], server.pob_wanted()["pending"], server.pob_tree()["pending"], server.pob_status()["checking"]], [0, 0, 0, False])
        self.assertEqual([server.craft_pending(where, d["id"]) for where, items in (("loot", server.read_drops()), ("kept", server.read_kept())) for d in items if server.craft_pending(where, d["id"])], [])
        self.assertEqual(len(self.process.asked), n, "nothing is calculated twice")

    def notes(self) -> list:
        return [p["note"] for p in self.x.shown()["parts"] if p["note"]]

    def crafting(self) -> int:
        """How many items with something to craft are not calculated yet."""
        with server.CALCULATOR.ahead():
            n = sum(bool(server.craft_pending(where, id_)) for where, ids in (("worn", [s["slot"] for s in server.craft_worn()["slots"]]), ("kept", [d["id"] for d in server.read_kept()])) for id_ in ids)
        server.CALCULATOR.not_now()
        return n

    def test_crafting_waits_for_the_end_of_the_game(self):
        self.on()
        self.game = True
        self.assertFalse(server.preload())
        self.assertEqual((self.notes(), server.CALCULATOR.waiting(), server.pob_supports()["pending"], server.pob_wanted()["pending"]), ([server.CRAFTING_LATER], 0, 0, 0), "everything else is there")
        self.assertGreater(self.crafting(), 0)
        self.game = False
        self.assertTrue(server.preload())
        self.assertEqual((self.notes(), self.crafting()), ([], 0))
        self.game = True
        self.assertTrue(server.preload(), "there is nothing left to put off")
        self.assertEqual(self.notes(), [])

    def test_crafting_stops_when_the_game_comes_to_the_front(self):
        self.on()
        real, seen = server.CALCULATOR.wait, []

        def wait(seconds):
            if self.x.shown()["parts"][-1]["text"] == loading.STEPS[-1]:
                self.game = True
                seen.append(1)
            time.sleep(.002) if self.game else real(seconds)
        with mock.patch.object(server.CALCULATOR, "wait", wait), mock.patch.object(self.process, "ask", lambda p, *x, real=self.process.ask: time.sleep(.01) or real(p, *x)):
            self.assertFalse(server.preload())
        self.assertEqual((len(seen), self.notes(), self.x.running()), (1, [server.CRAFTING_LATER], False))

    def test_without_path_of_building(self):
        server.preload()
        self.assertEqual((self.x.shown()["parts"], self.process.asked), ([], []))

    def test_numbers_that_cannot_be_believed_end_it(self):
        self.on()
        self.process.stats = {**self.process.stats, "Life": 1}
        server.preload()
        self.assertEqual((self.x.running(), server.CALCULATOR.waiting()), (False, 0))
        self.assertEqual(([p["state"] for p in self.x.shown()["parts"]], self.notes()), (["done"], [server.NO_NUMBERS]))

    def test_a_program_that_does_not_start_has_failed(self):
        self.on()
        with mock.patch.object(self.process, "ask", mock.Mock(side_effect=OSError("it does not start"))):
            server.preload()
        self.assertEqual([p["state"] for p in self.x.shown()["parts"]], ["failed"])

    def test_a_number_that_never_comes_does_not_hold_it_up(self):
        self.on()
        with mock.patch.object(server, "STUCK_S", .1), mock.patch.object(server, "pob_supports", lambda: {"pending": 1}):
            server.preload()
        self.assertEqual({p["state"] for p in self.x.shown()["parts"]}, {"done"})

    def test_an_error_does_not_leave_the_bar_open(self):
        self.on()
        with mock.patch.object(server, "pob_wanted", mock.Mock(side_effect=KeyError("x"))), self.assertRaises(KeyError):
            server.preload()
        self.assertEqual((self.x.running(), [p["state"] for p in self.x.shown()["parts"]]), (False, ["failed"]))

    def test_an_error_before_it_begins(self):
        """For example a file with a completely different shape. At the start the parts are planned before that."""
        self.x.plan("quests", "calculations")
        self.assertEqual(self.loop(KeyError("x")), 0)
        self.assertEqual({p["id"]: p["state"] for p in self.x.shown()["parts"]}, {"quests": "failed", "calculations": "failed"})

    def loop(self, *keys, everything=True, game=()) -> int:
        """How often everything is loaded if these are the keys, one after the other. game: whether it is in front, each time the loop looks."""
        class End(BaseException):
            pass
        with mock.patch.object(server, "preload_key", mock.Mock(side_effect=[*keys, End])), mock.patch.object(server, "preload", return_value=everything) as work, mock.patch.object(server, "playing", mock.Mock(side_effect=game)), mock.patch.object(server.time, "sleep"), self.assertRaises(End):
            server.preload_loop()
        return work.call_count

    def test_again_when_something_has_changed(self):
        self.assertEqual([self.loop(*k) for k in ("a", "aaaa", "aab", "aabb", "aabcdee", "aabba")], [1, 1, 1, 2, 2, 2], "after a change it waits until nothing else changes")
        self.assertEqual(self.loop(PermissionError(13, "in use"), "a", "a"), 1)

    def test_what_was_put_off_follows(self):
        for game, times in (((True, True, True), 1), ((True, False, False), 2), ((False, True, False), 1), ((False, False, False, False), 3)):
            with self.subTest(game):
                self.assertEqual(self.loop(*"a" * (len(game) + 1), everything=False, game=game), times, "only when the player stays out of the game for a moment")

    def test_what_counts_as_a_change(self):
        self.on()
        before = server.preload_key()
        self.assertEqual(server.preload_key(), before)
        server.CALCULATOR.wait(0), server.pob_status()
        self.assertEqual(server.preload_key(), before, "its own results are no change")
        server.set_slots({"ring1": server.read_gear()[1]["ring2"]})
        self.assertNotEqual(server.preload_key(), before)


class Playing(unittest.TestCase):
    def test_the_game_or_the_overlay_on_top_of_it(self):
        for front, window, playing in (({"game": True, "pid": 5}, "open", True), ({"game": False, "pid": 7}, "open", True), ({"game": False, "pid": 7}, "closed", False), ({"game": False, "pid": 7}, "minimised", False),
                                       ({"game": False, "pid": 9}, "open", False), ({"game": False, "pid": 0}, "unknown", False)):
            with self.subTest(front, window=window), mock.patch.multiple(server, foreground=lambda: front, game_window=lambda: window), mock.patch.dict(server.OVERLAY, pid=7 if front["pid"] else 0):
                self.assertEqual(server.playing(), playing)

    def test_the_overlay_says_who_it_is(self):
        main = (ROOT / "_app/overlay/main.js").read_text(encoding="utf-8")
        self.assertIn("&pid=${process.pid}", main)


class Start(unittest.TestCase):
    """What check_loop() does is over for the bar as well, no matter what goes wrong."""

    def test_the_tree(self):
        x, seen = loading.Loading(), []

        def ensure(class_="Druid", progress=None):
            progress(2, 11)
            seen.append((class_, x.shown()["parts"][0]["finished"]))
        with mock.patch.multiple(server, LOADING=x, OFFLINE=False, read_char=lambda: {"class": "Witch"}, tree_texts=mock.Mock()), mock.patch.object(server.tree, "find_class", lambda t: ({"name": t}, None)), \
                mock.patch.object(server.tree, "DIR", ROOT / "nowhere"), mock.patch.object(server.tree, "ensure", ensure):
            x.plan("tree")
            server.load_tree()
            self.assertEqual((seen, x.shown()["parts"][0]["state"]), ([("Druid", 2), ("Witch", 2)], "done"), "it only knows the classes when it is there")
            x.plan("tree")
            with mock.patch.object(server.tree, "ensure", mock.Mock(side_effect=OSError("no connection"))), mock.patch.object(server.translation, "report"):
                server.load_tree()
            self.assertEqual(x.shown()["parts"][0]["state"], "failed")

    def test_images(self):
        for answer, state in (({"total": 0, "loaded": 0, "missing": 0, "errors": 0}, "done"), ({"total": 9, "loaded": 8, "missing": 0, "errors": 1}, "done"), ({"total": 9, "loaded": 0, "missing": 0, "errors": 9}, "failed"), (OSError("x"), "failed")):
            x = loading.Loading()
            x.plan("images")
            with self.subTest(answer), mock.patch.multiple(server, LOADING=x, images_all=lambda: []), mock.patch.dict(server.STATUS), mock.patch.object(server.translation, "report"), \
                    mock.patch.multiple(server.images, catalog=lambda: {"items": {"a": 1}}, preload=mock.Mock(side_effect=[answer])):
                server.load_images()
                self.assertEqual((x.shown()["parts"][0]["state"], server.STATUS["images"]), (state, {"running": False}))


class Shown(Page):
    PARTS = ["loadingShare", "loadingPercent", "loadingBar", "hideLoading", "loadingCount", "loadingRow", "drawLoading"]
    WORDS = "const L = (s, ...v) => (Array.isArray(s) ? String.raw({ raw: s }, ...v) : s), LS = s => s, esc = s => String(s);"

    def draw(self, *cases) -> list:
        """[[{"running", "parts", "tabs", "closed"}, …], …] → what stands there after each step: [title, text] or None if it is hidden"""
        return self.run_page("loading.js", self.PARTS, self.WORDS + """
            const boxes = {}, LOADING = { parts: [], running: false, tabs: null, seen: false, closed: false }, out = [];
            const $ = s => boxes[s] ||= { hidden: s === '#loading', matches: () => LOADING.over, style: { setProperty() {} }, classList: { toggle() {} }, setAttribute(n, v) { this[n] = v; } }, setTimeout = f => { LOADING.f = f; }, clearTimeout = () => {};
            for (const step of given) {
              if (step.open !== undefined) $('#loading').open = step.open;
              if (step === 'later') LOADING.f(); else { Object.assign(LOADING, step); drawLoading(); }
              if (LOADING.closed) $('#loading').hidden = true;
              out.push($('#loading').hidden ? null : [$('#loading-title').textContent, $('#loading-now').textContent]);
            }
            return out;""", *cases)

    @staticmethod
    def part(name, state, finished=0, total=0, text="", weight=1):
        return {"name": name, "state": state, "finished": finished, "total": total, "text": text, "weight": weight}

    def test_percent(self):
        p = self.part
        r = self.run_page("loading.js", self.PARTS[:2], "return loadingPercent(given);", [], [p("A", "waiting")], [p("A", "done"), p("B", "waiting", weight=3)],
                          [p("A", "failed"), p("B", "working", 1, 3, weight=3)], [p("A", "done")])
        self.assertEqual(r, [0, 0, 25, 50, 100])

    def test_a_run(self):
        p, tabs = self.part, self.part("Tabs", "done")
        work = {"running": True, "parts": [p("Images", "done"), p("Calculations", "working", 5, 10, "Crafting", 2)], "tabs": tabs}
        end = {"running": False, "parts": [p("Images", "done"), p("Calculations", "done")]}
        failed = {"running": False, "parts": [p("Images", "failed"), p("Calculations", "done")]}
        shown = ["Loading 75%", "Calculations: Crafting"]
        self.assertEqual(self.draw([work, end, "later"], [work, failed], [end], [work, {"closed": True}, end, work], [{**work, "parts": [p("Quests", "waiting")], "tabs": None}]),
                         [[shown, ["Everything is loaded", ""], None], [shown, ["Not loaded: Images", "The app tries again by itself."]], [None], [shown, None, None, shown], [["Loading 0%", "Quests"]]])

    def test_closed(self):
        """× is about this run, no matter whether it still works or says how it went: the next one is shown again, from the beginning."""
        work, end = {"running": True, "parts": [self.part("Images", "working", 1, 2)]}, {"running": False, "parts": [self.part("Images", "failed")]}
        begin = {"running": True, "parts": [self.part("Images", "working", 1, 10)]}
        r = self.run_page("loading.js", self.PARTS, self.WORDS + r"""
            const boxes = {}, LOADING = { parts: [], running: false, tabs: null, seen: false, closed: false }, out = [], setTimeout = () => {}, clearTimeout = () => {};
            const $ = s => boxes[s] ||= { hidden: s === '#loading', style: { setProperty() {} }, classList: { toggle() {} }, setAttribute() {} };
            const close = eval(code.match(/^\$\('#loading-close'\)\.addEventListener\('click', (.*?)\);(?:  \/\/.*)?$/m)[1]);
            for (const step of given) {
              if (step === '×') close({ preventDefault() {} }); else { Object.assign(LOADING, step); drawLoading(); }
              out.push($('#loading').hidden ? null : $('#loading-title').textContent);
            }
            return out;""", [work, end, "×", work, end], [work, "×", work, end, begin])
        self.assertEqual(r, [["Loading 50%", "Not loaded: Images", None, "Loading 50%", "Not loaded: Images"], ["Loading 50%", None, None, None, "Loading 10%"]])

    def test_it_never_goes_back(self):
        """After a change of the character everything is calculated again. Only the next run begins at zero."""
        p = self.part
        at = lambda *x: {"running": True, "parts": [p("Images", "done"), p("Calculations", *x)], "tabs": None}  # noqa: E731
        end = {"running": False, "parts": [p("Images", "done"), p("Calculations", "done")]}
        r = self.draw([at("working", 6, 10), at("waiting"), at("working", 5, 10), at("working", 9, 10), end, {"running": True, "parts": [p("Images", "working", 1, 10)]}])[0]
        self.assertEqual([x[0] for x in r], ["Loading 80%", "Loading 80%", "Loading 90%", "Loading 98%", "Everything is loaded", "Loading 10%"])

    def test_it_stays_while_somebody_reads_it(self):
        work, end = {"running": True, "parts": [self.part("Images", "working")]}, {"running": False, "parts": [self.part("Images", "done")]}
        r = self.draw([work, {**end, "open": True}, "later", {"open": False}, "later"], [work, {**end, "over": True}, "later", {"over": False}, "later"])
        self.assertEqual([[x is not None for x in case] for case in r], [[True, True, True, True, False]] * 2)

    def test_a_note_at_the_end(self):
        p = self.part
        end = {"running": False, "parts": [p("Images", "done"), {**p("Calculations", "done"), "note": "Crafting follows."}]}
        self.assertEqual(self.draw([{"running": True, "parts": [p("Images", "working")]}, end])[0][1], ["Everything is loaded", "Crafting follows."])

    def test_the_app_has_quit(self):
        """Nobody knows how far it is any more, so the bar must not say that everything is loaded. It comes back as soon as the app answers again, also after a click on ×."""
        work = {"running": True, "parts": [self.part("Images", "working", 1, 2)]}
        r = self.run_page("loading.js", [*self.PARTS, "askLoading"], self.WORDS + """
            const boxes = {}, LOADING = { parts: [], running: false, tabs: null, seen: false, closed: false, asking: true }, out = [];
            const $ = s => boxes[s] ||= { hidden: s === '#loading', style: { setProperty() {} }, classList: { toggle() {} }, setAttribute() {} }, setTimeout = () => {}, clearTimeout = () => {};
            const api = async () => { const d = given[out.length]; if (!d) throw new Error('Failed to fetch'); return d; };
            return (async () => {
              for (const d of given) {
                if (d === '×') { LOADING.closed = true; $('#loading').hidden = true; }
                else await askLoading();
                out.push([$('#loading').hidden ? null : $('#loading-title').textContent, LOADING.asking]);
              }
              return out;
            })();""", [work, None, work], [work, "×", work, None, work])
        self.assertEqual(r, [[["Loading 50%", True], [None, False], ["Loading 50%", True]], [["Loading 50%", True], [None, True], [None, True], [None, False], ["Loading 50%", True]]])

    def test_the_tabs_count_as_well(self):
        p = self.part
        work = {"running": True, "parts": [p("Images", "working", 1, 2)], "tabs": p("Tabs", "working", 4, 8)}
        self.assertEqual(self.draw([work, {"running": False, "parts": [p("Images", "done")]}, {"tabs": p("Tabs", "done")}], [{"tabs": p("Tabs", "working", 4, 8)}]),
                         [[["Loading 50%", "Images: 1 of 2"], ["Loading 75%", "Tabs: 4 of 8"], ["Everything is loaded", ""]], [None]], "alone they are over at once")


if __name__ == "__main__":
    unittest.main()
