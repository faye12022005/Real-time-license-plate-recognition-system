"""MySQL connection management for ALPR results."""

from __future__ import annotations

import re
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator, Optional

from config.settings import (
    DEFAULT_ADMIN_EMAIL,
    DEFAULT_ADMIN_PASSWORD,
    DEFAULT_ADMIN_USERNAME,
    MYSQL_CHARSET,
    MYSQL_DATABASE,
    MYSQL_HOST,
    MYSQL_PASSWORD,
    MYSQL_PORT,
    MYSQL_USER,
)
from src.utils.source import CAMERA_SCHEMES

_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z0-9_]+$")

SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS `jobs` (
        `id` VARCHAR(64) NOT NULL,
        `filename` VARCHAR(512) NOT NULL,
        `file_size_bytes` BIGINT NOT NULL DEFAULT 0,
        `stage` VARCHAR(32) NOT NULL DEFAULT 'QUEUED',
        `stage_progress_pct` DOUBLE NOT NULL DEFAULT 0,
        `overall_progress_pct` DOUBLE NOT NULL DEFAULT 0,
        `total_frames` INT NOT NULL DEFAULT 0,
        `processed_frames` INT NOT NULL DEFAULT 0,
        `duration_seconds` DOUBLE NOT NULL DEFAULT 0,
        `current_fps` DOUBLE NOT NULL DEFAULT 0,
        `eta_seconds` DOUBLE NOT NULL DEFAULT 0,
        `detected_plates_count` INT NOT NULL DEFAULT 0,
        `video_url` TEXT NULL,
        `processed_video_url` TEXT NULL,
        `error_message` TEXT NULL,
        `created_at` VARCHAR(64) NOT NULL,
        `completed_at` VARCHAR(64) NULL,
        `source_type` VARCHAR(16) NULL,
        PRIMARY KEY (`id`)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS `plate_records` (
        `id` VARCHAR(64) NOT NULL,
        `job_id` VARCHAR(64) NOT NULL,
        `job_filename` VARCHAR(512) NOT NULL,
        `track_id` INT NOT NULL,
        `plate_number` VARCHAR(32) NOT NULL,
        `plate_display` VARCHAR(32) NOT NULL,
        `province` VARCHAR(128) NOT NULL,
        `plate_type` VARCHAR(32) NOT NULL,
        `confidence_score` DOUBLE NOT NULL,
        `quality_score` DOUBLE NOT NULL,
        `crop_image_url` VARCHAR(1024) NOT NULL,
        `pts_ms` BIGINT NOT NULL,
        `video_time_str` VARCHAR(16) NOT NULL,
        `timestamp` VARCHAR(64) NOT NULL,
        `speed_kmh` DOUBLE NULL,
        `video_url` TEXT NULL,
        `votes` INT NOT NULL DEFAULT 0,
        `source` VARCHAR(64) NOT NULL DEFAULT '',
        PRIMARY KEY (`id`),
        INDEX `idx_plate_records_plate` (`plate_number`),
        INDEX `idx_plate_records_job` (`job_id`),
        INDEX `idx_plate_records_job_plate_time`
            (`job_id`, `plate_number`, `timestamp`),
        CONSTRAINT `fk_plate_records_job`
            FOREIGN KEY (`job_id`) REFERENCES `jobs` (`id`)
            ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS `cameras` (
        `id` VARCHAR(64) NOT NULL,
        `name` VARCHAR(255) NOT NULL,
        `camera_type` VARCHAR(32) NOT NULL DEFAULT 'ENTRY',
        `rtsp_url` VARCHAR(512) NOT NULL,
        `location` VARCHAR(255) NULL,
        `resolution` VARCHAR(32) DEFAULT '1920x1080',
        `fps_limit` INT DEFAULT 25,
        `is_active` TINYINT(1) DEFAULT 1,
        `parking_enabled` TINYINT(1) NOT NULL DEFAULT 0,
        `two_way_entry_sign` VARCHAR(8) NOT NULL DEFAULT 'down',
        `last_heartbeat` VARCHAR(64) NULL,
        `created_at` VARCHAR(64) NULL,
        `updated_at` VARCHAR(64) NULL,
        PRIMARY KEY (`id`)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS `resident_vehicles` (
        `id` VARCHAR(64) NOT NULL,
        `plate_number` VARCHAR(32) NOT NULL UNIQUE,
        `plate_display` VARCHAR(32) NOT NULL,
        `owner_name` VARCHAR(128) NOT NULL,
        `apartment_number` VARCHAR(64) NOT NULL,
        `phone_number` VARCHAR(32) DEFAULT '',
        `vehicle_type` VARCHAR(32) DEFAULT 'car',
        `rfid_card_id` VARCHAR(64) NULL,
        `monthly_fee` INT DEFAULT 1200000,
        `registered_at` VARCHAR(64) NULL,
        `expiry_date` VARCHAR(64) NULL,
        `status` VARCHAR(32) DEFAULT 'ACTIVE',
        `notes` TEXT NULL,
        `created_at` VARCHAR(64) NULL,
        `updated_at` VARCHAR(64) NULL,
        PRIMARY KEY (`id`),
        INDEX `idx_resident_plate` (`plate_number`)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS `parking_sessions` (
        `id` VARCHAR(64) NOT NULL,
        `plate_number` VARCHAR(32) NOT NULL,
        `plate_display` VARCHAR(32) NOT NULL,
        `vehicle_type` VARCHAR(32) DEFAULT 'car',
        `ticket_type` VARCHAR(32) DEFAULT 'GUEST',
        `status` VARCHAR(32) NOT NULL DEFAULT 'PARKED',
        `entry_time` VARCHAR(64) NOT NULL,
        `entry_camera_id` VARCHAR(64) NULL,
        `entry_gate_name` VARCHAR(128) NULL,
        `entry_snapshot_url` VARCHAR(512) NOT NULL,
        `entry_plate_crop_url` VARCHAR(512) NULL,
        `entry_confidence` DOUBLE DEFAULT 0.95,
        `exit_time` VARCHAR(64) NULL,
        `exit_camera_id` VARCHAR(64) NULL,
        `exit_gate_name` VARCHAR(128) NULL,
        `exit_snapshot_url` VARCHAR(512) NULL,
        `exit_plate_crop_url` VARCHAR(512) NULL,
        `exit_plate_number` VARCHAR(32) NULL,
        `is_plate_matched` TINYINT(1) NULL,
        `resident_id` VARCHAR(64) NULL,
        `apartment_number` VARCHAR(64) NULL,
        `resident_name` VARCHAR(128) NULL,
        `duration_minutes` INT DEFAULT 0,
        `parking_fee` INT DEFAULT 0,
        `payment_status` VARCHAR(32) DEFAULT 'UNPAID',
        `notes` TEXT NULL,
        `created_at` VARCHAR(64) NULL,
        `updated_at` VARCHAR(64) NULL,
        PRIMARY KEY (`id`),
        INDEX `idx_parking_sessions_status` (`status`),
        INDEX `idx_parking_sessions_plate` (`plate_number`)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS `parking_camera_events` (
        `record_id` VARCHAR(64) NOT NULL,
        `session_id` VARCHAR(64) NULL,
        `direction` VARCHAR(8) NOT NULL,
        `recording_id` VARCHAR(64) NULL,
        `pts_ms` BIGINT NOT NULL,
        `detected_at` VARCHAR(64) NOT NULL,
        PRIMARY KEY (`record_id`),
        UNIQUE KEY `idx_camera_event_session_direction` (`session_id`, `direction`),
        FOREIGN KEY (`session_id`) REFERENCES `parking_sessions` (`id`) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS `parking_exceptions` (
        `id` VARCHAR(64) NOT NULL,
        `exception_type` VARCHAR(32) NOT NULL,
        `plate_number` VARCHAR(32) NOT NULL,
        `plate_display` VARCHAR(32) NOT NULL,
        `corrected_plate_number` VARCHAR(32) NULL,
        `corrected_plate_display` VARCHAR(32) NULL,
        `correction_reason` TEXT NULL,
        `direction` VARCHAR(8) NOT NULL,
        `gate_name` VARCHAR(128) NULL,
        `camera_id` VARCHAR(64) NULL,
        `session_id` VARCHAR(64) NULL,
        `original_image_url` VARCHAR(512) NULL,
        `corrected_image_url` VARCHAR(512) NULL,
        `status` VARCHAR(16) NOT NULL DEFAULT 'PENDING',
        `created_by` VARCHAR(64) NULL,
        `resolved_by` VARCHAR(64) NULL,
        `resolved_at` VARCHAR(64) NULL,
        `created_at` VARCHAR(64) NULL,
        `updated_at` VARCHAR(64) NULL,
        PRIMARY KEY (`id`),
        INDEX `idx_exceptions_status` (`status`),
        INDEX `idx_exceptions_type` (`exception_type`),
        INDEX `idx_exceptions_plate` (`plate_number`),
        INDEX `idx_exceptions_session` (`session_id`),
        FOREIGN KEY (`session_id`) REFERENCES `parking_sessions` (`id`) ON DELETE SET NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS `parking_shift_handovers` (
        `id` VARCHAR(64) NOT NULL,
        `shift_name` VARCHAR(64) NOT NULL,
        `started_at` VARCHAR(32) NOT NULL,
        `ended_at` VARCHAR(32) NOT NULL,
        `opened_by` VARCHAR(64) NULL,
        `closed_by` VARCHAR(64) NULL,
        `totals_json` LONGTEXT NULL,
        `notes` TEXT NULL,
        `created_at` VARCHAR(64) NULL,
        PRIMARY KEY (`id`),
        INDEX `idx_shift_ended` (`ended_at`)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS `users` (
        `id` VARCHAR(64) NOT NULL,
        `username` VARCHAR(64) NOT NULL UNIQUE,
        `email` VARCHAR(128) NULL,
        `full_name` VARCHAR(128) NULL,
        `password_hash` VARCHAR(255) NOT NULL,
        `role` VARCHAR(32) NOT NULL DEFAULT 'GUARD',
        `is_active` TINYINT(1) NOT NULL DEFAULT 1,
        `last_login_at` VARCHAR(64) NULL,
        `created_at` VARCHAR(64) NULL,
        `updated_at` VARCHAR(64) NULL,
        PRIMARY KEY (`id`),
        INDEX `idx_users_username` (`username`),
        INDEX `idx_users_role` (`role`)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS `audit_logs` (
        `id` VARCHAR(64) NOT NULL,
        `user_id` VARCHAR(64) NULL,
        `action` VARCHAR(64) NOT NULL,
        `entity_type` VARCHAR(32) NULL,
        `entity_id` VARCHAR(64) NULL,
        `details_json` LONGTEXT NULL,
        `ip_address` VARCHAR(45) NULL,
        `user_agent` VARCHAR(512) NULL,
        `created_at` VARCHAR(64) NOT NULL,
        PRIMARY KEY (`id`),
        INDEX `idx_audit_user` (`user_id`),
        INDEX `idx_audit_action` (`action`),
        INDEX `idx_audit_entity` (`entity_type`, `entity_id`),
        INDEX `idx_audit_created` (`created_at`),
        FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE SET NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS `barrier_devices` (
        `id` VARCHAR(64) NOT NULL,
        `name` VARCHAR(128) NOT NULL,
        `device_type` VARCHAR(16) NOT NULL DEFAULT 'MOCK',
        `connection_config` LONGTEXT NULL,
        `gate_name` VARCHAR(128) NULL,
        `camera_id` VARCHAR(64) NULL,
        `is_active` TINYINT(1) NOT NULL DEFAULT 1,
        `last_status` VARCHAR(16) NULL,
        `last_heartbeat` VARCHAR(64) NULL,
        `created_at` VARCHAR(64) NULL,
        `updated_at` VARCHAR(64) NULL,
        PRIMARY KEY (`id`),
        INDEX `idx_barrier_gate` (`gate_name`),
        INDEX `idx_barrier_camera` (`camera_id`)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS `payment_methods` (
        `id` VARCHAR(64) NOT NULL,
        `name` VARCHAR(128) NOT NULL,
        `method_type` VARCHAR(32) NOT NULL,
        `is_active` TINYINT(1) NOT NULL DEFAULT 1,
        `config` LONGTEXT NULL,
        `created_at` VARCHAR(64) NULL,
        `updated_at` VARCHAR(64) NULL,
        PRIMARY KEY (`id`),
        INDEX `idx_payment_method_type` (`method_type`)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS `payment_transactions` (
        `id` VARCHAR(64) NOT NULL,
        `session_id` VARCHAR(64) NOT NULL,
        `amount_vnd` BIGINT NOT NULL DEFAULT 0,
        `method_id` VARCHAR(64) NOT NULL,
        `method_name` VARCHAR(128) NOT NULL,
        `status` VARCHAR(16) NOT NULL DEFAULT 'PENDING',
        `external_ref` VARCHAR(128) NULL,
        `barrier_id` VARCHAR(64) NULL,
        `plate_number` VARCHAR(32) NULL,
        `metadata` LONGTEXT NULL,
        `paid_at` VARCHAR(64) NULL,
        `created_at` VARCHAR(64) NULL,
        `updated_at` VARCHAR(64) NULL,
        PRIMARY KEY (`id`),
        INDEX `idx_payment_session` (`session_id`),
        INDEX `idx_payment_method` (`method_id`),
        INDEX `idx_payment_status` (`status`),
        INDEX `idx_payment_created` (`created_at`),
        FOREIGN KEY (`session_id`) REFERENCES `parking_sessions` (`id`) ON DELETE CASCADE,
        FOREIGN KEY (`method_id`) REFERENCES `payment_methods` (`id`) ON DELETE RESTRICT
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS `barrier_events` (
        `id` VARCHAR(64) NOT NULL,
        `barrier_id` VARCHAR(64) NOT NULL,
        `action` VARCHAR(16) NOT NULL,
        `session_id` VARCHAR(64) NULL,
        `success` TINYINT(1) NOT NULL DEFAULT 0,
        `error` TEXT NULL,
        `triggered_by` VARCHAR(64) NULL,
        `created_at` VARCHAR(64) NOT NULL,
        PRIMARY KEY (`id`),
        INDEX `idx_barrier_event_barrier` (`barrier_id`),
        INDEX `idx_barrier_event_session` (`session_id`),
        INDEX `idx_barrier_event_created` (`created_at`)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
)


def _import_pymysql() -> Any:
    try:
        import pymysql
    except ImportError as exc:
        raise ImportError(
            "PyMySQL is required for database support. Install dependencies with "
            "'pip install -r requirements.txt'."
        ) from exc
    return pymysql


def _validate_database_name(name: str) -> str:
    if not name or not _IDENTIFIER_PATTERN.fullmatch(name):
        raise ValueError(
            f"Invalid MySQL database name: {name!r}. "
            "Only letters, digits and underscores are allowed."
        )
    return name


def _connect(database: Optional[str]) -> Any:
    pymysql = _import_pymysql()
    from pymysql.cursors import DictCursor

    return pymysql.connect(
        host=MYSQL_HOST,
        port=MYSQL_PORT,
        user=MYSQL_USER,
        password=MYSQL_PASSWORD,
        database=database,
        charset=MYSQL_CHARSET,
        cursorclass=DictCursor,
        autocommit=False,
        connect_timeout=10,
    )


def _ensure_database(name: str) -> None:
    """Create the target database when it does not exist yet."""
    connection = _connect(database=None)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                f"CREATE DATABASE IF NOT EXISTS `{name}` "
                f"CHARACTER SET {MYSQL_CHARSET} COLLATE utf8mb4_unicode_ci"
            )
        connection.commit()
    finally:
        connection.close()


def get_connection(database: Optional[str] = None) -> Any:
    """Open a MySQL connection using a dictionary cursor."""
    name = _validate_database_name(database or MYSQL_DATABASE)
    return _connect(database=name)


@contextmanager
def connection(database: Optional[str] = None) -> Iterator[Any]:
    """Context manager that commits on success and rolls back on failure."""
    conn = get_connection(database)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def check_db_status(database: Optional[str] = None) -> dict[str, Any]:
    """Inspect database connectivity, engine version, and table record counts."""
    name = _validate_database_name(database or MYSQL_DATABASE)
    try:
        conn = _connect(database=name)
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT VERSION() AS ver")
                row = cursor.fetchone()
                version = row.get("ver", "MySQL") if row else "MySQL"

                cursor.execute(
                    """
                    SELECT table_name, table_rows
                    FROM information_schema.tables
                    WHERE table_schema = %s
                    """,
                    (name,),
                )
                tables = {r["TABLE_NAME"] if "TABLE_NAME" in r else r.get("table_name", ""): int(r.get("TABLE_ROWS") or r.get("table_rows") or 0) for r in cursor.fetchall()}
                total_records = sum(tables.values())

            return {
                "status": "connected",
                "connected": True,
                "engine": "MySQL",
                "server_version": str(version),
                "database": name,
                "tables": tables,
                "total_records": total_records,
                "message": "Kết nối cơ sở dữ liệu MySQL thành công",
            }
        finally:
            conn.close()
    except Exception as exc:
        return {
            "status": "error",
            "connected": False,
            "engine": "MySQL",
            "server_version": "N/A",
            "database": name,
            "tables": {},
            "total_records": 0,
            "message": f"Không thể kết nối MySQL: {exc}",
        }


def _seed_default_admin(cursor: Any) -> None:
    """Create the default admin account once without overwriting existing users."""
    cursor.execute(
        "SELECT `id` FROM `users` WHERE `username` = %s LIMIT 1",
        (DEFAULT_ADMIN_USERNAME,),
    )
    if cursor.fetchone() is not None:
        return

    from passlib.context import CryptContext

    now = datetime.now(timezone.utc).isoformat()
    password_hash = CryptContext(schemes=["bcrypt"], deprecated="auto").hash(
        DEFAULT_ADMIN_PASSWORD
    )
    cursor.execute(
        """
        INSERT INTO `users`
            (id, username, email, full_name, password_hash, role, is_active, created_at, updated_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            f"USR-{uuid.uuid4().hex[:12]}",
            DEFAULT_ADMIN_USERNAME,
            DEFAULT_ADMIN_EMAIL,
            "Administrator",
            password_hash,
            "ADMIN",
            1,
            now,
            now,
        ),
    )


def init_db(database: Optional[str] = None) -> None:
    """Create the database, tables and indexes if they do not exist."""
    name = _validate_database_name(database or MYSQL_DATABASE)
    _ensure_database(name)

    conn = _connect(database=name)
    try:
        with conn.cursor() as cursor:
            for statement in SCHEMA:
                cursor.execute(statement)
            try:
                cursor.execute("ALTER TABLE `jobs` ADD COLUMN `processed_video_url` TEXT NULL AFTER `video_url`")
            except Exception:
                pass
            cursor.execute("SHOW COLUMNS FROM `jobs` LIKE 'source_type'")
            if cursor.fetchone() is None:
                try:
                    cursor.execute("ALTER TABLE `jobs` ADD COLUMN `source_type` VARCHAR(16) NULL")
                except _import_pymysql().err.OperationalError as exc:
                    if exc.args[0] != 1060:
                        raise
            cursor.execute("SHOW COLUMNS FROM `cameras` LIKE 'two_way_entry_sign'")
            if cursor.fetchone() is None:
                try:
                    cursor.execute(
                        "ALTER TABLE `cameras` ADD COLUMN `two_way_entry_sign` VARCHAR(8) NOT NULL DEFAULT 'down'"
                    )
                except _import_pymysql().err.OperationalError as exc:
                    if exc.args[0] != 1060:
                        raise
            cursor.execute("SHOW COLUMNS FROM `cameras` LIKE 'parking_enabled'")
            if cursor.fetchone() is None:
                try:
                    cursor.execute(
                        "ALTER TABLE `cameras` ADD COLUMN `parking_enabled` TINYINT(1) NOT NULL DEFAULT 0"
                    )
                except _import_pymysql().err.OperationalError as exc:
                    if exc.args[0] != 1060:
                        raise
            # Vehicle-type classification was removed from the plate flow.
            cursor.execute("SHOW COLUMNS FROM `plate_records` LIKE 'vehicle_type'")
            if cursor.fetchone() is not None:
                cursor.execute("ALTER TABLE `plate_records` DROP COLUMN `vehicle_type`")
            cursor.execute(
                """
                SELECT 1
                FROM information_schema.statistics
                WHERE table_schema = %s
                  AND table_name = 'plate_records'
                  AND index_name = 'idx_plate_records_job_plate_time'
                LIMIT 1
                """,
                (name,),
            )
            if cursor.fetchone() is None:
                cursor.execute(
                    """
                    ALTER TABLE `plate_records`
                    ADD INDEX `idx_plate_records_job_plate_time`
                        (`job_id`, `plate_number`, `timestamp`)
                    """
                )
            # Legacy live jobs stored a device index or stream URL as their source.
            live_source = rf"^[0-9]+$|^({'|'.join(CAMERA_SCHEMES)})://"
            cursor.execute(
                """
                UPDATE `jobs` SET `source_type` = CASE
                    WHEN `file_size_bytes` = 0 AND `video_url` REGEXP %s THEN 'camera'
                    ELSE 'upload'
                END WHERE `source_type` IS NULL
                """,
                (live_source,),
            )
            _seed_default_admin(cursor)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def check_db_status(database: Optional[str] = None) -> dict[str, Any]:
    """Inspect database connectivity, engine version, and table record counts."""
    name = _validate_database_name(database or MYSQL_DATABASE)
    try:
        conn = _connect(database=name)
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT VERSION() AS ver")
                row = cursor.fetchone()
                version = row.get("ver", "MySQL") if row else "MySQL"

                cursor.execute(
                    """
                    SELECT table_name, table_rows
                    FROM information_schema.tables
                    WHERE table_schema = %s
                    """,
                    (name,),
                )
                tables = {r["TABLE_NAME"] if "TABLE_NAME" in r else r.get("table_name", ""): int(r.get("TABLE_ROWS") or r.get("table_rows") or 0) for r in cursor.fetchall()}
                total_records = sum(tables.values())

            return {
                "status": "connected",
                "connected": True,
                "engine": "MySQL",
                "server_version": str(version),
                "database": name,
                "tables": tables,
                "total_records": total_records,
                "message": "Kết nối cơ sở dữ liệu MySQL thành công",
            }
        finally:
            conn.close()
    except Exception as exc:
        return {
            "status": "error",
            "connected": False,
            "engine": "MySQL",
            "server_version": "N/A",
            "database": name,
            "tables": {},
            "total_records": 0,
            "message": f"Không thể kết nối MySQL: {exc}",
        }
