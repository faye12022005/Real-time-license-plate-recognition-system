"use client";

import React, { useCallback, useEffect, useState } from "react";
import { alprApi } from "@/lib/api";
import {
  ParkingSession,
  ShiftHandover,
  ShiftHandoverCreate,
  ShiftReport,
} from "@/types";
import { useRealtimeEvent } from "@/lib/useRealtime";
import {
  ArrowLeftRight,
  CalendarClock,
  Car,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Download,
  Loader2,
  LogIn,
  LogOut,
  RefreshCw,
  Ticket,
  TriangleAlert,
  UserCheck,
  Wallet,
} from "lucide-react";

const EMPTY_REPORT: ShiftReport = {
  window: { started_at: "", ended_at: "" },
  entries: { count: 0, resident: 0, guest: 0, by_gate: [] },
  exits: { count: 0, resident: 0, guest: 0, by_gate: [] },
  revenue: {
    paid_vnd: 0,
    paid_count: 0,
    free_resident_count: 0,
    unpaid_count: 0,
    plate_mismatch_count: 0,
  },
  open_sessions: [],
  open_count: 0,
  exceptions: { total: 0, pending: 0, resolved: 0, rejected: 0 },
};

function toInputValue(date: Date): string {
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(
    date.getHours(),
  )}:${pad(date.getMinutes())}`;
}

function formatMoney(value: number): string {
  return new Intl.NumberFormat("vi-VN").format(value) + " đ";
}

function formatDateTime(value?: string | null): string {
  if (!value) return "—";
  const [date, time] = value.split("T");
  return time ? `${time.slice(0, 8)} ${date.split("-").reverse().join("/")}` : value;
}

function GateBars({ title, icon, gates }: {
  title: string;
  icon: React.ReactNode;
  gates: { gate_name: string; count: number }[];
}) {
  const max = Math.max(1, ...gates.map((gate) => gate.count));
  return (
    <div className="bg-surface border border-border rounded-bento p-5 shadow-bento space-y-3">
      <div className="flex items-center gap-2">
        {icon}
        <h3 className="font-heading font-bold text-sm text-content-primary">{title}</h3>
      </div>
      {gates.length === 0 ? (
        <p className="text-xs text-content-muted py-6 text-center">Chưa có lượt xe trong ca</p>
      ) : (
        <div className="space-y-2.5">
          {gates.map((gate) => (
            <div key={gate.gate_name} className="space-y-1">
              <div className="flex items-center justify-between text-xs">
                <span className="text-content-secondary truncate">{gate.gate_name}</span>
                <span className="font-mono font-bold text-content-primary">{gate.count}</span>
              </div>
              <div className="h-2 rounded-full bg-surface-muted overflow-hidden">
                <div
                  className="h-full rounded-full bg-primary/70"
                  style={{ width: `${Math.max(6, (gate.count / max) * 100)}%` }}
                />
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default function ParkingShiftPage() {
  const [startedAt, setStartedAt] = useState("");
  const [endedAt, setEndedAt] = useState("");
  const [report, setReport] = useState<ShiftReport>(EMPTY_REPORT);
  const [history, setHistory] = useState<ShiftHandover[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [isExporting, setIsExporting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [form, setForm] = useState<ShiftHandoverCreate>({
    shift_name: "Ca trực",
    started_at: "",
    ended_at: "",
    opened_by: "",
    closed_by: "",
    notes: "",
  });
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitSuccess, setSubmitSuccess] = useState<string | null>(null);

  const loadReport = useCallback(async (start: string, end: string) => {
    if (!start || !end) return;
    setIsLoading(true);
    setError(null);
    try {
      const data = await alprApi.getShiftReport(start, end);
      setReport(data);
    } catch (err: any) {
      setError(err.response?.data?.detail || err.message || "Không tải được báo cáo ca");
    } finally {
      setIsLoading(false);
    }
  }, []);

  const loadHistory = useCallback(async () => {
    const data = await alprApi.getShiftHandovers(30);
    setHistory(data);
  }, []);

  useEffect(() => {
    const now = new Date();
    const start = new Date(now);
    start.setHours(6, 0, 0, 0);
    if (start > now) start.setDate(start.getDate() - 1);
    const startValue = toInputValue(start);
    const endValue = toInputValue(now);
    setStartedAt(startValue);
    setEndedAt(endValue);
    setForm((current) => ({ ...current, started_at: startValue, ended_at: endValue }));
    void loadReport(startValue, endValue);
    void loadHistory();
  }, [loadHistory, loadReport]);

  useRealtimeEvent("parking_updated", () => {
    if (startedAt && endedAt) void loadReport(startedAt, endedAt);
  });
  useRealtimeEvent("shift_handover_created", () => {
    void loadHistory();
  });

  const handleApply = () => {
    void loadReport(startedAt, endedAt);
    setForm((current) => ({ ...current, started_at: startedAt, ended_at: endedAt }));
  };

  const handleExport = async () => {
    setIsExporting(true);
    setError(null);
    try {
      const blob = await alprApi.exportShiftReport(startedAt, endedAt);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `shift_report_${startedAt.slice(0, 10)}_${endedAt.slice(0, 10)}.csv`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (err: any) {
      setError(err.message || "Xuất CSV thất bại");
    } finally {
      setIsExporting(false);
    }
  };

  const handleSubmitHandover = async (event: React.FormEvent) => {
    event.preventDefault();
    setSubmitError(null);
    setSubmitSuccess(null);
    if (!form.closed_by.trim()) {
      setSubmitError("Vui lòng nhập tên người chốt ca.");
      return;
    }
    setIsSubmitting(true);
    try {
      const payload: ShiftHandoverCreate = {
        ...form,
        shift_name: form.shift_name.trim() || "Ca trực",
        started_at: startedAt,
        ended_at: endedAt,
        closed_by: form.closed_by.trim(),
        opened_by: form.opened_by?.trim() || undefined,
        notes: form.notes?.trim() || undefined,
      };
      const saved = await alprApi.createShiftHandover(payload);
      setSubmitSuccess(`Đã lưu biên bản ${saved.id} cho ${saved.shift_name}.`);
      setForm((current) => ({ ...current, notes: "" }));
      await loadHistory();
    } catch (err: any) {
      setSubmitError(
        err.response?.data?.detail || err.message || "Không lưu được biên bản bàn giao",
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const openSessions: ParkingSession[] = report.open_sessions;

  return (
    <div className="space-y-6">
      <header className="sticky top-0 z-30 -mx-4 lg:-mx-6 px-4 lg:px-6 bg-background/95 backdrop-blur-md pt-4 lg:pt-6 pb-3.5 border-b border-border/60">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="font-heading font-black text-2xl text-content-primary tracking-tight flex items-center gap-2">
              <ClipboardCheck className="w-7 h-7 text-primary" />
              <span>Bàn Giao Ca &amp; Đối Soát</span>
            </h1>
            <p className="text-xs text-content-muted mt-1">
              Hai cổng cạnh hàng chờ xe ra, lượt còn mở và doanh thu trong ca trên cùng một bộ số liệu
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={handleExport}
              disabled={isExporting || !startedAt || !endedAt}
              className="px-3 py-2 rounded-xl bg-surface border border-border text-xs font-semibold text-content-secondary hover:text-content-primary hover:bg-surface-muted transition-colors flex items-center gap-1.5 disabled:opacity-50"
            >
              {isExporting ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Download className="w-4 h-4" />
              )}
              <span>Xuất CSV</span>
            </button>
            <button
              onClick={handleApply}
              disabled={isLoading}
              className="p-2 rounded-xl bg-surface border border-border text-content-secondary hover:text-content-primary hover:bg-surface-muted transition-colors"
              title="Làm mới báo cáo"
            >
              <RefreshCw className={`w-4 h-4 ${isLoading ? "animate-spin text-primary" : ""}`} />
            </button>
          </div>
        </div>
      </header>

      {/* Time range */}
      <div className="bg-surface border border-border rounded-bento p-4 shadow-bento flex flex-wrap items-end gap-3">
        <div className="space-y-1">
          <label className="text-[11px] font-bold uppercase tracking-wider text-content-muted flex items-center gap-1">
            <CalendarClock className="w-3.5 h-3.5" /> Bắt đầu ca
          </label>
          <input
            type="datetime-local"
            value={startedAt}
            onChange={(event) => setStartedAt(event.target.value)}
            className="text-xs bg-surface-muted border border-border rounded-xl px-3 py-2 text-content-primary focus:outline-none focus:border-primary"
          />
        </div>
        <div className="space-y-1">
          <label className="text-[11px] font-bold uppercase tracking-wider text-content-muted flex items-center gap-1">
            <CalendarClock className="w-3.5 h-3.5" /> Kết thúc ca
          </label>
          <input
            type="datetime-local"
            value={endedAt}
            onChange={(event) => setEndedAt(event.target.value)}
            className="text-xs bg-surface-muted border border-border rounded-xl px-3 py-2 text-content-primary focus:outline-none focus:border-primary"
          />
        </div>
        <button
          onClick={handleApply}
          disabled={isLoading || !startedAt || !endedAt}
          className="px-4 py-2 bg-primary hover:bg-primary-hover text-white text-xs font-semibold rounded-xl flex items-center gap-1.5 disabled:opacity-50"
        >
          {isLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <ArrowLeftRight className="w-3.5 h-3.5" />}
          Áp dụng
        </button>
        {report.window.started_at && (
          <p className="text-[11px] text-content-muted font-mono ml-auto">
            {report.window.started_at} → {report.window.ended_at}
          </p>
        )}
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-status-error text-xs flex items-center gap-2">
          <TriangleAlert className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* KPI cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-6 gap-4">
        <div className="bg-surface border border-border rounded-bento p-4 shadow-bento">
          <div className="flex items-center justify-between text-content-muted">
            <span className="text-[11px] font-bold uppercase tracking-wider">Lượt vào</span>
            <LogIn className="w-4 h-4 text-primary" />
          </div>
          <p className="text-2xl font-black font-heading text-content-primary mt-1">{report.entries.count}</p>
          <p className="text-[10px] text-content-muted">Cư dân {report.entries.resident} · Khách {report.entries.guest}</p>
        </div>
        <div className="bg-surface border border-border rounded-bento p-4 shadow-bento">
          <div className="flex items-center justify-between text-content-muted">
            <span className="text-[11px] font-bold uppercase tracking-wider">Lượt ra</span>
            <LogOut className="w-4 h-4 text-amber-600" />
          </div>
          <p className="text-2xl font-black font-heading text-content-primary mt-1">{report.exits.count}</p>
          <p className="text-[10px] text-content-muted">Cư dân {report.exits.resident} · Khách {report.exits.guest}</p>
        </div>
        <div className="bg-surface border border-border rounded-bento p-4 shadow-bento">
          <div className="flex items-center justify-between text-content-muted">
            <span className="text-[11px] font-bold uppercase tracking-wider">Còn trong bãi</span>
            <Car className="w-4 h-4 text-blue-600" />
          </div>
          <p className="text-2xl font-black font-heading text-content-primary mt-1">{report.open_count}</p>
          <p className="text-[10px] text-content-muted">Lượt chưa đóng</p>
        </div>
        <div className="bg-surface border border-border rounded-bento p-4 shadow-bento">
          <div className="flex items-center justify-between text-content-muted">
            <span className="text-[11px] font-bold uppercase tracking-wider">Đã thu</span>
            <Wallet className="w-4 h-4 text-emerald-600" />
          </div>
          <p className="text-lg font-black font-heading text-content-primary mt-1">{formatMoney(report.revenue.paid_vnd)}</p>
          <p className="text-[10px] text-content-muted">{report.revenue.paid_count} lượt khách</p>
        </div>
        <div className="bg-surface border border-border rounded-bento p-4 shadow-bento">
          <div className="flex items-center justify-between text-content-muted">
            <span className="text-[11px] font-bold uppercase tracking-wider">Miễn phí</span>
            <Ticket className="w-4 h-4 text-indigo-600" />
          </div>
          <p className="text-2xl font-black font-heading text-content-primary mt-1">{report.revenue.free_resident_count}</p>
          <p className="text-[10px] text-content-muted">Lượt cư dân</p>
        </div>
        <div className="bg-surface border border-border rounded-bento p-4 shadow-bento">
          <div className="flex items-center justify-between text-content-muted">
            <span className="text-[11px] font-bold uppercase tracking-wider">Chênh lệch</span>
            <TriangleAlert className="w-4 h-4 text-status-error" />
          </div>
          <p className="text-2xl font-black font-heading text-content-primary mt-1">
            {report.revenue.unpaid_count + report.revenue.plate_mismatch_count}
          </p>
          <p className="text-[10px] text-content-muted">
            Chưa thu {report.revenue.unpaid_count} · Lệch biển {report.revenue.plate_mismatch_count}
          </p>
        </div>
      </div>

      {/* Two gates side by side */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <GateBars
          title="Cổng vào trong ca"
          icon={<LogIn className="w-4 h-4 text-primary" />}
          gates={report.entries.by_gate}
        />
        <GateBars
          title="Cổng ra trong ca"
          icon={<LogOut className="w-4 h-4 text-amber-600" />}
          gates={report.exits.by_gate}
        />
      </div>

      {/* Open sessions */}
      <div className="bg-surface border border-border rounded-bento p-6 shadow-bento space-y-4">
        <div className="flex items-center justify-between pb-3 border-b border-border/80">
          <div>
            <h3 className="font-heading font-bold text-sm text-content-primary flex items-center gap-2">
              <Clock className="w-4 h-4 text-blue-600" />
              Danh sách lượt còn mở
            </h3>
            <p className="text-[11px] text-content-muted">
              {openSessions.length} xe chưa ra — bàn giao kèm danh sách này để ca sau đối chiếu
            </p>
          </div>
          <span className="text-[11px] font-bold px-2 py-1 rounded-lg bg-blue-50 text-primary border border-blue-200">
            Ngoại lệ chờ: {report.exceptions.pending}
          </span>
        </div>

        {openSessions.length === 0 ? (
          <p className="text-xs text-content-muted py-8 text-center">Không có lượt xe nào còn mở.</p>
        ) : (
          <div className="overflow-x-auto max-h-[420px] overflow-y-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead className="sticky top-0 z-10 bg-surface-muted">
                <tr className="border-b border-border text-[11px] font-bold text-content-muted uppercase">
                  <th className="py-2.5 px-3">Biển số</th>
                  <th className="py-2.5 px-3">Giờ vào</th>
                  <th className="py-2.5 px-3">Loại vé</th>
                  <th className="py-2.5 px-3">Cổng vào</th>
                  <th className="py-2.5 px-3">Căn hộ</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {openSessions.map((session) => (
                  <tr key={session.id} className="hover:bg-surface-muted/50">
                    <td className="py-2.5 px-3 font-mono font-bold text-content-primary">
                      {session.plate_display}
                    </td>
                    <td className="py-2.5 px-3 text-content-secondary">{session.entry_time}</td>
                    <td className="py-2.5 px-3">
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-bold border ${
                          session.ticket_type === "RESIDENT"
                            ? "bg-emerald-50 border-emerald-200 text-emerald-700"
                            : "bg-slate-50 border-slate-200 text-slate-700"
                        }`}
                      >
                        {session.ticket_type}
                      </span>
                    </td>
                    <td className="py-2.5 px-3 text-content-secondary">{session.entry_gate_name || "—"}</td>
                    <td className="py-2.5 px-3 text-content-secondary">{session.apartment_number || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Handover form + history */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <form
          onSubmit={handleSubmitHandover}
          className="xl:col-span-1 bg-surface border border-border rounded-bento p-5 shadow-bento space-y-3"
        >
          <div className="flex items-center gap-2 pb-2 border-b border-border/80">
            <UserCheck className="w-4 h-4 text-primary" />
            <h3 className="font-heading font-bold text-sm text-content-primary">Chốt ca &amp; bàn giao</h3>
          </div>

          <div className="space-y-1">
            <label className="text-[11px] font-semibold text-content-primary">Tên ca *</label>
            <input
              value={form.shift_name}
              onChange={(event) => setForm({ ...form, shift_name: event.target.value })}
              placeholder="VD: Ca sáng 06:00-14:00"
              className="w-full text-xs bg-surface-muted border border-border rounded-xl px-3 py-2 text-content-primary focus:outline-none focus:border-primary"
            />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div className="space-y-1">
              <label className="text-[11px] font-semibold text-content-primary">Người mở ca</label>
              <input
                value={form.opened_by}
                onChange={(event) => setForm({ ...form, opened_by: event.target.value })}
                placeholder="Bảo vệ A"
                className="w-full text-xs bg-surface-muted border border-border rounded-xl px-3 py-2 text-content-primary focus:outline-none focus:border-primary"
              />
            </div>
            <div className="space-y-1">
              <label className="text-[11px] font-semibold text-content-primary">Người chốt ca *</label>
              <input
                value={form.closed_by}
                onChange={(event) => setForm({ ...form, closed_by: event.target.value })}
                placeholder="Bảo vệ B"
                className="w-full text-xs bg-surface-muted border border-border rounded-xl px-3 py-2 text-content-primary focus:outline-none focus:border-primary"
              />
            </div>
          </div>
          <div className="space-y-1">
            <label className="text-[11px] font-semibold text-content-primary">Ghi chú chênh lệch</label>
            <textarea
              value={form.notes}
              onChange={(event) => setForm({ ...form, notes: event.target.value })}
              rows={3}
              placeholder="VD: 1 lượt khách chưa thu phí, đã ghi nhận..."
              className="w-full text-xs bg-surface-muted border border-border rounded-xl px-3 py-2 text-content-primary focus:outline-none focus:border-primary"
            />
          </div>

          <div className="p-3 rounded-xl bg-surface-muted border border-border text-[11px] text-content-secondary space-y-1">
            <p>Lượt vào/ra: <span className="font-bold text-content-primary">{report.entries.count}/{report.exits.count}</span></p>
            <p>Đã thu: <span className="font-bold text-content-primary">{formatMoney(report.revenue.paid_vnd)}</span></p>
            <p>Còn mở: <span className="font-bold text-content-primary">{report.open_count}</span> · Ngoại lệ chờ: <span className="font-bold text-content-primary">{report.exceptions.pending}</span></p>
          </div>

          {submitError && (
            <div className="p-2.5 rounded-lg bg-red-50 text-status-error text-xs border border-red-200 flex items-center gap-2">
              <TriangleAlert className="w-4 h-4 shrink-0" />
              <span>{submitError}</span>
            </div>
          )}
          {submitSuccess && (
            <div className="p-2.5 rounded-lg bg-emerald-50 text-emerald-700 text-xs border border-emerald-200 flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>{submitSuccess}</span>
            </div>
          )}

          <button
            type="submit"
            disabled={isSubmitting}
            className="w-full px-4 py-2.5 bg-primary hover:bg-primary-hover text-white text-xs font-bold rounded-xl flex items-center justify-center gap-2 disabled:opacity-60"
          >
            {isSubmitting ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <ClipboardCheck className="w-4 h-4" />
            )}
            Chốt ca &amp; lưu biên bản
          </button>
        </form>

        <div className="xl:col-span-2 bg-surface border border-border rounded-bento p-5 shadow-bento space-y-3">
          <div className="flex items-center justify-between pb-2 border-b border-border/80">
            <h3 className="font-heading font-bold text-sm text-content-primary flex items-center gap-2">
              <ClipboardCheck className="w-4 h-4 text-primary" />
              Lịch sử bàn giao
            </h3>
            <span className="text-[11px] text-content-muted">{history.length} biên bản</span>
          </div>

          {history.length === 0 ? (
            <p className="text-xs text-content-muted py-10 text-center">
              Chưa có biên bản bàn giao nào. Chốt ca đầu tiên để bắt đầu đối soát.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs border-collapse">
                <thead>
                  <tr className="border-b border-border text-[11px] font-bold text-content-muted uppercase">
                    <th className="py-2.5 px-3">Ca</th>
                    <th className="py-2.5 px-3">Khung giờ</th>
                    <th className="py-2.5 px-3">Vào / Ra</th>
                    <th className="py-2.5 px-3">Đã thu</th>
                    <th className="py-2.5 px-3">Còn mở</th>
                    <th className="py-2.5 px-3">Người chốt</th>
                    <th className="py-2.5 px-3">Lưu lúc</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {history.map((shift) => (
                    <tr key={shift.id} className="hover:bg-surface-muted/50">
                      <td className="py-2.5 px-3">
                        <p className="font-semibold text-content-primary">{shift.shift_name}</p>
                        <p className="text-[10px] font-mono text-content-muted">{shift.id}</p>
                      </td>
                      <td className="py-2.5 px-3 text-content-secondary">
                        {formatDateTime(shift.started_at)} → {formatDateTime(shift.ended_at)}
                      </td>
                      <td className="py-2.5 px-3 font-mono text-content-secondary">
                        {shift.report.entries.count} / {shift.report.exits.count}
                      </td>
                      <td className="py-2.5 px-3 font-semibold text-emerald-700">
                        {formatMoney(shift.report.revenue.paid_vnd)}
                      </td>
                      <td className="py-2.5 px-3 font-mono text-content-secondary">
                        {shift.report.open_count}
                      </td>
                      <td className="py-2.5 px-3 text-content-secondary">
                        {shift.closed_by || "—"}
                        {shift.opened_by ? (
                          <p className="text-[10px] text-content-muted">Mở: {shift.opened_by}</p>
                        ) : null}
                      </td>
                      <td className="py-2.5 px-3 text-content-secondary">{formatDateTime(shift.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
