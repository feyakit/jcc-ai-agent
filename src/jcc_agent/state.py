"""Game state snapshot produced by recognition, consumed by decisions."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_ROUND_RE = re.compile(r"(\d+)\s*[-_./:\s]\s*(\d+)")


@dataclass
class GameState:
    gold: int | None = None
    level: int | None = None
    hp: int | None = None
    round_text: str = ""
    shop: list[str | None] = field(default_factory=lambda: [None] * 5)
    bench: list[str | None] = field(default_factory=lambda: [None] * 9)
    board: list[str | None] = field(default_factory=list)
    item_bench: list[str | None] = field(default_factory=lambda: [None] * 10)
    equipped: dict[str, list[str]] = field(default_factory=dict)
    board_positions: dict[str, tuple[int, int]] = field(default_factory=dict)

    @property
    def stage(self) -> int | None:
        """Stage number from round text like '4-1' (tolerant to OCR noise)."""
        m = _ROUND_RE.search(self.round_text)
        if m:
            return int(m.group(1))
        head = self.round_text.split("-")[0].strip()
        return int(head) if head.isdigit() else None

    @property
    def sub_round(self) -> int | None:
        """Sub-round number from round text like '4-1' -> 1."""
        m = _ROUND_RE.search(self.round_text)
        return int(m.group(2)) if m else None

    @property
    def normalized_round(self) -> str:
        """Canonical 'stage-sub' string when parseable, else stripped text."""
        if self.stage is not None and self.sub_round is not None:
            return f"{self.stage}-{self.sub_round}"
        return self.round_text.strip()

    @property
    def free_bench_slots(self) -> int:
        return sum(1 for u in self.bench if u is None)

