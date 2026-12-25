'use strict';
// Only in the overlay window (Electron): window buttons, hotkey and opacity. window.overlay comes from overlay/preload.js.
(async () => {
  if (!window.overlay || !document.documentElement.classList.contains('overlay')) return;
  const ov = window.overlay;
  $('#ov-buttons').hidden = false;
  $('#ov-panel').hidden = false;
  $('#ov-elsewhere').hidden = true;
  let settings = await ov.settings();

  $('#ov-card-seconds').innerHTML = [4, 6, 8, 12, 20].map(n => `<option value="${n}">${n} s</option>`).join('');
  const show = () => {
    $('#ov-pin').classList.toggle('on', !!settings.pinned);
    $('#ov-pin').title = settings.pinned ? L('Pinned: stays open even when you click into the game') : L('Pin: overlay stays open even when you click into the game');
    $('#ov-hotkey').textContent = settings.hotkey.replace('Control', L('Ctrl')).replace('Shift', L('Shift')).replace(/\+/g, ' + ');
    $('#ov-opacity').value = settings.opacity;
    $('#ov-tracker').checked = settings.tracker !== false;
    $('#ov-answers').checked = settings.answers !== false;
    $('#ov-card').checked = settings.card !== false;
    $('#ov-card-more').hidden = settings.card === false;
    $('#ov-room').checked = !!settings.room;
    $('#ov-room-more').hidden = !settings.room;
    $('#ov-card-place').value = settings.card_place || 'top';
    $('#ov-card-seconds').value = String(settings.card_seconds || 8);
    document.documentElement.style.setProperty('--glass', settings.opacity);
    $('#ov-close').title = L`Close (Esc or ${$('#ov-hotkey').textContent})`;
    $('#ov-status').innerHTML = settings.hotkeyError
      ? L`<span class="error">This key is taken by another program. Please choose a different one.</span>`
      : settings.gameSeen ? L('<span class="good">Game detected, hotkey ready.</span>')
        : L('<span class="quiet">The game has not been in the foreground yet. The hotkey becomes active as soon as it is.</span>');
  };
  show();

  $('#ov-close').addEventListener('click', () => ov.hide());
  $('#ov-pin').addEventListener('click', async () => { settings = await ov.pin(!settings.pinned); show(); });
  // Pinned and the quest tracker can also be changed in the menu next to the clock, and only the program knows whether it has seen the game and got the hotkey
  const again = async () => { settings = await ov.settings(); show(); if (settings.room) drawRoom(); };
  $('#ov-settings').addEventListener('click', () => { showTab('settings'); again(); });
  $('#tabs [data-tab="settings"]').addEventListener('click', again);
  $('#ov-opacity').addEventListener('input', e => document.documentElement.style.setProperty('--glass', e.target.value));
  $('#ov-opacity').addEventListener('change', async e => { settings = await ov.setOpacity(+e.target.value); show(); });
  $('#ov-browser').addEventListener('click', () => ov.browser());
  $('#ov-tracker').addEventListener('change', async e => { settings = await ov.tracker(e.target.checked); show(); });
  $('#ov-answers').addEventListener('change', async e => { settings = await ov.answers(e.target.checked); show(); });
  for (const id of ['#ov-card', '#ov-card-place', '#ov-card-seconds']) $(id).addEventListener('change', async () => {
    settings = await ov.card({ on: $('#ov-card').checked, place: $('#ov-card-place').value, seconds: +$('#ov-card-seconds').value }); show();
  });
  // The windows of the game with the keys that open them, as they are set in the game
  const ROOM_NAMES = { inventory: L('Inventory'), character: L('Character'), skills: L('Skills'), passives: L('Passive Tree'), world: L('World Map'), map: L('Map of the area') };
  const drawRoom = async () => {
    const box = $('#ov-room-more');
    try {
      const k = await api('/api/game-keys');
      box.innerHTML = !k.close.length ? L('<div class="warning small">The app did not find the keys in the settings of the game. Start the game once, then open this page again.</div>')
        : `<div class="ov-room-list">${k.windows.filter(w => w.keys.length).map(w => `<label><input type="checkbox" data-room="${w.id}" ${settings.room_windows.includes(w.id) ? 'checked' : ''}> ${ROOM_NAMES[w.id]} ${w.keys.map(x => `<kbd>${keyShown(x)}</kbd>`).join(' ')}</label>`).join('')}</div>` +
          L`<div class="quiet small">If you close a window with the mouse, press ${`<kbd>${keyShown(k.close[0])}</kbd>`} afterwards. Otherwise everything appears over it when you open it again.</div>`;
    } catch (e) { box.innerHTML = `<div class="error small">${esc(e.message)}</div>`; }
  };
  const keyShown = name => esc(name.split('+').map(x => ({ Ctrl: L('Ctrl'), Space: L('Space') })[x] || x).join('+'));
  const saveRoom = async windows => { settings = await ov.room({ on: $('#ov-room').checked, windows }); show(); };
  $('#ov-room').addEventListener('change', () => { saveRoom(settings.room_windows); drawRoom(); });
  $('#ov-room-more').addEventListener('change', () => saveRoom($$('#ov-room-more [data-room]:checked').map(x => x.dataset.room)));
  if (settings.room) drawRoom();
  api('/api/autostart').then(r => { $('#ov-autostart').checked = r.on; }).catch(() => {});
  $('#ov-autostart').addEventListener('change', async e => {
    try { $('#ov-autostart').checked = (await api('/api/autostart', { on: e.target.checked })).on; } catch (err) { e.target.checked = !e.target.checked; showMessage(err.message); }
  });
  $('#ov-reset').addEventListener('click', () => ov.reset());

  // Record a new hotkey: the next key (with Ctrl/Alt/Shift) becomes the hotkey
  const KEY_NAMES = { ' ': 'Space', ArrowUp: 'Up', ArrowDown: 'Down', ArrowLeft: 'Left', ArrowRight: 'Right', '+': 'Plus' };
  $('#ov-hotkey').addEventListener('click', () => {
    const k = $('#ov-hotkey');
    k.classList.add('waiting'); k.textContent = L('Press a key …');
    $('#ov-hotkey-info').textContent = L('Esc cancels. Tip: use a key that is free in the game (e.g. F2 to F7).');
    const capture = async e => {
      e.preventDefault(); e.stopPropagation();
      if (['Control', 'Shift', 'Alt', 'Meta'].includes(e.key)) return;
      removeEventListener('keydown', capture, true);
      k.classList.remove('waiting');
      if (e.key === 'Escape') { show(); $('#ov-hotkey-info').textContent = L('Click, then press the new key or combination.'); return; }
      let hotkey = KEY_NAMES[e.key] || (e.code.startsWith('Key') ? e.code.slice(3) : e.code.startsWith('Digit') ? e.code.slice(5) : e.key.length === 1 ? e.key.toUpperCase() : e.key);
      const parts = [e.ctrlKey && 'Control', e.altKey && 'Alt', e.shiftKey && 'Shift', hotkey].filter(Boolean);
      const r = await ov.setHotkey(parts.join('+'));
      if (r.ok) settings = r.settings;
      $('#ov-hotkey-info').textContent = r.ok ? L('Saved.') : r.error;
      show();
    };
    addEventListener('keydown', capture, true);
  });

  // Esc or the hotkey itself closes the overlay while it has the focus
  const matches = e => {
    const parts = settings.hotkey.split('+'), k = parts.pop().toLowerCase();
    if (e.ctrlKey !== parts.includes('Control') || e.altKey !== parts.includes('Alt') || e.shiftKey !== parts.includes('Shift')) return false;
    const c = e.code.toLowerCase();
    return e.key.toLowerCase() === k || c === k || c === 'key' + k || c === 'digit' + k || (k === 'plus' && e.key === '+');
  };
  addEventListener('keydown', e => {
    if (e.defaultPrevented) return;
    if ((e.key === 'Escape' && !e.ctrlKey && !e.altKey) || matches(e)) { e.preventDefault(); ov.hide(); }
  });

  // Get fresh data right away when opening, and draw the tree again
  ov.onShow(() => { again(); poll(true); if (window.showTree && $('#tab-tree').classList.contains('active')) window.showTree(); });
})();
