"""Plan 245 backend regressions: draft/publish, media, limits, defaults, authz."""

from __future__ import annotations

import base64
import io
import json
import random
import struct
import uuid
import zlib
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import select

from app.ai.personas.flags import set_personas_enabled
from app.ai.personas.service import resolve_turn_persona
from app.models.identity_model import AuditEvent
from app.models.persona_model import AIPersonaDefault, AIPersonaDraft
from tests.persona_factory import (
    clean_personas,  # noqa: F401 - fixture
    make_persona,
    make_session,
    make_skill_pack,
    make_user,
    set_default,
)
from tests.test_chat_sessions import _register

pytestmark = pytest.mark.usefixtures("clean_personas")


async def _enable(db):
    await set_personas_enabled(db, True)
    await db.commit()


def _image_bytes(kind: str = "png", *, noise: bool = False, size: tuple[int, int] = (16, 16)):
    if noise:
        image = Image.frombytes("RGB", size, random.Random(7).randbytes(size[0] * size[1] * 3))
    else:
        image = Image.new("RGBA", size, (40, 120, 200, 255))
    buffer = io.BytesIO()
    if kind == "png":
        image.save(buffer, format="PNG")
    elif kind == "jpeg":
        image.save(buffer, format="JPEG", quality=90)
    else:
        image.save(buffer, format="WEBP", quality=90)
    return buffer.getvalue()


def _url(kind: str = "png", *, noise: bool = False, size=(16, 16)) -> str:
    raw = _image_bytes(kind, noise=noise, size=size)
    return f"data:image/{kind};base64,{base64.b64encode(raw).decode()}"


async def _admin_create(client, headers, **overrides):
    payload = {
        "name": "Admin guide",
        "description": "Original description",
        "prompt_template": "Original prompt.",
        **overrides,
    }
    response = await client.post("/api/v1/admin/personas", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


async def _user_create(client, headers, **overrides):
    payload = {
        "name": f"My guide {uuid.uuid4().hex[:6]}",
        "description": "Personal description",
        "prompt_template": "Personal prompt.",
        **overrides,
    }
    response = await client.post("/api/v1/personas", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


# --------------------------------------------------------------- PATCH/tool rules


async def test_deny_tool_rules_roundtrip_patch(client, db, auth_headers):
    created = await _user_create(
        client,
        auth_headers,
        name="Deny roundtrip",
        tool_rules=[
            {"tool_key": "search_jobs", "mode": "deny"},
            {"tool_key": "my_experience", "mode": "allow"},
            {"tool_key": "search_postings", "mode": "inherit"},
        ],
    )
    persona_id = created["id"]
    # An unrelated PATCH preserves every rule state, including deny.
    patched = await client.patch(
        f"/api/v1/personas/{persona_id}",
        json={"description": "Changed only description"},
        headers=auth_headers,
    )
    assert patched.status_code == 200, patched.text
    detail = (await client.get(f"/api/v1/personas/{persona_id}", headers=auth_headers)).json()
    modes = {row["tool_key"]: row["mode"] for row in detail["tools"]}
    assert modes["search_jobs"] == "deny"
    assert modes["my_experience"] == "allow"
    assert modes["search_postings"] == "inherit"

    # A PATCH that includes deny rules round-trips the same enum values.
    patched = await client.patch(
        f"/api/v1/personas/{persona_id}",
        json={
            "tool_rules": [
                {"tool_key": "search_jobs", "mode": "deny"},
                {"tool_key": "search_postings", "mode": "allow"},
            ]
        },
        headers=auth_headers,
    )
    assert patched.status_code == 200, patched.text
    detail = (await client.get(f"/api/v1/personas/{persona_id}", headers=auth_headers)).json()
    modes = {row["tool_key"]: row["mode"] for row in detail["tools"]}
    assert modes == {"search_jobs": "deny", "search_postings": "allow"}

    # The exact editor payload (all modes including inherit) round-trips unchanged.
    exact = [
        {"tool_key": "search_jobs", "mode": "deny"},
        {"tool_key": "my_experience", "mode": "allow"},
        {"tool_key": "search_postings", "mode": "inherit"},
    ]
    patched = await client.patch(
        f"/api/v1/personas/{persona_id}",
        json={"tool_rules": exact},
        headers=auth_headers,
    )
    assert patched.status_code == 200, patched.text
    detail = (await client.get(f"/api/v1/personas/{persona_id}", headers=auth_headers)).json()
    modes = {row["tool_key"]: row["mode"] for row in detail["tools"]}
    assert modes == {
        "search_jobs": "deny",
        "my_experience": "allow",
        "search_postings": "inherit",
    }


# --------------------------------------------------------------- admin draft/publish


async def test_admin_draft_identity_media_and_consecutive_edits_stay_off_live(
    client, db, auth_headers
):
    await _enable(db)
    await make_skill_pack(db, key="draft-skill")
    avatar = _url("png", noise=False)
    created = await _admin_create(
        client,
        auth_headers,
        name="Draft base",
        locales=[{"locale": "de", "name": "Basis"}],
        skill_defaults=[{"skill_key": "draft-skill", "activation": "available"}],
        generation_config={"temperature": 0.2},
    )
    persona_id = created["id"]
    base_version_id = created["current_version_id"]

    # First draft save stages identity/media/content without changing live row.
    p1 = await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={
            "name": "Draft working",
            "description": "Draft description",
            "icon": "compass",
            "accent": "ai",
            "avatar": {"data_url": avatar},
            "tags": [{"label": "Ops", "icon": "star"}],
            "prompt_template": "Draft prompt v2.",
            "locales": [{"locale": "de", "name": "Arbeitsfassung"}],
            "generation_config": {"temperature": 0.5},
        },
        headers=auth_headers,
    )
    assert p1.status_code == 200, p1.text
    assert p1.json()["name"] == "Draft working"
    assert p1.json()["has_draft"] is True
    assert p1.json()["draft_revision"] == 1
    avatar_norm = p1.json()["avatar"]["data_url"]

    # Live user-facing surfaces still show the published identity/media.
    other = await _register(client, "draft-reader@example.com")
    listed = (await client.get("/api/v1/personas", headers=other)).json()
    live_row = next(row for row in listed if row["id"] == persona_id)
    assert live_row["name"] == "Draft base"
    assert live_row["description"] == "Original description"
    assert live_row["avatar"] is None
    assert live_row["tags"] == []
    assert live_row["current_version_id"] == base_version_id
    boot = (await client.get("/api/v1/personas/bootstrap", headers=other)).json()
    boot_row = next(row for row in boot["personas"] if row["id"] == persona_id)
    assert boot_row["name"] == "Draft base"
    assert boot_row["avatar"] is None
    user_detail = (await client.get(f"/api/v1/personas/{persona_id}", headers=other)).json()
    assert user_detail["name"] == "Draft base"
    assert user_detail["locales"][0]["name"] == "Basis"
    assert user_detail["current_version"]["version"] == 1
    assert user_detail["current_version"]["prompt_template"] == "Original prompt."

    # Admin detail reads the draft working version, not the published one.
    admin_detail = (
        await client.get(f"/api/v1/admin/personas/{persona_id}", headers=auth_headers)
    ).json()
    assert admin_detail["name"] == "Draft working"
    assert admin_detail["avatar"]["data_url"] == avatar_norm
    assert admin_detail["tags"] == [{"label": "Ops", "icon": "star", "image_url": None}]
    assert admin_detail["current_version"]["version"] == 2
    assert admin_detail["current_version"]["prompt_template"] == "Draft prompt v2."
    assert admin_detail["locales"][0]["name"] == "Arbeitsfassung"

    # Second save without repeating fields preserves the first draft's work.
    p2 = await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={"prompt_template": "Draft prompt v3."},
        headers=auth_headers,
    )
    assert p2.status_code == 200, p2.text
    assert p2.json()["name"] == "Draft working"
    assert p2.json()["avatar"]["data_url"] == avatar_norm
    assert p2.json()["tags"][0]["label"] == "Ops"
    assert p2.json()["draft_revision"] == 2
    detail2 = (
        await client.get(f"/api/v1/admin/personas/{persona_id}", headers=auth_headers)
    ).json()
    assert detail2["current_version"]["prompt_template"] == "Draft prompt v3."
    assert detail2["current_version"]["generation_config"]["temperature"] == 0.5
    assert detail2["locales"][0]["name"] == "Arbeitsfassung"
    assert detail2["skills"][0]["skill_key"] == "draft-skill"
    assert sorted(row["version"] for row in detail2["versions"]) == [1, 2]

    # Third save only locales/skills; prompt and generation survive.
    p3 = await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={
            "locales": [{"locale": "el", "name": "Εργασία"}],
            "skill_defaults": [{"skill_key": "draft-skill", "activation": "always"}],
        },
        headers=auth_headers,
    )
    assert p3.status_code == 200, p3.text
    detail3 = (
        await client.get(f"/api/v1/admin/personas/{persona_id}", headers=auth_headers)
    ).json()
    assert detail3["current_version"]["prompt_template"] == "Draft prompt v3."
    assert detail3["current_version"]["generation_config"]["temperature"] == 0.5
    assert detail3["locales"] == [
        {
            **detail3["locales"][0],
            "locale": "el",
            "name": "Εργασία",
            "description": "",
            "language_notes": "",
            "status": "draft",
            "source": "authored",
            "reviewed_by": None,
            "reviewed_at": None,
        }
    ]
    assert detail3["skills"][0]["activation"] == "always"

    # Published version/locales stayed byte-identical while drafting.
    published_versions = [row for row in detail3["versions"] if row["published_at"]]
    assert [row["version"] for row in published_versions] == [1]
    assert published_versions[0]["prompt_template"] == "Original prompt."

    # Diff includes identity/media, and publish promotes everything atomically.
    diff_response = await client.get(
        f"/api/v1/admin/personas/{persona_id}/versions/latest/diff",
        headers=auth_headers,
    )
    assert diff_response.status_code == 422  # version is an int; latest is not a path value
    diff = (
        await client.get(
            f"/api/v1/admin/personas/{persona_id}/versions/2/diff", headers=auth_headers
        )
    ).json()
    identity_keys = {row["key"] for row in diff["identity_diff"]}
    assert {"name", "description", "icon", "accent", "avatar", "tags"} <= identity_keys
    assert diff["locale_diff"]
    assert diff["from_version"] == 1 and diff["to_version"] == 2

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
    assert published.json()["name"] == "Draft working"
    assert published.json()["has_draft"] is False
    assert published.json()["avatar"]["data_url"] == avatar_norm

    # User surfaces now see the published draft values and published locales.
    live_after = (await client.get(f"/api/v1/personas/{persona_id}", headers=other)).json()
    assert live_after["name"] == "Draft working"
    assert live_after["avatar"]["data_url"] == avatar_norm
    assert live_after["current_version"]["version"] == 2
    assert live_after["locales"][0]["locale"] == "el"
    assert live_after["locales"][0]["status"] == "published"

    # Publishing an already-current persona with the current diff is a 200 no-op.
    current_diff = (
        await client.get(
            f"/api/v1/admin/personas/{persona_id}/versions/2/diff", headers=auth_headers
        )
    ).json()
    again = await client.post(
        f"/api/v1/admin/personas/{persona_id}/publish",
        json={"change_note": "again", "confirm_diff_hash": current_diff["diff_hash"]},
        headers=auth_headers,
    )
    assert again.status_code == 200, again.text


