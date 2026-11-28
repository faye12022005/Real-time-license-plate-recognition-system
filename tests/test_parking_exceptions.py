"""Kiểm thử hàng chờ xử lý ngoại lệ bãi xe (Parking Exception Queue)."""

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient
from src.auth.jwt import create_access_token
from src.database import connection as db

from api.app import create_app
from config import settings
from src.database import repository as repo
from src.utils import settings_store


@pytest.fixture
def context(monkeypatch, tmp_path):
    database = f"alpr_exc_{uuid.uuid4().hex[:12]}"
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
    monkeypatch.setattr(settings_store, "BACKUP_DIR", tmp_path / "backups")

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


def test_create_list_get_resolve_delete_exception(context):
    client = context

    # 1. Tạo ngoại lệ mới
    resp = client.post("/api/v1/parking/exceptions", json={
        "exception_type": "EXIT_WITHOUT_ENTRY",
        "plate_number": "51F12345",
        "plate_display": "51F-123.45",
        "direction": "EXIT",
        "gate_name": "Cổng Ra Làn 1",
        "camera_id": "CAM-OUT-01",
        "original_image_url": "/static/parking/2026-01-01/EXIT_51F12345_full.jpg",
    })
    assert resp.status_code == 200, resp.text
    exc = resp.json()
    assert exc["id"]
    assert exc["exception_type"] == "EXIT_WITHOUT_ENTRY"
    assert exc["status"] == "PENDING"
    exception_id = exc["id"]

    # 2. Lấy danh sách ngoại lệ (có ít nhất 1 bản ghi PENDING)
    resp = client.get("/api/v1/parking/exceptions?status=PENDING")
    assert resp.status_code == 200
    pending = resp.json()
    assert any(e["id"] == exception_id for e in pending)

    # 3. Lấy chi tiết ngoại lệ
    resp = client.get(f"/api/v1/parking/exceptions/{exception_id}")
    assert resp.status_code == 200
    detail = resp.json()
    assert detail["id"] == exception_id
    assert detail["plate_number"] == "51F12345"

    # 4. Thống kê ngoại lệ
    resp = client.get("/api/v1/parking/exceptions/stats")
    assert resp.status_code == 200
    stats = resp.json()
    assert stats["PENDING"] >= 1
    assert stats["total"] >= 1

    # 5. Giải quyết ngoại lệ (sửa biển số)
    resp = client.put(f"/api/v1/parking/exceptions/{exception_id}/resolve", json={
        "corrected_plate_number": "51F12346",
        "correction_reason": "Biển số bị che phần đuôi, sửa từ ghi lại video",
        "resolved_by": "Nguyen Van A",
        "status": "RESOLVED",
    })
    assert resp.status_code == 200, resp.text
    resolved = resp.json()
    assert resolved["status"] == "RESOLVED"
    assert resolved["corrected_plate_number"] == "51F12346"
    assert resolved["corrected_plate_display"] == "51F-123.46"
    assert resolved["resolved_by"] == "Nguyen Van A"
    assert resolved["resolved_at"] is not None

    # 6. Xóa ngoại lệ đã từ chối
    resp = client.post("/api/v1/parking/exceptions", json={
        "exception_type": "LOST_TICKET",
        "plate_number": "30A99999",
        "plate_display": "30A-999.99",
        "direction": "EXIT",
        "gate_name": "Cổng Ra Làn 2",
        "camera_id": "CAM-OUT-02",
        "created_by": "system_ai",
    })
    assert resp.status_code == 200
    exc2 = resp.json()
    exc2_id = exc2["id"]

    resp = client.delete(f"/api/v1/parking/exceptions/{exc2_id}")
    assert resp.status_code == 200
    assert resp.json()["deleted"] is True

    # 7. Xóa ngoại lệ không tồn tại → 404
    resp = client.delete("/api/v1/parking/exceptions/NONEXISTENT-ID")
    assert resp.status_code == 404

    # 8. Giải quyết ngoại lệ không tồn tại → 404
    resp = client.put("/api/v1/parking/exceptions/NONEXISTENT-ID/resolve", json={
        "correction_reason": "test",
        "resolved_by": "tester",
    })
    assert resp.status_code == 404


def test_exception_kpis_empty(context):
    client = context
    resp = client.get("/api/v1/parking/exceptions/stats")
    assert resp.status_code == 200
    stats = resp.json()
    assert stats == {"PENDING": 0, "RESOLVED": 0, "REJECTED": 0, "total": 0}


