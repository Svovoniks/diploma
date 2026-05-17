from __future__ import annotations

from collections import deque

import cv2
import numpy as np


class DayNightClassifier:
    def __init__(self, luma_threshold: float) -> None:
        self.luma_threshold = luma_threshold

    def classify(self, frame_bgr: np.ndarray) -> str:
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        glare_filtered = gray[gray < 240]
        if glare_filtered.size == 0:
            glare_filtered = gray
        luma = float(np.median(glare_filtered))
        return "night" if luma < self.luma_threshold else "day"

    def active_modality(self, frame_bgr: np.ndarray) -> str:
        return "thermal" if self.classify(frame_bgr) == "night" else "rgb"


class ModalitySequenceSwitcher:
    def __init__(
        self,
        classifier: DayNightClassifier,
        frame_count: int,
        duration_minutes: float,
    ) -> None:
        if frame_count <= 0:
            raise ValueError("frame_count must be greater than 0.")
        if duration_minutes <= 0:
            raise ValueError("duration_minutes must be greater than 0.")
        self.classifier = classifier
        self.frame_count = frame_count
        self.sample_interval_seconds = duration_minutes * 60.0 / frame_count
        self.samples: deque[str] = deque(maxlen=frame_count)
        self.last_sample_time: float | None = None

    def update(self, now: float, frame_bgr: np.ndarray, current_modality: str) -> str:
        if not self.should_sample(now):
            return current_modality

        self.last_sample_time = now
        sampled_modality = self.classifier.active_modality(frame_bgr)
        self.samples.append(sampled_modality)
        if len(self.samples) == self.frame_count and all(sample == sampled_modality for sample in self.samples):
            return sampled_modality
        return current_modality

    def should_sample(self, now: float) -> bool:
        return self.last_sample_time is None or now - self.last_sample_time >= self.sample_interval_seconds
