"""CV block-kind registry: pluggable layout units, like
connectors (26) / triggers (29) / question kinds (37).

Each kind binds a pydantic props schema, sample data for gallery previews,
and renderer behavior (implemented in `cv_renderer`). New kinds register
via `register_block_kind` (entry-point extensible later) and must pass the
contract kit: props round-trip + sample renders + renderer parity.
"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.errors import ValidationError
from app.services.cv.rich_text import validate_rich_text

HEX_COLOR = "^#[0-9a-fA-F]{6}$"


class BlockContainer(BaseModel):
    """Per-block container override; every field optional = inherit design."""

    model_config = {"extra": "forbid"}

    container: Literal["inherit", "flat", "tinted", "card", "outline", "accent-bar"] = "inherit"
    background: str | None = Field(default=None, pattern=HEX_COLOR)
    border_color: str | None = Field(default=None, pattern=HEX_COLOR)
    radius: int | None = Field(default=None, ge=0, le=8)
    padding_mm: int | None = Field(default=None, ge=1, le=10)


GLOBAL_FIELD_PROMPTS: dict[str, str] = {
    "__handling__": (
        "Use only the facts present in the provided context. Never invent "
        "employers, dates, numbers or skills. Keep dates month-precision."
    ),
    "summary": "2-3 sentences, evidence-based, no first person pronouns.",
    "experience.description": "1-2 tight lines per item; achievements over duties.",
    "experience.achievements": "Start with a strong verb; keep any real metrics.",
    "skills": "Keep taxonomy labels verbatim; group by category when possible.",
    "education": "Most recent first; program before institution.",
    "languages": "Use the CEFR-mapped profile level, never exaggerate.",
    "interests": "Max 6, most role-relevant first.",
}

SAMPLE_SNAPSHOT: dict = {
    "basics": {
        "name": "Alex Sample",
        "headline": "Aspiring software engineer",
        "email": "alex@example.com",
        "phone": "+30 555 0100",
        "location": "Athens, GR",
        "links": [
            {
                "kind": "website",
                "url": "https://alexsample.dev",
                "label": "portfolio",
            },
            {
                "kind": "github",
                "url": "https://github.com/alexsample",
                "label": "github",
            },
        ],
        # Deterministic neutral placeholder so gallery previews of
        # photo-enabled templates sell the layout (renders only when a
        # template enables the photo).
        "photo": (
            "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' "
            "viewBox='0 0 100 100'%3E%3Crect width='100' height='100' "
            "fill='%23dbe3ea'/%3E%3Ccircle cx='50' cy='38' r='17' "
            "fill='%238fa3b5'/%3E%3Cpath d='M18 96a32 32 0 0 1 64 0z' "
            "fill='%238fa3b5'/%3E%3C/svg%3E"
        ),
    },
    "summary": (
        "Motivated computer-science student with hands-on internship "
        "experience and a track record of shipping small tools end to end."
    ),
    "experience": [
        {
            "id": "exp-1",
            "title": "Software Intern",
            "org": "Sample Corp",
            "start": "2024-06",
            "end": "2024-09",
            "description": "Built internal tooling for the QA team.",
            "skills": ["Python", "Git"],
            "achievements": [{"text": "Cut manual test setup from 2h to 20min"}],
        }
    ],
    "education": [
        {
            "program": "BSc Computer Science",
            "institution": "University of Sample",
            "department": "School of Computing",
            "level": "bachelor",
            "start": "2022-09",
            "end": "",
        }
    ],
    "certifications": [],
    "projects": [
        {
            "id": "proj-1",
            "title": "Campus events app",
            "start": "2023-02",
            "end": "2023-06",
            "description": "Weekend project used by 200 students.",
            "skills": ["React"],
            "achievements": [],
        }
    ],
    "skills": [
        {"label": "Python", "level": 7, "category": "programming"},
        {"label": "SQL", "level": 5, "category": "programming"},
        {"label": "Git", "level": 6, "category": "tooling"},
    ],
    "languages": [{"code": "en", "label": "English", "level": "advanced"}],
    "achievements": [
        {
            "title": "Hackathon winner",
            "issuer": "SampleCon",
            "date": "2025-03",
            "kind": "award",
        }
    ],
    "interests": [{"label": "Open source"}, {"label": "Board games"}],
    "synth": [
        {
            "id": "synth-1",
            "title": "Software Intern",
            "description": "Internship rewritten for backend roles.",
            "achievements": [{"text": "Cut manual QA setup from 2h to 20min"}],
            "source_refs": [
                {
                    "source_key": "experience",
                    "item_id": "exp-1",
                    "label": "Software Intern",
                }
            ],
        }
    ],
}


class HeaderProps(BaseModel):
    show_links: bool = True
    show_location: bool = True


class SummaryProps(BaseModel):
    icon: str | None = Field(default=None, max_length=30)
    title: str = Field(default="Summary", max_length=60)
    max_chars: int = Field(default=600, ge=200, le=1200)
    container: BlockContainer = Field(default_factory=BlockContainer)


class ItemsBlockProps(BaseModel):
    """Experience / education / certifications style item lists."""

    icon: str | None = Field(default=None, max_length=30)
    title: str = Field(default="", max_length=60)
    source_key: str = Field(min_length=1, max_length=60)
    # Optional kind filter (empty = all kinds). Lets one template split
    # the experience buckets into separate sections (Work / Projects).
    kinds: list[Literal["job", "internship", "project", "freelance", "volunteer"]] = Field(
        default_factory=list, max_length=5
    )
    max_items: int = Field(default=10, ge=1, le=30)
    # Item-id ordering (snapshot row ids; snapshot rows carry their
    # context `id`). A partial list means "these first, then the
    # remainder in resolved order" — robust against removed items. The
    # user's order also decides what `max_items` truncation keeps.
    order: list[str] = Field(default_factory=list, max_length=200)
    # Bullets printed per item (plan 229): the projection owns the cap;
    # `set_bullets` stores up to 12 and each block decides what shows.
    max_bullets: int = Field(default=8, ge=1, le=12)
    show_skills: bool = True
    show_achievements: bool = True
    # Per-item links (repo / demo / article) — print-first short urls.
    # Off by default so existing templates never shift.
    show_links: bool = False
    show_org: bool = True
    show_description: bool = True
    date_format: Literal["mon_yyyy", "iso", "eu", "year"] = "mon_yyyy"
    style: Literal["list", "timeline"] = "list"
    # Date placement for item heads: `auto` pins the period top-right
    # when the line fits and stacks it under the title in tight columns;
    # `inline` never wraps; `stacked` always gives the period its own
    # line between title and org (classic tight-column resumes).
    date_position: Literal["auto", "inline", "stacked"] = "auto"
    # Drop language-proficiency certificates here when the languages
    # block claims them inline (they print once, under Languages).
    exclude_proficiency: bool = Field(default=False)
    container: BlockContainer = Field(default_factory=BlockContainer)


class SkillsProps(BaseModel):
    icon: str | None = Field(default=None, max_length=30)
    title: str = Field(default="Skills", max_length=60)
    display: Literal["chips", "list", "grouped", "bars"] = "chips"
    show_levels: bool = False
    max_items: int = Field(default=18, ge=1, le=40)
    # Per-item subset of the resolved skills (context item ids = skill
    # uuids); empty or absent = render all (default behavior).
    selected: list[str] = Field(default_factory=list, max_length=200)
    # Explicit display order (context item ids), like ItemsBlockProps.order.
    order: list[str] = Field(default_factory=list, max_length=200)
    container: BlockContainer = Field(default_factory=BlockContainer)


class LanguagesProps(BaseModel):
    icon: str | None = Field(default=None, max_length=30)
    title: str = Field(default="Languages", max_length=60)
    display: Literal["chips", "list"] = "chips"
    # "English — Advanced (C1)": representative CEFR band next to the level.
    show_cefr: bool = False
    # Append the latest language-proficiency certificate inline
    # ("… · EF SET, Jun 2025"); pair with `exclude_proficiency` on the
    # certifications `items` block to print it once.
    show_proficiency: bool = False
    container: BlockContainer = Field(default_factory=BlockContainer)


AchievementKind = Literal["award", "honor", "publication", "extracurricular"]


def _default_achievement_kinds() -> list[AchievementKind]:
    return ["award", "honor", "publication", "extracurricular"]


class AchievementsProps(BaseModel):
    icon: str | None = Field(default=None, max_length=30)
    title: str = Field(default="Achievements", max_length=60)
    kinds: list[AchievementKind] = Field(
        default_factory=_default_achievement_kinds,
        max_length=4,
    )
    container: BlockContainer = Field(default_factory=BlockContainer)


class InterestsProps(BaseModel):
    icon: str | None = Field(default=None, max_length=30)
    title: str = Field(default="Interests", max_length=60)
    max_items: int = Field(default=6, ge=1, le=20)
    container: BlockContainer = Field(default_factory=BlockContainer)


class CustomTextProps(BaseModel):
    icon: str | None = Field(default=None, max_length=30)
    title: str = Field(min_length=1, max_length=60)
    text: str = Field(default="", max_length=2000)
    container: BlockContainer = Field(default_factory=BlockContainer)

    @field_validator("text")
    @classmethod
    def _rich(cls, value: str) -> str:
        # Custom text intentionally carries `- ` bullet lines (rendered by
        # `custom_text_blocks`); normalize each line's inline markdown while
        # preserving the bullet prefix and paragraph breaks.
        lines: list[str] = []
        for raw_line in str(value or "").splitlines():
            stripped = raw_line.strip()
            if stripped.startswith(("- ", "* ")):
                lines.append(stripped[:2] + validate_rich_text(stripped[2:], 2000))
            else:
                lines.append(validate_rich_text(stripped, 2000))
        return "\n".join(lines)[:2000]


class LetterProps(BaseModel):
    """Cover-letter body: recipient block + salutation +
    paragraphs + closing; the sender header rides the `header` block."""

    recipient_name: str = Field(default="", max_length=120)
    recipient_org: str = Field(default="", max_length=120)
    date_label: str = Field(default="", max_length=40)
    subject: str = Field(default="", max_length=200)
    salutation: str = Field(default="Dear Hiring Team,", min_length=1, max_length=80)
    paragraphs: list[str] = Field(default_factory=list, max_length=8)
    closing: str = Field(default="Sincerely,", min_length=1, max_length=80)
    show_signature: bool = True
    container: BlockContainer = Field(default_factory=BlockContainer)


class SpacerProps(BaseModel):
    height_mm: int = Field(default=4, ge=2, le=20)


class QRProps(BaseModel):
    """Scannable QR panel over one allowlisted profile link.

    Deterministic pick: the FIRST `basics.links` entry whose `kind`
    matches `link_kind` ("web" matches any non-social kind); scheme
    allowlist applies (`_safe_href`); nothing matches ⇒ the block
    hides like every empty block."""

    link_kind: Literal["web", "github", "linkedin"] = "web"
    size_mm: int = Field(default=24, ge=10, le=40)
    container: BlockContainer = Field(default_factory=BlockContainer)


class SynthItemsProps(BaseModel):
    """Synthesized-variant highlights("Custom highlights" section).

    Entries render the `synth` snapshot key computed per CV in
    `CvBuilderService.resolution`: active variants whose refs match the
    CV's language/posting, deduped to the `match_for_user` winner per
    ref (excluded in `prefer` mode where the variant already renders
    inside its referenced item). `selected` (synth item ids) limits the
    listing; empty = all applicable. Stale variants list too (parity
    with the overlay) — the config UI surfaces staleness.
    """

    icon: str | None = Field(default=None, max_length=30)
    title: str = Field(default="Highlights", max_length=60)
    selected: list[str] = Field(default_factory=list, max_length=40)
    show_source_chips: bool = True
    max_items: int = Field(default=6, ge=1, le=20)
    container: BlockContainer = Field(default_factory=BlockContainer)


class BlockSpec:
    """Registry entry: props schema + sample data + renderer contract."""

    def __init__(self, kind: str, props_schema: type[BaseModel], sample: dict):
        self.kind = kind
        self.props_schema = props_schema
        self.sample = sample


BUILTIN_BLOCKS: dict[str, BlockSpec] = {
    "header": BlockSpec("header", HeaderProps, {}),
    "summary": BlockSpec("summary", SummaryProps, {"title": "Summary", "max_chars": 600}),
    "items": BlockSpec(
        "items",
        ItemsBlockProps,
        {
            "title": "Experience",
            "source_key": "experience",
            "max_items": 10,
            "show_skills": True,
            "show_achievements": True,
        },
    ),
    "skills": BlockSpec(
        "skills", SkillsProps, {"title": "Skills", "display": "chips", "max_items": 18}
    ),
    "languages": BlockSpec("languages", LanguagesProps, {"title": "Languages"}),
    "achievements": BlockSpec("achievements", AchievementsProps, {"title": "Achievements"}),
    "interests": BlockSpec("interests", InterestsProps, {"title": "Interests", "max_items": 6}),
    "custom_text": BlockSpec(
        "custom_text",
        CustomTextProps,
        {"title": "Custom", "text": "Custom section text."},
    ),
    "letter": BlockSpec(
        "letter",
        LetterProps,
        {
            "recipient_name": "Alex Sample",
            "recipient_org": "Sample Corp",
            "date_label": "Jun 2024",
            "salutation": "Dear Hiring Team,",
            "paragraphs": [
                "I am applying for the Software Intern role. During my "
                "internship I shipped internal QA tooling end to end.",
                "My coursework and projects gave me the Python and Git habits your team builds on.",
            ],
            "closing": "Sincerely,",
            "show_signature": True,
        },
    ),
    "spacer": BlockSpec("spacer", SpacerProps, {"height_mm": 4}),
    "qr": BlockSpec(
        "qr",
        QRProps,
        {"size_mm": 24, "link_kind": "web"},
    ),
    "synth_items": BlockSpec(
        "synth_items",
        SynthItemsProps,
        {"title": "Highlights", "max_items": 6, "show_source_chips": True},
    ),
}

REGISTRY: dict[str, BlockSpec] = dict(BUILTIN_BLOCKS)

# Layout areas a template declares. Sidebar templates have two; `single`
# layouts render everything into `main` (the sidebar mark is ignored).
CV_AREAS = ("main", "sidebar")


def block_area(block: dict) -> str:
    """The layout area a block is assigned to (`area`, legacy `column`)."""
    area = block.get("area") or block.get("column")
    return "sidebar" if area == "sidebar" else "main"


def block_hidden(block: dict) -> bool:
    """Whether the block is hidden from rendering/exports (`hidden` flag)."""
    return block.get("hidden") is True


def register_block_kind(spec: BlockSpec) -> None:
    """Register a new block kind (entry-point extensible later)."""
    if spec.kind in REGISTRY:
        raise ValidationError(f"Block kind already registered: {spec.kind}")
    REGISTRY[spec.kind] = spec


def _heal_required_props(spec: "BlockSpec", props: dict) -> dict | None:
    """Registry-sourced backfill for REQUIRED fields the AI omitted.

    Deterministic healing, one honest step: only model-required fields
    (no schema default) that the registry's own sample announces are
    filled in — optional fields stay untouched so bad values remain
    validation errors. None = the sample cannot help either."""
    schema = spec.props_schema
    try:
        required = {name for name, field in schema.model_fields.items() if field.is_required()}
    except Exception:
        return None
    healed = dict(props)
    filled = False
    for name in required:
        if name in healed and healed[name] not in (None, "", {}, []):
            continue
        if name not in spec.sample:
            continue
        value = spec.sample[name]
        if value in (None, "", {}, []):
            continue
        healed[name] = value
        filled = True
    return healed if filled else None


def validate_blocks(blocks: list[dict]) -> list[tuple[str, BaseModel]]:
    """Validate every block against its registry kind (hard-reject unknown).

    AI-drafted props may omit required fields with clean schema defaults
    (e.g. an `items` block without `source_key`): such props are HEALED
    from the registry sample — required-field backfill only, optional
    fields untouched — before validation. Returns (kind, validated_props)
    pairs; raises ValidationError with a per-block report otherwise.
    """
    validated: list[tuple[str, BaseModel]] = []
    problems: list[str] = []
    for index, block in enumerate(blocks):
        kind = block.get("kind")
        if not isinstance(kind, str):
            problems.append(f"block {index}: missing kind")
            continue
        spec = REGISTRY.get(kind)
        if spec is None:
            problems.append(f"block {index}: unknown kind {kind!r}")
            continue
        props_in = dict(block.get("props") or {})
        try:
            props = spec.props_schema.model_validate(props_in)
        except Exception:
            healed = _heal_required_props(spec, props_in)
            if healed is None:
                try:
                    props = spec.props_schema.model_validate(props_in)
                except Exception as exc:
                    problems.append(f"block {index} ({kind}): {exc}")
                    continue
            else:
                try:
                    props = spec.props_schema.model_validate(healed)
                except Exception as exc:
                    problems.append(f"block {index} ({kind}): {exc}")
                    continue
        validated.append((kind, props))
    if problems:
        raise ValidationError("; ".join(problems))
    return validated


def block_contract_kit() -> dict[str, BlockSpec]:
    """Every registered kind (contract-kit test target)."""
    return dict(REGISTRY)
