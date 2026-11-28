"""Tests for database-layer duplicate suppression."""

from __future__ import annotations

from datetime import datetime, timezone

from src.database.dedup import (
    dedupe_records,
    is_recent_duplicate,
    parse_timestamp,
    record_key,
)
from src.models import PlateRecord


def make_record(
    record_id: str,
    plate: str = "51F88234",
    job_id: str = "job-1",
    confidence: float = 0.8,
    timestamp: str = "2026-01-01T00:00:00+00:00",
) -> PlateRecord:
    return PlateRecord(
        id=record_id,
        job_id=job_id,
        job_filename="video.mp4",
        track_id=1,
        plate_number=plate,
        plate_display="51F-882.34",
        province="TP. Hồ Chí Minh",
        plate_type="white",
        vehicle_type="car",
        confidence_score=confidence,
        quality_score=confidence,
        crop_image_url="crops/plate.jpg",
        pts_ms=1000,
        video_time_str="00:01",
        timestamp=timestamp,
        votes=1,
        source="hybrid",
    )


def test_record_key_canonicalizes_plate() -> None:
    record = make_record("rec-1", plate="51f-882.34")
    assert record_key(record) == ("job-1", "51F88234")


def test_dedupe_records_keeps_highest_confidence_per_job_plate() -> None:
    records = [
        make_record("rec-1", confidence=0.7),
        make_record("rec-2", confidence=0.9),
        make_record("rec-3", plate="51F88235", confidence=0.6),
        make_record("rec-4", plate="51F88234", job_id="job-2", confidence=0.5),
    ]

    deduped = dedupe_records(records)

    assert len(deduped) == 3
    by_key = {record_key(record): record for record in deduped}
    assert by_key[("job-1", "51F88234")].id == "rec-2"
    assert by_key[("job-1", "51F88235")].id == "rec-3"
    assert by_key[("job-2", "51F88234")].id == "rec-4"


def test_is_recent_duplicate_respects_window() -> None:
    previous = parse_timestamp("2026-01-01T00:00:00+00:00")
    assert is_recent_duplicate("2026-01-01T00:09:59+00:00", previous, 600)
    assert not is_recent_duplicate("2026-01-01T00:10:00+00:00", previous, 600)
    assert not is_recent_duplicate("not-a-timestamp", previous, 600)
    assert not is_recent_duplicate("2026-01-01T00:00:01+00:00", None, 600)


def test_parse_timestamp_assumes_utc_when_naive() -> None:
    parsed = parse_timestamp("2026-01-01T00:00:00")
    assert parsed == datetime(2026, 1, 1, tzinfo=timezone.utc)
