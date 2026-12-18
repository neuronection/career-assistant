"""Career route-class dispatch, canonical/alias MCP parity and shell-attached
machine-route behaviour (plan 258 T3.2 / §4.1, §4.5).
"""

from __future__ import annotations

import logging

from app.main import app
from tests.mcp_probe import INITIALIZE

DEPRECATION = "@1797033600"
SUNSET = "Wed, 30 Jun 2027 00:00:00 GMT"
ALIAS_TELEMETRY = "alias_route_hit product=career alias=/mcp canonical=/api/v1/mcp-server"
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}


def _header_map(response) -> dict[str, str]:
    return {key.lower(): value for key, value in response.headers.items()}


def _alias_logs(caplog) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.getMessage().startswith(ALIAS_TELEMETRY)]


def test_middleware_order_runs_route_class_before_shell_csrf_session():
    names = [m.cls.__name__ for m in app.user_middleware]
    assert names.index("RouteClassMiddleware") < names.index("ShellGateMiddleware")
    assert names.index("ShellGateMiddleware") < names.index("CsrfMiddleware")
    assert names.index("CsrfMiddleware") < names.index("SessionAuthMiddleware")
    assert names.index("SessionAuthMiddleware") < names.index("ProfileBindingMiddleware")


async def test_canonical_and_root_alias_parity_headers_and_telemetry(
    client, commit_mcp_token, caplog
):
    token = commit_mcp_token()[2]
    auth = {"Authorization": f"Bearer {token}", **MCP_HEADERS}

    caplog.set_level(logging.INFO)
    async with app.state.mcp_asgi.lifespan(app):
        canonical = await client.post("/api/v1/mcp-server", json=INITIALIZE, headers=auth)
        assert canonical.status_code == 200, canonical.text
        headers = _header_map(canonical)
        assert "deprecation" not in headers
        assert "sunset" not in headers
        assert "link" not in headers

        alias = await client.post("/mcp", json=INITIALIZE, headers=auth)
        assert alias.status_code == 200, alias.text
        alias_headers = _header_map(alias)
        assert alias_headers["deprecation"] == DEPRECATION
        assert alias_headers["sunset"] == SUNSET
        assert "/api/v1/mcp-server" in alias_headers["link"]

        hits = _alias_logs(caplog)
        assert len(hits) == 1
        assert hits[0].getMessage() == (
            "alias_route_hit product=career alias=/mcp canonical=/api/v1/mcp-server method=POST"
        )
        # Canonical traffic never emits the alias telemetry.
        caplog.clear()
        again = await client.post("/api/v1/mcp-server", json=INITIALIZE, headers=auth)
        assert again.status_code == 200
        assert _alias_logs(caplog) == []
        assert "Deprecation" not in again.headers


async def test_machine_route_requires_valid_binding_and_rejects_cookie_or_session_bearer(
    client, commit_mcp_token, auth_headers
):
    # Missing credential ⇒ 401 with challenge, no trailing-slash redirect.
    for path in ("/api/v1/mcp-server", "/mcp"):
        anonymous = await client.post(
            path, json=INITIALIZE, headers=MCP_HEADERS, follow_redirects=False
        )
        assert anonymous.status_code == 401, (path, anonymous.status_code)
        assert "www-authenticate" in _header_map(anonymous)
        if path == "/mcp":
            alias_headers = _header_map(anonymous)
            assert alias_headers["deprecation"] == DEPRECATION
            assert alias_headers["sunset"] == SUNSET
            assert "/api/v1/mcp-server" in alias_headers["link"]
        else:
            assert "deprecation" not in _header_map(anonymous)

    invalid = await client.post(
        "/api/v1/mcp-server",
        json=INITIALIZE,
        headers={"Authorization": "Bearer definitely-not-a-valid-token", **MCP_HEADERS},
    )
    assert invalid.status_code == 401

    # Browser cookie (and cookie + machine bearer mixed) is never authority.
    token = commit_mcp_token()[2]
    cookie_only = await client.post(
        "/api/v1/mcp-server",
        json=INITIALIZE,
        headers={"Cookie": auth_headers["Cookie"], **MCP_HEADERS},
    )
    assert cookie_only.status_code == 403
    mixed = await client.post(
        "/api/v1/mcp-server",
        json=INITIALIZE,
        headers={
            "Cookie": auth_headers["Cookie"],
            "Authorization": f"Bearer {token}",
            **MCP_HEADERS,
        },
    )
    assert mixed.status_code == 403

    session_bearer = await client.post(
        "/api/v1/mcp-server",
        json=INITIALIZE,
        headers={
            "Authorization": auth_headers["Authorization"],
            **MCP_HEADERS,
        },
    )
    assert session_bearer.status_code == 403


