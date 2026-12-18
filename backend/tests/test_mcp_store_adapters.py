"""Auth-kit MCP store adapter atomicity/epoch tests (plan 258 T3.2).

The SQL adapters implement the auth-kit ``ReplayStore``/``EpochStore``/
``RevocationStore`` protocols over Career's schema. Two-worker tests prove
single-use replay and revocation writes do not turn a duplicate race into a
store outage, and an epoch bump revokes old bindings/grants/replay receipts.
"""

from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime, timedelta

from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.models.mcp_binding_model import (
    McpClientBinding,
    McpClientGrant,
    McpEpochState,
    McpReplayClaim,
    McpRevocationMeta,
    McpRevokedEpoch,
)
from app.services.mcp import bindings as mcp_bindings


def _session_factory(tmp_path, monkeypatch):
    from alembic import command

    db_path = tmp_path / "mcp-store.db"
    db_url = f"sqlite+aiosqlite:///{db_path}"
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    command.upgrade(Config("alembic.ini"), "head")
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"timeout": 30, "check_same_thread": False},
    )
    return sessionmaker(bind=engine, expire_on_commit=False), engine


def test_sql_epoch_store_bump_revokes_bindings_grants_and_replay(tmp_path, monkeypatch):
    factory, engine = _session_factory(tmp_path, monkeypatch)
    now = datetime.now(UTC)
    binding_id = uuid.uuid4()
    grant_id = uuid.uuid4()
    token_hash = "a" * 64
    with factory() as session:
        epoch_row = session.get(McpEpochState, 1)
        assert epoch_row is not None and epoch_row.initialized is True
        session.add(
            McpClientBinding(
                id=binding_id,
                binding_kind="local",
                owner_kind="instance",
                label="Epoch adapter",
                legacy_local_only=False,
                epoch=int(epoch_row.epoch),
                created_at=now,
                updated_at=now,
            )
        )
        session.add(
            McpClientGrant(
                id=grant_id,
                binding_id=binding_id,
                token_hash=token_hash,
                scopes=["career.read"],
                allowlist={"course_ids": [], "node_ids": []},
                legacy_local_only=False,
                epoch=int(epoch_row.epoch),
                created_at=now,
                updated_at=now,
            )
        )
        session.add(
            McpReplayClaim(
                binding_id=str(binding_id),
                jti="epoch-replay",
                expires_at=now + timedelta(minutes=5),
                created_at=now,
                updated_at=now,
            )
        )
        session.commit()

    epoch_store = mcp_bindings.SqlMcpEpochStore(factory)
    assert epoch_store.bump_epoch("restore", now=now) == 2
    revocation_store = mcp_bindings.SqlMcpRevocationStore(factory)
    assert revocation_store.is_epoch_revoked(1) is True
    with factory() as session:
        binding = session.get(McpClientBinding, binding_id)
        grant = session.get(McpClientGrant, grant_id)
        assert binding is not None and binding.revoked_at is not None
        assert binding.revocation_reason == "restore"
        assert grant is not None and grant.revoked_at is not None
        assert session.get(McpReplayClaim, (str(binding_id), "epoch-replay")) is None
        assert session.get(McpRevokedEpoch, 1) is not None
        meta = session.get(McpRevocationMeta, 1)
        assert meta is not None and meta.revoked_before_epoch == 2
    engine.dispose()


