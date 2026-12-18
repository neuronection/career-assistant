"""MCP server API surfaces (plan 258 T3.2).

Surfaces:

- ``GET /api/v1/mcp-server/descriptor`` — exact session descriptor (never
  reaches the machine mount).
- ``/api/v1/me/mcp-clients`` — browser-only Connected clients management
  (pair / list / rotate / revoke; tokens shown once, never hashes) plus the
  exact bootstrap ``/exchange``.
- ``/api/v1/admin/mcp-server`` — system admin policy/status/tools/audit and
  the legacy-token migration panel.
- ``/api/v1/admin/tools/connectors`` (canonical) + deprecated
  ``/api/v1/ai/mcp`` (exact legacy routes with headers/telemetry) — the
  compatibility admin routes kept for the registered deprecation window.
  ``/api/v1/ai/mcp/servers*`` stays the separate live external bridge.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from nx_auth.principal import Principal
from nx_auth.stepup import StepUpAction, require_step_up
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.errors import ValidationError
from app.models.ai_model import AIGeneration
from app.models.mcp_binding_model import McpAuditEvent, McpClientBinding
from app.models.user_model import User
from app.services.admin import mcp_tokens
from app.services.audit import admin as admin_audit
from app.services.deps import get_current_user, require_admin
from app.services.mcp import bindings as mcp_bindings
from app.services.mcp.tool_allowlist import (
    MCP_PROMPTS,
    MCP_PROPOSE_TOOLS,
    MCP_READ_TOOLS,
    MCP_RESOURCE_TEMPLATES,
    MCP_RESOURCE_URIS,
    MCP_TOOL_ALLOWLIST,
    allowlist_rows,
)
from app.services.profile.profiles_service import get_or_create_default

router = APIRouter(tags=["mcp"])
descriptor_router = APIRouter(tags=["mcp-server"])
me_router = APIRouter(prefix="/me/mcp-clients", tags=["mcp-clients"])
admin_router = APIRouter(prefix="/admin/mcp-server", tags=["mcp-admin"])

tool_connector_step_up = require_step_up(StepUpAction.TOOL_CONNECTOR)

MCP_ENDPOINT_PATH = "/api/v1/mcp-server"
MCP_LOCAL_ALIAS = "/mcp"


class McpClientIn(BaseModel):
    label: str = Field(default="", max_length=120)
    scopes: list[str] = Field(default_factory=lambda: ["career.read"])
    expires_in_days: int | None = Field(default=None, ge=1, le=365)


class McpPairIn(BaseModel):
    label: str = Field(default="", max_length=120)
    scopes: list[str] = Field(default_factory=lambda: ["career.read"])
    expires_in_days: int | None = Field(default=None, ge=1, le=365)


class McpExchangeIn(BaseModel):
    code: str = Field(min_length=8, max_length=512)
    label: str | None = Field(default=None, max_length=120)


class McpTokenIn(BaseModel):
    label: str = Field(default="", max_length=120)
    scopes: list[str] = Field(default_factory=lambda: ["read"])


class McpSettingsIn(BaseModel):
    write_enabled: bool | None = None
    propose_enabled: bool | None = None


def _legacy_scopes(scopes: list[str] | None) -> list[str]:
    mapped = [mcp_bindings.LEGACY_SCOPE_MAP.get(scope, scope) for scope in (scopes or ["read"])]
    return mcp_bindings.normalize_scopes(mapped)


def _expiry(expires_in_days: int | None) -> datetime | None:
    if expires_in_days is None:
        return None
    return datetime.now(UTC) + timedelta(days=expires_in_days)


async def _enforce_mcp_rate_limit(request: Request, key: str) -> None:
    from app.core.config import settings
    from app.middleware import RATE_LIMIT_POLICY, client_identity

    identity = client_identity(dict(request.scope))
    retry_after = await RATE_LIMIT_POLICY.check(
        "MCP", f"{key}:{identity}", fallback=settings.ratelimit_mcp
    )
    if retry_after is not None:
        raise HTTPException(
            status_code=429,
            detail="Too many requests",
            headers={"Retry-After": str(retry_after)},
        )


async def _default_profile_id(db: AsyncSession, user_id: UUID) -> UUID | None:
    profile = await get_or_create_default(db, user_id)
    return profile.id if profile is not None else None


def _descriptor_payload(request: Request) -> dict[str, object]:
    base = str(request.base_url).rstrip("/")
    return {
        "endpoint": f"{base}{MCP_ENDPOINT_PATH}",
        "local_alias": f"{base}{MCP_LOCAL_ALIAS}",
        "transport": "streamable-http",
        "scopes": list(mcp_bindings.CAREER_SCOPES),
        "tools": allowlist_rows(),
        "read_tools": list(MCP_READ_TOOLS),
        "propose_tools": list(MCP_PROPOSE_TOOLS),
        "tool_allowlist": list(MCP_TOOL_ALLOWLIST),
        "resources": list(MCP_RESOURCE_URIS),
        "resource_templates": list(MCP_RESOURCE_TEMPLATES),
        "prompts": list(MCP_PROMPTS),
        "remote_enabled": mcp_bindings.remote_enabled(),
        "legacy_local_only": True,
    }


@descriptor_router.get("/mcp-server/descriptor")
async def mcp_server_descriptor(request: Request, user: User = Depends(get_current_user)) -> dict:
    """Canonical session-only MCP server descriptor (never the machine mount)."""
    del user
    return _descriptor_payload(request)


# ------------------------------------------------------------ connected clients


@me_router.get("")
async def list_my_clients(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    rows = await mcp_bindings.list_bindings(db, user_id=user.id)
    return [mcp_bindings.public_binding(binding, grant) for binding, grant in rows]


@me_router.post("", status_code=201)
async def create_my_client(
    data: McpClientIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    profile_id = await _default_profile_id(db, user.id)
    binding, grant, plaintext = await mcp_bindings.create_binding(
        db,
        user_id=user.id,
        profile_id=profile_id,
        label=data.label,
        scopes=data.scopes,
        expires_at=_expiry(data.expires_in_days),
    )
    await db.commit()
    return {
        **mcp_bindings.public_binding(binding, grant),
        "token": plaintext,
    }


@me_router.post("/pair")
async def pair_my_client(
    data: McpPairIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    profile_id = await _default_profile_id(db, user.id)
    normalized = mcp_bindings.normalize_scopes(data.scopes)
    await _enforce_mcp_rate_limit(request, f"mcp-pair:{profile_id or user.id}")
    code, ttl = mcp_bindings.issue_pairing_code(
        user_id=user.id,
        profile_id=profile_id,
        scopes=normalized,
        label=data.label,
        binding_expires_at=_expiry(data.expires_in_days),
    )
    return {
        "code": code,
        "expires_in": ttl,
        "scopes": normalized,
        "label": data.label,
        "expires_in_days": data.expires_in_days,
    }


@me_router.post("/exchange")
async def exchange_pairing_code(
    data: McpExchangeIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Exact bootstrap exchange: loopback/JSON/Origin enforced by auth-kit."""
    await _enforce_mcp_rate_limit(request, "mcp-exchange")
    try:
        binding, grant, plaintext = await mcp_bindings.exchange_pairing_code(
            db, data.code, label=data.label
        )
    except ValidationError as error:
        raise HTTPException(status_code=401, detail="Invalid or expired pairing code") from error
    await db.commit()
    return {
        **mcp_bindings.public_binding(binding, grant),
        "token": plaintext,
    }


