"""Action executor over ADB.

Dry-run by default: actions are logged, nothing is sent to the phone.
Live execution is only for custom / vs-AI research games.
"""

from __future__ import annotations

import random
import subprocess
import time

from .capture import adb_path


class ExecutionError(RuntimeError):
    pass


class Executor:
    def __init__(self, serial: str | None = None, dry_run: bool = True,
                 bounds: tuple[int, int] | None = None):
        self.serial = serial
        self.dry_run = dry_run
        self.bounds = bounds  # optional (width, height) clamp
        self.log: list[str] = []

    def _clamp(self, x: int, y: int) -> tuple[int, int]:
        x = max(0, x)
        y = max(0, y)
        if self.bounds is not None:
            w, h = self.bounds
            x = min(max(0, w - 1), x)
            y = min(max(0, h - 1), y)
        return x, y

    def _adb(self, *args: str) -> None:
        cmd = [adb_path()]
        if self.serial:
            cmd += ["-s", self.serial]
        cmd += list(args)
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=10)
        except subprocess.TimeoutExpired as e:
            raise ExecutionError(f"adb command timed out: {' '.join(args)}") from e
        if proc.returncode != 0:
            err = proc.stderr.decode(errors="ignore")[:200]
            raise ExecutionError(f"adb command failed ({proc.returncode}): {err}")

    def tap(self, x: int, y: int) -> None:
        # Human-like jitter and pacing, clamped inside screen bounds.
        x, y = self._clamp(x + random.randint(-6, 6), y + random.randint(-6, 6))
        self.log.append(f"tap {x} {y}")
        if self.dry_run:
            return
        self._adb("shell", "input", "tap", str(x), str(y))
        time.sleep(random.uniform(0.15, 0.45))

    def swipe(self, x0: int, y0: int, x1: int, y1: int, ms: int = 250) -> None:
        x0, y0 = self._clamp(x0 + random.randint(-4, 4), y0 + random.randint(-4, 4))
        x1, y1 = self._clamp(x1 + random.randint(-4, 4), y1 + random.randint(-4, 4))
        dur = max(80, ms + random.randint(-25, 25))
        self.log.append(f"swipe {x0} {y0} -> {x1} {y1} {dur}ms")
        if self.dry_run:
            return
        self._adb("shell", "input", "swipe", str(x0), str(y0), str(x1), str(y1), str(dur))
        time.sleep(random.uniform(0.2, 0.5))

