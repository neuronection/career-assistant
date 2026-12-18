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
import re
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import AITaskType
from app.models.mcp_binding_model import McpAuditEvent
from app.models.posting_model import REF_ALPHABET

logger = logging.getLogger(__name__)

_UUID_KEYS = frozenset(
    {
        "application_id",
        "entity_id",
        "item_id",
        "cv_id",
        "posting_id",
        "template_id",
        "variant_id",
        "region_id",
        "goal_id",
        "search_id",
        "job_id",
        "binding_id",
        "profile_id",
        "profile_proposal_id",
        "run_id",
        "department_id",
        "university_id",
        "skill_id",
        "organization_id",
        "source_id",
    }
)
_REF_KEYS = frozenset(
    {
        "ref",
        "refs",
        "posting_ref",
        "posting_refs",
        "job_ref",
        "target",
    }
)
_ALLOWED_ENUMS: dict[str, frozenset[str]] = {
    "action": frozenset({"create", "update", "delete", "summarize", "translate", "regenerate"}),
    "kind": frozenset(
        {
            "experience_item",
            "education_item",
            "certification",
            "profile_achievement",
            "user_skill",
            "profile_section",
            "application",
            "admission",
            "posting",
            "catalog_job",
            "family",
            "job",
            "career",
            "skill",
        }
    ),
    "op": frozenset({"set_bullets", "set_template"}),
    "stage": frozenset(
        {"applied", "screening", "interview", "offer", "accepted", "rejected", "withdrawn"}
    ),
    "status": frozenset(
        {
            "draft",
            "active",
            "archived",
            "pending",
            "approved",
            "denied",
            "ok",
            "error",
            "applies",
            "wrong_language",
            "other_posting",
            "stale",
            "override_conflict",
            "orphaned",
            "not_pinned",
        }
    ),
    "section": frozenset({"basics", "academics", "work_preferences", "constraints"}),
    "scope": frozenset({"catalog", "rankings", "universities", "postings"}),
    "mode": frozenset({"all", "custom", "any", "static", "radar"}),
    "language": frozenset({"en", "de", "el", "es", "fr", "zh-Hans", "zh-hans"}),
    "source": frozenset(
        {"experience", "projects", "volunteer", "mcp", "chat", "manual", "auto", "seed", "system"}
    ),
    "source_key": frozenset({"experience", "projects", "volunteer"}),
    "source_keys": frozenset({"experience", "projects", "volunteer"}),
    "statuses": frozenset(
        {
            "draft",
            "active",
            "archived",
            "pending",
            "approved",
            "denied",
            "ok",
            "error",
        }
    ),
}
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
_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_REF_RE = re.compile(rf"^[{re.escape(REF_ALPHABET)}]{{8}}$")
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


def _strict_uuid(value: str) -> str | None:
    if not _UUID_RE.match(value):
        return None
    try:
        parsed = uuid.UUID(value)
    except ValueError:
        return None
    return str(parsed)


def _strict_ref(value: str) -> str | None:
    parsed_uuid = _strict_uuid(value)
    if parsed_uuid is not None:
        return parsed_uuid
    upper = value.strip().upper()
    if _REF_RE.match(upper):
        return upper
    return None


def _safe_uuid(value: Any) -> Any:
    if isinstance(value, str):
        parsed = _strict_uuid(value.strip())
        return parsed if parsed is not None else _digest_text(value)
    if isinstance(value, (list, tuple)):
        if len(value) > _MAX_SAFE_LIST:
            return _digest_any(value)
        safe: list[str] = []
        for item in value:
            if not isinstance(item, str):
                return _digest_any(value)
            parsed = _strict_uuid(item.strip())
            if parsed is None:
                return _digest_any(value)
            safe.append(parsed)
        return safe
    return _digest_any(value)


def _safe_ref(value: Any) -> Any:
    if isinstance(value, str):
        parsed = _strict_ref(value)
        return parsed if parsed is not None else _digest_text(value)
    if isinstance(value, (list, tuple)):
        if len(value) > _MAX_SAFE_LIST:
            return _digest_any(value)
        safe: list[str] = []
        for item in value:
            if not isinstance(item, str):
                return _digest_any(value)
            parsed = _strict_ref(item)
            if parsed is None:
                return _digest_any(value)
            safe.append(parsed)
        return safe
    return _digest_any(value)


def _safe_enum(value: Any, allowed: frozenset[str]) -> Any:
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        text = value.strip()
        return text if text in allowed else _digest_text(value)
    if isinstance(value, (list, tuple)):
        if len(value) > _MAX_SAFE_LIST:
            return _digest_any(value)
        safe: list[str] = []
        for item in value:
            if not isinstance(item, str) or item.strip() not in allowed:
                return _digest_any(value)
            safe.append(item.strip())
        return safe
    return _digest_any(value)


def redact_args(args: dict[str, Any] | None) -> dict[str, Any]:
    """Return a bounded, content-free representation of tool arguments.

    Only strict UUIDs, strict 8-char Crockford posting refs and closed enum
    values are persisted raw; every other string (including identifier-shaped
    free text such as ``target``) is stored as a length/SHA-256 digest.
    """
    if not isinstance(args, dict):
        return _digest_any(args)
    redacted: dict[str, Any] = {}
    for key, value in args.items():
        name = str(key)
        if name in _UUID_KEYS or name.endswith("_id") or name.endswith("_ids"):
            redacted[name] = _safe_uuid(value)
        elif name in _REF_KEYS or name.endswith("_ref") or name.endswith("_refs"):
            redacted[name] = _safe_ref(value)
        elif name in _ALLOWED_ENUMS:
            redacted[name] = _safe_enum(value, _ALLOWED_ENUMS[name])
        elif name in _SAFE_SCALAR_KEYS:
            if isinstance(value, (bool, int, float)) or value is None:
                redacted[name] = value
            elif isinstance(value, str) and name == "cursor":
                redacted[name] = _digest_text(value)
            else:
                redacted[name] = _digest_any(value)
        elif isinstance(value, (bool, int, float)) or value is None:
            redacted[name] = value
        else:
            redacted[name] = _digest_any(value)
    return redacted


_ERROR_TYPE_SUFFIXES = (
    "Error",
    "Exception",
    "Warning",
    "Exit",
    "Interrupt",
    "Iteration",
)
_ERROR_KIND_RE = re.compile(r"^[A-Z][A-Za-z0-9]{0,63}$")


def _safe_error_kind(kind: str) -> str | None:
    text = kind.strip()
    if not _ERROR_KIND_RE.fullmatch(text):
        return None
    if not text.endswith(_ERROR_TYPE_SUFFIXES):
        return None
    return text


def redact_error(error: str) -> str:
    """Redact an exception description (type name + digest, never content).

    Only a separator-delimited exception-like type name (CamelCase ending in
    a Python exception suffix) is kept. Anything else — including a
    colon-less string — is hashed in full so raw free text can never appear.
    """
    if not error:
        return ""
    kind, sep, detail = error.partition(":")
    safe_kind = _safe_error_kind(kind) if sep else None
    if safe_kind is not None:
        prefix = safe_kind
        payload = detail
    else:
        prefix = "Error"
        payload = error
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16] if payload else ""
    suffix = f" sha256:{digest}" if digest else ""
    return f"{prefix}{suffix} len:{len(error)}"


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
