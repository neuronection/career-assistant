"""Career personas schema (plan 87a T1).

Adds the six persona tables (``ai_personas``, ``ai_persona_versions``,
``ai_persona_locales``, ``ai_persona_tool_rules``,
``ai_persona_skill_defaults``, ``ai_persona_defaults``), the skill-pack
locale table, the additive conversation/turn-attribution columns and the
skill-pack scope/activation extension.

Uniqueness is executable on both dialects: nullable composite uniques are
NULL-distinct on PostgreSQL and SQLite, so each rule is a partial unique
index with the same predicate in both ``postgresql_where`` and
``sqlite_where``.

Nothing existing is rewritten: ``resolve_pack`` ignores the new skill-pack
columns (their server defaults preserve the current bank behaviour), and
the new ``ai_generations`` columns stay NULL for old rows.

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "sqlite")

_SCOPE_ALLOWED = "scope IN ('system', 'user')"
_SCOPE_OWNER_ALLOWED = (
    "(scope = 'system' AND user_id IS NULL) OR (scope = 'user' AND user_id IS NOT NULL)"
)
_ACTIVATION_ALLOWED = "activation IN ('always', 'available', 'manual', 'off')"
_RISK_CLASS_ALLOWED = "risk_class IN ('read-only', 'state-changing', 'destructive')"


def _partial_unique(name: str, table: str, columns: list[str], where: str) -> None:
    op.create_index(
        name,
        table,
        columns,
        unique=True,
        postgresql_where=sa.text(where),
        sqlite_where=sa.text(where),
    )


def upgrade() -> None:
    op.create_table(
        "ai_personas",
        sa.Column("key", sa.String(length=80), nullable=False),
        sa.Column("seed_key", sa.String(length=200), nullable=True),
        sa.Column("scope", sa.String(length=10), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("name_normalized", sa.String(length=120), nullable=False),
        sa.Column(
            "description", sa.String(length=160), nullable=False, server_default=sa.text("''")
        ),
        sa.Column("icon", sa.String(length=40), nullable=False, server_default="sparkles"),
        sa.Column("accent", sa.String(length=20), nullable=False, server_default="neutral"),
        sa.Column("status", sa.String(length=12), nullable=False, server_default="published"),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("current_version_id", sa.Uuid(), nullable=True),
        sa.Column("forked_from_id", sa.Uuid(), nullable=True),
        sa.Column("copyable", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.Uuid(), nullable=True),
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
        sa.CheckConstraint(_SCOPE_ALLOWED, name=op.f("ck_ai_personas_scope_allowed")),
        sa.CheckConstraint(_SCOPE_OWNER_ALLOWED, name=op.f("ck_ai_personas_scope_owner_allowed")),
        sa.CheckConstraint(
            "key <> '' AND name_normalized <> ''",
            name=op.f("ck_ai_personas_key_name_nonempty"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_ai_personas_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["forked_from_id"],
            ["ai_personas.id"],
            name=op.f("fk_ai_personas_forked_from_id_ai_personas"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_ai_personas_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_ai_personas_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_personas")),
    )
    _partial_unique(
        "uq_ai_personas_user_key",
        "ai_personas",
        ["user_id", "key"],
        "scope = 'user' AND deleted_at IS NULL",
    )
    _partial_unique(
        "uq_ai_personas_system_key",
        "ai_personas",
        ["key"],
        "scope = 'system' AND deleted_at IS NULL",
    )
    _partial_unique(
        "uq_ai_personas_user_name",
        "ai_personas",
        ["user_id", "name_normalized"],
        "scope = 'user' AND deleted_at IS NULL",
    )
    _partial_unique(
        "uq_ai_personas_system_name",
        "ai_personas",
        ["name_normalized"],
        "scope = 'system' AND deleted_at IS NULL",
    )
    _partial_unique(
        "uq_ai_personas_seed_key",
        "ai_personas",
        ["seed_key"],
        "seed_key IS NOT NULL",
    )
    op.create_index("ix_ai_personas_user_status", "ai_personas", ["user_id", "status"])
    op.create_index("ix_ai_personas_scope_status", "ai_personas", ["scope", "status"])

    op.create_table(
        "ai_persona_versions",
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("default_locale", sa.String(length=20), nullable=False, server_default="en"),
        sa.Column("prompt_template", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column(
            "template_engine",
            sa.String(length=20),
            nullable=False,
            server_default="restricted",
        ),
        sa.Column("variables_schema", _JSON, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("response_language", sa.String(length=20), nullable=False, server_default="auto"),
        sa.Column("language_notes", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("generation_config", _JSON, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_ai_persona_versions_version_positive")),
        sa.CheckConstraint(
            "template_engine IN ('restricted', 'jinja_sandboxed')",
            name=op.f("ck_ai_persona_versions_template_engine_allowed"),
        ),
        sa.CheckConstraint(
            "response_language = 'auto' OR length(response_language) BETWEEN 2 AND 20",
            name=op.f("ck_ai_persona_versions_response_language_allowed"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_ai_persona_versions_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["ai_personas.id"],
            name=op.f("fk_ai_persona_versions_persona_id_ai_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_persona_versions")),
        sa.UniqueConstraint("persona_id", "version", name="uq_ai_persona_versions_persona_version"),
    )

    op.create_table(
        "ai_persona_locales",
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("locale", sa.String(length=20), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column(
            "description", sa.String(length=160), nullable=False, server_default=sa.text("''")
        ),
        sa.Column("language_notes", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("prompt_template", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=12), nullable=False, server_default="published"),
        sa.Column("source", sa.String(length=10), nullable=False, server_default="authored"),
        sa.Column("source_hash", sa.String(length=64), nullable=False),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("revision >= 1", name=op.f("ck_ai_persona_locales_revision_positive")),
        sa.CheckConstraint(
            "source IN ('authored', 'machine')",
            name=op.f("ck_ai_persona_locales_source_allowed"),
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'published', 'superseded')",
            name=op.f("ck_ai_persona_locales_status_allowed"),
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["users.id"],
            name=op.f("fk_ai_persona_locales_reviewed_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["ai_persona_versions.id"],
            name=op.f("fk_ai_persona_locales_version_id_ai_persona_versions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_persona_locales")),
        sa.UniqueConstraint(
            "version_id",
            "locale",
            "revision",
            name="uq_ai_persona_locales_version_locale_revision",
        ),
    )
    op.create_index(
        "ix_ai_persona_locales_version_locale",
        "ai_persona_locales",
        ["version_id", "locale"],
    )

    op.create_table(
        "ai_persona_tool_rules",
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("tool_key", sa.String(length=200), nullable=False),
        sa.Column("mode", sa.String(length=10), nullable=False, server_default="inherit"),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "mode IN ('inherit', 'allow', 'deny')",
            name=op.f("ck_ai_persona_tool_rules_mode_allowed"),
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["ai_persona_versions.id"],
            name=op.f("fk_ai_persona_tool_rules_version_id_ai_persona_versions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_persona_tool_rules")),
        sa.UniqueConstraint("version_id", "tool_key", name="uq_ai_persona_tool_rules_version_tool"),
    )

    op.create_table(
        "ai_persona_skill_defaults",
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("skill_key", sa.String(length=80), nullable=False),
        sa.Column("skill_version_id", sa.Uuid(), nullable=True),
        sa.Column("activation", sa.String(length=10), nullable=False, server_default="off"),
        sa.Column("variables", _JSON, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            _ACTIVATION_ALLOWED,
            name=op.f("ck_ai_persona_skill_defaults_activation_allowed"),
        ),
        sa.ForeignKeyConstraint(
            ["skill_version_id"],
            ["ai_skill_packs.id"],
            name=op.f("fk_ai_persona_skill_defaults_skill_version_id_ai_skill_packs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["ai_persona_versions.id"],
            name=op.f("fk_ai_persona_skill_defaults_version_id_ai_persona_versions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_persona_skill_defaults")),
        sa.UniqueConstraint(
            "version_id", "skill_key", name="uq_ai_persona_skill_defaults_version_skill"
        ),
    )
    op.create_index(
        "ix_ai_persona_skill_defaults_version_priority",
        "ai_persona_skill_defaults",
        ["version_id", "priority"],
    )

    op.create_table(
        "ai_persona_defaults",
        sa.Column("scope", sa.String(length=10), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("locked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(_SCOPE_ALLOWED, name=op.f("ck_ai_persona_defaults_scope_allowed")),
        sa.CheckConstraint(
            _SCOPE_OWNER_ALLOWED, name=op.f("ck_ai_persona_defaults_scope_owner_allowed")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_ai_persona_defaults_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["ai_personas.id"],
            name=op.f("fk_ai_persona_defaults_persona_id_ai_personas"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_ai_persona_defaults_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_persona_defaults")),
    )
    _partial_unique(
        "uq_ai_persona_defaults_user_id",
        "ai_persona_defaults",
        ["user_id"],
        "user_id IS NOT NULL",
    )
    _partial_unique(
        "uq_ai_persona_defaults_system_scope",
        "ai_persona_defaults",
        ["scope"],
        "scope = 'system'",
    )

    op.create_table(
        "ai_skill_pack_locales",
        sa.Column("pack_id", sa.Uuid(), nullable=False),
        sa.Column("locale", sa.String(length=20), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=12), nullable=False, server_default="published"),
        sa.Column("source", sa.String(length=10), nullable=False, server_default="authored"),
        sa.Column("source_hash", sa.String(length=64), nullable=False),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "revision >= 1", name=op.f("ck_ai_skill_pack_locales_revision_positive")
        ),
        sa.CheckConstraint(
            "source IN ('authored', 'machine')",
            name=op.f("ck_ai_skill_pack_locales_source_allowed"),
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'published', 'superseded')",
            name=op.f("ck_ai_skill_pack_locales_status_allowed"),
        ),
        sa.ForeignKeyConstraint(
            ["pack_id"],
            ["ai_skill_packs.id"],
            name=op.f("fk_ai_skill_pack_locales_pack_id_ai_skill_packs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["users.id"],
            name=op.f("fk_ai_skill_pack_locales_reviewed_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_skill_pack_locales")),
        sa.UniqueConstraint(
            "pack_id",
            "locale",
            "revision",
            name="uq_ai_skill_pack_locales_pack_locale_revision",
        ),
    )

    # Conversation pin (plan 87a §5.2).
    with op.batch_alter_table("chat_sessions") as batch:
        batch.add_column(sa.Column("persona_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("persona_locale", sa.String(length=20), nullable=True))
        batch.create_foreign_key(
            "fk_chat_sessions_persona_id_ai_personas",
            "ai_personas",
            ["persona_id"],
            ["id"],
            ondelete="SET NULL",
        )
    op.create_index("ix_chat_sessions_persona_id", "chat_sessions", ["persona_id"])

    # HITL card attribution (plan 87a §5.2).
    with op.batch_alter_table("profile_proposals") as batch:
        batch.add_column(sa.Column("persona_version_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("persona_locale", sa.String(length=20), nullable=True))
        batch.add_column(sa.Column("persona_locale_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("variable_snapshot", _JSON, nullable=True))
        batch.add_column(sa.Column("bound_tool_keys", _JSON, nullable=True))
        batch.create_foreign_key(
            "fk_profile_proposals_persona_version_id_ai_persona_versions",
            "ai_persona_versions",
            ["persona_version_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_foreign_key(
            "fk_profile_proposals_persona_locale_id_ai_persona_locales",
            "ai_persona_locales",
            ["persona_locale_id"],
            ["id"],
            ondelete="SET NULL",
        )

    # Turn ledger attribution: plain ids, no FKs (the ledger outlives rows).
    with op.batch_alter_table("ai_generations") as batch:
        batch.add_column(sa.Column("persona_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("persona_version_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("persona_locale", sa.String(length=20), nullable=True))
        batch.add_column(sa.Column("persona_locale_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("prompt_hash", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("skill_version_ids", _JSON, nullable=True))
        batch.add_column(sa.Column("bound_tool_keys", _JSON, nullable=True))
        batch.add_column(sa.Column("tool_policy_hash", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("fallback_from", sa.String(length=40), nullable=True))
        batch.add_column(sa.Column("fallback_to", sa.String(length=40), nullable=True))

    # Skill-pack extension (plan 87a §5.3): server defaults preserve the
    # existing bank behaviour for every pre-existing row.
    with op.batch_alter_table("ai_skill_packs") as batch:
        batch.add_column(
            sa.Column("scope", sa.String(length=10), nullable=False, server_default="system")
        )
        batch.add_column(sa.Column("user_id", sa.Uuid(), nullable=True))
        batch.add_column(
            sa.Column("default_locale", sa.String(length=20), nullable=False, server_default="en")
        )
        batch.add_column(
            sa.Column("activation", sa.String(length=10), nullable=False, server_default="off")
        )
        batch.add_column(
            sa.Column("tool_keys", _JSON, nullable=False, server_default=sa.text("'[]'"))
        )
        batch.add_column(
            sa.Column("variables_schema", _JSON, nullable=False, server_default=sa.text("'{}'"))
        )
        batch.add_column(
            sa.Column(
                "risk_class", sa.String(length=20), nullable=False, server_default="read-only"
            )
        )
        batch.add_column(sa.Column("priority", sa.Integer(), nullable=False, server_default="0"))
        batch.create_check_constraint("scope_allowed", _SCOPE_ALLOWED)
        batch.create_check_constraint("scope_owner_allowed", _SCOPE_OWNER_ALLOWED)
        batch.create_check_constraint("activation_allowed", _ACTIVATION_ALLOWED)
        batch.create_check_constraint("risk_class_allowed", _RISK_CLASS_ALLOWED)
        batch.create_foreign_key(
            "fk_ai_skill_packs_user_id_users",
            "users",
            ["user_id"],
            ["id"],
            ondelete="CASCADE",
        )
    _partial_unique(
        "uq_ai_skill_packs_user_key_version",
        "ai_skill_packs",
        ["user_id", "key", "version"],
        "scope = 'user'",
    )


def downgrade() -> None:
    op.drop_index("uq_ai_skill_packs_user_key_version", table_name="ai_skill_packs")
    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("ai_skill_packs", recreate="always") as batch:
            batch.drop_constraint("fk_ai_skill_packs_user_id_users", type_="foreignkey")
            batch.drop_constraint("scope_allowed", type_="check")
            batch.drop_constraint("scope_owner_allowed", type_="check")
            batch.drop_constraint("activation_allowed", type_="check")
            batch.drop_constraint("risk_class_allowed", type_="check")
            for column in (
                "priority",
                "risk_class",
                "variables_schema",
                "tool_keys",
                "activation",
                "default_locale",
                "user_id",
                "scope",
            ):
                batch.drop_column(column)
    else:
        op.drop_constraint("fk_ai_skill_packs_user_id_users", "ai_skill_packs", type_="foreignkey")
        op.drop_constraint(op.f("ck_ai_skill_packs_scope_allowed"), "ai_skill_packs", type_="check")
        op.drop_constraint(
            op.f("ck_ai_skill_packs_scope_owner_allowed"), "ai_skill_packs", type_="check"
        )
        op.drop_constraint(
            op.f("ck_ai_skill_packs_activation_allowed"), "ai_skill_packs", type_="check"
        )
        op.drop_constraint(
            op.f("ck_ai_skill_packs_risk_class_allowed"), "ai_skill_packs", type_="check"
        )
        for column in (
            "priority",
            "risk_class",
            "variables_schema",
            "tool_keys",
            "activation",
            "default_locale",
            "user_id",
            "scope",
        ):
            op.drop_column("ai_skill_packs", column)

    with op.batch_alter_table("ai_generations") as batch:
        for column in (
            "fallback_to",
            "fallback_from",
            "tool_policy_hash",
            "bound_tool_keys",
            "skill_version_ids",
            "prompt_hash",
            "persona_locale_id",
            "persona_locale",
            "persona_version_id",
            "persona_id",
        ):
            batch.drop_column(column)

    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("profile_proposals", recreate="always") as batch:
            batch.drop_constraint(
                "fk_profile_proposals_persona_version_id_ai_persona_versions",
                type_="foreignkey",
            )
            batch.drop_constraint(
                "fk_profile_proposals_persona_locale_id_ai_persona_locales",
                type_="foreignkey",
            )
            for column in (
                "bound_tool_keys",
                "variable_snapshot",
                "persona_locale_id",
                "persona_locale",
                "persona_version_id",
            ):
                batch.drop_column(column)
        with op.batch_alter_table("chat_sessions", recreate="always") as batch:
            batch.drop_index("ix_chat_sessions_persona_id")
            batch.drop_constraint("fk_chat_sessions_persona_id_ai_personas", type_="foreignkey")
            batch.drop_column("persona_locale")
            batch.drop_column("persona_id")
    else:
        op.drop_constraint(
            "fk_profile_proposals_persona_version_id_ai_persona_versions",
            "profile_proposals",
            type_="foreignkey",
        )
        op.drop_constraint(
            "fk_profile_proposals_persona_locale_id_ai_persona_locales",
            "profile_proposals",
            type_="foreignkey",
        )
        for column in (
            "bound_tool_keys",
            "variable_snapshot",
            "persona_locale_id",
            "persona_locale",
            "persona_version_id",
        ):
            op.drop_column("profile_proposals", column)
        op.drop_index("ix_chat_sessions_persona_id", table_name="chat_sessions")
        op.drop_constraint(
            "fk_chat_sessions_persona_id_ai_personas",
            "chat_sessions",
            type_="foreignkey",
        )
        op.drop_column("chat_sessions", "persona_locale")
        op.drop_column("chat_sessions", "persona_id")

    op.drop_table("ai_skill_pack_locales")
    op.drop_table("ai_persona_defaults")
    op.drop_index(
        "ix_ai_persona_skill_defaults_version_priority",
        table_name="ai_persona_skill_defaults",
    )
    op.drop_table("ai_persona_skill_defaults")
    op.drop_table("ai_persona_tool_rules")
    op.drop_index("ix_ai_persona_locales_version_locale", table_name="ai_persona_locales")
    op.drop_table("ai_persona_locales")
    op.drop_table("ai_persona_versions")
    op.drop_table("ai_personas")
