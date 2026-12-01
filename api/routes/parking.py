"""FastAPI router for Apartment Parking Lot Management & Camera Integration."""

import csv
import datetime
import io
from pathlib import Path
from typing import List, Optional
import cv2  # type: ignore
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.responses import StreamingResponse
import numpy as np  # type: ignore
try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
except ImportError:  # pragma: no cover
    openpyxl = None
from pydantic import BaseModel, Field

from api.camera_recordings import get_camera_recording
from api.parking_lane import parking_source_key
from config.settings import PARKING_DIR
from src.auth.dependencies import get_current_user, get_optional_user, require_guard_or_admin, require_admin
from src.database.repository import (
    confirm_camera_exit,
    create_parking_exception_wrapper,
    create_shift_handover,
    delete_parking_exception_wrapper,
    delete_resident_vehicle,
    dismiss_camera_exit,
    exception_kpis,
    get_camera,
    get_parking_dashboard_stats,
    get_parking_session,
    get_parking_exception_wrapper,
    get_shift_handover,
    list_parking_exceptions_wrapper,
    list_parking_sessions,
    list_residents,
    list_shift_handovers,
    notify_realtime,
    parking_shift_report,
    resolve_parking_exception_wrapper,
    upsert_camera,
    upsert_resident_vehicle,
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
from src.utils.source import is_camera_source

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


class ResidentVehicleCreate(BaseModel):
    id: Optional[str] = Field(None, description="Mã định danh cư dân", examples=["RES-001"])
    plate_number: str = Field(..., description="Biển số xe (VD: 51F-882.34)", examples=["51F-882.34"])
    plate_display: Optional[str] = Field(None, description="Biển số hiển thị", examples=["51F-882.34"])
    owner_name: str = Field(..., description="Họ tên cư dân chủ hộ", examples=["Trần Minh Đức"])
    apartment_number: str = Field(..., description="Số căn hộ", examples=["A12.05 - Tòa Sapphire"])
    phone_number: Optional[str] = Field("", description="Số điện thoại", examples=["0908123456"])
    vehicle_type: str = Field("car", description="Loại xe: car | motorcycle | electric_bike", examples=["car"])
    rfid_card_id: Optional[str] = Field(None, description="Mã thẻ từ RFID", examples=["RFID-987654"])
    monthly_fee: int = Field(1200000, description="Phí gửi xe hàng tháng (VNĐ)", examples=[1200000])
    registered_at: Optional[str] = Field(None, description="Ngày bắt đầu", examples=["2025-01-01"])
    expiry_date: Optional[str] = Field("2029-12-31", description="Ngày hết hạn vé tháng", examples=["2029-12-31"])
    status: str = Field("ACTIVE", description="ACTIVE | EXPIRED | LOCKED", examples=["ACTIVE"])
    notes: Optional[str] = Field("Cư dân chính chủ", description="Ghi chú", examples=["Cư dân chính chủ"])


class CheckInPayload(BaseModel):
    camera_id: str = Field("CAM-IN-01", description="Mã camera cổng vào", examples=["CAM-IN-01"])
    plate_number: Optional[str] = Field("51F-882.34", description="Biển số xe cần check-in", examples=["51F-882.34"])
    vehicle_type: str = Field("car", description="Loại phương tiện: car | motorcycle", examples=["car"])
    notes: Optional[str] = Field("Xe vào bãi", description="Ghi chú thêm", examples=["Xe vào bãi"])


class CheckOutPayload(BaseModel):
    camera_id: str = Field("CAM-OUT-01", description="Mã camera cổng ra", examples=["CAM-OUT-01"])
    plate_number: Optional[str] = Field("51F-882.34", description="Biển số xe cần check-out", examples=["51F-882.34"])
    vehicle_type: Optional[str] = Field(None, description="Loại phương tiện ghi nhận lúc ra (tùy chọn)", examples=["car"])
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


def _runtime_camera_status() -> dict[str, str]:
    """Map normalized camera source to its current live-AI session status."""
    try:
        # Imported lazily to avoid a module-level route circular import.
        from api.routes.camera import manager
    except Exception:
        return {}

    statuses: dict[str, str] = {}
    try:
        for session in manager.list_sessions():
            status = str(getattr(session, "status", "") or "")
            if status in {"stopped", "completed", "failed"}:
                continue
            for key in (getattr(session, "source", None), getattr(session, "source_str", None)):
                if key is None:
                    continue
                source = normalize_stream_url(str(key))
                if source:
                    statuses[source] = status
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
        runtime_status = runtime.get(normalize_stream_url(source))
        cameras.append(
            {
                **camera,
                "rtsp_url": source,
                "parking_enabled": int(bool(camera.get("parking_enabled"))),
                "in_use": runtime_status is not None,
                "runtime_status": runtime_status,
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
    return saved


@router.delete("/cameras/{camera_id}")
def remove_camera(
    camera_id: str,
    current_user=Depends(require_guard_or_admin),
):
    """Xóa camera khỏi cả MySQL và bản mirror JSON dùng cho Camera trực tiếp."""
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
    camera = get_camera(camera_id)
    if not camera:
        raise HTTPException(status_code=404, detail="Camera không tồn tại")

    frame = connector.capture_frame_from_camera(camera["rtsp_url"])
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
# 2. RESIDENT VEHICLES ENDPOINTS (Quản lý xe cư dân chung cư)
# ==============================================================================

@router.get("/residents")
def get_residents(
    q: Optional[str] = Query(None, description="Tìm theo biển số, họ tên chủ xe, hoặc căn hộ"),
    apartment: Optional[str] = Query(None, description="Lọc theo căn hộ (VD: A12.05)"),
    status: Optional[str] = Query(None, description="ACTIVE | EXPIRED | LOCKED"),
    current_user=Depends(get_current_user),
):
    """Danh sách biển số xe cư dân đăng ký vé tháng tại chung cư."""
    return list_residents(q=q, apartment=apartment, status=status)


@router.post("/residents")
def register_resident_vehicle(
    payload: ResidentVehicleCreate,
    current_user=Depends(require_guard_or_admin),
):
    """Đăng ký mới hoặc gia hạn vé xe cư dân cho căn hộ."""
    return upsert_resident_vehicle(payload.model_dump())


@router.delete("/residents/{resident_id}")
def unregister_resident_vehicle(
    resident_id: str,
    current_user=Depends(require_guard_or_admin),
):
    """Xóa thông tin đăng ký xe của cư dân."""
    success = delete_resident_vehicle(resident_id)
    if not success:
        raise HTTPException(status_code=404, detail="Không tìm thấy bản ghi xe cư dân")
    return {"status": "success", "message": "Đã xóa xe cư dân khỏi hệ thống"}


# ==============================================================================
# 2b. RESIDENT VEHICLES EXCEL IMPORT / EXPORT / TEMPLATE
# ==============================================================================

RESIDENT_TEMPLATE_HEADERS = [
    "plate_number",
    "owner_name",
    "apartment_number",
    "phone_number",
    "vehicle_type",
    "rfid_card_id",
    "monthly_fee",
    "expiry_date",
    "status",
    "notes",
]

RESIDENT_TEMPLATE_SAMPLE = {
    "plate_number": "51F-882.34",
    "owner_name": "Trần Minh Đức",
    "apartment_number": "A12.05 - Tòa Sapphire",
    "phone_number": "0908123456",
    "vehicle_type": "car",
    "rfid_card_id": "RFID-987654",
    "monthly_fee": 1200000,
    "expiry_date": "2029-12-31",
    "status": "ACTIVE",
    "notes": "Cư dân chính chủ",
}


def _build_resident_workbook(rows: list[dict]) -> "openpyxl.Workbook":
    if openpyxl is None:
        raise HTTPException(status_code=500, detail="Thiếu thư viện openpyxl trên server")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Resident Vehicles"

    header_fill = PatternFill("solid", fgColor="1D4ED8")
    header_font = Font(bold=True, color="FFFFFF")
    for col_idx, header in enumerate(RESIDENT_TEMPLATE_HEADERS, start=1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for r_idx, row in enumerate(rows, start=2):
        for col_idx, header in enumerate(RESIDENT_TEMPLATE_HEADERS, start=1):
            ws.cell(row=r_idx, column=col_idx, value=row.get(header))

    for col_idx, header in enumerate(RESIDENT_TEMPLATE_HEADERS, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = max(14, len(header) + 4)

    ws.freeze_panes = "A2"
    return wb


@router.get("/residents/template")
def download_resident_template(current_user=Depends(get_current_user)):
    """Tải file Excel mẫu để nhập danh sách xe cư dân."""
    wb = _build_resident_workbook([RESIDENT_TEMPLATE_SAMPLE])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="resident_vehicles_template.xlsx"'},
    )


@router.get("/residents/export")
def export_residents(current_user=Depends(require_guard_or_admin)):
    """Xuất toàn bộ danh sách xe cư dân ra file Excel."""
    rows = list_residents()
    data = []
    for r in rows:
        data.append({h: r.get(h) for h in RESIDENT_TEMPLATE_HEADERS})
    wb = _build_resident_workbook(data)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="resident_vehicles.xlsx"'},
    )


@router.post("/residents/import")
async def import_residents(
    file: UploadFile = File(...),
    current_user=Depends(require_guard_or_admin),
):
    """Nhập danh sách xe cư dân từ file Excel (.xlsx)."""
    if openpyxl is None:
        raise HTTPException(status_code=500, detail="Thiếu thư viện openpyxl trên server")
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ file .xlsx")

    content = await file.read()
    try:
        wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"Không đọc được file Excel: {exc}")

    ws = wb.active
    if ws is None or ws.max_row < 2:
        raise HTTPException(status_code=400, detail="File Excel trống hoặc thiếu dữ liệu")

    header = [str(c.value).strip() if c.value is not None else "" for c in ws[1]]
    col_index = {name: idx for idx, name in enumerate(header)}

    required = ["plate_number", "owner_name", "apartment_number"]
    for req_col in required:
        if req_col not in col_index:
            raise HTTPException(status_code=400, detail=f"Thiếu cột bắt buộc: {req_col}")

    imported = 0
    skipped = 0
    errors: list[str] = []
    for row_num in range(2, ws.max_row + 1):
        def cell(name: str):
            idx = col_index.get(name)
            if idx is None:
                return None
            return ws.cell(row=row_num, column=idx + 1).value

        plate = cell("plate_number")
        owner = cell("owner_name")
        apartment = cell("apartment_number")
        if plate is None and owner is None and apartment is None:
            continue  # empty row
        if not plate or not owner or not apartment:
            skipped += 1
            errors.append(f"Dòng {row_num}: thiếu plate_number/owner_name/apartment_number")
            continue
        try:
            data = {
                "plate_number": str(plate).strip(),
                "owner_name": str(owner).strip(),
                "apartment_number": str(apartment).strip(),
                "phone_number": (str(cell("phone_number")).strip() if cell("phone_number") is not None else ""),
                "vehicle_type": (str(cell("vehicle_type")).strip() if cell("vehicle_type") is not None else "car"),
                "rfid_card_id": (str(cell("rfid_card_id")).strip() if cell("rfid_card_id") is not None else None),
                "monthly_fee": int(cell("monthly_fee")) if cell("monthly_fee") is not None else 1200000,
                "expiry_date": (str(cell("expiry_date")).strip() if cell("expiry_date") is not None else "2029-12-31"),
                "status": (str(cell("status")).strip().upper() if cell("status") is not None else "ACTIVE"),
                "notes": (str(cell("notes")).strip() if cell("notes") is not None else ""),
            }
            upsert_resident_vehicle(data)
            imported += 1
        except Exception as exc:  # noqa: BLE001
            skipped += 1
            errors.append(f"Dòng {row_num}: {exc}")

    return {
        "status": "success",
        "imported": imported,
        "skipped": skipped,
        "errors": errors[:20],
    }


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
    ticket_type: Optional[str] = Query(None, description="RESIDENT | GUEST"),
    apartment: Optional[str] = Query(None, description="Lọc theo căn hộ"),
    limit: int = Query(100, ge=1, le=500),
    current_user=Depends(get_current_user),
):
    """Tra cứu lịch sử xe vào/ra và các xe đang gửi trong bãi."""
    return list_parking_sessions(
        status=status,
        plate=plate,
        ticket_type=ticket_type,
        apartment=apartment,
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
    lưu ảnh và thời gian xe vào, đối chiếu căn hộ cư dân.
    """
    try:
        session = connector.process_camera_entry(
            camera_id=payload.camera_id,
            fallback_plate=payload.plate_number,
            notes=payload.notes,
            vehicle_type=payload.vehicle_type,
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
    vehicle_type: str = Form("car"),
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
            vehicle_type=vehicle_type,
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
            vehicle_type=payload.vehicle_type,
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
    vehicle_type: Optional[str] = Form(None),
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
            vehicle_type=vehicle_type,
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


@router.get("/database/status")
def get_database_connection_status(current_user=Depends(require_admin)):
    """Kiểm tra trạng thái kết nối trực tiếp tới SQL Server / MySQL trong src và thống kê số lượng dữ liệu các bảng."""
    from src.database.connection import check_db_status
    return check_db_status()


# ==============================================================================
# 4. PARKING EXCEPTION QUEUE (Hàng chờ xử lý ngoại lệ bảo vệ)
# ==============================================================================

class ParkingExceptionCreate(BaseModel):
    exception_type: str = Field(
        "UNREADABLE_PLATE",
        description="Loại ngoại lệ: UNREADABLE_PLATE | MULTIPLE_MATCHES | EXIT_WITHOUT_ENTRY | LOST_TICKET | PLATE_MISMATCH | MANUAL_CORRECTION",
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
    writer.writerow(["  - Cư dân", report["entries"]["resident"]])
    writer.writerow(["  - Khách", report["entries"]["guest"]])
    writer.writerow(["Lượt ra", report["exits"]["count"]])
    writer.writerow(["  - Cư dân", report["exits"]["resident"]])
    writer.writerow(["  - Khách", report["exits"]["guest"]])
    writer.writerow(["Xe còn trong bãi", report["open_count"]])
    writer.writerow(["Doanh thu đã thu (VNĐ)", report["revenue"]["paid_vnd"]])
    writer.writerow(["Số lượt đã thu", report["revenue"]["paid_count"]])
    writer.writerow(["Lượt cư dân miễn phí", report["revenue"]["free_resident_count"]])
    writer.writerow(["Lượt khách chưa thu", report["revenue"]["unpaid_count"]])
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
    writer.writerow(["Xe còn mở", "Biển số", "Giờ vào", "Loại vé", "Cổng vào"])
    for session in report["open_sessions"]:
        writer.writerow([
            session["id"], session["plate_display"], session["entry_time"],
            session["ticket_type"], session.get("entry_gate_name") or "",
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
