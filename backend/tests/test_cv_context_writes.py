"""Plan 229 S0.5 — context writes never erase pins or the other dimension."""

import uuid
from datetime import date

from app.models.experience_model import ExperienceItem


async def _item(db, user_id, title="Backend Intern", start=date(2024, 6, 1)):
    item = ExperienceItem(
        user_id=user_id,
        kind="internship",
        title=title,
        org_name="Sample Corp",
        start=start,
        end=date(2024, 9, 1),
        description="Built QA tooling",
        status="active",
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return item


def _uid_of(headers) -> uuid.UUID:
    import base64
    import json

    token = headers["Authorization"].split(" ", 1)[1]
    return uuid.UUID(str(json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))["sub"]))


async def _cv(client, headers) -> dict:
    created = await client.post(
        "/api/v1/cv", json={"title": "Main", "kind": "resume"}, headers=headers
    )
    assert created.status_code == 201, created.text
    return created.json()


async def _variant(client, headers, item, text="Pinned text") -> dict:
    created = await client.post(
        "/api/v1/cv/synth",
        json={
            "refs": [{"source_key": "experience", "item_id": str(item.id)}],
            "payload": {"description": text},
            "voice": {"language": "en"},
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    return created.json()


async def _pin(client, headers, cv, item, variant) -> None:
    pinned = await client.put(
        f"/api/v1/cv/{cv['id']}/context/pin",
        json={
            "source_key": "experience",
            "item_id": str(item.id),
            "synth_id": str(variant["id"]),
        },
        headers=headers,
    )
    assert pinned.status_code == 200, pinned.text


async def _context(client, headers, cv) -> dict:
    response = await client.get(f"/api/v1/cv/{cv['id']}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["context"]


async def test_pins_survive_two_context_puts(client, db, auth_headers):
    uid = _uid_of(auth_headers)
    item = await _item(db, uid)
    variant = await _variant(client, auth_headers, item)
    cv = await _cv(client, auth_headers)
    await _pin(client, auth_headers, cv, item, variant)

    first = await client.put(
        f"/api/v1/cv/{cv['id']}/context",
        json={
            "mode": "custom",
            "include": [{"source_key": "experience", "item_id": str(item.id)}],
            "exclude": [],
        },
        headers=auth_headers,
    )
    assert first.status_code == 200, first.text
    assert first.json()["context"]["synth_pins"] == {f"experience:{item.id}": variant["id"]}

    second = await client.put(
        f"/api/v1/cv/{cv['id']}/context",
        json={"mode": "all", "include": [], "exclude": []},
        headers=auth_headers,
    )
    assert second.status_code == 200, second.text
    assert second.json()["context"]["synth_pins"] == {f"experience:{item.id}": variant["id"]}


async def test_patch_context_cannot_erase_pins(client, db, auth_headers):
    uid = _uid_of(auth_headers)
    item = await _item(db, uid)
    variant = await _variant(client, auth_headers, item)
    cv = await _cv(client, auth_headers)
    await _pin(client, auth_headers, cv, item, variant)

    patched = await client.patch(
        f"/api/v1/cv/{cv['id']}",
        json={
            "context": {
                "mode": "all",
                "include": [],
                "exclude": [],
                "synth_pins": {},
            }
        },
        headers=auth_headers,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["context"]["synth_pins"] == {f"experience:{item.id}": variant["id"]}


async def test_per_mode_item_toggle(client, db, auth_headers):
    uid = _uid_of(auth_headers)
    item_a = await _item(db, uid, title="A")
    item_b = await _item(db, uid, title="B", start=date(2025, 1, 1))
    cv = await _cv(client, auth_headers)

    async def toggle(item, included):
        response = await client.put(
            f"/api/v1/cv/{cv['id']}/context/item",
            json={
                "source_key": "experience",
                "item_id": str(item.id),
                "included": included,
            },
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        return response.json()["context"]

    # mode all: exclusion toggles.
    context = await toggle(item_a, False)
    assert context["mode"] == "all"
    assert context["exclude"] == [{"source_key": "experience", "item_id": str(item_a.id)}]
    context = await toggle(item_a, True)
    assert context["exclude"] == []

    # mode none: inclusion toggles.
    set_none = await client.put(
        f"/api/v1/cv/{cv['id']}/context",
        json={
            "mode": "none",
            "include": [{"source_key": "experience", "item_id": str(item_a.id)}],
            "exclude": [],
        },
        headers=auth_headers,
    )
    assert set_none.status_code == 200, set_none.text
    context = await toggle(item_b, True)
    assert {ref["item_id"] for ref in context["include"]} == {str(item_a.id), str(item_b.id)}
    context = await toggle(item_b, False)
    assert {ref["item_id"] for ref in context["include"]} == {str(item_a.id)}

    # custom: inclusion adds to include and removes from exclude.
    set_custom = await client.put(
        f"/api/v1/cv/{cv['id']}/context",
        json={
            "mode": "custom",
            "include": [{"source_key": "experience", "item_id": str(item_a.id)}],
            "exclude": [{"source_key": "experience", "item_id": str(item_b.id)}],
        },
        headers=auth_headers,
    )
    assert set_custom.status_code == 200, set_custom.text
    context = await toggle(item_b, True)
    assert str(item_b.id) in {ref["item_id"] for ref in context["include"]}
    assert str(item_b.id) not in {ref["item_id"] for ref in context["exclude"]}


async def test_empty_selection_is_rejected(client, db, auth_headers):
    user_id = _uid_of(auth_headers)
    await _item(db, user_id)
    cv = await _cv(client, auth_headers)
    response = await client.put(
        f"/api/v1/cv/{cv['id']}/context",
        json={"mode": "custom", "include": [], "exclude": []},
        headers=auth_headers,
    )
    assert response.status_code == 400, response.text
    assert "empty" in response.text


async def test_unknown_item_toggle_is_rejected(client, db, auth_headers):
    user_id = _uid_of(auth_headers)
    await _item(db, user_id)
    cv = await _cv(client, auth_headers)
    response = await client.put(
        f"/api/v1/cv/{cv['id']}/context/item",
        json={
            "source_key": "experience",
            "item_id": str(uuid.uuid4()),
            "included": False,
        },
        headers=auth_headers,
    )
    assert response.status_code == 400, response.text


async def test_preloaded_cv_refreshes_under_the_lock(db, auth_headers):
    """A pre-loaded CV must not overwrite a pin committed by another writer."""
    from datetime import UTC, datetime

    from sqlalchemy import update

    from app.models.cv_model import CvDocument
    from app.schemas.cv import CvContextSelection, CvDocumentCreate
    from app.services.cv.cv_service import CvService

    user_id = _uid_of(auth_headers)
    item = await _item(db, user_id)
    cv = await CvService(db).create(user_id, CvDocumentCreate(title="Preload CAS"))
    cv_id = cv.id
    stale = await CvService(db).get_owned(cv_id, user_id)
    assert stale.context.get("synth_pins") == {}

    pin_a = {"experience:preexisting": str(uuid.uuid4())}
    committed = CvContextSelection(mode="all", include=[], exclude=[], synth_pins=pin_a).model_dump(
        mode="json"
    )
    await db.execute(
        update(CvDocument)
        .where(CvDocument.id == cv_id)
        .values(context=committed, updated_at=datetime.now(UTC))
        .execution_options(synchronize_session=False)
    )
    await db.commit()
    assert stale.context.get("synth_pins") == {}, "the identity map is still stale"

    pin_key = f"experience:{item.id}"

    async def add_pin(current):
        selection = CvContextSelection.model_validate(current.context or {})
        selection.synth_pins = {**selection.synth_pins, pin_key: str(uuid.uuid4())}
        return {"context": selection.model_dump(mode="json")}

    await CvService(db).mutate_locked_state(cv_id, user_id, add_pin)
    fresh = await CvService(db).get_owned(cv_id, user_id)
    pins = fresh.context["synth_pins"]
    assert pins["experience:preexisting"] == pin_a["experience:preexisting"]
    assert pin_key in pins
    assert len(pins) == 2


async def test_context_writers_are_cas_serialized(db, auth_headers):
    from app.core.errors import ConflictError
    from app.schemas.cv import CvContextRef, CvContextSelection, CvDocumentCreate
    from app.services.cv.cv_service import CvService

    user_id = _uid_of(auth_headers)
    item = await _item(db, user_id)
    item_id = str(item.id)
    cv = await CvService(db).create(user_id, CvDocumentCreate(title="CAS context"))
    cv_id = cv.id
    token = cv.updated_at
    pin_key = f"experience:{item_id}"

    async def pin_writer(current):
        selection = CvContextSelection.model_validate(current.context or {})
        selection.synth_pins = {**selection.synth_pins, pin_key: str(uuid.uuid4())}
        return {"context": selection.model_dump(mode="json")}

    async def item_writer(current):
        selection = CvContextSelection.model_validate(current.context or {})
        selection.exclude = [CvContextRef(source_key="experience", item_id=item_id)]
        return {"context": selection.model_dump(mode="json")}

    first = await CvService(db).mutate_locked_state(cv_id, user_id, pin_writer)
    fresh_token = first.updated_at
    assert fresh_token != token

    try:
        await CvService(db).mutate_locked_state(
            cv_id, user_id, item_writer, expected_updated_at=token
        )
    except ConflictError:
        pass
    else:
        raise AssertionError("a stale context writer must be refused")

    await CvService(db).mutate_locked_state(
        cv_id, user_id, item_writer, expected_updated_at=fresh_token
    )
    fresh = await CvService(db).get_owned(cv_id, user_id)
    assert fresh.context["synth_pins"].get(pin_key)
    assert fresh.context["exclude"] == [{"source_key": "experience", "item_id": item_id}]
