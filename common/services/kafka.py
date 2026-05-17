from __future__ import annotations

import json
import logging
from typing import Any

from common.core.config import settings
from common.services.metrics import MetricsSnapshot

logger = logging.getLogger(__name__)


def build_kafka_payload(stream_name: str, metrics: MetricsSnapshot) -> dict[str, Any]:
    return {
        "stream_name": stream_name,
        "average_speed": metrics.average_speed,
        "vehicles_per_minute": metrics.vehicles_per_minute,
        "avg_vehicle_count": metrics.avg_vehicle_count,
        "line_counts": [
            {
                "line_id": line.line_id,
                "vehicles_per_minute": line.vehicles_per_minute,
            }
            for line in (metrics.line_counts or [])
        ],
    }


class KafkaMetricsPublisher:
    def __init__(self) -> None:
        self._producer = None
        if not settings.kafka_enabled:
            return
        try:
            from kafka import KafkaProducer

            self._producer = KafkaProducer(
                bootstrap_servers=settings.kafka_bootstrap_servers,
                value_serializer=lambda value: json.dumps(value).encode("utf-8"),
                retries=1,
                linger_ms=50,
            )
        except Exception as exc:  # pragma: no cover - depends on infrastructure availability
            logger.warning("Kafka producer is disabled: %s", exc)
            self._producer = None

    def publish(self, stream_name: str, metrics: MetricsSnapshot) -> None:
        if self._producer is None:
            return
        payload = build_kafka_payload(stream_name, metrics)
        try:
            self._producer.send(settings.kafka_topic, payload)
            self._producer.flush(timeout=2)
        except Exception as exc:  # pragma: no cover - depends on infrastructure availability
            logger.warning("Could not publish Kafka metrics for %s: %s", stream_name, exc)
