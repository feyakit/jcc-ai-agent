"""Visual recognition: template matching for shop / bench / board units.

Templates are small PNG crops named after the unit, collected from real
calibration screenshots into calibration/templates/<unit>.png. Matching is
normalized cross-correlation; unknown slots return None rather than guessing.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from .regions import Region


class TemplateLibrary:
    def __init__(self, directory: str | Path = "calibration/templates"):
        self.templates: dict[str, np.ndarray] = {}
        d = Path(directory)
        if d.exists():
            for p in sorted(d.glob("*.png")):
                img = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
                if img is not None:
                    self.templates[p.stem] = img

    def __len__(self) -> int:
        return len(self.templates)

    def match(self, crop: np.ndarray, threshold: float = 0.72) -> tuple[str | None, float]:
        if not self.templates or crop.size == 0:
            return None, 0.0
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
        best_name, best_score = None, 0.0
        for name, tpl in self.templates.items():
            if tpl.shape[0] > gray.shape[0] or tpl.shape[1] > gray.shape[1]:
                tpl = cv2.resize(tpl, (min(tpl.shape[1], gray.shape[1]),
                                        min(tpl.shape[0], gray.shape[0])))
            res = cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED)
            score = float(res.max())
            if score > best_score:
                best_name, best_score = name, score
        if best_score >= threshold:
            return best_name, best_score
        return None, best_score


def recognize_slots(frame: np.ndarray, regions: dict[str, Region],
                    prefix: str, count: int,
                    lib: TemplateLibrary) -> list[str | None]:
    out: list[str | None] = []
    for i in range(count):
        region = regions.get(f"{prefix}_{i}")
        if region is None:
            out.append(None)
            continue
        name, _ = lib.match(region.crop(frame))
        out.append(name)
    return out


def board_cells(frame: np.ndarray, board: Region,
                rows: int = 4, cols: int = 7) -> list[tuple[int, int, np.ndarray]]:
    """Split the board region into (row, col, crop) hex approximations."""
    crop = board.crop(frame)
    h, w = crop.shape[:2]
    cells = []
    for r in range(rows):
        offset = (w // cols // 2) if r % 2 else 0
        for c in range(cols):
            x0 = c * w // cols + offset
            x1 = min(w, (c + 1) * w // cols + offset)
            y0, y1 = r * h // rows, (r + 1) * h // rows
            cells.append((r, c, crop[y0:y1, x0:x1]))
    return cells
