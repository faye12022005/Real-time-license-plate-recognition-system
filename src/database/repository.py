"""CRUD operations for vehicle entry and exit history in MySQL."""

from __future__ import annotations

import json
import math
import uuid
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from typing import Any, Optional

from config import settings
from src.database.connection import connection, init_db
from src.database.dedup import (
    dedupe_records,
    is_recent_duplicate,
    parse_timestamp,
    record_key,
)
from src.models import PlateRecord, VideoJob
from src.utils.plate_validator import canonicalize_plate, format_plate, is_valid_plate, province_name

UPSERT_JOB_SQL = """
INSERT INTO `jobs` (
    `id`, `filename`, `file_size_bytes`, `stage`, `stage_progress_pct`,
    `overall_progress_pct`, `total_frames`, `processed_frames`,
    `duration_seconds`, `current_fps`, `eta_seconds`,
    `detected_plates_count`, `video_url`, `processed_video_url`, `error_message`,
    `created_at`, `completed_at`, `source_type`
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON DUPLICATE KEY UPDATE
    `stage` = VALUES(`stage`),
    `stage_progress_pct` = VALUES(`stage_progress_pct`),
    `overall_progress_pct` = VALUES(`overall_progress_pct`),
    `total_frames` = VALUES(`total_frames`),
    `processed_frames` = VALUES(`processed_frames`),
    `current_fps` = VALUES(`current_fps`),
    `eta_seconds` = VALUES(`eta_seconds`),
    `detected_plates_count` = VALUES(`detected_plates_count`),
    `video_url` = VALUES(`video_url`),
    `processed_video_url` = VALUES(`processed_video_url`),
    `error_message` = VALUES(`error_message`),
    `completed_at` = VALUES(`completed_at`),
    `source_type` = VALUES(`source_type`)
"""

UPSERT_RECORD_SQL = """
INSERT INTO `plate_records` (
    `id`, `job_id`, `job_filename`, `track_id`, `plate_number`,
    `plate_display`, `province`, `plate_type`, `vehicle_type`,
    `confidence_score`, `quality_score`, `crop_image_url`, `pts_ms`,
    `video_time_str`, `timestamp`, `speed_kmh`, `video_url`, `votes`, `source`
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON DUPLICATE KEY UPDATE
    `job_id` = VALUES(`job_id`),
    `job_filename` = VALUES(`job_filename`),
    `track_id` = VALUES(`track_id`),
    `plate_number` = VALUES(`plate_number`),
    `plate_display` = VALUES(`plate_display`),
    `province` = VALUES(`province`),
    `plate_type` = VALUES(`plate_type`),
    `vehicle_type` = VALUES(`vehicle_type`),
    `confidence_score` = VALUES(`confidence_score`),
    `quality_score` = VALUES(`quality_score`),
    `crop_image_url` = VALUES(`crop_image_url`),
    `pts_ms` = VALUES(`pts_ms`),
    `video_time_str` = VALUES(`video_time_str`),
    `timestamp` = VALUES(`timestamp`),
    `speed_kmh` = VALUES(`speed_kmh`),
    `video_url` = VALUES(`video_url`),
    `votes` = VALUES(`votes`),
    `source` = VALUES(`source`)
"""

PLATE_RECORDS_WITH_JOB = """
SELECT `plate_records`.*, `jobs`.`processed_video_url`, `jobs`.`source_type`
FROM `plate_records` JOIN `jobs` ON `jobs`.`id` = `plate_records`.`job_id`
"""


def _job_params(job: VideoJob) -> tuple:
    return (
        job.id,
        job.filename,
        job.file_size_bytes,
        job.stage,
        job.stage_progress_pct,
        job.overall_progress_pct,
        job.total_frames,
        job.processed_frames,
        job.duration_seconds,
        job.current_fps,
        job.eta_seconds,
        job.detected_plates_count,
        job.video_url,
        getattr(job, "processed_video_url", None),
        job.error_message,
        job.created_at,
        job.completed_at,
        job.source_type,
    )


def _record_params(record: PlateRecord) -> tuple:
    return (
        record.id,
        record.job_id,
        record.job_filename,
        record.track_id,
        record.plate_number,
        record.plate_display,
        record.province,
        record.plate_type,
        record.vehicle_type,
        record.confidence_score,
        record.quality_score,
        record.crop_image_url,
        record.pts_ms,
        record.video_time_str,
        record.timestamp,
        record.speed_kmh,
        record.video_url,
        record.votes,
        record.source,
    )


