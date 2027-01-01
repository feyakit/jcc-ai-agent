"""Opponent board scouting, lobby tracking, and threat analysis.

Converts observed 4x7 opponent boards into mirrored simulator units, tracks
matchup history (TFT/JCC matchmaking protection), detects contested comp units,
and ranks the most likely / dangerous next opponents for positioning search.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from .config import CompConfig
from .recognition import TemplateLibrary, board_cells
from .regions import Region
from .simulator import SimUnit

_STAR_MULT = {1: 1.0, 2: 1.8, 3: 3.2}


@dataclass
class BoardUnit:
    name: str
    row: int                    # 0..3 (0 = frontline, 3 = backline)
    col: int                    # 0..6
    star: int = 1
    role: str = "flex"          # tank / carry / support / flex
    cost: int = 1
    items: list[str] = field(default_factory=list)
    confidence: float = 1.0


@dataclass
class OpponentSnapshot:
    opponent_id: str
    units: list[BoardUnit] = field(default_factory=list)
    round_text: str = ""
    hp: int | None = None
    ts: float = field(default_factory=time.time)
    alive: bool = True

    @property
    def unit_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for u in self.units:
            # 2-star represents 3 copies in pool, 3-star represents 9 copies.
            copies = 3 ** max(0, u.star - 1)
            counts[u.name] = counts.get(u.name, 0) + copies
        return counts

    @property
    def power_score(self) -> float:
        total = 0.0
        for u in self.units:
            star_m = _STAR_MULT.get(u.star, 1.0)
            item_m = 1.0 + 0.25 * len(u.items)
            total += max(1, u.cost) * star_m * item_m
        return round(total, 2)

    @property
    def carry_side(self) -> str:
        """Dominant side ('left' / 'center' / 'right') of opponent carries/backline."""
        carries = [u for u in self.units if u.role == "carry"]
        focus = carries or [u for u in self.units if u.row >= 2] or self.units
        if not focus:
            return "center"
        avg_col = sum(u.col for u in focus) / len(focus)
        if avg_col < 2.5:
            return "left"
        if avg_col > 3.5:
            return "right"
        return "center"


def mirror_enemy_pos(row: int, col: int, flip_cols: bool = True) -> tuple[int, int]:
    """Mirror an opponent's 4x7 board cell (0=front, 3=back) into simulator enemy rows 4..7."""
    r = max(0, min(3, row))
    c = max(0, min(6, col))
    return 4 + r, (6 - c) if flip_cols else c


def unit_to_sim(
    unit: BoardUnit,
    team: int,
    mirror: bool = False,
    flip_cols: bool = True,
    comp: CompConfig | None = None,
) -> SimUnit:
    """Convert a BoardUnit into an approximate SimUnit for combat simulation."""
    role = unit.role
    cost = unit.cost
    if comp is not None:
        plan = comp.unit(unit.name)
        if plan is not None:
            if role == "flex":
                role = plan.role
            if cost <= 1:
                cost = plan.cost

    star_m = _STAR_MULT.get(unit.star, 1.0)
    cost_m = 0.85 + 0.15 * max(1, min(5, cost))
    item_m = 1.0 + 0.18 * len(unit.items)

    if role == "tank":
        base_hp, base_dps, atk_range = 1350.0, 55.0, 1
    elif role == "carry":
        base_hp, base_dps, atk_range = 750.0, 145.0, 4
    elif role == "support":
        base_hp, base_dps, atk_range = 850.0, 80.0, 3
    else:
        base_hp, base_dps, atk_range = 1000.0, 95.0, 2

    if mirror:
        row, col = mirror_enemy_pos(unit.row, unit.col, flip_cols=flip_cols)
    else:
        row, col = max(0, min(3, unit.row)), max(0, min(6, unit.col))

    return SimUnit(
        name=unit.name,
        team=team,
        row=row,
        col=col,
        hp=round(base_hp * star_m * cost_m * item_m, 1),
        dps=round(base_dps * star_m * cost_m * item_m, 1),
        attack_range=atk_range,
    )


def snapshot_to_sim_units(
    snapshot: OpponentSnapshot,
    comp: CompConfig | None = None,
    flip_cols: bool = True,
) -> list[SimUnit]:
    """Convert an OpponentSnapshot into mirrored team=1 SimUnits."""
    return [
        unit_to_sim(u, team=1, mirror=True, flip_cols=flip_cols, comp=comp)
        for u in snapshot.units
    ]


def _hero_meta_map(data: dict | None) -> dict[str, tuple[int, str]]:
    """Build hero_name -> (cost, inferred_role) lookup from cached dataj data."""
    if not data:
        return {}
    meta: dict[str, tuple[int, str]] = {}
    for comp_row in data.get("comps", []):
        for h in comp_row.get("heroes", []):
            name = h.get("heroName")
            if not name or name in meta:
                continue
            cost = int(h.get("price") or 1)
            if h.get("isCarry") or h.get("isSubCarry"):
                role = "carry"
            elif h.get("isTank") or h.get("isMainTank"):
                role = "tank"
            else:
                role = "flex"
            meta[name] = (cost, role)
    return meta


