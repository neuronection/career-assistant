"""Plan 87a T3: session pin/switch, pending-HITL block and regenerate snapshot."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.ai.personas.flags import set_personas_enabled
from app.ai.personas.service import resolve_turn_persona
from app.models.chat_model import ChatMessage, ChatSession
from app.models.profile_proposal_model import ProfileProposal
from app.services.chat.chat_service import ChatService
from tests.persona_factory import (
    add_locale,
    add_version,
    clean_personas,  # noqa: F401 - fixture
    make_persona,
    make_session,
    make_user,
    set_default,
)
from tests.test_chat_profile_ops import _auth_user
from tests.test_chat_sessions import _register

pytestmark = pytest.mark.usefixtures("clean_personas")
NOW = datetime(2026, 12, 11, 9, 30, tzinfo=UTC)


async def _enable(db) -> None:
    await set_personas_enabled(db, True)
    await db.commit()


async def test_switch_pins_the_next_message_only(client, db, auth_headers):
    await _enable(db)
    user = await _auth_user(db)
    persona = await make_persona(db, name="Pinned guide")
    await add_version(db, persona)
    session = await make_session(db, user)
    await db.commit()

    response = await client.post(
        f"/api/v1/chat/sessions/{session.id}/persona",
        json={"persona_id": str(persona.id)},
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["persona_id"] == str(persona.id)

    refreshed = await db.get(ChatSession, session.id)
    await db.refresh(refreshed)
    assert refreshed.persona_id == persona.id
    # The pin is a session write: the next turn resolves it.
    resolved = await resolve_turn_persona(db, session=refreshed, user=user, now=NOW, locale="en")
    assert resolved is not None and resolved.persona_id == persona.id


async def test_pending_hitl_blocks_switch(client, db, auth_headers):
    await _enable(db)
    user = await _auth_user(db)
    persona = await make_persona(db, name="Blocked guide")
    await add_version(db, persona)
    session = await make_session(db, user)
    db.add(
        ProfileProposal(
            user_id=user.id,
            kind="experience_item",
            action="update",
            payload_json={},
            diff_json=[],
            status="pending",
            source="chat",
            chat_session_id=session.id,
        )
    )
    await db.commit()

    response = await client.post(
        f"/api/v1/chat/sessions/{session.id}/persona",
        json={"persona_id": str(persona.id)},
        headers=auth_headers,
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "pending_hitl"
    refreshed = await db.get(ChatSession, session.id)
    await db.refresh(refreshed)
    assert refreshed.persona_id is None


async def test_tombstoned_persona_cannot_be_pinned(client, db, auth_headers):
    await _enable(db)
    user = await _auth_user(db)
    persona = await make_persona(db, name="Gone", deleted_at=NOW)
    await add_version(db, persona)
    session = await make_session(db, user)
    await db.commit()

    response = await client.post(
        f"/api/v1/chat/sessions/{session.id}/persona",
        json={"persona_id": str(persona.id)},
        headers=auth_headers,
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "persona_unavailable"


async def test_tombstoned_pinned_persona_blocks_the_next_send(client, db, auth_headers):
    await _enable(db)
    user = await _auth_user(db)
    persona = await make_persona(db, name="Gone pinned", deleted_at=NOW)
    await add_version(db, persona)
    session = await make_session(db, user, persona_id=persona.id)
    await db.commit()

    response = await client.post(
        f"/api/v1/chat/sessions/{session.id}/messages",
        json={"content": "hello"},
        headers=auth_headers,
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "persona_unavailable"


async def test_foreign_session_switch_is_hidden_404(client, db, auth_headers):
    await _enable(db)
    other = await _register(client, "switch-other@example.com")
    session = (
        await client.post("/api/v1/chat/sessions", json={"title": "theirs"}, headers=other)
    ).json()
    persona = await make_persona(db, name="Mine")
    await add_version(db, persona)
    await db.commit()

    response = await client.post(
        f"/api/v1/chat/sessions/{session['id']}/persona",
        json={"persona_id": str(persona.id)},
        headers=auth_headers,
    )
    assert response.status_code == 404


async def test_regenerate_keeps_the_turn_persona_and_frozen_snapshot(client, db, auth_headers):
    await _enable(db)
    user = await _auth_user(db)
    persona = await make_persona(db, name="Original")
    version = await add_version(db, persona)
    await add_locale(db, version, locale="de", name="Original")
    session = await make_session(db, user)
    user_message = ChatMessage(session_id=session.id, role="user", content="Write my summary")
    db.add(user_message)
    await db.flush()
    session.active_root_id = user_message.id
    assistant = ChatMessage(
        session_id=session.id,
        role="assistant",
        content="first answer",
        parent_id=user_message.id,
        metadata_json={
            "persona": {
                "id": str(persona.id),
                "version_id": str(version.id),
                "locale": "de",
                "variable_snapshot": {
                    "now": "2026-12-11T09:30:00+00:00",
                    "locale": "de",
                    "user": {"display_name": "Ada", "first_name": "Ada"},
                },
            }
        },
    )
    db.add(assistant)
    await db.flush()
    user_message.active_child_id = assistant.id
    await db.commit()

    _session, _history, _message_id, _content, override = await ChatService(db).regenerate_message(
        user.id, user_message.id
    )
    assert override is not None
    assert override["persona_id"] == str(persona.id)
    assert override["version_id"] == str(version.id)
    assert override["locale"] == "de"
    assert override["variable_snapshot"]["now"] == "2026-12-11T09:30:00+00:00"

    # A persona switch after the turn does not change regenerate's target.
    other = await make_persona(db, name="Switched")
    await add_version(db, other)
    switched = await ChatService(db).set_session_persona(user.id, session.id, other.id)
    resolved = await resolve_turn_persona(
        db,
        session=switched,
        user=user,
        now=NOW,
        locale="en",
        persona_override=override,
    )
    assert resolved is not None
    assert resolved.persona_id == persona.id
    assert resolved.version_id == version.id
    assert resolved.locale == "de"


async def test_regenerate_on_tombstoned_turn_persona_is_409(client, db, auth_headers):
    await _enable(db)
    user = await _auth_user(db)
    persona = await make_persona(db, name="Deleted turn", deleted_at=NOW)
    version = await add_version(db, persona)
    session = await make_session(db, user)
    user_message = ChatMessage(session_id=session.id, role="user", content="Regenerate this")
    db.add(user_message)
    await db.flush()
    session.active_root_id = user_message.id
    assistant = ChatMessage(
        session_id=session.id,
        role="assistant",
        content="old answer",
        parent_id=user_message.id,
        metadata_json={
            "persona": {
                "id": str(persona.id),
                "version_id": str(version.id),
                "locale": "en",
            }
        },
    )
    db.add(assistant)
    await db.flush()
    user_message.active_child_id = assistant.id
    await db.commit()

    response = await client.post(
        f"/api/v1/chat/messages/{user_message.id}/regenerate",
        headers=auth_headers,
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "persona_unavailable"


async def test_resolve_override_deleted_persona_never_falls_back(db):
    from app.ai.personas.service import PersonaUnavailableError

    await _enable(db)
    user = await make_user(db)
    persona = await make_persona(db, name="Deleted override", deleted_at=NOW)
    version = await add_version(db, persona)
    session = await make_session(db, user)
    await db.commit()

    with pytest.raises(PersonaUnavailableError):
        await resolve_turn_persona(
            db,
            session=session,
            user=user,
            now=NOW,
            locale="en",
            persona_override={
                "persona_id": str(persona.id),
                "version_id": str(version.id),
                "locale": "en",
            },
        )


async def test_switch_is_a_noop_when_the_flag_is_off(client, db, auth_headers):
    user = await _auth_user(db)
    persona = await make_persona(db, name="Off")
    await add_version(db, persona)
    session = await make_session(db, user)
    await db.commit()

    response = await client.post(
        f"/api/v1/chat/sessions/{session.id}/persona",
        json={"persona_id": str(persona.id)},
        headers=auth_headers,
    )
    assert response.status_code == 200
    assert response.json()["persona_id"] is None


async def test_switch_unknown_persona_is_persona_unavailable(client, db, auth_headers):
    await _enable(db)
    user = await _auth_user(db)
    session = await make_session(db, user)
    await db.commit()
    response = await client.post(
        f"/api/v1/chat/sessions/{session.id}/persona",
        json={"persona_id": str(uuid4())},
        headers=auth_headers,
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "persona_unavailable"


async def test_bootstrap_reports_pinned_state(client, db, auth_headers):
    await _enable(db)
    user = await _auth_user(db)
    persona = await make_persona(db, name="Pinned")
    await add_version(db, persona)
    await set_default(db, persona, scope="system")
    session = await make_session(db, user, persona_id=persona.id, persona_locale="de")
    await db.commit()

    response = await client.get(
        f"/api/v1/ai/personas/bootstrap?session_id={session.id}", headers=auth_headers
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["enabled"] is True
    assert body["pinned"]["persona_id"] == str(persona.id)
    assert body["pinned"]["state"] == "ok"
    assert body["pinned"]["persona_locale"] == "de"
    assert "persona_id" in body["default"]


async def test_bootstrap_pinned_deleted_blocks_send_state(client, db, auth_headers):
    await _enable(db)
    user = await _auth_user(db)
    persona = await make_persona(db, name="Deleted", deleted_at=NOW)
    await add_version(db, persona)
    session = await make_session(db, user, persona_id=persona.id)
    await db.commit()

    response = await client.get(
        f"/api/v1/ai/personas/bootstrap?session_id={session.id}", headers=auth_headers
    )
    assert response.status_code == 200
    assert response.json()["pinned"] == "deleted"
