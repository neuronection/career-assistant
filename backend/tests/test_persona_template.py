"""Plan 87a T2: restricted template dialect, allowlist, caps and safety."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from app.ai.personas import render as render_mod
from app.ai.personas.authoring import validate_authoring_template
from app.ai.personas.render import (
    MAX_RENDERED_BYTES,
    MAX_TEMPLATE_BYTES,
    TemplateError,
    render,
    render_safe,
    render_with_fallback,
)
from app.ai.personas.variables import ALLOWED_VARIABLES

CONTEXT = {
    "now": "2026-12-11T09:30:00+00:00",
    "today": "2026-12-11",
    "day_of_week": "Friday",
    "locale": "en",
    "user": {"display_name": "Ada Lovelace", "first_name": "Ada"},
    "product": {"name": "Career Assistant", "version": "0.22.0"},
    "conversation": {"title": "Career chat"},
    "response_language": "auto",
}


def test_allowed_variables_and_dot_paths_render():
    out = render(
        "Hi {{ user.first_name }}, today is {{today}} ({{ day_of_week }}).",
        CONTEXT,
        ALLOWED_VARIABLES,
    )
    assert out == "Hi Ada, today is 2026-12-11 (Friday)."


def test_unknown_variable_is_typed_with_the_token():
    with pytest.raises(TemplateError) as excinfo:
        render("{{ unknown }}", CONTEXT, ALLOWED_VARIABLES)
    assert excinfo.value.code == "unknown_variable"
    assert excinfo.value.token == "unknown"


def test_expression_loops_conditionals_and_includes_are_rejected():
    cases = [
        ("{{ 1 + 2 }}", {"unsupported_syntax"}),
        ("{% for x in y %}{{ x }}{% endfor %}", {"unsupported_syntax", "unknown_variable"}),
        ("{% if x %}yes{% endif %}", {"unsupported_syntax"}),
        ("{% include 'other' %}", {"unsupported_syntax"}),
        ("{{ user.name | upper }}", {"unsupported_syntax"}),
    ]
    for template, allowed_codes in cases:
        outcome = render_safe(template, CONTEXT, ALLOWED_VARIABLES)
        assert outcome["ok"] is False, template
        assert outcome["error"]["code"] in allowed_codes, template


def test_attribute_traversal_and_dunder_are_rejected():
    for template in (
        "{{ cycler.__init__.__globals__.os.popen('id').read() }}",
        "{{ ''.__class__.__mro__ }}",
        "{{ user.__dict__ }}",
    ):
        outcome = render_safe(template, CONTEXT, ALLOWED_VARIABLES)
        assert outcome["ok"] is False, template
        assert outcome["error"]["code"] in {"unknown_variable", "unsupported_syntax"}


def test_template_size_and_substitution_caps():
    with pytest.raises(TemplateError) as excinfo:
        render("a" * (MAX_TEMPLATE_BYTES + 1), CONTEXT, ALLOWED_VARIABLES)
    assert excinfo.value.code == "template_too_large"

    with pytest.raises(TemplateError) as excinfo:
        render("{{ now }}" * 101, CONTEXT, ALLOWED_VARIABLES)
    assert excinfo.value.code in {"too_many_substitutions", "unknown_variable"}


def test_rendered_output_truncates_at_the_utf8_boundary():
    huge = "é" * (MAX_RENDERED_BYTES // 2 + 10)
    out = render("{{ now }}", {"now": huge}, ALLOWED_VARIABLES)
    assert len(out.encode("utf-8")) <= MAX_RENDERED_BYTES
    assert out  # never a crash/mid-codepoint decode error


def test_render_falls_back_to_last_good_and_booleans_are_stringified():
    outcome = render_with_fallback(
        "{{ missing }}", CONTEXT, ALLOWED_VARIABLES, "Fallback {{ user.first_name }}"
    )
    assert outcome["ok"] is True
    assert outcome["output"] == "Fallback Ada"
    assert outcome["used_fallback"] is True

    assert render("{{ flag }}", {"flag": True}, ("flag",)) == "true"


def test_no_top_level_jinja_import():
    source = Path(render_mod.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    top_level = [node for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom))]
    imported: set[str] = set()
    for node in top_level:
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif node.module:
            imported.add(node.module.split(".")[0])
    assert "jinja2" not in imported


def test_authoring_rejects_engine_escalation_and_unknown_variables():
    assert validate_authoring_template("Hi {{ user.first_name }}") == "restricted"
    with pytest.raises(TemplateError) as excinfo:
        validate_authoring_template("Hi", requested_engine="jinja_sandboxed")
    assert excinfo.value.code == "engine_forbidden"
    with pytest.raises(TemplateError) as excinfo:
        validate_authoring_template("{{ nope }}")
    assert excinfo.value.code == "unknown_variable"
