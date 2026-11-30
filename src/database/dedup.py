"""Duplicate suppression helpers shared by the persistence layer."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from src.models import PlateRecord
from src.utils.plate_validator import canonicalize_plate


def record_key(record: PlateRecord) -> tuple[str, str]:
    """Return the natural uniqueness key for a plate observation."""
    plate = canonicalize_plate(record.plate_number) or record.plate_number
    return record.job_id, plate


def dedupe_records(records: list[PlateRecord]) -> list[PlateRecord]:
    """Keep the highest-confidence record per (job, plate) within a batch."""
    unique: dict[tuple[str, str], PlateRecord] = {}
    for record in records:
        key = record_key(record)
        current = unique.get(key)
        if current is None or (record.confidence_score, record.quality_score) > (
            current.confidence_score,
            current.quality_score,
        ):
            unique[key] = record
    return list(unique.values())


def parse_timestamp(value: str) -> Optional[datetime]:
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def is_recent_duplicate(
    timestamp: str,
    previous: Optional[datetime],
    window_seconds: float,
) -> bool:
    if previous is None or window_seconds <= 0:
        return False
    parsed = parse_timestamp(timestamp)
    if parsed is None:
        return False
    return abs((parsed - previous).total_seconds()) < window_seconds