async def test_identity_only_draft_change_produces_real_diff_and_publish(client, db, auth_headers):
    created = await _admin_create(client, auth_headers, name="Identity only")
    persona_id = created["id"]
    patched = await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={"name": "Identity only renamed", "icon": "briefcase", "accent": "success"},
        headers=auth_headers,
    )
    assert patched.status_code == 200, patched.text
    diff = (
        await client.get(
            f"/api/v1/admin/personas/{persona_id}/versions/2/diff", headers=auth_headers
        )
    ).json()
    assert diff["prompt_diff"] == ""
    assert {row["key"] for row in diff["identity_diff"]} == {"name", "icon", "accent"}
    assert diff["locale_diff"] == []
    published = await client.post(
        f"/api/v1/admin/personas/{persona_id}/publish",
        json={"change_note": "rename", "confirm_diff_hash": diff["diff_hash"]},
        headers=auth_headers,
    )
    assert published.status_code == 200, published.text
    assert published.json()["name"] == "Identity only renamed"


async def test_publish_current_fresh_persona_is_not_409(client, db, auth_headers):
    created = await _admin_create(client, auth_headers, name="Fresh publish")
    persona_id = created["id"]
    diff = (
        await client.get(
            f"/api/v1/admin/personas/{persona_id}/versions/1/diff", headers=auth_headers
        )
    ).json()
    published = await client.post(
        f"/api/v1/admin/personas/{persona_id}/publish",
        json={"change_note": "current", "confirm_diff_hash": diff["diff_hash"]},
        headers=auth_headers,
    )
    assert published.status_code == 200, published.text


