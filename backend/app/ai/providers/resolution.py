"""Task→model resolution: per-task explicit binding (user > system) >
per-task tier > capability-slot default for the task's ``requires``
(same scope order) > slot tier. AI configuration lives exclusively
in the database (managed via Settings → AI Configuration) — there are no
env-var AI settings.

Capability-slot defaults (plan 100): plain active assignments keyed on
the slot capability itself (``text`` / ``vision`` / ``stt`` / ``tts``) —
the rows setup's gap-fill fills and the settings UI leads with. The
global ``default`` pseudo-task is gone; per-task assignments override
their slot, derived tasks inherit it. The ``tts`` slot stays empty until
career ships a TTS task (no invented rows).

Decision slots (``decision_*`` task types) resolve through the decision
funnel (``app/ai/decide/``), not this module — ``decision`` is not a
slot capability here, so gateway resolution for them returns ``None``.

The built-in mock provider is strictly opt-in via ``MOCK_AI=1`` (infra
knob, dev/test only): when enabled, a system-scope mock provider is
auto-provisioned and mock providers resolve for AI tasks; when disabled,
mock rows are invisible to resolution. In production the gateway blocks
the mock provider regardless. Unconfigured tasks resolve to ``None`` →
AI endpoints return 503 until a provider is configured in the UI.
"""

import logging
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import case, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.ai_provider_model import AIModel, AIProvider, AITaskAssignment
from app.models.enums import AITaskType

logger = logging.getLogger(__name__)

SLOT_TASK_TYPES: tuple[str, ...] = ("text", "vision", "stt", "tts", "embeddings")

SLOT_LABELS: dict[str, str] = {
    "text": "default (text models)",
    "vision": "default (vision models)",
    "stt": "default (transcription models)",
    "tts": "default (speech models)",
    "embeddings": "default (embedding models)",
}

MOCK_PROVIDER_NAME = "Built-in Mock (dev only)"


def _is_local_url(url: str | None) -> bool:
    from urllib.parse import urlparse

    host = (urlparse(url or "").hostname or "").lower()
    return host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local")


@dataclass
class ResolvedModel:
    """The effective model configuration for one AI task invocation."""

    provider_type: str
    base_url: str
    api_key: str | None
    model_name: str
    source: str
    provider_id: str | None = None
    provider_key: str | None = None
    is_local: bool = False
    temperature: float | None = None
    max_tokens: int | None = None
    reasoning_effort: str | None = None
    chat_transport: str | None = None
    tier: str | None = None


def _mock_excluded() -> list:
    """Visibility filter: mock providers only exist when MOCK_AI is on."""
    if settings.mock_ai:
        return []
    return [AIProvider.provider_type != "mock"]


async def _find_assignment(
    db: AsyncSession, task_type: str, scope: str, user_id: UUID | None
) -> tuple[AIProvider, AIModel] | None:
    """Active model-binding assignment (provider+model) for a task at one scope."""
    conditions = [
        AITaskAssignment.task_type == task_type,
        AITaskAssignment.is_active.is_(True),
        AITaskAssignment.scope == scope,
        AIModel.is_active.is_(True),
        AIProvider.is_active.is_(True),
        *_mock_excluded(),
    ]
    if scope == "user":
        if user_id is None:
            return None
        conditions.append(AITaskAssignment.user_id == user_id)
    rows = await db.execute(
        select(AITaskAssignment, AIProvider, AIModel)
        .join(AIProvider, AITaskAssignment.provider_id == AIProvider.id)
        .join(AIModel, AITaskAssignment.model_id == AIModel.id)
        .where(*conditions)
        .limit(1)
    )
    row = rows.first()
    return (row[1], row[2]) if row else None


async def _find_tier_assignment(
    db: AsyncSession, task_type: str, scope: str, user_id: UUID | None
) -> str | None:
    """Active tier-binding assignment (tier set, no model) for a task."""
    conditions = [
        AITaskAssignment.task_type == task_type,
        AITaskAssignment.is_active.is_(True),
        AITaskAssignment.scope == scope,
        AITaskAssignment.tier.is_not(None),
    ]
    if scope == "user":
        if user_id is None:
            return None
        conditions.append(AITaskAssignment.user_id == user_id)
    rows = await db.execute(select(AITaskAssignment.tier).where(*conditions).limit(1))
    return rows.scalars().first()


