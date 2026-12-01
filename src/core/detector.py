"""License plate detection using Ultralytics YOLO models."""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Sequence

import numpy as np

from src.models import Detection
from src.utils.logger import get_logger

LOGGER = get_logger(__name__)


def resolve_device(device: Optional[str]) -> str:
    """Resolve ``auto`` to the best available torch device."""
    requested = (device or "auto").strip()
    if requested.lower() not in {"", "auto"}:
        return requested

    try:
        import torch

        if torch.cuda.is_available():
            return "cuda:0"
        mps = getattr(torch.backends, "mps", None)
        if mps is not None and mps.is_available():
            return "mps"
    except Exception:  # noqa: BLE001 - torch is optional at import time
        pass
    return "cpu"


class YoloDetector:
    """Thin wrapper around an Ultralytics YOLO detection model."""

    def __init__(
        self,
        model_path: str | Path,
        confidence: float = 0.25,
        iou: float = 0.5,
        imgsz: int = 640,
        device: Optional[str] = None,
        half: Optional[bool] = None,
        **kwargs,
    ) -> None:
        if "conf_thresh" in kwargs:
            confidence = kwargs["conf_thresh"]
        if "iou_thresh" in kwargs:
            iou = kwargs["iou_thresh"]
        self.model_path = Path(model_path)
        if not self.model_path.exists():
            raise FileNotFoundError(
                f"Model not found: {self.model_path}. "
                "Copy the trained .pt file into data/models/ or pass --models-dir."
            )

        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise ImportError(
                "ultralytics is required to run detection. Install dependencies with "
                "'pip install -r requirements.txt'."
            ) from exc

        self.confidence = float(confidence)
        self.iou = float(iou)
        self.imgsz = int(imgsz)
        self.device = resolve_device(device)
        self.half = self.device.startswith("cuda") if half is None else bool(half)
        if self.half and not self.device.startswith("cuda"):
            self.half = False
        self.model = YOLO(str(self.model_path))
        self.names = self._resolve_names()
        LOGGER.info(
            "Loaded %s on %s (imgsz=%d, half=%s)",
            self.model_path.name,
            self.device,
            self.imgsz,
            self.half,
        )

    def _resolve_names(self) -> dict[int, str]:
        names = getattr(self.model, "names", {}) or {}
        if isinstance(names, list):
            return {index: str(name) for index, name in enumerate(names)}
        return {int(index): str(name) for index, name in names.items()}

    def predict(
        self,
        image: np.ndarray,
        confidence: Optional[float] = None,
        classes: Optional[Sequence[int]] = None,
    ) -> list[Detection]:
        """Run inference on a BGR image."""
        if image is None or image.size == 0:
            return []

        predict_kwargs = {
            "source": image,
            "conf": self.confidence if confidence is None else float(confidence),
            "iou": self.iou,
            "imgsz": self.imgsz,
            "device": self.device,
            "classes": list(classes) if classes is not None else None,
            "verbose": False,
        }
        if self.half:
            try:
                results = self.model.predict(quantize=16, **predict_kwargs)
            except (TypeError, ValueError):
                results = self.model.predict(half=True, **predict_kwargs)
        else:
            results = self.model.predict(**predict_kwargs)
        if not results:
            return []

        result = results[0]
        boxes = getattr(result, "boxes", None)
        if boxes is None or len(boxes) == 0:
            return []

        xyxy = boxes.xyxy.cpu().numpy()
        confidences = boxes.conf.cpu().numpy()
        class_ids = boxes.cls.cpu().numpy().astype(int)

        detections: list[Detection] = []
        for (x1, y1, x2, y2), confidence_value, class_id in zip(xyxy, confidences, class_ids):
            class_name = self.names.get(int(class_id), str(class_id))
            detections.append(
                Detection(
                    x1=int(round(x1)),
                    y1=int(round(y1)),
                    x2=int(round(x2)),
                    y2=int(round(y2)),
                    confidence=float(confidence_value),
                    class_id=int(class_id),
                    class_name=class_name,
                )
            )
        return detections


class PlateDetector(YoloDetector):
    """Detector trained on the single `license_plate` class."""

    def __init__(
        self,
        model_path: Optional[str | Path] = None,
        **kwargs,
    ) -> None:
        from config import settings
        path = model_path or settings.PLATE_MODEL_PATH
        super().__init__(model_path=path, **kwargs)

