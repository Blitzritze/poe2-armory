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
  const reqs = Object.entries(info.anforderungen || {}).map(([k, v]) => k === 'level' ? L`Level <span class="tt-white">${v}</span>` : `<span class="tt-white">${v}</span> ${ATTR_SHORT[k]}`);
  const rows = [
    info.tags ? `<div class="tt-grey">${esc(info.tags)}</div>` : '',
    info.level ? `<div><span class="tt-grey">Level: </span><span class="${info.bonus ? 'tt-aug' : 'tt-white'}">${info.level}</span>` +
      (info.bonus ? L` <span class="tt-grey">(${info.gem_level} vom Gem, +${info.bonus} Ausrüstung)</span>` : '') + '</div>' : '',
    info.qualitaet ? `<div><span class="tt-grey">Quality: </span><span class="tt-aug">+${info.qualitaet}%</span></div>` : '',
    reqs.length ? `<div class="tt-grey">Requires: ${reqs.join(', ')}</div>` : '',
    kind === 'skill' ? L`<div class="tt-grey">Support-Sockel: <span class="tt-white">${info.sockel}</span></div>` : '',
  ].join('');
  const effect = (info.wirkung || []).map(z => `<div class="tt-mod">${esc(z)}</div>`).join('');
  return `<div class="tt rar-gem"><div class="tt-header"><div class="tt-name">${esc(name)}</div></div><div class="tt-body">${rows}` +
    (effect ? `<div class="tt-divider"></div>${effect}` : '') + '</div></div>';
}

function rowHtml(g, i) {
  if (!g) return `<div class="sk-row empty"></div>`;
  const target = SKILLS.gem_modus && SKILLS.ziel && SKILLS.ziel.id === g.id;
  const info = g.info;
  const sockets = g.waffe ? g.supports.length : Math.max(info.sockel, g.supports.length);
  let h = `<div class="sk-row${target ? ' target' : ''}" data-group="${i}">`;
  h += `<div class="sk-symbol" data-tip="${i}:-1">${g.waffe ? weaponSymbol(g.name) : gemImage([g.name + '|skill', g.name], info.farbe)}</div>`;
  h += `<div class="sk-name">${esc(g.name)}</div>`;
  if (info.level) h += `<div class="sk-level">Level: <span class="${info.bonus ? 'aug' : ''}" title="${info.bonus ? L`${info.gem_level} vom Gem, +${info.bonus} von der Ausrüstung` : L('Stufe des Gems')}">${info.level}</span></div>`;
  h += `<div class="sk-box">${g.waffe ? L('Waffen-Skill') : info.qualitaet ? L`Qualität +${info.qualitaet} %` : ''}</div>`;
  h += `<div class="sk-socket main${g.waffe ? ' weapon' : ''}" style="left:${SOCKET_X[0]}%" data-tip="${i}:-1">${g.waffe ? WEAPON_IMAGE : gemImage([g.name], info.farbe)}</div>`;
  for (let s = 0; s < 5; s++) {
    const sup = g.supports[s];
    if (sup) h += `<div class="sk-socket" style="left:${SOCKET_X[s + 1]}%" data-tip="${i}:${s}">${gemImage([sup.name], sup.farbe)}</div>`;
    else if (s < sockets || (!g.waffe && s < info.sockel)) h += `<div class="sk-socket open" style="left:${SOCKET_X[s + 1]}%"></div>`;
  }
  return h + (target ? L('<div class="sk-target-note">Supports gehen hierhin</div>') : '') + '</div>';
}

