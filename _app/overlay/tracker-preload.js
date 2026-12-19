'use strict';
// Bridge for the quest tracker: only reports the height and that it was dismissed.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('tracker', {
  hoehe: h => ipcRenderer.send('tr:hoehe', Number(h) || 0),
  schliessen: () => ipcRenderer.send('tr:schliessen'),
});
