from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _bool_from_env(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    project_root: Path = Path(os.getenv("PROJECT_ROOT", Path(__file__).resolve().parents[2]))
    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://traffic:traffic@localhost:5432/traffic",
    )
    rgb_model_path: Path = Path(
        os.getenv(
            "RGB_MODEL_PATH",
            Path(os.getenv("PROJECT_ROOT", Path(__file__).resolve().parents[2]))
            / "yolo_rgb.pt",
        )
    )
    thermal_model_path: Path = Path(
        os.getenv(
            "THERMAL_MODEL_PATH",
            Path(os.getenv("PROJECT_ROOT", Path(__file__).resolve().parents[2]))
            / "yolo_ir.pt",
        )
    )
    kafka_bootstrap_servers: str = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
    kafka_topic: str = os.getenv("KAFKA_TOPIC", "vehicle-traffic-metrics")
    kafka_enabled: bool = _bool_from_env("KAFKA_ENABLED", True)
    worker_id: str = os.getenv("WORKER_ID", os.getenv("HOSTNAME", "worker-local"))
    worker_max_streams: int = int(os.getenv("WORKER_MAX_STREAMS", "3"))
    worker_lease_seconds: int = int(os.getenv("WORKER_LEASE_SECONDS", "30"))
    worker_heartbeat_seconds: int = int(os.getenv("WORKER_HEARTBEAT_SECONDS", "10"))
    worker_poll_seconds: float = float(os.getenv("WORKER_POLL_SECONDS", "2"))
    inference_gateway_url: str = os.getenv("INFERENCE_GATEWAY_URL", "http://localhost:9100")
    mediamtx_rtsp_url: str = os.getenv("MEDIAMTX_RTSP_URL", "rtsp://localhost:8554")
    mediamtx_webrtc_base_url: str = os.getenv("MEDIAMTX_WEBRTC_BASE_URL", "http://localhost:8889")
    h264_publish_fps: float = float(os.getenv("H264_PUBLISH_FPS", "10"))
    sse_poll_seconds: float = float(os.getenv("SSE_POLL_SECONDS", "1"))
    detection_confidence: float = float(os.getenv("DETECTION_CONFIDENCE", "0.25"))
    detection_imgsz: int = int(os.getenv("DETECTION_IMGSZ", "640"))
    detection_nms_iou: float = float(os.getenv("DETECTION_NMS_IOU", "0.5"))
    tracker_config_path: Path = Path(
        os.getenv(
            "TRACKER_CONFIG_PATH",
            "bytetrack.yaml",
        )
    )
    target_processing_fps: float = float(os.getenv("TARGET_PROCESSING_FPS", "0"))
    target_classes: tuple[int, ...] = (0, 1, 2)
    metrics_emit_interval_seconds: int = int(os.getenv("METRICS_EMIT_INTERVAL_SECONDS", "60"))
    day_night_sequence_frame_count: int = int(os.getenv("DAY_NIGHT_SEQUENCE_FRAME_COUNT", "5"))
    day_night_sequence_duration_minutes: float = float(os.getenv("DAY_NIGHT_SEQUENCE_DURATION_MINUTES", "0.1"))
    max_reasonable_speed_kph: float = float(os.getenv("MAX_REASONABLE_SPEED_KPH", "250"))
    min_speed_displacement_meters: float = float(os.getenv("MIN_SPEED_DISPLACEMENT_METERS", "0.25"))
    min_speed_sample_interval_seconds: float = float(os.getenv("MIN_SPEED_SAMPLE_INTERVAL_SECONDS", "0.5"))
    stable_tracking_enabled: bool = _bool_from_env("STABLE_TRACKING_ENABLED", True)
    stable_track_lost_seconds: float = float(os.getenv("STABLE_TRACK_LOST_SECONDS", "4.0"))
    stable_track_distance_margin_meters: float = float(os.getenv("STABLE_TRACK_DISTANCE_MARGIN_METERS", "2.5"))
    stable_track_min_iou: float = float(os.getenv("STABLE_TRACK_MIN_IOU", "0.1"))
    stable_track_exit_edge_distance_pixels: float = float(os.getenv("STABLE_TRACK_EXIT_EDGE_DISTANCE_PIXELS", "24"))
    stable_track_exit_min_edge_progress_pixels: float = float(os.getenv("STABLE_TRACK_EXIT_MIN_EDGE_PROGRESS_PIXELS", "2"))
    stable_track_exit_min_displacement_pixels: float = float(os.getenv("STABLE_TRACK_EXIT_MIN_DISPLACEMENT_PIXELS", "2"))
    day_night_luma_threshold: float = float(os.getenv("DAY_NIGHT_LUMA_THRESHOLD", "80"))
    mjpeg_sleep_seconds: float = float(os.getenv("MJPEG_SLEEP_SECONDS", "0.05"))


settings = Settings()
