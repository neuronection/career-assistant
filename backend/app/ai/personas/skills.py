"""Persona skill-default resolution (plan 87a §7.5, §9.3).

Skills never widen the tool intersection. ``always`` skills may pre-bind a
tool only from the turn's already-bound set; ``available`` skills are
advertised and read through ``load_skill``; ``manual`` maps to ``off`` in v1;
a skill whose required tool is outside ``bound`` resolves to ``off`` with
``reason="tool_not_bound"``.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.personas.composition import CatalogEntry, SkillLayer
from app.ai.personas.render import render_persona_safe
from app.ai.personas.variables import ALLOWED_VARIABLES
from app.models.persona_model import AIPersonaSkillDefault
from app.models.skill_pack_model import AISkillPack

MAX_ALWAYS_SKILLS = 5
MAX_AVAILABLE_SKILLS = 20


@dataclass(frozen=True)
class SkillResolution:
    always: tuple[SkillLayer, ...]
    available: tuple[SkillLayer, ...]
    catalog: tuple[CatalogEntry, ...]
    off: tuple[dict[str, str], ...]
    skill_version_ids: tuple[uuid.UUID, ...]
    prebound_tool_keys: tuple[str, ...]
    skill_keys: frozenset[str]
    skill_instructions: dict[str, str]


def _scope_clause(user_id: uuid.UUID | None):
    if user_id is None:
        return AISkillPack.scope == "system"
    return or_(AISkillPack.scope == "system", AISkillPack.user_id == user_id)


async def _load_pack(
    db: AsyncSession,
    default: AIPersonaSkillDefault,
    *,
    user_id: uuid.UUID | None,
) -> AISkillPack | None:
    base = select(AISkillPack).where(
        AISkillPack.status == "published",
        _scope_clause(user_id),
    )
    if default.skill_version_id is not None:
        row = (
            (await db.execute(base.where(AISkillPack.id == default.skill_version_id)))
            .scalars()
            .first()
        )
        if row is not None:
            return row
    return (
        (
            await db.execute(
                base.where(AISkillPack.key == default.skill_key)
                .order_by(AISkillPack.version.desc())
                .limit(1)
            )
        )
        .scalars()
        .first()
    )


def _render_instructions(pack: AISkillPack, context: Mapping[str, object]) -> str:
    projection = {
        key: {"type": "string", "required": False, "description": ""} for key in ALLOWED_VARIABLES
    }
    outcome = render_persona_safe(
        {
            "prompt_template": pack.instructions,
            "variables_schema": projection,
            "template_engine": "restricted",
        },
        context,
        ALLOWED_VARIABLES,
    )
    if outcome["ok"]:
        return str(outcome["output"])
    # Skill text is engineer/admin-authored and save-validated; a render-time
    # failure uses the canonical text (never an empty skill).
    return pack.instructions


async def resolve_persona_skills(
    db: AsyncSession,
    *,
    defaults: Sequence[AIPersonaSkillDefault],
    user_id: uuid.UUID | None,
    bound_tool_keys: set[str],
    context: Mapping[str, object],
) -> SkillResolution:
    """Apply persona skill defaults after the tool intersection."""
    always: list[tuple[int, str, SkillLayer]] = []
    available: list[tuple[int, str, SkillLayer]] = []
    off: list[dict[str, str]] = []
    version_ids: list[uuid.UUID] = []
    prebound: set[str] = set()
    instructions: dict[str, str] = {}

    for default in sorted(defaults, key=lambda row: (-row.priority, row.skill_key)):
        activation = default.activation
        if activation == "off":
            continue
        if activation == "manual":
            off.append({"skill_key": default.skill_key, "reason": "activation_unsupported"})
            continue
        pack = await _load_pack(db, default, user_id=user_id)
        if pack is None:
            off.append({"skill_key": default.skill_key, "reason": "skill_unavailable"})
            continue
        required = {str(key) for key in (pack.tool_keys or [])}
        missing = sorted(required - bound_tool_keys)
        if missing:
            off.append(
                {
                    "skill_key": default.skill_key,
                    "reason": "tool_not_bound",
                    "tool_key": missing[0],
                }
            )
            continue
        rendered = _render_instructions(pack, context)
        instructions[default.skill_key] = rendered
        version_ids.append(pack.id)
        if activation == "always":
            prebound |= required & bound_tool_keys
            always.append(
                (
                    default.priority,
                    default.skill_key,
                    SkillLayer(
                        key=default.skill_key,
                        title=pack.title,
                        instructions=rendered,
                        priority=default.priority,
                    ),
                )
            )
        elif activation == "available":
            available.append(
                (
                    default.priority,
                    default.skill_key,
                    SkillLayer(
                        key=default.skill_key,
                        title=pack.title,
                        instructions=rendered,
                        priority=default.priority,
                    ),
                )
            )

    always_sorted = sorted(always, key=lambda row: (-row[0], row[1]))[:MAX_ALWAYS_SKILLS]
    available_sorted = sorted(available, key=lambda row: (-row[0], row[1]))[:MAX_AVAILABLE_SKILLS]
    always_layers = tuple(layer for _, _, layer in always_sorted)
    available_layers = tuple(layer for _, _, layer in available_sorted)
    catalog = tuple(CatalogEntry(key=layer.key, title=layer.title) for layer in available_layers)
    advertised = {layer.key for layer in always_layers} | {layer.key for layer in available_layers}
    return SkillResolution(
        always=always_layers,
        available=available_layers,
        catalog=catalog,
        off=tuple(off),
        skill_version_ids=tuple(version_ids),
        prebound_tool_keys=tuple(sorted(prebound)),
        skill_keys=frozenset(advertised),
        skill_instructions={key: value for key, value in instructions.items() if key in advertised},
    )
