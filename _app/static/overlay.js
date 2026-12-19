'use strict';
// Only in the overlay window (Electron): window buttons, hotkey and opacity. window.overlay comes from overlay/preload.js.
(async () => {
  if (!window.overlay || !document.documentElement.classList.contains('overlay')) return;
  const ov = window.overlay;
  $('#ov-buttons').hidden = false;
  let settings = await ov.settings();

  const show = () => {
    $('#ov-pin').classList.toggle('on', !!settings.angeheftet);
    $('#ov-pin').title = settings.angeheftet ? L('Angeheftet: bleibt offen, auch wenn du ins Spiel klickst') : L('Anheften: Overlay bleibt offen, auch wenn du ins Spiel klickst');
    $('#ov-hotkey').textContent = settings.taste.replace('Control', L('Strg')).replace('Shift', L('Umschalt')).replace(/\+/g, ' + ');
    $('#ov-opacity').value = settings.deckkraft;
    $('#ov-tracker').checked = settings.tracker !== false;
    document.documentElement.style.setProperty('--glass', settings.deckkraft);
    $('#ov-close').title = L`Schließen (Esc oder ${$('#ov-hotkey').textContent})`;
    $('#ov-status').innerHTML = settings.tasteFehler
      ? L`<span class="error">Die Taste ist von einem anderen Programm belegt. Bitte eine andere wählen.</span>`
      : settings.spielGesehen ? L('<span class="good">Spiel erkannt, Taste bereit.</span>')
        : L('<span class="quiet">Das Spiel war noch nicht im Vordergrund. Die Taste wird belegt, sobald es aktiv ist.</span>');
  };
  show();

  $('#ov-close').addEventListener('click', () => ov.hide());
  $('#ov-pin').addEventListener('click', async () => { settings = await ov.pin(!settings.angeheftet); show(); });
  $('#ov-settings').addEventListener('click', async () => {
    $('#ov-panel').hidden = !$('#ov-panel').hidden;
    $('#ov-settings').classList.toggle('on', !$('#ov-panel').hidden);
    if (!$('#ov-panel').hidden) { settings = await ov.settings(); show(); }
  });
  $('#ov-opacity').addEventListener('input', e => document.documentElement.style.setProperty('--glass', e.target.value));
  $('#ov-opacity').addEventListener('change', async e => { settings = await ov.setOpacity(+e.target.value); show(); });
  $('#ov-browser').addEventListener('click', () => ov.browser());
  $('#ov-tracker').addEventListener('change', async e => { settings = await ov.tracker(e.target.checked); show(); });
  api('/api/autostart').then(r => { $('#ov-autostart').checked = r.an; }).catch(() => {});
  $('#ov-autostart').addEventListener('change', async e => {
    try { $('#ov-autostart').checked = (await api('/api/autostart', { an: e.target.checked })).an; } catch (err) { alert(err.message); }
  });
  $('#ov-reset').addEventListener('click', () => ov.reset());

  // Record a new hotkey: the next key (with Ctrl/Alt/Shift) becomes the hotkey
  const KEY_NAMES = { ' ': 'Space', ArrowUp: 'Up', ArrowDown: 'Down', ArrowLeft: 'Left', ArrowRight: 'Right', '+': 'Plus' };
  $('#ov-hotkey').addEventListener('click', () => {
    const k = $('#ov-hotkey');
    k.classList.add('waiting'); k.textContent = L('Taste drücken …');
    $('#ov-hotkey-info').textContent = L('Esc bricht ab. Tipp: Eine Taste nehmen, die im Spiel frei ist (z. B. F2 bis F7).');
    const capture = async e => {
      e.preventDefault(); e.stopPropagation();
      if (['Control', 'Shift', 'Alt', 'Meta'].includes(e.key)) return;
      removeEventListener('keydown', capture, true);
      k.classList.remove('waiting');
      if (e.key === 'Escape') { show(); $('#ov-hotkey-info').textContent = L('Klicken, dann die neue Taste oder Kombination drücken.'); return; }
      let hotkey = KEY_NAMES[e.key] || (e.code.startsWith('Key') ? e.code.slice(3) : e.code.startsWith('Digit') ? e.code.slice(5) : e.key.length === 1 ? e.key.toUpperCase() : e.key);
      const parts = [e.ctrlKey && 'Control', e.altKey && 'Alt', e.shiftKey && 'Shift', hotkey].filter(Boolean);
      const r = await ov.setHotkey(parts.join('+'));
      if (r.ok) settings = r.einst;
      $('#ov-hotkey-info').textContent = r.ok ? L('Gespeichert.') : r.fehler;
      show();
    };
    addEventListener('keydown', capture, true);
  });

  // Esc or the hotkey itself closes the overlay while it has the focus
  const matches = e => {
    const parts = settings.taste.split('+'), k = parts.pop().toLowerCase();
    if (e.ctrlKey !== parts.includes('Control') || e.altKey !== parts.includes('Alt') || e.shiftKey !== parts.includes('Shift')) return false;
    const c = e.code.toLowerCase();
    return e.key.toLowerCase() === k || c === k || c === 'key' + k || c === 'digit' + k || (k === 'plus' && e.key === '+');
  };
  addEventListener('keydown', e => {
    if (e.defaultPrevented) return;
    if ((e.key === 'Escape' && !e.ctrlKey && !e.altKey) || matches(e)) { e.preventDefault(); $('#ov-panel').hidden = true; ov.hide(); }
  });

  // Get fresh data right away when opening, and draw the tree again
  ov.onShow(() => { poll(true); if (window.showTree && $('#tab-tree').classList.contains('active')) window.showTree(); });
})();
