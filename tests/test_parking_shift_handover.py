"""Kiểm thử báo cáo ca và bàn giao ca bãi xe (P1-3)."""

import uuid
from datetime import datetime, timedelta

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
    database = f"alpr_shift_{uuid.uuid4().hex[:12]}"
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


def _seed_shift_data() -> dict:
    """Tạo 2 lượt đã ra (1 cư dân miễn phí, 1 khách thu 25.000đ) và 1 lượt còn mở."""
    repo.upsert_resident_vehicle({
        "plate_number": "51F88234",
        "owner_name": "Cư dân ca trực",
        "apartment_number": "TEST-101",
        "vehicle_type": "car",
        "status": "ACTIVE",
    })

    resident = repo.check_in_vehicle(
        plate_number="51F88234",
        entry_snapshot_url="/static/parking/resident_entry.jpg",
        entry_gate_name="Cổng Vào Làn 1",
        vehicle_type="car",
    )
    repo.check_out_vehicle(
        plate_number="51F88234",
        exit_snapshot_url="/static/parking/resident_exit.jpg",
        exit_gate_name="Cổng Ra Làn 1",
        session_id=resident["id"],
    )

    guest = repo.check_in_vehicle(
        plate_number="30F99988",
        entry_snapshot_url="/static/parking/guest_entry.jpg",
        entry_gate_name="Cổng Vào Làn 1",
        vehicle_type="car",
    )
    repo.check_out_vehicle(
        plate_number="30F99988",
        exit_snapshot_url="/static/parking/guest_exit.jpg",
        exit_gate_name="Cổng Ra Làn 1",
        session_id=guest["id"],
    )
    with db.connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "UPDATE `parking_sessions` SET `parking_fee` = %s WHERE `id` = %s",
                (25000, guest["id"]),
            )

    still_open = repo.check_in_vehicle(
        plate_number="29A56789",
        entry_snapshot_url="/static/parking/open_entry.jpg",
        entry_gate_name="Cổng Vào Làn 1",
        vehicle_type="car",
    )
    return {"resident": resident, "guest": guest, "open": still_open}


def _window() -> tuple[str, str]:
    now = datetime.now()
    return (
        (now - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S"),
        (now + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S"),
    )


def test_shift_report_counts_revenue_and_open_sessions(context):
    client = context
    _seed_shift_data()
    client.post("/api/v1/parking/exceptions", json={
        "exception_type": "LOST_TICKET",
        "plate_number": "29A56789",
        "plate_display": "29A-567.89",
        "direction": "EXIT",
    })

    started_at, ended_at = _window()
    resp = client.get("/api/v1/parking/shifts/report", params={
        "started_at": started_at,
        "ended_at": ended_at,
    })
    assert resp.status_code == 200, resp.text
    report = resp.json()

    assert report["window"] == {"started_at": started_at, "ended_at": ended_at}
    assert report["entries"]["count"] == 3
    assert report["entries"]["resident"] == 1
    assert report["entries"]["guest"] == 2
    assert report["entries"]["by_gate"] == [{"gate_name": "Cổng Vào Làn 1", "count": 3}]

    assert report["exits"]["count"] == 2
    assert report["exits"]["resident"] == 1
    assert report["exits"]["guest"] == 1
    assert report["exits"]["by_gate"] == [{"gate_name": "Cổng Ra Làn 1", "count": 2}]

    assert report["revenue"]["paid_vnd"] == 25000
    assert report["revenue"]["paid_count"] == 1
    assert report["revenue"]["free_resident_count"] == 1
    assert report["revenue"]["unpaid_count"] == 0
    assert report["revenue"]["plate_mismatch_count"] == 0

    assert report["open_count"] == 1
    assert report["open_sessions"][0]["plate_number"] == "29A56789"
    assert report["exceptions"]["pending"] == 1


def test_shift_handover_snapshot_and_history(context):
    client = context
    _seed_shift_data()
    started_at, ended_at = _window()

    resp = client.post("/api/v1/parking/shifts/handover", json={
        "shift_name": "Ca sáng 06:00-14:00",
        "started_at": started_at,
        "ended_at": ended_at,
        "opened_by": "Bảo vệ A",
        "closed_by": "Bảo vệ B",
        "notes": "Không chênh lệch",
    })
    assert resp.status_code == 200, resp.text
    shift = resp.json()
    assert shift["id"].startswith("SHIFT-")
    assert shift["shift_name"] == "Ca sáng 06:00-14:00"
    assert shift["closed_by"] == "Bảo vệ B"
    assert shift["report"]["entries"]["count"] == 3
    assert shift["report"]["revenue"]["paid_vnd"] == 25000
    assert shift["report"]["open_count"] == 1

    resp = client.get("/api/v1/parking/shifts")
    assert resp.status_code == 200
    history = resp.json()
    assert len(history) == 1
    assert history[0]["id"] == shift["id"]

    resp = client.get(f"/api/v1/parking/shifts/{shift['id']}")
    assert resp.status_code == 200
    assert resp.json()["report"]["exits"]["count"] == 2

    assert client.get("/api/v1/parking/shifts/UNKNOWN").status_code == 404


def test_shift_report_export_csv(context):
    client = context
    _seed_shift_data()
    started_at, ended_at = _window()

    resp = client.get("/api/v1/parking/shifts/report/export", params={
        "started_at": started_at,
        "ended_at": ended_at,
    })
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("text/csv")
    assert "attachment; filename=" in resp.headers["content-disposition"]

    body = resp.text.lstrip("\ufeff")
    assert "BÁO CÁO BÀN GIAO CA BÃI XE" in body
    assert "Doanh thu đã thu (VNĐ),25000" in body
    assert "Lượt vào,3" in body
    assert "Cổng Vào Làn 1,3" in body
    assert "29A-567.89" in body


def test_shift_report_rejects_reversed_window(context):
    client = context
    resp = client.get("/api/v1/parking/shifts/report", params={
        "started_at": "2026-11-28 14:00:00",
        "ended_at": "2026-11-28 06:00:00",
    })
    assert resp.status_code == 422
