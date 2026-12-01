"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  Camera,
  CheckCircle2,
  Gauge,
  Link2,
  Loader2,
  MapPin,
  Monitor,
  Radio,
  RefreshCw,
  Save,
  X,
} from "lucide-react";
import { CameraInput, CameraType, ParkingCamera } from "@/types";
import { testCameraStream, type TestStreamResult } from "@/lib/cameraApi";

interface CameraFormModalProps {
  open: boolean;
  camera: ParkingCamera | null;
  onClose: () => void;
  onSave: (payload: CameraInput, verification?: TestStreamResult) => Promise<void>;
  initialTest?: {
    status: "testing" | "success" | "error";
    message?: string;
  };
}

const EMPTY_FORM: CameraInput = {
  name: "",
  camera_type: "ENTRY",
  rtsp_url: "",
  location: "Cổng chính",
  resolution: "1920x1080",
  fps_limit: 25,
  is_active: 1,
  parking_enabled: true,
  two_way_entry_sign: "down",
};

const RESOLUTIONS = ["640x480", "1280x720", "1920x1080", "2560x1440", "3840x2160"];

const CAMERA_TYPES: Array<{ value: CameraType; label: string; hint: string }> = [
  { value: "ENTRY", label: "Làn vào", hint: "Camera kiểm soát xe vào bãi" },
  { value: "EXIT", label: "Làn ra", hint: "Camera kiểm soát xe ra bãi" },
  { value: "TWO_WAY", label: "Hai chiều", hint: "Camera dùng chung cho cả vào và ra" },
];

const INPUT_CLASS =
  "w-full px-3 py-2.5 text-xs bg-surface-muted border border-border rounded-xl text-content-primary placeholder:text-content-muted focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/20 focus:bg-surface transition-colors";

const LABEL_CLASS =
  "block text-[11px] font-bold uppercase tracking-wider text-content-secondary mb-1.5";