class PlateRepository:
    """Persistence layer for video jobs and plate observations."""

    def __init__(self, database: Optional[str] = None) -> None:
        self.database = database
        init_db(database)

    def save_job(self, job: VideoJob) -> None:
        with connection(self.database) as conn:
            with conn.cursor() as cursor:
                cursor.execute(UPSERT_JOB_SQL, _job_params(job))

    def save_record(self, record: PlateRecord) -> None:
        with connection(self.database) as conn:
            with conn.cursor() as cursor:
                cursor.execute(UPSERT_RECORD_SQL, _record_params(record))

    def save_records(self, records: list[PlateRecord]) -> None:
        records = dedupe_records(records)
        if not records:
            return
        window_seconds = float(getattr(settings, "DB_DEDUP_WINDOW_SECONDS", 600.0))
        with connection(self.database) as conn:
            with conn.cursor() as cursor:
                if window_seconds > 0:
                    latest = self._latest_record_times(cursor, records)
                    records = [
                        record
                        for record in records
                        if not is_recent_duplicate(
                            record.timestamp,
                            latest.get(record_key(record)),
                            window_seconds,
                        )
                    ]
                for record in records:
                    cursor.execute(UPSERT_RECORD_SQL, _record_params(record))

    @staticmethod
    def _latest_record_times(
        cursor,
        records: list[PlateRecord],
    ) -> dict[tuple[str, str], datetime]:
        job_ids = sorted({record.job_id for record in records})
        plate_numbers = sorted(
            {record_key(record)[1] for record in records}
        )
        if not job_ids or not plate_numbers:
            return {}

        job_placeholders = ", ".join(["%s"] * len(job_ids))
        plate_placeholders = ", ".join(["%s"] * len(plate_numbers))
        cursor.execute(
            f"""
            SELECT `job_id`, `plate_number`, `timestamp`
            FROM `plate_records`
            WHERE `job_id` IN ({job_placeholders})
              AND `plate_number` IN ({plate_placeholders})
            """,
            (*job_ids, *plate_numbers),
        )
        latest: dict[tuple[str, str], datetime] = {}
        for row in cursor.fetchall():
            parsed = parse_timestamp(row["timestamp"])
            if parsed is None:
                continue
            key = (
                row["job_id"],
                canonicalize_plate(row["plate_number"]) or row["plate_number"],
            )
            current = latest.get(key)
            if current is None or parsed > current:
                latest[key] = parsed
        return latest

    def list_records(
        self,
        query: Optional[str] = None,
        vehicle_type: Optional[str] = None,
        job_id: Optional[str] = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        parameters: list[Any] = []
        if query:
            normalized = canonicalize_plate(query)
            clauses.append("(`plate_number` LIKE %s OR `plate_display` LIKE %s)")
            parameters.extend([f"%{normalized}%", f"%{query.upper()}%"])
        if vehicle_type and vehicle_type != "all":
            clauses.append("`vehicle_type` = %s")
            parameters.append(vehicle_type)
        if job_id:
            clauses.append("`job_id` = %s")
            parameters.append(job_id)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        parameters.append(int(limit))
        with connection(self.database) as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"{PLATE_RECORDS_WITH_JOB} {where} "
                    "ORDER BY `timestamp` DESC LIMIT %s",
                    parameters,
                )
                rows = cursor.fetchall()
        return [dict(row) for row in rows]

    def trace(self, plate_query: str) -> list[dict[str, Any]]:
        """Group all observations matching a plate or wildcard query."""
        if not plate_query or not plate_query.strip():
            return []

        raw_query = plate_query.strip()
        normalized = canonicalize_plate(raw_query.replace("*", ""))
        sql_pattern = f"%{normalized}%"
        display_pattern = f"%{raw_query.upper()}%"

        with connection(self.database) as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"""{PLATE_RECORDS_WITH_JOB}
                    WHERE `plate_number` LIKE %s OR `plate_display` LIKE %s
                    ORDER BY `timestamp` ASC
                    """,
                    (sql_pattern, display_pattern),
                )
                rows = cursor.fetchall()

        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            grouped[row["plate_number"]].append(dict(row))

        results: list[dict[str, Any]] = []
        for plate_number, records in grouped.items():
            records.sort(key=lambda item: item["timestamp"])
            first = records[0]
            last = records[-1]
            best = max(records, key=lambda item: item["quality_score"])
            results.append(
                {
                    "plate_number": plate_number,
                    "plate_display": first.get("plate_display")
                    or format_plate(plate_number),
                    "province": first.get("province") or province_name(plate_number),
                    "vehicle_type": first["vehicle_type"],
                    "plate_type": first["plate_type"],
                    "total_detections": len(records),
                    "distinct_videos": len({item["job_id"] for item in records}),
                    "first_seen": first["timestamp"],
                    "last_seen": last["timestamp"],
                    "best_crop_image_url": best["crop_image_url"],
                    "records": records,
                }
            )
        results.sort(key=lambda item: item["last_seen"], reverse=True)
        return results

    def delete_record(self, record_id: str) -> bool:
        """Delete a single plate record by ID."""
        with connection(self.database) as conn:
            with conn.cursor() as cursor:
                cursor.execute("DELETE FROM `plate_records` WHERE `id` = %s", (record_id,))
                return cursor.rowcount > 0

    def kpis(self) -> dict[str, Any]:
        with connection(self.database) as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT
                        (SELECT COUNT(*) FROM `jobs` WHERE `source_type` = 'upload') AS total_videos,
                        (SELECT COUNT(*) FROM `plate_records`) AS total_plates,
                        (SELECT COUNT(DISTINCT `plate_number`)
                         FROM `plate_records`) AS unique_plates,
                        (SELECT AVG(`confidence_score`)
                         FROM `plate_records`) AS average_confidence
                    """
                )
                row = cursor.fetchone() or {}

        return {
            "total_videos": int(row.get("total_videos") or 0),
            "total_plates_detected": int(row.get("total_plates") or 0),
            "unique_plates_count": int(row.get("unique_plates") or 0),
            "avg_accuracy_pct": round(
                float(row.get("average_confidence") or 0.0) * 100.0, 2
            ),
        }


# Global repository instance
default_repo = PlateRepository()


def insert_video_job(data: Any) -> None:
    if isinstance(data, VideoJob):
        job = data
    elif isinstance(data, dict):
        job = VideoJob(
            id=data.get("id", ""),
            filename=data.get("filename", ""),
            file_size_bytes=int(data.get("file_size_bytes") or 0),
            stage=data.get("stage") or data.get("status") or "queued",
            stage_progress_pct=float(data.get("stage_progress_pct") or 0.0),
            overall_progress_pct=float(data.get("overall_progress_pct") or 0.0),
            total_frames=int(data.get("total_frames") or 0),
            processed_frames=int(data.get("processed_frames") or 0),
            duration_seconds=float(data.get("duration_seconds") or 0.0),
            current_fps=float(data.get("current_fps") or 0.0),
            eta_seconds=float(data.get("eta_seconds") or 0.0),
            detected_plates_count=int(data.get("detected_plates_count") or 0),
            video_url=data.get("video_url"),
            processed_video_url=data.get("processed_video_url"),
            error_message=data.get("error_message"),
            created_at=data.get("created_at") or datetime.now(timezone.utc).isoformat(),
            completed_at=data.get("completed_at"),
            source_type=data.get("source_type") or "upload",
        )
    else:
        return
    default_repo.save_job(job)


def get_video_job(job_id: str) -> Optional[dict[str, Any]]:
    try:
        from api.video_manager import video_manager
        job = video_manager.get_job(job_id)
        if job:
            return job
    except Exception:
        pass
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM `jobs` WHERE `id` = %s LIMIT 1", (job_id,))
            row = cursor.fetchone()
            return dict(row) if row else None


def list_video_jobs(limit: int = 100) -> list[dict[str, Any]]:
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT * FROM `jobs` WHERE `source_type` = 'upload' ORDER BY `created_at` DESC LIMIT %s",
                (limit,),
            )
            return [dict(row) for row in cursor.fetchall()]


def delete_video_job(job_id: str) -> bool:
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("DELETE FROM `plate_records` WHERE `job_id` = %s", (job_id,))
            cursor.execute("DELETE FROM `jobs` WHERE `id` = %s", (job_id,))
            return cursor.rowcount > 0


def get_kpis() -> dict[str, Any]:
    return default_repo.kpis()


def list_records(query: Optional[str] = None, vehicle_type: Optional[str] = None, job_id: Optional[str] = None, limit: int = 500) -> list[dict[str, Any]]:
    return default_repo.list_records(query=query, vehicle_type=vehicle_type, job_id=job_id, limit=limit)


def list_plates(q: Optional[str] = None, vehicle_type: Optional[str] = None, job_id: Optional[str] = None, limit: int = 500) -> list[dict[str, Any]]:
    return default_repo.list_records(query=q, vehicle_type=vehicle_type, job_id=job_id, limit=limit)


def get_plate(plate_id: str) -> Optional[dict[str, Any]]:
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM `plate_records` WHERE `id` = %s", (plate_id,))
            row = cursor.fetchone()
            return dict(row) if row else None


def delete_plate(plate_id: str) -> bool:
    return default_repo.delete_record(plate_id)


def delete_plates(plate_ids: list[str]) -> int:
    if not plate_ids:
        return 0
    with connection() as conn:
        with conn.cursor() as cursor:
            placeholders = ", ".join(["%s"] * len(plate_ids))
            cursor.execute(f"DELETE FROM `plate_records` WHERE `id` IN ({placeholders})", plate_ids)
            return cursor.rowcount


def get_plate_trace(query_plate: str) -> list[dict[str, Any]]:
    return default_repo.trace(query_plate)


def insert_plate(data: dict[str, Any]) -> dict[str, Any]:
    norm = canonicalize_plate(data.get("plate_number", ""))
    display = data.get("plate_display") or format_plate(norm)
    rec_id = data.get("id") or f"rec-{uuid.uuid4().hex[:12]}"
    job_id = data.get("job_id") or ""
    job_fn = data.get("job_filename") or (job_id or "manual_entry")

    if job_id:
        with connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "INSERT IGNORE INTO `jobs` (`id`, `filename`, `stage`) VALUES (%s, %s, %s)",
                    (job_id, job_fn, "completed"),
                )

    record = PlateRecord(
        id=rec_id,
        job_id=job_id,
        job_filename=job_fn,
        track_id=int(data.get("track_id") or 0),
        plate_number=norm,
        plate_display=display,
        province=data.get("province") or province_name(norm),
        plate_type=data.get("plate_type", "white"),
        vehicle_type=data.get("vehicle_type", "car"),
        confidence_score=float(data.get("confidence_score") or 0.95),
        quality_score=float(data.get("quality_score") or 0.9),
        crop_image_url=data.get("crop_image_url", ""),
        pts_ms=int(data.get("pts_ms") or 0),
        video_time_str=data.get("video_time_str", "00:00"),
        timestamp=data.get("timestamp") or datetime.now(timezone.utc).isoformat(),
        speed_kmh=float(data.get("speed_kmh")) if data.get("speed_kmh") is not None else None,
        video_url=data.get("video_url", ""),
        votes=int(data.get("votes") or 1),
        source=data.get("source", ""),
    )
    default_repo.save_record(record)
    return data


def delete_plate_record(record_id: str) -> bool:
    return default_repo.delete_record(record_id)


# ==============================================================================
# Parking Management Functions (MySQL)
# ==============================================================================

def list_cameras(
    camera_type: Optional[str] = None,
    is_active: Optional[int] = None,
    *,
    parking_enabled: Optional[bool] = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if camera_type and camera_type != "ALL":
        clauses.append("`camera_type` = %s")
        params.append(camera_type)
    if is_active is not None:
        clauses.append("`is_active` = %s")
        params.append(int(is_active))
    if parking_enabled is not None:
        clauses.append("`parking_enabled` = %s")
        params.append(int(parking_enabled))
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                f"SELECT * FROM `cameras` {where} ORDER BY `created_at` DESC",
                params,
            )
            return [dict(r) for r in cursor.fetchall()]


def get_camera(camera_id: str) -> Optional[dict[str, Any]]:
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM `cameras` WHERE `id` = %s", (camera_id,))
            row = cursor.fetchone()
            return dict(row) if row else None


def upsert_camera(camera_data: dict[str, Any]) -> dict[str, Any]:
    camera_data = dict(camera_data)
    now = datetime.now(timezone.utc).isoformat()
    camera_data["id"] = camera_data.get("id") or f"CAM-{uuid.uuid4().hex[:12]}"
    existing = get_camera(camera_data["id"])
    if camera_data.get("parking_enabled") is None:
        camera_data["parking_enabled"] = (existing or {}).get("parking_enabled", 0)
    camera_data["parking_enabled"] = int(bool(camera_data["parking_enabled"]))
    camera_data["created_at"] = (existing or {}).get("created_at") or now
    camera_data["updated_at"] = now
    camera_data.setdefault("two_way_entry_sign", (existing or {}).get("two_way_entry_sign", "down"))
    fields = [
        "id", "name", "camera_type", "rtsp_url", "location", "resolution",
        "fps_limit", "is_active", "parking_enabled", "two_way_entry_sign",
        "last_heartbeat", "created_at", "updated_at"
    ]
    vals = [camera_data.get(f) for f in fields]
    sql = f"""
    INSERT INTO `cameras` ({', '.join(f'`{f}`' for f in fields)})
    VALUES ({', '.join(['%s'] * len(fields))})
    ON DUPLICATE KEY UPDATE
        `name` = VALUES(`name`),
        `camera_type` = VALUES(`camera_type`),
        `rtsp_url` = VALUES(`rtsp_url`),
        `location` = VALUES(`location`),
        `resolution` = VALUES(`resolution`),
        `fps_limit` = VALUES(`fps_limit`),
        `is_active` = VALUES(`is_active`),
        `parking_enabled` = VALUES(`parking_enabled`),
        `two_way_entry_sign` = VALUES(`two_way_entry_sign`),
        `last_heartbeat` = VALUES(`last_heartbeat`),
        `updated_at` = VALUES(`updated_at`)
    """
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(sql, vals)
    return camera_data


def delete_camera(camera_id: str) -> bool:
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("DELETE FROM `cameras` WHERE `id` = %s", (camera_id,))
            return cursor.rowcount > 0


def list_residents(
    q: Optional[str] = None,
    apartment: Optional[str] = None,
    status: Optional[str] = None,
    apartment_query: Optional[str] = None,
    plate_query: Optional[str] = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if q:
        clauses.append(
            "(`plate_number` LIKE %s OR `plate_display` LIKE %s "
            "OR `owner_name` LIKE %s OR `apartment_number` LIKE %s)"
        )
        like = f"%{q}%"
        params.extend([like, like, like, like])
    apartment = apartment or apartment_query
    if apartment:
        clauses.append("`apartment_number` LIKE %s")
        params.append(f"%{apartment}%")
    if plate_query:
        clauses.append("(`plate_number` LIKE %s OR `plate_display` LIKE %s)")
        params.extend([f"%{plate_query}%", f"%{plate_query}%"])
    if status and status != "ALL":
        clauses.append("`status` = %s")
        params.append(status)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(f"SELECT * FROM `resident_vehicles` {where} ORDER BY `created_at` DESC", params)
            return [dict(r) for r in cursor.fetchall()]


def upsert_resident_vehicle(data: dict[str, Any]) -> dict[str, Any]:
    data = dict(data)
    plate_norm = canonicalize_plate(data.get("plate_number") or "")
    if plate_norm:
        data["plate_number"] = plate_norm
        if not data.get("plate_display"):
            data["plate_display"] = format_plate(plate_norm)
    if not data.get("id"):
        data["id"] = f"RES-{uuid.uuid4().hex[:8].upper()}"
    now = datetime.now().isoformat()
    if not data.get("created_at"):
        data["created_at"] = now
    data["updated_at"] = now
    fields = [
        "id", "plate_number", "plate_display", "owner_name", "apartment_number",
        "phone_number", "vehicle_type", "rfid_card_id", "monthly_fee",
        "registered_at", "expiry_date", "status", "notes", "created_at", "updated_at"
    ]
    vals = [data.get(f) for f in fields]
    sql = f"""
    INSERT INTO `resident_vehicles` ({', '.join(f'`{f}`' for f in fields)})
    VALUES ({', '.join(['%s'] * len(fields))})
    ON DUPLICATE KEY UPDATE
        `owner_name` = VALUES(`owner_name`),
        `apartment_number` = VALUES(`apartment_number`),
        `phone_number` = VALUES(`phone_number`),
        `vehicle_type` = VALUES(`vehicle_type`),
        `rfid_card_id` = VALUES(`rfid_card_id`),
        `monthly_fee` = VALUES(`monthly_fee`),
        `expiry_date` = VALUES(`expiry_date`),
        `status` = VALUES(`status`),
        `notes` = VALUES(`notes`),
        `updated_at` = VALUES(`updated_at`)
    """
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(sql, vals)
    return data


def delete_resident_vehicle(resident_id: str) -> bool:
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("DELETE FROM `resident_vehicles` WHERE `id` = %s OR `plate_number` = %s", (resident_id, resident_id))
            return cursor.rowcount > 0


PARKING_SESSION_SELECT = """
SELECT `p`.*,
       `e`.`recording_id` AS `entry_recording_id`, `e`.`pts_ms` AS `entry_video_pts_ms`,
       `x`.`recording_id` AS `exit_recording_id`, `x`.`pts_ms` AS `exit_video_pts_ms`,
       `x`.`record_id` AS `exit_record_id`, `x`.`detected_at` AS `exit_detected_at`
