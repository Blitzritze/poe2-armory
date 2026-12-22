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
    def saved(self, *clicks: list) -> list:
        """What the server gets if these trees are changed right after each other."""
        return self.run_page("tree.js", ["saveSoon", "save"], """
            const sent = [], timers = [], TREE = { saveTimer: null, status: { current: { nodes: { 1: 'main' }, attributes: {} } } }, L = x => x;
            const targetTree = k => ({ nodes: { [k]: 'main' }, attributes: {} }), loaded = () => {}, renderTreePage = () => {}, draw = () => {};
            const setTimeout = f => { timers.push(f); return timers.length; }, clearTimeout = n => { if (n) timers[n - 1] = null; };
            const api = async (path, d) => { sent.push([d.kind, d.target ?? null, Object.keys(d.nodes)]); return {}; };
            for (const c of %s) saveSoon(...c);
            for (const f of timers) f?.();
            console.log(JSON.stringify(sent));""" % json.dumps(clicks))

    def test_clicks_in_one_tree_are_saved_together(self):
        self.assertEqual(self.saved(["current", "final"], ["current", "final"], ["current", "3"]), [["current", None, ["1"]]])
        self.assertEqual(self.saved(["target", "3"], ["target", "3"]), [["target", "3", ["3"]]])

    def test_clicks_in_two_trees_are_both_saved(self):
        """For example “Undo” twice, if the last changes were in the current tree and in a target."""
        self.assertEqual(self.saved(["current", "final"], ["target", "final"]), [["current", None, ["1"]], ["target", "final", ["final"]]])
        self.assertEqual(self.saved(["target", "3"], ["target", "4"], ["current", "4"]), [["target", "3", ["3"]], ["target", "4", ["4"]], ["current", None, ["1"]]])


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
            pobInfo = null;
            console.log(JSON.stringify([...lists, pobShort({ skills: [], defence: [] }, 1, true), pobShort(null)]));""")
        self.assertEqual(shown, [[], [], [], [], ""])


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
