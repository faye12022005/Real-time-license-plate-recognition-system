"""Replay bộ dữ liệu kiểm thử bãi xe (P1-4) qua API mà không cần AI.

Bộ dữ liệu nằm tại data/sample_videos/test_dataset (sinh bởi
scripts/generate_test_dataset.py). Test này dùng manifest để chạy lại
đúng kịch bản vào/ra, đối chiếu phí và mở bằng chứng, nhờ đó không phải
quay lại video mỗi lần kiểm thử.
"""

import json
import uuid
from pathlib import Path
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

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATASET_DIR = PROJECT_ROOT / "data" / "sample_videos" / "test_dataset"
MANIFEST_PATH = DATASET_DIR / "manifest.json"


@pytest.fixture
def context(monkeypatch, tmp_path):
    database = f"alpr_dataset_{uuid.uuid4().hex[:12]}"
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


@pytest.fixture(scope="module")
def manifest():
    if not MANIFEST_PATH.exists():
        pytest.skip("Chưa có bộ dữ liệu kiểm thử; chạy scripts/generate_test_dataset.py trước.")
    data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assert data["videos"], "Manifest không có video nào"
    return data


def _scenario(manifest: dict, name: str) -> dict:
    for video in manifest["videos"]:
        if video["scenario"] == name:
            return video
    raise AssertionError(f"Manifest thiếu kịch bản {name}")


def _patch_connector(monkeypatch):
    """Cho connector dùng biển thủ công thay vì chạy YOLO/OCR thật."""
    from api.routes import parking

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


def _seed_cameras(client):
    for camera_id, name, camera_type, source in (
        ("CAM-IN-01", "Cổng Vào Làn 1", "ENTRY", "rtsp://dataset/gate-in"),
        ("CAM-OUT-01", "Cổng Ra Làn 1", "EXIT", "rtsp://dataset/gate-out"),
    ):
        resp = client.post("/api/v1/parking/cameras", json={
            "id": camera_id,
            "name": name,
            "camera_type": camera_type,
            "rtsp_url": source,
            "parking_enabled": True,
        })
        assert resp.status_code == 200, resp.text


def test_manifest_has_complete_pairs_and_evidence_files(manifest):
    """Bộ dữ liệu phải đủ cặp vào/ra, kịch bản lỗi và file video thật."""
    scenarios = {video["scenario"]: video for video in manifest["videos"]}

    for entry, exit_ in (
        ("resident_entry", "resident_exit"),
        ("guest_entry", "guest_exit"),
        ("plate_mismatch_entry", "plate_mismatch_exit"),
    ):
        assert scenarios[entry]["pair"] == scenarios[exit_]["pair"]
        assert scenarios[entry]["plate"] != scenarios[exit_]["plate"] or entry != "plate_mismatch_entry"

    assert scenarios["plate_mismatch_entry"]["plate"] == "61A88888"
    assert scenarios["plate_mismatch_exit"]["plate"] == "61A88889"
    assert scenarios["exit_without_entry"]["exception_type"] == "EXIT_WITHOUT_ENTRY"
    assert scenarios["hard_to_read_plate"]["exception_type"] == "UNREADABLE_PLATE"
    assert scenarios["duplicate_recognition"]["repeat"] == 2

    for video in manifest["videos"]:
        path = DATASET_DIR / video["file"]
        assert path.exists(), f"Thiếu video {path}"
        assert path.stat().st_size > 0


