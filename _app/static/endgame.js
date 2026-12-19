'use strict';
// Endgame: ready for maps? (automatic checks + checklist of the AI), map tracker from the game log, waystone rules.

let ENDGAME = null;
const mmss = s => `${Math.floor((s || 0) / 60)}:${String((s || 0) % 60).padStart(2, '0')}`;

async function loadEndgame() {
  try { ENDGAME = await api('/api/endgame'); renderEndgame(); }
  catch (e) { $('#eg-checks').innerHTML = `<div class="error">${esc(e.message)}</div>`; }
}
window.loadEndgame = loadEndgame;

function renderEndgame() {
  if (!ENDGAME) return;
  $('#eg-checks').innerHTML = ENDGAME.checks.map(p => {
    const cls = p.ok === true ? 'ok' : p.ok === false ? 'open' : 'info';
    return `<div class="eg-check ${cls}"><span class="eg-mark">${p.ok === true ? '✓' : p.ok === false ? '✗' : 'ℹ'}</span>` +
      `<div>${esc(LS(p.text))}${p.tip ? `<div class="quiet small">${esc(LS(p.tip))}</div>` : ''}</div></div>`;
  }).join('');

  $('#eg-list-status').textContent = ENDGAME.checklist_status ? L`Stand ${shortTime(ENDGAME.checklist_status)}` : '';
  $('#eg-list').innerHTML = ENDGAME.checklist.length ? ENDGAME.checklist.map(x =>
    `<div class="eg-item"><label><input type="checkbox" data-eg="tick" data-id="${x.id}" ${x.done ? 'checked' : ''}>` +
    `<span class="${x.done ? 'done' : ''}"><b class="${x.important ? 'eg-important' : ''}">${esc(x.text)}</b>` +
    `${x.why ? `<span class="quiet small eg-why">${esc(x.why)}</span>` : ''}</span></label>` +
    `<span class="button-group">${x.as_goal ? L('<span class="quiet small">Ziel ✓</span>') : L`<button class="button mini" data-eg="goal" data-id="${x.id}" title="In deine Ziele übernehmen (Berater, geht an die KI)">→ Ziel</button>`}` +
    L`<button class="button mini" data-eg="delete" data-id="${x.id}" title="Punkt entfernen">×</button></span></div>`).join('')
    : L('<div class="quiet small">Noch keine Checkliste. Die KI erstellt sie aus deinem ganzen Stand (Ausrüstung, Baum, Gems, Guide).</div>');

  const m = ENDGAME.maps, a = m.current, st = m.statistics;
  $('#eg-map-now').innerHTML = a
    ? `<div class="eg-map-active"><div><div class="quiet small">${a.inside ? L('In der Map') : L('Pausiert (nicht in der Map)')}</div>` +
      L`<div class="camp-large">${esc(a.name)}</div><div class="quiet small">Gebietsstufe ${a.level}</div></div>` +
      L`<div><div class="quiet small">Zeit</div><div class="camp-large" id="eg-timer">${mmss(a.seconds_now)}</div></div>` +
      L`<div><div class="quiet small">Tode</div><div class="camp-large">${a.deaths}</div></div>` +
      L`<div><div class="quiet small">Items</div><div class="camp-large">${a.items.length}</div></div></div>`
    : L('<div class="quiet small">Gerade keine Map. Sobald du eine betrittst, startet die Uhr.</div>');
  $('#eg-map-stat').innerHTML = L`Heute <b>${st.today}</b> Maps · Schnitt <b>${mmss(st.average_s)}</b> · Tode <b>${st.deaths}</b> · Items <b>${st.items}</b> · insgesamt ${st.total}`;
  $('#eg-map-list').innerHTML = m.runs.length
    ? L`<table class="eg-table"><tr><th>Start</th><th>Map</th><th>Stufe</th><th>Zeit</th><th>Tode</th><th>Items</th></tr>` +
      m.runs.map(l => `<tr><td>${shortTime(l.start)}</td><td>${esc(l.name)}</td>` +
        `<td>${l.level}</td><td>${mmss(l.seconds)}</td><td>${l.deaths}</td><td title="${esc(l.items.join(', '))}">${l.items.length}</td></tr>`).join('') + '</table>'
    : '';
  $('#eg-rules').innerHTML = ENDGAME.rules.map(r => `<span class="ws-rule ${r.level}">${esc(LS(r.reason))}</span>`).join('');
}

$('#tab-endgame').addEventListener('click', async e => {
  const b = e.target.closest('[data-eg]');
  if (!b || b.tagName === 'INPUT') return;
  if (b.dataset.eg === 'delete' && !confirm(L('Punkt aus der Checkliste entfernen?'))) return;
  try { ENDGAME = await api('/api/endgame', { action: b.dataset.eg, id: b.dataset.id }); renderEndgame(); if (b.dataset.eg === 'goal') poll(true); }
  catch (err) { alert(err.message); }
});
$('#eg-list').addEventListener('change', async e => {
  const cb = e.target.closest('[data-eg="tick"]');
  if (!cb) return;
  try { ENDGAME = await api('/api/endgame', { action: 'tick', id: cb.dataset.id, done: cb.checked }); renderEndgame(); } catch (err) { alert(err.message); }
});
$('#eg-ai').addEventListener('click', async e => {
  e.target.disabled = true;
  $('#eg-message').innerHTML = L('<span class="thinking">Die KI erstellt die Checkliste, meist 20–60 Sekunden</span>');
  try { ENDGAME = await api('/api/ai/endgame', {}); $('#eg-message').innerHTML = ''; renderEndgame(); }
  catch (err) { $('#eg-message').innerHTML = `<span class="error">${esc(err.message)}</span>`; }
  e.target.disabled = false;
});
$('#eg-search').addEventListener('click', async e => {
  e.target.disabled = true;
  $('#eg-search-message').innerHTML = L('<span class="thinking">Die KI baut den Such-String</span>');
  try {
    const r = await api('/api/ai/search', { extras: 'Waystones markieren ohne: less Recovery Rate, reduced Maximum Resistances, Elemental Weakness/Cursed, reduced Extra Damage from Critical Hits, Ailment Threshold, Physical Damage Reduction/Armoured, reflect' });
    $('#eg-search-message').innerHTML = L`<span class="good">Gespeichert: ${esc(r.new.name)}</span> <span class="quiet">(Kampagne → Such-Strings, ${r.length} Zeichen). Im Lager testen.</span>`;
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
