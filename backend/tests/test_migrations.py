"""The v0.17 baseline is the whole schema: one head, one round-trip, no drift.

The 0045-0100 chain was replaced by the sanctioned destructive baseline
(owner-approved, no production users): v0.16.0 → v0.17 is a declared
breaking release, so dev/test databases are recreated instead of
downgraded. What must stay true: the baseline upgrades from empty on both
dialects, downgrades to an empty schema, seeds the company quality
denylist, and never drifts from the models.
"""

from __future__ import annotations

import asyncio
import os

from alembic.config import Config

from alembic import command

BASELINE = "0026"


def _configured() -> Config:
    from app.core.config import settings

    os.environ["CAREER_DATABASE_URL"] = settings.database_url
    return Config("alembic.ini")


def _heads() -> list[str]:
    from alembic.script import ScriptDirectory

    return ScriptDirectory.from_config(_configured()).get_heads()


def _model_drift_ops() -> list:
    """Alembic's model comparison against the suite's live database.

    Kit-owned tables (``auth_sessions``, ``audit_events``,
    ``instance_settings``) and LangGraph's runtime checkpoints are not ORM
    models, so their presence is expected and filtered; vector tables are
    hidden by the shared ``include_object`` hook. Everything else must
    match the baseline exactly.
    """
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.core.config import settings
    from app.models import Base
    from app.storage.vector_schema import include_object

    async def run() -> list:
        engine = create_async_engine(settings.database_url)
        try:
            async with engine.connect() as conn:
                return await conn.run_sync(
                    lambda sync_conn: compare_metadata(
                        MigrationContext.configure(
                            sync_conn,
                            opts={"include_object": include_object, "compare_type": True},
                        ),
                        Base.metadata,
                    )
                )
        finally:
            await engine.dispose()

    model_tables = set(Base.metadata.tables)

    def _table_name(operation) -> str | None:
        payload = operation[1]
        if operation[0] == "remove_table":
            return payload.name
        table = getattr(payload, "table", None)
        return getattr(table, "name", None)

    relevant = []
    for operation in asyncio.run(run()):
        if operation[0].startswith("remove_") and _table_name(operation) not in model_tables:
            continue
        relevant.append(operation)
    return relevant


def test_migration_chain_has_exactly_one_head():
    assert _heads() == [BASELINE]


def test_baseline_roundtrips_on_a_fresh_sqlite_database(tmp_path, monkeypatch):
    import sqlite3

    from app.core.config import settings

    db_url = f"sqlite+aiosqlite:///{tmp_path / 'baseline.db'}"
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = _configured()

    command.upgrade(config, "head")

    con = sqlite3.connect(tmp_path / "baseline.db")
    try:
        tables = {
            row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert {"job_postings", "users", "organization_match_exclusions"} <= tables
        assert con.execute("SELECT count(*) FROM organization_match_exclusions").fetchone()[0] == 18
    finally:
        con.close()

    command.downgrade(config, "base")

    con = sqlite3.connect(tmp_path / "baseline.db")
    try:
        remaining = {
            row[0]
            for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name NOT LIKE 'sqlite_%' AND name != 'alembic_version'"
            )
        }
        assert remaining == set()
    finally:
        con.close()

    command.upgrade(config, "head")
    assert _heads() == [BASELINE]


async def test_quality_denylist_seeds_as_editable_rows(db):
    from sqlalchemy import func, select

    from app.models.experience_model import OrganizationMatchExclusion

    total = (
        await db.execute(select(func.count()).select_from(OrganizationMatchExclusion))
    ).scalar_one()
    labels = (
        (
            await db.execute(
                select(OrganizationMatchExclusion.label)
                .where(OrganizationMatchExclusion.reason == "quality")
                .order_by(OrganizationMatchExclusion.label)
            )
        )
        .scalars()
        .all()
    )
    assert total == 18
    assert "confidential" in labels
    assert "staffing agency" in labels


def test_baseline_matches_the_models():
    assert _model_drift_ops() == []


def test_0023_adds_session_device_facts_without_backfill_on_sqlite(tmp_path, monkeypatch):
    """86d.1: the three device-fact columns are additive and nullable; a
    session row written before the revision reads back NULL after upgrade."""
    import sqlite3
    import uuid

    from app.core.config import settings

    db_url = f"sqlite+aiosqlite:///{tmp_path / 'session-facts.db'}"
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = _configured()
    command.upgrade(config, "0022")

    path = tmp_path / "session-facts.db"
    session_id = uuid.uuid4().hex
    con = sqlite3.connect(path)
    con.execute(
        "INSERT INTO auth_sessions (id, user_id, refresh_jti_hash, expires_at, "
        "absolute_expires_at, revoked_at, client_label, created_at) "
        "VALUES (?, ?, ?, ?, ?, NULL, '', ?)",
        (
            session_id,
            uuid.uuid4().hex,
            "0" * 64,
            "2026-12-09 10:00:00",
            "2027-01-09 10:00:00",
            "2026-12-09 09:00:00",
        ),
    )
    con.commit()
    con.close()

    command.upgrade(config, "head")

    con = sqlite3.connect(path)
    try:
        columns = {row[1] for row in con.execute("PRAGMA table_info(auth_sessions)")}
        assert {"ip", "user_agent", "last_seen_at"} <= columns
        assert con.execute(
            "SELECT ip, user_agent, last_seen_at FROM auth_sessions WHERE id = ?",
            (session_id,),
        ).fetchone() == (None, None, None)
    finally:
        con.close()

    command.downgrade(config, "0022")

    con = sqlite3.connect(path)
    try:
        columns = {row[1] for row in con.execute("PRAGMA table_info(auth_sessions)")}
        assert {"ip", "user_agent", "last_seen_at"}.isdisjoint(columns)
    finally:
        con.close()


def _sqlite_indexes(path) -> set[str]:
    import sqlite3

    con = sqlite3.connect(path)
    try:
        return {
            row[0]
            for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'job_postings'"
            )
        }
    finally:
        con.close()


def test_0002_mapping_truth_roundtrips_and_backfills_on_a_fresh_sqlite_database(
    tmp_path, monkeypatch
):
    import sqlite3

    from app.core.config import settings

    db_url = f"sqlite+aiosqlite:///{tmp_path / 'mapping-truth.db'}"
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = _configured()

    command.upgrade(config, "0001")
    _seed_legacy_0002(tmp_path / "mapping-truth.db", dialect="sqlite")
    command.upgrade(config, "head")

    con = sqlite3.connect(tmp_path / "mapping-truth.db")
    try:
        columns = {row[1] for row in con.execute("PRAGMA table_info('job_postings')").fetchall()}
        assert {"mapping_margin", "extract_status", "proposal_proposed_at"} <= columns
    finally:
        con.close()
    assert {
        "ix_postings_mapping_margin",
        "ix_postings_proposal_proposed_at",
        "ix_postings_status_extract",
    } <= _sqlite_indexes(tmp_path / "mapping-truth.db")
    _assert_mapping_truth_backfill(tmp_path / "mapping-truth.db", dialect="sqlite")

    command.downgrade(config, "0001")
    con = sqlite3.connect(tmp_path / "mapping-truth.db")
    try:
        columns = {row[1] for row in con.execute("PRAGMA table_info('job_postings')").fetchall()}
        assert {"mapping_margin", "extract_status", "proposal_proposed_at"}.isdisjoint(columns)
    finally:
        con.close()
    assert {
        "ix_postings_mapping_margin",
        "ix_postings_proposal_proposed_at",
        "ix_postings_status_extract",
    }.isdisjoint(_sqlite_indexes(tmp_path / "mapping-truth.db"))

    command.upgrade(config, "head")
    _assert_mapping_truth_backfill(tmp_path / "mapping-truth.db", dialect="sqlite")


