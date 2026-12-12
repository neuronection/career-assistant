#!/usr/bin/env python3
"""Emit the career Assistant live route table for the API-surface gate.

Plan 89 (ADR-0084): the family gate is router-derived, not manifest-trusting.
This product-owned extractor imports ``create_app()``, walks the live route
table and writes ``contracts/api-routes.extracted.json``. It tags the shared
resources this product implements (``tools.personas`` from 89-1 and
``tools.connectors`` / ``tools.web-search`` / ``tools.catalog`` /
``tools.skills`` from 89-3); every other route keeps no ``common_resource``
and stays product-specific.

The generated artifact is deterministic (sorted by path, method, name) and
committed next to the curated ``contracts/admin-routes.source.json``. The dev
gate diffs the two in both directions.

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

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND = REPO_ROOT / "backend"
ARTIFACT = REPO_ROOT / "contracts" / "api-routes.extracted.json"
PRODUCT = "career-assistant"

#: Canonical and alias persona prefixes (ADR-0084 plan 89-1). Segment-aware:
#: a prefix matches the exact base or a ``/``-child, never a sibling.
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

#: Plan 89-3 common tool surfaces: canonical path and deprecated alias.
COMMON_PREFIXES = (
    ("tools.connectors", ("/api/v1/admin/tools/connectors", "/api/v1/ai/mcp")),
    ("tools.web-search", ("/api/v1/admin/tools/web-search", "/api/v1/ai/web")),
    ("tools.catalog", ("/api/v1/tools/catalog", "/api/v1/ai/tools")),
    ("tools.skills", ("/api/v1/tools/skills", "/api/v1/ai/skill-packs")),
)

#: Product-specific paths that happen to share a deprecated alias prefix. The
#: external MCP *bridge* (`/ai/mcp/servers`) is not the connector admin surface
#: and did not move, so the `/ai/mcp` alias prefix must not swallow it.
PRODUCT_SPECIFIC_EXCLUSIONS = ("/api/v1/ai/mcp/servers",)


def _matches(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix + "/")


def common_resource(path: str) -> str | None:
    if any(_matches(path, prefix) for prefix in PRODUCT_SPECIFIC_EXCLUSIONS):
        return None
    for prefix in PERSONA_PREFIXES:
        if _matches(path, prefix):
            return "tools.personas"
    for resource, prefixes in COMMON_PREFIXES:
        if any(_matches(path, prefix) for prefix in prefixes):
            return resource
    return None


def extracted_routes() -> list[dict[str, str]]:
    sys.path.insert(0, str(BACKEND))
    from app.main import create_app

    # FastAPI 0.136 keeps included routers nested on ``app.routes``, so the
    # flattened route table is ``app.openapi()["paths"]`` (the same view the
    # committed OpenAPI contract and the dev gate use).
    schema = create_app().openapi()
    http_methods = {"get", "put", "post", "delete", "patch", "trace"}
    rows: list[dict[str, str]] = []
    for path, methods in schema.get("paths", {}).items():
        for raw_method, operation in methods.items():
            if raw_method.lower() not in http_methods:
                continue
            method = raw_method.upper()
            name = str(operation.get("operationId") or f"{method.lower()}_{path}")
            row: dict[str, str] = {
                "method": method,
                "path": path,
                "name": name,
            }
            resource = common_resource(path)
            if resource is not None:
                row["common_resource"] = resource
            rows.append(row)
    rows.sort(key=lambda row: (row["path"], row["method"], row["name"]))
    return rows


def render() -> str:
    payload = {
        "schema": 1,
        "product": PRODUCT,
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
