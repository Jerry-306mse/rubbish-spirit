"""Rubbish 站点 API 客户端。

两种登录态都认：账号密码换来的 access_token（Authorization: Bearer），
以及浏览器里那份 Cookie。
所有解析都做了容错——字段拿不准时宁可少显示，也不让整个轮询崩掉。
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any

import requests


class AuthError(RuntimeError):
    """Cookie 失效或未填写。"""


class ApiError(RuntimeError):
    pass


# 从浏览器复制 Cookie 时常见：带前缀、全角标点、换行、夹杂中文。
_FULLWIDTH = {
    ord("："): ":", ord("；"): ";", ord("＝"): "=", ord("，"): ",",
    ord("　"): " ", ord("（"): "(", ord("）"): ")",
    ord("“"): '"', ord("”"): '"', ord("‘"): "'", ord("’"): "'",
}


def clean_cookie(raw: str) -> str:
    """收拾粘贴进来的 Cookie；洗不干净就明确报错，别让它变成编码异常。"""
    text = (raw or "").strip()
    if text.lower().startswith("cookie:"):
        text = text[7:].strip()
    text = text.translate(_FULLWIDTH)
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return ""
    bad = [ch for ch in text if not (32 <= ord(ch) < 127)]
    if bad:
        raise ValueError(
            "Cookie 里混进了中文或全角字符（" + bad[0] + "），请从浏览器重新复制一遍"
        )
    return text


def _first(d: dict, *keys: str, default: Any = "") -> Any:
    for k in keys:
        if k in d and d[k] not in (None, "", [], {}):
            return d[k]
    return default


def _pick_list(payload: Any) -> list:
    """从各种可能的响应外壳里挖出列表。"""
    if isinstance(payload, list):
        return payload
    if not isinstance(payload, dict):
        return []
    for key in ("data", "items", "results", "list", "notifications", "rows", "records"):
        value = payload.get(key)
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            found = _pick_list(value)
            if found:
                return found
    return []


class RubbishClient:
    def __init__(self, base_url: str, cookie: str = "", timeout: int = 15) -> None:
        self.base = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 RubbishSpirit/0.1"
                ),
                "Accept": "application/json",
                "Referer": self.base + "/",
                "Origin": self.base,
            }
        )
        self.cookie = ""
        self.cookie_error = ""
        self.token = ""
        if cookie:
            try:
                self.set_cookie(cookie)
            except ValueError as exc:
                self.cookie_error = str(exc)

    # ---------- 基础 ----------
    def set_cookie(self, raw: str) -> None:
        value = clean_cookie(raw)
        if value:
            self.session.headers["Cookie"] = value
        else:
            self.session.headers.pop("Cookie", None)
        self.cookie = value
        self.cookie_error = ""

    def set_token(self, token: str) -> None:
        """账号密码登录换来的 access_token，比 Cookie 好维护。"""
        self.token = (token or "").strip()
        if self.token:
            self.session.headers["Authorization"] = f"Bearer {self.token}"
        else:
            self.session.headers.pop("Authorization", None)

    @property
    def has_cookie(self) -> bool:
        return bool(self.cookie)

    @property
    def has_auth(self) -> bool:
        return bool(self.cookie or self.token)

    def _request(self, method: str, path: str, **kwargs) -> Any:
        url = f"{self.base}/api{path}"
        resp = self.session.request(method, url, timeout=self.timeout, **kwargs)
        if resp.status_code in (401, 403):
            raise AuthError(f"{resp.status_code} 登录状态无效或已过期：{path}")
        if resp.status_code >= 400:
            raise ApiError(f"{resp.status_code} {path} {resp.text[:160]}")
        if not resp.content:
            return None
        try:
            return resp.json()
        except ValueError:
            return {"raw": resp.text}

    def get(self, path: str, **params) -> Any:
        return self._request("GET", path, params=params or None)

    def post(self, path: str, payload: dict | None = None) -> Any:
        return self._request("POST", path, json=payload or {})

    def patch(self, path: str, payload: dict | None = None) -> Any:
        return self._request("PATCH", path, json=payload or {})

    # ---------- 业务接口 ----------
    def me(self) -> dict:
        payload = self.get("/users/me")
        return payload if isinstance(payload, dict) else _pick_list(payload)[0] if _pick_list(payload) else {}

    def unread_count(self) -> int:
        payload = self.get("/notifications/unread-count")
        if isinstance(payload, (int, float)):
            return int(payload)
        if isinstance(payload, dict):
            for key in ("count", "unread", "unread_count", "total"):
                if isinstance(payload.get(key), (int, float)):
                    return int(payload[key])
                if isinstance(payload.get(key), dict):
                    inner = payload[key].get("count") or payload[key].get("unread")
                    if isinstance(inner, (int, float)):
                        return int(inner)
        if isinstance(payload, list):
            return len(payload)
        return 0

    def notifications(self, page: int = 1, size: int = 20) -> list[dict]:
        payload = self.get("/notifications", page=page, page_size=size)
        return [self.normalize_notification(n) for n in _pick_list(payload)]

    def mark_read(self, notification_id: Any) -> None:
        self.patch(f"/notifications/{notification_id}/read")

    def review_assignments(self) -> list[dict]:
        payload = self.get("/review/assignments/me")
        return _pick_list(payload)

    def review_workbench(self) -> dict:
        payload = self.get("/review/workbench")
        return payload if isinstance(payload, dict) else {}

    def my_submissions(self) -> list[dict]:
        payload = self.get("/submissions/me")
        return _pick_list(payload)

    def gamification(self) -> dict:
        payload = self.get("/gamification/me")
        return payload if isinstance(payload, dict) else {}

    def recommendations(self, limit: int = 8) -> list[dict]:
        payload = self.get("/recommendations/me", limit=limit)
        return _pick_list(payload)

    def catalog(self, limit: int = 10) -> list[dict]:
        payload = self.get("/catalog")
        items = _pick_list(payload)
        if limit and len(items) > limit:
            items = items[:limit]
        return items

    def site_feed(self, limit: int = 10) -> list[dict]:
        """站点公开 RSS，无需登录也能用。"""
        resp = self.session.get(f"{self.base}/feed.xml", timeout=self.timeout)
        resp.raise_for_status()
        return parse_rss(resp.text, limit=limit)

    # ---------- 归一化 ----------
    @staticmethod
    def normalize_notification(raw: dict) -> dict:
        if not isinstance(raw, dict):
            return {}
        ntype = str(_first(raw, "type", "kind", "event", default="")).strip()
        return {
            "id": _first(raw, "id", "notification_id", "uuid", default=""),
            "type": ntype,
            "title": str(_first(raw, "title", "subject", "name", default="")).strip(),
            "body": str(_first(raw, "body", "message", "content", "text", "detail", default="")).strip(),
            "created_at": str(_first(raw, "created_at", "createdAt", "time", "date", default="")),
            "read_at": _first(raw, "read_at", "readAt", "read", default=None),
            "related_type": str(_first(raw, "related_type", "relatedType", default="")),
            "related_id": str(_first(raw, "related_id", "relatedId", default="")),
            "actor": str(_first(raw, "actor_name", "actor", "sender", "from", default="")),
            "url_path": str(_first(raw, "url", "link", "path", default="")),
            "is_unread": _first(raw, "read_at", "readAt", default=None) in (None, "", False, 0),
        }


def parse_rss(xml_text: str, limit: int = 10) -> list[dict]:
    """解析 RSS2.0 / Atom，取出标题、链接、摘要、时间。"""
    items: list[dict] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return items

    ns = {"atom": "http://www.w3.org/2005/Atom"}

    for node in root.iter():
        tag = node.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        get = lambda name: (node.findtext(name) or node.findtext(f"atom:{name}", namespaces=ns) or "").strip()
        link = get("link")
        if not link:
            link_node = node.find("link")
            if link_node is not None:
                link = link_node.get("href") or ""
        summary = get("description") or get("summary") or get("content")
        summary = re.sub(r"<[^>]+>", "", summary or "").strip()
        items.append(
            {
                "title": get("title"),
                "link": link,
                "summary": summary[:280],
                "published": get("pubDate") or get("published") or get("updated"),
            }
        )
        if limit and len(items) >= limit:
            break
    return items