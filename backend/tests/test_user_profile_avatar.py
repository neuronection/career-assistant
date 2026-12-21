"""Career's thin account avatar route (plan 86b).

`GET /api/v1/me/profile/avatar` serves only the session user's owned
**Default**-profile photo document. `/me/photo` stores the original bytes
with the client-declared MIME, so the read route re-sniffs and decode-checks
off the event loop, re-encodes canonical metadata-free bytes, and serves
inline with a sniffed type, cache headers, ETag and 304. Every
unsafe/missing/foreign case is the same hidden 404.
"""

from __future__ import annotations

import asyncio
import io
import struct
import threading
import zlib
from datetime import UTC, datetime
from types import SimpleNamespace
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
    mint_session_headers,
    register_user,
    user_id_from_headers,
)

AVATAR_PATH = "/api/v1/me/profile/avatar"
_IMAGE_FORMAT = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP"}


def _png(color: tuple[int, int, int] = (40, 120, 200), size=(16, 16)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def _image(
    kind: str = "png",
    *,
    color: tuple[int, int, int] = (40, 120, 200),
    size=(16, 16),
) -> bytes:
    buffer = io.BytesIO()
    if kind == "jpeg":
        Image.new("RGB", size, color).save(buffer, format="JPEG", quality=90)
    elif kind == "webp":
        Image.new("RGB", size, color).save(buffer, format="WEBP", quality=90)
    elif kind == "gif":
        Image.new("P", size, 1).save(buffer, format="GIF")
    else:
        Image.new("RGB", size, color).save(buffer, format="PNG")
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


def _animated_png() -> bytes:
    images = [Image.new("RGB", (16, 16), color) for color in ((255, 0, 0), (0, 0, 255))]
    buffer = io.BytesIO()
    images[0].save(
        buffer,
        format="PNG",
        save_all=True,
        append_images=images[1:],
        duration=50,
        loop=0,
    )
    return buffer.getvalue()


def _jpeg_with_exif() -> bytes:
    buffer = io.BytesIO()
    exif = Image.Exif()
    exif[0x010F] = "SecretCameraMaker"
    exif[0x0110] = "SecretCameraModel"
    Image.new("RGB", (16, 16), (40, 120, 200)).save(
        buffer, format="JPEG", quality=90, exif=exif.tobytes()
    )
    return buffer.getvalue()


def _assert_served_image(
    content: bytes,
    mime: str,
    *,
    size=(16, 16),
    exif_empty: bool = False,
) -> None:
    with Image.open(io.BytesIO(content)) as image:
        assert image.format == _IMAGE_FORMAT[mime]
        assert image.size == size
        if exif_empty:
            assert len(image.getexif()) == 0
    with Image.open(io.BytesIO(content)) as image:
        image.verify()


def _cached_document_ids() -> set[str]:
    from app.api.v1 import me as me_module

    with me_module._avatar_cache_lock:
        return {key[0] for key in me_module._avatar_cache}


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
        _assert_served_image(response.content, expected_mime)
        assert b"<script" not in response.content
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
        assert cache_busted.content == response.content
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
        assert mismatch.content == response.content


async def test_avatar_get_is_csrf_exempt_for_cookie_sessions(client, auth_headers):
    raw = _png((5, 6, 7))
    await _upload_ok(client, auth_headers, raw)
    # Cookie session with no X-CSRF-Token header: safe GET must still work.
    response = await client.get(AVATAR_PATH, headers={"Cookie": auth_headers["Cookie"]})
    assert response.status_code == 200, response.text
    _assert_served_image(response.content, "image/png")


async def test_decode_runs_in_worker_thread(client, auth_headers, monkeypatch):
    from app.api.v1 import me as me_module

    seen: list[threading.Thread] = []
    real = me_module._canonicalize_photo

    def tracking(raw: bytes):
        seen.append(threading.current_thread())
        return real(raw)

    monkeypatch.setattr(me_module, "_canonicalize_photo", tracking)
    await _upload_ok(client, auth_headers, _png((7, 8, 9)))
    response = await client.get(AVATAR_PATH, headers=auth_headers)
    assert response.status_code == 200, response.text
    assert seen, "the uncached decode must run"
    assert seen[0] is not threading.current_thread()


async def test_repeated_gets_use_cache_without_second_decode(client, auth_headers, monkeypatch):
    from app.api.v1 import me as me_module

    calls = 0
    real = me_module._canonicalize_photo

    def counting(raw: bytes):
        nonlocal calls
        calls += 1
        return real(raw)

    monkeypatch.setattr(me_module, "_canonicalize_photo", counting)
    await _upload_ok(client, auth_headers, _png((20, 30, 40)))
    first = await client.get(AVATAR_PATH, headers=auth_headers)
    second = await client.get(AVATAR_PATH, headers=auth_headers)
    busted = await client.get(f"{AVATAR_PATH}?v=other-cache-buster", headers=auth_headers)
    assert first.status_code == second.status_code == busted.status_code == 200
    assert calls == 1, "repeated GETs must reuse the bounded decoded cache"
    assert first.content == second.content == busted.content
    assert first.headers["etag"] == second.headers["etag"]


async def test_304_skips_cache_lookup_storage_read_and_decode(client, auth_headers, monkeypatch):
    from app.api.v1 import me as me_module

    await _upload_ok(client, auth_headers, _png((60, 70, 80)))
    first = await client.get(AVATAR_PATH, headers=auth_headers)
    etag = first.headers["etag"]

    def unexpected(*_args, **_kwargs):
        raise AssertionError("304 must not read, cache-lookup or decode the image")

    monkeypatch.setattr(me_module, "_cached_photo", unexpected)
    monkeypatch.setattr(me_module, "_decode_photo_payload", unexpected)
    monkeypatch.setattr(me_module, "_read_photo_bounded", unexpected)
    monkeypatch.setattr(me_module, "_canonicalize_photo", unexpected)
    response = await client.get(AVATAR_PATH, headers={**auth_headers, "If-None-Match": etag})
    assert response.status_code == 304, response.text
    assert response.content == b""
    assert response.headers["etag"] == etag


def test_avatar_cache_is_bounded(monkeypatch):
    from app.api.v1 import me as me_module

    monkeypatch.setattr(me_module, "_AVATAR_CACHE_MAX_ENTRIES", 2)
    monkeypatch.setattr(me_module, "_AVATAR_CACHE_MAX_BYTES", 8)
    me_module._clear_avatar_cache()
    try:
        docs = [
            SimpleNamespace(id=UUID(int=i + 1), updated_at=datetime(2026, 1, 1, tzinfo=UTC))
            for i in range(4)
        ]
        for document in docs:
            me_module._cache_photo(document, ("image/png", b"1234"))
        assert len(me_module._avatar_cache) == 2
        me_module._clear_avatar_cache()
        me_module._cache_photo(docs[0], ("image/png", b"123456789"))
        assert not me_module._avatar_cache, "an entry over the byte cap is not cached"
        me_module._cache_photo(docs[1], ("image/png", b"1234"))
        me_module._cache_photo(docs[2], ("image/png", b"12345"))
        assert len(me_module._avatar_cache) == 1
        assert sum(len(v[1]) for v in me_module._avatar_cache.values()) <= 8
    finally:
        me_module._clear_avatar_cache()


async def test_avatar_concurrency_limiter_caps_actual_worker_threads(client, monkeypatch):
    from app.api.v1 import me as me_module

    me_module._clear_avatar_cache()
    headers_list: list[dict] = []
    try:
        for index in range(6):
            headers = mint_session_headers(
                email=f"avatar-concurrency-{index}@example.com", is_admin=False
            )
            await _upload_ok(client, headers, _png((10 + index, 20, 30)))
            headers_list.append(headers)

        lock = threading.Lock()
        active = 0
        max_active = 0
        release = threading.Event()
        real = me_module._canonicalize_photo
        poll_timeout = 30.0
        # Keep the worker wait longer than the event-loop poll timeout so a
        # slow CI DB/query cannot leave a worker blocked if the poll times out.
        release_timeout = 60.0

        def blocking(raw: bytes):
            nonlocal active, max_active
            with lock:
                active += 1
                max_active = max(max_active, active)
            try:
                release.wait(timeout=release_timeout)
                return real(raw)
            finally:
                with lock:
                    active -= 1

        monkeypatch.setattr(me_module, "_canonicalize_photo", blocking)
        tasks = [
            asyncio.create_task(client.get(AVATAR_PATH, headers=headers))
            for headers in headers_list
        ]
        loop = asyncio.get_running_loop()
        deadline = loop.time() + poll_timeout
        try:
            while True:
                finished = [index for index, task in enumerate(tasks) if task.done()]
                if finished:
                    diagnostics: list[str] = []
                    for index in finished:
                        task = tasks[index]
                        if task.cancelled():
                            diagnostics.append(f"task {index}: cancelled")
                        elif (exc := task.exception()) is not None:
                            diagnostics.append(f"task {index}: {exc!r}")
                        else:
                            response = task.result()
                            diagnostics.append(
                                f"task {index}: HTTP {response.status_code} {response.text[:120]!r}"
                            )
                    raise AssertionError(
                        "avatar request finished before limiter release: " + "; ".join(diagnostics)
                    )
                stats = me_module._avatar_decode_limiter().statistics()
                with lock:
                    now_active = active
                    now_max = max_active
                if now_max > 4:
                    raise AssertionError(f"limiter exceeded 4 worker threads: max_active={now_max}")
                # Four requests own decode tokens and two are queued on the
                # limiter; wait for all six to reach that point before release.
                if now_active == 4 and stats.borrowed_tokens == 4 and stats.tasks_waiting >= 2:
                    break
                if loop.time() >= deadline:
                    raise AssertionError(
                        "timed out waiting for 4 avatar decode workers: "
                        f"active={now_active} max_active={now_max} "
                        f"borrowed={stats.borrowed_tokens} "
                        f"waiting={stats.tasks_waiting} "
                        f"done={sum(task.done() for task in tasks)}"
                    )
                await asyncio.sleep(0.01)
            with lock:
                assert active == 4
                assert max_active == 4
            release.set()
            responses = await asyncio.gather(*tasks)
        finally:
            release.set()
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        assert all(response.status_code == 200 for response in responses)
        with lock:
            assert max_active == 4
    finally:
        me_module._clear_avatar_cache()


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
    baseline = await client.get(AVATAR_PATH, headers=auth_headers)
    assert baseline.status_code == 200, baseline.text
    _assert_served_image(baseline.content, "image/png")
    for headers in (
        auth_headers,
        active_headers,
        _strip_profile(auth_headers),
        foreign_headers,
    ):
        response = await client.get(AVATAR_PATH, headers=headers)
        assert response.status_code == 200, response.text
        assert response.content == baseline.content

    # Query parameters are decorative and never select a document/profile/user.
    foreign_user_id = user_id_from_headers(auth_headers)
    params = (
        f"?v=ignored&document_id={active_doc}&profile_id={active_id}"
        f"&user_id={foreign_user_id}&hash={active_doc}"
    )
    tuned = await client.get(AVATAR_PATH + params, headers=active_headers)
    assert tuned.status_code == 200, tuned.text
    assert tuned.content == baseline.content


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
    ["text", "svg", "gif", "corrupt", "bomb", "animated-webp", "apng", "empty"],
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
        "apng": (_animated_png(), "image/png", "animated.png"),
        "empty": (b"", "image/png", "empty.png"),
    }
    raw, content_type, filename = payloads[case]
    if case == "apng":
        with Image.open(io.BytesIO(raw)) as probe:
            assert getattr(probe, "n_frames", 1) > 1, "test precondition: APNG frames"
    await _upload_ok(client, auth_headers, raw, filename=filename, content_type=content_type)
    response = await client.get(AVATAR_PATH, headers=auth_headers)
    assert response.status_code == 404, (case, response.text)
    assert response.json() == {"detail": "Avatar not found"}
    assert "image/" not in response.headers.get("content-type", "")
    if case == "svg":
        assert b"<svg" not in response.content


