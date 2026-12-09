"""CV Studio schemas: source-document extraction + CV records.

`CvSourceExtraction` is the validated shape stored on `documents.extraction`
for kind="cv" files. `OcrPagesResult` is the structured AI output for the
vision-OCR fallback. CV CRUD schemas cover the living
record; versioning snapshots land with's endpoints.
"""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import CvKind, CvPageSize, CvStatus
from app.services.cv.rich_text import validate_rich_text


class CvBullet(BaseModel):
    """One canonical CV bullet: `{"text"}` everywhere (plan 229)."""

    text: str = Field(max_length=500)

    @field_validator("text")
    @classmethod
    def _rich(cls, value: str) -> str:
        return validate_rich_text(value, 500)


def _tolerant_bullets(value):
    """Stored rows may carry older bullet shapes; never 500 on read."""
    if value is None or not isinstance(value, list):
        return None
    cleaned = []
    for entry in value:
        if isinstance(entry, dict):
            text = str(entry.get("text") or "").strip()
            if text:
                cleaned.append({"text": text[:500]})
    if value and not cleaned:
        return None
    return cleaned


class CvOverridePatch(BaseModel):
    """Typed per-item CV override.

    New writes are strict (the write gates refuse unrenderable fields and
    bad achievements); stored rows are read tolerantly — unknown keys ride
    along (`extra="allow"`), but every drawer field is typed and bounded.
    """

    model_config = ConfigDict(extra="allow")

    description: str | None = Field(default=None, max_length=4000)
    summary: str | None = Field(default=None, max_length=2000)
    achievements: list[CvBullet] | None = None
    # Drawer fields (typed + bounded; plan 229 security pass).
    title: str | None = Field(default=None, max_length=200)
    org: str | None = Field(default=None, max_length=200)
    start: str | None = Field(default=None, max_length=10)
    end: str | None = Field(default=None, max_length=10)
    name: str | None = Field(default=None, max_length=200)
    headline: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=50)
    location: str | None = Field(default=None, max_length=200)
    issuer: str | None = Field(default=None, max_length=200)
    date: str | None = Field(default=None, max_length=10)
    kind: str | None = Field(default=None, max_length=40)
    label: str | None = Field(default=None, max_length=200)
    category: str | None = Field(default=None, max_length=100)
    cefr: str | None = Field(default=None, max_length=10)
    code: str | None = Field(default=None, max_length=10)
    level: int | str | None = None
    skills: list[str] | None = Field(default=None, max_length=200)
    links: list[dict] | None = Field(default=None, max_length=3)

    @field_validator("description", "summary")
    @classmethod
    def _rich(cls, value: str | None, info) -> str | None:
        if value is None:
            return None
        return validate_rich_text(value, 4000 if info.field_name == "description" else 2000)

    @field_validator("achievements", mode="before")
    @classmethod
    def _bullets(cls, value):
        return _tolerant_bullets(value)

    @field_validator("skills")
    @classmethod
    def _skill_bounds(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned = [str(skill)[:100] for skill in value]
        return cleaned[:200]

    @field_validator("level")
    @classmethod
    def _level_bound(cls, value):
        if isinstance(value, int):
            return max(0, min(10, value))
        if isinstance(value, str):
            return value[:40]
        return value


class CvWorkingContent(BaseModel):
    """Typed working-content state; unknown top-level keys are preserved.

    `model_dump(exclude_unset=True)` on a write emits only the keys the
    caller provided, so an omitted `overrides` never erases the stored
    map (plan 229 S0.3). Blocks are capped and validated at write time so
    an unrenderable document can never be persisted.
    """

    model_config = ConfigDict(extra="allow")

    blocks: list[dict] = Field(default_factory=list, max_length=25)
    overrides: dict[str, CvOverridePatch] = Field(default_factory=dict, max_length=500)

    @field_validator("blocks")
    @classmethod
    def _valid_blocks(cls, value: list[dict]) -> list[dict]:
        if not value:
            return value
        from app.services.cv.cv_blocks import validate_blocks

        validate_blocks(value)
        return value

    @field_validator("overrides", mode="before")
    @classmethod
    def _tolerant_overrides(cls, value):
        if not isinstance(value, dict):
            return {}
        out: dict[str, dict] = {}
        for ref, patch in value.items():
            if not isinstance(patch, dict):
                continue
            clean = dict(patch)
            if "achievements" in clean:
                bullets = _tolerant_bullets(clean.get("achievements"))
                if bullets is None:
                    clean.pop("achievements", None)
                else:
                    clean["achievements"] = bullets
            out[str(ref)] = clean
        return out

    @field_validator("overrides")
    @classmethod
    def _patch_size(cls, value: dict[str, CvOverridePatch]) -> dict[str, CvOverridePatch]:
        import json

        for ref, patch in value.items():
            if len(json.dumps(patch.model_dump(mode="json"), separators=(",", ":"))) > 8192:
                raise ValueError(f"override patch {ref!r} exceeds 8 KiB")
        return value


class CvSourcePage(BaseModel):
    """One source page: recovered text + where it came from."""

    index: int = Field(ge=0)
    text: str = ""
    source: Literal["text_layer", "ocr_vision", "ocr_tesseract"]
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    image_path: str | None = None


class CvSourceExtraction(BaseModel):
    """Validated `documents.extraction` payload for kind="cv" files."""

    pages: list[CvSourcePage] = Field(default_factory=list, max_length=50)
    full_text: str = ""
    has_text_layer: bool = False
    ocr_used: bool = False
    content_sha256: str = Field(default="", max_length=64)
    engine: dict = Field(default_factory=dict)

    model_config = {"from_attributes": True}


class OcrPage(BaseModel):
    """One OCR'd page as returned by the vision model."""

    index: int = Field(ge=0)
    text: str = Field(min_length=1)
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)


