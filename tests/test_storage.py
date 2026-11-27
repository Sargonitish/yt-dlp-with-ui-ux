"""Offline tests for atomic persistence, settings and history."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from config import DEFAULT_FILENAME_TEMPLATE
from core.security import ValidationError
from core.storage import HistoryManager, JsonStore, SettingsManager


def test_json_store_roundtrip(tmp_path: Path):
    path = tmp_path / "store.json"
    store = JsonStore(path, {"value": 1})
    assert store.read() == {"value": 1}
    store.write({"value": 2})
    assert store.read() == {"value": 2}
    assert json.loads(path.read_text()) == {"value": 2}
    assert not list(tmp_path.glob(".*.tmp"))


def test_json_store_recovers_from_corruption(tmp_path: Path):
    path = tmp_path / "store.json"
    path.write_text("{not valid json", encoding="utf-8")
    store = JsonStore(path, {"default": True})
    assert store.read() == {"default": True}
    backups = list(tmp_path.glob("store.json.corrupt-*"))
    assert len(backups) == 1


def test_json_store_update_is_atomic(tmp_path: Path):
    path = tmp_path / "store.json"
    store = JsonStore(path, [])
    store.write([1, 2])

    def mutate(data):
        data.append(3)
        return "done"

    assert store.update(mutate) == "done"
    assert store.read() == [1, 2, 3]


def test_settings_defaults_and_update(tmp_path: Path):
    manager = SettingsManager(tmp_path / "settings.json")
    settings = manager.get_all()
    assert settings["filename_template"] == DEFAULT_FILENAME_TEMPLATE
    assert settings["max_concurrent"] == 2

    updated = manager.update({"max_concurrent": 4, "video_mode": "mp4"})
    assert updated["max_concurrent"] == 4
    assert updated["video_mode"] == "mp4"

    clamped = manager.update({"max_concurrent": 99})
    assert clamped["max_concurrent"] == 5

    with pytest.raises(ValidationError):
        manager.update({"video_mode": "nope"})
    with pytest.raises(ValidationError):
        manager.update({"quality": "9999"})
    with pytest.raises(ValidationError):
        manager.update({"quality": "100"})
    assert manager.update({"quality": "144"})["quality"] == "144"
    assert manager.update({"quality": "240"})["quality"] == "240"
    assert manager.update({"quality": "best"})["quality"] == "best"
    with pytest.raises(ValidationError):
        manager.update({"filename_template": "no extension"})
    with pytest.raises(ValidationError):
        manager.update({"cookies_browser": "edge"})
    assert manager.update({"cookies_browser": "chromium"})["cookies_browser"] == "chromium"

    reset = manager.reset()
    assert reset["max_concurrent"] == 2
    assert reset["video_mode"] == "best"


def test_legacy_cookie_browser_is_normalized(tmp_path: Path):
    path = tmp_path / "settings.json"
    path.write_text('{"cookies_browser": "edge", "max_concurrent": 2}', encoding="utf-8")
    manager = SettingsManager(path)
    assert manager.get_all()["cookies_browser"] == "none"


def test_history_lifecycle(tmp_path: Path):
    manager = HistoryManager(tmp_path / "history.json")
    entry = manager.add({"title": "First", "status": "completed", "path": str(tmp_path / "missing.mkv")})
    assert entry["id"]
    assert manager.get(entry["id"])["title"] == "First"

    second = manager.add({"title": "Second", "status": "failed"})
    entries = manager.list()
    assert len(entries) == 2
    assert entries[0]["id"] == second["id"]  # newest first

    updated = manager.update(entry["id"], {"title": "Renamed"})
    assert updated["title"] == "Renamed"

    manager.mark_missing()
    assert manager.get(entry["id"])["missing"] is True
    assert manager.get(second["id"])["missing"] is False

    assert manager.remove(entry["id"]) is True
    assert manager.get(entry["id"]) is None
    assert manager.remove("does-not-exist") is False
