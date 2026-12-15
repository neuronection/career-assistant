"""Persona turn service: resolve, render, compose, policy, audit (plan 87a T2).

Resolution is user → system → built-in, one default per scope, locked system
defaults win. Versions and locale variants are immutable; a missing/unreadable
pinned version falls back to that persona's last published version and then to
the product base — never to another persona and never to an empty prompt.

Callers (T3) resolve once per turn, freeze the returned snapshot, and pass its
``bound_tool_keys`` to the binder, the deterministic pre-LLM tools and the
executor. Nothing here mutates a persona/default row.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.packs import resolve_pack
from app.ai.personas import composition
from app.ai.personas.flags import personas_enabled
from app.ai.personas.render import render_persona_with_fallback
from app.ai.personas.skills import SkillResolution, resolve_persona_skills
from app.ai.personas.tool_policy import ResolvedToolPolicy, resolve_tool_policy
from app.ai.personas.variables import (
    ALLOWED_VARIABLES,
    build_variable_context,
    user_id_of,
)
from app.ai.tools.registry import list_tools
from app.core.errors import DomainError
from app.models.chat_model import ChatSession
from app.models.enums import AITaskType
from app.models.persona_model import (
    AIPersona,
    AIPersonaDefault,
    AIPersonaLocale,
    AIPersonaSkillDefault,
    AIPersonaToolRule,
    AIPersonaVersion,
)
from app.models.user_model import User
from app.services.audit import admin as admin_audit

BUILTIN_PERSONA_SEED_KEY = "career-general"
MAX_DENIAL_KEYS = 20


class PersonaUnavailableError(DomainError):
    """The pinned persona was deleted/tombstoned; the next send is blocked."""

    code = "persona_unavailable"

    def __init__(self) -> None:
        super().__init__("the selected persona is no longer available; choose another")


@dataclass(frozen=True)
class ResolvedPersona:
    """One frozen turn snapshot. Reused by every node and the audit row."""

    persona_id: uuid.UUID | None
    persona_key: str | None
    persona_name: str
    persona_description: str
    version_id: uuid.UUID | None
    version: int | None
    locale: str
    locale_id: uuid.UUID | None
    prompt_template: str
    rendered_overlay: str
    template_engine: str
    response_language: str
    language_notes: str
    language_block: str
    variable_snapshot: dict[str, Any]
    bound_tool_keys: tuple[str, ...]
    dropped_tools: tuple[dict[str, str], ...]
    warnings: tuple[str, ...]
    always_on_infrastructure: tuple[str, ...]
    prebound_tool_keys: tuple[str, ...]
    always_skills: tuple[composition.SkillLayer, ...]
    available_skills: tuple[composition.SkillLayer, ...]
    skill_catalog: tuple[composition.CatalogEntry, ...]
    skill_off: tuple[dict[str, str], ...]
    skill_version_ids: tuple[uuid.UUID, ...]
    skill_keys: frozenset[str]
    skill_instructions: dict[str, str]
    unavailable_tool_keys: tuple[str, ...]
    task_pack_text: str | None
    content_hash: str
    prompt_version: str
    tool_policy_hash: str
    fallback_from: str | None
    fallback_to: str | None
    policy_document: dict[str, Any] = field(default_factory=dict)

    @property
    def bound_set(self) -> set[str]:
        return set(self.bound_tool_keys)


def _pack_overlay(pack: Any) -> str | None:
    if pack is None:
        return None
    return f"SKILL PACK — {pack.title} (v{pack.version}):\n{pack.instructions}"


def _language_block(response_language: str, locale: str, notes: str) -> str:
    if response_language and response_language != "auto":
        directive = f"RESPONSE LANGUAGE — reply in {response_language}."
    else:
        directive = (
            "RESPONSE LANGUAGE — reply in the user's language "
            f"({locale}) unless they ask for another."
        )
    if notes.strip():
        directive = f"{directive}\n{notes.strip()}"
    return directive


def _visible_clause(user_id: uuid.UUID | None):
    if user_id is None:
        return AIPersona.scope == "system"
    return or_(AIPersona.scope == "system", AIPersona.user_id == user_id)


async def _get_visible_persona(
    db: AsyncSession,
    persona_id: uuid.UUID | None,
    *,
    user_id: uuid.UUID | None,
    include_archived: bool,
) -> AIPersona | None:
    if persona_id is None:
        return None
    query = select(AIPersona).where(
        AIPersona.id == persona_id,
        AIPersona.deleted_at.is_(None),
        _visible_clause(user_id),
    )
    if not include_archived:
        query = query.where(AIPersona.status == "published")
    return (await db.execute(query)).scalars().first()


async def _default_persona(
    db: AsyncSession, *, user_id: uuid.UUID | None
) -> tuple[AIPersona | None, str | None]:
    """Resolve ``user → system (locked wins) → built-in``.

    A locked system default fixes new conversations: it outranks a user row.
    Archived/deleted defaults are skipped and the chain continues.
    """
    system_default = (
        (await db.execute(select(AIPersonaDefault).where(AIPersonaDefault.scope == "system")))
        .scalars()
        .first()
    )
    if system_default is not None and system_default.locked:
        persona = await _get_visible_persona(
            db, system_default.persona_id, user_id=user_id, include_archived=False
        )
        if persona is not None:
            return persona, "system"

    if user_id is not None:
        user_default = (
            (await db.execute(select(AIPersonaDefault).where(AIPersonaDefault.user_id == user_id)))
            .scalars()
            .first()
        )
        if user_default is not None:
            persona = await _get_visible_persona(
                db, user_default.persona_id, user_id=user_id, include_archived=False
            )
            if persona is not None:
                return persona, "user"

    if system_default is not None:
        persona = await _get_visible_persona(
            db, system_default.persona_id, user_id=user_id, include_archived=False
        )
        if persona is not None:
            return persona, "system"

    # Configured local/instance default key, when set.
    from app.core.config import settings

    configured_key = (settings.default_persona_key or "").strip()
    if configured_key:
        query = select(AIPersona).where(
            AIPersona.key == configured_key,
            AIPersona.deleted_at.is_(None),
            AIPersona.status == "published",
            _visible_clause(user_id),
        )
        configured = (
            (
                await db.execute(
                    query.order_by(
                        (AIPersona.user_id == user_id).desc() if user_id else AIPersona.id
                    )
                )
            )
            .scalars()
            .first()
        )
        if configured is not None:
            return configured, configured.scope

    # Built-in: the stable seed row, else the oldest published system row.
    builtin = (
        (
            await db.execute(
                select(AIPersona).where(
                    AIPersona.seed_key == BUILTIN_PERSONA_SEED_KEY,
                    AIPersona.scope == "system",
                    AIPersona.status == "published",
                    AIPersona.deleted_at.is_(None),
                )
            )
        )
        .scalars()
        .first()
    )
    if builtin is not None:
        return builtin, "builtin"
    fallback = (
        (
            await db.execute(
                select(AIPersona)
                .where(
                    AIPersona.scope == "system",
                    AIPersona.status == "published",
                    AIPersona.deleted_at.is_(None),
                )
                .order_by(AIPersona.created_at.asc())
                .limit(1)
            )
        )
        .scalars()
        .first()
    )
    return fallback, "builtin" if fallback else None


async def _select_version(
    db: AsyncSession,
    persona: AIPersona,
    *,
    pinned_version_id: uuid.UUID | None = None,
) -> tuple[AIPersonaVersion | None, str | None, str | None]:
    if pinned_version_id is not None:
        row = (
            (
                await db.execute(
                    select(AIPersonaVersion).where(
                        AIPersonaVersion.id == pinned_version_id,
                        AIPersonaVersion.persona_id == persona.id,
                    )
                )
            )
            .scalars()
            .first()
        )
        if row is not None:
            return row, None, None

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
            return row, None, None

    latest = (
        (
            await db.execute(
                select(AIPersonaVersion)
                .where(
                    AIPersonaVersion.persona_id == persona.id,
                    AIPersonaVersion.published_at.is_not(None),
                )
                .order_by(AIPersonaVersion.version.desc())
                .limit(1)
            )
        )
        .scalars()
        .first()
    )
    if latest is not None:
        return latest, "version", "latest_published"
    return None, "persona", "base"


async def _select_locale(
    db: AsyncSession,
    version: AIPersonaVersion,
    *,
    requested: str | None,
) -> tuple[AIPersonaLocale | None, str]:
    default_locale = version.default_locale or "en"
    wanted = [code for code in (requested, default_locale) if code]
    seen: list[str] = []
    for code in wanted:
        if code not in seen:
            seen.append(code)
    if not seen:
        return None, default_locale
    rows = (
        (
            await db.execute(
                select(AIPersonaLocale)
                .where(
                    AIPersonaLocale.version_id == version.id,
                    AIPersonaLocale.status == "published",
                    AIPersonaLocale.locale.in_(seen),
                )
                .order_by(AIPersonaLocale.revision.desc())
            )
        )
        .scalars()
        .all()
    )
    by_locale: dict[str, AIPersonaLocale] = {}
    for row in rows:
        by_locale.setdefault(row.locale, row)
    for code in seen:
        if code in by_locale:
            return by_locale[code], code
    return None, default_locale


async def _persona_rules(db: AsyncSession, version: AIPersonaVersion) -> list[dict[str, str]]:
    rows = (
        (
            await db.execute(
                select(AIPersonaToolRule).where(AIPersonaToolRule.version_id == version.id)
            )
        )
        .scalars()
        .all()
    )
    return [{"tool_key": row.tool_key, "mode": row.mode} for row in rows]


async def _skill_defaults(
    db: AsyncSession, version: AIPersonaVersion
) -> list[AIPersonaSkillDefault]:
    return list(
        (
            await db.execute(
                select(AIPersonaSkillDefault).where(AIPersonaSkillDefault.version_id == version.id)
            )
        )
        .scalars()
        .all()
    )


async def _granted_keys(db: AsyncSession, user: User | None) -> set[str]:
    if user is None:
        return set()
    from app.ai.tools.grants import granted_keys

    return await granted_keys(db, user.id)


def _always_on_infrastructure(bound: set[str]) -> tuple[str, ...]:
    rows = {entry["key"]: entry for entry in list_tools()}
    return tuple(sorted(key for key in bound if rows.get(key, {}).get("always_on")))


def _unavailable_tool_keys(
    rules: list[dict[str, str]], dropped: tuple[dict[str, str], ...]
) -> tuple[str, ...]:
    known = {entry["key"] for entry in list_tools()}
    unavailable = {rule["tool_key"] for rule in rules if rule["tool_key"] not in known}
    unavailable |= {item["tool_key"] for item in dropped if item.get("reason") == "unavailable"}
    return tuple(sorted(unavailable))


def _render_overlay(
    version: AIPersonaVersion | None, context: dict[str, Any]
) -> tuple[str, str | None, str | None]:
    if version is None:
        return "", None, None
    outcome = render_persona_layer(
        version.prompt_template,
        context,
        variables_schema=version.variables_schema,
    )
    if outcome["ok"]:
        return str(outcome["output"]), None, None
    # The canonical fallback is the empty overlay; the code-owned base prompt
    # is still present, so a turn never sends an empty system prompt.
    return "", "overlay", "base"


def render_persona_layer(
    template: str,
    context: dict[str, Any],
    *,
    variables_schema: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Render a persona overlay through the vendored contract entry point.

    The renderer derives ``allowed = variables_schema ∩ code_allowlist`` and
    has no engine argument, so a stored/client engine can never select Jinja.
    Legacy rows written before the projection existed have an empty schema;
    they keep the code-owned allowlist as the safe projection.
    """
    projection = variables_schema or {
        key: {"type": "string", "required": False, "description": ""} for key in ALLOWED_VARIABLES
    }
    return render_persona_with_fallback(
        {
            "prompt_template": template,
            "variables_schema": projection,
            "template_engine": "restricted",
        },
        context,
        ALLOWED_VARIABLES,
        None,
    )


