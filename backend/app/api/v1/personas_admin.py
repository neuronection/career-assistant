"""Instance (system) persona admin API (plan 87a §9.2, canonical ``/admin``)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Query, Request
from nx_auth.principal import Principal
from nx_auth.stepup import StepUpAction, require_step_up
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.personas.localize import LocalizeError, localize_persona_metadata
from app.api.v1.deprecations import deprecation_headers
from app.core.config import settings
from app.core.database import get_db
from app.middleware import PERSONA_MAX_REQUEST_BYTES, RATE_LIMIT_POLICY
from app.models.user_model import User
from app.schemas.personas import (
    AdminPreviewIn,
    DefaultPersonaOut,
    DuplicateIn,
    LocaleVariantOut,
    PersonaCreate,
    PersonaDefaultIn,
    PersonaDefaultLockIn,
    PersonaDetailOut,
    PersonaLocalizeIn,
    PersonaLocalizeOut,
    PersonaOut,
    PersonaUpdate,
    PersonaVersionOut,
    PreviewOut,
    PublishIn,
    SkillDefaultOut,
    ToolRuleOut,
    VersionDiffOut,
)
from app.services import personas as persona_service
from app.services.deps import require_admin

router = APIRouter(
    tags=["personas-admin"],
    dependencies=[Depends(require_admin)],
)

# Every instance-persona mutation asks for a fresh ``persona_admin`` proof;
# GET/list/preview routes stay un-gated. The router-level ``require_admin``
# runs before this dependency, so a non-admin gets the ordinary refusal.
persona_admin_step_up = require_step_up(StepUpAction.PERSONA_ADMIN)


async def _persona_admin_write_guard(
    request: Request, admin: User = Depends(require_admin)
) -> None:
    raw = request.headers.get("content-length")
    if raw is not None:
        try:
            length = int(raw)
        except ValueError:
            length = 0
        if length > PERSONA_MAX_REQUEST_BYTES:
            raise persona_service.PersonaApiError(
                413, "payload_too_large", "Persona request body is too large"
            )
    if settings.ratelimit_persona_writes <= 0:
        return
    retry_after = await RATE_LIMIT_POLICY.hit(
        f"persona:write:{admin.id}", limit=settings.ratelimit_persona_writes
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
    default_id: uuid.UUID | None = None,
    default_locked: bool = False,
    thumbnail: bool = False,
) -> PersonaOut:
    identity = persona_service.effective_identity(persona)
    avatar, tags = persona_service.display_persona_media(identity, thumbnail=thumbnail)
    is_default = bool(default_id is not None and persona.id == default_id)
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
        is_default=is_default,
        default_locked=bool(is_default and default_locked),
        has_draft=bool(identity["has_draft"]),
        draft_revision=identity["draft_revision"],
        is_mine=False,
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
    db: AsyncSession, admin: User, detail: persona_service.PersonaDetailData
) -> PersonaDetailOut:
    tools = await persona_service.tool_rules_with_state(db, admin, detail.persona.id, admin=True)
    default_id, locked = await persona_service.persona_out_default_state(db, admin, admin=True)
    return PersonaDetailOut(
        **_persona_out(
            detail.persona, user=admin, default_id=default_id, default_locked=locked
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


def _parse_expected_revision(payload: PersonaUpdate, header_value: str | None) -> int | None:
    if payload.expected_revision is not None:
        return payload.expected_revision
    if header_value is None:
        return None
    raw = header_value.strip().strip('"')
    if raw.startswith("W/"):
        raw = raw[2:].strip('"')
    if raw.isdigit():
        return int(raw)
    raise persona_service.PersonaApiError(422, "invalid_revision", "Invalid If-Match revision")


@router.get("/personas", response_model=list[PersonaOut])
async def list_personas(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int | None = Query(default=None, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[PersonaOut]:
    rows = await persona_service.list_personas(
        db, admin, admin=True, status=status_filter, limit=limit, offset=offset
    )
    default_id, locked = await persona_service.persona_out_default_state(db, admin, admin=True)
    persona_service.enforce_list_media_budget(rows)
    return [
        _persona_out(
            row,
            user=admin,
            default_id=default_id,
            default_locked=locked,
            thumbnail=True,
        )
        for row in rows
    ]


@router.post("/personas", response_model=PersonaOut, status_code=201)
async def create_persona(
    data: PersonaCreate,
    admin: User = Depends(require_admin),
    _proof: Principal = Depends(persona_admin_step_up),
    _rate: None = Depends(_persona_admin_write_guard),
    db: AsyncSession = Depends(get_db),
) -> PersonaOut:
    persona = await persona_service.create_persona(db, admin, data, admin=True)
    default_id, locked = await persona_service.persona_out_default_state(db, admin, admin=True)
    return _persona_out(persona, user=admin, default_id=default_id, default_locked=locked)


async def _read_system_default(db: AsyncSession) -> DefaultPersonaOut:
    return DefaultPersonaOut(**await persona_service.get_system_default(db))


async def _write_system_default(
    db: AsyncSession, admin: User, persona_id: uuid.UUID
) -> DefaultPersonaOut:
    return DefaultPersonaOut(**await persona_service.set_system_default(db, admin, persona_id))


@router.get("/personas/default", response_model=DefaultPersonaOut)
async def get_defaults(
    scope: str = Query(default="system"),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> DefaultPersonaOut:
    del scope
    return await _read_system_default(db)


@router.put("/personas/default", response_model=DefaultPersonaOut)
async def set_defaults(
    data: PersonaDefaultIn,
    scope: str = Query(default="system"),
    admin: User = Depends(require_admin),
    _proof: Principal = Depends(persona_admin_step_up),
    _rate: None = Depends(_persona_admin_write_guard),
    db: AsyncSession = Depends(get_db),
) -> DefaultPersonaOut:
    del scope
    return await _write_system_default(db, admin, data.persona_id)


@router.put("/personas/default/lock", response_model=DefaultPersonaOut)
async def set_default_lock(
    data: PersonaDefaultLockIn,
    admin: User = Depends(require_admin),
    _proof: Principal = Depends(persona_admin_step_up),
    _rate: None = Depends(_persona_admin_write_guard),
    db: AsyncSession = Depends(get_db),
) -> DefaultPersonaOut:
    return DefaultPersonaOut(
        **await persona_service.set_system_default_lock(db, admin, data.locked)
    )


@router.post(
    "/personas/localize",
    response_model=PersonaLocalizeOut,
    response_model_exclude_none=True,
)
async def localize_admin_persona(
    data: PersonaLocalizeIn,
    admin: User = Depends(require_admin),
    _proof: Principal = Depends(persona_admin_step_up),
    db: AsyncSession = Depends(get_db),
) -> PersonaLocalizeOut:
    """Draft localized metadata suggestions for a system persona (no writes)."""
    if data.persona_id is not None:
        await persona_service.ensure_localize_persona_visible(
            db, admin, data.persona_id, admin=True
        )
    try:
        return await localize_persona_metadata(db, admin, data, admin=True)
    except LocalizeError as exc:
        raise persona_service.PersonaApiError(exc.status, exc.code, exc.message) from exc


@router.get("/personas/{persona_id}", response_model=PersonaDetailOut)
async def get_persona(
    persona_id: uuid.UUID,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> PersonaDetailOut:
    detail = await persona_service.get_detail(db, admin, persona_id, admin=True)
    return await _detail_out(db, admin, detail)


@router.post("/personas/{persona_id}/preview", response_model=PreviewOut)
async def preview_persona(
    persona_id: uuid.UUID,
    data: AdminPreviewIn,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> PreviewOut:
    """Render a system-persona version, including an unpublished draft.

    Read-only: nothing is persisted, the restricted renderer and code-owned
    allowlist gate the template, and unknown/malicious tokens are a typed 422.
    """
    return PreviewOut(
        **await persona_service.preview_persona_admin(
            db,
            admin,
            persona_id,
            sample=data.sample,
            version=data.version,
            prompt_template=data.prompt_template,
            language_notes=data.language_notes,
        )
    )


@router.patch("/personas/{persona_id}", response_model=PersonaOut)
async def update_persona(
    persona_id: uuid.UUID,
    data: PersonaUpdate,
    if_match: str | None = Header(default=None, alias="If-Match"),
    admin: User = Depends(require_admin),
    _proof: Principal = Depends(persona_admin_step_up),
    _rate: None = Depends(_persona_admin_write_guard),
    db: AsyncSession = Depends(get_db),
) -> PersonaOut:
    persona = await persona_service.update_persona(
        db,
        admin,
        persona_id,
        data,
        admin=True,
        expected_revision=_parse_expected_revision(data, if_match),
    )
    default_id, locked = await persona_service.persona_out_default_state(db, admin, admin=True)
    return _persona_out(persona, user=admin, default_id=default_id, default_locked=locked)


@router.post("/personas/{persona_id}/duplicate", response_model=PersonaOut, status_code=201)
async def duplicate_persona(
    persona_id: uuid.UUID,
    data: DuplicateIn | None = None,
    admin: User = Depends(require_admin),
    _proof: Principal = Depends(persona_admin_step_up),
    _rate: None = Depends(_persona_admin_write_guard),
    db: AsyncSession = Depends(get_db),
) -> PersonaOut:
    persona = await persona_service.duplicate_persona(
        db, admin, persona_id, name=data.name if data else None, admin=True
    )
    default_id, locked = await persona_service.persona_out_default_state(db, admin, admin=True)
    return _persona_out(persona, user=admin, default_id=default_id, default_locked=locked)


@router.delete("/personas/{persona_id}/draft", response_model=PersonaOut)
async def discard_draft(
    persona_id: uuid.UUID,
    admin: User = Depends(require_admin),
    _proof: Principal = Depends(persona_admin_step_up),
    _rate: None = Depends(_persona_admin_write_guard),
    db: AsyncSession = Depends(get_db),
) -> PersonaOut:
    persona = await persona_service.discard_draft(db, admin, persona_id)
    default_id, locked = await persona_service.persona_out_default_state(db, admin, admin=True)
    return _persona_out(persona, user=admin, default_id=default_id, default_locked=locked)


@router.post("/personas/{persona_id}/publish", response_model=PersonaOut)
async def publish_persona(
    persona_id: uuid.UUID,
    data: PublishIn,
    admin: User = Depends(require_admin),
    _proof: Principal = Depends(persona_admin_step_up),
    _rate: None = Depends(_persona_admin_write_guard),
    db: AsyncSession = Depends(get_db),
) -> PersonaOut:
    persona = await persona_service.publish_persona(
        db,
        admin,
        persona_id,
        change_note=data.change_note,
        confirm_diff_hash=data.confirm_diff_hash,
        expected_revision=data.expected_revision,
    )
    default_id, locked = await persona_service.persona_out_default_state(db, admin, admin=True)
    return _persona_out(persona, user=admin, default_id=default_id, default_locked=locked)


@router.post("/personas/{persona_id}/archive", response_model=PersonaOut)
async def archive_persona(
    persona_id: uuid.UUID,
    admin: User = Depends(require_admin),
    _proof: Principal = Depends(persona_admin_step_up),
    _rate: None = Depends(_persona_admin_write_guard),
    db: AsyncSession = Depends(get_db),
) -> PersonaOut:
    persona = await persona_service.archive_persona(db, admin, persona_id)
    default_id, locked = await persona_service.persona_out_default_state(db, admin, admin=True)
    return _persona_out(persona, user=admin, default_id=default_id, default_locked=locked)


@router.post(
    "/personas/{persona_id}/locales/{locale}/review",
    response_model=LocaleVariantOut,
)
async def review_locale(
    persona_id: uuid.UUID,
    locale: str,
    admin: User = Depends(require_admin),
    _proof: Principal = Depends(persona_admin_step_up),
    _rate: None = Depends(_persona_admin_write_guard),
    db: AsyncSession = Depends(get_db),
) -> LocaleVariantOut:
    row = await persona_service.review_locale(db, admin, persona_id, locale, reviewed=True)
    return _locale_out(row)


@router.delete(
    "/personas/{persona_id}/locales/{locale}/review",
    response_model=LocaleVariantOut,
)
async def unreview_locale(
    persona_id: uuid.UUID,
    locale: str,
    admin: User = Depends(require_admin),
    _proof: Principal = Depends(persona_admin_step_up),
    _rate: None = Depends(_persona_admin_write_guard),
    db: AsyncSession = Depends(get_db),
) -> LocaleVariantOut:
    row = await persona_service.review_locale(db, admin, persona_id, locale, reviewed=False)
    return _locale_out(row)


@router.get(
    "/personas/{persona_id}/versions",
    response_model=list[PersonaVersionOut],
)
async def list_versions(
    persona_id: uuid.UUID,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[PersonaVersionOut]:
    rows = await persona_service.list_versions(db, admin, persona_id)
    return [_version_out(row) for row in rows]


@router.get(
    "/personas/{persona_id}/versions/{version}/diff",
    response_model=VersionDiffOut,
)
async def diff_version(
    persona_id: uuid.UUID,
    version: int,
    against: int | None = Query(default=None),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> VersionDiffOut:
    return VersionDiffOut(
        **await persona_service.diff_versions(db, admin, persona_id, version, against=against)
    )


@router.post(
    "/personas/{persona_id}/versions/{version}/restore",
    response_model=PersonaVersionOut,
)
async def restore_version(
    persona_id: uuid.UUID,
    version: int,
    admin: User = Depends(require_admin),
    _proof: Principal = Depends(persona_admin_step_up),
    _rate: None = Depends(_persona_admin_write_guard),
    db: AsyncSession = Depends(get_db),
) -> PersonaVersionOut:
    row = await persona_service.restore_version(db, admin, persona_id, version)
    return _version_out(row)


@router.get(
    "/persona-defaults",
    response_model=DefaultPersonaOut,
    deprecated=True,
    dependencies=[Depends(deprecation_headers)],
)
async def get_defaults_legacy(
    scope: str = Query(default="system"),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> DefaultPersonaOut:
    del scope
    return await _read_system_default(db)


@router.put(
    "/persona-defaults",
    response_model=DefaultPersonaOut,
    deprecated=True,
    dependencies=[Depends(deprecation_headers)],
)
async def set_defaults_legacy(
    data: PersonaDefaultIn,
    scope: str = Query(default="system"),
    admin: User = Depends(require_admin),
    _proof: Principal = Depends(persona_admin_step_up),
    _rate: None = Depends(_persona_admin_write_guard),
    db: AsyncSession = Depends(get_db),
) -> DefaultPersonaOut:
    del scope
    return await _write_system_default(db, admin, data.persona_id)


@router.put(
    "/persona-defaults/lock",
    response_model=DefaultPersonaOut,
    deprecated=True,
    dependencies=[Depends(deprecation_headers)],
)
async def set_default_lock_legacy(
    data: PersonaDefaultLockIn,
    admin: User = Depends(require_admin),
    _proof: Principal = Depends(persona_admin_step_up),
    _rate: None = Depends(_persona_admin_write_guard),
    db: AsyncSession = Depends(get_db),
) -> DefaultPersonaOut:
    return DefaultPersonaOut(
        **await persona_service.set_system_default_lock(db, admin, data.locked)
    )


__all__ = ["router"]
