"""MCP server admin policy setting (plan 258 T3.2).

Token/binding lifecycle moved to :mod:`app.services.mcp.bindings`. This
module keeps the single admin policy switch that enables the proposal-only
``profile_update`` capability (default on; proposals never mutate directly)
and the legacy settings-key fallback for upgraded instances.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.audit import admin as admin_audit
from app.services.mcp.bindings import hash_token as hash_token

PROPOSE_SETTING_KEY = "mcp.propose_enabled"
WRITE_SETTING_KEY = "mcp.write_enabled"
DEFAULT_PROPOSE_ENABLED = True


async def _setting_value(db: AsyncSession, key: str) -> bool | None:
    from app.models.settings_model import AppSetting

    row = (await db.execute(select(AppSetting).where(AppSetting.key == key))).scalars().first()
    if row is None:
        return None
    value = row.value or {}
    return bool(value.get("enabled"))


async def propose_enabled(db: AsyncSession) -> bool:
    """Whether the proposal-only profile_update capability is exposed."""
    value = await _setting_value(db, PROPOSE_SETTING_KEY)
    if value is not None:
        return value
    legacy = await _setting_value(db, WRITE_SETTING_KEY)
    if legacy is not None:
        return legacy
    return DEFAULT_PROPOSE_ENABLED


async def set_propose_enabled(
    db: AsyncSession,
    enabled: bool,
    *,
    actor: UUID | None = None,
    action: str = "admin.mcp_server.update",
) -> bool:
    from app.models.settings_model import AppSetting

    row = (
        (await db.execute(select(AppSetting).where(AppSetting.key == PROPOSE_SETTING_KEY)))
        .scalars()
        .first()
    )
    if row is None:
        db.add(
            AppSetting(
                key=PROPOSE_SETTING_KEY,
                value={"enabled": bool(enabled)},
                description="MCP proposal-only tools (Class-B cards; never direct writes)",
            )
        )
    else:
        row.value = {"enabled": bool(enabled)}
    if actor is not None:
        await admin_audit.emit(
            db,
            actor=actor,
            action=action,
            resource_ref=admin_audit.resource(enabled=bool(enabled)),
        )
    await db.commit()
    return bool(enabled)


async def write_enabled(db: AsyncSession) -> bool:
    return await propose_enabled(db)


async def set_write_enabled(
    db: AsyncSession,
    enabled: bool,
    *,
    actor: UUID | None = None,
    action: str = "admin.mcp_server.update",
) -> bool:
    return await set_propose_enabled(db, enabled, actor=actor, action=action)
