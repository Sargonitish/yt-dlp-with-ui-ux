"""Security helpers: URL/host/path validation, CSRF tokens, filename sanitizing."""
from __future__ import annotations

import hmac
import os
import re
import secrets
import shutil
import unicodedata
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from config import (
    ALLOWED_HOSTS,
    ALLOWED_TEMPLATE_FIELDS,
    MAX_FILENAME_LENGTH,
    PROTECTED_PATHS_POSIX,
    PROTECTED_PATHS_WINDOWS,
    RESERVED_WINDOWS_NAMES,
    YOUTUBE_HOSTS,
)

VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
_TEMPLATE_FIELD_RE = re.compile(r"%\(([a-zA-Z0-9_]+)\)s")


class ValidationError(ValueError):
    """Raised when user input fails validation."""

    def __init__(self, message: str, code: str = "invalid_input"):
        super().__init__(message)
        self.message = message
        self.code = code


# --------------------------------------------------------------------------
# CSRF token
# --------------------------------------------------------------------------
def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def tokens_match(expected: str, provided: str | None) -> bool:
    if not provided or not expected:
        return False
    return hmac.compare_digest(expected, provided)


# --------------------------------------------------------------------------
# Host / origin checks
# --------------------------------------------------------------------------
def host_is_allowed(host_header: str | None, port: int) -> bool:
    """Accept only 127.0.0.1:<port> and localhost:<port>."""
    if not host_header:
        return False
    host = host_header.strip().lower()
    if host.startswith("["):
        return False  # no IPv6 literals
    if ":" in host:
        name, _, port_text = host.rpartition(":")
        if not port_text.isdigit():
            return False
        if int(port_text) != int(port):
            return False
    else:
        name = host
    return name in ALLOWED_HOSTS


def origin_is_allowed(origin: str | None, port: int) -> bool:
    """Check an Origin/Referer URL points at this local server."""
    if not origin:
        return True
    try:
        parts = urlsplit(origin)
    except ValueError:
        return False
    if parts.scheme not in ("http", "https"):
        return False
    if parts.hostname not in ALLOWED_HOSTS:
        return False
    if parts.port is not None and parts.port != int(port):
        return False
    return True


# --------------------------------------------------------------------------
# YouTube URL validation
# --------------------------------------------------------------------------
def validate_youtube_url(raw_url: str | None) -> tuple[str, str]:
    """Validate a user-supplied YouTube URL.

    Returns (normalized_url, video_id). Raises ValidationError otherwise.
    Rejects userinfo tricks, unexpected hosts, ports and schemes.
    """
    if not raw_url or not isinstance(raw_url, str):
        raise ValidationError("Please enter a YouTube URL.", "invalid_url")
    raw_url = raw_url.strip()
    if len(raw_url) > 2048:
        raise ValidationError("That URL is too long.", "invalid_url")
    if not raw_url:
        raise ValidationError("Please enter a YouTube URL.", "invalid_url")
    if "://" not in raw_url:
        raw_url = "https://" + raw_url

    try:
        parts = urlsplit(raw_url)
    except ValueError:
        raise ValidationError("That does not look like a valid URL.", "invalid_url")

    if parts.scheme.lower() != "https":
        raise ValidationError("Only https:// YouTube links are accepted.", "invalid_url")
    if parts.username or parts.password:
        raise ValidationError("That URL contains credentials and is not allowed.", "invalid_url")
    try:
        explicit_port = parts.port
    except ValueError:
        raise ValidationError("That URL has an invalid port.", "invalid_url")
    if explicit_port is not None:
        raise ValidationError("URLs with explicit ports are not allowed.", "invalid_url")

    host = (parts.hostname or "").lower().rstrip(".")
    if host not in YOUTUBE_HOSTS:
        raise ValidationError(
            "Only youtube.com, m.youtube.com, music.youtube.com and youtu.be links are supported.",
            "unsupported_host",
        )

    video_id = None
    segments = [seg for seg in parts.path.split("/") if seg]

    if host == "youtu.be":
        if segments:
            video_id = segments[0]
    else:
        query = parse_qs(parts.query)
        if segments[:1] == ["watch"]:
            video_id = (query.get("v") or [None])[0]
        elif segments[:2] and segments[0] in ("shorts", "embed", "live", "v"):
            video_id = segments[1]
        elif segments[:1] == ["watch"]:
            video_id = (query.get("v") or [None])[0]

    if not video_id or not VIDEO_ID_RE.match(video_id):
        raise ValidationError(
            "Could not find a video ID in that URL. Paste a single video link.",
            "invalid_video_id",
        )

    return f"https://www.youtube.com/watch?v={video_id}", video_id


