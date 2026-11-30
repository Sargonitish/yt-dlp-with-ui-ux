"""YT-DLP PRO - local entry point and security middleware."""
from __future__ import annotations

import atexit
import os
import signal
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException

from config import (
    APP_NAME,
    APP_VERSION,
    DEFAULT_PORT,
    HOST,
    MAX_TASKS,
    ensure_dirs,
)
from core.security import (
    ValidationError,
    host_is_allowed,
    new_session_token,
    origin_is_allowed,
    tokens_match,
)
from core.storage import HistoryManager, SettingsManager
from core.system import clean_orphans, dependency_status, get_ytdlp_version, install_hint, ytdlp_age_days
from downloader.errors import AppError
from downloader.progress import EventBus
from downloader.tasks import TaskManager
from routes.download import download_bp
from routes.history import history_bp
from routes.main import main_bp
from routes.settings import settings_bp


def open_browser_when_ready(url: str, port: int, timeout: float = 20.0) -> None:
    """Open the browser only after the local server accepts connections."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((HOST, port), timeout=0.25):
                break
        except OSError:
            time.sleep(0.2)
    try:
        webbrowser.open(url)
    except Exception:
        pass


def find_free_port(start: int = DEFAULT_PORT, attempts: int = 25) -> int:
    for port in range(start, start + attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((HOST, port))
            except OSError:
                continue
            return port
    raise RuntimeError(f"No free port found between {start} and {start + attempts - 1}.")


def create_app(port: int | None = None) -> Flask:
    ensure_dirs()
    app = Flask(__name__, static_folder="static", template_folder="templates")
    app.config.update(
        SESSION_TOKEN=new_session_token(),
        PORT=port or DEFAULT_PORT,
        MAX_CONTENT_LENGTH=1024 * 1024,
        JSON_SORT_KEYS=False,
    )

    settings = SettingsManager()
    history = HistoryManager()
    bus = EventBus()
    manager = TaskManager(settings, history, bus)

    app.config.update(SETTINGS=settings, HISTORY=history, BUS=bus, TASKS=manager, META_HITS={})

    app.register_blueprint(main_bp)
    app.register_blueprint(download_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(history_bp)

    _install_security(app)
    _install_error_handlers(app)
    manager.start()
    atexit.register(lambda: manager.shutdown(timeout=3))
    return app


def _install_security(app: Flask) -> None:
    @app.before_request
    def security_checks():
        port = int(app.config["PORT"])
        if not host_is_allowed(request.host, port):
            return jsonify({"ok": False, "error": {"code": "bad_host", "message": "Invalid Host header."}}), 400

        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            origin = request.headers.get("Origin")
            referer = request.headers.get("Referer")
            if origin and not origin_is_allowed(origin, port):
                return jsonify({"ok": False, "error": {"code": "bad_origin", "message": "Cross-origin request rejected."}}), 403
            if not origin and referer and not origin_is_allowed(referer, port):
                return jsonify({"ok": False, "error": {"code": "bad_origin", "message": "Cross-origin request rejected."}}), 403

        if request.path.startswith("/api/"):
            expected = app.config["SESSION_TOKEN"]
            header_token = request.headers.get("X-Session-Token")
            query_token = request.args.get("token")
            provided = header_token
            if not provided and request.method == "GET":
                provided = query_token
            if not tokens_match(expected, provided):
                return jsonify({"ok": False, "error": {"code": "invalid_token", "message": "Invalid or missing session token. Reload the page."}}), 403
        return None

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=(), payment=()",
        )
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "connect-src 'self'; media-src 'self'; font-src 'self'; object-src 'none'; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
        )
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response


def _install_error_handlers(app: Flask) -> None:
    @app.errorhandler(AppError)
    def handle_app_error(exc: AppError):
        return jsonify({"ok": False, "error": exc.to_dict()}), exc.http_status

    @app.errorhandler(ValidationError)
    def handle_validation_error(exc: ValidationError):
        return jsonify({"ok": False, "error": {"code": exc.code, "message": exc.message}}), 400

    @app.errorhandler(HTTPException)
    def handle_http_error(exc: HTTPException):
        if request.path.startswith("/api/"):
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": {
                            "code": exc.name.lower().replace(" ", "_"),
                            "message": exc.description or exc.name,
                        },
                    }
                ),
                exc.code,
            )
        return exc

    @app.errorhandler(Exception)
    def handle_unexpected(exc: Exception):
        app.logger.exception("Unhandled error")
        if request.path.startswith("/api/"):
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": {
                            "code": "internal_error",
                            "message": "An unexpected error occurred.",
                            "details": f"{type(exc).__name__}: {exc}",
                        },
                    }
                ),
                500,
            )
        return "Internal Server Error", 500


def print_startup_report(settings: SettingsManager) -> None:
    print("=" * 66)
    print(f"  {APP_NAME} v{APP_VERSION}")
    print("=" * 66)
    status = dependency_status(settings.get("js_runtime", "auto"))
    py = status["python"]
    print(f"  Python      : {py['version']} ({py['executable']})")
    print(f"  Platform    : {py['platform']}")

    ytdlp = status["ytdlp"]
    age = ytdlp.get("age_days")
    age_text = f"{age} days old" if age is not None else "age unknown"
    mark = "!" if ytdlp.get("stale") else "OK"
    print(f"  yt-dlp      : {ytdlp.get('version') or 'MISSING'} ({age_text}) [{mark}]")

    for key in ("ffmpeg", "ffprobe"):
        dep = status[key]
        print(f"  {key:<12}: {'OK' if dep['available'] else 'MISSING'} {dep.get('version') or ''}")
    js = status["js_runtime"]
    print(f"  JS runtime  : {js.get('name') or 'MISSING'} {js.get('version') or ''}".rstrip())
    tk = status["tkinter"]
    print(f"  tkinter     : {'OK' if tk['usable'] else ('installed, no display' if tk['available'] else 'MISSING')}")
    print(f"  zenity      : {'OK' if status['zenity']['available'] else 'not found'}")

    if status["warnings"]:
        print("-" * 66)
        for warning in status["warnings"]:
            print(f"  WARNING: {warning}")
    missing = []
    if not status["ffmpeg"]["available"]:
        missing.append(("ffmpeg", install_hint("ffmpeg")))
    if not status["ffprobe"]["available"]:
        missing.append(("ffprobe", install_hint("ffmpeg")))
    if not js["available"]:
        missing.append(("Deno/Node", install_hint("deno")))
    if not tk["available"]:
        missing.append(("tkinter", install_hint("tkinter")))
    if missing:
        print("-" * 66)
        print("  Install missing dependencies:")
        for name, hint in missing:
            print(f"    {name}: {hint}")
    print("=" * 66)


def main() -> None:
    if "--folder-picker" in sys.argv:
        from core.folder_picker import run_picker_cli

        run_picker_cli()
        return

    if "--help" in sys.argv or "-h" in sys.argv:
        print("Usage: python app.py [--no-browser] [--folder-picker]")
        return

    port = find_free_port()
    app = create_app(port=port)
    settings: SettingsManager = app.config["SETTINGS"]
    ensure_dirs()
    removed = clean_orphans()
    if removed:
        print(f"Cleaned {removed} orphaned temp director{'y' if removed == 1 else 'ies'}.")

    print_startup_report(settings)
    url = f"http://{HOST}:{port}/"
    print(f"  Open: {url}")
    print("  Press Ctrl+C to stop.\n")

    manager: TaskManager = app.config["TASKS"]

    def _shutdown(signum=None, frame=None):
        print("\nShutting down, cancelling active downloads…")
        manager.shutdown(timeout=8)
        raise SystemExit(0)

    try:
        signal.signal(signal.SIGINT, _shutdown)
        signal.signal(signal.SIGTERM, _shutdown)
    except (ValueError, OSError):
        pass

    if "--no-browser" not in sys.argv:
        threading.Thread(
            target=open_browser_when_ready,
            args=(url, port),
            daemon=True,
        ).start()

    app.run(host=HOST, port=port, threaded=True, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
