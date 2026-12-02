"""Storage and verification helper for configured/saved cameras (HTTP, RTSP, Webcams).

This module is the single shared camera store used by both:
- ``/api/parking/cameras`` (surveillance camera configuration)
- ``/api/cameras/*`` (live AI camera page)

MySQL is the canonical source once a camera has been written there. The JSON file
stays as a local mirror/fallback so the live page still works if the database is
temporarily unavailable.
"""

from __future__ import annotations

import json
from pathlib import Path
import threading
import time
import uuid
from typing import Any, Dict, List

import cv2  # type: ignore

CONFIG_FILE = Path("config/camera_config.json")
_store_lock = threading.Lock()

_VALID_CAMERA_TYPES = {"ENTRY", "EXIT", "TWO_WAY"}
_VALID_ENTRY_SIGNS = {"up", "down", "left", "right"}


def normalize_stream_url(url: str) -> str:
    """Standardize camera stream inputs into valid OpenCV stream targets.

    Handles:
    - Pure integer or digit string: local webcam index ("0" -> "0")
    - Raw IP:Port like "192.168.1.15:8080" -> "http://192.168.1.15:8080/video"
    - IP Webcam Android root "http://192.168.1.15:8080" -> "http://192.168.1.15:8080/video"
    - DroidCam root "http://192.168.1.15:4747" -> "http://192.168.1.15:4747/video"
    - Keeps full RTSP, HTTPS, or specific paths as provided.
    """
    clean = str(url).strip()
    if not clean:
        return ""
    if clean.isdigit():
        return str(int(clean))

    # If starts with IP and port without scheme, prepend http://
    import re
    if re.match(r"^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}(:\d+)?(/.*)?$", clean):
        clean = f"http://{clean}"

    low = clean.lower()
    if low.startswith("http://") or low.startswith("https://"):
        from urllib.parse import urlsplit, urlunsplit
        parsed = urlsplit(clean)
        path = parsed.path.strip("/")
        # If no path specified or just root "/", append typical mobile streaming path
        if not path:
            if parsed.port in (8080, 8081, 4747) or not parsed.port:
                # Default to /video for Android IP Webcam and DroidCam
                return urlunsplit((parsed.scheme, parsed.netloc, "/video", parsed.query, parsed.fragment))

    return clean


