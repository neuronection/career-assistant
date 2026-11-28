"""Plan 224 S4 / plan 225 S5: the published packs as shared test fixtures.

The app bundles no catalog and no reference bank, so tests that need jobs,
taxonomy, starter paths or the reference banks apply the released packs
instead. The pack bytes are read once per worker process; rows are written
inside each test's own transaction.
"""

from __future__ import annotations

import json
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache, lru_cache
from pathlib import Path

from app.core.seed_pack.archive import build_pack_archive
from app.core.seed_pack.manifest import compute_files_digest, sha256_hex
from app.core.seed_pack.store import SeedPackStore
from app.models.seed_model import SeedSource, SeedSourceVersion
from app.services.seeds.applier import SeedApplyService
from app.storage.object_storage import LocalObjectStore, StorageConfig

PACK_DIR = (
    Path(__file__).parent / "fixtures" / "seed_packs" / "packs" / "neuronection" / "job-catalog"
)
BANK_PACK_DIR = (
    Path(__file__).parent / "fixtures" / "seed_packs" / "packs" / "neuronection" / "reference-banks"
)

CATALOG_MIN_JOBS = ("software-developer", "data-scientist", "nurse")

BANK_ITEM_FILES = {
    "assessment_questions": "items/assessment_questions/questions.json",
    "assessment_templates": "items/assessment_templates/batteries.json",
    "cv_templates": "items/cv_templates/templates.json",
    "metric_dimensions": "items/metric_dimensions/dimensions.json",
    "metric_category_anchors": "items/metric_category_anchors/anchors.json",
    "skill_packs": "items/skill_packs/packs.json",
}


@cache
def pack_items(relative: str) -> tuple[dict, ...]:
    """One item envelope of the fixture pack (e.g. ``job_relations/relations.json``)."""
    envelope = json.loads((PACK_DIR / "items" / relative).read_text(encoding="utf-8"))
    return tuple(envelope["items"])


@cache
def bank_items(item_type: str) -> tuple[dict, ...]:
    """One item type of the reference-banks fixture pack, by item type."""
    return _envelope_items(BANK_PACK_DIR, BANK_ITEM_FILES[item_type])


def _envelope_items(root: Path, relative: str) -> tuple[dict, ...]:
    envelope = json.loads((root / relative).read_text(encoding="utf-8"))
    return tuple(envelope["items"])


@dataclass(frozen=True)
class FixtureCatalog:
    """The applied fixture provider, its version and its pack store."""

    source: SeedSource
    version: SeedSourceVersion
    store: SeedPackStore


@lru_cache(maxsize=1)
def catalog_pack_files() -> dict[str, bytes]:
    """The fixture pack's files, parsed once per worker process."""
    return {
        path.relative_to(PACK_DIR).as_posix(): path.read_bytes()
        for path in sorted(PACK_DIR.rglob("*.json"))
    }


@lru_cache(maxsize=1)
def taxonomy_pack_files() -> dict[str, bytes]:
    """The pack restricted to its skills and interest tags.

    A profile-only test needs the tags its payload references, not 45 jobs:
    applying the jobs would enqueue vector work and fit rows behind the
    test's back. The bytes are the published ones; only the manifest's file
    list is narrowed.
    """
    files = dict(catalog_pack_files())
    keep = {"items/skills/skills.json", "items/interest_tags/interests.json"}
    manifest = json.loads(files["manifest.json"])
    manifest["item_files"] = [ref for ref in manifest["item_files"] if ref["path"] in keep]
    files["manifest.json"] = json.dumps(manifest, sort_keys=True).encode()
    return files


def _referenced_keys(keys: set[str], rows_by_key: dict[str, dict], field: str) -> set[str]:
    """Close ``keys`` over a ``field`` link (e.g. skill/parent_key chains)."""
    pending = list(keys)
    while pending:
        row = rows_by_key.get(pending.pop())
        parent = (row or {}).get(field)
        if parent and parent not in keys:
            keys.add(parent)
            pending.append(parent)
    return keys


