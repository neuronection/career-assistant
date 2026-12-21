"""Career's read-only family user-profile envelope (plan 85, §5.2/§7.3).

`GET /api/v1/me/profile` maps the account identity plus the user's
**Default** profile onto the vendored `user-profile.schema.json` envelope.
These tests pin the mapping, the vendored schema, and the deliberate
header behaviour: no `X-Profile-Id`, a foreign one, and an active profile
different from Default all return the caller's own Default envelope — a
future accidental `get_profile_id`/`ensure_default_profile` would fail
here. There is no PATCH and nothing is written on GET.
"""

import json
from datetime import datetime
from pathlib import Path

import jsonschema

from tests.conftest import (
    auth_kit,
    register_user,
    user_id_from_headers,
)

REPO = Path(__file__).resolve().parents[2]
SCHEMA = json.loads((REPO / "contracts" / "user-profile.schema.json").read_text(encoding="utf-8"))


def _validate(doc: dict) -> None:
    jsonschema.Draft202012Validator(SCHEMA).validate(doc)


def _strip_profile(headers: dict) -> dict:
    return {k: v for k, v in headers.items() if k.lower() != "x-profile-id"}


async def _set_basics(client, headers: dict, **basics) -> None:
    response = await client.put("/api/v1/profile", json={"basics": basics}, headers=headers)
    assert response.status_code == 200, response.text


async def _get_envelope(client, headers: dict) -> dict:
    response = await client.get("/api/v1/me/profile", headers=headers)
    assert response.status_code == 200, response.text
    doc = response.json()
    _validate(doc)
    return doc


def _tiny_png() -> bytes:
    import io

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (16, 16), (40, 120, 200)).save(buffer, format="PNG")
    return buffer.getvalue()