async def test_patch_expected_revision_and_two_admin_publish_race(client, db, auth_headers):
    created = await _admin_create(client, auth_headers, name="Race guide")
    persona_id = created["id"]
    first = await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={"prompt_template": "v2 draft", "expected_revision": 0},
        headers=auth_headers,
    )
    assert first.status_code == 200, first.text
    stale_patch = await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={"prompt_template": "stale draft", "expected_revision": 0},
        headers=auth_headers,
    )
    assert stale_patch.status_code == 409
    assert stale_patch.json()["detail"]["code"] == "draft_conflict"

    # Another admin edits after the first admin fetched the diff.
    stale_hash = (
        await client.get(
            f"/api/v1/admin/personas/{persona_id}/versions/2/diff", headers=auth_headers
        )
    ).json()["diff_hash"]
    from tests.conftest import mint_session_headers

    admin_b = mint_session_headers(email="race-admin-b@example.com", is_admin=True)
    raced = await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={"prompt_template": "v2 draft changed by B"},
        headers=admin_b,
    )
    assert raced.status_code == 200, raced.text
    conflict = await client.post(
        f"/api/v1/admin/personas/{persona_id}/publish",
        json={"change_note": "race", "confirm_diff_hash": stale_hash},
        headers=auth_headers,
    )
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "diff_changed"
    fresh_diff = (
        await client.get(
            f"/api/v1/admin/personas/{persona_id}/versions/2/diff", headers=auth_headers
        )
    ).json()
    published = await client.post(
        f"/api/v1/admin/personas/{persona_id}/publish",
        json={"change_note": "race", "confirm_diff_hash": fresh_diff["diff_hash"]},
        headers=auth_headers,
    )
    assert published.status_code == 200, published.text


async def test_discard_draft_reverts_editor_and_clears_staged_version(client, db, auth_headers):
    created = await _admin_create(client, auth_headers, name="Discard me")
    persona_id = created["id"]
    await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={"name": "Discarded name", "prompt_template": "Draft prompt."},
        headers=auth_headers,
    )
    discarded = await client.delete(
        f"/api/v1/admin/personas/{persona_id}/draft", headers=auth_headers
    )
    assert discarded.status_code == 200, discarded.text
    assert discarded.json()["name"] == "Discard me"
    assert discarded.json()["has_draft"] is False
    detail = (await client.get(f"/api/v1/admin/personas/{persona_id}", headers=auth_headers)).json()
    assert detail["name"] == "Discard me"
    assert detail["current_version"]["version"] == 1
    assert detail["current_version"]["prompt_template"] == "Original prompt."
    assert [row["version"] for row in detail["versions"]] == [1]
    draft = (
        (await db.execute(select(AIPersonaDraft).where(AIPersonaDraft.persona_id == persona_id)))
        .scalars()
        .first()
    )
    assert draft is None
    events = (
        (await db.execute(select(AuditEvent).where(AuditEvent.action == "persona.draft.discard")))
        .scalars()
        .all()
    )
    assert events


async def test_restore_creates_published_version_and_keeps_current_identity(
    client, db, auth_headers
):
    avatar = _url("webp")
    created = await _admin_create(
        client, auth_headers, name="Restore base", prompt_template="v1 prompt"
    )
    persona_id = created["id"]
    await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={"name": "Restored name v2", "avatar": {"data_url": avatar}},
        headers=auth_headers,
    )
    diff = (
        await client.get(
            f"/api/v1/admin/personas/{persona_id}/versions/2/diff", headers=auth_headers
        )
    ).json()
    assert (
        await client.post(
            f"/api/v1/admin/personas/{persona_id}/publish",
            json={"change_note": "v2", "confirm_diff_hash": diff["diff_hash"]},
            headers=auth_headers,
        )
    ).status_code == 200
    v2_avatar = (
        await client.get(f"/api/v1/admin/personas/{persona_id}", headers=auth_headers)
    ).json()["avatar"]["data_url"]
    restored = await client.post(
        f"/api/v1/admin/personas/{persona_id}/versions/1/restore", headers=auth_headers
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["version"] == 3
    assert restored.json()["published_at"] is not None
    detail = (await client.get(f"/api/v1/admin/personas/{persona_id}", headers=auth_headers)).json()
    assert detail["current_version"]["version"] == 3
    assert detail["current_version"]["prompt_template"] == "v1 prompt"
    # Documented version-only restore rule: identity/media stay at current published values.
    assert detail["name"] == "Restored name v2"
    assert detail["avatar"]["data_url"] == v2_avatar


# --------------------------------------------------------------- locale provenance/review


async def test_locale_source_reviewed_persistence_and_immutability(client, db, auth_headers):
    created = await _admin_create(
        client,
        auth_headers,
        name="Locale guide",
        locales=[
            {"locale": "de", "name": "Basis", "source": "machine"},
            {"locale": "fr", "name": "Base"},
        ],
    )
    persona_id = created["id"]
    detail = (await client.get(f"/api/v1/admin/personas/{persona_id}", headers=auth_headers)).json()
    by_locale = {row["locale"]: row for row in detail["locales"]}
    assert by_locale["de"]["source"] == "machine"
    assert by_locale["de"]["source_hash"]
    assert by_locale["de"]["reviewed_by"] is None
    published_locale_id = by_locale["de"]["id"]

    # Clients cannot forge review fields.
    forged = await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={
            "locales": [
                {
                    "locale": "de",
                    "name": "Basis",
                    "reviewed_by": str(uuid.uuid4()),
                }
            ]
        },
        headers=auth_headers,
    )
    assert forged.status_code == 422

    reviewed = await client.post(
        f"/api/v1/admin/personas/{persona_id}/locales/de/review", headers=auth_headers
    )
    assert reviewed.status_code == 200, reviewed.text
    reviewed_body = reviewed.json()
    assert reviewed_body["reviewed_by"] is not None
    assert reviewed_body["reviewed_at"] is not None
    assert reviewed_body["source"] == "machine"
    assert reviewed_body["source_hash"] == by_locale["de"]["source_hash"]

    # Published user-visible locale row is still the original published one.
    other = await _register(client, "locale-reader@example.com")
    user_detail = (await client.get(f"/api/v1/personas/{persona_id}", headers=other)).json()
    user_de = next(row for row in user_detail["locales"] if row["locale"] == "de")
    assert user_de["id"] == published_locale_id
    assert user_de["reviewed_by"] is None
    assert user_de["source"] == "machine"
    admin_detail = (
        await client.get(f"/api/v1/admin/personas/{persona_id}", headers=auth_headers)
    ).json()
    admin_de = next(row for row in admin_detail["locales"] if row["locale"] == "de")
    assert admin_de["reviewed_by"] is not None
    assert admin_de["id"] != published_locale_id

    # Publish then restore preserves source_hash/review fields.
    diff = (
        await client.get(
            f"/api/v1/admin/personas/{persona_id}/versions/2/diff", headers=auth_headers
        )
    ).json()
    published = await client.post(
        f"/api/v1/admin/personas/{persona_id}/publish",
        json={"change_note": "localized", "confirm_diff_hash": diff["diff_hash"]},
        headers=auth_headers,
    )
    assert published.status_code == 200, published.text
    restored = await client.post(
        f"/api/v1/admin/personas/{persona_id}/versions/2/restore", headers=auth_headers
    )
    assert restored.status_code == 200, restored.text
    final_detail = (
        await client.get(f"/api/v1/admin/personas/{persona_id}", headers=auth_headers)
    ).json()
    final_de = next(row for row in final_detail["locales"] if row["locale"] == "de")
    assert final_de["source"] == "machine"
    assert final_de["source_hash"] == by_locale["de"]["source_hash"]
    assert final_de["reviewed_by"] == reviewed_body["reviewed_by"]
    assert final_de["reviewed_at"] is not None
    events = (
        (await db.execute(select(AuditEvent).where(AuditEvent.action == "persona.locale.review")))
        .scalars()
        .all()
    )
    assert events

    unreviewed = await client.delete(
        f"/api/v1/admin/personas/{persona_id}/locales/de/review", headers=auth_headers
    )
    assert unreviewed.status_code == 200, unreviewed.text
    assert unreviewed.json()["reviewed_by"] is None
    assert unreviewed.json()["reviewed_at"] is None


