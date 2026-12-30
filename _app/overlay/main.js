'use strict';
// PoE 2 Armory – overlay.
// Shows the local app (http://127.0.0.1:<port>/?overlay=1) in a frameless, translucent window
// on top of the game. No interference with the game: the overlay only displays something and never presses keys.
// The hotkey (default F2) is only registered while Path of Exile 2 is in the foreground; otherwise it stays
// free for other programs. Quits by itself when the app (console window) is closed.
const { app, BrowserWindow, globalShortcut, ipcMain, screen, shell, Tray, Menu, nativeImage } = require('electron');
const path = require('path');
const fs = require('fs');
const Language = require('../static/language.js');
const { L, LS } = Language;
const { keyShown } = require('../static/keys.js');

const portFrom = argv => Number((argv.find(a => a.startsWith('--port=')) || '').split('=')[1]) || 0;
let port = portFrom(process.argv) || 8737;
const SETTINGS_FILE = path.join(__dirname, 'settings.json');
try { if (!fs.existsSync(SETTINGS_FILE)) fs.renameSync(path.join(__dirname, 'einstellungen.json'), SETTINGS_FILE); } catch { /* it never existed */ }  // name until December 2026
const DEFAULTS = { hotkey: 'F2', opacity: 0.93, pinned: false, window: null, tracker: true, tracker_pos: null,
  card: true, card_place: 'top', card_seconds: 8,  // the card after copying an item
  room: false, room_windows: ['inventory', 'character', 'skills', 'passives', 'world'] };  // the windows of the game the overlay makes room for
// Letters and digits are skills and the chat. The others the game needs itself, for flasks, menus, the chat and to move
const neededByGame = hotkey => /^([A-Z0-9]|Num\d|Space|Enter|Return|Tab|Backspace|Delete|Left|Right|Up|Down|Escape)$/i.test(hotkey);
const usedByGame = hotkey => ({ F1: L('performance display'), F8: L('screenshot') })[hotkey];
let settings = { ...DEFAULTS, ...readSettings() };
let win = null, tray = null;
let hotkeyActive = false, hotkeyError = false, gameSeen = false, gameRect = null, shownAt = 0;
let loaded = false, everConnected = false, lastConnection = Date.now(), instance = null, profile = null;
let toast = null, toastTimer = null, notificationId = null;
let trackerWin = null, trackerData = null, trackerClosed = false, trackerCount = 0, trackerHeight = 160;
let cardWin = null, cardId = null, cardTimer = null, cardReady = false, cardWaiting = false;
let answerWin = null, answerOpen = false, answerId = null;
let autostartOn = false, languageSet = null;
let exampleId = null, exampleKind = '', exampleUntil = 0;  // a message somebody wants to see in the introduction: it also appears without the game
let away = false, pinnedAway = false /* a pinned overlay that comes back by itself */, roomSeen = -1, listening = false;
const startTime = Date.now();

// Language as set in the app (comes with every request to /api/window)
function changeLanguage(code) {
  languageSet = code;
  const readFile = c => { try { return JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'static', 'languages', `${c}.json`), 'utf8').replace(/^\uFEFF/, '')); } catch { return null; } };
  const german = readFile('de'), own = code === 'de' ? german : /^[a-z]{2,3}(-[A-Z]{2})?$/.test(code) && code !== 'en' ? readFile(code) : null;
  Language.activate(own ? code : 'en', own, german);
  trayMenu();
}
function readSettings() {
  try {
    const d = JSON.parse(fs.readFileSync(SETTINGS_FILE, 'utf8')), result = {};
    // Names until December 2026. The old file stays as settings.old.json; unknown fields are kept
    const fields = { taste: 'hotkey', deckkraft: 'opacity', angeheftet: 'pinned', fenster: 'window' };
    const values = { klassisch: 'classic', bernstein: 'amber', smaragd: 'emerald', saphir: 'sapphire', rubin: 'ruby', eis: 'ice', graphit: 'graphite' };
    for (const [k, v] of Object.entries(d)) result[fields[k] in d ? k : fields[k] || k] = v;
    if (d.design) result.design = { ...d.design, theme: values[d.design.theme] || d.design.theme, palette: values[d.design.palette] || d.design.palette };
    if (JSON.stringify(result) !== JSON.stringify(d)) {
      try { fs.copyFileSync(SETTINGS_FILE, path.join(__dirname, 'settings.old.json'), fs.constants.COPYFILE_EXCL); } catch { /* there is one already */ }
      fs.writeFileSync(SETTINGS_FILE, JSON.stringify(result, null, 2));
    }
    return result;
  } catch { return {}; }
}
function writeSettings() { try { fs.writeFileSync(SETTINGS_FILE, JSON.stringify(settings, null, 2)); } catch { /* does not matter */ } }
const baseUrl = () => `http://127.0.0.1:${port}`;
// http://127.0.0.1:8737@example.com/ begins like the address of the app, but it is another computer
const isOwn = url => { try { return new URL(url).origin === baseUrl(); } catch { return false; } };
const publicSettings = () => ({ hotkey: settings.hotkey, hotkey_needed: neededByGame(settings.hotkey), opacity: settings.opacity, pinned: settings.pinned, tracker: settings.tracker !== false,
  card: settings.card !== false, card_place: settings.card_place, card_seconds: settings.card_seconds, answers: settings.answers !== false, room: !!settings.room, room_windows: settings.room_windows, hotkeyError: hotkeyError, gameSeen: gameSeen, port });

