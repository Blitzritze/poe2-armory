'use strict';
// Endgame: bereit für die Maps? (automatische Prüfungen + Checkliste der KI), Map-Tracker aus dem Spiel-Log, Waystone-Regeln.

let EG = null;
const mmss = s => `${Math.floor((s || 0) / 60)}:${String((s || 0) % 60).padStart(2, '0')}`;

async function ladeEndgame() {
  try { EG = await api('/api/endgame'); renderEndgame(); }
  catch (e) { $('#eg-pruef').innerHTML = `<div class="fehler">${esc(e.message)}</div>`; }
}
window.ladeEndgame = ladeEndgame;

function renderEndgame() {
  if (!EG) return;
  $('#eg-pruef').innerHTML = EG.pruefungen.map(p => {
    const kl = p.ok === true ? 'ok' : p.ok === false ? 'offen' : 'info';
    return `<div class="eg-pruef ${kl}"><span class="eg-mark">${p.ok === true ? '✓' : p.ok === false ? '✗' : 'ℹ'}</span>` +
      `<div>${esc(LS(p.text))}${p.tipp ? `<div class="leise klein">${esc(LS(p.tipp))}</div>` : ''}</div></div>`;
  }).join('');

  $('#eg-liste-stand').textContent = EG.checkliste_stand ? L`Stand ${zeitKurz(EG.checkliste_stand)}` : '';
  $('#eg-liste').innerHTML = EG.checkliste.length ? EG.checkliste.map(x =>
    `<div class="eg-punkt"><label><input type="checkbox" data-eg="abhaken" data-id="${x.id}" ${x.erledigt ? 'checked' : ''}>` +
    `<span class="${x.erledigt ? 'erledigt' : ''}"><b class="${x.wichtig ? 'eg-wichtig' : ''}">${esc(x.text)}</b>` +
    `${x.warum ? `<span class="leise klein eg-warum">${esc(x.warum)}</span>` : ''}</span></label>` +
    `<span class="knopfgruppe">${x.als_ziel ? L('<span class="leise klein">Ziel ✓</span>') : L`<button class="knopf mini" data-eg="ziel" data-id="${x.id}" title="In deine Ziele übernehmen (Berater, geht an die KI)">→ Ziel</button>`}` +
    L`<button class="knopf mini" data-eg="loeschen" data-id="${x.id}" title="Punkt entfernen">×</button></span></div>`).join('')
    : L('<div class="leise klein">Noch keine Checkliste. Die KI erstellt sie aus deinem ganzen Stand (Ausrüstung, Baum, Gems, Guide).</div>');

  const m = EG.maps, a = m.aktuell, st = m.statistik;
  $('#eg-map-jetzt').innerHTML = a
    ? `<div class="eg-map-aktiv"><div><div class="leise klein">${a.drin ? L('In der Map') : L('Pausiert (nicht in der Map)')}</div>` +
      L`<div class="kamp-gross">${esc(a.name)}</div><div class="leise klein">Gebietsstufe ${a.stufe}</div></div>` +
      L`<div><div class="leise klein">Zeit</div><div class="kamp-gross" id="eg-uhr">${mmss(a.sekunden_jetzt)}</div></div>` +
      L`<div><div class="leise klein">Tode</div><div class="kamp-gross">${a.tode}</div></div>` +
      L`<div><div class="leise klein">Items</div><div class="kamp-gross">${a.items.length}</div></div></div>`
    : L('<div class="leise klein">Gerade keine Map. Sobald du eine betrittst, startet die Uhr.</div>');
  $('#eg-map-stat').innerHTML = L`Heute <b>${st.heute}</b> Maps · Schnitt <b>${mmss(st.schnitt_s)}</b> · Tode <b>${st.tode}</b> · Items <b>${st.items}</b> · insgesamt ${st.gesamt}`;
  $('#eg-map-liste').innerHTML = m.laeufe.length
    ? L`<table class="eg-tabelle"><tr><th>Start</th><th>Map</th><th>Stufe</th><th>Zeit</th><th>Tode</th><th>Items</th></tr>` +
      m.laeufe.map(l => `<tr><td>${zeitKurz(l.start)}</td><td>${esc(l.name)}</td>` +
        `<td>${l.stufe}</td><td>${mmss(l.sekunden)}</td><td>${l.tode}</td><td title="${esc(l.items.join(', '))}">${l.items.length}</td></tr>`).join('') + '</table>'
    : '';
  $('#eg-regeln').innerHTML = EG.regeln.map(r => `<span class="ws-regel ${r.stufe}">${esc(LS(r.grund))}</span>`).join('');
}

$('#tab-endgame').addEventListener('click', async e => {
  const b = e.target.closest('[data-eg]');
  if (!b || b.tagName === 'INPUT') return;
  if (b.dataset.eg === 'loeschen' && !confirm(L('Punkt aus der Checkliste entfernen?'))) return;
  try { EG = await api('/api/endgame', { aktion: b.dataset.eg, id: b.dataset.id }); renderEndgame(); if (b.dataset.eg === 'ziel') poll(true); }
  catch (err) { alert(err.message); }
});
$('#eg-liste').addEventListener('change', async e => {
  const cb = e.target.closest('[data-eg="abhaken"]');
  if (!cb) return;
  try { EG = await api('/api/endgame', { aktion: 'abhaken', id: cb.dataset.id, erledigt: cb.checked }); renderEndgame(); } catch (err) { alert(err.message); }
});
$('#eg-ki').addEventListener('click', async e => {
  e.target.disabled = true;
  $('#eg-meldung').innerHTML = L('<span class="denkt">Die KI erstellt die Checkliste, meist 20–60 Sekunden</span>');
  try { EG = await api('/api/ai/endgame', {}); $('#eg-meldung').innerHTML = ''; renderEndgame(); }
  catch (err) { $('#eg-meldung').innerHTML = `<span class="fehler">${esc(err.message)}</span>`; }
  e.target.disabled = false;
});
$('#eg-such').addEventListener('click', async e => {
  e.target.disabled = true;
  $('#eg-such-meldung').innerHTML = L('<span class="denkt">Die KI baut den Such-String</span>');
  try {
    const r = await api('/api/ai/suche', { wunsch: 'Waystones markieren ohne: less Recovery Rate, reduced Maximum Resistances, Elemental Weakness/Cursed, reduced Extra Damage from Critical Hits, Ailment Threshold, Physical Damage Reduction/Armoured, reflect' });
    $('#eg-such-meldung').innerHTML = L`<span class="gut">Gespeichert: ${esc(r.neu.name)}</span> <span class="leise">(Kampagne → Such-Strings, ${r.laenge} Zeichen). Im Lager testen.</span>`;
  } catch (err) { $('#eg-such-meldung').innerHTML = `<span class="fehler">${esc(err.message)}</span>`; }
  e.target.disabled = false;
});

// Uhr der laufenden Map weiterzählen, Daten alle 10 Sekunden auffrischen (nur wenn der Reiter offen ist)
setInterval(() => {
  const a = EG?.maps?.aktuell;
  if (a?.drin && $('#tab-endgame').classList.contains('aktiv')) { a.sekunden_jetzt++; const u = $('#eg-uhr'); if (u) u.textContent = mmss(a.sekunden_jetzt); }
}, 1000);
setInterval(() => { if ($('#tab-endgame').classList.contains('aktiv') && !document.hidden) ladeEndgame(); }, 10000);
if ($('#tab-endgame').classList.contains('aktiv')) ladeEndgame();
