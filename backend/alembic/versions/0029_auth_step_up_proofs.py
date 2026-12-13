"""Product-owned step-up proof store (plan 89 auth step-up adoption).

Adds ``step_up_proofs``: one row per ``(auth_sessions family, action)``
holding a fresh re-authentication proof's method list and expiry. The kit's
``PasswordStepUpVerifier`` reads it and ``POST /api/v1/auth/step-up`` writes
it; the family FK cascades so a revoked session cannot leave a proof.

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0029"
down_revision: str | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "step_up_proofs",
        sa.Column("family_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=40), nullable=False),
        sa.Column("methods", _JSON, nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["family_id"],
            ["auth_sessions.id"],
            name=op.f("fk_step_up_proofs_family_id_auth_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_step_up_proofs")),
        sa.UniqueConstraint("family_id", "action", name="uq_step_up_proofs_family_action"),
    )
    op.create_index(
        op.f("ix_step_up_proofs_family_id"),
        "step_up_proofs",
        ["family_id"],
    )
    op.create_index(
        op.f("ix_step_up_proofs_expires_at"),
        "step_up_proofs",
        ["expires_at"],
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_step_up_proofs_expires_at"), table_name="step_up_proofs")
    op.drop_index(op.f("ix_step_up_proofs_family_id"), table_name="step_up_proofs")
    op.drop_table("step_up_proofs")
