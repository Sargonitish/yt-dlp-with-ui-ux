"""FFprobe verification, optional re-encode, and safe final file moves."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Callable

from config import FFPROBE
from downloader.errors import AppError, DownloadCancelled
from core.system import find_executable

MEDIA_EXTS = {
    ".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4a", ".mp3", ".opus", ".ogg", ".flac", ".wav", ".aac",
}
IGNORED_SUFFIXES = {".part", ".ytdl", ".temp", ".tmp", ".jpg", ".jpeg", ".png", ".webp", ".vtt", ".srt", ".ass", ".json"}


def ffprobe_path() -> str:
    path = find_executable(FFPROBE)
    if not path:
        raise AppError("FFprobe is not installed.", "ffprobe_missing", "Install FFmpeg and restart the app.")
    return path


def ffmpeg_path() -> str:
    path = find_executable("ffmpeg")
    if not path:
        raise AppError("FFmpeg is not installed.", "ffmpeg_missing", "Install FFmpeg and restart the app.")
    return path


def probe_media(path: Path) -> dict:
    cmd = [
        ffprobe_path(),
        "-v", "error",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise AppError("FFprobe could not inspect the file.", "ffprobe_failed", str(exc), str(exc))
    if proc.returncode != 0:
        raise AppError(
            "FFprobe could not read the downloaded file.",
            "ffprobe_failed",
            "The file may be corrupt. Try downloading again.",
            (proc.stderr or "").strip(),
        )
    try:
        return json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        raise AppError("FFprobe returned unreadable data.", "ffprobe_failed")


def _duration_of(probe: dict) -> float | None:
    try:
        value = probe.get("format", {}).get("duration")
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def verify_media(path: Path, download_type: str, expected_duration: float | None = None) -> dict:
    """Verify a final file. Raises AppError on failure; returns a summary on success."""
    if not path.exists() or not path.is_file():
        raise AppError("The output file is missing.", "verification_failed", "The file was not created.")
    size = path.stat().st_size
    if size <= 0:
        raise AppError("The output file is empty.", "verification_failed", "Download again.")

    probe = probe_media(path)
    streams = probe.get("streams") or []
    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]

    if download_type == "video":
        if not video_streams:
            raise AppError("Verification failed: no video stream in the output.", "verification_failed")
        if not audio_streams:
            raise AppError("Verification failed: no audio stream in the output.", "verification_failed")
    else:
        if not audio_streams:
            raise AppError("Verification failed: no audio stream in the output.", "verification_failed")

    duration = _duration_of(probe)
    if expected_duration and duration:
        tolerance = max(5.0, float(expected_duration) * 0.02)
        if abs(duration - float(expected_duration)) > tolerance:
            raise AppError(
                "Verification failed: the output duration does not match the video.",
                "verification_failed",
                f"Expected about {float(expected_duration):.0f}s, got {duration:.0f}s.",
            )

    video = video_streams[0] if video_streams else {}
    audio = audio_streams[0] if audio_streams else {}
    return {
        "size": size,
        "duration": duration,
        "width": video.get("width"),
        "height": video.get("height"),
        "video_codec": video.get("codec_name"),
        "audio_codec": audio.get("codec_name"),
        "container": (probe.get("format", {}).get("format_name") or "").split(",")[0],
        "bit_rate": probe.get("format", {}).get("bit_rate"),
    }


def convert_to_mp4(
    src: Path,
    dst: Path,
    mode: str = "transcode",
    duration: float | None = None,
    progress_cb: Callable[[float], None] | None = None,
    cancel_event=None,
    audio_bitrate: str = "192k",
) -> None:
    """Convert a downloaded file to MP4, copying streams whenever possible.

    mode:
      ``copy``      - remux without re-encoding (codecs already MP4-safe)
      ``audio``     - copy video, convert only audio to AAC
      ``transcode`` - full H.264/AAC re-encode
    """
    if mode not in ("copy", "audio", "transcode"):
        raise AppError("Unknown MP4 conversion mode.", "invalid_mode")

    cmd = [
        ffmpeg_path(),
        "-hide_banner",
        "-nostdin",
        "-y",
        "-i", str(src),
    ]
    if mode == "copy":
        cmd += ["-c", "copy"]
    elif mode == "audio":
        cmd += ["-c:v", "copy", "-c:a", "aac", "-b:a", audio_bitrate]
    else:
        cmd += [
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "20",
            "-c:a", "aac",
            "-b:a", audio_bitrate,
        ]
    cmd += [
        "-movflags", "+faststart",
        "-progress", "pipe:1",
        "-nostats",
        str(dst),
    ]
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
    except OSError as exc:
        raise AppError("Could not start FFmpeg.", "ffmpeg_failed", str(exc), str(exc))

    assert proc.stdout is not None
    last_pct = -1.0
    try:
        for line in proc.stdout:
            if cancel_event is not None and cancel_event.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise DownloadCancelled("Cancelled during MP4 conversion")
            line = line.strip()
            if line.startswith("out_time_ms=") or line.startswith("out_time_us="):
                try:
                    micros = int(line.split("=", 1)[1])
                except ValueError:
                    continue
                if duration and duration > 0:
                    pct = min(100.0, (micros / 1_000_000.0) / duration * 100.0)
                    if pct - last_pct >= 0.5:
                        last_pct = pct
                        if progress_cb:
                            progress_cb(pct)
            elif line.startswith("progress=end"):
                if progress_cb:
                    progress_cb(100.0)
        returncode = proc.wait(timeout=30)
    except Exception:
        if proc.poll() is None:
            proc.kill()
        raise

    if returncode != 0:
        stderr = (proc.stderr.read() if proc.stderr else "") or ""
        code = "remux_failed" if mode == "copy" else "reencode_failed"
        message = "Remuxing to MP4 failed." if mode == "copy" else "MP4 conversion failed."
        raise AppError(
            message,
            code,
            "The source streams are kept in the temp folder.",
            stderr.strip()[-4000:],
        )
    if not dst.exists() or dst.stat().st_size == 0:
        code = "remux_failed" if mode == "copy" else "reencode_failed"
        raise AppError("MP4 conversion produced an empty file.", code)


def reencode_to_mp4(
    src: Path,
    dst: Path,
    duration: float | None,
    progress_cb: Callable[[float], None] | None = None,
    cancel_event=None,
    audio_bitrate: str = "192k",
) -> None:
    """Backwards-compatible full H.264/AAC transcode helper."""
    convert_to_mp4(
        src,
        dst,
        "transcode",
        duration,
        progress_cb=progress_cb,
        cancel_event=cancel_event,
        audio_bitrate=audio_bitrate,
    )


def find_output_file(temp_dir: Path) -> Path | None:
    """Pick the largest completed media file produced in a temp directory."""
    best: Path | None = None
    best_size = 0
    for path in temp_dir.rglob("*"):
        if not path.is_file():
            continue
        if path.suffix.lower() in IGNORED_SUFFIXES:
            continue
        if any(path.name.endswith(s) for s in (".part", ".ytdl", ".temp")):
            continue
        if path.suffix.lower() not in MEDIA_EXTS:
            continue
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if size > best_size:
            best, best_size = path, size
    return best


def unique_filename(directory: Path, filename: str) -> Path:
    candidate = directory / filename
    if not candidate.exists():
        return candidate
    stem = Path(filename).stem
    suffix = Path(filename).suffix
    for index in range(1, 1000):
        candidate = directory / f"{stem} ({index}){suffix}"
        if not candidate.exists():
            return candidate
    raise AppError("Could not find a free filename.", "filename_conflict")


def move_to_destination(
    src: Path,
    dest_dir: Path,
    filename: str,
    policy: str = "fail",
) -> Path:
    """Move a verified file into the destination folder.

    policy: "fail" raises FileExistsError, "overwrite" replaces, "rename" keeps both.
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / filename

    if target.exists():
        if policy == "overwrite":
            pass
        elif policy == "rename":
            target = unique_filename(dest_dir, filename)
        else:
            raise FileExistsError(filename)

    src_size = src.stat().st_size
    same_device = False
    try:
        same_device = os.stat(src).st_dev == os.stat(dest_dir).st_dev
    except OSError:
        same_device = False

    if same_device:
        if policy == "overwrite" and target.exists():
            os.replace(src, target)
        else:
            os.rename(src, target)
        if target.stat().st_size != src_size:
            raise AppError("File move verification failed.", "move_failed")
        return target

    # Cross-device: copy to a temp name, verify, then atomically replace.
    temp_target = dest_dir / f".{target.name}.{os.getpid()}.part"
    try:
        with open(src, "rb") as fsrc, open(temp_target, "wb") as fdst:
            shutil.copyfileobj(fsrc, fdst, length=1024 * 1024)
            fdst.flush()
            os.fsync(fdst.fileno())
        if temp_target.stat().st_size != src_size:
            raise AppError("File copy verification failed.", "move_failed")
        if policy == "overwrite" and target.exists():
            os.replace(temp_target, target)
        else:
            if target.exists():
                raise FileExistsError(filename)
            os.rename(temp_target, target)
    finally:
        if temp_target.exists():
            try:
                temp_target.unlink()
            except OSError:
                pass
    try:
        src.unlink()
    except OSError:
        pass
    return target
