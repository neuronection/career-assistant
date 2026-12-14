"""Plan 89-5: one structured telemetry record per deprecated alias request.

The soak decision to retire an alias is a counter, not a guess. Every request
to a deprecated career alias logs one ``deprecated_route_hit`` record keyed by
its canonical target; canonical and unrelated paths stay silent.
"""

from __future__ import annotations

import logging

from app.api.v1.deprecations import canonical_alias

DEPRECATION = "@1797033600"
SUNSET = "Wed, 30 Jun 2027 00:00:00 GMT"
TELEMETRY_PREFIX = "deprecated_route_hit"
LOGGER_NAME = "app.api.v1.deprecations"


def _hits(caplog) -> list[logging.LogRecord]:
    return [
        record
        for record in caplog.records
        if record.name == LOGGER_NAME and record.getMessage().startswith(TELEMETRY_PREFIX)
    ]


async def test_alias_request_emits_exactly_one_record(client, auth_headers, caplog):
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)

    response = await client.get("/api/v1/ai/personas", headers=auth_headers)

    assert response.status_code == 200, response.text
    hits = _hits(caplog)
    assert len(hits) == 1
    assert hits[0].getMessage() == (
        "deprecated_route_hit product=career alias=/api/v1/ai/personas "
        "canonical=/api/v1/personas method=GET"
    )
    # The existing headers must stay unchanged.
    assert response.headers["Deprecation"] == DEPRECATION
    assert response.headers["Sunset"] == SUNSET


async def test_alias_subpath_logs_the_fixed_canonical_prefix(client, auth_headers, caplog):
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)

    response = await client.get("/api/v1/ai/personas/default", headers=auth_headers)

    assert response.status_code == 200, response.text
    hits = _hits(caplog)
    assert len(hits) == 1
    assert hits[0].getMessage() == (
        "deprecated_route_hit product=career alias=/api/v1/ai/personas "
        "canonical=/api/v1/personas method=GET"
    )


def test_canonical_alias_never_carries_the_suffix():
    assert canonical_alias("/api/v1/ai/personas/default") == (
        "/api/v1/ai/personas",
        "/api/v1/personas",
    )
    assert canonical_alias("/api/v1/ai/personas/00000000-0000-0000-0000-000000000000") == (
        "/api/v1/ai/personas",
        "/api/v1/personas",
    )
    assert canonical_alias("/api/v1/ai/admin/personas/00000000-0000-0000-0000-000000000000") == (
        "/api/v1/ai/admin/personas",
        "/api/v1/admin/personas",
    )


async def test_alias_with_route_and_prefix_dependency_logs_once(client, auth_headers, caplog):
    """The legacy noun route carries the dependency at both levels; FastAPI
    caches it, so the hit is still counted exactly once."""
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)

    response = await client.get("/api/v1/ai/persona-defaults", headers=auth_headers)

    assert response.status_code == 200, response.text
    hits = _hits(caplog)
    assert len(hits) == 1
    assert hits[0].getMessage() == (
        "deprecated_route_hit product=career alias=/api/v1/ai/persona-defaults "
        "canonical=/api/v1/personas/default method=GET"
    )


async def test_canonical_path_emits_no_record(client, auth_headers, caplog):
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)

    response = await client.get("/api/v1/personas", headers=auth_headers)

    assert response.status_code == 200, response.text
    assert _hits(caplog) == []
    assert "Deprecation" not in response.headers
    assert "Sunset" not in response.headers


async def test_unrelated_path_emits_no_record(client, auth_headers, caplog):
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)

    response = await client.get("/api/v1/me/profile", headers=auth_headers)

    assert response.status_code == 200, response.text
    assert _hits(caplog) == []
