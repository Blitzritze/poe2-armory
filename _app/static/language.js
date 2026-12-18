'use strict';
// Sprachen der Oberfläche. Standard ist Englisch. Jede Sprache ist eine Datei in static/languages/, nur die deutschen Texte stehen
// direkt im Code und dienen als Schlüssel. Für Entwickler auf Englisch: docs/languages.md
//
//   L`<b>${n}</b> Items`   Vorlage: übersetzt die festen Textstücke und title/placeholder, eingesetzte Werte bleiben unberührt
//   L('Speichern')         einzelner Text, auch mit HTML
//   LS(text)               Text vom Server (Fehler, Hinweise, Beschriftungen), erkennt auch Texte mit eingesetzten Werten
//
// Schlüssel in der Sprachdatei ist der deutsche Text mit {0}, {1} … für die Werte. In der Übersetzung dürfen sie anders stehen
// oder fehlen. Mehrzahl: {0?s} schreibt „s“, wenn der Wert nicht leer ist, {0!s} wenn er leer ist. {0=} setzt einen Text vom
// Spieler unverändert ein (LS übersetzt sonst auch die eingesetzten Werte).
// Fehlt eine Übersetzung oder ist sie leer, erscheint der englische Text. Prüfen und neue Sprache anlegen: python tools/languages.py
// Wird im Browser, im Quest-Tracker und im Overlay-Programm (Node) benutzt.

const Sprache = (() => {
  const INLINE = /^(b|strong|em|code|kbd|a|br)$/i; // gehören zum Satz, alle anderen Tags trennen Textstücke
  const TAG = /<!--[\s\S]*?-->|<(\/?)([a-zA-Z][\w-]*)((?:[^<>"']|"[^"]*"|'[^']*')*)>/g;
  const ATTRIBUT = /\b(title|placeholder|aria-label|label|alt)=("([^"]*)"|'([^']*)')/g;
  const WERT = /\uE000(\d+)\uE001/g; // Platz eines eingesetzten Werts
  const hatText = s => /\p{L}/u.test(s.replace(/<[^>]*>/g, '').replace(WERT, '').replace(/&\w+;/g, ''));
  let katalog = null, muster = [];
  const speicher = new WeakMap(), texte = new Map(), vomServer = new Map(), fehlend = new Set();

  // Textstück → Schlüssel mit fortlaufenden Platzhaltern. teile: das Original (für fehlende Übersetzungen), tags: seine Inline-Tags
  function stueck(kurz, teile, tags, attribut) {
    const werte = [];
    const key = kurz.replace(WERT, (_, i) => `{${werte.push(+i) - 1}}`).replace(/\s+/g, ' ').trim();
    return { key, werte, teile, tags, attribut, vor: kurz.match(/^\s*/)[0], nach: kurz.match(/\s*$/)[0] };
  }
  // Tag in Rohtext und übersetzbare Attribute zerlegen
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
  // Vorlage in Rohtext und übersetzbare Stücke zerlegen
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
    let r = katalog.server[x] || katalog.texte[x] || nachMuster(muster.filter(p => p.t.includes('=}'))); // Texte vom Spieler zuerst
    if (r == null && x.includes(', ')) { // Aufzählung: nur, wenn sich jeder Teil übersetzen lässt, sonst zerreißt es Sätze
      const z = x.split(', ').map(y => [y, LS(y, true)]);
      if (z.every(([y, n]) => y !== n)) r = z.map(y => y[1]).join(', ');
    }
    r = r ?? nachMuster(muster);
    // zusammengesetzte Texte: Teile einzeln, übernommen nur, wenn sich etwas übersetzen ließ
    for (const t of [' · ', ', ']) {
      if (r != null || !x.includes(t)) continue;
      const z = x.split(t).map(y => LS(y, true)).join(t);
      if (z !== x) r = z;
    }
    // „A oder B“ nur in eingesetzten Werten: Ganze Sätze vom Spieler soll das nicht halb übersetzen
    if (r == null && still && x.includes(' oder ') && !/[.!?] /.test(x) && katalog.server.oder) r = x.split(' oder ').map(y => LS(y, true)).join(` ${katalog.server.oder} `);
    if (r == null && still) r = x.replace(/\b(\d\d)\.(\d\d)\. (?=\d\d:\d\d)/g, (_, t, mo) => `${new Date(2000, mo - 1, t).toLocaleDateString(sprache.locale, { day: 'numeric', month: 'short' })} `); // „17.12. 18:38“
    if (r == null) { fehlend.add('LS: ' + x); r = x; }
    if (vomServer.size > 5000) vomServer.clear();
    vomServer.set(x, r);
    return r;
  }

  // Sprachdatei aktivieren (null = Deutsch)
  function setzen(code, k) {
    sprache.code = code || 'de';
    katalog = k ? { texte: k.texte || {}, server: k.server || {} } : null;
    sprache.locale = k ? k._locale || code : 'de-DE';
    vomServer.clear(); fehlend.clear();
    muster = !k ? [] : Object.entries(katalog.server).filter(([s, t]) => t && /\{\d+\}/.test(s)).map(([s, t]) => {
      const werte = [];
      const rx = s.split(/(\{\d+\})/).map(y => (/^\{\d+\}$/.test(y) ? (werte.push(+y.slice(1, -1)), '(.*?)') : y.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))).join('');
      return { rx: new RegExp(`^${rx}$`, 's'), werte, t, laenge: s.replace(/\{\d+\}/g, '').length };
    }).sort((a, b) => b.laenge - a.laenge); // das genaueste Muster zuerst
  }

  // Sprachdatei mit der englischen auffüllen (macht sonst der Server, das Overlay-Programm liest die Dateien selbst)
  const mischen = (en, k) => ({ ...k, ...Object.fromEntries(['texte', 'server'].map(t => [t, { ...en[t], ...Object.fromEntries(Object.entries(k[t] || {}).filter(x => x[1])) }])) });

  // „2026-12-18 11:20:05“ → „18.12. 11:20“, in anderen Sprachen deren übliche Schreibweise
  function zeitKurz(z) {
    z = String(z ?? '');
    if (!katalog) return `${z.slice(8, 10)}.${z.slice(5, 7)}. ${z.slice(11, 16)}`;
    const d = new Date(+z.slice(0, 4), +z.slice(5, 7) - 1, +z.slice(8, 10));
    return `${isNaN(d) ? z.slice(0, 10) : d.toLocaleDateString(sprache.locale, { day: 'numeric', month: 'short' })} ${z.slice(11, 16)}`;
  }

  // Feste Texte der Seite übersetzen. Muss laufen, bevor andere Skripte sich Elemente merken.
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
  if (window.SPRACHE) { // setzt der Server beim Ausliefern der Seite ein
    Sprache.setzen(window.SPRACHE.code, window.SPRACHE.katalog);
    document.documentElement.lang = window.SPRACHE.code;
  }
}
