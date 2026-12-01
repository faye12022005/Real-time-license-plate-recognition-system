"""Shared policy for AI barrier notifications after parking events are committed."""

import math
from typing import Any, Callable


def apply_gate_automation(
    session: dict[str, Any],
    direction: str,
    confidence: float,
    gate_name: str,
    ai_settings: dict[str, Any],
    notify: Callable,
) -> dict[str, Any]:
    session["auto_barrier_open"] = False
    if not ai_settings.get("auto_open_enabled", True):
        session["barrier_reason"] = "Tự động mở barie đang tắt trong cấu hình."
        return session
    if direction == "EXIT" and (
        not session.get("is_plate_matched") or session.get("status") != "COMPLETED"
    ):
        session["barrier_reason"] = "Lượt ra cần khớp biển số và được xác nhận."
        return session

    threshold = max(
        float(ai_settings.get("auto_open_min_confidence", 90)),
        float(ai_settings.get("min_confidence", 80)),
    ) / 100
    if not math.isfinite(confidence) or confidence <= 0 or confidence < threshold:
        session["barrier_reason"] = f"Độ tin cậy AI chưa đạt ngưỡng mở barie {threshold * 100:.0f}%."
        return session

    seconds = max(1, min(60, int(ai_settings.get("barrier_open_seconds", 5))))
    session["auto_barrier_open"] = True
    session["barrier_open_seconds"] = seconds
    notify("barrier_open", {
        "session_id": session.get("id"),
        "plate_number": session.get("plate_number"),
        "plate_display": session.get("plate_display"),
        "direction": direction,
        "gate_name": gate_name,
        "confidence": round(confidence * 100, 1),
        "duration_seconds": seconds,
        "message": f"Yêu cầu mở barie {seconds}s cho xe {session.get('plate_display')}",
    })
    return session
