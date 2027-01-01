"""Frame capture from an Android phone over ADB.

Phase 1 uses `adb exec-out screencap -p` (universal PNG, ~100-300ms/frame) or
raw `adb exec-out screencap` (`raw=True`, skips on-device PNG compression).
If that is still too slow for the decision loop, switch to scrcpy video stream
capture (30-70ms latency) behind the same interface.
"""

from __future__ import annotations

import shutil
import struct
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
    try:
        proc = subprocess.run(
            [adb_path(), "devices"], capture_output=True, text=True, timeout=10
        )
    except subprocess.TimeoutExpired as e:
        raise CaptureError("adb devices timed out") from e
    if proc.returncode != 0:
        raise CaptureError(f"adb devices failed: {proc.stderr[:200]}")
    devices = []
    for line in proc.stdout.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            devices.append(parts[0])
    return devices


def decode_raw_screencap(buf: bytes) -> np.ndarray | None:
    """Decode Android raw screencap payload (12- or 16-byte RGBA header) to BGR."""
    if len(buf) < 16:
        return None
    w, h, fmt = struct.unpack_from("<III", buf, 0)
    if w <= 0 or h <= 0 or fmt != 1:  # PIXEL_FORMAT_RGBA_8888 == 1
        return None
    expected = w * h * 4
    for header_size in (16, 12):
        if len(buf) - header_size == expected:
            rgba = np.frombuffer(buf, dtype=np.uint8, offset=header_size).reshape((h, w, 4))
            return cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGR)
    return None


def screencap(serial: str | None = None, raw: bool = False) -> np.ndarray:
    """Return one frame as a BGR numpy array."""
    base_cmd = [adb_path()]
    if serial:
        base_cmd += ["-s", serial]

    if raw:
        try:
            proc = subprocess.run(
                base_cmd + ["exec-out", "screencap"], capture_output=True, timeout=15
            )
            if proc.returncode == 0 and proc.stdout:
                frame = decode_raw_screencap(proc.stdout)
                if frame is not None:
                    return frame
        except subprocess.TimeoutExpired:
            pass  # fall back to standard PNG screencap

    try:
        proc = subprocess.run(
            base_cmd + ["exec-out", "screencap", "-p"], capture_output=True, timeout=15
        )
    except subprocess.TimeoutExpired as e:
        raise CaptureError("screencap timed out") from e
    if proc.returncode != 0 or not proc.stdout:
        raise CaptureError(f"screencap failed: {proc.stderr.decode(errors='ignore')[:200]}")
    frame = cv2.imdecode(np.frombuffer(proc.stdout, np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise CaptureError("screencap returned undecodable PNG")
    return frame


def benchmark(frames: int = 20, serial: str | None = None, raw: bool = False) -> dict:
    if frames <= 0:
        raise ValueError("frames must be >= 1")
    times = []
    shape = None
    for _ in range(frames):
        t0 = time.perf_counter()
        frame = screencap(serial, raw=raw)
        times.append(time.perf_counter() - t0)
        shape = frame.shape
    times.sort()
    avg = sum(times) / len(times)
    return {
        "frames": frames,
        "raw": raw,
        "shape": shape,
        "median_ms": round(times[len(times) // 2] * 1000, 1),
        "min_ms": round(times[0] * 1000, 1),
        "max_ms": round(times[-1] * 1000, 1),
        "fps": round(1.0 / avg, 2) if avg > 0 else 0.0,
    }

