"""Career's thin account avatar route (plan 86b).

`GET /api/v1/me/profile/avatar` serves only the session user's owned
**Default**-profile photo document. `/me/photo` stores the original bytes
with the client-declared MIME, so the read route re-sniffs and decode-checks
before serving inline with a sniffed type, cache headers, ETag and 304.
Every unsafe/missing/foreign case is the same hidden 404.
"""

from __future__ import annotations

import io
import struct
import zlib
from uuid import UUID

import pytest
from PIL import Image
from sqlalchemy import delete, select

from app.models.document_model import Document
from app.models.enums import DocumentKind, DocumentStatus
from app.models.user_model import Profile
from app.services.profile.document_storage import DocumentStorage, document_storage
from tests.conftest import (
    auth_kit,
    decode_session_token,
    register_user,
    user_id_from_headers,
)

AVATAR_PATH = "/api/v1/me/profile/avatar"


def _png(color: tuple[int, int, int] = (40, 120, 200)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (16, 16), color).save(buffer, format="PNG")
    return buffer.getvalue()


def _image(kind: str = "png", *, color: tuple[int, int, int] = (40, 120, 200)) -> bytes:
    buffer = io.BytesIO()
    if kind == "jpeg":
        Image.new("RGB", (16, 16), color).save(buffer, format="JPEG", quality=90)
    elif kind == "webp":
        Image.new("RGB", (16, 16), color).save(buffer, format="WEBP", quality=90)
    elif kind == "gif":
        Image.new("P", (16, 16), 1).save(buffer, format="GIF")
    else:
        Image.new("RGB", (16, 16), color).save(buffer, format="PNG")
    return buffer.getvalue()


def _animated_webp() -> bytes:
    images = [Image.new("RGB", (16, 16), color) for color in ((255, 0, 0), (0, 0, 255))]
    buffer = io.BytesIO()
    images[0].save(
        buffer,
        format="WEBP",
        save_all=True,
        append_images=images[1:],
        duration=50,
        loop=0,
    )
    return buffer.getvalue()


def _png_bomb() -> bytes:
    raw = bytearray(_png())
    raw[16:20] = struct.pack(">I", 50_000)
    raw[20:24] = struct.pack(">I", 50_000)
    crc = zlib.crc32(bytes(raw[12:29])) & 0xFFFFFFFF
    raw[29:33] = struct.pack(">I", crc)
    return bytes(raw)


def _strip_profile(headers: dict) -> dict:
    return {key: value for key, value in headers.items() if key.lower() != "x-profile-id"}


async def _upload(
    client,
    headers: dict,
    raw: bytes,
    *,
    filename: str = "avatar.png",
    content_type: str = "image/png",
):
    return await client.put(
        "/api/v1/me/photo",
        files={"file": (filename, io.BytesIO(raw), content_type)},
        headers=headers,
    )


async def _upload_ok(
    client,
    headers: dict,
    raw: bytes,
    *,
    filename: str = "avatar.png",
    content_type: str = "image/png",
) -> str:
    response = await _upload(client, headers, raw, filename=filename, content_type=content_type)
    assert response.status_code == 200, response.text
    return response.json()["document_id"]


async def _default_profile(db, headers: dict) -> Profile | None:
    rows = await db.execute(
        select(Profile).where(
            Profile.user_id == UUID(user_id_from_headers(headers)),
            Profile.is_default.is_(True),
        )
    )
    return rows.scalars().first()


async def _seed_document(
    db,
    headers: dict,
    raw: bytes,
    *,
    kind: str = DocumentKind.PHOTO.value,
    filename: str = "seeded.png",
) -> Document:
    document = Document(
        user_id=UUID(user_id_from_headers(headers)),
        kind=kind,
        filename=filename,
        mime="image/png",
        size_bytes=len(raw),
        page_count=0,
        status=DocumentStatus.READY.value,
        error="",
    )
    db.add(document)
    await db.flush()
    document.object_key = await document_storage().aput_document(document, raw)
    await db.commit()
    return document


async def _set_photo(db, headers: dict, document_id) -> None:
    profile = await _default_profile(db, headers)
    assert profile is not None
    profile.photo_document_id = document_id
    await db.commit()


