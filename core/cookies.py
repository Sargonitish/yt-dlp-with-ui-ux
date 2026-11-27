"""Locate browser cookie databases without hardcoding user paths.

Chromium is installed in several different ways on Linux, and each keeps its
profile data somewhere else:

- distribution package: ``~/.config/chromium``
- Snap:                 ``~/snap/chromium/common/chromium``
- Flatpak:              ``~/.var/app/org.chromium.Chromium/config/chromium``

yt-dlp accepts an absolute profile directory as the second element of
``cookiesfrombrowser``, so this module finds the profile that actually owns the
newest ``Cookies`` database and returns its directory.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

CHROMIUM_BROWSERS = ("chromium", "chrome")
FIREFOX_BROWSERS = ("firefox",)


def _home() -> Path:
    return Path.home()


def _config_home() -> Path:
    configured = os.environ.get("XDG_CONFIG_HOME")
    if configured:
        return Path(configured).expanduser()
    return _home() / ".config"


def _unique(paths: list[Path]) -> list[Path]:
    seen: set[str] = set()
    result: list[Path] = []
    for path in paths:
        key = str(path)
        if key not in seen:
            seen.add(key)
            result.append(path)
    return result


def browser_roots(browser: str) -> list[Path]:
    """Return the plausible user-data roots for a browser, most common first."""
    home = _home()
    config = _config_home()
    browser = (browser or "").strip().lower()

    if browser == "chromium":
        return _unique(
            [
                config / "chromium",
                home / "snap/chromium/common/chromium",
                home / ".var/app/org.chromium.Chromium/config/chromium",
            ]
        )
    if browser == "chrome":
        return _unique(
            [
                config / "google-chrome",
                home / "snap/google-chrome/common/google-chrome",
                home / "snap/google-chrome/common/.config/google-chrome",
                home / ".var/app/com.google.Chrome/config/google-chrome",
            ]
        )
    if browser == "firefox":
        return _unique(
            [
                home / ".mozilla/firefox",
                home / "snap/firefox/common/.mozilla/firefox",
                home / ".var/app/org.mozilla.firefox/.mozilla/firefox",
            ]
        )
    return []


def _is_nonempty_file(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def _chromium_databases(root: Path) -> list[tuple[Path, Path]]:
    """Return ``(profile_dir, cookies_db)`` pairs found under a Chromium root."""
    found: list[tuple[Path, Path]] = []
    if not root.is_dir():
        return found

    for direct in (root / "Cookies", root / "Network/Cookies"):
        if _is_nonempty_file(direct):
            found.append((root, direct))

    # Chrome/Chromium profile directories (Default, Profile 1, ...).
    try:
        children = sorted(root.iterdir())
    except OSError:
        children = []
    for child in children:
        if not child.is_dir():
            continue
        for database in (child / "Cookies", child / "Network/Cookies"):
            if _is_nonempty_file(database):
                found.append((child, database))
        # Some Windows-style layouts add an extra "User Data" directory.
        nested = child / "User Data"
        if nested.is_dir():
            for profile in sorted(nested.iterdir()):
                if not profile.is_dir():
                    continue
                for nested_db in (profile / "Cookies", profile / "Network/Cookies"):
                    if _is_nonempty_file(nested_db):
                        found.append((profile, nested_db))
    return found


def _firefox_databases(root: Path) -> list[tuple[Path, Path]]:
    found: list[tuple[Path, Path]] = []
    if not root.is_dir():
        return found
    try:
        children = sorted(root.iterdir())
    except OSError:
        return found
    for child in children:
        database = child / "cookies.sqlite"
        if child.is_dir() and _is_nonempty_file(database):
            found.append((child, database))
    return found


def _newest(candidates: list[tuple[Path, Path]]) -> tuple[Path, Path] | None:
    def modified(item: tuple[Path, Path]) -> float:
        try:
            return item[1].stat().st_mtime
        except OSError:
            return 0.0

    if not candidates:
        return None
    return max(candidates, key=modified)


def _display_path(path: Path) -> str:
    try:
        relative = path.relative_to(_home())
        return "~/" + str(relative)
    except ValueError:
        return str(path)


def detect_browser_cookies(browser: str) -> dict[str, Any]:
    """Detect the browser profile directory that contains the newest cookie DB.

    This only inspects file names and modification times. It never reads,
    parses, logs, or returns cookie values.
    """
    browser = (browser or "none").strip().lower()
    roots = browser_roots(browser)
    checked = [_display_path(root) for root in roots]

    if browser == "none":
        return {
            "browser": "none",
            "available": False,
            "disabled": True,
            "profile_dir": None,
            "profile_dir_display": None,
            "profile_name": None,
            "cookies_db": None,
            "checked": [],
            "error": "",
        }
    if not roots:
        return {
            "browser": browser,
            "available": False,
            "disabled": False,
            "profile_dir": None,
            "profile_dir_display": None,
            "profile_name": None,
            "cookies_db": None,
            "checked": checked,
            "error": "Unsupported browser selection.",
        }

    candidates: list[tuple[Path, Path]] = []
    for root in roots:
        if browser in CHROMIUM_BROWSERS:
            candidates.extend(_chromium_databases(root))
        elif browser in FIREFOX_BROWSERS:
            candidates.extend(_firefox_databases(root))

    selected = _newest(candidates)
    if selected is None:
        return {
            "browser": browser,
            "available": False,
            "disabled": False,
            "profile_dir": None,
            "profile_dir_display": None,
            "profile_name": None,
            "cookies_db": None,
            "checked": checked,
            "error": (
                "No cookie database was found. Sign in to this browser once, "
                "then reopen Settings. You can also provide a cookies.txt file."
            ),
        }

    profile_dir, cookies_db = selected
    return {
        "browser": browser,
        "available": True,
        "disabled": False,
        "profile_dir": str(profile_dir),
        "profile_dir_display": _display_path(profile_dir),
        "profile_name": profile_dir.name,
        "cookies_db": str(cookies_db),
        "checked": checked,
        "error": "",
    }


def cookie_status_summary(status: dict[str, Any]) -> str:
    """Human-readable status for the Settings panel (no cookie contents)."""
    if status.get("disabled"):
        return "Browser cookies are disabled."
    if status.get("available"):
        name = status.get("profile_name") or "Default"
        return f"Detected profile: {name} ({status.get('profile_dir_display')})"
    return status.get("error") or "Browser cookies are not available."