if (!app.requestSingleInstanceLock()) app.quit();
app.on('second-instance', (e, argv) => {
  // The app was restarted: load the page again (new token, maybe new code)
  const p = portFrom(argv);
  if (p) port = p;
  instance = null; loaded = false;
});

function createWindow() {
  win = new BrowserWindow({
    show: false, frame: false, transparent: true, backgroundColor: '#00000000', hasShadow: false,
    resizable: true, minimizable: false, maximizable: false, fullscreenable: false, skipTaskbar: true,
    alwaysOnTop: true, minWidth: 900, minHeight: 620, title: 'PoE 2 Armory',
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, sandbox: true, nodeIntegration: false, spellcheck: false },
  });
  win.setAlwaysOnTop(true, 'screen-saver');
  // Only load our own app, open external links in the normal browser
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//.test(url) && !isOwn(url)) shell.openExternal(url);
    return { action: 'deny' };
  });
  win.webContents.on('will-navigate', (e, url) => {
    if (!isOwn(url)) { e.preventDefault(); if (/^https?:\/\//.test(url)) shell.openExternal(url); }
  });
  win.webContents.on('did-finish-load', () => { loaded = true; });
  win.webContents.on('did-fail-load', () => { loaded = false; });
  let timer = null;
  const rememberWindow = () => { clearTimeout(timer); timer = setTimeout(() => { settings.window = win.getBounds(); writeSettings(); }, 400); };
  win.on('moved', rememberWindow);
  win.on('resized', rememberWindow);
}

function load() {
  loaded = true; // do not load again until there is a result
  win.loadURL(baseUrl() + '/?overlay=1').catch(() => { loaded = false; });
}

// A place on a screen that is there stays, also over the taskbar: the window lies above it. Only the bar at its top has to be within reach, to move it
function targetArea() {
  const f = settings.window, wa = gameDisplay().workArea;
  if (f && canBeReached(f, 100, 20)) return f;
  const w = Math.round(wa.width * 0.74), h = Math.round(wa.height * 0.86);
  return { x: wa.x + Math.round((wa.width - w) / 2), y: wa.y + Math.round((wa.height - h) / 2), width: w, height: h };
}
function gameDisplay() {
  return gameRect
    ? screen.getDisplayMatching({ x: gameRect[0], y: gameRect[1], width: gameRect[2] - gameRect[0], height: gameRect[3] - gameRect[1] })
    : screen.getDisplayNearestPoint(screen.getCursorScreenPoint());
}

function showWindow() {
  if (!win) return;
  pinnedAway = false;
  win.setBounds(targetArea());
  openedFromGame = gameWasInFront;  // opened from the game with F2: go back there when closing
  win.show();
  win.setAlwaysOnTop(true, 'screen-saver');
  win.focus();
  shownAt = Date.now();
  win.webContents.send('ov:shown');
}
// When closing, the game gets the keyboard focus back (otherwise only after a click into the game: moving, Ctrl+Alt+C).
// This only works while the overlay is still in front, so first give the focus to the game, then hide.
let gameWasInFront = false, openedFromGame = false, appToken = null;
async function focusGame() {
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      if (!appToken) appToken = ((await (await fetch(baseUrl() + '/', { signal: AbortSignal.timeout(1500) })).text()).match(/window\.TOKEN = "([0-9a-f]+)"/) || [])[1];
      const r = await fetch(baseUrl() + '/api/game-focus', { method: 'POST', signal: AbortSignal.timeout(1500),
        headers: { 'Content-Type': 'application/json', 'X-Token': appToken || '' }, body: '{}' });
      if (r.status === 403) { appToken = null; continue; }  // app restarted: new token
      return (await r.json()).ok;
    } catch { return false; }
  }
  return false;
}
async function hideWindow() {
  if (!win || !win.isVisible()) return;
  if (win.isFocused() && openedFromGame) await focusGame();
  if (win && !win.isDestroyed() && win.isVisible()) win.hide();
}
function toggleWindow() { if (win && win.isVisible()) hideWindow(); else showWindow(); }

