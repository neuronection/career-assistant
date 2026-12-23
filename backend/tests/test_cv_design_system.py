"""Template design system: themes, tokens, date formats, card style."""

import re

import pytest
from pydantic import ValidationError

from app.schemas.cv_template import TemplateContent
from app.services.cv.cv_renderer import format_period, render_cv


def _content(**design) -> TemplateContent:
    return TemplateContent.model_validate(
        {
            "blocks": [
                {"kind": "header"},
                {
                    "kind": "items",
                    "props": {
                        "title": "Experience",
                        "source_key": "experience",
                        "date_format": "iso",
                        "show_org": True,
                    },
                },
            ],
            "design": design,
        }
    )


async def test_themes_endpoint_lists_predefined_sets(client, auth_headers):
    response = await client.get("/api/v1/cv/templates/themes", headers=auth_headers)
    assert response.status_code == 200, response.text
    themes = response.json()
    assert len(themes) >= 6
    cobalt = next(theme for theme in themes if theme["key"] == "cobalt_cards")
    assert cobalt["design"]["section_style"] == "card"
    assert cobalt["accent_color"].startswith("#")


def test_date_formats():
    assert format_period("2024-06", "2025-01", "mon_yyyy") == "Jun 2024 - Jan 2025"
    assert format_period("2024-06", None, "iso") == "2024-06"
    assert format_period("2024-06", None, "eu") == "06/2024"
    assert format_period("2024-06", None, "year") == "2024"


async def test_card_style_radius_and_heading_tokens():
    content = _content(
        section_style="card",
        corner_radius=4,
        heading_case="title",
        heading_weight=700,
        accent_color="#0f766e",
    )
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert "class='cv-block cv-card'" in html
    assert "border-radius: 4mm" in html
    assert "font-weight: 700" in html
    assert "capitalize" in html
    assert "#0f766e" in html


async def test_flat_default_has_no_cards():
    content = _content()
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert "class='cv-block cv-card'" not in html


@pytest.mark.parametrize(
    ("density", "margin_mm"),
    [("compact", 8), ("normal", 12), ("roomy", 16)],
)
def test_page_margin_mirrored_in_screen_media(density, margin_mm):
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    html = render_cv(_content(density=density), SAMPLE_SNAPSHOT).html
    assert f"@page {{ size: 210mm 297mm; margin: {margin_mm}mm; }}" in html
    screen = html.split("@media screen", 1)[1]
    assert f"padding: {margin_mm}mm" in screen
    assert "width: 210mm" in screen
    assert "min-height: 297mm" in screen


def test_template_margin_override_beats_density():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    html = render_cv(_content(density="roomy", margin_mm=5), SAMPLE_SNAPSHOT).html
    assert "@page { size: 210mm 297mm; margin: 5mm; }" in html
    assert "padding: 5mm" in html.split("@media screen", 1)[1]


def test_margin_mm_out_of_bounds_rejected():
    with pytest.raises(ValidationError):
        _content(margin_mm=30)
    with pytest.raises(ValidationError):
        _content(margin_mm=-1)


def test_margin_override_feeds_pagination_heuristic():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    zero = render_cv(_content(margin_mm=0), SAMPLE_SNAPSHOT)
    default = render_cv(_content(), SAMPLE_SNAPSHOT)
    assert zero.metrics.lines_per_page > default.metrics.lines_per_page


def test_contact_fields_are_links_and_schemes_are_allowlisted():
    import copy

    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    snapshot = copy.deepcopy(SAMPLE_SNAPSHOT)
    snapshot["basics"]["links"] = [
        {"kind": "website", "url": "https://alexsample.dev", "label": "portfolio"},
        {"kind": "website", "url": "javascript:alert(1)", "label": "evil"},
    ]
    html = render_cv(_content(), snapshot).html
    assert 'href="mailto:alex@example.com"' in html
    assert 'href="tel:+305550100"' in html
    assert ">alex@example.com</a>" in html
    assert ">+30 555 0100</a>" in html
    assert 'href="https://alexsample.dev"' in html
    assert 'href="javascript:' not in html
    assert ">evil" not in html, "scheme-unsafe URLs are not printed at all"
    assert ">portfolio (alexsample.dev)</a>" in html


def test_generic_link_labels_print_the_bare_address():
    import copy

    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    snapshot = copy.deepcopy(SAMPLE_SNAPSHOT)
    snapshot["basics"]["links"] = [
        {"kind": "other", "url": "https://neuronection.com", "label": "other"},
        {
            "kind": "portfolio",
            "url": "https://distinguishable.io",
            "label": "Portfolio",
        },
        {"kind": "website", "url": "https://alexsample.dev", "label": "portfolio"},
    ]
    html = render_cv(_content(), snapshot).html
    assert ">neuronection.com</a>" in html
    assert "other (" not in html
    assert ">distinguishable.io</a>" in html  # label merely repeats the kind
    assert ">portfolio (alexsample.dev)</a>" in html  # meaningful labels stay


def test_items_render_org_on_own_line_with_period_on_head_row():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    html = render_cv(_content(), SAMPLE_SNAPSHOT).html
    head = html.split("<div class='item-head'>", 1)[1].split("</div>", 1)[0]
    assert "<span class='item-title'>Software Intern</span>" in head
    assert "<span class='item-period'>2024-06 - 2024-09</span>" in head
    assert "<div class='item-org'>Sample Corp</div>" in html
    assert "float: right" not in html, "dates pin via flex, never float"


def test_empty_item_title_promotes_org_to_the_head_line():
    content = _content()
    snapshot = {
        "basics": {"name": "Jane Doe"},
        "experience": [{"title": "", "org": "Sample Corp", "start": "2024-06", "end": ""}],
    }
    html = render_cv(content, snapshot).html
    head = html.split("<div class='item-head'>", 1)[1].split("</div>", 1)[0]
    assert "<span class='item-title'>Sample Corp</span>" in head
    assert "<div class='item-org'>" not in html


