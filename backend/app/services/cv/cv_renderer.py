# ruff: noqa: E501 -- long immutable template/message strings; reflow when touched
"""Deterministic CV renderer: the ONLY render path.

Pure function of (template content, context snapshot, options) →
print-ready HTML + layout metrics. Same inputs always produce byte-equal
output (preview, exports, and visual-review all share this path). Page
margins live in `@page` for print and are mirrored onto `body` in
`@media screen` so previews show the exact content box the PDF gets.
All interpolated values are HTML-escaped; the output never references
external assets (CSP-safe: no fonts, scripts, or images fetched from the
network).
"""

import math
import re
from dataclasses import dataclass, field
from typing import Any

from app.models.enums import CvOverflowPolicy, CvPageSize
from app.schemas.cv_template import DesignTokens, TemplateContent
from app.services.cv.cv_projection import (
    ProjectedBlock,
    esc,
    is_empty,
    project,
    safe_photo_uri,
)
from app.services.cv.cv_projection import (
    display_link as _display_link,
)
from app.services.cv.cv_projection import (
    format_period as _projection_format_period,
)
from app.services.cv.cv_projection import (
    safe_href as _safe_href,
)

# Card-section shadow tiers for the `elevation` design token (M3-style;
# print-tuned — faint even at "raised", invisible on "none").
ELEVATION_SHADOWS = {
    "soft": "0 0.6mm 1.6mm rgba(15, 23, 42, 0.10)",
    "raised": "0 1mm 3mm rgba(15, 23, 42, 0.16)",
}


FONT_STACKS = {
    "sans": "-apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif",
    "serif": "Georgia, 'Times New Roman', serif",
    "mixed": None,  # headings serif, body sans
    "geometric": "'Century Gothic', 'Avenir Next', 'Futura', Verdana, sans-serif",
    # Embedded OFL stacks (cv_fonts): inline @font-face, zero network.
    # The system stacks trail as graceful degradation when the vendored
    # files are absent.
    "embedded-sans": "'Inter Embedded', -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif",
    "embedded-serif": "'Source Serif 4 Embedded', Georgia, 'Times New Roman', serif",
}

DATE_FORMATS = {"mon_yyyy", "iso", "eu", "year"}

SOURCE_DEFAULT_TITLES: dict[str, dict[str, str]] = {
    "en": {
        "experience": "Work Experience",
        "education": "Education",
        "certifications": "Certifications",
        "projects": "Projects",
        "volunteer": "Volunteering",
    },
    "el": {
        "experience": "Εργασιακή Εμπειρία",
        "education": "Εκπαίδευση",
        "certifications": "Πιστοποιήσεις",
        "projects": "Έργα",
        "volunteer": "Εθελοντισμός",
    },
    "de": {
        "experience": "Berufserfahrung",
        "education": "Ausbildung",
        "certifications": "Zertifikate",
        "projects": "Projekte",
        "volunteer": "Ehrenamt",
    },
}


def default_section_title(source_key: str, language: str = "en") -> str:
    """Localized default heading for a context source; user-typed
    block titles always win over this."""
    table = SOURCE_DEFAULT_TITLES.get(language) or SOURCE_DEFAULT_TITLES["en"]
    return table.get(source_key, source_key)


PAGE_MM = {"a4": (210, 297), "letter": (216, 279)}
DENSITY_MARGIN_MM = {"compact": 8, "normal": 12, "roomy": 16}


def _page_margin_mm(design: DesignTokens) -> int:
    """Effective page margin: explicit template override, else density default."""
    if design.margin_mm is not None:
        return design.margin_mm
    return DENSITY_MARGIN_MM[design.density]


def inline_md(value: Any) -> str:
    """Escape, then apply the minimal inline markup: **bold**, *italic*,
    [text](https://url|mailto:…). Everything else stays literal text."""
    text = esc(value)
    while True:
        strong = re.search(r"\*\*(.+?)\*\*", text)
        if strong:
            text = (
                text[: strong.start()]
                + f"<strong>{strong.group(1)}</strong>"
                + text[strong.end() :]
            )
            continue
        em = re.search(r"\*(.+?)\*", text)
        if em:
            text = text[: em.start()] + f"<em>{em.group(1)}</em>" + text[em.end() :]
            continue
        break
    return _MD_LINK.sub(r'<a href="\2">\1</a>', text)


def prose_html(value: Any) -> str:
    """Inline markdown plus hard line breaks: runs of newlines collapse
    to a single break (max one newline — display-side twin of
    `normalize_rich_text`; also heals prose stored before that cap),
    then each break prints as ``<br>``."""
    text = re.sub(r"\s*\n\s*", "\n", inline_md(value))
    return text.replace("\n", "<br>")


_MD_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+|mailto:[^)\s]+)\)")


def custom_text_blocks(text: str) -> list[tuple[str, list[str]]]:
    """Split custom text into renderable blocks.

    Blank lines separate paragraphs; consecutive lines starting with
    "- " group into one bullet list. Returns ("p", [line]) and
    ("ul", [items]) pairs so every export shares one structure.
    """
    blocks: list[tuple[str, list[str]]] = []
    bullets: list[str] = []

    def flush() -> None:
        nonlocal bullets
        if bullets:
            blocks.append(("ul", bullets))
            bullets = []

    for raw_line in str(text).splitlines():
        line = raw_line.strip()
        if not line:
            flush()
            continue
        if line.startswith("- ") or line.startswith("* "):
            bullets.append(line[2:])
            continue
        flush()
        blocks.append(("p", [line]))
    flush()
    return blocks


def format_period(start: Any, end: Any, date_format: str = "mon_yyyy") -> str:
    """Deterministic period label in the requested date format."""
    return _projection_format_period(start, end, date_format)


@dataclass
class RenderMetrics:
    """Heuristic layout metrics backing the deterministic lint.

    Estimates are deliberately conservative; they power overflow/empty
    detection without a rendering engine.
    """

    estimated_lines: int = 0
    lines_per_page: int = 0
    estimated_pages: int = 1
    max_pages: int = 1
    empty_blocks: list[str] = field(default_factory=list)
    truncated: int = 0
    overflow: bool = False


@dataclass
class RenderResult:
    html: str
    metrics: RenderMetrics


def _lines_per_page(design: DesignTokens, page_size: str) -> int:
    _width_mm, height_mm = PAGE_MM[page_size]
    usable = height_mm - 2 * _page_margin_mm(design)
    line_mm = design.base_size_pt * 0.3528 * design.line_height
    return max(20, int(usable / line_mm))


