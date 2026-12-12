"""Plan 87a T3: persona API authz, IDOR, validation and audit rollback."""

from __future__ import annotations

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
    return await client.post("/api/v1/ai/personas", json=payload, headers=headers)


async def test_user_scope_is_fixed_and_client_scope_rejected(client, db, auth_headers):
    await _enable(db)
    response = await _create(client, auth_headers, scope="system")
    assert response.status_code == 422

    response = await _create(client, auth_headers)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["scope"] == "user"
    assert body["is_mine"] is True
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
            f"/api/v1/ai/personas/{created['id']}", headers=auth_headers, **kwargs
        )
        assert response.status_code == 404, method

    response = await client.post(
        f"/api/v1/ai/personas/{created['id']}/duplicate", headers=auth_headers
    )
    assert response.status_code == 404


async def test_non_admin_admin_route_is_403(client, db, auth_headers):
    await _enable(db)
    other = await _register(client, "persona-nonadmin@example.com")
    for method, path, payload in (
        ("get", "/api/v1/ai/admin/personas", None),
        (
            "post",
            "/api/v1/ai/admin/personas",
            {"name": "Org", "prompt_template": "Be brief."},
        ),
    ):
        kwargs = {"json": payload} if payload is not None else {}
        response = await getattr(client, method)(path, headers=other, **kwargs)
        assert response.status_code == 403


async def test_admin_cannot_read_a_user_private_persona(client, db, auth_headers):
    await _enable(db)
    created = (await _create(client, auth_headers)).json()
    response = await client.get(f"/api/v1/ai/admin/personas/{created['id']}", headers=auth_headers)
    assert response.status_code == 404


async def test_copyable_false_duplicate_is_403(client, db, auth_headers):
    await _enable(db)
    created = (await _create(client, auth_headers, copyable=False, name="Locked")).json()
    response = await client.post(
        f"/api/v1/ai/personas/{created['id']}/duplicate", headers=auth_headers
    )
    assert response.status_code == 403


async def test_jinja_engine_rejected_for_user_and_admin(client, db, auth_headers):
    await _enable(db)
    for path, headers in (
        ("/api/v1/ai/personas", auth_headers),
        ("/api/v1/ai/admin/personas", auth_headers),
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
    detail = await client.get(f"/api/v1/ai/personas/{persona_id}", headers=auth_headers)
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
        "/api/v1/ai/admin/personas",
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
            "/api/v1/ai/admin/personas",
            json={"name": "Lifecycle", "prompt_template": "v1 text"},
            headers=auth_headers,
        )
    ).json()
    persona_id = created["id"]
    patched = await client.patch(
        f"/api/v1/ai/admin/personas/{persona_id}",
        json={"prompt_template": "v2 text", "name": "Lifecycle v2"},
        headers=auth_headers,
    )
    assert patched.status_code == 200, patched.text

    versions = (
        await client.get(f"/api/v1/ai/admin/personas/{persona_id}/versions", headers=auth_headers)
    ).json()
    assert [row["version"] for row in versions] == [1, 2]
    assert versions[1]["published_at"] is None

    diff = (
        await client.get(
            f"/api/v1/ai/admin/personas/{persona_id}/versions/2/diff",
            headers=auth_headers,
        )
    ).json()
    assert "v2 text" in diff["prompt_diff"]
    stale = await client.post(
        f"/api/v1/ai/admin/personas/{persona_id}/publish",
        json={"change_note": "ship", "confirm_diff_hash": "0" * 64},
        headers=auth_headers,
    )
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "diff_changed"

    published = await client.post(
        f"/api/v1/ai/admin/personas/{persona_id}/publish",
        json={"change_note": "ship", "confirm_diff_hash": diff["diff_hash"]},
        headers=auth_headers,
    )
    assert published.status_code == 200, published.text

    restored = await client.post(
        f"/api/v1/ai/admin/personas/{persona_id}/versions/1/restore",
        headers=auth_headers,
    )
    assert restored.status_code == 200
    assert restored.json()["version"] == 3
    assert restored.json()["published_at"] is None

    default = await client.put(
        "/api/v1/ai/admin/persona-defaults",
        json={"persona_id": persona_id},
        headers=auth_headers,
    )
    assert default.status_code == 200
    locked = await client.put(
        "/api/v1/ai/admin/persona-defaults/lock",
        json={"locked": True},
        headers=auth_headers,
    )
    assert locked.status_code == 200 and locked.json()["locked"] is True

    user_default = await client.put(
        "/api/v1/ai/persona-defaults",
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

    detail = await client.get(f"/api/v1/ai/personas/{persona_id}", headers=auth_headers)
    assert detail.status_code == 200
    assert detail.json()["tools"][0]["tool_key"] == "search_jobs"
    assert detail.json()["skills"][0]["skill_key"] == "authz-tips"
    assert detail.json()["locales"][0]["locale"] == "de"

    tools = await client.put(
        f"/api/v1/ai/personas/{persona_id}/tools",
        json=[{"tool_key": "search_jobs", "mode": "deny"}],
        headers=auth_headers,
    )
    assert tools.status_code == 200 and tools.json()[0]["mode"] == "deny"

    locales = await client.put(
        f"/api/v1/ai/personas/{persona_id}/locales",
        json=[{"locale": "el", "name": "Επεξεργάσιμο"}],
        headers=auth_headers,
    )
    assert locales.status_code == 200 and locales.json()[0]["locale"] == "el"

    preview = await client.post(
        f"/api/v1/ai/personas/{persona_id}/preview",
        json={"sample": {"user.first_name": "Ada"}},
        headers=auth_headers,
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["rendered_persona_layer"] == "Hi Ada."
    assert preview.json()["unknown_variables"] == []

    default = await client.put(
        "/api/v1/ai/persona-defaults",
        json={"persona_id": persona_id},
        headers=auth_headers,
    )
    assert default.status_code == 200
    defaults = await client.get("/api/v1/ai/persona-defaults", headers=auth_headers)
    assert defaults.status_code == 200
    assert defaults.json()["persona_id"] == persona_id


async def test_non_admin_detail_hides_system_draft_versions(client, db, auth_headers):
    await _enable(db)
    created = (
        await client.post(
            "/api/v1/ai/admin/personas",
            json={"name": "Draft leak", "prompt_template": "v1 text"},
            headers=auth_headers,
        )
    ).json()
    persona_id = created["id"]
    patched = await client.patch(
        f"/api/v1/ai/admin/personas/{persona_id}",
        json={"prompt_template": "v2 draft text"},
        headers=auth_headers,
    )
    assert patched.status_code == 200

    other = await _register(client, "persona-draft-reader@example.com")
    detail = await client.get(f"/api/v1/ai/personas/{persona_id}", headers=other)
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
            "/api/v1/ai/admin/personas",
            json={"name": "Archive me", "prompt_template": "Keep me."},
            headers=auth_headers,
        )
    ).json()
    archived = await client.post(
        f"/api/v1/ai/admin/personas/{created['id']}/archive", headers=auth_headers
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
            "/api/v1/ai/admin/personas",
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
            "/api/v1/ai/admin/personas",
            json={"name": "Preview draft", "prompt_template": "Published says hi."},
            headers=auth_headers,
        )
    ).json()
    persona_id = created["id"]
    patched = await client.patch(
        f"/api/v1/ai/admin/personas/{persona_id}",
        json={"prompt_template": "Draft says hi to {{user.first_name}}."},
        headers=auth_headers,
    )
    assert patched.status_code == 200, patched.text

    response = await client.post(
        f"/api/v1/ai/admin/personas/{persona_id}/preview",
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
        await client.get(f"/api/v1/ai/admin/personas/{persona_id}/versions", headers=auth_headers)
    ).json()
    assert [row["version"] for row in versions] == [1, 2]