def test_item_descriptions_print_single_hard_breaks():
    snapshot = {
        "basics": {"name": "Jane Doe"},
        "experience": [
            {
                "title": "Engineer",
                "org": "Sample Corp",
                "start": "2024-06",
                "end": "",
                "description": "line one\n\n\nline two **bold**",
            }
        ],
    }
    html = render_cv(_content(), snapshot).html
    assert "<p class='item-detail'>line one<br>line two <strong>bold</strong></p>" in html


def test_date_position_prop_switches_item_layout():
    import copy

    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    def content_for(date_position=None):
        props = {
            "title": "Experience",
            "source_key": "experience",
            "date_format": "iso",
            "show_org": True,
        }
        if date_position is not None:
            props["date_position"] = date_position
        return TemplateContent.model_validate({"blocks": [{"kind": "items", "props": props}]})

    snapshot = copy.deepcopy(SAMPLE_SNAPSHOT)

    auto = render_cv(content_for(), snapshot).html
    assert "<ul class='items'>" in auto, "auto stays class-free"

    stacked = render_cv(content_for("stacked"), snapshot).html
    assert "<ul class='items date-stacked'>" in stacked

    inline = render_cv(content_for("inline"), snapshot).html
    assert "<ul class='items date-inline'>" in inline

    from app.core.errors import ValidationError as AppValidationError

    with pytest.raises(AppValidationError):
        render_cv(content_for("diagonal"), snapshot)


async def test_custom_text_inline_markup_is_escaped():
    content = TemplateContent.model_validate(
        {
            "blocks": [
                {
                    "kind": "custom_text",
                    "props": {
                        "title": "Note",
                        "text": "**bold** and *italic* <script>x</script>",
                    },
                }
            ]
        }
    )
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert "<strong>bold</strong>" in html
    assert "<em>italic</em>" in html
    assert "<script>" not in html
    assert "x</p>" in html, "raw tags are stripped by the write gate, not escaped"


def test_custom_text_paragraphs_bullets_and_links():
    content = TemplateContent.model_validate(
        {
            "blocks": [
                {
                    "kind": "custom_text",
                    "props": {
                        "title": "About me",
                        "text": (
                            "Curious **engineer** from Athens.\n"
                            "- *Ships* fast\n"
                            "- Loves [Python](https://python.org)\n"
                            "\n"
                            "Reach me at [me@mail.com](mailto:me@mail.com)\n"
                            "No [x](javascript:alert(1)) injection"
                        ),
                    },
                }
            ]
        }
    )
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert "<p>Curious <strong>engineer</strong> from Athens.</p>" in html
    assert "<ul><li><em>Ships</em> fast</li>" in html
    assert '<li>Loves <a href="https://python.org">Python</a></li></ul>' in html
    assert '<a href="mailto:me@mail.com">me@mail.com</a>' in html
    assert 'href="javascript:' not in html
    assert "No x injection" in html, "an unsafe link degrades to its label"


def test_custom_text_blank_is_skipped_and_validates_empty():
    content = TemplateContent.model_validate(
        {
            "blocks": [
                {"kind": "custom_text", "props": {"title": "About me", "text": ""}},
                {"kind": "custom_text", "props": {"title": "About me"}},
            ]
        }
    )
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    result = render_cv(content, SAMPLE_SNAPSHOT)
    assert "About me" not in result.html
    assert result.metrics.empty_blocks == ["custom_text", "custom_text"]


def test_hidden_block_is_skipped_from_render_and_metrics():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [
                {
                    "kind": "custom_text",
                    "props": {"title": "About me", "text": "Visible text."},
                },
                {
                    "kind": "custom_text",
                    "props": {"title": "Secret", "text": "Hidden text."},
                    "hidden": True,
                },
            ]
        }
    )
    result = render_cv(content, SAMPLE_SNAPSHOT)
    assert "Visible text." in result.html
    assert "Secret" not in result.html
    assert "Hidden text." not in result.html
    assert result.metrics.empty_blocks == []


def test_hidden_block_defaults_to_visible_when_absent_or_false():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT, block_hidden

    assert block_hidden({"kind": "header"}) is False
    assert block_hidden({"kind": "header", "hidden": False}) is False
    assert block_hidden({"kind": "header", "hidden": True}) is True

    content = TemplateContent.model_validate(
        {
            "blocks": [
                {
                    "kind": "custom_text",
                    "props": {"title": "Kept", "text": "Still here."},
                },
                {
                    "kind": "custom_text",
                    "props": {"title": "Also kept", "text": "Visible again."},
                    "hidden": False,
                },
            ]
        }
    )
    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert "Still here." in html
    assert "Visible again." in html


async def test_preview_draft_renders_unsaved_content(client, auth_headers):
    response = await client.post(
        "/api/v1/cv/templates/preview-draft",
        json={
            "content": {
                "blocks": [{"kind": "header"}, {"kind": "skills"}],
                "design": {"accent_color": "#b45309"},
            }
        },
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    assert "#b45309" in response.text

    bad = await client.post(
        "/api/v1/cv/templates/preview-draft",
        json={"content": {"blocks": [{"kind": "nope"}]}},
        headers=auth_headers,
    )
    assert bad.status_code == 400


def test_sidebar_columns_fill_page_height():
    import re

    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT
    from app.services.cv.cv_renderer import _page_margin_mm

    content = TemplateContent.model_validate(
        {
            "blocks": [
                {"kind": "header"},
                {"kind": "skills", "props": {"title": "Skills"}, "area": "sidebar"},
            ],
            "design": {"layout": "sidebar"},
        }
    )
    html = render_cv(content, SAMPLE_SNAPSHOT).html
    rule = re.search(r"\.cv-columns \{[^}]*min-height: ([\d.]+)mm", html)
    assert rule, "cv-columns rule lost its page-height min-height"
    page_margin = _page_margin_mm(content.design)
    assert float(rule.group(1)) == round(297 - 2 * page_margin, 2)


def test_sidebar_layout_renders_two_columns():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [
                {"kind": "header"},
                {"kind": "skills", "column": "sidebar"},
                {
                    "kind": "items",
                    "props": {"title": "Experience", "source_key": "experience"},
                },
            ],
            "design": {"layout": "sidebar", "sidebar_color": "#16324f"},
        }
    )
    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert "class='cv-columns'" in html and "class='cv-sidebar'" in html
    assert "background: #16324f" in html


