"""Positioning: heuristic templates + simulator-guided search."""

from __future__ import annotations

import itertools
import math
import random

from .simulator import SimUnit, simulate

ROWS, COLS = 4, 7
_ALL_CELLS: tuple[tuple[int, int], ...] = tuple(
    (r, c) for r in range(ROWS) for c in range(COLS)
)


def heuristic_positions(roles: list[str]) -> list[tuple[int, int]]:
    """Tank front-center, carry back-corner, support mid. Row 0 = front."""
    front = [(0, 2), (0, 3), (0, 4), (0, 1), (0, 5), (0, 0), (0, 6)]
    back = [(3, 0), (3, 6), (3, 1), (3, 5), (2, 0), (2, 6), (3, 2), (3, 4), (3, 3)]
    mid = [(1, 3), (2, 3), (1, 2), (1, 4), (2, 2), (2, 4), (1, 1), (1, 5), (2, 1), (2, 5)]
    pools = {"tank": front, "carry": back, "support": mid, "flex": mid}
    fallback = list(_ALL_CELLS)
    used: set[tuple[int, int]] = set()
    out: list[tuple[int, int]] = []
    for role in roles:
        for cell in pools.get(role, mid) + front + mid + back + fallback:
            if cell not in used:
                used.add(cell)
                out.append(cell)
                break
    return out


def evaluate(ours: list[SimUnit], enemy: list[SimUnit]) -> float:
    """Score = win bonus + surviving HP fraction, with enemy-damage tie-breaker on loss."""
    result = simulate(ours + enemy)
    our_total = sum(u.hp for u in ours) or 1.0
    enemy_total = sum(u.hp for u in enemy) or 1.0
    our_frac = result["remaining_hp"][0] / our_total
    if result["winner"] == 0:
        return 1.0 + our_frac
    enemy_dmg_frac = 1.0 - (result["remaining_hp"][1] / enemy_total)
    return 0.5 * enemy_dmg_frac + 0.1 * our_frac


