'use strict';
// Endgame: ready for maps? (automatic checks + checklist of the AI), map tracker from the game log, waystone rules.

let ENDGAME = null;
const mmss = s => `${Math.floor((s || 0) / 60)}:${String((s || 0) % 60).padStart(2, '0')}`;

// saved: the answer to a click
async function loadEndgame(saved) {
  const n = loadEndgame.asked = (loadEndgame.asked || 0) + 1;
  try {
    const d = saved || await api('/api/endgame');
    if (n < loadEndgame.drawn) return;  // it was on its way while something was saved: your tick would be gone again
    loadEndgame.drawn = n; ENDGAME = d;
    renderEndgame();
  } catch (e) { $('#eg-checks').innerHTML = `<div class="error">${esc(e.message)}</div>`; }
}
window.loadEndgame = loadEndgame;

function renderEndgame() {
  if (!ENDGAME) return;
  // The answer first, then what is still open. What is fine takes one line
  const row = p => `<div class="eg-check ${p.ok === true ? 'ok' : p.ok === false ? 'open' : 'info'}"><span class="eg-mark">${p.ok === true ? '✓' : p.ok === false ? '✗' : 'ℹ'}</span><div>${esc(LS(p.text))}${p.tip ? `<div class="quiet small">${esc(LS(p.tip))}</div>` : ''}</div></div>`;
  const checks = ENDGAME.checks.filter(p => p.ok != null), fine = checks.filter(p => p.ok);
  $('#eg-checks').innerHTML = `<div class="eg-answer${fine.length === checks.length ? ' good' : ''}">${fine.length === checks.length ? L('✓ You are ready for maps') : L`${fine.length} of ${checks.length} checks passed`}</div>` +
    ENDGAME.checks.filter(p => p.ok !== true).map(row).join('') + (fine.length ? `<details class="more" ${stayOpen('eg-fine')}><summary>${L`Already fine (${fine.length})`}</summary>${fine.map(row).join('')}</details>` : '');

  $('#eg-list-status').textContent = ENDGAME.checklist_status ? L`As of ${shortTime(ENDGAME.checklist_status)}` : '';
  $('#eg-list-window').toggleAttribute('data-ai', !ENDGAME.checklist.length);
  $('#eg-list').innerHTML = ENDGAME.checklist.length ? ENDGAME.checklist.map(x =>
    `<div class="eg-item"><label><input type="checkbox" data-eg="tick" data-id="${x.id}" ${x.done ? 'checked' : ''}>` +
    `<span class="${x.done ? 'done' : ''}"><b class="${x.important ? 'eg-important' : ''}">${inline(esc(aiText(x.text)))}</b>` +
    `${x.why ? `<span class="quiet small eg-why">${inline(esc(aiText(x.why)))}</span>` : ''}</span></label>` +
    `<span class="button-group">${x.as_goal ? L('<span class="quiet small">Goal ✓</span>') : L`<button class="button mini" data-eg="goal" data-id="${x.id}" title="Add to your goals">→ Goal</button>`}` +
    L`<button class="button mini" data-eg="delete" data-id="${x.id}" title="Remove entry" aria-label="Remove entry">×</button></span></div>`).join('')
    : L('<div class="quiet small">No checklist yet. The AI creates it from everything the app knows (gear, tree, gems, guide).</div>');

  const m = ENDGAME.maps, a = m.current, st = m.statistics;
  $('#eg-map-now').innerHTML = a
    ? `<div class="eg-map-active"><div><div class="quiet small">${a.inside ? L('In the map') : L('Paused (not in the map)')}</div>` +
      L`<div class="camp-large">${esc(G(a.name))}</div><div class="quiet small">Area level ${a.level}</div></div>` +
      L`<div><div class="quiet small">Time</div><div class="camp-large" id="eg-timer">${mmss(a.seconds_now)}</div></div>` +
      L`<div><div class="quiet small">Deaths</div><div class="camp-large">${a.deaths}</div></div>` +
      L`<div><div class="quiet small">Items</div><div class="camp-large">${a.items.length}</div></div></div>`
    : L('<div class="quiet small">No map right now. The timer starts as soon as you enter one.</div>');
  $('#eg-map-stat').innerHTML = L`Today <b>${st.today}</b> maps · average <b>${mmss(st.average_s)}</b> · deaths <b>${st.deaths}</b> · items <b>${st.items}</b> · ${st.total} in total`;
  $('#eg-map-list').innerHTML = m.runs.length
    ? L`<table class="eg-table"><tr><th>Start</th><th>Map</th><th>${L('Level', 'area')}</th><th>Time</th><th>Deaths</th><th>Items</th></tr>` +
      m.runs.map(l => `<tr><td>${shortTime(l.start)}</td><td>${esc(G(l.name))}</td>` +
        `<td>${l.level}</td><td>${mmss(l.seconds)}</td><td>${l.deaths}</td><td title="${esc(l.items.map(G).join(', '))}">${l.items.length}</td></tr>`).join('') + '</table>'
    : '';
  $('#eg-rules').innerHTML = ENDGAME.rules.map(r => `<span class="ws-rule ${r.level}">${esc(LS(r.reason))}</span>`).join('');
}