async def test_desktop_shell_attached_valid_binding_token_reaches_both_mounts(
    client, commit_mcp_token, auth_headers, monkeypatch, tmp_path
):
    from httpx import ASGITransport

    import app.ai.mcp_server as mcp_server_module
    import app.main as main_module
    from app.services.mcp import bindings as bindings_module
    from tests.conftest import CleanJarClient
    from tests.settings_factory import settings_from_env_file

    monkeypatch.setenv("CAREER_SHELL", "1")
    application_settings = settings_from_env_file(
        None,
        config_dir=tmp_path / "config",
        data_dir=tmp_path,
        spa_dist=str(tmp_path / "no-spa"),
        identity_mode="desktop",
    )
    monkeypatch.setattr(main_module, "settings", application_settings)
    monkeypatch.setattr(bindings_module, "settings", application_settings)
    monkeypatch.setattr(mcp_server_module, "settings", application_settings)
    from app.desktop import shell_token

    shell_token.reset()
    try:
        application = main_module.create_app(settings=application_settings)
        assert application.state.auth.shell_attached is True
        assert application.state.auth.config.require_shell_secret is True
        names = [m.cls.__name__ for m in application.user_middleware]
        assert "ShellGateMiddleware" in names
        assert names.index("RouteClassMiddleware") < names.index("ShellGateMiddleware")
        assert names.index("ShellGateMiddleware") < names.index("CsrfMiddleware")

        token = commit_mcp_token()[2]
        auth = {"Authorization": f"Bearer {token}", **MCP_HEADERS}
        async with (
            application.state.mcp_asgi.lifespan(application),
            CleanJarClient(
                transport=ASGITransport(app=application), base_url="http://test"
            ) as desktop_client,
        ):
            canonical = await desktop_client.post(
                "/api/v1/mcp-server", json=INITIALIZE, headers=auth
            )
            assert canonical.status_code == 200, canonical.text
            alias = await desktop_client.post("/mcp", json=INITIALIZE, headers=auth)
            assert alias.status_code == 200, alias.text

            # Missing/invalid machine credential fails closed; browser cookie,
            # session bearer and mixed credentials are rejected without any
            # fallback to session/shell authority.
            for path in ("/api/v1/mcp-server", "/mcp"):
                missing = await desktop_client.post(path, json=INITIALIZE, headers=MCP_HEADERS)
                assert missing.status_code == 401
                invalid = await desktop_client.post(
                    path,
                    json=INITIALIZE,
                    headers={"Authorization": "Bearer bogus", **MCP_HEADERS},
                )
                assert invalid.status_code == 401
                cookie_only = await desktop_client.post(
                    path,
                    json=INITIALIZE,
                    headers={"Cookie": auth_headers["Cookie"], **MCP_HEADERS},
                )
                assert cookie_only.status_code == 403
                mixed = await desktop_client.post(
                    path,
                    json=INITIALIZE,
                    headers={
                        "Cookie": auth_headers["Cookie"],
                        "Authorization": f"Bearer {token}",
                        **MCP_HEADERS,
                    },
                )
                assert mixed.status_code == 403
            session_bearer = await desktop_client.post(
                "/api/v1/mcp-server",
                json=INITIALIZE,
                headers={"Authorization": auth_headers["Authorization"], **MCP_HEADERS},
            )
            assert session_bearer.status_code in (401, 403)
    finally:
        shell_token.reset()


