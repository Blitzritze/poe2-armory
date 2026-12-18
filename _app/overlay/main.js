'use strict';
// PoE 2 Armory – Overlay.
// Zeigt die lokale App (http://127.0.0.1:<port>/?overlay=1) in einem randlosen, durchscheinenden Fenster
// über dem Spiel. Kein Eingriff ins Spiel: Das Overlay zeigt nur an und drückt nie Tasten.
// Die Taste (Standard F2) ist nur belegt, solange Path of Exile 2 im Vordergrund ist; sonst bleibt sie
// für andere Programme frei. Beendet sich selbst, wenn die App (Konsolenfenster) geschlossen wird.
const { app, BrowserWindow, globalShortcut, ipcMain, screen, shell, Tray, Menu, nativeImage } = require('electron');
const path = require('path');
const fs = require('fs');
const Sprache = require('../static/language.js');
const { L, LS } = Sprache;

const portAus = argv => Number((argv.find(a => a.startsWith('--port=')) || '').split('=')[1]) || 0;
let port = portAus(process.argv) || 8737;
const EINST = path.join(__dirname, 'settings.json');
try { if (!fs.existsSync(EINST)) fs.renameSync(path.join(__dirname, 'einstellungen.json'), EINST); } catch { /* gab es nie */ }  // Name bis Dezember 2026
const STANDARD = { taste: 'F2', deckkraft: 0.93, angeheftet: false, fenster: null, tracker: true, tracker_pos: null };
const imSpielBelegt = taste => ({ F1: L('Leistungsanzeige'), F8: L('Screenshot') })[taste];
let einst = { ...STANDARD, ...lies() };
let win = null, tray = null;
let tasteBelegt = false, tasteFehler = false, spielGesehen = false, spielRechteck = null, gezeigtUm = 0;
let geladen = false, jeVerbunden = false, letzteVerbindung = Date.now(), instanz = null;
let toast = null, toastZeit = null, hinweisId = null;
let trackerWin = null, trackerDaten = null, trackerZu = false, trackerTick = 0, trackerHoehe = 160;
let autostartAn = false;
const startZeit = Date.now();

// Sprache wie in der App eingestellt (kommt mit jeder Abfrage von /api/fenster)
function spracheWechseln(code) {
  let k = null;
  if (code !== 'de' && /^[a-z]{2,3}(-[A-Z]{2})?$/.test(code)) {
    const lesen = c => JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'static', 'languages', `${c}.json`), 'utf8'));
    try { k = code === 'en' ? lesen('en') : Sprache.mischen(lesen('en'), lesen(code)); } catch { code = 'de'; }
  }
  Sprache.setzen(code, k);
  trayMenue();
}
function lies() { try { return JSON.parse(fs.readFileSync(EINST, 'utf8')); } catch { return {}; } }
function schreib() { try { fs.writeFileSync(EINST, JSON.stringify(einst, null, 2)); } catch { /* egal */ } }
const basis = () => `http://127.0.0.1:${port}`;
const oeffentlich = () => ({ taste: einst.taste, deckkraft: einst.deckkraft, angeheftet: einst.angeheftet, tracker: einst.tracker !== false, tasteFehler, spielGesehen, port });

if (!app.requestSingleInstanceLock()) app.quit();
app.on('second-instance', (e, argv) => {
  // Die App wurde neu gestartet: Seite neu laden (neues Token, evtl. neuer Code)
  const p = portAus(argv);
  if (p) port = p;
  instanz = null; geladen = false;
});

