"""Persona feature flags (plan 87a §4 / plan 253).

``ai.personas_enabled`` is a DB ``AppSetting`` (career's feature-config
store), never an env var, and defaults off. The persona media upload
kill-switch ``ai.personas_media_upload_enabled`` also lives in the instance
settings store with a default-true Settings/env fallback for operators who
need to roll back to the inline data_url path before the DB is reachable.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.settings_model import AppSetting

PERSONAS_FLAG_KEY = "ai.personas_enabled"
PERSONA_MEDIA_UPLOAD_FLAG_KEY = "ai.personas_media_upload_enabled"
PERSONAS_LOCALIZE_FLAG_KEY = "ai.personas_localize_enabled"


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


async def persona_localize_enabled(db: AsyncSession) -> bool:
    """True only when the instance explicitly enabled AI persona localization."""
    value = (
        await db.execute(
            select(AppSetting.value).where(AppSetting.key == PERSONAS_LOCALIZE_FLAG_KEY)
        )
    ).scalar_one_or_none()
    if not isinstance(value, dict):
        return False
    return bool(value.get("enabled", False))


async def set_persona_localize_enabled(db: AsyncSession, enabled: bool) -> None:
    """Test/admin seam to flip the localization flag without an env knob."""
    row = (
        await db.execute(select(AppSetting).where(AppSetting.key == PERSONAS_LOCALIZE_FLAG_KEY))
    ).scalar_one_or_none()
    if row is None:
        db.add(
            AppSetting(
                key=PERSONAS_LOCALIZE_FLAG_KEY,
                value={"enabled": bool(enabled)},
                description="AI-assisted persona localization (plan 250)",
            )
        )
    else:
        row.value = {"enabled": bool(enabled)}
    await db.flush()


async def persona_media_upload_enabled(db: AsyncSession) -> bool:
    """True unless the operator disabled persona media uploads."""
    value = (
        await db.execute(
            select(AppSetting.value).where(AppSetting.key == PERSONA_MEDIA_UPLOAD_FLAG_KEY)
        )
    ).scalar_one_or_none()
    if isinstance(value, bool):
        return value
    if isinstance(value, dict) and "enabled" in value:
        return bool(value.get("enabled"))
    return bool(settings.personas_media_upload_enabled)


async def set_persona_media_upload_enabled(db: AsyncSession, enabled: bool) -> None:
    """Instance-setting seam for the upload kill-switch/rollback flag."""
    row = (
        await db.execute(select(AppSetting).where(AppSetting.key == PERSONA_MEDIA_UPLOAD_FLAG_KEY))
    ).scalar_one_or_none()
    if row is None:
        db.add(
            AppSetting(
                key=PERSONA_MEDIA_UPLOAD_FLAG_KEY,
                value={"enabled": bool(enabled)},
                description="Persona media uploads",
            )
        )
    else:
        row.value = {"enabled": bool(enabled)}
    await db.flush()
