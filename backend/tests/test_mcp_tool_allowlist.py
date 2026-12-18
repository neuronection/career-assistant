"""Career MCP tool allowlist conformance (plan 258 T3.2 / ADR-0085 cl. 14).

The MCP surface is exactly the explicit allowlist: read tools + the
proposal-only ``profile_update``. Excluded mutation/destructive/inference/
budget/external/internal tools stay internal chat-only. Tools, resources
and prompts enumerated over MCP equal the declared registry.
"""

from __future__ import annotations

import inspect

from app.ai.tools import get_tool, list_tools
from app.ai.tools.base import ToolScope
from app.ai.tools.writes import WRITE_TOOLS
from app.services.mcp.tool_allowlist import (
    MCP_EXCLUDED_TOOLS,
    MCP_PROMPTS,
    MCP_PROPOSE_TOOLS,
    MCP_READ_TOOLS,
    MCP_RESOURCE_TEMPLATES,
    MCP_RESOURCE_URIS,
    MCP_TOOL_ALLOWLIST,
    allowed_tools_for_scopes,
    allowlist_rows,
    is_allowed_tool,
    tool_scope,
)
from tests.mcp_probe import mcp_probe, read_token, write_token


def test_allowlist_is_closed_disjoint_and_contains_only_safe_tools():
    allowed = set(MCP_TOOL_ALLOWLIST)
    excluded = set(MCP_EXCLUDED_TOOLS)
    assert allowed.isdisjoint(excluded)
    assert len(MCP_TOOL_ALLOWLIST) == len(allowed)
    assert set(MCP_PROPOSE_TOOLS) == {"profile_update"}
    assert "run_autopilot" not in allowed
    assert "create_career_path" not in allowed
    assert "my_notifications" not in allowed
    assert "application_transition" not in allowed
    assert "cv_ops" not in allowed
    assert "set_application_stage" not in allowed
    assert "add_application_note" not in allowed
    assert "load_skill" not in allowed
    for key in allowed:
        tool = get_tool(key)
        assert tool.kind == "tool"
        assert is_allowed_tool(key)
        if key == "profile_update":
            assert tool.scope is ToolScope.WRITE
            assert tool.hitl is True
            assert tool_scope(key) == "career.propose"
        else:
            assert tool.scope is ToolScope.READ, key
            assert tool_scope(key) == "career.read"


def test_allowlist_rows_and_scope_filter_match_declarations():
    rows = allowlist_rows()
    assert [row["key"] for row in rows] == list(MCP_TOOL_ALLOWLIST)
    assert allowed_tools_for_scopes(["career.read"]) == list(MCP_READ_TOOLS)
    assert allowed_tools_for_scopes(["career.read", "career.propose"]) == list(MCP_TOOL_ALLOWLIST)
    assert allowed_tools_for_scopes([]) == []


def test_registry_enumerates_only_allowlisted_callable_tools():
    registry_keys = {entry["key"] for entry in list_tools() if entry.get("kind") == "tool"}
    assert set(MCP_TOOL_ALLOWLIST) <= registry_keys
    write_only = {tool.key for tool in WRITE_TOOLS if tool.scope is ToolScope.WRITE}
    assert write_only.isdisjoint(MCP_READ_TOOLS)
    assert write_only & set(MCP_TOOL_ALLOWLIST) == {"profile_update"}


async def test_mcp_tools_resources_and_prompts_equal_the_allowlist(
    client, auth_headers, db, monkeypatch
):
    read = await read_token(db, auth_headers)
    async with mcp_probe(db, read, monkeypatch) as probe:
        assert set(await probe.tools()) == set(MCP_READ_TOOLS)
        assert set(await probe.resources()) == set(MCP_RESOURCE_URIS)
        assert await probe.resource_templates() == list(MCP_RESOURCE_TEMPLATES)
        assert set(await probe.prompts()) == set(MCP_PROMPTS)

    write = await write_token(db, auth_headers)
    async with mcp_probe(db, write, monkeypatch) as probe:
        assert set(await probe.tools()) == set(MCP_TOOL_ALLOWLIST)
        assert set(await probe.resources()) == set(MCP_RESOURCE_URIS)
        assert await probe.resource_templates() == list(MCP_RESOURCE_TEMPLATES)
        assert set(await probe.prompts()) == set(MCP_PROMPTS)


async def test_no_mcp_handler_spends_budget_or_invokes_ai_gateway():
    import app.ai.mcp_server as mcp_server

    source = inspect.getsource(mcp_server)
    assert "enforce_budgets" not in source
    assert "ainvoke_structured" not in source
    for key in MCP_EXCLUDED_TOOLS:
        assert key not in MCP_TOOL_ALLOWLIST
