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
  const all = e.skills.filter(s => !s.minion && 'hit' in s), skills = all.filter(s => s.name === choice), totals = (skills.length ? skills : all).map(pobTotal).map(Math.round), parts = [];
  if (totals.some(x => x > 0)) {  // from 0 if one of the skills has nothing of it
    const low = Math.min(...totals), high = Math.max(...totals);
    parts.push([high, L`Damage ${low === high ? percentSpan(high) : `<span class="plus">+${low}–${high}%</span>`}`]);
  }
  const hits = pobSurvive(e), names = { mana: L('Mana'), spirit: L('Spirit'), mana_regen: L('Mana regeneration'), life_regen: L('Life regeneration'), move: L('Movement Speed') };
  if (hits >= .5) parts.push([hits, L`Largest hits ${percentSpan(Math.round(hits))}`]);
  for (const o of e.other) if (names[o.key] && Math.round(o.percent || 0) > 0) parts.push([o.percent / (o.key === 'move' ? 1 : 4), `${names[o.key]} ${percentSpan(Math.round(o.percent))}`]);
  const stun = e.other.find(o => o.key === 'stun');  // comes with Life and says little then
  if (!parts.length && stun?.percent > 0) parts.push([0, `${L('Stun Threshold')} ${percentSpan(Math.round(stun.percent))}`]);
  return parts.sort((a, b) => b[0] - a[0]).slice(0, 2).map(p => p[1]).join(' · ');
}
const wantedText = t => t.split(' / ').map(z => esc(range(G(z)))).join('<br>');

function drawWanted() {
  const box = $('#wanted'), d = WANTED;
  const waiting = d.pending ? L('<div class="quiet small thinking">Path of Building 2 is calculating …</div>') : '';
  if (!d.pob) { box.innerHTML = ''; return; }
  if (d.pob.problems.length || d.missing) { box.innerHTML = infoBox([esc(LS(d.missing || d.pob.problems[0]))]); return; }
  if (!d.slots) { box.innerHTML = waiting; return; }
  const c = wantedChoice(), room = s => s.best[c] - s.own[c];
  const slots = d.slots.filter(s => s.best[c] >= 1).sort((a, b) => room(b) - room(a));
  box.innerHTML = L`<div class="near-choice"><select id="wanted-choice" title="Best for" aria-label="Best for"><option value="">Everything</option>${d.skills.map(s => `<option value="${esc(s.name)}" ${s.name === c ? 'selected' : ''}>${L`Damage: ${esc(gameWord(s.name))}`}</option>`).join('')}
      <option value="survive" ${c === 'survive' ? 'selected' : ''}>Largest hits you survive</option></select></div>` +
    slots.map(s => {
      const rows = s.rows.filter(r => r.value[c] >= .5).sort((a, b) => b.value[c] - a.value[c]), first = rows.find(r => !r.taken), part = Math.max(0, Math.min(100, Math.round(s.own[c] / s.best[c] * 100)));
      return `<details class="want" ${stayOpen('want-' + s.slot)}><summary><b>${esc(LS(s.label))}</b><span class="want-bar" title="${esc(L`Your item gives ${part}% of what the best modifiers together would give at level ${d.level}.`)}"><i style="width:${part}%"></i></span>` +
        `<span class="want-first">${first ? `<span>${wantedText(first.text)}</span><span class="want-effect small">${wantedShort(first.effect, c)}</span>` : `<span class="quiet">${L('You have the best ones')}</span>`}</span></summary>` +
        rows.slice(0, 6).map(r => `<div class="want-row${r.have ? ' have' : ''}"><span>${r.have ? `<span class="plus" title="${esc(L`On your item: ${r.have.split(' / ').map(G).join(' / ')}`)}">✓</span> ` : ''}${wantedText(r.text)}</span><span class="want-effect small">${wantedShort(r.effect, c)}</span></div>`).join('') +
        `<div class="want-foot"><span class="quiet small">${L`You wear: ${esc(G(s.item))}`}${s.unique ? '. ' + L('Some of what a unique item does may not be counted') : ''}</span>${rows.some(r => r.search) ? `<button class="button small" data-want-search="${s.slot}">${L('Search string')}</button>` : ''}</div></details>`;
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
  const texts = [...new Set(s.rows.filter(r => r.search && r.value[c] >= .5).sort((x, y) => y.value[c] - x.value[c]).map(r => r.search))].slice(0, 4);
  showTab('campaign');
  if (BUILDER) BUILDER.name = LS(s.label);
  openBuilder({ classes: [s.class], rarities: ['Magic', 'Rare'], rows: [{ mods: texts.map(text => ({ text, min: null })), not: false }] });
});
$('#wanted-part').addEventListener('toggle', () => window.loadWanted());
