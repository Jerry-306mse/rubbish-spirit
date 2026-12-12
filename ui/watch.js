/* 今天的追踪：把后端最近一次"去转一圈"的结果摊开给人看 */
const PORT = new URLSearchParams(location.search).get("port") || "8931";
const BASE = `http://127.0.0.1:${PORT}`;

const listEl = document.getElementById("list");
const subEl = document.getElementById("sub");
const runBtn = document.getElementById("btn-run");
const footEl = document.getElementById("foot-note");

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

function paperCard(p) {
  const card = el("button", "card");
  card.append(el("div", "title", p.title || "（没标题）"));
  const meta = el("div", "meta");
  meta.append(el("span", "", p.venue || "期刊"));
  if (p.query) {
    meta.append(el("span", "", p.kind === "author" ? `${p.query}` : `「${p.query}」`));
  }
  if (p.rough) meta.append(el("span", "rough", "拼音对上的，可能同名"));
  if (p.fresh) meta.append(el("span", "new", "新"));
  card.append(meta);
  card.onclick = () => open(p.url);
  return card;
}

function linkCard(n) {
  const card = el("button", "card");
  card.append(el("div", "title", n.title || "（没标题）"));
  const meta = el("div", "meta");
  if (n.venue) meta.append(el("span", "", n.venue));
  if (n.query) {
    const host = String(n.query).replace(/^https?:\/\//, "").replace(/\/$/, "");
    meta.append(el("span", "", host.length > 34 ? host.slice(0, 34) + "…" : host));
  }
  if (n.fresh) meta.append(el("span", "new", "新"));
  card.append(meta);
  card.onclick = () => open(n.url || n.query);
  return card;
}

/* 没查到、或者被站方挡住，就把话说明白，别装没事 */
function failCard(item) {
  const card = el("div", "card warn");
  card.append(el("div", "title", item.error || "没读到东西"));
  const meta = el("div", "meta");
  const who = String(item.query || "");
  if (who) meta.append(el("span", "", who.length > 46 ? who.slice(0, 46) + "…" : who));
  card.append(meta);
  card.style.cursor = "default";
  return card;
}

function stockCard(s) {
  const card = el("div", "card");
  const row = el("div", "row");
  const left = el("div", "");
  left.append(el("div", "name", s.name || s.code || ""));

  const pct = Number(s.pct || 0);
  const line = el("div", "meta");
  line.append(el("span", "price", `¥ ${Number(s.price || 0).toFixed(2)}`));
  line.append(el("span", "price", s.code ? String(s.code).toUpperCase() : ""));
  left.append(line);
  row.append(left);

  const p = el("div", "pct " + (pct >= 0 ? "up" : "down"), `${pct >= 0 ? "+" : ""}${pct.toFixed(2)}%`);
  row.append(p);
  card.append(row);

  (s.news || []).slice(0, 2).forEach((n) => {
    if (!n || !n.title) return;
    const b = el("button", "subcard", n.title);
    b.onclick = (ev) => {
      ev.stopPropagation();
      open(n.url);
    };
    card.append(b);
  });

  card.style.cursor = "default";
  if (s.url) {
    card.onclick = () => open(s.url);
    card.style.cursor = "pointer";
  }
  return card;
}

function newsCard(n) {
  const card = el("button", "card");
  card.append(el("div", "title", n.title || "（没标题）"));
  const meta = el("div", "meta");
  if (n.keyword) meta.append(el("span", "", `「${n.keyword}」`));
  if (n.source) meta.append(el("span", "", n.source));
  if (n.fresh) meta.append(el("span", "new", "新"));
  card.append(meta);
  card.onclick = () => open(n.url);
  return card;
}

function group(title, hint, items, render) {
  const g = el("section", "group");
  const h = el("h2", "", title);
  if (hint) h.append(el("em", "", hint));
  g.append(h);
  items.forEach((it) => g.append(render(it)));
  return g;
}

function emptyGroup(title, text) {
  const g = el("section", "group");
  g.append(el("h2", "", title));
  g.append(el("p", "none", text));
  return g;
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

  if (!total) return renderEmpty(report);

  listEl.innerHTML = "";
  const tracked = report.tracked || {};
  if (papers.length) listEl.append(group("论文", `${papers.length} 篇`, papers, paperCard));
  else if (tracked.papers) listEl.append(emptyGroup("论文", "这几本刊里，你说的词今天没出现。"));

  if (authors.length) {
    listEl.append(group("作者", `${authors.length} 条`, authors, (x) => (x.error ? failCard(x) : paperCard(x))));
  } else if (tracked.authors) {
    listEl.append(emptyGroup("作者", "盯的这几位最近没上新。"));
  }

  if (stocks.length) listEl.append(group("股票", `${stocks.length} 只`, stocks, stockCard));

  if (news.length) {
    listEl.append(group("资讯", `${news.length} 条`, news, (x) => (x.error ? failCard(x) : newsCard(x))));
  } else if (tracked.news) {
    listEl.append(emptyGroup("资讯", "这几个关键词今天没动静。"));
  }

  if (links.length) {
    listEl.append(group("主页", `${links.length} 条`, links, (x) => (x.error ? failCard(x) : linkCard(x))));
  } else if (tracked.links) {
    listEl.append(emptyGroup("主页", "这几个主页今天没更新，或者我读不进去。"));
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
    const tip = el("p", "tip", "连不上后台。纸团可能没在跑，或者端口被占了。");
    listEl.append(tip);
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