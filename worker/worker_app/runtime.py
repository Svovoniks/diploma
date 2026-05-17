from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass

import cv2

from common.models.stream import Stream


class ProcessingFpsCounter:
    def __init__(self, window_seconds: float = 5.0) -> None:
        self.window_seconds = window_seconds
        self.timestamps: deque[float] = deque()

    def tick(self, timestamp: float | None = None) -> float:
        now = timestamp if timestamp is not None else time.time()
        self.timestamps.append(now)
        self._prune(now)
        if len(self.timestamps) < 2:
            return 0.0
        elapsed = self.timestamps[-1] - self.timestamps[0]
        if elapsed <= 0:
            return 0.0
        return round((len(self.timestamps) - 1) / elapsed, 2)

    def _prune(self, now: float) -> None:
        cutoff = now - self.window_seconds
        while self.timestamps and self.timestamps[0] < cutoff:
            self.timestamps.popleft()


class LatestFrameCapture:
    def __init__(self, url: str | None, name: str, stop_event: threading.Event) -> None:
        self.url = url
        self.name = name
        self.stop_event = stop_event
        self.lock = threading.Lock()
        self.frame = None
        self.timestamp = 0.0
        self.sequence = 0
        self.error_message: str | None = None
        self.capture: cv2.VideoCapture | None = None
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        if not self.url:
            return
        self.thread = threading.Thread(target=self._run, name=f"capture-{self.name}", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        if self.thread is not None:
            self.thread.join(timeout=3)
        if self.capture is not None:
            self.capture.release()

    def latest(self, last_sequence: int = 0, timeout_seconds: float = 3.0):
        deadline = time.time() + timeout_seconds
        while not self.stop_event.is_set() and time.time() < deadline:
            with self.lock:
                if self.sequence > last_sequence and self.frame is not None:
                    return True, self.frame.copy(), self.timestamp, self.sequence
                error_message = self.error_message
            if error_message and self.sequence == 0:
                break
            time.sleep(0.02)
        return False, None, 0.0, last_sequence

    def _run(self) -> None:
        assert self.url is not None
        while not self.stop_event.is_set():
            capture = cv2.VideoCapture(self.url, cv2.CAP_FFMPEG)
            capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            self.capture = capture
            if not capture.isOpened():
                with self.lock:
                    self.error_message = f"Could not open {self.name} stream."
                capture.release()
                time.sleep(1.0)
                continue

            with self.lock:
                self.error_message = None

            while not self.stop_event.is_set():
                ok, frame = capture.read()
                if not ok or frame is None:
                    with self.lock:
                        self.error_message = f"Could not read from {self.name} stream."
                    break
                with self.lock:
                    self.frame = frame
                    self.timestamp = time.time()
                    self.sequence += 1
                    self.error_message = None
            capture.release()
            time.sleep(0.3)


@dataclass(frozen=True)
class StreamWorkerConfig:
    id: int
    name: str
    mode: str
    rgb_url: str | None
    thermal_url: str | None
    calibration_json: dict
    rgb_mask_png: bytes | None
    thermal_mask_png: bytes | None

    @classmethod
    def from_model(cls, stream: Stream) -> "StreamWorkerConfig":
        return cls(
            id=stream.id,
            name=stream.name,
            mode=stream.mode,
            rgb_url=stream.rgb_url,
            thermal_url=stream.thermal_url,
            calibration_json=stream.calibration_json,
            rgb_mask_png=stream.rgb_mask_png,
            thermal_mask_png=stream.thermal_mask_png,
        )
