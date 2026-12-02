"use client";

import React from "react";
import Link from "next/link";
import {
  ArrowLeftRight,
  Camera,
  CheckCircle2,
  Eye,
  Gauge,
  Link2,
  Loader2,
  LogIn,
  LogOut,
  MapPin,
  Pencil,
  Radio,
  Trash2,
  XCircle,
} from "lucide-react";
import { CameraType, ParkingCamera } from "@/types";

export interface CameraTestState {
  status: "testing" | "success" | "error";
  message?: string;
}

interface CameraCardProps {
  camera: ParkingCamera;
  test?: CameraTestState;
  busy?: boolean;
  onTest: () => void;
  onPreview: () => void;
  onEdit: () => void;
  onDelete: () => void;
  onToggleActive: () => void;
  onToggleStream: () => void;
}

const TYPE_CONFIG: Record<
  CameraType,
  { label: string; icon: React.ElementType; className: string }
> = {
  ENTRY: {
    label: "Làn vào",
    icon: LogIn,
    className: "bg-emerald-50 text-emerald-700 border-emerald-200",
  },
  EXIT: {
    label: "Làn ra",
    icon: LogOut,
    className: "bg-rose-50 text-rose-700 border-rose-200",
  },
  TWO_WAY: {
    label: "Hai chiều",
    icon: ArrowLeftRight,
    className: "bg-blue-50 text-primary border-blue-200",
  },
};

function maskEndpoint(url: string): string {
  if (!url) return "Chưa cấu hình";
  if (url === "0") return "Webcam máy chủ (0)";
  return url.replace(/(rtsp?:\/\/[^:/@\s]+:)[^@\s]+@/i, "$1••••••@");
}

function formatUpdated(value?: string): string {
  if (!value) return "--";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("vi-VN");
}

