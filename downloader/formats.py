"""Format analysis, dynamic selection, container policy and download planning."""
from __future__ import annotations

from typing import Any

from config import AUDIO_QUALITY_MAP, VIDEO_MODES
from core.system import dependency_status, get_ytdlp_version
from downloader.errors import AppError
from downloader.js_runtime import has_local_solver

# Codecs that can be carried in an MP4 container without re-encoding.
MP4_VIDEO_CODECS = ("avc1", "av01", "hev1", "hvc1")
MP4_AUDIO_CODECS = ("mp4a", "aac", "mp3")
# Codecs that are the safest choice for "plays everywhere" MP4.
STRICT_MP4_VIDEO_CODECS = ("avc1",)
STRICT_MP4_AUDIO_CODECS = ("mp4a",)


def _size(fmt: dict) -> int | None:
    value = fmt.get("filesize") or fmt.get("filesize_approx")
    try:
        return int(value) if value else None
    except (TypeError, ValueError):
        return None


def _estimate_size(fmt: dict, duration: float | None) -> int | None:
    size = _size(fmt)
    if size:
        return size
    bitrate = fmt.get("tbr") or fmt.get("vbr") or fmt.get("abr")
    try:
        if bitrate and duration:
            return int(float(bitrate) * 1000 / 8 * float(duration))
    except (TypeError, ValueError):
        pass
    return None


def _fps(fmt: dict) -> float | None:
    try:
        return round(float(fmt.get("fps")), 2) if fmt.get("fps") else None
    except (TypeError, ValueError):
        return None


def _bitrate(fmt: dict) -> float | None:
    for key in ("tbr", "vbr", "abr"):
        value = fmt.get(key)
        if value:
            try:
                return round(float(value), 1)
            except (TypeError, ValueError):
                pass
    return None


def _codec(value: Any) -> str:
    text = str(value or "none").strip().lower()
    return text or "none"


def _is_video(fmt: dict) -> bool:
    return _codec(fmt.get("vcodec")) != "none" and bool(fmt.get("height"))


def _has_audio(fmt: dict) -> bool:
    return _codec(fmt.get("acodec")) != "none"


def _is_audio(fmt: dict) -> bool:
    return _has_audio(fmt) and not _is_video(fmt)


def _is_usable(fmt: dict) -> bool:
    protocol = (fmt.get("protocol") or "").lower()
    ext = (fmt.get("ext") or "").lower()
    if protocol in ("mhtml", "images"):
        return False
    if ext in ("mhtml", "jpg", "png", "webp"):
        return False
    if fmt.get("format_note") and "storyboard" in str(fmt.get("format_note")).lower():
        return False
    return True


def _is_storyboard(fmt: dict) -> bool:
    return (
        (fmt.get("ext") or "").lower() == "mhtml"
        or (fmt.get("protocol") or "").lower() in ("mhtml", "images")
        or "storyboard" in str(fmt.get("format_note") or "").lower()
    )


def summarize_format(fmt: dict) -> dict:
    return {
        "format_id": fmt.get("format_id"),
        "ext": fmt.get("ext"),
        "vcodec": fmt.get("vcodec"),
        "acodec": fmt.get("acodec"),
        "height": fmt.get("height"),
        "width": fmt.get("width"),
        "fps": _fps(fmt),
        "tbr": _bitrate(fmt),
        "filesize": _size(fmt),
        "format_note": fmt.get("format_note") or "",
        "language": fmt.get("language") or "",
        "abr": fmt.get("abr"),
        "dynamic_range": fmt.get("dynamic_range") or "",
    }


def _usable_formats(info: dict) -> list[dict]:
    return [f for f in (info.get("formats") or []) if isinstance(f, dict) and _is_usable(f)]


def _best_video(formats: list[dict], height: int | None, avc_only: bool = False) -> dict | None:
    candidates = [f for f in formats if _is_video(f)]
    if height:
        candidates = [f for f in candidates if int(f.get("height") or 0) <= height]
    if avc_only:
        candidates = [f for f in candidates if _codec(f.get("vcodec")).startswith("avc1")]
    if not candidates:
        return None
    return max(
        candidates,
        key=lambda f: (
            int(f.get("height") or 0),
            float(f.get("fps") or 0),
            float(f.get("tbr") or 0),
            _size(f) or 0,
        ),
    )


