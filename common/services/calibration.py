from __future__ import annotations

from typing import Any

import cv2
import numpy as np


class CalibrationError(ValueError):
    pass


def _as_homography(value: Any, name: str) -> np.ndarray:
    matrix = np.asarray(value, dtype=np.float64)
    if matrix.shape != (3, 3):
        raise CalibrationError(f"{name} must be a 3x3 matrix.")
    if not np.isfinite(matrix).all():
        raise CalibrationError(f"{name} contains non-finite values.")
    return matrix


def _homography_to_json(matrix: np.ndarray) -> list[list[float]]:
    return [[float(v) for v in row] for row in matrix.tolist()]


def _as_matrix(value: Any, name: str, shape: tuple[int, int]) -> np.ndarray:
    matrix = np.asarray(value, dtype=np.float64)
    if matrix.shape != shape:
        raise CalibrationError(f"{name} must be a {shape[0]}x{shape[1]} matrix.")
    if not np.isfinite(matrix).all():
        raise CalibrationError(f"{name} contains non-finite values.")
    return matrix


def build_image_to_road_homography(calibration: dict[str, Any]) -> np.ndarray:
    if calibration.get("image_to_road_homography") is not None:
        return _as_homography(calibration["image_to_road_homography"], "image_to_road_homography")

    points = calibration.get("calibration_points") or []
    if len(points) < 4:
        raise CalibrationError(
            "Calibration requires image_to_road_homography or at least four calibration_points."
        )

    image_points = []
    world_points = []
    for point in points:
        image_points.append([float(point["image_x"]), float(point["image_y"])])
        world_points.append([float(point["world_x"]), float(point["world_y"])])

    homography, _ = cv2.findHomography(
        np.asarray(image_points, dtype=np.float64),
        np.asarray(world_points, dtype=np.float64),
        method=0,
    )
    if homography is None:
        raise CalibrationError("Could not compute image-to-road homography from calibration_points.")
    return homography.astype(np.float64)


def validate_and_enrich_calibration(mode: str, calibration: dict[str, Any]) -> dict[str, Any]:
    enriched = dict(calibration)
    image_to_road = build_image_to_road_homography(enriched)
    enriched["image_to_road_homography"] = _homography_to_json(image_to_road)

    counting_lines = _normalize_counting_lines(enriched)
    enriched["counting_lines"] = counting_lines

    for key in ("rgbCamMat", "thremalCamMat"):
        if enriched.get(key) is not None:
            enriched[key] = _homography_to_json(_as_matrix(enriched[key], key, (3, 3)))

    for key in ("rgbDistCoeff", "thremalDistCoeff"):
        if enriched.get(key) is not None:
            enriched[key] = _homography_to_json(_as_matrix(enriched[key], key, (1, 4)))

    if mode == "rgb_thermal":
        thermal_to_rgb = _as_homography(
            enriched.get("homThermalToRGB"),
            "homThermalToRGB",
        )
        enriched["homThermalToRGB"] = _homography_to_json(thermal_to_rgb)
        enriched["homRgbToThermal"] = _homography_to_json(np.linalg.inv(thermal_to_rgb))

    return enriched


def _normalize_counting_lines(calibration: dict[str, Any]) -> list[dict[str, Any]]:
    raw_lines = calibration.get("counting_lines")
    if not isinstance(raw_lines, list) or not raw_lines:
        raise CalibrationError("counting_lines must be a non-empty list.")
    lines = [_validate_counting_line(line) for line in raw_lines]
    line_ids = [line["id"] for line in lines]
    if len(line_ids) != len(set(line_ids)):
        raise CalibrationError("counting_lines ids must be unique.")
    return lines


def _validate_counting_line(line: Any) -> dict[str, Any]:
    if not isinstance(line, dict):
        raise CalibrationError("Each counting line must be a mapping/object.")

    line_id = line.get("id")
    if line_id is None:
        raise CalibrationError("Each counting_lines entry must include id.")
    if not isinstance(line_id, str) or not line_id.strip():
        raise CalibrationError("Counting line id must be a non-empty string.")

    normalized = {"id": line_id.strip()}
    for key in ("p1", "p2"):
        point = line.get(key)
        if point is None:
            raise CalibrationError("Each counting line must contain p1 and p2.")
        normalized[key] = {
            "x": float(point["x"]),
            "y": float(point["y"]),
        }

    return normalized


def project_point(point_xy: tuple[float, float], homography: np.ndarray) -> tuple[float, float]:
    point = np.asarray([[[point_xy[0], point_xy[1]]]], dtype=np.float64)
    projected = cv2.perspectiveTransform(point, homography)[0][0]
    return float(projected[0]), float(projected[1])


class CalibrationProjector:
    def __init__(self, mode: str, calibration: dict[str, Any]) -> None:
        self.mode = mode
        self.image_to_road = _as_homography(calibration["image_to_road_homography"], "image_to_road_homography")
        self.thermal_to_rgb = None
        if mode == "rgb_thermal":
            self.thermal_to_rgb = _as_homography(calibration["homThermalToRGB"], "homThermalToRGB")

    def reference_point(self, point_xy: tuple[float, float], active_modality: str) -> tuple[float, float]:
        if self.mode == "rgb_thermal" and active_modality == "thermal":
            if self.thermal_to_rgb is None:
                raise CalibrationError("Missing homThermalToRGB.")
            return project_point(point_xy, self.thermal_to_rgb)
        return point_xy

    def road_point(self, point_xy: tuple[float, float], active_modality: str) -> tuple[float, float]:
        reference = self.reference_point(point_xy, active_modality)
        return project_point(reference, self.image_to_road)