async def test_admin_locale_review_bumps_draft_revision_and_next_save_succeeds(
    client, db, auth_headers
):
    created = await _admin_create(
        client,
        auth_headers,
        name="Review revision guide",
        locales=[{"locale": "de", "name": "Basis", "source": "machine"}],
    )
    persona_id = created["id"]
    before = (await client.get(f"/api/v1/admin/personas/{persona_id}", headers=auth_headers)).json()
    assert before["draft_revision"] is None
    assert before["has_draft"] is False

    reviewed = await client.post(
        f"/api/v1/admin/personas/{persona_id}/locales/de/review", headers=auth_headers
    )
    assert reviewed.status_code == 200, reviewed.text
    after_review = (
        await client.get(f"/api/v1/admin/personas/{persona_id}", headers=auth_headers)
    ).json()
    assert after_review["has_draft"] is True
    assert after_review["draft_revision"] == 1

    # A save using the stale pre-review revision is refused; the fresh revision succeeds.
    stale = await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={"name": "Stale review save", "expected_revision": 0},
        headers=auth_headers,
    )
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "draft_conflict"
    saved = await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={"name": "Reviewed save", "expected_revision": after_review["draft_revision"]},
        headers=auth_headers,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["draft_revision"] == 2
    detail = (await client.get(f"/api/v1/admin/personas/{persona_id}", headers=auth_headers)).json()
    assert detail["locales"][0]["reviewed_at"] is not None
    assert detail["name"] == "Reviewed save"


async def test_user_locale_edit_creates_new_version_and_keeps_old_row_identical(
    client, db, auth_headers
):
    created = await _user_create(
        client,
        auth_headers,
        name="User locale immutability",
        locales=[{"locale": "de", "name": "Alt", "description": "Old"}],
    )
    persona_id = created["id"]
    detail = (await client.get(f"/api/v1/personas/{persona_id}", headers=auth_headers)).json()
    old_version_id = detail["current_version"]["id"]
    old_locale = detail["locales"][0]
    edited = await client.put(
        f"/api/v1/personas/{persona_id}/locales",
        json=[{"locale": "de", "name": "Neu", "description": "New"}],
        headers=auth_headers,
    )
    assert edited.status_code == 200, edited.text
    detail2 = (await client.get(f"/api/v1/personas/{persona_id}", headers=auth_headers)).json()
    assert detail2["current_version"]["version"] == 2
    assert detail2["locales"][0]["name"] == "Neu"

    from app.models.persona_model import AIPersonaLocale, AIPersonaVersion

    old_row = (
        (
            await db.execute(
                select(AIPersonaLocale).where(AIPersonaLocale.version_id == old_version_id)
            )
        )
        .scalars()
        .one()
    )
    assert old_row.id == uuid.UUID(old_locale["id"])
    assert old_row.name == "Alt"
    assert old_row.description == "Old"
    assert old_row.content_hash
    old_version = (
        (await db.execute(select(AIPersonaVersion).where(AIPersonaVersion.id == old_version_id)))
        .scalars()
        .one()
    )
    assert old_version.published_at is not None


# --------------------------------------------------------------- media/clear/limits


async def test_explicit_clear_semantics_omitted_null_and_empty(client, db, auth_headers):
    avatar = _url("png")
    created = await _user_create(
        client,
        auth_headers,
        name="Clear semantics",
        avatar={"data_url": avatar},
        tags=[{"label": "One"}],
    )
    persona_id = created["id"]
    avatar_norm = created["avatar"]["data_url"]

    omitted = await client.patch(
        f"/api/v1/personas/{persona_id}", json={"description": "changed"}, headers=auth_headers
    )
    assert omitted.json()["avatar"]["data_url"] == avatar_norm
    assert omitted.json()["tags"][0]["label"] == "One"

    cleared_avatar = await client.patch(
        f"/api/v1/personas/{persona_id}",
        json={"avatar": None},
        headers=auth_headers,
    )
    assert cleared_avatar.json()["avatar"] is None
    assert cleared_avatar.json()["tags"][0]["label"] == "One"

    cleared_tags_null = await client.patch(
        f"/api/v1/personas/{persona_id}",
        json={"tags": None},
        headers=auth_headers,
    )
    assert cleared_tags_null.json()["tags"] == []
    assert cleared_tags_null.json()["avatar"] is None

    recreated = await client.patch(
        f"/api/v1/personas/{persona_id}",
        json={"tags": [{"label": "Two"}]},
        headers=auth_headers,
    )
    assert recreated.json()["tags"][0]["label"] == "Two"
    cleared_tags_empty = await client.patch(
        f"/api/v1/personas/{persona_id}",
        json={"tags": []},
        headers=auth_headers,
    )
    assert cleared_tags_empty.json()["tags"] == []