function fensterErstellen() {
  win = new BrowserWindow({
    show: false, frame: false, transparent: true, backgroundColor: '#00000000', hasShadow: false,
    resizable: true, minimizable: false, maximizable: false, fullscreenable: false, skipTaskbar: true,
    alwaysOnTop: true, minWidth: 900, minHeight: 620, title: 'PoE 2 Armory',
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, sandbox: true, nodeIntegration: false, spellcheck: false },
  });
  win.setAlwaysOnTop(true, 'screen-saver');
  // Nur die eigene App laden, Links nach außen im normalen Browser öffnen
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//.test(url) && !url.startsWith(basis())) shell.openExternal(url);
    return { action: 'deny' };
  });
  win.webContents.on('will-navigate', (e, url) => {
    if (!url.startsWith(basis())) { e.preventDefault(); if (/^https?:\/\//.test(url)) shell.openExternal(url); }
  });
  win.webContents.on('did-finish-load', () => { geladen = true; });
  win.webContents.on('did-fail-load', () => { geladen = false; });
  let merk = null;
  const merkeFenster = () => { clearTimeout(merk); merk = setTimeout(() => { einst.fenster = win.getBounds(); schreib(); }, 400); };
  win.on('moved', merkeFenster);
  win.on('resized', merkeFenster);
}

function laden() {
  geladen = true; // bis zum Ergebnis nicht erneut laden
  win.loadURL(basis() + '/?overlay=1').catch(() => { geladen = false; });
}

function zielBereich() {
  const d = spielRechteck
    ? screen.getDisplayMatching({ x: spielRechteck[0], y: spielRechteck[1], width: spielRechteck[2] - spielRechteck[0], height: spielRechteck[3] - spielRechteck[1] })
    : screen.getDisplayNearestPoint(screen.getCursorScreenPoint());
  const wa = d.workArea, f = einst.fenster;
  if (f && f.x < wa.x + wa.width - 100 && f.x + f.width > wa.x + 100 && f.y >= wa.y - 20 && f.y < wa.y + wa.height - 100) return f;
  const w = Math.round(wa.width * 0.74), h = Math.round(wa.height * 0.86);
  return { x: wa.x + Math.round((wa.width - w) / 2), y: wa.y + Math.round((wa.height - h) / 2), width: w, height: h };
}

function zeigen() {
  if (!win) return;
  win.setBounds(zielBereich());
  ausSpielGeoeffnet = spielZuletztVorne;  // mit F2 aus dem Spiel geöffnet: beim Schließen dorthin zurück
  win.show();
  win.setAlwaysOnTop(true, 'screen-saver');
  win.focus();
  gezeigtUm = Date.now();
  win.webContents.send('ov:gezeigt');
}
// Beim Schließen bekommt das Spiel den Tastaturfokus zurück (sonst erst nach einem Klick ins Spiel: laufen, Strg+Alt+C).
// Das geht nur, solange das Overlay noch vorne ist, deshalb erst Fokus ans Spiel, dann verstecken.
let spielZuletztVorne = false, ausSpielGeoeffnet = false, appToken = null;
async function spielFokus() {
  for (let versuch = 0; versuch < 2; versuch++) {
    try {
      if (!appToken) appToken = ((await (await fetch(basis() + '/', { signal: AbortSignal.timeout(1500) })).text()).match(/window\.TOKEN = "([0-9a-f]+)"/) || [])[1];
      const r = await fetch(basis() + '/api/spiel-fokus', { method: 'POST', signal: AbortSignal.timeout(1500),
        headers: { 'Content-Type': 'application/json', 'X-Token': appToken || '' }, body: '{}' });
      if (r.status === 403) { appToken = null; continue; }  // App neu gestartet: neues Token
      return (await r.json()).ok;
    } catch { return false; }
  }
  return false;
}
async function verstecken() {
  if (!win || !win.isVisible()) return;
  if (win.isFocused() && ausSpielGeoeffnet) await spielFokus();
  if (win && !win.isDestroyed() && win.isVisible()) win.hide();
}
function umschalten() { if (win && win.isVisible()) verstecken(); else zeigen(); }

function eigenePid(pid) {
  if (!pid) return true;
  return pid === process.pid || app.getAppMetrics().some(m => m.pid === pid);
}

function tasteFrei() { if (tasteBelegt) { globalShortcut.unregister(einst.taste); tasteBelegt = false; } }

// Alle 250 ms: Ist das Spiel vorne? Läuft die App noch?
async function takt() {
  if (!win || win.isDestroyed()) return;
  let f = null;
  try {
    const r = await fetch(basis() + '/api/fenster', { signal: AbortSignal.timeout(1500) });
    f = await r.json();
    jeVerbunden = true; letzteVerbindung = Date.now();
    if (f.instanz && instanz && f.instanz !== instanz) { geladen = false; if (trackerWin && !trackerWin.isDestroyed()) trackerWin.reload(); } // App neu gestartet
    if (f.instanz) instanz = f.instanz;
    if (f.sprache && f.sprache !== Sprache.code) spracheWechseln(f.sprache);
    if (!geladen) laden();
  } catch {
    if (jeVerbunden && Date.now() - letzteVerbindung > 20000) return app.quit();
    if (!jeVerbunden && Date.now() - startZeit > 180000) return app.quit();
  }
  const spielVorne = !!(f && f.spiel);
  if (f) spielZuletztVorne = spielVorne;
  if (f && f.hinweis) {
    if (hinweisId !== null && f.hinweis.id !== hinweisId) {
      const ueberTracker = f.hinweis.art === 'gebiet' && einst.tracker !== false;
      if (ueberTracker) trackerZu = false; // neues Gebiet mit offener Belohnung: Tracker wieder zeigen
      else if (spielVorne && !win.isVisible()) zeigeToast(f.hinweis, f.rechteck);
    }
    hinweisId = f.hinweis.id;
  } else if (f) hinweisId = 0;
  if (f && f.rechteck) spielRechteck = f.rechteck;
  if (spielVorne && !spielGesehen) { spielGesehen = true; trayMenue(); }
  if (spielVorne && !tasteBelegt) {
    tasteBelegt = globalShortcut.register(einst.taste, umschalten);
    if (tasteFehler !== !tasteBelegt) { tasteFehler = !tasteBelegt; trayMenue(); }
  }
  if (!spielVorne) tasteFrei();
  // Ein fremdes Fenster wurde aktiv (z. B. Klick ins Spiel): schließen, außer angeheftet
  if (!win || win.isDestroyed()) return;
  trackerTakt(spielVorne, f);
  if (f && win.isVisible() && !einst.angeheftet && Date.now() - gezeigtUm > 500 && !eigenePid(f.pid)) verstecken();
}

// Quest-Tracker: offene dauerhafte Belohnungen des Akts, wie das Quest-Log im Spiel. Verschiebbar (Kopfzeile),
// wegklickbar (bis zum nächsten Gebiet mit offener Belohnung), nimmt nie den Fokus, nur sichtbar wenn das Spiel vorne ist.
const TRACKER_BREITE = 340;
function trackerStandard(rechteck) {
  const d = rechteck
    ? screen.getDisplayMatching({ x: rechteck[0], y: rechteck[1], width: rechteck[2] - rechteck[0], height: rechteck[3] - rechteck[1] })
    : screen.getPrimaryDisplay();
  const wa = d.workArea;
  return { x: wa.x + wa.width - TRACKER_BREITE - 30, y: wa.y + Math.round(wa.height * 0.22) };
}
function trackerErstellen(rechteck) {
  const pos = einst.tracker_pos || trackerStandard(rechteck);
  trackerWin = new BrowserWindow({ x: pos.x, y: pos.y, width: TRACKER_BREITE, height: trackerHoehe, show: false, frame: false,
    transparent: true, resizable: false, focusable: false, skipTaskbar: true, alwaysOnTop: true, hasShadow: false,
    backgroundColor: '#00000000', title: L('Quest-Tracker'),
    webPreferences: { preload: path.join(__dirname, 'tracker-preload.js'), contextIsolation: true, sandbox: true, nodeIntegration: false } });
  trackerWin.setAlwaysOnTop(true, 'screen-saver');
  trackerWin.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  trackerWin.webContents.on('will-navigate', e => e.preventDefault());
  let merk = null;
  trackerWin.on('moved', () => { clearTimeout(merk); merk = setTimeout(() => { const b = trackerWin.getBounds(); einst.tracker_pos = { x: b.x, y: b.y }; schreib(); }, 300); });
  trackerWin.loadURL(basis() + '/static/tracker.html').catch(() => {});
}
async function trackerTakt(spielVorne, f) {
  if (++trackerTick % 4 === 0 && jeVerbunden) {
    try { trackerDaten = await (await fetch(basis() + '/api/tracker', { signal: AbortSignal.timeout(1500) })).json(); } catch { /* später */ }
  }
  const inhalt = trackerDaten && ((trackerDaten.hier.length + trackerDaten.rest.length) > 0 || !!trackerDaten.map);
  const soll = einst.tracker !== false && !trackerZu && spielVorne && inhalt && !(win && win.isVisible());
  if (soll) {
    if (!trackerWin || trackerWin.isDestroyed()) trackerErstellen(f && f.rechteck);
    if (!trackerWin.isVisible()) { trackerWin.setAlwaysOnTop(true, 'screen-saver'); trackerWin.showInactive(); }
  } else if (trackerWin && !trackerWin.isDestroyed() && trackerWin.isVisible()) trackerWin.hide();
}
ipcMain.on('tr:hoehe', (e, h) => {
  trackerHoehe = Math.max(60, Math.min(700, Math.round(h)));
  if (trackerWin && !trackerWin.isDestroyed()) trackerWin.setSize(TRACKER_BREITE, trackerHoehe);
});
ipcMain.on('tr:schliessen', () => { trackerZu = true; if (trackerWin && !trackerWin.isDestroyed()) trackerWin.hide(); });
ipcMain.handle('ov:tracker', (e, an) => { einst.tracker = !!an; trackerZu = false; schreib(); trayMenue(); return oeffentlich(); });

// Kurze Meldung über dem Spiel (Level-up, Gebiet mit offener Quest-Belohnung). Nimmt keinen Fokus, Klicks gehen durch.
const escH = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
function zeigeToast(h, rechteck) {
  const d = rechteck
    ? screen.getDisplayMatching({ x: rechteck[0], y: rechteck[1], width: rechteck[2] - rechteck[0], height: rechteck[3] - rechteck[1] })
    : screen.getPrimaryDisplay();
  const w = 580, hoehe = 118, b = d.workArea;
  if (!toast || toast.isDestroyed()) {
    toast = new BrowserWindow({ width: w, height: hoehe, show: false, frame: false, transparent: true, resizable: false,
      focusable: false, skipTaskbar: true, alwaysOnTop: true, hasShadow: false, backgroundColor: '#00000000',
      webPreferences: { sandbox: true, contextIsolation: true, nodeIntegration: false, javascript: false } });
    toast.setAlwaysOnTop(true, 'screen-saver');
    toast.setIgnoreMouseEvents(true);
  }
  const ds = einst.design || {}, modern = ds.theme !== 'klassisch', [akzent, rgb] = TOAST_FARBEN[ds.palette] || TOAST_FARBEN.saphir;
  const stil = modern
    ? `html,body{margin:0;background:transparent;overflow:hidden;font:14px/1.45 "Segoe UI Variable Text","Segoe UI",sans-serif;color:#d4d4dc}
      .k{margin:6px;padding:11px 16px 11px 18px;border-radius:14px;border:1px solid rgba(255,255,255,.1);position:relative;overflow:hidden;
        background:radial-gradient(400px 120px at 0 0,rgba(${rgb},.16),transparent 70%),rgba(14,14,18,.95);box-shadow:0 10px 30px rgba(0,0,0,.5)}
      .k::before{content:"";position:absolute;left:0;top:0;bottom:0;width:3px;background:${akzent}}
      .t{color:#f5f5f7;font-weight:650;margin-bottom:2px}.t::before{content:"";display:inline-block;width:7px;height:7px;border-radius:50%;
        background:${akzent};box-shadow:0 0 8px ${akzent};margin-right:8px;vertical-align:1px}`
    : `html,body{margin:0;background:transparent;overflow:hidden;font:14px/1.4 "Segoe UI",sans-serif;color:#e6dccb}
      .k{margin:6px;padding:10px 16px;border-radius:12px;border:1px solid rgba(217,179,106,.45);
        background:linear-gradient(180deg,rgba(24,20,16,.94),rgba(10,9,8,.94));box-shadow:0 8px 24px rgba(0,0,0,.5)}
      .t{color:#ecd08e;font-weight:650;letter-spacing:.3px;margin-bottom:2px}.t::before{content:"◆ "}`;
  const html = `<!DOCTYPE html><html><head><meta charset="utf-8"><style>${stil}
    .x{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}</style></head><body><div class="k">
    <div class="t">${escH(LS(h.titel))}</div><div class="x">${escH(LS(h.text))}</div></div></body></html>`;
  toast.setBounds({ x: b.x + Math.round((b.width - w) / 2), y: b.y + Math.round(b.height * 0.08), width: w, height: hoehe });
  toast.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(html)).then(() => toast.showInactive()).catch(() => {});
  clearTimeout(toastZeit);
  toastZeit = setTimeout(() => { if (toast && !toast.isDestroyed()) toast.hide(); }, 8000);
}

