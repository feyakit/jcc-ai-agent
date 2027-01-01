from jcc_agent.config import load_comp
from jcc_agent.decision import decide, score_augments
from jcc_agent.state import GameState

COMP = load_comp("config/comp.example.json")


def kinds(actions):
    return [a.kind for a in actions]


def test_buy_core_and_level():
    state = GameState(gold=52, level=7, hp=68, round_text="4-1",
                      shop=["示例主C", None, None, None, None])
    actions = decide(state, COMP)
    assert "buy" in kinds(actions)
    assert "level_up" in kinds(actions)  # stage 4 target lv8


def test_hold_when_poor():
    state = GameState(gold=3, level=6, hp=80, round_text="3-2",
                      shop=[None] * 5)
    assert kinds(decide(state, COMP)) == ["hold"]


def test_desperate_roll():
    state = GameState(gold=30, level=8, hp=20, round_text="5-1",
                      shop=[None] * 5)
    assert "refresh" in kinds(decide(state, COMP))


def test_desperate_does_not_level_without_4_gold():
    state = GameState(gold=2, level=7, hp=15, round_text="4-2",
                      shop=[None] * 5)
    actions = decide(state, COMP)
    assert "level_up" not in kinds(actions)
    assert "refresh" in kinds(actions)


def test_buys_non_core_comp_unit_first_copy():
    state = GameState(gold=20, level=5, hp=80, round_text="3-1",
                      shop=["示例辅助", None, None, None, None])
    actions = decide(state, COMP)
    assert any(a.kind == "buy" and a.slot == 0 for a in actions)


def test_buy_priority_star_up_over_core():
    # Only 4 gold left: should buy slot 4 (completes 2-star) over slot 0 (new core).
    state = GameState(gold=4, level=8, hp=70, round_text="4-1",
                      shop=["示例主C", None, None, None, "示例副C"],
                      bench=["示例副C", "示例副C"] + [None] * 7)
    actions = decide(state, COMP)
    buys = [a for a in actions if a.kind == "buy"]
    assert len(buys) == 1 and buys[0].slot == 4


def test_respects_target_star_cap():
    # Already owns 3 copies of 2-star target core unit; should not buy 4th.
    state = GameState(gold=30, level=8, hp=80, round_text="4-1",
                      shop=["示例主C", None, None, None, None],
                      bench=["示例主C", "示例主C", "示例主C"] + [None] * 6)
    actions = decide(state, COMP)
    assert "buy" not in kinds(actions)


def test_full_bench_sells_non_comp_for_core_and_allows_star_up():
    # Full bench with one non-comp filler: sells filler to buy core unit.
    state = GameState(gold=20, level=8, hp=80, round_text="4-1",
                      shop=["示例主C", None, None, None, None],
                      bench=["路人甲"] + ["示例主坦"] * 8)
    actions = decide(state, COMP)
    assert any(a.kind == "sell" and a.slot == 0 for a in actions)
    assert any(a.kind == "buy" and a.slot == 0 for a in actions)

    # Full bench of comp units: still allows completing a 3-of-a-kind star-up.
    state2 = GameState(gold=20, level=8, hp=80, round_text="4-1",
                       shop=["示例副C", None, None, None, None],
                       bench=["示例副C", "示例副C"] + ["示例主坦"] * 7)
    actions2 = decide(state2, COMP)
    assert any(a.kind == "buy" and a.slot == 0 for a in actions2)


def test_sell_non_comp_for_interest_breakpoint():
    state = GameState(gold=29, level=6, hp=85, round_text="3-2",
                      shop=[None] * 5,
                      bench=["路人甲"] + [None] * 8)
    actions = decide(state, COMP)
    assert any(a.kind == "sell" and a.slot == 0 for a in actions)


def test_stage_6_uses_stage_5_target_level():
    state = GameState(gold=30, level=8, hp=70, round_text="6-1",
                      shop=[None] * 5)
    actions = decide(state, COMP)
    assert "level_up" in kinds(actions)


def test_slow_roll_at_target_level():
    state = GameState(gold=54, level=8, hp=75, round_text="4-2",
                      shop=[None] * 5)
    actions = decide(state, COMP)
    assert "refresh" in kinds(actions)


def test_augment_scoring():
    assert score_augments(["无关选项", "经济升级"], COMP) == 1
    assert score_augments([], COMP) == -1
    fake_data = {
        "hexes": [
            {"name": "强力海克斯", "avgPlacement": 3.6, "roundStats": []},
            {"name": "弱海克斯", "avgPlacement": 5.2, "roundStats": []},
        ]
    }
    assert score_augments(["弱海克斯", "强力海克斯"], COMP, data=fake_data) == 1

