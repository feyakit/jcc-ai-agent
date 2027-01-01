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
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path


class AIUnavailable(RuntimeError):
    pass


def config_summary() -> dict[str, str | bool]:
    base = os.environ.get("JCC_AI_BASE_URL", "https://api.deepseek.com/v1").rstrip("/")
    model = os.environ.get("JCC_AI_MODEL", "deepseek-chat")
    return {"configured": bool(os.environ.get("JCC_AI_API_KEY")),
            "base_url": base, "model": model}


def configured() -> bool:
    return bool(os.environ.get("JCC_AI_API_KEY"))


def chat(prompt: str, system: str = "你是金铲铲之战教练，回答简洁直接。",
         timeout: float = 30.0, retries: int = 1) -> str:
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
    }).encode("utf-8")

    last_err: Exception | None = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(
            f"{base}/chat/completions", data=payload,
            headers={"Authorization": f"Bearer {key}",
                     "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            choices = data.get("choices") or []
            if not choices or "message" not in choices[0]:
                raise AIUnavailable(f"unexpected API response: {str(data)[:200]}")
            return str(choices[0]["message"].get("content", "")).strip()
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="ignore")[:240]
            last_err = AIUnavailable(f"HTTP {e.code} from {base}: {body}")
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(0.8 * (attempt + 1))
                continue
            raise last_err from e
        except (urllib.error.URLError, TimeoutError) as e:
            last_err = AIUnavailable(f"request failed to {base}: {e}")
            if attempt < retries:
                time.sleep(0.8 * (attempt + 1))
                continue
            raise last_err from e
    raise last_err or AIUnavailable("AI request failed")


def pick_augment(options: list[str], context: str) -> str:
    return chat(
        f"局面：{context}\n海克斯三选一：{options}\n"
        "只回复你选的那个海克斯名字，再用一句话说理由。")


def recommend_comp(rankings_text: str, preference: str = "") -> str:
    return chat(
        f"当前版本阵容排行（dataj.cc 实时数据）：\n{rankings_text}\n"
        f"玩家偏好：{preference or '无'}\n"
        "推荐一套最适合单阵容运营上分的，说明理由和运营节奏（升人口/搜牌时机）。")


def summarize_replay(path: str | Path, max_events: int = 25) -> str:
    """Distill a JSONL replay log into a compact stats + timeline summary."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"replay file not found: {p}")

    records = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue

    if not records:
        return "回放日志为空。"

    action_counts: Counter[str] = Counter()
    golds: list[int] = []
    hps: list[int] = []
    levels: list[int] = []
    rounds_seen: list[str] = []
    events: list[str] = []

    for idx, rec in enumerate(records):
        st = rec.get("state") or {}
        if isinstance(st.get("gold"), int):
            golds.append(st["gold"])
        if isinstance(st.get("hp"), int):
            hps.append(st["hp"])
        if isinstance(st.get("level"), int):
            levels.append(st["level"])
        rt = str(st.get("round_text") or "").strip()
        if rt and (not rounds_seen or rounds_seen[-1] != rt):
            rounds_seen.append(rt)

        acts = rec.get("actions") or []
        non_hold = []
        for a in acts:
            kind = a.get("kind", "unknown")
            action_counts[kind] += 1
            if kind != "hold":
                non_hold.append(f"{kind}({a.get('reason', '')})")
        if non_hold and len(events) < max_events:
            events.append(
                f"#{idx} round={rt or '?'} lv={st.get('level')} "
                f"gold={st.get('gold')} hp={st.get('hp')} -> {', '.join(non_hold)}"
            )

    lines = [
        f"总记录帧数: {len(records)}",
        f"回合进程: {' -> '.join(rounds_seen[:20]) or '未知'}",
        f"动作统计: {dict(action_counts)}",
    ]
    if golds:
        lines.append(f"金币统计: min={min(golds)}, avg={sum(golds)/len(golds):.1f}, max={max(golds)}")
    if levels:
        lines.append(f"等级范围: {min(levels)} -> {max(levels)}")
    if hps:
        lines.append(f"血量变化: {hps[0]} -> {hps[-1]} (min={min(hps)})")
    if events:
        lines.append("关键操作:")
        lines.extend(f"  {e}" for e in events)
    return "\n".join(lines)


def review_game(replay_summary: str) -> str:
    return chat(f"这是本局回放摘要：\n{replay_summary}\n"
                "指出三个最关键的失误和下次怎么改。")

