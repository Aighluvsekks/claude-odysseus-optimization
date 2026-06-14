// Electron main process: launches the FastAPI backend as a child process
// and opens a BrowserWindow pointed at it.
const { app, BrowserWindow, shell, Menu } = require("electron");
const path = require("path");
const { spawn } = require("child_process");
const http = require("http");

const PORT = process.env.ID_AI_PORT || 8765;
const BACKEND_URL = `http://127.0.0.1:${PORT}`;

let backend = null;
let mainWindow = null;

function waitForBackend(timeoutMs = 20000) {
  return new Promise((resolve, reject) => {
    const start = Date.now();
    const tick = () => {
      http.get(`${BACKEND_URL}/api/health`, (res) => {
        if (res.statusCode === 200) return resolve();
        if (Date.now() - start > timeoutMs) return reject(new Error("backend timeout"));
        setTimeout(tick, 300);
      }).on("error", () => {
        if (Date.now() - start > timeoutMs) return reject(new Error("backend timeout"));
        setTimeout(tick, 300);
      });
    };
    tick();
  });
}

function startBackend() {
  const backendDir = path.resolve(__dirname, "..", "backend");
  // Prefer a venv python if present, else fall back to system python.
  const py = process.platform === "win32"
    ? path.join(backendDir, ".venv", "Scripts", "python.exe")
    : path.join(backendDir, ".venv", "bin", "python");
  const fs = require("fs");
  const cmd = fs.existsSync(py) ? py : (process.platform === "win32" ? "python" : "python3");
  backend = spawn(cmd, ["main.py"], {
    cwd: backendDir,
    env: { ...process.env, PORT: String(PORT) },
    stdio: "inherit",
  });
  backend.on("exit", (code) => {
    console.log(`backend exited with code ${code}`);
    backend = null;
  });
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1400,
    height: 900,
    title: "Industrial Design AI",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  mainWindow.loadURL(BACKEND_URL);
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url);
    return { action: "deny" };
  });
  // Minimal menu
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { role: "fileMenu" },
    { role: "editMenu" },
    { role: "viewMenu" },
    { role: "windowMenu" },
  ]));
}

app.whenReady().then(async () => {
  startBackend();
  try {
    await waitForBackend();
  } catch (e) {
    console.error("backend failed to start:", e.message);
  }
  createWindow();
});

app.on("window-all-closed", () => {
  if (backend) backend.kill();
  if (process.platform !== "darwin") app.quit();
});

app.on("before-quit", () => {
  if (backend) backend.kill();
});
