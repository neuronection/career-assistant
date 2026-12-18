"""Product-owned MCP binding, grant, epoch, replay, revocation and audit
records (plan 258 T3.2 / ADR-0088).

The auth-kit owns the OAuth protocol seams; career owns the durable
schema. Opaque local/legacy tokens are stored as SHA-256 digests only.
The epoch row and revocation metadata are the restore/backup fail-closed
markers: a restore bumps the epoch and revokes every older artifact
before any MCP route serves.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import (
    Base,
    StructuredJSON,
    TimestampMixin,
    TZDateTime,
    UUIDPrimaryKeyMixin,
)


class McpClientBinding(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One connected MCP client binding (identity, owner and lifecycle)."""

    __tablename__ = "mcp_client_bindings"
    __table_args__ = (
        Index("ix_mcp_client_bindings_user", "user_id"),
        CheckConstraint("binding_kind IN ('local', 'legacy_local')", name="binding_kind_allowed"),
        CheckConstraint("owner_kind IN ('user', 'instance')", name="owner_kind_allowed"),
        CheckConstraint("epoch >= 1", name="epoch_positive"),
        CheckConstraint("length(label) <= 120", name="label_length"),
    )

    binding_kind: Mapped[str] = mapped_column(String(20), nullable=False, default="local")
    owner_kind: Mapped[str] = mapped_column(String(20), nullable=False, default="user")
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    profile_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True
    )
    label: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    legacy_local_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    epoch: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    legacy_migrated_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    rotated_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    rotated_from_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("mcp_client_bindings.id", ondelete="SET NULL"), nullable=True
    )
    revocation_reason: Mapped[str | None] = mapped_column(String(80), nullable=True)


class McpClientGrant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One token grant under a binding: digest, closed scopes and bounds."""

    __tablename__ = "mcp_client_grants"
    __table_args__ = (
        Index("ix_mcp_client_grants_binding", "binding_id"),
        UniqueConstraint("token_hash", name="uq_mcp_client_grants_token_hash"),
        CheckConstraint("epoch >= 1", name="epoch_positive"),
        CheckConstraint("length(token_hash) = 64", name="token_hash_length"),
    )

    binding_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("mcp_client_bindings.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    scopes: Mapped[list] = mapped_column(
        StructuredJSON, nullable=False, default=lambda: ["career.read"]
    )
    allowlist: Mapped[dict] = mapped_column(
        StructuredJSON,
        nullable=False,
        default=lambda: {"course_ids": [], "node_ids": []},
    )
    profile_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True
    )
    legacy_local_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    expires_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    epoch: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    last_used_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)


class McpEpochState(TimestampMixin, Base):
    """Singleton durable epoch + restore marker (id is always 1)."""

    __tablename__ = "mcp_epoch_state"
    __table_args__ = (
        CheckConstraint("id = 1", name="singleton_id"),
        CheckConstraint("epoch >= 0", name="epoch_nonnegative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    epoch: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    initialized: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    restore_marker: Mapped[str | None] = mapped_column(String(128), nullable=True)


class McpReplayClaim(TimestampMixin, Base):
    """Atomic (binding_id, jti) replay receipt."""

    __tablename__ = "mcp_replay_claims"
    __table_args__ = (
        CheckConstraint("length(binding_id) BETWEEN 1 AND 128", name="binding_id_length"),
        CheckConstraint("length(jti) BETWEEN 1 AND 128", name="jti_length"),
    )

    binding_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    jti: Mapped[str] = mapped_column(String(128), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False)


class McpRevocation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Named revocation entry (binding/access_jti/device_code/...)."""

    __tablename__ = "mcp_revocations"
    __table_args__ = (
        UniqueConstraint("kind", "identifier", name="uq_mcp_revocations_kind_identifier"),
        CheckConstraint("length(kind) BETWEEN 1 AND 40", name="kind_length"),
        CheckConstraint("length(identifier) BETWEEN 1 AND 200", name="identifier_length"),
    )

    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    identifier: Mapped[str] = mapped_column(String(200), nullable=False)
    epoch: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    revoked_at: Mapped[datetime] = mapped_column(
        TZDateTime(), nullable=False, default=lambda: datetime.now(UTC)
    )


class McpRevocationMeta(TimestampMixin, Base):
    """Singleton global revocation cutoff (id is always 1)."""

    __tablename__ = "mcp_revocation_meta"
    __table_args__ = (
        CheckConstraint("id = 1", name="singleton_id"),
        CheckConstraint(
            "revoked_before_epoch IS NULL OR revoked_before_epoch >= 1",
            name="revoked_before_epoch_positive",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    all_revoked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    revoked_before_epoch: Mapped[int | None] = mapped_column(Integer, nullable=True)


class McpRevokedEpoch(TimestampMixin, Base):
    """Epoch numbers revoked by a restore/bump."""

    __tablename__ = "mcp_revoked_epochs"
    __table_args__ = (CheckConstraint("epoch >= 1", name="epoch_positive"),)

    epoch: Mapped[int] = mapped_column(Integer, primary_key=True)
    revoked_at: Mapped[datetime] = mapped_column(
        TZDateTime(), nullable=False, default=lambda: datetime.now(UTC)
    )


class McpAuditEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Redacted MCP tool-call audit record (never raw model content)."""

    __tablename__ = "mcp_audit_events"
    __table_args__ = (
        Index("ix_mcp_audit_events_binding", "binding_id"),
        Index("ix_mcp_audit_events_tool", "tool_key"),
        CheckConstraint("outcome IN ('ok', 'error')", name="outcome_allowed"),
        CheckConstraint("length(tool_key) BETWEEN 1 AND 120", name="tool_key_length"),
    )

    binding_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("mcp_client_bindings.id", ondelete="SET NULL"), nullable=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    profile_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True
    )
    tool_key: Mapped[str] = mapped_column(String(120), nullable=False)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False, default="ok")
    request_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    error: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    args_redacted: Mapped[dict] = mapped_column(StructuredJSON, nullable=False, default=dict)
    duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
