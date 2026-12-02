"""FastAPI router for Apartment Parking Lot Management & Camera Integration."""

import csv
import datetime
import io
from typing import List, Optional
import cv2  # type: ignore
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
import numpy as np  # type: ignore
from pydantic import BaseModel, Field

from api.camera_recordings import get_camera_recording
from api.parking_lane import parking_source_key
from api.camera_manager import CameraStartOptions
from api.routes.camera import SyncCamerasRequest, manager as camera_manager
from config.settings import PARKING_DIR
from src.auth.dependencies import get_current_user, get_optional_user, require_guard_or_admin
from src.database.repository import (
    confirm_camera_exit,
    create_parking_exception_wrapper,
    create_shift_handover,
    delete_parking_exception_wrapper,
    dismiss_camera_exit,
    exception_kpis,
    get_camera,
    get_parking_dashboard_stats,
    get_parking_session,
    get_parking_exception_wrapper,
    get_shift_handover,
    list_parking_exceptions_wrapper,
    list_parking_sessions,
    list_shift_handovers,
    notify_realtime,
    parking_shift_report,
    resolve_parking_exception_wrapper,
    upsert_camera,
)
from src.pipeline.camera_connector import CameraConnector
from src.utils.camera_store import (
    load_saved_cameras,
    normalize_stream_url,
    remove_camera as remove_saved_camera,
    sync_camera_snapshot,
    test_stream_connection,
)
from src.utils.plate_validator import format_vietnamese_plate, normalize_plate
from src.utils.source import is_camera_source, parse_camera_source

router = APIRouter(prefix="/parking")

# Reusable camera connector instance
connector = CameraConnector()


# ==============================================================================
# Pydantic Request & Response Schemas
# ==============================================================================

class CameraCreateUpdate(BaseModel):
    id: Optional[str] = Field(None, description="Mã camera (tự sinh nếu để trống)", examples=["CAM-IN-01"])
    name: str = Field(..., description="Tên camera cổng", examples=["Camera Cổng Vào Làn 1 - Sảnh Chính"])
    camera_type: str = Field("ENTRY", description="ENTRY: Làn vào | EXIT: Làn ra | TWO_WAY: 2 chiều", examples=["ENTRY"])
    rtsp_url: str = Field("0", description="Luồng RTSP IP hoặc '0' cho webcam máy tính", examples=["0"])
    location: str = Field("Cổng chính", description="Vị trí lắp đặt", examples=["Cổng chính - Làn 1"])
    resolution: str = Field("1920x1080", description="Độ phân giải", examples=["1920x1080"])
    fps_limit: int = Field(25, description="Giới hạn FPS xử lý", examples=[25])
    is_active: int = Field(1, description="1: Kích hoạt, 0: Tạm dừng", examples=[1])
    parking_enabled: Optional[bool] = None
    two_way_entry_sign: str = Field(
        "down",
        description="Camera hai chiều: hướng xe vào (up | down | left | right). Xe đi ngược lại là lượt ra.",
        examples=["down"],
    )


class CheckInPayload(BaseModel):
    camera_id: str = Field("CAM-IN-01", description="Mã camera cổng vào", examples=["CAM-IN-01"])
    plate_number: Optional[str] = Field("51F-882.34", description="Biển số xe cần check-in", examples=["51F-882.34"])
    notes: Optional[str] = Field("Xe vào bãi", description="Ghi chú thêm", examples=["Xe vào bãi"])


class CheckOutPayload(BaseModel):
    camera_id: str = Field("CAM-OUT-01", description="Mã camera cổng ra", examples=["CAM-OUT-01"])
    plate_number: Optional[str] = Field("51F-882.34", description="Biển số xe cần check-out", examples=["51F-882.34"])
    session_id: Optional[str] = Field(None, description="Mã phiên gửi xe (tùy chọn)", examples=[None])
    notes: Optional[str] = Field("Xe ra bình thường", description="Ghi chú xuất bãi", examples=["Xe ra bình thường"])


class ConfirmCameraExitPayload(BaseModel):
    record_id: str = Field(min_length=1, max_length=64)
    payment_confirmed: bool = False


# ==============================================================================
# 1. CAMERAS MANAGEMENT ENDPOINTS
# ==============================================================================

def _camera_source(record: Optional[dict]) -> str:
    return str((record or {}).get("rtsp_url") or (record or {}).get("source") or "").strip()


