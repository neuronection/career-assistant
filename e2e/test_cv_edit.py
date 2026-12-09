"""Plan 230 U6 — CV editing end-to-end proof (Appendix C).

One drawer edits a profile item **for this CV only**, the Skills section
card is the single include/order surface, saves are truthful (a stale
`expected_updated_at` surfaces the CAS conflict banner without losing the
local edits; a failed save keeps the pending patch and retries), and every
export agrees with the preview. Editing never calls AI.

Covered scenarios: 2 (reorder skills), 3 (CV-only identity), 4 (CV-only
bullets), 7/8 (save failure + retry), 10 (parity — the PDF half is
engine-gated), 11 (the canvas is preview-only, no blocking dialog).
"""

import html
import json
import re
import time
import zipfile
from io import BytesIO

import pytest
from conftest import API, BASE_URL, api_headers
from playwright.sync_api import Page, expect

ORIGINAL = {
    "title": "Retail Operations Assistant",
    "org_name": "Northwind Outfitters",
    "start": "2022-06-01",
    "end": "2024-08-31",
    "description": "Stock control and till reconciliation across two stores.",
    "achievements": [
        {"text": "Cut nightly stock-count time"},
        {"text": "Trained 6 new starters"},
    ],
}

EDITED = {
    "title": "Operations Lead",
    "org": "Blueharbor Retail",
    "start": "2021-03",
    "end": "2023-06",
    "description": "Led the nightly reconciliation across three stores.",
    "bullets": [
        "Cut stock-count time by half",
        "Coached 8 new starters",
        "Wrote the reconciliation checklist",
    ],
}

# Catalog keys (labels: Programming / Data Analysis / Organization & Planning).
SKILLS = (("organization", 6), ("data-analysis", 5), ("programming", 4))
ORG_SKILL_LABEL = "Organization & Planning"
ORG_SKILL_HTML = "Organization &amp; Planning"


def _json_headers() -> dict[str, str]:
    return api_headers({"Content-Type": "application/json"})


def _create_experience(page: Page) -> str:
    response = page.request.post(
        f"{API}/me/experience",
        data=json.dumps({**ORIGINAL, "kind": "job", "status": "active"}),
        headers=_json_headers(),
    )
    assert response.ok, response.text()
    return response.json()["id"]


def _set_skills(page: Page) -> dict[str, str]:
    response = page.request.put(
        f"{API}/me/skills",
        data=json.dumps(
            {"skills": [{"skill_key": key, "level": level} for key, level in SKILLS]}
        ),
        headers=_json_headers(),
    )
    assert response.ok, response.text()
    listed = page.request.get(f"{API}/me/skills", headers=api_headers())
    assert listed.ok, listed.text()
    return {row["key"]: str(row["skill_id"]) for row in listed.json()}


def _create_cv(page: Page, title: str) -> str:
    response = page.request.post(
        f"{API}/cv",
        data=json.dumps({"title": title}),
        headers=_json_headers(),
    )
    assert response.ok, response.text()
    return response.json()["id"]


def _open_builder(page: Page, cv_id: str) -> None:
    page.goto(f"{BASE_URL}/cv/{cv_id}")
    expect(page.get_by_test_id("cv-builder")).to_be_visible(timeout=30_000)
    expect(page.get_by_test_id("preview-frame")).to_be_visible(timeout=30_000)


