"""Frame capture from an Android phone over ADB or scrcpy low-latency stream.

Supported capture backends (all behind the unified `FrameSource` interface):
- `screencap`:    `adb exec-out screencap -p` (universal PNG, ~100-300ms/frame)
- `raw`:          `adb exec-out screencap` (raw RGBA, skips on-device PNG compression)
- `scrcpy`:       `scrcpy --no-playback --record=-` -> `ffmpeg` low-latency BGR24 stream (~30-70ms)
- `screenrecord`: `adb exec-out screenrecord --output-format=h264 -` -> `ffmpeg` BGR24 stream
- `auto`:         picks `scrcpy` > `screenrecord` > `raw` based on installed tools
"""

from __future__ import annotations

import shutil
import struct
import subprocess
import threading
import time
from typing import BinaryIO

import cv2
import numpy as np


class CaptureError(RuntimeError):
    pass


def adb_path() -> str:
    path = shutil.which("adb")
    if not path:
        raise CaptureError("adb not found in PATH; install Android platform-tools")
    return path


def available_backends() -> dict[str, bool]:
    """Report which capture backends have their external CLI tools installed."""
    has_adb = shutil.which("adb") is not None
    has_ffmpeg = shutil.which("ffmpeg") is not None
    has_scrcpy = shutil.which("scrcpy") is not None
    return {
        "screencap": has_adb,
        "raw": has_adb,
        "screenrecord": has_adb and has_ffmpeg,
        "scrcpy": has_adb and has_scrcpy and has_ffmpeg,
    }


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


def scaled_dimensions(width: int, height: int, max_size: int = 0) -> tuple[int, int]:
    """Scale (width, height) so max side <= max_size, rounded to even integers for video codecs."""
    if width <= 0 or height <= 0:
        raise ValueError(f"invalid dimensions: {width}x{height}")
    if max_size <= 0 or max(width, height) <= max_size:
        w, h = width, height
    else:
        ratio = max_size / max(width, height)
        w = int(round(width * ratio))
        h = int(round(height * ratio))
    w = max(2, w - (w % 2))
    h = max(2, h - (h % 2))
    return w, h


def _read_exact(stream: BinaryIO, nbytes: int) -> bytes | None:
    """Read exactly nbytes from a binary stream, returning None on EOF."""
    chunks: list[bytes] = []
    remaining = nbytes
    while remaining > 0:
        chunk = stream.read(remaining)
        if not chunk:
            return None
        chunks.append(chunk)
        remaining -= len(chunk)
    return chunks[0] if len(chunks) == 1 else b"".join(chunks)


class FrameSource:
    """Unified frame capture interface supporting context management."""

    backend: str = "base"

    def grab(self, timeout: float = 5.0, new_only: bool = False) -> np.ndarray:
        raise NotImplementedError

    def stats(self) -> dict:
        return {"backend": self.backend}

    def close(self) -> None:
        pass

    def __enter__(self) -> FrameSource:
        return self

    def __exit__(self, *_exc) -> None:
        self.close()


class ScreencapSource(FrameSource):
    """One-shot ADB screencap backend behind the FrameSource interface."""

    def __init__(self, serial: str | None = None, raw: bool = False):
        self.serial = serial
        self.raw = raw
        self.backend = "raw" if raw else "screencap"
        self._frames = 0

    def grab(self, timeout: float = 5.0, new_only: bool = False) -> np.ndarray:
        frame = screencap(self.serial, raw=self.raw)
        self._frames += 1
        return frame

    def stats(self) -> dict:
        return {"backend": self.backend, "frames_received": self._frames}


