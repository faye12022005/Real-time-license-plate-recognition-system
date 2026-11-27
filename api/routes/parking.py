"""FastAPI router for Apartment Parking Lot Management & Camera Integration."""

import datetime
import io
from pathlib import Path
from typing import List, Optional
import cv2  # type: ignore
from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile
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
from src.database.repository import (
    confirm_camera_exit,
    delete_camera,
    delete_resident_vehicle,
    dismiss_camera_exit,
    get_camera,
    get_parking_dashboard_stats,
    get_parking_session,
    list_cameras,
    list_parking_sessions,
    list_residents,
    upsert_camera,
    upsert_resident_vehicle,
)
from src.pipeline.camera_connector import CameraConnector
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

@router.get("/cameras")
def get_all_cameras(
    camera_type: Optional[str] = Query(None, description="Lọc theo loại: ENTRY | EXIT"),
    is_active: Optional[int] = Query(None, description="Lọc theo trạng thái kích hoạt"),
):
    """Lấy danh sách tất cả camera làn xe trong chung cư."""
    return list_cameras(camera_type=camera_type, is_active=is_active)


@router.post("/cameras")
def create_or_update_camera(payload: CameraCreateUpdate):
    """Thêm mới hoặc cập nhật thông tin Camera / Luồng RTSP."""
    camera = payload.model_dump()
    if camera["parking_enabled"] is None and payload.id:
        camera["parking_enabled"] = bool((get_camera(payload.id) or {}).get("parking_enabled"))
    if camera["parking_enabled"]:
        source = parking_source_key(payload.rtsp_url)
        if payload.camera_type not in {"ENTRY", "EXIT"} or not is_camera_source(source):
            raise HTTPException(status_code=422, detail="Chọn một làn vào hoặc ra và cung cấp luồng camera hợp lệ.")
        if any(
            existing["id"] != payload.id and parking_source_key(existing["rtsp_url"]) == source
            for existing in list_cameras(parking_enabled=True)
        ):
            raise HTTPException(status_code=409, detail="Nguồn này đã được gán để ghi nhận phiên tại một làn khác.")
        camera["rtsp_url"] = source
    return upsert_camera(camera)


@router.delete("/cameras/{camera_id}")
def remove_camera(camera_id: str):
    """Xóa cấu hình camera."""
    success = delete_camera(camera_id)
    if not success:
        raise HTTPException(status_code=404, detail="Không tìm thấy camera để xóa")
    return {"status": "success", "message": f"Đã xóa camera {camera_id}"}


@router.post("/cameras/{camera_id}/test")
def test_camera(camera_id: str):
    """Kiểm tra tín hiệu kết nối thực tế tới Camera IP / RTSP / Webcam."""
    camera = get_camera(camera_id)
    if not camera:
        raise HTTPException(status_code=404, detail="Camera không tồn tại")

    success, msg = CameraConnector.test_connection(camera["rtsp_url"])
    return {
        "camera_id": camera_id,
        "name": camera["name"],
        "rtsp_url": camera["rtsp_url"],
        "connected": success,
        "message": msg,
    }


@router.get("/cameras/{camera_id}/snapshot")
def get_camera_snapshot(camera_id: str):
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
):
    """Danh sách biển số xe cư dân đăng ký vé tháng tại chung cư."""
    return list_residents(q=q, apartment=apartment, status=status)


@router.post("/residents")
def register_resident_vehicle(payload: ResidentVehicleCreate):
    """Đăng ký mới hoặc gia hạn vé xe cư dân cho căn hộ."""
    return upsert_resident_vehicle(payload.model_dump())


@router.delete("/residents/{resident_id}")
def unregister_resident_vehicle(resident_id: str):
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
def download_resident_template():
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
def export_residents():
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
async def import_residents(file: UploadFile = File(...)):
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
def get_parking_stats():
    """Lấy thống kê bãi xe chung cư: xe đang đỗ, lượt vào/ra hôm nay, doanh thu."""
    return get_parking_dashboard_stats()


@router.get("/sessions")
def get_parking_sessions(
    status: Optional[str] = Query(None, description="PARKED (đang trong bãi) | COMPLETED (đã ra)"),
    plate: Optional[str] = Query(None, description="Tìm theo biển số xe"),
    ticket_type: Optional[str] = Query(None, description="RESIDENT | GUEST"),
    apartment: Optional[str] = Query(None, description="Lọc theo căn hộ"),
    limit: int = Query(100, ge=1, le=500),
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
def get_parking_session_detail(session_id: str):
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
def confirm_exit_from_camera(session_id: str, payload: ConfirmCameraExitPayload):
    try:
        confirm_camera_exit(session_id, payload.record_id, payload.payment_confirmed)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên gửi xe") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return get_parking_session_detail(session_id)


@router.post("/sessions/{session_id}/dismiss-exit")
def dismiss_exit_from_camera(session_id: str, payload: ConfirmCameraExitPayload):
    try:
        dismiss_camera_exit(session_id, payload.record_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên gửi xe") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return get_parking_session_detail(session_id)


@router.post("/check-in")
def check_in_by_trigger(payload: CheckInPayload):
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
def get_database_connection_status():
    """Kiểm tra trạng thái kết nối trực tiếp tới SQL Server / MySQL trong src và thống kê số lượng dữ liệu các bảng."""
    from src.database.connection import check_db_status
    return check_db_status()
