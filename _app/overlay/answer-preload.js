'use strict';
// Bridge for the window with an answer of the AI: it only says that it has been closed.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('answerWindow', { close: () => ipcRenderer.send('answer:close') });
