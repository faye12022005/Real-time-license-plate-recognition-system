"""Settings validation and the shared gate policy at recognition boundaries."""

from types import SimpleNamespace

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes.settings import router
from src.pipeline.camera_connector import CameraConnector
from src.utils import settings_store
from src.utils.gate_automation import apply_gate_automation


def test_invalid_settings_leave_previous_configuration_intact(monkeypatch, tmp_path):
    monkeypatch.setattr(settings_store, "SETTINGS_FILE", tmp_path / "settings.json")
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        assert client.put("/settings", json={"ai": {"auto_open_min_confidence": 85}}).status_code == 200
        for patch in (
            {"ai": {"auto_open_min_confidence": 101}},
            {"ai": {"barrier_open_seconds": -1}},
            {"ai": {"evidence_mode": "unsupported"}},
            {"storage": {"video_retention_days": 0}},
        ):
            assert client.put("/settings", json=patch).status_code == 422
        assert client.get("/settings").json()["ai"]["auto_open_min_confidence"] == 85
        assert client.put("/settings", json={"storage": {"crop_retention_days": 45}}).status_code == 200
        assert client.get("/settings").json()["ai"]["auto_open_min_confidence"] == 85


def test_legacy_recording_threshold_is_removed_from_saved_settings(monkeypatch, tmp_path):
    monkeypatch.setattr(settings_store, "SETTINGS_FILE", tmp_path / "settings.json")
    settings_store.SETTINGS_FILE.write_text('{"ai":{"min_confidence":99,"auto_open_min_confidence":75}}')
    saved = settings_store.save_settings({})
    assert "min_confidence" not in saved["ai"]
    assert saved["ai"]["auto_open_min_confidence"] == 75
    assert "min_confidence" not in settings_store.SETTINGS_FILE.read_text().replace("auto_open_min_confidence", "barrier")


@pytest.mark.parametrize("direction,confidence,status,matched,enabled,expected", [
    ("ENTRY", .89, "PARKED", False, True, False),
    ("ENTRY", .90, "PARKED", False, True, True),
    ("ENTRY", .99, "PARKED", False, False, False),
    ("ENTRY", float("nan"), "PARKED", False, True, False),
    ("EXIT", .99, "PARKED", True, True, False),
    ("EXIT", .99, "COMPLETED", False, True, False),
    ("EXIT", .90, "COMPLETED", True, True, True),
])
def test_gate_thresholds_require_confirmed_exit(direction, confidence, status, matched, enabled, expected):
    events = []
    ai = {**settings_store.DEFAULT_SETTINGS["ai"], "auto_open_enabled": enabled, "barrier_open_seconds": 10}
    result = apply_gate_automation(
        {"id": "session", "status": status, "is_plate_matched": matched},
        direction, confidence, "Gate", ai, lambda event, data: events.append((event, data)),
    )
    assert result["auto_barrier_open"] is expected
    assert bool(events) is expected
    if expected:
        assert events[0][1]["duration_seconds"] == 10


def test_operator_plate_override_does_not_acquire_an_ai_confidence():
    connector = CameraConnector.__new__(CameraConnector)
    connector.detector = SimpleNamespace(predict=lambda _: [SimpleNamespace(confidence=.99, bbox=(0, 0, 10, 10))])
    connector.ocr = SimpleNamespace(read=lambda _: SimpleNamespace(text="51F99999", confidence=.99))
    _, confidence, _ = connector._recognize_plate(np.zeros((30, 30, 3), dtype=np.uint8), "51F12345")
    assert confidence == 0


def test_snapshot_recognition_accepts_low_confidence_plate():
    connector = CameraConnector.__new__(CameraConnector)
    connector.detector = SimpleNamespace(predict=lambda _: [SimpleNamespace(confidence=.99, bbox=(0, 0, 10, 10))])
    connector.ocr = SimpleNamespace(read=lambda _: SimpleNamespace(text="51F12345", confidence=.31))
    plate, confidence, _ = connector._recognize_plate(np.zeros((30, 30, 3), dtype=np.uint8), None)
    assert plate == "51F12345"
    assert confidence == .31
