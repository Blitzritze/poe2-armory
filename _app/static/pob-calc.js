'use strict';
// Damage and the largest hits you survive, calculated by the Path of Building 2 on this PC (pob_calc.py).
//   pobHtml(variant.pob)   the lines in the comparison of an item
//   pobSource()            what the numbers are for, once for each card
//   loadPobCalc()          the window in the character tab: switch, enemy, checks
const pobSay = t => LS(G(t));  // a problem or a note. The lines of an item in it are those of the game
let pobInfo = null;  // {ok, checking, version, enemy, problems}, comes with the loot. null: switched off

const POB_ENEMY = () => ({ None: L('normal monsters of your level'), Boss: L('a boss'), Pinnacle: L('a pinnacle boss') });
const percentSpan = (x, less = false) => `<span class="${Math.abs(x) < .05 ? 'same' : x > 0 !== less ? 'plus' : 'minus'}">${x > 0 ? '+' : ''}${fmt(x)}%</span>`;  // less: a smaller number is better
// What is different for a skill besides damage and speed: what it costs and how far it reaches
const pobSide = (s, round = x => x) => [[s.cost, x => L`Mana cost ${percentSpan(x, true)}`], [s.area, x => L`Area ${percentSpan(x)}`], [s.duration, x => L`Duration ${percentSpan(x)}`], [s.cooldown, x => L`Cooldown ${percentSpan(x, true)}`]].filter(([x]) => round(x || 0)).map(([x, f]) => f(round(x)))
  .concat(s.life_cost ? [L`Life cost ${signSpan(s.life_cost, true)}`] : [], s.projectiles ? [L`Projectiles ${signSpan(s.projectiles)}`] : []);
const signSpan = (x, less = false, unit = '') => `<span class="${x > 0 !== less ? 'plus' : 'minus'}">${x > 0 ? '+' : ''}${fmt(x)}${unit}</span>`;
const pobRow = (label, text) => `<div class="delta"><span>${label}</span><span>${text}</span></div>`;

function pobHtml(p) {
  if (!p || p.refused || !pobInfo) return '';
  const head = L('<div class="pob-title">Damage and the largest hits you survive</div>');
  if (p.pending) return `<div class="pob">${head}${L('<div class="quiet small thinking">Path of Building 2 is calculating</div>')}</div>`;
  if (p.unknown) return `<div class="pob">${head}<div class="quiet small">${L`No numbers: Path of Building 2 does not know this on the item: ${esc(p.unknown.slice(0, 3).map(pobSay).join('; '))}`}</div></div>`;
  if (p.problems) return `<div class="pob">${head}<div class="quiet small">${esc(pobSay(p.problems[0]))}</div></div>`;
  const changed = p.skills.filter(s => 'works' in s || [s.hit, s.speed, s.over_time, s.enemy, s.cost, s.area, s.life_cost, s.duration, s.cooldown, s.projectiles].some(x => x));
  const rows = changed.map(s => pobRow(esc(gameWord(s.name)) + (s.minion ? L(' <span class="quiet small">(minions)</span>') : '') + (s.set > 1 ? L` <span class="quiet small">(set ${s.set})</span>` : ''),
    'works' in s ? (s.works ? L('<span class="plus">works with this weapon</span>') : L('<span class="minus">does not work with this weapon</span>'))
      : [s.hit || s.enemy ? L`Hit ${percentSpan(s.hit)}` + (s.enemy == null ? '' : L` <span class="quiet small">(against ${POB_ENEMY()[pobInfo.enemy]} ${percentSpan(s.enemy)})</span>`) : '', s.over_time ? L`Damage over time ${percentSpan(s.over_time)}` : '', s.speed ? L`Speed ${percentSpan(s.speed)}` : '', ...pobSide(s)].filter(Boolean).join(' · ')));
  const hits = p.defence.map(d => pobRow(d.key === 'physical' ? L('Largest physical hit') : L`Largest hit: <span class="e-${d.key}">${ELEM[d.key]}</span>`,
    `<span class="vn">${d.before ?? '∞'} → ${d.after ?? '∞'}</span>${d.percent == null ? '' : ' ' + percentSpan(d.percent)}`));
  return `<div class="pob">${head}<div class="deltas">${rows.join('')}${hits.join('')}</div>` +
    (p.against ? `<div class="quiet small">${L`Your first weapon set is empty, so this is compared with set ${p.against}.`}</div>` : '') +
    (p.skills.length && !changed.length ? L('<div class="quiet small">The damage of your skills stays the same.</div>') : '') +
    (p.not_counted.length ? `<div class="quiet small">${L`Not counted: ${esc(p.not_counted.map(G).join('; '))}`}</div>` : '') + '</div>';
}
const pobSource = variants => pobInfo?.ok && variants.some(v => v.pob?.skills)
  ? L`<div class="quiet small pob-source" title="Without charges and without ailments such as Ignite">Calculated by Path of Building 2 ${esc(pobInfo.version)}: damage as in the skill window of the game, largest hits against ${POB_ENEMY()[pobInfo.enemy]}. A good estimate, not a fact. <button class="button mini" data-pob-about>What is not included?</button></div>` : '';

