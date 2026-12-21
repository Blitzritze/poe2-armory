'use strict';
// What passives and supports would change, calculated by Path of Building 2 (pob_calc.py). The numbers come after the page, a bit at a time.
//   window.pobTree()     after the sidebar of the passive tree has been drawn
//   window.pobSkills()   after the skills tab has been drawn

// Damage of one skill as a single number: more damage per hit and more hits per second together. In percent
const pobTotal = e => !e ? 0 : e.over_time != null ? e.over_time : ((1 + (e.hit || 0) / 100) * (1 + (e.speed || 0) / 100) - 1) * 100;
// The largest hits together: the average of all five kinds
const pobSurvive = p => p.defence.reduce((sum, d) => sum + (d.percent || 0), 0) / 5;
const pobParts = e => [[e.hit, x => L`Hit ${x}`], [e.over_time, x => L`Damage over time ${x}`], [e.speed, x => L`Speed ${x}`]].filter(([x]) => Math.abs(x || 0) >= .05).map(([x, f]) => f(percentSpan(x))).join(' · ');
const pobOff = () => L('<div class="quiet small">Path of Building 2 can calculate what is worth it. Switch it on in the Character tab. <button class="button mini" data-pob-open>Show</button></div>');

// Asks again until everything is there. Answers of an older question are ignored
function pobPoll(name, path, tab, show) {
  const mine = pobPoll[name] = {};
  const ask = async () => {
    if (pobPoll[name] !== mine || !$('#' + tab).classList.contains('active')) return;
    let d;
    try { d = await loadJson(path()); } catch { return; }
    if (pobPoll[name] !== mine) return;
    show(d);
    if (d.pending) setTimeout(ask, 900);
  };
  ask();
}

// ---------- Passive tree ----------
let pobNear = null;
window.pobTree = () => {
  const target = TREE.targetChoice;
  pobPoll('tree', () => '/api/pob-calc/tree' + (target ? '?target=' + encodeURIComponent(target) : ''), 'tab-tree', d => {
    for (const [k, x] of Object.entries(d.next || {})) {
      const el = $(`#tree-next [data-pob-node="${k}"]`);
      if (el) el.innerHTML = x.effect ? pobShort(x.effect, 1) + (x.full ? pobFull() : '') : '';
    }
    pobNear = d;
    renderPobNear();
  });
};
const pobFull = () => L(' <span class="quiet small" title="The app calculates with full Life and Mana. Without them this passive does less">only with full Life or Mana</span>');
function renderPobNear() {
  const box = $('#tree-near'), d = pobNear;
  if (!d.pob) { box.innerHTML = pobOff(); return; }
  if (d.pob.problems.length) { box.innerHTML = pobProblem() || infoBox([esc(LS(d.pob.problems[0]))]); return; }
  if (!d.near) { box.innerHTML = L('<div class="quiet small thinking">Path of Building 2 is calculating …</div>'); return; }
  // The skill with the most supports is the main one, until somebody chooses another
  const skills = d.skills.slice().sort((a, b) => b.supports - a.supports);
  let wish = null;
  try { wish = localStorage.getItem('armory-near'); } catch { /* private window */ }
  const chosen = wish === 'survive' || skills.some(s => s.name === wish) ? wish : skills[0]?.name || 'survive';
  const value = x => chosen === 'survive' ? pobSurvive(x.effect) : pobTotal(x.effect.skills.find(s => s.name === chosen));
  const best = d.near.map(x => ({ ...x, value: value(x) })).filter(x => x.value >= .5).sort((a, b) => b.value / b.way.length - a.value / a.way.length).slice(0, 8);
  box.innerHTML = L`<div class="near-choice"><label class="act-choice">Best for <select id="near-choice">${skills.map(s => `<option value="${esc(s.name)}" ${s.name === chosen ? 'selected' : ''}>${L`Damage: ${esc(gameWord(s.name))}`}</option>`).join('')}
      <option value="survive" ${chosen === 'survive' ? 'selected' : ''}>Largest hits you survive</option></select></label></div>` +
    best.map(x => {
      const n = TREE.K[x.id];
      return `<div class="tree-row near-row${TREE.way?.has(x.id) ? ' chosen' : ''}" data-node="${x.id}" data-way="${x.way.join(',')}"><span class="tree-point notable"></span><span class="tree-name"><b>${esc(n.name)}${x.target ? L(' <span class="near-target" title="Is in your target tree">★</span>') : ''}</b>` +
        `<span class="quiet small" title="${esc(n.values.join('\n'))}">${esc(n.values.join(' · '))}</span>${x.full ? pobFull() : ''}</span>` +
        `<span class="near-value">${percentSpan(Math.round(x.value * 10) / 10)}<span class="quiet small">${x.way.length === 1 ? L('1 point') : L`${x.way.length} points`}</span></span></div>`;
    }).join('') + (best.length ? '' : d.pending ? '' : L`<div class="quiet small">Nothing within ${d.reach} points makes a difference here.</div>`) +
    (d.pending ? L`<div class="quiet small thinking">Path of Building 2 is calculating … ${d.pending} left</div>` : '') +
    L('<div class="quiet small near-hint">Sorted by what every point brings, with everything on the way. The attributes on the way are not included. Click one to see the way. Your guide comes first: it also knows what you need later.</div>');
}
$('#tree-near').addEventListener('change', e => {
  if (e.target.id !== 'near-choice') return;
  try { localStorage.setItem('armory-near', e.target.value); } catch { /* private window */ }
  renderPobNear();
});
$('#tree-near').addEventListener('click', e => {
  const row = e.target.closest('[data-way]');
  if (!row) return;
  TREE.way = TREE.way?.has(row.dataset.node) ? null : new Set(row.dataset.way.split(','));
  renderPobNear(); draw();
});

