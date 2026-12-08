"""Plan 229 S0.6 — restore reproduces text, override, pin and template."""

import uuid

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
from app.services.cv.cv_restore_fold import fold_legacy_version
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
    folded = fold_legacy_version(old_content, old_resolution)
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
