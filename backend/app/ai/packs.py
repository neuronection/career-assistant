"""Skill-pack resolution: latest published bank pack per
task. Packs are content overlays — the gateway appends their
instructions to the code-owned system prompt and pins the resolved
version on the audit row. Authoring is DB-level for now; user-authored
packs ride 37's import machinery later.
"""

import uuid

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.persona_model import AIPersonaSkillDefault
from app.models.skill_pack_model import AISkillPack


async def resolve_pack(
    db: AsyncSession, task_value: str, *, user_id: uuid.UUID | None = None
) -> AISkillPack | None:
    """The governing pack for a task: latest published version, bank
    scope (user-authored packs join in a later slice via 37's import)."""
    rows = await db.execute(
        select(AISkillPack)
        .where(
            AISkillPack.task == task_value,
            AISkillPack.status == "published",
            AISkillPack.author_key == "bank",
        )
        .order_by(AISkillPack.version.desc())
        .limit(1)
    )
    return rows.scalars().first()


async def resolve_pack_for_persona(
    db: AsyncSession,
    task_value: str,
    *,
    version_id: uuid.UUID,
    user_id: uuid.UUID | None = None,
) -> AISkillPack | None:
    """A chat-only persona-pinned pack, else the normal bank resolution.

    The persona version's active skill defaults may pin a specific pack
    version. The scope filter (``system`` or the caller) keeps one user's
    pack from leaking into another user's turn. Non-chat tasks keep
    :func:`resolve_pack`; this helper is only called by the chat composer.
    """
    scope = AISkillPack.scope == "system"
    if user_id is not None:
        scope = or_(scope, AISkillPack.user_id == user_id)
    row = (
        (
            await db.execute(
                select(AISkillPack)
                .join(
                    AIPersonaSkillDefault,
                    AIPersonaSkillDefault.skill_version_id == AISkillPack.id,
                )
                .where(
                    AIPersonaSkillDefault.version_id == version_id,
                    AIPersonaSkillDefault.activation.in_(("always", "available")),
                    AISkillPack.task == task_value,
                    AISkillPack.status == "published",
                    scope,
                )
                .order_by(
                    AIPersonaSkillDefault.priority.desc(),
                    AIPersonaSkillDefault.skill_key.asc(),
                )
                .limit(1)
            )
        )
        .scalars()
        .first()
    )
    if row is not None:
        return row
    return await resolve_pack(db, task_value, user_id=user_id)


def compose_system(system: str, pack: AISkillPack | None) -> str:
    """Pack instructions appended — the code prompt stays authoritative
    for schema/validation framing; the pack steers tone and structure."""
    if pack is None:
        return system
    return f"{system}\n\nSKILL PACK — {pack.title} (v{pack.version}):\n{pack.instructions}"
