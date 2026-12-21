import asyncio
import io
import re
import threading
import warnings
import weakref
from collections import OrderedDict
from datetime import UTC, datetime
from uuid import UUID

import anyio
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.enums import CareerStage, OnboardingPath
from app.schemas.application import FollowupRuleIn, FollowupRuleOut, FollowupSurfaceOut
from app.schemas.background_job import EnqueueResponse
from app.schemas.bootstrap import BootstrapOut
from app.schemas.i18n import LocaleIn, MeLocaleStateOut
from app.schemas.radar import RadarIn, RadarOut
from app.schemas.user_profile_envelope import UserProfileEnvelope, UserProfileLinkOut
from app.services.deps import get_current_user, get_profile_id
from app.services.postings.radar_service import get_radar, upsert_radar
from app.services.profile.account_service import request_export

router = APIRouter(prefix="/me", tags=["me"])


class StageIn(BaseModel):
    """None clears the explicit stage (falls back to the derivation)."""

    career_stage: CareerStage | None = None


class OnboardingPathIn(BaseModel):
    """None clears the start path (back to the hero picker)."""

    path: OnboardingPath | None = None


class AiSetupPrefsIn(BaseModel):
    """First-run AI setup step skip state (typed `profiles.preferences` key)."""

    dismissed: bool = True


async def _fit_stale(db, user_id) -> bool:
    """True while fits are being recomputed or still on an old version."""
    from sqlalchemy import select

    from app.models.background_job_model import BackgroundJob
    from app.models.enums import BackgroundJobStatus, BackgroundJobType
    from app.models.matching_model import MatchInsight
    from app.services.postings.fit.dimensions import FIT_VERSION

    pending = (
        (
            await db.execute(
                select(BackgroundJob.id)
                .where(
                    BackgroundJob.user_id == user_id,
                    BackgroundJob.job_type == BackgroundJobType.FIT_REFIT.value,
                    BackgroundJob.status.in_(
                        [
                            BackgroundJobStatus.QUEUED.value,
                            BackgroundJobStatus.RUNNING.value,
                        ]
                    ),
                )
                .limit(1)
            )
        )
        .scalars()
        .first()
    )
    if pending is not None:
        return True
    off_version = (
        (
            await db.execute(
                select(MatchInsight.id)
                .where(
                    MatchInsight.user_id == user_id,
                    MatchInsight.fit_version != FIT_VERSION,
                )
                .limit(1)
            )
        )
        .scalars()
        .first()
    )
    return off_version is not None


async def _reference_bank_states(db) -> dict:
    """Which reference banks a fresh instance is still missing.

    Each flag is ``true`` when the bank has no usable row: an active
    assessment question, a published bank CV layout, a published metric
    dimension, or any skill-pack row (drafts count as loaded)."""
    from sqlalchemy import select

    from app.models.assessment_model import AssessmentQuestion
    from app.models.cv_template_model import CvTemplate
    from app.models.enums import CvTemplateStatus, QuestionStatus
    from app.models.metric_model import MetricDimension
    from app.models.skill_pack_model import AISkillPack

    assessment = (
        await db.scalar(
            select(AssessmentQuestion.id)
            .where(
                AssessmentQuestion.run_id.is_(None),
                AssessmentQuestion.status == QuestionStatus.ACTIVE.value,
            )
            .limit(1)
        )
    ) is None
    cv_templates = (
        await db.scalar(
            select(CvTemplate.id)
            .where(
                CvTemplate.author_key == "bank",
                CvTemplate.status == CvTemplateStatus.PUBLISHED.value,
            )
            .limit(1)
        )
    ) is None
    metrics = (
        await db.scalar(
            select(MetricDimension.id).where(MetricDimension.status == "published").limit(1)
        )
    ) is None
    skill_packs = (await db.scalar(select(AISkillPack.id).limit(1))) is None
    return {
        "assessment": assessment,
        "cv_templates": cv_templates,
        "metrics": metrics,
        "skill_packs": skill_packs,
    }


