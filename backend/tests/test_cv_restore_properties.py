"""Property tests for the CV restore fold round-trip (plan 237, F-09)."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from app.services.cv.cv_restore_fold import (
    fold_prechange_version,
    is_folded_version,
    unfold_prechange_version,
)

MAX_EXAMPLES = 50
json_scalar = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(),
    st.floats(allow_nan=False, allow_infinity=False),
    st.text(max_size=20),
)


@settings(max_examples=MAX_EXAMPLES)
@given(st.dictionaries(st.text(max_size=12), json_scalar, max_size=6))
def test_fold_unfold_round_trip(content):
    folded = fold_prechange_version(dict(content), {})
    assert is_folded_version(folded)
    assert unfold_prechange_version(folded) == content


@settings(max_examples=MAX_EXAMPLES)
@given(st.dictionaries(st.text(max_size=12), json_scalar, max_size=6))
def test_unfold_is_idempotent(content):
    folded = fold_prechange_version(dict(content), {})
    once = unfold_prechange_version(folded)
    assert unfold_prechange_version(once) == once