@me_router.post("/{binding_id}/rotate")
async def rotate_my_client(
    binding_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    binding, grant, plaintext = await mcp_bindings.rotate_binding(
        db, binding_id, user_id=user.id, actor=user.id
    )
    await db.commit()
    return {**mcp_bindings.public_binding(binding, grant), "token": plaintext}


@me_router.delete("/{binding_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_my_client(
    binding_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    await mcp_bindings.revoke_binding(
        db, binding_id, user_id=user.id, reason="revoked", actor=user.id
    )
    await db.commit()


@me_router.get("/{binding_id}/audit")
async def my_client_audit(
    binding_id: UUID,
    limit: int = Query(default=25, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    owner = (
        await db.execute(
            select(McpClientBinding.id).where(
                McpClientBinding.id == binding_id,
                McpClientBinding.user_id == user.id,
            )
        )
    ).scalar()
    if owner is None:
        raise HTTPException(status_code=404, detail="MCP client not found")
    rows = (
        (
            await db.execute(
                select(McpAuditEvent)
                .where(McpAuditEvent.binding_id == binding_id)
                .order_by(McpAuditEvent.created_at.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(row.id),
            "tool": row.tool_key,
            "outcome": row.outcome,
            "request_id": row.request_id,
            "args_redacted": row.args_redacted,
            "duration_ms": row.duration_ms,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]


# ---------------------------------------------------------------- admin policy


async def _admin_status_payload(db: AsyncSession, request: Request) -> dict:
    base = str(request.base_url).rstrip("/")
    enabled = await mcp_tokens.propose_enabled(db)
    rows = await mcp_bindings.list_bindings(db, include_revoked=True)
    legacy = [
        binding for binding, grant in rows if binding.legacy_local_only or grant.legacy_local_only
    ]
    tools = allowlist_rows()
    return {
        "endpoint": f"{base}{MCP_ENDPOINT_PATH}",
        "local_alias": f"{base}{MCP_LOCAL_ALIAS}",
        "transport": "streamable-http",
        "write_enabled": enabled,
        "propose_enabled": enabled,
        "tools": tools,
        "read_tools": list(MCP_READ_TOOLS),
        "write_tools": list(MCP_PROPOSE_TOOLS) if enabled else [],
        "propose_tools": list(MCP_PROPOSE_TOOLS) if enabled else [],
        "active_tokens": sum(
            1 for binding, grant in rows if binding.revoked_at is None and grant.revoked_at is None
        ),
        "legacy_tokens": len(legacy),
        "legacy_notice": (
            "Legacy MCP tokens were migrated local-only; rotate them before "
            "any remote/OAuth eligibility."
            if legacy
            else None
        ),
        "remote_enabled": mcp_bindings.remote_enabled(),
    }


@admin_router.get("/status")
async def admin_mcp_status(
    request: Request,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    del user
    return await _admin_status_payload(db, request)


@admin_router.get("/settings")
async def admin_mcp_settings(
    request: Request,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    del user
    return await _admin_status_payload(db, request)


@admin_router.put("/settings")
async def admin_update_mcp_settings(
    data: McpSettingsIn,
    request: Request,
    user: User = Depends(require_admin),
    _proof: Principal = Depends(tool_connector_step_up),
    db: AsyncSession = Depends(get_db),
) -> dict:
    value = data.propose_enabled if data.propose_enabled is not None else data.write_enabled
    if value is None:
        value = await mcp_tokens.propose_enabled(db)
    await mcp_tokens.set_propose_enabled(db, value, actor=user.id)
    return await _admin_status_payload(db, request)


@admin_router.get("/tools")
async def admin_mcp_tools(
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    del user
    enabled = await mcp_tokens.propose_enabled(db)
    return [
        row
        for row in allowlist_rows()
        if row["scope"] != mcp_bindings.CAREER_PROPOSE_SCOPE or enabled
    ]


@admin_router.get("/clients")
async def admin_list_clients(
    user: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    del user
    rows = await mcp_bindings.list_bindings(db, include_revoked=True)
    return [mcp_bindings.public_binding(binding, grant) for binding, grant in rows]


@admin_router.get("/legacy-tokens")
async def admin_legacy_tokens(
    user: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    del user
    rows = await mcp_bindings.list_bindings(db, include_revoked=True)
    return [
        mcp_bindings.public_binding(binding, grant)
        for binding, grant in rows
        if binding.legacy_local_only or grant.legacy_local_only
    ]


async def _admin_rotate(
    binding_id: UUID,
    user: User,
    db: AsyncSession,
) -> dict:
    binding, grant, plaintext = await mcp_bindings.rotate_binding(db, binding_id, actor=user.id)
    await admin_audit.emit(
        db,
        actor=user.id,
        action="admin.mcp_server.reset_credential",
        resource_ref=admin_audit.resource(
            f"client:{binding.id}", rotated_from=binding.rotated_from_id
        ),
    )
    await db.commit()
    return {**mcp_bindings.public_binding(binding, grant), "token": plaintext}


async def _admin_revoke(
    binding_id: UUID,
    user: User,
    db: AsyncSession,
    reason: str = "admin_revoked",
) -> None:
    await mcp_bindings.revoke_binding(db, binding_id, reason=reason, actor=user.id)
    await admin_audit.emit(
        db,
        actor=user.id,
        action="admin.mcp_server.deactivate",
        resource_ref=admin_audit.resource(f"client:{binding_id}"),
    )
    await db.commit()


@admin_router.post("/clients/{binding_id}/rotate")
async def admin_rotate_client(
    binding_id: UUID,
    user: User = Depends(require_admin),
    _proof: Principal = Depends(tool_connector_step_up),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await _admin_rotate(binding_id, user, db)


@admin_router.delete("/clients/{binding_id}", status_code=status.HTTP_204_NO_CONTENT)
async def admin_revoke_client(
    binding_id: UUID,
    user: User = Depends(require_admin),
    _proof: Principal = Depends(tool_connector_step_up),
    db: AsyncSession = Depends(get_db),
) -> None:
    await _admin_revoke(binding_id, user, db)


@admin_router.post("/legacy-tokens/{binding_id}/rotate")
async def admin_rotate_legacy_token(
    binding_id: UUID,
    user: User = Depends(require_admin),
    _proof: Principal = Depends(tool_connector_step_up),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await _admin_rotate(binding_id, user, db)


@admin_router.delete("/legacy-tokens/{binding_id}", status_code=status.HTTP_204_NO_CONTENT)
async def admin_revoke_legacy_token(
    binding_id: UUID,
    user: User = Depends(require_admin),
    _proof: Principal = Depends(tool_connector_step_up),
    db: AsyncSession = Depends(get_db),
) -> None:
    await _admin_revoke(binding_id, user, db, reason="legacy_revoked")


@admin_router.get("/audit")
async def admin_mcp_audit(
    limit: int = Query(default=25, ge=1, le=200),
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    del user
    rows = (
        (
            await db.execute(
                select(AIGeneration)
                .where(
                    AIGeneration.task_type == "mcp_tool_call",
                    AIGeneration.provider == "mcp",
                    AIGeneration.prompt.like("mcp-server:%"),
                )
                .order_by(AIGeneration.created_at.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(row.id),
            "tool": (row.output or {}).get("tool"),
            "label": row.model,
            "status": row.status,
            "latency_ms": row.latency_ms,
            "request_id": (row.output or {}).get("request_id"),
            "args_redacted": (row.output or {}).get("args"),
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]


# ------------------------------------- legacy connector admin compatibility


async def _legacy_mint(data: McpTokenIn, user: User, db: AsyncSession) -> dict:
    scopes = _legacy_scopes(data.scopes)
    if mcp_bindings.CAREER_PROPOSE_SCOPE in scopes and not await mcp_tokens.propose_enabled(db):
        raise ValidationError("Enable MCP proposal access before minting a propose token")
    profile_id = await _default_profile_id(db, user.id)
    binding, grant, plaintext = await mcp_bindings.create_binding(
        db,
        user_id=user.id,
        profile_id=profile_id,
        label=data.label,
        scopes=scopes,
    )
    await admin_audit.emit(
        db,
        actor=user.id,
        action="admin.mcp.token.mint",
        resource_ref=admin_audit.resource(f"token:{binding.id}", scopes=scopes),
    )
    await db.commit()
    return {**mcp_bindings.public_binding(binding, grant), "token": plaintext}


@router.get("/status")
async def mcp_status(
    request: Request,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    del user
    return await _admin_status_payload(db, request)


@router.put("/settings")
async def update_mcp_settings(
    data: McpSettingsIn,
    request: Request,
    user: User = Depends(require_admin),
    _proof: Principal = Depends(tool_connector_step_up),
    db: AsyncSession = Depends(get_db),
) -> dict:
    value = data.propose_enabled if data.propose_enabled is not None else data.write_enabled
    if value is None:
        value = await mcp_tokens.propose_enabled(db)
    await mcp_tokens.set_propose_enabled(db, value, actor=user.id, action="admin.mcp.write_switch")
    return await _admin_status_payload(db, request)


@router.get("/tokens")
async def list_mcp_tokens(
    user: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    del user
    rows = await mcp_bindings.list_bindings(db, include_revoked=True)
    return [mcp_bindings.public_binding(binding, grant) for binding, grant in rows]


@router.post("/tokens", status_code=201)
async def mint_mcp_token(
    data: McpTokenIn,
    user: User = Depends(require_admin),
    _proof: Principal = Depends(tool_connector_step_up),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await _legacy_mint(data, user, db)


async def _legacy_rotate(token_id: UUID, user: User, db: AsyncSession) -> dict:
    binding, grant, plaintext = await mcp_bindings.rotate_binding(db, token_id, actor=user.id)
    await admin_audit.emit(
        db,
        actor=user.id,
        action="admin.mcp.token.rotate",
        resource_ref=admin_audit.resource(
            f"token:{binding.id}", rotated_from=binding.rotated_from_id
        ),
    )
    await db.commit()
    return {**mcp_bindings.public_binding(binding, grant), "token": plaintext}


@router.post("/tokens/{token_id}/rotate")
async def rotate_mcp_token(
    token_id: UUID,
    user: User = Depends(require_admin),
    _proof: Principal = Depends(tool_connector_step_up),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await _legacy_rotate(token_id, user, db)


@router.delete("/tokens/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_mcp_token(
    token_id: UUID,
    user: User = Depends(require_admin),
    _proof: Principal = Depends(tool_connector_step_up),
    db: AsyncSession = Depends(get_db),
) -> None:
    await mcp_bindings.revoke_binding(db, token_id, reason="revoked", actor=user.id)
    await admin_audit.emit(
        db,
        actor=user.id,
        action="admin.mcp.token.revoke",
        resource_ref=admin_audit.resource(f"token:{token_id}"),
    )
    await db.commit()


@router.get("/tools")
async def mcp_tools(
    user: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    del user
    enabled = await mcp_tokens.propose_enabled(db)
    return [
        row
        for row in allowlist_rows()
        if row["scope"] != mcp_bindings.CAREER_PROPOSE_SCOPE or enabled
    ]


@router.get("/audit")
async def mcp_audit(
    limit: int = Query(default=25, ge=1, le=200),
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    return await admin_mcp_audit(limit=limit, user=user, db=db)