def search_positions(
    ours: list[SimUnit],
    enemy: list[SimUnit],
    iterations: int = 2000,
    seed: int = 0,
    restarts: int = 2,
) -> tuple[list[tuple[int, int]], float]:
    """Simulated annealing + memoized local search for unit positioning.

    Enemy rows are expected already mirrored into 4..7. Our rows stay 0..3.
    """
    start = [(u.row, u.col) for u in ours]
    if not ours or not enemy:
        return start, evaluate(ours, enemy)

    rng = random.Random(seed)
    n = len(ours)
    cache: dict[tuple[tuple[int, int], ...], float] = {}

    # Reusable SimUnit list for ours to avoid repeated object allocations.
    trial_ours = [
        SimUnit(u.name, u.team, u.row, u.col, u.hp, u.dps, u.attack_range)
        for u in ours
    ]
    combined = trial_ours + list(enemy)
    our_total = sum(u.hp for u in ours) or 1.0
    enemy_total = sum(u.hp for u in enemy) or 1.0

    def eval_layout(layout: list[tuple[int, int]]) -> float:
        key = tuple(layout)
        cached = cache.get(key)
        if cached is not None:
            return cached
        for k, (r, c) in enumerate(layout):
            trial_ours[k].row = r
            trial_ours[k].col = c
        res = simulate(combined)
        our_frac = res["remaining_hp"][0] / our_total
        if res["winner"] == 0:
            sc = 1.0 + our_frac
        else:
            enemy_dmg_frac = 1.0 - (res["remaining_hp"][1] / enemy_total)
            sc = 0.5 * enemy_dmg_frac + 0.1 * our_frac
        cache[key] = sc
        return sc

    best = list(start)
    best_score = eval_layout(best)
    num_restarts = max(1, restarts)
    iters_per_restart = max(1, iterations // num_restarts)
    t_start, t_end = 0.12, 0.002

    for r_idx in range(num_restarts):
        if r_idx == 0:
            cur = list(best)
            cur_score = best_score
        else:
            # Perturb best layout to explore a different basin.
            cur = list(best)
            occupied = set(cur)
            for _ in range(max(1, n // 2)):
                idx = rng.randrange(n)
                free = [c for c in _ALL_CELLS if c not in occupied]
                if not free:
                    break
                occupied.remove(cur[idx])
                new_cell = rng.choice(free)
                cur[idx] = new_cell
                occupied.add(new_cell)
            cur_score = eval_layout(cur)
            if cur_score > best_score:
                best, best_score = list(cur), cur_score

        occupied = set(cur)
        for step in range(iters_per_restart):
            cand = list(cur)
            i = rng.randrange(n)
            move_roll = rng.random()
            if move_roll < 0.45 and n > 1:
                j = rng.randrange(n - 1)
                if j >= i:
                    j += 1
                cand[i], cand[j] = cand[j], cand[i]
                new_occ = occupied
            else:
                if move_roll < 0.65:
                    # Local 1-step shift around current cell
                    r0, c0 = cand[i]
                    local = [
                        (r0 + dr, c0 + dc)
                        for dr in (-1, 0, 1)
                        for dc in (-1, 0, 1)
                        if (dr or dc)
                        and 0 <= r0 + dr < ROWS
                        and 0 <= c0 + dc < COLS
                        and (r0 + dr, c0 + dc) not in occupied
                    ]
                    if local:
                        cell = rng.choice(local)
                    else:
                        cell = rng.choice(_ALL_CELLS)
                        if cell in occupied:
                            continue
                else:
                    cell = rng.choice(_ALL_CELLS)
                    if cell in occupied:
                        continue
                new_occ = (occupied - {cand[i]}) | {cell}
                cand[i] = cell

            score = eval_layout(cand)
            if score > best_score:
                best, best_score = list(cand), score

            delta = score - cur_score
            if delta >= 0:
                cur, cur_score, occupied = cand, score, new_occ
            else:
                temp = t_start * ((t_end / t_start) ** (step / iters_per_restart))
                if math.exp(delta / temp) > rng.random():
                    cur, cur_score, occupied = cand, score, new_occ

    return best, best_score


def exhaustive_small(ours: list[SimUnit], enemy: list[SimUnit]) -> tuple[list[tuple[int, int]], float]:
    """Exact search for <=4 units (validation of the local search)."""
    if not ours:
        return [], evaluate(ours, enemy)
    best: list[tuple[int, int]] | None = None
    best_score = -1.0
    trial_ours = [
        SimUnit(u.name, u.team, u.row, u.col, u.hp, u.dps, u.attack_range)
        for u in ours
    ]
    combined = trial_ours + list(enemy)
    our_total = sum(u.hp for u in ours) or 1.0
    enemy_total = sum(u.hp for u in enemy) or 1.0

    for combo in itertools.permutations(_ALL_CELLS, len(ours)):
        for k, (r, c) in enumerate(combo):
            trial_ours[k].row = r
            trial_ours[k].col = c
        res = simulate(combined)
        our_frac = res["remaining_hp"][0] / our_total
        if res["winner"] == 0:
            score = 1.0 + our_frac
        else:
            enemy_dmg_frac = 1.0 - (res["remaining_hp"][1] / enemy_total)
            score = 0.5 * enemy_dmg_frac + 0.1 * our_frac
        if score > best_score:
            best, best_score = list(combo), score
    return best or [], best_score


def search_positions_vs_opponents(
    ours: list[SimUnit],
    opponents: list[list[SimUnit]],
    iterations: int = 1200,
    seed: int = 0,
    restarts: int = 2,
) -> tuple[list[tuple[int, int]], float]:
    """Optimize one positioning for highest average score across multiple likely opponents."""
    start = [(u.row, u.col) for u in ours]
    valid_opps = [opp for opp in opponents if opp]
    if not ours or not valid_opps:
        return start, 0.0
    if len(valid_opps) == 1:
        return search_positions(ours, valid_opps[0], iterations=iterations, seed=seed, restarts=restarts)

    rng = random.Random(seed)
    n = len(ours)
    cache: dict[tuple[tuple[int, int], ...], float] = {}
    trial_ours = [
        SimUnit(u.name, u.team, u.row, u.col, u.hp, u.dps, u.attack_range)
        for u in ours
    ]
    our_total = sum(u.hp for u in ours) or 1.0
    opp_bundles = [
        (trial_ours + list(opp), sum(u.hp for u in opp) or 1.0)
        for opp in valid_opps
    ]

    def eval_layout(layout: list[tuple[int, int]]) -> float:
        key = tuple(layout)
        cached = cache.get(key)
        if cached is not None:
            return cached
        for k, (r, c) in enumerate(layout):
            trial_ours[k].row = r
            trial_ours[k].col = c
        total_sc = 0.0
        for combined, enemy_total in opp_bundles:
            res = simulate(combined)
            our_frac = res["remaining_hp"][0] / our_total
            if res["winner"] == 0:
                total_sc += 1.0 + our_frac
            else:
                enemy_dmg_frac = 1.0 - (res["remaining_hp"][1] / enemy_total)
                total_sc += 0.5 * enemy_dmg_frac + 0.1 * our_frac
        avg_sc = total_sc / len(opp_bundles)
        cache[key] = avg_sc
        return avg_sc

    best = list(start)
    best_score = eval_layout(best)
    num_restarts = max(1, restarts)
    iters_per_restart = max(1, iterations // num_restarts)
    t_start, t_end = 0.12, 0.002

    for r_idx in range(num_restarts):
        if r_idx == 0:
            cur = list(best)
            cur_score = best_score
        else:
            cur = list(best)
            occupied = set(cur)
            for _ in range(max(1, n // 2)):
                idx = rng.randrange(n)
                free = [c for c in _ALL_CELLS if c not in occupied]
                if not free:
                    break
                occupied.remove(cur[idx])
                new_cell = rng.choice(free)
                cur[idx] = new_cell
                occupied.add(new_cell)
            cur_score = eval_layout(cur)
            if cur_score > best_score:
                best, best_score = list(cur), cur_score

        occupied = set(cur)
        for step in range(iters_per_restart):
            cand = list(cur)
            i = rng.randrange(n)
            if rng.random() < 0.45 and n > 1:
                j = rng.randrange(n - 1)
                if j >= i:
                    j += 1
                cand[i], cand[j] = cand[j], cand[i]
                new_occ = occupied
            else:
                cell = rng.choice(_ALL_CELLS)
                if cell in occupied:
                    continue
                new_occ = (occupied - {cand[i]}) | {cell}
                cand[i] = cell

            score = eval_layout(cand)
            if score > best_score:
                best, best_score = list(cand), score

            delta = score - cur_score
            if delta >= 0:
                cur, cur_score, occupied = cand, score, new_occ
            else:
                temp = t_start * ((t_end / t_start) ** (step / iters_per_restart))
                if math.exp(delta / temp) > rng.random():
                    cur, cur_score, occupied = cand, score, new_occ

    return best, best_score


