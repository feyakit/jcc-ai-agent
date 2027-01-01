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
from .recognition import TemplateLibrary, recognize_slots
from .regions import Region
from .state import GameState


def read_state(frame, regions: dict[str, Region],
               lib: TemplateLibrary, use_ocr: bool = True) -> GameState:
    state = GameState()
    if use_ocr:
        from . import ocr

        state.gold = ocr.read_int(regions["gold"].crop(frame))
        state.level = ocr.read_int(regions["level"].crop(frame))
        state.round_text = ocr.read_text(regions["round"].crop(frame))
    state.shop = recognize_slots(frame, regions, "shop", 5, lib)
    state.bench = recognize_slots(frame, regions, "bench", 9, lib)
    return state


def execute(actions: list[Action], frame, regions: dict[str, Region],
            executor: Executor) -> None:
    for a in actions:
        if a.kind == "buy" and a.slot is not None:
            x, y = regions[f"shop_{a.slot}"].center_px(frame)
            executor.tap(x, y)
        elif a.kind == "level_up":
            x, y = regions["btn_level_up"].center_px(frame)
            executor.tap(x, y)
        elif a.kind == "refresh":
            x, y = regions["btn_refresh"].center_px(frame)
            executor.tap(x, y)


def run(mode: str, comp: CompConfig, regions: dict[str, Region],
        serial: str | None = None, rounds: int = 100,
        interval: float = 2.0, live: bool = False,
        replay_path: str | Path | None = None) -> int:
    if mode not in ("hint", "custom"):
        raise ValueError(f"unknown mode {mode!r}")
    lib = TemplateLibrary()
    executor = Executor(serial=serial, dry_run=not (mode == "custom" and live))
    replay = open(replay_path, "a", encoding="utf-8") if replay_path else None
    try:
        for i in range(rounds):
            t0 = time.perf_counter()
            frame = cap.screencap(serial)
            state = read_state(frame, regions, lib)
            actions = decide(state, comp)
            ms = (time.perf_counter() - t0) * 1000
            print(f"[{i}] gold={state.gold} lv={state.level} "
                  f"round={state.round_text!r} shop={state.shop} "
                  f"-> {[(a.kind, a.slot, a.reason) for a in actions]} {ms:.0f}ms")
            if replay:
                replay.write(json.dumps(
                    {"ts": time.time(), "state": asdict(state),
                     "actions": [asdict(a) for a in actions]},
                    ensure_ascii=False) + "\n")
                replay.flush()
            if mode == "custom":
                execute(actions, frame, regions, executor)
            time.sleep(interval)
    except KeyboardInterrupt:
        print("stopped by user")
    finally:
        if replay:
            replay.close()
    return 0
