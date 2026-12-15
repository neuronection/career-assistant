"""Persona avatar/tag media validation and canonicalization.

The media contract is shared with the family persona schema: base64
``data:image/(png|jpeg|webp);base64,...`` URLs, uploaded images and the
same-origin content-addressed asset references used by web products. Decoded
caps (96 KiB avatar, 32 KiB tag logo), an aggregate per-persona media cap,
real image decoding through Pillow, dimension/pixel caps, animation
rejection, EXIF/GPS stripping and a canonical re-encode keep both the inline
and upload paths on one set of rules. Remote URLs and SVG are never accepted.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import re
import unicodedata
import warnings
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from PIL import Image, ImageOps, UnidentifiedImageError

AVATAR_MAX_BYTES = 96 * 1024
TAG_IMAGE_MAX_BYTES = 32 * 1024
MAX_TOTAL_MEDIA_BYTES = 350 * 1024
MAX_IMAGE_DIMENSION = 4096
MAX_IMAGE_PIXELS = MAX_IMAGE_DIMENSION * MAX_IMAGE_DIMENSION
AVATAR_LONG_EDGE = 512
TAG_LONG_EDGE = 128
AVATAR_THUMB_LONG_EDGE = 128
TAG_THUMB_LONG_EDGE = 64
MAX_MEDIA_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_TAGS = 8
MAX_TAG_LABEL_CHARS = 32
MAX_TAG_ICON_CHARS = 16

ASSET_ID_RE = re.compile(r"^[0-9a-f]{64}$")
MEDIA_PATH_PREFIX = "/api/v1/personas/media"
MEDIA_PATH_RE = re.compile(r"^/api/v1/personas/media/([0-9a-f]{64})(/thumb)?$")
_DATA_URL_RE = re.compile(r"^data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/]+={0,2})$")
_PIL_FORMAT = {"png": "PNG", "jpeg": "JPEG", "webp": "WEBP"}
_MIME_KIND = {
    "image/png": "png",
    "image/jpeg": "jpeg",
    "image/jpg": "jpeg",
    "image/webp": "webp",
}
_GENERIC_MIME = {"", "application/octet-stream", "binary/octet-stream"}
_JPEG_QUALITY = 90
_WEBP_QUALITY = 90


class MediaValidationError(ValueError):
    """Typed media failure (status 422, named code)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class NormalizedMedia:
    data_url: str
    byte_size: int


@dataclass(frozen=True)
class NormalizedImage:
    """Canonical uploaded image bytes plus its bounded thumbnail."""

    data: bytes
    content_type: str
    format: str
    width: int
    height: int
    byte_size: int
    sha256: str
    thumb_data: bytes
    thumb_width: int
    thumb_height: int
    thumb_byte_size: int


