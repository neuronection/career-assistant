"""Main-chat turn as a checkpointed graph (ADR-0016, plan 98 Phase 2).

The SSE contract is unchanged — the endpoint owns it exactly as before;
this module owns the TURN: retrieve (server tools + digest cache) →
synth (structured streaming reply) → hitl (proposal cards + fanout) →
finalize (persistence + meta/flow events).

Streaming bridge: nodes emit ``(event, payload)`` pairs through the
deps emitter (an ``asyncio.Queue`` putter) while the graph runs in a
producer task; the endpoint drains the queue into SSE. Live objects
(db session, stream, reply, trace windows) live on ``TurnDeps`` —
NEVER in the state, which the checkpointer serializes.
``thread_id`` = ``chat:{session_id}:{message_id}`` per turn.

Phase 3 will insert ``agent_round ⇄ execute_tools`` between retrieve
and synth (native tool calls through ``gateway.ainvoke_agent``); the
deterministic detections and prompt-stuffed digests stay in ``retrieve``
until then — the graph shape does not change, only what feeds ``synth``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.flow_events import delta_event, tool_call_event
from app.ai.flow_events_wire import sse_pair
from app.ai.gateway import (
    RunRef,
    StructuredStream,
    ainvoke_agent,
    ainvoke_structured,
    partial_answer_text,
    utcnow,
)
from app.ai.personas.service import (
    ResolvedPersona,
    compose_agent_system_for_persona,
    compose_system_for_persona,
    persona_attribution,
    persona_proposal_snapshot,
    prompt_hash,
    record_turn_persona_audit,
    resolve_turn_persona,
)
from app.core.errors import sanitize_error_detail
from app.models.chat_model import ChatSession
from app.models.enums import AITaskType, ProposalKind
from app.models.user_model import User
from app.services.chat import chat_tool_memory

logger = logging.getLogger(__name__)

MAX_PROFILE_OPS = 5

#: Tool-round budgets (plan 98 phase 3): LLM calls per turn stay ≤ 4
#: (rounds + synth) and executed tools per turn are capped — over-budget
#: calls are dropped with a persisted reason, never silently. Plan 99.1
#: raises the tool cap: read-before-edit adds one full-content read per
#: edited target on top of the digests (cheap DB point lookups).
#: Tool-round budgets (plan 98 phase 3): LLM calls per turn stay ≤ 4
#: (rounds + synth) and executed tools per turn are capped — over-budget
#: calls are dropped with a persisted reason, never silently. Plan 99.1
#: raises the tool cap: read-before-edit adds one full-content read per
#: edited target on top of the digests (cheap DB point lookups). Raised
#: to 14 (2026-09-21): a heavy edit turn budgets 4 digests + up to 6
#: entity reads + variant/choice grounding in ONE round — 10 exhausted
#: the budget and silently dropped the grounding the reply needed.
MAX_AGENT_ROUNDS = 3
MAX_TOOL_CALLS_PER_TURN = 14


def _trace_digest(value: object, cap: int = 900) -> str:
    """Serialized, capped tool detail for the trace rows (SSE + write)."""
    try:
        text = json.dumps(value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        text = str(value)
    return text[:cap]


#: Digest tools whose model-pulled results persist into the plan-81
#: session cache (so later keyword-less turns stay grounded).
DIGEST_TOOLS = {"my_experience", "my_skills", "my_education", "my_profile_digest"}

#: Full-content read tools (plan 99.1): results ground the
#: read-before-edit gate for this turn AND persist into the session
#: cache (per-entity signature) for later turns.
READ_TOOLS = {"read_profile_item", "read_profile_section"}

#: Plan 99.3 pipeline: ONE repair round over the drafted ops (draft →
#: validate → repair-with-errors → revalidate), pre-stream by contract:
#: synth streams the visible answer, nothing may loop after it.
MAX_OP_REPAIR_ROUNDS = 1

#: The read-reminder injected into the agent-round prompt on edit-intent
#: turns (deterministic grounding nudge — present on every round).
READ_REMINDER = (
    "EDIT-GROUNDING NOTICE: the user message looks like a profile-edit "
    "request. Every update/delete proposal is DISCARDED unless the "
    "target's full content was opened this turn: call read_profile_item "
    "(kind, entity_id from the digest) or read_profile_section (section) "
    "for each entity you intend to change, before the final answer."
)

#: The producer-side end sentinel (never a real SSE event).
END_SENTINEL = "__end__"


class ChatTurnState(TypedDict, total=False):
    """JSON-safe turn state — the checkpointer serializes this."""

    prompt: str
    tool_metadata: dict
    reply: dict
    model: str | None
    tokens_in: int | None
    tokens_out: int | None
    proposals: list[dict]
    proposals_dropped: int
    dropped_reasons: list[dict]
    overflow: int
    #: D20 — destructive calls that became confirmation cards this turn
    tool_confirmations: list[dict]
    #: plan 98 phase 3 — tool rounds
    pending_calls: list[dict]
    tool_results_extra: dict
    rounds: int
    tools_executed: int
    degraded: bool
    #: plan 99.1 — full-content read keys grounding this turn's
    #: read-before-edit gate (``read:{kind}:{id-or-section}``).
    read_keys: list[str]
    #: plan 99.1 — accumulated read results (list-valued in the context).
    read_results: list[dict]
    #: plan 99.3 — pre-stream op pipeline outputs.
    edit_intent: bool
    draft_ops: list[dict]
    op_errors: list[dict]
    ops_done: bool
    ops_overflow: int
    #: True when the streamed reply saved only its streamed answer text
    #: (a structurally broken tail no longer kills the turn).
    reply_salvaged: bool


@dataclass
class TurnDeps:
    """Per-turn live wiring (never serialized into checkpoints)."""

    db: AsyncSession
    session: ChatSession
    user: User
    user_message_id: Any
    content: str
    history: list[dict]
    profile_summary: str
    page_context: dict | None
    cv_references: list[dict] | None
    emit: Callable[[str, dict], None]
    turn_started: float = field(default_factory=time.monotonic)
    run_id: uuid.UUID = field(default_factory=uuid.uuid4)
    persona_override: dict | None = None
    persona_cache: dict = field(default_factory=dict)
    persona: ResolvedPersona | None = None
    persona_prompt_hash: str | None = None
    stream: StructuredStream | None = None
    nodes_trace: list[dict] = field(default_factory=list)
    created_proposals: list = field(default_factory=list)
    tool_metadata: dict = field(default_factory=dict)
    generating: bool = False
    generate_started: float | None = None
    degraded: bool = False
    aborted: bool = False


def is_cancellation(exc: BaseException) -> bool:
    """True when the exception chain carries an asyncio.CancelledError.

    LangGraph wraps node-raised CancelledError ("Node 'synth' raised …"),
    so a self-cancelling stream must be detected through ``__cause__`` /
    ``__context__`` — the abort contract (partial persistence, no
    flow_failed) depends on telling it apart from a real failure.
    """
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        if isinstance(current, asyncio.CancelledError):
            return True
        seen.add(id(current))
        current = current.__cause__ or current.__context__
    return False


def _note_node(
    deps: TurnDeps,
    node_id: str,
    label: str,
    started: float,
    ended: float,
    status: str = "done",
) -> None:
    deps.nodes_trace.append(
        {
            "id": node_id,
            "label": label,
            "status": status,
            "start_ms": int((started - deps.turn_started) * 1000),
            "duration_ms": int((ended - started) * 1000),
        }
    )


def _run_ref(deps: TurnDeps, stage: str, *, prompt_hash_value: str | None = None) -> RunRef:
    """The rule 4.2.1 attribution every gateway call of the turn records."""
    persona = deps.persona
    if persona is None:
        return RunRef(id=deps.run_id, stage=stage)
    return RunRef(
        id=deps.run_id,
        stage=stage,
        prompt_version=persona.prompt_version,
        persona_id=persona.persona_id,
        persona_version_id=persona.version_id,
        persona_locale=persona.locale,
        persona_locale_id=persona.locale_id,
        prompt_hash=prompt_hash_value or deps.persona_prompt_hash,
        skill_version_ids=[str(value) for value in persona.skill_version_ids],
        bound_tool_keys=list(persona.bound_tool_keys),
        tool_policy_hash=persona.tool_policy_hash,
        fallback_from=persona.fallback_from,
        fallback_to=persona.fallback_to,
    )


async def retrieve(state: ChatTurnState, deps: TurnDeps) -> dict:
    """Server-side grounding: registry tools, detections, digest cache.

    Digests are NOT pre-run (plan 98 phase 3): the model calls digest
    tools itself during agent rounds; ``ground_digests`` is the degrade
    fallback when the provider cannot call tools. The deterministic
    detections (catalog search, posting refs, notifications, postings,
    web prefetch) stay code-owned — the model never re-detects what
    code already knows.
    """
    from app.ai.agents.chatbot import prepare_chat_prompt

    persona = await resolve_turn_persona(
        deps.db,
        session=deps.session,
        user=deps.user,
        now=utcnow(),
        locale=getattr(deps.user, "locale", None),
        cache=deps.persona_cache,
        persona_override=deps.persona_override,
    )
    deps.persona = persona
    if persona is not None:
        await record_turn_persona_audit(
            deps.db,
            actor=deps.user.id,
            resolved=persona,
            session_id=deps.session.id,
        )
    bound_tool_keys = persona.bound_set if persona is not None else None
    prompt, tool_metadata = await prepare_chat_prompt(
        deps.db,
        profile_summary=deps.profile_summary,
        history=deps.history,
        message=deps.content,
        page_context=deps.page_context,
        user_id=deps.user.id,
        cv_references=deps.cv_references,
        session=deps.session,
        digest_mode="cached",
        bound_tool_keys=bound_tool_keys,
    )
    if deps.cv_references:
        tool_metadata["referenced_cv_ids"] = [r["cv_id"] for r in deps.cv_references]
    from app.ai.agents.chatbot import edit_intent

    edit_intents = edit_intent(deps.content)
    if edit_intents:
        # Plan 99.3: the pipeline rides EVERY agent round and the draft
        # call; the reminder lives in the context JSON so each round
        # re-sees it.
        from app.ai.agents.context import context_json, parse_context

        ctx = parse_context(prompt)
        ctx["grounding_notice"] = READ_REMINDER
        prompt = context_json(ctx)
    deps.tool_metadata = tool_metadata

    tools = tool_metadata.get("tools", [])
    found = sum(len(tool.get("results") or []) for tool in tools)
    steps = [
        {"id": "ground", "label": "searching the catalog"},
        {"id": "generate", "label": "writing the reply"},
    ]
    deps.emit(
        "flow_started",
        {
            "flow": "chat",
            "steps": steps,
            "stage": "searching the catalog",
            "found": found,
            **(
                {
                    "persona": {
                        "id": str(persona.persona_id) if persona.persona_id else None,
                        "name": persona.persona_name,
                        "version": persona.version,
                        "locale": persona.locale,
                        "prompt_version": persona.prompt_version,
                        "fallback": persona.fallback_from,
                    }
                }
                if persona is not None
                else {}
            ),
        },
    )
    deps.emit("node_started", {"id": "ground", "label": steps[0]["label"]})
    # Turn trace: tools ran pre-LLM inside retrieve, so cards stream in
    # as completed.
    for index, tool in enumerate(tools):
        deps.emit(
            *sse_pair(
                tool_call_event(
                    id=f"{tool.get('name', 'tool')}-{index}",
                    name=tool.get("name", "tool"),
                    title=tool.get("title", tool.get("name", "tool")),
                    status="done",
                    args=tool.get("args_summary", ""),
                    result=tool.get("result_summary", ""),
                    duration_ms=tool.get("duration_ms"),
                )
            )
        )
    return {
        "prompt": prompt,
        "tool_metadata": tool_metadata,
        "edit_intent": edit_intents,
    }


async def agent_round(state: ChatTurnState, deps: TurnDeps) -> dict:
    """One native tool-round call (``gateway.ainvoke_agent``).

    Budgets: at most ``MAX_AGENT_ROUNDS`` LLM rounds per turn; a provider
    that cannot call tools degrades to the digest-stuffing fallback
    (today's behavior) instead of failing the turn.
    """
    from langchain_core.messages import HumanMessage

    from app.ai.agents.chatbot import ground_digests
    from app.ai.agents.context import context_json, parse_context
    from app.ai.agents.prompts import AGENT_ROUND
    from app.ai.tools.langchain import chat_tool_specs

    rounds = state.get("rounds", 0)
    if state.get("degraded") or rounds >= MAX_AGENT_ROUNDS:
        return {}
    persona = deps.persona
    specs = (
        chat_tool_specs(keys=list(persona.bound_tool_keys))
        if persona is not None
        else chat_tool_specs()
    )
    if not specs:
        return {}
    system = compose_agent_system_for_persona(persona) if persona is not None else AGENT_ROUND
    try:
        message = await ainvoke_agent(
            deps.db,
            AITaskType.CHAT,
            system=system,
            messages=[HumanMessage(content=state["prompt"])],
            tools=specs,
            user_id=deps.user.id,
            run=_run_ref(deps, f"agent_round:{rounds}"),
        )
    except Exception as exc:
        if is_cancellation(exc):
            raise
        deps.degraded = True
        # Degrade fallback: stuff the digests the model can no longer
        # pull itself (edit grounding must survive without tool calls).
        ctx = parse_context(state["prompt"])
        tool_results = ctx.setdefault("tool_results", {})
        before = set(tool_results)
        old_metadata = dict(state.get("tool_metadata") or {})
        metadata_tools = list(old_metadata.get("tools", []))
        await ground_digests(
            deps.db,
            user_id=deps.user.id,
            message=deps.content,
            session=deps.session,
            tool_results=tool_results,
            metadata_tools=metadata_tools,
            prepare_started=deps.turn_started,
        )
        new_tools = metadata_tools[len(old_metadata.get("tools", [])) :]
        for offset, tool in enumerate(new_tools):
            deps.emit(
                *sse_pair(
                    tool_call_event(
                        id=f"{tool.get('name', 'tool')}-fallback-{offset}",
                        name=tool.get("name", "tool"),
                        title=tool.get("title", tool.get("name", "tool")),
                        status=tool.get("status", "done"),
                        args=tool.get("args_summary", ""),
                        result=tool.get("result_summary", ""),
                        duration_ms=tool.get("duration_ms"),
                    )
                )
            )
        tool_metadata = dict(old_metadata)
        tool_metadata["tools"] = metadata_tools
        deps.tool_metadata = tool_metadata
        return {
            "degraded": True,
            "tool_results_extra": {k: v for k, v in tool_results.items() if k not in before},
            "tool_metadata": tool_metadata,
            "prompt": context_json(ctx),
        }
    calls = [
        {"name": call["name"], "args": call.get("args") or {}, "id": call["id"]}
        for call in (message.tool_calls or [])
    ]
    return {"pending_calls": calls}


async def execute_tools(state: ChatTurnState, deps: TurnDeps) -> dict:
    """Run the model's tool calls through ``run_tool`` (the single
    executor: audit/budget/requires_user unchanged) and emit the cards.
    Over-budget calls drop with a persisted reason."""
    from app.ai.agents.chatbot import TOOL_TITLES
    from app.ai.tools import run_tool

    calls = state.get("pending_calls") or []
    persona = deps.persona
    persona_snapshot = persona_proposal_snapshot(persona)
    extra: dict = {}
    metadata_tools = list((state.get("tool_metadata") or {}).get("tools", []))
    dropped: list[dict] = []
    confirmations: list[dict] = []
    path_draft_meta: dict | None = None
    executed_total = state.get("tools_executed", 0)
    executed = 0
    read_keys = list(state.get("read_keys") or [])
    read_results = list(state.get("read_results") or [])
    for call in calls:
        if executed_total + executed >= MAX_TOOL_CALLS_PER_TURN:
            dropped.append(
                {
                    "name": call["name"],
                    "reason": "per-turn tool budget exhausted",
                }
            )
            continue
        started = time.monotonic()
        try:
            result = await run_tool(
                deps.db,
                call["name"],
                deps.user.id,
                call["args"],
                chat_session_id=deps.session.id,
                bound_tool_keys=persona.bound_set if persona is not None else None,
                skill_keys=persona.skill_keys if persona is not None else None,
                skill_instructions=(persona.skill_instructions if persona is not None else None),
                persona_snapshot=persona_snapshot or None,
            )
        except Exception as exc:
            logger.warning("chat tool %s failed", call["name"], exc_info=True)
            result = {"error": sanitize_error_detail(str(exc))}
        executed += 1
        if isinstance(result, dict) and result.get("status") == "awaiting_approval":
            # D20: a destructive call became a confirmation card — the
            # card rides the turn's proposal events (the model's tool
            # result stays the minimal awaiting-approval reference).
            from app.services.profile_proposal_service import (
                ProfileProposalService,
                proposal_event,
            )

            proposal = await ProfileProposalService(deps.db).get(
                deps.user.id, uuid.UUID(str(result["proposal_id"]))
            )
            confirmations.append(proposal_event(proposal))
        if call["name"] == "create_career_path" and isinstance(result, dict):
            # Plan 125: the draft rides the message metadata so the chat
            # renders the embedded PathRenderer review preview (and
            # "save to my paths") across reloads.
            path_draft_meta = {
                "draft": result.get("path_draft"),
                "proposed_job": result.get("proposed_job"),
                "note": result.get("note"),
            }
        # Trace honesty (plan 109 follow-up): a registry tool's trace row
        # carries what actually ran and returned — a bare tool name hid
        # the grounding the reply was built on.
        result_digest = _trace_digest(result)
        args_digest = _trace_digest(call["args"], cap=400)
        if call["name"] not in READ_TOOLS:
            extra[call["name"]] = result
        duration_ms = int((time.monotonic() - started) * 1000)
        if call["name"] in DIGEST_TOOLS:
            # plan 81 continuity: a model-pulled digest persists into the
            # session cache so later turns without keywords stay grounded.
            from app.services.chat import chat_digest_cache

            sigs = await chat_digest_cache.digest_signatures(deps.db, deps.user.id, [call["name"]])
            sig = sigs.get(call["name"])
            if sig and deps.session is not None:
                chat_digest_cache.save(
                    deps.session,
                    {call["name"]: chat_digest_cache.fresh_entry(result, sig)},
                )
        elif call["name"] in chat_tool_memory.MEMORY_TOOLS:
            # Conversation memory: web pulls the model makes itself ride
            # the same session-scoped cache, so later turns stay
            # consistent with what was already fetched.
            ident = chat_tool_memory.ident_for(call["name"], call.get("args") or {})
            if ident and chat_tool_memory.memorable(call["name"], result):
                chat_tool_memory.save(
                    deps.session,
                    {
                        chat_tool_memory.entry_key(call["name"], ident): {
                            "tool": call["name"],
                            "ident": ident,
                            "payload": result,
                            "sig": "",
                        }
                    },
                )
        elif call["name"] in READ_TOOLS:
            # plan 99.1: full-content reads ground this turn's
            # read-before-edit gate and persist per entity, so a later
            # turn editing the same (unchanged) item need not re-read.
            from app.services.chat import chat_digest_cache

            read_results.append(result)
            if isinstance(result, dict) and result.get("error") is None:
                kind = result.get("kind")
                target = result.get("entity_id") or result.get("section")
                if kind and target:
                    read_keys.append(chat_digest_cache.read_cache_key(kind, target))
                    if deps.session is not None and result.get("entity_id"):
                        sig = await chat_digest_cache.entity_signature(
                            deps.db,
                            kind,
                            uuid.UUID(str(target)),
                        )
                        if sig:
                            chat_digest_cache.save(
                                deps.session,
                                {
                                    chat_digest_cache.read_cache_key(
                                        kind, target
                                    ): chat_digest_cache.fresh_entry(result, sig)
                                },
                            )
        deps.emit(
            *sse_pair(
                tool_call_event(
                    id=f"{call['name']}-{deps.run_id.hex[:6]}-{executed}",
                    name=call["name"],
                    title=TOOL_TITLES.get(call["name"], call["name"]),
                    status="done",
                    args=args_digest,
                    result=result_digest,
                    duration_ms=duration_ms,
                )
            )
        )
        metadata_tools.append(
            {
                "name": call["name"],
                "title": TOOL_TITLES.get(call["name"], call["name"]),
                "status": "done",
                "start_ms": int((started - deps.turn_started) * 1000),
                "args_summary": args_digest,
                "duration_ms": duration_ms,
                "results": [call["name"].replace("my_", "")],
                "result_summary": result_digest,
            }
        )
    tool_metadata = dict(state.get("tool_metadata") or {})
    tool_metadata["tools"] = metadata_tools
    if dropped:
        tool_metadata["tools_dropped"] = dropped
    if path_draft_meta is not None:
        tool_metadata["path_draft"] = path_draft_meta
    deps.tool_metadata = tool_metadata
    # Observations re-enter the prompt immediately: the next round (and
    # the synth step) must see the results in the same context JSON.
    # Read results ACCUMULATE (list-valued): a second read must never
    # clobber the first's content in the model's context.
    prompt = state["prompt"]
    if extra or read_results:
        from app.ai.agents.context import context_json, parse_context

        ctx = parse_context(prompt)
        tool_results = ctx.setdefault("tool_results", {})
        tool_results.update(extra)
        if read_results:
            tool_results["read_profile_item"] = [
                row for row in read_results if row.get("kind") != ProposalKind.PROFILE_SECTION.value
            ]
            tool_results["read_profile_section"] = [
                row for row in read_results if row.get("kind") == ProposalKind.PROFILE_SECTION.value
            ]
        prompt = context_json(ctx)
    return {
        "tool_results_extra": {**state.get("tool_results_extra", {}), **extra},
        "rounds": state.get("rounds", 0) + 1,
        "pending_calls": [],
        "tools_executed": executed_total + executed,
        "read_keys": read_keys,
        "read_results": read_results,
        "tool_metadata": tool_metadata,
        "prompt": prompt,
        "tool_confirmations": [
            *(state.get("tool_confirmations") or []),
            *confirmations,
        ],
    }


def _open_generate(deps: TurnDeps) -> float:
    """The ground→generate transition (first delta or stream end)."""
    now = time.monotonic()
    deps.emit(
        "node_finished",
        {"id": "ground", "duration_ms": int((now - deps.turn_started) * 1000)},
    )
    _note_node(deps, "ground", "searching the catalog", deps.turn_started, now)
    deps.emit("node_started", {"id": "generate", "label": "writing the reply"})
    return now


def salvage_streamed_chat_reply(raw: str):
    """A broken structured stream's streamed answer text, if any.

    The UI already rendered the partial ``answer`` value while the JSON
    tail was missing/broken — the verdict "turn failed" after bytes the
    user actually read is worse than a degraded reply. Returns an
    answer-only ChatReply payload, or None when nothing was streamed.
    """
    salvaged = partial_answer_text(raw).strip()
    if not salvaged:
        return None
    from app.ai.schemas import ChatReply

    return ChatReply(answer=salvaged[:8000]).model_dump(mode="json")


async def synth(state: ChatTurnState, deps: TurnDeps) -> dict:
    """The structured streaming reply (one gateway call, unchanged)."""
    from app.ai.agents.prompts import CHATBOT
    from app.ai.schemas import ChatReply

    stream = StructuredStream()
    deps.stream = stream
    sent = 0
    prompt = state["prompt"]
    system = compose_system_for_persona(deps.persona) if deps.persona is not None else CHATBOT
    if deps.persona is not None:
        deps.persona_prompt_hash = prompt_hash(system, prompt)
    async for _chunk in stream.chunks(
        deps.db,
        AITaskType.CHAT,
        ChatReply,
        system,
        prompt,
        deps.user.id,
        run=_run_ref(deps, "synth", prompt_hash_value=deps.persona_prompt_hash),
        include_pack=deps.persona is None,
    ):
        partial = partial_answer_text("".join(stream._raw))
        if len(partial) > sent:
            if not deps.generating:
                deps.generating = True
                deps.generate_started = _open_generate(deps)
            deps.emit(*sse_pair(delta_event(partial[sent:])))
            sent = len(partial)
    if stream.reply is None:
        # Salvage: the streamed answer text reached the UI; a broken
        # JSON tail (length cutoff, chatty retry prose) must not kill
        # the whole turn — keep the streamed answer, drop the payload
        # fields the model failed to complete.
        salvaged = salvage_streamed_chat_reply("".join(stream._raw))
        if salvaged is not None:
            return {
                "reply": salvaged,
                "model": stream.model,
                "tokens_in": stream.tokens_in,
                "tokens_out": stream.tokens_out,
                "prompt": prompt,
                "reply_salvaged": True,
            }
        from app.core.errors import DomainError

        raise DomainError(stream.error or "AI produced no valid reply")
    if not deps.generating:
        deps.generate_started = _open_generate(deps)
    reply = stream.reply
    return {
        "reply": reply.model_dump(mode="json"),
        "model": stream.model,
        "tokens_in": stream.tokens_in,
        "tokens_out": stream.tokens_out,
        "prompt": prompt,
    }


async def ops_draft(state: ChatTurnState, deps: TurnDeps) -> dict:
    """Plan 99.3 — pre-stream op pipeline (draft → validate → repair).

    One non-streaming ``CHAT_OPS`` gateway call drafts the ops; the
    SHARED resolver validates them against the grounding/anchors; on
    failures ONE repair round feeds the verbatim errors + safe current
    excerpts back. Validated ops ride the turn STATE (never the streamed
    reply) and a deterministic summary block enters synth's prompt for
    narration; failures surface as ``op_errors`` (visible meta note).
    Degraded providers skip the pipeline entirely.
    """
    from app.ai.agents.context import context_json, parse_context
    from app.ai.agents.prompts import CHAT_OPS
    from app.ai.schemas import ProfileOpsDraft
    from app.services.chat import chat_digest_cache
    from app.services.profile_proposal_service import drop_code, resolve_ops

    prompt = state["prompt"]
    ctx = parse_context(prompt)
    draft_prompt_obj = {
        "message": ctx.get("message", ""),
        "tool_results": ctx.get("tool_results") or {},
        "grounding_notice": ctx.get("grounding_notice"),
        "instruction": (
            "Draft ONLY the profile_ops that fulfill this edit request; "
            "stay within the provided grounding."
        ),
    }
    draft_prompt = context_json(draft_prompt_obj)
    grounding = await chat_digest_cache.grounded_read_keys(
        deps.db, deps.session, state.get("read_keys") or []
    )
    rounds_used = 0
    resolved_ops: list[dict] = []
    failures: list[dict] = []
    op_dicts: list[dict] = []
    ops_started = time.monotonic()
    while True:
        draft = await ainvoke_structured(
            deps.db,
            AITaskType.CHAT_OPS,
            ProfileOpsDraft,
            CHAT_OPS,
            draft_prompt,
            user_id=deps.user.id,
            run=_run_ref(
                deps,
                "ops_draft" if rounds_used == 0 else f"ops_repair:{rounds_used}",
            ),
        )
        rounds_used += 1
        op_dicts = [op.model_dump(mode="json") for op in (draft.ops or [])]
        overflow = max(0, len(op_dicts) - MAX_PROFILE_OPS)
        resolved_ops, failures = await resolve_ops(
            deps.db, deps.user.id, op_dicts[:MAX_PROFILE_OPS], grounding
        )
        if not failures or rounds_used > MAX_OP_REPAIR_ROUNDS:
            break
        # Repair round: verbatim errors point back at the reads.
        ctx = parse_context(draft_prompt)
        ctx["op_errors"] = [
            {
                "kind": f.get("op", {}).get("kind"),
                "reason": str(f.get("reason", ""))[:300],
            }
            for f in failures
        ]
        ctx["hint"] = (
            "Fix the anchor/ungrounded problems or omit the op; the "
            "current entity content is in the tool_results reads."
        )
        draft_prompt = context_json(ctx)
    deps.emit("node_finished", {"id": "ops_draft", "duration_ms": 0})
    _note_node(deps, "ops_draft", "validating profile edits", ops_started, time.monotonic())
    outcomes_payload: dict[str, Any] = {
        "drafted": len(op_dicts),
        "resolved": len(resolved_ops),
        "repaired": 1 if rounds_used > 1 else 0,
        "dropped": {},
        "op_errors": [
            {
                "kind": f.get("op", {}).get("kind"),
                "code": drop_code(f.get("reason", "")),
            }
            for f in failures
        ],
    }
    for failure in failures:
        code = drop_code(failure.get("reason", ""))
        outcomes_payload["dropped"][code] = outcomes_payload["dropped"].get(code, 0) + 1
    prompt = state["prompt"]
    if resolved_ops:
        # Plan 101 AD5: cv_synth ops name their refs ("Sample Internship
        # (projects)") through the same AD1 resolution the card uses, so
        # the narration never echoes a raw UUID.
        from app.services.profile_proposal_service import (
            cv_synth_narration_refs,
            resolve_cv_synth_payload,
        )

        ctx = parse_context(prompt)
        prepared: list[dict] = []
        for op in resolved_ops:
            row = {
                "kind": op.get("kind"),
                "action": op.get("action"),
                "entity_id": str(op.get("entity_id") or "")[:8],
            }
            if op.get("kind") == "cv_synth":
                resolved = await resolve_cv_synth_payload(
                    deps.db, deps.user.id, (op.get("payload") or {})
                )
                row["refs"] = cv_synth_narration_refs(op, resolved)
            elif op.get("kind") == "cv_set_bullets":
                from app.core.errors import DomainError
                from app.services.profile_proposal_service import (
                    resolve_cv_set_bullets,
                )

                try:
                    resolved = await resolve_cv_set_bullets(
                        deps.db, deps.user.id, (op.get("payload") or {})
                    )
                    row["label"] = f"bullets of {resolved['item_label']} on {resolved['cv_title']}"
                    row["count"] = len((op.get("payload") or {}).get("bullets") or [])
                except DomainError:
                    row["label"] = "CV bullets rewrite"
            prepared.append(row)
        ctx["prepared_ops"] = prepared
        prompt = context_json(ctx)
    return {
        "draft_ops": resolved_ops,
        "op_errors": outcomes_payload["op_errors"],
        "ops_done": True,
        "ops_overflow": overflow,
        "prompt": prompt,
        "tool_metadata": {
            **(state.get("tool_metadata") or {}),
            "profile_op_outcomes": outcomes_payload,
        },
    }


async def hitl(state: ChatTurnState, deps: TurnDeps) -> dict:
    """Profile ops → proposal cards (+ notification fanout). Nothing
    applies here; the user resolves each card."""
    from app.ai.schemas import ChatReply
    from app.services.profile_proposal_service import (
        ProfileProposalService,
        notify_proposals,
        proposal_event,
    )

    reply = ChatReply.model_validate(state["reply"])
    drafted = list(state.get("draft_ops") or [])
    overflow = max(0, len(drafted) - MAX_PROFILE_OPS)
    if drafted:
        # Plan 99.3: the pipeline validated+resolved these ops pre-stream
        # (anchored edits already folded into the payload) — the reply's
        # own profile_ops are ignored on pipeline turns (no bypass).
        ops_dicts = [dict(op) for op in drafted[:MAX_PROFILE_OPS]]
        overflow += int(state.get("ops_overflow") or 0)
        ops: list = []
    else:
        ops = reply.profile_ops or []
        ops_dicts = [op.model_dump() for op in ops[:MAX_PROFILE_OPS]]
        overflow = max(overflow, max(0, len(ops) - MAX_PROFILE_OPS))
    created: list = []
    dropped: list = []
    if ops_dicts:
        from app.services.chat import chat_digest_cache

        grounding = await chat_digest_cache.grounded_read_keys(
            deps.db, deps.session, state.get("read_keys") or []
        )
        created, dropped = await ProfileProposalService(deps.db).create_from_ops(
            deps.user.id,
            ops_dicts,
            grounding=grounding,
            chat_session_id=deps.session.id,
            **persona_proposal_snapshot(deps.persona),
        )
        if created:
            await notify_proposals(deps.db, deps.user.id, created, deps.session.id)
    deps.created_proposals = created
    generate_ended = time.monotonic()
    deps.emit(
        "node_finished",
        {
            "id": "generate",
            "duration_ms": int(
                (generate_ended - (deps.generate_started or deps.turn_started)) * 1000
            ),
        },
    )
    _note_node(
        deps,
        "generate",
        "writing the reply",
        deps.generate_started or deps.turn_started,
        generate_ended,
    )
    dropped_reasons = [
        {
            "kind": str(drop["op"].get("kind")),
            "reason": str(drop.get("reason", "")).removeprefix("Value error, ")[:200],
        }
        for drop in dropped[:5]
    ]
    return {
        "proposals": [proposal_event(p) for p in created],
        "proposals_dropped": len(dropped) + overflow,
        "dropped_reasons": dropped_reasons,
        "overflow": overflow,
    }


async def finalize(state: ChatTurnState, deps: TurnDeps) -> dict:
    """Persist the turn + terminal events (meta/proposals/flow/done)."""
    from app.ai.schemas import ChatReply
    from app.services.chat.chat_service import ChatService

    reply = ChatReply.model_validate(state["reply"])
    tool_metadata = dict(state.get("tool_metadata") or {})
    total_ms = int((time.monotonic() - deps.turn_started) * 1000)
    tool_metadata["elapsed_ms"] = total_ms
    tool_metadata["nodes"] = deps.nodes_trace
    if state.get("rounds"):
        tool_metadata["tool_rounds"] = state["rounds"]
    if state.get("degraded"):
        tool_metadata["degraded"] = True
    if state.get("model"):
        tool_metadata["model"] = state["model"]
    if state.get("tokens_in") is not None:
        tool_metadata["tokens_in"] = state["tokens_in"]
    if state.get("tokens_out") is not None:
        tool_metadata["tokens_out"] = state["tokens_out"]
    attribution = persona_attribution(
        deps.persona,
        prompt_hash_value=deps.persona_prompt_hash,
        model=state.get("model"),
    )
    if attribution is not None:
        tool_metadata["persona"] = attribution
    confirmation_events = list(state.get("tool_confirmations") or [])
    proposal_events = [*confirmation_events, *(state.get("proposals") or [])]
    if proposal_events:
        tool_metadata["proposals"] = proposal_events
    dropped = state.get("proposals_dropped") or 0
    if dropped:
        tool_metadata["proposals_dropped"] = dropped
        tool_metadata["proposals_dropped_reasons"] = state.get("dropped_reasons") or []
    op_errors = state.get("op_errors") or []
    if op_errors:
        tool_metadata["profile_op_errors"] = op_errors
    message = await ChatService(deps.db).complete_message(
        deps.session, deps.user_message_id, reply, tool_metadata
    )
    if deps.created_proposals:
        for proposal in deps.created_proposals:
            proposal.chat_message_id = message.id
        await deps.db.commit()
    await ChatService(deps.db).autotitle_if_first_turn(deps.user.id, deps.session.id, deps.content)
    deps.emit(
        "meta",
        {
            "message_id": str(message.id),
            "referenced_job_codes": reply.referenced_job_codes,
            "referenced_posting_refs": tool_metadata.get("refs", []),
            "explore_query": tool_metadata.get("explore_query"),
            "proposals_dropped": dropped or None,
            "proposals_dropped_reasons": tool_metadata.get("proposals_dropped_reasons"),
        },
    )
    for payload in confirmation_events:
        deps.emit("proposal", payload)
    for payload in state.get("proposals") or []:
        deps.emit("proposal", payload)
    deps.emit(
        "flow_finished",
        {
            "flow": "chat",
            "model": state.get("model"),
            "total_ms": total_ms,
            "tool_count": len(tool_metadata.get("tools", [])),
            "proposal_count": len(deps.created_proposals),
        },
    )
    return {"message_id": str(message.id)}


def build_chat_turn_graph(deps: TurnDeps, checkpointer: Any):
    """The main-chat turn graph, deps-injected (built per turn, study
    pattern). Node bodies close over ``deps``; the state stays
    JSON-safe for the checkpointer."""

    def node(name: str, fn):
        async def run(state: ChatTurnState) -> dict:
            return await fn(state, deps)

        run.__name__ = name
        return name, run

    builder = StateGraph(ChatTurnState)
    for name, fn in (
        ("retrieve", retrieve),
        ("agent_round", agent_round),
        ("execute_tools", execute_tools),
        ("ops_draft", ops_draft),
        ("synth", synth),
        ("hitl", hitl),
        ("finalize", finalize),
    ):
        node_name, node_fn = node(name, fn)
        builder.add_node(node_name, node_fn)

    def route_after_tools(state: ChatTurnState) -> str:
        if state.get("pending_calls"):
            return "execute_tools"
        # Plan 99.3: edit-intent turns draft+validate their ops BEFORE
        # the visible answer streams; degraded providers skip the
        # pipeline (parity path) and non-edit turns go straight to synth.
        if state.get("edit_intent") and not state.get("degraded") and not state.get("ops_done"):
            return "ops_draft"
        return "synth"

    builder.add_edge(START, "retrieve")
    builder.add_edge("retrieve", "agent_round")
    builder.add_conditional_edges(
        "agent_round",
        route_after_tools,
        {
            "execute_tools": "execute_tools",
            "ops_draft": "ops_draft",
            "synth": "synth",
        },
    )
    builder.add_edge("execute_tools", "agent_round")
    builder.add_edge("ops_draft", "synth")
    builder.add_edge("synth", "hitl")
    builder.add_edge("hitl", "finalize")
    builder.add_edge("finalize", END)
    return builder.compile(checkpointer=checkpointer)
