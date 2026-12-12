"""可选的 AI 层：任何 OpenAI 兼容接口都能用（豆包方舟、DeepSeek、OpenAI…）。

只做两件事：
1. 把生硬的通知改写成桌宠的一句人话；
2. 把一天的订阅内容压成两三句速览。
没配 key 或调用失败时自动退回模板台词，桌宠照常工作。
"""
from __future__ import annotations

import json

import requests

PERSONA_T = (
    "你是桌宠「{name}」，住在写作社区 Rubbish 的桌角，是个嘴有点损但真心关心人的室友。"
    "说话短、具体、有情绪，不超过 28 个字，像随口一句，可以带一点吐槽和口头语（啊、吧、诶、咯、嗯）。"
    "禁止：不要用「要不要」「让我们一起」「值得注意」这类引导句和书面腔，不要总结陈词，"
    "不要复述通知原文的格式，不用 emoji，不用感叹号堆情绪。"
    "举个好例子：「三篇稿子卡着呢，先挑最短那篇？」"
)


class AI:
    def __init__(self, cfg: dict) -> None:
        conf = cfg.get("ai", {})
        pet_name = (cfg.get("spirit", {}) or {}).get("name") or "纸团"
        self.persona = PERSONA_T.replace("{name}", str(pet_name))
        self.enabled = bool(conf.get("enabled") and conf.get("api_key") and conf.get("model"))
        self.base_url = (conf.get("base_url") or "").rstrip("/")
        self.model = conf.get("model") or ""
        self.api_key = conf.get("api_key") or ""
        self.rewrite = bool(conf.get("rewrite_notifications", True))
        self.digest = bool(conf.get("daily_digest", True))
        self._cache: dict[str, str] = {}

    def _chat(self, messages: list[dict], temperature: float = 0.7) -> str:
        if not self.enabled:
            return ""
        try:
            resp = requests.post(
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                data=json.dumps(
                    {
                        "model": self.model,
                        "messages": messages,
                        "temperature": temperature,
                        "max_tokens": 200,
                    }
                ),
                timeout=25,
            )
            resp.raise_for_status()
            payload = resp.json()
            return (payload["choices"][0]["message"]["content"] or "").strip()
        except (requests.RequestException, KeyError, IndexError, ValueError):
            return ""

    def rewrite_event(self, category_label: str, title: str, original: str) -> str:
        if not (self.enabled and self.rewrite):
            return ""
        key = f"{category_label}|{title}|{original}"
        if key in self._cache:
            return self._cache[key]
        text = self._chat(
            [
                {"role": "system", "content": self.persona},
                {
                    "role": "user",
                    "content": (
                        f"通知类型：{category_label}\n标题：{title}\n原文：{original}\n"
                        "把它改写成一句提醒，保留关键信息（谁、什么事、数字），只输出这一句。"
                    ),
                },
            ]
        )
        text = text.strip().strip("「」\"'")
        if text:
            self._cache[key] = text
        return text

    def summarize_digest(self, items: list[dict]) -> str:
        if not (self.enabled and self.digest) or not items:
            return ""
        lines = []
        for item in items[:8]:
            source = item.get("source", "")
            lines.append(f"- [{source}] {item.get('title', '')}：{item.get('summary', '')[:120]}")
        text = self._chat(
            [
                {"role": "system", "content": self.persona},
                {
                    "role": "user",
                    "content": (
                        "下面是今天订阅源里的内容。用两三句话概括今天最值得看的东西，"
                        "口语、不列表,只输出正文：\n" + "\n".join(lines)
                    ),
                },
            ],
            temperature=0.5,
        )
        return text.replace("\n", " ").strip()