"""Native folder picker.

The dialog always runs in a short-lived child process, never inside a Flask
worker thread or the server process.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from config import FOLDER_PICKER_TIMEOUT, IS_WINDOWS
from core.system import find_executable

PICKER_SCRIPT = r"""
import json
import os
import shutil
import subprocess
import sys

initial = sys.argv[1] if len(sys.argv) > 1 else ""
title = "Choose a download folder"

def emit(path):
    sys.stdout.write(json.dumps({"path": path}))
    sys.stdout.flush()
    sys.exit(0)

def cancelled():
    sys.stdout.write(json.dumps({"cancelled": True}))
    sys.stdout.flush()
    sys.exit(2)

def failed(message):
    sys.stderr.write(message)
    sys.stderr.flush()
    sys.exit(3)

# 1) tkinter (works on Windows/macOS and Linux with a display)
try:
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes("-topmost", True)
    except Exception:
        pass
    root.update_idletasks()
    kwargs = {"title": title, "mustexist": True}
    if initial and os.path.isdir(initial):
        kwargs["initialdir"] = initial
    chosen = filedialog.askdirectory(**kwargs)
    root.destroy()
    if chosen:
        emit(os.path.abspath(chosen))
    cancelled()
except SystemExit:
    raise
except Exception as exc:
    tk_error = str(exc)
else:
    tk_error = ""

# 2) zenity
zenity = shutil.which("zenity")
if zenity:
    cmd = [zenity, "--file-selection", "--directory", "--title", title]
    if initial and os.path.isdir(initial):
        cmd += ["--filename", initial.rstrip(os.sep) + os.sep]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode == 0 and proc.stdout.strip():
        emit(proc.stdout.strip())
    if proc.returncode == 1:
        cancelled()
    tk_error = (tk_error + " | zenity failed: " + (proc.stderr or "").strip()).strip()

# 3) kdialog
kdialog = shutil.which("kdialog")
if kdialog:
    cmd = [kdialog, "--getexistingdirectory", initial if os.path.isdir(initial) else os.path.expanduser("~")]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode == 0 and proc.stdout.strip():
        emit(proc.stdout.strip())
    if proc.returncode == 1:
        cancelled()

failed(tk_error or "No graphical folder picker available (tkinter, zenity or kdialog).")
"""


class FolderPickerError(RuntimeError):
    pass


def pick_folder(initial_dir: str | None = None) -> str | None:
    """Open a native folder dialog.

    Returns the chosen path, or None if the user cancelled.
    Raises FolderPickerError when no dialog backend is available.
    """
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    cmd = [sys.executable, "-c", PICKER_SCRIPT, initial_dir or ""]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=FOLDER_PICKER_TIMEOUT,
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise FolderPickerError("The folder dialog timed out. Enter the path manually.")
    except OSError as exc:
        raise FolderPickerError(f"Could not launch the folder dialog: {exc}")

    output = (proc.stdout or "").strip()
    if proc.returncode == 0 and output:
        try:
            payload = json.loads(output.splitlines()[-1])
        except json.JSONDecodeError:
            raise FolderPickerError("The folder dialog returned an unexpected response.")
        path = payload.get("path")
        if path and Path(path).is_dir():
            return str(Path(path).resolve())
        raise FolderPickerError("The selected folder no longer exists.")

    if proc.returncode == 2:
        return None

    detail = (proc.stderr or "").strip()
    if not detail:
        detail = "No graphical folder picker is available. Enter the path manually."
    raise FolderPickerError(detail)
