"""Connect confirmed live plate observations with configured parking lanes."""

from __future__ import annotations

from api.serializers import media_url
from src.models import PlateRecord
from src.utils.camera_store import normalize_stream_url
from src.utils.source import parse_camera_source
from api.realtime import realtime_manager

# Xe phải di chuyển tối thiểu chừng này pixel mới đủ tin cậy để suy ra chiều.
TWO_WAY_MIN_TRAVEL_PX = 24.0

_DIRECTION_SIGNS = {"up", "down", "left", "right"}
_OPPOSITE_SIGN = {"up": "down", "down": "up", "left": "right", "right": "left"}


def parking_source_key(source: str | int) -> str:
    return str(parse_camera_source(normalize_stream_url(str(source))))


def find_parking_lane(source: str | int) -> dict | None:
    from src.database.repository import list_cameras

    source_key = parking_source_key(source)
    matches = [
        camera for camera in list_cameras(is_active=1, parking_enabled=True)
        if camera["camera_type"] in {"ENTRY", "EXIT", "TWO_WAY"}
        and parking_source_key(camera["rtsp_url"]) == source_key
    ]
    return matches[0] if len(matches) == 1 else None


def resolve_two_way_direction(
    record: PlateRecord,
    entry_sign: str | None = "down",
) -> str | None:
    """Suy ra ENTRY/EXIT từ quỹ đạo tâm biển số; trả None khi không đủ chắc chắn.

    `entry_sign` là hướng di chuyển của xe vào do người cấu hình camera chọn
    (up/down/left/right). Xe đi ngược hướng đó được coi là lượt ra.
    """
    dx = float(getattr(record, "motion_dx", 0.0) or 0.0)
    dy = float(getattr(record, "motion_dy", 0.0) or 0.0)
    if max(abs(dx), abs(dy)) < TWO_WAY_MIN_TRAVEL_PX:
        return None

    if abs(dy) >= abs(dx):
        sign = "down" if dy > 0 else "up"
    else:
        sign = "right" if dx > 0 else "left"

    configured = (entry_sign or "down").strip().lower()
    if configured not in _DIRECTION_SIGNS:
        configured = "down"
    if sign == configured:
        return "ENTRY"
    if sign == _OPPOSITE_SIGN[configured]:
        return "EXIT"
    # Xe di chuyển lệch trục cấu hình (ví dụ cấu hình lên/xuống nhưng xe đi ngang).
    return None


def _queue_direction_unknown(lane: dict, record: PlateRecord) -> None:
    from src.database.repository import create_parking_exception

    try:
        create_parking_exception({
            "exception_type": "DIRECTION_UNKNOWN",
            "plate_number": record.plate_number,
            "plate_display": record.plate_display,
            "direction": "UNKNOWN",
            "gate_name": (lane.get("name") or "")[:128] or None,
            "camera_id": lane.get("id"),
            "session_id": None,
            "original_image_url": media_url(record.crop_image_url),
            "created_by": "system_ai",
            "status": "PENDING",
        })
    except Exception:
        # Không để lỗi hàng chờ chặn luồng camera.
        pass


def register_lane_observations(lane: dict, recording_id: str, records: list[PlateRecord]) -> None:
    from src.database.repository import record_camera_parking_event

    for record in records:
        direction = lane.get("camera_type")
        if direction == "TWO_WAY":
            direction = resolve_two_way_direction(record, lane.get("two_way_entry_sign"))
            if direction is None:
                # Không xác định được chiều: chuyển bảo vệ xử lý thay vì đoán.
                _queue_direction_unknown(lane, record)
                realtime_manager.broadcast_sync("security_alert", {
                    "type": "DIRECTION_UNKNOWN",
                    "plate_display": record.plate_display,
                    "message": f"Chưa xác định được hướng ra/vào của {record.plate_display}. Kiểm tra hàng chờ ngoại lệ và hướng xe vào của Camera.",
                })
                continue

        lane_for_record = {**lane, "camera_type": direction}
        record_camera_parking_event(
            record,
            lane_for_record,
            recording_id,
            media_url(record.crop_image_url),
        )
