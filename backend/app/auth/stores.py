"""Career's adapters for the family auth-kit protocols (plan 16 P3a).

Career owns its identity models (`app/models/user_model.py`,
`app/models/identity_model.py`) so its single metadata/registry stays
self-contained — never import the kit's ORM classes (gotcha §5.11).

Adapter design: the `nx_auth` protocols are synchronous (auth-kit README
"Scope" — "async consumers hand in their own adapter implementing the
same protocol"), so these adapters run over a dedicated **sync**
sessionmaker on the same database (`app.core.database.AuthSessionLocal`)
— study's `app/auth/stores.py` pattern. FastAPI runs the kit's sync
handlers in the threadpool and the enforcement middleware reads through
them once per request; auth writes are short single-row transactions.

Profile provisioning (identity-auth §6) is wired: user creation creates
the Default profile in the same transaction (career's profile rows keep
their product JSON sections; `profiles` is family 1:N since P3b).
"""

from __future__ import annotations

import contextlib
import threading
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from nx_auth.audit import AuditEvent, AuditSink, bounded_details
from nx_auth.lockout import ensure_aware
from nx_auth.protocols import (
    EmailAlreadyExists,
    LastAdminError,
    SessionRecord,
    TransactionalAuditSink,
    UserRecord,
)
from nx_auth.stepup import StepUpAction
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.models.identity_model import AuditEvent as AuditEventRow
from app.models.identity_model import AuthSession as AuthSessionRow
from app.models.identity_model import InstanceSetting as InstanceSettingRow
from app.models.identity_model import StepUpProof as StepUpProofRow
from app.models.matching_model import MatchInsight
from app.models.user_model import Profile as ProfileRow
from app.models.user_model import User as UserRow

_EPOCH: datetime = datetime(1970, 1, 1, tzinfo=UTC)


def _record(row: UserRow) -> UserRecord:
    return UserRecord(
        id=str(row.id),
        email=str(row.email),
        password_hash=row.password_hash,
        full_name=row.full_name,
        is_active=bool(row.is_active),
        is_admin=bool(row.is_admin),
        failed_login_attempts=int(row.failed_login_attempts),
        locked_until=ensure_aware(row.locked_until),
        token_version=int(row.token_version),
        created_at=ensure_aware(row.created_at),
    )


def _session(row: AuthSessionRow) -> SessionRecord:
    return SessionRecord(
        id=str(row.id),
        user_id=str(row.user_id),
        refresh_jti_hash=str(row.refresh_jti_hash),
        expires_at=ensure_aware(row.expires_at) or _EPOCH,
        absolute_expires_at=ensure_aware(row.absolute_expires_at) or _EPOCH,
        revoked_at=ensure_aware(row.revoked_at),
        client_label=row.client_label,
        ip=row.ip,
        user_agent=row.user_agent,
        last_seen_at=ensure_aware(row.last_seen_at),
        created_at=ensure_aware(row.created_at),
    )


