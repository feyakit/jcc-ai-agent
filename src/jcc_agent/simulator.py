"""Simplified combat simulator for positioning search.

Deliberately approximate: units have hp/dps/range, walk toward the nearest
enemy on an 8x7 odd-r hex grid without overlapping, and focus fire emerges
from shared targeting. Skills, items and traits are folded into effective
hp/dps multipliers. Accuracy is far below the real game; the point is fast,
consistent ranking of candidate positionings.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

BOARD_ROWS = 8
BOARD_COLS = 7
_BOARD_CELLS = BOARD_ROWS * BOARD_COLS

# Odd-r offset neighbor deltas (dr, dc)
_EVEN_ROW_DELTAS = ((0, -1), (0, 1), (-1, -1), (-1, 0), (1, -1), (1, 0))
_ODD_ROW_DELTAS = ((0, -1), (0, 1), (-1, 0), (-1, 1), (1, 0), (1, 1))


def _offset_to_cube(row: int, col: int) -> tuple[int, int, int]:
    q = col - ((row - (row & 1)) >> 1)
    r = row
    return q, r, -q - r


def _build_hex_tables() -> tuple[tuple[tuple[int, ...], ...], tuple[tuple[int, ...], ...]]:
    cubes = [
        _offset_to_cube(idx // BOARD_COLS, idx % BOARD_COLS)
        for idx in range(_BOARD_CELLS)
    ]
    dist_table: list[tuple[int, ...]] = []
    for i in range(_BOARD_CELLS):
        q1, r1, s1 = cubes[i]
        dist_table.append(tuple(
            max(abs(q1 - cubes[j][0]), abs(r1 - cubes[j][1]), abs(s1 - cubes[j][2]))
            for j in range(_BOARD_CELLS)
        ))

    neighbors: list[tuple[int, ...]] = []
    for idx in range(_BOARD_CELLS):
        r, c = divmod(idx, BOARD_COLS)
        deltas = _ODD_ROW_DELTAS if (r & 1) else _EVEN_ROW_DELTAS
        nbs = []
        for dr, dc in deltas:
            nr, nc = r + dr, c + dc
            if 0 <= nr < BOARD_ROWS and 0 <= nc < BOARD_COLS:
                nbs.append(nr * BOARD_COLS + nc)
        neighbors.append(tuple(nbs))

    return tuple(dist_table), tuple(neighbors)


_HEX_DIST, _HEX_NEIGHBORS = _build_hex_tables()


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
    """True odd-r hex grid distance between two units."""
    if (0 <= a.row < BOARD_ROWS and 0 <= a.col < BOARD_COLS
            and 0 <= b.row < BOARD_ROWS and 0 <= b.col < BOARD_COLS):
        return _HEX_DIST[a.row * BOARD_COLS + a.col][b.row * BOARD_COLS + b.col]
    q1, r1, s1 = _offset_to_cube(a.row, a.col)
    q2, r2, s2 = _offset_to_cube(b.row, b.col)
    return max(abs(q1 - q2), abs(r1 - r2), abs(s1 - s2))


def simulate(
    units: list[SimUnit],
    max_ticks: int = 300,
    dt: float = 0.1,
    move_interval: float = 0.4,
) -> dict:
    """Return {'winner': 0|1|None, 'remaining_hp': {0: x, 1: y}, 'ticks': n}."""
    n = len(units)
    if n == 0:
        return {"winner": None, "remaining_hp": {0: 0.0, 1: 0.0}, "ticks": 0}

    pos = [0] * n
    hp = [0.0] * n
    dmg = [0.0] * n
    rng = [0] * n
    move_cd = [0] * n
    team0: list[int] = []
    team1: list[int] = []
    occ = 0

    for i, u in enumerate(units):
        r = max(0, min(BOARD_ROWS - 1, u.row))
        c = max(0, min(BOARD_COLS - 1, u.col))
        cell = r * BOARD_COLS + c
        pos[i] = cell
        hp[i] = float(u.hp)
        dmg[i] = u.dps * dt
        rng[i] = u.attack_range
        if u.hp > 0:
            occ |= 1 << cell
            if u.team == 0:
                team0.append(i)
            else:
                team1.append(i)

    move_ticks = max(1, round(move_interval / dt))
    dist_table = _HEX_DIST
    neighbors = _HEX_NEIGHBORS
    incoming = [0.0] * n
    tick = 0

    while tick < max_ticks:
        if not team0 or not team1:
            winner = 0 if team0 else (1 if team1 else None)
            return {
                "winner": winner,
                "remaining_hp": {
                    0: sum(hp[i] for i in team0),
                    1: sum(hp[i] for i in team1),
                },
                "ticks": tick,
            }

        for i in team0:
            incoming[i] = 0.0
        for i in team1:
            incoming[i] = 0.0

        any_moving = False
        # Evaluate team 0 against team 1, then team 1 against team 0.
        for allies, enemies in ((team0, team1), (team1, team0)):
            for i in allies:
                pi = pos[i]
                row_dist = dist_table[pi]
                best_e = enemies[0]
                best_d = row_dist[pos[best_e]]
                for e in enemies[1:]:
                    d = row_dist[pos[e]]
                    if d < best_d:
                        best_d = d
                        best_e = e

                if best_d <= rng[i]:
                    incoming[best_e] += dmg[i]
                else:
                    any_moving = True
                    cd = move_cd[i]
                    if cd > 0:
                        move_cd[i] = cd - 1
                    else:
                        target_dist = dist_table[pos[best_e]]
                        best_nb = -1
                        best_nb_d = best_d
                        for nb in neighbors[pi]:
                            if not ((occ >> nb) & 1):
                                nd = target_dist[nb]
                                if nd < best_nb_d:
                                    best_nb_d = nd
                                    best_nb = nb
                        if best_nb >= 0:
                            occ ^= (1 << pi) | (1 << best_nb)
                            pos[i] = best_nb
                            move_cd[i] = move_ticks - 1

        # Fast-forward when all alive units are locked in combat (no movement).
        if not any_moving:
            steps = max_ticks - tick
            for i in team0:
                inc = incoming[i]
                if inc > 0.0:
                    s = math.ceil((hp[i] - 1e-9) / inc)
                    if s < 1:
                        s = 1
                    if s < steps:
                        steps = s
            for i in team1:
                inc = incoming[i]
                if inc > 0.0:
                    s = math.ceil((hp[i] - 1e-9) / inc)
                    if s < 1:
                        s = 1
                    if s < steps:
                        steps = s
        else:
            steps = 1

        tick += steps

        # Apply damage and prune defeated units.
        new_t0: list[int] = []
        for i in team0:
            nhp = hp[i] - incoming[i] * steps
            hp[i] = nhp
            if nhp > 1e-9:
                new_t0.append(i)
            else:
                occ &= ~(1 << pos[i])
        team0 = new_t0

        new_t1: list[int] = []
        for i in team1:
            nhp = hp[i] - incoming[i] * steps
            hp[i] = nhp
            if nhp > 1e-9:
                new_t1.append(i)
            else:
                occ &= ~(1 << pos[i])
        team1 = new_t1

    hp0 = sum(hp[i] for i in team0)
    hp1 = sum(hp[i] for i in team1)
    if hp0 > hp1:
        winner = 0
    elif hp1 > hp0:
        winner = 1
    else:
        winner = None
    return {
        "winner": winner,
        "remaining_hp": {0: hp0, 1: hp1},
        "ticks": tick,
    }

