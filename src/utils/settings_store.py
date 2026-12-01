"""Persistent AI/storage settings and media cleanup helpers."""

from __future__ import annotations

import copy
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any, Dict, Optional
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from config.settings import CAPTURES_DIR, DATA_DIR, PARKING_DIR, SAMPLES_DIR

SETTINGS_FILE = DATA_DIR / "system_settings.json"

DEFAULT_SETTINGS: Dict[str, Any] = {
    "ai": {
        "auto_open_enabled": True,
        "auto_open_min_confidence": 90,
        "barrier_open_seconds": 5,
        "min_confidence": 80,
        "plate_tolerance": 1,
        "evidence_mode": "both",
    },
    "storage": {
        "auto_cleanup_enabled": False,
        "video_retention_days": 30,
        "crop_retention_days": 90,
    },
}


class AIConfiguration(BaseModel):
    auto_open_enabled: bool = True
    auto_open_min_confidence: int = Field(default=90, ge=70, le=100)
    barrier_open_seconds: int = Field(default=5, ge=1, le=60)
    min_confidence: int = Field(default=80, ge=50, le=100)
    plate_tolerance: int = Field(default=1, ge=0, le=2)
    evidence_mode: Literal["crop", "full", "both"] = "both"

    @model_validator(mode="after")
    def check_threshold_order(self):
        if self.auto_open_min_confidence < self.min_confidence:
            raise ValueError("Ngưỡng mở barie phải lớn hơn hoặc bằng ngưỡng nhận diện tối thiểu.")
        return self


class StorageConfiguration(BaseModel):
    auto_cleanup_enabled: bool = False
    video_retention_days: int = Field(default=30, ge=1, le=365)
    crop_retention_days: int = Field(default=90, ge=1, le=3650)


def validate_settings(settings: Dict[str, Any]) -> Dict[str, Any]:
    merged = _deep_merge(DEFAULT_SETTINGS, {
        key: value for key, value in settings.items() if key in DEFAULT_SETTINGS
    })
    merged["ai"] = AIConfiguration.model_validate(merged["ai"]).model_dump()
    merged["storage"] = StorageConfiguration.model_validate(merged["storage"]).model_dump()
    return merged


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """Merge override into base without losing newly added default keys."""
    result = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def load_settings() -> Dict[str, Any]:
    """Load settings from disk, falling back to defaults on missing/corrupt JSON."""
    if not SETTINGS_FILE.is_file():
        return copy.deepcopy(DEFAULT_SETTINGS)

    try:
        with SETTINGS_FILE.open("r", encoding="utf-8") as handle:
            stored = json.load(handle)
        if not isinstance(stored, dict):
            raise ValueError("Settings root must be a JSON object")
        merged = _deep_merge(DEFAULT_SETTINGS, stored)
        # Older files allowed the minimum to exceed the barrier threshold.
        ai = merged.get("ai", {})
        ai["auto_open_min_confidence"] = max(
            ai["auto_open_min_confidence"], ai["min_confidence"],
        )
        return validate_settings(merged)
    except Exception:
        return copy.deepcopy(DEFAULT_SETTINGS)


def save_settings(settings: Dict[str, Any]) -> Dict[str, Any]:
    """Persist merged settings atomically and return the stored object."""
    merged = validate_settings(_deep_merge(load_settings(), settings or {}))
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    temp_path = SETTINGS_FILE.with_suffix(".tmp")

    with temp_path.open("w", encoding="utf-8") as handle:
        json.dump(merged, handle, ensure_ascii=False, indent=2)
    os.replace(temp_path, SETTINGS_FILE)
    return merged


def _dir_usage(path: Path) -> Dict[str, Any]:
    total_bytes = 0
    file_count = 0
    if path.exists():
        for item in path.rglob("*"):
            try:
                if item.is_file():
                    total_bytes += item.stat().st_size
                    file_count += 1
            except OSError:
                continue

    return {
        "path": str(path),
        "size_bytes": total_bytes,
        "size_mb": round(total_bytes / (1024 * 1024), 2),
        "file_count": file_count,
    }


def get_storage_usage() -> Dict[str, Any]:
    """Return disk usage for the media directories and the hosting volume."""
    folders = {
        "captures": _dir_usage(CAPTURES_DIR),
        "parking_captures": _dir_usage(PARKING_DIR),
        "sample_videos": _dir_usage(SAMPLES_DIR),
    }
    total_bytes = sum(item["size_bytes"] for item in folders.values())

    try:
        disk = shutil.disk_usage(str(DATA_DIR))
        disk_info = {
            "total_bytes": disk.total,
            "used_bytes": disk.used,
            "free_bytes": disk.free,
            "total_gb": round(disk.total / (1024 ** 3), 2),
            "used_gb": round(disk.used / (1024 ** 3), 2),
            "free_gb": round(disk.free / (1024 ** 3), 2),
            "used_percent": round((disk.used / disk.total) * 100, 1) if disk.total else 0,
        }
    except OSError:
        disk_info = {}

    return {
        "folders": folders,
        "total_size_bytes": total_bytes,
        "total_size_mb": round(total_bytes / (1024 * 1024), 2),
        "disk": disk_info,
        "settings_file": str(SETTINGS_FILE),
    }


def _remove_old_files(root: Path, cutoff_ts: float, label: str) -> Dict[str, Any]:
    deleted_files = 0
    freed_bytes = 0
    if not root.exists():
        return {"label": label, "deleted_files": 0, "freed_bytes": 0}

    for item in root.rglob("*"):
        try:
            if not item.is_file():
                continue
            if item.name in {".gitkeep", ".DS_Store"}:
                continue
            if item.stat().st_mtime >= cutoff_ts:
                continue
            size = item.stat().st_size
            item.unlink()
            deleted_files += 1
            freed_bytes += size
        except OSError:
            continue

    # Remove empty capture sub-directories after pruning old crops.
    if root in (CAPTURES_DIR, PARKING_DIR):
        for child in root.iterdir():
            try:
                if child.is_dir() and not any(child.iterdir()):
                    child.rmdir()
            except OSError:
                continue

    return {"label": label, "deleted_files": deleted_files, "freed_bytes": freed_bytes}


def cleanup_storage(settings: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Delete media files older than configured retention windows."""
    current = validate_settings(settings or load_settings())
    storage = current.get("storage", {}) if isinstance(current, dict) else {}
    video_days = max(0, int(storage.get("video_retention_days", 30)))
    crop_days = max(0, int(storage.get("crop_retention_days", 90)))

    now = time.time()
    video_cutoff = now - video_days * 86400
    crop_cutoff = now - crop_days * 86400

    results = [
        _remove_old_files(SAMPLES_DIR, video_cutoff, "sample_videos"),
        _remove_old_files(CAPTURES_DIR, crop_cutoff, "captures"),
        _remove_old_files(PARKING_DIR, crop_cutoff, "parking_captures"),
    ]
    deleted_files = sum(item["deleted_files"] for item in results)
    freed_bytes = sum(item["freed_bytes"] for item in results)

    return {
        "status": "success",
        "message": f"Đã dọn {deleted_files} tệp, giải phóng {round(freed_bytes / (1024 * 1024), 2)} MB",
        "deleted_files": deleted_files,
        "freed_bytes": freed_bytes,
        "freed_mb": round(freed_bytes / (1024 * 1024), 2),
        "video_retention_days": video_days,
        "crop_retention_days": crop_days,
        "details": results,
    }
