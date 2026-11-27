"""Download, planning, progress (SSE), folder picking and open actions."""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from queue import Empty

from flask import Blueprint, Response, current_app, jsonify, request, stream_with_context

from config import METADATA_RATE_LIMIT, METADATA_RATE_WINDOW, TEMP_DIR
from core.folder_picker import FolderPickerError, pick_folder
from core.security import (
    ValidationError,
    is_playlist_url,
    is_within,
    render_filename_template,
    validate_destination_folder,
    validate_youtube_url,
)
from core.storage import SettingsManager, validate_settings_patch
from core.system import free_space, open_path
from downloader.errors import AppError
from downloader.formats import build_plan, summarize_info
from downloader.metadata import extract_info
from downloader.progress import TERMINAL_STATUSES, format_sse
from downloader.tasks import TaskManager

download_bp = Blueprint("download", __name__)

OPTION_KEYS = (
    "download_type",
    "quality",
    "video_mode",
    "audio_quality",
    "embed_thumbnail",
    "embed_metadata",
    "write_subs",
    "sub_langs",
    "filename_template",
)


def _settings() -> SettingsManager:
    return current_app.config["SETTINGS"]


def _manager() -> TaskManager:
    return current_app.config["TASKS"]


def _effective_settings(body: dict) -> dict:
    patch = {}
    for key in OPTION_KEYS:
        if key in body and body[key] is not None:
            patch[key] = body[key]
    if "mode" in body and body["mode"] is not None:
        patch["video_mode"] = body["mode"]
    clean = validate_settings_patch(patch)
    effective = _settings().get_all()
    effective.update(clean)
    return effective


def _check_rate_limit() -> None:
    token = current_app.config["SESSION_TOKEN"]
    hits: dict = current_app.config.setdefault("META_HITS", {})
    now = time.time()
    with current_app.config.setdefault("META_HITS_LOCK", threading.Lock()):
        bucket = [t for t in hits.get(token, []) if now - t < METADATA_RATE_WINDOW]
        if len(bucket) >= METADATA_RATE_LIMIT:
            raise AppError(
                "Too many metadata requests. Wait a moment and try again.",
                "rate_limited",
                http_status=429,
            )
        bucket.append(now)
        hits[token] = bucket


def _final_name(effective: dict, info: dict, plan: dict) -> str:
    ext = plan.get("container") or "mkv"
    values = {
        "title": info.get("title") or "video",
        "id": info.get("id") or "unknown",
        "uploader": info.get("uploader") or info.get("channel") or "",
        "upload_date": info.get("upload_date") or "",
        "resolution": f"{plan.get('actual_height')}p" if plan.get("actual_height") else "",
        "ext": ext,
        "duration": str(info.get("duration") or ""),
        "channel": info.get("channel") or "",
    }
    return render_filename_template(effective.get("filename_template") or "%(title)s [%(id)s].%(ext)s", values)


def _prepare(body: dict, *, need_plan: bool = True) -> dict:
    url, video_id = validate_youtube_url(body.get("url"))
    if is_playlist_url(body.get("url")):
        raise AppError("Playlists are not supported.", "playlist", "Paste a single video link.")
    _check_rate_limit()
    effective = _effective_settings(body)
    info = extract_info(url, effective)
    plan = build_plan(
        info,
        download_type=effective["download_type"],
        quality=str(effective["quality"]),
        mode=effective["video_mode"],
        audio_quality=effective["audio_quality"],
    ) if need_plan else {}
    if need_plan:
        plan["title"] = info.get("title") or ""
        plan["video_id"] = info.get("id") or video_id
    return {
        "url": url,
        "video_id": video_id,
        "info": info,
        "plan": plan,
        "settings": effective,
    }


@download_bp.post("/api/metadata")
def api_metadata():
    body = request.get_json(silent=True) or {}
    url, video_id = validate_youtube_url(body.get("url"))
    if is_playlist_url(body.get("url")):
        raise AppError("Playlists are not supported.", "playlist", "Paste a single video link.")
    _check_rate_limit()
    settings = _settings().get_all()
    info = extract_info(url, settings)
    summary = summarize_info(info)
    summary["video_id"] = video_id
    summary["url"] = url
    return jsonify({"ok": True, "metadata": summary})