export function CameraCard({
  camera,
  test,
  busy = false,
  onTest,
  onPreview,
  onEdit,
  onDelete,
  onToggleActive,
  onToggleStream,
}: CameraCardProps) {
  const type = TYPE_CONFIG[camera.camera_type] || TYPE_CONFIG.ENTRY;
  const TypeIcon = type.icon;
  const isActive = camera.is_active === 1;
  const isTesting = test?.status === "testing";
  const isRunning = camera.runtime_status === "running";
  const isStarting = camera.runtime_status === "starting";
  const connectionStatus = test?.status;

  const statusBadge = isRunning
    ? {
        label: "Đang chạy AI",
        icon: Radio,
        className: "bg-emerald-50 text-emerald-700 border-emerald-200",
        iconClassName: "",
      }
    : isStarting
      ? {
          label: "Đang khởi động AI",
          icon: Loader2,
          className: "bg-amber-50 text-amber-700 border-amber-200",
          iconClassName: "animate-spin",
        }
      : camera.runtime_status === "failed"
        ? { label: "Lỗi luồng AI", icon: XCircle, className: "bg-red-50 text-red-700 border-red-200", iconClassName: "" }
      : camera.runtime_status === "stopping"
        ? { label: "Đang dừng AI", icon: Loader2, className: "bg-amber-50 text-amber-700 border-amber-200", iconClassName: "animate-spin" }
      : camera.runtime_status === "stopped" || camera.runtime_status === "completed"
        ? { label: "Đã dừng AI", icon: Radio, className: "bg-slate-100 text-slate-600 border-slate-200", iconClassName: "" }
      : connectionStatus === "success"
        ? {
            label: "Đã kết nối",
            icon: CheckCircle2,
            className: "bg-emerald-50 text-emerald-700 border-emerald-200",
            iconClassName: "",
          }
        : connectionStatus === "error"
          ? {
              label: "Mất kết nối",
              icon: XCircle,
              className: "bg-red-50 text-red-700 border-red-200",
              iconClassName: "",
            }
          : {
              label: "Chưa kiểm tra",
              icon: Radio,
              className: "bg-slate-100 text-slate-600 border-slate-200",
              iconClassName: "",
            };
  const StatusIcon = statusBadge.icon;

  return (
    <article className="bg-surface border border-border rounded-bento p-5 shadow-bento hover:shadow-bento-hover hover:border-slate-300 transition-all flex flex-col">
      {/* Header */}
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-3 min-w-0">
          <div
            className={`w-11 h-11 rounded-xl border flex items-center justify-center shrink-0 ${
              isRunning
                ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                : isActive
                  ? "bg-primary-light text-primary border-primary-border"
                  : "bg-surface-muted text-content-muted border-border"
            }`}
          >
            <Camera className="w-5 h-5" />
          </div>

          <div className="min-w-0">
            <div className="flex items-center gap-2 min-w-0">
              <h3 className="font-heading font-bold text-sm text-content-primary truncate">
                {camera.name}
              </h3>
              <span
                className={`w-2 h-2 rounded-full shrink-0 ${
                  isRunning
                    ? "bg-status-success animate-tech-pulse"
                    : isStarting
                      ? "bg-amber-500 animate-pulse"
                      : isActive
                        ? "bg-primary"
                        : "bg-slate-400"
                }`}
                title={
                  isRunning
                    ? "Đang chạy AI"
                    : isStarting
                      ? "Đang khởi động AI"
                      : isActive
                        ? "Đang bật"
                        : "Tạm dừng"
                }
              />
            </div>
            <p className="text-[11px] font-mono text-content-muted mt-0.5 truncate">
              {camera.id}
            </p>
          </div>
        </div>

        <button
          type="button"
          role="switch"
          aria-checked={isActive}
          aria-label={isActive ? "Tạm dừng camera" : "Bật camera"}
          disabled={busy}
          onClick={onToggleActive}
          title={
            isActive
              ? "Tạm dừng camera"
              : "Bật camera (hệ thống sẽ kiểm tra kết nối trước khi lưu)"
          }
          className={`relative w-10 h-[22px] rounded-full transition-colors shrink-0 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40 focus-visible:ring-offset-2 ${
            isActive ? "bg-primary" : "bg-slate-300"
          }`}
        >
          <span
            className={`absolute top-[2px] left-[2px] w-[18px] h-[18px] rounded-full bg-white shadow-sm transition-transform ${
              isActive ? "translate-x-[18px]" : "translate-x-0"
            }`}
          />
        </button>
      </div>

      {/* Badges */}
      <div className="flex flex-wrap items-center gap-2 mt-4">
        <span
          className={`inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-md border ${type.className}`}
        >
          <TypeIcon className="w-3 h-3" />
          {type.label}
        </span>
        <span
          className={`inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-md border ${
            isActive
              ? "bg-primary-light text-primary border-primary-border"
              : "bg-slate-100 text-slate-600 border-slate-200"
          }`}
        >
          <Radio className="w-3 h-3" />
          {isActive ? "Đang bật" : "Tạm dừng"}
        </span>
        <span
          className={`inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-md border ${statusBadge.className}`}
        >
          <StatusIcon className={`w-3 h-3 ${statusBadge.iconClassName}`} />
          {statusBadge.label}
        </span>
      </div>

      {/* Details */}
      <dl className="mt-4 space-y-2 text-[11px]">
        <div className="flex items-center gap-2 text-content-secondary">
          <MapPin className="w-3.5 h-3.5 text-content-muted shrink-0" />
          <dt className="sr-only">Vị trí</dt>
          <dd className="truncate">{camera.location || "--"}</dd>
        </div>
        <div className="flex items-center gap-2 text-content-secondary">
          <Link2 className="w-3.5 h-3.5 text-content-muted shrink-0" />
          <dt className="sr-only">Luồng kết nối</dt>
          <dd className="truncate font-mono" title={maskEndpoint(camera.rtsp_url)}>
            {maskEndpoint(camera.rtsp_url)}
          </dd>
        </div>
        <div className="flex items-center gap-2 text-content-secondary">
          <Gauge className="w-3.5 h-3.5 text-content-muted shrink-0" />
          <dt className="sr-only">Cấu hình hình ảnh</dt>
          <dd className="font-mono">
            {camera.resolution || "--"} • {camera.fps_limit || "--"} FPS
          </dd>
        </div>
        <div className="flex items-center gap-2 text-content-muted">
          <span className="w-3.5 h-3.5 shrink-0 text-center font-bold">↻</span>
          <dt className="sr-only">Cập nhật</dt>
          <dd className="truncate">Cập nhật: {formatUpdated(camera.updated_at)}</dd>
        </div>
      </dl>

      {/* Test result */}
      {camera.runtime_error && <p role="status" className="mt-3 text-[11px] text-status-error">{camera.runtime_error}</p>}
      {test && test.status !== "testing" && (
        <div
          role="status"
          className={`mt-4 flex items-start gap-2 p-2.5 rounded-xl border text-[11px] leading-relaxed ${
            test.status === "success"
              ? "bg-emerald-50 border-emerald-200 text-emerald-700"
              : "bg-red-50 border-red-200 text-status-error"
          }`}
        >
          {test.status === "success" ? (
            <CheckCircle2 className="w-3.5 h-3.5 shrink-0 mt-0.5" />
          ) : (
            <XCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
          )}
          <span>{test.message || (test.status === "success" ? "Kết nối thành công" : "Không kết nối được camera")}</span>
        </div>
      )}

      {/* Actions */}
      <div className="mt-auto grid grid-cols-2 gap-2 pt-4">
        <button
          type="button"
          disabled={busy || (!isActive && !camera.in_use) || camera.runtime_status === "stopping"}
          onClick={onToggleStream}
          className="inline-flex h-9 items-center justify-center rounded-lg border border-primary-border bg-primary-light px-3 text-[11px] font-bold text-primary hover:bg-primary hover:text-white disabled:cursor-not-allowed disabled:opacity-50"
        >
          {busy ? "Đang cập nhật…" : camera.runtime_status === "stopping" ? "Đang dừng…" : camera.in_use ? "Dừng luồng AI" : "Bật luồng AI"}
        </button>
        <Link
          href={`/camera?camera=${encodeURIComponent(camera.id)}`}
          className="inline-flex h-9 items-center justify-center rounded-lg border border-border bg-surface px-3 text-[11px] font-bold text-content-primary hover:bg-surface-muted"
        >
          Xem trực tiếp
        </Link>
      </div>
      <div className="mt-auto pt-4 flex items-center gap-2">
        <button
          type="button"
          onClick={onTest}
          disabled={busy || isTesting || Boolean(camera.in_use)}
          title={
            isRunning
              ? "Camera đang chạy AI. Dừng phiên trực tiếp trước khi kiểm tra lại."
              : "Mở thử luồng và đọc khung hình thật từ camera"
          }
          className="flex-1 flex items-center justify-center gap-1.5 px-3 py-2 bg-primary-light hover:bg-primary text-primary hover:text-white text-[11px] font-bold rounded-lg border border-primary-border transition-all disabled:cursor-not-allowed disabled:opacity-60"
        >
          {isTesting ? (
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
          ) : (
            <Radio className="w-3.5 h-3.5" />
          )}
          <span>
            {isRunning
              ? "Đang chạy AI"
              : isTesting
                ? "Đang kiểm tra…"
                : connectionStatus === "success"
                  ? "Kiểm tra lại"
                  : connectionStatus === "error"
                    ? "Thử kết nối lại"
                    : "Kiểm tra kết nối"}
          </span>
        </button>

        <button
          type="button"
          onClick={onPreview}
          disabled={busy}
          className="p-2 rounded-lg bg-surface-muted hover:bg-slate-200 text-content-secondary border border-border transition-colors disabled:opacity-50"
          aria-label="Xem ảnh chụp từ camera"
          title="Xem ảnh chụp từ camera"
        >
          <Eye className="w-3.5 h-3.5" />
        </button>

        <button
          type="button"
          onClick={onEdit}
          disabled={busy}
          className="p-2 rounded-lg bg-surface-muted hover:bg-slate-200 text-content-secondary border border-border transition-colors disabled:opacity-50"
          aria-label="Sửa camera"
          title="Sửa camera"
        >
          <Pencil className="w-3.5 h-3.5" />
        </button>

        <button
          type="button"
          onClick={onDelete}
          disabled={busy}
          className="p-2 rounded-lg bg-surface-muted hover:bg-red-50 text-content-secondary hover:text-status-error border border-border hover:border-red-200 transition-colors disabled:opacity-50"
          aria-label="Xóa camera"
          title="Xóa camera"
        >
          <Trash2 className="w-3.5 h-3.5" />
        </button>
      </div>
    </article>
  );
}
