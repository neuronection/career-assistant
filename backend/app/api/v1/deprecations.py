"""Deprecation headers and alias-hit telemetry for the plan-89 route aliases (ADR-0084).

Every alias returns the RFC 9745 ``Deprecation`` header (an
``@``-prefixed unix timestamp for the canonical-path release) and an
RFC 8594 ``Sunset`` HTTP-date. The canonical paths carry neither.

Each alias request also emits one structured ``alias_route_hit`` log
record keyed by its canonical target (plan 89-5): the soak evidence for
retiring an alias is a counter, not a guess.
"""

from __future__ import annotations

import logging

from fastapi import Request, Response

logger = logging.getLogger(__name__)

#: The canonical path shipped on 2026-12-12 (UTC midnight).
DEPRECATION_HEADER = "@1797033600"
#: The release-anchored compatibility window close (``contracts/deprecations.json``).
SUNSET_HEADER = "Wed, 30 Jun 2027 00:00:00 GMT"

#: Deprecated career alias prefix -> canonical replacement, from the family
#: ``contracts/deprecations.json``. Hardcoded on purpose: the backend must never
#: read the family dev workspace at runtime.
ALIAS_CANONICAL: dict[str, str] = {
    "/api/v1/ai/personas": "/api/v1/personas",
    "/api/v1/ai/admin/personas": "/api/v1/admin/personas",
    "/api/v1/persona-defaults": "/api/v1/personas/default",
    "/api/v1/ai/persona-defaults": "/api/v1/personas/default",
    "/api/v1/admin/persona-defaults": "/api/v1/admin/personas/default",
    "/api/v1/ai/admin/persona-defaults": "/api/v1/admin/personas/default",
    "/api/v1/ai/mcp": "/api/v1/admin/tools/connectors",
    "/api/v1/ai/web": "/api/v1/admin/tools/web-search",
    "/api/v1/ai/tools": "/api/v1/tools/catalog",
    "/api/v1/ai/skill-packs": "/api/v1/tools/skills",
}

#: Longest prefix first so a more specific alias always wins.
_ALIAS_PREFIXES = tuple(sorted(ALIAS_CANONICAL, key=len, reverse=True))


#: Plan 258: exact 258 legacy mcp_admin paths are product-scoped routes
#: pointing at the new admin policy / Connected-clients surfaces.
MCP_LEGACY_ADMIN_PATHS = frozenset(
    {
        "/api/v1/ai/mcp/status",
        "/api/v1/ai/mcp/settings",
        "/api/v1/ai/mcp/tools",
        "/api/v1/ai/mcp/audit",
    }
)
MCP_LEGACY_TOKEN_PREFIX = "/api/v1/ai/mcp/tokens"
MCP_ADMIN_REPLACEMENT = "/api/v1/admin/mcp-server"
MCP_CLIENTS_REPLACEMENT = "/api/v1/me/mcp-clients"
SUCCESSOR_LINK_CANONICAL = "/api/v1/mcp-server"


def response_link_header(canonical: str) -> str:
    return f'<{canonical}>; rel="successor-version"'


def canonical_alias(path: str) -> tuple[str, str]:
    """Resolve a request path to ``(alias_prefix, canonical_prefix)``.

    Longest-prefix match on a path boundary (``path == prefix`` or
    ``path.startswith(prefix + "/")``). The canonical is the fixed mapped
    prefix only — never the suffixed path — so an id-bearing suffix can
    never enter the telemetry record. An unmatched path is its own alias
    with no canonical.
    """
    if path in MCP_LEGACY_ADMIN_PATHS:
        return path, MCP_ADMIN_REPLACEMENT
    if path == MCP_LEGACY_TOKEN_PREFIX or path.startswith(MCP_LEGACY_TOKEN_PREFIX + "/"):
        return MCP_LEGACY_TOKEN_PREFIX, MCP_CLIENTS_REPLACEMENT
    for prefix in _ALIAS_PREFIXES:
        if path == prefix or path.startswith(prefix + "/"):
            return prefix, ALIAS_CANONICAL[prefix]
    return path, ""


def deprecation_headers(request: Request, response: Response) -> None:
    """Attach the family's deprecation headers and record one alias hit."""
    alias, canonical = canonical_alias(request.url.path)
    logger.info(
        "alias_route_hit product=career alias=%s canonical=%s method=%s",
        alias,
        canonical,
        request.method,
    )
    response.headers["Deprecation"] = DEPRECATION_HEADER
    response.headers["Sunset"] = SUNSET_HEADER
    if canonical:
        response.headers["Link"] = response_link_header(canonical)


__all__ = [
    "ALIAS_CANONICAL",
    "DEPRECATION_HEADER",
    "MCP_ADMIN_REPLACEMENT",
    "MCP_CLIENTS_REPLACEMENT",
    "MCP_LEGACY_ADMIN_PATHS",
    "MCP_LEGACY_TOKEN_PREFIX",
    "SUCCESSOR_LINK_CANONICAL",
    "SUNSET_HEADER",
    "canonical_alias",
    "deprecation_headers",
    "response_link_header",
]