function isOwnPid(pid) {
  if (!pid) return true;
  return pid === process.pid || app.getAppMetrics().some(m => m.pid === pid);
}

function releaseHotkey() { if (hotkeyActive) { globalShortcut.unregister(settings.hotkey); hotkeyActive = false; } }

// Every 250 ms: is the game in front? Is the app still running?
async function tick() {
  if (!win || win.isDestroyed()) return;
  let f = null;
  try {
    const r = await fetch(baseUrl() + `/api/window?key=${encodeURIComponent(settings.hotkey)}&electron=${process.versions.electron}&pid=${process.pid}${hotkeyError ? '&taken=1' : ''}&shows=${['messages', ...['card', 'tracker', 'answers'].filter(x => settings[x] !== false)]}${settings.room ? `&room=${settings.room_windows.join(',')}` : ''}`, { signal: AbortSignal.timeout(1500) });
    f = await r.json();
    everConnected = true; lastConnection = Date.now();
    if (f.instance && instance && f.instance !== instance) { loaded = false; for (const w of [trackerWin, cardWin, answerWin]) if (w && !w.isDestroyed()) w.reload(); cardId = answerId = exampleId = null; } // app restarted
    // Another character: a visible page loads itself again, but not while a message is open. A hidden one is made ready here
    else if (f.profile && profile && f.profile !== profile && !win.isVisible()) loaded = false;
    if (f.instance) instance = f.instance;
    profile = f.profile || profile;
    if (f.language && f.language !== languageSet) changeLanguage(f.language);
    if (!loaded) load();
  } catch {
    if (everConnected && Date.now() - lastConnection > 20000) return app.quit();
    if (!everConnected && Date.now() - startTime > 180000) return app.quit();
  }
  const gameInFront = !!(f && f.game), elsewhere = !!f && !gameInFront && !isOwnPid(f.pid);  // elsewhere: another program is in front, for example the browser
  if (f) gameWasInFront = gameInFront;
  makeRoom(!!(settings.room && f && f.away));
  if (elsewhere) leaveScreen(); else if (gameInFront) bringBack();
  if (settings.room && !listening) listen();
  if (f && f.note) {
    if (notificationId !== null && f.note.id !== notificationId) {
      const viaTracker = f.note.kind === 'area' && settings.tracker !== false;
      if (viaTracker) trackerClosed = false; // new area with an open reward: show the tracker again
      else if (f.note.kind === 'waystone' && settings.card !== false) { /* the card shows it with every dangerous mod */ }
      else if (gameInFront && !win.isVisible()) showToast(f.note, f.rect);
    }
    notificationId = f.note.id;
  } else if (f) notificationId = 0;
  if (f && f.card !== undefined) {
    if (cardId !== null && f.card !== cardId && settings.card !== false && gameInFront && !win.isVisible()) showCard();
    cardId = f.card;
  }
  if (f && f.answer) {
    // The card already shows the verdict on a single item
    if (answerId !== null && f.answer.id !== answerId && settings.answers !== false && gameInFront && !win.isVisible()) {
      if (!f.answer.card || settings.card === false) showToast(f.answer, f.rect);
      appPost('/api/answer/sound', {}).catch(() => {});
    }
    answerId = f.answer.id;
  }
  if (f && f.example) {
    if (exampleId !== null && f.example.id !== exampleId) showExample(f.example, f.rect);
    exampleId = f.example.id;
  }
  if ((!gameInFront || win.isVisible()) && !example('card')) hideCard();
  updateAnswer(gameInFront || win.isVisible() || !!f && isOwnPid(f.pid));
  if (f && f.rect) gameRect = f.rect;
  if (gameInFront && !gameSeen) { gameSeen = true; trayMenu(); }
  if (gameInFront && !hotkeyActive) {
    hotkeyActive = globalShortcut.register(settings.hotkey, toggleWindow);
    if (hotkeyError !== !hotkeyActive) { hotkeyError = !hotkeyActive; trayMenu(); }
  }
  if (!gameInFront) releaseHotkey();
  if (!win || win.isDestroyed()) return;
  updateTracker(gameInFront, f);
  // A click into the game closes the overlay, unless it is pinned
  if (gameInFront && win.isVisible() && !settings.pinned && Date.now() - shownAt > 500) hideWindow();
}

