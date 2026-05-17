from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor

from common.core.config import settings
from common.core.database import SessionLocal, init_db
from common.models.stream import Stream
from worker_app.bytetrack import ByteTrackTracker
from common.services.calibration import CalibrationProjector
from common.services.daynight import DayNightClassifier, ModalitySequenceSwitcher
from common.services.detection import build_frame_overlay, draw_detections
from worker_app.h264_publisher import H264Publisher
from common.services.inference_client import InferenceClient
from common.services.kafka import KafkaMetricsPublisher
from common.services.masks import apply_relevance_mask_to_frame, load_relevance_mask, prediction_is_in_relevant_area
from common.services.metrics import MetricsSnapshot, RollingMetrics
from common.services.metrics_store import upsert_stream_metrics
from common.services.stable_tracking import StableVehicleTracker
from common.services.stream_claims import claim_next_stream, heartbeat_stream, release_stream
from worker_app.runtime import LatestFrameCapture, ProcessingFpsCounter, StreamWorkerConfig

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def main() -> None:
    init_db()
    max_streams = max(1, settings.worker_max_streams)
    logger.info("Worker %s started with max %s stream(s)", settings.worker_id, max_streams)
    active: dict[Future[None], int] = {}
    with ThreadPoolExecutor(max_workers=max_streams, thread_name_prefix=f"{settings.worker_id}-stream") as executor:
        while True:
            _discard_finished_streams(active)

            while len(active) < max_streams:
                with SessionLocal() as db:
                    stream = claim_next_stream(db, settings.worker_id, settings.worker_lease_seconds)
                if stream is None:
                    break

                config = StreamWorkerConfig.from_model(stream)
                future = executor.submit(_run_claimed_stream, config)
                active[future] = config.id
                logger.info(
                    "Worker %s claimed stream %s (%s/%s active)",
                    settings.worker_id,
                    config.id,
                    len(active),
                    max_streams,
                )

            time.sleep(settings.worker_poll_seconds)


def _discard_finished_streams(active: dict[Future[None], int]) -> None:
    finished = [future for future in active if future.done()]
    for future in finished:
        stream_id = active.pop(future)
        try:
            future.result()
        except Exception:
            logger.exception("Worker %s stream task %s ended unexpectedly", settings.worker_id, stream_id)


def _run_claimed_stream(config: StreamWorkerConfig) -> None:
    try:
        run_stream(config)
    except Exception as exc:  # pragma: no cover - runtime integration boundary
        logger.exception("Worker %s failed stream %s", settings.worker_id, config.id)
        with SessionLocal() as db:
            current = db.get(Stream, config.id)
            if current is not None:
                current.status = "error"
                current.error_message = str(exc)
                upsert_stream_metrics(
                    db,
                    current,
                    MetricsSnapshot(active_modality=current.active_modality),
                    "error",
                    str(exc),
                )
                db.commit()
    finally:
        with SessionLocal() as db:
            release_stream(db, config.id, settings.worker_id)


