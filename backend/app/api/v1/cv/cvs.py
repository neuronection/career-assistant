import uuid

from fastapi import APIRouter, Body, Depends, HTTPException, Response, status
from fastapi.responses import HTMLResponse
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.errors import AINotConfiguredError, ConflictError, NotFoundError, ValidationError
from app.models.background_job_model import BackgroundJob
from app.models.cv_model import CvVersion
from app.models.enums import (
    BackgroundJobStatus,
    BackgroundJobType,
    CvVersionCreator,
)
from app.schemas.cover_letter import (
    CoverLetterActionRequest,
    CoverLetterBriefOut,
    CoverLetterCreate,
    CoverLetterSuggestionOut,
)
from app.schemas.cv import (
    CvCompileOut,
    CvContextItemInfo,
    CvContextItemRef,
    CvContextItemToggleIn,
    CvContextSourceOut,
    CvContextSourcesOut,
    CvContextStatusOut,
    CvContextUpdate,
    CvDesignOut,
    CvDocumentCreate,
    CvDocumentOut,
    CvDocumentUpdate,
    CvPinRefIn,
    CvPreviewOut,
    CvResolutionOut,
    CvSynthPinIn,
    CvTemplateMeta,
    CvVersionOut,
)
from app.schemas.cv_assistant import CvOpsOut, CvOpsRequest
from app.schemas.cv_export import CvExportRequest, CvParseViewOut
from app.schemas.cv_generate import (
    CvGenerateAccepted,
    CvGeneratePreviewOut,
    CvGenerateRequest,
    CvGenerateResultOut,
    CvGenerateStatusOut,
    CvRunAggregateOut,
    CvRunCallOut,
    CvRunOut,
)
from app.schemas.cv_suggest import CvActionRequest, CvSuggestionOut
from app.services.cv.cover_letter_service import CoverLetterService
from app.services.cv.cv_builder_service import CvBuilderService
from app.services.cv.cv_context_service import CV_CONTEXT_SOURCES, resolve_sources
from app.services.cv.cv_export_service import CvExportService
from app.services.cv.cv_generate_service import enqueue_generation, enqueue_polish
from app.services.cv.cv_pdf_service import PDFEngineUnavailable
from app.services.cv.cv_service import CvService
from app.services.cv.cv_suggestion_service import CvSuggestionService
from app.services.deps import get_current_user

router = APIRouter(prefix="/cv", tags=["cv"])


async def _out(db: AsyncSession, service: CvService, cv) -> CvDocumentOut:
    """Serialise a CV with its latest version number (None if never saved)."""
    payload = CvDocumentOut.model_validate(cv)
    payload.latest_version = await service.latest_version(cv.id)
    return payload


async def _owned_builder(cv_id: uuid.UUID, user_id: uuid.UUID, db: AsyncSession):
    service = CvService(db)
    cv = await service.get_owned(cv_id, user_id)
    return cv, CvBuilderService(db)


