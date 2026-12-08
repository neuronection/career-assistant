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


def _lanes(blocks: list[dict], snapshot: dict | None = None) -> dict[str, object]:
    snapshot = snapshot or _snapshot()
    content = TemplateContent(blocks=blocks, design=DesignTokens())
    page = render_cv(content, snapshot).html
    md = to_markdown({"blocks": blocks, "snapshot": snapshot})
    ats = to_ats_text({"blocks": blocks, "snapshot": snapshot})
    docx = "\n".join(
        p.text
        for p in open_docx(
            BytesIO(to_docx({"blocks": blocks, "snapshot": snapshot}, "CV"))
        ).paragraphs
    )
    return {
        "html": _body_html(page),
        "md": md,
        "ats": ats,
        "docx": docx,
    }


def _assert_parity(blocks: list[dict], snapshot: dict | None = None) -> None:
    out = _lanes(blocks, snapshot)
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


def test_characterize_show_description_gap():
    out = _lanes(_blocks(show_description=False))
    assert "Built internal tooling." not in out["html"]
    assert "Built internal tooling." in out["md"]


def test_characterize_show_achievements_gap():
    out = _lanes(_blocks(show_achievements=False))
    assert "Cut manual setup" not in out["html"]
    assert "Cut manual setup" in out["md"]


def test_characterize_show_skills_gap():
    snapshot = _snapshot()
    snapshot["experience"][0]["skills"] = ["Rust"]
    out = _lanes(_blocks(show_skills=False), snapshot)
    assert "Rust" not in out["html"]
    assert "Rust" in out["md"]


def test_characterize_item_skills_gap():
    snapshot = _snapshot()
    snapshot["experience"][0]["skills"] = ["Rust"]
    out = _lanes(_blocks(), snapshot)
    assert "Rust" in out["html"]
    assert "Skills: Rust" in out["md"], "exports prefix the item skill list"


def test_characterize_show_links_gap():
    snapshot = _snapshot()
    snapshot["basics"]["links"] = [
        {"kind": "github", "label": "", "url": "https://github.com/alex"}
    ]
    blocks = _blocks()
    blocks[0] = {"kind": "header", "props": {"show_links": False}}
    out = _lanes(blocks, snapshot)
    assert "github.com/alex" not in out["html"]
    assert "github.com/alex" in out["md"]


def test_characterize_date_format_gap():
    out = _lanes(_blocks(date_format="eu"), _snapshot(dates=True))
    assert "06/2024" in out["html"]
    assert "06/2024" not in out["md"]


def test_characterize_skills_levels_gap():
    out = _lanes([{"kind": "skills", "props": {"title": "Skills", "show_levels": True}}])
    assert "7/10" in out["html"]
    assert "7/10" not in out["md"]


def test_characterize_max_bullets_gap():
    snapshot = _snapshot()
    snapshot["experience"][0]["achievements"] = [
        {"text": f"Bullet {n}"} for n in range(1, 9)
    ]
    out = _lanes(_blocks(max_bullets=8), snapshot)
    assert "Bullet 6" not in out["html"], "renderer still hard-caps achievements at 5"
    assert "Bullet 6" in out["md"], "exports print every bullet"
