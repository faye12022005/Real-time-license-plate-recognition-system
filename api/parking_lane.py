"""Connect confirmed live plate observations with configured parking lanes."""

from api.serializers import media_url
from src.models import PlateRecord
from src.utils.camera_store import normalize_stream_url
from src.utils.settings_store import load_settings
from src.utils.source import parse_camera_source


def parking_source_key(source: str | int) -> str:
    return str(parse_camera_source(normalize_stream_url(str(source))))


def find_parking_lane(source: str | int) -> dict | None:
    from src.database.repository import list_cameras

    source_key = parking_source_key(source)
    matches = [
        camera for camera in list_cameras(is_active=1, parking_enabled=True)
        if camera["camera_type"] in {"ENTRY", "EXIT"}
        and parking_source_key(camera["rtsp_url"]) == source_key
    ]
    return matches[0] if len(matches) == 1 else None


def register_lane_observations(lane: dict, recording_id: str, records: list[PlateRecord]) -> None:
    from src.database.repository import record_camera_parking_event

    try:
        threshold = float(load_settings()["ai"]["min_confidence"]) / 100.0
    except (KeyError, TypeError, ValueError):
        threshold = 0.8
    threshold = max(0.0, min(1.0, threshold))
    for record in records:
        if record.confidence_score >= threshold:
            record_camera_parking_event(record, lane, recording_id, media_url(record.crop_image_url))