class OcrPagesResult(BaseModel):
    """Structured output of the vision OCR task (one call per page batch)."""

    pages: list[OcrPage] = Field(max_length=10)


class CvContextRef(BaseModel):
    """A typed context item reference."""

    source_key: str = Field(min_length=1, max_length=60)
    item_id: str = Field(min_length=1, max_length=64)


class CvContextSelection(BaseModel):
    """Per-CV context selection: include-all-minus / none-plus / custom.

    `synth_pins`: per-item variant pinning — `{"source_key:item_id":
    synth_id}`; a pinned variant's text wins over the CV-local override and
    the profile source for the fields it carries (the pin overlay runs last).
    Unpinned items render verbatim profile text; starred variants make the
    default for their item."""

    mode: Literal["all", "none", "custom"] = "all"
    include: list[CvContextRef] = Field(default_factory=list, max_length=500)
    exclude: list[CvContextRef] = Field(default_factory=list, max_length=500)
    synth_pins: dict[str, str] = Field(default_factory=dict)

    @field_validator("synth_pins")
    @classmethod
    def _cap_pins(cls, pins: dict[str, str]) -> dict[str, str]:
        if len(pins) > 100:
            raise ValueError("synth_pins supports at most 100 pinned refs")
        for ref_key, synth_id in pins.items():
            if ":" not in ref_key or len(synth_id) > 64:
                raise ValueError(f"malformed synth pin: {ref_key!r}")
        return pins


class CvContextUpdate(BaseModel):
    """PUT /cv/{id}/context body: selection only, never the pins.

    The endpoint reads the stored context and replaces these three keys;
    `synth_pins` survive every context write (plan 229 S0.5)."""

    mode: Literal["all", "none", "custom"] = "all"
    include: list[CvContextRef] = Field(default_factory=list, max_length=500)
    exclude: list[CvContextRef] = Field(default_factory=list, max_length=500)


class CvContextItemToggleIn(BaseModel):
    """One surgical include/exclude toggle (per-mode transitions server-side)."""

    source_key: str = Field(min_length=1, max_length=60)
    item_id: str = Field(min_length=1, max_length=64)
    included: bool


class CvDocumentCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    kind: CvKind = CvKind.RESUME
    language: str = Field(default="en", min_length=2, max_length=10)
    page_size: CvPageSize = CvPageSize.A4
    max_pages: int = Field(default=1, ge=1, le=10)
    target_posting_id: uuid.UUID | None = None
    template_id: uuid.UUID | None = None
    photo_document_id: uuid.UUID | None = None
    source_document_id: uuid.UUID | None = None
    context: CvContextSelection = Field(default_factory=CvContextSelection)


class CvDocumentUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    status: CvStatus | None = None
    language: str | None = Field(default=None, min_length=2, max_length=10)
    page_size: CvPageSize | None = None
    max_pages: int | None = Field(default=None, ge=1, le=10)
    target_posting_id: uuid.UUID | None = None
    template_id: uuid.UUID | None = None
    photo_document_id: uuid.UUID | None = None
    working_content: CvWorkingContent | None = None
    context: CvContextSelection | None = None
    expected_updated_at: datetime | None = None


class CvVersionOut(BaseModel):
    id: uuid.UUID
    version: int
    content: dict
    context_resolution: dict
    content_hash: str
    created_by: str
    created_at: datetime

    model_config = {"from_attributes": True}


class CvDocumentOut(BaseModel):
    id: uuid.UUID
    title: str
    kind: CvKind
    target_posting_id: uuid.UUID | None = None
    template_id: uuid.UUID | None = None
    photo_document_id: uuid.UUID | None = None
    language: str
    page_size: CvPageSize
    max_pages: int
    status: CvStatus
    working_content: dict
    context: dict
    source_document_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime
    latest_version: int | None = None

    model_config = {"from_attributes": True}

    @field_validator("context", mode="before")
    @classmethod
    def _validate_context(cls, value):
        if isinstance(value, dict) and value:
            CvContextSelection.model_validate(value)
        return value


class CvContextItemInfo(BaseModel):
    """One resolvable item as shown in the editor's source tree."""

    item_id: str
    label: str
    detail: str = ""


class CvContextSourceOut(BaseModel):
    key: str
    label: str
    description: str
    items: list[CvContextItemInfo] = Field(default_factory=list)


class CvContextSourcesOut(BaseModel):
    sources: list[CvContextSourceOut]


class CvContextItemRef(BaseModel):
    """Trace ref: one resolved item inside a compiled snapshot."""

    source_key: str
    item_id: str
    label: str = ""
    updated_at: str | None = None


class CvResolutionOut(BaseModel):
    snapshot: dict
    snapshot_index: dict[str, list[str]]
    items: list[CvContextItemRef]
    resolved_at: datetime
    synth_applied: dict[str, str] = Field(default_factory=dict)


class CvSynthPinIn(BaseModel):
    """Surgical single-slot pin write: star (or unstar, `synth_id=None`)
    ONE item's variant on one CV — never a whole-map replace."""

    source_key: str = Field(min_length=1, max_length=60)
    item_id: str = Field(min_length=1, max_length=64)
    synth_id: str | None = Field(default=None, max_length=64)


class CvPinRefIn(BaseModel):
    """One pinned item ref (detach materializes then unpins)."""

    source_key: str = Field(min_length=1, max_length=60)
    item_id: str = Field(min_length=1, max_length=64)


class CvPreviewOut(BaseModel):
    html: str
    metrics: dict
    resolution: CvResolutionOut
    blocks: list[dict] = Field(default_factory=list)


class CvCompileOut(BaseModel):
    version: CvVersionOut
    html: str
    metrics: dict


class CvContextStatusOut(BaseModel):
    has_baseline: bool
    stale: bool
    changed: list[CvContextItemRef] = Field(default_factory=list)
    added: list[CvContextItemRef] = Field(default_factory=list)
    removed: list[CvContextItemRef] = Field(default_factory=list)


class CvCoverageRef(BaseModel):
    """One context item in the coverage matrix (stable ids only)."""

    source_key: str = Field(min_length=1, max_length=60)
    item_id: str = Field(min_length=1, max_length=64)
    label: str = Field(default="", max_length=200)


class CvCoverageMatrix(BaseModel):
    """Content-coverage audit over the user's selected context.

    `available` = the three lists combined; the user's include/exclude
    selection is authoritative, so matrix entries only ever name items
    the selection permits.
    """

    included: list[CvCoverageRef] = Field(default_factory=list)
    dropped: list[CvCoverageRef] = Field(default_factory=list)
    missing: list[CvCoverageRef] = Field(default_factory=list)


class CvTemplateMeta(BaseModel):
    """Template meta for the builder's Template tab (plan 71)."""

    id: str
    title: str
    owned: bool
    ats_safe: bool


class CvDesignOut(BaseModel):
    """The CV's effective design tokens + template meta."""

    design: dict
    template: CvTemplateMeta | None = None