async def _find_tier_model(
    db: AsyncSession, tier: str, user_id: UUID | None
) -> tuple[AIProvider, AIModel] | None:
    """Best active model registered for a tier; the caller's own providers
    win over system ones, then provider/model name order decides."""
    visibility = [AIProvider.scope == "system"]
    if user_id is not None:
        visibility.append((AIProvider.scope == "user") & (AIProvider.user_id == user_id))
    rows = await db.execute(
        select(AIProvider, AIModel)
        .join(AIModel, AIModel.provider_id == AIProvider.id)
        .where(
            AIModel.is_active.is_(True),
            AIModel.tier == tier,
            AIProvider.is_active.is_(True),
            or_(*visibility),
            *_mock_excluded(),
        )
        .order_by(
            case((AIProvider.scope == "user", 0), else_=1),
            AIProvider.name,
            AIModel.name,
        )
        .limit(1)
    )
    row = rows.first()
    return (row[0], row[1]) if row else None


async def ensure_dev_bootstrap(db: AsyncSession) -> None:
    """Seed a system mock provider once, if opted in (MOCK_AI=1).

    Opt-in is the infra knob only — production still hard-blocks the
    mock in the gateway. The same seeding serves the E2E server
    (``CAREER_APP_ENV=test`` without a configured provider) so the scratch DB
    keeps a Carrier; the mock fixtures register via the import side
    effect below (plan 98/99).
    """
    if settings.is_production or not settings.mock_ai:
        return
    # Import side effect: register the deterministic CHAT reply mock so
    # mock-mode turns (dev UI runs, E2E) produce grounded structured
    # replies (plan 98 — registration lives with the mock, not chatbot).
    from app.ai import mock_chat  # noqa: F401

    any_provider = await db.execute(select(AIProvider.id).limit(1))
    if any_provider.scalars().first() is not None:
        return
    provider = AIProvider(
        name=MOCK_PROVIDER_NAME,
        scope="system",
        provider_type="mock",
        api_base="mock://local",
    )
    db.add(provider)
    await db.flush()
    models = {}
    for model_name in ("mock-large", "mock-small"):
        model = AIModel(provider_id=provider.id, name=model_name, model_name=model_name)
        db.add(model)
        await db.flush()
        models[model_name] = model
    # Slot defaults replace the retired `default` pseudo-task: the mock
    # serves every slot the dev/test suite exercises (dictation +
    # embeddings included); `tts` stays empty — career has no TTS task.
    for slot, model_name in (
        ("text", "mock-large"),
        ("vision", "mock-large"),
        ("stt", "mock-small"),
        ("embeddings", "mock-small"),
    ):
        db.add(
            AITaskAssignment(
                task_type=slot,
                scope="system",
                provider_id=provider.id,
                model_id=models[model_name].id,
            )
        )
    await db.commit()
    logger.info("Dev bootstrap: seeded system mock provider (mock-large/mock-small).")


async def _resolve_scanned(
    db: AsyncSession,
    task_type: str,
    user_id: UUID | None,
    source_suffix: str = "",
    *,
    include_slots: bool = True,
) -> ResolvedModel | None:
    """Scan per-task then capability-slot assignments, user scope before system.

    Explicit model bindings win over tier bindings; the task's own rows
    win over its capability slot's. Slots only apply to slot capabilities
    (``text``/``vision``/``stt``/``tts``) — never to decision tasks, whose
    resolution lives in the decision funnel.

    ``system_only`` tasks (and the ``embeddings`` slot) resolve against
    system rows only: stray user assignments, user capability-slot
    defaults and user tier models are ignored even when a caller supplied
    a user id.
    """
    from app.ai.tasks import TaskScopePolicy, task_capability, task_scope_policy

    try:
        requires = task_capability(task_type)
    except KeyError:
        requires = task_type if task_type in SLOT_TASK_TYPES else ""
    try:
        system_only = task_scope_policy(task_type) == TaskScopePolicy.SYSTEM_ONLY.value
    except KeyError:
        system_only = False
    scopes = ("system",) if system_only else ("user", "system")
    effective_user_id = None if system_only else user_id
    scan_tasks = [task_type]
    if include_slots and requires in SLOT_TASK_TYPES and requires != task_type:
        scan_tasks.append(requires)
    for task in scan_tasks:
        for scope in scopes:
            found = await _find_assignment(db, task, scope, effective_user_id)
            if found:
                provider, model = found
                return ResolvedModel(
                    provider_type=provider.provider_type,
                    base_url=provider.api_base,
                    api_key=provider.api_key,
                    model_name=model.model_name,
                    source=f"{scope}:{task}{source_suffix}",
                    provider_id=str(provider.id),
                    provider_key=provider.preset_key,
                    is_local=bool(provider.is_local)
                    if provider.is_local is not None
                    else _is_local_url(provider.api_base),
                    temperature=model.temperature,
                    max_tokens=model.max_tokens,
                    reasoning_effort=model.reasoning_effort,
                    chat_transport=model.chat_transport,
                    tier=model.tier,
                )
    for task in scan_tasks:
        for scope in scopes:
            tier = await _find_tier_assignment(db, task, scope, effective_user_id)
            if tier is None:
                continue
            found = await _find_tier_model(db, tier, effective_user_id)
            if found:
                provider, model = found
                return ResolvedModel(
                    provider_type=provider.provider_type,
                    base_url=provider.api_base,
                    api_key=provider.api_key,
                    model_name=model.model_name,
                    source=f"{scope}:{task} (tier:{tier}){source_suffix}",
                    provider_id=str(provider.id),
                    provider_key=provider.preset_key,
                    is_local=bool(provider.is_local)
                    if provider.is_local is not None
                    else _is_local_url(provider.api_base),
                    temperature=model.temperature,
                    max_tokens=model.max_tokens,
                    reasoning_effort=model.reasoning_effort,
                    chat_transport=model.chat_transport,
                    tier=tier,
                )
    return None


