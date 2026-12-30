'use strict';
// The character tab: on the left what you wear (the inventory is drawn in app.js), on the right what stands out and your values.
// Attributes and resistances come from the gear, Life, Energy Shield, Mana and Spirit are carried on from the last time you entered your
// values. What has changed since then is blue, as “augmented” values in the game, with an explanation in the tooltip.
let charEditing = false, charDirty = false, charSource = null, charPlaceAct = null;  // charPlaceAct: {place, act} as read from a screenshot
function charValues() {
  const c = S.char, b = S.calculated, sy = c.sync || {};
  const r = e => b.resi[e].uncapped;
  return {
    level: c.level, place: sy.place || '', ...(b.attributes_known ? b.attributes : { str: '', dex: '', int: '' }),
    life: b.life_estimated ?? sy.life ?? '', es: b.es_estimated ?? b.total.es ?? '',
    mana: b.mana_estimated ?? sy.mana ?? '', spirit: b.spirit_estimated ?? sy.spirit ?? '',
    armour: b.armour_pct ?? sy.armour_pct ?? '', evasion: b.evasion_pct ?? sy.evasion_pct ?? '', block: sy.block_pct ?? '',
    fire: r('fire'), cold: r('cold'), lightning: r('lightning'), chaos: r('chaos'),
  };
}
function syncValue(k) {
  const sy = S.char.sync || {};
  if (k in ELEM) return sy.place_act === S.char.act ? sy.resi_uncapped?.[k] : undefined;
  return { level: sy.level, life: sy.life, es: sy.es, mana: sy.mana, spirit: sy.spirit, str: sy.str, dex: sy.dex, int: sy.int }[k];
}
const actName = n => (n > 6 ? L('Endgame') : L`Act ${n}`);
const attrName = a => G(ATTR[a]);

function renderCharacter(force) {
  if (!S) return;
  const c = S.char, sy = c.sync || {}, w = charValues(), className = (c.class || '').replace(/\s*\(.*\)\s*$/, '');
  $('#char-status').textContent = sy.time ? L`Synced on ${shortTime(sy.time)}` + (sy.source ? ` · ${sy.source}` : '') : L('Not synced yet');
  $('#char-head').innerHTML = `<div class="char-avatar">${esc((c.name || '?').slice(0, 1).toUpperCase())}${(S.portrait || []).length ? `<img src="${iconUrl(S.portrait)}" alt="" onload="imageThere(this)" onerror="this.remove()">` : ''}</div>` +
    `<div><div class="char-name">${esc(c.name || L('Character'))}</div><div class="quiet">${[`${esc(gameWord('Level'))} ${esc(w.level)}`, esc(className.split(' / ').map(G).join(' / ')), esc(G(w.place))].filter(Boolean).join(' · ')}</div></div>`;
  renderStandsOut();
  if (charEditing && !force) return;  // do not overwrite what is being typed
  $('#char-panel').innerHTML = charEditing ? editForm(w) : valueTiles(w);
  $('#char-edit-bar').hidden = !charEditing;
  $('#char-edit').setAttribute('aria-expanded', String(charEditing));
  $('#char-apply').disabled = true;
  charDirty = false;
}
function editCharacter(on) {
  charEditing = on;
  renderCharacter(true);
  if (on) $('#char-panel').scrollIntoView({ block: 'nearest' });
}

