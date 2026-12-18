#!/usr/bin/env python3
"""Emit the career Assistant live route table for the API-surface gate.

Plan 258 schema 2: mount-aware extraction (live routes + mounted ASGI/SPA
markers), route_class/source fields from the auth-kit closed classifier,
and byte-identical vendored ``contracts/api-route-classes.json`` loaded
through ``nx_auth.route_classes``. Career product rules live in
``app.auth.route_rules`` and are shared with runtime installation.

Usage:
  scripts/extract-api-routes.py --write   # regenerate the committed artifact
  scripts/extract-api-routes.py --check   # exit 1 on drift (default)
"""

from __future__ import annotations

import argparse
import difflib
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND = REPO_ROOT / "backend"
ARTIFACT = REPO_ROOT / "contracts" / "api-routes.extracted.json"
ROUTE_CLASSES_CONTRACT = REPO_ROOT / "contracts" / "api-route-classes.json"
PRODUCT = "career-assistant"

PERSONA_PREFIXES = (
    "/api/v1/personas",
    "/api/v1/persona-defaults",
    "/api/v1/admin/personas",
    "/api/v1/admin/persona-defaults",
    "/api/v1/ai/personas",
    "/api/v1/ai/persona-defaults",
    "/api/v1/ai/admin/personas",
    "/api/v1/ai/admin/persona-defaults",
)

MCP_LEGACY_SERVER_PREFIXES = (
    "/api/v1/ai/mcp/status",
    "/api/v1/ai/mcp/settings",
    "/api/v1/ai/mcp/tools",
    "/api/v1/ai/mcp/audit",
    "/api/v1/ai/mcp/tokens",
)

PRODUCT_SPECIFIC_EXCLUSIONS = ("/api/v1/ai/mcp/servers",)


def _matches(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix + "/")


def common_resource(path: str) -> str | None:
    if any(_matches(path, prefix) for prefix in PRODUCT_SPECIFIC_EXCLUSIONS):
        return None
    if any(_matches(path, prefix) for prefix in MCP_LEGACY_SERVER_PREFIXES):
        return "tools.mcp-server"
    for prefix in PERSONA_PREFIXES:
        if _matches(path, prefix):
            return "tools.personas"
    for resource, prefixes in (
        ("tools.connectors", ("/api/v1/admin/tools/connectors", "/api/v1/ai/mcp")),
        ("tools.web-search", ("/api/v1/admin/tools/web-search", "/api/v1/ai/web")),
        ("tools.catalog", ("/api/v1/tools/catalog", "/api/v1/ai/tools")),
        ("tools.skills", ("/api/v1/tools/skills", "/api/v1/ai/skill-packs")),
    ):
        if any(_matches(path, prefix) for prefix in prefixes):
            return resource
    return None


def _verify_vendored_route_classes():
    sys.path.insert(0, str(BACKEND))
    from nx_auth import route_classes
    from nx_auth.route_classes import build_classifier, validate_contract

    vendored_bytes = ROUTE_CLASSES_CONTRACT.read_bytes()
    canonical_path = Path(route_classes.CONTRACTS_DIR) / route_classes.CONTRACT_FILENAME
    if canonical_path.read_bytes() != vendored_bytes:
        raise RuntimeError(
            "contracts/api-route-classes.json is not byte-identical to the "
            "auth-kit vendored canonical contract"
        )
    contract = json.loads(vendored_bytes.decode("utf-8"))
    validate_contract(contract)
    from app.auth.route_rules import career_route_rules

    return contract, build_classifier, career_route_rules


def _iter_live(routes, prefix: str = ""):
    from starlette.routing import Mount, Route

    for route in routes:
        original_router = getattr(route, "original_router", None)
        include_context = getattr(route, "include_context", None)
        if original_router is not None and include_context is not None:
            included_prefix = getattr(include_context, "prefix", "") or ""
            yield from _iter_live(original_router.routes, _join(prefix, included_prefix))
            continue
        path = getattr(route, "path", "")
        if isinstance(route, Mount):
            full = _join(prefix, path)
            yield "mount", {"path": full, "route": route}
            continue
        nested = getattr(route, "routes", None)
        if nested is not None and not isinstance(route, Route):
            yield from _iter_live(nested, _join(prefix, path))
            continue
        methods = getattr(route, "methods", None)
        if isinstance(route, Route) and methods:
            full = _join(prefix, path)
            selected = sorted(
                method for method in methods if method.upper() not in ("HEAD", "OPTIONS")
            )
            for method in selected:
                yield (
                    "route",
                    {
                        "method": method.upper(),
                        "path": full,
                        "route": route,
                    },
                )