@download_bp.post("/api/plan")
def api_plan():
    body = request.get_json(silent=True) or {}
    prepared = _prepare(body)
    effective = prepared["settings"]
    plan = prepared["plan"]
    dest_raw = body.get("dest_dir") or effective.get("download_dir")
    dest = validate_destination_folder(dest_raw)
    filename = _final_name(effective, prepared["info"], plan)
    conflict = (dest / filename).exists()
    estimated = plan.get("estimated_size") or 0
    return jsonify(
        {
            "ok": True,
            "plan": plan,
            "filename": filename,
            "dest_dir": str(dest),
            "conflict": conflict,
            "free_space": free_space(dest),
            "temp_free_space": free_space(TEMP_DIR),
            "estimated_size": estimated,
            "requires_space": int(estimated * 1.1) if estimated else 0,
        }
    )


@download_bp.post("/api/downloads")
def api_download():
    body = request.get_json(silent=True) or {}
    prepared = _prepare(body)
    effective = prepared["settings"]
    plan = prepared["plan"]
    info = prepared["info"]

    dest_raw = body.get("dest_dir") or effective.get("download_dir")
    estimated = plan.get("estimated_size") or 0
    required = int(estimated * 1.1) if estimated else 0
    dest = validate_destination_folder(dest_raw, min_free_bytes=required)
    if required and free_space(TEMP_DIR) < required:
        raise AppError(
            "Not enough free space for temporary files.",
            "insufficient_space",
            "Free up space on the drive that holds the app's temp folder.",
        )

    filename = _final_name(effective, info, plan)
    policy = str(body.get("overwrite_policy") or "").strip().lower()
    conflict = (dest / filename).exists()
    if conflict and policy not in ("overwrite", "rename"):
        return (
            jsonify(
                {
                    "ok": False,
                    "error": {
                        "code": "file_exists",
                        "message": f"A file named '{filename}' already exists in that folder.",
                        "hint": "Choose Overwrite, Keep both, or Cancel.",
                    },
                    "conflict": filename,
                    "plan": plan,
                    "dest_dir": str(dest),
                }
            ),
            409,
        )
    if conflict and policy == "cancel":
        raise AppError("Download cancelled.", "cancelled")

    options = {key: effective.get(key) for key in OPTION_KEYS}
    task = _manager().submit(
        prepared["url"],
        prepared["video_id"],
        plan,
        str(dest),
        overwrite_policy=policy if conflict else "fail",
        options=options,
    )
    return jsonify({"ok": True, "task": task.snapshot(), "filename": filename, "plan": plan, "dest_dir": str(dest)}), 202


@download_bp.get("/api/downloads")
def api_downloads():
    return jsonify({"ok": True, "tasks": _manager().list()})


@download_bp.get("/api/downloads/<task_id>")
def api_download_detail(task_id: str):
    task = _manager().get(task_id)
    if not task:
        raise AppError("Task not found.", "not_found", http_status=404)
    return jsonify({"ok": True, "task": task.snapshot()})


@download_bp.get("/api/downloads/<task_id>/events")
def api_events(task_id: str):
    manager = _manager()
    task = manager.get(task_id)
    if not task:
        raise AppError("Task not found.", "not_found", http_status=404)
    bus = current_app.config["BUS"]
    q, _last = bus.subscribe(task_id)
    last_event_id = request.headers.get("Last-Event-ID") or request.args.get("last_event_id") or "0"
    try:
        last_event_id = max(0, int(last_event_id))
    except (TypeError, ValueError):
        last_event_id = 0

    def generate():
        try:
            # Resume from Last-Event-ID when possible, then send a snapshot so a
            # reconnecting client always has the current full state.
            for event in bus.events_since(task_id, last_event_id):
                yield format_sse(event)
            yield format_sse({"type": "snapshot", "event_id": 0, **task.snapshot()})
            while True:
                if task.status in TERMINAL_STATUSES and q.empty():
                    yield format_sse({"type": "final", "event_id": 0, **task.snapshot()})
                    break
                try:
                    event = q.get(timeout=15)
                except Empty:
                    yield ": heartbeat\n\n"
                    continue
                yield format_sse(event)
                if event.get("status") in TERMINAL_STATUSES:
                    # Flush any queued events before closing.
                    while True:
                        try:
                            extra = q.get_nowait()
                        except Empty:
                            break
                        yield format_sse(extra)
                    break
        finally:
            bus.unsubscribe(task_id, q)

    headers = {
        "Cache-Control": "no-store",
        "X-Accel-Buffering": "no",
        "Connection": "keep-alive",
    }
    return Response(stream_with_context(generate()), mimetype="text/event-stream", headers=headers)


