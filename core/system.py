"""System integration: dependency checks, disk space, opening files, cleanup."""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

from config import (
    FFPROBE,
    FFMPEG,
    IS_MAC,
    IS_WINDOWS,
    TEMP_DIR,
    TEMP_ORPHAN_MAX_AGE_HOURS,
    YTDLP_OLD_DAYS,
    YTDLP_STALE_DAYS,
)

INSTALL_HINTS = {
    "ffmpeg": {
        "linux": "sudo apt update && sudo apt install -y ffmpeg",
        "darwin": "brew install ffmpeg",
        "win32": "winget install Gyan.FFmpeg   (or: choco install ffmpeg)",
    },
    "deno": {
        "linux": "curl -fsSL https://deno.land/install.sh | sh",
        "darwin": "brew install deno",
        "win32": "winget install DenoLand.Deno   (or: choco install deno)",
    },
    "node": {
        "linux": "sudo apt install -y nodejs   (or install from nodejs.org)",
        "darwin": "brew install node",
        "win32": "winget install OpenJS.NodeJS.LTS",
    },
    "tkinter": {
        "linux": "sudo apt install -y python3-tk",
        "darwin": "python.org installers include Tk; otherwise: brew install python-tk",
        "win32": "Reinstall Python from python.org and enable tcl/tk",
    },
    "zenity": {
        "linux": "sudo apt install -y zenity",
        "darwin": "not required",
        "win32": "not required",
    },
}


def platform_key() -> str:
    if IS_WINDOWS:
        return "win32"
    if IS_MAC:
        return "darwin"
    return "linux"


def install_hint(tool: str) -> str:
    return INSTALL_HINTS.get(tool, {}).get(platform_key(), "")


def _bundled_executable(name: str) -> str | None:
    """Find FFmpeg/Deno/etc. shipped next to the app or inside a PyInstaller bundle."""
    roots: list[Path] = []
    if getattr(sys, "frozen", False):
        roots.append(Path(sys.executable).resolve().parent)
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            roots.append(Path(meipass))
    else:
        roots.append(Path(__file__).resolve().parent.parent)

    names = [name]
    if IS_WINDOWS and not name.lower().endswith(".exe"):
        names.insert(0, f"{name}.exe")

    for root in roots:
        for folder in (root, root / "bin"):
            for filename in names:
                candidate = folder / filename
                if candidate.is_file() and (IS_WINDOWS or os.access(candidate, os.X_OK)):
                    return str(candidate)
    return None


def find_executable(name: str, configured: str | None = None) -> str | None:
    if configured:
        candidate = Path(configured).expanduser()
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    bundled = _bundled_executable(name)
    if bundled:
        return bundled
    return shutil.which(name)


def get_ytdlp_version() -> str | None:
    try:
        import yt_dlp  # noqa: WPS433 (runtime import)

        return getattr(yt_dlp.version, "__version__", None) or "unknown"
    except Exception:  # pragma: no cover - import failure
        return None


def ytdlp_age_days(version: str | None = None) -> int | None:
    version = version or get_ytdlp_version()
    if not version:
        return None
    parts = version.split(".")
    if len(parts) < 3:
        return None
    try:
        released = date(int(parts[0]), int(parts[1]), int(parts[2]))
    except ValueError:
        return None
    return max(0, (date.today() - released).days)


def _run_version(cmd: list[str]) -> str | None:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    text = (proc.stdout or proc.stderr or "").strip().splitlines()
    return text[0].strip() if text else None


def check_ffmpeg() -> dict:
    ffmpeg_path = find_executable(FFMPEG)
    ffprobe_path = find_executable(FFPROBE)
    return {
        "ffmpeg": {
            "available": bool(ffmpeg_path),
            "path": ffmpeg_path,
            "version": _run_version([ffmpeg_path, "-version"]) if ffmpeg_path else None,
            "install": install_hint("ffmpeg"),
        },
        "ffprobe": {
            "available": bool(ffprobe_path),
            "path": ffprobe_path,
            "version": _run_version([ffprobe_path, "-version"]) if ffprobe_path else None,
            "install": install_hint("ffmpeg"),
        },
    }


def check_js_runtime(preferred: str = "auto") -> dict:
    candidates: list[str] = []
    if preferred and preferred not in ("auto", ""):
        candidates.append(preferred)
    candidates += ["deno", "node"]

    seen = set()
    for name in candidates:
        path = find_executable(name)
        if not path or path in seen:
            continue
        seen.add(path)
        version = _run_version([path, "--version"])
        if version:
            return {
                "available": True,
                "name": name,
                "path": path,
                "version": version,
                "install": install_hint(name) if name in INSTALL_HINTS else "",
            }
    return {
        "available": False,
        "name": None,
        "path": None,
        "version": None,
        "install": install_hint("deno"),
    }