class CareerUserStore:
    def __init__(self, factory: sessionmaker[Session]) -> None:
        self._factory = factory
        self._create_lock = threading.Lock()
        # Serialize the last-admin guard in-process; SQLite has no
        # `SELECT ... FOR UPDATE`, and PostgreSQL row locks cover processes.
        self._admin_lock = threading.Lock()

    def get(self, user_id: str) -> UserRecord | None:
        with self._factory() as session:
            row = session.get(UserRow, user_id)
            return _record(row) if row is not None else None

    def get_by_email(self, email: str) -> UserRecord | None:
        with self._factory() as session:
            row = session.scalar(select(UserRow).where(UserRow.email == email.lower()))
            return _record(row) if row is not None else None

    def count(self) -> int:
        with self._factory() as session:
            return int(session.scalar(select(func.count()).select_from(UserRow)) or 0)

    def create(
        self,
        *,
        email: str,
        password_hash: str | None,
        full_name: str = "",
        is_admin: bool | None = None,
        user_id: str | None = None,
    ) -> UserRecord:
        from app.schemas.profile import (
            DEFAULT_ACADEMICS,
            DEFAULT_BASICS,
            DEFAULT_CONSTRAINTS,
            DEFAULT_WORK_PREFERENCES,
        )

        normalized = email.lower().strip()
        # First-user-admin race guard (health's bootstrap pattern, in-process
        # edition): serialize creation so two concurrent registers cannot both
        # observe zero users.
        with self._create_lock, self._factory() as session:
            if session.scalar(select(UserRow.id).where(UserRow.email == normalized)):
                raise EmailAlreadyExists(normalized)
            first = session.scalar(select(func.count()).select_from(UserRow)) or 0
            row = UserRow(
                id=user_id if user_id is not None else uuid.uuid4(),
                email=normalized,
                password_hash=password_hash,
                full_name=full_name,
                is_admin=is_admin or int(first) == 0,
            )
            session.add(row)
            session.flush()  # the profile FK needs the user row visible
            # identity-auth §6: Default profile in the same transaction —
            # a user is never without a profile. Career's product JSON
            # sections get their defaults here (the shape registration
            # always produced).
            session.add(
                ProfileRow(
                    user_id=row.id,
                    name="Default",
                    is_default=True,
                    basics=dict(DEFAULT_BASICS),
                    academics=dict(DEFAULT_ACADEMICS),
                    work_preferences=dict(DEFAULT_WORK_PREFERENCES),
                    constraints=dict(DEFAULT_CONSTRAINTS),
                )
            )
            session.commit()
            session.refresh(row)
            return _record(row)

    def set_login_failures(self, user_id: str, failed: int, locked_until: datetime | None) -> None:
        with self._factory() as session:
            row = session.get(UserRow, user_id)
            if row is not None:
                row.failed_login_attempts = failed
                row.locked_until = locked_until
                row.updated_at = datetime.now(UTC)
                session.commit()

    def reset_login_failures(self, user_id: str) -> None:
        self.set_login_failures(user_id, 0, None)

    def bump_token_version(self, user_id: str) -> int:
        with self._factory() as session:
            row = session.get(UserRow, user_id)
            if row is None:
                return 0
            updated = int(row.token_version) + 1
            row.token_version = updated
            row.updated_at = datetime.now(UTC)
            session.commit()
            return updated

    def set_password(self, user_id: str, password_hash: str) -> None:
        with self._factory() as session:
            row = session.get(UserRow, user_id)
            if row is not None:
                row.password_hash = password_hash
                row.updated_at = datetime.now(UTC)
                session.commit()

    def list(self) -> list[UserRecord]:
        with self._factory() as session:
            rows = session.scalars(
                select(UserRow).order_by(UserRow.created_at.asc(), UserRow.id.asc())
            ).all()
            return [_record(row) for row in rows]

    def set_active(self, user_id: str, is_active: bool) -> None:
        with self._factory() as session:
            row = session.get(UserRow, user_id)
            if row is not None:
                row.is_active = is_active
                row.updated_at = datetime.now(UTC)
                session.commit()

    def set_admin(self, user_id: str, is_admin: bool) -> None:
        with self._factory() as session:
            row = session.get(UserRow, user_id)
            if row is not None:
                row.is_admin = is_admin
                row.updated_at = datetime.now(UTC)
                session.commit()

    def count_admins(self) -> int:
        with self._factory() as session:
            return int(
                session.scalar(
                    select(func.count()).select_from(UserRow).where(UserRow.is_admin.is_(True))
                )
                or 0
            )

    def apply_user_mutation(
        self,
        user_id: str,
        *,
        is_active: bool | None = None,
        is_admin: bool | None = None,
        password_hash: str | None = None,
        clear_lockout: bool = False,
        bump_token_version: bool = False,
        guard_last_admin: bool = False,
        audit: TransactionalAuditSink | None = None,
        audit_event: AuditEvent | None = None,
    ) -> UserRecord | None:
        """Apply a role/activation/credential mutation and its audit row atomically.

        The write, any `token_version` bump and the required audit row share
        one commit. With `guard_last_admin`, the active admin rows are locked
        before the mutation and counted afterwards in the same transaction,
        so concurrent mutual demotions cannot remove the last active admin.
        SQLite takes `BEGIN IMMEDIATE` for the same reason (its
        `SELECT ... FOR UPDATE` is a no-op); PostgreSQL uses row locks.
        """
        with self._admin_lock, self._factory() as session:
            try:
                if guard_last_admin and session.get_bind().dialect.name == "sqlite":
                    session.connection().exec_driver_sql("BEGIN IMMEDIATE")
                admin_rows: list[UserRow] = []
                if guard_last_admin:
                    admin_rows = list(
                        session.scalars(
                            select(UserRow)
                            .where(UserRow.is_admin.is_(True))
                            .order_by(UserRow.id)
                            .with_for_update()
                        ).all()
                    )
                row = session.get(UserRow, user_id, with_for_update=True)
                if row is None:
                    return None
                was_active_admin = bool(row.is_admin and row.is_active)

                changed = False
                if is_active is not None and is_active != row.is_active:
                    row.is_active = is_active
                    changed = True
                if is_admin is not None and is_admin != row.is_admin:
                    row.is_admin = is_admin
                    changed = True
                if password_hash is not None:
                    row.password_hash = password_hash
                    changed = True
                if clear_lockout:
                    row.failed_login_attempts = 0
                    row.locked_until = None
                if bump_token_version or changed:
                    row.token_version = int(row.token_version) + 1
                if changed or clear_lockout or bump_token_version:
                    row.updated_at = datetime.now(UTC)

                if guard_last_admin and was_active_admin:
                    active_admins = sum(
                        1 for admin in admin_rows if admin.is_admin and admin.is_active
                    )
                    if active_admins == 0:
                        raise LastAdminError("Cannot remove the last active admin")

                if audit is not None:
                    if audit_event is None:
                        raise ValueError("audit_event is required when audit is provided")
                    audit.record_in_session(session, audit_event)
                session.commit()
                session.refresh(row)
                return _record(row)
            except Exception:
                session.rollback()
                raise

    def delete(self, user_id: str) -> None:
        """Cascade delete (identity-auth §12): profile, insights, chats,
        documents, user-scoped AI config and background jobs follow the
        user row through the DB-level ON DELETE CASCADE (the same chain
        the old in-tree `account_service.delete_account` relied on).
        Uploaded files are removed first — rows alone leave them behind."""
        with self._factory() as session:
            row = session.get(UserRow, user_id)
            if row is None:
                return
            document_ids = self._delete_uploaded_files(session, uuid.UUID(str(row.id)))
            session.delete(row)
            session.commit()
        if document_ids:
            from app.api.v1.me import invalidate_avatar_cache

            for document_id in document_ids:
                invalidate_avatar_cache(document_id)

    @staticmethod
    def _delete_uploaded_files(session: Session, user_id: uuid.UUID) -> Sequence[uuid.UUID]:
        from app.models.document_model import Document
        from app.models.persona_model import AIPersonaMediaAsset
        from app.services.persona_media_store import delete_asset_objects_sync
        from app.services.profile.document_storage import DocumentStorage
        from app.storage.object_storage import StorageError

        documents = session.scalars(select(Document).where(Document.user_id == user_id)).all()
        storage = DocumentStorage()
        document_ids = [document.id for document in documents]
        for document in documents:
            # Best-effort: the identity cascade must complete even when the
            # provider is transiently unavailable or the local volume is
            # read-only (the orphan is collectable).
            with contextlib.suppress(StorageError, OSError):
                storage.delete(document)
        assets = session.scalars(
            select(AIPersonaMediaAsset).where(AIPersonaMediaAsset.owner_user_id == user_id)
        ).all()
        delete_asset_objects_sync(assets)
        return document_ids

    def activity_counts(self) -> dict[str, int]:
        """Product-defined activity per user (identity-auth §12): match
        insights — the number the admin listing always showed."""
        counts: dict[str, int] = {}
        with self._factory() as session:
            rows = session.execute(
                select(MatchInsight.user_id, func.count())
                .select_from(MatchInsight)
                .group_by(MatchInsight.user_id)
            ).all()
            for user_id, count in rows:
                counts[str(user_id)] = int(count)
        return counts


