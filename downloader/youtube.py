"""yt-dlp Python API wrapper: download, retry, merge, verify and move."""
from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

from config import DEFAULT_FILENAME_TEMPLATE
from core.security import render_filename_template, sanitize_filename
from core.system import find_executable
from downloader import merger
from downloader.cleanup import prepare_temp_dir, remove_temp_dir
from downloader.cookies import cookie_options, redact_log_line
from downloader.errors import AppError, DownloadCancelled, map_exception
from downloader.formats import build_plan, mp4_postprocess, summarize_format
from downloader.js_runtime import js_options
from downloader.progress import EventBus, ProgressTracker, Task

# Alternate YouTube player clients used on retries after a 403.
RETRY_CLIENTS = [None, ["web_safari"], ["android", "web"]]


class _YdlLogger:
    """Collect yt-dlp output for technical details, with secrets redacted."""

    def __init__(self):
        self.messages: list[str] = []

    def _append(self, msg) -> None:
        if not msg:
            return
        text = redact_log_line(str(msg))
        if text and (not self.messages or self.messages[-1] != text):
            self.messages.append(text)

    def debug(self, msg):
        if msg and not str(msg).startswith("[debug]"):
            self._append(msg)

    def info(self, msg):
        self._append(msg)

    def warning(self, msg):
        self._append(msg)

    def error(self, msg):
        self._append(msg)

    def tail(self, limit: int = 25) -> str:
        return "\n".join(self.messages[-limit:])


def _emit(bus: EventBus, task: Task, force: bool = True) -> None:
    bus.publish(task.id, {"type": "progress", **task.snapshot()})


def _ffmpeg_location() -> str | None:
    path = find_executable("ffmpeg")
    return str(Path(path).parent) if path else None


def _is_forbidden(exc: BaseException) -> bool:
    text = str(exc).lower()
    return "403" in text or "forbidden" in text


def _is_format_unavailable(exc: BaseException) -> bool:
    text = str(exc).lower()
    return "requested format is not available" in text or "no video formats found" in text


def _format_error_details(exc: AppError, logger: _YdlLogger) -> AppError:
    """Attach recent yt-dlp output without exposing cookie/auth values."""
    if logger.messages:
        extra = "Recent yt-dlp output:\n" + logger.tail()
        exc.details = f"{exc.details}\n\n{extra}".strip() if exc.details else extra
    return exc


def _plan_selectors(plan: dict) -> list[str]:
    selectors = plan.get("format_selectors")
    if isinstance(selectors, list) and selectors:
        return [str(selector) for selector in selectors if selector]
    selector = plan.get("format_selector")
    return [str(selector)] if selector else ["bv*+ba/b"]


def _apply_actual_formats(plan: dict, info: dict) -> None:
    """Refine the plan with the formats yt-dlp actually downloaded."""
    requested = info.get("requested_formats")
    selected = requested if isinstance(requested, list) and requested else [info]
    for fmt in selected:
        if not isinstance(fmt, dict):
            continue
        vcodec = str(fmt.get("vcodec") or "none").lower()
        acodec = str(fmt.get("acodec") or "none").lower()
        if vcodec != "none" and fmt.get("height"):
            plan["video_format"] = summarize_format(fmt)
            plan["actual_height"] = int(fmt.get("height") or 0) or plan.get("actual_height")
            if acodec != "none":
                plan["combined"] = True
                plan["audio_format"] = None
        elif acodec != "none":
            plan["audio_format"] = summarize_format(fmt)
            plan["combined"] = False

    # A download-time fallback may have selected different codecs than the
    # preview. Recompute the MP4 conversion policy from what was actually used
    # so an AV1/VP9 fallback is never blindly stream-copied into MP4.
    if plan.get("mode") == "mp4" and plan.get("video_format"):
        postprocess, _strict = mp4_postprocess(plan["video_format"], plan.get("audio_format"))
        plan["postprocess"] = postprocess
        plan["reencode"] = postprocess != "none"
        plan["merge_output_format"] = "mp4" if postprocess == "none" else "mkv"


