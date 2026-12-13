"""Admin audit writers and audit read/export parity (plan 88b)."""

import pytest
from sqlalchemy import func, select

from app.models.ai_provider_model import AIProvider
from app.models.background_job_model import BackgroundJob
from app.models.identity_model import AuditEvent
from app.services.audit import admin as admin_audit
from tests.conftest import register_user, session_headers, user_id_from_headers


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


async def test_github_token_and_budget_mutations_write_admin_audit(client, db, auth_headers):
    token = await client.put(
        "/api/v1/ai/web",
        json={"github_token": "ghp_synthetic_token_value"},
        headers=auth_headers,
    )
    assert token.status_code == 200, token.text

    created = await client.post(
        "/api/v1/ai/budgets",
        json={"name": "audit-budget", "window": "day", "max_tokens": 1000},
        headers=auth_headers,
    )
    assert created.status_code == 201, created.text
    budget_id = created.json()["id"]
    deleted = await client.delete(f"/api/v1/ai/budgets/{budget_id}", headers=auth_headers)
    assert deleted.status_code == 204, deleted.text

    actions = (
        (
            await db.execute(
                select(AuditEvent.action).where(
                    AuditEvent.action.in_(
                        [
                            "admin.ai.web.update",
                            "admin.ai.budget.create",
                            "admin.ai.budget.delete",
                        ]
                    )
                )
            )
        )
        .scalars()
        .all()
    )
    assert {
        "admin.ai.web.update",
        "admin.ai.budget.create",
        "admin.ai.budget.delete",
    } <= set(actions)


async def test_bulk_requeue_writes_pre_write_and_success_audit(client, db, auth_headers):
    db.add(
        BackgroundJob(
            job_type="posting_extract",
            status="failed",
            attempts=2,
            max_attempts=2,
            error="boom",
            payload={"posting_id": "p-1"},
        )
    )
    await db.flush()

    response = await client.post(
        "/api/v1/admin/audit/jobs/requeue",
        json={"window": "24h", "job_type": "posting_extract", "confirm": True},
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["requeued"] == 1

    rows = (
        (
            await db.execute(
                select(AuditEvent.outcome)
                .where(AuditEvent.action == "admin.job.requeue")
                .order_by(AuditEvent.created_at)
            )
        )
        .scalars()
        .all()
    )
    assert list(rows) == ["pending", "ok"]


async def test_bulk_requeue_audit_failure_aborts_before_the_mutation(
    client, db, auth_headers, monkeypatch
):
    db.add(
        BackgroundJob(
            job_type="posting_extract",
            status="failed",
            attempts=2,
            max_attempts=2,
            error="boom",
            payload={"posting_id": "p-2"},
        )
    )
    await db.flush()
    before = (
        await db.execute(
            select(func.count(BackgroundJob.id)).where(BackgroundJob.job_type == "posting_extract")
        )
    ).scalar()

    real_emit = admin_audit.emit

    async def _boom(db, **kwargs):
        if kwargs.get("action") == "admin.job.requeue":
            raise RuntimeError("audit lane down")
        return await real_emit(db, **kwargs)

    monkeypatch.setattr(admin_audit, "emit", _boom)
    with pytest.raises(RuntimeError):
        await client.post(
            "/api/v1/admin/audit/jobs/requeue",
            json={"window": "24h", "job_type": "posting_extract", "confirm": True},
            headers=auth_headers,
        )

    after = (
        await db.execute(
            select(func.count(BackgroundJob.id)).where(BackgroundJob.job_type == "posting_extract")
        )
    ).scalar()
    assert after == before


async def test_provider_scope_is_closed(client, auth_headers):
    response = await client.post(
        "/api/v1/ai/providers",
        json={
            "name": "Bad Scope",
            "provider_type": "openai",
            "api_base": "https://api.example.com/v1",
            "scope": "tenant",
        },
        headers=auth_headers,
    )
    assert response.status_code == 422


async def test_user_admin_mutation_writes_audit_row(client, db):
    admin = await register_user(client, "audit-admin@example.com", "supersecret1")
    created = await client.post(
        "/api/v1/auth/register",
        json={"email": "audit-target@example.com", "password": "supersecret1"},
    )
    assert created.status_code == 201, created.text
    target_id = user_id_from_headers(session_headers(created))

    proof = await client.post(
        "/api/v1/auth/step-up",
        json={"action": "force_logout", "password": "supersecret1"},
        headers=admin,
    )
    assert proof.status_code == 200, proof.text
    updated = await client.patch(
        f"/api/v1/admin/users/{target_id}",
        json={"is_active": False},
        headers=admin,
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
