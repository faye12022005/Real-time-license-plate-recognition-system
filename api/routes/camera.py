"""Live camera endpoints consumed by the Next.js dashboard."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from api.camera_manager import (
    MJPEG_BOUNDARY,
    TERMINAL_STATES,
    CameraManager,
    CameraStartOptions,
)
from api.camera_preview import (
    DEFAULT_SCAN_LIMIT,
    MAX_PREVIEWS,
    MAX_SCAN_LIMIT,
    PREVIEW_JPEG_QUALITY,
    PREVIEW_MAX_FPS,
    PreviewError,
    PreviewLimitError,
    discover_local_cameras,
    preview_manager,
)
from api.camera_recordings import get_camera_recording, list_camera_recordings
from src.utils.camera_store import (
    load_saved_cameras,
    normalize_stream_url,
    remove_camera,
    save_camera,
    test_stream_connection,
)
from src.utils.source import parse_camera_source
from api.parking_lane import parking_source_key

router = APIRouter(prefix="/api/cameras", tags=["Cameras"])
manager = CameraManager()


class StartCameraRequest(BaseModel):
    source: str = "0"
    sources: list[str] = Field(default_factory=list)
    camera_name: str | None = None
    min_votes: int = Field(default=2, ge=1, le=20)
    max_frames: int | None = Field(default=None, ge=1)
    duration_seconds: float | None = Field(default=None, gt=0)
    reconnect_attempts: int = Field(default=10, ge=-1, le=1000)
    save_db: bool = True
    save_video: bool = False
    stream_max_fps: float = Field(default=12.0, ge=1, le=30)
    jpeg_quality: int = Field(default=80, ge=30, le=95)
    confidence_threshold: float = Field(default=0.5, ge=0.1, le=1.0)
    ocr_mode: Literal["hybrid", "easyocr", "char"] = "char"
    stride: int = Field(default=1, ge=1, le=5)


class SyncCamerasRequest(BaseModel):
    sources: list[str] = Field(default_factory=list)
    camera_name: str | None = None
    min_votes: int = Field(default=2, ge=1, le=20)
    max_frames: int | None = Field(default=None, ge=1)
    duration_seconds: float | None = Field(default=None, gt=0)
    reconnect_attempts: int = Field(default=10, ge=-1, le=1000)
    save_db: bool = False
    save_video: bool = False
    stream_max_fps: float = Field(default=12.0, ge=1, le=30)
    jpeg_quality: int = Field(default=80, ge=30, le=95)
    confidence_threshold: float = Field(default=0.5, ge=0.1, le=1.0)
    ocr_mode: Literal["hybrid", "easyocr", "char"] = "char"
    stride: int = Field(default=2, ge=1, le=5)


class UpdateConfigRequest(BaseModel):
    min_votes: int | None = Field(default=None, ge=1, le=20)
    duration_seconds: float | None = None
    save_db: bool | None = None
    save_video: bool | None = None
    stream_max_fps: float | None = Field(default=None, ge=1, le=30)
    jpeg_quality: int | None = Field(default=None, ge=30, le=95)
    confidence_threshold: float | None = Field(default=None, ge=0.1, le=1.0)
    ocr_mode: Literal["hybrid", "easyocr", "char"] | None = None
    stride: int | None = Field(default=None, ge=1, le=5)


class StartPreviewRequest(BaseModel):
    indices: list[int] = Field(..., min_length=1, max_length=MAX_PREVIEWS)
    max_fps: float = Field(default=PREVIEW_MAX_FPS, ge=1, le=15)
    jpeg_quality: int = Field(default=PREVIEW_JPEG_QUALITY, ge=30, le=95)


class StopPreviewRequest(BaseModel):
    indices: list[int] | None = None


class TestStreamRequest(BaseModel):
    url: str
    timeout_seconds: float = Field(default=6.0, ge=1.0, le=20.0)


class ConfiguredCameraCreate(BaseModel):
    name: str = Field(..., min_length=1)
    source: str = Field(..., min_length=1)
    camera_type: str = "ENTRY"
    location: str = "Cổng vào"
    resolution: str = "1920x1080"
    fps_limit: int = 25


def _active_ai_camera_indices() -> set[int]:
    """Return local camera indices owned by running AI sessions."""
    indices: set[int] = set()
    for session in manager.active_sessions():
        if isinstance(session.source, int):
            indices.add(session.source)
    return indices


def _ensure_sources_active(sources: list[str]) -> None:
    """Reject sources that were explicitly paused in the surveillance page."""
    configured = load_saved_cameras()
    if not configured:
        return

    paused: dict | None = None
    for source in sources:
        normalized = parking_source_key(source)
        matches = [
            item
            for item in configured
            if parking_source_key(str(item.get("source") or item.get("rtsp_url") or ""))
            == normalized
        ]
        if matches and all(int(item.get("is_active", 1) or 0) == 0 for item in matches):
            paused = matches[0]
            break

    if paused is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Camera '{paused.get('name') or paused.get('id')}' đang tạm dừng trong "
                "Camera giám sát. Hãy bật lại camera ở trang Quản lý camera giám sát trước."
            ),
        )


@router.get("/discover", summary="Quét camera cục bộ & camera đã cấu hình")
def discover_cameras(
    max_index: int = Query(DEFAULT_SCAN_LIMIT, ge=1, le=MAX_SCAN_LIMIT),
    refresh: bool = False,
) -> dict:
    """Probe local camera indexes and return configured HTTP/RTSP cameras.

    Cameras used by active AI sessions are marked in_use.
    """
    ai_indices = _active_ai_camera_indices()
    payload = discover_local_cameras(
        max_index=max_index,
        refresh=refresh,
        skip_indices=ai_indices if ai_indices else None,
    )

    preview_indices = set(preview_manager.active_indices())
    devices = payload["devices"]
    for device in devices:
        device["previewing"] = device["index"] in preview_indices
        device["in_use"] = device["index"] in ai_indices

    for ai_idx in ai_indices:
        if not any(d["index"] == ai_idx for d in devices):
            devices.append(
                {
                    "index": ai_idx,
                    "width": 0,
                    "height": 0,
                    "fps": 0.0,
                    "available": True,
                    "previewing": False,
                    "in_use": True,
                }
            )
    devices.sort(key=lambda item: item["index"])

    import socket
    def _detect_lan_ip() -> str:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except Exception:
            return "127.0.0.1"

    payload["lan_ip"] = _detect_lan_ip()

    os_names = payload.get("os_names") or []
    for device in devices:
        idx = device["index"]
        if idx == 0:
            name_hint = os_names[0] if len(os_names) > 0 else "Webcam Laptop"
            device["name"] = f"Camera #{idx} ({name_hint})"
        elif idx == 1:
            name_hint = os_names[1] if len(os_names) > 1 else "Liên kết Windows / Phone Link"
            device["name"] = f"Camera #{idx} ({name_hint})"
        else:
            name_hint = os_names[idx] if idx < len(os_names) else ""
            device["name"] = f"Camera #{idx} {f'({name_hint})' if name_hint else ''}".strip()

    primary = manager.current
    primary_ai_index = primary.source if (primary and isinstance(primary.source, int)) else None
    payload["ai_in_use"] = primary_ai_index

    # Add configured HTTP/RTSP cameras
    configured = load_saved_cameras()
    active_sources: set[str] = set()
    for s in manager.active_sessions():
        active_sources.add(str(s.source))
        if hasattr(s, "source_str"):
            active_sources.add(s.source_str)

    conf_list = []
    for c in configured:
        c_src = str(c.get("source") or c.get("rtsp_url") or "").strip()
        c_active = int(c.get("is_active", 1) or 0)
        conf_list.append(
            {
                "id": c.get("id"),
                "name": c.get("name") or "Camera",
                "source": c_src,
                "camera_type": c.get("camera_type") or "ENTRY",
                "location": c.get("location") or "Cổng vào",
                "resolution": c.get("resolution") or "1920x1080",
                "fps": float(c.get("fps_limit") or 25),
                "available": c_active == 1,
                "is_active": c_active,
                "parking_enabled": int(bool(c.get("parking_enabled"))),
                "two_way_entry_sign": c.get("two_way_entry_sign"),
                "in_use": c_src in active_sources,
                "type": "http" if c_src.lower().startswith("http") else "rtsp",
            }
        )
    payload["configured_cameras"] = conf_list

    return payload


@router.get("/previews", summary="Danh sách preview camera đang mở")
def list_camera_previews() -> dict:
    return {
        "previews": [session.to_dict() for session in preview_manager.list_sessions()]
    }


@router.post("/previews", summary="Mở preview nhiều camera (không chạy AI)")
def start_camera_previews(request: StartPreviewRequest) -> dict:
    ai_indices = _active_ai_camera_indices()
    conflict = [idx for idx in request.indices if idx in ai_indices]
    if conflict:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Camera {conflict[0]} đang được dùng cho phiên nhận diện. "
                "Hãy dừng phiên nhận diện trước khi xem trước camera này."
            ),
        )

    try:
        sessions = preview_manager.start_many(
            indices=request.indices,
            max_fps=request.max_fps,
            jpeg_quality=request.jpeg_quality,
        )
    except PreviewLimitError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PreviewError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {"ok": True, "previews": [session.to_dict() for session in sessions]}


@router.post("/previews/stop", summary="Đóng preview camera")
def stop_camera_previews(request: StopPreviewRequest | None = None) -> dict:
    indices = request.indices if request is not None else None
    if indices:
        stopped = preview_manager.stop_many(indices)
    else:
        stopped = preview_manager.stop_all()
    return {"ok": True, "stopped": stopped}


@router.get("/previews/{index}/snapshot", summary="Ảnh JPEG mới nhất của preview")
def camera_preview_snapshot(index: int) -> Response:
    session = preview_manager.get(index)
    frame = session.snapshot() if session is not None else None
    if frame is None:
        raise HTTPException(status_code=404, detail="No preview frame available")
    return Response(content=frame, media_type="image/jpeg")


@router.get("/previews/{index}/stream", summary="Luồng MJPEG xem trước camera")
def camera_preview_stream(index: int) -> StreamingResponse:
    session = preview_manager.get(index)
    if session is None:
        raise HTTPException(status_code=404, detail="Camera preview is not running")
    return StreamingResponse(
        session.mjpeg_frames(),
        media_type=f"multipart/x-mixed-replace; boundary={MJPEG_BOUNDARY.decode()}",
    )


@router.post("/start", summary="Bắt đầu nhận diện AI cho một hoặc nhiều camera")
def start_camera(request: StartCameraRequest) -> dict:
    raw_sources = request.sources if request.sources else [request.source]
    clean_sources = [str(s).strip() for s in raw_sources if str(s).strip()]
    if not clean_sources:
        clean_sources = ["0"]

    _ensure_sources_active(clean_sources)

    # Release any preview for local indices before starting AI
    for src in clean_sources:
        parsed = parse_camera_source(src)
        if isinstance(parsed, int):
            preview_manager.stop(parsed, wait=True)

    options_list = [
        CameraStartOptions(
            source=src,
            camera_name=request.camera_name,
            min_votes=request.min_votes,
            max_frames=request.max_frames,
            duration_seconds=request.duration_seconds,
            reconnect_attempts=request.reconnect_attempts,
            save_db=request.save_db,
            save_video=request.save_video,
            stream_max_fps=request.stream_max_fps,
            jpeg_quality=request.jpeg_quality,
            confidence_threshold=request.confidence_threshold,
            ocr_mode=request.ocr_mode,
            stride=request.stride,
        )
        for src in clean_sources
    ]

    sessions = manager.start_many(options_list)
    primary = manager.current
    return {
        "ok": True,
        "session": primary.to_dict() if primary else None,
        "sessions": [s.to_dict() for s in sessions],
    }


@router.post("/stop", summary="Dừng phiên camera nhận diện AI")
def stop_camera(session_id: str | None = None) -> dict:
    try:
        session = manager.stop(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Camera session not found") from exc
    return {"ok": True, "session": session.to_dict() if session else None}


@router.post("/attach", summary="Bật một nguồn camera và giữ các luồng khác")
def attach_camera(request: StartCameraRequest) -> dict:
    _ensure_sources_active([request.source])
    source = parking_source_key(request.source)
    parsed = parse_camera_source(source)
    if isinstance(parsed, int):
        preview_manager.stop(parsed, wait=True)
    try:
        session = manager.ensure_source(CameraStartOptions(
            **request.model_dump(exclude={"sources", "source"}), source=source,
        ))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return session.to_dict()


@router.post("/sync", summary="Đồng bộ bật/tắt camera ngay khi tích chọn")
def sync_cameras(request: SyncCamerasRequest) -> dict:
    _ensure_sources_active(request.sources)

    # Release any preview for local indices before starting AI
    for src in request.sources:
        parsed = parse_camera_source(src)
        if isinstance(parsed, int):
            preview_manager.stop(parsed, wait=True)

    options = CameraStartOptions(
        source="0",
        camera_name=request.camera_name,
        min_votes=request.min_votes,
        max_frames=request.max_frames,
        duration_seconds=request.duration_seconds,
        reconnect_attempts=request.reconnect_attempts,
        save_db=request.save_db,
        save_video=request.save_video,
        stream_max_fps=request.stream_max_fps,
        jpeg_quality=request.jpeg_quality,
        confidence_threshold=request.confidence_threshold,
        ocr_mode=request.ocr_mode,
        stride=request.stride,
    )
    try:
        sessions = manager.sync_sources(request.sources, options)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    primary = manager.current
    return {
        "ok": True,
        "session": primary.to_dict() if primary else None,
        "sessions": [s.to_dict() for s in sessions],
        "active_sources": [
            s.source_str for s in sessions if s.status not in TERMINAL_STATES
        ],
    }


@router.post("/update-config", summary="Áp dụng cấu hình camera tức thì khi thay đổi")
def update_camera_config(request: UpdateConfigRequest) -> dict:
    data = {k: v for k, v in request.model_dump().items() if v is not None}
    res = manager.update_config(**data)
    return res


@router.get("/status", summary="Trạng thái các phiên camera nhận diện")
def camera_status() -> dict:
    active_sessions = manager.active_sessions()
    all_sessions = manager.list_sessions()
    profiles = load_saved_cameras()
    for session in all_sessions:
        manager._bind_profile(session, profiles)
    active = len(active_sessions) > 0
    primary = manager.current
    return {
        "active": active,
        "session": primary.to_dict() if primary else None,
        "sessions": [s.to_dict() for s in all_sessions],
        "active_sources": [str(s.source) for s in active_sessions],
    }


@router.get("/records", summary="Biển số đã xác nhận từ tất cả camera đang chạy")
def camera_records() -> dict:
    return {"records": manager.records()}


@router.get("/replay/{session_id}/{name}", summary="Video tua lại của phiên camera")
def camera_replay(session_id: str, name: Literal["index.m3u8", "stream.mp4"]) -> Response:
    session = manager.get(session_id)
    path = session.replay.file(name) if session and session.id == session_id else None
    if path is None:
        raise HTTPException(status_code=404, detail="Phiên camera chưa có video tua lại.")
    headers = {"Cache-Control": "no-store"}
    if name == "index.m3u8":
        return Response(path.read_bytes(), media_type="application/vnd.apple.mpegurl", headers=headers)
    return FileResponse(path, media_type="video/mp4", headers=headers)


@router.get("/recordings", summary="Danh sách video nhận diện đã ghi từ camera")
def camera_recordings() -> list[dict]:
    return list_camera_recordings()


@router.get("/recordings/{recording_id}", summary="Video camera và các mốc nhận diện biển số")
def camera_recording(recording_id: str) -> dict:
    recording = get_camera_recording(recording_id)
    if recording is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy video camera đã lưu.")
    return recording


@router.get("/snapshot", summary="Ảnh JPEG nhận diện mới nhất")
def camera_snapshot(
    source: str | None = Query(None),
    session_id: str | None = Query(None),
) -> Response:
    session = None
    if session_id:
        session = manager.get(session_id)
        if session is None:
            raise HTTPException(status_code=404, detail=f"Camera session '{session_id}' not found")
    elif source is not None:
        session = manager.get(source)
        if session is None:
            raise HTTPException(status_code=404, detail=f"Camera source '{source}' not found")
    else:
        session = manager.current

    if session is None or not session.latest_jpeg:
        raise HTTPException(status_code=404, detail="No camera frame available")
    return Response(
        content=session.latest_jpeg,
        media_type="image/jpeg",
        headers={"X-Session-Id": session.id, "X-Session-Source": str(session.source)},
    )


@router.get("/stream", summary="Luồng MJPEG nhận diện AI trực tiếp")
def camera_stream(
    source: str | None = Query(None),
    session_id: str | None = Query(None),
) -> StreamingResponse:
    session = None
    if session_id:
        session = manager.get(session_id)
        if session is None:
            raise HTTPException(status_code=404, detail=f"Camera session '{session_id}' not found")
    elif source is not None:
        session = manager.get(source)
        if session is None:
            raise HTTPException(status_code=404, detail=f"Camera source '{source}' not found")
    else:
        session = manager.current

    if session is None:
        raise HTTPException(status_code=404, detail="No camera session")
    return StreamingResponse(
        session.mjpeg_frames(),
        media_type=f"multipart/x-mixed-replace; boundary={MJPEG_BOUNDARY.decode()}",
        headers={"X-Session-Id": session.id, "X-Session-Source": str(session.source)},
    )


@router.post("/test-stream", summary="Kiểm tra kết nối và luồng camera trước khi thêm")
def test_stream_endpoint(request: TestStreamRequest) -> dict:
    """Check whether a video stream (HTTP, RTSP, Webcam) is reachable and delivers frames."""
    return test_stream_connection(request.url, timeout=request.timeout_seconds)


@router.get("/configured", summary="Danh sách camera đã lưu trong hệ thống")
def get_configured_cameras_endpoint() -> dict:
    return {"cameras": load_saved_cameras()}


@router.post("/configured", summary="Thêm camera mới bằng link HTTP/RTSP")
def add_configured_camera_endpoint(payload: ConfiguredCameraCreate) -> dict:
    url = payload.source.strip()
    # The browser already probed the stream with a longer timeout; use the same
    # budget here so slow phone cameras (IP Webcam/DroidCam) are not rejected.
    test_res = test_stream_connection(url, timeout=15.0)
    if not test_res.get("connected"):
        raise HTTPException(
            status_code=400,
            detail=f"Không thể kết nối tới camera: {test_res.get('message', 'Không phản hồi')}",
        )

    # Store the URL that actually delivered frames (e.g. auto-added /video).
    working_url = normalize_stream_url(str(test_res.get("normalized_url") or url))
    w = test_res.get("width", 0)
    h = test_res.get("height", 0)
    fps = test_res.get("fps", 0.0)

    saved = save_camera(
        {
            "name": payload.name.strip(),
            "source": working_url or url,
            "camera_type": payload.camera_type,
            "location": payload.location,
            "resolution": f"{w}x{h}" if w > 0 else payload.resolution,
            "fps_limit": int(fps) if fps > 0 else payload.fps_limit,
        }
    )
    return {"ok": True, "camera": {**saved, "rtsp_url": saved.get("source", "")}}


@router.delete("/configured/{camera_id}", summary="Xóa camera đã lưu")
def delete_configured_camera_endpoint(camera_id: str) -> dict:
    profile = next((camera for camera in load_saved_cameras() if camera["id"] == camera_id), None)
    if profile:
        manager.reconcile_camera({**profile, "is_active": 0}, profile)
    success = remove_camera(camera_id)
    return {"ok": success}
