"""Plan 229 security-pass regressions (S1/S3/S4/S8)."""

import uuid
from datetime import date
from io import BytesIO

from app.schemas.cv_template import DesignTokens, TemplateContent
from app.services.cv.cv_export_service import to_docx
from app.services.cv.cv_pdf_service import _install_no_network, _render_url_allowed
from app.services.cv.cv_renderer import render_cv

PHOTO_OK = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAAB"
PHOTO_BAD = "http://169.254.169.254/latest/meta-data/iam/security-credentials/"


def _header(show_photo: bool = True) -> TemplateContent:
    return TemplateContent(
        blocks=[{"kind": "header"}],
        design=DesignTokens(show_photo=show_photo),
    )


def test_http_photo_is_dropped_at_render_and_export():
    snapshot = {"basics": {"name": "Alex", "photo": PHOTO_BAD}}
    html = render_cv(_header(), snapshot).html
    assert "<img class='cv-photo'" not in html
    assert "169.254.169.254" not in html

    docx = "\n".join(
        p.text
        for p in __import__("docx")
        .Document(BytesIO(to_docx({"blocks": [{"kind": "header"}], "snapshot": snapshot}, "CV")))
        .paragraphs
    )
    assert "169.254" not in docx


def test_data_photo_still_renders():
    snapshot = {"basics": {"name": "Alex", "photo": PHOTO_OK}}
    html = render_cv(_header(), snapshot).html
    assert "cv-photo" in html and PHOTO_OK in html


def test_print_engine_allows_only_inline_urls():
    assert _render_url_allowed("data:image/png;base64,abc")
    assert _render_url_allowed("about:blank")
    assert not _render_url_allowed("http://169.254.169.254/")
    assert not _render_url_allowed("https://example.com/x.png")
    assert not _render_url_allowed("file:///etc/passwd")


async def test_print_engine_route_aborts_an_http_image():
    class _Route:
        def __init__(self):
            self.continued = False
            self.aborted = False

        async def continue_(self):
            self.continued = True

        async def abort(self):
            self.aborted = True

    class _Request:
        def __init__(self, url):
            self.url = url

    class _Page:
        def __init__(self):
            self.handler = None

        async def route(self, pattern, handler):
            assert pattern == "**/*"
            self.handler = handler

    page = _Page()
    await _install_no_network(page)
    assert page.handler is not None

    http_route = _Route()
    await page.handler(http_route, _Request("http://169.254.169.254/latest"))
    assert http_route.aborted and not http_route.continued

    data_route = _Route()
    await page.handler(data_route, _Request("data:image/png;base64,abc"))
    assert data_route.continued and not data_route.aborted


async def test_patch_refuses_a_non_allowlisted_override(client, db, auth_headers):
    created = await client.post(
        "/api/v1/cv", json={"title": "Gate CV", "kind": "resume"}, headers=auth_headers
    )
    cv = created.json()
    response = await client.patch(
        f"/api/v1/cv/{cv['id']}",
        json={
            "working_content": {
                "blocks": [{"kind": "header"}],
                "overrides": {"basics:basics": {"photo": PHOTO_BAD}},
            }
        },
        headers=auth_headers,
    )
    assert response.status_code == 400, response.text
    assert "not renderable" in response.text

    wrong_source = await client.patch(
        f"/api/v1/cv/{cv['id']}",
        json={
            "working_content": {
                "overrides": {"skills:s1": {"title": "Not a skill field"}},
            }
        },
        headers=auth_headers,
    )
    assert wrong_source.status_code == 400, wrong_source.text

    unrendered_language_field = await client.patch(
        f"/api/v1/cv/{cv['id']}",
        json={"working_content": {"overrides": {"languages:en": {"code": "fr"}}}},
        headers=auth_headers,
    )
    assert unrendered_language_field.status_code == 400, unrendered_language_field.text


