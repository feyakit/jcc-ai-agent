"""Main loop: capture -> recognize -> decide -> act (or hint).

Modes:
- hint:   print advice only, never touch the phone (ranked-safe).
- custom: execute actions; only for custom / vs-AI research games.
          Requires explicit confirmation flag, dry-run unless --live.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict
from pathlib import Path

from . import capture as cap
from .config import CompConfig
from .decision import Action, decide
from .executor import Executor
from .profiles import ModeProfile, SeasonProfile, get_mode, get_season
from .recognition import TemplateLibrary, board_cells, recognize_slots
from .regions import Region, board_cell_center_px
from .scouting import ScoutTracker, recognize_board, scout_lobby_targets
from .state import GameState


def read_state(
    frame,
    regions: dict[str, Region],
    lib: TemplateLibrary,
    use_ocr: bool = True,
    read_board: bool = False,
    item_lib: TemplateLibrary | None = None,
    max_hp: int = 100,
) -> GameState:
    state = GameState()
    if use_ocr:
        from . import ocr

        if "gold" in regions:
            state.gold = ocr.read_int(regions["gold"].crop(frame), min_val=0, max_val=999)
        if "level" in regions:
            state.level = ocr.read_int(regions["level"].crop(frame), min_val=1, max_val=10)
        if "hp" in regions:
            state.hp = ocr.read_int(regions["hp"].crop(frame), min_val=0, max_val=max_hp)
        if "round" in regions:
            state.round_text = ocr.read_round(regions["round"].crop(frame))
    state.shop = recognize_slots(frame, regions, "shop", 5, lib)
    state.bench = recognize_slots(frame, regions, "bench", 9, lib)
    if item_lib is not None and len(item_lib) > 0:
        state.item_bench = recognize_slots(frame, regions, "item", 10, item_lib)
    if read_board and "board" in regions and len(lib) > 0:
        units: list[str | None] = []
        for r, c, cell_crop in board_cells(frame, regions["board"]):
            name, _ = lib.match(cell_crop)
            if name:
                units.append(name)
                state.board_positions.setdefault(name, (r, c))
        state.board = units
    return state


def _resolve_target_px(
    target_unit: str | None,
    frame,
    regions: dict[str, Region],
    state: GameState | None,
) -> tuple[int, int] | None:
    """Locate pixel center for dragging an item onto a unit on board or bench."""
    board_reg = regions.get("board")
    if state is not None and target_unit:
        pos = state.board_positions.get(target_unit)
        if pos is not None and board_reg is not None:
            return board_cell_center_px(frame, board_reg, pos[0], pos[1])
        for idx, bname in enumerate(state.bench):
            if bname == target_unit:
                breg = regions.get(f"bench_{idx}")
                if breg is not None:
                    return breg.center_px(frame)
    if board_reg is not None:
        return board_reg.center_px(frame)
    return None


def execute(
    actions: list[Action],
    frame,
    regions: dict[str, Region],
    executor: Executor,
    state: GameState | None = None,
) -> None:
    if executor.bounds is None and hasattr(frame, "shape") and len(frame.shape) >= 2:
        executor.bounds = (frame.shape[1], frame.shape[0])
    for a in actions:
        if a.kind == "buy" and a.slot is not None:
            reg = regions.get(f"shop_{a.slot}")
            if reg is not None:
                x, y = reg.center_px(frame)
                executor.tap(x, y)
        elif a.kind == "sell" and a.slot is not None:
            bench_reg = regions.get(f"bench_{a.slot}")
            sell_reg = regions.get("shop_2") or regions.get("shop_0")
            if bench_reg is not None and sell_reg is not None:
                x0, y0 = bench_reg.center_px(frame)
                x1, y1 = sell_reg.center_px(frame)
                executor.swipe(x0, y0, x1, y1, ms=220)
        elif a.kind == "equip" and a.slot is not None:
            item_reg = regions.get(f"item_{a.slot}")
            dst = _resolve_target_px(a.target, frame, regions, state)
            if item_reg is not None and dst is not None:
                x0, y0 = item_reg.center_px(frame)
                executor.swipe(x0, y0, dst[0], dst[1], ms=260)
        elif a.kind == "craft_equip" and a.slot is not None and a.slot2 is not None:
            reg_a = regions.get(f"item_{a.slot}")
            reg_b = regions.get(f"item_{a.slot2}")
            dst = _resolve_target_px(a.target, frame, regions, state)
            if reg_a is not None and reg_b is not None and dst is not None:
                # Drag component A onto the unit, then component B onto the same unit to craft.
                x0, y0 = reg_a.center_px(frame)
                executor.swipe(x0, y0, dst[0], dst[1], ms=260)
                x1, y1 = reg_b.center_px(frame)
                executor.swipe(x1, y1, dst[0], dst[1], ms=260)
        elif a.kind == "level_up":
            reg = regions.get("btn_level_up")
            if reg is not None:
                x, y = reg.center_px(frame)
                executor.tap(x, y)
        elif a.kind == "refresh":
            reg = regions.get("btn_refresh")
            if reg is not None:
                x, y = reg.center_px(frame)
                executor.tap(x, y)


def scout_sweep(
    source: cap.FrameSource,
    regions: dict[str, Region],
    lib: TemplateLibrary,
    executor: Executor,
    tracker: ScoutTracker,
    comp: CompConfig | None = None,
    round_text: str = "",
    settle_s: float = 0.35,
    max_opponents: int | None = None,
    mode_profile: ModeProfile | None = None,
) -> dict:
    """Tap through opponent sidebar portraits, recognize boards, and return lobby report."""
    board_reg = regions.get("board")
    if board_reg is None:
        return tracker.lobby_report(comp)
    opp_count = (
        max_opponents
        if max_opponents is not None
        else (mode_profile.opponent_count if mode_profile is not None else 7)
    )
    initial = source.grab()
    targets = scout_lobby_targets(initial, regions, count=opp_count)
    for opp_id, (x, y) in targets:
        executor.tap(x, y)
        if settle_s > 0:
            time.sleep(settle_s)
        frame = source.grab(new_only=source.backend in ("scrcpy", "screenrecord"))
        units = recognize_board(frame, board_reg, lib, comp=comp)
        tracker.record(opp_id, units, round_text=round_text)
    return tracker.lobby_report(comp)


def run(
    mode: str,
    comp: CompConfig,
    regions: dict[str, Region],
    serial: str | None = None,
    rounds: int = 100,
    interval: float = 2.0,
    live: bool = False,
    replay_path: str | Path | None = None,
    raw: bool = False,
    backend: str = "screencap",
    templates_dir: str | Path = "calibration/templates",
    item_templates_dir: str | Path = "calibration/item_templates",
    read_board: bool = False,
    game_mode: str = "standard",
    season: str = "current",
    mode_profile: ModeProfile | None = None,
    season_profile: SeasonProfile | None = None,
    max_errors: int = 5,
) -> int:
    if mode not in ("hint", "custom"):
        raise ValueError(f"unknown mode {mode!r}")
    m_prof = mode_profile or get_mode(game_mode)
    s_prof = season_profile or get_season(season)
    lib = TemplateLibrary(templates_dir)
    item_lib = TemplateLibrary(item_templates_dir)
    executor = Executor(serial=serial, dry_run=not (mode == "custom" and live))
    replay = None
    if replay_path:
        rp = Path(replay_path)
        rp.parent.mkdir(parents=True, exist_ok=True)
        replay = open(rp, "a", encoding="utf-8")
    consecutive_errors = 0
    try:
        with cap.open_capture(backend=backend, serial=serial, raw=raw) as src:
            for i in range(rounds):
                t0 = time.perf_counter()
                try:
                    frame = src.grab()
                    consecutive_errors = 0
                except cap.CaptureError as e:
                    consecutive_errors += 1
                    print(f"[{i}] capture error ({consecutive_errors}/{max_errors}): {e}")
                    if consecutive_errors >= max_errors:
                        print("too many consecutive capture errors, aborting")
                        return 1
                    time.sleep(min(interval, 1.0))
                    continue

                state = read_state(
                    frame, regions, lib,
                    read_board=read_board,
                    item_lib=item_lib if len(item_lib) > 0 else None,
                    max_hp=m_prof.max_hp,
                )
                actions = decide(state, comp, mode=m_prof, season=s_prof)
                elapsed = time.perf_counter() - t0
                ms = elapsed * 1000
                print(f"[{i}] ({m_prof.name}/{s_prof.season_id}) gold={state.gold} "
                      f"lv={state.level} hp={state.hp} round={state.round_text!r} "
                      f"shop={state.shop} -> {[(a.kind, a.slot, a.reason) for a in actions]} "
                      f"{ms:.0f}ms")
                if replay:
                    replay.write(json.dumps(
                        {"ts": time.time(), "ms": round(ms, 1),
                         "backend": src.backend,
                         "game_mode": m_prof.name,
                         "season": s_prof.season_id,
                         "state": asdict(state),
                         "actions": [asdict(a) for a in actions]},
                        ensure_ascii=False) + "\n")
                    replay.flush()
                if mode == "custom":
                    execute(actions, frame, regions, executor, state=state)
                sleep_for = max(0.0, interval - (time.perf_counter() - t0))
                if sleep_for > 0:
                    time.sleep(sleep_for)
    except KeyboardInterrupt:
        print("stopped by user")
    finally:
        if replay:
            replay.close()
    return 0