def test_0002_mapping_truth_backfills_on_postgres(tmp_path, monkeypatch):
    import asyncio

    from sqlalchemy.engine import make_url

    from app.core.config import settings

    base = make_url(settings.database_url)
    if base.get_backend_name() != "postgresql":
        import pytest

        pytest.skip("postgres lane only")
    name = f"career_mig0002_{uuid_seed()}"
    admin = base.set(database="postgres").render_as_string(hide_password=False)
    temp = base.set(database=name).render_as_string(hide_password=False)
    asyncio.run(_pg_admin(admin, f'CREATE DATABASE "{name}"'))
    try:
        monkeypatch.setenv("CAREER_DATABASE_URL", temp)
        monkeypatch.setattr(settings, "database_url", temp, raising=False)
        config = _configured()
        command.upgrade(config, "0001")
        asyncio.run(_seed_legacy_0002_async(temp, dialect="postgresql"))
        command.upgrade(config, "head")
        asyncio.run(_assert_mapping_truth_backfill_async(temp))
        command.downgrade(config, "0001")
        command.upgrade(config, "head")
        asyncio.run(_assert_mapping_truth_backfill_async(temp))
    finally:
        asyncio.run(_pg_drop(admin, name))


def test_0003_job_title_key_roundtrips_and_backfills_on_a_fresh_sqlite_database(
    tmp_path, monkeypatch
):
    import sqlite3

    from app.core.config import settings

    db_url = f"sqlite+aiosqlite:///{tmp_path / 'job-title-key.db'}"
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = _configured()

    command.upgrade(config, "0002")
    asyncio.run(_seed_0003_async(db_url))
    command.upgrade(config, "head")
    asyncio.run(_assert_job_title_keys_async(db_url))

    con = sqlite3.connect(tmp_path / "job-title-key.db")
    try:
        columns = {row[1] for row in con.execute("PRAGMA table_info('jobs')").fetchall()}
        assert "title_key" in columns
        key = con.execute("SELECT title_key FROM jobs WHERE code = 'legacy-title'").fetchone()[0]
        assert key == "r-and-d-engineer"
    finally:
        con.close()
    assert "ix_jobs_title_key" in _sqlite_jobs_indexes(tmp_path / "job-title-key.db")

    command.downgrade(config, "0002")
    con = sqlite3.connect(tmp_path / "job-title-key.db")
    try:
        columns = {row[1] for row in con.execute("PRAGMA table_info('jobs')").fetchall()}
        assert "title_key" not in columns
    finally:
        con.close()
    assert "ix_jobs_title_key" not in _sqlite_jobs_indexes(tmp_path / "job-title-key.db")

    command.upgrade(config, "head")
    assert "ix_jobs_title_key" in _sqlite_jobs_indexes(tmp_path / "job-title-key.db")
    con = sqlite3.connect(tmp_path / "job-title-key.db")
    try:
        key = con.execute("SELECT title_key FROM jobs WHERE code = 'legacy-title'").fetchone()[0]
        assert key == "r-and-d-engineer"
    finally:
        con.close()


def _sqlite_jobs_indexes(path) -> set[str]:
    import sqlite3

    con = sqlite3.connect(path)
    try:
        return {
            row[0]
            for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'jobs'"
            )
        }
    finally:
        con.close()


def test_0003_job_title_key_backfills_on_postgres(tmp_path, monkeypatch):
    from sqlalchemy.engine import make_url

    from app.core.config import settings

    base = make_url(settings.database_url)
    if base.get_backend_name() != "postgresql":
        import pytest

        pytest.skip("postgres lane only")
    name = f"career_mig0003_{uuid_seed()}"
    admin = base.set(database="postgres").render_as_string(hide_password=False)
    temp = base.set(database=name).render_as_string(hide_password=False)
    asyncio.run(_pg_admin(admin, f'CREATE DATABASE "{name}"'))
    try:
        monkeypatch.setenv("CAREER_DATABASE_URL", temp)
        monkeypatch.setattr(settings, "database_url", temp, raising=False)
        config = _configured()
        command.upgrade(config, "0002")
        asyncio.run(_seed_0003_async(temp))
        command.upgrade(config, "head")
        asyncio.run(_assert_0003_async(temp))
        command.downgrade(config, "0002")
        asyncio.run(_assert_0003_reverted_async(temp))
        command.upgrade(config, "head")
        asyncio.run(_assert_0003_async(temp))
    finally:
        asyncio.run(_pg_drop(admin, name))


async def _seed_0003_async(url: str) -> None:
    import uuid

    import sqlalchemy as sa
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.models.base import GuidType, StructuredJSON

    family_id = uuid.uuid4()
    job_id = uuid.uuid4()
    families = sa.table(
        "job_families",
        sa.column("id", GuidType()),
        sa.column("key", sa.String()),
        sa.column("label", sa.String()),
        sa.column("path", sa.String()),
        sa.column("level", sa.Integer()),
        sa.column("description", sa.Text()),
    )
    jobs = sa.table(
        "jobs",
        sa.column("id", GuidType()),
        sa.column("code", sa.String()),
        sa.column("title", sa.String()),
        sa.column("family_id", GuidType()),
        sa.column("short_description", sa.Text()),
        sa.column("status", sa.String()),
        sa.column("source", sa.String()),
        sa.column("attributes", StructuredJSON),
        sa.column("links", StructuredJSON),
    )
    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                sa.insert(families).values(
                    id=family_id,
                    key="legacy-family",
                    label="Legacy",
                    path="legacy-family",
                    level=0,
                    description="",
                )
            )
            await conn.execute(
                sa.insert(jobs).values(
                    id=job_id,
                    code="legacy-title",
                    title="R&D Engineer",
                    family_id=family_id,
                    short_description="",
                    status="published",
                    source="seed",
                    attributes={},
                    links=[],
                )
            )
    finally:
        await engine.dispose()


async def _assert_job_title_keys_async(url: str) -> None:
    import sqlalchemy as sa
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

    from app.models.job_model import Job

    engine = create_async_engine(url)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            rows = (
                (await session.execute(sa.select(Job).where(Job.status != "retired")))
                .scalars()
                .all()
            )
            assert rows
            assert all(job.title_key for job in rows)
    finally:
        await engine.dispose()


async def _assert_0003_async(url: str) -> None:
    import sqlalchemy as sa
    from sqlalchemy import inspect
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            columns = await conn.run_sync(
                lambda sync: {c["name"] for c in inspect(sync).get_columns("jobs")}
            )
            indexes = await conn.run_sync(
                lambda sync: {i["name"] for i in inspect(sync).get_indexes("jobs")}
            )
            key = (
                await conn.execute(
                    sa.text("SELECT title_key FROM jobs WHERE code = 'legacy-title'")
                )
            ).scalar_one()
    finally:
        await engine.dispose()
    assert "title_key" in columns
    assert "ix_jobs_title_key" in indexes
    assert key == "r-and-d-engineer"


async def _assert_0003_reverted_async(url: str) -> None:
    from sqlalchemy import inspect
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            columns = await conn.run_sync(
                lambda sync: {c["name"] for c in inspect(sync).get_columns("jobs")}
            )
            indexes = await conn.run_sync(
                lambda sync: {i["name"] for i in inspect(sync).get_indexes("jobs")}
            )
    finally:
        await engine.dispose()
    assert "title_key" not in columns
    assert "ix_jobs_title_key" not in indexes


def uuid_seed() -> str:
    import uuid

    return uuid.uuid4().hex[:10]


async def _pg_admin(url: str, statement: str) -> None:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            await conn.execute(text(statement))
    finally:
        await engine.dispose()


async def _pg_drop(url: str, name: str) -> None:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            await conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :name AND pid <> pg_backend_pid()"
                ),
                {"name": name},
            )
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
    finally:
        await engine.dispose()


