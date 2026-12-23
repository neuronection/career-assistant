"""Persona media upload, asset references, serving, reclaim and portability."""

from __future__ import annotations

import io
import random
import sqlite3
import struct
import uuid
import zipfile
import zlib

import pytest
from PIL import Image
from sqlalchemy import func, select

from app.ai.personas.flags import (
    persona_media_upload_enabled,
    set_persona_media_upload_enabled,
    set_personas_enabled,
)
from app.models.persona_model import AIPersonaMediaAsset
from tests.persona_factory import clean_personas  # noqa: F401 - fixture
from tests.test_chat_sessions import _register

pytestmark = pytest.mark.usefixtures("clean_personas")


async def _enable(db):
    await set_personas_enabled(db, True)
    await db.commit()


def _uid(headers) -> str:
    from tests.conftest import user_id_from_headers

    return user_id_from_headers(headers)


def _image_bytes(
    kind: str = "png",
    *,
    size: tuple[int, int] = (64, 32),
    noise: bool = False,
    exif: bytes | None = None,
    frames: int = 1,
) -> bytes:
    buffer = io.BytesIO()
    if frames > 1:
        images = [
            Image.new("RGB", size, color)
            for color in ((255, 0, 0), (0, 0, 255), (0, 255, 0))[:frames]
        ]
        images[0].save(
            buffer,
            format="WEBP",
            save_all=True,
            append_images=images[1:],
            duration=50,
            loop=0,
        )
        return buffer.getvalue()
    if noise:
        image = Image.frombytes(
            "RGB", size, random.Random(size[0]).randbytes(size[0] * size[1] * 3)
        )
    else:
        image = Image.new("RGB", size, (40, 120, 200))
    if kind == "png":
        image.save(buffer, format="PNG")
    elif kind == "jpeg":
        if exif is not None:
            image.save(buffer, format="JPEG", quality=90, exif=exif)
        else:
            image.save(buffer, format="JPEG", quality=90)
    else:
        image.save(buffer, format="WEBP", quality=90)
    return buffer.getvalue()


def _data_url(kind: str = "png") -> str:
    import base64

    raw = _image_bytes(kind)
    return f"data:image/{kind};base64,{base64.b64encode(raw).decode()}"


def _png_bomb() -> bytes:
    raw = bytearray(_image_bytes("png", size=(16, 16)))
    raw[16:20] = struct.pack(">I", 50_000)
    raw[20:24] = struct.pack(">I", 50_000)
    crc = zlib.crc32(bytes(raw[12:29])) & 0xFFFFFFFF
    raw[29:33] = struct.pack(">I", crc)
    return bytes(raw)


async def _upload(
    client,
    headers,
    raw: bytes,
    *,
    kind: str = "avatar",
    filename: str = "avatar.png",
    content_type: str | None = "image/png",
):
    if content_type is None:
        files = {"file": (filename, raw)}
    else:
        files = {"file": (filename, raw, content_type)}
    return await client.post(
        "/api/v1/personas/media",
        params={"kind": kind},
        files=files,
        headers=headers,
    )


