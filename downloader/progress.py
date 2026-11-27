"""Task state, progress tracking and the SSE event bus."""
from __future__ import annotations

import queue
import threading
import time
import uuid
from typing import Any

from downloader.errors import DownloadCancelled

# Phase -> (start_percent, end_percent) of the overall progress bar.
PHASE_RANGES = {
    "Queued": (0, 0),
    "Extracting info": (0, 3),
    "Downloading video": (3, 85),
    "Downloading audio": (3, 85),
    "Downloading": (3, 85),
    "Merging": (85, 92),
    "Remuxing": (85, 92),
    "Re-encoding": (85, 92),
    "Verifying": (92, 96),
    "Moving file": (96, 99),
    "Cleaning up": (99, 100),
    "Completed": (100, 100),
    "Failed": (0, 0),
    "Cancelled": (0, 0),
}

TERMINAL_STATUSES = {"completed", "failed", "cancelled"}


def new_task_id() -> str:
    return uuid.uuid4().hex


class Task:
    """Thread-safe download task state."""

    def __init__(self, url: str, video_id: str, options: dict, plan: dict | None = None):
        self.id = new_task_id()
        self.url = url
        self.video_id = video_id
        self.options = dict(options or {})
        self.plan = plan or {}
        self.status = "queued"
        self.phase = "Queued"
        self.percent = 0.0
        self.downloaded = 0
        self.total: int | None = None
        self.speed: float | None = None
        self.eta: int | None = None
        self.message = ""
        self.error: dict | None = None
        self.title = ""
        self.output_path: str | None = None
        self.output_filename: str = ""
        self.temp_dir: str | None = None
        self.history_id: str | None = None
        self.dest_dir: str = ""
        self.overwrite_policy: str = "fail"
        self.created_at = time.time()
        self.started_at: float | None = None
        self.finished_at: float | None = None
        self.cancel_event = threading.Event()
        self.lock = threading.RLock()
        self._last_emit = 0.0

    # ------------------------------------------------------------------
    def update(self, **fields) -> None:
        with self.lock:
            for key, value in fields.items():
                if hasattr(self, key):
                    setattr(self, key, value)

    def phase_percent(self, phase: str, fraction: float | None = None) -> float:
        start, end = PHASE_RANGES.get(phase, (0, 0))
        if fraction is None:
            return float(start)
        fraction = max(0.0, min(1.0, fraction))
        return round(start + (end - start) * fraction, 2)

    def set_phase(self, phase: str, message: str = "", percent: float | None = None) -> None:
        with self.lock:
            self.phase = phase
            self.message = message
            self.percent = self.phase_percent(phase) if percent is None else percent

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            return {
                "id": self.id,
                "url": self.url,
                "video_id": self.video_id,
                "status": self.status,
                "phase": self.phase,
                "percent": round(float(self.percent), 2),
                "downloaded": self.downloaded,
                "total": self.total,
                "speed": self.speed,
                "eta": self.eta,
                "message": self.message,
                "error": self.error,
                "title": self.title,
                "output_path": self.output_path,
                "temp_dir": self.temp_dir,
                "plan": self.plan,
                "history_id": self.history_id,
                "dest_dir": self.dest_dir,
                "options": dict(self.options),
                "created_at": self.created_at,
                "started_at": self.started_at,
                "finished_at": self.finished_at,
                "cancellable": self.status in ("queued", "running"),
            }

    def cancel(self) -> bool:
        with self.lock:
            if self.status in TERMINAL_STATUSES:
                return False
            self.cancel_event.set()
            return True


class EventBus:
    """Fan-out progress events to SSE subscribers, with resume support."""

    def __init__(self):
        self._lock = threading.RLock()
        self._subscribers: dict[str, list[queue.Queue]] = {}
        self._last: dict[str, dict] = {}
        self._next_id: dict[str, int] = {}
        self._events: dict[str, list[dict]] = {}

    def subscribe(self, task_id: str) -> tuple[queue.Queue, dict | None]:
        q: queue.Queue = queue.Queue(maxsize=100)
        with self._lock:
            self._subscribers.setdefault(task_id, []).append(q)
            last = self._last.get(task_id)
        return q, last

    def unsubscribe(self, task_id: str, q: queue.Queue) -> None:
        with self._lock:
            subs = self._subscribers.get(task_id)
            if subs and q in subs:
                subs.remove(q)
            if subs is not None and not subs:
                self._subscribers.pop(task_id, None)

    def publish(self, task_id: str, event: dict, *, force: bool = False) -> dict:
        with self._lock:
            event_id = self._next_id.get(task_id, 0) + 1
            self._next_id[task_id] = event_id
            event = dict(event)
            event["event_id"] = event_id
            self._last[task_id] = event
            history = self._events.setdefault(task_id, [])
            history.append(event)
            del history[:-200]
            subs = list(self._subscribers.get(task_id, []))
        for q in subs:
            try:
                q.put_nowait(event)
            except queue.Full:
                try:
                    q.get_nowait()
                except queue.Empty:
                    pass
                try:
                    q.put_nowait(event)
                except queue.Full:
                    pass
        return event

    def last_event(self, task_id: str) -> dict | None:
        with self._lock:
            return self._last.get(task_id)

    def events_since(self, task_id: str, event_id: int) -> list[dict]:
        """Return buffered events newer than event_id (Last-Event-ID resume)."""
        with self._lock:
            return [e for e in self._events.get(task_id, []) if int(e.get("event_id", 0)) > event_id]

    def clear(self, task_id: str) -> None:
        with self._lock:
            self._last.pop(task_id, None)
            self._next_id.pop(task_id, None)
            self._events.pop(task_id, None)