def _seed_large_profile(page: Page, *, items: int = 50, skills: int = 50) -> list[dict]:
    """50 experience entries (each with one participation) + 50 self-reported
    skills = 100 skills on the CV. The bulk self-report endpoint caps a call at
    60 rows, so the two sources together reach the 100-skill target."""
    for index in range(items):
        response = page.request.post(
            f"{API}/me/experience",
            data=json.dumps(
                {
                    "title": f"Scale role {index}",
                    "kind": "job",
                    "org_name": "Scale Corp",
                    "start": "2020-01-01",
                    "end": "2021-01-01",
                    "description": "Scale evidence.",
                    "skills": [
                        {
                            "skill_key": f"e2e-scale-{index}",
                            "role_in_item": "primary",
                        }
                    ],
                    "status": "active",
                }
            ),
            headers=_json_headers(),
        )
        assert response.ok, response.text()
    applied = page.request.post(
        f"{API}/me/experience/derivation/apply",
        data=json.dumps({}),
        headers=_json_headers(),
    )
    assert applied.ok, applied.text()
    self_report = [
        {"skill_key": f"e2e-self-{index}", "level": 5} for index in range(skills)
    ]
    response = page.request.put(
        f"{API}/me/skills",
        data=json.dumps({"skills": self_report}),
        headers=_json_headers(),
    )
    assert response.ok, response.text()
    listed = page.request.get(f"{API}/me/skills", headers=api_headers())
    assert listed.ok, listed.text()
    return listed.json()


def _preview_html(
    page: Page, *, contains: str = "", absent: str = "", timeout_s: float = 30.0
) -> str:
    """Wait for the preview iframe's srcdoc to carry/lose a token."""
    frame = page.get_by_test_id("preview-frame")
    deadline = time.time() + timeout_s
    srcdoc = ""
    while time.time() < deadline:
        srcdoc = frame.get_attribute("srcdoc") or ""
        if contains in srcdoc and (not absent or absent not in srcdoc):
            return srcdoc
        page.wait_for_timeout(250)
    raise AssertionError(
        f"preview never settled (wanted {contains!r}, without {absent!r})"
    )


def _wait_saved(page: Page, timeout: float = 20_000) -> None:
    expect(page.get_by_test_id("autosave-indicator")).to_have_text(
        "Saved", timeout=timeout
    )


def _section_edit_button(page: Page, item_id: str):
    return page.locator(
        f'[data-testid^="section-item-"][data-testid$="-edit-{item_id}"]'
    ).first


def _edit_item_in_drawer(page: Page, item_id: str) -> None:
    _section_edit_button(page, item_id).click()
    expect(page.get_by_test_id("item-drawer")).to_be_visible(timeout=15_000)

    page.get_by_test_id("item-drawer-input-title").fill(EDITED["title"])
    page.get_by_test_id("item-drawer-input-org").fill(EDITED["org"])
    page.get_by_test_id("item-drawer-input-start").fill(EDITED["start"])
    page.get_by_test_id("item-drawer-input-end").fill(EDITED["end"])

    editor = page.get_by_test_id("item-drawer-input-description").locator(
        "[contenteditable='true']"
    )
    editor.click()
    page.keyboard.press("ControlOrMeta+a")
    page.keyboard.type(EDITED["description"])

    page.get_by_test_id("item-drawer-bullet-0").get_by_role("textbox").fill(
        EDITED["bullets"][0]
    )
    page.get_by_test_id("item-drawer-bullet-1").get_by_role("textbox").fill(
        EDITED["bullets"][1]
    )
    page.get_by_test_id("item-drawer-add-bullet").click()
    page.get_by_test_id("item-drawer-bullet-2").get_by_role("textbox").fill(
        EDITED["bullets"][2]
    )

    page.get_by_test_id("item-drawer-save").click()
    expect(page.get_by_test_id("item-drawer-saved")).to_be_visible(timeout=20_000)
    page.get_by_test_id("item-drawer-cancel").click()
    expect(page.get_by_test_id("item-drawer")).to_have_count(0)


def _export(page: Page, cv_id: str, fmt: str) -> bytes:
    response = page.request.post(
        f"{API}/cv/{cv_id}/export",
        data=json.dumps({"format": fmt}),
        headers=_json_headers(),
    )
    assert response.ok, response.text()
    return response.body()


def _docx_paragraphs(payload: bytes) -> list[str]:
    with zipfile.ZipFile(BytesIO(payload)) as archive:
        xml = archive.read("word/document.xml").decode("utf-8")
    paragraphs = []
    for chunk in xml.split("</w:p>"):
        runs = re.findall(r"<w:t[^>]*>([^<]*)</w:t>", chunk)
        text = html.unescape("".join(runs)).strip()
        if text:
            paragraphs.append(text)
    return paragraphs


