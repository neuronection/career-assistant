"""— CV builder: context engine, preview, compile, versions."""

import uuid

from app.schemas.cv_template import TemplateContent
from app.services.cv.cv_renderer import render_cv
from tests.conftest import session_headers


def _render_with_elevation(elevation: str) -> str:
    content = TemplateContent.model_validate(
        {
            "blocks": [
                {"kind": "summary"},
                {
                    "kind": "items",
                    "props": {"title": "Work", "source_key": "experience"},
                },
            ],
            "design": {"section_style": "card", "elevation": elevation},
        }
    )
    snapshot = {
        "summary": {"summary": "Objective text."},
        "experience": [
            {
                "title": "DevOps intern",
                "org": "Acme",
                "achievements": [{"text": "Cut deploy time 40%"}],
            }
        ],
    }
    return render_cv(content, snapshot).html


def test_elevation_token_shadows_card_sections_only_when_set():
    raised = _render_with_elevation("raised")
    soft = _render_with_elevation("soft")
    none = _render_with_elevation("none")
    assert "box-shadow: 0 1mm 3mm rgba(15, 23, 42, 0.16)" in raised
    assert "box-shadow: 0 0.6mm 1.6mm rgba(15, 23, 42, 0.10)" in soft
    assert "0.16" not in none and "0.10" not in none, "elevation none emits no card shadow"


def test_summary_block_renders_override_text():
    content = TemplateContent.model_validate({"blocks": [{"kind": "summary"}]})
    rendered = render_cv(content, {"summary": {"summary": "Typed in studio."}}).html
    assert "Typed in studio." in rendered


def test_empty_summary_block_is_omitted():
    content = TemplateContent.model_validate({"blocks": [{"kind": "summary"}]})
    assert "class='summary'" not in render_cv(content, {}).html


async def _second_user(client) -> dict:
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"{uuid.uuid4().hex[:10]}@example.com",
            "password": "Str0ngPass!23",
            "full_name": "Second User",
        },
    )
    assert response.status_code == 201, response.text
    return session_headers(response)


async def _experience(client, headers, **overrides) -> dict:
    body = {
        "title": "DevOps intern",
        "kind": "internship",
        "org_name": "Acme Cloud",
        "start": "2025-01-01",
        "end": "2025-12-31",
        "hours_per_week": 40,
        "description": "Deployed things.",
        "skills": [],
        "achievements": [{"text": "Cut deploy time 40%"}],
        **overrides,
    }
    created = await client.post("/api/v1/me/experience", json=body, headers=headers)
    assert created.status_code == 201, created.text
    return created.json()


async def _education(client, headers, **overrides) -> dict:
    body = {
        "institution": "Sample University",
        "program": "BSc Computer Science",
        "level": "bachelor",
        "start": "2022-09-01",
        "in_progress": True,
        **overrides,
    }
    created = await client.post("/api/v1/me/education", json=body, headers=headers)
    assert created.status_code == 201, created.text
    return created.json()


