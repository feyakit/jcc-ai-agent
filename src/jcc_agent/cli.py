"""Command line entry: doctor / capture / benchmark / grid / watch."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import cv2

from . import capture as cap
from .regions import load_regions
from .state import GameState


def cmd_doctor(_args) -> int:
    try:
        devices = cap.list_devices()
    except cap.CaptureError as e:
        print(f"FAIL: {e}")
        return 1
    if not devices:
        print("FAIL: no authorized device; enable USB debugging and accept the prompt")
        return 1
    print(f"OK: devices={devices}")
    frame = cap.screencap(devices[0])
    print(f"OK: frame shape={frame.shape} (h, w, c)")
    return 0


def cmd_capture(args) -> int:
    frame = cap.screencap(args.serial)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), frame)
    print(f"saved {out} shape={frame.shape}")
    return 0


def cmd_benchmark(args) -> int:
    print(json.dumps(cap.benchmark(args.frames, args.serial), ensure_ascii=False))
    return 0


def cmd_grid(args) -> int:
    """Draw calibration regions over a screenshot for visual checking."""
    frame = cv2.imread(args.image)
    if frame is None:
        print(f"cannot read {args.image}")
        return 1
    regions = load_regions(args.regions)
    h, w = frame.shape[:2]
    for name, r in regions.items():
        cv2.rectangle(frame, (int(r.x0 * w), int(r.y0 * h)),
                      (int(r.x1 * w), int(r.y1 * h)), (0, 255, 0), 2)
        cv2.putText(frame, name, (int(r.x0 * w), int(r.y0 * h) - 4),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
    out = Path(args.out)
    cv2.imwrite(str(out), frame)
    print(f"saved {out}")
    return 0


def cmd_watch(args) -> int:
    """Loop: capture + OCR numeric fields, print state each round."""
    from . import ocr

    regions = load_regions(args.regions)
    for i in range(args.rounds):
        t0 = time.perf_counter()
        frame = cap.screencap(args.serial)
        state = GameState(
            gold=ocr.read_int(regions["gold"].crop(frame)),
            level=ocr.read_int(regions["level"].crop(frame)),
            round_text=ocr.read_text(regions["round"].crop(frame)),
        )
        ms = (time.perf_counter() - t0) * 1000
        print(f"[{i}] gold={state.gold} level={state.level} "
              f"round={state.round_text!r} stage={state.stage} {ms:.0f}ms")
        time.sleep(args.interval)
    return 0


def cmd_run(args) -> int:
    from .config import load_comp
    from .orchestrator import run

    if args.mode == "custom" and args.live and not args.i_confirm_custom:
        print("refusing live execution without --i-confirm-custom "
              "(custom / vs-AI research games only)")
        return 2
    return run(mode=args.mode, comp=load_comp(args.comp),
               regions=load_regions(args.regions), serial=args.serial,
               rounds=args.rounds, interval=args.interval, live=args.live,
               replay_path=args.replay)


def cmd_demo(_args) -> int:
    """Offline demo: decision + positioning search on synthetic state."""
    from .config import load_comp
    from .decision import decide
    from .positioning import heuristic_positions, search_positions
    from .simulator import SimUnit

    comp = load_comp("config/comp.example.json")
    state = GameState(gold=52, level=7, hp=68, round_text="4-1",
                      shop=["示例主C", None, "示例主坦", None, None],
                      bench=["示例副C", "示例副C"] + [None] * 7)
    print("decisions:", [(a.kind, a.slot, a.reason) for a in decide(state, comp)])
    roles = [u.role for u in comp.units]
    pos = heuristic_positions(roles)
    ours = [SimUnit(u.name, 0, pos[i][0], pos[i][1],
                    hp=1800 if u.role == "tank" else 900,
                    dps=60 if u.role == "tank" else 160,
                    attack_range=1 if u.role in ("tank", "flex") else 4)
            for i, u in enumerate(comp.units)]
    enemy = [SimUnit(f"enemy{i}", 1, 7 - (i // 3), 2 + i % 3,
                     hp=900, dps=70, attack_range=1) for i in range(5)]
    best, score = search_positions(ours, enemy, iterations=500)
    print("heuristic:", pos)
    print("searched: ", best, "score", round(score, 3))
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="jcc-agent")
    p.add_argument("--serial", default=None, help="adb device serial")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor").set_defaults(fn=cmd_doctor)

    c = sub.add_parser("capture")
    c.add_argument("--out", default="calibration/shot.png")
    c.set_defaults(fn=cmd_capture)

    b = sub.add_parser("benchmark")
    b.add_argument("--frames", type=int, default=20)
    b.set_defaults(fn=cmd_benchmark)

    g = sub.add_parser("grid")
    g.add_argument("image")
    g.add_argument("--regions", default="calibration/regions.json")
    g.add_argument("--out", default="calibration/grid.png")
    g.set_defaults(fn=cmd_grid)

    w = sub.add_parser("watch")
    w.add_argument("--regions", default="calibration/regions.json")
    w.add_argument("--rounds", type=int, default=10)
    w.add_argument("--interval", type=float, default=2.0)
    w.set_defaults(fn=cmd_watch)

    r = sub.add_parser("run")
    r.add_argument("--mode", choices=["hint", "custom"], default="hint")
    r.add_argument("--comp", default="config/comp.example.json")
    r.add_argument("--regions", default="calibration/regions.json")
    r.add_argument("--rounds", type=int, default=100)
    r.add_argument("--interval", type=float, default=2.0)
    r.add_argument("--live", action="store_true",
                   help="actually send taps (custom mode only)")
    r.add_argument("--i-confirm-custom", action="store_true",
                   help="confirm this is a custom / vs-AI research game")
    r.add_argument("--replay", default=None, help="JSONL replay log path")
    r.set_defaults(fn=cmd_run)

    sub.add_parser("demo").set_defaults(fn=cmd_demo)

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