def build_ydl_options(
    task: Task,
    settings: dict,
    temp_dir: Path,
    tracker: ProgressTracker,
    logger: _YdlLogger,
    client_index: int = 0,
    selector_index: int = 0,
) -> dict:
    plan = task.plan
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "ignoreerrors": False,
        "no_color": True,
        "socket_timeout": 30,
        "retries": 5,
        "fragment_retries": 10,
        "extractor_retries": 3,
        "concurrent_fragment_downloads": 4,
        "windowsfilenames": True,
        "continuedl": False,  # never blindly resume signed, expiring URLs
        "noprogress": True,
        "outtmpl": str(temp_dir / "%(title)s [%(id)s].%(ext)s"),
        "progress_hooks": [tracker.hook],
        "postprocessor_hooks": [_postprocessor_hook(task, tracker)],
        "logger": logger,
    }
    ffmpeg_dir = _ffmpeg_location()
    if ffmpeg_dir:
        opts["ffmpeg_location"] = ffmpeg_dir
    opts.update(cookie_options(settings))
    opts.update(js_options(settings))

    client = RETRY_CLIENTS[client_index] if 0 <= client_index < len(RETRY_CLIENTS) else None
    if client:
        opts["extractor_args"] = {"youtube": {"player_client": client}}

    selectors = _plan_selectors(plan)
    selector = selectors[min(max(0, selector_index), len(selectors) - 1)]

    if plan.get("download_type") == "video":
        opts["format"] = selector
        opts["merge_output_format"] = plan.get("merge_output_format") or (
            "mp4"
            if plan.get("mode") == "mp4" and plan.get("postprocess", "none") == "none"
            else "mkv"
        )
    else:
        opts["format"] = selector
        codec = plan["download_type"]  # mp3 or m4a
        quality = plan.get("audio_bitrate") or "0"
        opts["postprocessors"] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": codec,
                "preferredquality": quality,
            }
        ]

    if settings.get("embed_metadata"):
        opts.setdefault("postprocessors", []).append({"key": "FFmpegMetadata", "add_metadata": True})
    if settings.get("embed_thumbnail"):
        opts["writethumbnail"] = True
        opts.setdefault("postprocessors", []).append({"key": "EmbedThumbnail"})
    if settings.get("write_subs"):
        langs = [s.strip() for s in str(settings.get("sub_langs") or "en").split(",") if s.strip()]
        opts.update(
            {
                "writesubtitles": True,
                "writeautomaticsub": True,
                "subtitleslangs": langs or ["en"],
                "subtitlesformat": "srt/best",
                "embedsubtitles": True,
            }
        )
    return opts


def _postprocessor_hook(task: Task, tracker: ProgressTracker):
    def hook(d: dict) -> None:
        if task.cancel_event.is_set():
            raise DownloadCancelled("Cancelled by user")
        name = str(d.get("postprocessor") or "")
        status = d.get("status")
        if status == "started":
            if "Merger" in name or "VideoConvertor" in name:
                task.set_phase("Merging", "Merging video and audio…")
            elif "ExtractAudio" in name:
                task.set_phase("Merging", "Extracting audio…")
            elif "Metadata" in name or "Thumbnail" in name or "Subtitles" in name:
                task.set_phase("Merging", f"Post-processing ({name})…")
            tracker._emit(time.time(), force=True)
        elif status == "finished":
            tracker._emit(time.time(), force=True)

    return hook


def _final_filename(settings: dict, info: dict, actual_ext: str, plan: dict) -> str:
    template = settings.get("filename_template") or DEFAULT_FILENAME_TEMPLATE
    values = {
        "title": info.get("title") or "video",
        "id": info.get("id") or "unknown",
        "uploader": info.get("uploader") or info.get("channel") or "",
        "upload_date": info.get("upload_date") or "",
        "resolution": f"{plan.get('actual_height')}p" if plan.get("actual_height") else "",
        "ext": actual_ext.lstrip("."),
        "duration": str(info.get("duration") or ""),
        "channel": info.get("channel") or "",
    }
    name = render_filename_template(template, values, fallback=f"{values['title']}.{actual_ext}")
    if not name.lower().endswith("." + actual_ext.lstrip(".")):
        name = f"{name}.{actual_ext.lstrip('.')}"
    return sanitize_filename(name)


