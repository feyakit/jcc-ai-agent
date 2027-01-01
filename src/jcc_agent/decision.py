"""Rule-based decision engine for a single locked comp.

Mirrors the AlphaJCC lesson: macro play only needs to be good enough;
the edge comes from positioning search. Decisions are pure functions of
(GameState, CompConfig) so they are unit-testable without a phone.
"""

from __future__ import annotations

from dataclasses import dataclass

from .config import CompConfig
from .state import GameState


@dataclass
class Action:
    kind: str            # buy / level_up / refresh / sell / hold / pick_augment
    slot: int | None = None
    reason: str = ""


def owned_counts(state: GameState) -> dict[str, int]:
    counts: dict[str, int] = {}
    for name in state.bench + state.board:
        if name:
            counts[name] = counts.get(name, 0) + 1
    return counts


def decide(state: GameState, comp: CompConfig) -> list[Action]:
    actions: list[Action] = []
    gold = state.gold or 0
    counts = owned_counts(state)

    # 1. Buy core units and pairs that complete a star-up.
    for i, name in enumerate(state.shop):
        if not name:
            continue
        plan = comp.unit(name)
        if plan is None:
            continue
        have = counts.get(name, 0)
        completes = have % 3 == 2
        if (plan.core or completes) and gold >= plan.cost:
            actions.append(Action("buy", i,
                                  f"{name} core={plan.core} owned={have}"))
            gold -= plan.cost
            counts[name] = have + 1

    # 2. Level according to stage plan, respecting interest unless desperate.
    stage = str(state.stage or 2)
    target_level, gold_floor = comp.level_plan.get(stage, [8, 10])
    desperate = state.hp is not None and state.hp <= comp.roll_below_hp
    if state.level is not None and state.level < target_level:
        keep = 0 if desperate else min(gold_floor, comp.interest_cap)
        if gold - 4 >= keep or desperate:
            actions.append(Action("level_up", None,
                                  f"stage {stage} target lv{target_level}"))
            gold -= 4

    # 3. Roll only when desperate or rich and core units missing.
    missing_core = [n for n in comp.core_names if counts.get(n, 0) == 0]
    if desperate and gold >= 2:
        actions.append(Action("refresh", None, f"hp={state.hp} desperate roll"))
    elif missing_core and gold > comp.interest_cap + 10:
        actions.append(Action("refresh", None, f"missing {missing_core}"))

    if not actions:
        actions.append(Action("hold", None, "save gold / interest"))
    return actions


def score_augments(options: list[str], comp: CompConfig) -> int:
    """Pick augment index by keyword match against comp preferences."""
    best_i, best_score = 0, -1
    for i, text in enumerate(options):
        score = sum(1 for kw in comp.augment_keywords if kw in text)
        score += sum(2 for name in comp.all_names if name in text)
        if score > best_score:
            best_i, best_score = i, score
    return best_i