function renderSkills() {
  if (!SKILLS) return;
  const g = SKILLS.gruppen;
  const k = SKILLS.kapazitaet, m = SKILLS.kapazitaet_max;
  const capacity = ['str', 'dex', 'int'].map(a => `${ATTR_SHORT[a]} <span class="sk-cap">(${k[a]}/${m[a]})</span>`).join(', ');
  const rows = [];
  for (let i = 0; i < Math.max(ROWS, g.length); i++) rows.push(rowHtml(g[i], i));
  $('#skills-panel').innerHTML = L`<div class="sk-header"><div class="panel-title">Skills</div><div class="sk-capacity"><div>Support Gem Capacity:</div><div>${capacity}</div></div></div>` +
    rows.join('') + '<div class="sk-footer"></div>';
  const z = SKILLS.ziel;
  $('#skills-status').innerHTML = SKILLS.gem_modus
    ? L`<div class="good">Gem-Modus an.</div><div class="small">${z ? L`Kopierte Supports gehen zu <b>${esc(z.name)}</b>${z.neu ? L(' (ersetzen seine bisherigen)') : ''}.` : L('Jetzt einen Skill-Gem kopieren.')}</div>` +
      L`<button class="button small" data-sk="modus-aus" style="margin-top:6px">Gem-Modus ausschalten</button>`
    : L`<div class="quiet small">Skill-Gem und danach seine Supports mit Strg+Alt+C kopieren, während der Gem-Modus an ist.</div><button class="button gold small" data-sk="modus-an" style="margin-top:6px">Gem-Modus einschalten</button>`;
  const gv = SKILLS.guide || {};
  const deviations = name => {
    const v = (gv.skills || []).find(s => s.skill === name);
    if (!v) return '';
    return v.fehlt.map(n => L`<span class="sk-guide missing" title="Laut Guide (Akt ${gv.akt}) gehört dieser Support dazu">+ ${esc(n)}</span>`).join('') +
      v.extra.map(n => L`<span class="sk-guide extra" title="Steht im Guide (Akt ${gv.akt}) nicht bei diesem Skill">${esc(n)} nicht im Guide</span>`).join('');
  };
  renderGuide();
  $('#skills-list').innerHTML = g.map((x, i) => `<div class="sk-entry"><div class="sk-entry-header"><b>${esc(x.name)}</b>` +
    `<span class="quiet small">${x.waffe ? L('Waffe') : L`Level ${x.info.level || '?'} · ${x.supports.length}/${x.info.sockel} Supports`}</span></div>` +
    `<div class="sk-supports">${x.supports.map(s => `<span class="sk-sup" style="border-color:${GEM_COLOUR[s.farbe] || '#666'}">${esc(s.name)}` +
      L`<button title="Support entfernen" data-sk="support-weg" data-id="${x.id}" data-name="${esc(s.name)}">×</button></span>`).join('') ||
      L('<span class="quiet small">keine Supports erfasst</span>')}</div>` +
    (deviations(x.name) ? `<div class="sk-supports">${deviations(x.name)}</div>` : '') +
    ((x.empfohlen || []).length ? L`<details class="more sk-recommended"><summary>Vom Spiel empfohlene Supports</summary>` +
      x.empfohlen.map(e => L`<div class="small"><span class="quiet">Stufe ${e.stufe}:</span> ${e.supports.map(s => `<span class="sk-recommended-gem${s.hat ? ' good' : ''}"><i class="mini-gem">${gemImage([s.name])}</i>${s.hat ? '✓ ' : ''}${esc(s.name)}</span>`).join(' ')}</div>`).join('') +
      L('<div class="small quiet">Der Guide geht vor. Daten: poe2db.tw</div></details>') : '') +
    L`<div class="button-group"><button class="button mini" data-sk="ziel" data-id="${x.id}" title="Gem-Modus an: Die nächsten kopierten Supports ersetzen die von ${esc(x.name)}">Supports erfassen</button>` +
    (x.waffe ? '' : L`<button class="button mini" data-sk="loeschen" data-id="${x.id}">Entfernen</button>`) + '</div></div>').join('');
}