def is_playlist_url(raw_url: str | None) -> bool:
    """Detect a URL that is clearly a playlist-only link."""
    if not raw_url:
        return False
    try:
        parts = urlsplit(raw_url if "://" in raw_url else "https://" + raw_url)
    except ValueError:
        return False
    segments = [s for s in parts.path.split("/") if s]
    query = parse_qs(parts.query)
    if segments[:1] == ["playlist"]:
        return True
    if "list" in query and "v" not in query:
        return True
    return False


# --------------------------------------------------------------------------
# Filename handling
# --------------------------------------------------------------------------
def sanitize_filename(name: str, max_length: int = MAX_FILENAME_LENGTH) -> str:
    """Make an arbitrary string safe as a single file name."""
    if not name:
        return "download"
    name = unicodedata.normalize("NFC", str(name))
    name = _CONTROL_RE.sub("", name)
    name = name.replace("/", "_").replace("\\", "_").replace(":", " -")
    name = name.replace("\x00", "")
    # Windows-forbidden characters
    for ch in '<>:"|?*':
        name = name.replace(ch, "_")
    name = " ".join(name.split())  # collapse whitespace
    name = name.strip().strip(".").strip()
    name = name.replace("..", "_")
    name = name.strip(" .")

    stem, dot, ext = name.rpartition(".")
    if not dot or len(ext) > 10:
        stem, ext = name, ""
    else:
        ext = "." + ext

    if stem.upper() in RESERVED_WINDOWS_NAMES:
        stem = "_" + stem
    if not stem:
        stem = "download"

    allowed = max_length - len(ext)
    if allowed < 8:
        allowed = 8
    if len(stem) > allowed:
        stem = stem[:allowed].rstrip(" .")
    return (stem + ext) or "download"


def render_filename_template(template: str, values: dict, fallback: str = "download") -> str:
    """Render a yt-dlp style filename template with sanitized values.

    Only a small allow-list of fields is supported. Unknown fields are removed.
    """
    if not template or not isinstance(template, str):
        template = "%(title)s [%(id)s].%(ext)s"
    unknown = {m for m in _TEMPLATE_FIELD_RE.findall(template) if m not in ALLOWED_TEMPLATE_FIELDS}
    for field in unknown:
        template = template.replace(f"%({field})s", "")
    safe_values = {k: sanitize_filename(str(values.get(k, "")), 120) if values.get(k) else "" for k in ALLOWED_TEMPLATE_FIELDS}
    try:
        rendered = template % safe_values
    except (KeyError, TypeError, ValueError):
        rendered = fallback
    rendered = rendered.replace("%(", "").replace(")s", "")
    return sanitize_filename(rendered)


def template_preview(template: str) -> str:
    sample = {
        "title": "Example Video Title",
        "id": "dQw4w9WgXcQ",
        "uploader": "Example Channel",
        "upload_date": "20260101",
        "resolution": "2160p",
        "ext": "mkv",
        "duration": "213",
        "channel": "Example Channel",
    }
    return render_filename_template(template, sample)


