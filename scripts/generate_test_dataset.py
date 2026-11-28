"""Tạo bộ video kiểm thử cho hàng chờ ngoại lệ bãi xe (P1-4).

Sinh các video mô phỏng camera cổng vào/ra với các tình huống:
1. Xe cư dân vào (biển rõ, khớp cư dân)
2. Xe khách vào (biển rõ, khách vãng lai)
3. Biển khó đọc (mờ, nhỏ, ngược sáng)
4. Xe ra không tìm lượt vào (UNMATCHED_EXIT → ngoại lệ)
5. Biển vào/ra không khớp (PLATE_MISMATCH → ngoại lệ)

Mỗi video được lưu vào data/sample_videos/ và kèm file manifest JSON
ghi rõ kịch bản, biển số dự kiến, loại ngoại lệ (nếu có).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "data" / "sample_videos" / "test_dataset"
MANIFEST_PATH = OUTPUT_DIR / "manifest.json"

WIDTH = 1280
HEIGHT = 720
FPS = 25
DURATION_SEC = 5  # mỗi video 5 giây

# Các biển số dùng thử (chuẩn VN, đã canonicalize)
PLATES = {
    "resident": "51F88234",      # Cư dân (có trong resident_vehicles)
    "guest": "30F99988",        # Khách vãng lai
    "unmatched_exit": "29A56789",  # Xe ra không tìm lượt vào
    "mismatch_entry": "61A88888",  # Vào với biển A
    "mismatch_exit": "61A88889",   # Ra với biển B (sai 1 số)
    "hard_to_read": "59P234567",   # Biển xe máy khó đọc
}

SCENARIOS = [
    {
        "name": "resident_entry",
        "pair": "resident_51F88234",
        "plate": PLATES["resident"],
        "gate": "Cổng Vào Làn 1",
        "camera": "CAM-IN-01",
        "direction": "ENTRY",
        "exception": None,
        "resident": {"owner_name": "Cư dân kiểm thử", "apartment_number": "TEST-101"},
        "description": "Xe cư dân vào bãi, biển rõ, khớp căn hộ.",
    },
    {
        "name": "resident_exit",
        "pair": "resident_51F88234",
        "plate": PLATES["resident"],
        "gate": "Cổng Ra Làn 1",
        "camera": "CAM-OUT-01",
        "direction": "EXIT",
        "exception": None,
        "description": "Xe cư dân ra bãi, biển khớp lượt vào, vé tháng miễn phí.",
    },
    {
        "name": "guest_entry",
        "pair": "guest_30F99988",
        "plate": PLATES["guest"],
        "gate": "Cổng Vào Làn 1",
        "camera": "CAM-IN-01",
        "direction": "ENTRY",
        "exception": None,
        "description": "Xe khách vào bãi, biển rõ, ticket GUEST.",
    },
    {
        "name": "guest_exit",
        "pair": "guest_30F99988",
        "plate": PLATES["guest"],
        "gate": "Cổng Ra Làn 1",
        "camera": "CAM-OUT-01",
        "direction": "EXIT",
        "exception": None,
        "description": "Xe khách ra bãi, tính phí theo thời gian đỗ.",
    },
    {
        "name": "hard_to_read_plate",
        "pair": None,
        "plate": PLATES["hard_to_read"],
        "gate": "Cổng Vào Làn 1",
        "camera": "CAM-IN-01",
        "direction": "ENTRY",
        "exception": "UNREADABLE_PLATE",
        "description": "Biển xe máy mờ, nhỏ, AI khó đọc → ngoại lệ.",
    },
    {
        "name": "exit_without_entry",
        "pair": None,
        "plate": PLATES["unmatched_exit"],
        "gate": "Cổng Ra Làn 1",
        "camera": "CAM-OUT-01",
        "direction": "EXIT",
        "exception": "EXIT_WITHOUT_ENTRY",
        "description": "Xe ra nhưng không tìm được lượt vào → ngoại lệ bảo vệ xử lý.",
    },
    {
        "name": "plate_mismatch_entry",
        "pair": "mismatch_61A88888",
        "plate": PLATES["mismatch_entry"],
        "gate": "Cổng Vào Làn 1",
        "camera": "CAM-IN-01",
        "direction": "ENTRY",
        "exception": None,
        "description": "Xe vào với biển 61A-888.88.",
    },
    {
        "name": "plate_mismatch_exit",
        "pair": "mismatch_61A88888",
        "plate": PLATES["mismatch_exit"],
        "gate": "Cổng Ra Làn 1",
        "camera": "CAM-OUT-01",
        "direction": "EXIT",
        "exception": "PLATE_MISMATCH",
        "description": "Biển lúc ra khác biển lúc vào (61A88889 vs 61A88888) → ngoại lệ.",
    },
    {
        "name": "duplicate_recognition",
        "pair": None,
        "plate": PLATES["resident"],
        "gate": "Cổng Vào Làn 1",
        "camera": "CAM-IN-01",
        "direction": "ENTRY",
        "exception": None,
        "repeat": 2,
        "description": "Cùng một biển bị nhận diện lặp 2 lần trong một lượt vào → không tạo thêm phiên.",
    },
]


def _draw_vehicle(frame: np.ndarray, plate_text: str, blurry: bool = False) -> None:
    """Vẽ xe + biển số đơn giản lên khung hình (dùng cho synthesize test)."""
    # Nền đường
    frame[:] = (40, 42, 45)

    # Vẽ thân xe (hình chữ nhật xám)
    cv2.rectangle(frame, (300, 260), (980, 520), (120, 120, 120), -1)
    cv2.rectangle(frame, (320, 280), (960, 420), (90, 90, 90), -1)  # cabin

    # Bánh xe
    cv2.circle(frame, (360, 510), 45, (30, 30, 30), -1)
    cv2.circle(frame, (920, 510), 45, (30, 30, 30), -1)

    # Vùng biển số (hình chữ nhật trắng ở sau xe)
    plate_x1, plate_y1 = 560, 430
    plate_x2, plate_y2 = 720, 490
    cv2.rectangle(frame, (plate_x1, plate_y1), (plate_x2, plate_y2), (255, 255, 255), -1)
    cv2.rectangle(frame, (plate_x1, plate_y1), (plate_x2, plate_y2), (0, 0, 0), 3)

    # Vẽ chữ biển số
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = 1.6 if not blurry else 0.9
    thickness = 4 if not blurry else 2
    (tw, th), _ = cv2.getTextSize(plate_text, font, scale, thickness)
    tx = plate_x1 + (plate_x2 - plate_x1 - tw) // 2
    ty = plate_y1 + (plate_y2 - plate_y1 + th) // 2

    if blurry:
        # Làm mờ bằng Gaussian blur trước khi vẽ chữ
        plate_region = frame[plate_y1:plate_y2, plate_x1:plate_x2].copy()
        plate_region = cv2.GaussianBlur(plate_region, (21, 21), 0)
        frame[plate_y1:plate_y2, plate_x1:plate_x2] = plate_region
        cv2.putText(frame, plate_text, (tx, ty), font, scale, (0, 0, 0), thickness, cv2.LINE_AA)
        plate_region = frame[plate_y1:plate_y2, plate_x1:plate_x2].copy()
        plate_region = cv2.GaussianBlur(plate_region, (15, 15), 0)
        frame[plate_y1:plate_y2, plate_x1:plate_x2] = plate_region
    else:
        cv2.putText(frame, plate_text, (tx, ty), font, scale, (0, 0, 0), thickness, cv2.LINE_AA)

    # Thông tin camera
    cv2.putText(frame, "CAM-GATE | 2026-10-22 16:30:00", (30, 40),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2, cv2.LINE_AA)


def generate_video(scenario: dict) -> tuple[Path, dict]:
    """Sinh 1 video MP4 test và trả (path, manifest_entry)."""
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    video_name = f"{scenario['name']}.mp4"
    video_path = OUTPUT_DIR / video_name

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    out = cv2.VideoWriter(str(video_path), fourcc, FPS, (WIDTH, HEIGHT))
    blurry = scenario.get("exception") == "UNREADABLE_PLATE"

    for _ in range(FPS * DURATION_SEC):
        frame = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
        _draw_vehicle(frame, scenario["plate"], blurry=blurry)
        out.write(frame)

    out.release()

    manifest_entry = {
        "file": video_name,
        "scenario": scenario["name"],
        "pair": scenario.get("pair"),
        "plate": scenario["plate"],
        "gate": scenario["gate"],
        "camera": scenario["camera"],
        "direction": scenario["direction"],
        "exception_type": scenario.get("exception"),
        "repeat": int(scenario.get("repeat", 1)),
        "resident": scenario.get("resident"),
        "description": scenario["description"],
        "duration_seconds": DURATION_SEC,
        "fps": FPS,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    return video_path, manifest_entry


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    # Xóa video cũ để manifest và thư mục luôn khớp nhau.
    for old_video in OUTPUT_DIR.glob("*.mp4"):
        old_video.unlink()

    manifest = {
        "dataset": "ALPR Parking Test Dataset",
        "version": "1.0",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "videos": [],
    }

    for scenario in SCENARIOS:
        video_path, entry = generate_video(scenario)
        manifest["videos"].append(entry)
        print(f"[OK] {entry['file']} - {scenario['description'].encode('ascii', 'ignore').decode()}")

    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[SUCCESS] Created {len(SCENARIOS)} test videos at {OUTPUT_DIR}")
    print(f"[INFO] Manifest: {MANIFEST_PATH}")


if __name__ == "__main__":
    main()