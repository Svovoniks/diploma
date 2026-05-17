from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from common.core.config import settings


class Base(DeclarativeBase):
    pass


engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from common.models.stream import Stream, StreamMetric  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _ensure_stream_columns()


def _ensure_stream_columns() -> None:
    inspector = inspect(engine)
    if "streams" not in inspector.get_table_names():
        return
    existing = {column["name"] for column in inspector.get_columns("streams")}
    column_sql = {
        "assigned_worker_id": "VARCHAR(255)",
        "lease_expires_at": "TIMESTAMP WITH TIME ZONE",
        "heartbeat_at": "TIMESTAMP WITH TIME ZONE",
        "restart_requested_at": "TIMESTAMP WITH TIME ZONE",
    }
    with engine.begin() as connection:
        dialect = connection.dialect.name
        for name, sql_type in column_sql.items():
            if name in existing:
                continue
            if dialect == "sqlite" and "TIMESTAMP" in sql_type:
                sql_type = "DATETIME"
            connection.execute(text(f"ALTER TABLE streams ADD COLUMN {name} {sql_type}"))

    if "stream_metrics" not in inspector.get_table_names():
        return
    metric_existing = {column["name"] for column in inspector.get_columns("stream_metrics")}
    metric_column_sql = {
        "model_fps": "FLOAT DEFAULT 0.0 NOT NULL",
        "model_latency_ms": "FLOAT DEFAULT 0.0 NOT NULL",
        "inference_round_trip_ms": "FLOAT DEFAULT 0.0 NOT NULL",
        "frame_processing_ms": "FLOAT DEFAULT 0.0 NOT NULL",
        "capture_wait_ms": "FLOAT DEFAULT 0.0 NOT NULL",
    }
    with engine.begin() as connection:
        for name, sql_type in metric_column_sql.items():
            if name not in metric_existing:
                connection.execute(text(f"ALTER TABLE stream_metrics ADD COLUMN {name} {sql_type}"))