def test_stream_connection(url: str, timeout: float = 6.0) -> Dict[str, Any]:
    """Verify whether a webcam device ID, RTSP or HTTP stream URL is connectable and delivers frames.

    Runs in a dedicated thread with a strict timeout so network stalls never hang the caller.
    Automatically tries normalized mobile streaming endpoints if raw URL fails.
    """
    raw_url = str(url).strip()
    if not raw_url:
        return {
            "ok": False,
            "connected": False,
            "width": 0,
            "height": 0,
            "fps": 0.0,
            "normalized_url": "",
            "message": "Đường dẫn camera không được để trống.",
        }

    norm_url = normalize_stream_url(raw_url)
    candidate_urls = [norm_url]
    if norm_url != raw_url:
        candidate_urls.append(raw_url)
    if norm_url.lower().startswith("http") and not norm_url.endswith("/video"):
        candidate_urls.append(f"{norm_url.rstrip('/')}/video")
    if norm_url.lower().startswith("http") and not norm_url.endswith("/mjpegfeed"):
        candidate_urls.append(f"{norm_url.rstrip('/')}/mjpegfeed")

    # Deduplicate while preserving order
    seen = set()
    test_urls = []
    for u in candidate_urls:
        if u not in seen:
            seen.add(u)
            test_urls.append(u)

    result: Dict[str, Any] = {
        "ok": False,
        "connected": False,
        "width": 0,
        "height": 0,
        "fps": 0.0,
        "normalized_url": norm_url,
        "message": "Không thể kết nối.",
    }

    def _worker() -> None:
        import sys
        for target in test_urls:
            source: Any = int(target) if str(target).isdigit() else target
            cap = None
            try:
                cap = cv2.VideoCapture(source)
                if not cap.isOpened() and sys.platform == "win32" and isinstance(source, int):
                    cap.release()
                    cap = cv2.VideoCapture(source, cv2.CAP_DSHOW)

                try:
                    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                except Exception:
                    pass

                if not cap.isOpened():
                    continue

                # Read up to 5 frames to confirm valid video delivery
                frame = None
                for _ in range(5):
                    ret, temp_frame = cap.read()
                    if ret and temp_frame is not None and temp_frame.size > 0:
                        frame = temp_frame
                        break
                    time.sleep(0.1)

                if frame is not None:
                    h, w = frame.shape[:2]
                    raw_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
                    fps = round(raw_fps, 1) if 0 < raw_fps <= 120 else 25.0
                    result["ok"] = True
                    result["connected"] = True
                    result["width"] = int(w)
                    result["height"] = int(h)
                    result["fps"] = fps
                    result["normalized_url"] = str(target)
                    result["message"] = f"Kết nối camera thành công ({w}x{h} @ {fps}fps)"
                    return
            except Exception as exc:
                result["message"] = f"Lỗi kết nối camera: {exc}"
            finally:
                if cap is not None:
                    try:
                        cap.release()
                    except Exception:
                        pass
        if not result["connected"]:
            result["message"] = f"Không thể mở luồng camera từ nguồn: {norm_url}"

    probe_thread = threading.Thread(target=_worker, name="probe-camera-stream", daemon=True)
    probe_thread.start()
    probe_thread.join(timeout=timeout)

    if probe_thread.is_alive():
        return {
            "ok": False,
            "connected": False,
            "width": 0,
            "height": 0,
            "fps": 0.0,
            "normalized_url": norm_url,
            "message": (
                f"Hết thời gian chờ phản hồi ({timeout:.0f}s). "
                "Vui lòng kiểm tra lại địa chỉ IP, cổng (port) hoặc mạng Wi-Fi."
            ),
        }

    return result


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _normalize_record(raw: Dict[str, Any], *, default_id: str = "") -> Dict[str, Any]:
    """Return a camera record with a stable shape shared by JSON and MySQL."""
    cam_id = str(raw.get("id") or default_id or "").strip()
    source = normalize_stream_url(str(raw.get("source") or raw.get("rtsp_url") or "").strip())
    camera_type = str(raw.get("camera_type") or "ENTRY").upper()
    if camera_type not in _VALID_CAMERA_TYPES:
        camera_type = "ENTRY"
    entry_sign = str(raw.get("two_way_entry_sign") or "down").lower()
    if entry_sign not in _VALID_ENTRY_SIGNS:
        entry_sign = "down"
    return {
        "id": cam_id,
        "name": str(raw.get("name") or "Camera").strip() or "Camera",
        "source": source,
        "camera_type": camera_type,
        "location": str(raw.get("location") or "Cổng vào"),
        "resolution": str(raw.get("resolution") or "1920x1080"),
        "fps_limit": _to_int(raw.get("fps_limit"), 25) or 25,
        "is_active": 1 if _to_int(raw.get("is_active"), 1) else 0,
        "parking_enabled": 1 if _to_int(raw.get("parking_enabled"), 0) else 0,
        "two_way_entry_sign": entry_sign,
        "last_heartbeat": raw.get("last_heartbeat"),
        "created_at": str(raw.get("created_at") or ""),
        "updated_at": str(raw.get("updated_at") or ""),
    }


def _read_config_json() -> List[Dict[str, Any]]:
    if not CONFIG_FILE.exists():
        return []
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return list(data.get("cameras", []))
        if isinstance(data, list):
            return data
    except Exception:
        pass
    return []