async def test_valid_formats_serve_sniffed_headers_etag_304_and_ignore_v(client, auth_headers):
    cases = (
        ("png", "image/png", "image/jpeg", "photo.png"),
        ("jpeg", "image/jpeg", "image/png", "photo.jpg"),
        ("webp", "image/webp", "image/png", "photo.webp"),
    )
    previous_etag: str | None = None
    for kind, expected_mime, declared_mime, filename in cases:
        raw = _image(kind)
        # A spoofed client MIME is stored as given by /me/photo; the avatar
        # route must ignore it and serve the sniffed type.
        document_id = await _upload_ok(
            client,
            auth_headers,
            raw,
            filename=filename,
            content_type=declared_mime,
        )
        response = await client.get(AVATAR_PATH, headers=auth_headers)
        assert response.status_code == 200, response.text
        assert response.content == raw
        assert response.headers["content-type"] == expected_mime
        assert response.headers["content-disposition"] == "inline"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["cache-control"] == "private, max-age=300"
        assert "cookie" in response.headers["vary"].lower()
        etag = response.headers["etag"]
        assert etag.startswith('"') and etag.endswith('"')
        assert document_id in etag
        assert "location" not in response.headers
        if previous_etag is not None:
            assert etag != previous_etag
        previous_etag = etag

        not_modified = await client.get(
            AVATAR_PATH, headers={**auth_headers, "If-None-Match": etag}
        )
        assert not_modified.status_code == 304, not_modified.text
        assert not_modified.content == b""
        assert not_modified.headers["etag"] == etag
        assert not_modified.headers["cache-control"] == "private, max-age=300"
        assert "cookie" in not_modified.headers["vary"].lower()

        cache_busted = await client.get(f"{AVATAR_PATH}?v=deadbeef", headers=auth_headers)
        assert cache_busted.status_code == 200, cache_busted.text
        assert cache_busted.content == raw
        assert cache_busted.headers["etag"] == etag

        weak_match = await client.get(
            AVATAR_PATH, headers={**auth_headers, "If-None-Match": f"W/{etag}"}
        )
        assert weak_match.status_code == 304
        assert weak_match.content == b""

        mismatch = await client.get(
            AVATAR_PATH, headers={**auth_headers, "If-None-Match": '"stale-etag"'}
        )
        assert mismatch.status_code == 200, mismatch.text
        assert mismatch.content == raw


async def test_avatar_get_is_csrf_exempt_for_cookie_sessions(client, auth_headers):
    raw = _png((5, 6, 7))
    await _upload_ok(client, auth_headers, raw)
    # Cookie session with no X-CSRF-Token header: safe GET must still work.
    response = await client.get(AVATAR_PATH, headers={"Cookie": auth_headers["Cookie"]})
    assert response.status_code == 200, response.text
    assert response.content == raw


async def test_avatar_requires_authenticated_session(client, auth_headers):
    await _upload_ok(client, auth_headers, _png())

    anonymous = await client.get(AVATAR_PATH)
    assert anonymous.status_code == 401, anonymous.text
    malformed = await client.get(AVATAR_PATH, headers={"Authorization": "Bearer garbage"})
    assert malformed.status_code == 401, malformed.text

    kit = auth_kit()
    user_id, ver = decode_session_token(auth_headers["Authorization"].split(" ", 1)[1])
    expired = kit_token(
        kit,
        kind="session",
        sub=str(user_id),
        ver=ver,
        ttl_seconds=-60,
    )
    expired_response = await client.get(AVATAR_PATH, headers={"Authorization": f"Bearer {expired}"})
    assert expired_response.status_code == 401, expired_response.text


def kit_token(kit, *, kind: str, sub: str, ver: int, ttl_seconds: int) -> str:
    from nx_auth.tokens import AuthMode, TokenKind, mint_token

    return mint_token(
        kit.ring,
        kit.config,
        kind=TokenKind.SESSION if kind == "session" else TokenKind.REFRESH,
        sub=sub,
        ver=ver,
        auth_mode=AuthMode.PASSWORD,
        ttl_seconds=ttl_seconds,
    )


