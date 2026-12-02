"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Camera,
  CameraOff,
  CheckCircle2,
  ChevronDown,
  Database,
  Gauge,
  Globe,
  MapPin,
  Play,
  Plus,
  Radio,
  RefreshCw,
  ScanLine,
  Settings,
  Smartphone,
  Square,
  Trash2,
  Video,
  Wifi,
  WifiOff,
  X,
  Zap,
} from "lucide-react";

import { PlateBadge } from "@/components/shared/Badge";
import { SafePlateImage } from "@/components/shared/SafePlateImage";
import { CameraSettingsModal } from "@/components/camera/CameraSettingsModal";
import { CameraStreamView } from "@/components/camera/CameraStreamView";
import { AddHttpCameraModal } from "@/components/camera/AddHttpCameraModal";
import { CameraRecordingsButton } from "@/components/trace/CameraRecordingsButton";
import {
  cameraReplayUrl,
  cameraStreamUrl,
  deleteConfiguredCamera,
  discoverCameras,
  getCameraStatus,
  mediaUrl,
  startCamera,
  stopCamera,
  syncActiveCameras,
  startManagedCamera,
  stopManagedCamera,
  attachCamera,
  updateLiveCameraConfig,
  type CameraDevice,
  type CameraPlateRecord,
  type CameraSession,
} from "@/lib/cameraApi";
import {
  DEFAULT_CAMERA_SETTINGS,
  loadCameraSettings,
  saveCameraSettings,
  type CameraSettings,
} from "@/lib/cameraSettings";

const MAX_SELECTED_CAMERAS = 4;

const STATUS_LABELS: Record<string, string> = {
  starting: "Đang khởi động",
  running: "Đang nhận diện",
  stopping: "Đang dừng",
  stopped: "Đã dừng",
  completed: "Hoàn tất",
  failed: "Lỗi",
};

// Backend /status trả về cả session đã kết thúc trong "sessions". Các trạng
// thái này không được tính là đang chạy, nếu không nút Dừng sẽ tự bật lại.
const TERMINAL_STATUSES = new Set<CameraSession["status"]>([
  "stopping",
  "stopped",
  "completed",
  "failed",
]);

function formatDuration(totalSeconds: number): string {
  const seconds = Math.max(0, Math.floor(totalSeconds));
  const minutes = Math.floor(seconds / 60);
  const remaining = seconds % 60;
  return `${minutes.toString().padStart(2, "0")}:${remaining
    .toString()
    .padStart(2, "0")}`;
}

