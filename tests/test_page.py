"""Parts of the page, run with Node.js without a browser. Run: python -m unittest discover tests"""
import itertools
import json
import random
import re
import shutil
import subprocess
import sys
import unicodedata
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "_app" / "static"
sys.path.insert(0, str(STATIC.parent))
sys.dont_write_bytecode = True
import pob_calc  # noqa: E402
import wanted  # noqa: E402

# Takes these functions, or constants of one line and objects, out of a script of the page and runs a scenario with them
RUN = r"""
const fs = require('fs'), path = require('path'), [file, names, scenario, cases] = JSON.parse(fs.readFileSync(0, 'utf8'));  // a command line of Windows has at most 32,767 characters
const read = f => fs.readFileSync(f, 'utf8').replace(/\r\n/g, '\n'), code = read(file);  // Git gives them other line endings on Windows. Scenarios can use “code”
const parts = names.map(name => {
  const [n, other] = name.split(':').reverse(), from = other ? read(path.join(path.dirname(file), other)) : code;
  const m = from.match(new RegExp(`^(?:async )?function ${n}\\([^]*?^}`, 'm')) || from.match(new RegExp(`^const ${n} = \\{\\n[^]*?^};`, 'm')) || from.match(new RegExp(`^const ${n} = .*`, 'm'));
  if (!m) throw new Error(`${n} is not in ${file}`);
  return m[0];
});
const whole = parts.join('\n') + '\n' + scenario;
if (!cases) new Function(whole)();
else (async () => { const out = []; for (const c of cases) out.push(await new Function('given', whole)(c)); console.log(JSON.stringify(out)); })();  // all in one process
"""


# For everything that is not about fold.js itself: a button that is busy is switched off, and drawing is only writing
DRAWING = """globalThis.busy = (b, on = true) => { if (b) b.disabled = on; }; globalThis.redraw = globalThis.drawAgain = (box, html) => { box.innerHTML = html; };
"""


@unittest.skipUnless(shutil.which("node"), "needs Node.js")
class Page(unittest.TestCase):
    # The function that a script gives to addEventListener for this box
    LISTENER = r"""const listener = (box, what) => {
          const m = code.match(new RegExp(`(?:\\$|getElementById)\\('#?${box.slice(1)}'\\)\\.addEventListener\\('${what}', ([^]*?\\n})\\);`)); return eval(`(${m[1]})`); };
    """

    def run_page(self, file: str, names: list[str], scenario: str, *cases):
        """What the scenario prints. With cases: what it returns for each of them, as “given”. A name can be from another file: “app.js:fmt”."""
        if "sayWhy" not in "".join(names):
            scenario = "globalThis.sayWhy ??= async e => { await showMessage(e.message); return null; };" + scenario
        if asks := [n for n in names if n in ("api", "app.js:api", "saveOnLeaving")]:  # they say for which character they ask
            where = "" if asks == ["api"] else "app.js:"
            names, scenario = [f"{where}sending", *([f"{where}asksAi", f"{where}noConnection"] if asks != ["saveOnLeaving"] else []), *names], "globalThis.TOUR ??= null; globalThis.SETUP ??= { profileStart: 'Übung 1' };" + scenario
        scenario = DRAWING + scenario
        r = subprocess.run(["node", "-e", RUN], input=json.dumps([str(STATIC / file), names, scenario, cases or None]), capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)


class Damaged(Page):
    def test_the_player_is_told_once(self):
        """Every dialog of the page needs a second argument that prepares it."""
        shown = self.run_page("updates.js", ["tellRepaired"], r"""
            const L = (s, ...v) => (Array.isArray(s) ? String.raw({ raw: s }, ...v) : s), esc = String, shortTime = String, out = [];
            const runDialog = async (html, prepare) => { prepare({ classList: { add() {} } }); out.push(html); }, api = async (...a) => { out.push(a); };
            const files = [{ character: 'A', file: 'character.json', backup: '2026-12-21 18:04' }, { character: 'A', file: 'kept.json', backup: null }];
            return tellRepaired([]).then(() => tellRepaired(files)).then(() => tellRepaired(files)).then(() => out);""", 1)[0]
        self.assertEqual((len(shown), shown[1]), (2, ["/api/repaired", {}]))
        self.assertIn("<b>A</b>, character.json: now as it was on 2026-12-21 18:04", shown[0])
        self.assertIn("kept.json: there was no backup", shown[0])


class Guide(Page):
    HERE = """
        const boxes = {}, $ = n => boxes[n] ??= {}, L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), LS = String, G = String, esc = x => String(x).replace(/</g, '&lt;'), shortTime = String;
        const plain = box => $(box).innerHTML.replace(/<[^>]+>/g, ''), renderSkills = () => {}, poll = () => {};"""

    def test_what_was_read_is_named_as_it_is_shown(self):
        """In the endgame it said “for Act 7” or “for Act 6”."""
        read = [{"act": "3", "name": "", "amount": 2}, {"act": "final", "name": "", "amount": 2}, {"act": "e-1", "name": "My <bosses>", "amount": 2}]
        for file, function, box, what in (("skills.js", "readGuide", "#guide-message", "skills"), ("character.js", "readGear", "#gear-message", "slots")):
            shown = self.run_page(file, [function, "character.js:guideAct", "app.js:justSaved"], self.HERE + "const loadSkills = {};" + f"""
                global.S = {{ calculated: {{ act: 7 }} }}; global.SKILLS = null; const api = async () => ({{ read_in: given }});
                return {function}({{}}).then(() => plain('{box}'));""", *read)
            self.assertEqual(shown, [f"2 {what} for {x} read in." for x in ("Act 3", "Endgame", "My &lt;bosses>")])

    def test_gems_of_an_earlier_act(self):
        """The game has six acts, so it must not say “none for Act 7 yet”."""
        shown = self.run_page("skills.js", ["renderGuide", "character.js:guideAct"], self.HERE + """
            const ATTR_SHORT = {}, buildNote = () => '';
            global.S = { calculated: { act: given } };
            global.SKILLS = { guide: { act: '3', skills: [], missing_skills: [], source: 'x' }, capacity: {}, capacity_max: {} };
            renderGuide();
            return plain('#skills-guide').match(/Guide gems for ([^·]+) ·/)[1];""", 3, 4, 7)
        self.assertEqual(shown, ["Act 3", "Act 3 (none for Act 4 yet)", "Act 3 (none for the endgame yet)"])


    def test_the_skills_wait_for_the_state(self):
        """If the app starts with this tab, the skills are there before the state. Until it came, the tab said “Cannot read properties of null (reading 'calculated')”."""
        shown = self.run_page("skills.js", ["loadSkills", "renderSkills", "renderGuide", "character.js:guideAct", "app.js:newest"], self.HERE.replace("renderSkills = () => {}, ", "") + """
            const window = {}, ATTR_SHORT = { str: 'Str', dex: 'Dex', int: 'Int' }, skillRow = x => x.name, guide = { act: '3', source: 'x.build', status: '', skills: [], missing_skills: [], later: [], hints: [], notes: '', description: '' };
            const api = async () => ({ groups: [{ name: 'Spark' }], guide, capacity: {}, capacity_max: {}, gem_mode: false }), $$ = () => [], stayOpen = () => '', buildNote = () => '';
            global.SKILLS = null; global.S = given;
            return loadSkills().then(() => $('#skills-list').innerHTML ?? null);""", None, {"calculated": {"act": 3}})
        self.assertEqual(shown, [None, "Spark"])

    def test_a_tab_that_cannot_be_loaded(self):
        """The Advisor and the archive stayed empty and said nothing."""
        shown = self.run_page("app.js", ["loadAdvisor", "loadArchive", "showArchive", "newest", "notLoaded"], """
            const boxes = {}, box = () => ({ innerHTML: '', classList: { toggle() {} }, removeAttribute() {}, get firstChild() { return this.innerHTML || null; }, querySelector(x) { return this.innerHTML.includes('data-again'); } });
            const $ = n => boxes[n] ??= box(), $$ = () => [], L = (t, ...v) => t.raw ? t.map((x, i) => x + (v[i] ?? '')).join('') : t, esc = x => x, stayOpen = () => '', archiveName = x => x, LS = x => x, inline = x => x, shortTime = x => x;
            const redraw = (b, html) => { b.innerHTML = html; }, showEntries = (b, name, html) => { b.innerHTML = html; }, showAdvisor = j => { $('#knowledge').innerHTML = j.knowledge; $('#patch-md').innerHTML = ''; };
            let archiveChoice = 'history', works = given;
            const api = async path => { if (!works) throw new Error('locked'); return path === '/api/archive' ? { files: [] } : { knowledge: 'rules', history: '- 2026-12-01 10:00 new' }; };
            const seen = () => ['#advisor-message', '#knowledge', '#patch-md', '#archive-content'].map(n => ($(n).innerHTML.match(/locked|Try again|data-again="[a-z]+"|rules|new/g) || []).join(' '));
            return (async () => { await loadAdvisor(); await loadArchive(); const first = seen(); works = !works; await loadAdvisor(); await loadArchive(); return [first, seen()]; })();""", True, False)
        advisor, archive = 'locked data-again="advisor" Try again', 'locked data-again="archive" Try again'
        self.assertEqual(shown, [[["", "rules", "", "new"], [advisor, "rules", advisor, archive]],
                                 [[advisor, advisor, advisor, archive], ["", "rules", "", "new"]]], "what was there stays, and the message goes with the next answer")

    def test_a_mistake_that_is_out_of_date(self):
        """A newer answer has come already, then the older request that fails is of no interest."""
        shown = self.run_page("app.js", ["newest"], """
            const load = () => {}, got = [], after = (ms, x) => new Promise((done, fail) => setTimeout(() => x instanceof Error ? fail(x) : done(x), ms));
            return Promise.all([newest(load, after(given, new Error('locked')), x => got.push(x)).catch(e => got.push(e.message)), newest(load, after(20, 'new'), x => got.push(x))]).then(() => got);""", 40, 1)
        self.assertEqual(shown, [["new"], ["locked", "new"]])

    def test_the_hint_for_a_new_player(self):
        """The skill of the weapon is always in the list. So the hint how to record gems never came."""
        shown = self.run_page("skills.js", ["renderSkills"], """
            const boxes = {}, $ = n => boxes[n] ??= {}, L = String, window = {}, renderGuide = () => {}, skillRow = x => x.name, S = {}, SKILLS = { groups: given };
            renderSkills();
            return [boxes['#skills-list'].innerHTML.startsWith('Mace Strike'), boxes['#skills-list'].innerHTML.includes('No skill gems yet')];""",
                              [], [{"name": "Mace Strike", "weapon": True}], [{"name": "Mace Strike", "weapon": True}, {"name": "Spark"}])
        self.assertEqual(shown, [[False, True], [True, True], [True, False]])


class NothingStored(Page):
    """A browser that refuses to store anything (storage.js). The design could not be changed there, and the introduction and the setup did not start."""
    # given.how: what the browser does when something is stored
    BROWSER = r"""
        const refuse = () => { throw new Error('denied'); }, full = { getItem: k => (k === 'old' ? 'from before' : null), setItem: refuse, removeItem() {} };
        const there = () => { const m = new Map(); return { getItem: k => m.get(k) ?? null, setItem: (k, x) => m.set(k, x), removeItem: k => m.delete(k) }; };
        const heard = [], page = (name = '', opener = null) => {
          const w = { name, opener, StorageEvent: class { constructor(what, d) { Object.assign(this, d); } }, dispatchEvent: e => heard.push([e.key, e.newValue]) };
          for (const n of ['localStorage', 'sessionStorage']) Object.defineProperty(w, n, { configurable: true, ...(given === 'throws' ? { get: refuse } : { value: { nothing: null, full, works: there() }[given] }) });
          new Function('window', code)(w);
          return w;
        };
    """

    def test_what_it_keeps(self):
        shown = self.run_page("storage.js", [], self.BROWSER + r"""
            const a = page(), s = a.sessionStorage;
            s.setItem('step', 4); a.localStorage.setItem('design', 'classic'); s.setItem('gone', 'x'); s.removeItem('gone');
            const again = page(a.name);  // the page is loaded again
            return [s.getItem('step'), s.getItem('gone'), s.getItem('never'), again.localStorage.getItem('design'), again.sessionStorage.getItem('step'), a.localStorage.getItem('old'), !!a.armoryKept];""",
                              "throws", "nothing", "full", "works")
        self.assertEqual(shown, [["4", None, None, "classic", "4", None, True]] * 2 + [["4", None, None, "classic", "4", "from before", True], [4, None, None, None, None, None, False]])

    def test_a_window_of_its_own(self):
        """The answer of the AI in its own window comes from there, and changes when it changes in the page."""
        shown = self.run_page("storage.js", [], self.BROWSER + r"""
            const a = page(); a.localStorage.setItem('answer', 'one');
            const b = page('armory-answer', a), first = b.localStorage.getItem('answer');
            a.localStorage.setItem('answer', 'two'); a.localStorage.setItem('answer', 'two');
            return [first, b.localStorage.getItem('answer'), heard, b.name];""", "throws")
        self.assertEqual(shown, [["one", "two", [["answer", "two"]], "armory-answer"]], "its name stays, otherwise the next answer opens a second window")

    def test_every_page_has_it_first(self):
        for p in STATIC.glob("*.html"):
            self.assertRegex(p.read_text(encoding="utf-8").split("<script", 1)[1], r'^ src="/static/storage\.js"></script>', p.name)


class Amounts(Page):
    def test_a_long_amount_has_a_short_form(self):
        """From 100 on they covered the next slot in narrow windows. The short form never says more than there is."""
        shown = self.run_page("app.js", ["amountHtml"], """
            return [...String(amountHtml(given)).matchAll(/<span class="(\\w+)">(\\w+)<\\/span>/g)].map(m => [m[1], m[2]]);""", 7, 999, 1999, 12999, 99999, 999999, 1999999)
        self.assertEqual(shown, [[], [], [["four", "1999"], ["short", "1k"]], [["five", "12999"], ["short", "12k"]], [["five", "99999"], ["short", "99k"]],
                                 [["six", "999999"], ["short", "999k"]], [["six", "1999999"], ["short", "1M"]]])


class Patches(Page):
    def test_a_patch_that_is_not_there_yet(self):
        """It is no reason for the sign on the tab, and there is nothing to evaluate."""
        shown = self.run_page("app.js", ["renderPatch"], """
            const boxes = {}, $ = n => boxes[n] ??= {}, L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), LS = L, esc = x => x, shortTime = x => x;
            global.S = { patch: { status: '1.0.0c', latest: '1.0.0c', new: [], checked: '2026-12-23 09:05:00', coming: given } };
            renderPatch();
            return [$('#patch-new').innerHTML.replace(/<[^>]+>/g, ' ').trim().replace(/ +/g, ' '), $('#settings-new').textContent, $('#patch-evaluate').hidden];""", None, {"name": "1.0.1", "time": "2026-12-23 22:00:00"})
        self.assertEqual(shown, [["Up to date · checked at 09:05", "", True], ["Up to date · checked at 09:05 1.0.1 comes on 2026-12-23 22:00:00", "", True]])

    def test_up_to_date_only_after_a_look(self):
        """It also said so if poe2db had not answered yet, or never because the app was started with --offline."""
        shown = self.run_page("app.js", ["renderPatch"], """
            const boxes = {}, $ = n => boxes[n] ??= {}, L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), LS = L, esc = x => x;
            global.S = { patch: { new: [], ...given } }; renderPatch(); return $('#patch-new').innerHTML;""", {}, {"checked": "2026-12-23 09:05:00", "error": "not reachable"})
        self.assertEqual(shown, ['<span class="quiet">Nothing checked yet.</span>', '<span class="error">not reachable</span>'])

    def test_the_check_says_why_it_did_not_work(self):
        """The answer is the state of the patches, and this has an “error” of its own."""
        said = self.run_page("app.js", ["api"], self.LISTENER + r"""
            const window = { TOKEN: 't' }, WHOSE = {}, L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), LS = x => `translated: ${x}`, out = [], showMessage = t => out.push(t);
            const poll = async () => { out.push('drawn'); }, box = {}, broken = given === 'broken';
            let running = 0, gameTexts = 'en', IN_GAME = {}, NAMES = {}, NAMES_RX = null;
            const fetch = async () => ({ ok: !broken, status: broken ? 500 : 200, json: async () => ({ new: [{ name: '1.0.1' }], error: given }) });
            return listener('#patch-check', 'click')({ target: box }).then(() => [...out, box.disabled]);""", None, "poe2db.tw not reachable: timed out", "broken")
        self.assertEqual(said, [["drawn", False], ["drawn", "translated: poe2db.tw not reachable: timed out", False], ["translated: broken", False]])

    def test_the_sign_is_for_what_has_changed(self):
        """A new player has not evaluated any patch yet. They can, but nothing new has come out for them."""
        shown = self.run_page("app.js", ["renderPatch"], """
            const boxes = {}, $ = n => boxes[n] ??= {}, L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), LS = L, esc = x => x, shortTime = x => x;
            global.S = { patch: { status: given, latest: '1.0.1', new: [{ source: 'web', name: '1.0.1' }] } };
            renderPatch();
            return [$('#settings-new').textContent, $('#patch-evaluate').hidden];""", None, "1.0.0c")
        self.assertEqual(shown, [["", False], ["!", False]])


class QuestionsInLine(Page):
    HERE = r"""
        const window = { TOKEN: 't' }, WHOSE = {}, L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), LS = x => `translated: ${x}`, aiReady = async () => true, poll = {}, out = [], asked = [];
        let running = 0, gameTexts = 'en', IN_GAME = {}, NAMES = {}, round = 0;
        const thinking = { html: 'The AI is thinking', set innerHTML(x) { this.html = x; }, get innerHTML() { return this.html; }, matches: s => s.includes('.thinking') }, box = { id: 'answer', matches: () => false, querySelector: () => thinking };
        const document = { getElementById: () => null }, setTimeout = f => { globalThis.setImmediate(() => { out.push(thinking.html); f(); }); };
        const reply = (status, d) => ({ ok: status < 300, status, json: async () => d });"""

    def test_waiting(self):
        """Six questions took all connections of the browser, and nothing else on the page worked until one of them had its answer."""
        done = self.run_page("app.js", ["api", "LINE", "inLine", "askLine", "showPlace"], self.HERE + r"""
            let n = 0; const answers = { a: reply(500, { error: 'no' }), b: reply(200, { answer: 'yes' }) };
            const fetch = async (path, o) => {
              asked.push(path + (o?.headers['X-In-Line'] ? ' in line' : ''));
              if (path.startsWith('/api/ai/line')) { round++; return reply(200, { ahead: Object.fromEntries([...path.matchAll(/id=(\w)/g)].map(m => [m[1], [{ a: 2, b: 0 }, { a: 1, b: null }, { a: 0 }, { a: null }][round - 1][m[1]]])) }); }
              return path.startsWith('/api/ai/answer') ? answers[path.slice(-1)] : reply(202, { in_line: 'ab'[n++] });
            };
            const first = api('/api/ai/check', { ids: [] }, box), second = api('/api/setup', { action: 'build' }).catch(e => e.message);
            return Promise.all([first, second]).then(r => [r, asked, [...new Set(out)], running, thinking.html]);""", 1)[0]
        self.assertEqual(done[0], [{"answer": "yes"}, "translated: no"])
        self.assertEqual(done[1][:4], ["/api/setup in line", "/api/ai/check in line", "/api/ai/line?id=a&id=b", "/api/ai/line?id=a&id=b"])
        self.assertEqual(sorted(done[1][4:]), ["/api/ai/answer?id=a", "/api/ai/answer?id=b", "/api/ai/line?id=a", "/api/ai/line?id=a"])
        self.assertEqual((done[3], done[4]), (0, "The AI is thinking"))

    def test_what_it_says(self):
        shown = self.run_page("app.js", ["showPlace"], self.HERE + r"""
            const w = { box: given ? { ...thinking, html: 'Read it', id: 'b', get innerHTML() { return this.html; }, set innerHTML(x) { this.html = x; }, matches: s => s.includes('button') } : box }, t = given ? w.box : thinking;
            return [0, 2, 2, 1, 0, 0].map(n => { showPlace(w, n); return t.innerHTML; });""", False, True)
        long = "Three questions are being answered already, this one is number {} in line".format
        self.assertEqual(shown, [["The AI is thinking", long(2), long(2), long(1), "The AI is thinking", "The AI is thinking"], ["Read it", "In line: 2", "In line: 2", "In line: 1", "Read it", "Read it"]])

    def test_the_app_has_ended(self):
        done = self.run_page("app.js", ["api", "LINE", "inLine", "askLine", "showPlace"], self.HERE + r"""
            const fetch = async path => { if (path.startsWith('/api/ai/line')) { round++; throw new Error('gone'); } return reply(202, { in_line: 'a' }); };
            return api('/api/ai/question', {}).catch(e => [e.message, round, running, Object.keys(LINE.waiting).length]);""", 1)[0]
        self.assertEqual(done, ["No connection to the app. Is “PoE 2 Armory” still running?", 5, 0, 0])

    def test_it_ends_before_the_answer_is_fetched(self):
        done = self.run_page("app.js", ["api", "LINE", "inLine", "askLine", "showPlace"], self.HERE + r"""
            const fetch = async path => { if (path.startsWith('/api/ai/answer')) throw new Error('Failed to fetch'); return path.startsWith('/api/ai/line') ? reply(200, { ahead: { a: null } }) : reply(202, { in_line: 'a' }); };
            return api('/api/ai/question', {}).catch(e => [e.message, running]);""", 1)[0]
        self.assertEqual(done, ["No connection to the app. Is “PoE 2 Armory” still running?", 0])


class BrokenPictures(Page):
    def test_of_the_tree(self):
        """Only the name of the file stood there. The browser does not say what was wrong."""
        said = self.run_page("tree.js", ["app.js:noConnection", "brokenPicture"], """
            const L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), LS = x => x && `translated: ${x}`;
            const fetch = async () => { if (!given) throw new TypeError('Failed to fetch'); return { ok: given === 200, status: given, json: async () => { if (given === 502) throw new SyntaxError('x'); return { error: 'No network.' }; } }; };
            return brokenPicture('skills', '/x').catch(e => e.message);""", 200, 500, 502, 0)
        self.assertRegex(said[0], "“skills.webp”.*damaged")
        self.assertEqual(said[1:], ["translated: No network.", "Error 502", "No connection to the app. Is “PoE 2 Armory” still running?"])

    def test_a_screenshot(self):
        said = self.run_page("dialog.js", ["pictureData"], """
            const L = x => x, createImageBitmap = async () => { throw new DOMException('The source image could not be decoded.'); };
            return pictureData({ type: 'image/png' }).catch(e => e.message);""", 1)
        self.assertEqual(said, ["This file is not a picture the app can read."])


class GameData(Page):
    def test_notes_become_quiet_when_they_have_been_on_the_screen(self):
        """given: [visible, warnings, tour, hidden window]"""
        sent = self.run_page("app.js", ["gameDataSeen"], """
            const [visible, warnings, TOUR, hidden] = given, out = [], S = { game_data: { warnings } }, document = { hidden };
            const api = async (...a) => { out.push(a); }, poll = async () => { out.push('poll'); };
            gameDataSeen.visible = visible; gameDataSeen.marks = ['a', 'b'];
            return gameDataSeen().then(() => out);""", [True, 1, None, False], [False, 1, None, False], [True, 0, None, False], [True, 1, {}, False], [True, 1, None, True])
        self.assertEqual(sent, [[["/api/game-data/seen", {"marks": ["a", "b"]}], "poll"], [], [], [], []])

    def test_a_note_that_was_read_is_still_there(self):
        shown = self.run_page("app.js", ["uncheckedText", "renderPatch"], """
            const boxes = {}, $ = n => boxes[n] ??= {}, L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), LS = L, esc = x => x, shortTime = x => x;
            let loaded = 0; const loadGameData = () => loaded++;
            global.S = { game_data: { checked: 'today', ...given[0] } }; renderPatch(); const first = loaded;
            global.S = { game_data: { checked: 'today', ...given[1] } }; renderPatch();
            return [$('#settings-new').textContent, $('#sd-info').innerHTML.replace(/<[^>]+>/g, ''), loaded - first];""",
                              [{"warnings": 0}, {"warnings": 0, "unchecked": [{"topic": "Areas", "why": "in use"}, {"topic": "Passive Tree", "why": "in use"}]}], [{"warnings": 2, "marks": 2}, {"warnings": 0, "marks": 2}], [{"warnings": 0, "marks": 1}, {"warnings": 1, "marks": 2}], [{}, {"warnings": 0, "marks": 0}])
        self.assertEqual(shown, [["!", "Could not be checked: Areas, Passive Tree. The app tries again every six hours and at the start.", 0], ["", "2 notes, already read", 0], ["!", "1 note, see below", 1], ["", "Up to date, no conflicts with the game", 0]], "the list is read again when something new has come")

    def test_the_version_of_the_passive_tree(self):
        said = self.run_page("tree.js", ["treeVersion"], """
            const uncheckedText = topics => `Could not be checked: ${topics.map(f => f.topic).join(', ')}. The app tries again`;
            const L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), LS = x => x, shortTime = x => x, v = treeVersion(given);
            return [v.text, v.old];""", {"version": None, "wanted": "1.0.1", "ok": None, "points": []}, {"version": "1.0.0", "wanted": "1.0.1", "ok": None, "points": []},
                             {"version": "1.0.1", "wanted": "1.0.1", "ok": True, "points": [], "time": "today"}, {"version": "1.0.1", "wanted": "1.0.1", "ok": None, "points": []}, {"version": "1.0.1", "wanted": "1.0.1", "ok": None, "failed": True, "points": []},
                             {"version": "1.0.1", "wanted": "1.0.1", "ok": False, "points": ["GGG has released version 1.0.2, the app uses 1.0.1"], "time": "today"})
        self.assertEqual([old for _, old in said], [False, True, False, False, False, True])
        for (text, _), there in zip(said, ("", "Version 1.0.1 is not there yet", "newest one from Grinding Gear Games · checked today", "Not compared", "Could not be checked: Passive Tree. The app tries again", "version 1.0.2, the app uses 1.0.1. It comes with an update")):
            self.assertIn(there, text)


class PobVersion(Page):
    def test_an_old_version_is_highlighted_and_an_untested_one_is_named(self):
        said = self.run_page("pob-calc.js", ["pobUpdate"], """
            const L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), esc = String, html = pobUpdate(given);
            return [html.match(/class="(\\w+)/)?.[1] || '', html.replace(/<[^>]+>/g, ''), /title="After a patch/.test(html), /title="[^"]*compares its values/.test(html)];""",
                             None, {"failed": False}, {"failed": True}, {"newest": "0.28.1", "older": False, "tested": True}, {"newest": "0.28.1", "older": True, "tested": True},
                             {"newest": "0.29.0", "older": True, "tested": False}, {"newest": "0.29.0", "older": False, "tested": False})
        out = "Version {} is out. To update, open Path of Building 2 and click “Update Ready” at the bottom left."
        self.assertEqual(said, [["", "", False, False], ["", "", False, False], ["quiet", "The app could not look up its newest version.", False, False], ["quiet", "This is its newest version. Tested with the app.", False, False],
                                ["note", out.format("0.28.1") + " Tested with the app.", True, False], ["note", out.format("0.29.0") + " Not tested with the app yet.", True, True],
                                ["quiet", "This is its newest version. Not tested with the app yet.", False, True]])


    def test_the_line_counts_as_seen_when_it_was_on_the_screen(self):
        """given: [visible, version in the line, tour, hidden window, what the server knows]"""
        news = {"newest": "0.28.1", "seen": False}
        sent = self.run_page("pob-calc.js", ["pobSeen"], """
            const [visible, shown, TOUR, hidden, pob_update] = given, out = [], S = { pob_update }, document = { hidden }, api = async (...a) => { out.push(a); }, poll = async () => { out.push('poll'); };
            Object.assign(pobSeen, { visible, shown });
            return pobSeen().then(() => out);""", [True, "0.28.1", None, False, news], [False, "0.28.1", None, False, news], [True, "", None, False, news], [True, "0.28.1", {}, False, news],
                             [True, "0.28.1", None, True, news], [True, "0.28.1", None, False, {**news, "seen": True}], [True, "", None, False, None])
        self.assertEqual(sent, [[["/api/pob-calc", {"action": "seen", "version": "0.28.1"}], "poll"], [], [], [], [], [], []])

    def test_the_mark_for_a_newer_version(self):
        shown = self.run_page("app.js", ["uncheckedText", "renderPatch"], """
            const boxes = {}, $ = n => boxes[n] ??= {}, L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), LS = L, esc = x => x, shortTime = x => x, loadGameData = () => 0;
            global.S = { pob_update: given }; renderPatch();
            return $('#settings-new').textContent;""", None, {"newest": "0.28.1", "seen": False}, {"newest": "0.28.1", "seen": True})
        self.assertEqual(shown, ["", "!", ""])


class Setup(Page):
    def test_the_setup_is_a_dialog(self):
        """The focus stayed on the page behind it. Behind it nothing can be reached now, and afterwards the focus is back on the button it came from, if that one is still there."""
        self.assertIn('id="setup" class="setup" role="dialog" aria-modal="true" aria-labelledby="setup-title"', (STATIC / "index.html").read_text(encoding="utf-8"))
        shown = self.run_page("setup.js", ["setupBehind", "setupFocusBack"], """
            const parts = [{}, {}], out = [], body = {}, setupNext = () => -1, document = { body, querySelectorAll: () => parts }, $ = s => ({ focus: () => out.push(s) });
            const SETUP = { from: given.body ? body : { isConnected: given.there, getClientRects: () => (given.visible ? [1] : []), focus: () => out.push('before') } };
            setupBehind(true); out.push(parts.every(x => x.inert)); setupBehind(false); out.push(parts.some(x => x.inert));
            setupFocusBack();
            return out;""", {"there": True, "visible": True}, {"there": False}, {"there": True}, {"body": True})
        self.assertEqual(shown, [[True, False, x] for x in ("before", *["#tabs button.active"] * 3)])

    def test_steps_that_are_left_out(self):
        """“Skip” and the end of the setup say which ones, the button then goes on with the first one that is really open. Without the server the setup goes on as well."""
        shown = self.run_page("setup.js", ["SETUP_STEPS", "setupStep", "setupNext", "setupSkip"], """
            const steps = ['character', 'ai', 'build', 'gear'].map(id => ({ id, required: id === 'character', done: id === 'ai', skipped: id === 'build' })), SETUP = { st: { steps }, new: given.new }, sent = [];
            const api = async (path, d) => { sent.push(d); if (given.fails) throw new Error('no answer'); return { steps: steps.map(s => ({ ...s, skipped: s.skipped || d.ids.includes(s.id) })) }; };
            const first = setupNext(); steps[0].done = true;
            const next = [first, setupNext()].map(i => SETUP_STEPS[i]);
            return setupSkip(given.ids).then(() => [...next, sent.map(d => d.ids), setupNext()]);""",
                              {"ids": ["character", "ai", "build", "gear"]}, {"ids": ["ai"]}, {"ids": ["gear"], "fails": True}, {"ids": ["gear"], "new": True})
        self.assertEqual(shown, [["character", "gear", [["gear"]], -1], ["character", "gear", [], 5], ["character", "gear", [["gear"]], 5], ["character", "gear", [], 5]])

    def test_nothing_opens_while_the_setup_is_loading(self):
        """The page looks for new features right after it has started the setup. Their introduction came first, and then the window with the tour did not open."""
        shown = self.run_page("setup.js", ["openSetup"], """
            const open = new Set(), out = [], SETUP = { st: {} }, showMessage = () => {}, setupGo = () => {}, setupBehind = () => {}, $ = () => ({});
            const document = { body: { classList: { add: c => open.add(c), remove: c => open.delete(c) } } };
            const loadSetup = async () => { if (given) throw new Error('no answer'); };
            const done = openSetup(4);
            out.push(open.has('setup-open'));
            return done.then(() => [...out, open.has('setup-open')]);""", False, True)
        self.assertEqual(shown, [[True, True], [True, False]], "and it does not stay locked if the setup cannot be read")


class Panel(Page):
    def test_the_act_of_the_values(self):
        """The field shows the place of the last time. Whoever only enters new values in act 5 is not in the town of act 3 any more, and every act makes 10% of the resistances.
        The act that was read from a screenshot belongs to the place on it. It also stayed if you corrected that place, or the act was the one of now if the corrected place was the one of the last time."""
        read = {"place": "Ziggurat Encampment", "act": 3}
        shown = self.run_page("character.js", ["actOfThePanel"], """
            const PLACE_ACT = { 'ziggurat encampment': 3, 'kingsmarch': 4 }, charPlaceAct = given.picture, S = { char: { act: 5, sync: given.sync } };
            return actOfThePanel(given.place) ?? 'the server knows it';""", *[{"picture": None, "sync": {"place": "Ziggurat Encampment"}, **x} for x in (
                {"place": "Ziggurat Encampment"}, {"place": "Kingsmarch"}, {"place": "Zikkurat-Lager"}, {"place": ""}, {"place": "Ziggurat Encampment", "picture": read}, {"place": "Ziggurat Encampment", "sync": None},
                {"place": "Kingsmarch", "picture": read}, {"place": "", "picture": {"place": "", "act": 2}}, *({"place": "Kingsmarch", "sync": {"place": "Kingsmarch"}, "picture": p} for p in (read, {"place": "Kingsmarch", "act": None})))])
        self.assertEqual(shown, [5, 4, "the server knows it", 5, 3, 3, 4, 2, 4, 4])

    def test_life_from_strength(self):
        """“What your gear gives” doubled the Strength itself. With Giant's Blood the server only counts it once."""
        shown = self.run_page("character.js", ["renderBuild"], """
            const box = {}, $ = () => box, L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), LS = L, attrName = x => x, castsSpells = () => false;
            const S = { calculated: { requirements: [], total: { life: 100, str: 30, life_eq: given } } };
            renderBuild();
            return box.innerHTML.match(/\\+(\\d+) from Str/)[1];""", 160, 130, 100)
        self.assertEqual(shown, ["60", "30", "0"])

    def test_a_screenshot_in_the_setup(self):
        shown = self.run_page("setup.js", ["setupPanel"], """
            const SETUP = { st: { character: { act: 1 } }, ...given }, d = setupPanel(() => 7);
            return [d.act, d.place_act, d.place ?? null, d.use_image, d.resi_uncapped.fire];""", {}, {"source": "Screenshot", "place": "The Hideaway", "placeAct": 5})
        self.assertEqual(shown, [[1, 1, None, False, 7], [1, 5, "The Hideaway", True, 7]])

    def test_a_screenshot_that_was_not_applied(self):
        """Whoever leaves the step gets the fields as they were. Values entered after that by hand do not belong to the place of the screenshot."""
        shown = self.run_page("setup.js", ["setupGo", "setupPanel"], """
            const SETUP_STEPS = ['quests', 'character_panel', 'tree'], SETUP = { step: 1, st: { character: { act: 1 } }, source: 'Screenshot', place: 'The Hideaway', placeAct: 5 };
            const renderSetup = () => {}, $ = () => ({}), panel = () => { const d = setupPanel(() => 7); return [d.place_act, d.place ?? null, d.use_image]; };
            const before = panel();
            return setupGo(0).then(() => setupGo(1)).then(() => [before, panel()]);""", 1)[0]
        self.assertEqual(shown, [[5, "The Hideaway", True], [1, None, False]])


