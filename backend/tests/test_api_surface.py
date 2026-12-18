"""Plan 89-1 conformance: canonical persona paths, aliases and the live table.

This is the conformance reference declared in ``contracts/api-surface.json``.
It proves the contract's canonical/alias paths exist in the live OpenAPI
schema, aliases are deprecated with unique operation ids, and the committed
extractor artifact matches the live router. The curated route source is
diffed against the artifact by the family gate
(``scripts/check-api-surface.py``); behavioral parity (status/body/401/403/404/
headers) lives in ``tests/test_persona_authz.py``.
"""

from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
CONTRACT = REPO / "contracts" / "api-surface.json"
EXTRACTED = REPO / "contracts" / "api-routes.extracted.json"

PERSONA_RESOURCE = "tools.personas"

# Canonical paths the contract declares for career (user + single admin scope).
CANONICAL_USER = "/api/v1/personas"
CANONICAL_ADMIN = "/api/v1/admin/personas"

# Aliases declared for tools.personas in the vendored contract.
EXPECTED_ALIASES = (
    "/api/v1/ai/personas",
    "/api/v1/persona-defaults",
    "/api/v1/ai/persona-defaults",
    "/api/v1/ai/admin/personas",
    "/api/v1/admin/persona-defaults",
    "/api/v1/ai/admin/persona-defaults",
)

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


def _schema() -> dict:
    from app.main import create_app

    return create_app().openapi()


def _is_persona_path(path: str) -> bool:
    return any(path == prefix or path.startswith(prefix + "/") for prefix in PERSONA_PREFIXES)


def _live_persona_routes() -> set[tuple[str, str]]:
    return {
        (method.upper(), path)
        for path, methods in _schema()["paths"].items()
        for method in methods
        if method != "parameters" and _is_persona_path(path)
    }


def _persona_extracted_routes() -> list[dict]:
    extracted = json.loads(EXTRACTED.read_text(encoding="utf-8"))
    return [
        route for route in extracted["routes"] if route.get("common_resource") == PERSONA_RESOURCE
    ]


def test_contract_declares_career_persona_variants():
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    resource = next(row for row in contract["resources"] if row["id"] == PERSONA_RESOURCE)
    assert resource["user"]["canonical"] == "/personas"
    assert "/admin/personas" in resource["admin"]
    alias_paths = {alias["path"] for alias in resource["user"].get("aliases", [])} | {
        alias["path"] for spec in resource["admin"].values() for alias in spec.get("aliases", [])
    }
    assert alias_paths == {
        "/ai/personas",
        "/persona-defaults",
        "/ai/persona-defaults",
        "/ai/admin/personas",
        "/admin/persona-defaults",
        "/ai/admin/persona-defaults",
    }
    for aliases in (
        resource["user"].get("aliases", []),
        *(spec.get("aliases", []) for spec in resource["admin"].values()),
    ):
        for alias in aliases:
            assert alias["alias_kind"] in {"prefix", "route"}
            assert alias["deprecation_id"]
            assert alias["conformance"].endswith("tests/test_api_surface.py")
    adoption = contract["products"]["career-assistant"]["resources"][PERSONA_RESOURCE]
    assert set(adoption["variants"]) == {"user", "admin-tenant"}
    assert adoption["conformance"] == "tests/test_api_surface.py"


def test_canonical_and_alias_paths_are_mounted():
    paths = _schema()["paths"]
    assert CANONICAL_USER in paths
    assert CANONICAL_ADMIN in paths
    for alias in EXPECTED_ALIASES:
        assert alias in paths, alias
        for method, operation in paths[alias].items():
            if method == "parameters":
                continue
            assert operation.get("deprecated") is True, (method, alias)
    for canonical in (CANONICAL_USER, CANONICAL_ADMIN):
        for method, operation in paths[canonical].items():
            if method == "parameters":
                continue
            assert not operation.get("deprecated"), (method, canonical)


def test_operation_ids_are_globally_unique():
    operation_ids = []
    for path, methods in _schema()["paths"].items():
        for method, operation in methods.items():
            if method == "parameters":
                continue
            assert operation.get("tags"), f"{method.upper()} {path} lacks tags"
            operation_id = operation.get("operationId")
            assert operation_id, f"{method.upper()} {path} lacks operationId"
            operation_ids.append(operation_id)
    assert len(operation_ids) == len(set(operation_ids))


def test_extracted_artifact_matches_the_live_persona_routes():
    live = _live_persona_routes()
    extracted = _persona_extracted_routes()
    assert live, "no live persona routes discovered"
    assert {(row["method"].upper(), row["path"]) for row in extracted} == live
    for row in extracted:
        assert row["method"] in {"GET", "POST", "PUT", "PATCH", "DELETE"}
        assert row["path"].startswith("/api/v1/")
        assert row["name"]


