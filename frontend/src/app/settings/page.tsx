"use client";

import React, { useCallback, useEffect, useId, useMemo, useState, Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { alprApi } from "@/lib/api";
import {
  AISettings,
  CleanupResult,
  StorageSettings,
  StorageUsage,
  SystemSettings,
} from "@/types";
import {
  AlertTriangle,
  Building2,
  Car,
  CheckCircle2,
  HardDrive,
  Loader2,
  RefreshCw,
  Save,
  SlidersHorizontal,
  Sparkles,
  Trash2,
} from "lucide-react";

type SettingsTab = "ai" | "storage";

const TABS: Array<{ id: SettingsTab; label: string; icon: React.ElementType }> = [
  { id: "ai", label: "AI & Barie", icon: Sparkles },
  { id: "storage", label: "Lưu trữ", icon: HardDrive },
];

const FALLBACK_SETTINGS: SystemSettings = {
  ai: {
    auto_open_enabled: true,
    auto_open_min_confidence: 90,
    barrier_open_seconds: 5,
    min_confidence: 80,
    plate_tolerance: 1,
    evidence_mode: "both",
  },
  storage: {
    auto_cleanup_enabled: false,
    video_retention_days: 30,
    crop_retention_days: 90,
  },
};

const INPUT_CLASS =
  "w-full rounded-lg border border-border bg-surface px-3 py-2 text-xs font-medium text-content-primary outline-none transition focus:border-primary focus:ring-2 focus:ring-primary/10";
const LABEL_CLASS =
  "text-[10px] font-bold uppercase tracking-[0.12em] text-content-muted";

function formatBytes(bytes: number): string {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  const index = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)));
  return `${(bytes / 1024 ** index).toFixed(index === 0 ? 0 : 1)} ${units[index]}`;
}

function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: React.ReactNode;
}) {
  const id = useId();
  return (
    <div className="space-y-1.5">
      <label id={id} className={LABEL_CLASS}>{label}</label>
      {React.isValidElement(children) && (typeof children.type === "string") && ["input", "select"].includes(children.type)
        ? React.cloneElement(children as React.ReactElement<Record<string, unknown>>, { "aria-labelledby": id })
        : children}
      {hint ? <p className="text-[10px] leading-relaxed text-content-muted">{hint}</p> : null}
    </div>
  );
}

function Toggle({
  checked,
  onChange,
  title,
  description,
}: {
  checked: boolean;
  onChange: (value: boolean) => void;
  title: string;
  description: string;
}) {
  return (
    <div className="flex items-start justify-between gap-4 rounded-xl border border-border bg-surface-muted/60 p-3">
      <div className="min-w-0">
        <p className="text-xs font-bold text-content-primary">{title}</p>
        <p className="mt-0.5 text-[10px] leading-relaxed text-content-muted">{description}</p>
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={title}
        onClick={() => onChange(!checked)}
        className={`relative mt-0.5 h-5 w-9 shrink-0 rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 ${
          checked ? "bg-primary" : "bg-slate-300"
        }`}
      >
        <span
          className={`absolute left-0.5 top-0.5 h-4 w-4 rounded-full bg-white shadow-sm transition-transform ${
            checked ? "translate-x-4" : "translate-x-0"
          }`}
        />
      </button>
    </div>
  );
}

function SectionHeader({
  icon: Icon,
  title,
  description,
}: {
  icon: React.ElementType;
  title: string;
  description: string;
}) {
  return (
    <div className="flex items-start gap-3 border-b border-border pb-4">
      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-primary-light text-primary">
        <Icon className="h-4 w-4" />
      </div>
      <div>
        <h2 className="font-heading text-sm font-bold text-content-primary">{title}</h2>
        <p className="mt-0.5 text-[11px] leading-relaxed text-content-muted">{description}</p>
      </div>
    </div>
  );
}

