"""Career MCP client bindings: tokens, grants, epoch, restore and pairing.

Tokens are opaque 32-byte secrets stored only as SHA-256 digests. The
closed scope vocabulary is ``career.read`` and ``career.propose``; the
legacy ``read``/``write`` pair folds into them in migration 0033. Profiles
are server-derived from the binding/user, never request-selected.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import secrets
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from nx_auth.route_classes import normalize_path
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import NotFoundError, ValidationError
from app.models.mcp_binding_model import (
    McpClientBinding,
    McpClientGrant,
    McpEpochState,
    McpReplayClaim,
    McpRevocation,
    McpRevocationMeta,
    McpRevokedEpoch,
)

CAREER_READ_SCOPE = "career.read"
CAREER_PROPOSE_SCOPE = "career.propose"
CAREER_SCOPES = (CAREER_READ_SCOPE, CAREER_PROPOSE_SCOPE)
LEGACY_SCOPE_MAP = {"read": CAREER_READ_SCOPE, "write": CAREER_PROPOSE_SCOPE}
SCOPE_LEGACY_MAP = {CAREER_READ_SCOPE: "read", CAREER_PROPOSE_SCOPE: "write"}
TOKEN_BYTES = 32
PAIR_CODE_BYTES = 32
PAIR_CODE_TTL_SECONDS = 300
LOCAL_MCP_PATHS = ("/api/v1/mcp-server", "/mcp")
BOOT_STATE_FILENAME = "mcp_epoch_boot.json"
RESTORE_MARKER_FILENAME = "mcp_restore_marker"
_TRUTHY = frozenset({"1", "true", "yes", "on"})

_SESSION_FACTORY: Any | None = None


def set_session_factory(factory: Any | None) -> None:
    """Test/DI seam for the async session used by boot/store operations."""
    global _SESSION_FACTORY
    _SESSION_FACTORY = factory


def _session_factory() -> Any:
    if _SESSION_FACTORY is not None:
        return _SESSION_FACTORY
    from app.core.database import AsyncSessionLocal

    return AsyncSessionLocal


class McpEpochNotReady(RuntimeError):
    """Epoch store missing/uninitialized/mismatched — fail closed."""


class McpStoreUnavailable(RuntimeError):
    """Binding/epoch/revocation store unavailable — fail closed."""


@dataclass(frozen=True)
class EpochReady:
    epoch: int
    bumped: bool = False
    initialized: bool = False
    restore_marker: str | None = None


@dataclass(frozen=True)
class ResolvedToken:
    binding: McpClientBinding
    grant: McpClientGrant
    user_id: uuid.UUID | None
    profile_id: uuid.UUID | None
    scopes: tuple[str, ...]
    legacy_local_only: bool


@dataclass
class _PairCode:
    user_id: uuid.UUID | None
    profile_id: uuid.UUID | None
    scopes: tuple[str, ...]
    label: str
    expires_at: float
    binding_expires_at: datetime | None = None


_PAIR_CODES: dict[str, _PairCode] = {}
_PAIR_LOCK = threading.Lock()


def _utcnow(now: datetime | None = None) -> datetime:
    return now if now is not None else datetime.now(UTC)


def remote_enabled() -> bool:
    """Read the default-off remote MCP switch (never enabled by H0)."""
    raw = os.environ.get("MCP_REMOTE_ENABLED")
    if raw is None:
        raw = os.environ.get("CAREER_MCP_REMOTE_ENABLED")
    if raw is None:
        return bool(getattr(settings, "mcp_remote_enabled", False))
    return str(raw).strip().lower() in _TRUTHY


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_secret() -> str:
    return secrets.token_urlsafe(TOKEN_BYTES)


def normalize_scopes(scopes: list[str] | tuple[str, ...] | None) -> list[str]:
    """Closed career scope set; read is always present."""
    values = {str(scope) for scope in (scopes or [])}
    if values - set(CAREER_SCOPES):
        raise ValidationError("Unknown MCP scope")
    normalized = [CAREER_READ_SCOPE]
    if CAREER_PROPOSE_SCOPE in values:
        normalized.append(CAREER_PROPOSE_SCOPE)
    return normalized


def scopes_from_legacy(scopes: list[str] | tuple[str, ...] | None) -> list[str]:
    mapped: list[str] = []
    for scope in scopes or ["read"]:
        target = LEGACY_SCOPE_MAP.get(str(scope), str(scope))
        if target in CAREER_SCOPES and target not in mapped:
            mapped.append(target)
    if CAREER_READ_SCOPE not in mapped:
        mapped.insert(0, CAREER_READ_SCOPE)
    return mapped


def scopes_to_legacy(scopes: list[str] | tuple[str, ...] | None) -> list[str]:
    mapped: list[str] = []
    for scope in scopes or [CAREER_READ_SCOPE]:
        target = SCOPE_LEGACY_MAP.get(str(scope), str(scope))
        if target in ("read", "write") and target not in mapped:
            mapped.append(target)
    if "read" not in mapped:
        mapped.insert(0, "read")
    return mapped


# --------------------------------------------------------------------- epoch

# ------------------------------------------------------------------ boot state


def _data_dir() -> Path:
    return Path(str(settings.data_dir))


def _boot_state_path() -> Path:
    return _data_dir() / BOOT_STATE_FILENAME


def _restore_marker_path() -> Path:
    return _data_dir() / RESTORE_MARKER_FILENAME


def write_restore_marker(data_dir: Path | None = None, label: str | None = None) -> str:
    """Persist a restore marker outside the backed-up database.

    ``backups.restore_backup`` calls this after a successful database swap so
    the next boot cannot mistake the restored (older) epoch/revocation state
    for a normal restart. The marker file is never included in archives.
    """
    directory = Path(data_dir) if data_dir is not None else _data_dir()
    token = (
        f"restore:{label}:{secrets.token_hex(12)}" if label else f"restore:{secrets.token_hex(16)}"
    )
    marker = token[:128]
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / RESTORE_MARKER_FILENAME
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(marker, encoding="utf-8")
    with contextlib.suppress(OSError):
        os.chmod(temporary, 0o600)
    os.replace(temporary, path)
    return marker


def _collect_restore_markers() -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    for name in ("CAREER_MCP_RESTORE_MARKER", "MCP_RESTORE_MARKER"):
        raw = os.environ.get(name)
        if raw and raw.strip():
            entries.append((name, raw.strip()))
    path = _restore_marker_path()
    try:
        text = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        text = ""
    except OSError as error:
        raise McpStoreUnavailable("restore marker unreadable") from error
    if text:
        entries.append((str(path), text))
    return entries


def _resolve_restore_marker() -> str | None:
    entries = _collect_restore_markers()
    if not entries:
        return None
    if len({value for _, value in entries}) > 1:
        raise McpStoreUnavailable("conflicting MCP restore markers")
    return entries[0][1][:128]


def _resolve_expected_epoch_override() -> int | None:
    values: list[tuple[str, int]] = []
    for name in ("CAREER_MCP_EXPECTED_EPOCH", "MCP_EXPECTED_EPOCH"):
        raw = os.environ.get(name)
        if raw is None or not raw.strip():
            continue
        try:
            value = int(raw.strip())
        except ValueError as error:
            raise McpStoreUnavailable("invalid expected MCP epoch") from error
        if value < 1:
            raise McpStoreUnavailable("invalid expected MCP epoch")
        values.append((name, value))
    if not values:
        return None
    if len({value for _, value in values}) > 1:
        raise McpStoreUnavailable("conflicting MCP expected epochs")
    return values[0][1]


def _read_boot_state() -> tuple[int | None, str | None]:
    path = _boot_state_path()
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None, None
    except OSError as error:
        raise McpStoreUnavailable("mcp boot state unreadable") from error
    try:
        data = json.loads(raw)
    except ValueError as error:
        raise McpStoreUnavailable("mcp boot state malformed") from error
    if not isinstance(data, dict):
        raise McpStoreUnavailable("mcp boot state malformed")
    epoch = data.get("epoch")
    marker = data.get("restore_marker")
    if not isinstance(epoch, int) or isinstance(epoch, bool) or epoch < 1:
        raise McpStoreUnavailable("mcp boot state malformed")
    if not isinstance(marker, str) or not marker:
        raise McpStoreUnavailable("mcp boot state malformed")
    return epoch, marker


def _write_boot_state(epoch: int, restore_marker: str) -> None:
    path = _boot_state_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text(
            json.dumps(
                {"epoch": int(epoch), "restore_marker": restore_marker},
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        with contextlib.suppress(OSError):
            os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except OSError as error:
        raise McpStoreUnavailable("mcp boot state unwritable") from error


async def boot_epoch_gate(*, now: datetime | None = None) -> EpochReady:
    """Production boot gate: fail closed unless the epoch store is ready.

    Reads the persisted boot epoch/marker continuity file and any explicit
    deployment restore marker (env or the local backup-restore marker file).
    A restored backup or mismatched epoch marks old bindings/grants/replay
    claims revoked and bumps the epoch before any MCP route serves.
    """
    stored_epoch, stored_marker = _read_boot_state()
    explicit_marker = _resolve_restore_marker()
    env_expected = _resolve_expected_epoch_override()
    if env_expected is not None and stored_epoch is not None and env_expected != stored_epoch:
        raise McpStoreUnavailable("conflicting MCP expected epochs")
    expected_epoch = env_expected if env_expected is not None else stored_epoch
    restore_marker = explicit_marker or stored_marker
    ready = await ensure_epoch_ready(
        restore_marker=restore_marker,
        expected_epoch=expected_epoch,
        initialize_if_missing=False,
        now=now,
    )
    marker = ready.restore_marker or restore_marker or "boot:1"
    _write_boot_state(ready.epoch, marker)
    return ready


async def _epoch_row(db: AsyncSession) -> McpEpochState | None:
    return await db.get(McpEpochState, 1)


async def _ensure_meta(db: AsyncSession, now: datetime) -> McpRevocationMeta:
    meta = await db.get(McpRevocationMeta, 1)
    if meta is None:
        meta = McpRevocationMeta(
            id=1,
            all_revoked=False,
            revoked_before_epoch=None,
            created_at=now,
            updated_at=now,
        )
        db.add(meta)
        await db.flush()
    return meta


async def _initialize_epoch(db: AsyncSession, now: datetime, restore_marker: str | None) -> int:
    row = await _epoch_row(db)
    if row is None:
        row = McpEpochState(
            id=1,
            epoch=1,
            initialized=True,
            restore_marker=restore_marker or "boot:1",
            created_at=now,
            updated_at=now,
        )
        db.add(row)
    else:
        row.epoch = max(int(row.epoch or 0), 1)
        row.initialized = True
        row.restore_marker = restore_marker or row.restore_marker or "boot:1"
        row.updated_at = now
    meta = await _ensure_meta(db, now)
    meta.revoked_before_epoch = max(int(meta.revoked_before_epoch or 0), row.epoch)
    meta.updated_at = now
    await db.flush()
    return int(row.epoch)


async def _bump_epoch_and_revoke(db: AsyncSession, reason: str, now: datetime) -> int:
    row = await _epoch_row(db)
    if row is None or not row.initialized:
        raise McpEpochNotReady("epoch store uninitialized")
    old_epoch = int(row.epoch)
    new_epoch = old_epoch + 1
    row.epoch = new_epoch
    row.updated_at = now
    revoked_epoch = await db.get(McpRevokedEpoch, old_epoch)
    if revoked_epoch is None:
        db.add(McpRevokedEpoch(epoch=old_epoch, revoked_at=now, created_at=now, updated_at=now))
    else:
        revoked_epoch.revoked_at = now
        revoked_epoch.updated_at = now
    meta = await _ensure_meta(db, now)
    meta.revoked_before_epoch = max(int(meta.revoked_before_epoch or 0), new_epoch)
    meta.updated_at = now
    await db.execute(
        update(McpClientBinding)
        .where(McpClientBinding.revoked_at.is_(None))
        .values(revoked_at=now, revocation_reason=reason, updated_at=now)
    )
    await db.execute(
        update(McpClientGrant)
        .where(McpClientGrant.revoked_at.is_(None))
        .values(revoked_at=now, updated_at=now)
    )
    await db.execute(delete(McpReplayClaim))
    await db.flush()
    return new_epoch


async def ensure_epoch_ready(
    *,
    restore_marker: str | None = None,
    expected_epoch: int | None = None,
    initialize_if_missing: bool = False,
    session: AsyncSession | None = None,
    now: datetime | None = None,
) -> EpochReady:
    """Mandatory boot/serve hook before any MCP route serves.

    Fails closed when the store is unavailable or uninitialized unless an
    explicit fresh-install initialization is requested. A restore marker or
    expected-epoch mismatch increments the epoch and revokes old bindings,
    replay claims and epochs before returning.
    """
    moment = _utcnow(now)
    if session is not None:
        return await _ensure_epoch_with(
            db_session=session,
            moment=moment,
            restore_marker=restore_marker,
            expected_epoch=expected_epoch,
            initialize_if_missing=initialize_if_missing,
        )
    try:
        async with _session_factory()() as db:
            ready = await _ensure_epoch_with(
                db_session=db,
                moment=moment,
                restore_marker=restore_marker,
                expected_epoch=expected_epoch,
                initialize_if_missing=initialize_if_missing,
            )
            return ready
    except (McpEpochNotReady, McpStoreUnavailable):
        raise
    except SQLAlchemyError as error:
        raise McpStoreUnavailable(f"mcp epoch store unavailable: {error}") from error


async def _ensure_epoch_with(
    *,
    db_session: AsyncSession,
    moment: datetime,
    restore_marker: str | None,
    expected_epoch: int | None,
    initialize_if_missing: bool,
) -> EpochReady:
    try:
        row = await _epoch_row(db_session)
        if row is None or not row.initialized:
            if not initialize_if_missing:
                raise McpEpochNotReady("epoch store uninitialized")
            epoch = await _initialize_epoch(db_session, moment, restore_marker)
            await db_session.commit()
            return EpochReady(
                epoch=epoch,
                initialized=True,
                restore_marker=restore_marker or "boot:1",
            )
        bumped = False
        if expected_epoch is not None and int(row.epoch) != expected_epoch:
            await _bump_epoch_and_revoke(db_session, "epoch_mismatch", moment)
            row = await _epoch_row(db_session)
            assert row is not None
            bumped = True
        if restore_marker is not None and row.restore_marker != restore_marker:
            await _bump_epoch_and_revoke(db_session, "restore_mismatch", moment)
            row = await _epoch_row(db_session)
            assert row is not None
            row.restore_marker = restore_marker
            row.updated_at = moment
            bumped = True
        meta = await _ensure_meta(db_session, moment)
        await db_session.flush()
        _ = meta
        epoch = int(row.epoch)
        marker = row.restore_marker
        await db_session.commit()
        return EpochReady(epoch=epoch, bumped=bumped, restore_marker=marker)
    except (McpEpochNotReady, McpStoreUnavailable):
        raise
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise McpStoreUnavailable(f"mcp epoch store unavailable: {error}") from error


# ----------------------------------------------------------- token lifecycle


def _public_binding_dict(binding: McpClientBinding, grant: McpClientGrant) -> dict[str, Any]:
    last_used = grant.last_used_at or binding.last_used_at
    revoked = binding.revoked_at or grant.revoked_at
    return {
        "id": str(binding.id),
        "binding_kind": binding.binding_kind,
        "owner_kind": binding.owner_kind,
        "user_id": str(binding.user_id) if binding.user_id else None,
        "profile_id": str(binding.profile_id) if binding.profile_id else None,
        "label": binding.label,
        "scopes": list(grant.scopes or []),
        "allowlist": dict(grant.allowlist or {"course_ids": [], "node_ids": []}),
        "legacy_local_only": bool(binding.legacy_local_only or grant.legacy_local_only),
        "legacy_migrated_at": (
            binding.legacy_migrated_at.isoformat() if binding.legacy_migrated_at else None
        ),
        "expiry_warning": bool(binding.legacy_local_only or grant.legacy_local_only),
        "migration_notice": (
            "Legacy local-only token — rotate it to clear the migration warning."
            if (binding.legacy_local_only or grant.legacy_local_only)
            else None
        ),
        "expires_at": grant.expires_at.isoformat() if grant.expires_at else None,
        "epoch": int(grant.epoch or binding.epoch or 1),
        "created_at": binding.created_at.isoformat() if binding.created_at else None,
        "last_used_at": last_used.isoformat() if last_used else None,
        "rotated_at": binding.rotated_at.isoformat() if binding.rotated_at else None,
        "rotated_from_id": str(binding.rotated_from_id) if binding.rotated_from_id else None,
        "revoked_at": revoked.isoformat() if revoked else None,
        "active": binding.revoked_at is None and grant.revoked_at is None,
    }


def public_binding(binding: McpClientBinding, grant: McpClientGrant) -> dict[str, Any]:
    return _public_binding_dict(binding, grant)


def _profile_id(value: Any) -> uuid.UUID | None:
    if value is None:
        return None
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


async def create_binding(
    db: AsyncSession,
    *,
    user_id: uuid.UUID | None,
    profile_id: uuid.UUID | None = None,
    label: str = "",
    scopes: list[str] | tuple[str, ...] | None = None,
    allowlist: dict[str, Any] | None = None,
    expires_at: datetime | None = None,
    binding_kind: str = "local",
    legacy_local_only: bool = False,
    token_hash: str | None = None,
    plaintext: str | None = None,
    rotated_from_id: uuid.UUID | None = None,
    epoch: int | None = None,
    now: datetime | None = None,
) -> tuple[McpClientBinding, McpClientGrant, str]:
    """Create one binding + grant and return the one-time plaintext token."""
    moment = _utcnow(now)
    if token_hash is None:
        plaintext = plaintext or new_secret()
        token_hash = hash_token(plaintext)
    else:
        plaintext = plaintext or ""
    normalized = normalize_scopes(scopes)
    normalized_allowlist = {
        "course_ids": list((allowlist or {}).get("course_ids") or []),
        "node_ids": list((allowlist or {}).get("node_ids") or []),
    }
    resolved_profile_id = _profile_id(profile_id)
    if profile_id is not None and resolved_profile_id is None:
        raise ValidationError("Invalid profile reference")
    if resolved_profile_id is not None:
        from app.models.user_model import Profile

        profile = await db.get(Profile, resolved_profile_id)
        if profile is None or user_id is None or profile.user_id != user_id:
            raise ValidationError("Profile is not owned by this binding user")
    epoch_row = await _epoch_row(db)
    if epoch_row is None or not epoch_row.initialized:
        raise McpEpochNotReady("epoch store uninitialized")
    epoch = int(epoch_row.epoch) if epoch is None else int(epoch)
    binding = McpClientBinding(
        id=uuid.uuid4(),
        binding_kind=binding_kind,
        owner_kind="user" if user_id is not None else "instance",
        user_id=user_id,
        profile_id=resolved_profile_id,
        label=(label or "").strip()[:120],
        legacy_local_only=legacy_local_only,
        epoch=epoch,
        rotated_from_id=rotated_from_id,
        created_at=moment,
        updated_at=moment,
    )
    db.add(binding)
    await db.flush()
    grant = McpClientGrant(
        id=uuid.uuid4(),
        binding_id=binding.id,
        token_hash=token_hash,
        scopes=normalized,
        allowlist=normalized_allowlist,
        profile_id=binding.profile_id,
        legacy_local_only=legacy_local_only,
        expires_at=expires_at,
        epoch=epoch,
        created_at=moment,
        updated_at=moment,
    )
    db.add(grant)
    await db.flush()
    return binding, grant, plaintext


async def _binding_grant(
    db: AsyncSession, binding_id: uuid.UUID
) -> tuple[McpClientBinding, McpClientGrant] | None:
    binding = await db.get(McpClientBinding, binding_id)
    if binding is None:
        return None
    grant = (
        (
            await db.execute(
                select(McpClientGrant)
                .where(McpClientGrant.binding_id == binding_id)
                .order_by(McpClientGrant.created_at.desc(), McpClientGrant.id)
                .limit(1)
            )
        )
        .scalars()
        .first()
    )
    if grant is None:
        return None
    return binding, grant


async def _require_binding(
    db: AsyncSession, binding_id: uuid.UUID, user_id: uuid.UUID | None = None
) -> tuple[McpClientBinding, McpClientGrant]:
    found = await _binding_grant(db, binding_id)
    if found is None:
        raise NotFoundError("MCP client not found")
    binding, grant = found
    if user_id is not None and binding.user_id != user_id:
        raise NotFoundError("MCP client not found")
    return binding, grant


async def list_bindings(
    db: AsyncSession,
    *,
    user_id: uuid.UUID | None = None,
    include_revoked: bool = False,
) -> list[tuple[McpClientBinding, McpClientGrant]]:
    stmt = (
        select(McpClientBinding, McpClientGrant)
        .join(McpClientGrant, McpClientGrant.binding_id == McpClientBinding.id)
        .order_by(McpClientBinding.created_at.desc(), McpClientBinding.id)
    )
    if user_id is not None:
        stmt = stmt.where(McpClientBinding.user_id == user_id)
    if not include_revoked:
        stmt = stmt.where(
            McpClientBinding.revoked_at.is_(None), McpClientGrant.revoked_at.is_(None)
        )
    rows = (await db.execute(stmt)).all()
    return [(row[0], row[1]) for row in rows]


async def rotate_binding(
    db: AsyncSession,
    binding_id: uuid.UUID,
    *,
    user_id: uuid.UUID | None = None,
    actor: uuid.UUID | None = None,
    now: datetime | None = None,
) -> tuple[McpClientBinding, McpClientGrant, str]:
    del actor
    moment = _utcnow(now)
    binding, grant = await _require_binding(db, binding_id, user_id=user_id)
    if binding.revoked_at is not None or grant.revoked_at is not None:
        raise ValidationError("MCP client is already revoked")
    binding.rotated_at = moment
    binding.revoked_at = moment
    binding.revocation_reason = "rotated"
    binding.updated_at = moment
    grant.revoked_at = moment
    grant.updated_at = moment
    new_binding, new_grant, plaintext = await create_binding(
        db,
        user_id=binding.user_id,
        profile_id=binding.profile_id,
        label=binding.label,
        scopes=list(grant.scopes or []),
        allowlist=dict(grant.allowlist or {}),
        expires_at=grant.expires_at,
        binding_kind="local",
        legacy_local_only=False,
        rotated_from_id=binding.id,
        now=moment,
    )
    return new_binding, new_grant, plaintext


async def revoke_binding(
    db: AsyncSession,
    binding_id: uuid.UUID,
    *,
    user_id: uuid.UUID | None = None,
    reason: str = "revoked",
    actor: uuid.UUID | None = None,
    now: datetime | None = None,
) -> None:
    del actor
    moment = _utcnow(now)
    binding, grant = await _require_binding(db, binding_id, user_id=user_id)
    if binding.revoked_at is None:
        binding.revoked_at = moment
        binding.revocation_reason = reason
        binding.updated_at = moment
    if grant.revoked_at is None:
        grant.revoked_at = moment
        grant.updated_at = moment


async def resolve_token(
    db: AsyncSession,
    plaintext: str,
    *,
    path: str | None = None,
    touch: bool = True,
    now: datetime | None = None,
) -> ResolvedToken | None:
    """Resolve an opaque bearer token to an active binding + grant."""
    if not plaintext or len(plaintext) > 512:
        return None
    moment = _utcnow(now)
    row = (
        await db.execute(
            select(McpClientGrant, McpClientBinding)
            .join(McpClientBinding, McpClientGrant.binding_id == McpClientBinding.id)
            .where(McpClientGrant.token_hash == hash_token(plaintext))
        )
    ).first()
    if row is None:
        return None
    grant, binding = row[0], row[1]
    if grant.revoked_at is not None or binding.revoked_at is not None:
        return None
    if grant.expires_at is not None and grant.expires_at <= moment:
        return None
    legacy = bool(binding.legacy_local_only or grant.legacy_local_only)
    if legacy and remote_enabled():
        return None
    if legacy and path is not None and not _is_local_mcp_path(path):
        return None
    try:
        epoch_row = await _epoch_row(db)
    except SQLAlchemyError as error:
        raise McpStoreUnavailable(f"mcp epoch store unavailable: {error}") from error
    if epoch_row is None or not epoch_row.initialized:
        return None
    current = int(epoch_row.epoch)
    if int(binding.epoch or 0) != current or int(grant.epoch or 0) != current:
        return None
    revoked = (
        await db.execute(
            select(McpRevocation.id)
            .where(
                McpRevocation.kind == "binding",
                McpRevocation.identifier == str(binding.id),
            )
            .limit(1)
        )
    ).scalar()
    if revoked is not None:
        return None
    profile_id = binding.profile_id or grant.profile_id
    if touch:
        grant.last_used_at = moment
        binding.last_used_at = moment
        grant.updated_at = moment
        await db.flush()
    return ResolvedToken(
        binding=binding,
        grant=grant,
        user_id=binding.user_id,
        profile_id=profile_id,
        scopes=tuple(str(scope) for scope in (grant.scopes or [CAREER_READ_SCOPE])),
        legacy_local_only=legacy,
    )


def _is_local_mcp_path(path: str) -> bool:
    try:
        normalized = normalize_path((path or "").split("?", 1)[0])
    except Exception:
        return False
    return normalized in LOCAL_MCP_PATHS


def _resolve_token_sync(plaintext: str, path: str | None = None) -> bool:
    """Sync live-binding lookup for auth-kit's machine route middleware.

    Fails closed on any unknown/missing/revoked/expired/malformed credential
    or store outage. Only a positive live binding/grant resolution returns
    ``True``; the FastMCP async verifier repeats the same checks inside the
    mount.
    """
    from app.core.database import AuthSessionLocal

    token_hash = hash_token(plaintext)
    try:
        with AuthSessionLocal() as session:
            row = (
                session.execute(
                    select(McpClientGrant, McpClientBinding)
                    .join(McpClientBinding, McpClientGrant.binding_id == McpClientBinding.id)
                    .where(McpClientGrant.token_hash == token_hash)
                )
            ).first()
            if row is None:
                return False
            grant, binding = row[0], row[1]
            if grant.revoked_at is not None or binding.revoked_at is not None:
                return False
            now = datetime.now(UTC)
            if grant.expires_at is not None and grant.expires_at <= now:
                return False
            legacy = bool(binding.legacy_local_only or grant.legacy_local_only)
            if legacy and remote_enabled():
                return False
            if legacy and (path is None or not _is_local_mcp_path(path)):
                return False
            epoch_row = session.get(McpEpochState, 1)
            if epoch_row is None or not epoch_row.initialized:
                return False
            current = int(epoch_row.epoch)
            if int(binding.epoch or 0) != current or int(grant.epoch or 0) != current:
                return False
            revocation = session.execute(
                select(McpRevocation.id)
                .where(
                    McpRevocation.kind == "binding",
                    McpRevocation.identifier == str(binding.id),
                )
                .limit(1)
            ).scalar()
            return revocation is None
    except SQLAlchemyError:
        return False


def verify_machine_token(scope: Any, token: str | None = None) -> bool:
    """auth-kit ``machine_verifier`` seam for ``machine`` routes.

    Auth-kit calls ``verifier(scope, token)``. Cookie/session-JWT rejection
    already happened in RouteClassMiddleware. Only a positive live binding
    resolution at one of the two local MCP mount roots is accepted: legacy
    local-only tokens are denied when remote MCP is enabled or on any other
    path. Unknown/revoked/expired/malformed tokens fail closed.
    """
    if token is None:
        token = ""
    path = ""
    if isinstance(scope, dict):
        path = str(scope.get("path") or "")
    elif hasattr(scope, "get"):
        try:
            path = str(scope.get("path") or "")
        except Exception:
            path = ""
    if not isinstance(token, str) or not token.strip():
        return False
    if not path or not _is_local_mcp_path(path):
        return False
    if token.count(".") == 2:
        return False
    if remote_enabled():
        return False
    return _resolve_token_sync(token, path=path) is True


# ------------------------------------------------------------------- pairing


def issue_pairing_code(
    *,
    user_id: uuid.UUID,
    profile_id: uuid.UUID | None,
    scopes: list[str] | tuple[str, ...] | None = None,
    label: str = "",
    binding_expires_at: datetime | None = None,
) -> tuple[str, int]:
    code = secrets.token_urlsafe(PAIR_CODE_BYTES)
    normalized = normalize_scopes(scopes)
    record = _PairCode(
        user_id=user_id,
        profile_id=profile_id,
        scopes=tuple(normalized),
        label=(label or "").strip()[:120],
        expires_at=time.monotonic() + PAIR_CODE_TTL_SECONDS,
        binding_expires_at=binding_expires_at,
    )
    with _PAIR_LOCK:
        now = time.monotonic()
        for key in [key for key, value in _PAIR_CODES.items() if value.expires_at <= now]:
            _PAIR_CODES.pop(key, None)
        _PAIR_CODES[hash_token(code)] = record
    return code, PAIR_CODE_TTL_SECONDS


def redeem_pairing_code(code: str) -> _PairCode | None:
    if not code or not isinstance(code, str):
        return None
    key = hash_token(code)
    with _PAIR_LOCK:
        record = _PAIR_CODES.pop(key, None)
    if record is None or record.expires_at <= time.monotonic():
        return None
    return record


async def exchange_pairing_code(
    db: AsyncSession,
    code: str,
    *,
    label: str | None = None,
) -> tuple[McpClientBinding, McpClientGrant, str]:
    record = redeem_pairing_code(code)
    if record is None:
        raise ValidationError("Invalid or expired pairing code")
    return await create_binding(
        db,
        user_id=record.user_id,
        profile_id=record.profile_id,
        label=label or record.label,
        scopes=list(record.scopes),
        allowlist=None,
        expires_at=record.binding_expires_at,
        binding_kind="local",
    )


# ------------------------------------------- auth-kit-style sync store seams


class SqlMcpEpochStore:
    """Synchronous SQLAlchemy ``EpochStore`` adapter (auth-kit protocol)."""

    def __init__(self, session_factory: Any | None = None) -> None:
        if session_factory is None:
            from app.core.database import AuthSessionLocal

            session_factory = AuthSessionLocal
        self.session_factory = session_factory

    def _session(self) -> Session:
        return self.session_factory()

    def is_initialized(self) -> bool:
        try:
            with self._session() as db:
                row = db.get(McpEpochState, 1)
                return bool(row is not None and row.initialized)
        except SQLAlchemyError as error:
            raise McpStoreUnavailable(str(error)) from error

    def initialize(self, *, now: datetime | None = None) -> int:
        moment = _utcnow(now)
        try:
            with self._session() as db:
                row = db.get(McpEpochState, 1)
                if row is None:
                    row = McpEpochState(
                        id=1,
                        epoch=1,
                        initialized=True,
                        restore_marker="boot:1",
                        created_at=moment,
                        updated_at=moment,
                    )
                    db.add(row)
                    meta = db.get(McpRevocationMeta, 1)
                    if meta is None:
                        meta = McpRevocationMeta(
                            id=1,
                            all_revoked=False,
                            revoked_before_epoch=None,
                            created_at=moment,
                            updated_at=moment,
                        )
                        db.add(meta)
                elif not row.initialized:
                    row.epoch = max(int(row.epoch or 0), 1)
                    row.initialized = True
                    row.restore_marker = row.restore_marker or "boot:1"
                    row.updated_at = moment
                db.commit()
                return int(row.epoch)
        except SQLAlchemyError as error:
            raise McpStoreUnavailable(str(error)) from error

    def current_epoch(self) -> int:
        try:
            with self._session() as db:
                row = db.get(McpEpochState, 1)
                if row is None or not row.initialized:
                    raise McpEpochNotReady("epoch store uninitialized")
                return int(row.epoch)
        except McpEpochNotReady:
            raise
        except SQLAlchemyError as error:
            raise McpStoreUnavailable(str(error)) from error

    def bump_epoch(self, reason: str, *, now: datetime | None = None) -> int:
        moment = _utcnow(now)
        try:
            with self._session() as db:
                new_epoch = db.execute(
                    update(McpEpochState)
                    .where(McpEpochState.id == 1, McpEpochState.initialized.is_(True))
                    .values(epoch=McpEpochState.epoch + 1, updated_at=moment)
                    .returning(McpEpochState.epoch)
                ).scalar()
                if new_epoch is None:
                    raise McpEpochNotReady("epoch store uninitialized")
                new_epoch = int(new_epoch)
                old_epoch = new_epoch - 1
                revoked_epoch = db.get(McpRevokedEpoch, old_epoch)
                if revoked_epoch is None:
                    db.add(
                        McpRevokedEpoch(
                            epoch=old_epoch, revoked_at=moment, created_at=moment, updated_at=moment
                        )
                    )
                else:
                    revoked_epoch.revoked_at = moment
                    revoked_epoch.updated_at = moment
                meta = db.get(McpRevocationMeta, 1)
                if meta is None:
                    meta = McpRevocationMeta(
                        id=1,
                        all_revoked=False,
                        revoked_before_epoch=None,
                        created_at=moment,
                        updated_at=moment,
                    )
                    db.add(meta)
                meta.revoked_before_epoch = max(int(meta.revoked_before_epoch or 0), new_epoch)
                meta.updated_at = moment
                db.execute(
                    update(McpClientBinding)
                    .where(McpClientBinding.revoked_at.is_(None))
                    .values(
                        revoked_at=moment,
                        revocation_reason=reason or "epoch_bump",
                        updated_at=moment,
                    )
                )
                db.execute(
                    update(McpClientGrant)
                    .where(McpClientGrant.revoked_at.is_(None))
                    .values(revoked_at=moment, updated_at=moment)
                )
                db.execute(delete(McpReplayClaim))
                db.commit()
                return new_epoch
        except McpEpochNotReady:
            raise
        except SQLAlchemyError as error:
            raise McpStoreUnavailable(str(error)) from error

    def restore_marker(self) -> str | None:
        try:
            with self._session() as db:
                row = db.get(McpEpochState, 1)
                return row.restore_marker if row is not None else None
        except SQLAlchemyError as error:
            raise McpStoreUnavailable(str(error)) from error

    def set_restore_marker(self, marker: str) -> None:
        try:
            with self._session() as db:
                row = db.get(McpEpochState, 1)
                if row is not None:
                    row.restore_marker = marker
                    db.commit()
        except SQLAlchemyError as error:
            raise McpStoreUnavailable(str(error)) from error


class SqlMcpReplayStore:
    """Synchronous SQLAlchemy ``ReplayStore`` adapter."""

    def __init__(self, session_factory: Any | None = None) -> None:
        if session_factory is None:
            from app.core.database import AuthSessionLocal

            session_factory = AuthSessionLocal
        self.session_factory = session_factory

    def claim(
        self,
        binding_id: str,
        jti: str,
        *,
        expires_at: datetime,
        now: datetime,
    ) -> bool:
        with self.session_factory() as db:
            try:
                db.execute(delete(McpReplayClaim).where(McpReplayClaim.expires_at <= now))
                db.add(
                    McpReplayClaim(
                        binding_id=binding_id,
                        jti=jti,
                        expires_at=expires_at,
                        created_at=now,
                        updated_at=now,
                    )
                )
                db.commit()
                return True
            except IntegrityError as error:
                db.rollback()
                existing = db.get(McpReplayClaim, (binding_id, jti))
                if existing is not None:
                    return False
                raise McpStoreUnavailable(str(error)) from error
            except SQLAlchemyError as error:
                db.rollback()
                raise McpStoreUnavailable(str(error)) from error

    def is_claimed(self, binding_id: str, jti: str) -> bool:
        try:
            with self.session_factory() as db:
                return db.get(McpReplayClaim, (binding_id, jti)) is not None
        except SQLAlchemyError as error:
            raise McpStoreUnavailable(str(error)) from error

    def purge_expired(self, *, now: datetime) -> int:
        try:
            with self.session_factory() as db:
                result = db.execute(delete(McpReplayClaim).where(McpReplayClaim.expires_at <= now))
                db.commit()
                return int(getattr(result, "rowcount", 0) or 0)
        except SQLAlchemyError as error:
            raise McpStoreUnavailable(str(error)) from error


class SqlMcpRevocationStore:
    """Synchronous SQLAlchemy ``RevocationStore`` adapter."""

    def __init__(self, session_factory: Any | None = None) -> None:
        if session_factory is None:
            from app.core.database import AuthSessionLocal

            session_factory = AuthSessionLocal
        self.session_factory = session_factory

    def revoke(self, kind: str, identifier: str, *, epoch: int | None = None) -> None:
        with self.session_factory() as db:
            try:
                db.add(
                    McpRevocation(
                        kind=kind,
                        identifier=identifier,
                        epoch=epoch,
                        reason="revoked",
                        revoked_at=datetime.now(UTC),
                    )
                )
                db.commit()
            except IntegrityError:
                db.rollback()
                existing = db.execute(
                    select(McpRevocation.id)
                    .where(
                        McpRevocation.kind == kind,
                        McpRevocation.identifier == identifier,
                    )
                    .limit(1)
                ).scalar()
                if existing is None:
                    raise McpStoreUnavailable("revocation write conflicted") from None
            except SQLAlchemyError as error:
                db.rollback()
                raise McpStoreUnavailable(str(error)) from error

    def is_revoked(self, kind: str, identifier: str, *, epoch: int | None = None) -> bool:
        try:
            with self.session_factory() as db:
                found = db.execute(
                    select(McpRevocation.id)
                    .where(
                        McpRevocation.kind == kind,
                        McpRevocation.identifier == identifier,
                    )
                    .limit(1)
                ).scalar()
                if found is not None:
                    return True
                meta = db.get(McpRevocationMeta, 1)
                if meta is not None and meta.all_revoked:
                    return True
                if epoch is None:
                    return False
                if db.get(McpRevokedEpoch, epoch) is not None:
                    return True
                return bool(
                    meta is not None
                    and meta.revoked_before_epoch is not None
                    and epoch < meta.revoked_before_epoch
                )
        except SQLAlchemyError as error:
            raise McpStoreUnavailable(str(error)) from error

    def revoke_epoch(self, epoch: int) -> None:
        try:
            with self.session_factory() as db:
                if db.get(McpRevokedEpoch, epoch) is None:
                    db.add(McpRevokedEpoch(epoch=epoch, revoked_at=datetime.now(UTC)))
                db.commit()
        except SQLAlchemyError as error:
            raise McpStoreUnavailable(str(error)) from error

    def is_epoch_revoked(self, epoch: int) -> bool:
        try:
            with self.session_factory() as db:
                if db.get(McpRevokedEpoch, epoch) is not None:
                    return True
                meta = db.get(McpRevocationMeta, 1)
                if meta is None:
                    return False
                if meta.all_revoked:
                    return True
                return bool(
                    meta.revoked_before_epoch is not None and epoch < meta.revoked_before_epoch
                )
        except SQLAlchemyError as error:
            raise McpStoreUnavailable(str(error)) from error

    def revoke_all(self, reason: str = "restore", *, before_epoch: int | None = None) -> int:
        del reason
        try:
            with self.session_factory() as db:
                meta = db.get(McpRevocationMeta, 1)
                if meta is None:
                    meta = McpRevocationMeta(id=1, all_revoked=False)
                    db.add(meta)
                if before_epoch is None:
                    meta.all_revoked = True
                    db.commit()
                    return 1
                previous = int(meta.revoked_before_epoch or 0)
                meta.revoked_before_epoch = max(previous, before_epoch)
                db.commit()
                return max(meta.revoked_before_epoch - previous, 0)
        except SQLAlchemyError as error:
            raise McpStoreUnavailable(str(error)) from error
