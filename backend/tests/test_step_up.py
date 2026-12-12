"""Step-up posture guard (plan 88b task 2).

Career records a dated ADR-0082 delta instead of claiming a re-auth step-up
mechanism that does not exist. This test keeps the delta honest and dated.
"""

from pathlib import Path


def test_step_up_is_recorded_as_a_dated_delta() -> None:
    security = Path(__file__).resolve().parents[2] / "docs" / "dev" / "security.md"
    text = security.read_text(encoding="utf-8")

    assert "Step-up is a recorded delta, not a mechanism" in text
    assert "auth-kit now\n  exposes a step-up seam" in text
    assert 'step_up_mode="delta"' in text
    assert "Admin-surface delta — career" in text
    assert 'mode: "delta"' in text
    assert 'owner: "career"' in text
    assert 'expiry: "2027-02-01"' in text