function valueTiles(w) {
  const c = S.char, sy = c.sync || {}, b = S.calculated, n = b.act + 1;
  const penalty = c.resi_penalty?.[String(n)] ?? -10 * (n - 1), assumed = !(c.resi_penalty_confirmed || []).includes(n);
  const tile = (k, label, value, below = '', cls = '', title = '') => {
    const ref = syncValue(k), changed = ref != null && w[k] !== '' && +ref !== +w[k];
    if (changed && ['life', 'es', 'mana'].includes(k)) below = L('<span class="small quiet">estimated</span>');
    return `<div class="value-tile${changed ? ' carried-on' : ''}" title="${esc([title, changed ? L`Changed since the sync: ${ref} → ${w[k]} (gear, level or quests)` : ''].filter(Boolean).join(' · '))}"><span class="value-label ${cls}">${label}</span><b>${value}</b>${below}</div>`;
  };
  const shown = v => (v === '' || v == null ? '–' : esc(fmt(v)));
  // An export code only has the ratings. Without the values of the monsters the percentages cannot be calculated from them
  const percent = k => (w[k] !== '' ? `${esc(w[k])}%` : sy[k] != null ? `<span title="${esc(L('Rating, from Path of Building 2. The game shows a percentage for your level.'))}">${esc(sy[k])}</span>` : '–');
  const resi = Object.keys(ELEM).map(e => {
    const next = b.resi_next[e].value, highest = b.resi[e].max, title = L`uncapped ${w[e]}%` + (highest === 75 ? '' : ' · ' + L`at most ${highest}%`);
    return tile(e, ELEM[e], `${b.resi[e].value}%`, n > 7 ? '' : `<span class="small quiet" title="${esc(L`Resistance penalty ${penalty}%` + (assumed ? L(', assumed') : ''))}">${actName(n)}: <span class="resi-${resiClass(next)}">${next}%</span></span>`, `e-${e}`, title);
  }).join('');
  const attributes = ['str', 'dex', 'int'], changed = attributes.some(a => syncValue(a) != null && +syncValue(a) !== +w[a]);
  return L`<h4 class="char-h">Resistances</h4><div class="value-tiles">${resi}</div>` +
    L`<h4 class="char-h">Life and defences</h4><div class="value-tiles small-tiles">${tile('life', L('Life'), shown(w.life))}${tile('es', panelWord('Energy Shield'), shown(w.es))}${tile('mana', panelWord('Mana'), shown(w.mana))}${tile('spirit', panelWord('Spirit'), shown(w.spirit))}` +
    `${tile('armour', panelWord('Armour'), percent('armour'))}${tile('evasion', panelWord('Evasion'), percent('evasion'))}${tile('block', panelWord('Block'), percent('block'))}` +
    `<div class="value-tile${changed ? ' carried-on' : ''}"><span class="value-label">${attributes.map(attrName).join(' / ')}</span><b>${b.attributes_known ? attributes.map(a => esc(w[a])).join(' / ') : '–'}</b></div></div>`;
}
const resiClass = v => (v >= 75 ? 'cap' : v >= 40 ? 'ok' : 'bad');

// The values of the character panel of the game as fields, only while you are changing them
function editForm(w) {
  const field = (k, label, type = 'number', unit = '') => `<label class="value-field${type === 'text' ? ' wide' : ''}"><span class="value-label${k in ELEM ? ` e-${k}` : ''}">${label}${unit}</span><input data-field="${k}" type="${type}" value="${esc(type === 'text' ? G(w[k]) : w[k])}"${type === 'text' ? ` data-english="${esc(w[k])}"` : ''}></label>`;
  return L`<h4 class="char-h">Your values, as in the character panel of the game</h4><div class="value-tiles">${field('level', esc(gameWord('Level')))}${field('place', L('Location'), 'text')}` +
    `${field('str', L('Strength'))}${field('dex', L('Dexterity'))}${field('int', L('Intelligence'))}${field('spirit', panelWord('Spirit'))}${field('life', L('Life'))}${field('es', panelWord('Energy Shield'))}${field('mana', panelWord('Mana'))}` +
    `${field('armour', panelWord('Armour'), 'number', ' %')}${field('evasion', panelWord('Evasion'), 'number', ' %')}${field('block', panelWord('Block'), 'number', ' %')}</div>` +
    L`<h4 class="char-h">Resistances</h4><div class="quiet small">The number in brackets in the game, which can be above 75%.</div><div class="value-tiles">${Object.keys(ELEM).map(e => field(e, ELEM[e], 'number', ' %')).join('')}</div>`;
}
$('#char-panel').addEventListener('input', e => {
  const inp = e.target.closest('input[data-field]');
  if (!inp) return;
  charDirty = true;
  $('#char-apply').disabled = false;
  inp.closest('.value-field').classList.add('changed');
});

// What is weak right now or soon, found by the server (next_steps.py)
function renderStandsOut() {
  const list = r => r.map(x => `<span class="e-${x.element}">${ELEM[x.element]}</span> ${x.value}%`).join(', '), item = x => (x.slot === 'gem' ? esc(needName(x.name)) : esc(LS(S.slot_label[x.slot])));
  const text = {
    no_values: () => ['info', L('Your values have not been read in yet, so the app only knows your gear.') + ` <button class="button mini" data-char-edit>${L('Update values')}</button>`],
    empty: x => ['info', L`Nothing recorded for: ${x.slots.map(s => esc(LS(S.slot_label[s]))).join(', ')}`],
    needs: x => ['bad', x.attr === 'level' ? L`<b>${item(x)}</b> requires level ${x.needs}, you are level ${x.has}` : L`<b>${item(x)}</b> needs ${x.needs} ${attrName(x.attr)}, you have ${x.has}`],
    low: x => ['bad', L`<b>Low resistance:</b> ${list(x.resi)}`],
    next: x => ['soon', L`<b>Falls ${nextAct(x.act)}:</b> ${list(x.resi)}`],
    tight: x => ['info', L`<b>Little to spare:</b> ${x.items.map(i => `${i.margin} ${attrName(i.attr)} (${item(i)})`).join(', ')}`],
  };
  $('#stands-out').innerHTML = S.stands_out.map(x => text[x.kind](x)).map(([kind, html]) => `<div class="stands-out ${kind}"><i aria-hidden="true"></i><span>${html}</span></div>`).join('') ||
    L('<div class="good">✓ Nothing. Your resistances and requirements are fine, also in the next act.</div>');
}

