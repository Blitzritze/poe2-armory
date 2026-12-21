'use strict';
// Damage and the largest hits you survive, calculated by the Path of Building 2 on this PC (pob_calc.py).
//   pobHtml(variant.pob)   the lines in the comparison of an item
//   pobSource()            what the numbers are for, once for each card
//   loadPobCalc()          the window in the character tab: switch, enemy, checks
let pobInfo = null;  // {ok, checking, version, enemy, problems}, comes with the loot. null: switched off

const POB_ENEMY = () => ({ None: L('normal monsters of your level'), Boss: L('a boss'), Pinnacle: L('a pinnacle boss') });
const percentSpan = x => `<span class="${Math.abs(x) < .05 ? 'same' : x > 0 ? 'plus' : 'minus'}">${x > 0 ? '+' : ''}${fmt(x)}%</span>`;
const pobRow = (label, text) => `<div class="delta"><span>${label}</span><span>${text}</span></div>`;

function pobHtml(p) {
  if (!p || p.refused || !pobInfo) return '';
  const head = L('<div class="pob-title">Damage and the largest hits you survive</div>');
  if (p.pending) return `<div class="pob">${head}${L('<div class="quiet small thinking">Path of Building 2 is calculating …</div>')}</div>`;
  if (p.unknown) return `<div class="pob">${head}<div class="quiet small">${L`No numbers: Path of Building 2 does not know this on the item: ${esc(p.unknown.slice(0, 3).join('; '))}`}</div></div>`;
  if (p.problems) return `<div class="pob">${head}<div class="quiet small">${esc(LS(p.problems[0]))}</div></div>`;
  const changed = p.skills.filter(s => 'works' in s || [s.hit, s.speed, s.over_time].some(x => x));
  const rows = changed.map(s => pobRow(esc(gameWord(s.name)) + (s.minion ? L(' <span class="quiet small">(minions)</span>') : '') + (s.set > 1 ? L` <span class="quiet small">(set ${s.set})</span>` : ''),
    'works' in s ? (s.works ? L('<span class="plus">works with this weapon</span>') : L('<span class="minus">does not work with this weapon</span>'))
      : [s.hit ? L`Hit ${percentSpan(s.hit)}` : '', s.over_time ? L`Damage over time ${percentSpan(s.over_time)}` : '', s.speed ? L`Speed ${percentSpan(s.speed)}` : ''].filter(Boolean).join(' · ')));
  const hits = p.defence.map(d => pobRow(d.key === 'physical' ? L('Largest physical hit') : L`Largest hit: <span class="e-${d.key}">${ELEM[d.key]}</span>`,
    `<span class="vn">${d.before ?? '∞'} → ${d.after ?? '∞'}</span>${d.percent == null ? '' : ' ' + percentSpan(d.percent)}`));
  return `<div class="pob">${head}<div class="deltas">${rows.join('')}${hits.join('')}</div>` +
    (p.skills.length && !changed.length ? L('<div class="quiet small">The damage of your skills stays the same.</div>') : '') +
    (p.not_counted.length ? `<div class="quiet small">${L`Not counted: ${esc(p.not_counted.map(G).join('; '))}`}</div>` : '') + '</div>';
}
const pobSource = variants => pobInfo?.ok && variants.some(v => v.pob?.skills)
  ? L`<div class="quiet small pob-source" title="The largest hit you survive with full Life. Damage is only shown as a change, because the game has no number it could be checked against.">Calculated by Path of Building 2 ${esc(pobInfo.version)} against ${POB_ENEMY()[pobInfo.enemy]}, without charges and without ailments such as Ignite.</div>` : '';

// Above the loot: why there are no numbers, only if it is switched on
function pobProblem() {
  if (!pobInfo || pobInfo.checking || pobInfo.ok) return '';
  return infoBox([L`<b>No damage numbers from Path of Building 2:</b> ${esc(LS(pobInfo.problems[0] || ''))} <button class="button mini" data-pob-open>Show</button>`]);
}

async function loadPobCalc() { renderPobCalc(await loadJson('/api/pob-calc')); }
function renderPobCalc(p) {
  const box = $('#pob-calc'), enemy = POB_ENEMY();
  if (document.activeElement?.id === 'pob-folder' && p.on && !p.found) return;  // somebody is typing
  const intro = L`<div class="quiet small">If you have <a href="https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2" target="_blank" rel="noopener">Path of Building 2</a> on this PC, the loot
    tab also shows how an item changes the damage of your skills and the largest hits you survive. The app only reads its program files. Your builds in it are not touched.</div>`;
  const toggle = L`<label class="tree-follow"><input type="checkbox" id="pob-on" ${p.on ? 'checked' : ''}> <span>Calculate with Path of Building 2</span></label>`;
  let r = intro + toggle;
  if (p.on && !p.found) {
    r += infoBox([L('<b>Path of Building 2 was not found.</b> If you use the version without an installer, enter its folder.')]) +
      L`<div class="search-new"><input id="pob-folder" type="text" spellcheck="false" value="${esc(p.folder)}" placeholder="Folder with “Path of Building-PoE2.exe”"><button class="button small" data-pob="folder">Save</button></div>`;
  } else if (p.on) {
    r += p.checking ? L`<div class="thinking small">Path of Building 2 ${esc(p.version)} is starting and calculates your character …</div>`
      : p.ok ? L`<div class="pob-ok">✓ Path of Building 2 ${esc(p.version)} gives the same values as the game for your character.</div>` +
          (p.same_since ? L`<div class="quiet small">Compared with your character panel of ${shortTime(p.same_since)}.</div>` : '')
      : infoBox([L('<b>There are no numbers, because something does not match:</b>') + `<ul class="pob-problems">${p.problems.map(x => `<li>${esc(LS(x))}</li>`).join('')}</ul>` +
          L('Is something out of date? Read your character panel again and check the passive tree, above all the attributes you have chosen.')]);
    r += p.notes.map(x => `<div class="quiet small">${esc(LS(x))}</div>`).join('') +
      L`<div class="window-bar"><label class="act-choice" title="Damage and the largest hits depend on it">Enemy <select id="pob-enemy">${p.enemies.map(e => `<option value="${e}" ${e === p.enemy ? 'selected' : ''}>${enemy[e]}</option>`).join('')}</select></label>
        <span class="button-group"><button class="button small" data-pob="again">Check again</button></span></div>`;
  }
  box.innerHTML = r + '<div id="pob-message" class="small"></div>';
  clearTimeout(renderPobCalc.timer);
  if (p.checking) renderPobCalc.timer = setTimeout(() => loadPobCalc().catch(() => {}), 700);
}
async function pobAction(d) {
  try { renderPobCalc(await api('/api/pob-calc', d)); }
  catch (e) { $('#pob-message').innerHTML = `<span class="error">${esc(e.message)}</span>`; }
}
$('#pob-calc').addEventListener('change', e => {
  if (e.target.id === 'pob-on') pobAction({ action: 'on', on: e.target.checked });
  if (e.target.id === 'pob-enemy') pobAction({ action: 'enemy', enemy: e.target.value });
});
$('#pob-calc').addEventListener('click', e => {
  const b = e.target.closest('[data-pob]');
  if (b) pobAction({ action: b.dataset.pob, folder: $('#pob-folder')?.value });
});
document.addEventListener('click', e => {
  if (!e.target.closest('[data-pob-open]')) return;
  showTab('character');
  $('#pob-calc').scrollIntoView({ block: 'center' });
});
