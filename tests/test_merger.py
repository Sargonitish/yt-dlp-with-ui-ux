"""Integration tests for verification, re-encode and safe moves (offline)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from config import FFMPEG
from downloader.errors import AppError
from downloader.merger import (
    convert_to_mp4,
    find_output_file,
    move_to_destination,
    reencode_to_mp4,
    unique_filename,
    verify_media,
)

pytestmark = pytest.mark.skipif(not shutil.which(FFMPEG), reason="FFmpeg is required")


def make_video(path: Path, seconds: int = 2) -> Path:
    cmd = [
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
        "-t", str(seconds),
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        str(path),
    ]
    subprocess.run(cmd, check=True, timeout=120)
    return path


def make_audio(path: Path, seconds: int = 2) -> Path:
    cmd = [
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
        "-t", str(seconds), "-c:a", "aac", str(path),
    ]
    subprocess.run(cmd, check=True, timeout=120)
    return path


def test_verify_video(tmp_path: Path):
    video = make_video(tmp_path / "video.mp4")
    info = verify_media(video, "video", expected_duration=2)
    assert info["width"] == 320
    assert info["height"] == 240
    assert info["video_codec"] == "h264"
    assert info["audio_codec"] == "aac"
    assert info["size"] > 0


def test_verify_audio_only(tmp_path: Path):
    audio = make_audio(tmp_path / "audio.m4a")
    info = verify_media(audio, "mp3", expected_duration=2)
    assert info["audio_codec"] == "aac"


def test_verify_rejects_duration_mismatch(tmp_path: Path):
    video = make_video(tmp_path / "video.mp4", seconds=2)
    with pytest.raises(AppError) as excinfo:
        verify_media(video, "video", expected_duration=60)
    assert excinfo.value.code == "verification_failed"


def test_verify_rejects_empty_file(tmp_path: Path):
    empty = tmp_path / "empty.mp4"
    empty.write_bytes(b"")
    with pytest.raises(AppError):
        verify_media(empty, "video")


def test_find_output_file_ignores_partials(tmp_path: Path):
    (tmp_path / "video.mp4.part").write_bytes(b"x" * 10)
    (tmp_path / "thumb.jpg").write_bytes(b"x" * 10)
    (tmp_path / "video.mp4").write_bytes(b"x" * 100)
    (tmp_path / "audio.m4a").write_bytes(b"x" * 50)
    assert find_output_file(tmp_path).name == "video.mp4"


def test_move_to_destination(tmp_path: Path):
    src = tmp_path / "src.mkv"
    src.write_bytes(b"hello")
    dest = tmp_path / "dest"
    dest.mkdir()
    final = move_to_destination(src, dest, "final.mkv", policy="fail")
    assert final == dest / "final.mkv"
    assert final.read_bytes() == b"hello"
    assert not src.exists()


def test_move_conflict_policies(tmp_path: Path):
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "final.mkv").write_bytes(b"old")

    src = tmp_path / "src.mkv"
    src.write_bytes(b"new")
    with pytest.raises(FileExistsError):
        move_to_destination(src, dest, "final.mkv", policy="fail")

    renamed = move_to_destination(src, dest, "final.mkv", policy="rename")
    assert renamed.name == "final (1).mkv"
    assert renamed.read_bytes() == b"new"

    src2 = tmp_path / "src2.mkv"
    src2.write_bytes(b"newest")
    overwritten = move_to_destination(src2, dest, "final.mkv", policy="overwrite")
    assert overwritten.read_bytes() == b"newest"


def test_unique_filename(tmp_path: Path):
    (tmp_path / "a.mkv").write_bytes(b"x")
    assert unique_filename(tmp_path, "a.mkv").name == "a (1).mkv"
    assert unique_filename(tmp_path, "b.mkv").name == "b.mkv"


def test_reencode_to_mp4(tmp_path: Path):
    src = make_video(tmp_path / "src.mp4", seconds=1)
    dst = tmp_path / "out.mp4"
    progress: list[float] = []
    reencode_to_mp4(src, dst, duration=1, progress_cb=progress.append)
    assert dst.exists() and dst.stat().st_size > 0
    info = verify_media(dst, "video", expected_duration=1)
    assert info["video_codec"] == "h264"
    assert progress and progress[-1] == 100.0


def make_codec_video(path: Path, vcodec: str, acodec: str) -> Path:
    cmd = [
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
        "-t", "1", "-c:v", vcodec, "-c:a", acodec, "-shortest", str(path),
    ]
    subprocess.run(cmd, check=True, timeout=120)
    return path


def test_convert_to_mp4_copy_preserves_streams(tmp_path: Path):
    src = make_video(tmp_path / "src.mkv", seconds=1)
    dst = tmp_path / "copy.mp4"
    convert_to_mp4(src, dst, "copy", duration=1)
    info = verify_media(dst, "video", expected_duration=1)
    assert info["video_codec"] == "h264"
    assert info["audio_codec"] == "aac"


def test_convert_to_mp4_reencodes_audio_only(tmp_path: Path):
    src = make_codec_video(tmp_path / "h264-opus.mkv", "libx264", "libopus")
    dst = tmp_path / "audio.mp4"
    convert_to_mp4(src, dst, "audio", duration=1)
    info = verify_media(dst, "video", expected_duration=1)
    assert info["video_codec"] == "h264"
    assert info["audio_codec"] == "aac"


def test_convert_to_mp4_transcodes_incompatible_video(tmp_path: Path):
    src = make_codec_video(tmp_path / "vp9-opus.mkv", "libvpx-vp9", "libopus")
    dst = tmp_path / "transcode.mp4"
    convert_to_mp4(src, dst, "transcode", duration=1)
    info = verify_media(dst, "video", expected_duration=1)
    assert info["video_codec"] == "h264"
    assert info["audio_codec"] == "aac"