// Another program is in front: nothing stays on top of it. A pinned overlay comes back with the game
function leaveScreen() {
  if (toast && !toast.isDestroyed() && toast.isVisible() && !example()) toast.hide();
  if (!win || win.isDestroyed() || !win.isVisible() || Date.now() - shownAt <= 500) return;
  if (settings.pinned) pinnedAway = true;
  win.hide();
}
function bringBack() {
  if (!pinnedAway || away || !gameWasInFront) return;
  pinnedAway = false;
  if (settings.pinned && win && !win.isDestroyed() && !win.isVisible()) { win.showInactive(); win.setAlwaysOnTop(true, 'screen-saver'); win.webContents.send('ov:shown'); }
}

// Examples for the introduction, one at a time. They look like the real ones, but they also appear over the browser and over the overlay itself
const example = kind => Date.now() < exampleUntil && (!kind || kind === exampleKind);
function showExample(x, rect) {
  if (toast && !toast.isDestroyed()) toast.hide();
  exampleKind = ''; hideCard();
  exampleKind = x.kind; exampleUntil = Date.now() + 9000;
  if (x.kind === 'card') showCard(true);
  else if (x.kind === 'tracker') { trackerClosed = false; trackerCount = 3; }  // the next look shows it, with the quests of the example
  else showToast({ ...x, example: true }, rect || gameRect || (win.isVisible() ? (b => [b.x, b.y, b.x + b.width, b.y + b.height])(win.getBounds()) : null));
  if (x.kind === 'ai') appPost('/api/answer/sound', {}).catch(() => {});
}

// A window of the game has been opened: tracker, card and a pinned overlay go away and come back when it is closed. The app follows the keys for this
// (game_keys.py). A card for an item that is copied later still appears, because items are copied in the inventory. The answer of the AI stays as well.
function makeRoom(on) {
  if (on === away) return;
  away = on;
  if (on) {
    hideCard();
    if (win && !win.isDestroyed() && win.isVisible() && !win.isFocused()) { pinnedAway = true; win.hide(); }
    if (trackerWin && !trackerWin.isDestroyed()) trackerWin.hide();
  } else bringBack();
}
// The app answers as soon as a key has been pressed. Waiting for the next look would show the overlay on top of the window for a moment
async function listen() {
  listening = true;
  while (settings.room && everConnected) {
    try {
      const r = await (await fetch(baseUrl() + `/api/room?seen=${roomSeen}`, { signal: AbortSignal.timeout(15000) })).json();
      roomSeen = r.count;
      if (settings.room) makeRoom(!!r.away);
    } catch { roomSeen = -1; break; }  // the app is gone or was restarted, the next look starts again
  }
  listening = false;
}
ipcMain.handle('ov:room', (e, d) => {
  settings.room = !!d.on;
  settings.room_windows = d.windows.filter(x => /^[a-z]{1,20}$/.test(x)).slice(0, 12);
  if (!settings.room) makeRoom(false);
  writeSettings();
  return publicSettings();
});

