"""Persona CRUD, resolution surfaces and admin publishing (plan 87a T3).

The turn composer lives in :mod:`app.ai.personas.service`; this module owns
the HTTP-facing lifecycle: scoped visibility, immutable versions, default
rows, duplicates, preview, admin publish/archive/restore and the audit rows
those mutations require. Every write validates through the T2 authoring
guard, the tool-policy save gate and the skill/locale validators before it
touches a row.
"""

from __future__ import annotations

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

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.personas.authoring import validate_authoring_template
from app.ai.personas.flags import persona_media_upload_enabled, personas_enabled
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
    PERSONA_ACCENTS,
    PERSONA_ICONS,
    AIPersona,
    AIPersonaDefault,
    AIPersonaDraft,
    AIPersonaLocale,
    AIPersonaSkillDefault,
    AIPersonaToolRule,
    AIPersonaVersion,
)
from app.models.profile_proposal_model import ProfileProposal
from app.models.skill_pack_model import AISkillPack
from app.models.user_model import User
from app.schemas.personas import (
    LOCALE_PATTERN,
    LocaleVariantIn,
    PersonaAvatar,
    PersonaCreate,
    PersonaTag,
    PersonaUpdate,
    SkillDefaultIn,
    ToolRuleIn,
)
from app.services import persona_media_store
from app.services.audit import admin as admin_audit
from app.services.persona_media import (
    ASSET_ID_RE,
    AVATAR_MAX_BYTES,
    MAX_TAG_ICON_CHARS,
    MAX_TAG_LABEL_CHARS,
    MAX_TAGS,
    MAX_TOTAL_MEDIA_BYTES,
    TAG_IMAGE_MAX_BYTES,
    TAG_LONG_EDGE,
    MediaValidationError,
    media_byte_size,
    media_url,
    media_url_matches,
    normalize_avatar_url,
    normalize_data_url,
)

LOCALE_RE = re.compile(LOCALE_PATTERN)
GENERATION_KEYS = {"temperature", "top_p", "max_tokens", "stop"}
RESPONSE_LANGUAGE_RE = re.compile(LOCALE_PATTERN)
MAX_NAME_CHARS = 40
MAX_DESCRIPTION_CHARS = 120
MAX_LANGUAGE_NOTES_CHARS = 500
MAX_LIST_MEDIA_BYTES = 512 * 1024
MAX_LIST_LIMIT = 200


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
    draft: AIPersonaDraft | None = None
    draft_revision: int | None = None


@dataclass(frozen=True)
class LocaleRecord:
    """One locale row's content plus server-controlled provenance/review."""

    locale: str
    name: str
    description: str = ""
    language_notes: str = ""
    source: str = "authored"
    source_hash: str | None = None
    content_hash: str | None = None
    reviewed_by: uuid.UUID | None = None
    reviewed_at: datetime | None = None
    revision: int = 1


def effective_identity(persona: AIPersona) -> dict[str, Any]:
    """Published identity fields, or the admin draft view when attached."""
    draft = getattr(persona, "_draft_view", None)
    if draft is not None:
        row = {
            "name": draft.name,
            "description": draft.description,
            "icon": draft.icon,
            "accent": draft.accent,
            "avatar": draft.avatar,
            "tags": list(draft.tags or []),
            "has_draft": True,
            "draft_revision": draft.revision,
            "updated_at": draft.updated_at,
        }
    else:
        row = {
            "name": persona.name,
            "description": persona.description,
            "icon": persona.icon,
            "accent": persona.accent,
            "avatar": persona.avatar,
            "tags": list(persona.tags or []),
            "has_draft": False,
            "draft_revision": None,
            "updated_at": persona.updated_at,
        }
    budget = getattr(persona, "_media_budget_fields", None)
    if budget is not None:
        row["avatar"] = budget["avatar"]
        row["tags"] = list(budget["tags"])
    return row


def utcnow() -> datetime:
    return datetime.now(UTC)


def normalize_name(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def slugify(value: str) -> str:
    text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")
    slug = slug[:64].strip("-")
    if len(slug) < 2:
        slug = (slug + "-persona") if slug else "persona"
    return slug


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


def _system_only():
    return AIPersona.scope == "system"


def _locale_ok(value: str) -> bool:
    return bool(LOCALE_RE.fullmatch(value)) and 2 <= len(value) <= 35


def _response_language_ok(value: str) -> bool:
    return value == "auto" or (bool(RESPONSE_LANGUAGE_RE.fullmatch(value)) and len(value) <= 35)


def _validate_icon(value: str) -> str:
    if value not in PERSONA_ICONS:
        raise PersonaApiError(422, "invalid_icon", "Unsupported persona icon")
    return value


def _validate_accent(value: str) -> str:
    if value not in PERSONA_ACCENTS:
        raise PersonaApiError(422, "invalid_accent", "Unsupported persona accent")
    return value


def _validate_name(value: str | None, *, required: bool = True) -> str | None:
    if value is None:
        if required:
            raise PersonaApiError(422, "name_invalid", "Persona name is required")
        return None
    name = value.strip()
    if not 1 <= len(name) <= MAX_NAME_CHARS:
        raise PersonaApiError(
            422, "name_invalid", f"Persona name must be 1 to {MAX_NAME_CHARS} characters"
        )
    if not normalize_name(name):
        raise PersonaApiError(422, "name_invalid", "Persona name is required")
    return name


def _validate_description(value: str) -> str:
    if len(value) > MAX_DESCRIPTION_CHARS:
        raise PersonaApiError(
            422,
            "description_invalid",
            f"Description must be at most {MAX_DESCRIPTION_CHARS} characters",
        )
    return value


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
            or not all(isinstance(item, str) and 1 <= len(item) <= 64 for item in stop)
        ):
            raise PersonaApiError(
                422, "invalid_generation_config", "stop must list ≤4 strings of 1-64 chars"
            )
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
        if not row.name.strip():
            raise PersonaApiError(422, "invalid_locale", "Locale name is required")
        seen.add(row.locale)
        validated.append(row)
    return validated


def _validate_skill_rows(rows: Iterable[SkillDefaultIn]) -> list[SkillDefaultIn]:
    seen: set[str] = set()
    validated: list[SkillDefaultIn] = []
    for row in rows:
        if row.skill_key in seen:
            raise PersonaApiError(409, "duplicate_skill", "Duplicate skill default")
        seen.add(row.skill_key)
        if len(row.variables) > 64:
            raise PersonaApiError(422, "invalid_variables", "Too many skill variables")
        validated.append(row)
    return validated