async def test_avatar_resolves_default_profile_ignoring_active_and_headers(client, auth_headers):
    default_bytes = _png((10, 20, 30))
    active_bytes = _png((200, 100, 50))
    await _upload_ok(client, auth_headers, default_bytes)

    created = await client.post("/api/v1/profiles", json={"name": "Active"}, headers=auth_headers)
    assert created.status_code == 201, created.text
    active_id = created.json()["id"]
    active_headers = {**auth_headers, "X-Profile-Id": active_id}
    active_doc = await _upload_ok(client, active_headers, active_bytes)

    foreign = await register_user(client, "avatar-foreign-header@example.com")
    foreign_headers = {**auth_headers, "X-Profile-Id": foreign["X-Profile-Id"]}
    for headers in (
        auth_headers,
        active_headers,
        _strip_profile(auth_headers),
        foreign_headers,
    ):
        response = await client.get(AVATAR_PATH, headers=headers)
        assert response.status_code == 200, response.text
        assert response.content == default_bytes

    # Query parameters are decorative and never select a document/profile/user.
    foreign_user_id = user_id_from_headers(auth_headers)
    params = (
        f"?v=ignored&document_id={active_doc}&profile_id={active_id}"
        f"&user_id={foreign_user_id}&hash={active_doc}"
    )
    tuned = await client.get(AVATAR_PATH + params, headers=active_headers)
    assert tuned.status_code == 200, tuned.text
    assert tuned.content == default_bytes


async def test_avatar_without_default_photo_is_hidden_404_even_with_active_photo(
    client, auth_headers
):
    created = await client.post("/api/v1/profiles", json={"name": "Active"}, headers=auth_headers)
    assert created.status_code == 201, created.text
    active_headers = {**auth_headers, "X-Profile-Id": created.json()["id"]}
    await _upload_ok(client, active_headers, _png())

    for headers in (auth_headers, active_headers, _strip_profile(auth_headers)):
        response = await client.get(AVATAR_PATH, headers=headers)
        assert response.status_code == 404, response.text
        assert response.json() == {"detail": "Avatar not found"}


@pytest.mark.parametrize(
    "case",
    ["text", "svg", "gif", "corrupt", "bomb", "animated-webp", "empty"],
)
async def test_invalid_stored_photo_bytes_are_hidden_404(client, auth_headers, case):
    payloads = {
        "text": (b"not an image", "image/png", "x.png"),
        "svg": (
            b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>",
            "image/png",
            "x.svg",
        ),
        "gif": (_image("gif"), "image/png", "x.gif"),
        "corrupt": (b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, "image/png", "x.png"),
        "bomb": (_png_bomb(), "image/png", "bomb.png"),
        "animated-webp": (_animated_webp(), "image/webp", "animated.webp"),
        "empty": (b"", "image/png", "empty.png"),
    }
    raw, content_type, filename = payloads[case]
    await _upload_ok(client, auth_headers, raw, filename=filename, content_type=content_type)
    response = await client.get(AVATAR_PATH, headers=auth_headers)
    assert response.status_code == 404, (case, response.text)
    assert response.json() == {"detail": "Avatar not found"}
    assert "image/" not in response.headers.get("content-type", "")
    if case == "svg":
        assert b"<svg" not in response.content


async def test_oversized_stored_photo_is_hidden_404_without_unbounded_read(
    client, auth_headers, db, monkeypatch
):
    async def _unbounded(_self, _document):
        raise AssertionError("avatar route must not call the unbounded aread")

    monkeypatch.setattr(DocumentStorage, "aread", _unbounded)
    raw = _png() + b"\x00" * (2 * 1024 * 1024)
    document = await _seed_document(db, auth_headers, raw, filename="huge.png")
    await _set_photo(db, auth_headers, document.id)

    response = await client.get(AVATAR_PATH, headers=auth_headers)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "Avatar not found"}

    from app.core.config import settings

    monkeypatch.setattr(settings, "max_upload_mb", 1, raising=False)
    bounded = _png() + b"\x00" * (1024 * 1024)
    document = await _seed_document(db, auth_headers, bounded, filename="bounded.png")
    await _set_photo(db, auth_headers, document.id)
    capped = await client.get(AVATAR_PATH, headers=auth_headers)
    assert capped.status_code == 404, capped.text


async def test_missing_document_kind_and_missing_bytes_are_hidden_404(client, auth_headers, db):
    # Wrong document kind referenced by the Default profile.
    wrong_kind = await _seed_document(
        db, auth_headers, _png(), kind=DocumentKind.CV.value, filename="cv.pdf"
    )
    await _set_photo(db, auth_headers, wrong_kind.id)
    response = await client.get(AVATAR_PATH, headers=auth_headers)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "Avatar not found"}

    # Photo row present, object bytes gone from storage.
    raw = _png((90, 20, 20))
    document_id = UUID(await _upload_ok(client, auth_headers, raw))
    document = (
        (await db.execute(select(Document).where(Document.id == document_id))).scalars().one()
    )
    await document_storage().adelete(document, db=db)
    missing = await client.get(AVATAR_PATH, headers=auth_headers)
    assert missing.status_code == 404, missing.text
    assert missing.json() == {"detail": "Avatar not found"}

    # Missing Default profile row.
    await db.execute(delete(Profile).where(Profile.id == UUID(auth_headers["X-Profile-Id"])))
    await db.commit()
    no_default = await client.get(AVATAR_PATH, headers=auth_headers)
    assert no_default.status_code == 404, no_default.text
    assert no_default.json() == {"detail": "Avatar not found"}