async def resolve_task_model(
    db: AsyncSession,
    task_type: str,
    user_id: UUID | None = None,
    *,
    allow_dev_bootstrap: bool = True,
) -> ResolvedModel | None:
    """Resolve the effective provider/model for a task and user.

    Returns ``None`` when nothing is configured (before an admin sets up
    providers; the mock provider joins the pool only with MOCK_AI=1 in
    dev/test). Read-only callers pass ``allow_dev_bootstrap=False`` so
    reporting the configuration never seeds one.
    """
    resolved = await _resolve_scanned(db, task_type, user_id)
    if resolved is not None or not allow_dev_bootstrap:
        return resolved
    await ensure_dev_bootstrap(db)
    return await _resolve_scanned(db, task_type, user_id, source_suffix=" (dev bootstrap)")


async def resolve_explicit_task_model(
    db: AsyncSession,
    task_type: str,
    user_id: UUID | None = None,
    *,
    allow_dev_bootstrap: bool = True,
) -> ResolvedModel | None:
    """Resolve a task only when it has its own assignment (no capability slot).

    Used by opt-in, default-off tasks whose contract requires an explicit task
    assignment in addition to a feature flag — inheriting the text slot is not
    enough to make them available.
    """
    resolved = await _resolve_scanned(db, task_type, user_id, include_slots=False)
    if resolved is not None or not allow_dev_bootstrap:
        return resolved
    await ensure_dev_bootstrap(db)
    return await _resolve_scanned(
        db, task_type, user_id, source_suffix=" (dev bootstrap)", include_slots=False
    )


def known_task_types(scope: str | None = None) -> list[dict]:
    """Assignable task types (for the settings UI and assignment guards).

    Capability-slot defaults first (the settings UI's Default models
    group), then the concrete tasks. The legacy ``default`` pseudo-task
    is gone — a slot row is the fallback, keyed on capability. Audit-only
    tasks are never assignable and are omitted. ``scope='user'`` omits
    ``system_only`` tasks and the embeddings slot; ``scope='system'``
    (and the unfiltered default) lists every assignable task with its
    ``scope_policy`` so callers can filter.
    """
    from app.ai.tasks import TASKS_BY_NAME, TaskScopePolicy, is_assignable_task, task_scope_policy

    def wanted(value: str) -> bool:
        if not is_assignable_task(value):
            return False
        if scope == "user":
            return task_scope_policy(value) == TaskScopePolicy.USER_OVERRIDABLE.value
        return True

    tasks: list[dict] = []
    for slot in SLOT_TASK_TYPES:
        if not wanted(slot):
            continue
        policy = task_scope_policy(slot)
        tasks.append(
            {
                "value": slot,
                "label": SLOT_LABELS[slot],
                "is_slot": True,
                "scope_policy": policy,
                "scope": policy,
            }
        )
    for t in AITaskType:
        if not wanted(t.value):
            continue
        task_def = TASKS_BY_NAME[t.value]
        tasks.append(
            {
                "value": t.value,
                "label": t.value.replace("_", " "),
                "tier": task_def.tier,
                "requires": task_def.requires,
                "description": task_def.description,
                "scope_policy": task_def.scope_policy,
                "scope": task_def.scope_policy,
            }
        )
    return tasks
