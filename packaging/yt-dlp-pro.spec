# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Windows one-file YT-DLP PRO build.

Run from the project root:
    python -m PyInstaller --clean --noconfirm packaging/yt-dlp-pro.spec
"""
from __future__ import annotations

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

project_root = Path(SPECPATH).resolve().parent
bin_dir = project_root / "bin"

datas = [
    (str(project_root / "templates"), "templates"),
    (str(project_root / "static"), "static"),
    (str(project_root / "packaging" / "THIRD_PARTY_NOTICES.md"), "licenses"),
]
binaries: list[tuple[str, str]] = []
hiddenimports: list[str] = []

# FFmpeg, FFprobe and Deno are copied into bin/ by packaging/download_deps.ps1.
# Only known tools are bundled so unrelated files in bin/ are never packaged.
BUNDLED_TOOLS = ("ffmpeg", "ffprobe", "deno", "node")
for tool in BUNDLED_TOOLS:
    for suffix in ("", ".exe"):
        entry = bin_dir / f"{tool}{suffix}"
        if entry.is_file():
            binaries.append((str(entry), "bin"))

# yt-dlp loads extractors and the EJS solver dynamically. collect_all makes sure
# those modules and the solver's .js files survive packaging.
for package in ("yt_dlp", "yt_dlp_ejs"):
    try:
        pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    except Exception:
        continue
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

icon_path = project_root / "static" / "images" / "app.ico"
icon = str(icon_path) if sys.platform.startswith("win") and icon_path.is_file() else None

a = Analysis(
    [str(project_root / "launcher.py")],
    pathex=[str(project_root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "tests", "tkinter.test"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="YT-DLP-PRO",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    # UPX can corrupt bundled FFmpeg/Deno binaries and triggers antivirus
    # false positives, so leave compression off.
    upx=False,
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon,
)
