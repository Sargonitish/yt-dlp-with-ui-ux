"""Central configuration and constants for YT-DLP PRO."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "YT-DLP PRO"
APP_SUBTITLE = "Your Local Video Downloader"
APP_VERSION = "1.0.0"

IS_WINDOWS = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"
FROZEN = bool(getattr(sys, "frozen", False))


def _resource_dir() -> Path:
    """Directory containing bundled static/templates assets."""
    if FROZEN:
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent


def _portable_mode() -> bool:
    """A portable build keeps its data next to the executable."""
    if not FROZEN:
        return False
    return (Path(sys.executable).resolve().parent / "portable.txt").is_file()


RESOURCE_DIR = _resource_dir()
BASE_DIR = RESOURCE_DIR
EXE_DIR = Path(sys.executable).resolve().parent if FROZEN else BASE_DIR
PORTABLE = _portable_mode()

if not FROZEN:
    APP_HOME = BASE_DIR
    DOWNLOADS_DIR = BASE_DIR / "downloads"
elif PORTABLE:
    APP_HOME = EXE_DIR
    DOWNLOADS_DIR = EXE_DIR / "downloads"
else:
    if IS_WINDOWS:
        _local = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
        APP_HOME = Path(_local) / "YT-DLP PRO"
    elif IS_MAC:
        APP_HOME = Path.home() / "Library" / "Application Support" / "YT-DLP PRO"
    else:
        APP_HOME = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "yt-dlp-pro"
    DOWNLOADS_DIR = Path.home() / "Downloads" / "YT-DLP PRO"

DATA_DIR = APP_HOME / "data"
TEMP_DIR = APP_HOME / "temp"
STATIC_DIR = RESOURCE_DIR / "static"
TEMPLATES_DIR = RESOURCE_DIR / "templates"
THUMB_CACHE_DIR = DATA_DIR / "thumbs"

SETTINGS_FILE = DATA_DIR / "settings.json"
HISTORY_FILE = DATA_DIR / "history.json"

HOST = "127.0.0.1"
DEFAULT_PORT = 5000

# Hosts accepted in the Host header (DNS-rebinding guard).
ALLOWED_HOSTS = {"127.0.0.1", "localhost"}

# Only these YouTube hosts are accepted for user input.
YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
}

# YouTube image hosts are the only remote hosts the server will fetch for thumbnails.
THUMBNAIL_HOSTS = {"i.ytimg.com", "img.youtube.com", "yt3.ggpht.com", "ytimg.com"}

DEFAULT_FILENAME_TEMPLATE = "%(title)s [%(id)s].%(ext)s"

ALLOWED_TEMPLATE_FIELDS = {
    "title",
    "id",
    "uploader",
    "upload_date",
    "resolution",
    "ext",
    "duration",
    "channel",
}

MAX_FILENAME_LENGTH = 180
MAX_HISTORY_ENTRIES = 1000
TEMP_ORPHAN_MAX_AGE_HOURS = 24
METADATA_CACHE_TTL_SECONDS = 600

# Seconds to wait for a native folder dialog subprocess.
FOLDER_PICKER_TIMEOUT = 300

# yt-dlp is considered stale after this many days.
YTDLP_STALE_DAYS = 30
# A version older than this is warned about more loudly.
YTDLP_OLD_DAYS = 90

# Rate limiting for metadata extraction (per session).
METADATA_RATE_LIMIT = 20  # requests
METADATA_RATE_WINDOW = 60  # seconds

# Maximum number of queued + active download tasks.
MAX_TASKS = 50

# Protected system locations that may never be used as a destination.
PROTECTED_PATHS_POSIX = {
    "/",
    "/etc",
    "/bin",
    "/sbin",
    "/lib",
    "/lib32",
    "/lib64",
    "/usr",
    "/boot",
    "/sys",
    "/proc",
    "/dev",
    "/run",
    "/root",
    "/var",
    "/snap",
}
PROTECTED_PATHS_WINDOWS = {
    "c:\\windows",
    "c:\\program files",
    "c:\\program files (x86)",
    "c:\\programdata",
    "c:\\",
}

RESERVED_WINDOWS_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

VIDEO_QUALITY_CHOICES = [
    ("best", "Best Available"),
    ("4320", "4320p (8K)"),
    ("2160", "2160p (4K)"),
    ("1440", "1440p (2K)"),
    ("1080", "1080p"),
    ("720", "720p"),
    ("480", "480p"),
    ("360", "360p"),
    ("240", "240p"),
    ("144", "144p"),
]

VIDEO_MODES = {
    "best": {
        "label": "Best Quality",
        "description": "Stream copy to MKV. Maximum resolution and fps. Requires VLC/mpv for AV1/VP9.",
        "container": "mkv",
    },
    "mp4": {
        "label": "MP4 Compatible",
        "description": "Prefer H.264/AAC, remux when possible, and re-encode only when the available codecs are not MP4-compatible. Plays everywhere.",
        "container": "mp4",
    },
    "reencode": {
        "label": "MP4 Re-encode (slow)",
        "description": "Transcode the best stream to H.264/AAC MP4. Long processing time and heavy CPU use.",
        "container": "mp4",
    },
}

AUDIO_QUALITY_CHOICES = [
    ("best", "Best Available"),
    ("high", "High"),
    ("medium", "Medium"),
    ("low", "Low"),
]

AUDIO_QUALITY_MAP = {
    # MP3: CBR kbps
    "mp3": {"best": "320", "high": "320", "medium": "192", "low": "128"},
    # M4A/AAC: "0" means stream copy when possible
    "m4a": {"best": "0", "high": "256", "medium": "160", "low": "128"},
}

DOWNLOAD_TYPES = {
    "video": "Video + Audio",
    "mp3": "Audio Only (MP3)",
    "m4a": "Audio Only (M4A)",
}

COOKIE_BROWSER_LABELS = {
    "none": "No browser cookies",
    "chromium": "Chromium",
    "chrome": "Chrome",
    "firefox": "Firefox",
}
COOKIE_BROWSERS = list(COOKIE_BROWSER_LABELS)

DEFAULT_SETTINGS = {
    "download_dir": str(DOWNLOADS_DIR),
    "video_mode": "best",
    "quality": "best",
    "audio_quality": "best",
    "download_type": "video",
    "max_concurrent": 2,
    "keep_temp_on_failure": False,
    "filename_template": DEFAULT_FILENAME_TEMPLATE,
    "cookies_browser": "none",
    "cookies_file": "",
    "js_runtime": "auto",
    "embed_thumbnail": False,
    "embed_metadata": False,
    "write_subs": False,
    "sub_langs": "en",
    "legal_ack": False,
}

# FFmpeg/FFprobe are invoked with argument lists only.
FFMPEG = os.environ.get("YTDLP_PRO_FFMPEG", "ffmpeg")
FFPROBE = os.environ.get("YTDLP_PRO_FFPROBE", "ffprobe")


def ensure_dirs() -> None:
    """Create runtime directories if they are missing."""
    for path in (DATA_DIR, TEMP_DIR, DOWNLOADS_DIR, THUMB_CACHE_DIR):
        path.mkdir(parents=True, exist_ok=True)