def validate_filename_template(template: str) -> str:
    if not isinstance(template, str) or not template.strip():
        raise ValidationError("Filename template cannot be empty.", "invalid_template")
    if len(template) > 300:
        raise ValidationError("Filename template is too long.", "invalid_template")
    if ".." in template or "/" in template or "\\" in template:
        raise ValidationError("Filename template must not contain path separators.", "invalid_template")
    fields = set(_TEMPLATE_FIELD_RE.findall(template))
    if not fields:
        raise ValidationError("Filename template must contain at least one %(field)s.", "invalid_template")
    unknown = fields - ALLOWED_TEMPLATE_FIELDS
    if unknown:
        raise ValidationError(
            "Unsupported template fields: " + ", ".join(sorted(unknown)),
            "invalid_template",
        )
    if "%(ext)s" not in template:
        raise ValidationError("Filename template must end with .%(ext)s.", "invalid_template")
    return template


# --------------------------------------------------------------------------
# Path handling
# --------------------------------------------------------------------------
def resolve_path(raw: str) -> Path:
    if not isinstance(raw, str) or not raw.strip():
        raise ValidationError("A folder path is required.", "invalid_path")
    try:
        path = Path(os.path.expanduser(raw.strip())).resolve(strict=False)
    except (OSError, RuntimeError):
        raise ValidationError("That path could not be resolved.", "invalid_path")
    return path


def is_within(child: Path, parent: Path) -> bool:
    try:
        child = child.resolve(strict=False)
        parent = parent.resolve(strict=False)
        return os.path.commonpath([str(child), str(parent)]) == str(parent)
    except (ValueError, OSError):
        return False


def _windows_path_is_protected(path: str) -> bool:
    """Match Windows protected folders without blocking the whole drive.

    ``C:\\`` is a drive root: only the root itself is protected. Folder
    entries such as ``C:\\Windows`` protect the folder and its children.
    """
    win = path.replace("/", "\\").lower().rstrip("\\")
    for protected in PROTECTED_PATHS_WINDOWS:
        base = protected.replace("/", "\\").lower().rstrip("\\")
        if win == base:
            return True
        if not base.endswith(":") and win.startswith(base + "\\"):
            return True
    return False


def is_protected_path(path: Path) -> bool:
    resolved = path.resolve(strict=False)
    normalized = str(resolved).replace("\\", "/").rstrip("/") or "/"
    candidates = {p.rstrip("/") or "/" for p in PROTECTED_PATHS_POSIX}
    if normalized in candidates:
        return True
    for protected in candidates:
        if protected != "/" and normalized.startswith(protected + "/"):
            return True
    if os.name == "nt" and _windows_path_is_protected(str(resolved)):
        return True
    return False


def validate_destination_folder(raw: str, min_free_bytes: int = 0) -> Path:
    """Validate a destination folder and return its resolved path."""
    path = resolve_path(raw)
    if is_protected_path(path):
        raise ValidationError(
            "That is a protected system location. Choose a normal folder such as your Downloads.",
            "protected_path",
        )
    if not path.exists():
        raise ValidationError("That folder does not exist.", "missing_folder")
    if not path.is_dir():
        raise ValidationError("That path is not a folder.", "not_a_folder")
    if not os.access(path, os.W_OK | os.X_OK):
        raise ValidationError("That folder is not writable.", "permission_denied")

    # Probe write access for real (access() is not reliable on some mounts).
    probe = path / f".ytdlp_pro_write_test_{secrets.token_hex(4)}"
    try:
        with open(probe, "xb") as fh:
            fh.write(b"ok")
    except OSError:
        raise ValidationError("That folder is not writable.", "permission_denied")
    finally:
        try:
            probe.unlink(missing_ok=True)
        except OSError:
            pass

    if min_free_bytes:
        free = shutil.disk_usage(path).free
        if free < min_free_bytes:
            raise ValidationError(
                "Not enough free space in the destination folder.",
                "insufficient_space",
            )
    return path


def validate_subpath(path: Path, root: Path) -> Path:
    """Ensure path stays inside root (path-traversal guard)."""
    resolved = path.resolve(strict=False)
    if not is_within(resolved, root):
        raise ValidationError("Resolved path escapes the allowed directory.", "path_traversal")
    return resolved


def safe_join(directory: Path, filename: str) -> Path:
    name = sanitize_filename(filename)
    target = (directory / name).resolve(strict=False)
    if not is_within(target, directory):
        raise ValidationError("Unsafe output filename.", "path_traversal")
    return target
