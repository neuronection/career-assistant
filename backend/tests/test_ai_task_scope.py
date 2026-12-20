"""Task-scope policy (plan 260 T4): system-only vs user-overridable tasks."""

from dataclasses import MISSING, fields
from uuid import UUID

import pytest
from nx_auth.passwords import hash_password
from sqlalchemy import select

from app.ai import mock_chat  # noqa: F401 - registers deterministic fixtures
from app.ai.agents.posting_mapper import PostingSkillExtract
from app.ai.agents.smart_search import SmartSearchSpec, build_smart_search_prompt
from app.ai.gateway import _effective_user_id, ainvoke_structured, embed_texts
from app.ai.providers import setup as byok_setup
from app.ai.providers.resolution import known_task_types, resolve_task_model
from app.ai.schemas import ChatReply
from app.ai.tasks import (
    TASK_DEFS,
    TASKS_BY_NAME,
    TaskDef,
    TaskScopePolicy,
    is_assignable_task,
    task_audit_only,
    task_scope_policy,
)
from app.core.encryption import encrypt_secret
from app.core.errors import DomainError
from app.models.ai_model import AIBudget, AIGeneration
from app.models.ai_provider_model import AIModel, AIProvider, AITaskAssignment
from app.models.enums import AITaskType
from app.models.user_model import User
from tests.conftest import register_user, user_id_from_headers

SYSTEM_ONLY_TASKS = {
    "posting_map",
    "job_type_proposal",
    "posting_extract",
    "posting_skill_resolve",
    "detail_triage",
    "company_triage",
    "relation_suggest",
    "skill_relation_suggest",
    "catalog_enrich",
    "job_generate",
    "embed",
    "query_curator",
    "translate",
    "smart_search",
    "mcp_tool_call",
    "sandbox_capability_call",
    "tool_run",
}
AUDIT_ONLY_TASKS = {"mcp_tool_call", "sandbox_capability_call", "tool_run"}


async def _mk_user(db, email: str, *, is_admin: bool = False) -> User:
    user = User(email=email, password_hash=hash_password("password123"), is_admin=is_admin)
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def _mk_provider_model(
    db,
    *,
    scope: str,
    user: User | None,
    provider_name: str,
    model_name: str,
    caps: list[str] | None = None,
    tier: str | None = None,
    provider_type: str = "mock",
) -> tuple[AIProvider, AIModel]:
    provider = AIProvider(
        name=provider_name,
        scope=scope,
        user_id=user.id if scope == "user" and user is not None else None,
        provider_type=provider_type,
        api_base="mock://local" if provider_type == "mock" else "https://example.invalid/v1",
        api_key_encrypted=encrypt_secret("sk-test"),
    )
    db.add(provider)
    await db.flush()
    model = AIModel(
        provider_id=provider.id,
        name=model_name,
        model_name=model_name,
        caps=caps,
        tier=tier,
    )
    db.add(model)
    await db.flush()
    return provider, model


async def _assign(
    db,
    provider: AIProvider,
    model: AIModel | None,
    *,
    task_type: str,
    scope: str,
    user: User | None = None,
    tier: str | None = None,
) -> AITaskAssignment:
    row = AITaskAssignment(
        task_type=task_type,
        scope=scope,
        user_id=user.id if scope == "user" and user is not None else None,
        provider_id=provider.id if model is not None else None,
        model_id=model.id if model is not None else None,
        tier=tier,
        is_active=True,
    )
    db.add(row)
    await db.flush()
    return row


