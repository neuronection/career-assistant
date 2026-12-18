"""Explicit Career MCP capability allowlist (plan 258 T3.2 / ADR-0085 cl. 14).

Only tools in this closed registry are projected over MCP. It intentionally
excludes inference/budget tools (``run_autopilot``, ``create_career_path``),
direct mutations (``my_notifications``, ``set_application_stage``,
``add_application_note``), destructive multi-step cards (``application_transition``,
``cv_ops``), CV AI/vision generation, external network tools, internal skills
(``load_skill``) and every direct write/approve surface. The one proposal
entry, ``profile_update``, is Class-B ``ProfileProposal`` only (``hitl=True``)
and requires the closed ``career.propose`` scope.
"""

from __future__ import annotations

from typing import Any

#: Closed read tool keys exposed over MCP.
MCP_READ_TOOLS: tuple[str, ...] = (
    "search_jobs",
    "search_postings",
    "get_posting",
    "similar_postings",
    "my_paths",
    "my_autopilot",
    "compare_jobs",
    "my_profile_digest",
    "my_experience",
    "my_skills",
    "my_education",
    "read_profile_item",
    "read_profile_section",
    "my_applications",
    "my_application_timeline",
    "my_deadlines",
    "my_saved_searches",
    "market_trend",
    "my_fit_breakdown",
    "cv_read_state",
    "read_cv_items",
    "cv_synth_list",
    "cv_synth_read",
    "variant_list",
)

#: Proposal-only write-like capability (Class-B card; no direct mutation).
MCP_PROPOSE_TOOLS: tuple[str, ...] = ("profile_update",)

#: The complete closed allowlist projected by the MCP server.
MCP_TOOL_ALLOWLIST: tuple[str, ...] = (*MCP_READ_TOOLS, *MCP_PROPOSE_TOOLS)

#: Explicitly excluded keys (tests assert these never appear over MCP).
MCP_EXCLUDED_TOOLS: tuple[str, ...] = (
    "run_autopilot",
    "create_career_path",
    "my_notifications",
    "application_transition",
    "cv_ops",
    "set_application_stage",
    "add_application_note",
    "cv_review_visual",
    "cv_synth_generate",
    "cv_synth_update",
    "variant_pin",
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
    "web_search",
    "fetch_url",
    "github_repo",
    "load_skill",
)

#: Resources + templates exposed by the MCP server (bound read scope only).
MCP_RESOURCE_URIS: tuple[str, ...] = (
    "career://profile",
    "career://applications",
    "career://saved-searches",
)
MCP_RESOURCE_TEMPLATES: tuple[str, ...] = ("career://cv/{cv_id}",)

#: Prompts exposed by the MCP server (references only, no user data).
MCP_PROMPTS: tuple[str, ...] = (
    "tailor_cv_to_posting",
    "prepare_interview_plan",
    "summarize_my_fit",
)


def is_allowed_tool(key: str) -> bool:
    return key in MCP_TOOL_ALLOWLIST


def tool_scope(key: str) -> str | None:
    if key in MCP_READ_TOOLS:
        return "career.read"
    if key in MCP_PROPOSE_TOOLS:
        return "career.propose"
    return None


def allowed_tools_for_scopes(scopes: set[str] | list[str] | tuple[str, ...]) -> list[str]:
    """Return allowed keys for the binding's closed scope set."""
    values = set(scopes)
    permitted = []
    for key in MCP_TOOL_ALLOWLIST:
        scope = tool_scope(key)
        if scope is not None and scope in values:
            permitted.append(key)
    return permitted


def allowlist_rows() -> list[dict[str, Any]]:
    """The explicit tool allowlist as public policy metadata."""
    return [
        {
            "key": key,
            "scope": tool_scope(key),
            "proposal_only": key in MCP_PROPOSE_TOOLS,
        }
        for key in MCP_TOOL_ALLOWLIST
    ]


__all__ = [
    "MCP_EXCLUDED_TOOLS",
    "MCP_PROMPTS",
    "MCP_PROPOSE_TOOLS",
    "MCP_READ_TOOLS",
    "MCP_RESOURCE_TEMPLATES",
    "MCP_RESOURCE_URIS",
    "MCP_TOOL_ALLOWLIST",
    "allowed_tools_for_scopes",
    "allowlist_rows",
    "is_allowed_tool",
    "tool_scope",
]
