"""System AI/storage settings and retention endpoints."""

from typing import Any, Dict

from fastapi import APIRouter, Body, HTTPException
from pydantic import ValidationError

from src.utils.settings_store import (
    cleanup_storage,
    get_storage_usage,
    load_settings,
    save_settings,
)

router = APIRouter(prefix="/settings", tags=["Settings"])


@router.get("")
def get_settings():
    """Return persisted system settings with defaults merged in."""
    return load_settings()


@router.put("")
def update_settings(payload: Dict[str, Any] = Body(...)):
    """Persist AI thresholds and retention settings."""
    try:
        return save_settings(payload)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_context=False))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Không thể lưu cấu hình: {exc}")


@router.get("/storage")
def get_storage():
    """Return disk usage for captures, parking captures, and uploaded videos."""
    try:
        return get_storage_usage()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Không thể đọc dung lượng ổ đĩa: {exc}")


@router.post("/cleanup")
def run_cleanup(payload: Dict[str, Any] | None = Body(None)):
    """Delete old media files according to the configured retention windows.

    Accepts an optional settings body so the UI can clean up using unsaved values;
    otherwise the persisted settings are used.
    """
    try:
        return cleanup_storage(payload or load_settings())
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_context=False))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Dọn dẹp thất bại: {exc}")
