"""Admin-action audit writer over the identity ``audit_events`` table (plan 88b).

The retrieval emitter is deliberately closed to ``vector.*`` and the provider
emitter to ``provider.*``; admin/config mutations need their own explicit
vocabulary instead of widening either guard. This writer owns the
``admin.*`` config actions plus the audit-read rows, keeps the same
append-only table, and never commits on its own: mutations call :func:`emit`
in their transaction so an audit failure aborts the write.

Resources are ids and keys only — never provider keys, tokens, passwords or
URL credentials.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.identity_model import AuditEvent

logger = logging.getLogger(__name__)

ADMIN_AUDIT_ACTIONS = frozenset(
    {
        "admin.ai.provider.create",
        "admin.ai.provider.update",
        "admin.ai.provider.delete",
        "admin.ai.provider.setup",
        "admin.ai.model.create",
        "admin.ai.model.update",
        "admin.ai.model.delete",
        "admin.ai.task.update",
        "admin.ai.default.set",
        "admin.ai.search_provider.create",
        "admin.ai.search_provider.update",
        "admin.ai.search_provider.delete",
        "admin.ai.search_provider.move",
        "admin.tool.grant",
        "admin.tool.revoke",
        "admin.mcp.server.register",
        "admin.mcp.server.remove",
        "admin.mcp.server.enable",
        "admin.mcp.server.refresh",
        "admin.mcp.tool.enable",
        "admin.mcp.write_switch",
        "admin.mcp.token.mint",
        "admin.mcp.token.rotate",
        "admin.mcp.token.revoke",
        "audit.read",
        "audit.export",
    }
)

READ_DEBOUNCE = timedelta(minutes=15)
RESOURCE_LIMIT = 500


def resource(*parts: str | None, **fields: Any) -> str:
    """Build a bounded structured resource reference (ids and keys only)."""
    values = [str(part) for part in parts if part]
    for key, value in fields.items():
        if value is not None:
            values.append(f"{key}={value}")
    return ";".join(values)[:RESOURCE_LIMIT]


def audit_event(
    *,
    actor: str | uuid.UUID,
    action: str,
    resource_ref: str,
    outcome: str = "ok",
    tenant_id: uuid.UUID | None = None,
) -> AuditEvent:
    """Build (but do not commit) one allowlisted admin audit row."""
    if action not in ADMIN_AUDIT_ACTIONS:
        raise ValueError(f"unknown admin audit action {action!r}")
    return AuditEvent(
        actor=str(actor),
        action=action,
        resource=resource_ref[:RESOURCE_LIMIT],
        outcome=str(outcome),
        tenant_id=tenant_id,
    )


async def emit(
    db: AsyncSession,
    *,
    actor: str | uuid.UUID,
    action: str,
    resource_ref: str,
    outcome: str = "ok",
    tenant_id: uuid.UUID | None = None,
) -> AuditEvent:
    """Add the audit row to the caller's transaction (no commit)."""
    event = audit_event(
        actor=actor,
        action=action,
        resource_ref=resource_ref,
        outcome=outcome,
        tenant_id=tenant_id,
    )
    db.add(event)
    return event


async def _recent(
    db: AsyncSession,
    *,
    actor: str | uuid.UUID,
    action: str,
    resource_ref: str,
    debounce: timedelta,
) -> bool:
    since = datetime.now(UTC) - debounce
    found = (
        (
            await db.execute(
                select(AuditEvent.id)
                .where(
                    AuditEvent.actor == str(actor),
                    AuditEvent.action == action,
                    AuditEvent.resource == resource_ref,
                    AuditEvent.created_at >= since,
                )
                .limit(1)
            )
        )
        .scalars()
        .first()
    )
    return found is not None


async def _write_read_event(db: AsyncSession, event: AuditEvent) -> None:
    db.add(event)
    await db.commit()


async def record_read(
    db: AsyncSession,
    *,
    actor: str | uuid.UUID,
    action: str,
    surface: str,
    debounce: timedelta = READ_DEBOUNCE,
) -> bool:
    """Write one debounced read/export audit row, best-effort.

    An audit-lane outage must never lock operators out of the surface that
    reveals the outage, so failures are logged and swallowed after a
    rollback. The debounce key is actor + action + surface + window.
    """
    resource_ref = resource(f"surface:{surface}")
    try:
        if await _recent(
            db,
            actor=actor,
            action=action,
            resource_ref=resource_ref,
            debounce=debounce,
        ):
            return False
        event = audit_event(
            actor=actor,
            action=action,
            resource_ref=resource_ref,
            outcome="ok",
        )
        await _write_read_event(db, event)
        return True
    except Exception:
        logger.warning("audit read/export row could not be written", exc_info=True)
        try:
            await db.rollback()
        except Exception:  # pragma: no cover - defensive
            logger.debug("rollback after failed audit read row also failed", exc_info=True)
        return False


__all__ = [
    "ADMIN_AUDIT_ACTIONS",
    "READ_DEBOUNCE",
    "RESOURCE_LIMIT",
    "audit_event",
    "emit",
    "record_read",
    "resource",
]
