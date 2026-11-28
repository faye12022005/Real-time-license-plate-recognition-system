"""Exercise the live replay encoder and the same byte-range API used by HLS."""

import re
import time

import numpy as np
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.camera_manager import CameraManager, CameraSession, CameraStartOptions
from api.routes import camera


def test_replay_publishes_seekable_video_while_camera_is_running(monkeypatch) -> None:
    manager = CameraManager()
    session = CameraSession(CameraStartOptions(source="0"))
    manager._sessions[session.id] = session
    monkeypatch.setattr(camera, "manager", manager)
    app = FastAPI()
    app.include_router(camera.router)

    session.status = "running"
    session._on_frame(np.zeros((72, 128, 3), dtype=np.uint8))
    url = f"/api/cameras/replay/{session.id}"
    try:
        deadline = time.monotonic() + 12
        while session.replay.duration < 4 and time.monotonic() < deadline:
            time.sleep(0.1)

        with TestClient(app) as client:
            status = client.get("/api/cameras/status").json()["sessions"][0]
            assert status["status"] == "running"
            assert status["replay_duration"] >= 4, session.replay.error
            playlist = client.get(f"{url}/index.m3u8")
            assert playlist.status_code == 200
            assert "#EXT-X-MEDIA-SEQUENCE:0" in playlist.text
            assert "#EXT-X-ENDLIST" not in playlist.text
            ranges = re.findall(r"#EXT-X-BYTERANGE:(\d+)@(\d+)", playlist.text)
            assert len(ranges) >= 2
            length, offset = map(int, ranges[0])
            segment = client.get(
                f"{url}/stream.mp4",
                headers={"Range": f"bytes={offset}-{offset + length - 1}"},
            )
            assert segment.status_code == 206
            assert len(segment.content) == length
    finally:
        session.replay.close()

    assert "#EXT-X-ENDLIST" in session.replay.file("index.m3u8").read_text()
