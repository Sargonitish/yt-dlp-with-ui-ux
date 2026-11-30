# YT-DLP PRO

A local, private YouTube video/audio downloader built with Python 3, Flask, the
yt-dlp Python API, and FFmpeg/FFprobe. The interface is a dark, responsive web
dashboard served only on `127.0.0.1`. Nothing is uploaded anywhere; all
processing happens on your computer.

> **Project Website:** **[Visit the YT-DLP PRO Website](https://sargonitish.github.io/yt-dlp-with-ui-ux/)** — standalone showcase of features, format policy, setup, architecture, and test results ([`docs/index.html`](docs/index.html)).

> **Legal notice**
>
> Downloading from YouTube may violate its Terms of Service unless the content
> is yours, is licensed for download (for example Creative Commons or public
> domain), or you have the owner's permission. You are responsible for
> complying with applicable laws and terms. This app does **not** circumvent
> DRM, paywalls, or access restrictions.

---

## Features

- Highest available video resolution (including 4K/8K when offered) with
  automatic video + audio merging.
- Three video output modes:
  - **Best Quality** – stream-copied to MKV, maximum resolution/fps.
  - **MP4 Compatible** – prefers H.264/AAC, remuxes without quality loss when
    the source is already MP4-safe, converts only the audio when possible, and
    falls back to a full H.264/AAC transcode only when necessary.
  - **MP4 Re-encode (slow)** – always transcodes the source to H.264/AAC MP4.
- Dynamic format selection with fallback chains: best video + audio, then the
  best combined stream, then the best video that already contains audio. No
  format IDs are hardcoded, and an unavailable resolution automatically falls
  back to the nearest available one instead of failing the download.
- Audio-only MP3 (CBR 320/192/128 kbps) and M4A/AAC (stream copy or
  256/160/128 kbps).
- Metadata preview before download: title, channel, duration, available
  resolutions/fps/codecs, exact format IDs, estimated size, and output
  container.
- Live Server-Sent Events progress (percentage, speed, downloaded/total, ETA)
  with no fake percentages. Heartbeats and `Last-Event-ID` resume support.
- Per-task temp directory, no blind resume of expiring YouTube URLs, automatic
  fresh-URL retry after HTTP 403 (up to two retries).
- FFprobe verification of streams, duration, and size before the file is moved
  into your destination folder.
- Overwrite protection: HTTP 409 conflict, then **Overwrite**, **Keep both**
  (auto-suffix ` (1)`), or **Cancel**.
- Cancellation, temp cleanup, retry merge after a merge/verification failure,
  and graceful shutdown.
- History with Open File / Open Folder / Remove Entry / Delete file from disk
  (explicit confirmation), plus missing-file detection.
- Settings persistence with atomic JSON writes: defaults, quality/mode,
  concurrency (1–5, live), filename template with preview, cookies, JS runtime,
  update yt-dlp, reset, and a dependency status panel.
- Automatic browser-cookie detection for Chromium, Chrome, and Firefox across
  distribution, Snap, and Flatpak locations. The detected profile directory is
  passed to yt-dlp's `cookiesfrombrowser`; cookies are optional and off by
  default.
- Native folder picker in a short-lived subprocess (tkinter → zenity →
  kdialog), with manual path fallback and real write/permission/free-space
  validation.
- Localhost hardening: Host-header validation, Origin/Referer checks,
  per-session CSRF token (`X-Session-Token`, also accepted as `?token=` for SSE
  and thumbnails), strict CSP with no inline scripts, `nosniff`, `no-store` API
  responses, and rate-limited metadata endpoints.
- Vendored Lucide icons, so the UI works offline.

---

## Requirements

- Python 3.10+ (tested with 3.12 on Ubuntu 24.04)
- FFmpeg and FFprobe on `PATH`
- A JavaScript runtime for modern YouTube extraction: **Deno** recommended,
  **Node.js** also works
- The `yt-dlp-ejs` solver package (installed from `requirements.txt`) for
  YouTube's JavaScript/n-challenge. If it is missing, the app asks yt-dlp to
  fetch the official solver component from GitHub as a fallback.
- Optional: `python3-tk`, `zenity`, or `kdialog` for the native folder picker
- Internet access to YouTube while downloading

---

## Installation (Ubuntu / Debian)

```bash
cd /path/to/yt-dlp
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

Install system dependencies:

```bash
sudo apt update
sudo apt install -y ffmpeg python3-tk zenity
# Deno (recommended JS runtime)
curl -fsSL https://deno.land/install.sh | sh
# or Node.js
sudo apt install -y nodejs
```

## Installation (Windows 11)

1. Install Python 3.10+ from <https://www.python.org/downloads/windows/> and
   tick **Add python.exe to PATH**.
2. Install FFmpeg (for example with winget):

   ```powershell
   winget install Gyan.FFmpeg
   ```

   Verify with `ffmpeg -version` and `ffprobe -version` in a new terminal.
3. Install Deno (`winget install DenoLand.Deno`) or Node.js
   (`winget install OpenJS.NodeJS.LTS`).
4. Create the virtual environment and install dependencies:

   ```powershell
   cd C:\path\to\yt-dlp
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

5. tkinter ships with the standard Python installer. If it is unavailable, the
   app falls back to a manual path input.

> Windows 11 was implemented with `pathlib` and platform checks but was not
> exercised on a Windows machine during this build. Treat Windows behavior as
> **needs verification**.

### Build a one-click Windows EXE

The packaged build starts the local server and opens the browser automatically.
FFmpeg, FFprobe, Deno, and the local `yt-dlp-ejs` solver are bundled, so end
users do not need Python or any helper tools installed. Building the EXE needs
an internet connection to download FFmpeg/Deno and PyInstaller.

**Option A — build on Windows**

1. Install Python 3.10+ and tick **Add python.exe to PATH**.
2. Double-click `build_windows.bat` (or run it from a terminal).
3. The script creates `.venv`, installs dependencies, downloads FFmpeg/FFprobe
   and Deno into `bin/`, and runs PyInstaller.
4. The result is `dist\YT-DLP-PRO.exe`. Double-click it.

**Option B — build with GitHub Actions**

The workflow recipe is in `packaging/github-actions/build-windows.yml`. To
enable it:

1. Copy it to `.github/workflows/build-windows.yml`.
2. Push with a GitHub token that includes the `workflow` scope (the GitHub CLI
   default token may not have it; run `gh auth refresh -s workflow` first).
3. Run **Build Windows EXE** manually from the Actions tab, or push a tag such
   as `v1.0.0`.
4. Download the `YT-DLP-PRO-windows` artifact from the workflow run.

Tag builds also attach `YT-DLP-PRO.exe` to the GitHub release. The workflow is
kept outside `.github/workflows/` in the source tree so contributors can push
the app code without needing the `workflow` token scope.

**Packaged-build behavior**

- Data (settings, history, thumbnails, temp files) is stored in
  `%LOCALAPPDATA%\YT-DLP PRO`.
- Default downloads go to `%USERPROFILE%\Downloads\YT-DLP PRO`.
- Create an empty file named `portable.txt` next to the EXE to keep data and
  downloads beside the executable instead.
- The console window stays open while the server runs. Press `Ctrl+C` or close
  it to stop the app.
- Because FFmpeg and Deno are embedded, the EXE is large (roughly 200–300 MB)
  and the first launch can take several seconds while PyInstaller extracts it
  to a temporary directory.
- A packaged EXE cannot update its embedded yt-dlp in place. Download a newer
  `YT-DLP-PRO.exe` to update yt-dlp.
- The EXE is unsigned, so Windows SmartScreen may show a warning. Code-sign the
  EXE for distribution if needed.
- `packaging/THIRD_PARTY_NOTICES.md` is copied next to the EXE. FFmpeg is
  bundled as a separate GPL executable; comply with its license when
  redistributing the build.

PyInstaller does not cross-compile: a Windows `.exe` must be built on Windows
(or by the GitHub Actions Windows runner), not on Linux. The Windows PE was
also built and smoke-tested under Wine with Windows Python 3.12:

- `YT-DLP-PRO.exe --help` starts correctly.
- The packaged server serves the dashboard and static assets.
- The bundled FFmpeg 9.1, FFprobe, Deno 2.9.8, and local EJS solver are detected.
- Live metadata extraction for `Wjew3Rc1PYI` exposed 2160p down to 144p.
- A real 144p MP4 download produced H.264/AAC and passed FFprobe verification.

Native Windows 11 hardware, automatic browser opening, the native folder
dialog, and a full 4K download still need a real-device check. The Linux build
(`dist/YT-DLP-PRO`) was also smoke-tested separately.

---

## Run

With the virtual environment active:

```bash
python app.py
```

Or without activating it:

```bash
.venv/bin/python app.py          # Linux/macOS
.\.venv\Scripts\python.exe app.py  # Windows
```

The app binds to `127.0.0.1` and uses port `5000`; if that port is busy it
automatically tries the next free port and prints the real URL. The default
browser opens after startup unless you pass `--no-browser`.

```bash
python app.py --no-browser
```

Stop it with `Ctrl+C`. Active downloads are cancelled and their temp
directories are cleaned up.

---

## Using the app

1. Paste a single YouTube video link and click **Fetch video**. Playlists,
   live/upcoming streams, and non-YouTube hosts are rejected.
2. Choose download type, quality, video mode, audio quality, optional extras,
   and a destination folder. The right-hand card shows exactly which formats,
   codecs, size, container, and filename will be used.
3. Click **Download**. Progress appears in **Active downloads**.
4. On completion, use **Open File**, **Open Folder**, or **Download Again**.
5. Finished entries appear on the **History** page. Removing an entry never
   deletes the file; **Delete file** requires a confirmation dialog.

Settings are stored in `data/settings.json`; history is stored in
`data/history.json`; thumbnails are cached in `data/thumbs/`.

### Filename templates

The default is:

```
%(title)s [%(id)s].%(ext)s
```

Supported fields: `%(title)s`, `%(id)s`, `%(uploader)s`, `%(upload_date)s`,
`%(resolution)s`, `%(ext)s`, `%(duration)s`, `%(channel)s`. Path separators
and unsupported fields are rejected. The final name is sanitized (control
characters, reserved Windows names, trailing dots/spaces, length) and verified
to stay inside the destination folder.

---

## CLI harness (engine only)

The download engine can be exercised without the web UI:

```bash
.venv/bin/python cli.py check
.venv/bin/python cli.py info "https://www.youtube.com/watch?v=VIDEO_ID"
.venv/bin/python cli.py download "https://youtu.be/VIDEO_ID" \
  --dest ~/Downloads --type video --mode best
.venv/bin/python cli.py download "https://youtu.be/VIDEO_ID" \
  --type mp3 --audio-quality high --overwrite rename
```

Options: `--type video|mp3|m4a`, `--quality best|4320|2160|1440|1080|720|480|360|240|144`,
`--mode best|mp4|reencode`, `--audio-quality best|high|medium|low`,
`--overwrite fail|rename|overwrite`, `--keep-temp`.

---

## Tests

```bash
.venv/bin/python -m pytest -q
```

The suite is offline and deterministic:

- URL validation (tricky hosts, userinfo, ports, playlists, video-ID formats)
- filename sanitization, template validation/preview, path traversal guards
- destination folder validation (protected paths, missing folders, files)
- format selection for every mode/height, fallback warnings, audio plans
- error mapping (403, 429, bot check, private, live, network, extractor)
- atomic JSON persistence, corruption recovery, settings clamps, history
- FFmpeg `lavfi` integration: verification, re-encode, move/overwrite policies
- SSE event bus replay/bounded buffer and retry-merge control flow
- Flask API/security middleware: Host, Origin, token, CSP, rate-limit rejection

---

## Troubleshooting

### HTTP 403 / "unable to download video data"

YouTube stream URLs are signed and expire. The app always uses a fresh temp
directory and never blindly resumes. On a 403 it re-extracts fresh URLs and
retries with alternate player clients (up to two retries). If it still fails:

1. Open **Settings → Update yt-dlp** (or run
   `pip install -U yt-dlp` in the project venv).
2. Restart the app.
3. Try again. YouTube may have changed its extraction.

### "Sign in to confirm you're not a bot" or age-restricted videos

Open **Settings** and choose a browser under **Use cookies from browser**, or
point to a valid `cookies.txt` file. Only use cookies for content you are
allowed to access. The app does not bypass access controls.

The browser list is **No browser cookies**, **Chromium**, **Chrome**, and
**Firefox**. Cookie databases are detected automatically in:

- `~/.config/chromium`, `~/snap/chromium/common/chromium`, and
  `~/.var/app/org.chromium.Chromium/config/chromium` for Chromium
- the equivalent `google-chrome` distribution, Snap, and Flatpak folders for Chrome
- `~/.mozilla/firefox`, `~/snap/firefox/common/.mozilla/firefox`, and
  `~/.var/app/org.mozilla.firefox/.mozilla/firefox` for Firefox

The newest profile with a non-empty `Cookies` (Chromium/Chrome) or
`cookies.sqlite` (Firefox) database is selected. The detected profile path is
shown in Settings. If no database is found, the app explains how to sign in to
the browser or use a `cookies.txt` file instead. Cookies are never used unless
you select a browser or provide a file; cookie values are redacted from logs
and technical details.

### yt-dlp is outdated

The startup report and Settings show the version and age. yt-dlp is considered
stale after 30 days. Use the update button or:

```bash
.venv/bin/pip install -U yt-dlp
```

### AV1/VP9 video will not play

**Best Quality** keeps the original codec in MKV, which may require VLC, mpv,
or another player with AV1/VP9 support. Choose **MP4 Compatible** (H.264/AAC,
usually up to 1080p) or **MP4 Re-encode** for universal playback. Re-encoding
can be slow and CPU-heavy.

### Missing JavaScript runtime

Modern YouTube extraction often needs Deno or Node. Install Deno (recommended)
or Node.js and restart. The dependency panel shows which runtime was detected.
The preferred runtime can be set in Settings (`auto`, `deno`, `node`).

The app passes the detected runtime and executable path to yt-dlp, and installs
the `yt-dlp-ejs` solver package from `requirements.txt`. If only storyboard
images are returned, the video's format list and Technical details will say so;
reinstall the requirements or update yt-dlp to repair the solver.

### "The selected format is not available"

This means the requested resolution/codec combination was not offered for that
video (common for MP4 Compatible above 1080p, or for videos that only expose a
combined stream). The app retries with progressively more permissive format
selectors. If the retry still fails, choose **Best Available** or a lower
resolution. MP4 Compatible uses H.264 when it exists; when the source is AV1,
VP9, or HEVC it remuxes or re-encodes as needed instead of refusing to download.

### Native folder picker does not open

On Linux install `python3-tk` and/or `zenity` (`kdialog` on KDE). On a headless
or SSH session, type the path manually; it goes through the same validation.

### "Protected system location" or "not writable"

Choose a normal folder such as your home Downloads directory. The app refuses
`/`, `/etc`, `/usr`, `/boot`, `/sys`, `/proc`, Windows system folders, and
similar locations, and verifies write access with a real probe file.

### Port already in use

The app automatically selects the next free port and prints the URL. There is
no option to bind publicly.

### Temporary files after a failure

Merge/verification failures keep `temp/<task_id>/` so nothing is lost. Use
**Retry merge** or **Clean up** on the task card, or enable/disable
**Keep temporary files on failure** in Settings. Orphaned temp directories
older than 24 hours are removed at startup.

---

## Architecture

```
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
templates/              index, settings, history, base
static/                 CSS, vanilla JS, vendored Lucide, favicon
docs/                   Project showcase website (docs/index.html)
tests/                  Offline pytest suite
temp/                   Per-task temporary directories (runtime)
downloads/              Default destination folder (runtime)
data/                   settings.json, history.json, thumbnail cache (runtime)
```

### Security model

- Binds only to `127.0.0.1`; Host header must be `127.0.0.1:<port>` or
  `localhost:<port>`.
- State-changing requests require a same-origin Origin/Referer and a random
  per-session token compared with `hmac.compare_digest`.
- API responses use `Cache-Control: no-store`; pages use a strict CSP with
  `script-src 'self'` (no inline scripts).
- Open File/Open Folder accept task or history IDs, never raw paths; stored
  paths are re-validated against the recorded destination folder.
- Thumbnails are fetched server-side only for validated YouTube video IDs from
  YouTube image hosts and cached locally.
- All FFmpeg/FFprobe/pip/picker commands use argument lists, never
  `shell=True`.
- Destination validation resolves symlinks, checks protected locations, probes
  write access, and enforces free space with 10% headroom.

---

## Known limitations

- Single-video downloads only; playlists are rejected (a possible future
  feature).
- Live/upcoming streams are rejected.
- No DRM, paywall, or access-control bypass.
- YouTube changes frequently; keep yt-dlp updated.
- Real 4K/8K, region-locked, age-restricted, and bot-check scenarios depend on
  your account/cookies and were not exhaustively tested here.
- Windows 11 behavior needs verification on a real Windows machine.
- The built-in Flask development server is intentional for a localhost-only
  single-user app; do not expose it to a network.

---

## What was tested in this build

- Ubuntu 24.04, Python 3.12, FFmpeg/FFprobe 6.1.1, Deno 2.9.5.
- Offline pytest suite: 116 passing tests (URL/path/filename security, dynamic
  format chains and MP4 remux/re-encode policy, JS-runtime options, error
  mapping, atomic storage, FFprobe/FFmpeg integration, SSE bus, retry merge,
  browser-cookie detection/redaction, API middleware).
- Real network downloads of a short public video in all modes: Best Quality
  MKV, MP4 Compatible, MP3, and M4A, plus conflict **Keep both** renaming,
  cancellation, SSE progress, history, and delete-file confirmation.
- Real network format tests on a 4K AV1/VP9/H.264 video
  (`Wjew3Rc1PYI`): 2160p, 1440p, 1080p, 720p, 240p, and 144p plans; Best
  Quality selected 2160p AV1, MP4 Compatible selected 1080p H.264, and the
  144p downloads verified as H.264/AAC MP4 and AV1/Opus MKV with FFprobe.
  A 144p MP4 Re-encode download verified as H.264/AAC MP4, and an
  unavailable-selector retry was exercised end to end.
- Browser UI: dashboard metadata fetch, thumbnail, plan card, conflict modal,
  progress cards, settings load/save/template validation, history rendering
  and entry removal, with no JavaScript console errors (expected 4xx network
  responses from intentional conflict/validation checks are logged by Chromium).
- Snap Chromium on Ubuntu: detection found
  `~/snap/chromium/common/chromium/Default`, the detected profile was passed to
  yt-dlp, and yt-dlp successfully extracted the browser cookie database.
  Chromium, Chrome, and Firefox detection paths are covered by offline tests.
- Not verified: Windows 11, DRM/paywalled content, 4K/8K real downloads,
  interrupted-network behavior on every OS, and bot-check/age-restricted
  content requiring cookies.
# yt-dlp-with-ui-ux