async def _create(client, headers, **overrides):
    payload = {
        "name": f"Media guide {uuid.uuid4().hex[:8]}",
        "description": "Media persona",
        "prompt_template": "Be concise.",
        **overrides,
    }
    response = await client.post("/api/v1/personas", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


async def _asset_count(db, asset_id: str) -> int:
    db.expire_all()
    return int(
        (
            await db.execute(
                select(func.count())
                .select_from(AIPersonaMediaAsset)
                .where(AIPersonaMediaAsset.asset_id == asset_id)
            )
        ).scalar_one()
    )


async def _asset_rows(db, asset_id: str) -> list[AIPersonaMediaAsset]:
    db.expire_all()
    return list(
        (
            await db.execute(
                select(AIPersonaMediaAsset)
                .where(AIPersonaMediaAsset.asset_id == asset_id)
                .order_by(AIPersonaMediaAsset.created_at, AIPersonaMediaAsset.id)
            )
        )
        .scalars()
        .all()
    )


def _current_store():
    from app.storage.bootstrap import current_store

    return current_store()


class _MemoryObjectStore:
    """Non-local fake ObjectStore for cross-mode / partial-failure tests."""

    backend = "s3"

    def __init__(self, *, fail_on_put_key_suffix: str | None = None) -> None:
        self.objects: dict[str, tuple[bytes, str | None]] = {}
        self.fail_on_put_key_suffix = fail_on_put_key_suffix
        self.put_keys: list[str] = []

    def put(self, key, data, *, content_type=None, metadata=None):
        del metadata
        if self.fail_on_put_key_suffix and key.endswith(self.fail_on_put_key_suffix):
            from app.storage.object_storage import StorageUnavailable

            raise StorageUnavailable("provider unavailable")
        self.put_keys.append(key)
        self.objects[key] = (bytes(data), content_type)
        return key

    def get(self, key):
        item = self.objects.get(key)
        return item[0] if item is not None else None

    def delete(self, key):
        return self.objects.pop(key, None) is not None

    def stat(self, key):
        del key
        return None

    def list(self, prefix=""):
        del prefix
        return iter(())


async def test_upload_canonicalizes_thumbnails_and_serves_with_cache_headers(
    client, db, auth_headers
):
    await _enable(db)
    response = await _upload(client, auth_headers, _image_bytes("png", size=(1024, 512)))
    assert response.status_code == 201, response.text
    asset = response.json()
    assert set(asset) == {
        "asset_id",
        "kind",
        "url",
        "thumb_url",
        "width",
        "height",
        "bytes",
        "content_type",
        "sha256",
    }
    assert asset["kind"] == "avatar"
    assert asset["asset_id"] == asset["sha256"]
    assert len(asset["asset_id"]) == 64
    assert asset["width"] == 512 and asset["height"] == 256
    assert asset["content_type"] == "image/png"
    assert asset["url"] == f"/api/v1/personas/media/{asset['asset_id']}"
    assert asset["thumb_url"] == f"/api/v1/personas/media/{asset['asset_id']}/thumb"

    served = await client.get(asset["url"], headers=auth_headers)
    assert served.status_code == 200, served.text
    assert served.headers["content-type"] == "image/png"
    assert served.headers["cache-control"] == "private, max-age=31536000, immutable"
    assert served.headers["x-content-type-options"] == "nosniff"
    assert served.headers["etag"] == f'"{asset["sha256"]}"'
    assert len(served.content) == asset["bytes"]
    import hashlib

    assert hashlib.sha256(served.content).hexdigest() == asset["asset_id"]
    with Image.open(io.BytesIO(served.content)) as canonical:
        assert canonical.size == (512, 256)
        assert len(canonical.getexif()) == 0

    thumb = await client.get(asset["thumb_url"], headers=auth_headers)
    assert thumb.status_code == 200
    assert thumb.headers["content-type"] == "image/png"
    assert thumb.headers["cache-control"] == "private, max-age=31536000, immutable"
    assert thumb.headers["x-content-type-options"] == "nosniff"
    with Image.open(io.BytesIO(thumb.content)) as thumbnail:
        assert thumbnail.width <= 128 and thumbnail.height <= 128

    tag = await _upload(
        client,
        auth_headers,
        _image_bytes("jpeg", size=(512, 256)),
        kind="tag",
        filename="logo.jpg",
        content_type="image/jpeg",
    )
    assert tag.status_code == 201, tag.text
    tag_asset = tag.json()
    assert tag_asset["kind"] == "tag"
    assert tag_asset["width"] == 128 and tag_asset["height"] == 64
    assert tag_asset["content_type"] == "image/jpeg"
    tag_thumb = await client.get(tag_asset["thumb_url"], headers=auth_headers)
    with Image.open(io.BytesIO(tag_thumb.content)) as thumbnail:
        assert thumbnail.width <= 64 and thumbnail.height <= 64

    # Metadata rows carry object keys only; canonical bytes + thumbnail live in
    # the configured object store under tenant-scoped content-addressed keys.
    assert {"data", "thumb_data"}.isdisjoint(AIPersonaMediaAsset.__table__.columns.keys())
    rows = await _asset_rows(db, asset["asset_id"])
    assert len(rows) == 1
    row = rows[0]
    owner_id = row.owner_user_id
    assert row.object_key == f"tenants/{owner_id}/persona-media/{asset['asset_id']}"
    assert row.thumb_object_key == (f"tenants/{owner_id}/persona-media/{asset['asset_id']}-thumb")
    assert row.bytes == asset["bytes"]
    assert row.thumb_width <= 128 and row.thumb_height <= 128 and row.thumb_bytes > 0
    store = _current_store()
    assert store.get(row.object_key) == served.content
    assert store.get(row.thumb_object_key) == thumb.content

    # Re-uploading identical bytes is content-addressed and idempotent.
    repeated = await _upload(client, auth_headers, _image_bytes("png", size=(1024, 512)))
    assert repeated.status_code == 201
    assert repeated.json()["asset_id"] == asset["asset_id"]
    assert await _asset_count(db, asset["asset_id"]) == 1


async def test_upload_rejects_oversize_malformed_bomb_animation_svg_and_mime_mismatch(
    client, db, auth_headers
):
    await _enable(db)
    oversize = b"\x00" * (5 * 1024 * 1024 + 1024)
    rejected = await _upload(client, auth_headers, oversize, filename="huge.png")
    assert rejected.status_code == 413, rejected.text
    assert rejected.json()["detail"]["code"] == "payload_too_large"

    frames = _image_bytes("webp", frames=2)
    cases = [
        (b"not an image", "image/png", "invalid_avatar"),
        (
            b"<svg xmlns='http://www.w3.org/2000/svg' width='1' height='1'></svg>",
            "image/svg+xml",
            "invalid_avatar",
        ),
        (b"GIF89a\x01\x00\x01\x00\x00\x00\x00;", "image/gif", "invalid_avatar"),
        (frames, "image/webp", "invalid_avatar"),
        (_png_bomb(), "image/png", "invalid_avatar"),
        (_image_bytes("png"), "image/jpeg", "invalid_avatar"),
        (b"\x89PNG\r\n\x1a\ncorrupt", "image/png", "invalid_avatar"),
    ]
    for raw, content_type, code in cases:
        response = await _upload(
            client,
            auth_headers,
            raw,
            filename="bad.bin",
            content_type=content_type,
        )
        assert response.status_code == 422, (content_type, response.text)
        assert response.json()["detail"]["code"] == code

    tag_rejection = await _upload(
        client,
        auth_headers,
        b"<svg xmlns='http://www.w3.org/2000/svg'></svg>",
        kind="tag",
        filename="logo.svg",
        content_type="image/svg+xml",
    )
    assert tag_rejection.status_code == 422
    assert tag_rejection.json()["detail"]["code"] == "invalid_tags"


async def test_upload_strips_exif_and_applies_orientation(client, db, auth_headers):
    await _enable(db)
    marker = "GPS_EXIF_SECRET_123"
    exif = Image.Exif()
    exif[0x010E] = marker
    exif[0x0112] = 6
    exif[0xA002] = 999
    exif[0xA003] = 999
    raw = _image_bytes("jpeg", size=(32, 16), exif=exif)
    uploaded = await _upload(
        client,
        auth_headers,
        raw,
        filename="photo.jpg",
        content_type="image/jpeg",
    )
    assert uploaded.status_code == 201, uploaded.text
    served = await client.get(uploaded.json()["url"], headers=auth_headers)
    assert marker.encode() not in served.content
    with Image.open(io.BytesIO(served.content)) as normalized:
        assert normalized.size == (16, 32)
        assert len(normalized.getexif()) == 0


async def test_upload_kill_switch_keeps_existing_assets_readable_and_data_url_writes(
    client, db, auth_headers, monkeypatch
):
    await _enable(db)
    uploaded = await _upload(client, auth_headers, _image_bytes("png"))
    assert uploaded.status_code == 201
    asset = uploaded.json()
    persona = await _create(
        client,
        auth_headers,
        avatar={"asset_id": asset["asset_id"]},
    )
    assert persona["avatar"]["asset_id"] == asset["asset_id"]

    await set_persona_media_upload_enabled(db, False)
    await db.commit()
    assert await persona_media_upload_enabled(db) is False

    blocked = await _upload(client, auth_headers, _image_bytes("png", size=(32, 32)))
    assert blocked.status_code == 503
    assert blocked.json()["detail"]["code"] == "media_upload_disabled"

    served = await client.get(asset["url"], headers=auth_headers)
    assert served.status_code == 200

    data_url_persona = await _create(
        client,
        auth_headers,
        avatar={"data_url": _data_url("png")},
    )
    assert data_url_persona["avatar"]["data_url"].startswith("data:image/png;base64,")

    new_ref = await client.post(
        "/api/v1/personas",
        json={
            "name": f"Blocked ref {uuid.uuid4().hex[:8]}",
            "prompt_template": "Hi.",
            "avatar": {"asset_id": asset["asset_id"]},
        },
        headers=auth_headers,
    )
    assert new_ref.status_code == 503
    assert new_ref.json()["detail"]["code"] == "media_upload_disabled"

    await set_persona_media_upload_enabled(db, True)
    await db.commit()
    allowed = await _upload(client, auth_headers, _image_bytes("png", size=(32, 32)))
    assert allowed.status_code == 201

    # The Settings/env fallback only applies while the instance row is absent.
    from sqlalchemy import delete

    from app.models.settings_model import AppSetting

    await db.execute(delete(AppSetting).where(AppSetting.key == "ai.personas_media_upload_enabled"))
    await db.commit()
    from app.core.config import settings as app_settings

    monkeypatch.setattr(app_settings, "personas_media_upload_enabled", False, raising=False)
    assert await persona_media_upload_enabled(db) is False


async def test_upload_rate_limited(client, db, auth_headers, monkeypatch):
    from app.core.config import settings
    from app.middleware import RATE_LIMIT_POLICY

    await _enable(db)
    RATE_LIMIT_POLICY.counter.clear()
    monkeypatch.setattr(settings, "ratelimit_enabled", True)
    monkeypatch.setattr(settings, "ratelimit_persona_writes", 1)
    first = await _upload(client, auth_headers, _image_bytes("png", size=(16, 16)))
    assert first.status_code == 201, first.text
    second = await _upload(client, auth_headers, _image_bytes("png", size=(16, 16)))
    assert second.status_code == 429, second.text
    assert second.json()["detail"]["code"] == "rate_limited"


async def test_asset_refs_roundtrip_detail_list_bootstrap_and_validation(client, db, auth_headers):
    await _enable(db)
    avatar = (await _upload(client, auth_headers, _image_bytes("png"))).json()
    tag = (
        await _upload(
            client,
            auth_headers,
            _image_bytes("jpeg", size=(128, 128)),
            kind="tag",
            filename="tag.jpg",
            content_type="image/jpeg",
        )
    ).json()
    created = await _create(
        client,
        auth_headers,
        avatar={"asset_id": avatar["asset_id"], "url": avatar["url"]},
        tags=[{"label": "Logo", "asset_id": tag["asset_id"], "url": tag["url"]}],
    )
    persona_id = created["id"]
    assert created["avatar"] == {"asset_id": avatar["asset_id"], "url": avatar["url"]}
    assert "data_url" not in created["avatar"]
    tag_out = created["tags"][0]
    assert tag_out["label"] == "Logo"
    assert tag_out["asset_id"] == tag["asset_id"]
    assert tag_out["url"] == tag["url"]
    assert "image_url" not in tag_out

    detail = (await client.get(f"/api/v1/personas/{persona_id}", headers=auth_headers)).json()
    assert detail["avatar"] == {"asset_id": avatar["asset_id"], "url": avatar["url"]}
    assert detail["tags"][0]["url"] == tag["url"]

    listed = (await client.get("/api/v1/personas", headers=auth_headers)).json()
    row = next(item for item in listed if item["id"] == persona_id)
    assert row["avatar"] == {
        "asset_id": avatar["asset_id"],
        "url": avatar["thumb_url"],
    }
    assert row["tags"][0]["url"] == tag["thumb_url"]
    assert "data_url" not in row["avatar"]

    boot = (await client.get("/api/v1/personas/bootstrap", headers=auth_headers)).json()
    boot_row = next(item for item in boot["personas"] if item["id"] == persona_id)
    assert boot_row["avatar"]["url"] == avatar["thumb_url"]
    assert boot_row["tags"][0]["url"] == tag["thumb_url"]

    # Mismatched/remote/unknown/wrong-kind refs are typed 422s.
    bad_id = "f" * 64
    cases = [
        ({"avatar": {"asset_id": bad_id}}, "invalid_avatar"),
        (
            {"avatar": {"asset_id": avatar["asset_id"], "url": "https://cdn.example.com/a.png"}},
            "invalid_avatar",
        ),
        (
            {
                "avatar": {
                    "asset_id": avatar["asset_id"],
                    "url": f"/api/v1/personas/media/{tag['asset_id']}",
                }
            },
            "invalid_avatar",
        ),
        ({"avatar": {"url": avatar["url"]}}, "invalid_avatar"),
        ({"avatar": {"asset_id": avatar["asset_id"] + "?x=1"}}, "invalid_avatar"),
        ({"avatar": {"asset_id": tag["asset_id"]}}, "invalid_avatar"),
        ({"tags": [{"label": "T", "asset_id": bad_id}]}, "invalid_tags"),
        ({"tags": [{"label": "T", "asset_id": avatar["asset_id"]}]}, "invalid_tags"),
        (
            {"tags": [{"label": "T", "asset_id": tag["asset_id"], "url": "/../evil"}]},
            "invalid_tags",
        ),
        ({"tags": [{"label": "T", "url": tag["url"]}]}, "invalid_tags"),
    ]
    for overrides, code in cases:
        response = await client.post(
            "/api/v1/personas",
            json={
                "name": f"Bad ref {uuid.uuid4().hex[:8]}",
                "prompt_template": "Hi.",
                **overrides,
            },
            headers=auth_headers,
        )
        assert response.status_code == 422, (overrides, response.text)
        assert response.json()["detail"]["code"] == code, (overrides, response.text)


async def test_asset_refs_survive_admin_draft_publish_and_user_visibility(client, db, auth_headers):
    await _enable(db)
    avatar = (await _upload(client, auth_headers, _image_bytes("png", size=(256, 256)))).json()
    tag = (
        await _upload(
            client,
            auth_headers,
            _image_bytes("webp", size=(128, 96)),
            kind="tag",
            filename="tag.webp",
            content_type="image/webp",
        )
    ).json()
    created = await client.post(
        "/api/v1/admin/personas",
        json={"name": "Admin media draft", "prompt_template": "Original prompt."},
        headers=auth_headers,
    )
    assert created.status_code == 201, created.text
    persona_id = created.json()["id"]

    staged = await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={
            "avatar": {"asset_id": avatar["asset_id"], "url": avatar["url"]},
            "tags": [{"label": "Ops", "asset_id": tag["asset_id"]}],
            "prompt_template": "Draft prompt.",
            "expected_revision": 0,
        },
        headers=auth_headers,
    )
    assert staged.status_code == 200, staged.text
    staged_body = staged.json()
    assert staged_body["avatar"] == {
        "asset_id": avatar["asset_id"],
        "url": avatar["url"],
    }
    assert staged_body["tags"][0]["asset_id"] == tag["asset_id"]
    assert staged_body["draft_revision"] == 1

    admin_detail = (
        await client.get(f"/api/v1/admin/personas/{persona_id}", headers=auth_headers)
    ).json()
    assert admin_detail["avatar"]["url"] == avatar["url"]
    assert admin_detail["tags"][0]["asset_id"] == tag["asset_id"]
    draft_version = admin_detail["current_version"]["version"]
    diff = (
        await client.get(
            f"/api/v1/admin/personas/{persona_id}/versions/{draft_version}/diff",
            headers=auth_headers,
        )
    ).json()
    assert any(row["key"] == "avatar" for row in diff["identity_diff"])
    published = await client.post(
        f"/api/v1/admin/personas/{persona_id}/publish",
        json={
            "change_note": "publish media",
            "confirm_diff_hash": diff["diff_hash"],
            "expected_revision": 1,
        },
        headers=auth_headers,
    )
    assert published.status_code == 200, published.text
    assert published.json()["has_draft"] is False
    assert published.json()["avatar"]["asset_id"] == avatar["asset_id"]

    other = await _register(client, "media-system-reader@example.com")
    listed = (await client.get("/api/v1/personas", headers=other)).json()
    row = next(item for item in listed if item["id"] == persona_id)
    assert row["avatar"]["url"] == avatar["thumb_url"]
    assert row["tags"][0]["url"] == tag["thumb_url"]
    boot = (await client.get("/api/v1/personas/bootstrap", headers=other)).json()
    boot_row = next(item for item in boot["personas"] if item["id"] == persona_id)
    assert boot_row["avatar"]["url"] == avatar["thumb_url"]
    # A published system persona's referenced uploaded asset is readable.
    assert (await client.get(avatar["url"], headers=other)).status_code == 200
    assert (await client.get(tag["thumb_url"], headers=other)).status_code == 200


