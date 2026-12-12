// 纸团 · 桌面外壳（Electron）
// 只做三件事：开一个透明置顶窗口、拉起 Python 大脑、把鼠标穿透/拖拽接好。

const { app, BrowserWindow, ipcMain, screen, shell, Menu } = require("electron");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");

// 打包后：代码在 app.asar 里（只读），界面和 spirit.exe 在 resources/ 下，
// 而配置、状态、日志得写进用户目录 —— 装到 Program Files 里是没写权限的。
const ROOT = app.isPackaged ? process.resourcesPath : path.join(__dirname, "..");
const DATA = app.isPackaged ? app.getPath("userData") : ROOT;
const CONFIG_PATH = path.join(DATA, "config.json");
const LOG_DIR = path.join(DATA, "logs");

function readConfig() {
  try {
    return JSON.parse(fs.readFileSync(CONFIG_PATH, "utf8"));
  } catch (_) {
    return {};
  }
}

const cfg = readConfig();
const PORT = (cfg.bridge && cfg.bridge.port) || 8931;

function petName() {
  const sp = readConfig().spirit || {};
  return String(sp.name || "").trim() || "纸团";
}

// 窗口贴着当前可见内容，右下角为锚点：不挡桌面，也不需要系统级穿透
// 立绘是竖构图（约 1:2.1），窗口按「宠物高度」推算：
// 宠物显示高度 300×scale，气泡/面板挂在它上方，所以窗口只随高度增长。
const PET_BASE = 300;

function calcSizes(scale) {
  const s = scale > 0 ? scale : 1;
  const petH = Math.round(PET_BASE * s);
  return {
    idle: { w: Math.round(150 * s) + 18, h: petH + 12 },
    bubble: { w: 364, h: petH + 144 },
    panel: { w: 364, h: petH + 340 },
  };
}
let SCALE = (cfg.spirit && cfg.spirit.scale) || 1;
let SIZES = calcSizes(SCALE);
let fitState = "idle";

let win = null;
let settingsWin = null;
let watchWin = null;
let backend = null;

function pythonCommand() {
  const packed = path.join(ROOT, "spirit.exe");
  if (fs.existsSync(packed)) return { cmd: packed, args: [] };
  const venv = path.join(ROOT, ".venv", "Scripts", "pythonw.exe");
  if (fs.existsSync(venv)) return { cmd: venv, args: [path.join(ROOT, "spirit.py")] };
  return { cmd: "python", args: [path.join(ROOT, "spirit.py")] };
}

function startBackend() {
  if (process.argv.includes("--no-backend")) return;
  const { cmd, args } = pythonCommand();
  if (process.argv.includes("--demo")) args.push("--demo");
  backend = spawn(cmd, args, {
    cwd: DATA,
    windowsHide: true,
    stdio: "ignore",
    // Python 那边靠这个知道 config.json / state.json 该落到哪儿
    env: { ...process.env, SPIRIT_HOME: DATA },
  });
  backend.on("error", (err) => console.error("后端启动失败", err));
}

function stopBackend() {
  if (!backend) return;
  try {
    backend.kill();
  } catch (_) {}
  backend = null;
}

function waitForBackend(tries = 40, done = () => {}) {
  const req = http.get({ host: "127.0.0.1", port: PORT, path: "/health", timeout: 800 }, (res) => {
    res.resume();
    done();
  });
  req.on("error", () => {
    if (tries <= 0) return done();
    setTimeout(() => waitForBackend(tries - 1, done), 300);
  });
  req.on("timeout", () => req.destroy());
}

function applyFit(state, animate = false) {
  if (!win || win.isDestroyed()) return;
  const base = SIZES[state] || SIZES.idle;
  const area = screen.getPrimaryDisplay().workArea;
  const size = {
    w: Math.min(base.w, area.width),
    h: Math.min(base.h, area.height - 4),
  };
  fitState = state;
  const b = win.getBounds();
  const right = b.x + b.width;
  const bottom = b.y + b.height;
  const x = right - size.w;
  const y = bottom - size.h;
  if (b.width === size.w && b.height === size.h && b.x === x && b.y === y) return;
  win.setBounds({ x, y, width: size.w, height: size.h }, animate);
}

function applyFitPx(w, h) {
  if (!win || win.isDestroyed()) return;
  const area = screen.getPrimaryDisplay().workArea;
  const width = Math.max(SIZES.idle.w, Math.min(Math.round(w), area.width));
  const height = Math.max(SIZES.idle.h, Math.min(Math.round(h), area.height));
  const b = win.getBounds();
  if (b.width === width && b.height === height) return;
  // 右下角是锚点：只有左/上边界动，精灵不会跳
  win.setBounds({ x: b.x + b.width - width, y: b.y + b.height - height, width, height });
}

