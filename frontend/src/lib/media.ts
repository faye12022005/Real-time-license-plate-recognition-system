import { BACKEND_ORIGIN } from "@/lib/endpoints";

/**
 * Backend trả URL media dạng tương đối (`/static/captures/...`).
 * Trình duyệt đang chạy ở origin của Next.js nên phải trỏ về origin FastAPI,
 * nếu không ảnh crop/video sẽ bị 404.
 */
export function resolveMediaUrl(url?: string | null): string {
  if (!url) return "";

  if (/^(https?:|data:|blob:)/i.test(url)) {
    return url;
  }

  return `${BACKEND_ORIGIN}${url.startsWith("/") ? "" : "/"}${url}`;
}

export function seekToPlate(
  video: HTMLVideoElement,
  ptsMs: number,
  captureDurationSeconds?: number | null,
): void {
  if (video.readyState === 0) return;
  let seconds = (ptsMs || 0) / 1000;
  const hasDuration = Number.isFinite(video.duration);
  if (hasDuration && captureDurationSeconds && captureDurationSeconds > 0) {
    seconds *= video.duration / captureDurationSeconds;
  }
  const target = Math.max(0, seconds - 1);
  video.currentTime = hasDuration
    ? Math.min(target, Math.max(0, video.duration - 0.1))
    : target;
}
