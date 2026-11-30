"""PyInstaller entry point for the YT-DLP PRO desktop build.

Double-clicking the packaged executable starts the local Flask server and
opens the browser. The console window stays open so the app can be stopped
with Ctrl+C and so startup problems are visible.
"""
from __future__ import annotations

import sys
import traceback
from pathlib import Path


def _log_file() -> Path | None:
    if not getattr(sys, "frozen", False):
        return None
    try:
        from config import APP_HOME

        log_dir = APP_HOME / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        return log_dir / "app.log"
    except Exception:
        return None


def _show_error(message: str) -> None:
    if sys.platform.startswith("win"):
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(0, message, "YT-DLP PRO", 0x10)
            return
        except Exception:
            pass
    print(message, file=sys.stderr)


def main() -> None:
    # The folder picker runs as a short-lived copy of this executable. Handle it
    # before importing Flask/yt-dlp so the dialog opens quickly.
    if "--folder-picker" in sys.argv:
        from core.folder_picker import run_picker_cli

        run_picker_cli()
        return

    log_path = _log_file()
    if log_path:
        try:
            log = open(log_path, "a", encoding="utf-8", buffering=1)
            if sys.stdout is None:
                sys.stdout = log
            if sys.stderr is None:
                sys.stderr = log
        except OSError:
            pass

    try:
        from app import main as run_app

        run_app()
    except SystemExit:
        raise
    except KeyboardInterrupt:
        pass
    except Exception:
        message = "YT-DLP PRO could not start.\n\n" + traceback.format_exc()
        _show_error(message)
        raise


if __name__ == "__main__":
    main()
