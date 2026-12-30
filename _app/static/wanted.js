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
  return wantedParts(e, choice).slice(0, 2).map(p => p.say(wantedNumber(p))).join(' · ');
}
// “+5%”, or a range if the skills or the tiers of a modifier differ: “+5–20%”, for a cost “-5–20%”. If one of the skills gets worse: “-5% – +30%”
function wantedNumber(p, low = p.low, high = p.high) {
  const one = x => signSpan(x * p.way, p.less, p.unit);
  if (low === high) return one(high);
  return low < 0 ? `${one(low)} – ${one(high)}` : `<span class="plus">${p.way > 0 ? '+' : '-'}${fmt(low)}–${fmt(high)}${p.unit}</span>`;
}
// Everything that gets better, the most useful first: [{key, low, high, unit, say(number)}]. sign -1: everything that gets worse, with numbers above 0.
// What is chosen always comes first, because the list is sorted by it
function wantedParts(e, choice, sign = 1) {
  const all = e.skills.filter(s => !s.minion && 'hit' in s), one = all.filter(s => s.name === choice), skills = one.length ? one : all, totals = skills.map(s => pobTotal(s) * sign), parts = [];
  const fine = x => Math.round(x * 10) / 10, first = choice && (choice === 'survive' ? 'hits' : 'damage'), names = { es: LS('Energy Shield'), ward: LS('Runic Ward'), mana: L('Mana'), spirit: L('Spirit'), mana_regen: L('Mana regeneration'), life_regen: L('Life regeneration'),
    move: L('Movement Speed'), evade: L('Chance to evade'), deflect: L('Chance to deflect'), block: L('Chance to block'), stun: L('Stun Threshold') };
  let sum = 0;  // what it is worth on the whole, as wanted.value(): the average of the skills, with everything that gets worse
  const mean = each => each.reduce((n, x) => n + x, 0) / (each.length || 1);
  const add = (key, order, say, high, low = high, unit = '%', less = false, worth = order) => { sum += worth; if (high > 0) parts.push({ key, order, say, low, high, unit, less, way: less ? -sign : sign }); };
  add('damage', Math.max(...totals), x => L`Damage ${x}`, Math.max(...totals), Math.min(...totals), '%', false, mean(totals));  // from 0 if one of the skills has nothing of it
  const hits = fine(pobSurvive(e)) * sign;
  add('hits', pobSurvive(e) * sign, x => L`Largest hits ${x}`, hits);
  for (const o of e.other) {
    const x = (o.percent ?? o.points ?? 0) * sign;
    if (names[o.key]) add(o.key, 'of_life' in o ? o.of_life * 4 * sign : x * ('points' in o ? .7 : { move: 1, stun: .05, mana: .15, spirit: .1, mana_regen: .25 }[o.key] || 0), y => `${names[o.key]} ${y}`, x);  // as in wanted.value()
  }
  for (const [key, worth, say, unit] of [['projectiles', 10, x => L`Projectiles ${x}`, ''], ['area', .2, x => L`Area ${x}`], ['duration', .15, x => L`Duration ${x}`],
    ['cooldown', -.5, x => L`Cooldown ${x}`], ['cost', -.25, x => L`Mana cost ${x}`], ['life_cost', -1, x => L`Life cost ${x}`, '']]) {  // as in pob_calc.WORTH_SKILL
    const each = skills.map(s => (s[key] || 0) * sign * Math.sign(worth)), best = Math.max(...each);  // less cost is better
    add(key, best * Math.abs(worth), say, best, best, unit, worth < 0, mean(each) * Math.abs(worth));
  }
  // Whole numbers are enough. If small effects only help together, the biggest one stands there. The Stun Threshold comes with Life and says little then
  parts.sort((a, b) => (b.key === first) - (a.key === first) || b.order - a.order);
  const big = parts.filter(p => p.key === first || p.key !== 'stun' && (Math.round(p.high) || !p.unit)), round = p => p.unit && Math.round(p.high) ? Math.round : fine;
  const helps = fine(sum) >= .5;  // rounded once at the end, like on the server, which decides what stands in the list
  return (big.length ? big : parts.filter(p => helps || p.key === 'stun').slice(0, 1)).map(p => ({ ...p, low: round(p)(p.low), high: round(p)(p.high) })).filter(p => p.high > 0);
}
const wantedText = t => t.split(' / ').map(z => esc(range(G(z)))).join('<br>');

