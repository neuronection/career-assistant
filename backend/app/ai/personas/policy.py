"""Normative persona tool-policy resolver (plan 87 §4.7 / ADR-0083).

The resolver is a deterministic filter. It never grants a tool: a persona, a
scope policy and the caller entitlement can only narrow the product registry.
The returned ``bound`` set is what the model binder receives **and** what the
executor re-checks; the ``dropped`` list carries one stable reason per tool so
the audit row and the editor can explain every exclusion.

Formula (plan 87 §4.7)::

    candidates = registry.chat_tools(product) ∩ caller_entitlement
    for each candidate (ordered, deny wins; lock is a floor):
      1. any locked deny at any scope -> drop
      2. any deny at the deciding scope -> drop
      3. a locked allow is a floor (it can keep a default-disabled tool)
      4. deciding scope allowlist_mode=closed without an allow -> drop
      5. persona deny -> drop
      6. persona allow -> keep (subject to grants/risk)
      7. no persona rule: any persona allow -> drop (closed allowlist);
         else keep only when default_enabled (or the locked-allow floor)
    bound = kept ∪ always_on_infrastructure

``always_on`` is a registry property. The union runs after the intersection:
a persona can never hide ``ask_user``/``load_skill``/``tool_search``; an admin
may disable non-safety infrastructure through ``disabled_infrastructure`` or an
explicit scope deny, but ``ask_user`` is never disableable.
"""

from __future__ import annotations

from typing import Any

SCOPE_RANK = {"system": 0, "tenant": 1, "user": 2}
SAFETY_INFRASTRUCTURE = frozenset({"ask_user"})

DROP_REASONS = frozenset(
    {
        "unavailable",
        "not_persona_selectable",
        "not_entitled",
        "grant_missing",
        "locked_deny",
        "scope_deny",
        "allowlist_closed",
        "persona_deny",
        "persona_allowlist_closed",
        "default_disabled",
        "infra_disabled",
    }
)


class PolicyError(ValueError):
    """The policy input is malformed or ambiguous."""


