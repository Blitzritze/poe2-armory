'use strict';
// What passives and supports would change, calculated by Path of Building 2 (pob_calc.py). The numbers come after the page, a bit at a time.
//   window.pobTree()     after the sidebar of the passive tree has been drawn
//   window.pobSkills()   after the skills tab has been drawn
//   window.pobGoOn(id)   after a tab has been opened, with the id of its section

// Damage of one skill as a single number: more damage per hit and more hits per second together. In percent, rounded as in pob_calc.total(), which decides what helps
const pobTotal = e => !e ? 0 : e.over_time != null ? e.over_time : Math.round(((1 + (e.hit || 0) / 100) * (1 + (e.speed || 0) / 100) - 1) * 1000) / 10;
// The largest hits together: the average of all five kinds
const pobSurvive = p => p.defence.reduce((sum, d) => sum + (d.percent || 0), 0) / 5;
const pobParts = e => [[e.hit, x => L`Hit ${x}`], [e.over_time, x => L`Damage over time ${x}`], [e.speed, x => L`Speed ${x}`]].filter(([x]) => Math.abs(x || 0) >= .05).map(([x, f]) => f(percentSpan(x))).concat(pobSide(e)).join(' · ');

// Asks again until everything is there. While another tab is open it stops, pobGoOn() starts it again. Answers of an older question are ignored
function pobPoll(name, path, tab, show, errors = name === 'swap') {
  const mine = pobPoll[name] = { tab, stopped: null };
  const ask = async () => {
    if (pobPoll[name] !== mine) return;
    if (!$('#' + tab).classList.contains('active')) { mine.stopped = ask; return; }
    let d;
    try { d = await api(path()); } catch (e) { if (errors) show({ error: e.message }); return; }
    if (pobPoll[name] !== mine) return;
    show(d);
    if (d.pending) setTimeout(ask, 900);
  };
  ask();
}
function pobGoOn(tab) {
  for (const p of Object.values(pobPoll)) {
    if (p?.tab !== tab || !p.stopped) continue;  // null: a question that was closed
    const ask = p.stopped;
    p.stopped = null;
    ask();
  }
}

