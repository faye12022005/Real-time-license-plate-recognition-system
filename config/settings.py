"""Application settings for the ALPR system."""

import os
from pathlib import Path
from typing import Optional


def _env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _optional_env_flag(name: str) -> Optional[bool]:
    raw = os.getenv(name)
    if raw is None:
        return None
    return raw.strip().lower() in {"1", "true", "yes", "on"}


PROJECT_ROOT = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv

    load_dotenv(PROJECT_ROOT / ".env")
    load_dotenv(PROJECT_ROOT / ".env.local")
except ImportError:  # dotenv is optional for minimal deployments
    pass

DATA_DIR = PROJECT_ROOT / "data"
MODELS_DIR = DATA_DIR / "models"
CAPTURES_DIR = DATA_DIR / "captures"
SAMPLE_VIDEOS_DIR = DATA_DIR / "sample_videos"
UPLOAD_DIR = DATA_DIR / "uploads"
OUTPUT_DIR = PROJECT_ROOT / "output"

MYSQL_HOST = os.getenv("ALPR_MYSQL_HOST", os.getenv("MYSQL_HOST", "127.0.0.1"))
MYSQL_PORT = int(os.getenv("ALPR_MYSQL_PORT", os.getenv("MYSQL_PORT", "3306")))
MYSQL_USER = os.getenv("ALPR_MYSQL_USER", os.getenv("MYSQL_USER", "root"))
MYSQL_PASSWORD = os.getenv("ALPR_MYSQL_PASSWORD", os.getenv("MYSQL_PASSWORD", "123456789"))
MYSQL_DATABASE = os.getenv("ALPR_MYSQL_DATABASE", os.getenv("MYSQL_DATABASE", "alpr"))
MYSQL_CHARSET = "utf8mb4"

DEFAULT_ADMIN_USERNAME = os.getenv("ALPR_ADMIN_USERNAME", "admin")
DEFAULT_ADMIN_PASSWORD = os.getenv("ALPR_ADMIN_PASSWORD", "admin123")
DEFAULT_ADMIN_EMAIL = os.getenv("ALPR_ADMIN_EMAIL", "admin@alpr.local")

LEGACY_SQLITE_PATH = DATA_DIR / "alpr.db"
DB_PATH = LEGACY_SQLITE_PATH
SAMPLES_DIR = SAMPLE_VIDEOS_DIR

def _env_model_path(name: str, default: Path) -> Path:
    configured = os.getenv(name)
    if not configured:
        return default
    path = Path(configured)
    return path if path.is_absolute() else PROJECT_ROOT / path


VEHICLE_MODEL_PATH = _env_model_path(
    "ALPR_VEHICLE_MODEL", MODELS_DIR / "vehicle_detector.pt"
)
PLATE_MODEL_PATH = _env_model_path("ALPR_PLATE_MODEL", MODELS_DIR / "plate_detector.pt")
CHAR_MODEL_PATH = _env_model_path(
    "ALPR_CHAR_MODEL", MODELS_DIR / "plate_char_detector.pt"
)

VEHICLE_CLASSES = (
    "bicycle",
    "bus",
    "car",
    "motorbike",
    "rickshaw",
    "truck",
    "van",
)

VEHICLE_TYPE_MAP = {
    "bicycle": "motorcycle",
    "bus": "bus",
    "car": "car",
    "motorbike": "motorcycle",
    "rickshaw": "motorcycle",
    "truck": "truck",
    "van": "car",
}

PLATE_CONFIDENCE = float(os.getenv("ALPR_PLATE_CONF", "0.25"))
VEHICLE_CONFIDENCE = float(os.getenv("ALPR_VEHICLE_CONF", "0.30"))
CHAR_CONFIDENCE = float(os.getenv("ALPR_CHAR_CONF", "0.20"))
IOU_THRESHOLD = float(os.getenv("ALPR_IOU", "0.50"))
IMAGE_SIZE = int(os.getenv("ALPR_IMGSZ", "512"))
OCR_IMAGE_SIZE = int(os.getenv("ALPR_OCR_IMGSZ", str(IMAGE_SIZE)))

# Compatibility aliases
DETECTOR_CONF_THRESHOLD = PLATE_CONFIDENCE
DETECTOR_IOU_THRESHOLD = IOU_THRESHOLD
# "auto" resolves to CUDA, then Apple MPS, then CPU inside the detector.
DETECTOR_DEVICE = os.getenv("ALPR_DEVICE", "auto")
DETECTOR_HALF = _optional_env_flag("ALPR_HALF")
ENABLE_VEHICLE_DETECTOR = _env_flag("ALPR_ENABLE_VEHICLE_DETECTOR", True)
OCR_USE_GPU = _optional_env_flag("ALPR_OCR_GPU")
PLATE_CROP_PADDING = 10

OCR_MIN_CONFIDENCE = 0.25
OCR_CHAR_SHORTCUT_CONFIDENCE = 0.60
OCR_EASY_MAX_VARIANTS = 2
OCR_EASY_EARLY_EXIT_CONFIDENCE = 0.70
OCR_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

FRAME_STRIDE = int(os.getenv("ALPR_FRAME_STRIDE", "1"))
VIDEO_DEFAULT_STRIDE = int(os.getenv("ALPR_VIDEO_STRIDE", "5"))
VIDEO_DEFAULT_OCR_MODE = os.getenv("ALPR_VIDEO_OCR_MODE", "char")
OCR_FRAME_INTERVAL = int(os.getenv("ALPR_OCR_INTERVAL", "2"))
TRACK_IOU_THRESHOLD = 0.30
TRACK_MAX_AGE = 30
MIN_PLATE_VOTES = int(os.getenv("ALPR_MIN_PLATE_VOTES", "2"))
HIGH_CONFIDENCE_ACCEPT = 0.75
REALTIME_PLATE_COOLDOWN_SECONDS = 300
VIDEO_DEDUP_WINDOW_SECONDS = 30.0
VIDEO_DEDUP_MAX_EDIT_DISTANCE = 1
DB_DEDUP_WINDOW_SECONDS = float(os.getenv("ALPR_DB_DEDUP_WINDOW_SECONDS", "600"))

STREAM_QUEUE_SIZE = 32
STREAM_RECONNECT_ATTEMPTS = 10
STREAM_RECONNECT_DELAY = 1.0

PARKING_DIR = DATA_DIR / "parking_captures"

SAVE_CROPS = True
SAVE_ANNOTATED_VIDEO = True
JPEG_QUALITY = 92


def ensure_directories() -> None:
    """Create runtime directories if they do not exist."""
    for directory in (
        DATA_DIR,
        MODELS_DIR,
        CAPTURES_DIR,
        SAMPLE_VIDEOS_DIR,
        UPLOAD_DIR,
        OUTPUT_DIR,
        PARKING_DIR,
    ):
        directory.mkdir(parents=True, exist_ok=True)