// One line for a kept item. Skills with the same change stand together
function pobShort(p, digits = 0, lines = false) {  // lines: a list instead of one line
  const round = x => Math.round(x * 10 ** digits) / 10 ** digits;
  const none = lines ? [] : '';
  if (!p || p.refused || !pobInfo) return none;
  if (p.pending) return lines ? none : L('<span class="quiet small thinking">Path of Building 2 is calculating</span>');
  if (!p.skills) return none;
  const groups = {};
  for (const s of p.skills) {
    const what = 'works' in s ? (s.works ? L('<span class="plus">works with this weapon</span>') : L('<span class="minus">does not work with this weapon</span>'))
      : [[s.hit, x => L`Hit ${x}`], [s.over_time, x => L`Damage over time ${x}`], [s.speed, x => L`Speed ${x}`]].filter(([x]) => round(x || 0)).map(([x, f]) => f(percentSpan(round(x)))).concat(pobSide(s, round)).join(', ');
    if (what) (groups[what] ||= []).push(esc(gameWord(s.name)));
  }
  const parts = Object.entries(groups).map(([what, names]) => `${names.join(', ')}: ${what}`);
  const hits = p.defence.filter(d => round(d.percent ?? 100)).map(d => `<span class="e-${d.key}">${d.key === 'physical' ? L('Physical') : ELEM[d.key]}</span> ${d.percent == null ? `${d.before ?? '∞'} → ${d.after ?? '∞'}` : percentSpan(round(d.percent))}`);
  if (hits.length) parts.push(L`Largest hits: ${hits.join(', ')}`);
  const other = { life: L('Life'), es: LS('Energy Shield'), ward: LS('Runic Ward'), mana: L('Mana'), spirit: L('Spirit'), life_regen: L('Life regeneration'), mana_regen: L('Mana regeneration'), stun: L('Stun Threshold'), move: L('Movement Speed'),
    evade: L('Chance to evade'), deflect: L('Chance to deflect'), block: L('Chance to block') };
  const also = (p.other || []).filter(o => round(o.percent ?? o.points)).map(o => `${other[o.key]} ${o.points == null ? percentSpan(round(o.percent)) : signSpan(round(o.points), false, '%')}`);
  if (also.length) parts.push(L`Your character: ${also.join(', ')}`);
  if (lines) return parts;
  return `<span class="small pob-short">${parts.join(' · ') || L('No change to damage and largest hits')}</span>`;
}