async def resolve_turn_persona(
    db: AsyncSession,
    *,
    session: ChatSession,
    user: User,
    now: datetime,
    locale: str | None,
    cache: dict[tuple[Any, ...], ResolvedPersona] | None = None,
    persona_override: dict[str, Any] | None = None,
) -> ResolvedPersona | None:
    """Resolve one frozen persona snapshot, or ``None`` when the flag is off."""
    if not await personas_enabled(db):
        return None

    override_id = user_id_of(persona_override.get("persona_id") if persona_override else None)
    override_version = user_id_of(persona_override.get("version_id") if persona_override else None)
    override_locale = persona_override.get("locale") if persona_override else None
    override_snapshot = persona_override.get("variable_snapshot") if persona_override else None
    target_id = override_id or session.persona_id
    requested_locale = override_locale or session.persona_locale or locale

    cache_key = (
        str(session.id),
        str(target_id),
        str(override_version),
        requested_locale,
        str(user.id),
    )
    if cache is not None and cache_key in cache:
        return cache[cache_key]

    persona: AIPersona | None = None
    if target_id is not None:
        persona = await _get_visible_persona(db, target_id, user_id=user.id, include_archived=True)
        if persona is None:
            # Never silently run a turn under a different persona: a deleted
            # or invisible pinned/regenerate target blocks with the typed
            # 409 the caller maps to `persona_unavailable`.
            raise PersonaUnavailableError()
    if persona is None:
        persona, _ = await _default_persona(db, user_id=user.id)

    version: AIPersonaVersion | None = None
    fallback_from: str | None = None
    fallback_to: str | None = None
    if persona is not None:
        version, fallback_from, fallback_to = await _select_version(
            db, persona, pinned_version_id=override_version
        )

    locale_row: AIPersonaLocale | None = None
    locale_code = locale or "en"
    if version is not None:
        locale_row, locale_code = await _select_locale(db, version, requested=requested_locale)

    response_language = version.response_language if version is not None else "auto"
    persona_name = (
        locale_row.name
        if locale_row is not None
        else (persona.name if persona is not None else "Default")
    )
    persona_description = (
        locale_row.description
        if locale_row is not None
        else (persona.description if persona is not None else "")
    )
    language_notes = (locale_row.language_notes if locale_row is not None else "") or (
        version.language_notes if version is not None else ""
    )
    variable_context = (
        dict(override_snapshot)
        if isinstance(override_snapshot, dict) and override_snapshot
        else build_variable_context(
            now=now,
            locale=locale_code,
            ui_locale=getattr(user, "locale", None),
            user=user,
            session=session,
            response_language=response_language,
        )
    )
    rendered_overlay, overlay_from, overlay_to = _render_overlay(version, variable_context)
    if overlay_from is not None:
        fallback_from = fallback_from or overlay_from
        fallback_to = fallback_to or overlay_to

    rules: list[dict[str, str]] = []
    defaults: list[AIPersonaSkillDefault] = []
    if version is not None:
        rules = await _persona_rules(db, version)
        defaults = await _skill_defaults(db, version)

    include_load_skill = any(row.activation == "available" for row in defaults)
    granted = await _granted_keys(db, user)
    policy: ResolvedToolPolicy = resolve_tool_policy(
        persona_rules=rules,
        granted=granted,
        include_load_skill=include_load_skill,
    )
    bound = set(policy.bound)

    skills: SkillResolution = await resolve_persona_skills(
        db,
        defaults=defaults,
        user_id=user.id,
        bound_tool_keys=bound,
        context=variable_context,
    )

    pack = await resolve_pack(db, AITaskType.CHAT.value, user_id=user.id)
    language_block = _language_block(response_language, locale_code, language_notes)

    resolved = ResolvedPersona(
        persona_id=persona.id if persona is not None else None,
        persona_key=persona.key if persona is not None else None,
        persona_name=persona_name,
        persona_description=persona_description,
        version_id=version.id if version is not None else None,
        version=version.version if version is not None else None,
        locale=locale_code,
        locale_id=locale_row.id if locale_row is not None else None,
        prompt_template=version.prompt_template if version is not None else "",
        rendered_overlay=rendered_overlay,
        template_engine=version.template_engine if version is not None else "restricted",
        response_language=response_language,
        language_notes=language_notes,
        language_block=language_block,
        variable_snapshot=variable_context,
        bound_tool_keys=tuple(sorted(bound)),
        dropped_tools=policy.dropped,
        warnings=policy.warnings,
        always_on_infrastructure=_always_on_infrastructure(bound),
        prebound_tool_keys=skills.prebound_tool_keys,
        always_skills=skills.always,
        available_skills=skills.available,
        skill_catalog=skills.catalog,
        skill_off=skills.off,
        skill_version_ids=skills.skill_version_ids,
        skill_keys=skills.skill_keys,
        skill_instructions=skills.skill_instructions,
        unavailable_tool_keys=_unavailable_tool_keys(rules, policy.dropped),
        task_pack_text=_pack_overlay(pack),
        content_hash=version.content_hash if version is not None else "",
        prompt_version=composition.prompt_version_for_bound(bound),
        tool_policy_hash=policy.hash,
        fallback_from=fallback_from,
        fallback_to=fallback_to,
        policy_document=policy.document,
    )
    if cache is not None:
        cache[cache_key] = resolved
    return resolved


