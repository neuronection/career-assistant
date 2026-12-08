"""CV builder service: context resolution → preview/compile.

Compile is deterministic: (template content, resolved snapshot, page
options) → rendered HTML + metrics + an immutable `cv_versions` snapshot
whose `context_resolution` traces every rendered value to its
`{source_key, item_id}`. Working-content edits are field patches
(`overrides`) applied after resolution — the profile stays the single
source of truth.
"""

from dataclasses import asdict
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import settings
from app.core.errors import ValidationError
from app.models.cv_model import CvDocument, CvVersion
from app.models.cv_template_model import CvTemplate
from app.models.enums import CvTemplateStatus, CvVersionCreator
from app.schemas.cv import CvContextSelection
from app.schemas.cv_template import TemplateContent
from app.services.cv.cv_blocks import validate_blocks
from app.services.cv.cv_context_service import CvResolution, apply_overrides, resolve
from app.services.cv.cv_renderer import RenderMetrics, render_cv
from app.services.cv.cv_service import CvService
from app.services.cv.cv_template_service import CvTemplateService
from app.services.postings.engagement_service import canonical_hash

FALLBACK_CONTENT: dict = {
    "blocks": [
        {"kind": "header"},
        {"kind": "summary"},
        {
            "kind": "items",
            "props": {"title": "Work Experience", "source_key": "experience"},
        },
        {
            "kind": "items",
            "props": {"title": "Education", "source_key": "education"},
        },
        {"kind": "skills", "props": {"title": "Skills"}},
        {"kind": "languages", "props": {"title": "Languages"}},
    ]
}


def _annotate_snapshot_ids(snapshot: dict, snapshot_index: dict[str, list[str]]) -> None:
    """Stamp each snapshot row with its context item id (plan 72.1).

    `snapshot_index` maps source key → row ids positionally, so the
    pairing is positional; scalar payloads are skipped. Renderer-side
    ordering (`ItemsBlockProps.order`) reads the stamped `id`.
    """
    for source_key, ids in snapshot_index.items():
        rows = snapshot.get(source_key)
        if not isinstance(rows, list):
            continue
        for position, item_id in enumerate(ids):
            if position < len(rows) and isinstance(rows[position], dict):
                rows[position]["id"] = item_id