def test_single_layout_ignores_column_marks():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [{"kind": "skills", "column": "sidebar"}],
        }
    )
    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert "class='cv-columns'" not in html


def test_area_mark_renders_sidebar_and_orders_before_main():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [
                {"kind": "skills", "area": "sidebar"},
                {"kind": "summary"},
            ],
            "design": {"layout": "sidebar"},
        }
    )
    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert "class='cv-columns'" in html and "class='cv-sidebar'" in html
    assert html.find("class='cv-sidebar'") < html.find("class='cv-main'")


def test_single_layout_ignores_area_marks():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [{"kind": "skills", "area": "sidebar"}],
        }
    )
    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert "class='cv-columns'" not in html


def test_overflow_css_keeps_semantic_units_on_one_page():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [{"kind": "header"}, {"kind": "summary"}],
        }
    )
    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert "h2 { break-after: avoid" in html
    assert "ul.items > li, ul.ach, .chips" in html
    assert "break-inside: avoid" in html


def test_columns_fragment_across_print_pages_as_table_cells():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [
                {"kind": "skills", "area": "sidebar"},
                {"kind": "summary"},
            ],
            "design": {"layout": "sidebar"},
        }
    )
    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert "display: table" in html and "display: table-cell" in html
    assert ".cv-columns { display: table" in html
    assert ".cv-main { flex" not in html


def test_page_estimate_fills_columns_side_by_side_not_stacked():
    from app.services.cv.cv_renderer import _pages_for

    # Two columns flow side by side: max, not the sum, decides pages.
    assert _pages_for(57, 1, 57, two_columns=True) == 1  # sum-model would say 2
    assert _pages_for(114, 1, 57, two_columns=True) == 2
    assert _pages_for(114, 200, 57, two_columns=True) == 4
    # Stacked single-column behavior is unchanged.
    assert _pages_for(57, 0, 57, two_columns=False) == 1
    assert _pages_for(58, 0, 57, two_columns=False) == 2


def test_truncate_drops_from_the_overflowing_column():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [
                {"kind": "summary", "area": "sidebar", "props": {"max_chars": 1200}},
                {"kind": "summary", "area": "sidebar", "props": {"max_chars": 1200}},
                {
                    "kind": "items",
                    "props": {"source_key": "experience", "title": "Work"},
                },
            ],
            "design": {"layout": "sidebar"},
            "pages": {"overflow_policy": "truncate"},
        }
    )
    snapshot = {**SAMPLE_SNAPSHOT, "summary": "word " * 5000}
    result = render_cv(content, snapshot, max_pages=1)
    # The sidebar column is over budget and one of its summary blocks
    # drops; the main column stays within budget and keeps its content.
    assert result.metrics.truncated == 1
    assert result.html.count("<p class='summary'>") == 1, "one summary block dropped"
    assert "Work</h2>" in result.html


def test_pdf_page_count_reads_chromium_page_tree():
    from app.services.cv.cv_pdf_service import pdf_page_count

    assert pdf_page_count(b"%PDF-1.4 ... /Type /Pages /Kids [...] /Count 5") == 5
    assert pdf_page_count(b"garbage") is None


def test_overflow_css_keeps_semantic_units_on_one_page_unused():
    pass


def test_estimation_counts_descriptions_and_narrows_sidebar_columns():
    from app.schemas.cv_template import DesignTokens
    from app.services.cv.cv_blocks import ItemsBlockProps
    from app.services.cv.cv_projection import project
    from app.services.cv.cv_renderer import _block_lines

    props = ItemsBlockProps.model_validate(
        {"source_key": "experience", "show_skills": False, "show_achievements": False}
    )
    long_item = [
        {
            "title": "Engineer",
            "org": "Acme",
            "start": "2024-01",
            "end": "",
            "description": "word " * 800,
        }
    ]
    design = DesignTokens()

    def lines(item_snapshot, width_share: float = 1.0):
        block = project(
            [{"kind": "items", "props": props.model_dump(mode="json")}],
            {"experience": item_snapshot},
        )[0]
        return _block_lines(block, design, width_share=width_share)

    flat = lines(long_item)
    assert flat > 10  # an 800-word description is no longer free

    # A sidebar-width column wraps ~3x sooner than the main column.
    narrow = lines(long_item, width_share=0.34)
    assert narrow > flat

    # Short snippet sanity: head + spacing stays a modest line count.
    short = lines([{"title": "Engineer", "org": "Acme", "start": "2024-01", "end": ""}])
    assert short <= 4


def test_timeline_items_and_skill_bars():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [
                {
                    "kind": "items",
                    "props": {
                        "title": "Experience",
                        "source_key": "experience",
                        "style": "timeline",
                    },
                },
                {"kind": "skills", "props": {"display": "bars", "show_levels": True}},
            ],
        }
    )
    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert "items-timeline" in html
    assert "bar-fill" in html and "width:70%" in html  # sample SQL level 5 → 50%
    assert "width:50%" in html


LANGS = [
    {"label": "English", "code": "en", "level": "advanced", "cefr": "C1"},
    {"label": "Greek", "code": "el", "level": "native", "cefr": "Native"},
]
CERTS = [
    {
        "title": "EF SET Proficiency Certificate",
        "org": "EF",
        "start": "Jun 2025",
        "end": "",
    }
]


def _languages_cv(certs: list[dict] | None = None, **props) -> str:
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [{"kind": "languages", "props": {"title": "Languages", **props}}],
            "design": {},
        }
    )
    snapshot = {
        **SAMPLE_SNAPSHOT,
        "languages": LANGS,
        "certifications": certs if certs is not None else CERTS,
    }
    return render_cv(content, snapshot).html


