"""Tests for multi-mode and multi-season profile system."""

import json

import numpy as np

from jcc_agent import cli, items, orchestrator, profiles
from jcc_agent.capture import FrameSource
from jcc_agent.config import CompConfig, UnitPlan, load_comp
from jcc_agent.decision import decide
from jcc_agent.executor import Executor
from jcc_agent.recognition import TemplateLibrary
from jcc_agent.regions import DEFAULT_REGIONS, Region, save_regions
from jcc_agent.scouting import ScoutTracker
from jcc_agent.state import GameState

COMP = load_comp("config/comp.example.json")


def _kinds(actions):
    return [a.kind for a in actions]


def test_hyper_roll_no_interest_no_xp_and_aggressive_roll():
    mode = profiles.get_mode("hyper_roll")
    state = GameState(
        gold=19,
        level=5,
        hp=14,             # healthy in 20-HP Hyper Roll (> roll_below_hp=6)
        round_text="3-1",
        shop=[None] * 5,
        bench=["路人甲"] + [None] * 8,
    )
    actions = decide(state, COMP, mode=mode)
    ks = _kinds(actions)
    assert "level_up" not in ks          # cannot buy XP in Hyper Roll
    assert "sell" not in ks              # no interest breakpoint selling
    assert "refresh" in ks               # spends spare gold rolling


def test_fortunes_favor_pushes_fast_9_and_slams_early():
    mode = profiles.get_mode("fortunes_favor")
    state = GameState(
        gold=30,
        level=8,
        hp=80,
        round_text="4-1",
        shop=[None] * 5,
        board=["示例主C", "示例主坦"],
        # 4 non-BIS components at stage 3/4 -> triggers overflow slam (limit=4).
        item_bench=["无用大棒", "无用大棒", "反曲之弓", "暴风大剑"] + [None] * 6,
    )
    actions = decide(state, COMP, mode=mode)
    ks = _kinds(actions)
    assert "level_up" in ks              # stage 4 target lv9 in Fortune's Favor
    assert "craft_equip" in ks           # flex slam prevented item bench overflow


def test_double_up_opponent_count_and_hp_threshold(tmp_path):
    mode = profiles.get_mode("double_up")
    assert mode.opponent_count == 6
    assert mode.roll_below_hp == 20

    class FakeSource(FrameSource):
        backend = "raw"

        def __init__(self, frame):
            self._frame = frame

        def grab(self, timeout=5.0, new_only=False):
            return self._frame

    frame = np.zeros((400, 800, 3), dtype=np.uint8)
    ex = Executor(dry_run=True)
    tracker = ScoutTracker()
    report = orchestrator.scout_sweep(
        FakeSource(frame), DEFAULT_REGIONS, TemplateLibrary(tmp_path),
        ex, tracker, comp=COMP, settle_s=0.0, mode_profile=mode,
    )
    assert report["tracked"] == 6
    assert len(ex.log) == 6


def test_return_season_item_aliases_and_custom_recipes():
    fuxing = profiles.get_season("return_fuxing")
    legacy_comp = CompConfig(
        name="福星测试",
        units=[
            UnitPlan(name="老主C", cost=4, role="carry", core=True,
                     items=["炽天使之拥", "复活甲"]),
        ],
    )
    state = GameState(
        gold=10,
        level=7,
        hp=80,
        round_text="3-2",
        board=["老主C"],
        item_bench=["女神之泪", "女神之泪", "暴风大剑", "锁子甲"] + [None] * 6,
    )
    actions = decide(state, legacy_comp, season=fuxing)
    crafted_reasons = " ".join(a.reason for a in actions if a.kind == "craft_equip")
    assert "蓝霸符" in crafted_reasons
    assert "夜之锋刃" in crafted_reasons

    # Custom extra_recipes override on a custom SeasonProfile.
    custom_season = profiles.SeasonProfile(
        season_id="custom_set",
        label="自定义赛季",
        extra_recipes={"暴风大剑+反曲之弓": "赛季专属神装"},
    )
    extra = custom_season.parsed_extra_recipes()
    assert items.craft_result("暴风大剑", "反曲之弓", extra_recipes=extra) == "赛季专属神装"
    assert items.recipe_for("赛季专属神装", extra_recipes=extra) == ("反曲之弓", "暴风大剑")


def test_init_season_init_mode_and_layered_regions(tmp_path):
    sdir = profiles.init_season("s14_cyber", label="S14 赛博之城", base="return_s6", root=tmp_path)
    mdir = profiles.init_mode("turbo_fun", label="极速娱乐", base="hyper_roll", root=tmp_path)
    assert (sdir / "season.json").exists()
    assert (sdir / "comp.json").exists()
    assert (sdir / "templates").is_dir()
    assert (mdir / "mode.json").exists()

    assert "s14_cyber" in profiles.list_seasons(root=tmp_path)
    assert "turbo_fun" in profiles.list_modes(root=tmp_path)

    # Layering: season overrides gold, mode overrides hp, explicit overrides round.
    save_regions({"gold": Region(0.11, 0.22, 0.33, 0.44)}, sdir / "regions.json")
    save_regions({"hp": Region(0.51, 0.52, 0.61, 0.62)}, mdir / "regions.json")
    explicit = tmp_path / "explicit.json"
    save_regions({"round": Region(0.71, 0.72, 0.81, 0.82)}, explicit)

    rp = profiles.resolve_profile("turbo_fun", "s14_cyber", root=tmp_path)
    merged = rp.load_regions(explicit_path=explicit)
    assert merged["gold"] == Region(0.11, 0.22, 0.33, 0.44)
    assert merged["hp"] == Region(0.51, 0.52, 0.61, 0.62)
    assert merged["round"] == Region(0.71, 0.72, 0.81, 0.82)
    assert "btn_refresh" in merged  # default preserved


def test_cli_profile_commands_and_unknown_mode():
    assert cli.main(["profile", "list"]) == 0
    assert cli.main(["profile", "show", "--game-mode", "double_up", "--season", "return_s6"]) == 0
    assert cli.main(["demo", "--game-mode", "fortunes_favor", "--season", "return_fuxing"]) == 0
    assert cli.main(["items", "--comp", "config/comp.example.json",
                     "--game-mode", "hyper_roll", "--season", "return_fuxing",
                     "--have", "大剑,锁子甲,眼泪,眼泪", "--board", "示例主C"]) == 0
    assert cli.main(["profile", "show", "--game-mode", "nonexistent_mode"]) == 2
