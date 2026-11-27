"""Offline tests for browser cookie detection and configuration."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from core.cookies import detect_browser_cookies
from downloader.cookies import cookie_options, redact_log_line
from downloader.errors import AppError, map_exception


def make_cookies(path: Path, modified: float | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"not-a-real-cookie-database")
    if modified is not None:
        os.utime(path, (modified, modified))
    return path


def test_detect_snap_chromium_profile(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    database = make_cookies(tmp_path / "snap/chromium/common/chromium/Default/Cookies")

    status = detect_browser_cookies("chromium")
    assert status["available"] is True
    assert status["profile_name"] == "Default"
    assert status["profile_dir"] == str(database.parent)
    assert status["cookies_db"] == str(database)
    assert "~/snap/chromium/common/chromium" in status["checked"]


def test_detect_distribution_chromium_profile(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    database = make_cookies(tmp_path / ".config/chromium/Profile 1/Cookies")

    status = detect_browser_cookies("chromium")
    assert status["available"] is True
    assert status["profile_dir"] == str(database.parent)


def test_detect_flatpak_chromium_profile(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    database = make_cookies(tmp_path / ".var/app/org.chromium.Chromium/config/chromium/Default/Cookies")

    status = detect_browser_cookies("chromium")
    assert status["available"] is True
    assert status["profile_dir"] == str(database.parent)


def test_detect_chrome_network_cookie_location(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    database = make_cookies(tmp_path / ".config/google-chrome/Default/Network/Cookies")

    status = detect_browser_cookies("chrome")
    assert status["available"] is True
    assert status["profile_dir"] == str(database.parent.parent)
    assert status["cookies_db"] == str(database)


def test_detect_prefers_newest_profile(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    make_cookies(tmp_path / ".config/chromium/Default/Cookies", modified=1_700_000_000)
    newest = make_cookies(tmp_path / ".config/chromium/Profile 2/Cookies", modified=1_800_000_000)

    status = detect_browser_cookies("chromium")
    assert status["profile_dir"] == str(newest.parent)


def test_detect_firefox_snap_profile(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    database = make_cookies(tmp_path / "snap/firefox/common/.mozilla/firefox/abc.default/cookies.sqlite")

    status = detect_browser_cookies("firefox")
    assert status["available"] is True
    assert status["profile_dir"] == str(database.parent)


def test_detect_missing_database(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    status = detect_browser_cookies("chromium")
    assert status["available"] is False
    assert status["profile_dir"] is None
    assert "No cookie database was found" in status["error"]


def test_cookie_options_are_optional_and_empty_by_default():
    assert cookie_options({"cookies_browser": "none", "cookies_file": ""}) == {}
    assert cookie_options({}) == {}


def test_cookie_options_use_detected_absolute_profile(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    database = make_cookies(tmp_path / "snap/chromium/common/chromium/Default/Cookies")

    opts = cookie_options({"cookies_browser": "chromium", "cookies_file": ""})
    assert opts["cookiesfrombrowser"] == ("chromium", str(database.parent))


def test_cookie_options_missing_browser_database_is_friendly(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    with pytest.raises(AppError) as excinfo:
        cookie_options({"cookies_browser": "chromium", "cookies_file": ""})
    assert excinfo.value.code == "cookies_unavailable"
    assert "cookies.txt" in excinfo.value.hint


def test_cookie_options_missing_cookies_file(tmp_path: Path):
    with pytest.raises(AppError) as excinfo:
        cookie_options({"cookies_browser": "none", "cookies_file": str(tmp_path / "missing.txt")})
    assert excinfo.value.code == "cookies_file_missing"


def test_cookie_options_accepts_existing_cookies_file(tmp_path: Path):
    cookies = tmp_path / "cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    opts = cookie_options({"cookies_browser": "none", "cookies_file": str(cookies)})
    assert opts["cookiefile"] == str(cookies)


def test_log_redaction_hides_cookie_and_auth_lines():
    assert redact_log_line("Extracting cookies from chromium") == "[cookie/authentication output redacted]"
    assert redact_log_line("Authorization: Bearer secret") == "[cookie/authentication output redacted]"
    assert redact_log_line("Downloading video") == "Downloading video"


def test_cookie_database_error_maps_to_friendly_message():
    err = map_exception('FileNotFoundError: could not find chromium cookies database in "/home/x/.config/chromium"')
    assert err.code == "cookies_unavailable"
    assert "cookies.txt" in err.hint
