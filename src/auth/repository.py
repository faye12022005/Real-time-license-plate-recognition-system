"""User and audit log repository functions."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from src.database.connection import get_connection
from src.auth.models import User, UserCreate, UserUpdate, TokenData


def _row_to_user(row: dict[str, Any]) -> User:
    return User(**row)


def create_user(user_data: UserCreate) -> User:
    """Tạo user mới."""
    conn = get_connection()
    try:
        from src.auth.jwt import get_password_hash
        user_id = f"USR-{uuid.uuid4().hex[:12]}"
        now = datetime.now(timezone.utc).isoformat()
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO `users` (id, username, email, full_name, password_hash, role, is_active, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    user_id,
                    user_data.username,
                    user_data.email,
                    user_data.full_name,
                    get_password_hash(user_data.password),
                    user_data.role,
                    1,
                    now,
                    now,
                ),
            )
            conn.commit()
        return get_user(user_id)
    finally:
        conn.close()


def get_user(user_id: str) -> Optional[User]:
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM `users` WHERE id = %s", (user_id,))
            row = cursor.fetchone()
            return _row_to_user(row) if row else None
    finally:
        conn.close()


def get_user_by_username(username: str) -> Optional[User]:
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM `users` WHERE username = %s", (username,))
            row = cursor.fetchone()
            return _row_to_user(row) if row else None
    finally:
        conn.close()


def get_user_by_username(username: str) -> Optional[User]:
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM `users` WHERE username = %s", (username,))
            row = cursor.fetchone()
            return _row_to_user(row) if row else None
    finally:
        conn.close()


def list_users(limit: int = 100, offset: int = 0, role: Optional[str] = None) -> list[User]:
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            sql = "SELECT * FROM `users`"
            params = []
            if role:
                sql += " WHERE role = %s"
                params.append(role)
            sql += " ORDER BY created_at DESC LIMIT %s OFFSET %s"
            params.extend([limit, offset])
            cursor.execute(sql, tuple(params))
            return [_row_to_user(row) for row in cursor.fetchall()]
    finally:
        conn.close()


def update_user(user_id: str, user_data: UserUpdate) -> Optional[User]:
    conn = get_connection()
    try:
        from src.auth.jwt import get_password_hash
        now = datetime.now(timezone.utc).isoformat()
        fields = []
        params = []
        data = user_data.model_dump(exclude_unset=True)
        if "password" in data:
            fields.append("password_hash = %s")
            params.append(get_password_hash(data.pop("password")))
        for key, value in data.items():
            fields.append(f"`{key}` = %s")
            params.append(value)
        if not fields:
            return get_user(user_id)
        fields.append("updated_at = %s")
        params.append(now)
        params.append(user_id)
        with conn.cursor() as cursor:
            cursor.execute(
                f"UPDATE `users` SET {', '.join(fields)} WHERE id = %s",
                tuple(params),
            )
            conn.commit()
        return get_user(user_id)
    finally:
        conn.close()


def delete_user(user_id: str) -> bool:
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("DELETE FROM `users` WHERE id = %s", (user_id,))
            conn.commit()
            return cursor.rowcount > 0
    finally:
        conn.close()


def authenticate_user(username: str, password: str) -> Optional[User]:
    user = get_user_by_username(username)
    if not user:
        return None
    if not user.is_active:
        return None
    from src.auth.jwt import verify_password
    if not verify_password(password, user.password_hash):  # type: ignore
        return None
    return user


def audit_log(
    action: str,
    user_id: Optional[str] = None,
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
    details: Optional[dict[str, Any]] = None,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
) -> None:
    """Ghi nhật ký thao tác (async fire-and-forget style)."""
    import json
    conn = get_connection()
    try:
        log_id = f"AUD-{uuid.uuid4().hex[:12]}"
        now = datetime.now(timezone.utc).isoformat()
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO `audit_logs` (id, user_id, action, entity_type, entity_id, details_json, ip_address, user_agent, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    log_id,
                    user_id,
                    action,
                    entity_type,
                    entity_id,
                    json.dumps(details, ensure_ascii=False) if details else None,
                    ip_address,
                    user_agent,
                    now,
                ),
            )
            conn.commit()
    except Exception:
        # Không để lỗi audit chặn luồng chính
        pass
    finally:
        conn.close()


def list_audit_logs(
    limit: int = 100,
    offset: int = 0,
    user_id: Optional[str] = None,
    action: Optional[str] = None,
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            sql = "SELECT * FROM `audit_logs` WHERE 1=1"
            params: list[Any] = []
            if user_id:
                sql += " AND user_id = %s"
                params.append(user_id)
            if action:
                sql += " AND action = %s"
                params.append(action)
            if entity_type:
                sql += " AND entity_type = %s"
                params.append(entity_type)
            if entity_id:
                sql += " AND entity_id = %s"
                params.append(entity_id)
            if start_date:
                sql += " AND created_at >= %s"
                params.append(start_date)
            if end_date:
                sql += " AND created_at <= %s"
                params.append(end_date)
            sql += " ORDER BY created_at DESC LIMIT %s OFFSET %s"
            params.extend([limit, offset])
            cursor.execute(sql, tuple(params))
            return cursor.fetchall()
    finally:
        conn.close()