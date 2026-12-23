"""Persona admin drafts, contract limits and seed/icon normalization.

Adds ``ai_persona_drafts`` (one staging row per system persona: identity,
media, revision and staged immutable version pointer), aligns column lengths
and CHECK constraints with the persona contract (name 40, description 120,
locale code 35, locale name/description 40/120, prompt 8192, response
language 35), normalizes legacy overlong/invalid rows (documented one-way
policy), normalizes the built-in seed icons/accents and backfills draft rows
for personas that already carried an unpublished working version.

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-15
"""

from __future__ import annotations

import re
import unicodedata
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "sqlite")

ICONS = (
    "sparkles",
    "compass",
    "briefcase",
    "graduation-cap",
    "heart-pulse",
    "search",
    "focus",
    "book-open",
    "message-circle",
    "wand",
)
ACCENTS = ("primary", "ai", "success", "warning", "neutral")
SEED_ICON_FIXES = {"mic": "message-circle", "file-text": "book-open"}
SEED_ACCENT_FIXES = {"teal": "ai", "amber": "warning"}


def _normalize_name(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _slugify(value: str) -> str:
    text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")[:64].strip("-")
    if len(slug) < 2:
        slug = (slug + "-persona") if slug else "persona"
    return slug


def _clean_icon(value: str | None) -> str:
    if value in ICONS:
        return value
    return SEED_ICON_FIXES.get(value or "", "sparkles")


def _clean_accent(value: str | None) -> str:
    if value in ACCENTS:
        return value
    return SEED_ACCENT_FIXES.get(value or "", "neutral")


def _normalize_rows() -> None:
    bind = op.get_bind()
    personas = sa.table(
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
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    rows = bind.execute(
        sa.select(
            personas.c.id,
            personas.c.key,
            personas.c.scope,
            personas.c.user_id,
            personas.c.name,
            personas.c.description,
            personas.c.icon,
            personas.c.accent,
            personas.c.created_at,
        ).order_by(personas.c.created_at, personas.c.id)
    ).all()
    used_names: dict[tuple[str, object], set[str]] = {}
    used_keys: dict[tuple[str, object], set[str]] = {}
    for row in rows:
        name = (row.name or "").strip()[:40] or "Persona"
        normalized = _normalize_name(name) or "persona"
        owner = row.user_id if row.scope == "user" else None
        names = used_names.setdefault((row.scope, owner), set())
        base = name
        index = 2
        while normalized in names:
            suffix = f" {index}"
            name = f"{base[: 40 - len(suffix)]}{suffix}"
            normalized = _normalize_name(name) or f"persona-{index}"
            index += 1
        names.add(normalized)
        key = row.key or _slugify(name)
        if not re.fullmatch(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$", key) or not (
            2 <= len(key) <= 64
        ):
            key = _slugify(name)
        keys = used_keys.setdefault((row.scope, owner), set())
        base_key = key
        key_index = 2
        while key in keys:
            suffix = f"-{key_index}"
            key = f"{base_key[: 64 - len(suffix)].rstrip('-')}{suffix}"
            key_index += 1
        keys.add(key)
        bind.execute(
            personas.update()
            .where(personas.c.id == row.id)
            .values(
                key=key,
                name=name,
                name_normalized=normalized,
                description=(row.description or "")[:120],
                icon=_clean_icon(row.icon),
                accent=_clean_accent(row.accent),
            )
        )

    versions = sa.table(
        "ai_persona_versions",
        sa.column("id", sa.Uuid()),
        sa.column("default_locale", sa.String()),
        sa.column("response_language", sa.String()),
        sa.column("prompt_template", sa.Text()),
    )
    for row in bind.execute(
        sa.select(
            versions.c.id,
            versions.c.default_locale,
            versions.c.response_language,
            versions.c.prompt_template,
        )
    ).all():
        bind.execute(
            versions.update()
            .where(versions.c.id == row.id)
            .values(
                default_locale=(row.default_locale or "en")[:35],
                response_language=(row.response_language or "auto")[:35],
                prompt_template=(row.prompt_template or "")[:8192],
            )
        )

    locales = sa.table(
        "ai_persona_locales",
        sa.column("id", sa.Uuid()),
        sa.column("locale", sa.String()),
        sa.column("name", sa.String()),
        sa.column("description", sa.String()),
        sa.column("language_notes", sa.String()),
    )
    for row in bind.execute(
        sa.select(
            locales.c.id,
            locales.c.locale,
            locales.c.name,
            locales.c.description,
            locales.c.language_notes,
        )
    ).all():
        bind.execute(
            locales.update()
            .where(locales.c.id == row.id)
            .values(
                locale=(row.locale or "en")[:35],
                name=(row.name or "Persona")[:40],
                description=(row.description or "")[:120],
                language_notes=(row.language_notes or "")[:500],
            )
        )

    # Built-in seeds carried non-contract icons/accents; normalize exact seed
    # keys as well as any other invalid row (already covered above).
    seed_fixes = (
        ("career-interview-coach", "message-circle", "ai"),
        ("career-cv-editor", "book-open", "warning"),
        ("career-general", "sparkles", "neutral"),
    )
    for seed_key, icon, accent in seed_fixes:
        bind.execute(
            personas.update()
            .where(personas.c.seed_key == seed_key)
            .values(icon=icon, accent=accent)
        )


def _backfill_drafts() -> None:
    bind = op.get_bind()
    personas = sa.table(
        "ai_personas",
        sa.column("id", sa.Uuid()),
        sa.column("name", sa.String()),
        sa.column("name_normalized", sa.String()),
        sa.column("description", sa.String()),
        sa.column("icon", sa.String()),
        sa.column("accent", sa.String()),
        sa.column("avatar", _JSON),
        sa.column("tags", _JSON),
    )
    versions = sa.table(
        "ai_persona_versions",
        sa.column("id", sa.Uuid()),
        sa.column("persona_id", sa.Uuid()),
        sa.column("version", sa.Integer()),
        sa.column("published_at", sa.DateTime(timezone=True)),
    )
    drafts = sa.table(
        "ai_persona_drafts",
        sa.column("id", sa.Uuid()),
        sa.column("persona_id", sa.Uuid()),
        sa.column("revision", sa.Integer()),
        sa.column("name", sa.String()),
        sa.column("name_normalized", sa.String()),
        sa.column("description", sa.String()),
        sa.column("icon", sa.String()),
        sa.column("accent", sa.String()),
        sa.column("avatar", _JSON),
        sa.column("tags", _JSON),
        sa.column("version_id", sa.Uuid()),
        sa.column("updated_by", sa.Uuid()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    now = datetime.now(UTC)
    for persona in bind.execute(
        sa.select(
            personas.c.id,
            personas.c.name,
            personas.c.name_normalized,
            personas.c.description,
            personas.c.icon,
            personas.c.accent,
            personas.c.avatar,
            personas.c.tags,
        )
    ).all():
        latest_unpublished = bind.execute(
            sa.select(versions.c.id)
            .where(
                versions.c.persona_id == persona.id,
                versions.c.published_at.is_(None),
            )
            .order_by(versions.c.version.desc())
            .limit(1)
        ).scalar_one_or_none()
        if latest_unpublished is None:
            continue
        existing = bind.execute(
            sa.select(drafts.c.id).where(drafts.c.persona_id == persona.id)
        ).first()
        if existing is not None:
            continue
        bind.execute(
            drafts.insert().values(
                id=uuid.uuid4(),
                persona_id=persona.id,
                revision=1,
                name=persona.name,
                name_normalized=persona.name_normalized,
                description=persona.description,
                icon=persona.icon,
                accent=persona.accent,
                avatar=persona.avatar,
                tags=persona.tags if persona.tags is not None else [],
                version_id=latest_unpublished,
                updated_by=None,
                created_at=now,
                updated_at=now,
            )
        )


def upgrade() -> None:
    _normalize_rows()

    op.create_table(
        "ai_persona_drafts",
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("name", sa.String(length=40), nullable=False),
        sa.Column("name_normalized", sa.String(length=120), nullable=False),
        sa.Column(
            "description", sa.String(length=120), nullable=False, server_default=sa.text("''")
        ),
        sa.Column("icon", sa.String(length=40), nullable=False, server_default="sparkles"),
        sa.Column("accent", sa.String(length=20), nullable=False, server_default="neutral"),
        sa.Column("avatar", _JSON, nullable=True),
        sa.Column("tags", _JSON, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("version_id", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("revision >= 1", name=op.f("ck_ai_persona_drafts_revision_positive")),
        sa.CheckConstraint(
            "name <> '' AND name_normalized <> ''",
            name=op.f("ck_ai_persona_drafts_name_nonempty"),
        ),
        sa.CheckConstraint(
            "length(name) BETWEEN 1 AND 40", name=op.f("ck_ai_persona_drafts_name_length")
        ),
        sa.CheckConstraint(
            "length(description) <= 120",
            name=op.f("ck_ai_persona_drafts_description_length"),
        ),
        sa.CheckConstraint(
            "icon IN (" + ", ".join(repr(value) for value in ICONS) + ")",
            name=op.f("ck_ai_persona_drafts_icon_allowed"),
        ),
        sa.CheckConstraint(
            "accent IN (" + ", ".join(repr(value) for value in ACCENTS) + ")",
            name=op.f("ck_ai_persona_drafts_accent_allowed"),
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["ai_personas.id"],
            name=op.f("fk_ai_persona_drafts_persona_id_ai_personas"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_ai_persona_drafts_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["ai_persona_versions.id"],
            name=op.f("fk_ai_persona_drafts_version_id_ai_persona_versions"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_persona_drafts")),
        sa.UniqueConstraint("persona_id", name="uq_ai_persona_drafts_persona_id"),
    )

    _backfill_drafts()

    sqlite = op.get_bind().dialect.name == "sqlite"
    if sqlite:
        with op.batch_alter_table("ai_personas", recreate="always") as batch:
            batch.alter_column("key", type_=sa.String(64), existing_type=sa.String(80))
            batch.alter_column("name", type_=sa.String(40), existing_type=sa.String(80))
            batch.alter_column("description", type_=sa.String(120), existing_type=sa.String(160))
            batch.create_check_constraint("key_length", "length(key) BETWEEN 2 AND 64")
            batch.create_check_constraint("name_length", "length(name) BETWEEN 1 AND 40")
            batch.create_check_constraint("description_length", "length(description) <= 120")
            batch.create_check_constraint(
                "icon_allowed", "icon IN (" + ", ".join(repr(v) for v in ICONS) + ")"
            )
            batch.create_check_constraint(
                "accent_allowed", "accent IN (" + ", ".join(repr(v) for v in ACCENTS) + ")"
            )
        with op.batch_alter_table("ai_persona_versions", recreate="always") as batch:
            batch.alter_column("default_locale", type_=sa.String(35), existing_type=sa.String(20))
            batch.alter_column(
                "response_language", type_=sa.String(35), existing_type=sa.String(20)
            )
            batch.drop_constraint("response_language_allowed", type_="check")
            batch.create_check_constraint(
                "response_language_allowed",
                "response_language = 'auto' OR length(response_language) BETWEEN 2 AND 35",
            )
            batch.create_check_constraint(
                "default_locale_length", "length(default_locale) BETWEEN 2 AND 35"
            )
            batch.create_check_constraint("prompt_length", "length(prompt_template) <= 8192")
            batch.create_check_constraint("language_notes_length", "length(language_notes) <= 500")
        with op.batch_alter_table("ai_persona_locales", recreate="always") as batch:
            batch.alter_column("locale", type_=sa.String(35), existing_type=sa.String(20))
            batch.alter_column("name", type_=sa.String(40), existing_type=sa.String(80))
            batch.alter_column("description", type_=sa.String(120), existing_type=sa.String(160))
            batch.create_check_constraint("locale_length", "length(locale) BETWEEN 2 AND 35")
            batch.create_check_constraint("name_length", "length(name) BETWEEN 1 AND 40")
            batch.create_check_constraint("description_length", "length(description) <= 120")
            batch.create_check_constraint("language_notes_length", "length(language_notes) <= 500")
    else:
        op.alter_column("ai_personas", "key", type_=sa.String(64), existing_type=sa.String(80))
        op.alter_column("ai_personas", "name", type_=sa.String(40), existing_type=sa.String(80))
        op.alter_column(
            "ai_personas",
            "description",
            type_=sa.String(120),
            existing_type=sa.String(160),
        )
        op.create_check_constraint("key_length", "ai_personas", "length(key) BETWEEN 2 AND 64")
        op.create_check_constraint("name_length", "ai_personas", "length(name) BETWEEN 1 AND 40")
        op.create_check_constraint(
            "description_length", "ai_personas", "length(description) <= 120"
        )
        op.create_check_constraint(
            "icon_allowed",
            "ai_personas",
            "icon IN (" + ", ".join(repr(v) for v in ICONS) + ")",
        )
        op.create_check_constraint(
            "accent_allowed",
            "ai_personas",
            "accent IN (" + ", ".join(repr(v) for v in ACCENTS) + ")",
        )
        op.alter_column(
            "ai_persona_versions",
            "default_locale",
            type_=sa.String(35),
            existing_type=sa.String(20),
        )
        op.alter_column(
            "ai_persona_versions",
            "response_language",
            type_=sa.String(35),
            existing_type=sa.String(20),
        )
        op.drop_constraint(
            op.f("ck_ai_persona_versions_response_language_allowed"),
            "ai_persona_versions",
            type_="check",
        )
        op.create_check_constraint(
            "response_language_allowed",
            "ai_persona_versions",
            "response_language = 'auto' OR length(response_language) BETWEEN 2 AND 35",
        )
        op.create_check_constraint(
            "default_locale_length",
            "ai_persona_versions",
            "length(default_locale) BETWEEN 2 AND 35",
        )
        op.create_check_constraint(
            "prompt_length", "ai_persona_versions", "length(prompt_template) <= 8192"
        )
        op.create_check_constraint(
            "language_notes_length",
            "ai_persona_versions",
            "length(language_notes) <= 500",
        )
        op.alter_column(
            "ai_persona_locales", "locale", type_=sa.String(35), existing_type=sa.String(20)
        )
        op.alter_column(
            "ai_persona_locales", "name", type_=sa.String(40), existing_type=sa.String(80)
        )
        op.alter_column(
            "ai_persona_locales",
            "description",
            type_=sa.String(120),
            existing_type=sa.String(160),
        )
        op.create_check_constraint(
            "locale_length", "ai_persona_locales", "length(locale) BETWEEN 2 AND 35"
        )
        op.create_check_constraint(
            "name_length", "ai_persona_locales", "length(name) BETWEEN 1 AND 40"
        )
        op.create_check_constraint(
            "description_length", "ai_persona_locales", "length(description) <= 120"
        )
        op.create_check_constraint(
            "language_notes_length",
            "ai_persona_locales",
            "length(language_notes) <= 500",
        )


def _truncate_for_downgrade() -> None:
    bind = op.get_bind()
    versions = sa.table(
        "ai_persona_versions",
        sa.column("id", sa.Uuid()),
        sa.column("default_locale", sa.String()),
        sa.column("response_language", sa.String()),
    )
    for row in bind.execute(
        sa.select(versions.c.id, versions.c.default_locale, versions.c.response_language)
    ).all():
        bind.execute(
            versions.update()
            .where(versions.c.id == row.id)
            .values(
                default_locale=(row.default_locale or "en")[:20],
                response_language=(row.response_language or "auto")[:20],
            )
        )
    locales = sa.table(
        "ai_persona_locales", sa.column("id", sa.Uuid()), sa.column("locale", sa.String())
    )
    for row in bind.execute(sa.select(locales.c.id, locales.c.locale)).all():
        if row.locale and len(row.locale) > 20:
            bind.execute(
                locales.update().where(locales.c.id == row.id).values(locale=row.locale[:20])
            )
    # Prompt and language_notes had no CHECK before; only widths changed.
    bind.execute(
        sa.text(
            "UPDATE ai_personas SET name = substr(name, 1, 80), "
            "description = substr(description, 1, 160)"
        )
    )
    bind.execute(
        sa.text(
            "UPDATE ai_persona_locales SET name = substr(name, 1, 80), "
            "description = substr(description, 1, 160)"
        )
    )


def downgrade() -> None:
    _truncate_for_downgrade()
    sqlite = op.get_bind().dialect.name == "sqlite"
    if sqlite:
        with op.batch_alter_table("ai_persona_locales", recreate="always") as batch:
            batch.drop_constraint("language_notes_length", type_="check")
            batch.drop_constraint("description_length", type_="check")
            batch.drop_constraint("name_length", type_="check")
            batch.drop_constraint("locale_length", type_="check")
            batch.alter_column("description", type_=sa.String(160), existing_type=sa.String(120))
            batch.alter_column("name", type_=sa.String(80), existing_type=sa.String(40))
            batch.alter_column("locale", type_=sa.String(20), existing_type=sa.String(35))
        with op.batch_alter_table("ai_persona_versions", recreate="always") as batch:
            batch.drop_constraint("language_notes_length", type_="check")
            batch.drop_constraint("prompt_length", type_="check")
            batch.drop_constraint("default_locale_length", type_="check")
            batch.drop_constraint("response_language_allowed", type_="check")
            batch.create_check_constraint(
                "response_language_allowed",
                "response_language = 'auto' OR length(response_language) BETWEEN 2 AND 20",
            )
            batch.alter_column(
                "response_language", type_=sa.String(20), existing_type=sa.String(35)
            )
            batch.alter_column("default_locale", type_=sa.String(20), existing_type=sa.String(35))
        with op.batch_alter_table("ai_personas", recreate="always") as batch:
            batch.drop_constraint("accent_allowed", type_="check")
            batch.drop_constraint("icon_allowed", type_="check")
            batch.drop_constraint("description_length", type_="check")
            batch.drop_constraint("name_length", type_="check")
            batch.drop_constraint("key_length", type_="check")
            batch.alter_column("description", type_=sa.String(160), existing_type=sa.String(120))
            batch.alter_column("name", type_=sa.String(80), existing_type=sa.String(40))
            batch.alter_column("key", type_=sa.String(80), existing_type=sa.String(64))
    else:
        op.drop_constraint(
            op.f("ck_ai_persona_locales_language_notes_length"),
            "ai_persona_locales",
            type_="check",
        )
        op.drop_constraint(
            op.f("ck_ai_persona_locales_description_length"),
            "ai_persona_locales",
            type_="check",
        )
        op.drop_constraint(
            op.f("ck_ai_persona_locales_name_length"), "ai_persona_locales", type_="check"
        )
        op.drop_constraint(
            op.f("ck_ai_persona_locales_locale_length"), "ai_persona_locales", type_="check"
        )
        op.alter_column(
            "ai_persona_locales",
            "description",
            type_=sa.String(160),
            existing_type=sa.String(120),
        )
        op.alter_column(
            "ai_persona_locales", "name", type_=sa.String(80), existing_type=sa.String(40)
        )
        op.alter_column(
            "ai_persona_locales", "locale", type_=sa.String(20), existing_type=sa.String(35)
        )
        op.drop_constraint(
            op.f("ck_ai_persona_versions_language_notes_length"),
            "ai_persona_versions",
            type_="check",
        )
        op.drop_constraint(
            op.f("ck_ai_persona_versions_prompt_length"),
            "ai_persona_versions",
            type_="check",
        )
        op.drop_constraint(
            op.f("ck_ai_persona_versions_default_locale_length"),
            "ai_persona_versions",
            type_="check",
        )
        op.drop_constraint(
            op.f("ck_ai_persona_versions_response_language_allowed"),
            "ai_persona_versions",
            type_="check",
        )
        op.create_check_constraint(
            "response_language_allowed",
            "ai_persona_versions",
            "response_language = 'auto' OR length(response_language) BETWEEN 2 AND 20",
        )
        op.alter_column(
            "ai_persona_versions",
            "response_language",
            type_=sa.String(20),
            existing_type=sa.String(35),
        )
        op.alter_column(
            "ai_persona_versions",
            "default_locale",
            type_=sa.String(20),
            existing_type=sa.String(35),
        )
        op.drop_constraint(op.f("ck_ai_personas_accent_allowed"), "ai_personas", type_="check")
        op.drop_constraint(op.f("ck_ai_personas_icon_allowed"), "ai_personas", type_="check")
        op.drop_constraint(op.f("ck_ai_personas_description_length"), "ai_personas", type_="check")
        op.drop_constraint(op.f("ck_ai_personas_name_length"), "ai_personas", type_="check")
        op.drop_constraint(op.f("ck_ai_personas_key_length"), "ai_personas", type_="check")
        op.alter_column(
            "ai_personas",
            "description",
            type_=sa.String(160),
            existing_type=sa.String(120),
        )
        op.alter_column("ai_personas", "name", type_=sa.String(80), existing_type=sa.String(40))
        op.alter_column("ai_personas", "key", type_=sa.String(80), existing_type=sa.String(64))
    op.drop_table("ai_persona_drafts")