async def _bootstrap_payload(db, profile) -> dict:
    """Shared shape for GET /me/bootstrap and PUT /me/stage (plans 25+27)."""
    from sqlalchemy import select

    from app.ai.status import ai_status
    from app.models.engagement_model import NotificationRule
    from app.models.enums import NotificationRuleKind
    from app.models.job_model import Job
    from app.services.notification_channels import available_channels
    from app.services.profile.experience_service import ExperienceService
    from app.services.profile.stages_service import (
        effective_stage,
        feature_flags,
        stage_preset,
    )

    stage, source = effective_stage(
        profile.basics or {}, await ExperienceService(db).stage_dicts(profile.user_id)
    )
    stored = (profile.preferences or {}).get("scoring_weights")
    target_families: list[str] = []
    rules = (
        (
            await db.execute(
                select(NotificationRule).where(
                    NotificationRule.user_id == profile.user_id,
                    NotificationRule.kind == NotificationRuleKind.NEW_POSTING_MATCH.value,
                    NotificationRule.enabled.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    for rule in rules:
        target_families.extend(rule.params.get("family_keys") or [])
    catalog_empty = (
        await db.scalar(select(Job.id).where(Job.status == "published").limit(1))
    ) is None
    reference_banks = await _reference_bank_states(db)
    return {
        "career_stage": stage.value,
        "stage_source": source,
        "catalog_empty": catalog_empty,
        "reference_banks": reference_banks,
        "onboarding_path": (profile.basics or {}).get("onboarding_path"),
        "features": feature_flags(stage),
        "suggested_scoring_weights": stage_preset(stage),
        "effective_scoring_weights": stored or stage_preset(stage),
        "weights_overridden": bool(stored),
        "fit_stale": await _fit_stale(db, profile.user_id),
        "target_mode": bool(target_families),
        "target_families": sorted(set(target_families)),
        "notification_channels": available_channels(),
        "ai": (
            await ai_status(
                db,
                profile.user_id,
                setup_dismissed=bool((profile.preferences or {}).get("ai_setup_dismissed")),
            )
        ).payload(),
    }


_LINK_KINDS = {"linkedin", "github", "portfolio", "website", "other"}
# The family schema's timezone pattern: `UTC` or an `Area/City` IANA zone.
# Career's editor accepts any `ZoneInfo` name, so the read path keeps the
# envelope schema-valid by dropping a zone the contract cannot express.
_TIMEZONE_PATTERN = re.compile(r"^(?:UTC|[A-Za-z0-9_+\-]+(?:/[A-Za-z0-9_+\-]+)+)$")

_AVATAR_PATH = "/api/v1/me/profile/avatar"
_AVATAR_MIME_BY_FORMAT = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}
_AVATAR_MAX_EDGE = 4096
_AVATAR_MAX_PIXELS = 16_777_216
_AVATAR_CACHE_CONTROL = "private, max-age=300"
_PHOTO_CHUNK_SIZE = 64 * 1024
_AVATAR_CACHE_MAX_ENTRIES = 8
_AVATAR_CACHE_MAX_BYTES = 16 * 1024 * 1024
_AVATAR_DECODE_CONCURRENCY = 4
_AVATAR_JPEG_QUALITY = 90
_AVATAR_WEBP_QUALITY = 90
_avatar_cache: OrderedDict[tuple[str, datetime], tuple[str, bytes]] = OrderedDict()
_avatar_cache_lock = threading.Lock()
_avatar_decode_limiters: weakref.WeakKeyDictionary[
    asyncio.AbstractEventLoop, anyio.CapacityLimiter
] = weakref.WeakKeyDictionary()


def _iso_utc(value: datetime) -> str:
    """UTC ISO 8601 (`...Z`) — the family envelope's date-time shape."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _avatar_url(photo_document_id) -> str | None:
    """Same-origin avatar path for a verified Default-profile photo document."""
    if photo_document_id is None:
        return None
    cache = str(photo_document_id).replace("-", "")[:8]
    return f"{_AVATAR_PATH}?v={cache}"


def _sniff_photo_mime(raw: bytes) -> str | None:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


def _flatten_photo_rgb(image: Image.Image) -> Image.Image:
    if image.mode == "RGB":
        return image
    if image.mode in {"RGBA", "LA", "P"}:
        canvas = Image.new("RGB", image.size, (255, 255, 255))
        rgba = image.convert("RGBA")
        canvas.paste(rgba, mask=rgba.split()[3])
        return canvas
    return image.convert("RGB")


def _encode_photo(image: Image.Image, mime: str, *, transparency=None) -> bytes:
    buffer = io.BytesIO()
    if mime == "image/png":
        if transparency is not None:
            image.save(buffer, format="PNG", optimize=True, transparency=transparency)
        else:
            image.save(buffer, format="PNG", optimize=True)
    elif mime == "image/jpeg":
        image.save(buffer, format="JPEG", quality=_AVATAR_JPEG_QUALITY, optimize=True)
    else:
        image.save(buffer, format="WEBP", quality=_AVATAR_WEBP_QUALITY, method=4)
    return buffer.getvalue()


def _canonicalize_photo(raw: bytes) -> tuple[str, bytes] | None:
    """Validate stored photo bytes and re-encode canonical, metadata-free output.

    The legacy `/me/photo` upload stored the client `Content-Type` and the
    original bytes, so serving inline never trusts `documents.mime`: only a
    real, single-frame PNG/JPEG/WebP within the pixel bounds is eligible.
    The response is a fresh encode of the sniffed type (EXIF orientation
    normalized, EXIF/GPS stripped and trailing polyglot bytes dropped).
    """
    mime = _sniff_photo_mime(raw)
    if mime is None:
        return None
    expected_format = next(
        (fmt for fmt, value in _AVATAR_MIME_BY_FORMAT.items() if value == mime), None
    )
    if expected_format is None:
        return None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as probe:
                if probe.format != expected_format:
                    return None
                width, height = probe.size
                if (
                    width <= 0
                    or height <= 0
                    or width > _AVATAR_MAX_EDGE
                    or height > _AVATAR_MAX_EDGE
                    or width * height > _AVATAR_MAX_PIXELS
                ):
                    return None
                if getattr(probe, "n_frames", 1) != 1:
                    return None
                probe.verify()
            with Image.open(io.BytesIO(raw)) as source:
                if source.format != expected_format:
                    return None
                if getattr(source, "n_frames", 1) != 1:
                    return None
                source.load()
                transparency = source.info.get("transparency") if mime == "image/png" else None
                oriented = ImageOps.exif_transpose(source)
                clean = oriented.copy()
                clean.info = {}
                if (
                    mime == "image/jpeg"
                    or (mime == "image/webp" and clean.mode not in {"RGB", "RGBA"})
                    or (mime == "image/png" and clean.mode not in {"RGB", "RGBA", "P", "L", "LA"})
                ):
                    clean = _flatten_photo_rgb(clean)
                output = _encode_photo(clean, mime, transparency=transparency)
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        SyntaxError,
        ValueError,
    ):
        return None
    if not output:
        return None
    return mime, output


def _photo_read_cap() -> int:
    """min(2 MB photo cap, document upload cap) — never an unbounded read."""
    from app.api.v1.profile.me_photo import PHOTO_MAX_BYTES
    from app.core.config import settings

    document_cap = max(1, int(settings.max_upload_mb)) * 1024 * 1024
    return min(PHOTO_MAX_BYTES, document_cap)


def _photo_etag(document) -> str:
    updated = document.updated_at
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=UTC)
    stamp = updated.astimezone(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    return f'"{document.id}-{stamp}"'


def _if_none_match_matches(header: str | None, etag: str) -> bool:
    if not header:
        return False
    for raw in header.split(","):
        token = raw.strip()
        if token == "*":
            return True
        if token.startswith("W/"):
            token = token[2:].strip()
        if token == etag:
            return True
    return False


def _avatar_cache_key(document) -> tuple[str, datetime]:
    updated = document.updated_at
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=UTC)
    return str(document.id), updated.astimezone(UTC)


def _cached_photo(document) -> tuple[str, bytes] | None:
    key = _avatar_cache_key(document)
    with _avatar_cache_lock:
        payload = _avatar_cache.get(key)
        if payload is not None:
            _avatar_cache.move_to_end(key)
        return payload


def _cache_photo(document, payload: tuple[str, bytes]) -> None:
    _mime, data = payload
    if len(data) > _AVATAR_CACHE_MAX_BYTES:
        return
    key = _avatar_cache_key(document)
    with _avatar_cache_lock:
        _avatar_cache[key] = payload
        _avatar_cache.move_to_end(key)
        while len(_avatar_cache) > _AVATAR_CACHE_MAX_ENTRIES:
            _avatar_cache.popitem(last=False)
        while sum(len(value[1]) for value in _avatar_cache.values()) > _AVATAR_CACHE_MAX_BYTES:
            _avatar_cache.popitem(last=False)


def _clear_avatar_cache() -> None:
    with _avatar_cache_lock:
        _avatar_cache.clear()


def invalidate_avatar_cache(document_id) -> None:
    """Drop cached canonical bytes for a document on unset/delete paths."""
    if document_id is None:
        return
    wanted = str(document_id)
    with _avatar_cache_lock:
        stale = [key for key in _avatar_cache if key[0] == wanted]
        for key in stale:
            del _avatar_cache[key]


def _avatar_decode_limiter() -> anyio.CapacityLimiter:
    """Per-event-loop 4-token limiter applied before a worker thread is used."""
    loop = asyncio.get_running_loop()
    limiter = _avatar_decode_limiters.get(loop)
    if limiter is None:
        limiter = anyio.CapacityLimiter(_AVATAR_DECODE_CONCURRENCY)
        _avatar_decode_limiters[loop] = limiter
    return limiter


def _read_photo_bounded(document, max_bytes: int) -> bytes | None:
    from app.services.profile.document_storage import document_storage
    from app.storage.object_storage import ObjectNotFound

    chunk_size = min(_PHOTO_CHUNK_SIZE, max_bytes + 1)
    buffer = bytearray()
    stream = None
    try:
        stream = document_storage().stream(document, chunk_size=chunk_size)
        for chunk in stream:
            if len(buffer) + len(chunk) > max_bytes:
                return None
            buffer.extend(chunk)
    except (ObjectNotFound, FileNotFoundError):
        return None
    finally:
        close = getattr(stream, "close", None) if stream is not None else None
        if close is not None:
            close()
    return bytes(buffer) if buffer else None


def _decode_photo_payload(document, max_bytes: int) -> tuple[str, bytes] | None:
    """Worker-thread path: bounded read, sniff, Pillow verify/load/re-encode."""
    cached = _cached_photo(document)
    if cached is not None:
        return cached
    raw = _read_photo_bounded(document, max_bytes)
    if raw is None:
        return None
    payload = _canonicalize_photo(raw)
    if payload is not None:
        _cache_photo(document, payload)
    return payload


async def _owned_photo_document(db, user_id, photo_id):
    from sqlalchemy import select

    from app.models.document_model import Document
    from app.models.enums import DocumentKind

    if photo_id is None:
        return None
    rows = await db.execute(
        select(Document).where(
            Document.id == photo_id,
            Document.user_id == user_id,
            Document.kind == DocumentKind.PHOTO.value,
        )
    )
    return rows.scalars().first()


def _envelope_links(raw_links) -> list[UserProfileLinkOut]:
    """Project career's stored links onto the bounded family shape.

    `BasicSection` already validates http(s) and max 8; this guards the
    read path against legacy rows so the response is always schema-valid.
    """
    links: list[UserProfileLinkOut] = []
    for raw in raw_links or []:
        if not isinstance(raw, dict):
            continue
        url = str(raw.get("url") or "").strip()
        if not re.match(r"^https?://", url, re.IGNORECASE):
            continue
        kind = raw.get("kind")
        links.append(
            UserProfileLinkOut(
                kind=kind if kind in _LINK_KINDS else "other",
                url=url[:500],
                label=str(raw.get("label") or "")[:120],
            )
        )
        if len(links) == 8:
            break
    return links


async def _verified_avatar_url(db, user_id, profile) -> str | None:
    """Emit `avatarUrl` only for an owned Default-profile photo document."""
    if profile is None or profile.photo_document_id is None:
        return None
    document = await _owned_photo_document(db, user_id, profile.photo_document_id)
    if document is None:
        return None
    return _avatar_url(document.id)


def _profile_envelope(user, profile, *, avatar_url: str | None = None) -> UserProfileEnvelope:
    """Map the account + Default profile onto the family envelope (§5.2)."""
    basics = (profile.basics or {}) if profile is not None else {}
    account_name = (user.full_name or "").strip()
    profile_name = str(basics.get("full_name") or "").strip()
    email = user.email or ""
    local_part = email.split("@", 1)[0].strip() if email else ""
    # Effective display name: Default basics → users.full_name → email
    # local-part; always non-empty and truncated to the contract bound.
    display_name = (profile_name or account_name or local_part or email or "user")[:160]
    full_name = (profile_name or account_name)[:200]
    timezone = basics.get("timezone")
    if isinstance(timezone, str):
        timezone = timezone.strip()[:64]
        if not _TIMEZONE_PATTERN.match(timezone):
            timezone = None
    else:
        timezone = None
    details: dict = {"schemaVersion": 1, "product": "career"}
    if profile is not None:
        details["profileId"] = str(profile.id)
    # Only the Default profile's timestamp is profile-relevant. When the
    # Default row is missing (data bug), fall back to the immutable account
    # creation stamp rather than users.updated_at, which login-failure
    # bookkeeping moves.
    updated_at = profile.updated_at if profile is not None else user.created_at
    return UserProfileEnvelope(
        user_id=str(user.id),
        display_name=display_name,
        full_name=full_name,
        email=email,
        avatar_url=avatar_url,
        bio=str(basics.get("headline") or "")[:2000],
        timezone=timezone,
        links=_envelope_links(basics.get("links")),
        details=details,
        updated_at=_iso_utc(updated_at),
    )


@router.get("/profile", response_model=UserProfileEnvelope)
async def get_my_profile(
    response: Response,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserProfileEnvelope:
    """Read-only family user-profile envelope for the caller's Default profile.

    `/me` is profile-binding exempt, so this works without `X-Profile-Id`;
    the endpoint ignores any header (own or foreign) and never borrows
    the active profile. A missing Default row (data bug) falls back to
    the account identity in memory and omits `details.profileId` — this
    GET never writes or provisions. Career's rich `/profile` editor and
    `/settings/account` remain the write surfaces.
    """
    from app.services.profile.profiles_service import get_default_profile

    profile = await get_default_profile(db, user.id)
    avatar_url = await _verified_avatar_url(db, user.id, profile)
    response.headers["Cache-Control"] = "private, no-store"
    return _profile_envelope(user, profile, avatar_url=avatar_url)


@router.get(
    "/profile/avatar",
    response_class=Response,
    responses={
        200: {
            "description": "Canonical avatar image bytes",
            "content": {
                "image/png": {"schema": {"type": "string", "format": "binary"}},
                "image/jpeg": {"schema": {"type": "string", "format": "binary"}},
                "image/webp": {"schema": {"type": "string", "format": "binary"}},
            },
        },
        304: {"description": "Not Modified"},
        404: {"description": "Avatar not found"},
        503: {"description": "Object storage is temporarily unavailable"},
    },
)
async def get_my_profile_avatar(
    request: Request,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Inline canonical bytes for the caller's Default-profile photo (plan 86b).

    The route is session-scoped and takes no user/document/hash parameter:
    `?v=` is a decorative cache-buster and never a lookup key. Only the
    session user's own Default-profile photo document is eligible; every
    missing, foreign, unsupported, corrupt, animated, bomb-sized or
    oversized case is the same hidden 404. `If-None-Match` short-circuits to
    an empty 304 before any storage read or decode. Uncached reads and
    Pillow validation/re-encoding run in a worker thread, bounded before
    dispatch by a per-event-loop 4-token anyio capacity limiter, and the
    canonical payload is held in a bounded id/updated_at-keyed cache
    (8 entries / 16 MB max, invalidated on unset/delete); there is no
    dedicated per-user avatar decode limiter beyond the global middleware.
    Bytes are served with the sniffed MIME (never the stored/client MIME),
    `inline`, `nosniff`, the image-only private cache policy and an ETag.
    """
    from app.services.profile.profiles_service import get_default_profile

    def hidden_not_found() -> HTTPException:
        return HTTPException(status.HTTP_404_NOT_FOUND, "Avatar not found")

    profile = await get_default_profile(db, user.id)
    photo_id = profile.photo_document_id if profile is not None else None
    if photo_id is None:
        raise hidden_not_found()
    document = await _owned_photo_document(db, user.id, photo_id)
    if document is None:
        raise hidden_not_found()
    etag = _photo_etag(document)
    headers = {
        "Content-Disposition": "inline",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": _AVATAR_CACHE_CONTROL,
        "Vary": "Cookie",
        "ETag": etag,
    }
    if _if_none_match_matches(request.headers.get("if-none-match"), etag):
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    cached = _cached_photo(document)
    if cached is None:
        cached = await anyio.to_thread.run_sync(
            _decode_photo_payload,
            document,
            _photo_read_cap(),
            limiter=_avatar_decode_limiter(),
        )
        if cached is None:
            raise hidden_not_found()
    mime, raw = cached
    return Response(content=raw, media_type=mime, headers=headers)


@router.get("/locale", response_model=MeLocaleStateOut)
async def get_locale(user=Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    """The caller's effective UI locale and the supported registry."""
    from app.services.locale_service import (
        SUPPORTED_LOCALES,
        effective_locale,
        instance_default_locale,
    )

    locale = await effective_locale(db, user)
    return {
        "locale": locale,
        "supported": list(SUPPORTED_LOCALES),
        "source": "user" if user.locale else "instance",
        "instance_locale": await instance_default_locale(db),
    }


@router.put("/locale", response_model=MeLocaleStateOut)
async def put_locale(
    body: LocaleIn,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Persist the caller's UI locale; the SPA re-initialises i18next from it."""
    from app.services.locale_service import SUPPORTED_LOCALES, normalize_locale

    normalized = normalize_locale(body.locale)
    if normalized is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Unsupported locale: {body.locale}",
        )
    user.locale = normalized
    db.add(user)
    await db.commit()
    return {"locale": normalized, "supported": list(SUPPORTED_LOCALES), "source": "user"}


@router.get("/bootstrap", response_model=BootstrapOut)
async def bootstrap(user=Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    """Stage + per-feature flags for the SPA shell."""
    from app.services.deps import get_profile_for_user

    profile = await get_profile_for_user(db, user.id)
    from app.services.locale_service import (
        SUPPORTED_LOCALES,
        effective_locale,
        instance_default_locale,
    )
    from app.services.scheduler.runner import SchedulerService

    await SchedulerService(db).ensure_user_schedules(user.id)
    payload = await _bootstrap_payload(db, profile)
    payload["locale"] = await effective_locale(db, user)
    payload["locale_source"] = "user" if user.locale else "instance"
    payload["instance_locale"] = await instance_default_locale(db)
    payload["supported_locales"] = list(SUPPORTED_LOCALES)
    return payload


@router.put("/stage", response_model=BootstrapOut)
async def put_stage(
    body: StageIn, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> dict:
    """Switch stage (Settings): presets re-apply; fits refit async.

    The refit rides the queue (`fit_stale` in the bootstrap
    payload flags the in-flight window; the badge clears once the sweep
    stamps the new fit_version).
    """
    from app.models.enums import BackgroundJobType
    from app.services.deps import get_profile_for_user
    from app.services.job_worker import enqueue
    from app.services.profile.profile_service import ProfileService

    profile = await get_profile_for_user(db, user.id)
    basics = {**(profile.basics or {})}
    if body.career_stage is None:
        basics.pop("career_stage", None)
    else:
        basics["career_stage"] = body.career_stage.value
    profile.basics = basics
    await ProfileService(db).strip_student_fields(profile)
    db.add(profile)
    await db.commit()
    job = await enqueue(db, BackgroundJobType.FIT_REFIT.value, {}, user_id=user.id)
    payload = await _bootstrap_payload(db, profile)
    payload["refit_queued"] = True
    payload["refit_job_id"] = str(job.id)
    return payload


@router.put("/onboarding-path")
async def put_onboarding_path(
    body: OnboardingPathIn,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Store the start-path choice from the hero picker.

    Unlike stage: no presets, no refit, no field stripping — the path
    only scopes the wizard and the required-section nagging.
    """
    from app.services.deps import get_profile_for_user

    profile = await get_profile_for_user(db, user.id)
    basics = {**(profile.basics or {})}
    if body.path is None:
        basics.pop("onboarding_path", None)
    else:
        basics["onboarding_path"] = body.path.value
    profile.basics = basics
    db.add(profile)
    await db.commit()
    return await _bootstrap_payload(db, profile)


@router.put("/preferences/scoring")
async def put_scoring_weights(
    weights: dict,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Store fit-dimension weight sliders (1-5) and refit (deterministic only)."""
    from app.schemas.profile import ScoringWeights
    from app.services.deps import get_profile_for_user
    from app.services.postings.fit.service import FitService

    try:
        validated = ScoringWeights(**{k: int(v) for k, v in (weights or {}).items()})
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "weights must be integers 1-5 for skills, location, experience, education, interests",
        ) from exc
    profile = await get_profile_for_user(db, user.id)
    profile.preferences = {
        **(profile.preferences or {}),
        "scoring_weights": validated.model_dump(mode="json"),
    }
    db.add(profile)
    await db.commit()
    refitted = await FitService(db).refit_user(user.id, profile)
    return {
        "scoring_weights": validated.model_dump(mode="json"),
        "refitted": refitted,
    }


@router.put("/preferences/ai-setup")
async def put_ai_setup_pref(
    body: AiSetupPrefsIn,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Store whether the caller skipped the first-run AI setup step.

    The skip rides a typed `profiles.preferences` key (schema is frozen —
    plan 113); the setup prompt itself keeps rendering until a provider is
    configured, so dismissing never hides the gap.
    """
    from app.services.deps import get_profile_for_user

    profile = await get_profile_for_user(db, user.id)
    profile.preferences = {
        **(profile.preferences or {}),
        "ai_setup_dismissed": bool(body.dismissed),
    }
    db.add(profile)
    await db.commit()
    return await _bootstrap_payload(db, profile)


@router.get("/followups", response_model=FollowupSurfaceOut)
async def get_followups(
    user=Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> FollowupSurfaceOut:
    """Follow-up rules plus per-application state."""
    from app.services.postings.followups_service import list_followups

    return FollowupSurfaceOut(**await list_followups(db, user.id))


@router.patch("/followups", response_model=FollowupRuleOut)
async def patch_followup_rules(
    rules: FollowupRuleIn,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FollowupRuleOut:
    """Adjust the follow-up cadence and switches."""
    from app.services.postings.followups_service import update_rules

    return FollowupRuleOut(**await update_rules(db, user.id, rules.model_dump(exclude_unset=True)))


@router.post("/export", response_model=EnqueueResponse, status_code=202)
async def export_my_data(
    user=Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> EnqueueResponse:
    """Queue a personal-data export; download via /background-jobs/{id}/download."""
    job_id = await request_export(db, user)
    return EnqueueResponse(job_id=job_id)


@router.get("/job-radar", response_model=RadarOut)
async def get_job_radar(
    profile_id: str = Depends(get_profile_id),
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RadarOut:
    """The profile's saved job radar — defaults when never configured."""
    radar = await get_radar(db, UUID(profile_id))
    return RadarOut.model_validate(radar) if radar else RadarOut()


@router.put("/job-radar", response_model=RadarOut)
async def upsert_job_radar(
    data: RadarIn,
    profile_id: str = Depends(get_profile_id),
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RadarOut:
    """Save the job radar (replace-all; omit a field = clear it).

    The match-digest schedule rides the save: an enabled radar with a
    non-off cadence provisions its per-user schedule, anything else
    removes it."""
    from app.services.postings.radar_service import cadence_trigger
    from app.services.scheduler.runner import SchedulerService

    radar = await upsert_radar(db, UUID(profile_id), data)
    trigger = cadence_trigger(radar.cadence) if radar.enabled else None
    await SchedulerService(db).set_radar_schedule(user.id, radar.id, trigger)
    return RadarOut.model_validate(radar)
