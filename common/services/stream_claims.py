from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from common.models.stream import Stream


RECOVERABLE_STATUSES = {"starting", "running", "error"}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def claim_next_stream(db: Session, worker_id: str, lease_seconds: int) -> Stream | None:
    now = utc_now()
    lease_expires_at = now + timedelta(seconds=lease_seconds)
    query = (
        select(Stream)
        .where(
            Stream.status.in_(RECOVERABLE_STATUSES),
            or_(
                Stream.assigned_worker_id.is_(None),
                Stream.lease_expires_at.is_(None),
                Stream.lease_expires_at < now,
                Stream.restart_requested_at.is_not(None),
            ),
        )
        .order_by(Stream.created_at.asc())
        .limit(1)
    )
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        query = query.with_for_update(skip_locked=True)

    stream = db.execute(query).scalars().first()
    if stream is None:
        return None
    stream.assigned_worker_id = worker_id
    stream.lease_expires_at = lease_expires_at
    stream.heartbeat_at = now
    stream.restart_requested_at = None
    stream.status = "starting"
    stream.error_message = None
    db.commit()
    db.refresh(stream)
    return stream


def heartbeat_stream(db: Session, stream_id: int, worker_id: str, lease_seconds: int) -> bool:
    stream = db.get(Stream, stream_id)
    if stream is None or stream.assigned_worker_id != worker_id:
        return False
    now = utc_now()
    stream.heartbeat_at = now
    stream.lease_expires_at = now + timedelta(seconds=lease_seconds)
    db.commit()
    return True


def release_stream(db: Session, stream_id: int, worker_id: str) -> None:
    stream = db.get(Stream, stream_id)
    if stream is None or stream.assigned_worker_id != worker_id:
        return
    stream.assigned_worker_id = None
    stream.lease_expires_at = None
    db.commit()
