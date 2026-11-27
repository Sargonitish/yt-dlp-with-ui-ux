"""Atomic JSON persistence for settings and history."""
from __future__ import annotations

import copy
import json
import os
import shutil
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

try:  # POSIX advisory file lock
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None

from config import (
    COOKIE_BROWSERS,
    DEFAULT_FILENAME_TEMPLATE,
    DEFAULT_SETTINGS,
    HISTORY_FILE,
    MAX_HISTORY_ENTRIES,
    SETTINGS_FILE,
)
from core.security import ValidationError, validate_filename_template


class JsonStore:
    """Small thread-safe, atomic JSON file store."""

    def __init__(self, path: Path, default: Any):
        self.path = Path(path)
        self.default = default
        self._lock = threading.RLock()
        self._lock_path = self.path.with_suffix(self.path.suffix + ".lock")

    @contextmanager
    def _file_lock(self) -> Iterator[None]:
        if fcntl is None:
            yield
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._lock_path, "a+") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    def read(self) -> Any:
        with self._lock, self._file_lock():
            return self._read_unlocked()

    def _read_unlocked(self) -> Any:
        if not self.path.exists():
            return copy.deepcopy(self.default)
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if not isinstance(data, type(self.default)):
                raise ValueError("Unexpected JSON root type")
            return data
        except (OSError, ValueError, json.JSONDecodeError):
            # Back up the corrupt file instead of crashing.
            try:
                backup = self.path.with_name(
                    f"{self.path.name}.corrupt-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
                )
                shutil.copy2(self.path, backup)
            except OSError:
                pass
            return copy.deepcopy(self.default)

    def write(self, data: Any) -> None:
        with self._lock, self._file_lock():
            self._write_unlocked(data)

    def _write_unlocked(self, data: Any) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(f".{self.path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, self.path)

    def update(self, mutator) -> Any:
        with self._lock, self._file_lock():
            data = self._read_unlocked()
            result = mutator(data)
            self._write_unlocked(data)
            return result


# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------
_BOOL_SETTINGS = {"keep_temp_on_failure", "embed_thumbnail", "embed_metadata", "write_subs", "legal_ack"}
_INT_SETTINGS = {"max_concurrent"}


def _validate_settings_patch(patch: dict) -> dict:
    clean: dict[str, Any] = {}
    for key, value in patch.items():
        if key not in DEFAULT_SETTINGS:
            continue
        if key in _BOOL_SETTINGS:
            clean[key] = bool(value)
        elif key in _INT_SETTINGS:
            try:
                number = int(value)
            except (TypeError, ValueError):
                raise ValidationError(f"{key} must be a number.", "invalid_setting")
            clean[key] = max(1, min(5, number))
        elif key == "filename_template":
            clean[key] = validate_filename_template(str(value))
        elif key == "video_mode":
            if value not in ("best", "mp4", "reencode"):
                raise ValidationError("Invalid video mode.", "invalid_setting")
            clean[key] = value
        elif key == "quality":
            if value == "best":
                clean[key] = "best"
                continue
            try:
                height = int(value)
            except (TypeError, ValueError):
                raise ValidationError("Invalid quality.", "invalid_setting")
            if height < 144 or height > 4320:
                raise ValidationError("Invalid quality.", "invalid_setting")
            clean[key] = str(height)
        elif key == "audio_quality":
            if value not in ("best", "high", "medium", "low"):
                raise ValidationError("Invalid audio quality.", "invalid_setting")
            clean[key] = value
        elif key == "download_type":
            if value not in ("video", "mp3", "m4a"):
                raise ValidationError("Invalid download type.", "invalid_setting")
            clean[key] = value
        elif key == "cookies_browser":
            browser = str(value).strip().lower()
            if browser not in COOKIE_BROWSERS:
                raise ValidationError("Invalid browser cookie source.", "invalid_setting")
            clean[key] = browser
        elif key in ("download_dir", "cookies_file", "sub_langs", "js_runtime"):
            clean[key] = str(value).strip()
        else:
            clean[key] = value
    return clean


def validate_settings_patch(patch: dict) -> dict:
    """Public alias used by routes to validate per-request options."""
    return _validate_settings_patch(patch)


class SettingsManager:
    def __init__(self, path: Path = SETTINGS_FILE):
        self.store = JsonStore(path, copy.deepcopy(DEFAULT_SETTINGS))

    def get_all(self) -> dict:
        data = self.store.read()
        merged = copy.deepcopy(DEFAULT_SETTINGS)
        merged.update({k: v for k, v in data.items() if k in DEFAULT_SETTINGS})
        if merged.get("cookies_browser") not in COOKIE_BROWSERS:
            merged["cookies_browser"] = "none"
        return merged

    def get(self, key: str, default=None):
        return self.get_all().get(key, DEFAULT_SETTINGS.get(key, default))

    def update(self, patch: dict) -> dict:
        clean = _validate_settings_patch(patch)
        return self.store.update(lambda data: data.update(clean) or self._merged(data))

    @staticmethod
    def _merged(data: dict) -> dict:
        merged = copy.deepcopy(DEFAULT_SETTINGS)
        merged.update({k: v for k, v in data.items() if k in DEFAULT_SETTINGS})
        return merged

    def reset(self) -> dict:
        fresh = copy.deepcopy(DEFAULT_SETTINGS)
        self.store.write(fresh)
        return fresh


# --------------------------------------------------------------------------
# History
# --------------------------------------------------------------------------
class HistoryManager:
    def __init__(self, path: Path = HISTORY_FILE):
        self.store = JsonStore(path, [])
        self._lock = threading.RLock()

    def list(self) -> list[dict]:
        entries = self.store.read()
        if not isinstance(entries, list):
            return []
        return sorted(entries, key=lambda e: e.get("created_at", 0), reverse=True)

    def get(self, entry_id: str) -> dict | None:
        for entry in self.store.read():
            if entry.get("id") == entry_id:
                return entry
        return None

    def add(self, entry: dict) -> dict:
        now = time.time()
        record = {
            "id": uuid.uuid4().hex,
            "created_at": now,
            "finished_at": now,
            "title": "",
            "thumbnail": "",
            "resolution": "",
            "codec": "",
            "container": "",
            "size": 0,
            "path": "",
            "status": "completed",
            "error": "",
            "task_id": "",
        }
        record.update(entry)
        record["id"] = record.get("id") or uuid.uuid4().hex

        def mutate(entries: list) -> dict:
            valid = [e for e in entries if isinstance(e, dict)]
            valid.insert(0, record)
            entries[:] = valid[:MAX_HISTORY_ENTRIES]
            return record

        self.store.update(mutate)
        return record

    def update(self, entry_id: str, patch: dict) -> dict | None:
        def mutate(entries: list):
            for entry in entries:
                if entry.get("id") == entry_id:
                    entry.update(patch)
                    return dict(entry)
            return None

        return self.store.update(mutate)

    def remove(self, entry_id: str) -> bool:
        def mutate(entries: list) -> bool:
            before = len(entries)
            entries[:] = [e for e in entries if e.get("id") != entry_id]
            return len(entries) != before

        return bool(self.store.update(mutate))

    def mark_missing(self) -> None:
        """Flag entries whose file no longer exists."""
        def mutate(entries: list) -> None:
            for entry in entries:
                path = entry.get("path") or ""
                entry["missing"] = bool(path) and not os.path.exists(path)

        self.store.update(mutate)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