async def test_duplicate_shares_asset_and_reclaim_on_delete_and_replace(client, db, auth_headers):
    await _enable(db)
    first = (await _upload(client, auth_headers, _image_bytes("png", size=(64, 64)))).json()
    first_row = (await _asset_rows(db, first["asset_id"]))[0]
    first_key = first_row.object_key
    first_thumb_key = first_row.thumb_object_key
    store = _current_store()
    source = await _create(
        client,
        auth_headers,
        avatar={"asset_id": first["asset_id"]},
        tags=[{"label": "Shared"}],
    )
    duplicate = await client.post(
        f"/api/v1/personas/{source['id']}/duplicate", headers=auth_headers
    )
    assert duplicate.status_code == 201, duplicate.text
    copy = duplicate.json()
    assert copy["avatar"]["asset_id"] == first["asset_id"]
    assert await _asset_count(db, first["asset_id"]) == 1

    deleted = await client.delete(f"/api/v1/personas/{source['id']}", headers=auth_headers)
    assert deleted.status_code == 204
    # Still referenced by the duplicate: metadata + objects survive.
    assert await _asset_count(db, first["asset_id"]) == 1
    assert store.get(first_key) is not None
    assert store.get(first_thumb_key) is not None
    assert (await client.get(first["url"], headers=auth_headers)).status_code == 200

    deleted_copy = await client.delete(f"/api/v1/personas/{copy['id']}", headers=auth_headers)
    assert deleted_copy.status_code == 204
    assert await _asset_count(db, first["asset_id"]) == 0
    assert store.get(first_key) is None
    assert store.get(first_thumb_key) is None
    assert (await client.get(first["url"], headers=auth_headers)).status_code == 404

    # Replace reclaims when unreferenced and keeps an asset still shared.
    asset_a = (await _upload(client, auth_headers, _image_bytes("png", size=(48, 48)))).json()
    asset_a_row = (await _asset_rows(db, asset_a["asset_id"]))[0]
    asset_a_key = asset_a_row.object_key
    asset_a_thumb_key = asset_a_row.thumb_object_key
    asset_b = (await _upload(client, auth_headers, _image_bytes("png", size=(52, 52)))).json()
    asset_c = (await _upload(client, auth_headers, _image_bytes("png", size=(56, 56)))).json()
    persona_a = await _create(client, auth_headers, avatar={"asset_id": asset_a["asset_id"]})
    persona_b = await _create(client, auth_headers, avatar={"asset_id": asset_a["asset_id"]})
    kept = await client.patch(
        f"/api/v1/personas/{persona_a['id']}",
        json={"avatar": {"asset_id": asset_b["asset_id"]}},
        headers=auth_headers,
    )
    assert kept.status_code == 200, kept.text
    assert await _asset_count(db, asset_a["asset_id"]) == 1
    assert await _asset_count(db, asset_b["asset_id"]) == 1
    assert store.get(asset_a_key) is not None
    assert (await client.get(asset_a["url"], headers=auth_headers)).status_code == 200
    replaced = await client.patch(
        f"/api/v1/personas/{persona_b['id']}",
        json={"avatar": {"asset_id": asset_c["asset_id"]}},
        headers=auth_headers,
    )
    assert replaced.status_code == 200, replaced.text
    assert await _asset_count(db, asset_a["asset_id"]) == 0
    assert store.get(asset_a_key) is None
    assert store.get(asset_a_thumb_key) is None
    assert (await client.get(asset_a["url"], headers=auth_headers)).status_code == 404

    # Draft replace/discard reclaims staged-only assets.
    draft_asset = (await _upload(client, auth_headers, _image_bytes("png", size=(40, 40)))).json()
    draft_row = (await _asset_rows(db, draft_asset["asset_id"]))[0]
    draft_object_key = draft_row.object_key
    draft_thumb_key = draft_row.thumb_object_key
    admin_created = await client.post(
        "/api/v1/admin/personas",
        json={"name": "Draft reclaim", "prompt_template": "Hi."},
        headers=auth_headers,
    )
    assert admin_created.status_code == 201, admin_created.text
    admin_id = admin_created.json()["id"]
    draft_patch = await client.patch(
        f"/api/v1/admin/personas/{admin_id}",
        json={"avatar": {"asset_id": draft_asset["asset_id"]}, "expected_revision": 0},
        headers=auth_headers,
    )
    assert draft_patch.status_code == 200, draft_patch.text
    assert await _asset_count(db, draft_asset["asset_id"]) == 1
    discard = await client.delete(f"/api/v1/admin/personas/{admin_id}/draft", headers=auth_headers)
    assert discard.status_code == 200, discard.text
    assert await _asset_count(db, draft_asset["asset_id"]) == 0
    assert store.get(draft_object_key) is None
    assert store.get(draft_thumb_key) is None
    assert (await client.get(draft_asset["url"], headers=auth_headers)).status_code == 404


