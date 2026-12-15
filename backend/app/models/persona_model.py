"""Career personas (plan 87a — reference implementation of plan 87).

A persona is a scoped behaviour preset: name/description/icon, a restricted
prompt overlay, response-language policy, tool intent (never authority),
default skills and a default row. Content lives in immutable versions;
``ai_personas.current_version_id`` is the live pointer (a plain UUID, like
``chat_sessions.active_root_id`` — the pointer would otherwise form a
circular FK).

Scope is ``system`` or ``user`` only — career has no tenant. Uniqueness is
enforced with partial indexes so it is executable on PostgreSQL and SQLite
alike (nullable composite uniques are NULL-distinct on both).
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.models.base import (
    Base,
    StructuredJSON,
    TimestampMixin,
    TZDateTime,
    UUIDPrimaryKeyMixin,
)

PERSONA_ICONS = (
    "sparkles",
    "compass",
    "briefcase",
    "graduation-cap",
    "heart-pulse",
    "search",
    "focus",
    "book-open",
    "message-circle",
    "wand",
)
PERSONA_ACCENTS = ("primary", "ai", "success", "warning", "neutral")

_SCOPE_ALLOWED = "scope IN ('system', 'user')"
_SCOPE_OWNER_ALLOWED = (
    "(scope = 'system' AND user_id IS NULL) OR (scope = 'user' AND user_id IS NOT NULL)"
)
_TEMPLATE_ENGINE_ALLOWED = "template_engine IN ('restricted', 'jinja_sandboxed')"
_RESPONSE_LANGUAGE_ALLOWED = (
    "response_language = 'auto' OR length(response_language) BETWEEN 2 AND 35"
)
_LOCALE_SOURCE_ALLOWED = "source IN ('authored', 'machine')"
_LOCALE_STATUS_ALLOWED = "status IN ('draft', 'published', 'superseded')"
_TOOL_MODE_ALLOWED = "mode IN ('inherit', 'allow', 'deny')"
_ACTIVATION_ALLOWED = "activation IN ('always', 'available', 'manual', 'off')"
_ICON_ALLOWED = "icon IN (" + ", ".join(repr(value) for value in PERSONA_ICONS) + ")"
_ACCENT_ALLOWED = "accent IN (" + ", ".join(repr(value) for value in PERSONA_ACCENTS) + ")"


def _utcnow() -> datetime:
    return datetime.now(UTC)


class AIPersona(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One scoped persona identity row; content lives in versions."""

    __tablename__ = "ai_personas"
    __table_args__ = (
        CheckConstraint(_SCOPE_ALLOWED, name="scope_allowed"),
        CheckConstraint(_SCOPE_OWNER_ALLOWED, name="scope_owner_allowed"),
        CheckConstraint("key <> '' AND name_normalized <> ''", name="key_name_nonempty"),
        CheckConstraint("length(key) BETWEEN 2 AND 64", name="key_length"),
        CheckConstraint("length(name) BETWEEN 1 AND 40", name="name_length"),
        CheckConstraint("length(description) <= 120", name="description_length"),
        CheckConstraint(_ICON_ALLOWED, name="icon_allowed"),
        CheckConstraint(_ACCENT_ALLOWED, name="accent_allowed"),
        Index(
            "uq_ai_personas_user_key",
            "user_id",
            "key",
            unique=True,
            postgresql_where=text("scope = 'user' AND deleted_at IS NULL"),
            sqlite_where=text("scope = 'user' AND deleted_at IS NULL"),
        ),
        Index(
            "uq_ai_personas_system_key",
            "key",
            unique=True,
            postgresql_where=text("scope = 'system' AND deleted_at IS NULL"),
            sqlite_where=text("scope = 'system' AND deleted_at IS NULL"),
        ),
        Index(
            "uq_ai_personas_user_name",
            "user_id",
            "name_normalized",
            unique=True,
            postgresql_where=text("scope = 'user' AND deleted_at IS NULL"),
            sqlite_where=text("scope = 'user' AND deleted_at IS NULL"),
        ),
        Index(
            "uq_ai_personas_system_name",
            "name_normalized",
            unique=True,
            postgresql_where=text("scope = 'system' AND deleted_at IS NULL"),
            sqlite_where=text("scope = 'system' AND deleted_at IS NULL"),
        ),
        Index(
            "uq_ai_personas_seed_key",
            "seed_key",
            unique=True,
            postgresql_where=text("seed_key IS NOT NULL"),
            sqlite_where=text("seed_key IS NOT NULL"),
        ),
        Index("ix_ai_personas_user_status", "user_id", "status"),
        Index("ix_ai_personas_scope_status", "scope", "status"),
    )

    key: Mapped[str] = mapped_column(String(64), nullable=False)
    seed_key: Mapped[str | None] = mapped_column(String(200), nullable=True)
    scope: Mapped[str] = mapped_column(String(10), nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(40), nullable=False)
    name_normalized: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(
        String(120), nullable=False, default="", server_default=""
    )
    icon: Mapped[str] = mapped_column(
        String(40), nullable=False, default="sparkles", server_default="sparkles"
    )
    accent: Mapped[str] = mapped_column(
        String(20), nullable=False, default="neutral", server_default="neutral"
    )
    avatar: Mapped[dict | None] = mapped_column(StructuredJSON, nullable=True)
    tags: Mapped[list] = mapped_column(
        StructuredJSON, nullable=False, default=list, server_default=text("'[]'")
    )
    status: Mapped[str] = mapped_column(
        String(12), nullable=False, default="published", server_default="published"
    )
    deleted_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    # Plain UUID, app-enforced pointer to the live version (no circular FK).
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    forked_from_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("ai_personas.id", ondelete="SET NULL"), nullable=True
    )
    copyable: Mapped[bool] = mapped_column(nullable=False, default=True, server_default=true())
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    versions: Mapped[list["AIPersonaVersion"]] = relationship(
        back_populates="persona",
        cascade="all, delete-orphan",
        order_by="AIPersonaVersion.version",
    )
    defaults: Mapped[list["AIPersonaDefault"]] = relationship(
        back_populates="persona",
        cascade="all, delete-orphan",
    )
    draft: Mapped["AIPersonaDraft | None"] = relationship(
        back_populates="persona",
        cascade="all, delete-orphan",
        uselist=False,
    )