// ---------- Passive tree ----------
let pobNear = null;
window.pobTree = () => {
  pobNodes.clear();
  if (pobNodeAsked) { const { k } = pobNodeAsked; pobNodeAsked = null; pobNodeTip(k); }  // the tooltip is waiting for its numbers: ask once more
  if (TREE.way) chooseWay(treeOf('current').nodes[TREE.way.at(-1)] ? null : TREE.way.filter(k => !treeOf('current').nodes[k]));  // something was taken in the meantime
  const target = TREE.targetChoice;
  pobPoll('tree', () => '/api/pob-calc/tree' + (target ? '?target=' + encodeURIComponent(target) : ''), 'tab-tree', d => {
    for (const [k, x] of Object.entries(d.next || {})) {
      const el = $(`#tree-next [data-pob-node="${k}"]`);
      if (el) el.innerHTML = x.effect ? pobShort(x.effect, 1) + (x.full ? pobFull() : '') + pobPartly(x.ignored, [k]) : '';
    }
    pobNear = d;
    renderPobNear();
  });
};
const pobNearValue = e => (pobNearValue.chosen || 'survive') === 'survive' ? pobSurvive(e) : pobTotal(e.skills.find(s => s.name === pobNearValue.chosen));
const pobFull = () => L(' <span class="quiet small" title="The app calculates with full Life and Mana. Without them this passive does less">only with full Life or Mana</span>');
// The other side of a notable: what the skill costs with it, and its area
const nearSide = (e, chosen) => {
  const s = e.skills.find(x => x.name === chosen) || e.skills.find(x => x.cost || x.life_cost), side = s ? pobSide(s) : [];
  return side.length ? `<span class="small">${side.join(' · ')}</span>` : '';
};
// Lines of these passives as the game writes them. The words that come with an answer are those of items, and many of these lines are only in the tree
function asInTree(lines, nodes) {
  const there = {}, pairs = (english, shown) => { if (english.length === shown.length) english.forEach((z, i) => { there[z] = shown[i]; }); };
  for (const n of nodes.map(k => TREE.K[k])) { pairs(n.s, n.values); pairs(n.s.join('\n').split('\n'), n.values.join('\n').split('\n')); }  // one value can have several lines
  return lines.map(z => there[z] || G(z));
}
// Lines of passives that Path of Building 2 does not understand: the passive can be better than its numbers
const pobPartly = (lines, way) => lines?.length ? ` <span class="quiet small" title="${esc(asInTree(lines, way).join('\n'))}">${L('not everything is counted')}</span>` : '';
// The way begins at a point that you have only taken for one weapon set
const pobOneSet = n => n ? ` <span class="quiet small">${n === 1 ? L('only in weapon set 1') : L('only in weapon set 2')}</span>` : '';
const pobIgnored = (lines, k) => lines?.length ? `<div class="tt-grey pob-ignored">${L`Not counted: ${esc(asInTree(lines, [k]).join('; '))}`}</div>` : '';
function renderPobNear() {
  const box = $('#tree-near'), d = pobNear;
  $('#tree-near-part').hidden = !d.pob;  // whoever does not use Path of Building 2 sees nothing of it
  if (!d.pob) { redraw(box, ''); return; }
  if (d.pob.problems.length) { redraw(box, pobProblem() || infoBox([esc(pobSay(d.pob.problems[0]))])); return; }
  if (!d.near) { redraw(box, L('<div class="quiet small thinking">Path of Building 2 is calculating</div>')); return; }
  // The skill with the most supports is the main one, until somebody chooses another
  const skills = d.skills.slice().sort((a, b) => b.supports - a.supports);
  let wish = null;
  try { wish = localStorage.getItem('armory-near'); } catch { /* private window */ }
  const chosen = wish === 'survive' || skills.some(s => s.name === wish) ? wish : skills[0]?.name || 'survive';
  pobNearValue.chosen = chosen;
  const value = x => pobNearValue(x.effect);
  // The way that brings the most for every point, it does not have to be the shortest
  let cheap = false;
  try { cheap = localStorage.getItem('armory-near-cheap') === '1'; } catch { /* private window */ }
  const dearer = w => w.effect.skills.some(s => (s.cost > .5 || s.life_cost > 0) && (chosen === 'survive' || s.name === chosen));
  const next = TREE.info?.next || [];  // these are above already
  const best = d.near.filter(x => !next.includes(x.id)).map(x => ({ ...x, ways: x.ways.filter(w => !cheap || !dearer(w)) })).filter(x => x.ways.length)
    .map(x => ({ ...x, ...x.ways.map(w => ({ ...w, value: value(w) })).reduce((a, b) => b.value / b.way.length > a.value / a.way.length + 1e-9 ? b : a) })).filter(x => x.value >= .5).sort((a, b) => b.value / b.way.length - a.value / a.way.length).slice(0, 8);
  redraw(box, L`<div class="near-choice"><select id="near-choice" title="Best for" aria-label="Best for">${skills.map(s => `<option value="${esc(s.name)}" ${s.name === chosen ? 'selected' : ''}>${L`Damage: ${esc(gameWord(s.name))}`}</option>`).join('')}
      <option value="survive" ${chosen === 'survive' ? 'selected' : ''}>Largest hits you survive</option></select>
      <label class="tree-follow" title="Nothing that makes the skill cost more"><input type="checkbox" id="near-cheap" ${cheap ? 'checked' : ''}> <span>No extra cost</span></label></div>` +
    best.map(x => {
      const n = TREE.K[x.id];
      return `<div class="tree-row near-row${TREE.way?.at(-1) === x.id ? ' chosen' : ''}" data-node="${x.id}" data-way="${x.way.join(',')}"><span class="tree-point notable"></span><span class="tree-name" data-place="${x.id}" tabindex="-1" role="button" aria-pressed="${TREE.way?.at(-1) === x.id}"><b>${esc(n.name)}${x.target ? L(' <span class="near-target" title="Is in your target tree">★</span>') : ''}</b>` +
        `<span class="quiet small" title="${esc(n.values.join('\n'))}">${esc(n.values.join(' · '))}</span>${nearSide(x.effect, chosen)}${pobOneSet(x.set)}${x.full ? pobFull() : ''}${pobPartly(x.ignored, x.way)}</span>` +
        `<span class="near-value">${percentSpan(Math.round(x.value * 10) / 10)}<span class="quiet small">${x.way.length === 1 ? L('1 point') : L`${x.way.length} points`}</span></span></div>`;
    }).join('') + (best.length ? '' : d.pending ? '' : L`<div class="quiet small">Nothing within ${d.reach} points makes a difference here.</div>`) +
    (d.pending ? L`<div class="quiet small thinking">Path of Building 2 is calculating, ${d.pending} left</div>` : '') +
    pobNote());
}
$('#tree-near').addEventListener('change', e => {
  try {
    if (e.target.id === 'near-choice') localStorage.setItem('armory-near', e.target.value);
    if (e.target.id === 'near-cheap') localStorage.setItem('armory-near-cheap', e.target.checked ? '1' : '');
  } catch { /* private window */ }
  renderPobNear();
  if (!TREE.way) return;
  // The list can show another way to the same passive now, and other points are the easiest to do without
  const goal = TREE.way.at(-1), row = $$('#tree-near [data-way]').find(z => z.dataset.node === goal);
  chooseWay(row?.dataset.way.split(',') || e.target.id === 'near-choice' && pobBestWay(goal)?.way || TREE.way);
});
$('#tree-near').addEventListener('click', e => {
  const row = e.target.closest('[data-way]');
  if (!row) return;
  chooseWay(String(TREE.way) === row.dataset.way ? null : row.dataset.way.split(','));
});

