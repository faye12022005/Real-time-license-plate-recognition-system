"""Frontend REST/WS contract tests, using a disposable MySQL database and media."""

import json
import queue
import threading
import uuid
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from api.camera_manager import CameraManager, CameraSession, CameraStartOptions
from api import video_manager as manager_module
from api.routes import videos, plates, analytics, parking
from config import settings
from src.database import connection as db
from src.database import repository as repo
from src.models import VideoJob, PlateRecord, ProcessingResult, Detection, OCRResult
from src.utils import settings_store
from src.pipeline import camera_connector


@pytest.fixture
def context(monkeypatch, tmp_path):
    database = f"alpr_contract_{uuid.uuid4().hex[:12]}"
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
    monkeypatch.setattr(camera_connector, "PARKING_DIR", settings.PARKING_DIR)

    # Create test admin user and token
    from src.auth.jwt import create_access_token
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

    # Drive the worker synchronously: integration tests never run YOLO or race deletion.
    manager = manager_module.VideoJobManager.__new__(manager_module.VideoJobManager)
    manager._lock = threading.Lock()
    manager._queue = queue.Queue()
    manager._jobs, manager._paths, manager._options, manager._records = {}, {}, {}, {}
    for module in (manager_module, videos, plates, analytics):
        monkeypatch.setattr(module, "video_manager", manager)
    try:
        with TestClient(create_app()) as client:
            client.headers.update({"Authorization": f"Bearer {token}"})
            yield client, manager
    finally:
        conn = db._connect(None)
        try:
            with conn.cursor() as cursor:
                cursor.execute(f"DROP DATABASE `{database}`")
        finally:
            conn.close()


def test_read_endpoints_and_cors(context):
    client, _ = context
    for endpoint in (
        "health", "analytics/kpis", "videos/jobs", "plates/records",
        "parking/cameras", "parking/sessions",
        "parking/stats", "settings", "settings/storage",
    ):
        response = client.get(f"/api/v1/{endpoint}")
        assert response.status_code == 200, (endpoint, response.text)
    stats = client.get("/api/v1/parking/stats").json()
    assert {
        "currently_parked", "revenue_today_vnd",
        "total_cameras", "active_cameras", "recent_sessions",
    } <= stats.keys()
    response = client.options("/api/v1/settings", headers={
        "Origin": "http://localhost:3000",
        "Access-Control-Request-Method": "PUT",
        "Access-Control-Request-Headers": "content-type",
    })
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] in ("*", "http://localhost:3000")


def test_camera_crud_filters(context):
    client, _ = context
    camera = client.post("/api/v1/parking/cameras", json={"name": "Test gate", "rtsp_url": "0"}).json()
    assert camera["id"] and camera["created_at"]
    assert len(client.get("/api/v1/parking/cameras?camera_type=ENTRY&is_active=1").json()) == 1
    assert client.get("/api/v1/parking/cameras?is_active=0").json() == []
    assert client.delete(f"/api/v1/parking/cameras/{camera['id']}").status_code == 200