@lru_cache(maxsize=1)
def catalog_min_files() -> dict[str, bytes]:
    """The pack narrowed to a few jobs and everything they reference.

    This is a **content subset**: three jobs and their referential closure,
    not the published catalog. A test that needs any row outside
    ``CATALOG_MIN_JOBS`` and its closure must use ``seeded_catalog``.

    Tests that only need "a job exists" (and the taxonomy their postings
    resolve against) apply ~30 items instead of the full 190. Job families,
    skills, interest tags, relations and career paths stay referentially
    closed, and every rewritten item file carries its new sha256.
    """
    files = dict(catalog_pack_files())
    jobs = [item for item in pack_items("job_types/jobs.json") if item["code"] in CATALOG_MIN_JOBS]
    codes = {job["code"] for job in jobs}
    paths = [item for item in pack_items("career_paths/paths.json") if item["job"] in codes]
    relations = [
        item
        for item in pack_items("job_relations/relations.json")
        if item["from"] in codes and item["to"] in codes
    ]
    families = {item["key"]: item for item in pack_items("job_families/families.json")}
    family_keys = {job["family_key"] for job in jobs}
    skills = {ref["skill_key"] for job in jobs for ref in job.get("skills") or []}
    for path in paths:
        family_keys.update(
            step["family_key"] for step in path.get("steps") or [] if step.get("family_key")
        )
        skills.update(
            step["skill_key"] for step in path.get("steps") or [] if step.get("skill_key")
        )
    skill_rows = {item["key"]: item for item in pack_items("skills/skills.json")}
    interest_keys = {key for job in jobs for key in job.get("interests") or []}
    _referenced_keys(family_keys, families, "parent_key")
    _referenced_keys(skills, skill_rows, "parent_key")

    kept = {
        "items/job_families/families.json": [
            item for key, item in families.items() if key in family_keys
        ],
        "items/skills/skills.json": [item for key, item in skill_rows.items() if key in skills],
        "items/interest_tags/interests.json": [
            item
            for item in pack_items("interest_tags/interests.json")
            if item["key"] in interest_keys
        ],
        "items/job_types/jobs.json": jobs,
        "items/career_paths/paths.json": paths,
        "items/job_relations/relations.json": relations,
    }
    manifest = json.loads(files["manifest.json"])
    for relative, items in kept.items():
        envelope = json.loads(files[relative])
        envelope["items"] = items
        files[relative] = json.dumps(envelope, sort_keys=True).encode()
    manifest["item_files"] = [
        {**ref, "sha256": sha256_hex(files[ref["path"]])}
        for ref in manifest["item_files"]
        if kept.get(ref["path"])
    ]
    files["manifest.json"] = json.dumps(manifest, sort_keys=True).encode()
    return files


def fixture_store(root: Path) -> SeedPackStore:
    """A content-addressed store rooted in the test's temporary directory."""
    return SeedPackStore(
        LocalObjectStore(
            StorageConfig(
                backend="local",
                entrypoint="server",
                local_root=root / "uploads",
                max_object_mb=10,
            ).validate()
        )
    )


def _scratch_root(root: Path | None) -> Path:
    """One process-wide store root so every fixture apply sees earlier archives.

    The provider lane resolves other approved sources' current versions while
    planning claims; a per-call temporary store made those archives invisible
    once a second fixture pack was applied.
    """
    if root is not None:
        return root
    return _SHARED_ROOT


_SHARED_ROOT = Path(tempfile.mkdtemp(prefix="career-pack-fixtures-"))


