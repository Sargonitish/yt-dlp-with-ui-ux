# YT-DLP PRO

A local, private YouTube video and audio downloader built with Python 3, Flask, the `yt-dlp` Python API, and FFmpeg/FFprobe. It provides a dark, responsive web dashboard served strictly on `127.0.0.1` (localhost). Nothing is uploaded anywhere; all extraction, merging, and verification happen on your own computer.

> **Project Website:** [Visit the YT-DLP PRO Website](https://sargonitish.github.io/yt-dlp-with-ui-ux/) (standalone showcase of features, format policy, setup, architecture, and test results in [`docs/index.html`](docs/index.html)).

> **Legal Notice**
>
> Downloading from YouTube may violate its Terms of Service unless the content is yours, is licensed for download (for example, Creative Commons or public domain), or you have the owner's permission. You are responsible for complying with applicable laws and terms. This app does **not** circumvent DRM, paywalls, or access restrictions.

---

## Table of Contents

- [What Problem It Solves](#what-problem-it-solves)
- [Features](#features)
- [Requirements](#requirements)
- [Step-by-Step Setup](#step-by-step-setup)
  - [Windows 11](#windows-11)
  - [Ubuntu / Debian](#ubuntu--debian)
  - [Build a One-Click Windows EXE](#build-a-one-click-windows-exe)
- [Running the App](#running-the-app)
- [Using the App](#using-the-app)
- [CLI Harness (Engine Only)](#cli-harness-engine-only)
- [Running Tests](#running-tests)
- [Troubleshooting](#troubleshooting)
- [Architecture and Security Model](#architecture-and-security-model)
- [Known Limitations](#known-limitations)
- [What Was Tested in This Build](#what-was-tested-in-this-build)

---

## What Problem It Solves

Downloading YouTube videos reliably usually forces a trade-off between two frustrating options:

1. **Public web downloaders** are often slow, capped at low resolutions, filled with ads or pop-ups, and route your requests through third-party servers.
2. **Command-line tools (`yt-dlp` + `ffmpeg`)** are fast and private, but require memorizing format selectors, merge flags, codec compatibility rules, and retry options.

**YT-DLP PRO** bridges that gap by wrapping `yt-dlp` and `ffmpeg` in a hardened, local-only web application that solves the most common real-world failure points:

- **No guesswork before downloading:** Shows a full metadata and download-plan preview (exact format IDs, codecs, resolution/fps, estimated file size, container, and final filename) before the download starts.
- **No silent codec incompatibility:** Lets you choose between maximum-quality MKV, smart MP4-compatible remuxing (avoiding unnecessary re-encoding), or full H.264/AAC MP4 re-encoding for older devices.
- **No brittle format failures:** Uses dynamic fallback chains instead of hardcoded format IDs, automatically falling back to the nearest available stream when a requested resolution or codec is missing.
- **No broken partial files:** Downloads into isolated per-task temp directories, refreshes expiring signed YouTube URLs on HTTP 403 (up to two retries), and verifies every output file's streams, duration, and size with `ffprobe` before moving it to your destination folder.
- **Safe file handling:** Prevents accidental overwrites with an interactive conflict prompt (**Overwrite**, **Keep both**, or **Cancel**), validates destination write permissions and free disk space, and keeps your browsing private on localhost.

---

## Features

### Video and Audio Modes

- **Highest available resolution** (including 4K/8K when offered) with automatic video + audio merging.
- **Three video output modes:**
  - **Best Quality:** Stream-copied to MKV for maximum resolution and frame rate with zero quality loss.
  - **MP4 Compatible:** Prefers H.264/AAC, remuxes without quality loss when the source is already MP4-safe, converts only the audio when possible, and falls back to a full H.264/AAC transcode only when necessary.
  - **MP4 Re-encode (slow):** Always transcodes the source to H.264/AAC MP4 for maximum device compatibility.
- **Audio-only downloads:** MP3 (CBR 320/192/128 kbps) and M4A/AAC (stream copy or 256/160/128 kbps).
- **Dynamic format selection:** Fallback chains try best video + audio, then the best combined stream, then the best video that already contains audio.

### Web Dashboard and Workflow

- **Metadata preview:** View title, channel, duration, available resolutions/fps/codecs, exact format IDs, estimated size, and output container before downloading.
- **Live progress tracking:** Server-Sent Events (SSE) stream real percentage, speed, downloaded/total bytes, and ETA (no fake percentages), with heartbeats and `Last-Event-ID` resume support.
- **Overwrite protection:** Returns HTTP 409 on filename conflicts and lets you choose **Overwrite**, **Keep both** (auto-suffix ` (1)`), or **Cancel**.
- **Task management:** Cancel active downloads, clean up temp directories, retry failed merges, and shut down gracefully.
- **Download history:** Open File, Open Folder, Remove Entry, or Delete file from disk (with explicit confirmation), plus missing-file detection.
- **Persistent settings:** Atomic JSON writes for quality/mode defaults, live concurrency (1 to 5), filename templates with live preview, cookies, JS runtime preference, one-click `yt-dlp` updates, reset, and dependency status checks.
- **Native folder picker:** Runs in a short-lived subprocess (`tkinter`, `zenity`, or `kdialog`) with a manual path fallback and real write, permission, and free-space validation.
- **Offline UI assets:** Vendored Lucide icons so the interface works without external CDN dependencies.

### Reliability, Extraction, and Security

- **Fresh-URL retries:** Per-task temp directory with no blind resume of expiring YouTube URLs; automatic fresh-URL retry after HTTP 403 (up to two retries).
- **FFprobe verification:** Checks streams, duration, and file size before moving finished files to your destination folder.
- **JS challenge and cookie support:** Supports Deno (recommended) or Node.js with `yt-dlp-ejs` for YouTube's JavaScript/n-challenge. Automatically detects Chromium, Chrome, and Firefox cookie profiles across standard, Snap, and Flatpak paths (optional, off by default).
- **Localhost hardening:** Host-header validation, Origin/Referer checks, per-session CSRF token (`X-Session-Token` or `?token=` for SSE and thumbnails), strict CSP with no inline scripts, `nosniff`, `no-store` API responses, and rate-limited metadata endpoints.

---

## Requirements

- **Python:** 3.10 or newer (tested with Python 3.12 on Ubuntu 24.04)
- **FFmpeg and FFprobe:** Installed and available on `PATH`
- **JavaScript runtime:** **Deno** (recommended) or **Node.js** for modern YouTube extraction
- **EJS solver:** `yt-dlp-ejs` (installed automatically via `requirements.txt`; falls back to fetching the official solver from GitHub if missing)
- **Optional (Linux):** `python3-tk`, `zenity`, or `kdialog` for the native folder picker dialog
- **Internet connection:** Required to fetch metadata and download videos from YouTube

---

## Step-by-Step Setup

### Windows 11

> **Note:** Windows 11 support was implemented using `pathlib` and platform-specific checks, and the packaged `.exe` was smoke-tested under Wine, but native Windows 11 hardware still needs end-to-end verification.

1. **Install Python 3.10+:**
   Download Python from [python.org/downloads/windows](https://www.python.org/downloads/windows/) and make sure to tick **Add python.exe to PATH** during installation.

2. **Install FFmpeg and FFprobe:**
   Open PowerShell and run:

   ```powershell
   winget install Gyan.FFmpeg
   ```

   Open a new terminal and verify both tools are available:

   ```powershell
   ffmpeg -version
   ffprobe -version
   ```

3. **Install a JavaScript runtime (Deno recommended):**

   ```powershell
   winget install DenoLand.Deno
   ```

   Alternatively, you can install Node.js LTS:

   ```powershell
   winget install OpenJS.NodeJS.LTS
   ```

4. **Create a virtual environment and install Python dependencies:**
   Navigate to the project folder (the folder containing `app.py` and `requirements.txt`) and run:

   ```powershell
   cd C:\path\to\yt-dlp-with-ui-ux-main
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install --upgrade pip
   pip install -r requirements.txt
   ```

5. **Folder picker note:**
   `tkinter` ships with the standard Windows Python installer. If it is unavailable, the app automatically falls back to manual folder path entry.

---

### Ubuntu / Debian

1. **Install system dependencies (FFmpeg, folder picker tools, and a JS runtime):**

   ```bash
   sudo apt update
   sudo apt install -y ffmpeg python3-venv python3-tk zenity
   ```

   Install Deno (recommended):

   ```bash
   curl -fsSL https://deno.land/install.sh | sh
   ```

   Or install Node.js instead:

   ```bash
   sudo apt install -y nodejs
   ```

2. **Create a virtual environment and install Python dependencies:**
   Navigate to the project folder (the folder containing `app.py` and `requirements.txt`) and run:

   ```bash
   cd /path/to/yt-dlp-with-ui-ux-main
   python3 -m venv .venv
   source .venv/bin/activate
   pip install --upgrade pip
   pip install -r requirements.txt
   ```

---

### Build a One-Click Windows EXE

You can package YT-DLP PRO into a standalone `YT-DLP-PRO.exe` that bundles FFmpeg, FFprobe, Deno, and `yt-dlp-ejs`. End users can double-click the `.exe` without installing Python or any helper tools. Building requires an internet connection to download FFmpeg, Deno, and PyInstaller.

#### Option A: Build locally on Windows

1. Install Python 3.10+ and tick **Add python.exe to PATH**.
2. Double-click `build_windows.bat` (or run it from a terminal in the project root).
3. The script creates `.venv`, installs dependencies, downloads FFmpeg/FFprobe and Deno into `bin/`, and runs PyInstaller.
4. Launch the generated `dist\YT-DLP-PRO.exe`.

#### Option B: Build with GitHub Actions

The workflow recipe is stored at [`packaging/github-actions/build-windows.yml`](packaging/github-actions/build-windows.yml) (kept outside `.github/workflows/` so contributors can push app code without needing the `workflow` token scope).

1. Copy it to `.github/workflows/build-windows.yml`.
2. Push using a GitHub token with the `workflow` scope (if using GitHub CLI, run `gh auth refresh -s workflow` first).
3. Trigger **Build Windows EXE** manually from the Actions tab, or push a version tag such as `v1.0.0`.
4. Download the `YT-DLP-PRO-windows` artifact from the workflow run (tag builds also attach `YT-DLP-PRO.exe` to the GitHub Release).

#### Packaged-Build Behavior

- **Data directory:** Settings, history, thumbnails, and temp files are stored in `%LOCALAPPDATA%\YT-DLP PRO`.
- **Default downloads folder:** `%USERPROFILE%\Downloads\YT-DLP PRO`.
- **Portable mode:** Create an empty file named `portable.txt` next to `YT-DLP-PRO.exe` to store data and downloads beside the executable instead.
- **Console window:** Stays open while the local server runs. Press `Ctrl+C` or close the window to stop the app.
- **Size and startup:** Because FFmpeg and Deno are embedded, the EXE is around 140 MB and the first launch takes a few seconds while PyInstaller extracts files to a temporary directory.
- **Updating `yt-dlp`:** Packaged EXEs cannot update their embedded `yt-dlp` in place; download or build a newer `YT-DLP-PRO.exe` to update.
- **SmartScreen and licensing:** The EXE is unsigned, so Windows SmartScreen may show a warning (code-sign for distribution if needed). `packaging/THIRD_PARTY_NOTICES.md` is copied next to the EXE; FFmpeg is bundled as a separate GPL executable, so comply with its license when redistributing.

> **Note:** PyInstaller does not cross-compile; a Windows `.exe` must be built on Windows or via the GitHub Actions Windows runner.

---

## Running the App

With your virtual environment active:

```bash
python app.py
```

Or run directly without activating the virtual environment:

```bash
# Linux / macOS
.venv/bin/python app.py

# Windows
.\.venv\Scripts\python.exe app.py
```

### Startup Behavior

- Binds strictly to `127.0.0.1` on port `5000` (if busy, it automatically picks the next free port and prints the URL).
- Automatically opens your default browser once the server is ready. Pass `--no-browser` to disable auto-opening:

  ```bash
  python app.py --no-browser
  ```

- Press `Ctrl+C` to stop the server. Active downloads are cancelled and their temp directories are cleaned up.

---

## Using the App

1. **Fetch a video:** Paste a single YouTube video URL and click **Fetch video**. (Playlists, live/upcoming streams, and non-YouTube hosts are rejected.)
2. **Review the download plan:** Choose download type (Video, MP3, or M4A), quality, video mode, audio quality, optional extras, and destination folder. The right-hand card previews the exact format IDs, codecs, estimated size, container, and output filename.
3. **Download:** Click **Download**. Real-time progress appears under **Active downloads**.
4. **Access finished files:** Use **Open File**, **Open Folder**, or **Download Again** on completion.
5. **Manage history:** Completed downloads appear on the **History** page. Removing a history entry never deletes the file on disk; **Delete file** requires an explicit confirmation dialog.

Runtime files are stored in:
- `data/settings.json` (settings)
- `data/history.json` (download history)
- `data/thumbs/` (cached thumbnails)

### Filename Templates

The default template is:

```text
%(title)s [%(id)s].%(ext)s
```

Supported fields: `%(title)s`, `%(id)s`, `%(uploader)s`, `%(upload_date)s`, `%(resolution)s`, `%(ext)s`, `%(duration)s`, `%(channel)s`.

Path separators and unsupported fields are rejected. Final filenames are sanitized (control characters, reserved Windows names, trailing dots/spaces, and length limits) and verified to stay inside the destination folder.

---

## CLI Harness (Engine Only)

You can also run the download engine directly without starting the web UI:

```bash
# Check dependencies and environment
.venv/bin/python cli.py check

# Inspect video metadata without downloading
.venv/bin/python cli.py info "https://www.youtube.com/watch?v=VIDEO_ID"

# Download best quality video
.venv/bin/python cli.py download "https://youtu.be/VIDEO_ID" \
  --dest ~/Downloads --type video --mode best

# Download high-quality MP3 and rename on conflict
.venv/bin/python cli.py download "https://youtu.be/VIDEO_ID" \
  --type mp3 --audio-quality high --overwrite rename
```

Available options:
- `--type`: `video` | `mp3` | `m4a`
- `--quality`: `best` | `4320` | `2160` | `1440` | `1080` | `720` | `480` | `360` | `240` | `144`
- `--mode`: `best` | `mp4` | `reencode`
- `--audio-quality`: `best` | `high` | `medium` | `low`
- `--overwrite`: `fail` | `rename` | `overwrite`
- `--keep-temp`: Keep temporary files after completion or failure

---

## Running Tests

Run the offline, deterministic `pytest` suite:

```bash
# Linux / macOS
.venv/bin/python -m pytest -q

# Windows
.\.venv\Scripts\python.exe -m pytest -q
```

The test suite covers:
- URL validation (tricky hosts, userinfo, ports, playlists, video-ID formats)
- Filename sanitization, template validation/preview, and path traversal guards
- Destination folder validation (protected paths, missing folders, file targets)
- Dynamic format selection for every mode/height, fallback warnings, and audio plans
- Error mapping (403, 429, bot check, private, live, network, extractor)
- Atomic JSON persistence, corruption recovery, settings clamps, and history management
- FFmpeg `lavfi` integration: verification, re-encode, and move/overwrite policies
- SSE event bus replay/bounded buffer and retry-merge control flow
- Flask API/security middleware (Host, Origin, CSRF token, CSP, and rate-limit rejection)

---

## Troubleshooting

### HTTP 403 / "unable to download video data"

YouTube stream URLs are signed and expire quickly. The app always uses a fresh temp directory and re-extracts fresh URLs with alternate player clients (up to two retries) on a 403. If it still fails:

1. Open **Settings > Update yt-dlp** (or run `pip install -U yt-dlp` inside `.venv`).
2. Restart the app.
3. Try again, as YouTube may have updated its extraction rules.

### "Sign in to confirm you're not a bot" or age-restricted videos

Open **Settings** and choose a browser under **Use cookies from browser**, or point to a valid `cookies.txt` file. Only use cookies for content you are allowed to access; the app does not bypass access controls.

Supported browsers: **No browser cookies**, **Chromium**, **Chrome**, and **Firefox**. Cookie databases are auto-detected across standard, Snap, and Flatpak paths:
- Chromium: `~/.config/chromium`, `~/snap/chromium/common/chromium`, `~/.var/app/org.chromium.Chromium/config/chromium`
- Chrome: equivalent `google-chrome` distribution, Snap, and Flatpak directories
- Firefox: `~/.mozilla/firefox`, `~/snap/firefox/common/.mozilla/firefox`, `~/.var/app/org.mozilla.firefox/.mozilla/firefox`

The newest profile with a non-empty `Cookies` (Chromium/Chrome) or `cookies.sqlite` (Firefox) database is selected and shown in Settings. Cookies are never used unless enabled, and cookie values are redacted from logs and technical details.

### `yt-dlp` is outdated

The startup report and Settings page show the installed version and age (`yt-dlp` is flagged as stale after 30 days). Use the update button in Settings or run:

```bash
.venv/bin/pip install -U yt-dlp
```

### AV1/VP9 video will not play

**Best Quality** keeps the original codec in MKV, which may require VLC, mpv, or a player with AV1/VP9 support. Choose **MP4 Compatible** (H.264/AAC, usually up to 1080p) or **MP4 Re-encode** for universal playback. Note that re-encoding is CPU-intensive and slower.

### Missing JavaScript runtime

Modern YouTube extraction often requires Deno or Node.js. Install Deno (recommended) or Node.js and restart the app. The dependency panel shows the detected runtime, and you can set your preference in Settings (`auto`, `deno`, `node`). If only storyboard images are returned, reinstall `requirements.txt` or update `yt-dlp` to repair the `yt-dlp-ejs` solver.

### "The selected format is not available"

The requested resolution/codec combination was not offered for that video (common for MP4 Compatible above 1080p, or videos with only combined streams). The app retries with progressively more permissive format selectors. If it still fails, select **Best Available** or a lower resolution.

### Native folder picker does not open

On Linux, install `python3-tk` and/or `zenity` (`kdialog` on KDE). On headless or SSH sessions, type the destination path manually; it goes through the same validation checks.

### "Protected system location" or "not writable"

Choose a normal user directory such as your `Downloads` folder. The app blocks system roots (`/`, `/etc`, `/usr`, `/boot`, `/sys`, `/proc`, Windows system directories) and verifies write access with a real probe file.

### Port already in use

The app automatically selects the next free port on `127.0.0.1` and prints the active URL. Public network binding is intentionally disabled.

### Temporary files left after a failure

Merge or verification failures preserve `temp/<task_id>/` so downloaded streams are not lost. Use **Retry merge** or **Clean up** on the task card, or toggle **Keep temporary files on failure** in Settings. Orphaned temp directories older than 24 hours are automatically removed at startup.

---

## Architecture and Security Model

```text
app.py                  Entry point, security middleware, startup report
config.py               Paths, defaults, format choices, protected paths
cli.py                  Engine-only CLI harness
downloader/
  youtube.py            yt-dlp pipeline, 403 retry, re-encode, verify, move
  metadata.py           Metadata extraction without download
  formats.py            Format selection, container policy, plan preview
  progress.py           Task state, progress tracker, SSE event bus
  merger.py             FFprobe verification, re-encode, atomic/stream move
  cleanup.py            Safe temp cleanup, orphan sweep
  tasks.py              Bounded dispatcher, cancellation, history, retry flows
  errors.py             Exception-to-friendly-message mapping
core/
  security.py           Host/Origin/token, URL/filename/path validation
  storage.py            Atomic JSON, locks, settings and history managers
  system.py             Dependency checks, disk space, open file/folder
  folder_picker.py      Subprocess-based native folder dialog
routes/
  main.py               Pages, status, thumbnail proxy/cache, legal notice
  download.py           Metadata/plan/download/SSE/folder/open endpoints
  settings.py           Settings, dependencies, update yt-dlp
  history.py            History list, open, remove, delete-file
templates/              HTML templates (index, settings, history, base)
static/                 CSS, vanilla JS, vendored Lucide icons, favicon
packaging/              PyInstaller spec, dependency downloader, GitHub Actions recipe
docs/                   Project showcase website (docs/index.html)
tests/                  Offline pytest suite
temp/                   Per-task temporary directories (runtime)
downloads/              Default destination folder (runtime)
data/                   settings.json, history.json, thumbnail cache (runtime)
```

### Security Model

- **Localhost-only binding:** Binds only to `127.0.0.1`; the `Host` header must match `127.0.0.1:<port>` or `localhost:<port>`.
- **CSRF and origin checks:** State-changing requests require a same-origin `Origin`/`Referer` and a random per-session token verified with `hmac.compare_digest`.
- **Strict headers:** API responses set `Cache-Control: no-store`; pages enforce a strict CSP with `script-src 'self'` (no inline scripts).
- **Safe file actions:** Open File and Open Folder accept task or history IDs, never raw paths; stored paths are re-validated against the recorded destination folder.
- **Controlled thumbnail proxy:** Thumbnails are fetched server-side only for validated YouTube video IDs from YouTube image hosts and cached locally.
- **No shell injection:** All FFmpeg, FFprobe, pip, and folder-picker commands run with argument lists, never `shell=True`.
- **Path and space checks:** Destination validation resolves symlinks, blocks protected locations, probes write access, and enforces free disk space with 10% headroom.

---

## Known Limitations

- **Single-video downloads only:** Playlists are rejected (planned as a possible future feature).
- **No live/upcoming streams:** Live and upcoming streams are rejected.
- **No bypasses:** Does not circumvent DRM, paywalls, or access controls.
- **YouTube extraction changes:** YouTube updates frequently; keep `yt-dlp` updated.
- **Account-dependent scenarios:** Real 4K/8K, region-locked, age-restricted, and bot-check scenarios depend on your account/cookies and were not exhaustively tested.
- **Windows 11 verification:** Needs real-device testing on a native Windows 11 machine.
- **Single-user server:** Uses Flask's built-in development server intentionally for a localhost-only single-user tool; do not expose it to a network.

---

## What Was Tested in This Build

- **Environment:** Ubuntu 24.04, Python 3.12, FFmpeg/FFprobe 6.1.1, Deno 2.9.5.
- **Offline `pytest` suite:** 117 passing tests covering URL/path/filename security, dynamic format chains, MP4 remux/re-encode policy, JS-runtime options, error mapping, atomic storage, FFprobe/FFmpeg integration, SSE bus, retry merge, browser-cookie detection/redaction, and API middleware.
- **Real network downloads:** Short public video tested across Best Quality MKV, MP4 Compatible, MP3, and M4A, plus conflict **Keep both** renaming, cancellation, SSE progress, history, and delete-file confirmation.
- **4K/codec format testing (`Wjew3Rc1PYI`):** Verified 2160p, 1440p, 1080p, 720p, 240p, and 144p plans; Best Quality selected 2160p AV1, MP4 Compatible selected 1080p H.264, and 144p downloads passed FFprobe verification (H.264/AAC MP4, AV1/Opus MKV, and MP4 Re-encode), plus end-to-end unavailable-selector retry.
- **Browser UI:** Verified metadata fetch, thumbnail caching, plan card, conflict modal, progress cards, settings load/save/template validation, history rendering, and entry removal with zero JavaScript console errors.
- **Browser cookie detection (Snap Chromium on Ubuntu):** Detected `~/snap/chromium/common/chromium/Default`, passed it to `yt-dlp`, and extracted the cookie database. Chromium, Chrome, and Firefox paths are covered by offline tests.
- **Wine smoke test (Windows PE build):** Verified `YT-DLP-PRO.exe --help`, dashboard serving, bundled FFmpeg 9.1 / FFprobe / Deno 2.9.8 / local EJS solver detection, live metadata extraction (`Wjew3Rc1PYI`), and a 144p H.264/AAC MP4 download passing FFprobe verification.
- **Not yet verified:** Native Windows 11 hardware, DRM/paywalled content, full 4K/8K real downloads, interrupted-network behavior across every OS, and bot-check/age-restricted flows requiring cookies.