async def test_media_hardening_rejects_remote_animated_corrupt_oversized_and_unicode_dupes(
    client, db, auth_headers
):
    # Animated WebP: real image, rejected by frame check.
    frames = [Image.new("RGB", (16, 16), color) for color in ("red", "blue")]
    buffer = io.BytesIO()
    frames[0].save(
        buffer,
        format="WEBP",
        save_all=True,
        append_images=frames[1:],
        duration=50,
        loop=0,
    )
    animated = f"data:image/webp;base64,{base64.b64encode(buffer.getvalue()).decode()}"
    # Valid PNG bytes declared as JPEG.
    png_bytes = _image_bytes("png")
    mismatched = f"data:image/jpeg;base64,{base64.b64encode(png_bytes).decode()}"
    # Pre-decode huge base64 length (> avatar encoded cap).
    huge_base64 = "data:image/png;base64," + ("A" * 200000)
    corrupt = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\nnotpng").decode()
    cases = [
        ({"avatar": {"data_url": "https://example.com/a.png"}}, "invalid_avatar"),
        ({"avatar": {"data_url": "data:image/svg+xml;base64,PHN2Zz48L3N2Zz4="}}, "invalid_avatar"),
        ({"avatar": {"data_url": animated}}, "invalid_avatar"),
        ({"avatar": {"data_url": mismatched}}, "invalid_avatar"),
        ({"avatar": {"data_url": huge_base64}}, "invalid_avatar"),
        ({"avatar": {"data_url": corrupt}}, "invalid_avatar"),
        (
            {"tags": [{"label": "Focus"}, {"label": "\uff26\uff2f\uff23\uff35\uff33"}]},
            "duplicate_tag",
        ),
        (
            {"tags": [{"label": "Focus", "image_url": "http://example.com/logo.png"}]},
            "invalid_tags",
        ),
        (
            {"tags": [{"label": "Focus", "image_url": _url("png", noise=True, size=(512, 512))}]},
            "invalid_tags",
        ),
    ]
    for index, (payload, code) in enumerate(cases):
        response = await client.post(
            "/api/v1/personas",
            json={"name": f"Bad media {index}", "prompt_template": "Hi.", **payload},
            headers=auth_headers,
        )
        assert response.status_code == 422, (index, payload, response.text)
        assert response.json()["detail"]["code"] == code, (index, payload, response.text)


def _url_from_image(image: Image.Image, kind: str, *, quality: int = 90) -> str:
    buffer = io.BytesIO()
    if kind == "jpeg":
        image.save(buffer, format="JPEG", quality=quality)
    else:
        image.save(buffer, format="PNG")
    return f"data:image/{kind};base64,{base64.b64encode(buffer.getvalue()).decode()}"


def _png_with_declared_dimensions(width: int, height: int) -> bytes:
    raw = bytearray(_image_bytes("png"))
    raw[16:20] = struct.pack(">I", width)
    raw[20:24] = struct.pack(">I", height)
    crc = zlib.crc32(bytes(raw[12:29])) & 0xFFFFFFFF
    raw[29:33] = struct.pack(">I", crc)
    return bytes(raw)


async def test_media_rejects_overlong_dimensions_and_decompression_bomb(client, db, auth_headers):
    overlong = _url("png", size=(4097, 1))
    bomb_raw = _png_with_declared_dimensions(50_000, 50_000)
    bomb = f"data:image/png;base64,{base64.b64encode(bomb_raw).decode()}"
    for index, data_url in enumerate((overlong, bomb)):
        response = await client.post(
            "/api/v1/personas",
            json={
                "name": f"Bad dimensions {index}",
                "prompt_template": "Hi.",
                "avatar": {"data_url": data_url},
            },
            headers=auth_headers,
        )
        assert response.status_code == 422, (index, response.text)
        assert response.json()["detail"]["code"] == "invalid_avatar"


