"""Admin audit writers and audit read/export parity (plan 88b)."""

import pytest
from sqlalchemy import select

from app.models.ai_provider_model import AIProvider
from app.models.identity_model import AuditEvent
from app.services.audit import admin as admin_audit
from tests.conftest import session_headers, user_id_from_headers


async def _audit_actions(db) -> list[tuple[str, str]]:
    rows = (
        await db.execute(
            select(AuditEvent.action, AuditEvent.resource).where(
                AuditEvent.action.like("admin.ai.%")
            )
        )
    ).all()
    return [(action, resource) for action, resource in rows]


async def test_ai_provider_model_task_mutations_write_admin_audit(client, db, auth_headers):
    created = await client.post(
        "/api/v1/ai/providers",
        json={
            "name": "Audit Co",
            "provider_type": "openai",
            "api_base": "https://api.example.com/v1",
            "api_key": "sk-super-secret-key",
            "scope": "system",
        },
        headers=auth_headers,
    )
    assert created.status_code == 201, created.text
    provider_id = created.json()["id"]

    model = await client.post(
        f"/api/v1/ai/providers/{provider_id}/models",
        json={"name": "audit-model", "model_name": "audit-model-name"},
        headers=auth_headers,
    )
    assert model.status_code == 201, model.text
    model_id = model.json()["id"]

    assignment = await client.put(
        "/api/v1/ai/assignments/match_score",
        json={"scope": "system", "model_id": model_id},
        headers=auth_headers,
    )
    assert assignment.status_code == 200, assignment.text

    default = await client.put(
        f"/api/v1/ai/providers/{provider_id}/set-default",
        json={"model_name": "audit-model-name", "task": "match_score", "scope": "system"},
        headers=auth_headers,
    )
    assert default.status_code == 200, default.text

    updated_provider = await client.put(
        f"/api/v1/ai/providers/{provider_id}",
        json={"name": "Audit Co Renamed"},
        headers=auth_headers,
    )
    assert updated_provider.status_code == 200, updated_provider.text

    updated_model = await client.put(
        f"/api/v1/ai/models/{model_id}",
        json={"name": "audit-model-renamed"},
        headers=auth_headers,
    )
    assert updated_model.status_code == 200, updated_model.text

    deleted_model = await client.delete(f"/api/v1/ai/models/{model_id}", headers=auth_headers)
    assert deleted_model.status_code == 204
    deleted_provider = await client.delete(
        f"/api/v1/ai/providers/{provider_id}", headers=auth_headers
    )
    assert deleted_provider.status_code == 204

    rows = await _audit_actions(db)
    actions = {action for action, _ in rows}
    assert {
        "admin.ai.provider.create",
        "admin.ai.provider.update",
        "admin.ai.provider.delete",
        "admin.ai.model.create",
        "admin.ai.model.update",
        "admin.ai.model.delete",
        "admin.ai.task.update",
        "admin.ai.default.set",
    } <= actions
    assert all("sk-super-secret-key" not in resource for _, resource in rows)


async def test_tool_grant_and_revoke_write_admin_audit(client, db, auth_headers):
    granted = await client.put("/api/v1/ai/tools/my_notifications/grant", headers=auth_headers)
    assert granted.status_code == 200, granted.text
    revoked = await client.delete("/api/v1/ai/tools/my_notifications/grant", headers=auth_headers)
    assert revoked.status_code == 200, revoked.text

    actions = (
        (await db.execute(select(AuditEvent.action).where(AuditEvent.action.like("admin.tool.%"))))
        .scalars()
        .all()
    )
    assert "admin.tool.grant" in actions
    assert "admin.tool.revoke" in actions


async def test_injected_audit_failure_rolls_back_provider(client, db, auth_headers, monkeypatch):
    async def _boom(*args, **kwargs):
        raise RuntimeError("audit lane down")

    monkeypatch.setattr(admin_audit, "emit", _boom)

    with pytest.raises(RuntimeError):
        await client.post(
            "/api/v1/ai/providers",
            json={
                "name": "Rollback Co",
                "provider_type": "openai",
                "api_base": "https://api.example.com/v1",
                "api_key": "sk-rollback",
                "scope": "system",
            },
            headers=auth_headers,
        )

    rows = (
        (await db.execute(select(AIProvider).where(AIProvider.name == "Rollback Co")))
        .scalars()
        .all()
    )
    assert rows == []
    audit_rows = (
        (
            await db.execute(
                select(AuditEvent).where(AuditEvent.action == "admin.ai.provider.create")
            )
        )
        .scalars()
        .all()
    )
    assert audit_rows == []