def _encoded_limit(max_bytes: int) -> int:
    return ((max_bytes + 2) // 3) * 4


def _sniff(kind: str, raw: bytes) -> bool:
    if kind == "png":
        return raw.startswith(b"\x89PNG\r\n\x1a\n")
    if kind == "jpeg":
        return raw.startswith(b"\xff\xd8\xff")
    return len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"


def _sniff_kind(raw: bytes) -> str | None:
    for kind in ("png", "jpeg", "webp"):
        if _sniff(kind, raw):
            return kind
    return None


def _check_dimensions(width: int, height: int, *, code: str, subject: str) -> None:
    if width <= 0 or height <= 0:
        raise MediaValidationError(code, f"{subject} has no pixels")
    if (
        width > MAX_IMAGE_DIMENSION
        or height > MAX_IMAGE_DIMENSION
        or (width * height) > MAX_IMAGE_PIXELS
    ):
        raise MediaValidationError(
            code,
            f"{subject} must be at most {MAX_IMAGE_DIMENSION}x{MAX_IMAGE_DIMENSION} pixels",
        )


def _flatten_rgb(image: Image.Image) -> Image.Image:
    if image.mode == "RGB":
        return image
    if image.mode in {"RGBA", "LA", "P"}:
        canvas = Image.new("RGB", image.size, (255, 255, 255))
        rgba = image.convert("RGBA")
        canvas.paste(rgba, mask=rgba.split()[3])
        return canvas
    return image.convert("RGB")


def _downscale(image: Image.Image, long_edge: int) -> Image.Image:
    width, height = image.size
    longest = max(width, height)
    if longest <= long_edge:
        return image
    factor = long_edge / longest
    return image.resize(
        (max(1, round(width * factor)), max(1, round(height * factor))),
        Image.Resampling.LANCZOS,
    )


def _encode(image: Image.Image, kind: str) -> bytes:
    buffer = io.BytesIO()
    if kind == "png":
        image.save(buffer, format="PNG", optimize=True)
    elif kind == "jpeg":
        image.save(buffer, format="JPEG", quality=_JPEG_QUALITY, optimize=True)
    else:
        image.save(buffer, format="WEBP", quality=_WEBP_QUALITY, method=4)
    return buffer.getvalue()


def _prepare_image(
    raw: bytes,
    *,
    kind: str,
    max_bytes: int,
    long_edge: int,
    thumb_long_edge: int | None,
    code: str,
    subject: str,
) -> tuple[bytes, str, int, int, bytes | None, int, int]:
    expected_format = _PIL_FORMAT[kind]
    prepared: Image.Image | None = None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as probe:
                if probe.format != expected_format:
                    raise MediaValidationError(
                        code, f"{subject} content does not match the declared image type"
                    )
                _check_dimensions(*probe.size, code=code, subject=subject)
                if getattr(probe, "n_frames", 1) != 1:
                    raise MediaValidationError(code, f"{subject} must not be animated")
                probe.verify()
            with Image.open(io.BytesIO(raw)) as source:
                source.load()
                if source.format != expected_format:
                    raise MediaValidationError(
                        code, f"{subject} content does not match the declared image type"
                    )
                if getattr(source, "n_frames", 1) != 1:
                    raise MediaValidationError(code, f"{subject} must not be animated")
                oriented = ImageOps.exif_transpose(source)
                clean = oriented.copy()
                clean.info = {}
                needs_flatten = (
                    kind == "jpeg"
                    or (kind == "webp" and clean.mode not in {"RGB", "RGBA"})
                    or (kind == "png" and clean.mode not in {"RGB", "RGBA", "P", "L", "LA"})
                )
                if needs_flatten:
                    clean = _flatten_rgb(clean)
                prepared = _downscale(clean, long_edge)
                output = _encode(prepared, kind)
    except MediaValidationError:
        raise
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        SyntaxError,
        ValueError,
    ) as exc:
        raise MediaValidationError(code, f"{subject} image could not be decoded") from exc
    if not output:
        raise MediaValidationError(code, f"{subject} image could not be encoded")
    if len(output) > max_bytes:
        raise MediaValidationError(
            code, f"{subject} must be at most {max_bytes // 1024} KiB after normalization"
        )
    width, height = prepared.size
    thumb_output: bytes | None = None
    thumb_width = thumb_height = 0
    if thumb_long_edge is not None:
        thumb_prepared = _downscale(prepared.copy(), thumb_long_edge)
        thumb_output = _encode(thumb_prepared, kind)
        if not thumb_output:
            raise MediaValidationError(code, f"{subject} image could not be encoded")
        if len(thumb_output) > max_bytes:
            raise MediaValidationError(code, f"{subject} thumbnail is too large")
        thumb_width, thumb_height = thumb_prepared.size
    return output, kind, width, height, thumb_output, thumb_width, thumb_height


def _declared_kind_for_upload(
    raw: bytes, content_type: str | None, *, code: str, subject: str
) -> str:
    kind = _sniff_kind(raw)
    if kind is None:
        raise MediaValidationError(code, f"{subject} must be a PNG, JPEG or WebP image")
    declared = (content_type or "").split(";", 1)[0].strip().lower()
    if declared not in _GENERIC_MIME:
        declared_kind = _MIME_KIND.get(declared)
        if declared_kind is None:
            raise MediaValidationError(code, f"{subject} must be a PNG, JPEG or WebP image")
        if declared_kind != kind:
            raise MediaValidationError(
                code, f"{subject} content does not match the declared image type"
            )
    return kind


