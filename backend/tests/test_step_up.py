"""Career's auth-kit password step-up adoption (plan 89).

The kit owns the closed action vocabulary and the enforcement point; career
owns the proof store (`step_up_proofs`) and mounts the kit's
`POST /api/v1/auth/step-up`. A proof is a fresh password re-authentication
bound to one session family and one action, so it can never authorize another
family or another action.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import jwt
from nx_auth.stepup import StepUpAction
from sqlalchemy import select

from app.models.identity_model import AuditEvent as AuditEventRow
from tests.conftest import (
    auth_kit,
    mint_session_headers,
    register_user,
    session_headers,
    user_id_from_headers,
)
from tests.test_migrations import _configured

REPO_ROOT = Path(__file__).resolve().parents[2]
PASSWORD = "supersecret1"


def _family_id(headers: dict) -> str:
    claims = jwt.decode(
        headers["Authorization"].split(" ", 1)[1], options={"verify_signature": False}
    )
    return str(claims["fid"])


async def _proof(client, headers: dict, action: str, password: str = PASSWORD) -> object:
    return await client.post(
        "/api/v1/auth/step-up",
        json={"action": action, "password": password},
        headers=headers,
    )


async def _admin_and_target(client) -> tuple[dict, dict, str]:
    admin = await register_user(client, "stepup-admin@example.com", PASSWORD)
    target = await register_user(client, "stepup-target@example.com", PASSWORD)
    return admin, target, user_id_from_headers(target)


async def test_role_change_requires_a_fresh_password_proof(client):
    admin, _target, target_id = await _admin_and_target(client)

    denied = await client.patch(
        f"/api/v1/admin/users/{target_id}",
        json={"is_admin": False},
        headers=admin,
    )
    assert denied.status_code == 403, denied.text
    assert denied.json()["detail"] == {
        "code": "step_up_required",
        "action": "role_change",
    }

    issued = await _proof(client, admin, "role_change")
    assert issued.status_code == 200, issued.text
    assert issued.json()["action"] == "role_change"

    allowed = await client.patch(
        f"/api/v1/admin/users/{target_id}",
        json={"is_admin": False},
        headers=admin,
    )
    assert allowed.status_code == 200, allowed.text


async def test_reset_and_force_logout_each_need_their_own_action_proof(client):
    admin, _target, target_id = await _admin_and_target(client)

    reset_denied = await client.post(
        f"/api/v1/admin/users/{target_id}/reset-password",
        json={"new_password": "supersecret2"},
        headers=admin,
    )
    assert reset_denied.status_code == 403, reset_denied.text
    assert reset_denied.json()["detail"]["action"] == "reset_credential"

    force_denied = await client.post(
        f"/api/v1/admin/users/{target_id}/force-logout",
        headers=admin,
    )
    assert force_denied.status_code == 403, force_denied.text
    assert force_denied.json()["detail"]["action"] == "force_logout"

    assert (await _proof(client, admin, "reset_credential")).status_code == 200
    reset = await client.post(
        f"/api/v1/admin/users/{target_id}/reset-password",
        json={"new_password": "supersecret2"},
        headers=admin,
    )
    assert reset.status_code == 204, reset.text

    assert (await _proof(client, admin, "force_logout")).status_code == 200
    forced = await client.post(
        f"/api/v1/admin/users/{target_id}/force-logout",
        headers=admin,
    )
    assert forced.status_code == 204, forced.text


async def test_a_proof_for_one_action_never_authorizes_another(client):
    admin, _target, target_id = await _admin_and_target(client)

    assert (await _proof(client, admin, "role_change")).status_code == 200
    denied = await client.post(
        f"/api/v1/admin/users/{target_id}/reset-password",
        json={"new_password": "supersecret2"},
        headers=admin,
    )
    assert denied.status_code == 403, denied.text
    assert denied.json()["detail"] == {
        "code": "step_up_required",
        "action": "reset_credential",
    }


async def test_wrong_password_is_401_and_audited_as_denied(client, db):
    await register_user(client, "stepup-admin@example.com", PASSWORD)
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "stepup-admin@example.com", "password": PASSWORD},
    )
    admin = session_headers(login)

    failed = await _proof(client, admin, "role_change", password="not-the-password")
    assert failed.status_code == 401, failed.text
    assert failed.json()["detail"] == {"code": "step_up_failed"}

    rows = (
        await db.execute(
            select(AuditEventRow.outcome).where(
                AuditEventRow.action == "auth.step_up",
                AuditEventRow.resource == "role_change",
            )
        )
    ).all()
    assert ("denied",) in rows


async def test_a_missing_session_family_fails_closed(client):
    # A session token without a family (`fid`), the familyless local-boot
    # shape: a family-bound proof is impossible.
    auth_headers = mint_session_headers(family_bound=False, grant_config_proofs=False)
    response = await client.post(
        "/api/v1/auth/step-up",
        json={"action": "role_change", "password": "fixture-password-career"},
        headers=auth_headers,
    )
    assert response.status_code == 403, response.text
    assert response.json()["detail"] == {"code": "step_up_unavailable"}


async def test_an_expired_proof_is_refused(client):
    admin, _target, target_id = await _admin_and_target(client)
    family = _family_id(admin)
    store = auth_kit().step_up_store
    assert store is not None
    issued_at = datetime.now(UTC) - timedelta(minutes=20)
    store.register(
        family_id=family,
        action=StepUpAction.ROLE_CHANGE,
        methods=("password",),
        issued_at=issued_at,
        expires_at=issued_at + timedelta(minutes=1),
    )
    assert (
        store.valid(
            family_id=family,
            action=StepUpAction.ROLE_CHANGE,
            now=datetime.now(UTC),
        )
        is False
    )

    denied = await client.patch(
        f"/api/v1/admin/users/{target_id}",
        json={"is_admin": False},
        headers=admin,
    )
    assert denied.status_code == 403, denied.text
    assert denied.json()["detail"] == {
        "code": "step_up_required",
        "action": "role_change",
    }


async def test_a_proof_is_bound_to_the_session_family(client):
    admin, _target, target_id = await _admin_and_target(client)
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "stepup-admin@example.com", "password": PASSWORD},
    )
    other_family = session_headers(login)
    assert _family_id(other_family) != _family_id(admin)

    assert (await _proof(client, admin, "role_change")).status_code == 200
    denied = await client.patch(
        f"/api/v1/admin/users/{target_id}",
        json={"is_admin": False},
        headers=other_family,
    )
    assert denied.status_code == 403, denied.text
    assert denied.json()["detail"]["action"] == "role_change"

    assert (await _proof(client, other_family, "role_change")).status_code == 200
    allowed = await client.patch(
        f"/api/v1/admin/users/{target_id}",
        json={"is_admin": False},
        headers=other_family,
    )
    assert allowed.status_code == 200, allowed.text


def test_step_up_store_roundtrip():
    kit = auth_kit()
    user = kit.users.create(
        email="stepup-store@example.com",
        password_hash=None,
        is_admin=False,
    )
    family = kit.sessions.create(
        user_id=user.id,
        refresh_jti_hash="a" * 64,
        expires_at=datetime.now(UTC) + timedelta(days=1),
        absolute_expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    now = datetime.now(UTC)
    kit.step_up_store.register(
        family_id=family,
        action=StepUpAction.DELETE,
        methods=("password",),
        issued_at=now,
        expires_at=now + timedelta(minutes=10),
    )
    assert kit.step_up_store.valid(family_id=family, action=StepUpAction.DELETE, now=now)
    assert not kit.step_up_store.valid(family_id=family, action=StepUpAction.EXPORT, now=now)
    # Replace, not duplicate: the unique (family, action) row now expires.
    kit.step_up_store.register(
        family_id=family,
        action=StepUpAction.DELETE,
        methods=("password",),
        issued_at=now,
        expires_at=now - timedelta(seconds=1),
    )
    assert not kit.step_up_store.valid(family_id=family, action=StepUpAction.DELETE, now=now)


def test_step_up_store_roundtrips_on_sqlite(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.auth.stores import CareerStepUpStore
    from app.models.base import Base
    from app.models.identity_model import AuthSession, StepUpProof
    from app.models.user_model import User

    engine = create_engine(f"sqlite:///{tmp_path / 'store.db'}")
    Base.metadata.create_all(
        engine,
        tables=[User.__table__, AuthSession.__table__, StepUpProof.__table__],
    )
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    now = datetime.now(UTC)
    with factory() as session:
        user = User(id=uuid.uuid4(), email="sqlite-store@example.com")
        session.add(user)
        session.flush()
        family = AuthSession(
            id=uuid.uuid4(),
            user_id=user.id,
            refresh_jti_hash="b" * 64,
            expires_at=now + timedelta(days=1),
            absolute_expires_at=now + timedelta(days=7),
        )
        session.add(family)
        session.commit()
        family_id = str(family.id)

    store = CareerStepUpStore(factory)
    store.register(
        family_id=family_id,
        action=StepUpAction.ROLE_CHANGE,
        methods=("password",),
        issued_at=now,
        expires_at=now + timedelta(minutes=10),
    )
    assert store.valid(family_id=family_id, action=StepUpAction.ROLE_CHANGE, now=now)
    store.register(
        family_id=family_id,
        action=StepUpAction.ROLE_CHANGE,
        methods=("password",),
        issued_at=now,
        expires_at=now - timedelta(seconds=1),
    )
    assert not store.valid(family_id=family_id, action=StepUpAction.ROLE_CHANGE, now=now)


def test_step_up_proof_migration_roundtrips_on_sqlite(tmp_path, monkeypatch):
    from alembic import command
    from app.core.config import settings

    db_path = tmp_path / "stepup.db"
    db_url = f"sqlite+aiosqlite:///{db_path}"
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = _configured()

    def tables() -> set[str]:
        connection = sqlite3.connect(db_path)
        try:
            return {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' "
                    "AND name NOT LIKE 'sqlite_%' AND name != 'alembic_version'"
                )
            }
        finally:
            connection.close()

    command.upgrade(config, "0028")
    assert "step_up_proofs" not in tables()

    command.upgrade(config, "head")
    assert "step_up_proofs" in tables()
    connection = sqlite3.connect(db_path)
    try:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(step_up_proofs)")}
    finally:
        connection.close()
    assert {
        "id",
        "family_id",
        "action",
        "methods",
        "issued_at",
        "expires_at",
    } <= columns

    command.downgrade(config, "0028")
    assert "step_up_proofs" not in tables()


def test_career_step_up_contract_modes():
    """Career's declared step-up rows are real mechanisms, not dated deltas.

    The configuration surfaces (`ai.tasks`, `tools.personas`,
    `tools.connectors`, `app.audit`) joined `app.users` in the auth-kit
    mechanism; any future career row still on the delta must stay owned and
    unexpired until it gets a proof test.
    """
    contract = json.loads(
        (REPO_ROOT / "contracts" / "admin-surface.json").read_text(encoding="utf-8")
    )
    today = datetime.now(UTC).date()
    mechanism = {"app.users", "ai.tasks", "tools.personas", "tools.connectors", "app.audit"}
    for resource in contract["resources"]:
        config = (resource.get("product_configs") or {}).get("career-assistant")
        if not isinstance(config, dict):
            continue
        safety = config.get("safety") or {}
        step_up = safety.get("step_up") or {}
        if not safety.get("requires_step_up"):
            continue
        if resource["id"] in mechanism:
            assert step_up.get("mode") == "mechanism", resource["id"]
            assert step_up.get("test"), resource["id"]
            assert "owner" not in step_up and "expiry" not in step_up, resource["id"]
            continue
        assert step_up.get("mode") == "delta", resource["id"]
        assert step_up.get("owner") == "career", resource["id"]
        assert date.fromisoformat(step_up["expiry"]) >= today, resource["id"]


def test_delta_mode_enforcement_is_a_noop():
    from types import SimpleNamespace

    from nx_auth.stepup import enforce_step_up

    kit = SimpleNamespace(step_up_mode="delta", step_up=None)
    # Must not raise or touch the verifier: a recorded delta is explicit.
    enforce_step_up(kit, object(), object(), StepUpAction.EXPORT)