FROM `parking_sessions` AS `p`
LEFT JOIN `parking_camera_events` AS `e` ON `e`.`session_id` = `p`.`id` AND `e`.`direction` = 'ENTRY'
LEFT JOIN `parking_camera_events` AS `x` ON `x`.`session_id` = `p`.`id` AND `x`.`direction` = 'EXIT'
"""


def list_parking_sessions(
    status: Optional[str] = None,
    plate: Optional[str] = None,
    ticket_type: Optional[str] = None,
    apartment: Optional[str] = None,
    limit: int = 100,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status and status != "ALL":
        clauses.append("`status` = %s")
        params.append(status)
    if plate:
        clauses.append("(`plate_number` LIKE %s OR `plate_display` LIKE %s)")
        params.extend([f"%{plate}%", f"%{plate}%"])
    if ticket_type and ticket_type != "ALL":
        clauses.append("`ticket_type` = %s")
        params.append(ticket_type)
    if apartment:
        clauses.append("`apartment_number` LIKE %s")
        params.append(f"%{apartment}%")
    if start_date:
        clauses.append("`entry_time` >= %s")
        params.append(start_date)
    if end_date:
        clauses.append("`entry_time` <= %s")
        params.append(end_date)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(int(limit))
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(f"{PARKING_SESSION_SELECT} {where} ORDER BY `entry_time` DESC LIMIT %s", params)
            return [dict(r) for r in cursor.fetchall()]


def get_parking_session(session_id: str) -> Optional[dict[str, Any]]:
    with connection() as conn:
        with conn.cursor() as cursor:
            return _parking_session_by_id(cursor, session_id)


def _parking_session_by_id(cursor, session_id: str) -> Optional[dict[str, Any]]:
    cursor.execute(f"{PARKING_SESSION_SELECT} WHERE `p`.`id` = %s", (session_id,))
    return cursor.fetchone()


def _open_parking_sessions(cursor, plate: str) -> list[dict[str, Any]]:
    cursor.execute(
        f"{PARKING_SESSION_SELECT} WHERE `p`.`plate_number` = %s AND `p`.`status` = 'PARKED' "
        "ORDER BY `p`.`entry_time` DESC LIMIT 2",
        (plate,),
    )
    return list(cursor.fetchall())


@contextmanager
def _parking_transaction(plate: str):
    with connection() as conn:
        with conn.cursor() as cursor:
            key = sha256(f"{conn.db}:parking:{plate}".encode()).hexdigest()
            cursor.execute("SELECT GET_LOCK(%s, 5) AS acquired", (key,))
            if cursor.fetchone()["acquired"] != 1:
                raise RuntimeError("Đang xử lý biển số này. Vui lòng thử lại.")
            # Closing the connection releases the lock after commit or rollback.
            yield cursor


def upsert_parking_session(data: dict[str, Any]) -> dict[str, Any]:
    with connection() as conn:
        with conn.cursor() as cursor:
            return _save_parking_session(cursor, data)


def _save_parking_session(cursor, data: dict[str, Any]) -> dict[str, Any]:
    fields = [
        "id", "plate_number", "plate_display", "vehicle_type", "ticket_type", "status",
        "entry_time", "entry_camera_id", "entry_gate_name", "entry_snapshot_url",
        "entry_plate_crop_url", "entry_confidence", "exit_time", "exit_camera_id",
        "exit_gate_name", "exit_snapshot_url", "exit_plate_crop_url", "exit_plate_number",
        "is_plate_matched", "resident_id", "apartment_number", "resident_name",
        "duration_minutes", "parking_fee", "payment_status", "notes", "created_at", "updated_at"
    ]
    vals = [data.get(f) for f in fields]
    sql = f"""
    INSERT INTO `parking_sessions` ({', '.join(f'`{f}`' for f in fields)})
    VALUES ({', '.join(['%s'] * len(fields))})
    ON DUPLICATE KEY UPDATE
        `status` = VALUES(`status`),
        `exit_time` = VALUES(`exit_time`),
        `exit_camera_id` = VALUES(`exit_camera_id`),
        `exit_gate_name` = VALUES(`exit_gate_name`),
        `exit_snapshot_url` = VALUES(`exit_snapshot_url`),
        `exit_plate_crop_url` = VALUES(`exit_plate_crop_url`),
        `exit_plate_number` = VALUES(`exit_plate_number`),
        `is_plate_matched` = VALUES(`is_plate_matched`),
        `duration_minutes` = VALUES(`duration_minutes`),
        `parking_fee` = VALUES(`parking_fee`),
        `payment_status` = VALUES(`payment_status`),
        `updated_at` = VALUES(`updated_at`)
    """
    cursor.execute(sql, vals)
    return data


def get_parking_dashboard_stats() -> dict[str, Any]:
    from datetime import timedelta
    from src.utils.settings_store import load_settings

    overstay_days = max(1, int(load_settings()["security"]["overstay_alert_days"]))
    cutoff = (datetime.now() - timedelta(days=overstay_days)).strftime("%Y-%m-%d %H:%M:%S")
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM `parking_sessions` WHERE `status` = 'PARKED') as currently_parked,
                    (SELECT COUNT(*) FROM `parking_sessions`
                        WHERE `status` = 'PARKED' AND `ticket_type` = 'RESIDENT') as resident_parked,
                    (SELECT COUNT(*) FROM `parking_sessions`
                        WHERE `status` = 'PARKED' AND `ticket_type` <> 'RESIDENT') as guest_parked,
                    (SELECT COUNT(*) FROM `parking_sessions` WHERE DATE(`entry_time`) = CURRENT_DATE) as entries_today,
                    (SELECT COUNT(*) FROM `parking_sessions` WHERE `status` = 'COMPLETED' AND DATE(`exit_time`) = CURRENT_DATE) as exits_today,
                    (SELECT COALESCE(SUM(`parking_fee`), 0) FROM `parking_sessions`
                        WHERE `status` = 'COMPLETED' AND DATE(`exit_time`) = CURRENT_DATE) as revenue_today_vnd,
                    (SELECT COUNT(*) FROM `resident_vehicles` WHERE `status` = 'ACTIVE') as total_registered_residents,
                    (SELECT COUNT(*) FROM `cameras`) as total_cameras,
                    (SELECT COUNT(*) FROM `cameras` WHERE `is_active` = 1) as active_cameras
                """
            )
            row = cursor.fetchone() or {}
    currently_parked = int(row.get("currently_parked") or 0)
    total_registered_residents = int(row.get("total_registered_residents") or 0)
    recent_sessions = list_parking_sessions(limit=10)
    return {
        "currently_parked": currently_parked,
        "resident_parked": int(row.get("resident_parked") or 0),
        "guest_parked": int(row.get("guest_parked") or 0),
        "entries_today": int(row.get("entries_today") or 0),
        "exits_today": int(row.get("exits_today") or 0),
        "revenue_today_vnd": int(row.get("revenue_today_vnd") or 0),
        "total_registered_residents": total_registered_residents,
        "total_cameras": int(row.get("total_cameras") or 0),
        "active_cameras": int(row.get("active_cameras") or 0),
        "recent_sessions": recent_sessions,
        # Backward-compatible aliases for older consumers.
        "total_parked": currently_parked,
        "total_residents": total_registered_residents,
    }


