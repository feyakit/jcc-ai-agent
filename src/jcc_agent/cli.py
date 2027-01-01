"""Command line entry: doctor / capture / benchmark / grid / watch / run / data / ai / replay."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from . import capture as cap
from . import profiles as prof_mod
from .state import GameState


def _resolve_cli_profile(args) -> prof_mod.RuntimeProfile:
    return prof_mod.resolve_profile(
        game_mode=getattr(args, "game_mode", "standard"),
        season=getattr(args, "season", "current"),
    )


def cmd_doctor(_args) -> int:
    print(f"backends={cap.available_backends()}")
    print(f"modes={list(prof_mod.list_modes().keys())} "
          f"seasons={list(prof_mod.list_seasons().keys())}")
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
    import cv2

    frame = cap.screencap(args.serial, raw=args.raw)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), frame)
    print(f"saved {out} shape={frame.shape}")
    return 0


def cmd_benchmark(args) -> int:
    res = cap.benchmark(
        frames=args.frames,
        serial=args.serial,
        raw=args.raw,
        backend=args.backend,
        max_size=args.max_size,
        max_fps=args.max_fps,
    )
    print(json.dumps(res, ensure_ascii=False))
    return 0


def cmd_grid(args) -> int:
    """Draw calibration regions over a screenshot for visual checking."""
    import cv2

    frame = cv2.imread(args.image)
    if frame is None:
        print(f"cannot read {args.image}")
        return 1
    prof = _resolve_cli_profile(args)
    regions = prof.load_regions(args.regions)
    h, w = frame.shape[:2]
    for name, r in regions.items():
        cv2.rectangle(frame, (int(r.x0 * w), int(r.y0 * h)),
                      (int(r.x1 * w), int(r.y1 * h)), (0, 255, 0), 2)
        cv2.putText(frame, name, (int(r.x0 * w), max(16, int(r.y0 * h) - 4)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), frame)
    print(f"saved {out} ({prof.mode.name}/{prof.season.season_id})")
    return 0


def cmd_crop_template(args) -> int:
    """Crop a calibrated region from a screenshot into the season template library."""
    import cv2

    from .recognition import extract_template

    frame = cv2.imread(args.image)
    if frame is None:
        print(f"cannot read {args.image}")
        return 1
    prof = _resolve_cli_profile(args)
    regions = prof.load_regions(args.regions)
    region = regions.get(args.slot)
    if region is None:
        print(f"unknown region slot: {args.slot}")
        return 1
    if args.templates_dir:
        base_dir = Path(args.templates_dir)
    elif args.slot.startswith("item_"):
        base_dir = prof.item_templates_dir
    else:
        base_dir = prof.templates_dir
    out = base_dir / f"{args.name}.png"
    extract_template(frame, region, out)
    print(f"saved template {out}")
    return 0


def cmd_watch(args) -> int:
    """Loop: capture + OCR numeric fields, print state each round."""
    from . import ocr

    prof = _resolve_cli_profile(args)
    regions = prof.load_regions(args.regions)
    try:
        with cap.open_capture(backend=args.backend, serial=args.serial, raw=args.raw) as src:
            for i in range(args.rounds):
                t0 = time.perf_counter()
                frame = src.grab()
                state = GameState(
                    gold=ocr.read_int(regions["gold"].crop(frame), min_val=0, max_val=999),
                    level=ocr.read_int(regions["level"].crop(frame), min_val=1, max_val=10),
                    hp=ocr.read_int(regions["hp"].crop(frame), min_val=0, max_val=prof.mode.max_hp),
                    round_text=ocr.read_round(regions["round"].crop(frame)),
                )
                elapsed = time.perf_counter() - t0
                print(f"[{i}] ({prof.mode.name}/{prof.season.season_id}) gold={state.gold} "
                      f"level={state.level} hp={state.hp} round={state.round_text!r} "
                      f"stage={state.stage} backend={src.backend} {elapsed * 1000:.0f}ms")
                sleep_for = max(0.0, args.interval - elapsed)
                if sleep_for > 0:
                    time.sleep(sleep_for)
    except KeyboardInterrupt:
        print("stopped by user")
    return 0


def cmd_run(args) -> int:
    from .config import load_comp
    from .orchestrator import run

    if args.mode == "custom" and args.live and not args.i_confirm_custom:
        print("refusing live execution without --i-confirm-custom "
              "(custom / vs-AI research games only)")
        return 2
    prof = _resolve_cli_profile(args)
    comp_path = args.comp or prof.comp_path
    templates_dir = args.templates_dir or prof.templates_dir
    item_templates_dir = args.item_templates_dir or prof.item_templates_dir
    return run(mode=args.mode, comp=load_comp(comp_path),
               regions=prof.load_regions(args.regions), serial=args.serial,
               rounds=args.rounds, interval=args.interval, live=args.live,
               replay_path=args.replay, raw=args.raw, backend=args.backend,
               templates_dir=templates_dir,
               item_templates_dir=item_templates_dir,
               read_board=args.read_board,
               mode_profile=prof.mode,
               season_profile=prof.season)


def cmd_items(args) -> int:
    """Offline item crafting, equipping, and carousel component priority planner."""
    from .config import load_comp
    from .items import missing_components, plan_items

    prof = _resolve_cli_profile(args)
    comp = load_comp(args.comp or prof.comp_path)
    have = [x.strip() for x in args.have.split(",") if x.strip()]
    board = [x.strip() for x in args.board.split(",") if x.strip()] if args.board else [
        u.name for u in comp.units
    ]
    extra_aliases = prof.season.item_aliases or None
    extra_recipes = prof.season.parsed_extra_recipes() or None
    plan = plan_items(
        item_bench=have,
        comp=comp,
        board_units=board,
        stage=args.stage,
        hp=args.hp,
        allow_slam=True if args.slam else None,
        slam_component_limit=prof.mode.slam_component_limit,
        slam_from_stage=prof.mode.slam_from_stage,
        roll_below_hp=prof.mode.roll_below_hp,
        extra_aliases=extra_aliases,
        extra_recipes=extra_recipes,
    )
    print(f"profile: mode={prof.mode.name} ({prof.mode.label}) | "
          f"season={prof.season.season_id} ({prof.season.label})")
    if plan:
        print("recommended crafts/equips:")
        for a in plan:
            slots = f"slot {a.slot_a}" if a.slot_b is None else f"slots {a.slot_a}+{a.slot_b}"
            print(f"  [{a.kind}] {slots}: {a.reason} (score={a.score})")
    else:
        print("no craft/equip recommended (hold components for BIS)")
    priority = missing_components(
        have, comp, extra_aliases=extra_aliases, extra_recipes=extra_recipes
    )
    if priority:
        print("carousel/anvil priority:", ", ".join(f"{c}({w})" for c, w in priority[:5]))
    return 0


def cmd_scout(args) -> int:
    """Recognize an opponent's 4x7 board from a screenshot and run counter-positioning."""
    import cv2

    from .config import load_comp
    from .positioning import heuristic_positions, search_positions
    from .recognition import TemplateLibrary
    from .scouting import BoardUnit, ScoutTracker, recognize_board, snapshot_to_sim_units, unit_to_sim

    frame = cv2.imread(args.image)
    if frame is None:
        print(f"cannot read {args.image}")
        return 1
    prof = _resolve_cli_profile(args)
    regions = prof.load_regions(args.regions)
    comp = load_comp(args.comp or prof.comp_path)
    lib = TemplateLibrary(args.templates_dir or prof.templates_dir)
    units = recognize_board(frame, regions["board"], lib, threshold=args.threshold, comp=comp)

    tracker = ScoutTracker()
    snap = tracker.record(args.opponent, units, round_text=args.round)
    report = tracker.lobby_report(comp)
    print(f"scouted {args.opponent} ({prof.mode.name}/{prof.season.season_id}): "
          f"{len(units)} units, power={snap.power_score}, carry_side={snap.carry_side}")
    for u in units:
        print(f"  ({u.row},{u.col}) {u.name} role={u.role} conf={u.confidence}")
    if report["contested"]:
        print("contested comp units:", report["contested"])

    if units and comp.units:
        roles = [u.role for u in comp.units]
        hpos = heuristic_positions(roles)
        ours = [
            unit_to_sim(BoardUnit(u.name, hpos[i][0], hpos[i][1], star=2, role=u.role, cost=u.cost),
                        team=0, mirror=False, comp=comp)
            for i, u in enumerate(comp.units)
        ]
        enemy = snapshot_to_sim_units(snap, comp=comp)
        best, score = search_positions(ours, enemy, iterations=args.iterations)
        print("counter positioning:", list(zip([u.name for u in comp.units], best)),
              f"score={score:.3f}")
    return 0