def compose_system_for_persona(
    resolved: ResolvedPersona,
    *,
    runtime_block: str | None = None,
) -> str:
    """The one CHAT system message for a resolved persona snapshot."""
    return composition.compose_chat_system(
        task_pack=resolved.task_pack_text,
        persona_overlay=resolved.rendered_overlay or None,
        always_skills=resolved.always_skills,
        skill_catalog=resolved.skill_catalog,
        language_block=resolved.language_block,
        runtime_block=runtime_block,
        bound_tool_keys=set(resolved.bound_tool_keys),
    )


def compose_agent_system_for_persona(
    resolved: ResolvedPersona | None,
) -> str:
    """The agent-round system message (AGENT_ROUND first, persona subordinate)."""
    if resolved is None:
        return composition.compose_agent_round()
    return composition.compose_agent_round(
        resolved.rendered_overlay or None,
        resolved.language_block or None,
    )


def prompt_hash(system_message: str, user_prompt: str) -> str:
    """``sha256(json([system_message, user_prompt]))`` for the audit row."""
    payload = json.dumps([system_message, user_prompt], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


async def record_turn_persona_audit(
    db: AsyncSession,
    *,
    actor: uuid.UUID | str,
    resolved: ResolvedPersona | None,
    session_id: uuid.UUID | None = None,
) -> None:
    """Add selection/denial/fallback rows to the caller's transaction.

    Resource references carry ids, keys, hashes and reasons only — never
    prompt text, template bodies or secrets.
    """
    if resolved is None:
        return
    base_ref = admin_audit.resource(
        persona=resolved.persona_id,
        version=resolved.version_id,
        locale=resolved.locale,
        content_hash=resolved.content_hash,
        policy_hash=resolved.tool_policy_hash,
        session=session_id,
    )
    await admin_audit.emit(
        db,
        actor=actor,
        action="persona.select",
        resource_ref=base_ref,
    )
    if resolved.fallback_from:
        await admin_audit.emit(
            db,
            actor=actor,
            action="persona.fallback",
            resource_ref=admin_audit.resource(
                persona=resolved.persona_id,
                version=resolved.version_id,
                fallback_from=resolved.fallback_from,
                fallback_to=resolved.fallback_to,
                session=session_id,
            ),
        )
    # One bounded summary row per turn: a persona can deny a large catalog
    # and per-tool rows would amplify the audit trail every single turn.
    dropped_tools = list(resolved.dropped_tools)
    skill_off = list(resolved.skill_off)
    if dropped_tools or skill_off:
        tool_keys = [str(row.get("tool_key")) for row in dropped_tools if row.get("tool_key")]
        skill_keys = [str(row.get("skill_key")) for row in skill_off if row.get("skill_key")]
        first_tool = dropped_tools[0] if dropped_tools else None
        first_skill = skill_off[0] if skill_off else None
        reasons = sorted(
            {str(row.get("reason")) for row in [*dropped_tools, *skill_off] if row.get("reason")}
        )
        await admin_audit.emit(
            db,
            actor=actor,
            action="persona.denied",
            resource_ref=admin_audit.resource(
                persona=resolved.persona_id,
                tool=first_tool.get("tool_key") if first_tool else None,
                reason=(
                    first_tool.get("reason")
                    if first_tool
                    else (first_skill.get("reason") if first_skill else None)
                ),
                skill=first_skill.get("skill_key") if first_skill else None,
                denied_tools=",".join(tool_keys[:MAX_DENIAL_KEYS]),
                denied_skills=",".join(skill_keys[:MAX_DENIAL_KEYS]),
                reasons=",".join(reasons),
                dropped_count=len(dropped_tools) + len(skill_off),
                session=session_id,
            ),
        )


async def resolve_default_persona(
    db: AsyncSession, *, user_id: uuid.UUID | None
) -> tuple[AIPersona | None, str | None]:
    """Public default-chain resolver for the bootstrap endpoint."""
    return await _default_persona(db, user_id=user_id)


def persona_attribution(
    resolved: ResolvedPersona | None,
    *,
    prompt_hash_value: str | None = None,
    model: str | None = None,
) -> dict[str, Any] | None:
    """The per-turn attribution block persisted on the assistant message.

    Ids, keys and hashes only — never prompt text. Regenerate reads this block
    back to freeze the original persona/version/locale/snapshot.
    """
    if resolved is None:
        return None
    payload: dict[str, Any] = {
        "id": str(resolved.persona_id) if resolved.persona_id else None,
        "key": resolved.persona_key,
        "name": resolved.persona_name,
        "version_id": str(resolved.version_id) if resolved.version_id else None,
        "version": resolved.version,
        "locale": resolved.locale,
        "locale_id": str(resolved.locale_id) if resolved.locale_id else None,
        "prompt_version": resolved.prompt_version,
        "content_hash": resolved.content_hash,
        "prompt_hash": prompt_hash_value,
        "skill_version_ids": [str(value) for value in resolved.skill_version_ids],
        "bound_tool_keys": list(resolved.bound_tool_keys),
        "tool_policy_hash": resolved.tool_policy_hash,
        "variable_snapshot": dict(resolved.variable_snapshot),
        "fallback_from": resolved.fallback_from,
        "fallback_to": resolved.fallback_to,
        "model": model,
    }
    return payload


def persona_proposal_snapshot(resolved: ResolvedPersona | None) -> dict[str, Any]:
    """The frozen persona fields an HITL card carries for replay/regenerate."""
    if resolved is None:
        return {}
    return {
        "persona_version_id": resolved.version_id,
        "persona_locale": resolved.locale,
        "persona_locale_id": resolved.locale_id,
        "variable_snapshot": dict(resolved.variable_snapshot),
        "bound_tool_keys": list(resolved.bound_tool_keys),
    }


__all__ = [
    "PersonaUnavailableError",
    "ResolvedPersona",
    "compose_agent_system_for_persona",
    "compose_system_for_persona",
    "persona_attribution",
    "persona_proposal_snapshot",
    "prompt_hash",
    "record_turn_persona_audit",
    "render_persona_layer",
    "resolve_default_persona",
    "resolve_turn_persona",
]
