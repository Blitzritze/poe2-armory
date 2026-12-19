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
  $('#eg-checks').innerHTML = ENDGAME.pruefungen.map(p => {
    const cls = p.ok === true ? 'ok' : p.ok === false ? 'open' : 'info';
    return `<div class="eg-check ${cls}"><span class="eg-mark">${p.ok === true ? '✓' : p.ok === false ? '✗' : 'ℹ'}</span>` +
      `<div>${esc(LS(p.text))}${p.tipp ? `<div class="quiet small">${esc(LS(p.tipp))}</div>` : ''}</div></div>`;
  }).join('');

  $('#eg-list-status').textContent = ENDGAME.checkliste_stand ? L`Stand ${shortTime(ENDGAME.checkliste_stand)}` : '';
  $('#eg-list').innerHTML = ENDGAME.checkliste.length ? ENDGAME.checkliste.map(x =>
    `<div class="eg-item"><label><input type="checkbox" data-eg="abhaken" data-id="${x.id}" ${x.erledigt ? 'checked' : ''}>` +
    `<span class="${x.erledigt ? 'done' : ''}"><b class="${x.wichtig ? 'eg-important' : ''}">${esc(x.text)}</b>` +
    `${x.warum ? `<span class="quiet small eg-why">${esc(x.warum)}</span>` : ''}</span></label>` +
    `<span class="button-group">${x.als_ziel ? L('<span class="quiet small">Ziel ✓</span>') : L`<button class="button mini" data-eg="ziel" data-id="${x.id}" title="In deine Ziele übernehmen (Berater, geht an die KI)">→ Ziel</button>`}` +
    L`<button class="button mini" data-eg="loeschen" data-id="${x.id}" title="Punkt entfernen">×</button></span></div>`).join('')
    : L('<div class="quiet small">Noch keine Checkliste. Die KI erstellt sie aus deinem ganzen Stand (Ausrüstung, Baum, Gems, Guide).</div>');

  const m = ENDGAME.maps, a = m.aktuell, st = m.statistik;
  $('#eg-map-now').innerHTML = a
    ? `<div class="eg-map-active"><div><div class="quiet small">${a.drin ? L('In der Map') : L('Pausiert (nicht in der Map)')}</div>` +
      L`<div class="camp-large">${esc(a.name)}</div><div class="quiet small">Gebietsstufe ${a.stufe}</div></div>` +
      L`<div><div class="quiet small">Zeit</div><div class="camp-large" id="eg-timer">${mmss(a.sekunden_jetzt)}</div></div>` +
      L`<div><div class="quiet small">Tode</div><div class="camp-large">${a.tode}</div></div>` +
      L`<div><div class="quiet small">Items</div><div class="camp-large">${a.items.length}</div></div></div>`
    : L('<div class="quiet small">Gerade keine Map. Sobald du eine betrittst, startet die Uhr.</div>');
  $('#eg-map-stat').innerHTML = L`Heute <b>${st.heute}</b> Maps · Schnitt <b>${mmss(st.schnitt_s)}</b> · Tode <b>${st.tode}</b> · Items <b>${st.items}</b> · insgesamt ${st.gesamt}`;
  $('#eg-map-list').innerHTML = m.laeufe.length
    ? L`<table class="eg-table"><tr><th>Start</th><th>Map</th><th>Stufe</th><th>Zeit</th><th>Tode</th><th>Items</th></tr>` +
      m.laeufe.map(l => `<tr><td>${shortTime(l.start)}</td><td>${esc(l.name)}</td>` +
        `<td>${l.stufe}</td><td>${mmss(l.sekunden)}</td><td>${l.tode}</td><td title="${esc(l.items.join(', '))}">${l.items.length}</td></tr>`).join('') + '</table>'
    : '';
  $('#eg-rules').innerHTML = ENDGAME.regeln.map(r => `<span class="ws-rule ${r.stufe}">${esc(LS(r.grund))}</span>`).join('');
}

$('#tab-endgame').addEventListener('click', async e => {
  const b = e.target.closest('[data-eg]');
  if (!b || b.tagName === 'INPUT') return;
  if (b.dataset.eg === 'loeschen' && !confirm(L('Punkt aus der Checkliste entfernen?'))) return;
  try { ENDGAME = await api('/api/endgame', { aktion: b.dataset.eg, id: b.dataset.id }); renderEndgame(); if (b.dataset.eg === 'ziel') poll(true); }
  catch (err) { alert(err.message); }
});
$('#eg-list').addEventListener('change', async e => {
  const cb = e.target.closest('[data-eg="abhaken"]');
  if (!cb) return;
  try { ENDGAME = await api('/api/endgame', { aktion: 'abhaken', id: cb.dataset.id, erledigt: cb.checked }); renderEndgame(); } catch (err) { alert(err.message); }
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
    const r = await api('/api/ai/suche', { wunsch: 'Waystones markieren ohne: less Recovery Rate, reduced Maximum Resistances, Elemental Weakness/Cursed, reduced Extra Damage from Critical Hits, Ailment Threshold, Physical Damage Reduction/Armoured, reflect' });
    $('#eg-search-message').innerHTML = L`<span class="good">Gespeichert: ${esc(r.neu.name)}</span> <span class="quiet">(Kampagne → Such-Strings, ${r.laenge} Zeichen). Im Lager testen.</span>`;
  } catch (err) { $('#eg-search-message').innerHTML = `<span class="error">${esc(err.message)}</span>`; }
  e.target.disabled = false;
});

// Keep the timer of the running map going, refresh the data every 10 seconds (only while the tab is open)
setInterval(() => {
  const a = ENDGAME?.maps?.aktuell;
  if (a?.drin && $('#tab-endgame').classList.contains('active')) { a.sekunden_jetzt++; const u = $('#eg-timer'); if (u) u.textContent = mmss(a.sekunden_jetzt); }
}, 1000);
setInterval(() => { if ($('#tab-endgame').classList.contains('active') && !document.hidden) loadEndgame(); }, 10000);
if ($('#tab-endgame').classList.contains('active')) loadEndgame();
