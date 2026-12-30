'use strict';
// Runs the overlay program (overlay/main.js) without Electron: a stand-in records what it does with windows, tray and hotkeys.
//
//   node electron.js <main.js> <port>
//
// Commands come as JSON lines on stdin, the answers go to stdout: ipc (message from a page), front (is the game in front?),
// tray (click a menu entry), key (press the registered hotkey) and log (everything recorded since the last call).
const Module = require('module');
const path = require('path');
const readline = require('readline');

const [, , main, port] = process.argv;
const log = [], handlers = new Map(), keys = new Map();
const note = (...a) => log.push(a.map(x => (typeof x === 'string' ? x : JSON.stringify(x))).join(' '));
let front = false, menu = [], windows = 0;

class BrowserWindow {
  constructor(o) {
    this.name = `window${++windows}`; this.o = o; this.visible = !!o.show; this.on_ = {};
    this.bounds = { x: o.x || 0, y: o.y || 0, width: o.width || 800, height: o.height || 600 };
    const { webPreferences, ...rest } = o;
    note(this.name, 'new', { ...rest, preload: webPreferences?.preload && path.basename(webPreferences.preload) });
    const listeners = {};
    this.webContents = { on: (e, f) => { listeners[e] = f; }, setWindowOpenHandler: f => { this.open = f; }, send: () => note(this.name, 'send') };
    this.listeners = listeners;
  }
  on(e, f) { this.on_[e] = f; }
  async loadURL(u) { note(this.name, 'load', decodeURIComponent(u)); this.listeners['did-finish-load']?.(); }
  reload() { note(this.name, 'reload'); }
  setAlwaysOnTop() {} setIgnoreMouseEvents() {} focus() {}
  setBounds(b) { this.bounds = b; note(this.name, 'bounds', b); this.on_.resized?.(); }
  setSize(width, height) { this.bounds = { ...this.bounds, width, height }; note(this.name, 'size', width, height); }
  setPosition(x, y) { this.bounds = { ...this.bounds, x, y }; note(this.name, 'position', x, y); }
  getBounds() { return this.bounds; }
  show() { this.visible = true; note(this.name, 'show'); }
  showInactive() { this.visible = true; note(this.name, 'show inactive'); }
  hide() { this.visible = false; note(this.name, 'hide'); }
  isVisible() { return this.visible; } isFocused() { return this.visible; } isDestroyed() { return false; }
}
const display = { bounds: { x: 0, y: 0, width: 1920, height: 1080 }, workArea: { x: 0, y: 0, width: 1920, height: 1040 } };
const electron = {
  app: { requestSingleInstanceLock: () => true, on: () => {}, whenReady: () => Promise.resolve(), quit: () => note('app quit'), getAppMetrics: () => [] },
  BrowserWindow,
  globalShortcut: {
    register: (k, f) => { const ok = k !== 'F9'; if (ok) keys.set(k, f); note('hotkey', k, ok); return ok; },
    unregister: k => { keys.delete(k); note('hotkey off', k); }, unregisterAll: () => keys.clear(),
  },
  ipcMain: { handle: (c, f) => handlers.set(c, f), on: (c, f) => handlers.set(c, f) },
  screen: { getAllDisplays: () => [display], getDisplayMatching: () => display, getPrimaryDisplay: () => display, getDisplayNearestPoint: () => display, getCursorScreenPoint: () => ({ x: 0, y: 0 }) },
  shell: { openExternal: u => note('open', u) },
  Tray: class { on() {} setToolTip(t) { note('tooltip', t); } setContextMenu(m) { menu = m; note('menu', m.map(x => (x.label ? `${x.label}${x.checked === undefined ? '' : x.checked ? ' [x]' : ' [ ]'}` : '-')).join(' | ')); } },
  Menu: { buildFromTemplate: m => m },
  nativeImage: { createFromPath: () => ({}) },
};
const load = Module._load;
Module._load = (name, ...rest) => (name === 'electron' ? electron : load(name, ...rest));

// The server can only tell on Windows whether the game is in front: its answer is the one with a "pid"
const realFetch = globalThis.fetch;
globalThis.fetch = async (url, o) => {
  const r = await realFetch(url, o), json = r.json.bind(r);
  r.json = async () => { const j = await json(); if (j && 'pid' in j && front) for (const k in j) if (j[k] === false) j[k] = true; return j; };
  return r;
};

process.argv.push(`--port=${port}`);
require(path.resolve(main));

readline.createInterface({ input: process.stdin }).on('line', async line => {
  const c = JSON.parse(line);
  let result = null, error = null;
  try {
    if (c.cmd === 'ipc') result = await handlers.get(c.channel)({}, ...c.args);
    else if (c.cmd === 'front') front = c.value;
    else if (c.cmd === 'tray') { const m = menu[c.index]; m.checked = !m.checked; await m.click(m); }
    else if (c.cmd === 'key') await [...keys.values()][0]?.();
    else if (c.cmd === 'log') result = log.splice(0);
  } catch (e) { error = String(e && e.stack || e); }
  process.stdout.write(JSON.stringify({ id: c.id, result: result ?? null, error }) + '\n');
}).on('close', () => process.exit(0));
