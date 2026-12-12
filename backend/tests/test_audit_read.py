"""Audit read/export parity: debounced read rows, caps and total headers (plan 88b)."""

import asyncio
import csv
import io
import uuid
from typing import Any

from sqlalchemy import event, func, select

from app.models.ai_model import AIGeneration
from app.models.identity_model import AuditEvent
from app.services.audit import admin as admin_audit


def _generation(*, error: str = "") -> AIGeneration:
    return AIGeneration(
        task_type="chat",
        provider="openai",
        model="gpt-4o-mini",
        prompt="hello",
        tokens_in=10,
        tokens_out=5,
        latency_ms=100.0,
        status="ok",
        error=error,
    )


async def _read_rows(db) -> list[AuditEvent]:
    return list(
        (await db.execute(select(AuditEvent).where(AuditEvent.action == "audit.read"))).scalars()
    )


async def test_every_audit_get_surface_writes_a_read_row(client, db, auth_headers):
    direct_events = await client.get("/api/v1/admin/audit/events", headers=auth_headers)
    assert direct_events.status_code == 200
    jobs_tab = await client.get("/api/v1/admin/audit/jobs?window=24h", headers=auth_headers)
    assert jobs_tab.status_code == 200
    generations_tab = await client.get(
        "/api/v1/admin/audit/ai/generations?window=24h", headers=auth_headers
    )
    assert generations_tab.status_code == 200

    resources = {row.resource for row in await _read_rows(db)}
    assert "surface:events" in resources
    assert "surface:jobs" in resources
    assert "surface:ai_generations" in resources


async def test_audit_read_row_is_debounced(client, db, auth_headers):
    first = await client.get("/api/v1/admin/audit/overview", headers=auth_headers)
    assert first.status_code == 200
    second = await client.get("/api/v1/admin/audit/overview", headers=auth_headers)
    assert second.status_code == 200

    count = (
        await db.execute(
            select(func.count(AuditEvent.id)).where(
                AuditEvent.action == "audit.read",
                AuditEvent.resource == "surface:overview",
            )
        )
    ).scalar()
    assert count == 1


async def test_audit_read_failure_is_best_effort_and_alarmed(client, db, auth_headers, monkeypatch):
    admin_audit.reset_audit_read_failure_metric()
    alerts: list[admin_audit.AuditReadFailureSnapshot] = []
    remove_hook = admin_audit.register_audit_read_alert_hook(alerts.append)

    async def _boom(*args, **kwargs):
        raise RuntimeError("audit lane down")

    monkeypatch.setattr(admin_audit, "_record_in_session", _boom)
    try:
        response = await client.get("/api/v1/admin/audit/overview", headers=auth_headers)
    finally:
        remove_hook()

    assert response.status_code == 200
    count = (
        await db.execute(select(func.count(AuditEvent.id)).where(AuditEvent.action == "audit.read"))
    ).scalar()
    assert count == 0
    snapshot = admin_audit.audit_read_failure_snapshot()
    assert snapshot.count == 1
    assert "audit lane down" in snapshot.last_error
    assert len(alerts) == 1
    assert alerts[0].count == 1
    admin_audit.reset_audit_read_failure_metric()


async def test_audit_read_does_not_commit_or_rollback_the_callers_session(db):
    admin_audit.reset_audit_read_failure_metric()
    generation = _generation()
    db.add(generation)
    await db.flush()

    commits: list[Any] = []
    rollbacks: list[Any] = []

    def _commit(_session) -> None:
        commits.append(True)

    def _rollback(_session) -> None:
        rollbacks.append(True)

    event.listen(db.sync_session, "after_commit", _commit)
    event.listen(db.sync_session, "after_rollback", _rollback)
    try:
        wrote = await admin_audit.record_read(
            actor=uuid.uuid4(),
            action="audit.read",
            surface="pending-mutation",
        )
    finally:
        event.remove(db.sync_session, "after_commit", _commit)
        event.remove(db.sync_session, "after_rollback", _rollback)

    assert wrote is True
    assert commits == []
    assert rollbacks == []
    assert await db.get(AIGeneration, generation.id) is not None


async def test_audit_read_debounce_is_concurrency_safe(db):
    admin_audit.reset_audit_read_failure_metric()
    actor = uuid.uuid4()
    results = await asyncio.gather(
        *(
            admin_audit.record_read(
                actor=actor,
                action="audit.read",
                surface="concurrency",
            )
            for _ in range(8)
        )
    )
    assert results.count(True) == 1
    count = (
        await db.execute(
            select(func.count(AuditEvent.id)).where(
                AuditEvent.action == "audit.read",
                AuditEvent.resource == "surface:concurrency",
            )
        )
    ).scalar()
    assert count == 1


async def test_audit_export_total_cap_and_debounce(client, db, auth_headers, monkeypatch):
    db.add_all([_generation(), _generation(error="=SUM(A1:A9)")])
    await db.flush()

    import app.services.audit.queries as audit_queries

    monkeypatch.setattr(audit_queries, "EXPORT_LIMIT", 1)

    first = await client.get(
        "/api/v1/admin/audit/export?stream=ai&window=24h", headers=auth_headers
    )
    assert first.status_code == 200
    assert first.headers["x-audit-total"] == "2"
    assert first.headers["x-audit-truncated"] == "true"
    assert len(first.text.strip().splitlines()) == 2

    second = await client.get(
        "/api/v1/admin/audit/export?stream=ai&window=24h", headers=auth_headers
    )
    assert second.status_code == 200
    assert second.headers["x-audit-total"] == "2"

    count = (
        await db.execute(
            select(func.count(AuditEvent.id)).where(AuditEvent.action == "audit.export")
        )
    ).scalar()
    assert count == 1


async def test_export_neutralizes_controls_and_redacts_error_secrets(client, db, auth_headers):
    secret = "Bearer abcdefghijklmnop sk-1234567890 postgres://user:pass@db.internal/app"
    db.add_all(
        [
            _generation(error=f"\t=SUM(A1:A9) {secret}"),
            _generation(error='\r=HYPERLINK("http://evil")'),
        ]
    )
    await db.flush()

    response = await client.get(
        "/api/v1/admin/audit/export?stream=ai&window=24h", headers=auth_headers
    )
    assert response.status_code == 200
    assert "abcdefghijklmnop" not in response.text
    assert "sk-1234567890" not in response.text
    assert "postgres://user:pass@" not in response.text

    rows = list(csv.reader(io.StringIO(response.text)))
    error_index = rows[0].index("error")
    errors = [row[error_index] for row in rows[1:]]
    assert any(cell.startswith("'\t=SUM(A1:A9)") for cell in errors)
    assert any(cell.startswith("'\r=HYPERLINK") for cell in errors)
    secret_cell = next(cell for cell in errors if "Bearer" in cell)
    assert "Bearer ***" in secret_cell
    assert "***" in secret_cell