class Styles(unittest.TestCase):
    def test_the_effect_leaves_room_for_the_name(self):
        """In the smallest window of the app a craft box is 300 pixels wide. A column as wide as its text broke “Greater Mind Rune” into three lines."""
        css = (STATIC / "style.css").read_text(encoding="utf-8")
        for row in (".craft-row", ".craft-line", ".want-row", ".want-first"):
            columns = re.search(re.escape(row) + r" \{[^}]*grid-template-columns: ([^;]+);", css)[1]
            self.assertRegex(columns, r" fit-content\(\d\d%\)$", row)

    def test_the_button_below_what_is_not_included_stays_in_view(self):
        """With both lists open the window was higher than the screen. It does not scroll, so nobody could click on “Close”."""
        css, page = ((STATIC / f).read_text(encoding="utf-8") for f in ("style.css", "pob-calc.js"))
        self.assertRegex(css, r"\.ask-about \.window \{ max-height: calc\(100vh - \d+px\); display: flex; flex-direction: column; \}")
        self.assertRegex(css, r"\.about-content \{ min-height: 0; overflow-y: auto;")
        window = page[page.index("async function pobAbout"):page.index("classList.add('ask-about')")]
        self.assertRegex(window, r"(?s)<div class=\"about-content\">.*about-search.*'</div>' \+ L\('<div class=\"button-group\">", "the text and the lists scroll, the button does not")

    def test_links_to_other_websites(self):
        """They are all opened in the same way, also the ones that are no <a>."""
        opened = [c for p in sorted(STATIC.glob("*.js")) for c in re.findall(r"window\.open\([^;]*;", p.read_text(encoding="utf-8")) if "'/static/" not in c]
        self.assertEqual(([c for c in opened if "'noopener'" not in c], len(opened) > 1), ([], True))

    def test_an_ai_can_be_set_up_without_one(self):
        """The buttons that install, sign in to and choose an AI have the same attribute as everything that needs one. Without an AI they were hidden too, in the settings and in the setup."""
        css, buttons, page = ((STATIC / f).read_text(encoding="utf-8") for f in ("style.css", "ai.js", "index.html"))
        hidden = re.search(r"\nhtml\.no-ai (\[data-ai\][^,{]*), html:not\(\.no-ai\) \[data-no-ai\] \{ display: none !important; \}", css)[1]
        self.assertEqual(hidden, "[data-ai]:not(#ai-choice *)")
        choice = page[page.index('<div id="ai-choice">'):page.index('id="ai-test"')]
        self.assertIn('<div id="ai-fields">', choice, "the setup borrows this box as well")
        self.assertRegex(buttons, r"(?s)subscription_install.*redraw\(\$\('#ai-fields'\), h\);", "the buttons are in there")

    def test_the_header_of_the_modern_design_fits_into_a_narrow_window(self):
        """What does not fit goes into a second line in the classic design. In the modern one it stuck out below 510 (Chinese) to 590 pixels (French), and every tab could be moved sideways.
        As long as the setup is not finished there is a button for it next to the character: then up to 840 pixels."""
        css = (STATIC / "modern.css").read_text(encoding="utf-8")
        width = re.search(r'@media \(max-width: (\d+)px\) \{ html\[data-theme="modern"\]:not\(\.overlay\) \.topbar \{ flex-wrap: wrap;', css)
        self.assertGreaterEqual(int(width[1]) if width else 0, 900)
        # at 380 pixels the button did not even fit next to the character
        self.assertRegex(css, r'@media \(max-width: 620px\) \{ html\[data-theme="modern"\]:not\(\.overlay\) :is\(\.brand, \.profile-row, \.profile-row select\) \{ min-width: 0; \} \}')

    def test_the_settings_fit_into_a_narrow_window(self):
        """Beside two buttons the text of a setting had so little room that long words ran under them (Turkish, Spanish, Thai), and “Современное” was wider than the picture of its design."""
        css = (STATIC / "style.css").read_text(encoding="utf-8")
        width = re.search(r"@media \(max-width: (\d+)px\) \{ \.set-row:has\(\.button\) \{ grid-template-columns: minmax\(0, 1fr\);", css)
        self.assertGreaterEqual(int(width[1]) if width else 0, 560)
        self.assertRegex(css, r"\.dw-themes \{ display: grid; grid-template-columns: repeat\(auto-fit, minmax\(min\(100%, \d{3}px\), 1fr\)\);")

    def test_an_item_in_the_loot_fits_into_a_narrow_window(self):
        """The least width is for the tooltip. Next to the picture it was wider than a window of 380 pixels, and the page had to be moved sideways."""
        css = (STATIC / "style.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"\n\.tt \{ min-width: \d+px;", "otherwise this is not needed any more")
        self.assertRegex(css, r"\.loot-left > :last-child \{[^}]*min-width: 0;")

    def test_a_kept_item_fits_into_a_narrow_window(self):
        """The verdict of the AI and the button left no room for the name. In the modern design the verdict lay on top of it in windows of less than 480 pixels, and “Dunkelschimmervektoren” alone is 187 pixels wide."""
        css = (STATIC / "style.css").read_text(encoding="utf-8")
        blocks = {int(width): rules for width, rules in re.findall(r"@media \(max-width: (\d+)px\) \{[^\n]*\n((?:  [^\n]*\n)+)\}", css) if ".kept-row > summary" in rules}
        self.assertEqual(list(blocks), sorted(blocks, reverse=True), "of two rules that both fit the last one counts")
        narrow = blocks.get(620, "")
        self.assertRegex(narrow, r"\.kept-row > summary \{ grid-template-columns: 36px minmax\(0, 1fr\) auto 16px;")
        self.assertRegex(narrow, r"\.kept-what \{ grid-column: 2 / 4; overflow-wrap: anywhere; \}", "the name has the first line for itself, next to the picture and the arrow")
        for part, row in ((".kept-verdict", 2), (".kept-say + *", 2), (".kept-say", 3)):
            self.assertRegex(narrow, re.escape(part) + rf" \{{ (?:grid-column: [^;]+; )?grid-row: {row}; \}}", part)

    def test_the_passive_tree_fits_into_a_narrow_window(self):
        """The column was at least as wide as the buttons on top of the tree. In a window of 380 pixels the last ones and the edge of the side panel were out of view. The hint in the search field ended in the middle of a letter."""
        css = (STATIC / "style.css").read_text(encoding="utf-8")
        columns = re.findall(r"\.tree-stage \{[^}]*grid-template-columns: ([^;]+);", css)
        self.assertEqual([c.startswith("minmax(0, 1fr)") for c in columns], [True, True], columns)
        self.assertRegex(css, r"@container \(max-width: \d+px\) \{ \.tree-left, \.tree-right \{ flex-wrap: wrap; \}")
        self.assertRegex(css, r"#tree-search \{[^}]*text-overflow: ellipsis;")

    def test_the_browser_knows_every_font(self):
        """“font: 11.5px/1.2 inherit” is no font, a browser leaves such a line out. The names of the accent colours were larger than meant, and in a window of 380 pixels the fourth one was cut off."""
        for file in (*STATIC.glob("*.css"), *STATIC.glob("*.html")):
            fonts = re.findall(r"[{;\s]font:\s*([^;}]+)", file.read_text(encoding="utf-8"))
            self.assertEqual([f for f in fonts if "inherit" in f and f.strip() != "inherit"], [], file.name)
        columns = re.search(r"\n\.dw-palettes \{[^}]*grid-template-columns: ([^;]+);", (STATIC / "style.css").read_text(encoding="utf-8"))[1]
        self.assertIn("auto-fill", columns, "four next to each other only if there is room for their names")

    def test_the_stash_fits_into_a_narrow_window(self):
        """In a window of 380 pixels the last of the tabs with runes, soul cores and idols were out of view, and in the list the fields for the amounts were cut off."""
        css = (STATIC / "style.css").read_text(encoding="utf-8")
        for name in ("stash-tabs", "stash-subtabs"):
            self.assertIn("flex-wrap: wrap;", re.search(rf"\n\.{name} \{{([^}}]*)\}}", css)[1], name)
        self.assertIn("minmax(min(260px, 100%), 1fr)", re.search(r"\n\.list \{([^}]*)\}", css)[1])
        self.assertRegex(re.search(r"\n\.list-row \{([^}]*)\}", css)[1], r"minmax\(0, 1fr\) \d+px;.*overflow-wrap: anywhere;", "“Transmutation” is wider than its column there")

    def test_the_supports_of_a_skill_fit_into_a_narrow_window(self):
        """“Accelerated Growth -100% · Mana cost -85.1%, Area +71.5%” in one line made the whole tab wider than a window of 380 pixels as soon as a skill was opened, and the buttons at the top went out of view.
        An inline block goes to the next line as a whole, and only breaks if it is longer than one."""
        css, page = ((STATIC / f).read_text(encoding="utf-8") for f in ("style.css", "pob-more.js"))
        for name in ("sk-recommended-gem", "sk-whole"):
            rule = re.search(rf"\.{name} \{{([^}}]*)\}}", css)[1]
            self.assertIn("display: inline-block;", rule, name)
            self.assertNotIn("nowrap", rule, name)
        self.assertRegex(page, r'<span class="sk-whole">\$\{esc\(G\(o\.name\)\)\}', "a support that would add damage, with its number")

    def test_the_values_of_the_character_in_a_narrow_window(self):
        """Below 620 pixels there are two columns. The place, three columns wide, made a third one, and nobody could read what is in the fields next to it.
        What your gear gives and the damage of your skills ran out of their card."""
        css = (STATIC / "style.css").read_text(encoding="utf-8")
        narrow = re.search(r"@media \(max-width: 620px\) \{ (\.value-tiles.*) \}\n", css)[1]
        self.assertIn("repeat(2, minmax(0, 1fr))", narrow)
        self.assertIn(".value-field.wide { grid-column: 1 / -1; }", narrow)
        for box in (".pob-rows", ".build-grid"):
            self.assertRegex(css, re.escape(f"\n{box} {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(") + r"\d+px, 100%\), 1fr\)\);", box)

    def test_the_campaign_in_a_narrow_window(self):
        """In a window of 380 pixels the search builder was 155 pixels wide next to the names of its lines, and items, numbers and modifiers ran out of their card. The field for a search string of your own had 30 pixels."""
        css = (STATIC / "style.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"\n#camp-now, #search-builder, #search-extra \{ container-type: inline-size; \}")
        narrow = re.search(r"\n@container \(max-width: \d+px\) \{ (\.sb-line .*) \}\n", css)[1]
        for box in (".sb-line", ".search-new, .search-new.search-own, .sb-paste .search-new"):
            self.assertIn(f"{box} {{ grid-template-columns: minmax(0, 1fr);", narrow)
        self.assertRegex(css, r"\n@container \(max-width: \d+px\) \{ \.steps li \{ grid-template-columns: 26px minmax\(0, 1fr\); \} \.steps li > \.button-group \{ grid-column: 2; \} \}")
        for box in (r"\.search-builder", "#sb-result"):
            self.assertRegex(css, rf"\n{box} \{{[^}}]*display: grid; grid-template-columns: minmax\(0, 1fr\);", "otherwise the longest word makes it wider than its card")

    def test_the_endgame_in_a_narrow_window(self):
        """In a window of 380 pixels the deaths and items of the running map were 67 pixels and the last columns of the list 105 pixels outside of their window. So were long words of the checklist and its buttons."""
        css = (STATIC / "style.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"\n#eg-list, #eg-map-now, #eg-map-list \{ container-type: inline-size; \} #eg-map-list \{ overflow-x: auto; \}\n")
        self.assertRegex(css, r"\n@container \(max-width: \d+px\) \{ \.eg-map-active \{ grid-template-columns: repeat\(3, auto\);[^}]*\} \.eg-map-active > :first-child \{ grid-column: 1 / -1; \} \}")
        self.assertRegex(css, r"\n\.eg-check, \.eg-item \{ overflow-wrap: anywhere; \} @container \(max-width: \d+px\) \{ \.eg-item \{ grid-template-columns: minmax\(0, 1fr\); \}")

    def test_the_advisor_and_the_archive_in_a_narrow_window(self):
        """In a window of 380 pixels the field for your question was 14 pixels wide, in one of 560 pixels 70, because its buttons keep 300 pixels. A link among the goals made the page wider in every window, and tables of an answer ran out of it."""
        css, modern = ((STATIC / name).read_text(encoding="utf-8") for name in ("style.css", "modern.css"))
        self.assertRegex(css, r"\n\.conversation, \.archive-content \{ container-type: inline-size; \}\n")
        width = int(re.search(r"\n@container \(max-width: (\d+)px\) \{ \.question-box \{ grid-template-columns: minmax\(0, 1fr\); \} \.question-buttons \{ width: auto; \} \}\n", css)[1])
        self.assertGreater(width, 300 + 8 + 200, "next to the buttons the field has at least 200 pixels")
        self.assertRegex(css, r"\n@container \(max-width: \d+px\) \{ \.history-row \{ grid-template-columns: minmax\(0, 1fr\);")
        self.assertRegex(css, r"\.goals \{ grid-template-columns: minmax\(0, 1fr\); overflow-wrap: anywhere; \}")
        self.assertRegex(css, r"\n\.goal-new \{ display: grid; grid-template-columns: minmax\(0, 1fr\) auto;")
        self.assertRegex(css, r"\n\.md table \{ display: block; width: max-content; max-width: 100%; overflow-x: auto;")
        self.assertNotRegex(modern, r"\.md table \{[^}]*overflow: hidden", "the same in the modern design")

    def test_the_weapon_sets_end_before_the_gloves(self):
        """With Manifold Master there is a third button. In a window of 1366 pixels it stood 5 pixels below the gloves, in narrow ones already the second did."""
        css, slots = (STATIC / "style.css").read_text(encoding="utf-8"), json.loads((STATIC / "layout/inventory.json").read_text(encoding="utf-8"))["slots"]
        button, gap = float(re.search(r"\.weapon-sets button \{ min-width: min\(26px, ([\d.]+)cqw\)", css)[1]), float(re.search(r"\.weapon-sets \{[^}]*gap: min\(5px, ([\d.]+)cqw\)", css)[1])
        left, width = map(float, re.search(r"\.weapon-sets \{[^}]*left: ([\d.]+)%;[^}]*width: ([\d.]+)%", css).groups())
        self.assertLess(left + width / 2 + button + gap / 2, slots["gloves"][0], "two of them, in the middle below the weapon")
        three = re.search(r"\.weapon-sets:has\(:nth-child\(3\)\) \{ left: 0; width: ([\d.]+)%; justify-content: flex-end; \}", css)
        self.assertTrue(three and 3 * button + 2 * gap < float(three[1]) < slots["gloves"][0], "three of them")

    def test_values_from_a_screenshot_are_golden_with_every_palette(self):
        """“Changed values glow gold.” In the modern design --gold is the colour of the palette, so they were blue from the start."""
        css = (STATIC / "modern.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"--gold: var\(--a\)", "otherwise this is not needed any more")
        self.assertRegex(css, r'html\[data-theme="modern"\] \.value-field\.changed input[^{]*\{ border-color: #f5b544; \}')

    def test_the_effect_stands_below_long_words(self):
        """“Zaubergeschwindigkeit” is wider than its column in a list of 300 pixels, and stood on top of “Damage +2%”."""
        css = (STATIC / "style.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"\.craft-body, #wanted \{ container-type: inline-size; \}")
        narrow = re.search(r"@container \(max-width: 4\d\dpx\) \{ (\.craft-row, .*)", css)[1]
        self.assertRegex(narrow, r"^\.craft-row, \.want-row, \.want-first \{ grid-template-columns: minmax\(0, 1fr\);")
        self.assertRegex(narrow, r"\.craft-line \{ grid-template-columns: \d\dpx minmax\(0, 1fr\);.*\.craft-line > \.want-effect \{ grid-column: 2; \}")

    def test_long_names_of_passives(self):
        """“Kreaturen-Wiederbelebungsgeschwindigkeit” is wider than its column in “What is not included?”, in a window of any size."""
        css = (STATIC / "style.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"\.about-row \{ display: grid; grid-template-columns: minmax\(\d+px, \d+%\) minmax\(0, 1fr\); overflow-wrap: break-word;")

    def test_a_long_title_stays_next_to_its_arrow(self):
        """A step with several bones does not fit into one line. A title as wide as the box went below its arrow."""
        css = (STATIC / "style.css").read_text(encoding="utf-8")
        left, gap, arrow = (int(re.search(r"\.craft-step > summary" + rule, css)[1]) for rule in (r" > :first-child \{[^}]*max-width: calc\(100% - (\d+)px\)", r" \{[^}]*gap: 0 (\d+)px", r"::before \{[^}]*font-size: (\d+)px"))
        self.assertGreaterEqual(left, gap + arrow)

    def test_a_remark_can_go_into_two_lines(self):
        """“then better than yours” is longer than its column in some languages."""
        rule = re.search(r"\.craft-better \{([^}]*)\}", (STATIC / "style.css").read_text(encoding="utf-8"))[1]
        self.assertNotIn("nowrap", rule)
        self.assertIn("inline-block", rule)

    def test_the_numbers_stay_in_their_box(self):
        """Each column was at least 300 pixels wide. Next to the item there is less room in a window of 861 to 900 pixels, and the differences stood outside of the box."""
        columns = re.search(r"\.deltas \{[^}]*grid-template-columns: ([^;]+);", (STATIC / "style.css").read_text(encoding="utf-8"))[1]
        self.assertRegex(columns, r"minmax\(min\(100%, ")

    def test_a_value_on_the_card_keeps_its_whole_name(self):
        """“Augmentation des Dégâts des sorts” and in Russian even the Life row ended with “…”. The card has no tooltip that shows the rest."""
        rule = re.search(r"\.row span:first-child \{([^}]*)\}", (STATIC / "card.html").read_text(encoding="utf-8"))[1]
        for cut in ("nowrap", "ellipsis", "hidden"):
            self.assertNotIn(cut, rule)

    def test_the_bars_of_a_death_can_be_compared(self):
        """In a narrow window every bar was as wide as its words left room for, so a smaller share could have the longer bar."""
        css = (STATIC / "style.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"@media \(max-width: 480px\) \{ \.death-row \{[^}]*\} \.death-bar \{ grid-area: 2 / 1 / auto / -1; \} \}")

    def test_the_buttons_of_an_import_stay_in_view(self):
        """In a low window the list kept its share of the height, and “Read in” was below the edge, where no mouse could reach it."""
        css = (STATIC / "style.css").read_text(encoding="utf-8")
        rule = re.search(r"\.ask-build \.window \{([^}]*)\}", css)[1]
        self.assertRegex(rule, r"max-height: calc\(100vh - \d+px\); display: flex; flex-direction: column")
        for part in (".build-cards", ".pob-content"):  # only what can be scrolled gives way
            self.assertIn("overflow-y: auto", re.search(re.escape(part) + r" \{([^}]*)\}", css)[1], part)


class Calculating(Page):
    def test_a_range_below_zero(self):
        shown = self.run_page("app.js", ["range"], "return range(given);", "(-25--15)% to all", "+(5-8) to Strength", "(1.5-2.5)%", "-1 Prefix")
        self.assertEqual(shown, ["(-25 – -15)% to all", "+(5–8) to Strength", "(1.5–2.5)%", "-1 Prefix"])

    def test_it_goes_on_after_another_tab(self):
        """Path of Building 2 can need a minute. Whoever looks at another tab in the meantime must not find “is calculating …” for ever.
        And no tab that is closed keeps a timer running: there are more than twenty of them after the start."""
        r = self.run_page("pob-more.js", ["pobPoll", "pobGoOn"], """
            const shown = [], timers = [], tabs = { loot: true, tree: false }, $ = id => ({ classList: { contains: () => tabs[id.slice(5)] } }), setTimeout = f => timers.push(f);
            let asked = 0;
            const api = async () => { asked++; return { pending: asked < 3 ? 5 : 0 }; }, wait = () => new Promise(r => setImmediate(r));
            const open = async t => { for (const x in tabs) tabs[x] = x === t; pobGoOn('tab-' + t); await wait(); }, later = async () => { timers.splice(0).forEach(f => f()); await wait(); };
            return (async () => {
              pobPoll('craft loot:1', () => '/api/craft', 'tab-loot', d => shown.push(d.pending));
              await wait();
              if (given === 'stays') { await later(); await later(); await later(); return [shown, asked, timers.length]; }
              await open('tree'); await later(); const away = [asked, timers.length];
              await later(); await open('loot'); await later(); await later();
              return [shown, asked, timers.length, ...away];
            })();""", "stays", "another tab")
        self.assertEqual(r, [[[5, 5, 0], 3, 0], [[5, 5, 0], 3, 0, 1, 0]], "asked only while the tab is open, until the numbers are there, and nothing waits after that")

    def test_a_list_is_only_drawn_if_something_is_new(self):
        """While Path of Building 2 calculated, the crafting list was drawn every second. A click that began on the old line and ended on the new one was lost."""
        r = self.run_page("fold.js", ["drawn", "redraw", "letGo", "placeIn", "atPlace", "placeOf", "oneStop"], """
            let html = '', times = 0, later = [];
            const document = { activeElement: null }, setTimeout = f => later.push(f), line = {};
            const box = { set innerHTML(x) { html = x; times++; }, get firstChild() { return html; }, contains: x => x === line, querySelectorAll: () => [] };
            const seen = [], step = f => { f(); seen.push(times); };
            step(() => redraw(box, '<details data-open="a" >1'));
            step(() => redraw(box, '<details data-open="a" >1'));
            step(() => redraw(box, '<details data-open="a" open>1'));  // you have opened it
            step(() => redraw(box, '<details data-open="a" open>2'));
            step(() => { held.by = line; redraw(box, '3'); redraw(box, '4'); });
            step(() => { letGo(); });
            step(() => { later.forEach(f => f()); });
            return [seen, html];""", 0)[0]
        self.assertEqual(r, [[1, 1, 1, 2, 2, 2, 3], "4"], "the end of the click comes first, then the newest answer")

    def test_drawn_again_while_somebody_is_typing(self):
        """The next letter came before the first one."""
        shown = self.run_page("fold.js", ["drawn", "redraw", "placeIn", "whatItDoes", "atPlace", "placeOf", "oneStop"], """
            const at = { getBoundingClientRect: () => ({ top: 0 }) }, out = [], field = { ...at, id: 'key', type: given.type, selectionStart: given.caret, selectionEnd: given.caret, dataset: {}, closest: () => null };
            const same = { ...at, type: given.type, focus: () => out.push('focus'), setSelectionRange: (...x) => out.push(x) }, document = { activeElement: field, getElementById: () => same };
            redraw({ contains: x => x === field, querySelectorAll: () => [field] }, 'new'); return out;""", {"type": "password", "caret": 3}, {"type": "checkbox", "caret": None})
        self.assertEqual(shown, [["focus", [3, 3]], ["focus"]])

    # A box with places at [x, y, width]: every one is 10 high
    PLACES = """
        const document = { activeElement: null }, on = {};
        const place = ([id, x, y, w = 10]) => ({ dataset: { place: id }, tabIndex: 9, isConnected: true, getBoundingClientRect: () => ({ left: x, top: y, right: x + w, bottom: y + 10, width: w, height: 10 }),
            focus() { document.activeElement = this; on.focusin({ target: this }); }, blur() { document.activeElement = null; }, click() { clicked.push(id); }, closest: () => null });
        const clicked = [], box = { places: [], querySelectorAll: () => box.places, addEventListener(e, f) { on[e] = f; }, contains: x => box.places.includes(x) };
        const at = () => document.activeElement?.dataset.place, stops = () => box.places.filter(x => x.tabIndex === 0).map(x => x.dataset.place);
    """

    def test_slots_and_rows_with_the_keyboard(self):
        """Only the mouse reached them. Now Tab leads into the box once, and the arrow keys go to the nearest one, also over a gap."""
        shown = self.run_page("fold.js", ["drawn", "placeOf", "oneStop", "nextPlace", "arrowKeys"], self.PLACES + """
            box.places = [['a', 0, 0], ['b', 12, 0], ['c', 0, 12], ['wide', 40, 11, 30], ['d', 0, 60]].map(place);
            arrowKeys(box); oneStop(box); const before = stops(), out = [];
            box.places[0].focus();
            for (const key of given) { let stopped = false; on.keydown({ key, target: document.activeElement, repeat: false, preventDefault() { stopped = true; } }); out.push(at() + (stopped ? '' : ' -')); }
            const mine = document.activeElement; on.click({ detail: 1 });
            return [before, out, clicked, stops(), at() ?? null];""",
                              ["ArrowRight", "ArrowRight", "ArrowLeft", "ArrowDown", "ArrowDown", "ArrowUp"], ["End", "ArrowDown", "Home", "Enter", " ", "x"])
        self.assertEqual(shown, [[["a"], ["b", "wide", "b", "c", "d", "c"], [], ["c"], None], [["a"], ["d", "d -", "a", "a", "a", "a -"], ["a", "a"], ["a"], None]])

    def test_the_focus_after_drawing_again(self):
        """It stays on the same slot. If that one is gone, for example a point you have just marked as taken, it goes to the next."""
        shown = self.run_page("fold.js", ["drawn", "placeIn", "whatItDoes", "atPlace"], self.PLACES + """
            box.places = ['1', '2', '3'].map(x => place([x, 0, 0]));
            const was = placeIn(box, box.places[given.at]);
            box.places = given.then.map(x => place([x, 0, 0]));
            return atPlace(box, was).dataset.place;""", {"at": 1, "then": ["new", "1", "2", "3"]}, {"at": 1, "then": ["1", "3"]}, {"at": 2, "then": ["1", "2"]})
        self.assertEqual(shown, ["2", "3", "2"])

    def test_the_focus_in_a_list_with_ticks_and_buttons(self):
        """Every tick in the campaign and the goals, “Undo” and the choice of the design lost it, so Tab began at the top of the page again."""
        shown = self.run_page("fold.js", ["drawn", "placeIn", "whatItDoes", "atPlace", "nextFocus"], """
            const Node = { DOCUMENT_POSITION_FOLLOWING: 4 }, place = (what, n) => ({ what, n, tabIndex: 0, dataset: {}, attributes: [{ name: 'class', value: 'x' + n }, { name: 'data-goal', value: what }], closest: () => null, getClientRects: () => what === 'hidden' ? [] : [1] });
            const list = names => { const all = names.map(place); return { all, querySelectorAll: () => all, contains: x => all.includes(x), compareDocumentPosition: y => y.n > all.length ? 4 : 2 }; };
            const before = list(['tick a', 'delete a', 'tick b', 'delete b']), was = placeIn(before, before.all[given.at]), after = list(given.then);
            const document = { getElementById: () => null, querySelectorAll: () => [...after.all, place('hidden', 98), place('behind the list', 99)] };
            return (atPlace(after, was) || nextFocus(after)).what;""",
                              {"at": 0, "then": ["tick b", "delete b", "tick a", "delete a"]}, {"at": 1, "then": ["tick b", "delete b"]}, {"at": 3, "then": ["tick a", "delete a"]}, {"at": 1, "then": []})
        self.assertEqual(shown, ["tick a", "delete b", "delete a", "behind the list"])

    def test_no_button_is_switched_off_while_it_waits(self):
        """A button that is “disabled” loses the focus. Only what needs something to be filled in first, or closes after it, may be."""
        there = {(p.name, m[1]) for p in STATIC.glob("*.js") for m in re.finditer(r"([\w.]+|\$\([^)]*\))\.disabled = true", p.read_text(encoding="utf-8"))}
        self.assertEqual(there, {("character.js", "$('#char-apply')"), ("theme.js", "out"), ("build-file.js", "go"), ("pob-code.js", "go"), ("pob-code.js", "s")}, "use busy(), only dialogs that close may do it")
        self.assertIn("e.target.closest('[aria-disabled=\"true\"]')", (STATIC / "fold.js").read_text(encoding="utf-8"))

    def test_one_question_per_passive(self):
        """Every move of the mouse draws the tooltip again. Each time another question was asked, and all of them went on."""
        r = self.run_page("pob-more.js", ["pobNodeTip", "pobAskNode"], """
            let pobNodeTimer = 0, pobNodeAsked = null, n = 0;
            const pobInfo = { ok: true }, TREE = { K: { a: { t: 'notable' }, b: { t: 'notable' } }, hover: null }, pobNodes = new Map(), tip = {}, timers = new Map(), asked = [];
            const setTimeout = f => { timers.set(++n, f); return n; }, clearTimeout = i => timers.delete(i), $ = () => null, pobNodeText = () => '';
            const api = async p => { asked.push(p.slice(-1)); return { pending: asked.length < given ? 1 : 0 }; };
            const move = k => { TREE.hover = k; for (let i = 0; i < 5; i++) pobNodeTip(k); }, later = async () => { const x = [...timers.values()]; timers.clear(); x.forEach(f => f()); await new Promise(r => setImmediate(r)); };
            return (async () => {
              move('a'); const first = timers.size; await later(); move('a'); const second = timers.size;
              move('b'); for (let i = 0; i < 9; i++) await later();
              const known = [...pobNodes.keys()]; move('b'); await later(); move('a'); await later();
              return [first, second, asked, known, timers.size];
            })();""", 4)[0]
        self.assertEqual(r, [1, 1, ["a", "b", "b", "b", "a"], ["b"], 0], "it stops for a passive the mouse has left, and asks again when it comes back")

    def test_what_was_started_in_a_closed_tab(self):
        """All tabs are filled at the start, and a card in a closed tab can be drawn again."""
        r = self.run_page("pob-more.js", ["pobPoll", "pobGoOn"], """
            const timers = [], asked = [], tab = { open: false }, $ = () => ({ classList: { contains: () => tab.open } }), setTimeout = f => timers.push(f), api = async p => { asked.push(p); return { pending: 0 }; };
            return (async () => {
              for (const p of ['old', 'new']) pobPoll('skills', () => p, 'tab-skills', () => {});
              const before = [asked.length, timers.length];
              pobPoll.swap = null;  // a way in the passive tree was closed
              tab.open = true; pobGoOn('tab-skills'); pobGoOn('tab-skills');
              await new Promise(r => setImmediate(r));
              return [...before, asked];
            })();""", 1)[0]
        self.assertEqual(r, [0, 0, ["new"]], "once, and only the newest question")

    def test_every_tab_goes_on(self):
        shown = self.run_page("app.js", ["showTab"], """
            const TABS = ['character', 'loot'], tip = { style: {} }, history = { replaceState() {} }, stashTab = 1, on = {}, out = [];
            const el = id => ({ id, dataset: {}, classList: { toggle: (c, x) => { on[id] = x; } } }), $$ = s => s === '.tab' ? ['tab-character', 'tab-loot'].map(el) : [];
            globalThis.window = { pobGoOn: t => out.push([t, on[t]]) };
            showTab('loot'); showTab('character'); console.log(JSON.stringify(out));""")
        self.assertEqual(shown, [["tab-loot", True], ["tab-character", True]], "after the tab is open")


class Updates(Page):
    def test_the_numbers_in_the_open_tab_follow_the_gear(self):
        """The tree tab kept the numbers of the old weapon until something in the tree changed. “tree” is the tab that is open."""
        r = self.run_page("app.js", ["poll", "askState"], """
            let S = null, stateText = '', dropsHash = null, state; const asked = [], rest = () => {}, G = {}, gameTexts = 0, L = String, LS = String, TREE = { ready: given.ready };
            const $ = n => ({ classList: { contains: () => n === '#tab-' + given.tab } }), document = { querySelector: () => null }, isBusy = () => false, api = async () => state, loadDrops = async () => { dropsHash = state.drops_hash; };
            const window = { LANGUAGE: {}, watchLoading: rest, loadCraft: rest, loadCampaign: rest, loadSkills: () => asked.push('skills'), loadPobCalc: async () => asked.push('character'), pobTree: () => asked.push('tree') }, loadArchive = async () => asked.push('archive');
            const [tellRepaired, renderHeader, renderCharacter, renderInventory, renderBuild, renderGuideGear, renderStash, renderGoals, renderQuests, renderPatch, renderSettings, lootInfo, renderUpdate] = Array(13).fill(rest);
            return (async () => { for (const [drops_hash, skills_status] of [[1, 'old'], [1, 'old'], [2, 'old'], [3, 'new'], [3, 'new']]) { state = { drops_hash, skills_status, archive_status: skills_status, status: {}, char: {}, slot_label: {} }; await poll(); } return asked; })();""",
                          *({"tab": tab, "ready": ready} for tab, ready in (("tree", True), ("tree", False), ("character", True), ("skills", True), ("loot", True), ("archive", True))))
        self.assertEqual(r, [["tree"] * 2, [], ["character"] * 3, ["skills"] * 2, [], ["archive"] * 2], "2 is only one more result for the loot: the tree must not begin again")

    def test_numbers_that_are_asked_for_again(self):
        """The gear has changed: the tooltip that is waiting asks once more, and the chosen way keeps its numbers until the new ones are there."""
        r = self.run_page("pob-more.js", ["pobNodeTip", "pobAskNode"], """
            const window = {}, tip = {}, asked = [], timers = [], drawn = [], nodes = {}, renderPobNear = () => {}, draw = renderPobNear, clearTimeout = renderPobNear, pobNodeText = () => '', $ = () => null;
            const TREE = { K: { a: { t: 'notable' }, b: { t: 'notable' } }, hover: 'a', way: null }, treeOf = () => ({ nodes }), pobInfo = { ok: true }, pobNodes = new Map(), api = async p => { asked.push(p.slice(-1)); return { pending: 0 }; }, setTimeout = f => timers.push(f), pobNearValue = {};
            let pobNodeTimer = 0, pobNodeAsked = null, pobSwap = null, pobNear = null, answer;
            const pobPoll = (name, path, tab, show) => { asked.push(name); if (name === 'swap') answer = show; }, renderWay = () => drawn.push(pobSwap), wait = async () => { timers.splice(0).forEach(f => f()); await new Promise(r => setImmediate(r)); };
            const chooseWay = eval(code.match(/^window.chooseWay = [^]*?^};/m)[0]);
            eval(code.match(/^window.pobTree = [^]*?^};/m)[0]);
            return (async () => {
              if (given.tip) pobNodeTip('a');
              if (given.moved) TREE.hover = 'b';
              if (given.way) { chooseWay(given.way); answer('first numbers'); drawn.length = 0; }
              if (given.taken) nodes[given.taken] = 'main';
              window.pobTree(); await wait();
              return [asked, drawn, TREE.way, pobSwap];
            })();""", {"tip": True}, {"tip": True, "moved": True}, {}, {"way": ["a", "b"]}, {"way": ["a", "b"], "taken": "a"}, {"way": ["a", "b"], "taken": "b"})
        self.assertEqual(r, [[["tree", "a"], [], None, None], [["tree"], [], None, None], [["tree"], [], None, None], [["swap", "swap", "tree"], ["first numbers"], ["a", "b"], "first numbers"],
                             [["swap", "swap", "tree"], [None], ["b"], None], [["swap", "tree"], [None], None, None]])

    def test_the_way_follows_what_it_is_best_for(self):
        """With another choice under “Best for” the list was sorted anew, but the points to give up for the chosen way stayed the ones that cost the choice before the least.
        The list can also show another way to the same passive then. The box stayed at the old one, and a click on the row closed it."""
        there, other = [["x"], ["a", "b"]], [["x"], ["c", "d", "b"]]
        cases = (("near-choice", ["a", "b"], there, None), ("near-choice", ["a", "b"], other, None), ("near-choice", ["a", "b"], [["x"]], ["e", "b"]), ("near-choice", ["a", "b"], [], None),
                 ("near-choice", None, there, None), ("near-cheap", ["a", "b"], other, None), ("near-cheap", ["a", "b"], [["x"]], ["e", "b"]))
        clicks = ((None, there[1:]), (["a", "b"], there[1:]), (["a", "b"], other[1:]), (["x"], there[1:]))
        r = self.run_page("pob-more.js", [], """
            const asked = [], TREE = { way: given.way }, localStorage = { setItem: () => {} }, renderPobNear = () => asked.push('list'), chooseWay = w => asked.push(w);
            const rows = given.rows.map(way => ({ dataset: { node: way.at(-1), way: String(way) } })), $$ = () => rows, pobBestWay = () => given.best && { way: given.best };
            const [change, click] = [...code.matchAll(/\\$\\('#tree-near'\\)\\.addEventListener\\('\\w+', (e => \\{[^]*?\\n\\})\\);/g)].map(m => eval('(' + m[1] + ')'));
            if (given.id === 'row') click({ target: { closest: () => rows[0] } });
            else change({ target: { id: given.id, value: 'survive' } });
            return asked;""", *({"id": i, "way": way, "rows": rows, "best": best} for i, way, rows, best in cases), *({"id": "row", "way": way, "rows": rows, "best": None} for way, rows in clicks))
        self.assertEqual(r[:len(cases)], [["list", ["a", "b"]], ["list", ["c", "d", "b"]], ["list", ["e", "b"]], ["list", ["a", "b"]], ["list"], ["list", ["c", "d", "b"]], ["list", ["a", "b"]]])
        self.assertEqual(r[len(cases):], [[["a", "b"]], [None], [["c", "d", "b"]], [["a", "b"]]])


class Tree(Page):
    """Clicks in the passive tree: saved after a moment, while the server is slow, brings something new itself or cannot be reached."""

    def test_passives_that_are_different_for_a_class(self):
        r = self.run_page("tree.js", ["ownTree", "prepare"], """
            const GRID = 400, TREE = { pos: new Map(), nb: new Map(), grid: new Map() }, node = (n, a) => ({ n, s: [n], i: n, x: 0, y: 0, t: 'notable', a });
            prepare({ nodes: { 1: node('Raw Power'), 2: node('Mana', 'Witch3'), 3: node('Lich', 'Witch3') }, edges: [], classes: [], by_class: { Witch: { 1: { n: 'Raw Destruction', s: ['Minions'], i: 'x' } }, Witch3: { 2: { n: 'Minion Duration', s: [], i: 'y' } } } }, given);
            return [1, 2].map(k => TREE.K[k]).map(n => [n.n, n.i, n.s.length, n.t]);""", {"class": None}, {"class": "Ranger", "ascendancy": None}, {"class": "Witch", "ascendancy": None}, {"class": "Witch", "ascendancy": {"id": "Witch3", "start": "3"}})
        general = [["Raw Power", "Raw Power", 1, "notable"], ["Mana", "Mana", 1, "notable"]]
        self.assertEqual(r, [general, general, [["Raw Destruction", "x", 1, "notable"], general[1]], [["Raw Destruction", "x", 1, "notable"], ["Minion Duration", "y", 0, "notable"]]])

    def test_the_hint_in_the_search_field(self):
        """Next to “Undo” it was cut off. Where the whole one does not fit there is a shorter one."""
        shown = self.run_page("tree.js", ["searchHint"], """
            const L = String, field = { clientWidth: given }, $ = () => field, getComputedStyle = () => ({ font: '', paddingLeft: '10px', paddingRight: '10px' });
            const document = { createElement: () => ({ getContext: () => ({ measureText: t => ({ width: t.length * 6 }) }) }) };
            searchHint();
            return field.placeholder;""", 200, 104, 103)
        self.assertEqual(shown, ["Search nodes …", "Search nodes …", "Search …"])

    def test_another_class_while_the_page_is_open(self):
        """With another class or a new ascendancy in Settings → Character the tab kept the old tree until the page was loaded again, and a click took the way from the old start."""
        r = self.run_page("tree.js", ["ownTree", "treePath", "isDeleted", "loaded", "loadTree", "prepare", "pollTree"], """
            const L = String, GRID = 400, SPRITE_NAMES = [], ways = [], loads = [], boxes = {}, document = { hidden: false };
            const TREE = { pos: new Map(), nb: new Map(), grid: new Map(), undo: [], unsaved: new Map(), status: 0 }, $ = n => boxes[n] ??= { classList: { contains: () => given.open } };
            const showUndo = () => {}, loadTreeTexts = showUndo, loadSprite = async n => { loads.push(n); }, showWhole = showUndo, renderTreePage = showUndo, draw = showUndo, chooseWay = w => { ways.push(w); TREE.way = w; };
            const node = (t, a) => ({ n: t, s: [], i: '', x: 0, y: 0, t, a }), starts = { Druid: '1', Witch: '2' }, asc = { Oracle: { id: 'Druid1', name: 'Oracle', start: '3' }, Lich: { id: 'Witch3', name: 'Lich', start: '4' } };
            const data = () => ({ version: 1, nodes: { 1: node('start'), 2: node('start'), 3: node('asc-start', 'Druid1'), 4: node('asc-start', 'Witch3'), 5: node('normal') }, edges: [['1', '5'], ['2', '5']], classes: [{ name: 'Druid', ascendancies: [asc.Oracle] }, { name: 'Witch', ascendancies: [asc.Lich] }] });
            let now = ['Druid', 'Oracle'], asked = 0;
            const api = async () => ({ version: 1, data: true, status: { current: {}, targets: {} }, class: now[0], start: starts[now[0]], ascendancy: asc[now[1]] || null }), loadJson = async () => { asked++; return data(); };
            const seen = () => [TREE.class, TREE.start, TREE.ascStart, TREE.visible.join(''), (TREE.nb.get('5') || []).join(''), asked];
            return (async () => {
              await loadTree(); const out = [seen()]; TREE.way = ['5']; TREE.hover = TREE.marked = '3';
              for (const next of given.then) { now = next; await (given.open ? pollTree() : loadTree()); out.push(seen()); }
              return [...out, ways.length, TREE.hover, TREE.marked, loads.at(-1)];
            })();""", *({"open": o, "then": [["Druid", "Oracle"], ["Witch", None], ["Witch", "Lich"]]} for o in (True, False)))
        druid = ["Druid", "1", "3", "1235", "1"]
        self.assertEqual(r, [[[*druid, 1], [*druid, 1], ["Witch", "2", None, "125", "2", 2], ["Witch", "2", "4", "1245", "2", 3], 1, None, None, "background-witch"]] * 2)

    def test_a_click_right_before_the_page_goes(self):
        """Clicks are saved together after a moment. Whoever closed the window or loaded the page again in this moment lost them without a word."""
        clicks = {"nodes": {"5": ["main"]}, "attributes": {}}
        r = self.run_page("tree.js", ["clicksOf", "saveOnLeaving"], """
            const sent = [], WHOSE = { 'X-Example': 1 }, window = { TOKEN: 'ab' }, TREE = { unsaved: new Map(given) }, fetch = async (path, o) => { sent.push([path, o.method, o.keepalive, o.headers['X-Token'], o.headers['X-Example'], JSON.parse(o.body)]); };
            saveOnLeaving(); return sent;""", [["current", clicks], ["e-1", clicks]], [])
        self.assertEqual(r, [[["/api/tree", "POST", True, "ab", 1, {"kind": "current", "clicks": clicks}], ["/api/tree", "POST", True, "ab", 1, {"kind": "target", "target": "e-1", "clicks": clicks}]], []])
        self.assertIn("window.addEventListener('pagehide', saveOnLeaving);", (STATIC / "tree.js").read_text(encoding="utf-8"))

    def test_a_click_right_before_another_character(self):
        """Chosen on this page: the click is saved first. Chosen somewhere else, the page can only load again, and its clicks must not go into the tree of the other character."""
        r = self.run_page("setup.js", [], """
            const done = [], TREE = { unsaved: new Map([['current', {}]]) }, SETUP = { profileStart: 'A' }, saveNow = async () => { done.push(given); if (given === 'saved') TREE.unsaved.clear(); };
            const api = async (path, d) => { done.push(d.folder); }, location = { reload: () => done.push('loaded again with ' + TREE.unsaved.size) }, showMessage = m => done.push(m), window = {};
            const chosen = eval('(' + code.match(/\\$\\('#profile'\\)\\.addEventListener\\('change', (async e => \\{[^]*?\\n\\})\\);/)[1] + ')'), state = eval(code.match(/window\\.setupState = (j => \\{[^]*?\\n\\});/)[1]);
            return (async () => { if (given) await chosen({ target: { value: 'B' } }); else state({ profile: 'B' }); return done; })();""", "saved", "not saved", "")
        self.assertEqual(r, [["saved", "B", "loaded again with 0"], ["not saved", "B", "loaded again with 0"], ["loaded again with 0"]])

    def test_a_folder_that_was_found(self):
        """It is in the list of the characters without being one of them, and only the button adds it."""
        r = self.run_page("setup.js", ["addFound"], """
            const L = (x, ...v) => typeof x === 'string' ? x : String.raw({ raw: x }, ...v), esc = x => x, done = [], window = {}, TREE = {}, TOUR = null, box = {}, button = { classList: { toggle: () => {} } };
            const SETUP = { profileList: '', found: [], autoShown: true }, $ = x => x === '#profile' ? box : button, state = eval(code.match(/window\\.setupState = (j => \\{[^]*?\\n\\});/)[1]);
            const old = { folder: 'A', name: 'Ada', active: true }, found = { folder: 'B - Copy', name: 'Ada', class: 'Witch', level: 5, twice: true }, answer = profiles => ({ profile: 'A', profiles, found: profiles.length > 1 ? [] : given.found ? [found] : [], ai: {} });
            const poll = async () => state(answer([old, { ...found, name: 'Bea' }])), showMessage = m => done.push(m), api = async (path, d) => { done.push(d); }, runDialog = async html => { done.push(html.includes('already'), html.includes('B - Copy')); return given.click; };
            state(answer([old])); done.push(box.innerHTML.includes('__found'));
            return addFound().then(() => [...done, box.innerHTML.includes('__found')]);""", {"found": True, "click": "B - Copy"}, {"found": True, "click": ""}, {"found": False, "click": ""})
        self.assertEqual(r, [[True, True, True, {"action": "add", "folder": "B - Copy"}, "“Bea” is in your list now.", False], [True, True, True, True], [False, False, False, False]])

    def test_a_click_right_before_a_new_character(self):
        """The page loads again with the new character. What could not be saved must not go into its tree."""
        r = self.run_page("setup.js", [], """
            const done = [], TREE = { unsaved: new Map([['current', {}]]) }, SETUP = { new: given, step: 1, st: {} }, S = { ai: {} }, SETUP_STEPS = ['build'], $ = () => ({ value: 'Corwin' }), api = async (path, d) => { done.push(d.new); };
            const location = { reload: () => done.push('loaded again with ' + TREE.unsaved.size) }, sessionStorage = { setItem: () => {} }, setupGo = async n => { done.push(`step ${n}`); }, setupOffer = () => {}, setupMessage = m => done.push(m);
            const click = eval('(' + code.match(/\\$\\('#setup'\\)\\.addEventListener\\('click', (async e => \\{[^]*?\\n\\})\\);/)[1] + ')'), button = { dataset: { setup: 'character' }, closest: () => button };
            return click({ target: button }).then(() => done);""", True, False)
        self.assertEqual(r, [[True, "loaded again with 0"], [False, "step 2"]])

    def test_names_after_a_screenshot(self):
        """They were English in a game in another language, next to a tree with its names."""
        r = self.run_page("tree.js", ["readScreenshot"], """
            const L = (x, ...v) => typeof x === 'string' ? x : String.raw({ raw: x }, ...v), LS = L, esc = L, rest = () => {}, targetKey = () => 'final', saveNow = rest, rememberImport = rest, loaded = rest, renderTreePage = rest, fitView = rest, draw = rest;
            const node = (n, name, t = 'notable') => ({ n, name, t }), TREE = { K: { 1: node('Raw Power', 'Rohe Kraft'), 2: node('Mana', 'Mana', 'normal'), 3: node('Clarity', 'Klarheit', 'keystone') } };
            const api = async () => ({ import: { recognised: 2, source: 'Screenshot', added: ['1', '2'], removed: ['3'], whole: true, before: { nodes: {} }, ...given } });
            return readScreenshot('current', {}, null).then(() => TREE.message.replace(/<[^>]+>/g, ''));""", {}, {"guessed": ["1"], "apart": 4, "jpeg": True}, {"guessed": [], "apart": 0, "jpeg": False},
                          {"removed": ["3"] * 10, "before": {"nodes": {str(i): "main" for i in range(40)}}}, {"removed": ["3"] * 10, "before": {"nodes": {str(i): "main" for i in range(60)}}})
        self.assertIn("+2 new: Rohe Kraft. −1 removed: Klarheit.", r[0])
        self.assertEqual([x.count("⚠") for x in r], [0, 3, 0, 1, 0])
        for said in ("please check them: Rohe Kraft", "way to your start: 4", "is a JPEG"):
            self.assertIn(said, r[1])
        self.assertIn("a large part of your tree", r[3])

    def test_your_own_names_for_targets(self):
        """They went through the translation: a target called “Boss” was “a boss”, and in a German app “Life” was “Leben”."""
        r = self.run_page("tree.js", ["targetName", "renderTargetChoice"], """
            const L = (x, ...v) => typeof x === 'string' ? x : String.raw({ raw: x }, ...v), LS = x => ({ Life: 'Leben', 'Final tree': 'Finaler Baum' })[x] || x, esc = x => x, box = {}, $ = () => box;
            const TREE = { info: { target_active: given, final_target: given, target_list: [{ key: 'final', name: 'Final tree', filled: true }, { key: 'e-1', name: 'Life', filled: true }] } };
            const narrow = {}, texts = matches => { narrow.matches = matches; renderTargetChoice(); return [...box.innerHTML.matchAll(/<option[^>]*>([^<]*)/g)].map(m => m[1]).slice(0, 3); };
            return [...texts(false), texts(true)[2]];""", "e-1", "final")
        self.assertEqual(r, [["Target: automatic (Life)", "Target: Finaler Baum ✓", "Target: Life (final target) ✓", "Life (final target) ✓"],
                             ["Target: automatic (Finaler Baum)", "Target: Finaler Baum (final target) ✓", "Target: Life ✓", "Life ✓"]])  # the last one: in a narrow window
        self.assertNotRegex((STATIC / "tree.js").read_text(encoding="utf-8"), r"LS\([\w.?]*target_name\)")  # neither above the side panel nor in the question whether to copy it

    def test_an_ascendancy_with_the_passives_of_another(self):
        """The Abyssal Lich has those of the Lich, and a picture of its own in the middle"""
        r = self.run_page("tree.js", ["ownTree", "prepare"], """
            const GRID = 400, TREE = { pos: new Map(), nb: new Map(), grid: new Map() }, node = (t, a, x) => ({ n: t, s: [], i: '', x, y: 0, t, a });
            const lich = { id: 'Witch3', start: '3' }, abyssal = { id: 'Witch3b', start: '3' };
            prepare({ nodes: { 1: node('normal', undefined, 5), 2: node('normal', 'Witch3', 100), 3: node('asc-start', 'Witch3', 300), 4: node('normal', 'Witch1', 900) }, edges: [['2', '3']], by_class: {},
              classes: [{ name: 'Witch', ascendancies: [{ id: 'Witch1' }, lich, abyssal] }] }, { class: 'Witch', ascendancy: { lich, abyssal }[given] || null });
            return [TREE.visible, TREE.pos.get('2') || null, TREE.bgFrame, TREE.nb.get('2') || null];""", None, "lich", "abyssal")
        self.assertEqual(r, [[["1"], None, "classWitch:Class0", None], [["1", "2", "3"], [-100, 0], "classWitch:Class2", ["3"]], [["1", "2", "3"], [-100, 0], "classWitch:Class3", ["3"]]])

    def test_passives_that_are_not_there_yet(self):
        """The “Paths Not Taken” of an Oracle only appear with “The Unseen Path”, others with some passives of their group. The app drew them for everybody, found them and led over them.
        Here 9 is in the ascendancy (from 8), 2 and 6 need it, and 7 needs 4 and 5. There are two ways from 1 to 5: over 2, or over 3 and 4."""
        cases = [{"current": "1", "target": "129", "mode": m} for m in ("current", "comparison", "target")] + [{"current": "19", "target": "", "mode": "current"}, {"current": "145", "target": "", "mode": "comparison"},
                 {"current": "12", "target": "", "mode": "current"}, {"current": "1", "target": "", "mode": "current", "marked": "2"}]
        cases += [{"current": all_, "target": "", "mode": "current", "remove": k} for all_, k in (("12345679", "9"), ("12345679", "4"), ("126", "6"), ("1269", "1"))]
        r = self.run_page("tree.js", ["needed", "isThere", "begins", "isAllocated", "holds", "forBoth", "newKind", "pathTo", "whyNot", "connected", "removeNode", "wayTo", "searchTree", "RADIUS", "radius", "toTree", "nodeAt", "nodeTip"], """
            const node = (u, a) => ({ t: 'normal', n: 'xx', name: 'xx', s: [], values: [], u, a }), K = { 0: { ...node(), t: 'start' }, 1: node(), 2: node(['9']), 3: node(), 4: node(), 5: node(), 6: node(['9']), 7: node(['4', '5']), 8: { ...node(null, 'D'), t: 'asc-start' }, 9: { ...node(null, 'D'), name: 'Path' } };
            const all = Object.keys(K), tree = s => ({ nodes: Object.fromEntries([...s].map(k => [k, 'main'])), attributes: {} }), both = { current: tree(given.current), target: tree(given.target) }, GRID = 400, tip = {}, KIND_NAME = {}, ATTR_NAME = {};
            const L = (x, ...v) => typeof x === 'string' ? x : String.raw({ raw: x }, ...v), esc = x => x, gameWord = x => x, $ = () => ({}), window = {}, treeOf = kind => both[kind], changeTree = (kind, f) => f(both[kind]), size = () => ({ w: 0, h: 0 });
            const TREE = { K, start: '0', ascStart: '8', given: new Set(), mode: given.mode, marked: given.marked, ready: true, search: 'xx', visible: all, view: { cx: 0, cy: 0, z: 1 }, pos: new Map(all.map(k => [k, [k * 1000, 0]])), grid: new Map(), nb: new Map(all.map(k => [k, []])) };
            for (const k of all) TREE.grid.set(Math.floor(k * 1000 / GRID) + ',0', [k]);
            for (const [a, b] of ['01', '12', '25', '13', '34', '45', '26', '47', '89']) { TREE.nb.get(a).push(b); TREE.nb.get(b).push(a); }
            if (given.remove) { removeNode('current', given.remove); return Object.keys(both.current.nodes).join(''); }
            searchTree();
            const hint = nodeTip('2');
            return [all.filter(isThere).join(''), [...TREE.hits].join(''), all.filter(k => nodeAt(k * 1000, 0)).join(''), pathTo('current', '5').join(''), (wayTo('2') || []).join(''), pathTo('current', '2').join(''), /Only appears with Path/.test(hint), /what the way there costs/.test(hint)];""", *cases)
        for case, there, *rest in ((0, "01234589".replace("2", ""), "345", "", "2", True, False), (1, "012345689", "345", "", "2", True, False), (2, "012345689", "345", "", "2", True, False), (3, "012345689", "25", "2", "2", False, True),
                                   (4, "01345789", "", "", "2", True, False), (5, "01234589", "5", "", "", True, False), (6, "01234589", "345", "", "2", True, False)):
            self.assertEqual(r[case], [there, there.replace("0", ""), there.replace("0", ""), *rest], cases[case])
        self.assertEqual(r[7:], ["13457", "123569", "12", "9"], "with a passive go those that need it, unless it was missing in this tree before")

    def test_the_whole_text_in_a_row(self):
        """The rows on the right of the tree only had the first line of the first value."""
        r = self.run_page("tree.js", ["rowValues", "nodeRow"], """
            const esc = x => x, treeNote = () => '', L = (x, ...v) => x, TREE = { K: { 1: { t: 'notable', name: 'N', values: given } } };
            const row = nodeRow('1');
            return [[...row.matchAll(/tree-value"[^>]*>([^<]*)</g)].map(m => m[1]), row.match(/title="([^"]*)"/)?.[1] || ''];""",
                          [], ["one"], ["one", "two\nthree"], ["one", "two\n\nthree\n• four"])
        self.assertEqual(r, [[[], ""], [["one"], ""], [["one", "two", "three"], ""], [["one", "two …"], "one\ntwo\nthree\n• four"]])

    def test_what_comes_with_the_ascendancy(self):
        """“Sanguimancy” of a Blood Mage, here 2, costs nothing. 1 is the start of the ascendancy, 2 and 3 follow it, 4 hangs on 3. Without it in the tree, a way led over it and cost a point."""
        r = self.run_page("tree.js", ["needed", "begins", "isAllocated", "holds", "forBoth", "newKind", "pathTo", "whyNot", "connected", "allocate", "removeNode", "wayTo", "hoverWay", "nodeTip"], """
            const K = Object.fromEntries([...'01234'].map(k => [k, { t: { 0: 'start', 1: 'asc-start' }[k] || 'notable', a: k === '0' ? undefined : 'D', name: k, values: [] }])), trees = { current: { nodes: { ...given.tree }, attributes: {} }, target: { nodes: { 2: 'main', 4: 'main' }, attributes: {} } };
            const TREE = { K, start: '0', ascStart: '1', given: new Set(given.given), kind: 'main', nb: new Map([['0', []], ['1', ['2']], ['2', ['1', '3']], ['3', ['2', '4']], ['4', ['3']]]) }, treeOf = kind => trees[kind], changeTree = (kind, f) => f(trees[kind]);
            const L = (x, ...v) => typeof x === 'string' ? x : String.raw({ raw: x }, ...v), esc = x => x, gameWord = x => x, window = {}, KIND_NAME = {}, ATTR_NAME = {}, draw = () => {}, renderTreePage = () => {};
            hoverWay('2');
            const hover = TREE.hoverWay, tip = nodeTip('2'), way = pathTo('current', '4').join('');
            allocate('current', '4');
            const now = Object.keys(trees.current.nodes).join('');
            removeNode('current', '4');
            return [way, hover, now, Object.keys(trees.current.nodes).join(''), /together with your ascendancy/.test(tip), /not allocated|the way there costs|Target:/.test(tip)];""",
                          {"tree": {}, "given": ["2"]}, {"tree": {"2": "main"}, "given": ["2"]}, {"tree": {}, "given": []})
        self.assertEqual(r, [["34", None, "34", "3", True, False], ["34", None, "234", "23", True, False], ["234", ["2"], "234", "23", False, True]])

    def test_a_point_you_have_taken(self):
        """“✓” at “What next?” took the weapon set of the last editing, and no attribute. 1 is there, 2 to 5 follow it, 6 is of the ascendancy. 3 counts for both sets, so it cannot hang on 2."""
        r = self.run_page("tree.js", ["begins", "holds", "forBoth", "newKind", "pathTo", "whyNot", "needed", "allocate"], """
            const K = Object.fromEntries('0123456'.split('').map(k => [k, { t: k === '0' ? 'start' : 'normal', a: k === '6' ? 'D' : undefined }])), trees = { current: { nodes: { 1: 'main' }, attributes: {} }, target: { nodes: { 1: 'main', 2: 'set1', 3: 'main', 5: 'set2', 6: 'main' }, attributes: { 2: 'int' } } };
            const TREE = { K, start: '0', ascStart: '0', given: new Set(), kind: 'set2', nb: new Map([['0', ['1', '6']], ['1', ['0', '2']], ['2', ['1', '3']], ['3', ['2', '4']], ['4', ['3', '5']], ['5', ['4']], ['6', ['0']]]) }, treeOf = kind => trees[kind], changeTree = (kind, f) => f(trees[kind]), L = x => x, renderTreePage = () => {};
            const taken = code.match(/if \\(take\\) \\{ (.*?;)/)[1], targetNow = eval(code.match(/^const targetNow = (.*);$/m)?.[1]);
            TREE.info = given.info;
            for (const node of given.taken) new Function('allocate', 'treeOf', 'targetNow', 'take', taken)(allocate, treeOf, targetNow, { dataset: { take: node } });
            allocate('target', '4');
            return [Object.values(trees.current.nodes).join(' '), trees.current.attributes, trees.target.nodes[4]];""",
                          {"taken": ["2"]}, {"taken": ["2", "3"]}, {"taken": ["2", "3", "5", "6"], "info": {"kinds": {}}}, {"taken": ["2", "3"], "info": {"kinds": {"2": "main", "3": "set2"}}})
        self.assertEqual(r, [["main set1", {"2": "int"}, "set2"], ["main set1", {"2": "int"}, "set2"], ["main set1 main", {"2": "int"}, "set2"], ["main main set2", {"2": "int"}, "set2"]],
                         "a guide with level ranges can have another weapon set at your level than at the end")

    def test_points_the_game_does_not_allow(self):
        """The editor took a keystone (5) and a jewel socket (6) for one weapon set, and main points behind a point of one set. Path of Building 2 leaves out everything behind it.
        0 - 1 - 2 - 3 - 4, 5 and 6 on 1, 7 on 6, and a long way round from 0 to 3 over 8 and 9."""
        r = self.run_page("tree.js", ["begins", "holds", "forBoth", "newKind", "pathTo", "whyNot", "needed", "connected", "allocate", "removeNode"], """
            const all = [...'0123456789'], K = Object.fromEntries(all.map(k => [k, { t: { 0: 'start', 5: 'keystone', 6: 'jewel' }[k] || 'normal' }])), trees = { current: { nodes: given.tree, attributes: {} } };
            const TREE = { K, start: '0', ascStart: null, given: new Set(), kind: given.kind || 'main', message: '', nb: new Map(all.map(k => [k, []])) }, treeOf = kind => trees[kind], changeTree = (kind, f) => f(trees[kind]), L = x => x, renderTreePage = () => {};
            for (const [a, b] of ['01', '12', '23', '34', '15', '16', '67', '08', '89', '93']) { TREE.nb.get(a).push(b); TREE.nb.get(b).push(a); }
            const why = given.add ? whyNot('current', given.add).slice(0, 9) : '';
            if (given.add) allocate('current', given.add); else removeNode('current', given.remove);
            return [Object.entries(trees.current.nodes).map(([k, v]) => k + v.slice(-1)).join(' '), why, !!TREE.message];""",
                          {"tree": {"1": "main"}, "add": "5", "kind": "set1"}, {"tree": {"1": "main"}, "add": "5"}, {"tree": {"1": "main"}, "add": "6", "kind": "set2"}, {"tree": {"1": "main"}, "add": "7", "kind": "set2"},
                          {"tree": {"1": "main", "2": "set1"}, "add": "3"}, {"tree": {"1": "main", "2": "set1", "3": "set1"}, "add": "4"}, {"tree": {"1": "main", "2": "set1", "3": "set1"}, "add": "4", "kind": "set2"},
                          {"tree": {"1": "main", "2": "set1"}, "add": "4", "kind": "set1"}, {"tree": {"1": "set1"}, "add": "5"},
                          {"tree": {"1": "main", "2": "main", "3": "main", "4": "set1"}, "remove": "2"}, {"tree": {"1": "main", "2": "set1", "3": "main", "8": "main", "9": "main"}, "remove": "9"},
                          {"tree": {"1": "main", "2": "set1", "3": "main", "5": "main"}, "remove": "5"})
        self.assertEqual(r[:4], [["1n", "Keystones", True], ["1n 5n", "", False], ["1n", "Keystones", True], ["1n", "Keystones", True]])
        self.assertEqual(r[4:9], [["1n 21 3n 8n 9n", "", False], ["1n 21 31", "Behind a ", True], ["1n 21 31", "Behind a ", True], ["1n 21 31 41", "", False], ["11", "Behind a ", True]], "over 8 and 9, if there is another way")
        self.assertEqual(r[9:], [["1n", "", False], ["1n 21 8n", "", False], ["1n 21 3n", "", False]], "what was wrong before stays, otherwise a click would take back more than it says")

    def test_more_points_than_possible(self):
        """Two passives of an Oracle bring a passive point each, in the tree that has them. The app warned about the points of the target."""
        r = self.run_page("tree.js", ["pointsUsed", "pointLimit", "pointsFor"], """
            const L = (x, ...v) => typeof x === 'string' ? x : String.raw({ raw: x }, ...v), TREE = { points: { passive: { most: 123 }, ascendancy: { most: 8 } }, K: { 1: {}, 2: { f: 1 }, 3: {} } };
            return [pointLimit(given).replace(/<[^>]+>/g, ''), pointsFor(['1', '2', '3'])];""", *({"main": m, "set1": 2, "set2": 1, "ascendancy": a, "most": most} for m, a, most in ((123, 8, 125), (124, 9, 125), (122, 8, 123))))
        self.assertEqual(r, [["", 2], ["⚠ More than possible: 126 of at most 125 points, 9 of at most 8 ascendancy points", 2], ["⚠ More than possible: 124 of at most 123 points", 2]])

    PARTS = ["ownTree", "treePath", "targetKey", "targetTree", "treeCalled", "treeOf", "setTree", "difference", "put", "isDeleted", "showUndo", "rememberUndo", "rememberImport", "undoLast", "changeTree", "loaded", "loadTree", "clicksOf", "saveSoon", "saveNow", "saveAll",
             "manageTargets", "readScreenshot", "askTreeLog", "pollTree"]

    def after(self, *cases) -> list[list[str]]:
        """Cases (delay, [when, what, detail], …) with a clock and a server of our own. “current”, “3” or “own”: this node is set in this tree or taken back, “5:set2” or “5:dex”: it gets
        this weapon set or attribute. “window”: the same in another window, “log”: a point the server reads in the game log itself, “rebuild”: it takes this tree from the log, “picture”: these nodes are recognised in a picture of the target after a second, “part”: it only shows
        the nodes below 10, “fails”: this many of the next saves do not arrive, “refuses”: the server refuses them, “unanswered”: this many questions of the page do not arrive,
        “slow”: the next answer takes longer, “poll”: the page asks for news, “gone”: another window has deleted your own target, “target”: a node in the chosen target,
        “tab”: the tab is opened again, “choose”: another target, “delete”: your own target. → what the server has in the end: current, target 3, target 4 with the final one if it has nodes, whether the page shows the same, and its message"""
        return self.run_page("tree.js", self.PARTS, """
            const [delay, ...list] = given, events = [], real = setImmediate;
            let now = 0, fails = 0, refuses = 0, unanswered = 0, broken = 0, slow = 0;
            const setTimeout = (f, ms) => events.push({ at: now + ms, f }), clearTimeout = n => { if (n) events[n - 1].f = null; };
            const tree = (...k) => ({ nodes: Object.fromEntries(k.map(x => [x, 'main'])), attributes: {} }), copy = x => JSON.parse(JSON.stringify(x));
            const click = (t, x) => {
              const [k, v] = String(x).split(':');
              if (/^(str|dex|int)$/.test(v)) t.attributes[k] = v; else if (v || !t.nodes[k]) t.nodes[k] = v || 'main'; else { delete t.nodes[k]; delete t.attributes[k]; }
            };
            const server = { current: tree(1), target: tree(), targets: { 3: tree(1, 2), 4: tree(4), own: tree(1) } }, at = (s, k) => k === 'final' ? s.target : s.targets[k];
            const answer = key => copy({ status: server, target_key: at(server, key) ? key : '3', target_active: '3', version: 'v', import: { before: tree(), added: [], removed: [], recognised: 0, source: '' } });
            const api = (path, d) => new Promise((ok, no) => {
              d = d && copy(d); const longer = slow; slow = 0;
              setTimeout(() => {
                const t = d?.kind === 'current' ? server.current : at(server, d?.target), old = copy(d?.rebuild ? server.current : t || {}), kept = k => old.nodes[k] || 'main';
                let a, error = !d && unanswered > 0 && unanswered-- || path === '/api/tree' && d && fails > 0 && fails-- ? new TypeError('x') : d && path === '/api/tree' && (refuses > 0 && refuses-- || !t) ? new Error('x') : null;
                if (path === '/api/tree' && d && !error)  // as in save_tree of server.py
                  for (const part of ['nodes', 'attributes']) for (const k in d.clicks[part]) if (d.clicks[part][k].length) t[part][k] = d.clicks[part][k][0]; else delete t[part][k];
                if (d?.found) t.nodes = Object.fromEntries([...d.found, ...Object.keys(old.nodes).filter(k => d.part && k >= 10)].map(k => [k, kept(k)]));
                if (d?.rebuild) server.current = { nodes: Object.fromEntries(d.rebuild.map(k => [k, kept(k)])), attributes: old.attributes };
                for (const b of [server.current, ...Object.values(server.targets)]) for (const k in b.attributes) if (!b.nodes[k]) delete b.attributes[k];
                if (d?.found || d?.rebuild) { a = answer(d.target); a.import.before = old; }
                if (d?.action === 'delete') { delete server.targets[d.key]; a = answer(); }
                a ||= answer(d ? d.target : path.split('=')[1]);
                setTimeout(() => error ? no(error) : ok(a), delay / 2 + longer);
              }, delay / 2 + (d?.found ? 1000 : 0));
            });
            const TREE = { K: {}, version: 'v', own: '/', ready: true, loading: false, saveTimer: null, unsaved: new Map(), message: '', undo: [], queue: Promise.resolve(), targetChoice: null };
            const L = x => String(x), LS = L, esc = L, draw = () => {}, fitView = () => {}, renderTargetChoice = () => {}, button = { classList: { contains: () => true } }, $ = () => button, document = { hidden: false }, renderTreePage = () => { if (broken > 0 && broken--) throw new Error('x'); };
            if (!process.listenerCount('unhandledRejection')) process.on('unhandledRejection', () => {});
            loaded(answer());
            for (const [at, what, x, y] of list) events.push({ at, f: () => {
              if (what === 'log') server.current.nodes[x] = 'main';
              else if (what === 'window') click(server.targets[x] || server.current, y);
              else if (what === 'fails') fails = x;
              else if (what === 'refuses') refuses = x;
              else if (what === 'slow') slow = x;
              else if (what === 'unanswered') unanswered = x;
              else if (what === 'poll') pollTree();
              else if (what === 'undo') undoLast();
              else if (what === 'gone') delete server.targets.own;
              else if (what === 'rebuild') askTreeLog({ rebuild: x });
              else if (what === 'broken') broken = x;
              else if (what === 'tab') loadTree();
              else if (what === 'choose') { TREE.targetChoice = x; api(treePath()).then(loaded); }
              else if (what === 'picture' || what === 'part') readScreenshot('target', { found: x, part: what === 'part' }, null);
              else if (what === 'delete') manageTargets({ action: 'delete', key: 'own' });
              else {
                const chosen = TREE.targetChoice; if (what !== 'current' && what !== 'target') TREE.targetChoice = what;
                changeTree(what === 'current' ? what : 'target', b => click(b, x));
                TREE.targetChoice = chosen;
              }
            } });
            const show = t => Object.keys(t.nodes).map(k => [k, ...(t.nodes[k] === 'main' ? [] : [t.nodes[k]]), ...(t.attributes[k] ? [t.attributes[k]] : [])].join(':')).join('+'), all = s => [show(s.current), show(s.targets[3]), show(s.targets[4]) + (show(s.target) && ` final ${show(s.target)}`)];
            return new Promise(done => (function next() {
              const e = events.filter(x => x.f).sort((a, b) => a.at - b.at)[0];
              if (!e) return done([...all(server), String(all(TREE.status)) !== String(all(server)) ? `the page: ${all(TREE.status)}` : TREE.unsaved.size ? 'something is not saved' :
                TREE.info.target_key !== (TREE.targetChoice || '3') ? 'another target' : button.hidden !== !TREE.undo.length ? 'a wrong “Undo” button' : 'the same', TREE.message]);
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

    def test_weapon_sets_and_attributes(self):
        """Yours are saved, those from another window stay, also of a point that both have. Only if both change the same, the later one counts."""
        self.same(*((expected, delay, *events) for delay in (20, 400) for expected, *events in (
            (["1:set2:dex", "1+2", "4"], [0, "current", "1:set2"], [100, "current", "1:dex"]),
            (["1:dex+5:set1:int", "1+2", "4"], [0, "current", "1:dex"], [100, "current", "5:set1"], [200, "current", "5:int"]),
            (["1:set2:dex+5", "1+2:int+7", "4"], [0, "window", "current", "1:set2"], [100, "window", "current", "1:dex"], [200, "window", "3", "2:int"], [300, "current", 5], [400, "3", 7]),
            (["1:set1:int", "1+2", "4"], [0, "window", "current", "1:set2"], [100, "window", "current", "1:dex"], [200, "current", "1:set1"], [300, "current", "1:int"]),
            (["1:int", "1+2", "4"], [0, "current", "1:dex"], [2000, "window", "current", "1:int"], [3000, "poll", None]),
            (["1", "1+2", "4"], [0, "window", "current", "1:dex"], [100, "poll", None], [1000, "current", 1], [1100, "current", 1]),
            (["1:dex", "1+2:set1", "4"], [0, "current", "1:dex"], [2000, "3", "2:set1"], [4000, "current", "1:int"], [6000, "3", "2:set2"], [8000, "undo", None], [10000, "undo", None]))))

    def test_an_answer_that_is_older_than_the_last_click(self):
        """The tab is opened again, the overlay is shown or another target is chosen before a click is saved."""
        self.same(*((["1+5+6", "1+2+7+8", "4"], delay, [0, "current", 5], [80, "3", 7], [when, *what], [when + 1, "current", 6], [when + 90, "3", 8])
                    for delay in (4, 20, 400, 2000) for when in (100, 705, 750, 1600, 1900) for what in (["tab", None], ["choose", "4"])))

    def test_saving_fails(self):
        """The app cannot be reached for a moment: the clicks stay on the page, and it tries again. The same after an error of the page itself."""
        self.same((["1+5+6+8", "1+2", "4"], 20, [0, "fails", 1], [0, "current", 5], [100, "current", 6], [900, "current", 8]),
                  (["1+5", "1+2+7", "4"], 20, [0, "fails", 1], [0, "current", 5], [100, "3", 7], [3000, "poll", None]),
                  (["1+5", "1+2", "4"], 20, [0, "fails", 2], [0, "current", 5], [3000, "poll", None], [6000, "poll", None], [9000, "poll", None]),
                  (["1+5+6", "1+2", "4"], 20, [0, "current", 5], [100, "broken", 1], [900, "current", 6]))

    def test_the_message(self):
        """It stays as long as something is not saved, and only then."""
        for case, expected in (((20, [0, "refuses", 3], [0, "current", 5], [3000, "poll", None]), ["1", "1+2", "4", "the page: 1+5,1+2,4", "Saving failed: x"]),
                               ((20, [0, "refuses", 2], [0, "current", 5], [3000, "poll", None], [6000, "poll", None]), ["1+5", "1+2", "4", "the same", ""]),
                               ((20, [0, "fails", 1], [0, "current", 5], [1, "3", 7], [3000, "poll", None]), ["1+5", "1+2+7", "4", "the same", ""]),
                               ((20, [0, "fails", 1], [0, "current", 5], [1, "3", 7]), ["1", "1+2+7", "4", "the page: 1+5,1+2+7,4", "Saving failed: x"])):
            with self.subTest(case=case):
                self.assertEqual(self.after(case), [expected])

    def test_clicks_while_a_picture_is_read(self):
        """It takes seconds and replaces the target. A late click in it can stay or not, those in the other trees always count."""
        cases = [(delay, [0, "picture", [1, 8, 9]], [when, "3", 7], [when + 1, "current", 5], [when + 2, "4", 6]) for delay in (20, 200) for when in (100, 250, 330, 500, 990, 1030)]
        for case, now in zip(cases, self.after(*cases)):
            with self.subTest(case=case):
                self.assertIn(now[:4], (["1+5", "1+8+9", "4+6", "the same"], ["1+5", "1+7+8+9", "4+6", "the same"]))

    def test_clicks_outside_of_a_picture(self):
        """It only replaces the part it shows. What you click elsewhere in the meantime stays, also a whole series in which nothing is saved yet."""
        self.same(*((["1", "1+8+20+21+22+23+24+25+26+27+28", "4"], delay, [0, "part", [1, 8]], *([50 + 150 * i, "3", 20 + i] for i in range(9))) for delay in (4, 20, 200, 400)),
                  *((["1", "1+8+20", "4"], delay, [0, "part", [1, 8]], [when, "3", 20]) for delay in (20, 200) for when in (100, 290, 310, 900, 990, 1015, 1100, 1190)))

    def test_an_answer_that_comes_late(self):
        """What came in after it was written stays: a picture after the answer to a click, a click after the answer to a question."""
        self.same((["1", "1+8+9", "4"], 20, [0, "picture", [1, 8, 9]], [200, "3", 7], [850, "slow", 500]),
                  (["1", "1+2", "4"], 20, [0, "picture", [1, 8, 9]], [200, "3", 7], [850, "slow", 900], [1100, "undo", None], [1150, "undo", None]),
                  (["1+5", "1+2", "4"], 20, [0, "slow", 900], [1, "poll", None], [2, "current", 5]))

    def test_a_picture_after_a_click(self):
        """You read it after the click, so it is newer, also if the click could not be saved at first."""
        self.same(*((["1", "1+8+9", "4"], delay, [0, "fails", 1], [0, "3", 7], [when, "picture", [1, 8, 9]], [9000, "poll", None]) for delay in (20, 400) for when in (800, 1500)))

    def test_undo_a_picture(self):
        """It gives back what was there, and a click that was still waiting or on its way when the picture came stays. The next “Undo” is about that one."""
        self.same((["1", "1+2", "4"], 20, [0, "picture", [1, 8, 9]], [2000, "undo", None]),
                  (["1", "1+2+7", "4"], 20, [0, "picture", [1, 8, 9]], [990, "3", 7], [1100, "undo", None]),
                  (["1", "1+2+7", "4"], 20, [0, "picture", [1, 8, 9]], [990, "3", 7], [2500, "undo", None]),
                  (["1", "1+2", "4"], 20, [0, "picture", [1, 8, 9]], [990, "3", 7], [1100, "undo", None], [1200, "undo", None]),
                  (["1", "1+2+7", "4"], 200, [0, "picture", [1, 8, 9]], [450, "3", 7], [1250, "undo", None]),
                  (["1", "1+2+20", "4"], 20, [0, "3", 20], [900, "part", [1, 8]], [3000, "undo", None]),
                  (["1", "1", "4"], 20, [0, "picture", [1, 8, 9]], [990, "3", 2], [1100, "undo", None]),
                  (["1", "1:set2+2:set1:dex+7", "4"], 20, [0, "picture", [1, 8, 9]], [100, "3", "1:set2"], [200, "window", "3", "2:set1"], [300, "window", "3", "2:dex"], [400, "window", "3", 7], [2000, "undo", None]),
                  (["1", "1+2", "4+6"], 20, [0, "picture", [1, 8, 9]], [100, "choose", "4"], [500, "4", 6], [2000, "undo", None], [2001, "undo", None], [2002, "4", 6]),
                  (["1", "1+2", "4 final 5"], 20, [0, "choose", "final"], [100, "target", 5], [2000, "picture", [1, 8, 9]], [4000, "undo", None]))

    def test_undo_takes_back_your_click_only(self):
        """Not what came in after it: a point of the game log, whether the page knows it already or not."""
        self.same((["1+9", "1+2", "4"], 20, [0, "current", 5], [1500, "log", 9], [3000, "poll", None], [3500, "undo", None]),
                  (["1+9", "1+2", "4"], 20, [0, "current", 5], [1500, "log", 9], [3500, "undo", None]),
                  (["1+5+9", "1+2", "4"], 20, [0, "current", 5], [900, "current", 6], [1800, "log", 9], [3000, "poll", None], [3500, "undo", None]),
                  (["9", "1+2", "4"], 20, [0, "current", 5], [900, "log", 9], [1800, "poll", None], [1900, "current", 1], [2700, "undo", None], [2800, "undo", None], [2900, "current", 1]),
                  (["1+5", "1+2", "4"], 20, [0, "current", 5], [900, "rebuild", [1, 2, 3]], [2000, "undo", None]),
                  (["1+2+3+6", "1+2", "4"], 200, [0, "rebuild", [1, 2, 3]], [100, "current", 6]),
                  (["1:dex+7:set1", "1+2", "4"], 20, [0, "window", "current", "7:set1"], [100, "window", "current", "1:dex"], [200, "rebuild", [1, 2, 3]], [2000, "undo", None]))

    def test_a_target_another_window_has_deleted(self):
        """The page goes back to the target of your act, as after deleting it here."""
        self.same((["1", "1+2+8", "4"], 20, [0, "choose", "own"], [1000, "gone", None], [3000, "poll", None], [3500, "target", 8]),
                  (["1", "1+2+8", "4"], 20, [0, "choose", "own"], [1000, "gone", None], [1100, "target", 7], [3000, "target", 8], [6000, "poll", None]))
        now = self.after((20, [0, "current", 5], [900, "own", 7], [2000, "gone", None], [3000, "poll", None], [3500, "undo", None]))
        self.assertEqual(now, [["1", "1+2", "4", "the same", ""]], "“Undo” takes back the click before that one")

    def test_the_log_after_a_question_without_an_answer(self):
        """The points of the log arrive although the page could not ask for the chosen target in between."""
        self.same((["1+2+3", "1+2", "4"], 20, [0, "choose", "4"], [100, "current", 5], [105, "unanswered", 1], [110, "rebuild", [1, 2, 3]], [3000, "poll", None]))

    def test_a_deleted_target(self):
        """There is nothing left to undo in it, and what you have clicked there does not end up in the target of your act."""
        now = self.after((20, [0, "own", 7], [900, "own", 8], [2000, "delete", None], [2005, "own", 9], [2100, "undo", None], [2200, "undo", None]))
        self.assertEqual(now, [["1", "1+2", "4", "the same", ""]])


class Names(Page):
    def test_a_button_with_only_a_sign_says_what_it_does(self):
        """A screen reader reads what stands on a button: “times” for “×”. The title is only an explanation behind it."""
        code, attributes = r"\$\{(?:[^{}]|\{[^{}]*\})*\}", r'(?:"(?:\$\{(?:[^{}]|\{[^{}]*\})*\}|[^"])*"|[^">])*'
        silent = [f"{f.name}: {b[0]}" for f in sorted(STATIC.glob("*.js")) + sorted(STATIC.glob("*.html")) for b in re.finditer(rf"<button\b({attributes})>([^<]*)</button>", f.read_text(encoding="utf-8"))
                  if b[2] and not re.search(r"\w", re.sub(code, "x", b[2])) and "aria-label=" not in b[1]]
        self.assertEqual(silent, [])

    def test_every_window_has_a_name(self):
        """While an update runs and until the tour can begin, a screen reader only said “dialog”."""
        windows = [(f.name, name, code) for f in sorted(STATIC.glob("*.js")) for name, code in re.findall(r"const (\w+) = document\.createElement\('dialog'\);(.*?)^\}", f.read_text(encoding="utf-8"), re.S | re.M)]
        self.assertEqual(len(windows), 4)
        self.assertEqual([w[:2] for w in windows if f"{w[1]}.setAttribute('aria-label'" not in w[2] and f"dialog: {w[1]}," not in w[2]], [])
        self.assertIn("INTRO.dialog.setAttribute('aria-labelledby', 'intro-title')", (STATIC / "intro.js").read_text(encoding="utf-8"))  # its name changes with every step

    def test_every_switch_can_be_reached_without_a_mouse(self):
        """The box behind a switch was hidden with display: none. Then Tab goes past it, and a screen reader does not know that it is there: no mode and no setting could be changed."""
        rules = [(f.name, selector.strip()) for f in sorted(STATIC.glob("*.css")) for selector, what in re.findall(r"([^{}]*)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", f.read_text(encoding="utf-8"), flags=re.S)) if re.search(r"display:\s*none", what)]
        self.assertGreater(len(rules), 30)
        self.assertEqual([x for x in rules if re.search(r"\binput(\[[^]]*\])?\s*(,|$)", x[1])], [])
        modes = re.findall(r'<label class="switch mode".*?<input ([^>]*)>', (STATIC / "index.html").read_text(encoding="utf-8"), re.S)
        self.assertEqual([re.search(r'aria-label="(\w+ mode)"', x) and True for x in modes], [True] * 5)  # their names are not shown in a narrow window

    def test_a_tick_box_shows_where_the_keyboard_is(self):
        """Text fields lose the outline of the browser, their border is coloured instead. A tick box has no such border: in the modern design only a very faint glow was left."""
        css = (STATIC / "modern.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"input:focus, [^{]*\{\s*outline: none;", "otherwise this is not needed any more")
        marked = [s.strip() for selectors in re.findall(r"([^{}]*)\{ outline: 2px solid ", css) for s in selectors.split(",")]
        for kind in ("checkbox", "radio", "range"):
            self.assertIn(f'html[data-theme="modern"] input[type={kind}]:focus-visible', marked)

    def test_windows_and_their_field(self):
        """The field had no name at all, and the window was only called “dialog”."""
        shown = self.run_page("dialog.js", ["openDialog"], r"""
            const runDialog = eval(code.match(/^const runDialog = ([^]*?\n}\));/m)[1]);
            const element = (name = '') => { const e = { name, dataset: {}, attributes: {}, setAttribute: (n, v) => { e.attributes[n] = v; }, addEventListener: (what, f) => { e[what] = f; }, textContent: '', select() {}, focus() {}, showModal: () => e.close(), remove() {} }; return e; };
            const p = element(), yes = element(), input = element(), d = element();
            d.querySelector = s => ({ p, 'h3, h4, p': p, '[value="yes"]': yes, input }[s] || (s.startsWith('input') ? input : null));
            globalThis.document = { createElement: () => d, body: { append() {} } };
            return openDialog({ text: given, yes: 'OK', value: '' }).then(() => [d.attributes, input.attributes]);""", "What is it called?")
        self.assertEqual(shown, [[{"aria-label": "What is it called?"}] * 2])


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

    TRACKER = """
        const SCREENS = [{ x: 0, y: 0, width: 1920, height: 1080 }, { x: 1920, y: 0, width: 2560, height: 1440 }].slice(0, given.screens), at = (a, x, y) => x >= a.x && x < a.x + a.width && y >= a.y && y < a.y + a.height;
        const display = a => ({ bounds: a, workArea: { ...a, y: a.y + (given.taskbar === 'top' ? 40 : 0), height: a.height - 40 } });
        const screen = { getPrimaryDisplay: () => display(SCREENS[0]), getAllDisplays: () => SCREENS.map(display), getDisplayMatching: r => display(SCREENS.find(a => at(a, r.x + r.width / 2, r.y + r.height / 2)) || SCREENS[0]) };
        const settings = { tracker_pos: given.pos }, path = { join: String }, __dirname = '', L = x => x, baseUrl = () => ''; let trackerWin, trackerHeight = 160, made;
        class BrowserWindow { constructor(o) { made = [o.x, o.y]; this.webContents = { setWindowOpenHandler() {}, on() {} }; } setAlwaysOnTop() {} on() {} loadURL() { return Promise.resolve(); } }
        createTracker([0, 0, 1920, 1080]);
        return made;"""

    def tracker(self, *cases) -> list:
        """Where it appears, for each (number of screens, remembered place, where the taskbar is)"""
        return self.run_page("../overlay/main.js", ["TRACKER_WIDTH", "canBeReached", "trackerDefault", "createTracker"], self.TRACKER, *({"screens": n, "pos": pos and {"x": pos[0], "y": pos[1]}, "taskbar": bar} for n, pos, bar in cases))

    def test_the_quest_tracker_on_a_screen_that_is_gone(self):
        """It was put back to where it had been, also if nobody could see it there. It was switched on, and still it was not there."""
        usual = [1550, 229]
        self.assertEqual(self.tracker(*((n, pos, "bottom") for n, pos in ((1, None), (1, (300, 400)), (2, (2500, 200)), (1, (2500, 200)), (1, (300, 1100))))), [usual, [300, 400], [2500, 200], usual, usual])

    def test_a_hotkey_that_you_need_in_the_game(self):
        """A letter or a digit alone would open the overlay in the middle of a message. The digits of the number pad are typed as well.
        Space, Enter, Tab and the others alone were taken too, but then the game does not get them any more."""
        shown = self.run_page("../overlay/main.js", ["neededByGame"], r"""
            const ipcMain = { handle: (name, f) => { hotkey = f; } }, L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), settings = {}, writeSettings = () => {}, trayMenu = () => {}, releaseHotkey = () => {}, toggleWindow = () => {};
            const usedByGame = () => '', publicSettings = () => settings, globalShortcut = { register: () => true, unregister() {} }; let hotkey;
            eval(code.match(/^ipcMain\.handle\('ov:hotkey', [^]*?\n\}\);/m)[0]);
            const r = hotkey(null, given); return r.ok || r.error.split('.')[0];""", "F2", "A", "5", "Num5", "Control+Num5", "Control+5", "Alt+A",
                              "Space", "Enter", "Tab", "Backspace", "Delete", "Left", "Down", "Escape", "Control+Space", "Shift+Tab", "Insert", "F12")
        no = "You need this key in the game"
        self.assertEqual(shown, [True, no, no, no, True, True, True, *[no] * 8, True, True, True, True])

    def test_the_window_over_the_taskbar(self):
        """With the taskbar at the top of the screen the window went back to the middle if you had moved it up there, and it never stayed on the second screen."""
        places = {"over the top": (300, 0), "a little above": (300, -8), "over the left": (0, 300), "over the right": (1100, 200), "far down": (300, 1000), "second screen": (2200, 100), "between both": (1500, 100)}
        gone = {"below": (300, 1070), "above": (300, -60), "left of it": (-1000, 200), "right of it": (4450, 200)}
        shown = self.run_page("../overlay/main.js", ["targetArea", "gameDisplay", "canBeReached"], """
            const SCREENS = [{ x: 0, y: 0, width: 1920, height: 1080 }, { x: 1920, y: 0, width: 2560, height: 1440 }].slice(0, given.screens), BAR = { top: [0, 48, 0, 48], bottom: [0, 0, 0, 48], left: [62, 0, 62, 0], right: [0, 0, 62, 0] }[given.bar];
            const display = a => ({ bounds: a, workArea: { x: a.x + BAR[0], y: a.y + BAR[1], width: a.width - BAR[2], height: a.height - BAR[3] } });
            const screen = { getAllDisplays: () => SCREENS.map(display), getDisplayMatching: () => display(SCREENS[0]), getDisplayNearestPoint: () => display(SCREENS[0]), getCursorScreenPoint: () => ({ x: 5, y: 5 }) };
            const settings = { window: { x: given.at[0], y: given.at[1], width: 1000, height: 800 } }, gameRect = given.game ? [0, 0, 1920, 1080] : null, r = targetArea();
            return r === settings.window || [r.x > 0 && r.x + r.width < 1920, r.y > 0 && r.y + r.height < 1080];""",
                              *({"screens": 2, "bar": bar, "at": at, "game": game} for bar in ("top", "bottom", "left", "right") for game in (True, False) for at in (*places.values(), *gone.values())),
                              *({"screens": 1, "bar": "top", "at": at, "game": True} for at in (places["over the top"], places["second screen"], places["between both"])))
        self.assertEqual(shown[:-3], ([True] * len(places) + [[True, True]] * len(gone)) * 8)
        self.assertEqual(shown[-3:], [True, [True, True], True], "the second screen is gone")

    def test_the_quest_tracker_on_top_of_the_taskbar(self):
        """It lies above the taskbar, so you can put it there. With the taskbar at the top of the screen it jumped away at every start."""
        places = [(1500, 0), (1500, 12), (300, 1035)]
        self.assertEqual(self.tracker(*((1, pos, bar) for bar in ("top", "bottom") for pos in places)), [list(pos) for pos in places] * 2)


class OverlayPanel(Page):
    """The settings of the overlay (overlay.js) with a stand-in for its program and for the page."""
    WORLD = r"""
        const hears = on => ({ addEventListener: (what, f) => { (on[what] ??= new Set()).add(f); }, removeEventListener: (what, f) => { on[what]?.delete(f); } });
        const box = () => { const on = {}, classes = new Set(); return { on, classes, innerHTML: '', textContent: '', setAttribute() {}, ...hears(on),
          classList: { toggle: (c, yes) => (yes ? classes.add(c) : classes.delete(c)), add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c) } }; };
        const boxes = {}, $ = s => boxes[s] ??= box(), $$ = () => [], page = {}, { addEventListener, removeEventListener } = hears(page), click = s => $(s).on.click?.forEach(f => f());
        const L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), esc = String, poll = () => {}, showTab = t => t === 'settings' && window.readOverlay?.(), wait = () => new Promise(done => setTimeout(done, 5));
        const api = async (path, d) => (path === '/api/game-keys' ? { windows: [{ id: 'inventory', keys: ['I'] }], close: ['Space'] } : { on: windows = d ? d.on : windows });
        const { keyShown } = require(KEYS);
        let windows = false; const program = { hotkey: 'F2', opacity: 1, pinned: false, tracker: true, room: false, room_windows: ['inventory'], gameSeen: false }, asked = [];
        let opened;
        const overlay = { settings: async () => ({ ...program }), onShow: f => { opened = f; }, hide: () => asked.push('hide'), setHotkey: async k => { asked.push(k); program.hotkey = k; return { ok: true, settings: { ...program } }; } };
        globalThis.window = { overlay }; globalThis.document = { documentElement: { classList: { contains: () => true }, style: { setProperty() {} } } };
        eval(code);""".replace("KEYS", json.dumps(str(STATIC / "keys.js")))

    def test_it_shows_what_is_on(self):
        """Pinned, the quest tracker and the start with Windows can also be changed in the menu next to the clock, and the game is only seen later. The panel went on showing how it
        was when the app started: “The game has not been in the foreground yet” in the middle of the game, and one click on the pin did nothing."""
        shown = self.run_page("overlay.js", [], self.WORLD + r"""
            return wait().then(async () => {
              Object.assign(program, { pinned: true, tracker: false, room: true, gameSeen: true }); windows = true;
              if (given === 'link') showTab('settings'); else if (given) click(given); else opened();
              await wait();
              return [$('#ov-pin').classes.has('on'), $('#ov-tracker').checked, $('#ov-status').innerHTML.includes('Game detected'), $('#ov-room-more').innerHTML.includes('data-room="inventory"'), $('#ov-autostart').checked];
            });""", "", "#ov-settings", "link")
        self.assertEqual(shown, [[True, False, True, True, True]] * 3)

    def test_every_way_into_the_settings_reads_them(self):
        """Only the tab and the button of the overlay did. After a change in the menu next to the clock, a link such as the line with the AI in the Advisor showed the old state."""
        shown = self.run_page("app.js", ["showTab"], """
            const asked = [], TABS = ['character', 'settings'], $$ = () => [], tip = { style: {} }, history = { replaceState() {} };
            globalThis.window = { loadSettings: () => asked.push('page'), readOverlay: () => asked.push('overlay') };
            showTab(given); return asked;""", "settings", "character")
        self.assertEqual(shown, [["page", "overlay"], []])

    def test_a_hotkey_from_an_earlier_version(self):
        """Whoever has Space keeps it, is told once, and below the key it always stands."""
        shown = self.run_page("overlay.js", [], self.WORLD.replace("eval(code);", """const told = [], kept = {}, localStorage = { getItem: k => kept[k] ?? null, setItem: (k, x) => { kept[k] = x; } }, showMessage = t => told.push(t.split(',')[0]);
            globalThis.document.querySelector = () => null; Object.assign(program, given); eval(code);""") + r"""
            return wait().then(async () => {
              opened(); await wait(); opened(); await wait();
              return [told, $('#ov-status').innerHTML.includes('You need this key in the game'), program.hotkey];
            });""", {"hotkey": "Space", "hotkey_needed": True}, {"hotkey": "F2", "hotkey_needed": False})
        self.assertEqual(shown, [[["The overlay opens with Space"], True, "Space"], [[], False, "F2"]])

    def test_keys_as_they_are_printed_on_the_keyboard(self):
        """“Space”, “Up” and “PageDown” stood there in every language, in the menu next to the clock also “Control”. What is stored stays as it is."""
        keys = ["Control+Alt+Shift+F5", "Space", "Up", "Control+PageDown", "Ctrl+Page Up", "Backspace", "Delete", "Insert", "Home", "Num5", "Num 5", "NumDec", "Mouse 3", "Esc", "Control+Plus", "Ö", "#174", "VolumeUp"]
        shown = self.run_page("keys.js", [], r"""
            const Language = require(given.language), { keyShown } = require(file), own = JSON.parse(require('fs').readFileSync(given.own, 'utf8'));
            Language.activate(given.code, given.code === 'en' ? null : own, own); return given.keys.map(k => keyShown(k));""",
                               *({"language": str(STATIC / "language.js"), "own": str(STATIC / f"languages/{'de' if code == 'en' else code}.json"), "code": code, "keys": keys} for code in ("en", "de", "fr", "ja")))
        self.assertEqual(shown[0], ["Ctrl+Alt+Shift+F5", "Space", "↑", "Ctrl+Page Down", "Ctrl+Page Up", "Backspace", "Del", "Ins", "Home", "Num 5", "Num 5", "Num .", "Mouse 3", "Esc", "Ctrl++", "Ö", "#174", "VolumeUp"])
        self.assertEqual(shown[1], ["Strg+Alt+Umschalt+F5", "Leertaste", "↑", "Strg+Bild ↓", "Strg+Bild ↑", "Rücktaste", "Entf", "Einfg", "Pos1", "Num 5", "Num 5", "Num ,", "Maustaste 3", "Esc", "Strg++", "Ö", "#174", "VolumeUp"])
        self.assertEqual(shown[2][:9], ["Ctrl+Alt+Maj+F5", "Espace", "↑", "Ctrl+Pg suiv", "Ctrl+Pg préc", "Retour arrière", "Suppr", "Inser", "Début"])
        self.assertEqual(shown[3][1], "スペース")
        main = (STATIC.parent / "overlay" / "main.js").read_text(encoding="utf-8")
        self.assertNotRegex(main, r"L`[^`]*\$\{settings\.hotkey\}")

    def test_the_start_with_windows_in_the_menu(self):
        """The menu next to the clock showed how it was when the overlay started, also after a click on the switch in the panel."""
        shown = self.run_page("overlay.js", [], self.WORLD + r"""
            const main = require('fs').readFileSync(given, 'utf8'), ipcMain = { handle: (name, f) => { program.read = f; } }, publicSettings = () => ({ ...program }), trayMenu = () => {}, baseUrl = () => '', fetch = async path => ({ json: () => api(path) });
            let autostartOn = false; eval(main.match(/^async function readAutostart[^]*?\n\}/m)[0].replace('async function readAutostart', 'globalThis.readAutostart = async function') + ';' + main.match(/^ipcMain\.handle\('ov:settings', .*/m)[0]);
            overlay.settings = async () => program.read();
            return wait().then(async () => {
              const box = { checked: true }, out = [autostartOn]; $('#ov-autostart').on.change.forEach(f => f({ target: box })); await wait(); out.push(autostartOn);
              windows = false; opened(); await wait(); return [...out, autostartOn];
            });""", str(STATIC.parent / "overlay" / "main.js"))
        self.assertEqual(shown, [[False, True, False]])

    def test_the_key_that_was_pressed(self):
        """The place of a key was taken for its name: on a German keyboard Ctrl+Z became Ctrl+Y, and Ctrl and the 1 of the number pad the 1 above the letters. The arrows opened
        the overlay, but did not close it. Electron takes “#” for Shift+3 and “<” for Shift+comma, so on a keyboard that has a key for them another key was the hotkey."""
        keys = {"F4": ("F4", "F4", 115), "Z on a German keyboard": ("z", "KeyY", 90), "A on a French one": ("a", "KeyQ", 65), "Ф on a Russian one": ("ф", "KeyA", 65), "5": ("5", "Digit5", 53), "1 of the number pad": ("1", "Numpad1", 97),
                "+ of the number pad": ("+", "NumpadAdd", 107), "↑": ("ArrowUp", "ArrowUp", 38), "Space": (" ", "Space", 32), "` on an American one": ("`", "Backquote", 192), "- on a German one": ("-", "Slash", 189),
                "# on a German one": ("#", "Backslash", 191), "< on a German one": ("<", "IntlBackslash", 226), "+ on a German one": ("+", "BracketRight", 187), "ü": ("ü", "BracketLeft", 186)}
        shown = self.run_page("overlay.js", [], self.WORLD + r"""
            const [key, place, keyCode] = given, e = { key, code: place, keyCode, ctrlKey: true, altKey: false, shiftKey: false, preventDefault() {}, stopPropagation() {} }, press = () => [...page.keydown].forEach(f => f(e));
            return wait().then(async () => { click('#ov-hotkey'); press(); await wait(); press(); return asked; });""", *keys.values())
        want = {"F4": "F4", "Z on a German keyboard": "Z", "A on a French one": "A", "Ф on a Russian one": "A", "5": "5", "1 of the number pad": "Num1", "+ of the number pad": "NumAdd", "↑": "Up", "Space": "Space", "` on an American one": "`", "- on a German one": "-"}
        self.assertEqual({k: x[0] for k, x in zip(keys, shown)}, {k: "Control+" + want.get(k, "") for k in keys})  # nothing behind Ctrl+: the program refuses it
        self.assertEqual({k: x[1:] for k, x in zip(keys, shown) if k in want}, {k: ["hide"] for k in want})  # and the same key closes the overlay

    def test_it_does_not_wait_for_a_key_for_ever(self):
        """Clicked and then changed your mind: it took the first key you pressed anywhere else, for example Ctrl+V in a question. Clicked twice, it asked twice."""
        shown = self.run_page("overlay.js", [], self.WORLD + r"""
            const press = (key, keyCode, more) => { let taken = false; [...page.keydown].forEach(f => f({ key, code: '', keyCode, ctrlKey: false, altKey: false, shiftKey: false, preventDefault() { taken = true; }, stopPropagation() {}, ...more })); return taken; };
            const button = $('#ov-hotkey'), DO = {
              twice: () => { click('#ov-hotkey'); press('F4', 115); },
              held: () => press('Enter', 13, { repeat: true }),  // the key that clicked the button is still down
              elsewhere: () => { button.on.blur?.forEach(f => f()); return press('v', 86, { ctrlKey: true }); },
            };
            return wait().then(async () => { click('#ov-hotkey'); const taken = DO[given](); await wait(); return [asked, taken ?? null, button.textContent]; });""", "twice", "held", "elsewhere")
        self.assertEqual(shown, [[["F4"], None, "F4"], [[], True, "Press a key …"], [[], False, "F2"]])


class Card(Page):
    def test_it_appears_for_every_item(self):
        """Its window is hidden until the page has said how high it is. A hidden window draws no frames, so only the first item after the start got a card."""
        shown = self.run_page("card.html", ["load"], """
            const window = { LANGUAGE: { key: 'en' } }, setDesign = () => {}, L = x => x, LS = L, esc = L, sessionStorage = {}, out = [], $card = { getBoundingClientRect: () => ({ height: 99.5 }) };
            const requestAnimationFrame = () => {}, bridge = { ready: (...x) => out.push(x) };
            let names, asked;
            const fetch = async u => { asked = u; return { json: async () => ({ id: 7, name: 'Storm Loop', base: '', rarity: 'Rare', variants: [], notes: [] }) }; };
            return load(given).then(() => [asked, ...out]);""", False, True)
        self.assertEqual(shown, [["/api/card", [7, 112]], ["/api/card?example=1", [7, 112]]])

    def test_whole_names_stay_whole(self):
        """The invented parts of “Caster's Bone Wand of Havoc” are only known in the language it was copied in, so its base stays as well."""
        names = {"Bone Wand": "Knochenzauberstab", "Caster's Bone Wand of Havoc": "Caster's Bone Wand of Havoc", "Ring (Tier 1)": "Ring (Stufe 1)"}
        shown = self.run_page("card.html", ["inGame"], f"const names = given[0] ? {json.dumps(names)} : {{}}; return inGame(given[1]);",
                              [True, "Caster's Bone Wand of Havoc statt Bone Wand, Ring (Tier 1)"], [True, None], [False, "Bone Wand"])
        self.assertEqual(shown, ["Caster's Bone Wand of Havoc statt Knochenzauberstab, Ring (Stufe 1)", "", "Bone Wand"])

    def test_a_long_reason_without_blanks(self):
        """There are none between the words of Japanese, Chinese and Thai. The reason ended at the only blank, behind its short first line, or was not shortened at all."""
        for page, function, most in (("card.html", "reason", 260), ("app.js", "shortReason", 280)):
            with self.subTest(page):
                a, b, words, short = self.run_page(page, [function], f"const inGame = x => x; return {function}(given);", "今は強い\n" + "雷耐性が足りない。" * 50, "雷耐性が足りない。" * 50, "ten letters " * 50, "雷耐性が足りない。")
                for x in (a, b, words):
                    self.assertTrue(most - 50 < len(x) <= most and x.endswith(" …"), (len(x), x[-12:]))
                self.assertEqual((words.split()[-2] in ("ten", "letters"), short), (True, "雷耐性が足りない。"))
                texts = [f"{'ก' * i}{'ที่นี่ดีที่สุด' * 40}" for i in range(9)] + [f"{'x' * i}{'🔥' * 200}" for i in range(2)]
                for text, x in zip(texts, self.run_page(page, [function], f"const inGame = x => x; return {function}(given);", *texts)):
                    behind = text.removeprefix(x.removesuffix(" …"))
                    self.assertTrue(len(behind) < len(text) and unicodedata.category(behind[0])[0] != "M", (x[-9:], behind[:3]))

    def test_only_whole_words_are_names(self):
        """“Spark” in “Sparks” became “Funkes”. The AI also writes ’ in a name."""
        names = json.dumps({"Spark": "Funke", "Caster's Focus": "Fokus des Zauberers"})
        texts = ["Spark: more Sparks for the Caster’s Focus", "Caster's Focus, l’Spark, d'Spark, Spark-Wurf, Sparkを, Mega-Spark"]
        for page, function, scenario in (("card.html", "inGame", f"const names = {names}; return inGame(given);"), ("app.js", "namesOfGame", f"let NAMES_RX = null; const NAMES = {names}; return namesOfGame(given);")):
            self.assertEqual(self.run_page(page, [function], scenario, *texts), ["Funke: more Sparks for the Fokus des Zauberers", "Fokus des Zauberers, l’Funke, d'Funke, Funke-Wurf, Funkeを, Mega-Spark"])


class Pictures(Page):
    """Only two images at a time wait for a website, otherwise they would take every connection the browser opens to the app."""
    def test_it_asks_again(self):
        r = self.run_page("app.js", ["askAgain", "imageThere"], r"""
            const later = [], setTimeout = (f, ms) => later.push(f), el = { naturalWidth: given[0], src: given[1], isConnected: given[2] !== 'gone', dataset: given[2] === 'missing' ? { src: 'x' } : {}, classList: { remove: c => el.removed = c } };
            imageThere(el); later.forEach(f => f());
            return [el.removed || null, el.src.replace(/\d{9,}$/, 'now')];""",
                          [48, "/api/icon?name=Orb", ""], [1, "/api/icon?name=Orb", ""], [1, "/api/icon?name=Orb&new=1766720000000", ""], [1, "/api/icon?name=Orb", "gone"], [48, "data:image/svg+xml", "missing"])
        self.assertEqual(r, [["loading", "/api/icon?name=Orb"], [None, "/api/icon?name=Orb&new=now"], [None, "/api/icon?name=Orb&new=now"], [None, "/api/icon?name=Orb"], [None, "data:image/svg+xml"]])

    def test_one_that_was_missing_is_asked_for_again(self):
        """In its place, as soon as the app says that the source answers again. The symbol of a skill of a weapon and the letter behind the portrait stayed until the tab was drawn again."""
        r = self.run_page("app.js", ["askAgain", "imageMissing", "retryImages", "missingImages"], r"""
            const IMAGE_MISSING = 'symbol', all = [], document = { querySelectorAll: () => all.filter(x => x.classes.has('missing')) }, asked = [];
            const image = (src, ...with_) => { const el = { src, dataset: {}, hidden: false, classes: new Set(['loading']) }; el.classList = { add: c => el.classes.add(c), remove: c => el.classes.delete(c) }; all.push(el); imageMissing(el, ...with_); return el; };
            const a = image('/api/icon?name=Orb&new=1766720000000'), weapon = image('/api/icon?name=Punch', 'weapon.svg'), portrait = image('/api/icon?name=Witch', ''), show = () => all.map(x => [x.src.replace(/\d{9,}$/, 'now'), x.hidden, [...x.classes].join()]);
            const out = [show()];
            for (const s of given) { missingImages(s); out.push(show()); all.forEach(x => { if (x.classes.has('loading') && s.fails) imageMissing(x, x === weapon ? 'weapon.svg' : x === portrait ? '' : undefined); }); }
            return out;""", [{"running": True, "again": 0}, {"running": False, "again": 0}], [{"running": False, "again": 3}, {"running": False, "again": 3}, {"running": False, "again": 4, "fails": True}, {"running": False, "again": 4}])
        symbols = [["symbol", False, "missing"], ["weapon.svg", False, "missing"], ["/api/icon?name=Witch", True, "missing"]]
        asked = [[f"/api/icon?name={n}&new=now", False, "loading"] for n in ("Orb", "Punch", "Witch")]
        portrait = ["/api/icon?name=Witch&new=now", True, "missing"]
        self.assertEqual(r, [[symbols, symbols, asked], [symbols, symbols, symbols, asked, [*symbols[:2], portrait]]], "once when the first images are there, and once each time the source answers again")

    def test_every_picture_does(self):
        images = [(p.name, m) for p in sorted(STATIC.glob("*.js")) for m in re.findall(r"""<img (?:(?!<|"/api/).)*?src="\$\{iconUrl\(.*?(?:\$|onerror=)""", p.read_text(encoding="utf-8"), re.S)]
        self.assertGreater(len(images), 2)
        self.assertEqual([x for x in images if 'onload="imageThere(this)"' not in x[1]], [])
        for name in ("character.js", "skills.js"):
            self.assertRegex((STATIC / name).read_text(encoding="utf-8"), r"""onerror="imageMissing\(this, '""")

    def test_a_gem_without_a_picture(self):
        """It was an empty circle. Every other picture that is missing gets the same symbol, and the app tries it again later."""
        html = self.run_page("skills.js", ["app.js:iconImg", "levelFrom", "skillOf", "skillRow"], """
            const SKILLS = {}, esc = x => x, G = esc, LS = esc, L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), gameWord = esc, iconUrl = n => n[0], stayOpen = () => '', deviations = () => [], wikiLink = () => '', GEM_COLOUR = {};
            const info = { level: 13, gem_level: 10, bonus: 3, from_passives: 1, sockets: 2, quality: 0, colour: 'int' };
            return skillRow({ id: 'a', name: 'New One', info, supports: [{ name: 'Heft', colour: 'str' }], recommended: [{ tier: 1, supports: [{ name: 'Swift' }] }] }, 0);""", 1)[0]
        self.assertEqual((html.count('onerror="imageMissing(this)"'), html.count("<img")), (3, 3))
        self.assertIn("10 from the gem, +2 from gear, +1 from passives", html)


class Busy(Page):
    def test_a_ticked_box_is_not_typing(self):
        """A box to tick has the value “on”. After a click on one the page did not follow another language until you clicked somewhere else."""
        shown = self.run_page("app.js", ["isBusy"], "const running = 0, document = { querySelector: () => null, activeElement: given }; return isBusy();",
                              *({"tagName": tag, "type": kind, "value": value} for tag, kind, value in (("INPUT", "text", "a"), ("INPUT", "text", ""), ("INPUT", "number", "5"), ("TEXTAREA", "textarea", "a"), ("INPUT", "checkbox", "on"), ("INPUT", "range", "0.9"), ("BUTTON", "submit", "x"))))
        self.assertEqual(shown, [True, False, True, True, False, False, False])

    def test_the_page_only_waits_for_its_own_questions(self):
        """The page follows another language as soon as nothing gets lost. “… is calculating” in a tab nobody looks at and the check of the game data held it back, the first one for ever."""
        shown = self.run_page("app.js", ["api", "isBusy"], """
            const window = { TOKEN: 't' }, WHOSE = {}, L = x => x, LS = L, aiReady = async () => true, answers = [], out = [], document = { querySelector: s => (s.includes('.thinking') ? {} : null) };
            let running = 0, gameTexts = 'en', IN_GAME = {}, NAMES = {}; const poll = {};
            const fetch = (path, o) => new Promise(done => answers.push(error => done({ ok: !error, status: 200, json: async () => (error ? { error } : {}) })));
            const wait = () => new Promise(done => setTimeout(done, 5)), note = () => out.push(isBusy());
            return (async () => {
              note(); const state = api('/api/state'); note(); answers.shift()(); await state; note();
              const ai = api('/api/ai/check', {}); await wait(); note(); answers.shift()(); await ai; note();
              const refused = api('/api/ai/check', {}).catch(() => {}); await wait(); note(); answers.shift()('no'); await refused; note();
              return out;
            })();""", 1)[0]
        self.assertEqual(shown, [False, False, False, True, False, True, False])


class UpdateWindow(Page):
    HERE = """
        const window = { TOKEN: 't' }, WHOSE = {}, L = (s, ...v) => (Array.isArray(s) ? String.raw({ raw: s }, ...v) : s), LS = x => x, poll = {}, said = [], out = {}, esc = String, sessionStorage = {}, UPDATE_STEP = { download: 'Downloading', restart: 'Restarting' };
        const SECTION_NAME = {}, megabytes = String, showMessage = t => said.push(t), box = { textContent: '', removeAttribute() {} }, runDialog = async t => { said.push(t.replace(/<[^>]+>|\\s+/g, ' ').trim().slice(0, 6)); return ''; };
        const document = { createElement: () => ({ addEventListener() {}, setAttribute() {}, showModal() {}, remove: () => { out.closed = true; }, querySelector: () => box }), body: { append() {} } }, location = { reload: () => { out.reloaded = true; } };
        let running = 0, gameTexts, IN_GAME = {}, NAMES = {}; const answers = [...given.answers], setTimeout = f => { if (answers.length) queueMicrotask(f); };
        const fetch = async (path, o) => { if (o.method) return { ok: true, status: 200, json: async () => ({ ok: true }) }; const j = answers.shift(); if (!j) throw new TypeError('Failed to fetch'); return { ok: !j.status, status: j.status || 200, json: async () => { if (j.no_json) throw new SyntaxError(); return j; } }; };
    """

    def test_an_update_that_fails(self):
        """The server says why, but the request took every answer with an “error” for one that has failed. The window said “Restarting” for three minutes, and then that the app does not answer."""
        loads, failed = {"step": "download", "percent": 40, "error": None}, {"step": None, "percent": 0, "error": "The download is damaged. Please try again."}
        shown = self.run_page("updates.js", ["app.js:api", "installUpdate"], self.HERE + """
            return Promise.race([installUpdate('9.9.9'), new Promise(done => globalThis.setTimeout(done, 200))]).then(() => [said, !!out.closed, !!out.reloaded, box.textContent]);""",
                              {"answers": [loads, failed]}, {"answers": [loads, None, {**failed, "error": None}]}, {"answers": [loads, None, None]}, {"answers": [loads, {"status": 500, "error": "x"}, loads]})
        self.assertEqual(shown, [[["The download is damaged. Please try again."], True, False, "Downloading"], [[], False, True, "Restarting"], [[], False, False, "Restarting"], [[], False, False, "Downloading"]])

    def test_see_more(self):
        """1.17.0 had 29 lines for 503 changes. First the most important ones, the rest and the complete list behind a click."""
        fixed, few = [f"f{n}" for n in range(12)], [["New", ["n0"]], ["Fixed", [f"f{n}" for n in range(9)]]]
        long = [["Important", ["i0"]], ["New", ["n0", "n1", "n2"]], ["Fixed", fixed], ["Known issues", ["k0"]]]
        every = [["AI", ["Read a verdict", "Say why"]], ["Loot", ["X"]]]
        shown = self.run_page("updates.js", ["changeList", "changeSections"], """
            const esc = t => t, changeText = esc, SECTION_NAME = { Important: 'Important', New: 'New', Fixed: 'Fixed', 'Known issues': 'Known issues' }, L = (t, ...v) => (Array.isArray(t) ? String.raw({ raw: t }, ...v) : t);
            const html = changeSections(given), at = html.indexOf('<details class="change-more">'), items = h => (h.match(/<li>[^<]*/g) || []).map(x => x.slice(4));
            return [items(at < 0 ? html : html.slice(0, at)), at < 0 ? null : [items(html.slice(at)), (html.slice(at).match(/<b>[^<]*/g) || []).map(x => x.slice(3)), (html.slice(at).match(/<summary>[^<]*/g) || []).map(x => x.slice(9).trim())]];""",
                              {"sections": long, "all": every}, {"sections": long, "all": []}, {"sections": few, "all": []}, {"sections": [["Fixed", fixed]]})
        first = ["i0", "n0", "n1", "n2", *fixed[:5], "k0"]
        self.assertEqual(shown[0], [first, [[*fixed[5:], "Read a verdict", "Say why", "X"], ["All 3 changes by area"], ["See more", "AI", "Loot"]]])
        self.assertEqual(shown[1], [first, [fixed[5:], [], ["See more"]]])
        self.assertEqual(shown[2], [["n0", *(f"f{n}" for n in range(9))], None], "two lines more are no reason for a click")
        self.assertEqual(shown[3], [fixed[:8], [fixed[8:], [], ["See more"]]])

    def test_trying_again(self):
        """After a failed update the window with what has changed opened no more, only the old error came."""
        new = {"available": "9.9.9", "version": "1.0.0", "changes": [], "kind": "package", "size": 1}
        shown = self.run_page("updates.js", ["app.js:api", "changesHtml", "showUpdate"], self.HERE + "return showUpdate().then(() => said);", {"answers": [{**new, "error": "The download is damaged. Please try again."}]},
                              {"answers": [{**new, "available": None, "error": "GitHub cannot be reached. Please try again later."}]}, {"answers": [{**new, "available": None, "error": None}]},
                              {"answers": [{"status": 500, "error": "Broken"}]}, {"answers": [{"status": 500}]}, {"answers": [{"no_json": True}]})
        self.assertEqual(shown, [["Update"], ["GitHub cannot be reached. Please try again later."], ["You have the newest version (1.0.0)."], ["Broken"], ["Error 500"], ["Response 200"]])


class State(Page):
    """The page asks the app every two seconds, and after everything it has saved."""

    def test_an_answer_that_comes_late(self):
        """It was on its way while a goal was added: the goal was there, gone again, and back with the next question.

        “ask” and “ask again” (also draws what is the same), “save”, “outside” = another page changes something, a number = this request is answered."""
        done = self.run_page("app.js", ["api", "poll", "askState"], self.ASK, ["ask", 1, "save", 2, "ask", 3], ["ask", "save", 2, 1, "ask", 3], ["ask", "outside", "ask", 2, 1], ["ask", "outside", "ask", 1, 2],
                             ["ask again", "save", 2, 1, 3], ["ask again", "outside", "ask", 2, 1], ["ask", 1, "ask", 2, "ask again", 3])
        self.assertEqual([x[:3] for x in done], [[[0, 1], 3, 0], [[1], 3, 0], [[1], 2, 0], [[0, 1], 2, 0], [[1], 3, 0], [[1], 2, 0], [[0, 0], 3, 0]])

    def test_many_clicks_in_a_row(self):
        """Every question that was outdated asked again, not only the last one. After twenty quick ticks on a busy PC it was over a hundred questions, and the page hung behind for seconds.

        The last list: what somebody who has waited for “ask again” gets to see."""
        ticks = ["save"] * 4 + [1, "ask again", 2, "ask again", 3, "ask again", 4, "ask again"]
        done = self.run_page("app.js", ["api", "poll", "askState"], self.ASK, [*ticks, 5, 6, 7, 8], [*ticks, 8, 7, 6, 5], ["save", "ask again", "ask again", 1, 2, 3, 4], [*ticks, "save", 9, 5, 6, 7, 8, 10])
        self.assertEqual(done, [[[4], 8, 0, [4] * 4], [[4], 8, 0, [4] * 4], [[1], 4, 0, [1, 1]], [[5], 10, 0, [5] * 4]])

    ASK = r"""
            const drawn = [], sent = [], waited = [], window = { LANGUAGE: {}, watchLoading() {} }, document = {}, TREE = {}, WHOSE = {}, IN_GAME = {}, box = { classList: { contains: () => false } }, $ = () => box, L = x => x, LS = x => x;
            for (const n of ['tellRepaired', 'renderHeader', 'renderCharacter', 'renderInventory', 'renderBuild', 'renderGuideGear', 'renderStash', 'renderQuests', 'renderPatch', 'renderSettings', 'lootInfo', 'renderUpdate']) globalThis[n] = () => {};
            let saved = 0, S, stateText = '', dropsHash, running = 0, gameTexts; window.loadCraft = () => {}; globalThis.renderGoals = () => drawn.push(S.saved);
            globalThis.fetch = (path, opt) => new Promise(done => { if (opt.method) saved++; const j = opt.method ? {} : { saved, status: {}, char: {} }; sent.push(() => done({ ok: true, status: 200, json: async () => j })); });
            return (async () => {
                for (const x of given) {
                    if (x === 'ask') poll(); else if (x === 'ask again') poll(true).then(() => waited.push(S?.saved)); else if (x === 'save') api('/api/goals', {}); else if (x === 'outside') saved++; else sent[x - 1]?.();
                    await new Promise(done => setTimeout(done, 1));
                }
                return [drawn, sent.length, running, waited];
            })();"""

    def test_the_app_answers_again(self):
        """One question failed, as when the PC wakes up. Nothing else had changed, so the message about the lost connection stayed although the app answered again.

        It has to stay if the page cannot draw what has changed: that is only tried once."""
        shown = self.run_page("app.js", ["api", "poll", "askState"], r"""
            const banner = { textContent: '', classList: { contains: () => false } }, window = { LANGUAGE: {}, watchLoading() {}, loadCraft() {} }, document = {}, TREE = {}, WHOSE = {}, IN_GAME = {}, $ = () => banner, L = x => x, LS = x => x;
            for (const n of ['tellRepaired', 'renderCharacter', 'renderInventory', 'renderBuild', 'renderGuideGear', 'renderStash', 'renderQuests', 'renderPatch', 'renderSettings', 'lootInfo', 'renderUpdate']) globalThis[n] = () => {};
            let S, stateText = '', dropsHash = '', running = 0, gameTexts, bad = '', hash = 'a';
            globalThis.renderHeader = () => { banner.textContent = ''; }; globalThis.renderGoals = () => { if (bad === 'page') throw new Error('It cannot be drawn'); };
            globalThis.loadDrops = async () => { if (bad === 'loot') throw new TypeError('Failed to fetch'); dropsHash = hash; };
            globalThis.fetch = async () => { if (bad === 'state') throw new TypeError('Failed to fetch'); return { ok: true, status: 200, json: async () => ({ drops_hash: hash, status: {}, char: {} }) }; };
            return (async () => {
                const out = [];
                for (bad of given) { if (bad === 'loot' || bad === 'page') hash += 'b'; await poll(); out.push(!!banner.textContent); }
                return out;
            })();""", ["", "state", "", ""], ["", "state", "state", ""], ["", "loot", "", ""], ["", "page", "", ""])
        self.assertEqual(shown, [[False, True, False, False], [False, True, True, False], [False, True, False, False], [False, True, True, True]])

    def test_errors_for_the_bug_report(self):
        """The page sends them whole. Whoever shortens them has to take out names and folders first."""
        self.assertEqual(self.run_page("dialog.js", ["PAGE_ERRORS", "rememberError"], "rememberError(given); return PAGE_ERRORS;", "x" * 295 + " Briarwen (Druid)"), [["x" * 295 + " Briarwen (Druid)"]])

    def test_loot_that_comes_late(self):
        """With a lot of loot the answer takes up to a second. An item you archived in that time was back in the list."""
        drawn = self.run_page("app.js", ["loadDrops", "newest"], r"""
            let list = ['A', 'B'], drops, kept, dropsHash, pobInfo; const sent = [], out = [], renderKept = () => {}, renderLoot = () => out.push(drops.join(''));
            const api = () => new Promise(done => { const j = { drops: [...list] }; sent.push(() => done(j)); });
            return (async () => {
                loadDrops(); list = ['B']; loadDrops();
                for (const n of given) { sent[n](); await new Promise(done => setTimeout(done, 1)); }
                return out;
            })();""", [1, 0], [0, 1])
        self.assertEqual(drawn, [["B"], ["AB", "B"]])

    def test_two_more_lists_that_come_late(self):
        """What you wear has changed while the crafting for it was loaded, and the check of the game data has just found something."""
        for file, functions, load in (("craft.js", ["app.js:newest"], r"eval(code.match(/^window\.loadCraft = [^]*?\n};/m)[0]); const load = window.loadCraft;"), ("app.js", ["loadGameData", "newest"], "const load = loadGameData;")):
            with self.subTest(file):
                drawn = self.run_page(file, functions, r"""
                    const sent = [], out = [], box = { open: true, set innerHTML(x) { out.push(x.match(/<b>(\d)/)[1]); } }, $ = () => box, redraw = (b, html) => { b.innerHTML = html; }, L = x => x, LS = String, G = String, esc = String, craftBox = String, window = {}, gameDataSeen = () => {};
                    const showGameData = j => { box.innerHTML = `<b>${j.slots[0].label}`; }, api = () => new Promise(done => { const j = { slots: [{ label: sent.length + 1 }] }; sent.push(() => done(j)); });
                    """ + load + r"""
                    return (async () => {
                        load(); load();
                        for (const n of given) { sent[n](); await new Promise(done => setTimeout(done, 1)); }
                        return out;
                    })();""", [1, 0], [0, 1])
                self.assertEqual(drawn, [["2"], ["1", "2"]])

    def test_the_endgame_that_comes_late(self):
        """It is loaded every ten seconds, and a tick from that moment was gone until the next time. “ask” = these ten seconds, a letter = a tick, a number = this request is answered."""
        drawn = self.run_page("endgame.js", ["loadEndgame", "app.js:newest", "app.js:justSaved"], self.LISTENER + r"""
            let ENDGAME, ticks = '-'; const sent = [], out = [], showMessage = String, renderEndgame = () => out.push(ENDGAME.ticks);
            const api = (_, d) => new Promise(done => { ticks += d?.id || ''; const j = { ticks }; sent.push(() => done(j)); });
            const tick = id => listener('#eg-list', 'change')({ target: { closest: () => ({ dataset: { id }, checked: true }) } });
            return (async () => {
                for (const x of given) {
                    if (x === 'ask') loadEndgame(); else if (typeof x === 'string') tick(x); else sent[x]();
                    await new Promise(done => setTimeout(done, 1));
                }
                return out;
            })();""", ["ask", "a", 1, 0, "ask", 2], ["ask", 0, "a", "ask", 1, 2], ["ask", "ask", 1, 0], ["ask", "ask", 0, 1])
        self.assertEqual(drawn, [["-a", "-a"], ["-", "-a"], ["-"], ["-", "-"]])


    # A made-up server: “ask” = the tab is loaded, “save” = a click changes something, a number = this request is answered. → what is drawn after each of them
    PLAY = r"""
            const sent = [], out = [], api = (path, d) => new Promise(done => { const j = answer(path, d); sent.push(() => done(j)); });
            return (async () => {
                for (const x of given) {
                    if (x === 'ask') ask(); else if (x === 'save') save(); else sent[x]();
                    for (let i = 0; i < 5; i++) await new Promise(done => setTimeout(done, 1));
                }
                return out.at(-1);
            })();"""

    def test_the_campaign_that_comes_late(self):
        """A step you had put off or a search string you had deleted was back, the string until the tab was loaded again."""
        page = r"""
            let CAMPAIGN = {}, SEARCHES = [{ id: 'x' }, { id: 'y' }], ALL_QUESTS = {}, steps = 'AB', strings = 'xy'; const boxes = {}, $ = n => boxes[n] ??= {}, askYesNo = async () => true, showMessage = String, searchName = String, L = String;
            const renderCampaign = () => out.push(CAMPAIGN.steps + SEARCHES.map(s => s.id).join('')), renderSearches = renderCampaign, ask = () => loadCampaign();
            const answer = (path, d) => { steps = steps.replace(d?.later || '-', ''); strings = strings.replace(d?.id || '-', ''); return path === '/api/campaign' ? { steps } : { strings: [...strings].map(id => ({ id })) }; };
            const save = () => WHAT({ preventDefault() {}, target: { closest: () => ({ dataset: DATA }) } });"""
        names = ["loadCampaign", "keepSearches", "app.js:newest", "app.js:justSaved"]
        for what, data, orders, after in (("#camp-now", "{ stepLater: 'A' }", ([0, 1, "ask", "save", 4, 5, 6, 2, 3], [0, 1, "ask", "save", 4, 2, 5, 6, 3]), "Bxy"),
                                          ("#search-list", "{ id: 'x', search: 'delete' }", ([0, 1, "ask", "save", 4, 2, 3], [0, 1, "ask", "save", 4, 3, 2], [0, 1, "ask", "save", 4, "ask", 5, 6, 2, 3]), "ABy")):
            shown = self.run_page("campaign.js", names, self.LISTENER + page.replace("WHAT", f"listener('{what}', 'click')").replace("DATA", data) + self.PLAY, *(["ask", *o] for o in orders))
            self.assertEqual(shown, [after] * len(orders), what)

    def test_skills_and_path_of_building_that_come_late(self):
        """A skill you had removed was back, and the switch of Path of Building 2 went back too."""
        for file, names, page in (("skills.js", ["loadSkills", "skillAction"], r"""
            let SKILLS; const $ = () => ({}), poll = () => {}, showMessage = String, renderSkills = () => out.push(SKILLS.there), ask = () => loadSkills(), save = () => skillAction({ action: 'delete', id: 'a' });"""), ("pob-calc.js", ["pobAction"], r"""
            const renderPobCalc = p => out.push(p.there), ask = () => loadPobCalc(), save = () => pobAction({ action: 'on', on: false }); eval(code.match(/^async function (loadPobCalc.*)$/m)[0].replace('async function loadPobCalc', 'globalThis.loadPobCalc = async function'));""")):
            shown = self.run_page(file, [*names, "app.js:newest", "app.js:justSaved"], page + "let there = true; const answer = (path, d) => { if (d) there = false; return { there }; };" + self.PLAY,
                                  ["ask", "save", 1, 0], ["ask", "save", 1, "ask", 2, 0], ["ask", 0, "ask", "save", 2, 1])
            self.assertEqual(shown, [False] * 3, file)

    def test_two_clicks_at_the_same_time(self):
        """Nobody knows whose answer comes first, nor which of the two the app has saved last. Every order of being sent, saved and answered ends with what is saved, also with a question on its way."""
        for (file, names, start), again in itertools.product((("skills.js", ["loadSkills", "skillAction"], "const load = loadSkills, click = id => skillAction({ id }), shown = () => SKILLS.there;"),
                                                              ("ai.js", ["loadAi", "aiDo"], "const load = loadAi, click = id => aiDo({ id }), shown = () => AI.d.there;")), ("at once", "at the end")):
            tried, wrong = self.run_page(file, [*names, "app.js:newest", "app.js:justSaved"], start + r"""
                let SKILLS, saved, open, later, name; const AI = {}, L = String, aiMessage = () => {}, renderAi = aiMessage, $ = () => ({}), poll = () => {}, showMessage = String, renderSkills = () => {}, wait = () => new Promise(done => setImmediate(done));
                const api = () => new Promise(done => { name ? open[name] = done : later.push(done); }), rest = async () => { while (later.length) { later.shift()({ there: saved }); await wait(); } };
                const orders = chains => chains.some(c => c.length) ? chains.flatMap((c, i) => c.length ? orders(chains.map((x, k) => (k === i ? x.slice(1) : x))).map(o => [c[0], ...o]) : []) : [[]];
                return (async () => {
                    const every = orders(['a', 'b', 'question'].map(n => ['sent', 'saved', 'answered'].map(what => [n, what]))), wrong = [];
                    for (const order of every) {
                        saved = ''; open = {}; later = []; SKILLS = null; AI.d = {}; for (const k of Object.keys(load)) delete load[k];
                        const answers = {};
                        for (const [n, what] of order) {
                            if (what === 'sent') { name = n; n === 'question' ? load() : click(n); name = ''; }
                            else if (what === 'saved') { if (n !== 'question') saved += n; answers[n] = { there: saved }; }
                            else open[n](answers[n]);
                            await wait();
                            if (given === 'at once') await rest();
                        }
                        await rest();
                        if (shown() !== saved) wrong.push(order.map(x => x.join(' ')).join(', ') + ' → ' + shown());
                    }
                    return [every.length, wrong];
                })();""", again)[0]
            self.assertEqual((tried, wrong[:1]), (1680, []), f"{file}: {len(wrong)} wrong")

    def test_the_ai_takes_long(self):
        """What you delete while it is still looking for the search string stays deleted, and the new one appears."""
        shown = self.run_page("campaign.js", ["loadCampaign", "keepSearches", "app.js:newest", "app.js:justSaved"], self.LISTENER + r"""
            let CAMPAIGN = {}, SEARCHES = [{ id: 'x' }, { id: 'y' }], ALL_QUESTS = {}, strings = 'xy', ai; const out = [], boxes = {}, $ = n => boxes[n] ??= { value: 'a wish' }, esc = String, L = String, aiReady = async () => true, askYesNo = aiReady, searchName = String;
            const renderCampaign = () => out.push(SEARCHES.map(s => s.id).join('')), renderSearches = renderCampaign, list = more => ({ strings: [...strings].map(id => ({ id })), ...more });
            const api = async (path, d) => { if (path === '/api/ai/search') { await new Promise(done => { ai = done; }); strings += 'n'; return list({ new: { name: 'n' }, length: 5 }); } if (d) strings = strings.replace(d.id, ''); return list(); };
            const wait = () => new Promise(done => setTimeout(done, 2));
            return (async () => {
                listener('#search-ai', 'click')({ target: {} }); await wait();
                await listener('#search-list', 'click')({ preventDefault() {}, target: { closest: () => ({ dataset: { id: 'x', search: 'delete' } }) } });
                const meanwhile = out.at(-1); ai(); await wait(); await wait();
                return [meanwhile, out.at(-1)];
            })();""", None)
        self.assertEqual(shown, [["y", "yn"]])

    def test_a_file_of_the_archive_that_comes_late(self):
        """The first one is slow, and you click another one meanwhile: that one stays."""
        shown = self.run_page("app.js", ["showArchive", "showEntries"], r"""
            let archiveChoice; const boxes = {}, $ = n => boxes[n] ??= {}, $$ = () => [], L = String, LS = String, esc = String, inline = String, archiveName = String, shortTime = String, sent = {};
            const api = path => new Promise(done => { sent[path.startsWith('/api/notes') ? 'history' : path.split('=')[1]] = () => done({ text: path, history: '- 2026-12-26 10:00 history' }); });
            return (async () => {
                showArchive(given[0]); showArchive(given[1]);
                for (const n of [given[1], given[0]]) { sent[n](); await new Promise(done => setTimeout(done, 1)); }
                return [boxes['#archive-title'].textContent, boxes['#archive-content'].innerHTML.includes(given[1])];
            })();""", ["a.txt", "b.txt"], ["a.txt", "history"], ["history", "b.txt"])
        self.assertEqual(shown, [["b.txt", True], ["History", True], ["b.txt", True]])

    def test_a_new_entry_while_the_archive_is_open(self):
        """Nothing happened until you opened the tab again. What is read stays where it is."""
        shown = self.run_page("app.js", ["showArchive", "showEntries"], r"""
            let archiveChoice; const out = [], L = String, LS = String, esc = String, inline = String, archiveName = String, shortTime = String, $$ = () => [];
            const text = { innerHTML: '', scrollTop: 0, get scrollHeight() { return 10 * this.innerHTML.split('<').length; }, insertAdjacentHTML(where, x) { out.push(where); this.innerHTML = where === 'afterbegin' ? x + this.innerHTML : this.innerHTML + x; } };
            const $ = n => (n === '#archive-content' ? text : {}), row = n => `- 2026-12-26 10:0${n} row ${n}`, api = async () => now;
            let now = given.file ? { text: '===== 1 · taken off =====\nA\n\n' } : { history: row(1) };
            return (async () => {
              await showArchive('x'.repeat(given.file ? 1 : 0) || 'history');
              text.scrollTop = given.at; await showArchive(archiveChoice);
              now = given.file ? { text: now.text + '===== 2 · taken off =====\nB\n\n' } : { history: row(2) + '\n' + row(1) };
              await showArchive(archiveChoice);
              return [out, text.scrollTop, text.innerHTML.replace(/<[^>]+>/g, '|').match(/row \d|[AB]\n/g).join().replace(/\n/g, '')];
            })();""", {"at": 0}, {"at": 5}, {"at": 5, "file": True})
        self.assertEqual(shown, [[["afterbegin"], 0, "row 2,row 1"], [["afterbegin"], 65, "row 2,row 1"], [["beforeend"], 5, "A,B"]])

    def test_all_quests_come_from_the_internet_the_first_time(self):
        """That can take long. Every visit of the tab asked again and kept one of the six connections of the browser. And if you chose the language of the game meanwhile, the list stayed in the old one."""
        shown = self.run_page("campaign.js", ["loadAllQuests"], r"""
            let ALL_QUESTS = null, S = {}, language = 'en', changed; const sent = [], out = [], renderQuests = () => out.push(ALL_QUESTS), window = { addEventListener: (_, f) => { changed = f; } };
            const api = () => new Promise(done => { const now = language; sent.push(() => done(now)); });
            eval(code.match(/^window\.addEventListener\('gamelanguage'.*$/m)[0]);
            return (async () => {
                changed(); if (sent.length) return 'asked before the tab was opened';
                loadAllQuests(); loadAllQuests(); loadAllQuests();
                if (given.changes) { language = 'de'; changed(); }
                for (const n of given.order) { sent[n](); await new Promise(done => setTimeout(done, 1)); }
                return [sent.length, ...out];
            })();""", {"order": [0]}, {"changes": True, "order": [0, 1]}, {"changes": True, "order": [1, 0]})
        self.assertEqual(shown, [[1, "en"], [2, "de"], [2, "de"]])

    def test_an_old_quest_list_is_shown_until_the_new_one_is_there(self):
        shown = self.run_page("campaign.js", ["loadAllQuests"], r"""
            let ALL_QUESTS = null, S = {}; const out = [], later = [], answers = given.map(renewing => ({ renewing })), renderQuests = () => out.push(ALL_QUESTS.renewing), setTimeout = f => later.push(f);
            const api = async () => answers.shift();
            return (async () => { await loadAllQuests(); while (later.length) { later.shift()(); await new Promise(setImmediate); } return [out, answers.length]; })();""", [False, False], [True, True, False, False])
        self.assertEqual(shown, [[[False], 1], [[True, True, False], 1]])


class SmallChanges(Page):
    """The server compares with two decimals, the page shows one: 0.2 → 0.18 charges per second was “0.2 → 0.2 -0”, and “-0” was on the list of what gets worse."""
    BEFORE = "const Language = { locale: 'en-GB' }, ELEM = {}, esc = x => x, LS = x => x, L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x);"
    CASES = [(.2, .18), (.2, .25), (5, 5.05), (197, 55), (1.25, 1.1), (7, 7), (.3 - .1 - .2, .05)]  # the last one begins a little below 0

    def functions(self, *names):
        code = (STATIC / "app.js").read_text(encoding="utf-8")
        return "\n".join([self.BEFORE, *(next(z for z in code.splitlines() if z.startswith(f"const {n} = ")) for n in names)])

    def test_in_the_list_of_all_numbers(self):
        shown = self.run_page("app.js", ["fmt", "exact", "finer", "forUnit", "deltaRow"], self.BEFORE.replace("esc = x => x, ", "") + "return deltaRow('', ...given).replace(/<[^>]+>/g, '');", *self.CASES)
        self.assertEqual(shown, ["0.2 → 0.18 -0.02", "0.2 → 0.25 +0.05", "5 → 5.05 +0.05", "197 → 55 -142", "1.3 → 1.1 -0.1", "7 → 7 0", "0 → 0.05 +0.05"])

    def test_seconds(self):
        """The reload time of a crossbow: 0.8 → 0.65 was “0.8 → 0.7 -0.2”."""
        row = self.run_page("app.js", ["fmt", "exact", "finer", "forUnit", "deltaRow"], self.BEFORE.replace("esc = x => x, ", "") + "return deltaRow('', ...given, ' s', true).replace(/<span class=\"plus\">/, '✓').replace(/<[^>]+>/g, '');", (.8, .65), (.65, .8))
        self.assertEqual(row, ["0.8 s → 0.65 s ✓-0.15 s", "0.65 s → 0.8 s +0.15 s"])

    def test_in_the_answer(self):
        shown = self.run_page("loot.js", ["signed", "pointHtml"], self.functions("fmt", "exact", "finer", "forUnit") + "\nreturn pointHtml({ kind: 'value', label: 'x', before: given[0], after: given[1] }, true);", *self.CASES[:5])
        self.assertEqual(shown, ["x -0.02", "x +0.05", "x +0.05", "x -142", "x -0.1"])

    def test_lines_of_items_in_the_words_of_the_game(self):
        """“More stats” and the lines of charms were English in every language."""
        code = """esc = namesOfGame = x => x; L = (t, ...v) => Array.isArray(t) ? String.raw({ raw: t }, ...v) : t; S = { calculated: { act: 1 } }; ELEM = {}; stayOpen = pobHtml = () => ''; finer = () => x => x;
            G = t => ({ 'New: 10% increased Duration': 'New: 10% verlängerte Dauer', 'Drawback: 5% increased Duration': 'Drawback: 5% verlängerte Dauer', 'x% increased Duration': 'x% verlängerte Dauer' })[t] || t;
            LS = t => t.replace('New: ', 'Neu: ').replace('Drawback: ', 'Nachteil: ');
            const va = { deltas: [], resi: [], infos: ['New: 10% increased Duration'], more: [{ label: 'x% increased Duration', before: [0], after: [5] }], warnings: ['Drawback: 5% increased Duration'], summary: {} };
            return (otherWarnings(va) + allNumbers(va, '')).replace(/<[^>]+>/g, '|').split('|').filter(x => /Dauer|Duration/.test(x));"""
        self.assertEqual(self.run_page("loot.js", ["otherWarnings", "allNumbers"], code, None)[0], ["⚠ Nachteil: 5% verlängerte Dauer", "Neu: 10% verlängerte Dauer", "x% verlängerte Dauer"])

    def test_on_the_card(self):
        shown = self.run_page("card.html", ["number", "row"], "window = { LANGUAGE: {} }; esc = x => x; LS = x => x; return row({ label: '', before: given[0], after: given[1] }).replace(/<[^>]+>/g, '');", *self.CASES[:5])
        self.assertEqual(shown, ["−0.02", "+0.05", "+0.05", "−142", "−0.1"])


class Clicks(Page):
    def handler(self, box: str) -> str:
        return re.search(re.escape(f"$('{box}').addEventListener('click', ") + r"(async e => \{\n.*?^\})\);", (STATIC / "app.js").read_text(encoding="utf-8"), re.S | re.M)[1]

    def test_a_click_that_cannot_be_saved(self):
        """On a full disk “Keep” and “Archive” did nothing, and nobody said why. Only “Equip” had a message."""
        actions = {"keep": {"id": "a"}, "archive": {"ids": ["a"]}, "source": {"id": "a", "vendor": True}, "equip": {"id": "a", "slot": "ring1", "keep_old": False}}
        shown = self.run_page("app.js", [], f"""
            const [action, refused] = given, out = [], drops = [{{ id: 'a' }}], button = {{ dataset: {{ id: 'a', action, slot: 'ring1', vendor: '1' }} }};
            const api = async (path, data) => {{ out.push([path, data]); if (refused) throw new Error('No space left on device'); }};
            const showMessage = m => out.push(m), loadDrops = async () => {{ out.push('list'); }}, poll = () => out.push('state'), askEquip = async () => ({{ keep_old: false }});
            return ({self.handler('#loot-list')})({{ target: {{ closest: () => button }} }}).then(() => out);""", *([a, refused] for a in actions for refused in (False, True)))
        self.assertEqual(shown, [x for a, data in actions.items() for x in ([[f"/api/drops/{a}", data], "list", "state"], [[f"/api/drops/{a}", data], "No space left on device"])])

    def test_the_question_about_a_kept_item_has_its_name_from_the_game(self):
        shown = self.run_page("app.js", [], f"""
            const out = [], kept = [{{ id: 'a', item: {{ name: 'Sapphire Ring' }} }}], G = t => ({{ 'Sapphire Ring': 'Saphirring' }})[t] || t, L = (x, ...w) => (Array.isArray(x) ? String.raw({{ raw: x }}, ...w) : x);
            const askYesNo = async t => {{ out.push(t); return false; }}, api = async () => out.push('saved');
            return ({self.handler('#kept')})({{ preventDefault() {{}}, target: {{ closest: () => ({{ dataset: {{ id: 'a', kept: 'remove' }} }}) }} }}).then(() => out);""", 1)[0]
        self.assertEqual(shown, ["Remove “Saphirring” from the list (sold, salvaged or gone)?"])


class Switches(Page):
    """A switch that could not be saved stayed where the click had put it, and the ones at the top did not even say that something went wrong."""
    def test_no_frame_after_a_click_with_the_mouse(self):
        """The frame shows where the keyboard is. After a click with the mouse it came back at the last switch every time the overlay was opened, so the switch gives the keyboard back, as the tabs do. With the keyboard it stays there."""
        shown = self.run_page("app.js", [], r"""
            let f; const document = { addEventListener: (name, x) => { f = x; } }, left = [];
            eval(code.match(/^document\.addEventListener\('click', e => \{ if \(e\.detail .*$/m)[0]);
            const at = (kind, detail) => { let blurred = false; f({ detail, target: { matches: s => s === kind, blur() { blurred = true; } } }); return blurred; };
            return [at('.switch input', 1), at('.switch input', 2), at('.switch input', 0), at('another control', 1)];""", 1)[0]
        self.assertEqual(shown, [True, True, False, False])

    HEADER = r"""
        const boxes = {}, el = () => ({ classList: { toggle() {} }, dataset: {}, style: {} }), $ = n => boxes[n] ??= el(), L = String, LS = String, esc = String, renderGearMode = () => {}, aiState = () => {}, said = [], showMessage = t => said.push(t);
        const document = { activeElement: null }, saved = { act: 1, charm_slots: null }; let imagesLoading = false, instanceStart = 'a', S, refused = false;
        const poll = () => { S = { char: { act: saved.act }, status: {}, instance: 'a', charm_slots: { chosen: saved.charm_slots } }; renderHeader(); }, api = async (path, d) => { if (refused) throw new Error('No space left on device'); Object.assign(saved, d); };
        const handler = box => eval(code.match(new RegExp(`^\\$\\('${box}'\\)\\.addEventListener\\('change', ([^]*?)\\);\n(?![ }])`, 'm'))[1]);
        const act = $('#act'), choose = (f, v) => { Object.assign(act, { value: v, blur() { document.activeElement = null; } }); document.activeElement = act; return f({ target: act }); };
        poll();
    """

    def test_the_act(self):
        """The field kept the focus after a choice and went on showing it when the game log said that you are in the next act. If the app does not answer, the choice goes back, too."""
        shown = self.run_page("app.js", ["renderHeader", "saveChar"], self.HEADER + """
            return (async () => {
                const f = handler('#act'), shows = [];
                await choose(f, '3'); shows.push(act.value);
                saved.act = 4; poll(); shows.push(act.value);
                act.value = '2'; poll(); shows.push(act.value);  // the arrow keys are faster than the answer
                refused = true; await choose(f, '5'); shows.push(act.value, saved.act, said.length);
                document.activeElement = null; saved.act = 6; poll(); return [...shows, act.value];
            })();""", 1)[0]
        self.assertEqual(shown, ["3", "4", "2", "4", 4, 1, "6"])

    def test_the_act_with_the_arrow_keys(self):
        """Three quick presses are three choices. The answer to the first one came before the second one was saved and took the field back, so the third press began there."""
        shown = self.run_page("app.js", ["renderHeader", "saveChar"], self.HEADER.replace("api = async (path, d) => {", "slow = [], api = async (path, d) => { await new Promise(done => slow.push(done));") + """
            const press = f => choose(f, String(+act.value + 1)), wait = () => new Promise(done => setTimeout(done, 5));
            return (async () => {
                const f = handler('#act'), shows = []; press(f); press(f); shows.push(act.value);
                slow[0](); await wait(); shows.push(saved.act, act.value);
                press(f); slow[1](); slow[2](); await wait(); return [...shows, saved.act, act.value];
            })();""", 1)[0]
        self.assertEqual(shown, ["3", 2, "3", 4, "4"])

    def test_the_charm_slots(self):
        shown = self.run_page("app.js", ["renderHeader", "saveChar"], self.HEADER + """
            let drawn = null; const renderCharmSlots = () => { drawn = S.charm_slots.chosen; };
            return (async () => {
                const f = handler('#charm-slots'); await choose(f, '2'); const before = drawn;
                refused = true; await choose(f, '3'); return [before, saved.charm_slots, drawn, said.length];
            })();""", 1)[0]
        self.assertEqual(shown, [None, 2, 2, 1], "drawn again if it was not saved")

    HERE = """
        const boxes = {}, $ = n => boxes[n] ??= { innerHTML: '', addEventListener(name, f) { this.f = f; } }, L = (s, ...v) => (Array.isArray(s) ? String.raw({ raw: s }, ...v) : s), esc = String, said = [], document = { addEventListener() {} };
        const real = { on: given.on }, api = async (path, d) => { if (d && given.refused) throw new Error('No space left on device'); if (d) real.on = d.on ?? d.quests.beira; return { on: real.on }; }, showMessage = t => said.push(t);
        let drawn = given.on; const box = { checked: given.on, dataset: {} }, click = f => { box.checked = !box.checked; return f({ target: box, currentTarget: box }); }, wait = () => new Promise(done => setTimeout(done, 5));
    """
    CASES = tuple({"on": on, "refused": refused} for on in (False, True) for refused in (False, True))

    def shows(self, file: str, names: list[str], scenario: str, *more) -> None:
        for case, (box, real, said) in zip(self.CASES, self.run_page(file, names, self.HERE + scenario, *({**c, **dict(more)} for c in self.CASES))):
            with self.subTest(file, **case):
                self.assertEqual((box, real), (case["on"], case["on"]) if case["refused"] else (not case["on"], not case["on"]))
                self.assertEqual(said, ["No space left on device"] if case["refused"] else [])

    def test_at_the_top(self):
        code = (STATIC / "app.js").read_text(encoding="utf-8")
        helper = "".join(re.findall(r"^const copyMode = .*\n", code, re.M))
        for name in ("vendor", "keep", "stash", "gem"):
            line = re.search(rf"^\$\('#{name}-mode'\)\.addEventListener\('change', .*\);", code, re.M)[0]
            self.shows("app.js", [], f"""
                const poll = async () => {{ box.checked = real.on; }};
                {helper} {line}
                return Promise.resolve(click(boxes['#{name}-mode'].f)).catch(() => {{}}).then(wait).then(() => [box.checked, real.on, said]);""")

    def test_in_the_settings(self):
        """Points and quests from the game log are only drawn anew if something has changed."""
        for name in ("tree", "quests"):
            self.shows("settings.js", ["renderSettings"], self.LISTENER + f"""
                let logSettings = '', S; const TREE = {{}}, setSwitch = (a, t, on) => a + (on ? ':on ' : ':off '), draw = () => {{ S = {{ game: {{ log: 1 }}, log_{name}: real.on }}; renderSettings(); }}, poll = async () => draw();
                const area = $('#log-settings'); let html = ''; Object.defineProperty(area, 'innerHTML', {{ get: () => html, set: t => {{ html = t; box.checked = t.includes('"{name}":on'); }} }});
                box.dataset.follow = '{name}'; draw();
                return click(listener('#log-settings', 'change')).then(() => [box.checked, real.on, said]);""")

    def test_hints_that_are_off(self):
        """Every time the settings were opened the switch showed for up to two seconds that they are on."""
        shown = self.run_page("settings.js", ["setRow", "setSwitch", "drawVersion"], """
            const window = { LANGUAGE: { version: '1.0.0' } }, $ = () => $.box, L = String, esc = String, fillUpdateChoice = () => {}, S = given; $.box = {}; drawVersion();
            return /data-intro-hints checked/.test($.box.innerHTML.replace(/ +/g, ' '));""", None, {"introduction": None}, {"introduction": {"hints": True}}, {"introduction": {"hints": False}})
        self.assertEqual(shown, [True, True, True, False])

    def test_answers_in_english(self):
        shown = self.run_page("ai.js", ["aiMessage", "aiDo"], self.HERE + self.LISTENER + """
            const AI = { shown: 'x', d: {} }, loadAi = async x => { try { await x; box.checked = real.on; return true; } catch (e) { aiMessage(e.message, 'error'); } }, poll = () => {}; Object.assign(box, { id: 'ai-answers', value: 'on' });
            return click(listener('#ai-fields', 'change')).then(() => [box.checked, real.on, /No space left on device/.test($('#ai-message').innerHTML)]);""", *self.CASES)
        self.assertEqual(shown, [[c["on"], c["on"], True] if c["refused"] else [not c["on"], not c["on"], False] for c in self.CASES])

    def test_a_reward_in_the_setup(self):
        self.shows("setup.js", [], self.LISTENER + """
            const loadSetup = async () => {}, setupClassChoice = () => {}, setupPortrait = () => {}; Object.assign(box, { dataset: { quest: 'beira' }, closest: () => box });
            return click(listener('#setup', 'change')).then(() => [box.checked, real.on, said]);""")

    def test_updates_and_path_of_building(self):
        self.shows("updates.js", [], r"""
            box.dataset.update = 'at-start'; box.closest = () => box; const f = eval(code.match(/^document\.addEventListener\('click', (async e => \{[^]*?\n\})\);/m)[1]);
            return click(f).then(wait).then(() => [box.checked, real.on, said]);""")
        self.shows("pob-calc.js", ["pobAction", "app.js:justSaved"], r"""
            const renderPobCalc = p => { box.checked = p.on; }, loadPobCalc = async () => renderPobCalc(await api('/api/pob-calc')), f = eval(code.match(/^\$\('#pob-settings'\)\.addEventListener\('change', (.*)\);/m)[1]);
            return click(f).then(() => [box.checked, real.on, said]);""")

    def test_a_folder_that_was_mistyped(self):
        """It stays in the field to be corrected. Every other setting shows what is stored."""
        shown = self.run_page("pob-calc.js", ["pobAction", "app.js:justSaved"], """
            const box = {}, $ = () => box, esc = String, out = [], renderPobCalc = () => {}, loadPobCalc = async () => { out.push('drawn again'); }, api = async () => { throw new Error('not in this folder'); };
            return pobAction(given).then(() => [...out, box.innerHTML.replace(/<[^>]+>/g, '')]);""", {"action": "folder", "folder": "D:/Path of Bulding"}, {"action": "enemy", "enemy": "boss"})
        self.assertEqual(shown, [["not in this folder"], ["drawn again", "not in this folder"]])


class Folded(Page):
    # Drawn again only by your own click, in a window of its own, or with a memory of its own (campaign.js)
    WITHOUT = {"updates.js": ["", "change-more"], "app.js": ["ai-entry", "older"], "build-file.js": ["more"], "campaign.js": ["act-all", "act-part"], "pob-calc.js": ["more", "more", "more"], "self-test.js": [""], "setup.js": ["setup-details"] * 3}

    def test_the_tiers_of_an_item_stay_open(self):
        """They folded up again as soon as you copied another item."""
        mod = {"lines": ["+12(11-15)% to Fire Resistance"], "info": {"fits": True, "best": 7, "tier": 7, "of": 8, "best_text": ""}}
        shown = self.run_page("app.js", ["fold.js:stayOpen", "tiersHtml"], """const openParts = new Set(given[1]), esc = String, G = String, tierSentence = () => '', L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x);
            return tiersHtml(given[0], '4711:tiers').match(/<details[^>]*>/)[0];""", *([{"ilvl": 20, "mods": [mod], "open_affixes": None}, opened] for opened in ([], ["4711:tiers"], ["4712:tiers"])))
        self.assertEqual(["data-open=\"4711:tiers\"" in x for x in shown], [True] * 3)
        self.assertEqual([x.endswith("open>") for x in shown], [False, True, False])

    def test_what_is_drawn_again_remembers_what_you_opened(self):
        for f in sorted(STATIC.glob("*.js")):
            tags = [t for t in re.findall(r"<details[^\n]*?<summary", f.read_text(encoding="utf-8")) if "stayOpen(" not in t]
            with self.subTest(f.name):
                self.assertEqual([re.sub(r'.*?class="([\w -]*).*|.*', r"\1", t).strip() for t in tags], self.WITHOUT.get(f.name, []))


class OneItem(Page):
    def test_what_the_mark_of_a_tier_says(self):
        """“P T3/10” has a sentence behind it, but it never came: the number of the line had the same name as what is known about the modifier."""
        mod = {"kind": "prefix", "tier": 3, "flags": [], "lines": ["+40(35-49) to maximum Life"]}
        known = {"fits": True, "tier": 3, "of": 10, "best": 3, "best_text": "", "next_from": 45}
        two = ["+12(10-15) to Armour", "+9(6-12) to maximum Life"]
        shown = self.run_page("app.js", ["range", "tierSentence", "itemHtml"], r"""
            const esc = String, G = String, gameWord = String, withRange = String, unknownLine = String, rarityClass = () => '', L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x);
            const item = { class: 'Rings', name: 'Doom Hold', ilvl: 40, properties: [], other: [], runes: [], skills: [], flags: [], mods: [given] };
            return itemHtml(item).match(/<span class="tag[^]*?<\/span>/g);""",
            {**mod, "info": known}, {**mod, "info": {**known, "next_from": None}}, {**mod, "info": {**known, "best": 2, "best_text": "+(50-59) to maximum Life"}, "lines": two}, {**mod, "info": {**known, "best": None}}, {**mod, "info": {**known, "fits": False}}, {**mod, "info": None})
        self.assertEqual(shown, [['<span class="tag highest" title="Highest tier for item level 40, T2 needs item level 45">P T3/10</span>'], ['<span class="tag highest" title="Highest tier for item level 40 and overall">P T3/10</span>'],
                                 ['<span class="tag" title="Up to T2 possible: +(50–59) to maximum Life">P T3/10</span>'], ['<span class="tag" title="Tier 3 of 10">P T3/10</span>'], ['<span class="tag">P T3</span>'], ['<span class="tag">P T3</span>']])

    def test_archiving_a_single_item(self):
        """It was “Move all 1 items to the archive?”."""
        question = re.search(r"askYesNo\((L`Move .+?`), L\(", (STATIC / "app.js").read_text(encoding="utf-8"))[1]
        shown = self.run_page("app.js", [], f"""
            const Language = require({json.dumps(str(STATIC / "language.js"))}), fs = require('fs'), [code, n] = given, ids = Array(n).fill(0), L = Language.L;
            const file = l => JSON.parse(fs.readFileSync({json.dumps(str(STATIC / "languages"))} + '/' + l + '.json', 'utf8'));
            Language.activate(code, code === 'en' ? null : file(code), file('de'));
            return {question};""", ["en", 1], ["en", 3], ["de", 1], ["de", 3], ["pt", 1], ["pt", 3], ["ja", 1])
        self.assertEqual(shown, ["Move 1 item to the archive?", "Move 3 items to the archive?", "1 Item ins Archiv verschieben?", "3 Items ins Archiv verschieben?",
                                 "Arquivar 1 item?", "Arquivar 3 itens?", "1個のアイテムをアーカイブに移しますか？"])


class ForScreenReaders(Page):
    TAG = r'<(%s)\b((?:\$\{(?:[^{}`]|`[^`]*`|\{[^{}]*\})*\}|"[^"]*"|\'[^\']*\'|[^>"\'$]|\$)*)>'
    FILES = [*sorted(STATIC.glob("*.js")), STATIC / "index.html"]

    def test_every_field_has_a_name(self):
        """Without a label a screen reader only says “edit field”. The grey example in it is gone as soon as something is typed."""
        nameless = []
        for p in self.FILES:
            code = p.read_text(encoding="utf-8")
            for m in re.finditer(self.TAG % "input|select|textarea", code):
                before = code[max(0, m.start() - 400):m.start()]
                named = re.search(r'aria-label|\btitle="|\bhidden\b', m[2]) or before.rfind("<label") > before.rfind("</label>")
                if not named and not (p.name, m[1]) == ("dialog.js", "input") and "${box}" not in code[m.end():m.end() + 200]:
                    nameless.append((p.name, m[0][:120]))
        self.assertEqual(nameless, [])
        self.assertIn("input.setAttribute('aria-label', text);", (STATIC / "dialog.js").read_text(encoding="utf-8"))

    def test_what_is_chosen_is_not_only_a_colour(self):
        marked = [(p.name, m[0][:120]) for p in self.FILES for m in re.finditer(self.TAG % "button", p.read_text(encoding="utf-8")) if re.search(r"'active'|class=\"active\"", m[2]) and not re.search("aria-(pressed|current)=", m[2])]
        self.assertEqual(marked, [])
        css = (STATIC / "style.css").read_text(encoding="utf-8")
        for box in (".dw-language", ".dw-theme", ".dw-colour"):
            self.assertRegex(css, re.escape(box) + r'\[aria-pressed="true"\][^{}]*::before \{ content: "✓')


class Dates(Page):
    def test_another_year_and_no_time(self):
        """“5 Dec 10:00” could be any year, and a date alone had a space behind it as if something was missing."""
        shown = self.run_page("language.js", [], f"""
            const Language = require({json.dumps(str(STATIC / "language.js"))}), fs = require('fs'), file = l => JSON.parse(fs.readFileSync({json.dumps(str(STATIC / "languages"))} + '/' + l + '.json', 'utf8'));
            Language.activate(given, given === 'en' ? null : file(given), file('de'));
            const now = new Date().getFullYear(), old = now - 2;
            return [`${{now}}-12-05 10:00:31`, `${{old}}-12-05 10:00:31`, `${{now}}-12-05`, `${{old}}-12-05`, '', null, 'before'].map(Language.shortTime)
              .concat(['05.12. 10:00', `05.12.${{now}} 10:00`, `05.12.${{old}} 10:00`].map(x => Language.LS('pasted image from ' + x))).map(x => x.replace(old, 'OLD').replace(old + 543, 'OLD'));""", "en", "de", "ja")
        self.assertEqual(shown, [["5 Dec 10:00", "5 Dec OLD 10:00", "5 Dec", "5 Dec OLD", "", "", "before", "pasted image from 5 Dec 10:00", "pasted image from 5 Dec 10:00", "pasted image from 5 Dec OLD 10:00"],
                                 ["05.12. 10:00", "05.12.OLD 10:00", "05.12.", "05.12.OLD", "", "", "before", "eingefügtes Bild vom 05.12. 10:00", "eingefügtes Bild vom 05.12. 10:00", "eingefügtes Bild vom 05.12.OLD 10:00"],
                                 ["12月5日 10:00", "OLD年12月5日 10:00", "12月5日", "OLD年12月5日", "", "", "before", *[f"{d}12月5日 10:00に貼り付けた画像" for d in ("", "", "OLD年")]]])


class Acts(Page):
    def test_the_number_stands_where_the_language_wants_it(self):
        """In Chinese it was “章節 3” for the targets of the guide, the quests and the setup. The game writes 第 3 章."""
        shown = self.run_page("character.js", ["actName", "guideAct", "build-file.js:buildTargetName"], f"""
            const Language = require({json.dumps(str(STATIC / "language.js"))}), fs = require('fs'), L = Language.L, esc = String, BUILD_TARGETS = () => [];
            const file = l => JSON.parse(fs.readFileSync({json.dumps(str(STATIC / "languages"))} + '/' + l + '.json', 'utf8'));
            Language.activate(given, given === 'en' ? null : file(given), file('de'));
            return [actName(3), guideAct({{ act: '3' }}), buildTargetName('2,3')];""", "en", "de", "ja", "zh")
        self.assertEqual(shown, [["Act 3", "Act 3", "Act 2, Act 3"], ["Akt 3", "Akt 3", "Akt 2, Akt 3"], ["アクト3", "アクト3", "アクト2, アクト3"], ["第 3 章", "第 3 章", "第 2 章, 第 3 章"]])
        self.assertEqual([p.name for p in STATIC.glob("*.js") if "L('Act ')" in p.read_text(encoding="utf-8")], [])  # the word alone, with the number behind it

    def test_one_of_something(self):
        """The small window said “1 items” and “1 Items”, and the other lists did the same with one skill, slot, point or map."""
        words = f"""
            const Language = require({json.dumps(str(STATIC / "language.js"))}), fs = require('fs'), {{ L, LS }} = Language, esc = String;
            const file = l => JSON.parse(fs.readFileSync({json.dumps(str(STATIC / "languages"))} + '/' + l + '.json', 'utf8'));
            Language.activate(given[0], given[0] === 'en' ? null : file(given[0]), file('de'));"""
        cases = [[lang, n] for lang in ("en", "de", "es", "fr", "pt", "ru") for n in (1, 2)]
        small = self.run_page("tracker.html", ["render", "mmss", "mapSeconds"], words + """
            const box = {}, data = { here: [], rest: [], map: { name: '-', level: 1, seconds_now: 0, deaths: given[1], items: given[1] } }, reportHeight = () => {}, document = { getElementById: id => box[id] ??= {} };
            render();
            return box.list.innerHTML.replace(/<[^>]+>/g, '').split(' · ').slice(-2).join(' · ');""", *cases)
        self.assertEqual(small, ["1 death · 1 item", "2 deaths · 2 items", "1 Tod · 1 Item", "2 Tode · 2 Items", "1 muerte · objetos: 1", "2 muertes · objetos: 2", "1 mort · objets\u00a0: 1", "2 morts · objets\u00a0: 2",
                                 "1 morte · itens: 1", "2 mortes · itens: 2", "смерти: 1 · предметы: 1", "смерти: 2 · предметы: 2"])
        death = self.run_page("death.js", ["deathHow"], words + "const fmt = String; return deathHow({ damage: 900, seconds: given[1], hits: 3, pool: 1000 }).replace(/<[^>]+>/g, '').trim();", *cases[:10])
        self.assertEqual(death, ["900 damage in 1 second, 3 hits.", "900 damage in 2 seconds, 3 hits.", "900 Schaden in 1 Sekunde, 3 Treffer.", "900 Schaden in 2 Sekunden, 3 Treffer.", "900 de daño en 1 segundo, 3 golpes.",
                                 "900 de daño en 2 segundos, 3 golpes.", "900 dégâts en 1 seconde, 3 coups.", "900 dégâts en 2 secondes, 3 coups.", "900 de dano em 1 segundo, 3 golpes.", "900 de dano em 2 segundos, 3 golpes."])

    def test_the_endgame_is_not_act_7(self):
        """The campaign has six acts. In the last one the loot said “In Act 7”, and after it the small window was called “Act Endgame”, in Chinese “第 終局 章”."""
        words = f"""
            const Language = require({json.dumps(str(STATIC / "language.js"))}), fs = require('fs'), L = Language.L, esc = String;
            const file = l => JSON.parse(fs.readFileSync({json.dumps(str(STATIC / "languages"))} + '/' + l + '.json', 'utf8'));
            Language.activate(given[0], given[0] === 'en' ? null : file(given[0]), file('de'));"""
        cases = [[lang, act] for lang in ("en", "de", "zh") for act in (5, 6, 7)]
        title = self.run_page("tracker.html", ["render"], words + """
            const box = {}, data = { here: [], rest: [], act: given[1] }, reportHeight = () => {}, document = { getElementById: id => box[id] ??= {} };
            render();
            return box.title.innerHTML.replace(/<[^>]+>/g, '');""", *cases)
        self.assertEqual(title, ["Quest rewards · Act 5", "Quest rewards · Act 6", "Quest rewards · Endgame", "Quest-Belohnungen · Akt 5", "Quest-Belohnungen · Akt 6", "Quest-Belohnungen · Endgame",
                                 "任務獎勵 · 第 5 章", "任務獎勵 · 第 6 章", "任務獎勵 · 終局"])
        row = self.run_page("loot.js", ["allNumbers", "character.js:actName"], words + """
            const S = { calculated: { act: given[1] } }, ELEM = { fire: '-' }, stayOpen = () => '', pobHtml = stayOpen;
            return allNumbers({ deltas: [], resi: [{ act: given[1] + 1, element: 'fire', before: 75, after: 62 }] }, '').match(/quiet small">(.*?)</)[1];""", *(c for c in cases if c[1] < 7))
        self.assertEqual(row, [f"{act}: - 75 → 62" for act in ("Act 6", "Endgame", "Akt 6", "Endgame", "第 6 章", "終局")])


class Quests(Page):
    def test_every_reward_in_every_language(self):
        """“Delirium Drop” and “Grants a Passive Skill Point” were English everywhere, no page of the game has them. The rest of a reward comes from the game."""
        template = json.loads((STATIC.parent / "templates" / "quests.json").read_text(encoding="utf-8"))
        self.assertTrue({"Grants a Passive Skill Point", "Two Weapon Set Passive Skill Points, Skill Gem(Lv 13), Delirium Drop"} <= {q["reward"] for q in template})
        codes = sorted(p.stem for p in (STATIC / "languages").glob("*.json"))
        shown = self.run_page("campaign.js", ["rewardText"], f"""
            const Language = require({json.dumps(str(STATIC / "language.js"))}), fs = require('fs'), LS = Language.LS, G = x => (x || '').replace('Skill Gem(Lv 13)', 'GEM');
            const file = l => JSON.parse(fs.readFileSync({json.dumps(str(STATIC / "languages"))} + '/' + l + '.json', 'utf8'));
            Language.activate(given, given === 'en' ? null : file(given), file('de'));
            return ['Two Weapon Set Passive Skill Points, Skill Gem(Lv 13), Delirium Drop', 'Grants a Passive Skill Point', '+10% Cold, 2 ascendancy points', null].map(rewardText);""", "en", *codes)
        self.assertEqual(shown[0], ["Two Weapon Set Passive Skill Points, GEM, Delirium Drop", "Grants a Passive Skill Point", "+10% Cold, 2 ascendancy points", ""])
        self.assertEqual(shown[1 + codes.index("de")], ["Two Weapon Set Passive Skill Points, GEM, Delirium-Beute", "Gibt einen Passivpunkt", "+10 % Kälte, 2 Aszendenz-Punkte", ""])
        for code, (several, point, two, _) in zip(codes, shown[1:]):
            with self.subTest(code):
                self.assertTrue(several.startswith("Two Weapon Set Passive Skill Points, GEM, ") and not several.endswith("Delirium Drop"), several)
                self.assertNotIn("Passive Skill Point", point)
                self.assertNotIn("ascendancy points", two)
        for option in (False, True):
            row = self.run_page("tracker.html", ["rewardText"], f"""
                const Language = require({json.dumps(str(STATIC / "language.js"))}), fs = require('fs'), {{ L, LS }} = Language, esc = String;
                const file = l => JSON.parse(fs.readFileSync({json.dumps(str(STATIC / "languages"))} + '/' + l + '.json', 'utf8'));
                Language.activate('de', file('de'), file('de'));
                const row = eval(`(${{code.match(/^const row = ([^]*?);$/m)[1]}})`);
                return row({{ id: 'x', name: 'X', reward: given ? '' : 'GEM, Delirium Drop', options: given ? ['GEM, Delirium Drop', '+10% Cold'] : null }}, true).match(/reward">(.*?)</)[1];""", option)
            self.assertEqual(row, ["GEM, Delirium-Beute" + (" / +10 % Kälte" if option else "")])

    def test_a_reward_can_be_named_later(self):
        """A quest you had only ticked off stood there without its reward. To name it you had to take the tick away and set it again."""
        shown = self.run_page("campaign.js", ["renderQuests"], """
            const box = { contains: () => false }, $ = () => box, renderQuestLog = () => {}, ALL_QUESTS = null, G = String, LS = String, esc = String, rewardText = String, actName = String, iconImg = String;
            const L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), document = {};
            renderQuests.open = new Map(); renderQuests.all = new Set();
            const quest = { id: 'tasalio', act: 4, name: "Tasalio's Test", area: '', reward: given.pick || 'a choice', ...given };
            const S = { char: { quests: [quest] }, calculated: { act: 4 }, status: {}, quest_choices: { tasalio: [{ key: 'int', reward: 'INT' }, { key: 'cold', reward: 'COLD' }] } };
            renderQuests();
            const row = box.innerHTML.match(/<label[^]*(?=<.div><.details>)/)[0], words = x => x.replace(/<[^>]+>/g, '').replace(/\\s+/g, ' ').trim(), [label, below] = row.split('</label>');
            return [/<input[^>]*checked/.test(row), /class="done"/.test(row), words(label).split(' · ')[1] || '', words(below), (row.match(/data-pick/g) || []).length];""",
                              {"done": False}, {"done": False, "guide": "int"}, {"done": True}, {"done": True, "pick": "int"})
        self.assertEqual(shown, [[False, False, "choose one:", "INTCOLDYour guide does not say which one. Ask AI", 2], [False, False, "choose one:", "★ INTCOLD", 2],
                                 [True, False, "", "Which reward did you take?INTCOLD", 2], [True, True, "int", "", 0]], "a click on the label is a click on the tick, so the question is not in it")

    def test_a_tick_that_is_not_saved(self):
        """It stayed, so the quest seemed to be done until the next start of the app. With the app closed the whole list was gone instead."""
        shown = self.run_page("campaign.js", ["app.js:saveChar", "loadAllQuests"], self.LISTENER + r"""
            const out = [], S = {}, poll = () => {}, renderQuests = () => out.push(ALL_QUESTS ? ALL_QUESTS.done.join() : 'no list'), showMessage = t => out.push(t); let ALL_QUESTS = { list: [], done: ['lost-lute'] };
            const api = async (_, d) => { if (!d) throw new Error('Failed to fetch'); if (given.includes(Object.keys(d.side_quests)[0])) throw new Error('No space left'); };
            const click = (side, checked) => listener('#quests', 'change')({ target: { dataset: { side }, checked, blur() {} } });
            return Promise.all([click('finn', true), click('lost-lute', false)]).then(() => out);""", [], ["finn"], ["finn", "lost-lute"])
        self.assertEqual(shown, [["lost-lute,finn", "finn"], ["lost-lute,finn", "finn", "No space left", ""], ["lost-lute,finn", "finn", "No space left", "No space left", "", "lost-lute"]])

    def test_the_tick_of_a_reward_that_is_not_saved(self):
        """With the app closed it stayed, because the list was only drawn again with a new state of the app."""
        shown = self.run_page("campaign.js", ["app.js:saveChar"], self.LISTENER + r"""
            const out = [], S = { char: { quests: [{ id: 'blackjaw' }, { id: 'venom' }] }, quest_choices: { venom: [{ key: 'str', reward: '+5 Strength' }] } }, poll = () => {}, renderQuests = () => out.push('as saved');
            const esc = x => x, L = x => `${x}`, rewardText = x => x, showMessage = t => out.push(t), runDialog = async () => 'str', api = async (_, d) => { if (given) throw new Error(given); out.push(d); };
            const click = quest => listener('#quests', 'change')({ target: { dataset: { quest }, checked: true, blur() {} } });
            return click('blackjaw').then(() => click('venom')).then(() => out);""", "", "Failed to fetch")
        self.assertEqual(shown, [[{"quests": {"blackjaw": True}}, {"picks": {"venom": "str"}}], ["Failed to fetch", "as saved", "Failed to fetch", "as saved"]])
        shown = self.run_page("tracker.html", [], self.LISTENER + r"""
            const out = [], box = { dataset: { id: 'beira' }, checked: true }, data = {}, load = () => out.push('load');
            const post = async (_, d) => { out.push(d.quests.beira); if (given === 'gone') throw new Error('Failed to fetch'); return given ? { error: given } : { ok: true }; };
            return listener('#list', 'change')({ target: { closest: () => box } }).then(() => [...out, box.checked]);""", "", "No space left", "gone")
        self.assertEqual(shown, [[True, "load", True], [True, "load", False], [True, "load", False]])
        shown = self.run_page("endgame.js", ["loadEndgame", "app.js:newest", "app.js:justSaved"], self.LISTENER + r"""
            let ENDGAME = { done: false }; const out = [], renderEndgame = () => out.push(ENDGAME.done), showMessage = t => out.push(t, box.checked), box = { dataset: { id: 'a1' }, checked: true };
            const api = async (_, d) => { if (given) throw new Error(given); return { done: d.done }; };
            return listener('#eg-list', 'change')({ target: { closest: () => box } }).then(() => out);""", "", "No space left")
        self.assertEqual(shown, [[True], ["No space left", False]], "a point of the checklist for maps")


class Advisor(Page):
    def test_every_answer_is_among_the_earlier_ones(self):
        """“× closes the answer. You still find it in the Advisor.” The one of “Re-check everything” was only there after opening the tab again."""
        done = self.run_page("app.js", [], r"""
            const out = [], $ = x => ({ value: 'What now?', id: x }), L = x => x, askAi = async (_, path) => { await null; out.push(path); }, loadAdvisor = () => out.push('earlier answers');
            const click = eval(code.match(new RegExp(`\\$\\('${given}'\\)\\.addEventListener\\('click', ([^]*?)\\);\\n\\$\\(`))[1]);
            return click({ target: {} }).then(() => out);""", "#question-send", "#overall-advisor")
        self.assertEqual(done, [["/api/ai/question", "earlier answers"], ["/api/ai/overall", "earlier answers"]])

    def test_the_list_of_models_is_not_asked_for_with_every_page(self):
        """Every page that loaded asked the provider. Now the last list is there at once, and a new one comes in the background at most once a day."""
        done = self.run_page("ai.js", ["knownAiModels", "loadAiModels"], r"""
            const [provider, kept, renew, answer, writing] = given, asked = [], TOUR = false, AI = { models: {}, asking: {}, shown: provider.id }, document = { activeElement: 1 }, $ = () => ({ contains: () => !!writing });
            let drawn = [], said = []; const renderAi = () => drawn.push((AI.models[AI.shown] || []).map(m => m.id).join()), aiMessage = x => said.push(x);
            const api = async (_, d) => { asked.push(d.known ? 'kept' : 'provider'); if (d.known) return { models: kept.map(id => ({ id })), renew }; if (!answer) throw new Error('no answer'); return { models: answer.map(id => ({ id })) }; };
            return Promise.all([knownAiModels(provider), knownAiModels(provider)]).then(() => [asked, drawn, said, (AI.models[provider.id] || []).map(m => m.id).join()]);""",
            [{"id": "claude", "subscription": {}}, ["a"], False, ["a", "b"]], [{"id": "claude", "subscription": {}}, ["a"], True, ["a", "b"]], [{"id": "claude", "subscription": {}}, ["a"], True, None],
            [{"id": "claude", "subscription": {}}, [], True, ["a"]], [{"id": "claude", "subscription": {}}, [], True, None], [{"id": "own"}, [], True, ["a"]], [{"id": "own"}, ["a"], True, ["b"], True], [{"id": "own"}, ["a"], True, ["a"]])
        self.assertEqual(done, [[["kept"], ["a"], [], "a"], [["kept", "provider"], ["a", "a,b"], [], "a,b"], [["kept", "provider"], ["a"], [], "a"], [["kept", "provider"], ["a"], [], "a"],
                                [["kept", "provider"], [], ["no answer"], ""], [["kept"], [], [], ""], [["kept", "provider"], ["a"], [], "b"], [["kept", "provider"], ["a"], [], "a"]])

    def test_a_model_that_has_been_downloaded(self):
        """The list of the models on this PC was loaded when the download began. At its end the new one was missing: “please choose” instead of its name, and the button to download it was still there. So was “The download is running”."""
        done = self.run_page("ai.js", ["aiState"], r"""
            const boxes = {}, $ = n => boxes[n] ??= { setAttribute() {} }, L = x => `${x}`, LS = x => x, esc = x => x, aiLocalText = () => '', document = { documentElement: { classList: { toggle: (_, on) => on } } };
            const AI = { models: { ollama: ['a small one'] }, wasRunning: false, off: false }, lists = [], loadAi = () => lists.push(AI.models.ollama); let said = 'The download is running'; const aiMessage = x => { said = x; };
            for (const progress of given) aiState({ name: 'x', provider: 'Ollama', progress });
            return [lists, AI.models.ollama, said];""", [{}, {"running": True, "text": "a big one"}, {"running": True, "text": "a big one"}, {"running": False, "text": "ready"}, {"running": False}], [{}, {}], [{"running": True}])
        self.assertEqual(done, [[[None], None, ""], [[], ["a small one"], "The download is running"], [[], ["a small one"], "The download is running"]])

    def test_ollama_that_has_just_been_installed(self):
        """“Ollama is not installed … Then continue here.” stayed there after you had installed it, and nothing on the page looked again."""
        done = self.run_page("ai.js", ["aiOllama", "aiModelsButton", "loadAi", "app.js:newest"], r"""
            const boxes = {}, $ = n => boxes[n] ??= {}, L = x => `${x}`, LS = x => x, esc = x => x, aiImages = () => '', said = [], aiMessage = x => said.push(x), renderAi = () => { fields = aiOllama({ model: '' }); };
            let fields = '', installed = false, gone = false; const AI = { d: null, models: {}, shown: 'ollama' };
            const api = async () => { if (gone) throw new Error('The app is gone.'); return { provider: 'claude', ollama: { installed, running: false, recommended: [] } }; };
            const click = eval(code.match(/const aiClick = (async e => \{[^]*?\n\});/)[1]), press = () => { const what = fields.match(/data-ai="(\w+)"/)?.[1]; return click({ target: { closest: () => ({ dataset: { ai: what } }) } }).then(() => what); };
            return loadAi().then(async () => { said.length = 0; const first = await press(); gone = true; await press(); gone = false; installed = true; await press(); return [first, said, fields.match(/data-ai="(\w+)"/)[1]]; });""", 1)
        self.assertEqual(done, [["ollama_check", ["One moment", "", "One moment", "The app is gone.", "One moment", ""], "start_ollama"]])

    def test_a_key_that_is_not_saved_yet(self):
        """It was gone as soon as you chose a model or another provider, because the fields were drawn again. The same for the name of a model to download."""
        done = self.run_page("ai.js", ["aiTyped", "renderAi", "aiModelField", "aiModelsButton", "aiOllama", "aiDo"], self.LISTENER + r"""
            const boxes = {}, $ = n => boxes[n] ??= {}, L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), LS = x => x, esc = x => String(x).replace(/"/g, '&quot;'), aiContext = () => '', aiImages = () => '', renderAiTest = () => {}, knownAiModels = () => {}, poll = () => {};
            const window = { LANGUAGE: { code: 'en' } }, redraw = (box, html) => { box.innerHTML = html; }, sent = [], said = [], aiMessage = t => said.push(t), loadAiModels = async () => false; let full = false;
            const provider = (id, kind = 'openai') => ({ id, kind, name: id, model: '', url: '', page: '', missing: 'x' }), AI = { shown: 'own', models: {}, typed: {}, d: { provider: 'claude', context_steps: [], ollama: { running: true, installed: true, recommended: [] }, list: [provider('own'), provider('groq'), provider('ollama', 'ollama')] } };
            const aiProvider = id => AI.d.list.find(x => x.id === id), loadAi = async x => { try { await x; renderAi(); return true; } catch { return false; } };
            const api = async (_, d) => { if (full) throw new Error('No space left'); sent.push(d.action + ' ' + (d.key ?? d.model ?? '')); };
            const field = id => { const m = boxes['#ai-fields'].innerHTML.match(new RegExp(`id="${id}" value="(.*?)"`)); boxes['#' + id] = { value: m?.[1] }; return m?.[1]; };
            const type = (id, value) => listener('#ai-fields', 'input')({ target: { id, value } }), show = id => { AI.shown = id; renderAi(); };
            const click = eval(code.match(/const aiClick = (async e => \{[^]*?\n\});/)[1]), press = what => { field('ai-key'); return click({ target: { closest: () => ({ dataset: { ai: what } }) } }); };
            return (async () => {
                show('own'); type('ai-key', 'se"cret'); type('ai-context', '1'); await listener('#ai-fields', 'change')({ target: { id: 'ai-model', value: 'small' } }); const out = [field('ai-key')];
                show('groq'); out.push(field('ai-key')); show('ollama'); type('ai-ollama-name', 'gemma'); renderAi(); out.push(field('ai-ollama-name')); show('own'); out.push(field('ai-key'), sent.join());
                type('ai-key', 'secret'); renderAi(); full = true; await press('key'); renderAi(); out.push(field('ai-key')); full = false; await press('key'); return [...out, field('ai-key'), sent.at(-1), JSON.stringify(AI.typed)];
            })();""", 1)
        self.assertEqual(done, [["se&quot;cret", "", "gemma", "se&quot;cret", "model small", "secret", "", "key secret", '{"ollama ai-ollama-name":"gemma"}']])

    def test_an_answer_that_comes_late(self):
        """The settings were opened, which asks all programs, and another model was chosen at once. The older answer came last: the model before was shown again, with its result."""
        done = self.run_page("ai.js", ["loadAi", "app.js:newest", "app.js:justSaved"], r"""
            const drawn = [], waiting = [], AI = { d: { provider: 'claude', model: 'a' }, shown: 'claude' }, L = x => x, aiMessage = () => {}, renderAi = () => drawn.push(AI.d.model), api = () => new Promise(done => waiting.push(done));
            const asked = [];
            return (async () => {
                for (const x of given) { asked.push(loadAi(x && { provider: 'claude', model: x })); if (x) await asked.at(-1); }
                for (const n of waiting.keys()) waiting[waiting.length - 1 - n]({ provider: 'claude', model: `answer ${waiting.length - n}` });
                return Promise.all(asked).then(ok => [drawn, AI.d.model, ok.every(x => x)]);
            })();""", [None], [None, "b"], [None, None], ["b", None])
        self.assertEqual(done, [[["answer 1"], "answer 1", True], [["b"], "b", True], [["answer 2"], "answer 2", True], [["b", "answer 1"], "answer 1", True]])

    def test_a_suitability_test_that_fails_at_once(self):
        """Without a connection all six tasks fail before the page asks for the state again. It never saw the test running, and the result of the one before stayed: “6 of 6 passed”."""
        done = self.run_page("ai.js", ["aiState"], r"""
            const boxes = {}, $ = n => boxes[n] ??= { setAttribute() {} }, L = x => `${x}`, LS = x => x, esc = x => x, aiLocalText = () => '', document = { documentElement: { classList: { toggle: (_, on) => on } } };
            const AI = { d: { provider: 'own' }, models: {}, wasRunning: false, off: false }, out = [], loadAi = () => out.push('the result'), aiMessage = () => {}, aiDo = async d => { out.push(d.action); await null; return true; };
            const click = eval(code.match(/const aiClick = (async e => \{[^]*?\n\});/)[1]);
            return click({ target: { closest: () => ({ dataset: { ai: 'test' } }) } }).then(() => { aiState({ progress: { running: false, text: '0 of 6 passed' } }); aiState({ progress: {} }); return out; });""", 1)
        self.assertEqual(done, [["test", "the result"]])

    def test_a_download_that_fails_at_once(self):
        """With a wrong name it failed before the page asked for the state again, and “The download is running” stayed below “Download failed”. But the reason why nothing began has to stay."""
        done = self.run_page("ai.js", ["aiState"], r"""
            const boxes = { '#ai-ollama-name': { value: ' a b ' } }, $ = n => boxes[n] ??= { setAttribute() {} }, L = x => `${x}`, LS = x => x, esc = x => x, aiLocalText = () => '', document = { documentElement: { classList: { toggle: (_, on) => on } } };
            const AI = { d: { provider: 'ollama' }, models: {}, wasRunning: false, off: false }, loadAi = () => {}; let said = '';
            const aiMessage = x => { said = x; }, aiDo = async (_, ok) => { await null; said = given.refused || ok; return !given.refused; };
            const click = eval(code.match(/const aiClick = (async e => \{[^]*?\n\});/)[1]);
            return click({ target: { closest: () => ({ dataset: { ai: given.what } }) } }).then(() => { aiState({ progress: { running: false, error: given.error } }); aiState({ progress: {} }); return said; });""",
            {"what": "pull_ollama", "error": "Download failed"}, {"what": "pull_ollama", "refused": "The model name contains invalid characters."}, {"what": "test", "refused": "A download or test is already running."})
        self.assertEqual(done, ["", "The model name contains invalid characters.", "A download or test is already running."])

    def test_a_goal_that_cannot_be_saved(self):
        """The tick stayed on the page although it was not saved, and a new goal you had typed was gone."""
        done = self.run_page("app.js", [], r"""
            const goalAction = eval(`(${code.match(/async function goalAction\(d\) \{(?:.*\}\n|[^]*?\n\})/)[0]})`);
            const out = [], field = { value: given.typed }, $ = () => field, showMessage = x => out.push(x), renderGoals = () => out.push('drawn: ' + S.goals), S = { goals: 'as before' };
            const api = async () => { if (given.fails) throw new Error('The disk is full.'); return { goals: 'as saved' }; };
            return goalAction(given.d).then(() => [out, field.value]);""",
            {"d": {"action": "done"}, "typed": ""}, {"d": {"action": "done"}, "typed": "", "fails": True},
            {"d": {"action": "new", "text": "Buy boots"}, "typed": "", "fails": True}, {"d": {"action": "new", "text": "Buy boots"}, "typed": "the next one", "fails": True})
        self.assertEqual(done, [[["drawn: as saved"], ""], [["The disk is full.", "drawn: as before"], ""], [["The disk is full.", "drawn: as before"], "Buy boots"], [["The disk is full.", "drawn: as before"], "the next one"]])

    def test_signed_out(self):
        """Every button first says what is missing. Two let you choose a screenshot before, and the others left “No AI is set up yet.” on the page."""
        for file, boxes in (("skills.js", ["#guide-shot"]), ("character.js", ["#gear-shot", "#char-screenshot"]), ("campaign.js", ["#search-ai", "#search-list"]),
                            ("endgame.js", ["#eg-ai", "#eg-search"]), ("app.js", ["#patch-evaluate"])):
            done = self.run_page(file, [], self.LISTENER + r"""
                const out = [], page = { value: 'rings', set innerHTML(x) { out.push(x); } }, $ = () => page, L = x => `${x}`, esc = x => x, SEARCHES = [{ id: 'a', string: '"x"' }];
                const aiReady = async () => { out.push('what is missing'); return false; }, api = async path => { out.push(path); throw new Error('No AI is set up yet.'); };
                const chooseScreenshot = async () => { out.push('a screenshot'); }, showMessage = x => out.push(x), renderSearches = () => out.push('the list');
                const button = { closest: () => button, dataset: { search: 'adapt', id: 'a' } };
                return listener(given, 'click')({ target: button, preventDefault() {} }).then(() => [out, !!button.disabled]);""", *boxes)
            self.assertEqual(done, [[["what is missing"], False]] * len(boxes), file)

    def test_a_picture_pasted_while_signed_out(self):
        """The buttons recommend Ctrl+V, but that went on: “The AI is reading …”, and then only an error without the way to the settings"""
        for file in ("skills.js", "character.js"):
            done = self.run_page(file, [], r"""
                const out = [], $ = () => ({ classList: { contains: () => true } }), S = { ai: {} }, aiReady = async () => { out.push('ready?'); return given; };
                const pastedPicture = () => 'file', pictureData = async f => `the ${f}`, readGuide = d => out.push(d.image), readGear = readGuide;
                let paste;
                const addEventListener = (name, f) => { paste = f; };
                eval(code.match(/^addEventListener\('paste', [^]*?\n\}\);/m)[0]);
                paste({ preventDefault: () => out.push('taken') });
                return new Promise(done => setTimeout(() => done(out), 20));""", True, False)
            self.assertEqual(done, [["taken", "ready?", "the file"], ["taken", "ready?"]], file)


class Titles(Page):
    def test_the_title_of_a_check(self):
        names = "Storm Crown, Old Rag, Pale Coil, Dusk Grip"
        shown = self.run_page("app.js", ["shortTitle"], "return shortTitle(given);", f"Check: {names}", f"Check: {names}, Murky Loop, Grim Loop", f"Check: {names}, Murky Loop · Crafting result: Storm Crown",
                              f"Check kept items: {names}, Murky Loop", f"Check: {names} (+2)", "Question: a, b, c, d, e, f", "Full check", f"Gesamt-Check · Check kept items: {names}, Murky Loop")
        self.assertEqual(shown, [f"Check: {names}", f"Check: {names} (+2)", f"Check: {names} (+1) · Crafting result: Storm Crown", f"Check kept items: {names} (+1)", f"Check: {names} (+2)", "Question: a, b, c, d, e, f", "Full check", "Gesamt-Check"])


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

    def test_lines_of_an_item_in_the_language_of_the_game(self):
        """What Path of Building 2 does not know stood there in English, also if the item next to it was in German."""
        shown = self.run_page("pob-calc.js", ["pobSay", "pobHtml"], """
            const words = { '+5 to Spirit': '+5 zu Wille', 'Belt: no “+5 to Spirit”.': 'Belt: no “+5 zu Wille”.' }, G = t => words[t] ?? t, LS = t => t.replace(/^Belt: no “(.*)”.$/, 'Gürtel ohne „$1“.').replace('the whole item', 'das ganze Item');
            const L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), esc = x => x, pobInfo = {};
            console.log(JSON.stringify([{ unknown: ['+5 to Spirit', 'New line'] }, { unknown: ['the whole item'] }, { problems: ['Belt: no “+5 to Spirit”.'] }].map(p => pobHtml(p).match(/small">(.*?)<.div>/)[1])));""")
        self.assertEqual(shown, ["No numbers: Path of Building 2 does not know this on the item: +5 zu Wille; New line", "No numbers: Path of Building 2 does not know this on the item: das ganze Item", "Gürtel ohne „+5 zu Wille“."])
        for file in ("pob-calc.js", "pob-more.js", "wanted.js"):
            self.assertNotRegex((STATIC / file).read_text(encoding="utf-8"), r"[^y(]\(?LS\([^)]*problems\[0\]", file)

    def test_lines_of_a_passive_in_the_language_of_the_game(self):
        """Above were the values of the passive in the language of the game, below what is not counted in English: half of these lines are on no item. “not everything is counted” had only English lines."""
        shown = self.run_page("pob-more.js", ["asInTree", "pobPartly", "pobIgnored"], """
            const L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), esc = x => x, G = t => ({ E: 'on an item' })[t] ?? t;
            const TREE = { K: { 1: { s: ['A', 'B\\nC'], values: ['a', 'b\\nc'] }, 2: { s: ['D\\nE'], values: ['d e'] } } };
            return [pobPartly(given, ['1', '2']), pobIgnored(given, '1')];""", ["C", "A", "E", "D"], [], ["B\nC", "D\nE"])
        self.assertIn('title="c\na\non an item\nD"', shown[0][0])
        self.assertIn(">Not counted: c; a; on an item; D<", shown[0][1])
        self.assertEqual(shown[1], ["", ""])
        self.assertIn('title="b\nc\nd e"', shown[2][0], "whole values, as in “The numbers do not show”")

    def test_only_one_point(self):
        """Every passive of an ascendancy costs one, and above the way to it stood “Costs 1 ascendancy points”."""
        shown = self.run_page("pob-more.js", ["pointsText", "pointsLeft", "pobNodeText"], """
            const L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), TREE = { K: { 1: { t: 'notable' }, 2: { t: 'notable', f: 1 } }, points: { passive: { left: given } } };
            const pobNodes = new Map([['1', { alone: 1, ignored: [] }]]), pobOneSet = () => '', pobShort = () => ['+1%'], pobIgnored = pobOneSet, pointsFor = way => way.length, pobBestWay = () => ({ way: Array(given).fill('1'), effect: 1 }), treeOf = () => ({});
            const far = pointsLeft('1', ['1', '1', '1', '1']);
            return [pointsText(given, 'ascendancy'), pointsText(given), pobNodeText('1').match(/With[^<]*/)[0], far.match(/You[^.]*/)[0]];""", 1, 3)
        self.assertEqual(shown, [["1 ascendancy point", "1 point", "With the way there, 1 point", "You can only get 1 more point"],
                                 ["3 ascendancy points", "3 points", "With the way there, 3 points", "You can only get 3 more points"]])
        shown = self.run_page("tree.js", [], """
            const L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), info = { later: { amount: given, level: 41 } };
            let next = ''; eval(code.match(/if \\(info\\.later\\) [^]*?`;$/m)[0]);
            return next.replace(/<[^>]*>/g, '');""", 1, 3)
        self.assertEqual(shown, ["According to the guide, one more point follows, from level 41.", "According to the guide, 3 more points follow, the first from level 41."])

    def test_no_minus_in_front_of_nothing(self):
        """The hit changes by less than .05% and only the damage against the enemy by more. The server rounds that to -0.0, and the page wrote “Hit -0%”."""
        shown = self.run_page("pob-calc.js", ["percentSpan", "app.js:fmt"], "const Language = { locale: 'en' }; return percentSpan(given).replace(/<[^>]+>/g, '');", *json.loads("[-0.0, 0.0, -0.1, 0.1, -1234.5]"))
        self.assertEqual(shown, ["0%", "0%", "-0.1%", "+0.1%", "-1,234.5%"])

    def test_a_better_support_wraps(self):
        """Next to a skill there is little room. Only the name and its number stay together, otherwise the text runs over the arrow."""
        shown = self.run_page("pob-more.js", ["pobTotal", "pobBetter"], """
            const L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), esc = x => x, G = esc, percentSpan = x => `+${x}%`, pobSide = e => (e.cost ? [`Mana cost +${e.cost}%`] : []);
            console.log(JSON.stringify([pobBetter([{ name: 'Rapid Casting II', effect: { hit: 3.8, cost: 20 }, replaces: ['Rapid Casting I'], guide: true }]), pobBetter([]),
              pobBetter([{ name: 'Siege', effect: { hit: 2 }, replaces: ['Area I', 'Focus'] }, { name: 'Seal', effect: { hit: 1 }, replaces: [] }])]));""")
        line, nothing, two = shown
        self.assertEqual(re.sub("<[^>]+>", "", line), "Would add damage: Rapid Casting II +3.8% (Mana cost +20%) (instead of Rapid Casting I) ★")
        self.assertIn('<span class="sk-whole">Rapid Casting II +3.8%</span>', line)
        self.assertEqual(nothing, "")
        self.assertEqual(re.sub("<[^>]+>", "", two), "Would add damage: Siege +2% (instead of Area I + Focus) · Seal +1%", "a support can belong to two categories")


    def test_a_free_socket_takes_everything_that_helps(self):
        """What adds less than your weakest support was left out, also with a socket free. And next to a skill without any support nothing was ever suggested."""
        own, others = {"Heft": {"hit": 30}, "Echo": {"hit": 10}}, [{"name": n, "effect": {"hit": hit}, "replaces": gone} for n, hit, gone in (("Seal", 20, []), ("Focus", 6, []), ("Siege", 5, ["Heft"]), ("Trap", .4, []), ("Curse", -5, []))]
        shown = self.run_page("pob-more.js", ["pobTotal"], r"""
            const window = {}, boxes = {}, $ = s => (s === '.sk-better' || s === '.sk-best' || s === '#skills-pob' ? (boxes[s] ??= {}) : s), $$ = () => [], pobNote = () => '', pobBetter = list => list.map(o => o.name);
            const pobPoll = (name, path, tab, show) => show({ pob: { problems: [] }, skills: { s1: { own: given.own, others: given.others } } });
            const SKILLS = { groups: [{ id: 's1', info: { sockets: given.sockets }, supports: Object.keys(given.own) }] };
            eval(code.match(/^window\.pobSkills = [^]*?^}\);/m)[0]); window.pobSkills();
            return [boxes['.sk-better'].innerHTML, boxes['.sk-best'].innerHTML];""", *({"sockets": n, "own": o, "others": others} for n, o in ((2, own), (3, own), (2, {}), (0, {}), (0, own))))
        self.assertEqual(shown[0], [["Seal", "Siege"], ["Seal"]], "all sockets are taken: better than Echo, or in place of Heft")
        self.assertEqual(shown[1], [["Seal", "Focus", "Siege"], ["Seal"]], "a socket is free")
        self.assertEqual(shown[2], [["Seal", "Focus", "Siege"], ["Seal"]], "no support yet")
        self.assertEqual(shown[3:], [shown[2], shown[0]], "a gem from an export code: how many sockets it has is not known. Without a support one is free, otherwise nobody can say")

    def test_half_a_percent_has_a_number(self):
        """From half a percent on the server says that a modifier helps. The page added damage and speed without rounding like the server, so 0.5% had no number and 1.5% was “+1%”."""
        shown = self.run_page("pob-more.js", ["pobTotal"], """
            const sums = [[.5, 0], [1.5, 0], [0, .5], [-.5, 0], [10, 10], [null, 3], [.4, 0]].map(([hit, speed]) => pobTotal({ hit, speed }));
            console.log(JSON.stringify([sums, sums.map(Math.round), pobTotal({ over_time: .5 }), pobTotal(null)]));""")
        self.assertEqual(shown, [[.5, 1.5, .5, -.5, 21, 3, .4], [1, 2, 1, 0, 21, 3, 0], .5, 0])


    def test_what_a_modifier_changes_in_a_few_words(self):
        """The two biggest effects. Damage is one number, or from the smallest to the largest of all skills. The Stun Threshold comes with Life and only stands there alone."""
        shown = self.run_page("wanted.js", self.WORDS, self.HERE + """
            const skill = (name, hit) => ({ name, hit, speed: 0, minion: false }), stun = { key: 'stun', percent: 9 }, fire = { percent: 50 };
            const effects = [{ skills: [skill('A', 10), skill('B', 20)], defence: [], other: [] }, { skills: [], defence: [fire], other: [stun] }, { skills: [], defence: [], other: [stun] },
              { skills: [skill('A', 5)], defence: [fire], other: [{ key: 'mana', percent: 80 }] }, { skills: [skill('A', 30), skill('B', 0)], defence: [], other: [] }];
            console.log(JSON.stringify([...effects.map(e => wantedShort(e, '')), wantedShort(effects[0], 'B')]));""")
        self.assertEqual([re.sub("<[^>]+>", "", x) for x in shown], ["Damage +10–20%", "Largest hits +10%", "Stun Threshold +9%", "Mana +80% · Largest hits +10%", "Damage +0–30%", "Damage +20%"])


    WORDS = ["wantedShort", "wantedNumber", "wantedParts", "app.js:fmt", "pob-calc.js:signSpan", "pob-more.js:pobTotal", "pob-more.js:pobSurvive"]
    HERE = "const L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), LS = x => x, Language = { locale: 'en' };"
    EFFECTS = HERE + """
            const stun = { key: 'stun', percent: 9 };
            const effect = (skill, other = [], hits = 0) => ({ skills: [{ name: 'A', hit: 0, speed: 0, minion: false, ...skill }], defence: [{ percent: hits * 5 }], other });
            """

    def test_everything_that_counts_has_a_word(self):
        """More evasion or another projectile counted as helpful, but the player did not read why: the chance to evade, to deflect and to block and what a skill does besides damage had no words here."""
        shown = self.run_page("wanted.js", self.WORDS, self.EFFECTS + """
            const effects = [effect({}, [{ key: 'evade', points: 2 }]), effect({}, [{ key: 'deflect', points: 1 }, stun]), effect({}, [{ key: 'block', points: 3 }], 1), effect({ projectiles: 1 }), effect({ projectiles: 1, hit: 5 }), effect({ cost: -20 }), effect({ cost: 20, area: 10 }),
              effect({ cost: 20 }), effect({}, [{ key: 'evade', points: -2 }])];
            console.log(JSON.stringify(effects.map(e => wantedShort(e, ''))));""")
        self.assertEqual([re.sub("<[^>]+>", "", x) for x in shown], ["Chance to evade +2%", "Chance to deflect +1%", "Chance to block +3% · Largest hits +1%", "Projectiles +1", "Projectiles +1 · Damage +5%", "Mana cost -20%", "Area +10%", "", ""])

    def test_the_ai_gets_the_same_facts(self):
        """The question only knew damage, the largest hits and a few values. That a modifier changes evading, projectiles or the cost of a skill stood on the page alone."""
        pick, keys = random.Random(30), list(pob_calc.FACTS_CHARACTER)
        number = lambda *numbers: pick.choice((0, *numbers, -pick.choice(numbers)))  # noqa: E731

        def effect():
            skills = [{"name": n, "hit": number(.3, 4.5, 20), "speed": number(5), "over_time": None, "minion": pick.random() < .1, **{k: number(.4, 1, 12.5) for k in pob_calc.FACTS_SKILL if pick.random() < .3}} for n in "AB"[:pick.randint(0, 2)]]
            other = [{"key": k, "points" if pob_calc.FACTS_CHARACTER[k][1] == " points" else "percent": number(.4, 2, 30), **({"of_life": number(.1, 2)} if k == "life_regen" else {})} for k in pick.sample(keys, pick.randint(0, 3))]
            return {"skills": skills, "defence": [{"percent": number(.5, 3, 30)} for _ in range(5)], "other": other}
        effects = [effect() for _ in range(400)]
        shown = self.run_page("wanted.js", self.WORDS, self.HERE + f"""
            const short = parts => parts.map(p => [p.key, p.low + 0, p.high + 0]);
            console.log(JSON.stringify({json.dumps(effects)}.map(e => [short(wantedParts(e, '')), short(wantedParts(e, '', -1))])));""")
        for e, there in zip(effects, shown):
            self.assertEqual([[[p["key"], p["low"], p["high"]] for p in wanted.changes(e, sign)] for sign in (1, -1)], there, e)

    def test_the_number_the_list_is_sorted_by(self):
        """With “Largest hits you survive” or one skill chosen, more evasion and another projectile could push it out: the list looked like it had no order."""
        shown = self.run_page("wanted.js", self.WORDS, self.EFFECTS + """
            const some = effect({ hit: 3, projectiles: 1 }, [{ key: 'evade', points: 5 }, { key: 'deflect', points: 3 }], 1.2), two = { ...some, skills: [...some.skills, { name: 'B', hit: -5, speed: 0, minion: false }] };
            console.log(JSON.stringify([...['', 'A', 'survive'].map(c => wantedShort(some, c)), ...['', 'B', 'survive'].map(c => wantedShort(two, c))]));""")
        self.assertEqual([re.sub("<[^>]+>", "", x) for x in shown], ["Projectiles +1 · Chance to evade +5%", "Damage +3% · Projectiles +1", "Largest hits +1% · Projectiles +1",
                                                                      "Projectiles +1 · Chance to evade +5%", "Chance to evade +5% · Chance to deflect +3%", "Largest hits +1% · Projectiles +1"])

    def test_whatever_helps_has_a_number(self):
        """The server counts small effects together and rounds once. So “helps” stood there without a word. If one skill gains and another one loses, it was “+-5–30%”."""
        shown = self.run_page("wanted.js", self.WORDS, self.EFFECTS + """
            const uneven = { ...effect({}), defence: [.5, .5, .4, .5, .4].map(percent => ({ percent })) }, both = { ...effect({ hit: 30 }) };
            both.skills = [...both.skills, { name: 'B', hit: -5, speed: 0, minion: false }];
            console.log(JSON.stringify([uneven, effect({ hit: .3 }, [{ key: 'evade', points: .2 }], .2), effect({ projectiles: .4 }), both, effect({ hit: .4 }), effect({ hit: .1 }, [stun]),
              effect({ hit: .2, area: .2 }, [], .22), effect({}, [{ key: 'evade', points: .4 }], .18), effect({ hit: .2 }, [], .22)].map(e => wantedShort(e, ''))));""")
        self.assertEqual([re.sub("<[^>]+>", "", x) for x in shown], ["Largest hits +1%", "Damage +0.3%", "Projectiles +0.4", "Damage -5% – +30%", "", "Stun Threshold +9%", "Largest hits +0.2%", "Chance to evade +0.4%", ""],
                         "0.46 is 0.5 for the server, 0.42 is not")

    def test_all_tiers_in_one_line(self):
        """The chance next to it is the one of all tiers together, but “Area +40%” was only the best of them."""
        shown = self.run_page("craft.js", ["craftMod", *(n if ":" in n else f"wanted.js:{n}" for n in self.WORDS)], self.EFFECTS + """
            const craftChance = () => '', craftText = x => x, craftBetter = () => '', stayOpen = () => '', tiers = (...e) => ({ kind: 'suffix', span: 'x', value: 5, tiers: e.map((effect, n) => ({ tier: n + 1, text: 'x', value: 5, effect })) });
            console.log(JSON.stringify([tiers(effect({ area: 40 }), effect({ area: 20 }), effect({ area: 10 })), tiers(effect({ cost: -20 }), effect({ cost: -10 })), tiers(effect({ hit: 20 }), effect({ hit: 5 })), tiers(effect({ projectiles: 2 }), effect({ projectiles: 1 }))]
              .map(m => craftMod(m, { do: 'exalt', orbs: [] }, {}).split('</summary>')[0])));""")
        self.assertEqual([re.sub("<[^>]+>", "", x) for x in shown], ["xArea +10–40%", "xMana cost -10–20%", "xDamage +5–20%", "xProjectiles +1–2"])

    def test_what_goes_with_a_modifier(self):
        """The largest loss. It was “Damage 0%” or “Damage -0%” for everything that is neither damage nor a hit nor Mana, also if nothing gets worse."""
        shown = self.run_page("craft.js", ["wantedLoss", "craftLoss", *(n if ":" in n else f"wanted.js:{n}" for n in self.WORDS)], self.EFFECTS + """
            const lost = (value, e) => craftLoss({ value, effect: e });
            console.log(JSON.stringify([lost(-9, effect({ hit: -9 }, [], -4)), lost(-9, effect({ hit: -4 }, [], -9)), lost(-.5, effect({ hit: -.5 })), lost(-1.4, effect({}, [{ key: 'evade', points: -2 }])), lost(-10, effect({ projectiles: -1 })), lost(-5, effect({ cost: 20 })),
              lost(-6, effect({ hit: -1 }, [{ key: 'mana', percent: -40 }])), lost(-6, effect({}, [{ key: 'mana', percent: -40 }])), lost(4, effect({}, [{ key: 'mana', percent: 20 }])), lost(-.4, effect({ hit: -.4 })), craftLoss({ value: null, effect: null })]));""")
        self.assertEqual([re.sub("<[^>]+>", "", x) for x in shown], [" (Damage -9%)", " (Largest hits -9%)", " (Damage -1%)", " (Chance to evade -2%)", " (Projectiles -1)", " (Mana cost +20%)", " (Damage -1%)", " (Mana -40%)", "", "", ""])


    def test_what_is_missing_most(self):
        """The line of a slot is about everything you wear, the list below it about a new item. If both begin with the same modifier, it stands there once."""
        shown = self.run_page("wanted.js", ["drawWanted"], r"""
            const box = {}, $ = () => box, redraw = (b, html) => { b.innerHTML = html; }, L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), LS = L, G = x => x, esc = x => x, stayOpen = () => '', pobNote = () => '', gameWord = G;
            const wantedChoice = () => '', wantedText = G, wantedShort = e => e, row = (text, value, taken) => ({ text, value: { '': value }, effect: 'list', taken });
            const rows = [row('Fire', 9), row('Life', 8, true), row('A', 7), row('B', 6), row('C', 5), row('D', 4), row('Cast Speed', 3)];
            return [0, 6, null].map(n => {
              global.WANTED = { pob: { problems: [] }, skills: [], level: 40, slots: [{ slot: 'ring1', label: 'Ring 1', item: 'Loop', rows, own: { '': 5 }, best: { '': 20 }, first: { '': n === null ? null : { row: n, effect: 'on top' } } }] };
              drawWanted();
              const html = box.innerHTML, texts = [...html.matchAll(/<div class="want-row[^>]*><span>(.*?)<\/span><span/g)].map(m => m[1]);
              return [/class="want want-same"/.test(html), html.match(/class="want-first">(.*?)<\/summary>/s)[1].replace(/<[^>]+>/g, ' ').trim().replace(/ +/g, ' '), texts.length, texts.at(-1)];
            });""", 1)[0]
        self.assertEqual(shown, [[True, "Fire on top", 6, "D"], [False, "Cast Speed on top", 7, "Cast Speed"], [False, "Nothing else would help noticeably", 6, "D"]])

    def test_where_the_order_comes_from(self):
        """How much a larger hit you survive is worth in damage has no source, so the page must not look as if it had one. For a single skill the order is its damage."""
        shown = self.run_page("wanted.js", ["drawWanted"], r"""
            const box = {}, $ = () => box, redraw = (b, html) => { b.innerHTML = html; }, L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), LS = L, G = x => x, esc = x => x, stayOpen = () => '', pobNote = () => '', gameWord = G;
            const wantedText = G, wantedShort = e => e, rows = [{ text: 'Fire', value: { '': 9, survive: 9 }, effect: '' }];
            return ['', 'survive'].map(c => {
              global.wantedChoice = () => c;
              global.WANTED = { pob: { problems: [] }, skills: [], level: 40, slots: [{ slot: 'ring1', label: 'Ring 1', item: 'Loop', rows, own: { [c]: 5 }, best: { [c]: 20 }, first: { [c]: null } }] };
              drawWanted();
              return [/<select[^>]*order is an estimate of the app/, /want-intro[^>]*order is an estimate of the app/].map(x => x.test(box.innerHTML));
            });""", 1)[0]
        self.assertEqual(shown, [[True, True], [True, False]])


class Chances(Page):
    def test_from_at_least_to_at_most(self):
        shown = self.run_page("craft.js", ["craftChance"], """
            const fmt = n => String(Math.round(n * 10) / 10);
            console.log(JSON.stringify([null, [0, 0], [1, 1], [.544, .5441], [.0234, .0234], [.0996, .2], [.101, .202], [.0002, .0003], [.9962, .9962], [.996, 1], [.99995, .99996], [.994, .994], [.9999999999999998, 1]].map(craftChance)));""")
        self.assertEqual(shown, ["", "0%", "100%", "54%", "2.3%", "10–20%", "10–20%", "<0.1%", "99.6%", "99.6–100%", "99.9%", "99%", "100%"], "only what is certain is called 100%")

    def test_the_worst_loss_is_only_named_when_it_is_known(self):
        """There are no numbers without Path of Building 2, while it is calculating and for another kind of weapon. The first modifier of the item was called the worst case then."""
        shown = self.run_page("craft.js", ["CRAFT_WORST", "craftWorst", "craftLoss"], """
            const L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), G = x => x, withRange = x => x, wantedLoss = e => e;
            const life = { text: 'Life', effect: 'Largest hits -9%', value: -9 }, rarity = { text: 'Rarity', effect: 'none', value: 0 }, bare = m => ({ text: m.text });
            const say = (step, ...loses) => craftWorst({ do: step, sort: 'loses', loses }, loses).replace(/<[^>]+>/g, '');
            console.log(JSON.stringify([...['chaos', 'desecrate', 'perfect', 'annul'].map(s => [say(s, life, rarity), say(s, bare(rarity), bare(life)), say(s, life, bare(rarity)), say(s, bare(life))]), say('fracture')]));""")
        both, one = "Worst case: you lose Life (Largest hits -9%)", "Worst case: you lose Life"
        for (known, without, some, only), end in zip(shown[:4], (" and get a modifier that does not help you.",) * 2 + (".",) * 2):
            self.assertEqual((known, without, some, only), (both + end, "", "", one + end))
        self.assertEqual(shown[4], "Worst case: the wrong modifier stays for good.")


class Holidays(Page):
    # The whole file in a page that only counts. “tick” is the next picture, “later” what waits for its time
    PAGE = r"""
        const heard = {}, listen = (n, f) => { (heard[n] ??= []).push(f); }, fire = n => heard[n].forEach(f => f()), waiting = new Map(), html = { dataset: {}, style: { setProperty(k, v) { this[k] = v; }, removeProperty(k) { delete this[k]; } } };
        const canvases = [], frames = new Map(); let ids = 0, clock = 0, design = { theme: 'modern', holidays: true }, focus = true, calm = false, minute;
        const drawn = { calls: 0, bad: 0 }, context = new Proxy({}, { set: () => true, get: (_, k) => (...x) => { drawn.calls++; if (x.some(v => typeof v === 'number' && !Number.isFinite(v))) drawn.bad++; return k === 'createRadialGradient' ? { addColorStop() {} } : undefined; } });
        class Now extends Date { constructor(...x) { super(...(x.length ? x : [Now.at])); } } Now.at = new Date(2027, 11, 24, 12).getTime();
        const page = { readDesign: () => design, window: { devicePixelRatio: 1, addEventListener: listen }, location: { search: given?.search || '' }, innerWidth: 1300, innerHeight: 800, Date: Now, performance: { now: () => clock },
            document: { hidden: false, hasFocus: () => focus, addEventListener: listen, documentElement: html, querySelector: () => null, body: { prepend: x => canvases.push(x) },
                createElement: () => ({ setAttribute() {}, getContext: () => context, classes: new Set(), classList: { toggle(n, on) { this.on = on; } }, remove() { canvases.splice(canvases.indexOf(this), 1); } }) },
            matchMedia: () => ({ matches: calm }), requestAnimationFrame: f => { frames.set(++ids, f); return ids; }, cancelAnimationFrame: i => frames.delete(i), setInterval: f => { minute = f; },
            setTimeout: f => { waiting.set(++ids, f); return ids; }, clearTimeout: i => waiting.delete(i) };
        const start = () => new Function(...Object.keys(page), code + '\nreturn { easterSunday, holidayOn, HOLIDAYS, Holiday };')(...Object.values(page));
        const tick = (n = 1) => { for (; n--;) { clock += 34; const now = [...frames.values()]; frames.clear(); now.forEach(f => f(clock)); } }, later = () => { const now = [...waiting.values()]; waiting.clear(); now.forEach(f => f()); };
        """

    def test_easter(self):
        sundays = {2024: "3-31", 2025: "4-20", 2026: "4-5", 2027: "3-28", 2028: "4-16", 2029: "4-1", 2030: "4-21", 2038: "4-25", 2049: "4-18", 2285: "3-22"}
        self.assertEqual(self.run_page("holidays.js", [], self.PAGE + "const d = start().easterSunday(given.year); return `${d.getMonth() + 1}-${d.getDate()}`;", *({"year": y} for y in sundays)), list(sundays.values()))

    def test_the_days(self):
        days = {"2027-12-23": None, "2027-12-24": "christmas", "2027-12-26": "christmas", "2027-12-27": None, "2027-12-30": None, "2027-12-31": "newyear", "2028-01-01": "newyear", "2028-01-02": None,
                "2027-03-25": None, "2027-03-26": "easter", "2027-03-29": "easter", "2027-03-30": None, "2028-04-17": "easter",
                "2027-10-30": None, "2027-10-31": "halloween", "2027-11-01": None, "2027-12-05": None, "2027-12-06": "nicholas", "2027-12-07": None}
        shown = self.run_page("holidays.js", [], self.PAGE + "const [y, m, d] = given.day.split('-').map(Number), { holidayOn } = start(); return [0, 23].map(h => holidayOn(new Date(y, m - 1, d, h, 59))?.id ?? null);", *({"day": d} for d in days))
        self.assertEqual(shown, [[x, x] for x in days.values()])

    def test_every_effect_can_be_drawn_for_a_long_time(self):
        """Ten minutes: nothing without a place, and it does not get more and more."""
        shown = self.run_page("holidays.js", [], self.PAGE + """start(); tick(600); const first = drawn.calls; tick(17000); const before = drawn.calls; tick(600);
            return [html.dataset.holiday, first > 0, drawn.bad, drawn.calls - before < first * 3];""", *({"search": f"?holiday={x}"} for x in ("newyear", "christmas", "easter", "halloween", "nicholas")))
        self.assertEqual(shown, [[x, True, 0, True] for x in ("newyear", "christmas", "easter", "halloween", "nicholas")])

    def test_only_while_the_app_is_in_front(self):
        """On top of the game it must not cost anything."""
        shown = self.run_page("holidays.js", [], self.PAGE + """start(); const out = [], look = () => out.push([frames.size, canvases[0].classList.on]);
            tick(3); look(); focus = false; fire('blur'); tick(); look(); later(); tick(); look(); focus = true; fire('focus'); tick(); look(); page.document.hidden = true; fire('visibilitychange'); later(); look(); return out;""", {})[0]
        self.assertEqual(shown, [[1, True], [1, False], [0, False], [1, True], [0, False]])

    def test_when_there_is_none(self):
        shown = self.run_page("holidays.js", [], self.PAGE + """Object.assign(design, given.design); calm = !!given.calm; start(); return [html.dataset.holiday ?? null, html.style['--holiday-mark'] ?? null, canvases.length, frames.size];""",
                              {}, {"design": {"theme": "classic"}}, {"design": {"holidays": False}}, {"search": "?holiday=none"}, {"calm": True})
        self.assertEqual(shown, [["christmas", '"🎄"', 1, 1], [None, None, 0, 0], [None, None, 0, 0], [None, None, 0, 0], ["christmas", '"🎄"', 0, 0]])

    def test_a_page_that_stays_open(self):
        """It begins and ends at midnight, and with the switch in the settings."""
        shown = self.run_page("holidays.js", [], self.PAGE + """start(); const out = [], look = () => out.push([html.dataset.holiday ?? null, canvases.length, frames.size]);
            look(); minute(); look(); Now.at = new Date(2027, 11, 27).getTime(); minute(); look(); Now.at = new Date(2027, 11, 31).getTime(); minute(); look(); design.holidays = false; fire('designchange'); look(); return out;""", {})[0]
        self.assertEqual(shown, [["christmas", 1, 1], ["christmas", 1, 1], [None, 0, 0], ["newyear", 1, 1], [None, 0, 0]])


class WordsOfTheGame(Page):
    def test_the_note_about_the_language_of_the_game(self):
        """The settings are drawn before the page has heard in which language the game runs. Whoever chose a language there read “Your game is in English” until they opened the tab again."""
        shown = self.run_page("theme.js", [], r"""
            const box = {}, listeners = {}, L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), esc = String, Language = { tag: x => x };
            globalThis.window = { addEventListener: (what, f) => { listeners[what] = f; }, LANGUAGE: { code: 'de', choice: 'de', own: null, list: [{ code: 'en', name: 'English' }, { code: 'de', name: 'Deutsch' }, { code: 'fr', name: 'Français' }] } };
            globalThis.document = { addEventListener() {}, documentElement: { dataset: {} }, getElementById: () => box }; globalThis.localStorage = { getItem: () => null };
            let gameLanguage = 'en';  // what app.js begins with
            eval(code);
            gameLanguage = given; listeners.gamelanguage?.();
            return box.innerHTML.match(/Your game is in ([^.]+)\./)?.[1] || null;""", "de", "fr")
        self.assertEqual(shown, [None, "Französisch"])

    def test_never_html(self):
        """The words of the game are loaded from poe2db.tw and stand in the page as they are."""
        shown = self.run_page("app.js", ["api"], """
            globalThis.window = { TOKEN: 'x', dispatchEvent() {} };
            const WHOSE = {};
            let gameTexts = 'de', gameLanguage = 'de', IN_GAME = {}, NAMES = {}, NAMES_RX = null;
            const L = x => x, LS = x => x;
            globalThis.fetch = async () => ({ ok: true, status: 200, json: async () => ({ in_game: { Quality: 'Qualität<img src=x onerror=alert(1)>', Rings: 'Ringe' } }) });
            api('/api/state').then(() => console.log(JSON.stringify(IN_GAME)));""")
        self.assertEqual(shown, {"Quality": "Qualitätimg src=x onerror=alert(1)", "Rings": "Ringe"})

    NEEDED = """const WORDS = { 'Exalted Orb': 'Erhabene Sphäre', 'Armour': 'Rüstung', 'Evasion Rating': 'Ausweichwert' }, G = t => WORDS[t] || t, esc = x => x, fmt = x => x;
        const L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), text = h => h.replace(/<[^>]+>/g, '');"""

    def test_the_price_of_an_offer(self):
        price = {"quantity": 5, "name": "Exalted Orb", "short": "exalted", "display": "5 Exalted Orb", "raw": "~b/o 5 exalted", "has": 2, "affordable": False}
        shown = self.run_page("app.js", ["marketChip"], self.NEEDED + "return text(marketChip(given));", price, {**price, "name": None, "short": "mark", "display": "5 mark", "has": None, "affordable": None})
        self.assertEqual(shown, ["Market · 5 Erhabene Sphäre (you have 2: not enough)", "Market · 5 mark (stock unknown)"])
        hint = self.run_page("app.js", ["marketChip"], self.NEEDED + "return marketChip(given);", {**price, "name": None, "short": "mark", "display": "5 mark", "has": None, "affordable": None})[0]
        self.assertIn('title="The app does not know which currency “mark” is, so it cannot compare it with your stash."', hint)

    def test_the_check_of_a_waystone(self):
        """The item next to it and the card on top of the game had the German lines, this box the English ones."""
        shown = self.run_page("app.js", ["waystoneCard"], """const WORDS = { 'Pack Size': 'Monstergruppengröße', 'Monsters are Evasive': 'Monster sind ausweichend' }, G = t => WORDS[t] || t, esc = x => x, LS = x => x;
            const L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), iconImg = () => '', itemHtml = () => '';
            return waystoneCard(given).match(/ws-(?:bonus|mod )[^]*?<\\/(?:span|div)>/g).map(h => h.replace(/^[^>]*>|<[^>]+>/g, ''));""",
                              {"id": 1, "time": "2026-12-20 10:00:00", "item": {}, "waystone": {"verdict": "ok", "tier": 5, "bonuses": {"Pack Size": "+16%"}, "mods": [{"text": "Monsters are Evasive"}, {"text": "Not translated"}]}})
        self.assertEqual(shown, [["Monstergruppengröße: +16%", "Monster sind ausweichend", "Not translated"]])

    def test_the_map_you_are_in(self):
        """It had its English name in a German game, in the list below it was right. The items of a map were in English as well.
        And every ten seconds the keyboard lost its place, because all of it was drawn again even if nothing was different: redraw() looks at that."""
        run = {"name": "Burial Bog", "items": ["Exalted Orb", "Murky Loop"], "level": 70, "deaths": 0}
        shown = self.run_page("endgame.js", ["renderEndgame", "mmss"], """const WORDS = { 'Exalted Orb': 'Erhabene Sphäre', 'Burial Bog': 'Begräbnissumpf' }, G = t => WORDS[t] || t, esc = x => x, LS = x => x, stayOpen = () => '';
            const L = (x, ...w) => (Array.isArray(x) ? String.raw({ raw: x }, ...w) : x), shortTime = x => x, boxes = {}, $ = n => boxes[n] ??= { toggleAttribute() {} };
            const redrawn = [], redraw = (box, html) => { redrawn.push(Object.keys(boxes).find(n => boxes[n] === box)); box.innerHTML = html; };
            globalThis.ENDGAME = { checks: [], checklist: [], rules: [], maps: { current: given, statistics: {}, runs: [given] } };
            renderEndgame();
            return [redrawn.join(), boxes['#eg-map-now'].innerHTML.match(/camp-large">(.*?)</)[1], ...boxes['#eg-map-list'].innerHTML.match(/<td>(Beg.*?)<|title="(.*?)"/g)];""", run)
        self.assertEqual(shown, [["#eg-checks,#eg-list,#eg-map-now,#eg-map-list", "Begräbnissumpf", "<td>Begräbnissumpf<", 'title="Erhabene Sphäre, Murky Loop"']])

    def test_a_remark_about_the_weapon(self):
        """It starts with the class of the item. Only there it is replaced: “Rings” is also a German word."""
        shown = self.run_page("app.js", ["remark"], """const G = t => ({ Bows: 'Bögen' })[t] ?? t, LS = t => t.replace('not a weapon', 'keine Waffe'), namesOfGame = t => t; return remark(...given);""",
                              ["Bows: not a weapon", "Bows"], ["Requires Bows: 5", "Bows"], ["Bows: not a weapon", "Rings"])
        self.assertEqual(shown, ["Bögen: keine Waffe", "Requires Bows: 5", "Bows: keine Waffe"])

    def test_the_values_of_a_base(self):
        base = {"own": "Rusted Cuirass", "own_level": 1, "own_values": [["Armour", "20"], ["Evasion Rating", "15"]], "own_implicit": [],
                "best": "Mail Vestments", "best_level": 26, "best_values": [["Armour", "80"], ["Evasion Rating", "70"]], "best_implicit": ["4% increased Movement Speed"]}
        shown = self.run_page("app.js", ["baseHtml"], self.NEEDED + "return text(baseHtml(given));", base)[0]
        self.assertEqual(shown, "Base: Rusted Cuirass (from level 1: Rüstung 20, Ausweichwert 15). For your level there is Mail Vestments (from level 26: Rüstung 80, Ausweichwert 70, 4% increased Movement Speed).")


class InOrder(Page):
    SHOWN = {"Chaos Orb": "Chaossphäre", "Orb of Chance": "Sphäre der Möglichkeiten", "Exalted Orb": "Erhabene Sphäre", "Orb of Alchemy": "Änderungssphäre", "Simulacrum (Level 10)": "Zerrbild (Stufe 10)", "Simulacrum (Level 9)": "Zerrbild (Stufe 9)"}

    def test_lists_follow_the_names_that_are_shown(self):
        """The list of the stash stood in the order of the English names, whatever the language of the game."""
        for file, names, call in (("app.js", ["byName", "looseItems"], "looseItems().map(G)"), ("app.js", ["byName", "listHtml"], "[...listHtml().matchAll(/<span>(.*?)</g)].map(m => m[1])"),
                                  ("tree.js", ["app.js:byName", "byNode"], "byNode(Object.keys(given.shown)).map(k => TREE.K[k].name)")):
            r = self.run_page(file, names, r"""
                const Language = { tag: x => x }, gameLanguage = given.lang, G = n => given.shown[n], stashAmount = () => 1, iconImg = () => '', esc = String, LAYOUT = { tabs: [] }, LIST_GROUPS = [['Orbs', () => true]];
                const S = { stash: { items: Object.fromEntries(Object.keys(given.shown).map(n => [n, { amount: 1 }])) } }, TREE = { K: Object.fromEntries(Object.entries(given.shown).map(([n, name]) => [n, { name, t: 'normal' }])) };
                return """ + call, {"lang": "de", "shown": self.SHOWN}, {"lang": "en", "shown": {n: n for n in self.SHOWN}}, {"lang": "es", "shown": {"a": "Orbe", "b": "Ópalo", "c": "Zafiro", "d": "Ñandú", "e": "Nuez"}})
            with self.subTest(call):
                self.assertEqual(r, [["Änderungssphäre", "Chaossphäre", "Erhabene Sphäre", "Sphäre der Möglichkeiten", "Zerrbild (Stufe 9)", "Zerrbild (Stufe 10)"],
                                     ["Chaos Orb", "Exalted Orb", "Orb of Alchemy", "Orb of Chance", "Simulacrum (Level 9)", "Simulacrum (Level 10)"], ["Nuez", "Ñandú", "Ópalo", "Orbe", "Zafiro"]])


class Stash(Page):
    def test_the_tool_that_draws_the_tabs_knows_the_kinds_of_slots(self):
        """tools/build_frames.py still asked for the kind “zelle”, the layout has called it “cell” since it is in English. The tool broke off at the wombgifts."""
        layout = json.loads((STATIC / "layout" / "stash.json").read_text(encoding="utf-8"))
        asked = set(re.findall(r's\["kind"\] [!=]= "([^"]+)"', (STATIC.parent / "tools" / "build_frames.py").read_text(encoding="utf-8")))
        self.assertTrue(asked)
        self.assertEqual(asked - {s["kind"] for t in layout["tabs"] for s in t["slots"]}, set())

    def test_groups_of_the_list(self):
        """Most runes stood under “Other”, and so did two of three castle materials of a kind: only the name of the lowest one was known."""
        groups = {"Orbs": ["Chaos Orb", "Orb of Chance"], "Shards": ["Regal Shard"], "Runes": ["Lesser Iron Rune", "Rune of the Prism", "Farrul's Rune of Grace", "Thrud's Might", "Legacy of Quill Rain"],
                  "Castle materials": ["Crimson Iron", "Sovereign Iron", "Scarlet Hide", "Undying Hide", "Auric Gold", "Sanguar Resin", "Raw Bloodstone", "Bloodvial of Eldra", "Crimson Leather"],
                  "Quality": ["Gemcutter's Prism", "Arcanist's Etcher"], "Delirium": ["Diluted Liquid Guilt"], "Expedition": ["Liquid Verisium", "Prismatic Alloy", "Thaumaturgic Flux (Level 7)"],
                  "Soul Cores": ["Soul Core of Jiquani", "Atziri's Soul Core of Vitality", "Soul Core of Someone New"], "Idols": ["Idol of Oak", "Owl Idol", "Mole Idol"],
                  "Ancient Augments": ["Raven-Touched Shard", "Ulaman's Gaze", "Jiquani's Thesis", "Emergent Vigour", "Carved Cunning"], "Other": ["Scroll of Wisdom", "Something New"]}
        names = [n for x in groups.values() for n in x]
        found = self.run_page("app.js", [], r"""
            const L = x => x, LAYOUT = JSON.parse(read(path.join(path.dirname(file), 'layout', 'stash.json')));
            const groups = new Function('L', 'LS', 'LAYOUT', code.match(/^(?:const inTab.*\n)?const LIST_GROUPS = \[[^]*?^\];/m)[0] + ' return LIST_GROUPS;')(L, L, LAYOUT);
            return groups.find(([, f]) => f(given))[0];""", *names)
        self.assertEqual(dict(zip(names, found)), {n: g for g, x in groups.items() for n in x})

    def test_what_has_no_slot_stands_below_the_tabs(self):
        """165 things that stack are in no tab of the app. The first 14 were in the spare slots of the currency tab, of the others there was only the name, and nobody could change their amount."""
        html = self.run_page("app.js", ["iconUrl", "iconImg", "stashAmount", "byName", "looseItems", "looseHtml"], r"""
            const Language = { tag: x => x }, gameLanguage = 'en';
            const items = { 'Chaos Orb': { amount: 5 }, 'Gone': { amount: 0 } }, S = { stash: { items } }, LAYOUT = { tabs: [{ id: 'currency', slots: [{ kind: 'item', item: 'Chaos Orb' }, { kind: 'reserve' }] }] };
            const L = x => x, esc = x => x, G = x => 'the ' + x;
            for (let i = 0; i < given; i++) items['New ' + i] = { amount: i + 1 };
            return looseHtml();""", 40, 0)
        self.assertEqual((html[0].count("<button"), html[0].count('data-name="New 7"'), "<span>the New 39</span><b>40</b>" in html[0], "Chaos Orb" in html[0] or "Gone" in html[0]), (40, 1, True, False))
        self.assertIn('src="/api/icon?name=New%207"', html[0])
        self.assertEqual(html[1], "")

    # Two fields of the list. What is typed into the second one (“given.typed”), then “change” as after Enter
    LIST = r"""
        const S = {}, LAYOUT = { tabs: [{ id: 'currency', title: 'Currency' }] }, TAB_COLOUR = {}, stashTab = 'currency', stashAsList = true, L = x => x, LS = L, esc = L, panelWord = L;
        const done = [], stored = { 'Divine Orb': 1, 'Chaos Orb': 5 }, stashAmount = n => stored[n], boxes = {}, $ = n => boxes[n] ??= { contains: x => fields.includes(x) }, listHtml = () => 'list';
        const field = name => ({ value: `${stored[name]}`, defaultValue: `${stored[name]}`, dataset: { stash: name }, addEventListener(what, f) { this[what] = f; }, focus() { done.push('cursor in ' + name); }, select() {}, replaceWith(x) { fields[fields.indexOf(this)] = x; }, closest() { return this; } });
        let fields = []; const document = { activeElement: null }, $$ = () => fields.length && boxes['#stash'].innerHTML !== 'list' ? fields : (boxes['#stash'].innerHTML = '', fields = [field('Divine Orb'), field('Chaos Orb')]);
        const shown = () => fields.map(x => x.value).join(' ');
    """

    def test_an_amount_that_is_not_saved(self):
        """Nobody said so, and the list went on showing the number you had typed."""
        r = self.run_page("app.js", ["dialog.js:wholeAmount", "setStash", "renderStash"], self.LIST + r"""
            const api = async (path, d) => { if (given.full) throw new Error('No space left'); stored[d.name] = d.amount; }, showMessage = async t => done.push(t), poll = async () => { done.push('poll'); renderStash(); };
            renderStash();
            const typed = document.activeElement = fields[1]; typed.value = given.typed;
            const saved = typed.change(); if (given.then) typed.value = given.then;
            return saved.then(() => [stored['Chaos Orb'], shown(), ...done]);""", {"typed": "12"}, {"typed": "0"}, {"typed": "12", "full": True}, {"typed": "6", "then": "7"})
        self.assertEqual(r, [[12, "1 12", "poll", "cursor in Chaos Orb"], [0, "1 0", "poll", "cursor in Chaos Orb"], [5, "1 5", "No space left", "poll", "cursor in Chaos Orb"],
                             [6, "1 7", "poll"]], "with the arrow keys the next number is there before the first is saved")

    def test_a_thousand_with_a_sign(self):
        """“1.234” was stored as 1."""
        same = ["1234", "1.234", "1,234", "1'234", "1’234", "1 234", "1\u00a0234", "1\u202f234", " 1234 ", "１２３４"]
        no = ["", " ", "1.5", "1,5", "1.23", "1.2345", "12.34", "1234.567", "0.500", "1..234", ".234", "1.", "-5", "+5", "1e3", "5k", "five", "1.234.5"]
        r = self.run_page("dialog.js", ["wholeAmount"], "return wholeAmount(given);", *same, *no, "0", "007", "12.345.678", "1,234,567")
        self.assertEqual(r, [1234] * len(same) + [None] * len(no) + [0, 7, 12345678, 1234567])

    def test_what_is_no_amount(self):
        """It was dropped without a word, and an empty field made 0 of the amount."""
        r = self.run_page("app.js", ["dialog.js:wholeAmount", "setStash", "renderStash"], self.LIST.replace("L = x => x,", "L = (x, ...v) => (x.raw ? String.raw({ raw: x }, ...v) : x),") + r"""
            const api = async (path, d) => { done.push(d.amount); }, showMessage = async t => done.push(t), poll = async () => {};
            renderStash();
            const typed = document.activeElement = fields[1]; typed.value = given;
            return typed.change().then(() => [shown(), ...done]);""", "5k", "1.5", "")
        says = "“{}” is not a whole number. The amount stays as it is."
        self.assertEqual(r, [["1 5", says.format("5k"), "cursor in Chaos Orb"], ["1 5", says.format("1.5"), "cursor in Chaos Orb"], ["1 5", "cursor in Chaos Orb"]])

    def test_the_list_goes_on_while_the_cursor_is_in_it(self):
        """After “Enter” the cursor stays in the field. Whatever you copied in the game then was missing in the list until you clicked somewhere else.
        It is the field from before: with the cursor behind the 5 of a new one, 0 did not make 50, but replaced the marked number and left nothing in the stash."""
        r = self.run_page("app.js", ["renderStash"], self.LIST + r"""
            renderStash();
            const mine = fields[1];
            if (given.cursor) { document.activeElement = mine; mine.value = given.typed; }
            stored['Divine Orb'] = 2; stored['Chaos Orb'] = 6; renderStash();
            return [shown(), fields[1] === mine, ...done];""", {}, {"cursor": True, "typed": "5"}, {"cursor": True, "typed": "50"})
        self.assertEqual(r, [["2 6", False], ["2 6", True, "cursor in Chaos Orb"], ["1 50", True]], "a number you are typing stays")

    def test_the_question_names_the_item_as_the_game_does(self):
        """The tooltip and the list did, but the question for the amount had the English name."""
        r = self.run_page("app.js", [], r"""
            const done = [], slot = { dataset: { name: 'Chaos Orb' } }, G = n => ({ 'Chaos Orb': 'Chaossphäre' })[n], L = (x, ...v) => String.raw({ raw: x }, ...v), stashAmount = () => 7, poll = () => {};
            const askText = async (text, n) => { done.push(text, n); return given; }, api = (path, d) => done.push(d.name, d.amount), setStash = (n, amount) => done.push(n, amount);
            const on = code.match(/\$\('#stash'\)\.addEventListener\('click', (async e => \{[^]*?\n\})\);/)[1];
            return eval('(' + on + ')')({ target: { closest: () => slot } }).then(() => done);""", "8", None)
        self.assertEqual(r, [["Amount of “Chaossphäre”:", 7, "Chaos Orb", "8"], ["Amount of “Chaossphäre”:", 7]])


class Search(Page):
    def test_a_saved_search_without_game_data(self):
        """The message of the server is enough, not an error of the page on top of it."""
        shown = self.run_page("search.js", ["openBuilder", "readSearch"], """
            let BUILDER = null, gameLanguage = 'en';
            const messages = [], box = { innerHTML: '' }, $ = () => box, L = (x, ...w) => (Array.isArray(x) ? x.join('') : x), LS = x => x, esc = x => x;
            const showMessage = m => messages.push(m), emptyChoice = () => ({}), drawResult = () => {}, api = async () => { throw new Error('The game data are not loaded yet.'); };
            readSearch('"life"', { id: 'a', name: 'My search', choice: {} }).then(() => console.log(JSON.stringify([box.innerHTML, messages])));""")
        self.assertEqual(shown, ['<span class="error">The game data are not loaded yet.</span>', []])

    def test_esc_closes_the_suggestions_first(self):
        """It closed the whole overlay while the list was open."""
        r = self.run_page("search.js", ["closeHits"], r"""
            const out = [], focused = {}, field = { value: given.find, focus() { out.push('focus'); } }, hits = { checkVisibility: () => !given.away, contains: x => x === focused && given.inside };
            const BUILDER = { find: given.find }, drawHits = () => out.push('drawn'), document = { activeElement: focused }, $ = n => ({ '#sb-hits': hits, '#sb-find': field })[n];
            closeHits({ key: given.key || 'Escape', preventDefault: () => out.push('kept') });
            return [field.value, BUILDER.find, ...out];""", {"find": "life"}, {"find": "life", "inside": True}, {"find": ""}, {"find": "life", "away": True}, {"find": "life", "key": "a"})
        self.assertEqual(r, [["", "", "kept", "drawn"], ["", "", "kept", "drawn", "focus"], ["", ""], ["life", "life"], ["life", "life"]])

    # The list with one search (“given.search”), in the language “given.lang”. With “given.full” nothing can be saved
    LIST = Page.LISTENER + r"""
        const here = path.dirname(file), Language = require(path.join(here, 'language.js')), { L, LS } = Language, words = l => JSON.parse(read(path.join(here, 'languages', l + '.json'))), lang = given.lang || 'en';
        Language.activate(lang, lang === 'en' ? null : words(lang), words('de'));
        const esc = String, stayOpen = () => '', gameLanguage = 'en', boxes = {}, $ = n => boxes[n] ??= {}, done = [], showMessage = t => done.push(t);
        let SEARCHES = [{ id: 'a', name: 'Life', string: '"life"', source: 'your own', explanation: '', ...given.search }];
        const names = () => [...boxes['#search-list'].innerHTML.matchAll(/<b>(.*?)<.b>/g)].map(m => m[1]).join();
        const api = async (_, d) => { if (given.full) throw new Error('No space left'); done.push(d.action); return { strings: d.action === 'new' ? [{ ...SEARCHES[0], ...d }, ...SEARCHES] : [] }; };
        eval(code.match(/^.. -+ Search strings -+$[^]*?(?=^async function copyText)/m)[0]);  // renderSearches and what it needs
    """

    def test_a_name_of_your_own(self):
        """A search you had called “Life” was “Vie” in French, and “Strength” was “Force”. After “Change” it was saved like that."""
        cases = [{"lang": lang, "search": {"name": n}} for lang in ("en", "fr") for n in ("Life", "Boss", "Level 5", "Vendor: my gear", "Own search", "Vendor: gear for the build (from the guide)", "Händler: Gear für den Build (aus dem Guide)")]
        shown = self.run_page("campaign.js", [], self.LIST + "renderSearches(); return names();", *cases)
        self.assertEqual(shown, ["Life", "Boss", "Level 5", "Vendor: my gear", "Own search", *["Vendor: gear for the build (from the guide)"] * 2,
                                 "Life", "Boss", "Level 5", "Vendor: my gear", "Ma recherche", *["Marchand\u00a0: équipement pour le build (d’après le guide)"] * 2])

    def test_too_long_for_the_game(self):
        shown = self.run_page("campaign.js", [], self.LIST + r"""
            renderSearches(); return (boxes['#search-list'].innerHTML.match(/<div class="note">(.*?)<.div>/) || [])[1] || '';""", *({"search": {"string": "a" * n}} for n in (250, 251)))
        self.assertEqual(shown, ["", "251 of 250 characters. That is too long for the search field. Leave something out or split it into two searches."])

    def test_enter_saves_a_search(self):
        """It did nothing. While you choose the characters of a word in Japanese, Enter belongs to that."""
        shown = self.run_page("campaign.js", [], self.LIST + r"""
            let saved = 0; $('#search-add').click = () => { saved++; };
            return ['search-name', 'search-string', 'search-wish'].map(id => [['a'], ['Enter'], ['Enter', true]].map(([key, isComposing = false]) => {
              saved = 0; listener('#search-extra', 'keydown')({ key, isComposing, target: { id } }); return saved; }));""", {})
        self.assertEqual(shown, [[[0, 1, 0], [0, 1, 0], [0, 0, 0]]])

    def test_a_search_that_is_not_saved(self):
        """On a full disk “Save” and “Delete” did nothing, and nobody said why."""
        shown = self.run_page("campaign.js", ["keepSearches", "app.js:justSaved"], self.LIST + r"""
            const askYesNo = async t => { done.push(t); return true; }, loadCampaign = async () => {};
            $('#search-name').value = 'Mine'; $('#search-string').value = '"xyz"'; renderSearches();
            return listener('#search-add', 'click')().then(() => {
              done.push(names(), $('#search-string').value);
              return listener('#search-list', 'click')({ preventDefault() {}, target: { closest: () => ({ dataset: { id: 'a', search: 'delete' } }) } });
            }).then(() => [...done, names()]);""", {}, {"full": True})
        self.assertEqual(shown, [["new", "Mine,Life", "", "Delete “Mine”?", "delete", ""], ["No space left", "Life", '"xyz"', "Delete “Life”?", "No space left", "Life"]])


if __name__ == "__main__":
    unittest.main()
