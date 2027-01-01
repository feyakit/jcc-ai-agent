"""Action executor over ADB.

Dry-run by default: actions are logged, nothing is sent to the phone.
Live execution is only for custom / vs-AI research games.
"""

from __future__ import annotations

import random
import subprocess
import time

from .capture import adb_path


class Executor:
    def __init__(self, serial: str | None = None, dry_run: bool = True):
        self.serial = serial
        self.dry_run = dry_run
        self.log: list[str] = []

    def _adb(self, *args: str) -> None:
        cmd = [adb_path()]
        if self.serial:
            cmd += ["-s", self.serial]
        cmd += list(args)
        subprocess.run(cmd, capture_output=True, timeout=10)

    def tap(self, x: int, y: int) -> None:
        # Human-like jitter and pacing.
        x += random.randint(-6, 6)
        y += random.randint(-6, 6)
        self.log.append(f"tap {x} {y}")
        if self.dry_run:
            return
        self._adb("shell", "input", "tap", str(x), str(y))
        time.sleep(random.uniform(0.15, 0.45))

    def swipe(self, x0: int, y0: int, x1: int, y1: int, ms: int = 250) -> None:
        self.log.append(f"swipe {x0} {y0} -> {x1} {y1} {ms}ms")
        if self.dry_run:
            return
        self._adb("shell", "input", "swipe", str(x0), str(y0), str(x1), str(y1), str(ms))
        time.sleep(random.uniform(0.2, 0.5))