def _seed_legacy_0002(path, *, dialect: str) -> None:
    import asyncio

    asyncio.run(_seed_legacy_0002_async(f"sqlite+aiosqlite:///{path}", dialect=dialect))


async def _seed_legacy_0002_async(url: str, *, dialect: str) -> None:
    import json
    import uuid
    from datetime import datetime

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    def ts(value: str):
        return datetime.fromisoformat(value) if dialect == "postgresql" else value

    def j(value) -> str:
        return json.dumps(value)

    def cast(param: str) -> str:
        return f"CAST(:{param} AS jsonb)" if dialect == "postgresql" else f":{param}"

    def new_id() -> str:
        return uuid.uuid4().hex if dialect == "sqlite" else str(uuid.uuid4())

    source_id = new_id()
    created = "2026-11-01T10:00:00+00:00"
    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO job_sources "
                    "(id, key, connector_key, kind, config, secrets, enabled, sync_state, "
                    "query_mode, query_batch_size, error, last_status) "
                    f"VALUES (:id, :key, :connector, 'posting', {cast('config')}, "
                    f"{cast('secrets')}, true, {cast('sync')}, 'radar', 2, '', 'ok')"
                ),
                {
                    "id": source_id,
                    "key": f"mig-{uuid.uuid4().hex[:8]}",
                    "connector": "mig",
                    "config": j({}),
                    "secrets": j({}),
                    "sync": j({}),
                },
            )
            postings = [
                ("p-fallback", 1, {}, None),
                (
                    "p-failed",
                    1,
                    {},
                    ("failed", "2026-11-02T10:00:00+00:00", None),
                ),
                (
                    "p-latest-success",
                    1,
                    {},
                    ("failed", "2026-11-01T10:00:00+00:00", None),
                ),
                (
                    "p-resolve-only",
                    1,
                    {},
                    ("failed", created, "resolve"),
                ),
                (
                    "p-proposal",
                    1,
                    {
                        # v2 shape (the write path stamps proposal_version);
                        # migration 0014 retires v1 proposals, so a seed
                        # without the marker would not survive to head.
                        "job_proposal": {
                            "proposal_version": 2,
                            "proposed_at": "2026-11-01T12:00:00+00:00",
                        }
                    },
                    None,
                ),
                ("p-null", None, {}, None),
            ]
            for external_id, version, facts, job in postings:
                posting_id = new_id()
                await conn.execute(
                    text(
                        "INSERT INTO job_postings "
                        "(id, source_id, external_id, ref, title, org, location, url, "
                        "content_hash, raw, extract_version, needs_review, detail_attempts, "
                        "posting_facts, status, mapping_reason) "
                        f"VALUES (:id, :source, :external, :ref, :title, '', {cast('location')}, "
                        f"'https://mig.example', :hash, {cast('raw')}, :version, false, 0, "
                        f"{cast('facts')}, 'new', '')"
                    ),
                    {
                        "id": posting_id,
                        "source": source_id,
                        "external": external_id,
                        "ref": uuid.uuid4().hex[:8].upper(),
                        "title": external_id,
                        "location": j({}),
                        "hash": "0" * 64,
                        "raw": j({}),
                        "version": version,
                        "facts": j(facts),
                    },
                )
                if job is None:
                    continue
                status, job_created, mode = job
                payload = {"posting_id": posting_id}
                if mode:
                    payload["mode"] = mode
                await conn.execute(
                    text(
                        "INSERT INTO background_jobs "
                        "(id, job_type, status, progress, payload, attempts, max_attempts, "
                        "cancel_requested, created_at) "
                        "VALUES (:id, 'posting_extract', :status, 0, "
                        f"{cast('payload')}, 1, 2, false, :created)"
                    ),
                    {
                        "id": str(uuid.uuid4()),
                        "status": status,
                        "payload": j(payload),
                        "created": ts(job_created),
                    },
                )
                if external_id == "p-latest-success":
                    await conn.execute(
                        text(
                            "INSERT INTO background_jobs "
                            "(id, job_type, status, progress, payload, attempts, max_attempts, "
                            "cancel_requested, created_at) "
                            "VALUES (:id, 'posting_extract', 'succeeded', 0, "
                            f"{cast('payload')}, 1, 2, false, :created)"
                        ),
                        {
                            "id": str(uuid.uuid4()),
                            "payload": j({"posting_id": posting_id}),
                            "created": ts("2026-11-02T11:00:00+00:00"),
                        },
                    )
    finally:
        await engine.dispose()


def _assert_mapping_truth_backfill(path, *, dialect: str) -> None:
    import asyncio

    asyncio.run(_assert_mapping_truth_backfill_async(f"sqlite+aiosqlite:///{path}"))


async def _assert_mapping_truth_backfill_async(url: str) -> None:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            rows = (
                (
                    await conn.execute(
                        text(
                            "SELECT external_id, extract_status, proposal_proposed_at "
                            "FROM job_postings ORDER BY external_id"
                        )
                    )
                )
                .mappings()
                .all()
            )
    finally:
        await engine.dispose()
    statuses = {row["external_id"]: row["extract_status"] for row in rows}
    assert statuses == {
        "p-failed": "failed",
        "p-fallback": "succeeded",
        "p-latest-success": "succeeded",
        "p-null": None,
        "p-proposal": "succeeded",
        "p-resolve-only": "succeeded",
    }
    proposal = next(row for row in rows if row["external_id"] == "p-proposal")
    assert str(proposal["proposal_proposed_at"]).startswith("2026-11-01")


def test_0008_folds_the_retired_use_languages_toggle(tmp_path, monkeypatch):
    import json
    import sqlite3
    import uuid

    from app.core.config import settings

    path = tmp_path / "fold-languages.db"
    db_url = f"sqlite+aiosqlite:///{path}"
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = _configured()

    command.upgrade(config, "0007")
    con = sqlite3.connect(path)
    try:
        con.execute(
            "INSERT INTO autopilot_goals "
            "(id, user_id, goal_text, constraints, cadence, budget, status, "
            "last_run_at, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, NULL, ?, 'active', NULL, ?, ?)",
            (
                uuid.uuid4().hex,
                uuid.uuid4().hex,
                "junior data analyst",
                json.dumps(
                    {
                        "profile": {
                            "use_skills": True,
                            "use_languages": False,
                            "use_education": True,
                        }
                    }
                ),
                "{}",
                "2026-11-11T00:00:00+00:00",
                "2026-11-11T00:00:00+00:00",
            ),
        )
        con.commit()
    finally:
        con.close()

    command.upgrade(config, "head")
    con = sqlite3.connect(path)
    try:
        raw = con.execute("SELECT constraints FROM autopilot_goals").fetchone()[0]
    finally:
        con.close()
    assert "use_languages" not in json.loads(raw)["profile"]


def test_0012_folds_legacy_application_contact_on_sqlite(tmp_path, monkeypatch):
    import json
    import sqlite3
    import uuid

    from app.core.config import settings

    db_url = f"sqlite+aiosqlite:///{tmp_path / 'contacts-fold.db'}"
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = _configured()
    command.upgrade(config, "0011")
    path = tmp_path / "contacts-fold.db"
    con = sqlite3.connect(path)
    user_id = str(uuid.uuid4()).replace("-", "")
    posting_id = str(uuid.uuid4()).replace("-", "")
    application_id = str(uuid.uuid4()).replace("-", "")
    con.execute(
        "INSERT INTO applications (user_id, posting_id, stage, applied_via, "
        "applied_via_url, contact, offer, external_ref, notes, meta, id) "
        "VALUES (?, ?, 'applied', 'url', '', ?, '{}', '', '', '{}', ?)",
        (
            user_id,
            posting_id,
            json.dumps({"name": "Ada", "email": "ada@example.com", "role": "Talent"}),
            application_id,
        ),
    )
    con.commit()
    con.close()
    command.upgrade(config, "head")
    con = sqlite3.connect(path)
    try:
        contact = con.execute("SELECT name, email, email_key, source FROM contacts").fetchone()
        assert contact == ("Ada", "ada@example.com", "ada@example.com", "application_migration")
        assert con.execute("SELECT contact_id FROM applications").fetchone()[0] is not None
        assert "contact" not in {row[1] for row in con.execute("PRAGMA table_info(applications)")}
    finally:
        con.close()


