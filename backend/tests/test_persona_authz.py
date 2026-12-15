"""Plan 87a T3: persona API authz, IDOR, validation and audit rollback."""

from __future__ import annotations

import base64
import uuid

import pytest
from sqlalchemy import select

from app.ai.personas.flags import set_personas_enabled
from app.models.identity_model import AuditEvent
from app.models.persona_model import AIPersona, AIPersonaVersion
from tests.persona_factory import clean_personas  # noqa: F401 - fixture
from tests.test_chat_sessions import _register

pytestmark = pytest.mark.usefixtures("clean_personas")


async def _enable(db) -> None:
    await set_personas_enabled(db, True)
    await db.commit()


async def _create(client, headers, **overrides):
    payload = {
        "name": "Focus guide",
        "description": "A tight focus on next actions.",
        "prompt_template": "Be concise and practical. Hi {{user.first_name}}.",
        **overrides,
    }
    return await client.post("/api/v1/personas", json=payload, headers=headers)


def _image_bytes(kind: str, payload: bytes = b"") -> bytes:
    import io
    import random

    from PIL import Image

    size = (512, 512) if len(payload) > 1024 else (16, 16)
    if len(payload) > 1024:
        rng = random.Random(len(payload))
        image = Image.frombytes("RGB", size, rng.randbytes(size[0] * size[1] * 3))
    else:
        color = tuple(payload[:3]) if len(payload) >= 3 else (16, 32, 48)
        image = Image.new("RGB", size, color)
    buffer = io.BytesIO()
    if kind == "png":
        image.save(buffer, format="PNG")
    elif kind == "jpeg":
        image.save(buffer, format="JPEG", quality=90)
    else:
        image.save(buffer, format="WEBP", quality=90)
    return buffer.getvalue()


def _data_url(kind: str = "png", payload: bytes = b"\x00" * 16) -> str:
    return f"data:image/{kind};base64,{base64.b64encode(_image_bytes(kind, payload)).decode()}"


async def test_user_scope_is_fixed_and_client_scope_rejected(client, db, auth_headers):
    await _enable(db)
    response = await _create(client, auth_headers, scope="system")
    assert response.status_code == 422

    response = await _create(client, auth_headers)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["scope"] == "user"
    assert body["is_mine"] is True
    assert body["avatar"] is None
    assert body["tags"] == []
    assert body["dropped_tool_keys"] == []


async def test_duplicate_name_is_409(client, db, auth_headers):
    await _enable(db)
    assert (await _create(client, auth_headers, name="Reader")).status_code == 201
    response = await _create(client, auth_headers, name=" reader ")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "duplicate_name"


async def test_foreign_persona_is_hidden_404(client, db, auth_headers):
    await _enable(db)
    other = await _register(client, "persona-other@example.com")
    created = (await _create(client, other, name="Theirs")).json()

    for method in ("get", "patch", "delete"):
        kwargs = {"json": {"name": "stolen"}} if method == "patch" else {}
        response = await getattr(client, method)(
            f"/api/v1/personas/{created['id']}", headers=auth_headers, **kwargs
        )
        assert response.status_code == 404, method

    response = await client.post(
        f"/api/v1/personas/{created['id']}/duplicate", headers=auth_headers
    )
    assert response.status_code == 404


async def test_non_admin_admin_route_is_403(client, db, auth_headers):
    await _enable(db)
    other = await _register(client, "persona-nonadmin@example.com")
    for method, path, payload in (
        ("get", "/api/v1/admin/personas", None),
        (
            "post",
            "/api/v1/admin/personas",
            {"name": "Org", "prompt_template": "Be brief."},
        ),
    ):
        kwargs = {"json": payload} if payload is not None else {}
        response = await getattr(client, method)(path, headers=other, **kwargs)
        assert response.status_code == 403


async def test_admin_cannot_read_a_user_private_persona(client, db, auth_headers):
    await _enable(db)
    created = (await _create(client, auth_headers)).json()
    response = await client.get(f"/api/v1/admin/personas/{created['id']}", headers=auth_headers)
    assert response.status_code == 404


async def test_copyable_false_duplicate_is_403(client, db, auth_headers):
    await _enable(db)
    created = (await _create(client, auth_headers, copyable=False, name="Locked")).json()
    response = await client.post(
        f"/api/v1/personas/{created['id']}/duplicate", headers=auth_headers
    )
    assert response.status_code == 403


