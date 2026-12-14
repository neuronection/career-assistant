"""Persona CRUD, resolution surfaces and admin publishing (plan 87a T3).

The turn composer lives in :mod:`app.ai.personas.service`; this module owns
the HTTP-facing lifecycle: scoped visibility, immutable versions, default
rows, duplicates, preview, admin publish/archive/restore and the audit rows
those mutations require. Every write validates through the T2 authoring
guard, the tool-policy save gate and the skill/locale validators before it
touches a row.
"""

from __future__ import annotations

import base64
import binascii
import difflib
import hashlib
import json
import re
import unicodedata
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.personas.authoring import validate_authoring_template
from app.ai.personas.flags import personas_enabled
from app.ai.personas.render import TemplateError, render_persona_safe
from app.ai.personas.service import resolve_default_persona
from app.ai.personas.tool_policy import (
    PersonaToolUnavailableError,
    validate_tool_rules,
)
from app.ai.personas.variables import ALLOWED_VARIABLES
from app.ai.tools.grants import granted_keys
from app.ai.tools.langchain import MAIN_CHAT_INTERNAL_KEYS, main_chat_tool_keys
from app.ai.tools.registry import list_tools
from app.core.errors import DomainError
from app.models.chat_model import ChatSession
from app.models.persona_model import (
    AIPersona,
    AIPersonaDefault,
    AIPersonaLocale,
    AIPersonaSkillDefault,
    AIPersonaToolRule,
    AIPersonaVersion,
)
from app.models.profile_proposal_model import ProfileProposal
from app.models.skill_pack_model import AISkillPack
from app.models.user_model import User
from app.schemas.personas import (
    LocaleVariantIn,
    PersonaAvatar,
    PersonaCreate,
    PersonaTag,
    PersonaUpdate,
    SkillDefaultIn,
    ToolRuleIn,
)
from app.services.audit import admin as admin_audit

