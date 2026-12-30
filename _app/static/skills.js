'use strict';
// Skills: one line for every skill gem with its supports and what they bring, a click opens the rest.
// They are recorded in gem mode with Ctrl+Alt+C: skill gem, then its supports, then the next skill gem …
// Images of the gems from the poe2wiki.

let SKILLS = null;
const GEM_COLOUR = { str: '#c8503c', dex: '#4fae45', int: '#4a86d8' };
const ATTR_SHORT = { str: 'Str', dex: 'Dex', int: 'Int', level: L('Level') };

async function loadSkills() {
  try { await newest(loadSkills, api('/api/skills'), j => { SKILLS = j; renderSkills(); }); }
  catch (e) { $('#skills-list').innerHTML = `<div class="error">${esc(e.message)}</div>`; }
}
window.loadSkills = loadSkills;

// Weapon skill: symbol from the skill panel of the game (crossed weapons), the square one is the skill image (wiki/poe2db)
const WEAPON_IMAGE = '<img src="/static/frames/weapon.svg" alt="">';
const weaponSymbol = name => `<img src="${iconUrl([name + '|skill'])}" alt="" loading="lazy" onload="imageThere(this)" onerror="this.outerHTML='${WEAPON_IMAGE.replace(/"/g, '&quot;')}'">`;

const levelFrom = info => [L`${info.gem_level} from the gem`, info.bonus > info.from_passives && L`+${info.bonus - info.from_passives} from gear`, info.from_passives > 0 && L`+${info.from_passives} from passives`].filter(Boolean).join(', ');
function gemTip(info, name, kind) {
  const reqs = Object.entries(info.requirements || {}).map(([k, v]) => k === 'level' ? `${gameWord('Level')} <span class="tt-white">${v}</span>` : `<span class="tt-white">${v}</span> ${G(ATTR_SHORT[k])}`);
  const rows = [
    info.tags ? `<div class="tt-grey">${esc(info.tags.split(', ').map(G).join(', '))}</div>` : '',
    info.level ? `<div><span class="tt-grey">${gameWord('Level')}: </span><span class="${info.bonus ? 'tt-aug' : 'tt-white'}">${info.level}</span>` +
      (info.bonus ? ` <span class="tt-grey">(${levelFrom(info)})</span>` : '') + '</div>' : '',
    info.quality ? `<div><span class="tt-grey">${G('Quality')}: </span><span class="tt-aug">+${info.quality}%</span></div>` : '',
    reqs.length ? `<div class="tt-grey">${G('Requires')}: ${reqs.join(', ')}</div>` : '',
    kind === 'skill' && info.sockets ? L`<div class="tt-grey">Support sockets: <span class="tt-white">${info.sockets}</span></div>` : '',
  ].join('');
  const effect = (info.effect || []).map(z => `<div class="tt-mod">${unknownLine(G(z))}</div>`).join('');
  return `<div class="tt rar-gem"><div class="tt-header"><div class="tt-name">${esc(G(name))}</div></div><div class="tt-body">${rows}` +
    (effect ? `<div class="tt-divider"></div>${effect}` : '') + '</div></div>';
}