def test_languages_default_stays_chips_name_and_level():
    html = _languages_cv()
    assert "<span class='chip'>English — advanced</span>" in html
    assert "<span class='chip'>Greek — native</span>" in html
    assert "C1" not in html and "EF SET" not in html


def test_languages_list_format_with_cefr_band():
    html = _languages_cv(display="list", show_cefr=True)
    assert "<ul class='items'><li>English — advanced (C1)</li>" in html
    assert "<li>Greek — native (Native)</li>" in html


def test_languages_proficiency_certificate_inline_and_latest():
    html = _languages_cv(show_proficiency=True)
    assert "English — advanced · EF SET Proficiency Certificate, Jun 2025" in html
    assert "Greek — native</span>" in html


def test_chip_style_default_matches_legacy_tint():
    html = _languages_cv()
    assert (
        ".chip { background: color-mix(in srgb, var(--accent) 12%, "
        "var(--background)); color: var(--heading); border-radius: 1mm; "
        "padding: 0 1.6mm" in html
    )
    assert (
        ".cv-sidebar .chip { background: color-mix(in srgb, currentColor 20%, "
        "transparent); color: inherit; }" in html
    )


def test_chip_style_variants_change_the_chip_rule():
    from app.schemas.cv_template import DesignTokens
    from app.services.cv.cv_renderer import _chip_rules

    solid, sidebar = _chip_rules(DesignTokens.model_validate({"chip_style": "solid"}), 10)
    assert "background: var(--accent); color: #ffffff" in solid
    assert sidebar == ""
    outline, sidebar = _chip_rules(
        DesignTokens.model_validate({"chip_style": "outline", "chip_tint_pct": 25}), 10
    )
    assert "border: 0.3mm solid color-mix(in srgb, var(--accent) 50%" in outline
    assert "border-color: color-mix(in srgb, currentColor 45%" in sidebar
    plain, sidebar = _chip_rules(DesignTokens.model_validate({"chip_style": "plain"}), 10)
    assert "background: transparent" in plain
    assert sidebar == ".cv-sidebar .chip { color: inherit; }"


def test_chip_text_color_derives_by_default_and_overrides():
    from app.schemas.cv_template import DesignTokens
    from app.services.cv.cv_renderer import _chip_rules

    derived, _ = _chip_rules(DesignTokens.model_validate({}), 10)
    assert "color: var(--heading);" in derived
    solid, _ = _chip_rules(DesignTokens.model_validate({"chip_style": "solid"}), 10)
    assert "color: #ffffff" in solid
    custom, _ = _chip_rules(DesignTokens.model_validate({"chip_text_color": "#0f172a"}), 10)
    assert "color: #0f172a;" in custom
    custom_solid, _ = _chip_rules(
        DesignTokens.model_validate({"chip_style": "solid", "chip_text_color": "#0f172a"}),
        10,
    )
    assert "color: #0f172a" in custom_solid


def test_explicit_chip_text_color_wins_in_the_sidebar():
    from app.schemas.cv_template import DesignTokens
    from app.services.cv.cv_renderer import _chip_rules

    # Derived: the sidebar keeps its own text color.
    _, sidebar = _chip_rules(DesignTokens.model_validate({"chip_style": "outline"}), 10)
    assert "color: inherit" in sidebar
    # Explicit: the user's chip text color beats the sidebar tint.
    _, sidebar = _chip_rules(
        DesignTokens.model_validate({"chip_style": "outline", "chip_text_color": "#16a34a"}),
        10,
    )
    assert "color: inherit" not in sidebar
    assert "border-color: color-mix(in srgb, currentColor 45%" in sidebar
    _, sidebar = _chip_rules(
        DesignTokens.model_validate({"chip_style": "tint", "chip_text_color": "#ffffff"}),
        10,
    )
    assert "color: inherit" not in sidebar
    assert "background: color-mix(in srgb, currentColor 20%" in sidebar
    _, sidebar = _chip_rules(
        DesignTokens.model_validate({"chip_style": "plain", "chip_text_color": "#ffffff"}),
        10,
    )
    assert sidebar == ""


def test_chip_tint_pct_scales_the_tint_wash():
    content = TemplateContent.model_validate(
        {
            "blocks": [{"kind": "languages", "props": {"title": "Languages"}}],
            "design": {"chip_tint_pct": 30},
        }
    )
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    snapshot = {**SAMPLE_SNAPSHOT, "languages": LANGS, "certifications": CERTS}
    html = render_cv(content, snapshot).html
    assert ".chip { background: color-mix(in srgb, var(--accent) 30%, var(--background))" in html
    assert "currentColor 38%" in html


ECPE = {
    "title": ("Examination for the Certificate of Proficiency in English (ECPE) - C2"),
    "org": "University of Michigan",
    "start": "May 2025",
    "end": "",
}


def test_cefr_band_upgrades_to_certificate_band():
    html = _languages_cv(certs=[ECPE, *CERTS], show_cefr=True, show_proficiency=True)
    assert (
        "English — advanced (C2) · Examination for the Certificate of "
        "Proficiency in English (ECPE) - C2, May 2025" in html
    )
    assert "Greek — native (Native)" in html


def test_cefr_band_never_downgrades_and_native_stays():
    b2_first = {
        "title": "Cambridge B2 First",
        "org": "Cambridge",
        "start": "Jan 2024",
        "end": "",
    }
    html = _languages_cv(certs=[b2_first, *CERTS], show_cefr=True)
    assert "English — advanced (C1)" in html
    assert "Greek — native (Native)" in html
    assert "B2" not in html


def test_cefr_band_fills_missing_level():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [
                {
                    "kind": "languages",
                    "props": {
                        "title": "Languages",
                        "display": "list",
                        "show_cefr": True,
                    },
                }
            ],
            "design": {},
        }
    )
    snapshot = {
        **SAMPLE_SNAPSHOT,
        "languages": [{"label": "English", "code": "en", "level": ""}],
        "certifications": [ECPE],
    }
    html = render_cv(content, snapshot).html
    assert "<li>English (C2)</li>" in html


