"""Plan 229 S0.2 — one projection: preview and exports print the same text.

S0.2a CHARACTERIZES today's behaviour (green, no red commit): the default
matrix already matches, and each known pre-projection divergence is
asserted explicitly so S0.2b can flip it to full parity. The final tree
carries the parity assertions (the characterization asserts are replaced
in the S0.2b commit).
"""

import html as html_lib
import re
from io import BytesIO

from docx import Document as open_docx

from app.schemas.cv_template import DesignTokens, TemplateContent
from app.services.cv.cv_export_service import to_ats_text, to_docx, to_markdown
from app.services.cv.cv_renderer import render_cv

_TOKEN = re.compile(r"[a-z0-9@.]+")


def _body_html(page: str) -> str:
    body = page.split("<body>", 1)[-1].split("</body>", 1)[0]
    return re.sub(r"<[^>]+>", " ", body)


def _tokens(text: str) -> list[str]:
    text = html_lib.unescape(text).replace("—", " ").replace("·", " ")
    return _TOKEN.findall(text.lower())


def _snapshot(*, dates: bool = False) -> dict:
    start, end = ("2024-06", "2024-09") if dates else ("", "")
    edu_start, edu_end = ("2022-09", "2026-06") if dates else ("", "")
    return {
        "basics": {
            "name": "Alex Sample",
            "headline": "Backend student",
            "email": "alex@example.com",
            "phone": "+30 555 0100",
            "location": "Athens, GR",
            "links": [],
        },
        "summary": {"summary": "Evidence-based engineer."},
        "experience": [
            {
                "id": "exp-1",
                "kind": "internship",
                "title": "Backend Intern",
                "org": "Acme",
                "start": start,
                "end": end,
                "description": "Built internal tooling.",
                "skills": [],
                "achievements": [
                    {"text": "Cut manual setup from 2h to 20min"},
                    {"text": "Shipped a release pipeline"},
                ],
                "links": [{"label": "repo", "url": "https://example.com/repo"}],
            }
        ],
        "education": [
            {
                "id": "edu-1",
                "title": "BSc Computer Science",
                "org": "University of Sample",
                "start": edu_start,
                "end": edu_end,
                "description": "Coursework in distributed systems.",
            }
        ],
        "skills": [
            {"id": "s1", "label": "Python", "level": 7, "category": "programming"},
            {"id": "s2", "label": "SQL", "level": 5, "category": "programming"},
        ],
        "languages": [{"code": "en", "label": "English", "level": "advanced"}],
        "certifications": [],
        "achievements": [
            {"title": "Hackathon winner", "issuer": "SampleCon", "date": "2025-03", "kind": "award"}
        ],
        "interests": [{"label": "Open source"}, {"label": "Board games"}],
        "synth": [
            {
                "id": "synth-1",
                "title": "Backend Intern",
                "description": "Internship rewritten for backend roles.",
                "achievements": [{"text": "Cut manual QA setup from 2h to 20min"}],
                "source_refs": [
                    {"source_key": "experience", "item_id": "exp-1", "label": "Backend Intern"}
                ],
            }
        ],
    }


def _blocks(**items_props) -> list[dict]:
    props = {"title": "Work", "source_key": "experience", **items_props}
    return [
        {"kind": "header"},
        {"kind": "summary"},
        {"kind": "items", "props": props},
        {"kind": "skills", "props": {"title": "Skills"}},
        {"kind": "languages", "props": {"title": "Languages"}},
        {"kind": "achievements", "props": {"title": "Achievements"}},
        {"kind": "interests", "props": {"title": "Interests"}},
    ]


def _lanes(
    blocks: list[dict],
    snapshot: dict | None = None,
    design: DesignTokens | None = None,
) -> dict[str, object]:
    snapshot = snapshot or _snapshot()
    design = design or DesignTokens()
    content = TemplateContent(blocks=blocks, design=design)
    page = render_cv(content, snapshot).html
    payload = {
        "blocks": blocks,
        "snapshot": snapshot,
        "design": design.model_dump(mode="json"),
    }
    md = to_markdown(payload)
    ats = to_ats_text(payload)
    docx = "\n".join(p.text for p in open_docx(BytesIO(to_docx(payload, "CV"))).paragraphs)
    return {
        "html": _body_html(page),
        "md": md,
        "ats": ats,
        "docx": docx,
    }


def _assert_parity(
    blocks: list[dict],
    snapshot: dict | None = None,
    design: DesignTokens | None = None,
) -> None:
    out = _lanes(blocks, snapshot, design)
    expected = _tokens(str(out["html"]))
    for lane in ("md", "ats", "docx"):
        assert _tokens(str(out[lane])) == expected, f"{lane} diverges from the preview"


def test_default_matrix_full_text_parity():
    _assert_parity(_blocks())


def test_hidden_block_and_empty_blocks_parity():
    blocks = _blocks()
    blocks.append({"kind": "items", "props": {"title": "Education", "source_key": "education"}})
    blocks.append({"kind": "custom_text", "props": {"title": "Empty", "text": ""}})
    hidden = {"kind": "skills", "props": {"title": "Hidden skills"}, "hidden": True}
    _assert_parity([*blocks, hidden])


def test_show_description_parity():
    _assert_parity(_blocks(show_description=False))


def test_show_achievements_parity():
    _assert_parity(_blocks(show_achievements=False))


def test_show_skills_parity():
    snapshot = _snapshot()
    snapshot["experience"][0]["skills"] = ["Rust"]
    _assert_parity(_blocks(show_skills=False), snapshot)


