"""Plan 87a T2: tool intersection, always-on union and executor re-check."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import BaseModel

from app.ai.agents.chatbot import prepare_chat_prompt
from app.ai.personas.service import resolve_turn_persona
from app.ai.personas.tool_policy import (
    PersonaToolUnavailableError,
    resolve_tool_policy,
    validate_tool_rules,
)
from app.ai.tools import register_tool, reset_registry, run_tool
from app.ai.tools.base import AITool, ToolRiskClass, ToolScope
from app.core.errors import PermissionDeniedError
from tests.persona_factory import (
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


class _NoArgs(BaseModel):
    pass


async def _noop(db, ctx, args):
    return {"ok": True}


@pytest.fixture
def state_tool():
    tool = AITool(
        key="test_state_tool",
        title="Test state tool",
        description="state-changing test tool",
        input_model=_NoArgs,
        handler=_noop,
        scope=ToolScope.WRITE,
        risk_class=ToolRiskClass.STATE_CHANGING,
    )
    register_tool(tool)
    yield tool
    reset_registry()


def _keys(result) -> set[str]:
    return set(result.bound)


def _reasons(result) -> dict[str, str]:
    return {item["tool_key"]: item["reason"] for item in result.dropped}


def test_persona_allow_rule_closes_the_set():
    result = resolve_tool_policy(persona_rules=[{"tool_key": "search_jobs", "mode": "allow"}])
    assert "search_jobs" in _keys(result)
    assert "search_postings" not in _keys(result)
    assert _reasons(result)["search_postings"] == "persona_allowlist_closed"


def test_persona_deny_only_narrows():
    result = resolve_tool_policy(persona_rules=[{"tool_key": "search_jobs", "mode": "deny"}])
    assert "search_jobs" not in _keys(result)
    assert _reasons(result)["search_jobs"] == "persona_deny"
    assert "search_postings" in _keys(result)


def test_hitl_state_changing_runs_without_grant():
    result = resolve_tool_policy(
        persona_rules=[{"tool_key": "profile_update", "mode": "allow"}],
        granted=set(),
    )
    assert "profile_update" in _keys(result)


def test_grant_escalation_denied(state_tool):
    result = resolve_tool_policy(
        persona_rules=[{"tool_key": "test_state_tool", "mode": "allow"}],
        granted=set(),
    )
    assert "test_state_tool" not in _keys(result)
    assert _reasons(result)["test_state_tool"] == "grant_missing"


def test_locked_and_closed_allowlists_apply():
    locked = resolve_tool_policy(
        policy_sets=[
            {
                "scope": "system",
                "allowlist_mode": "open",
                "rules": [{"tool_key": "search_jobs", "decision": "deny", "locked": True}],
            }
        ]
    )
    assert "search_jobs" not in _keys(locked)
    assert _reasons(locked)["search_jobs"] == "locked_deny"

    closed = resolve_tool_policy(
        policy_sets=[
            {
                "scope": "system",
                "allowlist_mode": "closed",
                "rules": [{"tool_key": "search_jobs", "decision": "allow", "locked": False}],
            }
        ]
    )
    assert "search_jobs" in _keys(closed)
    assert _reasons(closed)["search_postings"] == "allowlist_closed"


def test_always_on_union_is_not_persona_selectable():
    result = resolve_tool_policy(
        include_load_skill=True,
        persona_rules=[{"tool_key": "load_skill", "mode": "deny"}],
    )
    assert "load_skill" in _keys(result)
    assert any("always-on tool 'load_skill'" in warning for warning in result.warnings)

    without = resolve_tool_policy(include_load_skill=False)
    assert "load_skill" not in _keys(without)


def test_ask_user_and_tool_search_absent():
    from app.ai.tools.registry import list_tools

    keys = {entry["key"] for entry in list_tools()}
    assert "ask_user" not in keys
    assert "tool_search" not in keys


async def test_stale_tool_rule_never_closes_or_breaks_the_turn(db):
    await enable_flag(db)
    user = await make_user(db)
    persona = await make_persona(db)
    version = await add_version(db, persona)
    await add_tool_rule(db, version, "ghost", "allow")
    await set_default(db, persona, scope="system")
    session = await make_session(db, user)

    resolved = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")
    assert resolved is not None
    assert "ghost" not in resolved.bound_tool_keys
    assert resolved.unavailable_tool_keys == ("ghost",)
    assert any("ghost" in warning for warning in resolved.warnings)


async def test_executor_denies_a_tool_outside_the_bound_set(db):
    user = await make_user(db)
    with pytest.raises(PermissionDeniedError):
        await run_tool(
            db,
            "search_jobs",
            user.id,
            {"query": "python"},
            bound_tool_keys=set(),
        )


async def test_deterministic_pre_llm_tools_respect_the_bound_set(db, monkeypatch):
    user = await make_user(db)
    calls: list[str] = []

    async def spy(db_, name, user_id, args=None, **kwargs):
        calls.append(name)
        return None

    monkeypatch.setattr("app.ai.tools.run_tool", spy)
    prompt, metadata = await prepare_chat_prompt(
        db,
        profile_summary="",
        history=[],
        message="hello there",
        user_id=user.id,
        bound_tool_keys=set(),
    )
    assert calls == []
    assert metadata["tools"] == []
    assert isinstance(prompt, str)

    await prepare_chat_prompt(
        db,
        profile_summary="",
        history=[],
        message="hello there",
        user_id=user.id,
        bound_tool_keys={"search_jobs"},
    )
    assert "search_jobs" in calls


async def test_destructive_card_outside_the_frozen_set_is_rejected(db):
    user = await make_user(db)
    with pytest.raises(PermissionDeniedError):
        await run_tool(
            db,
            "application_transition",
            user.id,
            {},
            bound_tool_keys={"search_jobs"},
        )


def test_validate_tool_rules_is_a_typed_422():
    with pytest.raises(PersonaToolUnavailableError) as excinfo:
        validate_tool_rules([{"tool_key": "ghost", "mode": "allow"}])
    assert excinfo.value.code == "tool_unavailable"
    assert excinfo.value.as_detail() == {
        "code": "tool_unavailable",
        "key": "ghost",
        "reason": "unavailable",
    }


async def test_load_skill_reads_only_the_advertised_frozen_skills(db):
    user = await make_user(db)
    result = await run_tool(
        db,
        "load_skill",
        user.id,
        {"skill_key": "cv-tips"},
        skill_keys=frozenset({"cv-tips"}),
        skill_instructions={"cv-tips": "Use concrete verbs."},
    )
    assert result == {"skill_key": "cv-tips", "instructions": "Use concrete verbs."}

    with pytest.raises(PermissionDeniedError):
        await run_tool(
            db,
            "load_skill",
            user.id,
            {"skill_key": "unadvertised"},
            skill_keys=frozenset({"cv-tips"}),
        )


async def test_available_skill_binds_load_skill_and_always_skill_never_widens(db):
    await enable_flag(db)
    user = await make_user(db)
    persona = await make_persona(db)
    version = await add_version(db, persona)
    pack = await make_skill_pack(db, key="cv-tips", tool_keys=[])
    await add_skill_default(
        db, version, "cv-tips", activation="available", skill_version_id=pack.id
    )
    await set_default(db, persona, scope="system")
    session = await make_session(db, user)

    resolved = await resolve_turn_persona(db, session=session, user=user, now=NOW, locale="en")
    assert resolved is not None
    assert "load_skill" in resolved.bound_tool_keys
    assert resolved.always_on_infrastructure == ("load_skill",)
    assert resolved.skill_keys == frozenset({"cv-tips"})
    assert resolved.skill_instructions["cv-tips"] == pack.instructions
