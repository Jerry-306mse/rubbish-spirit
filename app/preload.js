const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("native", {
  pos: () => ipcRenderer.invoke("win:pos"),
  move: (x, y) => ipcRenderer.invoke("win:move", x, y),
  ignoreMouse: (ignore) => ipcRenderer.invoke("win:ignore", ignore),
  fit: (state) => ipcRenderer.invoke("win:fit", state),
  fitPx: (w, h) => ipcRenderer.invoke("win:fitpx", w, h),
  openUrl: (url) => ipcRenderer.invoke("sys:open", url),
  openFolder: () => ipcRenderer.invoke("sys:folder"),
  quit: () => ipcRenderer.invoke("sys:quit"),
  setOnTop: (on) => ipcRenderer.invoke("sys:top", on),
  log: (msg) => ipcRenderer.send("renderer:log", String(msg)),

  // 尺寸：宠物多高、窗口多大，由主进程说了算
  metrics: () => ipcRenderer.invoke("ui:metrics"),
  onMetrics: (fn) => ipcRenderer.on("ui:metrics-changed", () => fn()),

  // 设置面板
  openSettings: () => ipcRenderer.invoke("settings:open"),
  openWatch: () => ipcRenderer.invoke("watch:open"),
  closeSettings: () => ipcRenderer.invoke("settings:close"),
  getConfig: () => ipcRenderer.invoke("config:get"),
  saveConfig: (patch) => ipcRenderer.invoke("config:save", patch),
  testConfig: () => ipcRenderer.invoke("config:test"),
  loginAccount: (form) => ipcRenderer.invoke("account:login", form),
  sendEmailCode: (form) => ipcRenderer.invoke("account:send-code", form),
  logoutAccount: () => ipcRenderer.invoke("account:logout"),
  onAccount: (fn) => ipcRenderer.on("account:changed", (_e, res) => fn(res)),
  previewScale: (scale) => ipcRenderer.invoke("ui:preview-scale", scale),
  restoreScale: () => ipcRenderer.invoke("ui:restore-scale"),
});