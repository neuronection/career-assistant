"""Fold pre-change CV versions into the restorable payload (plan 229 S0.6).

Old `cv_versions.content` rows carry the compiled `snapshot`/`snapshot_index`
but no `working_content`/`context`. Restore now writes those keys back, so
this one-time migration materializes every printed row into the override
layer and freezes the selection as `mode="custom"` with the applied synth
pins. The helper is pure (a dict in, a dict out) so the migration and its
test share one implementation.
"""

SCALAR_SOURCES = {"basics", "summary"}


def _item_fields(row: dict) -> dict:
    """Every printed field of one snapshot row (drops bookkeeping keys)."""
    return {key: value for key, value in row.items() if key not in ("id", "stale", "photo")}


def fold_legacy_version(content: dict, context_resolution: dict) -> dict:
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
                overrides[f"{key}:{item_id}"] = dict(rows)
                include.append({"source_key": source_key, "item_id": item_id})
            continue
        if not isinstance(rows, list):
            continue
        for position, item_id in enumerate(ids):
            if position >= len(rows) or not isinstance(rows[position], dict):
                continue
            row = rows[position]
            overrides[f"{key}:{item_id}"] = _item_fields(row)
            include.append({"source_key": source_key, "item_id": item_id})
    synth_applied = {}
    if isinstance(context_resolution, dict):
        for ref_key, synth_id in (context_resolution.get("synth_applied") or {}).items():
            if synth_id:
                synth_applied[str(ref_key)] = str(synth_id)
    folded["working_content"] = {
        "blocks": content.get("blocks") or [],
        "overrides": overrides,
    }
    folded["context"] = {
        "mode": "custom",
        "include": include,
        "exclude": [],
        "synth_pins": synth_applied,
    }
    return folded


def unfold_legacy_version(content: dict) -> dict:
    """Down-revision: remove the keys this fold added."""
    if not isinstance(content, dict):
        return content
    folded = dict(content)
    folded.pop("working_content", None)
    folded.pop("context", None)
    return folded


__all__: list[str] = ["fold_legacy_version", "unfold_legacy_version"]
