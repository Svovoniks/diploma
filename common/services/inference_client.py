from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import cv2
import httpx
import numpy as np

from common.core.config import settings


@dataclass(frozen=True)
class InferenceDetection:
    bbox_xyxy: list[float]
    class_id: int
    class_name: str
    confidence: float


class InferenceClient:
    def __init__(self, base_url: str | None = None, timeout_seconds: float = 10.0) -> None:
        self.base_url = (base_url or settings.inference_gateway_url).rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.last_encode_ms = 0.0
        self.last_model_latency_ms = 0.0
        self.last_round_trip_ms = 0.0

    def detect(self, frame_bgr: np.ndarray, modality: str) -> list[InferenceDetection]:
        encode_started = time.perf_counter()
        ok, buffer = cv2.imencode(".jpg", frame_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
        if not ok:
            raise RuntimeError("Could not encode frame for inference.")
        self.last_encode_ms = round((time.perf_counter() - encode_started) * 1000, 2)

        url = f"{self.base_url}/infer/{modality}"
        request_started = time.perf_counter()
        response = httpx.post(
            url,
            content=buffer.tobytes(),
            headers={"Content-Type": "image/jpeg"},
            timeout=self.timeout_seconds,
        )
        self.last_round_trip_ms = round((time.perf_counter() - request_started) * 1000, 2)
        response.raise_for_status()
        payload: dict[str, Any] = response.json()
        self.last_model_latency_ms = float(payload.get("inference_ms", 0.0))
        return [
            InferenceDetection(
                bbox_xyxy=[float(value) for value in detection["bbox_xyxy"]],
                class_id=int(detection["class_id"]),
                class_name=str(detection["class_name"]),
                confidence=float(detection["confidence"]),
            )
            for detection in payload.get("detections", [])
        ]
