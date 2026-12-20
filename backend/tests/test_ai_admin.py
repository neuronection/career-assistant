import json

import pytest
from nx_auth.passwords import hash_password

from app.ai.decide.types import DecisionTransport
from app.ai.providers.resolution import resolve_task_model
from app.ai.providers.service import AIProviderService
from app.core.encryption import (
    decrypt_secret,
    encrypt_secret,
    is_encrypted,
    mask_secret,
)
from app.models.ai_provider_model import AIModel, AIProvider, AITaskAssignment
from app.models.enums import AITaskType
from app.models.user_model import User
from tests.conftest import session_headers


async def _mk_user(db, email: str, is_admin: bool = False) -> User:
    user = User(email=email, password_hash=hash_password("password123"), is_admin=is_admin)
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def _mk_provider_with_model(
    db,
    user: User,
    scope: str,
    model_name: str,
    provider_type: str = "mock",
    api_base: str = "https://api.example.com/v1",
) -> tuple[AIProvider, AIModel]:
    provider = AIProvider(
        name=f"prov-{model_name}",
        scope=scope,
        user_id=user.id if scope == "user" else None,
        provider_type=provider_type,
        api_base=api_base,
        api_key_encrypted=encrypt_secret("sk-secret-123"),
    )
    db.add(provider)
    await db.flush()
    model = AIModel(provider_id=provider.id, name=model_name, model_name=model_name)
    db.add(model)
    await db.flush()
    db.add(
        AITaskAssignment(
            task_type="match_score",
            scope=scope,
            user_id=user.id if scope == "user" else None,
            provider_id=provider.id,
            model_id=model.id,
        )
    )
    await db.commit()
    return provider, model


async def test_encryption_round_trip():
    encrypted = encrypt_secret("sk-live-abc")
    assert is_encrypted(encrypted)
    assert "sk-live-abc" not in encrypted
    assert decrypt_secret(encrypted) == "sk-live-abc"
    assert decrypt_secret("legacy-plaintext") == "legacy-plaintext"
    assert mask_secret(encrypted) == "***"
    assert decrypt_secret(None) is None


async def test_first_registered_user_becomes_admin(client, db):
    first = await client.post(
        "/api/v1/auth/register",
        json={"email": "first@example.com", "password": "password123"},
    )
    assert first.status_code == 201
    await client.post(
        "/api/v1/auth/register",
        json={"email": "second@example.com", "password": "password123"},
    )
    from sqlalchemy import select

    from app.models.user_model import User

    rows = (await db.execute(select(User).order_by(User.created_at))).scalars().all()
    by_email = {u.email: u.is_admin for u in rows}
    assert by_email["first@example.com"] is True
    assert by_email["second@example.com"] is False