class RawBGRStreamReader:
    """Background daemon reader draining raw BGR24 frames with zero stale queue lag.

    Continuously reads frames from `stream` and keeps only the latest decoded frame,
    so callers never consume stale queued frames during bursty capture.
    """

    def __init__(self, stream: BinaryIO, width: int, height: int):
        self.stream = stream
        self.width = width
        self.height = height
        self._frame_bytes = width * height * 3
        self._cond = threading.Condition()
        self._latest: np.ndarray | None = None
        self._latest_ts: float = 0.0
        self._seq: int = 0
        self._last_grabbed_seq: int = 0
        self._started_at: float = time.perf_counter()
        self._stopped = False
        self._eof = False
        self._error: Exception | None = None
        self._thread = threading.Thread(target=self._run, name="jcc-bgr-reader", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            while not self._stopped:
                raw = _read_exact(self.stream, self._frame_bytes)
                if raw is None:
                    break
                frame = np.frombuffer(raw, dtype=np.uint8).reshape((self.height, self.width, 3)).copy()
                now = time.perf_counter()
                with self._cond:
                    self._latest = frame
                    self._latest_ts = now
                    self._seq += 1
                    self._cond.notify_all()
        except Exception as e:
            with self._cond:
                self._error = e
                self._cond.notify_all()
        finally:
            with self._cond:
                self._eof = True
                self._cond.notify_all()

    @property
    def alive(self) -> bool:
        return not self._eof and not self._stopped

    def grab(self, timeout: float = 5.0, new_only: bool = False) -> np.ndarray:
        deadline = time.perf_counter() + timeout
        with self._cond:
            target_seq = self._last_grabbed_seq + 1 if new_only else 1
            while self._seq < target_seq:
                if self._error is not None:
                    raise CaptureError(f"video stream error: {self._error}") from self._error
                if self._eof or self._stopped:
                    if self._latest is not None and not new_only:
                        break
                    raise CaptureError("video stream ended before producing a frame")
                remaining = deadline - time.perf_counter()
                if remaining <= 0:
                    raise CaptureError(f"timed out waiting for video frame after {timeout:.1f}s")
                self._cond.wait(timeout=remaining)
            assert self._latest is not None
            self._last_grabbed_seq = self._seq
            return self._latest.copy()

    def stats(self) -> dict:
        with self._cond:
            elapsed = max(1e-6, time.perf_counter() - self._started_at)
            age_ms = (time.perf_counter() - self._latest_ts) * 1000 if self._seq > 0 else None
            return {
                "width": self.width,
                "height": self.height,
                "frames_received": self._seq,
                "stream_fps": round(self._seq / elapsed, 2),
                "last_frame_age_ms": round(age_ms, 1) if age_ms is not None else None,
                "alive": self.alive,
            }

    def close(self) -> None:
        with self._cond:
            self._stopped = True
            self._cond.notify_all()
        try:
            self.stream.close()
        except Exception:
            pass
        if self._thread.is_alive():
            self._thread.join(timeout=1.0)


def build_stream_commands(
    mode: str,
    width: int,
    height: int,
    serial: str | None = None,
    max_size: int = 1280,
    max_fps: int = 30,
    bit_rate: str = "4M",
) -> tuple[list[str], list[str]]:
    """Build (producer_cmd, ffmpeg_cmd) for scrcpy or adb screenrecord streaming."""
    if mode == "scrcpy":
        scrcpy_bin = shutil.which("scrcpy")
        if not scrcpy_bin:
            raise CaptureError("scrcpy not found in PATH; install scrcpy or use --backend raw")
        producer = [
            scrcpy_bin,
            "--no-audio",
            "--no-playback",
            f"--max-fps={max_fps}",
            f"--video-bit-rate={bit_rate}",
            "--record-format=mkv",
            "--record=-",
        ]
        if max_size > 0:
            producer.append(f"--max-size={max_size}")
        if serial:
            producer += ["--serial", serial]
        in_fmt_args: list[str] = []
    elif mode == "screenrecord":
        producer = [adb_path()]
        if serial:
            producer += ["-s", serial]
        producer += [
            "exec-out", "screenrecord",
            "--output-format=h264",
            f"--bit-rate={bit_rate}",
            "-",
        ]
        in_fmt_args = ["-f", "h264"]
    else:
        raise ValueError(f"unsupported stream mode: {mode!r}")

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise CaptureError("ffmpeg not found in PATH; install ffmpeg for video stream decoding")

    decoder = [
        ffmpeg_bin,
        "-hide_banner",
        "-loglevel", "error",
        "-fflags", "nobuffer",
        "-flags", "low_delay",
        *in_fmt_args,
        "-i", "pipe:0",
        "-vf", f"scale={width}:{height}",
        "-f", "rawvideo",
        "-pix_fmt", "bgr24",
        "-an", "-sn",
        "pipe:1",
    ]
    return producer, decoder


class ScrcpyStream(FrameSource):
    """Low-latency continuous video capture via scrcpy or adb screenrecord + ffmpeg."""

    def __init__(
        self,
        serial: str | None = None,
        mode: str = "scrcpy",
        max_size: int = 1280,
        max_fps: int = 30,
        bit_rate: str = "4M",
        width: int | None = None,
        height: int | None = None,
    ):
        self.serial = serial
        self.backend = mode
        self.max_size = max_size
        self.max_fps = max_fps
        self.bit_rate = bit_rate
        self._restarts = 0
        self._producer: subprocess.Popen | None = None
        self._decoder: subprocess.Popen | None = None
        self._reader: RawBGRStreamReader | None = None

        if width is None or height is None:
            probe = screencap(serial, raw=True)
            ph, pw = probe.shape[:2]
            width, height = scaled_dimensions(pw, ph, max_size=max_size)
        else:
            width, height = scaled_dimensions(width, height, max_size=0)
        self.width = width
        self.height = height
        self._start_pipeline()

    def _start_pipeline(self) -> None:
        self._stop_pipeline()
        producer_cmd, decoder_cmd = build_stream_commands(
            mode=self.backend,
            width=self.width,
            height=self.height,
            serial=self.serial,
            max_size=self.max_size,
            max_fps=self.max_fps,
            bit_rate=self.bit_rate,
        )
        self._producer = subprocess.Popen(
            producer_cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
        )
        self._decoder = subprocess.Popen(
            decoder_cmd,
            stdin=self._producer.stdout,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        if self._producer.stdout is not None:
            self._producer.stdout.close()
        assert self._decoder.stdout is not None
        self._reader = RawBGRStreamReader(self._decoder.stdout, self.width, self.height)

    def _stop_pipeline(self) -> None:
        if self._reader is not None:
            self._reader.close()
            self._reader = None
        for proc in (self._decoder, self._producer):
            if proc is not None:
                try:
                    proc.terminate()
                    proc.wait(timeout=2)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        self._decoder = None
        self._producer = None

    def grab(self, timeout: float = 5.0, new_only: bool = False) -> np.ndarray:
        if self._reader is None or not self._reader.alive:
            # Auto-restart stream (e.g. after Android's 180s screenrecord limit).
            self._restarts += 1
            self._start_pipeline()
        assert self._reader is not None
        try:
            return self._reader.grab(timeout=timeout, new_only=new_only)
        except CaptureError:
            # One transparent restart attempt before surfacing CaptureError.
            self._restarts += 1
            self._start_pipeline()
            assert self._reader is not None
            return self._reader.grab(timeout=timeout, new_only=new_only)

    def stats(self) -> dict:
        base = {"backend": self.backend, "restarts": self._restarts}
        if self._reader is not None:
            base.update(self._reader.stats())
        return base

    def close(self) -> None:
        self._stop_pipeline()


def open_capture(
    backend: str = "auto",
    serial: str | None = None,
    raw: bool = False,
    max_size: int = 1280,
    max_fps: int = 30,
    bit_rate: str = "4M",
) -> FrameSource:
    """Open the requested (or best available) capture backend."""
    if raw and backend == "screencap":
        backend = "raw"
    if backend == "auto":
        avail = available_backends()
        if avail["scrcpy"]:
            backend = "scrcpy"
        elif avail["screenrecord"]:
            backend = "screenrecord"
        else:
            backend = "raw"
    if backend == "screencap":
        return ScreencapSource(serial=serial, raw=False)
    if backend == "raw":
        return ScreencapSource(serial=serial, raw=True)
    if backend in ("scrcpy", "screenrecord"):
        return ScrcpyStream(
            serial=serial,
            mode=backend,
            max_size=max_size,
            max_fps=max_fps,
            bit_rate=bit_rate,
        )
    raise ValueError(f"unknown capture backend: {backend!r}")


def benchmark(
    frames: int = 20,
    serial: str | None = None,
    raw: bool = False,
    backend: str = "screencap",
    max_size: int = 1280,
    max_fps: int = 30,
) -> dict:
    if frames <= 0:
        raise ValueError("frames must be >= 1")
    times = []
    shape = None
    is_stream = backend in ("scrcpy", "screenrecord")
    with open_capture(
        backend=backend,
        serial=serial,
        raw=raw,
        max_size=max_size,
        max_fps=max_fps,
    ) as src:
        resolved_backend = src.backend
        if resolved_backend in ("scrcpy", "screenrecord"):
            is_stream = True
            # Warm up decoder with first keyframe before timing.
            src.grab(timeout=8.0, new_only=False)
        for _ in range(frames):
            t0 = time.perf_counter()
            frame = src.grab(timeout=5.0, new_only=is_stream)
            times.append(time.perf_counter() - t0)
            shape = frame.shape
    times.sort()
    avg = sum(times) / len(times)
    return {
        "frames": frames,
        "backend": resolved_backend,
        "raw": raw or resolved_backend == "raw",
        "shape": shape,
        "median_ms": round(times[len(times) // 2] * 1000, 1),
        "min_ms": round(times[0] * 1000, 1),
        "max_ms": round(times[-1] * 1000, 1),
        "fps": round(1.0 / avg, 2) if avg > 0 else 0.0,
    }


