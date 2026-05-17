from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from common.core.config import settings
from common.services.calibration import project_point
from common.services.masks import apply_relevance_mask_to_frame, prediction_is_in_relevant_area
from common.services.metrics import TrackedDetection

CLASS_NAMES = {0: "car", 1: "bus", 2: "truck"}
Point = tuple[float, float]


@dataclass(frozen=True)
class DetectionResult:
    detections: list[TrackedDetection]
    processed_frame: np.ndarray


@dataclass(frozen=True)
class FrameOverlay:
    counting_lines: list[tuple[str, Point, Point]]
    calibration_points: list[Point]

    @property
    def counting_line(self) -> tuple[Point, Point] | None:
        if not self.counting_lines:
            return None
        _, p1, p2 = self.counting_lines[0]
        return p1, p2


class StreamDetector:
    def __init__(self, rgb_model_path: Path | None = None, thermal_model_path: Path | None = None) -> None:
        self.rgb_model_path = rgb_model_path or settings.rgb_model_path
        self.thermal_model_path = thermal_model_path or settings.thermal_model_path
        self._models: dict[str, object] = {}
        self._synthetic_track_id = 1

    def _get_model(self, modality: str):
        if modality in self._models:
            return self._models[modality]
        from ultralytics import YOLO

        path = self.rgb_model_path if modality == "rgb" else self.thermal_model_path
        if not Path(path).exists():
            raise FileNotFoundError(f"Missing {modality} model weights: {path}")
        self._models[modality] = YOLO(str(path))
        return self._models[modality]

    def track_frame(self, frame_bgr: np.ndarray, modality: str, relevance_mask: np.ndarray | None) -> DetectionResult:
        processed = apply_relevance_mask_to_frame(frame_bgr, relevance_mask)
        model = self._get_model(modality)

        result = model.track(
            source=processed,
            conf=settings.detection_confidence,
            imgsz=settings.detection_imgsz,
            classes=list(settings.target_classes),
            verbose=False,
            persist=True,
            tracker=str(settings.tracker_config_path),
            save=False,
        )[0]

        detections: list[TrackedDetection] = []
        if result.boxes is None or len(result.boxes) == 0:
            return DetectionResult(detections=detections, processed_frame=processed)

        boxes = result.boxes.xyxy.cpu().numpy()
        classes = result.boxes.cls.int().cpu().tolist()
        confidences = result.boxes.conf.cpu().tolist()
        ids = None
        if getattr(result.boxes, "id", None) is not None:
            ids = result.boxes.id.int().cpu().tolist()

        for index, (xyxy, class_id, confidence) in enumerate(zip(boxes, classes, confidences)):
            bbox = [float(v) for v in xyxy]
            if not prediction_is_in_relevant_area(bbox, relevance_mask, frame_bgr):
                continue
            if ids is None:
                track_id = self._next_synthetic_track_id()
            else:
                track_id = int(ids[index])
            detections.append(
                TrackedDetection(
                    track_id=track_id,
                    class_name=CLASS_NAMES.get(int(class_id), str(class_id)),
                    confidence=float(confidence),
                    bbox_xyxy=bbox,
                )
            )
        detections = suppress_duplicate_detections(detections, settings.detection_nms_iou)
        return DetectionResult(detections=detections, processed_frame=processed)

    def _next_synthetic_track_id(self) -> int:
        track_id = self._synthetic_track_id
        self._synthetic_track_id += 1
        return track_id


def suppress_duplicate_detections(
    detections: list[TrackedDetection],
    overlap_threshold: float = 0.5,
) -> list[TrackedDetection]:
    if overlap_threshold <= 0:
        return detections
    if overlap_threshold >= 1 or len(detections) < 2:
        return detections

    kept: list[TrackedDetection] = []
    sorted_detections = sorted(detections, key=lambda detection: detection.confidence, reverse=True)
    for detection in sorted_detections:
        overlaps_kept_detection = any(
            _boxes_overlap(detection.bbox_xyxy, kept_detection.bbox_xyxy, overlap_threshold)
            for kept_detection in kept
        )
        if overlaps_kept_detection:
            continue
        kept.append(detection)

    kept_ids = {id(detection) for detection in kept}
    return [detection for detection in detections if id(detection) in kept_ids]


def _boxes_overlap(first: list[float], second: list[float], threshold: float) -> bool:
    return max(_bbox_iou(first, second), _bbox_containment(first, second)) >= threshold


def _bbox_iou(first: list[float], second: list[float]) -> float:
    intersection = _bbox_intersection_area(first, second)
    if intersection == 0:
        return 0.0
    first_area = _bbox_area(first)
    second_area = _bbox_area(second)
    union = first_area + second_area - intersection
    if union <= 0:
        return 0.0
    return intersection / union


