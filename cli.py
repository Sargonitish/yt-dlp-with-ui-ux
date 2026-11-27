#!/usr/bin/env python3
"""Small CLI harness for the download engine (milestone 1).

Examples:
  python cli.py check
  python cli.py info "https://www.youtube.com/watch?v=..."
  python cli.py download "https://youtu.be/..." --dest ~/Downloads --mode best
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from pathlib import Path

from config import DEFAULT_SETTINGS, ensure_dirs
from core.security import render_filename_template, validate_destination_folder, validate_youtube_url
from core.storage import SettingsManager
from core.system import dependency_status
from downloader.cleanup import remove_temp_dir
from downloader.errors import AppError, DownloadCancelled
from downloader.formats import build_plan, summarize_info
from downloader.metadata import extract_info
from downloader.progress import EventBus, Task
from downloader.youtube import perform_download


def cmd_check(_args) -> int:
    ensure_dirs()
    status = dependency_status()
    print(json.dumps(status, indent=2))
    return 0 if status["ok"] else 1


def cmd_info(args) -> int:
    ensure_dirs()
    settings = SettingsManager().get_all()
    url, video_id = validate_youtube_url(args.url)
    info = extract_info(url, settings)
    summary = summarize_info(info)
    plan = build_plan(
        info,
        download_type=args.type,
        quality=str(args.quality),
        mode=args.mode,
        audio_quality=args.audio_quality,
    )
    print(json.dumps({"video_id": video_id, "metadata": summary, "plan": plan}, indent=2, ensure_ascii=False))
    return 0


def cmd_download(args) -> int:
    ensure_dirs()
    settings = SettingsManager().get_all()
    settings.update(
        {
            "download_type": args.type,
            "quality": str(args.quality),
            "video_mode": args.mode,
            "audio_quality": args.audio_quality,
            "keep_temp_on_failure": args.keep_temp,
        }
    )
    url, video_id = validate_youtube_url(args.url)
    info = extract_info(url, settings)
    plan = build_plan(info, args.type, str(args.quality), args.mode, args.audio_quality)
    plan["title"] = info.get("title") or ""
    dest = validate_destination_folder(args.dest or settings["download_dir"])
    policy = "fail" if args.overwrite == "fail" else args.overwrite
    if policy == "fail":
        ext = plan.get("container") or "mkv"
        values = {
            "title": info.get("title") or "video",
            "id": info.get("id") or video_id,
            "uploader": info.get("uploader") or "",
            "upload_date": info.get("upload_date") or "",
            "resolution": f"{plan.get('actual_height')}p" if plan.get("actual_height") else "",
            "ext": ext,
            "duration": str(info.get("duration") or ""),
            "channel": info.get("channel") or "",
        }
        filename = render_filename_template(settings["filename_template"], values)
        if (dest / filename).exists():
            print(f"ERROR: destination file already exists: {dest / filename}", file=sys.stderr)
            print("Use --overwrite rename or --overwrite overwrite.", file=sys.stderr)
            return 1

    task = Task(url, video_id, {}, plan)
    task.dest_dir = str(dest)
    task.title = info.get("title") or ""
    bus = EventBus()
    queue, _ = bus.subscribe(task.id)

    def printer() -> None:
        last_line = ""
        while True:
            try:
                event = queue.get(timeout=0.5)
            except Exception:
                if task.status in ("completed", "failed", "cancelled"):
                    break
                continue
            line = f"[{event.get('percent', 0):5.1f}%] {event.get('phase', '')} {event.get('message', '')}".strip()
            if line != last_line:
                print(line, file=sys.stderr)
                last_line = line
            if event.get("status") in ("completed", "failed", "cancelled"):
                break

    thread = threading.Thread(target=printer, daemon=True)
    thread.start()

    try:
        result = perform_download(task, settings, bus, dest, overwrite_policy=policy)
    except DownloadCancelled:
        print("Cancelled.", file=sys.stderr)
        return 130
    except AppError as exc:
        print(f"ERROR [{exc.code}]: {exc.message}", file=sys.stderr)
        if exc.hint:
            print(f"HINT: {exc.hint}", file=sys.stderr)
        if exc.details:
            print(exc.details, file=sys.stderr)
        if task.temp_dir and not args.keep_temp:
            print(f"Temporary files kept at: {task.temp_dir}", file=sys.stderr)
        return 1
    finally:
        thread.join(timeout=2)

    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="YT-DLP PRO engine harness")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("check", help="Report dependency status")

    info = sub.add_parser("info", help="Extract metadata and show the plan")
    info.add_argument("url")
    _add_plan_args(info)
    info.set_defaults(func=cmd_info)

    dl = sub.add_parser("download", help="Download a video/audio")
    dl.add_argument("url")
    _add_plan_args(dl)
    dl.add_argument("--dest", default="", help="Destination folder")
    dl.add_argument("--overwrite", choices=["fail", "rename", "overwrite"], default="fail")
    dl.add_argument("--keep-temp", action="store_true")
    dl.set_defaults(func=cmd_download)

    args = parser.parse_args()
    try:
        return args.func(args)
    except AppError as exc:
        print(f"ERROR [{exc.code}]: {exc.message}", file=sys.stderr)
        if exc.hint:
            print(f"HINT: {exc.hint}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


def _add_plan_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--type", choices=["video", "mp3", "m4a"], default="video")
    parser.add_argument("--quality", default="best", help="best or a height such as 1080")
    parser.add_argument("--mode", choices=["best", "mp4", "reencode"], default="best")
    parser.add_argument("--audio-quality", choices=["best", "high", "medium", "low"], default="best")


if __name__ == "__main__":
    sys.exit(main())
