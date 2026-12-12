""": tool registry v2 — schemas, governance, execution, plugins."""

import pytest
from pydantic import BaseModel

from app.ai.tools import (
    AITool,
    get_tool,
    list_tools,
    register_tool,
    reset_registry,
    run_tool,
)
from app.core.errors import DomainError, PermissionDeniedError


@pytest.fixture(autouse=True)
def _clean_registry():
    yield
    reset_registry()


class _EchoInput(BaseModel):
    text: str


async def _echo(db, ctx, args: _EchoInput):
    return {"echo": args.text, "user_id": ctx.user_id}


def test_builtin_registry_declarations():
    listed = {t["key"]: t for t in list_tools()}
    assert set(listed) == {
        "search_jobs",
        "search_postings",
        # — persona skill reader (plan 87a T2)
        "load_skill",
        # — career-path explorer family (plan 125)
        "create_career_path",
        "my_paths",
        "get_posting",
        "similar_postings",
        "my_notifications",
        "run_autopilot",
        "my_autopilot",
        "compare_jobs",
        # — profile digest family (plan 77)
        "my_profile_digest",
        "my_experience",
        "my_skills",
        "my_education",
        # — read-before-edit family (plan 99)
        "read_profile_item",
        "read_profile_section",
        # — CV builder copilot family
        "cv_read_state",
        "cv_review_visual",
        "cv_set_template",
        "cv_apply_theme",
        "cv_update_design",
        "cv_set_context",
        "cv_set_doc_options",
        "cv_add_block",
        "cv_remove_block",
        "cv_move_block",
        "cv_update_block_props",
        "cv_set_override",
        "cv_set_bullets",
        "read_cv_items",
        # — CV synth variant family (plan 62)
        "cv_synth_list",
        "cv_synth_read",
        "cv_synth_generate",
        "cv_synth_update",
        # — chat-audience variant management (plan 104)
        "variant_list",
        "variant_pin",
        # — applications tracker (plan 116)
        "my_applications",
        "my_application_timeline",
        "my_deadlines",
        "set_application_stage",
        "add_application_note",
        # — read parity: saved searches, market, fit (plan 119.1)
        "my_saved_searches",
        "market_trend",
        "my_fit_breakdown",
        # — MCP write surface (plan 119.4; cards only, never direct writes)
        "profile_update",
        "application_transition",
        "cv_ops",
        # — web tools family (plan 80)
        "web_search",
        "fetch_url",
        "github_repo",
        # — HITL capability rows (ADR-0015, non-callable)
        "propose_profile_edits",
    }
    assert all(t["builtin"] for t in listed.values())
    non_cv = {k: t for k, t in listed.items() if not k.startswith("cv_") and t["kind"] == "tool"}
    assert all(
        t["scope"] == "read"
        for k, t in non_cv.items()
        if k
        not in (
            "my_notifications",
            "variant_pin",
            "set_application_stage",
            "add_application_note",
            "profile_update",
            "application_transition",
            "cv_ops",
        )
    )
    assert non_cv["my_notifications"]["scope"] == "write"
    assert non_cv["profile_update"]["scope"] == "write"
    assert non_cv["profile_update"]["hitl"] is True
    assert non_cv["application_transition"]["risk_class"] == "destructive"
    assert listed["cv_ops"]["risk_class"] == "destructive"
    assert non_cv["variant_pin"]["scope"] == "write"
    assert non_cv["set_application_stage"]["scope"] == "write"
    assert non_cv["add_application_note"]["scope"] == "write"
    assert listed["cv_read_state"]["scope"] == "read"
    assert listed["cv_review_visual"]["scope"] == "read"
    # Plan 107: the visual review serves the general chat too
    assert "chat" in listed["cv_review_visual"]["audiences"]
    assert "chat" in listed["read_cv_items"]["audiences"]
    assert "cv_builder" not in listed["read_cv_items"]["audiences"]
    assert listed["cv_set_bullets"]["audiences"] == ["cv_builder"]
    assert all(
        listed[key]["scope"] == "write"
        for key in listed
        if key.startswith("cv_")
        and key
        not in (
            "cv_read_state",
            "cv_review_visual",
            "cv_synth_list",
            "cv_synth_read",
            "read_cv_items",
        )
    )
    assert listed["search_postings"]["requires_user"] is True
    assert listed["run_autopilot"]["requires_user"] is True
    assert listed["my_autopilot"]["requires_user"] is True
    capability = listed["propose_profile_edits"]
    assert capability["kind"] == "capability"
    assert capability["hitl"] is True
    assert all(t["kind"] == "tool" for k, t in listed.items() if k != "propose_profile_edits")
    for key, entry in listed.items():
        schema = entry["input_schema"]
        assert schema.get("type") == "object", key
        if entry["kind"] == "tool":
            assert schema.get("properties"), key


