'use strict';
// Bridge for the card after copying an item: gets the signal to show a new one and reports its height.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('itemCard', {
  onShow: f => ipcRenderer.on('card:show', (e, example) => f(!!example)),
  ready: (id, height) => ipcRenderer.send('card:ready', Number(id) || 0, Number(height) || 0),
});
