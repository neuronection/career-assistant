"""Career route-class declarations against the closed auth-kit vocabulary.

All declarations use the canonical rule shape validated by
``nx_auth.route_classes`` (loaded from the vendored
``contracts/api-route-classes.json``). Precedence is exact > longest
segment prefix > mount, with a fail-closed ``/api`` session catch-all.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from nx_auth.route_classes import build_classifier, exported_contract


def _rule(
    match: str,
    path: str,
    route_class: str,
    **extra: Any,
) -> dict[str, Any]:
    rule: dict[str, Any] = {"match": match, "path": path, "route_class": route_class}
    rule.update(extra)
    return rule


def career_route_rules(*, spa_build: bool = False) -> tuple[dict[str, Any], ...]:
    """Return the complete Career route-class rule table."""
    rules: list[dict[str, Any]] = [
        _rule("exact", "/api/v1/mcp-server/descriptor", "session"),
        _rule("exact", "/api/v1/instance/config", "public"),
        _rule("exact", "/api/v1/instance/update-check", "session"),
        _rule("exact", "/docs", "public"),
        _rule("exact", "/docs/oauth2-redirect", "public"),
        _rule("exact", "/redoc", "public"),
        _rule("exact", "/openapi.json", "public"),
        _rule("exact", "/health", "public"),
        _rule("exact", "/ready", "public"),
        _rule("exact", "/api/v1/shell/rendered", "public"),
        _rule("exact", "/api/v1/shell/exchange", "bootstrap", bootstrap_kind="exchange"),
        _rule(
            "exact",
            "/api/v1/auth/desktop/exchange",
            "bootstrap",
            bootstrap_kind="exchange",
        ),
        _rule("exact", "/api/v1/auth/refresh", "bootstrap", bootstrap_kind="refresh"),
        _rule(
            "exact",
            "/api/v1/me/mcp-clients/exchange",
            "bootstrap",
            bootstrap_kind="exchange",
        ),
        _rule("exact", "/api/v1/me/calendar.ics", "public"),
        _rule("exact", "/api/v1/me/feeds/rss", "public"),
        _rule("exact", "/api/v1/auth/register", "public"),
        _rule("exact", "/api/v1/auth/login", "public"),
        _rule("exact", "/api/v1/auth/demo", "public"),
        _rule("prefix", "/api/v1/auth/mfa", "public"),
        _rule("prefix", "/api/v1/auth/setup", "public"),
        _rule("prefix", "/api/v1/me/feed-tokens", "management"),
        _rule("prefix", "/api/v1/me/mcp-clients", "management"),
        _rule("prefix", "/api/v1/admin/mcp-server", "management"),
        _rule("prefix", "/api/v1/admin/tools/connectors", "management"),
        _rule("prefix", "/api/v1/ai/mcp", "management"),
        _rule(
            "mount",
            "/api/v1/mcp-server",
            "machine",
            static=False,
            product_local=False,
            opaque=True,
        ),
        _rule(
            "mount",
            "/mcp",
            "machine",
            static=False,
            product_local=True,
            opaque=True,
        ),
        _rule("exact", "/api/v1/oauth/consent", "session"),
        _rule("exact", "/api/v1/oauth/authorize", "public"),
        _rule("exact", "/api/v1/oauth/token", "public"),
        _rule("exact", "/api/v1/oauth/revoke", "public"),
        _rule("exact", "/api/v1/oauth/device_authorization", "public"),
        _rule("exact", "/api/v1/oauth/jwks.json", "public"),
        _rule("prefix", "/.well-known", "public"),
    ]
    if spa_build:
        rules.append(_rule("mount", "/", "public", static=True, product_local=False, opaque=True))
    else:
        # No SPA build: the bare root has no route (404), not an auth gate.
        rules.append(_rule("exact", "/", "public"))
    rules.append(_rule("prefix", "/api", "session", catch_all=True))
    return tuple(rules)


def validate_career_route_rules(*, spa_build: bool = False) -> None:
    """Fail boot/import early when the rule table drifts from the contract."""
    exported_contract()
    build_classifier(career_route_rules(spa_build=spa_build))


def spa_build_available(settings_obj: Any | None = None) -> bool:
    """Same SPA-build discovery as ``app.main._find_spa_dist`` (no import cycle)."""
    if settings_obj is None:
        from app.core.config import settings as settings_obj  # type: ignore[no-redef]
    candidates: list[Path] = []
    configured = getattr(settings_obj, "spa_dist", "")
    if configured:
        candidates.append(Path(configured))
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        candidates.append(Path(bundled) / "frontend" / "dist")
    candidates.append(Path(__file__).resolve().parents[2] / "frontend" / "dist")
    return any((candidate / "index.html").is_file() for candidate in candidates)


__all__ = [
    "career_route_rules",
    "spa_build_available",
    "validate_career_route_rules",
]
