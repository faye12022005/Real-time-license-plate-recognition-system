"use client";

import React, { useState, useEffect, useRef } from "react";
import { alprApi } from "@/lib/api";
import {
  ParkingException,
  ParkingExceptionStats,
  ParkingExceptionCreate,
  ParkingExceptionResolve,
  ExceptionType,
  ExceptionStatus,
} from "@/types";
import { useRealtimeEvent } from "@/lib/useRealtime";
import { resolveMediaUrl } from "@/lib/media";
import {
  Search,
  Filter,
  RefreshCw,
  AlertTriangle,
  CheckCircle2,
  X,
  Trash2,
  Edit3,
  Loader2,
  ClipboardList,
  Clock,
  ShieldAlert,
  UserCheck,
} from "lucide-react";

const EXCEPTION_TYPE_LABELS: Record<string, string> = {
  UNREADABLE_PLATE: "Không đọc được biển số",
  MULTIPLE_MATCHES: "Nhiều lượt cùng khớp",
  EXIT_WITHOUT_ENTRY: "Xe ra không tìm lượt vào",
  LOST_TICKET: "Mất vé",
  PLATE_MISMATCH: "Biển vào/ra không khớp",
  MANUAL_CORRECTION: "Sửa biển có lý do",
  DIRECTION_UNKNOWN: "Không xác định được chiều xe",
};

const EXCEPTION_TYPE_COLOR: Record<string, string> = {
  UNREADABLE_PLATE: "bg-amber-50 border-amber-200 text-amber-800",
  MULTIPLE_MATCHES: "bg-blue-50 border-blue-200 text-blue-800",
  EXIT_WITHOUT_ENTRY: "bg-red-50 border-red-200 text-red-800",
  LOST_TICKET: "bg-purple-50 border-purple-200 text-purple-800",
  PLATE_MISMATCH: "bg-orange-50 border-orange-200 text-orange-800",
  MANUAL_CORRECTION: "bg-indigo-50 border-indigo-200 text-indigo-800",
  DIRECTION_UNKNOWN: "bg-cyan-50 border-cyan-200 text-cyan-800",
};

const STATUS_COLOR: Record<string, string> = {
  PENDING: "bg-amber-50 border-amber-200 text-amber-700",
  RESOLVED: "bg-emerald-50 border-emerald-200 text-emerald-700",
  REJECTED: "bg-slate-50 border-slate-200 text-slate-700",
};

interface ResolveFormData {
  corrected_plate_number: string;
  correction_reason: string;
  resolved_by: string;
  status: ExceptionStatus;
}

