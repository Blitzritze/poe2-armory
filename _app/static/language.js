'use strict';
// Languages of the interface. The texts in the code are English. Every other language is a file in static/languages/, and what is
// missing there appears in English. For developers: docs/languages.md
//
//   L`<b>${n}</b> items`    template: translates the fixed pieces of text and title/placeholder, inserted values stay untouched
//   L('Save')               a single text, also with HTML
//   L('Archive', 'button')  with a context, if the same English text needs different translations. In the language file: "Archive|button"
//   LS(text)                text from the server (errors, notes, labels), also recognises texts with inserted values
//
// The key in the language file is the English text with {0}, {1} … for the values. In the translation they may be in another order
// or missing. Plural: {0?s} writes “s” if the value is not empty, {0!s} if it is empty. {0=} inserts a text written by the
// player without a change (otherwise LS translates the inserted values as well).
// To check or to add a language: python tools/languages.py
// Used in the browser, in the quest tracker and in the overlay program (Node).

const Language = (() => {
  const INLINE = /^(b|strong|em|code|kbd|a|br)$/i; // belong to the sentence, all other tags separate pieces of text
  const TAG = /<!--[\s\S]*?-->|<(\/?)([a-zA-Z][\w-]*)((?:[^<>"']|"[^"]*"|'[^']*')*)>/g;
  const ATTRIBUTE = /\b(title|placeholder|aria-label|label|alt)=("([^"]*)"|'([^']*)')/g;
  const VALUE = /\uE000(\d+)\uE001/g; // place of an inserted value
  const CONTEXT = '\x04'; // separates the context in a text from the server, like translation.CONTEXT
  const OR = ' \u2060or '; // between alternatives in a text from the server, like translation.OR
  // Texts of the game and of the app are both English. After “+” and before “%” or “skills” only a number counts as an inserted
  // value, otherwise “+{0} Life” would match “+20 to maximum Life”
  const BEFORE_UNIT = /^( ?%| [Ss]kills$)/;
  const hasText = s => /\p{L}/u.test(s.replace(/<[^>]*>/g, '').replace(VALUE, '').replace(/&\w+;/g, ''));
  let texts = null, messages = {}, patterns = [], dates = {};
  const cache = new WeakMap(), pieces = new Map(), fromServer = new Map(), missing = new Set();

  // Piece of text → key with numbered placeholders. parts: the original (for missing translations), tags: its inline tags
  function piece(short, parts, tags, context, attribute) {
    const values = [];
    const key = short.replace(VALUE, (_, i) => `{${values.push(+i) - 1}}`).replace(/\s+/g, ' ').trim() + (context ? `|${context}` : '');
    return { key, values, parts, tags, attributes: attribute, before: short.match(/^\s*/)[0], after: short.match(/\s*$/)[0] };
  }
  // Takes a tag apart into raw text and translatable attributes
  function splitTag(tag) {
    const out = [];
    let pos = 0;
    for (const m of tag.matchAll(ATTRIBUTE)) {
      const value = m[3] ?? m[4];
      if (!hasText(value)) continue;
      const start = m.index + m[1].length + 2;
      out.push(tag.slice(pos, start), piece(value.replace(/&quot;/g, '"').replace(/&amp;/g, '&'), [value], [], '', true));
      pos = start + value.length;
    }
    out.push(tag.slice(pos));
    return out;
  }
  // Takes a template apart into raw text and translatable pieces. Text right after a tag with translate="no" stays as it is
  function split(template, context = '') {
    const s = template.map((t, i) => (i < template.length - 1 ? `${t}\uE000${i}\uE001` : t)).join('');
    const out = [];
    let short = '', parts = [], tags = [], pos = 0, fixed = false;
    const text = t => { short += t; parts.push(t); };
    const finish = () => {
      out.push(...(hasText(short) && !fixed ? [piece(short, parts, tags, context)] : parts));
      short = ''; parts = []; tags = []; fixed = false;
    };
    for (const m of s.matchAll(TAG)) {
      text(s.slice(pos, m.index));
      pos = m.index + m[0].length;
      const tag = m[2] ? splitTag(m[0]) : [m[0]];
      if (m[2] && INLINE.test(m[2])) {
        short += `<${m[1]}${m[2].toLowerCase()}>`;
        parts.push(...tag);
        if (!m[1]) tags.push(tag);
      } else { finish(); out.push(...tag); fixed = /\stranslate="no"/.test(m[0]); }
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
    let t = texts[x.key], n = 0;
    if (!t) { missing.add(x.key); return all(x.parts, w); }
    if (x.attributes) t = t.replace(/&/g, '&amp;').replace(/"/g, '&quot;');
    const before = t.startsWith('-') ? '' : x.before; // “Stash mode” → “Lager-Modus”: the text belongs to the word before it
    return before + insert(t, i => w[x.values[i]], whole => (x.tags[n] ? all(x.tags[n++], w) : whole)) + x.after;
  }

  function L(x, ...w) {
    if (Array.isArray(x)) {
      if (!texts) { let s = x[0]; for (let i = 0; i < w.length; i++) s += String(w[i]) + x[i + 1]; return s; }
      let z = cache.get(x);
      if (!z) cache.set(x, z = split(x));
      return all(z, w);
    }
    if (!texts || typeof x !== 'string') return x;
    const id = `${x}|${w[0] || ''}`;
    let z = pieces.get(id);
    if (!z) pieces.set(id, z = split([x], w[0]));
    return all(z, w);
  }

  // The code as the browser needs it for lang="…". It decides which shapes of the letters are used: “zh” alone stands for simplified Chinese
  const tag = code => ({ zh: 'zh-Hant', pt: 'pt-BR' })[code] || code;

  // “17 Dec”, with its year if that is known and not this one
  function day(month, date, year) {
    const other = year && +year !== new Date().getFullYear();
    return new Date(year || 2000, month - 1, date).toLocaleDateString(language.locale, other ? { ...dates, year: 'numeric' } : dates);
  }

  // Text from the server → translation, null if it is unknown. translation.py has the same rules for files and the log
  function translate(x) {
    if (!x.trim()) return x;
    if (fromServer.has(x)) return fromServer.get(x);
    const inner = y => translate(y) ?? y.replace(/\b(\d\d)\.(\d\d)\.(\d{4})? (?=\d\d:\d\d)/g, (_, d, m, year) => `${day(m, d, year)} `); // “17.12.2026 18:38”, without the year until December 2026
    const byPattern = list => {
      for (const p of list) {
        const m = x.match(p.rx);
        if (m) return insert(p.t, (i, raw) => { const w = p.values.includes(i) ? m[p.values.indexOf(i) + 1] : ''; return raw ? w : inner(w); }, g => g);
      }
      return null;
    };
    let r = messages[x] || texts?.[x] || byPattern(patterns.filter(p => p.t.includes('=}'))); // texts by the player first
    if (r == null && x.includes(', ')) { // enumeration: only if every part is known, otherwise it would tear sentences apart
      const z = x.split(', ').map(translate);
      if (z.every(y => y != null)) r = z.join(', ');
    }
    r ??= byPattern(patterns);
    if (r == null && x.includes(' · ')) r = x.split(' · ').map(inner).join(' · ');
    if (r == null && x.includes(OR)) r = x.split(OR).map(inner).join(` ${messages.or || 'or'} `);
    if (r == null && x.includes(CONTEXT)) r = x.split(CONTEXT)[0];
    if (fromServer.size > 5000) fromServer.clear();
    fromServer.set(x, r);
    return r;
  }
  function LS(x) {
    if (typeof x !== 'string') return x;
    const r = translate(x);
    if (r == null) missing.add('LS: ' + x);
    return r ?? x;
  }

  // Server texts for LS(): {text as the app made it: text in this language}. Besides the English texts of the code there are
  // the German ones that the app stored until December 2026
  function collect(own, german) {
    const out = {};
    const target = (part, english, old) => {
      let t = own?.[part]?.[english] || english.split('|')[0];
      for (const [, n] of old.matchAll(/\{(\d+)=\}/g)) t = t.replaceAll(`{${n}}`, `{${n}=}`); // text by the player: never translate it
      return t;
    };
    for (const part of own === german ? [] : ['texts', 'server']) {
      for (const [english, old] of Object.entries(german[part])) {
        if (!(part === 'server' ? /\{\d+[?!]|</ : /[{<]/).test(old)) out[old.replaceAll('=}', '}')] = target(part, english, old);
      }
    }
    for (const [english, old] of Object.entries(german.server)) out[english.replace('|', CONTEXT)] = target('server', english, old);
    return out;
  }

  // Activates a language. own: its file, null for English. german: de.json
  function activate(code, own, german) {
    language.code = code;
    language.locale = own ? own._locale || code : 'en-GB';
    dates = own?._date === '2-digit' ? { day: '2-digit', month: '2-digit' } : { day: 'numeric', month: 'short' };
    texts = own ? own.texts || {} : null;
    messages = german ? collect(own, german) : {};
    fromServer.clear(); missing.clear();
    patterns = Object.entries(messages).filter(([s]) => /\{\d+\}/.test(s)).map(([s, t]) => {
      const values = [...s.matchAll(/\{(\d+)\}/g)].map(m => +m[1]), fixed = s.split(/\{\d+\}/);
      const rx = fixed.map((y, i) => y.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') +
        (i === values.length ? '' : y.endsWith('+') || BEFORE_UNIT.test(fixed[i + 1]) ? '(-?[\\d.,]+)' : '(.*?)')).join('');
      return { rx: new RegExp(`^${rx}$`, 's'), values, t, size: fixed.join('').length };
    }).sort((a, b) => b.size - a.size); // the most precise pattern first
  }

  // “2026-12-18 11:20:05” → “18 Dec 11:20”, in other languages their usual notation
  function shortTime(z) {
    const [, year, month, date, time] = String(z ?? '').match(/^(\d{4})-(\d\d)-(\d\d)(?:[ T](\d\d:\d\d))?/) || [];
    return year ? day(month, date, year) + (time ? ` ${time}` : '') : String(z ?? '');
  }

  // Translates the fixed texts of the page. Has to run before other scripts remember elements.
  function page(...selectors) {
    if (!texts) return;
    for (const el of document.querySelectorAll(selectors.join(','))) el.innerHTML = L(el.innerHTML);
  }

  const language = { code: 'en', locale: 'en-GB', L, LS, shortTime, activate, page, missing, split, tag };
  activate('en', null, null);
  return language;
})();
const { L, LS, shortTime } = Language;

if (typeof module !== 'undefined') module.exports = Language;
else {
  window.Language = Language;
  if (window.LANGUAGE) { // inserted by the server when it delivers the page
    const { code, own, german } = window.LANGUAGE;
    Language.activate(code, own, german || own);
    document.documentElement.lang = Language.tag(code);
  }
}
