"""Tests for the SSE event bus and retry-merge control flow (offline)."""
from __future__ import annotations

import time
from pathlib import Path

from config import TEMP_DIR
from core.storage import HistoryManager, SettingsManager
from downloader.progress import EventBus, Task, format_sse
from downloader.tasks import TaskManager


def test_event_bus_replays_events_since_last_id():
    bus = EventBus()
    q, last = bus.subscribe("task-1")
    assert last is None
    for i in range(5):
        bus.publish("task-1", {"type": "progress", "percent": i})
    events = bus.events_since("task-1", 2)
    assert [e["event_id"] for e in events] == [3, 4, 5]
    assert [e["percent"] for e in events] == [2, 3, 4]
    assert bus.last_event("task-1")["percent"] == 4
    bus.unsubscribe("task-1", q)
    bus.clear("task-1")
    assert bus.events_since("task-1", 0) == []


def test_event_bus_is_bounded():
    bus = EventBus()
    for i in range(250):
        bus.publish("task-2", {"type": "progress", "percent": i})
    events = bus.events_since("task-2", 0)
    assert len(events) == 200
    assert events[0]["event_id"] == 51
    assert events[-1]["event_id"] == 250


def test_format_sse_contains_id_event_and_data():
    text = format_sse({"event_id": 7, "type": "progress", "percent": 42})
    assert text.startswith("id: 7\nevent: progress\ndata: {")
    assert '"percent": 42' in text
    assert text.endswith("\n\n")


def test_retry_merge_verifies_moves_and_records_history(tmp_path: Path, monkeypatch):
    settings = SettingsManager(tmp_path / "settings.json")
    history = HistoryManager(tmp_path / "history.json")
    bus = EventBus()
    manager = TaskManager(settings, history, bus)

    task = Task("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ", {}, {"download_type": "video", "duration": 12})
    temp_dir = TEMP_DIR / task.id
    temp_dir.mkdir(parents=True)
    output = temp_dir / "video.mkv"
    output.write_bytes(b"fake media")
    dest = tmp_path / "dest"
    dest.mkdir()

    task.status = "failed"
    task.temp_dir = str(temp_dir)
    task.dest_dir = str(dest)
    task.title = "Example"
    with manager._lock:
        manager._tasks[task.id] = task
        manager._order.append(task.id)

    monkeypatch.setattr(
        "downloader.tasks.merger.verify_media",
        lambda path, kind, duration=None: {"size": 11, "duration": 12, "width": 320, "height": 240, "video_codec": "h264", "audio_codec": "aac"},
    )

    def fake_move(source, directory, filename, policy="fail"):
        target = Path(directory) / filename
        target.write_bytes(source.read_bytes())
        source.unlink()
        return target

    monkeypatch.setattr("downloader.tasks.merger.move_to_destination", fake_move)

    manager.retry_merge(task.id)
    deadline = time.time() + 5
    while time.time() < deadline and task.status not in ("completed", "failed"):
        time.sleep(0.02)

    assert task.status == "completed"
    assert task.temp_dir is None
    assert task.output_path and Path(task.output_path).exists()
    assert not temp_dir.exists()
    entry = history.list()[0]
    assert entry["status"] == "completed"
    assert entry["size"] == 11
    assert entry["path"] == task.output_path
