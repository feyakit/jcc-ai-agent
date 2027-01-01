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
        y0 = max(0, min(h, int(round(self.y0 * h))))
        y1 = max(y0, min(h, int(round(self.y1 * h))))
        x0 = max(0, min(w, int(round(self.x0 * w))))
        x1 = max(x0, min(w, int(round(self.x1 * w))))
        return frame[y0:y1, x0:x1]

    def center_px(self, frame: np.ndarray) -> tuple[int, int]:
        h, w = frame.shape[:2]
        cx = max(0, min(w - 1, int(round((self.x0 + self.x1) / 2 * w))))
        cy = max(0, min(h - 1, int(round((self.y0 + self.y1) / 2 * h))))
        return cx, cy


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
    **{f"item_{i}": Region(0.01 + (i % 2) * 0.045, 0.22 + (i // 2) * 0.09,
                           0.05 + (i % 2) * 0.045, 0.30 + (i // 2) * 0.09)
       for i in range(10)},
    **{f"opponent_{i}": Region(0.92, 0.10 + i * 0.09, 0.99, 0.18 + i * 0.09)
       for i in range(7)},
    "btn_level_up": Region(0.03, 0.74, 0.14, 0.88),
    "btn_refresh": Region(0.86, 0.74, 0.97, 0.88),
}


def board_cell_center_px(
    frame: np.ndarray,
    board: Region,
    row: int,
    col: int,
    rows: int = 4,
    cols: int = 7,
) -> tuple[int, int]:
    """Return pixel center (x, y) of a (row, col) hex cell within the board region."""
    h, w = frame.shape[:2]
    bx0 = max(0, min(w, int(round(board.x0 * w))))
    bx1 = max(bx0, min(w, int(round(board.x1 * w))))
    by0 = max(0, min(h, int(round(board.y0 * h))))
    by1 = max(by0, min(h, int(round(board.y1 * h))))
    bw, bh = max(1, bx1 - bx0), max(1, by1 - by0)

    r = max(0, min(rows - 1, row))
    c = max(0, min(cols - 1, col))
    cell_w = bw / (cols + 0.5)
    cell_h = bh / rows
    offset = (0.5 * cell_w) if (r % 2) else 0.0
    cx = bx0 + int(round((c + 0.5) * cell_w + offset))
    cy = by0 + int(round((r + 0.5) * cell_h))
    return max(0, min(w - 1, cx)), max(0, min(h - 1, cy))


def load_regions(path: str | Path | None) -> dict[str, Region]:
    regions = dict(DEFAULT_REGIONS)
    if path and Path(path).exists():
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        for k, v in raw.items():
            regions[k] = Region(*v)
    return regions


def save_regions(regions: dict[str, Region], path: str | Path) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = {k: [r.x0, r.y0, r.x1, r.y1] for k, r in regions.items()}
    out.write_text(json.dumps(raw, indent=2), encoding="utf-8")


