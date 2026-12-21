'use strict';
// The loot tab answers first: one line with what an item brings and costs, then the most important values, everything else on a click.
// The points come from the server (item_summary.py), the heaviest first.
//   summaryLine(va)    the answer for one slot
//   pointChips(va)     the most important values
//   allNumbers(va, …)  the whole comparison, folded up
const MOST_POINTS = 4;  // of each kind, the others are in the list of all numbers
const nextAct = n => (n > 6 ? L('in the endgame') : L`in Act ${n}`);
const signed = (x, unit = '') => `${x > 0 ? '+' : ''}${fmt(x)}${unit}`;

function pointHtml(p, line = false) {  // line: as a part of the sentence
  const value = x => (line ? x : `<b>${x}</b>`);
  if (p.kind === 'damage') {
    const v = p.low === p.high ? value(signed(p.low, '%')) : L`${value(signed(p.low))} to ${value(signed(p.high, '%'))}`;
    return p.name ? L`${esc(gameWord(p.name))}: damage ${v}` : L`Damage ${v}`;
  }
  if (p.kind === 'skill') return `${esc(gameWord(p.name))}: ${p.good ? L('works with this weapon') : L('does not work with this weapon')}`;
  if (p.kind === 'physical') return L`Largest physical hit ${value(signed(p.percent, '%'))}`;
  if (p.kind === 'resistance') {
    const e = ELEM[p.element];
    if (!line) return `<span class="e-${p.element}">${e}</span> ${p.before} → <b>${p.after}%</b>`;
    return p.good ? L`${e} rises to ${p.after}% ${nextAct(p.act)}` : L`${e} falls to ${p.after}% ${nextAct(p.act)}`;
  }
  return `${p.key === 'life_eq' ? L('Life') : esc(LS(p.label))} ${value(signed(Math.round((p.after - p.before) * 10) / 10, p.unit || ''))}`;
}
function blockedLine(b) {
  if (b.attr === 'level') return b.own ? L`You cannot wear it yet: needs level ${b.needs}, you are level ${b.has}` : L`${esc(S.slot_label[b.slot] ? LS(S.slot_label[b.slot]) : needName(b.name))} needs level ${b.needs}, you are level ${b.has}`;
  const attr = G(ATTR[b.attr]);
  return b.own ? L`You cannot wear it: needs ${b.needs} ${attr}, you would have ${b.has}`
    : L`You could no longer use ${esc(needName(b.name))}: needs ${b.needs} ${attr}, you would have ${b.has}`;
}
function summaryLine(va) {
  const s = va.summary, list = side => side.slice(0, 2).map(p => pointHtml(p, true)).join(', ');
  switch (s.tone) {
    case 'blocked': return `<span class="minus">⚠ ${blockedLine(s.blocked)}</span>`;
    case 'effect': return s.effect_before ? L`${esc(G(s.effect))} instead of ${esc(G(s.effect_before))}` : L`Another effect: ${esc(G(s.effect))}`;
    case 'better': return L`<span class="plus">Better:</span> ${list(s.gains)}`;
    case 'mostly_better': return L`<span class="plus">Mostly better:</span> ${list(s.gains)}`;
    case 'worse': return L`<span class="minus">Worse:</span> ${list(s.losses)}`;
    case 'mostly_worse': return L`<span class="minus">Mostly worse:</span> ${list(s.losses)}`;
    case 'mixed': return L`${pointHtml(s.gains[0], true)}, but ${pointHtml(s.losses[0], true)}`;
    default: return L('<span class="quiet">No change to the tracked stats</span>');
  }
}
function pointChips(va) {
  const chips = (side, cls) => side.slice(0, MOST_POINTS).map(p => `<span class="point ${cls}">${pointHtml(p)}</span>`).join('');
  const html = chips(va.summary.gains, 'up') + chips(va.summary.losses, 'down') + (va.pob?.pending ? L('<span class="point thinking">Damage is being calculated</span>') : '');
  return html ? `<div class="points">${html}</div>` : '';
}
// Warnings that the answer does not say already
const otherWarnings = va => va.warnings.filter(w => w !== va.summary.blocked?.text).map(w => `<div class="warning small">⚠ ${esc(namesOfGame(LS(w)))}</div>`).join('');

function allNumbers(va, key) {
  const act = S.calculated.act, now = va.resi.filter(x => x.act === act), next = va.resi.filter(x => x.act === act + 1), infos = va.infos || [], more = va.more || [], pob = pobHtml(va.pob);
  if (!va.deltas.length && !va.resi.length && !infos.length && !more.length && !pob) return '';
  return `<details class="all-numbers" ${keptOpen(key)}><summary>${L('All numbers')}</summary><div class="deltas">` +
    va.deltas.map(x => deltaRow(esc(LS(x.label)), x.before, x.after, x.unit, x.lower_is_better)).join('') +
    now.map(x => deltaRow(`<span class="e-${x.element}">${ELEM[x.element]}</span>`, x.before, x.after, '%')).join('') + '</div>' +
    (next.length ? L`<div class="quiet small">In Act ${act + 1}: ${next.map(x => `${ELEM[x.element]} ${x.before} → ${x.after}`).join(' · ')}</div>` : '') +
    infos.map(i => `<div class="var-info small">${esc(LS(i))}</div>`).join('') + pob +
    (more.length ? L`<details class="more" ${keptOpen(key + ':more')}><summary>More stats (${more.length})</summary>` +
      more.map(x => `<div class="delta"><span>${esc(LS(x.label))}</span><span class="vn">${x.before.map(fmt).join('–')} → ${x.after.map(fmt).join('–')}</span></div>`).join('') +
      L('<div class="quiet small">Total across all equipped items. Whether a stat matters depends on the build; the AI gets the same list.</div></details>') : '') + '</details>';
}

// What is open stays open when the list is drawn again, for example because the numbers of Path of Building 2 have arrived
const openParts = new Set();
const keptOpen = key => `data-open="${esc(key)}" ${openParts.has(key) ? 'open' : ''}`;
document.addEventListener('toggle', e => { const k = e.target.dataset?.open; if (k) openParts[e.target.open ? 'add' : 'delete'](k); }, true);
// “More” shows what is needed less often: data-more has the id of that part
const moreButton = (id, cls = 'small') => `<button class="button ${cls} more-button" data-more="${id}" aria-expanded="${openParts.has(id)}">${L('More', 'button')}</button>`;
document.addEventListener('click', e => {
  const b = e.target.closest('[data-more]'), part = b && document.getElementById(b.dataset.more);
  if (!part) return;
  part.hidden = !part.hidden;
  b.setAttribute('aria-expanded', String(!part.hidden));
  openParts[part.hidden ? 'delete' : 'add'](b.dataset.more);
});