# ---------------------------------------------------------------- plan 89-3
# Career tool surfaces: canonical path + duplicate-router/route alias. The
# conformance reference declared in contracts/api-surface.json.

DEPRECATION = "@1797033600"
SUNSET = "Wed, 30 Jun 2027 00:00:00 GMT"

TOOL_SURFACES = (
    ("tools.connectors", "/api/v1/admin/tools/connectors", "/api/v1/ai/mcp"),
    ("tools.web-search", "/api/v1/admin/tools/web-search", "/api/v1/ai/web"),
    ("tools.catalog", "/api/v1/tools/catalog", "/api/v1/ai/tools"),
    ("tools.skills", "/api/v1/tools/skills", "/api/v1/ai/skill-packs"),
)


def _under(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix + "/")


def _extracted_rows() -> list[dict]:
    return json.loads(EXTRACTED.read_text(encoding="utf-8"))["routes"]


def _without_profile(headers: dict) -> dict:
    return {key: value for key, value in headers.items() if key.lower() != "x-profile-id"}


def _assert_alias_headers(response, *, deprecated: bool) -> None:
    if deprecated:
        assert response.headers["Deprecation"] == DEPRECATION
        assert response.headers["Sunset"] == SUNSET
    else:
        assert "Deprecation" not in response.headers
        assert "Sunset" not in response.headers


def test_contract_declares_the_career_tool_surfaces():
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    for resource_id, canonical, alias in TOOL_SURFACES:
        resource = next(row for row in contract["resources"] if row["id"] == resource_id)
        canonical_paths = []
        aliases = []
        if isinstance(resource.get("user"), dict):
            canonical_paths.append(resource["user"]["canonical"])
            aliases.extend(resource["user"].get("aliases", []))
        for spec in (resource.get("admin") or {}).values():
            aliases.extend(spec.get("aliases", []))
        canonical_paths.extend((resource.get("admin") or {}).keys())
        bare_canonical = canonical.removeprefix("/api/v1")
        bare_alias = alias.removeprefix("/api/v1")
        assert bare_canonical in canonical_paths, (resource_id, canonical_paths)
        alias_meta = next(row for row in aliases if row["path"] == bare_alias)
        assert alias_meta["alias_kind"] in {"prefix", "route"}
        assert alias_meta["deprecation_id"]
        assert alias_meta["conformance"].endswith("tests/test_api_surface.py")
        adoption = contract["products"]["career-assistant"]["resources"][resource_id]
        assert adoption["status"] in {"pending", "aligned"}
        assert adoption["conformance"] == "tests/test_api_surface.py"


def test_extractor_labels_career_tool_surfaces_and_not_the_mcp_bridge():
    rows = _extracted_rows()
    for resource_id, canonical, alias in TOOL_SURFACES:
        labelled = [row for row in rows if row.get("common_resource") == resource_id]
        assert any(_under(row["path"], canonical) for row in labelled), resource_id
        if resource_id == "tools.connectors":
            # The duplicated mcp_admin alias now belongs to tools.mcp-server;
            # /api/v1/ai/mcp/servers* stays the live external bridge.
            assert any(
                row.get("common_resource") == "tools.mcp-server"
                and _under(row["path"], "/api/v1/ai/mcp/status")
                for row in rows
            )
        else:
            assert any(_under(row["path"], alias) for row in labelled), resource_id
    bridge = [row for row in rows if _under(row["path"], "/api/v1/ai/mcp/servers")]
    assert bridge, "the MCP bridge routes must stay live"
    assert all("common_resource" not in row for row in bridge)
    server_rows = [row for row in rows if row.get("common_resource") == "tools.mcp-server"]
    assert {row["path"] for row in server_rows} >= {
        "/api/v1/ai/mcp/status",
        "/api/v1/ai/mcp/settings",
        "/api/v1/ai/mcp/tools",
        "/api/v1/ai/mcp/audit",
        "/api/v1/ai/mcp/tokens",
        "/api/v1/ai/mcp/tokens/{token_id}",
        "/api/v1/ai/mcp/tokens/{token_id}/rotate",
    }
    assert all(row.get("deprecated") is True for row in server_rows)


def test_tool_alias_operations_are_deprecated_and_canonical_are_not():
    paths = _schema()["paths"]
    for resource_id, _canonical, alias in TOOL_SURFACES:
        for row in (r for r in _extracted_rows() if r.get("common_resource") == resource_id):
            operation = paths[row["path"]][row["method"].lower()]
            if _under(row["path"], alias):
                assert operation.get("deprecated") is True, (row["method"], row["path"])
            else:
                assert not operation.get("deprecated"), (row["method"], row["path"])
    exact_legacy = (
        "/api/v1/ai/mcp/status",
        "/api/v1/ai/mcp/settings",
        "/api/v1/ai/mcp/tokens",
        "/api/v1/ai/mcp/tools",
        "/api/v1/ai/mcp/audit",
    )
    for path in exact_legacy:
        for method, operation in paths[path].items():
            if method == "parameters":
                continue
            assert operation.get("deprecated") is True, (method, path)
    for path in (
        "/api/v1/ai/mcp/servers",
        "/api/v1/admin/mcp-server/status",
        "/api/v1/me/mcp-clients",
        "/api/v1/mcp-server/descriptor",
    ):
        for method, operation in paths[path].items():
            if method == "parameters":
                continue
            assert not operation.get("deprecated"), (method, path)