def test_cefr_band_helpers():
    from app.services.cv.cv_languages import cefr_band_of, display_cefr

    assert cefr_band_of(ECPE) == "C2"
    assert cefr_band_of({"title": "Cambridge B2 First", "org": ""}) == "B2"
    assert cefr_band_of({"title": "B2B sales course", "org": ""}) == ""
    assert cefr_band_of(CERTS[0]) == ""
    assert cefr_band_of({"title": "TOEFL iBT score 110", "org": "ETS"}) == ""

    assert display_cefr("advanced", ECPE) == "C2"
    assert display_cefr("advanced", CERTS[0]) == "C1"
    assert display_cefr("advanced", None) == "C1"
    assert display_cefr("native", ECPE) == "Native"
    assert display_cefr("basic", ECPE) == "C2"
    assert display_cefr("intermediate", {"title": "B1 exam"}) == "B1-B2"
    assert display_cefr("", ECPE) == "C2"
    assert display_cefr("", None) == ""


def test_explicit_language_link_beats_derived_matching():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [
                {
                    "kind": "languages",
                    "props": {"title": "Languages", "show_proficiency": True},
                }
            ],
            "design": {},
        }
    )
    explicit = {
        "title": "Quest 3 Certificate",
        "org": "Anywhere",
        "start": "May 2026",
        "end": "",
        "language_code": "el",
    }
    snapshot = {
        **SAMPLE_SNAPSHOT,
        "languages": LANGS,
        "certifications": [explicit, *CERTS],
    }
    html = render_cv(content, snapshot).html
    # "Quest 3" has no detectable exam name, but the explicit link wins.
    assert "Greek — native · Quest 3 Certificate, May 2026" in html
    # English still claims its newest derived match.
    assert "English — advanced · EF SET Proficiency Certificate, Jun 2025" in html


def test_proficiency_matching_prefers_first_issued_language_certificate():
    from app.services.cv.cv_languages import (
        cefr_of,
        is_proficiency_cert,
        language_name,
        match_language,
        proficiency_for,
    )

    assert language_name("en") == "English"
    assert language_name("xx") == "XX"
    assert cefr_of("intermediate") == "B1-B2"
    assert is_proficiency_cert(CERTS[0]) is True
    assert match_language(CERTS[0], LANGS) == "en"

    exams = [
        {
            "title": "IELTS Academic",
            "org": "British Council",
            "start": "2024-01",
            "end": "",
        },
        {
            "title": "TOEFL iBT certificate",
            "org": "ETS",
            "start": "2020-01",
            "end": "",
        },
    ]
    claimed = proficiency_for(LANGS, exams)
    assert claimed["en"]["title"] == "IELTS Academic"
    generic = {
        "title": "English Proficiency Certificate",
        "org": "School",
        "start": "2023-01",
        "end": "",
    }
    assert is_proficiency_cert(generic) and match_language(generic, LANGS) == "en"

    # Unrelated certificate stays unclaimed
    assert proficiency_for(LANGS, [{"title": "CCNA", "org": "Cisco", "start": "", "end": ""}]) == {}


def test_offered_language_codes_are_catalog_subset():
    """ADR-0024: the profile offer (Greek first) must resolve inside the
    family language catalog the name map loads from."""
    from app.services.cv.cv_languages import LANGUAGE_NAMES, OFFERED_LANGUAGE_CODES

    assert OFFERED_LANGUAGE_CODES[0] == "el"
    assert len(OFFERED_LANGUAGE_CODES) == 30
    assert set(OFFERED_LANGUAGE_CODES) <= set(LANGUAGE_NAMES)


def test_certifications_block_dedupes_proficiency_items():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [
                {
                    "kind": "items",
                    "props": {
                        "source_key": "certifications",
                        "exclude_proficiency": True,
                    },
                },
                {"kind": "languages", "props": {"show_proficiency": True}},
            ],
            "design": {},
        }
    )
    snapshot = {**SAMPLE_SNAPSHOT, "languages": LANGS, "certifications": CERTS}
    html = render_cv(content, snapshot).html
    # Both items entries dropped → empty Certifications section hides.
    assert "Certifications</h2>" not in html
    assert "EF SET Proficiency Certificate, Jun 2025" in html


def test_per_block_containers_override_design():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [
                {
                    "kind": "summary",
                    "props": {
                        "container": {
                            "container": "outline",
                            "border_color": "#111111",
                            "radius": 5,
                            "padding_mm": 4,
                        }
                    },
                },
                {
                    "kind": "interests",
                    "props": {
                        "container": {
                            "container": "card",
                            "background": "#f0f9ff",
                        }
                    },
                },
            ],
            "design": {"section_style": "flat"},
        }
    )
    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert "cv-outline" in html
    assert "border:0.4mm solid #111111" in html
    assert "border-radius:5mm" in html
    assert "padding:4mm" in html
    assert "background:#f0f9ff" in html
    assert html == render_cv(content, SAMPLE_SNAPSHOT).html


def test_spacing_tokens_and_icons():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [
                {"kind": "header"},
                {"kind": "summary"},
            ],
            "design": {
                "show_icons": True,
                "section_gap_mm": 8,
                "item_gap_mm": 4,
                "heading_rule": "accent",
            },
        }
    )
    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert "contact-icons" in html and "icn" in html
    assert "margin-bottom: 8mm" in html
    assert "border-bottom:1px solid var(--accent)" in html

    legacy = TemplateContent.model_validate({"blocks": [{"kind": "summary"}], "design": {}})
    legacy_html = render_cv(legacy, SAMPLE_SNAPSHOT).html
    assert "margin-bottom: calc(0.8em * var(--spacing))" in legacy_html
    assert "margin-bottom: 8mm" not in legacy_html


def test_icon_size_token_controls_css():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {"blocks": [{"kind": "header"}], "design": {"icon_size_mm": 5.0}}
    )
    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert "width: 5.0mm; height: 5.0mm" in html


