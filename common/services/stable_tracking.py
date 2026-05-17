from __future__ import annotations

from dataclasses import dataclass
from math import hypot

import cv2
import numpy as np

from common.services.calibration import CalibrationProjector
from common.services.masks import resize_mask_to_frame
from common.services.metrics import TrackedDetection, bottom_center

TrackKey = tuple[str, int]


@dataclass
class StableTrackState:
    stable_id: int
    raw_track_key: TrackKey
    class_name: str
    timestamp: float
    road_point: tuple[float, float]
    image_point: tuple[float, float]
    bbox_xyxy: list[float]
    previous_image_point: tuple[float, float] | None = None
    previous_mask_distance_pixels: float | None = None
    mask_distance_pixels: float | None = None


class StableVehicleTracker:
    def __init__(
        self,
        calibration: CalibrationProjector,
        max_reasonable_speed_kph: float,
        lost_seconds: float = 4.0,
        distance_margin_meters: float = 2.5,
        min_iou: float = 0.1,
        exit_edge_distance_pixels: float = 24.0,
        exit_min_edge_progress_pixels: float = 2.0,
        exit_min_displacement_pixels: float = 2.0,
    ) -> None:
        self.calibration = calibration
        self.max_reasonable_speed_mps = max_reasonable_speed_kph / 3.6
        self.lost_seconds = lost_seconds
        self.distance_margin_meters = distance_margin_meters
        self.min_iou = min_iou
        self.exit_edge_distance_pixels = exit_edge_distance_pixels
        self.exit_min_edge_progress_pixels = exit_min_edge_progress_pixels
        self.exit_min_displacement_pixels = exit_min_displacement_pixels
        self._next_stable_id = 1
        self._raw_to_stable: dict[TrackKey, int] = {}
        self._stable_tracks: dict[int, StableTrackState] = {}

    def update(
        self,
        timestamp: float,
        active_modality: str,
        detections: list[TrackedDetection],
        relevance_mask: np.ndarray | None = None,
        frame_bgr: np.ndarray | None = None,
    ) -> list[TrackedDetection]:
        remapped: list[TrackedDetection] = []
        used_stable_ids: set[int] = set()
        mask_distances = self._mask_distances(relevance_mask, frame_bgr)

        for detection in detections:
            raw_key = (active_modality, detection.track_id)
            image_point = bottom_center(detection.bbox_xyxy)
            road_point = self.calibration.road_point(image_point, active_modality)
            previous_state = None
            stable_id = self._raw_to_stable.get(raw_key)
            if stable_id is not None and (
                stable_id in used_stable_ids
                or not self._can_continue_track(timestamp, stable_id, detection, road_point)
            ):
                self._raw_to_stable.pop(raw_key, None)
                stable_id = None

            if stable_id is None:
                stable_id = self._match_lost_track(
                    timestamp=timestamp,
                    active_modality=active_modality,
                    detection=detection,
                    road_point=road_point,
                    used_stable_ids=used_stable_ids,
                )
                if stable_id is None:
                    stable_id = self._next_stable_id
                    self._next_stable_id += 1
                self._raw_to_stable[raw_key] = stable_id
            previous_state = self._stable_tracks.get(stable_id)

            used_stable_ids.add(stable_id)
            mask_distance_pixels = self._point_mask_distance(mask_distances, image_point)
            self._stable_tracks[stable_id] = StableTrackState(
                stable_id=stable_id,
                raw_track_key=raw_key,
                class_name=detection.class_name,
                timestamp=timestamp,
                road_point=road_point,
                image_point=image_point,
                bbox_xyxy=list(detection.bbox_xyxy),
                previous_image_point=(
                    previous_state.image_point
                    if previous_state is not None
                    else None
                ),
                previous_mask_distance_pixels=(
                    previous_state.mask_distance_pixels
                    if previous_state is not None
                    else None
                ),
                mask_distance_pixels=mask_distance_pixels,
            )
            remapped.append(
                TrackedDetection(
                    track_id=stable_id,
                    class_name=detection.class_name,
                    confidence=detection.confidence,
                    bbox_xyxy=detection.bbox_xyxy,
                )
            )

        self._discard_mask_exits(timestamp, active_modality, used_stable_ids)
        self._prune(timestamp)
        return remapped

    def _match_lost_track(
        self,
        timestamp: float,
        active_modality: str,
        detection: TrackedDetection,
        road_point: tuple[float, float],
        used_stable_ids: set[int],
    ) -> int | None:
        best_stable_id = None
        best_score = float("inf")

        for stable_id, state in self._stable_tracks.items():
            if stable_id in used_stable_ids:
                continue
            if state.raw_track_key[0] != active_modality:
                continue
            if state.class_name != detection.class_name:
                continue

            elapsed = timestamp - state.timestamp
            if elapsed < 0 or elapsed > self.lost_seconds:
                continue

            distance_m = hypot(road_point[0] - state.road_point[0], road_point[1] - state.road_point[1])
            max_distance_m = self.max_reasonable_speed_mps * elapsed + self.distance_margin_meters
            iou = bbox_iou(detection.bbox_xyxy, state.bbox_xyxy)
            if distance_m > max_distance_m and iou < self.min_iou:
                continue

            score = distance_m - (iou * self.distance_margin_meters)
            if score < best_score:
                best_score = score
                best_stable_id = stable_id

        return best_stable_id

    def _can_continue_track(
        self,
        timestamp: float,
        stable_id: int,
        detection: TrackedDetection,
        road_point: tuple[float, float],
    ) -> bool:
        state = self._stable_tracks.get(stable_id)
        if state is None:
            return True
        elapsed = timestamp - state.timestamp
        if elapsed < 0:
            return False
        if state.class_name != detection.class_name:
            return False
        distance_m = hypot(road_point[0] - state.road_point[0], road_point[1] - state.road_point[1])
        max_distance_m = self.max_reasonable_speed_mps * elapsed + self.distance_margin_meters
        return distance_m <= max_distance_m or bbox_iou(detection.bbox_xyxy, state.bbox_xyxy) >= self.min_iou

    def _prune(self, timestamp: float) -> None:
        stale_stable_ids = [
            stable_id
            for stable_id, state in self._stable_tracks.items()
            if timestamp - state.timestamp > self.lost_seconds
        ]
        for stable_id in stale_stable_ids:
            self._stable_tracks.pop(stable_id, None)

        live_stable_ids = set(self._stable_tracks)
        stale_raw_keys = [
            raw_key
            for raw_key, stable_id in self._raw_to_stable.items()
            if stable_id not in live_stable_ids
        ]
        for raw_key in stale_raw_keys:
            self._raw_to_stable.pop(raw_key, None)

    def _discard_mask_exits(self, timestamp: float, active_modality: str, used_stable_ids: set[int]) -> None:
        exiting_stable_ids = [
            stable_id
            for stable_id, state in self._stable_tracks.items()
            if stable_id not in used_stable_ids
            and state.raw_track_key[0] == active_modality
            and 0 <= timestamp - state.timestamp <= self.lost_seconds
            and self._is_exiting_relevance_mask(state)
        ]
        for stable_id in exiting_stable_ids:
            self._drop_stable_id(stable_id)

    def _is_exiting_relevance_mask(self, state: StableTrackState) -> bool:
        if state.mask_distance_pixels is None or state.previous_mask_distance_pixels is None:
            return False
        if state.mask_distance_pixels > self.exit_edge_distance_pixels:
            return False
        edge_progress = state.previous_mask_distance_pixels - state.mask_distance_pixels
        if edge_progress < self.exit_min_edge_progress_pixels:
            return False
        if state.previous_image_point is None:
            return False
        displacement = _point_distance(state.previous_image_point, state.image_point)
        return displacement >= self.exit_min_displacement_pixels

    def _drop_stable_id(self, stable_id: int) -> None:
        self._stable_tracks.pop(stable_id, None)
        stale_raw_keys = [
            raw_key
            for raw_key, mapped_stable_id in self._raw_to_stable.items()
            if mapped_stable_id == stable_id
        ]
        for raw_key in stale_raw_keys:
            self._raw_to_stable.pop(raw_key, None)

    def _mask_distances(self, relevance_mask: np.ndarray | None, frame_bgr: np.ndarray | None) -> np.ndarray | None:
        if relevance_mask is None or frame_bgr is None:
            return None
        mask = resize_mask_to_frame(relevance_mask, frame_bgr)
        binary = (mask > 0).astype(np.uint8)
        return cv2.distanceTransform(binary, cv2.DIST_L2, 3)

    def _point_mask_distance(
        self,
        mask_distances: np.ndarray | None,
        point: tuple[float, float],
    ) -> float | None:
        if mask_distances is None:
            return None
        x = max(0, min(mask_distances.shape[1] - 1, int(round(point[0]))))
        y = max(0, min(mask_distances.shape[0] - 1, int(round(point[1]))))
        return float(mask_distances[y, x])


def bbox_iou(first: list[float], second: list[float]) -> float:
    x1 = max(first[0], second[0])
    y1 = max(first[1], second[1])
    x2 = min(first[2], second[2])
    y2 = min(first[3], second[3])
    intersection = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if intersection == 0:
        return 0.0

    first_area = max(0.0, first[2] - first[0]) * max(0.0, first[3] - first[1])
    second_area = max(0.0, second[2] - second[0]) * max(0.0, second[3] - second[1])
    union = first_area + second_area - intersection
    if union <= 0:
        return 0.0
    return intersection / union


def _point_distance(first: tuple[float, float], second: tuple[float, float]) -> float:
    return hypot(first[0] - second[0], first[1] - second[1])
