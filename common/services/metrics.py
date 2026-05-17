from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from math import hypot
from typing import Any

from common.services.calibration import CalibrationProjector


WINDOW_SECONDS = 60.0
EPSILON = 1e-9
TrackKey = tuple[str, int]


@dataclass(frozen=True)
class TrackedDetection:
    track_id: int
    class_name: str
    confidence: float
    bbox_xyxy: list[float]


@dataclass
class LineCountSnapshot:
    line_id: str
    vehicles_per_minute: int = 0


@dataclass
class MetricsSnapshot:
    average_speed: float = 0.0
    vehicles_per_minute: int = 0
    avg_vehicle_count: float = 0.0
    model_fps: float = 0.0
    model_latency_ms: float = 0.0
    inference_round_trip_ms: float = 0.0
    frame_processing_ms: float = 0.0
    capture_wait_ms: float = 0.0
    line_counts: list[LineCountSnapshot] | None = None
    active_modality: str | None = None


def bottom_center(bbox_xyxy: list[float]) -> tuple[float, float]:
    x1, _, x2, y2 = bbox_xyxy
    return (float(x1 + x2) / 2.0, float(y2))


def line_side(point: tuple[float, float], p1: tuple[float, float], p2: tuple[float, float]) -> float:
    return (p2[0] - p1[0]) * (point[1] - p1[1]) - (p2[1] - p1[1]) * (point[0] - p1[0])


def crossed_segment(
    previous_point: tuple[float, float],
    current_point: tuple[float, float],
    line_p1: tuple[float, float],
    line_p2: tuple[float, float],
) -> bool:
    if previous_point == current_point:
        return False

    previous_side = line_side(previous_point, line_p1, line_p2)
    current_side = line_side(current_point, line_p1, line_p2)
    if abs(previous_side) <= EPSILON or abs(current_side) <= EPSILON:
        return False
    if (previous_side > 0) == (current_side > 0):
        return False

    line_p1_side = line_side(line_p1, previous_point, current_point)
    line_p2_side = line_side(line_p2, previous_point, current_point)
    return line_p1_side * line_p2_side <= EPSILON


class RollingMetrics:
    def __init__(
        self,
        calibration: CalibrationProjector,
        counting_lines: list[dict],
        max_reasonable_speed_kph: float,
        min_speed_displacement_meters: float,
        min_speed_sample_interval_seconds: float = 0.5,
    ) -> None:
        self.calibration = calibration
        self.counting_lines = self._normalize_counting_lines(counting_lines)
        self.max_reasonable_speed_kph = max_reasonable_speed_kph
        self.min_speed_displacement_meters = min_speed_displacement_meters
        self.min_speed_sample_interval_seconds = min_speed_sample_interval_seconds
        self.frame_counts: deque[tuple[float, int]] = deque()
        self.speed_samples: deque[tuple[float, float]] = deque()
        self.crossing_events: deque[tuple[float, str, TrackKey]] = deque()
        self.track_state: dict[TrackKey, dict[str, Any]] = {}
        self.track_speeds: dict[TrackKey, float] = {}
        self.latest = MetricsSnapshot()

    def _normalize_counting_lines(self, counting_lines: list[dict]) -> list[dict[str, Any]]:
        return [
            {
                "id": str(line["id"]),
                "p1": (float(line["p1"]["x"]), float(line["p1"]["y"])),
                "p2": (float(line["p2"]["x"]), float(line["p2"]["y"])),
            }
            for line in counting_lines
        ]

    def update(self, timestamp: float, active_modality: str, detections: list[TrackedDetection]) -> MetricsSnapshot:
        self.frame_counts.append((timestamp, len(detections)))

        for detection in detections:
            track_key = (active_modality, detection.track_id)
            contact_point = bottom_center(detection.bbox_xyxy)
            reference_point = self.calibration.reference_point(contact_point, active_modality)
            road_point = self.calibration.road_point(contact_point, active_modality)
            previous = self.track_state.get(track_key)
            speed_timestamp = timestamp
            speed_road_point = road_point

            if previous is not None:
                speed_timestamp = previous["speed_timestamp"]
                speed_road_point = previous["speed_road_point"]
                speed_dt = timestamp - speed_timestamp
                if speed_dt >= self.min_speed_sample_interval_seconds:
                    distance_m = hypot(
                        road_point[0] - speed_road_point[0],
                        road_point[1] - speed_road_point[1],
                    )
                    if distance_m >= self.min_speed_displacement_meters:
                        speed_kph = distance_m / speed_dt * 3.6
                        if 0 < speed_kph <= self.max_reasonable_speed_kph:
                            self.speed_samples.append((timestamp, speed_kph))
                            self.track_speeds[track_key] = round(speed_kph, 2)
                    speed_timestamp = timestamp
                    speed_road_point = road_point
                for line in self.counting_lines:
                    if crossed_segment(previous["reference_point"], reference_point, line["p1"], line["p2"]):
                        self.crossing_events.append((timestamp, line["id"], track_key))

            self.track_state[track_key] = {
                "timestamp": timestamp,
                "reference_point": reference_point,
                "road_point": road_point,
                "speed_timestamp": speed_timestamp,
                "speed_road_point": speed_road_point,
            }

        self._prune(timestamp)
        self.latest = MetricsSnapshot(
            average_speed=self._average_speed(),
            vehicles_per_minute=self._vehicles_per_minute(),
            avg_vehicle_count=self._avg_vehicle_count(),
            line_counts=self._line_counts(),
            active_modality=active_modality,
        )
        return self.latest

    def _prune(self, now: float) -> None:
        cutoff = now - WINDOW_SECONDS
        for queue in (self.frame_counts, self.speed_samples, self.crossing_events):
            while queue and queue[0][0] < cutoff:
                queue.popleft()
        stale_track_ids = [
            track_key
            for track_key, state in self.track_state.items()
            if state["timestamp"] < cutoff
        ]
        for track_key in stale_track_ids:
            self.track_state.pop(track_key, None)
            self.track_speeds.pop(track_key, None)

    def detection_speeds(self, active_modality: str, detections: list[TrackedDetection]) -> dict[int, float]:
        return {
            detection.track_id: self.track_speeds[track_key]
            for detection in detections
            if (track_key := (active_modality, detection.track_id)) in self.track_speeds
        }

    def _average_speed(self) -> float:
        if not self.speed_samples:
            return 0.0
        return round(sum(speed for _, speed in self.speed_samples) / len(self.speed_samples), 2)

    def _vehicles_per_minute(self) -> int:
        return sum(line.vehicles_per_minute for line in self._line_counts())

    def _line_counts(self) -> list[LineCountSnapshot]:
        counts = {
            line["id"]: len({
                track_key
                for _, event_line_id, track_key in self.crossing_events
                if event_line_id == line["id"]
            })
            for line in self.counting_lines
        }
        return [
            LineCountSnapshot(line_id=line["id"], vehicles_per_minute=counts[line["id"]])
            for line in self.counting_lines
        ]

    def _avg_vehicle_count(self) -> float:
        if not self.frame_counts:
            return 0.0
        return round(sum(count for _, count in self.frame_counts) / len(self.frame_counts), 2)