def _ai_totals(page: Page) -> tuple[int, int]:
    """(every ledger row, `embed` rows) in the audit window.

    Vector indexing (`embed`) is infrastructure on every profile write, so
    the editing proof compares the *generative* remainder: an edit must
    never spend a model call.
    """

    def total(extra: str = "") -> int:
        response = page.request.get(
            f"{API}/admin/audit/ai/generations?window=24h&limit=1{extra}",
            headers=api_headers(),
        )
        assert response.ok, response.text()
        return int(response.json()["total"])

    return total(), total("&task=embed")


def _generative_calls(totals: tuple[int, int]) -> int:
    return totals[0] - totals[1]


def _watch_dialogs(page: Page) -> list[str]:
    seen: list[str] = []

    def _handle(dialog) -> None:
        seen.append(dialog.message)
        dialog.dismiss()

    page.on("dialog", _handle)
    return seen


def test_cv_edit_section_rows_fit_mobile(page) -> None:
    """390px: item rows wrap their actions instead of clipping them."""
    _create_experience(page)
    _set_skills(page)
    cv_id = _create_cv(page, "E2E Mobile Rows CV")
    page.set_viewport_size({"width": 390, "height": 844})
    _open_builder(page, cv_id)
    page.get_by_test_id("pane-inspector").click()

    row = page.locator(
        '[data-testid^="section-item-"][data-testid*="-row-"]'
    ).first
    expect(row).to_be_visible(timeout=20_000)
    assert page.evaluate(
        "document.documentElement.scrollWidth <= window.innerWidth + 1"
    )
    row_box = row.bounding_box()
    assert row_box is not None
    for action in row.locator("button").all():
        box = action.bounding_box()
        if box is None:
            continue
        assert box["x"] >= row_box["x"] - 1
        assert box["x"] + box["width"] <= row_box["x"] + row_box["width"] + 1


def test_cv_edit_empty_profile_opens_with_empty_hints(page) -> None:
    """An empty profile opens the builder and explains the empty sections.

    Offline/desktop is a documented desktop-lane case (the web e2e server is
    always reachable), so it is stated here rather than faked.
    """
    cv_id = _create_cv(page, "E2E Empty Profile CV")
    _open_builder(page, cv_id)
    page.get_by_role("tab", name="Sections").click()
    expect(
        page.locator('[data-testid^="section-empty-items-"]').first
    ).to_be_visible(timeout=20_000)
    expect(
        page.locator('[data-testid^="section-empty-items-"]').first
    ).to_have_text("No items included — include them in Context.")
    page.get_by_role("tab", name="Context").click()
    expect(page.get_by_test_id("context-group-count-experience")).to_have_text(
        "0/0"
    )


def test_cv_edit_large_profile_group_toggle_is_one_write(page) -> None:
    """50 items + 100 skills: the builder opens and a group toggle is one
    replacement write inside the suite's time budget.

    Offline/desktop is a documented desktop-lane case (the web e2e server is
    always reachable), so it is stated here rather than faked.
    """
    listed = _seed_large_profile(page)
    assert len(listed) >= 100, "the profile carries 100 skills"
    cv_id = _create_cv(page, "E2E Scale CV")

    started = time.monotonic()
    page.goto(f"{BASE_URL}/cv/{cv_id}")
    expect(page.get_by_test_id("cv-builder")).to_be_visible(timeout=60_000)
    expect(page.get_by_test_id("preview-frame")).to_be_visible(timeout=60_000)
    page.get_by_role("tab", name="Context").click()
    assert time.monotonic() - started < 60.0, "builder + Context open within budget"

    item_writes: list[str] = []
    group_writes: list[str] = []

    def _record(request) -> None:
        if request.method != "PUT":
            return
        if request.url.endswith(f"/cv/{cv_id}/context/item"):
            item_writes.append(request.url)
        elif request.url.endswith(f"/cv/{cv_id}/context"):
            group_writes.append(request.url)

    page.on("request", _record)
    toggle_started = time.monotonic()
    with page.expect_response(
        lambda response: response.request.method == "PUT"
        and response.url.endswith(f"/cv/{cv_id}/context")
    ) as response:
        page.get_by_role(
            "checkbox", name="Include all Work Experience"
        ).click()
    assert response.value.ok, response.value.text()
    elapsed = time.monotonic() - toggle_started
    assert elapsed < 15.0, f"group toggle within budget, took {elapsed:.1f}s"
    assert item_writes == [], "no per-item context writes"
    assert len(group_writes) == 1, "exactly one replacement write"


