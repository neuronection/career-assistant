"""One-way cleanup of pre-gate CV document state (plan 229 security pass).

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-09

Existing rows may have override keys the renderer never prints or a
`context` above the model caps; the response/autosave validation would
otherwise 500/400 forever. This cleanup has no down-revision (the removed
keys were never renderable and cannot be reconstructed).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.services.cv.cv_state_sanitize import sanitize_cv_state

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BATCH = 200


def _table(bind):
    json_type = postgresql.JSONB() if bind.dialect.name == "postgresql" else sa.JSON()
    return sa.table(
        "cv_documents",
        sa.column("id", sa.Uuid()),
        sa.column("working_content", json_type),
        sa.column("context", json_type),
    )


def _versions_table(bind):
    json_type = postgresql.JSONB() if bind.dialect.name == "postgresql" else sa.JSON()
    return sa.table(
        "cv_versions",
        sa.column("id", sa.Uuid()),
        sa.column("content", json_type),
    )


def upgrade() -> None:
    bind = op.get_bind()
    documents = _table(bind)
    last_id = None
    while True:
        query = (
            sa.select(documents.c.id, documents.c.working_content, documents.c.context)
            .order_by(documents.c.id)
            .limit(BATCH)
        )
        if last_id is not None:
            query = query.where(documents.c.id > last_id)
        rows = bind.execute(query).all()
        if not rows:
            break
        for row in rows:
            working, context, changed = sanitize_cv_state(row.working_content, row.context)
            if changed:
                bind.execute(
                    documents.update()
                    .where(documents.c.id == row.id)
                    .values(working_content=working, context=context)
                )
        last_id = rows[-1].id

    versions = _versions_table(bind)
    last_id = None
    while True:
        query = sa.select(versions.c.id, versions.c.content).order_by(versions.c.id).limit(BATCH)
        if last_id is not None:
            query = query.where(versions.c.id > last_id)
        rows = bind.execute(query).all()
        if not rows:
            return
        for row in rows:
            if not isinstance(row.content, dict):
                continue
            content = dict(row.content)
            if not isinstance(content.get("working_content"), dict):
                continue
            working, context, changed = sanitize_cv_state(
                content.get("working_content"), content.get("context")
            )
            if changed:
                content["working_content"] = working
                content["context"] = context
                bind.execute(
                    versions.update().where(versions.c.id == row.id).values(content=content)
                )
        last_id = rows[-1].id


def downgrade() -> None:
    """Irreversible data cleanup: the removed fields were never renderable."""
