"""History endpoints. Entries are addressed by ID, never by raw path."""
from __future__ import annotations

from pathlib import Path

from flask import Blueprint, current_app, jsonify, request

from core.security import is_within
from core.storage import HistoryManager
from core.system import open_path
from downloader.errors import AppError

history_bp = Blueprint("history", __name__)


def _history() -> HistoryManager:
    return current_app.config["HISTORY"]


@history_bp.get("/api/history")
def api_history():
    manager = _history()
    manager.mark_missing()
    entries = manager.list()
    for entry in entries:
        entry["thumbnail_url"] = f"/api/thumb/{entry.get('video_id')}" if entry.get("video_id") else ""
    return jsonify({"ok": True, "entries": entries})


@history_bp.delete("/api/history/<entry_id>")
def api_remove_entry(entry_id: str):
    if not _history().remove(entry_id):
        raise AppError("History entry not found.", "not_found", http_status=404)
    return jsonify({"ok": True})


@history_bp.post("/api/history/<entry_id>/open")
def api_open_entry(entry_id: str):
    body = request.get_json(silent=True) or {}
    target = str(body.get("target") or "file")
    entry = _history().get(entry_id)
    if not entry:
        raise AppError("History entry not found.", "not_found", http_status=404)
    if not entry.get("path"):
        raise AppError("No file is recorded for this entry.", "not_found", http_status=404)
    path = Path(entry["path"])
    dest_dir = Path(entry["dest_dir"]) if entry.get("dest_dir") else None
    if dest_dir and not is_within(path, dest_dir):
        raise AppError("Refusing to open a path outside the download folder.", "path_traversal", http_status=403)
    if not path.exists():
        raise AppError("That file no longer exists.", "missing_file", http_status=404)
    try:
        open_path(path if target == "file" else path.parent)
    except (OSError, RuntimeError) as exc:
        raise AppError("Could not open that location.", "open_failed", str(exc))
    return jsonify({"ok": True})


@history_bp.post("/api/history/<entry_id>/delete-file")
def api_delete_file(entry_id: str):
    body = request.get_json(silent=True) or {}
    if body.get("confirm") is not True:
        raise AppError(
            "Confirmation is required to delete a file from disk.",
            "confirmation_required",
            http_status=400,
        )
    manager = _history()
    entry = manager.get(entry_id)
    if not entry:
        raise AppError("History entry not found.", "not_found", http_status=404)
    path_text = entry.get("path")
    if not path_text:
        manager.remove(entry_id)
        return jsonify({"ok": True, "deleted": False})
    path = Path(path_text)
    dest_dir = Path(entry["dest_dir"]) if entry.get("dest_dir") else None
    if dest_dir and not is_within(path, dest_dir):
        raise AppError("Refusing to delete a path outside the download folder.", "path_traversal", http_status=403)
    deleted = False
    if path.exists() and path.is_file():
        try:
            path.unlink()
            deleted = True
        except OSError as exc:
            raise AppError("Could not delete the file.", "delete_failed", str(exc))
    manager.remove(entry_id)
    return jsonify({"ok": True, "deleted": deleted})
