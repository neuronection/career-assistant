"""One-way cleanup for stored CV state written before the write gate.

Existing `cv_documents` rows may carry override keys the renderer cannot
print (`basics.photo`, `languages.code`, …) or a `context` above the model
caps. `CvDocumentOut` re-validates `context` on every response, so a legacy
>100-pin row would 500 on GET; a full-map autosave would 400 on a
non-allowlisted override. Revision 0024 normalizes those rows once.
"""

from app.services.cv.cv_override_rules import override_storage_error

INCLUDE_CAP = 500
PIN_CAP = 100


def sanitize_cv_state(working_content: dict | None, context: dict | None):
    """Return `(working_content, context, changed)` with legacy noise removed."""
    changed = False
    working = dict(working_content or {})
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
            fields = {
                field: value
                for field, value in patch.items()
                if override_storage_error(source_key, field) is None
            }
            if fields != patch:
                changed = True
            if fields:
                clean[ref] = fields
            else:
                changed = True
        if clean != overrides:
            changed = True
        working["overrides"] = clean
    elif overrides is not None:
        working["overrides"] = {}
        changed = True

    ctx = dict(context or {})
    for key in ("include", "exclude"):
        refs = ctx.get(key)
        if isinstance(refs, list) and len(refs) > INCLUDE_CAP:
            ctx[key] = refs[:INCLUDE_CAP]
            changed = True
    pins = ctx.get("synth_pins")
    if isinstance(pins, dict) and len(pins) > PIN_CAP:
        ctx["synth_pins"] = dict(list(pins.items())[:PIN_CAP])
        changed = True
    return working, ctx, changed


__all__ = ["sanitize_cv_state"]