class CvBuilderService:
    """Preview / compile / restore / duplicate over one user's CVs."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.cvs = CvService(db)

    async def resolution(self, cv: CvDocument) -> CvResolution:
        """Resolve the CV's stored selection (default: include everything).

        In `prefer` synth mode (plan 62), matched synthesized variants
        swap their text in before overrides; the applied map rides
        `resolution.synth_applied` and lands in the version's trace at
        compile. Snapshot rows are annotated with their context item id
        (positional `snapshot_index` pairing) so block rendering can
        honor `props.order`, and the plan-72 `synth` key lists the
        applying variants for this CV's language/posting."""
        selection = (
            CvContextSelection.model_validate(cv.context) if cv.context else CvContextSelection()
        )
        resolved = await resolve(
            self.db, cv.user_id, selection, photo_document_id=cv.photo_document_id
        )
        if selection.synth_pins:
            from app.services.cv.cv_synth_service import CvSynthService

            resolved.synth_applied = await CvSynthService(self.db).apply_to_resolution(
                cv, resolved, pins=selection.synth_pins
            )
        _annotate_snapshot_ids(resolved.snapshot, resolved.snapshot_index)
        entries = await self._synth_snapshot(cv, resolved, pins=selection.synth_pins)
        if entries:
            resolved.snapshot["synth"] = entries
        return resolved

    async def _synth_snapshot(
        self, cv: CvDocument, resolved, pins: dict | None = None
    ) -> list[dict]:
        """Applying synthesized variants for this CV (plan 72, 72.1).

        Winner per resolved ref (`match_for_user` precedence: active →
        language → posting-scoped beats generic → default variant_key →
        newest), deduped to one entry per distinct variant so a
        multi-ref variant lists once. Variants already overlay-applied
        in `prefer` mode are excluded — their text renders inside the
        referenced item. A PINNED ref never lists here (pin
        exclusivity): the star decides what renders for that item, and
        when it cannot apply the profile text does — never another
        variant's text. Stale variants are NOT filtered (overlay
        parity)."""
        from app.services.cv.cv_synth_service import CvSynthService

        refs = [
            (source_key, item_id)
            for source_key, ids in resolved.snapshot_index.items()
            for item_id in ids
        ]
        if not refs:
            return []
        pinned_refs: set[tuple[str, str]] = set()
        for pin_key in pins or {}:
            source_key, _, item_id = pin_key.partition(":")
            if source_key and item_id:
                pinned_refs.add((source_key, item_id))
        matches = await CvSynthService(self.db).match_for_user(
            cv.user_id,
            cv.language,
            cv.target_posting_id,
            refs=refs,
            pins=pins,
        )
        excluded = set((resolved.synth_applied or {}).values())
        labels = {item.item_id: item.label for item in resolved.items}
        entries: list[dict] = []
        seen: set[str] = set()
        for _source_key, item_id in refs:
            if (_source_key, item_id) in pinned_refs:
                # Pin exclusivity: the star is the user's explicit choice
                # for this item — when it cannot apply, the profile text
                # renders; another variant's text never jumps in.
                continue
            variant = matches.get((_source_key, item_id))
            if variant is None or str(variant.id) in seen:
                continue
            if str(variant.id) in excluded:
                continue
            seen.add(str(variant.id))
            payload = variant.payload or {}
            if not (payload.get("description") is not None or payload.get("summary")):
                # Plan 110 AD4b: bullets-only winners apply THROUGH their
                # item (field presence) — an empty highlights block row
                # would render a title-less duplicate.
                continue
            source_refs = [
                {
                    "source_key": ref["source_key"],
                    "item_id": ref["item_id"],
                    "label": labels.get(ref["item_id"])
                    or (variant.payload.get("title") if isinstance(variant.payload, dict) else None)
                    or variant.variant_key,
                }
                for ref in variant.source_refs
            ]
            payload = variant.payload or {}
            title = (payload.get("title") if isinstance(payload, dict) else None) or (
                source_refs[0]["label"] if source_refs else variant.variant_key
            )
            entries.append(
                {
                    "id": str(variant.id),
                    "title": title,
                    "description": payload.get("description") or payload.get("summary") or "",
                    "achievements": payload.get("achievements") or [],
                    "source_refs": source_refs,
                }
            )
        return entries

    async def template_row(self, cv: CvDocument) -> CvTemplate | None:
        """The template row a CV renders with (explicit → canonical bank).

        The fresh-CV default is pinned to the bank's `ats-classic` entry
        by key: `ORDER BY title` is collation-dependent (the 41b.2 dev-db
        image switch silently flipped the pick), so the default must not
        ride string sorting.
        """
        if cv.template_id is not None:
            return await CvTemplateService(self.db).get_readable(cv.template_id, cv.user_id)
        rows = await self.db.execute(
            select(CvTemplate)
            .where(
                CvTemplate.author_key == "bank",
                CvTemplate.status != CvTemplateStatus.RETIRED.value,
            )
            .order_by(
                CvTemplate.key != "ats-classic",
                CvTemplate.title.asc(),
                CvTemplate.version.desc(),
            )
        )
        return rows.scalars().first()

    async def template_content(self, cv: CvDocument) -> tuple[TemplateContent, str | None]:
        """The template package a CV renders with.

        Returns the content and the resolved template id (None for the
        built-in fallback used on fresh installs without the reference banks).
        """
        template = await self.template_row(cv)
        if template is not None:
            return TemplateContent.model_validate(template.content), str(template.id)
        return TemplateContent.model_validate(FALLBACK_CONTENT), None

    async def render_state(self, cv: CvDocument) -> tuple[str, dict, CvResolution, RenderMetrics]:
        """Render the CV's current state: html, version payload, resolution."""
        resolution = await self.resolution(cv)
        template_content, template_id = await self.template_content(cv)
        working = cv.working_content or {}
        blocks = working.get("blocks") or template_content.blocks
        validate_blocks(blocks)
        render_input = template_content.model_copy(update={"blocks": blocks})
        snapshot = apply_overrides(
            resolution.snapshot,
            resolution.snapshot_index,
            working.get("overrides") or {},
        )
        # Pin > override > source: the starred variant re-asserts its
        # own fields AFTER the override layer (an older captured patch
        # must not mute the pinned variant's text).
        selection = cv.context or {}
        if selection.get("synth_pins") if isinstance(selection, dict) else None:
            from app.services.cv.cv_synth_service import CvSynthService

            await CvSynthService(self.db).pin_overlay_snapshot(
                cv.user_id,
                str(cv.language or "en"),
                cv.target_posting_id,
                selection.get("synth_pins") or {},
                snapshot,
                resolution.snapshot_index,
            )
        result = render_cv(
            render_input,
            snapshot,
            page_size=cv.page_size,
            max_pages=cv.max_pages,
            language=str(cv.language or "en"),
        )
        payload = {
            "template_id": template_id,
            "blocks": blocks,
            "design": template_content.design.model_dump(mode="json"),
            "pages": template_content.pages.model_dump(mode="json"),
            "snapshot": snapshot,
            "snapshot_index": resolution.snapshot_index,
            # Restore fidelity (plan 229 S0.6): the immutable version keeps
            # the exact working state and selection it was compiled from.
            "working_content": {
                **working,
                "blocks": blocks,
                "overrides": dict(working.get("overrides") or {}),
            },
            "context": dict(cv.context or {}),
        }
        return result.html, payload, resolution, result.metrics

    async def preview(self, cv: CvDocument) -> tuple[str, dict, CvResolution, list[dict]]:
        """Render the current state WITHOUT creating a version."""
        html, payload, resolution, metrics = await self.render_state(cv)
        return html, asdict(metrics), resolution, payload["blocks"]

    async def snapshot_for_cv(self, cv: CvDocument, *, with_overrides: bool = True) -> dict:
        """The CV's resolved snapshot (editor overrides on by default).

        Readers other than the builder (template gallery previews,
        copier experiments) render the same data full-state renderers
        see — resolution + working-state overrides — without touching
        templates or versions."""
        resolution = await self.resolution(cv)
        if not with_overrides:
            return resolution.snapshot
        working = cv.working_content or {}
        snapshot = apply_overrides(
            resolution.snapshot,
            resolution.snapshot_index,
            working.get("overrides") or {},
        )
        context = cv.context or {}
        pins = context.get("synth_pins") if isinstance(context, dict) else None
        if pins:
            from app.services.cv.cv_synth_service import CvSynthService

            await CvSynthService(self.db).pin_overlay_snapshot(
                cv.user_id,
                str(cv.language or "en"),
                cv.target_posting_id,
                pins,
                snapshot,
                resolution.snapshot_index,
            )
        return snapshot

    async def compile(
        self,
        cv: CvDocument,
        created_by: CvVersionCreator = CvVersionCreator.USER_SAVE,
    ) -> tuple[CvVersion, str, dict]:
        """Snapshot the current state as the next immutable version."""
        html, payload, resolution, metrics = await self.render_state(cv)
        if not resolution.items and not (cv.working_content or {}).get("overrides"):
            raise ValidationError("Nothing to compile: the context selection resolves no items")
        version = await self.cvs.create_version(
            cv.id,
            cv.user_id,
            payload,
            created_by,
            context_resolution={
                "resolved_at": resolution.resolved_at.isoformat(),
                "items": resolution.item_refs(),
                "synth_applied": getattr(resolution, "synth_applied", {}) or {},
            },
        )
        # Reads never write (plan 229 S0.7): a variant is "used" when the
        # CV is compiled/exported, not every time the UI polls a preview.
        applied = {
            value for value in (getattr(resolution, "synth_applied", {}) or {}).values() if value
        }
        if applied:
            import uuid as _uuid

            from app.services.cv.cv_synth_service import CvSynthService

            ids = []
            for value in applied:
                try:
                    ids.append(_uuid.UUID(str(value)))
                except ValueError:
                    continue
            if ids:
                await CvSynthService(self.db).mark_used(ids)
        return version, html, asdict(metrics)

    async def render_version(self, cv: CvDocument, version: CvVersion) -> str:
        """Render an immutable snapshot exactly as it was compiled."""
        content = version.content or {}
        template_content = TemplateContent.model_validate(
            {
                "blocks": content.get("blocks") or FALLBACK_CONTENT["blocks"],
                "design": content.get("design") or {},
                "pages": content.get("pages") or {},
            }
        )
        result = render_cv(
            template_content,
            content.get("snapshot") or {},
            page_size=cv.page_size,
            max_pages=cv.max_pages,
            language=str(cv.language or "en"),
        )
        return result.html

    async def thumbnail_png_cached(self, cv: CvDocument) -> tuple[bytes, str]:
        """First-page PNG of the CV's current state, render-hash cached.

        `previews/cv/{cv_id}/{render_hash}-p1.png` under the data dir —
        the hash is `canonical_hash` of the would-be version payload (the
        same value the next compile stores), so any edit, template or
        photo change simply misses. Only the newest thumbnail per CV is
        kept; older ones are pruned. A cache miss needs the print engine:
        `PDFEngineUnavailable` propagates for the 503 capability answer.
        """
        from app.services.cv.cv_pdf_service import (
            PDFEngineUnavailable,
            measure_pages,
            thumbnail_image,
        )

        html, payload, _resolution, _metrics = await self.render_state(cv)
        render_hash = canonical_hash(payload)
        cache_dir = Path(settings.data_dir) / "previews" / "cv" / str(cv.id)
        cache_path = cache_dir / f"{render_hash}-p1.png"
        if cache_path.exists():
            return cache_path.read_bytes(), render_hash
        measure = await measure_pages(html, page_size=str(cv.page_size), max_images=1)
        if not measure.images:
            raise PDFEngineUnavailable(
                "The CV preview could not be rendered — the print engine may be missing."
            )
        _mime, png = thumbnail_image(measure.images[0][1])
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache_path.write_bytes(png)
        for stale in cache_dir.glob("*-p1.png"):
            if stale.name != cache_path.name:
                stale.unlink(missing_ok=True)
        return png, render_hash

    async def restore(self, cv: CvDocument, version: CvVersion) -> CvDocument:
        """Copy a version's full working state and context forward.

        No runtime fallback: pre-change rows are folded by the S0.6 data
        migration, so a version without `working_content`/`context` is
        reported honestly instead of guessing a shape. If the template's
        current version differs, layout follows the current template; the
        saved text/order/context/pins are what restore owns.
        """
        from uuid import UUID

        content = version.content or {}
        working = content.get("working_content")
        if not isinstance(working, dict):
            raise ValidationError(
                "Version carries no working content — recompile it before restoring"
            )
        blocks = working.get("blocks")
        if not blocks:
            raise ValidationError("Version carries no blocks")
        validate_blocks(blocks)
        context = content.get("context")
        if not isinstance(context, dict):
            raise ValidationError("Version carries no context selection")
        cv.working_content = dict(working)
        cv.context = dict(context)
        template_id = content.get("template_id")
        if template_id:
            from app.services.cv.cv_template_service import CvTemplateService

            template = await CvTemplateService(self.db).get_readable(
                UUID(str(template_id)), cv.user_id
            )
            cv.template_id = template.id
        else:
            cv.template_id = None
        flag_modified(cv, "working_content")
        flag_modified(cv, "context")
        self.db.add(cv)
        await self.db.commit()
        await self.db.refresh(cv)
        return cv

    async def duplicate(self, cv: CvDocument) -> CvDocument:
        """Copy the CV (metadata + working state); versions stay behind."""
        copy = CvDocument(
            user_id=cv.user_id,
            title=cv.title[:193] + " (copy)",
            kind=cv.kind,
            target_posting_id=cv.target_posting_id,
            template_id=cv.template_id,
            language=cv.language,
            page_size=cv.page_size,
            max_pages=cv.max_pages,
            status="draft",
            working_content=dict(cv.working_content or {}),
            context=dict(cv.context or {}),
            source_document_id=cv.source_document_id,
        )
        self.db.add(copy)
        await self.db.commit()
        await self.db.refresh(copy)
        return copy

    async def context_status(self, cv: CvDocument) -> dict:
        """Diff the current resolution against the latest compiled baseline."""
        rows = await self.db.execute(
            select(CvVersion)
            .where(CvVersion.cv_document_id == cv.id)
            .order_by(CvVersion.version.desc())
            .limit(1)
        )
        latest = rows.scalars().first()
        resolution = await self.resolution(cv)
        current = {(ref["source_key"], ref["item_id"]): ref for ref in resolution.item_refs()}
        if latest is None:
            return {
                "has_baseline": False,
                "stale": False,
                "changed": [],
                "added": [],
                "removed": [],
            }
        baseline = {
            (item["source_key"], item["item_id"]): item
            for item in (latest.context_resolution or {}).get("items") or []
        }
        changed, added, removed = [], [], []
        for key, ref in current.items():
            base = baseline.get(key)
            if base is None:
                added.append(ref)
            elif base.get("updated_at") != ref["updated_at"]:
                changed.append(ref)
        for key, ref in baseline.items():
            if key not in current:
                removed.append(ref)
        return {
            "has_baseline": True,
            "stale": bool(changed or added or removed),
            "changed": changed,
            "added": added,
            "removed": removed,
        }
