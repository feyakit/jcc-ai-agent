"""Game state snapshot produced by recognition, consumed by decisions."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class GameState:
    gold: int | None = None
    level: int | None = None
    hp: int | None = None
    round_text: str = ""
    shop: list[str | None] = field(default_factory=lambda: [None] * 5)
    bench: list[str | None] = field(default_factory=lambda: [None] * 9)
    board: list[str | None] = field(default_factory=list)

    @property
    def stage(self) -> int | None:
        """Stage number from round text like '4-1'."""
        head = self.round_text.split("-")[0].strip()
        return int(head) if head.isdigit() else None
