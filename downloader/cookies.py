"""Optional browser cookies for yt-dlp, with friendly configuration errors.

Cookies are only used when the user explicitly selects a browser or provides a
cookies.txt path in Settings. They are never enabled by default and no cookie
values are ever written to logs or error details.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from config import COOKIE_BROWSER_LABELS
from core.cookies import detect_browser_cookies
from downloader.errors import AppError

_SENSITIVE_MARKERS = (
    "cookie",
    "set-cookie",
    "authorization",
    "bearer ",
    "password",
    "passwd",
    "sessionid",
    "session_id",
    "oauth",
)


def redact_log_line(message: str) -> str:
    """Hide any log line that could contain cookie or authentication data."""
    text = str(message or "")
    lowered = text.lower()
    if any(marker in lowered for marker in _SENSITIVE_MARKERS):
        return "[cookie/authentication output redacted]"
    return text


def cookie_options(settings: dict) -> dict[str, Any]:
    """Build yt-dlp cookie options from Settings.

    Raises AppError with a clear, actionable message when the selected browser
    has no detectable cookie database, or when cookies.txt is missing.
    """
    opts: dict[str, Any] = {}
    browser = str(settings.get("cookies_browser") or "none").strip().lower()
    cookies_file = str(settings.get("cookies_file") or "").strip()

    if browser and browser != "none":
        status = detect_browser_cookies(browser)
        if not status.get("available"):
            label = COOKIE_BROWSER_LABELS.get(browser, browser.title())
            checked = ", ".join(status.get("checked") or []) or "the usual browser folders"
            raise AppError(
                f"{label} cookies were not found.",
                "cookies_unavailable",
                (
                    f"Sign in to {label} once, then retry. If {label} is installed in a "
                    "different location, provide a cookies.txt file in Settings. You can "
                    "also choose 'No browser cookies'."
                ),
                f"Checked: {checked}. {status.get('error') or ''}".strip(),
            )
        # yt-dlp accepts an absolute profile directory here. This is what makes
        # Snap and Flatpak installations work without hardcoded paths.
        opts["cookiesfrombrowser"] = (browser, status["profile_dir"])

    if cookies_file:
        path = Path(cookies_file).expanduser()
        if not path.is_file():
            raise AppError(
                "The cookies.txt file was not found.",
                "cookies_file_missing",
                "Set a valid cookies.txt path in Settings, or clear that field.",
                "The configured path does not point to an existing file.",
            )
        opts["cookiefile"] = str(path)

    return opts