def notify_realtime(event: str, data: Any = None) -> None:
    """Safely notify realtime WebSocket manager if active."""
    try:
        from api.realtime import realtime_manager
        realtime_manager.broadcast_sync(event, data if data is not None else {})
    except Exception:
        pass


def get_resident_by_plate(plate_number: str) -> Optional[dict[str, Any]]:
    norm = canonicalize_plate(plate_number)
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM `resident_vehicles` WHERE `plate_number` = %s LIMIT 1", (norm,))
            row = cursor.fetchone()
            return dict(row) if row else None


def calculate_parking_fee(
    vehicle_type: str,
    ticket_type: str,
    duration_minutes: int,
    entry_time: Optional[Any] = None,
) -> int:
    if ticket_type == "RESIDENT":
        return 0

    try:
        from src.utils.settings_store import load_settings
        st = load_settings().get("parking", {})
    except Exception:
        st = {}

    grace = int(st.get("grace_period_minutes", 15))
    if duration_minutes <= grace:
        return 0

    tariff = st.get("tariff", {})
    motorcycle_day = int(tariff.get("motorcycle_day", 3000))
    motorcycle_night = int(tariff.get("motorcycle_night", 6000))
    car_first_2h = int(tariff.get("car_first_2h", 20000))
    car_extra_hour = int(tariff.get("car_extra_hour", 10000))

    is_night = False
    if entry_time is not None:
        if isinstance(entry_time, str):
            try:
                dt = datetime.fromisoformat(entry_time.replace("Z", "+00:00"))
                h = dt.hour
            except Exception:
                h = 12
        elif isinstance(entry_time, datetime):
            h = entry_time.hour
        else:
            h = getattr(entry_time, "hour", 12)
        day_h = int(str(st.get("day_start", "06:00")).split(":")[0])
        night_h = int(str(st.get("night_start", "22:00")).split(":")[0])
        if h < day_h or h >= night_h:
            is_night = True

    if vehicle_type in ("motorcycle", "electric_bike", "bicycle"):
        return motorcycle_night if is_night else motorcycle_day

    # Car
    if duration_minutes <= 120:
        return car_first_2h
    extra_minutes = duration_minutes - 120
    extra_hours = math.ceil(extra_minutes / 60)
    return car_first_2h + (extra_hours * car_extra_hour)


