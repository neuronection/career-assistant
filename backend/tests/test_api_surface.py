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