// ---------- The way that was clicked: are there enough points, and which ones could be taken back? ----------
let pobSwap = null;
window.chooseWay = way => {
  if (String(way) !== String(TREE.way)) pobSwap = null;  // the same way again: what is known stays until the new numbers are there
  TREE.way = way?.length ? way : null;
  if (pobNear) renderPobNear();
  renderWay(); draw();
  if (!TREE.way) { pobPoll.swap = null; return; }
  pobPoll('swap', () => `/api/pob-calc/swap?way=${way.join(',')}&skill=${encodeURIComponent(pobNearValue.chosen === 'survive' ? '' : pobNearValue.chosen || '')}`, 'tab-tree', d => { pobSwap = d; renderWay(); });
};
const pointsText = (n, kind) => kind === 'ascendancy' ? L`${n} ascendancy point${n === 1 ? '' : 's'}` : n === 1 ? L('1 point') : L`${n} points`;
function renderWay() {
  const box = $('#tree-way'), way = TREE.way, d = pobSwap;
  box.hidden = !way;
  if (!way) return;
  const goal = TREE.K[way.at(-1)], count = {};
  let r = L`<div class="way-title"><b>${esc(goal.name)}</b><button class="button mini" data-way-close title="Close" aria-label="Close">×</button></div>`;
  if (!d || d.error) { drawAgain(box, r + (d ? `<div class="error small">${esc(LS(d.error))}</div>` : '')); return; }
  r += L`<div class="small">Costs <b>${pointsText(d.need, d.kind)}</b>. You have <b>${d.free}</b> free now and can still get ${Math.max(0, d.left - d.free)} more (at most ${d.most}).</div>`;
  if (d.over) r += L`<div class="warning small">⚠ That is ${d.over} more than possible, even at level 100. Something has to go.</div>`;
  else if (d.missing && d.level) r += L`<div class="small">Without taking anything back you have enough from level <b>${d.level}</b> on, or earlier with points from quests.</div>`;
  if (d.missing && d.pob) {
    if (d.pending) r += L('<div class="quiet small thinking">Path of Building 2 looks for the points you can most easily do without</div>');
    else if (d.remove === null) r += L('<div class="small">There are not enough points that can be taken back without losing the connection or a requirement of your gear.</div>');
    else if (d.remove) {
      r += L`<div class="way-head">Or take back ${pointsText(d.remove.reduce((n, g) => n + pointsFor(g.nodes), 0), d.kind)}, these cost you the least:</div>`;
      r += d.remove.map(g => {
        const names = {};
        for (const k of g.nodes) names[TREE.K[k].name] = (names[TREE.K[k].name] || 0) + 1;
        return `<div class="tree-row way-back" data-node="${g.nodes[0]}" data-back="${g.nodes.join(',')}"><span class="tree-point ${TREE.K[g.nodes[0]].t}"></span><span class="tree-name" data-place="${g.nodes[0]}" tabindex="-1" role="button"><b>${Object.entries(names).map(([n, c]) => (c > 1 ? c + '× ' : '') + esc(n)).join(', ')}</b>` +
          `${pobShort(g.effect, 1)}${g.hidden.length ? `<span class="quiet small">${L`The numbers do not show: ${esc(asInTree(g.hidden, g.nodes).join('; '))}`}</span>` : ''}</span></div>`;
      }).join('');
      r += L('<div class="way-head">What is left of it all in all:</div>') + `<div class="way-sum small">${pobShort(d.effect, 1, true).map(z => `<div>${z}</div>`).join('') || L('No change to damage and largest hits')}</div>`;
      if (d.too_few?.length) r += L`<div class="warning small">⚠ Then you would not have enough ${d.too_few.map(a => ATTR_NAME[a]).join(', ')} for your gear or your gems. An attribute on the way can make up for it.</div>`;
    }
  }
  drawAgain(box, r + (d.remove ? pobNote() : ''));
}
$('#tree-way').addEventListener('click', e => { if (e.target.closest('[data-way-close]')) chooseWay(null); });

