import type { StartCameraPayload } from "./cameraApi";

export type CameraSettings = Required<Pick<StartCameraPayload,
  | "min_votes"
  | "duration_seconds"
  | "stride"
  | "ocr_mode"
  | "save_db"
  | "save_video"
  | "stream_max_fps"
  | "jpeg_quality"
  | "confidence_threshold"
>>;

const STORAGE_KEY = "smart-alpr.camera-settings";

export const DEFAULT_CAMERA_SETTINGS: CameraSettings = {
  min_votes: 2,
  duration_seconds: null,
  stride: 2,
  ocr_mode: "char",
  save_db: false,
  save_video: false,
  stream_max_fps: 12,
  jpeg_quality: 80,
  confidence_threshold: 0.5,
};

function numberInRange(value: unknown, min: number, max: number): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= min && value <= max;
}

export function loadCameraSettings(): CameraSettings {
  const defaults = DEFAULT_CAMERA_SETTINGS;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    const saved = raw ? JSON.parse(raw) as Record<string, unknown> | null : null;
    if (!saved) return defaults;

    const { min_votes, duration_seconds, stride, ocr_mode, save_db, save_video,
      stream_max_fps, jpeg_quality, confidence_threshold } = saved;
    return {
      min_votes: numberInRange(min_votes, 1, 20) && Number.isInteger(min_votes) ? min_votes : defaults.min_votes,
      duration_seconds: typeof duration_seconds === "number" && Number.isFinite(duration_seconds) && duration_seconds > 0
        ? duration_seconds : defaults.duration_seconds,
      stride: numberInRange(stride, 1, 5) && Number.isInteger(stride) ? stride : defaults.stride,
      ocr_mode: ocr_mode === "char" || ocr_mode === "hybrid" || ocr_mode === "easyocr" ? ocr_mode : defaults.ocr_mode,
      save_db: typeof save_db === "boolean" ? save_db : defaults.save_db,
      save_video: typeof save_video === "boolean" ? save_video : defaults.save_video,
      stream_max_fps: numberInRange(stream_max_fps, 1, 30) ? stream_max_fps : defaults.stream_max_fps,
      jpeg_quality: numberInRange(jpeg_quality, 30, 95) && Number.isInteger(jpeg_quality) ? jpeg_quality : defaults.jpeg_quality,
      confidence_threshold: numberInRange(confidence_threshold, 0.1, 1) ? confidence_threshold : defaults.confidence_threshold,
    };
  } catch {
    return defaults;
  }
}

export function saveCameraSettings(settings: CameraSettings): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(settings));
  } catch {
    // Settings still apply in the current tab if browser storage is unavailable.
  }
}
