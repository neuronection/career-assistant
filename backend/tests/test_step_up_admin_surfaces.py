"""Step-up on career's configuration admin surfaces (plan 89).

Each resource proves the same four rules:

* a missing proof refuses with ``403 step_up_required`` for the resource's
  own action and leaves no state change;
* a valid proof for that action authorizes the mutation;
* a proof for a *different* action does not authorize it;
* a non-admin sees the ordinary refusal, never a step-up challenge;
* a user's own personal AI/persona configuration stays un-gated.

The fixture sessions are family-bound (``session_headers`` /
``register_user``) but are *not* pre-cleared here: these tests pass
``grant_config_proofs=False`` so the proof is always explicit.
"""

from __future__ import annotations

import uuid

from nx_auth.stepup import StepUpAction
from sqlalchemy import select

from app.models.ai_provider_model import AIProvider
from app.models.identity_model import AuditEvent as AuditEventRow
from app.models.mcp_binding_model import McpClientBinding
from app.models.persona_model import AIPersona
from tests.conftest import auth_kit, register_user

PASSWORD = "supersecret1"


def _detail(response):
    return response.json().get("detail")


def _assert_step_up(response, action: str) -> None:
    assert response.status_code == 403, response.text
    assert _detail(response) == {"code": "step_up_required", "action": action}


async def _family_admin(client, email: str = "stepup-admin@example.com") -> dict:
    """A family-bound admin whose session carries no configuration proof."""
    headers = await register_user(client, email, PASSWORD, grant_config_proofs=False)
    kit = auth_kit()
    user = kit.users.get_by_email(email)
    assert user is not None
    if not user.is_admin:
        kit.users.set_admin(user.id, True)
    return headers


async def _member(client, email: str = "stepup-member@example.com") -> dict:
    """A family-bound non-admin (the first registered user is auto-admin)."""
    headers = await register_user(client, email, PASSWORD, grant_config_proofs=False)
    kit = auth_kit()
    user = kit.users.get_by_email(email)
    assert user is not None
    if user.is_admin:
        kit.users.set_admin(user.id, False)
    return headers


async def _proof(client, headers: dict, action: str, password: str = PASSWORD):
    return await client.post(
        "/api/v1/auth/step-up",
        json={"action": action, "password": password},
        headers=headers,
    )


def _system_provider(name: str) -> dict:
    return {
        "name": name,
        "provider_type": "mock",
        "api_base": "https://mock.local/v1",
        "scope": "system",
    }


# --------------------------------------------------------------------- AI


async def test_ai_config_system_write_requires_proof_and_leaves_no_row(client, db):
    admin = await _family_admin(client)
    payload = _system_provider("shared-openai")

    denied = await client.post("/api/v1/ai/providers", json=payload, headers=admin)
    _assert_step_up(denied, StepUpAction.AI_CONFIG.value)
    row = (
        (await db.execute(select(AIProvider).where(AIProvider.name == "shared-openai")))
        .scalars()
        .first()
    )
    assert row is None

    # A proof for another action is not a wildcard.
    assert (await _proof(client, admin, StepUpAction.PERSONA_ADMIN.value)).status_code == 200
    still_denied = await client.post("/api/v1/ai/providers", json=payload, headers=admin)
    _assert_step_up(still_denied, StepUpAction.AI_CONFIG.value)

    assert (await _proof(client, admin, StepUpAction.AI_CONFIG.value)).status_code == 200
    created = await client.post("/api/v1/ai/providers", json=payload, headers=admin)
    assert created.status_code == 201, created.text
    assert created.json()["scope"] == "system"


async def test_ai_user_scope_write_is_not_gated(client):
    member = await _member(client)
    created = await client.post(
        "/api/v1/ai/providers",
        json={
            "name": "personal-key",
            "provider_type": "mock",
            "api_base": "https://mock.local/v1",
            "scope": "user",
        },
        headers=member,
    )
    assert created.status_code == 201, created.text

    assigned = await client.put(
        "/api/v1/ai/assignments/match_score",
        json={"scope": "user", "tier": "fast"},
        headers=member,
    )
    assert assigned.status_code == 200, assigned.text


async def test_ai_non_admin_system_write_is_refused_before_step_up(client):
    member = await _member(client, "ai-member@example.com")
    denied = await client.post(
        "/api/v1/ai/providers", json=_system_provider("not-yours"), headers=member
    )
    assert denied.status_code == 403, denied.text
    assert isinstance(_detail(denied), str)
    assert "step_up_required" not in denied.text


# --------------------------------------------------------------- personas


async def test_persona_admin_mutation_requires_its_own_proof(client, db):
    admin = await _family_admin(client, "persona-admin@example.com")
    payload = {"name": "Step-Up Persona"}

    denied = await client.post("/api/v1/admin/personas", json=payload, headers=admin)
    _assert_step_up(denied, StepUpAction.PERSONA_ADMIN.value)
    row = (
        (await db.execute(select(AIPersona).where(AIPersona.name == "Step-Up Persona")))
        .scalars()
        .first()
    )
    assert row is None

    assert (await _proof(client, admin, StepUpAction.AI_CONFIG.value)).status_code == 200
    still_denied = await client.post("/api/v1/admin/personas", json=payload, headers=admin)
    _assert_step_up(still_denied, StepUpAction.PERSONA_ADMIN.value)

    assert (await _proof(client, admin, StepUpAction.PERSONA_ADMIN.value)).status_code == 200
    created = await client.post("/api/v1/admin/personas", json=payload, headers=admin)
    assert created.status_code == 201, created.text
    persona_id = created.json()["id"]

    # A second admin, with no proof, cannot update the row either.
    other = await _family_admin(client, "persona-admin2@example.com")
    denied_update = await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={"name": "Renamed"},
        headers=other,
    )
    _assert_step_up(denied_update, StepUpAction.PERSONA_ADMIN.value)


