"""Comp / strategy configuration (JSON, editable without code changes)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class UnitPlan:
    name: str
    cost: int
    role: str = "flex"          # tank / carry / support / flex
    core: bool = False          # must-buy when seen in shop
    target_star: int = 2
    items: list[str] = field(default_factory=list)


@dataclass
class CompConfig:
    name: str = "example-comp"
    units: list[UnitPlan] = field(default_factory=list)
    # stage -> (level to reach, gold floor to keep while rolling)
    level_plan: dict[str, list[int]] = field(default_factory=lambda: {
        "2": [4, 0], "3": [6, 20], "4": [8, 10], "5": [9, 0],
    })
    roll_below_hp: int = 35     # desperate roll threshold
    interest_cap: int = 50
    augment_keywords: list[str] = field(default_factory=list)

    @property
    def core_names(self) -> set[str]:
        return {u.name for u in self.units if u.core}

    @property
    def all_names(self) -> set[str]:
        return {u.name for u in self.units}

    def unit(self, name: str) -> UnitPlan | None:
        return next((u for u in self.units if u.name == name), None)


def load_comp(path: str | Path | None) -> CompConfig:
    if not path or not Path(path).exists():
        return CompConfig()
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    units = [UnitPlan(**u) for u in raw.pop("units", [])]
    return CompConfig(units=units, **raw)
