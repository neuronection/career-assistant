"""Redacted MCP call auditing (plan 258 T3.2 / ADR-0085 clause 14).

Tool input arguments may carry free-text resume/profile content. Audit rows
(``ai_generations`` via the ``mcp_tool_call`` task and the product-local
``mcp_audit_events`` table) store only the tool key, safe ids/refs/counts,
allowlisted enum values and length/SHA-256 digests for free text — never
raw content or secrets.
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import AITaskType
from app.models.mcp_binding_model import McpAuditEvent

logger = logging.getLogger(__name__)

_SAFE_ID_KEYS = frozenset(
    {
        "application_id",
        "entity_id",
        "item_id",
        "cv_id",
        "posting_ref",
        "ref",
        "refs",
        "entity_ids",
        "item_ids",
        "source_key",
        "source_keys",
        "template_id",
        "variant_id",
        "variant_key",
        "region_id",
        "goal_id",
        "search_id",
        "target",
        "family_key",
        "job_ref",
        "scope",
    }
)
_SAFE_ENUM_KEYS = frozenset(
    {
        "action",
        "kind",
        "op",
        "stage",
        "status",
        "section",
        "language",
        "source",
        "statuses",
        "source_keys",
    }
)
_SAFE_SCALAR_KEYS = frozenset(
    {
        "limit",
        "n",
        "open_only",
        "stale",
        "cursor",
        "unpin",
        "include",
        "exclude",
    }
)
_ID_RE_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._:-")
_ENUM_RE_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._- ")
_MAX_SAFE_TEXT = 128
_MAX_SAFE_LIST = 32


def _digest_text(value: str) -> dict[str, Any]:
    return {
        "length": len(value),
        "sha256": hashlib.sha256(value.encode("utf-8")).hexdigest(),
    }


def _digest_any(value: Any) -> dict[str, Any]:
    try:
        canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    except (TypeError, ValueError):
        canonical = repr(value)
    return {
        "entries": len(value) if isinstance(value, (list, dict, tuple, set)) else 1,
        **_digest_text(canonical),
    }


def _safe_identifier(value: Any) -> Any:
    if isinstance(value, (int, float, bool)) and not isinstance(value, bool):
        return value
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, str):
        text = value.strip()
        if 0 < len(text) <= _MAX_SAFE_TEXT and set(text) <= _ID_RE_CHARS:
            return text
        return _digest_text(value)
    if isinstance(value, (list, tuple)):
        if len(value) > _MAX_SAFE_LIST:
            return _digest_any(value)
        safe: list[Any] = []
        for item in value:
            if isinstance(item, str):
                text = item.strip()
                if 0 < len(text) <= _MAX_SAFE_TEXT and set(text) <= _ID_RE_CHARS:
                    safe.append(text)
                    continue
            elif isinstance(item, (int, float)) and not isinstance(item, bool):
                safe.append(item)
                continue
            return _digest_any(value)
        return safe
    return _digest_any(value)


def _safe_enum(value: Any) -> Any:
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        text = value.strip()
        if 0 < len(text) <= _MAX_SAFE_TEXT and set(text) <= _ENUM_RE_CHARS:
            return text
        return _digest_text(value)
    if isinstance(value, (list, tuple)):
        if len(value) > _MAX_SAFE_LIST:
            return _digest_any(value)
        safe = []
        for item in value:
            if isinstance(item, str):
                text = item.strip()
                if 0 < len(text) <= _MAX_SAFE_TEXT and set(text) <= _ENUM_RE_CHARS:
                    safe.append(text)
                    continue
            return _digest_any(value)
        return safe
    return _digest_any(value)


def redact_args(args: dict[str, Any] | None) -> dict[str, Any]:
    """Return a bounded, content-free representation of tool arguments."""
    if not isinstance(args, dict):
        return _digest_any(args)
    redacted: dict[str, Any] = {}
    for key, value in args.items():
        name = str(key)
        if name in _SAFE_ID_KEYS or name.endswith("_id") or name.endswith("_ref"):
            redacted[name] = _safe_identifier(value)
        elif name in _SAFE_ENUM_KEYS:
            redacted[name] = _safe_enum(value)
        elif name in _SAFE_SCALAR_KEYS:
            if isinstance(value, (bool, int, float)) or value is None:
                redacted[name] = value
            elif isinstance(value, str) and name in ("cursor",):
                redacted[name] = _digest_text(value)
            else:
                redacted[name] = _digest_any(value)
        elif isinstance(value, (bool, int, float)) or value is None:
            redacted[name] = value
        else:
            redacted[name] = _digest_any(value)
    return redacted


def redact_error(error: str) -> str:
    """Redact an exception description (type name + digest, never content)."""
    if not error:
        return ""
    kind, sep, detail = error.partition(":")
    if not sep:
        kind, detail = error, ""
    digest = hashlib.sha256(detail.encode("utf-8")).hexdigest()[:16] if detail else ""
    suffix = f" sha256:{digest}" if digest else ""
    return f"{kind.strip()[:80]}{suffix} len:{len(error)}"


def _uuid_or_none(value: Any) -> uuid.UUID | None:
    if value is None:
        return None
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


async def record_tool_call(
    db: AsyncSession,
    *,
    user_id: uuid.UUID | None,
    binding_id: uuid.UUID | None,
    profile_id: uuid.UUID | None,
    token_label: str,
    request_id: str,
    tool_key: str,
    args: dict[str, Any],
    ok: bool,
    error: str,
    duration_ms: float,
) -> None:
    """Write one redacted MCP audit row to both audit ledgers."""
    from app.ai.gateway import _record

    safe_args = redact_args(args)
    safe_error = redact_error(error) if error else ""
    try:
        await _record(
            db,
            user_id,
            AITaskType.MCP_TOOL_CALL,
            "http",
            f"mcp-server:{token_label or 'unbound'}:{tool_key}",
            {
                "args": safe_args,
                "ok": ok,
                "request_id": request_id,
                "tool": tool_key,
                "binding_id": str(binding_id) if binding_id else None,
                "profile_id": str(profile_id) if profile_id else None,
            },
            None,
            None,
            duration_ms,
            "ok" if ok else "error",
            safe_error,
            model_name=token_label or "mcp",
            provider_type="mcp",
        )
        db.add(
            McpAuditEvent(
                binding_id=_uuid_or_none(binding_id),
                user_id=_uuid_or_none(user_id),
                profile_id=_uuid_or_none(profile_id),
                tool_key=tool_key,
                outcome="ok" if ok else "error",
                request_id=request_id,
                error=safe_error or None,
                args_redacted=safe_args,
                duration_ms=duration_ms,
            )
        )
        await db.commit()
    except Exception:
        logger.exception("mcp tool audit write failed")