function charField(k) {
  const el = $(`#char-panel input[data-field="${k}"]`), x = el?.dataset.english && el.value === G(el.dataset.english) ? el.dataset.english : el?.value;  // the place is stored in English
  return x === '' || x == null ? null : (k === 'place' ? x : wholeAmount(x) ?? +x);  // “1.234” Life
}
// The act the values belong to. Until you change it, the field shows the place of the last time, which says nothing about now. After a screenshot it is the place on it.
// A place the page does not know can be in the language of the game, the server translates it.
function actOfThePanel(place) {
  if (charPlaceAct?.act && charPlaceAct.place === place) return charPlaceAct.act;
  return place && (charPlaceAct || place !== S.char.sync?.place) ? PLACE_ACT[place.trim().toLowerCase()] : S.char.act;
}
$('#char-apply').addEventListener('click', async () => {
  const place = charField('place') || '';
  const d = {
    level: charField('level'), place: place, place_act: actOfThePanel(place),
    life: charField('life'), es: charField('es'), mana: charField('mana'), spirit: charField('spirit'),
    str: charField('str'), dex: charField('dex'), int: charField('int'),
    armour_pct: charField('armour'), evasion_pct: charField('evasion'), block_pct: charField('block'),
    resi_uncapped: Object.fromEntries(Object.keys(ELEM).map(e => [e, charField(e)])),
    use_image: !!charSource,
  };
  if ([d.str, d.dex, d.int].some(x => x == null)) return showMessage(L('Str, Dex and Int are required.'));
  try {
    const r = await api('/api/sync', d);
    charSource = null; charPlaceAct = null;
    editCharacter(false);
    const others = Object.entries(r.char.other_resi || {}).filter(([, v]) => v);
    $('#char-note').innerHTML = others.length
      ? L`<span class="note">Applied. The app found resistances that come neither from gear nor from quests: ${others.map(([e, v]) => `${ELEM[e]} ${v > 0 ? '+' : ''}${v} %`).join(', ')}. If they
      come from the passive tree, all is well; otherwise you probably swapped an item that is not recorded in the app yet.</span>` : '';
    await poll(true);
  } catch (e) { showMessage(e.message); }
});
$('#char-reset').addEventListener('click', () => { charSource = null; charPlaceAct = null; $('#char-note').innerHTML = ''; editCharacter(false); });
$('#char-edit').addEventListener('click', () => editCharacter(!charEditing));
$('#stands-out').addEventListener('click', e => { if (e.target.closest('[data-char-edit]')) editCharacter(true); });
$('#char-screenshot').addEventListener('click', async e => {
  if (!await aiReady()) return;
  const k = e.target, picture = await chooseScreenshot(L('It should show the whole character panel of the game.'));
  if (!picture) return;
  k.disabled = true; k.textContent = L('AI is reading …');
  try {
    const r = await api('/api/ai/screenshot', picture, k);
    const w = r.values, ru = w.resi_uncapped || w.resi || {};
    const setField = (f, v) => { const inp = $(`#char-panel input[data-field="${f}"]`); if (inp && v != null) { inp.value = v; inp.dispatchEvent(new Event('input', { bubbles: true })); } };
    if (w.is_character_panel !== false) {
      editCharacter(true);
      for (const [f, v] of Object.entries({ level: w.level, place: w.place, str: w.str, dex: w.dex, int: w.int, life: w.life,
        es: w.es, mana: w.mana, spirit: w.spirit, armour: w.armour_pct, evasion: w.evasion_pct, block: w.block_pct, ...ru })) setField(f, v);
      charSource = r.source; charPlaceAct = w.place || w.act ? { place: charField('place') || '', act: w.act } : null;
    }
    $('#char-note').innerHTML = (w.is_character_panel === false
      ? L('<span class="warning">According to the AI, this picture does not show the character panel.</span>')
      : L('<span class="note">Read in. Changed values glow gold. Please check them and click “Apply”.</span>')) +
      `<div class="quiet small">${esc(LS(r.source))}</div><img src="/api/image?name=${encodeURIComponent(r.image)}&t=${Date.now()}" alt="">`;
  } catch (err) { showMessage(L('Reading failed: ') + err.message); }
  k.disabled = false; k.textContent = L('Read screenshot');
});