async def test_provider_crud_and_key_masking(client, auth_headers):
    created = await client.post(
        "/api/v1/ai/providers",
        json={
            "name": "My OpenRouter",
            "provider_type": "openai_compatible",
            "api_base": "https://openrouter.ai/api/v1",
            "api_key": "sk-or-123",
            "scope": "user",
        },
        headers=auth_headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["api_key"] == "***"
    assert "sk-or-123" not in created.text

    listed = (await client.get("/api/v1/ai/providers", headers=auth_headers)).json()
    assert any(p["name"] == "My OpenRouter" for p in listed)

    updated = await client.put(
        f"/api/v1/ai/providers/{body['id']}",
        json={"api_key": "***", "name": "Renamed"},
        headers=auth_headers,
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Renamed"
    assert updated.json()["api_key"] == "***"


async def test_personal_provider_is_private(client, auth_headers):
    await client.post(
        "/api/v1/ai/providers",
        json={
            "name": "Private",
            "provider_type": "openai",
            "api_key": "sk-1",
            "scope": "user",
        },
        headers=auth_headers,
    )
    other = await client.post(
        "/api/v1/auth/register",
        json={"email": "snoop@example.com", "password": "password123"},
    )
    other_headers = session_headers(other)
    listed = (await client.get("/api/v1/ai/providers", headers=other_headers)).json()
    assert not any(p["name"] == "Private" for p in listed)


async def test_system_provider_requires_admin(client):
    admin = await client.post(
        "/api/v1/auth/register",
        json={"email": "first@example.com", "password": "password123"},
    )
    admin_headers = session_headers(admin)
    member = await client.post(
        "/api/v1/auth/register",
        json={"email": "member@example.com", "password": "password123"},
    )
    member_headers = session_headers(member)
    forbidden = await client.post(
        "/api/v1/ai/providers",
        json={"name": "Global", "provider_type": "openai", "scope": "system"},
        headers=member_headers,
    )
    assert forbidden.status_code == 403
    allowed = await client.post(
        "/api/v1/ai/providers",
        json={"name": "Global", "provider_type": "openai", "scope": "system"},
        headers=admin_headers,
    )
    assert allowed.status_code == 201


async def test_admin_manages_system_provider(client, auth_headers):
    me = await client.get("/api/v1/auth/me", headers=auth_headers)
    assert me.json()["is_admin"] is True

    created = await client.post(
        "/api/v1/ai/providers",
        json={
            "name": "Org OpenAI",
            "provider_type": "openai",
            "api_base": "https://api.openai.com/v1",
            "api_key": "sk-org",
            "scope": "system",
        },
        headers=auth_headers,
    )
    assert created.status_code == 201
    provider_id = created.json()["id"]
    model = await client.post(
        f"/api/v1/ai/providers/{provider_id}/models",
        json={"name": "GPT-4o mini", "model_name": "gpt-4o-mini"},
        headers=auth_headers,
    )
    assert model.status_code == 201
    model_id = model.json()["id"]

    assignment = await client.put(
        "/api/v1/ai/assignments/match_score",
        json={"scope": "system", "model_id": model_id},
        headers=auth_headers,
    )
    assert assignment.status_code == 200, assignment.text

    summary = (await client.get("/api/v1/ai/config/summary", headers=auth_headers)).json()
    match_task = next(t for t in summary["tasks"] if t["task_type"] == "match_score")
    assert match_task["model_name"] == "gpt-4o-mini"
    assert match_task["source"] == "system:match_score"
    assert summary["can_manage_global"] is True


async def test_user_assignment_overrides_system(db, client, auth_headers, seeded_catalog):
    admin_headers = auth_headers
    created = await client.post(
        "/api/v1/ai/providers",
        json={"name": "Org", "provider_type": "mock", "scope": "system"},
        headers=admin_headers,
    )
    model = await client.post(
        f"/api/v1/ai/providers/{created.json()['id']}/models",
        json={"name": "org-model", "model_name": "org-large"},
        headers=admin_headers,
    )
    await client.put(
        "/api/v1/ai/assignments/match_score",
        json={"scope": "system", "model_id": model.json()["id"]},
        headers=admin_headers,
    )

    user = await _mk_user(db, "member@example.com", is_admin=False)
    personal_provider = AIProvider(
        name="personal",
        scope="user",
        user_id=user.id,
        provider_type="mock",
        api_base="https://x/v1",
    )
    db.add(personal_provider)
    await db.flush()
    personal_model = AIModel(
        provider_id=personal_provider.id, name="mine", model_name="my-small-model"
    )
    db.add(personal_model)
    await db.flush()
    db.add(
        AITaskAssignment(
            task_type="match_score",
            scope="user",
            user_id=user.id,
            provider_id=personal_provider.id,
            model_id=personal_model.id,
        )
    )
    await db.commit()

    resolved = await resolve_task_model(db, "match_score", user.id)
    assert resolved.model_name == "my-small-model"
    assert resolved.source == "user:match_score"

    other_user = await _mk_user(db, "member2@example.com", is_admin=False)
    resolved_other = await resolve_task_model(db, "match_score", other_user.id)
    assert resolved_other.model_name == "org-large"
    assert resolved_other.source == "system:match_score"


async def test_capability_slot_default_fallback(db, client, auth_headers):
    """Plan 100: the text capability slot is the global fallback — tasks
    without their own binding inherit it (the `default` pseudo-task is
    gone)."""
    created = await client.post(
        "/api/v1/ai/providers",
        json={"name": "Fallback", "provider_type": "mock", "scope": "system"},
        headers=auth_headers,
    )
    model = await client.post(
        f"/api/v1/ai/providers/{created.json()['id']}/models",
        json={"name": "fallback", "model_name": "fallback-model"},
        headers=auth_headers,
    )
    await client.put(
        "/api/v1/ai/assignments/text",
        json={"scope": "system", "model_id": model.json()["id"]},
        headers=auth_headers,
    )
    me = (await client.get("/api/v1/auth/me", headers=auth_headers)).json()
    from sqlalchemy import select

    from app.models.user_model import User

    user = (await db.execute(select(User).where(User.email == me["email"]))).scalars().first()
    resolved = await resolve_task_model(db, "chat", user.id)
    assert resolved.model_name == "fallback-model"
    assert resolved.source == "system:text"


async def test_invoke_uses_resolved_model(db, client, auth_headers, seeded_catalog):
    job = (await client.get("/api/v1/jobs/nurse", headers=auth_headers)).json()
    scored = await client.post(
        "/api/v1/match/score", json={"job_id": job["id"]}, headers=auth_headers
    )
    assert scored.status_code == 200

    from sqlalchemy import select

    from app.models.ai_model import AIGeneration

    rows = (
        (
            await db.execute(
                select(AIGeneration)
                .where(AIGeneration.task_type == AITaskType.MATCH_SCORE.value)
                .order_by(AIGeneration.created_at.desc())
                .limit(1)
            )
        )
        .scalars()
        .all()
    )
    assert rows
    assert rows[0].provider == "mock"


async def test_model_update_and_reasoning_effort(db, client, auth_headers):
    """Models are editable (PUT) and carry reasoning_effort end-to-end:
    API → DB → resolution → the ResolvedModel the factory consumes."""
    created = await client.post(
        "/api/v1/ai/providers",
        json={"name": "Reasoning Co", "provider_type": "mock", "scope": "system"},
        headers=auth_headers,
    )
    provider_id = created.json()["id"]
    model = await client.post(
        f"/api/v1/ai/providers/{provider_id}/models",
        json={
            "name": "o3",
            "model_name": "o3-mini",
            "reasoning_effort": "high",
            "temperature": 0.2,
            "max_tokens": 1024,
        },
        headers=auth_headers,
    )
    assert model.status_code == 201, model.text
    body = model.json()
    assert body["reasoning_effort"] == "high"
    model_id = body["id"]

    updated = await client.put(
        f"/api/v1/ai/models/{model_id}",
        json={
            "name": "o3 (reasoning)",
            "reasoning_effort": "medium",
            "temperature": None,
            "max_tokens": 2048,
        },
        headers=auth_headers,
    )
    assert updated.status_code == 200, updated.text
    payload = updated.json()
    assert payload["name"] == "o3 (reasoning)"
    assert payload["reasoning_effort"] == "medium"
    assert payload["temperature"] is None
    assert payload["max_tokens"] == 2048

    cleared = await client.put(
        f"/api/v1/ai/models/{model_id}",
        json={"reasoning_effort": ""},
        headers=auth_headers,
    )
    assert cleared.status_code == 200
    assert cleared.json()["reasoning_effort"] is None
    assert cleared.json()["temperature"] is None
    assert cleared.json()["max_tokens"] == 2048

    restored = await client.put(
        f"/api/v1/ai/models/{model_id}",
        json={"reasoning_effort": "medium"},
        headers=auth_headers,
    )
    assert restored.json()["reasoning_effort"] == "medium"

    await client.put(
        "/api/v1/ai/assignments/match_score",
        json={"scope": "system", "model_id": model_id},
        headers=auth_headers,
    )
    me = (await client.get("/api/v1/auth/me", headers=auth_headers)).json()
    from sqlalchemy import select

    from app.models.user_model import User

    user = (await db.execute(select(User).where(User.email == me["email"]))).scalars().first()
    resolved = await resolve_task_model(db, "match_score", user.id)
    assert resolved.model_name == "o3-mini"
    assert resolved.reasoning_effort == "medium"


async def test_model_caps_persist(db, client, auth_headers):
    """Capability toggles persist end-to-end: create → update → clear,
    with unknown capability keys rejected (matches the UI's toggles)."""
    created = await client.post(
        "/api/v1/ai/providers",
        json={"name": "Caps Co", "provider_type": "mock", "scope": "system"},
        headers=auth_headers,
    )
    provider_id = created.json()["id"]
    model = await client.post(
        f"/api/v1/ai/providers/{provider_id}/models",
        json={"name": "m", "model_name": "gpt-test", "caps": ["text", "vision"]},
        headers=auth_headers,
    )
    assert model.status_code == 201, model.text
    body = model.json()
    assert body["caps"] == ["text", "vision"]
    model_id = body["id"]

    updated = await client.put(
        f"/api/v1/ai/models/{model_id}",
        json={"caps": ["text", "tools", "stt"]},
        headers=auth_headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["caps"] == ["text", "tools", "stt"]

    # Sparse update: omitted caps stay unchanged.
    untouched = await client.put(
        f"/api/v1/ai/models/{model_id}",
        json={"name": "renamed"},
        headers=auth_headers,
    )
    assert untouched.json()["caps"] == ["text", "tools", "stt"]

    # Explicit null clears back to "not declared".
    cleared = await client.put(
        f"/api/v1/ai/models/{model_id}",
        json={"caps": None},
        headers=auth_headers,
    )
    assert cleared.status_code == 200
    assert cleared.json()["caps"] is None

    rejected = await client.post(
        f"/api/v1/ai/providers/{provider_id}/models",
        json={"name": "m", "model_name": "gpt-test", "caps": ["telepathy"]},
        headers=auth_headers,
    )
    assert rejected.status_code == 422
    assert "telepathy" in str(rejected.json()["detail"])


async def test_decision_transport_stamp_and_clear(db, client, auth_headers):
    """The decision transport seam stamps and clears with the capability:
    creating a decision-capable model stamps the shipping transport (the
    payload value or the default), unknown transports are rejected at the
    schema boundary, edits unrelated to the transport re-stamp the default,
    moving caps away from decision clears it, and restoring the capability
    stamps it again."""
    created = await client.post(
        "/api/v1/ai/providers",
        json={"name": "Transport Co", "provider_type": "mock", "scope": "system"},
        headers=auth_headers,
    )
    provider_id = created.json()["id"]
    model = await client.post(
        f"/api/v1/ai/providers/{provider_id}/models",
        json={"name": "decider", "model_name": "dec-1", "caps": ["decision"]},
        headers=auth_headers,
    )
    assert model.status_code == 201, model.text
    body = model.json()
    assert body["decision_transport"] == DecisionTransport.SYSTEMONE.value
    model_id = body["id"]

    rejected = await client.post(
        f"/api/v1/ai/providers/{provider_id}/models",
        json={
            "name": "bogus",
            "model_name": "dec-2",
            "caps": ["decision"],
            "decision_transport": "pigeon-post",
        },
        headers=auth_headers,
    )
    assert rejected.status_code == 422
    assert "pigeon-post" in str(rejected.json()["detail"])

    renamed = await client.put(
        f"/api/v1/ai/models/{model_id}",
        json={"name": "decider (renamed)"},
        headers=auth_headers,
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["decision_transport"] == DecisionTransport.SYSTEMONE.value

    demoted = await client.put(
        f"/api/v1/ai/models/{model_id}",
        json={"caps": ["text"]},
        headers=auth_headers,
    )
    assert demoted.status_code == 200, demoted.text
    assert demoted.json()["caps"] == ["text"]
    assert demoted.json()["decision_transport"] is None

    restored = await client.put(
        f"/api/v1/ai/models/{model_id}",
        json={"caps": ["decision"]},
        headers=auth_headers,
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["decision_transport"] == DecisionTransport.SYSTEMONE.value

    explicit = await client.post(
        f"/api/v1/ai/providers/{provider_id}/models",
        json={
            "name": "decider II",
            "model_name": "dec-3",
            "caps": ["decision"],
            "decision_transport": DecisionTransport.SYSTEMONE.value,
        },
        headers=auth_headers,
    )
    assert explicit.status_code == 201, explicit.text
    assert explicit.json()["decision_transport"] == DecisionTransport.SYSTEMONE.value


async def test_decision_provider_type_stamps_transport_without_caps(db, client, auth_headers):
    """A decision-typed provider implies the capability: a model registered
    without declared caps still stamps the transport, and the stamp survives
    an edit that leaves caps undeclared."""
    created = await client.post(
        "/api/v1/ai/providers",
        json={"name": "Decision Native", "provider_type": "decision", "scope": "system"},
        headers=auth_headers,
    )
    provider_id = created.json()["id"]
    model = await client.post(
        f"/api/v1/ai/providers/{provider_id}/models",
        json={"name": "native", "model_name": "jev-latest"},
        headers=auth_headers,
    )
    assert model.status_code == 201, model.text
    body = model.json()
    assert body["caps"] is None
    assert body["decision_transport"] == DecisionTransport.SYSTEMONE.value
    model_id = body["id"]

    renamed = await client.put(
        f"/api/v1/ai/models/{model_id}",
        json={"name": "native (renamed)"},
        headers=auth_headers,
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["decision_transport"] == DecisionTransport.SYSTEMONE.value


async def test_all_models_listing_ships_the_declared_caps(client, auth_headers):
    """The task-assignment pickers filter their dropdown on the DECLARED
    capabilities — the /models listing must carry caps, or a saved
    vision model never matches a 'vision"-required task and the picker
    always degrades to filename guesses."""
    created = await client.post(
        "/api/v1/ai/providers",
        json={"name": "Listing Co", "provider_type": "mock", "scope": "system"},
        headers=auth_headers,
    )
    provider_id = created.json()["id"]
    model = await client.post(
        f"/api/v1/ai/providers/{provider_id}/models",
        json={
            "name": "Vision",
            "model_name": "some-vl-model",
            "caps": ["text", "vision"],
        },
        headers=auth_headers,
    )
    assert model.status_code == 201, model.text
    listing = await client.get("/api/v1/ai/models", headers=auth_headers)
    row = next(m for m in listing.json() if m["id"] == model.json()["id"])
    assert row["caps"] == ["text", "vision"]
    assert row["provider_scope"] == "system"


async def test_member_cannot_edit_system_model(client, auth_headers):
    created = await client.post(
        "/api/v1/ai/providers",
        json={"name": "Locked", "provider_type": "mock", "scope": "system"},
        headers=auth_headers,
    )
    model = await client.post(
        f"/api/v1/ai/providers/{created.json()['id']}/models",
        json={"name": "m", "model_name": "m-1"},
        headers=auth_headers,
    )
    member = await client.post(
        "/api/v1/auth/register",
        json={"email": "editor@example.com", "password": "password123"},
    )
    member_headers = session_headers(member)
    forbidden = await client.put(
        f"/api/v1/ai/models/{model.json()['id']}",
        json={"name": "hijacked"},
        headers=member_headers,
    )
    assert forbidden.status_code == 400
    assert forbidden.json()["detail"] == "Only admins can edit global models"


async def test_test_connection_endpoint(client, auth_headers):
    created = await client.post(
        "/api/v1/ai/providers",
        json={"name": "Mock", "provider_type": "mock", "scope": "user"},
        headers=auth_headers,
    )
    model = await client.post(
        f"/api/v1/ai/providers/{created.json()['id']}/models",
        json={"name": "m", "model_name": "mock-1"},
        headers=auth_headers,
    )
    result = await client.post(
        f"/api/v1/ai/test?provider_id={created.json()['id']}&model_id={model.json()['id']}",
        headers=auth_headers,
    )
    assert result.status_code == 200
    assert result.json()["ok"] is True


@pytest.mark.parametrize(
    (
        "provider_type",
        "api_base",
        "expected_param",
    ),
    [
        # Endpoint decides (ADR-0038): a declared `openai` type with a
        # non-OpenAI base URL rides the compatible wire; only an empty
        # base URL counts as OpenAI's default endpoint.
        ("openai", "https://api.example.com/v1", "max_tokens"),
        ("openai_compatible", "https://api.example.com/v1", "max_tokens"),
        ("openai_compatible", "https://api.openai.com/v1", "max_completion_tokens"),
    ],
)
async def test_run_test_sends_cap_param_per_provider_type(
    db, provider_type, api_base, expected_param
):
    """Modern OpenAI models reject `max_tokens`; compatible endpoints don't
    know `max_completion_tokens` — the test ping adapts per provider type,
    and an api.openai.com base URL wins over the declared type."""

    import httpx

    user = await _mk_user(db, f"testconn-{provider_type}@example.com")
    provider, model = await _mk_provider_with_model(
        db, user, "user", "gpt-test", provider_type=provider_type, api_base=api_base
    )
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})

    result = await AIProviderService(db).run_test(
        user,
        provider_id=provider.id,
        model_id=model.id,
        transport=httpx.MockTransport(handler),
    )
    assert result["ok"] is True
    assert expected_param in captured
    unexpected = (
        "max_tokens" if expected_param == "max_completion_tokens" else "max_completion_tokens"
    )
    assert unexpected not in captured
    # Unset temperature is omitted — reasoning models reject non-default values.
    assert "temperature" not in captured


async def test_run_test_reports_http_error(db):
    import httpx

    user = await _mk_user(db, "testconn-error@example.com")
    provider, model = await _mk_provider_with_model(
        db, user, "user", "gpt-test", provider_type="openai_compatible"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "bad key"}})

    result = await AIProviderService(db).run_test(
        user,
        provider_id=provider.id,
        model_id=model.id,
        transport=httpx.MockTransport(handler),
    )
    assert result["ok"] is False
    assert "Error code: 401" in result["error"]
    assert "bad key" in result["error"]


async def test_run_test_classifies_failures_for_typed_ui_copy(db):
    """Plan 118.3: the connection test carries the §15 code beside the text."""
    import httpx

    user = await _mk_user(db, "testconn-classify@example.com")
    provider, model = await _mk_provider_with_model(
        db, user, "user", "gpt-test", provider_type="openai_compatible"
    )

    def unauthorized(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "bad key"}})

    result = await AIProviderService(db).run_test(
        user,
        provider_id=provider.id,
        model_id=model.id,
        transport=httpx.MockTransport(unauthorized),
    )
    assert result["ok"] is False
    assert result["code"] == "invalid_key"
    assert "Error code: 401" in result["error"]

    def throttled(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": {"message": "slow down"}})

    result = await AIProviderService(db).run_test(
        user,
        provider_id=provider.id,
        model_id=model.id,
        transport=httpx.MockTransport(throttled),
    )
    assert result["code"] == "new_user_quota"


async def test_run_test_success_has_no_error_code(db):
    import httpx

    user = await _mk_user(db, "testconn-ok@example.com")
    provider, model = await _mk_provider_with_model(
        db, user, "user", "gpt-test", provider_type="openai_compatible"
    )

    def ok(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})

    result = await AIProviderService(db).run_test(
        user,
        provider_id=provider.id,
        model_id=model.id,
        transport=httpx.MockTransport(ok),
    )
    assert result["ok"] is True
    assert result.get("code") is None


