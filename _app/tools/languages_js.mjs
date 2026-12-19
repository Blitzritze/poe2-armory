// Collects every translatable text from the scripts and pages: L`…`, L('…'), L('…', 'context') and the static HTML. Called by languages.py.
// It splits them with the same function as the app (static/language.js), so the keys are guaranteed to match.
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
const [task, folder, ...rest] = process.argv.slice(2);
const app = folder.replace(/[\\/]$/, '') + '/';
const Language = createRequire(import.meta.url)(app + 'static/language.js');
const { split } = Language;

// "server": which of the server texts (stdin) does this language file not translate?
if (task === 'server') {
  const read = f => JSON.parse(readFileSync(f, 'utf8')), german = read(app + 'static/languages/de.json');
  const own = rest[0].endsWith('/de.json') ? german : read(rest[0]);
  // Only what is in the file itself counts, the app would fall back to English
  const keys = Object.keys(own.server || {}).filter(k => own.server[k]);
  Language.activate('xx', own, { texts: {}, server: Object.fromEntries(keys.map(k => [k, german.server[k] || ''])) });
  const probe = t => t.replace(/\{(\d+)\}/g, '7$1').replace('|', '\x04'); // numbers fit everywhere
  // Words that are spelled the same ("Mana") are in the file too, otherwise nobody could tell whether they were forgotten
  console.log(JSON.stringify(JSON.parse(readFileSync(0, 'utf8')).filter(t => { Language.LS(probe(t)); return Language.missing.has('LS: ' + probe(t)); })));
  process.exit(0);
}

const found = new Map();
function remember(template, place, context) {
  const walk = x => { if (typeof x === 'string') return; if (!found.has(x.key)) found.set(x.key, place); x.parts.forEach(walk); x.tags.flat().forEach(walk); };
  split(template, context).forEach(walk);
}
const raw = s => (0, eval)('`' + s.replace(/`/g, '\\`') + '`'); // resolve escapes; the inserted values are already cut out

// From the backtick on: the fixed parts of the template. Nested templates are found by the search itself.
function readTemplate(q, i) {
  const parts = [];
  let part = '';
  for (i++; i < q.length; i++) {
    if (q[i] === '\\') part += q[i] + q[++i];
    else if (q[i] === '`') { parts.push(part); return parts.map(raw); }
    else if (q[i] === '$' && q[i + 1] === '{') { parts.push(part); part = ''; i = expressionEnd(q, i + 2); } else part += q[i];
  }
  throw new Error('Unterminated template');
}
function expressionEnd(q, i) {
  for (let depth = 1; i < q.length; i++) {
    const z = q[i];
    if (z === "'" || z === '"') { for (i++; q[i] !== z; i++) if (q[i] === '\\') i++; }
    else if (z === '`') { for (i++; q[i] !== '`'; i++) { if (q[i] === '\\') i++; else if (q[i] === '$' && q[i + 1] === '{') i = expressionEnd(q, i + 2); } }
    else if (z === '{') depth++;
    else if (z === '}' && --depth === 0) return i;
  }
  throw new Error('Unterminated expression');
}

for (const file of rest) {
  const q = readFileSync(app + file, 'utf8').replace(/\r\n/g, '\n');
  if (file.endsWith('.html')) {
    const body = q.slice(q.indexOf('<body'), q.lastIndexOf('</body>')).replace(/<script[\s\S]*?<\/script>/g, '');
    remember([body], file);
  }
  for (const m of q.matchAll(/(?<![\w$.])L(`|\((['"]))/g)) {
    const place = `${file}:${q.slice(0, m.index).split('\n').length}`;
    if (m[1] === '`') remember(readTemplate(q, m.index + 1), place);
    else {
      let i = m.index + 3, s = '';
      for (; q[i] !== m[2]; i++) s += q[i] === '\\' ? q[i] + q[++i] : q[i];
      remember([raw(s)], place, q.slice(i + 1).match(/^, '([\w ]+)'\)/)?.[1]);
    }
  }
}
console.log(JSON.stringify(Object.fromEntries(found)));