def normalize_data_url(
    value: str,
    *,
    max_bytes: int,
    long_edge: int,
    code: str,
    subject: str,
) -> NormalizedMedia:
    """Validate and canonically re-encode one image data URL."""
    if not isinstance(value, str):
        raise MediaValidationError(code, f"{subject} must be an image data URL")
    match = _DATA_URL_RE.fullmatch(value)
    if match is None:
        raise MediaValidationError(code, f"{subject} must be a base64 PNG, JPEG or WebP data URL")
    kind, payload = match.groups()
    if len(payload) > _encoded_limit(max_bytes):
        raise MediaValidationError(
            code, f"{subject} must be at most {max_bytes // 1024} KiB decoded"
        )
    try:
        raw = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise MediaValidationError(code, f"{subject} is not valid base64") from exc
    if not raw:
        raise MediaValidationError(code, f"{subject} is empty")
    if len(raw) > max_bytes:
        raise MediaValidationError(
            code, f"{subject} must be at most {max_bytes // 1024} KiB decoded"
        )
    if not _sniff(kind, raw):
        raise MediaValidationError(
            code, f"{subject} content does not match the declared image type"
        )
    output, _format, _width, _height, _thumb, _tw, _th = _prepare_image(
        raw,
        kind=kind,
        max_bytes=max_bytes,
        long_edge=long_edge,
        thumb_long_edge=None,
        code=code,
        subject=subject,
    )
    encoded = base64.b64encode(output).decode("ascii")
    return NormalizedMedia(data_url=f"data:image/{kind};base64,{encoded}", byte_size=len(output))


def normalize_uploaded_image(
    raw: bytes,
    *,
    kind: Literal["avatar", "tag"],
    content_type: str | None = None,
) -> NormalizedImage:
    """Validate and canonicalize one uploaded image file for ``kind``."""
    code = "invalid_avatar" if kind == "avatar" else "invalid_tags"
    subject = "Avatar" if kind == "avatar" else "Tag image"
    if not isinstance(raw, (bytes, bytearray)):
        raise MediaValidationError(code, f"{subject} must be an image file")
    raw = bytes(raw)
    if not raw:
        raise MediaValidationError(code, f"{subject} is empty")
    if len(raw) > MAX_MEDIA_UPLOAD_BYTES:
        raise MediaValidationError("payload_too_large", f"{subject} must be at most 5 MiB")
    try:
        image_kind = _declared_kind_for_upload(raw, content_type, code=code, subject=subject)
    except MediaValidationError:
        raise
    max_bytes = AVATAR_MAX_BYTES if kind == "avatar" else TAG_IMAGE_MAX_BYTES
    long_edge = AVATAR_LONG_EDGE if kind == "avatar" else TAG_LONG_EDGE
    thumb_long_edge = AVATAR_THUMB_LONG_EDGE if kind == "avatar" else TAG_THUMB_LONG_EDGE
    output, _format, width, height, thumb_output, tw, th = _prepare_image(
        raw,
        kind=image_kind,
        max_bytes=max_bytes,
        long_edge=long_edge,
        thumb_long_edge=thumb_long_edge,
        code=code,
        subject=subject,
    )
    assert thumb_output is not None
    digest = hashlib.sha256(output).hexdigest()
    return NormalizedImage(
        data=output,
        content_type=f"image/{image_kind}",
        format=image_kind,
        width=width,
        height=height,
        byte_size=len(output),
        sha256=digest,
        thumb_data=thumb_output,
        thumb_width=tw,
        thumb_height=th,
        thumb_byte_size=len(thumb_output),
    )


def normalize_avatar_url(value: str) -> NormalizedMedia:
    return normalize_data_url(
        value,
        max_bytes=AVATAR_MAX_BYTES,
        long_edge=AVATAR_LONG_EDGE,
        code="invalid_avatar",
        subject="Avatar",
    )


def media_url(asset_id: str, *, thumb: bool = False) -> str:
    """Canonical same-origin media GET path for one content-addressed asset."""
    suffix = "/thumb" if thumb else ""
    return f"{MEDIA_PATH_PREFIX}/{asset_id}{suffix}"


def media_url_matches(asset_id: str, url: object) -> bool:
    """True when ``url`` is one of ``asset_id``'s canonical media paths."""
    if not isinstance(url, str):
        return False
    match = MEDIA_PATH_RE.fullmatch(url)
    return match is not None and match.group(1) == asset_id


