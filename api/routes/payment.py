"""Payment & Barrier control API routes."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from src.auth.dependencies import get_current_user, require_admin, require_guard_or_admin
from src.payment.models import (
    BarrierCommand,
    BarrierDevice,
    BarrierDeviceCreate,
    BarrierDeviceUpdate,
    BarrierEvent,
    BarrierStatus,
    PaymentMethod,
    PaymentRequest,
    PaymentResult,
    PaymentTransaction,
    PaymentTransactionCreate,
    PaymentTransactionUpdate,
)
from src.payment.repository import (
    create_barrier_device,
    get_barrier_device,
    list_barrier_devices,
    update_barrier_device,
    delete_barrier_device,
    create_payment_method,
    get_payment_method,
    list_payment_methods,
    create_payment_transaction,
    get_payment_transaction,
    list_payment_transactions,
    update_payment_transaction,
    list_barrier_events,
)
from src.payment.service import (
    open_barrier,
    close_barrier,
    get_barrier_status,
    process_payment,
    reconcile_payments,
)
from src.auth.models import User

router = APIRouter(prefix="/payment", tags=["Payment & Barrier"])


# ==============================================================================
# BARRIER DEVICES
# ==============================================================================

@router.get("/barriers")
def get_barriers(
    limit: int = 100,
    offset: int = 0,
    is_active: Optional[int] = Query(None, description="1: active, 0: inactive"),
    current_user: User = Depends(get_current_user),
):
    """Danh sách thiết bị barie."""
    return list_barrier_devices(limit=limit, offset=offset, is_active=is_active)


@router.get("/barriers/{barrier_id}")
def get_barrier(
    barrier_id: str,
    current_user: User = Depends(get_current_user),
):
    """Chi tiết thiết bị barie."""
    device = get_barrier_device(barrier_id)
    if not device:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị barie")
    return device


@router.post("/barriers", status_code=status.HTTP_201_CREATED)
def create_barrier(
    payload: BarrierDeviceCreate,
    current_user: User = Depends(require_admin),
):
    """Tạo thiết bị barie mới (chỉ ADMIN)."""
    return create_barrier_device(payload)


@router.patch("/barriers/{barrier_id}")
def update_barrier(
    barrier_id: str,
    payload: BarrierDeviceUpdate,
    current_user: User = Depends(require_admin),
):
    """Cập nhật thiết bị barie (chỉ ADMIN)."""
    device = get_barrier_device(barrier_id)
    if not device:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị barie")
    updated = update_barrier_device(barrier_id, payload)
    if not updated:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị barie")
    return updated


@router.delete("/barriers/{barrier_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_barrier(
    barrier_id: str,
    current_user: User = Depends(require_admin),
):
    """Xóa thiết bị barie (chỉ ADMIN)."""
    device = get_barrier_device(barrier_id)
    if not device:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị barie")
    deleted = delete_barrier_device(barrier_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị barie")


# ==============================================================================
# BARRIER CONTROL
# ==============================================================================

@router.post("/barriers/{barrier_id}/open")
async def open_barrier_endpoint(
    barrier_id: str,
    session_id: Optional[str] = None,
    reason: Optional[str] = None,
    current_user: User = Depends(require_guard_or_admin),
):
    """Mở barie (GUARD/ADMIN)."""
    device = get_barrier_device(barrier_id)
    if not device:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị barie")
    result = await open_barrier(barrier_id, session_id, reason, current_user.username)
    if not result.success and result.error:
        raise HTTPException(status_code=500, detail=result.error)
    return result


@router.post("/barriers/{barrier_id}/close")
async def close_barrier_endpoint(
    barrier_id: str,
    session_id: Optional[str] = None,
    reason: Optional[str] = None,
    current_user: User = Depends(require_guard_or_admin),
):
    """Đóng barie (GUARD/ADMIN)."""
    device = get_barrier_device(barrier_id)
    if not device:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị barie")
    result = await close_barrier(barrier_id, session_id, reason, current_user.username)
    if not result.success and result.error:
        raise HTTPException(status_code=500, detail=result.error)
    return result


@router.get("/barriers/{barrier_id}/status")
async def get_barrier_status_endpoint(
    barrier_id: str,
    current_user: User = Depends(get_current_user),
):
    """Lấy trạng thái barie."""
    device = get_barrier_device(barrier_id)
    if not device:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị barie")
    return await get_barrier_status(barrier_id)


@router.get("/barriers/{barrier_id}/events")
def get_barrier_events(
    barrier_id: str,
    limit: int = 100,
    offset: int = 0,
    action: Optional[str] = Query(None, description="OPEN | CLOSE | STATUS_CHECK | AUTO_OPEN | MANUAL_OPEN"),
    success: Optional[bool] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: User = Depends(get_current_user),
):
    """Nhật ký sự kiện barie."""
    device = get_barrier_device(barrier_id)
    if not device:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị barie")
    return list_barrier_events(
        limit=limit,
        offset=offset,
        barrier_id=barrier_id,
        action=action,
        success=success,
        start_date=start_date,
        end_date=end_date,
    )


# ==============================================================================
# PAYMENT METHODS
# ==============================================================================

@router.get("/methods")
def get_payment_methods(
    limit: int = 100,
    offset: int = 0,
    is_active: Optional[int] = Query(None, description="1: active, 0: inactive"),
    current_user: User = Depends(get_current_user),
):
    """Danh sách phương thức thanh toán."""
    return list_payment_methods(limit=limit, offset=offset, is_active=is_active)


@router.get("/methods/{method_id}")
def get_payment_method_endpoint(
    method_id: str,
    current_user: User = Depends(get_current_user),
):
    """Chi tiết phương thức thanh toán."""
    method = get_payment_method(method_id)
    if not method:
        raise HTTPException(status_code=404, detail="Không tìm thấy phương thức thanh toán")
    return method


@router.post("/methods", status_code=status.HTTP_201_CREATED)
def create_payment_method_endpoint(
    payload: dict,
    current_user: User = Depends(require_admin),
):
    """Tạo phương thức thanh toán mới (chỉ ADMIN)."""
    required = ["name", "method_type"]
    for field in required:
        if field not in payload:
            raise HTTPException(status_code=422, detail=f"Thiếu trường bắt buộc: {field}")
    if payload["method_type"] not in {"CASH", "QR_CODE", "CARD", "FREE"}:
        raise HTTPException(status_code=422, detail="Phương thức thanh toán không được hỗ trợ.")
    return create_payment_method(payload)


# ==============================================================================
# PAYMENT TRANSACTIONS
# ==============================================================================

@router.get("/transactions")
def get_payment_transactions(
    limit: int = 100,
    offset: int = 0,
    session_id: Optional[str] = None,
    status: Optional[str] = Query(None, description="PENDING | COMPLETED | FAILED | REFUNDED"),
    method_id: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: User = Depends(get_current_user),
):
    """Danh sách giao dịch thanh toán."""
    return list_payment_transactions(
        limit=limit,
        offset=offset,
        session_id=session_id,
        status=status,
        method_id=method_id,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/transactions/{txn_id}")
def get_payment_transaction_endpoint(
    txn_id: str,
    current_user: User = Depends(get_current_user),
):
    """Chi tiết giao dịch thanh toán."""
    txn = get_payment_transaction(txn_id)
    if not txn:
        raise HTTPException(status_code=404, detail="Không tìm thấy giao dịch")
    return txn


@router.post("/pay", response_model=PaymentResult)
async def process_payment_endpoint(
    request: PaymentRequest,
    current_user: User = Depends(require_guard_or_admin),
):
    """Thực hiện thanh toán cho một phiên (GUARD/ADMIN)."""
    # Verify session exists
    from src.database.repository import get_parking_session
    session = get_parking_session(request.session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên gửi xe")
    if session["status"] != "PARKED":
        raise HTTPException(status_code=409, detail="Phiên xe không ở trạng thái chờ thanh toán")

    # Use session fee if amount not specified
    if request.amount_vnd == 0:
        request.amount_vnd = session.get("fee_vnd", 0)

    return await process_payment(request)


@router.patch("/transactions/{txn_id}")
def update_payment_transaction_endpoint(
    txn_id: str,
    payload: PaymentTransactionUpdate,
    current_user: User = Depends(require_admin),
):
    """Cập nhật giao dịch thanh toán (chỉ ADMIN - refund, sửa lỗi)."""
    txn = get_payment_transaction(txn_id)
    if not txn:
        raise HTTPException(status_code=404, detail="Không tìm thấy giao dịch")
    updated = update_payment_transaction(txn_id, payload)
    if not updated:
        raise HTTPException(status_code=404, detail="Không tìm thấy giao dịch")
    return updated


# ==============================================================================
# RECONCILIATION
# ==============================================================================

class ReconcileRequest(BaseModel):
    start_date: str = Field(..., description="YYYY-MM-DD or ISO datetime")
    end_date: str = Field(..., description="YYYY-MM-DD or ISO datetime")


@router.post("/reconcile")
def reconcile_payments_endpoint(
    request: ReconcileRequest,
    current_user: User = Depends(require_admin),
):
    """Đối soát thanh toán trong khoảng thời gian (chỉ ADMIN)."""
    return reconcile_payments(request.start_date, request.end_date)