export default function ParkingExceptionsPage() {
  const [exceptions, setExceptions] = useState<ParkingException[]>([]);
  const [stats, setStats] = useState<ParkingExceptionStats>({
    PENDING: 0,
    RESOLVED: 0,
    REJECTED: 0,
    total: 0,
  });
  const [isLoading, setIsLoading] = useState(false);
  const [statusFilter, setStatusFilter] = useState<ExceptionStatus | "ALL">("ALL");
  const [typeFilter, setTypeFilter] = useState<ExceptionType | "ALL">("ALL");
  const [searchQuery, setSearchQuery] = useState("");

  // Modals
  const [showResolveModal, setShowResolveModal] = useState(false);
  const [selectedException, setSelectedException] = useState<ParkingException | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [resolveError, setResolveError] = useState<string | null>(null);

  // Resolve form state
  const [formData, setFormData] = useState<ResolveFormData>({
    corrected_plate_number: "",
    correction_reason: "",
    resolved_by: "",
    status: "RESOLVED",
  });

  const loadData = async () => {
    setIsLoading(true);
    try {
      const [exceptionsData, statsData] = await Promise.all([
        alprApi.getParkingExceptions({
          status: statusFilter === "ALL" ? undefined : statusFilter,
          exception_type: typeFilter === "ALL" ? undefined : typeFilter,
          gate_name: searchQuery.trim() || undefined,
          limit: 100,
        }),
        alprApi.getParkingExceptionStats(),
      ]);
      setExceptions(exceptionsData);
      setStats(statsData);
    } catch {
      // Ignored
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [statusFilter, typeFilter, searchQuery]);

  // Lắng nghe sự kiện ngoại lệ mới từ backend
  useRealtimeEvent("parking_exception_created", () => {
    loadData();
  });

  useRealtimeEvent("parking_exception_resolved", () => {
    loadData();
  });

  useRealtimeEvent("parking_exception_deleted", () => {
    loadData();
  });

  useEffect(() => {
    if (!selectedException) return;
    setFormData({
      corrected_plate_number: selectedException.corrected_plate_number || "",
      correction_reason: "",
      resolved_by: "",
      status: "RESOLVED",
    });
  }, [selectedException]);

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    loadData();
  };

  const formatExceptionType = (type: string) =>
    EXCEPTION_TYPE_LABELS[type] || type;

  const formatPlate = (plate: string) => {
    // Chuẩn hiển thị VN: 51F88234 -> 51F-882.34
    if (plate.length === 8) {
      return `${plate.slice(0, 3)}-${plate.slice(3, 6)}.${plate.slice(6)}`;
    }
    if (plate.length === 9) {
      return `${plate.slice(0, 3)}-${plate.slice(3, 5)} ${plate.slice(5, 8)}.${plate.slice(8)}`;
    }
    return plate;
  };

  const openResolveModal = (exception: ParkingException) => {
    setResolveError(null);
    setSelectedException(exception);
    setShowResolveModal(true);
  };

  const closeResolveModal = () => {
    setShowResolveModal(false);
    setSelectedException(null);
    setResolveError(null);
    setFormData({
      corrected_plate_number: "",
      correction_reason: "",
      resolved_by: "",
      status: "RESOLVED",
    });
  };

  const handleResolveSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedException) return;
    setIsSubmitting(true);
    setResolveError(null);

    try {
      const payload: ParkingExceptionResolve = {
        corrected_plate_number: formData.corrected_plate_number.trim() || undefined,
        correction_reason: formData.correction_reason,
        resolved_by: formData.resolved_by,
        status: formData.status,
      };
      const updated = await alprApi.resolveParkingException(
        selectedException.id,
        payload,
      );
      setSelectedException((current) =>
        current?.id === updated.id ? updated : current,
      );
      closeResolveModal();
      await loadData();
    } catch (err: any) {
      const detail = err.response?.data?.detail;
      setResolveError(
        typeof detail === "string" ? detail : "Không thể xử lý ngoại lệ. Vui lòng thử lại."
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleDeleteException = async (exceptionId: string) => {
    if (!window.confirm("Bạn chắc chắn muốn xóa bản ghi ngoại lệ này?")) return;
    try {
      await alprApi.deleteParkingException(exceptionId);
      await loadData();
    } catch {
      // Ignored
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <header className="sticky top-0 z-30 -mx-4 lg:-mx-6 px-4 lg:px-6 bg-background/95 backdrop-blur-md pt-4 lg:pt-6 pb-3.5 border-b border-border/60">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="font-heading font-black text-2xl text-content-primary tracking-tight flex items-center gap-2">
              <ShieldAlert className="w-7 h-7 text-amber-600" />
              <span>Hàng Chờ Ngoại Lệ Bảo Vệ</span>
            </h1>
            <p className="text-xs text-content-muted mt-1">
              Biển đọc sai, lượt ra không tìm lượt vào, mất vé, lệch biển số — bảo vệ xem xét & xử lý thủ công
            </p>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={loadData}
              disabled={isLoading}
              className="p-2 rounded-xl bg-surface border border-border text-content-secondary hover:text-content-primary hover:bg-surface-muted transition-colors"
              title="Làm mới dữ liệu"
            >
              <RefreshCw className={`w-4 h-4 ${isLoading ? "animate-spin text-amber-600" : ""}`} />
            </button>
          </div>
        </div>
      </header>

      {/* KPI Stats */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-surface border border-border rounded-bento p-5 shadow-bento space-y-1">
          <div className="flex items-center justify-between text-content-muted">
            <span className="text-xs font-bold uppercase tracking-wider">Đang chờ</span>
            <div className="p-2 rounded-lg bg-amber-50 text-amber-600">
              <Clock className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-black text-content-primary font-heading">
            {stats.PENDING}
          </div>
          <p className="text-[11px] text-content-muted">Chưa có bảo vệ xử lý</p>
        </div>

        <div className="bg-surface border border-border rounded-bento p-5 shadow-bento space-y-1">
          <div className="flex items-center justify-between text-content-muted">
            <span className="text-xs font-bold uppercase tracking-wider">Đã xử lý</span>
            <div className="p-2 rounded-lg bg-emerald-50 text-status-success">
              <CheckCircle2 className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-black text-content-primary font-heading">
            {stats.RESOLVED}
          </div>
          <p className="text-[11px] text-content-muted">Đã giải quyết bởi bảo vệ</p>
        </div>

        <div className="bg-surface border border-border rounded-bento p-5 shadow-bento space-y-1">
          <div className="flex items-center justify-between text-content-muted">
            <span className="text-xs font-bold uppercase tracking-wider">Từ chối</span>
            <div className="p-2 rounded-lg bg-slate-50 text-content-secondary">
              <X className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-black text-content-primary font-heading">
            {stats.REJECTED}
          </div>
          <p className="text-[11px] text-content-muted">Đã hủy / không xử lý</p>
        </div>

        <div className="bg-surface border border-border rounded-bento p-5 shadow-bento space-y-1">
          <div className="flex items-center justify-between text-content-muted">
            <span className="text-xs font-bold uppercase tracking-wider">Tổng cộng</span>
            <div className="p-2 rounded-lg bg-blue-50 text-primary">
              <ClipboardList className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-black text-content-primary font-heading">
            {stats.total}
          </div>
          <p className="text-[11px] text-content-muted">Tất cả ngoại lệ trong hệ thống</p>
        </div>
      </div>

      {/* Filter and Search */}
      <div className="bg-surface border border-border rounded-bento p-5 shadow-bento space-y-3">
        <form onSubmit={handleSearch} className="flex flex-wrap items-center gap-3">
          <div className="flex-1 min-w-[240px] relative">
            <Search className="w-4 h-4 text-content-muted absolute left-3.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Tìm theo cổng, biển số, camera..."
              className="w-full pl-9 pr-3 py-2 text-xs bg-surface-muted border border-border rounded-xl text-content-primary placeholder:text-content-muted focus:outline-none focus:border-primary font-mono"
            />
          </div>

          <div className="flex items-center gap-1.5">
            <span className="text-xs font-semibold text-content-muted flex items-center gap-1">
              <Filter className="w-3.5 h-3.5" /> Trạng thái:
            </span>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as ExceptionStatus | "ALL")}
              className="text-xs bg-surface-muted border border-border rounded-xl px-3 py-2 text-content-primary focus:outline-none focus:border-primary font-medium"
            >
              <option value="ALL">Tất cả trạng thái</option>
              <option value="PENDING">Đang chờ (PENDING)</option>
              <option value="RESOLVED">Đã xử lý (RESOLVED)</option>
              <option value="REJECTED">Từ chối (REJECTED)</option>
            </select>
          </div>

          <div className="flex items-center gap-1.5">
            <span className="text-xs font-semibold text-content-muted">Loại:</span>
            <select
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value as ExceptionType | "ALL")}
              className="text-xs bg-surface-muted border border-border rounded-xl px-3 py-2 text-content-primary focus:outline-none focus:border-primary font-medium"
            >
              <option value="ALL">Tất cả loại</option>
              {Object.entries(EXCEPTION_TYPE_LABELS).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </div>

          <button
            type="submit"
            className="px-4 py-2 bg-amber-600 hover:bg-amber-700 text-white text-xs font-semibold rounded-xl flex items-center gap-1.5 shadow-xs transition-all"
          >
            <Search className="w-3.5 h-3.5" />
            <span>Lọc</span>
          </button>
        </form>
      </div>

      {/* Exception List */}
      <div className="bg-surface border border-border rounded-bento p-6 shadow-bento space-y-4">
        <div className="flex items-center justify-between pb-3 border-b border-border/80">
          <div>
            <h3 className="font-heading font-bold text-sm text-content-primary">
              Danh sách ngoại lệ cần xử lý
            </h3>
            <p className="text-[11px] text-content-muted">
              {exceptions.length} bản ghi
              {exceptions.length > 0 && ` • ${stats.PENDING} đang chờ`}
            </p>
          </div>
        </div>

        {exceptions.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-border text-[11px] font-bold text-content-muted uppercase bg-surface-muted/60 sticky top-14 z-10">
                  <th className="py-3 px-3">Thời gian</th>
                  <th className="py-3 px-3">Loại ngoại lệ</th>
                  <th className="py-3 px-3">Biển số</th>
                  <th className="py-3 px-3">Biển đã sửa</th>
                  <th className="py-3 px-3">Lượt</th>
                  <th className="py-3 px-3">Cổng / Camera</th>
                  <th className="py-3 px-3">Trạng thái</th>
                  <th className="py-3 px-3 text-right">Thao tác</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {exceptions.map((item) => {
                  const typeColor = EXCEPTION_TYPE_COLOR[item.exception_type] ?? "bg-slate-50";
                  const statusColor = STATUS_COLOR[item.status] ?? "bg-slate-50";
                  const isPending = item.status === "PENDING";
                  const createdDate = item.created_at.split("T")[0];
                  const createdTime = item.created_at.split("T")[1]?.slice(0, 8) || item.created_at;

                  return (
                    <tr
                      key={item.id}
                      className="hover:bg-surface-muted/50 transition-colors group"
                    >
                      <td className="py-3 px-3 font-mono text-[11px] text-content-secondary">
                        <div className="space-y-0.5">
                          <p>{createdTime}</p>
                          <p className="text-[10px] text-content-muted">{createdDate}</p>
                        </div>
                      </td>

                      <td className="py-3 px-3">
                        <span
                          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold border ${typeColor}`}
                        >
                          <AlertTriangle className="w-3 h-3 shrink-0" />
                          {formatExceptionType(item.exception_type)}
                        </span>
                        <p className="mt-0.5 text-[10px] text-content-muted">
                          {item.direction === "ENTRY"
                            ? "Lượt vào"
                            : item.direction === "EXIT"
                              ? "Lượt ra"
                              : "Chưa rõ chiều"}
                        </p>
                      </td>

                      <td className="py-3 px-3">
                        <div className="space-y-0.5">
                          <span className="font-mono font-bold text-xs bg-slate-100 px-2 py-0.5 rounded border border-slate-200 text-content-primary">
                            {formatPlate(item.plate_number)}
                          </span>
                          <p className="text-[10px] text-content-muted">
                            {item.plate_display}
                          </p>
                        </div>
                      </td>

                      <td className="py-3 px-3">
                        {item.corrected_plate_number ? (
                          <div className="space-y-0.5">
                            <span className="font-mono font-bold text-xs text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200">
                              {formatPlate(item.corrected_plate_number)}
                            </span>
                            <p className="text-[10px] text-content-muted">
                              {item.corrected_plate_display}
                            </p>
                            {item.correction_reason && (
                              <p className="text-[10px] italic text-content-muted truncate max-w-[200px]">
                                "{item.correction_reason}"
                              </p>
                            )}
                          </div>
                        ) : (
                          <span className="text-[10px] text-content-muted italic">Chưa sửa</span>
                        )}
                      </td>

                      <td className="py-3 px-3">
                        <div className="space-y-0.5">
                          <span className="text-[10px] font-semibold text-content-primary">
                            {item.gate_name || "—"}
                          </span>
                          <p className="text-[10px] text-content-muted font-mono">
                            {item.camera_id || "—"}
                          </p>
                        </div>
                      </td>

                      <td className="py-3 px-3">
                        <span
                          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold border ${statusColor}`}
                        >
                          {item.status === "PENDING" ? (
                            <Clock className="w-3 h-3 shrink-0" />
                          ) : item.status === "RESOLVED" ? (
                            <CheckCircle2 className="w-3 h-3 shrink-0" />
                          ) : (
                            <X className="w-3 h-3 shrink-0" />
                          )}
                          {item.status}
                        </span>
                      </td>

                      <td className="py-3 px-3 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            onClick={() => openResolveModal(item)}
                            disabled={!isPending}
                            className={`px-2.5 py-1 text-[11px] font-semibold rounded-lg flex items-center gap-1 transition-colors disabled:opacity-50 disabled:cursor-not-allowed ${
                              isPending
                                ? "bg-amber-600 hover:bg-amber-700 text-white"
                                : "text-content-secondary hover:text-content-primary hover:bg-surface-muted"
                            }`}
                            title={isPending ? "Xử lý ngoại lệ này" : "Đã xử lý, không thể sửa"}
                          >
                            <Edit3 className="w-3 h-3" />
                            <span>{isPending ? "Xử lý" : "Đã xử lý"}</span>
                          </button>
                          <button
                            onClick={() => handleDeleteException(item.id)}
                            className="p-1.5 rounded-lg text-content-muted hover:text-status-error hover:bg-status-error/10 transition-colors"
                            title="Xóa bản ghi ngoại lệ"
                          >
                            <Trash2 className="w-3 h-3" />
                          </button>
                          <button
                            onClick={() => {
                              if (item.original_image_url) {
                                window.open(resolveMediaUrl(item.original_image_url), "_blank");
                              }
                            }}
                            className="p-1.5 rounded-lg text-content-muted hover:text-primary hover:bg-primary/10 transition-colors"
                            title="Xem ảnh bằng chứng"
                          >
                            <UserCheck className="w-3 h-3" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="py-16 text-center text-content-muted space-y-2">
            <ShieldAlert className="w-12 h-12 mx-auto text-slate-300" />
            <p className="text-xs font-semibold">Không có ngoại lệ nào phù hợp bộ lọc</p>
            {stats.total === 0 ? (
              <p className="text-[11px]">Hệ thống chưa có bản ghi ngoại lệ nào.</p>
            ) : (
              <p className="text-[11px]">Hãy điều chỉnh bộ lọc trạng thái hoặc loại ngoại lệ.</p>
            )}
          </div>
        )}
      </div>

      {/* Modal: Xử lý Ngoại Lệ */}
      {showResolveModal && selectedException && (
        <div className="fixed inset-0 z-50 bg-slate-950/70 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-surface border border-border rounded-2xl max-w-md w-full p-6 shadow-2xl space-y-4 animate-in fade-in zoom-in-95 duration-150">
            <div className="flex items-center justify-between pb-3 border-b border-border">
              <div className="flex items-center gap-2.5">
                <div className="p-2.5 rounded-xl bg-amber-50 text-amber-600 border border-amber-200">
                  <Edit3 className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="font-heading font-bold text-base text-content-primary">
                    Xử Lý Ngoại Lệ
                  </h3>
                  <p className="text-xs text-content-muted">
                    {formatPlate(selectedException.plate_number)} • {formatExceptionType(selectedException.exception_type)}
                  </p>
                </div>
              </div>
              <button
                onClick={closeResolveModal}
                className="text-content-muted hover:text-content-primary p-1"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-4 bg-surface-muted rounded-xl border border-border space-y-3">
              <div className="space-y-1">
                <label className="text-xs font-semibold text-content-primary">Biển số gốc:</label>
                <span className="font-mono font-bold text-sm text-content-primary">
                  {formatPlate(selectedException.plate_number)} ({selectedException.plate_display})
                </span>
              </div>
              <div className="space-y-1">
                <label className="text-xs font-semibold text-content-primary">Loại ngoại lệ:</label>
                <span className="text-xs text-content-secondary">
                  {formatExceptionType(selectedException.exception_type)}
                </span>
              </div>
              <div className="space-y-1">
                <label className="text-xs font-semibold text-content-primary">Cổng / Làn:</label>
                <span className="text-xs text-content-secondary">
                  {selectedException.gate_name || "—"} ({selectedException.camera_id || "—"})
                </span>
              </div>
              <div className="space-y-1">
                <label className="text-xs font-semibold text-content-primary">Thời điểm:</label>
                <span className="font-mono text-xs text-content-secondary">
                  {selectedException.created_at}
                </span>
              </div>
              {selectedException.original_image_url && (
                <div className="space-y-1">
                  <label className="text-xs font-semibold text-content-primary">Ảnh bằng chứng:</label>
                  <button
                    onClick={() => window.open(resolveMediaUrl(selectedException.original_image_url), "_blank")}
                    className="text-xs text-primary underline underline-offset-4 hover:text-primary-hover"
                  >
                    Mở ảnh bằng chứng
                  </button>
                </div>
              )}
            </div>

            <form onSubmit={handleResolveSubmit} className="space-y-4">
              <div className="space-y-1">
                <label className="text-xs font-semibold text-content-primary">
                  Biển số đã sửa (nếu sai):
                </label>
                <input
                  type="text"
                  value={formData.corrected_plate_number}
                  onChange={(e) => setFormData({ ...formData, corrected_plate_number: e.target.value.toUpperCase() })}
                  placeholder="VD: 51F-882.34"
                  className="w-full text-xs font-mono bg-surface-muted border border-border rounded-xl px-3 py-2 text-content-primary focus:outline-none focus:border-primary uppercase"
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-semibold text-content-primary">Lý do xử lý *:</label>
                <textarea
                  value={formData.correction_reason}
                  onChange={(e) => setFormData({ ...formData, correction_reason: e.target.value })}
                  rows={3}
                  placeholder="Ví dụ: Biển số bị che phần đuôi, sửa từ ghi lại video..."
                  className="w-full text-xs bg-surface-muted border border-border rounded-xl px-3 py-2 text-content-primary focus:outline-none focus:border-primary"
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-semibold text-content-primary">Người xử lý *:</label>
                <input
                  type="text"
                  value={formData.resolved_by}
                  onChange={(e) => setFormData({ ...formData, resolved_by: e.target.value })}
                  placeholder="Họ tên bảo vệ"
                  className="w-full text-xs bg-surface-muted border border-border rounded-xl px-3 py-2 text-content-primary focus:outline-none focus:border-primary"
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-semibold text-content-primary">Kết quả:</label>
                <select
                  value={formData.status}
                  onChange={(e) => setFormData({ ...formData, status: e.target.value as ExceptionStatus })}
                  className="w-full text-xs bg-surface-muted border border-border rounded-xl px-3 py-2 text-content-primary focus:outline-none focus:border-primary"
                >
                  <option value="RESOLVED">Đã xử lý (RESOLVED)</option>
                  <option value="REJECTED">Từ chối (REJECTED)</option>
                </select>
              </div>

              {resolveError && (
                <div className="p-2.5 rounded-lg bg-red-50 text-status-error text-xs border border-red-200 flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 shrink-0" />
                  <span>{resolveError}</span>
                </div>
              )}

              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  disabled={isSubmitting}
                  onClick={closeResolveModal}
                  className="px-4 py-2 text-xs font-semibold text-content-secondary hover:bg-surface-muted rounded-xl transition-colors border border-border"
                >
                  Hủy bỏ
                </button>
                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="px-4 py-2 text-xs font-bold text-white bg-amber-600 hover:bg-amber-700 rounded-xl transition-colors shadow-sm flex items-center gap-1.5"
                >
                  {isSubmitting ? (
                    <>
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      <span>Đang xử lý...</span>
                    </>
                  ) : (
                    <>
                      <UserCheck className="w-3.5 h-3.5" />
                      <span>{formData.status === "RESOLVED" ? "Xác nhận xử lý" : "Từ chối"}</span>
                    </>
                  )}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}