def test_get_tool_rejects_unknown():
    with pytest.raises(DomainError, match="Unknown tool"):
        get_tool("nope")


async def test_capability_rows_never_execute(db):
    with pytest.raises(DomainError, match="Not a callable tool"):
        await run_tool(db, "propose_profile_edits", "user-1", {})


async def test_tools_endpoint_capabilities_opt_in(client, auth_headers):
    default = (await client.get("/api/v1/ai/tools", headers=auth_headers)).json()
    assert all(t["kind"] == "tool" for t in default)
    assert "propose_profile_edits" not in {t["key"] for t in default}

    with_caps = (
        await client.get(
            "/api/v1/ai/tools",
            params={"include_capabilities": True},
            headers=auth_headers,
        )
    ).json()
    keys = {t["key"] for t in with_caps}
    assert "propose_profile_edits" in keys
    cap = next(t for t in with_caps if t["key"] == "propose_profile_edits")
    assert cap["kind"] == "capability"
    assert cap["hitl"] is True


async def test_tools_endpoint_bindable_filter_matches_the_chat_bind_set(client, auth_headers):
    """The chat's "tools the assistant can use" dialog must list what the
    LLM actually binds — the chat allowlist + HITL capability rows — not
    the whole copilot registry (block/override editors never bind)."""
    from app.ai.tools.langchain import main_chat_tool_keys

    rows = (
        await client.get(
            "/api/v1/ai/tools",
            params={"include_capabilities": True, "bindable_only": True},
            headers=auth_headers,
        )
    ).json()
    keys = {r["key"] for r in rows}
    bindable = set(main_chat_tool_keys())
    for entry in keys:
        assert entry in bindable or entry == "propose_profile_edits"
    assert "cv_read_state" in keys, "the chat CV allowlist is visible"
    assert "cv_add_block" not in keys, "builder-only editors stay out"
    assert "cv_set_override" not in keys
    assert "propose_profile_edits" in keys, "the HITL capability row rides"


async def test_run_tool_validates_and_passes_user(db):
    result = await run_tool(db, "search_jobs", None, {"query": "nurse"})
    assert isinstance(result, list)
    with pytest.raises(DomainError, match="Invalid input for tool search_jobs"):
        await run_tool(db, "search_jobs", None, {"limit": 3})


async def test_run_tool_clamps_prose_query(db):
    """A chat-sentence query over the cap is truncated, not fatal (one
    sloppy model call must never kill the turn with `send_failed`)."""
    result = await run_tool(db, "search_jobs", None, {"query": "data science " * 30})
    assert isinstance(result, list)


async def test_run_tool_enforces_requires_user(db):
    with pytest.raises(PermissionDeniedError, match="requires a signed-in user"):
        await run_tool(db, "search_postings", None, {"query": "python"})
    # Read-only tool without the flag works unscoped:
    assert await run_tool(db, "get_posting", None, {"ref": "ABCD2345"}) is not None


