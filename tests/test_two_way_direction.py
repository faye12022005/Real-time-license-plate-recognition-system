"""Kiểm thử xác định chiều xe ở cổng hai chiều bằng quỹ đạo (P1-2)."""

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from src.auth.jwt import create_access_token
from src.database import connection as db

from api.app import create_app
from api.parking_lane import register_lane_observations, resolve_two_way_direction
from config import settings
from src.database import repository as repo
from src.models import PlateRecord
from src.utils import settings_store


@pytest.fixture
def context(monkeypatch, tmp_path):
    database = f"alpr_twoway_{uuid.uuid4().hex[:12]}"
    db.init_db(database)
    monkeypatch.setattr(db, "MYSQL_DATABASE", database)
    monkeypatch.setattr(repo.default_repo, "database", database)
    for name in ("UPLOAD_DIR", "OUTPUT_DIR", "CAPTURES_DIR", "PARKING_DIR", "SAMPLES_DIR"):
        folder = tmp_path / name
        folder.mkdir()
        monkeypatch.setattr(settings, name, folder)
        if hasattr(settings_store, name):
            monkeypatch.setattr(settings_store, name, folder)
    monkeypatch.setattr(settings_store, "SETTINGS_FILE", tmp_path / "settings.json")

    # Create test admin user and token
    user_id = f"USR-TEST-{uuid.uuid4().hex[:8]}"
    conn = db._connect(None)
    try:
        with conn.cursor() as cursor:
            cursor.execute(f"USE `{database}`")
            cursor.execute(
                """
                INSERT INTO `users` (id, username, email, full_name, password_hash, role, is_active, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    user_id,
                    "testadmin",
                    "test@example.com",
                    "Test Admin",
                    "$2b$12$test.hash.for.dev.only",
                    "ADMIN",
                    1,
                    "2026-01-01T00:00:00",
                    "2026-01-01T00:00:00",
                ),
            )
            conn.commit()
    finally:
        conn.close()

    token = create_access_token(
        data={"sub": user_id, "username": "testadmin", "role": "ADMIN"}
    )

    with TestClient(create_app()) as client:
        client.headers.update({"Authorization": f"Bearer {token}"})
        yield client

    conn = db._connect(None)
    try:
        with conn.cursor() as cursor:
            cursor.execute(f"DROP DATABASE `{database}`")
    finally:
        conn.close()


def _record(plate: str, dy: float, dx: float = 0.0, record_id: str | None = None) -> PlateRecord:
    return PlateRecord(
        id=record_id or f"rec-{uuid.uuid4().hex[:10]}",
        job_id="job-twoway",
        job_filename="two_way.mp4",
        track_id=1,
        plate_number=plate,
        plate_display=plate,
        province="Test",
        plate_type="white",
        confidence_score=0.95,
        quality_score=0.9,
        crop_image_url="/static/parking/twoway_crop.jpg",
        pts_ms=1000,
        video_time_str="00:01",
        timestamp=datetime.now(timezone.utc).isoformat(),
        motion_dx=dx,
        motion_dy=dy,
    )


def test_resolve_direction_from_trajectory():
    assert resolve_two_way_direction(SimpleNamespace(motion_dx=0, motion_dy=120), "down") == "ENTRY"
    assert resolve_two_way_direction(SimpleNamespace(motion_dx=0, motion_dy=-120), "down") == "EXIT"
    assert resolve_two_way_direction(SimpleNamespace(motion_dx=0, motion_dy=-120), "up") == "ENTRY"
    assert resolve_two_way_direction(SimpleNamespace(motion_dx=0, motion_dy=120), "up") == "EXIT"
    # Xe dừng / quay đầu: quãng đường quá ngắn thì không đoán chiều.
    assert resolve_two_way_direction(SimpleNamespace(motion_dx=4, motion_dy=6), "down") is None
    # Chuyển động lệch trục cấu hình cũng không đoán.
    assert resolve_two_way_direction(SimpleNamespace(motion_dx=120, motion_dy=0), "down") is None
    assert resolve_two_way_direction(SimpleNamespace(motion_dx=120, motion_dy=0), "right") == "ENTRY"


def test_two_way_lane_entry_then_exit_creates_single_session(context):
    lane = {
        "id": "CAM-TWO-01",
        "name": "Cổng dùng chung",
        "camera_type": "TWO_WAY",
        "two_way_entry_sign": "down",
        "rtsp_url": "rtsp://two-way/gate",
    }

    register_lane_observations(lane, "recording-1", [_record("51F88234", dy=140)])
    sessions = context.get("/api/v1/parking/sessions?plate=51F88234").json()
    assert len(sessions) == 1
    assert sessions[0]["status"] == "PARKED"
    session_id = sessions[0]["id"]

    # Nhận diện lặp cùng chiều vào không tạo thêm phiên.
    register_lane_observations(lane, "recording-1", [_record("51F88234", dy=120)])
    sessions = context.get("/api/v1/parking/sessions?plate=51F88234").json()
    assert len(sessions) == 1

    register_lane_observations(lane, "recording-1", [_record("51F88234", dy=-150)])
    detail = context.get(f"/api/v1/parking/sessions/{session_id}").json()
    assert detail["exit_plate_number"] == "51F88234"
    assert detail["exit_detected_at"] is not None
    assert detail["status"] == "PARKED"  # chờ bảo vệ xác nhận thu phí

    resp = context.post(f"/api/v1/parking/sessions/{session_id}/confirm-exit", json={
        "record_id": detail["exit_record_id"],
        "payment_confirmed": True,
    })
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "COMPLETED"


def test_two_way_unknown_direction_goes_to_exception_queue(context):
    lane = {
        "id": "CAM-TWO-02",
        "name": "Cổng dùng chung 2",
        "camera_type": "TWO_WAY",
        "two_way_entry_sign": "down",
        "rtsp_url": "rtsp://two-way/gate-2",
    }

    register_lane_observations(lane, "recording-2", [_record("30F99988", dx=3, dy=4)])

    exceptions = context.get("/api/v1/parking/exceptions?exception_type=DIRECTION_UNKNOWN").json()
    assert len(exceptions) == 1
    exc = exceptions[0]
    assert exc["plate_number"] == "30F99988"
    assert exc["direction"] == "UNKNOWN"
    assert exc["camera_id"] == "CAM-TWO-02"
    assert exc["created_by"] == "system_ai"
    assert context.get("/api/v1/parking/sessions?plate=30F99988").json() == []


def test_two_way_camera_configuration_is_persisted(context):
    resp = context.post("/api/v1/parking/cameras", json={
        "id": "CAM-TWO-03",
        "name": "Cổng hai chiều",
        "camera_type": "TWO_WAY",
        "rtsp_url": "rtsp://two-way/gate-3",
        "parking_enabled": True,
        "two_way_entry_sign": "up",
    })
    assert resp.status_code == 200, resp.text
    camera = resp.json()
    assert camera["camera_type"] == "TWO_WAY"
    assert camera["two_way_entry_sign"] == "up"
    assert camera["parking_enabled"] == 1

    resp = context.post("/api/v1/parking/cameras", json={
        "id": "CAM-TWO-04",
        "name": "Cổng sai hướng",
        "camera_type": "TWO_WAY",
        "rtsp_url": "rtsp://two-way/gate-4",
        "parking_enabled": True,
        "two_way_entry_sign": "diagonal",
    })
    assert resp.status_code == 422


@pytest.mark.parametrize("confidence", [0.31, 0.69797, 0.75989])
def test_low_confidence_observation_creates_entry_and_exit(context, monkeypatch, confidence):
    events = []
    monkeypatch.setattr(repo, "notify_realtime", lambda event, data=None: events.append((event, data)))
    record = _record("51F88234", dy=140)
    record.confidence_score = confidence
    lane = {"id": "CAM-LOW", "name": "Gate", "camera_type": "ENTRY"}
    register_lane_observations(lane, "recording-low", [record])
    sessions = context.get("/api/v1/parking/sessions?plate=51F88234").json()
    assert len(sessions) == 1
    exit_record = _record("51F88234", dy=-140)
    exit_record.confidence_score = confidence
    register_lane_observations({**lane, "camera_type": "EXIT"}, "recording-low", [exit_record])
    detail = context.get(f"/api/v1/parking/sessions/{sessions[0]['id']}").json()
    assert detail["exit_detected_at"] is not None
    assert not [event for event, _ in events if event == "barrier_open"]

def test_live_camera_records_reach_parking_sessions(context, monkeypatch):
    """Một record từ camera đang chạy phải đi qua lane DB tới phiên gửi xe."""
    from api.camera_manager import CameraSession, CameraStartOptions

    events: list[str] = []
    monkeypatch.setattr(repo, "notify_realtime", lambda event, data=None: events.append(event))

    resp = context.post("/api/v1/parking/cameras", json={
        "id": "CAM-LIVE-01",
        "name": "Cổng live",
        "camera_type": "TWO_WAY",
        "rtsp_url": "rtsp://two-way/live",
        "parking_enabled": True,
        "two_way_entry_sign": "down",
    })
    assert resp.status_code == 200, resp.text

    session = CameraSession(CameraStartOptions(source="rtsp://two-way/live"))
    session._on_records([_record("51F88234", dy=140)])

    sessions = context.get("/api/v1/parking/sessions?plate=51F88234").json()
    assert len(sessions) == 1
    assert sessions[0]["status"] == "PARKED"
    assert sessions[0]["entry_camera_id"] == "CAM-LIVE-01"
    assert "parking_check_in" in events

    session._on_records([_record("51F88234", dy=-150)])
    detail = context.get(f"/api/v1/parking/sessions/{sessions[0]['id']}").json()
    assert detail["exit_detected_at"] is not None
    assert detail["exit_camera_id"] == "CAM-LIVE-01"
    assert "parking_exit_detected" in events