def format_sse(event: dict) -> str:
    import json

    payload = json.dumps(event, ensure_ascii=False)
    event_id = event.get("event_id", 0)
    return f"id: {event_id}\nevent: progress\ndata: {payload}\n\n"


class ProgressTracker:
    """Turns yt-dlp progress hooks into byte-weighted overall progress."""

    def __init__(self, task: Task, bus: EventBus, plan: dict | None = None):
        self.task = task
        self.bus = bus
        self.plan = plan or {}
        self.streams: dict[str, dict[str, Any]] = {}
        self.expected_total = self._expected_total()
        self.last_emit = 0.0
        self.last_downloaded = 0
        self.last_time = time.time()

    def _expected_total(self) -> int | None:
        sizes = []
        for key in ("video_format", "audio_format"):
            fmt = self.plan.get(key) or {}
            if fmt.get("filesize"):
                sizes.append(int(fmt["filesize"]))
        if self.plan.get("download_type") != "video":
            audio = self.plan.get("audio_format") or {}
            return int(audio["filesize"]) if audio.get("filesize") else None
        return sum(sizes) if sizes else None

    def _key(self, d: dict) -> str:
        info = d.get("info_dict") or {}
        return str(info.get("format_id") or d.get("filename") or "stream")

    def hook(self, d: dict) -> None:
        if self.task.cancel_event.is_set():
            raise DownloadCancelled("Cancelled by user")

        status = d.get("status")
        if status == "downloading":
            key = self._key(d)
            downloaded = int(d.get("downloaded_bytes") or 0)
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            total = int(total) if total else None
            self.streams[key] = {"downloaded": downloaded, "total": total}

            now = time.time()
            elapsed = now - self.last_time
            speed = d.get("speed")
            if not speed and elapsed > 0.4:
                speed = (downloaded - self.last_downloaded) / elapsed
            if elapsed > 0.4:
                self.last_downloaded = downloaded
                self.last_time = now

            info = d.get("info_dict") or {}
            is_video = (info.get("vcodec") or "none") != "none"
            phase = "Downloading video" if is_video else "Downloading audio"
            if self.plan.get("download_type") != "video":
                phase = "Downloading audio"

            sum_downloaded = sum(s["downloaded"] for s in self.streams.values())
            totals = [s["total"] for s in self.streams.values()]
            if self.expected_total:
                fraction = sum_downloaded / self.expected_total
            elif totals and all(totals):
                fraction = sum_downloaded / sum(totals)
            else:
                fraction = None

            percent = self.task.phase_percent(phase, min(1.0, fraction) if fraction is not None else 0.0)
            eta = d.get("eta")
            self.task.update(
                phase=phase,
                percent=round(percent, 2),
                downloaded=sum_downloaded,
                total=self.expected_total or (sum(totals) if totals and all(totals) else None),
                speed=float(speed) if speed else None,
                eta=int(eta) if eta else None,
                message="",
            )
            self._emit(now)

        elif status == "finished":
            key = self._key(d)
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            self.streams[key] = {"downloaded": int(total or 0), "total": int(total) if total else None}
            sum_downloaded = sum(s["downloaded"] for s in self.streams.values())
            self.task.update(
                downloaded=sum_downloaded,
                percent=self.task.phase_percent(self.task.phase, 1.0),
                speed=None,
                eta=0,
            )
            self._emit(time.time(), force=True)

    def _emit(self, now: float, force: bool = False) -> None:
        # About four updates per second per task.
        if not force and now - self.last_emit < 0.25:
            return
        self.last_emit = now
        self.bus.publish(self.task.id, {"type": "progress", **self.task.snapshot()})