def test_cv_edit_drawer_is_cv_local_and_exports_agree(page) -> None:
    dialogs = _watch_dialogs(page)
    item_id = _create_experience(page)
    _set_skills(page)
    cv_id = _create_cv(page, "E2E Editing CV")
    ai_before = _generative_calls(_ai_totals(page))

    _open_builder(page, cv_id)
    _preview_html(page, contains=ORIGINAL["title"])
    expect(page.get_by_test_id("canvas-edit-hint")).to_have_text(
        "Preview is print-exact; edit in the list."
    )
    # The canvas is a sandboxed print iframe: clicking it never opens an editor.
    page.get_by_test_id("preview-frame").click()
    expect(page.get_by_test_id("item-drawer")).to_have_count(0)

    _edit_item_in_drawer(page, item_id)

    # The preview is the print path: it carries every edit.
    html = _preview_html(page, contains=EDITED["title"])
    assert EDITED["org"] in html
    assert "Mar 2021" in html and "Jun 2023" in html
    assert EDITED["description"] in html
    for bullet in EDITED["bullets"]:
        assert bullet in html
    assert ORIGINAL["title"] not in html

    # Reload: the edit survives and each edited field is marked CV-local.
    _open_builder(page, cv_id)
    _preview_html(page, contains=EDITED["title"])
    _section_edit_button(page, item_id).click()
    expect(page.get_by_test_id("item-drawer")).to_be_visible(timeout=15_000)
    expect(page.get_by_test_id("item-drawer-input-title")).to_have_value(
        EDITED["title"]
    )
    expect(page.get_by_test_id("item-drawer-owner-title")).to_have_text("This CV only")
    expect(page.get_by_test_id("item-drawer-owner-org")).to_have_text("This CV only")
    page.get_by_test_id("item-drawer-cancel").click()

    # The same drawer also opens from the Context row (one editor, no fork).
    page.get_by_role("tab", name="Context").click()
    page.get_by_test_id(f"context-open-drawer-experience:{item_id}").click()
    expect(page.get_by_test_id("item-drawer")).to_be_visible(timeout=15_000)
    page.get_by_test_id("item-drawer-cancel").click()

    # CV-local: the profile row is byte-identical.
    rows = page.request.get(f"{API}/me/experience", headers=api_headers()).json()[
        "items"
    ]
    row = next(entry for entry in rows if entry["id"] == item_id)
    assert row["title"] == ORIGINAL["title"]
    assert row["org_name"] == ORIGINAL["org_name"]
    assert row["start"] == ORIGINAL["start"]
    assert row["end"] == ORIGINAL["end"]
    assert row["description"] == ORIGINAL["description"]
    assert [entry["text"] for entry in row["achievements"]] == [
        entry["text"] for entry in ORIGINAL["achievements"]
    ]

    # Export parity: markdown, DOCX and ATS print the same edited item.
    markdown = _export(page, cv_id, "md").decode("utf-8")
    ats = _export(page, cv_id, "ats_text").decode("utf-8")
    docx_paragraphs = _docx_paragraphs(_export(page, cv_id, "docx"))
    docx = "\n".join(docx_paragraphs)
    for text in (markdown, ats, docx):
        assert EDITED["title"] in text
        assert EDITED["org"] in text
        assert EDITED["description"] in text
        for bullet in EDITED["bullets"]:
            assert bullet in text, f"{bullet!r} missing from the export"
        assert ORIGINAL["org_name"] not in text, (
            "the override must win over the profile"
        )
    assert len(docx_paragraphs) > 1

    # No generative AI call, no blocking confirmation dialog.
    assert _generative_calls(_ai_totals(page)) == ai_before
    assert dialogs == []