def _runtime_camera_status() -> dict[str, dict]:
    """Map normalized camera source to its current live-AI session status."""
    try:
        # Imported lazily to avoid a module-level route circular import.
        from api.routes.camera import manager
    except Exception:
        return {}

    statuses: dict[str, dict] = {}
    try:
        for session in manager.list_sessions():
            status = str(getattr(session, "status", "") or "")
            for key in (getattr(session, "source", None), getattr(session, "source_str", None)):
                if key is None:
                    continue
                source = normalize_stream_url(str(key))
                if source:
                    statuses[source] = {"status": status, "session_id": session.id, "error": session.error}
    except Exception:
        pass
    return statuses


@router.get("/cameras")
def get_all_cameras(
    camera_type: Optional[str] = Query(None, description="Lọc theo loại: ENTRY | EXIT"),
    is_active: Optional[int] = Query(None, description="Lọc theo trạng thái kích hoạt"),
    current_user=Depends(get_current_user),
):
    """Lấy danh sách camera đã cấu hình, dùng chung nguồn với trang Camera trực tiếp."""
    runtime = _runtime_camera_status()
    cameras = []
    for camera in load_saved_cameras():
        source = _camera_source(camera)
        runtime_info = runtime.get(normalize_stream_url(source), {})
        runtime_status = runtime_info.get("status")
        cameras.append(
            {
                **camera,
                "rtsp_url": source,
                "parking_enabled": int(bool(camera.get("parking_enabled"))),
                "in_use": runtime_status in {"starting", "running", "stopping"},
                "runtime_status": runtime_status,
                "runtime_session_id": runtime_info.get("session_id"),
                "runtime_error": runtime_info.get("error"),
            }
        )

    if camera_type and camera_type != "ALL":
        cameras = [item for item in cameras if item.get("camera_type") == camera_type]
    if is_active is not None:
        cameras = [item for item in cameras if int(item.get("is_active") or 0) == int(is_active)]
    return cameras


@router.post("/cameras")
def create_or_update_camera(
    payload: CameraCreateUpdate,
    current_user=Depends(require_guard_or_admin),
):
    """Thêm mới hoặc cập nhật camera và đồng bộ ngay sang trang Camera trực tiếp.

    Khi bật camera, backend xác minh luồng thật trước khi lưu (trừ trường hợp
    camera đang bật và URL không đổi). Nhờ vậy giao diện không còn báo
    "hoạt động" cho một URL chưa từng kết nối được.
    """
    camera = payload.model_dump()
    is_active_explicit = "is_active" in payload.model_fields_set
    requested_source = str(payload.rtsp_url or "").strip()
    normalized_source = normalize_stream_url(requested_source)
    if not requested_source:
        raise HTTPException(status_code=422, detail="Vui lòng nhập luồng camera.")
    if not is_camera_source(normalized_source):
        raise HTTPException(
            status_code=422,
            detail="Nguồn camera phải là webcam số hoặc URL HTTP/RTSP hợp lệ.",
        )

    camera_id = str(payload.id or "").strip()
    saved_cameras = load_saved_cameras()
    previous = None
    if camera_id:
        previous = get_camera(camera_id) or next(
            (item for item in saved_cameras if str(item.get("id")) == camera_id),
            None,
        )

    source_key = parking_source_key(normalized_source)
    duplicate = next(
        (
            item
            for item in saved_cameras
            if parking_source_key(_camera_source(item)) == source_key
            and (not camera_id or str(item.get("id")) != camera_id)
        ),
        None,
    )
    if duplicate:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Nguồn camera đã được gán cho '{duplicate.get('name')}' "
                f"({duplicate.get('id')}). Hãy sửa camera đó thay vì thêm trùng."
            ),
        )

    if camera.get("parking_enabled") is None and previous is not None:
        camera["parking_enabled"] = bool(previous.get("parking_enabled"))

    if camera["parking_enabled"]:
        if payload.camera_type not in {"ENTRY", "EXIT", "TWO_WAY"} or not is_camera_source(source_key):
            raise HTTPException(
                status_code=422,
                detail="Chọn làn vào, làn ra hoặc camera hai chiều và cung cấp luồng camera hợp lệ.",
            )
        if payload.two_way_entry_sign not in {"up", "down", "left", "right"}:
            raise HTTPException(status_code=422, detail="Hướng xe vào phải là up, down, left hoặc right.")
        camera["rtsp_url"] = source_key
    else:
        camera["rtsp_url"] = normalized_source

    if camera_id:
        camera["id"] = camera_id

    # An edit that omits is_active must not silently re-activate a paused camera.
    if previous is not None and not is_active_explicit:
        camera["is_active"] = int(previous.get("is_active") or 0)

    test_result = None
    if int(camera.get("is_active") or 0) == 1:
        target_source = normalize_stream_url(str(camera["rtsp_url"]))
        previous_source = normalize_stream_url(_camera_source(previous))
        previous_active = int((previous or {}).get("is_active") or 0)
        needs_test = previous is None or previous_source != target_source or previous_active == 0
        # Legacy/API callers omit is_active and rely on the default; the UI always
        # sends it. Verify only an explicit activation or an already-active camera
        # so automated setup can still persist a profile without a live stream.
        should_verify = is_active_explicit or previous_active == 1
        if needs_test and should_verify:
            test_result = test_stream_connection(target_source, timeout=8.0)
            if not test_result.get("connected"):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "Không thể bật camera vì chưa kiểm tra được tín hiệu: "
                        f"{test_result.get('message', 'không phản hồi')}. "
                        "Hãy kiểm tra nguồn/URL hoặc tắt 'Kích hoạt camera' để lưu cấu hình."
                    ),
                )
            working_source = normalize_stream_url(
                str(test_result.get("normalized_url") or target_source)
            )
            if working_source:
                camera["rtsp_url"] = working_source

    saved = upsert_camera(camera)
    record = sync_camera_snapshot(saved, persist_db=False)
    saved["source"] = record["source"]
    saved["rtsp_url"] = record["source"] or saved.get("rtsp_url")
    saved["parking_enabled"] = record["parking_enabled"]
    saved["two_way_entry_sign"] = record["two_way_entry_sign"]
    saved["created_at"] = record.get("created_at") or saved.get("created_at")
    saved["updated_at"] = record.get("updated_at") or saved.get("updated_at")
    saved["connection"] = test_result
    camera_manager.reconcile_camera(record, previous)
    return saved


