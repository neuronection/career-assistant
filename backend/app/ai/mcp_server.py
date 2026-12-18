"""Career MCP server (plan 258 T3.2): one FastMCP app at the canonical
``/api/v1/mcp-server`` mount plus the local-only ``/mcp`` alias.

Governance:

- **Binding auth** — opaque bearer tokens resolve through
  :mod:`app.services.mcp.bindings` (SHA-256 digests, epoch, expiry,
  revocation, closed ``career.read``/``career.propose`` scopes); the user
  and profile are server-derived from the binding, never request-selected.
- **Explicit allowlist** — only :mod:`app.services.mcp.tool_allowlist`
  entries are registered. Direct mutations, destructive cards, inference
  and budget tools stay internal chat-only; ``profile_update`` is Class-B
  proposal-only (``hitl=True``).
- **Redacted audit** — every call lands on ``ai_generations`` and
  ``mcp_audit_events`` with redacted args (ids/digests only).
- **Same funnel** — handlers execute through ``run_tool``; the shared
  limiter wraps the ASGI app per client host.
"""

from __future__ import annotations

import inspect
import json
import time
import uuid
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Any

from app.core.config import settings
from app.middleware import RATE_LIMIT_POLICY
from app.services.mcp import audit as mcp_audit
from app.services.mcp import bindings as mcp_bindings
from app.services.mcp.tool_allowlist import (
    is_allowed_tool,
    tool_scope,
)

READ_SCOPE = mcp_bindings.CAREER_READ_SCOPE
PROPOSE_SCOPE = mcp_bindings.CAREER_PROPOSE_SCOPE
WRITE_SCOPE = PROPOSE_SCOPE

_SESSION_FACTORY: Any | None = None
_REQUEST_PATH: ContextVar[str | None] = ContextVar("mcp_request_path", default=None)


def set_session_factory(factory: Any | None) -> None:
    """Test/DI seam for the per-request MCP session factory."""
    global _SESSION_FACTORY
    _SESSION_FACTORY = factory


def _scope_path(scope: Any) -> str:
    root = str(scope.get("root_path") or "").rstrip("/")
    path = str(scope.get("path") or "")
    if root and not (path == root or path.startswith(root + "/")):
        path = f"{root}/{path.lstrip('/')}" if path != "/" else f"{root}/"
    return path.split("?", 1)[0] or "/"


def _session():
    """A fresh session for one MCP request (tests patch this seam so the
    server shares the test transaction)."""
    if _SESSION_FACTORY is not None:
        return _SESSION_FACTORY()
    from app.core.database import AsyncSessionLocal

    return AsyncSessionLocal()


def _access_token():
    """The current request's AccessToken (None outside an authenticated
    MCP request)."""
    from fastmcp.server.dependencies import get_access_token

    return get_access_token()


def _claims(access=None) -> dict:
    token = access or _access_token()
    return dict((token.claims or {}) if token is not None else {})


def _bound_uuid(claims: dict, name: str) -> uuid.UUID | None:
    value = claims.get(name)
    if not value:
        return None
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


def _bound_user(claims: dict) -> uuid.UUID | None:
    return _bound_uuid(claims, "user_id")


def _token_of(context):
    """The AccessToken behind an AuthContext (or None)."""
    return getattr(context, "token", context)


def _read_scope(context) -> bool:
    token = _token_of(context)
    return bool(token is not None and READ_SCOPE in (token.scopes or []))


def _propose_scope_sync(context) -> bool:
    token = _token_of(context)
    return bool(token is not None and PROPOSE_SCOPE in (token.scopes or []))


def _bound_read_scope(context) -> bool:
    """Read scope AND a token bound to a user — the user-data resources."""
    token = _token_of(context)
    return _read_scope(context) and bool(_bound_user(dict(token.claims or {})))


async def _propose_scope(context) -> bool:
    """Propose scope AND the admin proposal switch on."""
    if not _propose_scope_sync(context):
        return False
    from app.services.admin import mcp_tokens

    async with _session() as db:
        return await mcp_tokens.propose_enabled(db)


