// Kept minimal — the UI talks to the FastAPI backend directly over HTTP.
// Exposed here in case future features need IPC into the main process.
const { contextBridge } = require("electron");
contextBridge.exposeInMainWorld("idai", {
  platform: process.platform,
  version: "0.1.0",
});
