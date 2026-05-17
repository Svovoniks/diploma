from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from common.core.config import settings
from common.core.database import SessionLocal
from common.core.database import get_db
from common.models.stream import Stream, StreamMetric
from app.schemas.stream import ApiMessage, StreamDetail, StreamListItem, StreamMetrics
from common.services.calibration import CalibrationError
from common.services.masks import read_png_mask_upload
from common.services.metrics import MetricsSnapshot as RuntimeMetricsSnapshot
from common.services.metrics_store import metric_to_snapshot, upsert_stream_metrics
from common.services.stream_config import parse_stream_config_yaml

router = APIRouter(prefix="/streams", tags=["streams"])


def _runtime_state(stream: Stream) -> tuple[str, str | None, str | None]:
    return stream.status, stream.active_modality, stream.error_message


def _to_list_item(stream: Stream) -> StreamListItem:
    status, active_modality, _ = _runtime_state(stream)
    return StreamListItem(
        id=stream.id,
        name=stream.name,
        mode=stream.mode,
        created_at=stream.created_at,
        status=status,
        active_modality=active_modality,
    )


def _to_detail(stream: Stream) -> StreamDetail:
    status, active_modality, error_message = _runtime_state(stream)
    return StreamDetail(
        id=stream.id,
        name=stream.name,
        mode=stream.mode,
        created_at=stream.created_at,
        status=status,
        active_modality=active_modality,
        rgb_url=stream.rgb_url,
        thermal_url=stream.thermal_url,
        annotated_video_url=_annotated_video_url(stream.id),
        calibration_json=stream.calibration_json,
        has_rgb_mask=bool(stream.rgb_mask_png),
        has_thermal_mask=bool(stream.thermal_mask_png),
        error_message=error_message,
    )


def _annotated_video_url(stream_id: int) -> str:
    return f"{settings.mediamtx_webrtc_base_url.rstrip('/')}/streams/{stream_id}/annotated"


def _metric_response(stream: Stream, metric: StreamMetric | None) -> StreamMetrics:
    metrics = metric_to_snapshot(metric, stream)
    status = metric.status if metric is not None else stream.status
    error_message = metric.error_message if metric is not None else stream.error_message
    return StreamMetrics(
        average_speed=metrics.average_speed,
        vehicles_per_minute=metrics.vehicles_per_minute,
        avg_vehicle_count=metrics.avg_vehicle_count,
        model_fps=metrics.model_fps,
        model_latency_ms=metrics.model_latency_ms,
        inference_round_trip_ms=metrics.inference_round_trip_ms,
        frame_processing_ms=metrics.frame_processing_ms,
        capture_wait_ms=metrics.capture_wait_ms,
        line_counts=[
            {"line_id": line.line_id, "vehicles_per_minute": line.vehicles_per_minute}
            for line in (metrics.line_counts or [])
        ],
        active_modality=metrics.active_modality or stream.active_modality,
        status=status,
        error_message=error_message,
    )


def _json_metric_response(stream: Stream, metric: StreamMetric | None) -> str:
    response = _metric_response(stream, metric)
    return response.model_dump_json()


@router.post("", response_model=StreamDetail)
def create_stream(
    mode: str = Form(...),
    config_yaml: UploadFile = File(...),
    mask: UploadFile | None = File(None),
    rgb_mask: UploadFile | None = File(None),
    thermal_mask: UploadFile | None = File(None),
    db: Session = Depends(get_db),
) -> StreamDetail:
    try:
        parsed_config = parse_stream_config_yaml(config_yaml, mode)
    except (CalibrationError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    stream = Stream(
        name=parsed_config.name,
        mode=parsed_config.mode,
        rgb_url=parsed_config.rgb_url,
        thermal_url=parsed_config.thermal_url,
        calibration_json=parsed_config.calibration,
        status="starting",
        active_modality="thermal" if parsed_config.mode == "thermal_only" else "rgb",
    )
    db.add(stream)
    db.flush()

    try:
        if parsed_config.mode == "rgb_only":
            stream.rgb_mask_png = read_png_mask_upload(mask or rgb_mask)
        elif parsed_config.mode == "thermal_only":
            stream.thermal_mask_png = read_png_mask_upload(mask or thermal_mask)
        else:
            stream.rgb_mask_png = read_png_mask_upload(rgb_mask or mask)
            stream.thermal_mask_png = read_png_mask_upload(thermal_mask)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    db.commit()
    db.refresh(stream)
    upsert_stream_metrics(db, stream, RuntimeMetricsSnapshot(active_modality=stream.active_modality), "starting")
    db.commit()
    return _to_detail(stream)


@router.get("", response_model=list[StreamListItem])
def list_streams(db: Session = Depends(get_db)) -> list[StreamListItem]:
    streams = db.query(Stream).order_by(Stream.created_at.desc()).all()
    return [_to_list_item(stream) for stream in streams]


@router.get("/{stream_id}", response_model=StreamDetail)
def get_stream(stream_id: int, db: Session = Depends(get_db)) -> StreamDetail:
    stream = db.get(Stream, stream_id)
    if stream is None:
        raise HTTPException(status_code=404, detail="Stream not found.")
    return _to_detail(stream)


@router.get("/{stream_id}/metrics", response_model=StreamMetrics)
def get_stream_metrics(stream_id: int, db: Session = Depends(get_db)) -> StreamMetrics:
    stream = db.get(Stream, stream_id)
    if stream is None:
        raise HTTPException(status_code=404, detail="Stream not found.")

    return _metric_response(stream, db.get(StreamMetric, stream_id))


@router.get("/{stream_id}/events")
async def stream_events(stream_id: int, db: Session = Depends(get_db)) -> StreamingResponse:
    stream = db.get(Stream, stream_id)
    if stream is None:
        raise HTTPException(status_code=404, detail="Stream not found.")

    async def event_generator():
        last_updated_at: datetime | None = None
        while True:
            with SessionLocal() as event_db:
                event_stream = event_db.get(Stream, stream_id)
                if event_stream is None:
                    yield "event: deleted\ndata: {}\n\n"
                    break
                metric = event_db.get(StreamMetric, stream_id)
                updated_at = metric.updated_at if metric is not None else None
                if last_updated_at is None or updated_at != last_updated_at:
                    last_updated_at = updated_at
                    yield f"data: {_json_metric_response(event_stream, metric)}\n\n"
            await asyncio.sleep(settings.sse_poll_seconds)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/{stream_id}/restart", response_model=ApiMessage)
def restart_stream(stream_id: int, db: Session = Depends(get_db)) -> ApiMessage:
    stream = db.get(Stream, stream_id)
    if stream is None:
        raise HTTPException(status_code=404, detail="Stream not found.")
    stream.status = "starting"
    stream.error_message = None
    stream.assigned_worker_id = None
    stream.lease_expires_at = None
    stream.heartbeat_at = None
    stream.restart_requested_at = datetime.now(timezone.utc)
    upsert_stream_metrics(db, stream, RuntimeMetricsSnapshot(active_modality=stream.active_modality), "starting")
    db.commit()
    db.refresh(stream)
    return ApiMessage(message="Stream worker restarted.")


@router.delete("/{stream_id}", response_model=ApiMessage)
def delete_stream(stream_id: int, db: Session = Depends(get_db)) -> ApiMessage:
    stream = db.get(Stream, stream_id)
    if stream is None:
        raise HTTPException(status_code=404, detail="Stream not found.")

    db.delete(stream)
    db.commit()
    return ApiMessage(message="Stream deleted.")
