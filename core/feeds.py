"""外部信源：arXiv、任意 RSS、以及站点自己的公开 feed。

知乎 / 公众号 / 个人主页这类没有公开接口的，用 RSSHub 转一层 RSS 再填进配置即可。
"""
from __future__ import annotations

import urllib.parse

import requests

from .rubbish_api import parse_rss

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) RubbishSpirit/0.1"


def arxiv(categories: list[str], keywords: list[str] | None = None, limit: int = 8) -> list[dict]:
    """按 arXiv 分类 + 关键词抓最新提交。"""
    if not categories:
        return []
    query = " OR ".join(f"cat:{c}" for c in categories)
    if keywords:
        kw = " OR ".join(f'all:"{k}"' for k in keywords)
        query = f"({query}) AND ({kw})"
    params = {
        "search_query": query,
        "start": 0,
        "max_results": limit,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
    }
    url = "http://export.arxiv.org/api/query?" + urllib.parse.urlencode(params)
    try:
        resp = requests.get(url, timeout=20, headers={"User-Agent": UA})
        resp.raise_for_status()
        items = parse_rss(resp.text, limit=limit)
    except (requests.RequestException, ValueError):
        return []
    for item in items:
        item["source"] = "arXiv"
    return items


def rss(url: str, limit: int = 8, source: str = "") -> list[dict]:
    try:
        resp = requests.get(url, timeout=20, headers={"User-Agent": UA})
        resp.raise_for_status()
        items = parse_rss(resp.text, limit=limit)
    except (requests.RequestException, ValueError):
        return []
    for item in items:
        item["source"] = source or urllib.parse.urlparse(url).netloc
    return items


def collect(cfg: dict, limit_per_source: int = 5) -> list[dict]:
    """按配置把所有外部信源收一遍。"""
    feeds = cfg.get("feeds", {})
    if not feeds.get("enabled"):
        return []
    items: list[dict] = []
    items += arxiv(feeds.get("arxiv") or [], feeds.get("keywords") or [], limit=limit_per_source)
    for url in feeds.get("rss") or []:
        items += rss(url, limit=limit_per_source)
    return items