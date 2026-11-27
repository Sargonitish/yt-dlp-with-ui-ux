"""Offline tests for format selection and download planning."""
from __future__ import annotations

import pytest

from downloader.errors import AppError
from downloader.formats import (
    available_heights,
    build_plan,
    format_diagnostics,
    has_downloadable_media,
    mp4_postprocess,
    summarize_info,
    video_selector_chain,
)
from downloader.youtube import _apply_actual_formats


def fmt(fid, **kwargs):
    base = {
        "format_id": fid,
        "ext": "webm",
        "vcodec": "none",
        "acodec": "none",
        "height": None,
        "width": None,
        "fps": None,
        "filesize": None,
        "filesize_approx": None,
        "protocol": "https",
        "format_note": "",
        "abr": None,
        "tbr": None,
    }
    base.update(kwargs)
    return base


def sample_info():
    return {
        "id": "dQw4w9WgXcQ",
        "title": "Example Video",
        "uploader": "Example Channel",
        "duration": 120,
        "upload_date": "20260101",
        "view_count": 1234567,
        "formats": [
            fmt("401", ext="mp4", vcodec="av01.0.08M", height=2160, fps=30, filesize=100_000_000),
            fmt("137", ext="mp4", vcodec="avc1.640028", height=1080, fps=30, filesize=40_000_000),
            fmt("136", ext="mp4", vcodec="avc1.4d401f", height=720, fps=30, filesize=20_000_000),
            fmt("18", ext="mp4", vcodec="avc1.42001E", acodec="mp4a.40.2", height=360, fps=30, filesize=10_000_000),
            fmt("251", ext="webm", acodec="opus", abr=160, filesize=3_000_000),
            fmt("140", ext="m4a", acodec="mp4a.40.2", abr=128, filesize=2_500_000),
            fmt("sb0", ext="mhtml", vcodec="none", acodec="none", format_note="storyboard"),
        ],
    }


def test_best_mode_picks_highest_resolution():
    plan = build_plan(sample_info(), "video", "best", "best", "best")
    assert plan["mode"] == "best"
    assert plan["container"] == "mkv"
    assert plan["actual_height"] == 2160
    assert plan["video_format"]["format_id"] == "401"
    assert plan["audio_format"]["format_id"] == "251"
    assert plan["estimated_size"] == 103_000_000
    assert plan["fallback"] is False
    assert plan["reencode"] is False


def test_quality_cap_and_fallback():
    plan = build_plan(sample_info(), "video", "1080", "best", "best")
    assert plan["actual_height"] == 1080
    assert plan["video_format"]["format_id"] == "137"

    fallback = build_plan(sample_info(), "video", "1440", "best", "best")
    assert fallback["actual_height"] == 1080
    assert fallback["fallback"] is True
    assert any("1440p" in warning for warning in fallback["warnings"])


def test_mp4_mode_prefers_h264_and_aac():
    plan = build_plan(sample_info(), "video", "best", "mp4", "best")
    assert plan["container"] == "mp4"
    assert plan["video_format"]["vcodec"].startswith("avc1")
    assert plan["actual_height"] == 1080
    assert plan["audio_format"]["format_id"] == "140"
    assert plan["reencode"] is False


def test_mp4_mode_falls_back_to_av1_and_remuxes():
    info = sample_info()
    info["formats"] = [f for f in info["formats"] if not str(f.get("vcodec")).startswith("avc1")]
    plan = build_plan(info, "video", "best", "mp4", "best")
    assert plan["video_format"]["format_id"] == "401"
    assert plan["actual_height"] == 2160
    assert plan["postprocess"] == "none"
    assert plan["reencode"] is False
    assert plan["container"] == "mp4"
    assert any("remuxed" in warning for warning in plan["warnings"])


def test_mp4_mode_reencodes_when_only_vp9_is_available():
    info = {
        "id": "vp9only",
        "title": "VP9 only",
        "duration": 60,
        "formats": [
            fmt("303", ext="webm", vcodec="vp9", height=1080, fps=60, filesize=50_000_000),
            fmt("251", ext="webm", acodec="opus", abr=140, filesize=3_000_000),
        ],
    }
    plan = build_plan(info, "video", "best", "mp4", "best")
    assert plan["video_format"]["vcodec"] == "vp9"
    assert plan["postprocess"] == "transcode"
    assert plan["reencode"] is True
    assert plan["merge_output_format"] == "mkv"
    assert any("re-encoding" in warning.lower() for warning in plan["warnings"])


def test_mp4_mode_only_reencodes_audio_when_video_is_compatible():
    info = {
        "id": "h264opus",
        "title": "H.264 with Opus",
        "duration": 60,
        "formats": [
            fmt("137", ext="mp4", vcodec="avc1.640028", height=1080, filesize=40_000_000),
            fmt("251", ext="webm", acodec="opus", abr=140, filesize=3_000_000),
        ],
    }
    plan = build_plan(info, "video", "best", "mp4", "best")
    assert plan["video_format"]["format_id"] == "137"
    assert plan["postprocess"] == "audio"
    assert plan["reencode"] is True


