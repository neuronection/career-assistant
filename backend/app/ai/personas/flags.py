"""Persona feature flag (plan 87a §4).

The flag is a DB ``AppSetting`` (career's feature-config store), never an env
var. Off is the default and is byte-identical to the pre-persona behaviour.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.settings_model import AppSetting

PERSONAS_FLAG_KEY = "ai.personas_enabled"


async def personas_enabled(db: AsyncSession) -> bool:
    """True only when the instance explicitly enabled personas."""
    value = (
        await db.execute(select(AppSetting.value).where(AppSetting.key == PERSONAS_FLAG_KEY))
    ).scalar_one_or_none()
    if not isinstance(value, dict):
        return False
    return bool(value.get("enabled", False))


async def set_personas_enabled(db: AsyncSession, enabled: bool) -> None:
    """Test/admin seam to flip the flag without an env knob."""
    row = (
        await db.execute(select(AppSetting).where(AppSetting.key == PERSONAS_FLAG_KEY))
    ).scalar_one_or_none()
    if row is None:
        db.add(
            AppSetting(
                key=PERSONAS_FLAG_KEY,
                value={"enabled": bool(enabled)},
                description="Persona presets (plan 87a)",
            )
        )
    else:
        row.value = {"enabled": bool(enabled)}
    await db.flush()