async def test_media_strips_exif_metadata_and_applies_orientation(client, db, auth_headers):
    marker = "EXIF_MARKER_123"
    image = Image.new("RGB", (32, 16), (10, 20, 30))
    exif = Image.Exif()
    exif[0x010E] = marker
    exif[0x0112] = 6
    exif[0xA002] = 99_999
    exif[0xA003] = 99_999
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif)
    data_url = f"data:image/jpeg;base64,{base64.b64encode(buffer.getvalue()).decode()}"
    response = await client.post(
        "/api/v1/personas",
        json={
            "name": "Exif oriented",
            "prompt_template": "Hi.",
            "avatar": {"data_url": data_url},
        },
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    output_url = response.json()["avatar"]["data_url"]
    output = base64.b64decode(output_url.split(",", 1)[1])
    assert marker.encode() not in output
    with Image.open(io.BytesIO(output)) as normalized:
        assert normalized.size == (16, 32)
        assert len(normalized.getexif()) == 0


def test_media_reencode_output_cap_is_enforced(monkeypatch):
    from app.services import persona_media

    raw = _image_bytes("png")
    data_url = f"data:image/png;base64,{base64.b64encode(raw).decode()}"
    monkeypatch.setattr(persona_media, "_encode", lambda image, kind: b"x" * (96 * 1024 + 1))
    with pytest.raises(persona_media.MediaValidationError) as excinfo:
        persona_media.normalize_avatar_url(data_url)
    assert excinfo.value.code == "invalid_avatar"


async def test_limits_whitespace_name_icon_accent_and_deterministic_key(client, db, auth_headers):
    whitespace = await client.post(
        "/api/v1/personas",
        json={"name": "   ", "prompt_template": "Hi."},
        headers=auth_headers,
    )
    assert whitespace.status_code == 422
    assert whitespace.json()["detail"]["code"] == "name_invalid"

    bad_icon = await client.post(
        "/api/v1/personas",
        json={"name": "Bad icon", "icon": "mic", "prompt_template": "Hi."},
        headers=auth_headers,
    )
    assert bad_icon.status_code == 422
    bad_accent = await client.post(
        "/api/v1/personas",
        json={"name": "Bad accent", "accent": "teal", "prompt_template": "Hi."},
        headers=auth_headers,
    )
    assert bad_accent.status_code == 422

    long_desc = await client.post(
        "/api/v1/personas",
        json={"name": "Long desc", "description": "x" * 121, "prompt_template": "Hi."},
        headers=auth_headers,
    )
    assert long_desc.status_code == 422

    bad_locale = await client.post(
        "/api/v1/personas",
        json={
            "name": "Bad locale",
            "prompt_template": "Hi.",
            "locales": [{"locale": "en-" + "a" * 36, "name": "x"}],
        },
        headers=auth_headers,
    )
    assert bad_locale.status_code == 422

    long_stop = await client.post(
        "/api/v1/personas",
        json={
            "name": "Long stop",
            "prompt_template": "Hi.",
            "generation_config": {"stop": ["x" * 65]},
        },
        headers=auth_headers,
    )
    assert long_stop.status_code == 422
    assert long_stop.json()["detail"]["code"] == "invalid_generation_config"

    invalid_key = await client.post(
        "/api/v1/personas",
        json={"name": "Bad key", "key": "Bad Key!", "prompt_template": "Hi."},
        headers=auth_headers,
    )
    assert invalid_key.status_code == 422
    assert invalid_key.json()["detail"]["code"] == "invalid_key"

    created = await _user_create(
        client,
        auth_headers,
        name="Slug Test",
        prompt_template="Hi.",
        locales=[{"locale": "en", "name": "English"}],
    )
    assert len(created["key"]) >= 2
    assert created["key"] == "slug-test"
    second = await _user_create(client, auth_headers, name="Slug-Test", prompt_template="Hi.")
    assert second["key"] == "slug-test-2"

    whitespace_patch = await client.patch(
        f"/api/v1/personas/{created['id']}",
        json={"name": "   "},
        headers=auth_headers,
    )
    assert whitespace_patch.status_code == 422
    assert whitespace_patch.json()["detail"]["code"] == "name_invalid"


async def test_cross_scope_name_uniqueness_matches_visible_editor_rules(client, db, auth_headers):
    system = await _admin_create(client, auth_headers, name="Visible shared name")
    user = await _register(client, "cross-scope@example.com")
    collision = await client.post(
        "/api/v1/personas",
        json={"name": " visible shared name ", "prompt_template": "Hi."},
        headers=user,
    )
    assert collision.status_code == 409
    assert collision.json()["detail"]["code"] == "duplicate_name"

    created = await _user_create(client, user, name="Private unique")
    assert created["scope"] == "user"
    # Another user's private name is not visible and may be reused.
    other = await _register(client, "cross-scope-other@example.com")
    reused = await _user_create(client, other, name="Private unique")
    assert reused["id"] != created["id"]
    # System scope uniqueness only compares system rows.
    admin_dupe = await client.post(
        "/api/v1/admin/personas",
        json={"name": "Visible shared name", "prompt_template": "Hi."},
        headers=auth_headers,
    )
    assert admin_dupe.status_code == 409
    admin_user_same = await client.post(
        "/api/v1/admin/personas",
        json={"name": "Private unique", "prompt_template": "Hi."},
        headers=auth_headers,
    )
    assert admin_user_same.status_code == 201, admin_user_same.text
    assert system["scope"] == "system"


# --------------------------------------------------------------- skills/manual


async def test_manual_skill_activation_is_accepted_and_resolves_off(client, db, auth_headers):
    from datetime import UTC, datetime

    from tests.persona_factory import add_skill_default, add_version

    await _enable(db)
    pack = await make_skill_pack(db, key="manual-tips")
    await db.commit()
    created = await _user_create(
        client,
        auth_headers,
        name="Manual skill",
        skill_defaults=[
            {"skill_key": "manual-tips", "skill_version_id": str(pack.id), "activation": "manual"}
        ],
    )
    detail = (await client.get(f"/api/v1/personas/{created['id']}", headers=auth_headers)).json()
    assert detail["skills"][0]["activation"] == "manual"

    user = await make_user(db)
    persona = await make_persona(db, name="Manual resolve", scope="system")
    version = await add_version(db, persona)
    await add_skill_default(
        db, version, "manual-tips", activation="manual", skill_version_id=pack.id
    )
    await set_default(db, persona, scope="system")
    session = await make_session(db, user)
    resolved = await resolve_turn_persona(
        db, session=session, user=user, now=datetime.now(UTC), locale="en"
    )
    assert resolved is not None
    assert any(row["skill_key"] == "manual-tips" for row in resolved.skill_off)
    assert "manual-tips" not in resolved.skill_keys

    copied = await client.post(f"/api/v1/personas/{created['id']}/duplicate", headers=auth_headers)
    assert copied.status_code == 201, copied.text
    copy_detail = (
        await client.get(f"/api/v1/personas/{copied.json()['id']}", headers=auth_headers)
    ).json()
    assert copy_detail["skills"][0]["activation"] == "manual"

    unpublished = await make_skill_pack(db, key="draft-pack", status="draft")
    rejected = await client.post(
        "/api/v1/personas",
        json={
            "name": "Unpublished skill",
            "prompt_template": "Hi.",
            "skill_defaults": [
                {
                    "skill_key": "draft-pack",
                    "skill_version_id": str(unpublished.id),
                    "activation": "available",
                }
            ],
        },
        headers=auth_headers,
    )
    assert rejected.status_code == 422
    assert rejected.json()["detail"]["code"] == "skill_unavailable"


# --------------------------------------------------------------- authz/diff/defaults/audit


async def test_user_diff_endpoint_authz_and_admin_route_refusal(client, db, auth_headers):
    created = await _user_create(client, auth_headers, name="Own diff")
    persona_id = created["id"]
    own = await client.get(f"/api/v1/personas/{persona_id}/versions/1/diff", headers=auth_headers)
    assert own.status_code == 200, own.text
    assert own.json()["to_version"] == 1

    other = await _register(client, "diff-other@example.com")
    hidden = await client.get(f"/api/v1/personas/{persona_id}/versions/1/diff", headers=other)
    assert hidden.status_code == 404
    forbidden = await client.get(
        f"/api/v1/admin/personas/{persona_id}/versions/1/diff", headers=other
    )
    assert forbidden.status_code == 403


async def test_admin_list_default_state_and_default_precedence(
    client, db, auth_headers, monkeypatch
):
    await _enable(db)
    first = await _admin_create(client, auth_headers, name="Default candidate")
    second = await _admin_create(client, auth_headers, name="Other candidate")
    set_default = await client.put(
        "/api/v1/admin/personas/default",
        json={"persona_id": first["id"]},
        headers=auth_headers,
    )
    assert set_default.status_code == 200
    lock = await client.put(
        "/api/v1/admin/personas/default/lock", json={"locked": True}, headers=auth_headers
    )
    assert lock.status_code == 200
    listed = (await client.get("/api/v1/admin/personas", headers=auth_headers)).json()
    by_id = {row["id"]: row for row in listed}
    assert by_id[first["id"]]["is_default"] is True
    assert by_id[first["id"]]["default_locked"] is True
    assert by_id[second["id"]]["is_default"] is False
    user = await _register(client, "default-state@example.com")
    user_list = (await client.get("/api/v1/personas", headers=user)).json()
    user_default = next(row for row in user_list if row["id"] == first["id"])
    assert user_default["is_default"] is True
    assert user_default["default_locked"] is True
    boot = (await client.get("/api/v1/personas/bootstrap", headers=user)).json()
    assert boot["default"]["persona_id"] == first["id"]
    assert boot["default"]["locked"] is True

    # Unlock, remove the row, then the configured key beats the built-in fallback.
    await client.put(
        "/api/v1/admin/personas/default/lock", json={"locked": False}, headers=auth_headers
    )
    from app.services import personas as persona_service

    await db.execute(AIPersonaDefault.__table__.delete().where(AIPersonaDefault.scope == "system"))
    await db.flush()
    from app.core.config import settings

    monkeypatch.setattr(settings, "default_persona_key", second["key"])
    default_data = await persona_service.get_system_default(db)
    assert str(default_data["persona_id"]) == second["id"]
    listed2 = (await client.get("/api/v1/admin/personas", headers=auth_headers)).json()
    by_id2 = {row["id"]: row for row in listed2}
    assert by_id2[second["id"]]["is_default"] is True

    # Built-in seed fallback when no row/config default exists.
    monkeypatch.setattr(settings, "default_persona_key", None)
    from tests.persona_factory import add_version

    builtin = await make_persona(db, name="Built-in general", seed_key="career-general")
    await add_version(db, builtin)
    await db.flush()
    builtin_default = await persona_service.get_system_default(db)
    assert str(builtin_default["persona_id"]) == str(builtin.id)


async def test_dangling_defaults_clear_or_block_on_delete_and_archive(client, db, auth_headers):
    await _enable(db)
    system = await _admin_create(client, auth_headers, name="Default system")
    await client.put(
        "/api/v1/admin/personas/default",
        json={"persona_id": system["id"]},
        headers=auth_headers,
    )
    await client.put(
        "/api/v1/admin/personas/default/lock", json={"locked": True}, headers=auth_headers
    )
    blocked = await client.post(
        f"/api/v1/admin/personas/{system['id']}/archive", headers=auth_headers
    )
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "default_locked"

    await client.put(
        "/api/v1/admin/personas/default/lock", json={"locked": False}, headers=auth_headers
    )
    archived = await client.post(
        f"/api/v1/admin/personas/{system['id']}/archive", headers=auth_headers
    )
    assert archived.status_code == 200, archived.text
    rows = (
        (
            await db.execute(
                select(AIPersonaDefault).where(AIPersonaDefault.persona_id == system["id"])
            )
        )
        .scalars()
        .all()
    )
    assert rows == []

    member = await _register(client, "dangling-default@example.com")
    personal = await _user_create(client, member, name="Personal default")
    await client.put(
        "/api/v1/personas/default", json={"persona_id": personal["id"]}, headers=member
    )
    deleted = await client.delete(f"/api/v1/personas/{personal['id']}", headers=member)
    assert deleted.status_code == 204
    defaults = (await client.get("/api/v1/personas/default", headers=member)).json()
    assert defaults["persona_id"] != personal["id"]
    await client.get("/api/v1/personas/bootstrap", headers=member)


async def test_admin_duplicate_refuses_draft_backed_persona(client, db, auth_headers):
    created = await _admin_create(client, auth_headers, name="Draft duplicate source")
    persona_id = created["id"]
    patched = await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={"prompt_template": "Unpublished draft prompt."},
        headers=auth_headers,
    )
    assert patched.status_code == 200, patched.text
    blocked = await client.post(
        f"/api/v1/admin/personas/{persona_id}/duplicate",
        headers=auth_headers,
    )
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["detail"]["code"] == "draft_pending"