function SettingsContent() {
  const searchParams = useSearchParams();
  const tabParam = searchParams ? (searchParams.get("tab") as SettingsTab | null) : null;
  const activeTab: SettingsTab =
    tabParam && ["ai", "storage"].includes(tabParam) ? tabParam : "ai";
  const currentTabMeta = TABS.find((t) => t.id === activeTab) || TABS[0];
  const CurrentIcon = currentTabMeta.icon;
  const [settings, setSettings] = useState<SystemSettings>(FALLBACK_SETTINGS);
  const [initialSnapshot, setInitialSnapshot] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const [notice, setNotice] = useState<{ type: "success" | "error"; message: string } | null>(null);

  const [storage, setStorage] = useState<StorageUsage | null>(null);
  const [storageLoading, setStorageLoading] = useState(false);
  const [cleanupLoading, setCleanupLoading] = useState(false);
  const [cleanupResult, setCleanupResult] = useState<CleanupResult | null>(null);

  const applySettings = useCallback((next: SystemSettings) => {
    setSettings(next);
    setInitialSnapshot(JSON.stringify(next));
  }, []);

  const loadSettings = useCallback(async () => {
    setIsLoading(true);
    try {
      const data = await alprApi.getSettings();
      applySettings(data);
      setLoadFailed(false);
    } catch (error: any) {
      setNotice({
        type: "error",
        message: error?.message || "Không thể tải cấu hình từ Backend.",
      });
      setLoadFailed(true);
    } finally {
      setIsLoading(false);
    }
  }, [applySettings]);

  const loadStorage = useCallback(async () => {
    setStorageLoading(true);
    try {
      setStorage(await alprApi.getStorageUsage());
    } catch (error: any) {
      setNotice({
        type: "error",
        message: error?.message || "Không thể đọc dung lượng lưu trữ.",
      });
    } finally {
      setStorageLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadSettings();
    void loadStorage();
  }, [loadSettings, loadStorage]);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), 4500);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const currentSnapshot = useMemo(() => JSON.stringify(settings), [settings]);

  const isDirty = Boolean(initialSnapshot) && currentSnapshot !== initialSnapshot;

  const updateAI = (patch: Partial<AISettings>) => {
    setSettings((prev) => {
      const ai = { ...prev.ai, ...patch };
      ai.auto_open_min_confidence = Math.max(ai.auto_open_min_confidence, ai.min_confidence);
      return { ...prev, ai };
    });
  };

  const updateStorageSettings = (patch: Partial<StorageSettings>) => {
    setSettings((prev) => ({ ...prev, storage: { ...prev.storage, ...patch } }));
  };

  const persist = async (): Promise<SystemSettings | null> => {
    setIsSaving(true);
    try {
      const saved = await alprApi.updateSettings(settings);
      applySettings(saved);
      setNotice({ type: "success", message: "Đã lưu cấu hình hệ thống." });
      return saved;
    } catch (error: any) {
      setNotice({
        type: "error",
        message: error?.response?.data?.detail?.[0]?.msg || error?.message || "Lưu cấu hình thất bại.",
      });
      return null;
    } finally {
      setIsSaving(false);
    }
  };

  const handleCleanup = async () => {
    setCleanupLoading(true);
    setCleanupResult(null);
    try {
      const result = await alprApi.cleanupStorage(settings);
      setCleanupResult(result);
      setNotice({ type: "success", message: result.message });
      await loadStorage();
    } catch (error: any) {
      setNotice({
        type: "error",
        message: error?.message || "Dọn dẹp thất bại.",
      });
    } finally {
      setCleanupLoading(false);
    }
  };

  return (
    <div className="space-y-5 pb-10">
      {/* Header cố định ở trên, không di chuyển khi cuộn */}
      <header className="sticky top-0 z-30 -mx-4 lg:-mx-6 px-4 lg:px-6 bg-background/95 backdrop-blur-md pt-4 lg:pt-6 pb-3.5 border-b border-border/60">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2.5">
              <h1 className="flex items-center gap-2 font-heading text-2xl font-black tracking-tight text-content-primary">
                <SlidersHorizontal className="h-6 w-6 text-primary" />
                Cấu hình hệ thống
              </h1>
              <span className="inline-flex items-center gap-1.5 rounded-full border border-primary-border bg-primary-light px-3 py-1 text-xs font-bold text-primary">
                <CurrentIcon className="h-3.5 w-3.5" />
                {currentTabMeta.label}
              </span>
            </div>
            <p className="mt-1 text-xs text-content-muted">
              Ngưỡng AI, tự động mở barie và thời hạn lưu trữ media.
            </p>
          </div>

          <div className="flex w-full flex-wrap items-center justify-end gap-2 sm:w-auto">
            {isDirty ? (
              <span className="rounded-full border border-status-warning/30 bg-status-warning/10 px-2.5 py-1 text-[10px] font-bold text-status-warning">
                Có thay đổi chưa lưu
              </span>
            ) : null}
            <button
              type="button"
              onClick={() => void persist()}
              disabled={isSaving || isLoading || loadFailed || cleanupLoading}
              className="inline-flex h-10 shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-lg bg-primary px-4 text-xs font-bold text-white shadow-sm transition-colors hover:bg-primary-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {isSaving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
              Lưu cấu hình
            </button>
          </div>
        </div>
      </header>

      {notice ? (
        <div
          role="status"
          className={`flex items-start gap-2 rounded-xl border px-4 py-3 text-xs font-semibold ${
            notice.type === "success"
              ? "border-status-success/30 bg-status-success/10 text-status-success"
              : "border-status-error/30 bg-status-error/10 text-status-error"
          }`}
        >
          {notice.type === "success" ? (
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
          ) : (
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          )}
          {notice.message}
        </div>
      ) : null}

      {loadFailed && (
            <button type="button" disabled={isLoading} onClick={() => void loadSettings()} className="pointer-events-auto inline-flex h-10 items-center gap-2 rounded-lg border border-border px-4 text-xs font-semibold">
              Tải lại cấu hình
            </button>
      )}
      <fieldset disabled={isSaving || cleanupLoading || loadFailed} className="min-w-0 w-full space-y-5">
          {isLoading ? (
            <div className="flex items-center justify-center gap-2 rounded-bento border border-border bg-surface p-12 text-xs text-content-muted shadow-bento">
              <Loader2 className="h-4 w-4 animate-spin" />
              Đang tải cấu hình...
            </div>
          ) : null}

          {!isLoading && activeTab === "ai" ? (
            <section className="space-y-5 rounded-bento border border-border bg-surface p-5 shadow-bento">


              <Toggle
                checked={settings.ai.auto_open_enabled}
                onChange={(value) => updateAI({ auto_open_enabled: value })}
                title="Tự động mở barie"
                description="Phát yêu cầu mở barie cho lượt vào đạt ngưỡng AI. Lượt ra cần khớp biển số và được xác nhận hoàn tất."
              />

              <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
                <div className="space-y-3 rounded-xl border border-border bg-surface-muted/40 p-4">
                  <Field
                    label={`Ngưỡng mở barie tự động: ${settings.ai.auto_open_min_confidence}%`}
                    hint="Phải lớn hơn hoặc bằng ngưỡng nhận diện tối thiểu."
                  >
                    <input
                      type="range"
                      min={Math.max(70, settings.ai.min_confidence)}
                      max={100}
                      step={1}
                      className="w-full accent-primary"
                      value={settings.ai.auto_open_min_confidence}
                      onChange={(event) => updateAI({ auto_open_min_confidence: Number(event.target.value) })}
                    />
                  </Field>
                </div>

                <div className="space-y-3 rounded-xl border border-border bg-surface-muted/40 p-4">
                  <Field
                    label={`Ngưỡng nhận diện tối thiểu: ${settings.ai.min_confidence}%`}
                    hint="Lọc kết quả đọc biển số trước khi ghi lượt xe. Nhập tay cần bảo vệ xác nhận."
                  >
                    <input
                      type="range"
                      min={50}
                      max={100}
                      step={1}
                      className="w-full accent-primary"
                      value={settings.ai.min_confidence}
                      onChange={(event) => updateAI({ min_confidence: Number(event.target.value) })}
                    />
                  </Field>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                <Field label="Thời gian yêu cầu mở barie" hint="Thời lượng gửi kèm thông báo. Việc đóng cổng phụ thuộc bộ điều khiển barie.">
                  <select
                    className={INPUT_CLASS}
                    value={settings.ai.barrier_open_seconds}
                    onChange={(event) => updateAI({ barrier_open_seconds: Number(event.target.value) })}
                  >
                    {Array.from(new Set([3, 5, 10, 15, 20, settings.ai.barrier_open_seconds])).sort((a, b) => a - b).map((value) => (
                      <option key={value} value={value}>
                        {value} giây
                      </option>
                    ))}
                  </select>
                </Field>

                <Field label="Đối soát biển số vào/ra" hint="Camera ghép lượt theo biển số khớp chính xác. Biển đọc sai được xử lý trong hàng chờ ngoại lệ.">
                  <select
                    className={INPUT_CLASS}
                    value="exact"
                    disabled
                  >
                    <option value="exact">Khớp chính xác</option>
                  </select>
                </Field>

                <Field label="Ảnh khi chụp để ghi nhận" hint="Áp dụng cho ghi nhận bằng ảnh. Camera trực tiếp lưu crop biển số và video AI theo phiên.">
                  <select
                    className={INPUT_CLASS}
                    value={settings.ai.evidence_mode}
                    onChange={(event) =>
                      updateAI({ evidence_mode: event.target.value as AISettings["evidence_mode"] })
                    }
                  >
                    <option value="crop">Chỉ crop biển số</option>
                    <option value="full">Chỉ toàn cảnh xe</option>
                    <option value="both">Cả crop biển số + toàn cảnh</option>
                  </select>
                </Field>
              </div>

              <div className="rounded-xl border border-border bg-surface-muted/50 p-4 text-[11px] leading-relaxed text-content-muted">
                Kết quả AI đạt <strong className="text-content-primary">{settings.ai.min_confidence}%</strong> được dùng để ghi lượt xe.
                Yêu cầu mở barie cần đạt <strong className="text-content-primary">{settings.ai.auto_open_min_confidence}%</strong>.
                Lượt ra từ camera vẫn chờ bảo vệ đối chiếu và xác nhận thu phí.
                Cài đặt có hiệu lực sau khi lưu cho các lượt nhận diện tiếp theo.
                Ngưỡng phát hiện khung biển số tại Camera trực tiếp được chỉnh riêng.
              </div>
            </section>
          ) : null}

          {!isLoading && activeTab === "storage" ? (
            <section className="space-y-5 rounded-bento border border-border bg-surface p-5 shadow-bento">

              <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                {[
                  { key: "sample_videos", label: "Video trong thư mục mẫu", icon: HardDrive },
                  { key: "captures", label: "Ảnh crop biển số", icon: Car },
                  { key: "parking_captures", label: "Ảnh bãi xe", icon: Building2 },
                ].map((item) => {
                  const folder = storage?.folders?.[item.key as keyof StorageUsage["folders"]];
                  const Icon = item.icon;
                  return (
                    <div key={item.key} className="rounded-xl border border-border bg-surface-muted/40 p-4">
                      <div className="flex items-center gap-2 text-[10px] font-bold uppercase tracking-wide text-content-muted">
                        <Icon className="h-3.5 w-3.5" /> {item.label}
                      </div>
                      <p className="mt-2 font-mono text-lg font-black text-content-primary">
                        {storageLoading ? "..." : `${folder?.size_mb ?? 0} MB`}
                      </p>
                      <p className="text-[10px] text-content-muted">{folder?.file_count ?? 0} tệp</p>
                    </div>
                  );
                })}
              </div>

              {storage?.disk ? (
                <div className="space-y-2 rounded-xl border border-border bg-surface-muted/40 p-4">
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="font-bold text-content-primary">Dung lượng ổ đĩa</span>
                    <span className="font-mono text-content-muted">
                      {storage.disk.used_gb} GB / {storage.disk.total_gb} GB
                    </span>
                  </div>
                  <div className="h-2.5 overflow-hidden rounded-full bg-slate-200">
                    <div
                      className={`h-full rounded-full transition-all ${
                        storage.disk.used_percent >= 90
                          ? "bg-status-error"
                          : storage.disk.used_percent >= 75
                          ? "bg-status-warning"
                          : "bg-primary"
                      }`}
                      style={{ width: `${Math.min(100, storage.disk.used_percent)}%` }}
                    />
                  </div>
                  <div className="flex items-center justify-between text-[10px] text-content-muted">
                    <span>Đã dùng {storage.disk.used_percent}%</span>
                    <span>Còn trống {storage.disk.free_gb} GB</span>
                  </div>
                </div>
              ) : null}

              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                <Field label="Xóa video mẫu sau" hint="Áp dụng cho thư mục sample_videos. Video camera và video upload có kho lưu riêng.">
                  <div className="relative">
                    <input
                      type="number"
                      aria-label="Thời hạn lưu video mẫu theo ngày"
                      min={1}
                      max={365}
                      className={INPUT_CLASS}
                      value={settings.storage.video_retention_days}
                      onChange={(event) => updateStorageSettings({ video_retention_days: Number(event.target.value) })}
                    />
                    <span className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-[10px] font-semibold text-content-muted">
                      ngày
                    </span>
                  </div>
                </Field>
                <Field label="Xóa ảnh crop biển số sau" hint="Bao gồm ảnh captures và parking_captures.">
                  <div className="relative">
                    <input
                      type="number"
                      aria-label="Thời hạn lưu ảnh theo ngày"
                      min={1}
                      max={3650}
                      className={INPUT_CLASS}
                      value={settings.storage.crop_retention_days}
                      onChange={(event) => updateStorageSettings({ crop_retention_days: Number(event.target.value) })}
                    />
                    <span className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-[10px] font-semibold text-content-muted">
                      ngày
                    </span>
                  </div>
                </Field>
              </div>

              <Toggle
                checked={settings.storage.auto_cleanup_enabled}
                onChange={(value) => updateStorageSettings({ auto_cleanup_enabled: value })}
                title="Tự động dọn dẹp"
                description="Tự động áp dụng thời hạn lưu trữ khi backend chạy tiến trình dọn dẹp định kỳ."
              />

              <div className="grid grid-cols-1 gap-3 rounded-xl border border-border bg-surface-muted/40 p-4 sm:grid-cols-2">
                <button
                  type="button"
                  onClick={() => void handleCleanup()}
                  disabled={cleanupLoading || isSaving || loadFailed}
                  className="inline-flex h-10 items-center justify-center gap-2 whitespace-nowrap rounded-lg bg-status-error px-4 text-xs font-bold text-white transition-colors hover:bg-red-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-status-error focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {cleanupLoading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Trash2 className="h-4 w-4" />}
                  Dọn dẹp thủ công
                </button>
                <button
                  type="button"
                  onClick={() => void loadStorage()}
                  disabled={storageLoading}
                  className="inline-flex h-10 items-center justify-center gap-2 whitespace-nowrap rounded-lg border border-border bg-surface px-4 text-xs font-semibold text-content-secondary transition-colors hover:text-content-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 disabled:opacity-60"
                >
                  <RefreshCw className={`h-4 w-4 ${storageLoading ? "animate-spin" : ""}`} />
                  Làm mới dung lượng
                </button>
                {cleanupResult ? (
                  <span className="text-[11px] font-semibold text-status-success sm:col-span-2">
                    Đã xóa {cleanupResult.deleted_files} tệp, giải phóng {formatBytes(cleanupResult.freed_bytes)}.
                  </span>
                ) : null}
              </div>
            </section>
          ) : null}

      </fieldset>
    </div>
  );
}

export default function SettingsPage() {
  return (
    <Suspense
      fallback={
        <div className="flex items-center justify-center p-12 text-xs text-content-muted">
          <Loader2 className="h-5 w-5 animate-spin text-primary mr-2" />
          Đang tải cấu hình hệ thống...
        </div>
      }
    >
      <SettingsContent />
    </Suspense>
  );
}
