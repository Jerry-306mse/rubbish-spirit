const host = window.native || null;
const $ = (id) => document.getElementById(id);

function num(id, fallback) {
  const v = parseInt($(id).value, 10);
  return Number.isFinite(v) && v > 0 ? v : fallback;
}

function numf(id, fallback) {
  const v = parseFloat($(id).value);
  return Number.isFinite(v) && v > 0 ? v : fallback;
}

function cleanCookie(raw) {
  let s = String(raw || "").trim();
  if (/^cookie:/i.test(s)) s = s.slice(7).trim();
  s = s
    .replace(/：/g, ":")
    .replace(/；/g, ";")
    .replace(/＝/g, "=")
    .replace(/，/g, ",")
    .replace(/\u3000/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  return s;
}

/* ---------------- 看板 ---------------- */
// 期刊和关键词算一组（论文），作者自己一组，剩下各管各的
const boards = {
  journals: [],
  keywords: [],
  authors: [], // { q, affil }
  stocks: [],
  news: [],
  links: [],
};

const JOURNAL_CHOICES = [
  "arXiv",
  "Nature",
  "Science",
  "Cell",
  "Nature Energy",
  "Nature Materials",
  "Nature Nanotechnology",
  "Nature Communications",
  "PNAS",
  "JACS",
  "Advanced Materials",
];

const BOARD_EL = {
  journals: "journal-chips",
  keywords: "keywords-board",
  authors: "authors-board",
  stocks: "stocks-board",
  news: "news-board",
  links: "links-board",
};

const BOARD_INPUT = {
  journals: "journals-input",
  keywords: "keywords-input",
  authors: "authors-input",
  stocks: "stocks-input",
  news: "news-input",
  links: "links-input",
};

const ADD_HINT = {
  journals: "这本刊我暂时认不出，名字写全一点，或者直接给 ISSN。",
  keywords: "先写个词，我再盯。",
  authors: "姓名后面跟个单位，写成「颜宁@清华大学」这样最准。",
  stocks: "股票代码或名字都行。",
  news: "先给一个词。",
  links: "要粘完整的主页地址，http 开头那种。",
};

const ORCID_RE = /^\d{4}-\d{4}-\d{4}-\d{3}[\dXx]$/;

function authorFrom(raw) {
  const text = String(raw || "").trim();
  const at = text.match(/^(.+?)\s*[@＠]\s*(.+)$/);
  if (at && !/^https?:/i.test(text)) {
    return { q: at[1].trim(), affil: at[2].trim() };
  }
  return { q: text, affil: "" };
}

function authorLabel(a) {
  // 看板上一律「姓名（单位）」，跟论文里署名一个样子，扫一眼就知道是谁
  if (!a.affil) return a.q;
  return `${a.q}（${a.affil}）`;
}

function badInput(input, kind) {
  input.classList.add("bad");
  setTimeout(() => input.classList.remove("bad"), 1400);
  $("foot-hint").textContent = ADD_HINT[kind] || "这条没认出来。";
}

function addItem(kind, raw) {
  const text = String(raw || "").trim();
  if (!text) return false;

  if (kind === "journals") {
    if (boards.journals.includes(text)) return false;
    boards.journals.push(text);
    paintBoard("journals");
    return true;
  }

  if (kind === "authors") {
    const a = authorFrom(text);
    if (!a.q) return false;
    if (ORCID_RE.test(a.q)) a.q = a.q.toUpperCase();
    if (boards.authors.some((x) => x.q.toLowerCase() === a.q.toLowerCase() && x.affil === a.affil)) {
      return false;
    }
    boards.authors.push(a);
    paintBoard("authors");
    return true;
  }

  if (kind === "links") {
    if (!/^https?:\/\/\S+$/i.test(text)) return "bad";
    const url = text.replace(/[?&#].*$/, "");
    if (boards.links.some((x) => x.replace(/[?&#].*$/, "") === url)) return false;
    boards.links.push(text);
    paintBoard("links");
    return true;
  }

  if (boards[kind].includes(text)) return false;
  boards[kind].push(text);
  paintBoard(kind);
  return true;
}

function removeItem(kind, index) {
  boards[kind].splice(index, 1);
  paintBoard(kind);
}

function tagLike(kind, text, index, title) {
  const tag = document.createElement("span");
  tag.className = "tag";
  if (title) {
    tag.classList.add("loose");
    tag.title = title;
  }
  tag.append(document.createTextNode(text));

  const del = document.createElement("button");
  del.type = "button";
  del.className = "tag-del";
  del.title = "删掉";
  del.textContent = "×";
  del.addEventListener("click", () => removeItem(kind, index));
  tag.append(del);
  return tag;
}

function paintChips() {
  const box = $(BOARD_EL.journals);
  if (!box) return;
  box.innerHTML = "";

  JOURNAL_CHOICES.forEach((name) => {
    const label = document.createElement("label");
    label.className = "chip";
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = boards.journals.includes(name);
    cb.addEventListener("change", () => {
      const i = boards.journals.indexOf(name);
      if (cb.checked && i < 0) boards.journals.push(name);
      if (!cb.checked && i >= 0) boards.journals.splice(i, 1);
      paintChips();
    });
    label.append(cb, document.createTextNode(name));
    box.append(label);
  });

  // 自己加的、不在预设里的刊，也放一排可删的小标签
  boards.journals
    .filter((x) => !JOURNAL_CHOICES.includes(x))
    .forEach((name) => {
      const i = boards.journals.indexOf(name);
      box.append(tagLike("journals", name, i));
    });
}

function paintBoard(kind) {
  if (kind === "journals") {
    paintChips();
    return;
  }
  const box = $(BOARD_EL[kind]);
  if (!box) return;
  box.innerHTML = "";

  const items = boards[kind];
  if (!items.length) {
    const empty = document.createElement("span");
    empty.className = "board-empty";
    empty.textContent =
      kind === "keywords"
        ? "还没填词，我先不翻论文"
        : kind === "authors"
          ? "还没盯人"
          : kind === "stocks"
            ? "还没盯股票"
            : kind === "news"
              ? "还没盯资讯"
              : "还没粘主页";
    box.append(empty);
    return;
  }

  items.forEach((item, i) => {
    if (kind === "authors") {
      const loose = !item.affil && !ORCID_RE.test(item.q);
      box.append(
        tagLike(
          kind,
          authorLabel(item),
          i,
          loose ? "没写单位，遇到同名的人可能会认错——建议改成「姓名@单位」" : ""
        )
      );
      return;
    }
    box.append(tagLike(kind, item, i));
  });
}

function commitInput(kind) {
  const input = $(BOARD_INPUT[kind]);
  if (!input) return;
  const res = addItem(kind, input.value);
  if (res === "bad") {
    badInput(input, kind);
    input.focus();
    return;
  }
  if (res) {
    input.value = "";
    $("foot-hint").textContent = "记下了，还没保存。";
  }
  input.focus();
}

function paintAllBoards() {
  Object.keys(BOARD_EL).forEach(paintBoard);
}

/* ---------------- 收集 / 回填 ---------------- */
function collect() {
  return {
    site: {
      cookie: cleanCookie($("cookie").value),
      poll_interval: num("poll", 180),
    },
    spirit: {
      name: ($("pet-name").value || "").trim() || "纸团",
      bubble_seconds: num("bubble-sec", 9),
      quiet_hours: [$("quiet-a").value || "23:30", $("quiet-b").value || "07:30"],
      scale: numf("scale", 1),
    },
    ai: {
      enabled: $("ai-enabled").checked,
      base_url: $("ai-base").value.trim(),
      model: $("ai-model").value.trim(),
      api_key: $("ai-key").value.trim(),
      rewrite_notifications: $("ai-rewrite").checked,
      daily_digest: $("ai-digest").checked,
    },
    feeds: {
      digest_time: $("watch-time").value || "08:00",
      rss: [],
    },
    watch: {
      enabled: true,
      time: $("watch-time").value || "08:00",
      journals: boards.journals.slice(),
      keywords: boards.keywords.slice(),
      authors: boards.authors.map((a) => (a.affil ? { q: a.q, affil: a.affil } : { q: a.q })),
      stocks: boards.stocks.slice(),
      news: boards.news.slice(),
      links: boards.links.slice(),
      // 老字段清空，别让旧配置跟新的打架
      papers: [],
    },
  };
}

function paintResult(el, diag) {
  if (!diag) {
    el.className = "result";
    el.textContent = "";
    return;
  }
  if (diag.ok) {
    el.className = "result ok";
    const who = diag.name ? `：${diag.name}` : "";
    const unread = diag.unread != null ? ` · 未读 ${diag.unread} 条` : "";
    el.textContent = `✓ 已连接${who}${unread}`;
  } else {
    el.className = "result bad";
    el.textContent = `× ${diag.error || "连接失败"}`;
  }
}

function paintStatus(diag) {
  const line = $("status-line");
  if (!diag) {
    line.className = "status";
    line.textContent = "还没登录，第 ① 步里填账号，或者收个验证码。";
    return;
  }
  if (diag.ok) {
    line.className = "status ok";
    line.textContent = `已连接${diag.name ? "：" + diag.name : ""}${diag.level ? " · " + diag.level : ""}`;
  } else {
    line.className = "status bad";
    line.textContent = diag.error || "还没连上";
  }
}

async function load() {
  const cfg = (host ? await host.getConfig() : null) || {};
  const site = cfg.site || {};
  const spirit = cfg.spirit || {};
  const ai = cfg.ai || {};
  const feeds = cfg.feeds || {};
  const watch = cfg.watch || {};

  $("cookie").value = site.cookie || "";
  $("acc-user").value = site.username || "";
  $("acc-email").value = (site.username || "").includes("@") ? site.username : "";
  $("acc-pass").value = "";
  // 存过密码就默认勾着，让人知道本机记着；没存过也默认勾上，省得再想起来去点
  $("acc-remember").checked = true;
  $("btn-logout").classList.toggle("hidden", !(site.token || site.cookie));
  $("poll").value = site.poll_interval || 180;

  $("watch-time").value = watch.time || feeds.digest_time || "08:00";
  $("bubble-sec").value = spirit.bubble_seconds || 9;
  const quiet = Array.isArray(spirit.quiet_hours) ? spirit.quiet_hours : ["23:30", "07:30"];
  $("quiet-a").value = quiet[0] || "23:30";
  $("quiet-b").value = quiet[1] || "07:30";
  $("scale").value = spirit.scale || 1;
  paintScale();

  $("ai-enabled").checked = !!ai.enabled;
  $("ai-base").value = ai.base_url || "";
  $("ai-model").value = ai.model || "";
  $("ai-key").value = ai.api_key || "";
  $("ai-rewrite").checked = ai.rewrite_notifications !== false;
  $("ai-digest").checked = ai.daily_digest !== false;

  // 看板回填
  boards.journals = (watch.journals || []).slice();
  boards.keywords = (watch.keywords || []).slice();
  boards.authors = (watch.authors || [])
    .map((x) => (typeof x === "string" ? { q: x, affil: "" } : { q: String(x.q || "").trim(), affil: String(x.affil || "").trim() }))
    .filter((x) => x.q);
  boards.stocks = (watch.stocks || []).slice();
  boards.news = (watch.news || []).slice();
  boards.links = (watch.links || []).slice();

  // 老配置往里迁：papers 拆成关键词和作者，rss 当主页链接
  if (!boards.keywords.length && !boards.authors.length) {
    (watch.papers || []).forEach((x) => {
      const q = String((x && x.q) || "").trim();
      if (!q) return;
      if (x.type === "author") boards.authors.push(authorFrom(q));
      else boards.keywords.push(q);
    });
    if (!boards.journals.length) {
      const first = (watch.papers || [])[0];
      if (first && Array.isArray(first.journals)) boards.journals = first.journals.slice();
    }
  }
  if (!boards.links.length && Array.isArray(feeds.rss)) {
    boards.links = feeds.rss.slice();
  }
  paintAllBoards();

  const petName = (spirit.name || "纸团").trim() || "纸团";
  $("pet-name").value = petName;
  $("page-title").textContent = petName + " · 设置";
  document.title = petName + " · 设置";

  document.querySelector(".body").scrollTop = 0;

  if (!site.token && !site.cookie) {
    paintStatus(null);
    return;
  }
  const diag = await host.testConfig();
  paintStatus(diag);
  paintResult($("test-result"), diag);
}

async function save({ testOnly = false } = {}) {
  const cleaned = cleanCookie($("cookie").value);
  if (/[^\x20-\x7E]/.test(cleaned)) {
    paintResult($("test-result"), {
      ok: false,
      error: "Cookie 里混进了中文或全角字符，请从浏览器重新复制一遍",
    });
    $("foot-hint").textContent = "没保存：Cookie 里有中文或全角字符。";
    return;
  }

  const btnTest = $("btn-test");
  const btnSave = $("btn-save");
  btnTest.disabled = true;
  btnSave.disabled = true;
  $("foot-hint").textContent = "正在保存并重连…";

  const res = await host.saveConfig(collect());

  btnTest.disabled = false;
  btnSave.disabled = false;

  if (!res || !res.ok) {
    $("foot-hint").textContent = "保存失败：" + ((res && res.error) || "未知错误");
    paintResult($("test-result"), { ok: false, error: (res && res.error) || "保存失败" });
    return;
  }

  const diag = res.diag || null;
  paintStatus(diag);
  paintResult($("test-result"), diag);

  if (diag && diag.ok) {
    const nm = ($("pet-name").value || "").trim() || "纸团";
    $("foot-hint").textContent = `已保存，${nm}已经连上你的账号了。`;
  } else if (!testOnly) {
    $("foot-hint").textContent = "已保存，就是还没登进站点，第 ① 步填个账号就好。";
  }

  if (!testOnly && diag && diag.ok) {
    setTimeout(() => host && host.closeSettings(), 900);
  }
}

function paintScale() {
  const v = parseFloat($("scale").value) || 1;
  const lab = $("scale-val");
  if (lab) lab.textContent = v.toFixed(2) + "×";
}

// ---------------- 账号登录 ----------------
let pendingToken = "";

function paintLogin(res, fallbackUser) {
  const el = $("login-result");
  if (res && res.ok) {
    const user = (res.user && (res.user.username || res.user.display_name)) || fallbackUser || "";
    el.className = "result ok";
    el.textContent = user ? `✓ 登上了：${user}` : "✓ 登上了";
    return true;
  }
  el.className = "result bad";
  el.textContent = "× " + ((res && res.error) || "没登进去，再看看账号密码");
  return false;
}

async function afterLogin(res, fallbackUser) {
  $("tfa-box").classList.add("hidden");
  $("acc-email-code").value = "";
  $("acc-code").value = "";
  $("acc-pass").value = "";
  $("btn-logout").classList.remove("hidden");
  paintLogin(res, fallbackUser);
  const diag = await host.testConfig();
  paintResult($("test-result"), diag);
  paintStatus(diag);
  $("foot-hint").textContent = "登录好了，我先去转一圈。";
  setTimeout(() => host && host.closeSettings(), 1000);
}

async function doLogin() {
  const user = ($("acc-user").value || "").trim();
  const pass = $("acc-pass").value || "";
  if (!user || !pass) {
    paintLogin({ ok: false, error: "账号和密码都填一下吧" });
    (!user ? $("acc-user") : $("acc-pass")).focus();
    return;
  }
  const btn = $("btn-login");
  btn.disabled = true;
  btn.textContent = "正在登…";
  const el = $("login-result");
  el.className = "result";
  el.textContent = "连站点中…";
  let res = null;
  try {
    res = await host.loginAccount({
      mode: "password",
      username: user,
      password: pass,
      remember: !!$("acc-remember").checked,
    });
  } catch (err) {
    res = { ok: false, error: "登录请求没发出去：" + err };
  }
  btn.disabled = false;
  btn.textContent = "登录";
  if (res && res.need_2fa) {
    pendingToken = res.pending || "";
    $("tfa-box").classList.remove("hidden");
    $("acc-code").focus();
    el.className = "result";
    el.textContent = res.error || "需要两步验证码";
    return;
  }
  if (res && res.ok) {
    await afterLogin(res, user);
    return;
  }
  paintLogin(res);
}

async function doTfa() {
  const code = ($("acc-code").value || "").trim();
  if (!code) {
    $("acc-code").focus();
    return;
  }
  const btn = $("btn-tfa");
  btn.disabled = true;
  let res = null;
  try {
    res = await host.loginAccount({ code, pending: pendingToken, remember: !!$("acc-remember").checked });
  } catch (err) {
    res = { ok: false, error: String(err) };
  }
  btn.disabled = false;
  if (res && res.ok) {
    await afterLogin(res, ($("acc-user").value || "").trim());
    return;
  }
  paintLogin(res);
}

// ---- 邮箱验证码 ----
let codeTimer = 0;

function startCountdown(btn) {
  let left = 60;
  clearInterval(codeTimer);
  btn.disabled = true;
  btn.textContent = left + " 秒后可重发";
  codeTimer = setInterval(() => {
    left -= 1;
    if (left <= 0) {
      clearInterval(codeTimer);
      btn.disabled = false;
      btn.textContent = "重新发送";
      return;
    }
    btn.textContent = left + " 秒后可重发";
  }, 1000);
}

async function sendCode() {
  const email = ($("acc-email").value || "").trim();
  const el = $("email-result");
  const btn = $("btn-send-code");
  if (!email) {
    el.className = "result bad";
    el.textContent = "× 先填注册邮箱";
    $("acc-email").focus();
    return;
  }
  btn.disabled = true;
  btn.textContent = "发送中…";
  let res = null;
  try {
    res = await host.sendEmailCode({ email });
  } catch (err) {
    res = { ok: false, error: String(err) };
  }
  if (res && res.ok) {
    startCountdown(btn);
    el.className = "result ok";
    el.textContent = "✓ 发出去了，去邮箱翻翻（10 分钟内有效）";
    $("acc-email-code").focus();
    return;
  }
  btn.disabled = false;
  btn.textContent = "发验证码";
  el.className = "result bad";
  el.textContent = "× " + ((res && res.error) || "没发出去，待会儿再试");
}

function showTfa(pending, note) {
  pendingToken = pending || "";
  // 两步验证的输入框在密码那一页，切回去
  document.querySelector('.tab[data-tab="pwd"]').click();
  $("tfa-box").classList.remove("hidden");
  $("acc-code").focus();
  const el = $("login-result");
  el.className = "result";
  el.textContent = note || "还差一步：填验证器里的 6 位码";
}

async function doEmailLogin() {
  const email = ($("acc-email").value || "").trim();
  const code = ($("acc-email-code").value || "").trim();
  const el = $("email-result");
  if (!email || code.length < 6) {
    el.className = "result bad";
    el.textContent = email ? "× 6 位验证码填全" : "× 先填注册邮箱";
    (email ? $("acc-email-code") : $("acc-email")).focus();
    return;
  }
  const btn = $("btn-email-login");
  btn.disabled = true;
  btn.textContent = "验证中…";
  el.className = "result";
  el.textContent = "正在对码…";
  let res = null;
  try {
    res = await host.loginAccount({ mode: "email", email, code });
  } catch (err) {
    res = { ok: false, error: "请求没发出去：" + err };
  }
  btn.disabled = false;
  btn.textContent = "验证并登录";
  if (res && res.need_2fa) {
    showTfa(res.pending, res.error || "这个号还开了两步验证，再填一次验证器的码");
    return;
  }
  if (res && res.ok) {
    el.className = "result ok";
    el.textContent = "✓ 登上了";
    await afterLogin(res, email);
    return;
  }
  el.className = "result bad";
  el.textContent = "× " + ((res && res.error) || "没对上，重新收个码试试");
}

async function doLogout() {
  const el = $("login-result");
  el.className = "result";
  el.textContent = "正在退出…";
  try {
    await host.logoutAccount();
  } catch (_) {}
  $("btn-logout").classList.add("hidden");
  el.className = "result";
  el.textContent = "退了。想再连上就重新登录一次。";
  paintStatus(null);
  paintResult($("test-result"), { ok: false, error: "已经退出登录" });
}

document.addEventListener("DOMContentLoaded", () => {
  $("scale").addEventListener("input", () => {
    paintScale();
    if (host && host.previewScale) host.previewScale(parseFloat($("scale").value) || 1);
  });

  // 输入框回车 = 加一条；「加」/「盯」按钮同理
  Object.keys(BOARD_INPUT).forEach((kind) => {
    const input = $(BOARD_INPUT[kind]);
    if (!input) return;
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        commitInput(kind);
      }
    });
  });
  document.querySelectorAll("button.add[data-add]").forEach((btn) => {
    btn.addEventListener("click", () => commitInput(btn.dataset.add));
  });

  $("link-site").addEventListener("click", (e) => {
    e.preventDefault();
    if (host) host.openUrl("https://rubbish.argjiemi.cn");
  });
  $("btn-test").addEventListener("click", () => save({ testOnly: true }));

  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("is-on", t === tab));
      document.querySelectorAll(".pane").forEach((pane) => {
        pane.classList.toggle("hidden", pane.dataset.pane !== tab.dataset.tab);
      });
    });
  });
  $("btn-login").addEventListener("click", () => doLogin());
  $("btn-send-code").addEventListener("click", () => sendCode());
  $("btn-email-login").addEventListener("click", () => doEmailLogin());
  $("acc-email-code").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      doEmailLogin();
    }
  });
  $("btn-tfa").addEventListener("click", () => doTfa());
  $("btn-logout").addEventListener("click", () => doLogout());
  $("acc-pass").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      doLogin();
    }
  });
  $("acc-code").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      doTfa();
    }
  });
  $("btn-save").addEventListener("click", () => save({}));
  $("btn-cancel").addEventListener("click", () => {
    if (host && host.restoreScale) host.restoreScale();
    if (host) host.closeSettings();
  });
  $("btn-site").addEventListener("click", () => {
    if (host) host.openUrl("https://rubbish.argjiemi.cn");
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && host) host.closeSettings();
  });

  load().catch((err) => {
    paintStatus({ ok: false, error: "读取配置失败：" + err });
  });
});