async def test_profile_photo_upload_render_and_unset(
    client, auth_headers, profile_ready, seeded_catalog
):
    import io

    png = bytes.fromhex(
        "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
        "1f15c4890000000d4944415478da63fcffff3f0300050001ff9bae8700"
        "00000049454e44ae426082"
    )
    upload = await client.put(
        "/api/v1/me/photo",
        files={"file": ("me.png", io.BytesIO(png), "image/png")},
        headers=auth_headers,
    )
    assert upload.status_code == 200, upload.text

    cv = await client.post("/api/v1/cv", json={"title": "Photo CV"}, headers=auth_headers)
    preview = await client.post(f"/api/v1/cv/{cv.json()['id']}/preview", headers=auth_headers)
    assert preview.status_code == 200
    assert "<img class='cv-photo'" not in preview.json()["html"], "show_photo defaults off"

    unset = await client.delete("/api/v1/me/photo", headers=auth_headers)
    assert unset.status_code == 204


def test_photo_renders_when_enabled_with_shape_and_size():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    snapshot = dict(SAMPLE_SNAPSHOT)
    snapshot["basics"] = {
        **snapshot["basics"],
        "photo": "data:image/png;base64,AAA",
    }
    content = TemplateContent.model_validate(
        {
            "blocks": [{"kind": "header"}],
            "design": {
                "show_photo": True,
                "photo_shape": "rounded",
                "photo_size_mm": 30,
            },
        }
    )
    html = render_cv(content, snapshot).html
    assert "<img class='cv-photo'" in html
    assert "width:30mm;height:30mm" in html
    assert "border-radius:3mm" in html
    assert "src='data:image/png;base64,AAA'" in html

    off = TemplateContent.model_validate({"blocks": [{"kind": "header"}], "design": {}})
    assert "<img class='cv-photo'" not in render_cv(off, snapshot).html


def test_template_prompts_merge_into_system_prompt():
    from app.ai.agents.cv_suggester import compose_system

    merged = compose_system(
        "summary",
        {"__handling__": "Never mention age.", "summary": "Lead with internships."},
    )
    assert "Never mention age." in merged
    assert "Lead with internships." in merged
    bare = compose_system("summary")
    assert "Never mention age." not in bare
    bullet = compose_system("bullet", {"__handling__": "H", "summary": "Lead with internships."})
    assert "H" in bullet and "Lead with internships." not in bullet


async def test_photo_state_endpoint_roundtrip(client, auth_headers, profile_ready, seeded_catalog):
    import io

    state = await client.get("/api/v1/me/photo", headers=auth_headers)
    assert state.status_code == 200
    assert state.json() == {"photo_document_id": None}

    png = bytes.fromhex(
        "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
        "1f15c4890000000d4944415478da63fcffff3f0300050001ff9bae8700"
        "00000049454e44ae426082"
    )
    upload = await client.put(
        "/api/v1/me/photo",
        files={"file": ("me.png", io.BytesIO(png), "image/png")},
        headers=auth_headers,
    )
    document_id = upload.json()["document_id"]
    state = await client.get("/api/v1/me/photo", headers=auth_headers)
    assert state.json()["photo_document_id"] == document_id

    await client.delete("/api/v1/me/photo", headers=auth_headers)
    state = await client.get("/api/v1/me/photo", headers=auth_headers)
    assert state.json()["photo_document_id"] is None


async def test_photo_gallery_and_per_cv_photo_override(
    client, auth_headers, profile_ready, seeded_catalog
):
    import io

    png = bytes.fromhex(
        "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
        "1f15c4890000000d4944415478da63fcffff3f0300050001ff9bae8700"
        "00000049454e44ae426082"
    )

    def _upload(name: str):
        return client.put(
            "/api/v1/me/photo",
            files={"file": (name, io.BytesIO(png), "image/png")},
            headers=auth_headers,
        )

    first = (await _upload("one.png")).json()["document_id"]
    second = (await _upload("two.png")).json()["document_id"]

    gallery = await client.get("/api/v1/me/photo/gallery", headers=auth_headers)
    assert gallery.status_code == 200, gallery.text
    photos = gallery.json()
    assert len(photos) == 2
    assert photos[0]["is_default"] is True, "latest upload becomes the default"
    assert photos[1]["is_default"] is False

    switched = await client.put(
        f"/api/v1/me/photo/gallery/{photos[1]['document_id']}/default",
        headers=auth_headers,
    )
    assert switched.status_code == 200

    cv = await client.post(
        "/api/v1/cv",
        json={"title": "Photo CV", "photo_document_id": first},
        headers=auth_headers,
    )
    assert cv.status_code == 201, cv.text
    assert cv.json()["photo_document_id"] == first

    await client.patch(
        f"/api/v1/cv/{cv.json()['id']}",
        json={"photo_document_id": second},
        headers=auth_headers,
    )

    foreign = await client.patch(
        f"/api/v1/cv/{cv.json()['id']}",
        json={"photo_document_id": "00000000-0000-0000-0000-000000000001"},
        headers=auth_headers,
    )
    assert foreign.status_code == 404

    removed = await client.delete(f"/api/v1/me/photo/gallery/{second}", headers=auth_headers)
    assert removed.status_code == 204
    after = await client.get(f"/api/v1/cv/{cv.json()['id']}", headers=auth_headers)
    assert after.json()["photo_document_id"] is None, "deleted photo SET NULLs"


