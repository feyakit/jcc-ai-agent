"""Frame capture from an Android phone over ADB.

Phase 1 uses `adb exec-out screencap -p` (simple, ~100-300ms/frame).
If that is too slow for the decision loop, switch to scrcpy video stream
capture (30-70ms latency) behind the same interface.
"""

from __future__ import annotations

import shutil
import subprocess
import time

import cv2
import numpy as np


class CaptureError(RuntimeError):
    pass


def adb_path() -> str:
    path = shutil.which("adb")
    if not path:
        raise CaptureError("adb not found in PATH; install Android platform-tools")
    return path


def list_devices() -> list[str]:
    out = subprocess.run(
        [adb_path(), "devices"], capture_output=True, text=True, timeout=10
    ).stdout
    devices = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            devices.append(parts[0])
    return devices


def screencap(serial: str | None = None) -> np.ndarray:
    """Return one frame as a BGR numpy array."""
    cmd = [adb_path()]
    if serial:
        cmd += ["-s", serial]
    cmd += ["exec-out", "screencap", "-p"]
    proc = subprocess.run(cmd, capture_output=True, timeout=15)
    if proc.returncode != 0 or not proc.stdout:
        raise CaptureError(f"screencap failed: {proc.stderr.decode(errors='ignore')[:200]}")
    frame = cv2.imdecode(np.frombuffer(proc.stdout, np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise CaptureError("screencap returned undecodable PNG")
    return frame


def benchmark(frames: int = 20, serial: str | None = None) -> dict:
    times = []
    shape = None
    for _ in range(frames):
        t0 = time.perf_counter()
        frame = screencap(serial)
        times.append(time.perf_counter() - t0)
        shape = frame.shape
    times.sort()
    return {
        "frames": frames,
        "shape": shape,
        "median_ms": round(times[len(times) // 2] * 1000, 1),
        "min_ms": round(times[0] * 1000, 1),
        "max_ms": round(times[-1] * 1000, 1),
        "fps": round(1.0 / (sum(times) / len(times)), 2),
    }
