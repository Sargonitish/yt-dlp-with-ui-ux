"""Safe temporary-directory management."""
from __future__ import annotations

import shutil
from pathlib import Path

from config import TEMP_DIR, TEMP_ORPHAN_MAX_AGE_HOURS
from core.security import is_within, ValidationError


def task_temp_dir(task_id: str) -> Path:
    """Return a task's temp directory, guaranteed to be inside TEMP_DIR."""
    if not task_id or not all(ch.isalnum() or ch in "-_" for ch in task_id):
        raise ValidationError("Invalid task id.", "invalid_task")
    path = (TEMP_DIR / task_id).resolve(strict=False)
    if not is_within(path, TEMP_DIR):
        raise ValidationError("Invalid temp path.", "path_traversal")
    return path


def prepare_temp_dir(task_id: str) -> Path:
    """Create a fresh temp directory, deleting any stale partial files first.

    yt-dlp stream URLs are signed and expire, so resuming an old .part file is
    unsafe. Every task starts clean.
    """
    path = task_temp_dir(task_id)
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True, exist_ok=True)
    return path


def remove_temp_dir(task_id: str) -> bool:
    try:
        path = task_temp_dir(task_id)
    except ValidationError:
        return False
    if path.exists() and is_within(path, TEMP_DIR):
        shutil.rmtree(path, ignore_errors=True)
        return True
    return False


def temp_dir_size(task_id: str) -> int:
    try:
        path = task_temp_dir(task_id)
    except ValidationError:
        return 0
    total = 0
    if path.exists():
        for child in path.rglob("*"):
            try:
                if child.is_file():
                    total += child.stat().st_size
            except OSError:
                continue
    return total


def sweep_orphans(max_age_hours: int = TEMP_ORPHAN_MAX_AGE_HOURS) -> int:
    from core.system import clean_orphans

    return clean_orphans(max_age_hours)