async def test_admin_archive_reclaims_shared_and_unshared_assets(client, db, auth_headers):
    await _enable(db)
    shared = (await _upload(client, auth_headers, _image_bytes("png", size=(52, 52)))).json()
    created = await client.post(
        "/api/v1/admin/personas",
        json={
            "name": "Archive media",
            "prompt_template": "Hi.",
            "avatar": {"asset_id": shared["asset_id"]},
        },
        headers=auth_headers,
    )
    assert created.status_code == 201, created.text
    first_id = created.json()["id"]
    duplicate = await client.post(
        f"/api/v1/admin/personas/{first_id}/duplicate", headers=auth_headers
    )
    assert duplicate.status_code == 201, duplicate.text
    second_id = duplicate.json()["id"]
    assert duplicate.json()["avatar"]["asset_id"] == shared["asset_id"]
    assert await _asset_count(db, shared["asset_id"]) == 1
    shared_row = (await _asset_rows(db, shared["asset_id"]))[0]
    shared_object_key = shared_row.object_key
    shared_thumb_key = shared_row.thumb_object_key
    store = _current_store()

    archived_first = await client.post(
        f"/api/v1/admin/personas/{first_id}/archive", headers=auth_headers
    )
    assert archived_first.status_code == 200, archived_first.text
    assert await _asset_count(db, shared["asset_id"]) == 1
    assert store.get(shared_object_key) is not None
    assert (await client.get(shared["url"], headers=auth_headers)).status_code == 200

    archived_second = await client.post(
        f"/api/v1/admin/personas/{second_id}/archive", headers=auth_headers
    )
    assert archived_second.status_code == 200, archived_second.text
    assert await _asset_count(db, shared["asset_id"]) == 0
    assert store.get(shared_object_key) is None
    assert store.get(shared_thumb_key) is None
    assert (await client.get(shared["url"], headers=auth_headers)).status_code == 404


