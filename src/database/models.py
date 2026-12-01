"""Data models for ALPR database (Video Jobs, Plates, Cameras, Parking Sessions)."""

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, Optional


@dataclass
class CameraModel:
    """Represents a gate or lane camera in the parking lot."""

    id: str  # e.g., "CAM-IN-01", "CAM-OUT-01"
    name: str  # e.g., "Camera Cổng Vào Làn 1 - Sảnh A"
    camera_type: str  # "ENTRY", "EXIT", "TWO_WAY"
    rtsp_url: str  # RTSP URL or "0" for webcam
    location: str = "Cổng chính"
    resolution: str = "1920x1080"
    fps_limit: int = 25
    is_active: int = 1  # 1 = active, 0 = inactive
    last_heartbeat: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ParkingSessionModel:
    """Represents an apartment parking session (Vehicle entry -> Parking -> Vehicle exit)."""

    id: str  # e.g. "PARK-20261022-001"
    plate_number: str  # e.g. "51F88234"
    plate_display: str  # e.g. "51F-882.34"
    status: str = "PARKED"  # "PARKED" (in lot), "COMPLETED" (left lot), "CANCELLED"

    # Entry flow details (Khi xe vào bãi)
    entry_time: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    entry_camera_id: Optional[str] = None
    entry_gate_name: str = "Cổng Vào Làn 1"
    entry_snapshot_url: str = ""  # Full snapshot photo of car entering
    entry_plate_crop_url: str = ""  # Cropped plate photo
    entry_confidence: float = 0.95

    # Exit flow details (Khi xe ra khỏi bãi)
    exit_time: Optional[str] = None  # Departure timestamp
    exit_camera_id: Optional[str] = None
    exit_gate_name: Optional[str] = None
    exit_snapshot_url: Optional[str] = None  # Full snapshot photo of car leaving
    exit_plate_crop_url: Optional[str] = None  # Cropped plate photo at exit
    exit_plate_number: Optional[str] = None  # License plate recognized at exit
    is_plate_matched: Optional[int] = None  # 1 = Match, 0 = Mismatch warning

    # Fee metadata
    duration_minutes: int = 0
    parking_fee: int = 0
    payment_status: str = "UNPAID"  # "PAID", "UNPAID"
    notes: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ParkingCaptureModel:
    """Represents a camera capture event with full snapshot and cropped license plate."""

    id: str
    session_id: Optional[str]
    camera_id: str
    capture_type: str  # "ENTRY", "EXIT", "TRIGGER"
    plate_number: str
    snapshot_url: str
    plate_crop_url: Optional[str] = None
    confidence: float = 0.95
    captured_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