def _best_audio(formats: list[dict], mp4a_only: bool = False) -> dict | None:
    candidates = [f for f in formats if _is_audio(f)]
    if mp4a_only:
        m4a = [f for f in candidates if _codec(f.get("acodec")).startswith("mp4a")]
        candidates = m4a or candidates
    if not candidates:
        # Some videos only expose a combined stream.
        candidates = [f for f in formats if _has_audio(f)]
    if not candidates:
        return None
    return max(candidates, key=lambda f: (float(f.get("abr") or f.get("tbr") or 0), _size(f) or 0))


def _height_filter(height: int | None) -> str:
    return f"[height<={height}]" if height else ""


def video_selector_chain(height: int | None, mode: str) -> list[str]:
    """Return format selectors from most preferred to most permissive.

    yt-dlp evaluates ``/`` alternatives left-to-right. A selector only falls
    through when it cannot produce a complete video+audio pair, so these chains
    cover separate streams, combined streams and codec-specific preferences
    without ever hardcoding a format ID.
    """
    cap = _height_filter(height)
    if mode == "mp4":
        # Try separate streams at the requested height before falling back to a
        # (possibly lower-resolution) combined MP4. This avoids choosing a 360p
        # muxed stream when a 1080p AV1/VP9 stream is available.
        return [
            # Preferred: H.264 video + AAC audio.
            f"bv*{cap}[vcodec^=avc1]+ba[acodec^=mp4a]",
            # H.264 video + any audio (audio may be converted to AAC later).
            f"bv*{cap}[vcodec^=avc1]+ba",
            # Any MP4-safe video + AAC audio.
            f"bv*{cap}+ba[acodec^=mp4a]",
            # Any video + any audio (MP4 conversion happens after download).
            f"bv*{cap}+ba",
            # Combined MP4, then any combined stream.
            f"b{cap}[ext=mp4]",
            f"b{cap}",
            # Last resort: ignore the cap rather than fail outright.
            "bv*+ba/b",
            "b",
        ]
    if mode == "reencode":
        return [
            f"bv*{cap}+ba/b{cap}",
            f"bv*{cap}+ba",
            f"b{cap}",
            "bv*+ba/b",
            "b",
        ]
    return [
        f"bv*{cap}+ba/b{cap}",
        f"bv*{cap}+ba",
        f"b{cap}",
        "bv*+ba/b",
        "b",
    ]


def audio_selector_chain(download_type: str) -> list[str]:
    if download_type == "m4a":
        return [
            "bestaudio[acodec^=mp4a]/bestaudio/best",
            "bestaudio/best",
            "ba/b",
            "b",
        ]
    return ["bestaudio/best", "ba/b", "b"]


def resolve_selected_formats(info: dict, selector: str) -> list[dict]:
    """Ask yt-dlp's own format selector which formats it would pick.

    This keeps the pre-download preview exact (format IDs, codecs, size)
    instead of relying on a heuristic. Falls back to an empty list when the
    selector cannot run (for example in offline unit tests).
    """
    if not selector:
        return []
    try:
        import yt_dlp

        class _NullLogger:
            def debug(self, *_args):
                pass

            def info(self, *_args):
                pass

            def warning(self, *_args):
                pass

            def error(self, *_args):
                pass

        with yt_dlp.YoutubeDL(
            {"quiet": True, "no_warnings": True, "noplaylist": True, "format": selector, "logger": _NullLogger()}
        ) as ydl:
            chosen = ydl.build_format_selector(selector)(info)
        chosen = [fmt for fmt in (chosen or []) if isinstance(fmt, dict)]
        # A video+audio selection arrives as one merged pseudo-format.
        expanded: list[dict] = []
        for fmt in chosen:
            requested = fmt.get("requested_formats")
            if isinstance(requested, list) and requested:
                expanded.extend(f for f in requested if isinstance(f, dict))
            else:
                expanded.append(fmt)
        # Without a real stream URL the selector cannot represent what a download
        # would actually use; let the deterministic heuristic handle that case.
        if not expanded or any(not (f.get("url") or f.get("fragment_base_url") or f.get("manifest_url")) for f in expanded):
            return []
        return expanded
    except Exception:
        return []