def _bbox_containment(first: list[float], second: list[float]) -> float:
    intersection = _bbox_intersection_area(first, second)
    if intersection == 0:
        return 0.0
    smaller_area = min(_bbox_area(first), _bbox_area(second))
    if smaller_area <= 0:
        return 0.0
    return intersection / smaller_area


def _bbox_intersection_area(first: list[float], second: list[float]) -> float:
    x1 = max(first[0], second[0])
    y1 = max(first[1], second[1])
    x2 = min(first[2], second[2])
    y2 = min(first[3], second[3])
    return max(0.0, x2 - x1) * max(0.0, y2 - y1)


def _bbox_area(bbox: list[float]) -> float:
    return max(0.0, bbox[2] - bbox[0]) * max(0.0, bbox[3] - bbox[1])


def build_frame_overlay(
    mode: str,
    calibration: dict,
    active_modality: str,
    include_calibration_points: bool = True,
) -> FrameOverlay:
    transform = None
    if mode == "rgb_thermal" and active_modality == "thermal":
        transform = np.asarray(calibration["homRgbToThermal"], dtype=np.float64)

    def display_point(point: Point) -> Point:
        if transform is None:
            return point
        return project_point(point, transform)

    counting_lines = []
    for line in calibration.get("counting_lines", []):
        p1 = line["p1"]
        p2 = line["p2"]
        counting_lines.append(
            (
                str(line["id"]),
                display_point((float(p1["x"]), float(p1["y"]))),
                display_point((float(p2["x"]), float(p2["y"]))),
            )
        )

    calibration_points = []
    if include_calibration_points:
        calibration_points = [
            display_point((float(point["image_x"]), float(point["image_y"])))
            for point in calibration.get("calibration_points", [])
        ]
    return FrameOverlay(counting_lines=counting_lines, calibration_points=calibration_points)


def draw_detections(
    frame_bgr: np.ndarray,
    detections: list[TrackedDetection],
    overlay: FrameOverlay | None = None,
    speeds_kph: dict[int, float] | None = None,
) -> np.ndarray:
    annotated = frame_bgr.copy()
    if overlay is not None:
        draw_frame_overlay(annotated, overlay)
    speeds_kph = speeds_kph or {}

    for detection in detections:
        x1, y1, x2, y2 = [int(round(v)) for v in detection.bbox_xyxy]
        cv2.rectangle(annotated, (x1, y1), (x2, y2), (56, 189, 118), 2)
        label = f"#{detection.track_id} {detection.class_name} {detection.confidence:.2f}"
        speed_kph = speeds_kph.get(detection.track_id)
        if speed_kph is not None:
            label = f"{label} {speed_kph:.1f} km/h"
        cv2.putText(
            annotated,
            label,
            (x1, max(18, y1 - 6)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )
        cv2.putText(
            annotated,
            label,
            (x1, max(18, y1 - 6)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (33, 33, 33),
            1,
            cv2.LINE_AA,
        )
    return annotated


def draw_frame_overlay(frame_bgr: np.ndarray, overlay: FrameOverlay) -> None:
    for line_id, p1, p2 in overlay.counting_lines:
        p1_i = _rounded_point(p1)
        p2_i = _rounded_point(p2)
        cv2.line(frame_bgr, p1_i, p2_i, (0, 220, 255), 2, cv2.LINE_AA)
        cv2.circle(frame_bgr, p1_i, 5, (0, 220, 255), -1, cv2.LINE_AA)
        cv2.circle(frame_bgr, p2_i, 5, (0, 220, 255), -1, cv2.LINE_AA)
        cv2.putText(
            frame_bgr,
            line_id,
            (p1_i[0] + 7, p1_i[1] - 7),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (33, 33, 33),
            2,
            cv2.LINE_AA,
        )
        cv2.putText(
            frame_bgr,
            line_id,
            (p1_i[0] + 7, p1_i[1] - 7),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )

    for index, point in enumerate(overlay.calibration_points, start=1):
        point_i = _rounded_point(point)
        cv2.circle(frame_bgr, point_i, 5, (255, 180, 40), -1, cv2.LINE_AA)
        cv2.circle(frame_bgr, point_i, 7, (33, 33, 33), 1, cv2.LINE_AA)
        cv2.putText(
            frame_bgr,
            str(index),
            (point_i[0] + 7, point_i[1] - 7),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (33, 33, 33),
            2,
            cv2.LINE_AA,
        )
        cv2.putText(
            frame_bgr,
            str(index),
            (point_i[0] + 7, point_i[1] - 7),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )


def _rounded_point(point: Point) -> tuple[int, int]:
    return int(round(point[0])), int(round(point[1]))


def encode_jpeg(frame_bgr: np.ndarray) -> bytes:
    ok, buffer = cv2.imencode(".jpg", frame_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
    if not ok:
        raise RuntimeError("Could not encode frame as JPEG.")
    return buffer.tobytes()