def _tag_label_key(label: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", label).casefold().split())


def _media_too_large() -> PersonaApiError:
    return PersonaApiError(
        422,
        "media_too_large",
        f"Total avatar and tag media must be at most {MAX_TOTAL_MEDIA_BYTES // 1024} KiB decoded",
    )


def _validate_media_ref_fields(
    *,
    asset_id: Any,
    url: Any,
    code: str,
    subject: str,
) -> str:
    if asset_id is None:
        if url is not None:
            raise PersonaApiError(422, code, f"{subject} url requires asset_id")
        raise PersonaApiError(422, code, f"{subject} asset_id is required")
    if not isinstance(asset_id, str) or not ASSET_ID_RE.fullmatch(asset_id):
        raise PersonaApiError(422, code, f"{subject} asset_id is invalid")
    if url is not None and not media_url_matches(asset_id, url):
        raise PersonaApiError(422, code, f"{subject} url must be a same-origin media path")
    return asset_id


async def _resolve_media_asset(
    db: AsyncSession,
    user: User,
    *,
    asset_id: str,
    kind: str,
    code: str,
    subject: str,
    enforce_flag: bool,
):
    if enforce_flag and not await persona_media_upload_enabled(db):
        raise PersonaApiError(503, "media_upload_disabled", "Persona media upload is disabled")
    asset = await persona_media_store.resolve_referenceable_asset(db, user, asset_id, kind=kind)
    if asset is None:
        raise PersonaApiError(422, code, f"{subject} asset is not available")
    return asset


async def validate_persona_avatar(
    db: AsyncSession, user: User, avatar: PersonaAvatar | None, *, enforce_flag: bool = True
) -> dict[str, str] | None:
    if avatar is None:
        return None
    if avatar.asset_id is not None or avatar.url is not None:
        asset_id = _validate_media_ref_fields(
            asset_id=avatar.asset_id,
            url=avatar.url,
            code="invalid_avatar",
            subject="Avatar",
        )
        if avatar.data_url is not None:
            try:
                normalize_avatar_url(avatar.data_url)
            except MediaValidationError as exc:
                raise PersonaApiError(422, exc.code, exc.message) from exc
        await _resolve_media_asset(
            db,
            user,
            asset_id=asset_id,
            kind="avatar",
            code="invalid_avatar",
            subject="Avatar",
            enforce_flag=enforce_flag,
        )
        return {"asset_id": asset_id, "url": media_url(asset_id)}
    if avatar.data_url is None:
        raise PersonaApiError(422, "invalid_avatar", "Avatar must be an image data URL or asset")
    try:
        normalized = normalize_avatar_url(avatar.data_url)
    except MediaValidationError as exc:
        raise PersonaApiError(422, exc.code, exc.message) from exc
    return {"data_url": normalized.data_url}


async def validate_persona_tags(
    db: AsyncSession,
    user: User,
    tags: Sequence[PersonaTag],
    *,
    enforce_flag: bool = True,
) -> list[dict[str, str]]:
    if len(tags) > MAX_TAGS:
        raise PersonaApiError(422, "invalid_tags", f"At most {MAX_TAGS} tags are allowed")
    seen: set[str] = set()
    normalized: list[dict[str, str]] = []
    media_bytes = 0
    for raw_tag in tags:
        if isinstance(raw_tag, Mapping):
            label_value = raw_tag.get("label", "")
            icon_value = raw_tag.get("icon")
            image_value = raw_tag.get("image_url")
            asset_value = raw_tag.get("asset_id")
            url_value = raw_tag.get("url")
        else:
            label_value = getattr(raw_tag, "label", "")
            icon_value = getattr(raw_tag, "icon", None)
            image_value = getattr(raw_tag, "image_url", None)
            asset_value = getattr(raw_tag, "asset_id", None)
            url_value = getattr(raw_tag, "url", None)
        if not isinstance(label_value, str):
            raise PersonaApiError(422, "invalid_tags", "Tag label must be text")
        label = label_value.strip()
        if not 1 <= len(label) <= MAX_TAG_LABEL_CHARS:
            raise PersonaApiError(
                422,
                "invalid_tags",
                f"Tag label must be 1 to {MAX_TAG_LABEL_CHARS} characters",
            )
        key = _tag_label_key(label)
        if key in seen:
            raise PersonaApiError(422, "duplicate_tag", "Duplicate tag label")
        seen.add(key)
        icon = icon_value.strip() if isinstance(icon_value, str) else ""
        if len(icon) > MAX_TAG_ICON_CHARS:
            raise PersonaApiError(
                422,
                "invalid_tags",
                f"Tag icon must be at most {MAX_TAG_ICON_CHARS} characters",
            )
        row: dict[str, str] = {"label": label}
        if icon:
            row["icon"] = icon
        if asset_value is not None or url_value is not None:
            asset_id = _validate_media_ref_fields(
                asset_id=asset_value,
                url=url_value,
                code="invalid_tags",
                subject="Tag image",
            )
            if isinstance(image_value, str) and image_value.strip():
                try:
                    normalized_image = normalize_data_url(
                        image_value.strip(),
                        max_bytes=TAG_IMAGE_MAX_BYTES,
                        long_edge=TAG_LONG_EDGE,
                        code="invalid_tags",
                        subject="Tag image",
                    )
                except MediaValidationError as exc:
                    raise PersonaApiError(422, exc.code, exc.message) from exc
                media_bytes += normalized_image.byte_size
            asset = await _resolve_media_asset(
                db,
                user,
                asset_id=asset_id,
                kind="tag",
                code="invalid_tags",
                subject="Tag image",
                enforce_flag=enforce_flag,
            )
            row["asset_id"] = asset_id
            row["url"] = media_url(asset_id)
            media_bytes += int(asset.bytes)
        else:
            image = image_value.strip() if isinstance(image_value, str) else ""
            if image:
                try:
                    normalized_image = normalize_data_url(
                        image,
                        max_bytes=TAG_IMAGE_MAX_BYTES,
                        long_edge=TAG_LONG_EDGE,
                        code="invalid_tags",
                        subject="Tag image",
                    )
                except MediaValidationError as exc:
                    raise PersonaApiError(422, exc.code, exc.message) from exc
                row["image_url"] = normalized_image.data_url
                media_bytes += normalized_image.byte_size
        if media_bytes > MAX_TOTAL_MEDIA_BYTES:
            raise _media_too_large()
        normalized.append(row)
    return normalized


async def validate_persona_media(
    db: AsyncSession,
    user: User,
    avatar: PersonaAvatar | None,
    tags: Sequence[PersonaTag],
    *,
    enforce_flag: bool = True,
) -> tuple[dict[str, str] | None, list[dict[str, str]]]:
    normalized_avatar = await validate_persona_avatar(db, user, avatar, enforce_flag=enforce_flag)
    normalized_tags = await validate_persona_tags(db, user, tags, enforce_flag=enforce_flag)
    avatar_bytes = 0
    if normalized_avatar is not None:
        if isinstance(normalized_avatar.get("data_url"), str):
            avatar_bytes += media_byte_size(normalized_avatar, [])
        elif isinstance(normalized_avatar.get("asset_id"), str):
            asset = await persona_media_store.resolve_referenceable_asset(
                db, user, normalized_avatar["asset_id"], kind="avatar"
            )
            if asset is not None:
                avatar_bytes += int(asset.bytes)
    tag_bytes = 0
    for tag in normalized_tags:
        if isinstance(tag.get("image_url"), str):
            tag_bytes += media_byte_size(None, [tag])
        elif isinstance(tag.get("asset_id"), str):
            asset = await persona_media_store.resolve_referenceable_asset(
                db, user, tag["asset_id"], kind="tag"
            )
            if asset is not None:
                tag_bytes += int(asset.bytes)
    if avatar_bytes + tag_bytes > MAX_TOTAL_MEDIA_BYTES:
        raise _media_too_large()
    return normalized_avatar, normalized_tags


async def _identity_media_bytes(
    db: AsyncSession,
    avatar: Mapping[str, Any] | None,
    tags: Sequence[Mapping[str, Any]],
) -> int:
    total = media_byte_size(avatar, tags)
    asset_ids = persona_media_store.identity_asset_ids(avatar, tags)
    if not asset_ids:
        return total
    from app.models.persona_model import AIPersonaMediaAsset

    rows = (
        await db.execute(
            select(AIPersonaMediaAsset.asset_id, AIPersonaMediaAsset.bytes).where(
                AIPersonaMediaAsset.asset_id.in_(list(asset_ids))
            )
        )
    ).all()
    sizes: dict[str, int] = {}
    for asset_id, byte_size in rows:
        sizes.setdefault(asset_id, int(byte_size or 0))
    occurrences: list[str] = []
    if isinstance(avatar, Mapping) and isinstance(avatar.get("asset_id"), str):
        occurrences.append(avatar["asset_id"])
    for tag in tags or []:
        if isinstance(tag, Mapping) and isinstance(tag.get("asset_id"), str):
            occurrences.append(tag["asset_id"])
    for asset_id in occurrences:
        total += sizes.get(asset_id, 0)
    return total


def display_persona_media(
    identity: Mapping[str, Any], *, thumbnail: bool = False
) -> tuple[Any, list[Any]]:
    avatar = identity.get("avatar")
    if isinstance(avatar, Mapping) and isinstance(avatar.get("asset_id"), str):
        asset_id = avatar["asset_id"]
        if ASSET_ID_RE.fullmatch(asset_id):
            avatar = {"asset_id": asset_id, "url": media_url(asset_id, thumb=thumbnail)}
    tags: list[Any] = []
    for raw_tag in identity.get("tags") or []:
        if isinstance(raw_tag, Mapping) and isinstance(raw_tag.get("asset_id"), str):
            asset_id = raw_tag["asset_id"]
            if ASSET_ID_RE.fullmatch(asset_id):
                row: dict[str, Any] = {"label": raw_tag.get("label", "")}
                if raw_tag.get("icon"):
                    row["icon"] = raw_tag["icon"]
                row["asset_id"] = asset_id
                row["url"] = media_url(asset_id, thumb=thumbnail)
                tags.append(row)
                continue
        tags.append(raw_tag)
    return avatar, tags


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


def _locale_digest(row: Any) -> dict[str, Any]:
    source = getattr(row, "source", None) or "authored"
    return {
        "locale": row.locale,
        "name": row.name,
        "description": row.description,
        "language_notes": row.language_notes,
        "source": source,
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
    locales: Sequence[Any],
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
            (_locale_digest(row) for row in locales),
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
    locales: Sequence[Any],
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


async def _system_persona(
    db: AsyncSession, persona_id: uuid.UUID, *, for_update: bool = False
) -> AIPersona:
    persona = await _visible_persona(
        db, persona_id, user_id=None, admin=True, include_archived=True, include_deleted=True
    )
    if persona is None or persona.deleted_at is not None:
        raise PersonaApiError(404, "not_found", "Persona not found")
    if for_update:
        locked = (
            (
                await db.execute(
                    select(AIPersona)
                    .where(AIPersona.id == persona.id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            )
            .scalars()
            .first()
        )
        if locked is not None:
            return locked
    return persona


async def _draft_for_persona(
    db: AsyncSession, persona_id: uuid.UUID, *, lock: bool = False
) -> AIPersonaDraft | None:
    query = select(AIPersonaDraft).where(AIPersonaDraft.persona_id == persona_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return (await db.execute(query)).scalars().first()


async def _latest_version_for_admin(
    db: AsyncSession, persona: AIPersona
) -> AIPersonaVersion | None:
    draft = await _draft_for_persona(db, persona.id)
    if draft is not None and draft.version_id is not None:
        row = (
            (
                await db.execute(
                    select(AIPersonaVersion).where(
                        AIPersonaVersion.id == draft.version_id,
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
    unpublished = [row for row in rows if row.published_at is None]
    if unpublished:
        return unpublished[-1]
    return await _current_version(db, persona) or (rows[-1] if rows else None)


def _draft_identity(persona: AIPersona, draft: AIPersonaDraft | None) -> dict[str, Any]:
    if draft is not None:
        return {
            "name": draft.name,
            "description": draft.description,
            "icon": draft.icon,
            "accent": draft.accent,
            "avatar": draft.avatar,
            "tags": list(draft.tags or []),
        }
    return {
        "name": persona.name,
        "description": persona.description,
        "icon": persona.icon,
        "accent": persona.accent,
        "avatar": persona.avatar,
        "tags": list(persona.tags or []),
    }


def _identity_hash(identity: Mapping[str, Any]) -> str:
    return _hash_json(
        {
            "name": identity.get("name", ""),
            "description": identity.get("description", ""),
            "icon": identity.get("icon", "sparkles"),
            "accent": identity.get("accent", "neutral"),
            "avatar": identity.get("avatar"),
            "tags": identity.get("tags") or [],
        }
    )


def _identity_diff(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for key in ("name", "description", "icon", "accent"):
        if before.get(key) != after.get(key):
            rows.append({"key": key, "before": before.get(key), "after": after.get(key)})
    before_avatar = before.get("avatar")
    after_avatar = after.get("avatar")
    if before_avatar != after_avatar:
        rows.append(
            {
                "key": "avatar",
                "before": _avatar_digest(before_avatar),
                "after": _avatar_digest(after_avatar),
            }
        )
    before_tags = before.get("tags") or []
    after_tags = after.get("tags") or []
    if before_tags != after_tags:
        rows.append(
            {
                "key": "tags",
                "before": [_tag_digest(tag) for tag in before_tags],
                "after": [_tag_digest(tag) for tag in after_tags],
            }
        )
    return rows


def _avatar_digest(avatar: Any) -> dict[str, str] | None:
    if not isinstance(avatar, Mapping):
        return None
    asset_id = avatar.get("asset_id")
    if isinstance(asset_id, str):
        return {"sha256": asset_id}
    data_url = avatar.get("data_url")
    if not isinstance(data_url, str):
        return None
    return {"sha256": _hash_text(data_url)}


def _tag_digest(tag: Any) -> dict[str, Any]:
    if not isinstance(tag, Mapping):
        return {"label": ""}
    row: dict[str, Any] = {"label": tag.get("label")}
    if tag.get("icon"):
        row["icon"] = tag.get("icon")
    if tag.get("asset_id"):
        row["asset_id"] = tag.get("asset_id")
    elif tag.get("image_url"):
        row["image_sha256"] = _hash_text(str(tag.get("image_url")))
    return row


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
    rows = [row for row in await _versions(db, persona.id) if row.published_at is not None]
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


_SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$")


def _validate_requested_key(value: str) -> str:
    if not _SLUG_RE.fullmatch(value) or not 2 <= len(value) <= 64:
        raise PersonaApiError(422, "invalid_key", "Persona key must be a lowercase slug")
    return value


async def _key_taken(
    db: AsyncSession, candidate: str, *, scope: str, user_id: uuid.UUID | None
) -> bool:
    query = select(AIPersona.id).where(
        AIPersona.key == candidate,
        AIPersona.deleted_at.is_(None),
        AIPersona.scope == scope,
    )
    if scope == "user":
        query = query.where(AIPersona.user_id == user_id)
    return (await db.execute(query.limit(1))).scalars().first() is not None


async def _unique_key(
    db: AsyncSession,
    desired: str,
    *,
    scope: str,
    user_id: uuid.UUID | None,
    explicit: bool = False,
) -> str:
    if explicit:
        base = _validate_requested_key(desired)
        if not await _key_taken(db, base, scope=scope, user_id=user_id):
            return base
    else:
        base = slugify(desired)
    candidate = base
    index = 2
    while await _key_taken(db, candidate, scope=scope, user_id=user_id):
        suffix = f"-{index}"
        candidate = f"{base[: 64 - len(suffix)].rstrip('-')}{suffix}"
        index += 1
    return candidate


async def _name_taken(
    db: AsyncSession,
    normalized: str,
    *,
    scope: str,
    user_id: uuid.UUID | None,
    exclude_id: uuid.UUID | None = None,
) -> bool:
    if scope == "user":
        # Personal editors see system personas alongside their own rows, so a
        # user-scope name may not collide with either visible set.
        query = select(AIPersona.id).where(
            AIPersona.name_normalized == normalized,
            AIPersona.deleted_at.is_(None),
            or_(
                (AIPersona.scope == "user") & (AIPersona.user_id == user_id),
                (AIPersona.scope == "system") & (AIPersona.status == "published"),
            ),
        )
    else:
        query = select(AIPersona.id).where(
            AIPersona.name_normalized == normalized,
            AIPersona.deleted_at.is_(None),
            AIPersona.scope == scope,
        )
    if exclude_id is not None:
        query = query.where(AIPersona.id != exclude_id)
    return (await db.execute(query.limit(1))).scalars().first() is not None


async def _assert_name_available(
    db: AsyncSession,
    desired: str,
    *,
    scope: str,
    user_id: uuid.UUID | None,
    exclude_id: uuid.UUID | None = None,
) -> str:
    name = _validate_name(desired) or ""
    normalized = normalize_name(name)
    if await _name_taken(db, normalized, scope=scope, user_id=user_id, exclude_id=exclude_id):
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
    base = desired.strip()[:MAX_NAME_CHARS] or "Persona"
    candidate = base
    index = 2
    while True:
        normalized = normalize_name(candidate)
        if not await _name_taken(
            db, normalized, scope=scope, user_id=user_id, exclude_id=exclude_id
        ):
            return candidate
        suffix = f" {index}"
        candidate = f"{base[: MAX_NAME_CHARS - len(suffix)]}{suffix}"
        index += 1


async def _resolve_skills(
    db: AsyncSession,
    rows: Sequence[SkillDefaultIn],
    user_id: uuid.UUID,
    *,
    scope: str = "user",
) -> None:
    for row in rows:
        allowed_scope = (
            AISkillPack.scope == "system"
            if scope == "system"
            else or_(AISkillPack.scope == "system", AISkillPack.user_id == user_id)
        )
        pack_query = select(AISkillPack).where(
            AISkillPack.key == row.skill_key,
            AISkillPack.status == "published",
            allowed_scope,
        )
        if row.skill_version_id is not None:
            pack_query = pack_query.where(AISkillPack.id == row.skill_version_id)
        pack = (await db.execute(pack_query.limit(1))).scalars().first()
        if pack is None:
            raise PersonaApiError(
                422, "skill_unavailable", f"skill {row.skill_key!r} is not available"
            )


def _locale_text(locale: str, name: str, description: str, notes: str) -> str:
    return f"{locale}:{name}:{description}:{notes}"


def _locale_record_from_orm(row: AIPersonaLocale) -> LocaleRecord:
    return LocaleRecord(
        locale=row.locale,
        name=row.name,
        description=row.description,
        language_notes=row.language_notes,
        source=row.source,
        source_hash=row.source_hash,
        content_hash=row.content_hash,
        reviewed_by=row.reviewed_by,
        reviewed_at=row.reviewed_at,
        revision=row.revision,
    )


def _merge_locale_records(
    rows: Sequence[LocaleVariantIn], existing: Sequence[LocaleRecord]
) -> list[LocaleRecord]:
    existing_by_locale = {row.locale: row for row in existing}
    validated = _validate_locale_rows(rows)
    merged: list[LocaleRecord] = []
    for row in validated:
        prev = existing_by_locale.get(row.locale)
        content_same = bool(
            prev is not None
            and prev.name == row.name
            and prev.description == row.description
            and prev.language_notes == row.language_notes
        )
        requested_source = row.source
        if prev is not None and content_same and requested_source is None:
            source = prev.source
        else:
            source = requested_source or "authored"
        preserve = prev is not None and content_same and source == prev.source
        text = _locale_text(row.locale, row.name, row.description, row.language_notes)
        digest = _hash_text(text)
        prev_source_hash = prev.source_hash if prev is not None and preserve else None
        prev_content_hash = prev.content_hash if prev is not None and preserve else None
        merged.append(
            LocaleRecord(
                locale=row.locale,
                name=row.name,
                description=row.description,
                language_notes=row.language_notes,
                source=source,
                source_hash=prev_source_hash or digest,
                content_hash=prev_content_hash or digest,
                reviewed_by=prev.reviewed_by if preserve and prev is not None else None,
                reviewed_at=prev.reviewed_at if preserve and prev is not None else None,
                revision=1,
            )
        )
    return merged


def _records_from_orm(rows: Sequence[AIPersonaLocale]) -> list[LocaleRecord]:
    return [_locale_record_from_orm(row) for row in rows]


def _locale_record_from_input(row: LocaleVariantIn) -> LocaleRecord:
    return _merge_locale_records([row], [])[0]


def _records_from_input(rows: Sequence[LocaleVariantIn]) -> list[LocaleRecord]:
    return _merge_locale_records(rows, [])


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
    locales: Sequence[Any],
    published: bool,
    created_by: uuid.UUID | None,
) -> AIPersonaVersion:
    # The engine is server-assigned: every API write path (create/update/
    # duplicate/restore) stores `restricted`, regardless of a stored seed row
    # or request field. The renderer itself has no engine argument.
    template_engine = "restricted"
    locale_records = [
        row if isinstance(row, LocaleRecord) else _locale_record_from_input(row) for row in locales
    ]
    content_hash = _version_hash(
        default_locale=default_locale,
        prompt_template=prompt_template,
        template_engine=template_engine,
        response_language=response_language,
        language_notes=language_notes,
        generation_config=generation_config,
        tool_rules=tool_rules,
        skill_defaults=skill_defaults,
        locales=locale_records,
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
    for locale in locale_records:
        digest = _hash_text(
            _locale_text(locale.locale, locale.name, locale.description, locale.language_notes)
        )
        db.add(
            AIPersonaLocale(
                version_id=row.id,
                locale=locale.locale,
                revision=locale.revision or 1,
                name=locale.name,
                description=locale.description,
                language_notes=locale.language_notes,
                status="published" if published else "draft",
                source=locale.source,
                source_hash=locale.source_hash or digest,
                reviewed_by=locale.reviewed_by,
                reviewed_at=locale.reviewed_at,
                content_hash=locale.content_hash or digest,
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
    if len(language_notes) > MAX_LANGUAGE_NOTES_CHARS:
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


def _locales_from_orm(rows: Sequence[AIPersonaLocale]) -> list[LocaleRecord]:
    return _records_from_orm(rows)


async def create_persona(
    db: AsyncSession,
    user: User,
    payload: PersonaCreate,
    *,
    admin: bool = False,
) -> AIPersona:
    scope = "system" if admin else "user"
    owner_id = None if admin else user.id
    name = _validate_name(payload.name) or ""
    description = _validate_description(payload.description)
    icon = _validate_icon(payload.icon)
    accent = _validate_accent(payload.accent)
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
    await _resolve_skills(db, skills, user.id, scope=scope)
    locales = _records_from_input(payload.locales)
    avatar, tags = await validate_persona_media(db, user, payload.avatar, payload.tags)

    key = await _unique_key(
        db,
        payload.key if payload.key is not None else payload.name,
        scope=scope,
        user_id=owner_id,
        explicit=payload.key is not None,
    )
    name = await _assert_name_available(db, name, scope=scope, user_id=owner_id)
    persona = AIPersona(
        key=key,
        scope=scope,
        user_id=owner_id,
        name=name,
        name_normalized=normalize_name(name),
        description=description,
        icon=icon,
        accent=accent,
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
                persona=persona.id,
                scope="system",
                version=1,
                content_hash=version.content_hash,
                identity_hash=_identity_hash(_draft_identity(persona, None)),
            ),
        )
    await db.commit()
    await db.refresh(persona)
    return persona


async def _updated_identity(
    *,
    payload: PersonaUpdate,
    current_identity: Mapping[str, Any],
    db: AsyncSession,
    actor: User,
    scope: str,
    user_id: uuid.UUID | None,
    exclude_id: uuid.UUID,
) -> dict[str, Any]:
    identity = dict(current_identity)
    if "name" in payload.model_fields_set:
        candidate = _validate_name(payload.name)
        assert candidate is not None
        if normalize_name(candidate) != normalize_name(str(identity.get("name", ""))):
            candidate = await _assert_name_available(
                db, candidate, scope=scope, user_id=user_id, exclude_id=exclude_id
            )
        identity["name"] = candidate
    if payload.description is not None:
        identity["description"] = _validate_description(payload.description)
    if payload.icon is not None:
        identity["icon"] = _validate_icon(payload.icon)
    if payload.accent is not None:
        identity["accent"] = _validate_accent(payload.accent)
    avatar_set = "avatar" in payload.model_fields_set
    tags_set = "tags" in payload.model_fields_set
    avatar = (
        await validate_persona_avatar(db, actor, payload.avatar, enforce_flag=True)
        if avatar_set
        else identity.get("avatar")
    )
    tags = (
        (
            []
            if payload.tags is None
            else await validate_persona_tags(db, actor, payload.tags, enforce_flag=True)
        )
        if tags_set
        else list(identity.get("tags") or [])
    )
    avatar_payload = avatar if isinstance(avatar, Mapping) else None
    tag_payloads = [tag for tag in tags if isinstance(tag, Mapping)]
    if await _identity_media_bytes(db, avatar_payload, tag_payloads) > MAX_TOTAL_MEDIA_BYTES:
        raise _media_too_large()
    identity["avatar"] = avatar
    identity["tags"] = tags
    return identity


async def _delete_unpublished_version(db: AsyncSession, version_id: uuid.UUID) -> None:
    await db.execute(delete(AIPersonaLocale).where(AIPersonaLocale.version_id == version_id))
    await db.execute(delete(AIPersonaToolRule).where(AIPersonaToolRule.version_id == version_id))
    await db.execute(
        delete(AIPersonaSkillDefault).where(AIPersonaSkillDefault.version_id == version_id)
    )
    await db.execute(delete(AIPersonaVersion).where(AIPersonaVersion.id == version_id))


def _parse_expected_revision(expected_revision: int | None, payload: PersonaUpdate) -> int | None:
    if expected_revision is not None:
        return expected_revision
    return payload.expected_revision


async def _update_admin_draft(
    db: AsyncSession,
    admin: User,
    persona_id: uuid.UUID,
    payload: PersonaUpdate,
    *,
    expected_revision: int | None = None,
) -> AIPersona:
    persona = await _system_persona(db, persona_id, for_update=True)
    draft = await _draft_for_persona(db, persona.id, lock=True)
    current_revision = draft.revision if draft is not None else 0
    expected = _parse_expected_revision(expected_revision, payload)
    if expected is not None and expected != current_revision:
        raise PersonaApiError(
            409, "draft_conflict", "The draft changed; reload the persona and try again"
        )
    base_version = await _latest_version_for_admin(db, persona)
    tools, skills, locales_orm = (
        await _children(db, base_version.id) if base_version is not None else ([], [], [])
    )
    existing_locales = _records_from_orm(locales_orm)
    current_identity = _draft_identity(persona, draft)
    tool_rules = (
        list(payload.tool_rules) if payload.tool_rules is not None else _rules_from_orm(tools)
    )
    skill_rows = (
        _validate_skill_rows(payload.skill_defaults)
        if payload.skill_defaults is not None
        else _skills_from_orm(skills)
    )
    locale_records = (
        _merge_locale_records(payload.locales, existing_locales)
        if payload.locales is not None
        else existing_locales
    )
    prompt_template = (
        payload.prompt_template
        if payload.prompt_template is not None
        else (base_version.prompt_template if base_version is not None else "")
    )
    engine = _validate_template(prompt_template, payload.template_engine)
    default_locale = (
        payload.default_locale
        if payload.default_locale is not None
        else (base_version.default_locale if base_version is not None else "en")
    )
    response_language = (
        payload.response_language
        if payload.response_language is not None
        else (base_version.response_language if base_version is not None else "auto")
    )
    language_notes = (
        payload.language_notes
        if payload.language_notes is not None
        else (base_version.language_notes if base_version is not None else "")
    )
    generation = _validate_identity(
        default_locale=default_locale,
        response_language=response_language,
        language_notes=language_notes,
        generation_config=(
            payload.generation_config
            if payload.generation_config is not None
            else (base_version.generation_config if base_version is not None else {})
        ),
    )
    if tool_rules:
        try:
            validate_tool_rules(
                [{"tool_key": row.tool_key, "mode": row.mode} for row in tool_rules],
                granted=await _grants(db, admin.id),
            )
        except PersonaToolUnavailableError as exc:
            raise PersonaApiError(422, exc.code, str(exc), **exc.as_detail()) from exc
    await _resolve_skills(db, skill_rows, admin.id, scope="system")
    old_asset_ids = persona_media_store.identity_asset_ids(
        current_identity.get("avatar"), current_identity.get("tags")
    )
    identity = await _updated_identity(
        payload=payload,
        current_identity=current_identity,
        db=db,
        actor=admin,
        scope="system",
        user_id=None,
        exclude_id=persona.id,
    )
    if payload.copyable is not None:
        persona.copyable = payload.copyable
    persona.updated_by = admin.id

    old_draft_version: AIPersonaVersion | None = None
    if draft is not None and draft.version_id is not None:
        old_draft_version = (
            (
                await db.execute(
                    select(AIPersonaVersion).where(
                        AIPersonaVersion.id == draft.version_id,
                        AIPersonaVersion.persona_id == persona.id,
                        AIPersonaVersion.published_at.is_(None),
                    )
                )
            )
            .scalars()
            .first()
        )
    elif base_version is not None and base_version.published_at is None:
        old_draft_version = base_version
    if old_draft_version is not None:
        version_number = old_draft_version.version
        await _delete_unpublished_version(db, old_draft_version.id)
        await db.flush()
    else:
        all_versions = await _versions(db, persona.id)
        version_number = (all_versions[-1].version if all_versions else 0) + 1

    version = await _create_version(
        db,
        persona,
        version=version_number,
        default_locale=default_locale,
        prompt_template=prompt_template,
        template_engine=engine,
        response_language=response_language,
        language_notes=language_notes,
        generation_config=generation,
        tool_rules=tool_rules,
        skill_defaults=skill_rows,
        locales=locale_records,
        published=False,
        created_by=admin.id,
    )
    if draft is None:
        draft = AIPersonaDraft(
            persona_id=persona.id,
            revision=1,
            name=identity["name"],
            name_normalized=normalize_name(identity["name"]),
            description=identity["description"],
            icon=identity["icon"],
            accent=identity["accent"],
            avatar=identity["avatar"],
            tags=identity["tags"],
            version_id=version.id,
            updated_by=admin.id,
        )
        db.add(draft)
    else:
        draft.revision = draft.revision + 1
        draft.name = identity["name"]
        draft.name_normalized = normalize_name(identity["name"])
        draft.description = identity["description"]
        draft.icon = identity["icon"]
        draft.accent = identity["accent"]
        draft.avatar = identity["avatar"]
        draft.tags = identity["tags"]
        draft.version_id = version.id
        draft.updated_by = admin.id
    await db.flush()
    await persona_media_store.reclaim_unreferenced_assets(db, old_asset_ids, owner_user_id=admin.id)
    await admin_audit.emit(
        db,
        actor=admin.id,
        action="persona.update",
        resource_ref=admin_audit.resource(
            persona=persona.id,
            scope="system",
            version=version_number,
            content_hash=version.content_hash,
            identity_hash=_identity_hash(identity),
            revision=draft.revision,
        ),
    )
    await db.commit()
    await db.refresh(persona)
    await db.refresh(draft)
    object.__setattr__(persona, "_draft_view", draft)
    return persona


async def update_persona(
    db: AsyncSession,
    user: User,
    persona_id: uuid.UUID,
    payload: PersonaUpdate,
    *,
    admin: bool = False,
    expected_revision: int | None = None,
) -> AIPersona:
    if admin:
        return await _update_admin_draft(
            db, user, persona_id, payload, expected_revision=expected_revision
        )
    persona = await _owned_persona(db, persona_id, user)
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
    existing_locales = _records_from_orm(locales)
    locale_records = (
        _merge_locale_records(payload.locales, existing_locales)
        if payload.locales is not None
        else existing_locales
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
    await _resolve_skills(db, skill_rows, user.id, scope="user")
    current_identity = _draft_identity(persona, None)
    old_asset_ids = persona_media_store.identity_asset_ids(
        current_identity.get("avatar"), current_identity.get("tags")
    )
    identity = await _updated_identity(
        payload=payload,
        current_identity=current_identity,
        db=db,
        actor=user,
        scope="user",
        user_id=user.id,
        exclude_id=persona.id,
    )

    persona.name = identity["name"]
    persona.name_normalized = normalize_name(identity["name"])
    persona.description = identity["description"]
    persona.icon = identity["icon"]
    persona.accent = identity["accent"]
    persona.avatar = identity["avatar"]
    persona.tags = identity["tags"]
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
        locales=locale_records,
        published=True,
        created_by=user.id,
    )
    persona.current_version_id = version.id
    await db.flush()
    await persona_media_store.reclaim_unreferenced_assets(db, old_asset_ids, owner_user_id=user.id)
    await db.commit()
    await db.refresh(persona)
    return persona


async def delete_persona(db: AsyncSession, user: User, persona_id: uuid.UUID) -> None:
    persona = await _owned_persona(db, persona_id, user)
    if persona.scope != "user":
        raise PersonaApiError(403, "forbidden", "System personas are archived by an admin")
    old_asset_ids = persona_media_store.identity_asset_ids(persona.avatar, persona.tags)
    await db.execute(delete(AIPersonaDefault).where(AIPersonaDefault.persona_id == persona.id))
    persona.avatar = None
    persona.tags = []
    persona.status = "archived"
    persona.deleted_at = utcnow()
    persona.updated_by = user.id
    await db.flush()
    await persona_media_store.reclaim_unreferenced_assets(db, old_asset_ids, owner_user_id=user.id)
    await db.commit()


async def duplicate_persona(
    db: AsyncSession,
    user: User,
    persona_id: uuid.UUID,
    *,
    name: str | None = None,
    admin: bool = False,
) -> AIPersona:
    source: AIPersona | None
    if admin:
        source = await _system_persona(db, persona_id)
        if source.deleted_at is not None:
            raise PersonaApiError(404, "not_found", "Persona not found")
        scope = "system"
        owner_id = None
    else:
        source = await _visible_persona(
            db, persona_id, user_id=user.id, include_archived=False, include_deleted=False
        )
        if source is None:
            raise PersonaApiError(404, "not_found", "Persona not found")
        scope = "user"
        owner_id = user.id
    if source is None:
        raise PersonaApiError(404, "not_found", "Persona not found")
    if not source.copyable:
        raise PersonaApiError(403, "not_copyable", "This persona cannot be duplicated")
    if admin and await _draft_for_persona(db, source.id) is not None:
        raise PersonaApiError(
            409,
            "draft_pending",
            "Publish or discard the draft before duplicating this persona",
        )
    source_version = await _current_version(db, source)
    if source_version is None:
        raise PersonaApiError(409, "persona_unavailable", "This persona has no content")
    tools, skills, locales = await _children(db, source_version.id)
    rows = _registry_rows()
    grants = await _grants(db, user.id)
    kept: list[ToolRuleIn] = []
    dropped: list[str] = []
    for rule in _rules_from_orm(tools):
        if admin:
            kept.append(rule)
            continue
        state = _tool_state(rule.tool_key, rows=rows, grants=grants)
        if state["available"] and state["entitled"]:
            kept.append(rule)
        else:
            dropped.append(rule.tool_key)
    keep_skills = _skills_from_orm(skills)
    if name is not None:
        new_name = _validate_name(name) or ""
        _assert = await _assert_name_available(db, new_name, scope=scope, user_id=owner_id)
        new_name = _assert
    else:
        new_name = await _unique_name(db, f"Copy of {source.name}", scope=scope, user_id=owner_id)
    engine = _validate_template(source_version.prompt_template, source_version.template_engine)
    generation = _validate_identity(
        default_locale=source_version.default_locale,
        response_language=source_version.response_language,
        language_notes=source_version.language_notes,
        generation_config=source_version.generation_config or {},
    )
    if not admin:
        try:
            if kept:
                validate_tool_rules(
                    [{"tool_key": row.tool_key, "mode": row.mode} for row in kept],
                    granted=grants,
                )
        except PersonaToolUnavailableError as exc:
            raise PersonaApiError(422, exc.code, str(exc), **exc.as_detail()) from exc
    await _resolve_skills(db, keep_skills, user.id, scope=scope)
    avatar, tags = await validate_persona_media(
        db,
        user,
        PersonaAvatar.model_validate(source.avatar) if source.avatar else None,
        [PersonaTag.model_validate(row) for row in (source.tags or [])],
        enforce_flag=False,
    )
    key = await _unique_key(db, new_name, scope=scope, user_id=owner_id)
    persona = AIPersona(
        key=key,
        scope=scope,
        user_id=owner_id,
        name=new_name,
        name_normalized=normalize_name(new_name),
        description=source.description,
        icon=_validate_icon(source.icon),
        accent=_validate_accent(source.accent),
        avatar=avatar,
        tags=tags,
        status="published",
        copyable=source.copyable,
        forked_from_id=source.id,
        created_by=user.id,
        updated_by=user.id,
    )
    db.add(persona)
    await db.flush()
    version = await _create_version(
        db,
        persona,
        version=1,
        default_locale=source_version.default_locale,
        prompt_template=source_version.prompt_template,
        template_engine=engine,
        response_language=source_version.response_language,
        language_notes=source_version.language_notes,
        generation_config=generation,
        tool_rules=kept,
        skill_defaults=keep_skills,
        locales=_records_from_orm(locales),
        published=True,
        created_by=user.id,
    )
    persona.current_version_id = version.id
    if admin:
        await admin_audit.emit(
            db,
            actor=user.id,
            action="persona.duplicate",
            resource_ref=admin_audit.resource(
                persona=persona.id,
                scope="system",
                forked_from=source.id,
                version=1,
                content_hash=version.content_hash,
                identity_hash=_identity_hash(_draft_identity(persona, None)),
            ),
        )
    await db.commit()
    await db.refresh(persona)
    if dropped:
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
    draft: AIPersonaDraft | None = None
    if admin:
        draft = await _draft_for_persona(db, persona.id)
        if draft is not None:
            object.__setattr__(persona, "_draft_view", draft)
        current = await _latest_version_for_admin(db, persona)
    else:
        current = await _current_version(db, persona)
        if persona.user_id != user.id:
            # A visible system/built-in row never exposes another author's draft
            # versions to a non-owner; only published content (or the published
            # current pointer) is serialized.
            versions = [row for row in versions if row.published_at is not None]
            if current is not None and current.published_at is None:
                current = None
        else:
            versions = [row for row in versions if row.published_at is not None]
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
        draft=draft,
        draft_revision=draft.revision if draft is not None else None,
    )


async def list_personas(
    db: AsyncSession,
    user: User,
    *,
    admin: bool = False,
    status: str | None = None,
    limit: int | None = None,
    offset: int = 0,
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
    query = query.order_by(AIPersona.name_normalized, AIPersona.id)
    if offset:
        query = query.offset(max(0, offset))
    if limit is not None:
        query = query.limit(max(0, min(limit, MAX_LIST_LIMIT)))
    rows = list((await db.execute(query)).scalars().all())
    if admin and rows:
        ids = [row.id for row in rows]
        drafts = list(
            (await db.execute(select(AIPersonaDraft).where(AIPersonaDraft.persona_id.in_(ids))))
            .scalars()
            .all()
        )
        by_persona = {draft.persona_id: draft for draft in drafts}
        for row in rows:
            draft = by_persona.get(row.id)
            if draft is not None:
                object.__setattr__(row, "_draft_view", draft)
    return rows


def enforce_list_media_budget(rows: Sequence[AIPersona], *, admin: bool = False) -> None:
    """Bound aggregate media in one list response (in-place display hints)."""
    total = 0
    for row in rows:
        identity = effective_identity(row)
        avatar = identity.get("avatar")
        tags = list(identity.get("tags") or [])
        size = media_byte_size(avatar, tags)
        if total + size <= MAX_LIST_MEDIA_BYTES:
            total += size
            continue
        stripped_tags = []
        for tag in tags:
            if isinstance(tag, Mapping):
                stripped_tags.append({k: v for k, v in tag.items() if k != "image_url"})
            else:
                stripped_tags.append(tag)
        object.__setattr__(
            row,
            "_media_budget_fields",
            {
                "avatar": None,
                "tags": stripped_tags,
            },
        )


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
    if admin:
        return await _replace_children_admin(
            db,
            user,
            persona_id,
            tool_rules=tool_rules,
            skill_defaults=skill_defaults,
            locales=locales,
        )
    persona = await _owned_persona(db, persona_id, user)
    current = await _current_version(db, persona)
    if current is None:
        raise PersonaApiError(409, "persona_unavailable", "Persona has no current version")
    old_tools, old_skills, old_locales = await _children(db, current.id)
    final_tools = tool_rules if tool_rules is not None else _rules_from_orm(old_tools)
    final_skills = skill_defaults if skill_defaults is not None else _skills_from_orm(old_skills)
    existing_locales = _records_from_orm(old_locales)
    final_locales = (
        _merge_locale_records(locales, existing_locales)
        if locales is not None
        else existing_locales
    )
    if final_tools:
        try:
            validate_tool_rules(
                [{"tool_key": row.tool_key, "mode": row.mode} for row in final_tools],
                granted=await _grants(db, user.id),
            )
        except PersonaToolUnavailableError as exc:
            raise PersonaApiError(422, exc.code, str(exc), **exc.as_detail()) from exc
    await _resolve_skills(db, final_skills, user.id, scope="user")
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
        published=True,
        created_by=user.id,
    )
    persona.current_version_id = version.id
    persona.updated_by = user.id
    await db.commit()
    return await get_detail(db, user, persona.id, admin=admin)


async def _replace_children_admin(
    db: AsyncSession,
    admin: User,
    persona_id: uuid.UUID,
    *,
    tool_rules: list[ToolRuleIn] | None = None,
    skill_defaults: list[SkillDefaultIn] | None = None,
    locales: list[LocaleVariantIn] | None = None,
) -> PersonaDetailData:
    persona = await _system_persona(db, persona_id, for_update=True)
    draft = await _draft_for_persona(db, persona.id, lock=True)
    base_version = await _latest_version_for_admin(db, persona)
    if base_version is None:
        raise PersonaApiError(409, "persona_unavailable", "Persona has no current version")
    old_tools, old_skills, old_locales = await _children(db, base_version.id)
    final_tools = tool_rules if tool_rules is not None else _rules_from_orm(old_tools)
    final_skills = skill_defaults if skill_defaults is not None else _skills_from_orm(old_skills)
    existing_locales = _records_from_orm(old_locales)
    final_locales = (
        _merge_locale_records(locales, existing_locales)
        if locales is not None
        else existing_locales
    )
    if final_tools:
        try:
            validate_tool_rules(
                [{"tool_key": row.tool_key, "mode": row.mode} for row in final_tools],
                granted=await _grants(db, admin.id),
            )
        except PersonaToolUnavailableError as exc:
            raise PersonaApiError(422, exc.code, str(exc), **exc.as_detail()) from exc
    await _resolve_skills(db, final_skills, admin.id, scope="system")
    version_number = (
        base_version.version
        if base_version.published_at is None
        else (max((row.version for row in await _versions(db, persona.id)), default=0) + 1)
    )
    if base_version.published_at is None:
        await _delete_unpublished_version(db, base_version.id)
        await db.flush()
    version = await _create_version(
        db,
        persona,
        version=version_number,
        default_locale=base_version.default_locale,
        prompt_template=base_version.prompt_template,
        template_engine=base_version.template_engine,
        response_language=base_version.response_language,
        language_notes=base_version.language_notes,
        generation_config=base_version.generation_config or {},
        tool_rules=final_tools,
        skill_defaults=final_skills,
        locales=final_locales,
        published=False,
        created_by=admin.id,
    )
    identity = _draft_identity(persona, draft)
    if draft is None:
        draft = AIPersonaDraft(
            persona_id=persona.id,
            revision=1,
            name=identity["name"],
            name_normalized=normalize_name(identity["name"]),
            description=identity["description"],
            icon=identity["icon"],
            accent=identity["accent"],
            avatar=identity["avatar"],
            tags=identity["tags"],
            version_id=version.id,
            updated_by=admin.id,
        )
        db.add(draft)
    else:
        draft.revision = draft.revision + 1
        draft.version_id = version.id
        draft.updated_by = admin.id
    persona.updated_by = admin.id
    await db.flush()
    await admin_audit.emit(
        db,
        actor=admin.id,
        action="persona.update",
        resource_ref=admin_audit.resource(
            persona=persona.id,
            scope="system",
            version=version_number,
            content_hash=version.content_hash,
            identity_hash=_identity_hash(identity),
            revision=draft.revision,
        ),
    )
    await db.commit()
    return await get_detail(db, admin, persona.id, admin=True)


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
        else await _latest_version_for_admin(db, persona)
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
        from app.ai.personas.localize import localize_availability

        availability = await localize_availability(db, user.id)
        return {
            "enabled": False,
            "personas": [],
            "default": None,
            "pinned": None,
            "tool_catalog": [],
            "unavailable_tools": [],
            "localize_available": availability.available,
            "localize_disabled_reason": availability.disabled_reason,
        }
    personas = await list_personas(db, user)
    default_data = await get_user_default(db, user)
    default_row = default_data if default_data.get("persona_id") else None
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
    from app.ai.personas.localize import localize_availability

    availability = await localize_availability(db, user.id)
    return {
        "enabled": True,
        "personas": personas,
        "default": default_row,
        "pinned": pinned,
        "tool_catalog": catalog,
        "unavailable_tools": unavailable,
        "localize_available": availability.available,
        "localize_disabled_reason": availability.disabled_reason,
    }


async def ensure_localize_persona_visible(
    db: AsyncSession, user: User, persona_id: uuid.UUID, *, admin: bool = False
) -> None:
    """404 unless the caller may reference the persona on a localize call."""
    if admin:
        await _system_persona(db, persona_id)
        return
    persona = await _visible_persona(
        db, persona_id, user_id=user.id, include_archived=True, include_deleted=False
    )
    if persona is None:
        raise PersonaApiError(404, "not_found", "Persona not found")


async def get_user_default(db: AsyncSession, user: User) -> dict[str, Any]:
    persona, scope = await resolve_default_persona(db, user_id=user.id)
    if persona is None:
        return {"persona_id": None, "scope": None, "locked": False}
    locked = False
    if scope == "system":
        system_row = (
            (await db.execute(select(AIPersonaDefault).where(AIPersonaDefault.scope == "system")))
            .scalars()
            .first()
        )
        locked = bool(
            system_row is not None and system_row.locked and system_row.persona_id == persona.id
        )
    return {
        "persona_id": persona.id,
        "scope": scope or persona.scope,
        "locked": locked,
    }


async def set_user_default(db: AsyncSession, user: User, persona_id: uuid.UUID) -> dict[str, Any]:
    system_row = (
        (await db.execute(select(AIPersonaDefault).where(AIPersonaDefault.scope == "system")))
        .scalars()
        .first()
    )
    if system_row is not None and system_row.locked:
        persona = await _visible_persona(
            db, system_row.persona_id, user_id=user.id, include_archived=False
        )
        if persona is not None:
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
    persona, scope = await resolve_default_persona(db, user_id=None)
    if persona is None:
        return {"persona_id": None, "scope": "system", "locked": False}
    row = (
        (await db.execute(select(AIPersonaDefault).where(AIPersonaDefault.scope == "system")))
        .scalars()
        .first()
    )
    locked = bool(row is not None and row.locked and row.persona_id == persona.id)
    return {
        "persona_id": persona.id,
        "scope": "system" if persona.scope == "system" else (scope or "system"),
        "locked": locked,
    }


async def set_system_default(
    db: AsyncSession, admin: User, persona_id: uuid.UUID
) -> dict[str, Any]:
    persona = await _system_persona(db, persona_id)
    if persona.status == "archived":
        raise PersonaApiError(409, "persona_unavailable", "Archived personas cannot be the default")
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
        if not locked:
            raise PersonaApiError(409, "default_unset", "Set a system default before locking it")
        persona, _scope = await resolve_default_persona(db, user_id=None)
        if persona is None:
            raise PersonaApiError(409, "default_unset", "Set a system default before locking it")
        row = AIPersonaDefault(
            scope="system",
            user_id=None,
            persona_id=persona.id,
            locked=True,
            created_by=admin.id,
        )
        db.add(row)
    else:
        row.locked = locked
    await admin_audit.emit(
        db,
        actor=admin.id,
        action="persona.default.lock",
        resource_ref=admin_audit.resource(persona=row.persona_id, scope="system", locked=locked),
    )
    await db.commit()
    return {"persona_id": row.persona_id, "scope": "system", "locked": locked}


async def _diff_context(
    db: AsyncSession,
    persona: AIPersona,
    target: AIPersonaVersion,
    *,
    against: int | None = None,
    draft: AIPersonaDraft | None = None,
) -> tuple[AIPersonaVersion | None, dict[str, Any] | None, dict[str, Any]]:
    published_identity = _draft_identity(persona, None)
    target_is_draft = bool(
        (draft is not None and draft.version_id == target.id) or target.published_at is None
    )
    base: AIPersonaVersion | None = None
    if against is not None:
        base = await _version_by_number(db, persona, against)
    elif target_is_draft:
        current = await _current_version(db, persona)
        base = current if current is not None and current.id != target.id else None
    else:
        rows = await _versions(db, persona.id)
        base = next(
            (
                row
                for row in reversed(rows)
                if row.version < target.version and row.published_at is not None
            ),
            None,
        )
    if draft is not None and draft.version_id == target.id:
        target_identity = _draft_identity(persona, draft)
    else:
        target_identity = published_identity
    base_identity = published_identity if base is not None else None
    return base, base_identity, target_identity


async def publish_persona(
    db: AsyncSession,
    admin: User,
    persona_id: uuid.UUID,
    *,
    change_note: str,
    confirm_diff_hash: str,
    expected_revision: int | None = None,
) -> AIPersona:
    persona = await _system_persona(db, persona_id, for_update=True)
    draft = await _draft_for_persona(db, persona.id, lock=True)
    versions = await _versions(db, persona.id)
    if not versions:
        raise PersonaApiError(409, "persona_unavailable", "Persona has no version to publish")
    target = await _latest_version_for_admin(db, persona)
    if target is None:
        raise PersonaApiError(409, "persona_unavailable", "Persona has no version to publish")
    if expected_revision is not None:
        current_revision = draft.revision if draft is not None else 0
        if expected_revision != current_revision:
            raise PersonaApiError(
                409, "diff_changed", "The draft changed; review the diff and publish again"
            )
    base, base_identity, target_identity = await _diff_context(db, persona, target, draft=draft)
    diff = await _diff_versions(
        db,
        base,
        target,
        base_identity=base_identity,
        target_identity=target_identity,
    )
    if diff["diff_hash"] != confirm_diff_hash:
        raise PersonaApiError(
            409, "diff_changed", "The version changed; review the diff and publish again"
        )
    pending = draft is not None or target.published_at is None
    if not pending:
        return persona
    old_asset_ids = persona_media_store.identity_asset_ids(persona.avatar, persona.tags)
    if draft is not None:
        old_asset_ids |= persona_media_store.identity_asset_ids(draft.avatar, draft.tags)
    if draft is not None:
        _assert_name = await _assert_name_available(
            db,
            draft.name,
            scope="system",
            user_id=None,
            exclude_id=persona.id,
        )
        persona.name = _assert_name
        persona.name_normalized = normalize_name(_assert_name)
        persona.description = draft.description
        persona.icon = _validate_icon(draft.icon)
        persona.accent = _validate_accent(draft.accent)
        persona.avatar = draft.avatar
        persona.tags = list(draft.tags or [])
    if target.published_at is None:
        target.published_at = utcnow()
    locale_rows = list(
        (await db.execute(select(AIPersonaLocale).where(AIPersonaLocale.version_id == target.id)))
        .scalars()
        .all()
    )
    for locale in locale_rows:
        locale.status = "published"
    persona.current_version_id = target.id
    persona.updated_by = admin.id
    if persona.status != "published":
        persona.status = "published"
    identity = _draft_identity(persona, None)
    if draft is not None:
        await db.delete(draft)
    await db.flush()
    await persona_media_store.reclaim_unreferenced_assets(db, old_asset_ids, owner_user_id=admin.id)
    await admin_audit.emit(
        db,
        actor=admin.id,
        action="persona.publish",
        resource_ref=admin_audit.resource(
            persona=persona.id,
            scope="system",
            version=target.version,
            content_hash=target.content_hash,
            identity_hash=_identity_hash(identity),
            changed=change_note,
        ),
    )
    await db.commit()
    await db.refresh(persona)
    return persona


async def discard_draft(db: AsyncSession, admin: User, persona_id: uuid.UUID) -> AIPersona:
    persona = await _system_persona(db, persona_id, for_update=True)
    draft = await _draft_for_persona(db, persona.id, lock=True)
    if draft is not None:
        draft_version_id = draft.version_id
        draft_asset_ids = persona_media_store.identity_asset_ids(draft.avatar, draft.tags)
        await db.delete(draft)
        await db.flush()
        if draft_version_id is not None and draft_version_id != persona.current_version_id:
            draft_version = (
                (
                    await db.execute(
                        select(AIPersonaVersion).where(
                            AIPersonaVersion.id == draft_version_id,
                            AIPersonaVersion.persona_id == persona.id,
                            AIPersonaVersion.published_at.is_(None),
                        )
                    )
                )
                .scalars()
                .first()
            )
            if draft_version is not None:
                await _delete_unpublished_version(db, draft_version.id)
                await db.flush()
        await persona_media_store.reclaim_unreferenced_assets(
            db, draft_asset_ids, owner_user_id=admin.id
        )
        await admin_audit.emit(
            db,
            actor=admin.id,
            action="persona.draft.discard",
            resource_ref=admin_audit.resource(persona=persona.id, scope="system"),
        )
        await db.commit()
        await db.refresh(persona)
    return persona


async def archive_persona(db: AsyncSession, admin: User, persona_id: uuid.UUID) -> AIPersona:
    persona = await _system_persona(db, persona_id, for_update=True)
    default_row = (
        (await db.execute(select(AIPersonaDefault).where(AIPersonaDefault.scope == "system")))
        .scalars()
        .first()
    )
    if default_row is not None and default_row.persona_id == persona.id and default_row.locked:
        raise PersonaApiError(
            409, "default_locked", "Unlock or reassign the locked default before archiving it"
        )
    await db.execute(delete(AIPersonaDefault).where(AIPersonaDefault.persona_id == persona.id))
    old_asset_ids = persona_media_store.identity_asset_ids(persona.avatar, persona.tags)
    draft = await _draft_for_persona(db, persona.id, lock=True)
    if draft is not None:
        draft_version_id = draft.version_id
        old_asset_ids |= persona_media_store.identity_asset_ids(draft.avatar, draft.tags)
        await db.delete(draft)
        await db.flush()
        if draft_version_id is not None and draft_version_id != persona.current_version_id:
            draft_version = (
                (
                    await db.execute(
                        select(AIPersonaVersion).where(
                            AIPersonaVersion.id == draft_version_id,
                            AIPersonaVersion.persona_id == persona.id,
                            AIPersonaVersion.published_at.is_(None),
                        )
                    )
                )
                .scalars()
                .first()
            )
            if draft_version is not None:
                await _delete_unpublished_version(db, draft_version.id)
    persona.avatar = None
    persona.tags = []
    persona.status = "archived"
    persona.updated_by = admin.id
    await db.flush()
    await persona_media_store.reclaim_unreferenced_assets(db, old_asset_ids, owner_user_id=admin.id)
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
    draft = await _draft_for_persona(db, persona.id)
    base, base_identity, target_identity = await _diff_context(
        db, persona, target, against=against, draft=draft
    )
    return await _diff_versions(
        db,
        base,
        target,
        base_identity=base_identity,
        target_identity=target_identity,
    )


async def diff_versions_user(
    db: AsyncSession,
    user: User,
    persona_id: uuid.UUID,
    version: int,
    *,
    against: int | None = None,
) -> dict[str, Any]:
    persona = await _visible_persona(
        db, persona_id, user_id=user.id, include_archived=True, include_deleted=False
    )
    if persona is None:
        raise PersonaApiError(404, "not_found", "Persona not found")
    target = await _version_by_number(db, persona, version)
    if persona.user_id != user.id and target.published_at is None:
        raise PersonaApiError(404, "not_found", "Persona version not found")
    base: AIPersonaVersion | None
    if against is not None:
        base = await _version_by_number(db, persona, against)
        if persona.user_id != user.id and base.published_at is None:
            raise PersonaApiError(404, "not_found", "Persona version not found")
    else:
        rows = [
            row
            for row in await _versions(db, persona.id)
            if row.published_at is not None or persona.user_id == user.id
        ]
        base = next((row for row in reversed(rows) if row.version < target.version), None)
    identity = _draft_identity(persona, None)
    return await _diff_versions(
        db,
        base,
        target,
        base_identity=identity if base is not None else None,
        target_identity=identity,
    )


async def restore_version(
    db: AsyncSession,
    admin: User,
    persona_id: uuid.UUID,
    version: int,
) -> AIPersonaVersion:
    persona = await _system_persona(db, persona_id, for_update=True)
    source = await _version_by_number(db, persona, version)
    # Restore is a write path: run the authoring guard on the copied template
    # (a legacy/seed row can never reintroduce an unsupported engine).
    _validate_template(source.prompt_template, source.template_engine)
    tools, skills, locales = await _children(db, source.id)
    rows = await _versions(db, persona.id)
    next_version = (rows[-1].version if rows else 0) + 1
    draft = await _draft_for_persona(db, persona.id, lock=True)
    draft_asset_ids: set[str] = set()
    if draft is not None:
        draft_version_id = draft.version_id
        draft_asset_ids = persona_media_store.identity_asset_ids(draft.avatar, draft.tags)
        await db.delete(draft)
        await db.flush()
        if draft_version_id is not None and draft_version_id != persona.current_version_id:
            draft_version = (
                (
                    await db.execute(
                        select(AIPersonaVersion).where(
                            AIPersonaVersion.id == draft_version_id,
                            AIPersonaVersion.persona_id == persona.id,
                            AIPersonaVersion.published_at.is_(None),
                        )
                    )
                )
                .scalars()
                .first()
            )
            if draft_version is not None:
                await _delete_unpublished_version(db, draft_version.id)
                await db.flush()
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
        published=True,
        created_by=admin.id,
    )
    # Version-only restore rule: identity/media stay at their current published
    # values; the restored version supplies content, tool/skill and locale rows.
    persona.current_version_id = restored.id
    persona.status = "published"
    persona.updated_by = admin.id
    await db.flush()
    await persona_media_store.reclaim_unreferenced_assets(
        db, draft_asset_ids, owner_user_id=admin.id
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
            content_hash=restored.content_hash,
        ),
    )
    await db.commit()
    return restored


async def review_locale(
    db: AsyncSession,
    admin: User,
    persona_id: uuid.UUID,
    locale: str,
    *,
    reviewed: bool = True,
) -> AIPersonaLocale:
    persona = await _system_persona(db, persona_id, for_update=True)
    draft = await _draft_for_persona(db, persona.id, lock=True)
    base_version = await _latest_version_for_admin(db, persona)
    if base_version is None:
        raise PersonaApiError(409, "persona_unavailable", "Persona has no version")
    tools, skills, locales = await _children(db, base_version.id)
    records = _records_from_orm(locales)
    if not any(row.locale == locale for row in records):
        raise PersonaApiError(404, "not_found", "Locale variant not found")
    updated_records: list[LocaleRecord] = []
    for row in records:
        if row.locale == locale:
            updated_records.append(
                LocaleRecord(
                    locale=row.locale,
                    name=row.name,
                    description=row.description,
                    language_notes=row.language_notes,
                    source=row.source,
                    source_hash=row.source_hash,
                    content_hash=row.content_hash,
                    reviewed_by=admin.id if reviewed else None,
                    reviewed_at=utcnow() if reviewed else None,
                    revision=row.revision,
                )
            )
        else:
            updated_records.append(row)
    needs_new_version = (
        base_version.published_at is not None
        or draft is None
        or draft.version_id != base_version.id
    )
    if needs_new_version:
        if base_version.published_at is None:
            version_number = base_version.version
            await _delete_unpublished_version(db, base_version.id)
            await db.flush()
        else:
            all_versions = await _versions(db, persona.id)
            version_number = (all_versions[-1].version if all_versions else 0) + 1
        version = await _create_version(
            db,
            persona,
            version=version_number,
            default_locale=base_version.default_locale,
            prompt_template=base_version.prompt_template,
            template_engine=base_version.template_engine,
            response_language=base_version.response_language,
            language_notes=base_version.language_notes,
            generation_config=base_version.generation_config or {},
            tool_rules=_rules_from_orm(tools),
            skill_defaults=_skills_from_orm(skills),
            locales=updated_records,
            published=False,
            created_by=admin.id,
        )
        identity = _draft_identity(persona, draft)
        if draft is None:
            draft = AIPersonaDraft(
                persona_id=persona.id,
                revision=1,
                name=identity["name"],
                name_normalized=normalize_name(identity["name"]),
                description=identity["description"],
                icon=identity["icon"],
                accent=identity["accent"],
                avatar=identity["avatar"],
                tags=identity["tags"],
                version_id=version.id,
                updated_by=admin.id,
            )
            db.add(draft)
        else:
            draft.revision = draft.revision + 1
            draft.version_id = version.id
            draft.updated_by = admin.id
    else:
        for locale_row in locales:
            if locale_row.locale == locale:
                locale_row.reviewed_by = admin.id if reviewed else None
                locale_row.reviewed_at = utcnow() if reviewed else None
        if draft is not None:
            draft.revision = draft.revision + 1
            draft.updated_by = admin.id
    await db.flush()
    target_version = await _latest_version_for_admin(db, persona)
    if target_version is None:  # pragma: no cover - created above
        raise PersonaApiError(404, "not_found", "Locale variant not found")
    reviewed_row = (
        (
            await db.execute(
                select(AIPersonaLocale).where(
                    AIPersonaLocale.version_id == target_version.id,
                    AIPersonaLocale.locale == locale,
                )
            )
        )
        .scalars()
        .first()
    )
    if reviewed_row is None:  # pragma: no cover - created above
        raise PersonaApiError(404, "not_found", "Locale variant not found")
    await admin_audit.emit(
        db,
        actor=admin.id,
        action="persona.locale.review" if reviewed else "persona.locale.unreview",
        resource_ref=admin_audit.resource(
            persona=persona.id,
            scope="system",
            locale=locale,
            reviewed=reviewed,
        ),
    )
    await db.commit()
    await db.refresh(reviewed_row)
    return reviewed_row


def _locale_diff(
    base_locales: Sequence[AIPersonaLocale], target_locales: Sequence[AIPersonaLocale]
) -> list[dict[str, Any]]:
    def _map(rows: Sequence[AIPersonaLocale]) -> dict[str, dict[str, Any]]:
        result: dict[str, dict[str, Any]] = {}
        for row in rows:
            result[row.locale] = {
                "name": row.name,
                "description": row.description,
                "language_notes": row.language_notes,
                "source": row.source,
                "source_hash": row.source_hash,
                "reviewed_by": str(row.reviewed_by) if row.reviewed_by else None,
                "reviewed_at": row.reviewed_at.isoformat() if row.reviewed_at else None,
            }
        return result

    before_map = _map(base_locales)
    after_map = _map(target_locales)
    rows: list[dict[str, Any]] = []
    for locale in sorted(set(before_map) | set(after_map)):
        if before_map.get(locale) != after_map.get(locale):
            rows.append(
                {
                    "key": locale,
                    "before": before_map.get(locale),
                    "after": after_map.get(locale),
                }
            )
    return rows


async def _diff_versions(
    db: AsyncSession,
    base: AIPersonaVersion | None,
    target: AIPersonaVersion,
    *,
    base_identity: Mapping[str, Any] | None = None,
    target_identity: Mapping[str, Any] | None = None,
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
    base_tools, base_skills, base_locales = (
        await _children(db, base.id) if base is not None else ([], [], [])
    )
    target_tools, target_skills, target_locales = await _children(db, target.id)
    tool_diff = _collection_diff(
        {row.tool_key: row.mode for row in base_tools},
        {row.tool_key: row.mode for row in target_tools},
    )
    skill_diff = _collection_diff(
        {row.skill_key: row.activation for row in base_skills},
        {row.skill_key: row.activation for row in target_skills},
    )
    locale_diff = _locale_diff(base_locales, target_locales)
    identity_diff = (
        _identity_diff(base_identity or {}, target_identity or {})
        if (base_identity is not None or target_identity is not None)
        else []
    )
    payload = {
        "from_version": base.version if base is not None else 0,
        "to_version": target.version,
        "prompt_diff": prompt_diff,
        "tool_diff": tool_diff,
        "skill_diff": skill_diff,
        "locale_diff": locale_diff,
        "identity_diff": identity_diff,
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


def media_budget_exceeded(rows: Sequence[AIPersona]) -> bool:
    total = 0
    for row in rows:
        identity = effective_identity(row)
        total += media_byte_size(identity.get("avatar"), identity.get("tags") or [])
        if total > MAX_LIST_MEDIA_BYTES:
            return True
    return False


async def persona_out_defaults(
    db: AsyncSession, user: User, personas: Sequence[AIPersona]
) -> set[uuid.UUID]:
    default = await get_user_default(db, user)
    persona_id = default.get("persona_id")
    return {persona_id} if persona_id else set()


async def persona_out_default_state(
    db: AsyncSession, user: User, *, admin: bool = False
) -> tuple[uuid.UUID | None, bool]:
    data = await get_system_default(db) if admin else await get_user_default(db, user)
    return data.get("persona_id"), bool(data.get("locked"))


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
    "AVATAR_MAX_BYTES",
    "MAX_TAGS",
    "MAX_TAG_ICON_CHARS",
    "MAX_TAG_LABEL_CHARS",
    "MAX_TOTAL_MEDIA_BYTES",
    "TAG_IMAGE_MAX_BYTES",
    "PersonaApiError",
    "PersonaDetailData",
    "archive_persona",
    "bootstrap",
    "create_persona",
    "delete_persona",
    "diff_versions",
    "diff_versions_user",
    "discard_draft",
    "display_persona_media",
    "duplicate_persona",
    "effective_identity",
    "enforce_list_media_budget",
    "ensure_localize_persona_visible",
    "get_detail",
    "get_system_default",
    "get_user_default",
    "list_personas",
    "list_versions",
    "pending_switch_blocked",
    "persona_out_default_state",
    "persona_out_defaults",
    "preview_persona",
    "preview_persona_admin",
    "publish_persona",
    "replace_locales",
    "replace_skills",
    "replace_tools",
    "restore_version",
    "review_locale",
    "set_system_default",
    "set_system_default_lock",
    "set_user_default",
    "tool_rules_with_state",
    "update_persona",
    "utcnow",
]
