// Runs in the page for layout.py: which texts do not fit? Looks at what is drawn, not at the code.
// window.__fit(area) → { problems: [[kind, place, text, by how many pixels]], lines: { place: number of lines } }
(() => {
  const tidy = s => String(s).replace(/\s+/g, ' ').trim();
  const INLINE = /^(inline|contents|ruby)$/;
  // The place of an element without its text, the same in every language
  const place = (el, root) => {
    const out = [];
    for (; el && el !== root.parentElement && el.tagName !== 'BODY'; el = el.parentElement) {
      if (INLINE.test(getComputedStyle(el).display) && !el.id) continue;
      if (el.id) { out.unshift(`#${el.id}`); break; }
      const name = el.tagName.toLowerCase() + [...el.classList].slice(0, 2).map(c => `.${c}`).join('');
      out.unshift(`${name}:${[...(el.parentElement?.children || [])].indexOf(el)}`);
    }
    return out.join('>') || 'body';
  };
  // Width of a text in a form field, which has no boxes of its own
  const pen = document.createElement('canvas').getContext('2d');
  const widthOf = (text, el) => {
    const c = getComputedStyle(el);
    pen.font = `${c.fontStyle} ${c.fontWeight} ${c.fontSize} ${c.fontFamily}`;
    return pen.measureText(text).width + text.length * (parseFloat(c.letterSpacing) || 0);
  };
  const room = el => { const c = getComputedStyle(el); return el.clientWidth - parseFloat(c.paddingLeft) - parseFloat(c.paddingRight); };

  window.__fit = selector => {
    const root = (selector && document.querySelector(selector)) || document.body, problems = [], lines = {}, pieces = [], seen = new Map();
    const styles = new Map(), boxes = new Map();
    const css = el => styles.get(el) || styles.set(el, getComputedStyle(el)).get(el);
    const box = el => boxes.get(el) || boxes.set(el, el.getBoundingClientRect()).get(el);
    const at = el => seen.get(el) || seen.set(el, place(el, root)).get(el);
    const report = (kind, el, text, by) => problems.push([kind, at(el), tidy(text).slice(0, 90), Math.round(by)]);
    const shown = el => el.checkVisibility({ visibilityProperty: true, opacityProperty: true }) && !el.closest('script, style, noscript, option, datalist, svg');

    // The part of the window in which something can be seen at all: the rest of a list is scrolled away below its frame
    const visible = el => {
      const v = { l: -1e9, r: 1e9, t: -1e9, b: 1e9 };
      for (let a = el; a && a !== document.body; a = a.parentElement) {
        if (!/auto|scroll|hidden|clip/.test(`${css(a).overflowX}${css(a).overflowY}`)) continue;
        const q = box(a);
        Object.assign(v, { l: Math.max(v.l, q.left), r: Math.min(v.r, q.right), t: Math.max(v.t, q.top), b: Math.min(v.b, q.bottom) });
      }
      return v;
    };
    const add = (p, v) => { if (p.r > v.l && p.l < v.r && p.b > v.t && p.t < v.b) pieces.push({ ...p, l: Math.max(p.l, v.l), r: Math.min(p.r, v.r), t: Math.max(p.t, v.t), b: Math.min(p.b, v.b) }); };

    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n; (n = walker.nextNode());) {
      const el = n.parentElement, text = tidy(n.data);
      if (!text || !shown(el)) continue;
      const range = document.createRange();
      range.selectNodeContents(n);
      const rects = [...range.getClientRects()].filter(r => r.width > 1 && r.height > 1);
      if (!rects.length) continue;
      let own = el;
      while (own !== root && INLINE.test(css(own).display)) own = own.parentElement;
      const seenPart = visible(own);
      for (const r of rects) add({ n, own, text, l: r.left, r: r.right, t: r.top + r.height * .2, b: r.bottom - r.height * .2 }, seenPart);

      const left = Math.min(...rects.map(r => r.left)), right = Math.max(...rects.map(r => r.right));
      const top = Math.min(...rects.map(r => r.top + r.height * .15)), bottom = Math.max(...rects.map(r => r.bottom - r.height * .15));
      for (let a = own, out = false; a; a = a.parentElement) {
        const c = css(a), q = box(a);
        if (a === document.body || INLINE.test(c.display)) { if (a === root) break; continue; }
        const x = Math.max(right - q.right, q.left - left), y = Math.max(bottom - q.bottom, q.top - top);
        if (/hidden|clip/.test(c.overflowX) && x > 1.5) { report('cut off', a, text, x); break; }
        if (/hidden|clip/.test(c.overflowY) && y > 1.5) { report('cut off at the bottom', a, text, y); break; }
        if (/auto|scroll/.test(`${c.overflowX}${c.overflowY}`)) {
          if (x > 1.5 && a.scrollWidth > a.clientWidth + 1) report('has to be scrolled sideways', a, text, x);
          break; // what is further down can be reached by scrolling
        }
        if (!out && x > 1.5) { report('sticks out', a, text, x); out = true; }
        if (!out && y > 3) { report('sticks out at the bottom', a, text, y); out = true; }
        if (a === root) break;
      }
      // Short labels on one line in German: more lines elsewhere push everything around them apart
      const label = el.closest('button, th, h1, h2, h3, h5, figcaption, .plate, .mode-name, .verdict, .tag, .panel-title, .cf-txt, .mc-label, .sk-name, .sk-level, .sk-box, .setup-required');
      if (label) {
        const tops = [...new Set(rects.map(r => Math.round(r.top / 6)))].length;
        lines[at(label)] = Math.max(lines[at(label)] || 0, tops);
      }
    }

    for (const el of root.querySelectorAll('input, select, textarea')) {
      if (!shown(el)) continue;
      const text = el.tagName === 'SELECT' ? el.selectedOptions[0]?.text : el.tagName === 'TEXTAREA' ? '' : el.value || el.placeholder;
      if (text && !/checkbox|radio|range|file/.test(el.type)) {
        const by = widthOf(text, el) - room(el) + (el.tagName === 'SELECT' ? 4 : 0);
        if (by > 1.5) report(el.tagName === 'SELECT' ? 'choice cut off' : el.value ? 'value cut off' : 'hint in the field cut off', el, text, by);
      }
      const q = box(el);
      add({ n: el, own: el, text: `[${el.tagName.toLowerCase()}]`, l: q.left, r: q.right, t: q.top + 2, b: q.bottom - 2 }, visible(el));
    }

    // Two texts on top of each other
    pieces.sort((a, b) => a.t - b.t);
    const pairs = new Set();
    pieces.forEach((p, i) => {
      for (let j = i + 1; j < pieces.length && pieces[j].t < p.b - 1; j++) {
        const q = pieces[j], x = Math.min(p.r, q.r) - Math.max(p.l, q.l), y = Math.min(p.b, q.b) - q.t;
        if (p.n === q.n || x < 3 || y < 2 || p.own.contains(q.n) && p.own !== q.own && p.n.nodeType === 1 || q.own.contains(p.n) && q.n.nodeType === 1) continue;
        const key = `${at(p.own)}|${at(q.own)}`;
        if (pairs.has(key)) continue;
        pairs.add(key);
        problems.push(['overlaps', [at(p.own), at(q.own)].sort().join(' + '), `${p.text.slice(0, 45)} / ${q.text.slice(0, 45)}`, Math.round(x)]);
      }
    });
    const page = document.scrollingElement;
    if (page.scrollWidth > page.clientWidth + 1) problems.push(['the page is too wide', 'body', '', page.scrollWidth - page.clientWidth]);
    const bar = document.querySelector('header.topbar');
    if (bar && root === document.body) lines['the header'] = Math.round(bar.getBoundingClientRect().height / 8);
    return { problems, lines };
  };
})();