function createWindow() {
  const area = screen.getPrimaryDisplay().workArea;
  const x = area.x + area.width - SIZES.idle.w - 16;
  const y = area.y + area.height - SIZES.idle.h - 8;

  win = new BrowserWindow({
    width: SIZES.idle.w,
    height: SIZES.idle.h,
    x,
    y,
    transparent: true,
    frame: false,
    resizable: false,
    movable: true,
    skipTaskbar: true,
    hasShadow: false,
    backgroundColor: "#00000000",
    alwaysOnTop: true,
    focusable: true,
    show: false,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      backgroundThrottling: false,
    },
  });

  win.setAlwaysOnTop(true, "screen-saver");
  win.loadFile(path.join(ROOT, "ui", "index.html"), { query: { port: String(PORT) } });

  const consoleFile = path.join(LOG_DIR, "console.log");
  const dump = (line) => {
    try {
      fs.appendFileSync(consoleFile, `${new Date().toISOString()} ${line}\n`);
    } catch (_) {}
  };
  win.webContents.on("console-message", (_e, level, message, line, source) => {
    dump(`[${level}] ${message} (${source}:${line})`);
  });
  win.webContents.on("preload-error", (_e, p, err) => dump(`preload-error ${p} ${err}`));
  win.webContents.on("did-fail-load", (_e, code, desc, url) => dump(`did-fail-load ${code} ${desc} ${url}`));
  win.webContents.on("did-finish-load", () => dump("did-finish-load"));

  win.once("ready-to-show", () => win.show());

  // 窗口始终可点，尺寸随 UI 收放（见 applyFit）
  win.on("closed", () => {
    win = null;
  });
}

ipcMain.handle("win:pos", () => (win ? win.getBounds() : { x: 0, y: 0 }));
ipcMain.handle("win:move", (_e, x, y) => {
  if (!win) return;
  const b = win.getBounds();
  win.setBounds({ x: Math.round(x), y: Math.round(y), width: b.width, height: b.height });
});
ipcMain.handle("win:ignore", (_e, ignore) => {
  if (win) win.setIgnoreMouseEvents(!!ignore, { forward: false });
});

// 前端按需收放窗口：idle（只有精灵）/ bubble（带气泡）/ panel（面板、菜单）
ipcMain.handle("win:fit", (_e, state) => {
  applyFit(state);
});
ipcMain.handle("win:fitpx", (_e, w, h) => {
  applyFitPx(w, h);
});
ipcMain.handle("ui:metrics", () => ({
  scale: SCALE,
  petH: SIZES.idle.h - 12,
  idle: SIZES.idle,
}));

// 设置面板里拖动「个头大小」时即时生效；取消则回滚到配置文件里的值
function applyScale(scale) {
  const s = Number(scale);
  if (!Number.isFinite(s)) return SCALE;
  SCALE = Math.min(1.25, Math.max(0.7, Math.round(s * 100) / 100));
  SIZES = calcSizes(SCALE);
  applyFit(fitState);
  if (win && !win.isDestroyed()) win.webContents.send("ui:metrics-changed");
  return SCALE;
}

ipcMain.handle("ui:preview-scale", (_e, scale) => applyScale(scale));
ipcMain.handle("ui:restore-scale", () => applyScale((readConfig().spirit || {}).scale || 1));
ipcMain.handle("sys:open", (_e, url) => {
  if (url) shell.openExternal(url);
});
ipcMain.handle("sys:folder", () => shell.openPath(DATA));
ipcMain.handle("sys:quit", () => {
  app.quit();
});
ipcMain.handle("sys:top", (_e, on) => {
  if (win) win.setAlwaysOnTop(!!on, "screen-saver");
});

/* ---------------- 设置面板 ---------------- */

function deepMerge(base, patch) {
  const out = { ...(base || {}) };
  for (const [k, v] of Object.entries(patch || {})) {
    if (v && typeof v === "object" && !Array.isArray(v) && out[k] && typeof out[k] === "object" && !Array.isArray(out[k])) {
      out[k] = deepMerge(out[k], v);
    } else {
      out[k] = v;
    }
  }
  return out;
}

function bridgePost(pathname, payload, timeout = 20000) {
  return new Promise((resolve) => {
    const body = Buffer.from(JSON.stringify(payload || {}), "utf8");
    const req = http.request(
      {
        host: "127.0.0.1",
        port: PORT,
        path: pathname,
        method: "POST",
        timeout,
        headers: { "Content-Type": "application/json", "Content-Length": body.length },
      },
      (res) => {
        let raw = "";
        res.setEncoding("utf8");
        res.on("data", (c) => (raw += c));
        res.on("end", () => {
          try {
            resolve(JSON.parse(raw || "{}"));
          } catch (_) {
            resolve({ ok: false, error: "返回内容无法解析" });
          }
        });
      }
    );
    req.on("error", (err) => resolve({ ok: false, error: `后台没响应：${err.message}` }));
    req.on("timeout", () => {
      req.destroy();
      resolve({ ok: false, error: "后台超时" });
    });
    req.write(body);
    req.end();
  });
}

