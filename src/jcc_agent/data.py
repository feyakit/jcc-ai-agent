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
import time
import urllib.request
from pathlib import Path

from .config import CompConfig, UnitPlan

BASE = "https://www.dataj.cc"
CACHE = Path("var/jcc-data.json")
HEADERS = {
    "User-Agent": "jcc-ai-agent/0.1 (research; +https://github.com/feyakit/jcc-ai-agent)",
    "Accept-Language": "zh-CN",
}


def parse_initial_rows(html: str) -> list[dict]:
    """Extract the `initialRows` JSON array from a Next.js SSR page."""
    i = html.find("initialRows")
    if i < 0:
        raise ValueError("initialRows not found; page layout may have changed")
    j = html.find("[", i)
    frag = html[j:]
    # The payload is a JS string literal: unescape \" and \uXXXX, then
    # repair UTF-8 that unicode_escape turned into latin-1 mojibake.
    frag = frag.encode("utf-8").decode("unicode_escape")
    frag = frag.encode("latin1").decode("utf-8")
    rows, _ = json.JSONDecoder().raw_decode(frag)
    return rows


def fetch_rows(path: str, timeout: float = 20.0) -> list[dict]:
    req = urllib.request.Request(f"{BASE}{path}", headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        html = resp.read().decode("utf-8", errors="ignore")
    return parse_initial_rows(html)


def sync(cache: Path = CACHE) -> dict:
    data = {
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": BASE,
        "comps": fetch_rows("/comp"),
        "equips": fetch_rows("/equip"),
        "hexes": fetch_rows("/hex"),
    }
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def load_cache(cache: Path = CACHE) -> dict | None:
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    return None


def equip_name_map(data: dict) -> dict[str, str]:
    return {str(e["equipId"]): e["name"] for e in data.get("equips", [])}


def comp_to_config(comp: dict, data: dict) -> CompConfig:
    """Convert a dataj comp row into our decision-engine config."""
    names = equip_name_map(data)
    items_by_hero: dict[str, list[str]] = {}
    for eq in comp.get("equips", []):
        item = names.get(str(eq.get("equipId")))
        if item:
            items_by_hero.setdefault(str(eq.get("heroId")), []).append(item)
    units = []
    for h in comp.get("heroes", []):
        role = "carry" if h.get("isCarry") or h.get("isSubCarry") else "flex"
        units.append(UnitPlan(
            name=h["heroName"],
            cost=int(h.get("price") or 1),
            role=role,
            core=bool(h.get("isCore")),
            target_star=int(h.get("heroStarNum") or 2),
            items=items_by_hero.get(str(h.get("heroId")), []),
        ))
    return CompConfig(name=comp.get("name", "dataj-comp"), units=units)


def rank_comps(data: dict, top: int = 10) -> list[dict]:
    comps = sorted(data.get("comps", []),
                   key=lambda c: c.get("avgPlacement", 9))
    return comps[:top]


def augment_scores(data: dict, round_label: str | None = None) -> dict[str, float]:
    """Augment name -> score (higher better), optionally per round."""
    scores: dict[str, float] = {}
    for h in data.get("hexes", []):
        avg = h.get("avgPlacement")
        if round_label:
            for rs in h.get("roundStats", []):
                if rs.get("roundLabel") == round_label:
                    avg = rs.get("avgPlacement", avg)
        if avg is not None:
            scores[h["name"]] = round(9 - float(avg), 3)
    return scores


def pick_augment_by_data(options: list[str], data: dict,
                         round_label: str | None = None) -> int:
    scores = augment_scores(data, round_label)
    return max(range(len(options)), key=lambda i: scores.get(options[i], 0.0))