class CareerProfileStore:
    """`nx_auth.protocols.ProfileStore` adapter (kit-side provisioning).

    P3b (`profiles` 1:N): `name`/`is_default` are honoured (identity-auth
    §5) and career's product JSON sections get their defaults on every
    provisioned row.
    """

    def __init__(self, factory: sessionmaker[Session]) -> None:
        self._factory = factory

    def create(
        self,
        *,
        user_id: str,
        name: str,
        is_default: bool,
        preferences: dict[str, object] | None = None,
    ) -> str:
        from app.schemas.profile import (
            DEFAULT_ACADEMICS,
            DEFAULT_BASICS,
            DEFAULT_CONSTRAINTS,
            DEFAULT_WORK_PREFERENCES,
        )

        with self._factory() as session:
            row = ProfileRow(
                user_id=uuid.UUID(str(user_id)),
                name=name.strip() or "Default",
                is_default=is_default,
                basics=dict(DEFAULT_BASICS),
                academics=dict(DEFAULT_ACADEMICS),
                work_preferences=dict(DEFAULT_WORK_PREFERENCES),
                constraints=dict(DEFAULT_CONSTRAINTS),
            )
            if preferences:
                row.preferences = dict(preferences)
            session.add(row)
            session.commit()
            session.refresh(row)
            return str(row.id)

    def count_for(self, user_id: str) -> int:
        with self._factory() as session:
            return int(
                session.scalar(
                    select(func.count())
                    .select_from(ProfileRow)
                    .where(ProfileRow.user_id == uuid.UUID(str(user_id)))
                )
                or 0
            )


