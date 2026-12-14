"""Add optional avatar and tags to personas (plan 87a follow-up).

Adds ``ai_personas.avatar`` (nullable JSON) and ``ai_personas.tags``
(non-null JSON list defaulting to ``[]``). The values are validated at the
API boundary (PNG/JPEG/WebP data URLs within the size caps and bounded
unique labels); the database stores the normalized shapes.

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    with op.batch_alter_table("ai_personas") as batch:
        batch.add_column(sa.Column("avatar", _JSON, nullable=True))
        batch.add_column(sa.Column("tags", _JSON, nullable=False, server_default=sa.text("'[]'")))


def downgrade() -> None:
    with op.batch_alter_table("ai_personas") as batch:
        batch.drop_column("tags")
        batch.drop_column("avatar")
