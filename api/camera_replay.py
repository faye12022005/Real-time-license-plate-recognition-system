"""Encode seekable camera playback independently of the live MJPEG encoder."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np

from src.utils.logger import get_logger

LOGGER = get_logger(__name__)
REPLAY_FPS = 20
SEGMENT_SECONDS = 2
MAX_EDGE = 640
MIN_FREE_BYTES = 512 * 1024 * 1024


class CameraReplay:
    def __init__(self) -> None:
        self.directory: TemporaryDirectory | None = None
        self.error: str | None = None
        self._playlist_cache: tuple[int, float] = (0, 0.0)
        self._frame: np.ndarray | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def submit(self, frame: np.ndarray) -> None:
        if self._stop.is_set():
            return
        # The pipeline publishes a new annotated array for each captured frame.
        # Keeping only the latest reference prevents backpressure on recognition.
        self._frame = frame
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="camera-replay", daemon=True)
            self._thread.start()

    def file(self, name: str) -> Path | None:
        if self.directory is None or name not in {"index.m3u8", "stream.mp4"}:
            return None
        path = Path(self.directory.name) / name
        return path if path.is_file() else None

    @property
    def duration(self) -> float:
        path = self.file("index.m3u8")
        if path is None:
            return 0.0
        try:
            modified = path.stat().st_mtime_ns
            cached_modified, duration = self._playlist_cache
            if modified == cached_modified:
                return duration
            duration = sum(
                float(line[8:].split(",", 1)[0])
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.startswith("#EXTINF:")
            )
        except OSError:
            return self._playlist_cache[1]
        self._playlist_cache = (modified, duration)
        return duration

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def _run(self) -> None:
        process = None
        try:
            from imageio_ffmpeg import get_ffmpeg_exe

            self.directory = TemporaryDirectory(prefix="alpr-replay-")
            folder = self.directory.name
            if shutil.disk_usage(folder).free < MIN_FREE_BYTES:
                raise OSError("Not enough free disk space for camera playback")

            frame = self._frame
            if frame is None:
                return
            height, width = frame.shape[:2]
            scale = min(1, MAX_EDGE / max(width, height))
            size = (max(2, int(width * scale) // 2 * 2), max(2, int(height * scale) // 2 * 2))
            keyframes = REPLAY_FPS * SEGMENT_SECONDS
            process = subprocess.Popen(
                [
                    get_ffmpeg_exe(), "-nostdin", "-hide_banner", "-loglevel", "error",
                    "-f", "rawvideo", "-pixel_format", "bgr24", "-video_size",
                    f"{size[0]}x{size[1]}", "-framerate", str(REPLAY_FPS),
                    "-i", "pipe:0", "-an", "-c:v", "libx264", "-preset", "ultrafast",
                    "-tune", "zerolatency", "-threads", "1", "-pix_fmt", "yuv420p",
                    "-g", str(keyframes), "-keyint_min", str(keyframes), "-sc_threshold", "0",
                    "-crf", "24", "-maxrate", "650k", "-bufsize", "1300k",
                    "-f", "hls", "-hls_time", str(SEGMENT_SECONDS), "-hls_playlist_type", "event",
                    "-hls_segment_type", "fmp4", "-hls_flags", "single_file+independent_segments",
                    "-hls_segment_filename", "stream.mp4", "index.m3u8",
                ],
                cwd=folder,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            self._write_frames(process, size, folder)
        except Exception as exc:
            self.error = "Không thể tiếp tục lưu video tua lại. Kiểm tra FFmpeg và dung lượng ổ đĩa."
            LOGGER.warning("Camera playback encoder stopped: %s", exc)
        finally:
            if process is not None:
                try:
                    process.stdin.close()
                except OSError:
                    pass
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()

    def _write_frames(self, process: subprocess.Popen, size: tuple[int, int], folder: str) -> None:
        previous_frame = None
        data = b""
        started = time.monotonic()
        next_disk_check = started + 10
        written = 0
        while not self._stop.is_set():
            now = time.monotonic()
            if now >= next_disk_check:
                if shutil.disk_usage(folder).free < MIN_FREE_BYTES:
                    raise OSError("Not enough free disk space for camera playback")
                next_disk_check = now + 10
            frame = self._frame
            if frame is not previous_frame:
                if (frame.shape[1], frame.shape[0]) != size:
                    resized = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
                    data = resized.tobytes()
                else:
                    data = frame.tobytes()
                previous_frame = frame
            process.stdin.write(data)
            written += 1
            self._stop.wait(max(0, started + written / REPLAY_FPS - time.monotonic()))