async def test_dimension_edge_valid_4096_served_and_4097_rejected(client, auth_headers):
    await _upload_ok(client, auth_headers, _png(size=(4096, 1)), filename="edge.png")
    served = await client.get(AVATAR_PATH, headers=auth_headers)
    assert served.status_code == 200, served.text
    _assert_served_image(served.content, "image/png", size=(4096, 1))

    await _upload_ok(client, auth_headers, _png(size=(4097, 1)), filename="over.png")
    rejected = await client.get(AVATAR_PATH, headers=auth_headers)
    assert rejected.status_code == 404, rejected.text
    assert rejected.json() == {"detail": "Avatar not found"}


async def test_polyglot_trailing_content_and_exif_are_canonicalized(client, auth_headers):
    cases = (
        ("png", "image/png", "poly.png", _image("png")),
        ("jpeg", "image/jpeg", "poly.jpg", _jpeg_with_exif()),
        ("webp", "image/webp", "poly.webp", _image("webp")),
    )
    for kind, mime, filename, base in cases:
        trailing = f"<script>alert('{kind}')</script><html>trailing-payload</html>"
        await _upload_ok(
            client,
            auth_headers,
            base + trailing.encode(),
            filename=filename,
            content_type=mime,
        )
        response = await client.get(AVATAR_PATH, headers=auth_headers)
        assert response.status_code == 200, response.text
        assert b"<script" not in response.content
        assert b"trailing-payload" not in response.content
        assert response.content != base + trailing.encode()
        _assert_served_image(response.content, mime, exif_empty=kind == "jpeg")


