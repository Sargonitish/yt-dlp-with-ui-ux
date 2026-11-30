# Third-party notices

YT-DLP PRO bundles or invokes the following third-party components. This file
is provided for attribution and is not legal advice. Review the upstream
licenses before redistributing a packaged build.

## yt-dlp

- Project: https://github.com/yt-dlp/yt-dlp
- License: The Unlicense
- Use: video/audio extraction and downloading (Python package)

## yt-dlp-ejs

- Project: https://github.com/yt-dlp/ejs
- License: MIT (see the package metadata for details)
- Use: local JavaScript challenge solver used by yt-dlp

## FFmpeg / FFprobe

- Project: https://ffmpeg.org/
- Source: https://ffmpeg.org/download.html
- License: The Windows build downloaded by `packaging/download_deps.ps1`
  (Gyan.dev "release essentials") is a GPL build. FFmpeg is invoked as a
  separate executable, not linked into the application.
- Use: merging, remuxing, transcoding, and verifying output files

If you redistribute the bundled FFmpeg binaries, comply with the GPL, including
providing the corresponding source (or a written offer) and the license text.

## Deno

- Project: https://github.com/denoland/deno
- License: MIT
- Use: JavaScript runtime for yt-dlp's YouTube challenge solving

## Python, Flask, and Werkzeug

- Python: https://www.python.org/ (PSF License)
- Flask: https://flask.palletsprojects.com/ (BSD-3-Clause)
- Werkzeug: https://werkzeug.palletsprojects.com/ (BSD-3-Clause)

## Packaging tools

- PyInstaller: https://pyinstaller.org/ (GPL-2.0-or-later with a bootloader
  exception that permits distributing bundled applications)

The application source is provided in this repository. Add a license of your
choice before redistributing the source or a packaged build.