async def test_jinja_engine_rejected_for_user_and_admin(client, db, auth_headers):
    await _enable(db)
    for path, headers in (
        ("/api/v1/personas", auth_headers),
        ("/api/v1/admin/personas", auth_headers),
    ):
        response = await client.post(
            path,
            json={
                "name": f"Engine {path}",
                "prompt_template": "Be brief.",
                "template_engine": "jinja_sandboxed",
            },
            headers=headers,
        )
        assert response.status_code == 422, response.text
        assert response.json()["detail"]["code"] == "engine_not_assignable"
    rows = (
        (
            await db.execute(
                select(AIPersonaVersion.template_engine).where(
                    AIPersonaVersion.template_engine != "restricted"
                )
            )
        )
        .scalars()
        .all()
    )
    assert rows == []


async def test_authoring_guard_rejects_unknown_variables_and_caps(client, db, auth_headers):
    await _enable(db)
    cases = [
        ("{{ env.SECRET }}", "unknown_variable"),
        ("x" * (8 * 1024 + 1), "template_too_large"),
        ("{{ now }}" * 101, "too_many_substitutions"),
        ("{% if x %}yes{% endif %}", "unsupported_syntax"),
    ]
    for index, (template, code) in enumerate(cases):
        response = await _create(
            client, auth_headers, name=f"Bad {index}", prompt_template=template
        )
        assert response.status_code == 422, (template, response.text)
        assert response.json()["detail"]["code"] == code