def perform_download(
    task: Task,
    settings: dict,
    bus: EventBus,
    dest_dir: Path,
    overwrite_policy: str = "fail",
) -> dict:
    """Run a full download pipeline. Mutates and returns task state info."""
    import yt_dlp

    plan = task.plan or build_plan(
        {},
        settings.get("download_type", "video"),
        settings.get("quality", "best"),
        settings.get("video_mode", "best"),
        settings.get("audio_quality", "best"),
    )
    tracker = ProgressTracker(task, bus, plan)
    logger = _YdlLogger()

    task.update(status="running", started_at=time.time(), error=None)
    task.set_phase("Extracting info", "Reading video information…")
    _emit(bus, task)

    info: dict | None = None
    last_error: BaseException | None = None
    selectors = _plan_selectors(plan)
    selector_index = 0
    client_index = 0
    attempts = 0
    max_attempts = max(6, len(selectors) + len(RETRY_CLIENTS))

    while attempts < max_attempts:
        attempts += 1
        temp_dir = prepare_temp_dir(task.id)
        task.update(temp_dir=str(temp_dir))
        try:
            opts = build_ydl_options(
                task,
                settings,
                temp_dir,
                tracker,
                logger,
                client_index=client_index,
                selector_index=selector_index,
            )
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(task.url, download=True)
            break
        except Exception as exc:  # noqa: BLE001 - mapped below
            last_error = exc
            if task.cancel_event.is_set() or isinstance(exc, DownloadCancelled):
                remove_temp_dir(task.id)
                raise DownloadCancelled("Cancelled by user")
            if isinstance(exc, AppError):
                # Configuration errors (for example missing browser cookies)
                # already have a friendly message; do not remap them.
                raise
            if _is_format_unavailable(exc) and selector_index < len(selectors) - 1:
                # The selected resolution/codec combination is not available.
                # Throw away partial data and try the next, more permissive
                # selector instead of failing the whole download.
                selector_index += 1
                remove_temp_dir(task.id)
                task.set_phase(
                    "Extracting info",
                    "Selected format is unavailable. Trying the next best format…",
                )
                _emit(bus, task)
                continue
            if _is_forbidden(exc) and client_index < len(RETRY_CLIENTS) - 1:
                # Stale signed URL: throw away partial data and re-extract fresh URLs.
                client_index += 1
                remove_temp_dir(task.id)
                task.set_phase("Extracting info", "Download link expired. Refreshing and retrying…")
                _emit(bus, task)
                time.sleep(2 * client_index)
                continue
            raise _format_error_details(map_exception(exc), logger)

    if not isinstance(info, dict):
        raise _format_error_details(
            map_exception(last_error or "No video information returned."),
            logger,
        )

    if info.get("_type") == "playlist" or info.get("entries"):
        raise AppError("Playlists are not supported.", "playlist", "Paste a single video link.")
    if info.get("is_live"):
        raise AppError("Live streams are not supported.", "live_stream")

    task.update(title=info.get("title") or "", video_id=info.get("id") or task.video_id)
    _apply_actual_formats(plan, info)

    temp_dir = task.temp_dir and Path(task.temp_dir) or prepare_temp_dir(task.id)
    output = merger.find_output_file(temp_dir)
    if not output:
        raise AppError(
            "yt-dlp finished but produced no usable media file.",
            "no_output",
            "The temp folder was kept for inspection. Update yt-dlp and try again.",
            logger.tail(),
        )

    # MP4 compatibility step. Remux when the codecs are already compatible,
    # convert only the audio when possible, and transcode only as a last resort.
    postprocess = str(plan.get("postprocess") or ("transcode" if plan.get("reencode") else "none"))
    if postprocess == "none" and plan.get("container") == "mp4" and output.suffix.lower() != ".mp4":
        postprocess = "copy"
    if postprocess != "none":
        if postprocess == "copy":
            phase, label = "Remuxing", "Remuxing to MP4…"
        elif postprocess == "audio":
            phase, label = "Re-encoding", "Re-encoding audio to AAC…"
        else:
            phase, label = "Re-encoding", "Re-encoding to H.264/AAC (this can take a while)…"
        task.set_phase(phase, label, percent=85)
        _emit(bus, task)
        target = temp_dir / (output.stem + " [mp4].mp4")
        tracker_cb = _reencode_progress(task, bus, phase=phase, label=label)
        merger.convert_to_mp4(
            output,
            target,
            postprocess,
            info.get("duration"),
            progress_cb=tracker_cb,
            cancel_event=task.cancel_event,
            audio_bitrate=(
                "256k" if settings.get("audio_quality") == "high" else
                "160k" if settings.get("audio_quality") == "medium" else
                "128k" if settings.get("audio_quality") == "low" else "192k"
            ),
        )
        try:
            output.unlink()
        except OSError:
            pass
        output = target

    # Verify with FFprobe before anything leaves the temp folder.
    task.set_phase("Verifying", "Verifying the final file with FFprobe…", percent=92)
    _emit(bus, task)
    try:
        verification = merger.verify_media(output, plan.get("download_type", "video"), info.get("duration"))
    except AppError:
        task.update(temp_dir=str(temp_dir))
        raise

    if verification.get("height"):
        plan["actual_height"] = verification["height"]
    actual_ext = output.suffix.lower().lstrip(".")
    filename = _final_filename(settings, info, actual_ext, plan)
    task.update(output_filename=filename)
    task.set_phase("Moving file", "Moving the file to your folder…", percent=96)
    _emit(bus, task)

    try:
        final_path = merger.move_to_destination(output, dest_dir, filename, policy=overwrite_policy)
    except FileExistsError:
        task.update(temp_dir=str(temp_dir))
        raise AppError(
            "A file with that name already exists.",
            "file_exists",
            "Choose Overwrite, Keep both, or Cancel.",
            filename,
            http_status=409,
        )

    task.set_phase("Cleaning up", "Removing temporary files…", percent=99)
    _emit(bus, task)
    remove_temp_dir(task.id)  # success always cleans up
    task.update(temp_dir=None)

    task.update(
        status="completed",
        phase="Completed",
        percent=100.0,
        output_path=str(final_path),
        speed=None,
        eta=0,
        message="",
        finished_at=time.time(),
    )
    _emit(bus, task)

    return {
        "output_path": str(final_path),
        "filename": final_path.name,
        "size": verification["size"],
        "duration": verification["duration"],
        "width": verification["width"],
        "height": verification["height"],
        "video_codec": verification["video_codec"],
        "audio_codec": verification["audio_codec"],
        "container": actual_ext,
        "title": info.get("title") or "",
        "video_id": info.get("id") or task.video_id,
        "upload_date": info.get("upload_date") or "",
        "uploader": info.get("uploader") or info.get("channel") or "",
    }


def _reencode_progress(
    task: Task,
    bus: EventBus,
    *,
    phase: str = "Re-encoding",
    label: str = "Re-encoding…",
):
    last = [0.0]

    def cb(percent: float) -> None:
        now = time.time()
        if now - last[0] < 0.25 and percent < 100:
            return
        last[0] = now
        overall = 85 + (percent / 100.0) * 7
        task.update(phase=phase, percent=round(overall, 2), message=f"{label} {percent:.0f}%")
        _emit(bus, task)

    return cb


def retry_move(task: Task, dest_dir: Path, overwrite_policy: str) -> Path:
    """Retry moving an already-verified temp file (used by the conflict/retry flow)."""
    if not task.temp_dir:
        raise AppError("No temporary files are available to retry.", "no_temp")
    temp_dir = Path(task.temp_dir)
    output = merger.find_output_file(temp_dir)
    if not output:
        raise AppError("No temporary output file was found.", "no_temp")
    filename = task.output_filename or _final_filename(
        {}, {"title": task.title, "id": task.video_id}, output.suffix.lstrip("."), task.plan or {}
    )
    return merger.move_to_destination(output, dest_dir, filename, policy=overwrite_policy)