def _resolve_chain(info: dict, selectors: list[str]) -> tuple[str, list[dict]]:
    for selector in selectors:
        resolved = resolve_selected_formats(info, selector)
        if resolved:
            return selector, resolved
    return selectors[0], []


def _split_resolved(resolved: list[dict]) -> tuple[dict | None, dict | None]:
    video: dict | None = None
    audio: dict | None = None
    for fmt in resolved:
        if _is_video(fmt):
            if video is None:
                video = fmt
        elif _is_audio(fmt) and audio is None:
            audio = fmt
    return video, audio


def mp4_postprocess(video: dict, audio: dict | None) -> tuple[str, bool]:
    """Return (postprocess mode, uses_strict_h264_aac).

    Modes: ``none`` (streams can be remuxed into MP4), ``audio`` (only audio
    needs AAC conversion) and ``transcode`` (video must become H.264).
    """
    video_codec = _codec(video.get("vcodec"))
    audio_codec = _codec((audio or video).get("acodec"))
    video_ok = video_codec.startswith(MP4_VIDEO_CODECS)
    audio_ok = audio_codec.startswith(MP4_AUDIO_CODECS)
    strict = video_codec.startswith(STRICT_MP4_VIDEO_CODECS) and audio_codec.startswith(
        STRICT_MP4_AUDIO_CODECS
    )
    if video_ok and audio_ok:
        return "none", strict
    if video_ok:
        return "audio", strict
    return "transcode", strict


def format_diagnostics(
    info: dict,
    settings: dict | None = None,
    log_messages: list[str] | None = None,
) -> str:
    """Human-readable diagnostics for a video with missing/unusable formats."""
    settings = settings or {}
    raw_formats = [f for f in (info.get("formats") or []) if isinstance(f, dict)]
    usable = [f for f in raw_formats if _is_usable(f)]
    video_only = [f for f in usable if _is_video(f) and not _has_audio(f)]
    audio_only = [f for f in usable if _is_audio(f)]
    combined = [f for f in usable if _is_video(f) and _has_audio(f)]
    storyboards = [f for f in raw_formats if _is_storyboard(f)]

    deps = dependency_status(settings.get("js_runtime", "auto"))
    js = deps.get("js_runtime") or {}
    ytdlp_version = get_ytdlp_version() or "not installed"
    ffmpeg = deps.get("ffmpeg") or {}
    ffprobe = deps.get("ffprobe") or {}

    if has_local_solver():
        solver_status = "installed"
    elif js.get("available"):
        solver_status = "not installed (remote fallback available)"
    else:
        solver_status = "not installed"
    cookies_browser = str(settings.get("cookies_browser") or "none").strip().lower()
    if settings.get("cookies_file"):
        cookies_status = "cookies.txt file"
    elif cookies_browser and cookies_browser != "none":
        cookies_status = f"browser profile ({cookies_browser})"
    else:
        cookies_status = "not used"
    lines = [
        f"yt-dlp: {ytdlp_version}",
        (
            f"JavaScript runtime: {js.get('name')} {js.get('version') or ''}".strip()
            if js.get("available")
            else "JavaScript runtime: not found (install Deno or Node)"
        ),
        f"FFmpeg: {ffmpeg.get('version') or 'missing'}",
        f"FFprobe: {ffprobe.get('version') or 'missing'}",
        f"yt-dlp-ejs solver: {solver_status}",
        f"Cookies: {cookies_status}",
        (
            "Formats returned: "
            f"{len(raw_formats)} total, {len(video_only)} video-only, "
            f"{len(audio_only)} audio-only, {len(combined)} combined, "
            f"{len(storyboards)} storyboard/image"
        ),
    ]
    if not video_only and not combined:
        lines.append("No downloadable video streams were returned by YouTube.")
    if not audio_only and not combined:
        lines.append("No downloadable audio streams were returned by YouTube.")
    if storyboards and not (video_only or combined):
        lines.append(
            "Only storyboard images were available. This usually means YouTube's "
            "JavaScript challenge was not solved or the video is SABR-only."
        )
    if not js.get("available"):
        lines.append("Install Deno or Node so yt-dlp can solve YouTube's JS challenge.")
    warnings = deps.get("warnings") or []
    if warnings:
        lines.append("Dependency warnings:")
        lines.extend(f"- {warning}" for warning in warnings)
    extractor_warnings = info.get("extractor_warnings") or info.get("warnings") or []
    if isinstance(extractor_warnings, (list, tuple)) and extractor_warnings:
        lines.append("Extraction warnings:")
        lines.extend(f"- {warning}" for warning in list(extractor_warnings)[:10])
    if log_messages:
        lines.append("Recent yt-dlp output:")
        lines.extend(str(message) for message in log_messages[-20:])
    return "\n".join(lines)


