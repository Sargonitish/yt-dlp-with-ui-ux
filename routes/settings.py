"""Settings, dependency status and yt-dlp updates."""
from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from config import (
    AUDIO_QUALITY_CHOICES,
    COOKIE_BROWSER_LABELS,
    COOKIE_BROWSERS,
    DEFAULT_FILENAME_TEMPLATE,
    DOWNLOAD_TYPES,
    VIDEO_MODES,
    VIDEO_QUALITY_CHOICES,
)
from core.cookies import cookie_status_summary, detect_browser_cookies
from core.security import ValidationError, template_preview, validate_destination_folder, validate_filename_template
from core.storage import SettingsManager
from core.system import dependency_status, update_ytdlp
from downloader.errors import AppError
from downloader.metadata import clear_cache

settings_bp = Blueprint("settings", __name__)


def _settings() -> SettingsManager:
    return current_app.config["SETTINGS"]


def _cookie_status() -> dict:
    result = {}
    for name in COOKIE_BROWSERS:
        if name == "none":
            continue
        status = detect_browser_cookies(name)
        result[name] = {**status, "summary": cookie_status_summary(status)}
    return result


def _payload() -> dict:
    manager = _settings()
    settings = manager.get_all()
    return {
        "ok": True,
        "settings": settings,
        "preview": template_preview(settings.get("filename_template") or DEFAULT_FILENAME_TEMPLATE),
        "dependencies": dependency_status(settings.get("js_runtime", "auto")),
        "choices": {
            "video_modes": [{"value": k, **v} for k, v in VIDEO_MODES.items()],
            "qualities": [{"value": v, "label": l} for v, l in VIDEO_QUALITY_CHOICES],
            "audio_qualities": [{"value": v, "label": l} for v, l in AUDIO_QUALITY_CHOICES],
            "download_types": [{"value": k, "label": v} for k, v in DOWNLOAD_TYPES.items()],
            "cookie_browsers": [
                {"value": name, "label": COOKIE_BROWSER_LABELS.get(name, name.title())}
                for name in COOKIE_BROWSERS
            ],
        },
        "cookie_status": _cookie_status(),
    }


@settings_bp.get("/api/settings")
def api_get_settings():
    return jsonify(_payload())


@settings_bp.put("/api/settings")
def api_update_settings():
    body = request.get_json(silent=True) or {}
    if "download_dir" in body:
        validated = validate_destination_folder(body["download_dir"])
        body = dict(body)
        body["download_dir"] = str(validated)
    if "filename_template" in body:
        body["filename_template"] = validate_filename_template(str(body["filename_template"]))
    _settings().update(body)
    clear_cache()
    return jsonify(_payload())


@settings_bp.post("/api/settings/reset")
def api_reset_settings():
    _settings().reset()
    clear_cache()
    return jsonify(_payload())


@settings_bp.post("/api/settings/validate-template")
def api_validate_template():
    body = request.get_json(silent=True) or {}
    try:
        template = validate_filename_template(str(body.get("template") or ""))
    except ValidationError as exc:
        raise AppError(exc.message, exc.code)
    return jsonify({"ok": True, "template": template, "preview": template_preview(template)})


@settings_bp.post("/api/settings/update-ytdlp")
def api_update_ytdlp():
    result = update_ytdlp()
    clear_cache()
    return jsonify({"ok": result.get("ok", False), **result})


@settings_bp.get("/api/dependencies")
def api_dependencies():
    settings = _settings().get_all()
    return jsonify({"ok": True, "dependencies": dependency_status(settings.get("js_runtime", "auto"))})
