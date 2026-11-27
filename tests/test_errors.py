"""Error mapping tests."""
from __future__ import annotations

from downloader.errors import AppError, DownloadCancelled, map_exception


def test_forbidden_maps_to_update_hint():
    err = map_exception(Exception("ERROR: unable to download video data: HTTP Error 403: Forbidden"))
    assert err.code == "http_403"
    assert "Update yt-dlp" in err.hint


def test_bot_check():
    err = map_exception(Exception("Sign in to confirm you're not a bot"))
    assert err.code == "bot_check"
    assert "cookies" in err.hint.lower()


def test_private_video():
    assert map_exception("Private video").code == "private_video"


def test_rate_limit():
    assert map_exception("HTTP Error 429: Too Many Requests").code == "http_429"


def test_live_stream():
    assert map_exception("This live event will begin in 2 hours").code == "live_stream"


def test_network_error():
    assert map_exception("Connection reset by peer").code == "network"


def test_extractor_change():
    err = map_exception("Unable to extract video data")
    assert err.code == "extractor_changed"
    assert "Update yt-dlp" in err.hint


def test_requested_format_is_not_available():
    err = map_exception(
        "ERROR: [youtube] abc: Requested format is not available. Use --list-formats"
    )
    assert err.code == "format_unavailable"
    assert "Best Available" in err.hint


def test_no_formats_mentions_javascript_runtime():
    err = map_exception("ERROR: [youtube] abc: No video formats found!")
    assert err.code == "no_formats"
    assert "Deno" in err.hint


def test_js_challenge_error():
    err = map_exception("n challenge solving failed: Some formats may be missing")
    assert err.code == "js_challenge"
    assert "yt-dlp-ejs" in err.hint


def test_remux_failure_keeps_temp_hint():
    err = map_exception("Remuxing to MP4 failed.")
    assert err.code == "remux_failed"
    assert "temp folder" in err.hint


def test_cancel():
    err = map_exception(DownloadCancelled("Cancelled by user"))
    assert err.code == "cancelled"


def test_unknown_falls_back():
    err = map_exception(ValueError("something odd"))
    assert err.code == "download_failed"
    assert "something odd" in err.details


def test_app_error_serializes():
    err = AppError("Nope", "code", "hint", "details", http_status=409)
    assert err.to_dict() == {"code": "code", "message": "Nope", "hint": "hint", "details": "details"}