def cmd_profile(args) -> int:
    from dataclasses import asdict

    if args.action == "list":
        print("Modes:")
        for m in prof_mod.list_modes().values():
            print(f"  {m.name:<16} {m.label} | interest={m.has_interest} "
                  f"xp={m.can_buy_xp} max_hp={m.max_hp} opp={m.opponent_count}")
        print("Seasons:")
        for s in prof_mod.list_seasons().values():
            print(f"  {s.season_id:<16} {s.label} | source={s.data_source} "
                  f"aliases={len(s.item_aliases)}")
        return 0
    if args.action == "show":
        prof = _resolve_cli_profile(args)
        payload = {
            "mode": asdict(prof.mode),
            "season": asdict(prof.season),
            "paths": {
                "comp": str(prof.comp_path),
                "templates_dir": str(prof.templates_dir),
                "item_templates_dir": str(prof.item_templates_dir),
                "data_cache": str(prof.data_cache_path),
                "region_layers": [str(p) for p in prof.region_layers],
            },
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    if args.action == "init-season":
        if not args.name.strip():
            print("provide a season id, e.g.: jcc-agent profile init-season s14_cyber --label 'S14 赛博之城'")
            return 1
        out = prof_mod.init_season(args.name, label=args.label, base=args.base or "current")
        print(f"initialized season profile at {out}")
        return 0
    if args.action == "init-mode":
        if not args.name.strip():
            print("provide a mode name, e.g.: jcc-agent profile init-mode my_fun --base fortunes_favor")
            return 1
        out = prof_mod.init_mode(args.name, label=args.label, base=args.base or "standard")
        print(f"initialized mode profile at {out}")
        return 0
    return 1


def cmd_demo(args) -> int:
    """Offline demo: decision + item crafting + multi-opponent counter-positioning."""
    from .config import load_comp
    from .decision import decide
    from .positioning import heuristic_positions, search_positions_vs_opponents
    from .scouting import BoardUnit, ScoutTracker, snapshot_to_sim_units
    from .simulator import SimUnit

    prof = _resolve_cli_profile(args)
    comp = load_comp("config/comp.example.json")
    hp = min(68, prof.mode.max_hp)
    state = GameState(
        gold=52,
        level=7,
        hp=hp,
        round_text="4-1",
        shop=["示例主C", None, "示例主坦", None, None],
        bench=["示例副C", "示例副C"] + [None] * 7,
        board=["示例主坦", "示例主C"],
        item_bench=["暴风大剑", "拳套", "巨人腰带", "巨人腰带", "锁子甲", "负极斗篷"] + [None] * 4,
    )
    print(f"profile: mode={prof.mode.name} ({prof.mode.label}) | season={prof.season.season_id}")
    print("decisions:", [(a.kind, a.slot, a.reason) for a in decide(state, comp, mode=prof.mode, season=prof.season)])

    tracker = ScoutTracker()
    tracker.record("opp_left", [
        BoardUnit("对手主坦", 0, 2, star=2, role="tank", cost=4),
        BoardUnit("对手主C", 3, 0, star=2, role="carry", cost=4, items=["无尽之刃"]),
    ], round_text="4-1", hp=75)
    tracker.record("opp_right", [
        BoardUnit("对手主坦", 0, 4, star=2, role="tank", cost=4),
        BoardUnit("示例主C", 3, 6, star=2, role="carry", cost=4, items=["无尽之刃", "最后的轻语"]),
    ], round_text="4-1", hp=82)
    print("lobby report:", json.dumps(tracker.lobby_report(comp), ensure_ascii=False))

    roles = [u.role for u in comp.units]
    pos = heuristic_positions(roles)
    ours = [SimUnit(u.name, 0, pos[i][0], pos[i][1],
                    hp=1800 if u.role == "tank" else 900,
                    dps=60 if u.role == "tank" else 160,
                    attack_range=1 if u.role in ("tank", "flex") else 4)
            for i, u in enumerate(comp.units)]
    enemies = [snapshot_to_sim_units(s, comp=comp) for s in tracker.likely_next_opponents()]
    t0 = time.perf_counter()
    best, score = search_positions_vs_opponents(ours, enemies, iterations=500)
    ms = (time.perf_counter() - t0) * 1000
    print("heuristic:", pos)
    print("multi-opp searched:", best, "avg_score", round(score, 3), f"({ms:.0f}ms)")
    return 0


def cmd_replay(args) -> int:
    from . import ai

    try:
        print(ai.summarize_replay(args.path, max_events=args.events))
    except FileNotFoundError as e:
        print(f"FAIL: {e}")
        return 1
    return 0


def cmd_data(args) -> int:
    from dataclasses import asdict

    from . import data as jcc_data

    prof = _resolve_cli_profile(args)
    cache_path = prof.data_cache_path

    if args.action == "sync":
        d = jcc_data.sync(cache=cache_path)
        print(f"synced {d['fetched_at']} -> {cache_path}: comps={len(d['comps'])} "
              f"equips={len(d['equips'])} hexes={len(d['hexes'])}")
        return 0
    d = jcc_data.load_cache(cache=cache_path)
    if d is None:
        print(f"no cache at {cache_path}; run: jcc-agent data sync")
        return 1
    if args.action == "list":
        for c in jcc_data.rank_comps(d, args.top):
            heroes = ",".join(h["heroName"] for h in c.get("heroes", []))
            print(f"[{c.get('tier')}] {c['name']} avg={c.get('avgPlacement')} "
                  f"top4={c.get('top4Rate')}% win={c.get('topRate')}% "
                  f"samples={c.get('sampleCount')} heroes={heroes}")
        return 0
    if args.action == "use":
        if not args.name.strip():
            print("specify a comp name substring, e.g.: jcc-agent data use 琴女17")
            return 1
        comps = jcc_data.rank_comps(d, 100)
        match = next((c for c in comps if args.name in c["name"]), None)
        if match is None:
            print(f"comp not found: {args.name}")
            return 1
        cfg = jcc_data.comp_to_config(match, d)
        out = Path(args.out) if args.out else prof.comp_path
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(asdict(cfg), ensure_ascii=False, indent=2),
                       encoding="utf-8")
        print(f"wrote {out}: {cfg.name} units={[u.name for u in cfg.units]}")
        return 0
    return 1