def test_cv_edit_skills_manager_include_and_order_agree(page) -> None:
    dialogs = _watch_dialogs(page)
    skill_ids = _set_skills(page)
    cv_id = _create_cv(page, "E2E Skills CV")
    ai_before = _generative_calls(_ai_totals(page))

    _open_builder(page, cv_id)
    _preview_html(page, contains=ORG_SKILL_HTML)

    analysis = skill_ids["data-analysis"]
    programming = skill_ids["programming"]

    # 280px inspector rail: the label column keeps a floor instead of
    # shrinking into word fragments ("Organiz ation &").
    label = page.get_by_test_id(f"skills-label-{programming}")
    expect(label).to_be_visible(timeout=15_000)
    label_wrap = page.locator(
        f'[data-testid="skills-row-{programming}"] .ca-list-label'
    )
    label_box = label_wrap.bounding_box()
    assert label_box is not None
    assert label_box["width"] >= 90

    check = page.get_by_test_id(f"skills-check-{analysis}")
    expect(check).to_be_checked()
    check.uncheck()
    # A toast is how a removal is offered — never a blocking dialog.
    expect(page.get_by_test_id("undo-notice-host")).to_be_visible(timeout=10_000)
    _preview_html(page, contains=ORG_SKILL_HTML, absent="Data Analysis")
    expect(check).not_to_be_checked()

    # Reorder: Programming moves from third to first.
    page.get_by_test_id(f"skills-up-{programming}").click()
    page.wait_for_timeout(300)
    page.get_by_test_id(f"skills-up-{programming}").click()
    _wait_saved(page)

    html = _preview_html(page, contains="Programming", absent="Data Analysis")
    assert html.index("Programming") < html.index(ORG_SKILL_HTML)

    # Reload keeps include + order (one truth: context exclude + props.order).
    _open_builder(page, cv_id)
    html = _preview_html(page, contains=ORG_SKILL_HTML, absent="Data Analysis")
    assert html.index("Programming") < html.index(ORG_SKILL_HTML)

    document = page.request.get(f"{API}/cv/{cv_id}", headers=api_headers()).json()
    excluded = document["context"]["exclude"]
    assert {"source_key": "skills", "item_id": analysis} in excluded
    skills_block = next(
        block
        for block in document["working_content"]["blocks"]
        if block["kind"] == "skills"
    )
    assert skills_block["props"]["order"][:3] == [
        programming,
        skill_ids["organization"],
        analysis,
    ]

    markdown = _export(page, cv_id, "md").decode("utf-8")
    ats = _export(page, cv_id, "ats_text").decode("utf-8")
    docx = "\n".join(_docx_paragraphs(_export(page, cv_id, "docx")))
    for text in (markdown, ats, docx):
        assert "Data Analysis" not in text, "an unchecked skill never prints"
        assert text.index("Programming") < text.index(ORG_SKILL_LABEL)
        assert ORG_SKILL_LABEL in text

    assert _generative_calls(_ai_totals(page)) == ai_before
    assert dialogs == []


