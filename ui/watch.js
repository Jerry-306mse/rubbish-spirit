/* 今天的追踪：把后端最近一次"去转一圈"的结果摊开给人看 */
const PORT = new URLSearchParams(location.search).get("port") || "8931";
const BASE = `http://127.0.0.1:${PORT}`;

const listEl = document.getElementById("list");
const subEl = document.getElementById("sub");
const runBtn = document.getElementById("btn-run");
const footEl = document.getElementById("foot-note");
const pulseEl = document.getElementById("pulse");

let running = false;

function open(url) {
  if (!url) return;
  if (window.native && window.native.openUrl) native.openUrl(url);
  else window.open(url, "_blank");
}

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

/* 作者名统一写成「姓名（单位）」，跟论文署名一个样子 */
function whoName(p) {
  const affil = String(p.affil || "").trim();
  let name = String(p.query || "").trim();
  const at = name.match(/^(.+?)\s*[@＠]\s*(.+)$/);
  if (at) name = at[1].trim();
  const unit = affil || (at ? at[2].trim() : "");
  if (!name) return "";
  return unit ? `${name}（${unit}）` : name;
}

function metaLine(parts) {
  const meta = el("span", "row-meta");
  parts.filter(Boolean).forEach((item, i) => {
    if (i) meta.append(el("span", "sep", "·"));
    if (typeof item === "string") meta.append(el("span", "", item));
    else meta.append(item);
  });
  return meta;
}

function paperRow(p) {
  const row = el("button", "row");
  const main = el("span", "main");
  main.append(el("span", "row-title", p.title || "（没标题）"));

  const parts = [];
  if (p.venue) parts.push(el("span", "venue", p.venue));
  const who = whoName(p);
  if (who) parts.push(p.kind === "author" ? who : `「${who}」`);
  if (p.rough) {
    const noUnit = p.kind === "author" && !/（/.test(who || "");
    parts.push(el("span", "rough", noUnit ? "没写单位，容易认错人" : "大概同名"));
  }
  if (parts.length) main.append(metaLine(parts));

  row.append(main);
  if (p.fresh) row.append(el("span", "badge", "新"));
  row.append(el("span", "go", "›"));
  row.onclick = () => open(p.url);
  return row;
}

