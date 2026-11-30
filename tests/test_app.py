"""Flask API and security middleware tests (offline)."""
from __future__ import annotations

import socket
import threading

import pytest

from app import create_app, open_browser_when_ready


@pytest.fixture(scope="module")
def app():
    application = create_app(port=5000)
    application.config["TESTING"] = True
    yield application
    application.config["TASKS"].shutdown(timeout=2)


@pytest.fixture()
def client(app):
    return app.test_client()


def auth(app):
    return {"X-Session-Token": app.config["SESSION_TOKEN"]}


def test_index_page_serves_token(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b'name="session-token"' in response.data
    assert "Content-Security-Policy" in response.headers
    assert "script-src 'self'" in response.headers["Content-Security-Policy"]


def test_bad_host_is_rejected(client):
    response = client.get("/", headers={"Host": "evil.example.com"})
    assert response.status_code == 400


def test_api_requires_token(client, app):
    response = client.get("/api/status")
    assert response.status_code == 403
    response = client.get("/api/status", headers=auth(app))
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["ok"] is True
    assert "dependencies" in payload


def test_cross_origin_post_is_rejected(client, app):
    response = client.post(
        "/api/legal/ack",
        json={},
        headers={**auth(app), "Origin": "https://evil.example.com"},
    )
    assert response.status_code == 403


def test_same_origin_post_is_allowed(client, app):
    response = client.post(
        "/api/legal/ack",
        json={},
        headers={**auth(app), "Origin": "http://localhost:5000"},
    )
    assert response.status_code == 200
    app.config["SETTINGS"].update({"legal_ack": False})


def test_invalid_url_is_rejected_before_network(client, app):
    response = client.post(
        "/api/plan",
        json={"url": "https://evil.example.com/watch?v=dQw4w9WgXcQ"},
        headers=auth(app),
    )
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "unsupported_host"


def test_playlist_url_is_rejected(client, app):
    response = client.post(
        "/api/metadata",
        json={"url": "https://www.youtube.com/playlist?list=PL123"},
        headers=auth(app),
    )
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] in ("invalid_video_id", "playlist")


def test_invalid_thumbnail_id(client, app):
    response = client.get(f"/api/thumb/not-an-id?token={app.config['SESSION_TOKEN']}")
    assert response.status_code == 400


def test_unknown_api_route_returns_json(client, app):
    response = client.get("/api/does-not-exist", headers=auth(app))
    assert response.status_code == 404
    assert response.get_json()["ok"] is False


def test_open_browser_waits_for_listening_port(monkeypatch):
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    opened = []
    monkeypatch.setattr("app.webbrowser.open", lambda url: opened.append(url))

    worker = threading.Thread(
        target=open_browser_when_ready,
        args=("http://127.0.0.1/test/", port, 3.0),
        daemon=True,
    )
    worker.start()
    worker.join(5)
    server.close()

    assert opened == ["http://127.0.0.1/test/"]


def test_folder_validation_endpoint(client, app, tmp_path):
    response = client.post(
        "/api/validate-folder",
        json={"path": str(tmp_path)},
        headers=auth(app),
    )
    assert response.status_code == 200
    assert response.get_json()["ok"] is True

    response = client.post(
        "/api/validate-folder",
        json={"path": "/etc"},
        headers=auth(app),
    )
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "protected_path"
