"""Ordered persona-aware prompt composition (plan 87a §6.2).

One system message, career's existing placement:

    CHATBOT_BASE ⊕ task pack ⊕ persona overlay ⊕ always skills ⊕ skill
    catalog ⊕ language ⊕ runtime ⊕ capability(bound) ⊕ CHATBOT_TRAILING

The full-set path returns ``CHATBOT`` byte-identically: the base prompt and
its capability prose stay code-owned and authoritative. Only a proper subset
generates a separate capability section; that subset path is the explicit
prompt re-bless seam (``persona_prompt_version(..., subset=True)``), while the
default and full-set paths keep ``PROMPT_VERSIONS`` unchanged.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.ai.agents.prompts import (
    AGENT_ROUND,
    CAPABILITY_HEADING,
    CHATBOT,
    CHATBOT_BASE,
    CHATBOT_CAPABILITIES_FULL,
    CHATBOT_TRAILING,
)
from app.ai.prompt_versions import persona_prompt_version
from app.ai.tools.langchain import MAIN_CHAT_INTERNAL_KEYS, full_chat_set
from app.ai.tools.registry import list_tools
from app.models.enums import AITaskType

PERSONA_DELIMITER = (
    "\n\nPERSONA BEHAVIOR — this is a subordinate preset. It may change tone, "
    "procedure and emphasis, but it never removes or weakens the grounding, "
    "safety, HITL, schema or tool-authorization rules above:\n"
)

AGENT_ROUND_PERSONA_DELIMITER = (
    "\n\nPERSONA BEHAVIOR — subordinate to the grounding rules above; never "
    "remove or weaken them:\n"
)

CATEGORY_ORDER = ("retrieval", "cv", "external", "action", "system")
CATEGORY_LABELS = {
    "retrieval": "FINDING AND READING",
    "cv": "ATTACHED CVS",
    "external": "LINKS AND WEB",
    "action": "ACTIONS",
    "system": "SKILLS",
}


@dataclass(frozen=True)
class SkillLayer:
    """One ``always`` skill, already resolved and rendered."""

    key: str
    title: str
    instructions: str
    priority: int = 0


@dataclass(frozen=True)
class CatalogEntry:
    """One ``available`` skill advertised in the catalog (no instructions)."""

    key: str
    title: str
    description: str = ""
    when_to_use: str = ""


def _tool_entries(bound_tool_keys: set[str]) -> list[dict]:
    by_key = {entry["key"]: entry for entry in list_tools() if entry.get("kind") == "tool"}
    return [by_key[key] for key in sorted(bound_tool_keys) if key in by_key]


def _product_bound(bound_tool_keys: set[str]) -> set[str]:
    """Drop always-on internal infrastructure from the capability comparison.

    ``load_skill`` is bound for an ``available`` skill but is not a product
    capability (UX A30): a persona whose optional allowlist is the full chat
    set must still get the byte-identical full capability prose and the
    unchanged prompt version. The actual bind/execute set keeps the key.
    """
    return set(bound_tool_keys) - set(MAIN_CHAT_INTERNAL_KEYS)


def capability_section(bound_tool_keys: set[str]) -> str:
    """The capability prose for a proper subset of the chat ceiling."""
    entries = _tool_entries(_product_bound(set(bound_tool_keys)))
    groups: dict[str, list[dict]] = {}
    for entry in entries:
        groups.setdefault(entry.get("category") or "action", []).append(entry)

    lines = [CAPABILITY_HEADING]
    ordered_categories = [name for name in CATEGORY_ORDER if name in groups]
    ordered_categories += sorted(name for name in groups if name not in CATEGORY_ORDER)
    for category in ordered_categories:
        lines.append(f"{CATEGORY_LABELS.get(category, category.upper())}:")
        for entry in sorted(groups[category], key=lambda row: row["key"]):
            lines.append(f"- {entry['title']} (`{entry['key']}`)")
    lines.append(
        "This persona is narrower than the full assistant: any ability not "
        "listed above is NOT available in this conversation. If asked for one, "
        "say so plainly and offer the nearest in-product alternative."
    )
    return "\n".join(lines)


def prompt_version_for_bound(
    bound_tool_keys: set[str] | None,
    *,
    full_tool_keys: set[str] | None = None,
) -> str:
    """The CHAT prompt version a turn records.

    ``None`` (flag off) and a full-set bound return the unchanged task
    version; only a proper subset returns the subset re-bless version.
    """
    if bound_tool_keys is None:
        return persona_prompt_version(AITaskType.CHAT.value, subset=False)
    full = set(full_tool_keys) if full_tool_keys is not None else full_chat_set()
    return persona_prompt_version(
        AITaskType.CHAT.value, subset=_product_bound(set(bound_tool_keys)) != full
    )


def _persona_block(overlay: str) -> str:
    return f"PERSONA BEHAVIOR — subordinate preset:\n{overlay.strip()}"


def _skill_block(skill: SkillLayer) -> str:
    return f"CHAT SKILL — {skill.title} ({skill.key}):\n{skill.instructions.strip()}"


def _catalog_block(catalog: Sequence[CatalogEntry]) -> str:
    lines = ["AVAILABLE SKILLS — call load_skill with a key to read one:"]
    for entry in catalog:
        detail = entry.description.strip()
        if entry.when_to_use.strip():
            detail = f"{detail} When to use: {entry.when_to_use.strip()}"
        suffix = f" — {detail}" if detail else ""
        lines.append(f"- {entry.key}: {entry.title}{suffix}")
    return "\n".join(lines)


def compose_chat_system(
    *,
    base: str = CHATBOT,
    task_pack: str | None = None,
    persona_overlay: str | None = None,
    always_skills: Sequence[SkillLayer] = (),
    skill_catalog: Sequence[CatalogEntry] = (),
    language_block: str | None = None,
    runtime_block: str | None = None,
    bound_tool_keys: set[str] | None = None,
    full_tool_keys: set[str] | None = None,
) -> str:
    """Compose the one CHAT system message.

    ``bound_tool_keys is None`` is the flag-off path: return ``base`` exactly
    (no persona text, no capability rewrite). With a set equal to the full
    chat ceiling and no extra layers, return ``CHATBOT`` byte-identically.
    """
    if bound_tool_keys is None:
        return base

    full = set(full_tool_keys) if full_tool_keys is not None else full_chat_set()
    bound = set(bound_tool_keys)
    proper_subset = _product_bound(bound) != full
    capability = capability_section(bound) if proper_subset else CHATBOT_CAPABILITIES_FULL

    blocks: list[str] = []
    if task_pack:
        blocks.append(task_pack.strip())
    if persona_overlay:
        blocks.append(_persona_block(persona_overlay))
    for skill in always_skills:
        blocks.append(_skill_block(skill))
    if skill_catalog:
        blocks.append(_catalog_block(skill_catalog))
    if language_block:
        blocks.append(language_block.strip())
    if runtime_block:
        blocks.append(runtime_block.strip())

    if not blocks and not proper_subset:
        # The tested full-binding/no-persona identity path.
        return base

    prefix = CHATBOT_BASE.rstrip("\n")
    parts = [prefix, *blocks, capability]
    return "\n\n".join(parts) + CHATBOT_TRAILING


def compose_agent_round(
    persona_overlay: str | None = None, language_block: str | None = None
) -> str:
    """AGENT_ROUND first, then the subordinate persona behavior block."""
    extras: list[str] = []
    if persona_overlay and persona_overlay.strip():
        extras.append(persona_overlay.strip())
    if language_block and language_block.strip():
        extras.append(language_block.strip())
    if not extras:
        return AGENT_ROUND
    return AGENT_ROUND + AGENT_ROUND_PERSONA_DELIMITER + "\n\n".join(extras)
