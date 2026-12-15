"""Persona avatar/tag media validation and canonicalization.

The media contract is shared with the family persona schema: base64
``data:image/(png|jpeg|webp);base64,...`` URLs only, decoded caps (96 KiB
avatar, 32 KiB tag logo), an aggregate per-request media cap, real image
decoding through Pillow, dimension/pixel caps, animation rejection, EXIF/GPS
stripping and a canonical re-encode in the declared format. Remote URLs and
SVG are never accepted.
"""

from __future__ import annotations

import base64
import binascii
import io
import re
import unicodedata
import warnings
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError

AVATAR_MAX_BYTES = 96 * 1024
TAG_IMAGE_MAX_BYTES = 32 * 1024
MAX_TOTAL_MEDIA_BYTES = 350 * 1024
MAX_IMAGE_DIMENSION = 4096
MAX_IMAGE_PIXELS = MAX_IMAGE_DIMENSION * MAX_IMAGE_DIMENSION
AVATAR_LONG_EDGE = 1024
TAG_LONG_EDGE = 512
MAX_TAGS = 8
MAX_TAG_LABEL_CHARS = 32
MAX_TAG_ICON_CHARS = 16

_DATA_URL_RE = re.compile(r"^data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/]+={0,2})$")
_PIL_FORMAT = {"png": "PNG", "jpeg": "JPEG", "webp": "WEBP"}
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


def _encoded_limit(max_bytes: int) -> int:
    return ((max_bytes + 2) // 3) * 4


def _sniff(kind: str, raw: bytes) -> bool:
    if kind == "png":
        return raw.startswith(b"\x89PNG\r\n\x1a\n")
    if kind == "jpeg":
        return raw.startswith(b"\xff\xd8\xff")
    return len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"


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

    expected_format = _PIL_FORMAT[kind]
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
    encoded = base64.b64encode(output).decode("ascii")
    return NormalizedMedia(data_url=f"data:image/{kind};base64,{encoded}", byte_size=len(output))


def normalize_avatar_url(value: str) -> NormalizedMedia:
    return normalize_data_url(
        value,
        max_bytes=AVATAR_MAX_BYTES,
        long_edge=AVATAR_LONG_EDGE,
        code="invalid_avatar",
        subject="Avatar",
    )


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
    """Validate tags and return ``(normalized_rows, total_media_bytes)``."""
    if len(tags) > MAX_TAGS:
        raise MediaValidationError("invalid_tags", f"At most {MAX_TAGS} tags are allowed")
    seen: set[str] = set()
    normalized: list[dict[str, str]] = []
    media_bytes = 0
    for raw_tag in tags:
        if isinstance(raw_tag, dict):
            label_value = raw_tag.get("label", "")
            icon_value = raw_tag.get("icon")
            image_value = raw_tag.get("image_url")
        else:
            label_value = getattr(raw_tag, "label", "")
            icon_value = getattr(raw_tag, "icon", None)
            image_value = getattr(raw_tag, "image_url", None)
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
        image = image_value.strip() if isinstance(image_value, str) else ""
        row: dict[str, str] = {"label": label}
        if icon:
            row["icon"] = icon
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


def media_byte_size(avatar: dict[str, str] | None, tags: Sequence[dict[str, str]]) -> int:
    """Decoded bytes of already-normalized media (used for list budgets)."""
    total = 0
    urls: list[str] = []
    if isinstance(avatar, dict) and isinstance(avatar.get("data_url"), str):
        urls.append(avatar["data_url"])
    for tag in tags or []:
        if isinstance(tag, dict) and isinstance(tag.get("image_url"), str):
            urls.append(tag["image_url"])
    for url in urls:
        _, _, payload = url.partition(",")
        try:
            total += len(base64.b64decode(payload, validate=False))
        except (binascii.Error, ValueError):
            continue
    return total
