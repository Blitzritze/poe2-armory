'use strict';
// What is folded up in every tab. What you have opened stays open when a list is drawn again, for example because new numbers have arrived.
//   <details ${stayOpen(key)}>   remembers whether it is open
//   moreButton(id)               shows and hides the element with this id: what is needed less often
//   helpButton(id)               the same as a small “?”: an explanation you read once
//   redraw(box, html)            draws a list again without taking anything away from under the mouse or the keyboard
//   busy(button, on)             a button that does nothing while its answer is on the way, instead of “disabled”
const openParts = new Set();
const stayOpen = key => `data-open="${esc(key)}" ${openParts.has(key) ? 'open' : ''}`;
const moreButton = (id, cls = 'small') => `<button class="button ${cls} more-button" data-more="${id}" aria-expanded="${openParts.has(id)}">${L('More', 'button')}</button>`;
const helpButton = id => `<button class="help-button" data-more="${id}" aria-expanded="${openParts.has(id)}" title="${esc(L('Explanation'))}" aria-label="${esc(L('Explanation'))}">?</button>`;
document.addEventListener('toggle', e => { const k = e.target.dataset?.open; if (k) openParts[e.target.open ? 'add' : 'delete'](k); }, true);
document.addEventListener('click', e => {
  const b = e.target.closest('[data-more]'), part = b && document.getElementById(b.dataset.more);
  if (!part) return;
  part.hidden = !part.hidden;
  b.setAttribute('aria-expanded', String(!part.hidden));
  openParts[part.hidden ? 'delete' : 'add'](b.dataset.more);
});