class CareerSessionStore:
    def __init__(self, factory: sessionmaker[Session]) -> None:
        self._factory = factory

    def create(
        self,
        *,
        user_id: str,
        refresh_jti_hash: str,
        expires_at: datetime,
        absolute_expires_at: datetime,
        client_label: str = "",
        ip: str | None = None,
        user_agent: str | None = None,
    ) -> str:
        row = AuthSessionRow(
            id=uuid.uuid4(),
            user_id=uuid.UUID(str(user_id)),
            refresh_jti_hash=refresh_jti_hash,
            expires_at=expires_at,
            absolute_expires_at=absolute_expires_at,
            client_label=client_label,
            ip=ip[:45] if ip else None,
            user_agent=user_agent,
            # The issuance request is the first activity: seed the stamp so
            # the device list is meaningful before the first verification.
            last_seen_at=datetime.now(UTC),
        )
        with self._factory() as session:
            session.add(row)
            session.commit()
            session.refresh(row)
            return str(row.id)

    def get(self, family_id: str) -> SessionRecord | None:
        with self._factory() as session:
            row = session.get(AuthSessionRow, family_id)
            return _session(row) if row is not None else None

    def rotate(self, family_id: str, refresh_jti_hash: str, expires_at: datetime) -> None:
        with self._factory() as session:
            row = session.get(AuthSessionRow, family_id)
            if row is not None and row.revoked_at is None:
                row.refresh_jti_hash = refresh_jti_hash
                row.expires_at = expires_at
                # Rotation is activity too (kit semantics): refreshes are
                # infrequent enough that no extra throttle is needed.
                row.last_seen_at = datetime.now(UTC)
                session.commit()

    def rotate_if_current(
        self,
        family_id: str,
        *,
        expected_refresh_jti_hash: str,
        new_refresh_jti_hash: str,
        expires_at: datetime,
    ) -> bool:
        """Atomic compare-and-swap refresh rotation (kit `AtomicRotateStore`).

        One conditional UPDATE wins only when the stored hash still matches
        the presented token and the family is live. A concurrent refresh
        that read the same family before either write loses the CAS and is
        treated by the kit exactly like token reuse (family revoked +
        ``token_version`` bump).
        """
        family_uuid = uuid.UUID(str(family_id))
        with self._factory() as session:
            result = session.execute(
                update(AuthSessionRow)
                .where(
                    AuthSessionRow.id == family_uuid,
                    AuthSessionRow.refresh_jti_hash == expected_refresh_jti_hash,
                    AuthSessionRow.revoked_at.is_(None),
                )
                .values(
                    refresh_jti_hash=new_refresh_jti_hash,
                    expires_at=expires_at,
                    last_seen_at=datetime.now(UTC),
                )
            )
            session.commit()
            return bool(getattr(result, "rowcount", 0) == 1)

    def touch(
        self,
        family_id: str,
        *,
        last_seen_at: datetime,
        min_interval_seconds: int = 300,
    ) -> None:
        """Conditional activity stamp (kit `SessionStore.touch`): one
        UPDATE that only fires when the stored stamp is NULL or older than
        the interval. Revoked families are never touched; `ip`/`user_agent`
        stay as first observed."""
        stamp = (ensure_aware(last_seen_at) or last_seen_at).astimezone(UTC)
        cutoff = stamp - timedelta(seconds=min_interval_seconds)
        with self._factory() as session:
            session.execute(
                update(AuthSessionRow)
                .where(
                    AuthSessionRow.id == family_id,
                    AuthSessionRow.revoked_at.is_(None),
                    or_(
                        AuthSessionRow.last_seen_at.is_(None),
                        AuthSessionRow.last_seen_at < cutoff,
                    ),
                )
                .values(last_seen_at=stamp)
            )
            session.commit()

    def revoke(self, family_id: str) -> None:
        with self._factory() as session:
            row = session.get(AuthSessionRow, family_id)
            if row is not None and row.revoked_at is None:
                row.revoked_at = datetime.now(UTC)
                # Retention (identity-auth §5): device facts live for the
                # session's lifetime only — revoke drops IP/UA, keeping the
                # time stamps on the revoked-family record.
                row.ip = None
                row.user_agent = None
                session.commit()

    def revoke_all_for_user(self, user_id: str) -> int:
        with self._factory() as session:
            rows = session.scalars(
                select(AuthSessionRow).where(
                    AuthSessionRow.user_id == uuid.UUID(str(user_id)),
                    AuthSessionRow.revoked_at.is_(None),
                )
            ).all()
            for row in rows:
                row.revoked_at = datetime.now(UTC)
                row.ip = None
                row.user_agent = None
            session.commit()
            return len(rows)

    def list_for_user(self, user_id: str) -> list[SessionRecord]:
        now = datetime.now(UTC)
        with self._factory() as session:
            rows = session.scalars(
                select(AuthSessionRow)
                .where(AuthSessionRow.user_id == uuid.UUID(str(user_id)))
                .order_by(AuthSessionRow.created_at.desc(), AuthSessionRow.id.desc())
            ).all()
            dirty = False
            for row in rows:
                if row.revoked_at is not None:
                    continue
                expires_at = ensure_aware(row.expires_at)
                absolute_expires_at = ensure_aware(row.absolute_expires_at)
                expired = (expires_at is not None and expires_at <= now) or (
                    absolute_expires_at is not None and absolute_expires_at <= now
                )
                if expired and (
                    row.ip is not None or row.user_agent is not None or row.last_seen_at is not None
                ):
                    # Retention (identity-auth §5): device facts live for the
                    # session's lifetime only — natural expiry drops all three
                    # on the caller's next read.
                    row.ip = None
                    row.user_agent = None
                    row.last_seen_at = None
                    dirty = True
            records = [_session(row) for row in rows]
            if dirty:
                session.commit()
            return records