def check_tkinter() -> dict:
    try:
        import tkinter  # noqa: WPS433

        version = str(tkinter.TkVersion)
        available = True
    except Exception:
        version = None
        available = False
    has_display = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")) or IS_WINDOWS or IS_MAC
    return {
        "available": available,
        "version": version,
        "display": has_display,
        "usable": available and has_display,
        "install": install_hint("tkinter"),
    }


def check_zenity() -> dict:
    path = find_executable("zenity")
    return {"available": bool(path), "path": path, "install": install_hint("zenity")}


def dependency_status(js_runtime: str = "auto") -> dict:
    version = get_ytdlp_version()
    age = ytdlp_age_days(version)
    ffmpeg = check_ffmpeg()
    js = check_js_runtime(js_runtime)
    tk = check_tkinter()
    zenity = check_zenity()
    kdialog = find_executable("kdialog")

    warnings: list[str] = []
    if not version:
        warnings.append("yt-dlp Python module is not installed. Run: pip install -r requirements.txt")
    elif age is not None and age > YTDLP_STALE_DAYS:
        warnings.append(
            f"yt-dlp is {age} days old. YouTube may have changed; update it in Settings."
        )
    if not ffmpeg["ffmpeg"]["available"] or not ffmpeg["ffprobe"]["available"]:
        warnings.append("FFmpeg/FFprobe is missing. Downloading and merging will not work.")
    if not js["available"]:
        warnings.append("No JavaScript runtime (Deno/Node) found. YouTube extraction may fail.")

    return {
        "python": {
            "version": platform.python_version(),
            "executable": sys.executable,
            "platform": platform.platform(),
        },
        "ytdlp": {
            "available": bool(version),
            "version": version,
            "age_days": age,
            "stale": age is not None and age > YTDLP_STALE_DAYS,
            "very_old": age is not None and age > YTDLP_OLD_DAYS,
        },
        "ffmpeg": ffmpeg["ffmpeg"],
        "ffprobe": ffmpeg["ffprobe"],
        "js_runtime": js,
        "tkinter": tk,
        "zenity": zenity,
        "kdialog": {"available": bool(kdialog), "path": kdialog},
        "warnings": warnings,
        "ok": bool(version) and ffmpeg["ffmpeg"]["available"] and ffmpeg["ffprobe"]["available"],
    }


def free_space(path: Path | str) -> int:
    try:
        return shutil.disk_usage(str(path)).free
    except OSError:
        return 0


def human_size(num: float | int | None) -> str:
    if not num:
        return "0 B"
    num = float(num)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if num < 1024 or unit == "TB":
            return f"{num:.1f} {unit}" if unit != "B" else f"{int(num)} B"
        num /= 1024
    return f"{num:.1f} TB"


def open_path(path: str | Path) -> None:
    """Open a file or folder with the OS default handler (argument lists only)."""
    target = str(Path(path))
    if not os.path.exists(target):
        raise FileNotFoundError("That file or folder no longer exists.")
    if IS_WINDOWS:
        os.startfile(target)  # type: ignore[attr-defined]
        return
    opener = "open" if IS_MAC else "xdg-open"
    exe = find_executable(opener)
    if not exe:
        raise RuntimeError(f"{opener} is not available on this system.")
    subprocess.Popen(
        [exe, target],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        start_new_session=True,
    )


def clean_orphans(max_age_hours: int = TEMP_ORPHAN_MAX_AGE_HOURS) -> int:
    """Remove temp task directories older than max_age_hours."""
    removed = 0
    if not TEMP_DIR.exists():
        return 0
    cutoff = time.time() - max_age_hours * 3600
    for child in TEMP_DIR.iterdir():
        try:
            if child.is_dir() and child.stat().st_mtime < cutoff:
                shutil.rmtree(child, ignore_errors=True)
                removed += 1
        except OSError:
            continue
    return removed


def ytdlp_update_command() -> list[str]:
    return [sys.executable, "-m", "pip", "install", "--upgrade", "yt-dlp"]


def update_ytdlp(timeout: int = 180) -> dict:
    """Run pip to update yt-dlp. Returns {ok, output, version}."""
    if getattr(sys, "frozen", False):
        return {
            "ok": False,
            "output": (
                "This is a packaged build, so yt-dlp cannot be updated in place. "
                "Download a newer YT-DLP-PRO.exe to update yt-dlp."
            ),
            "version": get_ytdlp_version(),
        }
    cmd = ytdlp_update_command()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "output": str(exc), "version": get_ytdlp_version()}
    output = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    ok = proc.returncode == 0
    if ok:
        # The running process still has the old module loaded; report the on-disk version.
        on_disk = _run_version([sys.executable, "-m", "yt_dlp", "--version"])
        return {"ok": True, "output": output, "version": on_disk or get_ytdlp_version(), "restart_required": True}
    return {"ok": False, "output": output, "version": get_ytdlp_version()}
