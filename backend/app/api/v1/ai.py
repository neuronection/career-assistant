import re
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway import transcribe_audio
from app.ai.transcribe import TranscriptionUnsupported
from app.core.database import get_db
from app.core.errors import AINotConfiguredError, DomainError
from app.models.skill_pack_model import AISkillPack
from app.schemas.skill_packs import SkillPackOut
from app.services.deps import get_current_user

from .deprecations import deprecation_headers

router = APIRouter(tags=["ai"])

_LANGUAGE_RE = re.compile(r"^[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,8})*$")
MAX_AUDIO_BYTES = 25 * 1024 * 1024


class TranscribeOut(BaseModel):
    text: str
    model: str


@router.get("/tools/skills", response_model=list[SkillPackOut])
@router.get(
    "/ai/skill-packs",
    response_model=list[SkillPackOut],
    deprecated=True,
    dependencies=[Depends(deprecation_headers)],
)
async def list_skill_packs(
    user=Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[SkillPackOut]:
    """Skill-pack versions a persona may pin.

    Bank/system packs and the caller's own user-scope packs are listed with
    the immutable version UUID; ``active`` marks the latest published version
    per key (the version an unpinned default follows). Non-chat tasks keep
    their normal gateway resolution — this read surface only reports them.
    """
    scope_filter = or_(AISkillPack.scope == "system", AISkillPack.user_id == user.id)
    rows = await db.execute(
        select(AISkillPack)
        .where(AISkillPack.status == "published", scope_filter)
        .order_by(AISkillPack.key, AISkillPack.version.desc())
    )
    packs = list(rows.scalars().all())
    latest: dict[str, uuid.UUID] = {}
    for pack in packs:
        latest.setdefault(pack.key, pack.id)
    return [
        SkillPackOut(
            id=pack.id,
            key=pack.key,
            version=pack.version,
            title=pack.title,
            task=pack.task,
            scope=pack.scope,
            status=pack.status,
            active=latest[pack.key] == pack.id,
            instructions=pack.instructions,
        )
        for pack in packs
    ]


@router.post("/ai/transcribe", response_model=TranscribeOut)
async def transcribe(
    file: Annotated[UploadFile, File()],
    language: Annotated[str | None, Form()] = None,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TranscribeOut:
    """Dictation speech-to-text through the transcribe task."""
    if language is not None:
        language = language.strip() or None
        if language is not None and not _LANGUAGE_RE.match(language):
            raise HTTPException(
                status_code=422,
                detail="language must be an ISO language code like 'en' or 'de'",
            )
    mime = (file.content_type or "").split(";")[0].strip().lower()
    if not mime.startswith("audio/") and mime != "video/webm":
        raise HTTPException(status_code=422, detail="file must be an audio recording")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=422, detail="audio file is empty")
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="audio file too large (max 25 MB)")
    try:
        text, model = await transcribe_audio(
            db, user_id=user.id, data=data, mime=mime, language=language
        )
    except AINotConfiguredError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except TranscriptionUnsupported as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    except DomainError as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc
    return TranscribeOut(text=text, model=model)
