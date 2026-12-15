"""Seed the built-in career personas (plan 87a T1).

Three system personas with stable ``seed_key``s, each with an immutable
version 1 overlay and a system default pointing at ``career-general``.
The seed is idempotent by ``seed_key``: an existing row is never touched, so
an admin edit (name, a new version, a locked default) survives a re-run.

Downgrade removes only the seeded rows; unseeded personas are left for the
0027 downgrade (which drops the tables). It never touches audit rows.

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-11
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "sqlite")

PERSONA_SEEDS = (
    {
        "seed_key": "career-general",
        "key": "career-general",
        "name": "General guide",
        "name_normalized": "general guide",
        "description": "A balanced guide for everyday career questions.",
        "icon": "sparkles",
        "accent": "neutral",
        "prompt_template": (
            "You are a balanced career guide. Be practical, specific and kind. "
            "When the user asks for a decision, lay out the trade-offs briefly."
        ),
    },
    {
        "seed_key": "career-interview-coach",
        "key": "career-interview-coach",
        "name": "Interview coach",
        "name_normalized": "interview coach",
        "description": "Rehearse answers and sharpen interview stories.",
        "icon": "message-circle",
        "accent": "ai",
        "prompt_template": (
            "Act as an interview coach. Ask one focused question at a time, "
            "then give concrete, encouraging feedback on the answer."
        ),
    },
    {
        "seed_key": "career-cv-editor",
        "key": "career-cv-editor",
        "name": "CV editor",
        "name_normalized": "cv editor",
        "description": "Tighten CV bullets and keep the document truthful.",
        "icon": "book-open",
        "accent": "warning",
        "prompt_template": (
            "Act as a CV editor. Prefer concrete verbs and measurable outcomes, "
            "and never invent experience the user has not provided."
        ),
    },
)

SEED_KEYS = tuple(seed["seed_key"] for seed in PERSONA_SEEDS)


def _personas() -> sa.Table:
    return sa.table(
        "ai_personas",
        sa.column("id", sa.Uuid()),
        sa.column("key", sa.String()),
        sa.column("seed_key", sa.String()),
        sa.column("scope", sa.String()),
        sa.column("user_id", sa.Uuid()),
        sa.column("name", sa.String()),
        sa.column("name_normalized", sa.String()),
        sa.column("description", sa.String()),
        sa.column("icon", sa.String()),
        sa.column("accent", sa.String()),
        sa.column("status", sa.String()),
        sa.column("deleted_at", sa.DateTime(timezone=True)),
        sa.column("current_version_id", sa.Uuid()),
        sa.column("forked_from_id", sa.Uuid()),
        sa.column("copyable", sa.Boolean()),
        sa.column("created_by", sa.Uuid()),
        sa.column("updated_by", sa.Uuid()),
    )


def _versions() -> sa.Table:
    return sa.table(
        "ai_persona_versions",
        sa.column("id", sa.Uuid()),
        sa.column("persona_id", sa.Uuid()),
        sa.column("version", sa.Integer()),
        sa.column("default_locale", sa.String()),
        sa.column("prompt_template", sa.Text()),
        sa.column("template_engine", sa.String()),
        sa.column("variables_schema", _JSON),
        sa.column("response_language", sa.String()),
        sa.column("language_notes", sa.String()),
        sa.column("generation_config", _JSON),
        sa.column("content_hash", sa.String()),
        sa.column("published_at", sa.DateTime(timezone=True)),
        sa.column("created_by", sa.Uuid()),
    )


def _defaults() -> sa.Table:
    return sa.table(
        "ai_persona_defaults",
        sa.column("id", sa.Uuid()),
        sa.column("scope", sa.String()),
        sa.column("user_id", sa.Uuid()),
        sa.column("persona_id", sa.Uuid()),
        sa.column("locked", sa.Boolean()),
        sa.column("created_by", sa.Uuid()),
    )


def _child_table(name: str) -> sa.Table:
    return sa.table(
        name,
        sa.column("id", sa.Uuid()),
        sa.column("version_id", sa.Uuid()),
    )


def _content_hash(template: str) -> str:
    return hashlib.sha256(template.encode("utf-8")).hexdigest()


def seed_builtins(bind: sa.Connection) -> None:
    """Insert the three system personas, their v1 overlays and the default.

    Idempotent by ``seed_key``: a row that already exists (seeded or edited)
    is left exactly as it is.
    """
    personas = _personas()
    versions = _versions()
    defaults = _defaults()
    published_at = datetime.now(UTC)

    for seed in PERSONA_SEEDS:
        exists = bind.execute(
            sa.select(personas.c.id).where(personas.c.seed_key == seed["seed_key"])
        ).first()
        if exists is not None:
            continue

        persona_id = uuid.uuid4()
        version_id = uuid.uuid4()
        bind.execute(
            personas.insert().values(
                id=persona_id,
                key=seed["key"],
                seed_key=seed["seed_key"],
                scope="system",
                user_id=None,
                name=seed["name"],
                name_normalized=seed["name_normalized"],
                description=seed["description"],
                icon=seed["icon"],
                accent=seed["accent"],
                status="published",
                deleted_at=None,
                current_version_id=version_id,
                forked_from_id=None,
                copyable=True,
                created_by=None,
                updated_by=None,
            )
        )
        bind.execute(
            versions.insert().values(
                id=version_id,
                persona_id=persona_id,
                version=1,
                default_locale="en",
                prompt_template=seed["prompt_template"],
                template_engine="restricted",
                variables_schema={},
                response_language="auto",
                language_notes="",
                generation_config={},
                content_hash=_content_hash(seed["prompt_template"]),
                published_at=published_at,
                created_by=None,
            )
        )

    existing_default = bind.execute(
        sa.select(defaults.c.id).where(defaults.c.scope == "system")
    ).first()
    if existing_default is None:
        general_id = bind.execute(
            sa.select(personas.c.id).where(personas.c.seed_key == "career-general")
        ).scalar_one_or_none()
        if general_id is not None:
            bind.execute(
                defaults.insert().values(
                    id=uuid.uuid4(),
                    scope="system",
                    user_id=None,
                    persona_id=general_id,
                    locked=False,
                    created_by=None,
                )
            )


def remove_builtins(bind: sa.Connection) -> None:
    """Delete only the seeded rows (never an unrelated persona or audit row)."""
    personas = _personas()
    versions = _versions()
    defaults = _defaults()

    persona_ids = list(
        bind.execute(sa.select(personas.c.id).where(personas.c.seed_key.in_(SEED_KEYS))).scalars()
    )
    if not persona_ids:
        return

    version_ids = list(
        bind.execute(
            sa.select(versions.c.id).where(versions.c.persona_id.in_(persona_ids))
        ).scalars()
    )
    if version_ids:
        for table_name in (
            "ai_persona_locales",
            "ai_persona_tool_rules",
            "ai_persona_skill_defaults",
        ):
            table = _child_table(table_name)
            bind.execute(table.delete().where(table.c.version_id.in_(version_ids)))
        bind.execute(versions.delete().where(versions.c.id.in_(version_ids)))

    bind.execute(defaults.delete().where(defaults.c.persona_id.in_(persona_ids)))
    bind.execute(personas.delete().where(personas.c.id.in_(persona_ids)))


def upgrade() -> None:
    seed_builtins(op.get_bind())


def downgrade() -> None:
    remove_builtins(op.get_bind())