def _create_parking_session(
    cursor,
    plate_number: str,
    entry_snapshot_url: str,
    entry_plate_crop_url: str = "",
    entry_camera_id: Optional[str] = "CAM-IN-01",
    entry_gate_name: str = "Cổng Vào Làn 1",
    vehicle_type: str = "car",
    confidence: float = 0.95,
    notes: Optional[str] = None,
    *,
    observed_at: Optional[datetime] = None,
) -> dict[str, Any]:
    norm = canonicalize_plate(plate_number)
    display = format_plate(norm)
    now_dt = observed_at or datetime.now()
    now_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")
    now_iso = now_dt.isoformat()

    resident = get_resident_by_plate(norm)
    is_resident = resident is not None and resident.get("status") == "ACTIVE"

    ticket_type = "RESIDENT" if is_resident else "GUEST"
    resident_id = resident["id"] if is_resident else None
    apt_number = resident["apartment_number"] if is_resident else None
    res_name = resident["owner_name"] if is_resident else None
    veh_type = resident["vehicle_type"] if is_resident else vehicle_type

    session_id = f"PARK-{now_dt.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:12].upper()}"

    session_data = {
        "id": session_id,
        "plate_number": norm,
        "plate_display": display,
        "vehicle_type": veh_type,
        "ticket_type": ticket_type,
        "status": "PARKED",
        "entry_time": now_str,
        "entry_camera_id": entry_camera_id,
        "entry_gate_name": entry_gate_name,
        "entry_snapshot_url": entry_snapshot_url,
        "entry_plate_crop_url": entry_plate_crop_url,
        "entry_confidence": confidence,
        "exit_time": None,
        "exit_camera_id": None,
        "exit_gate_name": None,
        "exit_snapshot_url": None,
        "exit_plate_crop_url": None,
        "exit_plate_number": None,
        "is_plate_matched": None,
        "resident_id": resident_id,
        "apartment_number": apt_number,
        "resident_name": res_name,
        "duration_minutes": 0,
        "parking_fee": 0,
        "payment_status": "FREE_RESIDENT" if is_resident else "UNPAID",
        "notes": notes or ("Xe Cư Dân Chung Cư" if is_resident else "Khách vãng lai"),
        "created_at": now_iso,
        "updated_at": now_iso,
    }

    return _save_parking_session(cursor, session_data)


def _notify_parking_change(action: str, session: dict[str, Any]) -> None:
    notify_realtime("parking_updated", {"action": action, "session": session})
    notify_realtime(f"parking_{action}", session)
    notify_realtime("kpis_updated")


def check_in_vehicle(
    plate_number: str,
    entry_snapshot_url: str,
    entry_plate_crop_url: str = "",
    entry_camera_id: Optional[str] = "CAM-IN-01",
    entry_gate_name: str = "Cổng Vào Làn 1",
    vehicle_type: str = "car",
    confidence: float = 0.95,
    notes: Optional[str] = None,
) -> dict[str, Any]:
    plate = canonicalize_plate(plate_number)
    with _parking_transaction(plate) as cursor:
        open_sessions = _open_parking_sessions(cursor, plate)
        if open_sessions:
            return open_sessions[0]
        session = _create_parking_session(
            cursor, plate, entry_snapshot_url, entry_plate_crop_url, entry_camera_id,
            entry_gate_name, vehicle_type, confidence, notes,
        )
    _notify_parking_change("check_in", session)
    return session


def _quote_parking_exit(session: dict[str, Any], observed_at: datetime) -> None:
    try:
        entry_at = datetime.strptime(session["entry_time"], "%Y-%m-%d %H:%M:%S")
        minutes = max(1, int((observed_at - entry_at).total_seconds() / 60))
    except (TypeError, ValueError):
        entry_at = None
        minutes = 30
    session["duration_minutes"] = minutes
    session["parking_fee"] = calculate_parking_fee(
        session["vehicle_type"], session["ticket_type"], minutes, entry_at,
    )


def check_out_vehicle(
    plate_number: str,
    exit_snapshot_url: str,
    exit_plate_crop_url: str = "",
    exit_camera_id: Optional[str] = "CAM-OUT-01",
    exit_gate_name: str = "Cổng Ra Làn 1",
    session_id: Optional[str] = None,
    notes: Optional[str] = None,
    exit_vehicle_type: Optional[str] = None,
) -> dict[str, Any]:
    norm = canonicalize_plate(plate_number)
    chosen = get_parking_session(session_id) if session_id else None
    if session_id and not chosen:
        raise ValueError("Phiên gửi xe không tồn tại hoặc xe đã ra bãi.")

    with _parking_transaction(chosen["plate_number"] if chosen else norm) as cursor:
        if chosen:
            session = _parking_session_by_id(cursor, chosen["id"])
        else:
            sessions = _open_parking_sessions(cursor, norm)
            session = sessions[0] if len(sessions) == 1 else None
        if not session or session["status"] != "PARKED":
            raise ValueError(f"Không tìm thấy phiên gửi xe đang mở duy nhất cho biển số '{norm}'.")
        if session.get("exit_detected_at"):
            raise ValueError("Đã có lượt ra từ camera. Hãy xác nhận trong chi tiết phiên gửi xe.")

        now = datetime.now()
        if exit_vehicle_type:
            session["vehicle_type"] = exit_vehicle_type
        _quote_parking_exit(session, now)
        session.update(
            status="COMPLETED", exit_time=now.strftime("%Y-%m-%d %H:%M:%S"),
            exit_camera_id=exit_camera_id, exit_gate_name=exit_gate_name,
            exit_snapshot_url=exit_snapshot_url, exit_plate_crop_url=exit_plate_crop_url,
            exit_plate_number=norm, is_plate_matched=int(norm == session["plate_number"]),
            payment_status="FREE_RESIDENT" if session["ticket_type"] == "RESIDENT" else "PAID",
            updated_at=now.isoformat(),
        )
        if notes:
            session["notes"] = f"{session.get('notes') or ''} | {notes}"
        _save_parking_session(cursor, session)

    _notify_parking_change("check_out", session)
    return session