async def test_persona_personal_routes_stay_ungated(client):
    member = await _member(client, "persona-member@example.com")
    created = await client.post("/api/v1/personas", json={"name": "My Own Persona"}, headers=member)
    assert created.status_code == 201, created.text
    persona_id = created.json()["id"]

    updated = await client.patch(
        f"/api/v1/personas/{persona_id}", json={"name": "My Renamed Persona"}, headers=member
    )
    assert updated.status_code == 200, updated.text


async def test_persona_admin_non_admin_refused_before_step_up(client):
    member = await _member(client, "persona-member2@example.com")
    denied = await client.post("/api/v1/admin/personas", json={"name": "Nope"}, headers=member)
    assert denied.status_code == 403, denied.text
    assert isinstance(_detail(denied), str)
    assert "step_up_required" not in denied.text


# ------------------------------------------------------------- connectors


async def test_tool_connector_settings_requires_its_own_proof(client):
    admin = await _family_admin(client, "connector-admin@example.com")

    denied = await client.put(
        "/api/v1/admin/tools/connectors/settings",
        json={"write_enabled": False},
        headers=admin,
    )
    _assert_step_up(denied, StepUpAction.TOOL_CONNECTOR.value)
    status = (await client.get("/api/v1/admin/tools/connectors/status", headers=admin)).json()
    assert status["write_enabled"] is True

    assert (await _proof(client, admin, StepUpAction.EXPORT.value)).status_code == 200
    still_denied = await client.put(
        "/api/v1/admin/tools/connectors/settings",
        json={"write_enabled": False},
        headers=admin,
    )
    _assert_step_up(still_denied, StepUpAction.TOOL_CONNECTOR.value)

    assert (await _proof(client, admin, StepUpAction.TOOL_CONNECTOR.value)).status_code == 200
    disabled = await client.put(
        "/api/v1/admin/tools/connectors/settings",
        json={"write_enabled": False},
        headers=admin,
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["write_enabled"] is False


async def test_tool_connector_token_lifecycle_requires_proof(client, db):
    admin = await _family_admin(client, "connector-admin2@example.com")
    missing = uuid.uuid4()

    for response in (
        await client.post("/api/v1/admin/tools/connectors/tokens", json={}, headers=admin),
        await client.post(f"/api/v1/admin/tools/connectors/tokens/{missing}/rotate", headers=admin),
        await client.delete(f"/api/v1/admin/tools/connectors/tokens/{missing}", headers=admin),
    ):
        _assert_step_up(response, StepUpAction.TOOL_CONNECTOR.value)
    assert (await db.execute(select(McpClientBinding))).scalars().all() == []

    assert (await _proof(client, admin, StepUpAction.TOOL_CONNECTOR.value)).status_code == 200
    minted = await client.post("/api/v1/admin/tools/connectors/tokens", json={}, headers=admin)
    assert minted.status_code == 201, minted.text
    token_id = minted.json()["id"]

    rotated = await client.post(
        f"/api/v1/admin/tools/connectors/tokens/{token_id}/rotate", headers=admin
    )
    assert rotated.status_code == 200, rotated.text

    revoked = await client.delete(
        f"/api/v1/admin/tools/connectors/tokens/{token_id}", headers=admin
    )
    assert revoked.status_code == 204, revoked.text


async def test_tool_connector_non_admin_refused_before_step_up(client):
    member = await _member(client, "connector-member@example.com")
    denied = await client.put(
        "/api/v1/admin/tools/connectors/settings",
        json={"write_enabled": True},
        headers=member,
    )
    assert denied.status_code == 403, denied.text
    assert isinstance(_detail(denied), str)
    assert "step_up_required" not in denied.text


# ------------------------------------------------------------------ audit


async def test_audit_export_requires_its_own_proof(client, db):
    admin = await _family_admin(client, "audit-admin@example.com")
    export_url = "/api/v1/admin/audit/export?stream=ai"

    denied = await client.get(export_url, headers=admin)
    _assert_step_up(denied, StepUpAction.EXPORT.value)
    export_rows = (
        await db.execute(select(AuditEventRow.id).where(AuditEventRow.action == "audit.export"))
    ).all()
    assert export_rows == []

    assert (await _proof(client, admin, StepUpAction.AI_CONFIG.value)).status_code == 200
    still_denied = await client.get(export_url, headers=admin)
    _assert_step_up(still_denied, StepUpAction.EXPORT.value)

    assert (await _proof(client, admin, StepUpAction.EXPORT.value)).status_code == 200
    exported = await client.get(export_url, headers=admin)
    assert exported.status_code == 200, exported.text
    assert exported.headers["content-type"].startswith("text/csv")


async def test_audit_export_non_admin_refused_before_step_up(client):
    member = await _member(client, "audit-member@example.com")
    denied = await client.get("/api/v1/admin/audit/export?stream=ai", headers=member)
    assert denied.status_code == 403, denied.text
    assert isinstance(_detail(denied), str)
    assert "step_up_required" not in denied.text