// Quest tracker: open permanent rewards of the act, like the quest log in the game. Can be moved (header) and dismissed
// (until the next area with an open reward), never takes the focus, only visible while the game is in front.
const TRACKER_WIDTH = 340;
// A remembered place can be on a screen that is gone by now. On top of the taskbar is fine, the windows of the overlay lie above it
// Is the upper edge of a window on one of the screens? room: so much of its width has to be there, above: so much of it can be missing at the top
const canBeReached = (b, room = 60, above = 10) => screen.getAllDisplays().some(({ bounds: a }) => b.x < a.x + a.width - room && b.x + b.width > a.x + room && b.y >= a.y - above && b.y < a.y + a.height - 40);
function trackerDefault(rect) {
  const d = rect
    ? screen.getDisplayMatching({ x: rect[0], y: rect[1], width: rect[2] - rect[0], height: rect[3] - rect[1] })
    : screen.getPrimaryDisplay();
  const wa = d.workArea;
  return { x: wa.x + wa.width - TRACKER_WIDTH - 30, y: wa.y + Math.round(wa.height * 0.22) };
}
function createTracker(rect) {
  const p = settings.tracker_pos, pos = p && canBeReached({ ...p, width: TRACKER_WIDTH, height: trackerHeight }) ? p : trackerDefault(rect);
  trackerWin = new BrowserWindow({ x: pos.x, y: pos.y, width: TRACKER_WIDTH, height: trackerHeight, show: false, frame: false,
    transparent: true, resizable: false, focusable: false, skipTaskbar: true, alwaysOnTop: true, hasShadow: false,
    backgroundColor: '#00000000', title: L('Quest tracker'),
    webPreferences: { preload: path.join(__dirname, 'tracker-preload.js'), contextIsolation: true, sandbox: true, nodeIntegration: false } });
  trackerWin.setAlwaysOnTop(true, 'screen-saver');
  trackerWin.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  trackerWin.webContents.on('will-navigate', e => e.preventDefault());
  let timer = null;
  trackerWin.on('moved', () => { clearTimeout(timer); timer = setTimeout(() => { const b = trackerWin.getBounds(); settings.tracker_pos = { x: b.x, y: b.y }; writeSettings(); }, 300); });
  trackerWin.loadURL(baseUrl() + '/static/tracker.html').catch(() => {});
}
async function updateTracker(gameInFront, f) {
  if (++trackerCount % 4 === 0 && everConnected) {
    try { trackerData = await (await fetch(baseUrl() + '/api/tracker', { signal: AbortSignal.timeout(1500) })).json(); } catch { /* later */ }
  }
  const content = trackerData && ((trackerData.here.length + trackerData.rest.length) > 0 || !!trackerData.map);
  const wanted = content && (example('tracker') || settings.tracker !== false && !trackerClosed && gameInFront && !away && !(win && win.isVisible()));
  if (wanted) {
    if (!trackerWin || trackerWin.isDestroyed()) createTracker(f && f.rect);
    if (!trackerWin.isVisible()) { trackerWin.setAlwaysOnTop(true, 'screen-saver'); trackerWin.showInactive(); if (example()) trackerWin.moveTop(); }
  } else if (trackerWin && !trackerWin.isDestroyed() && trackerWin.isVisible()) trackerWin.hide();
}
ipcMain.on('tr:height', (e, h) => {
  trackerHeight = Math.max(60, Math.min(700, Math.round(h)));
  if (trackerWin && !trackerWin.isDestroyed()) trackerWin.setSize(TRACKER_WIDTH, trackerHeight);
});
ipcMain.on('tr:close', () => { if (example('tracker')) exampleUntil = 0; else trackerClosed = true; if (trackerWin && !trackerWin.isDestroyed()) trackerWin.hide(); });
ipcMain.handle('ov:tracker', (e, on) => { settings.tracker = !!on; trackerClosed = false; writeSettings(); trayMenu(); return publicSettings(); });

