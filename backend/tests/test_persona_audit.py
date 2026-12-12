"""Plan 87a T2: persona selection/denial/fallback audit rows and rollback."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.ai.personas.service import record_turn_persona_audit, resolve_turn_persona
from app.models.identity_model import AuditEvent
from app.models.persona_model import AIPersona
from app.services.audit import admin as admin_audit
from tests.persona_factory import (
    add_tool_rule,
    add_version,
    clean_personas,  # noqa: F401 - pytest fixture registered via pytestmark
    enable_flag,
    make_persona,
    make_session,
    make_user,
    set_default,
)

NOW = datetime(2026, 12, 11, 9, 30, tzinfo=UTC)

pytestmark = pytest.mark.usefixtures("clean_personas")


def _resources(rows) -> list[str]:
    return [row.resource for row in rows]


async def test_selection_audit_resource_is_ids_and_hashes_only(db):
    await enable_flag(db)
    user = await make_user(db, full_name="Ada Lovelace")
    persona = await make_persona(db, name="Guide")
    version = await add_version(db, persona, prompt_template="SECRET-PROMPT-TEXT")
    await set_default(db, persona, scope="system")
    session = await make_session(db, user)

    resolved = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")
    assert resolved is not None
    await record_turn_persona_audit(db, actor=user.id, resolved=resolved, session_id=session.id)
    await db.flush()

    rows = (
        (await db.execute(select(AuditEvent).where(AuditEvent.action == "persona.select")))
        .scalars()
        .all()
    )
    assert len(rows) == 1
    resource = rows[0].resource
    assert f"persona={persona.id}" in resource
    assert f"version={version.id}" in resource
    assert "content_hash=" in resource and "policy_hash=" in resource
    assert "SECRET-PROMPT-TEXT" not in resource
    assert "Ada Lovelace" not in resource
    assert "You are a" not in resource


async def test_denial_audit_names_the_tool_and_reason_not_the_prompt(db):
    await enable_flag(db)
    user = await make_user(db)
    persona = await make_persona(db)
    version = await add_version(db, persona, prompt_template="SECRET-PROMPT-TEXT")
    await add_tool_rule(db, version, "search_jobs", "deny")
    await set_default(db, persona, scope="system")
    session = await make_session(db, user)

    resolved = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")
    assert resolved is not None and "search_jobs" not in resolved.bound_tool_keys
    await record_turn_persona_audit(db, actor=user.id, resolved=resolved, session_id=session.id)
    await db.flush()

    rows = (
        (await db.execute(select(AuditEvent).where(AuditEvent.action == "persona.denied")))
        .scalars()
        .all()
    )
    assert rows
    assert any("search_jobs" in row.resource for row in rows)
    assert any("persona_deny" in row.resource for row in rows)
    assert all("SECRET-PROMPT-TEXT" not in row.resource for row in rows)


async def test_denial_audit_is_one_bounded_summary_row_per_turn(db):
    from app.ai.tools.langchain import main_chat_tool_keys

    await enable_flag(db)
    user = await make_user(db)
    persona = await make_persona(db)
    version = await add_version(db, persona)
    for key in main_chat_tool_keys()[:30]:
        await add_tool_rule(db, version, key, "deny")
    await set_default(db, persona, scope="system")
    session = await make_session(db, user)

    resolved = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")
    assert resolved is not None and len(resolved.dropped_tools) >= 20
    await record_turn_persona_audit(db, actor=user.id, resolved=resolved, session_id=session.id)
    await db.flush()

    rows = (
        (await db.execute(select(AuditEvent).where(AuditEvent.action == "persona.denied")))
        .scalars()
        .all()
    )
    assert len(rows) == 1, "definitions of a large denial set emit one bounded row"
    resource = rows[0].resource
    assert "dropped_count=" in resource
    assert "denied_tools=" in resource
    assert len(resource) <= admin_audit.RESOURCE_LIMIT


async def test_fallback_audit_records_same_persona_last_good(db):
    import uuid

    await enable_flag(db)
    user = await make_user(db)
    persona = await make_persona(db)
    await add_version(db, persona)
    persona.current_version_id = uuid.uuid4()
    await set_default(db, persona, scope="system")
    await db.flush()
    session = await make_session(db, user)

    resolved = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")
    assert resolved is not None and resolved.fallback_from == "version"
    await record_turn_persona_audit(db, actor=user.id, resolved=resolved, session_id=session.id)
    await db.flush()

    rows = (
        (await db.execute(select(AuditEvent).where(AuditEvent.action == "persona.fallback")))
        .scalars()
        .all()
    )
    assert len(rows) == 1
    assert "fallback_from=version" in rows[0].resource
    assert "fallback_to=latest_published" in rows[0].resource


async def test_injected_audit_failure_rolls_back_the_mutation(db, monkeypatch):
    await enable_flag(db)
    user = await make_user(db)
    persona = await make_persona(db)
    await add_version(db, persona)
    await set_default(db, persona, scope="system")
    session = await make_session(db, user)
    resolved = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")
    assert resolved is not None

    async def failing_emit(*args, **kwargs):
        raise RuntimeError("audit lane down")

    monkeypatch.setattr(admin_audit, "emit", failing_emit)
    pending = await make_persona(db, name="Pending persona", scope="user", user_id=user.id)
    pending_id = pending.id
    try:
        await record_turn_persona_audit(db, actor=user.id, resolved=resolved, session_id=session.id)
        await db.flush()
    except RuntimeError:
        await db.rollback()
    else:  # pragma: no cover - the injected failure must surface
        raise AssertionError("audit failure did not propagate")

    if db.get_bind().dialect.name == "sqlite":
        # The SQLite lane is an AUTOCOMMIT session: the pre-created row is
        # already committed, so the rollback proof is Postgres-only.
        return

    assert (
        await db.execute(select(AIPersona).where(AIPersona.id == pending_id))
    ).scalars().first() is None


def test_audit_vocabulary_is_closed():
    with pytest.raises(ValueError):
        admin_audit.audit_event(actor="u", action="persona.unknown", resource_ref="x")
    admin_audit.audit_event(actor="u", action="persona.select", resource_ref="x")
    admin_audit.audit_event(actor="u", action="persona.denied", resource_ref="x")
    admin_audit.audit_event(actor="u", action="persona.fallback", resource_ref="x")