class AIPersonaVersion(UUIDPrimaryKeyMixin, Base):
    """Immutable persona content; publishing moves the persona's pointer."""

    __tablename__ = "ai_persona_versions"
    __table_args__ = (
        UniqueConstraint("persona_id", "version", name="uq_ai_persona_versions_persona_version"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(_TEMPLATE_ENGINE_ALLOWED, name="template_engine_allowed"),
        CheckConstraint(_RESPONSE_LANGUAGE_ALLOWED, name="response_language_allowed"),
        CheckConstraint("length(default_locale) BETWEEN 2 AND 35", name="default_locale_length"),
        CheckConstraint("length(prompt_template) <= 8192", name="prompt_length"),
        CheckConstraint("length(language_notes) <= 500", name="language_notes_length"),
    )

    persona_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ai_personas.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    default_locale: Mapped[str] = mapped_column(
        String(35), nullable=False, default="en", server_default="en"
    )
    prompt_template: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    template_engine: Mapped[str] = mapped_column(
        String(20), nullable=False, default="restricted", server_default="restricted"
    )
    variables_schema: Mapped[dict] = mapped_column(
        StructuredJSON, nullable=False, default=dict, server_default=text("'{}'")
    )
    response_language: Mapped[str] = mapped_column(
        String(35), nullable=False, default="auto", server_default="auto"
    )
    language_notes: Mapped[str] = mapped_column(
        String(500), nullable=False, default="", server_default=""
    )
    generation_config: Mapped[dict] = mapped_column(
        StructuredJSON, nullable=False, default=dict, server_default=text("'{}'")
    )
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime(), nullable=False, default=_utcnow, server_default=func.now()
    )

    persona: Mapped[AIPersona] = relationship(back_populates="versions")
    locales: Mapped[list["AIPersonaLocale"]] = relationship(
        back_populates="version",
        cascade="all, delete-orphan",
        order_by="AIPersonaLocale.locale, AIPersonaLocale.revision",
    )
    tool_rules: Mapped[list["AIPersonaToolRule"]] = relationship(
        back_populates="version",
        cascade="all, delete-orphan",
    )
    skill_defaults: Mapped[list["AIPersonaSkillDefault"]] = relationship(
        back_populates="version",
        cascade="all, delete-orphan",
    )


