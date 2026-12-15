"""Tenant-scoped, content-addressed persona media storage.

The bytes and bounded thumbnails live in the configured family object store
(`app.storage`: local filesystem on desktop/self-host, S3 or Azure Blob on
cloud deployments) under opaque, uploader-scoped content-addressed keys.
Metadata rows in ``ai_persona_media_assets`` carry only the object keys and
content facts (portable PostgreSQL/SQLite). Persona rows store only the
reference shape. Serving is authenticated and scoped to the caller (owner or
a persona visible to the caller); reference-aware reclaim deletes object
bytes + metadata rows no live identity/draft points at.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterable, Mapping, Sequence
from functools import partial
from typing import Any

import anyio
from sqlalchemy import delete, event, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.models.persona_model import AIPersona, AIPersonaDraft, AIPersonaMediaAsset
from app.models.user_model import User
from app.services.persona_media import MEDIA_PATH_RE, NormalizedImage
from app.storage.bootstrap import current_store
from app.storage.object_storage import ObjectStore, tenant_key

logger = logging.getLogger(__name__)


def asset_object_key(owner_user_id: uuid.UUID | str, asset_id: str) -> str:
    """Canonical content-addressed object key: ``tenants/<owner>/persona-media/<sha>``."""
    return tenant_key(str(owner_user_id), "persona-media", asset_id)


def asset_thumb_object_key(owner_user_id: uuid.UUID | str, asset_id: str) -> str:
    """Bounded-thumbnail key beside the canonical object for ``asset_id``."""
    return tenant_key(str(owner_user_id), "persona-media", f"{asset_id}-thumb")


def _store_or_current(store: ObjectStore | None) -> ObjectStore:
    return store if store is not None else current_store()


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


async def _delete_key_best_effort(store: ObjectStore, key: str | None) -> None:
    if not key:
        return
    try:
        await anyio.to_thread.run_sync(store.delete, key)
    except Exception as exc:
        logger.warning("Persona media object cleanup failed: %s", type(exc).__name__)


def delete_asset_objects_sync(
    rows: Iterable[AIPersonaMediaAsset],
    *,
    store: ObjectStore | None = None,
) -> None:
    """Best-effort synchronous object deletion for identity-store erasure."""
    obj_store = _store_or_current(store)
    for row in rows:
        for key in (row.object_key, row.thumb_object_key):
            if not key:
                continue
            try:
                obj_store.delete(key)
            except Exception as exc:
                logger.warning("Persona media object erase failed: %s", type(exc).__name__)


_PENDING_CLEANUP_KEY = "_persona_media_pending_cleanup"


def _queue_object_cleanup(
    db: AsyncSession,
    rows: Sequence[AIPersonaMediaAsset],
    store: ObjectStore | None = None,
) -> None:
    """Remember object keys until the metadata transaction commits.

    Deleting bytes inside an open transaction would leave dangling metadata
    references if the transaction rolled back (for example a failed audit or
    commit). The session ``after_commit`` hook performs the best-effort delete
    only once the row removal is durable; ``after_rollback`` discards it.
    """
    queues: list[tuple[list[AIPersonaMediaAsset], ObjectStore | None]] = db.info.setdefault(
        _PENDING_CLEANUP_KEY, []
    )
    queues.append((list(rows), store))


def _run_pending_cleanup(info: dict[str, Any]) -> None:
    queued = info.pop(_PENDING_CLEANUP_KEY, None)
    if not queued:
        return
    for rows, store in queued:
        try:
            obj_store = _store_or_current(store)
        except Exception as exc:
            logger.warning("Persona media store unavailable during cleanup: %s", type(exc).__name__)
            continue
        delete_asset_objects_sync(rows, store=obj_store)


def _discard_pending_cleanup(info: dict[str, Any]) -> None:
    info.pop(_PENDING_CLEANUP_KEY, None)


event.listen(Session, "after_commit", lambda session: _run_pending_cleanup(session.info))
event.listen(Session, "after_rollback", lambda session: _discard_pending_cleanup(session.info))


async def store_asset(
    db: AsyncSession,
    user: User,
    *,
    kind: str,
    normalized: NormalizedImage,
    store: ObjectStore | None = None,
) -> AIPersonaMediaAsset:
    """Write objects, then insert the metadata row; clean up on partial failure."""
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
    obj_store = _store_or_current(store)
    object_key = asset_object_key(user.id, normalized.sha256)
    thumb_key = asset_thumb_object_key(user.id, normalized.sha256)
    await anyio.to_thread.run_sync(
        partial(
            obj_store.put,
            object_key,
            normalized.data,
            content_type=normalized.content_type,
        )
    )
    try:
        await anyio.to_thread.run_sync(
            partial(
                obj_store.put,
                thumb_key,
                normalized.thumb_data,
                content_type=normalized.content_type,
            )
        )
    except Exception:
        await _delete_key_best_effort(obj_store, object_key)
        raise
    row = AIPersonaMediaAsset(
        owner_user_id=user.id,
        asset_id=normalized.sha256,
        kind=kind,
        content_type=normalized.content_type,
        width=normalized.width,
        height=normalized.height,
        bytes=normalized.byte_size,
        sha256=normalized.sha256,
        object_key=object_key,
        thumb_object_key=thumb_key,
        thumb_width=normalized.thumb_width,
        thumb_height=normalized.thumb_height,
        thumb_bytes=normalized.thumb_byte_size,
    )
    db.add(row)
    try:
        await db.flush()
    except Exception:
        await _delete_key_best_effort(obj_store, object_key)
        await _delete_key_best_effort(obj_store, thumb_key)
        raise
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


async def _visible_draft_rows(db: AsyncSession, user: User) -> list[AIPersonaDraft]:
    """Admin-visible staged drafts for reference visibility.

    Drafts are admin working copies of system personas; non-admin callers
    never see them here, so unpublished draft media stays admin-only while
    every admin can open/save the same system draft.
    """
    if not user.is_admin:
        return []
    query = (
        select(AIPersonaDraft)
        .join(AIPersona, AIPersona.id == AIPersonaDraft.persona_id)
        .where(
            AIPersona.deleted_at.is_(None),
            or_(
                AIPersona.scope == "system",
                (AIPersona.scope == "user") & (AIPersona.user_id == user.id),
            ),
        )
    )
    return list((await db.execute(query)).scalars().all())


async def asset_referenced_by_visible_persona(db: AsyncSession, user: User, asset_id: str) -> bool:
    for persona in await _visible_persona_rows(db, user):
        if asset_id in identity_asset_ids(persona.avatar, persona.tags):
            return True
    for draft in await _visible_draft_rows(db, user):
        if asset_id in identity_asset_ids(draft.avatar, draft.tags):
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


async def read_asset_bytes(
    row: AIPersonaMediaAsset,
    *,
    thumb: bool = False,
    store: ObjectStore | None = None,
) -> bytes | None:
    """Read one stored object (canonical or thumbnail); None when absent."""
    key = row.thumb_object_key if thumb else row.object_key
    if not key:
        return None
    obj_store = _store_or_current(store)
    return await anyio.to_thread.run_sync(obj_store.get, key)


async def read_asset_payload(
    db: AsyncSession,
    user: User,
    asset_id: str,
    *,
    thumb: bool = False,
    store: ObjectStore | None = None,
) -> tuple[AIPersonaMediaAsset, bytes] | None:
    """Resolve access and read the object; missing metadata/object => None."""
    row = await read_accessible_asset(db, user, asset_id)
    if row is None:
        return None
    data = await read_asset_bytes(row, thumb=thumb, store=store)
    if data is None:
        return None
    return row, data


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
    store: ObjectStore | None = None,
) -> int:
    """Delete unreferenced asset objects and metadata rows.

    ``candidate_asset_ids=None`` sweeps stored assets (an orphan sweep); a
    candidate set scopes reclaim to the ids a mutation just detached.
    ``owner_user_id`` keeps a tenant's mutation from reclaiming another
    uploader's identical content-addressed row.
    """
    referenced = await _referenced_asset_ids(db)
    rows_query = select(AIPersonaMediaAsset)
    if owner_user_id is not None:
        rows_query = rows_query.where(AIPersonaMediaAsset.owner_user_id == owner_user_id)
    if candidate_asset_ids is None:
        if referenced:
            rows_query = rows_query.where(~AIPersonaMediaAsset.asset_id.in_(referenced))
    else:
        candidates = {asset_id for asset_id in candidate_asset_ids if asset_id} - referenced
        if not candidates:
            return 0
        rows_query = rows_query.where(AIPersonaMediaAsset.asset_id.in_(candidates))
    rows = list((await db.execute(rows_query)).scalars().all())
    if not rows:
        return 0
    _queue_object_cleanup(db, rows, store=store)
    ids = [row.id for row in rows]
    result = await db.execute(delete(AIPersonaMediaAsset).where(AIPersonaMediaAsset.id.in_(ids)))
    return int(getattr(result, "rowcount", len(rows)) or len(rows))


async def purge_owner_assets(
    db: AsyncSession,
    owner_user_id: uuid.UUID,
    *,
    store: ObjectStore | None = None,
) -> int:
    """Explicit test/admin erasure helper: remove every owned object and row.

    Not wired into a public route (account deletion uses the auth-store
    erasure hook); object bytes are deleted only after the caller's metadata
    transaction commits.
    """
    rows = list(
        (
            await db.execute(
                select(AIPersonaMediaAsset).where(
                    AIPersonaMediaAsset.owner_user_id == owner_user_id
                )
            )
        )
        .scalars()
        .all()
    )
    if not rows:
        return 0
    _queue_object_cleanup(db, rows, store=store)
    ids = [row.id for row in rows]
    result = await db.execute(delete(AIPersonaMediaAsset).where(AIPersonaMediaAsset.id.in_(ids)))
    return int(getattr(result, "rowcount", len(rows)) or len(rows))