// Short notification on top of the game (level-up, area with an open quest reward). Takes no focus, clicks go through.
// Letters that Segoe UI does not have, as in static/languages.css. The page also has to say which language it is, otherwise Chinese gets Japanese shapes
const LETTERS = { ko: '"Malgun Gothic"', ja: '"Yu Gothic UI","Meiryo"', zh: '"Microsoft JhengHei UI"', th: '"Leelawadee UI"' };
const escH = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
function showToast(h, rect) {
  const d = rect
    ? screen.getDisplayMatching({ x: rect[0], y: rect[1], width: rect[2] - rect[0], height: rect[3] - rect[1] })
    : screen.getPrimaryDisplay();
  const w = 580, height = 118, b = d.workArea;
  if (!toast || toast.isDestroyed()) {
    toast = new BrowserWindow({ width: w, height: height, show: false, frame: false, transparent: true, resizable: false,
      focusable: false, skipTaskbar: true, alwaysOnTop: true, hasShadow: false, backgroundColor: '#00000000',
      webPreferences: { sandbox: true, contextIsolation: true, nodeIntegration: false, javascript: false } });
    toast.setAlwaysOnTop(true, 'screen-saver');
    toast.setIgnoreMouseEvents(true);
  }
  const ds = settings.design || {}, modern = ds.theme !== 'classic', [accent, rgb] = TOAST_COLOURS[ds.palette] || TOAST_COLOURS.sapphire;
  const style = modern
    ? `html,body{margin:0;background:transparent;overflow:hidden;font:14px/1.45 "Segoe UI Variable Text","Segoe UI",sans-serif;color:#d4d4dc}
      .k{margin:6px;padding:11px 16px 11px 18px;border-radius:14px;border:1px solid rgba(255,255,255,.1);position:relative;overflow:hidden;
        background:radial-gradient(400px 120px at 0 0,rgba(${rgb},.16),transparent 70%),rgba(14,14,18,.95);box-shadow:0 10px 30px rgba(0,0,0,.5)}
      .k::before{content:"";position:absolute;left:0;top:0;bottom:0;width:3px;background:${accent}}
      .t{color:#f5f5f7;font-weight:650;margin-bottom:2px}.t::before{content:"";display:inline-block;width:7px;height:7px;border-radius:50%;
        background:${accent};box-shadow:0 0 8px ${accent};margin-right:8px;vertical-align:1px}.e{color:${accent}}`
    : `html,body{margin:0;background:transparent;overflow:hidden;font:14px/1.4 "Segoe UI",sans-serif;color:#e6dccb}
      .k{margin:6px;padding:10px 16px;border-radius:12px;border:1px solid rgba(217,179,106,.45);
        background:linear-gradient(180deg,rgba(24,20,16,.94),rgba(10,9,8,.94));box-shadow:0 8px 24px rgba(0,0,0,.5)}
      .t{color:#ecd08e;font-weight:650;letter-spacing:.3px;margin-bottom:2px}.t::before{content:"◆ "}.e{color:#d9b36a}`;
  const letters = LETTERS[Language.code], own = letters ? `html,body{font-family:"Segoe UI Variable Text","Segoe UI",${letters},sans-serif}.t{letter-spacing:0}` : '';
  const html = `<!DOCTYPE html><html${letters ? ` lang="${Language.tag(Language.code)}"` : ''}><head><meta charset="utf-8"><style>${style}${own}
    .x{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}.e{float:right;font-size:12px;font-weight:400}</style></head><body><div class="k">
    ${h.example ? `<span class="e">${escH(L('Example'))}</span>` : ''}<div class="t">${escH(LS(h.title))}</div><div class="x">${escH(LS(h.text))}</div></div></body></html>`;
  const under = cardWin && !cardWin.isDestroyed() && cardWin.isVisible() && settings.card_place === 'top' ? cardWin.getBounds() : null;
  toast.setBounds({ x: b.x + Math.round((b.width - w) / 2), y: under ? under.y + under.height + 4 : b.y + Math.round(b.height * 0.08), width: w, height: height });
  toast.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(html)).then(() => { toast.showInactive(); if (h.example) toast.moveTop(); }).catch(() => {});
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { if (toast && !toast.isDestroyed()) toast.hide(); }, 8000);
}

// Card after copying an item: what gets better and worse. The page lays it out, then the window gets its height. Clicks go through, it never takes the focus.
const CARD_WIDTH = 470;
function displayOfGame() {
  return gameRect
    ? screen.getDisplayMatching({ x: gameRect[0], y: gameRect[1], width: gameRect[2] - gameRect[0], height: gameRect[3] - gameRect[1] })
    : screen.getPrimaryDisplay();
}
function cardBounds(height) {
  const b = displayOfGame().workArea, place = settings.card_place, h = Math.min(height, Math.round(b.height * 0.7));
  const x = place === 'left' ? b.x + 24 : place === 'right' ? b.x + b.width - CARD_WIDTH - 24 : b.x + Math.round((b.width - CARD_WIDTH) / 2);
  return { x, y: b.y + Math.round(place === 'top' ? b.height * 0.06 : (b.height - h) / 2), width: CARD_WIDTH, height: h };
}
function showCard(asExample = false) {
  if (!cardWin || cardWin.isDestroyed()) {
    cardReady = false;
    cardWin = new BrowserWindow({ ...cardBounds(200), show: false, frame: false, transparent: true, resizable: false, focusable: false, skipTaskbar: true,
      alwaysOnTop: true, hasShadow: false, backgroundColor: '#00000000',
      webPreferences: { preload: path.join(__dirname, 'card-preload.js'), contextIsolation: true, sandbox: true, nodeIntegration: false } });
    cardWin.setAlwaysOnTop(true, 'screen-saver');
    cardWin.setIgnoreMouseEvents(true);
    cardWin.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
    cardWin.webContents.on('will-navigate', e => e.preventDefault());
    cardWin.webContents.on('did-start-loading', () => { cardReady = false; });
    cardWin.webContents.on('did-finish-load', () => { cardReady = true; if (cardWaiting) { cardWaiting = false; cardWin.webContents.send('card:show', example('card')); } });
    cardWin.loadURL(baseUrl() + '/static/card.html').catch(() => {});
  }
  if (cardReady) cardWin.webContents.send('card:show', asExample); else cardWaiting = true;
}
function hideCard() { clearTimeout(cardTimer); cardWaiting = false; if (cardWin && !cardWin.isDestroyed() && cardWin.isVisible()) cardWin.hide(); }
ipcMain.on('card:ready', (e, id, height) => {
  if (!cardWin || cardWin.isDestroyed() || !height || ((win && win.isVisible()) || !gameWasInFront) && !example('card')) return;
  const b = cardBounds(height);
  cardWin.setBounds(b);
  cardWin.setAlwaysOnTop(true, 'screen-saver');
  cardWin.showInactive();
  if (example()) cardWin.moveTop();
  if (toast && !toast.isDestroyed() && toast.isVisible() && settings.card_place === 'top') toast.setPosition(toast.getBounds().x, b.y + b.height + 4);
  clearTimeout(cardTimer);
  cardTimer = setTimeout(hideCard, Math.min(30, Math.max(3, settings.card_seconds || 8)) * 1000);
});
ipcMain.handle('ov:card', (e, d) => {
  settings.card = !!d.on;
  settings.card_place = ['top', 'left', 'right'].includes(d.place) ? d.place : 'top';
  settings.card_seconds = Math.min(30, Math.max(3, Number(d.seconds) || 8));
  if (!settings.card) hideCard();
  writeSettings();
  return publicSettings();
});

