"""Live Golden Spatula data from dataj.cc (public SSR pages).

Sources (Next.js server-rendered payloads, parsed from `initialRows`):
- https://www.dataj.cc/comp  ranked comps: heroes, traits, equips,
  win/top4/avg placement, sample counts, tier
- https://www.dataj.cc/equip item stats + recommended heroes
- https://www.dataj.cc/hex   augment stats incl. per-round breakdown

Data is cached to var/jcc-data.json; the game loop reads the cache so a
network hiccup never blocks a round. Respect the source: sync at most a
few times a day, keep the User-Agent honest.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from .config import CompConfig, UnitPlan

BASE = "https://www.dataj.cc"
CACHE = Path("var/jcc-data.json")
HEADERS = {
    "User-Agent": "jcc-ai-agent/0.1 (research; +https://github.com/feyakit/jcc-ai-agent)",
    "Accept-Language": "zh-CN",
}

_TANK_ITEMS = frozenset({
    "狂徒铠甲", "石像鬼石板甲", "棘刺背心", "巨龙之爪", "振奋盔甲",
    "日炎斗篷", "救赎", "坚定之心", "冕卫", "圣盾使的誓约",
    "薄暮法袍", "离子火花", "冰霜之心", "自适应头盔",
})


def _extract_js_string_tail(html: str, start: int) -> str:
    """Slice from `start` up to the closing unescaped double quote of a JS string literal."""
    n = len(html)
    idx = start
    while idx < n:
        ch = html[idx]
        if ch == "\\":
            idx += 2
            continue
        if ch == '"':
            break
        idx += 1
    return html[start:idx]


def parse_initial_rows(html: str) -> list[dict]:
    """Extract the `initialRows` JSON array from a Next.js SSR page."""
    i = html.find("initialRows")
    if i < 0:
        raise ValueError("initialRows not found; page layout may have changed")
    j = html.find("[", i)
    if j < 0:
        raise ValueError("initialRows array start '[' not found")

    decoder = json.JSONDecoder()
    # Fast path: unescaped JSON embedded directly (e.g. __NEXT_DATA__).
    try:
        rows, _ = decoder.raw_decode(html, j)
        if isinstance(rows, list):
            return rows
    except json.JSONDecodeError:
        pass

    # Next.js RSC push payload: JSON serialized inside a JS double-quoted string.
    escaped = _extract_js_string_tail(html, j)
    escaped = escaped.replace("\\'", "'")
    try:
        unescaped = json.loads(f'"{escaped}"')
    except json.JSONDecodeError as e:
        raise ValueError(f"failed to unescape initialRows payload: {e}") from e
    rows, _ = decoder.raw_decode(unescaped)
    if not isinstance(rows, list):
        raise ValueError("initialRows payload is not a JSON list")
    return rows


def fetch_rows(path: str, timeout: float = 20.0, retries: int = 2) -> list[dict]:
    url = f"{BASE}{path}"
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers=HEADERS)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                html = resp.read().decode("utf-8", errors="ignore")
            return parse_initial_rows(html)
        except (urllib.error.URLError, TimeoutError) as e:
            last_err = e
            if attempt < retries:
                time.sleep(0.5 * (attempt + 1))
    raise RuntimeError(f"failed to fetch {url}: {last_err}") from last_err


def sync(cache: Path = CACHE) -> dict:
    data = {
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": BASE,
        "comps": fetch_rows("/comp"),
        "equips": fetch_rows("/equip"),
        "hexes": fetch_rows("/hex"),
    }
    cache.parent.mkdir(parents=True, exist_ok=True)
    # Atomic write prevents corrupted cache on interrupted sync.
    fd, tmp = tempfile.mkstemp(dir=str(cache.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, cache)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return data


def load_cache(cache: Path = CACHE) -> dict | None:
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    return None


def equip_name_map(data: dict) -> dict[str, str]:
    return {
        str(e["equipId"]): e["name"]
        for e in data.get("equips", [])
        if "equipId" in e and "name" in e
    }


def _infer_role(hero: dict, items: list[str]) -> str:
    if hero.get("isCarry") or hero.get("isSubCarry"):
        return "carry"
    if hero.get("isTank") or hero.get("isMainTank"):
        return "tank"
    tank_count = sum(1 for item in items if item in _TANK_ITEMS)
    if tank_count >= 2 or (tank_count >= 1 and len(items) == 1):
        return "tank"
    return "flex"


def _infer_level_plan(units: list[UnitPlan]) -> dict[str, list[int]]:
    carries = [u for u in units if u.role == "carry"] or [u for u in units if u.core]
    if carries:
        max_carry_cost = max(u.cost for u in carries)
        if max_carry_cost <= 2:
            # Low-cost reroll comp: preserve economy at lv5/6.
            return {"2": [4, 30], "3": [6, 50], "4": [7, 30], "5": [8, 10]}
        if max_carry_cost == 3:
            # 3-cost reroll comp: slow-roll at lv7.
            return {"2": [4, 10], "3": [6, 30], "4": [7, 40], "5": [8, 10]}
    return {"2": [4, 0], "3": [6, 20], "4": [8, 10], "5": [9, 0]}


def comp_to_config(comp: dict, data: dict) -> CompConfig:
    """Convert a dataj comp row into our decision-engine config."""
    names = equip_name_map(data)
    items_by_hero: dict[str, list[str]] = {}
    for eq in comp.get("equips", []):
        item = names.get(str(eq.get("equipId")))
        if item:
            items_by_hero.setdefault(str(eq.get("heroId")), []).append(item)

    units: list[UnitPlan] = []
    seen: set[str] = set()
    for h in comp.get("heroes", []):
        hero_name = h.get("heroName")
        if not hero_name or hero_name in seen:
            continue
        seen.add(hero_name)
        items = items_by_hero.get(str(h.get("heroId")), [])
        role = _infer_role(h, items)
        is_core = bool(
            h.get("isCore")
            or h.get("isCarry")
            or (role == "tank" and len(items) >= 2)
        )
        units.append(UnitPlan(
            name=hero_name,
            cost=int(h.get("price") or 1),
            role=role,
            core=is_core,
            target_star=int(h.get("heroStarNum") or 2),
            items=items,
        ))
    return CompConfig(
        name=comp.get("name", "dataj-comp"),
        units=units,
        level_plan=_infer_level_plan(units),
    )


def rank_comps(data: dict, top: int = 10) -> list[dict]:
    comps = sorted(data.get("comps", []),
                   key=lambda c: c.get("avgPlacement", 9))
    return comps[:top]


def augment_scores(data: dict, round_label: str | None = None) -> dict[str, float]:
    """Augment name -> score (higher better), optionally per round."""
    scores: dict[str, float] = {}
    for h in data.get("hexes", []):
        name = h.get("name")
        if not name:
            continue
        avg = h.get("avgPlacement")
        if round_label:
            for rs in h.get("roundStats", []):
                if rs.get("roundLabel") == round_label:
                    avg = rs.get("avgPlacement", avg)
        if avg is not None:
            scores[name.strip()] = round(9 - float(avg), 3)
    return scores


def pick_augment_by_data(options: list[str], data: dict,
                         round_label: str | None = None) -> int:
    if not options:
        return -1
    scores = augment_scores(data, round_label)
    return max(range(len(options)), key=lambda i: scores.get(options[i].strip(), 0.0))