async def test_canonical_png_preserves_palette_and_rgb_transparency(client, auth_headers):
    palette = Image.new("P", (4, 4), 0)
    palette.putpalette([255, 0, 0, 0, 255, 0] + [0] * (768 - 6))
    palette_buffer = io.BytesIO()
    palette.save(palette_buffer, format="PNG", transparency=0)
    await _upload_ok(
        client,
        auth_headers,
        palette_buffer.getvalue(),
        filename="palette.png",
        content_type="image/png",
    )
    served_palette = await client.get(AVATAR_PATH, headers=auth_headers)
    assert served_palette.status_code == 200, served_palette.text
    with Image.open(io.BytesIO(served_palette.content)) as image:
        assert image.format == "PNG"
        assert image.convert("RGBA").getpixel((0, 0))[3] == 0

    rgb = Image.new("RGB", (4, 4), (255, 0, 0))
    rgb_buffer = io.BytesIO()
    rgb.save(rgb_buffer, format="PNG", transparency=(255, 0, 0))
    await _upload_ok(
        client,
        auth_headers,
        rgb_buffer.getvalue(),
        filename="rgb-key.png",
        content_type="image/png",
    )
    served_rgb = await client.get(AVATAR_PATH, headers=auth_headers)
    assert served_rgb.status_code == 200, served_rgb.text
    with Image.open(io.BytesIO(served_rgb.content)) as image:
        assert image.format == "PNG"
        assert image.convert("RGBA").getpixel((0, 0))[3] == 0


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
    assert own.status_code == 200
    _assert_served_image(own.content, "image/png")
    theirs = await client.get(AVATAR_PATH, headers=foreign)
    assert theirs.status_code == 200
    _assert_served_image(theirs.content, "image/png")
    assert own.content != theirs.content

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
    assert first_id in _cached_document_ids()
    envelope = await client.get("/api/v1/me/profile", headers=auth_headers)
    assert envelope.json()["avatarUrl"] == f"{AVATAR_PATH}?v={first_id[:8]}"

    unset = await client.delete("/api/v1/me/photo", headers=auth_headers)
    assert unset.status_code == 204, unset.text
    assert first_id not in _cached_document_ids()
    assert (await client.get(AVATAR_PATH, headers=auth_headers)).status_code == 404
    assert (await client.get("/api/v1/me/profile", headers=auth_headers)).json()[
        "avatarUrl"
    ] is None

    second_id = await _upload_ok(client, auth_headers, _png((44, 55, 66)))
    assert (await client.get(AVATAR_PATH, headers=auth_headers)).status_code == 200
    assert second_id in _cached_document_ids()
    profile_id = auth_headers["X-Profile-Id"]
    deleted = await client.delete(f"/api/v1/profiles/{profile_id}", headers=auth_headers)
    assert deleted.status_code == 204, deleted.text
    assert second_id not in _cached_document_ids()
    gone = await client.get(AVATAR_PATH, headers=auth_headers)
    assert gone.status_code == 404, gone.text
    assert gone.json() == {"detail": "Avatar not found"}
    fallback = await client.get("/api/v1/me/profile", headers=auth_headers)
    assert fallback.status_code == 200, fallback.text
    assert fallback.json()["avatarUrl"] is None


