from __future__ import annotations

import numpy as np

from common.services.inference_client import InferenceDetection
from common.services.metrics import TrackedDetection


class ByteTrackTracker:
    def __init__(self) -> None:
        try:
            import supervision as sv
        except ImportError as exc:  # pragma: no cover - depends on optional runtime dependency
            raise RuntimeError("supervision is required for worker-side ByteTrack tracking.") from exc

        self._sv = sv
        self._tracker = sv.ByteTrack()
        self._next_fallback_id = 1

    def update(self, detections: list[InferenceDetection]) -> list[TrackedDetection]:
        if not detections:
            empty = self._sv.Detections.empty()
            self._tracker.update_with_detections(empty)
            return []

        sv_detections = self._sv.Detections(
            xyxy=np.asarray([detection.bbox_xyxy for detection in detections], dtype=float),
            confidence=np.asarray([detection.confidence for detection in detections], dtype=float),
            class_id=np.asarray([detection.class_id for detection in detections], dtype=int),
        )
        tracked = self._tracker.update_with_detections(sv_detections)
        tracker_ids = tracked.tracker_id
        results: list[TrackedDetection] = []
        for index, xyxy in enumerate(tracked.xyxy):
            tracker_id = None if tracker_ids is None else tracker_ids[index]
            if tracker_id is None:
                tracker_id = self._fallback_id()
            class_id = int(tracked.class_id[index]) if tracked.class_id is not None else -1
            confidence = float(tracked.confidence[index]) if tracked.confidence is not None else 0.0
            results.append(
                TrackedDetection(
                    track_id=int(tracker_id),
                    class_name=_class_name(class_id),
                    confidence=confidence,
                    bbox_xyxy=[float(value) for value in xyxy],
                )
            )
        return results

    def _fallback_id(self) -> int:
        track_id = self._next_fallback_id
        self._next_fallback_id += 1
        return track_id


def _class_name(class_id: int) -> str:
    if class_id == 0:
        return "car"
    if class_id == 1:
        return "bus"
    if class_id == 2:
        return "truck"
    return str(class_id)
