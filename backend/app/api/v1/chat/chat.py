import asyncio
import json
import logging
import time
import uuid
from contextlib import suppress
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.agents import quick_assist
from app.ai.flow_events import flow_failed_event
from app.ai.flow_events_wire import sse_pair
from app.ai.gateway import partial_answer_text
from app.core.database import get_db
from app.core.errors import (
    AINotConfiguredError,
    DomainError,
    sanitize_error_detail,
)
from app.schemas.chat import (
    AssistIn,
    AssistOut,
    MessageIn,
    MessageOut,
    SessionCreate,
    SessionOut,
    SessionUpdate,
    TreeOut,
)
from app.schemas.personas import PersonaSwitchIn, PersonaSwitchOut
from app.services.chat.chat_digest_cache import context_without_cache
from app.services.chat.chat_service import ChatService
from app.services.deps import get_current_user, get_profile_for_user
from app.services.profile.profile_service import ProfileService

router = APIRouter(tags=["chat"])


def chat_failure_code(message: str) -> str:
    """Typed failure code for the SPA's error copy (plan 118.3).

    The SPA never renders the raw message for these: each code maps to
    translated copy, while the sanitized detail stays on the transcript
    marker for debugging.
    """
    text = message.lower()
    if "not configured" in text:
        return "ai_not_configured"
    if "budget" in text:
        return "ai_budget"
    if "rate limit" in text:
        return "ai_rate_limit"
    return "ai_unavailable"


logger = logging.getLogger(__name__)

#: Single-flight per session (plan 98): one streaming turn at a time —
#: concurrent turns on one session would interleave persistence and
#: checkpoint the same thread twice.
_ACTIVE_TURNS: set[uuid.UUID] = set()


def _session_out(session, last_activity: datetime) -> SessionOut:
    return SessionOut(
        id=session.id,
        title=session.title,
        context=context_without_cache(session.context),
        created_at=session.created_at,
        last_activity_at=last_activity,
        persona_id=session.persona_id,
        persona_locale=session.persona_locale,
    )


