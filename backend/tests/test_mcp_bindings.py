"""Career MCP client bindings: Connected clients management, pairing
exchange, closed scopes, expiry, rotation/revocation and legacy migration
downgrade (plan 258 T3.2).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sqlite3
import uuid
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import settings
from app.core.errors import NotFoundError, ValidationError
from app.models.mcp_binding_model import McpClientGrant, McpEpochState
from app.services.mcp import bindings as mcp_bindings
from tests.conftest import _uid, default_profile_id, mint_session_headers

LOOPBACK_HOST = "127.0.0.1:8090"
LOOPBACK_ORIGIN = "http://127.0.0.1:8090"
EXCHANGE_URL = f"http://{LOOPBACK_HOST}/api/v1/me/mcp-clients/exchange"


def _alembic_config(monkeypatch: pytest.MonkeyPatch, db_url: str) -> Config:
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    return Config("alembic.ini")


def _assert_no_store(response) -> None:
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["pragma"] == "no-cache"


async def test_connected_clients_api_lifecycle_never_exposes_hashes(client, auth_headers, db):
    created = await client.post(
        "/api/v1/me/mcp-clients",
        json={"label": "My laptop", "scopes": ["career.read"]},
        headers=auth_headers,
    )
    assert created.status_code == 201, created.text
    _assert_no_store(created)
    body = created.json()
    assert body["token"]
    assert body["scopes"] == ["career.read"]
    assert body["profile_id"]
    assert "token_hash" not in body
    assert "hash" not in json.dumps({k: v for k, v in body.items() if k != "token"})
    binding_id = body["id"]

    listed = await client.get("/api/v1/me/mcp-clients", headers=auth_headers)
    assert listed.status_code == 200, listed.text
    rows = listed.json()
    assert [row["id"] for row in rows] == [binding_id]
    assert "token_hash" not in rows[0]
    assert "token" not in rows[0]

    rotated = await client.post(f"/api/v1/me/mcp-clients/{binding_id}/rotate", headers=auth_headers)
    assert rotated.status_code == 200, rotated.text
    _assert_no_store(rotated)
    assert rotated.json()["token"] != body["token"]
    assert rotated.json()["rotated_from_id"] == binding_id

    revoked = await client.delete(
        f"/api/v1/me/mcp-clients/{rotated.json()['id']}", headers=auth_headers
    )
    assert revoked.status_code == 204
    _assert_no_store(revoked)
    assert await mcp_bindings.resolve_token(db, rotated.json()["token"]) is None

    grants = (await db.execute(select(McpClientGrant))).scalars().all()
    assert len(grants) == 2
    # The digest is 64 hex chars and never returned to callers.
    assert all(len(grant.token_hash) == 64 for grant in grants)
    assert all(grant.revoked_at is not None for grant in grants)


async def test_pairing_code_exchange_is_one_time_loopback_bootstrap(client, auth_headers, db):
    pair = await client.post(
        "/api/v1/me/mcp-clients/pair",
        json={"label": "Harness", "scopes": ["career.read", "career.propose"]},
        headers=auth_headers,
    )
    assert pair.status_code == 200, pair.text
    _assert_no_store(pair)
    code = pair.json()["code"]
    assert pair.json()["expires_in"] <= 300

    bootstrap_headers = {
        "Host": LOOPBACK_HOST,
        "Origin": LOOPBACK_ORIGIN,
        "Content-Type": "application/json",
    }
    exchanged = await client.post(
        EXCHANGE_URL,
        json={"code": code},
        headers=bootstrap_headers,
    )
    assert exchanged.status_code == 200, exchanged.text
    _assert_no_store(exchanged)
    token = exchanged.json()["token"]
    assert token
    assert exchanged.json()["scopes"] == ["career.read", "career.propose"]
    assert "token_hash" not in exchanged.json()

    replay = await client.post(EXCHANGE_URL, json={"code": code}, headers=bootstrap_headers)
    assert replay.status_code in (400, 401, 403)
    _assert_no_store(replay)

    wrong = await client.post(
        EXCHANGE_URL, json={"code": "not-a-real-code-value"}, headers=bootstrap_headers
    )
    assert wrong.status_code in (400, 401, 403)
    _assert_no_store(wrong)


async def test_pairing_exchange_rejects_cross_origin_and_non_json(client, auth_headers):
    pair = await client.post(
        "/api/v1/me/mcp-clients/pair", json={"label": "H"}, headers=auth_headers
    )
    code = pair.json()["code"]
    cross = await client.post(
        EXCHANGE_URL,
        json={"code": code},
        headers={
            "Host": LOOPBACK_HOST,
            "Origin": "https://evil.example",
            "Content-Type": "application/json",
        },
    )
    assert cross.status_code == 403
    non_json = await client.post(
        EXCHANGE_URL,
        content=json.dumps({"code": code}),
        headers={"Host": LOOPBACK_HOST, "Origin": LOOPBACK_ORIGIN, "Content-Type": "text/plain"},
    )
    assert non_json.status_code == 415


async def test_mcp_schema_check_constraints_are_enforced(db):
    from sqlalchemy.exc import IntegrityError

    from app.models.mcp_binding_model import McpAuditEvent, McpClientBinding

    cases = [
        McpClientBinding(
            id=uuid.uuid4(),
            binding_kind="bogus",
            owner_kind="user",
            label="x",
            legacy_local_only=False,
            epoch=1,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        ),
        McpClientBinding(
            id=uuid.uuid4(),
            binding_kind="local",
            owner_kind="bogus",
            label="x",
            legacy_local_only=False,
            epoch=1,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        ),
        McpAuditEvent(
            id=uuid.uuid4(),
            tool_key="test",
            outcome="bogus",
            args_redacted={},
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        ),
    ]
    if settings.database_url.startswith("sqlite"):
        for row in cases:
            db.add(row)
            with pytest.raises(IntegrityError):
                await db.flush()
            await db.rollback()
    else:
        for row in cases:
            with pytest.raises(IntegrityError):
                async with db.begin_nested():
                    db.add(row)
                    await db.flush()


async def test_binding_expiry_and_owner_isolation(auth_headers, db):
    user_id = uuid.UUID(_uid(auth_headers))
    expired, _grant, plaintext = await mcp_bindings.create_binding(
        db,
        user_id=user_id,
        label="Expired",
        scopes=["career.read"],
        expires_at=datetime.now(UTC) - timedelta(days=1),
    )
    await db.commit()
    assert await mcp_bindings.resolve_token(db, plaintext) is None

    live, _grant2, live_token = await mcp_bindings.create_binding(
        db,
        user_id=user_id,
        label="Live",
        scopes=["career.read"],
        allowlist={"course_ids": ["course-a"], "node_ids": ["node-a"]},
    )
    await db.commit()
    resolved = await mcp_bindings.resolve_token(db, live_token)
    assert resolved is not None
    assert resolved.profile_id is None
    rows = await mcp_bindings.list_bindings(db, user_id=user_id)
    assert sorted(binding.label for binding, _ in rows) == ["Expired", "Live"]

    with pytest.raises(NotFoundError):
        await mcp_bindings.rotate_binding(db, live.id, user_id=uuid.uuid4())
    assert expired.revoked_at is None  # expired ≠ revoked, still rejected by expiry


def _insert_legacy_tokens(db_path: str) -> dict[str, str]:
    con = sqlite3.connect(db_path)
    try:
        prev_id = uuid.uuid4().hex
        next_id = uuid.uuid4().hex
        token = "legacy-plaintext-token-0123456789abcdef"
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        created = "2026-12-01 10:00:00.000000"
        updated = "2026-12-02 10:00:00.000000"
        con.execute(
            "INSERT INTO mcp_tokens (id, user_id, token_hash, scopes, label, "
            "last_used_at, rotated_at, revoked_at, rotated_from_id, created_at, updated_at) "
            "VALUES (?, NULL, ?, ?, ?, NULL, NULL, NULL, NULL, ?, ?)",
            (
                prev_id,
                hashlib.sha256(b"old").hexdigest(),
                json.dumps(["read"]),
                "Old",
                created,
                created,
            ),
        )
        con.execute(
            "INSERT INTO mcp_tokens (id, user_id, token_hash, scopes, label, "
            "last_used_at, rotated_at, revoked_at, rotated_from_id, created_at, updated_at) "
            "VALUES (?, NULL, ?, ?, ?, ?, NULL, NULL, ?, ?, ?)",
            (
                next_id,
                token_hash,
                json.dumps(["read", "write"]),
                "Migrated CLI",
                updated,
                prev_id,
                created,
                updated,
            ),
        )
        con.commit()
        return {
            "prev_id": prev_id,
            "next_id": next_id,
            "token": token,
            "token_hash": token_hash,
        }
    finally:
        con.close()


async def _resolve_on_db_url(db_url: str, token: str):
    engine = create_async_engine(db_url)
    try:
        async with AsyncSession(engine) as session:
            epoch = await session.get(McpEpochState, 1)
            assert epoch is not None and epoch.initialized is True
            resolved = await mcp_bindings.resolve_token(session, token)
            assert resolved is not None
            assert resolved.legacy_local_only is True
            assert set(resolved.scopes) == {"career.read", "career.propose"}
            assert resolved.binding.owner_kind == "instance"
            assert resolved.binding.legacy_migrated_at is not None
            grant = (
                (
                    await session.execute(
                        select(McpClientGrant).where(
                            McpClientGrant.binding_id == resolved.binding.id
                        )
                    )
                )
                .scalars()
                .one()
            )
            assert grant.token_hash == hashlib.sha256(token.encode()).hexdigest()
            assert grant.legacy_local_only is True
            return resolved
    finally:
        await engine.dispose()


def test_legacy_tokens_migrate_and_downgrade_restores_the_same_hash(tmp_path, monkeypatch):
    db_path = tmp_path / "mcp-legacy.db"
    db_url = f"sqlite+aiosqlite:///{db_path}"
    config = _alembic_config(monkeypatch, db_url)
    from alembic import command

    command.upgrade(config, "0032")
    fixture = _insert_legacy_tokens(str(db_path))
    command.upgrade(config, "head")

    resolved = asyncio.run(_resolve_on_db_url(db_url, fixture["token"]))
    assert str(resolved.binding.id) == str(uuid.UUID(fixture["next_id"]))
    assert resolved.binding.rotated_from_id == uuid.UUID(fixture["prev_id"])

    con = sqlite3.connect(db_path)
    try:
        tables = {
            row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert "mcp_tokens" not in tables
        assert "mcp_client_bindings" in tables
        assert "mcp_client_grants" in tables

        # Closed-enum/status CHECK constraints are enforced on SQLite too.
        invalid_statements = (
            (
                "INSERT INTO mcp_client_bindings "
                "(id, binding_kind, owner_kind, label, legacy_local_only, epoch) "
                "VALUES (?, 'bogus', 'user', 'x', 0, 1)",
                (uuid.uuid4().hex,),
            ),
            (
                "INSERT INTO mcp_client_bindings "
                "(id, binding_kind, owner_kind, label, legacy_local_only, epoch) "
                "VALUES (?, 'local', 'bogus', 'x', 0, 1)",
                (uuid.uuid4().hex,),
            ),
            (
                "INSERT INTO mcp_client_grants "
                "(id, binding_id, token_hash, scopes, allowlist, legacy_local_only, epoch) "
                "VALUES (?, ?, ?, '[]', '{}', 0, 1)",
                (uuid.uuid4().hex, fixture["next_id"], "a" * 63),
            ),
            (
                "INSERT INTO mcp_audit_events "
                "(id, tool_key, outcome, args_redacted) VALUES (?, 'test', 'bogus', '{}')",
                (uuid.uuid4().hex,),
            ),
        )
        for statement, params in invalid_statements:
            with pytest.raises(sqlite3.IntegrityError):
                con.execute(statement, params)
            con.rollback()
    finally:
        con.close()

    command.downgrade(config, "0032")
    con = sqlite3.connect(db_path)
    try:
        rows = con.execute(
            "SELECT id, user_id, token_hash, scopes, label, rotated_from_id FROM mcp_tokens "
            "ORDER BY created_at"
        ).fetchall()
        assert len(rows) == 2
        by_id = {row[0]: row for row in rows}
        restored = by_id[fixture["next_id"]]
        assert restored[1] is None
        assert restored[2] == fixture["token_hash"]
        assert json.loads(restored[3]) == ["read", "write"]
        assert restored[4] == "Migrated CLI"
        assert restored[5] == fixture["prev_id"]
        assert by_id[fixture["prev_id"]][2] == hashlib.sha256(b"old").hexdigest()
    finally:
        con.close()

    command.upgrade(config, "head")
    assert asyncio.run(_resolve_on_db_url(db_url, fixture["token"])) is not None


def test_legacy_scope_mapping_and_closed_scope_vocabulary():
    assert mcp_bindings.scopes_from_legacy(["read", "write"]) == [
        "career.read",
        "career.propose",
    ]
    assert mcp_bindings.scopes_to_legacy(["career.read", "career.propose"]) == [
        "read",
        "write",
    ]
    sentinel = "SENTINEL_SCOPE_SECRET_0123456789"
    with pytest.raises(ValidationError) as error:
        mcp_bindings.normalize_scopes([sentinel])
    assert sentinel not in str(error.value)


async def test_unknown_scope_http_error_does_not_echo_input_and_sets_no_store(client, auth_headers):
    sentinel = "SENTINEL_SCOPE_SECRET_0123456789"
    response = await client.post(
        "/api/v1/me/mcp-clients",
        json={"label": "Bad scope", "scopes": [sentinel]},
        headers=auth_headers,
    )
    assert response.status_code == 400
    assert sentinel not in response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["pragma"] == "no-cache"


async def test_pairing_expiry_days_propagates_to_exchanged_binding_token(client, auth_headers, db):
    from datetime import UTC, datetime, timedelta

    from app.ai.mcp_server import token_verifier

    user_id = UUID(_uid(auth_headers))
    before = datetime.now(UTC)
    pair = await client.post(
        "/api/v1/me/mcp-clients/pair",
        json={"label": "Expiring", "scopes": ["career.read"], "expires_in_days": 2},
        headers=auth_headers,
    )
    assert pair.status_code == 200, pair.text
    assert pair.headers["cache-control"] == "no-store"
    assert pair.headers["pragma"] == "no-cache"
    assert pair.json()["expires_in_days"] == 2
    code = pair.json()["code"]
    bootstrap = {
        "Host": LOOPBACK_HOST,
        "Origin": LOOPBACK_ORIGIN,
        "Content-Type": "application/json",
    }
    exchanged = await client.post(EXCHANGE_URL, json={"code": code}, headers=bootstrap)
    assert exchanged.status_code == 200, exchanged.text
    assert exchanged.headers["cache-control"] == "no-store"
    assert exchanged.headers["pragma"] == "no-cache"
    body = exchanged.json()
    expires_at = datetime.fromisoformat(body["expires_at"])
    assert (
        before + timedelta(days=2, seconds=-5)
        <= expires_at
        <= before + timedelta(days=2, seconds=30)
    )
    token = body["token"]
    verifier = token_verifier()
    assert await verifier.verify_for_path(token, "/mcp") is not None

    # Expire the persisted grant and prove the token is rejected at expiry.
    grant = (await db.execute(select(McpClientGrant))).scalars().one()
    grant.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    await db.commit()
    assert await mcp_bindings.resolve_token(db, token) is None
    assert await verifier.verify_for_path(token, "/mcp") is None

    # Pairing also accepts explicit expiry in the service; past expiry is dead.
    from app.services.profile.profiles_service import get_or_create_default

    profile = await get_or_create_default(db, user_id)
    past_code, _ttl = mcp_bindings.issue_pairing_code(
        user_id=user_id,
        profile_id=profile.id if profile else None,
        scopes=["career.read"],
        label="Past",
        binding_expires_at=datetime.now(UTC) - timedelta(days=1),
    )
    _binding, past_grant, past_token = await mcp_bindings.exchange_pairing_code(db, past_code)
    await db.commit()
    assert past_grant.expires_at is not None
    assert await mcp_bindings.resolve_token(db, past_token) is None


async def test_create_binding_rejects_foreign_or_missing_profile(auth_headers, db):
    from app.services.profile.profiles_service import get_or_create_default

    user_id = UUID(_uid(auth_headers))
    own_profile = await get_or_create_default(db, user_id)
    assert own_profile is not None

    foreign_headers = mint_session_headers(
        email="foreign-profile-owner@example.com", family_bound=False
    )
    foreign_profile_raw = default_profile_id(_uid(foreign_headers))
    if foreign_profile_raw is None:
        from app.services.profile.profiles_service import get_or_create_default as create_default

        foreign_profile = await create_default(db, UUID(_uid(foreign_headers)))
        foreign_profile_id = foreign_profile.id
    else:
        foreign_profile_id = UUID(foreign_profile_raw)

    with pytest.raises(ValidationError):
        await mcp_bindings.create_binding(
            db,
            user_id=user_id,
            profile_id=foreign_profile_id,
            label="Foreign",
            scopes=["career.read"],
        )
    with pytest.raises(ValidationError):
        await mcp_bindings.create_binding(
            db,
            user_id=user_id,
            profile_id=UUID(int=0),
            label="Missing",
            scopes=["career.read"],
        )
    with pytest.raises(ValidationError):
        await mcp_bindings.create_binding(
            db,
            user_id=None,
            profile_id=foreign_profile_id,
            label="Instance",
            scopes=["career.read"],
        )

    binding, grant, _token = await mcp_bindings.create_binding(
        db,
        user_id=user_id,
        profile_id=own_profile.id,
        label="Own",
        scopes=["career.read"],
    )
    assert binding.profile_id == own_profile.id
    assert grant.profile_id == own_profile.id


async def test_instance_token_verifier_is_path_aware_and_rejects_descriptor_remote(
    client, auth_headers, db, monkeypatch
):
    from app.ai.mcp_server import token_verifier

    _binding, _grant, plaintext = await mcp_bindings.create_binding(
        db,
        user_id=UUID(_uid(auth_headers)),
        label="Legacy verifier",
        scopes=["career.read", "career.propose"],
        legacy_local_only=True,
    )
    await db.commit()
    verifier = token_verifier()
    assert await verifier.verify_for_path(plaintext, "/api/v1/mcp-server") is not None
    assert await verifier.verify_for_path(plaintext, "/mcp") is not None
    for path in (
        "/api/v1/mcp-server/descriptor",
        "/api/v1/mcp-server/anything",
        "/mcp/extra",
        "/api/v1/oauth/token",
        "/.well-known/oauth-protected-resource/api/v1/mcp-server",
    ):
        assert await verifier.verify_for_path(plaintext, path) is None, path
    monkeypatch.setenv("MCP_REMOTE_ENABLED", "true")
    assert await verifier.verify_for_path(plaintext, "/api/v1/mcp-server") is None
    assert await verifier.verify_for_path(plaintext, "/mcp") is None


def test_verify_machine_token_unknown_and_descriptor_fail_closed():
    assert (
        mcp_bindings.verify_machine_token(
            {"path": "/api/v1/mcp-server"}, "unknown-opaque-bearer-token"
        )
        is False
    )
    assert (
        mcp_bindings.verify_machine_token(
            {"path": "/api/v1/mcp-server/descriptor"}, "unknown-opaque-bearer-token"
        )
        is False
    )
    assert (
        mcp_bindings.verify_machine_token(
            {"path": "/api/v1/mcp-server"}, "eyJhbGciOiJub25lIn0.eyJzdWIiOiJ4In0.no"
        )
        is False
    )


async def test_pairing_endpoints_are_rate_limited_per_profile_and_ip(
    client, auth_headers, monkeypatch
):
    from app.core.config import settings
    from app.middleware import RATE_LIMIT_POLICY

    monkeypatch.setattr(settings, "ratelimit_enabled", True)
    monkeypatch.setattr(settings, "ratelimit_mcp", 2)
    RATE_LIMIT_POLICY.counter.clear()

    for _ in range(2):
        pair = await client.post(
            "/api/v1/me/mcp-clients/pair", json={"label": "Rate"}, headers=auth_headers
        )
        assert pair.status_code == 200, pair.text
    limited = await client.post(
        "/api/v1/me/mcp-clients/pair", json={"label": "Rate"}, headers=auth_headers
    )
    assert limited.status_code == 429
    assert "retry-after" in limited.headers
    _assert_no_store(limited)

    code = pair.json()["code"]
    bootstrap = {
        "Host": LOOPBACK_HOST,
        "Origin": LOOPBACK_ORIGIN,
        "Content-Type": "application/json",
    }
    exchanged = await client.post(EXCHANGE_URL, json={"code": code}, headers=bootstrap)
    assert exchanged.status_code == 200, exchanged.text
    invalid = await client.post(
        EXCHANGE_URL, json={"code": "not-a-real-code-value"}, headers=bootstrap
    )
    assert invalid.status_code in (400, 401, 403)
    blocked_exchange = await client.post(
        EXCHANGE_URL, json={"code": "not-a-real-code-value"}, headers=bootstrap
    )
    assert blocked_exchange.status_code == 429
    assert "retry-after" in blocked_exchange.headers
    _assert_no_store(blocked_exchange)


async def test_legacy_local_only_verifier_paths_remote_switch_and_oauth_rejection(
    client, auth_headers, db, monkeypatch
):
    _binding, _grant, plaintext = await mcp_bindings.create_binding(
        db,
        user_id=UUID(_uid(auth_headers)),
        label="Legacy CLI",
        scopes=["career.read", "career.propose"],
        legacy_local_only=True,
    )
    await db.commit()

    assert await mcp_bindings.resolve_token(db, plaintext, path="/api/v1/mcp-server") is not None
    assert await mcp_bindings.resolve_token(db, plaintext, path="/mcp") is not None
    assert await mcp_bindings.resolve_token(db, plaintext, path="/api/v1/oauth/token") is None
    assert mcp_bindings.verify_machine_token({"path": "/api/v1/oauth/token"}, plaintext) is False

    monkeypatch.setenv("MCP_REMOTE_ENABLED", "true")
    assert mcp_bindings.remote_enabled() is True
    assert await mcp_bindings.resolve_token(db, plaintext) is None
    assert mcp_bindings.verify_machine_token({"path": "/api/v1/mcp-server"}, plaintext) is False
    assert mcp_bindings.verify_machine_token({"path": "/mcp"}, plaintext) is False

    # Remote authorization-server routes remain unmounted/default-off.
    assert (await client.get("/.well-known/oauth-authorization-server")).status_code == 404
    assert (await client.get("/api/v1/oauth/token")).status_code == 404
    assert (await client.post("/api/v1/oauth/register", json={})).status_code in (401, 404)
    legacy_remote = await client.get(
        "/api/v1/me/mcp-clients", headers={"Authorization": f"Bearer {plaintext}"}
    )
    assert legacy_remote.status_code in (401, 403)

    # The legacy opaque hash token cannot satisfy the OAuth access-JWT verifier.
    from nx_auth.mcp_oauth import McpSigningKeys, McpTokenError, verify_mcp_access_token

    keys = McpSigningKeys.generate()
    with pytest.raises(McpTokenError):
        verify_mcp_access_token(
            keys,
            plaintext,
            issuer="https://career.example",
            allowed_scopes=("career.read", "career.propose"),
        )


async def test_remote_switch_rejects_legacy_machine_request_end_to_end(
    client, commit_mcp_token, monkeypatch
):
    plaintext = commit_mcp_token(legacy_local_only=True)[2]
    monkeypatch.setenv("MCP_REMOTE_ENABLED", "true")
    response = await client.post(
        "/api/v1/mcp-server",
        json={
            "jsonrpc": "2.0",
            "id": 0,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "probe", "version": "0"},
            },
        },
        headers={
            "Authorization": f"Bearer {plaintext}",
            "Accept": "application/json, text/event-stream",
        },
    )
    assert response.status_code in (401, 403)
