"""纸团 · Rubbish 桌面小精灵 —— 大脑

这个进程只负责"思考"：抓通知、判断该说什么、攒每日速览、把事件排队。
界面在外壳里（Electron / 以后的开发板小屏），通过本地 HTTP 接口取事件。

    python spirit.py                启动（供外壳调用）
    python spirit.py --demo         假数据演示
    python spirit.py --doctor       只检查 Cookie 是否有效
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import threading
import time
import webbrowser
from collections import deque
from datetime import datetime
from pathlib import Path

if getattr(sys, "frozen", False):
    # PyInstaller onefile：__file__ 在临时解包目录，数据得写回 exe 旁边
    ROOT = Path(sys.executable).resolve().parent
else:
    ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from core import config as cfgmod  # noqa: E402
from core.ai import AI  # noqa: E402
from core.bridge import Bridge  # noqa: E402
from core.events import (  # noqa: E402
    CATEGORIES,
    Event,
    daily_prompt_event,
    days_since,
    digest_event,
    feed_events,
    in_quiet_hours,
    link_event,
    market_event,
    news_event,
    notification_events,
    paper_event,
    review_pending_event,
    rework_event,
)
from core import watch as watchmod  # noqa: E402
from core.feeds import collect as collect_feeds  # noqa: E402
from core.rubbish_api import AuthError, RubbishClient  # noqa: E402
from core import account as accountmod  # noqa: E402
from core.store import Store  # noqa: E402

VERSION = "0.2.0"
# 日志跟配置放同一个地方：源码版是项目根，安装版是用户目录（安装目录写不了）
LOG_DIR = cfgmod.ROOT / "logs"
LOG_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[
        logging.FileHandler(LOG_DIR / "spirit.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger("spirit")


class SpiritApp:
    def __init__(self, cfg: dict, demo: bool = False) -> None:
        self.cfg = cfg
        self.demo = demo
        self.site = cfg["site"]["base_url"].rstrip("/")
        self.client = self._build_client(cfg)
        self.user: dict = {}
        self.ai = AI(cfg)
        self.store = Store()

        self.running = True
        self.muted = False
        self.mute_until = 0.0
        self.unread = 0
        self.updated_at = ""
        self.murmur = ""
        self.seq = 0

        self.history: deque[dict] = deque(maxlen=40)
        self.pending: list[dict] = []  # 等着被外壳取走的事件
        self.bridge: Bridge | None = None

        self._wake = threading.Event()
        self._stop = threading.Event()

        self._demo_plan = [
            ("invite", "一篇关于「游戏内经济」的稿子", "有人把稿子递到你手里了：《三角洲行动》的经济学。"),
            ("review_todo", "2 篇待审", "手上还有 2 篇意见没写完，编辑在门口等。"),
            ("rework", "《抽象分子的全合成综述》", "《抽象分子的全合成综述》的修改要求回来了，改不改？"),
            ("reply", "新回复", "你的帖子下面有人接话了。"),
            ("level", "等级", "等级动了，你现在是 Lv.7。"),
            ("feed", "站里新文章", "站里新来一篇：《论深夜写作的性价比》，标题有点意思。"),
        ]
        self._demo_index = 0

    # ---------------- 生命周期 ----------------
    def run(self) -> None:
        log.info("纸团启动，版本 %s", VERSION)
        threading.Thread(target=self._ensure_auth, name="auth", daemon=True).start()
        threading.Thread(target=self._poll_loop, name="poll", daemon=True).start()
        if self.demo:
            threading.Thread(target=self._demo_loop, name="demo", daemon=True).start()
        if self.cfg.get("bridge", {}).get("enabled", True):
            self.bridge = Bridge(
                int(self.cfg["bridge"].get("port", 8931)),
                host=str(self.cfg["bridge"].get("host", "127.0.0.1")),
                snapshot=self.snapshot,
                push=self.push_text,
                control=self.control,
                logger=log.info,
            )
            self.bridge.start()
        try:
            while self.running:
                time.sleep(0.5)
        except KeyboardInterrupt:
            self.shutdown()

    def shutdown(self) -> None:
        log.info("退出")
        self.running = False
        self._stop.set()
        self.store.save()
        if self.bridge:
            self.bridge.stop()

    # ---------------- 事件 ----------------
    def _public(self, ev: Event) -> dict:
        data = ev.to_dict()
        data["label"] = CATEGORIES.get(ev.category, {}).get("label", ev.category)
        data["time"] = datetime.now().strftime("%H:%M")
        return data

    def enqueue(self, ev: Event) -> None:
        item = self._public(ev)
        self.seq += 1
        item["seq"] = self.seq
        self.history.appendleft(item)
        if self._is_quiet():
            log.info("安静时段，只记录不播报：%s", item["text"])
            return
        self.pending.append(item)
        self.pending = self.pending[-20:]
        self.murmur = item["text"]
        log.info("播报 [%s] %s", item["category"], item["text"])

    def push_text(self, text: str, title: str = "外部消息") -> None:
        self.enqueue(
            Event(
                id=f"push:{time.time()}",
                category="system",
                text=text,
                title=title,
                priority=2,
                mood="idle",
                accent=CATEGORIES["system"]["accent"],
                source="bridge",
            )
        )

    def _is_quiet(self) -> bool:
        if self.muted and time.time() > self.mute_until:
            self.muted = False
        return self.muted or in_quiet_hours(self.cfg["spirit"].get("quiet_hours"))

    # ---------------- 状态 / 控制 ----------------
    def snapshot(self) -> dict:
        return {
            "name": self.cfg["spirit"].get("name", "纸团"),
            "version": VERSION,
            "site": self.site,
            "logged_in": self.client.has_auth,
            "username": (self.user or {}).get("username") or "",
            "unread": self.unread,
            "ai": self.ai.enabled,
            "muted": self.muted,
            "demo": self.demo,
            "updated_at": self.updated_at,
            "murmur": self.murmur,
            "events": list(self.history),
            "pending": self.pending,
            "seq": self.seq,
            "watch": self.store.data.get("watch_report") or {},
        }

    def control(self, action: str, payload: dict | None = None) -> dict:
        log.info("控制指令：%s", action)
        if action == "reload":
            return self.reload_config()
        if action == "send_code":
            data = dict(payload or {})
            data.pop("action", None)
            return self.send_code(**data)
        if action == "login":
            data = dict(payload or {})
            data.pop("action", None)
            return self.sign_in(**data)
        if action == "logout":
            return self.sign_out()
        if action == "doctor":
            return self.diagnose()
        if action == "refresh":
            self._wake.set()
        elif action == "digest":
            threading.Thread(target=self.run_digest, kwargs={"force": True}, daemon=True).start()
        elif action == "mute":
            flag = bool((payload or {}).get("value", True))
            self.muted = flag
            self.mute_until = time.time() + 3600 if flag else 0
        elif action == "watch":
            threading.Thread(target=self.run_watch, daemon=True).start()
        elif action == "demo":
            self.enqueue(self._next_demo())
        elif action == "quit":
            threading.Thread(target=self.shutdown, daemon=True).start()
        return self.snapshot()

    # ---------------- 重载 / 自检（设置面板用） ----------------
    def reload_config(self) -> dict:
        """设置面板保存后调用：重读 config.json，重建客户端，立刻试连一次。"""
        cfg = cfgmod.load()
        self.cfg = cfg
        self.site = str(cfg["site"]["base_url"]).rstrip("/")
        self.client = self._build_client(cfg)
        self.ai = AI(cfg)
        if self.client.has_auth:
            self.store.data.pop("onboarded", None)
        self.store.save()
        threading.Thread(target=self._poll_quietly, daemon=True).start()
        self._wake.set()
        return {"ok": True, "logged_in": self.client.has_auth}

    def _poll_quietly(self) -> None:
        try:
            self.poll_once()
        except Exception as exc:
            log.warning("重连后轮询失败：%s", exc)

    def diagnose(self) -> dict:
        """给设置面板看的连接体检结果。"""
        if getattr(self.client, "cookie_error", ""):
            return {"ok": False, "error": self.client.cookie_error}
        if not self.client.has_auth:
            return {"ok": False, "error": "还没登录，去设置里填账号密码"}
        try:
            me = self.client.me()
        except AuthError as exc:
            return {"ok": False, "error": f"登录状态无效或已过期（{exc}）"}
        except Exception as exc:
            return {"ok": False, "error": f"连不上站点：{exc}"}
        name = me.get("display_name") or me.get("username") or me.get("name") or ""
        self.user = {"id": me.get("id"), "username": me.get("username") or name}
        level = me.get("level")
        try:
            unread = self.client.unread_count()
        except Exception:
            unread = None
        return {"ok": True, "name": name, "unread": unread, "level": level}

    def open_site(self) -> None:
        webbrowser.open(self.site)

    # ---------------- 轮询 ----------------
    def _poll_loop(self) -> None:
        self._stop.wait(1.5)
        while self.running:
            try:
                self.poll_once()
            except AuthError as exc:
                log.warning("登录失效：%s", exc)
                self._auth_failed()
            except Exception as exc:
                log.warning("轮询失败：%s", exc)
            interval = int(self.cfg["site"].get("poll_interval", 180))
            self._wake.wait(interval)
            self._wake.clear()

    def poll_once(self) -> None:
        if not self.client.has_auth:
            # 没登录也照常干活：站内公开 feed 仍能捞到新文章
            self._onboarding()
            if not self.demo and not self.store.digest_done_today():
                self._maybe_digest()
            self._maybe_watch()
            return

        self.unread = self.client.unread_count()
        self.updated_at = datetime.now().isoformat(timespec="seconds")

        fresh: list[Event] = []
        seen = self.store.seen

        items = self.client.notifications(1, int(self.cfg["site"].get("notify_limit", 20)))
        fresh += notification_events(items, self.site, seen)

        try:
            pending = review_pending_event(self.client.review_assignments(), self.site)
            if pending and pending.id not in seen:
                fresh.append(pending)
        except AuthError:
            raise
        except Exception as exc:
            log.debug("审稿台读取失败：%s", exc)

        try:
            rework = rework_event(self.client.my_submissions(), self.site)
            if rework and rework.id not in seen:
                fresh.append(rework)
        except AuthError:
            raise
        except Exception as exc:
            log.debug("稿件读取失败：%s", exc)

        try:
            level_ev = self._level_event()
            if level_ev:
                fresh.append(level_ev)
        except Exception as exc:
            log.debug("等级读取失败：%s", exc)

        fresh.sort(key=lambda e: (e.priority, e.created_at or ""))
        limit = int(self.cfg["spirit"].get("max_bubble_per_poll", 3))
        for ev in fresh[:limit]:
            if self.ai.enabled and ev.category in ("invite", "rework", "decision", "reply"):
                better = self.ai.rewrite_event(
                    CATEGORIES.get(ev.category, {}).get("label", ev.category), ev.title, ev.text
                )
                if better:
                    ev.text = better
            self.enqueue(ev)

        self.store.mark_seen([e.id for e in fresh])
        self.store.touch_poll(self.unread)
        self.store.save()

        if not self.store.digest_done_today():
            self._maybe_digest()
        self._maybe_watch()

    def _maybe_watch(self) -> None:
        target = str((self.cfg.get("watch") or {}).get("time", "08:00"))
        if not (self.cfg.get("watch") or {}).get("enabled", True):
            return
        if self.store.watch_done_today():
            return
        now = datetime.now()
        try:
            hh, mm = (int(x) for x in target.split(":"))
        except ValueError:
            hh, mm = 8, 0
        if (now.hour, now.minute) < (hh, mm):
            return
        self.run_watch()

    def run_watch(self, force: bool = False) -> None:
        """关注清单：论文、股票、关键词新闻。一天跑一次，跑完记日子。"""
        w = self.cfg.get("watch") or {}
        if not w.get("enabled", True) and not force:
            return
        papers_cfg = w.get("papers") or []
        stocks_cfg = w.get("stocks") or []
        news_cfg = w.get("news") or []
        authors_cfg = w.get("authors") or []
        links_cfg = w.get("links") or []
        if not (papers_cfg or stocks_cfg or news_cfg or authors_cfg or links_cfg):
            return

        seen = self.store.seen
        produced: list[Event] = []
        report = {"date": datetime.now().strftime("%Y-%m-%d"), "time": datetime.now().strftime("%H:%M"),
                  "papers": [], "authors": [], "stocks": [], "news": [], "links": [], "empty": False,
                  "stamp": time.time(),
                  "tracked": {"papers": len(papers_cfg) + len(w.get("keywords") or []),
                              "authors": len(authors_cfg), "stocks": len(stocks_cfg),
                              "news": len(news_cfg), "links": len(links_cfg)}}

        # 论文：关键词 × 期刊，最多念 2 条，别一口气刷屏
        if papers_cfg or w.get("keywords"):
            try:
                found = watchmod.papers(w)
            except Exception as exc:
                log.debug("论文检索失败：%s", exc)
                found = []
            for item in found[:2]:
                ev = paper_event(item, seen)
                if ev:
                    produced.append(ev)
                report["papers"].append({
                    "title": item.get("title") or "",
                    "venue": item.get("venue") or "",
                    "url": item.get("link") or "",
                    "query": item.get("query") or "",
                    "kind": item.get("kind") or "keyword",
                    "fresh": bool(ev),
                })

        # 作者：一个人最多两条
        if authors_cfg:
            try:
                found = watchmod.authors(w)
            except Exception as exc:
                log.debug("作者检索失败：%s", exc)
                found = []
            for item in found[:2]:
                ev = paper_event(item, seen)
                if ev:
                    produced.append(ev)
                report["authors"].append({
                    "title": item.get("title") or "",
                    "venue": item.get("venue") or "",
                    "url": item.get("link") or "",
                    "query": item.get("query") or "",
                    "kind": "author",
                    "fresh": bool(ev),
                    "rough": bool(item.get("rough")),
                })
            if not found:
                first = authors_cfg[0]
                who = first.get("q") if isinstance(first, dict) else str(first)
                report["authors"].append({
                    "error": "这位最近没查到新文章。中文名我按拼音找过一轮了，要更准就填 ORCID。",
                    "query": who or "",
                    "kind": "author",
                })

        # 股票：一只一条，合并行情和新闻
        for raw in stocks_cfg[:4]:
            try:
                q = watchmod.quote(raw)
            except Exception as exc:
                log.debug("行情读取失败 %s：%s", raw, exc)
                q = None
            if not q:
                continue
            heads = []
            try:
                heads = watchmod.stock_news(q, limit=2)
            except Exception:
                pass
            ev = market_event(q, heads, seen)
            if ev:
                produced.append(ev)
            report["stocks"].append({
                "name": q.get("name") or "",
                "code": q.get("code") or "",
                "price": q.get("price"),
                "pct": q.get("pct"),
                "url": q.get("link") or "",
                "news": [{"title": h.get("title") or "", "url": h.get("link") or ""} for h in heads],
            })

        # 关键词资讯：每个词最多 1 条
        for kw in news_cfg[:3]:
            try:
                hits = watchmod.news(kw, limit=2)
            except Exception as exc:
                log.debug("资讯检索失败 %s：%s", kw, exc)
                hits = []
            for h in hits[:1]:
                ev = news_event(h, kw, seen)
                if ev:
                    produced.append(ev)
                report["news"].append({
                    "title": h.get("title") or "",
                    "url": h.get("link") or "",
                    "keyword": kw,
                    "source": h.get("source") or "",
                    "fresh": bool(ev),
                })

        # 主页/博客：贴了链接就去摸一次
        if links_cfg:
            try:
                found = watchmod.links(w)
            except Exception as exc:
                log.debug("主页抓取失败：%s", exc)
                found = []
            for item in found[:2]:
                ev = link_event(item, seen)
                if ev:
                    produced.append(ev)
                report["links"].append({
                    "title": item.get("title") or "",
                    "url": item.get("link") or "",
                    "query": item.get("query") or "",
                    "venue": item.get("venue") or "主页",
                    "kind": "link",
                    "fresh": bool(ev),
                })
            if not found:
                report["links"].append({
                    "error": "这个主页没读到新东西：要么它自己有 RSS 我才能顺进去，要么站方把抓取挡住了。",
                    "query": str(links_cfg[0]),
                    "kind": "link",
                })

        produced.sort(key=lambda e: e.priority)
        for ev in produced[:4]:
            self.enqueue(ev)

        report["empty"] = not (
            report["papers"] or report["authors"] or report["stocks"] or report["news"] or report["links"]
        )
        self.store.data["watch_report"] = report
        self.store.mark_seen([e.id for e in produced])
        self.store.mark_watch()
        self.store.save()
        log.info("关注清单跑完，%d 条新东西", len(produced))

    def _level_event(self) -> Event | None:
        data = self.client.gamification()
        level = data.get("level") or data.get("rank") or data.get("tier")
        if not isinstance(level, (int, str)) or level in ("", None):
            return None
        key = f"level:{level}"
        prev = self.store.data.get("level")
        self.store.data["level"] = level
        if prev in (None, level) or key in self.store.seen:
            return None
        return Event(
            id=key,
            category="level",
            text=f"等级动了，你现在是 {level}。",
            title=f"等级 → {level}",
            url=f"{self.site}/me",
            priority=CATEGORIES["level"]["priority"],
            mood="excited",
            accent=CATEGORIES["level"]["accent"],
            source="site",
        )

    def _onboarding(self) -> None:
        if self.store.data.get("onboarded"):
            return
        self.store.data["onboarded"] = True
        self.store.save()
        self.enqueue(
            Event(
                id="onboard",
                category="system",
                text="还差一步：右键点设置，填上站点账号和密码，我就能盯着你的事儿了。",
                title="还没登录",
                priority=1,
                mood="think",
                accent=CATEGORIES["system"]["accent"],
                source="system",
            )
        )

    # ---------------- 账号登录 ----------------
    @staticmethod
    def _build_client(cfg: dict) -> RubbishClient:
        client = RubbishClient(str(cfg["site"]["base_url"]).rstrip("/"), cfg["site"].get("cookie", ""))
        token = str(cfg["site"].get("token") or "").strip()
        if token:
            client.set_token(token)
        return client

    def _save_auth(self, token: str = "", username: str = "", password: str | None = None) -> None:
        """登录结果写回 config.json。password 传 None 表示不动原来的，传空串表示清掉。"""
        cfg = cfgmod.load()
        site = cfg.setdefault("site", {})
        if token:
            site["token"] = token
        if username:
            site["username"] = username
        if password is not None:
            site["password_enc"] = accountmod.protect(password) if password else ""
        cfgmod.save(cfg)
        self.cfg = cfg
        self.client = self._build_client(cfg)

    def send_code(self, email: str = "") -> dict:
        """往注册邮箱发验证码，登录靠它。"""
        email = str(email or "").strip()
        try:
            return accountmod.request_email_code(self.site, email)
        except accountmod.LoginError as exc:
            return {"ok": False, "error": str(exc)}

    def sign_in(self, mode: str = "password", username: str = "", password: str = "",
                email: str = "", remember: bool = True, code: str = "", pending: str = "") -> dict:
        """设置面板点「登录」时走这里。密码只在内存里过一遍，落盘的是 DPAPI 密文。

        mode = "password" 走用户名/邮箱 + 密码；mode = "email" 走邮箱 + 6 位验证码；
        带 pending + code 的就是两步验证那一步。
        """
        site_cfg = self.cfg.get("site") or {}
        username = str(username or site_cfg.get("username") or "").strip()
        email = str(email or "").strip()
        password = str(password or "")
        try:
            if code and pending:
                got = accountmod.verify_2fa(self.site, pending, code)
            elif mode == "email":
                got = accountmod.login_with_code(self.site, email, code)
            else:
                if not password:
                    password = accountmod.unprotect(str(site_cfg.get("password_enc") or ""))
                got = accountmod.login(self.site, username, password)
        except accountmod.LoginError as exc:
            if exc.need_2fa:
                return {
                    "ok": False,
                    "need_2fa": True,
                    "pending": exc.pending,
                    "error": "这个账号开了两步验证，填一下验证器里的 6 位码",
                }
            return {"ok": False, "error": str(exc)}

        if mode == "email" and not username:
            username = email
        # 验证码登录手里没有密码，就别动原来存的；密码登录按勾没勾决定存不存
        keep_pwd = None if mode == "email" else (password if remember else "")
        self._save_auth(
            token=got["token"],
            username=username or str(site_cfg.get("username") or ""),
            password=keep_pwd,
        )
        self.user = got.get("user") or {}
        self.store.data.pop("onboarded", None)
        self.store.save()
        log.info("登录成功：%s", self.user.get("username") or username)
        self._wake.set()
        threading.Thread(target=self._poll_quietly, daemon=True).start()
        return {"ok": True, "user": self.user, "remember": bool(remember)}

    def sign_out(self) -> dict:
        cfg = cfgmod.load()
        site = cfg.setdefault("site", {})
        site["token"] = ""
        site["password_enc"] = ""
        cfgmod.save(cfg)
        self.cfg = cfg
        self.client = self._build_client(cfg)
        self.user = {}
        return {"ok": True, "logged_in": False}

    def _ensure_auth(self) -> None:
        """开机先看手里的 token 还活着没，不行就用存下的账号再换一个。"""
        site_cfg = self.cfg.get("site") or {}
        if self.client.token:
            me = accountmod.whoami(self.site, self.client.token)
            if me:
                self.user = {"id": me.get("id"), "username": me.get("username") or me.get("display_name") or ""}
                return
            log.info("token 失效了")
            if not (site_cfg.get("username") and site_cfg.get("password_enc")):
                # 手里这张票已经作废，又没有能自己续的账号：清掉它，
                # 免得界面一边说“已登录”、一边什么都读不到。
                cfg = cfgmod.load()
                cfg.setdefault("site", {})["token"] = ""
                cfgmod.save(cfg)
                self.cfg = cfg
                self.client = self._build_client(cfg)
                self.user = {}
                self._auth_failed()
                return
        if site_cfg.get("username") and site_cfg.get("password_enc"):
            res = self.sign_in()
            log.info("自动登录：%s", "成功" if res.get("ok") else res.get("error"))

    def _auth_failed(self) -> None:
        site_cfg = self.cfg.get("site") or {}
        # 存着账号就先自己换一次 token，别一过期就来烦人
        if site_cfg.get("username") and site_cfg.get("password_enc"):
            res = self.sign_in()
            if res.get("ok"):
                log.info("登录过期，已用存下的账号重新登上了")
                return
        key = f"auth-fail:{datetime.now():%Y-%m-%d-%H}"
        if key in self.store.seen:
            return
        self.store.mark_seen([key])
        self.store.save()
        self.enqueue(
            Event(
                id=key,
                category="system",
                text="登录过期了，去设置里重新登一下账号吧。",
                title="要重新登录",
                priority=1,
                mood="think",
                accent="#9c2a20",
                source="system",
            )
        )

    # ---------------- 每日速览 ----------------
    def _maybe_digest(self) -> None:
        target = str(self.cfg["feeds"].get("digest_time", "08:30"))
        now = datetime.now()
        try:
            hh, mm = (int(x) for x in target.split(":"))
        except ValueError:
            hh, mm = 8, 30
        if (now.hour, now.minute) < (hh, mm):
            return
        self.run_digest()

    def run_digest(self, force: bool = False) -> None:
        items: list[dict] = []
        if self.cfg["feeds"].get("site_feed", True):
            try:
                items += self.client.site_feed(limit=6)
            except Exception as exc:
                log.debug("站点 feed 读取失败：%s", exc)
        if self.client.has_cookie:
            try:
                for rec in self.client.recommendations(6):
                    title = rec.get("title") or ""
                    rid = rec.get("id") or rec.get("resource_id") or ""
                    if title:
                        items.append(
                            {
                                "title": title,
                                "link": f"{self.site}/catalog/{rid}" if rid else self.site,
                                "summary": rec.get("abstract") or rec.get("summary") or "",
                                "source": "推荐",
                            }
                        )
            except Exception as exc:
                log.debug("推荐读取失败：%s", exc)
        items += collect_feeds(self.cfg, int(self.cfg["feeds"].get("max_items_per_source", 5)))

        summary = self.ai.summarize_digest(items) if items else ""
        if not summary:
            summary = self._fallback_summary(items)

        ev = digest_event(summary, items[:8], self.site)
        self.enqueue(ev)
        feed_evs = feed_events(items, self.site, self.store.seen, limit=2)
        for fe in feed_evs:
            self.enqueue(fe)
        self.enqueue(daily_prompt_event(self.site, self._days_since_last_post()))

        self.store.mark_digest()
        self.store.mark_seen([ev.id] + [f.id for f in feed_evs])
        self.store.save()

    def _fallback_summary(self, items: list[dict]) -> str:
        if not items:
            return "今天订阅源里没什么新的，要不要自己写点东西？"
        head = "；".join(i.get("title", "") for i in items[:3] if i.get("title"))
        return f"今天有几篇新的：{head}。要不要挑一篇看看？"

    def _days_since_last_post(self) -> int | None:
        if not self.client.has_cookie:
            return None
        try:
            subs = self.client.my_submissions()
        except Exception:
            return None
        latest = None
        for s in subs:
            stamp = s.get("published_at") or s.get("created_at") or s.get("updated_at") or ""
            d = days_since(str(stamp))
            if d is not None and (latest is None or d < latest):
                latest = d
        return latest

    # ---------------- 演示 ----------------
    def _next_demo(self) -> Event:
        category, title, text = self._demo_plan[self._demo_index % len(self._demo_plan)]
        self._demo_index += 1
        meta = CATEGORIES.get(category, CATEGORIES["system"])
        return Event(
            id=f"demo:{self._demo_index}:{time.time()}",
            category=category,
            text=text,
            title=title,
            url=self.site,
            priority=meta["priority"],
            mood=meta["mood"],
            accent=meta["accent"],
            source="demo",
        )

    def _demo_loop(self) -> None:
        self._stop.wait(3.0)
        while self.running:
            self.enqueue(self._next_demo())
            self._stop.wait(14.0)


def doctor(cfg: dict) -> int:
    client = SpiritApp._build_client(cfg)
    if not client.has_auth:
        user = str(cfg["site"].get("username") or "")
        secret = str(cfg["site"].get("password_enc") or "")
        if user and secret:
            from core import account as acc
            try:
                got = acc.login(cfg["site"]["base_url"], user, acc.unprotect(secret))
                client.set_token(got["token"])
                print(f"√ 用存下的账号登上了：{got.get('user', {}).get('username') or user}")
            except Exception as exc:
                print("× 自动登录没成：", exc)
                return 2
        else:
            print("× 还没登录")
            print("  打开纸团右键 → 设置 → 第一个卡里填站点账号和密码，点「登录」")
            return 1
    try:
        me = client.me()
        print("√ 登录有效")
        for key in ("display_name", "username", "name", "email", "level"):
            if me.get(key):
                print(f"  {key}: {me[key]}")
        print("  未读通知:", client.unread_count())
        notif = client.notifications(1, 5)
        print(f"  最近通知 {len(notif)} 条：")
        for n in notif:
            print(f"   - [{n['type']}] {(n['title'] or n['body'])[:60]}")
        return 0
    except AuthError as exc:
        print("× 登录状态无效或已过期：", exc)
        return 2
    except Exception as exc:
        print("× 请求失败：", exc)
        return 3


def main() -> None:
    parser = argparse.ArgumentParser(description="Rubbish 桌面小精灵（大脑）")
    parser.add_argument("--demo", action="store_true", help="假数据演示模式")
    parser.add_argument("--doctor", action="store_true", help="只检查登录状态")
    parser.add_argument("--cookie", default="", help="临时指定 Cookie")
    parser.add_argument("--interval", type=int, default=0, help="临时改轮询间隔（秒）")
    args = parser.parse_args()

    cfg = cfgmod.load()
    if args.cookie:
        cfg["site"]["cookie"] = args.cookie
    if args.interval:
        cfg["site"]["poll_interval"] = args.interval
    if args.doctor:
        sys.exit(doctor(cfg))

    SpiritApp(cfg, demo=args.demo).run()


if __name__ == "__main__":
    main()