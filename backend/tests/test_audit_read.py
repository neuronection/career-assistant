"""Audit read/export parity: debounced read rows, caps and total headers (plan 88b)."""

from sqlalchemy import func, select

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


async def test_audit_read_row_is_debounced(client, db, auth_headers):
    first = await client.get("/api/v1/admin/audit/overview", headers=auth_headers)
    assert first.status_code == 200
    second = await client.get("/api/v1/admin/audit/overview", headers=auth_headers)
    assert second.status_code == 200

    count = (
        await db.execute(select(func.count(AuditEvent.id)).where(AuditEvent.action == "audit.read"))
    ).scalar()
    assert count == 1


async def test_audit_read_failure_is_best_effort(client, db, auth_headers, monkeypatch):
    async def _boom(*args, **kwargs):
        raise RuntimeError("audit lane down")

    monkeypatch.setattr(admin_audit, "_write_read_event", _boom)

    response = await client.get("/api/v1/admin/audit/overview", headers=auth_headers)
    assert response.status_code == 200
    count = (
        await db.execute(select(func.count(AuditEvent.id)).where(AuditEvent.action == "audit.read"))
    ).scalar()
    assert count == 0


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