async def test_tools_page_mutations_write_admin_audit(client, db, auth_headers):
    switch = await client.put(
        "/api/v1/ai/mcp/settings", json={"write_enabled": True}, headers=auth_headers
    )
    assert switch.status_code == 200, switch.text

    minted = await client.post(
        "/api/v1/ai/mcp/tokens",
        json={"label": "audit", "scopes": ["read"]},
        headers=auth_headers,
    )
    assert minted.status_code == 201, minted.text
    token_id = minted.json()["id"]

    rotated = await client.post(f"/api/v1/ai/mcp/tokens/{token_id}/rotate", headers=auth_headers)
    assert rotated.status_code == 200, rotated.text
    successor_id = rotated.json()["id"]

    revoked = await client.delete(f"/api/v1/ai/mcp/tokens/{successor_id}", headers=auth_headers)
    assert revoked.status_code == 204, revoked.text

    first = await client.post(
        "/api/v1/ai/web/search-providers",
        json={
            "name": "Local SearXNG",
            "type": "searxng",
            "base_url": "http://localhost:8080",
        },
        headers=auth_headers,
    )
    assert first.status_code == 201, first.text
    first_id = first.json()["id"]
    second = await client.post(
        "/api/v1/ai/web/search-providers",
        json={
            "name": "Second SearXNG",
            "type": "searxng",
            "base_url": "http://localhost:8081",
        },
        headers=auth_headers,
    )
    assert second.status_code == 201, second.text
    second_id = second.json()["id"]

    updated = await client.put(
        f"/api/v1/ai/web/search-providers/{first_id}",
        json={
            "name": "Local SearXNG Renamed",
            "type": "searxng",
            "base_url": "http://localhost:8080",
        },
        headers=auth_headers,
    )
    assert updated.status_code == 200, updated.text

    moved = await client.post(
        f"/api/v1/ai/web/search-providers/{first_id}/move",
        json={"direction": "down"},
        headers=auth_headers,
    )
    assert moved.status_code == 200, moved.text

    deleted = await client.delete(
        f"/api/v1/ai/web/search-providers/{second_id}", headers=auth_headers
    )
    assert deleted.status_code == 204, deleted.text

    actions = (
        (
            await db.execute(
                select(AuditEvent.action).where(
                    AuditEvent.action.in_(
                        [
                            "admin.mcp.write_switch",
                            "admin.mcp.token.mint",
                            "admin.mcp.token.rotate",
                            "admin.mcp.token.revoke",
                            "admin.ai.search_provider.create",
                            "admin.ai.search_provider.update",
                            "admin.ai.search_provider.delete",
                            "admin.ai.search_provider.move",
                        ]
                    )
                )
            )
        )
        .scalars()
        .all()
    )
    assert {
        "admin.mcp.write_switch",
        "admin.mcp.token.mint",
        "admin.mcp.token.rotate",
        "admin.mcp.token.revoke",
        "admin.ai.search_provider.create",
        "admin.ai.search_provider.update",
        "admin.ai.search_provider.delete",
        "admin.ai.search_provider.move",
    } <= set(actions)


async def test_user_admin_mutation_writes_audit_row(client, db, auth_headers):
    created = await client.post(
        "/api/v1/auth/register",
        json={"email": "audit-target@example.com", "password": "supersecret1"},
    )
    assert created.status_code == 201, created.text
    target_id = user_id_from_headers(session_headers(created))

    updated = await client.patch(
        f"/api/v1/admin/users/{target_id}",
        json={"is_active": False},
        headers=auth_headers,
    )
    assert updated.status_code == 200, updated.text

    rows = (
        (
            await db.execute(
                select(AuditEvent).where(
                    AuditEvent.action == "admin.user_update",
                    AuditEvent.resource == target_id,
                )
            )
        )
        .scalars()
        .all()
    )
    assert rows