async def _upload_photo(client, headers: dict, *, content_type: str = "image/png") -> str:
    import io

    response = await client.put(
        "/api/v1/me/photo",
        files={"file": ("avatar.png", io.BytesIO(_tiny_png()), content_type)},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()["document_id"]


async def test_default_profile_maps_to_contract(client, auth_headers):
    links = [
        {"kind": "github", "url": "HTTPS://github.com/samrivera", "label": "GitHub"},
        {"kind": "linkedin", "url": "https://www.linkedin.com/in/samrivera", "label": ""},
    ]
    await _set_basics(
        client,
        auth_headers,
        full_name="Sam Rivera",
        headline="Backend engineer moving into platform work.",
        timezone="Europe/Athens",
        links=links,
    )

    response = await client.get("/api/v1/me/profile", headers=auth_headers)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    doc = response.json()
    _validate(doc)

    profile_id = auth_headers["X-Profile-Id"]
    assert doc["schemaVersion"] == 1
    assert doc["userId"] == user_id_from_headers(auth_headers)
    assert doc["email"] == "student@example.com"
    assert doc["displayName"] == "Sam Rivera"
    assert doc["fullName"] == "Sam Rivera"
    assert doc["avatarUrl"] is None
    assert doc["bio"] == "Backend engineer moving into platform work."
    assert doc["timezone"] == "Europe/Athens"
    assert doc["links"] == links
    assert doc["details"] == {
        "schemaVersion": 1,
        "product": "career",
        "profileId": profile_id,
    }
    # ISO 8601 date-time, timezone-aware (`...Z`/offset).
    datetime.fromisoformat(doc["updatedAt"].replace("Z", "+00:00"))

    # The rich write surface is untouched by the read-only mapping.
    rich = await client.get("/api/v1/profile", headers=auth_headers)
    assert rich.status_code == 200, rich.text
    assert rich.json()["basics"]["full_name"] == "Sam Rivera"
    assert rich.json()["basics"]["headline"] == doc["bio"]


async def test_header_matrix_always_returns_the_default_profile(client, auth_headers):
    await _set_basics(
        client,
        auth_headers,
        full_name="Default Name",
        headline="default bio",
        timezone="UTC",
    )
    default_id = auth_headers["X-Profile-Id"]
    baseline = await _get_envelope(client, auth_headers)

    # No X-Profile-Id: /me is profile-binding exempt, so this is a 200.
    no_header = await _get_envelope(client, _strip_profile(auth_headers))
    assert no_header["details"]["profileId"] == default_id
    assert no_header["userId"] == baseline["userId"]

    # A foreign header is ignored (exempt path), never a 400/403.
    foreign = await register_user(client, "foreign-envelope@example.com")
    foreign_headers = {**auth_headers, "X-Profile-Id": foreign["X-Profile-Id"]}
    foreign_doc = await _get_envelope(client, foreign_headers)
    assert foreign_doc["details"]["profileId"] == default_id
    assert foreign_doc["userId"] == baseline["userId"]

    # An owned non-Default profile bound via the header must not leak in:
    # the envelope still reads the Default row (not the active profile).
    created = await client.post("/api/v1/profiles", json={"name": "Active"}, headers=auth_headers)
    assert created.status_code == 201, created.text
    active_id = created.json()["id"]
    active_headers = {**auth_headers, "X-Profile-Id": active_id}
    await _set_basics(
        client,
        active_headers,
        full_name="Active Name",
        headline="active bio",
        timezone="UTC",
    )
    active_doc = await _get_envelope(client, active_headers)
    assert active_doc["details"]["profileId"] == default_id
    assert active_doc["details"]["profileId"] != active_id
    assert active_doc["displayName"] == "Default Name"
    assert active_doc["bio"] == "default bio"


async def test_blank_full_name_falls_back_to_email_local_part(client):
    headers = await register_user(client, "blank.name@example.com", full_name="")
    doc = await _get_envelope(client, headers)
    assert doc["fullName"] == ""
    assert doc["displayName"] == "blank.name"
    assert doc["displayName"]  # the schema's minLength: 1


async def test_new_profile_without_zone_serves_null_not_utc(client):
    """A fresh profile has no chosen zone: the envelope must not invent UTC."""
    headers = await register_user(client, "no.zone@example.com")
    doc = await _get_envelope(client, headers)
    assert doc["timezone"] is None

    rich = await client.get("/api/v1/profile", headers=headers)
    assert rich.status_code == 200, rich.text
    assert rich.json()["basics"]["timezone"] is None


async def test_stored_utc_is_served_unchanged(client, auth_headers):
    """An explicitly stored "UTC" is a choice, not an unset default."""
    await _set_basics(client, auth_headers, full_name="Utc User", timezone="UTC")
    doc = await _get_envelope(client, auth_headers)
    assert doc["timezone"] == "UTC"


async def test_partial_basics_write_preserves_stored_zone(client, auth_headers):
    await _set_basics(client, auth_headers, timezone="Europe/Athens")

    # A save from a surface that omits timezone must not wipe the choice.
    response = await client.put(
        "/api/v1/profile",
        json={"basics": {"headline": "Edited elsewhere"}},
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["basics"]["timezone"] == "Europe/Athens"


async def test_explicit_null_clears_stored_zone(client, auth_headers):
    await _set_basics(client, auth_headers, timezone="Europe/Athens")

    response = await client.put(
        "/api/v1/profile",
        json={"basics": {"timezone": None}},
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["basics"]["timezone"] is None
    doc = await _get_envelope(client, auth_headers)
    assert doc["timezone"] is None


async def test_missing_default_profile_falls_back_without_writing(client, auth_headers, db):
    from uuid import UUID

    from sqlalchemy import delete, select

    from app.models.user_model import Profile

    await db.execute(delete(Profile).where(Profile.id == UUID(auth_headers["X-Profile-Id"])))
    await db.commit()

    doc = await _get_envelope(client, auth_headers)
    # Data-bug fallback: the account identity in memory, no profile detail.
    assert doc["displayName"] == "Test Student"
    assert doc["fullName"] == "Test Student"
    assert doc["avatarUrl"] is None
    assert doc["bio"] == ""
    assert doc["timezone"] is None
    assert doc["links"] == []
    assert "profileId" not in doc["details"]
    # Nothing was provisioned from the read.
    user_id = UUID(user_id_from_headers(auth_headers))
    assert (await db.scalar(select(Profile).where(Profile.user_id == user_id))) is None


async def test_missing_default_fallback_timestamp_is_stable_across_failed_login(
    client, auth_headers, db
):
    from uuid import UUID

    from sqlalchemy import delete, select

    from app.models.user_model import Profile, User

    user_id = UUID(user_id_from_headers(auth_headers))
    await db.execute(delete(Profile).where(Profile.id == UUID(auth_headers["X-Profile-Id"])))
    await db.commit()

    user_row = (await db.execute(select(User).where(User.id == user_id))).scalars().one()
    before = await _get_envelope(client, auth_headers)
    assert before["avatarUrl"] is None
    fallback_at = datetime.fromisoformat(before["updatedAt"].replace("Z", "+00:00"))
    assert fallback_at == user_row.created_at

    updated_before = user_row.updated_at
    auth_kit().users.set_login_failures(str(user_id), 1, None)
    await db.refresh(user_row)
    # Precondition: the login-failure write moves users.updated_at; the
    # missing-Default fallback must not follow it.
    assert user_row.updated_at != updated_before
    after = await _get_envelope(client, auth_headers)
    assert after["updatedAt"] == before["updatedAt"]
    assert after["details"] == before["details"]
    assert after["avatarUrl"] is None


async def test_legacy_basics_are_projected_into_tightened_schema(client, auth_headers, db):
    """Dirty stored basics are sanitized to the tightened family envelope."""
    from uuid import UUID

    from app.models.user_model import Profile

    profile = await db.get(Profile, UUID(auth_headers["X-Profile-Id"]))
    profile.basics = {
        "full_name": "X" * 300,
        "headline": "B" * 2500,
        "timezone": "UTC+02:00",
        "links": [{"kind": "other", "url": "ftp://example.com/x", "label": "FTP"}],
    }
    await db.commit()

    doc = await _get_envelope(client, auth_headers)
    assert doc["displayName"] == "X" * 160
    assert doc["fullName"] == "X" * 200
    assert doc["bio"] == "B" * 2000
    assert doc["timezone"] is None
    assert doc["links"] == []
    assert doc["avatarUrl"] is None


async def test_failed_login_does_not_move_updated_at(client, auth_headers):
    before = await _get_envelope(client, auth_headers)
    # Login-failure bookkeeping writes users.updated_at and nothing on the
    # profile row; the envelope must keep the Default profile timestamp.
    auth_kit().users.set_login_failures(user_id_from_headers(auth_headers), 1, None)
    after = await _get_envelope(client, auth_headers)
    assert after["updatedAt"] == before["updatedAt"]
    assert after["details"] == before["details"]
    assert after["avatarUrl"] is None


async def test_no_patch_surface(client, auth_headers):
    response = await client.patch(
        "/api/v1/me/profile",
        json={"displayName": "Nope"},
        headers=auth_headers,
    )
    # Career's envelope is read-only: no PATCH route is registered.
    assert response.status_code in {404, 405}, response.text


async def test_default_photo_populates_schema_valid_avatar_url(client, auth_headers):
    import io

    from PIL import Image

    doc_id = await _upload_photo(client, auth_headers)
    doc = await _get_envelope(client, auth_headers)
    assert doc["avatarUrl"] == f"/api/v1/me/profile/avatar?v={doc_id[:8]}"
    _validate(doc)
    served = await client.get(doc["avatarUrl"], headers=auth_headers)
    assert served.status_code == 200, served.text
    assert served.headers["content-type"] == "image/png"
    with Image.open(io.BytesIO(served.content)) as image:
        assert image.format == "PNG"


async def test_avatar_url_requires_owned_photo_document(client, auth_headers, db):
    from uuid import UUID

    from app.models.document_model import Document
    from app.models.enums import DocumentKind
    from app.models.user_model import Profile
    from tests.conftest import user_id_from_headers

    user_id = UUID(user_id_from_headers(auth_headers))
    profile = await db.get(Profile, UUID(auth_headers["X-Profile-Id"]))
    wrong_kind = Document(
        user_id=user_id,
        kind=DocumentKind.CV.value,
        filename="cv.pdf",
        mime="application/pdf",
        size_bytes=1,
        status="ready",
        error="",
    )
    db.add(wrong_kind)
    await db.commit()
    profile.photo_document_id = wrong_kind.id
    await db.commit()
    doc = await _get_envelope(client, auth_headers)
    assert doc["avatarUrl"] is None

    foreign = await register_user(client, "avatar-envelope-foreign@example.com")
    foreign_doc_id = await _upload_photo(client, foreign)
    profile = await db.get(Profile, UUID(auth_headers["X-Profile-Id"]))
    profile.photo_document_id = UUID(foreign_doc_id)
    await db.commit()
    doc = await _get_envelope(client, auth_headers)
    assert doc["avatarUrl"] is None
    assert foreign_doc_id[:8] not in json.dumps(doc)


async def test_active_profile_photo_does_not_leak_into_default_envelope(client, auth_headers):
    created = await client.post("/api/v1/profiles", json={"name": "Active"}, headers=auth_headers)
    assert created.status_code == 201, created.text
    active_headers = {**auth_headers, "X-Profile-Id": created.json()["id"]}
    await _upload_photo(client, active_headers)

    doc = await _get_envelope(client, auth_headers)
    assert doc["avatarUrl"] is None
    active_doc = await _get_envelope(client, active_headers)
    assert active_doc["avatarUrl"] is None
    missing = await client.get("/api/v1/me/profile/avatar", headers=active_headers)
    assert missing.status_code == 404, missing.text


async def test_unset_photo_returns_null_avatar_and_keeps_timestamp(client, auth_headers):
    await _upload_photo(client, auth_headers)
    with_photo = await _get_envelope(client, auth_headers)
    assert with_photo["avatarUrl"] is not None

    cleared = await client.delete("/api/v1/me/photo", headers=auth_headers)
    assert cleared.status_code == 204, cleared.text
    without = await _get_envelope(client, auth_headers)
    assert without["avatarUrl"] is None
    assert without["details"] == with_photo["details"]
    before_at = datetime.fromisoformat(with_photo["updatedAt"].replace("Z", "+00:00"))
    after_at = datetime.fromisoformat(without["updatedAt"].replace("Z", "+00:00"))
    assert after_at.tzinfo is not None
    assert after_at >= before_at
