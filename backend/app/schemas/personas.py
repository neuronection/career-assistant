"""Persona API schemas (plan 87a §9).

Request models never accept ``scope``/``user_id``/``template_engine`` as
authority: the router fixes scope, and the server assigns the engine. Unknown
keys are rejected so a client cannot smuggle a scope or engine through.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_serializer

LOCALE_PATTERN = r"^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$"
PersonaIcon = Literal[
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
]
PersonaAccent = Literal["primary", "ai", "success", "warning", "neutral"]
LocaleSource = Literal["authored", "machine"]
LocaleInputSource = Literal["machine"]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ToolRuleIn(_StrictModel):
    tool_key: str = Field(min_length=1, max_length=200)
    mode: Literal["inherit", "allow", "deny"] = "inherit"


class ToolRuleOut(BaseModel):
    tool_key: str
    mode: str
    title: str | None = None
    group: str | None = None
    risk_class: str | None = None
    available: bool = True
    entitled: bool = True
    reason: str | None = None


class SkillDefaultIn(_StrictModel):
    skill_key: str = Field(min_length=1, max_length=80)
    skill_version_id: UUID | None = None
    activation: Literal["always", "available", "manual", "off"] = "off"
    variables: dict[str, str | int | float | bool] = Field(default_factory=dict)
    priority: int = Field(default=0, ge=0, le=1000)


class SkillDefaultOut(BaseModel):
    skill_key: str
    skill_version_id: UUID | None = None
    activation: str
    variables: dict = Field(default_factory=dict)
    priority: int = 0
    title: str | None = None
    available: bool = True


class LocaleVariantIn(_StrictModel):
    locale: str = Field(min_length=2, max_length=35, pattern=LOCALE_PATTERN)
    name: str = Field(min_length=1, max_length=40)
    description: str = Field(default="", max_length=120)
    language_notes: str = Field(default="", max_length=500)
    source: LocaleInputSource | None = None


class LocaleVariantOut(BaseModel):
    id: UUID
    locale: str
    revision: int
    name: str
    description: str
    language_notes: str
    status: str
    source: str
    source_hash: str | None = None
    reviewed_by: UUID | None = None
    reviewed_at: datetime | None = None


class PersonaVersionOut(BaseModel):
    id: UUID
    version: int
    default_locale: str
    prompt_template: str
    template_engine: str
    variables_schema: dict = Field(default_factory=dict)
    response_language: str
    language_notes: str
    generation_config: dict = Field(default_factory=dict)
    content_hash: str
    published_at: datetime | None = None
    created_at: datetime


class PersonaAvatar(_StrictModel):
    data_url: str | None = None
    asset_id: str | None = None
    url: str | None = None

    @model_serializer(mode="wrap")
    def _serialize(self, handler):
        data = handler(self)
        if self.data_url is None:
            data.pop("data_url", None)
        if self.asset_id is not None:
            data.pop("data_url", None)
            if self.url is None:
                data.pop("url", None)
        else:
            data.pop("asset_id", None)
            data.pop("url", None)
        return data


class PersonaTag(_StrictModel):
    label: str
    icon: str | None = None
    image_url: str | None = None
    asset_id: str | None = None
    url: str | None = None

    @model_serializer(mode="wrap")
    def _serialize(self, handler):
        data = handler(self)
        if self.asset_id is not None:
            data.pop("image_url", None)
            if self.icon is None:
                data.pop("icon", None)
            if self.url is None:
                data.pop("url", None)
        else:
            data.pop("asset_id", None)
            data.pop("url", None)
        return data


class PersonaMediaAssetRead(BaseModel):
    asset_id: str
    kind: Literal["avatar", "tag"]
    url: str
    thumb_url: str
    width: int
    height: int
    bytes: int
    content_type: str
    sha256: str


class PersonaCreate(_StrictModel):
    name: str = Field(min_length=1, max_length=40)
    description: str = Field(default="", max_length=120)
    icon: PersonaIcon = "sparkles"
    accent: PersonaAccent = "neutral"
    avatar: PersonaAvatar | None = None
    tags: list[PersonaTag] = Field(default_factory=list)
    key: str | None = Field(default=None, max_length=64)
    prompt_template: str = ""
    template_engine: str | None = None
    default_locale: str = Field(default="en", min_length=2, max_length=35, pattern=LOCALE_PATTERN)
    response_language: str = Field(default="auto", max_length=35)
    language_notes: str = Field(default="", max_length=500)
    generation_config: dict = Field(default_factory=dict)
    copyable: bool = True
    tool_rules: list[ToolRuleIn] = Field(default_factory=list, max_length=200)
    skill_defaults: list[SkillDefaultIn] = Field(default_factory=list, max_length=20)
    locales: list[LocaleVariantIn] = Field(default_factory=list, max_length=50)


class PersonaUpdate(_StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    description: str | None = Field(default=None, max_length=120)
    icon: PersonaIcon | None = None
    accent: PersonaAccent | None = None
    avatar: PersonaAvatar | None = None
    tags: list[PersonaTag] | None = None
    prompt_template: str | None = None
    template_engine: str | None = None
    default_locale: str | None = Field(
        default=None, min_length=2, max_length=35, pattern=LOCALE_PATTERN
    )
    response_language: str | None = Field(default=None, max_length=35)
    language_notes: str | None = Field(default=None, max_length=500)
    generation_config: dict | None = None
    copyable: bool | None = None
    tool_rules: list[ToolRuleIn] | None = Field(default=None, max_length=200)
    skill_defaults: list[SkillDefaultIn] | None = Field(default=None, max_length=20)
    locales: list[LocaleVariantIn] | None = Field(default=None, max_length=50)
    expected_revision: int | None = Field(default=None, ge=0)


class DuplicateIn(_StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)


class PersonaOut(BaseModel):
    id: UUID
    key: str
    scope: str
    name: str
    description: str
    icon: str
    accent: str
    avatar: PersonaAvatar | None = None
    tags: list[PersonaTag] = Field(default_factory=list)
    status: str
    copyable: bool
    forked_from_id: UUID | None = None
    current_version_id: UUID | None = None
    is_default: bool = False
    default_locked: bool = False
    has_draft: bool = False
    draft_revision: int | None = None
    is_mine: bool = False
    dropped_tool_keys: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class PersonaDetailOut(PersonaOut):
    current_version: PersonaVersionOut | None = None
    versions: list[PersonaVersionOut] = Field(default_factory=list)
    tools: list[ToolRuleOut] = Field(default_factory=list)
    skills: list[SkillDefaultOut] = Field(default_factory=list)
    locales: list[LocaleVariantOut] = Field(default_factory=list)


class PersonaListOut(BaseModel):
    personas: list[PersonaOut] = Field(default_factory=list)


class ToolCatalogEntry(BaseModel):
    key: str
    title: str
    group: str
    risk_class: str
    available: bool = True
    entitled: bool = True
    always_on: bool = False


class PinnedPersonaOut(BaseModel):
    persona_id: UUID
    persona_locale: str | None = None
    name: str | None = None
    state: Literal["ok", "archived", "deleted"] = "ok"


class DefaultPersonaOut(BaseModel):
    persona_id: UUID | None = None
    scope: str | None = None
    locked: bool = False


class PersonaBootstrapOut(BaseModel):
    enabled: bool
    personas: list[PersonaOut] = Field(default_factory=list)
    default: DefaultPersonaOut | None = None
    pinned: PinnedPersonaOut | Literal["deleted", "archived"] | None = None
    tool_catalog: list[ToolCatalogEntry] = Field(default_factory=list)
    unavailable_tools: list[str] = Field(default_factory=list)
    localize_available: bool = False
    localize_disabled_reason: Literal["disabled", "unassigned"] | None = None


class PreviewIn(_StrictModel):
    sample: dict[str, str | int | float | bool] = Field(default_factory=dict)
    prompt_template: str | None = None
    language_notes: str | None = None


class AdminPreviewIn(PreviewIn):
    """Preview any system-persona version, including an unpublished draft.

    ``version`` selects a stored version; ``prompt_template`` overrides the
    stored prompt without persisting it (the editor previews the unsaved
    draft). Both follow the restricted renderer and the code-owned allowlist.
    """

    version: int | None = Field(default=None, ge=1)


class PreviewOut(BaseModel):
    rendered_persona_layer: str
    token_estimate: int
    unknown_variables: list[str] = Field(default_factory=list)
    fallback: bool = False


class PersonaDefaultIn(_StrictModel):
    persona_id: UUID


class PersonaDefaultLockIn(_StrictModel):
    locked: bool


class PersonaSwitchIn(_StrictModel):
    persona_id: UUID
    locale: str | None = Field(default=None, min_length=2, max_length=35, pattern=LOCALE_PATTERN)


class PersonaSwitchOut(BaseModel):
    session_id: UUID
    persona_id: UUID | None = None
    persona_locale: str | None = None


class PublishIn(_StrictModel):
    change_note: str = Field(min_length=1, max_length=500)
    confirm_diff_hash: str = Field(min_length=1, max_length=64)
    expected_revision: int | None = Field(default=None, ge=0)


class VersionDiffOut(BaseModel):
    from_version: int
    to_version: int
    prompt_diff: str
    tool_diff: list[dict] = Field(default_factory=list)
    skill_diff: list[dict] = Field(default_factory=list)
    identity_diff: list[dict] = Field(default_factory=list)
    locale_diff: list[dict] = Field(default_factory=list)
    diff_hash: str


class AdminPersonaListOut(BaseModel):
    personas: list[PersonaOut] = Field(default_factory=list)


class PersonaLocalizeSource(_StrictModel):
    name: str = Field(min_length=1, max_length=40)
    description: str = Field(default="", max_length=120)
    language_notes: str = Field(default="", max_length=500)


class PersonaLocalizeIn(_StrictModel):
    source_locale: str = Field(min_length=2, max_length=35, pattern=LOCALE_PATTERN)
    source: PersonaLocalizeSource
    target_locales: list[str] = Field(min_length=1, max_length=5)
    phi_attestation: bool | None = None
    persona_id: UUID | None = None


class PersonaLocalizationOut(BaseModel):
    locale: str
    name: str
    description: str
    language_notes: str
    source: Literal["machine"] = "machine"
    warnings: list[str] | None = None


class PersonaLocalizeOut(BaseModel):
    localizations: list[PersonaLocalizationOut] = Field(default_factory=list)
