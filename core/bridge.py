"""本地 HTTP 接口：外壳（Electron / 开发板小屏）都从这里取数据。

  GET  /state            完整状态：未读数、待播报事件、历史、开关位
  GET  /murmur           纯文本，最新一句话（给小屏直接显示）
  GET  /events?limit=20  历史事件
  GET  /health           心跳
  POST /control          指令：refresh / digest / mute / demo / quit
  POST /push             {"text": "...", "title": "..."} 外部消息塞进桌宠

标准库实现，不引第三方依赖。
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable
from urllib.parse import parse_qs, urlparse


class Bridge:
    def __init__(
        self,
        port: int,
        snapshot: Callable[[], dict],
        push: Callable[[str, str], None],
        host: str = "127.0.0.1",
        control: Callable[[str, dict], dict] | None = None,
        logger=None,
    ) -> None:
        self.port = port
        self.host = host
        self.snapshot = snapshot
        self.push = push
        self.control = control
        self.log = logger or (lambda *a, **k: None)
        self._server: ThreadingHTTPServer | None = None

    def start(self) -> None:
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt, *args):
                bridge.log(f"bridge {fmt % args}")

            def _send(self, code: int, body: bytes, ctype="application/json; charset=utf-8"):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def _json(self, payload, code=200):
                self._send(code, json.dumps(payload, ensure_ascii=False).encode("utf-8"))

            def do_OPTIONS(self):
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Headers", "content-type")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self):
                parsed = urlparse(self.path)
                path = parsed.path.rstrip("/") or "/"
                data = bridge.snapshot()
                if path == "/state":
                    return self._json(data)
                if path == "/health":
                    return self._json(
                        {"ok": True, "unread": data.get("unread", 0), "updated_at": data.get("updated_at", "")}
                    )
                if path == "/murmur":
                    return self._send(200, (data.get("murmur") or "…").encode("utf-8"), "text/plain; charset=utf-8")
                if path == "/events":
                    limit = int((parse_qs(parsed.query).get("limit") or ["20"])[0])
                    return self._json({"unread": data.get("unread", 0), "events": data.get("events", [])[:limit]})
                return self._json({"error": "not found"}, 404)

            def do_POST(self):
                parsed = urlparse(self.path)
                path = parsed.path.rstrip("/")
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b"{}"
                try:
                    payload = json.loads(raw.decode("utf-8") or "{}")
                except ValueError:
                    return self._json({"error": "bad json"}, 400)

                if path == "/push":
                    text = str(payload.get("text") or "").strip()
                    if not text:
                        return self._json({"error": "text required"}, 400)
                    bridge.push(text, str(payload.get("title") or "外部消息"))
                    return self._json({"ok": True})

                if path == "/control":
                    action = str(payload.get("action") or "")
                    if not bridge.control or not action:
                        return self._json({"error": "no action"}, 400)
                    return self._json(bridge.control(action, payload))

                return self._json({"error": "not found"}, 404)

        try:
            self._server = ThreadingHTTPServer((self.host, self.port), Handler)
        except OSError as exc:
            self.log(f"bridge 端口 {self.port} 启动失败：{exc}")
            return
        threading.Thread(target=self._server.serve_forever, daemon=True, name="bridge").start()
        self.log(f"bridge 接口 http://{self.host}:{self.port}/state")

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()