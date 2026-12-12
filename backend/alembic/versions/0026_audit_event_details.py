"""Audit event display details (plan 88b).

The plan-88b auth-kit carries optional non-secret display metadata on
`AuditEvent` (`is_admin`/`is_active`, already capped by
`bounded_details`). Career owns its `audit_events` table, so adopt the
additive nullable column the kit's reference sink writes.

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    with op.batch_alter_table("audit_events") as batch:
        batch.add_column(sa.Column("details", _JSON, nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("audit_events") as batch:
        batch.drop_column("details")