def test_task_registry_declares_scope_policy_table() -> None:
    allowed = {policy.value for policy in TaskScopePolicy}
    assert len(TASKS_BY_NAME) == len(AITaskType)
    assert {t.task for t in TASK_DEFS} == {t.value for t in AITaskType}
    for task_def in TASK_DEFS:
        assert task_def.scope_policy in allowed
        assert task_def.scope_policy in {
            TaskScopePolicy.SYSTEM_ONLY.value,
            TaskScopePolicy.USER_OVERRIDABLE.value,
        }
    scope_field = next(field for field in fields(TaskDef) if field.name == "scope_policy")
    assert scope_field.default is MISSING
    assert scope_field.default_factory is MISSING
    with pytest.raises(TypeError):
        TaskDef("unscoped", "no policy", "text", "fast")  # type: ignore[call-arg]
    assert {t.task for t in TASK_DEFS if t.scope_policy == "system_only"} == SYSTEM_ONLY_TASKS
    assert {t.task for t in TASK_DEFS if t.audit_only} == AUDIT_ONLY_TASKS
    assert AUDIT_ONLY_TASKS <= SYSTEM_ONLY_TASKS
    for task in SYSTEM_ONLY_TASKS:
        assert task_scope_policy(task) == "system_only"
        assert is_assignable_task(task) is (task not in AUDIT_ONLY_TASKS)
        assert task_audit_only(task) is (task in AUDIT_ONLY_TASKS)
    for task in {t.value for t in AITaskType} - SYSTEM_ONLY_TASKS:
        assert task_scope_policy(task) == "user_overridable"
        assert is_assignable_task(task) is True
        assert task_audit_only(task) is False
    assert task_scope_policy("embeddings") == "system_only"
    for slot in ("text", "vision", "stt", "tts"):
        assert task_scope_policy(slot) == "user_overridable"
        assert is_assignable_task(slot) is True


def test_effective_user_id_follows_registry_scope_policy() -> None:
    user_id = UUID(int=7)
    for task_def in TASK_DEFS:
        expected = None if task_def.scope_policy == TaskScopePolicy.SYSTEM_ONLY.value else user_id
        assert _effective_user_id(task_def.task, user_id) == expected
    assert _effective_user_id("embeddings", user_id) is None
    for slot in ("text", "vision", "stt", "tts"):
        assert _effective_user_id(slot, user_id) == user_id


def test_known_task_types_expose_and_filter_scope() -> None:
    user_tasks = known_task_types(scope="user")
    user_values = {t["value"] for t in user_tasks}
    assert "chat" in user_values
    assert "match_score" in user_values
    assert "transcribe" in user_values
    assert "text" in user_values
    assert user_values.isdisjoint(SYSTEM_ONLY_TASKS)
    assert "embeddings" not in user_values
    assert all(t["scope_policy"] == "user_overridable" for t in user_tasks)
    assert all(t["scope"] == "user_overridable" for t in user_tasks)

    system_tasks = known_task_types(scope="system")
    system_values = {t["value"] for t in system_tasks}
    assert system_values >= (SYSTEM_ONLY_TASKS - AUDIT_ONLY_TASKS)
    assert "embeddings" in system_values
    assert "chat" in system_values
    assert (AUDIT_ONLY_TASKS & system_values) == set()
    assert all(is_assignable_task(t["value"]) for t in system_tasks)

    default_values = {t["value"] for t in known_task_types()}
    assert default_values == system_values


async def test_system_only_ignores_stray_user_task_and_slot_overrides(db) -> None:
    user = await _mk_user(db, "scope-resolve@example.com")
    _sys_provider, sys_model = await _mk_provider_model(
        db, scope="system", user=None, provider_name="System", model_name="sys-model"
    )
    user_provider, user_model = await _mk_provider_model(
        db,
        scope="user",
        user=user,
        provider_name="Personal",
        model_name="user-model",
        caps=["text", "embeddings"],
    )
    await _assign(db, user_provider, user_model, task_type="posting_map", scope="user", user=user)
    await _assign(db, user_provider, user_model, task_type="text", scope="user", user=user)
    await _assign(db, user_provider, user_model, task_type="embeddings", scope="user", user=user)
    await _assign(db, user_provider, user_model, task_type="embed", scope="user", user=user)
    await db.commit()

    assert await resolve_task_model(db, "posting_map", user.id) is None
    assert await resolve_task_model(db, "job_generate", user.id) is None
    assert await resolve_task_model(db, "embed", user.id) is None
    assert await resolve_task_model(db, "embeddings", user.id) is None

    sys_provider, sys_text = await _mk_provider_model(
        db,
        scope="system",
        user=None,
        provider_name="System Two",
        model_name="sys-posting",
        caps=["text"],
    )
    await _assign(db, sys_provider, sys_text, task_type="posting_map", scope="system")
    await _assign(db, sys_provider, sys_text, task_type="text", scope="system")
    await db.commit()

    resolved = await resolve_task_model(db, "posting_map", user.id)
    assert resolved is not None
    assert resolved.model_name == "sys-posting"
    assert resolved.source == "system:posting_map"
    assert sys_model is not None

    slot_resolved = await resolve_task_model(db, "job_generate", user.id)
    assert slot_resolved is not None
    assert slot_resolved.model_name == "sys-posting"
    assert slot_resolved.source == "system:text"


