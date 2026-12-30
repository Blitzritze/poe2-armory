'use strict';
// Build a search string by clicking: items, rarity, modifiers with a least value. The string itself is made by the server from the
// game data (search_builder.py), in the language of the game. Every line has to fit, inside a line one modifier is enough.

let BUILDER = null;  // {choice, options, result, id: of the saved search that is being changed}
const emptyChoice = () => ({ classes: [], rarities: [], level: 0, rows: [], rest: [] });
const modText = t => { const m = BUILDER.options.byText[t]; return (m ? m.shown : t).replace(/#/g, '…'); };

async function openBuilder(choice = null, id = '') {
  const box = $('#search-builder');
  $('#search-build').textContent = L('Close');
  if (!BUILDER?.options || BUILDER.options.game !== gameLanguage) {
    box.innerHTML = L('<span class="thinking">Loading the modifiers</span>');
    box.hidden = false;
    try {
      const o = await api('/api/search/options');
      o.byText = Object.fromEntries(o.modifiers.map(m => [m.text, m]));
      BUILDER = { options: o };
    } catch (e) { box.innerHTML = `<span class="error">${esc(e.message)}</span>`; return; }
  }
  Object.assign(BUILDER, { choice: { ...emptyChoice(), ...structuredClone(choice || {}) }, id, more: false, or: null, find: '' });
  box.hidden = false;
  drawBuilder();
  await buildString();
  box.scrollIntoView({ block: 'nearest' });
}

function drawBuilder() {
  const { choice: c, options: o } = BUILDER;
  const first = o.classes.filter(x => x.first || c.classes.includes(x.name)), shown = BUILDER.more ? o.classes : first;
  const chip = (group, value, text, on) => `<button type="button" class="pick${on ? ' on' : ''}" data-pick="${group}" data-value="${esc(value)}" aria-pressed="${on}">${esc(text)}</button>`;
  $('#search-builder').innerHTML = (o.suggestions.length ? L`<div class="sb-line"><span class="sb-name">Suggestions</span><div>${o.suggestions.map((s, i) => `<button type="button" class="pick idea" data-idea="${i}">${esc(LS(s.name))}</button>`).join('')}</div></div>` : '') +
    L`<div class="sb-line"><span class="sb-name">Items</span><div>${shown.map(x => chip('classes', x.name, x.shown, c.classes.includes(x.name))).join('')}` +
      (first.length < o.classes.length ? `<button type="button" class="button mini" data-build="more">${BUILDER.more ? L('Fewer') : L('More')}</button>` : '') + '</div></div>' +
    L`<div class="sb-line"><span class="sb-name">Rarity</span><div>${o.rarities.map(x => chip('rarities', x.name, x.shown, c.rarities.includes(x.name))).join('')}
      <label class="small sb-level">Item level from <input type="number" min="1" max="99" id="sb-level" value="${c.level || ''}"></label></div></div>` +
    L`<div class="sb-line"><span class="sb-name">Modifiers</span><div><div id="sb-rows">${c.rows.map(searchRow).join('')}</div>
      <input type="search" id="sb-find" autocomplete="off" placeholder="Add a modifier, e.g. movement speed" aria-label="Add a modifier, e.g. movement speed" value="${esc(BUILDER.find)}"><div id="sb-hits"></div></div></div>` +
    (c.rest.length ? L`<div class="sb-line"><span class="sb-name">Unchanged</span><div>${c.rest.map((t, i) => `<code class="sb-rest">${esc(t)}<button type="button" data-build="rest" data-i="${i}" title="${esc(L('Remove'))}" aria-label="${esc(L('Remove'))}">×</button></code>`).join('')}
      <div class="quiet small">These parts cannot be shown as clicks. They stay as they are.</div></div></div>` : '') +
    L`<div id="sb-result"></div>
    <div class="search-own sb-paste"><div class="search-new"><input id="sb-paste" type="text" maxlength="5000" placeholder="Paste a search string to go on with it" aria-label="Paste a search string to go on with it"><button type="button" class="button small" data-build="read">Read</button></div></div>`;
  drawHits();
  drawResult();
}
function searchRow(row, r) {
  return `<div class="sb-row${row.not ? ' not' : ''}"><button type="button" class="button mini" data-build="not" data-r="${r}" title="${esc(L('Switch between must have and must not have'))}">${row.not ? L('without') : L('with')}</button><div>` +
    row.mods.map((m, i) => `<span class="sb-mod">${i ? L('<i>or</i> ') : ''}${esc(modText(m.text))}${m.text.includes('#') ? L` <label>from <input type="number" min="0" data-least data-r="${r}" data-i="${i}" value="${m.min ?? ''}" placeholder="${BUILDER.options.byText[m.text]?.range || ''}"></label>` : ''}` +
      `<button type="button" data-build="drop" data-r="${r}" data-i="${i}" title="${esc(L('Remove'))}" aria-label="${esc(L('Remove'))}">×</button></span>`).join(' ') +
    `<button type="button" class="button mini${BUILDER.or === r ? ' gold' : ''}" data-build="or" data-r="${r}" title="${esc(L('One of these modifiers is enough'))}">${L('+ or')}</button></div></div>`;
}
// The modifiers these items can have, that fit what has been typed, in the language of the game or in English
function drawHits() {
  const { options: o, choice: c } = BUILDER, words = BUILDER.find.toLowerCase().split(/\s+/).filter(Boolean), used = new Set(c.rows.flatMap(r => r.mods.map(m => m.text)));
  const fits = words.length ? o.modifiers.filter(m => !used.has(m.text) && (!c.classes.length || m.classes.some(x => c.classes.includes(o.kinds[x]))) && words.every(w => m.low.includes(w))) : [];
  const weight = m => c.classes.length ? -m.classes.filter(x => c.classes.includes(o.kinds[x])).length : -m.classes.length;
  const hits = fits.sort((a, b) => weight(a) - weight(b) || a.shown.length - b.shown.length).slice(0, 12);
  $('#sb-hits').innerHTML = hits.map(m => `<button type="button" class="sb-hit" data-add="${esc(m.text)}">${esc(m.shown.replace(/#/g, '…'))}${m.range ? ` <span class="quiet small">${esc(m.range)}</span>` : ''}</button>`).join('') +
    (words.length && !hits.length ? L('<div class="quiet small">No modifier with these words on these items.</div>') : '') +
    (fits.length > hits.length ? L`<div class="quiet small">${fits.length - hits.length} more. Type another word.</div>` : '');
}
function drawResult() {
  const r = BUILDER.result;
  if (!$('#sb-result')) return;
  $('#sb-result').innerHTML = !r?.string ? L('<div class="quiet small">Click what you are looking for.</div>') :
    `<code class="search-string">${esc(r.string)}</code>` +
    L`<div class="small ${r.length > r.limit ? 'error' : 'quiet'}">${r.length} of ${r.limit} characters${r.length > r.limit ? L('. That is too long for the search field. Leave something out or split it into two searches.') : ''}</div>` +
    (r.unknown.length ? L`<div class="note small">Not known in the language of your game, so left out: ${r.unknown.map(t => esc(modText(t))).join(', ')}</div>` : '') +
    (r.unclear.length ? L`<div class="note small">Cannot be told apart from another modifier, so left out: ${r.unclear.map(t => esc(modText(t))).join(', ')}</div>` : '') +
    (r.low.length ? L`<div class="note small">No value reaches 1, so the number is left out: ${r.low.map(m => L`${esc(modText(m.text))} (the highest value is ${m.to})`).join(', ')}</div>` : '') +
    (r.also.length ? L`<div class="note small">The game has the same name for these skills, so they are found as well: ${r.also.map(esc).join(', ')}</div>` : '') +
    L`<div class="button-group"><button type="button" class="button gold small" data-build="copy">Copy</button><input type="text" id="sb-name" maxlength="80" placeholder="Name" aria-label="Name" value="${esc(BUILDER.name || '')}"><button type="button" class="button small" data-build="save">${BUILDER.id ? L('Save changes') : L('Save')}</button></div>`;
}
let building = 0;
async function buildString() {
  const mine = ++building;
  try {
    const r = await api('/api/search/build', { choice: BUILDER.choice });
    if (mine !== building) return;  // something else has been clicked in the meantime
    BUILDER.result = r;
    const name = $('#sb-name')?.value;
    if (name !== undefined) BUILDER.name = name;
    drawResult();
  } catch (e) { if ($('#sb-result')) $('#sb-result').innerHTML = `<div class="error">${esc(e.message)}</div>`; }
}

$('#search-build').addEventListener('click', () => { if (!$('#search-builder').hidden) return closeBuilder(); if (BUILDER) BUILDER.name = ''; openBuilder(); });
$('#search-builder').addEventListener('click', async e => {
  const b = e.target.closest('button');
  if (!b || !BUILDER) return;
  const c = BUILDER.choice, d = b.dataset, r = +d.r;
  if (d.idea) { const s = BUILDER.options.suggestions[+d.idea]; BUILDER.choice = { ...emptyChoice(), ...structuredClone(s.choice) }; BUILDER.name = LS(s.name); BUILDER.id = ''; }
  else if (d.pick) { const list = c[d.pick], i = list.indexOf(d.value); if (i < 0) list.push(d.value); else list.splice(i, 1); }
  else if (d.add) {
    const mod = { text: d.add, min: null };
    if (BUILDER.or !== null && c.rows[BUILDER.or]) c.rows[BUILDER.or].mods.push(mod); else c.rows.push({ mods: [mod], not: false });
    BUILDER.find = ''; BUILDER.or = null;
  }
  else if (d.build === 'more') { BUILDER.more = !BUILDER.more; return drawBuilder(); }
  else if (d.build === 'not') c.rows[r].not = !c.rows[r].not;
  else if (d.build === 'or') { BUILDER.or = BUILDER.or === r ? null : r; drawBuilder(); return $('#sb-find').focus(); }
  else if (d.build === 'drop') { c.rows[r].mods.splice(+d.i, 1); if (!c.rows[r].mods.length) c.rows.splice(r, 1); BUILDER.or = null; }
  else if (d.build === 'rest') c.rest.splice(+d.i, 1);
  else if (d.build === 'read') return readSearch($('#sb-paste').value.trim());
  else if (d.build === 'copy') {
    b.textContent = await copyText(BUILDER.result.string) ? L('Copied ✓') : L('Error');
    return setTimeout(() => { b.textContent = L('Copy'); }, 1800);
  }
  else if (d.build === 'save') {
    try {
      await keepSearches(api('/api/searches', { action: BUILDER.id ? 'change' : 'new', id: BUILDER.id, name: $('#sb-name').value.trim() || ownName(c), string: BUILDER.result.string, choice: c }));
      renderSearches(); closeBuilder();
    } catch (err) { showMessage(err.message); }
    return;
  }
  else return;
  drawBuilder();
  if (d.add) $('#sb-find').focus();
  buildString();
});
let typing;
$('#search-builder').addEventListener('input', e => {
  const c = BUILDER.choice, t = e.target;
  if (t.id === 'sb-find') { BUILDER.find = t.value; return drawHits(); }
  if (t.id === 'sb-level') c.level = Math.min(99, Math.max(0, +t.value || 0));
  else if ('least' in t.dataset) c.rows[+t.dataset.r].mods[+t.dataset.i].min = t.value === '' ? null : Math.max(0, +t.value);
  else return;
  clearTimeout(typing); typing = setTimeout(buildString, 250);
});
$('#search-builder').addEventListener('keydown', e => {
  if (e.key !== 'Enter') return;
  if (e.target.id === 'sb-find') $('#sb-hits .sb-hit')?.click();
  if (e.target.id === 'sb-paste') readSearch(e.target.value.trim());
  if (e.target.id === 'sb-name') $('#sb-result [data-build="save"]').click();
});
// The first Esc closes the suggestions, the next one the overlay (overlay.js)
function closeHits(e) {
  if (e.key !== 'Escape' || e.defaultPrevented || !BUILDER?.find || !$('#sb-hits')?.checkVisibility()) return;
  e.preventDefault();
  const inside = $('#sb-hits').contains(document.activeElement);
  BUILDER.find = $('#sb-find').value = '';
  drawHits();
  if (inside) $('#sb-find').focus();
}
document.addEventListener('keydown', closeHits);
function closeBuilder() { $('#search-builder').hidden = true; $('#search-build').textContent = L('Build a search'); }
// A name if none is typed: the items and the first modifier
const ownName = c => [c.classes.slice(0, 2).map(x => BUILDER.options.classes.find(y => y.name === x)?.shown || x).join(', '), c.rows[0] ? modText(c.rows[0].mods[0].text).replace(/[+…%]/g, '').trim() : ''].filter(Boolean).join(': ') || L('Own search');

// Go on with a string: one of the list or one that has been pasted. game: the language it was made for
async function readSearch(string, s = null) {
  if (!string) return $('#sb-paste')?.focus();
  try {
    const choice = s?.choice || (await api('/api/search/read', { string, game: s?.game })).choice;
    if (BUILDER) BUILDER.name = s ? searchName(s) : '';
    await openBuilder(choice, s?.id || '');
    if (s && BUILDER) { BUILDER.name = searchName(s); drawResult(); }  // null: the modifiers could not be loaded, the box says why
  } catch (e) { showMessage(e.message); }
}
