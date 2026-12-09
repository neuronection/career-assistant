"""Property tests for the CV override precedence rules (plan 237, F-09)."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from app.services.cv.cv_override_rules import (
    ACHIEVEMENT_FIELD,
    OVERRIDE_FIELDS,
    override_field_error,
    override_storage_error,
    payload_owned_fields,
)

MAX_EXAMPLES = 50
SOURCES = sorted(OVERRIDE_FIELDS)
FIELDS = sorted(
    {field for fields in OVERRIDE_FIELDS.values() for field in fields}
    | {"not_a_field", ACHIEVEMENT_FIELD}
)


@settings(max_examples=MAX_EXAMPLES)
@given(st.sampled_from(SOURCES), st.sampled_from(FIELDS))
def test_set_override_is_exactly_the_renderable_allowlist(source, field):
    refused = override_field_error(source, field) is not None
    allowed = field in OVERRIDE_FIELDS[source] and field != ACHIEVEMENT_FIELD
    assert refused is not allowed


@settings(max_examples=MAX_EXAMPLES)
@given(st.sampled_from(("experience", "projects", "volunteer")))
def test_storage_allows_bullets_where_the_renderer_has_them(source):
    assert override_storage_error(source, ACHIEVEMENT_FIELD) is None
    assert override_field_error(source, ACHIEVEMENT_FIELD) is not None


@settings(max_examples=MAX_EXAMPLES)
@given(
    st.dictionaries(
        st.text(max_size=10), st.one_of(st.none(), st.text(max_size=10), st.booleans()), max_size=6
    )
)
def test_payload_owned_fields_is_a_subset_of_the_three_payload_fields(payload):
    assert payload_owned_fields(payload) <= {"description", "summary", ACHIEVEMENT_FIELD}