async def test_gallery_upload_keeps_profile_default_unchanged(
    client, auth_headers, profile_ready, seeded_catalog
):
    """POST /me/photo/gallery adds a photo without touching profile default."""
    import io

    png = bytes.fromhex(
        "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
        "1f15c4890000000d4944415478da63fcffff3f0300050001ff9bae8700"
        "00000049454e44ae426082"
    )

    default = await client.put(
        "/api/v1/me/photo",
        files={"file": ("default.png", io.BytesIO(png), "image/png")},
        headers=auth_headers,
    )
    assert default.status_code == 200, default.text
    default_id = default.json()["document_id"]

    added = await client.post(
        "/api/v1/me/photo/gallery",
        files={"file": ("studio.png", io.BytesIO(png), "image/png")},
        headers=auth_headers,
    )
    assert added.status_code == 201, added.text
    body = added.json()
    assert body["is_default"] is False
    assert body["filename"] == "studio.png"

    state = await client.get("/api/v1/me/photo", headers=auth_headers)
    assert state.json()["photo_document_id"] == default_id, (
        "gallery upload must not move the profile default"
    )

    bad = await client.post(
        "/api/v1/me/photo/gallery",
        files={"file": ("x.txt", io.BytesIO(b"nope"), "text/plain")},
        headers=auth_headers,
    )
    assert bad.status_code == 400

    await client.delete("/api/v1/me/photo", headers=auth_headers)


def test_area_padding_tokens_default_to_legacy():
    """Plan 70: unset area paddings keep the legacy renderer defaults."""
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [
                {"kind": "header"},
                {"kind": "skills", "column": "sidebar"},
            ],
            "design": {"layout": "sidebar"},
        }
    )
    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert "padding: 4mm 4.5mm" in html
    import re as _re

    main_rule = _re.search(r"\.cv-main \{[^}]*\}", html).group(0)
    assert "padding" not in main_rule


def test_area_padding_tokens_emit_per_area_css():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [
                {"kind": "header"},
                {"kind": "skills", "column": "sidebar"},
            ],
            "design": {
                "layout": "sidebar",
                "margin_mm": 0,
                "main_padding_mm": 12,
                "sidebar_padding_mm": 8,
            },
        }
    )
    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert "padding: 8mm" in html
    assert ".cv-main" in html and "padding: 12mm;" in html


def test_area_padding_out_of_bounds_rejected():
    with pytest.raises(ValidationError):
        TemplateContent.model_validate(
            {"blocks": [{"kind": "header"}], "design": {"main_padding_mm": 30}}
        )
    with pytest.raises(ValidationError):
        TemplateContent.model_validate(
            {"blocks": [{"kind": "header"}], "design": {"sidebar_padding_mm": -1}}
        )


def test_area_padding_feeds_pagination_heuristic():
    """Padded columns have less text width — the line estimate must drop."""
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    blocks = [
        {"kind": "header"},
        {"kind": "skills", "column": "sidebar"},
        {
            "kind": "items",
            "props": {"title": "Experience", "source_key": "experience"},
        },
    ]
    bare = render_cv(
        TemplateContent.model_validate({"blocks": blocks, "design": {"layout": "sidebar"}}),
        SAMPLE_SNAPSHOT,
    ).metrics
    padded = render_cv(
        TemplateContent.model_validate(
            {
                "blocks": blocks,
                "design": {
                    "layout": "sidebar",
                    "main_padding_mm": 10,
                    "sidebar_padding_mm": 10,
                },
            }
        ),
        SAMPLE_SNAPSHOT,
    ).metrics
    assert padded.estimated_lines >= bare.estimated_lines


def test_grouped_skills_render_by_category():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [{"kind": "skills", "props": {"display": "grouped", "max_items": 18}}],
            "design": {},
        }
    )
    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert "skill-cat" in html
    assert "skill-group" in html
    assert "Programming" in html and "Tooling" in html


def test_grouped_skills_feed_the_overflow_estimate():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [{"kind": "skills", "props": {"display": "grouped", "max_items": 18}}],
            "design": {},
        }
    )
    chips = TemplateContent.model_validate(
        {
            "blocks": [{"kind": "skills", "props": {"display": "chips", "max_items": 18}}],
            "design": {},
        }
    )
    grouped = render_cv(content, SAMPLE_SNAPSHOT).metrics.estimated_lines
    flat = render_cv(chips, SAMPLE_SNAPSHOT).metrics.estimated_lines
    categories = len({s.get("category") for s in SAMPLE_SNAPSHOT["skills"] if s.get("category")})
    assert grouped > flat
    assert grouped >= flat + categories, "each category heading costs a line"


def test_heading_icons_default_and_clearing():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [
                {
                    "kind": "items",
                    "props": {"title": "Work", "source_key": "experience"},
                },
                {
                    "kind": "skills",
                    "props": {"title": "Skills", "display": "chips", "icon": ""},
                },
            ],
            "design": {"show_heading_icons": True},
        }
    )
    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert "h-icn" in html, "default briefcase glyph on the items section"
    assert "color: var(--accent)" in html
    headings = re.findall(r"<h2>(.*?)</h2>", html, re.S)
    skills_heading = next((h for h in headings if "Skills" in h), "")
    assert "h-icn" not in skills_heading, "icon='' clears the glyph for that section"
    unknown = TemplateContent.model_validate(
        {
            "blocks": [
                {
                    "kind": "items",
                    "props": {
                        "title": "Work",
                        "source_key": "experience",
                        "icon": "notaicon",
                    },
                }
            ],
            "design": {"show_heading_icons": True},
        }
    )
    assert "<span class='h-icn'>" not in render_cv(unknown, SAMPLE_SNAPSHOT).html
    off = TemplateContent.model_validate(
        {
            "blocks": [
                {
                    "kind": "items",
                    "props": {"title": "Work", "source_key": "experience"},
                }
            ],
            "design": {},
        }
    )
    off_html = render_cv(off, SAMPLE_SNAPSHOT).html
    assert "<span class='h-icn'>" not in off_html, (
        "the toggle's default is off — only the CSS rule exists"
    )


def test_arch_photo_and_accent_surname():
    from copy import deepcopy

    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    snapshot = deepcopy(SAMPLE_SNAPSHOT)
    snapshot["basics"]["photo"] = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAAB"
    content = TemplateContent.model_validate(
        {
            "blocks": [{"kind": "header", "props": {}}],
            "design": {
                "show_photo": True,
                "photo_shape": "arch",
                "name_style": "accent_surname",
            },
        }
    )
    html = render_cv(content, snapshot).html
    assert "border-radius:50% 50% 0 0" in html
    assert "<span class='name-accent'>Sample</span>" in html
    single = deepcopy(SAMPLE_SNAPSHOT)
    single["basics"]["name"] = "Madonna"
    html = render_cv(
        TemplateContent.model_validate(
            {
                "blocks": [{"kind": "header", "props": {}}],
                "design": {"name_style": "accent_surname"},
            }
        ),
        single,
    ).html
    body = html.split("<body>", 1)[1]
    assert "name-accent" not in body, "single-word names stay plain"


