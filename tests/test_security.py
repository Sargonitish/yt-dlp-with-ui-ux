"""Offline unit tests for security helpers."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from core.security import (
    ValidationError,
    _windows_path_is_protected,
    is_playlist_url,
    is_protected_path,
    is_within,
    render_filename_template,
    safe_join,
    sanitize_filename,
    template_preview,
    validate_destination_folder,
    validate_filename_template,
    validate_youtube_url,
)

VALID_ID = "dQw4w9WgXcQ"


@pytest.mark.parametrize(
    "url",
    [
        f"https://www.youtube.com/watch?v={VALID_ID}",
        f"https://youtube.com/watch?v={VALID_ID}&t=30",
        f"https://youtu.be/{VALID_ID}",
        f"https://m.youtube.com/watch?v={VALID_ID}",
        f"https://music.youtube.com/watch?v={VALID_ID}",
        f"https://www.youtube.com/shorts/{VALID_ID}",
        f"https://www.youtube.com/embed/{VALID_ID}",
        f"https://www.youtube.com/live/{VALID_ID}",
        f"youtu.be/{VALID_ID}",
    ],
)
def test_valid_youtube_urls(url):
    normalized, video_id = validate_youtube_url(url)
    assert video_id == VALID_ID
    assert normalized == f"https://www.youtube.com/watch?v={VALID_ID}"


@pytest.mark.parametrize(
    "url",
    [
        "",
        "not a url",
        f"http://www.youtube.com/watch?v={VALID_ID}",
        f"https://evil.com/watch?v={VALID_ID}",
        f"https://youtube.com@evil.com/watch?v={VALID_ID}",
        f"https://www.youtube.com:8080/watch?v={VALID_ID}",
        "https://www.youtube.com/watch?v=short",
        f"https://www.youtube.com/playlist?list=PL123",
        "https://www.youtube.com/watch?v=" + "x" * 500,
        "javascript:alert(1)",
        "file:///etc/passwd",
        f"https://user:pass@youtube.com/watch?v={VALID_ID}",
    ],
)
def test_invalid_youtube_urls(url):
    with pytest.raises(ValidationError):
        validate_youtube_url(url)


def test_playlist_detection():
    assert is_playlist_url("https://www.youtube.com/playlist?list=PL123")
    assert is_playlist_url("https://www.youtube.com/watch?list=PL123")
    assert not is_playlist_url(f"https://www.youtube.com/watch?v={VALID_ID}&list=PL123")
    assert not is_playlist_url(f"https://youtu.be/{VALID_ID}")


def test_sanitize_filename():
    assert sanitize_filename("normal video.mkv") == "normal video.mkv"
    assert "/" not in sanitize_filename("a/b/c.mp4")
    assert "\\" not in sanitize_filename("a\\b.mp4")
    assert ":" not in sanitize_filename("a:b.mp4")
    assert sanitize_filename("CON") == "_CON"
    assert sanitize_filename("CON.txt") == "_CON.txt"
    assert sanitize_filename("trailing... ") == "trailing"
    assert sanitize_filename("\x00\x01bad\nname.mp4") == "badname.mp4"
    assert len(sanitize_filename("x" * 500 + ".mp4")) <= 180
    assert sanitize_filename("") == "download"
    assert sanitize_filename("...") == "download"


def test_template_validation_and_preview():
    template = "%(title)s [%(id)s].%(ext)s"
    assert validate_filename_template(template) == template
    preview = template_preview(template)
    assert "Example Video Title" in preview
    assert preview.endswith(".mkv")

    with pytest.raises(ValidationError):
        validate_filename_template("no fields here")
    with pytest.raises(ValidationError):
        validate_filename_template("%(title)s.%(unknown)s.%(ext)s")
    with pytest.raises(ValidationError):
        validate_filename_template("%(title)s/%(id)s.%(ext)s")
    with pytest.raises(ValidationError):
        validate_filename_template("%(title)s.%(id)s")


def test_render_filename_template_is_safe():
    rendered = render_filename_template(
        "%(title)s [%(id)s].%(ext)s",
        {"title": "../../etc/passwd", "id": VALID_ID, "ext": "mkv"},
    )
    assert "/" not in rendered
    assert ".." not in rendered
    assert rendered.endswith(".mkv")


def test_path_guards(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    inside = root / "file.txt"
    inside.write_text("x")
    assert is_within(inside, root)
    assert not is_within(tmp_path / "outside.txt", root)

    joined = safe_join(root, "../../escape.txt")
    assert is_within(joined, root)

    assert is_protected_path(Path("/etc"))
    assert is_protected_path(Path("/"))
    assert not is_protected_path(root)


def test_windows_path_guards_allow_user_folders():
    # A drive root is protected, but normal folders on that drive are not.
    assert _windows_path_is_protected("C:\\")
    assert _windows_path_is_protected("c:/")
    assert _windows_path_is_protected("C:\\Windows")
    assert _windows_path_is_protected("C:\\Windows\\System32")
    assert _windows_path_is_protected("C:\\Program Files\\App")
    assert _windows_path_is_protected("C:\\ProgramData")

    assert not _windows_path_is_protected("C:\\Users\\nitish\\Downloads")
    assert not _windows_path_is_protected("C:\\Users\\nitish\\Downloads\\YT-DLP PRO")
    assert not _windows_path_is_protected("D:\\downloads")
    assert not _windows_path_is_protected("C:\\WindowsApps")


def test_validate_destination_folder(tmp_path: Path):
    folder = tmp_path / "downloads"
    folder.mkdir()
    assert validate_destination_folder(str(folder)) == folder.resolve()

    with pytest.raises(ValidationError):
        validate_destination_folder(str(tmp_path / "missing"))
    with pytest.raises(ValidationError):
        validate_destination_folder("/")
    with pytest.raises(ValidationError):
        validate_destination_folder("")


def test_validate_destination_rejects_file(tmp_path: Path):
    file_path = tmp_path / "a.txt"
    file_path.write_text("x")
    with pytest.raises(ValidationError):
        validate_destination_folder(str(file_path))
