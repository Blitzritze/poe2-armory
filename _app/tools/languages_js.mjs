// Collects every translatable text from the scripts and pages: L`…`, L('…') and the static HTML. Called by languages.py.
// It splits them with the same function as the app (static/language.js), so the keys are guaranteed to match.
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
const [auftrag, ordner, ...rest] = process.argv.slice(2);
const app = ordner.replace(/[\\/]$/, '') + '/';
const Sprache = createRequire(import.meta.url)(app + 'static/language.js');
const { zerlegen } = Sprache;

// "server": which of the server texts (stdin) does this language file not translate?
if (auftrag === 'server') {
  Sprache.setzen('xx', JSON.parse(readFileSync(rest[0], 'utf8')));
  const probe = t => t.replace(/\{(\d+)\}/g, 'x$1x');
  // Words that are spelled the same ("Mana") are in the file too, otherwise nobody could tell whether they were forgotten
  console.log(JSON.stringify(JSON.parse(readFileSync(0, 'utf8')).filter(t => { Sprache.LS(probe(t)); return Sprache.fehlend.has('LS: ' + probe(t)); })));
  process.exit(0);
}

const gefunden = new Map();
function merken(vorlage, ort) {
  const geh = x => { if (typeof x === 'string') return; if (!gefunden.has(x.key)) gefunden.set(x.key, ort); x.teile.forEach(geh); x.tags.flat().forEach(geh); };
  zerlegen(vorlage).forEach(geh);
}
const roh = s => (0, eval)('`' + s.replace(/`/g, '\\`') + '`'); // resolve escapes; the inserted values are already cut out

// From the backtick on: the fixed parts of the template. Nested templates are found by the search itself.
function vorlageLesen(q, i) {
  const teile = [];
  let teil = '';
  for (i++; i < q.length; i++) {
    if (q[i] === '\\') teil += q[i] + q[++i];
    else if (q[i] === '`') { teile.push(teil); return teile.map(roh); }
    else if (q[i] === '$' && q[i + 1] === '{') { teile.push(teil); teil = ''; i = ausdruckEnde(q, i + 2); } else teil += q[i];
  }
  throw new Error('Unterminated template');
}
function ausdruckEnde(q, i) {
  for (let tiefe = 1; i < q.length; i++) {
    const z = q[i];
    if (z === "'" || z === '"') { for (i++; q[i] !== z; i++) if (q[i] === '\\') i++; }
    else if (z === '`') { for (i++; q[i] !== '`'; i++) { if (q[i] === '\\') i++; else if (q[i] === '$' && q[i + 1] === '{') i = ausdruckEnde(q, i + 2); } }
    else if (z === '{') tiefe++;
    else if (z === '}' && --tiefe === 0) return i;
  }
  throw new Error('Unterminated expression');
}

for (const datei of rest) {
  const q = readFileSync(app + datei, 'utf8').replace(/\r\n/g, '\n');
  if (datei.endsWith('.html')) {
    const rumpf = q.slice(q.indexOf('<body'), q.lastIndexOf('</body>')).replace(/<script[\s\S]*?<\/script>/g, '');
    merken([rumpf], datei);
  }
  for (const m of q.matchAll(/(?<![\w$.])L(`|\((['"]))/g)) {
    const ort = `${datei}:${q.slice(0, m.index).split('\n').length}`;
    if (m[1] === '`') merken(vorlageLesen(q, m.index + 1), ort);
    else {
      let i = m.index + 3, s = '';
      for (; q[i] !== m[2]; i++) s += q[i] === '\\' ? q[i] + q[++i] : q[i];
      merken([roh(s)], ort);
    }
  }
}
console.log(JSON.stringify(Object.fromEntries(gefunden)));