def token_verifier():
    """FastMCP token verifier over product-owned client bindings.

    The verifier is path-aware: only the two local MCP mount roots are
    accepted (never the exact session descriptor or OAuth/remote paths),
    and legacy migrated grants are accepted only at those local roots while
    ``MCP_REMOTE_ENABLED=false``.
    """
    from fastmcp.server.auth import TokenVerifier

    class InstanceTokenVerifier(TokenVerifier):
        async def verify_for_path(self, token: str, path: str):
            from fastmcp.server.auth.providers.jwt import AccessToken
            from sqlalchemy.exc import SQLAlchemyError

            if not path or not mcp_bindings._is_local_mcp_path(path):
                return None
            try:
                async with _session() as db:
                    resolved = await mcp_bindings.resolve_token(db, token, path=path)
                    if resolved is None:
                        return None
                    await db.commit()
                    binding = resolved.binding
                    grant = resolved.grant
                    claims = {
                        "token_id": str(grant.id),
                        "grant_id": str(grant.id),
                        "binding_id": str(binding.id),
                        "user_id": str(resolved.user_id) if resolved.user_id else None,
                        "profile_id": str(resolved.profile_id) if resolved.profile_id else None,
                        "label": binding.label,
                        "legacy_local_only": bool(resolved.legacy_local_only),
                    }
                    scopes = list(resolved.scopes)
            except (mcp_bindings.McpStoreUnavailable, SQLAlchemyError):
                return None
            return AccessToken(
                token=token,
                client_id=f"mcp:{binding.id}",
                scopes=scopes,
                claims=claims,
            )

        @staticmethod
        def _current_path() -> str:
            value = _REQUEST_PATH.get()
            if value is not None:
                return value
            try:
                from fastmcp.server.dependencies import get_http_request

                return _scope_path(get_http_request().scope)
            except Exception:
                return ""

        async def verify_token(self, token: str):
            return await self.verify_for_path(token, self._current_path())

    return InstanceTokenVerifier()


async def _audit_call(
    db,
    *,
    user_id: uuid.UUID | None,
    binding_id: uuid.UUID | None,
    profile_id: uuid.UUID | None,
    token_label: str,
    request_id: str,
    tool_key: str,
    args: dict,
    ok: bool,
    error: str,
    duration_ms: float,
) -> None:
    """One redacted ``mcp_tool_call`` audit row."""
    await mcp_audit.record_tool_call(
        db,
        user_id=user_id,
        binding_id=binding_id,
        profile_id=profile_id,
        token_label=token_label,
        request_id=request_id,
        tool_key=tool_key,
        args=args,
        ok=ok,
        error=error,
        duration_ms=duration_ms,
    )


def _dynamic_handler(tool):
    """An async handler whose signature mirrors the tool's pydantic
    input model, so FastMCP derives a flat JSON Schema for MCP clients."""

    async def handler(**kwargs):
        from app.ai.tools import run_tool
        from app.core.profile_context import (
            reset_active_profile,
            reset_active_user,
            set_active_profile,
            set_active_user,
        )

        claims = _claims()
        user_id = _bound_user(claims)
        profile_id = _bound_uuid(claims, "profile_id")
        binding_id = _bound_uuid(claims, "binding_id")
        label = str(claims.get("label") or "")
        request_id = str(uuid.uuid4())
        if not is_allowed_tool(tool.key):
            raise ValueError("Tool is not exposed over MCP")
        if tool.requires_user and user_id is None:
            raise ValueError(
                "This tool requires a token bound to a user; connect a client "
                "from Settings → Tools → Connected clients."
            )
        started = time.monotonic()
        user_token = set_active_user(str(user_id) if user_id else None)
        profile_token = set_active_profile(str(profile_id) if profile_id else None)
        try:
            async with _session() as db:
                try:
                    result = await run_tool(
                        db,
                        tool.key,
                        user_id,
                        args=dict(kwargs),
                        source="mcp",
                        origin={
                            "channel": "mcp",
                            "token_id": claims.get("token_id"),
                            "grant_id": claims.get("grant_id"),
                            "binding_id": claims.get("binding_id"),
                            "profile_id": claims.get("profile_id"),
                            "token_label": label,
                            "request_id": request_id,
                            "tool": tool.key,
                        },
                    )
                    payload = json.loads(json.dumps(result, default=str))
                except Exception as exc:
                    await _audit_call(
                        db,
                        user_id=user_id,
                        binding_id=binding_id,
                        profile_id=profile_id,
                        token_label=label,
                        request_id=request_id,
                        tool_key=tool.key,
                        args=kwargs,
                        ok=False,
                        error=f"{type(exc).__name__}: {exc}"[:1000],
                        duration_ms=(time.monotonic() - started) * 1000,
                    )
                    raise
                await _audit_call(
                    db,
                    user_id=user_id,
                    binding_id=binding_id,
                    profile_id=profile_id,
                    token_label=label,
                    request_id=request_id,
                    tool_key=tool.key,
                    args=kwargs,
                    ok=True,
                    error="",
                    duration_ms=(time.monotonic() - started) * 1000,
                )
                return payload
        finally:
            reset_active_profile(profile_token)
            reset_active_user(user_token)

    parameters = []
    annotations: dict[str, Any] = {}
    for name, field_info in tool.input_model.model_fields.items():
        annotations[name] = field_info.annotation
        if field_info.is_required():
            default = ...
        elif field_info.default_factory is not None:
            default = field_info.default_factory()
        else:
            default = field_info.default
        parameters.append(
            inspect.Parameter(
                name,
                inspect.Parameter.KEYWORD_ONLY,
                annotation=field_info.annotation,
                default=default,
            )
        )
    handler.__signature__ = inspect.Signature(parameters)
    handler.__annotations__ = annotations
    handler.__doc__ = tool.description
    return handler


