"""Plan 87a T2: immutable versions, archive/delete, locks and erasure."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.ai.personas.service import PersonaUnavailableError, resolve_turn_persona
from app.models.persona_model import AIPersona
from tests.persona_factory import (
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


async def test_publish_v2_next_turn_uses_v2_past_keeps_v1(db):
    await enable_flag(db)
    user = await make_user(db)
    persona = await make_persona(db)
    v1 = await add_version(db, persona, version=1, prompt_template="v1 overlay")
    await set_default(db, persona, scope="system")
    session = await make_session(db, user)

    first = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")
    assert first is not None and first.version == 1
    assert first.rendered_overlay == "v1 overlay"

    v2 = await add_version(db, persona, version=2, prompt_template="v2 overlay")
    second = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")
    assert second is not None and second.version_id == v2.id
    assert second.rendered_overlay == "v2 overlay"
    # The earlier turn's snapshot is frozen at v1.
    assert first.version_id == v1.id
    assert first.rendered_overlay == "v1 overlay"


async def test_archive_hides_new_conversations_and_keeps_existing(db):
    await enable_flag(db)
    user = await make_user(db)
    persona = await make_persona(db)
    await add_version(db, persona)
    builtin = await make_persona(db, name="General", seed_key="career-general")
    await add_version(db, builtin)

    existing = await make_session(db, user, persona_id=persona.id)
    persona.status = "archived"
    await db.flush()

    resolved = await resolve_turn_persona(db, session=existing, user=user, now=NOW, locale="en")
    assert resolved is not None and resolved.persona_id == persona.id

    fresh = await make_session(db, user)
    resolved = await resolve_turn_persona(db, session=fresh, user=user, now=NOW, locale="en")
    assert resolved is not None and resolved.persona_id == builtin.id


async def test_delete_tombstone_blocks_a_pinned_switch_and_falls_back_on_regenerate(db):
    await enable_flag(db)
    user = await make_user(db)
    persona = await make_persona(db)
    await add_version(db, persona)
    builtin = await make_persona(db, name="General", seed_key="career-general")
    await add_version(db, builtin)
    await set_default(db, builtin, scope="system")
    session = await make_session(db, user, persona_id=persona.id)

    persona.deleted_at = NOW
    persona.status = "archived"
    await db.flush()

    with pytest.raises(PersonaUnavailableError):
        await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")

    # Regenerate uses the recorded attribution; when the persona is gone the
    # same-persona last-good is the product default, never an empty prompt.
    resolved = await resolve_turn_persona(
        db,
        session=session,
        user=user,
        now=NOW,
        locale="en",
        persona_override={"persona_id": persona.id},
    )
    assert resolved is not None
    assert resolved.persona_id == builtin.id
    assert (
        resolved.fallback_from in {"version", "overlay", None} or resolved.fallback_to is not None
    )


async def test_row_lock_default_lock_and_locked_chain(db):
    await enable_flag(db)
    user = await make_user(db)
    user_persona = await make_persona(db, name="Mine", scope="user", user_id=user.id)
    await add_version(db, user_persona)
    await set_default(db, user_persona, scope="user", user_id=user.id)
    system_persona = await make_persona(db, name="Org")
    await add_version(db, system_persona)

    unlocked = await set_default(db, system_persona, scope="system")
    session = await make_session(db, user)
    resolved = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")
    assert resolved is not None and resolved.persona_id == user_persona.id

    unlocked.locked = True
    await db.flush()
    resolved = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")
    assert resolved is not None and resolved.persona_id == system_persona.id


async def test_account_erasure_cascades_personas_and_defaults(db):
    await enable_flag(db)
    user = await make_user(db)
    persona = await make_persona(db, scope="user", user_id=user.id)
    await add_version(db, persona)
    await set_default(db, persona, scope="user", user_id=user.id)
    await db.flush()

    await db.delete(user)
    await db.flush()

    assert (
        await db.execute(select(AIPersona).where(AIPersona.id == persona.id))
    ).scalars().first() is None

    # Persona deletion (not account deletion) is SET NULL on chat_sessions:
    # old conversations survive a removed persona.
    owner = await make_user(db)
    keep = await make_persona(db, scope="user", user_id=owner.id)
    await add_version(db, keep)
    survivor = await make_session(db, owner, persona_id=keep.id)
    await db.flush()
    await db.delete(keep)
    await db.flush()
    from app.models.chat_model import ChatSession

    row = (
        (await db.execute(select(ChatSession).where(ChatSession.id == survivor.id)))
        .scalars()
        .first()
    )
    assert row is not None
    await db.refresh(row)
    assert row.persona_id is None
