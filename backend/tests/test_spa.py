"""SPA serving behavior: dist mount, index fallback, API 404 semantics."""

import sys
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

import app.main as main_module
from app.core.config import settings
from app.main import _find_spa_dist, create_app


@pytest.fixture
def spa_dist(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><html><body><div id=root></div></body></html>")
    (dist / "assets" / "app.js").write_text("console.log('app');")
    return dist


@pytest.fixture
def no_local_dist(monkeypatch):
    """Neutralize repo/frozen dist detection so tests are deterministic."""
    monkeypatch.setattr(settings, "spa_dist", "")
    monkeypatch.setattr(sys, "_MEIPASS", None, raising=False)
    yield


def _make_app(monkeypatch, dist: Path | None):
    monkeypatch.setattr(main_module, "_find_spa_dist", lambda: dist)
    return create_app()


async def _client(app) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def test_find_spa_dist_honors_explicit_setting(spa_dist, monkeypatch):
    monkeypatch.setattr(settings, "spa_dist", str(spa_dist))
    assert _find_spa_dist() == spa_dist


def test_find_spa_dist_ignores_dir_without_index(tmp_path: Path, monkeypatch):
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setattr(settings, "spa_dist", str(empty))
    found = _find_spa_dist()
    assert found is None or found != empty


def test_spa_build_available_explicit_and_repo_root_discovery(tmp_path: Path, monkeypatch):
    import sys
    from types import SimpleNamespace

    from app.auth import route_rules

    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html></html>")
    assert route_rules.spa_build_available(SimpleNamespace(spa_dist=str(dist))) is True
    assert (
        route_rules.spa_build_available(SimpleNamespace(spa_dist=str(tmp_path / "missing")))
        is False
    )

    fake_root = tmp_path / "fake-repo"
    (fake_root / "backend" / "app" / "auth").mkdir(parents=True)
    (fake_root / "frontend" / "dist").mkdir(parents=True)
    (fake_root / "frontend" / "dist" / "index.html").write_text("<html></html>")
    monkeypatch.setattr(route_rules, "__file__", str(fake_root / "backend/app/auth/route_rules.py"))
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)
    assert route_rules.spa_build_available(SimpleNamespace(spa_dist="")) is True


async def test_spa_dist_serves_index(spa_dist, monkeypatch):
    app = _make_app(monkeypatch, spa_dist)
    async with await _client(app) as client:
        response = await client.get("/")
        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]
        assert "<div id=root>" in response.text


async def test_unknown_spa_route_falls_back_to_index(spa_dist, monkeypatch):
    app = _make_app(monkeypatch, spa_dist)
    async with await _client(app) as client:
        response = await client.get("/settings/ai")
        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]


async def test_missing_asset_returns_real_404(spa_dist, monkeypatch):
    app = _make_app(monkeypatch, spa_dist)
    async with await _client(app) as client:
        response = await client.get("/assets/missing-chunk.js")
        assert response.status_code == 404


async def test_existing_static_asset_is_served(spa_dist, monkeypatch):
    app = _make_app(monkeypatch, spa_dist)
    async with await _client(app) as client:
        response = await client.get("/assets/app.js")
        assert response.status_code == 200
        assert "console.log" in response.text


async def test_unmatched_api_path_returns_json_404_not_html(spa_dist, monkeypatch):
    from tests.conftest import mint_session_headers

    app = _make_app(monkeypatch, spa_dist)
    async with await _client(app) as client:
        # Anonymous ⇒ 401 (session enforcement, §4.2) — the JSON-404
        # contract below is the authenticated answer to a missing route.
        anonymous = await client.get("/api/v1/does-not-exist")
        assert anonymous.status_code == 401
        response = await client.get("/api/v1/does-not-exist", headers=mint_session_headers())
        assert response.status_code == 404
        assert "application/json" in response.headers["content-type"]
        assert response.json() == {"detail": "Not Found"}


async def test_health_still_works_alongside_spa(spa_dist, monkeypatch):
    app = _make_app(monkeypatch, spa_dist)
    async with await _client(app) as client:
        response = await client.get("/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"


async def test_without_dist_api_only_mode(no_local_dist, monkeypatch):
    app = _make_app(monkeypatch, None)
    async with await _client(app) as client:
        response = await client.get("/")
        assert response.status_code == 404
        assert "application/json" in response.headers["content-type"]


async def test_shell_rendered_beacon_sets_state(spa_dist, monkeypatch):
    app = _make_app(monkeypatch, spa_dist)
    assert getattr(app.state, "spa_rendered", False) is False
    async with await _client(app) as client:
        response = await client.post("/api/v1/shell/rendered")
    assert response.status_code == 204
    assert app.state.spa_rendered is True
