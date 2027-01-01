"""Tests for capture, executor, orchestrator, and CLI entrypoints."""

import json
import struct

import cv2
import numpy as np
import pytest

from jcc_agent import capture, cli, orchestrator
from jcc_agent.config import load_comp
from jcc_agent.decision import Action
from jcc_agent.executor import Executor
from jcc_agent.recognition import TemplateLibrary
from jcc_agent.regions import DEFAULT_REGIONS


def test_decode_raw_screencap_12_and_16_byte_headers():
    w, h = 4, 3
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    rgba[:, :, 0] = 10   # R
    rgba[:, :, 1] = 20   # G
    rgba[:, :, 2] = 30   # B
    rgba[:, :, 3] = 255  # A
    payload = rgba.tobytes()

    buf12 = struct.pack("<III", w, h, 1) + payload
    img12 = capture.decode_raw_screencap(buf12)
    assert img12 is not None and img12.shape == (h, w, 3)
    assert tuple(img12[0, 0]) == (30, 20, 10)  # BGR

    buf16 = struct.pack("<IIII", w, h, 1, 0) + payload
    img16 = capture.decode_raw_screencap(buf16)
    assert img16 is not None and img16.shape == (h, w, 3)

    assert capture.decode_raw_screencap(b"short") is None


def test_benchmark_rejects_zero_frames():
    with pytest.raises(ValueError):
        capture.benchmark(frames=0)


def test_executor_clamps_bounds_in_dry_run():
    ex = Executor(dry_run=True, bounds=(100, 80))
    for _ in range(20):
        ex.tap(0, 0)
        ex.tap(99, 79)
    ex.swipe(0, 0, 99, 79, ms=100)
    assert len(ex.log) == 41
    for entry in ex.log[:-1]:
        _, xs, ys = entry.split()
        assert 0 <= int(xs) < 100
        assert 0 <= int(ys) < 80


def test_orchestrator_execute_all_action_kinds():
    frame = np.zeros((1000, 2000, 3), dtype=np.uint8)
    ex = Executor(dry_run=True)
    actions = [
        Action("buy", 0, "buy"),
        Action("sell", 1, "sell"),
        Action("level_up", None, "lv"),
        Action("refresh", None, "roll"),
        Action("hold", None, "hold"),
    ]
    orchestrator.execute(actions, frame, DEFAULT_REGIONS, ex)
    assert len(ex.log) == 4
    assert ex.log[0].startswith("tap ")
    assert ex.log[1].startswith("swipe ")
    assert ex.log[2].startswith("tap ")
    assert ex.log[3].startswith("tap ")


def test_orchestrator_run_creates_replay_dir_and_recovers_errors(monkeypatch, tmp_path):
    frame = np.zeros((200, 400, 3), dtype=np.uint8)
    calls = {"n": 0}

    def fake_screencap(serial=None, raw=False):
        calls["n"] += 1
        if calls["n"] == 1:
            raise capture.CaptureError("transient usb glitch")
        return frame

    monkeypatch.setattr(capture, "screencap", fake_screencap)
    monkeypatch.setattr(orchestrator, "read_state",
                        lambda f, r, lib, **kw: orchestrator.GameState(
                            gold=20, level=5, hp=80, round_text="3-1"))

    replay_file = tmp_path / "deep" / "var" / "replay.jsonl"
    rc = orchestrator.run(
        mode="hint",
        comp=load_comp("config/comp.example.json"),
        regions=DEFAULT_REGIONS,
        rounds=2,
        interval=0.0,
        replay_path=replay_file,
        templates_dir=tmp_path / "no_tpls",
    )
    assert rc == 0
    assert replay_file.exists()
    lines = replay_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["state"]["hp"] == 80


def test_cli_commands_offline(tmp_path):
    assert cli.main(["demo"]) == 0
    assert cli.main(["ai", "status"]) == 0
    # Refuses live execution without explicit confirmation flag.
    assert cli.main(["run", "--mode", "custom", "--live"]) == 2

    # crop-template + grid on synthetic screenshot
    shot = tmp_path / "shot.png"
    cv2.imwrite(str(shot), np.full((400, 800, 3), 120, dtype=np.uint8))
    grid_out = tmp_path / "out" / "grid.png"
    assert cli.main(["grid", str(shot), "--out", str(grid_out)]) == 0
    assert grid_out.exists()

    tpl_dir = tmp_path / "tpls"
    assert cli.main([
        "crop-template", str(shot), "--slot", "shop_0",
        "--name", "娑娜", "--templates-dir", str(tpl_dir),
    ]) == 0
    assert (tpl_dir / "娑娜.png").exists()
    assert len(TemplateLibrary(tpl_dir)) == 1