def test_tool_move_does_not_touch_unrelated_routes():
    paths = _schema()["paths"]
    assert not any(_under(path, "/api/v1/ai/courses") for path in paths)
    # Product-specific catalogs do not move with the shared tool resources.
    assert "/api/v1/providers" in paths, "job-source catalog must stay /providers"
    assert "/api/v1/skills" in paths, "job-skill catalog must stay /skills"
    # The external MCP bridge keeps its product-specific route under /ai/mcp.
    assert "/api/v1/ai/mcp/servers" in paths


def test_canonical_and_alias_share_the_default_rate_bucket():
    from app.middleware import api_bucket_for

    for _resource, canonical, alias in TOOL_SURFACES:
        assert api_bucket_for({"path": canonical}) == "DEFAULT"
        assert api_bucket_for({"path": alias}) == "DEFAULT"
        assert api_bucket_for({"path": canonical + "/child"}) == "DEFAULT"


async def test_catalog_and_skills_canonical_and_alias_are_identical(client, auth_headers):
    for canonical, alias in (
        ("/api/v1/tools/catalog", "/api/v1/ai/tools"),
        ("/api/v1/tools/skills", "/api/v1/ai/skill-packs"),
    ):
        canonical_response = await client.get(canonical, headers=auth_headers)
        alias_response = await client.get(alias, headers=auth_headers)
        assert canonical_response.status_code == alias_response.status_code == 200
        assert canonical_response.json() == alias_response.json()
        _assert_alias_headers(canonical_response, deprecated=False)
        _assert_alias_headers(alias_response, deprecated=True)


async def test_admin_tool_aliases_without_profile_match_canonical(client, auth_headers):
    headers = _without_profile(auth_headers)
    for canonical, alias in (
        ("/api/v1/admin/tools/connectors/status", "/api/v1/ai/mcp/status"),
        ("/api/v1/admin/tools/web-search", "/api/v1/ai/web"),
    ):
        canonical_response = await client.get(canonical, headers=headers)
        alias_response = await client.get(alias, headers=headers)
        assert canonical_response.status_code == 200, canonical_response.text
        assert canonical_response.status_code == alias_response.status_code
        assert canonical_response.json() == alias_response.json()
        _assert_alias_headers(canonical_response, deprecated=False)
        _assert_alias_headers(alias_response, deprecated=True)


async def test_foreign_profile_is_identical_on_canonical_and_alias(client, auth_headers):
    foreign = {**auth_headers, "X-Profile-Id": "00000000-0000-0000-0000-000000000000"}
    # User tool routes are profile-bound: canonical and alias both 403.
    for canonical, alias in (
        ("/api/v1/tools/catalog", "/api/v1/ai/tools"),
        ("/api/v1/tools/skills", "/api/v1/ai/skill-packs"),
    ):
        canonical_response = await client.get(canonical, headers=foreign)
        alias_response = await client.get(alias, headers=foreign)
        assert canonical_response.status_code == alias_response.status_code == 403
    # Admin tool paths are profile-binding exempt: canonical and alias both 200.
    for canonical, alias in (
        ("/api/v1/admin/tools/connectors/status", "/api/v1/ai/mcp/status"),
        ("/api/v1/admin/tools/web-search", "/api/v1/ai/web"),
    ):
        canonical_response = await client.get(canonical, headers=foreign)
        alias_response = await client.get(alias, headers=foreign)
        assert canonical_response.status_code == alias_response.status_code == 200
        assert canonical_response.json() == alias_response.json()


async def test_tool_paths_are_401_anonymous(client):
    for path in (
        "/api/v1/admin/tools/connectors/status",
        "/api/v1/ai/mcp/status",
        "/api/v1/admin/tools/web-search",
        "/api/v1/ai/web",
        "/api/v1/tools/catalog",
        "/api/v1/ai/tools",
        "/api/v1/tools/skills",
        "/api/v1/ai/skill-packs",
        "/api/v1/me/mcp-clients",
        "/api/v1/admin/mcp-server/status",
    ):
        response = await client.get(path)
        assert response.status_code == 401, (path, response.status_code)


# --------------------------------------------------- plan 258 schema 2