// The tooltip of a passive. The numbers are asked for when the mouse rests on it for a moment
const pobNodes = new Map();
let pobNodeTimer = 0, pobNodeAsked = null;  // {k}: the passive it asks for. Every move of the mouse draws the tooltip again, and one question at a time is enough
function pobNodeTip(k) {
  if (!pobInfo?.ok || /start/.test(TREE.K[k].t)) return '';
  if (!pobNodes.has(k) && pobNodeAsked?.k !== k) {
    clearTimeout(pobNodeTimer);
    const mine = pobNodeAsked = { k };
    pobNodeTimer = setTimeout(() => pobAskNode(mine), 90);
  }
  return `<div class="tt-divider"></div><div class="tt-pob small">${pobNodeText(k)}</div>`;
}
async function pobAskNode(mine) {
  const k = mine.k, over = () => { if (pobNodeAsked === mine) pobNodeAsked = null; };
  if (pobNodeAsked !== mine) return;
  if (TREE.hover !== k) return over();
  let d;
  try { d = await api('/api/pob-calc/node?id=' + k); } catch { return over(); }
  if (pobNodeAsked !== mine) return;
  if (d.pending) { setTimeout(() => pobAskNode(mine), 150); return; }
  over();
  pobNodes.set(k, d);
  const el = $('.tt-pob', tip);
  if (TREE.hover === k && el) { el.innerHTML = pobNodeText(k); hoverWay(k); if (TREE.mouse) treeTipPos(TREE.mouse); }
}
// Several ways: the one that brings the most for every point to the skill or the hits chosen under “Strong notables nearby”, otherwise to anything else
function pobBestWay(k) {
  const all = e => pobSurvive(e) + Math.max(0, ...e.skills.map(pobTotal)), each = (w, f) => Math.round(f(w.effect) / w.way.length * 10);
  return (pobNodes.get(k)?.ways || []).filter(w => w.effect).sort((a, b) => each(b, pobNearValue) - each(a, pobNearValue) || each(b, all) - each(a, all) || a.way.length - b.way.length)[0];
}
// In the tooltip: is the way too long for the points that are left until the maximum?
function pointsLeft(k, way) {
  const p = TREE.points?.[TREE.K[k].a ? 'ascendancy' : 'passive'];
  return p && pointsFor(way) > p.left ? L`<div class="warning">⚠ You can only get ${p.left} more point${p.left === 1 ? '' : 's'}. Click to see which ones you could take back.</div>` : '';
}
function pobNodeText(k) {
  const d = pobNodes.get(k);
  if (!d) return L('<span class="tt-grey thinking">Path of Building 2 is calculating</span>');
  if (!d.alone) return L('<span class="tt-grey">No numbers for this passive</span>');
  const block = (title, e, set) => `<div class="tt-grey">${title}${pobOneSet(set)}</div>` + (pobShort(e, 1, true).map(z => `<div>${z}</div>`).join('') || L('<div>No change to damage and largest hits</div>'));
  const nothing = !pobShort(d.alone, 1, true).length && !d.ignored.length && TREE.K[k].t !== 'attribute' ? L('<div class="tt-grey">It may only work under certain conditions.</div>') : '';
  const attribute = nothing + (TREE.K[k].t === 'attribute' && !treeOf('current').attributes[k] ? L('<div class="tt-grey">The attribute you choose is not included.</div>') : '');
  if (d.taken) return block(L('This point gives you'), d.alone, d.set) + attribute + pobIgnored(d.ignored, k);
  const way = pobBestWay(k);
  return block(way ? L('This point alone') : L('This point would change'), d.alone, d.set) + attribute + pobIgnored(d.ignored, k) + (way ? block(L`With the way there, ${pointsText(pointsFor(way.way))}`, way.effect, way.set) : '') + pointsLeft(k, way?.way || [k]);
}