def test_embedded_font_stack_emits_inline_face():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [{"kind": "header", "props": {}}],
            "design": {"font_stack": "embedded-sans"},
        }
    )
    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert "font-family: 'Inter Embedded'" in html
    assert "src: url('data:font/woff2;base64," in html
    assert "unicode-range:" in html
    serif = TemplateContent.model_validate(
        {
            "blocks": [{"kind": "header", "props": {}}],
            "design": {"font_stack": "serif"},
        }
    )
    assert "data:font/woff2" not in render_cv(serif, SAMPLE_SNAPSHOT).html


def test_main_columns_tokens_flow_into_css_and_estimate():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    long_snapshot = {**SAMPLE_SNAPSHOT, "summary": "word " * 400}
    single = render_cv(
        TemplateContent.model_validate(
            {"blocks": [{"kind": "summary", "props": {}}], "design": {}}
        ),
        long_snapshot,
    )
    double = render_cv(
        TemplateContent.model_validate(
            {
                "blocks": [{"kind": "summary", "props": {}}],
                "design": {"main_columns": 2},
            }
        ),
        long_snapshot,
    )
    assert "column-count: 2" in double.html
    assert double.metrics.estimated_lines > single.metrics.estimated_lines, (
        "two half-width columns wrap sooner"
    )


def test_qr_block_renders_deterministically_and_hides():
    from copy import deepcopy

    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [{"kind": "qr", "props": {"size_mm": 24, "link_kind": "github"}}],
            "design": {},
        }
    )
    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert "data:image/svg+xml;charset=utf-8" in html
    assert "<img src=" in html
    again = render_cv(content, SAMPLE_SNAPSHOT).html
    assert again == html, "the QR matrix renders byte-identically"
    no_link = deepcopy(SAMPLE_SNAPSHOT)
    no_link["basics"]["links"] = []
    assert "<img" not in render_cv(content, no_link).html, "no match hides"


def test_running_footer_margin_boxes():
    from app.services.cv.cv_blocks import SAMPLE_SNAPSHOT

    content = TemplateContent.model_validate(
        {
            "blocks": [{"kind": "header", "props": {}}],
            "design": {"running_footer": "numbers"},
        }
    )
    html = render_cv(content, SAMPLE_SNAPSHOT).html
    assert '@bottom-right { content: counter(page) " / " counter(pages);' in html
    assert "@page :first { @bottom-left { content: none; }" in html, (
        "the footer stays off page 1 where the header already names the owner"
    )
    off = render_cv(
        TemplateContent.model_validate({"blocks": [{"kind": "header", "props": {}}], "design": {}}),
        SAMPLE_SNAPSHOT,
    ).html
    assert "@bottom-right" not in off, "the default stays byte-stable"


def test_default_section_titles_fallback_chain():
    from app.services.cv.cv_renderer import default_section_title

    assert default_section_title("experience", "el") == "Εργασιακή Εμπειρία"
    assert default_section_title("experience", "de") == "Berufserfahrung"
    assert default_section_title("experience") == "Work Experience"
    assert default_section_title("certifications", "fr") == "Certifications", (
        "unsupported languages fall back to English"
    )
    assert default_section_title("volunteer", "el") == "Εθελοντισμός"


async def test_cv_preview_and_json_export_strip_uploaded_photo_exif(
    client, auth_headers, profile_ready, seeded_catalog
):
    import base64
    import io
    import re

    from PIL import Image

    buffer = io.BytesIO()
    exif = Image.Exif()
    exif[0x010F] = "SecretCameraMaker"
    exif[0x0110] = "SecretCameraModel"
    Image.new("RGB", (32, 32), (40, 120, 200)).save(
        buffer, format="JPEG", quality=90, exif=exif.tobytes()
    )
    raw = buffer.getvalue()
    assert b"SecretCameraMaker" in raw
    upload = await client.put(
        "/api/v1/me/photo",
        files={"file": ("spoofed.png", io.BytesIO(raw), "image/png")},
        headers=auth_headers,
    )
    assert upload.status_code == 200, upload.text

    templates = (await client.get("/api/v1/cv/templates", headers=auth_headers)).json()
    template = next(
        t for t in templates if (t.get("content") or {}).get("design", {}).get("show_photo") is True
    )
    cv = await client.post(
        "/api/v1/cv",
        json={"title": "Photo CV", "template_id": template["id"]},
        headers=auth_headers,
    )
    assert cv.status_code == 201, cv.text
    cv_id = cv.json()["id"]

    preview = await client.post(f"/api/v1/cv/{cv_id}/preview", headers=auth_headers)
    assert preview.status_code == 200, preview.text
    uri = re.search(r"data:image/jpeg;base64,([A-Za-z0-9+/=]+)", preview.json()["html"])
    assert uri is not None, "the preview embeds the canonical JPEG photo"
    embedded = base64.b64decode(uri.group(1))
    with Image.open(io.BytesIO(embedded)) as image:
        assert len(image.getexif()) == 0
    assert b"SecretCameraMaker" not in embedded

    exported = await client.post(
        f"/api/v1/cv/{cv_id}/export", json={"format": "json"}, headers=auth_headers
    )
    assert exported.status_code == 200, exported.text
    assert "SecretCameraMaker" not in exported.text
    payload = exported.json()
    photo_uri = payload["content"]["snapshot"]["basics"]["photo"]
    assert photo_uri.startswith("data:image/jpeg;base64,")
    decoded = base64.b64decode(photo_uri.split(",", 1)[1])
    with Image.open(io.BytesIO(decoded)) as image:
        assert len(image.getexif()) == 0
