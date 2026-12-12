"""Career adapters for the plan-88b auth-kit admin seam (transactional user admin)."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from nx_auth.audit import AuditEvent
from nx_auth.passwords import hash_password
from nx_auth.protocols import LastAdminError
from sqlalchemy import select

from app.models.identity_model import AuditEvent as AuditEventRow
from tests.conftest import auth_kit, session_headers, user_id_from_headers


class _NoopSink:
    def record_in_session(self, session, event) -> None:
        del session, event


class _FailingSink:
    def record_in_session(self, session, event) -> None:
        del session, event
        raise RuntimeError("audit lane down")


def _admin_event(user_id: str, actor: str = "admin") -> AuditEvent:
    return AuditEvent(
        actor=actor,
        action="admin.user_update",
        resource=user_id,
        outcome="ok",
    )


async def test_admin_user_routes_mutate_and_audit_atomically(client, db, auth_headers):
    created = await client.post(
        "/api/v1/auth/register",
        json={"email": "kit-target@example.com", "password": "supersecret1"},
    )
    assert created.status_code == 201, created.text
    target_id = user_id_from_headers(session_headers(created))

    patched = await client.patch(
        f"/api/v1/admin/users/{target_id}",
        json={"is_active": False},
        headers=auth_headers,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["is_active"] is False

    reset = await client.post(
        f"/api/v1/admin/users/{target_id}/reset-password",
        json={"new_password": "supersecret2"},
        headers=auth_headers,
    )
    assert reset.status_code == 204, reset.text

    forced = await client.post(
        f"/api/v1/admin/users/{target_id}/force-logout",
        headers=auth_headers,
    )
    assert forced.status_code == 204, forced.text

    rows = (
        await db.execute(
            select(AuditEventRow.action, AuditEventRow.outcome, AuditEventRow.details).where(
                AuditEventRow.action.in_(
                    ["admin.user_update", "admin.password_reset", "admin.force_logout"]
                )
            )
        )
    ).all()
    assert {
        "admin.user_update",
        "admin.password_reset",
        "admin.force_logout",
    } <= {action for action, _outcome, _details in rows}
    assert all(outcome == "ok" for _action, outcome, _details in rows)
    update_row = next(row for row in rows if row.action == "admin.user_update")
    assert update_row.details == {"is_active": "false"}


async def test_injected_audit_failure_rolls_back_role_change(auth_headers):
    store = auth_kit().users
    target = store.create(
        email="kit-rollback@example.com",
        password_hash=hash_password("supersecret1"),
        is_admin=False,
    )

    with pytest.raises(RuntimeError, match="audit lane down"):
        store.apply_user_mutation(
            target.id,
            is_admin=True,
            guard_last_admin=True,
            audit=_FailingSink(),
            audit_event=_admin_event(target.id),
        )

    reloaded = store.get(target.id)
    assert reloaded is not None
    assert reloaded.is_admin is False


async def test_last_admin_race_leaves_one_active_admin(auth_headers):
    store = auth_kit().users
    first = store.get_by_email("student@example.com")
    assert first is not None and first.is_admin
    second = store.create(
        email="kit-second-admin@example.com",
        password_hash=hash_password("supersecret1"),
        is_admin=True,
    )

    def _demote(user_id: str) -> str:
        try:
            store.apply_user_mutation(
                user_id,
                is_admin=False,
                guard_last_admin=True,
                audit=_NoopSink(),
                audit_event=_admin_event(user_id),
            )
            return "ok"
        except LastAdminError:
            return "denied"

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(_demote, first.id), pool.submit(_demote, second.id)]
        outcomes = [future.result() for future in futures]

    assert sorted(outcomes) == ["denied", "ok"]
    active_admins = [user for user in store.list() if user.is_admin and user.is_active]
    assert len(active_admins) == 1


async def test_install_declares_the_recorded_step_up_delta():
    from app.main import app

    assert app.state.auth.step_up_mode == "delta"
