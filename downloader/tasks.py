"""Bounded worker pool, task registry, cancellation and history updates."""
from __future__ import annotations

import queue
import threading
import time
from pathlib import Path

from config import MAX_TASKS
from core.storage import HistoryManager, SettingsManager
from downloader import merger
from downloader.cleanup import remove_temp_dir
from downloader.errors import AppError, DownloadCancelled, map_exception
from downloader.progress import EventBus, Task, new_task_id
from downloader.youtube import _final_filename, perform_download, retry_move

NO_TEMP_CLEANUP_CODES = {
    "merge_failed",
    "verification_failed",
    "file_exists",
    "reencode_failed",
    "remux_failed",
}


class TaskManager:
    def __init__(self, settings: SettingsManager, history: HistoryManager, bus: EventBus):
        self.settings = settings
        self.history = history
        self.bus = bus
        self._lock = threading.RLock()
        self._tasks: dict[str, Task] = {}
        self._order: list[str] = []
        self._queue: queue.Queue[str] = queue.Queue()
        self._active = 0
        self._shutdown = threading.Event()
        self._dispatcher: threading.Thread | None = None
        self._threads: dict[str, threading.Thread] = {}

    # ------------------------------------------------------------------
    def start(self) -> None:
        if self._dispatcher and self._dispatcher.is_alive():
            return
        self._shutdown.clear()
        self._dispatcher = threading.Thread(target=self._dispatch_loop, name="task-dispatcher", daemon=True)
        self._dispatcher.start()

    def shutdown(self, timeout: float = 10.0) -> None:
        self._shutdown.set()
        with self._lock:
            tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        deadline = time.time() + timeout
        for task in tasks:
            thread = self._threads.get(task.id)
            if thread and thread.is_alive():
                thread.join(timeout=max(0.1, deadline - time.time()))
        for task in tasks:
            if task.status in ("queued", "running"):
                remove_temp_dir(task.id)

    # ------------------------------------------------------------------
    def submit(
        self,
        url: str,
        video_id: str,
        plan: dict,
        dest_dir: str,
        overwrite_policy: str = "fail",
        options: dict | None = None,
    ) -> Task:
        with self._lock:
            if len(self._tasks) >= MAX_TASKS:
                # Drop oldest finished task from the registry to make room.
                for tid in list(self._order):
                    if self._tasks[tid].status in ("completed", "failed", "cancelled"):
                        self._order.remove(tid)
                        self._tasks.pop(tid, None)
                        break
                else:
                    raise AppError("Too many tasks. Wait for some to finish.", "too_many_tasks", http_status=429)
            task = Task(url, video_id, options or {}, plan)
            task.dest_dir = dest_dir
            task.overwrite_policy = overwrite_policy
            task.title = plan.get("title") or ""
            self._tasks[task.id] = task
            self._order.append(task.id)
        self._queue.put(task.id)
        return task

    def get(self, task_id: str) -> Task | None:
        with self._lock:
            return self._tasks.get(task_id)

    def list(self) -> list[dict]:
        with self._lock:
            tasks = [self._tasks[tid] for tid in self._order if tid in self._tasks]
        return [t.snapshot() for t in tasks]

    def cancel(self, task_id: str) -> bool:
        task = self.get(task_id)
        if not task:
            return False
        cancelled = task.cancel()
        if cancelled:
            self.bus.publish(task_id, {"type": "progress", **task.snapshot()}, force=True)
        return cancelled

    def remove(self, task_id: str) -> bool:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task or task.status in ("queued", "running"):
                return False
            self._tasks.pop(task_id, None)
            if task_id in self._order:
                self._order.remove(task_id)
        self.bus.clear(task_id)
        return True

    def cleanup_task(self, task_id: str) -> bool:
        task = self.get(task_id)
        if not task or task.status in ("queued", "running"):
            return False
        removed = remove_temp_dir(task_id)
        task.update(temp_dir=None, message="Temporary files removed.")
        self.bus.publish(task_id, {"type": "progress", **task.snapshot()}, force=True)
        return removed

    # ------------------------------------------------------------------
    def _dispatch_loop(self) -> None:
        while not self._shutdown.is_set():
            try:
                task_id = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if self._shutdown.is_set():
                break
            task = self.get(task_id)
            if not task:
                continue
            if task.cancel_event.is_set():
                self._finish_cancelled_before_start(task)
                continue
            # Wait until a worker slot is free (max_concurrent can change live).
            while not self._shutdown.is_set():
                with self._lock:
                    max_concurrent = max(1, int(self.settings.get("max_concurrent", 2)))
                    if self._active < max_concurrent:
                        self._active += 1
                        break
                time.sleep(0.2)
            if self._shutdown.is_set():
                break
            thread = threading.Thread(
                target=self._run_task,
                args=(task,),
                name=f"download-{task.id[:8]}",
                daemon=True,
            )
            with self._lock:
                self._threads[task.id] = thread
            thread.start()

    def _run_task(self, task: Task) -> None:
        try:
            if task.cancel_event.is_set():
                raise DownloadCancelled("Cancelled by user")
            result = perform_download(
                task,
                self.settings.get_all(),
                self.bus,
                Path(task.dest_dir),
                overwrite_policy=task.overwrite_policy,
            )
            self._record_history(task, result, status="completed")
        except DownloadCancelled:
            task.update(status="cancelled", phase="Cancelled", finished_at=time.time(), speed=None, eta=None)
            task.set_phase("Cancelled", "Cancelled by user.")
            remove_temp_dir(task.id)
            task.update(temp_dir=None)
            self._record_history(task, None, status="cancelled")
        except AppError as exc:
            self._fail_task(task, exc)
        except Exception as exc:  # noqa: BLE001
            self._fail_task(task, map_exception(exc))
        finally:
            with self._lock:
                self._active = max(0, self._active - 1)
            self.bus.publish(task.id, {"type": "progress", **task.snapshot()}, force=True)

    def _fail_task(self, task: Task, exc: AppError) -> None:
        task.update(
            status="failed",
            phase="Failed",
            finished_at=time.time(),
            error=exc.to_dict(),
            message=exc.message,
            speed=None,
            eta=None,
        )
        settings = self.settings.get_all()
        if exc.code not in NO_TEMP_CLEANUP_CODES and not settings.get("keep_temp_on_failure"):
            remove_temp_dir(task.id)
            task.update(temp_dir=None)
        self._record_history(task, None, status="failed", error=exc.message)

    def _finish_cancelled_before_start(self, task: Task) -> None:
        task.update(status="cancelled", phase="Cancelled", finished_at=time.time(), message="Cancelled before starting.")
        remove_temp_dir(task.id)
        self._record_history(task, None, status="cancelled")
        self.bus.publish(task.id, {"type": "progress", **task.snapshot()}, force=True)

    def _record_history(self, task: Task, result: dict | None, status: str, error: str = "") -> None:
        thumbnail = f"/api/thumb/{task.video_id}" if task.video_id else ""
        payload = {
            "task_id": task.id,
            "title": (result or {}).get("title") or task.title or "Unknown",
            "thumbnail": thumbnail,
            "status": status,
            "error": error,
            "video_id": task.video_id,
            "dest_dir": task.dest_dir,
        }
        if result:
            payload.update(
                {
                    "resolution": f"{result.get('height')}p" if result.get("height") else "",
                    "codec": result.get("video_codec") or result.get("audio_codec") or "",
                    "container": result.get("container") or "",
                    "size": result.get("size") or 0,
                    "path": result.get("output_path") or "",
                    "upload_date": result.get("upload_date") or "",
                }
            )
        if task.history_id:
            self.history.update(task.history_id, payload)
        else:
            entry = self.history.add(payload)
            task.history_id = entry["id"]

    # ------------------------------------------------------------------
    def retry_merge(self, task_id: str) -> Task:
        """Verify and move an already-downloaded temp file after a merge/verify failure."""
        task = self.get(task_id)
        if not task:
            raise AppError("Task not found.", "not_found", http_status=404)
        if task.status != "failed":
            raise AppError("This task cannot be retried.", "invalid_state", http_status=409)
        if not task.temp_dir:
            raise AppError("No temporary file is available for this task.", "no_temp")
        temp_dir = Path(task.temp_dir)
        output = merger.find_output_file(temp_dir)
        if not output:
            raise AppError("No temporary output file was found.", "no_temp")

        def worker() -> None:
            try:
                task.update(status="running", phase="Verifying", percent=92.0, error=None, message="Re-verifying the temporary file…")
                self.bus.publish(task.id, {"type": "progress", **task.snapshot()}, force=True)
                plan = task.plan or {}
                verification = merger.verify_media(output, plan.get("download_type", "video"), plan.get("duration"))
                filename = task.output_filename or _final_filename(
                    task.options or {},
                    {"title": task.title, "id": task.video_id},
                    output.suffix.lstrip("."),
                    plan,
                )
                task.update(phase="Moving file", percent=96.0, message="Moving the file to your folder…")
                self.bus.publish(task.id, {"type": "progress", **task.snapshot()}, force=True)
                final_path = merger.move_to_destination(output, Path(task.dest_dir), filename, policy="fail")
                remove_temp_dir(task.id)
                task.update(
                    status="completed",
                    phase="Completed",
                    percent=100.0,
                    output_path=str(final_path),
                    output_filename=filename,
                    temp_dir=None,
                    finished_at=time.time(),
                    message="",
                )
                self._record_history(
                    task,
                    {
                        "title": task.title,
                        "height": verification.get("height"),
                        "video_codec": verification.get("video_codec"),
                        "audio_codec": verification.get("audio_codec"),
                        "container": final_path.suffix.lstrip("."),
                        "size": verification.get("size") or final_path.stat().st_size,
                        "output_path": str(final_path),
                    },
                    status="completed",
                )
            except FileExistsError:
                exc = AppError("A file with that name already exists.", "file_exists", "Choose Overwrite, Keep both, or Cancel.", http_status=409)
                self._fail_task(task, exc)
            except AppError as exc:
                self._fail_task(task, exc)
            except Exception as exc:  # noqa: BLE001
                self._fail_task(task, map_exception(exc))
            finally:
                self.bus.publish(task.id, {"type": "progress", **task.snapshot()}, force=True)

        thread = threading.Thread(target=worker, name=f"merge-{task.id[:8]}", daemon=True)
        thread.start()
        return task

    # ------------------------------------------------------------------
    def resolve_conflict(self, task_id: str, policy: str) -> Task:
        """Retry moving a kept temp file after a filename conflict."""
        task = self.get(task_id)
        if not task:
            raise AppError("Task not found.", "not_found", http_status=404)
        if task.status not in ("failed",):
            raise AppError("This task cannot be retried.", "invalid_state", http_status=409)
        if not task.temp_dir:
            raise AppError("No temporary file is available for this task.", "no_temp")
        if policy not in ("overwrite", "rename"):
            raise AppError("Invalid conflict choice.", "invalid_policy")
        dest_dir = Path(task.dest_dir)

        def worker() -> None:
            try:
                task.update(status="running", phase="Moving file", percent=96.0, error=None, message="Moving file…")
                self.bus.publish(task.id, {"type": "progress", **task.snapshot()}, force=True)
                final_path = retry_move(task, dest_dir, policy)
                remove_temp_dir(task.id)
                task.update(
                    status="completed",
                    phase="Completed",
                    percent=100.0,
                    output_path=str(final_path),
                    temp_dir=None,
                    finished_at=time.time(),
                    message="",
                )
                self._record_history(
                    task,
                    {
                        "title": task.title,
                        "height": (task.plan or {}).get("actual_height"),
                        "video_codec": ((task.plan or {}).get("video_format") or {}).get("vcodec"),
                        "audio_codec": ((task.plan or {}).get("audio_format") or {}).get("acodec"),
                        "container": final_path.suffix.lstrip("."),
                        "size": final_path.stat().st_size,
                        "output_path": str(final_path),
                    },
                    status="completed",
                )
            except FileExistsError:
                exc = AppError("A file with that name already exists.", "file_exists", "Choose another option.", http_status=409)
                self._fail_task(task, exc)
            except AppError as exc:
                self._fail_task(task, exc)
            except Exception as exc:  # noqa: BLE001
                self._fail_task(task, map_exception(exc))
            finally:
                self.bus.publish(task.id, {"type": "progress", **task.snapshot()}, force=True)

        thread = threading.Thread(target=worker, name=f"retry-{task.id[:8]}", daemon=True)
        thread.start()
        return task
