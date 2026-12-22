"""Parts of the page, run with Node.js without a browser. Run: python -m unittest discover tests"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "_app" / "static"
# Takes these functions, or constants of one line, out of a script of the page and runs a scenario with them
RUN = r"""
const fs = require('fs'), [file, names, scenario, cases] = process.argv.slice(1), code = fs.readFileSync(file, 'utf8');
const parts = JSON.parse(names).map(n => {
  const m = code.match(new RegExp(`^(?:async )?function ${n}\\([^]*?^}`, 'm')) || code.match(new RegExp(`^const ${n} = .*`, 'm'));
  if (!m) throw new Error(`${n} is not in ${file}`);
  return m[0];
});
const whole = parts.join('\n') + '\n' + scenario;
if (!cases) new Function(whole)();
else (async () => { const out = []; for (const c of JSON.parse(cases)) out.push(await new Function('given', whole)(c)); console.log(JSON.stringify(out)); })();  // all in one process
"""


@unittest.skipUnless(shutil.which("node"), "needs Node.js")
class Page(unittest.TestCase):
    def run_page(self, file: str, names: list[str], scenario: str, *cases):
        """What the scenario prints. With cases: what it returns for each of them, as “given”."""
        r = subprocess.run(["node", "-e", RUN, str(STATIC / file), json.dumps(names), scenario, *([json.dumps(cases)] if cases else [])], capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)


class Tree(Page):
    """Clicks in the passive tree: saved after a moment, while the server is slow, brings something new itself or cannot be reached."""
    PARTS = ["treePath", "targetKey", "targetTree", "treeCalled", "treeOf", "setTree", "showUndo", "loaded", "loadTree", "saveSoon", "saveNow", "saveAll", "manageTargets", "readScreenshot"]

    def after(self, *cases) -> list[list[str]]:
        """Cases (delay, [when, what, detail], …) with a clock and a server of our own. “current”, “3” or “own”: this node is set in this tree or taken back. “log”: a point the server
        reads in the game log itself, “picture”: these nodes are recognised in a picture of the target after a second, “fails”: this many of the next saves do not arrive,
        “tab”: the tab is opened again, “choose”: another target, “delete”: your own target. → what the server has in the end: current, target 3, target 4, whether the page shows the same, and its message"""
        return self.run_page("tree.js", self.PARTS, """
            const [delay, ...list] = given, events = [], real = setImmediate;
            let now = 0, fails = 0, broken = 0;
            const setTimeout = (f, ms) => events.push({ at: now + ms, f }), clearTimeout = n => { if (n) events[n - 1].f = null; };
            const tree = (...k) => ({ nodes: Object.fromEntries(k.map(x => [x, 'main'])), attributes: {} }), copy = x => JSON.parse(JSON.stringify(x));
            const server = { current: tree(1), target: tree(), targets: { 3: tree(1, 2), 4: tree(4), own: tree(1) } };
            const answer = key => copy({ status: server, target_key: key || '3', target_active: '3', version: 'v', import: { before: [], added: [], removed: [], recognised: 0, source: '' } });
            const api = (path, d) => new Promise((ok, no) => {
              d = d && copy(d);
              setTimeout(() => {
                const t = d?.kind === 'current' ? server.current : server.targets[d?.target], old = t?.nodes;
                let a, error = d && path === '/api/tree' && (fails > 0 && fails-- || !t);
                if (path === '/api/tree' && d && !error) {  // as in save_tree of server.py
                  t.nodes = {};
                  for (const k in d.nodes) if (k in old || !d.loaded.includes(k)) t.nodes[k] = 'main';
                  for (const k in old) if (!d.loaded.includes(k)) t.nodes[k] = 'main';
                }
                if (d?.found) { t.nodes = tree(...d.found).nodes; a = answer(d.target); a.import.before = Object.keys(old); }
                if (d?.action === 'delete') { delete server.targets[d.key]; a = answer(); }
                a ||= answer(d ? d.target : path.split('=')[1]);
                setTimeout(() => error ? no(new Error('x')) : ok(a), delay / 2);
              }, delay / 2 + (d?.found ? 1000 : 0));
            });
            const TREE = { K: {}, version: 'v', loading: false, saveTimer: null, unsaved: new Map(), known: {}, undo: [], queue: Promise.resolve(), targetChoice: null };
            const L = x => String(x), LS = L, esc = L, draw = () => {}, fitView = () => {}, renderTargetChoice = () => {}, $ = () => ({}), renderTreePage = () => { if (broken > 0 && broken--) throw new Error('x'); };
            if (!process.listenerCount('unhandledRejection')) process.on('unhandledRejection', () => {});
            loaded(answer());
            for (const [at, what, x] of list) events.push({ at, f: () => {
              if (what === 'log') server.current.nodes[x] = 'main';
              else if (what === 'fails') fails = x;
              else if (what === 'broken') broken = x;
              else if (what === 'tab') loadTree();
              else if (what === 'choose') { TREE.targetChoice = x; api(treePath()).then(loaded); }
              else if (what === 'picture') readScreenshot('target', { found: x }, null);
              else if (what === 'delete') manageTargets({ action: 'delete', key: 'own' });
              else {
                const undo = what === 'undo' ? TREE.undo.pop() : null;
                if (what === 'undo' && !undo) return;
                const kind = undo ? undo.kind : what === 'current' ? what : 'target', key = undo ? undo.target : what === 'current' ? targetKey() : what;
                const b = kind === 'current' ? TREE.status.current : targetTree(key), nodes = { ...b.nodes };
                if (undo) setTree(kind, { ...b, nodes: undo.nodes }, key);
                else { TREE.undo.push({ kind, target: key, nodes }); if (b.nodes[x]) delete b.nodes[x]; else b.nodes[x] = 'main'; }
                saveSoon(kind, key);
              }
            } });
            const show = t => Object.keys(t.nodes).join('+'), all = s => [show(s.current), show(s.targets[3]), show(s.targets[4])];
            return new Promise(done => (function next() {
              const e = events.filter(x => x.f).sort((a, b) => a.at - b.at)[0];
              if (!e) return done([...all(server), String(all(TREE.status)) === String(all(server)) ? 'the same' : `the page: ${all(TREE.status)}`, TREE.message || '']);
              const f = e.f; e.f = null; now = e.at; f(); real(() => real(next));
            })());""", *cases)

    def same(self, *cases) -> None:
        """Cases (what comes out, delay, events …)"""
        for (expected, *case), now in zip(cases, self.after(*(c[1:] for c in cases))):
            with self.subTest(case=case):
                self.assertEqual(now[:4], [*expected, "the same"])

    def test_every_click_counts(self):
        """Whatever the order and however slow the app is."""
        self.same(*(case for delay in (4, 20, 400, 1200, 3000) for case in (
            (["1+5+6", "1+2+7", "4"], delay, [0, "3", 7], [300, "current", 5], [1600, "current", 6]),
            (["1+5", "1+2+7+8", "4+9"], delay, [0, "current", 5], [300, "3", 7], [600, "4", 9], [1600, "3", 8]),
            (["1+5+6+8", "1+2", "4"], delay, [0, "current", 5], [800, "current", 6], [2000, "current", 8]))))

    def test_a_point_that_is_changed_while_it_is_saved(self):
        self.same(*((["1", "1+2", "4"], delay, first, [when, *second]) for when in (300, 705, 715, 760, 1500) for delay in (20, 400, 1200) for first, second in (
            ([0, "current", 5], ["current", 5]), ([0, "current", 1], ["current", 1]), ([0, "3", 2], ["undo", None]))))

    def test_a_point_from_the_game_log_stays(self):
        self.same(*((["1+5+6+9", "1+2", "4"], 400, [0, "current", 5], [when, "log", 9], [720, "current", 6]) for when in (100, 705, 1500)))

    def test_an_answer_that_is_older_than_the_last_click(self):
        """The tab is opened again, the overlay is shown or another target is chosen before a click is saved."""
        self.same(*((["1+5+6", "1+2+7+8", "4"], delay, [0, "current", 5], [80, "3", 7], [when, *what], [when + 1, "current", 6], [when + 90, "3", 8])
                    for delay in (4, 20, 400, 2000) for when in (100, 705, 750, 1600, 1900) for what in (["tab", None], ["choose", "4"])))

    def test_saving_fails(self):
        """The page still shows these clicks. The next one takes them along, also after an error of the page itself."""
        self.same((["1+5+6+8", "1+2", "4"], 20, [0, "fails", 1], [0, "current", 5], [100, "current", 6], [900, "current", 8]),
                  (["1", "1+2+7", "4"], 20, [0, "fails", 1], [0, "current", 5], [100, "3", 7]),
                  (["1+5+6", "1+2", "4"], 20, [0, "broken", 1], [0, "current", 5], [900, "current", 6]))

    def test_clicks_while_a_picture_is_read(self):
        """It takes seconds and replaces the target. A late click in it can stay or not, those in the other trees always count."""
        cases = [(delay, [0, "picture", [1, 8, 9]], [when, "3", 7], [when + 1, "current", 5], [when + 2, "4", 6]) for delay in (20, 200) for when in (100, 250, 330, 500, 990, 1030)]
        for case, now in zip(cases, self.after(*cases)):
            with self.subTest(case=case):
                self.assertIn(now[:4], (["1+5", "1+8+9", "4+6", "the same"], ["1+5", "1+7+8+9", "4+6", "the same"]))

    def test_undo_a_picture(self):
        """It gives back what was there, also if a click was still waiting or on its way when the picture came."""
        self.same((["1", "1+2", "4"], 20, [0, "picture", [1, 8, 9]], [2000, "undo", None]),
                  (["1", "1+2", "4"], 20, [0, "picture", [1, 8, 9]], [990, "3", 7], [1100, "undo", None]),
                  (["1", "1+2+7", "4"], 200, [0, "picture", [1, 8, 9]], [450, "3", 7], [1250, "undo", None]),
                  (["1", "1+2", "4+6"], 20, [0, "picture", [1, 8, 9]], [100, "choose", "4"], [500, "4", 6], [2000, "undo", None], [2001, "undo", None], [2002, "4", 6]))

    def test_a_deleted_target(self):
        """There is nothing left to undo in it, and what you have clicked there does not end up in the target of your act."""
        now = self.after((20, [0, "own", 7], [900, "own", 8], [2000, "delete", None], [2100, "undo", None], [2200, "undo", None]))
        self.assertEqual(now, [["1", "1+2", "4", "the same", ""]])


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


class Titles(Page):
    def test_the_title_of_a_check(self):
        names = "Storm Crown, Old Rag, Pale Coil, Dusk Grip"
        shown = self.run_page("app.js", ["shortTitle"], "return shortTitle(given);", f"Check: {names}", f"Check: {names}, Murky Loop, Grim Loop", f"Check: {names}, Murky Loop · Crafting result: Storm Crown",
                              f"Check kept items: {names}, Murky Loop", f"Check: {names} (+2)", "Question: a, b, c, d, e, f")
        self.assertEqual(shown, [f"Check: {names}", f"Check: {names} (+2)", f"Check: {names} (+1) · Crafting result: Storm Crown", f"Check kept items: {names} (+1)", f"Check: {names} (+2)", "Question: a, b, c, d, e, f"])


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

    def test_a_better_support_wraps(self):
        """Next to a skill there is little room. Only the name and its number stay together, otherwise the text runs over the arrow."""
        shown = self.run_page("pob-more.js", ["pobTotal", "pobBetter"], """
            const L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), esc = x => x, G = esc, percentSpan = x => `+${x}%`, pobSide = e => (e.cost ? [`Mana cost +${e.cost}%`] : []);
            console.log(JSON.stringify([pobBetter([{ name: 'Rapid Casting II', effect: { hit: 3.8, cost: 20 }, replaces: 'Rapid Casting I', guide: true }]), pobBetter([])]));""")
        line, nothing = shown
        self.assertEqual(re.sub("<[^>]+>", "", line), "Would add damage: Rapid Casting II +3.8% (Mana cost +20%) (instead of Rapid Casting I) ★")
        self.assertIn('<span class="nowrap">Rapid Casting II +3.8%</span>', line)
        self.assertEqual(nothing, "")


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
