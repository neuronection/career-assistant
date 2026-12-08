"""Plan 229 S0.7 — CAS writes and read-only reads."""

import uuid
from datetime import date

from app.models.cv_synth_model import CvSynthItem
from app.models.experience_model import ExperienceItem


def _uid(headers) -> uuid.UUID:
    import base64
    import json

    token = headers["Authorization"].split(" ", 1)[1]
    return uuid.UUID(str(json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))["sub"]))


async def _item(db, user_id) -> ExperienceItem:
    item = ExperienceItem(
        user_id=user_id,
        kind="internship",
        title="Backend Intern",
        org_name="Acme",
        start=date(2024, 6, 1),
        description="Built QA tooling",
        status="active",
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return item


async def _cv(client, headers) -> dict:
    created = await client.post(
        "/api/v1/cv", json={"title": "CAS CV", "kind": "resume"}, headers=headers
    )
    assert created.status_code == 201, created.text
    return created.json()


async def test_cas_race_returns_one_409_with_the_current_document(client, db, auth_headers):
    cv = await _cv(client, auth_headers)
    expected = cv["updated_at"]

    first = await client.patch(
        f"/api/v1/cv/{cv['id']}",
        json={"title": "First writer", "expected_updated_at": expected},
        headers=auth_headers,
    )
    assert first.status_code == 200, first.text
    assert first.json()["title"] == "First writer"
    assert first.json()["updated_at"] != expected, "the response carries the new token"

    second = await client.patch(
        f"/api/v1/cv/{cv['id']}",
        json={"title": "Second writer", "expected_updated_at": expected},
        headers=auth_headers,
    )
    assert second.status_code == 409, second.text
    detail = second.json()["detail"]
    assert detail["message"]
    assert detail["current"]["title"] == "First writer"

    third = await client.patch(
        f"/api/v1/cv/{cv['id']}",
        json={"title": "Third writer", "expected_updated_at": first.json()["updated_at"]},
        headers=auth_headers,
    )
    assert third.status_code == 200, third.text
    assert third.json()["title"] == "Third writer"


async def test_preview_and_status_are_read_only_until_compile(client, db, auth_headers):
    uid = _uid(auth_headers)
    item = await _item(db, uid)
    variant = await client.post(
        "/api/v1/cv/synth",
        json={
            "refs": [{"source_key": "experience", "item_id": str(item.id)}],
            "payload": {"description": "Starred text"},
            "voice": {"language": "en"},
        },
        headers=auth_headers,
    )
    assert variant.status_code == 201, variant.text
    variant_id = variant.json()["id"]
    cv = await _cv(client, auth_headers)
    pinned = await client.put(
        f"/api/v1/cv/{cv['id']}/context/pin",
        json={
            "source_key": "experience",
            "item_id": str(item.id),
            "synth_id": variant_id,
        },
        headers=auth_headers,
    )
    assert pinned.status_code == 200, pinned.text

    row = await db.get(CvSynthItem, uuid.UUID(variant_id))
    assert row.last_used_at is None

    assert (
        await client.get(f"/api/v1/cv/{cv['id']}/context/status", headers=auth_headers)
    ).status_code == 200
    assert (
        await client.post(f"/api/v1/cv/{cv['id']}/preview", json={}, headers=auth_headers)
    ).status_code == 200
    assert (await client.get(f"/api/v1/cv/{cv['id']}", headers=auth_headers)).status_code == 200
    await db.refresh(row)
    assert row.last_used_at is None, "reads must not stamp last_used_at"

    compiled = await client.post(f"/api/v1/cv/{cv['id']}/compile", headers=auth_headers)
    assert compiled.status_code == 201, compiled.text
    await db.refresh(row)
    assert row.last_used_at is not None, "compile is a use"


async def test_working_content_merge_preserves_unknown_keys(client, db, auth_headers):
    cv = await _cv(client, auth_headers)
    blocks = [
        {"kind": "header"},
        {"kind": "custom_text", "props": {"title": "Note", "text": "Hello"}},
    ]
    first = await client.patch(
        f"/api/v1/cv/{cv['id']}",
        json={"working_content": {"blocks": blocks}},
        headers=auth_headers,
    )
    assert first.status_code == 200, first.text

    second = await client.patch(
        f"/api/v1/cv/{cv['id']}",
        json={"working_content": {"generated_by": "ai", "run_id": "run-9"}},
        headers=auth_headers,
    )
    assert second.status_code == 200, second.text
    working = second.json()["working_content"]
    assert working["blocks"] == blocks, "an omitted blocks key never erases stored blocks"
    assert working["generated_by"] == "ai"
    assert working["run_id"] == "run-9"
    assert working.get("overrides", {}) == {}