// ---------- Folded up: what the gear gives, and all requirements ----------
function castsSpells() { const sp = S?.char?.build?.focus || []; return !sp.length || sp.includes('spells'); }
function renderBuild() {
  const b = S.calculated, s = b.total, row = (l, v, cls = '') => `<div class="row"><span>${l}</span><span class="value ${cls}">${v}</span></div>`;
  const reqs = ['str', 'dex', 'int'].map(a => {
    const x = b.requirements.filter(q => q.attr === a).sort((p, q) => p.margin - q.margin)[0];
    if (!x) return row(attrName(a), L('no requirement'), '');
    return row(L`${attrName(a)} · ${esc(x.slot === 'gem' ? needName(x.name) : S.slot_label[x.slot])} needs ${x.needs}`, L`Margin ${x.margin}`, x.margin < 0 ? 'very-tight' : x.margin <= 3 ? 'tight' : '');
  }).join('');
  const out = [
    row(L('Life'), L`+${s.life || 0} <span class="quiet">(+${(s.life_eq || 0) - (s.life || 0)} from Str)</span>`),
    row(LS('Energy Shield'), s.es || 0), row(L('Movement Speed'), `${s.ms || 0}%`),
  ].concat(castsSpells() ? [
    row(L('+Level Physical / all Spells'), `+${s.lvl_phys || 0} / +${s.lvl_all || 0}`),
    row(L('Spell Damage (increased / more)'), `${s.spell_inc || 0}% / ${s.spell_more || 0}%`),
    row(L('Extra Lightning / Cold'), `${s.extra_lightning || 0}% / ${s.extra_cold || 0}%`),
    row(L('Cast Speed'), `${s.cast_speed || 0}%`),
  ] : []).join('');
  $('#build').innerHTML = L`<div class="build-grid"><div><h4>From gear</h4>${out}</div><div><h4>Tightest requirements</h4>${reqs}</div></div>`;
}

// ---------- Character: gear according to the guide (per act, via screenshot) ----------
const guideAct = g => g.name ? esc(g.name) : g.act === 'final' ? L('Endgame') : L`Act ${esc(g.act)}`;
function renderGuideGear() {
  const g = S.guide_gear;
  $('#guide-gear-act').innerHTML = g ? `· ${guideAct(g)}` : '';
  $('#guide-gear').innerHTML = g
    ? `<div class="quiet small">${esc(LS(g.source || ''))}</div>` +
      `<div class="gear-grid">${g.slots.map(s => `<div class="gear-slot"><b>${esc(LS(s.slot))}</b> <span class="quiet">${esc(G(s.item || ''))}</span>${levelNote(s.levels)}` +
        (s.values.length ? `<div class="small">${s.values.map(z => esc(G(z))).join(' · ')}</div>` : '') + buildOptional(s.optional) + buildNote(s.note) + '</div>').join('')}</div>` +
      (g.notes ? L`<details class="notice" ${stayOpen('guide-gear-notes')}><summary>AI note on the image</summary><div class="quiet small">${esc(g.notes)}</div></details>` : '')
    : L('<div class="quiet small">Not read in yet.</div>');
}
async function readGear(picture, button) {
  $('#guide-gear-part').open = true;
  $('#gear-message').innerHTML = L('<span class="thinking">The AI is reading the gear from the image</span>');
  if (button) button.disabled = true;
  try {
    const r = await api('/api/guide/gear', { act: S.calculated.act, ...picture }, $('#gear-message'));
    $('#gear-message').innerHTML = L`<span class="good">${r.read_in.amount} slot${r.read_in.amount === 1 ? '' : 's'} for ${guideAct(r.read_in)} read in.</span>`;
    poll(true);
  } catch (e) { $('#gear-message').innerHTML = `<span class="error">${esc(e.message)}</span>`; }
  if (button) button.disabled = false;
}
$('#gear-shot').addEventListener('click', async e => {
  if (!await aiReady()) return;
  const picture = await chooseScreenshot(L('It should show the section “Equipment” of your guide.'));
  if (picture) readGear(picture, e.target);
});
addEventListener('paste', async e => {
  if (!$('#tab-character').classList.contains('active') || S?.ai?.off) return;
  const file = pastedPicture(e);
  if (!file) return;
  e.preventDefault();
  if (await aiReady()) readGear({ image: await pictureData(file) }, $('#gear-shot'));
});