@router.get("/context/sources", response_model=CvContextSourcesOut)
async def context_sources(
    user=Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> CvContextSourcesOut:
    """The context-source registry with the caller's resolvable items."""
    resolved = await resolve_sources(db, user.id)
    return CvContextSourcesOut(
        sources=[
            CvContextSourceOut(
                key=key,
                label=definition.label,
                description=definition.description,
                items=[
                    CvContextItemInfo(
                        item_id=item.item_id,
                        label=item.label,
                        detail=item.detail,
                    )
                    for item in resolved.get(key) or []
                ],
            )
            for key, definition in CV_CONTEXT_SOURCES.items()
        ]
    )


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_cv(
    payload: CvDocumentCreate,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvDocumentOut:
    """Create a CV record."""
    try:
        cv = await CvService(db).create(user.id, payload)
    except ValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return await _out(db, CvService(db), cv)


@router.post("/cover-letters", status_code=status.HTTP_201_CREATED)
async def create_cover_letter(
    payload: CoverLetterCreate,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvDocumentOut:
    """Create a cover-letter document targeted at one posting.

    Seeds the letter blocks (sender header + letter body); versions,
    preview and exports ride the same CV Studio paths as resumes.
    """
    try:
        cv = await CoverLetterService(db).create(user.id, payload)
    except ValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return await _out(db, CvService(db), cv)


@router.get("/cover-letters/brief", response_model=CoverLetterBriefOut)
async def cover_letter_brief(
    posting_id: uuid.UUID,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CoverLetterBriefOut:
    """Deterministic grounding pack: extract must-haves, fit, coverage, goal."""
    return await CoverLetterService(db).brief(user.id, posting_id)


@router.post(
    "/generate",
    response_model=CvGenerateAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
async def generate_cv(
    payload: CvGenerateRequest,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvGenerateAccepted:
    """One-shot CV generation.

    The modal is the review gate: target, voice, format, section toggles,
    context selection and emphasis notes are all captured by the request —
    nothing runs until it is submitted. Answers 503 when no AI provider is
    configured (never a fake draft) and 422 on a sparse profile.
    """
    try:
        job = await enqueue_generation(db, user.id, payload)
    except ValidationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return CvGenerateAccepted(job_id=job.id, status=job.status)


@router.get("/generate/{job_id}", response_model=CvGenerateStatusOut)
async def generate_status(
    job_id: uuid.UUID,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvGenerateStatusOut:
    """Progress + result of one generate run (the queue's job record)."""
    rows = await db.execute(
        select(BackgroundJob).where(BackgroundJob.id == job_id, BackgroundJob.user_id == user.id)
    )
    job = rows.scalars().first()
    if job is None or job.job_type != BackgroundJobType.CV_GENERATE.value:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Generate job not found")
    result = job.result or None
    return CvGenerateStatusOut(
        job_id=job.id,
        status=job.status,
        progress=job.progress,
        stage=job.stage,
        error=job.error,
        result=CvGenerateResultOut.model_validate(result) if result else None,
        created_at=job.created_at,
        finished_at=job.finished_at,
    )


@router.get("/generate/{job_id}/preview", response_model=CvGeneratePreviewOut)
async def generate_preview(
    job_id: uuid.UUID,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvGeneratePreviewOut:
    """Live draft preview while the run edits (plan 64 §3 / 64.5).

    Renders the currently committed working state of the job's CV —
    deterministic, no version created. Unknown/foreign/finished runs
    answer 404 (the builder takes over afterwards); a running run whose
    draft does not exist yet (queued/plan/draft stages) answers 200
    with an empty snapshot instead — the progress card polls."""
    rows = await db.execute(
        select(BackgroundJob).where(BackgroundJob.id == job_id, BackgroundJob.user_id == user.id)
    )
    job = rows.scalars().first()
    if job is None or job.job_type not in (
        BackgroundJobType.CV_GENERATE.value,
        BackgroundJobType.CV_POLISH.value,
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Generate job not found")
    if job.status != BackgroundJobStatus.RUNNING.value:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Run is not active")
    result = job.result or {}
    polish = result.get("polish") or {}
    cv_id = result.get("cv_id") or (job.payload or {}).get("cv_id")
    html = ""
    if cv_id:
        cv, builder = await _owned_builder(uuid.UUID(str(cv_id)), user.id, db)
    else:
        from app.models.cv_model import CvDocument

        draft = (
            (
                await db.execute(
                    select(CvDocument)
                    .where(
                        CvDocument.user_id == user.id,
                        CvDocument.working_content["run_id"].as_string() == str(job.id),
                    )
                    .limit(1)
                )
            )
            .scalars()
            .first()
        )
        if draft is None:
            return CvGeneratePreviewOut(
                stage=job.stage or "",
                pct=job.progress or 0,
                iteration=0,
                html="",
            )
        builder = CvBuilderService(db)
        cv = draft
    html, _payload, _resolution, _metrics = await builder.render_state(cv)
    return CvGeneratePreviewOut(
        stage=job.stage or "",
        pct=job.progress or 0,
        iteration=int(polish.get("iteration") or 0),
        html=html,
        trace=polish or None,
    )


@router.post("/{cv_id}/polish", response_model=CvGenerateAccepted, status_code=202)
async def polish_cv(
    cv_id: uuid.UUID,
    payload: dict = Body(default={}),
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvGenerateAccepted:
    """Run the polish loop over a committed CV (plan 64 resume path).

    "*Resume polish*" after a failed/cap-stopped run and the manual
    "run polish" action on any generated CV; 404 for a foreign CV, 503
    when no AI provider is configured. `{"resumed_from": "<job_id>"}`
    chains the new trace onto the earlier run."""
    try:
        job = await enqueue_polish(
            db,
            user.id,
            cv_id,
            resumed_from=str((payload or {}).get("resumed_from") or ""),
        )
    except NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except AINotConfiguredError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return CvGenerateAccepted(job_id=job.id, status=job.status)


@router.get("", response_model=list[CvDocumentOut])
async def list_cvs(
    user=Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[CvDocumentOut]:
    """The caller's CVs, most recently touched first."""
    service = CvService(db)
    return [await _out(db, service, cv) for cv in await service.list_cvs(user.id)]


@router.get("/{cv_id}", response_model=CvDocumentOut)
async def get_cv(
    cv_id: uuid.UUID,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvDocumentOut:
    """One CV (working content + metadata)."""
    service = CvService(db)
    return await _out(db, service, await service.get_owned(cv_id, user.id))


@router.patch("/{cv_id}", response_model=CvDocumentOut)
async def update_cv(
    cv_id: uuid.UUID,
    payload: CvDocumentUpdate,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvDocumentOut:
    """Autosave working content / metadata (versions stay immutable)."""
    user_id = user.id
    try:
        cv = await CvService(db).update(cv_id, user_id, payload)
    except ConflictError as exc:
        service = CvService(db)
        current = await service.get_owned(cv_id, user_id)
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail={
                "message": str(exc),
                "current": (await _out(db, service, current)).model_dump(mode="json"),
            },
        ) from exc
    except ValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return await _out(db, CvService(db), cv)


@router.delete("/{cv_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_cv(
    cv_id: uuid.UUID,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Delete a CV; its versions cascade."""
    await CvService(db).delete(cv_id, user.id)


@router.get("/{cv_id}/versions", response_model=list[CvVersionOut])
async def list_versions(
    cv_id: uuid.UUID,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[CvVersionOut]:
    """Immutable snapshots, newest first."""
    versions = await CvService(db).list_versions(cv_id, user.id)
    return [CvVersionOut.model_validate(v) for v in versions]


async def _run_calls(db: AsyncSession, run_id: uuid.UUID) -> list[CvRunCallOut]:
    """The run's audit ledger, newest-run queried oldest-first (65.1
    linkage makes this exact — run_id = the job id)."""
    from app.models.ai_model import AIGeneration

    rows = (
        (
            await db.execute(
                select(AIGeneration)
                .where(AIGeneration.run_id == run_id)
                .order_by(AIGeneration.created_at)
                .limit(64)
            )
        )
        .scalars()
        .all()
    )
    return [
        CvRunCallOut(
            id=row.id,
            task=row.task_type,
            stage=row.run_stage,
            status=row.status,
            provider=row.provider,
            model=row.model,
            prompt_version=row.prompt_version,
            tokens_in=row.tokens_in,
            tokens_out=row.tokens_out,
            latency_ms=int(row.latency_ms) if row.latency_ms is not None else None,
        )
        for row in rows
    ]


def _run_aggregate(calls: list[CvRunCallOut]) -> CvRunAggregateOut:
    aggregate = CvRunAggregateOut(
        calls=len(calls),
        tokens_in=0,
        tokens_out=0,
        latency_ms_sum=0,
    )
    for call in calls:
        by_task = aggregate.by_task.setdefault(
            call.task,
            {"calls": 0, "tokens_in": 0, "tokens_out": 0, "latency_ms_sum": 0},
        )
        by_task["calls"] += 1
        by_task["tokens_in"] += call.tokens_in or 0
        by_task["tokens_out"] += call.tokens_out or 0
        by_task["latency_ms_sum"] += call.latency_ms or 0
        aggregate.tokens_in += call.tokens_in or 0
        aggregate.tokens_out += call.tokens_out or 0
        aggregate.latency_ms_sum += call.latency_ms or 0
    return aggregate


@router.get("/{cv_id}/runs", response_model=list[CvRunOut])
async def list_cv_runs(
    cv_id: uuid.UUID,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[CvRunOut]:
    """Runs & metrics for one CV (plan 65.3): the generation run plus
    every polish re-run, newest first — each with the polish trace
    (iterations, ops ledger, coverage, stages) and the run's LLM-call
    ledger from `ai_generations` plus per-run/task aggregates.

    Owner-scoped; the rows prefer the finished run's `result.cv_id` and
    only ride the CV's mid-run `run_id` while the job is still RUNNING
    (working content may be rewritten on later co-pilot edits)."""
    cv = await CvService(db).get_owned(cv_id, user.id)
    mid_run = (cv.working_content or {}).get("run_id")
    running_alias = None
    if isinstance(mid_run, str) and mid_run:
        try:
            running_alias = uuid.UUID(mid_run)
        except ValueError:
            running_alias = None
    jobs = (
        (
            await db.execute(
                select(BackgroundJob)
                .where(
                    BackgroundJob.user_id == user.id,
                    BackgroundJob.job_type.in_(
                        [
                            BackgroundJobType.CV_GENERATE.value,
                            BackgroundJobType.CV_POLISH.value,
                        ]
                    ),
                    or_(
                        BackgroundJob.result["cv_id"].as_string() == str(cv.id),
                        and_(
                            BackgroundJob.status == BackgroundJobStatus.RUNNING.value,
                            BackgroundJob.id == running_alias,
                        ),
                    ),
                )
                .order_by(BackgroundJob.created_at.desc())
                .limit(25)
            )
        )
        .scalars()
        .all()
    )
    runs = []
    for job in jobs:
        result = job.result or {}
        polish = result.get("polish") or {}
        run_meta = (polish.get("run") or {}).get("resumed_from") or {}
        calls = await _run_calls(db, job.id)
        runs.append(
            CvRunOut(
                job_id=job.id,
                job_type=job.job_type,
                status=job.status,
                stage=job.stage,
                error=job.error,
                created_at=job.created_at,
                finished_at=job.finished_at,
                outcome=((polish.get("outcome") or {}).get("status")),
                resumed_from=run_meta.get("job_id") or None,
                final_version=((polish.get("final") or {}).get("version")),
                stages=(polish.get("run") or {}).get("stages") or [],
                iterations=polish.get("iterations") or [],
                llm_calls=calls,
                warnings=[str(w) for w in result.get("warnings") or []],
                fallback_sections=[str(x) for x in result.get("fallback_sections") or []],
                plan_fallback=bool(result.get("plan_fallback")),
                aggregate=_run_aggregate(calls),
            )
        )
    return runs


@router.post("/{cv_id}/versions", response_model=CvVersionOut, status_code=201)
async def save_version(
    cv_id: uuid.UUID,
    payload: dict,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvVersionOut:
    """Append the next immutable version snapshot."""
    try:
        version = await CvService(db).create_version(
            cv_id, user.id, payload, CvVersionCreator.USER_SAVE
        )
    except ValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CvVersionOut.model_validate(version)


@router.get("/{cv_id}/context", response_model=CvResolutionOut)
async def get_context(
    cv_id: uuid.UUID,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvResolutionOut:
    """Resolve the CV's selection: snapshot + per-item trace (no render).

    `synth_applied` is the applied-variant truth: `{ref_key: synth_id}`
    for every pin that actually rendered this resolution — the UI's
    stars cross-check against it (a pin missing here is inactive)."""
    cv, builder = await _owned_builder(cv_id, user.id, db)
    resolution = await builder.resolution(cv)
    return CvResolutionOut(
        snapshot=resolution.snapshot,
        snapshot_index=resolution.snapshot_index,
        items=[
            CvContextItemRef(
                source_key=ref["source_key"],
                item_id=ref["item_id"],
                label=ref["label"],
                updated_at=ref["updated_at"],
            )
            for ref in resolution.item_refs()
        ],
        resolved_at=resolution.resolved_at,
        synth_applied=resolution.synth_applied or {},
    )


@router.get("/{cv_id}/context/status", response_model=CvContextStatusOut)
async def context_status(
    cv_id: uuid.UUID,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvContextStatusOut:
    """Staleness: current resolution vs the latest compiled baseline."""
    cv, builder = await _owned_builder(cv_id, user.id, db)
    report = await builder.context_status(cv)

    def _refs(values: list[dict]) -> list[CvContextItemRef]:
        return [CvContextItemRef(**value) for value in values]

    return CvContextStatusOut(
        has_baseline=report["has_baseline"],
        stale=report["stale"],
        changed=_refs(report["changed"]),
        added=_refs(report["added"]),
        removed=_refs(report["removed"]),
    )


@router.post("/{cv_id}/ops", response_model=CvOpsOut)
async def apply_cv_ops(
    cv_id: uuid.UUID,
    body: CvOpsRequest,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvOpsOut:
    """UI-driven builder operations (plan 71): the copilot's op
    vocabulary applied through the same audited `apply_operation` path —
    buttons and AI converge on one code path. Failed ops never abort the
    batch; the refreshed state (with the effective template_id) returns
    in the same response."""
    cv, _builder = await _owned_builder(cv_id, user.id, db)
    from app.ai.agents.cv_builder_chat import apply_operation, builder_state_payload

    results = []
    for op in body.ops:
        result = await apply_operation(db, cv, op)
        results.append(result)
    failed = [r for r in results if not r.ok]
    if failed and len(failed) == len(results) and results:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            failed[0].detail or "Operations could not be applied",
        )
    state = await builder_state_payload(
        db, cv, operations=[r.model_dump(mode="json") for r in results]
    )
    return CvOpsOut(results=results, state=state)


@router.get("/{cv_id}/design", response_model=CvDesignOut)
async def cv_design(
    cv_id: uuid.UUID,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvDesignOut:
    """The CV's effective design tokens + template meta (plan 71):
    initial state for the builder's Template tab."""
    cv, builder = await _owned_builder(cv_id, user.id, db)
    template = await builder.template_row(cv)
    content, _tid = await builder.template_content(cv)
    return CvDesignOut(
        design=content.design.model_dump(mode="json"),
        template=(
            CvTemplateMeta(
                id=str(template.id),
                title=template.title,
                owned=template.author_user_id == user.id and template.author_key != "bank",
                ats_safe=template.ats_safe,
            )
            if template
            else None
        ),
    )


@router.post("/{cv_id}/preview", response_model=CvPreviewOut)
async def preview_cv(
    cv_id: uuid.UUID,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvPreviewOut:
    """Render the current state (live preview; no version is created)."""
    cv, builder = await _owned_builder(cv_id, user.id, db)
    try:
        html, metrics, resolution, blocks = await builder.preview(cv)
    except ValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CvPreviewOut(
        html=html,
        metrics=metrics,
        blocks=blocks,
        resolution=CvResolutionOut(
            snapshot=resolution.snapshot,
            snapshot_index=resolution.snapshot_index,
            items=[CvContextItemRef(**ref) for ref in resolution.item_refs()],
            resolved_at=resolution.resolved_at,
            synth_applied=resolution.synth_applied or {},
        ),
    )


@router.get("/{cv_id}/preview.png")
async def preview_cv_png(
    cv_id: uuid.UUID,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """First-page PNG thumbnail of the current state (plan: CV card
    previews) — render-hash cached on disk, 503 with the capability
    message when the print engine is missing."""
    cv, builder = await _owned_builder(cv_id, user.id, db)
    try:
        png, render_hash = await builder.thumbnail_png_cached(cv)
    except PDFEngineUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return Response(
        content=png,
        media_type="image/png",
        headers={
            "Cache-Control": "private, max-age=60",
            "ETag": f'"{render_hash}"',
        },
    )


@router.post("/{cv_id}/compile", response_model=CvCompileOut, status_code=201)
async def compile_cv(
    cv_id: uuid.UUID,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvCompileOut:
    """Compile the current state into the next immutable version."""
    cv, builder = await _owned_builder(cv_id, user.id, db)
    try:
        version, html, metrics = await builder.compile(cv)
    except ValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CvCompileOut(version=CvVersionOut.model_validate(version), html=html, metrics=metrics)


@router.get("/{cv_id}/versions/{version}/preview", response_class=HTMLResponse)
async def preview_version(
    cv_id: uuid.UUID,
    version: int,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Render an immutable version snapshot exactly as it was compiled."""
    cv, builder = await _owned_builder(cv_id, user.id, db)
    rows = await db.execute(
        select(CvVersion).where(CvVersion.cv_document_id == cv.id, CvVersion.version == version)
    )
    target = rows.scalars().first()
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Version not found")
    return HTMLResponse(
        await builder.render_version(cv, target),
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": (
                "default-src 'none'; style-src 'unsafe-inline'; "
                "img-src data:; font-src data:; base-uri 'none'; form-action 'none'"
            ),
        },
    )


@router.post("/{cv_id}/versions/{version}/restore", response_model=CvDocumentOut)
async def restore_version(
    cv_id: uuid.UUID,
    version: int,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvDocumentOut:
    """Copy-forward a version's blocks into the working state."""
    service = CvService(db)
    cv, builder = await _owned_builder(cv_id, user.id, db)
    rows = await db.execute(
        select(CvVersion).where(CvVersion.cv_document_id == cv.id, CvVersion.version == version)
    )
    target = rows.scalars().first()
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Version not found")
    try:
        updated = await builder.restore(cv, target)
    except ValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return await _out(db, service, updated)


@router.post("/{cv_id}/duplicate", response_model=CvDocumentOut, status_code=201)
async def duplicate_cv(
    cv_id: uuid.UUID,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvDocumentOut:
    """Copy the CV (metadata + working state); versions stay behind."""
    cv, builder = await _owned_builder(cv_id, user.id, db)
    copy = await builder.duplicate(cv)
    return await _out(db, CvService(db), copy)


@router.put("/{cv_id}/context", response_model=CvDocumentOut)
async def set_context(
    cv_id: uuid.UUID,
    payload: CvContextUpdate,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvDocumentOut:
    """Replace the per-CV selection; pinned variants always survive."""
    service = CvService(db)
    try:
        updated = await service.replace_context(cv_id, user.id, payload)
    except ValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return await _out(db, service, updated)


@router.put("/{cv_id}/context/item", response_model=CvDocumentOut)
async def set_context_item(
    cv_id: uuid.UUID,
    payload: CvContextItemToggleIn,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvDocumentOut:
    """Surgical per-item include/exclude toggle (never a whole rewrite).

    Per-mode transitions live in `CvService.set_context_item`; pins and
    the other dimension survive, so the Skills manager and the Context
    row can write the same truth."""
    service = CvService(db)
    try:
        updated = await service.set_context_item(
            cv_id,
            user.id,
            payload.source_key,
            payload.item_id,
            payload.included,
        )
    except ValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return await _out(db, service, updated)


@router.put("/{cv_id}/context/pin", response_model=CvDocumentOut)
async def set_synth_pin(
    cv_id: uuid.UUID,
    payload: CvSynthPinIn,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvDocumentOut:
    """Star/unstar ONE item's variant (the single `synth_pins` slot).

    A surgical read-modify-write — unlike the full-context PUT it can
    never erase other slots' pins with a stale client map. Pinning
    promotes a draft row to active; archived rows refuse. Returns the
    updated document (context included)."""
    from app.services.cv.cv_synth_service import CvSynthService

    service = CvService(db)
    cv = await service.get_owned(cv_id, user.id)
    try:
        updated = await CvSynthService(db).pin_single(
            cv,
            user.id,
            payload.source_key,
            payload.item_id,
            payload.synth_id,
        )
    except ValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return await _out(db, service, updated)


@router.put("/{cv_id}/context/pin/detach", response_model=CvDocumentOut)
async def detach_synth_pin(
    cv_id: uuid.UUID,
    payload: CvPinRefIn,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvDocumentOut:
    """Materialize a pinned variant's text into the CV, then unpin it.

    The write-then-unpin order means a failed unpin leaves the override
    stored (still hidden behind the pin), so a retry loses nothing. The
    saved version is unchanged; only this CV's local text is detached."""
    from app.services.cv.cv_synth_service import CvSynthService

    service = CvService(db)
    cv = await service.get_owned(cv_id, user.id)
    try:
        updated = await CvSynthService(db).detach_pin(
            cv, user.id, payload.source_key, payload.item_id
        )
    except ValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return await _out(db, service, updated)


@router.post("/{cv_id}/export")
async def export_cv(
    cv_id: uuid.UUID,
    payload: CvExportRequest,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Export the CV (compiles an auto-version, `created_by=export`).

    `pdf` renders a real PDF via server-side Chromium; when the engine is
    unavailable the endpoint answers 503 and the client falls back to the
    print-ready HTML view. The other formats download directly.
    """
    cv, _builder = await _owned_builder(cv_id, user.id, db)
    try:
        artifact = await CvExportService(db).export(cv, payload.format)
    except PDFEngineUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    disposition = "inline" if artifact.inline else "attachment"
    return Response(
        content=artifact.content,
        media_type=artifact.media_type,
        headers={"Content-Disposition": f'{disposition}; filename="{artifact.filename}"'},
    )


@router.get("/{cv_id}/lint")
async def lint_cv(
    cv_id: uuid.UUID,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Deterministic ATS lint over the current state (no version created)."""
    cv, _builder = await _owned_builder(cv_id, user.id, db)
    return await CvExportService(db).lint_report(cv)


@router.get("/{cv_id}/parse-view", response_model=CvParseViewOut)
async def parse_view_cv(
    cv_id: uuid.UUID,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvParseViewOut:
    """What our extractor sees (plan 212 S1.2): the current state printed
    through the export engine (no version created) and read back per page
    with deterministic findings. 503 with the capability message when no
    print engine is available — never a simulated answer. No AI, no
    vendor claims: the UI says "what our extractor sees"."""
    from app.services.cv.cv_parse_view_service import CvParseViewService

    cv, _builder = await _owned_builder(cv_id, user.id, db)
    try:
        return await CvParseViewService(db).build(cv)
    except PDFEngineUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc


@router.post("/{cv_id}/ai/cover_letter", response_model=CoverLetterSuggestionOut)
async def ai_cover_letter(
    cv_id: uuid.UUID,
    payload: CoverLetterActionRequest = Body(default_factory=CoverLetterActionRequest),
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CoverLetterSuggestionOut:
    """Grounded cover-letter draft.

    Paragraphs carry a `verified` flag: false means the paragraph cites
    refs outside the CV's evidence allowlist (or cites nothing) — shown
    flagged in the reviewer, never auto-applied.
    """
    cv, _builder = await _owned_builder(cv_id, user.id, db)
    try:
        service = CvSuggestionService(db)
        return await CoverLetterService(db).draft(cv, payload, await service.template_prompts(cv))
    except ValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.post("/{cv_id}/ai/{action}", response_model=CvSuggestionOut)
async def ai_suggest(
    cv_id: uuid.UUID,
    action: str,
    payload: CvActionRequest = Body(default_factory=CvActionRequest),
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CvSuggestionOut:
    """Draft-then-approve writing proposals.

    `gaps` is deterministic (no AI call). Proposals carry a `verified`
    flag: false means the proposal cites refs outside the CV's evidence
    allowlist — shown flagged in the reviewer, never auto-applied.
    """
    cv, _builder = await _owned_builder(cv_id, user.id, db)
    try:
        return await CvSuggestionService(db).run(cv, action, payload)
    except ValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
