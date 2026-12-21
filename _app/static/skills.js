'use strict';
// Skills: skill gems with their supports as in the skill panel of the game (G).
// They are recorded in gem mode with Ctrl+Alt+C: skill gem, then its supports, then the next skill gem …
// Background: drawn for this app (static/frames), images of the gems from the poe2wiki.

let SKILLS = null;
const ROWS = 10; // weapon skill + 9 skill gems as in the game
const SOCKET_X = [18.16, 32.12, 44.27, 56.41, 68.67, 80.59]; // centres in % of the width (881 px)
const GEM_COLOUR = { str: '#c8503c', dex: '#4fae45', int: '#4a86d8' };
const ATTR_SHORT = { str: 'Str', dex: 'Dex', int: 'Int', level: L('Level') };

async function loadSkills() {
  try { SKILLS = await api('/api/skills'); renderSkills(); }
  catch (e) { $('#skills-panel').innerHTML = `<div class="error">${esc(e.message)}</div>`; }
}
window.loadSkills = loadSkills;

const gemImage = (names, colour) => `<img class="image loading" src="${iconUrl(names)}" alt="" loading="lazy" onload="imageThere(this)" ` +
  `onerror="this.replaceWith(Object.assign(document.createElement('span'),{className:'gem-fallback',style:'background:${GEM_COLOUR[colour] || '#777'}'}))">`;
// Weapon skill: symbol from the skill panel of the game (crossed weapons), the square one is the skill image (wiki/poe2db)
const WEAPON_IMAGE = '<img src="/static/frames/weapon.svg" alt="">';
const weaponSymbol = name => `<img src="${iconUrl([name + '|skill'])}" alt="" loading="lazy" onerror="this.outerHTML='${WEAPON_IMAGE.replace(/"/g, '&quot;')}'">`;

function gemTip(info, name, kind) {
  const reqs = Object.entries(info.requirements || {}).map(([k, v]) => k === 'level' ? `${gameWord('Level')} <span class="tt-white">${v}</span>` : `<span class="tt-white">${v}</span> ${G(ATTR_SHORT[k])}`);
  const rows = [
    info.tags ? `<div class="tt-grey">${esc(info.tags.split(', ').map(G).join(', '))}</div>` : '',
    info.level ? `<div><span class="tt-grey">${gameWord('Level')}: </span><span class="${info.bonus ? 'tt-aug' : 'tt-white'}">${info.level}</span>` +
      (info.bonus ? L` <span class="tt-grey">(${info.gem_level} from the gem, +${info.bonus} gear)</span>` : '') + '</div>' : '',
    info.quality ? `<div><span class="tt-grey">${G('Quality')}: </span><span class="tt-aug">+${info.quality}%</span></div>` : '',
    reqs.length ? `<div class="tt-grey">${G('Requires')}: ${reqs.join(', ')}</div>` : '',
    kind === 'skill' && info.sockets ? L`<div class="tt-grey">Support sockets: <span class="tt-white">${info.sockets}</span></div>` : '',
  ].join('');
  const effect = (info.effect || []).map(z => `<div class="tt-mod">${unknownLine(G(z))}</div>`).join('');
  return `<div class="tt rar-gem"><div class="tt-header"><div class="tt-name">${esc(G(name))}</div></div><div class="tt-body">${rows}` +
    (effect ? `<div class="tt-divider"></div>${effect}` : '') + '</div></div>';
}

function rowHtml(g, i) {
  if (!g) return `<div class="sk-row empty"></div>`;
  const target = SKILLS.gem_mode && SKILLS.target && SKILLS.target.id === g.id;
  const info = g.info;
  const sockets = g.weapon ? g.supports.length : Math.max(info.sockets, g.supports.length);
  let h = `<div class="sk-row${target ? ' target' : ''}" data-group="${i}">`;
  h += `<div class="sk-symbol" data-tip="${i}:-1">${g.weapon ? weaponSymbol(g.name) : gemImage([g.name + '|skill', g.name], info.colour)}</div>`;
  h += `<div class="sk-name">${esc(LS(G(g.name)))}</div>`;
  if (info.level) h += `<div class="sk-level">${esc(gameWord('Level'))}: <span class="${info.bonus ? 'aug' : ''}" title="${info.bonus ? L`${info.gem_level} from the gem, +${info.bonus} from gear` : L('Gem level')}">${info.level}</span></div>`;
  h += `<div class="sk-box">${g.weapon ? L('Weapon skill') : info.quality ? L`Quality +${info.quality}%` : ''}</div>`;
  h += `<div class="sk-socket main${g.weapon ? ' weapon' : ''}" style="left:${SOCKET_X[0]}%" data-tip="${i}:-1">${g.weapon ? WEAPON_IMAGE : gemImage([g.name], info.colour)}</div>`;
  for (let s = 0; s < 5; s++) {
    const sup = g.supports[s];
    if (sup) h += `<div class="sk-socket" style="left:${SOCKET_X[s + 1]}%" data-tip="${i}:${s}">${gemImage([sup.name], sup.colour)}</div>`;
    else if (s < sockets || (!g.weapon && s < info.sockets)) h += `<div class="sk-socket open" style="left:${SOCKET_X[s + 1]}%"></div>`;
  }
  return h + (target ? L('<div class="sk-target-note">Supports go here</div>') : '') + '</div>';
}