def _managed_camera(camera_id: str) -> dict:
    camera = next((item for item in load_saved_cameras() if item["id"] == camera_id), None)
    if camera is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy camera.")
    return camera


@router.post("/cameras/{camera_id}/start")
def start_managed_camera(
    camera_id: str,
    payload: SyncCamerasRequest,
    current_user=Depends(require_guard_or_admin),
):
    camera = _managed_camera(camera_id)
    if not camera["is_active"]:
        raise HTTPException(status_code=409, detail="Camera đang tạm dừng trong cấu hình.")
    source = parking_source_key(_camera_source(camera))
    from api.routes.camera import preview_manager

    parsed = parse_camera_source(source)
    if isinstance(parsed, int):
        preview_manager.stop(parsed, wait=True)
    options = payload.model_dump(exclude={"sources", "camera_name"})
    try:
        session = camera_manager.ensure_source(CameraStartOptions(
            source=source, camera_name=camera["name"], **options,
        ))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return session.to_dict()


@router.post("/cameras/{camera_id}/stop")
def stop_managed_camera(camera_id: str, current_user=Depends(require_guard_or_admin)):
    camera = _managed_camera(camera_id)
    camera_manager.reconcile_camera({**camera, "is_active": 0}, camera)
    return {"ok": True}


@router.delete("/cameras/{camera_id}")
def remove_camera(
    camera_id: str,
    current_user=Depends(require_guard_or_admin),
):
    """Xóa camera khỏi cả MySQL và bản mirror JSON dùng cho Camera trực tiếp."""
    camera = _managed_camera(camera_id)
    camera_manager.reconcile_camera({**camera, "is_active": 0}, camera)
    success = remove_saved_camera(camera_id)
    if not success:
        raise HTTPException(status_code=404, detail="Không tìm thấy camera để xóa")
    return {"status": "success", "message": f"Đã xóa camera {camera_id}"}