async def test_run_test_writes_the_ai_audit_row_both_ways(db):
    """The connection ping spends tokens like any other LLM call — the
    ok and the failing probe each land one ``ai_generations`` row
    (task_type ``connection_test``), so the audit tab shows every spend."""
    import httpx
    from sqlalchemy import select

    from app.models.ai_model import AIGeneration

    user = await _mk_user(db, "testconn-audit@example.com")
    provider, model = await _mk_provider_with_model(
        db, user, "user", "gpt-test", provider_type="openai_compatible"
    )

    def ok(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})

    await AIProviderService(db).run_test(
        user,
        provider_id=provider.id,
        model_id=model.id,
        transport=httpx.MockTransport(ok),
    )

    def unauthorized(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "bad key"}})

    await AIProviderService(db).run_test(
        user,
        provider_id=provider.id,
        model_id=model.id,
        transport=httpx.MockTransport(unauthorized),
    )

    rows = (
        (
            await db.execute(
                select(AIGeneration)
                .where(AIGeneration.task_type == "connection_test")
                .order_by(AIGeneration.created_at)
            )
        )
        .scalars()
        .all()
    )
    assert [row.status for row in rows] == ["ok", "error"]
    assert rows[0].user_id == user.id
    assert rows[0].provider == "openai_compatible"
    assert rows[0].model == "gpt-test"
    assert rows[0].output == {"reply": "OK"}
    assert rows[0].latency_ms is not None
    assert "bad key" in rows[1].error
    assert rows[1].output is None