def _registry_tool(key: str):
    from app.ai.tools import get_tool

    try:
        return get_tool(key)
    except Exception:
        return None


async def _resource_payload(tool_key: str, args: dict | None = None) -> str:
    """Run one read tool for the binding user/profile and serialize it."""
    from app.ai.tools import run_tool
    from app.core.profile_context import (
        reset_active_profile,
        reset_active_user,
        set_active_profile,
        set_active_user,
    )

    if not is_allowed_tool(tool_key):
        raise ValueError("Resource tool is not allowlisted")
    claims = _claims()
    user_id = _bound_user(claims)
    profile_id = _bound_uuid(claims, "profile_id")
    if user_id is None:
        raise ValueError("This resource requires a token bound to a user")
    user_token = set_active_user(str(user_id) if user_id else None)
    profile_token = set_active_profile(str(profile_id) if profile_id else None)
    try:
        async with _session() as db:
            result = await run_tool(
                db,
                tool_key,
                user_id,
                args=args or {},
                source="mcp",
                origin={
                    "channel": "mcp",
                    "token_id": claims.get("token_id"),
                    "binding_id": claims.get("binding_id"),
                    "profile_id": claims.get("profile_id"),
                    "tool": tool_key,
                },
            )
    finally:
        reset_active_profile(profile_token)
        reset_active_user(user_token)
    return json.dumps(result, indent=2, default=str)


