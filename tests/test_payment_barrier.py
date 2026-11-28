"""Kiểm thử thanh toán & barie (P2-2)."""

import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from config import settings
from src.auth.jwt import create_access_token
from src.database import connection as db
from src.database import repository as repo
from src.utils import settings_store


@pytest.fixture
def context(monkeypatch, tmp_path):
    database = f"alpr_pay_{uuid.uuid4().hex[:12]}"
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


def test_barrier_device_crud(context):
    # Tạo barrier
    resp = context.post("/api/v1/payment/barriers", json={
        "name": "Barie Cổng Ra 1",
        "device_type": "MOCK",
        "gate_name": "Cổng Ra Làn 1",
        "camera_id": "CAM-OUT-01",
    })
    assert resp.status_code in (200, 201), resp.text
    barrier = resp.json()
    assert barrier["name"] == "Barie Cổng Ra 1"
    assert barrier["device_type"] == "MOCK"
    barrier_id = barrier["id"]

    # Lấy danh sách
    resp = context.get("/api/v1/payment/barriers")
    assert resp.status_code == 200
    assert any(b["id"] == barrier_id for b in resp.json())

    # Lấy chi tiết
    resp = context.get(f"/api/v1/payment/barriers/{barrier_id}")
    assert resp.status_code == 200
    assert resp.json()["id"] == barrier_id

    # Cập nhật
    resp = context.patch(f"/api/v1/payment/barriers/{barrier_id}", json={"name": "Barie Cổng Ra 1 - Updated"})
    assert resp.status_code == 200
    assert resp.json()["name"] == "Barie Cổng Ra 1 - Updated"

    # Xóa
    resp = context.delete(f"/api/v1/payment/barriers/{barrier_id}")
    assert resp.status_code == 204
    resp = context.get(f"/api/v1/payment/barriers/{barrier_id}")
    assert resp.status_code == 404


def test_barrier_open_close_status(context):
    # Tạo barrier MOCK
    resp = context.post("/api/v1/payment/barriers", json={
        "name": "Barie Test",
        "device_type": "MOCK",
        "gate_name": "Cổng Test",
    })
    assert resp.status_code in (200, 201)
    barrier_id = resp.json()["id"]

    # Mở barie
    resp = context.post(f"/api/v1/payment/barriers/{barrier_id}/open", params={"session_id": "sess-1"})
    assert resp.status_code == 200, resp.text
    result = resp.json()
    assert result["success"] is True
    assert result["is_open"] is True

    # Kiểm tra trạng thái
    resp = context.get(f"/api/v1/payment/barriers/{barrier_id}/status")
    assert resp.status_code == 200
    status = resp.json()
    assert status["is_open"] is True

    # Đóng barie
    resp = context.post(f"/api/v1/payment/barriers/{barrier_id}/close", params={"session_id": "sess-1"})
    assert resp.status_code == 200, resp.text
    result = resp.json()
    assert result["success"] is True
    assert result["is_open"] is False

    # Kiểm tra sự kiện
    resp = context.get(f"/api/v1/payment/barriers/{barrier_id}/events")
    assert resp.status_code == 200
    events = resp.json()
    assert len(events) >= 2
    assert any(e["action"] == "OPEN" for e in events)
    assert any(e["action"] == "CLOSE" for e in events)


def test_payment_method_crud(context):
    # Tạo payment method
    resp = context.post("/api/v1/payment/methods", json={
        "name": "Tiền mặt",
        "method_type": "CASH",
    })
    assert resp.status_code in (200, 201), resp.text
    method = resp.json()
    assert method["name"] == "Tiền mặt"
    assert method["method_type"] == "CASH"
    method_id = method["id"]

    # Lấy danh sách
    resp = context.get("/api/v1/payment/methods")
    assert resp.status_code == 200
    assert any(m["id"] == method_id for m in resp.json())


