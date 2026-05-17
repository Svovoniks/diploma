from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from common.models.stream import Stream, StreamMetric
from common.services.metrics import LineCountSnapshot, MetricsSnapshot


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def metric_to_snapshot(metric: StreamMetric | None, stream: Stream | None = None) -> MetricsSnapshot:
    if metric is None:
        return MetricsSnapshot(active_modality=stream.active_modality if stream is not None else None)
    return MetricsSnapshot(
        average_speed=metric.average_speed,
        vehicles_per_minute=metric.vehicles_per_minute,
        avg_vehicle_count=metric.avg_vehicle_count,
        model_fps=metric.model_fps,
        model_latency_ms=metric.model_latency_ms,
        inference_round_trip_ms=metric.inference_round_trip_ms,
        frame_processing_ms=metric.frame_processing_ms,
        capture_wait_ms=metric.capture_wait_ms,
        line_counts=[
            LineCountSnapshot(
                line_id=str(line.get("line_id", "")),
                vehicles_per_minute=int(line.get("vehicles_per_minute", 0)),
            )
            for line in (metric.line_counts or [])
        ],
        active_modality=metric.active_modality,
    )


def upsert_stream_metrics(
    db: Session,
    stream: Stream,
    metrics: MetricsSnapshot,
    status: str,
    error_message: str | None = None,
) -> StreamMetric:
    metric = db.get(StreamMetric, stream.id)
    if metric is None:
        metric = StreamMetric(stream_id=stream.id)
        db.add(metric)

    metric.updated_at = utc_now()
    metric.average_speed = float(metrics.average_speed)
    metric.vehicles_per_minute = int(metrics.vehicles_per_minute)
    metric.avg_vehicle_count = float(metrics.avg_vehicle_count)
    metric.model_fps = float(metrics.model_fps)
    metric.model_latency_ms = float(metrics.model_latency_ms)
    metric.inference_round_trip_ms = float(metrics.inference_round_trip_ms)
    metric.frame_processing_ms = float(metrics.frame_processing_ms)
    metric.capture_wait_ms = float(metrics.capture_wait_ms)
    metric.line_counts = [
        {"line_id": line.line_id, "vehicles_per_minute": int(line.vehicles_per_minute)}
        for line in (metrics.line_counts or [])
    ]
    metric.active_modality = metrics.active_modality or stream.active_modality
    metric.status = status
    metric.error_message = error_message

    stream.status = status
    stream.active_modality = metric.active_modality
    stream.error_message = error_message
    return metric
