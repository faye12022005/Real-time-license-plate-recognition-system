"use client";

import React, { useState } from "react";
import {
  AlertCircle,
  Camera,
  Check,
  CheckCircle2,
  Database,
  Gauge,
  Globe,
  Play,
  Plus,
  Radio,
  Settings,
  Sliders,
  Smartphone,
  Square,
  Trash2,
  Video,
  Wifi,
  X,
  Zap,
} from "lucide-react";
import type { CameraDevice } from "@/lib/cameraApi";
import type { CameraSettings } from "@/lib/cameraSettings";

interface CameraSettingsModalProps {
  open: boolean;
  onClose: () => void;
  devices: CameraDevice[];
  selectedCameras: string[];
  toggleCamera: (sourceOrIndex: string) => void;
  source: string;
  setSource: (val: string) => void;
  onOpenAddHttpModal: () => void;
  onDeleteConfiguredCamera?: (id: string) => void;
  settings: CameraSettings;
  onConfigChange: (updated: Partial<CameraSettings>) => void;
  isRunning: boolean;
  busy: boolean;
  onStart: (e?: React.FormEvent) => Promise<void>;
  onStop: () => Promise<void>;
}

export function CameraSettingsModal({
  open,
  onClose,
  devices,
  selectedCameras,
  toggleCamera,
  source,
  setSource,
  onOpenAddHttpModal,
  onDeleteConfiguredCamera,
  settings,
  onConfigChange,
  isRunning,
  busy,
  onStart,
  onStop,
}: CameraSettingsModalProps) {
  const [activeTab, setActiveTab] = useState<"cameras" | "ai" | "stream" | "storage">("cameras");

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/70 backdrop-blur-sm animate-in fade-in duration-150">
      <div className="w-full max-w-2xl bg-surface border border-border rounded-2xl shadow-2xl overflow-hidden animate-in zoom-in-95 duration-150 flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-border bg-surface-muted/40 shrink-0">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-primary-light text-primary border border-primary-border">
              <Settings className="w-5 h-5" />
            </div>
            <div>
              <h3 className="font-heading font-bold text-sm text-content-primary">
                Cấu hình Luồng Camera & Nhận diện AI
              </h3>
              <p className="text-[11px] text-content-muted">
                Tích chọn để bật camera
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-content-muted hover:text-content-primary hover:bg-surface-muted transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Navigation Tabs */}
        <div className="flex items-center gap-1 px-5 pt-2 border-b border-border bg-surface-muted/20 shrink-0">
          <button
            type="button"
            onClick={() => setActiveTab("cameras")}
            className={`flex items-center gap-1.5 px-3 py-2 text-xs font-semibold border-b-2 transition-all ${
              activeTab === "cameras"
                ? "border-primary text-primary font-bold"
                : "border-transparent text-content-muted hover:text-content-primary"
            }`}
          >
            <Camera className="w-3.5 h-3.5" />
            <span>Danh sách Camera ({devices.length})</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab("ai")}
            className={`flex items-center gap-1.5 px-3 py-2 text-xs font-semibold border-b-2 transition-all ${
              activeTab === "ai"
                ? "border-primary text-primary font-bold"
                : "border-transparent text-content-muted hover:text-content-primary"
            }`}
          >
            <Zap className="w-3.5 h-3.5" />
            <span>Thông số AI</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab("stream")}
            className={`flex items-center gap-1.5 px-3 py-2 text-xs font-semibold border-b-2 transition-all ${
              activeTab === "stream"
                ? "border-primary text-primary font-bold"
                : "border-transparent text-content-muted hover:text-content-primary"
            }`}
          >
            <Gauge className="w-3.5 h-3.5" />
            <span>Truyền luồng & FPS</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab("storage")}
            className={`flex items-center gap-1.5 px-3 py-2 text-xs font-semibold border-b-2 transition-all ${
              activeTab === "storage"
                ? "border-primary text-primary font-bold"
                : "border-transparent text-content-muted hover:text-content-primary"
            }`}
          >
            <Database className="w-3.5 h-3.5" />
            <span>Lưu trữ & Dữ liệu</span>
          </button>
        </div>

        {/* Form Body - scrollable */}
        <div className="p-5 space-y-4 overflow-y-auto flex-1 min-h-0">
          {/* TAB 1: DANH SÁCH CAMERA ĐỘC LẬP */}
          {activeTab === "cameras" && (
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <div>
                  <h4 className="text-xs font-bold text-content-primary">
                    Các Camera Độc Lập Trong Hệ Thống
                  </h4>
                  <p className="text-[11px] text-content-muted">
                    Tích chọn để bật hoặc tắt bất kỳ camera nào. Mỗi camera hoạt động độc lập.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={onOpenAddHttpModal}
                  className="flex items-center gap-1 px-3 py-1.5 rounded-xl bg-primary-light border border-primary-border text-primary hover:bg-primary hover:text-white text-xs font-bold transition-all shadow-2xs hover:scale-[1.02]"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Thêm Camera HTTP / IP</span>
                </button>
              </div>

              {devices.length === 0 ? (
                <div className="p-6 rounded-xl border border-dashed border-border bg-surface-muted/50 text-center">
                  <Camera className="w-8 h-8 text-slate-400 mx-auto mb-2 opacity-60" />
                  <p className="text-xs font-semibold text-content-primary">
                    Chưa phát hiện thiết bị camera nào
                  </p>
                  <p className="text-[11px] text-content-muted mt-1 mb-3">
                    Bạn có thể thêm Camera bằng link HTTP từ điện thoại hoặc mạng nội bộ.
                  </p>
                  <button
                    type="button"
                    onClick={onOpenAddHttpModal}
                    className="inline-flex items-center gap-1.5 px-3.5 py-1.5 bg-primary text-white text-xs font-bold rounded-xl shadow-sm hover:bg-primary-hover transition"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Thêm Camera bằng link HTTP</span>
                  </button>
                </div>
              ) : (
                <div className="space-y-2">
                  {devices.map((device, idx) => {
                    const devSource = String(device.source || device.index);
                    const isChecked = selectedCameras.includes(devSource);
                    const isHttp =
                      device.type === "http" || devSource.toLowerCase().startsWith("http");

                    return (
                      <div
                        key={devSource}
                        onClick={() => {
                          toggleCamera(devSource);
                          setSource(devSource);
                        }}
                        className={`flex items-center justify-between gap-3 p-3 rounded-xl border transition-all cursor-pointer ${
                          isChecked
                            ? "border-primary bg-primary-light/40 shadow-2xs ring-1 ring-primary/30"
                            : "border-border bg-surface hover:bg-surface-muted"
                        }`}
                      >
                        <div className="flex items-center gap-3 min-w-0 flex-1">
                          <input
                            type="checkbox"
                            checked={isChecked}
                            onChange={(e) => {
                              e.stopPropagation();
                              toggleCamera(devSource);
                              if (!isChecked) setSource(devSource);
                            }}
                            className="w-4 h-4 rounded accent-primary cursor-pointer shrink-0"
                          />

                          <div className="p-2 rounded-xl bg-surface border border-border text-primary shrink-0">
                            {isHttp ? (
                              <Globe className="w-4 h-4" />
                            ) : (
                              <Camera className="w-4 h-4" />
                            )}
                          </div>

                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-2">
                              <span className="font-bold text-content-primary text-xs truncate">
                                {device.name || `Camera #${idx + 1}`}
                              </span>
                              {isChecked && (
                                <span className="px-1.5 py-0.2 rounded text-[9px] font-bold bg-emerald-100 text-emerald-800 flex items-center gap-1">
                                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                                  Đang bật
                                </span>
                              )}
                            </div>
                            <p className="text-[10px] text-content-muted font-mono truncate mt-0.5">
                              Nguồn: {devSource}
                            </p>
                          </div>
                        </div>

                        <div className="flex items-center gap-2 shrink-0">
                          {device.width > 0 && device.height > 0 && (
                            <span className="text-[10px] font-mono text-content-muted bg-surface px-2 py-0.5 rounded border border-border">
                              {device.width}×{device.height}
                            </span>
                          )}

                          {device.is_configured && onDeleteConfiguredCamera && (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                if (
                                  confirm(`Xác nhận xóa camera ${device.name || devSource}?`)
                                ) {
                                  onDeleteConfiguredCamera(String(device.id || devSource));
                                }
                              }}
                              className="p-1 text-content-muted hover:text-red-600 rounded hover:bg-red-50 transition"
                              title="Xóa camera khỏi hệ thống"
                            >
                              <Trash2 className="w-4 h-4" />
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {/* TAB 2: THÔNG SỐ AI */}
          {activeTab === "ai" && (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-4">
                {/* OCR Mode */}
                <div>
                  <label className="block text-[11px] font-bold uppercase tracking-wider text-content-secondary mb-1.5">
                    Chế độ OCR Nhận Diện
                  </label>
                  <select
                    value={settings.ocr_mode}
                    onChange={(e) => onConfigChange({ ocr_mode: e.target.value as CameraSettings["ocr_mode"] })}
                    className="w-full px-3 py-2 text-xs bg-surface-muted border border-border rounded-xl text-content-primary focus:outline-none focus:border-primary focus:bg-surface transition-colors"
                  >
                    <option value="char">Character (Nhanh - 30+ FPS)</option>
                    <option value="hybrid">Hybrid (Cân bằng - Khuyến nghị)</option>
                    <option value="easyocr">EasyOCR (Chuyên sâu)</option>
                  </select>
                  <span className="text-[10px] text-content-muted mt-1 block">
                    Mode Character tối ưu tốc độ CPU tốt nhất khi chạy đa camera
                  </span>
                </div>

                {/* Stride */}
                <div>
                  <label className="block text-[11px] font-bold uppercase tracking-wider text-content-secondary mb-1.5">
                    Bước nhảy xử lý (Stride)
                  </label>
                  <select
                    value={settings.stride}
                    onChange={(e) => onConfigChange({ stride: Number(e.target.value) })}
                    className="w-full px-3 py-2 text-xs bg-surface-muted border border-border rounded-xl text-content-primary focus:outline-none focus:border-primary focus:bg-surface transition-colors font-mono"
                  >
                    <option value="1">1 (Mọi khung hình - Nặng CPU)</option>
                    <option value="2">2 (Quét cách 1 frame - Chuẩn)</option>
                    <option value="3">3 (Quét cách 2 frame - Tối ưu 2 camera)</option>
                    <option value="4">4 (Quét cách 3 frame - Rất nhẹ)</option>
                    <option value="5">5 (Quét cách 4 frame - Tiết kiệm tối đa)</option>
                  </select>
                  <span className="text-[10px] text-content-muted mt-1 block">
                    Khuyến nghị đặt Stride 2 hoặc 3 khi mở từ 2 camera trở lên
                  </span>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-4">
                {/* Min Votes */}
                <div>
                  <label className="block text-[11px] font-bold uppercase tracking-wider text-content-secondary mb-1.5">
                    Ngưỡng phiếu tối thiểu (Min Votes)
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={20}
                    value={settings.min_votes}
                    onChange={(e) => {
                      const minVotes = Math.trunc(e.target.valueAsNumber || 1);
                      onConfigChange({ min_votes: Math.min(20, Math.max(1, minVotes)) });
                    }}
                    className="w-full px-3 py-2 text-xs font-mono bg-surface-muted border border-border rounded-xl text-content-primary focus:outline-none focus:border-primary focus:bg-surface transition-colors"
                  />
                  <span className="text-[10px] text-content-muted mt-1 block">
                    Số lần nhận diện trùng khớp để xác nhận biển số chính thức
                  </span>
                </div>

                {/* Confidence Threshold */}
                <div>
                  <label className="block text-[11px] font-bold uppercase tracking-wider text-content-secondary mb-1.5">
                    Ngưỡng tin cậy (Confidence)
                  </label>
                  <select
                    value={settings.confidence_threshold}
                    onChange={(e) => onConfigChange({ confidence_threshold: Number(e.target.value) })}
                    className="w-full px-3 py-2 text-xs bg-surface-muted border border-border rounded-xl text-content-primary focus:outline-none focus:border-primary focus:bg-surface transition-colors font-mono"
                  >
                    <option value="0.3">0.3 (Nhạy cao - nhận diện xa)</option>
                    <option value="0.4">0.4</option>
                    <option value="0.5">0.5 (Mặc định chuẩn)</option>
                    <option value="0.6">0.6</option>
                    <option value="0.7">0.7 (Chính xác cao - lọc nhiễu)</option>
                  </select>
                  <span className="text-[10px] text-content-muted mt-1 block">
                    Lọc bỏ các phát hiện biển số có độ tin cậy thấp hơn ngưỡng
                  </span>
                </div>
              </div>
            </div>
          )}

          {/* TAB 3: TRUYỀN LUỒNG & FPS */}
          {activeTab === "stream" && (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-4">
                {/* Stream Max FPS */}
                <div>
                  <label className="block text-[11px] font-bold uppercase tracking-wider text-content-secondary mb-1.5">
                    Tốc độ truyền hình ảnh (Stream FPS)
                  </label>
                  <select
                    value={settings.stream_max_fps}
                    onChange={(e) => onConfigChange({ stream_max_fps: Number(e.target.value) })}
                    className="w-full px-3 py-2 text-xs bg-surface-muted border border-border rounded-xl text-content-primary focus:outline-none focus:border-primary focus:bg-surface transition-colors font-mono"
                  >
                    <option value="8">8 FPS (Rất nhẹ, tiết kiệm CPU)</option>
                    <option value="12">12 FPS (Mặc định - Cân bằng tốt)</option>
                    <option value="15">15 FPS (Mượt mà)</option>
                    <option value="20">20 FPS (Tốc độ cao)</option>
                    <option value="25">25 FPS (Real-time đầy đủ)</option>
                  </select>
                  <span className="text-[10px] text-content-muted mt-1 block">
                    Giảm FPS truyền luồng giúp CPU mát hơn khi bật nhiều camera
                  </span>
                </div>

                {/* JPEG Quality */}
                <div>
                  <label className="block text-[11px] font-bold uppercase tracking-wider text-content-secondary mb-1.5">
                    Chất lượng nén hình ảnh (JPEG Quality)
                  </label>
                  <select
                    value={settings.jpeg_quality}
                    onChange={(e) => onConfigChange({ jpeg_quality: Number(e.target.value) })}
                    className="w-full px-3 py-2 text-xs bg-surface-muted border border-border rounded-xl text-content-primary focus:outline-none focus:border-primary focus:bg-surface transition-colors font-mono"
                  >
                    <option value="60">60% (Nén cao - tiết kiệm băng thông)</option>
                    <option value="75">75% (Tiêu chuẩn)</option>
                    <option value="80">80% (Mặc định - Rõ nét)</option>
                    <option value="90">90% (Độ nét cao)</option>
                  </select>
                  <span className="text-[10px] text-content-muted mt-1 block">
                    Chất lượng hiển thị của từng khung hình gửi về trình duyệt
                  </span>
                </div>
              </div>
            </div>
          )}

          {/* TAB 4: LƯU TRỮ & DỮ LIỆU */}
          {activeTab === "storage" && (
            <div className="space-y-4">
              <div className="space-y-2.5 rounded-xl border border-border bg-surface-muted/40 p-3.5">
                <span className="block text-[11px] font-bold uppercase tracking-wider text-content-secondary mb-1">
                  Cơ sở dữ liệu & Xuất Video
                </span>
                <label className="flex items-center justify-between gap-3 text-xs text-content-secondary cursor-pointer">
                  <span className="flex items-center gap-2">
                    <Database className="w-4 h-4 text-primary" />
                    Lưu kết quả biển số vào cơ sở dữ liệu MySQL
                  </span>
                  <input
                    type="checkbox"
                    checked={settings.save_db}
                    onChange={(e) => onConfigChange({ save_db: e.target.checked })}
                    className="w-4 h-4 rounded accent-primary cursor-pointer"
                  />
                </label>
                <label className="flex items-center justify-between gap-3 text-xs text-content-secondary cursor-pointer pt-1.5">
                  <span className="flex items-center gap-2">
                    <Video className="w-4 h-4 text-primary" />
                    Ghi lại Video MP4 có gắn nhãn nhận diện
                  </span>
                  <input
                    type="checkbox"
                    checked={settings.save_video}
                    onChange={(e) => onConfigChange({ save_video: e.target.checked })}
                    className="w-4 h-4 rounded accent-primary cursor-pointer"
                  />
                </label>
              </div>

              {/* Giới hạn thời gian */}
              <div>
                <label className="block text-[11px] font-bold uppercase tracking-wider text-content-secondary mb-1.5">
                  Tự động dừng phiên sau thời gian (Giây)
                </label>
                <input
                  type="number"
                  min={1}
                  value={settings.duration_seconds ?? ""}
                  onChange={(e) => {
                    const seconds = e.target.valueAsNumber;
                    onConfigChange({ duration_seconds: seconds > 0 ? seconds : null });
                  }}
                  placeholder="Để trống = Chạy liên tục vô hạn"
                  className="w-full px-3 py-2 text-xs font-mono bg-surface-muted border border-border rounded-xl text-content-primary focus:outline-none focus:border-primary focus:bg-surface transition-colors"
                />
                <span className="text-[10px] text-content-muted mt-1 block">
                  Ví dụ: nhập 60 để tự động ngắt kết nối sau 1 phút
                </span>
              </div>
            </div>
          )}

          {/* Ghi chú lưu cài đặt */}
          <div className="p-2.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-[11px] flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
            <span>
              Cài đặt được lưu tự động trên trình duyệt này và dùng cho lần bật camera tiếp theo.
            </span>
          </div>

          {/* Footer Actions */}
          <div className="flex items-center justify-between pt-3 border-t border-border shrink-0">
            <span className="text-[11px] text-content-muted font-medium">
              {selectedCameras.length > 0
                ? `Đang bật ${selectedCameras.length} Camera song song`
                : "Chưa bật camera nào"}
            </span>

            <div className="flex items-center gap-2">
              {isRunning && (
                <button
                  type="button"
                  onClick={async () => {
                    await onStop();
                  }}
                  disabled={busy}
                  className="flex items-center gap-1.5 px-3 py-1.5 bg-red-100 hover:bg-red-200 text-red-700 text-xs font-bold rounded-xl transition"
                >
                  <Square className="w-3.5 h-3.5 fill-current" />
                  <span>Dừng tất cả Camera</span>
                </button>
              )}

              <button
                type="button"
                onClick={onClose}
                className="px-4 py-2 text-xs font-bold bg-primary hover:bg-primary-hover text-white rounded-xl shadow-xs transition-all hover:scale-[1.02]"
              >
                Đóng
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