def _extracted_document() -> dict:
    return json.loads(EXTRACTED.read_text(encoding="utf-8"))


def _rows_by_path() -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for row in _extracted_document()["routes"]:
        grouped.setdefault(row["path"], []).append(row)
    return grouped


def test_extracted_artifact_is_schema_2_with_mounts_and_route_classes():
    document = _extracted_document()
    assert document["schema"] == 2
    assert document["product"] == "career-assistant"
    rows = _rows_by_path()
    mounts = {path: rows[path][0] for path in rows if rows[path][0]["source"] == "mount"}
    assert mounts["/api/v1/mcp-server"]["route_class"] == "machine"
    assert mounts["/api/v1/mcp-server"]["static"] is False
    assert mounts["/api/v1/mcp-server"]["opaque"] is True
    assert mounts["/mcp"]["route_class"] == "machine"
    assert mounts["/mcp"]["product_local"] is True
    assert mounts["/mcp"]["static"] is False
    assert "/" not in mounts, "no SPA build is present in this checkout"
    assert rows["/api/v1/mcp-server/descriptor"][0]["route_class"] == "session"
    assert rows["/api/v1/mcp-server/descriptor"][0]["source"] == "router"
    assert rows["/api/v1/instance/config"][0]["route_class"] == "public"
    assert rows["/api/v1/instance/update-check"][0]["route_class"] == "session"
    assert rows["/docs"][0]["route_class"] == "public"
    assert rows["/openapi.json"][0]["route_class"] == "public"
    assert rows["/api/v1/shell/rendered"][0]["route_class"] == "public"
    refresh = rows["/api/v1/auth/refresh"][0]
    assert refresh["route_class"] == "bootstrap"
    assert refresh["bootstrap_kind"] == "refresh"
    exchange = rows["/api/v1/me/mcp-clients/exchange"][0]
    assert exchange["route_class"] == "bootstrap"
    assert exchange["bootstrap_kind"] == "exchange"
    assert rows["/api/v1/me/calendar.ics"][0]["route_class"] == "public"
    assert rows["/api/v1/me/feeds/rss"][0]["route_class"] == "public"
    assert rows["/api/v1/me/feed-tokens"][0]["route_class"] == "management"
    assert rows["/api/v1/me/mcp-clients"][0]["route_class"] == "management"
    assert rows["/api/v1/ai/mcp/servers"][0]["route_class"] == "management"
    assert rows["/api/v1/ai/mcp/status"][0]["route_class"] == "management"


def test_extracted_artifact_validates_against_vendored_route_classes():
    from nx_auth.route_classes import validate_contract

    contract = json.loads(
        (REPO / "contracts" / "api-route-classes.json").read_text(encoding="utf-8")
    )
    assert contract["schema"] == 2
    validate_contract(contract)
    document = _extracted_document()
    for row in document["routes"]:
        assert row["route_class"] in contract["classes"]
        assert row["source"] in ("router", "mount")
        if row["source"] == "mount":
            assert row["method"] == "*"
            assert isinstance(row["static"], bool)
        if row["route_class"] == "bootstrap":
            assert row["bootstrap_kind"] in contract["bootstrap_kinds"]


def test_route_class_rule_table_covers_conditional_spa_mount_and_exact_overrides():
    from nx_auth.route_classes import build_classifier

    from app.auth.route_rules import career_route_rules

    no_spa = build_classifier(career_route_rules(spa_build=False))
    assert no_spa.classify("GET", "/api/v1/instance/config").route_class == "public"
    assert no_spa.classify("GET", "/api/v1/instance/update-check").route_class == "session"
    assert no_spa.classify("GET", "/api/v1/instance/color").route_class == "session"
    assert no_spa.classify("GET", "/api/v1/mcp-server/descriptor").route_class == "session"
    assert no_spa.classify("POST", "/api/v1/mcp-server/tools").route_class == "machine"
    assert no_spa.classify("POST", "/mcp").route_class == "machine"
    assert no_spa.classify("POST", "/api/v1/me/mcp-clients/exchange").route_class == "bootstrap"
    assert no_spa.classify("GET", "/api/v1/me/mcp-clients").route_class == "management"
    assert no_spa.classify("GET", "/api/v1/me/feed-tokens").route_class == "management"
    assert no_spa.classify("GET", "/api/v1/me/calendar.ics").route_class == "public"
    assert no_spa.classify("GET", "/api/v1/me/feeds/rss").route_class == "public"
    assert no_spa.classify("POST", "/api/v1/auth/refresh").bootstrap_kind == "refresh"
    assert no_spa.classify("GET", "/api/v1/shell/rendered").route_class == "public"
    with_spa = build_classifier(career_route_rules(spa_build=True))
    spa = with_spa.classify("GET", "/settings")
    assert spa.route_class == "public"
    assert spa.source == "mount"
    assert spa.static is True
