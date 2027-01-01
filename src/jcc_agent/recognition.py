"""Visual recognition: template matching for shop / bench / board units.

Templates are small PNG crops named after the unit, collected from real
calibration screenshots into calibration/templates/<unit>.png (or variants
like <unit>__2.png or calibration/templates/<unit>/*.png). Matching uses
BGR normalized cross-correlation to preserve cost-border and portrait color
cues; unknown slots return None rather than guessing.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from .regions import Region


def _unit_name_from_path(path: Path, root: Path) -> str:
    """Resolve unit name from `<unit>.png`, `<unit>__variant.png`, or `<unit>/*.png`."""
    if path.parent != root:
        return path.parent.name
    return path.stem.split("__", 1)[0]


class TemplateLibrary:
    def __init__(self, directory: str | Path = "calibration/templates"):
        self.templates: dict[str, np.ndarray] = {}
        self._entries: list[tuple[str, np.ndarray]] = []
        self._resize_cache: dict[tuple[int, int, int], np.ndarray] = {}
        d = Path(directory)
        if d.exists():
            paths = sorted(d.glob("*.png")) + sorted(d.glob("*/*.png"))
            for p in paths:
                img = cv2.imread(str(p), cv2.IMREAD_COLOR)
                if img is not None and img.size > 0:
                    name = _unit_name_from_path(p, d)
                    self._entries.append((name, img))
                    self.templates.setdefault(name, img)

    def __len__(self) -> int:
        return len(self.templates)

    def _fit_template(self, idx: int, tpl: np.ndarray, max_h: int, max_w: int,
                      scale: float = 1.0) -> np.ndarray | None:
        th, tw = tpl.shape[:2]
        eff_scale = scale
        if th * eff_scale > max_h or tw * eff_scale > max_w:
            eff_scale = min(max_h / th, max_w / tw)
        nh = max(1, int(round(th * eff_scale)))
        nw = max(1, int(round(tw * eff_scale)))
        if nh > max_h or nw > max_w:
            nh = min(nh, max_h)
            nw = min(nw, max_w)
        if nh < 4 or nw < 4:
            return None
        if nh == th and nw == tw:
            return tpl
        key = (idx, nh, nw)
        cached = self._resize_cache.get(key)
        if cached is None:
            interp = cv2.INTER_AREA if (nh < th or nw < tw) else cv2.INTER_LINEAR
            cached = cv2.resize(tpl, (nw, nh), interpolation=interp)
            self._resize_cache[key] = cached
        return cached

    def match(
        self,
        crop: np.ndarray | None,
        threshold: float = 0.72,
        scales: tuple[float, ...] = (1.0,),
    ) -> tuple[str | None, float]:
        if not self._entries or crop is None or crop.size == 0:
            return None, 0.0
        bgr = cv2.cvtColor(crop, cv2.COLOR_GRAY2BGR) if crop.ndim == 2 else crop
        ch, cw = bgr.shape[:2]
        best_name: str | None = None
        best_score = 0.0

        for idx, (name, tpl) in enumerate(self._entries):
            for scale in scales:
                fitted = self._fit_template(idx, tpl, ch, cw, scale)
                if fitted is None:
                    continue
                res = cv2.matchTemplate(bgr, fitted, cv2.TM_CCOEFF_NORMED)
                score = float(res.max())
                if score > best_score:
                    best_name, best_score = name, score
                    if best_score >= 0.995:
                        return best_name, best_score

        if best_score >= threshold:
            return best_name, best_score
        return None, best_score


def recognize_slots(
    frame: np.ndarray,
    regions: dict[str, Region],
    prefix: str,
    count: int,
    lib: TemplateLibrary,
    threshold: float = 0.72,
) -> list[str | None]:
    out: list[str | None] = []
    for i in range(count):
        region = regions.get(f"{prefix}_{i}")
        if region is None:
            out.append(None)
            continue
        name, _ = lib.match(region.crop(frame), threshold=threshold)
        out.append(name)
    return out


def board_cells(frame: np.ndarray, board: Region,
                rows: int = 4, cols: int = 7) -> list[tuple[int, int, np.ndarray]]:
    """Split the board region into (row, col, crop) equal-width odd-r hex approximations."""
    crop = board.crop(frame)
    h, w = crop.shape[:2]
    if h == 0 or w == 0:
        return []
    cell_w = w / (cols + 0.5)
    cell_h = h / rows
    cells = []
    for r in range(rows):
        offset = (0.5 * cell_w) if (r % 2) else 0.0
        y0 = int(round(r * cell_h))
        y1 = min(h, int(round((r + 1) * cell_h)))
        for c in range(cols):
            x0 = int(round(c * cell_w + offset))
            x1 = min(w, int(round((c + 1) * cell_w + offset)))
            cells.append((r, c, crop[y0:y1, x0:x1]))
    return cells


def extract_template(frame: np.ndarray, region: Region, out_path: str | Path) -> Path:
    """Crop a region from a calibration screenshot and save as a PNG template."""
    crop = region.crop(frame)
    if crop.size == 0:
        raise ValueError("region produced an empty crop")
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), crop)
    return out