def recognize_board(
    frame: np.ndarray,
    board_region: Region,
    lib: TemplateLibrary,
    threshold: float = 0.72,
    comp: CompConfig | None = None,
    data: dict | None = None,
) -> list[BoardUnit]:
    """Detect all units on a 4x7 board region via template matching."""
    if len(lib) == 0:
        return []
    meta = _hero_meta_map(data)
    units: list[BoardUnit] = []
    for r, c, crop in board_cells(frame, board_region):
        name, score = lib.match(crop, threshold=threshold)
        if name is None:
            continue
        cost, role = meta.get(name, (1, "flex"))
        if comp is not None:
            plan = comp.unit(name)
            if plan is not None:
                cost, role = plan.cost, plan.role
        units.append(BoardUnit(
            name=name,
            row=r,
            col=c,
            star=1,
            role=role,
            cost=cost,
            confidence=round(score, 3),
        ))
    return units


def scout_lobby_targets(
    frame: np.ndarray,
    regions: dict[str, Region],
    count: int = 7,
) -> list[tuple[str, tuple[int, int]]]:
    """Return (opponent_id, (x, y)) tap targets for sidebar scouting sweeps."""
    targets: list[tuple[str, tuple[int, int]]] = []
    for i in range(count):
        key = f"opponent_{i}"
        reg = regions.get(key)
        if reg is not None:
            targets.append((key, reg.center_px(frame)))
    return targets


class ScoutTracker:
    """Tracks up to 7 lobby opponents, matchup protection, and contested comp units."""

    def __init__(self) -> None:
        self.opponents: dict[str, OpponentSnapshot] = {}
        self.recent_fought: list[str] = []

    def record(
        self,
        opponent_id: str,
        units: list[BoardUnit],
        round_text: str = "",
        hp: int | None = None,
        alive: bool = True,
    ) -> OpponentSnapshot:
        is_alive = alive and (hp is None or hp > 0)
        snap = OpponentSnapshot(
            opponent_id=opponent_id,
            units=list(units),
            round_text=round_text,
            hp=hp,
            alive=is_alive,
        )
        self.opponents[opponent_id] = snap
        return snap

    def mark_fought(self, opponent_id: str) -> None:
        if opponent_id in self.recent_fought:
            self.recent_fought.remove(opponent_id)
        self.recent_fought.append(opponent_id)
        # Keep at most 4 recent opponents (TFT/JCC protection pool).
        self.recent_fought = self.recent_fought[-4:]

    def mark_eliminated(self, opponent_id: str) -> None:
        snap = self.opponents.get(opponent_id)
        if snap is not None:
            snap.alive = False
            snap.hp = 0
        # Eliminations reset the matchmaking protection pool in TFT/JCC.
        self.recent_fought.clear()

    def alive_opponents(self) -> list[OpponentSnapshot]:
        return [s for s in self.opponents.values() if s.alive]

    def likely_next_opponents(self, max_count: int = 3) -> list[OpponentSnapshot]:
        """Return alive opponents eligible as the next matchup, strongest first."""
        alive = [s for s in self.alive_opponents() if s.units]
        if not alive:
            return []
        # TFT/JCC protection window shrinks as players are eliminated.
        n_alive = len(alive)
        if n_alive >= 5:
            protected = set(self.recent_fought[-3:])
        elif n_alive == 4:
            protected = set(self.recent_fought[-2:])
        elif n_alive >= 2:
            protected = set(self.recent_fought[-1:])
        else:
            protected = set()

        eligible = [s for s in alive if s.opponent_id not in protected]
        pool = eligible or alive
        pool.sort(key=lambda s: (-s.power_score, -s.ts))
        return pool[:max_count]

    def contested_units(self, comp: CompConfig) -> dict[str, int]:
        """Count copies of our comp's units currently held on alive opponents' boards."""
        contested: dict[str, int] = {}
        wanted = comp.all_names
        for snap in self.alive_opponents():
            for name, copies in snap.unit_counts.items():
                if name in wanted:
                    contested[name] = contested.get(name, 0) + copies
        return dict(sorted(contested.items(), key=lambda kv: (-kv[1], kv[0])))

    def lobby_report(self, comp: CompConfig | None = None) -> dict:
        alive = self.alive_opponents()
        likely = self.likely_next_opponents(max_count=3)
        sides = {"left": 0, "center": 0, "right": 0}
        for s in likely:
            sides[s.carry_side] += 1
        strongest = max(alive, key=lambda s: s.power_score, default=None)
        return {
            "tracked": len(self.opponents),
            "alive": len(alive),
            "likely_next": [
                {
                    "id": s.opponent_id,
                    "units": len(s.units),
                    "power": s.power_score,
                    "carry_side": s.carry_side,
                    "round": s.round_text,
                }
                for s in likely
            ],
            "strongest": strongest.opponent_id if strongest else None,
            "carry_side_bias": sides,
            "contested": self.contested_units(comp) if comp else {},
        }

    def save(self, path: str | Path) -> None:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "recent_fought": self.recent_fought,
            "opponents": {k: asdict(v) for k, v in self.opponents.items()},
        }
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> ScoutTracker:
        tracker = cls()
        p = Path(path)
        if not p.exists():
            return tracker
        raw = json.loads(p.read_text(encoding="utf-8"))
        tracker.recent_fought = list(raw.get("recent_fought", []))
        for oid, snap_raw in raw.get("opponents", {}).items():
            units = [BoardUnit(**u) for u in snap_raw.get("units", [])]
            tracker.opponents[oid] = OpponentSnapshot(
                opponent_id=oid,
                units=units,
                round_text=snap_raw.get("round_text", ""),
                hp=snap_raw.get("hp"),
                ts=float(snap_raw.get("ts", 0.0)),
                alive=bool(snap_raw.get("alive", True)),
            )
        return tracker