async def test_run_test_routes_decision_models_to_the_decision_probe(db, monkeypatch):
    """A decision-capable model on a MIXED provider (openai_compatible,
    e.g. OpenRouter) must never hit chat/completions — the vendor 400s
    ('is a decisions model…'). The probe validates the decision transport
    instead, honoring the model's base_url_override."""
    import httpx

    from app.ai.decide.systemone.probe import DecisionProbeResult

    user = await _mk_user(db, "testconn-decision@example.com")
    provider, model = await _mk_provider_with_model(
        db,
        user,
        "user",
        "typesafe/jev-1.13",
        provider_type="openai_compatible",
        api_base="https://openrouter.ai/api/v1",
    )
    model.decision_transport = "systemone"
    model.caps = ["decision"]
    await db.commit()

    probed: dict = {}

    async def fake_probe(probe_input):
        probed["model_name"] = probe_input.model.model_name
        return DecisionProbeResult(ok=True, latency_ms=3, resolved_model="typesafe/jev-1.13")

    monkeypatch.setattr("app.ai.decide.systemone.probe.probe_decision_provider", fake_probe)

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("chat/completions must not be called for a decision model")

    result = await AIProviderService(db).run_test(
        user,
        provider_id=provider.id,
        model_id=model.id,
        transport=httpx.MockTransport(handler),
    )
    assert result["ok"] is True
    assert "decision endpoint OK" in result["reply"]
    assert probed["model_name"] == "typesafe/jev-1.13"