def _join(prefix: str, path: str) -> str:
    if not prefix:
        return path or "/"
    if not path or path == "/":
        return prefix or "/"
    return f"{prefix.rstrip('/')}/{path.lstrip('/')}"


def extracted_routes() -> list[dict[str, Any]]:
    _, build_classifier, career_route_rules = _verify_vendored_route_classes()
    from app.main import create_app

    application = create_app()
    discovered: list[tuple[str, dict[str, Any]]] = list(_iter_live(application.routes))
    spa_build = any(kind == "mount" and item["path"] == "/" for kind, item in discovered)
    classifier = build_classifier(career_route_rules(spa_build=spa_build))
    schema = application.openapi()
    openapi_paths = schema.get("paths", {})
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for kind, item in discovered:
        path = item["path"]
        if kind == "mount":
            classification = classifier.classify("*", path)
            row: dict[str, Any] = {
                "method": "*",
                "path": path,
                "route_class": classification.route_class,
                "source": "mount",
                "static": bool(classification.static),
            }
            if classification.product_local:
                row["product_local"] = True
            if classification.opaque:
                row["opaque"] = True
            key = ("*", path)
            if key not in seen:
                seen.add(key)
                rows.append(row)
            continue
        method = item["method"]
        route = item["route"]
        key = (method, path)
        if key in seen:
            continue
        seen.add(key)
        classification = classifier.classify(method, path)
        operation = openapi_paths.get(path, {}).get(method.lower(), {})
        name = (
            operation.get("operationId")
            or getattr(route, "operation_id", None)
            or getattr(route, "name", None)
            or f"{method.lower()}_{path}"
        )
        row = {
            "method": method,
            "path": path,
            "name": str(name),
            "route_class": classification.route_class,
            "source": "router",
        }
        if classification.bootstrap_kind:
            row["bootstrap_kind"] = classification.bootstrap_kind
        if classification.shell_exempt:
            row["shell_exempt"] = True
        resource = common_resource(path)
        if resource is not None:
            row["common_resource"] = resource
        if path.startswith("/api/v1/ai/mcp/tokens") or path in MCP_LEGACY_SERVER_PREFIXES:
            row["deprecated"] = True
        rows.append(row)
    rows.sort(key=lambda row: (row["path"], row["method"], row.get("name", "")))
    return rows


def render() -> str:
    payload = {
        "schema": 2,
        "product": PRODUCT,
        "generated_by": "scripts/extract-api-routes.py",
        "routes": extracted_routes(),
    }
    return json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--write",
        action="store_true",
        help="rewrite contracts/api-routes.extracted.json",
    )
    group.add_argument(
        "--check",
        action="store_true",
        help="fail when the live route table differs (default)",
    )
    args = parser.parse_args()

    rendered = render()
    if args.write or not ARTIFACT.is_file():
        ARTIFACT.parent.mkdir(parents=True, exist_ok=True)
        ARTIFACT.write_text(rendered, encoding="utf-8")
        print(f"{ARTIFACT.relative_to(REPO_ROOT)} written")
        return 0

    committed = ARTIFACT.read_text(encoding="utf-8")
    if committed == rendered:
        print(f"{ARTIFACT.relative_to(REPO_ROOT)} OK")
        return 0

    diff = "\n".join(
        difflib.unified_diff(
            committed.splitlines(),
            rendered.splitlines(),
            fromfile="api-routes.extracted.json (committed)",
            tofile="live route table",
            lineterm="",
        )
    )
    print("API route extraction drift detected:", file=sys.stderr)
    print(diff, file=sys.stderr)
    print(
        "\nIf this change is deliberate, regenerate the artifact:\n"
        "  python scripts/extract-api-routes.py --write",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