async def test_admin_preview_is_admin_gated_and_hides_foreign_rows(client, db, auth_headers):
    await _enable(db)
    other = await _register(client, "preview-other@example.com")
    user_persona = (await _create(client, auth_headers, name="Private preview")).json()

    # Non-admin caller never reaches the route, even for a row it owns.
    forbidden = await client.post(
        f"/api/v1/ai/admin/personas/{user_persona['id']}/preview",
        json={"version": 1},
        headers=other,
    )
    assert forbidden.status_code == 403

    # The admin surface only sees system rows: a user-scope persona is a 404.
    hidden = await client.post(
        f"/api/v1/ai/admin/personas/{user_persona['id']}/preview",
        json={"version": 1},
        headers=auth_headers,
    )
    assert hidden.status_code == 404

    missing = await client.post(
        f"/api/v1/ai/admin/personas/{uuid.uuid4()}/preview",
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
            "/api/v1/ai/admin/personas",
            json={"name": "Preview guard", "prompt_template": "Safe."},
            headers=auth_headers,
        )
    ).json()
    persona_id = created["id"]

    no_version = await client.post(
        f"/api/v1/ai/admin/personas/{persona_id}/preview",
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
            f"/api/v1/ai/admin/personas/{persona_id}/preview",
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
            "/api/v1/ai/admin/personas",
            json={"name": "Preview secrecy", "prompt_template": "Safe."},
            headers=auth_headers,
        )
    ).json()
    persona_id = created["id"]

    with caplog.at_level(logging.DEBUG):
        response = await client.post(
            f"/api/v1/ai/admin/personas/{persona_id}/preview",
            json={"prompt_template": f"Show {marker} and {{user.first_name}}."},
            headers=auth_headers,
        )
    assert response.status_code == 200, response.text
    assert marker in response.json()["rendered_persona_layer"]
    assert marker not in caplog.text

    events = (await db.execute(select(AuditEvent))).scalars().all()
    assert all(marker not in (event.resource or "") for event in events)
    assert not any("preview" in (event.action or "") for event in events)