def has_downloadable_media(info: dict) -> bool:
    formats = _usable_formats(info)
    return any(_is_video(f) or _is_audio(f) for f in formats)


def _with_size(summary: dict, fmt: dict, duration: float | None) -> dict:
    if summary.get("filesize") is None:
        summary["filesize"] = _estimate_size(fmt, duration)
    return summary


def available_heights(info: dict) -> list[dict]:
    """Return resolutions actually present, with fps and codecs."""
    grouped: dict[int, dict] = {}
    for fmt in _usable_formats(info):
        if not _is_video(fmt):
            continue
        height = int(fmt.get("height") or 0)
        if height <= 0:
            continue
        entry = grouped.setdefault(
            height,
            {"height": height, "fps": [], "codecs": set(), "est_size": None},
        )
        fps = _fps(fmt)
        if fps and fps not in entry["fps"]:
            entry["fps"].append(fps)
        codec = _codec(fmt.get("vcodec")).split(".")[0]
        if codec and codec != "none":
            entry["codecs"].add(codec)
        size = _estimate_size(fmt, info.get("duration"))
        if size and (entry["est_size"] is None or size > entry["est_size"]):
            entry["est_size"] = size

    result = []
    for height in sorted(grouped, reverse=True):
        entry = grouped[height]
        result.append(
            {
                "height": height,
                "fps": sorted(entry["fps"], reverse=True),
                "codecs": sorted(entry["codecs"]),
                "est_size": entry["est_size"],
            }
        )
    return result


def available_subtitles(info: dict) -> list[dict]:
    subtitles = info.get("subtitles") or {}
    automatic = info.get("automatic_captions") or {}
    result = []
    for lang, tracks in sorted(subtitles.items()):
        if tracks:
            result.append({"lang": lang, "name": tracks[0].get("name") or lang, "automatic": False})
    for lang, tracks in sorted(automatic.items()):
        if tracks and lang not in subtitles:
            result.append({"lang": lang, "name": tracks[0].get("name") or lang, "automatic": True})
    return result


def summarize_info(info: dict) -> dict:
    """Structured metadata for the UI (no download)."""
    usable = _usable_formats(info)
    video_formats = [summarize_format(f) for f in usable if _is_video(f)]
    audio_formats = [summarize_format(f) for f in usable if _is_audio(f)]
    video_formats.sort(key=lambda f: (f["height"] or 0, f["fps"] or 0), reverse=True)
    audio_formats.sort(key=lambda f: (f["abr"] or f["tbr"] or 0), reverse=True)

    upload_date = info.get("upload_date")
    if upload_date and len(str(upload_date)) == 8:
        upload_date = f"{upload_date[0:4]}-{upload_date[4:6]}-{upload_date[6:8]}"

    best_audio = _best_audio(usable)
    return {
        "id": info.get("id"),
        "title": info.get("title") or "Untitled",
        "uploader": info.get("uploader") or info.get("channel") or "",
        "channel": info.get("channel") or info.get("uploader") or "",
        "duration": info.get("duration"),
        "upload_date": upload_date,
        "thumbnail": f"/api/thumb/{info.get('id')}",
        "webpage_url": info.get("webpage_url") or "",
        "view_count": info.get("view_count"),
        "description": (info.get("description") or "")[:2000],
        "is_live": bool(info.get("is_live")),
        "live_status": info.get("live_status"),
        "availability": info.get("availability"),
        "resolutions": available_heights(info),
        "video_formats": video_formats[:40],
        "audio_formats": audio_formats[:20],
        "subtitles": available_subtitles(info),
        "best_audio": summarize_format(best_audio) if best_audio else None,
    }