def record_camera_parking_event(
    record: PlateRecord, camera: dict[str, Any], recording_id: str, crop_url: str,
) -> None:
    """Apply one recognition event to the lane's parking workflow."""
    plate = canonicalize_plate(record.plate_number)
    direction = camera["camera_type"]
    if direction not in {"ENTRY", "EXIT"} or not is_valid_plate(plate):
        return
    detected_at = datetime.fromisoformat(record.timestamp).astimezone().replace(tzinfo=None)
    detected_time = detected_at.isoformat(timespec="seconds")
    gate_name = camera["name"][:128]
    session = None
    unmatched_exit = False

    with _parking_transaction(plate) as cursor:
        cursor.execute("SELECT 1 FROM `parking_camera_events` WHERE `record_id` = %s", (record.id,))
        if cursor.fetchone():
            return
        open_sessions = _open_parking_sessions(cursor, plate)
        if direction == "ENTRY" and not open_sessions:
            session = _create_parking_session(
                cursor, plate, "", crop_url, camera["id"], gate_name, record.vehicle_type,
                record.confidence_score, observed_at=detected_at,
            )
        elif direction == "EXIT":
            if len(open_sessions) == 1 and open_sessions[0]["entry_time"] <= detected_at.isoformat(sep=" ", timespec="seconds"):
                candidate = open_sessions[0]
                if not candidate.get("exit_detected_at"):
                    session = candidate
                    _quote_parking_exit(session, detected_at)
                    session.update(
                        exit_camera_id=camera["id"], exit_gate_name=gate_name,
                        exit_plate_crop_url=crop_url, exit_plate_number=plate, is_plate_matched=1,
                        updated_at=datetime.now().isoformat(),
                    )
                    _save_parking_session(cursor, session)
            else:
                unmatched_exit = True

        cursor.execute(
            "INSERT INTO `parking_camera_events` "
            "(`record_id`, `session_id`, `direction`, `recording_id`, `pts_ms`, `detected_at`) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (record.id, session["id"] if session else None, direction, recording_id, record.pts_ms, detected_time),
        )
        if session:
            session = _parking_session_by_id(cursor, session["id"])

    if session:
        if direction == "ENTRY":
            _notify_parking_change("check_in", session)
        else:
            notify_realtime("parking_exit_detected", session)
    elif unmatched_exit:
        notify_realtime("security_alert", {
            "type": "UNMATCHED_EXIT", "plate_display": record.plate_display, "gate_name": gate_name,
            "message": f"Không ghép được lượt ra của {record.plate_display} với một phiên đang gửi duy nhất.",
        })
        # Tự động đưa vào hàng chờ ngoại lệ để bảo vệ xử lý thủ công
        try:
            create_parking_exception({
                "exception_type": "EXIT_WITHOUT_ENTRY",
                "plate_number": record.plate_number,
                "plate_display": record.plate_display,
                "direction": "EXIT",
                "gate_name": gate_name,
                "camera_id": camera.get("id"),
                "session_id": None,
                "original_image_url": crop_url,
                "created_by": "system_ai",
                "status": "PENDING",
            })
        except Exception:
            # Không làm gián đoạn luồng ghi nhận sự kiện camera
            pass


def confirm_camera_exit(session_id: str, record_id: str, payment_confirmed: bool = False) -> dict[str, Any]:
    existing = get_parking_session(session_id)
    if not existing:
        raise KeyError(session_id)
    with _parking_transaction(existing["plate_number"]) as cursor:
        session = _parking_session_by_id(cursor, session_id)
        if not session or session.get("exit_record_id") != record_id:
            raise ValueError("Lượt ra đã thay đổi. Vui lòng cập nhật bằng chứng.")
        if session["status"] == "COMPLETED":
            return session
        if session["status"] != "PARKED" or session["exit_plate_number"] != session["plate_number"]:
            raise ValueError("Phiên gửi xe cần được đối soát trước khi xác nhận.")
        is_resident = session["ticket_type"] == "RESIDENT"
        if not is_resident and session["parking_fee"] > 0 and not payment_confirmed:
            raise ValueError("Hãy xác nhận đã thu phí gửi xe trước khi cho xe ra.")
        session.update(
            status="COMPLETED",
            exit_time=datetime.fromisoformat(session["exit_detected_at"]).strftime("%Y-%m-%d %H:%M:%S"),
            payment_status="FREE_RESIDENT" if is_resident else "PAID",
            updated_at=datetime.now().isoformat(),
        )
        _save_parking_session(cursor, session)
    _notify_parking_change("check_out", session)
    return session


def dismiss_camera_exit(session_id: str, record_id: str) -> dict[str, Any]:
    existing = get_parking_session(session_id)
    if not existing:
        raise KeyError(session_id)
    with _parking_transaction(existing["plate_number"]) as cursor:
        session = _parking_session_by_id(cursor, session_id)
        if not session or session["status"] != "PARKED":
            raise ValueError("Chỉ có thể bỏ lượt ra đang chờ xác nhận.")
        if not session.get("exit_detected_at"):
            return session
        if session["exit_record_id"] != record_id:
            raise ValueError("Lượt ra đã thay đổi. Vui lòng cập nhật bằng chứng.")
        # Keep the consumed record ID so a retry cannot attach the rejected observation again.
        cursor.execute(
            "UPDATE `parking_camera_events` SET `session_id` = NULL WHERE `session_id` = %s AND `direction` = 'EXIT'",
            (session_id,),
        )
        session.update(
            exit_camera_id=None, exit_gate_name=None, exit_snapshot_url=None,
            exit_plate_crop_url=None, exit_plate_number=None, is_plate_matched=None,
            duration_minutes=0, parking_fee=0, updated_at=datetime.now().isoformat(),
        )
        _save_parking_session(cursor, session)
        session = _parking_session_by_id(cursor, session_id)
    notify_realtime("parking_exit_detected", session)
    return session


# ==============================================================================
# Parking Exception Queue (Xử lý ngoại lệ bãi xe)
# ==============================================================================

EXCEPTION_TYPES = {
    "UNREADABLE_PLATE": "Không đọc được biển số",
    "MULTIPLE_MATCHES": "Nhiều lượt cùng khớp",
    "EXIT_WITHOUT_ENTRY": "Lượt ra không tìm được lượt vào",
    "LOST_TICKET": "Mất vé",
    "PLATE_MISMATCH": "Biển số vào/ra không khớp",
    "MANUAL_CORRECTION": "Sửa biển có lý do",
    "DIRECTION_UNKNOWN": "Không xác định được chiều xe",
}

EXCEPTION_STATUSES = {"PENDING", "RESOLVED", "REJECTED"}