async def test_cross_user_authz_unknown_and_malformed_asset_paths(client, db, auth_headers):
    await _enable(db)
    owner = await _register(client, "media-private-owner@example.com")
    other = await _register(client, "media-private-other@example.com")
    asset = (
        await _upload(
            client,
            owner,
            _image_bytes("png", size=(64, 64)),
            kind="tag",
            filename="tag.png",
            content_type="image/png",
        )
    ).json()
    assert (await client.get(asset["url"], headers=owner)).status_code == 200
    assert (await client.get(asset["url"], headers=other)).status_code == 404
    assert (await client.get(asset["thumb_url"], headers=other)).status_code == 404
    assert (await client.get(asset["url"], headers=auth_headers)).status_code == 404

    cross_ref = await client.post(
        "/api/v1/personas",
        json={
            "name": "Cross ref",
            "prompt_template": "Hi.",
            "tags": [{"label": "Borrowed", "asset_id": asset["asset_id"]}],
        },
        headers=other,
    )
    assert cross_ref.status_code == 422, cross_ref.text
    assert cross_ref.json()["detail"]["code"] == "invalid_tags"

    assert (
        await client.get("/api/v1/personas/media/not-a-sha256", headers=owner)
    ).status_code == 404
    unknown = await client.get(f"/api/v1/personas/media/{'0' * 64}", headers=owner)
    assert unknown.status_code == 404
    assert unknown.json()["detail"]["code"] == "not_found"
    unauthenticated = await client.get(asset["url"])
    assert unauthenticated.status_code in (401, 403)


