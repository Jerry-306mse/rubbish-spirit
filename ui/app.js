/* 纸团桌宠前端（Electron 外壳）
   数据来自本地 Python 大脑：http://127.0.0.1:<port>/state
   这个文件只做呈现和交互，不含业务逻辑。 */

const MOODS = {
  idle: "../assets/idle.png",
  excited: "../assets/excited.png",
  think: "../assets/think.png",
  sleepy: "../assets/sleepy.png",
};

const $ = (id) => document.getElementById(id);
const bubble = $("bubble");
const bubbleText = $("bubble-text");
const bubbleTag = $("bubble-tag");
const bubbleTime = $("bubble-time");
const pet = $("pet");
const sprite = $("sprite");
const badge = $("badge");
const panel = $("panel");
const panelList = $("panel-list");
const panelStatus = $("panel-status");
const menu = $("menu");

const PORT = new URLSearchParams(location.search).get("port") || "8931";
const BASE = `http://127.0.0.1:${PORT}`;
const BUBBLE_MS = 9000;

const log = (msg) => { try { console.log(msg); window.native && window.native.log(msg); } catch (_) {} };
window.addEventListener("error", (e) => log(`error: ${e.message} @${e.filename}:${e.lineno}`));
window.addEventListener("unhandledrejection", (e) => log(`reject: ${e.reason}`));

const host = window.native || null;
let state = { unread: 0, events: [], logged_in: false, muted: false, ai: false, site: "" };
let queue = [];
let lastSeq = null;
let speaking = false;
let currentEvent = null;
let muted = false;
let moodTimer = null;
let currentName = "纸团";

/* ---------------- 尺寸 / 名字 ---------------- */
function petHeight() {
  const v = parseFloat(
    getComputedStyle(document.documentElement).getPropertyValue("--pet-h")
  );
  return Number.isFinite(v) && v > 0 ? v : 300;
}

async function syncMetrics() {
  if (!host || !host.metrics) return;
  try {
    const m = await host.metrics();
    if (m && m.petH) {
      document.documentElement.style.setProperty("--pet-h", m.petH + "px");
    }
  } catch (_) {}
}

function applyName(name) {
  const nm = String(name || "").trim() || "纸团";
  if (nm === currentName) return;
  currentName = nm;
  const quit = menu.querySelector('[data-act="quit"]');
  if (quit) quit.textContent = `让${nm}去休息`;
  const img = document.getElementById("sprite");
  if (img) img.alt = nm + "小精灵";
  document.title = nm;
}

Object.values(MOODS).forEach((src) => { const i = new Image(); i.src = src; });

/* ---------------- 与大脑通信 ---------------- */
async function control(action, extra = {}) {
  try {
    const res = await fetch(`${BASE}/control`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ action, ...extra }),
    });
    const data = await res.json();
    applyState(data);
  } catch (err) {
    setStatus("后端没响应");
  }
}

async function poll() {
  try {
    const res = await fetch(`${BASE}/state`, { cache: "no-store" });
    const data = await res.json();
    applyState(data);
  } catch (err) {
    log(`poll fail ${err}`);
    setStatus(`正在连接${currentName}…`);
  }
}

function applyState(s) {
  if (!s || typeof s !== "object") return;
  state = Object.assign(state, s);
  applyName(s.name);
  setUnread(s.unread || 0);
  renderList();
  renderStatus();

  paintWatchEntry(s.watch);

  const pending = Array.isArray(s.pending) ? s.pending : [];
  if (lastSeq === null) {
    lastSeq = s.seq || 0;
    if (pending.length) queue.push(pending[pending.length - 1]);
  } else {
    pending.forEach((ev) => {
      if ((ev.seq || 0) > lastSeq) {
        queue.push(ev);
        lastSeq = Math.max(lastSeq, ev.seq || 0);
      }
    });
  }
  pump();
}

function paintWatchEntry(report) {
  const sub = document.getElementById("watch-sub");
  if (!sub) return;
  const r = report || {};
  const n =
    (r.papers || []).length +
    (r.authors || []).length +
    (r.stocks || []).length +
    (r.news || []).length +
    (r.links || []).length;
  if (!r.date) {
    sub.textContent = "还没去转 · 点我看详情";
  } else if (!n) {
    sub.textContent = `${r.time || ""} 转过一圈，没新东西`;
  } else {
    const bits = [];
    const p = (r.papers || []).length;
    const a = (r.authors || []).length;
    const s = (r.stocks || []).length;
    const w = (r.news || []).length;
    const l = (r.links || []).length;
    if (p) bits.push(`论文 ${p}`);
    if (a) bits.push(`作者 ${a}`);
    if (s) bits.push(`行情 ${s}`);
    if (w) bits.push(`资讯 ${w}`);
    if (l) bits.push(`主页 ${l}`);
    sub.textContent = `${r.time || ""} · ${bits.join(" · ")}`;
  }
}