def _tag_key(label: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", label).casefold().split())


@dataclass(frozen=True)
class TagInput:
    label: str
    icon: str | None = None
    image_url: str | None = None


def normalize_tags(
    tags: Sequence[Any],
    *,
    remaining_media_bytes: int | None = None,
) -> tuple[list[dict[str, str]], int]:
    """Validate tags and return ``(normalized_rows, total_media_bytes)``.

    Asset-reference rows (``asset_id``/``url``) are shape-checked here; the
    persona service resolves their existence, kind and access against the
    database.
    """
    if len(tags) > MAX_TAGS:
        raise MediaValidationError("invalid_tags", f"At most {MAX_TAGS} tags are allowed")
    seen: set[str] = set()
    normalized: list[dict[str, str]] = []
    media_bytes = 0
    for raw_tag in tags:
        if isinstance(raw_tag, dict):
            label_value = raw_tag.get("label") or ""
            icon_value = raw_tag.get("icon")
            image_value = raw_tag.get("image_url")
            asset_id_value = raw_tag.get("asset_id")
            url_value = raw_tag.get("url")
        else:
            label_value = getattr(raw_tag, "label", "") or ""
            icon_value = getattr(raw_tag, "icon", None)
            image_value = getattr(raw_tag, "image_url", None)
            asset_id_value = getattr(raw_tag, "asset_id", None)
            url_value = getattr(raw_tag, "url", None)
        if not isinstance(label_value, str):
            raise MediaValidationError("invalid_tags", "Tag label must be text")
        label = label_value.strip()
        if not 1 <= len(label) <= MAX_TAG_LABEL_CHARS:
            raise MediaValidationError(
                "invalid_tags", f"Tag label must be 1 to {MAX_TAG_LABEL_CHARS} characters"
            )
        key = _tag_key(label)
        if key in seen:
            raise MediaValidationError("duplicate_tag", "Duplicate tag label")
        seen.add(key)
        icon = icon_value.strip() if isinstance(icon_value, str) else ""
        if len(icon) > MAX_TAG_ICON_CHARS:
            raise MediaValidationError(
                "invalid_tags", f"Tag icon must be at most {MAX_TAG_ICON_CHARS} characters"
            )
        row: dict[str, str] = {"label": label}
        if icon:
            row["icon"] = icon
        image = image_value.strip() if isinstance(image_value, str) else ""
        if asset_id_value is not None or url_value is not None:
            if not isinstance(asset_id_value, str) or not ASSET_ID_RE.fullmatch(asset_id_value):
                raise MediaValidationError("invalid_tags", "Tag image asset_id is invalid")
            if url_value is not None and not media_url_matches(asset_id_value, url_value):
                raise MediaValidationError("invalid_tags", "Tag image url must be same-origin")
            row["asset_id"] = asset_id_value
            row["url"] = media_url(asset_id_value)
        if image:
            normalized_image = normalize_data_url(
                image,
                max_bytes=TAG_IMAGE_MAX_BYTES,
                long_edge=TAG_LONG_EDGE,
                code="invalid_tags",
                subject="Tag image",
            )
            row["image_url"] = normalized_image.data_url
            media_bytes += normalized_image.byte_size
            if remaining_media_bytes is not None and media_bytes > remaining_media_bytes:
                raise MediaValidationError(
                    "media_too_large",
                    f"Total avatar and tag media must be at most "
                    f"{MAX_TOTAL_MEDIA_BYTES // 1024} KiB decoded",
                )
        normalized.append(row)
    return normalized, media_bytes


def media_byte_size(
    avatar: Mapping[str, object] | None,
    tags: Sequence[Mapping[str, object]],
) -> int:
    """Decoded bytes of already-normalized data-URL media (list budgets)."""
    total = 0
    urls: list[str] = []
    if isinstance(avatar, dict) and isinstance(avatar.get("data_url"), str):
        urls.append(str(avatar["data_url"]))
    for tag in tags or []:
        if isinstance(tag, dict) and isinstance(tag.get("image_url"), str):
            urls.append(str(tag["image_url"]))
    for url in urls:
        _, _, payload = url.partition(",")
        try:
            total += len(base64.b64decode(payload, validate=False))
        except (binascii.Error, ValueError):
            continue
    return total
