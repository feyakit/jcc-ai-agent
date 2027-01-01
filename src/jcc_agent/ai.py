"""Optional LLM coach (OpenAI-compatible API).

Where AI actually plugs in — and where it deliberately does not:
- NOT in the per-round loop: buy/level/roll decisions are local rules
  (millisecond, free, deterministic), positioning is simulator search.
- YES for low-frequency judgement: augment arbitration when data scores
  are close, comp selection from live rankings, post-game review.

Configure via environment (never commit keys):
  JCC_AI_BASE_URL   e.g. https://wb.feyakit.dpdns.org/v1  (own gateway)
                    or https://api.deepseek.com/v1, https://dashscope.aliyuncs.com/compatible-mode/v1
  JCC_AI_API_KEY    your key
  JCC_AI_MODEL      e.g. deepseek-v4.1-flash / qwen-plus / gemini-2.5-flash
"""

from __future__ import annotations

import json
import os
import urllib.request


class AIUnavailable(RuntimeError):
    pass


def configured() -> bool:
    return bool(os.environ.get("JCC_AI_API_KEY"))


def chat(prompt: str, system: str = "你是金铲铲之战教练，回答简洁直接。",
         timeout: float = 30.0) -> str:
    key = os.environ.get("JCC_AI_API_KEY")
    if not key:
        raise AIUnavailable(
            "JCC_AI_API_KEY not set; export JCC_AI_BASE_URL / JCC_AI_API_KEY / JCC_AI_MODEL")
    base = os.environ.get("JCC_AI_BASE_URL", "https://api.deepseek.com/v1").rstrip("/")
    model = os.environ.get("JCC_AI_MODEL", "deepseek-chat")
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": prompt}],
        "temperature": 0.3,
    }).encode()
    req = urllib.request.Request(
        f"{base}/chat/completions", data=payload,
        headers={"Authorization": f"Bearer {key}",
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode())
    return data["choices"][0]["message"]["content"].strip()


def pick_augment(options: list[str], context: str) -> str:
    return chat(
        f"局面：{context}\n海克斯三选一：{options}\n"
        "只回复你选的那个海克斯名字，再用一句话说理由。")


def recommend_comp(rankings_text: str, preference: str = "") -> str:
    return chat(
        f"当前版本阵容排行（dataj.cc 实时数据）：\n{rankings_text}\n"
        f"玩家偏好：{preference or '无'}\n"
        "推荐一套最适合单阵容运营上分的，说明理由和运营节奏（升人口/搜牌时机）。")


def review_game(replay_summary: str) -> str:
    return chat(f"这是本局回放摘要：\n{replay_summary}\n"
                "指出三个最关键的失误和下次怎么改。")
