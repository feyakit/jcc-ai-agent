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


def test_augment_scoring():
    assert score_augments(["无关选项", "经济升级"], COMP) == 1
