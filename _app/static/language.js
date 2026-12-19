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

const Sprache = (() => {
  const INLINE = /^(b|strong|em|code|kbd|a|br)$/i; // belong to the sentence, all other tags separate pieces of text
  const TAG = /<!--[\s\S]*?-->|<(\/?)([a-zA-Z][\w-]*)((?:[^<>"']|"[^"]*"|'[^']*')*)>/g;
  const ATTRIBUT = /\b(title|placeholder|aria-label|label|alt)=("([^"]*)"|'([^']*)')/g;
  const WERT = /\uE000(\d+)\uE001/g; // place of an inserted value
  const hatText = s => /\p{L}/u.test(s.replace(/<[^>]*>/g, '').replace(WERT, '').replace(/&\w+;/g, ''));
  let katalog = null, muster = [];
  const speicher = new WeakMap(), texte = new Map(), vomServer = new Map(), fehlend = new Set();

  // Piece of text → key with numbered placeholders. teile: the original (for missing translations), tags: its inline tags
  function stueck(kurz, teile, tags, attribut) {
    const werte = [];
    const key = kurz.replace(WERT, (_, i) => `{${werte.push(+i) - 1}}`).replace(/\s+/g, ' ').trim();
    return { key, werte, teile, tags, attribut, vor: kurz.match(/^\s*/)[0], nach: kurz.match(/\s*$/)[0] };
  }
  // Takes a tag apart into raw text and translatable attributes
  function tagZerlegen(tag) {
    const aus = [];
    let pos = 0;
    for (const m of tag.matchAll(ATTRIBUT)) {
      const wert = m[3] ?? m[4];
      if (!hatText(wert)) continue;
      const ab = m.index + m[1].length + 2;
      aus.push(tag.slice(pos, ab), stueck(wert.replace(/&quot;/g, '"').replace(/&amp;/g, '&'), [wert], [], true));
      pos = ab + wert.length;
    }
    aus.push(tag.slice(pos));
    return aus;
  }
  // Takes a template apart into raw text and translatable pieces
  function zerlegen(vorlage) {
    const s = vorlage.map((t, i) => (i < vorlage.length - 1 ? `${t}\uE000${i}\uE001` : t)).join('');
    const aus = [];
    let kurz = '', teile = [], tags = [], pos = 0;
    const text = t => { kurz += t; teile.push(t); };
    const abschliessen = () => {
      aus.push(...(hatText(kurz) ? [stueck(kurz, teile, tags)] : teile));
      kurz = ''; teile = []; tags = [];
    };
    for (const m of s.matchAll(TAG)) {
      text(s.slice(pos, m.index));
      pos = m.index + m[0].length;
      const tag = m[2] ? tagZerlegen(m[0]) : [m[0]];
      if (m[2] && INLINE.test(m[2])) {
        kurz += `<${m[1]}${m[2].toLowerCase()}>`;
        teile.push(...tag);
        if (!m[1]) tags.push(tag);
      } else { abschliessen(); aus.push(...tag); }
    }
    text(s.slice(pos));
    abschliessen();
    return aus;
  }

  const fuellen = (s, w) => s.replace(WERT, (_, i) => String(w[i]));
  const einsetzen = (t, wert, tag) => t.replace(/\{(\d+)([?!])([^{}]*)\}|\{(\d+)(=?)\}|<(b|strong|em|code|kbd|a|br)>/g, (ganz, n, art, zusatz, m, roh, name) =>
    name ? tag(ganz) : art ? ((art === '?') === !!String(wert(+n) ?? '') ? zusatz : '') : String(wert(+m, roh)));
  const alle = (teile, w) => teile.map(y => zeichnen(y, w)).join('');
  function zeichnen(x, w) {
    if (typeof x === 'string') return fuellen(x, w);
    let t = katalog.texte[x.key], n = 0;
    if (!t) { fehlend.add(x.key); return alle(x.teile, w); }
    if (x.attribut) t = t.replace(/&/g, '&amp;').replace(/"/g, '&quot;');
    return x.vor + einsetzen(t, i => w[x.werte[i]], ganz => (x.tags[n] ? alle(x.tags[n++], w) : ganz)) + x.nach;
  }

  function L(x, ...w) {
    if (Array.isArray(x)) {
      if (!katalog) { let s = x[0]; for (let i = 0; i < w.length; i++) s += String(w[i]) + x[i + 1]; return s; }
      let z = speicher.get(x);
      if (!z) speicher.set(x, z = zerlegen(x));
      return alle(z, w);
    }
    if (!katalog || typeof x !== 'string') return x;
    let z = texte.get(x);
    if (!z) texte.set(x, z = zerlegen([x]));
    return alle(z, w);
  }

  function LS(x, still = false) {
    if (!katalog || typeof x !== 'string' || !x.trim()) return x;
    if (vomServer.has(x)) return vomServer.get(x);
    const nachMuster = liste => {
      for (const p of liste) {
        const m = x.match(p.rx);
        if (m) return einsetzen(p.t, (i, roh) => { const w = m[p.werte.indexOf(i) + 1] ?? ''; return roh ? w : LS(w, true); }, g => g);
      }
      return null;
    };
    let r = katalog.server[x] || katalog.texte[x] || nachMuster(muster.filter(p => p.t.includes('=}'))); // texts by the player first
    if (r == null && x.includes(', ')) { // enumeration: only if every part can be translated, otherwise it would tear sentences apart
      const z = x.split(', ').map(y => [y, LS(y, true)]);
      if (z.every(([y, n]) => y !== n)) r = z.map(y => y[1]).join(', ');
    }
    r = r ?? nachMuster(muster);
    // combined texts: part by part, only used if something could be translated
    for (const t of [' · ', ', ']) {
      if (r != null || !x.includes(t)) continue;
      const z = x.split(t).map(y => LS(y, true)).join(t);
      if (z !== x) r = z;
    }
    // “A oder B” only in inserted values: whole sentences by the player must not be translated halfway
    if (r == null && still && x.includes(' oder ') && !/[.!?] /.test(x) && katalog.server.oder) r = x.split(' oder ').map(y => LS(y, true)).join(` ${katalog.server.oder} `);
    if (r == null && still) r = x.replace(/\b(\d\d)\.(\d\d)\. (?=\d\d:\d\d)/g, (_, t, mo) => `${new Date(2000, mo - 1, t).toLocaleDateString(sprache.locale, { day: 'numeric', month: 'short' })} `); // “17.12. 18:38”
    if (r == null) { fehlend.add('LS: ' + x); r = x; }
    if (vomServer.size > 5000) vomServer.clear();
    vomServer.set(x, r);
    return r;
  }

  // Activates a language file (null = German)
  function setzen(code, k) {
    sprache.code = code || 'de';
    katalog = k ? { texte: k.texte || {}, server: k.server || {} } : null;
    sprache.locale = k ? k._locale || code : 'de-DE';
    vomServer.clear(); fehlend.clear();
    muster = !k ? [] : Object.entries(katalog.server).filter(([s, t]) => t && /\{\d+\}/.test(s)).map(([s, t]) => {
      const werte = [];
      const rx = s.split(/(\{\d+\})/).map(y => (/^\{\d+\}$/.test(y) ? (werte.push(+y.slice(1, -1)), '(.*?)') : y.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))).join('');
      return { rx: new RegExp(`^${rx}$`, 's'), werte, t, laenge: s.replace(/\{\d+\}/g, '').length };
    }).sort((a, b) => b.laenge - a.laenge); // the most precise pattern first
  }

  // Fills up a language file with the English one (normally the server does that, the overlay program reads the files itself)
  const mischen = (en, k) => ({ ...k, ...Object.fromEntries(['texte', 'server'].map(t => [t, { ...en[t], ...Object.fromEntries(Object.entries(k[t] || {}).filter(x => x[1])) }])) });

  // “2026-12-18 11:20:05” → “18.12. 11:20”, in other languages their usual notation
  function zeitKurz(z) {
    z = String(z ?? '');
    if (!katalog) return `${z.slice(8, 10)}.${z.slice(5, 7)}. ${z.slice(11, 16)}`;
    const d = new Date(+z.slice(0, 4), +z.slice(5, 7) - 1, +z.slice(8, 10));
    return `${isNaN(d) ? z.slice(0, 10) : d.toLocaleDateString(sprache.locale, { day: 'numeric', month: 'short' })} ${z.slice(11, 16)}`;
  }

  // Translates the fixed texts of the page. Has to run before other scripts remember elements.
  function seite(...auswahl) {
    if (!katalog) return;
    for (const el of document.querySelectorAll(auswahl.join(','))) el.innerHTML = L(el.innerHTML);
  }

  const sprache = { code: 'de', locale: 'de-DE', L, LS, zeitKurz, setzen, seite, mischen, fehlend, zerlegen };
  return sprache;
})();
const { L, LS, zeitKurz } = Sprache;

if (typeof module !== 'undefined') module.exports = Sprache;
else {
  window.Sprache = Sprache;
  if (window.SPRACHE) { // inserted by the server when it delivers the page
    Sprache.setzen(window.SPRACHE.code, window.SPRACHE.katalog);
    document.documentElement.lang = window.SPRACHE.code;
  }
}