async def test_provider_presets_endpoint(client, auth_headers):
    response = await client.get("/api/v1/ai/providers/presets", headers=auth_headers)
    assert response.status_code == 200, response.text
    presets = response.json()
    assert presets["openai"]["type"] == "openai"
    assert presets["gemini"]["type"] == "google"
    assert presets["gemini"]["base_url"] == ("https://generativelanguage.googleapis.com")
    assert presets["openrouter"]["base_url"] == "https://openrouter.ai/api/v1"
    assert presets["ollama"]["local"] is True
    assert presets["typesafe"]["type"] == "decision"
    assert presets["typesafe"]["provisional"] is None
    assert "anthropic" not in presets, "career's factory cannot speak the anthropic wire"
    assert all("name" in preset and "type" in preset for preset in presets.values())


async def test_create_google_provider_persists(client, auth_headers):
    created = await client.post(
        "/api/v1/ai/providers",
        json={
            "name": "Google Gemini",
            "provider_type": "google",
            "api_base": "https://generativelanguage.googleapis.com",
            "api_key": "AIza-test",
            "scope": "user",
        },
        headers=auth_headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["provider_type"] == "google"

    listed = (await client.get("/api/v1/ai/providers", headers=auth_headers)).json()
    row = next(p for p in listed if p["name"] == "Google Gemini")
    assert row["provider_type"] == "google"


async def test_run_test_google_native_ping(db):
    """Google providers ping through the factory model (no OpenAI wire);
    the transport seam keeps the Gemini call offline."""
    import httpx

    from app.ai.chat_models import GOOGLE_BASE_URL

    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {"parts": [{"text": "OK"}], "role": "model"},
                        "finishReason": "STOP",
                        "index": 0,
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 5,
                    "candidatesTokenCount": 1,
                    "totalTokenCount": 6,
                },
                "modelVersion": "gemini-test",
            },
        )

    user = await _mk_user(db, "testconn-google@example.com")
    provider, model = await _mk_provider_with_model(
        db,
        user,
        "user",
        "gemini-test",
        provider_type="google",
        api_base=GOOGLE_BASE_URL,
    )
    result = await AIProviderService(db).run_test(
        user,
        provider_id=provider.id,
        model_id=model.id,
        transport=httpx.MockTransport(handler),
    )
    assert result["ok"] is True, result
    assert result["reply"] == "OK"
    assert ":generateContent" in captured["url"]


