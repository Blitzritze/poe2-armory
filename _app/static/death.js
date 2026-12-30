'use strict';
// What killed you: read from a screenshot of the window “Death Summary” (deaths.py on the server), and what would have helped.
//   window.loadDeath()       after the campaign has been drawn. It only asks while the part is open
//   window.loadDeath(time)   the summary of this time. It stays until the next picture is read, otherwise it is the latest

let DEATH_TIME, DEATH_LATEST;
const DAMAGE = () => ({ physical: L('Physical'), ...ELEM });
window.loadDeath = (time = DEATH_TIME) => {
  DEATH_TIME = time;
  if ($('#death-part').open) pobPoll('death', () => '/api/death' + (time ? '?time=' + encodeURIComponent(time) : ''), 'tab-campaign', drawDeath);
};
function deathHow(s, how) {  // only what the numbers say for sure
  if (!s.damage) return L('<div class="quiet small">The numbers next to the bars could not be read, so only the shares are known.</div>');
  const each = Math.round(s.damage / s.hits), part = Math.round(each / s.pool * 100);
  const all = !s.seconds || !s.hits ? L`<b>${fmt(s.damage)}</b> damage.` : s.hits === 1 ? L`<b>${fmt(s.damage)}</b> damage in ${fmt(s.seconds)} second${s.seconds === 1 ? '' : 's'}, 1 hit.` : L`<b>${fmt(s.damage)}</b> damage in ${fmt(s.seconds)} second${s.seconds === 1 ? '' : 's'}, ${s.hits} hits.`;
  const say = how === 'many' ? L`Many hits one after the other: on average ${fmt(each)}, that is ${part}% of your Life and Energy Shield. One of them can still have been much larger.` : how !== 'big' ? '' :
    s.hits === 1 ? L`One big hit: that is ${part}% of your Life and Energy Shield.` : s.hits < 5 ? L`Few big hits: on average ${fmt(each)}, that is ${part}% of your Life and Energy Shield.` : L`Big hits: on average ${fmt(each)}, that is ${part}% of your Life and Energy Shield.`;
  return `<div>${all} ${say}</div>`;
}
function deathHelp(h, d) {
  const name = `<span class="e-${h.kind}">${DAMAGE()[h.kind]}</span>`, percent = x => percentSpan(Math.round(x)), rows = [];
  if (h.resistance != null && h.resistance < 75) rows.push(pobRow(L`Your resistance is ${h.resistance}% now`, `<span class="minus">${L`${75 - h.resistance}% missing`}</span>`));
  for (const k of h.kept) rows.push(pobRow(L`<b>${esc(G(k.name))}</b> from your kept items (${esc(LS(k.label))})`, percent(k.percent)));
  for (const m of h.mods) rows.push(pobRow(`${m.text.split(' / ').map(z => esc(range(G(z)))).join('<br>')} <span class="quiet small">${m.slots.map(s => esc(LS(s))).join(', ')}</span>`, percent(m.percent)));
  const armour = h.kind === 'physical' && d.how === 'many' ? L('<div class="quiet small">Armour helps more against many small hits than against one big hit.</div>') : '';
  if (!rows.length && !armour && !d.pending) return '';
  return `<h4 class="char-h">${L`What helps against it: ${name}`}</h4>` + (h.kept.length || h.mods.length ? L('<div class="quiet small">How much larger a single hit of this kind could be that you survive.</div>') : '') +
    `<div class="deltas">${rows.join('')}</div>` + armour + (d.pending ? L('<div class="quiet small thinking">Path of Building 2 is calculating</div>') : '') + (h.kept.length || h.mods.length ? pobNote() : '');
}
function drawDeath(d) {
  const s = d.summary, newer = DEATH_LATEST && d.latest > DEATH_LATEST;
  DEATH_LATEST = d.latest;
  if (newer && DEATH_TIME && DEATH_TIME !== d.latest) { DEATH_TIME = undefined; window.loadDeath(); return; }  // another window has read the summary of a newer death
  $('#death-when').textContent = s ? [shortTime(s.time), s.area ? G(s.area) : '', L`Level ${s.level}`].filter(Boolean).join(' · ') : L('Nothing read yet');
  if (!s) { $('#death').innerHTML = ''; return; }
  const kinds = DAMAGE(), wide = Math.max(...s.kinds.map(k => k.share / (1 - Math.min(k.mitigated, .99)))), part = x => (x / wide * 100).toFixed(1);
  const bars = s.kinds.map(k => {
    const all = k.share / (1 - Math.min(k.mitigated, .99));
    return `<div class="death-row"><b><span class="e-${k.kind}">${fmt(Math.round(k.share * 100))}% ${kinds[k.kind]}</span></b><span class="death-bar e-${k.kind}"><i style="width:${part(k.share)}%"></i><u style="width:${part(all - k.share)}%"></u></span><span class="quiet small">${k.mitigated == null ? '' : L`${Math.round(k.mitigated * 100)}% mitigated`}</span></div>`;  // null: the bar could not be read
  }).join('');
  const same = d.main ? d.earlier.filter(x => x === d.main).length : 0;
  $('#death').innerHTML = bars + deathHow(s, d.how) + (d.earlier.length > 1 && same > 1 ? `<div class="quiet small">${L`${kinds[d.main]} was the main damage in ${same} of your last ${d.earlier.length} summaries.`}</div>` : '') + deathHelp(d.help, d);
}
async function readDeath(b) {
  const picture = await chooseScreenshot(L('It should show the whole window “Death Summary” of the game.'));
  if (!picture) return;
  b.disabled = true;
  $('#death-message').innerHTML = L('<span class="thinking">Reading the picture</span>');
  try {
    const { summary, latest } = await api('/api/death', picture);
    DEATH_LATEST = latest;
    $('#death-message').innerHTML = '';
    window.loadDeath(summary?.time);  // a picture you have chosen can be older than the latest one
  } catch (err) { $('#death-message').innerHTML = `<span class="error">${esc(LS(err.message))}</span>`; }
  b.disabled = false;
}
$('#death-read').addEventListener('click', e => readDeath(e.currentTarget));
$('#death-part').addEventListener('toggle', () => window.loadDeath());