async def test_patch_accepts_the_canonical_bullet_override(client, db, auth_headers):
    created = await client.post(
        "/api/v1/cv", json={"title": "Bullets CV", "kind": "resume"}, headers=auth_headers
    )
    cv = created.json()
    response = await client.patch(
        f"/api/v1/cv/{cv['id']}",
        json={
            "working_content": {
                "overrides": {
                    "experience:e1": {
                        "description": "Local text",
                        "achievements": [{"text": "Local bullet"}],
                    }
                }
            }
        },
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["working_content"]["overrides"]["experience:e1"]["achievements"] == [
        {"text": "Local bullet"}
    ]


async def test_patch_refuses_oversized_override_and_bad_blocks(client, db, auth_headers):
    created = await client.post(
        "/api/v1/cv", json={"title": "Bounds CV", "kind": "resume"}, headers=auth_headers
    )
    cv = created.json()
    oversized = await client.patch(
        f"/api/v1/cv/{cv['id']}",
        json={
            "working_content": {
                "overrides": {"experience:e1": {"title": "x" * 500}},
            }
        },
        headers=auth_headers,
    )
    assert oversized.status_code in (400, 422), oversized.text

    malformed = await client.patch(
        f"/api/v1/cv/{cv['id']}",
        json={"working_content": {"blocks": [{"kind": "no_such_block"}]}},
        headers=auth_headers,
    )
    assert malformed.status_code in (400, 422), malformed.text


async def test_version_preview_carries_defensive_headers(client, db, auth_headers):
    created = await client.post(
        "/api/v1/cv", json={"title": "Headers CV", "kind": "resume"}, headers=auth_headers
    )
    cv = created.json()
    compiled = await client.post(f"/api/v1/cv/{cv['id']}/compile", headers=auth_headers)
    assert compiled.status_code == 201, compiled.text
    preview = await client.get(f"/api/v1/cv/{cv['id']}/versions/1/preview", headers=auth_headers)
    assert preview.status_code == 200, preview.text
    assert preview.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'none'" in preview.headers["content-security-policy"]


async def test_101st_pin_is_refused(db, auth_headers):
    import pytest

    from app.core.errors import ValidationError
    from app.models.cv_model import CvDocument
    from app.models.experience_model import ExperienceItem
    from app.schemas.cv import CvDocumentCreate
    from app.schemas.cv_synth import (
        CvSynthBullet,
        CvSynthItemCreate,
        CvSynthPayload,
        CvSynthVoice,
    )
    from app.services.cv.cv_service import CvService
    from app.services.cv.cv_synth_service import CvSynthService

    user_id = uuid.UUID(
        __import__("json").loads(
            __import__("base64").urlsafe_b64decode(
                auth_headers["Authorization"].split(" ", 1)[1].split(".")[1] + "=="
            )
        )["sub"]
    )
    item = ExperienceItem(
        user_id=user_id,
        kind="internship",
        title="Backend Intern",
        org_name="Acme",
        start=date(2024, 6, 1),
        status="active",
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    variant = await CvSynthService(db).create_manual(
        user_id,
        CvSynthItemCreate(
            refs=[{"source_key": "experience", "item_id": str(item.id)}],
            payload=CvSynthPayload(achievements=[CvSynthBullet(text="Pinned bullet")]),
            voice=CvSynthVoice(language="en"),
        ),
    )
    cv = await CvService(db).create(user_id, CvDocumentCreate(title="Pin cap"))
    row = await db.get(CvDocument, cv.id)
    row.context = {
        "mode": "all",
        "include": [],
        "exclude": [],
        "synth_pins": {f"experience:{uuid.uuid4()}": str(uuid.uuid4()) for _ in range(100)},
    }
    await db.commit()
    await db.refresh(row)
    with pytest.raises(ValidationError, match="at most 100"):
        await CvSynthService(db).pin_single(
            row, user_id, "experience", str(item.id), str(variant.id)
        )
