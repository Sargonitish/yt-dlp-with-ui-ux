"""Packaging and frozen-build helper tests (offline)."""
from __future__ import annotations

import os
import sys

import pytest

import core.system as system
from core import folder_picker


def _make_executable(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def test_bundled_executable_prefers_meipass_bin(monkeypatch, tmp_path):
    bundle = tmp_path / "_MEI123"
    tool = _make_executable(bundle / "bin" / "ffmpeg")

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "YT-DLP-PRO.exe"))
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)

    assert system._bundled_executable("ffmpeg") == str(tool)


def test_bundled_executable_finds_tool_next_to_exe(monkeypatch, tmp_path):
    tool = _make_executable(tmp_path / "deno")

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "YT-DLP-PRO"))
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)

    assert system._bundled_executable("deno") == str(tool)


def test_find_executable_prefers_bundled_tool(monkeypatch):
    monkeypatch.setattr(system, "_bundled_executable", lambda name: f"/bundle/{name}")
    monkeypatch.setattr(system.shutil, "which", lambda name: f"/usr/bin/{name}")

    assert system.find_executable("ffmpeg") == "/bundle/ffmpeg"


def test_update_ytdlp_is_disabled_in_frozen_build(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(system, "get_ytdlp_version", lambda: "2026.11.24")

    result = system.update_ytdlp()

    assert result["ok"] is False
    assert "packaged build" in result["output"]
    assert result["version"] == "2026.11.24"


def test_picker_argv_strips_launcher_flag():
    assert folder_picker._picker_argv(
        ["YT-DLP-PRO.exe", "--folder-picker", "/home/user/Videos"]
    ) == ["YT-DLP-PRO.exe", "/home/user/Videos"]
    assert folder_picker._picker_argv(["YT-DLP-PRO.exe", "/home/user/Videos"]) == [
        "YT-DLP-PRO.exe",
        "/home/user/Videos",
    ]
    assert folder_picker._picker_argv(["YT-DLP-PRO.exe"]) == ["YT-DLP-PRO.exe"]


@pytest.mark.skipif(os.name == "nt", reason="POSIX executable bit is required")
def test_bundled_executable_rejects_non_executable(monkeypatch, tmp_path):
    bundle = tmp_path / "_MEI123"
    tool = bundle / "bin" / "ffmpeg"
    tool.parent.mkdir(parents=True)
    tool.write_text("not executable", encoding="utf-8")
    tool.chmod(0o644)

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "YT-DLP-PRO"))
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)

    assert system._bundled_executable("ffmpeg") is None