async def test_admin_duplicate_endpoint_one_transaction_copies_all_fields_and_audits(
    client, db, auth_headers, monkeypatch
):
    await make_skill_pack(db, key="dup-skill")
    await db.commit()
    avatar = _url("png")
    created = await _admin_create(
        client,
        auth_headers,
        name="Duplicate source",
        description="Source description",
        icon="compass",
        accent="ai",
        avatar={"data_url": avatar},
        tags=[{"label": "Ops"}],
        prompt_template="Source prompt.",
        generation_config={"temperature": 0.4},
        tool_rules=[{"tool_key": "search_jobs", "mode": "deny"}],
        skill_defaults=[{"skill_key": "dup-skill", "activation": "available"}],
        locales=[{"locale": "de", "name": "Quelle", "source": "machine"}],
    )
    persona_id = created["id"]
    duplicated = await client.post(
        f"/api/v1/admin/personas/{persona_id}/duplicate",
        headers=auth_headers,
    )
    assert duplicated.status_code == 201, duplicated.text
    copy = duplicated.json()
    assert copy["id"] != persona_id
    assert copy["forked_from_id"] == persona_id
    assert len(copy["name"]) <= 40
    assert copy["name"].startswith("Copy of")
    assert copy["avatar"] == created["avatar"]
    assert copy["tags"][0]["label"] == "Ops"
    copy_detail = (
        await client.get(f"/api/v1/admin/personas/{copy['id']}", headers=auth_headers)
    ).json()
    assert copy_detail["current_version"]["prompt_template"] == "Source prompt."
    assert copy_detail["current_version"]["generation_config"]["temperature"] == 0.4
    assert copy_detail["tools"][0]["mode"] == "deny"
    assert copy_detail["locales"][0]["source"] == "machine"
    assert copy_detail["skills"][0]["skill_key"] == "dup-skill"
    events = (
        (await db.execute(select(AuditEvent).where(AuditEvent.action == "persona.duplicate")))
        .scalars()
        .all()
    )
    assert any(copy["id"] in event.resource for event in events)

    async def broken(*args, **kwargs):
        raise RuntimeError("audit lane down")

    monkeypatch.setattr("app.services.personas.admin_audit.emit", broken)
    before = len((await client.get("/api/v1/admin/personas", headers=auth_headers)).json())
    with pytest.raises(RuntimeError):
        await client.post(
            f"/api/v1/admin/personas/{persona_id}/duplicate",
            headers=auth_headers,
        )
    after = len((await client.get("/api/v1/admin/personas", headers=auth_headers)).json())
    assert after == before


async def test_audit_and_error_redaction_has_no_raw_payloads(client, db, auth_headers):
    marker = "SENSITIVE_MARKER"
    created = await _admin_create(
        client,
        auth_headers,
        name="Redaction guide",
        description=f"Description {marker}",
        prompt_template=f"Prompt {marker}.",
        tags=[{"label": f"Tag {marker}"}],
        locales=[{"locale": "de", "name": f"Name {marker}", "description": f"Desc {marker}"}],
    )
    persona_id = created["id"]
    await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={"prompt_template": f"Updated {marker}.", "name": "Redaction v2"},
        headers=auth_headers,
    )
    diff = (
        await client.get(
            f"/api/v1/admin/personas/{persona_id}/versions/2/diff", headers=auth_headers
        )
    ).json()
    await client.post(
        f"/api/v1/admin/personas/{persona_id}/publish",
        json={"change_note": "ship", "confirm_diff_hash": diff["diff_hash"]},
        headers=auth_headers,
    )
    await client.post(f"/api/v1/admin/personas/{persona_id}/duplicate", headers=auth_headers)
    await client.post(
        f"/api/v1/admin/personas/{persona_id}/versions/1/restore", headers=auth_headers
    )
    await client.post(f"/api/v1/admin/personas/{persona_id}/archive", headers=auth_headers)
    events = (await db.execute(select(AuditEvent))).scalars().all()
    assert events
    for event in events:
        assert marker not in (event.resource or "")
        assert marker not in (event.action or "")
        assert marker not in json.dumps(event.details or {})

    duplicate_tag = await client.post(
        "/api/v1/personas",
        json={
            "name": "Tag error",
            "prompt_template": "Hi.",
            "tags": [{"label": f"A {marker}"}, {"label": f"a {marker}"}],
        },
        headers=auth_headers,
    )
    assert duplicate_tag.status_code == 422
    assert marker not in duplicate_tag.text


