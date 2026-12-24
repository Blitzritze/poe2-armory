'use strict';
// What to look for: the modifiers that would help this character most, slot by slot. Path of Building 2 calculates them (wanted.py on the server).
//   window.loadWanted(on)   after the numbers of the character have been drawn, on: there are any. It only asks while the part is open

let WANTED = null;
const wantedChoice = () => {  // the same choice as in the passive tree would be a surprise here: most people want everything first
  let wish = '';
  try { wish = localStorage.getItem('armory-wanted') || ''; } catch { /* private window */ }
  return wish === 'survive' || WANTED.skills.some(s => s.name === wish) ? wish : '';
};
window.loadWanted = (on = !$('#wanted-part').hidden) => {
  $('#wanted-part').hidden = !on;  // whoever does not use Path of Building 2 sees nothing of it
  if (!on || !$('#wanted-part').open) return;
  pobPoll('wanted', () => '/api/pob-calc/wanted', 'tab-character', d => {
    WANTED = d;
    drawWanted();
  });
};
// The two biggest effects in a few words, the damage of all skills together
function wantedShort(e, choice) {
  return wantedParts(e, choice).slice(0, 2).map(p => p.say(p.low === p.high ? percentSpan(p.high) : `<span class="plus">+${p.low}–${p.high}%</span>`)).join(' · ');
}
// Everything that gets better, the most useful first: [{key, low, high, say(number)}]. sign -1: everything that gets worse, with numbers above 0
function wantedParts(e, choice, sign = 1) {
  const all = e.skills.filter(s => !s.minion && 'hit' in s), one = all.filter(s => s.name === choice), skills = one.length ? one : all, totals = skills.map(s => Math.round(pobTotal(s) * sign)), parts = [];
  const add = (order, key, say, high, low = high) => parts.push({ order, key, say, low, high });
  if (totals.some(x => x > 0)) add(Math.max(...totals), 'damage', x => L`Damage ${x}`, Math.max(...totals), Math.min(...totals));  // from 0 if one of the skills has nothing of it
  const hits = pobSurvive(e) * sign, names = { mana: L('Mana'), spirit: L('Spirit'), mana_regen: L('Mana regeneration'), life_regen: L('Life regeneration'), move: L('Movement Speed'),
    evade: L('Chance to evade'), deflect: L('Chance to deflect'), block: L('Chance to block') };
  if (hits >= .5) add(hits, 'hits', x => L`Largest hits ${x}`, Math.round(hits));
  for (const o of e.other) {
    const x = (o.percent ?? o.points ?? 0) * sign;
    if (names[o.key] && Math.round(x) > 0) add('of_life' in o ? o.of_life * 4 * sign : 'points' in o ? x * .7 : x / (o.key === 'move' ? 1 : 4), o.key, y => `${names[o.key]} ${y}`, Math.round(x));
  }
  for (const [key, worth] of Object.entries({ projectiles: 10, area: .2, duration: .15, cooldown: -.5, cost: -.25, life_cost: -1 })) {  // as in pob_calc.WORTH_SKILL
    const best = skills.map(s => Math.round(s[key] || 0)).sort((a, b) => (b - a) * worth * sign)[0] || 0;
    if (best * worth * sign > 0) add(best * worth * sign, key, () => pobSide({ [key]: best })[0], Math.abs(best));  // with its own sign: less cost is better
  }
  const stun = e.other.find(o => o.key === 'stun');  // comes with Life and says little then
  if (!parts.length && stun?.percent * sign > 0) add(0, 'stun', x => `${L('Stun Threshold')} ${x}`, Math.round(stun.percent * sign));
  return parts.sort((a, b) => b.order - a.order);
}
const wantedText = t => t.split(' / ').map(z => esc(range(G(z)))).join('<br>');