class AIPersonaLocale(UUIDPrimaryKeyMixin, Base):
    """Immutable localized metadata variant (name/description/notes in v1)."""

    __tablename__ = "ai_persona_locales"
    __table_args__ = (
        UniqueConstraint(
            "version_id",
            "locale",
            "revision",
            name="uq_ai_persona_locales_version_locale_revision",
        ),
        CheckConstraint("revision >= 1", name="revision_positive"),
        CheckConstraint(_LOCALE_SOURCE_ALLOWED, name="source_allowed"),
        CheckConstraint(_LOCALE_STATUS_ALLOWED, name="status_allowed"),
        CheckConstraint("length(locale) BETWEEN 2 AND 35", name="locale_length"),
        CheckConstraint("length(name) BETWEEN 1 AND 40", name="name_length"),
        CheckConstraint("length(description) <= 120", name="description_length"),
        CheckConstraint("length(language_notes) <= 500", name="language_notes_length"),
        Index("ix_ai_persona_locales_version_locale", "version_id", "locale"),
    )

    version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ai_persona_versions.id", ondelete="CASCADE"), nullable=False
    )
    locale: Mapped[str] = mapped_column(String(35), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    name: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(
        String(120), nullable=False, default="", server_default=""
    )
    language_notes: Mapped[str] = mapped_column(
        String(500), nullable=False, default="", server_default=""
    )
    # Reserved for the later eval-gated full-variant exception; never written in v1.
    prompt_template: Mapped[str | None] = mapped_column(Text, nullable=True)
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

    version: Mapped[AIPersonaVersion] = relationship(back_populates="locales")


class AIPersonaToolRule(UUIDPrimaryKeyMixin, Base):
    """Persona tool intent — intersected with grants/risk, never authority."""

    __tablename__ = "ai_persona_tool_rules"
    __table_args__ = (
        UniqueConstraint("version_id", "tool_key", name="uq_ai_persona_tool_rules_version_tool"),
        CheckConstraint(_TOOL_MODE_ALLOWED, name="mode_allowed"),
    )

    version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ai_persona_versions.id", ondelete="CASCADE"), nullable=False
    )
    tool_key: Mapped[str] = mapped_column(String(200), nullable=False)
    mode: Mapped[str] = mapped_column(
        String(10), nullable=False, default="inherit", server_default="inherit"
    )

    version: Mapped[AIPersonaVersion] = relationship(back_populates="tool_rules")


class AIPersonaSkillDefault(UUIDPrimaryKeyMixin, Base):
    """One persona-selected skill version and activation decision."""

    __tablename__ = "ai_persona_skill_defaults"
    __table_args__ = (
        UniqueConstraint(
            "version_id", "skill_key", name="uq_ai_persona_skill_defaults_version_skill"
        ),
        CheckConstraint(_ACTIVATION_ALLOWED, name="activation_allowed"),
        Index("ix_ai_persona_skill_defaults_version_priority", "version_id", "priority"),
    )

    version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ai_persona_versions.id", ondelete="CASCADE"), nullable=False
    )
    skill_key: Mapped[str] = mapped_column(String(80), nullable=False)
    skill_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("ai_skill_packs.id", ondelete="SET NULL"), nullable=True
    )
    activation: Mapped[str] = mapped_column(
        String(10), nullable=False, default="off", server_default="off"
    )
    variables: Mapped[dict] = mapped_column(
        StructuredJSON, nullable=False, default=dict, server_default=text("'{}'")
    )
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    version: Mapped[AIPersonaVersion] = relationship(back_populates="skill_defaults")


