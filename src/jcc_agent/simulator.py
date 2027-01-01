"""Simplified combat simulator for positioning search.

Deliberately approximate: units have hp/dps/range, walk toward the nearest
enemy (hex distance), focus fire emerges from shared targeting. Skills,
items and traits are folded into effective hp/dps multipliers. Accuracy
is far below the real game; the point is ranking candidate positionings,
not predicting exact outcomes.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SimUnit:
    name: str
    team: int            # 0 ours, 1 enemy
    row: int             # 0..7 across both boards (enemy rows mirrored)
    col: int             # 0..6
    hp: float = 1000.0
    dps: float = 100.0
    attack_range: int = 1

    @property
    def alive(self) -> bool:
        return self.hp > 0


def hex_dist(a: SimUnit, b: SimUnit) -> int:
    return max(abs(a.row - b.row), abs(a.col - b.col),
               abs((a.row - a.col) - (b.row - b.col)))


def simulate(units: list[SimUnit], max_ticks: int = 300, dt: float = 0.1) -> dict:
    """Return {'winner': 0|1|None, 'remaining_hp': {0: x, 1: y}, 'ticks': n}."""
    units = [SimUnit(u.name, u.team, u.row, u.col, u.hp, u.dps, u.attack_range)
             for u in units]
    for tick in range(max_ticks):
        alive = [u for u in units if u.alive]
        teams = {u.team for u in alive}
        if len(teams) <= 1:
            return {"winner": teams.pop() if teams else None,
                    "remaining_hp": {t: sum(u.hp for u in alive if u.team == t)
                                     for t in (0, 1)},
                    "ticks": tick}
        damage: dict[int, float] = {}
        for u in alive:
            enemies = [e for e in alive if e.team != u.team]
            target = min(enemies, key=lambda e: hex_dist(u, e))
            if hex_dist(u, target) <= u.attack_range:
                damage[id(target)] = damage.get(id(target), 0.0) + u.dps * dt
            else:
                # step toward target
                u.row += (target.row > u.row) - (target.row < u.row)
                u.col += (target.col > u.col) - (target.col < u.col)
        for u in alive:
            u.hp -= damage.get(id(u), 0.0)
    hp = {t: sum(max(u.hp, 0) for u in units if u.team == t) for t in (0, 1)}
    return {"winner": 0 if hp[0] > hp[1] else 1, "remaining_hp": hp,
            "ticks": max_ticks}
