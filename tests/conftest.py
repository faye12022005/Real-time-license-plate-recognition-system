"""Shared pytest fixtures."""

from __future__ import annotations

import os
import uuid

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from config.settings import MYSQL_DATABASE
from src.auth.jwt import create_access_token
from src.auth.models import UserRole
from src.database.connection import connection, init_db
from src.auth.repository import create_user

TEST_DATABASE = os.getenv("ALPR_TEST_MYSQL_DATABASE", f"{MYSQL_DATABASE}_test")

@pytest.fixture(autouse=True)
def isolated_camera_store(monkeypatch, tmp_path):
    """Keep test saves out of the real JSON camera mirror."""
    from src.utils import camera_store

    monkeypatch.setattr(camera_store, "CONFIG_FILE", tmp_path / "camera_config.json")


def _clear_tables(database: str) -> None:
    with connection(database) as conn:
        with conn.cursor() as cursor:
            cursor.execute("DELETE FROM `plate_records`")
            cursor.execute("DELETE FROM `jobs`")
            cursor.execute("DELETE FROM `users`")
            cursor.execute("DELETE FROM `audit_logs`")


@pytest.fixture()
def mysql_database() -> str:
    """Provide a clean MySQL test database, skipping when MySQL is unavailable."""
    try:
        init_db(TEST_DATABASE)
        _clear_tables(TEST_DATABASE)
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"MySQL test database unavailable: {exc}")

    yield TEST_DATABASE

    try:
        _clear_tables(TEST_DATABASE)
    except Exception:  # noqa: BLE001
        pass


@pytest.fixture()
def auth_client(mysql_database: str) -> TestClient:
    """TestClient with authenticated admin user."""
    # Create admin user
    user_id = f"USR-TEST-{uuid.uuid4().hex[:8]}"
    with connection(mysql_database) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO `users` (id, username, email, full_name, password_hash, role, is_active, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    user_id,
                    "testadmin",
                    "test@example.com",
                    "Test Admin",
                    "$2b$12$test.hash.for.dev.only",
                    "ADMIN",
                    1,
                    "2026-01-01T00:00:00",
                    "2026-01-01T00:00:00",
                ),
            )
            conn.commit()

    # Create token
    token = create_access_token(
        data={"sub": user_id, "username": "testadmin", "role": "ADMIN"}
    )

    client = TestClient(create_app())
    client.headers.update({"Authorization": f"Bearer {token}"})
    return client
