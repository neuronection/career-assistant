import logging
import time
from uuid import UUID

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.chat_models import discover_google_models, token_cap_kwargs
from app.ai.decide.types import DecisionTransport
from app.ai.providers.errors import classify_provider_error
from app.core.config import settings
from app.core.encryption import MASK_MARKER, encrypt_secret
from app.core.errors import (
    ConflictError,
    PermissionDeniedError,
    ValidationError,
    sanitize_error_detail,
)
from app.models.ai_provider_model import AIModel, AIProvider, AITaskAssignment
from app.models.enums import AIProviderType, AITaskTier
from app.models.user_model import User
from app.services.audit import admin as admin_audit

logger = logging.getLogger(__name__)


CONNECTION_TEST_PROMPT = "Reply with the single word: OK"


def _test_failure(error: Exception, provider: AIProvider, detail: str) -> dict:
    """Connection-test failure with the §15 error code beside the message."""
    classified = classify_provider_error(
        error,
        local_provider=bool(provider.is_local),
        api_key=provider.api_key,
        attempted_preset=provider.preset_key,
    )
    return {"ok": False, "error": detail, "code": classified.code.value}


def normalize_scope(scope: str | None) -> str:
    """Closed admin scope: only ``system`` is global; everything else is owner."""
    return "system" if scope == "system" else "user"


def _validate_provider_type(provider_type: str) -> str:
    """Normalise/validate a provider type value (mock is dev-only)."""
    try:
        validated = AIProviderType(provider_type).value
    except ValueError as exc:
        raise ValidationError(f"Unknown provider type: {provider_type}") from exc
    if validated == AIProviderType.MOCK.value and not settings.is_dev:
        raise ValidationError("The mock provider is only available in development environments.")
    return validated


def _validate_tier(tier: str | None) -> str | None:
    """Normalise/validate a model-tier value."""
    if tier is None:
        return None
    try:
        return AITaskTier(tier).value
    except ValueError as exc:
        raise ValidationError(f"Unknown model tier: {tier}") from exc


def _validate_reasoning_effort(effort: str | None) -> str | None:
    """Normalise a reasoning-effort value (empty string clears the knob).

    Free text on purpose: OpenAI-style levels (none/minimal/low/medium/
    high/xhigh/max) cover the UI presets, and the "Custom…" fallback in
    the registry must keep working for provider-specific tokens.
    """
    if effort is None:
        return None
    return effort.strip() or None


_VISION_HINTS = (
    "gemini",
    "gpt-4o",
    "gpt-4.1",
    "gpt-4-turbo",
    "gpt-5",
    "gpt-6",
    "claude-3",
    "claude-4",
    "claude-sonnet",
    "claude-opus",
    "claude-haiku",
    "vision",
    "-vl",
    "llava",
    "pixtral",
    "gemma3",
)

_TOOL_HINTS = (
    "gpt-4",
    "gpt-5",
    "gpt-6",
    "o3",
    "o4",
    "claude",
    "gemini",
    "deepseek",
    "qwen",
    "mistral",
    "llama",
)


def infer_caps(model_name: str) -> list[str]:
    """Best-effort capability inference for a fetched model id (§15).

    The split vocabulary: ``stt`` and ``tts`` are distinct; ``decision``
    is NEVER inferred — it is explicit-only (D1), set by setup from the
    preset's decision catalog or by hand on a decision provider.
    """
    name = model_name.lower()
    if "embedding" in name or "bge" in name:
        return ["embeddings"]
    if any(hint in name for hint in ("whisper", "transcribe", "stt")):
        return ["stt"]
    if any(hint in name for hint in ("tts", "speech", "voice")):
        return ["tts"]
    caps = ["text"]
    if any(hint in name for hint in _VISION_HINTS):
        caps.append("vision")
    if any(hint in name for hint in _TOOL_HINTS):
        caps.append("tools")
    return caps


