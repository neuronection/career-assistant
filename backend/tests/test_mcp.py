"""MCP server + client bridge (plan 119.2).

Token lifecycle, scope projection and the per-token tool/resource
surface live in ``test_mcp_surface.py``; this module keeps the client
bridge (registration, discovery, namespaced + audited invocation) and
the admin API round-trip.
"""

from uuid import UUID

import pytest
from sqlalchemy import select

from app.extensions.mcp_bridge import MCPBridgeService
from app.models.ai_model import AIGeneration
from app.models.enums import AITaskType
from tests.conftest import _uid


async def test_bridge_registration_discovery_and_invoke(
    client, auth_headers, profile_ready, seeded_catalog, db, monkeypatch
):
    from fastmcp import Client, FastMCP

    remote = FastMCP("external")

    @remote.tool
    def echo(text: str) -> str:
        """Echo the text back."""
        return f"echo: {text}"

    service = MCPBridgeService(db)
    monkeypatch.setattr(service, "_client_for", lambda row: (Client(remote), None))

    row = await service.register(
        name="external-1",
        transport="http",
        url="http://127.0.0.1:1/mcp",
        token="bridge-token",
        created_by=UUID(_uid(auth_headers)),
    )
    assert row.enabled is False

    # Invoke before enable/refresh → refused.
    with pytest.raises(Exception):  # noqa: B017 -- intentional broad rejection assertion
        await service.invoke(row.id, "echo", {"text": "hi"}, user_id=None)

    refreshed = await service.refresh(row.id)
    assert [t["name"] for t in refreshed.discovered_tools] == ["echo"]
    assert refreshed.enabled_tools == [], "discovery never auto-enables"

    with pytest.raises(Exception):  # noqa: B017 -- intentional broad rejection assertion
        await service.invoke(row.id, "echo", {"text": "hi"}, user_id=None)

    await service.set_enabled(row.id, True)
    await service.set_tool_enabled(row.id, "echo", True)
    result = await service.invoke(row.id, "echo", {"text": "hi"}, user_id=None)
    assert result["content"] == ["echo: hi"]
    assert result["is_error"] is False

    audit = (
        (
            await db.execute(
                select(AIGeneration).where(AIGeneration.task_type == AITaskType.MCP_TOOL_CALL.value)
            )
        )
        .scalars()
        .one()
    )
    assert audit.prompt == f"mcp:{row.name}:echo"
    assert audit.provider == "mcp"
    assert audit.model == "external-1"


async def test_bridge_admin_api_round_trip(
    client, client_admin_headers, profile_ready, seeded_catalog, db
):
    status = await client.get("/api/v1/admin/mcp-server/status", headers=client_admin_headers)
    assert status.status_code == 200, status.text
    assert status.json()["propose_enabled"] is True
    assert status.json()["write_tools"] == ["profile_update"]
    assert status.json()["endpoint"].endswith("/api/v1/mcp-server")

    minted = await client.post(
        "/api/v1/ai/mcp/tokens",
        json={"label": "Desktop", "scopes": ["read"]},
        headers=client_admin_headers,
    )
    assert minted.status_code == 201, minted.text
    assert minted.headers["cache-control"] == "no-store"
    assert minted.headers["pragma"] == "no-cache"
    assert minted.json()["token"]
    assert minted.json()["scopes"] == ["career.read"]
    assert "token_hash" not in minted.json()

    write_minted = await client.post(
        "/api/v1/ai/mcp/tokens",
        json={"label": "Proposal Writer", "scopes": ["read", "write"]},
        headers=client_admin_headers,
    )
    assert write_minted.status_code == 201, write_minted.text
    assert write_minted.json()["scopes"] == ["career.read", "career.propose"]

    disabled = await client.put(
        "/api/v1/ai/mcp/settings",
        json={"write_enabled": False},
        headers=client_admin_headers,
    )
    assert disabled.status_code == 200
    assert disabled.json()["write_enabled"] is False
    assert disabled.json()["write_tools"] == []
    enabled = await client.put(
        "/api/v1/ai/mcp/settings",
        json={"write_enabled": True},
        headers=client_admin_headers,
    )
    assert enabled.status_code == 200
    assert "profile_update" in enabled.json()["write_tools"]
    assert "application_transition" not in enabled.json()["write_tools"]

    listed = await client.get("/api/v1/ai/mcp/tokens", headers=client_admin_headers)
    assert {row["label"] for row in listed.json()} == {"Desktop", "Proposal Writer"}
    token_id = next(row["id"] for row in listed.json() if row["label"] == "Desktop")
    rotated = await client.post(
        f"/api/v1/ai/mcp/tokens/{token_id}/rotate", headers=client_admin_headers
    )
    assert rotated.status_code == 200, rotated.text
    assert rotated.headers["cache-control"] == "no-store"
    assert rotated.headers["pragma"] == "no-cache"
    assert rotated.json()["token"] != minted.json()["token"]
    assert rotated.json()["rotated_from_id"] == token_id

    revoked = await client.delete(
        f"/api/v1/ai/mcp/tokens/{rotated.json()['id']}", headers=client_admin_headers
    )
    assert revoked.status_code == 204

    registered = await client.post(
        "/api/v1/ai/mcp/servers",
        json={
            "name": "bridge-1",
            "transport": "http",
            "url": "http://127.0.0.1:9/mcp",
        },
        headers=client_admin_headers,
    )
    assert registered.status_code == 201, registered.text
    listing = await client.get("/api/v1/ai/mcp/servers", headers=client_admin_headers)
    names = [s["name"] for s in listing.json()]
    assert names == ["bridge-1"]
    assert listing.json()[0]["enabled"] is False
    assert "Deprecation" not in listing.headers


async def test_mcp_admin_surface_requires_an_admin(client):
    from tests.conftest import auth_kit, mint_session_headers

    member_headers = mint_session_headers(email="mcp-member@example.com")
    user = auth_kit().users.get_by_email("mcp-member@example.com")
    if user is not None and user.is_admin:
        auth_kit().users.set_admin(user.id, False)
    for prefix in ("/api/v1/ai/mcp", "/api/v1/admin/tools/connectors"):
        for path in ("status", "tokens", "tools", "audit"):
            response = await client.get(f"{prefix}/{path}", headers=member_headers)
            assert response.status_code == 403, (prefix, path, response.text)


async def test_connector_canonical_and_alias_are_identical(client, client_admin_headers):
    for path in ("status", "tokens", "tools", "audit"):
        canonical = await client.get(
            f"/api/v1/admin/tools/connectors/{path}", headers=client_admin_headers
        )
        alias = await client.get(f"/api/v1/ai/mcp/{path}", headers=client_admin_headers)
        assert canonical.status_code == alias.status_code == 200, (path, alias.text)
        assert canonical.json() == alias.json(), path
        assert "Deprecation" not in canonical.headers, path
        assert alias.headers["Deprecation"] == "@1797033600", path
        assert alias.headers["Sunset"] == "Wed, 30 Jun 2027 00:00:00 GMT", path
        assert "Link" in alias.headers, path
        assert "Link" not in canonical.headers, path
