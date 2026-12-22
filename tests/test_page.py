"""Parts of the page, run with Node.js without a browser. Run: python -m unittest discover tests"""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "_app" / "static"
# Takes these functions out of a script of the page and runs a scenario with them
RUN = r"""
const fs = require('fs'), [file, names, scenario] = process.argv.slice(1), code = fs.readFileSync(file, 'utf8');
const parts = JSON.parse(names).map(n => {
  const m = code.match(new RegExp(`^(?:async )?function ${n}\\([^]*?^}`, 'm'));
  if (!m) throw new Error(`${n} is not in ${file}`);
  return m[0];
});
new Function(parts.join('\n') + '\n' + scenario)();
"""


@unittest.skipUnless(shutil.which("node"), "needs Node.js")
class Page(unittest.TestCase):
    def run_page(self, file: str, names: list[str], scenario: str):
        r = subprocess.run(["node", "-e", RUN, str(STATIC / file), json.dumps(names), scenario], capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)


class Tree(Page):
    def saved(self, *clicks: list, page: str = "") -> list:
        """What the server gets if these trees are changed right after each other. page: what happens when it is drawn again."""
        return self.run_page("tree.js", ["saveSoon", "save"], """
            const sent = [], timers = [], TREE = { saveTimer: null, saving: 0, queue: Promise.resolve(), loaded: [], status: { current: { nodes: { 1: 'main' }, attributes: {} } } }, L = x => x;
            const targetTree = k => ({ nodes: { [k]: 'main' }, attributes: {} }), loaded = () => {}, renderTreePage = () => { %s }, draw = () => {};
            const setTimeout = f => { timers.push(f); return timers.length; }, clearTimeout = n => { if (n) timers[n - 1] = null; };
            const api = async (path, d) => { sent.push([d.kind, d.target ?? null, Object.keys(d.nodes)]); return {}; };
            for (const c of %s) saveSoon(...c);
            for (const f of timers) f?.();
            process.on('unhandledRejection', () => {});
            setImmediate(() => console.log(JSON.stringify(sent)));""" % (page, json.dumps(clicks)))

    def test_clicks_in_one_tree_are_saved_together(self):
        self.assertEqual(self.saved(["current", "final"], ["current", "final"], ["current", "3"]), [["current", None, ["1"]]])
        self.assertEqual(self.saved(["target", "3"], ["target", "3"]), [["target", "3", ["3"]]])

    def test_an_error_on_the_page_does_not_stop_the_saving(self):
        self.assertEqual([x[1] for x in self.saved(["target", "3"], ["target", "4"], ["target", "5"], page="throw new Error('x');")], ["3", "4", "5"])

    def test_clicks_in_two_trees_are_both_saved(self):
        """For example “Undo” twice, if the last changes were in the current tree and in a target."""
        self.assertEqual(self.saved(["current", "final"], ["target", "final"]), [["current", None, ["1"]], ["target", "final", ["final"]]])
        self.assertEqual(self.saved(["target", "3"], ["target", "4"], ["current", "4"]), [["target", "3", ["3"]], ["target", "4", ["4"]], ["current", None, ["1"]]])


