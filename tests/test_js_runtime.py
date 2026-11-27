"""Tests for yt-dlp JavaScript runtime/challenge-solver options."""
from __future__ import annotations

from downloader import js_runtime


def test_js_options_allow_solver_fallback_when_package_missing(monkeypatch):
    monkeypatch.setattr(js_runtime, "has_local_solver", lambda: False)
    monkeypatch.setattr(
        js_runtime,
        "check_js_runtime",
        lambda preferred: {
            "available": True,
            "name": "deno",
            "path": "/usr/local/bin/deno",
            "version": "deno 2.9.5",
        },
    )
    opts = js_runtime.js_options({"js_runtime": "auto"})
    assert opts["remote_components"] == {"ejs:github"}
    assert opts["js_runtimes"] == {"deno": {"path": "/usr/local/bin/deno"}}


def test_js_options_use_local_solver_without_remote_fetch(monkeypatch):
    monkeypatch.setattr(js_runtime, "has_local_solver", lambda: True)
    monkeypatch.setattr(
        js_runtime,
        "check_js_runtime",
        lambda preferred: {
            "available": True,
            "name": "deno",
            "path": "/usr/local/bin/deno",
            "version": "deno 2.9.5",
        },
    )
    opts = js_runtime.js_options({"js_runtime": "auto"})
    assert "remote_components" not in opts
    assert opts["js_runtimes"] == {"deno": {"path": "/usr/local/bin/deno"}}


def test_js_options_respect_configured_node(monkeypatch):
    monkeypatch.setattr(js_runtime, "has_local_solver", lambda: True)
    monkeypatch.setattr(
        js_runtime,
        "check_js_runtime",
        lambda preferred: {
            "available": True,
            "name": "node",
            "path": "/usr/bin/node",
            "version": "v22",
        },
    )
    opts = js_runtime.js_options({"js_runtime": "node"})
    assert opts["js_runtimes"] == {"node": {"path": "/usr/bin/node"}}


def test_js_options_work_without_any_runtime(monkeypatch):
    monkeypatch.setattr(js_runtime, "has_local_solver", lambda: True)
    monkeypatch.setattr(
        js_runtime,
        "check_js_runtime",
        lambda preferred: {
            "available": False,
            "name": None,
            "path": None,
            "version": None,
        },
    )
    opts = js_runtime.js_options({"js_runtime": "auto"})
    assert "js_runtimes" not in opts
    assert "remote_components" not in opts


def test_remote_solver_is_not_requested_without_runtime(monkeypatch):
    monkeypatch.setattr(js_runtime, "has_local_solver", lambda: False)
    monkeypatch.setattr(
        js_runtime,
        "check_js_runtime",
        lambda preferred: {
            "available": False,
            "name": None,
            "path": None,
            "version": None,
        },
    )
    opts = js_runtime.js_options({"js_runtime": "auto"})
    assert opts == {}
