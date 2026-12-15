"""Tenant-scoped, content-addressed persona media asset storage.

Assets live in ``ai_persona_media_assets`` (portable PostgreSQL/SQLite, so
backup/restore and account erasure cover them through the datastore). The
table is keyed per uploader + SHA-256 content address + kind; persona rows
store only the reference shape. Serving is authenticated and scoped to the
caller (owner or a persona visible to the caller); reference-aware reclaim
deletes rows no live identity/draft points at.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.persona_model import AIPersona, AIPersonaDraft, AIPersonaMediaAsset
from app.models.user_model import User
from app.services.persona_media import MEDIA_PATH_RE, NormalizedImage


def identity_asset_ids(avatar: Any, tags: Sequence[Any] | None) -> set[str]:
    """Asset ids referenced by one stored avatar/tags identity payload."""
    found: set[str] = set()
    if isinstance(avatar, Mapping):
        asset_id = avatar.get("asset_id")
        if isinstance(asset_id, str) and asset_id:
            found.add(asset_id)
    for tag in tags or []:
        if isinstance(tag, Mapping):
            asset_id = tag.get("asset_id")
            if isinstance(asset_id, str) and asset_id:
                found.add(asset_id)
    return found


def asset_id_from_url(url: str) -> str | None:
    match = MEDIA_PATH_RE.fullmatch(url)
    return match.group(1) if match else None


async def store_asset(
    db: AsyncSession,
    user: User,
    *,
    kind: str,
    normalized: NormalizedImage,
) -> AIPersonaMediaAsset:
    """Insert or reuse one uploader/kind/content-addressed asset row."""
    existing = (
        (
            await db.execute(
                select(AIPersonaMediaAsset).where(
                    AIPersonaMediaAsset.owner_user_id == user.id,
                    AIPersonaMediaAsset.asset_id == normalized.sha256,
                    AIPersonaMediaAsset.kind == kind,
                )
            )
        )
        .scalars()
        .first()
    )
    if existing is not None:
        return existing
    row = AIPersonaMediaAsset(
        owner_user_id=user.id,
        asset_id=normalized.sha256,
        kind=kind,
        content_type=normalized.content_type,
        width=normalized.width,
        height=normalized.height,
        bytes=normalized.byte_size,
        sha256=normalized.sha256,
        data=normalized.data,
        thumb_data=normalized.thumb_data,
        thumb_width=normalized.thumb_width,
        thumb_height=normalized.thumb_height,
        thumb_bytes=normalized.thumb_byte_size,
    )
    db.add(row)
    await db.flush()
    return row


async def _visible_persona_rows(db: AsyncSession, user: User) -> list[AIPersona]:
    query = select(AIPersona).where(AIPersona.deleted_at.is_(None))
    if user.is_admin:
        query = query.where(
            or_(
                AIPersona.scope == "system",
                (AIPersona.scope == "user") & (AIPersona.user_id == user.id),
            )
        )
    else:
        query = query.where(
            or_(
                (AIPersona.scope == "user") & (AIPersona.user_id == user.id),
                (AIPersona.scope == "system") & (AIPersona.status == "published"),
            )
        )
    return list((await db.execute(query)).scalars().all())


async def asset_referenced_by_visible_persona(db: AsyncSession, user: User, asset_id: str) -> bool:
    for persona in await _visible_persona_rows(db, user):
        if asset_id in identity_asset_ids(persona.avatar, persona.tags):
            return True
    return False


async def resolve_referenceable_asset(
    db: AsyncSession,
    user: User,
    asset_id: str,
    *,
    kind: str,
) -> AIPersonaMediaAsset | None:
    """Return a same-scope asset of ``kind`` the caller may reference."""
    rows = list(
        (
            await db.execute(
                select(AIPersonaMediaAsset)
                .where(
                    AIPersonaMediaAsset.asset_id == asset_id,
                    AIPersonaMediaAsset.kind == kind,
                )
                .order_by(AIPersonaMediaAsset.created_at, AIPersonaMediaAsset.id)
            )
        )
        .scalars()
        .all()
    )
    if not rows:
        return None
    for row in rows:
        if row.owner_user_id == user.id:
            return row
    if await asset_referenced_by_visible_persona(db, user, asset_id):
        return rows[0]
    return None


async def read_accessible_asset(
    db: AsyncSession,
    user: User,
    asset_id: str,
) -> AIPersonaMediaAsset | None:
    """Return the row used to serve ``asset_id`` to the authenticated caller."""
    rows = list(
        (
            await db.execute(
                select(AIPersonaMediaAsset)
                .where(AIPersonaMediaAsset.asset_id == asset_id)
                .order_by(AIPersonaMediaAsset.created_at, AIPersonaMediaAsset.id)
            )
        )
        .scalars()
        .all()
    )
    if not rows:
        return None
    for row in rows:
        if row.owner_user_id == user.id:
            return row
    if await asset_referenced_by_visible_persona(db, user, asset_id):
        return rows[0]
    return None


async def _referenced_asset_ids(db: AsyncSession) -> set[str]:
    referenced: set[str] = set()
    for avatar, tags in (
        await db.execute(
            select(AIPersona.avatar, AIPersona.tags).where(
                AIPersona.deleted_at.is_(None),
                AIPersona.status != "archived",
            )
        )
    ).all():
        referenced |= identity_asset_ids(avatar, tags)
    for avatar, tags in (
        await db.execute(
            select(AIPersonaDraft.avatar, AIPersonaDraft.tags)
            .join(AIPersona, AIPersona.id == AIPersonaDraft.persona_id)
            .where(AIPersona.deleted_at.is_(None), AIPersona.status != "archived")
        )
    ).all():
        referenced |= identity_asset_ids(avatar, tags)
    return referenced


async def reclaim_unreferenced_assets(
    db: AsyncSession,
    candidate_asset_ids: Iterable[str] | None = None,
    *,
    owner_user_id: uuid.UUID | None = None,
) -> int:
    """Delete asset rows whose content id no persona/draft references.

    ``candidate_asset_ids=None`` sweeps stored assets (an orphan sweep); a
    candidate set scopes reclaim to the ids a mutation just detached.
    ``owner_user_id`` keeps a tenant's mutation from reclaiming another
    uploader's identical content-addressed row.
    """
    referenced = await _referenced_asset_ids(db)
    query = delete(AIPersonaMediaAsset)
    if owner_user_id is not None:
        query = query.where(AIPersonaMediaAsset.owner_user_id == owner_user_id)
    if candidate_asset_ids is None:
        if referenced:
            query = query.where(~AIPersonaMediaAsset.asset_id.in_(referenced))
        result = await db.execute(query)
        return int(getattr(result, "rowcount", 0) or 0)
    candidates = {asset_id for asset_id in candidate_asset_ids if asset_id} - referenced
    if not candidates:
        return 0
    result = await db.execute(query.where(AIPersonaMediaAsset.asset_id.in_(candidates)))
    return int(getattr(result, "rowcount", 0) or 0)


async def purge_owner_assets(db: AsyncSession, owner_user_id: uuid.UUID) -> int:
    """Explicit erasure helper: remove every asset owned by one uploader."""
    result = await db.execute(
        delete(AIPersonaMediaAsset).where(AIPersonaMediaAsset.owner_user_id == owner_user_id)
    )
    return int(getattr(result, "rowcount", 0) or 0)
