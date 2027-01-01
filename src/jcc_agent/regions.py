"""Normalized screen regions for HUD elements.

Coordinates are fractions of frame width/height (0..1) so calibration
survives resolution changes. Values below are placeholders to be replaced
from real calibration screenshots (see `jcc-agent grid`).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class Region:
    x0: float
    y0: float
    x1: float
    y1: float

    def crop(self, frame: np.ndarray) -> np.ndarray:
        h, w = frame.shape[:2]
        return frame[int(self.y0 * h):int(self.y1 * h), int(self.x0 * w):int(self.x1 * w)]

    def center_px(self, frame: np.ndarray) -> tuple[int, int]:
        h, w = frame.shape[:2]
        return int((self.x0 + self.x1) / 2 * w), int((self.y0 + self.y1) / 2 * h)


# Placeholder layout for landscape phone UI; calibrate before trusting.
DEFAULT_REGIONS: dict[str, Region] = {
    "gold": Region(0.60, 0.90, 0.66, 0.97),
    "level": Region(0.03, 0.90, 0.10, 0.97),
    "round": Region(0.44, 0.01, 0.56, 0.07),
    "hp": Region(0.90, 0.30, 0.99, 0.40),
    "shop_0": Region(0.20, 0.78, 0.32, 0.98),
    "shop_1": Region(0.33, 0.78, 0.45, 0.98),
    "shop_2": Region(0.46, 0.78, 0.58, 0.98),
    "shop_3": Region(0.59, 0.78, 0.71, 0.98),
    "shop_4": Region(0.72, 0.78, 0.84, 0.98),
    "board": Region(0.18, 0.12, 0.82, 0.62),
    **{f"bench_{i}": Region(0.16 + i * 0.075, 0.63, 0.23 + i * 0.075, 0.76)
       for i in range(9)},
    "btn_level_up": Region(0.03, 0.74, 0.14, 0.88),
    "btn_refresh": Region(0.86, 0.74, 0.97, 0.88),
}


def load_regions(path: str | Path | None) -> dict[str, Region]:
    if path and Path(path).exists():
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        return {k: Region(*v) for k, v in raw.items()}
    return dict(DEFAULT_REGIONS)


def save_regions(regions: dict[str, Region], path: str | Path) -> None:
    raw = {k: [r.x0, r.y0, r.x1, r.y1] for k, r in regions.items()}
    Path(path).write_text(json.dumps(raw, indent=2), encoding="utf-8")
