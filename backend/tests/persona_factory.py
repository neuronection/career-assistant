"""Shared persona-row factories for the plan-87a T2 tests (not collected)."""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime

import pytest_asyncio
from sqlalchemy import select

from app.ai.personas.flags import set_personas_enabled
from app.models.chat_model import ChatSession
from app.models.persona_model import (
    AIPersona,
    AIPersonaDefault,
    AIPersonaLocale,
    AIPersonaSkillDefault,
    AIPersonaToolRule,
    AIPersonaVersion,
)
from app.models.skill_pack_model import AISkillPack
from app.models.user_model import User

PROMPT = "You are a focused career guide. Be concrete and kind."


@pytest_asyncio.fixture
async def clean_personas(db):
    """Delete the migration-seeded persona rows so each test starts empty.

    The Postgres test lane does not truncate between tests (it rolls the
    test transaction back), so the 0028 seed rows would otherwise collide
    with a test's own system default/built-in. The deletion is inside the
    test transaction on Postgres and harmless on the SQLite lane.
    """
    from sqlalchemy import delete

    await db.execute(delete(AIPersonaDefault))
    await db.execute(delete(AIPersona))
    await db.flush()
    yield


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


async def make_user(
    db,
    *,
    email: str | None = None,
    full_name: str = "Ada Lovelace",
    is_admin: bool = False,
    locale: str | None = "en",
) -> User:
    user = User(
        email=email or f"persona-{uuid.uuid4().hex[:10]}@example.test",
        full_name=full_name,
        is_active=True,
        is_admin=is_admin,
        failed_login_attempts=0,
        token_version=1,
        locale=locale,
    )
    db.add(user)
    await db.flush()
    return user


async def enable_flag(db, enabled: bool = True) -> None:
    await set_personas_enabled(db, enabled)


async def make_persona(
    db,
    *,
    name: str = "Guide",
    key: str | None = None,
    scope: str = "system",
    user_id: uuid.UUID | None = None,
    status: str = "published",
    seed_key: str | None = None,
    deleted_at: datetime | None = None,
) -> AIPersona:
    persona = AIPersona(
        key=key or f"persona-{uuid.uuid4().hex[:8]}",
        seed_key=seed_key,
        scope=scope,
        user_id=user_id,
        name=name,
        name_normalized=name.casefold(),
        description=f"{name} description",
        icon="sparkles",
        accent="neutral",
        status=status,
        deleted_at=deleted_at,
        copyable=True,
    )
    db.add(persona)
    await db.flush()
    return persona


async def add_version(
    db,
    persona: AIPersona,
    *,
    version: int = 1,
    prompt_template: str = PROMPT,
    default_locale: str = "en",
    response_language: str = "auto",
    language_notes: str = "",
    published: bool = True,
    content_hash: str | None = None,
    make_current: bool = True,
) -> AIPersonaVersion:
    row = AIPersonaVersion(
        persona_id=persona.id,
        version=version,
        default_locale=default_locale,
        prompt_template=prompt_template,
        template_engine="restricted",
        variables_schema={},
        response_language=response_language,
        language_notes=language_notes,
        generation_config={},
        content_hash=content_hash or _hash(prompt_template),
        published_at=datetime.now(UTC) if published else None,
    )
    db.add(row)
    await db.flush()
    if make_current:
        persona.current_version_id = row.id
        await db.flush()
    return row


async def add_locale(
    db,
    version: AIPersonaVersion,
    *,
    locale: str,
    name: str,
    description: str = "",
    language_notes: str = "",
    revision: int = 1,
    status: str = "published",
) -> AIPersonaLocale:
    content = f"{locale}:{name}:{description}:{language_notes}"
    row = AIPersonaLocale(
        version_id=version.id,
        locale=locale,
        revision=revision,
        name=name,
        description=description,
        language_notes=language_notes,
        status=status,
        source="authored",
        source_hash=_hash(content),
        content_hash=_hash(content),
    )
    db.add(row)
    await db.flush()
    return row


async def set_default(
    db,
    persona: AIPersona,
    *,
    scope: str | None = None,
    user_id: uuid.UUID | None = None,
    locked: bool = False,
) -> AIPersonaDefault:
    row = AIPersonaDefault(
        scope=scope or persona.scope,
        user_id=user_id if scope != "system" else None,
        persona_id=persona.id,
        locked=locked,
    )
    db.add(row)
    await db.flush()
    return row


async def add_tool_rule(
    db, version: AIPersonaVersion, tool_key: str, mode: str = "allow"
) -> AIPersonaToolRule:
    row = AIPersonaToolRule(version_id=version.id, tool_key=tool_key, mode=mode)
    db.add(row)
    await db.flush()
    return row


async def add_skill_default(
    db,
    version: AIPersonaVersion,
    skill_key: str,
    *,
    activation: str = "available",
    skill_version_id: uuid.UUID | None = None,
    priority: int = 0,
) -> AIPersonaSkillDefault:
    row = AIPersonaSkillDefault(
        version_id=version.id,
        skill_key=skill_key,
        skill_version_id=skill_version_id,
        activation=activation,
        variables={},
        priority=priority,
    )
    db.add(row)
    await db.flush()
    return row


async def make_skill_pack(
    db,
    *,
    key: str = "cv-tips",
    version: int = 1,
    title: str = "CV tips",
    task: str = "chat",
    instructions: str = "Prefer concrete verbs.",
    status: str = "published",
    tool_keys: list[str] | None = None,
    scope: str = "system",
    user_id: uuid.UUID | None = None,
) -> AISkillPack:
    row = AISkillPack(
        key=key,
        version=version,
        title=title,
        task=task,
        instructions=instructions,
        status=status,
        author_key="bank",
        content_hash=_hash(instructions),
        scope=scope,
        user_id=user_id,
        default_locale="en",
        activation="off",
        tool_keys=list(tool_keys or []),
        variables_schema={},
        risk_class="read-only",
        priority=0,
    )
    db.add(row)
    await db.flush()
    return row


async def make_session(
    db,
    user: User,
    *,
    title: str = "Career chat",
    persona_id: uuid.UUID | None = None,
    persona_locale: str | None = None,
) -> ChatSession:
    session = ChatSession(
        user_id=user.id,
        title=title,
        context={"page": "/chat"},
        persona_id=persona_id,
        persona_locale=persona_locale,
    )
    db.add(session)
    await db.flush()
    return session


async def find_persona(db, persona_id: uuid.UUID) -> AIPersona | None:
    return (await db.execute(select(AIPersona).where(AIPersona.id == persona_id))).scalars().first()
