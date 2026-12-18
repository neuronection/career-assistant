"""MCP epoch/restore fail-closed gate and backup-restore revocation
(plan 258 T3.2 / §4.3 store/restore ownership).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import delete, select
from sqlalchemy.exc import OperationalError

from app.core.config import settings
from app.models.mcp_binding_model import (
    McpClientGrant,
    McpEpochState,
    McpReplayClaim,
    McpRevocationMeta,
    McpRevokedEpoch,
)
from app.services.mcp import bindings as mcp_bindings
from tests.conftest import _uid


async def _reset_epoch_tables(db) -> None:
    await db.execute(delete(McpReplayClaim))
    await db.execute(delete(McpRevokedEpoch))
    await db.execute(delete(McpRevocationMeta))
    await db.execute(delete(McpEpochState))
    await db.commit()


async def test_ensure_epoch_ready_fails_closed_when_missing_or_uninitialized(db):
    await _reset_epoch_tables(db)
    with pytest.raises(mcp_bindings.McpEpochNotReady):
        await mcp_bindings.ensure_epoch_ready(session=db)

    db.add(McpEpochState(id=1, epoch=0, initialized=False))
    await db.commit()
    with pytest.raises(mcp_bindings.McpEpochNotReady):
        await mcp_bindings.ensure_epoch_ready(session=db)

    ready = await mcp_bindings.ensure_epoch_ready(session=db, initialize_if_missing=True)
    assert ready.initialized is True
    assert ready.epoch == 1
    row = await db.get(McpEpochState, 1)
    assert row is not None and row.initialized is True


async def test_epoch_mismatch_bumps_and_revokes_old_bindings_and_replays(auth_headers, db):
    await _reset_epoch_tables(db)
    await mcp_bindings.ensure_epoch_ready(session=db, initialize_if_missing=True)
    binding, grant, plaintext = await mcp_bindings.create_binding(
        db,
        user_id=UUID(_uid(auth_headers)),
        label="Old binding",
        scopes=["career.read"],
    )
    db.add(
        McpReplayClaim(
            binding_id=str(binding.id),
            jti="jti-restore",
            expires_at=datetime.now(UTC) + timedelta(minutes=5),
        )
    )
    await db.commit()
    assert await mcp_bindings.resolve_token(db, plaintext) is not None

    old_epoch = (await db.get(McpEpochState, 1)).epoch
    ready = await mcp_bindings.ensure_epoch_ready(session=db, expected_epoch=999)
    assert ready.epoch == old_epoch + 1
    assert ready.bumped is True
    db.expire_all()
    assert await mcp_bindings.resolve_token(db, plaintext) is None
    binding_row = await db.get(McpClientGrant, grant.id)
    assert binding_row is not None and binding_row.revoked_at is not None
    binding_parent = await db.get(mcp_bindings.McpClientBinding, binding.id)
    assert binding_parent is not None and binding_parent.revoked_at is not None
    claims = (await db.execute(select(McpReplayClaim))).scalars().all()
    assert claims == []
    revoked_epoch = await db.get(McpRevokedEpoch, old_epoch)
    assert revoked_epoch is not None
    meta = await db.get(McpRevocationMeta, 1)
    assert meta is not None and meta.revoked_before_epoch == ready.epoch


async def test_restore_marker_change_revokes_old_artifacts_before_serving(db):
    await _reset_epoch_tables(db)
    first = await mcp_bindings.ensure_epoch_ready(
        session=db, initialize_if_missing=True, restore_marker="boot:1"
    )
    assert first.epoch == 1
    binding, _grant, plaintext = await mcp_bindings.create_binding(
        db, user_id=None, label="Legacy", scopes=["career.read"]
    )
    await db.commit()
    assert await mcp_bindings.resolve_token(db, plaintext) is not None

    restored = await mcp_bindings.ensure_epoch_ready(
        session=db, restore_marker="restore:backup-2026"
    )
    assert restored.epoch == first.epoch + 1
    assert restored.bumped is True
    db.expire_all()
    assert await mcp_bindings.resolve_token(db, plaintext) is None
    token_row = (
        (await db.execute(select(McpClientGrant).where(McpClientGrant.binding_id == binding.id)))
        .scalars()
        .one()
    )
    assert token_row.revoked_at is not None
    epoch_row = await db.get(McpEpochState, 1)
    assert epoch_row is not None and epoch_row.restore_marker == "restore:backup-2026"


async def test_boot_epoch_gate_fails_closed_on_conflicting_restore_signals(
    client, db, monkeypatch, tmp_path
):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    await _reset_epoch_tables(db)
    first = await mcp_bindings.ensure_epoch_ready(
        session=db, initialize_if_missing=True, restore_marker="boot:1"
    )
    (tmp_path / "mcp_epoch_boot.json").write_text(
        json.dumps({"epoch": first.epoch, "restore_marker": "boot:1"})
    )
    # A persistent env marker must not shadow a different local restore marker.
    mcp_bindings.write_restore_marker(tmp_path, "file-backup.zip")
    monkeypatch.setenv("CAREER_MCP_RESTORE_MARKER", "restore:stale-env-marker")
    with pytest.raises(mcp_bindings.McpStoreUnavailable):
        await mcp_bindings.boot_epoch_gate()
    db.expire_all()
    row = await db.get(McpEpochState, 1)
    assert row is not None
    assert int(row.epoch) == first.epoch
    assert row.restore_marker == "boot:1"

    # An env expected epoch cannot silently replace the persisted boot epoch.
    monkeypatch.delenv("CAREER_MCP_RESTORE_MARKER")
    monkeypatch.setenv("CAREER_MCP_EXPECTED_EPOCH", str(first.epoch + 1))
    with pytest.raises(mcp_bindings.McpStoreUnavailable):
        await mcp_bindings.boot_epoch_gate()
    db.expire_all()
    row = await db.get(McpEpochState, 1)
    assert row is not None and int(row.epoch) == first.epoch


async def test_ensure_epoch_ready_fails_closed_when_store_unavailable(db, monkeypatch):
    await _reset_epoch_tables(db)
    await mcp_bindings.ensure_epoch_ready(session=db, initialize_if_missing=True)

    async def _broken(_db):
        raise OperationalError("SELECT", {}, Exception("database down"))

    monkeypatch.setattr(mcp_bindings, "_epoch_row", _broken)
    with pytest.raises(mcp_bindings.McpStoreUnavailable):
        await mcp_bindings.ensure_epoch_ready(session=db)


async def test_create_binding_requires_initialized_epoch(db):
    await _reset_epoch_tables(db)
    with pytest.raises(mcp_bindings.McpEpochNotReady):
        await mcp_bindings.create_binding(
            db, user_id=None, label="No epoch", scopes=["career.read"]
        )


async def test_mount_lifespan_fails_closed_when_epoch_store_missing_or_uninitialized(
    client, db, monkeypatch, tmp_path
):
    from app.main import create_app

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    await _reset_epoch_tables(db)
    application = create_app()
    with pytest.raises(mcp_bindings.McpEpochNotReady):
        async with application.state.mcp_asgi.lifespan(application):
            pass  # pragma: no cover

    db.add(McpEpochState(id=1, epoch=0, initialized=False))
    await db.commit()
    with pytest.raises(mcp_bindings.McpEpochNotReady):
        async with application.state.mcp_asgi.lifespan(application):
            pass  # pragma: no cover


async def test_full_lifespan_restore_marker_bumps_and_revokes_before_serving(
    client, db, auth_headers, monkeypatch, tmp_path
):
    from app.main import create_app

    del client
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    await _reset_epoch_tables(db)
    first = await mcp_bindings.ensure_epoch_ready(
        session=db, initialize_if_missing=True, restore_marker="boot:1"
    )
    binding, grant, plaintext = await mcp_bindings.create_binding(
        db,
        user_id=UUID(_uid(auth_headers)),
        label="Pre-restore",
        scopes=["career.read"],
    )
    db.add(
        McpReplayClaim(
            binding_id=str(binding.id),
            jti="restore-replay",
            expires_at=datetime.now(UTC) + timedelta(minutes=5),
        )
    )
    await db.commit()
    assert await mcp_bindings.resolve_token(db, plaintext) is not None

    # Durable boot continuity says the old epoch/marker was live; the local
    # backup-restore hook then writes a new restore marker outside the DB.
    (tmp_path / "mcp_epoch_boot.json").write_text(
        json.dumps({"epoch": first.epoch, "restore_marker": "boot:1"})
    )
    marker = mcp_bindings.write_restore_marker(tmp_path, "backup-test.zip")

    application = create_app()
    async with application.router.lifespan_context(application):
        db.expire_all()
        assert await mcp_bindings.resolve_token(db, plaintext) is None
        binding_row = await db.get(mcp_bindings.McpClientBinding, binding.id)
        grant_row = await db.get(McpClientGrant, grant.id)
        assert binding_row is not None and binding_row.revoked_at is not None
        assert grant_row is not None and grant_row.revoked_at is not None
        assert (await db.execute(select(McpReplayClaim))).scalars().all() == []
        revoked_epoch = await db.get(McpRevokedEpoch, first.epoch)
        assert revoked_epoch is not None
        meta = await db.get(McpRevocationMeta, 1)
        epoch_row = await db.get(McpEpochState, 1)
        assert epoch_row is not None
        new_epoch = int(epoch_row.epoch)
        assert new_epoch == first.epoch + 1
        assert epoch_row.restore_marker == marker
        assert meta is not None and meta.revoked_before_epoch == new_epoch
        state = json.loads((tmp_path / "mcp_epoch_boot.json").read_text())
        assert state == {"epoch": new_epoch, "restore_marker": marker}

    # A subsequent normal boot with matching continuity does not bump again.
    second = await mcp_bindings.boot_epoch_gate()
    assert second.epoch == new_epoch
    assert second.bumped is False