def test_cv_edit_stale_expected_updated_at_shows_conflict(page) -> None:
    item_id = _create_experience(page)
    cv_id = _create_cv(page, "E2E Conflict CV")

    _open_builder(page, cv_id)
    _preview_html(page, contains=ORIGINAL["title"])
    _section_edit_button(page, item_id).click()
    expect(page.get_by_test_id("item-drawer")).to_be_visible(timeout=15_000)
    page.get_by_test_id("item-drawer-input-title").fill("Conflict Draft Title")

    # Another tab saves first: the document's updated_at moves on.
    renamed = page.request.patch(
        f"{API}/cv/{cv_id}",
        data=json.dumps({"title": "Renamed in another tab"}),
        headers=_json_headers(),
    )
    assert renamed.ok, renamed.text()

    page.get_by_test_id("item-drawer-save").click()
    expect(page.get_by_test_id("cv-conflict-banner")).to_be_visible(timeout=20_000)
    expect(page.get_by_test_id("item-drawer-conflict")).to_be_visible()
    # The local edits are never thrown away without a choice.
    expect(page.get_by_test_id("item-drawer-input-title")).to_have_value(
        "Conflict Draft Title"
    )
    body = page.get_by_test_id("cv-conflict-banner").inner_text()
    assert "changed in another tab" in body

    page.get_by_test_id("item-drawer-reload").click()
    expect(page.get_by_test_id("cv-conflict-banner")).to_have_count(0, timeout=20_000)

    page.reload()
    expect(page.get_by_test_id("cv-title-input")).to_have_value(
        "Renamed in another tab"
    )
    html = _preview_html(page, contains=ORIGINAL["title"])
    assert "Conflict Draft Title" not in html


def test_cv_edit_failed_save_banner_and_retry(page) -> None:
    _create_experience(page)
    cv_id = _create_cv(page, "E2E Retry CV")

    _open_builder(page, cv_id)
    _preview_html(page, contains=ORIGINAL["title"])

    def _abort_patch(route) -> None:
        if route.request.method == "PATCH":
            route.abort()
        else:
            route.continue_()

    pattern = f"**/api/v1/cv/{cv_id}"
    page.route(pattern, _abort_patch)
    # A section rename rides the debounced autosave (a full-document PATCH).
    page.get_by_label("Section title").first.fill("E2E Retry Section")

    expect(page.get_by_test_id("autosave-error")).to_be_visible(timeout=20_000)
    expect(page.get_by_test_id("autosave-retry")).to_be_visible()
    expect(page.get_by_test_id("autosave-indicator")).to_have_text("Not saved")

    page.unroute(pattern)
    page.get_by_test_id("autosave-retry").click()
    expect(page.get_by_test_id("autosave-error")).to_have_count(0, timeout=20_000)
    _wait_saved(page)

    document = page.request.get(f"{API}/cv/{cv_id}", headers=api_headers()).json()
    titles = [
        block["props"].get("title")
        for block in document["working_content"]["blocks"]
        if block.get("props")
    ]
    assert "E2E Retry Section" in titles, "the retry persisted the pending patch"


def test_cv_edit_pdf_prints_the_edits_when_the_engine_exists(page) -> None:
    item_id = _create_experience(page)
    cv_id = _create_cv(page, "E2E Editing PDF")

    _open_builder(page, cv_id)
    _preview_html(page, contains=ORIGINAL["title"])
    _edit_item_in_drawer(page, item_id)
    _preview_html(page, contains=EDITED["title"])

    response = page.request.post(
        f"{API}/cv/{cv_id}/export",
        data=json.dumps({"format": "pdf"}),
        headers=_json_headers(),
    )
    if response.status == 503:
        pytest.skip(f"no server PDF engine on this host: {response.text()[:120]}")
    assert response.ok, response.text()
    payload = response.body()
    assert payload[:4] == b"%PDF"

    pdfium = pytest.importorskip("pypdfium2")
    document = pdfium.PdfDocument(payload)
    pages = len(document)
    assert pages >= 1
    printed = "".join(
        document[index].get_textpage().get_text_bounded() or ""
        for index in range(pages)
    )
    assert "Blueharbor" in printed, "the CV-local org is printed"
    assert "Northwind" not in printed, "the profile org must not leak into the print"

    cv = page.request.get(f"{API}/cv/{cv_id}", headers=api_headers()).json()
    assert pages <= cv["max_pages"]