@router.post("/chat/sessions", response_model=SessionOut, status_code=201)
async def create_session(
    data: SessionCreate,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SessionOut:
    """Start a chat session."""
    session = await ChatService(db).create_session(user.id, data)
    return _session_out(session, session.updated_at or session.created_at)


@router.get("/chat/sessions", response_model=list[SessionOut])
async def list_sessions(
    user=Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[SessionOut]:
    """The caller's chat sessions, most recently active first."""
    rows = await ChatService(db).list_sessions(user.id)
    return [_session_out(session, last_activity) for session, last_activity in rows]


@router.patch("/chat/sessions/{session_id}", response_model=SessionOut)
async def rename_session(
    session_id: uuid.UUID,
    data: SessionUpdate,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SessionOut:
    """Rename a chat session."""
    session = await ChatService(db).rename_session(user.id, session_id, data.title)
    return _session_out(session, await ChatService(db).last_activity(session))


@router.delete("/chat/sessions/{session_id}", status_code=204)
async def delete_session(
    session_id: uuid.UUID,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Delete a chat session and its messages."""
    await ChatService(db).delete_session(user.id, session_id)


@router.post("/chat/sessions/{session_id}/persona", response_model=PersonaSwitchOut)
async def switch_session_persona(
    session_id: uuid.UUID,
    data: PersonaSwitchIn,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PersonaSwitchOut:
    """Pin a persona for the session; it applies from the next message.

    404 hides a foreign/missing session; 409 blocks a switch while a HITL
    card is pending or the persona is tombstoned.
    """
    session = await ChatService(db).set_session_persona(
        user.id, session_id, data.persona_id, locale=data.locale
    )
    return PersonaSwitchOut(
        session_id=session.id,
        persona_id=session.persona_id,
        persona_locale=session.persona_locale,
    )


@router.get("/chat/sessions/{session_id}/messages", response_model=list[MessageOut])
async def get_messages(
    session_id: uuid.UUID,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[MessageOut]:
    """All messages of a session."""
    rows = await ChatService(db).messages(user.id, session_id)
    return [MessageOut.model_validate(m) for m in rows]


@router.post("/chat/sessions/{session_id}/messages")
async def send_message(
    session_id: uuid.UUID,
    data: MessageIn,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Send a message; responds with the SSE turn stream
    (family events: flow_*/node_*/tool_call/delta + meta/proposal)."""
    return await _send_stream(session_id, data, user, db)


async def _resolve_attachments(db, user, data) -> list[dict] | None:
    """Validated attachment snapshots (plan 78); 422 on unresolvable —
    never silently dropped."""
    from app.core.errors import ValidationError as DomainValidationError
    from app.services.chat.chat_attachments import resolve_attachments

    if not data.attachments:
        return None
    try:
        return await resolve_attachments(db, user.id, data.attachments)
    except DomainValidationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc


def _sse(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


async def _interview_session(session, db):
    """The owned interview session a practice-bound chat session serves,
    or None."""
    context = session.context or {}
    if context.get("surface") != "interview" or not context.get("interview_id"):
        return None
    import uuid as uuid_mod

    from app.services.chat.interview_service import InterviewService

    try:
        interview_id = uuid_mod.UUID(str(context["interview_id"]))
    except ValueError as exc:
        raise DomainError("Invalid interview reference in session context") from exc
    return await InterviewService(db).get(session.user_id, interview_id)


async def _run_turn_stream(
    session, history, content, user_message_id, user, db, *, persona_override: dict | None = None
):
    """Shared generation stream: the family chat vocabulary
    (ai-features §5 flow events + `delta`) with career's payload
    events (`meta`/`proposal`/`builder_state`/`preview`), persisted
    under `user_message_id` (send, edit-branch, regenerate).

    Interview-bound sessions (`context.surface == "interview"`)
    run the practice turn; every other turn runs the chat-turn graph,
    which hands a build-intent turn with a CV attachment to the builder
    copilot (plan 78) — there is no session-level CV binding.
    """
    interview = await _interview_session(session, db)
    if interview is not None:
        from app.ai.agents.interview_coach import interview_turn_events

        async def interview_events():
            try:
                async for event, payload in interview_turn_events(
                    db,
                    interview,
                    session=session,
                    user_id=user.id,
                    message=content,
                    history=history,
                    user_message_id=user_message_id,
                ):
                    yield _sse(event, payload)
            except DomainError as exc:
                yield _sse(
                    *sse_pair(flow_failed_event(True, code="ai_unavailable", message=str(exc)))
                )

        return StreamingResponse(
            interview_events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    # On-demand builder handoff (plan 78 AD3): a CV attachment plus
    # build-intent wording runs the copilot loop for THIS turn only —
    # the session itself stays a normal chat session.
    from app.models.chat_model import ChatMessage

    turn_message = await db.get(ChatMessage, user_message_id)
    if turn_message is not None:
        from app.ai.agents.chatbot import is_build_intent
        from app.services.chat.chat_attachments import attachment_cv, effective_attachments

        attachments = await effective_attachments(db, session, turn_message)
        if attachments and is_build_intent(content):
            target = await attachment_cv(db, user.id, attachments[0].get("cv_id"))
            if target is not None:
                return await _builder_stream_response(
                    target, session, history, content, user_message_id, user, db
                )

    # ---- Main surface: the chat-turn graph IS the engine (ADR-0016) ----
    from app.ai.checkpointer import get_checkpointer
    from app.ai.graphs.chat_turn import (
        END_SENTINEL,
        TurnDeps,
        _note_node,
        build_chat_turn_graph,
        is_cancellation,
    )

    if session.id in _ACTIVE_TURNS:
        raise DomainError("A reply is already streaming for this chat")
    _ACTIVE_TURNS.add(session.id)

    async def _persist_turn_failure(code: str, detail: str) -> None:
        """Uniform chat error display: persist the failed turn as an
        assistant marker message — the transcript keeps rendering it after
        a refresh; Retry rides the regenerate endpoint."""
        from app.models.chat_model import ChatMessage

        try:
            db.add(
                ChatMessage(
                    session_id=session.id,
                    role="assistant",
                    content="",
                    metadata_json={
                        "turn_failed": {
                            "code": code,
                            "detail": sanitize_error_detail(detail),
                        }
                    },
                    parent_id=user_message_id,
                )
            )
            await db.commit()
        except Exception:
            await db.rollback()

    profile = await get_profile_for_user(db, user.id)
    # CV reference attachments (plan 78): explicit or inherited from the
    # conversation's most recent attached message (AD2b).
    from app.services.chat.chat_attachments import build_turn_references

    cv_references = await build_turn_references(db, session, user_message_id)

    queue: asyncio.Queue = asyncio.Queue()
    deps = TurnDeps(
        db=db,
        session=session,
        user=user,
        user_message_id=user_message_id,
        content=content,
        history=history,
        profile_summary=await ProfileService(db).profile_summary(profile),
        page_context=session.context,
        cv_references=cv_references,
        emit=lambda event, payload: queue.put_nowait((event, payload)),
        persona_override=persona_override,
    )

    async def _drive():
        """Producer: run the graph; map failures onto the SSE contract."""
        try:
            checkpointer = await get_checkpointer()
            graph = build_chat_turn_graph(deps, checkpointer)
            await graph.ainvoke(
                {},
                config={"configurable": {"thread_id": f"chat:{session.id}:{user_message_id}"}},
            )
        except AINotConfiguredError as exc:
            # Uniform chat error display: stable code + the settings
            # affordance in the SPA (family ADR-0014).
            detail = sanitize_error_detail(str(exc))
            deps.emit(*sse_pair(flow_failed_event(True, code="ai_not_configured", message=detail)))
            await _persist_turn_failure("ai_not_configured", detail)
        except DomainError as exc:
            code = chat_failure_code(str(exc))
            detail = sanitize_error_detail(str(exc))
            deps.emit(*sse_pair(flow_failed_event(True, code=code, message=detail)))
            await _persist_turn_failure(code, detail)
        except Exception as exc:
            if is_cancellation(exc):
                # LangGraph wraps node CancelledError — a self-cancelling
                # stream is an ABORT (partial persists), not a failure.
                deps.aborted = True
            else:
                logger.exception("chat turn failed (session=%s)", session.id)
                detail = sanitize_error_detail(f"AI error: {exc}")
                deps.emit(*sse_pair(flow_failed_event(True, code="ai_error", message=detail)))
                await _persist_turn_failure("ai_error", detail)
        finally:
            deps.emit(END_SENTINEL, {})

    async def events():
        """Consumer: drain the graph emitter into SSE (the family
        vocabulary is the wire contract — unknown events are ignored
        additively by the client)."""

        async def _persist_abort() -> None:
            # Client aborted (stop button) or the stream self-cancelled:
            # persist the partial prefix so the interrupted turn survives —
            # with the trace gathered so far, so the UI can still show
            # what ran.
            partial = (
                partial_answer_text("".join(deps.stream._raw))
                if deps.stream is not None and deps.stream.reply is None
                else ""
            )
            if not partial.strip():
                return
            now = time.monotonic()
            if deps.generating and deps.generate_started is not None:
                _note_node(
                    deps,
                    "ground",
                    "searching the catalog",
                    deps.turn_started,
                    deps.generate_started,
                )
                _note_node(
                    deps,
                    "generate",
                    "writing the reply",
                    deps.generate_started,
                    now,
                    status="interrupted",
                )
            else:
                _note_node(
                    deps,
                    "ground",
                    "searching the catalog",
                    deps.turn_started,
                    now,
                    status="interrupted",
                )
            try:
                await ChatService(db).complete_interrupted(
                    session,
                    user_message_id,
                    partial,
                    metadata={
                        "tools": deps.tool_metadata.get("tools", []),
                        "nodes": deps.nodes_trace,
                        "elapsed_ms": int((now - deps.turn_started) * 1000),
                        "model": deps.stream.model if deps.stream else None,
                    },
                )
            except Exception:
                await db.rollback()

        try:
            driver = asyncio.create_task(_drive())
            try:
                while True:
                    event, payload = await queue.get()
                    if event == END_SENTINEL:
                        break
                    yield _sse(event, payload)
                # The driver finished normally — but a CancelledError that
                # bubbled out of the graph (self-cancelling stream) ends
                # the task as cancelled too: treat it as an abort.
                with suppress(asyncio.CancelledError):
                    await driver
                if driver.cancelled() or deps.aborted:
                    await _persist_abort()
                    raise asyncio.CancelledError
            except asyncio.CancelledError:
                # Consumer cancelled (client gone): cancel the run at the
                # node boundary, persist, then surface the abort.
                driver.cancel()
                with suppress(BaseException):
                    await driver
                await _persist_abort()
                raise
        finally:
            _ACTIVE_TURNS.discard(session.id)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _builder_stream_response(cv, session, history, content, user_message_id, user, db):
    """Stream one builder copilot turn (CV-bound sessions AND the
    plan-78 on-demand handoff share this path)."""
    from app.ai.agents.cv_builder_chat import builder_turn_events

    async def builder_events():
        try:
            async for event, payload in builder_turn_events(
                db,
                cv,
                session=session,
                user_id=user.id,
                message=content,
                history=history,
                user_message_id=user_message_id,
            ):
                yield _sse(event, payload)
        except DomainError as exc:
            yield _sse(*sse_pair(flow_failed_event(True, code="ai_unavailable", message=str(exc))))

    return StreamingResponse(
        builder_events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _send_stream(session_id, data, user, db):
    from app.services.personas import PersonaApiError

    attachments = await _resolve_attachments(db, user, data)
    try:
        await ChatService(db).assert_persona_available(user.id, session_id)
        session, history, message_id = await ChatService(db).begin_message(
            user.id, session_id, data.content, attachments
        )
    except PersonaApiError:
        raise
    except DomainError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return await _run_turn_stream(session, history, data.content, message_id, user, db)


@router.post("/chat/messages/{message_id}/edit")
async def edit_message(
    message_id: uuid.UUID,
    data: MessageIn,
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """Edit-and-resend: branch the user message as a new
    sibling, then stream a fresh reply for the edited prompt."""
    try:
        session, history, edited_id = await ChatService(db).edit_message(
            user.id,
            message_id,
            data.content,
            attachments=await _resolve_attachments(db, user, data),
        )
    except DomainError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return await _run_turn_stream(session, history, data.content, edited_id, user, db)


@router.post("/chat/messages/{message_id}/regenerate")
async def regenerate_message(
    message_id: uuid.UUID,
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """Regenerate: stream a fresh assistant sibling under this user
    message; earlier replies stay switchable variants."""
    try:
        session, history, target_id, content, persona_override = await ChatService(
            db
        ).regenerate_message(user.id, message_id)
    except DomainError as exc:
        from app.services.personas import PersonaApiError

        if isinstance(exc, PersonaApiError):
            raise
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return await _run_turn_stream(
        session, history, content, target_id, user, db, persona_override=persona_override
    )


@router.post("/chat/messages/{message_id}/select", response_model=list[MessageOut])
async def select_message(
    message_id: uuid.UUID,
    user=Depends(get_current_user),
    db=Depends(get_db),
) -> list[MessageOut]:
    """Flip one branch pointer and return the re-walked visible path."""
    try:
        rows = await ChatService(db).select_message(user.id, message_id)
    except DomainError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return [MessageOut.model_validate(m) for m in rows]


@router.get("/chat/sessions/{session_id}/tree", response_model=TreeOut)
async def get_tree(
    session_id: uuid.UUID,
    user=Depends(get_current_user),
    db=Depends(get_db),
) -> TreeOut:
    """Read-only branch-tree projection for the graph rail."""
    return TreeOut.model_validate(await ChatService(db).tree(user.id, session_id))


@router.post("/ai/assist", response_model=AssistOut)
async def assist(
    data: AssistIn, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> AssistOut:
    """Contextual quick answer for the popup Ask-AI buttons."""
    profile = await get_profile_for_user(db, user.id)
    try:
        reply = await quick_assist(
            db,
            user.id,
            question=data.question,
            page=data.page,
            job_code=data.job_code,
            profile_summary=await profile_summary_for(db, profile),
        )
    except AINotConfiguredError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except DomainError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return AssistOut(answer=reply.answer, referenced_job_codes=reply.referenced_job_codes)


async def profile_summary_for(db, profile) -> str:
    """Compact profile line for quick assist."""

    return await ProfileService(db).profile_summary(profile)