function renderStatus() {
  const bits = [];
  bits.push(state.logged_in ? "已连接 Rubbish" : "未登录：右键 → 设置… 填 Cookie");
  if (state.demo) bits.push("演示数据");
  if (state.ai) bits.push("AI 已开");
  if (state.muted) bits.push("安静中");
  if (state.updated_at) bits.push("更新于 " + state.updated_at.slice(11, 16));
  panelStatus.textContent = bits.join(" · ");
}

function setStatus(text) {
  panelStatus.textContent = text;
}

/* ---------------- 气泡 ---------------- */
function show(event) {
  currentEvent = event;
  if (host && host.fit) host.fit("bubble");
  bubbleTag.textContent = event.label || "通知";
  bubbleTag.style.color = event.accent || "#003f27";
  bubbleText.textContent = event.text || "";
  bubbleTime.textContent = event.time || "";
  bubble.classList.add("show");
  syncFit();
  // 先抖一下再开口：兴奋的事跳，别的事一边说一边晃
  if (event.mood === "excited") act("wiggle", 750);
  else act("talk", 1850);
  setMood(event.mood || "idle", 5200);
}

function hideBubble() {
  bubble.classList.remove("show");
  syncFit();
}

function setMood(mood, holdMs) {
  const m = MOODS[mood] ? mood : "idle";
  sprite.src = MOODS[m];
  pet.dataset.mood = m;
  clearTimeout(moodTimer);
  if (m !== "idle") {
    moodTimer = setTimeout(() => {
      sprite.src = MOODS.idle;
      pet.dataset.mood = "idle";
    }, holdMs || 5000);
  }
}

/* ---- 小动作：说话、被戳、扭头、伸懒腰、落地 ---- */
let actTimer = null;
function act(name, ms = 1100) {
  if (!pet || !name) return;
  pet.dataset.act = "";
  // 强制重排，同一个动作连播两次也能重新触发
  void sprite.offsetWidth;
  pet.dataset.act = name;
  clearTimeout(actTimer);
  actTimer = setTimeout(() => { pet.dataset.act = ""; }, ms);
}

// 没人理它的时候，自己动一动
function scheduleMicroAct() {
  const wait = 15000 + Math.random() * 25000;
  setTimeout(() => {
    const quiet =
      !speaking &&
      !drag &&
      !panel.classList.contains("show") &&
      !menu.classList.contains("show") &&
      !bubble.classList.contains("show");
    if (quiet) {
      const pool = ["look", "look", "stretch", "look", "wiggle"];
      act(pool[Math.floor(Math.random() * pool.length)], 1300);
    }
    scheduleMicroAct();
  }, wait);
}

// 深夜里它会困
function maybeDoze() {
  const h = new Date().getHours();
  const night = h >= 23 || h < 7;
  if (night && !speaking && !panel.classList.contains("show")) setMood("sleepy", 180000);
}

