"""Auth session device facts (plan 86d.1).

The family auth kit (v0.7.0) now records `ip`, `user_agent` and
`last_seen_at` on each refresh family and exposes them in
`GET /api/v1/me/sessions`. Career owns its `auth_sessions` table (never
the kit's ORM classes), so this revision adds the three columns the kit's
`SessionRecord`/`AuthSessionRow` now carry.

All three are nullable by design: existing rows read back NULL (unknown is
NULL, never a default), and the kit only writes them on new sessions and
on the throttled `SessionStore.touch`. `ip` and `user_agent` are personal
data with a session lifetime — the kit clears them on revoke; the row's
time stamps remain for the revoked family's history.

SQLite rebuilds the table through `batch_alter_table`; Postgres alters in
place. Downgrade drops the columns. Dropping discards the recorded device
facts (they are not recoverable), which is the intended rollback.

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("auth_sessions") as batch:
        batch.add_column(sa.Column("ip", sa.String(length=45), nullable=True))
        batch.add_column(sa.Column("user_agent", sa.String(length=512), nullable=True))
        batch.add_column(sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("auth_sessions") as batch:
        batch.drop_column("last_seen_at")
        batch.drop_column("user_agent")
        batch.drop_column("ip")