function renderGuide() {
  const gv = SKILLS.guide || {};
  $('#skills-guide').innerHTML = gv.akt
    ? L`<div class="small">Guide-Gems für <b>Akt ${esc(gv.akt)}</b>${String(gv.akt) !== String(S?.berechnet?.akt) ? L` <span class="quiet">(für Akt ${S.berechnet.akt} noch keine)</span>` : ''}` +
      ` · <span class="quiet">${esc(LS(gv.quelle || ''))}, ${esc((gv.stand || '').slice(8, 10))}.${esc((gv.stand || '').slice(5, 7))}.</span></div>` +
      (gv.fehlende_skills.length ? L`<div class="small" style="margin-top:4px">Im Guide, aber nicht erfasst: ${gv.fehlende_skills.map(s => `<span class="sk-guide missing">${esc(s)}</span>`).join(' ')}</div>` : '') +
      (gv.skills.every(s => !s.fehlt.length && !s.extra.length) && !gv.fehlende_skills.length ? L('<div class="good small" style="margin-top:4px">Alles wie im Guide.</div>') : '') +
      (gv.hinweise ? L`<details class="notice"><summary>Notiz der KI zum Bild</summary><div class="quiet small">${esc(gv.hinweise)}</div></details>` : '')
    : L('<div class="quiet small">Noch keine Guide-Gems. Im Guide den Bereich „Skill Gems“ öffnen, deinen Akt wählen, Screenshot machen (Win+Shift+S) und hier einlesen oder mit Strg+V einfügen.</div>');
}
async function readGuide(image, button) {
  $('#guide-message').innerHTML = L('<span class="thinking">Die KI liest die Gems aus dem Bild</span>');
  if (button) button.disabled = true;
  try {
    SKILLS = await api('/api/skills/guide', { akt: S.berechnet.akt, bild: image });
    $('#guide-message').innerHTML = L`<span class="good">${SKILLS.eingelesen.anzahl} Skills für Akt ${SKILLS.eingelesen.akt} eingelesen.</span>`;
    renderSkills();
  } catch (e) { $('#guide-message').innerHTML = `<span class="error">${esc(e.message)}</span>`; }
  if (button) button.disabled = false;
}
$('#guide-shot').addEventListener('click', e => readGuide(null, e.target));
$('#guide-ai').addEventListener('click', e => askAi($('#ai-skills'), '/api/ai/skills', {}, e.target));
addEventListener('paste', e => {
  if (!$('#tab-skills').classList.contains('active')) return;
  const file = [...(e.clipboardData?.files || [])].find(f => f.type.startsWith('image/'));
  if (!file) return;
  e.preventDefault();
  const r = new FileReader();
  r.onload = () => readGuide(r.result, $('#guide-shot'));
  r.readAsDataURL(file);
});
$('#skills-panel').addEventListener('click', e => {
  const t = e.target.closest('[data-tip]');
  if (!t || !SKILLS) return;
  const [gi, si] = t.dataset.tip.split(':').map(Number);
  const g = SKILLS.gruppen[gi];
  const name = g && (si >= 0 ? g.supports[si]?.name : g.name);
  if (name) window.open(wikiUrl(name), '_blank');
});

async function skillAction(data, path = '/api/skills') {
  try { SKILLS = await api(path, data); renderSkills(); poll(true); } catch (e) { alert(e.message); }
}
$('#tab-skills').addEventListener('click', e => {
  const b = e.target.closest('[data-sk]');
  if (!b) return;
  const a = b.dataset.sk;
  if (a === 'modus-an' || a === 'modus-aus') return skillAction({ an: a === 'modus-an' }, '/api/skills/modus');
  if (a === 'loeschen' && !confirm(L('Skill samt Supports entfernen?'))) return;
  skillAction({ aktion: a, id: b.dataset.id, name: b.dataset.name });
});
tooltipArea($('#skills-panel'), el => {
  const t = el.closest('[data-tip]');
  if (!t || !SKILLS) return null;
  const [gi, si] = t.dataset.tip.split(':').map(Number);
  const g = SKILLS.gruppen[gi];
  if (!g) return null;
  const note = L('<div class="tip-note">Klick: im Wiki öffnen</div>');
  if (si >= 0) return g.supports[si] ? gemTip(g.supports[si], g.supports[si].name, 'support') + note : null;
  return (g.waffe ? nameTip(g.name, L('<div class="tt-grey">Skill deiner Waffe</div>')) : gemTip(g.info, g.name, 'skill')) + note;
});
if ($('#tab-skills').classList.contains('active')) loadSkills();