async def test_system_only_tier_resolution_ignores_user_tier_model(db) -> None:
    user = await _mk_user(db, "scope-tier@example.com")
    await _mk_provider_model(
        db,
        scope="user",
        user=user,
        provider_name="a-personal",
        model_name="my-fast",
        caps=["text"],
        tier="fast",
    )
    _sys_provider, _sys_model = await _mk_provider_model(
        db,
        scope="system",
        user=None,
        provider_name="z-system",
        model_name="system-fast",
        caps=["text"],
        tier="fast",
    )
    sys_provider = (
        (await db.execute(select(AIProvider).where(AIProvider.name == "z-system"))).scalars().one()
    )
    await _assign(db, sys_provider, None, task_type="smart_search", scope="system", tier="fast")
    await db.commit()

    resolved = await resolve_task_model(db, "smart_search", user.id)
    assert resolved is not None
    assert resolved.model_name == "system-fast"
    assert resolved.source == "system:smart_search (tier:fast)"


async def test_user_overridable_task_still_uses_personal_override(db) -> None:
    user = await _mk_user(db, "scope-user-task@example.com")
    sys_provider, sys_model = await _mk_provider_model(
        db, scope="system", user=None, provider_name="System", model_name="system-match"
    )
    user_provider, user_model = await _mk_provider_model(
        db, scope="user", user=user, provider_name="Personal", model_name="user-match"
    )
    await _assign(db, sys_provider, sys_model, task_type="match_score", scope="system")
    await _assign(db, user_provider, user_model, task_type="match_score", scope="user", user=user)
    await db.commit()

    resolved = await resolve_task_model(db, "match_score", user.id)
    assert resolved is not None
    assert resolved.model_name == "user-match"
    assert resolved.source == "user:match_score"


async def test_direct_record_audit_only_tasks_drop_caller_account(db) -> None:
    from app.ai.gateway import _record

    user = await _mk_user(db, "scope-audit-record@example.com")
    for task in sorted(AUDIT_ONLY_TASKS):
        row = await _record(
            db,
            user.id,
            AITaskType(task),
            "provider",
            f"prompt-{task}",
            None,
            None,
            None,
            1.0,
            "ok",
        )
        assert row.user_id is None


