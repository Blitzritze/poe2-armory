'use strict';
// Bridge for the quest tracker: only reports the height and that it was dismissed.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('tracker', {
  height: h => ipcRenderer.send('tr:height', Number(h) || 0),
  close: () => ipcRenderer.send('tr:close'),
});
