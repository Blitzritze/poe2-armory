"""What killed you, read from a screenshot. Run: python -m unittest discover tests"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "_app"), str(ROOT / "tests")]
import deaths  # noqa: E402
import server  # noqa: E402
from test_kept import gloves  # noqa: E402
from test_page import STATIC, Page  # noqa: E402
from test_pob_calc import WithApp  # noqa: E402

try:
    import death_image
    import numpy as np
    from PIL import Image, ImageDraw
except ImportError:
    death_image = None

BARS = [{"taken": .85, "all": 1}, {"taken": .0375, "all": .15}, *({"taken": 0, "all": 0} for _ in range(3))]
TEXTS = ["TAKEN 1,109 DAMAGE IN 5.3 SECONDS", "1062 PHYSICAL", "47 FIRE", "O COLD", "O LIGHTNING", "0 CHAOS", "HITS TAKEN: 11"]
TEXTS += [TEXTS[0], TEXTS[6]]  # read twice
NOTHING = {"damage": None, "seconds": None, "hits": None}
NO_DAMAGE = {"taken": 0, "all": 0}


class Numbers(unittest.TestCase):
    def test_every_way_to_write_them(self):
        for text, found in (("TAKEN 1159 DAMAGE IN 5.3 SECONDS", [1159, 5.3]), ("1.159 Schaden in 5,3 Sekunden", [1159, 5.3]), ("1,159", [1159]), ("12\u202f345", [12345]), ("O COLD", [0]), ("COLD", []), ("", [])):
            with self.subTest(text):
                self.assertEqual(deaths.numbers(text), found)

    def test_a_whole_summary(self):
        s = deaths.summary(BARS, TEXTS)
        self.assertEqual({k: s[k] for k in NOTHING}, {"damage": 1109, "seconds": 5.3, "hits": 11})
        self.assertEqual(s["kinds"], [{"kind": "physical", "share": .958, "mitigated": .15, "damage": 1062}, {"kind": "fire", "share": .042, "mitigated": .75, "damage": 47}])
        self.assertEqual(deaths.line(s), "1109 damage in 5.3 seconds, 11 hits: 96% physical (15% of it mitigated), 4% fire (75% of it mitigated)")

    def test_a_number_that_does_not_fit_is_not_used(self):
        """The shares come from the bars then, they are right in any case."""
        wrong = {"a digit is missing": (1, "106 PHYSICAL"), "read as another one": (2, "417 FIRE"), "not read": (1, "PHYSICAL"), "the sum is another one": (0, "TAKEN 7109 DAMAGE IN 5.3 SECONDS")}
        for name, (i, text) in wrong.items():
            with self.subTest(name):
                s = deaths.summary(BARS, [text if n == i else t for n, t in enumerate(TEXTS)])
                self.assertEqual({k: s[k] for k in NOTHING}, NOTHING)
                self.assertEqual([(k["kind"], k["share"], k["damage"]) for k in s["kinds"]], [("physical", .958, None), ("fire", .042, None)])
        self.assertEqual(deaths.line(deaths.summary(BARS, [])), "96% physical (15% of it mitigated), 4% fire (75% of it mitigated)")

    def test_a_number_read_in_pieces(self):
        """With only one kind of damage every number fits its bar, and a small one also fits the seconds."""
        fire = [NO_DAMAGE, {"taken": 1, "all": 1}, *[NO_DAMAGE] * 3]
        for text in ("4. 13 FIRE", "4 13 FIRE", "4.13 FIRE", "4|13 FIRE"):
            with self.subTest(text):
                s = deaths.summary(fire, ["TAKEN 413 DAMAGE IN 7.2 SECONDS", "0 PHYSICAL", text, "0 COLD", "0 LIGHTNING", "0 CHAOS", "HITS TAKEN: 8"])
                self.assertEqual({k: s[k] for k in NOTHING}, NOTHING)
        for text, damage in (("411 FIRE", 411), ("4ll FIRE", None)):
            with self.subTest(text, seconds="7.0"):
                s = deaths.summary(fire, ["TAKEN 411 DAMAGE IN 7.0 SECONDS", "0 PHYSICAL", text, "0 COLD", "0 LIGHTNING", "0 CHAOS", "HITS TAKEN: 8", "TAKEN 411 DAMAGE IN 7.0 SECONDS", "HITS TAKEN: 8"])
                self.assertEqual((s["damage"], s["seconds"]), (damage, damage and 7))

    def test_the_seconds_are_not_the_damage(self):
        """Every number is rounded, so a few points more or less still fit. With very little damage the seconds could be it as well. Then no number is better than a wrong one."""
        for title, fire in (("TAKEN 28 DAMAGE IN 31.0 SECONDS", "28 FIRE"), ("TAKEN 4ll DAMAGE IN 7.0 SECONDS", "4ll FIRE"), ("TAKEN 4ll DAMAGE IN 2.1 SECONDS", "4ll FIRE")):
            with self.subTest(title):
                s = deaths.summary([NO_DAMAGE, {"taken": 1, "all": 1}, *[NO_DAMAGE] * 3], [title, "0 PHYSICAL", fire, "0 COLD", "0 LIGHTNING", "0 CHAOS", "HITS TAKEN: 8"])
                self.assertEqual({k: s[k] for k in NOTHING}, NOTHING)

    def test_only_the_hits_are_missing(self):
        s = deaths.summary(BARS, [*TEXTS[:6], "", TEXTS[7], ""])
        self.assertEqual((s["damage"], s["hits"], deaths.how(s, 1000)), (1109, None, ""))

    def test_seconds_and_hits_need_two_equal_readings(self):
        """No bar shows whether they are right."""
        for n, text, found in ((7, "TAKEN 1,109 DAMAGE IN 5.8 SECONDS", (None, 11)), (7, "1109 5.3", (5.3, 11)), (7, "", (None, 11)), (8, "HITS TAKEN: 17", (5.3, None)), (8, "11", (5.3, 11)), (8, "1 1", (5.3, None))):
            with self.subTest(text):
                s = deaths.summary(BARS, [text if i == n else t for i, t in enumerate(TEXTS)])
                self.assertEqual((s["damage"], s["seconds"], s["hits"]), (1109, *found))

    def test_something_lies_on_a_bar(self):
        """Then only the numbers can say how long it is, and nobody knows what was mitigated."""
        hidden = [{**BARS[0], "taken": .3, "covered": True}, *BARS[1:]]
        s = deaths.summary(hidden, TEXTS)
        self.assertEqual([(k["kind"], k["share"], k["mitigated"]) for k in s["kinds"]], [("physical", .958, None), ("fire", .042, .75)])
        self.assertEqual(deaths.line(s), "1109 damage in 5.3 seconds, 11 hits: 96% physical, 4% fire (75% of it mitigated)")
        alone = [{"taken": .4, "all": .4, "covered": True}, *[NO_DAMAGE] * 4]
        self.assertEqual(deaths.summary(alone, ["TAKEN 900 DAMAGE IN 5.3 SECONDS", "900 PHYSICAL", *TEXTS[3:4], "0 COLD", "0 LIGHTNING", "0 CHAOS", *TEXTS[6:]])["damage"], 900)
        for texts in ([], ["", *TEXTS[1:]], [TEXTS[0], "PHYSICAL", *TEXTS[2:]], [TEXTS[0], "1062 PHYSICAL", "470 FIRE", *TEXTS[3:]]):
            with self.subTest(texts), self.assertRaisesRegex(ValueError, "One of the bars cannot be read"):
                deaths.summary(hidden, texts)

    def test_empty_bars(self):
        with self.assertRaisesRegex(RuntimeError, "empty"):
            deaths.summary([{"taken": 0, "all": 0}] * 5, [])

    def test_many_small_or_few_big_hits(self):
        for hits, damage, how in ((11, 1100, "many"), (2, 1100, "big"), (3, 1100, ""), (4, 800, ""), (None, 1100, "")):
            with self.subTest(hits=hits):
                self.assertEqual(deaths.how({"hits": hits, "damage": damage}, 1000), how)
        self.assertEqual(deaths.how({"hits": 11, "damage": 1100}, 0), "", "Life is not known")

    def test_a_mixture_has_no_main_kind(self):
        self.assertEqual(deaths.main_kind({"kinds": [{"kind": "fire", "share": .5}, {"kind": "cold", "share": .5}]}), "")
        self.assertEqual(deaths.main_kind(deaths.summary(BARS, [])), "physical")


class TheSummaryJustRead(Page):
    def test_an_older_picture_is_not_the_latest(self):
        shown = self.run_page("death.js", ["readDeath"], r"""
            const summaries = { '2026-12-15 16:43:47': 'older', '2026-12-15 18:00:00': 'latest' }, shown = [], $ = () => ({}), L = s => s;
            const chooseScreenshot = async () => ({ image: 'x' }), api = async () => ({ summary: { time: '2026-12-15 16:43:47' } });
            const window = { loadDeath: (time = '2026-12-15 18:00:00') => shown.push(summaries[time]) };
            return readDeath({}).then(() => shown);""", 1)[0]
        self.assertEqual(shown, ["older"])

    def test_it_stays_when_the_page_is_drawn_again(self):
        """That happens with every change, for example as soon as the numbers for this summary are there."""
        asked = self.run_page("death.js", [], """
            const code = require('fs').readFileSync(given, 'utf8'), asked = [], window = {}, part = { open: true, addEventListener(name, f) { this.toggle = f; } };
            new Function('window', '$', 'pobPoll', 'L', 'ELEM', code)(window, s => (s === '#death-part' ? part : { addEventListener() {} }), (_, url) => asked.push(decodeURIComponent(url())), s => s, {});
            window.loadDeath();
            window.loadDeath('2026-12-15 10:00');
            window.loadDeath();
            part.toggle();
            window.loadDeath('2026-12-15 18:00');
            window.loadDeath();
            return asked;""", str(STATIC / "death.js"))[0]
        self.assertEqual(asked, ["/api/death", *["/api/death?time=2026-12-15 10:00"] * 3, *["/api/death?time=2026-12-15 18:00"] * 2])


    def test_a_newer_one_from_another_window(self):
        """The chosen one stays until there is a newer death."""
        r = self.run_page("death.js", ["drawDeath"], """
            const asked = [], window = { loadDeath: (...x) => asked.push(x.length) }, boxes = {}, $ = s => boxes[s] ||= {}, L = s => (Array.isArray(s) ? s.join('') : s), DAMAGE = () => ({}), LS = s => s, G = s => s;
            const shortTime = s => s, fmt = s => s, deathHow = () => '', deathHelp = () => '';
            let DEATH_TIME = 'b', DEATH_LATEST = 'c';
            const out = [];
            for (const latest of given) {
              drawDeath({ summary: { time: DEATH_TIME || latest, kinds: [{ kind: 'fire', share: 1, mitigated: null }], level: 1 }, latest, earlier: [] });
              out.push([DEATH_TIME || null, asked.length]);
            }
            return out;""", ["c", "c", "d", "d"])[0]
        self.assertEqual(r, [["b", 0], ["b", 0], [None, 1], [None, 1]])


@unittest.skipUnless(death_image, "needs numpy and Pillow")
class Picture(unittest.TestCase):
    def window(self, width: int, bars: list[dict], size=(1200, 800), at=(300, 200), empty=(14, 14, 14)):
        """Five bars with frames as in the game, drawn by this test. width: from one side of the frame to the other."""
        picture = Image.new("RGB", size, empty)
        d = ImageDraw.Draw(picture)
        x, h, inside = at[0], round(width * death_image.HEIGHT), width - 5
        for i, b in enumerate(bars):
            y = round(at[1] + i * width * death_image.STEP)
            d.rectangle((x, y, x + width, y + h), outline=(142, 125, 78))
            d.rectangle((x + 1, y + 1, x + width - 1, y + h - 1), outline=(3, 3, 3), width=2)
            for k in range(round(inside * b["all"])):
                for j in range(h - 5):
                    d.point((x + 3 + k, y + 3 + j), (126, 116, 88) if k < inside * b["taken"] or (k + j) % 8 < 4 else (40, 36, 28))
        return picture

    def test_the_bars(self):
        for width, empty in ((w, e) for w in (250, 336, 500, 670) for e in ((14, 14, 14), (0, 0, 0))):  # with a high contrast the empty part is really black
            with self.subTest(width=width, empty=empty):
                found, _ = death_image.recognise(self.window(width, BARS, at=(300, 60), empty=empty))
                for bar, there in zip(found, BARS):
                    self.assertAlmostEqual(bar["taken"], there["taken"], delta=.015)
                    self.assertAlmostEqual(bar["all"], there["all"], delta=.025)

    def test_small_pictures(self):
        """The frame is a part of the height, so only two or three rows of pixels are left for the bar. The black line next to them is not a part of it.
        The last bars are far away from the first line of the window: rounded places must not add up there, otherwise a full bar is read as an empty one."""
        for width, top, shares in ((w, t, s) for w in range(101, 200, 3) for t in (20, 20.3, 20.6) for s in ([1, .3, 0, 0, 0], [0, 0, 0, .3, 1])):
            picture, h = Image.new("RGB", (400, 300), (14, 14, 14)), round(width * death_image.HEIGHT)
            for i, all_ in enumerate(shares):
                y = round(top + i * width * death_image.STEP)
                d = ImageDraw.Draw(picture)
                d.rectangle((30, y, 30 + width - 1, y + h - 1), fill=(3, 3, 3), outline=(142, 125, 78))
                if all_:
                    d.rectangle((32, y + 2, 32 + round((width - 4) * all_) - 1, y + h - 3), fill=(126, 116, 88))
            with self.subTest(width=width, top=top, shares=shares):
                bars = death_image.recognise(picture)[0]
                self.assertEqual([round(b["taken"], 1) for b in bars], shares)
                self.assertEqual([round(b["all"], 1) for b in bars], shares)

    def test_another_picture(self):
        four = self.window(336, BARS)
        ImageDraw.Draw(four).rectangle((0, 200 + round(336 * death_image.STEP * 1.5), 1200, 800), fill=(14, 14, 14))
        table = Image.new("RGB", (900, 600), (90, 84, 70))
        for i in range(5):
            y = round(100 + i * 336 * death_image.STEP)
            ImageDraw.Draw(table).rectangle((100, y, 436, y + round(336 * death_image.HEIGHT)), outline=(142, 125, 78))
        for name, picture in (("a list with five lines", table), ("empty", Image.new("RGB", (900, 600), (20, 20, 20))), ("golden", Image.new("RGB", (900, 600), (142, 125, 78))), ("only two of the bars", four)):
            with self.subTest(name), self.assertRaises(ValueError):
                death_image.recognise(picture)

    def test_only_four_bars_can_be_seen(self):
        """They also fit one place further down, and then fire would be physical damage."""
        picture = self.window(336, [NO_DAMAGE, {"taken": 1, "all": 1}, *[NO_DAMAGE] * 3])
        self.assertEqual([b["taken"] > .9 for b in death_image.recognise(picture)[0]], [False, True, False, False, False])
        ImageDraw.Draw(picture).rectangle((280, 180, 660, 240), fill=(14, 14, 14))
        with self.assertRaises(ValueError):
            death_image.recognise(picture)

    def test_a_washed_out_picture(self):
        """As from a display with HDR: black is a dark grey."""
        for black in (0, 12, 20, 28):
            picture = self.window(336, BARS).point([round(black + v * (1 - black / 255)) for v in range(256)] * 3)
            with self.subTest(black=black):
                for bar, there in zip(death_image.recognise(picture)[0], BARS):
                    self.assertAlmostEqual(bar["taken"], there["taken"], delta=.015)
                    self.assertAlmostEqual(bar["all"], there["all"], delta=.025)

    def test_another_brightness_of_the_game(self):
        """The fixed limits of the colours only fit the usual one. In a bright picture the empty part counted as mitigated, in a dark one the frames were not found or a short bar was empty."""
        bars = [{"taken": .3, "all": .6}, NO_DAMAGE, {"taken": .001, "all": .06}, {"taken": 1, "all": 1}, {"taken": .05, "all": .05}]
        for gamma, factor in ((1, .55), (1, .7), (1.6, .75), (1.3, .9), (1, 1.2), (1, 1.4), (1, 1.7), (.8, 1.2), (.65, 1), (.65, 1.35)):
            for width in (250, 336, 600):
                picture = self.window(width, bars, size=(1000, 800), at=(300, 60), empty=(18, 16, 14)).point([min(255, round(factor * 255 * (v / 255) ** gamma)) for v in range(256)] * 3)
                with self.subTest(gamma=gamma, factor=factor, width=width):
                    for bar, there in zip(death_image.recognise(picture)[0], bars):
                        self.assertFalse(bar["covered"])
                        self.assertAlmostEqual(bar["taken"], there["taken"], delta=.015)
                        self.assertAlmostEqual(bar["all"], there["all"], delta=.025)

    def test_what_a_jpeg_adds_beside_the_frame(self):
        """Some pixels of its colour, so the frames began too early and were not read."""
        row, picture = [(300, round(60 + i * 336 * death_image.STEP), 636, round(60 + i * 336 * death_image.STEP) + 19) for i in range(5)], np.asarray(self.window(336, BARS, at=(300, 60)))
        self.assertEqual(death_image.sides(picture, [(a - 3, b, c + 2, d) for a, b, c, d in row]), row)
        self.assertEqual(death_image.sides(picture, row), row)
        inside = [(a + 1, b, c, d) for a, b, c, d in row]
        self.assertEqual(death_image.sides(picture, inside), inside, "the black line is not skipped, the bar behind it is not the frame")

    def test_one_row_of_pixels(self):
        """There the first stripe of the hatched part looks like damage that was taken: a bar of half a pixel was read as 4% of the width. It says that it cannot be read."""
        bars = [{"taken": .004, "all": .4}, {"taken": .5, "all": .5}, NO_DAMAGE, {"taken": .3, "all": .8}, NO_DAMAGE]
        self.assertEqual([b["covered"] for b in death_image.recognise(self.window(112, bars, at=(300, 60)))[0]], [True, False, False, True, False])
        self.assertEqual([b["covered"] for b in death_image.recognise(self.window(150, bars, at=(300, 60)))[0]], [False] * 5)

    def test_a_blurred_picture(self):
        """Made smaller, a line of the frame can lie between two pixels and be too dark to be seen. The bar behind it is not the frame then, and nothing lies on it."""
        sharp, read = self.window(670, BARS, size=(750, 900), at=(31, 27)), 0
        for width in range(210, 421, 7):
            with self.subTest(width=width):
                try:
                    found = death_image.recognise(sharp.resize((round(750 * width / 670), round(900 * width / 670)), Image.Resampling.BILINEAR))[0]
                except ValueError:  # not a single line left of the frame
                    continue
                read += 1
                self.assertEqual([b["covered"] for b in found], [False] * 5)
        self.assertGreater(read, 15)

    def test_a_window_on_a_blurred_picture(self):
        """It hides the upper half of a bar from its middle on. Its edge looked like the line of the frame that is too dark."""
        for colour, width in (((14, 14, 18), 300), ((70, 60, 44), 240), ((70, 60, 44), 270)):
            for how in (Image.Resampling.BILINEAR, Image.Resampling.LANCZOS):
                picture = self.window(670, BARS, size=(750, 900), at=(31, 27))
                ImageDraw.Draw(picture).rectangle((366, -11, 749, 46), fill=colour, outline=(60, 60, 70))
                with self.subTest(colour=colour, width=width, how=how):
                    self.assertTrue(death_image.recognise(picture.resize((round(750 * width / 670), round(900 * width / 670)), how))[0][0]["covered"])

    def test_the_mouse_pointer_on_a_bar(self):
        clean = self.window(336, BARS, at=(300, 200))
        self.assertFalse(any(b["covered"] for b in death_image.recognise(clean)[0]))
        for n, x, y in ((0, 400, 190), (0, 560, 205), (1, 320, 285), (3, 500, 440), (4, 310, 535)):
            for colour, edge in (((200, 168, 104), (40, 30, 15)), ((60, 50, 40), (200, 180, 140)), ((240, 240, 240), (0, 0, 0))):
                picture = clean.copy()
                ImageDraw.Draw(picture).polygon([(x, y), (x + 25, y + 20), (x + 16, y + 21), (x + 27, y + 36), (x + 20, y + 38), (x + 11, y + 25), (x, y + 32)], fill=colour, outline=edge)
                with self.subTest(n=n, x=x, colour=colour):
                    try:
                        found = death_image.recognise(picture)[0]
                    except ValueError:  # too much of the frame is hidden, that is an answer as well
                        self.assertEqual((n, colour), (0, (240, 240, 240)))
                        continue
                    self.assertEqual([b["covered"] for b in found], [i == n for i in range(5)])

    def test_another_window_on_a_bar(self):
        """It can leave one of the two lines of the frame alone, or hide most of both. Then the bar looks shorter than it is."""
        both = {"taken": 1, "all": 1}
        for width in (224, 336, 670):
            clean, h = self.window(width, [NO_DAMAGE, both, NO_DAMAGE, both, NO_DAMAGE], at=(300, 60)), round(width * death_image.HEIGHT)
            self.assertFalse(any(b["covered"] for b in death_image.recognise(clean)[0]))
            y = round(60 + 3 * width * death_image.STEP)
            for name, box in (("the lower line", (300 + width // 2, y + h // 2, 1190, y + 2 * h)), ("the upper line", (300 + width // 2, y - h, 1190, y + h // 2)), ("both", (300 + width // 4, y - h, 1190, y + 2 * h)),
                              ("the beginning", (200, y + h // 2, 300 + width // 2, y + 2 * h))):
                for colour in ((14, 14, 18), (70, 60, 44)):
                    picture = clean.copy()
                    ImageDraw.Draw(picture).rectangle(box, fill=colour, outline=(60, 60, 70))
                    with self.subTest(name, width=width, colour=colour):
                        self.assertEqual([b["covered"] for b in death_image.recognise(picture)[0]], [False, False, False, True, False])

    def test_as_a_program(self):
        with tempfile.TemporaryDirectory() as d:
            self.window(336, BARS).save(Path(d) / "picture.png")
            r = subprocess.run([sys.executable, str(ROOT / "_app/death_image.py"), str(Path(d) / "picture.png"), d], capture_output=True, text=True)
            self.assertEqual(len(json.loads(r.stdout)["bars"]), 5, r.stderr)
            self.assertEqual({p.name for p in Path(d).glob("?.png")}, {f"{i}.png" for i in range(9)})
            self.assertEqual(len(json.loads(r.stdout)["picture"]), 32)


class App(WithApp):
    def setUp(self):
        super().setUp()
        self.result = {"bars": BARS}
        done = lambda *a, **k: type("R", (), {"stdout": json.dumps(self.result), "stderr": ""})()  # noqa: E731
        for p in (mock.patch.object(server.subprocess, "run", done), mock.patch.object(deaths, "read_texts", lambda folder, flags=0: TEXTS), mock.patch.object(server, "dictionary", lambda: None)):
            p.start()
            self.addCleanup(p.stop)
        server.write_json(server.C.deaths, {"deaths": [{"time": "2026-12-15 16:43:47", "area": "Jungle Ruins", "level": 39, "act": 3}]})

    def read(self, time_: str):
        return server.read_death({"image": "data:image/png;base64,AAAA", "name": "x.png", "time": datetime.strptime(time_, server._TIME_FORMAT).timestamp() * 1000})

    def test_it_belongs_to_the_death_in_the_game_log(self):
        self.assertEqual(server.death_answer(), {"summary": None, "pending": 0})
        r = self.read("2026-12-15 16:44:30")
        self.assertEqual([r["summary"][k] for k in ("time", "area", "level", "damage", "hits")], ["2026-12-15 16:43:47", "Jungle Ruins", 39, 1109, 11])
        self.assertEqual((r["main"], r["help"]["kind"], r["earlier"]), ("physical", "physical", ["physical"]))
        self.read("2026-12-15 16:45:00")
        self.assertEqual(len(server.read_json(server.C.deaths, {})["summaries"]), 1, "the same death, read once more")
        for other in ("2026-12-15 16:40:00", "2026-12-15 18:00:00"):
            self.assertEqual([self.read(other)["summary"][k] for k in ("time", "area")], [other, None], "before the death, or much later")
        self.assertEqual(server.death_answer()["summary"]["time"], "2026-12-15 18:00:00", "the latest")
        self.assertEqual(len(server.read_json(server.C.deaths, {})["deaths"]), 1, "no death is counted twice")

    def pasted(self, now: str):
        """A picture from the clipboard has no time."""
        with mock.patch.object(server, "datetime", mock.Mock(wraps=datetime, now=lambda: datetime.strptime(now, server._TIME_FORMAT))):
            return server.read_death({"image": "data:image/png;base64,AAAA"})["summary"]

    def test_the_same_picture_again(self):
        self.result["picture"] = "one"
        first = self.pasted("2026-12-16 12:00:00")
        self.assertEqual(self.pasted("2026-12-16 15:00:00"), first, "nobody has died a second time")
        server.write_json(server.C.deaths, {**server.read_json(server.C.deaths, {}), "deaths": [{"time": "2026-12-16 15:59:00", "area": "X", "level": 40, "act": 3}]})
        self.assertEqual(self.pasted("2026-12-16 16:00:00"), first, "also not after another death")
        self.assertEqual(self.read("2026-12-15 16:00:00")["summary"]["time"], "2026-12-15 16:00:00", "a file says when it was")
        self.assertEqual(len(server.read_json(server.C.deaths, {})["summaries"]), 1)
        self.result["picture"] = "two"
        self.assertEqual(self.pasted("2026-12-16 16:00:00")["area"], "X")
        self.assertEqual(len(server.read_json(server.C.deaths, {})["summaries"]), 2)

    def test_life_at_the_time_of_the_death(self):
        with mock.patch.object(server, "life_now", lambda: 700):
            server.remember_death("2026-12-16 12:00:00", "X", True)
            server.remember_death("2026-12-16 10:00:00", "X")  # read from the log later
        with mock.patch.object(server, "life_now", lambda: 1500):  # some levels later
            self.assertEqual([self.read(t)["summary"]["pool"] for t in ("2026-12-16 12:01:00", "2026-12-16 10:01:00", "2026-12-01 10:00:00")], [700, 0, 0])
            self.assertEqual(self.pasted("2026-12-20 10:00:00")["pool"], 1500, "just now")
            self.assertEqual(self.read("2026-12-01 10:00:00")["how"], "", "nobody knows how large the hits were for you")

    def test_the_level_at_the_time_of_a_death(self):
        """The app was off in the meantime: it only knows the level of before, the game log says the one at that time."""
        slain, level = ": Briarwen has been slain.", ": Briarwen (Druid) is now level {}".format
        lines = lambda *x: [f"2026/12/20 10:00:{i:02d} 1000 abc [INFO Client 1] {z}" for i, z in enumerate(x)]  # noqa: E731
        for known, log, levels in ((30, (slain, level(31), slain, level(32), slain, slain), [30, 31, 32, 32]), (40, (slain,), [40]), (40, (slain, level(12), slain), [11, 12])):
            server.write_json(server.C.character, {**server.read_char(), "name": "Briarwen", "level": known})
            server.C.deaths.unlink(missing_ok=True)
            server.game_log_lines(lines(*log), False)
            with self.subTest(known=known, log=log):
                self.assertEqual([t["level"] for t in server.read_json(server.C.deaths, {})["deaths"]], levels)

    def test_an_act_is_no_area(self):
        """The game log names acts in the same way. The next death was noted in “Act 2” then, and the page showed no quests of the area any more."""
        lines = lambda *x: [f"2026/12/20 10:00:{i:02d} 1000 abc [INFO Client 1] {z}" for i, z in enumerate(x)]  # noqa: E731
        there, act, slain = ('Generating level 20 area "G2_4_1" with seed 1', "[SCENE] Set Source [Keth]"), "[SCENE] Set Source [Act 2]", ": Briarwen has been slain."
        server.write_json(server.C.character, {**server.read_char(), "name": "Briarwen", "act": 1})
        for live in (True, False):
            with self.subTest(live=live), mock.patch.dict(server.STATUS, area=None):
                server.C.deaths.unlink(missing_ok=True)
                server.game_log_lines(lines(*there, act), live)
                self.assertEqual((server.STATUS["area"], server.read_char()["act"]), ("Keth", 2))
                server.game_log_lines(lines(slain), True)
                self.assertEqual(server.read_json(server.C.deaths, {})["deaths"][-1]["area"], "Keth")

    def test_the_name_of_an_area_after_the_loading_screen(self):
        """In another language only its internal name says which area it is. The app reads every two seconds, and the name often came in the next reading."""
        lines = lambda *x: [f"2026/12/20 10:00:{i:02d} 1000 abc [INFO Client 1] {z}" for i, z in enumerate(x)]  # noqa: E731
        with (mock.patch.object(server, "language_of_game", lambda: "ru"), mock.patch.object(server.gamedata, "areas", lambda: {"G4_4_2": "Halls of the Dead"}),
              mock.patch.dict(server._GAME, areas={}), mock.patch.dict(server.STATUS, area=None, area_id=None)):
            for step in (['Generating level 50 area "G4_4_2" with seed 1', "[SCENE] Set Source [(null)]"], ["[SCENE] Set Source [Залы мёртвых]"], [": Briarwen has been slain."]):
                server.game_log_lines(lines(*step), True)
            self.assertEqual((server.STATUS["area"], server.read_json(server.C.deaths, {})["deaths"][-1]["area"]), ("Halls of the Dead", "Halls of the Dead"))

    def test_the_act_in_another_language(self):
        """“Akt 2” was taken for the name of the area you are in, and the act stayed the old one"""
        lines = lambda *x: [f"2026/12/20 10:00:{i:02d} 1000 abc [INFO Client 1] {z}" for i, z in enumerate(x)]  # noqa: E731
        server.write_json(server.C.character, {**server.read_char(), "name": "Briarwen", "act": 1})
        with (mock.patch.object(server, "language_of_game", lambda: "de"), mock.patch.object(server.gamedata, "areas", lambda: {"G2_10_1": "Mawdun Quarry"}),
              mock.patch.dict(server._GAME, areas={}), mock.patch.dict(server.STATUS, area=None, area_id=None)):
            for step in (['Generating level 25 area "G2_10_1" with seed 1', "[SCENE] Set Source [Mawdun-Steinbruch]"], ["[SCENE] Set Source [Akt 2]"], [": Briarwen wurde getötet."]):
                server.game_log_lines(lines(*step), True)
            self.assertEqual((server.STATUS["area"], server.place_in_game("Mawdun Quarry"), server.read_char()["act"]), ("Mawdun Quarry", "Mawdun-Steinbruch", 2))
            self.assertEqual(server.read_json(server.C.deaths, {})["deaths"][-1]["area"], "Mawdun Quarry")

    def test_an_old_picture(self):
        """Only the newest ones are kept. The one that has just been read is shown nevertheless, and not another one in its place."""
        times = lambda: [x["time"] for x in server.read_json(server.C.deaths, {})["summaries"]]  # noqa: E731
        with mock.patch.object(server, "DEATHS_KEPT", 3):
            for day in (20, 18, 22):
                self.read(f"2026-12-{day} 10:00:00")
            r = self.read("2026-12-01 10:00:00")
            self.assertEqual((r["summary"]["time"], r["latest"]), ("2026-12-01 10:00:00", "2026-12-22 10:00:00"))
            self.assertEqual(times(), [f"2026-12-{day} 10:00:00" for day in ("01", 20, 22)])
            self.read("2026-12-21 10:00:00")
            self.assertEqual(times(), [f"2026-12-{day} 10:00:00" for day in (20, 21, 22)])

    def test_the_page_knows_the_latest(self):
        self.read("2026-12-15 18:00:00")
        self.assertEqual(self.read("2026-12-15 16:40:00")["latest"], "2026-12-15 18:00:00")

    def test_another_character_in_the_meantime(self):
        """Reading takes a few seconds. The summary belongs to the character who was played when the picture was chosen."""
        a, b = server.C, server.Paths(self.dir / "B")
        shutil.copytree(a.dir, b.dir)
        server.write_json(b.character, {**server.read_char(), "level": 7})
        before = server.read_json(b.deaths, {})

        def run(*args, **kw):
            server.C = b
            return subprocess.CompletedProcess(args, 0, json.dumps({"bars": BARS}), "")
        with mock.patch.object(server.subprocess, "run", run):
            self.read("2026-12-01 10:00:00")
        self.assertEqual(server.read_json(b.deaths, {}), before)
        self.assertEqual([x["level"] for x in server.read_json(a.deaths, {})["summaries"]], [40])

    def test_the_ai_knows_it(self):
        self.assertIn("has not read in a Death Summary", server.deaths_text())
        self.read("2026-12-15 16:44:30")
        self.assertNotIn("has not read in", server.deaths_text())
        self.assertIn("- 12-15 16:43 Jungle Ruins (Level 39): 1109 damage in 5.3 seconds, 11 hits: 96% physical", server.deaths_text())

    def test_another_picture(self):
        self.result = {"error": "The picture does not show it."}
        with self.assertRaisesRegex(RuntimeError, "does not show it"):
            self.read("2026-12-15 16:44:30")
        self.assertNotIn("summaries", server.read_json(server.C.deaths, {}))

    def test_what_helps(self):
        effect = lambda percent, kind="physical": {"skills": [], "defence": [{"key": kind, "before": 1, "after": 2, "percent": percent}], "other": []}  # noqa: E731
        row = lambda text, percent, taken=False, kind="physical": {"text": text, "groups": [text], "taken": taken, "effect": effect(percent, kind)}  # noqa: E731
        slots = [{"slot": "gloves", "label": "Gloves", "rows": [row("Life", 8), row("Armour", 5, taken=True), row("Fire", 20, kind="fire")], "limits": []}, {"slot": "belt", "label": "Belt", "rows": [row("Life", 9), row("Little", .4)], "limits": []}]
        server.write_kept([{"id": str(i), "text": gloves(n, needs, 50), "time": "2026-12-22 12:00:00", "reason": ""} for i, (n, needs) in enumerate((("Good", 10), ("Too early", 90)))])

        def pob(item, text, comparison, equip, asked):
            for va in comparison["variants"]:
                va["pob"] = effect(11)
        with mock.patch.object(server, "pob_wanted", lambda: {"pob": None, "pending": 0, "slots": slots}), mock.patch.object(server, "pob_ready", lambda: True), mock.patch.object(server, "pob_for", pob), \
                mock.patch.object(server, "add_summary", lambda c, z: None), mock.patch.object(server, "pob_added", lambda slot, x, *_: x["effect"]):
            help_, more = server.death_help("physical")
            self.assertEqual(help_["mods"], [{"text": "Life", "slots": ["Gloves", "Belt"], "percent": 9}], "not what the item has already, and nothing tiny")
            self.assertEqual([(k["name"], k["percent"]) for k in help_["kept"]], [("Good", 11)])
            self.assertEqual((help_["resistance"], more["pending"]), (None, 0))

            def blocked(c, z):
                for va in c["variants"]:
                    va["summary"] = {"tone": "blocked"}
            with mock.patch.object(server, "add_summary", blocked):
                self.assertEqual(server.death_help("physical")[0]["kept"], [], "it cannot be worn")
            self.assertEqual(server.death_help("fire")[0]["resistance"], server.state()["calculated"]["resi"]["fire"]["value"])

    def test_what_helps_on_top_of_the_worn_items(self):
        """The numbers of “What to look for” are for an item without its other modifiers. With these the resistance may be full already, and only a higher limit helps. See tests/test_wanted.py as well."""
        effect = lambda percent: {"skills": [], "defence": [{"key": "fire", "before": 1, "after": 2, "percent": percent}], "other": []}  # noqa: E731
        added = {"All": effect(0), "Limit": effect(8), "Life": effect(9), "Waiting": None}
        rows = [{"text": text, "groups": [group], "taken": False, "effect": effect(percent)} for text, group, percent in (("All", "AllResistances", 40), ("Limit", "MaximumFireResist", 0), ("Life", "IncreasedLife", 10), ("Waiting", "Strength", 4))]
        with mock.patch.object(server, "pob_wanted", lambda: {"pob": None, "pending": 0, "slots": [{"slot": "ring1", "label": "Ring 1", "rows": rows, "limits": []}]}), mock.patch.object(server, "pob_ready", lambda: None), \
                mock.patch.object(server, "pob_added", lambda slot, x, *_: added[x["text"]], create=True):
            help_, more = server.death_help("fire")
        self.assertEqual([(m["text"], m["percent"]) for m in help_["mods"]], [("Life", 9), ("Limit", 8)])
        self.assertEqual(more["pending"], 1)

    def test_the_page_does_not_wait_for_what_cannot_be_calculated(self):
        known, row, asked = {"problems": [], "stats": {}, "sets": {}}, {"kind": "prefix", "name": "Healthy", "text": "+(10-19) to maximum Life"}, mock.Mock(gear={"ring1": "Rarity: Normal\nRuby Ring"})
        for answer, expected in ((None, None), ({"problems": ["Path of Building 2 could not calculate this."]}, {}), ({"refused": True}, {}), ({"stats": {}, "sets": {}}, {"skills": [], "defence": [], "other": []})):
            with mock.patch.object(server.CALCULATOR, "more", lambda *a, **k: answer):
                self.assertEqual(server.pob_added("ring1", row, asked, known), expected)
                self.assertEqual(server.pob_added("belt", row, asked, known), {}, "another character by now, without this item")

    def test_without_path_of_building(self):
        r = self.read("2026-12-15 16:44:30")
        self.assertEqual((r["pob"], r["pending"], r["help"]["mods"], r["help"]["kept"]), (None, 0, [], []))


if __name__ == "__main__":
    unittest.main()