function drawWanted() {
  const box = $('#wanted'), d = WANTED;
  const waiting = d.pending ? L('<div class="quiet small thinking">Path of Building 2 is calculating</div>') : '';
  if (!d.pob) { redraw(box, ''); return; }
  if (d.pob.problems.length || d.missing) { redraw(box, infoBox([esc(pobSay(d.missing || d.pob.problems[0]))])); return; }
  if (!d.slots) { redraw(box, waiting); return; }
  const c = wantedChoice(), room = s => s.best[c] - s.own[c];
  const slots = d.slots.filter(s => s.best[c] >= 1).sort((a, b) => room(b) - room(a));
  redraw(box, L`<div class="near-choice"><select id="wanted-choice" title="With “Everything” the order is an estimate of the app, the numbers come from Path of Building 2." aria-label="Best for"><option value="">Everything</option>${d.skills.map(s => `<option value="${esc(s.name)}" ${s.name === c ? 'selected' : ''}>${L`Damage: ${esc(gameWord(s.name))}`}</option>`).join('')}
      <option value="survive" ${c === 'survive' ? 'selected' : ''}>Largest hits you survive</option></select></div>` +
    slots.map(s => {
      const rows = s.rows.filter(r => r.value[c] >= .5).sort((a, b) => b.value[c] - a.value[c]), first = s.first[c] && { ...s.rows[s.first[c].row], ...s.first[c] }, part = Math.max(0, Math.min(100, Math.round(s.own[c] / s.best[c] * 100)));
      const list = rows.slice(0, 6);
      if (first && !list.some(r => r.text === first.text)) list.push(s.rows[first.row]);
      return `<details class="want${first && first.text === list[0].text ? ' want-same' : ''}" ${stayOpen('want-' + s.slot)}><summary><b>${esc(LS(s.label))}</b><span class="want-bar" title="${esc(s.more ? L`Your item gives at least ${part}% of what the best modifiers together would give at level ${d.level}. What it adds to its runes is not counted completely.` : L`Your item gives ${part}% of what the best modifiers together would give at level ${d.level}.`)}"><i style="width:${part}%"></i></span>` +
        `<span class="want-first">${first ? `<span>${wantedText(first.text)}</span><span class="want-effect small">${wantedShort(first.effect, c)}</span>` : `<span class="quiet">${rows.some(r => !r.taken) ? L('Nothing else would help noticeably') : L('You have the best ones')}</span>`}</span></summary>` +
        `<div class="want-intro quiet small"${c ? '' : ` title="${esc(L('With “Everything” the order is an estimate of the app, the numbers come from Path of Building 2.'))}"`}>${L`If you replace ${esc(G(s.item))}, these would help most:`}</div>` +
        list.map(r => `<div class="want-row${r.have ? ' have' : ''}"><span>${r.have ? `<span class="plus" title="${esc(L`On your item: ${r.have.split(' / ').map(G).join(' / ')}`)}">✓</span> ` : ''}${wantedText(r.text)}</span><span class="want-effect small">${wantedShort(r.effect, c)}</span></div>`).join('') +
        `<div class="want-foot"><span class="quiet small">${s.unique ? L('Some of what a unique item does may not be counted') : ''}</span>${rows.some(r => r.search) ? `<button class="button small" data-want-search="${s.slot}">${L('Search string')}</button>` : ''}</div></details>`;
    }).join('') + (d.left_out ? `<div class="quiet small"><b>${esc(LS('Gloves'))}</b>: ${esc(namesOfGame(LS(d.left_out)))}</div>` : '') + waiting + pobNote());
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