async def test_identical_content_stays_per_uploader_across_reclaim(client, db, auth_headers):
    await _enable(db)
    first_user = await _register(client, "media-same-a@example.com")
    second_user = await _register(client, "media-same-b@example.com")
    raw = _image_bytes("png", size=(64, 64))
    first = (await _upload(client, first_user, raw, kind="tag", filename="a.png")).json()
    second = (await _upload(client, second_user, raw, kind="tag", filename="b.png")).json()
    assert first["asset_id"] == second["asset_id"]
    assert await _asset_count(db, first["asset_id"]) == 2
    rows = await _asset_rows(db, first["asset_id"])
    first_row = next(row for row in rows if str(row.owner_user_id) == str(_uid(first_user)))
    second_row = next(row for row in rows if str(row.owner_user_id) == str(_uid(second_user)))
    first_object_key = first_row.object_key
    second_object_key = second_row.object_key
    store = _current_store()
    persona = await _create(
        client,
        first_user,
        tags=[{"label": "Own", "asset_id": first["asset_id"]}],
    )
    deleted = await client.delete(f"/api/v1/personas/{persona['id']}", headers=first_user)
    assert deleted.status_code == 204
    # Only the first uploader's row + objects are reclaimed; the second
    # uploader's identical content address still reads from their own object.
    assert await _asset_count(db, first["asset_id"]) == 1
    assert store.get(first_object_key) is None
    assert store.get(second_object_key) is not None
    assert (await client.get(first["url"], headers=second_user)).status_code == 200
    assert (await client.get(first["url"], headers=first_user)).status_code == 404
    assert (await client.get(first["url"], headers=auth_headers)).status_code == 404


async def test_account_erasure_cascades_owned_assets(client, db, auth_headers):
    await _enable(db)
    _admin = auth_headers
    owner = await _register(client, "media-erasure@example.com")
    asset = (await _upload(client, owner, _image_bytes("png", size=(60, 60)))).json()
    await _create(client, owner, avatar={"asset_id": asset["asset_id"]})
    assert await _asset_count(db, asset["asset_id"]) == 1
    # Delete the user row inside the test transaction (the production
    # DELETE /api/v1/me runs the same metadata cascade + the auth-store
    # object-erasure hook; invoking the sync auth kit from inside the
    # Postgres outer test transaction would deadlock on the uncommitted
    # persona FK lock, which the existing account-deletion test already
    # covers). Object erasure is exercised by the purge test below.
    from app.models.user_model import User
    from tests.conftest import user_id_from_headers

    user_id = uuid.UUID(user_id_from_headers(owner))
    user = await db.get(User, user_id)
    assert user is not None
    await db.delete(user)
    await db.flush()
    assert await _asset_count(db, asset["asset_id"]) == 0


async def test_purge_owner_assets_erases_uploaded_media(client, db, auth_headers):
    await _enable(db)
    owner = await _register(client, "media-purge@example.com")
    asset = (await _upload(client, owner, _image_bytes("png", size=(58, 58)))).json()
    assert await _asset_count(db, asset["asset_id"]) == 1
    row = (await _asset_rows(db, asset["asset_id"]))[0]
    row_object_key = row.object_key
    row_thumb_key = row.thumb_object_key
    store = _current_store()
    assert store.get(row_object_key) is not None
    assert store.get(row_thumb_key) is not None
    from app.models.user_model import User
    from app.services.persona_media_store import purge_owner_assets
    from tests.conftest import user_id_from_headers

    user_id = uuid.UUID(user_id_from_headers(owner))
    user = await db.get(User, user_id)
    assert user is not None
    assert await purge_owner_assets(db, user.id) >= 1
    # Object bytes are removed only after the metadata transaction commits.
    assert store.get(row_object_key) is not None
    assert store.get(row_thumb_key) is not None
    await db.commit()
    assert await _asset_count(db, asset["asset_id"]) == 0
    assert store.get(row_object_key) is None
    assert store.get(row_thumb_key) is None


async def test_export_includes_owned_media_assets(client, db, auth_headers):
    import anyio

    from app.models.user_model import User
    from app.services.admin.export_service import build_export, collect_user_data
    from app.services.profile.document_storage import document_storage
    from tests.conftest import user_id_from_headers

    await _enable(db)
    asset = (await _upload(client, auth_headers, _image_bytes("png", size=(70, 70)))).json()
    served = await client.get(asset["url"], headers=auth_headers)
    user_id = uuid.UUID(user_id_from_headers(auth_headers))
    data, _ = await collect_user_data(db, user_id)
    assert any(row["asset_id"] == asset["asset_id"] for row in data["persona_media"])
    user = await db.get(User, user_id)
    key = await build_export(db, user, uuid.uuid4())
    storage = document_storage()
    try:
        raw = await storage.aread_key(key)
        assert raw is not None
        with zipfile.ZipFile(io.BytesIO(raw)) as bundle:
            assert "persona_media.json" in bundle.namelist()
            assert f"persona_media/{asset['asset_id']}.png" in bundle.namelist()
            assert bundle.read(f"persona_media/{asset['asset_id']}.png") == served.content
    finally:
        await anyio.to_thread.run_sync(storage.delete_key, key)


