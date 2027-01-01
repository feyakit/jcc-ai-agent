"""OCR for numeric HUD fields (gold / level / round / hp)."""

from __future__ import annotations

import re

import cv2
import numpy as np

_engine = None
_INT_RE = re.compile(r"\d+")
_ROUND_RE = re.compile(r"(\d+)\s*[-_./:\s]\s*(\d+)")


def _get_engine():
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR

        _engine = RapidOCR()
    return _engine


def preprocess_crop(crop: np.ndarray, min_height: int = 48, pad: int = 8) -> np.ndarray:
    """Upscale tiny HUD crops and pad borders for reliable text detection."""
    img = crop
    h, w = img.shape[:2]
    if h > 0 and h < min_height:
        scale = min_height / h
        img = cv2.resize(
            img,
            (max(1, int(round(w * scale))), min_height),
            interpolation=cv2.INTER_CUBIC,
        )
    if pad > 0:
        img = cv2.copyMakeBorder(img, pad, pad, pad, pad, cv2.BORDER_REPLICATE)
    return img


def _contrast_fallback(img: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return binary


def read_text(crop: np.ndarray | None, preprocess: bool = True) -> str:
    if crop is None or crop.size == 0:
        return ""
    engine = _get_engine()
    img = preprocess_crop(crop) if preprocess else crop
    result, _ = engine(img)
    if not result and preprocess:
        result, _ = engine(_contrast_fallback(img))
    if not result:
        return ""
    return " ".join(item[1] for item in result).strip()


def parse_int(
    text: str,
    min_val: int | None = None,
    max_val: int | None = None,
) -> int | None:
    """Extract the first integer token from OCR text and validate optional bounds."""
    m = _INT_RE.search(text)
    if not m:
        return None
    val = int(m.group(0))
    if min_val is not None and val < min_val:
        return None
    if max_val is not None and val > max_val:
        return None
    return val


def parse_round(text: str) -> str:
    """Normalize round OCR output like '4 - 1' or '4_1' into '4-1'."""
    m = _ROUND_RE.search(text)
    if m:
        return f"{int(m.group(1))}-{int(m.group(2))}"
    return text.strip()


def read_int(
    crop: np.ndarray | None,
    min_val: int | None = None,
    max_val: int | None = None,
) -> int | None:
    return parse_int(read_text(crop), min_val=min_val, max_val=max_val)


def read_round(crop: np.ndarray | None) -> str:
    return parse_round(read_text(crop))

