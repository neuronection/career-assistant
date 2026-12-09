"""The one CV content projection (plan 229 S0.2).

`project(blocks, snapshot)` returns the exact per-block content the
renderer prints: hidden blocks, ordering, `show_*` switches, date
formatting and every fixed/block cap are applied ONCE here. The renderer,
Markdown, DOCX, ATS text and lint all consume this projection, so the
preview and every export can no longer drift. The projection is derived at
read time and is never stored.

Renderer-only page-fit policy (`truncate`/`shrink`) is deliberately not
part of the projection: exports do not measure pages.
"""

import html
import math
import re
from dataclasses import dataclass
from typing import Any

from app.services.cv.cv_blocks import block_area, block_hidden, validate_blocks
from app.services.cv.cv_languages import display_cefr, is_proficiency_cert, proficiency_for

MONTHS = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
]


def summary_text(snapshot: dict) -> str:
    """The summary block's plain text (never `str()` the scalar dict)."""
    value = snapshot.get("summary")
    if isinstance(value, dict):
        return str(value.get("summary") or "")
    return str(value or "")


def esc(value: Any) -> str:
    """HTML-escape any interpolated value (never trust content)."""
    return html.escape(str(value if value is not None else ""), quote=True)


def format_period(start: Any, end: Any, date_format: str = "mon_yyyy") -> str:
    """Deterministic period label in the requested date format."""

    def side(raw: Any) -> str:
        text = str(raw or "").strip()
        if not text:
            return ""
        parts = text.split("-")
        if len(parts) == 2 and parts[0].isdigit() and len(parts[0]) == 4:
            year, month = parts[0], parts[1]
            if month.isdigit() and 1 <= int(month) <= 12:
                if date_format == "iso":
                    return f"{year}-{month}"
                if date_format == "eu":
                    return f"{month}/{year}"
                if date_format == "year":
                    return year
                return f"{MONTHS[int(month) - 1]} {year}"
            return year
        return text

    start_label, end_label = side(start), side(end or "")
    if start_label and end_label:
        return f"{start_label} - {end_label}"
    return start_label or end_label


_SAFE_URL = re.compile(r"^(https?://|mailto:|tel:)", re.IGNORECASE)
_PHOTO_DATA_URI = re.compile(
    r"^data:image/(?:png|jpe?g|webp);base64,[A-Za-z0-9+/=\s]+$", re.IGNORECASE
)


def safe_photo_uri(value: Any) -> str | None:
    """Only an inline raster data URI may reach an `<img>` or the print engine.

    Anything else (`http(s)`, `file:`, `javascript:`, a broken data URI) is
    dropped at render — the print path never fetches user-named origins.
    """
    text = str(value or "").strip()
    return text if _PHOTO_DATA_URI.match(text) else None


def _short_url(url: str) -> str:
    """Printable link address: no scheme, no www, no query/fragment."""
    short = re.sub(r"^[a-z][a-z0-9+.-]*://", "", url.strip(), flags=re.I)
    short = re.sub(r"^www\.", "", short, flags=re.I)
    short = short.split("?", 1)[0].split("#", 1)[0].rstrip("/")
    return short


_GENERIC_LINK_LABELS = frozenset({"other", "web", "website", "site", "link", "url"})


def display_link(link: dict) -> str:
    """Print-first link text: the address must be legible on paper."""
    short = _short_url(str(link.get("url") or ""))
    label = str(link.get("label") or "").strip()
    kind = str(link.get("kind") or "").strip().lower()
    if label.lower() in _GENERIC_LINK_LABELS or (kind and label.lower() == kind):
        label = ""
    if label and label.lower() != short.lower() and label.lower() not in short.lower():
        return f"{label} ({short})"
    return short


def safe_href(url: Any) -> str | None:
    """Scheme-allowlisted href for user-supplied URLs (never trust content)."""
    value = str(url or "").strip()
    return value if _SAFE_URL.match(value) else None


def first_link_target(links: list, wanted: str) -> str | None:
    """First scheme-allowlisted link matching the QR block's kind."""
    wanted = (wanted or "web").lower()
    for link in links:
        if not isinstance(link, dict):
            continue
        url = safe_href(link.get("url"))
        if url is None:
            continue
        kind = str(link.get("kind") or "").strip().lower()
        if wanted == "web" and kind not in ("github", "linkedin"):
            return url
        if wanted != "web" and kind == wanted:
            return url
    return None