def cmd_ai(args) -> int:
    from . import ai
    from . import data as jcc_data

    try:
        if args.action == "status":
            info = ai.config_summary()
            if info["configured"]:
                print(f"configured: model={info['model']} base_url={info['base_url']}")
            else:
                print("not configured: set JCC_AI_BASE_URL / JCC_AI_API_KEY / JCC_AI_MODEL")
            return 0
        if args.action == "ask":
            if not args.question.strip():
                print("provide a question, e.g.: jcc-agent ai ask '4-1 该不该大搜？'")
                return 1
            print(ai.chat(args.question))
            return 0
        if args.action == "recommend":
            d = jcc_data.load_cache()
            if d is None:
                print("no data cache; run: jcc-agent data sync")
                return 1
            lines = [f"{c['name']} avg={c.get('avgPlacement')} "
                     f"top4={c.get('top4Rate')}% win={c.get('topRate')}%"
                     for c in jcc_data.rank_comps(d, 10)]
            print(ai.recommend_comp("\n".join(lines), args.question))
            return 0
        if args.action == "review":
            if not args.question.strip():
                print("provide a replay path, e.g.: jcc-agent ai review var/replay.jsonl")
                return 1
            summary = ai.summarize_replay(args.question)
            print(ai.review_game(summary))
            return 0
        if args.action == "augment":
            opts = [o.strip() for o in args.question.split(",") if o.strip()]
            if len(opts) < 2:
                print("provide comma-separated augments, e.g.: jcc-agent ai augment '升级咯,珠光莲花,开摆'")
                return 1
            print(ai.pick_augment(opts, args.context or "常规对局"))
            return 0
    except (ai.AIUnavailable, FileNotFoundError) as e:
        print(f"AI unavailable: {e}")
        return 1
    return 1