def test_sql_epoch_store_two_worker_bumps_are_atomic(tmp_path, monkeypatch):
    factory, engine = _session_factory(tmp_path, monkeypatch)
    store = mcp_bindings.SqlMcpEpochStore(factory)
    now = datetime.now(UTC)
    barrier = threading.Barrier(2)
    results: list[int | Exception] = []
    lock = threading.Lock()

    def worker() -> None:
        barrier.wait()
        try:
            outcome: int | Exception = store.bump_epoch("restore", now=now)
        except Exception as error:  # pragma: no cover - test reports the failure
            outcome = error
        with lock:
            results.append(outcome)

    threads = [threading.Thread(target=worker), threading.Thread(target=worker)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert all(isinstance(result, int) for result in results), results
    assert sorted(results) == [2, 3]
    with factory() as session:
        epoch_row = session.get(McpEpochState, 1)
        meta = session.get(McpRevocationMeta, 1)
        assert epoch_row is not None and epoch_row.epoch == 3
        assert meta is not None and meta.revoked_before_epoch == 3
        assert session.get(McpRevokedEpoch, 1) is not None
        assert session.get(McpRevokedEpoch, 2) is not None
    engine.dispose()


def test_sql_replay_store_claim_is_atomic_under_two_workers(tmp_path, monkeypatch):
    factory, engine = _session_factory(tmp_path, monkeypatch)
    store = mcp_bindings.SqlMcpReplayStore(factory)
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=5)
    barrier = threading.Barrier(2)
    results: list[bool | Exception] = []
    lock = threading.Lock()

    def worker() -> None:
        barrier.wait()
        try:
            outcome: bool | Exception = store.claim(
                "binding-replay", "jti-one", expires_at=expires_at, now=now
            )
        except Exception as error:  # pragma: no cover - test reports the failure
            outcome = error
        with lock:
            results.append(outcome)

    threads = [threading.Thread(target=worker), threading.Thread(target=worker)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert all(isinstance(result, bool) for result in results), results
    assert sorted(results) == [False, True]
    assert store.is_claimed("binding-replay", "jti-one") is True
    assert store.purge_expired(now=now + timedelta(minutes=6)) == 1
    assert store.is_claimed("binding-replay", "jti-one") is False
    engine.dispose()


def test_sql_revocation_store_revoke_all_persists_missing_meta(tmp_path, monkeypatch):
    factory, engine = _session_factory(tmp_path, monkeypatch)
    with factory() as session:
        meta = session.get(McpRevocationMeta, 1)
        if meta is not None:
            session.delete(meta)
            session.commit()
    store = mcp_bindings.SqlMcpRevocationStore(factory)
    assert store.revoke_all("restore") == 1
    with factory() as session:
        meta = session.get(McpRevocationMeta, 1)
        assert meta is not None and meta.all_revoked is True
    assert store.is_revoked("binding", "any-binding") is True
    assert store.is_epoch_revoked(99) is True

    with factory() as session:
        meta = session.get(McpRevocationMeta, 1)
        if meta is not None:
            session.delete(meta)
            session.commit()
    assert store.revoke_all("restore", before_epoch=5) == 5
    with factory() as session:
        meta = session.get(McpRevocationMeta, 1)
        assert meta is not None
        assert meta.all_revoked is False
        assert meta.revoked_before_epoch == 5
    assert store.is_revoked("binding", "another-binding", epoch=4) is True
    assert store.is_revoked("binding", "another-binding", epoch=5) is False
    engine.dispose()


def test_sql_revocation_store_atomic_duplicate_and_epoch_cutoff(tmp_path, monkeypatch):
    factory, engine = _session_factory(tmp_path, monkeypatch)
    store = mcp_bindings.SqlMcpRevocationStore(factory)
    barrier = threading.Barrier(2)
    errors: list[Exception] = []
    lock = threading.Lock()

    def worker() -> None:
        barrier.wait()
        try:
            store.revoke("binding", "same-binding")
        except Exception as error:  # pragma: no cover - test reports the failure
            with lock:
                errors.append(error)

    threads = [threading.Thread(target=worker), threading.Thread(target=worker)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert store.is_revoked("binding", "same-binding") is True
    assert store.is_revoked("binding", "other-binding") is False

    store.revoke_epoch(3)
    assert store.is_epoch_revoked(3) is True
    assert store.is_revoked("binding", "other-binding", epoch=3) is True
    assert store.is_revoked("binding", "other-binding", epoch=2) is False

    store.revoke_all("restore", before_epoch=5)
    assert store.is_epoch_revoked(4) is True
    assert store.is_revoked("binding", "other-binding", epoch=4) is True
    assert store.is_revoked("binding", "other-binding", epoch=5) is False
    engine.dispose()