def _object_storage_tables():
    import sqlalchemy as sa

    documents = sa.table(
        "documents",
        sa.column("id", sa.Uuid()),
        sa.column("user_id", sa.Uuid()),
        sa.column("kind", sa.String()),
        sa.column("filename", sa.String()),
        sa.column("mime", sa.String()),
        sa.column("size_bytes", sa.Integer()),
        sa.column("page_count", sa.Integer()),
        sa.column("status", sa.String()),
        sa.column("error", sa.String()),
        sa.column("extraction", sa.JSON()),
        sa.column("object_key", sa.String()),
    )
    users = sa.table(
        "users",
        sa.column("id", sa.Uuid()),
        sa.column("email", sa.String()),
        sa.column("full_name", sa.String()),
        sa.column("is_active", sa.Boolean()),
        sa.column("is_admin", sa.Boolean()),
        sa.column("failed_login_attempts", sa.Integer()),
        sa.column("token_version", sa.Integer()),
    )
    jobs = sa.table(
        "background_jobs",
        sa.column("id", sa.Uuid()),
        sa.column("user_id", sa.Uuid()),
        sa.column("job_type", sa.String()),
        sa.column("status", sa.String()),
        sa.column("progress", sa.Integer()),
        sa.column("payload", sa.JSON()),
        sa.column("result", sa.JSON()),
        sa.column("attempts", sa.Integer()),
        sa.column("max_attempts", sa.Integer()),
        sa.column("cancel_requested", sa.Boolean()),
    )
    return documents, jobs, users


async def _seed_0015_async(url: str, document_id, user_id, job_id) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    documents, jobs, users = _object_storage_tables()
    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                users.insert().values(
                    id=user_id,
                    email=f"{user_id}@example.com",
                    full_name="",
                    is_active=True,
                    is_admin=False,
                    failed_login_attempts=0,
                    token_version=1,
                )
            )
            await conn.execute(
                documents.insert().values(
                    id=document_id,
                    user_id=user_id,
                    kind="cv",
                    filename="cv.pdf",
                    mime="application/pdf",
                    size_bytes=3,
                    page_count=2,
                    status="ready",
                    error="",
                    extraction={
                        "pages": [
                            {
                                "index": 0,
                                "text": "hello",
                                "image_path": "/app/uploads/derived/x/page-0.png",
                            },
                            {"index": 1, "text": "", "image_path": None},
                        ]
                    },
                )
            )
            await conn.execute(
                jobs.insert().values(
                    id=job_id,
                    user_id=user_id,
                    job_type="data_export",
                    status="succeeded",
                    progress=100,
                    payload={},
                    result={
                        "export_path": "/app/uploads/exports/x.zip",
                        "filename": "x.zip",
                    },
                    attempts=1,
                    max_attempts=1,
                    cancel_requested=False,
                )
            )
    finally:
        await engine.dispose()


async def _assert_0015_async(url: str, document_id, user_id, job_id) -> None:
    import sqlalchemy as sa
    from sqlalchemy.ext.asyncio import create_async_engine

    documents, jobs, _users = _object_storage_tables()
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            row = (
                (
                    await conn.execute(
                        sa.select(documents.c.object_key, documents.c.extraction).where(
                            documents.c.id == document_id
                        )
                    )
                )
                .mappings()
                .one()
            )
            result: dict = (
                await conn.execute(sa.select(jobs.c.result).where(jobs.c.id == job_id))
            ).scalar_one()
    finally:
        await engine.dispose()
    # 0015 is DDL-only: keys/extraction/export paths are rewritten by
    # migrate-objects --backfill-db after a clean verify, never by upgrade.
    assert row["object_key"] is None
    assert row["extraction"]["pages"][0]["image_path"] == "/app/uploads/derived/x/page-0.png"
    assert row["extraction"]["pages"][1]["image_path"] is None
    assert result["export_path"] == "/app/uploads/exports/x.zip"
    assert result["filename"] == "x.zip"


def test_0015_adds_object_key_without_data_backfill_on_postgres(tmp_path, monkeypatch):
    import asyncio
    import uuid

    from sqlalchemy.engine import make_url

    from app.core.config import settings

    base = make_url(settings.database_url)
    if base.get_backend_name() != "postgresql":
        import pytest

        pytest.skip("postgres lane only")
    name = f"career_mig0015_{uuid_seed()}"
    admin = base.set(database="postgres").render_as_string(hide_password=False)
    temp = base.set(database=name).render_as_string(hide_password=False)
    document_id = uuid.uuid4()
    user_id = uuid.uuid4()
    job_id = uuid.uuid4()
    asyncio.run(_pg_admin(admin, f'CREATE DATABASE "{name}"'))
    try:
        monkeypatch.setenv("CAREER_DATABASE_URL", temp)
        monkeypatch.setattr(settings, "database_url", temp, raising=False)
        config = _configured()
        command.upgrade(config, "0014")
        asyncio.run(_seed_0015_async(temp, document_id, user_id, job_id))
        command.upgrade(config, "head")
        asyncio.run(_assert_0015_async(temp, document_id, user_id, job_id))
        command.downgrade(config, "0014")
        command.upgrade(config, "head")
        asyncio.run(_assert_0015_async(temp, document_id, user_id, job_id))
    finally:
        asyncio.run(_pg_drop(admin, name))


def test_0017_adds_mount_columns_without_backfill_on_sqlite(tmp_path, monkeypatch):
    """ADR-0071: the operator-feeder provenance columns are additive and
    nullable; existing sources keep NULL (no backfill, no rewrite)."""
    import sqlite3

    from app.core.config import settings

    db_url = f"sqlite+aiosqlite:///{tmp_path / 'mount-cols.db'}"
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = _configured()
    command.upgrade(config, "0016")
    path = tmp_path / "mount-cols.db"
    con = sqlite3.connect(path)
    con.execute(
        "INSERT INTO extension_sources (origin, subpath, kind, descriptor, candidates, "
        "secrets, status, consecutive_failures, error, id) VALUES "
        "('https://git.example.com/x/y', '', 'git', '{}', '[]', '{}', 'ok', 0, '', ?)",
        ("0" * 32,),
    )
    con.commit()
    con.close()
    command.upgrade(config, "head")
    con = sqlite3.connect(path)
    try:
        cols = {row[1] for row in con.execute("PRAGMA table_info(extension_sources)")}
        assert {"mount_key", "mount_path"} <= cols
        assert con.execute(
            "SELECT mount_key, mount_path FROM extension_sources WHERE id = ?",
            ("0" * 32,),
        ).fetchone() == (None, None)
        indexes = {row[1] for row in con.execute("PRAGMA index_list(extension_sources)")}
        assert "ix_extension_sources_mount_key" in indexes
    finally:
        con.close()


