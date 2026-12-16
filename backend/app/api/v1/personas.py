"""Personal persona API (plan 87a §9.1, canonical ``/personas``)."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.personas.flags import persona_media_upload_enabled
from app.ai.personas.localize import LocalizeError, localize_persona_metadata
from app.api.v1.deprecations import deprecation_headers
from app.core.config import settings
from app.core.database import get_db
from app.middleware import PERSONA_MAX_REQUEST_BYTES, RATE_LIMIT_POLICY
from app.models.user_model import User
from app.schemas.personas import (
    DefaultPersonaOut,
    DuplicateIn,
    LocaleVariantIn,
    LocaleVariantOut,
    PersonaBootstrapOut,
    PersonaCreate,
    PersonaDefaultIn,
    PersonaDetailOut,
    PersonaLocalizeIn,
    PersonaLocalizeOut,
    PersonaMediaAssetRead,
    PersonaOut,
    PersonaUpdate,
    PersonaVersionOut,
    PreviewIn,
    PreviewOut,
    SkillDefaultIn,
    SkillDefaultOut,
    ToolRuleIn,
    ToolRuleOut,
    VersionDiffOut,
)
from app.services import persona_media_store
from app.services import personas as persona_service
from app.services.deps import get_current_user
from app.services.persona_media import (
    ASSET_ID_RE,
    MAX_MEDIA_UPLOAD_BYTES,
    MediaValidationError,
    media_url,
    normalize_uploaded_image,
)

router = APIRouter(tags=["personas"])

MAX_PERSONA_BODY_BYTES = PERSONA_MAX_REQUEST_BYTES


def check_persona_body_cap(request: Request) -> None:
    raw = request.headers.get("content-length")
    if raw is None:
        return
    try:
        length = int(raw)
    except ValueError:
        return
    if length > MAX_PERSONA_BODY_BYTES:
        raise persona_service.PersonaApiError(
            413, "payload_too_large", "Persona request body is too large"
        )


async def _persona_write_guard(request: Request, user: User = Depends(get_current_user)) -> None:
    check_persona_body_cap(request)
    if settings.ratelimit_persona_writes <= 0:
        return
    retry_after = await RATE_LIMIT_POLICY.hit(
        f"persona:write:{user.id}", limit=settings.ratelimit_persona_writes
    )
    if retry_after:
        raise persona_service.PersonaApiError(
            429, "rate_limited", "Too many persona writes; try again later"
        )


async def _persona_media_upload_guard(
    request: Request, user: User = Depends(get_current_user)
) -> None:
    del request
    if settings.ratelimit_persona_writes <= 0:
        return
    retry_after = await RATE_LIMIT_POLICY.hit(
        f"persona:write:{user.id}", limit=settings.ratelimit_persona_writes
    )
    if retry_after:
        raise persona_service.PersonaApiError(
            429, "rate_limited", "Too many persona writes; try again later"
        )


def _locale_out(row) -> LocaleVariantOut:
    return LocaleVariantOut(
        id=row.id,
        locale=row.locale,
        revision=row.revision,
        name=row.name,
        description=row.description,
        language_notes=row.language_notes,
        status=row.status,
        source=row.source,
        source_hash=row.source_hash,
        reviewed_by=row.reviewed_by,
        reviewed_at=row.reviewed_at,
    )


def _persona_out(
    persona,
    *,
    user: User,
    default_ids: set[uuid.UUID],
    default_locked_ids: set[uuid.UUID] | None = None,
    thumbnail: bool = False,
) -> PersonaOut:
    identity = persona_service.effective_identity(persona)
    avatar, tags = persona_service.display_persona_media(identity, thumbnail=thumbnail)
    locked = default_locked_ids or set()
    return PersonaOut(
        id=persona.id,
        key=persona.key,
        scope=persona.scope,
        name=identity["name"],
        description=identity["description"],
        icon=identity["icon"],
        accent=identity["accent"],
        avatar=avatar,
        tags=tags,
        status=persona.status,
        copyable=persona.copyable,
        forked_from_id=persona.forked_from_id,
        current_version_id=persona.current_version_id,
        is_default=persona.id in default_ids,
        default_locked=persona.id in locked,
        has_draft=bool(identity["has_draft"]),
        draft_revision=identity["draft_revision"],
        is_mine=persona.user_id == user.id,
        dropped_tool_keys=list(getattr(persona, "dropped_tool_keys", []) or []),
        created_at=persona.created_at,
        updated_at=identity["updated_at"] or persona.updated_at,
    )


def _version_out(row) -> PersonaVersionOut:
    return PersonaVersionOut(
        id=row.id,
        version=row.version,
        default_locale=row.default_locale,
        prompt_template=row.prompt_template,
        template_engine=row.template_engine,
        variables_schema=row.variables_schema or {},
        response_language=row.response_language,
        language_notes=row.language_notes,
        generation_config=row.generation_config or {},
        content_hash=row.content_hash,
        published_at=row.published_at,
        created_at=row.created_at,
    )


async def _detail_out(
    db: AsyncSession, user: User, detail: persona_service.PersonaDetailData
) -> PersonaDetailOut:
    default_ids = await persona_service.persona_out_defaults(db, user, [detail.persona])
    default_id, locked = await persona_service.persona_out_default_state(db, user)
    tools = await persona_service.tool_rules_with_state(db, user, detail.persona.id)
    return PersonaDetailOut(
        **_persona_out(
            detail.persona,
            user=user,
            default_ids=default_ids,
            default_locked_ids={default_id} if default_id and locked else set(),
        ).model_dump(),
        current_version=(_version_out(detail.current_version) if detail.current_version else None),
        versions=[_version_out(row) for row in detail.versions],
        tools=[ToolRuleOut(**row) for row in tools],
        skills=[
            SkillDefaultOut(
                skill_key=row.skill_key,
                skill_version_id=row.skill_version_id,
                activation=row.activation,
                variables=dict(row.variables or {}),
                priority=row.priority,
            )
            for row in detail.skills
        ],
        locales=[_locale_out(row) for row in detail.locales],
    )


async def _persona_page(db: AsyncSession, user: User, rows) -> list[PersonaOut]:
    default_ids = await persona_service.persona_out_defaults(db, user, rows)
    default_id, locked = await persona_service.persona_out_default_state(db, user)
    persona_service.enforce_list_media_budget(rows)
    return [
        _persona_out(
            row,
            user=user,
            default_ids=default_ids,
            default_locked_ids={default_id} if default_id and locked else set(),
            thumbnail=True,
        )
        for row in rows
    ]


async def _single_out(db: AsyncSession, user: User, persona) -> PersonaOut:
    default_ids = await persona_service.persona_out_defaults(db, user, [persona])
    default_id, locked = await persona_service.persona_out_default_state(db, user)
    return _persona_out(
        persona,
        user=user,
        default_ids=default_ids,
        default_locked_ids={default_id} if default_id and locked else set(),
    )


def _media_asset_out(row) -> PersonaMediaAssetRead:
    return PersonaMediaAssetRead(
        asset_id=row.asset_id,
        kind=row.kind,
        url=media_url(row.asset_id),
        thumb_url=media_url(row.asset_id, thumb=True),
        width=row.width,
        height=row.height,
        bytes=row.bytes,
        content_type=row.content_type,
        sha256=row.sha256,
    )


async def _serve_persona_media(
    db: AsyncSession, user: User, asset_id: str, *, thumb: bool
) -> Response:
    if not ASSET_ID_RE.fullmatch(asset_id):
        raise persona_service.PersonaApiError(404, "not_found", "Persona media not found")
    payload = await persona_media_store.read_asset_payload(db, user, asset_id, thumb=thumb)
    if payload is None:
        raise persona_service.PersonaApiError(404, "not_found", "Persona media not found")
    row, data = payload
    etag = f'"{row.sha256}{"-thumb" if thumb else ""}"'
    return Response(
        content=data,
        media_type=row.content_type,
        headers={
            "Cache-Control": "private, max-age=31536000, immutable",
            "ETag": etag,
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/personas/media", response_model=PersonaMediaAssetRead, status_code=201)
async def upload_persona_media(
    file: UploadFile = File(...),
    kind: Literal["avatar", "tag"] = Query(...),
    user: User = Depends(get_current_user),
    _rate: None = Depends(_persona_media_upload_guard),
    db: AsyncSession = Depends(get_db),
) -> PersonaMediaAssetRead:
    """Upload and canonicalize one avatar or tag-logo image.

    The body is capped at 5 MiB before decoding; the server sniffs magic and
    declared MIME, rejects SVG/GIF/animation/decompression bombs, strips
    EXIF/GPS, downscales to the canonical bounds, stores content-addressed
    bytes plus a bounded thumbnail, and returns the reference response.
    """
    if not await persona_media_upload_enabled(db):
        raise persona_service.PersonaApiError(
            503, "media_upload_disabled", "Persona media upload is disabled"
        )
    if file.size is not None and file.size > MAX_MEDIA_UPLOAD_BYTES:
        raise persona_service.PersonaApiError(
            413, "payload_too_large", "Persona media file is too large"
        )
    declared_type = file.content_type
    raw = await file.read(MAX_MEDIA_UPLOAD_BYTES + 1)
    await file.close()
    if len(raw) > MAX_MEDIA_UPLOAD_BYTES:
        raise persona_service.PersonaApiError(
            413, "payload_too_large", "Persona media file is too large"
        )
    try:
        normalized = normalize_uploaded_image(
            raw,
            kind=kind,
            content_type=declared_type,
        )
    except MediaValidationError as exc:
        status = 413 if exc.code == "payload_too_large" else 422
        raise persona_service.PersonaApiError(status, exc.code, exc.message) from exc
    row = await persona_media_store.store_asset(db, user, kind=kind, normalized=normalized)
    await db.commit()
    return _media_asset_out(row)


@router.get("/personas/media/{asset_id}/thumb")
async def get_persona_media_thumb(
    asset_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    return await _serve_persona_media(db, user, asset_id, thumb=True)


@router.get("/personas/media/{asset_id}")
async def get_persona_media(
    asset_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    return await _serve_persona_media(db, user, asset_id, thumb=False)


@router.get("/personas/bootstrap", response_model=PersonaBootstrapOut)
async def persona_bootstrap(
    session_id: uuid.UUID | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PersonaBootstrapOut:
    """One round trip for the switcher: visible personas, default, pin."""
    data = await persona_service.bootstrap(db, user, session_id=session_id)
    rows = data["personas"]
    out = await _persona_page(db, user, rows)
    return PersonaBootstrapOut(
        enabled=data["enabled"],
        personas=out,
        default=DefaultPersonaOut(**data["default"]) if data["default"] else None,
        pinned=data["pinned"],
        tool_catalog=data["tool_catalog"],
        unavailable_tools=data["unavailable_tools"],
        localize_available=data.get("localize_available", False),
        localize_disabled_reason=data.get("localize_disabled_reason"),
    )


@router.get("/personas", response_model=list[PersonaOut])
async def list_personas(
    limit: int | None = Query(default=None, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[PersonaOut]:
    rows = await persona_service.list_personas(db, user, limit=limit, offset=offset)
    return await _persona_page(db, user, rows)


@router.post("/personas", response_model=PersonaOut, status_code=201)
async def create_persona(
    data: PersonaCreate,
    user: User = Depends(get_current_user),
    _rate: None = Depends(_persona_write_guard),
    db: AsyncSession = Depends(get_db),
) -> PersonaOut:
    persona = await persona_service.create_persona(db, user, data)
    return await _single_out(db, user, persona)


async def _read_default(db: AsyncSession, user: User) -> DefaultPersonaOut:
    return DefaultPersonaOut(**await persona_service.get_user_default(db, user))


async def _write_default(db: AsyncSession, user: User, persona_id: uuid.UUID) -> DefaultPersonaOut:
    return DefaultPersonaOut(**await persona_service.set_user_default(db, user, persona_id))


@router.get("/personas/default", response_model=DefaultPersonaOut)
async def get_persona_default(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> DefaultPersonaOut:
    return await _read_default(db, user)


@router.put("/personas/default", response_model=DefaultPersonaOut)
async def set_persona_default(
    data: PersonaDefaultIn,
    user: User = Depends(get_current_user),
    _rate: None = Depends(_persona_write_guard),
    db: AsyncSession = Depends(get_db),
) -> DefaultPersonaOut:
    return await _write_default(db, user, data.persona_id)


@router.post(
    "/personas/localize",
    response_model=PersonaLocalizeOut,
    response_model_exclude_none=True,
)
async def localize_persona(
    data: PersonaLocalizeIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PersonaLocalizeOut:
    """Draft localized metadata suggestions for target locales (no writes)."""
    if data.persona_id is not None:
        await persona_service.ensure_localize_persona_visible(db, user, data.persona_id)
    try:
        return await localize_persona_metadata(db, user, data)
    except LocalizeError as exc:
        raise persona_service.PersonaApiError(exc.status, exc.code, exc.message) from exc


@router.get("/personas/{persona_id}", response_model=PersonaDetailOut)
async def get_persona(
    persona_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PersonaDetailOut:
    detail = await persona_service.get_detail(db, user, persona_id)
    return await _detail_out(db, user, detail)


@router.patch("/personas/{persona_id}", response_model=PersonaOut)
async def update_persona(
    persona_id: uuid.UUID,
    data: PersonaUpdate,
    user: User = Depends(get_current_user),
    _rate: None = Depends(_persona_write_guard),
    db: AsyncSession = Depends(get_db),
) -> PersonaOut:
    persona = await persona_service.update_persona(db, user, persona_id, data)
    return await _single_out(db, user, persona)


@router.delete("/personas/{persona_id}", status_code=204)
async def delete_persona(
    persona_id: uuid.UUID,
    user: User = Depends(get_current_user),
    _rate: None = Depends(_persona_write_guard),
    db: AsyncSession = Depends(get_db),
) -> None:
    await persona_service.delete_persona(db, user, persona_id)


@router.post("/personas/{persona_id}/duplicate", response_model=PersonaOut, status_code=201)
async def duplicate_persona(
    persona_id: uuid.UUID,
    data: DuplicateIn | None = None,
    user: User = Depends(get_current_user),
    _rate: None = Depends(_persona_write_guard),
    db: AsyncSession = Depends(get_db),
) -> PersonaOut:
    persona = await persona_service.duplicate_persona(
        db, user, persona_id, name=data.name if data else None
    )
    return await _single_out(db, user, persona)


@router.get(
    "/personas/{persona_id}/versions/{version}/diff",
    response_model=VersionDiffOut,
)
async def diff_version_user(
    persona_id: uuid.UUID,
    version: int,
    against: int | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> VersionDiffOut:
    return VersionDiffOut(
        **await persona_service.diff_versions_user(db, user, persona_id, version, against=against)
    )


@router.get("/personas/{persona_id}/locales", response_model=list[LocaleVariantOut])
async def get_persona_locales(
    persona_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[LocaleVariantOut]:
    detail = await persona_service.get_detail(db, user, persona_id)
    return [_locale_out(row) for row in detail.locales]


@router.put("/personas/{persona_id}/locales", response_model=list[LocaleVariantOut])
async def put_persona_locales(
    persona_id: uuid.UUID,
    data: list[LocaleVariantIn],
    user: User = Depends(get_current_user),
    _rate: None = Depends(_persona_write_guard),
    db: AsyncSession = Depends(get_db),
) -> list[LocaleVariantOut]:
    detail = await persona_service.replace_locales(db, user, persona_id, data)
    return [_locale_out(row) for row in detail.locales]


@router.get("/personas/{persona_id}/tools", response_model=list[ToolRuleOut])
async def get_persona_tools(
    persona_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ToolRuleOut]:
    rows = await persona_service.tool_rules_with_state(db, user, persona_id)
    return [ToolRuleOut(**row) for row in rows]


@router.put("/personas/{persona_id}/tools", response_model=list[ToolRuleOut])
async def put_persona_tools(
    persona_id: uuid.UUID,
    data: list[ToolRuleIn],
    user: User = Depends(get_current_user),
    _rate: None = Depends(_persona_write_guard),
    db: AsyncSession = Depends(get_db),
) -> list[ToolRuleOut]:
    await persona_service.replace_tools(db, user, persona_id, data)
    rows = await persona_service.tool_rules_with_state(db, user, persona_id)
    return [ToolRuleOut(**row) for row in rows]


@router.get("/personas/{persona_id}/skills", response_model=list[SkillDefaultOut])
async def get_persona_skills(
    persona_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SkillDefaultOut]:
    detail = await persona_service.get_detail(db, user, persona_id)
    return [
        SkillDefaultOut(
            skill_key=row.skill_key,
            skill_version_id=row.skill_version_id,
            activation=row.activation,
            variables=dict(row.variables or {}),
            priority=row.priority,
        )
        for row in detail.skills
    ]


@router.put("/personas/{persona_id}/skills", response_model=list[SkillDefaultOut])
async def put_persona_skills(
    persona_id: uuid.UUID,
    data: list[SkillDefaultIn],
    user: User = Depends(get_current_user),
    _rate: None = Depends(_persona_write_guard),
    db: AsyncSession = Depends(get_db),
) -> list[SkillDefaultOut]:
    detail = await persona_service.replace_skills(db, user, persona_id, data)
    return [
        SkillDefaultOut(
            skill_key=row.skill_key,
            skill_version_id=row.skill_version_id,
            activation=row.activation,
            variables=dict(row.variables or {}),
            priority=row.priority,
        )
        for row in detail.skills
    ]


@router.post("/personas/{persona_id}/preview", response_model=PreviewOut)
async def preview_persona(
    persona_id: uuid.UUID,
    data: PreviewIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PreviewOut:
    return PreviewOut(
        **await persona_service.preview_persona(
            db,
            user,
            persona_id,
            sample=data.sample,
            prompt_template=data.prompt_template,
            language_notes=data.language_notes,
        )
    )


@router.get(
    "/persona-defaults",
    response_model=DefaultPersonaOut,
    deprecated=True,
    dependencies=[Depends(deprecation_headers)],
)
async def get_persona_default_legacy(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> DefaultPersonaOut:
    return await _read_default(db, user)


@router.put(
    "/persona-defaults",
    response_model=DefaultPersonaOut,
    deprecated=True,
    dependencies=[Depends(deprecation_headers)],
)
async def set_persona_default_legacy(
    data: PersonaDefaultIn,
    user: User = Depends(get_current_user),
    _rate: None = Depends(_persona_write_guard),
    db: AsyncSession = Depends(get_db),
) -> DefaultPersonaOut:
    return await _write_default(db, user, data.persona_id)


__all__ = ["router"]
