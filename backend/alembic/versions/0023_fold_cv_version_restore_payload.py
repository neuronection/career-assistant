"""Fold pre-plan-229 CV versions into the restorable payload.

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.services.cv.cv_restore_fold import (
    fold_prechange_version,
    is_folded_version,
    unfold_prechange_version,
)

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BATCH = 200


def _table(bind):
    json_type = postgresql.JSONB() if bind.dialect.name == "postgresql" else sa.JSON()
    return sa.table(
        "cv_versions",
        sa.column("id", sa.Uuid()),
        sa.column("content", json_type),
        sa.column("context_resolution", json_type),
    )


def _iter_rows(bind, table, *, columns, last_id):
    while True:
        query = sa.select(*columns).order_by(table.c.id).limit(BATCH)
        if last_id is not None:
            query = query.where(table.c.id > last_id)
        rows = bind.execute(query).all()
        if not rows:
            return
        yield from rows
        last_id = rows[-1].id


def upgrade() -> None:
    bind = op.get_bind()
    versions = _table(bind)
    last_id = None
    for row in _iter_rows(
        bind,
        versions,
        columns=(versions.c.id, versions.c.content, versions.c.context_resolution),
        last_id=last_id,
    ):
        last_id = row.id
        content = row.content or {}
        if not isinstance(content, dict) or isinstance(content.get("working_content"), dict):
            continue
        folded = fold_prechange_version(content, row.context_resolution or {})
        bind.execute(versions.update().where(versions.c.id == row.id).values(content=folded))


def downgrade() -> None:
    bind = op.get_bind()
    versions = _table(bind)
    last_id = None
    for row in _iter_rows(
        bind,
        versions,
        columns=(versions.c.id, versions.c.content),
        last_id=last_id,
    ):
        last_id = row.id
        content = row.content or {}
        if not is_folded_version(content):
            continue
        unfolded = unfold_prechange_version(content)
        bind.execute(versions.update().where(versions.c.id == row.id).values(content=unfolded))
