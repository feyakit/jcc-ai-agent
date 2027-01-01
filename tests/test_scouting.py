"""Tests for opponent board scouting, lobby tracking, and multi-opponent positioning."""

import cv2
import numpy as np

from jcc_agent import cli, orchestrator
from jcc_agent.capture import FrameSource
from jcc_agent.config import load_comp
from jcc_agent.executor import Executor
from jcc_agent.positioning import heuristic_positions, search_positions_vs_opponents
from jcc_agent.recognition import TemplateLibrary, board_cells
from jcc_agent.regions import DEFAULT_REGIONS, Region
from jcc_agent.scouting import (
    BoardUnit,
    ScoutTracker,
    mirror_enemy_pos,
    recognize_board,
    snapshot_to_sim_units,
    unit_to_sim,
)

COMP = load_comp("config/comp.example.json")


def test_mirror_enemy_pos():
    # Opponent frontline (0, 0) -> mirrored row 4, col 6.
    assert mirror_enemy_pos(0, 0, flip_cols=True) == (4, 6)
    # Opponent backline right corner (3, 6) -> mirrored row 7, col 0.
    assert mirror_enemy_pos(3, 6, flip_cols=True) == (7, 0)
    assert mirror_enemy_pos(3, 6, flip_cols=False) == (7, 6)


def test_recognize_board_detects_exact_cells(tmp_path):
    rng = np.random.default_rng(42)
    tpl = rng.integers(30, 230, (40, 40, 3), dtype=np.uint8)
    cv2.imwrite(str(tmp_path / "示例主C.png"), tpl)

    frame = np.zeros((1000, 2000, 3), dtype=np.uint8)
    board_reg = Region(0.18, 0.12, 0.82, 0.62)
    # Paint the template into cell (3, 6) of the board region.
    cells = board_cells(frame, board_reg)
    for r, c, crop in cells:
        if (r, c) == (3, 6):
            ch, cw = crop.shape[:2]
            y0, x0 = (ch - 40) // 2, (cw - 40) // 2
            crop[y0:y0 + 40, x0:x0 + 40] = tpl

    lib = TemplateLibrary(tmp_path)
    units = recognize_board(frame, board_reg, lib, threshold=0.85, comp=COMP)
    assert len(units) == 1
    assert units[0].name == "示例主C"
    assert (units[0].row, units[0].col) == (3, 6)
    assert units[0].role == "carry" and units[0].cost == 4


def test_scout_tracker_matchmaking_contested_and_persistence(tmp_path):
    tracker = ScoutTracker()
    for i in range(6):
        tracker.record(
            f"opp_{i}",
            [
                BoardUnit("示例主坦", 0, 3, star=2 if i == 5 else 1, role="tank", cost=4),
                BoardUnit("示例主C", 3, 0 if i % 2 == 0 else 6, star=2 if i >= 4 else 1,
                          role="carry", cost=4, items=["无尽之刃"] if i == 5 else []),
            ],
            round_text="4-1",
            hp=70 - i * 5,
        )

    # Mark 3 recent opponents fought -> excluded from likely_next_opponents.
    tracker.mark_fought("opp_5")
    tracker.mark_fought("opp_4")
    tracker.mark_fought("opp_3")
    likely_ids = [s.opponent_id for s in tracker.likely_next_opponents(max_count=3)]
    assert set(likely_ids) == {"opp_0", "opp_1", "opp_2"}

    # Contested units: opp_4 & opp_5 have 2-star 示例主C (3 each), opp_0..3 have 1-star (1 each) = 10.
    contested = tracker.contested_units(COMP)
    assert contested["示例主C"] == 10

    # Elimination removes dead player from contested count and resets protection window!
    tracker.mark_eliminated("opp_0")
    assert tracker.contested_units(COMP)["示例主C"] == 9
    likely_after_elim = [s.opponent_id for s in tracker.likely_next_opponents(max_count=3)]
    assert likely_after_elim[0] == "opp_5"  # strongest alive is eligible again after reset

    # JSON save/load round-trip.
    p = tmp_path / "lobby.json"
    tracker.save(p)
    loaded = ScoutTracker.load(p)
    assert loaded.lobby_report(COMP)["alive"] == 5
    assert loaded.lobby_report(COMP)["strongest"] == "opp_5"


def test_multi_opponent_positioning_search():
    roles = [u.role for u in COMP.units]
    pos = heuristic_positions(roles)
    ours = [
        unit_to_sim(BoardUnit(u.name, pos[i][0], pos[i][1], star=2, role=u.role, cost=u.cost),
                    team=0, mirror=False, comp=COMP)
        for i, u in enumerate(COMP.units)
    ]
    tracker = ScoutTracker()
    tracker.record("a", [
        BoardUnit("e_tank", 0, 2, star=2, role="tank", cost=4),
        BoardUnit("e_carry", 3, 0, star=2, role="carry", cost=4),
    ])
    tracker.record("b", [
        BoardUnit("e_tank", 0, 4, star=2, role="tank", cost=4),
        BoardUnit("e_carry", 3, 6, star=2, role="carry", cost=4),
    ])
    enemies = [snapshot_to_sim_units(s, comp=COMP) for s in tracker.likely_next_opponents()]
    best, score = search_positions_vs_opponents(ours, enemies, iterations=200, seed=1)
    assert len(best) == len(ours) and len(set(best)) == len(ours)
    assert score > 0


def test_scout_sweep_and_cli_scout(tmp_path):
    class FakeSource(FrameSource):
        backend = "scrcpy"

        def __init__(self, frame):
            self._frame = frame
            self.grabs = 0

        def grab(self, timeout=5.0, new_only=False):
            self.grabs += 1
            return self._frame

    frame = np.zeros((600, 1200, 3), dtype=np.uint8)
    src = FakeSource(frame)
    ex = Executor(dry_run=True)
    tracker = ScoutTracker()
    report = orchestrator.scout_sweep(
        src, DEFAULT_REGIONS, TemplateLibrary(tmp_path), ex, tracker,
        comp=COMP, round_text="4-1", settle_s=0.0, max_opponents=3,
    )
    assert report["tracked"] == 3
    assert len(ex.log) == 3
    assert src.grabs == 4  # 1 initial + 3 opponent grabs

    shot = tmp_path / "opp.png"
    cv2.imwrite(str(shot), frame)
    assert cli.main(["scout", str(shot), "--templates-dir", str(tmp_path), "--iterations", "50"]) == 0