async def test_gateway_system_only_task_keeps_system_resolution(
    db, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import settings
    from app.middleware import RATE_LIMIT_POLICY

    user = await _mk_user(db, "scope-gateway@example.com")
    sys_provider, sys_model = await _mk_provider_model(
        db, scope="system", user=None, provider_name="System", model_name="system-map"
    )
    user_provider, user_model = await _mk_provider_model(
        db,
        scope="user",
        user=user,
        provider_name="Personal",
        model_name="user-map",
    )
    await _assign(db, sys_provider, sys_model, task_type="posting_map", scope="system")
    await _assign(db, user_provider, user_model, task_type="posting_map", scope="user", user=user)
    # Defense in depth: even a caller that passes user_id gets no per-user
    # rate bucket, user budget or audit attribution on a system-only task.
    monkeypatch.setattr(settings, "ratelimit_ai", 1)
    assert await RATE_LIMIT_POLICY.hit(f"ai:user:{user.id}", limit=1) is None
    db.add(
        AIGeneration(
            user_id=user.id,
            task_type="assist",
            provider="openai_compatible",
            model="user-map",
            prompt="seed",
            output={"answer": "x"},
            tokens_in=1000,
            tokens_out=0,
            latency_ms=1.0,
            status="ok",
        )
    )
    db.add(
        AIBudget(
            name="user-only cap",
            task_type=None,
            user_id=user.id,
            window="day",
            max_tokens=10,
        )
    )
    await db.commit()

    await ainvoke_structured(
        db,
        AITaskType.POSTING_MAP,
        PostingSkillExtract,
        system="s",
        user='CONTEXT_JSON: {"title": "x", "posting_text": "", "skill_taxonomy": []}',
        user_id=user.id,
    )
    row = (
        (
            await db.execute(
                select(AIGeneration)
                .where(AIGeneration.task_type == AITaskType.POSTING_MAP.value)
                .order_by(AIGeneration.created_at.desc())
            )
        )
        .scalars()
        .first()
    )
    assert row is not None
    assert row.model == "system-map"
    assert row.user_id is None

    # The shared (account-less) task budget still applies.
    db.add(
        AIGeneration(
            user_id=None,
            task_type=AITaskType.POSTING_MAP.value,
            provider="mock",
            model="system-map",
            prompt="seed",
            output={"skill_keys": []},
            tokens_in=10,
            tokens_out=0,
            latency_ms=1.0,
            status="ok",
        )
    )
    db.add(
        AIBudget(
            name="shared posting cap",
            task_type=AITaskType.POSTING_MAP.value,
            user_id=None,
            window="day",
            max_tokens=1,
        )
    )
    await db.commit()
    with pytest.raises(DomainError, match="shared posting cap"):
        await ainvoke_structured(
            db,
            AITaskType.POSTING_MAP,
            PostingSkillExtract,
            system="s",
            user='CONTEXT_JSON: {"title": "x", "posting_text": "", "skill_taxonomy": []}',
            user_id=user.id,
        )


async def test_gateway_smart_search_and_embed_ignore_caller_account(
    db, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import settings
    from app.middleware import RATE_LIMIT_POLICY

    user = await _mk_user(db, "scope-smart-embed@example.com")
    sys_provider, sys_model = await _mk_provider_model(
        db,
        scope="system",
        user=None,
        provider_name="System",
        model_name="system-any",
        caps=["text", "embeddings"],
    )
    await _assign(db, sys_provider, sys_model, task_type="smart_search", scope="system")
    await _assign(db, sys_provider, sys_model, task_type="embed", scope="system")
    monkeypatch.setattr(settings, "ratelimit_ai", 1)
    assert await RATE_LIMIT_POLICY.hit(f"ai:user:{user.id}", limit=1) is None
    db.add(
        AIGeneration(
            user_id=user.id,
            task_type="assist",
            provider="openai_compatible",
            model="user-map",
            prompt="seed",
            output={"answer": "x"},
            tokens_in=1000,
            tokens_out=0,
            latency_ms=1.0,
            status="ok",
        )
    )
    db.add(
        AIBudget(
            name="user-smart-embed cap",
            task_type=None,
            user_id=user.id,
            window="day",
            max_tokens=10,
        )
    )
    await db.commit()

    await ainvoke_structured(
        db,
        AITaskType.SMART_SEARCH,
        SmartSearchSpec,
        system="s",
        user=build_smart_search_prompt("remote junior python roles"),
        user_id=user.id,
    )
    vectors = await embed_texts(db, ["embed me"], user.id)
    assert vectors
    rows = (
        (
            await db.execute(
                select(AIGeneration)
                .where(
                    AIGeneration.task_type.in_(
                        (AITaskType.SMART_SEARCH.value, AITaskType.EMBED.value)
                    )
                )
                .order_by(AIGeneration.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    assert {row.task_type for row in rows} == {
        AITaskType.SMART_SEARCH.value,
        AITaskType.EMBED.value,
    }
    assert all(row.user_id is None for row in rows)


async def test_user_overridable_task_keeps_user_account(
    db, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import settings
    from app.middleware import RATE_LIMIT_POLICY

    user = await _mk_user(db, "scope-user-account@example.com")
    sys_provider, sys_model = await _mk_provider_model(
        db, scope="system", user=None, provider_name="System", model_name="system-chat"
    )
    await _assign(db, sys_provider, sys_model, task_type="assist", scope="system")
    await db.commit()

    monkeypatch.setattr(settings, "ratelimit_ai", 1)
    assert await RATE_LIMIT_POLICY.hit(f"ai:user:{user.id}", limit=1) is None
    with pytest.raises(DomainError, match="rate limit"):
        await ainvoke_structured(
            db,
            AITaskType.ASSIST,
            ChatReply,
            system="s",
            user="CONTEXT_JSON: {}",
            user_id=user.id,
        )

    monkeypatch.setattr(settings, "ratelimit_ai", 0)
    db.add(
        AIGeneration(
            user_id=user.id,
            task_type="assist",
            provider="openai_compatible",
            model="system-chat",
            prompt="seed",
            output={"answer": "x"},
            tokens_in=1000,
            tokens_out=0,
            latency_ms=1.0,
            status="ok",
        )
    )
    budget = AIBudget(
        name="user assist cap",
        task_type="assist",
        user_id=user.id,
        window="day",
        max_tokens=10,
    )
    db.add(budget)
    await db.commit()
    with pytest.raises(DomainError, match="user assist cap"):
        await ainvoke_structured(
            db,
            AITaskType.ASSIST,
            ChatReply,
            system="s",
            user="CONTEXT_JSON: {}",
            user_id=user.id,
        )

    await db.delete(budget)
    await db.commit()
    result = await ainvoke_structured(
        db,
        AITaskType.ASSIST,
        ChatReply,
        system="s",
        user="CONTEXT_JSON: {}",
        user_id=user.id,
    )
    assert isinstance(result, ChatReply)
    row = (
        (
            await db.execute(
                select(AIGeneration).where(
                    AIGeneration.task_type == AITaskType.ASSIST.value,
                    AIGeneration.prompt == "CONTEXT_JSON: {}",
                )
            )
        )
        .scalars()
        .first()
    )
    assert row is not None
    assert row.user_id == user.id


async def test_personal_task_listing_and_assignment_filter_system_only(
    client, db, auth_headers
) -> None:
    member_headers = await register_user(client, "scope-member@example.com")
    personal = await client.get("/api/v1/ai/tasks", headers=member_headers)
    assert personal.status_code == 200, personal.text
    values = {t["value"] for t in personal.json()}
    assert "chat" in values
    assert "embeddings" not in values
    assert values.isdisjoint(SYSTEM_ONLY_TASKS)
    assert all(t["scope_policy"] == "user_overridable" for t in personal.json())

    personal_query = await client.get(
        "/api/v1/ai/tasks", params={"scope": "user"}, headers=auth_headers
    )
    assert {t["value"] for t in personal_query.json()}.isdisjoint(SYSTEM_ONLY_TASKS)
    denied_scope = await client.get(
        "/api/v1/ai/tasks", params={"scope": "system"}, headers=member_headers
    )
    assert denied_scope.status_code == 403, denied_scope.text
    admin_tasks = await client.get("/api/v1/ai/tasks", headers=auth_headers)
    admin_values = {t["value"] for t in admin_tasks.json()}
    assert "posting_map" in admin_values
    assert "embeddings" in admin_values
    assert "mcp_tool_call" not in admin_values

    rejected = await client.put(
        "/api/v1/ai/assignments/posting_map",
        json={"scope": "user", "model_id": None},
        headers=member_headers,
    )
    assert rejected.status_code == 400, rejected.text
    assert "system-only" in rejected.json()["detail"]
    rejected_embed = await client.put(
        "/api/v1/ai/assignments/embeddings",
        json={"scope": "user", "model_id": None},
        headers=member_headers,
    )
    assert rejected_embed.status_code == 400, rejected_embed.text
    unknown = await client.put(
        "/api/v1/ai/assignments/mcp_tool_call",
        json={"scope": "user", "model_id": None},
        headers=member_headers,
    )
    assert unknown.status_code == 404

    # System admin can configure every assignable task, including embeddings.
    provider = await client.post(
        "/api/v1/ai/providers",
        json={"name": "System Scope", "provider_type": "mock", "scope": "system"},
        headers=auth_headers,
    )
    assert provider.status_code == 201, provider.text
    provider_id = provider.json()["id"]
    text_model = await client.post(
        f"/api/v1/ai/providers/{provider_id}/models",
        json={"name": "Text", "model_name": "sys-text"},
        headers=auth_headers,
    )
    embed_model = await client.post(
        f"/api/v1/ai/providers/{provider_id}/models",
        json={
            "name": "Embed",
            "model_name": "text-embedding-3-small",
            "caps": ["embeddings"],
        },
        headers=auth_headers,
    )
    assert text_model.status_code == 201, text_model.text
    assert embed_model.status_code == 201, embed_model.text
    allowed_task = await client.put(
        "/api/v1/ai/assignments/posting_map",
        json={"scope": "system", "model_id": text_model.json()["id"]},
        headers=auth_headers,
    )
    assert allowed_task.status_code == 200, allowed_task.text
    allowed_embed = await client.put(
        "/api/v1/ai/assignments/embeddings",
        json={"scope": "system", "model_id": embed_model.json()["id"]},
        headers=auth_headers,
    )
    assert allowed_embed.status_code == 200, allowed_embed.text

    personal_provider = await client.post(
        "/api/v1/ai/providers",
        json={"name": "Personal Scope", "provider_type": "mock", "scope": "user"},
        headers=member_headers,
    )
    assert personal_provider.status_code == 201, personal_provider.text
    personal_model = await client.post(
        f"/api/v1/ai/providers/{personal_provider.json()['id']}/models",
        json={"name": "Personal Text", "model_name": "personal-text"},
        headers=member_headers,
    )
    assert personal_model.status_code == 201, personal_model.text
    rejected_default = await client.put(
        f"/api/v1/ai/providers/{personal_provider.json()['id']}/set-default",
        json={
            "model_name": "personal-text",
            "task": "posting_map",
            "scope": "user",
        },
        headers=member_headers,
    )
    assert rejected_default.status_code == 422, rejected_default.text


async def test_personal_assignments_and_summary_hide_stray_system_only_rows(
    client, db, auth_headers
) -> None:
    member_headers = await register_user(client, "scope-list-member@example.com")
    member = await db.get(User, UUID(user_id_from_headers(member_headers)))
    provider, model = await _mk_provider_model(
        db,
        scope="user",
        user=member,
        provider_name="Member Personal",
        model_name="member-model",
        caps=["text"],
    )
    await _assign(db, provider, model, task_type="posting_map", scope="user", user=member)
    await _assign(db, provider, model, task_type="chat", scope="user", user=member)
    await db.commit()

    listed = await client.get("/api/v1/ai/assignments", headers=member_headers)
    assert listed.status_code == 200, listed.text
    task_values = {row["task_type"] for row in listed.json()}
    assert "chat" in task_values
    assert "posting_map" not in task_values

    summary = await client.get("/api/v1/ai/config/summary", headers=member_headers)
    assert summary.status_code == 200, summary.text
    summary_values = {task["task_type"] for task in summary.json()["tasks"]}
    assert "posting_map" not in summary_values
    assert "embed" not in summary_values
    assert "chat" in summary_values


async def test_user_embeddings_are_rejected_and_hidden(client, db, auth_headers) -> None:
    member_headers = await register_user(client, "scope-embed-member@example.com")
    member = await db.get(User, UUID(user_id_from_headers(member_headers)))
    provider = await client.post(
        "/api/v1/ai/providers",
        json={"name": "Personal Embed", "provider_type": "mock", "scope": "user"},
        headers=member_headers,
    )
    assert provider.status_code == 201, provider.text
    provider_id = provider.json()["id"]
    rejected = await client.post(
        f"/api/v1/ai/providers/{provider_id}/models",
        json={"name": "Embed", "model_name": "embed-legacy", "caps": ["embeddings"]},
        headers=member_headers,
    )
    assert rejected.status_code == 400, rejected.text
    assert "embeddings" in rejected.json()["detail"]

    legacy_provider = AIProvider(
        name="Legacy Personal Embed",
        scope="user",
        user_id=member.id,
        provider_type="mock",
        api_base="mock://local",
    )
    db.add(legacy_provider)
    await db.flush()
    legacy_model = AIModel(
        provider_id=legacy_provider.id,
        name="Legacy Embed",
        model_name="legacy-embed",
        caps=["embeddings"],
        is_active=True,
    )
    db.add(legacy_model)
    await db.commit()

    provider_models = await client.get(
        f"/api/v1/ai/providers/{legacy_provider.id}/models", headers=member_headers
    )
    assert provider_models.status_code == 200, provider_models.text
    assert provider_models.json() == []
    all_models = await client.get("/api/v1/ai/models", headers=member_headers)
    assert all_models.status_code == 200, all_models.text
    assert all(row["model_name"] != "legacy-embed" for row in all_models.json())


async def test_setup_user_rejects_embeddings_and_filters_models(
    client, db, auth_headers, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_fetch(provider_type, base_url, api_key, transport=None):
        return [
            byok_setup.RemoteModel(external_id="gpt-6.1-sol", caps=("text", "vision")),
            byok_setup.RemoteModel(external_id="text-embedding-3-small", caps=("embeddings",)),
        ]

    monkeypatch.setattr(byok_setup, "fetch_remote_models", fake_fetch)

    rejected = await client.post(
        "/api/v1/ai/providers/openai/setup",
        json={
            "api_key": "sk-test",
            "scope": "user",
            "options": {"bind_embeddings": True},
        },
        headers=auth_headers,
    )
    assert rejected.status_code == 422, rejected.text

    personal = await client.post(
        "/api/v1/ai/providers/openai/setup",
        json={"api_key": "sk-test", "scope": "user"},
        headers=auth_headers,
    )
    assert personal.status_code == 200, personal.text
    assert personal.json()["assigned_embeddings_model"] is None
    personal_models = await client.get(
        f"/api/v1/ai/providers/{personal.json()['provider']['id']}/models",
        headers=auth_headers,
    )
    assert {model["model_name"] for model in personal_models.json()} == {"gpt-6.1-sol"}
    user_embedding_rows = (
        (
            await db.execute(
                select(AITaskAssignment).where(
                    AITaskAssignment.task_type.in_(("embeddings", "embed")),
                    AITaskAssignment.scope == "user",
                )
            )
        )
        .scalars()
        .all()
    )
    assert user_embedding_rows == []

    system = await client.post(
        "/api/v1/ai/providers/openai/setup",
        json={"api_key": "sk-test", "scope": "system"},
        headers=auth_headers,
    )
    assert system.status_code == 200, system.text
    assert system.json()["assigned_embeddings_model"] == "text-embedding-3-small"
    system_row = (
        (
            await db.execute(
                select(AITaskAssignment).where(
                    AITaskAssignment.task_type == "embeddings",
                    AITaskAssignment.scope == "system",
                )
            )
        )
        .scalars()
        .first()
    )
    assert system_row is not None and system_row.model_id is not None


async def test_system_callers_pass_no_user_owner(db, monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    import app.ai.agents.catalog_enricher as catalog_enricher
    import app.services.translation_service as translation_module
    from app.schemas.i18n import TranslationBatch, TranslationItem
    from app.services.catalog.catalog_enrich_service import CatalogEnrichService
    from app.services.translation_service import TranslationService

    seen: dict[str, object] = {}

    async def fake_propose(db_arg, user_id, **kwargs):
        seen["catalog_enrich"] = user_id
        return SimpleNamespace(non_empty=lambda: False)

    monkeypatch.setattr(catalog_enricher, "propose_enrichment", fake_propose)
    job = SimpleNamespace(
        title="Role", short_description="Desc", attributes={}, created_by=UUID(int=1)
    )
    await CatalogEnrichService(db)._propose(job)
    assert seen["catalog_enrich"] is None

    async def fake_translate(db_arg, task, schema, system, user, **kwargs):
        seen["translate"] = kwargs.get("user_id")
        return TranslationBatch(translations=[TranslationItem(key="k", value="v")])

    monkeypatch.setattr(translation_module, "ainvoke_structured", fake_translate)
    translated = await TranslationService(db).translate_keys("de", {"k": "Key"})
    assert seen["translate"] is None
    assert translated == {"k": "v"}

    from app.services.postings import smart_search_service
    from app.services.vector_index_service import gateway_embedder

    async def fake_smart_search(db_arg, task, schema, system, user, **kwargs):
        seen["smart_search"] = (task, kwargs.get("user_id"))
        return SmartSearchSpec()

    monkeypatch.setattr("app.ai.gateway.ainvoke_structured", fake_smart_search)
    await smart_search_service.run_smart_search(
        db, UUID("00000000-0000-0000-0000-000000000260"), "unique uncached system query"
    )
    assert seen["smart_search"] == (AITaskType.SMART_SEARCH, None)

    async def fake_embed(db_arg, texts, **kwargs):
        seen["embed"] = kwargs.get("user_id")
        return [[0.0] for _ in texts]

    monkeypatch.setattr("app.ai.gateway.embed_texts", fake_embed)
    await gateway_embedder(db)(["embed text"])
    assert seen["embed"] is None


async def test_persona_localize_admin_path_ignores_personal_override(
    client, db, auth_headers, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.ai.personas import localize as localize_module
    from app.ai.personas.flags import set_persona_localize_enabled, set_personas_enabled
    from app.schemas.personas import PersonaLocalizeIn, PersonaLocalizeSource

    await set_personas_enabled(db, True)
    await set_persona_localize_enabled(db, True)
    await db.commit()
    owner = await db.get(User, UUID(user_id_from_headers(auth_headers)))
    assert owner is not None

    sys_provider, sys_model = await _mk_provider_model(
        db, scope="system", user=None, provider_name="System", model_name="sys-localize"
    )
    user_provider, user_model = await _mk_provider_model(
        db,
        scope="user",
        user=owner,
        provider_name="Personal",
        model_name="user-localize",
    )
    await _assign(db, sys_provider, sys_model, task_type="persona_localize", scope="system")
    await _assign(
        db, user_provider, user_model, task_type="persona_localize", scope="user", user=owner
    )
    await db.commit()

    captured: dict[str, object] = {}
    original = localize_module.ainvoke_structured

    async def fake_invoke(db_arg, task, schema, system, user, **kwargs):
        captured["user_id"] = kwargs.get("user_id")
        return await original(db_arg, task, schema, system, user, **kwargs)

    monkeypatch.setattr(localize_module, "ainvoke_structured", fake_invoke)
    payload = PersonaLocalizeIn(
        source_locale="en",
        source=PersonaLocalizeSource(name="Coach", description="Brief.", language_notes=""),
        target_locales=["de"],
    )
    await localize_module.localize_persona_metadata(db, owner, payload, admin=True)
    assert captured["user_id"] is None
    row = (
        (
            await db.execute(
                select(AIGeneration)
                .where(AIGeneration.task_type == AITaskType.PERSONA_LOCALIZE.value)
                .order_by(AIGeneration.created_at.desc())
            )
        )
        .scalars()
        .first()
    )
    assert row is not None
    assert row.model == "sys-localize"
    assert row.user_id is None
