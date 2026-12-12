"""Career instantiation of the normative persona tool-policy resolver.

The vendored :mod:`app.ai.personas.policy` is the resolver; this module only
builds its input from career's registry, grants and persona rules, and offers
the save-time validation the API surfaces as 422 ``tool_unavailable``.

Ceiling (plan 87a §7.1)::

    main_chat_tool_keys() ∩ registry metadata ∩ user_tool_grants ∩ risk
    then the persona's ordered rules (deny wins; any allow closes the set)
    then the always-on infrastructure union (``load_skill`` when advertised)
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.ai.personas import policy as normative
from app.ai.tools.langchain import main_chat_tool_keys
from app.ai.tools.registry import list_tools
from app.core.errors import ValidationError


class PersonaToolUnavailableError(ValidationError):
    """A tool rule names a key the caller cannot make visible (422)."""

    code = "tool_unavailable"

    def __init__(self, key: str, reason: str) -> None:
        super().__init__(f"tool {key!r} is unavailable for this persona ({reason})")
        self.key = key
        self.reason = reason

    def as_detail(self) -> dict[str, str]:
        return {"code": self.code, "key": self.key, "reason": self.reason}


@dataclass(frozen=True)
class ResolvedToolPolicy:
    bound: tuple[str, ...]
    dropped: tuple[dict[str, str], ...]
    warnings: tuple[str, ...]
    document: dict[str, Any]

    @property
    def hash(self) -> str:
        return _hash_document(self.document)


_POLICY_CATEGORIES = frozenset({"retrieval", "data", "action", "agentic", "external", "system"})


def _policy_category(value: str | None) -> str:
    """Map career's display groups onto the contract's closed vocabulary."""
    if value == "cv":
        return "data"
    return value if value in _POLICY_CATEGORIES else "action"


def _registry_row(entry: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "tool_key": entry["key"],
        "category": _policy_category(entry.get("category")),
        "risk_class": entry.get("risk_class") or "read-only",
        "internal": bool(entry.get("internal", False)),
        "persona_selectable": bool(entry.get("persona_selectable", True)),
        "always_on": bool(entry.get("always_on", False)),
        "requires_deferred": bool(entry.get("requires_deferred", False)),
        "default_enabled": bool(entry.get("default_enabled", True)),
        "available": bool(entry.get("available", True)),
        "hitl": bool(entry.get("hitl", False)),
    }


def _main_chat_rows() -> dict[str, dict[str, Any]]:
    candidate_keys = set(main_chat_tool_keys())
    return {
        entry["key"]: _registry_row(entry)
        for entry in list_tools()
        if entry.get("kind") == "tool" and entry["key"] in candidate_keys
    }


def _load_skill_row() -> dict[str, Any]:
    for entry in list_tools():
        if entry["key"] == "load_skill" and entry.get("kind") == "tool":
            return _registry_row(entry)
    raise RuntimeError("load_skill is not registered")


def _hash_document(document: Mapping[str, Any]) -> str:
    payload = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_policy_document(
    *,
    persona_rules: Iterable[Mapping[str, Any]] = (),
    granted: Iterable[str] = (),
    include_load_skill: bool = False,
    policy_sets: Sequence[Mapping[str, Any]] = (),
    deferred_tools: bool = False,
    disabled_infrastructure: Iterable[str] = (),
) -> dict[str, Any]:
    """Build the ``tool-policy.schema.json`` input for career's ceiling."""
    rows = _main_chat_rows()
    if include_load_skill:
        rows["load_skill"] = _load_skill_row()

    explicit_grants = set(granted)
    # Read-only candidates need no grant in career; HITL state-changing tools
    # (``profile_update``) also need none because they only emit a card.
    no_grant_needed = {
        key
        for key, row in rows.items()
        if row["risk_class"] == "read-only"
        or (row["risk_class"] == "state-changing" and row["hitl"])
    }
    entitlement = sorted(no_grant_needed | explicit_grants)

    rules = [
        {"tool_key": str(rule["tool_key"]), "mode": str(rule.get("mode", "inherit"))}
        for rule in persona_rules
    ]
    return {
        "schema_version": 1,
        "kind": "tool-policy",
        "registry": [rows[key] for key in sorted(rows)],
        "entitlement": {"granted": entitlement},
        "scope_policies": [dict(policy) for policy in policy_sets],
        "persona": {"tool_rules": sorted(rules, key=lambda rule: rule["tool_key"])},
        "disabled_infrastructure": sorted(set(disabled_infrastructure)),
        "deferred_tools": bool(deferred_tools),
    }


def resolve_tool_policy(
    *,
    persona_rules: Iterable[Mapping[str, Any]] = (),
    granted: Iterable[str] = (),
    include_load_skill: bool = False,
    policy_sets: Sequence[Mapping[str, Any]] = (),
    deferred_tools: bool = False,
    disabled_infrastructure: Iterable[str] = (),
) -> ResolvedToolPolicy:
    """Run the vendored resolver and return its frozen outcome."""
    document = build_policy_document(
        persona_rules=persona_rules,
        granted=granted,
        include_load_skill=include_load_skill,
        policy_sets=policy_sets,
        deferred_tools=deferred_tools,
        disabled_infrastructure=disabled_infrastructure,
    )
    result = normative.resolve(document)
    return ResolvedToolPolicy(
        bound=tuple(result["bound"]),
        dropped=tuple(result["dropped"]),
        warnings=tuple(result["warnings"]),
        document=document,
    )


def validate_tool_rules(
    rules: Iterable[Mapping[str, Any]],
    *,
    granted: Iterable[str] = (),
    include_load_skill: bool = True,
) -> None:
    """Save-time gate: every proposed key must be visible and entitlement-safe.

    Raises :class:`PersonaToolUnavailableError` (422 ``tool_unavailable``)
    when a key is unknown, not persona-selectable, always-on infrastructure,
    or a state-changing tool the caller has not granted.
    """
    rows = _main_chat_rows()
    if include_load_skill:
        rows["load_skill"] = _load_skill_row()
    grants = set(granted)
    no_grant_needed = {
        key
        for key, row in rows.items()
        if row["risk_class"] == "read-only"
        or (row["risk_class"] == "state-changing" and row["hitl"])
    }
    entitled = no_grant_needed | grants

    for rule in rules:
        key = str(rule.get("tool_key", ""))
        row = rows.get(key)
        if row is None:
            raise PersonaToolUnavailableError(key, "unavailable")
        if row["always_on"] or not row["persona_selectable"]:
            raise PersonaToolUnavailableError(key, "not_persona_selectable")
        if row["risk_class"] == "state-changing" and key not in entitled:
            raise PersonaToolUnavailableError(key, "grant_missing")


__all__ = [
    "PersonaToolUnavailableError",
    "ResolvedToolPolicy",
    "build_policy_document",
    "resolve_tool_policy",
    "validate_tool_rules",
]
