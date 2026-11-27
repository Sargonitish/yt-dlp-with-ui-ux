"""Metadata extraction without downloading."""
from __future__ import annotations

import threading
import time
from typing import Any

from config import METADATA_CACHE_TTL_SECONDS
from downloader.cookies import cookie_options, redact_log_line
from downloader.errors import AppError, map_exception
from downloader.formats import format_diagnostics, has_downloadable_media, summarize_info
from downloader.js_runtime import js_options

_cache: dict[str, tuple[float, dict]] = {}
_cache_lock = threading.RLock()


def base_ydl_options(settings: dict | None = None, *, logger=None) -> dict:
    settings = settings or {}
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "socket_timeout": 30,
        "retries": 5,
        "fragment_retries": 10,
        "extractor_retries": 3,
        "skip_download": True,
        "nocheckcertificate": False,
        "ignoreerrors": False,
        "no_color": True,
        "windowsfilenames": True,
        "concurrent_fragment_downloads": 4,
    }
    if logger is not None:
        opts["logger"] = logger
    opts.update(cookie_options(settings))
    opts.update(js_options(settings))
    return opts


class _Logger:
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


def extract_info(url: str, settings: dict | None = None, *, use_cache: bool = True) -> dict:
    """Extract full video metadata. Raises AppError with a friendly message."""
    import yt_dlp

    cache_key = url
    if use_cache:
        with _cache_lock:
            cached = _cache.get(cache_key)
            if cached and time.time() - cached[0] < METADATA_CACHE_TTL_SECONDS:
                return cached[1]

    logger = _Logger()
    opts = base_ydl_options(settings, logger=logger)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:
        mapped = map_exception(exc, context="metadata")
        if logger.messages:
            extra = "Recent yt-dlp output:\n" + "\n".join(logger.messages[-20:])
            mapped.details = f"{mapped.details}\n\n{extra}".strip() if mapped.details else extra
        raise mapped

    if not isinstance(info, dict):
        raise AppError("Could not read video information.", "metadata_failed")
    if info.get("_type") == "playlist" or info.get("entries"):
        raise AppError(
            "Playlists are not supported.",
            "playlist",
            "Paste a link to a single video.",
        )
    if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming"):
        raise AppError(
            "Live and upcoming streams are not supported.",
            "live_stream",
            "Wait until the stream has finished.",
        )
    if not info.get("formats") or not has_downloadable_media(info):
        details = format_diagnostics(info, settings, logger.messages[-20:])
        raise AppError(
            "YouTube did not provide downloadable formats for this video.",
            "no_formats",
            (
                "Update yt-dlp in Settings and make sure Deno or Node is installed. "
                "The app also needs the yt-dlp-ejs solver package for some videos."
            ),
            details,
        )

    with _cache_lock:
        _cache[cache_key] = (time.time(), info)
    return info


def get_summary(url: str, settings: dict | None = None, *, use_cache: bool = True) -> dict:
    info = extract_info(url, settings, use_cache=use_cache)
    summary = summarize_info(info)
    summary["cached"] = use_cache
    return summary


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()
