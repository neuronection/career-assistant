"""One-way cleanup for stored CV state written before the write gate.

Existing `cv_documents` rows may carry override keys the renderer cannot
print (`basics.photo`, `languages.code`, …) or a `context` above the model
caps. `CvDocumentOut` re-validates `context` on every response, so a
pre-gate >100-pin row would 500 on GET; a full-map autosave would 400 on a
non-allowlisted override. Revision 0024 normalizes those rows once.
"""

from pydantic import ValidationError as PydanticValidationError

from app.schemas.cv import CvOverridePatch
from app.services.cv.cv_override_rules import override_storage_error

INCLUDE_CAP = 500
PIN_CAP = 100
OVERRIDES_CAP = 500
BLOCKS_CAP = 25


def normalize_override_patch(source_key: str, patch: dict) -> dict:
    """Filter and bound one stored override patch for the write gate."""
    filtered = {
        field: value
        for field, value in patch.items()
        if override_storage_error(source_key, field) is None
    }
    if isinstance(filtered.get("links"), list):
        filtered["links"] = [link for link in filtered["links"] if isinstance(link, dict)][:3]
    if isinstance(filtered.get("skills"), list):
        filtered["skills"] = [str(skill)[:100] for skill in filtered["skills"]][:200]
    if isinstance(filtered.get("achievements"), list):
        filtered["achievements"] = [
            entry
            for entry in filtered["achievements"]
            if isinstance(entry, dict) and str(entry.get("text") or "").strip()
        ][:12]
    try:
        typed = CvOverridePatch.model_validate(filtered)
    except PydanticValidationError:
        # A pre-gate value can still violate one scalar bound. Keep every
        # field that validates on its own instead of dropping the whole
        # patch — revision 0024 is irreversible, so a printable sibling
        # (e.g. a valid `description` beside an oversized `title`) must
        # survive.
        kept: dict = {}
        for field, value in filtered.items():
            try:
                one = CvOverridePatch.model_validate({field: value})
            except PydanticValidationError:
                continue
            kept.update(one.model_dump(mode="json", exclude_unset=True))
        return kept
    return typed.model_dump(mode="json", exclude_unset=True)


def sanitize_cv_state(working_content: dict | None, context: dict | None):
    """Return `(working_content, context, changed)` with pre-gate noise removed."""
    changed = False
    working = dict(working_content) if isinstance(working_content, dict) else {}
    if working != (working_content or {}):
        changed = True
    if isinstance(working.get("blocks"), list):
        if len(working["blocks"]) > BLOCKS_CAP:
            working["blocks"] = working["blocks"][:BLOCKS_CAP]
            changed = True
    elif "blocks" in working:
        working["blocks"] = []
        changed = True
    overrides = working.get("overrides")
    if isinstance(overrides, dict):
        clean: dict[str, dict] = {}
        for ref, patch in overrides.items():
            if not isinstance(patch, dict):
                changed = True
                continue
            source_key, separator, _item_id = str(ref).partition(":")
            if not separator:
                changed = True
                continue
            fields = normalize_override_patch(source_key, patch)
            if fields != patch:
                changed = True
            if fields:
                clean[ref] = fields
            else:
                changed = True
        if len(clean) > OVERRIDES_CAP:
            clean = dict(list(clean.items())[:OVERRIDES_CAP])
            changed = True
        if clean != overrides:
            changed = True
        working["overrides"] = clean
    elif overrides is not None:
        working["overrides"] = {}
        changed = True

    ctx = dict(context) if isinstance(context, dict) else {}
    if ctx != (context or {}):
        changed = True
    for key in ("include", "exclude"):
        refs = ctx.get(key)
        if isinstance(refs, list) and len(refs) > INCLUDE_CAP:
            ctx[key] = refs[:INCLUDE_CAP]
            changed = True
        elif not isinstance(refs, list) and refs is not None:
            ctx[key] = []
            changed = True
    pins = ctx.get("synth_pins")
    if isinstance(pins, dict):
        clean_pins = {
            str(key): str(value)
            for key, value in pins.items()
            if ":" in str(key) and isinstance(value, str) and len(str(value)) <= 64
        }
        if len(clean_pins) > PIN_CAP:
            clean_pins = dict(list(clean_pins.items())[:PIN_CAP])
        if clean_pins != pins:
            ctx["synth_pins"] = clean_pins
            changed = True
    elif pins is not None:
        ctx["synth_pins"] = {}
        changed = True
    return working, ctx, changed


__all__ = ["normalize_override_patch", "sanitize_cv_state"]