async def test_step_up_admin_duplicate_discard_and_review(client, db, auth_headers):
    from tests.conftest import mint_session_headers

    admin = mint_session_headers(
        email="stepup-persona-admin@example.com", is_admin=True, grant_config_proofs=False
    )
    created = await client.post(
        "/api/v1/admin/personas",
        json={"name": "Step object", "prompt_template": "Hi."},
        headers=admin,
    )
    assert created.status_code == 403
    assert "step_up_required" in created.text
    person = await _admin_create(
        client,
        auth_headers,
        name="Step target",
        locales=[{"locale": "de", "name": "Hallo"}],
    )
    for method, path in (
        ("post", f"/api/v1/admin/personas/{person['id']}/duplicate"),
        ("delete", f"/api/v1/admin/personas/{person['id']}/draft"),
        ("post", f"/api/v1/admin/personas/{person['id']}/locales/de/review"),
    ):
        response = await getattr(client, method)(path, headers=admin)
        assert response.status_code == 403, response.text
        assert "step_up_required" in response.text


async def test_dead_helpers_removed_and_seeds_contract_valid():
    import importlib.util

    import app.ai.packs as packs
    import app.ai.personas.service as persona_turn_service
    import app.services.personas as persona_service

    assert not hasattr(persona_service, "_readable_clause")
    assert not hasattr(persona_turn_service, "base_system_prompt")
    assert not hasattr(packs, "resolve_pack_for_persona")

    seed_path = (
        Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0028_persona_builtins.py"
    )
    spec = importlib.util.spec_from_file_location("_seed_0028_check", seed_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    contract_path = (
        Path(__file__).resolve().parents[2] / "contracts" / "personas" / "persona.schema.json"
    )
    contract = json.loads(contract_path.read_text())
    icons = set(contract["$defs"]["persona"]["properties"]["icon"]["enum"])
    accents = set(contract["$defs"]["persona"]["properties"]["accent"]["enum"])
    for seed in module.PERSONA_SEEDS:
        assert seed["icon"] in icons
        assert seed["accent"] in accents
        assert 1 <= len(seed["name"]) <= 40
        assert len(seed["description"]) <= 120


def _large_avatar_data_url() -> str:
    for size in range(300, 380, 8):
        image = Image.frombytes("RGB", (size, size), random.Random(size).randbytes(size * size * 3))
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=90)
        if 70 * 1024 <= len(buffer.getvalue()) <= 94 * 1024:
            encoded = base64.b64encode(buffer.getvalue()).decode()
            return f"data:image/jpeg;base64,{encoded}"
    raise AssertionError("could not synthesize a large avatar fixture")


async def test_list_media_budget_pagination_and_data_urls_only(client, db, auth_headers):
    avatar = _large_avatar_data_url()
    created = []
    for index in range(8):
        row = await _user_create(
            client,
            auth_headers,
            name=f"Budget {index}",
            prompt_template="Hi.",
            avatar={"data_url": avatar},
        )
        created.append(row["id"])
    listed = (await client.get("/api/v1/personas", headers=auth_headers)).json()
    rows = [row for row in listed if row["id"] in created]
    assert len(rows) == 8
    # Aggregate media is bounded; later rows have their images stripped.
    stripped = [row for row in rows if row["avatar"] is None]
    assert stripped, "expected list media budget to strip later rows"
    for row in rows:
        if row["avatar"]:
            assert row["avatar"]["data_url"].startswith("data:image/")
        for tag in row["tags"]:
            if tag.get("image_url"):
                assert tag["image_url"].startswith("data:image/")

    paged = (await client.get("/api/v1/personas?limit=2&offset=0", headers=auth_headers)).json()
    assert len(paged) == 2
    paged2 = (await client.get("/api/v1/personas?limit=2&offset=2", headers=auth_headers)).json()
    assert len(paged2) == 2
    assert {row["id"] for row in paged} != {row["id"] for row in paged2}

    boot = (await client.get("/api/v1/personas/bootstrap", headers=auth_headers)).json()
    for row in boot["personas"]:
        assert row["avatar"] is None or row["avatar"]["data_url"].startswith("data:image/")


async def test_persona_body_limit_counts_chunked_stream_without_content_length(
    client, db, auth_headers
):
    oversized_chunk = b"x" * (256 * 1024)

    async def oversized_body():
        yield b'{"name":"Stream big","prompt_template":"'
        for _ in range(10):
            yield oversized_chunk
        yield b'"}'

    async def valid_body():
        yield b'{"name":"Streamed valid'
        yield b' guide","prompt_template":"Hi."}'

    headers = {**auth_headers, "content-type": "application/json"}
    for path in ("/api/v1/personas", "/api/v1/admin/personas"):
        rejected = await client.post(path, content=oversized_body(), headers=headers)
        assert rejected.status_code == 413, (path, rejected.text)
        assert rejected.json()["detail"]["code"] == "payload_too_large"

    # A chunked/headerless body under the cap still replays into the route.
    created = await client.post("/api/v1/personas", content=valid_body(), headers=headers)
    assert created.status_code == 201, created.text
    assert created.json()["name"] == "Streamed valid guide"


async def test_persona_body_limit_and_write_rate_limit_async(client, db, auth_headers, monkeypatch):
    from app.core.config import settings
    from app.middleware import RATE_LIMIT_POLICY

    huge = {"name": "Too big", "prompt_template": "Hi.", "description": "x" * (2 * 1024 * 1024)}
    response = await client.post("/api/v1/personas", json=huge, headers=auth_headers)
    assert response.status_code == 413, response.text
    assert response.json()["detail"]["code"] == "payload_too_large"

    await _enable(db)
    RATE_LIMIT_POLICY.counter.clear()
    monkeypatch.setattr(settings, "ratelimit_enabled", True)
    monkeypatch.setattr(settings, "ratelimit_persona_writes", 1)
    first = await client.post(
        "/api/v1/personas",
        json={"name": "Rate one", "prompt_template": "Hi."},
        headers=auth_headers,
    )
    assert first.status_code == 201, first.text
    second = await client.post(
        "/api/v1/personas",
        json={"name": "Rate two", "prompt_template": "Hi."},
        headers=auth_headers,
    )
    assert second.status_code == 429, second.text
    assert second.json()["detail"]["code"] == "rate_limited"