def _index_unique(items: list[dict[str, Any]], key: str, label: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for item in items:
        value = str(item.get(key, ""))
        if not value:
            raise PolicyError(f"{label} is missing {key}")
        if value in out:
            raise PolicyError(f"duplicate {label} for {value!r}")
        out[value] = item
    return out


def resolve(document: dict[str, Any]) -> dict[str, Any]:
    """Resolve one tool-policy input into ``bound``/``dropped``/``warnings``.

    The input shape is ``contracts/personas/tool-policy.schema.json``. The
    function is pure and deterministic; it does not read the clock or any
    process/environment state.
    """
    if not isinstance(document, dict):
        raise PolicyError("tool-policy document must be an object")
    if document.get("schema_version") != 1:
        raise PolicyError("tool-policy schema_version must be 1")
    if document.get("kind") != "tool-policy":
        raise PolicyError("tool-policy kind must be 'tool-policy'")

    registry = _index_unique(list(document.get("registry") or []), "tool_key", "registry tool")
    entitlement = document.get("entitlement") or {}
    if not isinstance(entitlement, dict):
        raise PolicyError("entitlement must be an object")
    granted = set(entitlement.get("granted") or [])
    deferred = bool(document.get("deferred_tools", False))
    disabled_infra = set(document.get("disabled_infrastructure") or [])

    scope_policies = list(document.get("scope_policies") or [])
    for policy in scope_policies:
        if policy.get("scope") not in SCOPE_RANK:
            raise PolicyError(f"unknown scope {policy.get('scope')!r}")
    ordered_policies = sorted(scope_policies, key=lambda p: SCOPE_RANK[p["scope"]])
    seen_scopes: set[str] = set()
    for policy in ordered_policies:
        scope = policy["scope"]
        if scope in seen_scopes:
            raise PolicyError(f"duplicate scope policy for {scope!r}")
        seen_scopes.add(scope)
    deciding = ordered_policies[0] if ordered_policies else None
    rule_maps: dict[str, dict[str, dict[str, Any]]] = {}
    for policy in ordered_policies:
        rule_maps[policy["scope"]] = _index_unique(
            list(policy.get("rules") or []), "tool_key", f"{policy['scope']} rule"
        )

    persona = document.get("persona") or {}
    if not isinstance(persona, dict):
        raise PolicyError("persona must be an object or null")
    persona_rules = _index_unique(
        list(persona.get("tool_rules") or []), "tool_key", "persona rule"
    )
    persona_allows = any(
        rule.get("mode") == "allow"
        and tool_key in registry
        and not registry[tool_key].get("always_on")
        for tool_key, rule in persona_rules.items()
    )

    warnings: set[str] = set()
    for policy in ordered_policies:
        for tool_key, rule in rule_maps[policy["scope"]].items():
            if tool_key not in registry:
                warnings.add(f"scope rule references unknown tool {tool_key!r}")
            elif (
                registry[tool_key].get("always_on")
                and tool_key not in SAFETY_INFRASTRUCTURE
                and rule.get("decision") == "deny"
            ):
                warnings.add(
                    f"scope rule for always-on tool {tool_key!r} is applied as an admin disable"
                )
    for tool_key in persona_rules:
        if tool_key not in registry:
            warnings.add(f"persona rule references unknown tool {tool_key!r}")
        elif registry[tool_key].get("always_on"):
            warnings.add(f"persona rule for always-on tool {tool_key!r} ignored")
    for tool_key in disabled_infra:
        if tool_key not in registry:
            warnings.add(f"disabled infrastructure references unknown tool {tool_key!r}")

    bound: set[str] = set()
    dropped: dict[str, str] = {}

    def drop(tool_key: str, reason: str) -> None:
        if reason not in DROP_REASONS:
            raise PolicyError(f"unknown drop reason {reason!r}")
        dropped[tool_key] = reason

    def scope_rules(tool_key: str) -> list[tuple[str, dict[str, Any]]]:
        found: list[tuple[str, dict[str, Any]]] = []
        for policy in ordered_policies:
            rule = rule_maps[policy["scope"]].get(tool_key)
            if rule is not None:
                found.append((policy["scope"], rule))
        return found

    # Always-on infrastructure first: it is a union after the intersection.
    for tool_key, tool in registry.items():
        if not tool.get("always_on"):
            continue
        if tool.get("requires_deferred") and not deferred:
            continue
        if not tool.get("available", True):
            drop(tool_key, "unavailable")
            continue
        rules = scope_rules(tool_key)
        denied = any(rule.get("decision") == "deny" for _, rule in rules)
        if tool_key in SAFETY_INFRASTRUCTURE:
            if tool_key in disabled_infra or denied:
                warnings.add(f"{tool_key} is always available and cannot be disabled")
            bound.add(tool_key)
            continue
        if tool_key in disabled_infra:
            drop(tool_key, "infra_disabled")
            continue
        if denied:
            drop(tool_key, "scope_deny")
            continue
        bound.add(tool_key)

    # Candidate tools: registry ∩ entitlement, then scope policy, then persona.
    for tool_key, tool in registry.items():
        if tool.get("always_on"):
            continue
        if not tool.get("available", True):
            drop(tool_key, "unavailable")
            continue
        if not tool.get("persona_selectable", True):
            drop(tool_key, "not_persona_selectable")
            continue

        risk = tool.get("risk_class")
        if risk == "state-changing" and tool_key not in granted:
            drop(tool_key, "grant_missing")
            continue
        if risk == "read-only" and tool_key not in granted:
            drop(tool_key, "not_entitled")
            continue
        # Destructive tools are candidates without a grant: the grant table is
        # not their mechanism; every call still confirms through HITL.

        rules = scope_rules(tool_key)
        if any(rule.get("decision") == "deny" and rule.get("locked") for _, rule in rules):
            drop(tool_key, "locked_deny")
            continue
        if any(rule.get("decision") == "deny" for _, rule in rules):
            drop(tool_key, "scope_deny")
            continue
        deciding_allow = False
        if deciding is not None:
            rule = rule_maps[deciding["scope"]].get(tool_key)
            deciding_allow = bool(rule and rule.get("decision") == "allow")
            if deciding.get("allowlist_mode") == "closed" and not deciding_allow:
                drop(tool_key, "allowlist_closed")
                continue
        locked_allow = any(
            rule.get("decision") == "allow" and rule.get("locked") for _, rule in rules
        )

        rule = persona_rules.get(tool_key)
        mode = rule.get("mode") if rule else "inherit"
        if mode == "deny":
            drop(tool_key, "persona_deny")
            continue
        if mode == "allow":
            bound.add(tool_key)
            continue
        if persona_allows:
            drop(tool_key, "persona_allowlist_closed")
            continue
        if locked_allow or tool.get("default_enabled"):
            bound.add(tool_key)
        else:
            drop(tool_key, "default_disabled")

    return {
        "bound": sorted(bound),
        "dropped": [
            {"tool_key": key, "reason": reason}
            for key, reason in sorted(dropped.items())
        ],
        "warnings": sorted(warnings),
    }
