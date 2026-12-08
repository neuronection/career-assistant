"""CV override write rules: one precedence order, one field allowlist.

The renderer prints `pin > override > source` per field (plan 229 S0.1).
These helpers keep the write side honest: a field a source/renderer never
prints is refused, achievements have their own writer (`set_bullets`), and
a field owned by a pinned variant cannot be silently shadowed by an
override — the caller must edit the version or detach the pin first.
"""

from app.schemas.cv_synth import CvSynthPayload

# Fields the renderer can actually print per context source. An override
# for anything else would be stored but invisible (the copilot must never
# report a success the document drops).
OVERRIDE_FIELDS: dict[str, set[str]] = {
    "basics": {"name", "headline", "email", "phone", "location", "links"},
    "summary": {"summary"},
    "experience": {"kind", "title", "org", "start", "end", "description", "skills", "links"},
    "projects": {"kind", "title", "org", "start", "end", "description", "skills", "links"},
    "volunteer": {"kind", "title", "org", "start", "end", "description", "skills", "links"},
    "education": {"title", "org", "start", "end", "description"},
    "certifications": {"title", "org", "start", "end"},
    "achievements": {"title", "issuer", "date", "kind"},
    "skills": {"label", "level", "category"},
    "languages": {"label", "level"},
    "interests": {"label"},
}
ACHIEVEMENT_FIELD = "achievements"

# Storage accepts the canonical achievements list (written by `set_bullets`
# and carried in the full-map autosave); `set_override` still refuses it.
STORAGE_FIELDS: dict[str, set[str]] = {
    source: set(fields) for source, fields in OVERRIDE_FIELDS.items()
}
for _source in ("experience", "projects", "volunteer"):
    STORAGE_FIELDS[_source].add(ACHIEVEMENT_FIELD)

PIN_EDIT_REASON = "this item is pinned — edit the version or unpin it"


def override_storage_error(source_key: str, field: str) -> str | None:
    """Reason a stored override field is refused (achievements allowed)."""
    allowed = STORAGE_FIELDS.get(source_key)
    if allowed is None:
        return f"unknown context source {source_key!r}"
    if field not in allowed:
        return f"{source_key}.{field} is not renderable on a CV"
    return None


def override_field_error(source_key: str, field: str) -> str | None:
    """Reason a `set_override` write is refused, or None when allowed."""
    allowed = OVERRIDE_FIELDS.get(source_key)
    if allowed is None:
        return f"unknown context source {source_key!r}"
    if field == ACHIEVEMENT_FIELD:
        return "bullets are edited through set_bullets, not set_override"
    if field not in allowed:
        return f"{source_key}.{field} is not renderable on a CV"
    return None


def payload_owned_fields(payload: dict | None) -> set[str]:
    """Fields a pinned variant's payload actually replaces at render.

    Mirrors `swap_variant_payload`: `description` is owned when present
    (including an empty string), `summary` when non-empty, and
    `achievements` when the row carries bullets or the explicit
    `omit_bullets` deal."""
    synth = payload or {}
    if not isinstance(synth, dict):
        return set()
    fields: set[str] = set()
    if synth.get("description") is not None:
        fields.add("description")
    if synth.get("summary"):
        fields.add("summary")
    if synth.get("omit_bullets") or synth.get("achievements"):
        fields.add(ACHIEVEMENT_FIELD)
    return fields


def typed_override_fields(payload: dict | None) -> set[str]:
    """Validate a variant payload through the typed schema, then own its fields."""
    try:
        typed = CvSynthPayload.model_validate(payload or {})
    except Exception:
        return payload_owned_fields(payload)
    return payload_owned_fields(typed.model_dump(mode="json"))