def language_entry_text(entry: dict, props: Any, proficiency: dict) -> str:
    """One language entry's printed text (chips and list share it)."""
    label = str(entry.get("label") or entry.get("code") or "")
    level = str(entry.get("level") or "")
    text = f"{label} — {level}" if level else label
    if getattr(props, "show_cefr", False):
        band = display_cefr(level, proficiency.get(entry.get("code") or ""))
        if band:
            text = f"{text} ({band})"
    if getattr(props, "show_proficiency", False):
        cert = proficiency.get(entry.get("code") or "")
        if cert:
            issued = str(cert.get("start") or "")
            text = f"{text} · {cert.get('title') or ''}" + (f", {issued}" if issued else "")
    return text


def skill_text(skill: dict, props: Any) -> str:
    """One skill's plain text as the renderer prints it for this display."""
    label = str(skill.get("label") or "")
    if not getattr(props, "show_levels", False) or not skill.get("level"):
        return label
    if getattr(props, "display", "chips") == "list":
        return f"{label} level {skill['level']}/10"
    if getattr(props, "display", "chips") == "bars":
        return label
    return f"{label} {skill['level']}/10"


def skill_groups(skills: list[dict]) -> list[tuple[str, list[dict]]]:
    """Ordered `display="grouped"` buckets: title-cased category, then rows."""
    groups: dict[str, list[dict]] = {}
    for skill in skills:
        category = str(skill.get("category") or "").strip() if isinstance(skill, dict) else ""
        groups.setdefault(category.title() or "General", []).append(skill)
    return list(groups.items())


def synth_source_labels(entry: dict) -> list[str]:
    """The source labels a synth entry prints (chips and exports share them)."""
    return [
        str(ref.get("label") or ref.get("item_id") or "")
        for ref in entry.get("source_refs") or []
        if isinstance(ref, dict) and (ref.get("label") or ref.get("item_id"))
    ]


def _ordered(rows: list[dict], order: list[str], keys: tuple[str, ...]) -> list[dict]:
    """Apply a partial id order: named rows first, then the remainder."""
    if not order or not rows:
        return rows
    rank = {str(item_id): position for position, item_id in enumerate(order)}

    def first_rank(row: dict) -> int | None:
        for key in keys:
            if str(row.get(key) or "") in rank:
                return rank[str(row.get(key))]
        return None

    if not any(first_rank(row) is not None for row in rows):
        return rows
    head = [row for row in rows if first_rank(row) is not None]
    head.sort(key=lambda row: first_rank(row) or 0)
    tail = [row for row in rows if first_rank(row) is None]
    return head + tail


def _chosen(chosen: set[str], row: dict) -> bool:
    return str(row.get("id") or "") in chosen or str(row.get("label") or "") in chosen


def _clean_bullets(value: Any) -> list[dict]:
    if not isinstance(value, list):
        return []
    return [
        {"text": str(entry.get("text") or "")}
        for entry in value
        if isinstance(entry, dict) and str(entry.get("text") or "").strip()
    ]


@dataclass
class ProjectedBlock:
    """One block with every content prop already applied."""

    kind: str
    props: Any
    content: Any
    area: str = "main"
    hidden: bool = False


def _project_items(props: Any, snapshot: dict) -> list[dict]:
    items = [dict(item) for item in snapshot.get(props.source_key) or [] if isinstance(item, dict)]
    if props.kinds:
        items = [item for item in items if item.get("kind") in props.kinds]
    if props.exclude_proficiency:
        items = [item for item in items if not is_proficiency_cert(item)]
    items = _ordered(items, list(props.order), ("id",))
    items = items[: props.max_items]
    for item in items:
        if not props.show_org:
            for key in ("org", "institution", "issuer"):
                item.pop(key, None)
        if not props.show_description:
            item.pop("description", None)
            item.pop("detail", None)
        if props.show_achievements:
            item["achievements"] = _clean_bullets(item.get("achievements"))[: props.max_bullets]
        else:
            item["achievements"] = []
        if props.show_skills:
            item["skills"] = [str(skill) for skill in (item.get("skills") or [])][:8]
        else:
            item["skills"] = []
        if getattr(props, "show_links", False):
            item["links"] = [link for link in (item.get("links") or []) if isinstance(link, dict)][
                :3
            ]
        else:
            item["links"] = []
        item["_period"] = format_period(
            item.get("start") or item.get("issued"), item.get("end"), props.date_format
        )
    return items


def _project_skills(props: Any, snapshot: dict) -> list[dict]:
    skills = [dict(skill) for skill in snapshot.get("skills") or [] if isinstance(skill, dict)]
    if props.selected:
        chosen = {str(item_id) for item_id in props.selected}
        skills = [skill for skill in skills if _chosen(chosen, skill)]
    order = list(getattr(props, "order", None) or [])
    skills = _ordered(skills, order, ("id", "label"))
    skills = skills[: props.max_items]
    for skill in skills:
        skill["_text"] = skill_text(skill, props)
    return skills


