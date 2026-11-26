"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Film, Loader2, X } from "lucide-react";
import {
  getCameraRecording,
  getCameraRecordings,
  mediaUrl,
  type CameraRecording,
} from "@/lib/cameraApi";
import { seekToPlate } from "@/lib/media";
import type { PlateRecord } from "@/types";

export function CameraRecordingsButton() {
  const [open, setOpen] = useState(false);

  return (
    <>
      <button
        type="button"
        aria-label="Xem lại video camera"
        onClick={() => setOpen(true)}
        className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-border bg-surface px-3 py-1.5 text-xs font-semibold text-content-secondary hover:bg-surface-muted"
      >
        <Film className="h-4 w-4" />
        <span className="hidden sm:inline">Video camera</span>
      </button>
      {open && createPortal(<CameraRecordingsDialog onClose={() => setOpen(false)} />, document.body)}
    </>
  );
}

function CameraRecordingsDialog({ onClose }: { onClose: () => void }) {
  const [recordings, setRecordings] = useState<CameraRecording[] | null>(null);
  const [selectedId, setSelectedId] = useState("");
  const [loadError, setLoadError] = useState(false);
  const selected = recordings?.find((item) => item.id === selectedId) ?? recordings?.[0];

  useEffect(() => {
    const controller = new AbortController();
    getCameraRecordings(controller.signal)
      .then(setRecordings)
      .catch(() => {
        if (!controller.signal.aborted) setLoadError(true);
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4">
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="camera-recordings-title"
        className="max-h-[90dvh] w-full max-w-3xl space-y-4 overflow-y-auto rounded-2xl border border-border bg-surface p-4 shadow-2xl sm:p-5"
      >
        <header className="flex items-center justify-between gap-3">
          <h2 id="camera-recordings-title" className="font-heading text-base font-bold text-content-primary">
            Xem lại video nhận diện từ camera
          </h2>
          <button type="button" aria-label="Đóng" onClick={onClose} className="rounded-lg p-1.5 hover:bg-surface-muted">
            <X className="h-5 w-5" />
          </button>
        </header>

        {loadError ? (
          <p role="alert" className="py-6 text-center text-sm text-status-error">Không tải được danh sách video camera.</p>
        ) : !recordings ? (
          <div role="status" className="flex items-center justify-center gap-2 py-6 text-sm text-content-muted">
            <Loader2 className="h-4 w-4 animate-spin" /> Đang tải video camera…
          </div>
        ) : !selected ? (
          <p className="py-6 text-center text-sm text-content-muted">
            Chưa có bản ghi hoàn tất. Bật ghi MP4 trước khi chạy camera để lưu video nhận diện.
          </p>
        ) : (
          <>
            <label className="block space-y-1 text-xs font-semibold text-content-secondary">
              <span>Bản ghi</span>
              <select
                value={selected.id}
                onChange={(event) => setSelectedId(event.target.value)}
                className="w-full rounded-lg border border-border bg-surface-muted px-2.5 py-2 text-sm text-content-primary"
              >
                {recordings.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.camera_name} · {new Date(item.created_at).toLocaleString("vi-VN")} · {item.detected_plates_count} biển số
                  </option>
                ))}
              </select>
            </label>
            <CameraRecordingPlayer key={selected.id} recording={selected} />
          </>
        )}
      </section>
    </div>
  );
}

function CameraRecordingPlayer({ recording }: { recording: CameraRecording }) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [records, setRecords] = useState<PlateRecord[]>([]);
  const [plateId, setPlateId] = useState("");
  const [videoError, setVideoError] = useState(false);
  const [markersError, setMarkersError] = useState(false);
  const src = mediaUrl(recording.processed_video_url);

  useEffect(() => {
    if (!recording.detected_plates_count) return;
    const controller = new AbortController();
    getCameraRecording(recording.id, controller.signal)
      .then((detail) => setRecords(detail.records))
      .catch(() => {
        if (!controller.signal.aborted) setMarkersError(true);
      });
    return () => controller.abort();
  }, [recording.id, recording.detected_plates_count]);

  function playFromPlate(id: string, video: HTMLVideoElement | null) {
    const plate = records.find((record) => record.id === id);
    if (!plate || !video || video.readyState === 0) return;
    seekToPlate(video, plate.pts_ms, recording.capture_duration_seconds);
    void video.play().catch(() => {});
  }

  return (
    <div className="space-y-3">
      {videoError ? (
        <div role="alert" className="rounded-xl bg-slate-950 p-6 text-center text-sm text-slate-200">
          Không phát được video nhận diện này. <a className="underline" href={src} download>Tải MP4</a>
        </div>
      ) : (
        <video
          ref={videoRef}
          src={src}
          controls
          playsInline
          preload="metadata"
          onLoadedMetadata={(event) => playFromPlate(plateId, event.currentTarget)}
          onError={() => setVideoError(true)}
          className="aspect-video max-h-[55dvh] w-full rounded-xl bg-slate-950 object-contain"
        />
      )}
      {records.length > 0 && !videoError && (
        <label className="block space-y-1 text-xs font-semibold text-content-secondary">
          <span>Tua đến biển số</span>
          <select
            value={plateId}
            onChange={(event) => {
              setPlateId(event.target.value);
              playFromPlate(event.target.value, videoRef.current);
            }}
            className="w-full rounded-lg border border-border bg-surface-muted px-2.5 py-2 text-sm text-content-primary"
          >
            <option value="">Chọn biển số</option>
            {records.map((record) => (
              <option key={record.id} value={record.id}>
                {record.plate_display || record.plate_number} · {record.video_time_str}
              </option>
            ))}
          </select>
        </label>
      )}
      {markersError && <p role="status" className="text-xs text-content-muted">Không tải được các mốc biển số.</p>}
    </div>
  );
}
