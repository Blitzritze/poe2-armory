'use strict';
// Languages of the interface. The default is English. Every language is a file in static/languages/, only the German texts are
// in the code itself and serve as keys. For developers: docs/languages.md
//
//   L`<b>${n}</b> Items`   template: translates the fixed pieces of text and title/placeholder, inserted values stay untouched
//   L('Speichern')         a single text, also with HTML
//   LS(text)               text from the server (errors, notes, labels), also recognises texts with inserted values
//
// The key in the language file is the German text with {0}, {1} … for the values. In the translation they may be in another order
// or missing. Plural: {0?s} writes “s” if the value is not empty, {0!s} if it is empty. {0=} inserts a text written by the
// player without a change (otherwise LS translates the inserted values as well).
// If a translation is missing or empty, the English text appears. To check or to add a language: python tools/languages.py
// Used in the browser, in the quest tracker and in the overlay program (Node).

const Language = (() => {
  const INLINE = /^(b|strong|em|code|kbd|a|br)$/i; // belong to the sentence, all other tags separate pieces of text
  const TAG = /<!--[\s\S]*?-->|<(\/?)([a-zA-Z][\w-]*)((?:[^<>"']|"[^"]*"|'[^']*')*)>/g;
  const ATTRIBUTE = /\b(title|placeholder|aria-label|label|alt)=("([^"]*)"|'([^']*)')/g;
  const VALUE = /\uE000(\d+)\uE001/g; // place of an inserted value
  const hasText = s => /\p{L}/u.test(s.replace(/<[^>]*>/g, '').replace(VALUE, '').replace(/&\w+;/g, ''));
  let catalog = null, patterns = [];
  const cache = new WeakMap(), texts = new Map(), fromServer = new Map(), missing = new Set();

  // Piece of text → key with numbered placeholders. teile: the original (for missing translations), tags: its inline tags
  function piece(short, parts, tags, attribute) {
    const values = [];
    const key = short.replace(VALUE, (_, i) => `{${values.push(+i) - 1}}`).replace(/\s+/g, ' ').trim();
    return { key, values, parts, tags, attributes: attribute, before: short.match(/^\s*/)[0], after: short.match(/\s*$/)[0] };
  }
  // Takes a tag apart into raw text and translatable attributes
  function splitTag(tag) {
    const out = [];
    let pos = 0;
    for (const m of tag.matchAll(ATTRIBUTE)) {
      const value = m[3] ?? m[4];
      if (!hasText(value)) continue;
      const ab = m.index + m[1].length + 2;
      out.push(tag.slice(pos, ab), piece(value.replace(/&quot;/g, '"').replace(/&amp;/g, '&'), [value], [], true));
      pos = ab + value.length;
    }
    out.push(tag.slice(pos));
    return out;
  }
  // Takes a template apart into raw text and translatable pieces
  function split(template) {
    const s = template.map((t, i) => (i < template.length - 1 ? `${t}\uE000${i}\uE001` : t)).join('');
    const out = [];
    let short = '', parts = [], tags = [], pos = 0;
    const text = t => { short += t; parts.push(t); };
    const finish = () => {
      out.push(...(hasText(short) ? [piece(short, parts, tags)] : parts));
      short = ''; parts = []; tags = [];
    };
    for (const m of s.matchAll(TAG)) {
      text(s.slice(pos, m.index));
      pos = m.index + m[0].length;
      const tag = m[2] ? splitTag(m[0]) : [m[0]];
      if (m[2] && INLINE.test(m[2])) {
        short += `<${m[1]}${m[2].toLowerCase()}>`;
        parts.push(...tag);
        if (!m[1]) tags.push(tag);
      } else { finish(); out.push(...tag); }
    }
    text(s.slice(pos));
    finish();
    return out;
  }

  const fill = (s, w) => s.replace(VALUE, (_, i) => String(w[i]));
  const insert = (t, value, tag) => t.replace(/\{(\d+)([?!])([^{}]*)\}|\{(\d+)(=?)\}|<(b|strong|em|code|kbd|a|br)>/g, (whole, n, kind, addition, m, raw, name) =>
    name ? tag(whole) : kind ? ((kind === '?') === !!String(value(+n) ?? '') ? addition : '') : String(value(+m, raw)));
  const all = (parts, w) => parts.map(y => draw(y, w)).join('');
  function draw(x, w) {
    if (typeof x === 'string') return fill(x, w);
    let t = catalog.texte[x.key], n = 0;
    if (!t) { missing.add(x.key); return all(x.parts, w); }
    if (x.attributes) t = t.replace(/&/g, '&amp;').replace(/"/g, '&quot;');
    return x.before + insert(t, i => w[x.values[i]], whole => (x.tags[n] ? all(x.tags[n++], w) : whole)) + x.after;
  }

  function L(x, ...w) {
    if (Array.isArray(x)) {
      if (!catalog) { let s = x[0]; for (let i = 0; i < w.length; i++) s += String(w[i]) + x[i + 1]; return s; }
      let z = cache.get(x);
      if (!z) cache.set(x, z = split(x));
      return all(z, w);
    }
    if (!catalog || typeof x !== 'string') return x;
    let z = texts.get(x);
    if (!z) texts.set(x, z = split([x]));
    return all(z, w);
  }

  function LS(x, inner = false) {
    if (!catalog || typeof x !== 'string' || !x.trim()) return x;
    if (fromServer.has(x)) return fromServer.get(x);
    const byPattern = list => {
      for (const p of list) {
        const m = x.match(p.rx);
        if (m) return insert(p.t, (i, raw) => { const w = m[p.values.indexOf(i) + 1] ?? ''; return raw ? w : LS(w, true); }, g => g);
      }
      return null;
    };
    let r = catalog.server[x] || catalog.texte[x] || byPattern(patterns.filter(p => p.t.includes('=}'))); // texts by the player first
    if (r == null && x.includes(', ')) { // enumeration: only if every part can be translated, otherwise it would tear sentences apart
      const z = x.split(', ').map(y => [y, LS(y, true)]);
      if (z.every(([y, n]) => y !== n)) r = z.map(y => y[1]).join(', ');
    }
    r = r ?? byPattern(patterns);
    // combined texts: part by part, only used if something could be translated
    for (const t of [' · ', ', ']) {
      if (r != null || !x.includes(t)) continue;
      const z = x.split(t).map(y => LS(y, true)).join(t);
      if (z !== x) r = z;
    }
    // “A oder B” only in inserted values: whole sentences by the player must not be translated halfway
    if (r == null && inner && x.includes(' oder ') && !/[.!?] /.test(x) && catalog.server.oder) r = x.split(' oder ').map(y => LS(y, true)).join(` ${catalog.server.oder} `);
    if (r == null && inner) r = x.replace(/\b(\d\d)\.(\d\d)\. (?=\d\d:\d\d)/g, (_, t, mo) => `${new Date(2000, mo - 1, t).toLocaleDateString(language.locale, { day: 'numeric', month: 'short' })} `); // “17.12. 18:38”
    if (r == null) { missing.add('LS: ' + x); r = x; }
    if (fromServer.size > 5000) fromServer.clear();
    fromServer.set(x, r);
    return r;
  }

  // Activates a language file (null = German)
  function activate(code, k) {
    language.code = code || 'de';
    catalog = k ? { texte: k.texte || {}, server: k.server || {} } : null;
    language.locale = k ? k._locale || code : 'de-DE';
    fromServer.clear(); missing.clear();
    patterns = !k ? [] : Object.entries(catalog.server).filter(([s, t]) => t && /\{\d+\}/.test(s)).map(([s, t]) => {
      const values = [];
      const rx = s.split(/(\{\d+\})/).map(y => (/^\{\d+\}$/.test(y) ? (values.push(+y.slice(1, -1)), '(.*?)') : y.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))).join('');
      return { rx: new RegExp(`^${rx}$`, 's'), values, t, size: s.replace(/\{\d+\}/g, '').length };
    }).sort((a, b) => b.size - a.size); // the most precise pattern first
  }

  // Fills up a language file with the English one (normally the server does that, the overlay program reads the files itself)
  const merge = (en, k) => ({ ...k, ...Object.fromEntries(['texte', 'server'].map(t => [t, { ...en[t], ...Object.fromEntries(Object.entries(k[t] || {}).filter(x => x[1])) }])) });

  // “2026-12-18 11:20:05” → “18.12. 11:20”, in other languages their usual notation
  function shortTime(z) {
    z = String(z ?? '');
    if (!catalog) return `${z.slice(8, 10)}.${z.slice(5, 7)}. ${z.slice(11, 16)}`;
    const d = new Date(+z.slice(0, 4), +z.slice(5, 7) - 1, +z.slice(8, 10));
    return `${isNaN(d) ? z.slice(0, 10) : d.toLocaleDateString(language.locale, { day: 'numeric', month: 'short' })} ${z.slice(11, 16)}`;
  }

  // Translates the fixed texts of the page. Has to run before other scripts remember elements.
  function page(...selectors) {
    if (!catalog) return;
    for (const el of document.querySelectorAll(selectors.join(','))) el.innerHTML = L(el.innerHTML);
  }

  const language = { code: 'de', locale: 'de-DE', L, LS, shortTime, activate, page, merge, missing, split };
  return language;
})();
const { L, LS, shortTime } = Language;

if (typeof module !== 'undefined') module.exports = Language;
else {
  window.Language = Language;
  if (window.LANGUAGE) { // inserted by the server when it delivers the page
    Language.activate(window.LANGUAGE.code, window.LANGUAGE.catalog);
    document.documentElement.lang = window.LANGUAGE.code;
  }
}