def test_0018_adds_seed_provider_tables_without_backfill_on_sqlite(tmp_path, monkeypatch):
    """Plan 218: the seed-provider lane is additive — new tables, nullable
    pointers, a defaulted ``support_status`` and a widened schedule vocabulary;
    existing schedule rows survive the CHECK rebuild."""
    import sqlite3

    from app.core.config import settings

    db_url = f"sqlite+aiosqlite:///{tmp_path / 'seed-providers.db'}"
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = _configured()
    command.upgrade(config, "0017")

    path = tmp_path / "seed-providers.db"
    con = sqlite3.connect(path)
    con.execute(
        "INSERT INTO schedules (id, kind, task, trigger, payload, payload_hash, enabled, "
        "consecutive_failures, misfire_policy, error, created_at, updated_at) VALUES "
        "(?, 'user_autopilot', 'autopilot_run', '{}', '{}', 'h', 1, 0, 'asap', '', "
        "'2026-11-24 00:00:00', '2026-11-24 00:00:00')",
        ("1" * 32,),
    )
    con.execute(
        "INSERT INTO job_sources (id, key, connector_key, kind, last_status, config, secrets, "
        "enabled, sync_state, query_mode, query_batch_size, error, created_at, updated_at) "
        "VALUES (?, 'legacy', 'rss', 'posting', 'ok', '{}', '{}', 1, '{}', 'static', 2, '', "
        "'2026-11-24 00:00:00', '2026-11-24 00:00:00')",
        ("2" * 32,),
    )
    con.commit()
    con.close()

    command.upgrade(config, "head")

    con = sqlite3.connect(path)
    try:
        tables = {
            row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert {
            "seed_sources",
            "seed_source_versions",
            "seed_sync_runs",
            "seed_import_runs",
            "seed_import_run_items",
            "seed_item_provenance",
            "seed_deferred_refs",
            "job_source_presets",
            "provider_endpoints",
            "provider_subscriptions",
            "source_prefs",
            "migration_archive",
        } <= tables
        assert con.execute("SELECT kind FROM schedules WHERE id = ?", ("1" * 32,)).fetchone() == (
            "user_autopilot",
        )
        assert con.execute(
            "SELECT support_status FROM job_sources WHERE key = 'legacy'"
        ).fetchone() == ("supported",)
        assert con.execute(
            "SELECT seed_source_id, seed_item_key, applied_version_id "
            "FROM job_sources WHERE key = 'legacy'"
        ).fetchone() == (None, None, None)
        con.execute(
            "INSERT INTO schedules (id, kind, task, trigger, payload, payload_hash, enabled, "
            "consecutive_failures, misfire_policy, error, created_at, updated_at) VALUES "
            "(?, 'system_provider_sync', 'provider_sync', '{}', '{}', 'h', 1, 0, 'asap', '', "
            "'2026-11-24 00:00:00', '2026-11-24 00:00:00')",
            ("3" * 32,),
        )
        con.commit()
        con.execute("DELETE FROM schedules WHERE id = ?", ("3" * 32,))
        con.commit()
    finally:
        con.close()

    command.downgrade(config, "0017")

    con = sqlite3.connect(path)
    try:
        tables = {
            row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert (
            not {
                "seed_sources",
                "seed_source_versions",
                "job_source_presets",
                "provider_endpoints",
                "provider_subscriptions",
                "source_prefs",
                "migration_archive",
            }
            & tables
        )
        cols = {row[1] for row in con.execute("PRAGMA table_info(job_sources)")}
        assert (
            not {"seed_source_id", "seed_item_key", "applied_version_id", "support_status"} & cols
        )
        assert con.execute("SELECT kind FROM schedules WHERE id = ?", ("1" * 32,)).fetchone() == (
            "user_autopilot",
        )
    finally:
        con.close()


def _legacy_catalog_value() -> dict:
    return {
        "catalogs": [
            {
                "id": "legacy-one",
                "name": "Legacy One",
                "license": "CC-BY-4.0",
                "updatedAt": "2026-11-20T00:00:00Z",
                "revision": 1,
                "presets": [
                    {
                        "slug": "acme",
                        "name": "Acme",
                        "connectorKey": "recruitee",
                        "provider": "Recruitee",
                        "category": "ats",
                        "config": {"company": "acme"},
                        "country": "GR",
                        "openings": 3,
                        "verifiedAt": "2026-11-20",
                    }
                ],
                "providers": [
                    {
                        "id": "recruitee-offers",
                        "connectorKey": "recruitee",
                        "label": "Recruitee offers",
                        "urlTemplate": "https://acme.recruitee.com/api/offers/",
                        "countries": ["GR"],
                        "docsUrl": "https://docs.recruitee.com/",
                    }
                ],
            }
        ]
    }


def test_0019_folds_legacy_catalogs_on_sqlite(tmp_path, monkeypatch):
    import json
    import sqlite3
    import uuid

    from app.core.config import settings

    path = tmp_path / "legacy-catalogs.db"
    db_url = f"sqlite+aiosqlite:///{path}"
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = _configured()
    command.upgrade(config, "0018")
    value = _legacy_catalog_value()
    con = sqlite3.connect(path)
    con.execute(
        "INSERT INTO app_settings (id, key, value, description, created_at, updated_at) "
        "VALUES (?, 'posting.sources.catalogs', ?, 'legacy', "
        "'2026-11-20 00:00:00', '2026-11-20 00:00:00')",
        (uuid.uuid4().hex, json.dumps(value)),
    )
    con.commit()
    con.close()

    command.upgrade(config, "head")
    con = sqlite3.connect(path)
    try:
        source = con.execute(
            "SELECT kind, priority, enabled, current_version_id FROM seed_sources "
            "WHERE uri = 'migrated://legacy-one'"
        ).fetchone()
        assert source is not None
        assert source[0] == "file" and source[1] == 90 and source[2] == 1
        assert source[3] is not None
        version = con.execute(
            "SELECT status, pack_version, manifest FROM seed_source_versions"
        ).fetchone()
        assert version[0] == "approved" and version[1] == "0.0.1"
        manifest = json.loads(version[2])
        assert manifest["id"] == "legacy-legacy-one"
        assert len(manifest["item_files"]) == 2
        preset = con.execute(
            "SELECT seed_key, enabled, state, country FROM job_source_presets"
        ).fetchone()
        assert preset == ("ats-preset:acme", 1, "active", "GR")
        endpoint = con.execute("SELECT seed_key, server, path FROM provider_endpoints").fetchone()
        assert endpoint == (
            "endpoint:recruitee-offers",
            "https://acme.recruitee.com",
            "/api/offers/",
        )
        assert con.execute("SELECT count(*) FROM seed_item_provenance").fetchone()[0] == 2
        keys = {row[0] for row in con.execute("SELECT key FROM migration_archive").fetchall()}
        assert "posting.sources.catalogs" in keys
        assert "legacy-catalog:legacy-one" in keys
        assert any(key.startswith("seed-pack:") for key in keys)
        assert (
            con.execute(
                "SELECT count(*) FROM app_settings WHERE key = 'posting.sources.catalogs'"
            ).fetchone()[0]
            == 0
        )
    finally:
        con.close()

    command.downgrade(config, "0018")
    con = sqlite3.connect(path)
    try:
        raw = con.execute(
            "SELECT value, description FROM app_settings WHERE key = 'posting.sources.catalogs'"
        ).fetchone()
        assert raw is not None and raw[1] == "legacy"
        assert json.loads(raw[0]) == value
        assert con.execute("SELECT count(*) FROM seed_sources").fetchone()[0] == 0
        assert con.execute("SELECT count(*) FROM job_source_presets").fetchone()[0] == 0
        assert con.execute("SELECT count(*) FROM provider_endpoints").fetchone()[0] == 0
        assert con.execute("SELECT count(*) FROM migration_archive").fetchone()[0] == 0
    finally:
        con.close()


def test_0019_quarantines_an_invalid_catalog_on_sqlite(tmp_path, monkeypatch):
    import json
    import sqlite3
    import uuid

    from app.core.config import settings

    path = tmp_path / "legacy-invalid.db"
    db_url = f"sqlite+aiosqlite:///{path}"
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = _configured()
    command.upgrade(config, "0018")
    con = sqlite3.connect(path)
    con.execute(
        "INSERT INTO app_settings (id, key, value, description, created_at, updated_at) "
        "VALUES (?, 'posting.sources.catalogs', ?, NULL, "
        "'2026-11-20 00:00:00', '2026-11-20 00:00:00')",
        (
            uuid.uuid4().hex,
            json.dumps({"catalogs": [{"id": "broken", "presets": [{"slug": "Bad Slug"}]}]}),
        ),
    )
    con.commit()
    con.close()
    command.upgrade(config, "head")
    con = sqlite3.connect(path)
    try:
        source = con.execute(
            "SELECT enabled FROM seed_sources WHERE uri = 'migrated://broken'"
        ).fetchone()
        assert source == (0,)
        status = con.execute("SELECT status, reason FROM seed_source_versions").fetchone()
        assert status[0] == "rejected" and "InvalidCatalog" in status[1]
        assert con.execute("SELECT count(*) FROM job_source_presets").fetchone()[0] == 0
    finally:
        con.close()


def test_0020_drops_the_bundled_provider_on_sqlite(tmp_path, monkeypatch):
    import sqlite3
    import uuid

    from app.core.config import settings

    path = tmp_path / "drop-bundled.db"
    db_url = f"sqlite+aiosqlite:///{path}"
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = _configured()
    command.upgrade(config, "0019")

    source_id = uuid.uuid4().hex
    version_id = uuid.uuid4().hex

    def add_bundled_source(con: sqlite3.Connection) -> None:
        con.execute(
            "INSERT INTO seed_sources (id, name, kind, uri, ref_spec, subpath, priority, "
            "scope, trust_tier, refresh_minutes, enabled, last_error, policy, "
            "created_at, updated_at) VALUES (?, 'Bundled presets', 'bundled', '', '', '', "
            "0, 'system', 'local', 0, 1, '', '{}', "
            "'2026-11-25 00:00:00', '2026-11-25 00:00:00')",
            (source_id,),
        )

    con = sqlite3.connect(path)
    add_bundled_source(con)
    con.execute(
        "INSERT INTO seed_source_versions (id, source_id, commit_sha, etag, digest, manifest, "
        "pack_version, schema_version, status, reason, contract_version, created_at, updated_at) "
        "VALUES (?, ?, '', '', ?, '{}', '1.0.0', '1.0', 'approved', '', '1.0', "
        "'2026-11-25 00:00:00', '2026-11-25 00:00:00')",
        (version_id, source_id, f"sha256:{'a' * 64}"),
    )
    con.execute(
        "INSERT INTO job_source_presets (id, scope_key, seed_key, slug, name, connector_key, "
        "platform, category, countries, regions, worldwide, languages, work_modes, config, "
        "enabled, state, seed_source_version_id, created_at, updated_at) VALUES (?, 'system', "
        "'ats-preset:acme', 'acme', 'Acme', 'recruitee', 'Recruitee', 'ats', '[]', '[]', 0, "
        "'[]', '[]', '{}', 1, 'active', ?, '2026-11-25 00:00:00', '2026-11-25 00:00:00')",
        (uuid.uuid4().hex, version_id),
    )
    con.execute(
        "INSERT INTO seed_item_provenance (id, entity_type, entity_id, source_version_id, "
        "seed_key, content_hash, state, user_modified, created_at, updated_at) VALUES (?, "
        "'job_source_preset', ?, ?, 'ats-preset:acme', ?, 'active', 0, "
        "'2026-11-25 00:00:00', '2026-11-25 00:00:00')",
        (uuid.uuid4().hex, uuid.uuid4().hex, version_id, "b" * 64),
    )
    con.commit()
    con.close()

    command.upgrade(config, "head")
    con = sqlite3.connect(path)
    try:
        assert con.execute("SELECT count(*) FROM seed_sources").fetchone()[0] == 0
        assert con.execute("SELECT count(*) FROM seed_source_versions").fetchone()[0] == 0
        assert con.execute("SELECT count(*) FROM job_source_presets").fetchone()[0] == 0
        assert con.execute("SELECT count(*) FROM seed_item_provenance").fetchone()[0] == 0
        try:
            add_bundled_source(con)
        except sqlite3.IntegrityError:
            pass
        else:  # pragma: no cover - the narrowed check must refuse the kind
            raise AssertionError("the kind check still accepts bundled")
    finally:
        con.close()

    command.downgrade(config, "0019")
    con = sqlite3.connect(path)
    try:
        add_bundled_source(con)
        con.commit()
    finally:
        con.close()


def test_0021_backfills_catalog_seed_keys_and_downgrades(tmp_path, monkeypatch):
    import sqlite3
    import uuid

    from app.core.config import settings

    path = tmp_path / "catalog-identity.db"
    db_url = f"sqlite+aiosqlite:///{path}"
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = _configured()
    command.upgrade(config, "0020")

    family_id = uuid.uuid4().hex
    job_id = uuid.uuid4().hex
    con = sqlite3.connect(path)
    con.execute(
        "INSERT INTO job_families (id, key, label, path, level, description) "
        "VALUES (?, 'technology', 'Technology', 'technology', 0, '')",
        (family_id,),
    )
    con.execute(
        "INSERT INTO jobs (id, code, title, family_id, short_description, status, source, "
        "attributes, links) VALUES (?, 'data-analyst', 'Data Analyst', ?, '', 'published', "
        "'seed', '{}', '[]')",
        (job_id, family_id),
    )
    con.execute(
        "INSERT INTO job_relations (id, from_job_id, to_job_id, relation_type, weight, "
        "rationale, source, confidence) VALUES (?, ?, ?, 'similar_to', 0.5, '', 'seed', 1.0)",
        (uuid.uuid4().hex, job_id, job_id),
    )
    con.execute(
        "INSERT INTO skills (id, key, label, category, description, level_anchors, aliases, "
        "status, origin) VALUES (?, 'programming', 'Programming', 'technical', '', '[]', "
        "'[]', 'active', 'bank')",
        (uuid.uuid4().hex,),
    )
    con.execute(
        "INSERT INTO interest_tags (id, key, label, category, description, deprecated) "
        "VALUES (?, 'science-physics', 'Physics', 'science', '', 0)",
        (uuid.uuid4().hex,),
    )
    con.execute(
        "INSERT INTO career_paths (id, job_id, title, description, source, status) "
        "VALUES (?, ?, 'The quantitative route', '', 'seed', 'published')",
        (uuid.uuid4().hex, job_id),
    )
    con.commit()
    con.close()

    command.upgrade(config, "head")
    con = sqlite3.connect(path)
    try:
        assert con.execute("SELECT seed_key, status FROM job_families").fetchone() == (
            "job-family:technology",
            "published",
        )
        assert con.execute("SELECT seed_key FROM jobs").fetchone() == ("job-type:data-analyst",)
        assert con.execute("SELECT seed_key FROM job_relations").fetchone() == (
            "job-relation:data-analyst/data-analyst/similar-to",
        )
        assert con.execute("SELECT seed_key FROM skills").fetchone() == ("skill:programming",)
        assert con.execute("SELECT seed_key FROM interest_tags").fetchone() == (
            "interest:science-physics",
        )
        assert con.execute("SELECT seed_key FROM career_paths").fetchone() == (
            "career-path:data-analyst/the-quantitative-route",
        )
        try:
            con.execute(
                "INSERT INTO job_families (id, key, label, path, level, description, seed_key) "
                "VALUES (?, 'other', 'Other', 'other', 0, '', 'job-family:technology')",
                (uuid.uuid4().hex,),
            )
        except sqlite3.IntegrityError:
            pass
        else:  # pragma: no cover - the unique partial index must refuse it
            raise AssertionError("duplicate seed_key was accepted")
        con.execute("UPDATE career_paths SET status = 'retired'")
        con.commit()
    finally:
        con.close()

    command.downgrade(config, "0020")
    con = sqlite3.connect(path)
    try:
        columns = {row[1] for row in con.execute("PRAGMA table_info(job_families)")}
        assert "seed_key" not in columns and "status" not in columns
        assert "seed_key" not in {row[1] for row in con.execute("PRAGMA table_info(jobs)")}
        assert con.execute("SELECT status FROM career_paths").fetchone() == ("published",)
        try:
            con.execute(
                "INSERT INTO seed_import_run_items (id, run_id, entity_type, seed_key, action, "
                "detail) VALUES (?, ?, 'job_type', 'job-type:x', 'delete', '{}')",
                (uuid.uuid4().hex, uuid.uuid4().hex),
            )
        except sqlite3.IntegrityError:
            pass
        else:  # pragma: no cover - the restored CHECK must refuse `delete`
            raise AssertionError("downgrade kept the delete action")
    finally:
        con.close()


async def _seed_legacy_setting_pg(url: str, value: dict) -> None:
    import uuid

    import sqlalchemy as sa
    from sqlalchemy.dialects.postgresql import JSONB
    from sqlalchemy.ext.asyncio import create_async_engine

    table = sa.table(
        "app_settings",
        sa.column("id", sa.Uuid()),
        sa.column("key", sa.String()),
        sa.column("value", JSONB),
        sa.column("description", sa.String()),
    )
    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                table.insert().values(
                    id=uuid.uuid4(),
                    key="posting.sources.catalogs",
                    value=value,
                    description="legacy",
                )
            )
    finally:
        await engine.dispose()


async def _assert_0019_pg(url: str) -> None:
    import sqlalchemy as sa
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            source = (
                await conn.execute(
                    sa.text(
                        "SELECT kind, priority, enabled, current_version_id FROM seed_sources "
                        "WHERE uri = 'migrated://legacy-one'"
                    )
                )
            ).first()
            assert source is not None
            assert (source[0], source[1], source[2]) == ("file", 90, True)
            assert source[3] is not None
            version = (
                await conn.execute(sa.text("SELECT status, pack_version FROM seed_source_versions"))
            ).first()
            assert version == ("approved", "0.0.1")
            preset = (
                await conn.execute(
                    sa.text("SELECT seed_key, enabled, state, country FROM job_source_presets")
                )
            ).first()
            assert preset == ("ats-preset:acme", True, "active", "GR")
            endpoint = (
                await conn.execute(sa.text("SELECT seed_key, server, path FROM provider_endpoints"))
            ).first()
            assert endpoint[0] == "endpoint:recruitee-offers"
            assert endpoint[1] == "https://acme.recruitee.com"
    finally:
        await engine.dispose()


async def _assert_0019_restored_pg(url: str, expected: dict) -> None:
    import sqlalchemy as sa
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            row = (
                await conn.execute(
                    sa.text(
                        "SELECT value, description FROM app_settings "
                        "WHERE key = 'posting.sources.catalogs'"
                    )
                )
            ).first()
            assert row is not None and row[1] == "legacy"
            assert row[0] == expected
            count = (await conn.execute(sa.text("SELECT count(*) FROM seed_sources"))).scalar_one()
            assert count == 0
    finally:
        await engine.dispose()


def test_0019_folds_legacy_catalogs_on_postgres(tmp_path, monkeypatch):
    import asyncio

    import pytest
    from sqlalchemy.engine import make_url

    from app.core.config import settings

    base = make_url(settings.database_url)
    if base.get_backend_name() != "postgresql":
        pytest.skip("postgres lane only")
    name = f"career_mig0019_{uuid_seed()}"
    admin = base.set(database="postgres").render_as_string(hide_password=False)
    temp = base.set(database=name).render_as_string(hide_password=False)
    value = _legacy_catalog_value()
    asyncio.run(_pg_admin(admin, f'CREATE DATABASE "{name}"'))
    try:
        monkeypatch.setenv("CAREER_DATABASE_URL", temp)
        monkeypatch.setattr(settings, "database_url", temp, raising=False)
        config = _configured()
        command.upgrade(config, "0018")
        asyncio.run(_seed_legacy_setting_pg(temp, value))
        command.upgrade(config, "head")
        asyncio.run(_assert_0019_pg(temp))
        command.downgrade(config, "0018")
        asyncio.run(_assert_0019_restored_pg(temp, value))
    finally:
        asyncio.run(_pg_drop(admin, name))


_0022_PROMPT = (
    "A friend asks you to help organize a big local charity event. "
    "Which role do you quietly hope for?"
)


def _seed_0022_sqlite(con) -> None:
    import uuid

    con.execute(
        'INSERT INTO metric_dimensions (id, key, label, "group", description, scale, '
        "reverse_score, sources, consumers) VALUES (?, 'interest.social', 'Social', "
        "'interest', '', 'scalar', 0, '[]', '[]')",
        (uuid.uuid4().hex,),
    )
    con.execute(
        'INSERT INTO metric_dimensions (id, key, label, "group", description, scale, '
        "reverse_score, sources, consumers) VALUES (?, 'custom.metric', 'Custom', "
        "'interest', '', 'scalar', 0, '[]', '[]')",
        (uuid.uuid4().hex,),
    )
    con.execute(
        "INSERT INTO assessment_questions (id, phase, kind, prompt, help, options, "
        "audience_stages, source, status, sort_index) VALUES (?, 2, 'scenario_mcq', ?, '', "
        "'[]', '[]', 'bank', 'active', 1)",
        (uuid.uuid4().hex, _0022_PROMPT),
    )
    con.execute(
        "INSERT INTO assessment_questions (id, phase, kind, prompt, help, options, "
        "audience_stages, source, status, sort_index) VALUES (?, 2, 'scenario_mcq', ?, '', "
        "'[]', '[]', 'bank', 'active', 2)",
        (uuid.uuid4().hex, _0022_PROMPT + " (edited)"),
    )
    con.execute(
        "INSERT INTO assessment_templates (id, key, version, title, description, author_key, "
        "source, visibility, audience_stages, language, schema_version, content_hash, status, "
        "retired, content) VALUES (?, 'riasec-interest-battery', 1, 'RIASEC', '', 'bank', "
        "'bank', 'private', '[]', 'en', 1, 'abc', 'published', 0, '{}')",
        (uuid.uuid4().hex,),
    )
    con.execute(
        "INSERT INTO assessment_templates (id, key, version, title, description, author_key, "
        "source, visibility, audience_stages, language, schema_version, content_hash, status, "
        "retired, content) VALUES (?, 'riasec-interest-battery', 1, 'Mine', '', 'user-1', "
        "'user', 'private', '[]', 'en', 1, 'abc', 'draft', 0, '{}')",
        (uuid.uuid4().hex,),
    )
    for key, version, author in (
        ("ats-classic", 2, "bank"),
        ("ats-classic", 2, "user-1"),
    ):
        con.execute(
            "INSERT INTO cv_templates (id, key, version, title, description, author_key, "
            "source, visibility, language, page_size, ats_safe, schema_version, content_hash, "
            "status, content) VALUES (?, ?, ?, 'ATS', '', ?, 'bank', 'private', 'en', 'a4', "
            "1, 1, 'abc', 'published', '{}')",
            (uuid.uuid4().hex, key, version, author),
        )
    con.execute(
        "INSERT INTO ai_skill_packs (id, key, version, title, task, instructions, status, "
        "author_key, content_hash) VALUES (?, 'interview-prep-style', 1, 'Style', "
        "'interview_turn', 'Be specific.', 'published', 'bank', 'abc')",
        (uuid.uuid4().hex,),
    )
    con.commit()


def test_0022_backfills_bank_identity_and_downgrades(tmp_path, monkeypatch):
    import sqlite3

    from app.core.config import settings

    path = tmp_path / "bank-identity.db"
    db_url = f"sqlite+aiosqlite:///{path}"
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = _configured()
    command.upgrade(config, "0021")

    con = sqlite3.connect(path)
    try:
        _seed_0022_sqlite(con)
    finally:
        con.close()

    command.upgrade(config, "head")
    con = sqlite3.connect(path)
    try:
        assert con.execute(
            "SELECT seed_key, status FROM metric_dimensions WHERE key = 'interest.social'"
        ).fetchone() == ("metric-dimension:interest.social", "published")
        assert con.execute(
            "SELECT seed_key FROM metric_dimensions WHERE key = 'custom.metric'"
        ).fetchone() == (None,)
        assert tuple(
            con.execute("SELECT seed_key FROM assessment_questions ORDER BY sort_index").fetchall()
        ) == (("assessment-question:charity-event-role",), (None,))
        assert con.execute(
            "SELECT seed_key FROM assessment_templates WHERE author_key = 'bank'"
        ).fetchone() == ("assessment-template:riasec-interest-battery/v1",)
        assert con.execute(
            "SELECT seed_key FROM assessment_templates WHERE author_key = 'user-1'"
        ).fetchone() == (None,)
        assert con.execute(
            "SELECT seed_key FROM cv_templates WHERE author_key = 'bank'"
        ).fetchone() == ("cv-template:ats-classic/v2",)
        assert con.execute(
            "SELECT seed_key FROM cv_templates WHERE author_key = 'user-1'"
        ).fetchone() == (None,)
        assert con.execute("SELECT seed_key FROM ai_skill_packs").fetchone() == (
            "skill-pack:interview-prep-style/v1",
        )

        anchors = con.execute(
            "SELECT category, letter, status, seed_key FROM metric_category_anchors "
            "ORDER BY category"
        ).fetchall()
        assert len(anchors) == 14
        assert ("science", "investigative", "published", "interest-category:science") in anchors
        assert all(
            letter
            in {
                "realistic",
                "investigative",
                "artistic",
                "social",
                "enterprising",
                "conventional",
            }
            for _category, letter, _status, _seed_key in anchors
        )

        import uuid

        try:
            con.execute(
                'INSERT INTO metric_dimensions (id, key, label, "group", description, '
                "scale, reverse_score, sources, consumers, seed_key) VALUES (?, 'other', "
                "'Other', 'interest', '', 'scalar', 0, '[]', '[]', "
                "'metric-dimension:interest.social')",
                (uuid.uuid4().hex,),
            )
        except sqlite3.IntegrityError:
            pass
        else:  # pragma: no cover - the unique partial index must refuse it
            raise AssertionError("duplicate seed_key was accepted")
    finally:
        con.close()

    command.downgrade(config, "0021")
    con = sqlite3.connect(path)
    try:
        assert not {"seed_key"} & {
            row[1] for row in con.execute("PRAGMA table_info(metric_dimensions)")
        }
        assert not {"status"} & {
            row[1] for row in con.execute("PRAGMA table_info(metric_dimensions)")
        }
        for table in (
            "assessment_questions",
            "assessment_templates",
            "cv_templates",
            "metric_dimensions",
            "ai_skill_packs",
        ):
            assert "seed_key" not in {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
        assert con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table' "
            "AND name = 'metric_category_anchors'"
        ).fetchone() == (0,)
    finally:
        con.close()

    command.upgrade(config, "head")
    con = sqlite3.connect(path)
    try:
        assert con.execute(
            "SELECT seed_key FROM metric_dimensions WHERE key = 'interest.social'"
        ).fetchone() == ("metric-dimension:interest.social",)
    finally:
        con.close()


async def _seed_0022_pg(url: str) -> None:
    import uuid

    import sqlalchemy as sa
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                sa.text(
                    'INSERT INTO metric_dimensions (id, key, label, "group", description, '
                    "scale, reverse_score, sources, consumers) VALUES (:id, 'interest.social', "
                    "'Social', 'interest', '', 'scalar', false, '[]'::jsonb, '[]'::jsonb)"
                ),
                {"id": uuid.uuid4()},
            )
            await conn.execute(
                sa.text(
                    "INSERT INTO assessment_questions (id, phase, kind, prompt, help, options, "
                    "audience_stages, source, status, sort_index) VALUES (:id, 2, "
                    "'scenario_mcq', :prompt, '', '[]'::jsonb, '[]'::jsonb, 'bank', 'active', 1)"
                ),
                {"id": uuid.uuid4(), "prompt": _0022_PROMPT},
            )
            await conn.execute(
                sa.text(
                    "INSERT INTO cv_templates (id, key, version, title, description, author_key, "
                    "source, visibility, language, page_size, ats_safe, schema_version, "
                    "content_hash, status, content) VALUES (:id, 'ats-classic', 2, 'ATS', '', "
                    "'bank', 'bank', 'private', 'en', 'a4', true, 1, 'abc', 'published', "
                    "'{}'::jsonb)"
                ),
                {"id": uuid.uuid4()},
            )
    finally:
        await engine.dispose()


