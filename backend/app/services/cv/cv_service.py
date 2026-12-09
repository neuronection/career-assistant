"""CV record service: living documents + immutable versions.

`cv_documents` holds the autosaved editor state; every compiled snapshot
becomes an immutable `cv_versions` row (unique per version, canonical
content hash per). Restore/duplicate always copy-forward.
"""

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.models.cv_model import CvDocument, CvVersion
from app.models.enums import CvVersionCreator
from app.schemas.cv import (
    CvContextRef,
    CvContextSelection,
    CvContextUpdate,
    CvDocumentCreate,
    CvDocumentUpdate,
)
from app.services.postings.engagement_service import canonical_hash


class CvService:
    """CRUD for the caller's CV records and their version snapshots."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, user_id: uuid.UUID, payload: CvDocumentCreate) -> CvDocument:
        """Create a CV record (no version yet — versions compile on save)."""
        if payload.source_document_id is not None:
            await self._require_owned_document(user_id, payload.source_document_id)
        if payload.template_id is not None:
            from app.services.cv.cv_template_service import CvTemplateService

            await CvTemplateService(self.db).get_readable(payload.template_id, user_id)
        if payload.photo_document_id is not None:
            await self._require_owned_photo(user_id, payload.photo_document_id)
        cv = CvDocument(
            user_id=user_id,
            title=payload.title,
            kind=payload.kind.value,
            target_posting_id=payload.target_posting_id,
            template_id=payload.template_id,
            photo_document_id=payload.photo_document_id,
            language=payload.language,
            page_size=payload.page_size.value,
            max_pages=payload.max_pages,
            working_content={},
            context=payload.context.model_dump(mode="json"),
            source_document_id=payload.source_document_id,
        )
        self.db.add(cv)
        await self.db.commit()
        await self.db.refresh(cv)
        return cv

    async def list_cvs(self, user_id: uuid.UUID) -> list[CvDocument]:
        """The caller's CVs, most recently touched first."""
        rows = await self.db.execute(
            select(CvDocument)
            .where(CvDocument.user_id == user_id)
            .order_by(CvDocument.updated_at.desc())
        )
        return list(rows.scalars().all())

    async def get_owned(self, cv_id: uuid.UUID, user_id: uuid.UUID) -> CvDocument:
        """Fetch a CV belonging to the caller."""
        rows = await self.db.execute(
            select(CvDocument).where(CvDocument.id == cv_id, CvDocument.user_id == user_id)
        )
        cv = rows.scalars().first()
        if cv is None:
            raise NotFoundError("CV not found")
        return cv

    async def update(
        self, cv_id: uuid.UUID, user_id: uuid.UUID, payload: CvDocumentUpdate
    ) -> CvDocument:
        """Autosave working content / metadata (never versions).

        `expected_updated_at` turns the write into a compare-and-swap
        (plan 229 S0.7): a conditional `UPDATE ... WHERE updated_at =
        :expected` with a rowcount check, so two concurrent whole-document
        writers can never silently overwrite each other. Absent = the
        pre-CAS autosave path (Plan 230 starts sending the token).
        """
        from sqlalchemy import update as sa_update

        cv = await self.get_owned(cv_id, user_id)
        expected = payload.expected_updated_at
        data = payload.model_dump(exclude_unset=True, mode="json")
        data.pop("expected_updated_at", None)
        values: dict = {}
        for field in ("title", "status", "language", "page_size", "max_pages"):
            if data.get(field) is not None:
                values[field] = data[field]
        if "target_posting_id" in data:
            values["target_posting_id"] = data["target_posting_id"]
        if "template_id" in data:
            values["template_id"] = data["template_id"]
        if "photo_document_id" in data:
            if data["photo_document_id"] is not None:
                await self._require_owned_photo(user_id, data["photo_document_id"])
            values["photo_document_id"] = data["photo_document_id"]
        if data.get("working_content") is not None:
            incoming = data["working_content"]
            self._validate_override_map(incoming.get("overrides"))
            working = dict(cv.working_content or {})
            working.update(incoming)
            values["working_content"] = working
        if data.get("context") is not None:
            # No endpoint may whole-replace `context`: pins always survive
            # a PATCH (plan 229 S0.5).
            stored = CvContextSelection.model_validate(cv.context or {})
            incoming = CvContextSelection.model_validate(data["context"])
            merged = CvContextSelection(
                mode=incoming.mode,
                include=incoming.include,
                exclude=incoming.exclude,
                synth_pins=stored.synth_pins,
            )
            values["context"] = merged.model_dump(mode="json")
        if expected is None:
            for field, value in values.items():
                setattr(cv, field, value)
            if "working_content" in values:
                flag_modified(cv, "working_content")
            if "context" in values:
                flag_modified(cv, "context")
            await self.db.commit()
            await self.db.refresh(cv)
            return cv
        if not values:
            return cv
        result = await self.db.execute(
            sa_update(CvDocument)
            .where(
                CvDocument.id == cv.id,
                CvDocument.user_id == user_id,
                CvDocument.updated_at == expected,
            )
            .values(**values)
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            await self.db.rollback()
            raise ConflictError("The CV changed since you loaded it — reload before saving.")
        await self.db.commit()
        current = await self.get_owned(cv_id, user_id)
        await self.db.refresh(current)
        return current

    async def mutate_locked_state(
        self,
        cv_id: uuid.UUID,
        user_id: uuid.UUID,
        mutate,
        *,
        expected_updated_at: datetime | None = None,
        conflict_message: str = "The CV changed since you loaded it — retry.",
    ) -> CvDocument:
        """Serialized read-modify-write of one CV's mutable state.

        PostgreSQL takes a row lock (`with_for_update`); SQLite/desktop
        ignores it, so every write is a conditional `UPDATE ... WHERE
        updated_at = :stored` with a bounded re-read/retry (plan 229
        security pass S2). `mutate(cv)` returns the column values to write.
        An explicit `expected_updated_at` makes the call a strict CAS.
        """
        from sqlalchemy import update as sa_update

        bind = self.db.bind
        dialect = bind.dialect.name if bind is not None else "sqlite"
        attempts = 1 if expected_updated_at is not None else (1 if dialect == "postgresql" else 3)
        for _attempt in range(attempts):
            statement = select(CvDocument).where(
                CvDocument.id == cv_id, CvDocument.user_id == user_id
            )
            if dialect == "postgresql":
                statement = statement.with_for_update()
            statement = statement.execution_options(populate_existing=True)
            cv = (await self.db.execute(statement)).scalars().first()
            if cv is None:
                raise NotFoundError("CV not found")
            if expected_updated_at is not None and cv.updated_at != expected_updated_at:
                await self.db.rollback()
                raise ConflictError(conflict_message)
            values = await mutate(cv)
            if not values:
                return cv
            if dialect == "postgresql":
                for field, value in values.items():
                    setattr(cv, field, value)
                    if field in ("working_content", "context"):
                        flag_modified(cv, field)
                await self.db.commit()
                await self.db.refresh(cv)
                return cv
            stored_updated = expected_updated_at or cv.updated_at
            result = await self.db.execute(
                sa_update(CvDocument)
                .where(
                    CvDocument.id == cv_id,
                    CvDocument.user_id == user_id,
                    CvDocument.updated_at == stored_updated,
                )
                .values(**values)
            )
            if result.rowcount == 1:  # type: ignore[attr-defined]
                await self.db.commit()
                current = await self.get_owned(cv_id, user_id)
                await self.db.refresh(current)
                return current
            await self.db.rollback()
        raise ConflictError(conflict_message)

    async def replace_context(
        self, cv_id: uuid.UUID, user_id: uuid.UUID, payload: CvContextUpdate
    ) -> CvDocument:
        """Replace the selection keys, preserving stored synth pins."""

        async def mutate(cv: CvDocument) -> dict:
            stored = CvContextSelection.model_validate(cv.context or {})
            selection = CvContextSelection(
                mode=payload.mode,
                include=payload.include,
                exclude=payload.exclude,
                synth_pins=stored.synth_pins,
            )
            await self._require_non_empty(cv, selection)
            return {"context": selection.model_dump(mode="json")}

        return await self.mutate_locked_state(cv_id, user_id, mutate)

    async def set_context_item(
        self,
        cv_id: uuid.UUID,
        user_id: uuid.UUID,
        source_key: str,
        item_id: str,
        included: bool,
    ) -> CvDocument:
        """One surgical per-mode include/exclude toggle (plan 229 S0.5).

        `all`: add/remove the exclude entry; `none`: add/remove the
        include entry; `custom`: inclusion adds to `include` and removes
        from `exclude`, exclusion does the reverse. Pins and the other
        dimension are preserved — this is never a whole-selection write.
        """
        from app.services.cv.cv_context_service import resolve_sources

        resolved = await resolve_sources(self.db, user_id)
        if not any(item.item_id == item_id for item in resolved.get(source_key) or []):
            raise ValidationError(f"{source_key}:{item_id} is not a profile item")

        async def mutate(cv: CvDocument) -> dict:
            selection = CvContextSelection.model_validate(cv.context or {})
            include = {(ref.source_key, ref.item_id): ref for ref in selection.include}
            exclude = {(ref.source_key, ref.item_id): ref for ref in selection.exclude}
            key = (source_key, item_id)
            if selection.mode == "all":
                if included:
                    exclude.pop(key, None)
                else:
                    exclude[key] = CvContextRef(source_key=source_key, item_id=item_id)
            elif selection.mode == "none":
                if included:
                    include[key] = CvContextRef(source_key=source_key, item_id=item_id)
                else:
                    include.pop(key, None)
            else:
                if included:
                    include[key] = CvContextRef(source_key=source_key, item_id=item_id)
                    exclude.pop(key, None)
                else:
                    exclude[key] = CvContextRef(source_key=source_key, item_id=item_id)
                    include.pop(key, None)
            updated = CvContextSelection(
                mode=selection.mode,
                include=list(include.values()),
                exclude=list(exclude.values()),
                synth_pins=selection.synth_pins,
            )
            await self._require_non_empty(cv, updated)
            return {"context": updated.model_dump(mode="json")}

        return await self.mutate_locked_state(cv_id, user_id, mutate)

    def _validate_override_map(self, overrides) -> None:
        """Every incoming override field must be renderable for its source.

        The typed model bounds the values; this gate owns the per-source
        allowlist so a `title` on `skills` or a `photo` on `basics` is
        refused before storage (plan 229 security pass S1).
        """
        from app.services.cv.cv_override_rules import override_storage_error

        if overrides is None:
            return
        if not isinstance(overrides, dict):
            raise ValidationError("working_content.overrides must be an object")
        for ref, patch in overrides.items():
            if not isinstance(patch, dict):
                raise ValidationError(f"override {ref!r} must be an object")
            source_key, separator, item_id = str(ref).partition(":")
            if not separator or not source_key or not item_id:
                raise ValidationError(f"malformed override ref {ref!r}")
            for field in patch:
                reason = override_storage_error(source_key, field)
                if reason is not None:
                    raise ValidationError(f"{ref}: {reason}")

    async def _require_non_empty(self, cv: CvDocument, selection: CvContextSelection) -> None:
        """Reuse the op's empty-outcome guard on the write endpoints."""
        from app.services.cv.cv_context_service import resolve_sources, select_items

        resolved = await resolve_sources(self.db, cv.user_id)
        kept = select_items(resolved, selection)
        if not any(kept.values()):
            raise ValidationError(
                "Refusing to deselect everything — the CV's context would be empty."
            )

    async def delete(self, cv_id: uuid.UUID, user_id: uuid.UUID) -> None:
        """Delete the CV; versions cascade, nothing else is touched."""
        cv = await self.get_owned(cv_id, user_id)
        await self.db.delete(cv)
        await self.db.commit()

    async def latest_version(self, cv_id: uuid.UUID) -> int | None:
        """Highest version number for a CV (None when never saved)."""
        rows = await self.db.execute(
            select(func.max(CvVersion.version)).where(CvVersion.cv_document_id == cv_id)
        )
        return rows.scalar_one_or_none()

    async def create_version(
        self,
        cv_id: uuid.UUID,
        user_id: uuid.UUID,
        content: dict,
        created_by: CvVersionCreator,
        context_resolution: dict | None = None,
    ) -> CvVersion:
        """Append the next immutable version snapshot."""
        cv = await self.get_owned(cv_id, user_id)
        if not content:
            raise ValidationError("Cannot save an empty CV version")
        latest = await self.latest_version(cv.id)
        version = CvVersion(
            cv_document_id=cv.id,
            version=(latest or 0) + 1,
            content=content,
            context_resolution=context_resolution or {},
            content_hash=canonical_hash(content),
            created_by=created_by.value,
        )
        self.db.add(version)
        await self.db.commit()
        await self.db.refresh(version)
        return version

    async def list_versions(self, cv_id: uuid.UUID, user_id: uuid.UUID) -> list[CvVersion]:
        """All snapshots of a CV, newest first."""
        cv = await self.get_owned(cv_id, user_id)
        rows = await self.db.execute(
            select(CvVersion)
            .where(CvVersion.cv_document_id == cv.id)
            .order_by(CvVersion.version.desc())
        )
        return list(rows.scalars().all())

    async def _require_owned_photo(self, user_id: uuid.UUID, document_id: uuid.UUID) -> None:
        from sqlalchemy import select

        from app.models.document_model import Document

        rows = await self.db.execute(
            select(Document.id).where(
                Document.id == document_id,
                Document.user_id == user_id,
                Document.kind == "photo",
            )
        )
        if rows.scalars().first() is None:
            raise NotFoundError("Photo not found")

    async def _require_owned_document(self, user_id: uuid.UUID, document_id: uuid.UUID) -> None:
        from sqlalchemy import select

        from app.models.document_model import Document

        rows = await self.db.execute(
            select(Document.id).where(Document.id == document_id, Document.user_id == user_id)
        )
        if rows.scalars().first() is None:
            raise NotFoundError("Document not found")
