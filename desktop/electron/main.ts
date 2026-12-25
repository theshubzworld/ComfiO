import { app, BrowserWindow, dialog, ipcMain, shell } from 'electron';
import { ChildProcess, spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import http from 'node:http';
import net from 'node:net';
import path from 'node:path';

const APP_ID = 'com.shubzworld.comfio';
app.setAppUserModelId(APP_ID);

const isCheckOnly = process.argv.includes('--check-only');
const singleLock = isCheckOnly ? true : app.requestSingleInstanceLock();
if (!singleLock) {
  app.quit();
}

let mainWindow: BrowserWindow | null = null;
let coreProcess: ChildProcess | null = null;
let quitting = false;

function getBackendRoot(): string {
  return app.isPackaged
    ? path.join(process.resourcesPath, 'backend')
    : path.resolve(__dirname, '..');
}

function findFreePort(start = 17930): Promise<number> {
  return new Promise((resolve, reject) => {
    const tryPort = (port: number) => {
      if (port > start + 40) return reject(new Error('No free ComfiO port. Close an unused instance and retry.'));
      const srv = net.createServer();
      srv.once('error', () => tryPort(port + 1));
      srv.listen(port, '127.0.0.1', () => {
        srv.close(() => resolve(port));
      });
    };
    tryPort(start);
  });
}

function hasFastApi(py: string): boolean {
  if (!py || !fs.existsSync(py)) return false;
  try {
    const res = spawnSync(py, ['-c', 'import fastapi, uvicorn'], {
      windowsHide: true,
      timeout: 4000,
    });
    return res.status === 0;
  } catch {
    return false;
  }
}

function findPythonExe(userDataDir: string, requireFastApi = true): string | null {
  const candidates: string[] = [];
  const backendRoot = getBackendRoot();
  if (process.env.VIRTUAL_ENV) candidates.push(path.join(process.env.VIRTUAL_ENV, 'Scripts', 'python.exe'));
  if (!app.isPackaged) candidates.push(path.join(backendRoot, '.venv', 'Scripts', 'python.exe'));
  candidates.push(path.join(backendRoot, 'runtime', 'python.exe'));

  const instJson = path.join(userDataDir, 'comfy_instances.json');
  if (fs.existsSync(instJson)) {
    try {
      const items = JSON.parse(fs.readFileSync(instJson, 'utf8'));
      if (Array.isArray(items)) {
        for (const item of items) {
          if (item?.python_exe) candidates.push(String(item.python_exe));
        }
      }
    } catch {}
  }

  const home = process.env.USERPROFILE || '';
  if (home) {
    candidates.push(path.join(home, 'miniconda3', 'python.exe'));
    candidates.push(path.join(home, 'anaconda3', 'python.exe'));
  }

  for (const dir of (process.env.PATH || '').split(';')) {
    const clean = dir.trim();
    if (clean) candidates.push(path.join(clean, 'python.exe'));
  }

  const seen = new Set<string>();
  let fallback: string | null = null;
  function checkCandidates() {
    for (const raw of candidates) {
      if (!raw) continue;
      const norm = path.normalize(raw);
      const key = norm.toLowerCase();
      if (seen.has(key) || !fs.existsSync(norm)) continue;
      seen.add(key);
      if (!fallback) fallback = norm;
      if (!requireFastApi || hasFastApi(norm)) return norm;
    }
    return null;
  }
  const knownRuntime = checkCandidates();
  if (knownRuntime) return knownRuntime;
  candidates.length = 0;

  // Shallow scan of local drives for ComfyUI Portable python_embeded
  for (const letter of ['C', 'D', 'E', 'F']) {
    const drive = `${letter}:\\`;
    if (!fs.existsSync(drive)) continue;
    try {
      for (const entry of fs.readdirSync(drive)) {
        const low = entry.toLowerCase();
        if (low === 'windows' || low.startsWith('program files') || low.startsWith('$')) continue;
        const d1 = path.join(drive, entry);
        candidates.push(path.join(d1, 'App', 'python_embeded', 'python.exe'));
        candidates.push(path.join(d1, 'python_embeded', 'python.exe'));
        try {
          for (const sub of fs.readdirSync(d1)) {
            const d2 = path.join(d1, sub);
            candidates.push(path.join(d2, 'App', 'python_embeded', 'python.exe'));
            candidates.push(path.join(d2, 'python_embeded', 'python.exe'));
          }
        } catch {}
      }
    } catch {}
  }

  return checkCandidates() || (requireFastApi ? null : fallback);
}

function waitForHealth(url: string, attempts = 60): Promise<boolean> {
  return new Promise((resolve) => {
    let left = attempts;
    const tick = () => {
      http
        .get(`${url}api/health`, (res) => {
          let body = '';
          res.on('data', (chunk) => { body += chunk; });
          res.on('end', () => {
            if (res.statusCode === 200 && body.includes('ComfiO Studio OS')) {
              return resolve(true);
            }
            if (--left <= 0) return resolve(false);
            setTimeout(tick, 250);
          });
        })
        .on('error', () => {
          if (--left <= 0) return resolve(false);
          setTimeout(tick, 250);
        });
    };
    tick();
  });
}

async function bootBackend(userDataDir: string): Promise<string> {
  const backendRoot = getBackendRoot();
  const mainPy = path.join(backendRoot, 'desktop', 'core', 'main.py');
  const uiDist = path.join(backendRoot, 'desktop', 'ui', 'dist');
  const pyExe = findPythonExe(userDataDir, true);

  if (!fs.existsSync(mainPy)) {
    throw new Error(`ComfiO Python engine missing at ${mainPy}`);
  }
  if (!pyExe) {
    throw new Error('No Python runtime with FastAPI + Uvicorn was found. Install Python 3.11+ (`pip install fastapi uvicorn`) or connect a ComfyUI Portable runtime.');
  }

  const port = await findFreePort(17930);
  let stderrTail = '';
  coreProcess = spawn(pyExe, [mainPy, '--no-browser', '--port', String(port)], {
    cwd: backendRoot,
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'pipe'],
    env: {
      ...process.env,
      COMFIO_USER_DATA_DIR: userDataDir,
      COMFIO_UI_DIST: uiDist,
    },
  });
  coreProcess.stdout?.resume();
  coreProcess.on('error', (err) => { stderrTail = err.message; });
  coreProcess.stderr?.on('data', (d) => {
    stderrTail = (stderrTail + String(d)).slice(-1500);
  });

  const url = `http://127.0.0.1:${port}/`;
  const ok = await waitForHealth(url, 60);
  if (!ok) {
    throw new Error(`ComfiO backend failed starting on ${url}\n\n${stderrTail || 'Timed out waiting for /api/health'}`);
  }
  return url;
}

