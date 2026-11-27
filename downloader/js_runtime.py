"""yt-dlp JavaScript runtime and challenge-solver configuration.

YouTube sometimes requires solving a JavaScript challenge before it exposes
media formats. yt-dlp needs a supported runtime (Deno or Node) and a solver
script. The ``yt-dlp-ejs`` package provides that script locally; if the package
is missing, yt-dlp can fetch it from its official GitHub release instead.
"""
from __future__ import annotations

import importlib.util
from typing import Any

from core.system import check_js_runtime


def has_local_solver() -> bool:
    try:
        return importlib.util.find_spec("yt_dlp_ejs") is not None
    except (ImportError, ValueError):
        return False


def js_options(settings: dict | None = None) -> dict[str, Any]:
    """Return yt-dlp options that make JS challenge solving reliable.

    Only the runtime name and executable path are passed. No credentials or
    cookie values are involved.
    """
    settings = settings or {}
    preferred = str(settings.get("js_runtime") or "auto").strip().lower()
    opts: dict[str, Any] = {}
    runtime = check_js_runtime(preferred)
    if runtime.get("available") and runtime.get("name"):
        config: dict[str, Any] = {}
        if runtime.get("path"):
            config["path"] = runtime["path"]
        opts["js_runtimes"] = {runtime["name"]: config}
        if not has_local_solver():
            # The local package is preferred. This fallback keeps extraction
            # working when the package was not installed with requirements.txt.
            # It is pointless without a JavaScript runtime.
            opts["remote_components"] = {"ejs:github"}
    return opts