// ---------- Skills ----------
window.pobSkills = () => pobPoll('skills', () => '/api/pob-calc/skills', 'tab-skills', d => {
  $('#skills-pob').innerHTML = !d.pob ? pobOff() : d.pob.problems.length ? pobProblem() : d.pending ? L('<div class="quiet small thinking">Path of Building 2 is calculating …</div>') : '';
  for (const [id, x] of Object.entries(d.skills || {})) {
    const box = $(`#skills-list [data-skill="${id}"]`);
    if (!box) continue;
    for (const el of $$('[data-support]', box)) {
      const own = x.own[el.dataset.support], other = x.others.find(o => o.name === el.dataset.support), e = own || other?.effect;
      if (!own && !other || !e && !Object.values(x.own).some(Boolean)) continue;  // the skill itself does no damage
      const total = Math.round(pobTotal(e) * 10) / 10;
      el.innerHTML = Math.abs(total) >= .1 ? ' ' + percentSpan(total) : own ? L(' <span class="quiet">no damage</span>') : '';
      el.title = Math.abs(total) >= .1 ? pobParts(e).replace(/<[^>]+>/g, '') : L('It can still be good: duration, area, ailments and similar effects are not part of the damage');
    }
    const least = Math.min(...Object.values(x.own).map(pobTotal)), better = x.others.filter(o => pobTotal(o.effect) >= 1 && (o.replaces || pobTotal(o.effect) > least)).sort((a, b) => pobTotal(b.effect) - pobTotal(a.effect)).slice(0, 3);
    const line = $('.sk-better', box);
    if (line) line.innerHTML = better.length ? L`<span class="quiet">Would add damage:</span> ` + better.map(o => `<span class="nowrap">${esc(G(o.name))} ${percentSpan(Math.round(pobTotal(o.effect) * 10) / 10)}${o.replaces ? L` <span class="quiet">(instead of ${esc(G(o.replaces))})</span>` : ''}${o.guide ? L(' <span class="near-target" title="Your guide takes it as well">★</span>') : ''}</span>`).join(' · ') : '';
  }
});