async def test_foreign_photo_is_isolated_and_never_resolved_from_params(client, auth_headers, db):
    owner_bytes = _png((1, 2, 3))
    foreign_bytes = _png((250, 240, 230))
    await _upload_ok(client, auth_headers, owner_bytes)
    foreign = await register_user(client, "avatar-isolation@example.com")
    foreign_doc = await _upload_ok(client, foreign, foreign_bytes)

    own = await client.get(AVATAR_PATH, headers=auth_headers)
    assert own.status_code == 200 and own.content == owner_bytes
    theirs = await client.get(AVATAR_PATH, headers=foreign)
    assert theirs.status_code == 200 and theirs.content == foreign_bytes

    # Pointing the Default profile at another user's photo document is hidden.
    profile = await _default_profile(db, auth_headers)
    profile.photo_document_id = UUID(foreign_doc)
    await db.commit()
    crossed = await client.get(
        AVATAR_PATH,
        params={
            "v": foreign_doc,
            "document_id": foreign_doc,
            "user_id": user_id_from_headers(foreign),
        },
        headers=auth_headers,
    )
    assert crossed.status_code == 404, crossed.text
    assert crossed.json() == {"detail": "Avatar not found"}

    # A third user with no photo cannot query another user's photo either.
    stranger = await register_user(client, "avatar-stranger@example.com")
    hidden = await client.get(
        AVATAR_PATH,
        params={"document_id": foreign_doc, "user_id": user_id_from_headers(foreign)},
        headers=stranger,
    )
    assert hidden.status_code == 404, hidden.text
    assert hidden.json() == {"detail": "Avatar not found"}


async def test_avatar_after_photo_and_profile_deletion(client, auth_headers):
    first_id = await _upload_ok(client, auth_headers, _png((11, 22, 33)))
    served = await client.get(AVATAR_PATH, headers=auth_headers)
    assert served.status_code == 200, served.text
    envelope = await client.get("/api/v1/me/profile", headers=auth_headers)
    assert envelope.json()["avatarUrl"] == f"{AVATAR_PATH}?v={first_id[:8]}"

    unset = await client.delete("/api/v1/me/photo", headers=auth_headers)
    assert unset.status_code == 204, unset.text
    assert (await client.get(AVATAR_PATH, headers=auth_headers)).status_code == 404
    assert (await client.get("/api/v1/me/profile", headers=auth_headers)).json()[
        "avatarUrl"
    ] is None

    await _upload_ok(client, auth_headers, _png((44, 55, 66)))
    assert (await client.get(AVATAR_PATH, headers=auth_headers)).status_code == 200
    profile_id = auth_headers["X-Profile-Id"]
    deleted = await client.delete(f"/api/v1/profiles/{profile_id}", headers=auth_headers)
    assert deleted.status_code == 204, deleted.text
    gone = await client.get(AVATAR_PATH, headers=auth_headers)
    assert gone.status_code == 404, gone.text
    assert gone.json() == {"detail": "Avatar not found"}
    fallback = await client.get("/api/v1/me/profile", headers=auth_headers)
    assert fallback.status_code == 200, fallback.text
    assert fallback.json()["avatarUrl"] is None


async def test_avatar_storage_failure_maps_to_clean_503(client, auth_headers, monkeypatch):
    await _upload_ok(client, auth_headers, _png())

    def broken_astream(_self, _document, chunk_size=64 * 1024):
        del chunk_size

        async def _generate():
            from app.storage.object_storage import StorageUnavailable

            raise StorageUnavailable("secret-provider-get-detail")
            yield b""

        return _generate()

    monkeypatch.setattr(DocumentStorage, "astream", broken_astream)
    response = await client.get(AVATAR_PATH, headers=auth_headers)
    assert response.status_code == 503, response.text
    assert response.json()["detail"] == "Object storage is temporarily unavailable"
    assert "secret-provider-get-detail" not in response.text
