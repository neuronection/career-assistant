"""Agent skill packs: versioned instruction packs as data.

Packs steer tone/structure per AI task — content, not code. The gateway
resolves the latest published bank pack for a task, appends its
instructions to the system prompt, and pins `pack_key`/`pack_version` on
the audit row so every call records which pack version served it. Packs
never bypass validators: they carry no behavioral claims, only
instructions the same pydantic/registry discipline still gates.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import (
    Base,
    StructuredJSON,
    TimestampMixin,
    TZDateTime,
    UUIDPrimaryKeyMixin,
)

_SCOPE_ALLOWED = "scope IN ('system', 'user')"
_SCOPE_OWNER_ALLOWED = (
    "(scope = 'system' AND user_id IS NULL) OR (scope = 'user' AND user_id IS NOT NULL)"
)
_ACTIVATION_ALLOWED = "activation IN ('always', 'available', 'manual', 'off')"
_RISK_CLASS_ALLOWED = "risk_class IN ('read-only', 'state-changing', 'destructive')"
_LOCALE_SOURCE_ALLOWED = "source IN ('authored', 'machine')"
_LOCALE_STATUS_ALLOWED = "status IN ('draft', 'published', 'superseded')"


class AISkillPack(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One immutable skill-pack version (37's versioning discipline)."""

    __tablename__ = "ai_skill_packs"
    __table_args__ = (
        UniqueConstraint("author_key", "key", "version", name="uq_ai_skill_packs_version"),
        CheckConstraint("status IN ('draft', 'published', 'retired')", name="status_allowed"),
        CheckConstraint("version >= 1", name="version_positive"),
        Index("ix_ai_skill_packs_task_status", "task", "status"),
        Index(
            "uq_ai_skill_packs_seed_key",
            "seed_key",
            unique=True,
            postgresql_where=text("seed_key IS NOT NULL"),
            sqlite_where=text("seed_key IS NOT NULL"),
        ),
        CheckConstraint(_SCOPE_ALLOWED, name="scope_allowed"),
        CheckConstraint(_SCOPE_OWNER_ALLOWED, name="scope_owner_allowed"),
        CheckConstraint(_ACTIVATION_ALLOWED, name="activation_allowed"),
        CheckConstraint(_RISK_CLASS_ALLOWED, name="risk_class_allowed"),
        Index(
            "uq_ai_skill_packs_user_key_version",
            "user_id",
            "key",
            "version",
            unique=True,
            postgresql_where=text("scope = 'user'"),
            sqlite_where=text("scope = 'user'"),
        ),
    )

    key: Mapped[str] = mapped_column(String(80), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    seed_key: Mapped[str | None] = mapped_column(String(200), nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    # AITaskType value the pack binds to (open enum — plain string, no FK).
    task: Mapped[str] = mapped_column(String(60), nullable=False)
    instructions: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    author_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    # 'bank' for system packs, else the author's user id.
    author_key: Mapped[str] = mapped_column(String(64), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # Persona/skill extension (plan 87a §5.3). System rows keep user_id NULL;
    # resolve_pack's non-chat bank resolution is unchanged.
    scope: Mapped[str] = mapped_column(
        String(10), nullable=False, default="system", server_default="system"
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    default_locale: Mapped[str] = mapped_column(
        String(20), nullable=False, default="en", server_default="en"
    )
    activation: Mapped[str] = mapped_column(
        String(10), nullable=False, default="off", server_default="off"
    )
    tool_keys: Mapped[list] = mapped_column(
        StructuredJSON, nullable=False, default=list, server_default=text("'[]'")
    )
    variables_schema: Mapped[dict] = mapped_column(
        StructuredJSON, nullable=False, default=dict, server_default=text("'{}'")
    )
    risk_class: Mapped[str] = mapped_column(
        String(20), nullable=False, default="read-only", server_default="read-only"
    )
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    locales: Mapped[list["AISkillPackLocale"]] = relationship(
        back_populates="pack",
        cascade="all, delete-orphan",
        order_by="AISkillPackLocale.locale, AISkillPackLocale.revision",
    )


class AISkillPackLocale(UUIDPrimaryKeyMixin, Base):
    """Immutable localized metadata variant for one skill-pack version.

    v1 writes name/description only; instructions stay on the pack version
    (no localized instructions in v1).
    """

    __tablename__ = "ai_skill_pack_locales"
    __table_args__ = (
        UniqueConstraint(
            "pack_id",
            "locale",
            "revision",
            name="uq_ai_skill_pack_locales_pack_locale_revision",
        ),
        CheckConstraint("revision >= 1", name="revision_positive"),
        CheckConstraint(_LOCALE_SOURCE_ALLOWED, name="source_allowed"),
        CheckConstraint(_LOCALE_STATUS_ALLOWED, name="status_allowed"),
    )

    pack_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ai_skill_packs.id", ondelete="CASCADE"), nullable=False
    )
    locale: Mapped[str] = mapped_column(String(20), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(
        String(500), nullable=False, default="", server_default=""
    )
    status: Mapped[str] = mapped_column(
        String(12), nullable=False, default="published", server_default="published"
    )
    source: Mapped[str] = mapped_column(
        String(10), nullable=False, default="authored", server_default="authored"
    )
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    pack: Mapped[AISkillPack] = relationship(back_populates="locales")
