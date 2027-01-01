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
from .recognition import TemplateLibrary, board_cells, recognize_slots
from .regions import Region
from .state import GameState


def read_state(
    frame,
    regions: dict[str, Region],
    lib: TemplateLibrary,
    use_ocr: bool = True,
    read_board: bool = False,
) -> GameState:
    state = GameState()
    if use_ocr:
        from . import ocr

        if "gold" in regions:
            state.gold = ocr.read_int(regions["gold"].crop(frame), min_val=0, max_val=999)
        if "level" in regions:
            state.level = ocr.read_int(regions["level"].crop(frame), min_val=1, max_val=10)
        if "hp" in regions:
            state.hp = ocr.read_int(regions["hp"].crop(frame), min_val=0, max_val=100)
        if "round" in regions:
            state.round_text = ocr.read_round(regions["round"].crop(frame))
    state.shop = recognize_slots(frame, regions, "shop", 5, lib)
    state.bench = recognize_slots(frame, regions, "bench", 9, lib)
    if read_board and "board" in regions and len(lib) > 0:
        units: list[str | None] = []
        for _, _, cell_crop in board_cells(frame, regions["board"]):
            name, _ = lib.match(cell_crop)
            if name:
                units.append(name)
        state.board = units
    return state


def execute(actions: list[Action], frame, regions: dict[str, Region],
            executor: Executor) -> None:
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
    templates_dir: str | Path = "calibration/templates",
    max_errors: int = 5,
) -> int:
    if mode not in ("hint", "custom"):
        raise ValueError(f"unknown mode {mode!r}")
    lib = TemplateLibrary(templates_dir)
    executor = Executor(serial=serial, dry_run=not (mode == "custom" and live))
    replay = None
    if replay_path:
        rp = Path(replay_path)
        rp.parent.mkdir(parents=True, exist_ok=True)
        replay = open(rp, "a", encoding="utf-8")
    consecutive_errors = 0
    try:
        for i in range(rounds):
            t0 = time.perf_counter()
            try:
                frame = cap.screencap(serial, raw=raw)
                consecutive_errors = 0
            except cap.CaptureError as e:
                consecutive_errors += 1
                print(f"[{i}] capture error ({consecutive_errors}/{max_errors}): {e}")
                if consecutive_errors >= max_errors:
                    print("too many consecutive capture errors, aborting")
                    return 1
                time.sleep(min(interval, 1.0))
                continue

            state = read_state(frame, regions, lib)
            actions = decide(state, comp)
            elapsed = time.perf_counter() - t0
            ms = elapsed * 1000
            print(f"[{i}] gold={state.gold} lv={state.level} hp={state.hp} "
                  f"round={state.round_text!r} shop={state.shop} "
                  f"-> {[(a.kind, a.slot, a.reason) for a in actions]} {ms:.0f}ms")
            if replay:
                replay.write(json.dumps(
                    {"ts": time.time(), "ms": round(ms, 1),
                     "state": asdict(state),
                     "actions": [asdict(a) for a in actions]},
                    ensure_ascii=False) + "\n")
                replay.flush()
            if mode == "custom":
                execute(actions, frame, regions, executor)
            sleep_for = max(0.0, interval - (time.perf_counter() - t0))
            if sleep_for > 0:
                time.sleep(sleep_for)
    except KeyboardInterrupt:
        print("stopped by user")
    finally:
        if replay:
            replay.close()
    return 0