def _write_config_json(cameras: List[Dict[str, Any]]) -> None:
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(
        json.dumps({"cameras": cameras}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def load_saved_cameras() -> List[Dict[str, Any]]:
    """Return all configured cameras, merging MySQL and the local JSON mirror.

    MySQL wins for cameras present in both stores so an edit made on the
    surveillance page immediately reaches the live camera page. JSON-only
    entries are still returned for legacy/local cameras.
    """
    with _store_lock:
        local_cams = _read_config_json()

    db_cams: List[Dict[str, Any]] = []
    try:
        from src.database.repository import list_cameras

        db_cams = list_cameras()
    except Exception:
        pass

    merged: Dict[str, Dict[str, Any]] = {}
    db_sources: set[str] = set()

    for cam in db_cams:
        record = _normalize_record(cam)
        if not record["id"]:
            continue
        merged[record["id"]] = record
        if record["source"]:
            db_sources.add(record["source"])

    for cam in local_cams:
        record = _normalize_record(cam)
        if not record["id"]:
            continue

        existing = merged.get(record["id"])
        if existing is not None:
            # Database is authoritative; only fill metadata the DB does not have.
            for key in ("name", "source", "location", "resolution", "created_at", "updated_at"):
                if not existing.get(key) and record.get(key):
                    existing[key] = record[key]
            continue

        # Same physical stream already stored in MySQL under another id.
        if record["source"] and record["source"] in db_sources:
            continue

        merged[record["id"]] = record

    return list(merged.values())


def sync_camera_snapshot(
    camera_data: Dict[str, Any],
    *,
    persist_db: bool = False,
) -> Dict[str, Any]:
    """Write one camera to the JSON mirror (and optionally MySQL) and return it.

    The same id is reused when the source already exists, which prevents the two
    pages from creating duplicate records for one physical camera.
    """
    clean = dict(camera_data)
    source = normalize_stream_url(str(clean.get("source") or clean.get("rtsp_url") or "").strip())
    cam_id = str(clean.get("id") or "").strip()

    if not cam_id and source:
        for existing in load_saved_cameras():
            if normalize_stream_url(str(existing.get("source") or "")) == source:
                cam_id = str(existing.get("id") or "")
                break

    if not cam_id:
        cam_id = f"CAM-HTTP-{uuid.uuid4().hex[:8]}"

    with _store_lock:
        cams = _read_config_json()
        current = next(
            (c for c in cams if str(c.get("id") or "") == cam_id),
            None,
        )
        if current is None and source:
            current = next(
                (
                    c
                    for c in cams
                    if normalize_stream_url(str(c.get("source") or c.get("rtsp_url") or ""))
                    == source
                ),
                None,
            )

        merged_raw = {**(current or {}), **clean}
        merged_raw["id"] = cam_id
        merged_raw["source"] = source or str((current or {}).get("source") or "")
        record = _normalize_record(merged_raw)

        replaced = False
        for index, item in enumerate(cams):
            item_id = str(item.get("id") or "")
            item_source = normalize_stream_url(str(item.get("source") or item.get("rtsp_url") or ""))
            if item_id == cam_id or (record["source"] and item_source == record["source"]):
                cams[index] = record
                replaced = True
                break
        if not replaced:
            cams.append(record)
        _write_config_json(cams)

    if persist_db:
        try:
            from src.database.repository import upsert_camera

            upsert_camera(
                {
                    "id": record["id"],
                    "name": record["name"],
                    "camera_type": record["camera_type"],
                    "rtsp_url": record["source"],
                    "location": record["location"],
                    "resolution": record["resolution"],
                    "fps_limit": record["fps_limit"],
                    "is_active": record["is_active"],
                    "parking_enabled": record["parking_enabled"],
                    "two_way_entry_sign": record["two_way_entry_sign"],
                }
            )
        except Exception:
            pass

    return record


def save_camera(camera_data: Dict[str, Any]) -> Dict[str, Any]:
    """Persist a new or updated camera to the JSON mirror and MySQL."""
    clean = dict(camera_data)
    clean.setdefault("name", "Camera HTTP")
    clean.setdefault("camera_type", "ENTRY")
    clean.setdefault("location", "Cổng chính")
    clean.setdefault("resolution", "1920x1080")
    clean.setdefault("fps_limit", 25)
    return sync_camera_snapshot(clean, persist_db=True)


def remove_camera(camera_id: str) -> bool:
    """Delete camera by id from MySQL and the JSON mirror.

    Returns True when the camera existed in either store. JSON entries sharing
    the deleted camera's stream are removed too, so legacy duplicates cannot
    bring a deleted camera back on the next page load.
    """
    target_id = str(camera_id).strip()
    if not target_id:
        return False

    db_found = False
    db_source = ""
    try:
        from src.database.repository import delete_camera, get_camera

        db_camera = get_camera(target_id)
        if db_camera:
            db_found = True
            db_source = normalize_stream_url(
                str(db_camera.get("rtsp_url") or db_camera.get("source") or "")
            )
        delete_camera(target_id)
    except Exception:
        pass

    removed_json = False
    with _store_lock:
        cams = _read_config_json()
        target_source = db_source
        if not target_source:
            for item in cams:
                if str(item.get("id") or "") == target_id:
                    target_source = normalize_stream_url(
                        str(item.get("source") or item.get("rtsp_url") or "")
                    )
                    break

        new_cams = []
        for item in cams:
            item_id = str(item.get("id") or "")
            item_source = normalize_stream_url(str(item.get("source") or item.get("rtsp_url") or ""))
            if item_id == target_id or (target_source and item_source == target_source):
                removed_json = True
                continue
            new_cams.append(item)

        if removed_json:
            _write_config_json(new_cams)

    return db_found or removed_json