// These numbers are calculations. Under every list, with everything that is left out
const pobNote = () => L('<div class="quiet small pob-note">Calculated by Path of Building 2: a good estimate, not a fact. <button class="button mini" data-pob-about>What is not included?</button></div>');
async function pobAbout() {
  const d = await api('/api/pob-calc/ignored'), list = rows => rows.map(r => `<div class="about-row"><b>${esc(r.name)}</b> <span>${r.lines.map(esc).join('<br>')}</span></div>`).join('');
  const all = (d.passives || []).sort(byName(r => r.name)), mine = all.filter(r => r.mine), lines = all.reduce((n, r) => n + r.lines.length, 0);
  const own = [...mine.map(r => ({ ...r })), ...(d.gear || []).map(x => ({ name: L('Gear'), lines: [G(x)] })), ...(d.gems || []).map(x => ({ name: L('Gem'), lines: [G(x)] })),
    ...(d.jewels ? [{ name: (d.jewels > 1 ? d.jewels + '× ' : '') + L('Jewel socket'), lines: [L('The app does not record jewels.')] }] : [])];
  await runDialog('<div class="about-content">' + L`<p>These numbers are calculations, not facts</p>
    <div class="ask-hint about-text">They come from <a href="https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2" target="_blank" rel="noopener">Path of Building 2</a>, a free program of the community. It is not made by Grinding Gear Games.
      The app checks that your Life, resistances and attributes are the same as in the game. For everything else the numbers are a good estimate, but they do not have to be right.
      <ul><li>Everything is calculated with full Life and Mana, without charges and other temporary effects.</li>
      <li>Ailments, stunning enemies and special effects of a skill are not part of the damage.</li>
      <li>How you play, how many enemies you hit and how often a skill really hits is something nobody can calculate.</li>
      <li>Path of Building 2 does not understand every line in the game. Whatever it does not understand counts as nothing. So something can be better, or worse, than its numbers.</li></ul></div>` +
    (own.length ? L`<details class="more" open><summary>Not included for your character (${own.length})</summary><div class="about-list">${list(own)}</div></details>` : '') +
    (all.length ? L`<details class="more"><summary>Everything in the passive tree that is not included (${lines} of ${d.of} lines)</summary><input type="text" class="about-search" placeholder="Search …" aria-label="Search"><div class="about-list" data-all>${list(all)}</div></details>` : '') +
    '</div>' + L('<div class="button-group"><button class="button gold" value="">Close</button></div>'), box => {
    box.classList.add('ask-about');
    box.querySelector('.about-search')?.addEventListener('input', e => {
      const wish = e.target.value.trim().toLowerCase();
      for (const row of box.querySelectorAll('[data-all] .about-row')) row.hidden = !row.textContent.toLowerCase().includes(wish);
    });
    box.querySelector('.about-search')?.addEventListener('keydown', e => { if (e.key === 'Enter') e.preventDefault(); });
  });
}

// Above the loot: why there are no numbers, only if it is switched on
function pobProblem() {
  if (!pobInfo || pobInfo.checking || pobInfo.ok) return '';
  return infoBox([L`<b>No damage numbers from Path of Building 2:</b> ${esc(pobSay(pobInfo.problems[0] || ''))} <button class="button mini" data-pob-open>Show</button>`]);
}