def test_desktop_backup_restore_includes_persona_media_assets(tmp_path, monkeypatch):
    from app import backups
    from app.core.config import settings
    from app.local import run_migrations
    from app.services.persona_media_store import asset_object_key, asset_thumb_object_key
    from app.storage.object_storage import (
        BACKEND_LOCAL,
        ENTRYPOINT_SERVER,
        LocalObjectStore,
        StorageConfig,
    )

    data_dir = tmp_path
    db_path = data_dir / "app.db"
    monkeypatch.setattr(settings, "database_url", f"sqlite+aiosqlite:///{db_path}")
    monkeypatch.setattr(settings, "data_dir", data_dir, raising=False)
    run_migrations()
    owner_id = uuid.uuid4()
    asset_id = "b" * 64
    local_root = data_dir / "uploads"

    def _object_store() -> LocalObjectStore:
        return LocalObjectStore(
            StorageConfig(
                backend=BACKEND_LOCAL,
                entrypoint=ENTRYPOINT_SERVER,
                local_root=local_root,
                max_object_mb=25,
            ).validate()
        )

    object_key = asset_object_key(owner_id, asset_id)
    thumb_key = asset_thumb_object_key(owner_id, asset_id)
    store = _object_store()
    store.put(object_key, b"canonical-bytes", content_type="image/png")
    store.put(thumb_key, b"thumb-bytes", content_type="image/png")
    connection = sqlite3.connect(db_path)
    try:
        connection.execute(
            "INSERT INTO ai_persona_media_assets "
            "(id, asset_id, owner_user_id, kind, content_type, width, height, bytes, "
            "sha256, object_key, thumb_object_key, thumb_width, thumb_height, thumb_bytes, "
            "created_at, updated_at) VALUES (?, ?, ?, 'avatar', 'image/png', 16, 16, "
            "?, ?, ?, ?, 16, 16, ?, '2026-12-15 10:00:00', '2026-12-15 10:00:00')",
            (
                uuid.uuid4().hex,
                asset_id,
                owner_id.hex,
                len(b"canonical-bytes"),
                asset_id,
                object_key,
                thumb_key,
                len(b"thumb-bytes"),
            ),
        )
        connection.commit()
    finally:
        connection.close()
    archive = backups.create_backup(data_dir, config_dir=tmp_path / "config")
    connection = sqlite3.connect(db_path)
    try:
        connection.execute("DELETE FROM ai_persona_media_assets")
        connection.commit()
    finally:
        connection.close()
    for key in (object_key, thumb_key):
        assert store.delete(key) is True
    assert store.get(object_key) is None
    summary = backups.restore_backup(data_dir, archive, config_dir=tmp_path / "config")
    assert summary["db"] is True
    connection = sqlite3.connect(db_path)
    try:
        row = connection.execute(
            "SELECT asset_id, object_key, thumb_object_key FROM ai_persona_media_assets"
        ).fetchone()
        assert row is not None
        assert row[0] == asset_id
        assert row[1] == object_key
        assert row[2] == thumb_key
    finally:
        connection.close()
    restored_store = _object_store()
    assert restored_store.get(object_key) == b"canonical-bytes"
    assert restored_store.get(thumb_key) == b"thumb-bytes"


async def test_fake_object_store_cross_mode_and_partial_put_cleanup(db):
    from app.services import persona_media, persona_media_store
    from tests.persona_factory import make_user

    user = await make_user(db, email="fake-object-store@example.test")
    user_id = user.id
    normalized = persona_media.normalize_uploaded_image(
        _image_bytes("png", size=(64, 64)),
        kind="avatar",
        content_type="image/png",
    )
    fake = _MemoryObjectStore()
    row = await persona_media_store.store_asset(
        db,
        user,
        kind="avatar",
        normalized=normalized,
        store=fake,
    )
    first_asset_id = row.asset_id
    assert row.object_key == f"tenants/{user.id}/persona-media/{normalized.sha256}"
    assert row.thumb_object_key == (f"tenants/{user.id}/persona-media/{normalized.sha256}-thumb")
    assert len(fake.objects) == 2
    assert await persona_media_store.read_asset_bytes(row, store=fake) == normalized.data
    assert (
        await persona_media_store.read_asset_bytes(row, thumb=True, store=fake)
        == normalized.thumb_data
    )

    # A thumbnail-put failure cleans up the already-written canonical object
    # and leaves no metadata row behind.
    second = persona_media.normalize_uploaded_image(
        _image_bytes("png", size=(72, 72)),
        kind="avatar",
        content_type="image/png",
    )
    from app.storage.object_storage import StorageUnavailable

    failing = _MemoryObjectStore(fail_on_put_key_suffix="-thumb")
    with pytest.raises(StorageUnavailable):
        await persona_media_store.store_asset(
            db,
            user,
            kind="avatar",
            normalized=second,
            store=failing,
        )
    assert failing.objects == {}
    assert await _asset_count(db, second.sha256) == 0

    assert (
        await persona_media_store.reclaim_unreferenced_assets(
            db,
            {first_asset_id},
            owner_user_id=user_id,
            store=fake,
        )
        == 1
    )
    # Pending cleanup waits for commit so a rollback cannot orphan the row.
    assert fake.objects != {}
    await db.commit()
    assert fake.objects == {}
    assert await _asset_count(db, first_asset_id) == 0


async def test_media_get_skips_profile_header_but_writes_stay_profile_bound(
    client, db, auth_headers
):
    await _enable(db)
    owner = await _register(client, "media-cookie-owner@example.com")
    asset = (
        await _upload(
            client,
            owner,
            _image_bytes("png", size=(64, 64)),
            kind="avatar",
            filename="avatar.png",
            content_type="image/png",
        )
    ).json()
    cookie_only = {k: v for k, v in owner.items() if k.lower() == "cookie"}
    served = await client.get(asset["url"], headers=cookie_only)
    assert served.status_code == 200, served.text
    thumb = await client.get(asset["thumb_url"], headers=cookie_only)
    assert thumb.status_code == 200, thumb.text
    alias_url = asset["url"].replace("/api/v1/personas/media/", "/api/v1/ai/personas/media/")
    assert (await client.get(alias_url, headers=cookie_only)).status_code == 200

    foreign = await _register(client, "media-cookie-foreign@example.com")
    foreign_cookie = {k: v for k, v in foreign.items() if k.lower() == "cookie"}
    assert (await client.get(asset["url"], headers=foreign_cookie)).status_code == 404
    assert (await client.get(asset["thumb_url"], headers=foreign_cookie)).status_code == 404

    # Exemption is GET/HEAD-only: writes (including media upload) still need
    # the X-Profile-Id binding in server mode.
    stripped = {k: v for k, v in owner.items() if k.lower() != "x-profile-id"}
    blocked = await client.post(
        "/api/v1/personas",
        json={"name": "No profile header", "prompt_template": "Hi."},
        headers=stripped,
    )
    assert blocked.status_code == 400
    assert blocked.json()["detail"] == "X-Profile-Id required"
    blocked_upload = await _upload(
        client, stripped, _image_bytes("png", size=(32, 32)), filename="blocked.png"
    )
    assert blocked_upload.status_code == 400
    assert blocked_upload.json()["detail"] == "X-Profile-Id required"


