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
    $('#ov-pin').classList.toggle('on', !!settings.pinned); $('#ov-pin').setAttribute('aria-pressed', !!settings.pinned);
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
      : settings.hotkey_needed ? L('<span class="warning">You need this key in the game. Please choose a different one.</span>')
      : settings.gameSeen ? L('<span class="good">Game detected, hotkey ready.</span>')
        : L('<span class="quiet">The game has not been in the foreground yet. The hotkey becomes active as soon as it is.</span>');
  };
  show();

  $('#ov-close').addEventListener('click', () => ov.hide());
  $('#ov-pin').addEventListener('click', async () => { settings = await ov.pin(!settings.pinned); show(); });
  // Pinned, the quest tracker and the start with Windows can also be changed in the menu next to the clock, and only the program knows whether it has seen the game and got the hotkey
  const showAutostart = () => api('/api/autostart').then(r => { $('#ov-autostart').checked = r.on; }).catch(() => {});
  const again = async () => { showAutostart(); settings = await ov.settings(); show(); if (settings.room) drawRoom(); };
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
  showAutostart();
  $('#ov-autostart').addEventListener('change', async e => {
    try { $('#ov-autostart').checked = (await api('/api/autostart', { on: e.target.checked })).on; ov.settings(); } catch (err) { e.target.checked = !e.target.checked; showMessage(err.message); }  // the menu reads it again
  });
  $('#ov-reset').addEventListener('click', () => ov.reset());

  // Record a new hotkey: the next key (with Ctrl/Alt/Shift) becomes the hotkey.
  // Windows is asked for a key by its number, not by its place: on a German keyboard Z lies where others have Y, and the 1 of the number pad is not the 1 above the letters.
  // For Electron a sign is the key it has on an American keyboard. If it is another one on yours, it cannot be the hotkey
  const KEY_NAMES = { 32: 'Space', 37: 'Left', 38: 'Up', 39: 'Right', 40: 'Down', 106: 'NumMult', 107: 'NumAdd', 109: 'NumSub', 110: 'NumDec', 111: 'NumDiv' };
  const SIGNS = { 186: ';:', 187: '=+', 188: ',<', 189: '-_', 190: '.>', 191: '/?', 192: '`~', 219: '[{', 220: '\\|', 221: ']}', 222: '\'"' };  // without and with Shift
  const keyName = e => {
    const n = e.keyCode, letter = String.fromCharCode(n);
    if (/[A-Z0-9]/.test(letter)) return letter;
    if (n >= 96 && n <= 105) return `Num${n - 96}`;
    return KEY_NAMES[n] || (e.key.length > 1 ? e.key : SIGNS[n]?.[+e.shiftKey] === e.key ? SIGNS[n][0] : '');
  };
  $('#ov-hotkey').addEventListener('click', () => {
    const k = $('#ov-hotkey'), info = $('#ov-hotkey-info');
    if (k.classList.contains('waiting')) return;
    k.classList.add('waiting'); k.textContent = L('Press a key …');
    info.textContent = L('Esc cancels. Tip: use a key that is free in the game (e.g. F2 to F7).');
    const end = () => { removeEventListener('keydown', capture, true); k.removeEventListener('blur', cancel); k.classList.remove('waiting'); };
    const cancel = () => { end(); show(); info.textContent = L('Click, then press the new key or combination.'); };
    const capture = async e => {
      e.preventDefault(); e.stopPropagation();
      if (e.repeat || ['Control', 'Shift', 'Alt', 'AltGraph', 'Meta'].includes(e.key)) return;
      if (e.key === 'Escape') { cancel(); return; }
      end();
      const r = await ov.setHotkey([e.ctrlKey && 'Control', e.altKey && 'Alt', e.shiftKey && 'Shift', keyName(e)].filter(x => x !== false).join('+'));
      if (r.ok) settings = r.settings;
      info.textContent = r.ok ? L('Saved.') : r.error;
      show();
    };
    addEventListener('keydown', capture, true);
    k.addEventListener('blur', cancel);  // whoever clicks somewhere else does not want another hotkey any more
  });

  // Esc or the hotkey itself closes the overlay while it has the focus
  const matches = e => {
    const parts = settings.hotkey.split('+'), k = parts.pop().toLowerCase();
    if (e.ctrlKey !== parts.includes('Control') || e.altKey !== parts.includes('Alt') || e.shiftKey !== parts.includes('Shift')) return false;
    return [keyName(e), e.key].some(x => x.toLowerCase() === k) || (k === 'plus' && e.key === '+');
  };
  addEventListener('keydown', e => {
    if (e.defaultPrevented || e.key === 'Escape' && e.target.matches?.('input[type="search"]') && e.target.value) return;  // the browser empties a search field first
    if ((e.key === 'Escape' && !e.ctrlKey && !e.altKey) || matches(e)) { e.preventDefault(); ov.hide(); }
  });

  // Until December 2026 the app also took keys like Space. Whoever has one keeps it and is told once, below the key it always stands
  const tellHotkey = () => {
    if (!settings.hotkey_needed || document.querySelector('dialog[open]')) return;
    try {
      if (localStorage.getItem('armory-hotkey-told') === settings.hotkey) return;
      localStorage.setItem('armory-hotkey-told', settings.hotkey);
    } catch { return; }
    showMessage(L`The overlay opens with ${$('#ov-hotkey').textContent}, but you need this key in the game. You can choose a different one in the Settings tab.`);
  };
  // Get fresh data right away when opening, and draw the tree again
  ov.onShow(() => { again().then(tellHotkey); poll(true); if (window.showTree && $('#tab-tree').classList.contains('active')) window.showTree(); });
})();
