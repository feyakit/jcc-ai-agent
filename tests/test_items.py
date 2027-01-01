"""Tests for item crafting recipes, optimal pairing, equipping, and execution."""

import numpy as np

from jcc_agent import cli, items, orchestrator
from jcc_agent.config import load_comp
from jcc_agent.decision import decide
from jcc_agent.executor import Executor
from jcc_agent.regions import DEFAULT_REGIONS
from jcc_agent.state import GameState

COMP_EXAMPLE = load_comp("config/comp.example.json")
COMP_CURRENT = load_comp("config/comp.current.json")


def test_all_36_recipes_complete_and_symmetric():
    assert len(items.BASE_COMPONENTS) == 8
    assert len(items.RECIPES) == 36
    for i, a in enumerate(items.BASE_COMPONENTS):
        for b in items.BASE_COMPONENTS[i:]:
            r1 = items.craft_result(a, b)
            r2 = items.craft_result(b, a)
            assert r1 is not None and r1 == r2
            assert items.recipe_for(r1) is not None


def test_aliases_and_all_craftable():
    assert items.craft_result("大剑", "拳套") == "无尽之刃"
    assert items.craft_result("反曲弓", "大棒") == "鬼索的狂暴之刃"
    assert items.normalize_item("羊刀") == "鬼索的狂暴之刃"
    assert items.normalize_item("振奋盔甲") == "救赎"
    assert items.normalize_item("蓝buff") == "蓝霸符"

    craftable = items.all_craftable(["暴风大剑", "拳套", "巨人腰带", "巨人腰带"])
    results = {r for _, _, r in craftable}
    assert {"无尽之刃", "狂徒铠甲", "破防者", "斯特拉克的挑战护手"} <= results


def test_exact_pairing_avoids_greedy_trap():
    # Carry wants 无尽之刃 (大剑+拳套) and 最后的轻语 (反曲+拳套).
    # Wait: give 大剑 + 拳套 + 反曲 + 拳套 -> should craft BOTH 无尽之刃 and 最后的轻语,
    # NOT 巨人杀手 (大剑+反曲) + 窃贼手套 (拳套+拳套)!
    bench = ["暴风大剑", "反曲之弓", "拳套", "拳套"]
    plan = items.plan_items(
        item_bench=bench,
        comp=COMP_EXAMPLE,
        board_units=["示例主C"],
        stage=3,
        hp=80,
    )
    crafted = {a.item_name for a in plan}
    assert crafted == {"无尽之刃", "最后的轻语"}
    assert all(a.target_unit == "示例主C" for a in plan)


def test_respects_three_item_cap_and_unique_items():
    # 示例主C already has 无尽之刃 + 2 other items -> full (3/3), cannot equip more.
    plan_full = items.plan_items(
        item_bench=["最后的轻语"],
        comp=COMP_EXAMPLE,
        board_units=["示例主C"],
        equipped={"示例主C": ["无尽之刃", "巨人杀手", "汲取剑"]},
    )
    assert plan_full == []

    # 示例主C already has 无尽之刃 -> must not craft a duplicate unique 无尽之刃.
    plan_dup = items.plan_items(
        item_bench=["暴风大剑", "拳套"],
        comp=COMP_EXAMPLE,
        board_units=["示例主C"],
        equipped={"示例主C": ["无尽之刃"]},
        allow_slam=False,
    )
    assert plan_dup == []


def test_greed_vs_slam_by_hp_and_role():
    # Early healthy stage with off-BIS components (大棒+大棒=帽子 for AD carry): hold.
    hold = items.plan_items(
        item_bench=["无用大棒", "无用大棒"],
        comp=COMP_EXAMPLE,
        board_units=["示例主C", "示例主坦"],
        stage=2,
        hp=95,
    )
    assert hold == []

    # Desperate low HP -> slams 帽子 onto carry (NOT tank).
    slam = items.plan_items(
        item_bench=["无用大棒", "无用大棒"],
        comp=COMP_EXAMPLE,
        board_units=["示例主C", "示例主坦"],
        stage=4,
        hp=22,
    )
    assert len(slam) == 1
    assert slam[0].item_name == "灭世者的死亡之帽"
    assert slam[0].target_unit == "示例主C"


def test_missing_components_carousel_priority():
    # Sona wants 蓝霸符 (眼泪+眼泪), 适应性头盔 (眼泪+斗篷), 珠光护手 (大棒+拳套).
    # Already holding 1 大棒 -> 拳套 immediately completes 珠光护手!
    prio = dict(items.missing_components(["无用大棒"], COMP_CURRENT))
    assert prio["拳套"] > 0 and prio["女神之泪"] > 0


def test_decision_and_executor_item_flow():
    state = GameState(
        gold=20,
        level=7,
        hp=75,
        round_text="4-1",
        board=["示例主C", "示例主坦"],
        board_positions={"示例主C": (3, 0), "示例主坦": (0, 3)},
        item_bench=["暴风大剑", "拳套", "狂徒铠甲"] + [None] * 7,
    )
    actions = decide(state, COMP_EXAMPLE)
    item_acts = [a for a in actions if a.kind in ("equip", "craft_equip")]
    assert len(item_acts) == 2

    frame = np.zeros((1000, 2000, 3), dtype=np.uint8)
    ex = Executor(dry_run=True)
    orchestrator.execute(item_acts, frame, DEFAULT_REGIONS, ex, state=state)
    # 1 swipe for completed equip + 2 swipes for craft_equip = 3 swipes.
    assert len(ex.log) == 3
    assert all(entry.startswith("swipe ") for entry in ex.log)


def test_cli_items_command():
    rc = cli.main([
        "items",
        "--comp", "config/comp.current.json",
        "--have", "女神之泪,女神之泪,无用大棒,拳套",
        "--board", "娑娜,蒙多医生",
    ])
    assert rc == 0
