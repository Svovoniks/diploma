from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

StreamMode = Literal["rgb_only", "thermal_only", "rgb_thermal"]
Modality = Literal["rgb", "thermal"]


class StreamListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    mode: str
    created_at: datetime
    status: str
    active_modality: str | None = None


class StreamDetail(StreamListItem):
    rgb_url: str | None = None
    thermal_url: str | None = None
    annotated_video_url: str
    calibration_json: dict[str, Any]
    has_rgb_mask: bool
    has_thermal_mask: bool
    error_message: str | None = None


class LineCountMetrics(BaseModel):
    line_id: str
    vehicles_per_minute: int


class StreamMetrics(BaseModel):
    average_speed: float
    vehicles_per_minute: int
    avg_vehicle_count: float
    model_fps: float
    model_latency_ms: float
    inference_round_trip_ms: float
    frame_processing_ms: float
    capture_wait_ms: float
    line_counts: list[LineCountMetrics] = Field(default_factory=list)
    active_modality: str | None = None
    status: str
    error_message: str | None = None


class ApiMessage(BaseModel):
    message: str