@download_bp.post("/api/downloads/<task_id>/cancel")
def api_cancel(task_id: str):
    if not _manager().cancel(task_id):
        raise AppError("This task cannot be cancelled.", "invalid_state", http_status=409)
    return jsonify({"ok": True})


@download_bp.post("/api/downloads/<task_id>/resolve")
def api_resolve(task_id: str):
    body = request.get_json(silent=True) or {}
    policy = str(body.get("policy") or "").lower()
    task = _manager().resolve_conflict(task_id, policy)
    return jsonify({"ok": True, "task": task.snapshot()})


@download_bp.post("/api/downloads/<task_id>/retry-merge")
def api_retry_merge(task_id: str):
    task = _manager().retry_merge(task_id)
    return jsonify({"ok": True, "task": task.snapshot()})


@download_bp.post("/api/downloads/<task_id>/cleanup")
def api_cleanup(task_id: str):
    _manager().cleanup_task(task_id)
    return jsonify({"ok": True})


@download_bp.delete("/api/downloads/<task_id>")
def api_remove(task_id: str):
    if not _manager().remove(task_id):
        raise AppError("Task not found or still running.", "invalid_state", http_status=409)
    return jsonify({"ok": True})


@download_bp.post("/api/pick-folder")
def api_pick_folder():
    body = request.get_json(silent=True) or {}
    try:
        chosen = pick_folder(body.get("initial_dir"))
    except FolderPickerError as exc:
        return (
            jsonify(
                {
                    "ok": False,
                    "error": {
                        "code": "picker_unavailable",
                        "message": "The native folder picker is not available.",
                        "hint": str(exc),
                    },
                }
            ),
            503,
        )
    if chosen is None:
        return jsonify({"ok": True, "cancelled": True})
    try:
        validated = validate_destination_folder(chosen)
    except ValidationError as exc:
        raise AppError(exc.message, exc.code)
    return jsonify({"ok": True, "path": str(validated)})


@download_bp.post("/api/validate-folder")
def api_validate_folder():
    body = request.get_json(silent=True) or {}
    path = validate_destination_folder(body.get("path") or "")
    return jsonify({"ok": True, "path": str(path), "free_space": free_space(path)})


@download_bp.post("/api/open")
def api_open():
    body = request.get_json(silent=True) or {}
    target = str(body.get("target") or "file")
    path: Path | None = None
    allowed_root: Path | None = None

    if body.get("task_id"):
        task = _manager().get(str(body["task_id"]))
        if not task or not task.output_path:
            raise AppError("No finished file for this task.", "not_found", http_status=404)
        path = Path(task.output_path)
        allowed_root = Path(task.dest_dir) if task.dest_dir else None
    elif body.get("history_id"):
        entry = current_app.config["HISTORY"].get(str(body["history_id"]))
        if not entry or not entry.get("path"):
            raise AppError("No file recorded for this entry.", "not_found", http_status=404)
        path = Path(entry["path"])
        allowed_root = Path(entry["dest_dir"]) if entry.get("dest_dir") else None
    else:
        raise AppError("A task_id or history_id is required.", "invalid_input")

    if allowed_root and not is_within(path, allowed_root):
        raise AppError("Refusing to open a path outside the download folder.", "path_traversal", http_status=403)
    if not path.exists():
        raise AppError("That file no longer exists.", "missing_file", http_status=404)

    open_target = path if target == "file" else path.parent
    try:
        open_path(open_target)
    except (OSError, RuntimeError) as exc:
        raise AppError("Could not open that location.", "open_failed", str(exc))
    return jsonify({"ok": True})