export function CameraFormModal({
  open,
  camera,
  onClose,
  onSave,
  initialTest,
}: CameraFormModalProps) {
  const [form, setForm] = useState<CameraInput>(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<TestStreamResult | null>(null);
  const [testedSource, setTestedSource] = useState("");
  const dialogRef = useRef<HTMLDivElement>(null);

  const isEditing = Boolean(camera);

  useEffect(() => {
    if (!open) return;

    if (camera) {
      setForm({
        id: camera.id,
        name: camera.name,
        camera_type: camera.camera_type,
        rtsp_url: camera.rtsp_url,
        location: camera.location,
        resolution: camera.resolution,
        fps_limit: camera.fps_limit,
        is_active: camera.is_active,
        parking_enabled: Boolean(camera.parking_enabled),
        two_way_entry_sign: camera.two_way_entry_sign || "down",
      });
      if (initialTest?.status === "success") {
        setTestResult({
          ok: true,
          connected: true,
          width: 0,
          height: 0,
          fps: 0,
          normalized_url: camera.rtsp_url,
          message: initialTest.message || "Đã kiểm tra kết nối trước đó.",
        });
        setTestedSource(camera.rtsp_url);
      } else if (initialTest?.status === "error") {
        setTestResult({
          ok: false,
          connected: false,
          width: 0,
          height: 0,
          fps: 0,
          normalized_url: camera.rtsp_url,
          message: initialTest.message || "Lần kiểm tra gần nhất không thành công.",
        });
        setTestedSource("");
      } else {
        setTestResult(null);
        setTestedSource("");
      }
    } else {
      setForm(EMPTY_FORM);
      setTestResult(null);
      setTestedSource("");
    }
    setError(null);
    setSaving(false);
    setTesting(false);
  }, [open, camera, initialTest?.status, initialTest?.message]);

  useEffect(() => {
    if (!open) return;

    const previousFocus = document.activeElement as HTMLElement | null;
    dialogRef.current?.focus();
    return () => {
      previousFocus?.focus?.();
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !saving) onClose();
      if (event.key !== "Tab" || !dialogRef.current) return;

      const focusables = Array.from(
        dialogRef.current.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
        )
      ).filter((element) => element.offsetParent !== null);
      if (focusables.length === 0) return;

      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      const active = document.activeElement;
      if (event.shiftKey && (active === first || active === dialogRef.current)) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && active === last) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, saving, onClose]);

  if (!open) return null;

  const update = <K extends keyof CameraInput>(key: K, value: CameraInput[K]) => {
    if (key === "rtsp_url") {
      setTestResult(null);
      setTestedSource("");
    }
    setForm((prev) => ({ ...prev, [key]: value }));
  };

  const cleanUrl = form.rtsp_url.trim();
  const verified = Boolean(
    testResult?.connected && testedSource && testedSource === cleanUrl
  );

  const handleTestConnection = async () => {
    if (!cleanUrl) {
      setError("Vui lòng nhập luồng RTSP hoặc số hiệu webcam (0) trước khi kiểm tra.");
      setTestResult(null);
      setTestedSource("");
      return;
    }

    setTesting(true);
    setError(null);
    setTestResult(null);
    try {
      const result = await testCameraStream(cleanUrl, 15);
      const workingUrl = (result.normalized_url || cleanUrl).trim();
      setTestResult(result);
      setTestedSource(result.connected ? workingUrl : "");
      if (result.connected) {
        setForm((prev) => ({
          ...prev,
          rtsp_url: workingUrl,
          resolution:
            result.width > 0 && result.height > 0
              ? `${result.width}x${result.height}`
              : prev.resolution,
          fps_limit:
            result.fps >= 1 && result.fps <= 60
              ? Math.round(result.fps)
              : prev.fps_limit,
        }));
      }
    } catch (err) {
      setTestResult({
        ok: false,
        connected: false,
        width: 0,
        height: 0,
        fps: 0,
        normalized_url: cleanUrl,
        message:
          err instanceof Error ? err.message : "Không thể kết nối tới luồng camera.",
      });
      setTestedSource("");
    } finally {
      setTesting(false);
    }
  };

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);

    const name = form.name.trim();
    const rtspUrl = form.rtsp_url.trim();
    const location = form.location.trim();
    const cameraId = form.id?.trim();

    if (!name) {
      setError("Vui lòng nhập tên camera.");
      return;
    }
    if (!rtspUrl) {
      setError("Vui lòng nhập luồng RTSP hoặc số hiệu webcam (0).");
      return;
    }
    if (!location) {
      setError("Vui lòng nhập vị trí lắp đặt camera.");
      return;
    }
    if (!Number.isFinite(form.fps_limit) || form.fps_limit < 1 || form.fps_limit > 60) {
      setError("FPS phải nằm trong khoảng 1 - 60.");
      return;
    }
    if (form.is_active === 1 && !verified) {
      setError(
        "Camera đang bật nhưng chưa kiểm tra kết nối thành công. Hãy bấm 'Kiểm tra kết nối', hoặc tắt 'Kích hoạt camera' để lưu cấu hình ở trạng thái tạm dừng."
      );
      return;
    }

    const payload: CameraInput = {
      ...(cameraId ? { id: cameraId } : {}),
      name,
      camera_type: form.camera_type,
      rtsp_url: rtspUrl,
      location,
      resolution: form.resolution,
      fps_limit: Math.round(form.fps_limit),
      is_active: form.is_active,
      parking_enabled: form.parking_enabled,
      two_way_entry_sign: form.two_way_entry_sign || "down",
    };

    try {
      setSaving(true);
      await onSave(payload, verified ? testResult || undefined : undefined);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể lưu cấu hình camera.");
      setSaving(false);
    }
  };

  const resolutionOptions = Array.from(
    new Set([...RESOLUTIONS, form.resolution].filter(Boolean))
  );

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 backdrop-blur-sm p-4 animate-in fade-in duration-150"
      onClick={() => {
        if (!saving) onClose();
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="camera-form-title"
        tabIndex={-1}
        className="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-2xl bg-surface border border-border shadow-2xl animate-in zoom-in-95 duration-150 focus:outline-none"
        onClick={(event) => event.stopPropagation()}
      >
        {/* Header */}
        <div className="sticky top-0 z-10 flex items-start justify-between gap-4 px-6 py-5 bg-surface border-b border-border/80">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-primary-light border border-primary-border text-primary flex items-center justify-center shrink-0">
              <Camera className="w-5 h-5" />
            </div>
            <div>
              <h2
                id="camera-form-title"
                className="font-heading font-black text-base text-content-primary tracking-tight"
              >
                {isEditing ? "Cập nhật Camera" : "Thêm Camera mới"}
              </h2>
              <p className="text-[11px] text-content-muted mt-0.5">
                {isEditing
                  ? `Chỉnh sửa cấu hình kết nối của ${camera?.id}`
                  : "Kết nối luồng RTSP IP Camera hoặc Webcam của máy chủ"}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={saving}
            className="p-1.5 rounded-lg text-content-muted hover:text-content-primary hover:bg-surface-muted transition-colors disabled:opacity-50"
            aria-label="Đóng"
            title="Đóng"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-5">
          {error && (
            <div
              role="alert"
              className="flex items-start gap-2.5 p-3 rounded-xl bg-red-50 border border-red-200 text-status-error"
            >
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <p className="text-xs leading-relaxed">{error}</p>
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            {/* Camera ID */}
            <div>
              <label className={LABEL_CLASS} htmlFor="camera-id">
                Mã Camera {isEditing ? "" : "(tùy chọn)"}
              </label>
              <input
                id="camera-id"
                name="camera_id"
                type="text"
                autoComplete="off"
                spellCheck={false}
                value={form.id ?? ""}
                onChange={(event) => update("id", event.target.value)}
                disabled={saving || isEditing}
                placeholder="VD: CAM-IN-01 (bỏ trống để tự sinh)"
                className={`${INPUT_CLASS} font-mono disabled:opacity-60`}
              />
            </div>

            {/* Camera name */}
            <div>
              <label className={LABEL_CLASS} htmlFor="camera-name">
                Tên Camera <span className="text-status-error">*</span>
              </label>
              <input
                id="camera-name"
                name="camera_name"
                type="text"
                autoComplete="off"
                value={form.name}
                onChange={(event) => update("name", event.target.value)}
                disabled={saving}
                placeholder="VD: Camera Cổng Vào Làn 1"
                className={INPUT_CLASS}
              />
            </div>
          </div>

          {/* Camera Type */}
          <div>
            <span id="camera-type-label" className={LABEL_CLASS}>Hướng kiểm soát</span>
            <div
              role="group"
              aria-labelledby="camera-type-label"
              className="grid grid-cols-1 sm:grid-cols-3 gap-2.5"
            >
              {CAMERA_TYPES.map((type) => {
                const selected = form.camera_type === type.value;
                return (
                  <button
                    key={type.value}
                    type="button"
                    aria-pressed={selected}
                    disabled={saving}
                    onClick={() => setForm((current) => ({
                      ...current,
                      camera_type: type.value,
                    }))}
                    className={`text-left p-3 rounded-xl border transition-all disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40 ${
                      selected
                        ? "bg-primary-light border-primary/50 shadow-xs"
                        : "bg-surface-muted border-border hover:border-slate-300"
                    }`}
                  >
                    <span
                      className={`flex items-center gap-1.5 text-xs font-bold ${
                        selected ? "text-primary" : "text-content-primary"
                      }`}
                    >
                      <Radio className="w-3.5 h-3.5" />
                      {type.label}
                    </span>
                    <span className="block text-[10px] text-content-muted mt-1 leading-snug">
                      {type.hint}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Two-way entry direction */}
          {form.camera_type === "TWO_WAY" && (
            <div>
              <label className={LABEL_CLASS} htmlFor="camera-entry-sign">
                Hướng xe vào theo quỹ đạo
              </label>
              <select
                id="camera-entry-sign"
                value={form.two_way_entry_sign || "down"}
                onChange={(event) =>
                  update("two_way_entry_sign", event.target.value as CameraInput["two_way_entry_sign"])
                }
                disabled={saving}
                className={INPUT_CLASS}
              >
                <option value="down">Đi xuống khung hình (mặc định)</option>
                <option value="up">Đi lên khung hình</option>
                <option value="left">Đi sang trái</option>
                <option value="right">Đi sang phải</option>
              </select>
              <p className="text-[10px] text-content-muted mt-1.5 leading-relaxed">
                Xe đi ngược hướng này được ghi nhận là lượt ra. Xe dừng hoặc quay đầu không đủ
                quãng đường sẽ được chuyển vào hàng chờ ngoại lệ thay vì đoán chiều.
              </p>
            </div>
          )}

          {/* RTSP URL */}
          <div>
            <label className={LABEL_CLASS} htmlFor="camera-rtsp">
              Luồng kết nối RTSP / Webcam <span className="text-status-error">*</span>
            </label>
            <div className="relative">
              <Link2 className="w-4 h-4 text-content-muted absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                id="camera-rtsp"
                name="rtsp_url"
                type="text"
                autoComplete="off"
                spellCheck={false}
                value={form.rtsp_url}
                onChange={(event) => update("rtsp_url", event.target.value)}
                disabled={saving}
                placeholder="rtsp://admin:password@192.168.1.100:554/Streaming/Channels/101"
                className={`${INPUT_CLASS} pl-9 font-mono`}
              />
            </div>
            <p className="text-[10px] text-content-muted mt-1.5 leading-relaxed">
              Nhập <span className="font-mono font-bold">0</span> để dùng webcam của máy chủ Backend.
              Với IP Camera, dùng đúng URL RTSP kèm user/password nếu có.
            </p>
          </div>

          {/* Connection verification */}
          <div className="rounded-xl border border-border bg-surface-muted/60 p-3.5 space-y-3">
            <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0">
                <p className="text-xs font-bold text-content-primary">
                  Xác minh luồng trước khi lưu
                </p>
                <p className="text-[10px] text-content-muted mt-0.5 leading-relaxed">
                  Bắt buộc khi camera đang bật. Hệ thống mở thử luồng và đọc khung hình thật,
                  không chỉ kiểm tra cú pháp URL.
                </p>
              </div>
              <button
                type="button"
                onClick={handleTestConnection}
                disabled={testing || saving || !cleanUrl}
                className="flex min-h-[44px] shrink-0 items-center justify-center gap-2 rounded-xl border border-border bg-surface px-3.5 py-2 text-xs font-bold text-content-primary shadow-2xs transition-colors hover:border-primary/50 hover:bg-primary-light hover:text-primary disabled:cursor-not-allowed disabled:opacity-50"
              >
                {testing ? (
                  <Loader2 className="w-4 h-4 animate-spin text-primary" />
                ) : (
                  <RefreshCw className="w-4 h-4" />
                )}
                <span>
                  {testing
                    ? "Đang kiểm tra…"
                    : testResult?.connected
                      ? "Kiểm tra lại"
                      : "Kiểm tra kết nối"}
                </span>
              </button>
            </div>

            {testResult && (
              <div
                role="status"
                className={`flex items-start gap-2.5 rounded-xl border p-3 text-xs ${
                  testResult.connected
                    ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                    : "border-red-200 bg-red-50 text-red-700"
                }`}
              >
                {testResult.connected ? (
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
                ) : (
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
                )}
                <div className="min-w-0 flex-1">
                  <p className="font-bold">
                    {testResult.connected
                      ? "Kết nối thành công"
                      : "Không kết nối được camera"}
                  </p>
                  <p className="mt-0.5 text-[11px] leading-relaxed opacity-90">
                    {testResult.message}
                  </p>
                  {testResult.connected && (
                    <p className="mt-1 font-mono text-[10px] font-bold text-emerald-700">
                      {testResult.width}×{testResult.height} • {testResult.fps} FPS
                    </p>
                  )}
                </div>
              </div>
            )}

            {form.is_active === 1 && !verified && (
              <p className="flex items-start gap-1.5 text-[10px] font-semibold leading-relaxed text-amber-700">
                <AlertCircle className="mt-0.5 h-3 w-3 shrink-0" />
                Camera đang bật: cần kiểm tra kết nối thành công trước khi lưu. Nếu muốn lưu
                trước để cấu hình sau, hãy tắt “Kích hoạt camera”.
              </p>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            {/* Location */}
            <div>
              <label className={LABEL_CLASS} htmlFor="camera-location">
                Vị trí lắp đặt <span className="text-status-error">*</span>
              </label>
              <div className="relative">
                <MapPin className="w-4 h-4 text-content-muted absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  id="camera-location"
                  name="location"
                  type="text"
                  autoComplete="off"
                  value={form.location}
                  onChange={(event) => update("location", event.target.value)}
                  disabled={saving}
                  placeholder="VD: Hầm B1 - Làn vào"
                  className={`${INPUT_CLASS} pl-9`}
                />
              </div>
            </div>

            {/* Resolution */}
            <div>
              <label className={LABEL_CLASS} htmlFor="camera-resolution">
                Độ phân giải
              </label>
              <div className="relative">
                <Monitor className="w-4 h-4 text-content-muted absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                <select
                  id="camera-resolution"
                  name="resolution"
                  value={form.resolution}
                  onChange={(event) => update("resolution", event.target.value)}
                  disabled={saving}
                  className={`${INPUT_CLASS} pl-9`}
                >
                  {resolutionOptions.map((resolution) => (
                    <option key={resolution} value={resolution}>
                      {resolution}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 items-end">
            {/* FPS */}
            <div>
              <label className={LABEL_CLASS} htmlFor="camera-fps">
                Giới hạn FPS xử lý
              </label>
              <div className="relative">
                <Gauge className="w-4 h-4 text-content-muted absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  id="camera-fps"
                  name="fps_limit"
                  type="number"
                  inputMode="numeric"
                  min={1}
                  max={60}
                  value={form.fps_limit}
                  onChange={(event) => update("fps_limit", Number(event.target.value))}
                  disabled={saving}
                  className={`${INPUT_CLASS} pl-9 font-mono`}
                />
              </div>
            </div>

            <label className="flex items-start gap-2.5 rounded-xl border border-border bg-surface-muted p-3 text-xs">
              <input
                type="checkbox"
                checked={Boolean(form.parking_enabled)}
                disabled={saving}
                onChange={(event) => update("parking_enabled", event.target.checked)}
                className="mt-0.5 h-4 w-4 accent-primary"
              />
              <span>
                <span className="block font-bold text-content-primary">Ghi nhận xe vào/ra bằng AI</span>
                <span className="mt-0.5 block text-[11px] text-content-muted">
                  {form.camera_type === "TWO_WAY"
                    ? "Tự xác định chiều xe theo quỹ đạo và hướng xe vào đã chọn."
                    : "Tự tạo lượt xe vào/ra từ biển số nhận diện được khi camera đang chạy."}
                </span>
              </span>
            </label>

            {/* Active switch */}
            <div className="flex items-center justify-between gap-3 p-3 rounded-xl bg-surface-muted border border-border">
              <div>
                <p className="text-xs font-bold text-content-primary">Kích hoạt camera</p>
                <p className="text-[10px] text-content-muted mt-0.5">
                  {form.is_active
                    ? verified
                      ? "Sẽ bật sau khi lưu • đã xác minh luồng"
                      : "Sẽ bật sau khi lưu • chưa xác minh luồng"
                    : "Sẽ tạm dừng sau khi lưu"}
                </p>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={Boolean(form.is_active)}
                aria-label="Kích hoạt camera"
                disabled={saving}
                onClick={() => update("is_active", form.is_active ? 0 : 1)}
                className={`relative w-11 h-6 rounded-full transition-colors shrink-0 disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40 focus-visible:ring-offset-2 ${
                  form.is_active ? "bg-primary" : "bg-slate-300"
                }`}
              >
                <span
                  className={`absolute top-0.5 left-0.5 w-5 h-5 rounded-full bg-white shadow-sm transition-transform ${
                    form.is_active ? "translate-x-5" : "translate-x-0"
                  }`}
                />
              </button>
            </div>
          </div>

          {/* Footer */}
          <div className="pt-2 border-t border-border/80 space-y-2.5">
            <p
              className={`flex items-center gap-1.5 text-[10px] font-semibold ${
                form.is_active === 1 && !verified ? "text-amber-700" : "text-content-muted"
              }`}
            >
              <span
                className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                  form.is_active === 1 && !verified ? "bg-amber-500" : "bg-emerald-500"
                }`}
              />
              {form.is_active === 1
                ? verified
                  ? "Luồng đã được xác minh, sẵn sàng lưu."
                  : "Chưa xác minh luồng: bấm “Kiểm tra kết nối” hoặc tắt kích hoạt."
                : "Camera đang tạm dừng: có thể lưu mà không cần kiểm tra kết nối."}
            </p>
            <div className="flex flex-col-reverse sm:flex-row items-center justify-end gap-2.5">
              <button
                type="button"
                onClick={onClose}
                disabled={saving}
                className="w-full sm:w-auto px-4 py-2.5 text-xs font-semibold rounded-xl bg-surface border border-border text-content-secondary hover:bg-surface-muted transition-colors disabled:opacity-50"
              >
                Hủy
              </button>
              <button
                type="submit"
                disabled={saving}
                className="w-full sm:w-auto flex items-center justify-center gap-1.5 px-5 py-2.5 bg-primary hover:bg-primary-hover text-white text-xs font-semibold rounded-xl shadow-xs transition-all hover:scale-[1.01] disabled:opacity-60 disabled:hover:scale-100"
              >
                {saving ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Save className="w-4 h-4" />
                )}
                <span>{saving ? "Đang kiểm tra và lưu…" : isEditing ? "Lưu thay đổi" : "Thêm Camera"}</span>
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
