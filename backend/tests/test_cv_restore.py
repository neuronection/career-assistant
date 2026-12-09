"""Plan 229 S0.6 — restore reproduces text, override, pin and template."""

import asyncio
import json
import uuid

from alembic.config import Config

from alembic import command
from app.models.cv_template_model import CvTemplate
from app.models.enums import CvVersionCreator
from app.schemas.cv import CvDocumentCreate
from app.schemas.cv_synth import (
    CvSynthBullet,
    CvSynthItemCreate,
    CvSynthPayload,
    CvSynthVoice,
)
from app.services.cv.cv_builder_service import CvBuilderService
from app.services.cv.cv_restore_fold import fold_prechange_version
from app.services.cv.cv_service import CvService
from app.services.cv.cv_synth_service import CvSynthService
from app.services.postings.engagement_service import canonical_hash
from app.services.profile.experience_service import ExperienceService
from tests.test_profile_proposals import _auth_user

BLOCKS = [
    {"kind": "header"},
    {"kind": "items", "props": {"title": "Work", "source_key": "experience"}},
]


async def _experience(db, user):
    return await ExperienceService(db).create_item(
        user.id,
        {
            "title": "Backend Intern",
            "kind": "internship",
            "org_name": "Acme",
            "start": "2025-01-01",
            "open_ended": True,
            "description": "Profile description",
            "achievements": [{"text": "Profile bullet"}],
        },
    )


