"""Plan 87a T2: resolution, default chain, composition order and identity."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest

from app.ai.agents.prompts import CHATBOT, CHATBOT_BASE, CHATBOT_CAPABILITIES_FULL, CHATBOT_TRAILING
from app.ai.personas.composition import compose_chat_system, prompt_version_for_bound
from app.ai.personas.service import (
    PersonaUnavailableError,
    compose_system_for_persona,
    resolve_turn_persona,
)
from app.ai.prompt_versions import (
    PERSONA_SUBSET_PROMPT_VERSIONS,
    PROMPT_VERSIONS,
    persona_prompt_version,
)
from app.ai.tools.langchain import full_chat_set
from app.models.enums import AITaskType
from tests.persona_factory import (
    add_locale,
    add_skill_default,
    add_tool_rule,
    add_version,
    clean_personas,  # noqa: F401 - pytest fixture registered via pytestmark
    enable_flag,
    make_persona,
    make_session,
    make_skill_pack,
    make_user,
    set_default,
)

NOW = datetime(2026, 12, 11, 9, 30, tzinfo=UTC)

pytestmark = pytest.mark.usefixtures("clean_personas")


def test_split_reassembles_chatbot_byte_identically():
    assert CHATBOT == CHATBOT_BASE + CHATBOT_CAPABILITIES_FULL + CHATBOT_TRAILING


def test_full_binding_prompt_byte_identical():
    assert compose_chat_system(bound_tool_keys=full_chat_set()) == CHATBOT
    assert compose_chat_system(base=CHATBOT, bound_tool_keys=full_chat_set()) == CHATBOT
    assert prompt_version_for_bound(full_chat_set()) == "v14"
    assert prompt_version_for_bound(None) == "v14"


def test_always_on_infrastructure_is_not_a_product_capability():
    """Full optional set + `load_skill` is still the full-set prompt path."""
    full_with_infra = full_chat_set() | {"load_skill"}
    assert compose_chat_system(bound_tool_keys=full_with_infra) == CHATBOT
    assert prompt_version_for_bound(full_with_infra) == "v14"
    # The actual bind/execute set keeps the infrastructure key.
    assert "load_skill" in full_with_infra
    assert prompt_version_for_bound(full_chat_set() - {"search_jobs"}) == "v15"


async def test_available_skill_with_full_tool_set_keeps_the_full_prompt_version(db):
    from app.ai.tools.langchain import main_chat_tool_keys
    from app.models.tool_grant_model import UserToolGrant

    await enable_flag(db)
    user = await make_user(db)
    for key in main_chat_tool_keys():
        db.add(UserToolGrant(user_id=user.id, tool_key=key))
    await db.flush()
    persona = await make_persona(db)
    version = await add_version(db, persona)
    await make_skill_pack(db, key="cv-tips")
    await add_skill_default(db, version, "cv-tips", activation="available")
    await set_default(db, persona, scope="system")
    session = await make_session(db, user)

    resolved = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")
    assert resolved is not None
    assert "load_skill" in resolved.bound_tool_keys
    assert set(resolved.bound_tool_keys) - {"load_skill"} == full_chat_set()
    assert resolved.prompt_version == "v14"
    system = compose_system_for_persona(resolved)
    assert CHATBOT_CAPABILITIES_FULL in system
    assert "NOT available in this conversation" not in system


def test_subset_capability_section_names_bound_tools():
    prompt = compose_chat_system(bound_tool_keys={"search_jobs", "my_experience"})
    assert prompt != CHATBOT
    assert "Search catalog jobs" in prompt
    assert "(`search_jobs`)" in prompt
    assert "(`my_experience`)" in prompt
    assert "NOT available in this conversation" in prompt
    # The procedural/grounding text survives a subset rewrite.
    assert "HOW TO HANDLE A REQUEST" in prompt


def test_subset_prompt_bumps_prompt_version():
    """The base/full-set version is unchanged; only the subset path re-blesses."""
    assert PROMPT_VERSIONS[AITaskType.CHAT.value] == 14
    assert PERSONA_SUBSET_PROMPT_VERSIONS[AITaskType.CHAT.value] == 15
    assert persona_prompt_version(AITaskType.CHAT.value, subset=False) == "v14"
    assert persona_prompt_version(AITaskType.CHAT.value, subset=True) == "v15"
    assert prompt_version_for_bound(full_chat_set()) == "v14"
    assert prompt_version_for_bound({"search_jobs"}) == "v15"
    subset = compose_chat_system(bound_tool_keys={"search_jobs"})
    assert subset != CHATBOT


def test_subset_generator_does_not_mutate_base_or_full_prose():
    base_before = CHATBOT_BASE
    full_before = CHATBOT_CAPABILITIES_FULL
    chatbot_before = CHATBOT
    # Subset composition in between must leave every module constant intact.
    compose_chat_system(bound_tool_keys={"search_jobs"})
    assert base_before == CHATBOT_BASE
    assert full_before == CHATBOT_CAPABILITIES_FULL
    assert chatbot_before == CHATBOT
    assert compose_chat_system(bound_tool_keys=full_chat_set()) == CHATBOT


async def test_resolved_persona_records_subset_version(db):
    await enable_flag(db)
    user = await make_user(db)
    persona = await make_persona(db)
    version = await add_version(db, persona)
    await add_tool_rule(db, version, "search_jobs", "deny")
    await set_default(db, persona, scope="system")
    session = await make_session(db, user)

    resolved = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")
    assert resolved is not None
    assert set(resolved.bound_tool_keys) != full_chat_set()
    assert resolved.prompt_version == "v15"
    assert resolved.prompt_version == prompt_version_for_bound(set(resolved.bound_tool_keys))


async def test_flag_off_composition_byte_identical(db):
    user = await make_user(db)
    session = await make_session(db, user)
    assert await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en") is None
    assert compose_chat_system(base=CHATBOT, bound_tool_keys=None) == CHATBOT


async def test_default_chain_user_then_system_then_builtin(db):
    await enable_flag(db)
    user = await make_user(db)
    user_persona = await make_persona(db, name="Mine", scope="user", user_id=user.id)
    await add_version(db, user_persona)
    await set_default(db, user_persona, scope="user", user_id=user.id)
    system_persona = await make_persona(db, name="Org")
    await add_version(db, system_persona)
    await set_default(db, system_persona, scope="system")
    builtin = await make_persona(db, name="General", seed_key="career-general")
    await add_version(db, builtin)
    session = await make_session(db, user)

    resolved = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")
    assert resolved is not None and resolved.persona_id == user_persona.id

    # Remove the user default → system.
    from sqlalchemy import delete

    from app.models.persona_model import AIPersonaDefault

    await db.execute(delete(AIPersonaDefault).where(AIPersonaDefault.user_id == user.id))
    await db.flush()
    resolved = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")
    assert resolved is not None and resolved.persona_id == system_persona.id

    # Remove the system default → built-in seed.
    await db.execute(delete(AIPersonaDefault))
    await db.flush()
    resolved = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")
    assert resolved is not None and resolved.persona_id == builtin.id


async def test_locked_system_default_wins_over_user_default(db):
    await enable_flag(db)
    user = await make_user(db)
    user_persona = await make_persona(db, name="Mine", scope="user", user_id=user.id)
    await add_version(db, user_persona)
    await set_default(db, user_persona, scope="user", user_id=user.id)
    locked = await make_persona(db, name="Locked org")
    await add_version(db, locked)
    await set_default(db, locked, scope="system", locked=True)
    session = await make_session(db, user)

    resolved = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")
    assert resolved is not None and resolved.persona_id == locked.id


async def test_locale_fallback_source_text_no_raw_key(db):
    await enable_flag(db)
    user = await make_user(db)
    persona = await make_persona(db, name="General guide")
    version = await add_version(db, persona, default_locale="en")
    await set_default(db, persona, scope="system")
    session = await make_session(db, user)

    resolved = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="de")
    assert resolved is not None
    assert resolved.locale == "en"
    assert resolved.persona_name == "General guide"
    assert resolved.persona_name != "persona.name"

    await add_locale(db, version, locale="de", name="Allgemeiner Leitfaden")
    resolved = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="de")
    assert resolved is not None and resolved.persona_name == "Allgemeiner Leitfaden"


async def test_same_persona_last_good_fallback(db):
    await enable_flag(db)
    user = await make_user(db)
    persona = await make_persona(db)
    version = await add_version(db, persona)
    persona.current_version_id = uuid.uuid4()  # dangling pinned version
    await db.flush()
    await set_default(db, persona, scope="system")
    session = await make_session(db, user)

    resolved = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")
    assert resolved is not None
    assert resolved.version_id == version.id
    assert resolved.fallback_from == "version"
    assert resolved.fallback_to == "latest_published"
    assert resolved.rendered_overlay == version.prompt_template


async def test_unreadable_overlay_falls_back_to_base(db):
    await enable_flag(db)
    user = await make_user(db)
    persona = await make_persona(db)
    await add_version(db, persona, prompt_template="{{ unknown_token }}")
    await set_default(db, persona, scope="system")
    session = await make_session(db, user)

    resolved = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")
    assert resolved is not None
    assert resolved.rendered_overlay == ""
    assert resolved.fallback_from == "overlay"
    assert resolved.fallback_to == "base"
    # The code-owned base still composes; the prompt is never empty.
    system = compose_system_for_persona(resolved)
    assert CHATBOT_BASE.strip() in system


async def test_archived_persona_keeps_existing_chat_but_default_skips_it(db):
    await enable_flag(db)
    user = await make_user(db)
    archived = await make_persona(db, name="Archived", status="archived")
    await add_version(db, archived)
    builtin = await make_persona(db, name="General", seed_key="career-general")
    await add_version(db, builtin)

    pinned = await make_session(db, user, persona_id=archived.id)
    resolved = await resolve_turn_persona(db, session=pinned, user=user, now=NOW, locale="en")
    assert resolved is not None and resolved.persona_id == archived.id

    fresh = await make_session(db, user)
    resolved = await resolve_turn_persona(db, session=fresh, user=user, now=NOW, locale="en")
    assert resolved is not None and resolved.persona_id == builtin.id


async def test_deleted_pinned_persona_blocks_the_send(db):
    await enable_flag(db)
    user = await make_user(db)
    persona = await make_persona(db, deleted_at=NOW)
    await add_version(db, persona)
    session = await make_session(db, user, persona_id=persona.id)
    with pytest.raises(PersonaUnavailableError):
        await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")


async def test_content_hashes_bound_keys_and_cache(db):
    await enable_flag(db)
    user = await make_user(db)
    persona = await make_persona(db)
    version = await add_version(db, persona)
    await set_default(db, persona, scope="system")
    session = await make_session(db, user)
    cache = {}

    first = await resolve_turn_persona(
        db, session=session, user=user, now=NOW, locale="en", cache=cache
    )
    second = await resolve_turn_persona(
        db, session=session, user=user, now=NOW, locale="en", cache=cache
    )
    assert first is not None and first is second
    assert first.content_hash == version.content_hash
    assert len(first.tool_policy_hash) == 64
    assert list(first.bound_tool_keys) == sorted(first.bound_tool_keys)
    assert "search_jobs" in first.bound_tool_keys
    assert "load_skill" not in first.bound_tool_keys


async def test_flag_on_without_defaults_keeps_the_product_base(db):
    await enable_flag(db)
    user = await make_user(db)
    session = await make_session(db, user)
    resolved = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")
    assert resolved is not None
    assert resolved.persona_id is None
    assert resolved.rendered_overlay == ""
    system = compose_system_for_persona(resolved)
    assert "Career Assistant" in system