def _audio_bitrate(download_type: str, audio_quality: str) -> str:
    table = AUDIO_QUALITY_MAP.get(download_type, {})
    return table.get(audio_quality, "0")


def build_plan(
    info: dict,
    download_type: str = "video",
    quality: str = "best",
    mode: str = "best",
    audio_quality: str = "best",
) -> dict:
    """Build the exact download plan: selectors, container, formats and size."""
    formats = _usable_formats(info)
    duration = info.get("duration")
    warnings: list[str] = []

    if download_type in ("mp3", "m4a"):
        selectors = audio_selector_chain(download_type)
        selector, resolved = _resolve_chain(info, selectors)
        audio = resolved[0] if resolved else None
        if audio is None:
            audio = _best_audio(formats, mp4a_only=(download_type == "m4a"))
        if not audio:
            raise AppError(
                "This video has no audio stream available.",
                "no_audio",
                "Try another video.",
            )
        bitrate = _audio_bitrate(download_type, audio_quality)
        container = download_type
        quality_label = {
            "best": "Best available (stream copy when possible)",
            "high": f"{'MP3' if download_type == 'mp3' else 'AAC'} {AUDIO_QUALITY_MAP[download_type]['high']} kbps",
            "medium": f"{'MP3' if download_type == 'mp3' else 'AAC'} {AUDIO_QUALITY_MAP[download_type]['medium']} kbps",
            "low": f"{'MP3' if download_type == 'mp3' else 'AAC'} {AUDIO_QUALITY_MAP[download_type]['low']} kbps",
        }[audio_quality]
        return {
            "download_type": download_type,
            "mode": None,
            "container": container,
            "format_selector": selector,
            "format_selectors": selectors,
            "audio_bitrate": bitrate,
            "audio_quality_label": quality_label,
            "video_format": None,
            "audio_format": _with_size(summarize_format(audio), audio, duration),
            "requested_height": None,
            "actual_height": None,
            "fallback": False,
            "reencode": False,
            "postprocess": "none",
            "estimated_size": _estimate_size(audio, duration),
            "duration": duration,
            "warnings": warnings,
        }

    if mode not in VIDEO_MODES:
        raise AppError("Unknown video mode.", "invalid_mode")

    requested_height = None
    if quality != "best":
        try:
            requested_height = int(quality)
        except (TypeError, ValueError):
            raise AppError("Invalid quality selection.", "invalid_quality")

    selectors = video_selector_chain(requested_height, mode)
    selector, resolved = _resolve_chain(info, selectors)
    resolved_video, resolved_audio = _split_resolved(resolved)

    if mode == "mp4":
        video = (
            resolved_video
            or _best_video(formats, requested_height, avc_only=True)
            or _best_video(formats, requested_height)
        )
        audio = resolved_audio or _best_audio(formats, mp4a_only=True) or _best_audio(formats)
    else:
        video = resolved_video or _best_video(formats, requested_height)
        audio = resolved_audio or _best_audio(formats)

    if video is None:
        raise AppError(
            "No compatible video formats were found for this video.",
            "no_video",
            "Try Best Available. If this keeps happening, update yt-dlp and check the JavaScript runtime in Settings.",
        )

    # A combined format already contains audio; do not add or count a second
    # audio stream that the selector would discard during merging.
    if video is not None and _has_audio(video):
        audio = None
    elif audio is not None and video is not None and audio.get("format_id") == video.get("format_id"):
        audio = None

    audio_stream = audio or (video if _has_audio(video) else None)
    if audio_stream is None:
        raise AppError(
            "This video has no audio stream available.",
            "no_audio",
            "The video cannot be saved as a playable video file.",
        )

    actual_height = int(video.get("height") or 0) or None
    video_codec = _codec(video.get("vcodec"))
    audio_codec = _codec(audio_stream.get("acodec"))
    max_available_height = max(
        (int(fmt.get("height") or 0) for fmt in formats if _is_video(fmt)),
        default=0,
    )

    if requested_height and actual_height:
        if actual_height < requested_height:
            if (
                mode == "mp4"
                and video_codec.startswith("avc1")
                and max_available_height >= requested_height
            ):
                warnings.append(
                    f"MP4-compatible H.264 is capped at {actual_height}p for this video. "
                    f"Choose Best Quality to keep {requested_height}p, or MP4 Re-encode to convert it."
                )
            else:
                warnings.append(
                    f"{requested_height}p was not available; using the nearest lower resolution ({actual_height}p)."
                )
        elif actual_height > requested_height:
            warnings.append(
                f"No format at or below {requested_height}p was available; using {actual_height}p."
            )
    elif (
        mode == "mp4"
        and video_codec.startswith("avc1")
        and max_available_height > (actual_height or 0)
    ):
        warnings.append(
            f"MP4-compatible H.264 is capped at {actual_height}p for this video. "
            f"Best Quality keeps up to {max_available_height}p."
        )

    postprocess = "none"
    if mode == "reencode":
        postprocess = "transcode"
        warnings.append("Re-encoding to H.264/AAC. This can take a long time and use significant CPU.")
    elif mode == "mp4":
        postprocess, strict = mp4_postprocess(video, audio)
        if postprocess == "audio":
            warnings.append(
                "The video stream is MP4-compatible, but the audio codec is not. "
                "Only the audio will be re-encoded to AAC."
            )
        elif postprocess == "transcode":
            warnings.append(
                "No MP4-compatible video stream was available; re-encoding to H.264/AAC. "
                "This preserves playability but takes longer."
            )
        elif not strict:
            warnings.append(
                f"Using {video_codec} / {audio_codec} in MP4. "
                "It will be remuxed without quality loss, but may need a recent player."
            )

    container = "mp4" if mode in ("mp4", "reencode") else "mkv"
    merge_output_format = "mp4" if mode == "mp4" and postprocess == "none" else "mkv"

    video_summary = summarize_format(video)
    audio_summary = summarize_format(audio) if audio else None
    if video_summary.get("filesize") is None:
        video_summary["filesize"] = _estimate_size(video, duration)
    if audio_summary and audio_summary.get("filesize") is None:
        audio_summary["filesize"] = _estimate_size(audio, duration)

    estimated = None
    sizes = [
        s
        for s in (
            video_summary.get("filesize"),
            audio_summary.get("filesize") if audio_summary else None,
        )
        if s
    ]
    if sizes:
        estimated = sum(sizes)
    if postprocess != "none" and estimated:
        warnings.append("Estimated size is based on the source streams; re-encoding may change it.")

    playability_note = ""
    if mode == "best":
        playability_note = "AV1/VP9 video may need VLC or mpv to play."
    elif mode == "mp4" and postprocess == "transcode":
        playability_note = "The final file is H.264/AAC MP4 and should play in most players."
    elif mode == "mp4" and video_codec.startswith(("av01", "hev1", "hvc1")):
        playability_note = "AV1/HEVC in MP4 may require a recent player."
    elif mode == "reencode":
        playability_note = "The final file is H.264/AAC MP4 and should play in most players."

    return {
        "download_type": "video",
        "mode": mode,
        "mode_label": VIDEO_MODES[mode]["label"],
        "container": container,
        "merge_output_format": merge_output_format,
        "format_selector": selector,
        "format_selectors": selectors,
        "video_format": video_summary,
        "audio_format": audio_summary,
        "combined": bool(_has_audio(video)),
        "requested_height": requested_height,
        "actual_height": actual_height,
        "fallback": bool(requested_height and actual_height and actual_height != requested_height),
        "reencode": postprocess != "none",
        "postprocess": postprocess,
        "estimated_size": estimated,
        "duration": duration,
        "warnings": warnings,
        "playability_note": playability_note,
    }
