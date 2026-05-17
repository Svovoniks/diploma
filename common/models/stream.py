from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from common.core.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Stream(Base):
    __tablename__ = "streams"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    mode: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    rgb_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    thermal_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="starting", nullable=False)
    active_modality: Mapped[str | None] = mapped_column(String(32), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    assigned_worker_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    restart_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    calibration_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    rgb_mask_png: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    thermal_mask_png: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)


class StreamMetric(Base):
    __tablename__ = "stream_metrics"

    stream_id: Mapped[int] = mapped_column(ForeignKey("streams.id", ondelete="CASCADE"), primary_key=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)
    average_speed: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    vehicles_per_minute: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    avg_vehicle_count: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    model_fps: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    model_latency_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    inference_round_trip_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    frame_processing_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    capture_wait_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    line_counts: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    active_modality: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="starting", nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

