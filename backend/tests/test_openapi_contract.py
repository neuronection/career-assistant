""": the OpenAPI contract is healthy and matches the repo.

The committed `contracts/openapi.json` is the drift gate (CI runs
`scripts/check-openapi.py --check`); these tests keep the schema
itself sane and fail in-suite on drift so local runs catch it too.
"""

import importlib.util
import json
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
CONTRACT = REPO / "contracts" / "openapi.json"


def _check_openapi_module():
    spec = importlib.util.spec_from_file_location(
        "check_openapi", REPO / "scripts" / "check-openapi.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_openapi_schema_is_healthy():
    schema = _schema()
    assert schema["paths"], "no routes discovered"
    operation_ids = []
    for path, methods in schema["paths"].items():
        assert path.startswith("/"), path
        for method, operation in methods.items():
            assert operation.get("tags"), f"{method.upper()} {path} lacks tags"
            operation_id = operation.get("operationId")
            if operation_id:
                operation_ids.append(operation_id)
    assert len(operation_ids) == len(set(operation_ids)), "duplicate operationId"


def _schema() -> dict:
    from app.main import create_app

    return create_app().openapi()


def test_committed_contract_matches_live_schema():
    committed = json.loads(CONTRACT.read_text(encoding="utf-8"))
    live = _check_openapi_module().normalized_schema()
    assert committed == live, (
        "contracts/openapi.json is stale — run "
        "`uv run --directory backend python ../scripts/check-openapi.py --update` "
        "in the same commit as the endpoint change"
    )


def test_persona_routes_are_in_the_contract():
    schema = _schema()
    paths = schema["paths"]
    # Canonical paths (ADR-0084 / plan 89-1).
    assert "/api/v1/personas/bootstrap" in paths
    assert "/api/v1/personas/default" in paths
    assert "/api/v1/personas/{persona_id}" in paths
    assert "/api/v1/admin/personas" in paths
    assert "/api/v1/admin/personas/default" in paths
    assert "/api/v1/admin/personas/{persona_id}/publish" in paths
    # Deprecated aliases stay mounted for the compat window.
    for alias in (
        "/api/v1/ai/personas/bootstrap",
        "/api/v1/ai/personas/default",
        "/api/v1/persona-defaults",
        "/api/v1/ai/admin/personas",
        "/api/v1/admin/persona-defaults",
        "/api/v1/ai/admin/persona-defaults",
    ):
        assert alias in paths, alias
        for method, operation in paths[alias].items():
            if method == "parameters":
                continue
            assert operation.get("deprecated") is True, (method, alias)
    assert "/api/v1/chat/sessions/{session_id}/persona" in paths


def test_persona_schema_contract_limits_and_provenance_fields():
    schema = _schema()
    schemas = schema["components"]["schemas"]
    locale_in = schemas["LocaleVariantIn"]["properties"]
    assert locale_in["locale"]["maxLength"] == 35
    assert locale_in["locale"]["pattern"] == "^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$"
    assert "source" in locale_in
    assert "reviewed_by" not in locale_in and "reviewed_at" not in locale_in
    locale_out = schemas["LocaleVariantOut"]["properties"]
    assert {"source_hash", "reviewed_by", "reviewed_at"} <= set(locale_out)
    persona_out = schemas["PersonaOut"]["properties"]
    assert {"default_locked", "has_draft", "draft_revision"} <= set(persona_out)
    diff_out = schemas["VersionDiffOut"]["properties"]
    assert {"identity_diff", "locale_diff", "diff_hash"} <= set(diff_out)
    assert set(schemas["PersonaCreate"]["properties"]["icon"]["enum"]) == {
        "sparkles",
        "compass",
        "briefcase",
        "graduation-cap",
        "heart-pulse",
        "search",
        "focus",
        "book-open",
        "message-circle",
        "wand",
    }
    assert "expected_revision" in schemas["PersonaUpdate"]["properties"]
    assert "expected_revision" in schemas["PublishIn"]["properties"]

    paths = schema["paths"]
    for path in (
        "/api/v1/personas/{persona_id}/versions/{version}/diff",
        "/api/v1/admin/personas/{persona_id}/duplicate",
        "/api/v1/admin/personas/{persona_id}/draft",
        "/api/v1/admin/personas/{persona_id}/locales/{locale}/review",
    ):
        assert path in paths, path
    draft_route = paths["/api/v1/admin/personas/{persona_id}/draft"]["delete"]
    assert draft_route.get("deprecated") is not True
    assert (
        paths["/api/v1/ai/personas/{persona_id}/versions/{version}/diff"]["get"]["deprecated"]
        is True
    )


def test_tool_routes_are_in_the_contract():
    paths = _schema()["paths"]
    # Canonical paths (ADR-0084 / plan 89-3).
    for path in (
        "/api/v1/admin/tools/connectors/status",
        "/api/v1/admin/tools/connectors/tokens",
        "/api/v1/admin/tools/web-search",
        "/api/v1/admin/tools/web-search/search-providers",
        "/api/v1/tools/catalog",
        "/api/v1/tools/catalog/{key}/grant",
        "/api/v1/tools/skills",
    ):
        assert path in paths, path
    # Deprecated aliases stay mounted for the compat window.
    for alias in (
        "/api/v1/ai/mcp/status",
        "/api/v1/ai/mcp/tokens",
        "/api/v1/ai/web",
        "/api/v1/ai/web/search-providers",
        "/api/v1/ai/tools",
        "/api/v1/ai/tools/{key}/grant",
        "/api/v1/ai/skill-packs",
    ):
        assert alias in paths, alias
        for method, operation in paths[alias].items():
            if method == "parameters":
                continue
            assert operation.get("deprecated") is True, (method, alias)
    # The external MCP bridge did not move and is not part of the alias router.
    assert "/api/v1/ai/mcp/servers" in paths
    assert not any(path.startswith("/api/v1/ai/courses") for path in paths)