// Anfragen an die App mit ihrem Token (steht in der Startseite, nur lokal erreichbar)
async function appPost(pfad, daten) {
  const html = await (await fetch(basis() + '/', { signal: AbortSignal.timeout(3000) })).text();
  const m = html.match(/window\.TOKEN = "([0-9a-f]+)"/);
  const r = await fetch(basis() + pfad, { method: 'POST', signal: AbortSignal.timeout(30000),
    headers: { 'Content-Type': 'application/json', 'X-Token': m ? m[1] : '' }, body: JSON.stringify(daten) });
  return r.json();
}
async function autostartLesen() {
  try { autostartAn = !!(await (await fetch(basis() + '/api/autostart')).json()).an; trayMenue(); } catch { /* später */ }
}

function trayMenue() {
  if (!tray) return;
  const status = tasteFehler ? L`${einst.taste} ist von einem anderen Programm belegt` : spielGesehen ? L`${einst.taste} bereit` : L('Spiel noch nicht erkannt');
  tray.setToolTip(`PoE 2 Armory – Overlay\n${status}`);
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: L`Overlay öffnen (${einst.taste})`, click: zeigen },
    { label: L('Angeheftet'), type: 'checkbox', checked: einst.angeheftet, click: m => { einst.angeheftet = m.checked; schreib(); } },
    { label: L('Quest-Tracker über dem Spiel'), type: 'checkbox', checked: einst.tracker !== false, click: m => { einst.tracker = m.checked; trackerZu = false; schreib(); } },
    { label: L('Im Browser öffnen'), click: () => shell.openExternal(basis()) },
    { label: L('Mit Windows starten'), type: 'checkbox', checked: autostartAn,
      click: m => appPost('/api/autostart', { an: m.checked }).then(r => { autostartAn = !!r.an; trayMenue(); }).catch(() => {}) },
    { type: 'separator' },
    { label: L('Armory beenden'), click: () => appPost('/api/beenden', {}).catch(() => {}).finally(() => app.quit()) },
  ]));
}