async def test_gallery_photo_delete_invalidates_avatar_cache(client, auth_headers):
    document_id = await _upload_ok(client, auth_headers, _png((77, 88, 99)))
    assert (await client.get(AVATAR_PATH, headers=auth_headers)).status_code == 200
    assert document_id in _cached_document_ids()
    deleted = await client.delete(f"/api/v1/me/photo/gallery/{document_id}", headers=auth_headers)
    assert deleted.status_code == 204, deleted.text
    assert document_id not in _cached_document_ids()
    response = await client.get(AVATAR_PATH, headers=auth_headers)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "Avatar not found"}


async def test_document_delete_invalidates_avatar_cache(client, auth_headers):
    document_id = await _upload_ok(client, auth_headers, _png((101, 102, 103)))
    assert (await client.get(AVATAR_PATH, headers=auth_headers)).status_code == 200
    assert document_id in _cached_document_ids()
    deleted = await client.delete(f"/api/v1/documents/{document_id}", headers=auth_headers)
    assert deleted.status_code == 204, deleted.text
    assert document_id not in _cached_document_ids()
    response = await client.get(AVATAR_PATH, headers=auth_headers)
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "Avatar not found"}


async def test_profile_delete_invalidates_cache_only_after_commit(
    client, auth_headers, monkeypatch
):
    import sys

    from sqlalchemy.ext.asyncio import AsyncSession

    from app.api.v1 import me as me_module

    document_id = await _upload_ok(client, auth_headers, _png((120, 121, 122)))
    assert (await client.get(AVATAR_PATH, headers=auth_headers)).status_code == 200
    events: list[tuple] = []
    real_invalidate = me_module.invalidate_avatar_cache

    def spy_invalidate(photo_id):
        events.append(("invalidate", str(photo_id)))
        real_invalidate(photo_id)

    original_commit = AsyncSession.commit

    async def recording_commit(self):
        if sys._getframe(1).f_code.co_name == "remove_profile":
            events.append(("commit", None))
        return await original_commit(self)

    monkeypatch.setattr(me_module, "invalidate_avatar_cache", spy_invalidate)
    monkeypatch.setattr(AsyncSession, "commit", recording_commit)
    profile_id = auth_headers["X-Profile-Id"]
    deleted = await client.delete(f"/api/v1/profiles/{profile_id}", headers=auth_headers)
    assert deleted.status_code == 204, deleted.text
    assert events == [("commit", None), ("invalidate", document_id)]
    assert document_id not in _cached_document_ids()


