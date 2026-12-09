"""Property tests for the CV context fold caps (plan 237, F-09)."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from app.services.cv.cv_restore_fold import INCLUDE_CAP, PIN_CAP, fold_prechange_version

MAX_EXAMPLES = 50


@settings(max_examples=MAX_EXAMPLES)
@given(
    st.dictionaries(st.text(max_size=8), st.text(max_size=8), max_size=12),
    st.dictionaries(st.text(max_size=8), st.text(max_size=8), max_size=12),
)
def test_fold_caps_includes_and_pins(snapshot_index, synth_applied):
    folded = fold_prechange_version(
        {"snapshot": {}, "snapshot_index": snapshot_index},
        {"synth_applied": synth_applied},
    )
    context = folded["context"]
    assert context["mode"] == "custom"
    assert len(context["include"]) <= INCLUDE_CAP
    assert len(context["synth_pins"]) <= PIN_CAP
