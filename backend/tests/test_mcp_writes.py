"""MCP proposal-only write scope and redacted audit (plan 258 T3.2).

Only ``profile_update`` is exposed as a write-like capability and it is a
Class-B ``ProfileProposal`` card (``hitl=True``): it never mutates user data
directly. Destructive cards, direct mutations, inference/budget tools and
CV AI generation stay internal chat-only. Audit rows and logs carry only
redacted arguments (ids/counts/enums/digests — never raw free text).
"""

import logging
from uuid import UUID

import pytest
from sqlalchemy import select

from app.models.ai_model import AIGeneration
from app.models.enums import AITaskType
from app.models.mcp_binding_model import McpAuditEvent
from app.models.profile_proposal_model import ProfileProposal
from app.services.admin import mcp_tokens
from app.services.mcp.audit import redact_args
from app.services.profile_proposal_service import ProfileProposalService
from tests.conftest import _uid
from tests.mcp_probe import mcp_probe, read_token, tool_payload, write_token


async def test_propose_tools_are_scope_and_policy_gated(client, auth_headers, db, monkeypatch):
    token = await read_token(db, auth_headers)
    async with mcp_probe(db, token, monkeypatch) as probe:
        assert "profile_update" not in await probe.tools()

    write = await write_token(db, auth_headers)
    async with mcp_probe(db, write, monkeypatch) as probe:
        tools = set(await probe.tools())
    assert "profile_update" in tools
    assert "application_transition" not in tools
    assert "cv_ops" not in tools
    assert "my_notifications" not in tools
    assert "run_autopilot" not in tools

    await mcp_tokens.set_propose_enabled(db, False)
    await db.commit()
    async with mcp_probe(db, write, monkeypatch) as probe:
        assert "profile_update" not in await probe.tools()


async def test_read_token_cannot_call_a_propose_tool(client, auth_headers, db, monkeypatch):
    token = await read_token(db, auth_headers)
    async with mcp_probe(db, token, monkeypatch) as probe:
        result = await probe.call("profile_update", {"kind": "user_skill", "action": "create"})
    assert (result.get("result") or {}).get("isError") is True or "error" in result


async def test_profile_update_emits_a_real_class_b_profile_card(
    client, auth_headers, db, profile_ready, seeded_catalog, monkeypatch
):
    token = await write_token(db, auth_headers, label="Profile Client")
    async with mcp_probe(db, token, monkeypatch) as probe:
        response = await probe.call(
            "profile_update",
            {
                "kind": "user_skill",
                "action": "create",
                "payload": {"skill_key": "programming", "level": 4},
            },
        )
    payload = tool_payload(response)
    assert payload["status"] == "awaiting_approval"

    proposal = (
        (
            await db.execute(
                select(ProfileProposal).where(ProfileProposal.id == UUID(payload["proposal_id"]))
            )
        )
        .scalars()
        .one()
    )
    assert proposal.kind == "user_skill"
    assert proposal.source == "mcp"
    assert proposal.origin["channel"] == "mcp"
    assert proposal.origin["token_label"] == "Profile Client"
    assert proposal.origin["binding_id"]
    assert proposal.origin["request_id"]
    assert proposal.status == "pending"


async def test_destructive_tools_are_not_registered_over_mcp(client, auth_headers, db, monkeypatch):
    token = await write_token(db, auth_headers, label="CLI")
    async with mcp_probe(db, token, monkeypatch) as probe:
        for key in (
            "application_transition",
            "cv_ops",
            "set_application_stage",
            "add_application_note",
            "my_notifications",
            "run_autopilot",
        ):
            result = await probe.call(key, {})
            assert (result.get("result") or {}).get("isError") is True or "error" in result, key


async def test_proposal_card_resolves_through_the_service(
    client, auth_headers, db, profile_ready, seeded_catalog, monkeypatch
):
    token = await write_token(db, auth_headers, label="Resolve CLI")
    async with mcp_probe(db, token, monkeypatch) as probe:
        response = await probe.call(
            "profile_update",
            {
                "kind": "user_skill",
                "action": "create",
                "payload": {"skill_key": "programming", "level": 3},
            },
        )
    payload = tool_payload(response)
    proposal = (
        (
            await db.execute(
                select(ProfileProposal).where(ProfileProposal.id == UUID(payload["proposal_id"]))
            )
        )
        .scalars()
        .one()
    )
    resolved, _applied, _already = await ProfileProposalService(db).approve(
        UUID(_uid(auth_headers)), proposal.id
    )
    assert resolved.status == "approved"


async def test_audit_args_are_redacted_and_never_raw_content(
    client, auth_headers, db, seeded_catalog, caplog, monkeypatch
):
    sentinel = "SENTINEL_PROFILE_SECRET_9f8e7d6c"
    token = await read_token(db, auth_headers, label="Audit CLI")
    with caplog.at_level(logging.INFO):
        async with mcp_probe(db, token, monkeypatch) as probe:
            await probe.call("search_jobs", {"query": sentinel})

    audit = (
        (
            await db.execute(
                select(AIGeneration).where(
                    AIGeneration.task_type == AITaskType.MCP_TOOL_CALL.value,
                    AIGeneration.prompt == "mcp-server:Audit CLI:search_jobs",
                )
            )
        )
        .scalars()
        .one()
    )
    assert audit.status == "ok"
    assert audit.prompt == "mcp-server:Audit CLI:search_jobs"
    output = audit.output or {}
    assert output["tool"] == "search_jobs"
    assert output["request_id"]
    rendered = str(output)
    assert sentinel not in rendered
    assert "sha256" in str(output.get("args"))
    assert sentinel not in caplog.text
    event = (await db.execute(select(McpAuditEvent))).scalars().one()
    assert event.tool_key == "search_jobs"
    assert event.outcome == "ok"
    assert sentinel not in str(event.args_redacted)
    assert "sha256" in str(event.args_redacted)


def test_redact_args_keeps_safe_ids_and_digests_free_text():
    sentinel = "private resume paragraph"
    redacted = redact_args(
        {
            "application_id": "11111111-1111-1111-1111-111111111111",
            "limit": 5,
            "stage": "interview",
            "payload": {"description": sentinel},
            "note": sentinel,
        }
    )
    assert redacted["application_id"] == "11111111-1111-1111-1111-111111111111"
    assert redacted["limit"] == 5
    assert redacted["stage"] == "interview"
    assert sentinel not in str(redacted)
    assert redacted["payload"]["sha256"]
    assert redacted["note"]["sha256"]


@pytest.mark.parametrize(
    "tool_key,args",
    [
        (
            "profile_update",
            {
                "kind": "user_skill",
                "action": "create",
                "payload": {"skill_key": "programming", "level": 3},
            },
        ),
        ("run_autopilot", {"ref": "goal-1"}),
        ("my_notifications", {"message": "mute"}),
    ],
)
async def test_excluded_or_proposal_policy_has_no_direct_mutation_path(
    client, auth_headers, db, profile_ready, seeded_catalog, monkeypatch, tool_key, args
):
    token = await write_token(db, auth_headers, label="Boundary")
    async with mcp_probe(db, token, monkeypatch) as probe:
        response = await probe.call(tool_key, args)
    payload = response.get("result") or {}
    if tool_key == "profile_update":
        assert payload.get("isError") is not True
        assert "proposal_id" in tool_payload(response)
    else:
        assert payload.get("isError") is True or "error" in response