function setUnread(n) {
  badge.textContent = n > 99 ? "99+" : String(n);
  badge.classList.toggle("on", n > 0);
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function pump() {
  if (speaking) return;
  const ev = queue.shift();
  if (!ev) return;
  speaking = true;
  show(ev);
  await sleep(BUBBLE_MS);
  hideBubble();
  await sleep(600);
  speaking = false;
  pump();
}

/* ---------------- 通知中心 ---------------- */
function renderList() {
  panelList.innerHTML = "";
  const events = state.events || [];
  if (!events.length) {
    const empty = document.createElement("div");
    empty.className = "row empty";
    empty.textContent = state.logged_in
      ? `暂时没有新消息，${currentName}在打盹。`
      : "还差一步：右键我 → 设置…，把浏览器 Cookie 粘进去。";
    panelList.appendChild(empty);
    return;
  }
  events.slice(0, 20).forEach((ev) => panelList.appendChild(renderRow(ev)));
}

function renderRow(ev) {
  const row = document.createElement("div");
  row.className = "row hit";

  const dot = document.createElement("div");
  dot.className = "dot";
  dot.style.background = ev.accent || "#003f27";

  const body = document.createElement("div");
  body.className = "body";

  const text = document.createElement("div");
  text.className = "text";
  text.textContent = ev.text || ev.title || "";

  const meta = document.createElement("div");
  meta.className = "meta";
  meta.textContent = [ev.label, ev.time].filter(Boolean).join(" · ");

  body.appendChild(text);
  body.appendChild(meta);
  row.appendChild(dot);
  row.appendChild(body);

  if (ev.url) {
    row.addEventListener("click", (e) => {
      e.stopPropagation();
      openUrl(ev.url);
    });
  }
  return row;
}

function togglePanel(force) {
  const open = typeof force === "boolean" ? force : !panel.classList.contains("show");
  if (open) menu.classList.remove("show");   // 菜单和通知中心别叠在一起
  if (host && host.fit) host.fit(open ? "panel" : "idle");
  panel.classList.toggle("show", open);
  if (open) hideBubble();
  syncFit();
}

function closeAll() {
  panel.classList.remove("show");
  menu.classList.remove("show");
  syncFit();
}

function openUrl(url) {
  if (!url) return;
  if (host) host.openUrl(url);
  else window.open(url, "_blank");
}

/* ---------------- 右键菜单 ---------------- */
// 刚用 pointerdown 收过一次菜单的时间点：用来吞掉紧随其后的 contextmenu，
// 否则「按下时收起来」会立刻被「松开后派发的 contextmenu」又打开，看起来就像关不掉。
let menuClosedAt = 0;

function onContextMenu(e) {
  e.preventDefault();
  if (Date.now() - menuClosedAt < 400) {
    menuClosedAt = 0;
    return;
  }
  // 菜单开着的时候再点右键，就当再按一次开关，收起来
  if (menu.classList.contains("show")) {
    closeAll();
    return;
  }
  panel.classList.remove("show");
  // 窗口会从「只有精灵」撑到「panel」大小，右边缘固定：用距右/下的距离换算菜单位置
  const rightGap = window.innerWidth - e.clientX;
  const bottomGap = window.innerHeight - e.clientY;
  if (host && host.fit) host.fit("panel");
  menu.classList.add("show");
  // 菜单贴在精灵上方，别挡住它的脸；上方空间不够时退回光标处展开。
  const place = () => {
    const rect = menu.getBoundingClientRect();
    const pr = pet.getBoundingClientRect();
    const left = pr.right - rect.width;
    menu.style.left =
      Math.max(6, Math.min(left, window.innerWidth - rect.width - 6)) + "px";
    let top = pr.top - rect.height - 10;
    if (top < 6) {
      top = Math.min(window.innerHeight - rect.height - 6, pr.bottom - rect.height - 30);
    }
    menu.style.top = Math.max(6, top) + "px";
  };
  place();
  requestAnimationFrame(place);
  setTimeout(place, 90);
  menu.querySelector('[data-act="mute"]').textContent = muted ? "恢复播报" : "安静 1 小时";
  syncFit();
}

function onMenuClick(e) {
  const btn = e.target.closest("button[data-act]");
  if (!btn) return;
  const act = btn.dataset.act;
  menu.classList.remove("show");
  syncFit();
  if (act === "settings") return host ? host.openSettings() : null;
  if (act === "site") return openUrl(state.site || "https://rubbish.argjiemi.cn");
  if (act === "track") return host.openWatch ? host.openWatch() : null;
  if (act === "watch") {
    control("watch");
    setStatus("出去转一圈，一会儿回来。");
    try {
      fetch(`${BASE}/push`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          title: "出去转一圈",
          text: "我去翻翻论文、行情和新闻，回来跟你说。",
        }),
      });
    } catch (_) {}
    return;
  }
  if (act === "panel") return togglePanel(true);
  if (act === "digest") return control("digest");
  if (act === "refresh") return control("refresh");
  if (act === "folder") return host ? host.openFolder() : null;
  if (act === "mute") {
    muted = !muted;
    return control("mute", { value: muted });
  }
  if (act === "quit") return host ? host.quit() : null;
}

/* ---------------- 拖拽 / 点击 / 鼠标穿透 ---------------- */
let drag = null;
let raf = 0;
let target = null;

