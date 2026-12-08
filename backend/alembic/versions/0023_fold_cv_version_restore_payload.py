"""Fold pre-plan-229 CV versions into the restorable payload.

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.services.cv.cv_restore_fold import fold_legacy_version, unfold_legacy_version

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _table(bind):
    json_type = postgresql.JSONB() if bind.dialect.name == "postgresql" else sa.JSON()
    return sa.table(
        "cv_versions",
        sa.column("id", sa.Uuid()),
        sa.column("content", json_type),
        sa.column("context_resolution", json_type),
    )


def upgrade() -> None:
    bind = op.get_bind()
    versions = _table(bind)
    rows = bind.execute(
        sa.select(versions.c.id, versions.c.content, versions.c.context_resolution)
    ).all()
    for row in rows:
        content = row.content or {}
        if not isinstance(content, dict) or isinstance(content.get("working_content"), dict):
            continue
        folded = fold_legacy_version(content, row.context_resolution or {})
        bind.execute(versions.update().where(versions.c.id == row.id).values(content=folded))


def downgrade() -> None:
    bind = op.get_bind()
    versions = _table(bind)
    rows = bind.execute(sa.select(versions.c.id, versions.c.content)).all()
    for row in rows:
        content = row.content or {}
        if not isinstance(content, dict):
            continue
        unfolded = unfold_legacy_version(content)
        bind.execute(versions.update().where(versions.c.id == row.id).values(content=unfolded))