// What the guide says about one skill: supports that are missing, and ones that are not in it
function deviations(name) {
  const gv = SKILLS.guide || {}, v = (gv.skills || []).find(s => s.skill === name);
  if (!v) return [];
  return v.missing.map(n => L`<span class="sk-guide missing" title="According to the guide (${guideAct(gv)}) this support belongs here">+ ${esc(G(n))}<span data-support="${esc(n)}"></span></span>`)
    .concat(v.extra.map(n => L`<span class="sk-guide extra" title="Not listed for this skill in the guide (${guideAct(gv)})">${esc(G(n))} not in the guide</span>`));
}
const skillOf = x => esc(LS(G(x.name)));
function skillRow(x, i) {
  const info = x.info, target = SKILLS.gem_mode && SKILLS.target?.id === x.id, free = x.weapon ? 0 : Math.max(0, info.sockets - x.supports.length), other = deviations(x.name);
  const level = `${esc(gameWord('Level'))} <span class="${info.bonus ? 'aug' : ''}" title="${info.bonus ? levelFrom(info) : L('Gem level')}">${info.level || '?'}</span>`;
  const supports = x.supports.map((s, n) => `<span class="sk-cell"><span class="sk-gem" data-tip="${i}:${n}">${iconImg([s.name])}</span><span class="sk-what"><span class="sk-support-name">${esc(G(s.name))}</span><span class="small" data-support="${esc(s.name)}"></span></span></span>`).join('') +
    `<span class="sk-gem open" title="${esc(L('Free socket'))}"></span>`.repeat(free) + (x.weapon && !x.supports.length ? L('<span class="quiet small">no supports recorded</span>') : '');
  // On the right only one thing: what the guide says, otherwise a free socket, otherwise the best support that is missing
  const side = target ? L('<span class="good">Supports go here</span>') : other.length ? other.slice(0, 2).join('') + (other.length > 2 ? ` <span class="quiet small">+${other.length - 2}</span>` : '')
    : free ? `<span class="sk-free">${free === 1 ? L('1 free socket') : L`${free} free sockets`}</span>` : '<span class="sk-best"></span>';
  return `<details class="sk-row${target ? ' recording' : ''}" data-skill="${x.id}" ${stayOpen(`skill-${x.id}`)}><summary><span class="sk-gem main" data-tip="${i}:-1">${x.weapon ? weaponSymbol(x.name) : iconImg([x.name + '|skill', x.name])}</span>` +
    `<span class="sk-title"><b>${skillOf(x)}</b><span class="quiet small">${x.weapon ? (x.from === 'Weapon' ? L('Weapon skill') : esc(LS(x.from))) : level + (info.quality ? ` · ${L`Quality +${info.quality}%`}` : '')}</span></span>` +
    `<span class="sk-cells">${supports}</span><span class="sk-side small">${side}</span><span class="fold-arrow" aria-hidden="true">▸</span></summary><div class="sk-open">` +
    (other.length > 2 ? `<div class="sk-supports">${other.join('')}</div>` : '') + '<div class="small sk-better"></div>' +
    ((x.recommended || []).length ? L`<div class="sk-recommended"><div class="quiet small">Supports recommended by the game</div>` +
      x.recommended.map(e => L`<div class="small"><span class="quiet">Tier ${e.tier}:</span> ${e.supports.map(s => `<span class="sk-recommended-gem${s.has ? ' good' : ''}"><i class="mini-gem">${iconImg([s.name])}</i>${s.has ? '✓ ' : ''}${esc(G(s.name))}${s.yours ? ` <span class="quiet">(${L`you have ${esc(G(s.yours))}`})</span>` : ''}<span data-support="${esc(s.name)}"></span></span>`).join(' ')}</div>`).join('') +
      L('<div class="small quiet">The guide takes priority. Data: poe2db.tw</div></div>') : '') +
    (x.supports.length ? L`<div class="sk-supports"><span class="quiet small">Remove a support:</span> ${x.supports.map(s => `<span class="sk-sup" style="border-color:${GEM_COLOUR[s.colour] || '#666'}">${esc(G(s.name))}` +
      L`<button title="Remove support" aria-label="Remove support" data-sk="remove_support" data-id="${x.id}" data-name="${esc(s.name)}">×</button></span>`).join('')}</div>` : '') +
    L`<div class="button-group"><button class="button small" data-sk="target" data-id="${x.id}" title="Gem mode on: the next supports you copy replace those of ${skillOf(x)}">Record supports</button>` +
    (x.weapon ? '' : L`<button class="button small" data-sk="delete" data-id="${x.id}">Remove skill</button>`) + wikiLink(x.name) + '</div></div></details>';
}

function renderSkills() {
  if (!SKILLS || !S) return;  // at the start the state of the app can come later: then poll() loads the skills once more
  $('#skills-mode').innerHTML = SKILLS.gem_mode ? L('<button class="button" data-sk="mode-off">Turn off Gem mode</button>') : L('<button class="button" data-sk="mode-on">Turn on Gem mode</button>');
  renderGuide();
  $('#skills-list').innerHTML = SKILLS.groups.map(skillRow).join('') + (SKILLS.groups.some(x => !x.weapon) ? '' : L('<div class="quiet">No skill gems yet. Turn on Gem mode and copy your first one in the game.</div>'));  // the skill of the weapon is always there
  if (window.pobSkills) window.pobSkills();
}

