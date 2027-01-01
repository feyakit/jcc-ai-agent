"""Positioning: heuristic templates + simulator-guided local search."""

from __future__ import annotations

import itertools
import random

from .simulator import SimUnit, simulate

ROWS, COLS = 4, 7


def heuristic_positions(roles: list[str]) -> list[tuple[int, int]]:
    """Tank front-center, carry back-corner, support mid. Row 0 = front."""
    front = [(0, 2), (0, 3), (0, 4), (0, 1), (0, 5)]
    back = [(3, 0), (3, 6), (3, 1), (3, 5), (2, 0), (2, 6)]
    mid = [(1, 3), (2, 3), (1, 2), (1, 4), (2, 2), (2, 4)]
    pools = {"tank": front, "carry": back, "support": mid, "flex": mid}
    used: set[tuple[int, int]] = set()
    out = []
    for role in roles:
        for cell in pools.get(role, mid) + front + mid + back:
            if cell not in used:
                used.add(cell)
                out.append(cell)
                break
    return out


def evaluate(ours: list[SimUnit], enemy: list[SimUnit]) -> float:
    """Score = win bonus + surviving hp fraction."""
    result = simulate(ours + enemy)
    total = sum(u.hp for u in ours) or 1
    score = result["remaining_hp"][0] / total
    if result["winner"] == 0:
        score += 1.0
    return score


def search_positions(ours: list[SimUnit], enemy: list[SimUnit],
                     iterations: int = 2000, seed: int = 0) -> tuple[list[tuple[int, int]], float]:
    """Local search: random swaps/moves accepted when score improves.

    Enemy rows are expected already mirrored into 4..7. Our rows stay 0..3.
    """
    rng = random.Random(seed)
    best = [(u.row, u.col) for u in ours]
    best_score = evaluate(ours, enemy)
    cells = [(r, c) for r in range(ROWS) for c in range(COLS)]
    for _ in range(iterations):
        cand = list(best)
        i = rng.randrange(len(cand))
        if rng.random() < 0.5 and len(cand) > 1:
            j = rng.randrange(len(cand))
            cand[i], cand[j] = cand[j], cand[i]
        else:
            cell = rng.choice(cells)
            if cell in cand:
                continue
            cand[i] = cell
        trial = [SimUnit(u.name, u.team, cand[k][0], cand[k][1],
                         u.hp, u.dps, u.attack_range)
                 for k, u in enumerate(ours)]
        score = evaluate(trial, enemy)
        if score > best_score:
            best, best_score = cand, score
    return best, best_score


def exhaustive_small(ours: list[SimUnit], enemy: list[SimUnit]) -> tuple[list[tuple[int, int]], float]:
    """Exact search for <=4 units (validation of the local search)."""
    cells = [(r, c) for r in range(ROWS) for c in range(COLS)]
    best, best_score = None, -1.0
    for combo in itertools.permutations(cells, len(ours)):
        trial = [SimUnit(u.name, u.team, combo[k][0], combo[k][1],
                         u.hp, u.dps, u.attack_range)
                 for k, u in enumerate(ours)]
        score = evaluate(trial, enemy)
        if score > best_score:
            best, best_score = list(combo), score
    return best, best_score
