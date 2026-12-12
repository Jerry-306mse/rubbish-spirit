"""本地状态：记住哪些通知已经播报过，避免重启后重复念。"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from .config import STATE_PATH

MAX_SEEN = 800


class Store:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or STATE_PATH
        self.data = {"seen": [], "last_digest": "", "unread": 0, "last_poll": "", "watch_report": {}}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self.data.update(raw)
        except (json.JSONDecodeError, OSError):
            pass

    def save(self) -> None:
        self.data["seen"] = self.data["seen"][-MAX_SEEN:]
        try:
            self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass

    @property
    def seen(self) -> set[str]:
        return set(self.data.get("seen", []))

    def mark_seen(self, ids: list[str]) -> None:
        seen = self.data.setdefault("seen", [])
        known = set(seen)
        for i in ids:
            if i and i not in known:
                seen.append(i)
                known.add(i)

    def digest_done_today(self) -> bool:
        return self.data.get("last_digest") == datetime.now().strftime("%Y-%m-%d")

    def mark_digest(self) -> None:
        self.data["last_digest"] = datetime.now().strftime("%Y-%m-%d")

    def watch_done_today(self) -> bool:
        return self.data.get("last_watch") == datetime.now().strftime("%Y-%m-%d")

    def mark_watch(self) -> None:
        self.data["last_watch"] = datetime.now().strftime("%Y-%m-%d")

    def touch_poll(self, unread: int) -> None:
        self.data["last_poll"] = datetime.now().isoformat(timespec="seconds")
        self.data["unread"] = unread