async def test_management_routes_reject_machine_tokens(client, commit_mcp_token):
    token = commit_mcp_token()[2]
    for path in (
        "/api/v1/me/mcp-clients",
        "/api/v1/me/feed-tokens",
        "/api/v1/admin/mcp-server/status",
    ):
        response = await client.get(path, headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 403, (path, response.status_code)


async def test_descriptor_is_exact_session_route_before_machine_mount(client, commit_mcp_token):
    token = commit_mcp_token()[2]
    # Machine bearer on the exact descriptor route is a session route ⇒ 401/403,
    # never FastMCP.
    response = await client.get(
        "/api/v1/mcp-server/descriptor",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code in (401, 403)
    # Session browser request reaches the descriptor and never the machine mount.
    from tests.conftest import mint_session_headers

    session = mint_session_headers(email="descriptor@example.com")
    ok = await client.get("/api/v1/mcp-server/descriptor", headers=session)
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["endpoint"].endswith("/api/v1/mcp-server")
    assert body["local_alias"].endswith("/mcp")
    assert body["remote_enabled"] is False
    assert {"career.read", "career.propose"} == set(body["scopes"])


async def test_public_and_session_instance_routes_are_classified(client):
    assert (await client.get("/api/v1/instance/config")).status_code == 200
    assert (await client.get("/api/v1/instance/update-check")).status_code == 401
    # Public endpoint-token feed route ignores cookies/session authority; an
    # anonymous request reaches validation (422), never the session gate.
    assert (await client.get("/api/v1/me/calendar.ics")).status_code == 422
    # Render beacon is public; AI MCP servers bridge is management/session.
    assert (await client.post("/api/v1/shell/rendered")).status_code == 204
    assert (await client.get("/api/v1/ai/mcp/servers")).status_code == 401


async def test_unknown_bearer_rejected_at_route_class_before_fastmcp(client, monkeypatch):
    import app.ai.mcp_server as mcp_server_module
    from app.services.mcp import bindings as mcp_bindings

    def _fastmcp_reached():
        raise AssertionError("FastMCP verifier reached for an unknown bearer token")

    monkeypatch.setattr(mcp_server_module, "_session", _fastmcp_reached)
    token = "unknown-bearer-token-not-in-db"
    assert mcp_bindings.verify_machine_token({"path": "/api/v1/mcp-server"}, token) is False
    response = await client.post(
        "/api/v1/mcp-server",
        json=INITIALIZE,
        headers={"Authorization": f"Bearer {token}", **MCP_HEADERS},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid machine credential"


async def test_legacy_committed_token_reaches_local_roots_but_not_descriptor(
    client, commit_mcp_token
):
    token = commit_mcp_token(legacy_local_only=True)[2]
    headers = {"Authorization": f"Bearer {token}", **MCP_HEADERS}
    async with app.state.mcp_asgi.lifespan(app):
        for path in ("/api/v1/mcp-server", "/mcp"):
            response = await client.post(path, json=INITIALIZE, headers=headers)
            assert response.status_code == 200, (path, response.text)
    descriptor = await client.get(
        "/api/v1/mcp-server/descriptor",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert descriptor.status_code in (401, 403)


async def test_management_auth_and_validation_errors_set_no_store(client):
    pair = await client.post("/api/v1/me/mcp-clients/pair", json={"label": "No auth"})
    assert pair.status_code in (401, 403)
    assert pair.headers["cache-control"] == "no-store"
    assert pair.headers["pragma"] == "no-cache"
    exchange = await client.post("/api/v1/me/mcp-clients/exchange", json={"code": "not-a-code"})
    assert exchange.status_code in (400, 401, 403, 415)
    assert exchange.headers["cache-control"] == "no-store"
    assert exchange.headers["pragma"] == "no-cache"