def _chars_per_line(design: DesignTokens, page_size: str, width_share: float = 1.0) -> int:
    """Average characters one text line holds at the current geometry.

    `width_share` narrows the estimate for sidebar columns; ~0.48em per
    char is a conservative average for the font stacks in use.
    """
    width_mm, _ = PAGE_MM[page_size]
    usable_width = (width_mm - 2 * _page_margin_mm(design)) * max(0.1, min(width_share, 1.0))
    char_mm = design.base_size_pt * 0.3528 * 0.48
    return max(20, int(usable_width / char_mm))


def _wrap_lines(text: str, chars_per_line: int) -> int:
    """Wrapped line cost, honoring hard breaks (each line wraps alone)."""
    return sum(
        math.ceil(len(part) / chars_per_line) for part in (text or "").split("\n") if part.strip()
    )


def _pages_for(main_lines: int, sidebar_lines: int, lpp: int, two_columns: bool) -> int:
    """Page extent from per-column line costs.

    Columns flow independently side by side, so a true two-column
    layout fills max(main, sidebar) pages — not the sum — while a
    single-column layout stacks everything into one flow.
    """
    if not two_columns:
        return max(1, math.ceil((main_lines + sidebar_lines) / lpp))
    main_pages = max(1, math.ceil(main_lines / lpp)) if main_lines else 1
    sidebar_pages = max(1, math.ceil(sidebar_lines / lpp)) if sidebar_lines else 1
    return max(main_pages, sidebar_pages)


