"""Discover finalized AI camera recordings and their plate observations."""

from __future__ import annotations

import json
import re
from pathlib import Path

from api.serializers import media_url, record_payload
from config import settings

_RECORDING_ID = re.compile(r"camera_(?:web_cam-[0-9a-f]{10}|[0-9]+)")


def _read_recording(directory: Path) -> tuple[dict, list[dict]] | None:
    if not _RECORDING_ID.fullmatch(directory.name):
        return None
    try:
        if directory.resolve().parent != settings.OUTPUT_DIR.resolve():
            return None
        report = directory / "results.json"
        if report.is_symlink() or not report.is_file():
            return None
        data = json.loads(report.read_text(encoding="utf-8"))
        job = data.get("job") if isinstance(data, dict) else None
        if not isinstance(job, dict) or job.get("stage") not in {"COMPLETED", "STOPPED"}:
            return None
        if job.get("source_type", "camera") != "camera":
            return None
        name = job.get("filename")
        if not isinstance(name, str) or not name or Path(name).name != name:
            return None
        video = directory / f"{name}_annotated.mp4"
        if video.is_symlink() or not video.is_file() or video.stat().st_size == 0:
            return None
        url = media_url(str(video))
        if not url:
            return None
    except (OSError, UnicodeError, ValueError):
        return None

    capture_duration = None
    if "source_type" not in job:
        # Older reports measured plate times against the live session clock.
        frames = job.get("processed_frames")
        fps = job.get("current_fps")
        if isinstance(frames, int) and frames > 0 and isinstance(fps, (int, float)) and fps > 0:
            capture_duration = frames / fps

    records = data.get("records")
    return {
        "id": directory.name,
        "job_id": job.get("id"),
        "camera_name": name,
        "created_at": job.get("created_at"),
        "completed_at": job.get("completed_at"),
        "duration_seconds": job.get("duration_seconds"),
        "capture_duration_seconds": capture_duration,
        "detected_plates_count": job.get("detected_plates_count", 0),
        "processed_video_url": url,
    }, records if isinstance(records, list) else []


def list_camera_recordings() -> list[dict]:
    if not settings.OUTPUT_DIR.is_dir():
        return []
    recordings = []
    for directory in settings.OUTPUT_DIR.glob("camera_*"):
        result = _read_recording(directory)
        if result:
            recordings.append(result[0])
    return sorted(recordings, key=lambda item: item["created_at"] or "", reverse=True)


def get_camera_recording(recording_id: str, *, include_records: bool = True) -> dict | None:
    if not _RECORDING_ID.fullmatch(recording_id):
        return None
    result = _read_recording(settings.OUTPUT_DIR / recording_id)
    if not result:
        return None
    recording, records = result
    if include_records:
        recording["records"] = [
            record_payload({**record, "processed_video_url": recording["processed_video_url"]})
            for record in records
            if isinstance(record, dict)
        ]
    return recording


def attach_legacy_camera_videos(records: list[dict]) -> None:
    """Find the matching finalized MP4 for camera rows created before URLs were stored."""
    missing = [
        record for record in records
        if record.get("source_type") == "camera" and not record.get("processed_video_url")
    ]
    if not missing:
        return
    recordings = {
        (item["job_id"], item["camera_name"]): item
        for item in list_camera_recordings()
    }
    for record in missing:
        recording = recordings.get((record["job_id"], record["job_filename"]))
        if recording:
            record["processed_video_url"] = recording["processed_video_url"]
            record["capture_duration_seconds"] = recording["capture_duration_seconds"]