def _add_profile_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--game-mode", default="standard",
        help="game mode profile (standard / hyper_roll / fortunes_favor / double_up / custom)",
    )
    parser.add_argument(
        "--season", default="current",
        help="season/set profile (current / return_fuxing / return_s6 / return_s9 / custom)",
    )


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="jcc-agent")
    p.add_argument("--serial", default=None, help="adb device serial")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor").set_defaults(fn=cmd_doctor)

    c = sub.add_parser("capture")
    c.add_argument("--out", default="calibration/shot.png")
    c.add_argument("--raw", action="store_true", help="use raw ADB framebuffer capture")
    c.set_defaults(fn=cmd_capture)

    b = sub.add_parser("benchmark")
    b.add_argument("--frames", type=int, default=20)
    b.add_argument("--raw", action="store_true", help="benchmark raw ADB framebuffer capture")
    b.add_argument("--backend", choices=["auto", "screencap", "raw", "scrcpy", "screenrecord"],
                   default="screencap")
    b.add_argument("--max-size", type=int, default=1280)
    b.add_argument("--max-fps", type=int, default=30)
    b.set_defaults(fn=cmd_benchmark)

    g = sub.add_parser("grid")
    g.add_argument("image")
    g.add_argument("--regions", default=None)
    g.add_argument("--out", default="calibration/grid.png")
    _add_profile_args(g)
    g.set_defaults(fn=cmd_grid)

    ct = sub.add_parser("crop-template")
    ct.add_argument("image", help="calibration screenshot path")
    ct.add_argument("--slot", required=True, help="region name, e.g. shop_0 or item_0")
    ct.add_argument("--name", required=True, help="unit or item name (or name__2 for variants)")
    ct.add_argument("--regions", default=None)
    ct.add_argument("--templates-dir", default=None)
    _add_profile_args(ct)
    ct.set_defaults(fn=cmd_crop_template)

    w = sub.add_parser("watch")
    w.add_argument("--regions", default=None)
    w.add_argument("--rounds", type=int, default=10)
    w.add_argument("--interval", type=float, default=2.0)
    w.add_argument("--raw", action="store_true")
    w.add_argument("--backend", choices=["auto", "screencap", "raw", "scrcpy", "screenrecord"],
                   default="screencap")
    _add_profile_args(w)
    w.set_defaults(fn=cmd_watch)

    r = sub.add_parser("run")
    r.add_argument("--mode", choices=["hint", "custom"], default="hint")
    r.add_argument("--comp", default=None)
    r.add_argument("--regions", default=None)
    r.add_argument("--templates-dir", default=None)
    r.add_argument("--item-templates-dir", default=None)
    r.add_argument("--read-board", action="store_true", help="also recognize own 4x7 board")
    r.add_argument("--rounds", type=int, default=100)
    r.add_argument("--interval", type=float, default=2.0)
    r.add_argument("--raw", action="store_true")
    r.add_argument("--backend", choices=["auto", "screencap", "raw", "scrcpy", "screenrecord"],
                   default="screencap")
    r.add_argument("--live", action="store_true",
                   help="actually send taps (custom mode only)")
    r.add_argument("--i-confirm-custom", action="store_true",
                   help="confirm this is a custom / vs-AI research game")
    r.add_argument("--replay", default=None, help="JSONL replay log path")
    _add_profile_args(r)
    r.set_defaults(fn=cmd_run)

    it = sub.add_parser("items")
    it.add_argument("--comp", default=None)
    it.add_argument("--have", required=True, help="comma-separated components/items on item bench")
    it.add_argument("--board", default="", help="comma-separated units currently on board")
    it.add_argument("--stage", type=int, default=3)
    it.add_argument("--hp", type=int, default=70)
    it.add_argument("--slam", action="store_true", help="allow flexible non-BIS slams")
    _add_profile_args(it)
    it.set_defaults(fn=cmd_items)

    sc = sub.add_parser("scout")
    sc.add_argument("image", help="opponent board screenshot path")
    sc.add_argument("--comp", default=None)
    sc.add_argument("--regions", default=None)
    sc.add_argument("--templates-dir", default=None)
    sc.add_argument("--opponent", default="opponent_0")
    sc.add_argument("--round", default="4-1")
    sc.add_argument("--threshold", type=float, default=0.72)
    sc.add_argument("--iterations", type=int, default=500)
    _add_profile_args(sc)
    sc.set_defaults(fn=cmd_scout)

    pf = sub.add_parser("profile")
    pf.add_argument("action", choices=["list", "show", "init-season", "init-mode"])
    pf.add_argument("name", nargs="?", default="")
    pf.add_argument("--label", default="", help="display label for new profile")
    pf.add_argument("--base", default="", help="base profile to clone from")
    _add_profile_args(pf)
    pf.set_defaults(fn=cmd_profile)

    dm = sub.add_parser("demo")
    _add_profile_args(dm)
    dm.set_defaults(fn=cmd_demo)

    rp = sub.add_parser("replay")
    rp.add_argument("path", help="JSONL replay log path")
    rp.add_argument("--events", type=int, default=25)
    rp.set_defaults(fn=cmd_replay)

    d = sub.add_parser("data")
    d.add_argument("action", choices=["sync", "list", "use"])
    d.add_argument("name", nargs="?", default="")
    d.add_argument("--top", type=int, default=10)
    d.add_argument("--out", default=None)
    _add_profile_args(d)
    d.set_defaults(fn=cmd_data)

    a = sub.add_parser("ai")
    a.add_argument("action", choices=["status", "ask", "recommend", "review", "augment"])
    a.add_argument("question", nargs="?", default="")
    a.add_argument("--context", default="", help="game context for augment arbitration")
    a.set_defaults(fn=cmd_ai)

    args = p.parse_args(argv)
    try:
        return args.fn(args)
    except ValueError as e:
        print(f"FAIL: {e}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())