// It says itself when there is a new version, but only to those who open it. An old one goes on calculating with the numbers from before a patch
function pobUpdate(u) {
  if (!u?.newest) return u?.failed ? `<div class="quiet small">${L('The app could not look up its newest version.')}</div>` : '';
  const why = [u.older ? L('After a patch of the game, only a new version has the new numbers.') : '',
    u.tested ? '' : L('The app compares its values with the game before it shows any numbers. If something does not match, it says so and shows none.')].filter(Boolean).join(' ');
  return `<div class="${u.older ? 'note' : 'quiet'} small" title="${esc(why)}">${u.older ? L`Version ${esc(u.newest)} is out. To update, open Path of Building 2 and click “Update Ready” at the bottom left.` : L('This is its newest version.')} ` +
    `${u.tested ? L('Tested with the app.') : L('Not tested with the app yet.')}</div>`;
}
// The mark on the settings tab goes when the line there has been on the screen, and comes back with the next version
async function pobSeen() {
  const news = S?.pob_update;
  if (TOUR || !pobSeen.visible || document.hidden || !news || news.seen || pobSeen.shown !== news.newest) return;
  try { await api('/api/pob-calc', { action: 'seen', version: news.newest }); await poll(true); } catch { /* with the next look */ }
}
new IntersectionObserver(all => { pobSeen.visible = all.at(-1).intersectionRatio > .9; pobSeen(); }, { threshold: [0, .91, 1] }).observe($('#pob-settings'));
window.pobNews = () => {
  const newest = S.pob_update?.newest || '';
  if (newest === (pobNews.last || '')) return;
  pobNews.last = newest;
  loadPobCalc().catch(() => {});
};
async function loadPobCalc() { await newest(loadPobCalc, api('/api/pob-calc'), renderPobCalc); }
function renderPobCalc(p) {
  const box = $('#pob-calc'), enemy = POB_ENEMY();
  if (document.activeElement?.id === 'pob-folder' && p.on && !p.found) return;  // somebody is typing
  const toggle = L`<label class="tree-follow"><input type="checkbox" id="pob-on" ${p.on ? 'checked' : ''}> <span>Calculate with Path of Building 2</span></label>`;
  const intro = L`<div class="small">Which item makes you stronger? If you have <a href="https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2" target="_blank" rel="noopener">Path of Building 2</a> on this PC, the app
    lets it calculate how every item you copy changes the damage of your skills and the largest hits you survive. It only reads the program files. Your builds in it are not touched.</div>`;
  $('.pob-window').classList.toggle('off', !p.on);  // then it is only one closed line
  let r;
  if (!p.on) r = L`<details class="more" ${box.querySelector('details')?.open ? 'open' : ''}><summary>Optional: damage numbers with Path of Building 2</summary>${intro}${toggle}</details>`;
  else if (!p.found) {
    r = intro + toggle + infoBox([L('<b>Path of Building 2 was not found.</b> If you use the version without an installer, enter its folder.')]) +
      L`<div class="search-new"><input id="pob-folder" type="text" spellcheck="false" value="${esc(p.folder)}" placeholder="Folder with “Path of Building-PoE2.exe”" aria-label="Folder with “Path of Building-PoE2.exe”"><button class="button small" data-pob="folder">Save</button></div>`;
  } else {
    const known = Object.values(p.hits || {}).filter(x => x != null), least = known.length ? Math.min(...known) : null, limit = v => (v == null ? L('immune') : fmt(v));
    const hits = p.ok ? Object.entries(p.hits).map(([k, v]) => `<div class="value-tile"><span class="value-label${k === 'physical' ? '' : ` e-${k}`}">${k === 'physical' ? L('Physical') : ELEM[k]}</span><b class="${v === least ? 'pob-least' : ''}">${limit(v)}</b>` +
      (p.next_hits && p.next_hits[k] !== v ? `<span class="small quiet">${actName(p.next_act)}: ${limit(p.next_hits[k])}</span>` : '') + '</div>').join('') : '';
    const skills = p.ok ? p.skills.map(s => `<div class="row"><span>${esc(gameWord(s.name))}${s.part ? ` <span class="quiet small">${esc(s.part_in_game || gameWord(s.part))}</span>` : ''}${s.minion ? L(' <span class="quiet small">(minions)</span>') : ''}</span><span class="value">` +
      (s.over_time ? L`${fmt(Math.floor(s.over_time))} per second` : fmt(Math.floor(s.hit)) + (s.enemy == null ? '' : ` <span class="quiet">(${fmt(Math.floor(s.enemy))})</span>`)) + '</span></div>').join('') : '';
    const waiting = L`<div class="thinking small">Path of Building 2 ${esc(p.version)} is starting and calculates your character</div>`;
    const choice = `<select id="pob-enemy" title="${esc(L('The largest hits and the damage in brackets depend on it'))}">${p.enemies.map(e => `<option value="${e}" ${e === p.enemy ? 'selected' : ''}>${enemy[e]}</option>`).join('')}</select>`;
    r = p.ok || p.checking ? `<div class="char-h-line"><h4 class="char-h">${L('Average damage per hit')}</h4>${helpButton('pob-help')}<label class="small quiet">${L`In brackets: against ${choice}`}</label></div>` +
      `<div id="pob-help" class="quiet small" ${openParts.has('pob-help') ? '' : 'hidden'}>${L('As in the skill window of the game, with full Life and Mana. In brackets it is what is left after armour and resistances. Do not compare skills with each other: some hit several times per use.')} ` +
      L('A single hit up to the size below leaves you alive if your Life is full. Higher is better, your weakest is red. ') + L('Copy an item in the game: the loot tab then shows how much it changes these numbers, before you equip it.') + '</div>' +
      (p.checking ? waiting : `<div class="pob-rows">${skills}</div><h4 class="char-h">${L('Largest hit you survive')}</h4><div class="value-tiles small-tiles five">${hits}</div>${p.update?.older ? pobUpdate(p.update) : ''}${pobNote()}`)
      : p.unfinished || p.retry ? toggle + infoBox([esc(pobSay(p.problems[0]))])
      : toggle + infoBox([L('<b>There are no numbers, because something does not match:</b>') + `<ul class="pob-problems">${p.problems.map(x => `<li>${esc(pobSay(x))}</li>`).join('')}</ul>` +
          L('Is something out of date? Read your character panel again and check the passive tree, above all the attributes you have chosen.')]) + (p.update?.older ? pobUpdate(p.update) : '') +
        L('<div class="button-group"><button class="button small" data-pob="again">Check again</button></div>');
    const notes = [p.same_since ? L`Compared with your character panel of ${shortTime(p.same_since)}.` : '', ...p.notes.map(pobSay)].filter(Boolean);
    if (p.ok) r += `<details class="more" ${stayOpen('pob-settings')}><summary>${L('Settings and checks')}</summary>${toggle}` +
      L`<div class="pob-ok">✓ Path of Building 2 ${esc(p.version)} gives the same values as the game for your character.</div>${notes.map(x => `<div class="quiet small">${esc(x)}</div>`).join('')}</details>`;
    else if (notes.length) r += L`<details class="more" ${stayOpen('pob-notes')}><summary>Details (${notes.length})</summary>${notes.map(x => `<div class="quiet small">${esc(x)}</div>`).join('')}</details>`;
  }
  if (p.on && !p.ok && !p.checking) r = `<h4 class="char-h">${L('Damage and the largest hits you survive')}</h4>` + r;
  drawAgain(box, r + '<div id="pob-message" class="small"></div>');
  // The same switch in the settings, with what is wrong if there are no numbers. In the tour the numbers are those of the example, but the switch is yours
  const own = p.app || p;
  drawAgain($('#pob-settings'), setSwitch('data-pob-switch', L('Calculate damage and the largest hits'), own.on, !own.on ? L('Needs the free program Path of Building 2 on this PC, started once.') : !own.found ? L('Path of Building 2 was not found.') :
    own.checking ? L('One moment …') : own.ok ? L`Version ${esc(own.version)}, with the same values as the game.` : esc(pobSay(own.problems[0] || ''))) + (own.on ? pobUpdate(own.update) : '') +
    (own.on && !own.ok && !own.checking ? `<div class="button-group"><button class="button small" data-pob-open>${L('Show')}</button></div>` : ''));
  pobSeen.shown = own.on && own.update?.older ? own.update.newest : '';
  pobSeen();
  window.loadWanted?.(!!p.ok);
  clearTimeout(renderPobCalc.timer);
  if (p.checking || p.unfinished || p.retry || own.update?.looking) renderPobCalc.timer = setTimeout(() => { if ($('#tab-character').classList.contains('active') || $('#tab-settings').classList.contains('active')) loadPobCalc().catch(() => {}); }, p.checking || own.update?.looking ? 700 : 3000);
}
async function pobAction(d, tell = t => { $('#pob-message').innerHTML = `<span class="error">${esc(t)}</span>`; }) {
  try { await justSaved(loadPobCalc, api('/api/pob-calc', d), renderPobCalc); }
  catch (e) { if (d.action !== 'folder') await loadPobCalc().catch(() => {}); tell(e.message); }  // drawn again, so that everything shows what is set. A folder stays as you typed it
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
  if (e.target.closest('[data-pob-about]')) { pobAbout(); return; }
  if (!e.target.closest('[data-pob-open]')) return;
  showTab('character');
  $('#pob-calc').scrollIntoView({ block: 'center' });
});
$('#pob-settings').addEventListener('change', e => pobAction({ action: 'on', on: e.target.checked }, showMessage));