def transport_decision_caps(decision_transport: str | None) -> frozenset[str]:
    """Decision capabilities a transport declares (D2b sparse matrix).

    Delegates to the decide layer's matrix — the single source both the
    assignment guard and the resolver route by.
    """
    from app.ai.decide.types import transport_decision_caps as _matrix

    return frozenset(cap.value for cap in _matrix(decision_transport))


def decision_capability_of_task(task_type: str) -> str | None:
    """The D2b capability a decision_* task type routes to (else None)."""
    mapping = {
        "decision_tool_dispatch": "tool-dispatch",
        "decision_boolean_gate": "boolean-gate",
        "decision_choice": "choice",
        "decision_score": "score",
    }
    return mapping.get(task_type)


class CapabilityMismatchError(ValidationError):
    """Slot-separation guard (D4): model caps do not satisfy the slot."""


async def _check_assignment_capability(
    db: AsyncSession, model: AIModel, task_type: str, requires: str | None
) -> None:
    """Enforce slot separation both directions on assignment writes.

    Decision slots accept only decision-cap models whose transport
    declares the slot's capability; decision-cap models never satisfy
    text/vision/… tasks. Models with NULL caps stay assignable to
    non-decision tasks (career's "not declared" row semantics) but never
    to decision slots — ``decision`` is explicit-only.
    """
    caps = model.caps or []
    capability = requires
    if requires is None:
        from app.ai.providers.resolution import SLOT_TASK_TYPES

        # A capability-slot default requires its own capability: the
        # embeddings slot requires `embeddings`, never `text` (which is
        # only the text slot's requirement).
        capability = task_type if task_type in SLOT_TASK_TYPES else None
    if task_type.startswith("decision_"):
        slot_cap = decision_capability_of_task(task_type)
        if slot_cap is None:
            raise CapabilityMismatchError(f"'{task_type}' is not an assignable decision slot")
        if "decision" not in caps:
            raise CapabilityMismatchError(
                "decision slots require a model with the 'decision' capability"
            )
        if slot_cap not in transport_decision_caps(model.decision_transport):
            raise CapabilityMismatchError(f"the model's transport does not serve '{task_type}'")
        return
    if task_type == "decision":
        # ADR-0036: the decision default slot — decision-capable models
        # only (per-kind serviceability stays the resolver's check).
        if "decision" not in caps:
            raise CapabilityMismatchError(
                "decision slots require a model with the 'decision' capability"
            )
        if not transport_decision_caps(model.decision_transport):
            raise CapabilityMismatchError("the model's transport declares no decision capabilities")
        return
    if "decision" in caps:
        raise CapabilityMismatchError("decision models are assigned to decision slots only")
    if capability and capability not in caps and model.caps is not None:
        raise CapabilityMismatchError(f"task requires the '{capability}' capability")
    # Non-chat kinds are slot-exclusive too. An embeddings model may carry
    # `text`/`vision` as input modalities, but it only serves embeddings
    # tasks/slots — never chat/vision tasks; same for stt/tts.
    declared_kinds = [cap for cap in caps if cap in ("embeddings", "stt", "tts")]
    if declared_kinds and capability not in declared_kinds:
        kind = declared_kinds[0]
        raise CapabilityMismatchError(f"{kind} models are assigned to {kind} tasks only")


async def _provider_name_conflict(
    db: AsyncSession,
    *,
    scope: str,
    user_id: UUID | None,
    name: str,
    exclude_id: UUID | None = None,
) -> bool:
    """True when another provider in the same scope already carries ``name``.

    Comparison is trimmed and case-insensitive; NULL user_id (system rows)
    is grouped explicitly because SQL equality never matches NULL.
    """
    stmt = select(AIProvider.id).where(
        AIProvider.scope == scope,
        func.lower(func.trim(AIProvider.name)) == name.strip().lower(),
    )
    if user_id is None:
        stmt = stmt.where(AIProvider.user_id.is_(None))
    else:
        stmt = stmt.where(AIProvider.user_id == user_id)
    if exclude_id is not None:
        stmt = stmt.where(AIProvider.id != exclude_id)
    return (await db.execute(stmt.limit(1))).scalars().first() is not None


