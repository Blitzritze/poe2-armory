'use strict';
// Narrow bridge between page and overlay window. The page only gets these functions, no Node.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('overlay', {
  settings: () => ipcRenderer.invoke('ov:settings'),
  setHotkey: hotkey => ipcRenderer.invoke('ov:hotkey', String(hotkey)),
  setOpacity: value => ipcRenderer.invoke('ov:opacity', Number(value)),
  pin: on => ipcRenderer.invoke('ov:pin', !!on),
  tracker: on => ipcRenderer.invoke('ov:tracker', !!on),
  card: d => ipcRenderer.invoke('ov:card', { on: !!d?.on, place: String(d?.place || ''), seconds: Number(d?.seconds) || 0 }),
  room: d => ipcRenderer.invoke('ov:room', { on: !!d?.on, windows: Array.isArray(d?.windows) ? d.windows.map(String) : [] }),
  answer: () => ipcRenderer.invoke('ov:answer'),
  answers: on => ipcRenderer.invoke('ov:answers', !!on),
  hide: () => ipcRenderer.invoke('ov:hide'),
  browser: () => ipcRenderer.invoke('ov:browser'),
  reset: () => ipcRenderer.invoke('ov:reset'),
  design: d => ipcRenderer.invoke('ov:design', { theme: String(d?.theme || ''), palette: String(d?.palette || '') }),
  onShow: f => ipcRenderer.on('ov:shown', () => f()),
});