// ---------- Skills ----------
// What else would add damage to a skill. The name and its number stay together as long as the column next to the arrow is wide enough
function pobBetter(list) {
  const one = o => `<span class="sk-whole">${esc(G(o.name))} ${percentSpan(Math.round(pobTotal(o.effect) * 10) / 10)}</span>` + (pobSide(o.effect).length ? ` <span class="quiet">(${pobSide(o.effect).join(', ')})</span>` : '') +
    (o.replaces.length ? L` <span class="quiet">(instead of ${esc(o.replaces.map(G).join(' + '))})</span>` : '') + (o.guide ? L(' <span class="near-target" title="Your guide takes it as well">★</span>') : '');
  return list.length ? L`<span class="quiet">Would add damage:</span> ` + list.map(one).join(' · ') : '';
}
window.pobSkills = () => pobPoll('skills', () => '/api/pob-calc/skills', 'tab-skills', d => {
  $('#skills-pob').innerHTML = !d.pob ? '' : d.pob.problems.length ? pobProblem() : d.pending ? L('<div class="quiet small thinking">Path of Building 2 is calculating</div>') : pobNote();
  for (const [id, x] of Object.entries(d.skills || {})) {
    const box = $(`#skills-list [data-skill="${id}"]`);
    if (!box) continue;
    for (const el of $$('[data-support]', box)) {
      const own = x.own[el.dataset.support], other = x.others.find(o => o.name === el.dataset.support), e = own || other?.effect;
      if (!own && !other || !e && !Object.values(x.own).some(Boolean)) continue;  // the skill itself does no damage
      const total = Math.round(pobTotal(e) * 10) / 10;
      el.innerHTML = (Math.abs(total) >= .1 ? ' ' + percentSpan(total) : own ? L(' <span class="quiet">no damage</span>') : '') + (own && pobSide(e || {}).length ? ` <span class="quiet">· ${pobSide(e).join(', ')}</span>` : '');
      el.title = Math.abs(total) >= .1 ? pobParts(e).replace(/<[^>]+>/g, '') : L('It can still be good: area, duration, ailments and similar effects are not part of the damage');
    }
    // While a socket is free, everything that adds damage helps. Otherwise it has to add more than your weakest support, or take the place of one. An export code does not say how many sockets there are
    const g = SKILLS.groups.find(y => y.id === id), least = !g.supports.length || g.info.sockets > g.supports.length ? 0 : Math.min(...Object.values(x.own).map(pobTotal)), better = x.others.filter(o => pobTotal(o.effect) >= 1 && (o.replaces.length || pobTotal(o.effect) > least)).sort((a, b) => pobTotal(b.effect) - pobTotal(a.effect)).slice(0, 3);
    const all = $('.sk-better', box), best = $('.sk-best', box);
    if (all) all.innerHTML = pobBetter(better);
    if (best) best.innerHTML = pobBetter(better.slice(0, 1));
  }
});