async def _model_name_conflict(
    db: AsyncSession,
    *,
    provider_id: UUID,
    model_name: str | None = None,
    name: str | None = None,
    exclude_id: UUID | None = None,
) -> ConflictError | None:
    """Return the conflict error when the provider already holds the model.

    A model is identified by its wire ``model_name`` and labelled by
    ``name``; both are checked trimmed and case-insensitively so two rows
    cannot render as the same model in the registry.
    """
    checks = []
    if model_name is not None:
        checks.append(func.lower(func.trim(AIModel.model_name)) == model_name.strip().lower())
    if name is not None:
        checks.append(func.lower(func.trim(AIModel.name)) == name.strip().lower())
    if not checks:
        return None
    stmt = select(AIModel).where(AIModel.provider_id == provider_id, or_(*checks))
    if exclude_id is not None:
        stmt = stmt.where(AIModel.id != exclude_id)
    existing = (await db.execute(stmt.limit(1))).scalars().first()
    if existing is None:
        return None
    if model_name is not None and existing.model_name.strip().lower() == model_name.strip().lower():
        return ConflictError(
            f"A model with id '{model_name.strip()}' already exists on this provider."
        )
    return ConflictError(f"A model named '{(name or '').strip()}' already exists on this provider.")


class AIProviderService:
    """CRUD for providers, models and task assignments (scoped)."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def list_providers(self, user: User) -> list[AIProvider]:
        """System providers + the caller's personal providers."""
        rows = await self.db.execute(
            select(AIProvider)
            .where(or_(AIProvider.scope == "system", AIProvider.user_id == user.id))
            .order_by(AIProvider.scope, AIProvider.name)
        )
        return list(rows.scalars().all())

    async def get_provider(self, provider_id: UUID, user: User) -> AIProvider:
        """Fetch a provider the caller can see."""
        rows = await self.db.execute(select(AIProvider).where(AIProvider.id == provider_id))
        provider = rows.scalars().first()
        if provider is None:
            raise ValidationError("Provider not found")
        if provider.scope != "system" and provider.user_id != user.id:
            raise PermissionDeniedError("Not your provider")
        return provider

    async def create_provider(
        self,
        user: User,
        *,
        name: str,
        provider_type: str,
        api_base: str,
        api_key: str | None,
        scope: str = "user",
        is_local: bool | None = None,
        country: str | None = None,
    ) -> AIProvider:
        """Create a provider; system scope requires admin."""
        scope = normalize_scope(scope)
        if scope == "system" and not user.is_admin:
            raise PermissionDeniedError("Only admins can add global providers")
        name = name.strip()
        if not name:
            raise ValidationError("Provider name is required")
        owner_id = user.id if scope == "user" else None
        if await _provider_name_conflict(self.db, scope=scope, user_id=owner_id, name=name):
            raise ConflictError(f"A provider named '{name}' already exists.")
        provider = AIProvider(
            name=name,
            scope=scope,
            user_id=owner_id,
            provider_type=_validate_provider_type(provider_type),
            api_base=api_base,
            api_key_encrypted=encrypt_secret(api_key),
            is_local=is_local,
            country=country,
        )
        self.db.add(provider)
        try:
            await self.db.flush()
        except IntegrityError as exc:
            await self.db.rollback()
            raise ConflictError(f"A provider named '{name}' already exists.") from exc
        await admin_audit.emit(
            self.db,
            actor=user.id,
            action="admin.ai.provider.create",
            resource_ref=admin_audit.resource(f"provider:{provider.id}", scope=scope),
        )
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise ConflictError(f"A provider named '{name}' already exists.") from exc
        await self.db.refresh(provider)
        return provider

    async def update_provider(
        self,
        provider_id: UUID,
        user: User,
        *,
        name: str | None = None,
        provider_type: str | None = None,
        api_base: str | None = None,
        api_key: str | None = None,
        is_active: bool | None = None,
        is_local: bool | None = None,
        country: str | None = None,
    ) -> AIProvider:
        """Update a provider; ``***`` preserves the existing key."""
        provider = await self.get_provider(provider_id, user)
        if provider.scope == "system" and not user.is_admin:
            raise PermissionDeniedError("Only admins can edit global providers")
        if name is not None:
            name = name.strip()
            if not name:
                raise ValidationError("Provider name is required")
            if await _provider_name_conflict(
                self.db,
                scope=provider.scope,
                user_id=user.id if provider.scope == "user" else None,
                name=name,
                exclude_id=provider.id,
            ):
                raise ConflictError(f"A provider named '{name}' already exists.")
            provider.name = name
        if provider_type is not None:
            provider.provider_type = _validate_provider_type(provider_type)
        if api_base is not None:
            provider.api_base = api_base
        if is_active is not None:
            provider.is_active = is_active
        if is_local is not None:
            provider.is_local = is_local
        if country is not None:
            provider.country = country
        if api_key is not None and api_key != MASK_MARKER:
            provider.api_key_encrypted = encrypt_secret(api_key)
        self.db.add(provider)
        await admin_audit.emit(
            self.db,
            actor=user.id,
            action="admin.ai.provider.update",
            resource_ref=admin_audit.resource(f"provider:{provider.id}", scope=provider.scope),
        )
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise ConflictError(f"A provider named '{provider.name}' already exists.") from exc
        await self.db.refresh(provider)
        return provider

    async def delete_provider(self, provider_id: UUID, user: User) -> None:
        """Delete a provider the caller owns (or any global one if admin)."""
        provider = await self.get_provider(provider_id, user)
        if provider.scope == "system" and not user.is_admin:
            raise PermissionDeniedError("Only admins can delete global providers")
        await admin_audit.emit(
            self.db,
            actor=user.id,
            action="admin.ai.provider.delete",
            resource_ref=admin_audit.resource(f"provider:{provider.id}", scope=provider.scope),
        )
        await self.db.delete(provider)
        await self.db.commit()

    async def list_models(self, provider_id: UUID, user: User) -> list[AIModel]:
        """Models of a provider the caller can see."""
        provider = await self.get_provider(provider_id, user)
        rows = await self.db.execute(
            select(AIModel).where(AIModel.provider_id == provider_id).order_by(AIModel.name)
        )
        models = list(rows.scalars().all())
        if provider.scope == "user":
            models = [model for model in models if "embeddings" not in (model.caps or [])]
        return models

    async def add_model(
        self,
        provider_id: UUID,
        user: User,
        *,
        name: str,
        model_name: str,
        temperature: float | None = None,
        max_tokens: int | None = None,
        reasoning_effort: str | None = None,
        tier: str | None = None,
        caps: list[str] | None = None,
        decision_transport: str | None = None,
    ) -> AIModel:
        """Add a model to a provider (tier declares which tier it serves)."""
        provider = await self.get_provider(provider_id, user)
        if provider.scope == "system" and not user.is_admin:
            raise ValidationError("Only admins can add models to global providers")
        name = name.strip()
        model_name = model_name.strip()
        if not name or not model_name:
            raise ValidationError("Model name and model id are required")
        conflict = await _model_name_conflict(
            self.db,
            provider_id=provider.id,
            model_name=model_name,
            name=name,
        )
        if conflict is not None:
            raise conflict
        if provider.scope == "user" and caps is not None and "embeddings" in caps:
            raise ValidationError(
                "embeddings models are system-only and cannot be added personally"
            )
        decision_cap = (caps is not None and "decision" in caps) or (
            provider.provider_type == "decision"
        )
        model = AIModel(
            provider_id=provider.id,
            name=name,
            model_name=model_name,
            temperature=temperature,
            max_tokens=max_tokens,
            reasoning_effort=_validate_reasoning_effort(reasoning_effort),
            tier=_validate_tier(tier),
            caps=caps,
            decision_transport=(decision_transport or DecisionTransport.SYSTEMONE.value)
            if decision_cap
            else None,
        )
        self.db.add(model)
        try:
            await self.db.flush()
        except IntegrityError as exc:
            await self.db.rollback()
            raise ConflictError(
                f"A model with id '{model_name}' already exists on this provider."
            ) from exc
        await admin_audit.emit(
            self.db,
            actor=user.id,
            action="admin.ai.model.create",
            resource_ref=admin_audit.resource(
                f"model:{model.id}", provider=provider.id, scope=provider.scope
            ),
        )
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise ConflictError(
                f"A model with id '{model_name}' already exists on this provider."
            ) from exc
        await self.db.refresh(model)
        return model

    async def update_model(
        self,
        model_id: UUID,
        user: User,
        *,
        name: str | None = None,
        is_active: bool | None = None,
        reasoning_effort: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        caps: list[str] | None = None,
        decision_transport: str | None = None,
        set_temperature: bool = False,
        set_max_tokens: bool = False,
        set_reasoning_effort: bool = False,
        set_caps: bool = False,
        set_decision_transport: bool = False,
    ) -> AIModel:
        """Edit a registered model (``set_*`` flags clear optional caps)."""
        rows = await self.db.execute(select(AIModel).where(AIModel.id == model_id))
        model = rows.scalars().first()
        if model is None:
            raise ValidationError("Model not found")
        provider = await self.get_provider(model.provider_id, user)
        if provider.scope == "system" and not user.is_admin:
            raise PermissionDeniedError("Only admins can edit global models")
        if set_caps and provider.scope == "user" and caps is not None and "embeddings" in caps:
            raise ValidationError(
                "embeddings models are system-only and cannot be added personally"
            )
        if name is not None:
            name = name.strip()
            if not name:
                raise ValidationError("Model name is required")
            conflict = await _model_name_conflict(
                self.db,
                provider_id=provider.id,
                name=name,
                exclude_id=model.id,
            )
            if conflict is not None:
                raise conflict
            model.name = name
        if is_active is not None:
            model.is_active = is_active
        if set_reasoning_effort:
            model.reasoning_effort = _validate_reasoning_effort(reasoning_effort)
        if set_temperature:
            model.temperature = temperature
        if set_max_tokens:
            model.max_tokens = max_tokens
        if set_caps:
            model.caps = caps
        effective_caps = caps if set_caps else model.caps
        decision_kept = (effective_caps is not None and "decision" in effective_caps) or (
            provider.provider_type == "decision"
        )
        if decision_kept:
            model.decision_transport = decision_transport or DecisionTransport.SYSTEMONE.value
        elif set_decision_transport or set_caps:
            # caps moved away from decision (or the transport was set
            # explicitly) — nothing to carry without the capability.
            model.decision_transport = decision_transport
        self.db.add(model)
        await admin_audit.emit(
            self.db,
            actor=user.id,
            action="admin.ai.model.update",
            resource_ref=admin_audit.resource(
                f"model:{model.id}", provider=provider.id, scope=provider.scope
            ),
        )
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise ConflictError(
                f"A model named '{model.name}' already exists on this provider."
            ) from exc
        await self.db.refresh(model)
        return model

    async def delete_model(self, model_id: UUID, user: User) -> None:
        """Delete a model (and its assignments)."""
        rows = await self.db.execute(select(AIModel).where(AIModel.id == model_id))
        model = rows.scalars().first()
        if model is None:
            raise ValidationError("Model not found")
        provider = await self.get_provider(model.provider_id, user)
        if provider.scope == "system" and not user.is_admin:
            raise PermissionDeniedError("Only admins can delete global models")
        await admin_audit.emit(
            self.db,
            actor=user.id,
            action="admin.ai.model.delete",
            resource_ref=admin_audit.resource(
                f"model:{model.id}", provider=provider.id, scope=provider.scope
            ),
        )
        await self.db.delete(model)
        await self.db.commit()

    async def set_assignment(
        self,
        user: User,
        *,
        task_type: str,
        scope: str,
        model_id: UUID | None,
        tier: str | None = None,
    ) -> AITaskAssignment:
        """Create/update the assignment for a task at a scope.

        ``model_id`` binds a concrete model (explicit override); a ``tier``
        with no model routes the task to the best model registered for that
        tier; both ``None`` clears the assignment. Capability-slot defaults
        (``text``/``vision``/``stt``/``tts``) and decision slots are
        assignable like any task type, under D4 slot-separation guards.
        """
        scope = normalize_scope(scope)
        if scope == "system" and not user.is_admin:
            raise PermissionDeniedError("Only admins can change global task assignments")
        from app.ai.tasks import (
            SLOT_TASKS,
            TASKS_BY_NAME,
            is_assignable_task,
            is_user_overridable_task,
        )

        task_requires = None
        if not is_assignable_task(task_type):
            raise ValidationError(f"Unknown or non-assignable task type: {task_type}")
        if task_type in TASKS_BY_NAME:
            task_requires = TASKS_BY_NAME[task_type].requires
        elif task_type not in SLOT_TASKS:
            raise ValidationError(f"Unknown task type: {task_type}")
        if scope == "user" and not is_user_overridable_task(task_type):
            raise ValidationError(
                f"Task '{task_type}' is system-only and cannot be assigned at user scope"
            )
        tier = _validate_tier(tier)
        provider_id = None
        if model_id is not None:
            tier = None
            rows = await self.db.execute(select(AIModel).where(AIModel.id == model_id))
            model = rows.scalars().first()
            if model is None:
                raise ValidationError("Model not found")
            provider = await self.get_provider(model.provider_id, user)
            if provider.scope != scope and not (scope == "system" and provider.scope == "system"):
                raise PermissionDeniedError("Model belongs to another scope")
            await _check_assignment_capability(self.db, model, task_type, task_requires)
            provider_id = provider.id
        assignment_rows = await self.db.execute(
            select(AITaskAssignment).where(
                AITaskAssignment.task_type == task_type,
                AITaskAssignment.scope == scope,
                AITaskAssignment.user_id == (user.id if scope == "user" else None),
            )
        )
        assignment = assignment_rows.scalars().first()
        if assignment is None:
            assignment = AITaskAssignment(
                task_type=task_type,
                scope=scope,
                user_id=user.id if scope == "user" else None,
            )
            self.db.add(assignment)
        assignment.provider_id = provider_id
        assignment.model_id = model_id
        assignment.tier = tier
        assignment.is_active = model_id is not None or tier is not None
        await admin_audit.emit(
            self.db,
            actor=user.id,
            action="admin.ai.task.update",
            resource_ref=admin_audit.resource(
                task=task_type,
                scope=scope,
                model=model_id,
                tier=tier,
            ),
        )
        await self.db.commit()
        await self.db.refresh(assignment)
        return assignment

    async def list_assignments(self, user: User, scope: str) -> list[AITaskAssignment]:
        """Assignments at one scope visible to the caller."""
        from app.ai.tasks import is_user_overridable_task, task_audit_only

        query = select(AITaskAssignment).where(AITaskAssignment.scope == scope)
        if scope == "user":
            query = query.where(AITaskAssignment.user_id == user.id)
        rows = await self.db.execute(query)
        assignments = [row for row in rows.scalars().all() if not task_audit_only(row.task_type)]
        if scope == "user":
            assignments = [row for row in assignments if is_user_overridable_task(row.task_type)]
        return assignments

    async def fetch_external_models(
        self,
        provider_id: UUID,
        user: User,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> list[dict]:
        """Fetch available models from the provider's /models API endpoint.

        Works with OpenAI-style catalogs (openai + openai_compatible); mock
        providers return a canned list.
        """
        provider = await self.get_provider(provider_id, user)
        if provider.provider_type == "mock":
            if not settings.is_dev:
                raise ValidationError("The mock provider is only available in development.")
            return [
                {"id": "mock-large", "name": "Mock Large", "owned_by": "mock"},
                {"id": "mock-small", "name": "Mock Small", "owned_by": "mock"},
            ]
        if provider.provider_type == "google":
            return await self._fetch_external_models_google(provider)
        if provider.provider_type not in ("openai", "openai_compatible"):
            raise ValidationError(
                f"External model listing is not supported for {provider.provider_type}"
            )

        headers = {"Authorization": f"Bearer {provider.api_key or 'missing'}"}
        url = f"{provider.api_base.rstrip('/')}/models"
        try:
            async with httpx.AsyncClient(transport=transport) as client:
                response = await client.get(url, headers=headers, timeout=10.0)
                response.raise_for_status()
                data = response.json()
        except Exception as exc:
            raise ValidationError(f"Failed to fetch external models: {exc}") from exc

        models = [
            {
                "id": item.get("id"),
                "name": item.get("id"),
                "owned_by": item.get("owned_by"),
            }
            for item in data.get("data", [])
            if item.get("id")
        ]
        if provider.scope == "user":
            models = [
                model
                for model in models
                if "embeddings" not in infer_caps(str(model.get("id") or ""))
            ]
        models.sort(key=lambda m: m["name"])
        return models

    async def _fetch_external_models_google(self, provider: AIProvider) -> list[dict]:
        """Gemini catalog — delegated to the model factory, the single
        google-genai import site (AI-layer import boundary)."""
        try:
            return await discover_google_models(provider.api_key, provider.api_base)
        except Exception as exc:
            raise ValidationError(f"Failed to fetch external models: {exc}") from exc

    async def list_all_models(self, user: User) -> list[tuple[AIModel, AIProvider]]:
        """All active models the caller can see, joined with their provider."""
        rows = await self.db.execute(
            select(AIModel, AIProvider)
            .join(AIProvider, AIModel.provider_id == AIProvider.id)
            .where(
                AIModel.is_active.is_(True),
                or_(AIProvider.scope == "system", AIProvider.user_id == user.id),
            )
            .order_by(AIProvider.name, AIModel.name)
        )
        return [
            (model, provider)
            for model, provider in rows.all()
            if not (provider.scope == "user" and "embeddings" in (model.caps or []))
        ]

    async def run_test(
        self,
        user: User,
        *,
        provider_id: UUID,
        model_id: UUID,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> dict:
        """Ping a provider/model with a minimal completion (plain httpx).

        Decision-capable models validate through the decision probe (one
        typed question under the abort timeout — never a chat
        completion), even on mixed providers: a decision model on an
        openai-compatible provider (e.g. OpenRouter) 400s on
        chat/completions.
        """
        provider = await self.get_provider(provider_id, user)
        rows = await self.db.execute(select(AIModel).where(AIModel.id == model_id))
        model = rows.scalars().first()
        if model is None or model.provider_id != provider.id:
            raise ValidationError("Model not found on this provider")
        if provider.provider_type == "mock":
            if not settings.is_dev:
                raise ValidationError("The mock provider is only available in development.")
            return {"ok": True, "reply": "mock provider: always OK"}
        started = time.monotonic()
        if (
            provider.provider_type == "decision"
            or model.decision_transport
            or "decision" in (model.caps or [])
        ):
            from app.ai.decide.systemone.probe import DecisionProbeInput, probe_decision_provider

            probe = await probe_decision_provider(
                DecisionProbeInput(provider=provider, model=model, api_key=provider.api_key or "")
            )
            if probe.ok:
                result: dict = {
                    "ok": True,
                    "reply": f"decision endpoint OK ({probe.resolved_model or 'probe'})",
                }
            else:
                result = {
                    "ok": False,
                    "error": probe.error or "decision probe failed",
                    "code": "unknown",
                }
        elif provider.provider_type == "google":
            result = await self._run_test_google(provider, model, transport)
        else:
            result = await self._run_test_openai_compatible(provider, model, transport)
        await self._record_connection_test(user, provider, model, result, started)
        return result

    async def _run_test_openai_compatible(
        self,
        provider: AIProvider,
        model: AIModel,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> dict:
        url = f"{provider.api_base.rstrip('/')}/chat/completions"
        payload = {
            "model": model.model_name,
            "messages": [{"role": "user", "content": CONNECTION_TEST_PROMPT}],
            **token_cap_kwargs(provider.provider_type, 5, provider.api_base),
        }
        if model.temperature is not None:
            # Unset means "omit" — reasoning models reject non-default values.
            payload["temperature"] = model.temperature
        headers = {"Authorization": f"Bearer {provider.api_key or 'missing'}"}
        try:
            async with httpx.AsyncClient(transport=transport, timeout=20.0) as client:
                response = await client.post(url, json=payload, headers=headers)
                response.raise_for_status()
                data = response.json()
            reply = (data["choices"][0]["message"]["content"] or "").strip()
            return {"ok": True, "reply": reply[:200]}
        except httpx.HTTPStatusError as exc:
            detail = f"Error code: {exc.response.status_code} - {exc.response.text}"
            return _test_failure(exc, provider, detail[:300])
        except Exception as exc:
            return _test_failure(exc, provider, sanitize_error_detail(str(exc)))

    async def _record_connection_test(
        self,
        user: User,
        provider: AIProvider,
        model: AIModel,
        result: dict,
        started: float,
    ) -> None:
        """Every connection ping lands in ``ai_generations`` — a transport
        probe is not a task (no registry entry, no prompt version), but it
        spends tokens and belongs in the audit trail like any other call."""
        from app.models.ai_model import AIGeneration

        ok = bool(result.get("ok"))
        row = AIGeneration(
            user_id=user.id,
            task_type="connection_test",
            provider=provider.provider_type,
            model=model.model_name[:80],
            prompt=CONNECTION_TEST_PROMPT,
            output={"reply": str(result.get("reply") or "")[:500]} if ok else None,
            latency_ms=(time.monotonic() - started) * 1000,
            status="ok" if ok else "error",
            error=str(result.get("error") or "")[:1000],
        )
        self.db.add(row)
        await self.db.commit()

    async def _run_test_google(
        self,
        provider: AIProvider,
        model: AIModel,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> dict:
        """Connection test for native Gemini providers.

        The Gemini API has no OpenAI chat-completions wire, so instead of
        the raw REST ping this builds the real factory chat model (1-token
        cap) and invokes it — the transport seam keeps tests offline.
        """
        from app.ai.chat_models import build_chat_model
        from app.ai.providers.resolution import ResolvedModel

        resolved = ResolvedModel(
            provider_type=provider.provider_type,
            base_url=provider.api_base,
            api_key=provider.api_key,
            model_name=model.model_name,
            source="connection-test",
            temperature=model.temperature,
            max_tokens=5,
        )
        try:
            chat = build_chat_model(resolved, transport=transport)
            response = await chat.ainvoke("Reply with the single word: OK")
            content = response.content
            reply = content.strip() if isinstance(content, str) else str(content)
            return {"ok": True, "reply": reply[:200]}
        except Exception as exc:
            return _test_failure(exc, provider, str(exc)[:300])