function onPointerDown(e) {
  // 右键：菜单开着就先收。不等 contextmenu——窗口失焦时第一下右键常常只负责激活窗口，
  // contextmenu 会被吞掉，菜单就挂在那儿了。这里按下即收，随后的 contextmenu 见 menuClosedAt 被忽略。
  if (e.button === 2) {
    if (menu.classList.contains("show") || panel.classList.contains("show")) {
      closeAll();
      menuClosedAt = Date.now();
    }
    return;
  }
  if (e.target.closest(".menu") || e.target.closest(".panel") || e.target.tagName === "BUTTON") return;

  // 别等 IPC：窗口正在缩放的时候 pos() 要一两百毫秒，等它连轻点都吞掉。
  // 先用浏览器给的窗口坐标垫着，等 pos() 回来再校正。
  drag = { sx: e.screenX, sy: e.screenY, ox: window.screenX, oy: window.screenY, moved: false, target: e.target };
  if (host && host.pos) {
    Promise.resolve(host.pos())
      .then((o) => {
        if (drag && o && typeof o.x === "number" && typeof o.y === "number") {
          drag.ox = o.x;
          drag.oy = o.y;
        }
      })
      .catch(() => {});
  }

  const move = (ev) => {
    if (!drag) return;
    const dx = ev.screenX - drag.sx;
    const dy = ev.screenY - drag.sy;
    if (!drag.moved && Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
    if (!drag.moved) return;
    // 拎着走的时候身子跟着歪一点，松手再回正
    pet.dataset.drag = "1";
    const deg = Math.max(-7, Math.min(7, dx * 0.1));
    sprite.style.transform = `rotate(${deg}deg)`;
    target = { x: drag.ox + dx, y: drag.oy + dy };
    if (!raf) {
      raf = requestAnimationFrame(() => {
        raf = 0;
        if (target && host) host.move(target.x, target.y);
      });
    }
  };

  const up = () => {
    document.removeEventListener("pointermove", move);
    document.removeEventListener("pointerup", up);
    const moved = drag && drag.moved;
    const el = drag && drag.target;
    drag = null;
    delete pet.dataset.drag;
    sprite.style.transform = "";
    if (moved) act("land", 500);
    syncFit();
    if (moved) return;
    if (el && el.closest("#bubble") && currentEvent && currentEvent.url) {
      openUrl(currentEvent.url);
      hideBubble();
    } else if (el && el.closest("#pet")) {
      // 菜单/面板开着时点精灵，先把它们收掉，别顺手又开个新的
      if (menu.classList.contains("show") || panel.classList.contains("show")) {
        closeAll();
        return;
      }
      act("poke", 660);
      togglePanel();
    } else {
      closeAll();
    }
  };

  document.addEventListener("pointermove", move);
  document.addEventListener("pointerup", up);
}

/* 窗口贴着内容收放（右下角锚点），透明区域不挡桌面 */
function syncFit() {
  if (!host || !host.fit) return;
  if (drag && drag.moved) return;
  // 通知中心的高度随条目数变化：按真实内容要尺寸，避免留出一片透明死区挡住桌面
  if (panel.classList.contains("show") && host.fitPx) {
    const h = panel.getBoundingClientRect().height;
    host.fitPx(364, Math.ceil(petHeight() + 14 + h + 8));
    return;
  }
  let state = "idle";
  if (menu.classList.contains("show") || panel.classList.contains("show")) state = "panel";
  else if (bubble.classList.contains("show")) state = "bubble";
  host.fit(state);
}

/* ---------------- 启动 ---------------- */
document.addEventListener("DOMContentLoaded", () => {
  document.addEventListener("pointerdown", onPointerDown);
  document.addEventListener("contextmenu", onContextMenu);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeAll(); });
  // 焦点跑掉（点了设置、浏览器、别的窗口）时没必要让菜单挂在那儿
  window.addEventListener("blur", () => {
    if (menu.classList.contains("show")) closeAll();
  });
  $("btn-refresh").addEventListener("click", () => control("refresh"));
  $("btn-digest").addEventListener("click", () => control("digest"));
  const entry = document.getElementById("panel-watch");
  if (entry) {
    entry.addEventListener("click", (e) => {
      e.stopPropagation();
      host.openWatch && host.openWatch();
    });
  }
  menu.addEventListener("click", onMenuClick);

  syncMetrics().then(() => {
    syncFit();
  });
  if (host && host.onMetrics) {
    host.onMetrics(() => {
      syncMetrics().then(() => {
    syncFit();
  });
    });
  }
  poll();
  setInterval(poll, 2500);
  scheduleMicroAct();
  maybeDoze();
  setInterval(maybeDoze, 60000);
});