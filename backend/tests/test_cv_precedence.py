"""Plan 229 S0.1 — one precedence order and typed write refusals.

`pin > override > source` per field: a pinned variant owns the fields its
payload carries, so an override on one of those fields is refused instead
of silently stored. `detach_pin` materializes the pinned text first, then
unpins, so no pinned field is lost.
"""

from types import SimpleNamespace

from app.ai.agents.cv_builder_chat import apply_operation
from app.models.experience_model import ExperienceItem
from app.schemas.cv import CvDocumentCreate
from app.schemas.cv_assistant import SetBulletsOp, SetOverrideOp, UpsertVariantOp
from app.schemas.cv_synth import (
    CvSynthBullet,
    CvSynthItemCreate,
    CvSynthPayload,
    CvSynthVoice,
)
from app.services.cv.cv_override_rules import override_field_error
from app.services.cv.cv_service import CvService
from app.services.cv.cv_synth_service import CvSynthService
from tests.test_profile_proposals import _auth_user


async def _experience(db, user) -> ExperienceItem:
    from app.services.profile.experience_service import ExperienceService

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


async def _cv(db, user):
    return await CvService(db).create(user.id, CvDocumentCreate(title="Target CV"))


async def _variant(db, user, item, *, description="Pinned description", bullets=None):
    return await CvSynthService(db).create_manual(
        user.id,
        CvSynthItemCreate(
            refs=[{"source_key": "experience", "item_id": str(item.id)}],
            payload=CvSynthPayload(
                description=description,
                achievements=[CvSynthBullet(text=text) for text in bullets or []],
            ),
            voice=CvSynthVoice(language="en"),
        ),
    )


async def _pin(db, cv, item, variant):
    await CvSynthService(db).pin_single(cv, cv.user_id, "experience", str(item.id), str(variant.id))
    await db.refresh(cv)
    return cv


async def test_pinned_field_override_is_refused(db, auth_headers):
    user = await _auth_user(db)
    cv = await _cv(db, user)
    item = await _experience(db, user)
    variant = await _variant(db, user, item)
    await _pin(db, cv, item, variant)

    result = await apply_operation(
        db,
        cv,
        SetOverrideOp(
            source_key="experience",
            item_id=str(item.id),
            field="description",
            value="Shadow text",
        ),
    )
    assert result.ok is False
    assert "pinned" in result.detail
    assert (cv.working_content or {}).get("overrides") in (None, {}, {"overrides": {}})


async def test_achievements_and_unrenderable_fields_are_refused(db, auth_headers):
    user = await _auth_user(db)
    cv = await _cv(db, user)
    item = await _experience(db, user)
    item_id = str(item.id)

    bullets = await apply_operation(
        db,
        cv,
        SetOverrideOp(
            source_key="experience",
            item_id=item_id,
            field="achievements",
            value="not a bullet list",
        ),
    )
    assert bullets.ok is False and "set_bullets" in bullets.detail

    ghost = await apply_operation(
        db,
        cv,
        SetOverrideOp(
            source_key="experience",
            item_id=item_id,
            field="nickname",
            value="x",
        ),
    )
    assert ghost.ok is False and "not renderable" in ghost.detail
    assert override_field_error("certifications", "description") is not None


async def test_upsert_variant_deletes_the_same_fields_overrides(db, auth_headers, monkeypatch):
    user = await _auth_user(db)
    cv = await _cv(db, user)
    item = await _experience(db, user)
    variant = await _variant(
        db, user, item, description="Variant description", bullets=["Variant bullet"]
    )
    ref = f"experience:{item.id}"
    cv.working_content = {
        "blocks": [{"kind": "items", "props": {"title": "Work", "source_key": "experience"}}],
        "overrides": {
            ref: {
                "description": "Old override",
                "achievements": [{"text": "Old bullet"}],
                "title": "Kept title",
            }
        },
    }
    db.add(cv)
    await db.commit()

    async def fake_generate(self, user_id, request, **kwargs):
        return [variant]

    monkeypatch.setattr(CvSynthService, "generate", fake_generate)

    result = await apply_operation(
        db,
        cv,
        UpsertVariantOp(source_key="experience", item_id=str(item.id), action="restyle"),
    )
    assert result.ok is True, result.detail
    await db.refresh(cv)
    patch = cv.working_content["overrides"][ref]
    assert patch == {"title": "Kept title"}, "superseded fields die in the same op"


async def test_detach_materializes_every_pinned_field_then_unpins(db, auth_headers):
    user = await _auth_user(db)
    cv = await _cv(db, user)
    item = await _experience(db, user)
    variant = await _variant(
        db,
        user,
        item,
        description="Pinned description",
        bullets=["Pinned bullet one", "Pinned bullet two"],
    )
    ref = f"experience:{item.id}"
    cv.working_content = {"blocks": [], "overrides": {ref: {"title": "Local title"}}}
    await db.commit()
    await _pin(db, cv, item, variant)

    await CvSynthService(db).detach_pin(cv, user.id, "experience", str(item.id))
    await db.refresh(cv)

    assert (cv.context or {}).get("synth_pins") == {}
    patch = cv.working_content["overrides"][ref]
    assert patch["title"] == "Local title", "other override fields are byte-identical"
    assert patch["description"] == "Pinned description"
    assert patch["achievements"] == [
        {"text": "Pinned bullet one"},
        {"text": "Pinned bullet two"},
    ]