def test_surveillance_and_live_pages_share_camera_sessions(context, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from api.routes import camera as live

    client, _ = context
    manager = CameraManager()
    monkeypatch.setattr(live, "manager", manager)
    monkeypatch.setattr(parking, "camera_manager", manager)
    monkeypatch.setattr(parking, "test_stream_connection", lambda *args, **kwargs: {
        "connected": True, "message": "Test stream",
    })
    monkeypatch.setattr(live.preview_manager, "stop", lambda *args, **kwargs: None)
    opened = []

    def start(session):
        session.status = "running"
        session.latest_jpeg = b"shared-ai-frame"
        opened.append(session.id)

    monkeypatch.setattr(CameraSession, "start", start)
    monkeypatch.setattr(CameraSession, "stop", lambda session, **kwargs: setattr(session, "status", "stopped"))
    profiles = []
    for index, direction in enumerate(("ENTRY", "EXIT")):
        response = client.post("/api/v1/parking/cameras", json={
            "id": f"shared-{index}", "name": f"Gate {index}", "camera_type": direction,
            "rtsp_url": "00" if index == 0 else "1", "location": f"Lane {index}",
            "is_active": 1,
        })
        assert response.status_code == 200, response.text
        profiles.append(response.json())

    start_url = "/api/v1/parking/cameras/shared-0/start"
    first = client.post(start_url, json={}).json()
    assert client.post(start_url, json={}).json()["id"] == first["id"]
    second = client.post("/api/v1/parking/cameras/shared-1/start", json={}).json()
    assert client.post("/api/cameras/attach", json={"source": "00"}).json()["id"] == first["id"]
    assert len(opened) == 2
    with ThreadPoolExecutor(max_workers=2) as executor:
        same = list(executor.map(lambda _: manager.ensure_source(CameraStartOptions(source="00")).id, range(2)))
    assert same == [first["id"], first["id"]]
    state = client.get("/api/cameras/status").json()
    assert {item["camera_id"] for item in state["sessions"]} == {"shared-0", "shared-1"}
    assert {item["label"] for item in state["sessions"]} == {"Gate 0", "Gate 1"}
    snapshot = client.get("/api/v1/parking/cameras/shared-0/snapshot")
    assert snapshot.content == b"shared-ai-frame"

    renamed = {**profiles[0], "name": "Renamed entrance"}
    assert client.post("/api/v1/parking/cameras", json=renamed).status_code == 200
    assert manager.get(first["id"]).label == "Renamed entrance"
    assert manager.get(first["id"]).status == "running"
    assert len(opened) == 2
    assert client.post("/api/v1/parking/cameras/shared-0/stop").status_code == 200
    assert manager.get(second["id"]).status == "running"

    response = client.post("/api/cameras/sync", json={"sources": ["00", "0", "1"]})
    assert response.status_code == 200, response.text
    assert len(manager.active_sessions()) == 2
    assert manager.get(second["id"]).status == "running"
    assert len(opened) == 3
    assert client.post("/api/v1/parking/cameras", json={**renamed, "is_active": 0}).status_code == 200
    assert client.post(start_url, json={}).status_code == 409
    assert client.post("/api/cameras/attach", json={"source": "00"}).status_code == 409
    assert client.post("/api/cameras/sync", json={"sources": ["00", "1"]}).status_code == 409
    assert client.delete("/api/cameras/configured/shared-1").json()["ok"]
    assert manager.get(second["id"]).status == "stopped"
    assert {item["id"] for item in client.get("/api/v1/parking/cameras").json()} == {"shared-0"}
    assert client.post("/api/v1/parking/cameras", json={**renamed, "rtsp_url": "2", "is_active": 1}).status_code == 200
    changed = client.post(start_url, json={}).json()
    assert changed["source_raw"] == "2" and changed["camera_id"] == "shared-0"
    assert client.post("/api/v1/parking/cameras", json={**renamed, "rtsp_url": "3", "is_active": 1}).status_code == 200
    assert manager.get(changed["id"]).status == "stopped"


def test_checkin_checkout_contract_and_websocket(context, monkeypatch):
    client, _ = context
    monkeypatch.setattr(parking.connector, "capture_frame_from_camera", lambda _: np.zeros((100, 200, 3), dtype=np.uint8))
    monkeypatch.setattr(parking.connector, "detector", SimpleNamespace(
        predict=lambda _: [Detection(10, 10, 80, 40, .99, 0, "plate")],
    ))
    monkeypatch.setattr(parking.connector, "ocr", SimpleNamespace(
        read=lambda _: OCRResult("51F12345", .98, "test"),
    ))
    with client.websocket_connect("/api/v1/ws") as ws:
        assert ws.receive_json()["event"] == "handshake"
        ws.send_text("ping")
        assert ws.receive_text() == "pong"
        response = client.post("/api/v1/parking/check-in", json={
            "plate_number": "51F12345",
        })
        assert response.status_code == 200, response.text
        session = response.json()["data"]
        assert "ticket_type" not in session
        events = [ws.receive_json()["event"] for _ in range(3)]
        assert "parking_check_in" in events
        assert len(client.get("/api/v1/parking/sessions?status=PARKED").json()) == 1
        response = client.post("/api/v1/parking/check-out", json={
            "plate_number": "51F12345", "session_id": session["id"],
        })
        assert response.status_code == 200, response.text
        assert response.json()["data"]["status"] == "COMPLETED"
        events = [ws.receive_json()["event"] for _ in range(3)]
        assert "parking_check_out" in events


def test_live_lanes_link_exact_parking_events_and_ai_evidence(context, monkeypatch):
    from src.pipeline import alpr_pipeline

    client, _ = context
    cameras = "/api/v1/parking/cameras"
    for direction, source in [("ENTRY", "0"), ("EXIT", "1")]:
        response = client.post(cameras, json={
            "id": f"lane-{source}", "name": f"Lane {source}", "camera_type": direction,
            "rtsp_url": source, "parking_enabled": True,
        })
        assert response.status_code == 200, response.text
    assert client.post(cameras, json={
        "name": "Duplicate", "rtsp_url": "00", "parking_enabled": True,
    }).status_code == 409
    two_way = client.post(cameras, json={
        "name": "Both", "rtsp_url": "3", "camera_type": "TWO_WAY", "parking_enabled": True,
    })
    assert two_way.status_code == 200, two_way.text
    assert two_way.json()["two_way_entry_sign"] == "down"

    observations = []
    now = datetime.now(timezone.utc)

    class DemoPipeline:
        def __init__(self, **kwargs):
            pass

        def process_camera(self, source, output_dir, save_annotated, record_callback, **kwargs):
            assert save_annotated is (source in {0, 1})
            name = f"camera_{source}"
            job = VideoJob("job-" + uuid.uuid4().hex, name, 0, stage="COMPLETED", source_type="camera")
            output_dir.mkdir()
            crop = output_dir / "plate.jpg"
            crop.write_bytes(b"test-crop")
            records = [replace(record, job_id=job.id, crop_image_url=str(crop)) for record in observations]
            record_callback(records)
            if save_annotated:
                (output_dir / f"{name}_annotated.mp4").write_bytes(b"test-camera-ai")
                (output_dir / "results.json").write_text(json.dumps({
                    "job": {"id": job.id, "filename": name, "stage": job.stage, "source_type": "camera"},
                    "records": [record.to_dict() for record in records],
                }), encoding="utf-8")
            return ProcessingResult(job=job, records=records)

    monkeypatch.setattr(alpr_pipeline, "ALPRPipeline", DemoPipeline)

    def run_camera(source, *records):
        observations[:] = records
        camera = CameraSession(CameraStartOptions(source=source))
        camera._run()
        assert camera.status == "completed", camera.error
        return camera.output_dir.name

    entry = PlateRecord(
        "entry-1", "demo", "camera_0", 1, "51F12345", "51F-123.45", "TP.HCM",
        "white", 0.98, 0.9, "", 2100, "00:02", (now - timedelta(hours=4)).isoformat(),
    )
    run_camera("2", entry)
    sessions_url = "/api/v1/parking/sessions"
    assert client.get(sessions_url).json() == []
    low_confidence = replace(entry, id="entry-low-confidence", confidence_score=0.2)
    assert run_camera("0", low_confidence)
    assert client.get(sessions_url).json() == []

    entry_recording = run_camera("0", entry, entry, replace(entry, id="entry-duplicate"))
    [parked] = client.get(sessions_url).json()
    session_url = f"{sessions_url}/{parked['id']}"
    assert parked["entry_video_pts_ms"] == 2100
    assert parked["entry_recording_id"] == entry_recording

    exit_sample = replace(entry, id="exit-wrong", plate_number="51F1234", timestamp=now.isoformat(), pts_ms=3500)
    run_camera("1", exit_sample)
    assert client.get(session_url).json()["exit_detected_at"] is None
    exit_sample = replace(exit_sample, id="exit-1", plate_number=entry.plate_number)
    run_camera("1", exit_sample)
    assert client.post(f"{session_url}/dismiss-exit", json={"record_id": exit_sample.id}).json()["exit_detected_at"] is None
    run_camera("1", exit_sample)
    assert client.get(session_url).json()["exit_detected_at"] is None

    approved_exit = replace(exit_sample, id="exit-2")
    exit_recording = run_camera("1", approved_exit)
    pending = client.get(session_url).json()
    assert pending["status"] == "PARKED"
    assert pending["exit_recording_id"] == exit_recording
    assert pending["parking_fee"] > 0 and pending["payment_status"] == "UNPAID"
    assert client.post(f"{session_url}/confirm-exit", json={"record_id": exit_sample.id, "payment_confirmed": True}).status_code == 409
    assert client.post(f"{session_url}/confirm-exit", json={"record_id": approved_exit.id}).status_code == 409
    payload = {"record_id": approved_exit.id, "payment_confirmed": True}
    completed = client.post(f"{session_url}/confirm-exit", json=payload).json()
    assert completed["id"] == parked["id"] and completed["status"] == "COMPLETED"
    assert completed["payment_status"] == "PAID" and completed["is_plate_matched"] == 1
    for direction in ("entry", "exit"):
        assert client.get(completed[f"{direction}_plate_crop_url"]).content == b"test-crop"
        assert client.get(completed[f"{direction}_video_url"]).content == b"test-camera-ai"
    assert client.post(f"{session_url}/confirm-exit", json=payload).json() == completed
    run_camera("0", entry, replace(entry, id="entry-duplicate"))
    assert len(client.get(sessions_url).json()) == 1


def test_upload_history_media_trace_delete_and_events(context, monkeypatch):
    client, manager = context
    from src.pipeline import alpr_pipeline

    class Pipeline:
        def __init__(self, **kwargs):
            pass

        def process_video(self, video_path, output_dir, job_id, progress_callback, display_name, **kwargs):
            output_dir.mkdir(parents=True)
            crop = output_dir / "plate.jpg"
            crop.write_bytes(b"test-image")
            annotated = output_dir / "contract_annotated.mp4"
            annotated.write_bytes(b"test-annotated-video")
            now = datetime.now(timezone.utc).isoformat()
            job = VideoJob(job_id, display_name, video_path.stat().st_size, stage="PROCESSING", created_at=now)
            progress_callback(job)
            record = PlateRecord(
                "rec-" + job_id, job_id, display_name, 1, "51F12345", "51F-123.45",
                "TP.HCM", "white", .98, .9, str(crop), 1000, "00:01", now,
                video_url=str(video_path),
            )
            job.stage = "COMPLETED"
            job.detected_plates_count = 1
            job.overall_progress_pct = 100
            return ProcessingResult(job=job, records=[record], output_video=annotated)

    monkeypatch.setattr(alpr_pipeline, "ALPRPipeline", Pipeline)
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["event"] == "handshake"
        response = client.post(
            "/api/v1/videos/upload",
            params={"save_db": "true"},
            files={"file": ("contract.mp4", b"test-video", "video/mp4")},
        )
        assert response.status_code == 200, response.text
        job_id = response.json()["job_id"]
        assert ws.receive_json()["event"] == "video_job_created"
        assert ws.receive_json()["event"] == "kpis_updated"
        assert client.delete(f"/api/v1/videos/jobs/{job_id}").status_code == 409
        manager._process(job_id)
        events = [ws.receive_json()["event"] for _ in range(4)]
        assert events == ["video_job_updated", "plate_detected", "video_job_updated", "kpis_updated"]

    job = client.get(f"/api/v1/videos/jobs/{job_id}").json()
    assert job["stage"] == "COMPLETED"
    assert client.get(job["video_url"]).content == b"test-video"
    ranged = client.get(job["video_url"], headers={"Range": "bytes=0-3"})
    assert ranged.status_code == 206
    assert ranged.content == b"test"
    records = client.get(f"/api/v1/plates/records?job_id={job_id}").json()
    assert len(records) == 1
    assert client.get(records[0]["crop_image_url"]).status_code == 200
    assert records[0]["processed_video_url"] == job["processed_video_url"]
    assert client.get(records[0]["processed_video_url"]).content == b"test-annotated-video"
    assert client.get("/api/v1/plates/records?q=99ZZ99999").json() == []
    trace = client.get("/api/v1/plates/trace?plate=51F12345").json()
    assert trace[0]["records"][0]["video_url"].startswith("/static/uploads/")
    assert trace[0]["records"][0]["processed_video_url"] == job["processed_video_url"]
    # Simulate restart: history and media must still work using persisted rows.
    manager.remove_jobs([job_id])
    assert any(j["id"] == job_id for j in client.get("/api/v1/videos/jobs").json())
    assert client.get(f"/api/v1/videos/{job_id}/file").content == b"test-video"
    response = client.post("/api/v1/videos/jobs/delete", json={"job_ids": [job_id, job_id]})
    assert response.json()["deleted_count"] == 1
    assert client.get(f"/api/v1/videos/jobs/{job_id}").status_code == 404
    assert client.get(job["video_url"]).status_code == 404
    assert client.get("/api/v1/plates/trace?plate=51F12345").json() == []


def test_camera_recordings_play_in_trace_without_becoming_uploads(context):
    client, _ = context
    now = datetime.now(timezone.utc).isoformat()
    legacy_job = VideoJob("job-camera-legacy", "camera_0", 0, stage="STOPPED", created_at=now, video_url="0")
    repo.default_repo.save_job(legacy_job)
    with db.connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute("UPDATE `jobs` SET `source_type` = NULL WHERE `id` = %s", (legacy_job.id,))
    db.init_db(repo.default_repo.database)
    second_job = VideoJob("job-camera-current", "camera_1", 0, stage="STOPPED", source_type="camera", created_at=now)
    repo.default_repo.save_job(second_job)

    observation = PlateRecord(
        "rec-camera", legacy_job.id, legacy_job.filename, 1, "51F12345", "51F-123.45",
        "TP.HCM", "white", 0.98, 0.9, "", 2570, "00:02", now,
    )
    repo.default_repo.save_record(observation)

    recording_id = "camera_web_cam-0123456789"
    directory = settings.OUTPUT_DIR / recording_id
    directory.mkdir()
    clip = directory / "camera_0_annotated.mp4"
    clip.write_bytes(b"camera-annotated-video")
    report = {
        "job": {"id": legacy_job.id, "filename": legacy_job.filename, "stage": "STOPPED",
                "created_at": now, "detected_plates_count": 1, "processed_frames": 120, "current_fps": 12},
        "records": [observation.to_dict()],
    }
    (directory / "results.json").write_text(json.dumps(report), encoding="utf8")

    file_only = settings.OUTPUT_DIR / "camera_web_cam-1234567890"
    file_only.mkdir()
    (file_only / "camera_1_annotated.mp4").write_bytes(b"recording-without-mysql")
    (file_only / "results.json").write_text(json.dumps({
        "job": {"id": "job-camera-file", "filename": "camera_1", "stage": "COMPLETED", "created_at": now},
        "records": [],
    }), encoding="utf8")

    unfinished = settings.OUTPUT_DIR / "camera_web_cam-2345678901"
    unfinished.mkdir()
    (unfinished / "camera_0_annotated.mp4").write_bytes(b"unfinished")

    expected_url = f"/media/{recording_id}/{clip.name}"
    recordings = client.get("/api/cameras/recordings").json()
    assert {item["job_id"] for item in recordings} == {legacy_job.id, "job-camera-file"}
    detail = client.get(f"/api/cameras/recordings/{recording_id}").json()
    assert detail["processed_video_url"] == expected_url
    assert detail["capture_duration_seconds"] == 10
    assert detail["records"][0]["pts_ms"] == 2570
    assert client.get(expected_url, headers={"Range": "bytes=0-5"}).status_code == 206
    assert client.get(f"/api/cameras/recordings/{unfinished.name}").status_code == 404

    plates = client.get("/api/v1/plates/records").json()
    assert plates[0]["processed_video_url"] == expected_url
    assert plates[0]["capture_duration_seconds"] == 10
    assert plates[0]["source_type"] == "camera"
    assert client.get("/api/v1/videos/jobs").json() == []
    assert client.get("/api/v1/analytics/kpis").json()["total_videos"] == 0
    assert client.get(f"/api/v1/videos/jobs/{legacy_job.id}").status_code == 404
    assert client.get(f"/api/v1/videos/jobs/{legacy_job.id}/records").status_code == 404
    assert client.delete(f"/api/v1/videos/jobs/{legacy_job.id}").status_code == 404
    assert clip.exists()


def test_settings_save(context):
    client, _ = context
    data = client.get("/api/v1/settings").json()
    data["ai"]["plate_tolerance"] = 2
    assert client.put("/api/v1/settings", json=data).status_code == 200
    assert client.get("/api/v1/settings").json()["ai"]["plate_tolerance"] == 2


def test_retired_features_are_absent_from_api_and_database(context):
    client, _ = context
    for path in (
        "/api/v1/parking/residents", "/api/v1/parking/database/status",
        "/api/v1/settings/database/backup",
    ):
        assert client.get(path).status_code == 404
    response = client.put("/api/v1/settings", json={
        "parking": {"first_hour_price": 1}, "security": {}, "building": {},
    })
    assert response.status_code == 200
    assert set(response.json()) == {"ai", "storage"}
    assert client.post("/api/v1/payment/methods", json={
        "name": "Retired pass", "method_type": "MONTHLY_PASS",
    }).status_code == 422
    with db.connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SHOW COLUMNS FROM parking_sessions")
            fields = {row["Field"] for row in cursor.fetchall()}
            assert not fields & {"ticket_type", "resident_id", "vehicle_type", "resident_name", "apartment_number"}


def test_live_barrier_uses_saved_thresholds_and_waits_for_exit_confirmation(context, monkeypatch):
    from api.parking_lane import register_lane_observations

    client, _ = context
    observed_events = []
    monkeypatch.setattr(repo, "notify_realtime", lambda event, data=None: observed_events.append((event, data)))
    response = client.put("/api/v1/settings", json={"ai": {
        "min_confidence": 80, "auto_open_min_confidence": 90, "barrier_open_seconds": 10,
    }})
    assert response.status_code == 200
    now = datetime.now(timezone.utc)
    lane = {"id": "gate-in", "camera_type": "ENTRY", "name": "Entry"}
    record = PlateRecord(
        "gate-record-1", "demo", "camera_0", 1, "51F12345", "51F-123.45", "TP.HCM",
        "white", .85, .9, "", 0, "00:00", (now - timedelta(hours=1)).isoformat(),
    )
    register_lane_observations(lane, "video-entry", [replace(record, confidence_score=.79)])
    assert client.get("/api/v1/parking/sessions").json() == []
    register_lane_observations(lane, "video-entry", [record])
    assert len(client.get("/api/v1/parking/sessions").json()) == 1
    assert not [event for event, _ in observed_events if event == "barrier_open"]

    record = replace(record, id="gate-record-2", plate_number="51F56789", confidence_score=.95)
    register_lane_observations(lane, "video-entry", [record, record])
    signals = [data for event, data in observed_events if event == "barrier_open"]
    assert len(signals) == 1 and signals[0]["duration_seconds"] == 10

    exit_record = replace(record, id="gate-exit", timestamp=now.isoformat())
    register_lane_observations({**lane, "id": "gate-out", "camera_type": "EXIT"}, "video-exit", [exit_record])
    assert len([event for event, _ in observed_events if event == "barrier_open"]) == 1
    session = next(item for item in client.get("/api/v1/parking/sessions").json() if item["plate_number"] == "51F56789")
    url = f"/api/v1/parking/sessions/{session['id']}/confirm-exit"
    payload = {"record_id": exit_record.id, "payment_confirmed": True}
    assert client.post(url, json=payload).status_code == 200
    assert client.post(url, json=payload).status_code == 200
    signals = [data for event, data in observed_events if event == "barrier_open"]
    assert len(signals) == 2 and signals[-1]["direction"] == "EXIT"
