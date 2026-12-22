"""The bar and everything the app loads before somebody asks for it. Run: python -m unittest discover tests"""
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "_app"), str(ROOT / "tests")]
import loading  # noqa: E402
import pob_calc  # noqa: E402
import server  # noqa: E402
from test_page import Page  # noqa: E402
from test_pob_calc import RING, Calculating, WithApp  # noqa: E402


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


for name in [n for n in dir(Calculating) if n.startswith("test_")]:
    setattr(Order, name, None)  # they run in test_pob_calc


class Ahead(WithApp):
    def setUp(self):
        super().setUp()
        self.x = loading.Loading()
        nodes = {k: {"n": k, "t": t, "s": s, "x": 0, "y": 0} for k, t, s in (("start", "start", []), ("1", "normal", []), ("a", "normal", []), ("N", "notable", ["10% increased Cast Speed"]))}
        for p in (mock.patch.multiple(server, LOADING=self.x, OFFLINE=True), mock.patch.object(server.translation, "problem"), mock.patch.object(server.tree, "_GRAPH", None),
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

    def test_without_path_of_building(self):
        server.preload()
        self.assertEqual((self.x.shown()["parts"], self.process.asked), ([], []))

    def test_numbers_that_cannot_be_believed_end_it(self):
        self.on()
        self.process.stats = {**self.process.stats, "Life": 1}
        server.preload()
        self.assertEqual((self.x.running(), server.CALCULATOR.waiting()), (False, 0))

    def test_a_number_that_never_comes_does_not_hold_it_up(self):
        self.on()
        with mock.patch.object(server, "STUCK_S", .1), mock.patch.object(server, "pob_supports", lambda: {"pending": 1}):
            server.preload()
        self.assertEqual({p["state"] for p in self.x.shown()["parts"]}, {"done"})

    def test_an_error_does_not_leave_the_bar_open(self):
        self.on()
        with mock.patch.object(server, "pob_wanted", mock.Mock(side_effect=KeyError("x"))), self.assertRaises(KeyError):
            server.preload()
        self.assertFalse(self.x.running())

    def loop(self, *keys) -> int:
        """How often everything is loaded if these are the keys, one after the other."""
        class End(BaseException):
            pass
        with mock.patch.object(server, "preload_key", mock.Mock(side_effect=[*keys, End])), mock.patch.object(server, "preload") as work, mock.patch.object(server.time, "sleep"), self.assertRaises(End):
            server.preload_loop()
        return work.call_count

    def test_again_when_something_has_changed(self):
        self.assertEqual([self.loop(*k) for k in ("a", "aaaa", "aab", "aabb", "aabcdee", "aabba")], [1, 1, 1, 2, 2, 2], "after a change it waits until nothing else changes")
        self.assertEqual(self.loop(PermissionError(13, "in use"), "a", "a"), 1)

    def test_what_counts_as_a_change(self):
        self.on()
        before = server.preload_key()
        self.assertEqual(server.preload_key(), before)
        server.CALCULATOR.wait(0), server.pob_status()
        self.assertEqual(server.preload_key(), before, "its own results are no change")
        server.set_slots({"ring1": server.read_gear()[1]["ring2"]})
        self.assertNotEqual(server.preload_key(), before)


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
    PARTS = ["loadingShare", "loadingPercent", "loadingDetail", "loadingRow", "drawLoading"]
    WORDS = "const L = (s, ...v) => (Array.isArray(s) ? String.raw({ raw: s }, ...v) : s), LS = s => s, esc = s => String(s);"

    def draw(self, *cases) -> list:
        """[[{"running", "parts", "tabs", "closed"}, …], …] → what stands there after each step: [title, text] or None if it is hidden"""
        return self.run_page("loading.js", self.PARTS, self.WORDS + """
            const boxes = {}, LOADING = { parts: [], running: false, tabs: null, seen: false, closed: false }, out = [];
            const $ = s => boxes[s] ||= { hidden: s === '#loading', style: { setProperty() {} }, setAttribute(n, v) { this[n] = v; } }, setTimeout = f => { LOADING.f = f; }, clearTimeout = () => {};
            for (const step of given) {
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
        shown = ["Loading 75%", "Calculations: Crafting · 5 of 10"]
        self.assertEqual(self.draw([work, end, "later"], [work, failed], [end], [work, {"closed": True}, end, work], [{**work, "parts": [p("Quests", "waiting")], "tabs": None}]),
                         [[shown, ["Everything is loaded", ""], None], [shown, ["Not loaded: Images", "The app tries again by itself."]], [None], [shown, None, None, shown], [["Loading 0%", "Quests"]]])

    def test_the_tabs_count_as_well(self):
        p = self.part
        work = {"running": True, "parts": [p("Images", "working", 1, 2)], "tabs": p("Tabs", "working", 4, 8)}
        self.assertEqual(self.draw([work, {"running": False, "parts": [p("Images", "done")]}, {"tabs": p("Tabs", "done")}], [{"tabs": p("Tabs", "working", 4, 8)}]),
                         [[["Loading 50%", "Images: 1 of 2"], ["Loading 75%", "Tabs: 4 of 8"], ["Everything is loaded", ""]], [None]], "alone they are over at once")


if __name__ == "__main__":
    unittest.main()