class CareerStepUpStore:
    """`nx_auth.stepup.StepUpProofStore` adapter over `step_up_proofs`.

    A proof is bound to the session family and one action; `register`
    replaces any earlier proof for the same pair (a fresh re-auth extends
    the window), and `valid` only answers while `expires_at` is in the
    future. The kit's `PasswordStepUpVerifier` calls both synchronously,
    so this adapter uses the same sync identity-bridge session factory as
    the other kit stores.
    """

    def __init__(self, factory: sessionmaker[Session]) -> None:
        self._factory = factory

    def register(
        self,
        *,
        family_id: str,
        action: StepUpAction,
        methods: Sequence[str],
        issued_at: datetime,
        expires_at: datetime,
    ) -> None:
        values = {
            "family_id": uuid.UUID(str(family_id)),
            "action": action.value,
            "methods": list(methods),
            "issued_at": issued_at,
            "expires_at": expires_at,
        }
        with self._factory() as session:
            statement: Any
            if session.get_bind().dialect.name == "postgresql":
                from sqlalchemy.dialects.postgresql import insert as pg_insert

                statement = pg_insert(StepUpProofRow).values(**values)
            else:
                from sqlalchemy.dialects.sqlite import insert as sqlite_insert

                statement = sqlite_insert(StepUpProofRow).values(**values)
            session.execute(
                statement.on_conflict_do_update(
                    index_elements=[
                        StepUpProofRow.family_id,
                        StepUpProofRow.action,
                    ],
                    set_={
                        "methods": values["methods"],
                        "issued_at": values["issued_at"],
                        "expires_at": values["expires_at"],
                    },
                )
            )
            session.commit()

    def valid(self, *, family_id: str, action: StepUpAction, now: datetime) -> bool:
        boundary = ensure_aware(now) or now
        with self._factory() as session:
            proof = session.scalar(
                select(StepUpProofRow.id).where(
                    StepUpProofRow.family_id == uuid.UUID(str(family_id)),
                    StepUpProofRow.action == action.value,
                    StepUpProofRow.expires_at > boundary,
                )
            )
            return proof is not None