def test_record_camera_event_creates_unmatched_exit_exception(context):
    """Kiểm tra record_camera_parking_event tự động tạo exception khi EXIT không khớp session."""
    from src.database.repository import (
        upsert_camera,
        check_in_vehicle,
        record_camera_parking_event,
    )
    from src.models import PlateRecord
    from datetime import datetime, timedelta

    # Tạo camera ENTRY và EXIT
    upsert_camera({
        "id": "CAM-IN-TEST", "name": "Cổng Vào Test",
        "camera_type": "ENTRY", "rtsp_url": "0",
        "parking_enabled": 1, "is_active": 1,
    })
    upsert_camera({
        "id": "CAM-OUT-TEST", "name": "Cổng Ra Test",
        "camera_type": "EXIT", "rtsp_url": "1",
        "parking_enabled": 1, "is_active": 1,
    })

    # Check-in xe (tạo session PARKED)
    now = datetime.now(timezone.utc)
    session = check_in_vehicle(
        plate_number="51F88234",
        entry_snapshot_url="/static/parking/test_entry.jpg",
        entry_plate_crop_url="/static/parking/test_entry_crop.jpg",
        entry_camera_id="CAM-IN-TEST",
        entry_gate_name="Cổng Vào Test",
        vehicle_type="car",
        confidence=0.98,
        notes="Test",
    )
    assert session["status"] == "PARKED"

    # Ghi nhận sự kiện EXIT với biển KHÔNG khớp bất kỳ session nào đang mở
    exit_record = PlateRecord(
        id="rec-exit-test",
        job_id="job-test",
        job_filename="test_camera",
        track_id=1,
        plate_number="99X99999",  # Biển khác hoàn toàn
        plate_display="99X-999.99",
        province="Test",
        plate_type="white",
        vehicle_type="car",
        confidence_score=0.95,
        quality_score=0.9,
        crop_image_url="/static/parking/test_exit_crop.jpg",
        pts_ms=5000,
        video_time_str="00:05",
        timestamp=now.isoformat(),
    )
    camera = {"id": "CAM-OUT-TEST", "name": "Cổng Ra Test", "camera_type": "EXIT"}
    record_camera_parking_event(exit_record, camera, "recording-test", "/static/parking/test_exit_full.jpg")

    # Kiểm tra exception đã được tạo tự động
    resp = context.get("/api/v1/parking/exceptions?exception_type=EXIT_WITHOUT_ENTRY")
    assert resp.status_code == 200
    exceptions = resp.json()
    assert any(e["plate_number"] == "99X99999" and e["status"] == "PENDING" for e in exceptions)


def test_unreadable_plate_creates_exception(context, monkeypatch, tmp_path):
    """Khi AI không đọc được biển, lượt xe phải vào hàng chờ UNREADABLE_PLATE kèm ảnh."""
    from api.routes import parking
    from src.pipeline import camera_connector

    monkeypatch.setattr(camera_connector, "PARKING_DIR", tmp_path / "parking")
    monkeypatch.setattr(
        parking.connector,
        "capture_frame_from_camera",
        lambda _: np.zeros((200, 320, 3), dtype=np.uint8),
    )
    monkeypatch.setattr(
        parking.connector,
        "detector",
        SimpleNamespace(predict=lambda _: []),
    )
    monkeypatch.setattr(
        parking.connector,
        "ocr",
        SimpleNamespace(read=lambda _: None),
    )

    resp = context.post("/api/v1/parking/check-in", json={
        "camera_id": "CAM-IN-UNREADABLE",
        "plate_number": None,
        "vehicle_type": "motorcycle",
    })
    assert resp.status_code == 422, resp.text
    assert "Không nhận diện được biển số" in resp.json()["detail"]

    resp = context.get("/api/v1/parking/exceptions?exception_type=UNREADABLE_PLATE")
    assert resp.status_code == 200
    exceptions = resp.json()
    assert len(exceptions) == 1
    exc = exceptions[0]
    assert exc["status"] == "PENDING"
    assert exc["direction"] == "ENTRY"
    assert exc["camera_id"] == "CAM-IN-UNREADABLE"
    assert exc["created_by"] == "system_ai"
    assert exc["original_image_url"].startswith("/static/parking/")