function drawWanted() {
  const box = $('#wanted'), d = WANTED;
  const waiting = d.pending ? L('<div class="quiet small thinking">Path of Building 2 is calculating</div>') : '';
  if (!d.pob) { box.innerHTML = ''; return; }
  if (d.pob.problems.length || d.missing) { box.innerHTML = infoBox([esc(LS(d.missing || d.pob.problems[0]))]); return; }
  if (!d.slots) { box.innerHTML = waiting; return; }
  const c = wantedChoice(), room = s => s.best[c] - s.own[c];
  const slots = d.slots.filter(s => s.best[c] >= 1).sort((a, b) => room(b) - room(a));
  box.innerHTML = L`<div class="near-choice"><select id="wanted-choice" title="Best for" aria-label="Best for"><option value="">Everything</option>${d.skills.map(s => `<option value="${esc(s.name)}" ${s.name === c ? 'selected' : ''}>${L`Damage: ${esc(gameWord(s.name))}`}</option>`).join('')}
      <option value="survive" ${c === 'survive' ? 'selected' : ''}>Largest hits you survive</option></select></div>` +
    slots.map(s => {
      const rows = s.rows.filter(r => r.value[c] >= .5).sort((a, b) => b.value[c] - a.value[c]), first = s.first[c] && { ...s.rows[s.first[c].row], ...s.first[c] }, part = Math.max(0, Math.min(100, Math.round(s.own[c] / s.best[c] * 100)));
      const list = rows.slice(0, 6);
      if (first && !list.some(r => r.text === first.text)) list.push(s.rows[first.row]);
      return `<details class="want${first && first.text === list[0].text ? ' want-same' : ''}" ${stayOpen('want-' + s.slot)}><summary><b>${esc(LS(s.label))}</b><span class="want-bar" title="${esc(L`Your item gives ${part}% of what the best modifiers together would give at level ${d.level}.`)}"><i style="width:${part}%"></i></span>` +
        `<span class="want-first">${first ? `<span>${wantedText(first.text)}</span><span class="want-effect small">${wantedShort(first.effect, c)}</span>` : `<span class="quiet">${rows.some(r => !r.taken) ? L('Nothing else would help noticeably') : L('You have the best ones')}</span>`}</span></summary>` +
        `<div class="want-intro quiet small">${L`If you replace ${esc(G(s.item))}, these would help most:`}</div>` +
        list.map(r => `<div class="want-row${r.have ? ' have' : ''}"><span>${r.have ? `<span class="plus" title="${esc(L`On your item: ${r.have.split(' / ').map(G).join(' / ')}`)}">✓</span> ` : ''}${wantedText(r.text)}</span><span class="want-effect small">${wantedShort(r.effect, c)}</span></div>`).join('') +
        `<div class="want-foot"><span class="quiet small">${s.unique ? L('Some of what a unique item does may not be counted') : ''}</span>${rows.some(r => r.search) ? `<button class="button small" data-want-search="${s.slot}">${L('Search string')}</button>` : ''}</div></details>`;
    }).join('') + waiting + pobNote();
}
$('#wanted').addEventListener('change', e => {
  if (e.target.id !== 'wanted-choice') return;
  try { localStorage.setItem('armory-wanted', e.target.value); } catch { /* private window */ }
  drawWanted();
});
// One of the best four is enough, otherwise the search would find nothing
$('#wanted').addEventListener('click', e => {
  const b = e.target.closest('[data-want-search]');
  if (!b) return;
  const s = WANTED.slots.find(x => x.slot === b.dataset.wantSearch), c = wantedChoice();
  const first = s.first[c] && s.rows[s.first[c].row], rows = s.rows.filter(r => r.value[c] >= .5).sort((x, y) => y.value[c] - x.value[c]);
  const texts = [...new Set([first, ...rows].map(r => r?.search).filter(Boolean))].slice(0, 4);
  showTab('campaign');
  if (BUILDER) BUILDER.name = LS(s.label);
  openBuilder({ classes: [s.class], rarities: ['Magic', 'Rare'], rows: [{ mods: texts.map(text => ({ text, min: null })), not: false }] });
});
$('#wanted-part').addEventListener('toggle', () => window.loadWanted());