def build_mcp_server():
    """The FastMCP server: allowlisted tools + resources + prompts."""
    from fastmcp import FastMCP

    mcp = FastMCP(
        "career-assistant",
        instructions=(
            "Career Assistant exposes the user's own career data. Only the "
            "explicitly allowlisted read tools are available, plus the "
            "proposal-only profile_update capability when the binding holds "
            "career.propose: every change is an approval card, never a direct "
            "mutation. Resources: career://profile, career://applications, "
            "career://saved-searches, career://cv/{id}. Prompts package the "
            "common flows."
        ),
        auth=token_verifier(),
    )

    for key in all_tools_in_order():
        tool = _registry_tool(key)
        if tool is None or tool.kind != "tool":
            continue
        scope = tool_scope(key)
        if scope is None:
            continue
        from fastmcp.tools import Tool

        mcp.add_tool(
            Tool.from_function(
                _dynamic_handler(tool),
                name=tool.key,
                description=tool.description,
                auth=_read_scope if scope == READ_SCOPE else _propose_scope,
            )
        )

    @mcp.resource(
        "career://profile",
        name="Profile digest",
        description="Privacy-minimized profile overview (name, languages, counts).",
        mime_type="application/json",
        auth=_bound_read_scope,
    )
    async def profile_resource() -> str:
        return await _resource_payload("my_profile_digest")

    @mcp.resource(
        "career://applications",
        name="Application pipeline",
        description="The token owner's application rows with stages and dates.",
        mime_type="application/json",
        auth=_bound_read_scope,
    )
    async def applications_resource() -> str:
        return await _resource_payload("my_applications")

    @mcp.resource(
        "career://saved-searches",
        name="Saved searches",
        description="Saved searches (query, filters) with their ids.",
        mime_type="application/json",
        auth=_bound_read_scope,
    )
    async def saved_searches_resource() -> str:
        return await _resource_payload("my_saved_searches")

    @mcp.resource(
        "career://cv/{cv_id}",
        name="CV items",
        description="One owned CV's item ids and bullets (public-safe fields only).",
        mime_type="application/json",
        auth=_bound_read_scope,
    )
    async def cv_resource(cv_id: str) -> str:
        return await _resource_payload("read_cv_items", {"cv_id": cv_id})

    @mcp.prompt(
        name="tailor_cv_to_posting",
        description="Plan a CV tailored to one posting (references only).",
        auth=_read_scope,
    )
    def tailor_cv_to_posting(cv_id: str, posting_ref: str) -> str:
        return (
            f"Read career://cv/{cv_id} and the posting by its ref "
            f"({posting_ref}) with get_posting, then my_fit_breakdown for the "
            "posting. Compare the posting's requirements with the CV's "
            "bullets and propose concrete bullet/template changes only "
            "through profile_update, which always creates an approval card. "
            "Never invent experience or metrics."
        )

    @mcp.prompt(
        name="prepare_interview_plan",
        description="Build an interview plan for one application (references only).",
        auth=_read_scope,
    )
    def prepare_interview_plan(application_id: str) -> str:
        return (
            f"Read my_application_timeline for application {application_id} to "
            "learn its stage and history, then my_deadlines. Ask which "
            "interview format is expected if it is not in the timeline. Base "
            "the plan on that application's posting (get_posting) and the "
            "candidate's own evidence — do not invent employers, dates or "
            "questions attributed to the company."
        )

    @mcp.prompt(
        name="summarize_my_fit",
        description="Explain one fit score from its dimensions (references only).",
        auth=_read_scope,
    )
    def summarize_my_fit(target: str) -> str:
        return (
            f"Call my_fit_breakdown with target {target} and narrate ONLY the "
            "returned dimensions and gate reasons (0-10, higher is better). "
            "If the result is an estimate (the posting is not deep-extracted) "
            "say so. Do not re-score or invent numbers."
        )

    return mcp


def all_tools_in_order() -> tuple[str, ...]:
    from app.services.mcp.tool_allowlist import MCP_TOOL_ALLOWLIST

    return MCP_TOOL_ALLOWLIST


def _mcp_rate_limit_middleware(asgi_app):
    """Per-client-host rate limiting around the MCP ASGI app."""

    async def middleware(scope, receive, send):
        if scope.get("type") != "http":
            await asgi_app(scope, receive, send)
            return
        path_token = _REQUEST_PATH.set(_scope_path(scope))
        try:
            client = scope.get("client") or ("unknown", 0)
            retry_after = await RATE_LIMIT_POLICY.hit(
                f"mcp:{client[0]}", limit=settings.ratelimit_mcp
            )
            if retry_after is not None:
                body = json.dumps({"detail": f"rate limited; retry in {retry_after}s"}).encode()
                await send(
                    {
                        "type": "http.response.start",
                        "status": 429,
                        "headers": [
                            (b"content-type", b"application/json"),
                            (b"retry-after", str(retry_after).encode()),
                            (b"content-length", str(len(body)).encode()),
                        ],
                    }
                )
                await send({"type": "http.response.body", "body": body})
                return
            await asgi_app(scope, receive, send)
        finally:
            _REQUEST_PATH.reset(path_token)

    return middleware


def build_mcp_asgi_app():
    """The rate-limited ASGI app mounted at canonical and alias paths.

    The inner FastMCP HTTP app serves at its root because Starlette's
    ``mount`` strips the mount prefix before dispatch; its ``lifespan``
    is re-attached to the wrapper so the parent app can compose it (the
    StreamableHTTP session manager's task group lives there). The mount
    lifespan runs the mandatory ``ensure_epoch_ready`` gate first.
    """
    inner = build_mcp_server().http_app(path="/")
    wrapped = _mcp_rate_limit_middleware(inner)

    @asynccontextmanager
    async def _lifespan(app):
        await mcp_bindings.boot_epoch_gate()
        async with inner.lifespan(app):
            yield

    wrapped.lifespan = _lifespan
    return wrapped


def _default_limits() -> tuple[tuple[str, int, int], ...]:
    return (("mcp", 120, 60),)
