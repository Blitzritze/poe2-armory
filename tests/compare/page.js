// Runs in every page before the app: counts requests, shortens waiting times and bridges the overlay. Also the recorder itself.
(() => {
  let busy = 0, changed = 0, updated = 0, intervals = 0, hold = false, last = '';
  const pending = new Set(), interval = window.setInterval.bind(window), timeout = window.setTimeout.bind(window), clear = window.clearTimeout.bind(window);
  const realFetch = window.fetch;
  window.fetch = async (...a) => {
    const changes = a[1]?.method === 'POST';
    busy++;
    const done = () => { busy--; if (changes) changed = performance.now(); };
    try { const r = await realFetch(...a); r.clone().arrayBuffer().catch(() => {}).finally(() => timeout(done, 0)); return r; } catch (e) { done(); throw e; }
  };
  // Regular updates come more often, but never while a request is running or while the scenario operates the page (hold):
  // otherwise the result would depend on chance
  window.setInterval = (f, ms, ...a) => {
    if (ms === 1000) return 0; // once a second: clocks, they would never stand still
    if (ms === 2000) intervals++;
    return interval(async () => {
      if (busy || hold) return;
      const start = performance.now();
      await f(...a);
      if (ms === 2000) timeout(() => { updated = start; }, 0);
    }, ms / 8);
  };
  // Delayed actions such as saving: shorter, and the recording waits for them
  window.setTimeout = (f, ms, ...a) => {
    if (!(ms >= 300 && ms <= 1500)) return timeout(f, ms, ...a);
    const id = timeout(() => { pending.delete(id); f(...a); }, ms / 5);
    pending.add(id);
    return id;
  };
  window.clearTimeout = id => { pending.delete(id); clear(id); };

  window.__opened = [];
  window.open = u => { window.__opened.push(u); return null; };

  const tidy = s => String(s).replace(/\s+/g, ' ').trim();
  const PROPERTIES = ['color', 'background-color', 'background-image', 'background-size', 'background-position', 'border-top', 'border-right', 'border-bottom', 'border-left',
    'border-radius', 'box-shadow', 'text-shadow', 'font-family', 'font-size', 'font-weight', 'font-style', 'font-variant', 'line-height', 'letter-spacing', 'text-transform',
    'text-align', 'text-decoration', 'white-space', 'opacity', 'transform', 'filter', 'position', 'z-index', 'display', 'overflow-x', 'overflow-y', 'cursor', 'padding', 'margin',
    'fill', 'stroke', 'stroke-width', 'object-fit', 'outline', 'accent-color', 'pointer-events', 'mask-image', 'clip-path', 'content', 'mix-blend-mode', '-webkit-app-region', 'user-select'];
  const styleOf = (el, pseudo) => { const c = getComputedStyle(el, pseudo); return PROPERTIES.map(p => c.getPropertyValue(p)); };

  // Everything a player sees, in document order: text, tooltips, form values, size and look of every element, elements that stick out
  window.__look = (withLooks = true) => {
    const text = [], looks = [], wide = [];
    const walk = (el, at) => {
      if (el.nodeType === 3) { const t = tidy(el.data); if (t) text.push(t); return; }
      if (el.nodeType !== 1 || /^(script|style|noscript)$/i.test(el.tagName)) return;
      const cs = getComputedStyle(el);
      if (cs.visibility === 'hidden' || (cs.display !== 'contents' && !el.checkVisibility())) return; // also leaves out the content of closed sections
      const tag = el.tagName.toLowerCase(), r = el.getBoundingClientRect();
      for (const a of ['title', 'placeholder', 'alt', 'aria-label', 'label']) { const v = el.getAttribute(a); if (v) text.push(`[${a}] ${tidy(v)}`); }
      if (tag === 'input') text.push(`[${el.type}${el.disabled ? ' off' : ''}] ${/checkbox|radio/.test(el.type) ? el.checked : el.value}`);
      if (tag === 'textarea') text.push(`[text] ${el.value}`);
      if (tag === 'select') text.push(`[choice${el.disabled ? ' off' : ''}] ${el.selectedOptions[0]?.text}`);
      if (tag === 'button' && el.disabled) text.push('[off]');
      if (tag === 'details') text.push(el.open ? '[open]' : '[closed]');
      if (tag === 'img') text.push(`[image ${el.naturalWidth}x${el.naturalHeight}]`);
      if (tag === 'canvas') { let h = 0; for (const b of el.toDataURL()) h = (h * 31 + b.charCodeAt(0)) | 0; text.push(`[drawing ${el.width}x${el.height} ${h}]`); }
      if (withLooks) {
        const extra = ['::before', '::after'].map(p => styleOf(el, p)).filter(s => s[PROPERTIES.indexOf('content')] !== 'none');
        looks.push([`${at}${tag}`, [r.x, r.y, r.width, r.height].map(x => Math.round(x * 10) / 10).join(' '), styleOf(el).join('|'), ...extra.map(s => s.join('|'))]);
      }
      const p = el.parentElement;
      if (p && r.width && !/^(absolute|fixed)$/.test(cs.position) && !(el instanceof SVGElement)) {
        const q = p.getBoundingClientRect(), room = getComputedStyle(p).overflowX;
        if (room === 'visible' && (r.right > q.right + 1.5 || r.left < q.left - 1.5) && q.width) wide.push(`${tag} "${tidy(el.innerText || '').slice(0, 60)}" ${Math.round(r.width)} > ${Math.round(q.width)}`);
      }
      let n = 0;
      for (const c of el.childNodes) walk(c, `${at}${tag}${c.nodeType === 1 ? `[${n++}]` : ''}>`);
    };
    walk(document.body, '');
    return { text, looks, wide };
  };

  // Controls by their visible text, tooltip or placeholder, never by id or class
  // The buttons for the other weapon sets exist since 1.3.0. Without them the same number means the same button in every version
  const otherSet = el => /^(weapon|offhand)[23]$/.test(el.dataset.slot || '');
  window.__find = (labels, nth = 0, { start = false, inside = null, folded = false, tags = 'button, summary, a, label, input, textarea, select' } = {}) => {
    const want = labels.map(l => tidy(l).toLowerCase());
    const fits = s => { const t = tidy(s || '').toLowerCase(); return t && want.some(w => (start ? t.startsWith(w) : t === w)); };
    const all = [...(inside || document).querySelectorAll(tags)].filter(el => folded || el.checkVisibility({ visibilityProperty: true }) && !otherSet(el));
    return all.filter(el => fits(folded ? el.textContent : el.innerText) || fits(el.title) || fits(el.placeholder) || fits(el.getAttribute('aria-label')))[nth] || null;
  };
  // Opens everything a control is folded in: details, parts behind “More” and “?”, and the parts of the panel next to the tree
  window.__unfold = el => {
    for (let e = el; e && e !== document.body; e = e.parentElement) {
      if (e.tagName === 'DETAILS' && !e.open && el.closest('summary')?.parentElement !== e) e.open = true;
      if (!e.hidden) continue;
      if (e.matches('.tree-panel')) document.querySelector(`#tree-tabs [data-tree-tab="${e.dataset.panel}"]`).click();
      else if (e.id === 'tree-edit-bar') document.querySelector('#tree-edit-open').click();
      else if (e.id) document.querySelector(`[data-more="${e.id}"]`)?.click();
    }
  };
  const ready = () => !busy && !pending.size && (!intervals || updated > changed) && [...document.images].every(i => { if (!i.checkVisibility()) return true; i.loading = 'eager'; return i.complete; })
    && ![...document.querySelectorAll('canvas')].some(c => c.checkVisibility() && c.width < 2) && document.fonts.status === 'loaded';
  // At rest: ready and unchanged since the last call. From then on there are no updates until __go()
  window.__rest = () => {
    if (!document.body || !ready()) { last = ''; return false; }
    const now = `${document.body.innerText.length} ${document.body.innerHTML.length}`;
    if (now !== last) { last = now; return false; }
    hold = true;
    return true;
  };
  window.__go = () => { hold = false; last = ''; };
  window.__stale = () => { changed = performance.now(); };
  addEventListener('DOMContentLoaded', () => {
    const s = document.createElement('style'); s.textContent = '*, *::before, *::after { animation: none !important; transition: none !important; caret-color: transparent !important; }';
    document.head.append(s);
  });
})();