def create_parking_exception(data: dict[str, Any]) -> dict[str, Any]:
    """Tạo một bản ghi ngoại lệ cần bảo vệ xử lý (exception queue)."""
    data = dict(data)
    exception_id = data.get("id") or f"EXC-{uuid.uuid4().hex[:12].upper()}"
    now = datetime.now(timezone.utc).isoformat()

    exc_type = str(data.get("exception_type", "UNREADABLE_PLATE")).upper()
    if exc_type not in EXCEPTION_TYPES:
        raise ValueError(f"Loại ngoại lệ không hợp lệ: {exc_type}")

    status = str(data.get("status", "PENDING")).upper()
    if status not in EXCEPTION_STATUSES:
        raise ValueError(f"Trạng thái ngoại lệ không hợp lệ: {status}")

    fields = [
        "id", "exception_type", "plate_number", "plate_display",
        "corrected_plate_number", "corrected_plate_display", "correction_reason",
        "direction", "gate_name", "camera_id", "session_id",
        "original_image_url", "corrected_image_url", "status",
        "created_by", "resolved_by", "resolved_at", "created_at", "updated_at",
    ]
    vals = [
        exception_id,
        exc_type,
        data.get("plate_number", ""),
        data.get("plate_display", ""),
        data.get("corrected_plate_number"),
        data.get("corrected_plate_display"),
        data.get("correction_reason"),
        data.get("direction", "EXIT"),
        data.get("gate_name"),
        data.get("camera_id"),
        data.get("session_id"),
        data.get("original_image_url"),
        data.get("corrected_image_url"),
        status,
        data.get("created_by"),
        data.get("resolved_by"),
        data.get("resolved_at"),
        now,
        now,
    ]
    sql = f"""
    INSERT INTO `parking_exceptions` ({', '.join(f'`{f}`' for f in fields)})
    VALUES ({', '.join(['%s'] * len(fields))})
    ON DUPLICATE KEY UPDATE
        `exception_type` = VALUES(`exception_type`),
        `plate_number` = VALUES(`plate_number`),
        `plate_display` = VALUES(`plate_display`),
        `corrected_plate_number` = VALUES(`corrected_plate_number`),
        `corrected_plate_display` = VALUES(`corrected_plate_display`),
        `correction_reason` = VALUES(`correction_reason`),
        `direction` = VALUES(`direction`),
        `gate_name` = VALUES(`gate_name`),
        `camera_id` = VALUES(`camera_id`),
        `session_id` = VALUES(`session_id`),
        `original_image_url` = VALUES(`original_image_url`),
        `corrected_image_url` = VALUES(`corrected_image_url`),
        `status` = VALUES(`status`),
        `updated_at` = VALUES(`updated_at`)
    """
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(sql, vals)
    notify_realtime("parking_exception_created", {
        "exception_id": exception_id,
        "exception_type": exc_type,
        "plate_number": data.get("plate_number", ""),
        "direction": data.get("direction", "EXIT"),
        "gate_name": data.get("gate_name"),
        "created_at": now,
    })
    notify_realtime("kpis_updated")
    return {
        "id": exception_id,
        "exception_type": exc_type,
        "status": status,
        "created_at": now,
    }


def list_parking_exceptions(
    status: Optional[str] = None,
    exception_type: Optional[str] = None,
    gate_name: Optional[str] = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Lấy danh sách ngoại lệ bãi xe để bảo vệ xử lý."""
    clauses: list[str] = []
    params: list[Any] = []
    if status and status != "ALL":
        clauses.append("`status` = %s")
        params.append(status)
    if exception_type and exception_type != "ALL":
        clauses.append("`exception_type` = %s")
        params.append(exception_type)
    if gate_name:
        clauses.append("`gate_name` LIKE %s")
        params.append(f"%{gate_name}%")
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(int(limit))
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                f"SELECT * FROM `parking_exceptions` {where} "
                "ORDER BY `created_at` DESC LIMIT %s",
                params,
            )
            return [dict(r) for r in cursor.fetchall()]


def get_parking_exception(exception_id: str) -> Optional[dict[str, Any]]:
    """Lấy chi tiết 1 bản ghi ngoại lệ theo ID."""
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM `parking_exceptions` WHERE `id` = %s", (exception_id,))
            row = cursor.fetchone()
            return dict(row) if row else None


def resolve_parking_exception(
    exception_id: str,
    corrected_plate_number: Optional[str],
    correction_reason: str,
    resolved_by: str,
    status: str = "RESOLVED",
) -> dict[str, Any]:
    """Bảo vệ xử lý ngoại lệ: sửa biển số, ghi lý do, người xử lý, thời điểm."""
    if status not in EXCEPTION_STATUSES:
        raise ValueError(f"Trạng thái không hợp lệ: {status}")

    now = datetime.now(timezone.utc).isoformat()
    corrected_display = ""
    if corrected_plate_number:
        from src.utils.plate_validator import canonicalize_plate, format_plate
        corrected_display = format_plate(canonicalize_plate(corrected_plate_number) or corrected_plate_number)

    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                UPDATE `parking_exceptions`
                SET `corrected_plate_number` = %s,
                    `corrected_plate_display` = %s,
                    `correction_reason` = %s,
                    `status` = %s,
                    `resolved_by` = %s,
                    `resolved_at` = %s,
                    `updated_at` = %s
                WHERE `id` = %s
                """,
                (
                    corrected_plate_number,
                    corrected_display,
                    correction_reason,
                    status,
                    resolved_by,
                    now,
                    now,
                    exception_id,
                ),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"Không tìm thấy ngoại lệ {exception_id}")

    notify_realtime("parking_exception_resolved", {
        "exception_id": exception_id,
        "status": status,
        "resolved_by": resolved_by,
        "resolved_at": now,
    })
    notify_realtime("kpis_updated")
    return get_parking_exception(exception_id) or {}


def delete_parking_exception(exception_id: str) -> bool:
    """Xóa một bản ghi ngoại lệ (bảo vệ từ chối / hủy bản ghi)."""
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("DELETE FROM `parking_exceptions` WHERE `id` = %s", (exception_id,))
            return cursor.rowcount > 0