async def test_second_admin_reads_and_saves_draft_only_asset(client, db, auth_headers):
    from tests.conftest import mint_session_headers

    await _enable(db)
    admin_b = mint_session_headers(email="media-admin-b@example.com", is_admin=True)
    asset = (
        await _upload(
            client,
            auth_headers,
            _image_bytes("png", size=(96, 96)),
            kind="avatar",
            filename="draft.png",
            content_type="image/png",
        )
    ).json()
    created = await client.post(
        "/api/v1/admin/personas",
        json={"name": "Shared draft media", "prompt_template": "Original."},
        headers=auth_headers,
    )
    assert created.status_code == 201, created.text
    persona_id = created.json()["id"]
    staged = await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={
            "avatar": {"asset_id": asset["asset_id"], "url": asset["url"]},
            "expected_revision": 0,
        },
        headers=auth_headers,
    )
    assert staged.status_code == 200, staged.text

    # The asset is referenced only by the staged draft; another admin can
    # read it and save the same draft, while a non-admin still cannot.
    assert (await client.get(asset["url"], headers=admin_b)).status_code == 200
    assert (await client.get(asset["thumb_url"], headers=admin_b)).status_code == 200
    seen = await client.get(f"/api/v1/admin/personas/{persona_id}", headers=admin_b)
    assert seen.status_code == 200, seen.text
    assert seen.json()["avatar"]["asset_id"] == asset["asset_id"]

    saved = await client.patch(
        f"/api/v1/admin/personas/{persona_id}",
        json={
            "name": "Shared draft media B",
            "avatar": {"asset_id": asset["asset_id"], "url": asset["url"]},
            "expected_revision": 1,
        },
        headers=admin_b,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["avatar"]["asset_id"] == asset["asset_id"]

    other = await _register(client, "media-draft-nonadmin@example.com")
    assert (await client.get(asset["url"], headers=other)).status_code == 404
    assert (await client.get(asset["thumb_url"], headers=other)).status_code == 404
    refused = await client.post(
        "/api/v1/personas",
        json={
            "name": "Borrowed draft asset",
            "prompt_template": "Hi.",
            "avatar": {"asset_id": asset["asset_id"]},
        },
        headers=other,
    )
    assert refused.status_code == 422, refused.text
    assert refused.json()["detail"]["code"] == "invalid_avatar"


async def test_reclaim_keeps_bytes_on_audit_rollback_and_removes_after_commit(
    client, db, auth_headers, monkeypatch
):
    from app.services import personas as persona_service

    await _enable(db)
    asset = (
        await _upload(
            client,
            auth_headers,
            _image_bytes("png", size=(88, 88)),
            kind="avatar",
            filename="rollback.png",
            content_type="image/png",
        )
    ).json()
    row = (await _asset_rows(db, asset["asset_id"]))[0]
    object_key = row.object_key
    thumb_key = row.thumb_object_key
    store = _current_store()
    created = await client.post(
        "/api/v1/admin/personas",
        json={
            "name": "Rollback media",
            "prompt_template": "Hi.",
            "avatar": {"asset_id": asset["asset_id"], "url": asset["url"]},
        },
        headers=auth_headers,
    )
    assert created.status_code == 201, created.text
    persona_id = created.json()["id"]
    assert store.get(object_key) is not None
    assert store.get(thumb_key) is not None

    real_emit = persona_service.admin_audit.emit

    async def broken(*args, **kwargs):
        raise RuntimeError("audit lane down")

    monkeypatch.setattr(persona_service.admin_audit, "emit", broken)
    with pytest.raises(RuntimeError):
        await client.post(f"/api/v1/admin/personas/{persona_id}/archive", headers=auth_headers)

    # The failed transaction rolled back: metadata and object bytes remain,
    # and the old persona reference still serves the asset.
    assert await _asset_count(db, asset["asset_id"]) == 1
    assert store.get(object_key) is not None
    assert store.get(thumb_key) is not None
    still_served = await client.get(asset["url"], headers=auth_headers)
    assert still_served.status_code == 200, still_served.text
    detail = await client.get(f"/api/v1/admin/personas/{persona_id}", headers=auth_headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["status"] == "published"
    assert detail.json()["avatar"]["asset_id"] == asset["asset_id"]

    monkeypatch.setattr(persona_service.admin_audit, "emit", real_emit)
    archived = await client.post(
        f"/api/v1/admin/personas/{persona_id}/archive", headers=auth_headers
    )
    assert archived.status_code == 200, archived.text
    assert await _asset_count(db, asset["asset_id"]) == 0
    assert store.get(object_key) is None
    assert store.get(thumb_key) is None
    assert (await client.get(asset["url"], headers=auth_headers)).status_code == 404


async def test_serve_missing_object_404_and_storage_errors_are_clean(
    client, db, auth_headers, monkeypatch
):
    from app.services import persona_media_store
    from app.storage.object_storage import StorageUnavailable

    await _enable(db)
    asset = (await _upload(client, auth_headers, _image_bytes("png", size=(62, 62)))).json()

    monkeypatch.setattr(persona_media_store, "current_store", lambda: _MemoryObjectStore())
    missing = await client.get(asset["url"], headers=auth_headers)
    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "not_found"

    class _FailingGetStore(_MemoryObjectStore):
        def get(self, key):
            del key
            raise StorageUnavailable("secret-provider-get-detail")

    monkeypatch.setattr(persona_media_store, "current_store", lambda: _FailingGetStore())
    failed = await client.get(asset["url"], headers=auth_headers)
    assert failed.status_code == 503
    assert "secret-provider-get-detail" not in failed.text
    assert failed.json()["detail"] == "Object storage is temporarily unavailable"

    class _FailingPutStore(_MemoryObjectStore):
        def put(self, key, data, *, content_type=None, metadata=None):
            del key, data, content_type, metadata
            raise StorageUnavailable("secret-provider-put-detail")

    monkeypatch.setattr(persona_media_store, "current_store", lambda: _FailingPutStore())
    upload_failed = await _upload(client, auth_headers, _image_bytes("png", size=(68, 68)))
    assert upload_failed.status_code == 503
    assert "secret-provider-put-detail" not in upload_failed.text
    assert upload_failed.json()["detail"] == "Object storage is temporarily unavailable"