class SlowServer(Page):
    def after(self, delay: int, *clicks: list) -> dict:
        """Clicks [when, tree, node that is set or taken back] with a clock and a server of our own. “log” is a point the server reads in the game log itself,
        “tab” opens the tab again, “choose” another target. → what the server has in the end, and what the page shows"""
        return self.run_page("tree.js", ["loaded", "loadTree", "saveSoon", "save", "saveNow", "showTarget"], """
            const [delay, clicks] = %s, events = [], real = setImmediate;
            let now = 0;
            const setTimeout = (f, ms) => events.push({ at: now + ms, f }), clearTimeout = n => { if (n) events[n - 1].f = null; };
            const server = { current: { nodes: { 1: 'main' }, attributes: {} }, targets: { 3: { nodes: { 1: 'main' }, attributes: {} }, 4: { nodes: {}, attributes: {} } } };
            const answer = () => JSON.parse(JSON.stringify({ status: server, target_key: TREE.targetChoice, version: 'v' }));
            const api = (path, d) => new Promise(ok => {
              d = d && JSON.parse(JSON.stringify(d));
              setTimeout(() => {
                if (d?.kind === 'target') server.targets[d.target].nodes = d.nodes;
                if (d?.kind === 'current') {  // as in save_tree of server.py
                  const old = server.current.nodes, nodes = {};
                  for (const k in d.nodes) if (k in old || !d.loaded.includes(k)) nodes[k] = 'main';
                  for (const k in old) if (!d.loaded.includes(k)) nodes[k] = 'main';
                  server.current.nodes = nodes;
                }
                const a = answer();
                setTimeout(() => ok(a), delay / 2);
              }, delay / 2);
            });
            const TREE = { K: {}, version: 'v', loading: false, saveTimer: null, saving: 0, queue: Promise.resolve(), targetChoice: '3' }, L = x => x, renderTreePage = () => {}, draw = () => {}, treePath = () => '';
            const targetTree = k => TREE.status.targets[k], show = t => Object.keys(t.nodes).join('+');
            loaded(answer());
            for (const [at, kind, node] of clicks) events.push({ at, f: () => {
              if (kind === 'log') { server.current.nodes[node] = 'main'; return; }
              if (kind === 'tab') return loadTree();
              if (kind === 'choose') return showTarget(node);
              const t = kind === 'target' ? targetTree('3') : TREE.status.current;
              if (t.nodes[node]) delete t.nodes[node]; else t.nodes[node] = 'main';
              saveSoon(kind, '3');
            } });
            const next = () => {
              const e = events.filter(x => x.f).sort((a, b) => a.at - b.at)[0];
              if (!e) return console.log(JSON.stringify([show(server.current), show(server.targets[3]), show(TREE.status.current), show(TREE.status.targets[3])]));
              const f = e.f; e.f = null; now = e.at; f(); real(next);
            };
            next();""" % json.dumps([delay, clicks]))

    def test_an_answer_that_is_older_than_the_last_click(self):
        """Whatever the order and however slow: every click counts, and the page shows in the end what the server has."""
        for delay in (20, 400, 1200, 3000):
            with self.subTest(delay=delay):
                self.assertEqual(self.after(delay, [0, "target", 7], [300, "current", 5], [1600, "current", 6]), ["1+5+6", "1+7"] * 2)
                self.assertEqual(self.after(delay, [0, "current", 5], [300, "target", 7], [1600, "target", 8]), ["1+5", "1+7+8"] * 2)
                self.assertEqual(self.after(delay, [0, "current", 5], [800, "current", 6], [2000, "current", 8]), ["1+5+6+8", "1"] * 2)

    def test_a_point_that_is_taken_back_while_it_is_saved(self):
        for when in (300, 705, 715, 760, 1500):
            for delay in (20, 400, 1200):
                with self.subTest(when=when, delay=delay):
                    self.assertEqual(self.after(delay, [0, "current", 5], [when, "current", 5]), ["1", "1"] * 2)

    def test_a_point_from_the_game_log_stays(self):
        for when in (100, 705, 1500):
            with self.subTest(when=when):
                self.assertEqual(self.after(400, [0, "current", 5], [when, "log", 9], [720, "current", 6]), ["1+5+6+9", "1"] * 2)

    def test_the_tree_is_loaded_again_before_a_click_is_saved(self):
        """The tab is opened again, the overlay is shown or another target is chosen: what the app answers then is older than the clicks."""
        for delay in (4, 20, 400, 2000):
            for when in (100, 705, 750, 1600, 1900):
                for what in (["tab", None], ["choose", "4"]):
                    with self.subTest(what=what, when=when, delay=delay):
                        self.assertEqual(self.after(delay, [0, "current", 5], [80, "target", 7], [when, *what], [when + 1, "current", 6], [when + 90, "target", 8]),
                                         ["1+5+6", "1+7+8"] * 2)


class Overlay(Page):
    def test_a_language_file_with_a_mark_at_the_start(self):
        """The app itself can read it. Then the overlay must not appear in English."""
        shown = self.run_page("../overlay/main.js", ["changeLanguage"], """
            let languageSet, used;
            const __dirname = '', path = { join: (...x) => x.join('/') }, trayMenu = () => {}, Language = { activate: (...x) => { used = x; } };
            const fs = { readFileSync: f => '\\uFEFF' + JSON.stringify({ texts: { Close: f } }) };
            changeLanguage('fr');
            console.log(JSON.stringify(used));""")
        self.assertEqual([shown[0], *(x and x["texts"]["Close"][-7:] for x in shown[1:])], ["fr", "fr.json", "de.json"])


class PathOfBuilding(Page):
    def test_no_numbers_as_a_list(self):
        """Path of Building 2 could not calculate it, or is just being switched off: the places that show line by line get no lines."""
        shown = self.run_page("pob-calc.js", ["pobShort"], """
            let pobInfo = { ok: true };
            const L = (x, ...w) => (Array.isArray(x) ? x.join('') : x);
            const lists = [null, { refused: true }, { unknown: ['x'] }].map(p => pobShort(p, 1, true));
            const waiting = [pobShort({ pending: true }, 1, true), typeof pobShort({ pending: true })];
            pobInfo = null;
            console.log(JSON.stringify([...lists, ...waiting, pobShort({ skills: [], defence: [] }, 1, true), pobShort(null)]));""")
        self.assertEqual(shown, [[], [], [], [], "string", [], ""])


class Search(Page):
    def test_a_saved_search_without_game_data(self):
        """The message of the server is enough, not an error of the page on top of it."""
        shown = self.run_page("search.js", ["openBuilder", "readSearch"], """
            let BUILDER = null, gameLanguage = 'en';
            const messages = [], box = { innerHTML: '' }, $ = () => box, L = (x, ...w) => (Array.isArray(x) ? x.join('') : x), LS = x => x, esc = x => x;
            const showMessage = m => messages.push(m), emptyChoice = () => ({}), drawResult = () => {}, api = async () => { throw new Error('The game data are not loaded yet.'); };
            readSearch('"life"', { id: 'a', name: 'My search', choice: {} }).then(() => console.log(JSON.stringify([box.innerHTML, messages])));""")
        self.assertEqual(shown, ['<span class="error">The game data are not loaded yet.</span>', []])


if __name__ == "__main__":
    unittest.main()
