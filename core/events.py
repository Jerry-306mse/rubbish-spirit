"""把站点/订阅源的各种状态，翻译成桌宠会说的一句话。

这里是整个桌宠的"性格"所在：事件分类、优先级、表情、台词都集中在这一份文件里，
想换口吻只改 LINES 就行，不用动别的地方。
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from typing import Iterable

CATEGORIES: dict[str, dict] = {
    "invite": {"label": "邀稿 / 审稿邀请", "priority": 1, "mood": "excited", "accent": "#1f7a4d"},
    "review_todo": {"label": "审稿待办", "priority": 1, "mood": "think", "accent": "#1f7a4d"},
    "rework": {"label": "返修 / 修改要求", "priority": 1, "mood": "think", "accent": "#b4571c"},
    "decision": {"label": "稿件结果", "priority": 2, "mood": "idle", "accent": "#2f6f8f"},
    "reply": {"label": "新回复 / 提及", "priority": 2, "mood": "idle", "accent": "#2f6f8f"},
    "level": {"label": "等级 / 经验", "priority": 2, "mood": "excited", "accent": "#8a6d1f"},
    "follow": {"label": "新关注", "priority": 3, "mood": "idle", "accent": "#6b4f8a"},
    "claim": {"label": "成果认领", "priority": 3, "mood": "idle", "accent": "#6b4f8a"},
    "feed": {"label": "新文章 / 推荐", "priority": 4, "mood": "idle", "accent": "#3f6b57"},
    "digest": {"label": "每日速览", "priority": 2, "mood": "think", "accent": "#003f27"},
    "prompt": {"label": "该动笔了", "priority": 3, "mood": "think", "accent": "#8a6d1f"},
    "system": {"label": "站务", "priority": 3, "mood": "idle", "accent": "#555555"},
    "paper": {"label": "论文上线", "priority": 2, "mood": "excited", "accent": "#1f5f8a"},
    "market": {"label": "盯的股票", "priority": 2, "mood": "think", "accent": "#8a5b1f"},
    "news": {"label": "新鲜事", "priority": 4, "mood": "idle", "accent": "#3f6b57"},
}

LINES: dict[str, list[str]] = {
    "invite": [
        "《{title}》派到你头上了。编辑挺信你。",
        "来了，《{title}》。这次作者是个新手，别太狠。",
        "审稿台多了一份《{title}》。先瞄一眼摘要？",
        "接活吧，《{title}》在等你点头。",
    ],
    "review_todo": [
        "还有 {n} 篇意见没写。编辑已经在刷新页面了。",
        "{n} 篇挂着，挑最短那篇先动。",
        "{n} 篇等你点头。别装没看见啊。",
        "{n} 个稿子排着队。我也帮不上，抱歉。",
    ],
    "rework": [
        "《{title}》被打回来了，意见不短。",
        "退回来了，《{title}》。先喝口水再看。",
        "《{title}》要改。换我我也烦，但得改。",
    ],
    "decision": [
        "《{title}》出结果了。自己点开看，我不剧透。",
        "有结论了，《{title}》。手别抖。",
        "稿子落地了：《{title}》。",
    ],
    "reply": [
        "有人在你帖子下面接了一句。",
        "{actor} 回你了，语气还算客气。",
        "底下多了条留言，去瞅瞅。",
        "你那条又有人搭理了。",
    ],
    "level": [
        "升级了。往上挪了一格。",
        "经验条满了，你现在又贵了一点。",
    ],
    "follow": [
        "多了个人盯着你写。",
        "有人开始追你写了。别崩就行。",
    ],
    "claim": [
        "认领那边有点动静。",
        "你那件成果，有新进度。",
    ],
    "feed": [
        "站里上了新东西：《{title}》。标题起得挺会。",
        "翻到一篇《{title}》，估计你会点开。",
        "《{title}》——看着像你的菜。",
        "有人写了《{title}》，跟你关心的有点像。",
    ],
    "system": [
        "站务发了条消息。",
        "有条站内通知，不急。",
    ],
}

# ---------------- 关注清单产出的事件 ----------------

def _tidy(text: str) -> str:
    """去掉标题末尾多余的点、省略号和空白，好接下一句。"""
    return (text or "").strip().rstrip("。．.！!？?…、，,；;：: ").strip()


def _clip(text: str, n: int = 46) -> str:
    text = (text or "").strip()
    return text if len(text) <= n else text[: n - 1] + "…"


def paper_event(item: dict, seen: set[str]) -> Event | None:
    link = item.get("link") or ""
    key = f"paper:{(link or item.get('title') or '').lower()}"
    if key in seen:
        return None
    q = str(item.get("query") or "").strip()
    title = _clip(item.get("title") or "", 42)
    venue = item.get("venue") or "期刊"
    if item.get("kind") == "author":
        text = f"《{title}》——{q} 又发了一篇，在 {venue}。"
    else:
        text = f"《{title}》——{venue} 新挂的，跟「{q}」对得上。"
    return Event(
        id=key,
        category="paper",
        text=text,
        title=item.get("title") or "",
        url=link,
        priority=CATEGORIES["paper"]["priority"],
        mood="excited",
        accent=CATEGORIES["paper"]["accent"],
        created_at=item.get("published", ""),
        source=item.get("source") or "crossref",
        raw=item,
    )


def market_event(q: dict, heads: list[dict], seen: set[str] | None = None) -> Event | None:
    key = f"market:{q.get('code')}:{datetime.now():%Y-%m-%d}"
    if seen is not None and key in seen:
        return None
    pct = q.get("pct") or 0.0
    arrow = "涨" if pct >= 0 else "跌"
    tail = ""
    if heads:
        tail = "顺带看到：" + _clip(_tidy(heads[0].get("title")), 20)
    elif abs(pct) < 1:
        tail = "今天没什么风声。"
    text = f"「{q.get('name')}」今天{arrow} {abs(pct):.2f}%，收 {q.get('price'):.2f}。{tail}"
    return Event(
        id=key,
        category="market",
        text=text.strip(),
        title=q.get("name") or "",
        url=q.get("link") or "",
        priority=CATEGORIES["market"]["priority"],
        mood="think" if pct < 0 else "idle",
        accent=CATEGORIES["market"]["accent"],
        source="quote",
        raw={"quote": q, "news": heads},
    )


def link_event(item: dict, seen: set[str]) -> Event | None:
    """你盯的那个主页/博客更新了。"""
    link = item.get("link") or ""
    key = f"feed:{(link or item.get('title') or '').lower()}"
    if key in seen:
        return None
    return Event(
        id=key,
        category="news",
        text=f"{_clip(_tidy(item.get('title')), 36)} —— 你盯的那个主页更新了。",
        title=item.get("title") or "",
        url=link,
        priority=CATEGORIES["news"]["priority"],
        mood="idle",
        accent=CATEGORIES["news"]["accent"],
        source=item.get("venue") or "主页",
        raw=item,
    )


def news_event(item: dict, keyword: str, seen: set[str]) -> Event | None:
    link = item.get("link") or ""
    key = f"news:{(link or item.get('title') or '').lower()}"
    if key in seen:
        return None
    return Event(
        id=key,
        category="news",
        text=f"「{keyword}」这边有动静：{_clip(_tidy(item.get('title')), 34)}。",
        title=item.get("title") or "",
        url=link,
        priority=CATEGORIES["news"]["priority"],
        mood="idle",
        accent=CATEGORIES["news"]["accent"],
        source=item.get("source") or "bing",
        raw=item,
    )


@dataclass
class Event:
    id: str
    category: str
    text: str
    title: str = ""
    url: str = ""
    priority: int = 3
    mood: str = "idle"
    accent: str = "#003f27"
    created_at: str = ""
    source: str = "site"
    raw: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        data = asdict(self)
        data.pop("raw", None)
        return data


def _pick_line(category: str, seed: str, **kwargs) -> str:
    pool = LINES.get(category) or LINES["system"]
    index = int(hashlib.md5(seed.encode("utf-8")).hexdigest(), 16) % len(pool)
    line = pool[index]
    try:
        return line.format(**kwargs)
    except (KeyError, IndexError):
        return pool[0].format(**{k: kwargs.get(k, "") for k in ("title", "n", "actor")})


def classify(ntype: str, related_type: str = "") -> str:
    t = f"{ntype} {related_type}".lower()
    if "invit" in t or "assign" in t and "cancel" not in t:
        return "review_todo" if "reminder" in t else "invite"
    if "adjudicat" in t:
        return "invite"
    if "reminder" in t or "overdue" in t:
        return "review_todo"
    if "rework" in t or "revision" in t or "triage_rework" in t:
        return "rework"
    if "triage" in t or "resubmit" in t:
        return "rework"
    if "decision" in t or "accept" in t or "reject" in t or "publish" in t:
        return "decision"
    if "reply" in t or "mention" in t or "reaction" in t or "comment" in t or "floor" in t:
        return "reply"
    if "level" in t or "xp" in t or "gamification" in t or "rank" in t or "role_application" in t:
        return "level"
    if "follow" in t or "subscrib" in t:
        return "follow"
    if "claim" in t:
        return "claim"
    if "release" in t or "site." in t or "appeal" in t or "feedback" in t:
        return "system"
    return "system"


def notification_events(items: Iterable[dict], base_url: str, seen: set[str]) -> list[Event]:
    out: list[Event] = []
    for item in items:
        if not item or not item.get("id") and not item.get("title"):
            continue
        key = f"n:{item.get('id') or item.get('title')}"
        if key in seen:
            continue
        if not item.get("is_unread", True):
            continue
        category = classify(item.get("type", ""), item.get("related_type", ""))
        meta = CATEGORIES[category]
        title = item.get("title") or item.get("body") or "一条站内通知"
        text = _pick_line(category, key, title=title, n=1, actor=item.get("actor") or "有人")
        out.append(
            Event(
                id=key,
                category=category,
                text=text,
                title=title,
                url=_notification_url(item, base_url),
                priority=meta["priority"],
                mood=meta["mood"],
                accent=meta["accent"],
                created_at=item.get("created_at", ""),
                source="site",
                raw=item,
            )
        )
    return out


def _notification_url(item: dict, base_url: str) -> str:
    path = item.get("url_path") or ""
    if path.startswith("http"):
        return path
    if path:
        return base_url.rstrip("/") + "/" + path.lstrip("/")
    related_type = (item.get("related_type") or "").lower()
    rid = item.get("related_id") or ""
    if related_type == "resource" and rid:
        return f"{base_url.rstrip('/')}/catalog/{rid}"
    if related_type == "submission" and rid:
        return f"{base_url.rstrip('/')}/submissions?submission={rid}"
    if related_type == "review_assignment" and rid:
        return f"{base_url.rstrip('/')}/review?tab=assignments&assignment={rid}"
    if related_type in ("forum_topic", "forum_topic_reply") and rid:
        topic = str(rid).split(":")[0]
        return f"{base_url.rstrip('/')}/forum/{topic}"
    return f"{base_url.rstrip('/')}/me"


def review_pending_event(assignments: list[dict], base_url: str) -> Event | None:
    pending = []
    for a in assignments:
        status = str(a.get("status") or a.get("state") or "").lower()
        if status in ("", "pending", "accepted", "in_progress", "assigned", "invited"):
            pending.append(a)
    if not pending:
        return None
    n = len(pending)
    return Event(
        id=f"review-todo:{datetime.now():%Y-%m-%d}",
        category="review_todo",
        text=_pick_line("review_todo", f"rt{n}", n=n),
        title=f"{n} 篇待审",
        url=f"{base_url.rstrip('/')}/review?tab=assignments",
        priority=CATEGORIES["review_todo"]["priority"],
        mood="think",
        accent=CATEGORIES["review_todo"]["accent"],
        source="site",
    )


def rework_event(submissions: list[dict], base_url: str) -> Event | None:
    for s in submissions:
        status = str(s.get("status") or s.get("state") or "").lower()
        if "rework" in status or "revision" in status or "returned" in status:
            title = s.get("title") or s.get("short_title") or "一份稿子"
            rid = s.get("id") or s.get("submission_id") or ""
            return Event(
                id=f"rework:{rid}",
                category="rework",
                text=_pick_line("rework", f"rw{rid}", title=title),
                title=title,
                url=f"{base_url.rstrip('/')}/submissions?submission={rid}",
                priority=CATEGORIES["rework"]["priority"],
                mood="think",
                accent=CATEGORIES["rework"]["accent"],
                source="site",
            )
    return None


def daily_prompt_event(base_url: str, days_since_post: int | None = None) -> Event:
    if days_since_post is None:
        text = "稿纸还空着。写两百字也算开工。"
    elif days_since_post >= 3:
        text = f"{days_since_post} 天没发了。读者估计在猜你是不是跑了。"
    else:
        text = "今天再来一篇？灵感还热着，凉了就难捡。"
    return Event(
        id=f"daily-prompt:{datetime.now():%Y-%m-%d}",
        category="prompt",
        text=text,
        title="该动笔了",
        url=f"{base_url.rstrip('/')}/write",
        priority=4,
        mood="idle",
        accent=CATEGORIES["feed"]["accent"],
        source="system",
    )


def feed_events(items: Iterable[dict], base_url: str, seen: set[str], limit: int = 3) -> list[Event]:
    out: list[Event] = []
    for item in items:
        link = item.get("link") or ""
        key = f"feed:{link or item.get('title')}"
        if key in seen or not item.get("title"):
            continue
        out.append(
            Event(
                id=key,
                category="feed",
                text=_pick_line("feed", key, title=item["title"]),
                title=item["title"],
                url=link,
                priority=CATEGORIES["feed"]["priority"],
                mood="idle",
                accent=CATEGORIES["feed"]["accent"],
                created_at=item.get("published", ""),
                source="feed",
                raw=item,
            )
        )
        if len(out) >= limit:
            break
    return out


def digest_event(summary: str, items: list[dict], base_url: str) -> Event:
    return Event(
        id=f"digest:{datetime.now():%Y-%m-%d}",
        category="digest",
        text=summary,
        title="今日速览",
        url=f"{base_url.rstrip('/')}/",
        priority=CATEGORIES["digest"]["priority"],
        mood="think",
        accent=CATEGORIES["digest"]["accent"],
        source="ai" if summary else "system",
        raw={"items": items},
    )


def days_since(iso: str) -> int | None:
    if not iso:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(iso[:19], fmt)
            return max(0, (datetime.now() - dt).days)
        except ValueError:
            continue
    return None


def in_quiet_hours(quiet: list[str] | None) -> bool:
    if not quiet or len(quiet) != 2:
        return False
    try:
        start = datetime.strptime(quiet[0], "%H:%M").time()
        end = datetime.strptime(quiet[1], "%H:%M").time()
    except ValueError:
        return False
    now = datetime.now().time()
    if start <= end:
        return start <= now <= end
    return now >= start or now <= end