async def test_detach_refuses_a_source_with_no_detachable_text(db, auth_headers, client):
    from app.core.errors import ValidationError
    from app.schemas.cv_synth import CvSynthItemCreate, CvSynthPayload, CvSynthVoice

    user = await _auth_user(db)
    cv = await _cv(db, user)
    variant = await CvSynthService(db).create_manual(
        user.id,
        CvSynthItemCreate(
            refs=[{"source_key": "skills", "item_id": "s1"}],
            payload=CvSynthPayload(description="Not printable for a skill"),
            voice=CvSynthVoice(language="en"),
        ),
    )
    cv.context = {
        "mode": "all",
        "include": [],
        "exclude": [],
        "synth_pins": {"skills:s1": str(variant.id)},
    }
    await db.commit()
    cv_id = cv.id

    try:
        await CvSynthService(db).detach_pin(cv, user.id, "skills", "s1")
    except ValidationError as exc:
        assert "no text fields" in str(exc)
    else:
        raise AssertionError("a non-text pinned source has nothing to detach")

    # The failed detach must leave a document the full-map autosave accepts.
    saved = await client.patch(
        f"/api/v1/cv/{cv_id}",
        json={"working_content": {"blocks": [], "overrides": {}}},
        headers=auth_headers,
    )
    assert saved.status_code == 200, saved.text


async def test_detach_materializes_a_pinned_summary(db, auth_headers):
    from app.schemas.cv_synth import CvSynthItemCreate, CvSynthPayload, CvSynthVoice

    user = await _auth_user(db)
    cv = await _cv(db, user)
    variant = await CvSynthService(db).create_manual(
        user.id,
        CvSynthItemCreate(
            refs=[{"source_key": "summary", "item_id": "summary"}],
            payload=CvSynthPayload(summary="Pinned summary"),
            voice=CvSynthVoice(language="en"),
        ),
    )
    cv.context = {
        "mode": "all",
        "include": [],
        "exclude": [],
        "synth_pins": {"summary:summary": str(variant.id)},
    }
    await db.commit()
    await CvSynthService(db).detach_pin(cv, user.id, "summary", "summary")
    await db.refresh(cv)
    assert cv.working_content["overrides"]["summary:summary"]["summary"] == "Pinned summary"


async def test_dual_layer_lint_flags_an_override_behind_a_pin(db, auth_headers):
    from app.services.cv.cv_export_service import CvExportService

    user = await _auth_user(db)
    cv = await _cv(db, user)
    item = await _experience(db, user)
    variant = await _variant(db, user, item)
    ref = f"experience:{item.id}"
    cv.context = {
        "mode": "all",
        "include": [],
        "exclude": [],
        "synth_pins": {ref: str(variant.id)},
    }
    cv.working_content = {"blocks": [], "overrides": {ref: {"description": "stale"}}}
    db.add(cv)
    await db.commit()

    resolution = SimpleNamespace(
        snapshot_index={"experience": [str(item.id)]},
        synth_applied={ref: str(variant.id)},
    )
    checks = await CvExportService(db)._synth_checks(cv, resolution)
    dual = [check for check in checks if check["id"] == "dual_layer"]
    assert dual and dual[0]["level"] == "warn"
    assert "description" in dual[0]["message"]


async def test_set_bullets_writes_the_override_and_reports_dropped(db, auth_headers):
    user = await _auth_user(db)
    cv = await _cv(db, user)
    item = await _experience(db, user)
    cv.working_content = {
        "blocks": [
            {
                "kind": "items",
                "props": {
                    "title": "Work",
                    "source_key": "experience",
                    "max_bullets": 3,
                },
            }
        ],
        "overrides": {},
    }
    await db.commit()

    result = await apply_operation(
        db,
        cv,
        SetBulletsOp(
            source_key="experience",
            item_id=str(item.id),
            bullets=[f"Bullet {n}" for n in range(1, 6)],
        ),
    )
    assert result.ok is True, result.detail
    assert result.dropped_bullets == 2
    await db.refresh(cv)
    patch = (cv.working_content or {}).get("overrides", {}).get(f"experience:{item.id}")
    assert len(patch["achievements"]) == 5, "the op stores up to 12; the block caps display"


async def test_set_bullets_refuses_a_pin_that_owns_achievements(db, auth_headers):
    user = await _auth_user(db)
    cv = await _cv(db, user)
    item = await _experience(db, user)
    variant = await _variant(db, user, item, bullets=["Pinned bullet"])
    await _pin(db, cv, item, variant)

    result = await apply_operation(
        db,
        cv,
        SetBulletsOp(
            source_key="experience",
            item_id=str(item.id),
            bullets=["Shadow bullet"],
        ),
    )
    assert result.ok is False
    assert "pinned" in result.detail
