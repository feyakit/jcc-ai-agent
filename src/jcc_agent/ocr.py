"""OCR for numeric HUD fields (gold / level / round / hp)."""

from __future__ import annotations

import re

import numpy as np

_engine = None


def _get_engine():
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR

        _engine = RapidOCR()
    return _engine


def read_text(crop: np.ndarray) -> str:
    result, _ = _get_engine()(crop)
    if not result:
        return ""
    return " ".join(item[1] for item in result)


def read_int(crop: np.ndarray) -> int | None:
    text = read_text(crop)
    digits = re.sub(r"\D", "", text)
    return int(digits) if digits else None