$('#tab-endgame').addEventListener('click', async e => {
  const b = e.target.closest('[data-eg]');
  if (!b || b.tagName === 'INPUT') return;
  if (b.dataset.eg === 'delete' && !await askYesNo(L('Remove this entry from the checklist?'), L('Remove'))) return;
  try { await loadEndgame(await api('/api/endgame', { action: b.dataset.eg, id: b.dataset.id })); if (b.dataset.eg === 'goal') poll(true); }
  catch (err) { showMessage(err.message); }
});
$('#eg-list').addEventListener('change', async e => {
  const cb = e.target.closest('[data-eg="tick"]');
  if (!cb) return;
  try { await loadEndgame(await api('/api/endgame', { action: 'tick', id: cb.dataset.id, done: cb.checked })); }
  catch (err) { showMessage(err.message); renderEndgame(); }  // without the tick that could not be saved
});
$('#eg-ai').addEventListener('click', async e => {
  if (!await aiReady()) return;
  e.target.disabled = true;
  $('#eg-message').innerHTML = L('<span class="thinking">The AI is creating the checklist, usually 20–60 seconds</span>');
  try { const d = await api('/api/ai/endgame', {}); $('#eg-message').innerHTML = ''; await loadEndgame(d); }
  catch (err) { $('#eg-message').innerHTML = `<span class="error">${esc(err.message)}</span>`; }
  e.target.disabled = false;
});
$('#eg-search').addEventListener('click', async e => {
  if (!await aiReady()) return;
  e.target.disabled = true;
  $('#eg-search-message').innerHTML = L('<span class="thinking">The AI is building the search string</span>', 'endgame');
  try {
    const r = await api('/api/ai/search', { extras: 'Highlight waystones without: less Recovery Rate, reduced Maximum Resistances, Elemental Weakness/Cursed, reduced Extra Damage from Critical Hits, Ailment Threshold, Physical Damage Reduction/Armoured, reflect' });
    $('#eg-search-message').innerHTML = L`<span class="good">Saved: ${esc(r.new.name)}</span> <span class="quiet">(Campaign → Search strings, ${r.length} characters). Test it in your stash.</span>`;
  } catch (err) { $('#eg-search-message').innerHTML = `<span class="error">${esc(err.message)}</span>`; }
  e.target.disabled = false;
});

// Keep the timer of the running map going, refresh the data every 10 seconds (only while the tab is open)
setInterval(() => {
  const a = ENDGAME?.maps?.current;
  if (a?.inside && $('#tab-endgame').classList.contains('active')) { a.seconds_now++; const u = $('#eg-timer'); if (u) u.textContent = mmss(a.seconds_now); }
}, 1000);
setInterval(() => { if ($('#tab-endgame').classList.contains('active') && !document.hidden) loadEndgame(); }, 10000);
if ($('#tab-endgame').classList.contains('active')) loadEndgame();
