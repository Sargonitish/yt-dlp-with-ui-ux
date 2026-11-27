"""Friendly error mapping for yt-dlp, FFmpeg and system failures."""
from __future__ import annotations

from typing import Any


class DownloadCancelled(Exception):
    """Raised from a progress hook to abort a download."""


class AppError(Exception):
    """A user-facing error with a friendly message and a hint."""

    def __init__(
        self,
        message: str,
        code: str = "error",
        hint: str = "",
        details: str = "",
        http_status: int = 400,
    ):
        super().__init__(message)
        self.message = message
        self.code = code
        self.hint = hint
        self.details = details
        self.http_status = http_status

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "hint": self.hint,
            "details": self.details,
        }


UPDATE_HINT = "YouTube may have changed. Update yt-dlp in Settings and try again."


def _text(exc: BaseException | str) -> str:
    return str(exc) if not isinstance(exc, BaseException) else f"{type(exc).__name__}: {exc}"


def map_exception(exc: BaseException | str, *, context: str = "") -> AppError:
    """Map an exception (or error string) to a friendly AppError."""
    raw = _text(exc)
    low = raw.lower()

    if isinstance(exc, DownloadCancelled) or "downloadcancelled" in low:
        return AppError("Download cancelled.", "cancelled", "The task was stopped.", raw)

    if any(
        marker in low
        for marker in (
            "cookies database",
            "cookiesfrombrowser",
            "cookiefile",
            "cookie file",
            "could not copy chrome cookie database",
            "failed to decrypt cookies",
        )
    ):
        return AppError(
            "Browser cookies could not be read.",
            "cookies_unavailable",
            "In Settings choose the browser you use and sign in to it, or provide a cookies.txt file. You can also choose 'No browser cookies'.",
            raw,
        )

    if "sign in to confirm" in low or "not a bot" in low:
        return AppError(
            "YouTube asked for a sign-in check.",
            "bot_check",
            "In Settings, enable 'Use cookies from browser' for a browser where you are signed in, then retry. Only use content you are allowed to access.",
            raw,
        )

    if "403" in low or "forbidden" in low:
        return AppError(
            "The download link expired or was rejected (HTTP 403).",
            "http_403",
            UPDATE_HINT,
            raw,
        )

    if "429" in low or "too many requests" in low:
        return AppError(
            "YouTube is rate-limiting this computer (HTTP 429).",
            "http_429",
            "Wait a few minutes, reduce simultaneous downloads, then try again.",
            raw,
        )

    if "private video" in low or "this video is private" in low:
        return AppError(
            "This video is private.",
            "private_video",
            "Only the owner can download a private video. Use content you are authorized to download.",
            raw,
        )

    if "members-only" in low or "members only" in low or "join this channel" in low:
        return AppError(
            "This video is members-only.",
            "members_only",
            "Sign in with cookies from a browser that has access, if you are entitled to view it.",
            raw,
        )

    if "age-restricted" in low or "age restricted" in low or "confirm your age" in low:
        return AppError(
            "This video is age-restricted.",
            "age_restricted",
            "Enable cookies from a signed-in browser in Settings if you are allowed to view it.",
            raw,
        )

    if "removed by the uploader" in low or "video unavailable" in low or "has been removed" in low:
        return AppError(
            "This video is unavailable.",
            "unavailable",
            "It may have been removed or made private.",
            raw,
        )

    if "not available in your country" in low or "blocked it in your country" in low or "region" in low:
        return AppError(
            "This video is not available in your region.",
            "region_blocked",
            "The app does not bypass regional restrictions.",
            raw,
        )

    if "is live" in low or "live event" in low or "premieres in" in low or "upcoming" in low:
        return AppError(
            "Live and upcoming streams are not supported.",
            "live_stream",
            "Wait until the stream has finished and is available as a normal video.",
            raw,
        )

    if "playlist" in low and ("not supported" in low or "noplaylist" in low or context == "metadata"):
        return AppError(
            "Playlists are not supported.",
            "playlist",
            "Paste a link to a single video. Playlist support may come later.",
            raw,
        )

    if "unsupported url" in low or "is not a valid url" in low:
        return AppError(
            "That URL is not supported.",
            "unsupported_url",
            "Paste a single YouTube video link.",
            raw,
        )

    if "requested format is not available" in low:
        return AppError(
            "The selected format is not available for this video.",
            "format_unavailable",
            "Choose Best Available or a lower resolution. The app will also retry with fallback formats.",
            raw,
        )

    if "no video formats found" in low or "only images are available" in low:
        return AppError(
            "YouTube did not provide downloadable formats.",
            "no_formats",
            (
                "Install Deno or Node, update yt-dlp in Settings, and retry. "
                "Some videos also require the yt-dlp-ejs solver package."
            ),
            raw,
        )

    if any(
        marker in low
        for marker in (
            "n challenge",
            "sabr-only",
            "remote components",
            "javascript runtime",
            "challenge solver",
        )
    ):
        return AppError(
            "YouTube's JavaScript challenge could not be solved.",
            "js_challenge",
            (
                "Install Deno or Node, then retry. The app includes the yt-dlp-ejs "
                "solver package; if it is missing, reinstall requirements.txt."
            ),
            raw,
        )

    if "unable to extract" in low or "extractor" in low:
        return AppError(
            "Could not read this video's formats.",
            "extractor_changed",
            UPDATE_HINT,
            raw,
        )

    if "ffmpeg" in low and ("not found" in low or "not installed" in low):
        return AppError(
            "FFmpeg is missing.",
            "ffmpeg_missing",
            "Install FFmpeg, then restart the app. See the README for your OS.",
            raw,
        )

    if "ffprobe" in low and ("not found" in low or "not installed" in low):
        return AppError(
            "FFprobe is missing.",
            "ffprobe_missing",
            "Install FFmpeg (which includes FFprobe), then restart the app.",
            raw,
        )

    if "no space left" in low or "disk full" in low:
        return AppError(
            "The disk is full.",
            "disk_full",
            "Free up space, choose another folder, then try again.",
            raw,
        )

    if "timed out" in low or "timeout" in low:
        return AppError(
            "The connection timed out.",
            "timeout",
            "Check your internet connection and try again.",
            raw,
        )

    if "connection" in low or "network" in low or "getaddrinfo" in low or "temporary failure" in low:
        return AppError(
            "A network error interrupted the download.",
            "network",
            "Check your connection and try again. Partial files are cleaned up automatically.",
            raw,
        )

    if "remux" in low or "mp4 conversion" in low:
        return AppError(
            "Could not remux the downloaded streams into MP4.",
            "remux_failed",
            "The source streams were kept in the temp folder. Try 'Retry merge' or clean up.",
            raw,
        )

    if "merge" in low or "postprocessing" in low or "post-processing" in low:
        return AppError(
            "Merging the video and audio failed.",
            "merge_failed",
            "The downloaded streams were kept in the temp folder. Try 'Retry merge' or clean up.",
            raw,
        )

    if "verification" in low or "ffprobe verification" in low:
        return AppError(
            "The downloaded file failed verification.",
            "verification_failed",
            "The streams were kept in the temp folder. Try 'Retry merge' or clean up.",
            raw,
        )

    return AppError(
        "The download failed.",
        "download_failed",
        "Open 'technical details' below. If this keeps happening, update yt-dlp in Settings.",
        raw,
    )
