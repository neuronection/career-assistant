"""Fold pre-plan-229 CV versions into the restorable payload (plan 229 S0.6).

Older `cv_versions.content` rows carry the compiled `snapshot`/`snapshot_index`
but no `working_content`/`context`. Restore now writes those keys back, so
this one-time migration materializes every printed row into the override
layer and freezes the selection as `mode="custom"` with the applied synth
pins. The helper is pure (a dict in, a dict out) so the migration and its
test share one implementation.

Folded rows carry `working_content["_restore_fold"] = "0023"`. The
down-revision removes the added payload ONLY from marked rows, so a version
compiled after the upgrade keeps its restorable state.
"""

from app.services.cv.cv_override_rules import STORAGE_FIELDS

SCALAR_SOURCES = {"basics", "summary"}
FOLD_MARKER = "0023"
INCLUDE_CAP = 500
PIN_CAP = 100


def _item_fields(row: dict, source_key: str) -> dict:
    """Printed fields that the write gate also accepts for this source."""
    allowed = STORAGE_FIELDS.get(source_key, set())
    return {
        key: value
        for key, value in row.items()
        if key not in ("id", "stale", "photo") and key in allowed
    }


def is_folded_version(content: dict) -> bool:
    """Whether this row was folded by revision 0023."""
    if not isinstance(content, dict):
        return False
    working = content.get("working_content")
    return isinstance(working, dict) and working.get("_restore_fold") == FOLD_MARKER


def fold_prechange_version(content: dict, context_resolution: dict) -> dict:
    """Return `content` with the restorable working content/context added."""
    if not isinstance(content, dict):
        return content
    folded = dict(content)
    if isinstance(folded.get("working_content"), dict):
        return folded
    snapshot = content.get("snapshot") or {}
    snapshot_index = content.get("snapshot_index") or {}
    overrides: dict[str, dict] = {}
    include: list[dict] = []
    for source_key, ids in snapshot_index.items():
        key = "summary" if source_key == "summary" else source_key
        rows = snapshot.get(key)
        if key in SCALAR_SOURCES:
            if isinstance(rows, dict) and rows:
                item_id = ids[0] if ids else ("summary" if key == "summary" else "basics")
                overrides[f"{key}:{item_id}"] = _item_fields(rows, source_key)
                include.append({"source_key": source_key, "item_id": item_id})
            continue
        if not isinstance(rows, list):
            continue
        for position, item_id in enumerate(ids):
            if position >= len(rows) or not isinstance(rows[position], dict):
                continue
            row = rows[position]
            overrides[f"{key}:{item_id}"] = _item_fields(row, source_key)
            include.append({"source_key": source_key, "item_id": item_id})
    synth_applied = {}
    if isinstance(context_resolution, dict):
        for ref_key, synth_id in (context_resolution.get("synth_applied") or {}).items():
            if synth_id:
                synth_applied[str(ref_key)] = str(synth_id)
    folded["working_content"] = {
        "blocks": content.get("blocks") or [],
        "overrides": overrides,
        "_restore_fold": FOLD_MARKER,
    }
    folded["context"] = {
        "mode": "custom",
        "include": include[:INCLUDE_CAP],
        "exclude": [],
        "synth_pins": dict(list(synth_applied.items())[:PIN_CAP]),
    }
    return folded


def unfold_prechange_version(content: dict) -> dict:
    """Down-revision: remove the added keys, but only from folded rows."""
    if not is_folded_version(content):
        return content
    unfolded = dict(content)
    unfolded.pop("working_content", None)
    unfolded.pop("context", None)
    return unfolded


__all__: list[str] = ["fold_prechange_version", "is_folded_version", "unfold_prechange_version"]