def test_payment_process_cash(context):
    # Tạo phương thức CASH
    resp = context.post("/api/v1/payment/methods", json={
        "name": "Tiền mặt",
        "method_type": "CASH",
    })
    assert resp.status_code in (200, 201)
    method_id = resp.json()["id"]

    # Tạo barrier
    resp = context.post("/api/v1/payment/barriers", json={
        "name": "Barie Test",
        "device_type": "MOCK",
    })
    assert resp.status_code in (200, 201)
    barrier_id = resp.json()["id"]

    # Tạo phiên xe (mock)
    from src.database.repository import check_in_vehicle
    session = check_in_vehicle(
        plate_number="51F99999",
        entry_snapshot_url="/static/test/entry.jpg",
        vehicle_type="car",
        confidence=0.95,
    )
    session_id = session["id"]

    # Thanh toán tiền mặt
    resp = context.post("/api/v1/payment/pay", json={
        "session_id": session_id,
        "amount_vnd": 25000,
        "method_id": method_id,
        "barrier_id": barrier_id,
        "plate_number": "51F99999",
    })
    assert resp.status_code == 200, resp.text
    result = resp.json()
    assert result["success"] is True
    assert result["transaction_id"] is not None
    assert result["amount_vnd"] == 25000

    # Kiểm tra transaction
    resp = context.get(f"/api/v1/payment/transactions?session_id={session_id}")
    assert resp.status_code == 200
    txns = resp.json()
    assert len(txns) == 1
    assert txns[0]["status"] == "COMPLETED"
    assert txns[0]["amount_vnd"] == 25000

    # Kiểm tra session đã hoàn thành
    from src.database.repository import get_parking_session
    session = get_parking_session(session_id)
    assert session["status"] == "COMPLETED"


def test_payment_qr_mock(context):
    # Tạo phương thức QR_CODE
    resp = context.post("/api/v1/payment/methods", json={
        "name": "VNPay QR",
        "method_type": "QR_CODE",
    })
    assert resp.status_code in (200, 201)
    method_id = resp.json()["id"]

    # Tạo barrier
    resp = context.post("/api/v1/payment/barriers", json={
        "name": "Barie Test",
        "device_type": "MOCK",
    })
    assert resp.status_code in (200, 201)
    barrier_id = resp.json()["id"]

    # Tạo phiên xe
    from src.database.repository import check_in_vehicle
    session = check_in_vehicle(
        plate_number="51F88888",
        entry_snapshot_url="/static/test/entry.jpg",
        vehicle_type="car",
        confidence=0.95,
    )
    session_id = session["id"]

    # Thanh toán QR
    resp = context.post("/api/v1/payment/pay", json={
        "session_id": session_id,
        "amount_vnd": 30000,
        "method_id": method_id,
        "barrier_id": barrier_id,
        "plate_number": "51F88888",
    })
    assert resp.status_code == 200, resp.text
    result = resp.json()
    assert result["success"] is True
    assert result["external_ref"] is not None
    assert result["external_ref"].startswith("QR-")


def test_reconcile_payments(context):
    # Tạo phương thức CASH
    resp = context.post("/api/v1/payment/methods", json={
        "name": "Tiền mặt",
        "method_type": "CASH",
    })
    assert resp.status_code in (200, 201)
    method_id = resp.json()["id"]

    # Tạo barrier
    resp = context.post("/api/v1/payment/barriers", json={
        "name": "Barie Test",
        "device_type": "MOCK",
    })
    assert resp.status_code in (200, 201)
    barrier_id = resp.json()["id"]

    # Tạo 2 phiên xe và thanh toán (check-in + check-out để tính phí, rồi payment)
    from src.database.repository import check_in_vehicle, check_out_vehicle, list_parking_sessions, upsert_parking_session
    from src.payment.service import process_payment
    from src.payment.models import PaymentRequest
    from datetime import datetime, timedelta

    for plate, fee in [("51F11111", 25000), ("51F22222", 30000)]:
        session = check_in_vehicle(
            plate_number=plate,
            entry_snapshot_url="/static/test/entry.jpg",
            vehicle_type="car",
            confidence=0.95,
        )
        session_id = session["id"]

        # Check-out để tính phí
        session = check_out_vehicle(
            plate_number=plate,
            exit_snapshot_url="/static/test/exit.jpg",
            session_id=session_id,
            exit_camera_id="CAM-OUT-01",
            exit_gate_name="Cổng Ra Làn 1",
        )

        # Ghi đè phí để test (vì check-out ngay lập tức sẽ trong grace period)
        session["fee_vnd"] = fee
        session["parking_fee"] = fee
        upsert_parking_session(session)

        # Thanh toán - process_payment sẽ cập nhật session status
        import asyncio
        asyncio.run(process_payment(PaymentRequest(
            session_id=session_id,
            amount_vnd=fee,
            method_id=method_id,
            barrier_id=barrier_id,
            plate_number=plate,
        )))

    # Đối soát - dùng khoảng ngày rộng hơn (local time matches DB storage)
    from datetime import datetime
    today = datetime.now().strftime("%Y-%m-%d")
    start = datetime.now().replace(day=1).strftime("%Y-%m-%d")  # First day of month
    
    resp = context.post("/api/v1/payment/reconcile", json={
        "start_date": start,
        "end_date": today,
    })
    assert resp.status_code == 200, resp.text
    result = resp.json()
    assert result["total_sessions"] >= 2
    assert result["total_expected_vnd"] >= 55000
    assert result["total_paid_vnd"] >= 55000
    assert result["difference_vnd"] == 0