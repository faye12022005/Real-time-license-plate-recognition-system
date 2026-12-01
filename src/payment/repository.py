"""Payment & Barrier repository functions."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from src.database.connection import get_connection
from src.payment.models import (
    BarrierDevice,
    BarrierDeviceCreate,
    BarrierDeviceUpdate,
    BarrierEvent,
    PaymentMethod,
    PaymentTransaction,
    PaymentTransactionCreate,
    PaymentTransactionUpdate,
)


def _row_to_device(row: dict[str, Any]) -> BarrierDevice:
    import json
    if isinstance(row.get("connection_config"), str):
        row["connection_config"] = json.loads(row["connection_config"])
    return BarrierDevice(**row)


def _row_to_payment_method(row: dict[str, Any]) -> PaymentMethod:
    import json
    if isinstance(row.get("config"), str):
        row["config"] = json.loads(row["config"])
    return PaymentMethod(**row)


def _row_to_payment_txn(row: dict[str, Any]) -> PaymentTransaction:
    import json
    if isinstance(row.get("metadata"), str):
        row["metadata"] = json.loads(row["metadata"])
    return PaymentTransaction(**row)


def _row_to_barrier_event(row: dict[str, Any]) -> BarrierEvent:
    return BarrierEvent(**row)


# --- Barrier Device CRUD ---

def create_barrier_device(device_data: BarrierDeviceCreate) -> BarrierDevice:
    conn = get_connection()
    try:
        device_id = f"BAR-{uuid.uuid4().hex[:10]}"
        now = datetime.now(timezone.utc).isoformat()
        import json
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO `barrier_devices` (id, name, device_type, connection_config, gate_name, camera_id, is_active, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    device_id,
                    device_data.name,
                    device_data.device_type,
                    json.dumps(device_data.connection_config),
                    device_data.gate_name,
                    device_data.camera_id,
                    device_data.is_active,
                    now,
                    now,
                ),
            )
            conn.commit()
        return get_barrier_device(device_id)
    finally:
        conn.close()


def get_barrier_device(device_id: str) -> Optional[BarrierDevice]:
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM `barrier_devices` WHERE id = %s", (device_id,))
            row = cursor.fetchone()
            return _row_to_device(row) if row else None
    finally:
        conn.close()


def list_barrier_devices(limit: int = 100, offset: int = 0, is_active: Optional[int] = None) -> list[BarrierDevice]:
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            sql = "SELECT * FROM `barrier_devices` WHERE 1=1"
            params = []
            if is_active is not None:
                sql += " AND is_active = %s"
                params.append(is_active)
            sql += " ORDER BY created_at DESC LIMIT %s OFFSET %s"
            params.extend([limit, offset])
            cursor.execute(sql, tuple(params))
            return [_row_to_device(row) for row in cursor.fetchall()]
    finally:
        conn.close()


def update_barrier_device(device_id: str, device_data: BarrierDeviceUpdate) -> Optional[BarrierDevice]:
    conn = get_connection()
    try:
        now = datetime.now(timezone.utc).isoformat()
        fields = []
        params = []
        data = device_data.model_dump(exclude_unset=True)
        import json
        if "connection_config" in data:
            fields.append("connection_config = %s")
            params.append(json.dumps(data.pop("connection_config")))
        for key, value in data.items():
            fields.append(f"`{key}` = %s")
            params.append(value)
        if not fields:
            return get_barrier_device(device_id)
        fields.append("updated_at = %s")
        params.append(now)
        params.append(device_id)
        with conn.cursor() as cursor:
            cursor.execute(
                f"UPDATE `barrier_devices` SET {', '.join(fields)} WHERE id = %s",
                tuple(params),
            )
            conn.commit()
        return get_barrier_device(device_id)
    finally:
        conn.close()


def delete_barrier_device(device_id: str) -> bool:
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("DELETE FROM `barrier_devices` WHERE id = %s", (device_id,))
            conn.commit()
            return cursor.rowcount > 0
    finally:
        conn.close()


# --- Payment Method CRUD ---

def create_payment_method(method_data: dict[str, Any]) -> PaymentMethod:
    if method_data.get("method_type") not in {"CASH", "QR_CODE", "CARD", "FREE"}:
        raise ValueError("Phương thức thanh toán không được hỗ trợ.")
    conn = get_connection()
    try:
        method_id = f"PAY-{uuid.uuid4().hex[:10]}"
        now = datetime.now(timezone.utc).isoformat()
        import json
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO `payment_methods` (id, name, method_type, is_active, config, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    method_id,
                    method_data["name"],
                    method_data["method_type"],
                    method_data.get("is_active", 1),
                    json.dumps(method_data.get("config", {})),
                    now,
                    now,
                ),
            )
            conn.commit()
        return get_payment_method(method_id)
    finally:
        conn.close()


def get_payment_method(method_id: str) -> Optional[PaymentMethod]:
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM `payment_methods` WHERE id = %s", (method_id,))
            row = cursor.fetchone()
            return _row_to_payment_method(row) if row else None
    finally:
        conn.close()


def list_payment_methods(limit: int = 100, offset: int = 0, is_active: Optional[int] = None) -> list[PaymentMethod]:
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            sql = "SELECT * FROM `payment_methods` WHERE method_type IN ('CASH', 'QR_CODE', 'CARD', 'FREE')"
            params = []
            if is_active is not None:
                sql += " AND is_active = %s"
                params.append(is_active)
            sql += " ORDER BY created_at DESC LIMIT %s OFFSET %s"
            params.extend([limit, offset])
            cursor.execute(sql, tuple(params))
            return [_row_to_payment_method(row) for row in cursor.fetchall()]
    finally:
        conn.close()


# --- Payment Transaction CRUD ---

def create_payment_transaction(txn_data: PaymentTransactionCreate) -> PaymentTransaction:
    conn = get_connection()
    try:
        txn_id = f"TXN-{uuid.uuid4().hex[:10]}"
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        import json
        method = get_payment_method(txn_data.method_id)
        method_name = method.name if method else txn_data.method_id
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO `payment_transactions` (id, session_id, amount_vnd, method_id, method_name, status, barrier_id, plate_number, metadata, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    txn_id,
                    txn_data.session_id,
                    txn_data.amount_vnd,
                    txn_data.method_id,
                    method_name,
                    "PENDING",
                    txn_data.barrier_id,
                    txn_data.plate_number,
                    json.dumps(txn_data.metadata),
                    now,
                    now,
                ),
            )
            conn.commit()
        return get_payment_transaction(txn_id)
    finally:
        conn.close()


def get_payment_transaction(txn_id: str) -> Optional[PaymentTransaction]:
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM `payment_transactions` WHERE id = %s", (txn_id,))
            row = cursor.fetchone()
            return _row_to_payment_txn(row) if row else None
    finally:
        conn.close()


def list_payment_transactions(
    limit: int = 100,
    offset: int = 0,
    session_id: Optional[str] = None,
    status: Optional[str] = None,
    method_id: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> list[PaymentTransaction]:
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            sql = "SELECT * FROM `payment_transactions` WHERE 1=1"
            params = []
            if session_id:
                sql += " AND session_id = %s"
                params.append(session_id)
            if status:
                sql += " AND status = %s"
                params.append(status)
            if method_id:
                sql += " AND method_id = %s"
                params.append(method_id)
            if start_date:
                sql += " AND created_at >= %s"
                params.append(start_date)
            if end_date:
                sql += " AND created_at <= %s"
                params.append(end_date)
            sql += " ORDER BY created_at DESC LIMIT %s OFFSET %s"
            params.extend([limit, offset])
            cursor.execute(sql, tuple(params))
            return [_row_to_payment_txn(row) for row in cursor.fetchall()]
    finally:
        conn.close()


def update_payment_transaction(txn_id: str, txn_data: PaymentTransactionUpdate) -> Optional[PaymentTransaction]:
    conn = get_connection()
    try:
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        fields = []
        params = []
        data = txn_data.model_dump(exclude_unset=True)
        import json
        if "metadata" in data:
            fields.append("metadata = %s")
            params.append(json.dumps(data.pop("metadata")))
        for key, value in data.items():
            fields.append(f"`{key}` = %s")
            params.append(value)
        if not fields:
            return get_payment_transaction(txn_id)
        fields.append("updated_at = %s")
        params.append(now)
        params.append(txn_id)
        with conn.cursor() as cursor:
            cursor.execute(
                f"UPDATE `payment_transactions` SET {', '.join(fields)} WHERE id = %s",
                tuple(params),
            )
            conn.commit()
        return get_payment_transaction(txn_id)
    finally:
        conn.close()


# --- Barrier Events ---

def log_barrier_event(event: BarrierEvent) -> BarrierEvent:
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO `barrier_events` (id, barrier_id, action, session_id, success, error, triggered_by, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    event.id,
                    event.barrier_id,
                    event.action,
                    event.session_id,
                    event.success,
                    event.error,
                    event.triggered_by,
                    event.created_at,
                ),
            )
            conn.commit()
        return event
    finally:
        conn.close()


def list_barrier_events(
    limit: int = 100,
    offset: int = 0,
    barrier_id: Optional[str] = None,
    action: Optional[str] = None,
    success: Optional[bool] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> list[BarrierEvent]:
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            sql = "SELECT * FROM `barrier_events` WHERE 1=1"
            params = []
            if barrier_id:
                sql += " AND barrier_id = %s"
                params.append(barrier_id)
            if action:
                sql += " AND action = %s"
                params.append(action)
            if success is not None:
                sql += " AND success = %s"
                params.append(success)
            if start_date:
                sql += " AND created_at >= %s"
                params.append(start_date)
            if end_date:
                sql += " AND created_at <= %s"
                params.append(end_date)
            sql += " ORDER BY created_at DESC LIMIT %s OFFSET %s"
            params.extend([limit, offset])
            cursor.execute(sql, tuple(params))
            return [_row_to_barrier_event(row) for row in cursor.fetchall()]
    finally:
        conn.close()
