"""Page routes, status, thumbnails and first-run notice."""
from __future__ import annotations

import urllib.error
import urllib.request
from pathlib import Path

from flask import Blueprint, Response, current_app, jsonify, render_template, request, send_file

from config import (
    APP_NAME,
    APP_SUBTITLE,
    APP_VERSION,
    THUMB_CACHE_DIR,
)
from core.security import VIDEO_ID_RE, ValidationError
from core.storage import SettingsManager
from core.system import dependency_status

main_bp = Blueprint("main", __name__)


def _settings() -> SettingsManager:
    return current_app.config["SETTINGS"]


@main_bp.get("/")
def index():
    settings = _settings()
    return render_template(
        "index.html",
        app_name=APP_NAME,
        app_subtitle=APP_SUBTITLE,
        app_version=APP_VERSION,
        token=current_app.config["SESSION_TOKEN"],
        legal_ack=bool(settings.get("legal_ack")),
        page="index",
    )


@main_bp.get("/settings")
def settings_page():
    return render_template(
        "settings.html",
        app_name=APP_NAME,
        app_subtitle=APP_SUBTITLE,
        app_version=APP_VERSION,
        token=current_app.config["SESSION_TOKEN"],
        page="settings",
    )


@main_bp.get("/history")
def history_page():
    return render_template(
        "history.html",
        app_name=APP_NAME,
        app_subtitle=APP_SUBTITLE,
        app_version=APP_VERSION,
        token=current_app.config["SESSION_TOKEN"],
        page="history",
    )


@main_bp.get("/api/status")
def api_status():
    settings = _settings().get_all()
    deps = dependency_status(settings.get("js_runtime", "auto"))
    return jsonify(
        {
            "ok": True,
            "app": {"name": APP_NAME, "version": APP_VERSION},
            "dependencies": deps,
            "settings": {
                "download_dir": settings.get("download_dir"),
                "video_mode": settings.get("video_mode"),
                "quality": settings.get("quality"),
                "download_type": settings.get("download_type"),
                "audio_quality": settings.get("audio_quality"),
                "max_concurrent": settings.get("max_concurrent"),
            },
        }
    )


@main_bp.post("/api/legal/ack")
def legal_ack():
    _settings().update({"legal_ack": True})
    return jsonify({"ok": True})


def _fetch_thumbnail(video_id: str) -> tuple[bytes, str] | None:
    urls = [
        f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
        f"https://img.youtube.com/vi/{video_id}/hqdefault.jpg",
        f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg",
    ]
    headers = {"User-Agent": "Mozilla/5.0 (YT-DLP PRO local app)"}
    for url in urls:
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = resp.read(5 * 1024 * 1024)
                content_type = resp.headers.get("Content-Type", "image/jpeg")
            if data:
                return data, content_type
        except (urllib.error.URLError, OSError, ValueError):
            continue
    return None


@main_bp.get("/api/thumb/<video_id>")
def thumbnail(video_id: str):
    if not VIDEO_ID_RE.match(video_id or ""):
        raise ValidationError("Invalid video id.", "invalid_video_id")
    THUMB_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cached = THUMB_CACHE_DIR / f"{video_id}.jpg"
    if cached.exists() and cached.stat().st_size > 0:
        return send_file(cached, mimetype="image/jpeg", max_age=86400)
    fetched = _fetch_thumbnail(video_id)
    if not fetched:
        return Response(status=404)
    data, _content_type = fetched
    try:
        tmp = cached.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(cached)
    except OSError:
        pass
    return Response(data, mimetype="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})
