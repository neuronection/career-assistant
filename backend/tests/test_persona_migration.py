"""Plan 87a T1: persona schema, migration round-trip, seeds and contracts.

Covers 0027/0028 up/down, the partial unique rules on both dialects, the
additive skill-pack backfill, seed idempotency (an admin edit survives), the
lifecycle/JSONB inventory rows and account-erasure cascades.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from tests.test_migrations import _configured, _pg_admin, _pg_drop, uuid_seed

REPO_ROOT = Path(__file__).resolve().parents[2]
PERSONA_TABLES = {
    "ai_personas",
    "ai_persona_drafts",
    "ai_persona_media_assets",
    "ai_persona_versions",
    "ai_persona_locales",
    "ai_persona_tool_rules",
    "ai_persona_skill_defaults",
    "ai_persona_defaults",
    "ai_skill_pack_locales",
}


def _sqlite_path(tmp_path: Path, name: str) -> tuple[Path, str]:
    path = tmp_path / name
    return path, f"sqlite+aiosqlite:///{path}"


def _sync_url(url: str) -> str:
    return url.replace("+aiosqlite", "").replace("+asyncpg", "+psycopg")


def _tables(path: Path) -> set[str]:
    con = sqlite3.connect(path)
    try:
        return {
            row[0]
            for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name NOT LIKE 'sqlite_%' AND name != 'alembic_version'"
            )
        }
    finally:
        con.close()


def _columns(path: Path, table: str) -> set[str]:
    con = sqlite3.connect(path)
    try:
        return {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
    finally:
        con.close()


def test_persona_migration_roundtrips_on_sqlite(tmp_path, monkeypatch):
    path, db_url = _sqlite_path(tmp_path, "personas.db")
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = _configured()

    from alembic import command

    command.upgrade(config, "0026")
    assert PERSONA_TABLES.isdisjoint(_tables(path))
    assert "persona_id" not in _columns(path, "chat_sessions")

    command.upgrade(config, "head")
    tables = _tables(path)
    assert tables >= PERSONA_TABLES
    assert {"avatar", "tags"} <= _columns(path, "ai_personas")
    assert {
        "asset_id",
        "sha256",
        "object_key",
        "thumb_object_key",
        "bytes",
        "thumb_width",
        "thumb_height",
        "thumb_bytes",
    } <= _columns(path, "ai_persona_media_assets")
    assert {"data", "thumb_data"}.isdisjoint(_columns(path, "ai_persona_media_assets"))
    assert {"persona_id", "persona_locale"} <= _columns(path, "chat_sessions")
    assert {
        "persona_version_id",
        "persona_locale",
        "persona_locale_id",
        "variable_snapshot",
        "bound_tool_keys",
    } <= _columns(path, "profile_proposals")
    assert {
        "persona_id",
        "persona_version_id",
        "persona_locale",
        "persona_locale_id",
        "prompt_hash",
        "skill_version_ids",
        "bound_tool_keys",
        "tool_policy_hash",
        "fallback_from",
        "fallback_to",
    } <= _columns(path, "ai_generations")
    assert {
        "scope",
        "user_id",
        "default_locale",
        "activation",
        "tool_keys",
        "variables_schema",
        "risk_class",
        "priority",
    } <= _columns(path, "ai_skill_packs")

    con = sqlite3.connect(path)
    try:
        assert con.execute("SELECT count(*) FROM ai_personas").fetchone()[0] == 3
        assert con.execute("SELECT avatar, tags FROM ai_personas").fetchall() == [(None, "[]")] * 3
        assert con.execute("SELECT count(*) FROM ai_persona_versions").fetchone()[0] == 3
        assert con.execute("SELECT count(*) FROM ai_persona_defaults").fetchone()[0] == 1
        assert con.execute("SELECT seed_key FROM ai_personas ORDER BY seed_key").fetchall() == [
            ("career-cv-editor",),
            ("career-general",),
            ("career-interview-coach",),
        ]
        default = con.execute(
            "SELECT p.seed_key FROM ai_persona_defaults d "
            "JOIN ai_personas p ON p.id = d.persona_id WHERE d.scope = 'system'"
        ).fetchone()
        assert default == ("career-general",)
    finally:
        con.close()

    command.downgrade(config, "0026")
    tables = _tables(path)
    assert PERSONA_TABLES.isdisjoint(tables)
    assert {"persona_id", "persona_locale"}.isdisjoint(_columns(path, "chat_sessions"))
    assert "persona_version_id" not in _columns(path, "profile_proposals")
    assert "prompt_hash" not in _columns(path, "ai_generations")
    assert "scope" not in _columns(path, "ai_skill_packs")

    command.upgrade(config, "head")
    assert _tables(path) >= PERSONA_TABLES


def _decode_json(value):
    return json.loads(value) if isinstance(value, str) else value


_LEGACY_PERSONA_ID = uuid.UUID("11111111-1111-1111-1111-111111111111")
_LEGACY_VERSION_1 = uuid.UUID("22222222-2222-2222-2222-222222222222")
_LEGACY_VERSION_2 = uuid.UUID("33333333-3333-3333-3333-333333333333")
_LEGACY_VERSION_3 = uuid.UUID("55555555-5555-5555-5555-555555555555")
_LEGACY_LOCALE_ID = uuid.UUID("44444444-4444-4444-4444-444444444444")


def _seed_legacy_0031(engine: sa.Engine) -> None:
    personas = sa.table(
        "ai_personas",
        sa.column("id", sa.Uuid()),
        sa.column("key", sa.String()),
        sa.column("seed_key", sa.String()),
        sa.column("scope", sa.String()),
        sa.column("user_id", sa.Uuid()),
        sa.column("name", sa.String()),
        sa.column("name_normalized", sa.String()),
        sa.column("description", sa.String()),
        sa.column("icon", sa.String()),
        sa.column("accent", sa.String()),
        sa.column("status", sa.String()),
    )
    versions = sa.table(
        "ai_persona_versions",
        sa.column("id", sa.Uuid()),
        sa.column("persona_id", sa.Uuid()),
        sa.column("version", sa.Integer()),
        sa.column("default_locale", sa.String()),
        sa.column("response_language", sa.String()),
        sa.column("prompt_template", sa.Text()),
        sa.column("content_hash", sa.String()),
        sa.column("published_at", sa.DateTime(timezone=True)),
    )
    locales = sa.table(
        "ai_persona_locales",
        sa.column("id", sa.Uuid()),
        sa.column("version_id", sa.Uuid()),
        sa.column("locale", sa.String()),
        sa.column("name", sa.String()),
        sa.column("description", sa.String()),
        sa.column("language_notes", sa.String()),
        sa.column("source_hash", sa.String()),
        sa.column("content_hash", sa.String()),
    )
    with engine.begin() as conn:
        conn.execute(
            personas.insert().values(
                id=_LEGACY_PERSONA_ID,
                key="legacy-guide",
                seed_key=None,
                scope="system",
                user_id=None,
                name="A" * 55,
                name_normalized="a" * 55,
                description="D" * 150,
                icon="mic",
                accent="teal",
                status="published",
            )
        )
        conn.execute(
            versions.insert().values(
                id=_LEGACY_VERSION_1,
                persona_id=_LEGACY_PERSONA_ID,
                version=1,
                default_locale="en-GB",
                response_language="auto",
                prompt_template="Base prompt",
                content_hash="a" * 64,
                published_at=datetime(2026, 12, 1, tzinfo=UTC),
            )
        )
        conn.execute(
            versions.insert().values(
                id=_LEGACY_VERSION_2,
                persona_id=_LEGACY_PERSONA_ID,
                version=2,
                default_locale="en-abcdefgh-abcdefg",
                response_language="en-US",
                prompt_template="Draft prompt",
                content_hash="b" * 64,
                published_at=None,
            )
        )
        conn.execute(
            versions.insert().values(
                id=_LEGACY_VERSION_3,
                persona_id=_LEGACY_PERSONA_ID,
                version=3,
                default_locale="en-GB",
                response_language="fr-FR",
                prompt_template="Shared locale prompt",
                content_hash="e" * 64,
                published_at=datetime(2026, 12, 2, tzinfo=UTC),
            )
        )
        conn.execute(
            locales.insert().values(
                id=_LEGACY_LOCALE_ID,
                version_id=_LEGACY_VERSION_1,
                locale="en",
                name="N" * 55,
                description="E" * 150,
                language_notes="L" * 480,
                source_hash="c" * 64,
                content_hash="d" * 64,
            )
        )


async def _assert_legacy_0031_normalized(engine: sa.Engine) -> None:
    personas = sa.table(
        "ai_personas",
        sa.column("id", sa.Uuid()),
        sa.column("key", sa.String()),
        sa.column("name", sa.String()),
        sa.column("description", sa.String()),
        sa.column("icon", sa.String()),
        sa.column("accent", sa.String()),
    )
    versions = sa.table(
        "ai_persona_versions",
        sa.column("id", sa.Uuid()),
        sa.column("default_locale", sa.String()),
        sa.column("response_language", sa.String()),
    )
    locales = sa.table(
        "ai_persona_locales",
        sa.column("id", sa.Uuid()),
        sa.column("locale", sa.String()),
        sa.column("name", sa.String()),
        sa.column("description", sa.String()),
        sa.column("language_notes", sa.String()),
    )
    drafts = sa.table(
        "ai_persona_drafts",
        sa.column("persona_id", sa.Uuid()),
        sa.column("revision", sa.Integer()),
        sa.column("version_id", sa.Uuid()),
        sa.column("name", sa.String()),
    )
    with engine.connect() as conn:
        row = conn.execute(
            sa.select(
                personas.c.name, personas.c.description, personas.c.icon, personas.c.accent
            ).where(personas.c.id == _LEGACY_PERSONA_ID)
        ).one()
        assert len(row.name) == 40
        assert len(row.description) == 120
        assert row.icon == "message-circle"
        assert row.accent == "ai"
        v2 = conn.execute(
            sa.select(versions.c.default_locale).where(versions.c.id == _LEGACY_VERSION_2)
        ).scalar_one()
        assert len(v2) <= 35
        locale = conn.execute(
            sa.select(locales.c.name, locales.c.description, locales.c.language_notes).where(
                locales.c.id == _LEGACY_LOCALE_ID
            )
        ).one()
        assert len(locale.name) == 40
        assert len(locale.description) == 120
        assert len(locale.language_notes) <= 500
        draft = conn.execute(
            sa.select(drafts.c.revision, drafts.c.version_id, drafts.c.name).where(
                drafts.c.persona_id == _LEGACY_PERSONA_ID
            )
        ).one()
        assert draft.revision == 1
        assert str(draft.version_id) == str(_LEGACY_VERSION_2)
        assert len(draft.name) == 40


def test_persona_draft_and_limits_migration_roundtrips_on_sqlite(tmp_path, monkeypatch):
    path, db_url = _sqlite_path(tmp_path, "persona-draft-limits.db")
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = _configured()
    from alembic import command

    command.upgrade(config, "0030")
    engine = sa.create_engine(_sync_url(db_url))
    try:
        _seed_legacy_0031(engine)
    finally:
        engine.dispose()
    command.upgrade(config, "head")
    engine = sa.create_engine(_sync_url(db_url))
    try:
        asyncio.run(_assert_legacy_0031_normalized(engine))
        assert "ai_persona_drafts" in _tables(path)
        con = sqlite3.connect(path)
        try:
            seeds = dict(
                con.execute(
                    "SELECT seed_key, icon FROM ai_personas WHERE seed_key IS NOT NULL"
                ).fetchall()
            )
            assert seeds == {
                "career-general": "sparkles",
                "career-interview-coach": "message-circle",
                "career-cv-editor": "book-open",
            }
        finally:
            con.close()
    finally:
        engine.dispose()
    command.downgrade(config, "0030")
    assert "ai_persona_drafts" not in _tables(path)
    engine = sa.create_engine(_sync_url(db_url))
    try:
        with engine.connect() as conn:
            default_locale = conn.execute(
                sa.text("SELECT default_locale FROM ai_persona_versions WHERE version = 2")
            ).scalar_one()
            assert len(default_locale) <= 20
            languages = dict(
                conn.execute(
                    sa.text(
                        "SELECT version, response_language FROM ai_persona_versions "
                        "WHERE version IN (1, 3)"
                    )
                ).fetchall()
            )
            assert languages == {1: "auto", 3: "fr-FR"}
    finally:
        engine.dispose()
    command.upgrade(config, "head")
    assert "ai_persona_drafts" in _tables(path)


def test_persona_draft_and_limits_migration_roundtrips_on_postgres(tmp_path, monkeypatch):
    base = make_url(settings.database_url)
    if base.get_backend_name() != "postgresql":
        pytest.skip("postgres lane only")
    name = f"career_persona_draft_{uuid_seed()}"
    admin = base.set(database="postgres").render_as_string(hide_password=False)
    temp = base.set(database=name).render_as_string(hide_password=False)
    asyncio.run(_pg_admin(admin, f'CREATE DATABASE "{name}"'))
    try:
        monkeypatch.setenv("CAREER_DATABASE_URL", temp)
        monkeypatch.setattr(settings, "database_url", temp, raising=False)
        config = _configured()
        from alembic import command

        command.upgrade(config, "0030")
        engine = sa.create_engine(_sync_url(temp))
        try:
            _seed_legacy_0031(engine)
        finally:
            engine.dispose()
        command.upgrade(config, "head")
        engine = sa.create_engine(_sync_url(temp))
        try:
            asyncio.run(_assert_legacy_0031_normalized(engine))
        finally:
            engine.dispose()
        command.downgrade(config, "0030")
        engine = sa.create_engine(_sync_url(temp))
        try:
            with engine.connect() as conn:
                assert "ai_persona_drafts" not in sa.inspect(conn).get_table_names()
                languages = dict(
                    conn.execute(
                        sa.text(
                            "SELECT version, response_language FROM ai_persona_versions "
                            "WHERE version IN (1, 3)"
                        )
                    ).fetchall()
                )
                assert languages == {1: "auto", 3: "fr-FR"}
        finally:
            engine.dispose()
    finally:
        asyncio.run(_pg_drop(admin, name))


def test_persona_media_tags_migration_roundtrips_on_sqlite(tmp_path, monkeypatch):
    path, db_url = _sqlite_path(tmp_path, "persona-media.db")
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = _configured()

    from alembic import command

    command.upgrade(config, "0029")
    assert {"avatar", "tags"}.isdisjoint(_columns(path, "ai_personas"))

    command.upgrade(config, "head")
    assert {"avatar", "tags"} <= _columns(path, "ai_personas")
    avatar = {"data_url": "data:image/png;base64,AAAA"}
    tags = [{"label": "Focus", "icon": "star"}]
    con = sqlite3.connect(path)
    try:
        assert con.execute("SELECT avatar, tags FROM ai_personas ORDER BY seed_key").fetchall() == [
            (None, "[]"),
            (None, "[]"),
            (None, "[]"),
        ]
        con.execute(
            "UPDATE ai_personas SET avatar = ?, tags = ? WHERE seed_key = 'career-general'",
            (json.dumps(avatar), json.dumps(tags)),
        )
        con.commit()
        persisted = con.execute(
            "SELECT avatar, tags FROM ai_personas WHERE seed_key = 'career-general'"
        ).fetchone()
        assert _decode_json(persisted[0]) == avatar
        assert _decode_json(persisted[1]) == tags
    finally:
        con.close()

    command.downgrade(config, "0029")
    assert {"avatar", "tags"}.isdisjoint(_columns(path, "ai_personas"))
    command.upgrade(config, "head")
    assert {"avatar", "tags"} <= _columns(path, "ai_personas")


def test_persona_media_tags_migration_roundtrips_on_postgres(tmp_path, monkeypatch):
    base = make_url(settings.database_url)
    if base.get_backend_name() != "postgresql":
        pytest.skip("postgres lane only")
    name = f"career_persona_media_{uuid_seed()}"
    admin = base.set(database="postgres").render_as_string(hide_password=False)
    temp = base.set(database=name).render_as_string(hide_password=False)
    asyncio.run(_pg_admin(admin, f'CREATE DATABASE "{name}"'))
    try:
        monkeypatch.setenv("CAREER_DATABASE_URL", temp)
        monkeypatch.setattr(settings, "database_url", temp, raising=False)
        config = _configured()

        from alembic import command

        command.upgrade(config, "0029")
        engine = sa.create_engine(_sync_url(temp))
        try:
            columns = {column["name"] for column in sa.inspect(engine).get_columns("ai_personas")}
            assert {"avatar", "tags"}.isdisjoint(columns)
        finally:
            engine.dispose()

        command.upgrade(config, "head")
        engine = sa.create_engine(_sync_url(temp))
        try:
            columns = {column["name"] for column in sa.inspect(engine).get_columns("ai_personas")}
            assert {"avatar", "tags"} <= columns
            avatar = {"data_url": "data:image/png;base64,AAAA"}
            tags = [{"label": "Focus", "icon": "star"}]
            with engine.begin() as conn:
                rows = conn.execute(
                    sa.text("SELECT avatar, tags FROM ai_personas ORDER BY seed_key")
                ).all()
                assert [(row[0], _decode_json(row[1])) for row in rows] == [
                    (None, []),
                    (None, []),
                    (None, []),
                ]
                conn.execute(
                    sa.text(
                        "UPDATE ai_personas SET avatar = CAST(:avatar AS jsonb), "
                        "tags = CAST(:tags AS jsonb) WHERE seed_key = 'career-general'"
                    ),
                    {"avatar": json.dumps(avatar), "tags": json.dumps(tags)},
                )
                persisted = conn.execute(
                    sa.text(
                        "SELECT avatar, tags FROM ai_personas WHERE seed_key = 'career-general'"
                    )
                ).one()
                assert _decode_json(persisted[0]) == avatar
                assert _decode_json(persisted[1]) == tags
        finally:
            engine.dispose()

        command.downgrade(config, "0029")
        engine = sa.create_engine(_sync_url(temp))
        try:
            columns = {column["name"] for column in sa.inspect(engine).get_columns("ai_personas")}
            assert {"avatar", "tags"}.isdisjoint(columns)
        finally:
            engine.dispose()
    finally:
        asyncio.run(_pg_drop(admin, name))


def test_persona_backfills_additive_skill_defaults_and_leaves_ledger_null(tmp_path, monkeypatch):
    path, db_url = _sqlite_path(tmp_path, "persona-backfill.db")
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = _configured()

    from alembic import command

    command.upgrade(config, "0026")
    con = sqlite3.connect(path)
    try:
        con.execute(
            "INSERT INTO ai_skill_packs (id, key, version, title, task, instructions, "
            "status, author_key, content_hash) VALUES (?, 'interview-prep-style', 1, "
            "'Style', 'interview_turn', 'Be specific.', 'published', 'bank', ?)",
            (uuid.uuid4().hex, "a" * 64),
        )
        con.execute(
            "INSERT INTO ai_generations (id, task_type, provider, model, prompt, status, error) "
            "VALUES (?, 'chat', 'mock', 'm', 'hello', 'ok', '')",
            (uuid.uuid4().hex,),
        )
        con.commit()
    finally:
        con.close()

    command.upgrade(config, "head")
    con = sqlite3.connect(path)
    try:
        pack = con.execute(
            "SELECT scope, user_id, default_locale, activation, tool_keys, "
            "variables_schema, risk_class, priority, author_key, status "
            "FROM ai_skill_packs WHERE key = 'interview-prep-style'"
        ).fetchone()
        assert pack == (
            "system",
            None,
            "en",
            "off",
            "[]",
            "{}",
            "read-only",
            0,
            "bank",
            "published",
        )
        generation = con.execute(
            "SELECT persona_id, persona_version_id, persona_locale, persona_locale_id, "
            "prompt_hash, skill_version_ids, bound_tool_keys, tool_policy_hash, "
            "fallback_from, fallback_to FROM ai_generations"
        ).fetchone()
        assert generation == (None,) * 10
        assert con.execute("SELECT count(*) FROM ai_skill_pack_locales").fetchone()[0] == 0
    finally:
        con.close()


def _integrity_tables() -> tuple:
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
    personas = sa.table(
        "ai_personas",
        sa.column("id", sa.Uuid()),
        sa.column("key", sa.String()),
        sa.column("seed_key", sa.String()),
        sa.column("scope", sa.String()),
        sa.column("user_id", sa.Uuid()),
        sa.column("name", sa.String()),
        sa.column("name_normalized", sa.String()),
    )
    defaults = sa.table(
        "ai_persona_defaults",
        sa.column("id", sa.Uuid()),
        sa.column("scope", sa.String()),
        sa.column("user_id", sa.Uuid()),
        sa.column("persona_id", sa.Uuid()),
        sa.column("locked", sa.Boolean()),
    )
    return users, personas, defaults


def _expect_integrity(engine: sa.Engine, table: sa.Table, **values) -> None:
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(table.insert().values(**values))


def _assert_partial_uniques(engine: sa.Engine) -> None:
    users, personas, defaults = _integrity_tables()
    user_a, user_b = uuid.uuid4(), uuid.uuid4()
    with engine.begin() as conn:
        conn.execute(
            users.insert(),
            [
                {
                    "id": user_a,
                    "email": "a@example.com",
                    "full_name": "",
                    "is_active": True,
                    "is_admin": False,
                    "failed_login_attempts": 0,
                    "token_version": 1,
                },
                {
                    "id": user_b,
                    "email": "b@example.com",
                    "full_name": "",
                    "is_active": True,
                    "is_admin": False,
                    "failed_login_attempts": 0,
                    "token_version": 1,
                },
            ],
        )
        conn.execute(
            personas.insert().values(
                id=uuid.uuid4(),
                key="system-key",
                scope="system",
                user_id=None,
                name="System Name",
                name_normalized="system name",
            )
        )

    # system key + name are unique while the row is live
    _expect_integrity(
        engine,
        personas,
        id=uuid.uuid4(),
        key="system-key",
        scope="system",
        user_id=None,
        name="Other",
        name_normalized="other",
    )
    _expect_integrity(
        engine,
        personas,
        id=uuid.uuid4(),
        key="system-other",
        scope="system",
        user_id=None,
        name="System Name",
        name_normalized="system name",
    )
    # seed_key is globally unique
    with engine.begin() as conn:
        conn.execute(
            personas.insert().values(
                id=uuid.uuid4(),
                key="seed-a",
                seed_key="built-in",
                scope="system",
                user_id=None,
                name="Seed A",
                name_normalized="seed a",
            )
        )
    _expect_integrity(
        engine,
        personas,
        id=uuid.uuid4(),
        key="seed-b",
        seed_key="built-in",
        scope="system",
        user_id=None,
        name="Seed B",
        name_normalized="seed b",
    )

    # user key + name are unique per user, but reusable across users
    with engine.begin() as conn:
        conn.execute(
            personas.insert().values(
                id=uuid.uuid4(),
                key="mine",
                scope="user",
                user_id=user_a,
                name="Mine",
                name_normalized="mine",
            )
        )
    _expect_integrity(
        engine,
        personas,
        id=uuid.uuid4(),
        key="mine",
        scope="user",
        user_id=user_a,
        name="Mine Two",
        name_normalized="mine two",
    )
    _expect_integrity(
        engine,
        personas,
        id=uuid.uuid4(),
        key="mine-two",
        scope="user",
        user_id=user_a,
        name="Mine",
        name_normalized="mine",
    )
    with engine.begin() as conn:
        conn.execute(
            personas.insert().values(
                id=uuid.uuid4(),
                key="mine",
                scope="user",
                user_id=user_b,
                name="Mine",
                name_normalized="mine",
            )
        )

    # scope/owner invariant
    _expect_integrity(
        engine,
        personas,
        id=uuid.uuid4(),
        key="bad-scope",
        scope="system",
        user_id=user_a,
        name="Bad",
        name_normalized="bad",
    )

    persona_id = uuid.uuid4()
    with engine.begin() as conn:
        conn.execute(
            personas.insert().values(
                id=persona_id,
                key="default-target",
                scope="system",
                user_id=None,
                name="Default Target",
                name_normalized="default target",
            )
        )
        conn.execute(
            defaults.insert().values(
                id=uuid.uuid4(),
                scope="user",
                user_id=user_a,
                persona_id=persona_id,
            )
        )
    _expect_integrity(
        engine,
        defaults,
        id=uuid.uuid4(),
        scope="user",
        user_id=user_a,
        persona_id=persona_id,
    )
    with engine.begin() as conn:
        conn.execute(
            defaults.insert().values(
                id=uuid.uuid4(), scope="system", user_id=None, persona_id=persona_id
            )
        )
    _expect_integrity(
        engine,
        defaults,
        id=uuid.uuid4(),
        scope="system",
        user_id=None,
        persona_id=persona_id,
    )


def test_persona_partial_uniques_on_sqlite(tmp_path, monkeypatch):
    _path, db_url = _sqlite_path(tmp_path, "persona-uniques.db")
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = _configured()

    from alembic import command

    command.upgrade(config, "0027")
    engine = sa.create_engine(_sync_url(db_url))
    try:
        _assert_partial_uniques(engine)
    finally:
        engine.dispose()


def test_persona_partial_uniques_on_postgres(tmp_path, monkeypatch):
    base = make_url(settings.database_url)
    if base.get_backend_name() != "postgresql":
        pytest.skip("postgres lane only")
    name = f"career_persona_{uuid_seed()}"
    admin = base.set(database="postgres").render_as_string(hide_password=False)
    temp = base.set(database=name).render_as_string(hide_password=False)
    asyncio.run(_pg_admin(admin, f'CREATE DATABASE "{name}"'))
    try:
        monkeypatch.setenv("CAREER_DATABASE_URL", temp)
        monkeypatch.setattr(settings, "database_url", temp, raising=False)
        config = _configured()

        from alembic import command

        command.upgrade(config, "0027")
        engine = sa.create_engine(_sync_url(temp))
        try:
            _assert_partial_uniques(engine)
        finally:
            engine.dispose()
    finally:
        asyncio.run(_pg_drop(admin, name))


def _load_0028():
    revision_path = (
        Path(__file__).resolve().parents[1] / "alembic" / "versions" / ("0028_persona_builtins.py")
    )
    spec = importlib.util.spec_from_file_location("_plan87a_0028", revision_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def test_persona_seed_is_idempotent_and_preserves_admin_edits(tmp_path, monkeypatch):
    _path, db_url = _sqlite_path(tmp_path, "persona-seed.db")
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = _configured()

    from alembic import command

    command.upgrade(config, "head")
    module = _load_0028()
    engine = sa.create_engine(_sync_url(db_url))
    try:
        with engine.begin() as conn:
            module.seed_builtins(conn)

        def counts(conn):
            return (
                conn.execute(sa.text("SELECT count(*) FROM ai_personas")).scalar_one(),
                conn.execute(sa.text("SELECT count(*) FROM ai_persona_versions")).scalar_one(),
                conn.execute(sa.text("SELECT count(*) FROM ai_persona_defaults")).scalar_one(),
            )

        with engine.begin() as conn:
            assert counts(conn) == (3, 3, 1)
            conn.execute(
                sa.text(
                    "UPDATE ai_personas SET name = 'Admin Guide' WHERE seed_key = 'career-general'"
                )
            )

        with engine.begin() as conn:
            module.seed_builtins(conn)
            assert counts(conn) == (3, 3, 1)
            assert (
                conn.execute(
                    sa.text("SELECT name FROM ai_personas WHERE seed_key = 'career-general'")
                ).scalar_one()
                == "Admin Guide"
            )
    finally:
        engine.dispose()


def test_persona_lifecycle_and_jsonb_inventory_rows():
    lifecycle = (REPO_ROOT / "contracts" / "data-model.lifecycle.txt").read_text()
    inventory = (REPO_ROOT / "contracts" / "data-model.jsonb-inventory.txt").read_text()

    for table in PERSONA_TABLES:
        assert f"{table} :: record" in lifecycle

    for key in (
        "ai_persona_versions.variables_schema :: typed-out",
        "ai_persona_versions.generation_config :: typed-out",
        "ai_persona_skill_defaults.variables :: typed-out",
        "profile_proposals.variable_snapshot :: typed-out",
        "profile_proposals.bound_tool_keys :: typed-out",
        "ai_generations.skill_version_ids :: typed-out",
        "ai_generations.bound_tool_keys :: typed-out",
    ):
        assert key in inventory


async def test_persona_erasure_cascades_and_detaches_chat_sessions(db):
    from sqlalchemy import func, select

    from app.models.chat_model import ChatSession
    from app.models.persona_model import (
        AIPersona,
        AIPersonaDefault,
        AIPersonaLocale,
        AIPersonaSkillDefault,
        AIPersonaToolRule,
        AIPersonaVersion,
    )
    from app.models.user_model import User

    def _user(email: str) -> User:
        return User(
            email=email,
            full_name="",
            is_active=True,
            is_admin=False,
            failed_login_attempts=0,
            token_version=1,
        )

    owner = _user("persona-owner@example.com")
    viewer = _user("persona-viewer@example.com")
    db.add_all([owner, viewer])
    await db.flush()

    persona = AIPersona(
        scope="user",
        user_id=owner.id,
        key="mine",
        name="Mine",
        name_normalized="mine",
    )
    db.add(persona)
    await db.flush()

    version = AIPersonaVersion(persona_id=persona.id, version=1, content_hash="v" * 64)
    db.add(version)
    await db.flush()
    persona.current_version_id = version.id

    db.add_all(
        [
            AIPersonaLocale(
                version_id=version.id,
                locale="en",
                name="Mine",
                source_hash="s" * 64,
                content_hash="c" * 64,
            ),
            AIPersonaToolRule(version_id=version.id, tool_key="search_jobs", mode="allow"),
            AIPersonaSkillDefault(
                version_id=version.id, skill_key="interview-prep-style", activation="available"
            ),
            AIPersonaDefault(scope="user", user_id=owner.id, persona_id=persona.id),
        ]
    )
    owner_session = ChatSession(user_id=owner.id, persona_id=persona.id, persona_locale="en")
    viewer_session = ChatSession(user_id=viewer.id, persona_id=persona.id, persona_locale="de")
    db.add_all([owner_session, viewer_session])
    await db.commit()
    owner_session_id = owner_session.id
    viewer_session_id = viewer_session.id
    persona_id = persona.id
    version_id = version.id

    async def count(model, *criteria) -> int:
        return (
            await db.execute(select(func.count()).select_from(model).where(*criteria))
        ).scalar_one()

    # Deleting a persona removes its immutable content and detaches pins.
    await db.delete(persona)
    await db.commit()

    assert await count(AIPersona, AIPersona.id == persona_id) == 0
    assert await count(AIPersonaVersion, AIPersonaVersion.persona_id == persona_id) == 0
    assert await count(AIPersonaLocale, AIPersonaLocale.version_id == version_id) == 0
    assert await count(AIPersonaToolRule, AIPersonaToolRule.version_id == version_id) == 0
    assert await count(AIPersonaSkillDefault, AIPersonaSkillDefault.version_id == version_id) == 0
    assert await count(AIPersonaDefault, AIPersonaDefault.persona_id == persona_id) == 0

    detached = await db.get(ChatSession, viewer_session_id)
    assert detached is not None
    await db.refresh(detached)
    assert detached.persona_id is None
    assert detached.persona_locale == "de"

    # Account deletion cascades user personas, their content and the default.
    persona = AIPersona(
        scope="user",
        user_id=owner.id,
        key="mine",
        name="Mine",
        name_normalized="mine",
    )
    db.add(persona)
    await db.flush()
    version = AIPersonaVersion(persona_id=persona.id, version=1, content_hash="w" * 64)
    db.add(version)
    await db.flush()
    db.add_all(
        [
            AIPersonaLocale(
                version_id=version.id,
                locale="en",
                name="Mine",
                source_hash="t" * 64,
                content_hash="u" * 64,
            ),
            AIPersonaToolRule(version_id=version.id, tool_key="search_jobs", mode="allow"),
            AIPersonaSkillDefault(
                version_id=version.id, skill_key="interview-prep-style", activation="always"
            ),
            AIPersonaDefault(scope="user", user_id=owner.id, persona_id=persona.id),
        ]
    )
    await db.commit()
    persona_id = persona.id
    version_id = version.id

    await db.delete(owner)
    await db.commit()

    assert await count(AIPersona, AIPersona.id == persona_id) == 0
    assert await count(AIPersonaVersion, AIPersonaVersion.persona_id == persona_id) == 0
    assert await count(AIPersonaLocale, AIPersonaLocale.version_id == version_id) == 0
    assert await count(AIPersonaToolRule, AIPersonaToolRule.version_id == version_id) == 0
    assert await count(AIPersonaSkillDefault, AIPersonaSkillDefault.version_id == version_id) == 0
    assert await count(AIPersonaDefault, AIPersonaDefault.persona_id == persona_id) == 0
    assert (
        await db.execute(select(ChatSession.id).where(ChatSession.id == owner_session_id))
    ).scalar_one_or_none() is None
