"""Item crafting recipes, optimal component pairing, and equipping planner.

Uses all 36 standard TFT / Golden Spatula base-component recipes plus Chinese
aliases, enforces the 3-item-per-unit cap and unique-item rules, and solves
component-to-BIS matching via exact backtracking so greedy pairing never
wastes components needed for core carry/tank BIS items.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from .config import CompConfig, UnitPlan

BASE_COMPONENTS: tuple[str, ...] = (
    "暴风大剑",
    "反曲之弓",
    "无用大棒",
    "女神之泪",
    "锁子甲",
    "负极斗篷",
    "巨人腰带",
    "拳套",
)

_BASE_SET = frozenset(BASE_COMPONENTS)

# Common shorthand / set-variant aliases -> canonical name.
ITEM_ALIASES: dict[str, str] = {
    # Base components
    "大剑": "暴风大剑",
    "攻速": "反曲之弓",
    "反曲弓": "反曲之弓",
    "大棒": "无用大棒",
    "眼泪": "女神之泪",
    "水滴": "女神之泪",
    "护甲": "锁子甲",
    "斗篷": "负极斗篷",
    "魔抗": "负极斗篷",
    "腰带": "巨人腰带",
    "暴击拳套": "拳套",
    # Completed items
    "杀人剑": "死亡之刃",
    "巨杀": "巨人杀手",
    "科技枪": "海克斯科技枪刃",
    "青龙刀": "朔极之矛",
    "夜刃": "夜之锋刃",
    "饮血剑": "汲取剑",
    "饮血": "汲取剑",
    "血手": "斯特拉克的挑战护手",
    "无尽": "无尽之刃",
    "火炮": "红霸符",
    "疾射火炮": "红霸符",
    "羊刀": "鬼索的狂暴之刃",
    "电刀": "斯塔提克电刃",
    "泰坦": "泰坦的坚决",
    "飓风": "卢安娜的飓风",
    "纳什": "纳什之牙",
    "轻语": "最后的轻语",
    "大帽": "灭世者的死亡之帽",
    "帽子": "灭世者的死亡之帽",
    "大天使": "大天使之杖",
    "离子": "离子火花",
    "鬼书": "莫雷洛秘典",
    "法爆": "珠光护手",
    "蓝buff": "蓝霸符",
    "蓝Buff": "蓝霸符",
    "冰甲": "圣盾使的誓约",
    "冰霜之心": "圣盾使的誓约",
    "自适应头盔": "适应性头盔",
    "头盔": "适应性头盔",
    "振奋盔甲": "救赎",
    "正义": "正义之手",
    "反甲": "棘刺背心",
    "板甲": "石像鬼石板甲",
    "日炎": "日炎斗篷",
    "龙牙": "巨龙之爪",
    "薄暮": "薄暮法袍",
    "狂徒": "狂徒铠甲",
    "破防": "破防者",
    "强袭者的链枷": "破防者",
    "偷偷": "窃贼手套",
}

# Symmetric 8x8 base-component recipe table (36 standard completed items).
_RAW_RECIPES: dict[tuple[str, str], str] = {
    ("暴风大剑", "暴风大剑"): "死亡之刃",
    ("暴风大剑", "反曲之弓"): "巨人杀手",
    ("暴风大剑", "无用大棒"): "海克斯科技枪刃",
    ("暴风大剑", "女神之泪"): "朔极之矛",
    ("暴风大剑", "锁子甲"): "夜之锋刃",
    ("暴风大剑", "负极斗篷"): "汲取剑",
    ("暴风大剑", "巨人腰带"): "斯特拉克的挑战护手",
    ("暴风大剑", "拳套"): "无尽之刃",
    ("反曲之弓", "反曲之弓"): "红霸符",
    ("反曲之弓", "无用大棒"): "鬼索的狂暴之刃",
    ("反曲之弓", "女神之泪"): "斯塔提克电刃",
    ("反曲之弓", "锁子甲"): "泰坦的坚决",
    ("反曲之弓", "负极斗篷"): "卢安娜的飓风",
    ("反曲之弓", "巨人腰带"): "纳什之牙",
    ("反曲之弓", "拳套"): "最后的轻语",
    ("无用大棒", "无用大棒"): "灭世者的死亡之帽",
    ("无用大棒", "女神之泪"): "大天使之杖",
    ("无用大棒", "锁子甲"): "冕卫",
    ("无用大棒", "负极斗篷"): "离子火花",
    ("无用大棒", "巨人腰带"): "莫雷洛秘典",
    ("无用大棒", "拳套"): "珠光护手",
    ("女神之泪", "女神之泪"): "蓝霸符",
    ("女神之泪", "锁子甲"): "圣盾使的誓约",
    ("女神之泪", "负极斗篷"): "适应性头盔",
    ("女神之泪", "巨人腰带"): "救赎",
    ("女神之泪", "拳套"): "正义之手",
    ("锁子甲", "锁子甲"): "棘刺背心",
    ("锁子甲", "负极斗篷"): "石像鬼石板甲",
    ("锁子甲", "巨人腰带"): "日炎斗篷",
    ("锁子甲", "拳套"): "坚定之心",
    ("负极斗篷", "负极斗篷"): "巨龙之爪",
    ("负极斗篷", "巨人腰带"): "薄暮法袍",
    ("负极斗篷", "拳套"): "水银",
    ("巨人腰带", "巨人腰带"): "狂徒铠甲",
    ("巨人腰带", "拳套"): "破防者",
    ("拳套", "拳套"): "窃贼手套",
}


def _pair_key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


RECIPES: dict[tuple[str, str], str] = {
    _pair_key(a, b): item for (a, b), item in _RAW_RECIPES.items()
}
REVERSE_RECIPES: dict[str, tuple[str, str]] = {
    item: pair for pair, item in RECIPES.items()
}
COMPLETED_ITEMS: frozenset[str] = frozenset(REVERSE_RECIPES.keys())

# Unique / non-stackable items: avoid equipping duplicates on the same unit.
UNIQUE_ITEMS: frozenset[str] = frozenset({
    "蓝霸符", "无尽之刃", "最后的轻语", "珠光护手", "日炎斗篷",
    "莫雷洛秘典", "离子火花", "薄暮法袍", "红霸符", "水银",
    "夜之锋刃", "窃贼手套", "斯塔提克电刃",
})

# Role affinity sets used when slamming flexible items under HP pressure.
_TANK_FLEX = frozenset({
    "狂徒铠甲", "石像鬼石板甲", "棘刺背心", "巨龙之爪", "救赎",
    "日炎斗篷", "坚定之心", "冕卫", "圣盾使的誓约", "薄暮法袍",
    "离子火花", "适应性头盔",
})
_CARRY_FLEX = frozenset({
    "无尽之刃", "最后的轻语", "鬼索的狂暴之刃", "巨人杀手", "死亡之刃",
    "朔极之矛", "蓝霸符", "珠光护手", "灭世者的死亡之帽", "大天使之杖",
    "纳什之牙", "海克斯科技枪刃", "正义之手", "破防者", "红霸符",
    "汲取剑", "泰坦的坚决", "夜之锋刃", "水银", "适应性头盔",
})
_SUPPORT_FLEX = frozenset({
    "朔极之矛", "蓝霸符", "斯塔提克电刃", "莫雷洛秘典", "救赎",
    "圣盾使的誓约", "薄暮法袍", "离子火花", "适应性头盔", "窃贼手套",
})


@dataclass
class ItemPlanAction:
    kind: str                   # "equip" | "craft_equip"
    item_name: str
    target_unit: str
    slot_a: int
    slot_b: int | None = None
    score: float = 0.0
    reason: str = ""


def normalize_item(name: str) -> str:
    clean = name.strip()
    return ITEM_ALIASES.get(clean, clean)


def is_component(name: str) -> bool:
    return normalize_item(name) in _BASE_SET


def is_completed(name: str) -> bool:
    return normalize_item(name) in COMPLETED_ITEMS


def craft_result(comp_a: str, comp_b: str) -> str | None:
    a, b = normalize_item(comp_a), normalize_item(comp_b)
    return RECIPES.get(_pair_key(a, b))


def recipe_for(completed_item: str) -> tuple[str, str] | None:
    return REVERSE_RECIPES.get(normalize_item(completed_item))


def all_craftable(components: list[str]) -> list[tuple[str, str, str]]:
    """Return unique (comp_a, comp_b, completed_item) triples craftable from components."""
    norm = [normalize_item(c) for c in components if is_component(c)]
    counts = Counter(norm)
    out: list[tuple[str, str, str]] = []
    seen: set[tuple[str, str]] = set()
    keys = sorted(counts.keys())
    for i, a in enumerate(keys):
        for b in keys[i:]:
            if a == b and counts[a] < 2:
                continue
            pair = _pair_key(a, b)
            if pair in seen:
                continue
            res = RECIPES.get(pair)
            if res:
                seen.add(pair)
                out.append((a, b, res))
    return out


def _score_equip(
    item_name: str,
    plan: UnitPlan,
    already_equipped: list[str],
    on_board: bool,
    allow_slam: bool,
) -> tuple[float, str]:
    """Score equipping `item_name` onto `plan` (>0 means valid recommendation)."""
    if len(already_equipped) >= 3:
        return 0.0, ""
    norm_item = normalize_item(item_name)
    norm_eq = [normalize_item(x) for x in already_equipped]
    if norm_item in UNIQUE_ITEMS and norm_item in norm_eq:
        return 0.0, ""
    if norm_item == "窃贼手套" and len(already_equipped) > 0:
        return 0.0, ""

    # Count how many copies of this BIS item the unit still needs.
    wanted = Counter(normalize_item(x) for x in plan.items)
    for eq in norm_eq:
        if wanted[eq] > 0:
            wanted[eq] -= 1

    board_bonus = 15.0 if on_board else 0.0
    core_bonus = 40.0 if plan.core else 0.0
    role_bonus = {"carry": 25.0, "tank": 18.0, "support": 10.0}.get(plan.role, 5.0)

    if wanted[norm_item] > 0:
        return 100.0 + core_bonus + role_bonus + board_bonus, f"BIS({plan.role})"

    if not allow_slam:
        return 0.0, ""

    if plan.role == "carry" and norm_item in _CARRY_FLEX:
        return 45.0 + 0.4 * core_bonus + board_bonus, "flex-carry slam"
    if plan.role == "tank" and norm_item in _TANK_FLEX:
        return 42.0 + 0.4 * core_bonus + board_bonus, "flex-tank slam"
    if plan.role in ("support", "flex") and norm_item in (_SUPPORT_FLEX | _TANK_FLEX | _CARRY_FLEX):
        return 28.0 + 0.25 * core_bonus + board_bonus, "flex slam"
    return 0.0, ""


def plan_items(
    item_bench: list[str | None],
    comp: CompConfig,
    board_units: list[str | None],
    bench_units: list[str | None] | None = None,
    equipped: dict[str, list[str]] | None = None,
    stage: int | None = None,
    hp: int | None = None,
    allow_slam: bool | None = None,
) -> list[ItemPlanAction]:
    """Plan optimal item equips and component crafts for the current board and comp."""
    board_set = {u for u in board_units if u}
    bench_set = {u for u in (bench_units or []) if u}
    candidate_names = board_set | bench_set

    unit_plans: list[tuple[UnitPlan, bool]] = []
    for plan in comp.units:
        if plan.name in candidate_names:
            unit_plans.append((plan, plan.name in board_set))
    if not unit_plans:
        return []

    # Separate completed items vs base components with their item_bench indices.
    completed_slots: list[tuple[int, str]] = []
    comp_slots: list[tuple[int, str]] = []
    for idx, raw in enumerate(item_bench):
        if not raw:
            continue
        norm = normalize_item(raw)
        if norm in _BASE_SET:
            comp_slots.append((idx, norm))
        else:
            completed_slots.append((idx, norm))

    if allow_slam is None:
        desperate = hp is not None and hp <= comp.roll_below_hp
        late = stage is not None and stage >= 4
        overflow = len(comp_slots) >= 6
        allow_slam = desperate or late or overflow

    eq_map: dict[str, list[str]] = {
        plan.name: list((equipped or {}).get(plan.name, []))
        for plan, _ in unit_plans
    }
    actions: list[ItemPlanAction] = []

    # 1. Equip already-completed items (highest score first).
    remaining_completed = list(completed_slots)
    while remaining_completed:
        best: tuple[float, int, str, str, str] | None = None
        for pos_idx, (slot, item_name) in enumerate(remaining_completed):
            for plan, on_board in unit_plans:
                sc, reason = _score_equip(
                    item_name, plan, eq_map[plan.name], on_board, allow_slam=True
                )
                if sc > 0 and (best is None or sc > best[0]):
                    best = (sc, pos_idx, item_name, plan.name, reason)
        if best is None:
            break
        sc, pos_idx, item_name, target_name, reason = best
        slot, _ = remaining_completed.pop(pos_idx)
        eq_map[target_name].append(item_name)
        actions.append(ItemPlanAction(
            kind="equip",
            item_name=item_name,
            target_unit=target_name,
            slot_a=slot,
            slot_b=None,
            score=round(sc, 1),
            reason=f"{item_name} -> {target_name} ({reason})",
        ))

    if len(comp_slots) < 2:
        return actions

    # 2. Exact branch-and-bound over base component pairs to maximize total craft value.
    # Group slots by component name to avoid exploring symmetric permutations.
    slots_by_comp: dict[str, list[int]] = {}
    for slot, cname in comp_slots:
        slots_by_comp.setdefault(cname, []).append(slot)
    comp_names = sorted(slots_by_comp.keys())
    init_counts = tuple(len(slots_by_comp[c]) for c in comp_names)

    # Pre-enumerate craftable pairs among present component types.
    pair_options: list[tuple[int, int, str]] = []
    for i, a in enumerate(comp_names):
        for j in range(i, len(comp_names)):
            b = comp_names[j]
            res = craft_result(a, b)
            if res:
                pair_options.append((i, j, res))

    best_total = 0.0
    best_plan: list[tuple[int, int, str, str, float, str]] = []

    def _search(
        counts: list[int],
        start_opt: int,
        cur_score: float,
        chosen: list[tuple[int, int, str, str, float, str]],
    ) -> None:
        nonlocal best_total, best_plan
        if cur_score > best_total:
            best_total = cur_score
            best_plan = list(chosen)

        rem_components = sum(counts)
        if rem_components < 2:
            return
        # Upper-bound pruning: each remaining pair can score at most ~180.
        if cur_score + (rem_components // 2) * 185.0 <= best_total:
            return

        for opt_idx in range(start_opt, len(pair_options)):
            i, j, item_name = pair_options[opt_idx]
            if i == j:
                if counts[i] < 2:
                    continue
            else:
                if counts[i] < 1 or counts[j] < 1:
                    continue

            # Find top valid target units for this crafted item.
            targets: list[tuple[float, str, str]] = []
            for plan, on_board in unit_plans:
                sc, reason = _score_equip(
                    item_name, plan, eq_map[plan.name], on_board, allow_slam=allow_slam
                )
                if sc > 0:
                    targets.append((sc, plan.name, reason))
            if not targets:
                continue
            targets.sort(key=lambda t: -t[0])

            # Branch on the best 2 distinct targets (keeps search sub-millisecond).
            for sc, target_name, reason in targets[:2]:
                counts[i] -= 1
                counts[j] -= 1
                eq_map[target_name].append(item_name)
                chosen.append((i, j, item_name, target_name, sc, reason))
                _search(counts, opt_idx, cur_score + sc, chosen)
                chosen.pop()
                eq_map[target_name].pop()
                counts[i] += 1
                counts[j] += 1

    _search(list(init_counts), 0, 0.0, [])

    # Materialize concrete item_bench slot indices for the winning craft plan.
    slot_queues = {c: list(s) for c, s in slots_by_comp.items()}
    for i, j, item_name, target_name, sc, reason in best_plan:
        slot_a = slot_queues[comp_names[i]].pop(0)
        slot_b = slot_queues[comp_names[j]].pop(0)
        actions.append(ItemPlanAction(
            kind="craft_equip",
            item_name=item_name,
            target_unit=target_name,
            slot_a=slot_a,
            slot_b=slot_b,
            score=round(sc, 1),
            reason=f"{comp_names[i]}+{comp_names[j]}={item_name} -> {target_name} ({reason})",
        ))

    return actions


def missing_components(
    item_bench: list[str | None],
    comp: CompConfig,
    equipped: dict[str, list[str]] | None = None,
) -> list[tuple[str, int]]:
    """Rank base components by how urgently they complete remaining comp BIS items.

    Useful for carousel (选秀) and component anvil selection.
    """
    have = Counter(normalize_item(x) for x in item_bench if x and is_component(x))
    need: Counter[str] = Counter()

    for plan in comp.units:
        weight = 3 if plan.core else 1
        already = Counter(normalize_item(x) for x in (equipped or {}).get(plan.name, []))
        for raw_item in plan.items:
            norm = normalize_item(raw_item)
            if already[norm] > 0:
                already[norm] -= 1
                continue
            pair = recipe_for(norm)
            if not pair:
                continue
            a, b = pair
            if a == b:
                shortfall = max(0, 2 - have[a])
                if shortfall > 0:
                    need[a] += weight * (2 if have[a] == 1 else 1)
            else:
                if have[a] > 0 and have[b] == 0:
                    # Completes an item immediately!
                    need[b] += weight * 2
                elif have[b] > 0 and have[a] == 0:
                    need[a] += weight * 2
                elif have[a] == 0 and have[b] == 0:
                    need[a] += weight
                    need[b] += weight

    return sorted(need.items(), key=lambda kv: (-kv[1], kv[0]))