// The answer first: does it match the guide? Below it where that comes from, and how many supports of each colour fit
function renderGuide() {
  const gv = SKILLS.guide || {}, k = SKILLS.capacity, m = SKILLS.capacity_max, z = SKILLS.target;
  const capacity = L`Support Gem Capacity: ${['str', 'dex', 'int'].map(a => `${G(ATTR_SHORT[a])} ${k[a]}/${m[a] ?? '?'}`).join(', ')}`;
  const mode = SKILLS.gem_mode ? `<div class="skills-now">${L('<b class="good">Gem mode on.</b>')} ${z ? L`Copied supports go to <b>${esc(LS(G(z.name)))}</b>${z.new ? L(' (replacing its current ones)') : ''}.` : L('Now copy a skill gem.')}</div>` : '';
  if (!gv.act) {
    $('#skills-guide').innerHTML = mode + L('<div class="skills-answer">No guide gems yet</div>') + `<div class="quiet small">${L('<span data-ai>Read in the build file of your guide. If it has none: open the “Skill Gems” section, choose your act, take a screenshot (Win+Shift+S) and read it in here or paste it with Ctrl+V.</span><span data-no-ai>Read in the build file of your guide.</span>')}</div><div class="quiet small">${capacity}</div>`;
    return;
  }
  const n = gv.missing_skills.length + gv.skills.reduce((sum, s) => sum + s.missing.length + s.extra.length, 0);
  const more = ((gv.later || []).length ? L`<div class="quiet small">Later in the guide: ${gv.later.map(s => `${esc(G(s.skill))} (${fromLevel([s.level, 100])})`).join(', ')}</div>` : '') +
    buildNote(gv.description) + (gv.hints || []).map(h => `<div class="small build-text"><b>${esc(G(h.skill))}</b> ${esc(h.text)}</div>`).join('') + (gv.notes ? L`<div class="quiet small">AI note on the image: ${esc(gv.notes)}</div>` : '');
  $('#skills-guide').innerHTML = mode + `<div class="skills-answer${n ? '' : ' good'}">${n ? (n === 1 ? L('1 difference from the guide') : L`${n} differences from the guide`) : L('✓ Everything matches the guide')}</div>` +
    L`<div class="quiet small">Guide gems for <b>${guideAct(gv)}</b>${/^\d$/.test(gv.act) && String(gv.act) !== String(S?.calculated?.act) ? (S.calculated.act > 6 ? L(' <span class="quiet">(none for the endgame yet)</span>') : L` <span class="quiet">(none for Act ${S.calculated.act} yet)</span>`) : ''}` +
    ` · ${esc(LS(gv.source || ''))}${/\d\d\.\d\d\./.test(gv.source) ? '' : ', ' + shortTime(gv.status || '')}</div><div class="quiet small">${capacity}</div>` +
    (gv.missing_skills.length ? L`<div class="small">In the guide but not recorded: ${gv.missing_skills.map(s => `<span class="sk-guide missing">${esc(G(s))}</span>`).join(' ')}</div>` : '') +
    (more ? `<details class="more" ${stayOpen('skills-notes')}><summary>${L('Notes of the guide')}</summary>${more}</details>` : '');
}
async function readGuide(picture, button) {
  $('#guide-message').innerHTML = L('<span class="thinking">The AI is reading the gems from the image</span>');
  if (button) button.disabled = true;
  try {
    const j = await justSaved(loadSkills, api('/api/skills/guide', { act: S.calculated.act, ...picture }, $('#guide-message')), x => { SKILLS = x; renderSkills(); });
    $('#guide-message').innerHTML = L`<span class="good">${j.read_in.amount} skill${j.read_in.amount === 1 ? '' : 's'} for ${guideAct(j.read_in)} read in.</span>`;
  } catch (e) { $('#guide-message').innerHTML = `<span class="error">${esc(e.message)}</span>`; }
  if (button) button.disabled = false;
}
$('#guide-shot').addEventListener('click', async e => {
  if (!await aiReady()) return;
  const picture = await chooseScreenshot(L('It should show the section “Skill Gems” of your guide.'));
  if (picture) readGuide(picture, e.target);
});
$('#guide-ai').addEventListener('click', e => askAi($('#ai-skills'), '/api/ai/skills', {}, e.target, L('Skills')));
addEventListener('paste', async e => {
  if (!$('#tab-skills').classList.contains('active') || S?.ai?.off) return;
  const file = pastedPicture(e);
  if (!file) return;
  e.preventDefault();
  if (await aiReady()) readGuide({ image: await pictureData(file) }, $('#guide-shot'));
});
async function skillAction(data, path = '/api/skills') {
  try { await justSaved(loadSkills, api(path, data), j => { SKILLS = j; renderSkills(); }); poll(true); } catch (e) { showMessage(e.message); }
}
$('#tab-skills').addEventListener('click', async e => {
  const b = e.target.closest('[data-sk]');
  if (!b) return;
  const a = b.dataset.sk;
  if (a === 'mode-on' || a === 'mode-off') return skillAction({ on: a === 'mode-on' }, '/api/skills/mode');
  if (a === 'delete' && !await askYesNo(L('Remove the skill and its supports?'), L('Remove'))) return;
  skillAction({ action: a, id: b.dataset.id, name: b.dataset.name });
});
tooltipArea($('#skills-list'), el => {
  const t = el.closest('[data-tip]');
  if (!t || !SKILLS) return null;
  const [gi, si] = t.dataset.tip.split(':').map(Number);
  const g = SKILLS.groups[gi];
  if (!g) return null;
  if (si >= 0) return g.supports[si] ? gemTip(g.supports[si], g.supports[si].name, 'support') : null;
  return (g.weapon ? nameTip(LS(g.name), g.from === 'Weapon' ? L('<div class="tt-grey">Skill of your weapon</div>') : `<div class="tt-grey">${esc(LS(g.from))}</div>`) : gemTip(g.info, g.name, 'skill'));
});
if ($('#tab-skills').classList.contains('active')) loadSkills();