async def _template(db, user) -> CvTemplate:
    content = {
        "blocks": BLOCKS,
        "design": {},
        "pages": {},
        "pages_overflow_policy": "warn",
        "prompts": {},
    }
    row = CvTemplate(
        key=f"restore-{uuid.uuid4().hex[:8]}",
        version=1,
        title="Restore Template",
        description="",
        author_user_id=user.id,
        author_key=str(user.id),
        source="user",
        visibility="private",
        language="en",
        page_size="a4",
        ats_safe=True,
        content_hash=canonical_hash(content),
        status="published",
        content=content,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


async def _cv(db, user, template_id=None):
    return await CvService(db).create(
        user.id,
        CvDocumentCreate(title="Restore CV", template_id=template_id),
    )


async def _variant(db, user, item):
    return await CvSynthService(db).create_manual(
        user.id,
        CvSynthItemCreate(
            refs=[{"source_key": "experience", "item_id": str(item.id)}],
            payload=CvSynthPayload(
                description="Pinned description",
                achievements=[CvSynthBullet(text="Pinned bullet")],
            ),
            voice=CvSynthVoice(language="en"),
        ),
    )


async def test_restore_roundtrip_override_pin_and_template(db, auth_headers):
    user = await _auth_user(db)
    item = await _experience(db, user)
    variant = await _variant(db, user, item)
    template = await _template(db, user)
    cv = await _cv(db, user, template.id)
    ref = f"experience:{item.id}"
    cv.working_content = {
        "blocks": BLOCKS,
        "overrides": {ref: {"description": "Local description"}},
        "generated_by": "ai",
        "run_id": "run-1",
    }
    await db.commit()
    await CvSynthService(db).pin_single(cv, user.id, "experience", str(item.id), str(variant.id))

    builder = CvBuilderService(db)
    version, _html, _metrics = await builder.compile(cv)
    assert version.content["working_content"]["overrides"][ref] == {
        "description": "Local description"
    }
    assert version.content["context"]["synth_pins"] == {ref: str(variant.id)}
    assert version.content["template_id"] == str(template.id)

    cv.working_content = {"blocks": [{"kind": "header"}], "overrides": {}}
    cv.context = {"mode": "all", "include": [], "exclude": [], "synth_pins": {}}
    await db.commit()

    restored = await builder.restore(cv, version)
    assert restored.working_content["overrides"][ref]["description"] == "Local description"
    assert restored.working_content["generated_by"] == "ai"
    assert restored.working_content["run_id"] == "run-1"
    assert restored.context["synth_pins"] == {ref: str(variant.id)}
    assert str(restored.template_id) == str(template.id)


async def test_restore_reports_a_missing_payload_without_a_fallback(db, auth_headers):
    from app.core.errors import ValidationError

    user = await _auth_user(db)
    cv = await _cv(db, user)
    version = await CvService(db).create_version(
        cv.id,
        user.id,
        {"blocks": BLOCKS, "snapshot": {}, "snapshot_index": {}},
        created_by=CvVersionCreator.USER_SAVE,
    )
    try:
        await CvBuilderService(db).restore(cv, version)
    except ValidationError as exc:
        assert "working content" in str(exc)
    else:
        raise AssertionError("a pre-fold version must not silently restore")


async def test_fold_materializes_printed_rows_and_custom_mode(db, auth_headers):
    user = await _auth_user(db)
    item = await _experience(db, user)
    ref = f"experience:{item.id}"
    old_content = {
        "blocks": BLOCKS,
        "template_id": None,
        "snapshot": {
            "basics": {"name": "Alex", "email": "alex@example.com"},
            "experience": [
                {
                    "id": str(item.id),
                    "title": "Backend Intern",
                    "org": "Acme",
                    "description": "Printed description",
                    "achievements": [{"text": "Printed bullet"}],
                }
            ],
        },
        "snapshot_index": {"basics": ["basics"], "experience": [str(item.id)]},
    }
    old_resolution = {"synth_applied": {ref: str(uuid.uuid4())}}
    folded = fold_prechange_version(old_content, old_resolution)
    assert folded["working_content"]["overrides"][ref]["description"] == "Printed description"
    assert folded["working_content"]["overrides"][ref]["achievements"] == [
        {"text": "Printed bullet"}
    ]
    assert folded["context"]["mode"] == "custom"
    assert {row["item_id"] for row in folded["context"]["include"]} == {
        "basics",
        str(item.id),
    }
    assert ref in folded["context"]["synth_pins"]

    cv = await _cv(db, user)
    version = await CvService(db).create_version(
        cv.id,
        user.id,
        folded,
        created_by=CvVersionCreator.USER_SAVE,
    )
    restored = await CvBuilderService(db).restore(cv, version)
    assert restored.working_content["overrides"][ref]["description"] == "Printed description"
    assert restored.context["mode"] == "custom"
    assert restored.context["synth_pins"][ref] == folded["context"]["synth_pins"][ref]


async def test_restore_survives_an_item_deleted_since_compile(db, auth_headers):
    user = await _auth_user(db)
    item = await _experience(db, user)
    cv = await _cv(db, user)
    cv.working_content = {"blocks": BLOCKS, "overrides": {}}
    await db.commit()
    builder = CvBuilderService(db)
    version, _html, _metrics = await builder.compile(cv)

    await db.delete(item)
    await db.commit()

    restored = await builder.restore(cv, version)
    assert restored.working_content["blocks"] == BLOCKS
    resolution = await builder.resolution(restored)
    assert "experience" not in resolution.snapshot


async def test_restore_refuses_an_unreadable_template(db, auth_headers):
    from app.core.errors import NotFoundError

    user = await _auth_user(db)
    template = await _template(db, user)
    cv = await _cv(db, user, template.id)
    cv.working_content = {"blocks": BLOCKS, "overrides": {}}
    await db.commit()
    builder = CvBuilderService(db)
    version, _html, _metrics = await builder.compile(cv)
    await db.delete(template)
    await db.commit()

    try:
        await builder.restore(cv, version)
    except NotFoundError:
        pass
    else:
        raise AssertionError("an unreadable template must not silently restore")


def test_fold_truncates_selection_and_pins_to_model_caps():
    from app.services.cv.cv_restore_fold import fold_prechange_version

    refs = [f"item-{n}" for n in range(600)]
    content = {
        "blocks": BLOCKS,
        "snapshot": {"experience": [{"id": ref, "title": ref} for ref in refs]},
        "snapshot_index": {"experience": refs},
    }
    resolution = {"synth_applied": {f"experience:{n}": str(uuid.uuid4()) for n in range(150)}}
    folded = fold_prechange_version(content, resolution)
    assert len(folded["context"]["include"]) == 500
    assert len(folded["context"]["synth_pins"]) == 100


def test_fold_only_writes_fields_the_write_gate_accepts():
    from app.services.cv.cv_override_rules import override_storage_error
    from app.services.cv.cv_restore_fold import fold_prechange_version

    content = {
        "blocks": BLOCKS,
        "snapshot": {
            "basics": {
                "name": "Alex",
                "email": "alex@example.com",
                "photo": "http://169.254.169.254/",
            },
            "experience": [
                {
                    "id": "e1",
                    "kind": "internship",
                    "title": "Backend Intern",
                    "org": "Acme",
                    "start": "2024-06",
                    "end": "",
                    "description": "Printed",
                    "achievements": [{"text": "Printed bullet"}],
                    "skills": [f"Skill {n}" for n in range(250)],
                    "links": [
                        {"label": f"l{n}", "url": f"https://example.com/{n}"} for n in range(8)
                    ],
                }
            ],
            "education": [
                {
                    "id": "e2",
                    "title": "BSc",
                    "org": "University",
                    "department": "CS",
                    "level": "bachelor",
                    "start": "2022-09",
                    "end": "2026-06",
                    "description": "",
                }
            ],
            "certifications": [
                {
                    "id": "c1",
                    "title": "Cert",
                    "org": "Issuer",
                    "language_code": "en",
                }
            ],
            "languages": [{"code": "en", "cefr": "C1", "label": "English", "level": "advanced"}],
        },
        "snapshot_index": {
            "basics": ["basics"],
            "experience": ["e1"],
            "education": ["e2"],
            "certifications": ["c1"],
            "languages": ["en"],
        },
    }
    folded = fold_prechange_version(content, {})
    overrides = folded["working_content"]["overrides"]
    for ref, patch in overrides.items():
        source_key = ref.split(":", 1)[0]
        for field in patch:
            assert override_storage_error(source_key, field) is None, (ref, field)
    assert "photo" not in overrides["basics:basics"]
    assert overrides["experience:e1"]["kind"] == "internship"
    assert len(overrides["experience:e1"]["links"]) == 3
    assert len(overrides["experience:e1"]["skills"]) == 200
    assert "department" not in overrides["education:e2"]
    assert "level" not in overrides["education:e2"]
    assert "language_code" not in overrides["certifications:c1"]
    assert "code" not in overrides["languages:en"]
    assert "cefr" not in overrides["languages:en"]


def test_0024_batches_and_preserves_postchange_rows(tmp_path, monkeypatch):
    """More than one batch of folded rows; post-change rows survive downgrade."""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.core.config import settings
    from app.models.cv_model import CvDocument, CvVersion
    from app.models.user_model import User
    from app.services.cv.cv_restore_fold import is_folded_version

    db_path = tmp_path / "batch.db"
    db_url = f"sqlite+aiosqlite:///{db_path}"
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = Config("alembic.ini")
    command.upgrade(config, "0023")

    old_content = {
        "blocks": BLOCKS,
        "snapshot": {"experience": [{"id": "e1", "title": "Backend", "description": "x"}]},
        "snapshot_index": {"experience": ["e1"]},
    }
    post_content = {
        "blocks": BLOCKS,
        "working_content": {
            "blocks": BLOCKS,
            "overrides": {"basics:basics": {"photo": "http://169.254.169.254/"}},
        },
        "context": {"mode": "all", "include": [], "exclude": [], "synth_pins": {}},
    }

    async def seed() -> None:
        engine = create_async_engine(db_url)
        session = async_sessionmaker(engine, expire_on_commit=False)
        async with session() as db:
            user = User(email="batch@example.com", password_hash="$2b$12$batchplaceholder")
            db.add(user)
            await db.flush()
            cv = CvDocument(user_id=user.id, title="Batch CV")
            db.add(cv)
            await db.flush()
            for version in range(1, 206):
                db.add(
                    CvVersion(
                        cv_document_id=cv.id,
                        version=version,
                        content=old_content,
                        context_resolution={},
                        content_hash=f"old-{version}",
                        created_by=CvVersionCreator.USER_SAVE.value,
                    )
                )
            db.add(
                CvVersion(
                    cv_document_id=cv.id,
                    version=206,
                    content=post_content,
                    context_resolution={},
                    content_hash="post",
                    created_by=CvVersionCreator.USER_SAVE.value,
                )
            )
            await db.commit()
        await engine.dispose()

    asyncio.run(seed())
    command.upgrade(config, "0024")
    con = __import__("sqlite3").connect(db_path)
    try:
        rows = con.execute("SELECT version, content FROM cv_versions ORDER BY version").fetchall()
    finally:
        con.close()
    first = json.loads(rows[0][1])
    last_old = json.loads(rows[204][1])
    post = json.loads(rows[205][1])
    assert is_folded_version(first) and is_folded_version(last_old)
    assert post == post_content, "a post-change row is never folded"

    command.upgrade(config, "0025")
    con = __import__("sqlite3").connect(db_path)
    try:
        post = json.loads(
            con.execute("SELECT content FROM cv_versions WHERE version = 206").fetchone()[0]
        )
    finally:
        con.close()
    assert all("photo" not in patch for patch in post["working_content"]["overrides"].values())

    command.downgrade(config, "0023")
    con = __import__("sqlite3").connect(db_path)
    try:
        first = json.loads(
            con.execute("SELECT content FROM cv_versions WHERE version = 1").fetchone()[0]
        )
        post = json.loads(
            con.execute("SELECT content FROM cv_versions WHERE version = 206").fetchone()[0]
        )
    finally:
        con.close()
    assert "working_content" not in first and "context" not in first
    assert "working_content" in post and "context" in post


def test_0025_sanitizes_legacy_documents_and_versions(tmp_path, monkeypatch):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.core.config import settings
    from app.models.cv_model import CvDocument, CvVersion
    from app.models.user_model import User

    db_path = tmp_path / "sanitize.db"
    db_url = f"sqlite+aiosqlite:///{db_path}"
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = Config("alembic.ini")
    command.upgrade(config, "0024")

    pins = {f"experience:{n}": str(uuid.uuid4()) for n in range(150)}
    pins["badkey"] = "x"
    pins["experience:bad"] = "x" * 65
    include = [{"source_key": "experience", "item_id": str(n)} for n in range(600)]

    async def seed() -> None:
        engine = create_async_engine(db_url)
        session = async_sessionmaker(engine, expire_on_commit=False)
        async with session() as db:
            user = User(email="sanitize@example.com", password_hash="$2b$12$sanitplace")
            db.add(user)
            await db.flush()
            cv = CvDocument(
                user_id=user.id,
                title="Sanitize CV",
                working_content={
                    "blocks": [{"kind": "header"} for _ in range(30)],
                    "overrides": {
                        "basics:basics": {
                            "photo": "http://169.254.169.254/",
                            "name": "Alex",
                        },
                        "languages:en": {"code": "fr", "level": "advanced"},
                        "experience:e1": {
                            "skills": [f"Skill {n}" for n in range(250)],
                            "links": [
                                {"label": f"l{n}", "url": f"https://example.com/{n}"}
                                for n in range(8)
                            ],
                        },
                    },
                },
                context={
                    "mode": "custom",
                    "include": include,
                    "exclude": [],
                    "synth_pins": pins,
                },
            )
            db.add(cv)
            await db.flush()
            db.add(
                CvVersion(
                    cv_document_id=cv.id,
                    version=1,
                    content={
                        "blocks": BLOCKS,
                        "working_content": {
                            "blocks": BLOCKS,
                            "overrides": {"basics:basics": {"photo": "http://169.254.169.254/"}},
                        },
                        "context": {"mode": "all", "synth_pins": pins},
                    },
                    context_resolution={},
                    content_hash="legacy",
                    created_by=CvVersionCreator.USER_SAVE.value,
                )
            )
            await db.commit()
        await engine.dispose()

    asyncio.run(seed())
    command.upgrade(config, "0025")

    con = __import__("sqlite3").connect(db_path)
    try:
        doc = con.execute("SELECT working_content, context FROM cv_documents").fetchone()
        version = con.execute("SELECT content FROM cv_versions").fetchone()
    finally:
        con.close()
    working = json.loads(doc[0])
    context = json.loads(doc[1])
    assert working["overrides"] == {
        "basics:basics": {"name": "Alex"},
        "languages:en": {"level": "advanced"},
        "experience:e1": {
            "skills": [f"Skill {n}" for n in range(200)],
            "links": [{"label": f"l{n}", "url": f"https://example.com/{n}"} for n in range(3)],
        },
    }
    assert len(context["include"]) == 500
    assert len(context["synth_pins"]) == 100
    assert "badkey" not in context["synth_pins"]
    assert "experience:bad" not in context["synth_pins"]
    assert len(working["blocks"]) == 25
    assert all(
        "photo" not in patch
        for patch in json.loads(version[0])["working_content"]["overrides"].values()
    )


def test_normalize_keeps_individually_valid_fields():
    """One over-bound scalar must not discard a printable sibling (0025)."""
    from app.services.cv.cv_state_sanitize import normalize_override_patch

    patch = normalize_override_patch(
        "experience",
        {"description": "Valid printable text", "title": "x" * 250},
    )
    assert patch == {"description": "Valid printable text"}


def test_0024_upgrades_and_downgrades_a_seeded_sqlite_row(tmp_path, monkeypatch):
    """The real migration folds a stored row and its down-revision un-folds it."""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.core.config import settings
    from app.models.cv_model import CvDocument, CvVersion
    from app.models.user_model import User
    from app.services.cv.cv_restore_fold import is_folded_version

    db_path = tmp_path / "fold.db"
    db_url = f"sqlite+aiosqlite:///{db_path}"
    monkeypatch.setenv("CAREER_DATABASE_URL", db_url)
    monkeypatch.setattr(settings, "database_url", db_url, raising=False)
    config = Config("alembic.ini")
    command.upgrade(config, "0023")

    old_content = {
        "blocks": BLOCKS,
        "template_id": None,
        "snapshot": {
            "experience": [
                {
                    "id": "e1",
                    "title": "Backend Intern",
                    "org": "Acme",
                    "description": "Printed description",
                    "achievements": [{"text": "Printed bullet"}],
                }
            ]
        },
        "snapshot_index": {"experience": ["e1"]},
    }

    async def seed() -> None:
        engine = create_async_engine(db_url)
        session = async_sessionmaker(engine, expire_on_commit=False)
        async with session() as db:
            user = User(
                email="fold@example.com",
                password_hash="$2b$12$foldplaceholder",
            )
            db.add(user)
            await db.flush()
            cv = CvDocument(user_id=user.id, title="Fold CV")
            db.add(cv)
            await db.flush()
            db.add(
                CvVersion(
                    cv_document_id=cv.id,
                    version=1,
                    content=old_content,
                    context_resolution={"synth_applied": {"experience:e1": str(uuid.uuid4())}},
                    content_hash="fold",
                    created_by=CvVersionCreator.USER_SAVE.value,
                )
            )
            await db.commit()
        await engine.dispose()

    asyncio.run(seed())
    command.upgrade(config, "0024")
    con = __import__("sqlite3").connect(db_path)
    try:
        content = json.loads(
            con.execute("SELECT content FROM cv_versions ORDER BY version DESC").fetchone()[0]
        )
    finally:
        con.close()
    assert is_folded_version(content)
    assert content["working_content"]["overrides"]["experience:e1"]["description"] == (
        "Printed description"
    )
    assert content["context"]["mode"] == "custom"

    command.downgrade(config, "0023")
    con = __import__("sqlite3").connect(db_path)
    try:
        content = json.loads(
            con.execute("SELECT content FROM cv_versions ORDER BY version DESC").fetchone()[0]
        )
    finally:
        con.close()
    assert "working_content" not in content and "context" not in content
