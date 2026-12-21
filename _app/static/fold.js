'use strict';
// What is folded up in every tab. What you have opened stays open when a list is drawn again, for example because new numbers have arrived.
//   <details ${stayOpen(key)}>   remembers whether it is open
//   moreButton(id)               shows and hides the element with this id: what is needed less often
//   helpButton(id)               the same as a small “?”: an explanation you read once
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