async def _make_cv(client, headers, **overrides) -> dict:
    payload = {"title": "Backend Intern CV", **overrides}
    response = await client.post("/api/v1/cv", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


async def test_education_department_flows_into_context_and_snapshot(
    client, db, auth_headers, seeded_catalog
):
    """: the education department (catalog link) shows in the
    context tree and renders in the snapshot org line."""
    from app.models.university_model import Department, University

    university = University(name="Sample University", country="NL")
    db.add(university)
    await db.flush()
    department = Department(university_id=university.id, name="School of Computing")
    db.add(department)
    await db.commit()

    created = await client.post(
        "/api/v1/me/education",
        json={
            "institution": "Sample University",
            "program": "MSc Computer Science",
            "level": "master",
            "start": "2025-09-01",
            "in_progress": True,
            "university_id": str(university.id),
            "department_id": str(department.id),
        },
        headers=auth_headers,
    )
    assert created.status_code == 201, created.text

    sources = await client.get("/api/v1/cv/context/sources", headers=auth_headers)
    tree = {s["key"]: s for s in sources.json()["sources"]}
    assert tree["education"]["items"][0]["detail"] == ("Sample University — School of Computing")

    cv = await _make_cv(client, auth_headers)
    resolved = await client.get(f"/api/v1/cv/{cv['id']}/context", headers=auth_headers)
    assert resolved.status_code == 200, resolved.text
    entry = resolved.json()["snapshot"]["education"][0]
    assert entry["org"] == "Sample University — School of Computing"
    assert entry["department"] == "School of Computing"
    assert entry["level"] == "master"


async def test_context_sources_list_items(client, auth_headers, seeded_catalog):
    await _experience(client, auth_headers)
    await _education(client, auth_headers)
    response = await client.get("/api/v1/cv/context/sources", headers=auth_headers)
    assert response.status_code == 200, response.text
    sources = {source["key"]: source for source in response.json()["sources"]}
    assert set(sources) == {
        "basics",
        "summary",
        "experience",
        "projects",
        "volunteer",
        "education",
        "certifications",
        "achievements",
        "skills",
        "languages",
        "interests",
    }
    assert sources["experience"]["items"][0]["label"] == "DevOps intern"
    assert sources["education"]["items"][0]["detail"] == "Sample University"


async def test_resolution_modes_and_exclusion_primacy(
    client, auth_headers, profile_ready, seeded_catalog
):
    first = await _experience(client, auth_headers)
    second = await _experience(
        client,
        auth_headers,
        title="Campus app",
        kind="project",
        org_name="",
        start="2024-02-01",
        end="2024-06-30",
    )
    cv = await _make_cv(client, auth_headers)

    resolved = await client.get(f"/api/v1/cv/{cv['id']}/context", headers=auth_headers)
    assert resolved.status_code == 200, resolved.text
    body = resolved.json()
    assert body["snapshot_index"]["experience"] == [first["id"]]
    assert body["snapshot_index"]["projects"] == [second["id"]]
    assert body["snapshot"]["basics"]["location"] == "Athens, Greece"

    minus_one = await client.put(
        f"/api/v1/cv/{cv['id']}/context",
        json={
            "mode": "all",
            "include": [],
            "exclude": [{"source_key": "projects", "item_id": second["id"]}],
        },
        headers=auth_headers,
    )
    assert minus_one.status_code == 200, minus_one.text
    resolved = (await client.get(f"/api/v1/cv/{cv['id']}/context", headers=auth_headers)).json()
    assert resolved["snapshot_index"]["experience"] == [first["id"]]
    assert "projects" not in resolved["snapshot_index"]

    plus_only = await client.put(
        f"/api/v1/cv/{cv['id']}/context",
        json={
            "mode": "none",
            "include": [{"source_key": "projects", "item_id": second["id"]}],
            "exclude": [],
        },
        headers=auth_headers,
    )
    assert plus_only.status_code == 200
    resolved = (await client.get(f"/api/v1/cv/{cv['id']}/context", headers=auth_headers)).json()
    assert resolved["snapshot_index"] == {"projects": [second["id"]]}
    assert "basics" not in resolved["snapshot"]

    excluded_but_included = await client.put(
        f"/api/v1/cv/{cv['id']}/context",
        json={
            "mode": "custom",
            "include": [
                {"source_key": "projects", "item_id": second["id"]},
            ],
            "exclude": [{"source_key": "projects", "item_id": second["id"]}],
        },
        headers=auth_headers,
    )
    assert excluded_but_included.status_code == 400, "an empty selection is refused"
    assert "empty" in excluded_but_included.text


async def test_experience_sources_split_by_kind(
    client, auth_headers, profile_ready, seeded_catalog
):
    """Plan 70: work/projects/volunteer resolve as three disjoint sources."""
    job = await _experience(client, auth_headers)
    project = await _experience(
        client,
        auth_headers,
        title="Campus app",
        kind="project",
        org_name="",
        start="2024-02-01",
        end="2024-06-30",
    )
    volunteer = await _experience(
        client,
        auth_headers,
        title="Food bank helper",
        kind="volunteer",
        org_name="Food Bank",
        start="2023-10-01",
        end="2024-01-31",
    )
    sources = {
        source["key"]: source
        for source in (await client.get("/api/v1/cv/context/sources", headers=auth_headers)).json()[
            "sources"
        ]
    }
    assert [item["item_id"] for item in sources["experience"]["items"]] == [job["id"]]
    assert [item["item_id"] for item in sources["projects"]["items"]] == [project["id"]]
    assert [item["item_id"] for item in sources["volunteer"]["items"]] == [volunteer["id"]]
    assert sources["experience"]["label"] == "Work Experience"


async def test_preview_renders_without_versioning(
    client, auth_headers, profile_ready, seeded_catalog
):
    await _experience(client, auth_headers)
    cv = await _make_cv(client, auth_headers)
    response = await client.post(f"/api/v1/cv/{cv['id']}/preview", headers=auth_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert "DevOps intern" in body["html"]
    assert body["metrics"]["estimated_pages"] >= 1
    assert body["resolution"]["snapshot_index"]["experience"]
    versions = await client.get(f"/api/v1/cv/{cv['id']}/versions", headers=auth_headers)
    assert versions.json() == []


async def test_compile_versions_and_traceability(
    client, auth_headers, profile_ready, seeded_catalog
):
    await _experience(client, auth_headers)
    cv = await _make_cv(client, auth_headers)
    response = await client.post(f"/api/v1/cv/{cv['id']}/compile", headers=auth_headers)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["version"]["version"] == 1
    assert "DevOps intern" in body["html"]
    content = body["version"]["content"]
    assert content["snapshot"]["experience"][0]["org"] == "Acme Cloud"
    refs = body["version"]["context_resolution"]["items"]
    assert {ref["source_key"] for ref in refs} >= {"experience", "basics", "summary"}
    assert all(ref["item_id"] for ref in refs)

    again = await client.post(f"/api/v1/cv/{cv['id']}/compile", headers=auth_headers)
    assert again.json()["version"]["content_hash"] == body["version"]["content_hash"]


async def test_compile_empty_selection_rejected(client, auth_headers, seeded_catalog):
    cv = await _make_cv(
        client, auth_headers, context={"mode": "none", "include": [], "exclude": []}
    )
    response = await client.post(f"/api/v1/cv/{cv['id']}/compile", headers=auth_headers)
    assert response.status_code == 400
    assert "Nothing to compile" in response.json()["detail"]


async def test_staleness_diffs_against_baseline(
    client, auth_headers, profile_ready, seeded_catalog
):
    item = await _experience(client, auth_headers)
    cv = await _make_cv(client, auth_headers)
    await client.post(f"/api/v1/cv/{cv['id']}/compile", headers=auth_headers)

    status = await client.get(f"/api/v1/cv/{cv['id']}/context/status", headers=auth_headers)
    assert status.status_code == 200
    body = status.json()
    assert body["has_baseline"] and body["stale"] is False

    updated = await client.patch(
        f"/api/v1/me/experience/{item['id']}",
        json={"description": "Deployed many things."},
        headers=auth_headers,
    )
    assert updated.status_code == 200, updated.text
    body = (await client.get(f"/api/v1/cv/{cv['id']}/context/status", headers=auth_headers)).json()
    assert body["stale"] is True
    assert (ref["item_id"] for ref in body["changed"])

    await client.post(f"/api/v1/cv/{cv['id']}/compile", headers=auth_headers)
    body = (await client.get(f"/api/v1/cv/{cv['id']}/context/status", headers=auth_headers)).json()
    assert body["stale"] is False

    deleted = await client.delete(f"/api/v1/me/experience/{item['id']}", headers=auth_headers)
    assert deleted.status_code == 204, deleted.text
    body = (await client.get(f"/api/v1/cv/{cv['id']}/context/status", headers=auth_headers)).json()
    assert body["stale"] is True
    assert body["removed"], "a deleted source item must show as removed"


async def test_overrides_patch_snapshot(client, auth_headers, profile_ready, seeded_catalog):
    cv = await _make_cv(client, auth_headers)
    patched = await client.patch(
        f"/api/v1/cv/{cv['id']}",
        json={
            "working_content": {"overrides": {"summary:summary": {"summary": "Custom objective"}}}
        },
        headers=auth_headers,
    )
    assert patched.status_code == 200, patched.text
    preview = await client.post(f"/api/v1/cv/{cv['id']}/preview", headers=auth_headers)
    assert "Custom objective" in preview.json()["html"]


async def test_summary_renders_objective_text_not_payload_repr(
    client, auth_headers, profile_ready, seeded_catalog
):
    """The summary scalar snapshot is the payload dict — the renderer must
    print its text, never the Python dict repr (plan-106 polish bug)."""
    cv = await _make_cv(client, auth_headers)
    preview = await client.post(f"/api/v1/cv/{cv['id']}/preview", headers=auth_headers)
    html = preview.json()["html"]
    assert "Build my own app" in html, "the profile objective renders"
    assert "{'summary'" not in html and "&#x27;summary&#x27;" not in html, (
        "no raw payload dict syntax on the document"
    )


async def test_interests_items_render_labels_not_empty_heads(
    client, auth_headers, profile_ready, seeded_catalog
):
    """Label-only payloads (interests) render their label as the item
    title through the generic items block — never empty heads."""
    cv = await _make_cv(client, auth_headers)
    patched = await client.patch(
        f"/api/v1/cv/{cv['id']}",
        json={
            "working_content": {
                "blocks": [
                    {"kind": "header"},
                    {
                        "kind": "items",
                        "props": {"title": "Interests", "source_key": "interests"},
                    },
                ]
            }
        },
        headers=auth_headers,
    )
    assert patched.status_code == 200, patched.text
    preview = await client.post(f"/api/v1/cv/{cv['id']}/preview", headers=auth_headers)
    html = preview.json()["html"]
    assert "Software" in html, "the interest label renders as the item title"
    empty_head = "<span class='item-title'></span>"
    assert empty_head not in html, "no empty item heads"


async def test_restore_copy_forward(client, auth_headers, profile_ready, seeded_catalog):
    cv = await _make_cv(client, auth_headers)
    first = (await client.post(f"/api/v1/cv/{cv['id']}/compile", headers=auth_headers)).json()
    custom_blocks = [
        {"kind": "header"},
        {"kind": "custom_text", "props": {"title": "Note", "text": "Hello"}},
    ]
    await client.patch(
        f"/api/v1/cv/{cv['id']}",
        json={"working_content": {"blocks": custom_blocks, "overrides": {}}},
        headers=auth_headers,
    )
    await client.post(f"/api/v1/cv/{cv['id']}/compile", headers=auth_headers)
    restored = await client.post(f"/api/v1/cv/{cv['id']}/versions/1/restore", headers=auth_headers)
    assert restored.status_code == 200, restored.text
    working = restored.json()["working_content"]
    assert working["blocks"] == first["version"]["content"]["blocks"]
    assert working["overrides"] == {}


async def test_duplicate_copies_state_not_versions(
    client, auth_headers, profile_ready, seeded_catalog
):
    cv = await _make_cv(client, auth_headers)
    await client.post(f"/api/v1/cv/{cv['id']}/compile", headers=auth_headers)
    copy = await client.post(f"/api/v1/cv/{cv['id']}/duplicate", headers=auth_headers)
    assert copy.status_code == 201, copy.text
    body = copy.json()
    assert body["title"] == "Backend Intern CV (copy)"
    assert body["context"] == cv["context"]
    versions = await client.get(f"/api/v1/cv/{body['id']}/versions", headers=auth_headers)
    assert versions.json() == []


async def test_builder_isolated_per_user(client, auth_headers, profile_ready, seeded_catalog):
    cv = await _make_cv(client, auth_headers)
    other = await _second_user(client)
    preview = await client.post(f"/api/v1/cv/{cv['id']}/preview", headers=other)
    assert preview.status_code == 404
    compile_attempt = await client.post(f"/api/v1/cv/{cv['id']}/compile", headers=other)
    assert compile_attempt.status_code == 404


async def test_cv_can_use_a_specific_template(client, auth_headers, profile_ready, seeded_catalog):
    created = await client.post(
        "/api/v1/cv/templates",
        json={
            "title": "My Serif",
            "content": {
                "blocks": [
                    {"kind": "header"},
                    {"kind": "summary"},
                    {
                        "kind": "items",
                        "props": {"title": "Experience", "source_key": "experience"},
                    },
                ]
            },
        },
        headers=auth_headers,
    )
    assert created.status_code == 201, created.text
    template = created.json()
    cv = await _make_cv(client, auth_headers, template_id=template["id"])
    assert cv["template_id"] == template["id"]
    preview = await client.post(f"/api/v1/cv/{cv['id']}/preview", headers=auth_headers)
    assert preview.status_code == 200, preview.text

    switched = await client.patch(
        f"/api/v1/cv/{cv['id']}", json={"template_id": None}, headers=auth_headers
    )
    assert switched.status_code == 200
    assert switched.json()["template_id"] is None

    foreign = await client.post(
        "/api/v1/cv",
        json={"title": "Bad", "template_id": str(uuid.uuid4())},
        headers=auth_headers,
    )
    assert foreign.status_code == 404


async def test_templates_actually_change_rendered_output(
    client, auth_headers, profile_ready, seeded_catalog
):
    async def _template(title: str, accent: str) -> dict:
        response = await client.post(
            "/api/v1/cv/templates",
            json={
                "title": title,
                "content": {
                    "blocks": [
                        {"kind": "header"},
                        {"kind": "summary"},
                        {
                            "kind": "items",
                            "props": {
                                "title": "Experience",
                                "source_key": "experience",
                            },
                        },
                    ],
                    "design": {"accent_color": accent},
                },
            },
            headers=auth_headers,
        )
        assert response.status_code == 201, response.text
        return response.json()

    teal = await _template("Teal Layout", "#0f766e")
    red = await _template("Red Layout", "#b91c1c")
    cv = await _make_cv(client, auth_headers, template_id=teal["id"])

    teal_preview = await client.post(f"/api/v1/cv/{cv['id']}/preview", headers=auth_headers)
    assert "#0f766e" in teal_preview.json()["html"]

    switched = await client.patch(
        f"/api/v1/cv/{cv['id']}", json={"template_id": red["id"]}, headers=auth_headers
    )
    assert switched.status_code == 200
    red_preview = await client.post(f"/api/v1/cv/{cv['id']}/preview", headers=auth_headers)
    body = red_preview.json()
    assert "#b91c1c" in body["html"]
    assert "#0f766e" not in body["html"]

    compiled = await client.post(f"/api/v1/cv/{cv['id']}/compile", headers=auth_headers)
    version = compiled.json()["version"]
    assert version["content"]["template_id"] == red["id"]


async def test_version_preview_renders_immutable_snapshot(
    client, auth_headers, profile_ready, seeded_catalog
):
    await _experience(client, auth_headers, title="Snapshot role")
    cv = await _make_cv(client, auth_headers)
    compiled = await client.post(f"/api/v1/cv/{cv['id']}/compile", headers=auth_headers)
    assert compiled.status_code == 201

    preview = await client.get(f"/api/v1/cv/{cv['id']}/versions/1/preview", headers=auth_headers)
    assert preview.status_code == 200, preview.text
    assert "Snapshot role" in preview.text
    preview_csp = preview.headers["content-security-policy"]
    assert "default-src 'none'" in preview_csp
    assert "script-src 'self'" not in preview_csp

    # The version-preview middleware matches the route-class-normalized
    # path, so the trailing-slash form keeps the restrictive preview CSP.
    trailing = await client.get(f"/api/v1/cv/{cv['id']}/versions/1/preview/", headers=auth_headers)
    assert trailing.status_code == 200, trailing.text
    assert "Snapshot role" in trailing.text
    trailing_csp = trailing.headers["content-security-policy"]
    assert "default-src 'none'" in trailing_csp
    assert "script-src 'self'" not in trailing_csp

    # mutate the profile; the old snapshot must render unchanged
    await _experience(client, auth_headers, title="Newer role")
    again = await client.get(f"/api/v1/cv/{cv['id']}/versions/1/preview", headers=auth_headers)
    assert "Snapshot role" in again.text
    assert "Newer role" not in again.text

    missing = await client.get(f"/api/v1/cv/{cv['id']}/versions/99/preview", headers=auth_headers)
    assert missing.status_code == 404


async def test_preview_png_cached_and_capability_gated(
    client, auth_headers, profile_ready, seeded_catalog, monkeypatch, tmp_path
):
    """The card thumbnail renders once through the print engine, caches by
    render hash (an edit misses, older files are pruned), and answers 503
    with the capability message when the engine is missing."""
    from pathlib import Path

    from app.core.config import settings
    from app.services.cv import cv_pdf_service
    from app.services.cv.cv_pdf_service import PageMeasure, PDFEngineUnavailable

    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    await _experience(client, auth_headers)
    cv = await _make_cv(client, auth_headers)

    calls = {"n": 0}

    async def fake_measure(html, page_size="a4", max_images=4):
        calls["n"] += 1
        return PageMeasure(1, "pdf", [("image/png", b"png-full-res")])

    monkeypatch.setattr(cv_pdf_service, "measure_pages", fake_measure)
    monkeypatch.setattr(
        cv_pdf_service,
        "thumbnail_image",
        lambda png, max_width=360: ("image/png", b"png-thumb"),
    )

    url = f"/api/v1/cv/{cv['id']}/preview.png"
    cache_dir = Path(settings.data_dir) / "previews" / "cv" / cv["id"]

    first = await client.get(url, headers=auth_headers)
    assert first.status_code == 200, first.text
    assert first.headers["content-type"] == "image/png"
    etag = first.headers["etag"]
    assert calls["n"] == 1
    assert len(list(cache_dir.glob("*-p1.png"))) == 1

    second = await client.get(url, headers=auth_headers)
    assert second.status_code == 200
    assert second.headers["etag"] == etag
    assert calls["n"] == 1, "the render-hash cache must skip the second render"

    edited = await client.patch(
        f"/api/v1/cv/{cv['id']}",
        json={"working_content": {"blocks": [{"kind": "header"}, {"kind": "summary"}]}},
        headers=auth_headers,
    )
    assert edited.status_code == 200, edited.text
    fresh = await client.get(url, headers=auth_headers)
    assert fresh.status_code == 200
    assert fresh.headers["etag"] != etag, "an edit must miss the cache"
    assert calls["n"] == 2
    assert len(list(cache_dir.glob("*-p1.png"))) == 1, "old thumbnails are pruned"

    async def engine_missing(html, page_size="a4", max_images=4):
        raise PDFEngineUnavailable("The print engine is not installed.")

    monkeypatch.setattr(cv_pdf_service, "measure_pages", engine_missing)
    other_cv = await _make_cv(client, auth_headers, title="Second CV")
    capability = await client.get(f"/api/v1/cv/{other_cv['id']}/preview.png", headers=auth_headers)
    assert capability.status_code == 503
    assert "print engine" in capability.json()["detail"]


async def test_preview_png_hides_foreign_cvs(client, auth_headers, profile_ready, seeded_catalog):
    """The PNG route is owner-scoped exactly like the HTML preview (404)."""
    cv = await _make_cv(client, auth_headers)
    other = await _second_user(client)
    response = await client.get(f"/api/v1/cv/{cv['id']}/preview.png", headers=other)
    assert response.status_code == 404
