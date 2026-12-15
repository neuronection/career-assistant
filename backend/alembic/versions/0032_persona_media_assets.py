"""Add content-addressed persona media assets + thumbnails.

Adds ``ai_persona_media_assets``: tenant/uploader-scoped metadata for uploaded
avatar and tag-logo images keyed by their SHA-256 content address, storing the
opaque object keys for the canonical bytes and bounded thumbnail plus content
type/dimensions/sizes. The bytes live in the configured family object store
(local filesystem or S3/Azure Blob) via ``app.storage``. Persona identity rows
and admin drafts continue to store only the lightweight reference; reclaim
helpers delete objects and rows whose asset id no live identity references.

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_persona_media_assets",
        sa.Column("asset_id", sa.String(length=64), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("content_type", sa.String(length=40), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("object_key", sa.String(length=1024), nullable=False),
        sa.Column("thumb_object_key", sa.String(length=1024), nullable=False),
        sa.Column("thumb_width", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("thumb_height", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("thumb_bytes", sa.Integer(), nullable=False, server_default="0"),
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
            "kind IN ('avatar', 'tag')",
            name=op.f("ck_ai_persona_media_assets_kind_allowed"),
        ),
        sa.CheckConstraint(
            "length(asset_id) = 64",
            name=op.f("ck_ai_persona_media_assets_asset_id_length"),
        ),
        sa.CheckConstraint(
            "length(sha256) = 64",
            name=op.f("ck_ai_persona_media_assets_sha256_length"),
        ),
        sa.CheckConstraint(
            "length(object_key) BETWEEN 1 AND 1024 AND length(thumb_object_key) BETWEEN 1 AND 1024",
            name=op.f("ck_ai_persona_media_assets_object_keys_bounded"),
        ),
        sa.CheckConstraint(
            "width > 0 AND height > 0",
            name=op.f("ck_ai_persona_media_assets_dimensions_positive"),
        ),
        sa.CheckConstraint(
            "bytes > 0",
            name=op.f("ck_ai_persona_media_assets_bytes_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id"],
            ["users.id"],
            name=op.f("fk_ai_persona_media_assets_owner_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_persona_media_assets")),
        sa.UniqueConstraint(
            "owner_user_id",
            "asset_id",
            "kind",
            name="uq_ai_persona_media_assets_owner_asset_kind",
        ),
    )
    op.create_index(
        "ix_ai_persona_media_assets_asset_id",
        "ai_persona_media_assets",
        ["asset_id"],
    )
    op.create_index(
        "ix_ai_persona_media_assets_owner_kind",
        "ai_persona_media_assets",
        ["owner_user_id", "kind"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_ai_persona_media_assets_owner_kind",
        table_name="ai_persona_media_assets",
    )
    op.drop_index(
        "ix_ai_persona_media_assets_asset_id",
        table_name="ai_persona_media_assets",
    )
    op.drop_table("ai_persona_media_assets")