function linkRow(n) {
  const row = el("button", "row");
  const main = el("span", "main");
  main.append(el("span", "row-title", n.title || "（没标题）"));

  const parts = [];
  const host = String(n.query || "").replace(/^https?:\/\//, "").replace(/\/$/, "");
  if (host) parts.push(host.length > 34 ? host.slice(0, 34) + "…" : host);
  if (n.venue) parts.unshift(el("span", "venue", n.venue));
  if (parts.length) main.append(metaLine(parts));

  row.append(main);
  if (n.fresh) row.append(el("span", "badge", "新"));
  row.append(el("span", "go", "›"));
  row.onclick = () => open(n.url || n.query);
  return row;
}

function newsRow(n) {
  const row = el("button", "row");
  const main = el("span", "main");
  main.append(el("span", "row-title", n.title || "（没标题）"));

  const parts = [];
  if (n.keyword) parts.push(`「${n.keyword}」`);
  if (n.source) parts.push(el("span", "venue", n.source));
  if (parts.length) main.append(metaLine(parts));

  row.append(main);
  if (n.fresh) row.append(el("span", "badge", "新"));
  row.append(el("span", "go", "›"));
  row.onclick = () => open(n.url);
  return row;
}

/* 没查到、或者被站方挡住，就把话说明白，别装没事 */
function warnRow(item) {
  const row = el("div", "row warn");
  const main = el("span", "main");
  main.append(el("span", "row-title", item.error || "没读到东西"));
  const who = whoName(item);
  if (who) main.append(metaLine([who.length > 46 ? who.slice(0, 46) + "…" : who]));
  row.append(main);
  return row;
}

function stockBlock(s) {
  const wrap = el("div", "");
  const row = el("button", "row");
  const main = el("span", "main");
  main.append(el("span", "row-title", s.name || s.code || ""));

  const parts = [];
  if (s.price != null) parts.push(el("span", "price", `¥ ${Number(s.price || 0).toFixed(2)}`));
  if (s.code) parts.push(el("span", "price", String(s.code).toUpperCase()));
  if (parts.length) main.append(metaLine(parts));

  row.append(main);
  const pct = Number(s.pct || 0);
  row.append(
    el("span", "pct " + (pct >= 0 ? "up" : "down"), `${pct >= 0 ? "+" : ""}${pct.toFixed(2)}%`)
  );
  row.onclick = () => s.url && open(s.url);
  if (!s.url) row.style.cursor = "default";
  wrap.append(row);

  (s.news || []).slice(0, 2).forEach((n) => {
    if (!n || !n.title) return;
    const b = el("button", "subrow", n.title);
    b.onclick = (ev) => {
      ev.stopPropagation();
      open(n.url);
    };
    wrap.append(b);
  });
  return wrap;
}

/* 一个分组 = 一张白色小板，板里固定高度的框自己滚 */
function board(kind, title, countText, items, render, emptyText) {
  const sec = el("section", "board");
  sec.dataset.kind = kind;

  const head = el("div", "board-head");
  head.append(el("span", "dot"));
  head.append(el("h2", "", title));
  if (countText) head.append(el("em", "", countText));
  head.append(el("span", "grow"));
  sec.append(head);

  const body = el("div", "board-body");
  if (items.length) items.forEach((it) => body.append(render(it)));
  else body.append(el("p", "none", emptyText || "今天没有"));
  sec.append(body);
  return sec;
}

function renderEmpty(report) {
  listEl.innerHTML = "";
  const tip = el("p", "tip");
  if (!report || !report.date) {
    tip.textContent =
      "今天还没出去转。点右上角「现在跑一遍」，我去翻刊、翻行情、翻你盯的那几个人。";
  } else {
    tip.textContent = `${report.time || ""} 转过一圈了，什么新东西都没有。\n要不加两个关键词？（右键我 → 设置…）`;
  }
  tip.style.whiteSpace = "pre-line";
  listEl.append(tip);
  pulseEl.hidden = true;
}

function render(report) {
  const papers = report.papers || [];
  const authors = report.authors || [];
  const stocks = report.stocks || [];
  const news = report.news || [];
  const links = report.links || [];
  const total = papers.length + authors.length + stocks.length + news.length + links.length;

  subEl.textContent = report.date
    ? `${report.date} ${report.time || ""} · 共 ${total} 条`
    : "还没去转";

  const fresh = [...papers, ...authors, ...news, ...links].filter((x) => x && x.fresh).length;
  if (fresh) {
    pulseEl.hidden = false;
    pulseEl.textContent = `${fresh} 条新`;
  } else {
    pulseEl.hidden = true;
  }

  if (!total) return renderEmpty(report);

  listEl.innerHTML = "";
  const tracked = report.tracked || {};
  const add = (html) => html && listEl.append(html);

  // 有内容、或者这个方向你确实设了（今天没动静）：才占一张板；什么都没有就不摆空框
  if (papers.length || tracked.papers) {
    add(
      board("papers", "论文", `${papers.length} 篇`, papers, paperRow, "这几本刊里，你说的词今天没出现。")
    );
  }

  if (authors.length || tracked.authors) {
    add(
      board(
        "authors",
        "作者",
        `${authors.length} 条`,
        authors,
        (x) => (x.error ? warnRow(x) : paperRow(x)),
        "盯的这几位最近没上新。"
      )
    );
  }

  if (stocks.length || tracked.stocks) {
    add(board("stocks", "股票", `${stocks.length} 只`, stocks, stockBlock, "行情还没读到。"));
  }

  if (news.length || tracked.news) {
    add(
      board(
        "news",
        "资讯",
        `${news.length} 条`,
        news,
        (x) => (x.error ? warnRow(x) : newsRow(x)),
        "这几个关键词今天没动静。"
      )
    );
  }

  if (links.length || tracked.links) {
    add(
      board(
        "links",
        "主页",
        `${links.length} 条`,
        links,
        (x) => (x.error ? warnRow(x) : linkRow(x)),
        "这几个主页今天没更新，或者我读不进去。"
      )
    );
  }

  if (!listEl.childElementCount) {
    const tip = el("p", "tip", "还是空的。右键我 → 设置，先圈几本刊、填两个词，我就有活干了。");
    listEl.append(tip);
  }
}

async function load() {
  try {
    const res = await fetch(`${BASE}/state`, { cache: "no-store" });
    const data = await res.json();
    render(data.watch || {});
    if (data.name) document.title = `${data.name} · 今天的追踪`;
  } catch (err) {
    listEl.innerHTML = "";
    listEl.append(el("p", "tip", "连不上后台。纸团可能没在跑，或者端口被占了。"));
  }
}

async function runNow() {
  if (running) return;
  running = true;
  runBtn.disabled = true;
  runBtn.textContent = "在翻了…";
  footEl.textContent = "刊、作者、行情、关键词，一样一样来。选了几本大刊会慢点，等半分钟。";
  const before = Date.now() / 1000;
  try {
    await fetch(`${BASE}/control`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ action: "watch" }),
    });
    // 后端是异步跑的，给它一点时间
    for (let i = 0; i < 30; i++) {
      await new Promise((r) => setTimeout(r, 2000));
      const res = await fetch(`${BASE}/state`, { cache: "no-store" });
      const data = await res.json();
      const w = data.watch || {};
      if (w.date && Number(w.stamp || 0) > before) {
        render(w);
        break;
      }
    }
  } catch (_) {
    footEl.textContent = "跑失败了，后台可能没起来。";
  }
  runBtn.disabled = false;
  runBtn.textContent = "现在跑一遍";
  footEl.textContent = "点一条，用浏览器打开原文。";
  running = false;
}

runBtn.onclick = runNow;
load();
setInterval(load, 20000);