class AIPersonaDraft(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-persona admin working copy (identity/media + staged version).

    The published persona row and its immutable versions stay user-visible
    and unchanged until one atomic publish promotes this draft. Draft rows
    are system-scope only; user-scope edits publish directly. ``revision``
    is the compare-and-swap counter for PATCH/publish concurrency.
    """

    __tablename__ = "ai_persona_drafts"
    __table_args__ = (
        UniqueConstraint("persona_id", name="uq_ai_persona_drafts_persona_id"),
        CheckConstraint("revision >= 1", name="revision_positive"),
        CheckConstraint("name <> '' AND name_normalized <> ''", name="name_nonempty"),
        CheckConstraint("length(name) BETWEEN 1 AND 40", name="name_length"),
        CheckConstraint("length(description) <= 120", name="description_length"),
        CheckConstraint(_ICON_ALLOWED, name="icon_allowed"),
        CheckConstraint(_ACCENT_ALLOWED, name="accent_allowed"),
    )

    persona_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ai_personas.id", ondelete="CASCADE"), nullable=False
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    name: Mapped[str] = mapped_column(String(40), nullable=False)
    name_normalized: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(
        String(120), nullable=False, default="", server_default=""
    )
    icon: Mapped[str] = mapped_column(
        String(40), nullable=False, default="sparkles", server_default="sparkles"
    )
    accent: Mapped[str] = mapped_column(
        String(20), nullable=False, default="neutral", server_default="neutral"
    )
    avatar: Mapped[dict | None] = mapped_column(StructuredJSON, nullable=True)
    tags: Mapped[list] = mapped_column(
        StructuredJSON, nullable=False, default=list, server_default=text("'[]'")
    )
    version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("ai_persona_versions.id", ondelete="SET NULL"), nullable=True
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    persona: Mapped[AIPersona] = relationship(back_populates="draft")


class AIPersonaMediaAsset(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One tenant-owned content-addressed persona media metadata row.

    The canonical re-encoded bytes and bounded thumbnail live in the family
    object store (local filesystem on desktop/self-host, S3/Azure Blob on
    cloud deployments); this row stores only their opaque, tenant-scoped
    content-addressed object keys plus content type/dimensions/sizes. The
    asset is addressed by SHA-256 (``asset_id``/``sha256``) and scoped per
    uploader. ``kind`` distinguishes avatar (`512x512`, <=96 KiB canonical)
    from tag-logo (`128x128`, <=32 KiB) assets because the canonical
    dimensions/caps differ. Persona rows and drafts store only the asset
    reference; deletion/replacement reclamation removes objects + rows no
    live identity references.
    """

    __tablename__ = "ai_persona_media_assets"
    __table_args__ = (
        UniqueConstraint(
            "owner_user_id",
            "asset_id",
            "kind",
            name="uq_ai_persona_media_assets_owner_asset_kind",
        ),
        CheckConstraint("kind IN ('avatar', 'tag')", name="kind_allowed"),
        CheckConstraint("length(asset_id) = 64", name="asset_id_length"),
        CheckConstraint("length(sha256) = 64", name="sha256_length"),
        CheckConstraint(
            "length(object_key) BETWEEN 1 AND 1024 AND length(thumb_object_key) BETWEEN 1 AND 1024",
            name="object_keys_bounded",
        ),
        CheckConstraint("width > 0 AND height > 0", name="dimensions_positive"),
        CheckConstraint("bytes > 0", name="bytes_positive"),
        Index("ix_ai_persona_media_assets_asset_id", "asset_id"),
        Index("ix_ai_persona_media_assets_owner_kind", "owner_user_id", "kind"),
    )

    asset_id: Mapped[str] = mapped_column(String(64), nullable=False)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    content_type: Mapped[str] = mapped_column(String(40), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    object_key: Mapped[str] = mapped_column(String(1024), nullable=False)
    thumb_object_key: Mapped[str] = mapped_column(String(1024), nullable=False)
    thumb_width: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    thumb_height: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    thumb_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")


class AIPersonaDefault(UUIDPrimaryKeyMixin, Base):
    """One default persona per scope, with an admin-controlled lock."""

    __tablename__ = "ai_persona_defaults"
    __table_args__ = (
        CheckConstraint(_SCOPE_ALLOWED, name="scope_allowed"),
        CheckConstraint(_SCOPE_OWNER_ALLOWED, name="scope_owner_allowed"),
        Index(
            "uq_ai_persona_defaults_user_id",
            "user_id",
            unique=True,
            postgresql_where=text("user_id IS NOT NULL"),
            sqlite_where=text("user_id IS NOT NULL"),
        ),
        Index(
            "uq_ai_persona_defaults_system_scope",
            "scope",
            unique=True,
            postgresql_where=text("scope = 'system'"),
            sqlite_where=text("scope = 'system'"),
        ),
    )

    scope: Mapped[str] = mapped_column(String(10), nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    persona_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ai_personas.id", ondelete="CASCADE"), nullable=False
    )
    locked: Mapped[bool] = mapped_column(nullable=False, default=False, server_default=false())
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime(), nullable=False, default=_utcnow, server_default=func.now()
    )

    persona: Mapped[AIPersona] = relationship(back_populates="defaults")