async def test_run_test_google_reports_error(db):
    import httpx

    from app.ai.chat_models import GOOGLE_BASE_URL

    user = await _mk_user(db, "testconn-google-err@example.com")
    provider, model = await _mk_provider_with_model(
        db,
        user,
        "user",
        "gemini-test",
        provider_type="google",
        api_base=GOOGLE_BASE_URL,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "API key not valid"}})

    result = await AIProviderService(db).run_test(
        user,
        provider_id=provider.id,
        model_id=model.id,
        transport=httpx.MockTransport(handler),
    )
    assert result["ok"] is False
    assert "400" in result["error"]


async def test_provider_local_and_country_metadata(client, auth_headers):
    created = await client.post(
        "/api/v1/ai/providers",
        json={
            "name": "Home Ollama",
            "provider_type": "openai_compatible",
            "api_base": "http://localhost:11434/v1",
            "scope": "user",
            "is_local": True,
            "country": "DE",
        },
        headers=auth_headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["is_local"] is True
    assert body["country"] == "DE"

    updated = await client.put(
        f"/api/v1/ai/providers/{body['id']}",
        json={"is_local": False, "country": "NL"},
        headers=auth_headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["is_local"] is False
    assert updated.json()["country"] == "NL"

    listed = (await client.get("/api/v1/ai/providers", headers=auth_headers)).json()
    row = next(p for p in listed if p["name"] == "Home Ollama")
    assert row["is_local"] is False
    assert row["country"] == "NL"


async def test_provider_country_must_be_iso_alpha2(client, auth_headers):
    """ADR-0024: provider country is an ISO 3166-1 alpha-2 code — no
    free-text or lowercase values pass create or update."""
    created = await client.post(
        "/api/v1/ai/providers",
        json={
            "name": "Strict Ollama",
            "api_base": "http://localhost:11434/v1",
            "country": "Greece",
        },
        headers=auth_headers,
    )
    assert created.status_code == 422, created.text
    lowered = await client.post(
        "/api/v1/ai/providers",
        json={
            "name": "Strict Ollama",
            "api_base": "http://localhost:11434/v1",
            "country": "de",
        },
        headers=auth_headers,
    )
    assert lowered.status_code == 422, lowered.text

    ok = await client.post(
        "/api/v1/ai/providers",
        json={
            "name": "Strict Ollama",
            "api_base": "http://localhost:11434/v1",
            "country": "GR",
        },
        headers=auth_headers,
    )
    assert ok.status_code == 201, ok.text
    provider_id = ok.json()["id"]
    updated = await client.put(
        f"/api/v1/ai/providers/{provider_id}",
        json={"country": "GRC"},
        headers=auth_headers,
    )
    assert updated.status_code == 422, updated.text


async def test_fetch_external_models_google_catalog(client, auth_headers, monkeypatch):
    """Native google providers discover via the google-genai SDK — only
    generateContent-capable models are offered, ids drop the models/
    prefix, and the payload shape matches the OpenAI branch."""

    class _FakeModel:
        def __init__(self, name, display_name, methods):
            self.name = name
            self.display_name = display_name
            self.supported_actions = methods

    class _FakePager:
        def __init__(self, items):
            self._items = items

        def __aiter__(self):
            return self._agen()

        async def _agen(self):
            for item in self._items:
                yield item

    class _FakeAioModels:
        async def list(self):
            return _FakePager(
                [
                    _FakeModel(
                        "models/gemini-2.5-flash",
                        "Gemini 2.5 Flash",
                        ["generateContent"],
                    ),
                    _FakeModel(
                        "models/gemini-embedding-001",
                        "Embedding",
                        ["embedContent"],
                    ),
                ]
            )

    class _FakeAio:
        models = _FakeAioModels()

    class _FakeClient:
        def __init__(self, api_key=None, http_options=None):
            self.api_key = api_key
            self.aio = _FakeAio()

    import google.genai.client as genai_client_module

    monkeypatch.setattr(genai_client_module, "Client", _FakeClient)

    created = await client.post(
        "/api/v1/ai/providers",
        json={
            "name": "Native Gemini",
            "provider_type": "google",
            "api_base": "https://generativelanguage.googleapis.com",
            "api_key": "g-key",
            "scope": "user",
        },
        headers=auth_headers,
    )
    assert created.status_code == 201, created.text
    provider_id = created.json()["id"]

    response = await client.get(
        f"/api/v1/ai/providers/{provider_id}/fetch-external-models",
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    items = response.json()
    assert items == [
        {"id": "gemini-2.5-flash", "name": "Gemini 2.5 Flash", "owned_by": "google"}
    ], "embedding models are filtered and the models/ prefix is stripped"


def test_google_sdk_model_field_contract():
    """The discovery branch reads ``Model.supported_actions`` — pin the
    installed google-genai field so a rename surfaces here, not in
    production (it already bit once: the legacy SDK called it
    ``supported_generation_methods``)."""
    from google.genai import types

    assert "supported_actions" in types.Model.model_fields


async def test_duplicate_provider_and_model_names_return_typed_conflicts(client, auth_headers):
    first = await client.post(
        "/api/v1/ai/providers",
        json={"name": "Duplicate Co", "provider_type": "mock", "scope": "system"},
        headers=auth_headers,
    )
    assert first.status_code == 201, first.text
    duplicate = await client.post(
        "/api/v1/ai/providers",
        json={"name": "  duplicate co  ", "provider_type": "mock", "scope": "system"},
        headers=auth_headers,
    )
    assert duplicate.status_code == 409, duplicate.text
    assert "already exists" in duplicate.json()["detail"]

    provider_id = first.json()["id"]
    model = await client.post(
        f"/api/v1/ai/providers/{provider_id}/models",
        json={"name": "Embedding One", "model_name": "embed-one", "caps": ["embeddings"]},
        headers=auth_headers,
    )
    assert model.status_code == 201, model.text
    duplicate_id = await client.post(
        f"/api/v1/ai/providers/{provider_id}/models",
        json={"name": "Other Label", "model_name": "embed-one", "caps": ["embeddings"]},
        headers=auth_headers,
    )
    assert duplicate_id.status_code == 409, duplicate_id.text
    assert "embed-one" in duplicate_id.json()["detail"]
    duplicate_label = await client.post(
        f"/api/v1/ai/providers/{provider_id}/models",
        json={"name": "embedding one", "model_name": "embed-two", "caps": ["embeddings"]},
        headers=auth_headers,
    )
    assert duplicate_label.status_code == 409, duplicate_label.text
    assert "already exists" in duplicate_label.json()["detail"]


async def test_embeddings_slot_accepts_embeddings_models(client, auth_headers):
    provider = await client.post(
        "/api/v1/ai/providers",
        json={"name": "Embeddings Co", "provider_type": "mock", "scope": "system"},
        headers=auth_headers,
    )
    assert provider.status_code == 201, provider.text
    provider_id = provider.json()["id"]
    embedding = await client.post(
        f"/api/v1/ai/providers/{provider_id}/models",
        json={
            "name": "Embed Small",
            "model_name": "text-embedding-3-small",
            "caps": ["embeddings"],
        },
        headers=auth_headers,
    )
    assert embedding.status_code == 201, embedding.text
    embedding_id = embedding.json()["id"]

    assigned = await client.put(
        "/api/v1/ai/assignments/embeddings",
        json={"scope": "system", "model_id": embedding_id},
        headers=auth_headers,
    )
    assert assigned.status_code == 200, assigned.text

    # An embeddings model (even one declaring text/vision input modalities)
    # is not assignable to the text slot.
    with_modalities = await client.post(
        f"/api/v1/ai/providers/{provider_id}/models",
        json={
            "name": "Embed Multimodal",
            "model_name": "embed-multimodal",
            "caps": ["embeddings", "text", "vision"],
        },
        headers=auth_headers,
    )
    assert with_modalities.status_code == 201, with_modalities.text
    rejected = await client.put(
        "/api/v1/ai/assignments/text",
        json={"scope": "system", "model_id": with_modalities.json()["id"]},
        headers=auth_headers,
    )
    assert rejected.status_code == 400, rejected.text
    assert "embeddings" in rejected.json()["detail"]
    assert rejected.json()["detail"] != "task requires the 'text' capability"

    accepted_multimodal = await client.put(
        "/api/v1/ai/assignments/embeddings",
        json={"scope": "system", "model_id": with_modalities.json()["id"]},
        headers=auth_headers,
    )
    assert accepted_multimodal.status_code == 200, accepted_multimodal.text
