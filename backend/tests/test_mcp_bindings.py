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
from tests.conftest import _uid

LOOPBACK_HOST = "127.0.0.1:8090"
LOOPBACK_ORIGIN = "http://127.0.0.1:8090"
EXCHANGE_URL = f"http://{LOOPBACK_HOST}/api/v1/me/mcp-clients/exchange"


def _alembic_config(monkeypatch: pytest.MonkeyPatch, db_url: str) -> Config:
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    return Config("alembic.ini")


async def test_connected_clients_api_lifecycle_never_exposes_hashes(client, auth_headers, db):
    created = await client.post(
        "/api/v1/me/mcp-clients",
        json={"label": "My laptop", "scopes": ["career.read"]},
        headers=auth_headers,
    )
    assert created.status_code == 201, created.text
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
    assert rotated.json()["token"] != body["token"]
    assert rotated.json()["rotated_from_id"] == binding_id

    revoked = await client.delete(
        f"/api/v1/me/mcp-clients/{rotated.json()['id']}", headers=auth_headers
    )
    assert revoked.status_code == 204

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
    token = exchanged.json()["token"]
    assert token
    assert exchanged.json()["scopes"] == ["career.read", "career.propose"]
    assert "token_hash" not in exchanged.json()

    replay = await client.post(EXCHANGE_URL, json={"code": code}, headers=bootstrap_headers)
    assert replay.status_code in (400, 401, 403)

    wrong = await client.post(
        EXCHANGE_URL, json={"code": "not-a-real-code-value"}, headers=bootstrap_headers
    )
    assert wrong.status_code in (400, 401, 403)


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
    with pytest.raises(ValidationError):
        mcp_bindings.normalize_scopes(["career.admin"])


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
    client, auth_headers, db, monkeypatch
):
    _binding, _grant, plaintext = await mcp_bindings.create_binding(
        db,
        user_id=UUID(_uid(auth_headers)),
        label="Legacy CLI",
        scopes=["career.read"],
        legacy_local_only=True,
    )
    await db.commit()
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
