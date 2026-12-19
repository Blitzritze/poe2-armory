'use strict';
// Campaign: where you are right now (game log), what is still to get here, the next passive point and search strings.

let KP = null, SUCH = [];

async function ladeKampagne() {
  try {
    [KP, SUCH] = await Promise.all([api('/api/kampagne'), api('/api/suchen').then(j => j.strings)]);
    renderKampagne();
  } catch (e) { $('#kamp-jetzt').innerHTML = `<div class="fehler">${esc(e.message)}</div>`; }
}
window.ladeKampagne = ladeKampagne;

function renderKampagne() {
  if (!KP || !S) return;
  const gebiet = KP.gebiet || S.spiel?.ort, akt = S.berechnet.akt;
  const quests = S.char.quests || [];
  const hier = quests.filter(q => gebiet && q.gebiet === gebiet && !q.erledigt);
  const imAkt = quests.filter(q => q.akt === akt && !q.erledigt && !hier.includes(q));
  const p = KP.naechster, h = KP.hinweis;
  const questZeile = q => `<div class="kamp-quest"><b>${esc(LS(q.name.split(' (')[0]))}</b> <span class="leise">${esc(q.gebiet || '')}</span><div class="klein">${esc(LS(q.belohnung || ''))}</div></div>`;
  $('#kamp-jetzt').innerHTML =
    L`<div class="kamp-ort"><div><div class="leise klein">Gebiet</div><div class="kamp-gross">${esc(gebiet || (KP.log ? L('noch unbekannt') : L('Spiel-Log nicht gefunden')))}</div></div>` +
    L`<div><div class="leise klein">Akt</div><div class="kamp-gross">${akt >= 7 ? L('Endgame') : akt}</div></div>` +
    L`<div><div class="leise klein">Level</div><div class="kamp-gross">${esc(S.char.level)}</div></div></div>` +
    (hier.length ? L`<h4>Hier noch zu holen</h4>${hier.map(questZeile).join('')}` : '') +
    L`<h4>${hier.length ? L('Sonst noch offen') : L('Noch offen')} in Akt ${akt} (${imAkt.length})</h4>` + (imAkt.map(questZeile).join('') || L('<div class="leise klein">Nichts weiter.</div>')) +
    L`<h4>Nächster Passivpunkt</h4>` + (p
      ? `<div class="kamp-punkt"><span class="baum-punkt ${esc(p.typ)}"></span><div><b>${esc(p.name)}</b><div class="leise klein">${esc(p.wert || '')}</div></div>` +
        L`<button class="knopf mini" id="kamp-punkt" data-knoten="${esc(p.id)}" title="Im Spiel verteilt? Dann hier in den Ist-Baum eintragen">✓ genommen</button></div>`
      : L('<div class="leise klein">Kein Vorschlag (Ziel-Baum leer oder erreicht).</div>')) +
    L`<h4>Tode</h4><div class="klein">${KP.tode?.anzahl ? L`${KP.tode.anzahl} insgesamt, zuletzt in <b>${esc(KP.tode.letzter.gebiet || '?')}</b> ` +
      L`(${zeitKurz(KP.tode.letzter.zeit)}, Level ${esc(KP.tode.letzter.level)}). Die KI sieht, wo du stirbst.` : L('Noch keine erfasst.')}</div>` +
    (h ? L`<div class="kamp-hinweis leise klein">Letzte Meldung (${esc(h.zeit.slice(11, 16))}): <b>${esc(LS(h.titel))}</b> · ${esc(LS(h.text))}</div>` : '');
  renderSuchen();
}

$('#kamp-jetzt').addEventListener('click', async e => {
  const b = e.target.closest('#kamp-punkt');
  if (!b) return;
  b.disabled = true;
  try { await api('/api/baum/punkt', { knoten: b.dataset.knoten }); } catch (err) { alert(err.message); }
  ladeKampagne();
});

// ---------- Search strings ----------
function renderSuchen() {
  $('#such-liste').innerHTML = SUCH.map(s => `<div class="such-eintrag"><div class="such-kopf"><b>${esc(LS(s.name))}</b>` +
    `<span class="such-quelle">${esc(LS(s.quelle))}</span></div>` +
    `<code class="such-string" title="${esc(s.string)}">${esc(s.string)}</code>` +
    (s.erklaerung ? `<div class="leise klein">${esc(LS(s.erklaerung))}</div>` : '') +
    L`<div class="knopfgruppe"><button class="knopf gold mini" data-such="kopieren" data-id="${s.id}">Kopieren</button>` +
    L`<button class="knopf mini" data-such="loeschen" data-id="${s.id}">Löschen</button>` +
    L`<span class="leise klein">${s.string.length} Zeichen</span></div></div>`).join('') || L('<div class="leise klein">Noch keine Such-Strings.</div>');
}
async function kopieren(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* fallback below */ }
  const t = Object.assign(document.createElement('textarea'), { value: text });
  document.body.append(t); t.select();
  const ok = document.execCommand('copy'); t.remove();
  return ok;
}
$('#such-liste').addEventListener('click', async e => {
  const b = e.target.closest('[data-such]');
  const s = b && SUCH.find(x => x.id === b.dataset.id);
  if (!s) return;
  if (b.dataset.such === 'kopieren') {
    const ok = await kopieren(s.string);
    b.textContent = ok ? L('Kopiert ✓') : L('Fehler');
    setTimeout(() => { b.textContent = L('Kopieren'); }, 1800);
    return;
  }
  if (b.dataset.such === 'loeschen' && confirm(L`„${s.name}“ löschen?`)) {
    SUCH = (await api('/api/suchen', { aktion: 'loeschen', id: s.id })).strings; renderSuchen();
  }
});
$('#such-ki').addEventListener('click', async e => {
  const wunsch = $('#such-wunsch').value.trim();
  if (!wunsch) return $('#such-wunsch').focus();
  e.target.disabled = true;
  $('#such-meldung').innerHTML = L('<span class="denkt">Die KI baut den Suchtext</span>');
  try {
    const r = await api('/api/ai/suche', { wunsch });
    SUCH = r.strings; $('#such-wunsch').value = '';
    $('#such-meldung').innerHTML = L`<span class="gut">Neu: ${esc(r.neu.name)}</span> <span class="leise">(${r.laenge} Zeichen). Im Spiel testen: Leuchten die richtigen Items auf?</span>`;
    renderSuchen();
  } catch (err) { $('#such-meldung').innerHTML = `<span class="fehler">${esc(err.message)}</span>`; }
  e.target.disabled = false;
});
$('#such-wunsch').addEventListener('keydown', e => { if (e.key === 'Enter') $('#such-ki').click(); });
$('#such-plus').addEventListener('click', async () => {
  const string = $('#such-string').value.trim();
  if (!string) return;
  SUCH = (await api('/api/suchen', { aktion: 'neu', name: $('#such-name').value.trim(), string })).strings;
  $('#such-name').value = ''; $('#such-string').value = ''; renderSuchen();
});

if ($('#tab-kampagne').classList.contains('aktiv')) ladeKampagne();