def test_replay_entry_exit_pairs_with_fee_and_evidence(context, manifest, monkeypatch):
    """Chạy lại các cặp video vào/ra: tạo phiên, đối chiếu phí, giữ ảnh bằng chứng."""
    client = context
    _patch_connector(monkeypatch)
    _seed_cameras(client)

    resident = _scenario(manifest, "resident_entry")
    resp = client.post("/api/v1/parking/residents", json={
        "plate_number": resident["plate"],
        "owner_name": resident["resident"]["owner_name"],
        "apartment_number": resident["resident"]["apartment_number"],
        "vehicle_type": "car",
    })
    assert resp.status_code == 200, resp.text

    sessions_by_pair: dict[str, dict] = {}

    for video in manifest["videos"]:
        pair = video.get("pair")
        if not pair:
            continue

        if video["direction"] == "ENTRY":
            resp = client.post("/api/v1/parking/check-in", json={
                "camera_id": video["camera"],
                "plate_number": video["plate"],
                "vehicle_type": "car",
                "notes": f"dataset:{video['scenario']}",
            })
            assert resp.status_code == 200, resp.text
            session = resp.json()["data"]
            assert session["status"] == "PARKED"
            assert session["plate_number"] == video["plate"]
            assert session["entry_snapshot_url"]
            sessions_by_pair[pair] = session

            if video["scenario"] == "resident_entry":
                assert session["ticket_type"] == "RESIDENT"
            else:
                assert session["ticket_type"] == "GUEST"

        else:
            entry_session = sessions_by_pair[pair]
            resp = client.post("/api/v1/parking/check-out", json={
                "camera_id": video["camera"],
                "plate_number": video["plate"],
                "session_id": entry_session["id"],
                "vehicle_type": "car",
                "notes": f"dataset:{video['scenario']}",
            })
            assert resp.status_code == 200, resp.text
            session = resp.json()["data"]
            assert session["status"] == "COMPLETED"
            assert session["exit_plate_number"] == video["plate"]
            assert session["exit_snapshot_url"]
            assert isinstance(session["parking_fee"], int)

            if video["scenario"] == "plate_mismatch_exit":
                assert session["is_plate_matched"] == 0
                # Bảo vệ đưa lệch biển vào hàng chờ kèm ảnh đối chiếu.
                resp = client.post("/api/v1/parking/exceptions", json={
                    "exception_type": "PLATE_MISMATCH",
                    "plate_number": video["plate"],
                    "plate_display": video["plate"],
                    "direction": "EXIT",
                    "gate_name": video["gate"],
                    "camera_id": video["camera"],
                    "session_id": session["id"],
                    "original_image_url": session["exit_snapshot_url"],
                })
                assert resp.status_code == 200, resp.text
                exception_id = resp.json()["id"]

                resp = client.put(
                    f"/api/v1/parking/exceptions/{exception_id}/resolve",
                    json={
                        "corrected_plate_number": "61A88888",
                        "correction_reason": "Biển lúc ra bị nhận nhầm số cuối",
                        "resolved_by": "Bảo vệ ca 1",
                        "status": "RESOLVED",
                    },
                )
                assert resp.status_code == 200, resp.text
                resolved = resp.json()
                assert resolved["corrected_plate_number"] == "61A88888"
                assert resolved["resolved_by"] == "Bảo vệ ca 1"
            else:
                assert session["is_plate_matched"] == 1

            if video["scenario"] == "resident_exit":
                assert session["payment_status"] == "FREE_RESIDENT"
                assert session["parking_fee"] == 0
            else:
                assert session["payment_status"] == "PAID"


def test_duplicate_recognition_does_not_open_second_session(context, manifest, monkeypatch):
    """Cùng biển nhận diện lặp 2 lần chỉ tạo đúng một phiên đang mở."""
    client = context
    _patch_connector(monkeypatch)
    _seed_cameras(client)

    duplicate = _scenario(manifest, "duplicate_recognition")
    session_ids = []
    for _ in range(duplicate["repeat"]):
        resp = client.post("/api/v1/parking/check-in", json={
            "camera_id": duplicate["camera"],
            "plate_number": duplicate["plate"],
            "vehicle_type": "car",
        })
        assert resp.status_code == 200, resp.text
        session_ids.append(resp.json()["data"]["id"])

    assert len(set(session_ids)) == 1

    sessions = client.get(f"/api/v1/parking/sessions?plate={duplicate['plate']}").json()
    assert len(sessions) == 1
    assert sessions[0]["status"] == "PARKED"


def test_exit_without_entry_scenario_creates_exception(context, manifest):
    """Kịch bản xe ra không có lượt vào phải tự sinh ngoại lệ EXIT_WITHOUT_ENTRY."""
    from src.database.repository import record_camera_parking_event
    from src.models import PlateRecord
    from datetime import datetime, timezone

    video = _scenario(manifest, "exit_without_entry")
    record = PlateRecord(
        id=f"dataset-{uuid.uuid4().hex[:8]}",
        job_id="dataset-test",
        job_filename=video["file"],
        track_id=1,
        plate_number=video["plate"],
        plate_display=video["plate"],
        province="Test",
        plate_type="white",
        vehicle_type="car",
        confidence_score=0.9,
        quality_score=0.9,
        crop_image_url=f"/static/parking/{video['file']}_crop.jpg",
        pts_ms=5000,
        video_time_str="00:05",
        timestamp=datetime.now(timezone.utc).isoformat(),
    )
    camera = {"id": video["camera"], "name": video["gate"], "camera_type": "EXIT"}
    record_camera_parking_event(record, camera, "dataset-recording", "/static/parking/exit_full.jpg")

    resp = context.get("/api/v1/parking/exceptions?exception_type=EXIT_WITHOUT_ENTRY")
    assert resp.status_code == 200
    exceptions = resp.json()
    assert any(
        exc["plate_number"] == video["plate"]
        and exc["status"] == "PENDING"
        and exc["camera_id"] == video["camera"]
        for exc in exceptions
    )