function renderSkills() {
  if (!SKILLS) return;
  const g = SKILLS.groups;
  const k = SKILLS.capacity, m = SKILLS.capacity_max;
  const capacity = ['str', 'dex', 'int'].map(a => `${ATTR_SHORT[a]} <span class="sk-cap">(${k[a]}/${m[a]})</span>`).join(', ');
  const rows = [];
  for (let i = 0; i < Math.max(ROWS, g.length); i++) rows.push(rowHtml(g[i], i));
  $('#skills-panel').innerHTML = L`<div class="sk-header"><div class="panel-title">Skills</div><div class="sk-capacity"><div>Support Gem Capacity:</div><div>${capacity}</div></div></div>` +
    rows.join('') + '<div class="sk-footer"></div>';
  const z = SKILLS.target;
  $('#skills-status').innerHTML = SKILLS.gem_mode
    ? L`<div class="good">Gem mode on.</div><div class="small">${z ? L`Copied supports go to <b>${esc(LS(G(z.name)))}</b>${z.new ? L(' (replacing its current ones)') : ''}.` : L('Now copy a skill gem.')}</div>` +
      L`<button class="button small" data-sk="mode-off" style="margin-top:6px">Turn off Gem mode</button>`
    : L`<div class="quiet small">Copy a skill gem and then its supports with Ctrl+Alt+C while Gem mode is on.</div><button class="button gold small" data-sk="mode-on" style="margin-top:6px">Turn on Gem mode</button>`;
  const gv = SKILLS.guide || {};
  const deviations = name => {
    const v = (gv.skills || []).find(s => s.skill === name);
    if (!v) return '';
    return v.missing.map(n => L`<span class="sk-guide missing" title="According to the guide (${guideAct(gv)}) this support belongs here">+ ${esc(G(n))}<span data-support="${esc(n)}"></span></span>`).join('') +
      v.extra.map(n => L`<span class="sk-guide extra" title="Not listed for this skill in the guide (${guideAct(gv)})">${esc(G(n))} not in the guide</span>`).join('');
  };
  renderGuide();
  $('#skills-list').innerHTML = g.map((x, i) => `<div class="sk-entry" data-skill="${x.id}"><div class="sk-entry-header"><b>${esc(LS(G(x.name)))}</b>` +
    `<span class="quiet small">${x.weapon ? L('Weapon') : x.info.sockets ? L`Level ${x.info.level || '?'} · ${x.supports.length}/${x.info.sockets} supports` : L`Level ${x.info.level || '?'}`}</span></div>` +
    `<div class="sk-supports">${x.supports.map(s => `<span class="sk-sup" style="border-color:${GEM_COLOUR[s.colour] || '#666'}">${esc(G(s.name))}<span class="small" data-support="${esc(s.name)}"></span>` +
      L`<button title="Remove support" data-sk="remove_support" data-id="${x.id}" data-name="${esc(s.name)}">×</button></span>`).join('') ||
      L('<span class="quiet small">no supports recorded</span>')}</div>` +
    '<div class="small sk-better"></div>' + (deviations(x.name) ? `<div class="sk-supports">${deviations(x.name)}</div>` : '') +
    ((x.recommended || []).length ? L`<details class="more sk-recommended"><summary>Supports recommended by the game</summary>` +
      x.recommended.map(e => L`<div class="small"><span class="quiet">Tier ${e.tier}:</span> ${e.supports.map(s => `<span class="sk-recommended-gem${s.has ? ' good' : ''}"><i class="mini-gem">${gemImage([s.name])}</i>${s.has ? '✓ ' : ''}${esc(G(s.name))}<span data-support="${esc(s.name)}"></span></span>`).join(' ')}</div>`).join('') +
      L('<div class="small quiet">The guide takes priority. Data: poe2db.tw</div></details>') : '') +
    L`<div class="button-group"><button class="button mini" data-sk="target" data-id="${x.id}" title="Gem mode on: the next supports you copy replace those of ${esc(LS(G(x.name)))}">Record supports</button>` +
    (x.weapon ? '' : L`<button class="button mini" data-sk="delete" data-id="${x.id}">Remove</button>`) + '</div></div>').join('');
  if (window.pobSkills) window.pobSkills();
}