async def test_multibyte_over_8k_rejected(client, db, auth_headers):
    await _enable(db)
    response = await _create(
        client, auth_headers, name="Multibyte", prompt_template="é" * (4 * 1024 + 1)
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "template_too_large"


async def test_user_persona_stores_restricted_engine_and_projection(client, db, auth_headers):
    await _enable(db)
    created = (await _create(client, auth_headers)).json()
    version = (
        (
            await db.execute(
                select(AIPersonaVersion).where(AIPersonaVersion.persona_id == created["id"])
            )
        )
        .scalars()
        .one()
    )
    assert version.template_engine == "restricted"
    assert "user.first_name" in version.variables_schema
    assert "env.SECRET" not in version.variables_schema


async def test_skill_default_pins_a_version_and_rejects_stale_foreign_ids(client, db, auth_headers):
    from tests.persona_factory import make_skill_pack, make_user

    await _enable(db)
    pack = await make_skill_pack(db, key="pin-tips")
    created = await _create(
        client,
        auth_headers,
        name="Pinned skill",
        skill_defaults=[
            {
                "skill_key": "pin-tips",
                "skill_version_id": str(pack.id),
                "activation": "available",
            }
        ],
    )
    assert created.status_code == 201, created.text
    persona_id = created.json()["id"]
    detail = await client.get(f"/api/v1/personas/{persona_id}", headers=auth_headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["skills"][0]["skill_version_id"] == str(pack.id)

    stale = await _create(
        client,
        auth_headers,
        name="Stale skill",
        skill_defaults=[
            {
                "skill_key": "pin-tips",
                "skill_version_id": str(uuid.uuid4()),
                "activation": "available",
            }
        ],
    )
    assert stale.status_code == 422, stale.text
    assert stale.json()["detail"]["code"] == "skill_unavailable"

    other = await make_user(db, email="skill-owner@example.test")
    foreign = await make_skill_pack(db, key="foreign-tips", scope="user", user_id=other.id)
    rejected = await _create(
        client,
        auth_headers,
        name="Foreign skill",
        skill_defaults=[
            {
                "skill_key": "foreign-tips",
                "skill_version_id": str(foreign.id),
                "activation": "available",
            }
        ],
    )
    assert rejected.status_code == 422, rejected.text
    assert rejected.json()["detail"]["code"] == "skill_unavailable"


async def test_admin_mutation_writes_audit_in_same_transaction(client, db, auth_headers):
    await _enable(db)
    response = await client.post(
        "/api/v1/admin/personas",
        json={"name": "Instance guide", "prompt_template": "Be warm."},
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    persona_id = response.json()["id"]
    events = (
        (await db.execute(select(AuditEvent).where(AuditEvent.action == "persona.create")))
        .scalars()
        .all()
    )
    assert events
    assert persona_id in events[-1].resource


async def test_admin_publish_diff_restore_and_locked_default(client, db, auth_headers):
    await _enable(db)
    created = (
        await client.post(
            "/api/v1/admin/personas",
            json={"name": "Lifecycle", "prompt_template": "v1 text"},
            headers=auth_headers,
        )
    ).json()
    persona_id = created["id"]
    patched = await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={"prompt_template": "v2 text", "name": "Lifecycle v2"},
        headers=auth_headers,
    )
    assert patched.status_code == 200, patched.text

    versions = (
        await client.get(f"/api/v1/admin/personas/{persona_id}/versions", headers=auth_headers)
    ).json()
    assert [row["version"] for row in versions] == [1, 2]
    assert versions[1]["published_at"] is None

    diff = (
        await client.get(
            f"/api/v1/admin/personas/{persona_id}/versions/2/diff",
            headers=auth_headers,
        )
    ).json()
    assert "v2 text" in diff["prompt_diff"]
    stale = await client.post(
        f"/api/v1/admin/personas/{persona_id}/publish",
        json={"change_note": "ship", "confirm_diff_hash": "0" * 64},
        headers=auth_headers,
    )
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "diff_changed"

    published = await client.post(
        f"/api/v1/admin/personas/{persona_id}/publish",
        json={"change_note": "ship", "confirm_diff_hash": diff["diff_hash"]},
        headers=auth_headers,
    )
    assert published.status_code == 200, published.text

    restored = await client.post(
        f"/api/v1/admin/personas/{persona_id}/versions/1/restore",
        headers=auth_headers,
    )
    assert restored.status_code == 200
    assert restored.json()["version"] == 3
    assert restored.json()["published_at"] is not None

    default = await client.put(
        "/api/v1/admin/personas/default",
        json={"persona_id": persona_id},
        headers=auth_headers,
    )
    assert default.status_code == 200
    locked = await client.put(
        "/api/v1/admin/personas/default/lock",
        json={"locked": True},
        headers=auth_headers,
    )
    assert locked.status_code == 200 and locked.json()["locked"] is True

    user_default = await client.put(
        "/api/v1/personas/default",
        json={"persona_id": persona_id},
        headers=auth_headers,
    )
    assert user_default.status_code == 409
    assert user_default.json()["detail"]["code"] == "default_locked"


async def test_user_detail_children_preview_and_default(client, db, auth_headers):
    from tests.persona_factory import make_skill_pack

    await _enable(db)
    await make_skill_pack(db, key="authz-tips")
    created = await _create(
        client,
        auth_headers,
        name="Editable",
        prompt_template="Hi {{user.first_name}}.",
        tool_rules=[{"tool_key": "search_jobs", "mode": "allow"}],
        skill_defaults=[{"skill_key": "authz-tips", "activation": "available"}],
        locales=[{"locale": "de", "name": "Bearbeitbar"}],
    )
    assert created.status_code == 201, created.text
    persona_id = created.json()["id"]

    detail = await client.get(f"/api/v1/personas/{persona_id}", headers=auth_headers)
    assert detail.status_code == 200
    assert detail.json()["tools"][0]["tool_key"] == "search_jobs"
    assert detail.json()["skills"][0]["skill_key"] == "authz-tips"
    assert detail.json()["locales"][0]["locale"] == "de"

    tools = await client.put(
        f"/api/v1/personas/{persona_id}/tools",
        json=[{"tool_key": "search_jobs", "mode": "deny"}],
        headers=auth_headers,
    )
    assert tools.status_code == 200 and tools.json()[0]["mode"] == "deny"

    locales = await client.put(
        f"/api/v1/personas/{persona_id}/locales",
        json=[{"locale": "el", "name": "Επεξεργάσιμο"}],
        headers=auth_headers,
    )
    assert locales.status_code == 200 and locales.json()[0]["locale"] == "el"

    preview = await client.post(
        f"/api/v1/personas/{persona_id}/preview",
        json={"sample": {"user.first_name": "Ada"}},
        headers=auth_headers,
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["rendered_persona_layer"] == "Hi Ada."
    assert preview.json()["unknown_variables"] == []

    default = await client.put(
        "/api/v1/personas/default",
        json={"persona_id": persona_id},
        headers=auth_headers,
    )
    assert default.status_code == 200
    defaults = await client.get("/api/v1/personas/default", headers=auth_headers)
    assert defaults.status_code == 200
    assert defaults.json()["persona_id"] == persona_id


async def test_non_admin_detail_hides_system_draft_versions(client, db, auth_headers):
    await _enable(db)
    created = (
        await client.post(
            "/api/v1/admin/personas",
            json={"name": "Draft leak", "prompt_template": "v1 text"},
            headers=auth_headers,
        )
    ).json()
    persona_id = created["id"]
    patched = await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={"prompt_template": "v2 draft text"},
        headers=auth_headers,
    )
    assert patched.status_code == 200

    other = await _register(client, "persona-draft-reader@example.com")
    detail = await client.get(f"/api/v1/personas/{persona_id}", headers=other)
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert [row["version"] for row in body["versions"]] == [1]
    assert all(row["prompt_template"] != "v2 draft text" for row in body["versions"])
    assert body["current_version"]["version"] == 1


async def test_invalid_generation_config_is_422(client, db, auth_headers):
    await _enable(db)
    for index, config in enumerate(
        (
            {"temperature": "hot"},
            {"top_p": "wide"},
            {"max_tokens": "many"},
            {"stop": "not-a-list"},
            {"stop": ["ok", 3]},
            {"unknown": 1},
        )
    ):
        response = await _create(
            client,
            auth_headers,
            name=f"Bad config {index}",
            generation_config=config,
        )
        assert response.status_code == 422, (config, response.text)
        assert response.json()["detail"]["code"] == "invalid_generation_config"


async def test_admin_archive_keeps_the_last_published_version(client, db, auth_headers):
    await _enable(db)
    created = (
        await client.post(
            "/api/v1/admin/personas",
            json={"name": "Archive me", "prompt_template": "Keep me."},
            headers=auth_headers,
        )
    ).json()
    archived = await client.post(
        f"/api/v1/admin/personas/{created['id']}/archive", headers=auth_headers
    )
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"
    assert archived.json()["current_version_id"] == created["current_version_id"]
    events = (
        (await db.execute(select(AuditEvent).where(AuditEvent.action == "persona.archive")))
        .scalars()
        .all()
    )
    assert events


async def test_injected_audit_failure_rolls_back_the_mutation(
    client, db, auth_headers, monkeypatch
):
    from app.services import personas as persona_service

    await _enable(db)

    async def broken(*args, **kwargs):
        raise RuntimeError("audit lane down")

    monkeypatch.setattr(persona_service.admin_audit, "emit", broken)
    with pytest.raises(RuntimeError):
        await client.post(
            "/api/v1/admin/personas",
            json={"name": "Never saved", "prompt_template": "Be brief."},
            headers=auth_headers,
        )
    assert (
        await db.execute(select(AIPersona).where(AIPersona.name == "Never saved"))
    ).scalars().first() is None


async def test_admin_preview_renders_an_unpublished_draft_without_persisting(
    client, db, auth_headers
):
    await _enable(db)
    created = (
        await client.post(
            "/api/v1/admin/personas",
            json={"name": "Preview draft", "prompt_template": "Published says hi."},
            headers=auth_headers,
        )
    ).json()
    persona_id = created["id"]
    patched = await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={"prompt_template": "Draft says hi to {{user.first_name}}."},
        headers=auth_headers,
    )
    assert patched.status_code == 200, patched.text

    response = await client.post(
        f"/api/v1/admin/personas/{persona_id}/preview",
        json={"version": 2, "sample": {"user.first_name": "Ada"}},
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["rendered_persona_layer"] == "Draft says hi to Ada."
    assert body["token_estimate"] >= 1
    assert body["unknown_variables"] == []
    assert body["fallback"] is False

    versions = (
        await client.get(f"/api/v1/admin/personas/{persona_id}/versions", headers=auth_headers)
    ).json()
    assert [row["version"] for row in versions] == [1, 2]


async def test_admin_preview_is_admin_gated_and_hides_foreign_rows(client, db, auth_headers):
    await _enable(db)
    other = await _register(client, "preview-other@example.com")
    user_persona = (await _create(client, auth_headers, name="Private preview")).json()

    # Non-admin caller never reaches the route, even for a row it owns.
    forbidden = await client.post(
        f"/api/v1/admin/personas/{user_persona['id']}/preview",
        json={"version": 1},
        headers=other,
    )
    assert forbidden.status_code == 403

    # The admin surface only sees system rows: a user-scope persona is a 404.
    hidden = await client.post(
        f"/api/v1/admin/personas/{user_persona['id']}/preview",
        json={"version": 1},
        headers=auth_headers,
    )
    assert hidden.status_code == 404

    missing = await client.post(
        f"/api/v1/admin/personas/{uuid.uuid4()}/preview",
        json={"version": 1},
        headers=auth_headers,
    )
    assert missing.status_code == 404


async def test_admin_preview_rejects_invalid_version_and_malicious_templates(
    client, db, auth_headers
):
    await _enable(db)
    created = (
        await client.post(
            "/api/v1/admin/personas",
            json={"name": "Preview guard", "prompt_template": "Safe."},
            headers=auth_headers,
        )
    ).json()
    persona_id = created["id"]

    no_version = await client.post(
        f"/api/v1/admin/personas/{persona_id}/preview",
        json={"version": 99},
        headers=auth_headers,
    )
    assert no_version.status_code == 404

    for template, code in (
        ("Hi {{ env.SECRET }}", "unknown_variable"),
        ("{% if x %}yes{% endif %}", "unsupported_syntax"),
        ("x" * (8 * 1024 + 1), "template_too_large"),
    ):
        response = await client.post(
            f"/api/v1/admin/personas/{persona_id}/preview",
            json={"prompt_template": template},
            headers=auth_headers,
        )
        assert response.status_code == 422, (template, response.text)
        assert response.json()["detail"]["code"] == code


async def test_admin_preview_never_writes_prompt_text_to_audit_or_logs(
    client, db, auth_headers, caplog
):
    import logging

    await _enable(db)
    marker = "SENSITIVE-PREVIEW-MARKER"
    created = (
        await client.post(
            "/api/v1/admin/personas",
            json={"name": "Preview secrecy", "prompt_template": "Safe."},
            headers=auth_headers,
        )
    ).json()
    persona_id = created["id"]

    with caplog.at_level(logging.DEBUG):
        response = await client.post(
            f"/api/v1/admin/personas/{persona_id}/preview",
            json={"prompt_template": f"Show {marker} and {{user.first_name}}."},
            headers=auth_headers,
        )
    assert response.status_code == 200, response.text
    assert marker in response.json()["rendered_persona_layer"]
    assert marker not in caplog.text

    events = (await db.execute(select(AuditEvent))).scalars().all()
    assert all(marker not in (event.resource or "") for event in events)
    assert not any("preview" in (event.action or "") for event in events)


# ---------------------------------------------------------------- plan 89-1
# Canonical paths and their deprecated aliases must be behaviorally identical:
# same status/body shape, same 401/403/404, same profile-binding exemption.
# Only the deprecation headers may differ (ADR-0084).

DEPRECATION = "@1797033600"
SUNSET = "Wed, 30 Jun 2027 00:00:00 GMT"


def _without_profile(headers: dict) -> dict:
    return {key: value for key, value in headers.items() if key.lower() != "x-profile-id"}


def _assert_alias_headers(response, *, deprecated: bool) -> None:
    if deprecated:
        assert response.headers["Deprecation"] == DEPRECATION
        assert response.headers["Sunset"] == SUNSET
    else:
        assert "Deprecation" not in response.headers
        assert "Sunset" not in response.headers


async def test_user_list_and_bootstrap_are_identical_on_canonical_and_alias(
    client, db, auth_headers
):
    await _enable(db)
    assert (await _create(client, auth_headers, name="Parity")).status_code == 201

    for canonical, alias in (
        ("/api/v1/personas", "/api/v1/ai/personas"),
        ("/api/v1/personas/bootstrap", "/api/v1/ai/personas/bootstrap"),
    ):
        canonical_response = await client.get(canonical, headers=auth_headers)
        alias_response = await client.get(alias, headers=auth_headers)
        assert canonical_response.status_code == alias_response.status_code == 200
        assert canonical_response.json() == alias_response.json()
        _assert_alias_headers(canonical_response, deprecated=False)
        _assert_alias_headers(alias_response, deprecated=True)


async def test_admin_list_is_identical_on_canonical_and_alias(client, db, auth_headers):
    await _enable(db)
    canonical_response = await client.get("/api/v1/admin/personas", headers=auth_headers)
    alias_response = await client.get("/api/v1/ai/admin/personas", headers=auth_headers)
    assert canonical_response.status_code == alias_response.status_code == 200
    assert canonical_response.json() == alias_response.json()
    _assert_alias_headers(canonical_response, deprecated=False)
    _assert_alias_headers(alias_response, deprecated=True)


async def test_anonymous_is_401_on_canonical_and_alias(client):
    for path in (
        "/api/v1/personas",
        "/api/v1/ai/personas",
        "/api/v1/admin/personas",
        "/api/v1/ai/admin/personas",
    ):
        response = await client.get(path)
        assert response.status_code == 401, (path, response.status_code)


async def test_non_admin_is_403_on_both_admin_paths(client, db, auth_headers):
    await _enable(db)
    other = await _register(client, "parity-nonadmin@example.com")
    for path in ("/api/v1/admin/personas", "/api/v1/ai/admin/personas"):
        response = await client.get(path, headers=other)
        assert response.status_code == 403, path


async def test_foreign_persona_is_hidden_404_on_canonical_and_alias(client, db, auth_headers):
    await _enable(db)
    other = await _register(client, "parity-other@example.com")
    created = (await _create(client, other, name="Theirs")).json()
    for path in (
        f"/api/v1/personas/{created['id']}",
        f"/api/v1/ai/personas/{created['id']}",
    ):
        response = await client.get(path, headers=auth_headers)
        assert response.status_code == 404, path

    # The admin surface hides user-scope rows on both paths too.
    for path in (
        f"/api/v1/admin/personas/{created['id']}",
        f"/api/v1/ai/admin/personas/{created['id']}",
    ):
        response = await client.get(path, headers=auth_headers)
        assert response.status_code == 404, path


async def test_admin_alias_without_profile_header_matches_canonical(client, db, auth_headers):
    await _enable(db)
    headers = _without_profile(auth_headers)
    canonical_response = await client.get("/api/v1/admin/personas", headers=headers)
    alias_response = await client.get("/api/v1/ai/admin/personas", headers=headers)
    assert canonical_response.status_code == 200, canonical_response.text
    assert canonical_response.status_code == alias_response.status_code
    assert canonical_response.json() == alias_response.json()


async def test_persona_media_create_read_list_bootstrap_and_normalization(client, db, auth_headers):
    await _enable(db)
    avatar = _data_url("png")
    tag_logo = _data_url("webp")
    created = await _create(
        client,
        auth_headers,
        name="Media guide",
        avatar={"data_url": avatar},
        tags=[
            {"label": " Focus ", "icon": "  star  "},
            {"label": "Coach", "icon": "   ", "image_url": tag_logo},
            {"label": "Empty", "image_url": "   "},
        ],
    )
    assert created.status_code == 201, created.text
    body = created.json()
    avatar_norm = body["avatar"]["data_url"]
    tag_logo_norm = body["tags"][1]["image_url"]
    assert avatar_norm.startswith("data:image/png;base64,")
    assert tag_logo_norm.startswith("data:image/webp;base64,")
    expected_tags = [
        {"label": "Focus", "icon": "star", "image_url": None},
        {"label": "Coach", "icon": None, "image_url": tag_logo_norm},
        {"label": "Empty", "icon": None, "image_url": None},
    ]
    assert body["avatar"] == {"data_url": avatar_norm}
    assert body["tags"] == expected_tags
    persona_id = body["id"]

    detail = await client.get(f"/api/v1/personas/{persona_id}", headers=auth_headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["avatar"] == {"data_url": avatar_norm}
    assert detail.json()["tags"] == expected_tags

    listed = (await client.get("/api/v1/personas", headers=auth_headers)).json()
    row = next(item for item in listed if item["id"] == persona_id)
    assert row["avatar"] == {"data_url": avatar_norm}
    assert row["tags"] == expected_tags

    boot = (await client.get("/api/v1/personas/bootstrap", headers=auth_headers)).json()
    boot_row = next(item for item in boot["personas"] if item["id"] == persona_id)
    assert boot_row["avatar"] == {"data_url": avatar_norm}
    assert boot_row["tags"] == expected_tags


async def test_persona_media_update_clear_replace_and_duplicate(client, db, auth_headers):
    await _enable(db)
    avatar_one = _data_url("png")
    avatar_two = _data_url("jpeg")
    created = (
        await _create(
            client,
            auth_headers,
            name="Editable media",
            avatar={"data_url": avatar_one},
            tags=[{"label": "One"}],
        )
    ).json()
    persona_id = created["id"]
    avatar_one_norm = created["avatar"]["data_url"]

    omitted = await client.patch(
        f"/api/v1/personas/{persona_id}",
        json={"description": "Changed"},
        headers=auth_headers,
    )
    assert omitted.status_code == 200, omitted.text
    assert omitted.json()["avatar"] == {"data_url": avatar_one_norm}
    assert omitted.json()["tags"] == [{"label": "One", "icon": None, "image_url": None}]

    replaced = await client.patch(
        f"/api/v1/personas/{persona_id}",
        json={
            "avatar": {"data_url": avatar_two},
            "tags": [{"label": "Two", "icon": "bolt"}, {"label": "Three"}],
        },
        headers=auth_headers,
    )
    assert replaced.status_code == 200, replaced.text
    avatar_two_norm = replaced.json()["avatar"]["data_url"]
    new_tags = [
        {"label": "Two", "icon": "bolt", "image_url": None},
        {"label": "Three", "icon": None, "image_url": None},
    ]
    assert avatar_two_norm.startswith("data:image/jpeg;base64,")
    assert replaced.json()["tags"] == new_tags

    copied = await client.post(f"/api/v1/personas/{persona_id}/duplicate", headers=auth_headers)
    assert copied.status_code == 201, copied.text
    copied_body = copied.json()
    assert copied_body["id"] != persona_id
    assert copied_body["avatar"] == {"data_url": avatar_two_norm}
    assert copied_body["tags"] == new_tags

    untouched = await client.patch(
        f"/api/v1/personas/{persona_id}",
        json={"icon": "compass"},
        headers=auth_headers,
    )
    assert untouched.status_code == 200, untouched.text
    assert untouched.json()["avatar"] == {"data_url": avatar_two_norm}
    assert untouched.json()["tags"] == new_tags

    cleared = await client.patch(
        f"/api/v1/personas/{persona_id}",
        json={"avatar": None},
        headers=auth_headers,
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["avatar"] is None
    assert cleared.json()["tags"] == new_tags


async def test_persona_media_validation_is_422(client, db, auth_headers):
    await _enable(db)
    png = _data_url("png")
    jpeg = _data_url("jpeg")
    huge_avatar = _data_url("png", b"\x00" * (96 * 1024))
    huge_tag = _data_url("png", b"\x00" * (32 * 1024))
    cases = [
        (
            {"avatar": {"data_url": f"data:image/gif;base64,{png.split(',', 1)[1]}"}},
            "invalid_avatar",
        ),
        ({"avatar": {"data_url": "data:image/png;base64,A"}}, "invalid_avatar"),
        ({"avatar": {"data_url": huge_avatar}}, "invalid_avatar"),
        (
            {"avatar": {"data_url": f"data:image/png;base64,{jpeg.split(',', 1)[1]}"}},
            "invalid_avatar",
        ),
        ({"tags": [{"label": "   "}]}, "invalid_tags"),
        ({"tags": [{"label": "x" * 33}]}, "invalid_tags"),
        ({"tags": [{"label": "Focus"}, {"label": " focus "}]}, "duplicate_tag"),
        ({"tags": [{"label": f"Tag {index}"} for index in range(9)]}, "invalid_tags"),
        ({"tags": [{"label": "Focus", "icon": "x" * 17}]}, "invalid_tags"),
        (
            {
                "tags": [
                    {
                        "label": "Focus",
                        "image_url": f"data:image/gif;base64,{png.split(',', 1)[1]}",
                    }
                ]
            },
            "invalid_tags",
        ),
        (
            {"tags": [{"label": "Focus", "image_url": "data:image/png;base64,A"}]},
            "invalid_tags",
        ),
        ({"tags": [{"label": "Focus", "image_url": huge_tag}]}, "invalid_tags"),
        (
            {
                "tags": [
                    {
                        "label": "Focus",
                        "image_url": f"data:image/png;base64,{jpeg.split(',', 1)[1]}",
                    }
                ]
            },
            "invalid_tags",
        ),
    ]
    for index, (payload, code) in enumerate(cases):
        response = await _create(client, auth_headers, name=f"Invalid media {index}", **payload)
        assert response.status_code == 422, (payload, response.text)
        assert response.json()["detail"]["code"] == code, (payload, response.text)


async def test_admin_persona_media_roundtrip(client, db, auth_headers):
    await _enable(db)
    avatar = _data_url("webp")
    created_response = await client.post(
        "/api/v1/admin/personas",
        json={
            "name": "Admin media",
            "prompt_template": "Be warm.",
            "avatar": {"data_url": avatar},
            "tags": [{"label": "Ops", "icon": "star"}],
        },
        headers=auth_headers,
    )
    assert created_response.status_code == 201, created_response.text
    created = created_response.json()
    persona_id = created["id"]
    avatar_norm = created["avatar"]["data_url"]
    assert avatar_norm.startswith("data:image/webp;base64,")
    assert created["tags"] == [{"label": "Ops", "icon": "star", "image_url": None}]

    patched = await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={"avatar": None, "tags": [{"label": "Ops2"}]},
        headers=auth_headers,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["avatar"] is None
    assert patched.json()["tags"] == [{"label": "Ops2", "icon": None, "image_url": None}]

    detail = await client.get(f"/api/v1/admin/personas/{persona_id}", headers=auth_headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["avatar"] is None
    assert detail.json()["tags"] == [{"label": "Ops2", "icon": None, "image_url": None}]

    listed = (await client.get("/api/v1/admin/personas", headers=auth_headers)).json()
    row = next(item for item in listed if item["id"] == persona_id)
    assert row["avatar"] is None
    assert row["tags"] == [{"label": "Ops2", "icon": None, "image_url": None}]


async def test_canonical_and_alias_defaults_match(client, db, auth_headers):
    await _enable(db)
    created = (await _create(client, auth_headers, name="Default parity")).json()
    persona_id = created["id"]

    canonical_set = await client.put(
        "/api/v1/personas/default", json={"persona_id": persona_id}, headers=auth_headers
    )
    alias_set = await client.put(
        "/api/v1/ai/personas/default", json={"persona_id": persona_id}, headers=auth_headers
    )
    assert canonical_set.status_code == alias_set.status_code == 200
    assert canonical_set.json() == alias_set.json()
    _assert_alias_headers(alias_set, deprecated=True)

    canonical_get = await client.get("/api/v1/personas/default", headers=auth_headers)
    alias_get = await client.get("/api/v1/ai/personas/default", headers=auth_headers)
    assert canonical_get.status_code == alias_get.status_code == 200
    assert canonical_get.json() == alias_get.json()
    _assert_alias_headers(alias_get, deprecated=True)

    # The old noun aliases keep the same handler/dependencies.
    legacy_get = await client.get("/api/v1/persona-defaults", headers=auth_headers)
    legacy_alias_get = await client.get("/api/v1/ai/persona-defaults", headers=auth_headers)
    assert legacy_get.status_code == legacy_alias_get.status_code == 200
    assert legacy_get.json() == legacy_alias_get.json() == canonical_get.json()
    _assert_alias_headers(legacy_get, deprecated=True)
    _assert_alias_headers(legacy_alias_get, deprecated=True)

    # Admin defaults and lock, canonical + alias.
    system = (
        await client.post(
            "/api/v1/admin/personas",
            json={"name": "System parity", "prompt_template": "Be brief."},
            headers=auth_headers,
        )
    ).json()
    canonical_admin_set = await client.put(
        "/api/v1/admin/personas/default",
        json={"persona_id": system["id"]},
        headers=auth_headers,
    )
    alias_admin_set = await client.put(
        "/api/v1/ai/admin/personas/default",
        json={"persona_id": system["id"]},
        headers=auth_headers,
    )
    assert canonical_admin_set.status_code == alias_admin_set.status_code == 200
    assert canonical_admin_set.json() == alias_admin_set.json()
    _assert_alias_headers(alias_admin_set, deprecated=True)

    canonical_lock = await client.put(
        "/api/v1/admin/personas/default/lock", json={"locked": True}, headers=auth_headers
    )
    alias_lock = await client.put(
        "/api/v1/ai/admin/personas/default/lock", json={"locked": True}, headers=auth_headers
    )
    assert canonical_lock.status_code == alias_lock.status_code == 200
    assert canonical_lock.json() == alias_lock.json()
    _assert_alias_headers(alias_lock, deprecated=True)

    legacy_admin = await client.get("/api/v1/admin/persona-defaults", headers=auth_headers)
    legacy_admin_alias = await client.get("/api/v1/ai/admin/persona-defaults", headers=auth_headers)
    assert legacy_admin.status_code == legacy_admin_alias.status_code == 200
    assert legacy_admin.json() == legacy_admin_alias.json()
    _assert_alias_headers(legacy_admin, deprecated=True)
    _assert_alias_headers(legacy_admin_alias, deprecated=True)