async function openSettings() {
  if (settingsWin && !settingsWin.isDestroyed()) {
    settingsWin.show();
    settingsWin.focus();
    return;
  }
  // 桌宠一直置顶会盖住设置窗口，先把它降下来
  if (win) win.setAlwaysOnTop(false);

  settingsWin = new BrowserWindow({
    width: 780,
    height: 900,
    minWidth: 620,
    minHeight: 520,
    title: `${petName()} · 设置`,
    backgroundColor: "#f4f1e8",
    autoHideMenuBar: true,
    show: false,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  settingsWin.loadFile(path.join(ROOT, "ui", "settings.html"), { query: { port: String(PORT) } });
  settingsWin.once("ready-to-show", () => settingsWin.show());
  settingsWin.on("closed", () => {
    settingsWin = null;
    if (win) win.setAlwaysOnTop(true, "screen-saver");
  });
}

async function openWatch() {
  if (watchWin && !watchWin.isDestroyed()) {
    watchWin.show();
    watchWin.focus();
    return;
  }
  if (win) win.setAlwaysOnTop(false);

  watchWin = new BrowserWindow({
    width: 470,
    height: 680,
    minWidth: 380,
    minHeight: 420,
    title: `${petName()} · 今天的追踪`,
    backgroundColor: "#f4f1e8",
    autoHideMenuBar: true,
    show: false,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  watchWin.loadFile(path.join(ROOT, "ui", "watch.html"), { query: { port: String(PORT) } });
  watchWin.once("ready-to-show", () => watchWin.show());
  watchWin.on("closed", () => {
    watchWin = null;
    if (win) win.setAlwaysOnTop(true, "screen-saver");
  });
}

ipcMain.handle("watch:open", () => openWatch());

ipcMain.handle("settings:open", () => openSettings());
ipcMain.handle("settings:close", () => {
  if (settingsWin) settingsWin.close();
});
ipcMain.handle("config:get", () => readConfig());
ipcMain.handle("config:save", async (_e, patch) => {
  try {
    const next = deepMerge(readConfig(), patch || {});
    fs.writeFileSync(CONFIG_PATH, JSON.stringify(next, null, 2), "utf8");

    const newScale = Number((next.spirit && next.spirit.scale) || 1);
    if (newScale > 0 && newScale !== SCALE) {
      SCALE = newScale;
      SIZES = calcSizes(SCALE);
      applyFit(fitState);
    }
    if (win && !win.isDestroyed()) win.webContents.send("ui:metrics-changed");

    const reload = await bridgePost("/control", { action: "reload" }, 8000);
    const diag = await bridgePost("/control", { action: "doctor" });
    return { ok: true, reload, diag };
  } catch (err) {
    return { ok: false, error: String(err && err.message ? err.message : err) };
  }
});
ipcMain.handle("config:test", () => bridgePost("/control", { action: "doctor" }));

// 账号登录：密码交给后端存（走 Windows 的 DPAPI，落盘只有密文）
ipcMain.handle("account:login", async (_e, form) => {
  const payload = { action: "login", ...(form || {}) };
  const res = await bridgePost("/control", payload, 20000);
  if (res && res.ok && settingsWin && !settingsWin.isDestroyed()) {
    settingsWin.webContents.send("account:changed", res);
  }
  if (win && !win.isDestroyed()) win.webContents.send("account:changed", res);
  return res;
});
ipcMain.handle("account:send-code", (_e, form) =>
  bridgePost("/control", { action: "send_code", ...(form || {}) }, 20000)
);
ipcMain.handle("account:logout", async () => {
  const res = await bridgePost("/control", { action: "logout" });
  if (settingsWin && !settingsWin.isDestroyed()) settingsWin.webContents.send("account:changed", res);
  return res;
});

ipcMain.on("renderer:log", (_e, msg) => {
  try {
    fs.appendFileSync(path.join(LOG_DIR, "renderer.log"), `${new Date().toISOString()} ${msg}\n`);
  } catch (_) {}
});

app.whenReady().then(() => {
  startBackend();
  waitForBackend(40, () => {});
  createWindow();
  Menu.setApplicationMenu(null);
  // 纸团.exe --settings 可直接打开设置（也方便给用户建快捷方式）
  if (process.argv.includes("--settings")) setTimeout(openSettings, 1200);
  if (process.argv.includes("--watch")) setTimeout(openWatch, 1200);
});

app.on("window-all-closed", () => {
  stopBackend();
  app.quit();
});

app.on("before-quit", stopBackend);