def _project_languages(props: Any, snapshot: dict) -> list[dict]:
    languages = [
        dict(language) for language in snapshot.get("languages") or [] if isinstance(language, dict)
    ]
    proficiency = (
        proficiency_for(languages, snapshot.get("certifications") or [])
        if (props.show_cefr or props.show_proficiency)
        else {}
    )
    for language in languages:
        language["_text"] = language_entry_text(language, props, proficiency)
    return languages


def _project_synth(props: Any, snapshot: dict) -> list[dict]:
    entries = [dict(entry) for entry in snapshot.get("synth") or [] if isinstance(entry, dict)]
    selected = [str(item_id) for item_id in getattr(props, "selected", None) or []]
    # Plan 229 S0.4 (P1-6 narrowed): a Highlights section lists ONLY the
    # explicitly selected variants. The automatic all-candidates listing
    # is a Wave-2 decision, never an implicit default.
    if not selected:
        return []
    chosen = set(selected)
    entries = [entry for entry in entries if str(entry.get("id")) in chosen]
    entries = entries[: props.max_items]
    for entry in entries:
        entry["achievements"] = _clean_bullets(entry.get("achievements"))[:8]
        if not getattr(props, "show_source_chips", True):
            entry["source_refs"] = []
    return entries


def project(blocks: list[dict], snapshot: dict, *, language: str = "en") -> list[ProjectedBlock]:
    """Project blocks + snapshot to the exact per-block content that prints."""
    validated = validate_blocks(blocks)
    projected: list[ProjectedBlock] = []
    for index, (kind, validated_props) in enumerate(validated):
        props: Any = validated_props
        block = blocks[index]
        projected_block = ProjectedBlock(
            kind=kind,
            props=props,
            content=None,
            area=block_area(block),
            hidden=block_hidden(block),
        )
        if kind == "header":
            basics = dict(snapshot.get("basics") or {})
            if not safe_photo_uri(basics.get("photo")):
                basics.pop("photo", None)
            if not props.show_links:
                basics.pop("links", None)
            if not props.show_location:
                basics.pop("location", None)
            projected_block.content = basics
        elif kind == "summary":
            projected_block.content = summary_text(snapshot)[: props.max_chars]
        elif kind == "items":
            projected_block.content = _project_items(props, snapshot)
        elif kind == "skills":
            projected_block.content = _project_skills(props, snapshot)
        elif kind == "languages":
            projected_block.content = _project_languages(props, snapshot)
        elif kind == "achievements":
            rows = [
                dict(row) for row in snapshot.get("achievements") or [] if isinstance(row, dict)
            ]
            rows = [
                row
                for row in rows
                if not props.kinds or (row.get("kind") or "award") in props.kinds
            ][:10]
            projected_block.content = rows
        elif kind == "interests":
            projected_block.content = [
                dict(row) if isinstance(row, dict) else {"label": str(row)}
                for row in (snapshot.get("interests") or [])[: props.max_items]
            ]
        elif kind == "synth_items":
            projected_block.content = _project_synth(props, snapshot)
        elif kind == "custom_text":
            projected_block.content = str(props.text or "")
        elif kind == "letter":
            projected_block.content = [
                str(paragraph) for paragraph in props.paragraphs or [] if str(paragraph).strip()
            ]
        elif kind == "spacer":
            projected_block.content = int(props.height_mm)
        elif kind == "qr":
            basics = snapshot.get("basics") or {}
            projected_block.content = first_link_target(basics.get("links") or [], props.link_kind)
        else:
            projected_block.content = snapshot.get(kind)
        projected.append(projected_block)
    return projected


def is_empty(block: ProjectedBlock) -> bool:
    """Whether a projected block would print nothing (hides by default)."""
    if block.hidden:
        return True
    if block.kind == "header":
        return not (block.content or {}).get("name")
    if block.kind == "spacer":
        return False
    if block.kind == "qr":
        return block.content is None
    if block.kind in ("custom_text", "summary"):
        return not str(block.content or "").strip()
    if block.kind == "letter":
        return not block.content
    return not block.content


def blank_span(text: str, chars_per_line: int) -> int:
    """Wrapped line cost for the renderer's page estimate."""
    return sum(
        math.ceil(len(part) / chars_per_line) for part in (text or "").split("\n") if part.strip()
    )


__all__ = [
    "ProjectedBlock",
    "blank_span",
    "display_link",
    "esc",
    "first_link_target",
    "format_period",
    "is_empty",
    "language_entry_text",
    "project",
    "safe_href",
    "skill_groups",
    "skill_text",
    "summary_text",
    "synth_source_labels",
]