def _block_lines(
    block: ProjectedBlock,
    design: DesignTokens,
    page_size: str = CvPageSize.A4.value,
    width_share: float = 1.0,
) -> int:
    """Estimated line cost of one projected block.

    The projection already applied every content prop and cap, so this
    estimator measures exactly what the renderer prints. Column-aware
    (a sidebar block wraps ~3x sooner than the main column) so
    shrink/truncate fire on the content that actually overflows.
    """
    kind, props, content = block.kind, block.props, block.content
    chars = _chars_per_line(design, page_size, width_share)
    if kind == "header":
        basics = content or {}
        lines = 2
        if getattr(design, "show_photo", False) and basics.get("photo"):
            lines += max(0, int(design.photo_size_mm / (design.base_size_pt * 0.3528)))
        contact = " ".join(
            str(basics.get(field) or "") for field in ("email", "phone", "location")
        ) + " ".join(
            _display_link(link) if isinstance(link, dict) else ""
            for link in basics.get("links") or []
        )
        return lines + _wrap_lines(contact, chars)
    if kind == "summary":
        return _wrap_lines(str(content or ""), chars) + 1
    if kind == "items":
        lines = 1
        for item in content or []:
            lines += 2  # head + spacing
            if getattr(props, "show_org", True) and (
                item.get("org") or item.get("institution") or item.get("issuer")
            ):
                lines += 1  # org sits on its own line under the head
            if getattr(props, "date_position", "auto") == "stacked" and (
                item.get("start") or item.get("issued") or item.get("end")
            ):
                lines += 1  # stacked date takes its own line
            detail = str(item.get("description") or item.get("detail") or "").strip()
            if props.show_description and detail:
                lines += _wrap_lines(detail, chars)
            for achievement in item.get("achievements") or []:
                text = str(achievement.get("text") or "")
                lines += max(1, _wrap_lines(text, chars))
        return lines
    if kind == "synth_items":
        lines = 1
        for entry in content or []:
            lines += 2
            detail = str(entry.get("description") or "").strip()
            if detail:
                lines += _wrap_lines(detail, chars)
            for bullet in entry.get("achievements") or []:
                lines += max(1, _wrap_lines(str(bullet.get("text") or ""), chars))
            if props.show_source_chips:
                lines += 1
        return lines
    if kind == "skills":
        skill_rows = content or []
        count = len(skill_rows)
        chips_per_row = max(2, chars // 14)
        lines = math.ceil(count / chips_per_row)
        if getattr(props, "display", "chips") == "grouped":
            lines += sum(
                1 for skill in skill_rows if isinstance(skill, dict) and skill.get("category")
            )
        return lines + 1
    if kind == "languages":
        rows = content or []
        count = 1 if rows else 0
        extra = 0
        if getattr(props, "show_proficiency", False):
            extra += sum(1 for row in rows if " · " in str(row.get("_text") or ""))
        if getattr(props, "display", "chips") == "list":
            count = min(len(rows), 8) + extra
        return math.ceil(count / max(2, chars // 16)) + 1
    if kind == "achievements":
        lines = 1
        for achievement in content or []:
            text = str(achievement.get("title") or "") if isinstance(achievement, dict) else ""
            lines += max(1, _wrap_lines(text, chars))
        return lines
    if kind == "interests":
        count = len(content or [])
        return math.ceil(count / max(2, chars // 12)) + 1
    if kind == "custom_text":
        return _wrap_lines(str(content or ""), chars) + 1
    if kind == "letter":
        paragraphs = content or []
        lines = sum(_wrap_lines(text, chars) for text in paragraphs) + 3
        if props.recipient_name or props.recipient_org:
            lines += 1
        if props.date_label:
            lines += 1
        return lines
    if kind == "spacer":
        return max(1, int(content or 0) // 5)
    if kind == "qr":
        return max(1, int(getattr(props, "size_mm", 24) // 5)) + 1
    return 1


def _contact_line(basics: dict, props: Any, design: Any = None) -> str:
    from app.services.cv.cv_icons import LINK_KIND_ICONS, icon

    show_icons = bool(getattr(design, "show_icons", False))

    def piece(name: str, text: str, url: str | None = None, css_class: str = "") -> str:
        mark = icon(name) if show_icons else ""
        body = esc(text)
        href = _safe_href(url) if url else None
        value = f'<a href="{esc(href)}">{body}</a>' if href else body
        css = f" {css_class}" if css_class else ""
        return f"<span class='cpi{css}'>{mark}{value}</span>"

    parts = []
    if basics.get("email"):
        email = str(basics["email"]).strip()
        parts.append(piece("mail", email, f"mailto:{email}"))
    if basics.get("phone"):
        phone = str(basics["phone"]).strip()
        parts.append(piece("phone", phone, "tel:" + re.sub(r"\s+", "", phone)))
    if props.show_location and basics.get("location"):
        parts.append(piece("location", basics["location"]))
    if props.show_links:
        for link in basics.get("links") or []:
            url = str(link.get("url") or "").strip()
            href = _safe_href(url)
            if not href:
                continue  # a scheme-unsafe URL is never printed as text
            display = _display_link(link)
            if display:
                parts.append(
                    piece(
                        LINK_KIND_ICONS.get(link.get("kind"), "link"),
                        display,
                        href,
                        css_class="lnk",
                    )
                )
    if show_icons:
        return "<span class='contact-icons'>" + " ".join(parts) + "</span>"
    return " <span class='sep'>·</span> ".join(parts)


def _render_items(items: list, props: Any) -> str:
    rows = []
    for item in items:
        title = esc(item.get("title") or item.get("program") or item.get("label") or "")
        org = (
            esc(item.get("org") or item.get("institution") or item.get("issuer") or "")
            if props.show_org
            else ""
        )
        period = esc(str(item.get("_period") or ""))
        if not title and org:
            title, org = org, ""
        head = f"<span class='item-title'>{title}</span>"
        if period:
            head += f"<span class='item-period'>{period}</span>"
        fragments = [f"<li><div class='item-head'>{head}</div>"]
        if org:
            fragments.append(f"<div class='item-org'>{org}</div>")
        detail = str(item.get("description") or item.get("detail") or "").strip()
        if detail and props.show_description:
            fragments.append(f"<p class='item-detail'>{prose_html(detail)}</p>")
        if props.show_achievements and item.get("achievements"):
            bullets = "".join(
                f"<li>{inline_md(str(a.get('text') or ''))}</li>" for a in item["achievements"]
            )
            fragments.append(f"<ul class='ach'>{bullets}</ul>")
        if props.show_skills and item.get("skills"):
            chips = "".join(f"<span class='chip'>{esc(s)}</span>" for s in item["skills"])
            fragments.append(f"<div class='chips'>{chips}</div>")
        if getattr(props, "show_links", False) and item.get("links"):
            shown = [_display_link(link) for link in item["links"] if isinstance(link, dict)]
            shown = [text for text in shown if text]
            if shown:
                fragments.append(f"<p class='item-links'>{esc(' · '.join(shown))}</p>")
        fragments.append("</li>")
        rows.append("".join(fragments))
    classes = ["items"]
    if getattr(props, "style", "list") == "timeline":
        classes.append("items-timeline")
    date_position = getattr(props, "date_position", "auto") or "auto"
    if date_position != "auto":
        classes.append(f"date-{date_position}")
    return f"<ul class='{' '.join(classes)}'>{''.join(rows)}</ul>"


def _container_of(props: Any, design: Any) -> tuple[str, str]:
    """Resolve a block's container to (css classes, inline style)."""
    container = getattr(props, "container", None) or _NoContainer()
    mode = getattr(container, "container", "inherit")
    base_mode = (
        mode if mode != "inherit" else ("card" if design.section_style == "card" else "flat")
    )
    classes: list[str] = ["cv-block"]
    styles: list[str] = []
    if base_mode in ("card", "tinted"):
        classes.append("cv-card")
        styles.append(
            f"background:{container.background or f'color-mix(in srgb, {design.accent_color} 6%, {design.background_color})'}"
        )
    if base_mode == "outline":
        classes.append("cv-outline")
        styles.append(f"border:0.4mm solid {container.border_color or design.border_color}")
    if base_mode == "accent-bar":
        classes.append("cv-accentbar")
        styles.append(f"border-left:1mm solid {container.border_color or design.accent_color}")
    if container.radius is not None:
        styles.append(f"border-radius:{container.radius}mm")
    elif base_mode in ("card", "tinted", "outline", "accent-bar"):
        styles.append(f"border-radius:{design.corner_radius}mm")
    if container.padding_mm is not None:
        styles.append(f"padding:{container.padding_mm}mm")
    elif base_mode in ("card", "tinted", "outline", "accent-bar"):
        styles.append("padding:2.5mm 3.5mm")
    style = ";".join(styles)
    return " ".join(classes), f" style='{esc(style)}'" if style else ""


class _NoContainer:
    container = "inherit"
    background = None
    border_color = None
    radius = None
    padding_mm = None


def _section_tag(kind: str, title: str, body: str, design: Any, props: Any = None) -> str:
    """Wrap a section body with the resolved container style."""
    classes, style = _container_of(props, design) if props is not None else ("cv-block", "")
    marker = ""
    if title and getattr(design, "show_heading_icons", False):
        from app.services.cv.cv_icons import SECTION_KIND_ICONS, icon

        name = getattr(props, "icon", None)
        if name is None:
            name = SECTION_KIND_ICONS.get(kind, "")
        glyph = icon(name)
        if glyph:
            marker = f"<span class='h-icn'>{glyph}</span>"
    heading = f"<h2>{marker}{esc(title)}</h2>" if title else ""
    return f"<section class='{classes}'{style}>{heading}{body}</section>"


def _render_block(
    block: ProjectedBlock,
    design: Any = None,
    language: str = "en",
    snapshot: dict | None = None,
) -> tuple[str, bool]:
    """Returns (html, had_content) for one projected block."""
    design = design or DesignTokens()
    kind, props, content = block.kind, block.props, block.content
    if kind == "header":
        basics = content or {}
        headline = esc(basics.get("headline") or "")
        name_raw = str(basics.get("name") or "")
        if getattr(design, "name_style", "plain") == "accent_surname" and " " in name_raw:
            head, surname = name_raw.rsplit(" ", 1)
            name_html = f"{esc(head)} <span class='name-accent'>{esc(surname)}</span>"
        else:
            name_html = esc(name_raw)
        contact = _contact_line(basics, props, design)
        photo = ""
        photo_uri = safe_photo_uri(basics.get("photo"))
        if design.show_photo and photo_uri:
            radius = {
                "circle": "50%",
                "rounded": "3mm",
                "square": "0",
                "arch": "50% 50% 0 0",
            }[design.photo_shape]
            photo_h = (
                round(design.photo_size_mm * 1.15, 1)
                if design.photo_shape == "arch"
                else design.photo_size_mm
            )
            photo = (
                f"<img class='cv-photo' src='{esc(photo_uri)}' alt='' "
                f"style='width:{design.photo_size_mm}mm;height:{photo_h}mm;"
                f"border-radius:{radius}'/>"
            )
        inner = (
            f"<h1>{name_html}</h1>"
            + (f"<p class='headline'>{headline}</p>" if headline else "")
            + (f"<p class='contact'>{contact}</p>" if contact else "")
        )
        body = (
            f"<div class='cv-header-row'>{photo}<div class='cv-header-main'>{inner}</div></div>"
            if photo
            else inner
        )
        return f"<header class='cv-header'>{body}</header>", bool(basics.get("name"))
    if kind == "summary":
        text = str(content or "")
        if not text:
            return "", False
        return (
            _section_tag(
                "summary",
                props.title,
                f"<p class='summary'>{inline_md(text)}</p>",
                design,
                props,
            ),
            True,
        )
    if kind == "items":
        items = content or []
        if not items:
            return "", False
        title = props.title or default_section_title(props.source_key, language)
        return (
            _section_tag("items", title, _render_items(items, props), design, props),
            True,
        )
    if kind == "synth_items":
        entries = content or []
        if not entries:
            return "", False
        rows = []
        for entry in entries:
            head = f"<span class='item-title'>{esc(entry.get('title') or '')}</span>"
            fragments = [f"<li><div class='item-head'>{head}</div>"]
            detail = str(entry.get("description") or "").strip()
            if detail:
                fragments.append(f"<p class='item-detail'>{prose_html(detail)}</p>")
            bullets = [str(text.get("text") or "") for text in entry.get("achievements") or []]
            if bullets:
                bullet_html = "".join(f"<li>{inline_md(str(text))}</li>" for text in bullets)
                fragments.append(f"<ul class='ach'>{bullet_html}</ul>")
            if props.show_source_chips:
                chips = "".join(
                    f"<span class='chip'>{esc(str(ref.get('label') or ref.get('item_id') or ''))}</span>"
                    for ref in entry.get("source_refs") or []
                    if isinstance(ref, dict)
                )
                if chips:
                    fragments.append(f"<div class='chips'>{chips}</div>")
            fragments.append("</li>")
            rows.append("".join(fragments))
        return (
            _section_tag(
                "synth_items",
                props.title,
                f"<ul class='items'>{''.join(rows)}</ul>",
                design,
                props,
            ),
            True,
        )
    if kind == "skills":
        shown = content or []
        if not shown:
            return "", False

        def _chip(skill: Any) -> str:
            label = esc(skill.get("label") if isinstance(skill, dict) else skill)
            level = (
                f" <em>{skill['level']}/10</em>"
                if props.show_levels and isinstance(skill, dict) and skill.get("level")
                else ""
            )
            return f"<span class='chip'>{label}{level}</span>"

        if props.display == "list":
            body = (
                "<ul class='items'>"
                + "".join(
                    f"<li>{esc(s.get('label') or s)}"
                    + (
                        f" <span class='item-period'>level {s['level']}/10</span>"
                        if props.show_levels and isinstance(s, dict) and s.get("level")
                        else ""
                    )
                    + "</li>"
                    for s in shown
                )
                + "</ul>"
            )
        elif props.display == "bars":
            rows = []
            for skill in shown:
                label = esc(skill.get("label") if isinstance(skill, dict) else skill)
                level = skill.get("level") if isinstance(skill, dict) else None
                pct = max(0, min(100, int((level or 0) * 10)))
                rows.append(
                    f"<div class='bar-row'><span class='bar-label'>{label}</span>"
                    f"<span class='bar'><span class='bar-fill' style='width:{pct}%'></span></span></div>"
                )
            body = "<div class='bars'>" + "".join(rows) + "</div>"
        elif props.display == "grouped":
            groups: dict[str, list[str]] = {}
            for skill in shown:
                category = (
                    str(skill.get("category") or "").strip() if isinstance(skill, dict) else ""
                )
                groups.setdefault(category.title() or "General", []).append(_chip(skill))
            body = "".join(
                f"<div class='skill-group'><p class='skill-cat'>{esc(category)}</p>"
                f"<div class='chips'>{''.join(chips)}</div></div>"
                for category, chips in groups.items()
            )
        else:
            body = "<div class='chips'>" + "".join(_chip(s) for s in shown) + "</div>"
        return _section_tag("skills", props.title, body, design, props), True
    if kind == "languages":
        entries = content or []
        if not entries:
            return "", False
        if props.display == "list":
            body = (
                "<ul class='items'>"
                + "".join(f"<li>{esc(entry.get('_text') or '')}</li>" for entry in entries)
                + "</ul>"
            )
        else:
            body = (
                "<div class='chips'>"
                + "".join(
                    f"<span class='chip'>{esc(entry.get('_text') or '')}</span>"
                    for entry in entries
                )
                + "</div>"
            )
        return _section_tag("languages", props.title, body, design, props), True
    if kind == "achievements":
        allowed = content or []
        if not allowed:
            return "", False
        achievement_rows = "".join(
            f"<li><span class='item-title'>{esc(a.get('title') or a)}</span>"
            + (f" <span class='item-org'>{esc(a['issuer'])}</span>" if a.get("issuer") else "")
            + (
                f" <span class='item-period'>{esc(a.get('date', ''))}</span>"
                if a.get("date")
                else ""
            )
            + "</li>"
            for a in allowed
        )
        return (
            _section_tag(
                "achievements",
                props.title,
                f"<ul class='items'>{achievement_rows}</ul>",
                design,
                props,
            ),
            True,
        )
    if kind == "interests":
        interests = content or []
        if not interests:
            return "", False
        chips = "".join(
            f"<span class='chip'>{esc(i.get('label') if isinstance(i, dict) else i)}</span>"
            for i in interests
        )
        return (
            _section_tag(
                "interests",
                props.title,
                f"<div class='chips'>{chips}</div>",
                design,
                props,
            ),
            True,
        )
    if kind == "custom_text":
        text = str(content or "")
        if not text.strip():
            return "", False
        body = "".join(
            "<ul>" + "".join(f"<li>{inline_md(item)}</li>" for item in items) + "</ul>"
            if block_kind == "ul"
            else f"<p>{inline_md(items[0])}</p>"
            for block_kind, items in custom_text_blocks(text)
        )
        return (
            _section_tag("custom_text", props.title, body, design, props),
            True,
        )
    if kind == "letter":
        paragraphs = content or []
        if not paragraphs:
            return "", False
        meta: list[str] = []
        if props.recipient_name:
            meta.append(f"<div>{esc(props.recipient_name)}</div>")
        if props.recipient_org:
            meta.append(f"<div>{esc(props.recipient_org)}</div>")
        body = ""
        if meta or props.date_label:
            body += (
                "<div class='letter-meta'>"
                + f"<div>{''.join(meta)}</div>"
                + (
                    f"<div class='letter-date'>{esc(props.date_label)}</div>"
                    if props.date_label
                    else ""
                )
                + "</div>"
            )
        if props.subject:
            body += f"<p class='letter-subject'><strong>{esc(props.subject)}</strong></p>"
        body += f"<p class='letter-salutation'>{esc(props.salutation)}</p>"
        body += "".join(f"<p class='letter-p'>{inline_md(text)}</p>" for text in paragraphs)
        body += f"<p class='letter-closing'>{esc(props.closing)}</p>"
        if props.show_signature:
            name = str(((snapshot or {}).get("basics") or {}).get("name") or "")
            if name:
                body += f"<p class='letter-signature'>{esc(name)}</p>"
        return _section_tag("letter", "", body, design, props), True
    if kind == "spacer":
        return f"<div style='height:{int(content or 0)}mm'></div>", True
    if kind == "qr":
        target = content
        if target is None:
            return "", False
        return _render_qr(str(target), props, design)
    return "", False


def _render_qr(target: str, props: Any, design: Any) -> tuple[str, bool]:
    """Compact inline SVG QR (no network, deterministic matrix)."""
    from urllib.parse import quote

    import qrcode

    code = qrcode.QRCode(
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        border=0,
    )
    code.add_data(target)
    code.make(fit=True)
    matrix = code.get_matrix()
    dark = "".join(
        f"M{x} {y}h1v1h-1z" for y, row in enumerate(matrix) for x, cell in enumerate(row) if cell
    )
    size = int(props.size_mm)
    svg = (
        "<svg xmlns='http://www.w3.org/2000/svg' "
        f"viewBox='0 0 {len(matrix)} {len(matrix)}' "
        "shape-rendering='crispEdges'>"
        "<rect width='100%' height='100%' fill='#ffffff'/>"
        f"<path d='{dark}' fill='#000000'/>"
        "</svg>"
    )
    data = f"data:image/svg+xml;charset=utf-8,{quote(svg, safe='')}"
    body = (
        f"<img src='{esc(data)}' alt='QR code' "
        f"style='width:{size}mm;height:{size}mm;display:block'/>"
    )
    return _section_tag("qr", "", f"<div class='qr-wrap'>{body}</div>", design, props), True


def _font_face_css(font_stack: str) -> str:
    from app.services.cv.cv_fonts import font_face_css

    return font_face_css(font_stack)


def _page_margin_boxes(design: DesignTokens, snapshot: dict | None) -> tuple[str, str]:
    """@page margin-box rules for the running-footer token.

    Returns (inner, standalone): `inner` nests inside the main `@page`
    rule, `standalone` is the `@page :first` suppression that keeps the
    footer off page 1 (the header already carries the name there). Only
    exported when `running_footer` is on; rendered into the page's own
    margin area so footer lines never consume body space."""
    mode = design.running_footer
    if mode == "none":
        return "", ""
    inner = []
    if mode == "name":
        basics = (snapshot or {}).get("basics") or {}
        name = str(basics.get("name") or "").strip()
        label = f"{name} — CV" if name else "Curriculum vitae"
        inner.append(
            "@bottom-left {{ content: '{}'; font-size: 8pt; color: #6b7280; }}".format(
                esc(label).replace("&#x27;", "\\'")
            )
        )
    if mode == "numbers":
        inner.append(
            '@bottom-right { content: counter(page) " / " counter(pages); '
            "font-size: 8pt; color: #6b7280; }"
        )
    standalone = "@page :first { @bottom-left { content: none; } @bottom-right { content: none; } }"
    return " ".join(inner), standalone


def _chip_rules(design: DesignTokens, base: float) -> tuple[str, str]:
    """Chip styling rules for the `chip_style`/`chip_tint_pct` tokens.

    Returns (chip, sidebar_chip): the base `.chip` rule and the
    `.cv-sidebar .chip` override. The override adapts chips to the
    sidebar's own text color — EXCEPT when `chip_text_color` is set
    explicitly: user choice beats the column tint, so the base rule's
    text color wins there too (background/border still adapt)."""
    radius = max(1, design.corner_radius)
    size = round(base * 0.95, 2)
    tint = design.chip_tint_pct
    text = design.chip_text_color or "var(--heading)"
    custom = design.chip_text_color

    def sidebar_chip(*clauses: str) -> str:
        body = "; ".join(clause for clause in clauses if clause)
        return f".cv-sidebar .chip {{ {body}; }}" if body else ""

    if design.chip_style == "solid":
        return (
            f".chip {{ background: var(--accent); "
            f"color: {design.chip_text_color or '#ffffff'}; "
            f"border-radius: {radius}mm; padding: 0.4mm 1.8mm; "
            f"font-size: {size}pt; }}",
            "",
        )
    if design.chip_style == "outline":
        return (
            f".chip {{ background: transparent; color: {text}; "
            f"border: 0.3mm solid color-mix(in srgb, var(--accent) "
            f"{max(10, tint * 2)}%, var(--background)); border-radius: "
            f"{radius}mm; padding: 0.2mm 1.8mm; font-size: {size}pt; }}",
            sidebar_chip(
                *(["color: inherit"] if not custom else []),
                "border-color: color-mix(in srgb, currentColor 45%, transparent)",
            ),
        )
    if design.chip_style == "plain":
        override = sidebar_chip("color: inherit") if not custom else ""
        return (
            f".chip {{ background: transparent; color: {text}; font-size: {size}pt; }}",
            override,
        )
    two = min(40, tint + 8)
    sidebar = sidebar_chip(
        f"background: color-mix(in srgb, currentColor {two}%, transparent)",
        *(["color: inherit"] if not custom else []),
    )
    return (
        f".chip {{ background: color-mix(in srgb, var(--accent) {tint}%, "
        f"var(--background)); color: {text}; border-radius: "
        f"{radius}mm; padding: 0 1.6mm; font-size: {size}pt; }}",
        sidebar,
    )


def _css(
    design: DesignTokens,
    page_size: str,
    shrink: float,
    snapshot: dict | None = None,
) -> str:
    width_mm, height_mm = PAGE_MM[page_size]
    margin = _page_margin_mm(design)
    base = round(design.base_size_pt * shrink, 2)
    spacing = round(design.spacing_scale * shrink, 3)
    fonts = FONT_STACKS[design.font_stack]
    if design.font_stack == "mixed":
        body_font = FONT_STACKS["sans"]
        heading_font = FONT_STACKS["serif"]
    else:
        body_font = fonts
        heading_font = fonts
    align = "center" if design.header_style == "centered" else "left"
    chip_rule, sidebar_chip_rule = _chip_rules(design, base)
    heading_transform = {
        "uppercase": "uppercase",
        "title": "capitalize",
        "none": "none",
    }[design.heading_case]
    header_rule = ""
    band_rule = ""
    band_text = ""
    if design.header_style == "banner":
        header_rule = "border-bottom:2px solid var(--accent);padding-bottom:4mm;"
    if design.header_style == "band":
        band_rule = (
            "background: color-mix(in srgb, var(--accent) 88%, var(--background));"
            f" color: #ffffff; border-radius: {max(2, design.corner_radius)}mm;"
            " padding: 4mm 5mm;"
        )
        band_text = (
            "header.cv-header h1, header.cv-header .headline, "
            "header.cv-header .contact { color: inherit; }"
            "header.cv-header .contact a { color: inherit; }"
            "header.cv-header .name-accent { color: color-mix(in srgb, #ffffff 65%, var(--accent)); }"
        )
    footer_inner, footer_standalone = _page_margin_boxes(design, snapshot)
    return f"""
@page {{ {footer_inner}size: {width_mm}mm {height_mm}mm; margin: {margin}mm; }}
{footer_standalone}
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
{_font_face_css(design.font_stack)}
:root {{
  --accent: {design.accent_color}; --text: {design.text_color};
  --muted: {design.muted_color}; --heading: {design.heading_color};
  --background: {design.background_color};
}}
body {{
  font-family: {body_font}; font-size: {base}pt; line-height: {design.line_height};
  color: var(--text); background: var(--background);
  --spacing: {spacing};
}}
h1 {{ font-family: {heading_font}; font-size: {round(base * 1.9, 2)}pt; color: var(--heading); letter-spacing: 0.2px; }}
h2 {{ font-family: {heading_font}; font-size: {round(base * 1.15, 2)}pt; color: var(--heading);
     font-weight: {design.heading_weight}; text-transform: {heading_transform}; letter-spacing: 0.8px;
     margin: calc(1.4em * var(--spacing)) 0 0.4em;
     {"border-bottom:1px solid var(--accent);padding-bottom:2px;" if design.heading_rule == "accent" else ""}
     {"border-bottom: 1px solid var(--muted);padding-bottom: 2px;" if design.heading_rule == "line" else ""}
     }}
.icn {{ width: {design.icon_size_mm}mm; height: {design.icon_size_mm}mm; vertical-align: -0.6mm; margin-right: 1mm; }}
.h-icn .icn {{ color: var(--accent); vertical-align: -0.9mm; }}
.name-accent {{ color: var(--accent); }}
/* Each contact piece (icon + value) is one atomic unit: it never splits
   across lines, and only wraps internally when it cannot fit the full
   width (strict sidebars, oversized links). Icons center against the
   text line (the SVG box's own baseline edge would otherwise float it
   above the text); the .icn vertical-align stays for heading contexts
   (flex ignores it). */
.contact-icons .cpi, .contact .cpi {{ display: inline-flex; align-items: center;
     max-width: 100%; vertical-align: bottom; }}
.contact-icons .cpi {{ margin-right: 3mm; white-space: nowrap; }}
.contact .cpi {{ white-space: nowrap; }}
.contact-icons .cpi > a, .contact .cpi > a {{ min-width: 0; overflow-wrap: anywhere; }}
.contact-icons .cpi.lnk, .contact .cpi.lnk {{ white-space: normal; }}
ul.items.items-timeline {{ padding-left: 5mm; position: relative; }}
ul.items.items-timeline > li {{ position: relative; padding-left: 4mm;
     {"margin-bottom: " + str(design.item_gap_mm) + "mm;" if design.item_gap_mm is not None else "margin-bottom: calc(0.6em * var(--spacing));"} }}
ul.items.items-timeline > li::before {{ content: ''; position: absolute; left: -1.4mm; top: 1.2mm;
     width: 2.2mm; height: 2.2mm; border-radius: 50%; background: var(--accent); }}
ul.items.items-timeline {{ border-left: 0.4mm solid var(--accent); }}
.bar-row {{ display: flex; align-items: center; margin-bottom: 1.6mm; }}
.bar-label {{ width: 30%; min-width: 22mm; }}
.bar {{ flex: 1; height: 1.8mm; border-radius: 1mm;
     background: color-mix(in srgb, var(--accent) 15%, var(--background)); }}
.bar-fill {{ display: block; height: 100%; border-radius: 1mm; background: var(--accent); }}
section.cv-card {{ background: color-mix(in srgb, var(--accent) 6%, var(--background));
     border-radius: {design.corner_radius}mm; padding: 2.5mm 3.5mm; }}
{f"section.cv-card {{ box-shadow: {ELEVATION_SHADOWS[design.elevation]}; }}" if design.elevation != "none" else ""}
section.cv-card h2 {{ border-bottom: none; }}
header.cv-header {{ text-align: {align}; {header_rule}{band_rule} }}
{band_text}
.cv-header-row {{ display: flex; align-items: center; gap: 4mm;
     {"flex-direction: row-reverse;" if align == "center" else ""} text-align: left; }}
.cv-photo {{ object-fit: cover; flex-shrink: 0; }}
.headline {{ color: var(--muted); font-size: {round(base * 1.1, 2)}pt; margin-top: 1mm; }}
.contact {{ margin-top: 1mm; font-size: {round(base * 0.95, 2)}pt; color: var(--muted); }}
.contact a {{ color: var(--accent); text-decoration: none; }}
.sep {{ color: var(--muted); }}
section {{ {"margin-bottom: " + str(design.section_gap_mm) + "mm;" if design.section_gap_mm is not None else "margin-bottom: calc(0.8em * var(--spacing));"} }}
/* Print fragmentation: keep semantic units whole across page breaks. */
h2 {{ break-after: avoid; }}
ul.items > li, ul.ach, .chips, .bar-row, .cv-header-row, section.cv-card {{ break-inside: avoid; }}
section.cv-outline {{ }}
section.cv-accentbar {{ }}
section.cv-block {{ }}
p.summary {{ text-align: justify; }}
.letter-meta {{ display: flex; justify-content: space-between; gap: 4mm; margin-bottom: calc(1em * var(--spacing)); }}
.letter-date {{ text-align: right; color: var(--muted); }}
.letter-subject {{ font-weight: 600; margin-bottom: calc(0.8em * var(--spacing)); }}
.letter-salutation {{ margin-bottom: calc(0.6em * var(--spacing)); }}
.letter-p {{ text-align: justify; margin-bottom: calc(0.6em * var(--spacing)); }}
.letter-closing {{ margin-top: calc(1.2em * var(--spacing)); }}
.letter-signature {{ font-weight: 600; color: var(--heading); }}
ul.items {{ list-style: none; }}
ul.items > li {{ margin-bottom: calc(0.6em * var(--spacing)); }}
/* When the line fits: title left, date right. When it can't: the date
   drops into the stack and left-aligns (space-between aligns a lone
   item to the line start) — the classic tight-column resume stack. */
.item-head {{ display: flex; flex-wrap: wrap; align-items: baseline;
     justify-content: space-between; gap: 0.4mm 3mm; }}
.item-title {{ font-weight: 600; color: var(--heading); }}
.item-org {{ color: var(--accent); margin-top: 0.2mm; }}
.item-period {{ color: var(--muted); font-size: {round(base * 0.9, 2)}pt;
     white-space: nowrap; flex-shrink: 0; }}
/* Explicit per-block date placements (`date_position`): `inline` keeps
   the period beside the title even when tight; `stacked` always gives
   it its own line between title and org. */
ul.items.date-inline .item-head {{ flex-wrap: nowrap; }}
ul.items.date-inline .item-title {{ min-width: 0; }}
ul.items.date-stacked .item-head {{ display: block; }}
ul.items.date-stacked .item-period {{ display: block; margin: 0.2mm 0; }}
.item-detail {{ margin-top: 0.5mm; }}
.item-links {{ margin-top: 0.3mm; font-size: 0.92em; color: var(--muted, var(--text)); }}
ul.ach {{ list-style: disc; margin: 0.5mm 0 0 5mm; color: var(--text); }}
.chips {{ display: flex; flex-wrap: wrap; gap: 1.2mm; width: 100%; }}
{chip_rule}
.skill-group {{ break-inside: avoid; }}
.qr-wrap {{ display: flex; justify-content: center; padding: 1mm 0; }}
.cv-sidebar .qr-wrap img {{ background: #ffffff; }}
.skill-cat {{ font-weight: 600; color: var(--heading);
     margin: calc(0.4em * var(--spacing)) 0 0.5mm;
     text-transform: {heading_transform}; font-size: {round(base * 0.95, 2)}pt; }}
.cv-sidebar .skill-cat {{ color: inherit; }}
.cv-main {{{" column-count: " + str(design.main_columns) + "; column-gap: 7mm;" if design.main_columns > 1 else ""}{" padding: " + str(design.main_padding_mm) + "mm;" if design.main_padding_mm is not None else ""} }}
.cv-main h2 {{ break-inside: avoid; }}
.cv-columns {{ display: table; width: 100%; table-layout: fixed;
     min-height: {round(height_mm - 2 * margin, 2)}mm;
     border-spacing: {round(design.spacing_scale * 5, 1)}mm 0; margin: 0 -{round(design.spacing_scale * 5, 1)}mm; }}
.cv-sidebar {{ display: table-cell; vertical-align: top; width: {design.sidebar_width_pct}%; background: {design.sidebar_color};
     color: {design.sidebar_text_color};
     padding: {f"{design.sidebar_padding_mm}mm" if design.sidebar_padding_mm is not None else "4mm 4.5mm"};
     {"column-count:" + str(design.sidebar_columns) + "; column-gap: 5mm;" if design.sidebar_columns > 1 else ""} }}
.cv-sidebar h2 {{ break-inside: avoid; }}
.cv-main {{ display: table-cell; vertical-align: top;{" padding: " + str(design.main_padding_mm) + "mm;" if design.main_padding_mm is not None else ""} }}
.cv-sidebar h2 {{ color: inherit;
     border-bottom-color: color-mix(in srgb, currentColor 35%, transparent); }}
.cv-sidebar h1 {{ color: inherit; }}
.cv-sidebar .headline {{ color: inherit; opacity: 0.8; }}
.cv-sidebar .contact {{ color: inherit; opacity: 0.9; }}
.cv-sidebar .contact a {{ color: inherit; }}
.cv-sidebar .contact .cpi {{ white-space: normal; overflow-wrap: anywhere; }}
.cv-sidebar .bar {{ background: color-mix(in srgb, currentColor 25%, transparent); }}
.cv-sidebar .bar-fill {{ background: currentColor; }}
.cv-sidebar .item-org, .cv-sidebar .item-period {{ color: inherit; opacity: 0.8; }}
.cv-sidebar .item-title {{ color: inherit; }}
{sidebar_chip_rule}
.cv-sidebar a {{ color: inherit; }}
@media screen {{
  html {{ background: #e2e8f0; }}
  body {{ width: {width_mm}mm; min-height: {height_mm}mm; margin: 0 auto; padding: {margin}mm;
         box-shadow: 0 0 4mm rgba(15, 23, 42, 0.18); }}
}}
""".strip()


def render_cv(
    content: TemplateContent,
    snapshot: dict,
    *,
    page_size: str = CvPageSize.A4.value,
    max_pages: int = 1,
    language: str = "en",
) -> RenderResult:
    """Render a CV to print-ready HTML with layout metrics.

    Applies the template's overflow policy: `shrink` scales typography
    down (max 15%), `truncate` drops lowest-priority items, `warn` renders
    everything and reports overflow via metrics.
    """
    # One projection: every content prop, cap, order and show switch is
    # applied here, and the renderer/estimator below consume only it.
    projected = project(content.blocks, snapshot, language=language)
    design = content.design
    metrics = RenderMetrics()
    metrics.lines_per_page = _lines_per_page(design, page_size)

    use_sidebar = design.layout == "sidebar"
    sidebar_blocks: list[ProjectedBlock] = []
    main_blocks: list[ProjectedBlock] = []
    for block in projected:
        if block.hidden:
            continue
        target = sidebar_blocks if (use_sidebar and block.area == "sidebar") else main_blocks
        target.append(block)

    def render_column(
        blocks: list[ProjectedBlock], width_share: float = 1.0
    ) -> tuple[list[str], list[tuple[str, Any, int]]]:
        """(per-block bodies, per-body (kind, props, line cost) entries)."""
        bodies: list[str] = []
        entries: list[tuple[str, Any, int]] = []
        for block in blocks:
            if is_empty(block):
                metrics.empty_blocks.append(block.kind)
                continue
            body, had_content = _render_block(block, design, language, snapshot)
            if not had_content:
                metrics.empty_blocks.append(block.kind)
                continue
            bodies.append(body)
            entries.append(
                (
                    block.kind,
                    block.props,
                    _block_lines(block, design, page_size, width_share),
                )
            )
        return bodies, entries

    def _effective_share(raw_share: float, padding_mm: int | None) -> float:
        """Column share after subtracting the area's own padding, so line
        estimates reflect the real text width (plan 70 area tokens)."""
        if padding_mm is None:
            return raw_share
        width_mm, _ = PAGE_MM[page_size]
        usable_w = width_mm - 2 * _page_margin_mm(design)
        return max(0.1, (usable_w * raw_share - 2 * padding_mm) / usable_w)

    sidebar_share = (
        _effective_share(design.sidebar_width_pct / 100, design.sidebar_padding_mm)
        if use_sidebar
        else 0.0
    ) / max(1, design.sidebar_columns)
    main_share = _effective_share(1.0, design.main_padding_mm) / max(1, design.main_columns)
    main_bodies, main_entries = render_column(main_blocks, main_share)
    sidebar_bodies, sidebar_entries = (
        render_column(sidebar_blocks, sidebar_share)
        if use_sidebar
        else render_column(sidebar_blocks)
    )

    def _page_estimate() -> int:
        """Page extent: columns flow independently side by side, so a
        two-column layout fills max(main, sidebar) pages, not the sum."""
        lpp = metrics.lines_per_page
        return _pages_for(
            sum(e[2] for e in main_entries),
            sum(e[2] for e in sidebar_entries),
            lpp,
            use_sidebar and bool(sidebar_entries),
        )

    metrics.estimated_lines = sum(e[2] for e in main_entries) + sum(e[2] for e in sidebar_entries)
    metrics.estimated_pages = _page_estimate()
    metrics.max_pages = max_pages
    metrics.overflow = metrics.estimated_pages > max_pages

    shrink = 1.0
    if metrics.overflow:
        if content.pages.overflow_policy == CvOverflowPolicy.SHRINK:
            shrink = max(0.85, math.sqrt(max_pages / metrics.estimated_pages))
            metrics.lines_per_page = _lines_per_page_per_shrink(design, page_size, shrink)
            metrics.estimated_pages = _page_estimate()
            metrics.overflow = metrics.estimated_pages > max_pages
        elif content.pages.overflow_policy == CvOverflowPolicy.TRUNCATE:
            budget = max_pages * metrics.lines_per_page
            column_groups = [(main_entries, main_bodies), (sidebar_entries, sidebar_bodies)]
            per_column = use_sidebar and bool(sidebar_entries)
            metrics.truncated = truncate_column(column_groups, budget, per_column)
            metrics.estimated_lines = sum(e[2] for e in main_entries) + sum(
                e[2] for e in sidebar_entries
            )
            metrics.estimated_pages = _page_estimate()
            metrics.overflow = metrics.estimated_pages > max_pages

    if use_sidebar and any(sidebar_bodies):
        columns = (
            "<aside class='cv-sidebar'>" + "".join(sidebar_bodies) + "</aside>"
            "<main class='cv-main'>" + "".join(main_bodies) + "</main>"
            if design.sidebar_side == "left"
            else "<main class='cv-main'>" + "".join(main_bodies) + "</main>"
            "<aside class='cv-sidebar'>" + "".join(sidebar_bodies) + "</aside>"
        )
        document = f"<div class='cv-columns'>{columns}</div>"
    else:
        document = "".join(main_bodies + sidebar_bodies)
    html_out = (
        '<!DOCTYPE html>\n<html lang="en">\n<head><meta charset="utf-8">'
        f"<title>CV</title><style>{_css(design, page_size, shrink, snapshot)}</style></head>"
        f"<body>\n{document}\n</body>\n</html>\n"
    )
    return RenderResult(html=html_out, metrics=metrics)


def _lines_per_page_per_shrink(design: DesignTokens, page_size: str, shrink: float) -> int:
    shrunken = design.model_copy(update={"base_size_pt": round(design.base_size_pt * shrink, 2)})
    return _lines_per_page(shrunken, page_size)


def truncate_column(
    columns: list[tuple[list[tuple[str, Any, int]], list[str]]],
    budget: int,
    per_column: bool,
) -> int:
    """Drop whole lowest-priority blocks (never the header) in place.

    `columns` is a list of (entries, bodies) lists in combined render
    order (main last scanned → sidebar blocks go first, matching the
    previous combined-order behavior). With `per_column` (two real
    columns) each column truncates against its own `budget`; otherwise
    a single shared budget applies to the stacked result. Never leaves
    fewer than one live block anywhere, and the `header` never drops.
    """
    dropped = 0
    two_columns = per_column and len(columns) > 1

    def col_lines(index: int) -> int:
        entries, _bodies = columns[index]
        return sum(entry[2] for entry in entries)

    def live_blocks() -> int:
        return sum(
            len([entry for entry in entries if entry[2] > 0]) for entries, _bodies in columns
        )

    while True:
        targets = (
            [i for i in range(len(columns)) if col_lines(i) > budget]
            if two_columns
            else [len(columns) - 1]
            if col_lines(len(columns) - 1) > budget
            else []
        )
        if not two_columns and sum(col_lines(i) for i in range(len(columns))) > budget:
            targets = list(range(len(columns) - 1, -1, -1))
        elif not targets:
            break
        victim: tuple[int, int] | None = None
        for column in targets:
            entries, _bodies = columns[column]
            for index in range(len(entries) - 1, -1, -1):
                if entries[index][0] == "header":
                    continue
                victim = (column, index)
                break
            if victim is not None:
                break
        if victim is None or live_blocks() <= 1:
            break
        column, index = victim
        entries, bodies = columns[column]
        entries[index] = (entries[index][0], entries[index][1], 0)
        bodies[index] = ""
        dropped += 1
    return dropped