def test_combined_only_video_is_downloadable():
    info = {
        "id": "combined",
        "title": "Combined only",
        "duration": 30,
        "formats": [
            fmt("18", ext="mp4", vcodec="avc1.42001E", acodec="mp4a.40.2", height=360, fps=30, filesize=5_000_000),
        ],
    }
    plan = build_plan(info, "video", "best", "best", "best")
    assert plan["video_format"]["format_id"] == "18"
    assert plan["audio_format"] is None
    assert plan["combined"] is True
    assert plan["actual_height"] == 360
    assert plan["postprocess"] == "none"


def test_selector_chain_is_dynamic_and_never_hardcodes_ids():
    best = video_selector_chain(1080, "best")
    mp4 = video_selector_chain(1080, "mp4")
    assert best[0] == "bv*[height<=1080]+ba/b[height<=1080]"
    assert all("[height<=1080]" in selector or selector in ("bv*+ba/b", "b") for selector in best)
    assert mp4[0] == "bv*[height<=1080][vcodec^=avc1]+ba[acodec^=mp4a]"
    assert "b[height<=1080][ext=mp4]" in mp4
    assert all(not selector.isdigit() for selector in best + mp4)


def test_mp4_postprocess_modes():
    assert mp4_postprocess({"vcodec": "avc1.4d401f", "acodec": "mp4a.40.2"}, None)[0] == "none"
    assert mp4_postprocess({"vcodec": "avc1.4d401f", "acodec": "none"}, {"acodec": "opus"})[0] == "audio"
    assert mp4_postprocess({"vcodec": "vp9", "acodec": "none"}, {"acodec": "opus"})[0] == "transcode"


def test_actual_fallback_formats_update_mp4_policy():
    plan = build_plan(sample_info(), "video", "1080", "mp4", "best")
    assert plan["postprocess"] == "none"
    downloaded = {
        "requested_formats": [
            {"format_id": "303", "ext": "webm", "vcodec": "vp9", "acodec": "none", "height": 1080},
            {"format_id": "251", "ext": "webm", "vcodec": "none", "acodec": "opus", "abr": 140},
        ]
    }
    _apply_actual_formats(plan, downloaded)
    assert plan["video_format"]["format_id"] == "303"
    assert plan["postprocess"] == "transcode"
    assert plan["reencode"] is True
    assert plan["merge_output_format"] == "mkv"


def test_diagnostics_report_missing_media_and_js_runtime():
    info = {
        "id": "images",
        "title": "Images only",
        "formats": [
            fmt("sb0", ext="mhtml", vcodec="none", acodec="none", format_note="storyboard"),
        ],
    }
    assert has_downloadable_media(info) is False
    text = format_diagnostics(info, {"js_runtime": "auto"})
    assert "yt-dlp:" in text
    assert "JavaScript runtime:" in text
    assert "Cookies: not used" in text
    assert "Only storyboard images were available" in text
    assert "No downloadable video streams" in text


def test_reencode_mode():
    plan = build_plan(sample_info(), "video", "best", "reencode", "best")
    assert plan["container"] == "mp4"
    assert plan["reencode"] is True
    assert plan["actual_height"] == 2160


def test_audio_plans():
    mp3 = build_plan(sample_info(), "mp3", "best", "best", "best")
    assert mp3["container"] == "mp3"
    assert mp3["format_selector"] == "bestaudio/best"
    assert mp3["audio_bitrate"] == "320"
    assert mp3["audio_format"]["format_id"] == "251"

    mp3_medium = build_plan(sample_info(), "mp3", "best", "best", "medium")
    assert mp3_medium["audio_bitrate"] == "192"

    m4a = build_plan(sample_info(), "m4a", "best", "best", "high")
    assert m4a["audio_bitrate"] == "256"
    assert m4a["container"] == "m4a"


def test_audio_only_with_no_audio_raises():
    info = sample_info()
    info["formats"] = [f for f in info["formats"] if f.get("acodec") == "none"]
    with pytest.raises(AppError) as excinfo:
        build_plan(info, "mp3", "best", "best", "best")
    assert excinfo.value.code == "no_audio"


def test_available_heights_and_summary():
    info = sample_info()
    heights = available_heights(info)
    assert [h["height"] for h in heights] == [2160, 1080, 720, 360]
    assert heights[0]["est_size"] == 100_000_000

    summary = summarize_info(info)
    assert summary["id"] == "dQw4w9WgXcQ"
    assert summary["upload_date"] == "2026-01-01"
    assert summary["thumbnail"] == "/api/thumb/dQw4w9WgXcQ"
    assert summary["best_audio"]["format_id"] == "251"
    assert all(f["format_id"] != "sb0" for f in summary["video_formats"])


def test_invalid_quality_raises():
    with pytest.raises(AppError):
        build_plan(sample_info(), "video", "potato", "best", "best")