async def _assert_0022_pg(url: str) -> None:
    import sqlalchemy as sa
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            assert (
                await conn.execute(
                    sa.text(
                        "SELECT seed_key, status FROM metric_dimensions "
                        "WHERE key = 'interest.social'"
                    )
                )
            ).one() == ("metric-dimension:interest.social", "published")
            assert (
                await conn.execute(sa.text("SELECT seed_key FROM assessment_questions"))
            ).scalar_one() == "assessment-question:charity-event-role"
            assert (
                await conn.execute(sa.text("SELECT seed_key FROM cv_templates"))
            ).scalar_one() == "cv-template:ats-classic/v2"
            assert (
                await conn.execute(sa.text("SELECT count(*) FROM metric_category_anchors"))
            ).scalar_one() == 14
    finally:
        await engine.dispose()


async def _assert_0022_downgraded_pg(url: str) -> None:
    import sqlalchemy as sa
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            for table in (
                "assessment_questions",
                "assessment_templates",
                "cv_templates",
                "metric_dimensions",
                "ai_skill_packs",
            ):
                columns = set(
                    (
                        await conn.execute(
                            sa.text(
                                "SELECT column_name FROM information_schema.columns "
                                "WHERE table_name = :table"
                            ),
                            {"table": table},
                        )
                    ).scalars()
                )
                assert "seed_key" not in columns
            metric_columns = set(
                (
                    await conn.execute(
                        sa.text(
                            "SELECT column_name FROM information_schema.columns "
                            "WHERE table_name = 'metric_dimensions'"
                        )
                    )
                ).scalars()
            )
            assert "status" not in metric_columns
            exists = (
                await conn.execute(
                    sa.text(
                        "SELECT count(*) FROM information_schema.tables "
                        "WHERE table_name = 'metric_category_anchors'"
                    )
                )
            ).scalar_one()
            assert exists == 0
    finally:
        await engine.dispose()


def test_0022_backfills_bank_identity_on_postgres(tmp_path, monkeypatch):
    import asyncio

    import pytest
    from sqlalchemy.engine import make_url

    from app.core.config import settings

    base = make_url(settings.database_url)
    if base.get_backend_name() != "postgresql":
        pytest.skip("postgres lane only")
    name = f"career_mig0022_{uuid_seed()}"
    admin = base.set(database="postgres").render_as_string(hide_password=False)
    temp = base.set(database=name).render_as_string(hide_password=False)
    asyncio.run(_pg_admin(admin, f'CREATE DATABASE "{name}"'))
    try:
        monkeypatch.setenv("CAREER_DATABASE_URL", temp)
        monkeypatch.setattr(settings, "database_url", temp, raising=False)
        config = _configured()
        command.upgrade(config, "0021")
        asyncio.run(_seed_0022_pg(temp))
        command.upgrade(config, "head")
        asyncio.run(_assert_0022_pg(temp))
        command.downgrade(config, "0021")
        asyncio.run(_assert_0022_downgraded_pg(temp))
    finally:
        asyncio.run(_pg_drop(admin, name))