// An answer of the AI in a window of its own, so that you can follow the steps while crafting. It never takes the focus from the game, can be
// moved and resized, and is only there while the game or the overlay is in front.
const ANSWER_SIZE = { width: 470, height: 560 };
function createAnswer() {
  const b = settings.answer_bounds, d = displayOfGame().workArea;
  answerWin = new BrowserWindow({ ...(b && canBeReached(b) ? b : { x: d.x + 24, y: d.y + Math.round(d.height * 0.18), ...ANSWER_SIZE }), minWidth: 260, minHeight: 140, show: false, frame: false,
    resizable: true, maximizable: false, fullscreenable: false, focusable: false, skipTaskbar: true, alwaysOnTop: true, backgroundColor: '#0f0f13', title: 'PoE 2 Armory',
    webPreferences: { preload: path.join(__dirname, 'answer-preload.js'), contextIsolation: true, sandbox: true, nodeIntegration: false, spellcheck: false } });
  answerWin.setAlwaysOnTop(true, 'screen-saver');
  answerWin.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  answerWin.webContents.on('will-navigate', e => e.preventDefault());
  let timer = null;
  const remember = () => { clearTimeout(timer); timer = setTimeout(() => { if (answerWin && !answerWin.isDestroyed()) { settings.answer_bounds = answerWin.getBounds(); writeSettings(); } }, 400); };
  answerWin.on('moved', remember); answerWin.on('resized', remember);
  answerWin.loadURL(baseUrl() + '/static/answer.html').catch(() => {});
}
function updateAnswer(wanted) {
  if (!answerOpen || !answerWin || answerWin.isDestroyed()) return;
  if (wanted && !answerWin.isVisible()) { answerWin.setAlwaysOnTop(true, 'screen-saver'); answerWin.showInactive(); }
  else if (!wanted && answerWin.isVisible()) answerWin.hide();
}
ipcMain.handle('ov:answer', () => { answerOpen = true; if (!answerWin || answerWin.isDestroyed()) createAnswer(); updateAnswer(true); });
ipcMain.on('answer:close', () => { answerOpen = false; if (answerWin && !answerWin.isDestroyed()) answerWin.hide(); });
ipcMain.handle('ov:answers', (e, on) => { settings.answers = !!on; writeSettings(); return publicSettings(); });

// Requests to the app with its token (it is in the start page, which can only be reached locally)
async function appPost(path, data) {
  const html = await (await fetch(baseUrl() + '/', { signal: AbortSignal.timeout(3000) })).text();
  const m = html.match(/window\.TOKEN = "([0-9a-f]+)"/);
  const r = await fetch(baseUrl() + path, { method: 'POST', signal: AbortSignal.timeout(30000),
    headers: { 'Content-Type': 'application/json', 'X-Token': m ? m[1] : '' }, body: JSON.stringify(data) });
  return r.json();
}
async function readAutostart() {
  try { autostartOn = !!(await (await fetch(baseUrl() + '/api/autostart')).json()).on; trayMenu(); } catch { /* later */ }
}