class CareerInstanceStore:
    def __init__(self, factory: sessionmaker[Session]) -> None:
        self._factory = factory

    def get(self, key: str) -> str | None:
        with self._factory() as session:
            row = session.get(InstanceSettingRow, key)
            return str(row.value) if row is not None else None

    def set(self, key: str, value: str) -> None:
        with self._factory() as session:
            row = session.get(InstanceSettingRow, key)
            if row is None:
                session.add(InstanceSettingRow(key=key, value=value))
            else:
                row.value = value
                row.updated_at = datetime.now(UTC)
            session.commit()


class CareerAuditSink(AuditSink):
    def __init__(self, factory: sessionmaker[Session]) -> None:
        self._factory = factory

    @staticmethod
    def _row(event: AuditEvent) -> AuditEventRow:
        return AuditEventRow(
            actor=str(event.actor),
            action=event.action,
            resource=event.resource,
            tenant_id=event.tenant_id,
            outcome=event.outcome,
            details=bounded_details(event.details),
            created_at=event.timestamp(),
        )

    def record(self, event: AuditEvent) -> None:
        with self._factory() as session:
            session.add(self._row(event))
            session.commit()

    def record_in_session(self, session: Session, event: AuditEvent) -> None:
        """Add the required admin audit row to the caller's transaction."""
        session.add(self._row(event))