def run_stream(config: StreamWorkerConfig) -> None:
    stop_event = threading.Event()
    captures: dict[str, LatestFrameCapture] = {}
    publisher: H264Publisher | None = None
    try:
        inference = InferenceClient()
        trackers = {"rgb": ByteTrackTracker(), "thermal": ByteTrackTracker()}
        classifier = DayNightClassifier(settings.day_night_luma_threshold)
        modality_switcher = ModalitySequenceSwitcher(
            classifier=classifier,
            frame_count=settings.day_night_sequence_frame_count,
            duration_minutes=settings.day_night_sequence_duration_minutes,
        )
        kafka = KafkaMetricsPublisher()
        projector = CalibrationProjector(config.mode, config.calibration_json)
        rolling = RollingMetrics(
            calibration=projector,
            counting_lines=config.calibration_json["counting_lines"],
            max_reasonable_speed_kph=settings.max_reasonable_speed_kph,
            min_speed_displacement_meters=settings.min_speed_displacement_meters,
            min_speed_sample_interval_seconds=settings.min_speed_sample_interval_seconds,
        )
        fps_counter = ProcessingFpsCounter()
        stable_tracker = StableVehicleTracker(
            calibration=projector,
            max_reasonable_speed_kph=settings.max_reasonable_speed_kph,
            lost_seconds=settings.stable_track_lost_seconds,
            distance_margin_meters=settings.stable_track_distance_margin_meters,
            min_iou=settings.stable_track_min_iou,
            exit_edge_distance_pixels=settings.stable_track_exit_edge_distance_pixels,
            exit_min_edge_progress_pixels=settings.stable_track_exit_min_edge_progress_pixels,
            exit_min_displacement_pixels=settings.stable_track_exit_min_displacement_pixels,
        )
        masks = {
            "rgb": load_relevance_mask(config.rgb_mask_png),
            "thermal": load_relevance_mask(config.thermal_mask_png),
        }
        if config.rgb_url:
            captures["rgb"] = LatestFrameCapture(config.rgb_url, "rgb", stop_event)
        if config.thermal_url:
            captures["thermal"] = LatestFrameCapture(config.thermal_url, "thermal", stop_event)
        for capture in captures.values():
            capture.start()

        active_modality = "thermal" if config.mode == "thermal_only" else "rgb"
        last_sequences = {"rgb": 0, "thermal": 0}
        last_emit = 0.0
        last_process_time = 0.0
        last_heartbeat = 0.0
        _persist_state(config.id, active_modality, MetricsSnapshot(active_modality=active_modality), "running")

        while not stop_event.is_set():
            now = time.time()
            if now - last_heartbeat >= settings.worker_heartbeat_seconds:
                if not _heartbeat_or_continue(config.id):
                    break
                if _restart_requested(config.id):
                    break
                last_heartbeat = now

            if settings.target_processing_fps > 0:
                process_interval = 1.0 / settings.target_processing_fps
                elapsed = now - last_process_time
                if elapsed < process_interval:
                    time.sleep(process_interval - elapsed)

            if config.mode == "rgb_thermal" and modality_switcher.should_sample(time.time()):
                rgb_capture = captures.get("rgb")
                ok, rgb_frame, _, rgb_sequence = (
                    rgb_capture.latest(last_sequences["rgb"], timeout_seconds=1.0)
                    if rgb_capture is not None else (False, None, 0.0, last_sequences["rgb"])
                )
                if ok:
                    active_modality = modality_switcher.update(time.time(), rgb_frame, active_modality)
                    last_sequences["rgb"] = rgb_sequence

            frame_started = time.perf_counter()
            capture_started = time.perf_counter()
            capture = captures.get(active_modality)
            ok, frame, frame_timestamp, sequence = (
                capture.latest(last_sequences[active_modality], timeout_seconds=3.0)
                if capture is not None else (False, None, 0.0, last_sequences[active_modality])
            )
            capture_wait_ms = round((time.perf_counter() - capture_started) * 1000, 2)
            if not ok or frame is None:
                error = capture.error_message if capture is not None else "No camera stream configured."
                _persist_state(config.id, active_modality, MetricsSnapshot(active_modality=active_modality), "error", error)
                time.sleep(1)
                continue
            last_sequences[active_modality] = sequence

            processed = apply_relevance_mask_to_frame(frame, masks[active_modality])
            raw_detections = inference.detect(processed, active_modality)
            model_fps = fps_counter.tick()
            raw_detections = [
                detection
                for detection in raw_detections
                if prediction_is_in_relevant_area(detection.bbox_xyxy, masks[active_modality], frame)
            ]
            detections = trackers[active_modality].update(raw_detections)
            if settings.stable_tracking_enabled:
                detections = stable_tracker.update(
                    frame_timestamp,
                    active_modality,
                    detections,
                    relevance_mask=masks[active_modality],
                    frame_bgr=frame,
                )
            metrics = rolling.update(frame_timestamp, active_modality, detections)
            metrics.model_fps = model_fps
            metrics.model_latency_ms = inference.last_model_latency_ms
            metrics.inference_round_trip_ms = inference.last_round_trip_ms
            metrics.capture_wait_ms = capture_wait_ms
            detection_speeds = rolling.detection_speeds(active_modality, detections)
            overlay = build_frame_overlay(
                config.mode,
                config.calibration_json,
                active_modality,
                include_calibration_points=False,
            )
            annotated = draw_detections(frame, detections, overlay, detection_speeds)
            if publisher is None:
                height, width = annotated.shape[:2]
                publisher = H264Publisher(config.id, width, height)
            publisher.write(annotated)
            metrics.frame_processing_ms = round((time.perf_counter() - frame_started) * 1000, 2)
            _persist_state(config.id, active_modality, metrics, "running")

            if time.time() - last_emit >= settings.metrics_emit_interval_seconds:
                kafka.publish(config.name, metrics)
                last_emit = time.time()
            last_process_time = time.time()
    finally:
        stop_event.set()
        for capture in captures.values():
            capture.stop()
        if publisher is not None:
            publisher.stop()


def _persist_state(
    stream_id: int,
    active_modality: str | None,
    metrics: MetricsSnapshot,
    status: str,
    error_message: str | None = None,
) -> None:
    with SessionLocal() as db:
        stream = db.get(Stream, stream_id)
        if stream is None:
            return
        metrics.active_modality = metrics.active_modality or active_modality
        upsert_stream_metrics(db, stream, metrics, status, error_message)
        db.commit()


def _heartbeat_or_continue(stream_id: int) -> bool:
    with SessionLocal() as db:
        return heartbeat_stream(db, stream_id, settings.worker_id, settings.worker_lease_seconds)


def _restart_requested(stream_id: int) -> bool:
    with SessionLocal() as db:
        stream = db.get(Stream, stream_id)
        return stream is None or stream.restart_requested_at is not None


if __name__ == "__main__":
    main()