async def test_profile_delete_commit_failure_skips_cache_invalidation(
    client, auth_headers, monkeypatch
):
    import sys

    from sqlalchemy.ext.asyncio import AsyncSession

    from app.api.v1 import me as me_module

    document_id = await _upload_ok(client, auth_headers, _png((123, 124, 125)))
    assert (await client.get(AVATAR_PATH, headers=auth_headers)).status_code == 200
    invalidated: list = []
    original_commit = AsyncSession.commit

    async def failing_commit(self):
        if sys._getframe(1).f_code.co_name == "remove_profile":
            raise RuntimeError("commit failed")
        return await original_commit(self)

    monkeypatch.setattr(
        me_module, "invalidate_avatar_cache", lambda photo_id: invalidated.append(photo_id)
    )
    monkeypatch.setattr(AsyncSession, "commit", failing_commit)
    profile_id = auth_headers["X-Profile-Id"]
    with pytest.raises(RuntimeError, match="commit failed"):
        await client.delete(f"/api/v1/profiles/{profile_id}", headers=auth_headers)
    assert invalidated == []
    assert document_id in _cached_document_ids()


def test_user_store_delete_invalidates_cache_only_after_commit(monkeypatch):
    from app.api.v1 import me as me_module
    from app.auth.stores import CareerUserStore

    document_id = UUID(int=9001)
    events: list[tuple] = []

    class FakeSession:
        committed = False

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def get(self, _model, user_id):
            return SimpleNamespace(id=user_id)

        def delete(self, _row):
            events.append(("delete", None))

        def commit(self):
            self.committed = True
            events.append(("commit", None))

    fake = FakeSession()
    store = CareerUserStore(lambda: fake)
    monkeypatch.setattr(
        store,
        "_delete_uploaded_files",
        lambda _session, _user_id: [document_id],
    )
    monkeypatch.setattr(
        me_module,
        "invalidate_avatar_cache",
        lambda photo_id: events.append(("invalidate", str(photo_id), fake.committed)),
    )
    store.delete(str(UUID(int=9002)))
    assert events == [
        ("delete", None),
        ("commit", None),
        ("invalidate", str(document_id), True),
    ]


