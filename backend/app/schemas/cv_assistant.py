"""CV builder copilot schemas: the typed operation vocabulary.

The copilot's model output is a `CvBuilderTurn`: an answer plus a bounded
list of tagged operations. Every operation validates against the same
registries the API uses (block kinds, design tokens, context sources) at
application time — the schema only fixes the shape, never the values.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.cv import CvContextRef


class SetTemplateOp(BaseModel):
    """Point the CV at a readable template (bank or the owner's own)."""

    op: Literal["set_template"] = "set_template"
    template_id: str = Field(min_length=8, max_length=64)


class ApplyThemeOp(BaseModel):
    """Apply a curated theme (key from the themes registry)."""

    op: Literal["apply_theme"] = "apply_theme"
    theme_key: str = Field(min_length=1, max_length=64)


class UpdateDesignOp(BaseModel):
    """Patch design tokens on the rendered template (duplicate-if-bank).

    Null values are allowed so optional tokens (e.g. `chip_text_color`)
    can be reset to their derived default."""

    op: Literal["update_design"] = "update_design"
    design: dict[str, str | int | float | bool | None] = Field(min_length=1, max_length=30)


class SetContextOp(BaseModel):
    """Replace the context selection (same contract as PUT /cv/{id}/context)."""

    op: Literal["set_context"] = "set_context"
    mode: Literal["all", "none", "custom"] = "custom"
    include: list[CvContextRef] = Field(default_factory=list, max_length=200)
    exclude: list[CvContextRef] = Field(default_factory=list, max_length=200)
    # Synth state (plan 72): omitted = keep the CV's current values, so
    # context edits don't wipe the user's per-item variant stars.
    synth_pins: dict[str, str] | None = Field(default=None, max_length=100)


class SetDocOptionsOp(BaseModel):
    """Document-level options: title, page size, page budget, language."""

    op: Literal["set_doc_options"] = "set_doc_options"
    title: str | None = Field(default=None, min_length=1, max_length=200)
    page_size: Literal["a4", "letter"] | None = None
    max_pages: int | None = Field(default=None, ge=1, le=10)
    language: str | None = Field(default=None, min_length=2, max_length=10)


class AddBlockOp(BaseModel):
    """Append (or insert at a position) one registry-valid block."""

    op: Literal["add_block"] = "add_block"
    kind: str = Field(min_length=1, max_length=40)
    props: dict = Field(default_factory=dict, max_length=30)
    position: int | None = Field(default=None, ge=0, le=24)
    area: Literal["main", "sidebar"] | None = Field(default=None)


class RemoveBlockOp(BaseModel):
    """Drop the block at a context-listed index."""

    op: Literal["remove_block"] = "remove_block"
    block_index: int = Field(ge=0, le=24)


class MoveBlockOp(BaseModel):
    """Move one block to a new position (bounds-clamped)."""

    op: Literal["move_block"] = "move_block"
    block_index: int = Field(ge=0, le=24)
    to_index: int = Field(ge=0, le=24)


class SetBlockAreaOp(BaseModel):
    """Assign one block to a layout area (quick-swap sidebar/main)."""

    op: Literal["set_block_area"] = "set_block_area"
    block_index: int = Field(ge=0, le=24)
    area: Literal["main", "sidebar"]


class UpdateBlockPropsOp(BaseModel):
    """Merge a props patch into the block at a context-listed index.

    Null values are allowed so optional fields (e.g. a per-block heading
    `icon`) can be reset to their schema default."""

    op: Literal["update_block_props"] = "update_block_props"
    block_index: int = Field(ge=0, le=24)
    props: dict[str, str | int | float | bool | list | dict | None] = Field(
        min_length=1, max_length=30
    )


class SetBulletsOp(BaseModel):
    """Bullet-list rewrite over one resolved item on THIS CV (plan 107)."""

    op: Literal["set_bullets"] = "set_bullets"
    source_key: Literal["experience", "projects", "volunteer"]
    item_id: str = Field(min_length=1, max_length=64)
    bullets: list[str] = Field(min_length=0, max_length=12)

    @field_validator("bullets")
    @classmethod
    def _clamp(cls, bullets: list[str]) -> list[str]:
        cleaned = []
        for bullet in bullets:
            text = bullet.strip()[:500]
            if text:
                cleaned.append(text)
        return cleaned


class SetOverrideOp(BaseModel):
    """Field patch over one resolved context item (editor override)."""

    op: Literal["set_override"] = "set_override"
    source_key: str = Field(min_length=1, max_length=40)
    item_id: str = Field(min_length=1, max_length=64)
    field: str = Field(min_length=1, max_length=80)
    value: str = Field(min_length=1, max_length=4000)

    @field_validator("value")
    @classmethod
    def _rich(cls, value: str) -> str:
        from app.services.cv.rich_text import validate_rich_text

        return validate_rich_text(value, 4000)


class UpsertVariantOp(BaseModel):
    """Full-entry synthesized variant for THIS CV (restyle/summarize).

    Drafted through the audited CV_SYNTH funnel inside the copilot turn,
    activated AND starred on this CV in one operation (plan-104
    follow-up: the prompt's 'prefer a variant' guidance needs an op that
    actually exists). The profile item is never modified."""

    op: Literal["upsert_variant"] = "upsert_variant"
    source_key: str = Field(min_length=1, max_length=40)
    item_id: str = Field(min_length=1, max_length=64)
    action: Literal["restyle", "summarize"] = "restyle"
    instruction: str = Field(
        default="",
        max_length=600,
        description="Optional SHORT steering sentence.",
    )


BuilderOp = Annotated[
    SetTemplateOp
    | ApplyThemeOp
    | UpdateDesignOp
    | SetContextOp
    | SetDocOptionsOp
    | AddBlockOp
    | RemoveBlockOp
    | MoveBlockOp
    | SetBlockAreaOp
    | UpdateBlockPropsOp
    | SetOverrideOp
    | SetBulletsOp
    | UpsertVariantOp,
    Field(discriminator="op"),
]


class CvBuilderTurn(BaseModel):
    """One copilot turn: reply text + bounded operation plan."""

    answer: str = Field(min_length=1, max_length=4000)
    operations: list[BuilderOp] = Field(default_factory=list, max_length=12)
    need_visual_review: bool = False


class OpResult(BaseModel):
    """Application outcome of one operation (failed ops never abort)."""

    op: str
    ok: bool
    detail: str = Field(default="", max_length=300)
    # Bullets the section(s) will not print because `max_bullets` is lower
    # than the stored list (Plan 230 renders "N more not shown").
    dropped_bullets: int = 0
    # The styled template version the op landed on — polish-loop
    # coalescing reads this to keep restyling the SAME draft.
    styled: dict | None = None


class CvOpsRequest(BaseModel):
    """UI-driven builder operations (plan 71): the copilot's op
    vocabulary applied through the same audited path."""

    ops: list[BuilderOp] = Field(default_factory=list, max_length=12)


class CvOpsOut(BaseModel):
    """Application results + the refreshed builder state in one round
    trip (`template_id` reflects private-copy re-pointing)."""

    results: list[OpResult]
    state: dict
