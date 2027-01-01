"""Comp / strategy configuration (JSON, editable without code changes)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, fields
from pathlib import Path


@dataclass
class UnitPlan:
    name: str
    cost: int
    role: str = "flex"          # tank / carry / support / flex
    core: bool = False          # must-buy when seen in shop
    target_star: int = 2
    items: list[str] = field(default_factory=list)

    @property
    def target_copies(self) -> int:
        """Total 1-star copies required to reach target_star (1->1, 2->3, 3->9)."""
        return 3 ** max(0, self.target_star - 1)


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

    def level_target_for_stage(self, stage: int) -> tuple[int, int]:
        """Return (target_level, gold_floor) for a stage, falling back cleanly."""
        key = str(stage)
        if key in self.level_plan:
            entry = self.level_plan[key]
            return int(entry[0]), int(entry[1])
        numeric = sorted(
            (int(k), v) for k, v in self.level_plan.items() if k.isdigit()
        )
        if not numeric:
            return 8, 10
        chosen = numeric[0][1]
        for s, entry in numeric:
            if s <= stage:
                chosen = entry
            else:
                break
        return int(chosen[0]), int(chosen[1])


_UNIT_FIELDS = {f.name for f in fields(UnitPlan)}
_COMP_FIELDS = {f.name for f in fields(CompConfig)} - {"units"}


def load_comp(path: str | Path | None) -> CompConfig:
    if not path or not Path(path).exists():
        return CompConfig()
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    units = [
        UnitPlan(**{k: v for k, v in u.items() if k in _UNIT_FIELDS})
        for u in raw.get("units", [])
    ]
    filtered = {k: v for k, v in raw.items() if k in _COMP_FIELDS}
    return CompConfig(units=units, **filtered)

