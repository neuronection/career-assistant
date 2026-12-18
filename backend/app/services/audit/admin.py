"""Admin-action audit writer over the identity ``audit_events`` table (plan 88b).

The retrieval emitter is deliberately closed to ``vector.*`` and the provider
emitter to ``provider.*``; admin/config mutations need their own explicit
vocabulary instead of widening either guard. This writer owns the
``admin.*`` config actions plus the audit-read rows, keeps the same
append-only table, and never commits the caller's mutation transaction:
mutations call :func:`emit` in their transaction so an audit failure aborts
the write, while read rows use a short-lived session of their own.

Resources are ids and keys only — never provider keys, tokens, passwords or
URL credentials.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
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
        "admin.ai.web.update",
        "admin.ai.budget.create",
        "admin.ai.budget.delete",
        "admin.job.requeue",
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
        "admin.mcp_server.update",
        "admin.mcp_server.reset_credential",
        "admin.mcp_server.deactivate",
        "audit.read",
        "audit.export",
        # Plan 87a admin persona mutations (same transaction as the row).
        "persona.create",
        "persona.update",
        "persona.publish",
        "persona.archive",
        "persona.duplicate",
        "persona.default.set",
        "persona.default.lock",
        "persona.version.restore",
        "persona.draft.discard",
        "persona.locale.review",
        "persona.locale.unreview",
        "persona.localize",
    }
)

#: Turn-level persona audit vocabulary (plan 87a §6.4/§7.4). These rows ride
#: the caller's turn transaction and carry ids/hashes/reasons only — never
#: prompt text, templates or secrets.
PERSONA_AUDIT_ACTIONS = frozenset(
    {
        "persona.select",
        "persona.denied",
        "persona.fallback",
    }
)

AUDIT_ACTIONS = ADMIN_AUDIT_ACTIONS | PERSONA_AUDIT_ACTIONS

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
    """Build (but do not commit) one allowlisted audit row."""
    if action not in AUDIT_ACTIONS:
        raise ValueError(f"unknown audit action {action!r}")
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


@dataclass(frozen=True)
class AuditReadFailureSnapshot:
    """In-process metric/alert payload for a failed audit-read write."""

    count: int
    last_error: str
    last_at: datetime | None


_metric_lock = threading.Lock()
_read_failures = 0
_read_failure_last_error = ""
_read_failure_last_at: datetime | None = None
_alert_hooks: list[Callable[[AuditReadFailureSnapshot], None]] = []
_read_locks: dict[tuple[str, str, str], asyncio.Lock] = {}


def audit_read_failure_snapshot() -> AuditReadFailureSnapshot:
    """Current ``audit_read_failures_total`` counter for metrics/alerts."""
    with _metric_lock:
        return AuditReadFailureSnapshot(
            count=_read_failures,
            last_error=_read_failure_last_error,
            last_at=_read_failure_last_at,
        )


def register_audit_read_alert_hook(
    hook: Callable[[AuditReadFailureSnapshot], None],
) -> Callable[[], None]:
    """Register an alert sink (metrics exporter, pager, test); returns remove."""
    with _metric_lock:
        _alert_hooks.append(hook)

    def _remove() -> None:
        with _metric_lock:
            if hook in _alert_hooks:
                _alert_hooks.remove(hook)

    return _remove


def reset_audit_read_failure_metric() -> None:
    """Test/runbook helper: clear the in-process counter and hooks."""
    global _read_failures, _read_failure_last_error, _read_failure_last_at
    with _metric_lock:
        _read_failures = 0
        _read_failure_last_error = ""
        _read_failure_last_at = None
        _alert_hooks.clear()
    _read_locks.clear()


def _alarm_read_failure(exc: BaseException) -> None:
    global _read_failures, _read_failure_last_error, _read_failure_last_at
    now = datetime.now(UTC)
    with _metric_lock:
        _read_failures += 1
        _read_failure_last_error = f"{type(exc).__name__}: {exc}"[:300]
        _read_failure_last_at = now
        snapshot = AuditReadFailureSnapshot(
            count=_read_failures,
            last_error=_read_failure_last_error,
            last_at=now,
        )
        hooks = list(_alert_hooks)
    logger.error(
        "audit read row failed",
        exc_info=(type(exc), exc, exc.__traceback__),
        extra={
            "metric": "audit_read_failures_total",
            "metric_value": snapshot.count,
            "last_error": snapshot.last_error,
        },
    )
    for hook in hooks:
        try:
            hook(snapshot)
        except Exception:  # pragma: no cover - an alert sink must not hide the read
            logger.exception("audit read alert hook failed")


def _debounce_key(actor: str | uuid.UUID, action: str, resource_ref: str) -> str:
    return f"{actor}|{action}|{resource_ref}"


async def _recent(
    session: AsyncSession,
    *,
    actor: str | uuid.UUID,
    action: str,
    resource_ref: str,
    debounce: timedelta,
) -> bool:
    since = datetime.now(UTC) - debounce
    found = (
        (
            await session.execute(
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


async def _record_in_session(
    session: AsyncSession,
    *,
    actor: str | uuid.UUID,
    action: str,
    resource_ref: str,
    debounce: timedelta,
) -> bool:
    if await _recent(
        session,
        actor=actor,
        action=action,
        resource_ref=resource_ref,
        debounce=debounce,
    ):
        return False
    session.add(
        audit_event(
            actor=actor,
            action=action,
            resource_ref=resource_ref,
            outcome="ok",
        )
    )
    await session.commit()
    return True


async def record_read(
    *,
    actor: str | uuid.UUID,
    action: str,
    surface: str,
    debounce: timedelta = READ_DEBOUNCE,
) -> bool:
    """Write one debounced read/export audit row, best-effort.

    A short-lived session owns the write, so a pending mutation in the
    caller's session is never committed or rolled back by an audit read.
    Concurrent callers serialize on a Postgres advisory lock (and an
    in-process lock for the single-writer SQLite desktop profile). An
    audit-lane outage is counted and pushed to the alert hooks; it never
    locks operators out of the surface that reveals the outage.
    """
    resource_ref = resource(f"surface:{surface}")
    key = (str(actor), action, resource_ref)
    try:
        from app.core.database import AsyncSessionLocal

        async with AsyncSessionLocal() as session:
            dialect = session.bind.dialect.name if session.bind is not None else ""
            if dialect == "postgresql":
                await session.execute(
                    select(func.pg_advisory_xact_lock(func.hashtext(_debounce_key(*key)), 0))
                )
                return await _record_in_session(
                    session,
                    actor=actor,
                    action=action,
                    resource_ref=resource_ref,
                    debounce=debounce,
                )
            lock = _read_locks.setdefault(key, asyncio.Lock())
            async with lock:
                return await _record_in_session(
                    session,
                    actor=actor,
                    action=action,
                    resource_ref=resource_ref,
                    debounce=debounce,
                )
    except Exception as exc:
        _alarm_read_failure(exc)
        return False


__all__ = [
    "ADMIN_AUDIT_ACTIONS",
    "AUDIT_ACTIONS",
    "PERSONA_AUDIT_ACTIONS",
    "READ_DEBOUNCE",
    "RESOURCE_LIMIT",
    "AuditReadFailureSnapshot",
    "audit_event",
    "audit_read_failure_snapshot",
    "emit",
    "record_read",
    "register_audit_read_alert_hook",
    "reset_audit_read_failure_metric",
    "resource",
]
