"""Property tests for the CV projection invariants (plan 237, F-09)."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from app.services.cv.cv_projection import project, skill_groups

MAX_EXAMPLES = 50


def _snapshot(skills: list[dict]) -> dict:
    return {
        "basics": {"name": "Alex Sample", "email": "alex@example.com"},
        "summary": {"summary": "Evidence-based engineer."},
        "skills": skills,
    }


@settings(max_examples=MAX_EXAMPLES)
@given(
    st.lists(
        st.builds(
            dict,
            label=st.text(min_size=1, max_size=20),
            category=st.sampled_from(["programming", "tools", "", "design"]),
            level=st.integers(min_value=1, max_value=10),
        ),
        max_size=20,
    )
)
def test_skill_groups_is_permutation_invariant(skills):
    def signature(rows):
        return sorted(
            (group, sorted(str(s.get("label")) for s in members))
            for group, members in skill_groups(rows)
        )

    assert signature(skills) == signature(list(reversed(skills)))


@settings(max_examples=MAX_EXAMPLES)
@given(st.text(max_size=120))
def test_project_is_deterministic_and_does_not_mutate(snapshot_summary):
    blocks = [{"kind": "header"}, {"kind": "summary"}]
    snapshot = _snapshot([])
    snapshot["summary"] = {"summary": snapshot_summary}
    before = {"blocks": [dict(b) for b in blocks], "snapshot": dict(snapshot)}
    first = project(blocks, snapshot)
    second = project(blocks, snapshot)
    assert [b.content for b in first] == [b.content for b in second]
    assert blocks == before["blocks"]
    assert snapshot["summary"] == before["snapshot"]["summary"]


@settings(max_examples=MAX_EXAMPLES)
@given(st.integers(min_value=1, max_value=10))
def test_skill_cap_is_monotonic(limit):
    skills = [
        {"id": f"s{i}", "label": f"Skill {i}", "category": "tools", "level": 5} for i in range(10)
    ]
    block = {"kind": "skills", "props": {"title": "Skills", "max_items": limit}}
    content = project([block], _snapshot(skills))[0].content
    assert len(content) == min(limit, len(skills))