ipcMain.handle('ov:einst', () => oeffentlich());
// Design der Overlay-Seite (klassisch/modern + Akzentfarbe): die Einblendung über dem Spiel übernimmt die Farben
const TOAST_FARBEN = {
  bernstein: ['#f5b544', '245,181,68'], smaragd: ['#34d399', '52,211,153'], saphir: ['#60a5fa', '96,165,250'], amethyst: ['#a78bfa', '167,139,250'],
  rubin: ['#fb7185', '251,113,133'], eis: ['#67e8f9', '103,232,249'], graphit: ['#e4e4e7', '228,228,231'],
};
ipcMain.handle('ov:design', (e, d) => {
  const theme = d && d.theme === 'klassisch' ? 'klassisch' : 'modern', palette = d && TOAST_FARBEN[d.palette] ? d.palette : 'saphir';
  if (!einst.design || einst.design.theme !== theme || einst.design.palette !== palette) { einst.design = { theme, palette }; schreib(); }
  return true;
});
ipcMain.handle('ov:verstecken', () => verstecken());
ipcMain.handle('ov:browser', () => shell.openExternal(basis()));
ipcMain.handle('ov:anheften', (e, an) => { einst.angeheftet = !!an; schreib(); trayMenue(); return oeffentlich(); });
ipcMain.handle('ov:deckkraft', (e, v) => { einst.deckkraft = Math.min(1, Math.max(0.5, Number(v) || 0.93)); schreib(); return oeffentlich(); });
ipcMain.handle('ov:zuruecksetzen', () => {
  einst.fenster = null; einst.tracker_pos = null; schreib();
  if (win && win.isVisible()) win.setBounds(zielBereich());
  if (trackerWin && !trackerWin.isDestroyed()) { const p = trackerStandard(spielRechteck); trackerWin.setPosition(p.x, p.y); }
});
ipcMain.handle('ov:taste', (e, taste) => {
  if (!/^((Control|Alt|Shift)\+){0,3}[^+]+$/.test(taste)) return { ok: false, fehler: L('Diese Taste geht nicht.') };
  const nurTaste = !taste.includes('+');
  if (nurTaste && /^[A-Z0-9]$/.test(taste)) return { ok: false, fehler: L('Einzelne Buchstaben und Ziffern brauchst du im Spiel. Nimm eine F-Taste oder kombiniere mit Strg/Alt/Umschalt.') };
  if (nurTaste && imSpielBelegt(taste)) return { ok: false, fehler: L`${taste} ist im Spiel belegt (${imSpielBelegt(taste)}).` };
  if (taste === 'Escape' || taste === 'Control+Alt+C') return { ok: false, fehler: L('Diese Taste ist schon vergeben.') };
  tasteFrei();
  let ok = false;
  try { ok = globalShortcut.register(taste, umschalten); } catch { ok = false; }
  if (!ok) return { ok: false, fehler: L('Diese Taste ist schon von einem anderen Programm belegt oder ungültig.') };
  globalShortcut.unregister(taste); // Belegung übernimmt takt(), solange das Spiel vorne ist
  einst.taste = taste; schreib(); trayMenue();
  return { ok: true, einst: oeffentlich() };
});

app.whenReady().then(() => {
  fensterErstellen();
  try {
    tray = new Tray(nativeImage.createFromPath(path.join(__dirname, 'icon.png')));
    tray.on('click', zeigen);
    trayMenue();
  } catch { tray = null; }
  setInterval(takt, 250);
  takt();
  setTimeout(autostartLesen, 3000);
});
app.on('window-all-closed', () => { /* Fenster wird nur versteckt, nie geschlossen */ });
app.on('will-quit', () => globalShortcut.unregisterAll());
app.on('web-contents-created', (e, wc) => wc.on('will-attach-webview', ev => ev.preventDefault()));
