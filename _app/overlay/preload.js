'use strict';
// Schmale Brücke zwischen Seite und Overlay-Fenster. Die Seite bekommt nur diese Funktionen, kein Node.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('overlay', {
  einstellungen: () => ipcRenderer.invoke('ov:einst'),
  setzeTaste: taste => ipcRenderer.invoke('ov:taste', String(taste)),
  setzeDeckkraft: wert => ipcRenderer.invoke('ov:deckkraft', Number(wert)),
  anheften: an => ipcRenderer.invoke('ov:anheften', !!an),
  tracker: an => ipcRenderer.invoke('ov:tracker', !!an),
  verstecken: () => ipcRenderer.invoke('ov:verstecken'),
  browser: () => ipcRenderer.invoke('ov:browser'),
  zuruecksetzen: () => ipcRenderer.invoke('ov:zuruecksetzen'),
  design: d => ipcRenderer.invoke('ov:design', { theme: String(d?.theme || ''), palette: String(d?.palette || '') }),
  beiAnzeige: f => ipcRenderer.on('ov:gezeigt', () => f()),
});