export default function CameraPage() {
  // Cấu hình tham số AI & Nguồn
  const [source, setSource] = useState("0");
  const [cameraSettings, setCameraSettings] = useState(DEFAULT_CAMERA_SETTINGS);
  const [lanIp, setLanIp] = useState<string>("192.168.1.137");

  // Trạng thái phiên chạy (Hỗ trợ đa camera độc lập)
  const [session, setSession] = useState<CameraSession | null>(null);
  const [sessions, setSessions] = useState<CameraSession[]>([]);
  const [recordsList, setRecordsList] = useState<CameraPlateRecord[]>([]);
  const [active, setActive] = useState(false);
  const [backendOnline, setBackendOnline] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [streamKey, setStreamKey] = useState(0);

  // Danh sách camera khả dụng & camera được tick chọn
  const [devices, setDevices] = useState<CameraDevice[]>([]);
  const [osCameraNames, setOsCameraNames] = useState<string[]>([]);
  const [scanning, setScanning] = useState(false);
  const [scanError, setScanError] = useState<string | null>(null);
  const [selectedCameras, setSelectedCameras] = useState<string[]>([]);
  const [focusedCameraId, setFocusedCameraId] = useState<string | null>(null);

  // Quản lý Modals & Popups
  const [isSettingsOpen, setIsSettingsOpen] = useState(false);
  const [isAddHttpModalOpen, setIsAddHttpModalOpen] = useState(false);
  const [isCameraDropdownOpen, setIsCameraDropdownOpen] = useState(false);
  const cameraDropdownRef = useRef<HTMLDivElement>(null);

  // Đóng dropdown khi click ra ngoài
  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (
        cameraDropdownRef.current &&
        !cameraDropdownRef.current.contains(event.target as Node)
      ) {
        setIsCameraDropdownOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  // Quét danh sách camera (local webcams + configured HTTP cameras)
  const scanCameras = useCallback(
    async (refresh = false) => {
      setScanning(true);
      setScanError(null);
      try {
        const payload = await discoverCameras(refresh, 6);
        if (payload.lan_ip) {
          setLanIp(payload.lan_ip);
        }
        const localList: CameraDevice[] = (payload.devices || []).map((d) => ({
          ...d,
          source: String(d.index),
          name: d.name || `Camera #${d.index}`,
          type: "local",
        }));

        const configuredList: CameraDevice[] = (payload.configured_cameras || []).map((c) => ({
          ...c,
          is_configured: true,
          is_active: c.is_active ?? (c.available === false ? 0 : 1),
          available: c.is_active !== 0,
          name: c.name || `Camera IP (${c.source})`,
          type: (c.source || "").toLowerCase().startsWith("http") ? "http" : "rtsp",
        }));

        const configuredSources = new Set(configuredList.map((device) => device.source));
        const combined = [
          ...configuredList.map((device) => ({
            ...localList.find((local) => local.source === device.source),
            ...device,
          })),
          ...localList.filter((device) => !configuredSources.has(device.source)),
        ];
        setDevices(combined);
        setOsCameraNames(payload.os_names || []);
      } catch (err) {
        setScanError(
          err instanceof Error
            ? err.message
            : "Không thể dò tìm thiết bị camera trên máy chủ."
        );
      } finally {
        setScanning(false);
      }
    },
    []
  );

  // Kiểm tra trạng thái phiên camera từ Backend
  const refreshStatus = useCallback(async () => {
    try {
      const status = await getCameraStatus();
      setBackendOnline(true);
      // Chỉ giữ các session đang thực sự chạy. Backend liệt kê cả session đã
      // dừng/lỗi trong "sessions", khiến UI tưởng camera vẫn đang chạy.
      const liveSessions = (status.sessions ?? []).filter(
        (item) => !TERMINAL_STATUSES.has(item.status)
      );
      const fallbackSession =
        status.session && !TERMINAL_STATUSES.has(status.session.status)
          ? status.session
          : null;
      const primaryLive =
        liveSessions.find((item) => item.id === status.session?.id) ??
        fallbackSession ??
        liveSessions[0] ??
        null;
      const runningSessions =
        liveSessions.length > 0
          ? liveSessions
          : primaryLive
          ? [primaryLive]
          : [];

      setActive(runningSessions.length > 0);
      setSession(primaryLive);
      setSessions(runningSessions);
      if (runningSessions.length > 0) {
        setSelectedCameras(
          runningSessions.map((item) => item.source_raw || String(item.source))
        );
      } else {
        setSelectedCameras([]);
      }
    } catch {
      setBackendOnline(false);
    }
  }, []);

  // Tải danh sách biển số đã nhận diện từ tất cả camera
  const refreshRecords = useCallback(async () => {
    try {
      const response = await fetch(`${cameraStreamUrl()}`.replace("/stream", "/records"), {
        cache: "no-store",
      });
      if (response.ok) {
        const data = await response.json();
        if (Array.isArray(data.records)) {
          setRecordsList(data.records);
        }
      }
    } catch {
      // Ignored
    }
  }, []);

  // Khởi tạo
  useEffect(() => {
    setCameraSettings(loadCameraSettings());
    setFocusedCameraId(new URLSearchParams(window.location.search).get("camera"));
    void scanCameras(false);
    void refreshStatus();
    void refreshRecords();
  }, [scanCameras, refreshStatus, refreshRecords]);

  // Đồng bộ khi người dùng quay lại tab: camera vừa thêm/sửa ở trang
  // "Camera giám sát" sẽ xuất hiện mà không cần tải lại trang.
  useEffect(() => {
    const syncWhenVisible = () => {
      if (document.visibilityState !== "visible") return;
      void scanCameras(false);
      void refreshStatus();
    };
    window.addEventListener("focus", syncWhenVisible);
    document.addEventListener("visibilitychange", syncWhenVisible);
    return () => {
      window.removeEventListener("focus", syncWhenVisible);
      document.removeEventListener("visibilitychange", syncWhenVisible);
    };
  }, [scanCameras, refreshStatus]);

  // Poll both active and idle views to reflect controls on the surveillance page.
  const isRunning =
    active ||
    sessions.length > 0 ||
    (session ? !TERMINAL_STATUSES.has(session.status) : false);

  useEffect(() => {
    const interval = setInterval(() => {
      if (document.visibilityState !== "visible" || busy) return;
      void refreshStatus();
      void refreshRecords();
    }, 1500);
    return () => clearInterval(interval);
  }, [busy, refreshStatus, refreshRecords]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible" && !busy) void scanCameras(false);
    }, 5000);
    return () => window.clearInterval(timer);
  }, [busy, scanCameras]);

  // HÀM QUAN TRỌNG: TÍCH VÀO CAMERA NÀO BẬT LIỀN CAMERA ĐÓ TỨC THÌ
  const toggleCamera = async (sourceOrIndex: string) => {
    const key = String(sourceOrIndex).trim();
    const targetDevice = devices.find(
      (device) =>
        String(device.source || device.index) === key || String(device.index) === key
    );
    const isChecked = selectedCameras.includes(key);

    if (!isChecked && targetDevice?.is_active === 0) {
      setError(
        `Camera "${targetDevice.name || key}" đang tạm dừng trong Camera giám sát. ` +
          "Hãy bật lại camera ở trang Quản lý camera giám sát trước khi chạy AI."
      );
      return;
    }

    const previousSelected = selectedCameras;
    const previousSource = source;
    let nextSelected: string[];
    if (isChecked) {
      nextSelected = selectedCameras.filter((k) => k !== key);
    } else {
      if (selectedCameras.length >= MAX_SELECTED_CAMERAS) {
        setError(`Chỉ có thể chọn tối đa ${MAX_SELECTED_CAMERAS} camera cùng lúc.`);
        return;
      }
      nextSelected = [...selectedCameras, key];
    }
    setSelectedCameras(nextSelected);
    if (nextSelected.length > 0) {
      setSource(nextSelected[nextSelected.length - 1]);
    }

    setBusy(true);
    setError(null);
    try {
      if (isChecked) {
        if (targetDevice?.id && targetDevice.is_configured) {
          await stopManagedCamera(targetDevice.id);
        } else {
          const targetSession = sessions.find((item) => (item.source_raw || String(item.source)) === key);
          if (targetSession) await stopCamera(targetSession.id);
        }
      } else if (targetDevice?.id && targetDevice.is_configured) {
        await startManagedCamera(targetDevice.id, cameraSettings);
      } else {
        await attachCamera({ ...cameraSettings, source: key, reconnect_attempts: 10 });
      }
      await refreshStatus();
      void scanCameras(false);
    } catch (err) {
      // Không giữ lại trạng thái "đã bật" nếu backend từ chối hoặc mất kết nối.
      setSelectedCameras(previousSelected);
      setSource(previousSource);
      setError(err instanceof Error ? err.message : "Lỗi khi cập nhật camera.");
      void refreshStatus();
    } finally {
      setBusy(false);
    }
  };

  const handleConfigChange = async (updated: Partial<CameraSettings>) => {
    const nextSettings = { ...cameraSettings, ...updated };
    setCameraSettings(nextSettings);
    saveCameraSettings(nextSettings);
    try {
      await updateLiveCameraConfig(updated);
      setStreamKey((v) => v + 1);
    } catch {
      // Ignored
    }
  };

  // Callback khi thêm camera HTTP thành công
  const handleCameraAdded = (newDevice: CameraDevice) => {
    setDevices((prev) => {
      const exists = prev.some(
        (d) => String(d.source) === String(newDevice.source) || d.id === newDevice.id
      );
      if (exists) return prev;
      return [...prev, newDevice];
    });
    const newSource = String(newDevice.source || newDevice.index);
    // Bật ngay camera vừa thêm!
    void toggleCamera(newSource);
    void scanCameras(false);
  };

  // Xóa camera đã cấu hình
  const handleDeleteConfiguredCamera = async (id: string) => {
    const target = devices.find(
      (device) => device.id === id || String(device.index) === id
    );
    const targetKey = String(target?.source || target?.index || id);
    try {
      await deleteConfiguredCamera(id);
      setDevices((prev) =>
        prev.filter((device) => device.id !== id && String(device.index) !== id)
      );
      if (selectedCameras.includes(targetKey)) {
        void toggleCamera(targetKey);
      }
      void scanCameras(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Lỗi khi xóa camera.");
    }
  };

  // Bắt đầu thủ công (nếu cần)
  const handleStart = async (event?: React.FormEvent) => {
    if (event) event.preventDefault();
    const targetSources = selectedCameras.length > 0 ? selectedCameras : [source.trim()];
    const cleanSources = targetSources.filter(Boolean);

    if (cleanSources.length === 0) {
      setError("Vui lòng tích chọn ít nhất 1 Camera để bắt đầu nhận diện.");
      return;
    }

    setBusy(true);
    setError(null);

    try {
      const res = await syncActiveCameras({
        ...cameraSettings,
        sources: cleanSources,
        reconnect_attempts: 10,
      });

      setSession(res.session);
      setSessions(
        res.sessions && res.sessions.length > 0
          ? res.sessions
          : res.session
          ? [res.session]
          : []
      );
      setActive(true);
      setStreamKey((value) => value + 1);

      setDevices((previous) =>
        previous.map((device) => {
          const devKey = String(device.source || device.index);
          return {
            ...device,
            in_use: cleanSources.includes(devKey),
          };
        })
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể bật camera.");
    } finally {
      setBusy(false);
    }
  };

  // Dừng tất cả camera
  const handleStop = async () => {
    setBusy(true);
    setError(null);
    try {
      const stopped = await stopCamera();
      if (stopped) {
        setSession(stopped);
      }
      setActive(false);
      setSessions([]);
      setSelectedCameras([]);
      setStreamKey((value) => value + 1);
      setDevices((previous) =>
        previous.map((device) => ({ ...device, in_use: false }))
      );
      void scanCameras(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể dừng camera.");
    } finally {
      setBusy(false);
    }
  };

  // Danh sách biển số hiển thị (từ recordsList hoặc session)
  const displayRecords = useMemo(() => {
    if (recordsList.length > 0) return recordsList;
    return [...(session?.records ?? [])].reverse();
  }, [recordsList, session?.records]);

  // Danh sách các session đang chạy để render
  const runningSessions = useMemo(() => {
    if (sessions.length > 0) return sessions;
    if (session) return [session];
    return [];
  }, [sessions, session]);
  const focusedCamera = devices.find((device) => device.id === focusedCameraId);
  const focusedIsRunning = runningSessions.some((item) => item.camera_id === focusedCameraId);

  return (
    <div className="flex h-[100dvh] min-h-0 flex-col overflow-hidden pb-2">
      {/* 1. Header Cố Định Trên Cùng (Không Di Chuyển Khi Cuộn) */}
      <header className="sticky top-0 z-30 shrink-0 -mx-4 lg:-mx-6 px-4 lg:px-6 bg-background/95 backdrop-blur-md pt-3 pb-3 border-b border-border/60">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          {/* Tiêu đề & Trạng thái Backend */}
          <div className="flex items-center gap-3">
            <div className="flex items-center gap-2">
              <h1 className="font-heading font-black text-xl lg:text-2xl tracking-tight text-content-primary">
                Camera trực tiếp
              </h1>
              <span className="inline-flex items-center gap-1.5 rounded-full border border-primary-border bg-primary-light px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-primary">
                <Radio className="h-3 w-3 animate-tech-pulse text-red-500" />
                Live MJPEG
              </span>
            </div>

            <div
              className={`hidden sm:inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                backendOnline
                  ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                  : "border-red-200 bg-red-50 text-red-700"
              }`}
            >
              {backendOnline ? (
                <Wifi className="h-3.5 w-3.5" />
              ) : (
                <WifiOff className="h-3.5 w-3.5" />
              )}
              <span>{backendOnline ? "FastAPI online" : "FastAPI offline"}</span>
            </div>
          </div>

          {/* Nhóm Nút Tác Vụ Trên Header */}
          <div className="flex items-center gap-2 shrink-0">
            <CameraRecordingsButton />
            {/* DROPDOWN: Chọn Camera (Tích vào bật liền) */}
            <div className="relative" ref={cameraDropdownRef}>
              <button
                type="button"
                onClick={() => setIsCameraDropdownOpen(!isCameraDropdownOpen)}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl border text-xs font-semibold transition-all ${
                  selectedCameras.length > 0 || isCameraDropdownOpen
                    ? "border-primary bg-primary-light text-primary shadow-xs"
                    : "border-border bg-surface hover:bg-surface-muted text-content-primary"
                }`}
                title="Tích chọn camera để bật ngay lập tức"
              >
                <Camera className="w-3.5 h-3.5" />
                <span>
                  {selectedCameras.length > 0
                    ? `Camera (${selectedCameras.length})`
                    : "Chọn Camera"}
                </span>
                <ChevronDown
                  className={`w-3.5 h-3.5 transition-transform duration-200 ${
                    isCameraDropdownOpen ? "rotate-180" : ""
                  }`}
                />
              </button>

              {/* Popup Dropdown danh sách camera */}
              {isCameraDropdownOpen && (
                <div className="absolute right-0 top-full mt-2 w-88 bg-surface border border-border rounded-2xl shadow-2xl p-3 z-50 animate-in fade-in zoom-in-95 duration-150">
                  <div className="flex items-center justify-between pb-2 mb-2 border-b border-border">
                    <div>
                      <p className="font-heading font-bold text-xs text-content-primary">
                        Danh sách Camera
                      </p>
                      <p className="text-[10px] text-content-muted">
                        Tích chọn để bật liền camera ({selectedCameras.length}/{MAX_SELECTED_CAMERAS})
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => void scanCameras(true)}
                      disabled={scanning}
                      className="p-1 rounded-lg hover:bg-surface-muted text-content-secondary hover:text-primary transition-colors disabled:opacity-50"
                      aria-label="Quét lại camera"
                      title="Quét lại camera"
                    >
                      <RefreshCw
                        className={`w-3.5 h-3.5 ${scanning ? "animate-spin text-primary" : ""}`}
                      />
                    </button>
                  </div>

                  {scanning && devices.length === 0 ? (
                    <div className="flex items-center justify-center gap-2 py-4 text-xs text-content-muted">
                      <RefreshCw className="w-3.5 h-3.5 animate-spin text-primary" />
                      <span>Đang quét camera trên máy…</span>
                    </div>
                  ) : devices.length === 0 ? (
                    <div className="py-3 px-2 text-center text-[11px] text-content-muted">
                      Chưa có camera nào. Hãy thêm camera qua link HTTP bên dưới!
                    </div>
                  ) : (
                    <div className="max-h-52 overflow-y-auto space-y-1.5 pr-1">
                      {devices.map((device) => {
                        const devKey = String(device.source || device.index);
                        const checked = selectedCameras.includes(devKey);
                        const isHttp =
                          device.type === "http" || devKey.toLowerCase().startsWith("http");
                        const isPaused = device.is_configured && device.is_active === 0;

                        return (
                          <label
                            key={devKey}
                            className={`flex items-center justify-between gap-2 p-2 rounded-xl border text-xs transition ${
                              isPaused
                                ? "cursor-not-allowed border-dashed border-border bg-surface-muted/50 opacity-80"
                                : checked
                                  ? "cursor-pointer border-primary/60 bg-primary-light"
                                  : "cursor-pointer border-border hover:bg-surface-muted"
                            }`}
                          >
                            <div className="flex items-center gap-2 min-w-0 flex-1">
                              <input
                                type="checkbox"
                                checked={checked}
                                disabled={isPaused || busy}
                                onChange={() => void toggleCamera(devKey)}
                                className="w-3.5 h-3.5 rounded accent-primary cursor-pointer shrink-0 disabled:cursor-not-allowed"
                              />
                              <div className="min-w-0 flex-1">
                                <div className="flex items-center gap-1.5">
                                  {isHttp ? (
                                    <Globe className="w-3 h-3 text-blue-500 shrink-0" />
                                  ) : (
                                    <Camera className="w-3 h-3 text-slate-500 shrink-0" />
                                  )}
                                  <span className="truncate font-semibold text-content-primary text-xs">
                                    {device.name || (isHttp ? "Camera HTTP" : `Camera ${device.index}`)}
                                  </span>
                                </div>
                                <p className="text-[10px] text-content-muted font-mono truncate">
                                  {device.camera_type ? `${device.camera_type === "ENTRY" ? "Làn vào" : device.camera_type === "EXIT" ? "Làn ra" : "Hai chiều"} · ${device.location || devKey}` : devKey}
                                </p>
                              </div>
                            </div>

                            <div className="flex items-center gap-1.5 shrink-0">
                              {device.width > 0 && device.height > 0 && (
                                <span className="text-[9px] text-content-muted font-mono">
                                  {device.width}×{device.height}
                                </span>
                              )}
                              {isPaused ? (
                                <span
                                  className="flex items-center gap-1 text-[9px] font-bold text-slate-600 bg-slate-200 px-1.5 py-0.5 rounded"
                                  title="Camera đang tạm dừng trong Camera giám sát"
                                >
                                  Tạm dừng
                                </span>
                              ) : checked ? (
                                <span className="flex items-center gap-1 text-[9px] font-bold text-emerald-700 bg-emerald-100 px-1.5 py-0.5 rounded">
                                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                                  Bật
                                </span>
                              ) : null}
                            </div>
                          </label>
                        );
                      })}
                    </div>
                  )}

                  {/* Nút thêm Camera HTTP ngay trong dropdown */}
                  <div className="pt-2 mt-2 border-t border-border">
                    <button
                      type="button"
                      onClick={() => {
                        setIsCameraDropdownOpen(false);
                        setIsAddHttpModalOpen(true);
                      }}
                      className="w-full flex items-center justify-center gap-1.5 py-1.5 px-3 rounded-xl bg-primary-light hover:bg-primary text-primary hover:text-white border border-primary-border text-xs font-bold transition-all shadow-2xs"
                    >
                      <Plus className="w-3.5 h-3.5" />
                      <span>Thêm Camera bằng link HTTP / IP</span>
                    </button>
                  </div>
                </div>
              )}
            </div>

            {/* BUTTON: Mở Cấu hình Camera */}
            <button
              type="button"
              onClick={() => setIsSettingsOpen(true)}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-border bg-surface hover:bg-surface-muted text-content-primary text-xs font-semibold transition-all shadow-2xs hover:scale-[1.02]"
              title="Mở bảng cấu hình tham số camera và AI"
            >
              <Settings className="w-3.5 h-3.5 text-content-secondary" />
              <span>Cấu hình</span>
            </button>

            {/* BUTTON: Dừng tất cả / Bật lại */}
            {isRunning ? (
              <button
                type="button"
                onClick={handleStop}
                disabled={busy}
                className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-red-600 hover:bg-red-700 text-white text-xs font-bold shadow-sm transition-all hover:scale-[1.02] disabled:opacity-50"
                title="Dừng tất cả camera đang chạy"
              >
                {busy ? (
                  <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Square className="w-3.5 h-3.5 fill-current" />
                )}
                <span>Dừng</span>
              </button>
            ) : (
              <button
                type="button"
                onClick={() => handleStart()}
                disabled={busy}
                className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-primary hover:bg-primary-hover text-white text-xs font-bold shadow-sm transition-all hover:scale-[1.02] disabled:opacity-50"
              >
                {busy ? (
                  <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Play className="w-3.5 h-3.5 fill-current" />
                )}
                <span>Bật Camera</span>
              </button>
            )}
          </div>
        </div>
      </header>

      {/* Thông báo lỗi nổi nếu có */}
      {error && (
        <div className="shrink-0 mt-2 flex items-center justify-between gap-3 p-2.5 rounded-xl border border-red-200 bg-red-50 text-red-700 text-xs shadow-sm animate-in fade-in">
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-red-600 shrink-0" />
            <span className="font-semibold">{error}</span>
          </div>
          <button
            type="button"
            onClick={() => setError(null)}
            className="text-xs font-bold text-red-600 hover:underline px-2"
          >
            Đóng
          </button>
        </div>
      )}

      {/* 2. GIAO DIỆN CHÍNH: 2 Cột (Màn hình Camera + Màn hình Biển số xe vừa mới quét được) */}
      {focusedCamera && (
        <div className="mt-3 flex shrink-0 flex-wrap items-center justify-between gap-2 rounded-xl border border-primary-border bg-primary-light px-4 py-2 text-xs text-content-primary">
          <span className="font-semibold">{focusedCamera.name} · {focusedCamera.camera_type === "ENTRY" ? "Làn vào" : focusedCamera.camera_type === "EXIT" ? "Làn ra" : "Hai chiều"} · {focusedCamera.location}</span>
          {!focusedIsRunning && (
            <button
              type="button"
              disabled={busy || focusedCamera.is_active === 0}
              onClick={() => void toggleCamera(String(focusedCamera.source))}
              className="rounded-lg bg-primary px-3 py-1.5 font-bold text-white disabled:opacity-50"
            >
              {focusedCamera.is_active === 0 ? "Camera đang tạm dừng" : "Bật camera này"}
            </button>
          )}
        </div>
      )}
      <div className="grid min-h-0 flex-1 grid-cols-1 grid-rows-[minmax(0,2fr)_minmax(0,1fr)] gap-4 overflow-hidden pt-3 pb-2 xl:grid-cols-12 xl:grid-rows-1">
        {/* CỘT TRÁI: MÀN HÌNH CAMERA ĐỘC LẬP TỪNG Ô */}
        <section aria-label="Khung camera trực tiếp" className="relative min-h-0 min-w-0 overflow-hidden rounded-2xl border border-border bg-slate-950 shadow-lg xl:col-span-8 2xl:col-span-9">
          {isRunning && runningSessions.length > 0 ? (
            runningSessions.length === 1 ? (
              /* Đơn Camera: Hiển thị 1 màn hình lớn */
              <div className="group absolute inset-0 flex items-center justify-center overflow-hidden bg-black">
                {/* Chú thích REC & FPS góc trên trái */}
                <div className="pointer-events-none absolute left-3 top-3 z-10 flex items-center gap-2 rounded-xl bg-slate-950/80 px-3 py-1.5 text-xs font-mono font-bold text-white border border-slate-700/80 backdrop-blur-md shadow-md">
                  <span className="h-2.5 w-2.5 animate-tech-pulse rounded-full bg-red-500" />
                  <span className="text-red-400 font-bold uppercase tracking-wider">REC</span>
                  <span className="text-slate-500">|</span>
                  <span className="text-emerald-400">
                    {Math.round(runningSessions[0].fps)} FPS
                  </span>
                  <span className="text-slate-500">|</span>
                  <span className="text-slate-300 font-sans text-[11px] font-normal">
                    {STATUS_LABELS[runningSessions[0].status] ?? runningSessions[0].status}
                  </span>
                </div>

                {/* Chú thích Tên Camera góc trên phải */}
                <div className="pointer-events-none absolute right-3 top-3 z-10 flex items-center gap-2 rounded-xl bg-slate-950/80 px-3 py-1.5 text-xs font-mono text-white border border-slate-700/80 backdrop-blur-md shadow-md">
                  <Camera className="w-3.5 h-3.5 text-primary" />
                  <span className="font-semibold text-slate-200 truncate max-w-[200px]">
                    {runningSessions[0].label || "Camera"}
                  </span>
                  <span className="text-[10px] text-slate-400 bg-slate-800 px-1.5 py-0.5 rounded font-mono">
                    #{runningSessions[0].source}
                  </span>
                </div>

                <CameraStreamView
                  key={runningSessions[0].id}
                  src={cameraStreamUrl(runningSessions[0].id, streamKey)}
                  replaySrc={cameraReplayUrl(runningSessions[0].id)}
                  replayDuration={runningSessions[0].replay_duration ?? 0}
                  replayError={runningSessions[0].replay_error}
                  label={runningSessions[0].label}
                  error={runningSessions[0].error}
                  onRetry={() => setStreamKey((key) => key + 1)}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2.5">
                    <div className="flex items-center gap-4 text-xs font-mono">
                      <div className="flex items-center gap-1.5" title="Tốc độ khung hình xử lý AI">
                        <Gauge className="w-3.5 h-3.5 text-blue-400" />
                        <span className="text-slate-400 text-[10px] font-bold">FPS:</span>
                        <span className="font-bold text-white">
                          {runningSessions[0].fps.toFixed(1)}
                        </span>
                      </div>

                      <div className="flex items-center gap-1.5" title="Tổng số khung hình đã quét">
                        <Activity className="w-3.5 h-3.5 text-amber-400" />
                        <span className="text-slate-400 text-[10px] font-bold">FRAME:</span>
                        <span className="font-bold text-white">
                          {runningSessions[0].processed_frames.toLocaleString("vi-VN")}
                        </span>
                      </div>

                      <div className="flex items-center gap-1.5" title="Số lượng biển số xe nhận diện thành công">
                        <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                        <span className="text-slate-400 text-[10px] font-bold">BIỂN SỐ:</span>
                        <span className="font-bold text-emerald-400 font-mono text-sm">
                          {runningSessions[0].record_count}
                        </span>
                      </div>

                      <div className="flex items-center gap-1.5" title="Thời gian chạy liên tục">
                        <Video className="w-3.5 h-3.5 text-purple-400" />
                        <span className="text-slate-400 text-[10px] font-bold">THỜI GIAN:</span>
                        <span className="font-bold text-white">
                          {formatDuration(runningSessions[0].elapsed_seconds)}
                        </span>
                      </div>
                    </div>

                    {/* Nhãn phụ */}
                    <div className="flex items-center gap-2 text-[10px] font-mono text-slate-300">
                      {cameraSettings.save_db && (
                        <span className="flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-950/80 border border-emerald-800 text-emerald-300 font-semibold">
                          <Database className="w-3 h-3" /> MySQL
                        </span>
                      )}
                      {cameraSettings.save_video && (
                        <span className="flex items-center gap-1 px-1.5 py-0.5 rounded bg-blue-950/80 border border-blue-800 text-blue-300 font-semibold">
                          <Video className="w-3 h-3" /> Ghi MP4
                        </span>
                      )}
                      <span className="text-slate-400 bg-slate-900 px-2 py-0.5 rounded border border-slate-800">
                        OCR: {cameraSettings.ocr_mode.toUpperCase()} · Stride {cameraSettings.stride}
                      </span>
                    </div>
                  </div>
                </CameraStreamView>
              </div>
            ) : (
              /* Đa Camera: Mỗi ô hiển thị 1 Camera Riêng Biệt với stream session_id chính xác */
              <div
                className="absolute inset-0 grid auto-rows-fr gap-2.5 overflow-hidden bg-slate-950 p-2"
                style={{
                  gridTemplateColumns: "repeat(2, minmax(0, 1fr))",
                  gridTemplateRows:
                    runningSessions.length <= 2
                      ? "minmax(0, 1fr)"
                      : "repeat(2, minmax(0, 1fr))",
                }}
              >
                {runningSessions.map((camSession) => (
                  <div
                    key={camSession.id}
                    className="relative min-h-0 h-full overflow-hidden rounded-xl border border-slate-800 bg-slate-900 flex items-center justify-center group"
                  >
                    {/* Badge Góc Trên Trái: REC & Tên Camera */}
                    <div className="pointer-events-none absolute left-2 top-2 z-10 flex items-center gap-1.5 rounded-lg bg-black/75 px-2.5 py-1 text-[11px] font-bold text-white border border-slate-700/80 backdrop-blur-md">
                      <span className="h-2 w-2 animate-tech-pulse rounded-full bg-red-500" />
                      <span className="truncate max-w-[140px]">
                        {camSession.label || `Camera ${camSession.source}`}
                      </span>
                      <span className="text-emerald-400 font-mono text-[10px]">
                        {Math.round(camSession.fps)} FPS
                      </span>
                    </div>

                    {/* Badge Góc Trên Phải: Nguồn & Nút Tắt */}
                    <div className="absolute right-2 top-2 z-10 flex items-center gap-1.5">
                      <span className="pointer-events-none rounded-lg bg-black/70 px-2 py-0.5 text-[10px] font-mono text-slate-300 border border-slate-800 backdrop-blur-md">
                        #{camSession.source}
                      </span>
                      <button
                        type="button"
                        onClick={() => void toggleCamera(camSession.source_raw || String(camSession.source))}
                        className="p-1 rounded-lg bg-black/70 text-slate-400 hover:text-red-400 hover:bg-slate-800 transition"
                        title="Tắt camera này"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>

                    <CameraStreamView
                      src={cameraStreamUrl(camSession.id, streamKey)}
                      replaySrc={cameraReplayUrl(camSession.id)}
                      replayDuration={camSession.replay_duration ?? 0}
                      replayError={camSession.replay_error}
                      label={camSession.label}
                      error={camSession.error}
                      compact
                      onRetry={() => setStreamKey((key) => key + 1)}
                    >
                      <div className="flex items-center justify-between gap-2 font-mono text-[10px]">
                        <span>Frame: {camSession.processed_frames}</span>
                        <span className="text-emerald-400 font-bold">
                          Biển số: {camSession.record_count}
                        </span>
                        <span>{formatDuration(camSession.elapsed_seconds)}</span>
                      </div>
                    </CameraStreamView>
                  </div>
                ))}
              </div>
            )
          ) : (
            /* Khi chưa bật camera nào */
            <div className="absolute inset-0 flex select-none flex-col items-center justify-center bg-slate-950 p-4 text-center text-slate-400 sm:p-6">
              <div className="p-4 rounded-3xl bg-slate-900/80 border border-slate-800 text-slate-500 mb-3">
                <CameraOff className="w-12 h-12 stroke-[1.5]" />
              </div>
              <h3 className="font-heading font-bold text-base text-slate-200">
                Chưa có luồng camera nào được bật
              </h3>
              <p className="text-xs text-slate-400 max-w-sm mt-1 mb-5 leading-relaxed">
                Mở menu <b>Chọn Camera</b> để tick chọn webcam hoặc thêm camera bằng đường dẫn HTTP. Camera sẽ <b>bật ngay tức thì</b> khi bạn tick chọn!
              </p>
              <div className="flex flex-wrap items-center justify-center gap-3">
                <button
                  type="button"
                  onClick={() => setIsAddHttpModalOpen(true)}
                  className="flex items-center gap-2 px-4 py-2 bg-primary hover:bg-primary-hover text-white text-xs font-bold rounded-xl shadow-sm transition-all hover:scale-[1.02]"
                >
                  <Plus className="w-4 h-4" />
                  <span>Thêm Camera bằng link HTTP</span>
                </button>
                <button
                  type="button"
                  onClick={() => setIsSettingsOpen(true)}
                  className="flex items-center gap-2 px-4 py-2 bg-slate-900 hover:bg-slate-800 text-slate-200 border border-slate-800 text-xs font-semibold rounded-xl transition-all"
                >
                  <Settings className="w-4 h-4" />
                  <span>Mở Cấu hình</span>
                </button>
              </div>
            </div>
          )}
        </section>

        {/* CỘT PHẢI (4/12 hoặc 3/12): MÀN HÌNH BIỂN SỐ XE VỪA MỚI QUÉT ĐƯỢC */}
        <div className="grid min-h-0 min-w-0 grid-rows-[auto_minmax(0,1fr)] overflow-hidden rounded-2xl border border-border bg-surface shadow-xs xl:col-span-4 2xl:col-span-3">
          {/* Header Màn hình Biển số */}
          <div className="flex items-center justify-between px-4 py-3 border-b border-border bg-surface-muted/30">
            <div className="flex items-center gap-2">
              <div className="p-1.5 rounded-lg bg-primary-light text-primary border border-primary-border">
                <ScanLine className="w-4 h-4" />
              </div>
              <div>
                <h3 id="camera-plate-results-heading" className="font-heading font-bold text-xs lg:text-sm text-content-primary">
                  Biển số vừa quét được
                </h3>
                <p className="text-[10px] text-content-muted">
                  Cập nhật tự động từ các camera đang bật
                </p>
              </div>
            </div>

            <span className="flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-mono font-bold bg-surface-muted text-content-primary border border-border">
              <span
                className={`w-2 h-2 rounded-full ${
                  displayRecords.length > 0
                    ? "bg-emerald-500 animate-pulse"
                    : "bg-slate-400"
                }`}
              />
              <span>{displayRecords.length} xe</span>
            </span>
          </div>

          {/* Danh sách Biển số cuộn bên trong */}
          <div
            role="region"
            aria-labelledby="camera-plate-results-heading"
            tabIndex={0}
            className="min-h-0 space-y-2.5 overflow-x-hidden overflow-y-scroll overscroll-y-contain p-3 focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary"
          >
            {displayRecords.length === 0 ? (
              <div className="min-h-full flex flex-col items-center justify-center p-6 text-center text-content-muted select-none">
                <div className="p-3 rounded-2xl bg-surface-muted border border-border text-slate-400 mb-2">
                  <ScanLine className="w-8 h-8 opacity-60" />
                </div>
                <p className="text-xs font-semibold text-content-primary">
                  Chưa có biển số nào được quét
                </p>
                <p className="text-[11px] text-content-muted max-w-[200px] mt-1 leading-relaxed">
                  Khi phương tiện đi qua luồng camera, biển số được xác nhận sẽ xuất hiện tại đây.
                </p>
              </div>
            ) : (
              displayRecords.map((record) => (
                <div
                  key={record.id}
                  className="flex items-center gap-3 rounded-xl border border-border bg-surface p-2.5 transition-all hover:border-primary-border hover:bg-primary-light/20 hover:shadow-2xs"
                >
                  {/* Ảnh crop biển số */}
                  <div className="relative h-12 w-20 shrink-0 overflow-hidden rounded-lg border border-slate-700 bg-slate-900 shadow-2xs">
                    <SafePlateImage
                      src={mediaUrl(record.crop_image_url)}
                      alt={record.plate_display}
                      plateNumber={record.plate_display}
                      className="object-cover"
                    />
                  </div>

                  {/* Thông tin biển số */}
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1">
                      <PlateBadge display={record.plate_display} />
                      {record.source && (
                        <span className="text-[9px] font-mono px-1.5 py-0.2 rounded bg-slate-100 text-slate-600 border border-slate-200 truncate max-w-[110px]">
                          Cam: {record.source}
                        </span>
                      )}
                    </div>
                    <p className="mt-1 flex items-center gap-1 truncate text-[11px] text-content-muted">
                      <MapPin className="h-3 w-3 shrink-0 text-slate-400" />
                      <span className="truncate">{record.province || "Không xác định"}</span>
                    </p>
                    <div className="flex items-center justify-between text-[10px] text-content-muted font-mono mt-0.5">
                      <span>{record.votes} phiếu</span>
                      <span className="text-status-success font-semibold">
                        {(record.confidence_score * 100).toFixed(0)}%
                      </span>
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* 3. Component Cấu hình Camera dạng Modal Popup */}
      <CameraSettingsModal
        open={isSettingsOpen}
        onClose={() => setIsSettingsOpen(false)}
        devices={devices}
        selectedCameras={selectedCameras}
        toggleCamera={toggleCamera}
        source={source}
        setSource={setSource}
        onOpenAddHttpModal={() => {
          setIsSettingsOpen(false);
          setIsAddHttpModalOpen(true);
        }}
        onDeleteConfiguredCamera={handleDeleteConfiguredCamera}
        settings={cameraSettings}
        onConfigChange={handleConfigChange}
        isRunning={isRunning}
        busy={busy}
        onStart={handleStart}
        onStop={handleStop}
      />

      {/* 4. Component Modal Thêm Camera Bằng Link HTTP / RTSP */}
      <AddHttpCameraModal
        open={isAddHttpModalOpen}
        onClose={() => setIsAddHttpModalOpen(false)}
        onCameraAdded={handleCameraAdded}
        lanIp={lanIp}
      />
    </div>
  );
}