def exception_kpis() -> dict[str, Any]:
    """Thống kê ngoại lệ theo trạng thái cho dashboard bảo vệ."""
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT `status`, COUNT(*) AS cnt
                FROM `parking_exceptions`
                GROUP BY `status`
                """
            )
            rows = cursor.fetchall()
    result = {"PENDING": 0, "RESOLVED": 0, "REJECTED": 0, "total": 0}
    for row in rows:
        result[row["status"]] = int(row["cnt"] or 0)
        result["total"] += int(row["cnt"] or 0)
    return result


def create_parking_exception_wrapper(data: dict[str, Any]) -> dict[str, Any]:
    return create_parking_exception(data)


def list_parking_exceptions_wrapper(
    status: Optional[str] = None,
    exception_type: Optional[str] = None,
    gate_name: Optional[str] = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    return list_parking_exceptions(status=status, exception_type=exception_type, gate_name=gate_name, limit=limit)


def get_parking_exception_wrapper(exception_id: str) -> Optional[dict[str, Any]]:
    return get_parking_exception(exception_id)


def resolve_parking_exception_wrapper(
    exception_id: str,
    corrected_plate_number: Optional[str],
    correction_reason: str,
    resolved_by: str,
    status: str = "RESOLVED",
) -> dict[str, Any]:
    return resolve_parking_exception(
        exception_id=exception_id,
        corrected_plate_number=corrected_plate_number,
        correction_reason=correction_reason,
        resolved_by=resolved_by,
        status=status,
    )


def delete_parking_exception_wrapper(exception_id: str) -> bool:
    return delete_parking_exception(exception_id)


# ==============================================================================
# BÀN GIAO CA & ĐỐI SOÁT DOANH THU (Shift Handover)
# ==============================================================================

def _normalize_shift_time(value: Optional[Any], fallback: datetime) -> str:
    """Chuẩn hóa thời điểm bàn giao về 'YYYY-MM-DD HH:MM:SS' (giờ máy chủ)."""
    if value in (None, ""):
        return fallback.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value).strip().replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            try:
                dt = datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
            except ValueError as exc:
                raise ValueError(f"Thời gian không hợp lệ: {value}") from exc
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _shift_window(started_at: Optional[Any], ended_at: Optional[Any]) -> tuple[str, str]:
    end_dt = datetime.now() if not ended_at else None
    end_str = _normalize_shift_time(ended_at, end_dt or datetime.now())
    end_parsed = datetime.strptime(end_str, "%Y-%m-%d %H:%M:%S")
    start_str = _normalize_shift_time(started_at, end_parsed - timedelta(hours=12))
    if start_str > end_str:
        raise ValueError("Thời điểm bắt đầu ca phải trước thời điểm kết thúc ca.")
    return start_str, end_str


def parking_shift_report(
    started_at: Optional[Any] = None,
    ended_at: Optional[Any] = None,
) -> dict[str, Any]:
    """Tổng hợp số liệu một ca: lượt vào/ra, doanh thu, miễn phí và lượt còn mở."""
    start_str, end_str = _shift_window(started_at, ended_at)

    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT COUNT(*) AS cnt,
                       COALESCE(SUM(`ticket_type` = 'RESIDENT'), 0) AS resident,
                       COALESCE(SUM(`ticket_type` = 'GUEST'), 0) AS guest
                FROM `parking_sessions`
                WHERE `entry_time` BETWEEN %s AND %s
                """,
                (start_str, end_str),
            )
            entry_row = cursor.fetchone() or {}

            cursor.execute(
                """
                SELECT COALESCE(`entry_gate_name`, '—') AS gate_name, COUNT(*) AS cnt
                FROM `parking_sessions`
                WHERE `entry_time` BETWEEN %s AND %s
                GROUP BY COALESCE(`entry_gate_name`, '—')
                ORDER BY cnt DESC
                """,
                (start_str, end_str),
            )
            entry_gates = [{"gate_name": r["gate_name"], "count": int(r["cnt"] or 0)} for r in cursor.fetchall()]

            cursor.execute(
                """
                SELECT COUNT(*) AS cnt,
                       COALESCE(SUM(`ticket_type` = 'RESIDENT'), 0) AS resident,
                       COALESCE(SUM(`ticket_type` = 'GUEST'), 0) AS guest,
                       COALESCE(SUM(CASE WHEN `payment_status` = 'PAID' THEN `parking_fee` ELSE 0 END), 0) AS paid_vnd,
                       COALESCE(SUM(`payment_status` = 'PAID'), 0) AS paid_count,
                       COALESCE(SUM(`payment_status` = 'FREE_RESIDENT'), 0) AS free_resident_count,
                       COALESCE(SUM(CASE WHEN `ticket_type` = 'GUEST' AND `payment_status` <> 'PAID' THEN 1 ELSE 0 END), 0) AS unpaid_count,
                       COALESCE(SUM(`is_plate_matched` = 0), 0) AS plate_mismatch_count
                FROM `parking_sessions`
                WHERE `status` = 'COMPLETED' AND `exit_time` BETWEEN %s AND %s
                """,
                (start_str, end_str),
            )
            exit_row = cursor.fetchone() or {}

            cursor.execute(
                """
                SELECT COALESCE(`exit_gate_name`, '—') AS gate_name, COUNT(*) AS cnt
                FROM `parking_sessions`
                WHERE `status` = 'COMPLETED' AND `exit_time` BETWEEN %s AND %s
                GROUP BY COALESCE(`exit_gate_name`, '—')
                ORDER BY cnt DESC
                """,
                (start_str, end_str),
            )
            exit_gates = [{"gate_name": r["gate_name"], "count": int(r["cnt"] or 0)} for r in cursor.fetchall()]

            cursor.execute(
                """
                SELECT COUNT(*) AS total,
                       COALESCE(SUM(`status` = 'PENDING'), 0) AS pending,
                       COALESCE(SUM(`status` = 'RESOLVED'), 0) AS resolved,
                       COALESCE(SUM(`status` = 'REJECTED'), 0) AS rejected
                FROM `parking_exceptions`
                """,
            )
            exception_row = cursor.fetchone() or {}

    open_sessions = list_parking_sessions(status="PARKED", limit=200)

    return {
        "window": {"started_at": start_str, "ended_at": end_str},
        "entries": {
            "count": int(entry_row.get("cnt") or 0),
            "resident": int(entry_row.get("resident") or 0),
            "guest": int(entry_row.get("guest") or 0),
            "by_gate": entry_gates,
        },
        "exits": {
            "count": int(exit_row.get("cnt") or 0),
            "resident": int(exit_row.get("resident") or 0),
            "guest": int(exit_row.get("guest") or 0),
            "by_gate": exit_gates,
        },
        "revenue": {
            "paid_vnd": int(exit_row.get("paid_vnd") or 0),
            "paid_count": int(exit_row.get("paid_count") or 0),
            "free_resident_count": int(exit_row.get("free_resident_count") or 0),
            "unpaid_count": int(exit_row.get("unpaid_count") or 0),
            "plate_mismatch_count": int(exit_row.get("plate_mismatch_count") or 0),
        },
        "open_sessions": open_sessions,
        "open_count": len(open_sessions),
        "exceptions": {
            "total": int(exception_row.get("total") or 0),
            "pending": int(exception_row.get("pending") or 0),
            "resolved": int(exception_row.get("resolved") or 0),
            "rejected": int(exception_row.get("rejected") or 0),
        },
    }


def create_shift_handover(data: dict[str, Any]) -> dict[str, Any]:
    """Chốt số liệu ca và lưu bản bàn giao để hai ca đối soát cùng một bộ số."""
    shift_name = str(data.get("shift_name") or "Ca trực").strip() or "Ca trực"
    started_at, ended_at = _shift_window(data.get("started_at"), data.get("ended_at"))
    report = parking_shift_report(started_at, ended_at)

    shift_id = data.get("id") or f"SHIFT-{uuid.uuid4().hex[:12].upper()}"
    now = datetime.now(timezone.utc).isoformat()
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO `parking_shift_handovers`
                    (`id`, `shift_name`, `started_at`, `ended_at`, `opened_by`,
                     `closed_by`, `totals_json`, `notes`, `created_at`)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    shift_id,
                    shift_name[:64],
                    started_at,
                    ended_at,
                    data.get("opened_by"),
                    data.get("closed_by"),
                    json.dumps(report, ensure_ascii=False),
                    data.get("notes"),
                    now,
                ),
            )
    notify_realtime("shift_handover_created", {
        "shift_id": shift_id,
        "shift_name": shift_name,
        "started_at": started_at,
        "ended_at": ended_at,
        "closed_by": data.get("closed_by"),
    })
    return get_shift_handover(shift_id) or {}


def _decode_shift_row(row: dict[str, Any]) -> dict[str, Any]:
    result = dict(row)
    raw = result.pop("totals_json", None)
    try:
        result["report"] = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        result["report"] = {}
    return result


def list_shift_handovers(limit: int = 50) -> list[dict[str, Any]]:
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT * FROM `parking_shift_handovers` ORDER BY `ended_at` DESC LIMIT %s",
                (int(limit),),
            )
            return [_decode_shift_row(row) for row in cursor.fetchall()]


def get_shift_handover(shift_id: str) -> Optional[dict[str, Any]]:
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM `parking_shift_handovers` WHERE `id` = %s", (shift_id,))
            row = cursor.fetchone()
            return _decode_shift_row(row) if row else None