// Lists that are drawn again while numbers arrive. Answers of the AI in there stay. The same content is not drawn at all, and nothing changes while a button of the mouse or a key is held down in there:
// a click only counts if it ends on the element it began on.
const drawn = new WeakMap(), held = { by: null, waiting: new Map() }, FOCUSABLE = 'a[href], button, input, select, textarea, summary, [tabindex]';
function redraw(box, html) {
  const plain = html.replace(/(data-open="[^"]*") open(?=[ >])/g, '$1 ');  // what you have opened yourself is no other answer
  held.waiting.delete(box);
  if (drawn.get(box) === plain && box.firstChild) return;
  if (held.by && box.contains(held.by)) { held.waiting.set(box, html); return; }
  const open = new Map([...box.querySelectorAll('details[data-open]')].map(d => [d.dataset.open, d.open])), active = document.activeElement;
  const top = x => x.getBoundingClientRect().top, focus = active && active !== box && box.contains(active) ? placeIn(box, active) : null, caret = [active?.selectionStart, active?.selectionEnd];
  const seen = focus ? active : [...box.querySelectorAll('[data-open]')].find(x => top(x) >= 0), anchor = seen && (focus || placeIn(box, seen)), before = seen && top(seen);
  const answers = [...box.querySelectorAll('.ai-answer[id]')].filter(x => x.firstChild).map(x => [x.id, x.innerHTML]);  // they are written into the list later
  drawn.set(box, plain);
  box.innerHTML = html;
  for (const [id, text] of answers) { const x = document.getElementById(id); if (x) x.innerHTML = text; }
  for (const d of box.querySelectorAll('details[data-open]')) if (open.has(d.dataset.open)) d.open = open.get(d.dataset.open);
  const same = focus && (atPlace(box, focus) || nextFocus(box));
  same?.focus({ preventScroll: true });
  if (same && caret[0] != null && same.type === active.type) same.setSelectionRange(...caret);  // somebody is typing
  const now = anchor && atPlace(box, anchor);
  if (now && Math.abs(top(now) - before) >= 1) scrolling(box).scrollTop += top(now) - before;  // the list above it has become longer or shorter
  oneStop(box);
}
// The same for something that is filled in later: it is drawn again in any case
function drawAgain(box, html) { drawn.delete(box); redraw(box, html); }
// Where an element is, so that it is found again after drawing: its id, or the how manyth it is in what can be unfolded around it
function placeIn(box, x) {
  const part = x.closest('[data-open]'), inside = part && part !== box && box.contains(part), from = inside ? part : box;
  return { id: x.id, place: x.dataset.place, does: whatItDoes(x), key: inside ? part.dataset.open : null, n: x === part ? -1 : [...from.querySelectorAll(FOCUSABLE)].indexOf(x) };
}
// “Tick quest abc” is still the same after the list has got another order
const whatItDoes = x => [...x.attributes || []].filter(a => a.name === 'value' || a.name.startsWith('data-')).map(a => `${a.name}=${a.value}`).join(' ');
function atPlace(box, p) {
  const mine = p.id && document.getElementById(p.id);
  if (mine) return mine;
  const from = p.key === null ? box : [...box.querySelectorAll('[data-open]')].find(x => x.dataset.open === p.key);
  const same = from && p.place && [...from.querySelectorAll('[data-place]')].find(x => x.dataset.place === p.place), all = [...from?.querySelectorAll(FOCUSABLE) || []];
  const alike = p.does && !p.place ? all.filter(x => whatItDoes(x) === p.does) : [];
  return same || (alike.length === 1 ? alike[0] : from && (p.n < 0 ? from : all[Math.min(p.n, all.length - 1)]));  // a row that is gone: the next one
}
// The first one behind this element, if it is gone or has nothing for the keyboard any more
const nextFocus = x => [...document.querySelectorAll(FOCUSABLE)].find(y => x.compareDocumentPosition(y) & Node.DOCUMENT_POSITION_FOLLOWING && !x.contains(y) && !y.disabled && y.tabIndex >= 0 && y.getClientRects().length);
// The button of something that is on its way does nothing until it is there. If it was switched off, it would lose the focus
const busy = (b, on = true) => { if (b) on ? b.setAttribute('aria-disabled', 'true') : b.removeAttribute('aria-disabled'); };
document.addEventListener('click', e => { if (e.target.closest('[aria-disabled="true"]')) { e.preventDefault(); e.stopImmediatePropagation(); } }, true);
function scrolling(x) {
  for (let p = x.parentElement; p; p = p.parentElement) if (p.scrollHeight > p.clientHeight && /auto|scroll/.test(getComputedStyle(p).overflowY)) return p;
  return document.scrollingElement;
}
// Slots and rows, each with data-place: Tab leads into a box of them once, to the one where you were last. The arrow keys, Home and End move in it, Enter and Space click
const placeOf = new WeakMap(), ARROWS = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
function oneStop(box) {
  const all = [...box.querySelectorAll('[data-place]')], here = all.find(x => x.dataset.place === placeOf.get(box)) || all[0];
  for (const x of all) x.tabIndex = x === here ? 0 : -1;
}
// The next one in this direction: the nearest, and what is not in the same line counts as further away
function nextPlace(all, x, [dx, dy]) {
  const middle = r => [r.left + r.width / 2, r.top + r.height / 2], from = x.getBoundingClientRect(), [x0, y0] = middle(from);
  let best = null, least = Infinity;
  for (const y of all) {
    const r = y.getBoundingClientRect(), [x1, y1] = middle(r), ahead = (x1 - x0) * dx + (y1 - y0) * dy;
    const aside = dx ? Math.max(0, r.top - from.bottom, from.top - r.bottom) + Math.abs(y1 - y0) / 10 : Math.max(0, r.left - from.right, from.left - r.right) + Math.abs(x1 - x0) / 10;
    if (r.width && ahead > 1 && ahead + 4 * aside < least) { best = y; least = ahead + 4 * aside; }
  }
  return best;
}
function arrowKeys(box) {
  box.addEventListener('focusin', e => { if (e.target.dataset.place) { placeOf.set(box, e.target.dataset.place); oneStop(box); } });
  box.addEventListener('keydown', e => {
    const x = e.target;
    if (!x.dataset.place || e.ctrlKey || e.altKey || e.metaKey || e.shiftKey) return;
    const click = e.key === 'Enter' || e.key === ' ', all = [...box.querySelectorAll('[data-place]')];
    const to = ARROWS[e.key] ? nextPlace(all, x, ARROWS[e.key]) : e.key === 'Home' ? all[0] : e.key === 'End' ? all.at(-1) : null;
    if (!click && !to) return;
    e.preventDefault();
    if (to) to.focus();
    else if (!e.repeat) { held.by = null; x.click(); }  // the click is over, so nothing has to wait for the key to come up
  });
  // After a click with the mouse no frame for the keyboard, it would come back with every window that is closed
  box.addEventListener('click', e => { if (e.detail && document.activeElement?.dataset.place) document.activeElement.blur(); }, true);
}
function letGo() {
  if (!held.by) return;
  held.by = null;
  setTimeout(() => { if (!held.by) for (const [box, html] of [...held.waiting]) redraw(box, html); });  // after the click
}
for (const e of ['pointerdown', 'keydown']) document.addEventListener(e, x => { if (e !== 'keydown' || [' ', 'Enter'].includes(x.key)) { held.by = x.target; held.key = e === 'keydown'; } }, true);
document.addEventListener('pointermove', x => { if (!held.key && !x.buttons) letGo(); }, true);  // a list of choices keeps the end of the click for itself
for (const e of ['pointerup', 'pointercancel', 'keyup', 'blur']) window.addEventListener(e, letGo, e !== 'blur');
