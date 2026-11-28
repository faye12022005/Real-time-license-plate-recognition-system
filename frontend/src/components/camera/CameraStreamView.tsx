"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { AlertTriangle, Radio } from "lucide-react";

interface CameraStreamViewProps {
  src: string;
  replaySrc: string;
  replayDuration: number;
  replayError?: string | null;
  label: string;
  error?: string | null;
  onRetry: () => void;
  compact?: boolean;
  children: ReactNode;
}

function formatTime(seconds: number): string {
  const wholeSeconds = Math.floor(Math.max(0, seconds));
  const parts = [Math.floor(wholeSeconds / 3600), Math.floor(wholeSeconds / 60) % 60, wholeSeconds % 60];
  return parts.slice(parts[0] > 0 ? 0 : 1).map((part) => String(part).padStart(2, "0")).join(":");
}

export function CameraStreamView({
  src, replaySrc, replayDuration, replayError, label, error, onRetry, compact, children,
}: CameraStreamViewProps) {
  const player = useRef<HTMLVideoElement>(null);
  const target = useRef<number | null>(null);
  const dragging = useRef(false);
  const [replaying, setReplaying] = useState(false);
  const [videoStarted, setVideoStarted] = useState(false);
  const [position, setPosition] = useState(0);
  const [draftPosition, setDraftPosition] = useState<number | null>(null);
  const [playlistEnd, setPlaylistEnd] = useState(0);
  const [playbackError, setPlaybackError] = useState<string | null>(null);
  const [streamError, setStreamError] = useState(false);

  useEffect(() => {
    const video = player.current;
    if (!replaying || !video) return;

    let disposed = false;
    let destroyPlayer: (() => void) | undefined;
    const showError = () => setPlaybackError("Không phát được video tua lại.");
    const loadPlayer = async () => {
      const { default: Hls } = await import("hls.js");
      if (disposed) return;

      if (Hls.isSupported()) {
        const hls = new Hls({
          lowLatencyMode: false,
          startPosition: target.current ?? 0,
          liveSyncDurationCount: 1,
          backBufferLength: 12,
          maxBufferLength: 12,
          maxMaxBufferLength: 24,
        });
        destroyPlayer = () => hls.destroy();
        hls.on(Hls.Events.LEVEL_UPDATED, (_event, data) => setPlaylistEnd(data.details.edge));
        hls.on(Hls.Events.ERROR, (_event, data) => {
          if (data.fatal) showError();
        });
        hls.attachMedia(video);
        hls.loadSource(replaySrc);
      } else if (video.canPlayType("application/vnd.apple.mpegurl")) {
        video.src = replaySrc;
      } else {
        setPlaybackError("Trình duyệt này không hỗ trợ phát video HLS.");
      }
    };

    void loadPlayer().catch(() => {
      if (!disposed) showError();
    });
    return () => {
      disposed = true;
      destroyPlayer?.();
      video.removeAttribute("src");
      video.load();
    };
  }, [replaying, replaySrc]);

  const end = Math.max(replayDuration, playlistEnd);
  const cursor = Math.min(end, draftPosition ?? (replaying ? position : end));

  function returnLive() {
    target.current = null;
    setReplaying(false);
    setVideoStarted(false);
    setPlaybackError(null);
    setPlaylistEnd(0);
  }

  function seek(seconds: number) {
    if (seconds >= end) {
      returnLive();
      return;
    }

    const video = player.current;
    const time = Math.max(0, seconds);
    setPosition(time);
    if (video && video.readyState >= HTMLMediaElement.HAVE_METADATA) {
      target.current = null;
      video.currentTime = time;
      void video.play().catch(() => {});
    } else {
      target.current = time;
      setReplaying(true);
    }
  }

  return (
    <>
      {!videoStarted && (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          key={src}
          src={src}
          alt={label}
          className="absolute inset-0 h-full w-full select-none object-contain"
          onLoad={() => setStreamError(false)}
          onError={() => setStreamError(true)}
        />
      )}
      {replaying && (
        <video
          ref={player}
          muted
          autoPlay
          playsInline
          aria-label={`Xem lại ${label}`}
          className={`absolute inset-0 h-full w-full bg-black object-contain ${videoStarted ? "" : "opacity-0"}`}
          onLoadedMetadata={(event) => {
            const video = event.currentTarget;
            if (target.current !== null) {
              video.currentTime = target.current;
              target.current = null;
            }
            void video.play().catch(() => {});
          }}
          onPlaying={() => setVideoStarted(true)}
          onError={() => setPlaybackError("Không phát được video tua lại.")}
          onTimeUpdate={(event) => setPosition(event.currentTarget.currentTime)}
          onProgress={(event) => {
            const seekable = event.currentTarget.seekable;
            if (seekable.length > 0) setPlaylistEnd(seekable.end(seekable.length - 1));
          }}
        />
      )}

      {streamError && !replaying && (
        <div className="absolute inset-0 z-10 flex select-none flex-col items-center justify-center bg-slate-950/90 p-4 pb-20 text-center text-slate-400">
          <AlertTriangle className="mb-1.5 h-7 w-7 text-amber-500" />
          <p className="text-xs font-bold text-slate-200">Chưa nhận được tín hiệu từ {label}</p>
          <p className="mt-1 max-w-xs font-mono text-[10px]">{error || "Thiết bị đang khởi tạo hoặc đường dẫn stream bị bận."}</p>
          <button type="button" onClick={onRetry} className="mt-2.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1 text-[10px] font-semibold text-slate-200 hover:bg-slate-700">
            Thử kết nối lại
          </button>
        </div>
      )}

      <div className={`absolute z-20 space-y-1.5 rounded-xl border border-slate-800/90 bg-slate-950/85 text-white shadow-xl backdrop-blur-md ${compact ? "inset-x-2 bottom-2 px-2.5 py-1.5" : "inset-x-3 bottom-3 px-4 py-2"}`}>
        <div className="flex min-w-0 items-center gap-2">
          <span className="shrink-0 font-mono text-[10px] tabular-nums text-sky-200">{formatTime(cursor)}</span>
          <input
            type="range"
            min={0}
            max={end || 1}
            step="0.05"
            value={cursor}
            disabled={end === 0}
            aria-label={`Tua thời gian ${label}`}
            aria-valuetext={`${formatTime(cursor)} kể từ lúc camera bắt đầu ghi hình`}
            onPointerDown={() => { dragging.current = true; }}
            onChange={(event) => {
              const time = event.currentTarget.valueAsNumber;
              if (dragging.current) setDraftPosition(time);
              else seek(time);
            }}
            onPointerUp={(event) => {
              if (!dragging.current) return;
              dragging.current = false;
              setDraftPosition(null);
              seek(event.currentTarget.valueAsNumber);
            }}
            onPointerCancel={() => {
              dragging.current = false;
              setDraftPosition(null);
            }}
            className="h-5 min-w-0 flex-1 cursor-pointer accent-sky-400 disabled:cursor-default disabled:opacity-40"
          />
          <span className="shrink-0 font-mono text-[10px] tabular-nums text-slate-300">{formatTime(end)}</span>
          <button
            type="button"
            disabled={!replaying}
            aria-label={`Về trực tiếp ${label}`}
            onClick={returnLive}
            className="inline-flex shrink-0 items-center gap-1 rounded-md bg-slate-800 px-1.5 py-1 text-[10px] font-bold text-white hover:bg-slate-700 disabled:bg-emerald-950 disabled:text-emerald-300"
          >
            <Radio className="size-3" aria-hidden="true" />
            Trực tiếp
          </button>
        </div>
        {(playbackError || replayError) && <p role="status" className="text-[10px] text-amber-300">{playbackError || replayError}</p>}
        {replaying && !videoStarted && !playbackError && <p role="status" className="text-[10px] text-sky-200">Đang tải video tua lại…</p>}
        {children}
      </div>
    </>
  );
}
