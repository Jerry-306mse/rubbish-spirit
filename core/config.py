"""配置读写。所有可调参数都在项目根目录的 config.json 里。"""
from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path

def _app_root() -> Path:
    """配置和日志落在哪儿。

    装了安装版之后程序在 Program Files 里，那儿写不了东西，
    所以外壳会用 SPIRIT_HOME 指到用户目录（%APPDATA%\\纸团）。
    没这个变量时，打包版落在 exe 旁边，源码版落在项目根。
    """
    env = os.environ.get("SPIRIT_HOME", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


ROOT = _app_root()
CONFIG_PATH = ROOT / "config.json"
STATE_PATH = ROOT / "state.json"

DEFAULT: dict = {
    "site": {
        "base_url": "https://rubbish.argjiemi.cn",
        # 账号密码登录：填一次，token 到期自己换新的
        "username": "",
        # DPAPI 加密后的密码，别手改成明文（改了也认不出，重新在设置里登一次）
        "password_enc": "",
        # access_token，登录成功后自动写入
        "token": "",
        # 从浏览器复制整段 Cookie 头粘进来也行（备用；有这个就优先用 Cookie）
        "cookie": "",
        "poll_interval": 180,
        "notify_limit": 20,
    },
    "spirit": {
        "name": "纸团",
        "scale": 1.0,
        "always_on_top": True,
        "start_corner": "bottom-right",
        "quiet_hours": ["23:30", "07:30"],
        "bubble_seconds": 9,
        "max_bubble_per_poll": 3,
        "sound": False,
    },
    "ai": {
        "enabled": False,
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "model": "",
        "api_key": "",
        "rewrite_notifications": True,
        "daily_digest": True,
    },
    "feeds": {
        "enabled": True,
        "digest_time": "08:30",
        "site_feed": True,
        "keywords": [],
        "arxiv": [],
        "rss": [],
        "max_items_per_source": 5,
    },
    # 关注清单：每天早上按关键词/作者/股票号去查有没有新东西
    "watch": {
        "enabled": True,
        "time": "08:00",
        # journals: ["Nature", "arXiv"] —— 论文只在选中的期刊里找
        "journals": [],
        # keywords: ["锂电池", "固态电解质"] —— 在这些期刊里每天搜一遍
        "keywords": [],
        # authors: [{"q": "0000-0002-1825-0097"}] 或 [{"q": "颜宁", "affil": "清华大学"}]
        "authors": [],
        # links: ["https://www.zhihu.com/people/xxx", "https://某人的博客"]
        "links": [],
        # 旧字段，留着兼容老配置
        "papers": [],
        # stocks: ["600519", "宁德时代"]
        "stocks": [],
        # news: ["固态电池"]
        "news": [],
    },
    "bridge": {
        "enabled": True,
        "port": 8931,
        # 只给本机桌宠用就留 127.0.0.1；要开发板来取数据改成 0.0.0.0
        "host": "127.0.0.1",
    },
}


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def load(path: Path | None = None) -> dict:
    path = path or CONFIG_PATH
    if not path.exists():
        save(DEFAULT, path)
        return copy.deepcopy(DEFAULT)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        raw = {}
    return _merge(DEFAULT, raw)


def save(cfg: dict, path: Path | None = None) -> None:
    path = path or CONFIG_PATH
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")