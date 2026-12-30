"""Passive points and quests out of the game log. Run: python -m unittest discover tests"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_app"))
import tree_log  # noqa: E402

# start – a – b – c – d, a – x – y, s – p: and two ascendancies
EDGES = [("start", "a"), ("a", "b"), ("b", "c"), ("c", "d"), ("a", "x"), ("x", "y"), ("b", "at"), ("as1", "o1"), ("as2", "p1")]
K = {k: {"t": "normal", "n": k.upper(), "s": []} for k in ("a", "b", "c", "d", "x", "y")}
K.update(start={"t": "start"}, at={"t": "attribute", "n": "Attribute", "s": []}, as1={"t": "asc-start", "a": "One"}, as2={"t": "asc-start", "a": "Two"},
         o1={"t": "notable", "n": "O1", "a": "One"}, p1={"t": "notable", "n": "P1", "a": "Two"})
NB = {}
for one, two in EDGES:
    NB.setdefault(one, set()).add(two)
    NB.setdefault(two, set()).add(one)


class Clicks(unittest.TestCase):
    def setUp(self):
        self.current = {"nodes": {"a": "main", "b": "main"}, "attributes": {}}
        self.time = 0

    def click(self, clicks: str, sitting: str = "1", target: dict | None = None) -> tree_log.Follower:
        f = tree_log.Follower(self.current, K, NB, "start", target)
        for c in clicks.split():
            self.time += 1
            f.follow([(f"2026-12-20 10:00:00 {self.time:012d}", c[0], c[1:], sitting)])
        return f

    def nodes(self) -> str:
        return " ".join(sorted(self.current["nodes"]))

    def question(self, ask: bool = True):
        q = tree_log.Follower(self.current, K, NB, "start").question()
        return (" ".join(sorted(q["gone"])), " ".join(sorted(q["new"]))) if q and q["ask"] == ask else None

    def last(self):
        """The last change, shown without a question."""
        return self.question(ask=False)

    def test_new_points(self):
        self.assertEqual(self.click("+c +d").new, ["c", "d"])
        self.assertEqual((self.nodes(), self.question()), ("a b c d", None))

    def test_new_points_that_were_cancelled(self):
        self.click("+c +d")
        self.assertEqual((self.nodes(), self.last()), ("a b c d", ("", "c d")))
        self.click("").answer(False)
        self.assertEqual((self.nodes(), self.last()), ("a b", None))
        self.click("+c")
        self.click("+x", "2")  # the last change is x now, nothing speaks against c
        self.assertEqual((self.nodes(), self.last()), ("a b c x", ("", "x")))
        self.click("").answer(False)
        self.assertEqual(self.nodes(), "a b c")

    def test_a_question_is_about_what_has_happened(self):
        """Without y the point e is only possible as long as c is there, so “taking c back” looks cancelled. The next click shows that you have y: now the question has to name c."""
        near = {**NB, "c": NB["c"] | {"e"}, "y": NB["y"] | {"e", "z"}, "e": {"c", "y"}, "z": {"y"}}
        for confirmed, nodes in ((True, "a b e x y z"), (False, "a at b c x y z")):
            with mock.patch.dict(K, {k: {"t": "normal", "n": k.upper(), "s": []} for k in "ez"}), mock.patch.dict(NB, near):
                self.current = {"nodes": dict.fromkeys(("a", "at", "b", "c", "d", "x"), "main"), "attributes": {}}
                self.click("-d +y"), self.click("-at -c +e", "2")
                self.assertEqual(self.question(), ("d", "y"))
                self.click("+z", "3")
                self.assertEqual(self.question(), ("at c", "e"))
                self.click("", "3").answer(confirmed)
                self.assertEqual((self.nodes(), self.question()), (nodes, None))

    def test_new_points_that_were_a_rebuild(self):
        """With d still there, e only looks like a new point: c has to stay for d. Your answer says that d is gone, so c is as well, if you have confirmed that. It was taken out without a question."""
        near = {**NB, "c": NB["c"] | {"e"}, "y": NB["y"] | {"e"}, "e": {"c", "y"}, "s": {"start"}, "start": NB["start"] | {"s"}}
        with mock.patch.dict(K, {k: {"t": "normal", "n": k.upper(), "s": []} for k in "es"}), mock.patch.dict(NB, near):
            for later, confirmed, nodes in (("+at", False, "a at b c x y"), ("+at", True, "a at b e x y"), ("", False, "a at b c x y"), ("+at +s", False, "a at b c s x y"), ("+at +s", True, "a at b e s x y")):
                self.current = {"nodes": dict.fromkeys(("a", "at", "b", "c", "d", "x"), "main"), "attributes": {}}
                self.click("-d +y"), self.click("-c +e", "2")
                for sitting, c in enumerate(later.split(), 3):
                    self.click(c, str(sitting))
                s = " s" if "s" in later else ""
                self.assertEqual((self.nodes(), self.question()), (f"a at b c d e{s} x", ("d", "y")))
                self.click("").answer(True)
                self.assertEqual((self.nodes(), self.question()), (f"a at b c{s} x y", ("c", "e")))
                self.click("").answer(confirmed)
                self.assertEqual((self.nodes(), self.question()), (nodes, None))

    def test_new_points_from_before_the_last_two_changes_are_certain(self):
        for k in ("c", "x", "at"):  # none of them needs another one
            self.click(f"+{k}", k)
        for nodes, last in (("a at b c x", ("", "at")), ("a b c x", ("", "x")), ("a b c", None)):
            self.assertEqual((self.nodes(), self.last()), (nodes, last))
            self.click("").answer(False)
        self.assertEqual(self.nodes(), "a b c")

    def test_an_ascendancy_that_begins_with_a_free_passive(self):
        """“Sanguimancy” of a Blood Mage costs nothing. If the log does not name it, everything behind it had “no connection to this tree”."""
        more = {**K, "as3": {"t": "asc-start", "a": "Three"}, "s": {"t": "notable", "n": "S", "a": "Three", "f": 1}, "m": {"t": "normal", "n": "M", "a": "Three"}, "n": {"t": "normal", "n": "N", "a": "Three"},
                "u": {"t": "notable", "n": "U", "a": "Three", "f": 1, "u": ["m", "n"]}, "v": {"t": "normal", "n": "V", "a": "Three"}}
        near = {**NB, "as3": {"s", "u"}, "s": {"as3", "m"}, "m": {"s", "n"}, "n": {"m"}, "u": {"as3", "v"}, "v": {"u"}}
        with mock.patch.dict(K, more), mock.patch.dict(NB, near):
            for clicks, nodes in (("+m +n", "a b m n s"), ("+s +m +n", "a b m n s"), ("+m +n -n", "a b m s")):
                self.current = {"nodes": {"a": "main", "b": "main"}, "attributes": {}}
                f = self.click(clicks)
                self.assertEqual((self.nodes(), f.log.get("lost")), (nodes, None), clicks)
            self.assertEqual(self.click("+v").log["lost"], ["v"], "u only comes with m and n, so something is missing")
            for mine, nodes, lost in (("a b", "a b c m s", None), ("a b o1", "a b c o1", ["m"])):  # put aside by an earlier version: it comes now, but never instead of the ascendancy you have since then
                self.current = {"nodes": dict.fromkeys(mine.split(), "main"), "attributes": {}, "log": {"lost": ["m"]}}
                self.click("+c")
                self.assertEqual((self.nodes(), self.current["log"].get("lost")), (nodes, lost))

    def test_set_and_taken_back(self):
        self.click("+c -c")  # a wrong click, or you confirmed it and cancelled the second change
        self.assertEqual((self.nodes(), self.last()), ("a b", ("c", "")))
        self.click("").answer(False)
        self.assertEqual((self.nodes(), self.last()), ("a b c", None))

    def test_a_real_sequence_of_a_player(self):
        self.current["nodes"].update(c="main", d="main")
        self.click("-d -c")
        self.assertEqual((self.nodes(), self.question()), ("a b c d", ("c d", "")))
        self.click("").answer(True)  # confirmed
        self.assertEqual((self.nodes(), self.question()), ("a b", None))
        self.click("+c +d")  # cancelled
        self.assertEqual((self.nodes(), self.last()), ("a b c d", ("", "c d")))
        self.click("+c +d")  # confirmed
        self.assertEqual((self.nodes(), self.last()), ("a b c d", ("", "c d")))
        self.click("-d -c", "2")  # cancelled: the points are still there, and the app asks
        self.assertEqual((self.nodes(), self.question()), ("a b c d", ("c d", "")))
        self.click("").answer(False)
        self.assertEqual((self.nodes(), self.question(), self.last()), ("a b c d", None, None))

    def test_the_same_without_an_answer(self):
        self.current["nodes"].update(c="main", d="main")
        self.click("-d -c +c +d +c +d")
        self.click("-d -c", "2")
        self.assertEqual((self.nodes(), self.question()), ("a b c d", ("c d", "")))

    def test_a_wrong_click(self):
        self.click("+c -c +x")
        self.assertEqual((self.nodes(), self.question()), ("a b x", None))

    def test_taken_back_set_again_and_cancelled(self):
        """You take back b, change your mind, set it again together with another point, and cancel. b was there before, so it stays."""
        for clicks, shown, cancelled in (("-b +x +b", "a b x", "a b"), ("+x -b +b +c", "a b c x", "a b"), ("-b -a +a +x +b", "a b x", "a b"), ("-b +b", "a b", None)):
            self.setUp()
            self.click(clicks)
            self.assertEqual((self.nodes(), self.question()), (shown, None), clicks)
            if cancelled:
                self.assertEqual(self.last(), ("", " ".join(sorted(set(shown.split()) - set(cancelled.split())))), clicks)
                self.click("").answer(False)
            self.assertEqual((self.nodes(), self.last()), (cancelled or shown, None), clicks)

    def test_everything_taken_back(self):
        """The last point stayed, because a tree without points counted as an impossible one."""
        self.click("-b -a")
        self.assertEqual((self.nodes(), self.question()), ("a b", ("a b", "")))
        self.click("").answer(True)
        self.assertEqual((self.nodes(), self.question()), ("", None))
        self.setUp()
        self.current["nodes"] = {"a": "main", "o1": "main"}
        self.click("-o1 -a +p1")
        self.click("").answer(True)
        self.assertEqual(self.nodes(), "p1", "everything again, with another ascendancy")

    def test_a_rebuild_is_open_until_you_answer(self):
        self.click("-b +x +y")
        self.assertEqual((self.nodes(), self.question()), ("a b", ("b", "x y")))
        self.click("").answer(True)
        self.assertEqual((self.nodes(), self.question()), ("a x y", None))

    def test_a_cancelled_rebuild(self):
        self.click("-b +x")
        self.click("").answer(False)
        self.assertEqual((self.nodes(), self.question()), ("a b", None))

    def test_everything_set_again_is_no_rebuild(self):
        self.click("-b +b")
        self.assertEqual((self.nodes(), self.question()), ("a b", None))

    def test_taking_back_a_point_twice_shows_that_it_was_cancelled(self):
        self.current["nodes"].update(c="main", d="main")
        self.click("-d -c -b -d +x")
        self.assertEqual((self.nodes(), self.question()), ("a b c d", ("d", "x")))

    def test_a_later_click_proves_that_a_rebuild_was_confirmed(self):
        for clicks in ("+y", "+b", "-x"):  # only next to x, taken back before, only there after the rebuild
            with self.subTest(clicks):
                self.setUp()
                self.click("-b +x")
                self.click(clicks, "2")
                if clicks == "-x":  # taking back a point is the next rebuild
                    self.assertEqual((self.nodes(), self.question()), ("a x", ("x", "")))
                else:
                    self.assertEqual((self.nodes(), self.question()), ({"+y": "a x y", "+b": "a b x"}[clicks], None))

    def test_a_later_click_proves_that_a_rebuild_was_cancelled(self):
        for clicks in ("+c", "-b", "+x"):  # only next to b, still there, can be set again
            with self.subTest(clicks):
                self.setUp()
                self.click("-b +x")
                self.click(clicks, "2")
                self.assertEqual((self.nodes(), self.question()), {"+c": ("a b c", None), "-b": ("a b", ("b", "")), "+x": ("a b x", None)}[clicks])

    def test_several_rebuilds_in_a_row(self):
        self.current["nodes"].update(c="main", d="main")
        self.click("-d")
        self.click("-c", "2")  # only possible like this if d is gone, but the app does not check that: both stay open
        self.assertEqual((self.nodes(), self.question()), ("a b c d", ("d", "")))
        self.click("").answer(True)
        self.assertEqual((self.nodes(), self.question()), ("a b c", ("c", "")))
        self.click("").answer(True)
        self.assertEqual((self.nodes(), self.question()), ("a b", None))

    def test_an_answer_means_the_same_in_every_possibility(self):
        """The attribute was taken back. Then it is set and taken back once more, and x is new: a rebuild if the first change was cancelled, only a new point if it was confirmed. After “Yes, confirmed” twice x was missing."""
        for answers, nodes in (((True, True), "a b c x"), ((True, False), "a b c"), ((False, True), "a b c x"), ((False, False), "a at b c")):
            with self.subTest(answers):
                self.setUp()
                self.current["nodes"]["at"] = "main"
                self.click("-at")
                self.click("+at -at +x", "2")
                self.click("+c", "3")
                for answer, asked in zip(answers, (("at", ""), ("" if answers[0] else "at", "x"))):  # confirmed: at was gone before
                    self.assertEqual(self.question(), asked)
                    self.click("").answer(answer)
                self.assertEqual((self.nodes(), self.question()), (nodes, None))

    def test_the_second_rebuild_shows_that_the_first_was_cancelled(self):
        self.current["nodes"].update(x="main", y="main")
        self.click("-y +c")
        self.assertEqual(self.question(), ("y", "c"))
        self.click("-y -x +c +d", "2")  # y was still there, c was not
        self.assertEqual((self.nodes(), self.question()), ("a b x y", ("x y", "c d")))
        self.click("+x", "3")  # and this shows that the second one was confirmed
        self.assertEqual((self.nodes(), self.question()), ("a b c d x", None))

    def test_cancelled_after_new_points(self):
        """The rebuild was cancelled and started again. What of the rest was confirmed before, the log does not say: the app took a guess for certain."""
        for clicks, look in (("+at -b +x -b", "b x"), ("+c +x +c", "c x")):
            self.setUp()
            f = self.click(clicks)
            self.assertEqual((self.nodes(), self.question(), f.log["unsure"]), ("a b", None, look.split()), clicks)

    def test_several_decisions_without_closing_the_tree(self):
        """Of 2,500 made-up games 1,905 ended wrong, and only 988 of them said so. check/tree_games.py plays more of them."""
        f = self.click("+c +x +c")  # c was cancelled, x was confirmed or not
        self.assertEqual((self.nodes(), f.log["unsure"], self.question(), self.last()), ("a b", ["c", "x"], None, None))
        f = self.click("+y", "2")  # only next to x, so x is certain now. c is not
        self.assertEqual((self.nodes(), f.log["unsure"]), ("a b x y", ["c"]))
        f = self.click("+d", "3")  # only next to c
        self.assertEqual((self.nodes(), f.log.get("unsure")), ("a b c d x y", None), "certain by itself, without an answer")

    def test_a_look_settles_it(self):
        for settle, nodes in ((lambda f: f.edited(dict(self.current["nodes"]), everything=True), "a b"), (lambda f: f.edited({**self.current["nodes"], "x": "main"}, everything=True), "a b x"),
                              (lambda f: f.edited(dict.fromkeys("abcx", "main")), "a b c x")):  # “The tree is right”, a screenshot, both points by hand
            self.setUp()
            self.click("+c +x +c")
            settle(self.click(""))
            f = self.click("")
            self.assertEqual((self.nodes(), f.log.get("unsure"), f.doubtful), (nodes, None, []))
        self.click("+at", "2")
        self.assertEqual((self.nodes(), self.last()), ("a at b c x", ("", "at")), "it goes on as before")

    def test_points_without_a_proof_are_named(self):
        """“Planned c, cancelled, planned x, confirmed” is the same in the log as both together. They are shown as before, and named until a later click proves them."""
        f = self.click("+c +x")
        self.assertEqual((self.nodes(), f.doubtful, f.log.get("unsure")), ("a b c x", ["c", "x"], None))
        self.assertEqual(self.click("+y", "2").doubtful, ["c", "y"], "y needs x")
        self.assertEqual(self.click("+d", "3").doubtful, ["y", "d"])
        self.click("").answer(False)  # d was cancelled
        self.assertEqual((self.nodes(), self.click("").doubtful), ("a b c x y", ["y"]))

    def test_new_points_before_a_cancelled_rebuild(self):
        """Set c, took b back, cancelled all of it: after “No, cancelled” c stayed without a word. Now it is the last change, which can be taken back as well."""
        self.click("+x -b")
        self.click("").answer(False)
        self.assertEqual((self.nodes(), self.last()), ("a b x", ("", "x")))
        self.click("").answer(False)
        self.assertEqual((self.nodes(), self.last(), self.click("").doubtful), ("a b", None, []))

    def test_a_file_of_an_earlier_version(self):
        """It has only the possibilities for the questions."""
        self.click("-b +x")
        for k in ("trees", "clicked"):
            del self.current["log"][k]
        f = self.click("+y", "2")
        self.assertEqual((self.nodes(), self.question(), f.doubtful), ("a x y", None, ["y"]))

    def test_made_up_games(self):
        """A few of check/tree_games.py, which plays 2,500 of each kind."""
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "check"))
        import tree_games
        for several in (False, True):
            for number in range(150):
                end, says, mixed = tree_games.game(number, several)
                self.assertTrue(end == "right" or says and (several or mixed), (number, several))

    def test_a_point_that_fits_both_is_taken_over_at_once(self):
        self.current["nodes"].update(x="main")
        self.click("-b")
        f = self.click("+y", "2")
        self.assertEqual((f.new, self.nodes(), self.question()), (["y"], "a b x y", ("b", "")))
        self.click("").answer(True)
        self.assertEqual((self.nodes(), self.question()), ("a x y", None))

    def test_a_point_without_a_connection_is_a_hint_until_the_link_is_there(self):
        self.click("+d")
        self.assertEqual((self.nodes(), self.current["log"]["lost"]), ("a b", ["d"]))
        self.click("+c")
        self.assertEqual((self.nodes(), self.current["log"].get("lost")), ("a b c d", None))

    def test_several_points_without_a_connection(self):
        """One point was the missing link for two others, or for one that leads to the next: from then on the app took nothing over any more."""
        for clicks in ("+c +at +b", "+c +d +b", "+d +at +c +b", "+at +d +c +b"):
            self.current = {"nodes": {"a": "main"}, "attributes": {}}
            for c in clicks.split():
                self.click(c)
            f = self.click("+x")
            self.assertEqual((self.nodes(), f.log.get("lost")), (" ".join(sorted({"a", "x", *clicks.replace("+", "").split()})), None), clicks)

    def test_an_empty_tree_starts_at_the_class(self):
        self.current["nodes"].clear()
        self.click("+c +a +b")
        self.assertEqual((self.nodes(), self.current["log"].get("lost")), ("a b", None))

    def test_attributes(self):
        self.click("+at", target={"nodes": {"at": "set1"}, "attributes": {"at": "int"}})
        self.assertEqual((self.current["nodes"]["at"], self.current["attributes"]), ("set1", {"at": "int"}))
        self.click("+at", "2")  # chosen again without taking it back: the app cannot know more
        self.assertEqual(self.current["attributes"], {"at": "int"})
        self.click("-at +at", "3")  # that is how you change it
        self.assertEqual((self.current["attributes"], self.question()), ({}, None))

    def test_another_ascendancy(self):
        self.click("+o1")
        self.assertEqual(self.nodes(), "a b o1")
        self.click("+p1", "2")
        self.assertEqual(self.nodes(), "a b p1")

    def test_changing_the_tree_yourself(self):
        self.click("-b +x")
        self.click("").edited({**self.current["nodes"], "at": "main"})  # has nothing to do with the question
        self.assertEqual((self.nodes(), self.question()), ("a at b", ("b", "x")))
        until = self.current["log"]["until"]
        self.click("").edited({**self.current["nodes"], "x": "main"})
        self.assertEqual((self.nodes(), self.question(), self.current["log"]["until"]), ("a at b x", None, until))
        self.click("+d", "2")
        self.click("").edited({"a": "main"}, everything=True)
        self.assertEqual((self.nodes(), "lost" in self.current["log"]), ("a", False))

    def test_changing_what_only_your_answer_makes_a_question(self):
        """As long as the app asks about d and y, c only goes if you have confirmed that. Without c in your own tree there is nothing left to ask."""
        near = {**NB, "c": NB["c"] | {"e"}, "y": NB["y"] | {"e"}, "e": {"c", "y"}}
        with mock.patch.dict(K, {"e": {"t": "normal", "n": "E", "s": []}}), mock.patch.dict(NB, near):
            for other, asked in (("x", ("d", "y")), ("c", None)):  # x has nothing to do with any of it
                self.current = {"nodes": dict.fromkeys(("a", "at", "b", "c", "d", "x"), "main"), "attributes": {}}
                self.click("-d +y"), self.click("-c +e", "2"), self.click("+at", "3")
                self.click("", "3").edited({k: v for k, v in self.current["nodes"].items() if k != other})
                self.assertEqual((other in self.nodes().split(), self.question()), (False, asked))

    def test_a_weapon_set_you_choose_yourself(self):
        """The log does not know it. With the next area you entered, a new point was one for both sets again."""
        def choose(**kinds):  # as server.save_tree
            nodes = {**self.current["nodes"], **kinds}
            self.click("").edited(nodes)
            self.current["nodes"] = nodes
        self.click("+c")
        choose(c="set1")
        self.click("").follow([])
        self.assertEqual(self.current["nodes"], {"a": "main", "b": "main", "c": "set1"})
        self.click("+d -b +x", "2")  # and while the app asks about something else
        self.assertEqual(self.current["nodes"], {"a": "main", "b": "main", "c": "set1", "d": "main"})
        choose(d="set2", a="set1")
        self.click("").answer(True)
        self.assertEqual(self.current["nodes"], {"a": "set1", "c": "set1", "d": "set2", "x": "main"})

    def test_unknown_points_do_no_harm(self):
        self.click("+new -new -d")
        self.assertEqual((self.nodes(), self.question()), ("a b", None))

    def test_points_in_use(self):
        self.assertEqual(tree_log.spent({"a": "main", "b": "set1", "c": "set2", "d": "set2", "o1": "main"}, K), 3)


class Lines(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path, self.lines = Path(d.name) / "Client.txt", []

    def write(self, *texts: str, time: str = "10:00:00") -> None:
        for x in texts:
            self.lines.append(f"2026/12/20 {time} {1000 + len(self.lines)} abc [INFO Client 1] {x}")
        self.path.write_text("\n".join(self.lines) + "\n", encoding="utf-8")

    def read(self, since: str = "") -> dict:
        return tree_log.read(self.path, since, "Me", lambda text: "Me" if text.startswith(": Me ") else None)

    def clicks(self, since: str = "") -> str:
        return " ".join(c[1] + c[2] for c in self.read(since)["clicks"])

    LOGIN, ME, SOMEBODY = "Async connecting to fra.login.pathofexile2.com:1", ": Me (Druid) is now level 2", ": Somebody (Witch) is now level 9"
    SET, BACK = "Successfully allocated passive skill id: {}, name: Physical Damage", "Successfully unallocated passive skill id: {}, name: Physical Damage"

    def test_clicks_and_chat(self):
        self.write(self.LOGIN, self.ME, self.SET.format("a1"), self.BACK.format("b2_"), "#Somebody: Successfully allocated passive skill id: c3, name: x",
                   "@From Somebody: Successfully allocated passive skill id: d4, name: x")
        self.assertEqual(self.clicks(), "+a1 -b2_")

    def test_only_what_is_new(self):
        self.write(self.LOGIN, self.ME, self.SET.format("a1"))
        last = self.read()["last"]
        self.write(self.SET.format("b2"))  # in the same second
        self.assertEqual((self.clicks(last), self.clicks()), ("+b2", "+a1 +b2"))

    def test_other_characters(self):
        self.write(self.LOGIN, self.SET.format("a1"), self.ME, self.SET.format("a2"), self.SOMEBODY, self.SET.format("a3"),  # a party
                   self.LOGIN, self.SET.format("b1"), self.SOMEBODY, self.SET.format("b2"),  # another character of yours
                   self.LOGIN, self.SET.format("c1"))  # nobody has said who it is: the point has to fit the tree
        self.assertEqual(self.clicks(), "+a1 +a2 +a3 +c1")

    def test_points_from_quests_in_any_language(self):
        for a, b in ((": You have received 2 Passive Skill Points.", ": You have received 2 Weapon Set Passive Skill Points."),
                     (": 패시브 스킬 포인트 2점을 받았습니다.", ": 무기 세트 패시브 스킬 포인트 2점을 받았습니다.")):
            with self.subTest(a):
                self.lines = []
                self.write(self.LOGIN, self.ME, 'Generating level 5 area "G1_11" with seed 1', "[SCENE] Set Source [Hunting Grounds]", a, b)
                self.assertEqual([p[1:] for p in self.read()["points"]], [(2, "G1_11", "Hunting Grounds")])

    def test_an_act_is_no_place(self):
        """In a game in English the quest is found through the name of the area. With the line “Act 2” after it, the app looked in the act of the character."""
        self.write(self.LOGIN, self.ME, 'Generating level 5 area "G2_town" with seed 1', "[SCENE] Set Source [The Ardura Caravan]")
        for line in ("Act 2", "Akt 2", "2장", "(null)", "(unknown)"):
            self.write(f"[SCENE] Set Source [{line}]", ": You have received 2 Passive Skill Points.", ": You have received 2 Weapon Set Passive Skill Points.")
        self.assertEqual([p[1:] for p in self.read()["points"]], [(2, "G2_town", "The Ardura Caravan")] * 5)
        self.assertEqual(tree_log.places(self.path), {("G2_town", "The Ardura Caravan")})

    def test_other_messages_are_no_points(self):
        self.write(self.LOGIN, self.ME, ": 3 Items identified", ": 3 Items identified", ": 5 Items identified", ": 1 Item identified", ": Trade accepted.", ": Trade accepted.")
        self.write(": You have received 2 Passive Skill Points.")
        self.write(": You have received 2 Weapon Set Passive Skill Points.", time="10:00:09")
        self.assertEqual(self.read()["points"], [])

    def test_a_sitting_ends_with_a_new_area_or_level(self):
        self.write(self.LOGIN, self.SET.format("a"), self.SET.format("b"), 'Generating level 5 area "G1_11" with seed 1', self.SET.format("c"), self.ME, self.SET.format("d"))
        s = [c[3] for c in self.read()["clicks"]]
        self.assertEqual((s[0] == s[1], len(set(s))), (True, 3))

    def test_a_level_up_of_somebody_else_ends_no_sitting(self):
        """In a party. “I cancelled that” only took back what you had set after it."""
        self.write(self.LOGIN, self.ME, self.SET.format("a"), self.SOMEBODY, self.SET.format("b"))
        s = [c[3] for c in self.read()["clicks"]]
        self.assertEqual(s[0], s[1])

    def test_a_closed_window_ends_a_sitting(self):
        self.write(self.LOGIN, self.ME, self.SET.format("a"), "Atlas input suspension DISABLED", self.BACK.format("a"))
        s = [c[3] for c in self.read()["clicks"]]
        self.assertNotEqual(s[0], s[1])

    def test_a_long_log(self):
        self.write(self.LOGIN, self.SOMEBODY, *["#Somebody: " + "x" * 200] * 6000, self.SET.format("a"))  # the login is more than a megabyte back
        self.assertEqual(self.clicks(), "")
        self.assertEqual(self.clicks("2026-12-20 09:00:00"), "")


if __name__ == "__main__":
    unittest.main()
