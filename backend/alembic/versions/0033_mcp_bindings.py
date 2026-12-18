"""MCP client bindings, grants, epoch/replay/revocation and legacy token fold
(plan 258 T3.2 / ADR-0088).

Creates the product-owned binding schema and folds ``mcp_tokens`` rows into
``mcp_client_bindings`` + ``mcp_client_grants`` preserving the SHA-256 hash,
owner binding, label, lifecycle lineage and closed scopes (``read`` ->
``career.read``, ``write`` -> ``career.propose``). Every migrated grant is
marked ``legacy_local_only=True``. The downgrade restores ``mcp_tokens``
byte-for-byte in shape (including hashes, scopes inverted back to legacy
``read``/``write`` and rotation/revocation lineage) so a rolled-back process
keeps serving the same plaintext tokens.

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-18
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "sqlite")


def _map_scopes_up(raw) -> list[str]:
    if isinstance(raw, str):
        import json

        try:
            raw = json.loads(raw)
        except ValueError:
            raw = []
    values = list(raw or [])
    mapped: list[str] = []
    for value in values:
        target = {"read": "career.read", "write": "career.propose"}.get(str(value), str(value))
        if target in ("career.read", "career.propose") and target not in mapped:
            mapped.append(target)
    if "career.read" not in mapped:
        mapped.insert(0, "career.read")
    return mapped


def _map_scopes_down(raw) -> list[str]:
    if isinstance(raw, str):
        import json

        try:
            raw = json.loads(raw)
        except ValueError:
            raw = []
    values = list(raw or [])
    mapped: list[str] = []
    for value in values:
        target = {"career.read": "read", "career.propose": "write"}.get(str(value), str(value))
        if target in ("read", "write") and target not in mapped:
            mapped.append(target)
    if "read" not in mapped:
        mapped.insert(0, "read")
    return mapped


_OLD_TOKENS = sa.table(
    "mcp_tokens",
    sa.column("id", sa.Uuid()),
    sa.column("user_id", sa.Uuid()),
    sa.column("token_hash", sa.String(64)),
    sa.column("scopes", _JSON),
    sa.column("label", sa.String(120)),
    sa.column("last_used_at", sa.DateTime(timezone=True)),
    sa.column("rotated_at", sa.DateTime(timezone=True)),
    sa.column("revoked_at", sa.DateTime(timezone=True)),
    sa.column("rotated_from_id", sa.Uuid()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)

_BINDINGS = sa.table(
    "mcp_client_bindings",
    sa.column("id", sa.Uuid()),
    sa.column("binding_kind", sa.String(20)),
    sa.column("owner_kind", sa.String(20)),
    sa.column("user_id", sa.Uuid()),
    sa.column("profile_id", sa.Uuid()),
    sa.column("label", sa.String(120)),
    sa.column("legacy_local_only", sa.Boolean()),
    sa.column("epoch", sa.Integer()),
    sa.column("legacy_migrated_at", sa.DateTime(timezone=True)),
    sa.column("last_used_at", sa.DateTime(timezone=True)),
    sa.column("rotated_at", sa.DateTime(timezone=True)),
    sa.column("revoked_at", sa.DateTime(timezone=True)),
    sa.column("rotated_from_id", sa.Uuid()),
    sa.column("revocation_reason", sa.String(80)),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)

_GRANTS = sa.table(
    "mcp_client_grants",
    sa.column("id", sa.Uuid()),
    sa.column("binding_id", sa.Uuid()),
    sa.column("token_hash", sa.String(64)),
    sa.column("scopes", _JSON),
    sa.column("allowlist", _JSON),
    sa.column("profile_id", sa.Uuid()),
    sa.column("legacy_local_only", sa.Boolean()),
    sa.column("expires_at", sa.DateTime(timezone=True)),
    sa.column("epoch", sa.Integer()),
    sa.column("last_used_at", sa.DateTime(timezone=True)),
    sa.column("revoked_at", sa.DateTime(timezone=True)),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)

_EPOCH = sa.table(
    "mcp_epoch_state",
    sa.column("id", sa.Integer()),
    sa.column("epoch", sa.Integer()),
    sa.column("initialized", sa.Boolean()),
    sa.column("restore_marker", sa.String(128)),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)

_META = sa.table(
    "mcp_revocation_meta",
    sa.column("id", sa.Integer()),
    sa.column("all_revoked", sa.Boolean()),
    sa.column("revoked_before_epoch", sa.Integer()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)

_PROFILES = sa.table(
    "profiles",
    sa.column("id", sa.Uuid()),
    sa.column("user_id", sa.Uuid()),
    sa.column("is_default", sa.Boolean()),
)


def _create_schema() -> None:
    op.create_table(
        "mcp_client_bindings",
        sa.Column("binding_kind", sa.String(length=20), nullable=False),
        sa.Column("owner_kind", sa.String(length=20), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("profile_id", sa.Uuid(), nullable=True),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("legacy_local_only", sa.Boolean(), nullable=False),
        sa.Column("epoch", sa.Integer(), nullable=False),
        sa.Column("legacy_migrated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rotated_from_id", sa.Uuid(), nullable=True),
        sa.Column("revocation_reason", sa.String(length=80), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["profile_id"],
            ["profiles.id"],
            name=op.f("fk_mcp_client_bindings_profile_id_profiles"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["rotated_from_id"],
            ["mcp_client_bindings.id"],
            name=op.f("fk_mcp_client_bindings_rotated_from_id_mcp_client_bindings"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_mcp_client_bindings_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "binding_kind IN ('local', 'legacy_local')",
            name=op.f("ck_mcp_client_bindings_binding_kind_allowed"),
        ),
        sa.CheckConstraint(
            "owner_kind IN ('user', 'instance')",
            name=op.f("ck_mcp_client_bindings_owner_kind_allowed"),
        ),
        sa.CheckConstraint("epoch >= 1", name=op.f("ck_mcp_client_bindings_epoch_positive")),
        sa.CheckConstraint(
            "length(label) <= 120", name=op.f("ck_mcp_client_bindings_label_length")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mcp_client_bindings")),
    )
    op.create_index("ix_mcp_client_bindings_user", "mcp_client_bindings", ["user_id"])
    op.create_table(
        "mcp_client_grants",
        sa.Column("binding_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("scopes", _JSON, nullable=False),
        sa.Column("allowlist", _JSON, nullable=False),
        sa.Column("profile_id", sa.Uuid(), nullable=True),
        sa.Column("legacy_local_only", sa.Boolean(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("epoch", sa.Integer(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["binding_id"],
            ["mcp_client_bindings.id"],
            name=op.f("fk_mcp_client_grants_binding_id_mcp_client_bindings"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["profile_id"],
            ["profiles.id"],
            name=op.f("fk_mcp_client_grants_profile_id_profiles"),
            ondelete="SET NULL",
        ),
        sa.CheckConstraint("epoch >= 1", name=op.f("ck_mcp_client_grants_epoch_positive")),
        sa.CheckConstraint(
            "length(token_hash) = 64",
            name=op.f("ck_mcp_client_grants_token_hash_length"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mcp_client_grants")),
        sa.UniqueConstraint("token_hash", name="uq_mcp_client_grants_token_hash"),
    )
    op.create_index("ix_mcp_client_grants_binding", "mcp_client_grants", ["binding_id"])
    op.create_table(
        "mcp_epoch_state",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("epoch", sa.Integer(), nullable=False),
        sa.Column("initialized", sa.Boolean(), nullable=False),
        sa.Column("restore_marker", sa.String(length=128), nullable=True),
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
        sa.CheckConstraint("id = 1", name=op.f("ck_mcp_epoch_state_singleton_id")),
        sa.CheckConstraint("epoch >= 0", name=op.f("ck_mcp_epoch_state_epoch_nonnegative")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mcp_epoch_state")),
    )
    op.create_table(
        "mcp_replay_claims",
        sa.Column("binding_id", sa.String(length=128), nullable=False),
        sa.Column("jti", sa.String(length=128), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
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
        sa.CheckConstraint(
            "length(binding_id) BETWEEN 1 AND 128",
            name=op.f("ck_mcp_replay_claims_binding_id_length"),
        ),
        sa.CheckConstraint(
            "length(jti) BETWEEN 1 AND 128",
            name=op.f("ck_mcp_replay_claims_jti_length"),
        ),
        sa.PrimaryKeyConstraint("binding_id", "jti", name=op.f("pk_mcp_replay_claims")),
    )
    op.create_table(
        "mcp_revocations",
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("identifier", sa.String(length=200), nullable=False),
        sa.Column("epoch", sa.Integer(), nullable=True),
        sa.Column("reason", sa.String(length=80), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=False),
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
        sa.CheckConstraint(
            "length(kind) BETWEEN 1 AND 40",
            name=op.f("ck_mcp_revocations_kind_length"),
        ),
        sa.CheckConstraint(
            "length(identifier) BETWEEN 1 AND 200",
            name=op.f("ck_mcp_revocations_identifier_length"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mcp_revocations")),
        sa.UniqueConstraint("kind", "identifier", name="uq_mcp_revocations_kind_identifier"),
    )
    op.create_table(
        "mcp_revocation_meta",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("all_revoked", sa.Boolean(), nullable=False),
        sa.Column("revoked_before_epoch", sa.Integer(), nullable=True),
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
        sa.CheckConstraint("id = 1", name=op.f("ck_mcp_revocation_meta_singleton_id")),
        sa.CheckConstraint(
            "revoked_before_epoch IS NULL OR revoked_before_epoch >= 1",
            name=op.f("ck_mcp_revocation_meta_revoked_before_epoch_positive"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mcp_revocation_meta")),
    )
    op.create_table(
        "mcp_revoked_epochs",
        sa.Column("epoch", sa.Integer(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=False),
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
        sa.CheckConstraint("epoch >= 1", name=op.f("ck_mcp_revoked_epochs_epoch_positive")),
        sa.PrimaryKeyConstraint("epoch", name=op.f("pk_mcp_revoked_epochs")),
    )
    op.create_table(
        "mcp_audit_events",
        sa.Column("binding_id", sa.Uuid(), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("profile_id", sa.Uuid(), nullable=True),
        sa.Column("tool_key", sa.String(length=120), nullable=False),
        sa.Column("outcome", sa.String(length=20), nullable=False),
        sa.Column("request_id", sa.String(length=80), nullable=True),
        sa.Column("error", sa.String(length=1000), nullable=True),
        sa.Column("args_redacted", _JSON, nullable=False),
        sa.Column("duration_ms", sa.Float(), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["binding_id"],
            ["mcp_client_bindings.id"],
            name=op.f("fk_mcp_audit_events_binding_id_mcp_client_bindings"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["profile_id"],
            ["profiles.id"],
            name=op.f("fk_mcp_audit_events_profile_id_profiles"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_mcp_audit_events_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "outcome IN ('ok', 'error')",
            name=op.f("ck_mcp_audit_events_outcome_allowed"),
        ),
        sa.CheckConstraint(
            "length(tool_key) BETWEEN 1 AND 120",
            name=op.f("ck_mcp_audit_events_tool_key_length"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mcp_audit_events")),
    )
    op.create_index("ix_mcp_audit_events_binding", "mcp_audit_events", ["binding_id"])
    op.create_index("ix_mcp_audit_events_tool", "mcp_audit_events", ["tool_key"])


def upgrade() -> None:
    _create_schema()
    bind = op.get_bind()
    rows = bind.execute(sa.select(_OLD_TOKENS)).all()
    migrated_at = datetime.now(UTC)
    profile_by_user = {
        row[0]: row[1]
        for row in bind.execute(
            sa.select(_PROFILES.c.user_id, _PROFILES.c.id).where(_PROFILES.c.is_default.is_(True))
        ).all()
    }
    lineage: list[tuple[object, object | None]] = []
    for row in rows:
        data = dict(row._mapping)
        token_id = data["id"]
        user_id = data["user_id"]
        profile_id = profile_by_user.get(user_id) if user_id is not None else None
        bind.execute(
            _BINDINGS.insert().values(
                id=token_id,
                binding_kind="legacy_local",
                owner_kind="user" if user_id is not None else "instance",
                user_id=user_id,
                profile_id=profile_id,
                label=data.get("label") or "",
                legacy_local_only=True,
                epoch=1,
                legacy_migrated_at=migrated_at,
                last_used_at=data.get("last_used_at"),
                rotated_at=data.get("rotated_at"),
                revoked_at=data.get("revoked_at"),
                rotated_from_id=None,
                revocation_reason="revoked" if data.get("revoked_at") is not None else None,
                created_at=data.get("created_at") or migrated_at,
                updated_at=data.get("updated_at") or migrated_at,
            )
        )
        lineage.append((token_id, data.get("rotated_from_id")))
        scopes = _map_scopes_up(data.get("scopes"))
        bind.execute(
            _GRANTS.insert().values(
                id=uuid.uuid4(),
                binding_id=token_id,
                token_hash=data["token_hash"],
                scopes=scopes,
                allowlist={"course_ids": [], "node_ids": []},
                profile_id=profile_id,
                legacy_local_only=True,
                expires_at=None,
                epoch=1,
                last_used_at=data.get("last_used_at"),
                revoked_at=data.get("revoked_at"),
                created_at=data.get("created_at") or migrated_at,
                updated_at=data.get("updated_at") or migrated_at,
            )
        )
    for token_id, rotated_from_id in lineage:
        if rotated_from_id is not None:
            bind.execute(
                sa.update(_BINDINGS)
                .where(_BINDINGS.c.id == token_id)
                .values(rotated_from_id=rotated_from_id)
            )
    bind.execute(
        _EPOCH.insert().values(
            id=1,
            epoch=1,
            initialized=True,
            restore_marker="boot:1",
            created_at=migrated_at,
            updated_at=migrated_at,
        )
    )
    bind.execute(
        _META.insert().values(
            id=1,
            all_revoked=False,
            revoked_before_epoch=None,
            created_at=migrated_at,
            updated_at=migrated_at,
        )
    )
    op.drop_index("ix_mcp_tokens_user", table_name="mcp_tokens")
    op.drop_table("mcp_tokens")


def downgrade() -> None:
    op.create_table(
        "mcp_tokens",
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("scopes", _JSON, nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rotated_from_id", sa.Uuid(), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["rotated_from_id"],
            ["mcp_tokens.id"],
            name=op.f("fk_mcp_tokens_rotated_from_id_mcp_tokens"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_mcp_tokens_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mcp_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_mcp_tokens_token_hash")),
    )
    op.create_index("ix_mcp_tokens_user", "mcp_tokens", ["user_id"])
    bind = op.get_bind()
    bindings = bind.execute(sa.select(_BINDINGS).order_by(_BINDINGS.c.created_at)).all()
    lineage: list[tuple[object, object | None]] = []
    for row in bindings:
        data = dict(row._mapping)
        grant = bind.execute(
            sa.select(_GRANTS).where(_GRANTS.c.binding_id == data["id"]).limit(1)
        ).first()
        if grant is None:
            continue
        grant_data = dict(grant._mapping)
        binds = {
            "id": data["id"],
            "user_id": data["user_id"],
            "token_hash": grant_data["token_hash"],
            "scopes": _map_scopes_down(grant_data["scopes"]),
            "label": data["label"] or "",
            "last_used_at": grant_data.get("last_used_at") or data.get("last_used_at"),
            "rotated_at": data.get("rotated_at"),
            "revoked_at": data.get("revoked_at") or grant_data.get("revoked_at"),
            "rotated_from_id": None,
            "created_at": data.get("created_at"),
            "updated_at": data.get("updated_at"),
        }
        bind.execute(_OLD_TOKENS.insert().values(**binds))
        lineage.append((data["id"], data.get("rotated_from_id")))
    for token_id, rotated_from_id in lineage:
        if rotated_from_id is not None:
            bind.execute(
                sa.update(_OLD_TOKENS)
                .where(_OLD_TOKENS.c.id == token_id)
                .values(rotated_from_id=rotated_from_id)
            )
    op.drop_index("ix_mcp_audit_events_tool", table_name="mcp_audit_events")
    op.drop_index("ix_mcp_audit_events_binding", table_name="mcp_audit_events")
    op.drop_table("mcp_audit_events")
    op.drop_index("ix_mcp_client_grants_binding", table_name="mcp_client_grants")
    op.drop_table("mcp_client_grants")
    op.drop_index("ix_mcp_client_bindings_user", table_name="mcp_client_bindings")
    op.drop_table("mcp_client_bindings")
    op.drop_table("mcp_replay_claims")
    op.drop_table("mcp_revocations")
    op.drop_table("mcp_revoked_epochs")
    op.drop_table("mcp_revocation_meta")
    op.drop_table("mcp_epoch_state")