function trayMenu() {
  if (!tray) return;
  const key = keyShown(settings.hotkey), status = hotkeyError ? L`${key} is taken by another program` : gameSeen ? L`${key} ready` : L('Game not detected yet');
  tray.setToolTip(`PoE 2 Armory – Overlay\n${status}`);
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: L`Open overlay (${key})`, click: showWindow },
    { label: L('Pinned'), type: 'checkbox', checked: settings.pinned, click: m => { settings.pinned = m.checked; writeSettings(); } },
    { label: L('Quest tracker on top of the game'), type: 'checkbox', checked: settings.tracker !== false, click: m => { settings.tracker = m.checked; trackerClosed = false; writeSettings(); } },
    { label: L('Open in browser'), click: () => shell.openExternal(baseUrl()) },
    { label: L('Start with Windows'), type: 'checkbox', checked: autostartOn,
      click: m => appPost('/api/autostart', { on: m.checked }).then(r => { autostartOn = !!r.on; trayMenu(); }).catch(() => {}) },
    { type: 'separator' },
    { label: L('Quit Armory'), click: () => appPost('/api/quit', {}).catch(() => {}).finally(() => app.quit()) },
  ]));
}

ipcMain.handle('ov:settings', () => { readAutostart(); return publicSettings(); });  // the switch for the start with Windows is in the panel and in the menu next to the clock
// Design of the overlay page (classic/modern + accent colour): the notification on top of the game uses its colours
const TOAST_COLOURS = {
  amber: ['#f5b544', '245,181,68'], emerald: ['#34d399', '52,211,153'], sapphire: ['#60a5fa', '96,165,250'], amethyst: ['#a78bfa', '167,139,250'],
  ruby: ['#fb7185', '251,113,133'], ice: ['#67e8f9', '103,232,249'], graphite: ['#e4e4e7', '228,228,231'],
};
ipcMain.handle('ov:design', (e, d) => {
  const theme = d && d.theme === 'classic' ? 'classic' : 'modern', palette = d && TOAST_COLOURS[d.palette] ? d.palette : 'sapphire';
  if (!settings.design || settings.design.theme !== theme || settings.design.palette !== palette) { settings.design = { theme, palette }; writeSettings(); }
  return true;
});
ipcMain.handle('ov:hide', () => hideWindow());
ipcMain.handle('ov:browser', () => shell.openExternal(baseUrl()));
ipcMain.handle('ov:pin', (e, on) => { settings.pinned = !!on; writeSettings(); trayMenu(); return publicSettings(); });
ipcMain.handle('ov:opacity', (e, v) => { settings.opacity = Math.min(1, Math.max(0.5, Number(v) || 0.93)); writeSettings(); return publicSettings(); });
ipcMain.handle('ov:reset', () => {
  settings.window = null; settings.tracker_pos = null; writeSettings();
  if (win && win.isVisible()) win.setBounds(targetArea());
  if (trackerWin && !trackerWin.isDestroyed()) { const p = trackerDefault(gameRect); trackerWin.setPosition(p.x, p.y); }
});
ipcMain.handle('ov:hotkey', (e, hotkey) => {
  if (!/^((Control|Alt|Shift)\+){0,3}[^+]+$/.test(hotkey)) return { ok: false, error: L('This key does not work.') };
  const keyOnly = !hotkey.includes('+');
  if (neededByGame(hotkey)) return { ok: false, error: L('You need this key in the game. Use an F key or combine with Ctrl/Alt/Shift.') };
  if (keyOnly && usedByGame(hotkey)) return { ok: false, error: L`${hotkey} is used by the game (${usedByGame(hotkey)}).` };
  if (hotkey === 'Control+Alt+C') return { ok: false, error: L('This key is already in use.') };
  releaseHotkey();
  let ok = false;
  try { ok = globalShortcut.register(hotkey, toggleWindow); } catch { ok = false; }
  if (!ok) return { ok: false, error: L('This key is already taken by another program or invalid.') };
  globalShortcut.unregister(hotkey); // takt() registers it while the game is in front
  settings.hotkey = hotkey; writeSettings(); trayMenu();
  return { ok: true, settings: publicSettings() };
});

app.whenReady().then(() => {
  createWindow();
  try {
    tray = new Tray(nativeImage.createFromPath(path.join(__dirname, 'icon.png')));
    tray.on('click', showWindow);
    trayMenu();
  } catch { tray = null; }
  setInterval(tick, 250);
  tick();
  setTimeout(readAutostart, 3000);
});
app.on('window-all-closed', () => { /* the window is only hidden, never closed */ });
app.on('will-quit', () => globalShortcut.unregisterAll());
app.on('web-contents-created', (e, wc) => wc.on('will-attach-webview', ev => ev.preventDefault()));