@router.post("/cameras/{camera_id}/test")
def test_camera(
    camera_id: str,
    current_user=Depends(require_guard_or_admin),
):
    """Kiểm tra tín hiệu kết nối thực tế tới Camera IP / RTSP / Webcam."""
    camera = get_camera(camera_id) or next(
        (item for item in load_saved_cameras() if str(item.get("id")) == camera_id),
        None,
    )
    if not camera:
        raise HTTPException(status_code=404, detail="Camera không tồn tại")

    source = _camera_source(camera)
    result = test_stream_connection(source, timeout=10.0)
    return {
        "camera_id": camera_id,
        "name": camera.get("name") or "Camera",
        "rtsp_url": source,
        "connected": bool(result.get("connected")),
        "message": result.get("message") or "",
        "width": result.get("width", 0),
        "height": result.get("height", 0),
        "fps": result.get("fps", 0),
        "normalized_url": result.get("normalized_url") or source,
    }


@router.get("/cameras/{camera_id}/snapshot")
def get_camera_snapshot(
    camera_id: str,
    current_user=Depends(get_current_user),
):
    """Chụp 1 khung hình JPEG trực tiếp từ Camera để xem trước trên giao diện."""
    camera = _managed_camera(camera_id)
    for session in camera_manager.active_sessions():
        if parking_source_key(session.source_str) == parking_source_key(_camera_source(camera)):
            if not session.latest_jpeg:
                raise HTTPException(status_code=503, detail="Camera đang khởi động, chưa có khung hình.")
            return Response(content=session.latest_jpeg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    frame = connector.capture_frame_from_camera(_camera_source(camera))
    if frame is None:
        raise HTTPException(
            status_code=503,
            detail=f"Không lấy được khung hình từ camera {camera['name']} ({camera['rtsp_url']})",
        )

    encoded, buffer = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
    if not encoded:
        raise HTTPException(status_code=500, detail="Không thể mã hóa ảnh từ camera")

    return Response(
        content=buffer.tobytes(),
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store, max-age=0"},
    )


# ==============================================================================
# 3. PARKING SESSIONS & VEHICLE ENTRY / EXIT (Luồng xe vào / xe ra)
# ==============================================================================

@router.get("/stats")
def get_parking_stats(current_user=Depends(get_current_user)):
    """Lấy thống kê bãi xe chung cư: xe đang đỗ, lượt vào/ra hôm nay, doanh thu."""
    return get_parking_dashboard_stats()


@router.get("/sessions")
def get_parking_sessions(
    status: Optional[str] = Query(None, description="PARKED (đang trong bãi) | COMPLETED (đã ra)"),
    plate: Optional[str] = Query(None, description="Tìm theo biển số xe"),
    limit: int = Query(100, ge=1, le=500),
    current_user=Depends(get_current_user),
):
    """Tra cứu lịch sử xe vào/ra và các xe đang gửi trong bãi."""
    return list_parking_sessions(
        status=status,
        plate=plate,
        limit=limit,
    )


@router.get("/sessions/{session_id}")
def get_parking_session_detail(
    session_id: str,
    current_user=Depends(get_current_user),
):
    """Xem chi tiết 1 phiên gửi xe kèm ảnh chụp lúc vào và ảnh chụp lúc ra."""
    session = get_parking_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên gửi xe")
    for direction in ("entry", "exit"):
        recording_id = session.get(f"{direction}_recording_id")
        recording = get_camera_recording(recording_id, include_records=False) if recording_id else None
        session[f"{direction}_video_url"] = recording["processed_video_url"] if recording else None
    return session


@router.post("/sessions/{session_id}/confirm-exit")
def confirm_exit_from_camera(
    session_id: str,
    payload: ConfirmCameraExitPayload,
    current_user=Depends(require_guard_or_admin),
):
    try:
        confirm_camera_exit(session_id, payload.record_id, payload.payment_confirmed)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên gửi xe") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return get_parking_session_detail(session_id, current_user)


@router.post("/sessions/{session_id}/dismiss-exit")
def dismiss_exit_from_camera(
    session_id: str,
    payload: ConfirmCameraExitPayload,
    current_user=Depends(require_guard_or_admin),
):
    try:
        dismiss_camera_exit(session_id, payload.record_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên gửi xe") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return get_parking_session_detail(session_id, current_user)


@router.post("/check-in")
def check_in_by_trigger(
    payload: CheckInPayload,
    current_user=Depends(require_guard_or_admin),
):
    """Ghi nhận xe đi vào bãi qua tín hiệu trigger / kết nối camera.

    Hệ thống chụp 1 tấm ảnh từ camera làn vào, nhận dạng biển số,
    lưu ảnh, biển số và thời gian xe vào.
    """
    try:
        session = connector.process_camera_entry(
            camera_id=payload.camera_id,
            fallback_plate=payload.plate_number,
            notes=payload.notes,
        )
        return {
            "status": "success",
            "message": "Ghi nhận xe vào bãi thành công",
            "data": session,
        }
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi khi xử lý xe vào bãi: {str(e)}")


@router.post("/check-in/upload")
async def check_in_by_image_upload(
    camera_id: str = Form("CAM-IN-01"),
    plate_number: Optional[str] = Form(None),
    notes: Optional[str] = Form(None),
    file: UploadFile = File(...),
    current_user=Depends(require_guard_or_admin),
):
    """Chụp / Tải lên 1 tấm ảnh xe vào từ camera hoặc thiết bị di động."""
    contents = await file.read()
    nparr = np.frombuffer(contents, np.uint8)
    frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

    if frame is None:
        raise HTTPException(status_code=422, detail="Tệp tải lên không phải là ảnh hợp lệ")

    try:
        session = connector.process_camera_entry(
            camera_id=camera_id,
            frame=frame,
            fallback_plate=plate_number,
            notes=notes or f"Tải lên từ thiết bị: {file.filename}",
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return {
        "status": "success",
        "message": "Đã chụp ảnh xe vào và lưu cơ sở dữ liệu",
        "data": session,
    }


@router.post("/check-out")
def check_out_by_trigger(payload: CheckOutPayload):
    """Ghi nhận xe đi ra bãi qua camera làn ra.

    Hệ thống chụp 1 tấm ảnh lúc ra, nhận diện biển số, tính thời gian đỗ,
    tính cước phí và đối chiếu so khớp với ảnh chụp lúc vào.
    """
    try:
        session = connector.process_camera_exit(
            camera_id=payload.camera_id,
            fallback_plate=payload.plate_number,
            session_id=payload.session_id,
            notes=payload.notes,
        )
        return {
            "status": "success",
            "message": "Ghi nhận xe ra bãi thành công",
            "data": session,
        }
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi khi xử lý xe ra bãi: {str(e)}")


@router.post("/check-out/upload")
async def check_out_by_image_upload(
    camera_id: str = Form("CAM-OUT-01"),
    plate_number: Optional[str] = Form(None),
    session_id: Optional[str] = Form(None),
    notes: Optional[str] = Form(None),
    file: UploadFile = File(...),
    current_user=Depends(require_guard_or_admin),
):
    """Chụp / Tải lên 1 tấm ảnh xe ra từ camera để hoàn tất thanh toán và rời bãi."""
    contents = await file.read()
    nparr = np.frombuffer(contents, np.uint8)
    frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

    if frame is None:
        raise HTTPException(status_code=422, detail="Tệp tải lên không phải là ảnh hợp lệ")

    try:
        session = connector.process_camera_exit(
            camera_id=camera_id,
            frame=frame,
            fallback_plate=plate_number,
            session_id=session_id,
            notes=notes or f"Tải lên lúc ra: {file.filename}",
        )
        return {
            "status": "success",
            "message": "Đã ghi nhận xe ra và đối soát biển số",
            "data": session,
        }
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi khi xử lý xe ra bãi: {str(e)}")


# ==============================================================================
# 4. PARKING EXCEPTION QUEUE (Hàng chờ xử lý ngoại lệ bảo vệ)
# ==============================================================================

class ParkingExceptionCreate(BaseModel):
    exception_type: str = Field(
        "UNREADABLE_PLATE",
        description="Loại ngoại lệ: UNREADABLE_PLATE | MULTIPLE_MATCHES | EXIT_WITHOUT_ENTRY | PLATE_MISMATCH | MANUAL_CORRECTION",
        examples=["EXIT_WITHOUT_ENTRY"],
    )
    plate_number: str = Field(..., description="Biển số gốc phát hiện", examples=["51F12345"])
    plate_display: str = Field(..., description="Biển số hiển thị gốc", examples=["51F-123.45"])
    direction: str = Field("EXIT", description="ENTRY hoặc EXIT", examples=["EXIT"])
    gate_name: Optional[str] = Field(None, description="Tên cổng / làn xe", examples=["Cổng Ra Làn 1"])
    camera_id: Optional[str] = Field(None, description="Mã camera phát hiện", examples=["CAM-OUT-01"])
    session_id: Optional[str] = Field(None, description="Mã phiên gửi xe liên kết (nếu có)", examples=["PARK-20260101-XXXX"])
    original_image_url: Optional[str] = Field(None, description="URL ảnh bằng chứng gốc", examples=["/static/parking/2026-01-01/EXIT_51F12345_xxx_full.jpg"])


class ParkingExceptionResolve(BaseModel):
    corrected_plate_number: Optional[str] = Field(None, description="Biển số đã sửa (nếu sai)", examples=["51F12346"])
    correction_reason: str = Field(..., description="Lý do bảo vệ xử lý", examples=["Biển số bị che phần đuôi, sửa từ ghi lại video"])
    resolved_by: str = Field(..., description="Tên bảo vệ xử lý", examples=["Nguyễn Văn A"])
    status: str = Field("RESOLVED", description="RESOLVED hoặc REJECTED", examples=["RESOLVED"])


@router.get("/exceptions", summary="Danh sách ngoại lệ bãi xe cần bảo vệ xử lý")
def get_parking_exceptions(
    status: Optional[str] = Query(None, description="Lọc theo trạng thái: PENDING | RESOLVED | REJECTED | ALL"),
    exception_type: Optional[str] = Query(None, description="Lọc theo loại ngoại lệ"),
    gate_name: Optional[str] = Query(None, description="Lọc theo tên cổng"),
    limit: int = Query(100, ge=1, le=500, description="Số bản ghi tối đa"),
    current_user=Depends(get_current_user),
):
    """Lấy hàng chờ ngoại lệ: biển đọc sai, lượt ra không tìm lượt vào, mất vé, sai biển, v.v."""
    return list_parking_exceptions_wrapper(
        status=status,
        exception_type=exception_type,
        gate_name=gate_name,
        limit=limit,
    )


@router.post("/exceptions", summary="Tạo bản ghi ngoại lệ mới (tự động từ AI hoặc thủ công)")
def create_parking_exception(
    payload: ParkingExceptionCreate,
    current_user=Depends(require_guard_or_admin),
):
    """AI hoặc bảo vệ tạo bản ghi ngoại lệ cần xem xét duyệt."""
    try:
        return create_parking_exception_wrapper(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.get("/exceptions/stats", summary="Thống kê ngoại lệ theo trạng thái cho dashboard")
def get_exception_stats(current_user=Depends(get_current_user)):
    """Số lượng ngoại lệ đang chờ, đã xử lý, đã từ chối, tổng cộng."""
    return exception_kpis()


@router.get("/exceptions/{exception_id}", summary="Chi tiết 1 bản ghi ngoại lệ")
def get_parking_exception_detail(
    exception_id: str,
    current_user=Depends(get_current_user),
):
    exc = get_parking_exception_wrapper(exception_id)
    if not exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy bản ghi ngoại lệ")
    return exc


@router.put("/exceptions/{exception_id}/resolve", summary="Bảo vệ xử lý và giải quyết ngoại lệ")
def resolve_parking_exception(
    exception_id: str,
    payload: ParkingExceptionResolve,
    current_user=Depends(require_guard_or_admin),
):
    """Bảo vệ sửa biển số, ghi lý do, xác nhận đã xử lý hoặc từ chối bản ghi."""
    try:
        return resolve_parking_exception_wrapper(
            exception_id=exception_id,
            corrected_plate_number=payload.corrected_plate_number,
            correction_reason=payload.correction_reason,
            resolved_by=payload.resolved_by,
            status=payload.status,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.delete("/exceptions/{exception_id}", summary="Xóa / từ chối một bản ghi ngoại lệ")
def delete_parking_exception(
    exception_id: str,
    current_user=Depends(require_guard_or_admin),
):
    success = delete_parking_exception_wrapper(exception_id)
    if not success:
        raise HTTPException(status_code=404, detail="Không tìm thấy bản ghi ngoại lệ để xóa")
    notify_realtime("parking_exception_deleted", {"exception_id": exception_id})
    notify_realtime("kpis_updated")
    return {"status": "success", "deleted": True, "exception_id": exception_id}


# ==============================================================================
# 5. BÀN GIAO CA & ĐỐI SOÁT DOANH THU (Shift Handover)
# ==============================================================================

class ShiftHandoverCreate(BaseModel):
    shift_name: str = Field("Ca trực", description="Tên ca, ví dụ: Ca sáng 06:00-14:00", examples=["Ca sáng"])
    started_at: Optional[str] = Field(None, description="Bắt đầu ca (YYYY-MM-DD HH:MM:SS hoặc ISO)", examples=["2026-11-28 06:00:00"])
    ended_at: Optional[str] = Field(None, description="Kết thúc ca (mặc định: hiện tại)", examples=["2026-11-28 14:00:00"])
    opened_by: Optional[str] = Field(None, description="Người mở ca", examples=["Bảo vệ A"])
    closed_by: str = Field(..., description="Người bàn giao / chốt ca", examples=["Bảo vệ B"])
    notes: Optional[str] = Field(None, description="Ghi chú chênh lệch, sự cố trong ca")


@router.get("/shifts/report", summary="Báo cáo đối soát một ca: lượt vào/ra, doanh thu, miễn phí")
def get_shift_report(
    started_at: Optional[str] = Query(None, description="Bắt đầu ca (mặc định: 12 giờ trước)"),
    ended_at: Optional[str] = Query(None, description="Kết thúc ca (mặc định: hiện tại)"),
    current_user=Depends(get_current_user),
):
    try:
        return parking_shift_report(started_at, ended_at)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.get("/shifts/report/export", summary="Xuất CSV báo cáo ca để bàn giao")
def export_shift_report(
    started_at: Optional[str] = Query(None),
    ended_at: Optional[str] = Query(None),
    current_user=Depends(get_current_user),
):
    try:
        report = parking_shift_report(started_at, ended_at)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    window = report["window"]
    writer.writerow(["BÁO CÁO BÀN GIAO CA BÃI XE"])
    writer.writerow(["Từ", window["started_at"], "Đến", window["ended_at"]])
    writer.writerow([])
    writer.writerow(["Chỉ số", "Giá trị"])
    writer.writerow(["Lượt vào", report["entries"]["count"]])
    writer.writerow(["Lượt ra", report["exits"]["count"]])
    writer.writerow(["Xe còn trong bãi", report["open_count"]])
    writer.writerow(["Doanh thu đã thu (VNĐ)", report["revenue"]["paid_vnd"]])
    writer.writerow(["Số lượt đã thu", report["revenue"]["paid_count"]])
    writer.writerow(["Lượt miễn phí", report["revenue"]["free_count"]])
    writer.writerow(["Lượt chưa thu", report["revenue"]["unpaid_count"]])
    writer.writerow(["Lượt lệch biển vào/ra", report["revenue"]["plate_mismatch_count"]])
    writer.writerow(["Ngoại lệ đang chờ", report["exceptions"]["pending"]])
    writer.writerow([])
    writer.writerow(["Cổng vào", "Số lượt"])
    for gate in report["entries"]["by_gate"]:
        writer.writerow([gate["gate_name"], gate["count"]])
    writer.writerow([])
    writer.writerow(["Cổng ra", "Số lượt"])
    for gate in report["exits"]["by_gate"]:
        writer.writerow([gate["gate_name"], gate["count"]])
    writer.writerow([])
    writer.writerow(["Xe còn mở", "Biển số", "Giờ vào", "Cổng vào"])
    for session in report["open_sessions"]:
        writer.writerow([
            session["id"], session["plate_display"], session["entry_time"],
            session.get("entry_gate_name") or "",
        ])

    filename = f"shift_report_{window['started_at'][:10]}_{window['ended_at'][:10]}.csv"
    return Response(
        content="\ufeff" + buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/shifts/handover", summary="Chốt số liệu và lưu biên bản bàn giao ca")
def create_shift(
    payload: ShiftHandoverCreate,
    current_user=Depends(require_guard_or_admin),
):
    try:
        return create_shift_handover(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.get("/shifts", summary="Lịch sử bàn giao ca")
def get_shifts(
    limit: int = Query(50, ge=1, le=200),
    current_user=Depends(get_current_user),
):
    return list_shift_handovers(limit=limit)


@router.get("/shifts/{shift_id}", summary="Chi tiết một biên bản bàn giao ca")
def get_shift(
    shift_id: str,
    current_user=Depends(get_current_user),
):
    shift = get_shift_handover(shift_id)
    if not shift:
        raise HTTPException(status_code=404, detail="Không tìm thấy biên bản bàn giao ca")
    return shift
