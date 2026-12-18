'use strict';
// Brücke für den Quest-Tracker: nur Höhe melden und Wegklicken.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('tracker', {
  hoehe: h => ipcRenderer.send('tr:hoehe', Number(h) || 0),
  schliessen: () => ipcRenderer.send('tr:schliessen'),
});