function createWindow(url: string) {
  const iconFile = app.isPackaged
    ? path.join(process.resourcesPath, 'app.asar', 'desktop', 'ui', 'public', 'icon.ico')
    : path.resolve(__dirname, '../desktop/ui/public/icon.ico');

  mainWindow = new BrowserWindow({
    width: 1520,
    height: 940,
    minWidth: 1120,
    minHeight: 720,
    frame: false,
    show: false,
    backgroundColor: '#0e0e14',
    icon: fs.existsSync(iconFile) ? iconFile : undefined,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  mainWindow.once('ready-to-show', () => {
    if (!mainWindow) return;
    mainWindow.maximize();
    mainWindow.show();
  });

  mainWindow.on('maximize', () => mainWindow?.webContents.send('window:maximized', true));
  mainWindow.on('unmaximize', () => mainWindow?.webContents.send('window:maximized', false));
  mainWindow.on('closed', () => {
    mainWindow = null;
  });

  mainWindow.webContents.setWindowOpenHandler(({ url: ext }) => {
    if (ext.startsWith('http://') || ext.startsWith('https://')) {
      void shell.openExternal(ext);
    }
    return { action: 'deny' };
  });

  mainWindow.webContents.on('will-navigate', (event, target) => {
    if (new URL(target).origin !== new URL(url).origin) event.preventDefault();
  });
  void mainWindow.loadURL(url);
}

app.on('second-instance', () => {
  if (mainWindow) {
    if (mainWindow.isMinimized()) mainWindow.restore();
    mainWindow.focus();
  }
});

app.on('before-quit', () => {
  quitting = true;
  if (coreProcess && !coreProcess.killed) {
    try {
      coreProcess.kill();
    } catch {}
  }
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});

app.whenReady().then(async () => {
  const userDataDir =
    process.env.COMFIO_USER_DATA_DIR ||
    path.join(app.getPath('appData'), 'ComfiO', 'user_data');
  fs.mkdirSync(userDataDir, { recursive: true });

  if (isCheckOnly) {
    const backendRoot = getBackendRoot();
    const mainPy = path.join(backendRoot, 'desktop', 'core', 'main.py');
    const uiIndex = path.join(backendRoot, 'desktop', 'ui', 'dist', 'index.html');
    const py = findPythonExe(userDataDir, true);
    const ok = fs.existsSync(mainPy) && fs.existsSync(uiIndex) && Boolean(py);
    console.log(ok ? `ComfiO Electron OK | python=${py}` : 'ComfiO Electron CHECK FAILED');
    app.exit(ok ? 0 : 1);
    return;
  }

  ipcMain.handle('window:minimize', () => mainWindow?.minimize());
  ipcMain.handle('window:maximizeToggle', () => {
    if (!mainWindow) return false;
    if (mainWindow.isMaximized()) mainWindow.unmaximize();
    else mainWindow.maximize();
    return mainWindow.isMaximized();
  });
  ipcMain.handle('window:close', () => mainWindow?.close());
  ipcMain.handle('window:isMaximized', () => Boolean(mainWindow?.isMaximized()));
  ipcMain.handle('app:version', () => app.getVersion());
  ipcMain.handle('shell:openExternal', async (_e, url: string) => {
    if (url.startsWith('http://') || url.startsWith('https://')) {
      await shell.openExternal(url);
    }
  });
  ipcMain.handle('dialog:pickFolder', async (_e, title?: string) => {
    if (!mainWindow) return { canceled: true, path: '' };
    if (mainWindow.isMinimized()) mainWindow.restore();
    mainWindow.focus();
    const res = await dialog.showOpenDialog(mainWindow, {
      title: title || 'Select Folder',
      properties: ['openDirectory'],
    });
    return {
      canceled: res.canceled || res.filePaths.length === 0,
      path: res.filePaths[0] || '',
    };
  });

  try {
    const devUrl = process.env.VITE_DEV_SERVER_URL;
    const backendUrl = await bootBackend(userDataDir);
    createWindow(devUrl || backendUrl);
  } catch (err: any) {
    if (!quitting) {
      dialog.showErrorBox('ComfiO Studio OS — Startup Error', String(err?.message || err));
      app.quit();
    }
  }
});