def test_item_skills_parity():
    snapshot = _snapshot()
    snapshot["experience"][0]["skills"] = ["Rust"]
    _assert_parity(_blocks(), snapshot)


def test_show_links_parity():
    snapshot = _snapshot()
    snapshot["basics"]["links"] = [
        {"kind": "github", "label": "", "url": "https://github.com/alex"}
    ]
    blocks = _blocks()
    blocks[0] = {"kind": "header", "props": {"show_links": False}}
    _assert_parity(blocks, snapshot)


def test_item_links_parity():
    """An item's repo/demo link prints in every lane, with the same cap."""
    _assert_parity(_blocks(show_links=True))
    out = _lanes(_blocks(show_links=False))
    for lane in ("html", "md", "ats", "docx"):
        assert "example.com/repo" not in str(out[lane]), f"{lane} leaks a hidden item link"


def test_synth_source_chips_parity():
    """`show_source_chips=False` drops the labels from preview and exports."""
    snapshot = _snapshot()
    snapshot["synth"][0]["source_refs"][0]["label"] = "Profiled Experience"
    blocks = [
        *_blocks(),
        {
            "kind": "synth_items",
            "props": {"title": "Highlights", "selected": ["synth-1"]},
        },
    ]
    _assert_parity(blocks, snapshot)
    out = _lanes(blocks, snapshot)
    assert "Based on: Profiled Experience" in out["md"]
    off = [
        *_blocks(),
        {
            "kind": "synth_items",
            "props": {
                "title": "Highlights",
                "selected": ["synth-1"],
                "show_source_chips": False,
            },
        },
    ]
    _assert_parity(off, snapshot)
    lanes = _lanes(off, snapshot)
    assert "profiled" not in _tokens(str(lanes["html"]))
    assert "Based on:" not in lanes["md"]
    assert "Based on:" not in lanes["docx"]
    assert "profiled" not in _tokens(str(lanes["md"]))


def test_grouped_skills_parity():
    """`display="grouped"` prints the same category headings in every lane."""
    snapshot = _snapshot()
    snapshot["skills"] = [
        {"id": "s1", "label": "Python", "level": 7, "category": "programming"},
        {"id": "s2", "label": "SQL", "level": 5, "category": "programming"},
        {"id": "s3", "label": "Sketching", "level": 3, "category": "design"},
    ]
    blocks = [{"kind": "skills", "props": {"title": "Skills", "display": "grouped"}}]
    _assert_parity(blocks, snapshot)
    out = _lanes(blocks, snapshot)
    assert "Programming" in out["md"]
    assert "Design" in out["docx"]


def test_sidebar_reading_order_parity():
    """Exports read a sidebar column in the renderer's order for both sides."""
    blocks = [
        {"kind": "header"},
        {"kind": "items", "props": {"title": "Work", "source_key": "experience"}},
        {"kind": "skills", "props": {"title": "Skills"}, "area": "sidebar"},
        {"kind": "summary"},
    ]
    for side in ("left", "right"):
        design = DesignTokens(layout="sidebar", sidebar_side=side)
        _assert_parity(blocks, None, design)
        out = _lanes(blocks, None, design)
        if side == "left":
            assert out["md"].index("## Skills") < out["md"].index("## Summary")
        else:
            assert out["md"].index("## Skills") > out["md"].index("## Summary")


def test_date_format_parity():
    _assert_parity(_blocks(date_format="eu"), _snapshot(dates=True))


def test_skills_levels_parity():
    _assert_parity([{"kind": "skills", "props": {"title": "Skills", "show_levels": True}}])


def test_max_bullets_parity():
    snapshot = _snapshot()
    snapshot["experience"][0]["achievements"] = [{"text": f"Bullet {n}"} for n in range(1, 9)]
    _assert_parity(_blocks(max_bullets=8), snapshot)
    out = _lanes(_blocks(max_bullets=3), snapshot)
    assert "Bullet 4" not in out["html"]
    assert "Bullet 4" not in out["md"], "the block's max_bullets caps every lane"


def test_generation_fidelity_eight_bullets_parity():
    """Generated bullets land as CV-local overrides and print identically."""
    from app.services.cv.cv_context_service import apply_overrides

    snapshot = _snapshot()
    snapshot["experience"][0]["achievements"] = []
    overrides = {
        "experience:exp-1": {
            "achievements": [{"text": f"Generated bullet {n}"} for n in range(1, 9)]
        }
    }
    effective = apply_overrides(snapshot, {"experience": ["exp-1"]}, overrides)
    _assert_parity(_blocks(max_bullets=8), effective)
    out = _lanes(_blocks(max_bullets=8), effective)
    assert "Generated bullet 8" in out["html"]
    assert "Generated bullet 8" in out["md"]


def test_string_achievements_are_ignored_on_read():
    from app.services.cv.cv_context_service import apply_overrides

    snapshot = _snapshot()
    snapshot["experience"][0]["achievements"] = [{"text": "Profile bullet"}]
    result = apply_overrides(
        snapshot,
        {"experience": ["exp-1"]},
        {"experience:exp-1": {"achievements": ["legacy string"]}},
    )
    assert result["experience"][0]["achievements"] == [{"text": "Profile bullet"}]


def test_typed_write_models_normalize_rich_text():
    from app.schemas.cv import CvOverridePatch
    from app.services.cv.cv_blocks import CustomTextProps

    assert CvOverridePatch(description="<b>bold</b> text").description == "bold text"
    assert CvOverridePatch(achievements=["legacy"]).achievements is None
    assert CustomTextProps(title="About", text="<script>x</script>safe").text == "xsafe"
