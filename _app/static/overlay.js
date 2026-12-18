'use strict';
// Nur im Overlay-Fenster (Electron): Fensterknöpfe, Taste und Deckkraft. window.overlay kommt aus overlay/preload.js.
(async () => {
  if (!window.overlay || !document.documentElement.classList.contains('overlay')) return;
  const ov = window.overlay;
  $('#ov-knoepfe').hidden = false;
  let einst = await ov.einstellungen();

  const zeige = () => {
    $('#ov-pin').classList.toggle('an', !!einst.angeheftet);
    $('#ov-pin').title = einst.angeheftet ? L('Angeheftet: bleibt offen, auch wenn du ins Spiel klickst') : L('Anheften: Overlay bleibt offen, auch wenn du ins Spiel klickst');
    $('#ov-taste').textContent = einst.taste.replace('Control', L('Strg')).replace('Shift', L('Umschalt')).replace(/\+/g, ' + ');
    $('#ov-deck').value = einst.deckkraft;
    $('#ov-tracker').checked = einst.tracker !== false;
    document.documentElement.style.setProperty('--glas', einst.deckkraft);
    $('#ov-zu').title = L`Schließen (Esc oder ${$('#ov-taste').textContent})`;
    $('#ov-status').innerHTML = einst.tasteFehler
      ? L`<span class="fehler">Die Taste ist von einem anderen Programm belegt. Bitte eine andere wählen.</span>`
      : einst.spielGesehen ? L('<span class="gut">Spiel erkannt, Taste bereit.</span>')
        : L('<span class="leise">Das Spiel war noch nicht im Vordergrund. Die Taste wird belegt, sobald es aktiv ist.</span>');
  };
  zeige();

  $('#ov-zu').addEventListener('click', () => ov.verstecken());
  $('#ov-pin').addEventListener('click', async () => { einst = await ov.anheften(!einst.angeheftet); zeige(); });
  $('#ov-einst').addEventListener('click', async () => {
    $('#ov-panel').hidden = !$('#ov-panel').hidden;
    $('#ov-einst').classList.toggle('an', !$('#ov-panel').hidden);
    if (!$('#ov-panel').hidden) { einst = await ov.einstellungen(); zeige(); }
  });
  $('#ov-deck').addEventListener('input', e => document.documentElement.style.setProperty('--glas', e.target.value));
  $('#ov-deck').addEventListener('change', async e => { einst = await ov.setzeDeckkraft(+e.target.value); zeige(); });
  $('#ov-browser').addEventListener('click', () => ov.browser());
  $('#ov-tracker').addEventListener('change', async e => { einst = await ov.tracker(e.target.checked); zeige(); });
  api('/api/autostart').then(r => { $('#ov-autostart').checked = r.an; }).catch(() => {});
  $('#ov-autostart').addEventListener('change', async e => {
    try { $('#ov-autostart').checked = (await api('/api/autostart', { an: e.target.checked })).an; } catch (err) { alert(err.message); }
  });
  $('#ov-reset').addEventListener('click', () => ov.zuruecksetzen());

  // Neue Taste aufnehmen: nächster Tastendruck (mit Strg/Alt/Umschalt) wird zur Taste
  const NAMEN = { ' ': 'Space', ArrowUp: 'Up', ArrowDown: 'Down', ArrowLeft: 'Left', ArrowRight: 'Right', '+': 'Plus' };
  $('#ov-taste').addEventListener('click', () => {
    const k = $('#ov-taste');
    k.classList.add('wartet'); k.textContent = L('Taste drücken …');
    $('#ov-taste-info').textContent = L('Esc bricht ab. Tipp: Eine Taste nehmen, die im Spiel frei ist (z. B. F2 bis F7).');
    const fang = async e => {
      e.preventDefault(); e.stopPropagation();
      if (['Control', 'Shift', 'Alt', 'Meta'].includes(e.key)) return;
      removeEventListener('keydown', fang, true);
      k.classList.remove('wartet');
      if (e.key === 'Escape') { zeige(); $('#ov-taste-info').textContent = L('Klicken, dann die neue Taste oder Kombination drücken.'); return; }
      let taste = NAMEN[e.key] || (e.code.startsWith('Key') ? e.code.slice(3) : e.code.startsWith('Digit') ? e.code.slice(5) : e.key.length === 1 ? e.key.toUpperCase() : e.key);
      const teile = [e.ctrlKey && 'Control', e.altKey && 'Alt', e.shiftKey && 'Shift', taste].filter(Boolean);
      const r = await ov.setzeTaste(teile.join('+'));
      if (r.ok) einst = r.einst;
      $('#ov-taste-info').textContent = r.ok ? L('Gespeichert.') : r.fehler;
      zeige();
    };
    addEventListener('keydown', fang, true);
  });

  // Esc oder die eigene Taste schließt das Overlay, solange es den Fokus hat
  const passt = e => {
    const teile = einst.taste.split('+'), k = teile.pop().toLowerCase();
    if (e.ctrlKey !== teile.includes('Control') || e.altKey !== teile.includes('Alt') || e.shiftKey !== teile.includes('Shift')) return false;
    const c = e.code.toLowerCase();
    return e.key.toLowerCase() === k || c === k || c === 'key' + k || c === 'digit' + k || (k === 'plus' && e.key === '+');
  };
  addEventListener('keydown', e => {
    if (e.defaultPrevented) return;
    if ((e.key === 'Escape' && !e.ctrlKey && !e.altKey) || passt(e)) { e.preventDefault(); $('#ov-panel').hidden = true; ov.verstecken(); }
  });

  // Beim Öffnen sofort frische Daten holen und den Baum neu zeichnen
  ov.beiAnzeige(() => { poll(true); if (window.baumZeigen && $('#tab-baum').classList.contains('aktiv')) window.baumZeigen(); });
})();