async def _apply_pack(
    db, root: Path | None, files: dict[str, bytes], *, name: str
) -> FixtureCatalog:
    store = fixture_store(_scratch_root(root))
    digest = compute_files_digest(files)
    manifest = json.loads(files["manifest.json"])
    source = SeedSource(
        name=name,
        kind="file",
        uri=digest,
        priority=100,
        trust_tier="operator",
        enabled=True,
        refresh_minutes=0,
    )
    db.add(source)
    await db.flush()
    store.put(source.id, digest, build_pack_archive(files))
    version = SeedSourceVersion(
        source_id=source.id,
        digest=digest,
        manifest=manifest,
        pack_version=str(manifest["version"]),
        schema_version=str(manifest["schema_version"]),
        status="approved",
        approved_at=datetime.now(UTC),
    )
    db.add(version)
    await db.flush()
    result = await SeedApplyService(db, packs=store, side_effects=False).apply(source, version)
    if result.status not in ("applied", "noop"):
        raise AssertionError(f"fixture pack failed to apply: {result.as_dict()}")
    return FixtureCatalog(source=source, version=version, store=store)


async def seed_category_anchors(db) -> None:
    """The catalog pack carries interest tags, so the planner needs anchors.

    On a real install the reference-banks pack publishes them; the fixture
    seeds the same anchor rows directly so a catalog-first test fixture is not
    a manual-out-of-order install.
    """
    from sqlalchemy import select

    from app.models.metric_model import MetricCategoryAnchor

    existing = {
        category for (category,) in (await db.execute(select(MetricCategoryAnchor.category))).all()
    }
    for item in bank_items("metric_category_anchors"):
        if item["category"] in existing:
            continue
        db.add(
            MetricCategoryAnchor(
                category=item["category"],
                letter=item["letter"],
                status="published",
                seed_key=item["seed_key"],
            )
        )
    await db.commit()


async def apply_catalog_pack(db, root: Path | None = None) -> FixtureCatalog:
    """Apply the whole job-catalog fixture pack as an operator file provider."""
    await seed_category_anchors(db)
    return await _apply_pack(db, root, catalog_pack_files(), name="Fixture job catalog")


async def apply_catalog_min(db, root: Path | None = None) -> FixtureCatalog:
    """Apply the narrowed job-catalog pack (a handful of jobs)."""
    await seed_category_anchors(db)
    return await _apply_pack(db, root, catalog_min_files(), name="Fixture job catalog")


async def apply_taxonomy_pack(db, root: Path | None = None) -> FixtureCatalog:
    """Apply only the pack's skills and interest tags (profile fixtures)."""
    await seed_category_anchors(db)
    return await _apply_pack(db, root, taxonomy_pack_files(), name="Fixture job taxonomy")


@lru_cache(maxsize=1)
def bank_pack_files() -> dict[str, bytes]:
    """The reference-banks fixture pack's files, parsed once per worker process."""
    return {
        path.relative_to(BANK_PACK_DIR).as_posix(): path.read_bytes()
        for path in sorted(BANK_PACK_DIR.rglob("*.json"))
    }


@lru_cache(maxsize=1)
def assessment_questions_pack_files() -> dict[str, bytes]:
    """The bank pack restricted to the assessment questions.

    A test that needs questions but not a metric bank (the no-pack contract)
    applies this subset instead of the whole reference banks.
    """
    files = dict(bank_pack_files())
    keep = {BANK_ITEM_FILES["assessment_questions"]}
    manifest = json.loads(files["manifest.json"])
    manifest["item_files"] = [ref for ref in manifest["item_files"] if ref["path"] in keep]
    files["manifest.json"] = json.dumps(manifest, sort_keys=True).encode()
    return files


async def apply_bank_pack(db, root: Path | None = None) -> FixtureCatalog:
    """Apply the reference-banks fixture pack as an operator file provider.

    Carries the assessment questions and batteries, the CV layouts, the metric
    dimensions and category anchors, and the skill packs (installed as drafts).
    """
    return await _apply_pack(db, root, bank_pack_files(), name="Fixture reference banks")


async def apply_assessment_questions_pack(db, root: Path | None = None) -> FixtureCatalog:
    """Apply only the reference-banks questions (no metric bank)."""
    return await _apply_pack(
        db, root, assessment_questions_pack_files(), name="Fixture assessment questions"
    )
