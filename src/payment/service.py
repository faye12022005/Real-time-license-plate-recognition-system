"""Payment & Barrier control service layer."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from src.database.repository import get_parking_session, confirm_camera_exit, upsert_parking_session
from src.payment.models import (
    BarrierCommand,
    BarrierStatus,
    BarrierEvent,
    PaymentRequest,
    PaymentResult,
    PaymentTransaction,
    PaymentTransactionCreate,
    PaymentTransactionUpdate,
)
from src.payment.repository import (
    get_barrier_device,
    get_payment_method,
    create_payment_transaction,
    update_payment_transaction,
    log_barrier_event,
)


# --- Barrier Control ---

async def open_barrier(barrier_id: str, session_id: Optional[str] = None, reason: Optional[str] = None, triggered_by: Optional[str] = None) -> BarrierStatus:
    """Mở barie cho xe ra/vào."""
    device = get_barrier_device(barrier_id)
    if not device:
        return BarrierStatus(
            barrier_id=barrier_id,
            is_open=False,
            success=False,
            error="Barrier device not found",
        )

    # Gửi lệnh mở barie tới thiết bị
    success, error = await _send_barrier_command(device, "OPEN")

    # Log sự kiện
    event = BarrierEvent(
        id=f"BAR-EVT-{uuid.uuid4().hex[:10]}",
        barrier_id=barrier_id,
        action="OPEN",
        session_id=session_id,
        success=success,
        error=error,
        triggered_by=triggered_by,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    log_barrier_event(event)

    if success:
        # Cập nhật trạng thái thiết bị
        _update_barrier_status(barrier_id, True)

    return BarrierStatus(
        barrier_id=barrier_id,
        is_open=success,
        success=success,
        last_action="OPEN",
        last_action_at=datetime.now(timezone.utc).isoformat() if success else None,
        error=error,
    )


async def close_barrier(barrier_id: str, session_id: Optional[str] = None, reason: Optional[str] = None, triggered_by: Optional[str] = None) -> BarrierStatus:
    """Đóng barie sau khi xe đã qua."""
    device = get_barrier_device(barrier_id)
    if not device:
        return BarrierStatus(
            barrier_id=barrier_id,
            is_open=True,  # Unknown, assume open for safety
            success=False,
            error="Barrier device not found",
        )

    success, error = await _send_barrier_command(device, "CLOSE")

    event = BarrierEvent(
        id=f"BAR-EVT-{uuid.uuid4().hex[:10]}",
        barrier_id=barrier_id,
        action="CLOSE",
        session_id=session_id,
        success=success,
        error=error,
        triggered_by=triggered_by,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    log_barrier_event(event)

    if success:
        _update_barrier_status(barrier_id, False)

    return BarrierStatus(
        barrier_id=barrier_id,
        is_open=not success,  # If close failed, barrier might still be open
        success=success,
        last_action="CLOSE",
        last_action_at=datetime.now(timezone.utc).isoformat() if success else None,
        error=error,
    )


async def get_barrier_status(barrier_id: str) -> BarrierStatus:
    """Lấy trạng thái barie."""
    device = get_barrier_device(barrier_id)
    if not device:
        return BarrierStatus(
            barrier_id=barrier_id,
            is_open=False,
            success=False,
            error="Barrier device not found",
        )

    success, error = await _send_barrier_command(device, "STATUS")
    is_open = device.last_status == "OPEN" if device.last_status else False

    return BarrierStatus(
        barrier_id=barrier_id,
        is_open=is_open,
        success=success,
        last_action=device.last_status,
        last_action_at=device.last_heartbeat,
        error=error if not success else None,
    )


async def _send_barrier_command(device: Any, action: str) -> tuple[bool, Optional[str]]:
    """Gửi lệnh tới thiết bị barie thực tế hoặc mock."""
    device_type = device.device_type if hasattr(device, "device_type") else device.get("device_type", "MOCK")
    config = device.connection_config if hasattr(device, "connection_config") else device.get("connection_config", {})

    if device_type == "MOCK":
        # Mock implementation - always succeeds
        import asyncio
        await asyncio.sleep(0.1)  # Simulate network delay
        return True, None

    elif device_type == "SERIAL":
        # TODO: Implement serial communication
        # import serial
        # ser = serial.Serial(config.get("port", "/dev/ttyUSB0"), config.get("baudrate", 9600))
        # ser.write(b"OPEN\n" if action == "OPEN" else b"CLOSE\n")
        return True, None

    elif device_type == "TCP":
        # TODO: Implement TCP socket communication
        # import socket
        # sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # sock.connect((config.get("host"), config.get("port")))
        # sock.sendall(b"OPEN\n" if action == "OPEN" else b"CLOSE\n")
        return True, None

    elif device_type == "HTTP":
        # TODO: Implement HTTP API call
        # import httpx
        # async with httpx.AsyncClient() as client:
        #     await client.post(f"{config['url']}/{action.lower()}")
        return True, None

    return False, f"Unsupported device type: {device_type}"


def _update_barrier_status(barrier_id: str, is_open: bool) -> None:
    """Cập nhật trạng thái barie trong database."""
    from src.database.connection import get_connection
    conn = get_connection()
    try:
        now = datetime.now(timezone.utc).isoformat()
        with conn.cursor() as cursor:
            cursor.execute(
                """
                UPDATE `barrier_devices` SET last_status = %s, last_heartbeat = %s, updated_at = %s WHERE id = %s
                """,
                ("OPEN" if is_open else "CLOSED", now, now, barrier_id),
            )
            conn.commit()
    finally:
        conn.close()


# --- Payment Processing ---

async def process_payment(request: PaymentRequest) -> PaymentResult:
    """Xử lý thanh toán cho một phiên gửi xe."""
    # Tạo transaction
    txn = create_payment_transaction(PaymentTransactionCreate(
        session_id=request.session_id,
        amount_vnd=request.amount_vnd,
        method_id=request.method_id,
        barrier_id=request.barrier_id,
        plate_number=request.plate_number,
        metadata=request.metadata,
    ))

    method = get_payment_method(request.method_id)
    if not method:
        update_payment_transaction(txn.id, PaymentTransactionUpdate(
            status="FAILED",
            metadata={"error": "Payment method not found"},
        ))
        return PaymentResult(
            success=False,
            transaction_id=txn.id,
            amount_vnd=request.amount_vnd,
            method_id=request.method_id,
            error="Payment method not found",
        )

    # Xử lý theo phương thức thanh toán
    success = False
    error: Optional[str] = None
    external_ref: Optional[str] = None

    try:
        if method.method_type == "CASH":
            # Tiền mặt: bảo vệ xác nhận đã nhận tiền
            success = True
            external_ref = f"CASH-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"

        elif method.method_type == "QR_CODE":
            # QR Code: tích hợp VNPay/MoMo/ZaloPay
            success, external_ref, error = await _process_qr_payment(request, method)

        elif method.method_type == "CARD":
            # Thẻ: tích hợp POS/ngân hàng
            success, external_ref, error = await _process_card_payment(request, method)

        elif method.method_type == "RFID":
            # RFID: trừ tiền từ thẻ cư dân
            success, external_ref, error = await _process_rfid_payment(request, method)

        elif method.method_type == "MONTHLY_PASS":
            # Vé tháng: miễn phí
            success = True
            external_ref = "MONTHLY_PASS"

        elif method.method_type == "FREE":
            # Miễn phí: cư dân, xe ưu tiên
            success = True
            external_ref = "FREE"

        else:
            error = f"Unsupported payment method type: {method.method_type}"

    except Exception as exc:
        success = False
        error = str(exc)

    # Cập nhật transaction
    if success:
        update_payment_transaction(txn.id, PaymentTransactionUpdate(
            status="COMPLETED",
            external_ref=external_ref,
            paid_at=datetime.now(timezone.utc).isoformat(),
        ))
        # Cập nhật trạng thái phiên xe - lấy session hiện tại để giữ các trường bắt buộc
        session = get_parking_session(request.session_id)
        if session:
            session["status"] = "COMPLETED"
            session["payment_status"] = "PAID"
            upsert_parking_session(session)
        # Nếu có barie, mở barie
        if request.barrier_id:
            await open_barrier(request.barrier_id, request.session_id, "payment_completed", "payment_service")
    else:
        update_payment_transaction(txn.id, PaymentTransactionUpdate(
            status="FAILED",
            metadata={"error": error},
        ))

    return PaymentResult(
        success=success,
        transaction_id=txn.id,
        amount_vnd=request.amount_vnd,
        method_id=request.method_id,
        paid_at=datetime.now(timezone.utc).isoformat() if success else None,
        error=error,
        external_ref=external_ref,
    )


async def _process_qr_payment(request: PaymentRequest, method: Any) -> tuple[bool, Optional[str], Optional[str]]:
    """Xử lý thanh toán QR Code (VNPay, MoMo, ZaloPay...)."""
    # TODO: Tích hợp thực tế với VNPay/MoMo API
    # Ví dụ: Tạo URL thanh toán, redirect user, chờ callback
    # Mock: luôn thành công
    import asyncio
    await asyncio.sleep(0.2)
    return True, f"QR-{uuid.uuid4().hex[:12]}", None


async def _process_card_payment(request: PaymentRequest, method: Any) -> tuple[bool, Optional[str], Optional[str]]:
    """Xử lý thanh toán thẻ (POS, ngân hàng)."""
    # TODO: Tích hợp thực tế với POS API
    import asyncio
    await asyncio.sleep(0.2)
    return True, f"CARD-{uuid.uuid4().hex[:12]}", None


async def _process_rfid_payment(request: PaymentRequest, method: Any) -> tuple[bool, Optional[str], Optional[str]]:
    """Xử lý thanh toán RFID (thẻ cư dân)."""
    # TODO: Tích hợp với hệ thống thẻ RFID
    import asyncio
    await asyncio.sleep(0.1)
    return True, f"RFID-{uuid.uuid4().hex[:12]}", None


def reconcile_payments(start_date: str, end_date: str) -> dict[str, Any]:
    """Đối soát thanh toán trong khoảng thời gian."""
    from src.payment.repository import list_payment_transactions
    from src.database.repository import list_parking_sessions

    # Lấy tất cả transactions trong khoảng thời gian - thêm 23:59:59 cho end_date
    end_datetime = f"{end_date} 23:59:59"
    txns = list_payment_transactions(
        start_date=start_date,
        end_date=end_datetime,
        limit=10000,
    )

    # Lấy tất cả sessions đã hoàn thành - thêm 23:59:59 cho end_date để bao gồm cả ngày
    sessions = list_parking_sessions(
        status="COMPLETED",
        limit=10000,
        start_date=start_date,
        end_date=end_datetime,
    )

    # Đối soát
    total_expected = 0
    total_paid = 0
    mismatches = []

    for session in sessions:
        fee = session.get("parking_fee", 0) or session.get("fee_vnd", 0)
        if fee > 0:
            total_expected += fee
            session_id = session["id"]
            session_txns = [t for t in txns if t.session_id == session_id]
            paid = sum(t.amount_vnd for t in session_txns if t.status == "COMPLETED")
            if paid != fee:
                mismatches.append({
                    "session_id": session_id,
                    "plate": session.get("plate_display"),
                    "expected": fee,
                    "paid": paid,
                    "diff": paid - fee,
                })
            total_paid += paid

    return {
        "period": {"start": start_date, "end": end_date},
        "total_sessions": len(sessions),
        "total_expected_vnd": total_expected,
        "total_paid_vnd": total_paid,
        "difference_vnd": total_paid - total_expected,
        "mismatch_count": len(mismatches),
        "mismatches": mismatches[:50],  # Limit to 50
    }