def test_user_store_delete_commit_failure_skips_cache_invalidation(monkeypatch):
    from app.api.v1 import me as me_module
    from app.auth.stores import CareerUserStore

    document_id = UUID(int=9003)
    events: list[tuple] = []

    class FailingSession:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def get(self, _model, user_id):
            return SimpleNamespace(id=user_id)

        def delete(self, _row):
            events.append(("delete", None))

        def commit(self):
            events.append(("commit", None))
            raise RuntimeError("commit failed")

    store = CareerUserStore(lambda: FailingSession())
    monkeypatch.setattr(
        store,
        "_delete_uploaded_files",
        lambda _session, _user_id: [document_id],
    )
    monkeypatch.setattr(
        me_module,
        "invalidate_avatar_cache",
        lambda photo_id: events.append(("invalidate", str(photo_id))),
    )
    with pytest.raises(RuntimeError, match="commit failed"):
        store.delete(str(UUID(int=9004)))
    assert events == [("delete", None), ("commit", None)]


async def test_avatar_storage_failure_maps_to_clean_503(client, auth_headers, monkeypatch):
    await _upload_ok(client, auth_headers, _png())

    def broken_stream(_self, _document, chunk_size=64 * 1024):
        del chunk_size
        from app.storage.object_storage import StorageUnavailable

        raise StorageUnavailable("secret-provider-get-detail")

    monkeypatch.setattr(DocumentStorage, "stream", broken_stream)
    response = await client.get(AVATAR_PATH, headers=auth_headers)
    assert response.status_code == 503, response.text
    assert response.json()["detail"] == "Object storage is temporarily unavailable"
    assert "secret-provider-get-detail" not in response.text