function renderGuide() {
  const gv = SKILLS.guide || {};
  $('#skills-guide').innerHTML = gv.act
    ? L`<div class="small">Guide gems for <b>${guideAct(gv)}</b>${/^\d$/.test(gv.act) && String(gv.act) !== String(S?.calculated?.act) ? L` <span class="quiet">(none for Act ${S.calculated.act} yet)</span>` : ''}` +
      ` · <span class="quiet">${esc(LS(gv.source || ''))}${/\d\d\.\d\d\./.test(gv.source) ? '' : ', ' + shortTime(gv.status || '')}</span></div>` +
      (gv.missing_skills.length ? L`<div class="small" style="margin-top:4px">In the guide but not recorded: ${gv.missing_skills.map(s => `<span class="sk-guide missing">${esc(G(s))}</span>`).join(' ')}</div>` : '') +
      (gv.skills.every(s => !s.missing.length && !s.extra.length) && !gv.missing_skills.length ? L('<div class="good small" style="margin-top:4px">Everything matches the guide.</div>') : '') +
      ((gv.later || []).length ? L`<div class="quiet small" style="margin-top:4px">Later in the guide: ${gv.later.map(s => `${esc(G(s.skill))} (${fromLevel([s.level, 100])})`).join(', ')}</div>` : '') +
      ((gv.hints || []).length || gv.description ? L`<details class="notice"><summary>Notes of the guide</summary>${buildNote(gv.description)}${(gv.hints || []).map(h => `<div class="small build-text"><b>${esc(G(h.skill))}</b> ${esc(h.text)}</div>`).join('')}</details>` : '') +
      (gv.notes ? L`<details class="notice"><summary>AI note on the image</summary><div class="quiet small">${esc(gv.notes)}</div></details>` : '')
    : L('<div class="quiet small">No guide gems yet. Read in the build file of your guide. If it has none: open the “Skill Gems” section, choose your act, take a screenshot (Win+Shift+S) and read it in here or paste it with Ctrl+V.</div>');
}
async function readGuide(picture, button) {
  $('#guide-message').innerHTML = L('<span class="thinking">The AI is reading the gems from the image</span>');
  if (button) button.disabled = true;
  try {
    SKILLS = await api('/api/skills/guide', { act: S.calculated.act, ...picture });
    $('#guide-message').innerHTML = L`<span class="good">${SKILLS.read_in.amount} skills for Act ${SKILLS.read_in.act} read in.</span>`;
    renderSkills();
  } catch (e) { $('#guide-message').innerHTML = `<span class="error">${esc(e.message)}</span>`; }
  if (button) button.disabled = false;
}
$('#guide-shot').addEventListener('click', async e => {
  const picture = await chooseScreenshot(L('It should show the section “Skill Gems” of your guide.'));
  if (picture) readGuide(picture, e.target);
});
$('#guide-ai').addEventListener('click', e => askAi($('#ai-skills'), '/api/ai/skills', {}, e.target, L('Skills')));
addEventListener('paste', e => {
  if (!$('#tab-skills').classList.contains('active')) return;
  const file = pastedPicture(e);
  if (!file) return;
  e.preventDefault();
  pictureData(file).then(image => readGuide({ image }, $('#guide-shot')));
});
$('#skills-panel').addEventListener('click', e => {
  const t = e.target.closest('[data-tip]');
  if (!t || !SKILLS) return;
  const [gi, si] = t.dataset.tip.split(':').map(Number);
  const g = SKILLS.groups[gi];
  const name = g && (si >= 0 ? g.supports[si]?.name : g.name);
  if (name) window.open(wikiUrl(name), '_blank');
});

async function skillAction(data, path = '/api/skills') {
  try { SKILLS = await api(path, data); renderSkills(); poll(true); } catch (e) { showMessage(e.message); }
}
$('#tab-skills').addEventListener('click', async e => {
  const b = e.target.closest('[data-sk]');
  if (!b) return;
  const a = b.dataset.sk;
  if (a === 'mode-on' || a === 'mode-off') return skillAction({ on: a === 'mode-on' }, '/api/skills/mode');
  if (a === 'delete' && !await askYesNo(L('Remove the skill and its supports?'), L('Remove'))) return;
  skillAction({ action: a, id: b.dataset.id, name: b.dataset.name });
});
tooltipArea($('#skills-panel'), el => {
  const t = el.closest('[data-tip]');
  if (!t || !SKILLS) return null;
  const [gi, si] = t.dataset.tip.split(':').map(Number);
  const g = SKILLS.groups[gi];
  if (!g) return null;
  const note = L('<div class="tip-note">Click: open in wiki</div>');
  if (si >= 0) return g.supports[si] ? gemTip(g.supports[si], g.supports[si].name, 'support') + note : null;
  return (g.weapon ? nameTip(LS(g.name), L('<div class="tt-grey">Skill of your weapon</div>')) : gemTip(g.info, g.name, 'skill')) + note;
});
if ($('#tab-skills').classList.contains('active')) loadSkills();
