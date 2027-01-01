"""Tests for scrcpy / screenrecord low-latency video stream capture."""

import os
import threading
import time

import numpy as np
import pytest

from jcc_agent import capture


def test_scaled_dimensions_even_and_aspect_preserving():
    assert capture.scaled_dimensions(2400, 1080, max_size=1280) == (1280, 576)
    assert capture.scaled_dimensions(1081, 2401, max_size=0) == (1080, 2400)
    assert capture.scaled_dimensions(800, 600, max_size=1280) == (800, 600)
    with pytest.raises(ValueError):
        capture.scaled_dimensions(0, 600)


def test_raw_bgr_stream_reader_drops_stale_frames_and_supports_new_only():
    w, h = 8, 6
    r_fd, w_fd = os.pipe()
    r_file = os.fdopen(r_fd, "rb", buffering=0)
    w_file = os.fdopen(w_fd, "wb", buffering=0)

    reader = capture.RawBGRStreamReader(r_file, w, h)
    try:
        # Push 4 frames in a burst with values 10, 20, 30, 40.
        for val in (10, 20, 30, 40):
            frame = np.full((h, w, 3), val, dtype=np.uint8)
            w_file.write(frame.tobytes())
        w_file.flush()

        # Wait briefly so background thread drains all 4 frames.
        deadline = time.perf_counter() + 2.0
        while reader.stats()["frames_received"] < 4 and time.perf_counter() < deadline:
            time.sleep(0.01)

        latest = reader.grab(timeout=1.0)
        assert latest.shape == (h, w, 3)
        assert int(latest[0, 0, 0]) == 40  # zero stale lag: skips 10/20/30

        # Test new_only=True waits for a strictly newer frame.
        def _push_later():
            time.sleep(0.05)
            w_file.write(np.full((h, w, 3), 99, dtype=np.uint8).tobytes())
            w_file.flush()

        t = threading.Thread(target=_push_later)
        t.start()
        fresh = reader.grab(timeout=2.0, new_only=True)
        t.join()
        assert int(fresh[0, 0, 0]) == 99
        st = reader.stats()
        assert st["frames_received"] == 5 and st["stream_fps"] > 0
    finally:
        w_file.close()
        reader.close()


def test_raw_bgr_stream_reader_eof_raises_capture_error():
    r_fd, w_fd = os.pipe()
    os.close(w_fd)
    r_file = os.fdopen(r_fd, "rb", buffering=0)
    reader = capture.RawBGRStreamReader(r_file, 4, 4)
    try:
        with pytest.raises(capture.CaptureError):
            reader.grab(timeout=1.0)
    finally:
        reader.close()


def test_build_stream_commands_and_backend_detection(monkeypatch):
    bins = {"adb": "/usr/bin/adb", "scrcpy": "/usr/bin/scrcpy", "ffmpeg": "/usr/bin/ffmpeg"}
    monkeypatch.setattr(capture.shutil, "which", lambda name: bins.get(name))

    avail = capture.available_backends()
    assert avail == {"screencap": True, "raw": True, "screenrecord": True, "scrcpy": True}

    prod, dec = capture.build_stream_commands("scrcpy", 1280, 576, serial="ABC", max_fps=25)
    assert prod[0] == "/usr/bin/scrcpy"
    assert "--serial" in prod and "ABC" in prod
    assert "--no-playback" in prod and "--record=-" in prod
    assert "scale=1280:576" in dec and "bgr24" in dec

    prod2, dec2 = capture.build_stream_commands("screenrecord", 960, 540)
    assert prod2[0] == "/usr/bin/adb" and "screenrecord" in prod2
    assert "-f" in dec2 and "h264" in dec2

    # Auto fallback when scrcpy & ffmpeg absent -> ScreencapSource(raw=True).
    monkeypatch.setattr(capture.shutil, "which", lambda name: "/usr/bin/adb" if name == "adb" else None)
    src = capture.open_capture("auto")
    assert isinstance(src, capture.ScreencapSource) and src.backend == "raw"
    src.close()