LOCALE_RE = re.compile(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*")
GENERATION_KEYS = {"temperature", "top_p", "max_tokens", "stop"}
RESPONSE_LANGUAGE_RE = re.compile(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*")
_DATA_URL_RE = re.compile(r"^data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/]+={0,2})$")
AVATAR_MAX_BYTES = 96 * 1024
TAG_IMAGE_MAX_BYTES = 32 * 1024
MAX_TAGS = 8
MAX_TAG_LABEL_CHARS = 32
MAX_TAG_ICON_CHARS = 16


class PersonaApiError(DomainError):
    """A typed API failure (status + named code) for the persona surface."""

    def __init__(self, status: int, code: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.detail = {"code": code, "message": message, **extra}


@dataclass
class PersonaDetailData:
    persona: AIPersona
    current_version: AIPersonaVersion | None
    versions: list[AIPersonaVersion] = field(default_factory=list)
    tools: list[AIPersonaToolRule] = field(default_factory=list)
    skills: list[AIPersonaSkillDefault] = field(default_factory=list)
    locales: list[AIPersonaLocale] = field(default_factory=list)


def utcnow() -> datetime:
    return datetime.now(UTC)


def normalize_name(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def slugify(value: str) -> str:
    text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")
    return (slug or "persona")[:64]


def _hash_json(payload: Mapping[str, Any]) -> str:
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _variables_schema() -> dict[str, dict[str, Any]]:
    """The server projection of the code-owned allowlist written per version."""
    return {
        key: {"type": "string", "required": False, "description": ""} for key in ALLOWED_VARIABLES
    }


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _readable_clause(user_id: uuid.UUID | None):
    if user_id is None:
        return AIPersona.scope == "system"
    return or_(AIPersona.scope == "system", AIPersona.user_id == user_id)


def _system_only():
    return AIPersona.scope == "system"


def _locale_ok(value: str) -> bool:
    return bool(LOCALE_RE.fullmatch(value)) and 2 <= len(value) <= 20


def _response_language_ok(value: str) -> bool:
    return value == "auto" or bool(RESPONSE_LANGUAGE_RE.fullmatch(value))


def _template_error(exc: TemplateError) -> PersonaApiError:
    code = "engine_not_assignable" if exc.code == "engine_forbidden" else exc.code
    extra = {"token": exc.token} if exc.token else {}
    return PersonaApiError(422, code, exc.message, **extra)


def _validate_template(template: str, requested_engine: str | None) -> str:
    """Run the T2 authoring guard and return the server-assigned engine."""
    try:
        return validate_authoring_template(template, requested_engine=requested_engine)
    except TemplateError as exc:
        raise _template_error(exc) from exc


def _validate_generation_config(value: Mapping[str, Any] | None) -> dict[str, Any]:
    config = dict(value or {})
    unknown = set(config) - GENERATION_KEYS
    if unknown:
        raise PersonaApiError(422, "invalid_generation_config", "Unknown generation field")
    try:
        temperature = config.get("temperature")
        if temperature is not None and not 0 <= float(temperature) <= 2:
            raise PersonaApiError(422, "invalid_generation_config", "temperature out of range")
        top_p = config.get("top_p")
        if top_p is not None and not 0 <= float(top_p) <= 1:
            raise PersonaApiError(422, "invalid_generation_config", "top_p out of range")
        max_tokens = config.get("max_tokens")
        if max_tokens is not None and not 1 <= int(max_tokens) <= 65536:
            raise PersonaApiError(422, "invalid_generation_config", "max_tokens out of range")
        stop = config.get("stop")
        if stop is not None and (
            not isinstance(stop, list)
            or len(stop) > 4
            or not all(isinstance(item, str) for item in stop)
        ):
            raise PersonaApiError(422, "invalid_generation_config", "stop must list ≤4 strings")
    except (TypeError, ValueError) as exc:
        raise PersonaApiError(
            422, "invalid_generation_config", "generation values must be numeric"
        ) from exc
    return config


def _validate_locale_rows(rows: Iterable[LocaleVariantIn]) -> list[LocaleVariantIn]:
    seen: set[str] = set()
    validated: list[LocaleVariantIn] = []
    for row in rows:
        if not _locale_ok(row.locale):
            raise PersonaApiError(422, "invalid_locale", "Unsupported locale tag")
        if row.locale in seen:
            raise PersonaApiError(409, "duplicate_locale", "Duplicate locale variant")
        seen.add(row.locale)
        validated.append(row)
    return validated


def _validate_skill_rows(rows: Iterable[SkillDefaultIn]) -> list[SkillDefaultIn]:
    seen: set[str] = set()
    validated: list[SkillDefaultIn] = []
    for row in rows:
        if row.activation == "manual":
            raise PersonaApiError(
                422,
                "activation_unsupported",
                "manual activation is not available in v1",
            )
        if row.skill_key in seen:
            raise PersonaApiError(409, "duplicate_skill", "Duplicate skill default")
        seen.add(row.skill_key)
        if len(row.variables) > 64:
            raise PersonaApiError(422, "invalid_variables", "Too many skill variables")
        validated.append(row)
    return validated


def _decode_image_data_url(
    value: str, *, max_bytes: int, code: str, subject: str
) -> dict[str, str]:
    match = _DATA_URL_RE.fullmatch(value)
    if match is None:
        raise PersonaApiError(422, code, f"{subject} must be a base64 PNG, JPEG or WebP data URL")
    kind, payload = match.groups()
    try:
        raw = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise PersonaApiError(422, code, f"{subject} is not valid base64") from exc
    if len(raw) > max_bytes:
        raise PersonaApiError(
            422, code, f"{subject} must be at most {max_bytes // 1024} KiB decoded"
        )
    if kind == "png":
        matches = raw.startswith(b"\x89PNG\r\n\x1a\n")
    elif kind == "jpeg":
        matches = raw.startswith(b"\xff\xd8\xff")
    else:
        matches = len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
    if not matches:
        raise PersonaApiError(
            422, code, f"{subject} content does not match the declared image type"
        )
    return {"data_url": value}


def validate_persona_avatar(avatar: PersonaAvatar | None) -> dict[str, str] | None:
    if avatar is None:
        return None
    return _decode_image_data_url(
        avatar.data_url,
        max_bytes=AVATAR_MAX_BYTES,
        code="invalid_avatar",
        subject="Avatar",
    )


def validate_persona_tags(tags: Sequence[PersonaTag]) -> list[dict[str, str]]:
    if len(tags) > MAX_TAGS:
        raise PersonaApiError(422, "invalid_tags", f"At most {MAX_TAGS} tags are allowed")
    seen: set[str] = set()
    normalized: list[dict[str, str]] = []
    for tag in tags:
        label = tag.label.strip()
        if not 1 <= len(label) <= MAX_TAG_LABEL_CHARS:
            raise PersonaApiError(
                422,
                "invalid_tags",
                f"Tag label must be 1 to {MAX_TAG_LABEL_CHARS} characters",
            )
        key = label.casefold()
        if key in seen:
            raise PersonaApiError(422, "duplicate_tag", f"Duplicate tag label {label!r}")
        seen.add(key)
        icon = (tag.icon or "").strip() or None
        if icon is not None and len(icon) > MAX_TAG_ICON_CHARS:
            raise PersonaApiError(
                422,
                "invalid_tags",
                f"Tag icon must be at most {MAX_TAG_ICON_CHARS} characters",
            )
        image_url = (tag.image_url or "").strip() or None
        row: dict[str, str] = {"label": label}
        if icon is not None:
            row["icon"] = icon
        if image_url is not None:
            row["image_url"] = _decode_image_data_url(
                image_url,
                max_bytes=TAG_IMAGE_MAX_BYTES,
                code="invalid_tags",
                subject="Tag image",
            )["data_url"]
        normalized.append(row)
    return normalized


def validate_persona_media(
    avatar: PersonaAvatar | None, tags: Sequence[PersonaTag]
) -> tuple[dict[str, str] | None, list[dict[str, str]]]:
    return validate_persona_avatar(avatar), validate_persona_tags(tags)


async def _grants(db: AsyncSession, user_id: uuid.UUID) -> set[str]:
    return await granted_keys(db, user_id)


def _registry_rows() -> dict[str, dict[str, Any]]:
    return {
        entry["key"]: entry
        for entry in list_tools()
        if entry.get("kind") == "tool" and entry["key"] in set(main_chat_tool_keys())
    }


def _tool_state(
    key: str,
    *,
    rows: Mapping[str, Mapping[str, Any]],
    grants: set[str],
) -> dict[str, Any]:
    row = rows.get(key)
    if row is None:
        return {
            "available": False,
            "entitled": False,
            "reason": "unavailable",
            "title": None,
            "group": None,
            "risk_class": None,
        }
    risk = str(row.get("risk_class") or "read-only")
    group = row.get("category") or "action"
    if group == "cv":
        group = "data"
    selectable = bool(row.get("persona_selectable", True)) and not row.get("always_on")
    entitled = risk == "read-only" or bool(row.get("hitl")) or key in grants
    if not selectable:
        reason = "not_persona_selectable"
    elif not entitled:
        reason = "grant_missing"
    else:
        reason = None
    return {
        "available": selectable,
        "entitled": entitled,
        "reason": reason,
        "title": row.get("title"),
        "group": group,
        "risk_class": risk,
    }


def _version_payload(
    *,
    default_locale: str,
    prompt_template: str,
    template_engine: str,
    response_language: str,
    language_notes: str,
    generation_config: Mapping[str, Any],
    tool_rules: Sequence[ToolRuleIn],
    skill_defaults: Sequence[SkillDefaultIn],
    locales: Sequence[LocaleVariantIn],
) -> dict[str, Any]:
    return {
        "default_locale": default_locale,
        "prompt_template": prompt_template,
        "template_engine": template_engine,
        "response_language": response_language,
        "language_notes": language_notes,
        "generation_config": dict(generation_config),
        "tool_rules": sorted(
            ({"tool_key": row.tool_key, "mode": row.mode} for row in tool_rules),
            key=lambda row: row["tool_key"],
        ),
        "skill_defaults": sorted(
            (
                {
                    "skill_key": row.skill_key,
                    "skill_version_id": str(row.skill_version_id) if row.skill_version_id else None,
                    "activation": row.activation,
                    "variables": dict(row.variables),
                    "priority": row.priority,
                }
                for row in skill_defaults
            ),
            key=lambda row: row["skill_key"],
        ),
        "locales": sorted(
            (
                {
                    "locale": row.locale,
                    "name": row.name,
                    "description": row.description,
                    "language_notes": row.language_notes,
                }
                for row in locales
            ),
            key=lambda row: row["locale"],
        ),
    }


def _version_hash(
    *,
    default_locale: str,
    prompt_template: str,
    template_engine: str,
    response_language: str,
    language_notes: str,
    generation_config: Mapping[str, Any],
    tool_rules: Sequence[ToolRuleIn],
    skill_defaults: Sequence[SkillDefaultIn],
    locales: Sequence[LocaleVariantIn],
) -> str:
    return _hash_json(
        _version_payload(
            default_locale=default_locale,
            prompt_template=prompt_template,
            template_engine=template_engine,
            response_language=response_language,
            language_notes=language_notes,
            generation_config=generation_config,
            tool_rules=tool_rules,
            skill_defaults=skill_defaults,
            locales=locales,
        )
    )


async def _persona_by_id(db: AsyncSession, persona_id: uuid.UUID) -> AIPersona | None:
    return (await db.execute(select(AIPersona).where(AIPersona.id == persona_id))).scalars().first()


async def _visible_persona(
    db: AsyncSession,
    persona_id: uuid.UUID,
    *,
    user_id: uuid.UUID | None,
    admin: bool = False,
    include_archived: bool = True,
    include_deleted: bool = False,
) -> AIPersona | None:
    query = select(AIPersona).where(AIPersona.id == persona_id)
    if not include_deleted:
        query = query.where(AIPersona.deleted_at.is_(None))
    if admin:
        query = query.where(_system_only())
        if not include_archived:
            query = query.where(AIPersona.status != "archived")
    else:
        if user_id is None:
            query = query.where(_system_only(), AIPersona.status == "published")
        else:
            query = query.where(
                or_(
                    (AIPersona.scope == "user") & (AIPersona.user_id == user_id),
                    (AIPersona.scope == "system") & (AIPersona.status == "published"),
                )
            )
            if not include_archived:
                query = query.where(or_(AIPersona.scope == "user", AIPersona.status == "published"))
    return (await db.execute(query)).scalars().first()


async def _owned_persona(db: AsyncSession, persona_id: uuid.UUID, user: User) -> AIPersona:
    persona = await _visible_persona(
        db, persona_id, user_id=user.id, include_archived=True, include_deleted=True
    )
    if persona is None or persona.deleted_at is not None:
        raise PersonaApiError(404, "not_found", "Persona not found")
    # The personal surface only ever owns user-scope rows; system rows are
    # read-only there and are edited through the admin router.
    if persona.scope != "user" or persona.user_id != user.id:
        raise PersonaApiError(404, "not_found", "Persona not found")
    return persona


async def _system_persona(db: AsyncSession, persona_id: uuid.UUID) -> AIPersona:
    persona = await _visible_persona(
        db, persona_id, user_id=None, admin=True, include_archived=True, include_deleted=True
    )
    if persona is None or persona.deleted_at is not None:
        raise PersonaApiError(404, "not_found", "Persona not found")
    return persona


async def _versions(db: AsyncSession, persona_id: uuid.UUID) -> list[AIPersonaVersion]:
    return list(
        (
            await db.execute(
                select(AIPersonaVersion)
                .where(AIPersonaVersion.persona_id == persona_id)
                .order_by(AIPersonaVersion.version)
            )
        )
        .scalars()
        .all()
    )


async def _version_by_number(
    db: AsyncSession, persona: AIPersona, version: int | None = None
) -> AIPersonaVersion:
    query = select(AIPersonaVersion).where(AIPersonaVersion.persona_id == persona.id)
    if version is None:
        query = query.order_by(AIPersonaVersion.version.desc()).limit(1)
    else:
        query = query.where(AIPersonaVersion.version == version)
    row = (await db.execute(query)).scalars().first()
    if row is None:
        raise PersonaApiError(404, "not_found", "Persona version not found")
    return row


async def _current_version(db: AsyncSession, persona: AIPersona) -> AIPersonaVersion | None:
    if persona.current_version_id is not None:
        row = (
            (
                await db.execute(
                    select(AIPersonaVersion).where(
                        AIPersonaVersion.id == persona.current_version_id,
                        AIPersonaVersion.persona_id == persona.id,
                    )
                )
            )
            .scalars()
            .first()
        )
        if row is not None:
            return row
    rows = await _versions(db, persona.id)
    return rows[-1] if rows else None


async def _children(
    db: AsyncSession, version_id: uuid.UUID
) -> tuple[list[AIPersonaToolRule], list[AIPersonaSkillDefault], list[AIPersonaLocale]]:
    tools = list(
        (
            await db.execute(
                select(AIPersonaToolRule)
                .where(AIPersonaToolRule.version_id == version_id)
                .order_by(AIPersonaToolRule.tool_key)
            )
        )
        .scalars()
        .all()
    )
    skills = list(
        (
            await db.execute(
                select(AIPersonaSkillDefault)
                .where(AIPersonaSkillDefault.version_id == version_id)
                .order_by(AIPersonaSkillDefault.priority.desc(), AIPersonaSkillDefault.skill_key)
            )
        )
        .scalars()
        .all()
    )
    locales = list(
        (
            await db.execute(
                select(AIPersonaLocale)
                .where(AIPersonaLocale.version_id == version_id)
                .order_by(AIPersonaLocale.locale, AIPersonaLocale.revision.desc())
            )
        )
        .scalars()
        .all()
    )
    return tools, skills, locales


async def _unique_key(
    db: AsyncSession, desired: str, *, scope: str, user_id: uuid.UUID | None
) -> str:
    base = slugify(desired)
    candidate = base
    while True:
        query = select(AIPersona.id).where(
            AIPersona.key == candidate,
            AIPersona.deleted_at.is_(None),
            AIPersona.scope == scope,
        )
        if scope == "user":
            query = query.where(AIPersona.user_id == user_id)
        if (await db.execute(query.limit(1))).scalars().first() is None:
            return candidate
        candidate = f"{base[:54]}-{uuid.uuid4().hex[:6]}"


async def _assert_name_available(
    db: AsyncSession,
    desired: str,
    *,
    scope: str,
    user_id: uuid.UUID | None,
    exclude_id: uuid.UUID | None = None,
) -> str:
    name = desired.strip()[:40]
    normalized = normalize_name(name)
    query = select(AIPersona.id).where(
        AIPersona.name_normalized == normalized,
        AIPersona.deleted_at.is_(None),
        AIPersona.scope == scope,
    )
    if scope == "user":
        query = query.where(AIPersona.user_id == user_id)
    if exclude_id is not None:
        query = query.where(AIPersona.id != exclude_id)
    if (await db.execute(query.limit(1))).scalars().first() is not None:
        raise PersonaApiError(409, "duplicate_name", "A persona with that name already exists")
    return name


async def _unique_name(
    db: AsyncSession,
    desired: str,
    *,
    scope: str,
    user_id: uuid.UUID | None,
    exclude_id: uuid.UUID | None = None,
) -> str:
    base = desired.strip()[:40]
    candidate = base
    index = 2
    while True:
        normalized = normalize_name(candidate)
        query = select(AIPersona.id).where(
            AIPersona.name_normalized == normalized,
            AIPersona.deleted_at.is_(None),
            AIPersona.scope == scope,
        )
        if scope == "user":
            query = query.where(AIPersona.user_id == user_id)
        if exclude_id is not None:
            query = query.where(AIPersona.id != exclude_id)
        if (await db.execute(query.limit(1))).scalars().first() is None:
            return candidate
        candidate = f"{base[:36]} {index}"
        index += 1


async def _resolve_skills(
    db: AsyncSession, rows: Sequence[SkillDefaultIn], user_id: uuid.UUID
) -> None:
    for row in rows:
        pack_query = select(AISkillPack).where(
            AISkillPack.key == row.skill_key,
            AISkillPack.status == "published",
            or_(AISkillPack.scope == "system", AISkillPack.user_id == user_id),
        )
        if row.skill_version_id is not None:
            pack_query = pack_query.where(AISkillPack.id == row.skill_version_id)
        pack = (await db.execute(pack_query.limit(1))).scalars().first()
        if pack is None:
            raise PersonaApiError(
                422, "skill_unavailable", f"skill {row.skill_key!r} is not available"
            )


async def _create_version(
    db: AsyncSession,
    persona: AIPersona,
    *,
    version: int,
    default_locale: str,
    prompt_template: str,
    template_engine: str,
    response_language: str,
    language_notes: str,
    generation_config: Mapping[str, Any],
    tool_rules: Sequence[ToolRuleIn],
    skill_defaults: Sequence[SkillDefaultIn],
    locales: Sequence[LocaleVariantIn],
    published: bool,
    created_by: uuid.UUID | None,
) -> AIPersonaVersion:
    # The engine is server-assigned: every API write path (create/update/
    # duplicate/restore) stores `restricted`, regardless of a stored seed row
    # or request field. The renderer itself has no engine argument.
    template_engine = "restricted"
    content_hash = _version_hash(
        default_locale=default_locale,
        prompt_template=prompt_template,
        template_engine=template_engine,
        response_language=response_language,
        language_notes=language_notes,
        generation_config=generation_config,
        tool_rules=tool_rules,
        skill_defaults=skill_defaults,
        locales=locales,
    )
    row = AIPersonaVersion(
        persona_id=persona.id,
        version=version,
        default_locale=default_locale,
        prompt_template=prompt_template,
        template_engine=template_engine,
        variables_schema=_variables_schema(),
        response_language=response_language,
        language_notes=language_notes,
        generation_config=dict(generation_config),
        content_hash=content_hash,
        published_at=utcnow() if published else None,
        created_by=created_by,
    )
    db.add(row)
    await db.flush()
    for rule in tool_rules:
        db.add(
            AIPersonaToolRule(
                version_id=row.id,
                tool_key=rule.tool_key,
                mode=rule.mode,
            )
        )
    for skill in skill_defaults:
        db.add(
            AIPersonaSkillDefault(
                version_id=row.id,
                skill_key=skill.skill_key,
                skill_version_id=skill.skill_version_id,
                activation=skill.activation,
                variables=dict(skill.variables),
                priority=skill.priority,
            )
        )
    for locale in locales:
        text = f"{locale.locale}:{locale.name}:{locale.description}:{locale.language_notes}"
        db.add(
            AIPersonaLocale(
                version_id=row.id,
                locale=locale.locale,
                revision=1,
                name=locale.name,
                description=locale.description,
                language_notes=locale.language_notes,
                status="published",
                source="authored",
                source_hash=_hash_text(text),
                content_hash=_hash_text(text),
            )
        )
    await db.flush()
    return row


def _validate_identity(
    *,
    default_locale: str,
    response_language: str,
    language_notes: str,
    generation_config: Mapping[str, Any] | None,
) -> dict[str, Any]:
    if not _locale_ok(default_locale):
        raise PersonaApiError(422, "invalid_locale", "Unsupported default locale")
    if not _response_language_ok(response_language):
        raise PersonaApiError(422, "invalid_response_language", "Unsupported response language")
    if len(language_notes) > 500:
        raise PersonaApiError(422, "language_notes_too_large", "Language notes are too long")
    return _validate_generation_config(generation_config)


def _rules_from_orm(rows: Sequence[AIPersonaToolRule]) -> list[ToolRuleIn]:
    return [
        ToolRuleIn(tool_key=row.tool_key, mode=row.mode)  # type: ignore[arg-type]
        for row in rows
    ]


def _skills_from_orm(rows: Sequence[AIPersonaSkillDefault]) -> list[SkillDefaultIn]:
    return [
        SkillDefaultIn(
            skill_key=row.skill_key,
            skill_version_id=row.skill_version_id,
            activation=row.activation,  # type: ignore[arg-type]
            variables=dict(row.variables or {}),
            priority=row.priority,
        )
        for row in rows
    ]


def _locales_from_orm(rows: Sequence[AIPersonaLocale]) -> list[LocaleVariantIn]:
    return [
        LocaleVariantIn(
            locale=row.locale,
            name=row.name,
            description=row.description,
            language_notes=row.language_notes,
        )
        for row in rows
    ]


async def create_persona(
    db: AsyncSession,
    user: User,
    payload: PersonaCreate,
    *,
    admin: bool = False,
) -> AIPersona:
    scope = "system" if admin else "user"
    owner_id = None if admin else user.id
    engine = _validate_template(payload.prompt_template, payload.template_engine)
    generation = _validate_identity(
        default_locale=payload.default_locale,
        response_language=payload.response_language,
        language_notes=payload.language_notes,
        generation_config=payload.generation_config,
    )
    tool_rules = list(payload.tool_rules)
    if tool_rules:
        try:
            validate_tool_rules(
                [{"tool_key": row.tool_key, "mode": row.mode} for row in tool_rules],
                granted=await _grants(db, user.id),
            )
        except PersonaToolUnavailableError as exc:
            raise PersonaApiError(422, exc.code, str(exc), **exc.as_detail()) from exc
    skills = _validate_skill_rows(payload.skill_defaults)
    await _resolve_skills(db, skills, user.id)
    locales = _validate_locale_rows(payload.locales)
    avatar, tags = validate_persona_media(payload.avatar, payload.tags)

    key = await _unique_key(
        db,
        payload.key or payload.name,
        scope=scope,
        user_id=owner_id,
    )
    name = await _assert_name_available(db, payload.name, scope=scope, user_id=owner_id)
    persona = AIPersona(
        key=key,
        scope=scope,
        user_id=owner_id,
        name=name,
        name_normalized=normalize_name(name),
        description=payload.description,
        icon=payload.icon,
        accent=payload.accent,
        avatar=avatar,
        tags=tags,
        status="published",
        copyable=payload.copyable,
        created_by=user.id,
        updated_by=user.id,
    )
    db.add(persona)
    await db.flush()
    version = await _create_version(
        db,
        persona,
        version=1,
        default_locale=payload.default_locale,
        prompt_template=payload.prompt_template,
        template_engine=engine,
        response_language=payload.response_language,
        language_notes=payload.language_notes,
        generation_config=generation,
        tool_rules=tool_rules,
        skill_defaults=skills,
        locales=locales,
        published=True,
        created_by=user.id,
    )
    persona.current_version_id = version.id
    if admin:
        await admin_audit.emit(
            db,
            actor=user.id,
            action="persona.create",
            resource_ref=admin_audit.resource(
                persona=persona.id, scope="system", version=1, content_hash=version.content_hash
            ),
        )
    await db.commit()
    await db.refresh(persona)
    return persona


async def update_persona(
    db: AsyncSession,
    user: User,
    persona_id: uuid.UUID,
    payload: PersonaUpdate,
    *,
    admin: bool = False,
) -> AIPersona:
    persona = (
        await _system_persona(db, persona_id)
        if admin
        else await _owned_persona(db, persona_id, user)
    )
    if not admin and persona.user_id != user.id:
        raise PersonaApiError(404, "not_found", "Persona not found")
    current = await _current_version(db, persona)
    tools, skills, locales = (
        await _children(db, current.id) if current is not None else ([], [], [])
    )
    tool_rules = (
        list(payload.tool_rules) if payload.tool_rules is not None else _rules_from_orm(tools)
    )
    skill_rows = (
        _validate_skill_rows(payload.skill_defaults)
        if payload.skill_defaults is not None
        else _skills_from_orm(skills)
    )
    locale_rows = (
        _validate_locale_rows(payload.locales)
        if payload.locales is not None
        else _locales_from_orm(locales)
    )
    prompt_template = (
        payload.prompt_template
        if payload.prompt_template is not None
        else (current.prompt_template if current is not None else "")
    )
    engine = _validate_template(prompt_template, payload.template_engine)
    default_locale = (
        payload.default_locale
        if payload.default_locale is not None
        else (current.default_locale if current is not None else "en")
    )
    response_language = (
        payload.response_language
        if payload.response_language is not None
        else (current.response_language if current is not None else "auto")
    )
    language_notes = (
        payload.language_notes
        if payload.language_notes is not None
        else (current.language_notes if current is not None else "")
    )
    generation = _validate_identity(
        default_locale=default_locale,
        response_language=response_language,
        language_notes=language_notes,
        generation_config=(
            payload.generation_config
            if payload.generation_config is not None
            else (current.generation_config if current is not None else {})
        ),
    )
    if tool_rules:
        try:
            validate_tool_rules(
                [{"tool_key": row.tool_key, "mode": row.mode} for row in tool_rules],
                granted=await _grants(db, user.id),
            )
        except PersonaToolUnavailableError as exc:
            raise PersonaApiError(422, exc.code, str(exc), **exc.as_detail()) from exc
    await _resolve_skills(db, skill_rows, user.id)
    avatar_set = "avatar" in payload.model_fields_set
    validated_avatar = validate_persona_avatar(payload.avatar) if avatar_set else persona.avatar
    validated_tags = (
        validate_persona_tags(payload.tags)
        if payload.tags is not None
        else list(persona.tags or [])
    )

    if payload.name is not None and normalize_name(payload.name) != persona.name_normalized:
        persona.name = await _assert_name_available(
            db,
            payload.name,
            scope=persona.scope,
            user_id=persona.user_id,
            exclude_id=persona.id,
        )
        persona.name_normalized = normalize_name(persona.name)
    if payload.description is not None:
        persona.description = payload.description
    if payload.icon is not None:
        persona.icon = payload.icon
    if payload.accent is not None:
        persona.accent = payload.accent
    if avatar_set:
        persona.avatar = validated_avatar
    if payload.tags is not None:
        persona.tags = validated_tags
    if payload.copyable is not None:
        persona.copyable = payload.copyable
    persona.updated_by = user.id

    all_versions = await _versions(db, persona.id)
    next_version = (all_versions[-1].version if all_versions else 0) + 1
    version = await _create_version(
        db,
        persona,
        version=next_version,
        default_locale=default_locale,
        prompt_template=prompt_template,
        template_engine=engine,
        response_language=response_language,
        language_notes=language_notes,
        generation_config=generation,
        tool_rules=tool_rules,
        skill_defaults=skill_rows,
        locales=locale_rows,
        published=not admin,
        created_by=user.id,
    )
    if not admin:
        persona.current_version_id = version.id
    elif persona.current_version_id is None:
        # A brand-new system persona with no published version yet: keep the
        # draft discoverable but not servable.
        persona.status = "draft"
    if admin:
        await admin_audit.emit(
            db,
            actor=user.id,
            action="persona.update",
            resource_ref=admin_audit.resource(
                persona=persona.id,
                scope="system",
                version=next_version,
                content_hash=version.content_hash,
            ),
        )
    await db.commit()
    await db.refresh(persona)
    return persona


async def delete_persona(db: AsyncSession, user: User, persona_id: uuid.UUID) -> None:
    persona = await _owned_persona(db, persona_id, user)
    if persona.scope != "user":
        raise PersonaApiError(403, "forbidden", "System personas are archived by an admin")
    persona.status = "archived"
    persona.deleted_at = utcnow()
    persona.updated_by = user.id
    await db.commit()


async def duplicate_persona(
    db: AsyncSession,
    user: User,
    persona_id: uuid.UUID,
    *,
    name: str | None = None,
) -> AIPersona:
    source = await _visible_persona(
        db, persona_id, user_id=user.id, include_archived=False, include_deleted=False
    )
    if source is None:
        raise PersonaApiError(404, "not_found", "Persona not found")
    if not source.copyable:
        raise PersonaApiError(403, "not_copyable", "This persona cannot be duplicated")
    source_version = await _current_version(db, source)
    if source_version is None:
        raise PersonaApiError(409, "persona_unavailable", "This persona has no content")
    tools, skills, locales = await _children(db, source_version.id)
    rows = _registry_rows()
    grants = await _grants(db, user.id)
    kept: list[ToolRuleIn] = []
    dropped: list[str] = []
    for rule in _rules_from_orm(tools):
        state = _tool_state(rule.tool_key, rows=rows, grants=grants)
        if state["available"] and state["entitled"]:
            kept.append(rule)
        else:
            dropped.append(rule.tool_key)
    keep_skills = [row for row in _skills_from_orm(skills) if row.activation != "manual"]
    new_name = name or await _unique_name(
        db, f"Copy of {source.name}", scope="user", user_id=user.id
    )
    payload = PersonaCreate(
        name=new_name,
        description=source.description,
        icon=source.icon,
        accent=source.accent,
        avatar=PersonaAvatar.model_validate(source.avatar) if source.avatar else None,
        tags=[PersonaTag.model_validate(row) for row in (source.tags or [])],
        prompt_template=source_version.prompt_template,
        template_engine=source_version.template_engine,
        default_locale=source_version.default_locale,
        response_language=source_version.response_language,
        language_notes=source_version.language_notes,
        generation_config=dict(source_version.generation_config or {}),
        tool_rules=kept,
        skill_defaults=keep_skills,
        locales=_locales_from_orm(locales),
    )
    persona = await create_persona(db, user, payload)
    persona.forked_from_id = source.id
    await db.flush()
    await db.commit()
    await db.refresh(persona)
    if dropped:
        # The API response names what duplication had to drop for this caller.
        object.__setattr__(persona, "dropped_tool_keys", dropped)
    return persona


async def get_detail(
    db: AsyncSession,
    user: User,
    persona_id: uuid.UUID,
    *,
    admin: bool = False,
) -> PersonaDetailData:
    persona = (
        await _system_persona(db, persona_id)
        if admin
        else await _visible_persona(
            db, persona_id, user_id=user.id, include_archived=True, include_deleted=False
        )
    )
    if persona is None:
        raise PersonaApiError(404, "not_found", "Persona not found")
    versions = await _versions(db, persona.id)
    current = await _current_version(db, persona)
    if not admin and persona.user_id != user.id:
        # A visible system/built-in row never exposes another author's draft
        # versions to a non-owner; only published content (or the published
        # current pointer) is serialized.
        versions = [row for row in versions if row.published_at is not None]
        if current is not None and current.published_at is None:
            current = None
    tools, skills, locales = (
        await _children(db, current.id) if current is not None else ([], [], [])
    )
    return PersonaDetailData(
        persona=persona,
        current_version=current,
        versions=versions,
        tools=tools,
        skills=skills,
        locales=locales,
    )


async def list_personas(
    db: AsyncSession,
    user: User,
    *,
    admin: bool = False,
    status: str | None = None,
) -> list[AIPersona]:
    query = select(AIPersona).where(AIPersona.deleted_at.is_(None))
    if admin:
        query = query.where(_system_only())
    else:
        query = query.where(
            or_(
                AIPersona.user_id == user.id,
                (AIPersona.scope == "system") & (AIPersona.status == "published"),
            )
        )
    if status is not None:
        query = query.where(AIPersona.status == status)
    rows = (
        (await db.execute(query.order_by(AIPersona.name_normalized, AIPersona.id))).scalars().all()
    )
    return list(rows)


async def replace_tools(
    db: AsyncSession,
    user: User,
    persona_id: uuid.UUID,
    rules: Sequence[ToolRuleIn],
    *,
    admin: bool = False,
) -> PersonaDetailData:
    return await _replace_children(
        db,
        user,
        persona_id,
        admin=admin,
        tool_rules=list(rules),
    )


async def replace_skills(
    db: AsyncSession,
    user: User,
    persona_id: uuid.UUID,
    skills: Sequence[SkillDefaultIn],
    *,
    admin: bool = False,
) -> PersonaDetailData:
    return await _replace_children(
        db,
        user,
        persona_id,
        admin=admin,
        skill_defaults=_validate_skill_rows(skills),
    )


async def replace_locales(
    db: AsyncSession,
    user: User,
    persona_id: uuid.UUID,
    locales: Sequence[LocaleVariantIn],
    *,
    admin: bool = False,
) -> PersonaDetailData:
    return await _replace_children(
        db,
        user,
        persona_id,
        admin=admin,
        locales=_validate_locale_rows(locales),
    )


async def _replace_children(
    db: AsyncSession,
    user: User,
    persona_id: uuid.UUID,
    *,
    admin: bool,
    tool_rules: list[ToolRuleIn] | None = None,
    skill_defaults: list[SkillDefaultIn] | None = None,
    locales: list[LocaleVariantIn] | None = None,
) -> PersonaDetailData:
    persona = (
        await _system_persona(db, persona_id)
        if admin
        else await _owned_persona(db, persona_id, user)
    )
    current = await _current_version(db, persona)
    if current is None:
        raise PersonaApiError(409, "persona_unavailable", "Persona has no current version")
    old_tools, old_skills, old_locales = await _children(db, current.id)
    final_tools = tool_rules if tool_rules is not None else _rules_from_orm(old_tools)
    final_skills = skill_defaults if skill_defaults is not None else _skills_from_orm(old_skills)
    final_locales = locales if locales is not None else _locales_from_orm(old_locales)
    if final_tools:
        try:
            validate_tool_rules(
                [{"tool_key": row.tool_key, "mode": row.mode} for row in final_tools],
                granted=await _grants(db, user.id),
            )
        except PersonaToolUnavailableError as exc:
            raise PersonaApiError(422, exc.code, str(exc), **exc.as_detail()) from exc
    await _resolve_skills(db, final_skills, user.id)
    versions = await _versions(db, persona.id)
    next_version = (versions[-1].version if versions else 0) + 1
    version = await _create_version(
        db,
        persona,
        version=next_version,
        default_locale=current.default_locale,
        prompt_template=current.prompt_template,
        template_engine=current.template_engine,
        response_language=current.response_language,
        language_notes=current.language_notes,
        generation_config=current.generation_config or {},
        tool_rules=final_tools,
        skill_defaults=final_skills,
        locales=final_locales,
        published=not admin,
        created_by=user.id,
    )
    if not admin:
        persona.current_version_id = version.id
    persona.updated_by = user.id
    if admin:
        await admin_audit.emit(
            db,
            actor=user.id,
            action="persona.update",
            resource_ref=admin_audit.resource(
                persona=persona.id,
                scope="system",
                version=next_version,
                content_hash=version.content_hash,
            ),
        )
    await db.commit()
    return await get_detail(db, user, persona.id, admin=admin)


async def tool_rules_with_state(
    db: AsyncSession, user: User, persona_id: uuid.UUID, *, admin: bool = False
) -> list[dict[str, Any]]:
    detail = await get_detail(db, user, persona_id, admin=admin)
    rows = _registry_rows()
    grants = await _grants(db, user.id)
    result = []
    for rule in detail.tools:
        state = _tool_state(rule.tool_key, rows=rows, grants=grants)
        result.append(
            {
                "tool_key": rule.tool_key,
                "mode": rule.mode,
                **state,
            }
        )
    return result


def _preview_render(
    template: str,
    notes: str,
    context: Mapping[str, Any],
    *,
    unknown_as_fallback: bool,
) -> dict[str, Any]:
    """Render a preview through the restricted renderer + code allowlist.

    ``unknown_as_fallback`` keeps the user preview's result contract (a typed
    unknown token becomes ``fallback`` rather than a 422). The admin preview
    passes ``False`` so a malicious/unknown token is rejected outright.
    """
    if notes:
        template = f"{template}\n\n{notes}".strip()
    outcome = render_persona_safe(
        {
            "prompt_template": template,
            "variables_schema": _variables_schema(),
            "template_engine": "restricted",
        },
        context,
        ALLOWED_VARIABLES,
    )
    if not outcome["ok"]:
        error = outcome.get("error") or {}
        code = error.get("code")
        if unknown_as_fallback and code == "unknown_variable":
            token = error.get("token")
            return {
                "rendered_persona_layer": "",
                "token_estimate": 0,
                "unknown_variables": [token] if token else [],
                "fallback": True,
            }
        raise PersonaApiError(422, code or "invalid_template", error.get("message", "invalid"))
    rendered = str(outcome["output"])
    return {
        "rendered_persona_layer": rendered,
        "token_estimate": max(1, len(rendered) // 4),
        "unknown_variables": [],
        "fallback": False,
    }


async def preview_persona(
    db: AsyncSession,
    user: User,
    persona_id: uuid.UUID,
    *,
    sample: Mapping[str, Any],
    prompt_template: str | None = None,
    language_notes: str | None = None,
) -> dict[str, Any]:
    detail = await get_detail(db, user, persona_id)
    template = prompt_template
    if template is None:
        template = detail.current_version.prompt_template if detail.current_version else ""
    notes = language_notes
    if notes is None:
        notes = detail.current_version.language_notes if detail.current_version else ""
    return _preview_render(
        template,
        notes,
        _sample_context(user, sample),
        unknown_as_fallback=True,
    )


async def preview_persona_admin(
    db: AsyncSession,
    user: User,
    persona_id: uuid.UUID,
    *,
    sample: Mapping[str, Any],
    version: int | None = None,
    prompt_template: str | None = None,
    language_notes: str | None = None,
) -> dict[str, Any]:
    """Preview a system-persona version/draft without persisting anything.

    The persona lookup is system-scope only, so a user's private or another
    tenant's row is a hidden 404. A stored draft (``published_at is None``)
    is readable here because the admin surface already serializes it; the
    response never includes prompt text in audit/log output and the render
    context stays the code-owned sample projection.
    """
    persona = await _system_persona(db, persona_id)
    row = (
        await _version_by_number(db, persona, version)
        if version is not None
        else await _current_version(db, persona)
    )
    template = (
        prompt_template if prompt_template is not None else (row.prompt_template if row else "")
    )
    notes = language_notes if language_notes is not None else (row.language_notes if row else "")
    return _preview_render(
        template,
        notes,
        _sample_context(user, sample),
        unknown_as_fallback=False,
    )


def _sample_context(user: User, sample: Mapping[str, Any]) -> dict[str, Any]:
    now = utcnow()
    name = (user.full_name or "").strip()
    context: dict[str, Any] = {
        "now": now.isoformat(),
        "today": now.date().isoformat(),
        "time": now.strftime("%H:%M"),
        "timezone": now.tzname() or "UTC",
        "day_of_week": now.strftime("%A"),
        "locale": user.locale or "en",
        "ui_locale": user.locale or "en",
        "user": {"display_name": name, "first_name": name.split()[0] if name else ""},
        "product": {"name": "Career Assistant", "version": "preview"},
        "conversation": {"title": "Preview"},
        "response_language": "auto",
        "profile": {"headline": ""},
        "page": {"route": "/chat"},
    }
    for key, value in sample.items():
        if key == "user.display_name":
            context["user"]["display_name"] = value
        elif key == "user.first_name":
            context["user"]["first_name"] = value
        elif "." in key:
            head, tail = key.split(".", 1)
            if isinstance(context.get(head), dict):
                context[head][tail] = value
        elif key in context:
            context[key] = value
    return context


async def bootstrap(
    db: AsyncSession,
    user: User,
    *,
    session_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    if not await personas_enabled(db):
        return {
            "enabled": False,
            "personas": [],
            "default": None,
            "pinned": None,
            "tool_catalog": [],
            "unavailable_tools": [],
        }
    personas = await list_personas(db, user)
    default_persona, default_scope = await resolve_default_persona(db, user_id=user.id)
    default_row = None
    if default_persona is not None:
        scope = default_scope or default_persona.scope
        locked = False
        if scope == "system":
            default_lock_row = (
                (
                    await db.execute(
                        select(AIPersonaDefault).where(AIPersonaDefault.scope == "system")
                    )
                )
                .scalars()
                .first()
            )
            locked = bool(default_lock_row and default_lock_row.locked)
        default_row = {
            "persona_id": default_persona.id,
            "scope": scope,
            "locked": locked,
        }
    pinned: Any = None
    unavailable: list[str] = []
    if session_id is not None:
        session = (
            (await db.execute(select(ChatSession).where(ChatSession.id == session_id)))
            .scalars()
            .first()
        )
        if session is None or session.user_id != user.id:
            raise PersonaApiError(404, "not_found", "Session not found")
        if session.persona_id is not None:
            pinned_persona = await _persona_by_id(db, session.persona_id)
            if pinned_persona is None or pinned_persona.deleted_at is not None:
                pinned = "deleted"
            elif pinned_persona.status == "archived":
                pinned = {
                    "persona_id": pinned_persona.id,
                    "persona_locale": session.persona_locale,
                    "name": pinned_persona.name,
                    "state": "archived",
                }
            else:
                pinned = {
                    "persona_id": pinned_persona.id,
                    "persona_locale": session.persona_locale,
                    "name": pinned_persona.name,
                    "state": "ok",
                }
            if pinned_persona is not None:
                version = await _current_version(db, pinned_persona)
                if version is not None:
                    rules, _skills, _locales = await _children(db, version.id)
                    known = set(_registry_rows())
                    unavailable = sorted(
                        rule.tool_key for rule in rules if rule.tool_key not in known
                    )
    grants = await _grants(db, user.id)
    rows = _registry_rows()
    catalog = [
        {
            "key": key,
            "title": row.get("title") or key,
            "group": "data" if row.get("category") == "cv" else (row.get("category") or "action"),
            "risk_class": row.get("risk_class") or "read-only",
            "available": _tool_state(key, rows=rows, grants=grants)["available"],
            "entitled": _tool_state(key, rows=rows, grants=grants)["entitled"],
            "always_on": bool(row.get("always_on")),
        }
        for key, row in sorted(rows.items())
        if key not in MAIN_CHAT_INTERNAL_KEYS
    ]
    return {
        "enabled": True,
        "personas": personas,
        "default": default_row,
        "pinned": pinned,
        "tool_catalog": catalog,
        "unavailable_tools": unavailable,
    }


async def get_user_default(db: AsyncSession, user: User) -> dict[str, Any]:
    user_row = (
        (await db.execute(select(AIPersonaDefault).where(AIPersonaDefault.user_id == user.id)))
        .scalars()
        .first()
    )
    system_row = (
        (await db.execute(select(AIPersonaDefault).where(AIPersonaDefault.scope == "system")))
        .scalars()
        .first()
    )
    if user_row is not None:
        return {
            "persona_id": user_row.persona_id,
            "scope": "user",
            "locked": False,
        }
    if system_row is not None:
        return {
            "persona_id": system_row.persona_id,
            "scope": "system",
            "locked": bool(system_row.locked),
        }
    return {"persona_id": None, "scope": None, "locked": False}


async def set_user_default(db: AsyncSession, user: User, persona_id: uuid.UUID) -> dict[str, Any]:
    system_row = (
        (await db.execute(select(AIPersonaDefault).where(AIPersonaDefault.scope == "system")))
        .scalars()
        .first()
    )
    if system_row is not None and system_row.locked:
        raise PersonaApiError(
            409, "default_locked", "The instance default is managed by your organization"
        )
    persona = await _visible_persona(
        db, persona_id, user_id=user.id, include_archived=False, include_deleted=False
    )
    if persona is None:
        raise PersonaApiError(404, "not_found", "Persona not found")
    row = (
        (await db.execute(select(AIPersonaDefault).where(AIPersonaDefault.user_id == user.id)))
        .scalars()
        .first()
    )
    if row is None:
        row = AIPersonaDefault(
            scope="user",
            user_id=user.id,
            persona_id=persona.id,
            locked=False,
            created_by=user.id,
        )
        db.add(row)
    else:
        row.persona_id = persona.id
    await db.commit()
    return {"persona_id": persona.id, "scope": "user", "locked": False}


async def get_system_default(db: AsyncSession) -> dict[str, Any]:
    row = (
        (await db.execute(select(AIPersonaDefault).where(AIPersonaDefault.scope == "system")))
        .scalars()
        .first()
    )
    if row is None:
        return {"persona_id": None, "scope": "system", "locked": False}
    return {"persona_id": row.persona_id, "scope": "system", "locked": bool(row.locked)}


async def set_system_default(
    db: AsyncSession, admin: User, persona_id: uuid.UUID
) -> dict[str, Any]:
    persona = await _system_persona(db, persona_id)
    row = (
        (await db.execute(select(AIPersonaDefault).where(AIPersonaDefault.scope == "system")))
        .scalars()
        .first()
    )
    if row is None:
        row = AIPersonaDefault(
            scope="system", user_id=None, persona_id=persona.id, locked=False, created_by=admin.id
        )
        db.add(row)
    else:
        row.persona_id = persona.id
    await admin_audit.emit(
        db,
        actor=admin.id,
        action="persona.default.set",
        resource_ref=admin_audit.resource(persona=persona.id, scope="system"),
    )
    await db.commit()
    return {"persona_id": persona.id, "scope": "system", "locked": bool(row.locked)}


async def set_system_default_lock(db: AsyncSession, admin: User, locked: bool) -> dict[str, Any]:
    row = (
        (await db.execute(select(AIPersonaDefault).where(AIPersonaDefault.scope == "system")))
        .scalars()
        .first()
    )
    if row is None:
        raise PersonaApiError(409, "default_unset", "Set a system default before locking it")
    row.locked = locked
    await admin_audit.emit(
        db,
        actor=admin.id,
        action="persona.default.lock",
        resource_ref=admin_audit.resource(persona=row.persona_id, scope="system", locked=locked),
    )
    await db.commit()
    return {"persona_id": row.persona_id, "scope": "system", "locked": locked}


async def publish_persona(
    db: AsyncSession,
    admin: User,
    persona_id: uuid.UUID,
    *,
    change_note: str,
    confirm_diff_hash: str,
) -> AIPersona:
    persona = await _system_persona(db, persona_id)
    versions = await _versions(db, persona.id)
    if not versions:
        raise PersonaApiError(409, "persona_unavailable", "Persona has no version to publish")
    target = versions[-1]
    previous = persona.current_version_id
    base_version = next(
        (row for row in versions if row.id == previous and row.id != target.id), None
    )
    diff = await _diff_versions(db, base_version, target)
    if diff["diff_hash"] != confirm_diff_hash:
        raise PersonaApiError(
            409, "diff_changed", "The version changed; review the diff and publish again"
        )
    if target.published_at is None:
        target.published_at = utcnow()
    persona.current_version_id = target.id
    persona.updated_by = admin.id
    if persona.status != "published":
        persona.status = "published"
    await admin_audit.emit(
        db,
        actor=admin.id,
        action="persona.publish",
        resource_ref=admin_audit.resource(
            persona=persona.id,
            scope="system",
            version=target.version,
            content_hash=target.content_hash,
            changed=change_note,
        ),
    )
    await db.commit()
    await db.refresh(persona)
    return persona


async def archive_persona(db: AsyncSession, admin: User, persona_id: uuid.UUID) -> AIPersona:
    persona = await _system_persona(db, persona_id)
    persona.status = "archived"
    persona.updated_by = admin.id
    await admin_audit.emit(
        db,
        actor=admin.id,
        action="persona.archive",
        resource_ref=admin_audit.resource(persona=persona.id, scope="system"),
    )
    await db.commit()
    await db.refresh(persona)
    return persona


async def list_versions(
    db: AsyncSession, admin: User, persona_id: uuid.UUID
) -> list[AIPersonaVersion]:
    persona = await _system_persona(db, persona_id)
    return await _versions(db, persona.id)


async def diff_versions(
    db: AsyncSession,
    admin: User,
    persona_id: uuid.UUID,
    version: int,
    *,
    against: int | None = None,
) -> dict[str, Any]:
    persona = await _system_persona(db, persona_id)
    target = await _version_by_number(db, persona, version)
    base: AIPersonaVersion | None
    if against is not None:
        base = await _version_by_number(db, persona, against)
    else:
        rows = await _versions(db, persona.id)
        base = next(
            (row for row in reversed(rows) if row.version < target.version),
            None,
        )
    return await _diff_versions(db, base, target)


async def restore_version(
    db: AsyncSession,
    admin: User,
    persona_id: uuid.UUID,
    version: int,
) -> AIPersonaVersion:
    persona = await _system_persona(db, persona_id)
    source = await _version_by_number(db, persona, version)
    # Restore is a write path: run the authoring guard on the copied template
    # (a legacy/seed row can never reintroduce an unsupported engine).
    _validate_template(source.prompt_template, source.template_engine)
    tools, skills, locales = await _children(db, source.id)
    rows = await _versions(db, persona.id)
    next_version = (rows[-1].version if rows else 0) + 1
    restored = await _create_version(
        db,
        persona,
        version=next_version,
        default_locale=source.default_locale,
        prompt_template=source.prompt_template,
        template_engine=source.template_engine,
        response_language=source.response_language,
        language_notes=source.language_notes,
        generation_config=source.generation_config or {},
        tool_rules=_rules_from_orm(tools),
        skill_defaults=_skills_from_orm(skills),
        locales=_locales_from_orm(locales),
        published=False,
        created_by=admin.id,
    )
    await admin_audit.emit(
        db,
        actor=admin.id,
        action="persona.version.restore",
        resource_ref=admin_audit.resource(
            persona=persona.id,
            scope="system",
            version=next_version,
            restored_from=version,
        ),
    )
    await db.commit()
    return restored


async def _diff_versions(
    db: AsyncSession,
    base: AIPersonaVersion | None,
    target: AIPersonaVersion,
) -> dict[str, Any]:
    base_prompt = base.prompt_template if base is not None else ""
    prompt_diff = "\n".join(
        difflib.unified_diff(
            base_prompt.splitlines(),
            target.prompt_template.splitlines(),
            fromfile=f"v{base.version}" if base is not None else "new",
            tofile=f"v{target.version}",
            lineterm="",
        )
    )
    base_tools, base_skills, _ = await _children(db, base.id) if base is not None else ([], [], [])
    target_tools, target_skills, _ = await _children(db, target.id)
    tool_diff = _collection_diff(
        {row.tool_key: row.mode for row in base_tools},
        {row.tool_key: row.mode for row in target_tools},
    )
    skill_diff = _collection_diff(
        {row.skill_key: row.activation for row in base_skills},
        {row.skill_key: row.activation for row in target_skills},
    )
    payload = {
        "from_version": base.version if base is not None else 0,
        "to_version": target.version,
        "prompt_diff": prompt_diff,
        "tool_diff": tool_diff,
        "skill_diff": skill_diff,
    }
    payload["diff_hash"] = _hash_json(payload)
    return payload


def _collection_diff(before: Mapping[str, str], after: Mapping[str, str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for key in sorted(set(before) | set(after)):
        if before.get(key) != after.get(key):
            rows.append(
                {
                    "key": key,
                    "before": before.get(key),
                    "after": after.get(key),
                }
            )
    return rows


async def persona_out_defaults(
    db: AsyncSession, user: User, personas: Sequence[AIPersona]
) -> set[uuid.UUID]:
    default = await get_user_default(db, user)
    persona_id = default.get("persona_id")
    return {persona_id} if persona_id else set()


async def pending_switch_blocked(db: AsyncSession, session_id: uuid.UUID) -> bool:
    count = (
        await db.execute(
            select(func.count(ProfileProposal.id)).where(
                ProfileProposal.chat_session_id == session_id,
                ProfileProposal.status == "pending",
            )
        )
    ).scalar_one()
    return bool(count)


__all__ = [
    "PersonaApiError",
    "PersonaDetailData",
    "archive_persona",
    "bootstrap",
    "create_persona",
    "delete_persona",
    "diff_versions",
    "duplicate_persona",
    "get_detail",
    "get_system_default",
    "get_user_default",
    "list_personas",
    "list_versions",
    "pending_switch_blocked",
    "persona_out_defaults",
    "preview_persona",
    "preview_persona_admin",
    "publish_persona",
    "replace_locales",
    "replace_skills",
    "replace_tools",
    "restore_version",
    "set_system_default",
    "set_system_default_lock",
    "set_user_default",
    "tool_rules_with_state",
    "update_persona",
    "utcnow",
]