async def test_registered_plugin_executes(db):
    tool = AITool(
        key="echo",
        title="Echo",
        description="test tool",
        input_model=_EchoInput,
        handler=_echo,
        requires_user=True,
    )
    register_tool(tool)
    assert (await run_tool(db, "echo", "user-1", {"text": "hi"}))["echo"] == "hi"


async def test_get_posting_error_shape(db):
    result = await run_tool(db, "get_posting", None, {"ref": "ZZZZZZZZ"})
    assert "error" in result


async def test_compare_jobs_tool_grounds_on_catalog(
    db, auth_headers, profile_ready, seeded_catalog
):
    from sqlalchemy import select

    from app.models.user_model import User

    user = (
        (await db.execute(select(User).where(User.email == "student@example.com")))
        .scalars()
        .first()
    )
    result = await run_tool(
        db,
        "compare_jobs",
        user.id,
        {"refs": ["software-developer", "nurse"]},
    )
    entries = result["comparison"]
    assert [e["code"] for e in entries] == ["software-developer", "nurse"]
    for entry in entries:
        assert 0 <= entry["fit_score"] <= 10
        assert "skills" in entry["dimensions"]
        assert entry["education_level"]
        assert entry["demand_outlook"]
    assert "not found" not in result.get("error", "")


async def test_compare_jobs_tool_validates_and_reports_unknown(db):
    with pytest.raises(PermissionDeniedError, match="requires a signed-in user"):
        await run_tool(db, "compare_jobs", None, {"refs": ["a", "b"]})
    with pytest.raises(DomainError, match="Invalid input for tool compare_jobs"):
        await run_tool(db, "compare_jobs", "user-1", {"refs": ["only-one"]})
    result = await run_tool(db, "compare_jobs", "user-1", {"refs": ["ghost-job", "also-ghost"]})
    assert "error" in result


async def test_notification_write_flow_through_registry(db, kinds):
    """The write-scope tool really mutes through the registry path."""
    from nx_auth.passwords import hash_password
    from sqlalchemy import select

    from app.models.engagement_model import NotificationKind, NotificationKindPref
    from app.models.user_model import User

    kind = (
        (await db.execute(select(NotificationKind).where(NotificationKind.mutable.is_(True))))
        .scalars()
        .first()
    )
    user = User(email="tool-mute@example.com", password_hash=hash_password("pw123456"))
    db.add(user)
    await db.commit()
    await db.refresh(user)

    # D20: muting a notification pref is state-changing — the registry
    # funnel requires the user's catalog grant before the write runs.
    from app.ai.tools.grants import grant

    await grant(db, user.id, "my_notifications")

    result = await run_tool(
        db,
        "my_notifications",
        user.id,
        {"message": f"mute {kind.key.replace('_', ' ')} please"},
    )
    assert "muted" in result
    pref = (
        (
            await db.execute(
                select(NotificationKindPref).where(
                    NotificationKindPref.user_id == user.id,
                    NotificationKindPref.kind_id == kind.id,
                )
            )
        )
        .scalars()
        .first()
    )
    assert pref is not None and pref.enabled is False


def test_plugin_allowlist_gates_entry_points(monkeypatch):
    """Entry-point tools register only when allowlisted (connector pattern)."""
    from importlib import metadata as importlib_metadata

    class _FakeEP:
        name = "echo"

        def load(self):
            # entry points resolve to a callable; the registry calls it once
            return lambda: AITool(
                key="echo",
                title="Echo",
                description="plugin",
                input_model=_EchoInput,
                handler=_echo,
            )

    monkeypatch.setattr(
        importlib_metadata,
        "entry_points",
        lambda group: [_FakeEP()] if group == "career_assistant.tools" else [],
    )
    reset_registry()
    assert all(t["key"] != "echo" for t in list_tools())

    from app.core.config import settings

    monkeypatch.setattr(settings, "tool_plugins_allowlist", ["echo"])
    reset_registry()
    assert any(t["key"] == "echo" for t in list_tools())
