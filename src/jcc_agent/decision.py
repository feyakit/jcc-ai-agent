"""Rule-based decision engine for a single locked comp.

Mirrors the AlphaJCC lesson: macro play only needs to be good enough;
the edge comes from positioning search. Decisions are pure functions of
(GameState, CompConfig) so they are unit-testable without a phone.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .config import CompConfig
from .state import GameState

if TYPE_CHECKING:
    from .profiles import ModeProfile, SeasonProfile


@dataclass
class Action:
    kind: str            # buy / level_up / refresh / sell / equip / craft_equip / hold / pick_augment
    slot: int | None = None
    reason: str = ""
    slot2: int | None = None
    target: str | None = None


def owned_counts(state: GameState) -> dict[str, int]:
    counts: dict[str, int] = {}
    for name in state.bench + state.board:
        if name:
            counts[name] = counts.get(name, 0) + 1
    return counts


def decide(
    state: GameState,
    comp: CompConfig,
    mode: ModeProfile | None = None,
    season: SeasonProfile | None = None,
) -> list[Action]:
    actions: list[Action] = []
    gold = state.gold or 0
    counts = owned_counts(state)
    stage = state.stage or 2

    has_interest = mode.has_interest if mode is not None else True
    can_buy_xp = mode.can_buy_xp if mode is not None else True
    interest_cap = (
        0 if not has_interest
        else (min(comp.interest_cap, mode.interest_cap) if mode is not None else comp.interest_cap)
    )
    roll_below_hp = (
        mode.roll_below_hp
        if (mode is not None and mode.roll_below_hp is not None)
        else comp.roll_below_hp
    )

    if mode is not None and mode.level_plan_override is not None:
        eff_comp = CompConfig(
            name=comp.name,
            units=comp.units,
            level_plan=mode.level_plan_override,
            roll_below_hp=roll_below_hp,
            interest_cap=interest_cap,
            augment_keywords=comp.augment_keywords,
        )
        target_level, gold_floor = eff_comp.level_target_for_stage(stage)
    else:
        target_level, gold_floor = comp.level_target_for_stage(stage)

    desperate = state.hp is not None and state.hp <= roll_below_hp
    keep_floor = 0 if (desperate or not has_interest) else min(gold_floor, interest_cap)

    bench = list(state.bench)
    free_bench = sum(1 for u in bench if u is None)

    def _sell_non_comp_bench(reason: str) -> bool:
        nonlocal free_bench, gold
        for idx, bname in enumerate(bench):
            if bname and bname not in comp.all_names:
                bench[idx] = None
                free_bench += 1
                gold += 1
                actions.append(Action("sell", idx, f"sell {bname}: {reason}"))
                return True
        return False

    # 1. Prioritize shop buys: star-up completions > core units > non-core comp units.
    candidates: list[tuple[int, int, str]] = []
    for i, name in enumerate(state.shop):
        if not name:
            continue
        plan = comp.unit(name)
        if plan is None:
            continue
        have = counts.get(name, 0)
        if have >= plan.target_copies:
            continue
        completes = have % 3 == 2
        if completes:
            prio = 3
        elif plan.core:
            prio = 2
        else:
            prio = 1
        candidates.append((prio, i, name))

    candidates.sort(key=lambda item: (-item[0], item[1]))

    for prio, i, name in candidates:
        plan = comp.unit(name)
        if plan is None:
            continue
        have = counts.get(name, 0)
        if have >= plan.target_copies:
            continue
        completes = have % 3 == 2
        if gold < plan.cost:
            continue

        # Non-core units after the first copy respect the economy floor unless completing a star.
        if prio == 1 and have > 0 and not desperate and (gold - plan.cost) < keep_floor:
            continue

        if not completes and free_bench <= 0:
            if prio >= 2 or have == 0:
                if not _sell_non_comp_bench(f"make room for {name}"):
                    continue
            else:
                continue

        actions.append(Action("buy", i, f"{name} core={plan.core} owned={have}"))
        gold -= plan.cost
        counts[name] = have + 1
        if completes:
            # 3 copies merge into 1 upgraded unit, freeing 1 bench slot.
            free_bench += 1
        else:
            free_bench = max(0, free_bench - 1)

    # 2. Craft and equip BIS / flexible items when item bench and board units are present.
    if any(state.item_bench) and (state.board or state.bench):
        from .items import plan_items

        item_actions = plan_items(
            item_bench=state.item_bench,
            comp=comp,
            board_units=state.board,
            bench_units=state.bench,
            equipped=state.equipped,
            stage=state.stage,
            hp=state.hp,
            slam_component_limit=mode.slam_component_limit if mode is not None else 6,
            slam_from_stage=mode.slam_from_stage if mode is not None else 4,
            roll_below_hp=roll_below_hp,
            extra_aliases=season.item_aliases if season is not None else None,
            extra_recipes=season.parsed_extra_recipes() if season is not None else None,
        )
        for ia in item_actions:
            actions.append(Action(
                kind=ia.kind,
                slot=ia.slot_a,
                reason=ia.reason,
                slot2=ia.slot_b,
                target=ia.target_unit,
            ))

    # 3. Sell an unneeded bench unit when 1 gold shy of an interest breakpoint (modes with interest).
    if has_interest and not desperate and 0 < gold < interest_cap and gold % 10 == 9:
        _sell_non_comp_bench(f"hit {(gold + 1) // 10 * 10}g interest")

    # 4. Level according to stage plan, respecting interest unless desperate (modes allowing XP buy).
    if can_buy_xp and state.level is not None and state.level < target_level:
        if gold >= 4 and (desperate or gold - 4 >= keep_floor):
            actions.append(Action("level_up", None,
                                  f"stage {stage} target lv{target_level}"))
            gold -= 4

    # 5. Roll when desperate, no-interest mode with spare gold, slow-rolling at target lv, or rich.
    missing_core = sorted(n for n in comp.core_names if counts.get(n, 0) == 0)
    at_target_lv = (not can_buy_xp) or (state.level is not None and state.level >= target_level)
    if desperate and gold >= 2:
        actions.append(Action("refresh", None, f"hp={state.hp} desperate roll"))
    elif (mode is not None and mode.extra_roll_above_gold is not None
          and gold >= max(2, mode.extra_roll_above_gold)):
        actions.append(Action("refresh", None, f"{mode.name}: spend gold (no interest)"))
    elif has_interest and missing_core and at_target_lv and (gold - 2) >= interest_cap:
        actions.append(Action("refresh", None, f"slow-roll missing {missing_core}"))
    elif has_interest and missing_core and gold > interest_cap + 10:
        actions.append(Action("refresh", None, f"missing {missing_core}"))

    if not actions:
        actions.append(Action("hold", None, "save gold / interest"))
    return actions


def score_augments(
    options: list[str],
    comp: CompConfig,
    data: dict | None = None,
    round_label: str | None = None,
) -> int:
    """Pick augment index by combining optional dataj stats with comp keyword/unit match."""
    if not options:
        return -1

    data_scores: dict[str, float] = {}
    if data:
        from .data import augment_scores
        data_scores = augment_scores(data, round_label)

    best_i, best_score = 0, float("-inf")
    for i, text in enumerate(options):
        kw_score = sum(1.0 for kw in comp.augment_keywords if kw in text)
        unit_score = sum(2.0 for name in comp.all_names if name in text)
        if data_scores:
            base = data_scores.get(text.strip(), 0.0)
            score = base + 0.35 * kw_score + 0.7 * unit_score
        else:
            score = kw_score + unit_score
        if score > best_score:
            best_i, best_score = i, score
    return best_i

