"""Restricted ``{{variable}}`` template renderer for Python products.

The user/tenant dialect is deliberately not a template language. A template may
contain literal text and dot-path variable substitutions only::

    Hello {{user.first_name}}, today is {{today}}.

There are no expressions, arithmetic, filters, loops, conditionals, includes,
imports, macros or attribute/method traversal. A template cannot execute code.
Unknown variables fail at save; the render path returns a typed error so the
caller can fall back to the same persona's last-good version and audit it.

Caps (plan 87 §4.6): 8 KiB template, 16 KiB rendered, 100 substitutions. A
rendered value is truncated at the UTF-8 boundary; template over-limit and too
many substitutions are save-time errors.

``jinja_sandboxed`` is an engineer-seed seam only. It uses
``ImmutableSandboxedEnvironment`` + ``StrictUndefined`` with no loaders and a
curated filter set. It is never the default and a request may not choose it;
the engine is server-assigned.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping
from typing import Any

TOKEN_RE = re.compile(
    r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)\s*\}\}"
)
# A lone `}}` is ordinary text (JSON examples in prompts use it); only an
# opening template delimiter starts syntax the restricted dialect refuses.
UNSUPPORTED_MARKERS = ("{{", "{%", "{#")

MAX_TEMPLATE_BYTES = 8 * 1024
MAX_RENDERED_BYTES = 16 * 1024
MAX_SUBSTITUTIONS = 100

DEFAULT_ENGINE = "restricted"
ENGINES = ("restricted", "jinja_sandboxed")

# Engineer-seed filters. No attr/filter that reaches attributes or code.
JINJA_FILTER_ALLOWLIST = {
    "capitalize",
    "default",
    "join",
    "length",
    "lower",
    "replace",
    "title",
    "trim",
    "upper",
}


class TemplateError(ValueError):
    """A template or render request is outside the contract."""

    def __init__(self, code: str, message: str, token: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.token = token

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.token is not None:
            payload["token"] = self.token
        return payload


def _encode_size(value: str) -> int:
    return len(value.encode("utf-8"))


def _reject_unparsed(template: str, spans: list[tuple[int, int]]) -> None:
    last = 0
    for start, end in spans:
        fragment = template[last:start]
        if any(marker in fragment for marker in UNSUPPORTED_MARKERS):
            raise TemplateError(
                "unsupported_syntax",
                "template contains syntax outside the restricted {{variable}} dialect",
            )
        last = end
    tail = template[last:]
    if any(marker in tail for marker in UNSUPPORTED_MARKERS):
        raise TemplateError(
            "unsupported_syntax",
            "template contains syntax outside the restricted {{variable}} dialect",
        )


def validate_template(template: str, allowed: Iterable[str]) -> None:
    """Raise ``TemplateError`` unless the template is plain allowed tokens."""
    if not isinstance(template, str):
        raise TemplateError("invalid_template", "template must be a string")
    if _encode_size(template) > MAX_TEMPLATE_BYTES:
        raise TemplateError(
            "template_too_large",
            f"template exceeds the {MAX_TEMPLATE_BYTES}-byte size limit",
        )
    allowed_set = set(allowed)
    matches = list(TOKEN_RE.finditer(template))
    if len(matches) > MAX_SUBSTITUTIONS:
        raise TemplateError(
            "too_many_substitutions",
            f"template exceeds the {MAX_SUBSTITUTIONS}-substitution limit",
        )
    for match in matches:
        name = match.group(1)
        if name not in allowed_set:
            raise TemplateError(
                "unknown_variable", f"unknown template variable '{name}'", token=name
            )
    _reject_unparsed(template, [match.span() for match in matches])


def _lookup(context: Mapping[str, Any], name: str) -> Any:
    node: Any = context
    for part in name.split("."):
        if not isinstance(node, Mapping) or part not in node:
            return None
        node = node[part]
    return node


def _stringify(value: Any, *, token: str) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if math.isfinite(value) and value.is_integer():
            return str(int(value))
        return repr(value)
    raise TemplateError(
        "unsupported_value_type",
        f"template variable '{token}' has a non-scalar value",
        token=token,
    )


def _truncate_utf8(rendered: str) -> str:
    encoded = rendered.encode("utf-8")
    if len(encoded) <= MAX_RENDERED_BYTES:
        return rendered
    return encoded[:MAX_RENDERED_BYTES].decode("utf-8", errors="ignore")


def _project_context(
    context: Mapping[str, Any] | None, allowed: Iterable[str]
) -> dict[str, Any]:
    """Build a nested context containing only exact allowlisted paths."""
    source = context or {}
    projected: dict[str, Any] = {}
    for path in allowed:
        value = _lookup(source, path)
        node = projected
        parts = path.split(".")
        for part in parts[:-1]:
            child = node.get(part)
            if not isinstance(child, dict):
                child = {}
                node[part] = child
            node = child
        node[parts[-1]] = value
    return projected


def render(
    template: str,
    context: Mapping[str, Any] | None,
    allowed: Iterable[str],
    *,
    engine: str = DEFAULT_ENGINE,
) -> str:
    """Substitute allowlisted variables; never evaluate template code."""
    if engine not in ENGINES:
        raise TemplateError("invalid_engine", f"unknown template engine '{engine}'")
    if engine == "jinja_sandboxed":
        return _render_jinja_sandboxed(template, context, allowed)
    allowed_set = set(allowed)
    validate_template(template, allowed_set)
    values = context or {}
    rendered = TOKEN_RE.sub(
        lambda match: _stringify(
            _lookup(values, match.group(1)), token=match.group(1)
        ),
        template,
    )
    return _truncate_utf8(rendered)


def render_safe(
    template: str,
    context: Mapping[str, Any] | None,
    allowed: Iterable[str],
    *,
    engine: str = DEFAULT_ENGINE,
) -> dict[str, Any]:
    """Render and return a typed outcome instead of raising."""
    try:
        return {"ok": True, "output": render(template, context, allowed, engine=engine)}
    except TemplateError as exc:
        return {"ok": False, "output": None, "error": exc.as_dict()}


def render_with_fallback(
    template: str,
    context: Mapping[str, Any] | None,
    allowed: Iterable[str],
    fallback_template: str | None,
    *,
    engine: str = DEFAULT_ENGINE,
) -> dict[str, Any]:
    """Render ``template``; on a typed error render ``fallback_template``.

    The fallback is the same persona's last-good/canonical template. An empty
    prompt is never returned: if both fail the typed error survives.
    """
    first = render_safe(template, context, allowed, engine=engine)
    if first["ok"]:
        return first
    if fallback_template is None:
        return first
    second = render_safe(fallback_template, context, allowed, engine=engine)
    second["used_fallback"] = True
    second["primary_error"] = first["error"]
    return second


def _render_jinja_sandboxed(
    template: str,
    context: Mapping[str, Any] | None,
    allowed: Iterable[str],
) -> str:
    """Engineer-seed seam. Imported lazily so stdlib-only gates stay stdlib."""
    try:
        from jinja2 import StrictUndefined
        from jinja2.sandbox import ImmutableSandboxedEnvironment
    except ImportError as exc:  # pragma: no cover - exercised only without jinja2
        raise TemplateError(
            "engine_unavailable",
            "jinja_sandboxed requires jinja2, which is not installed",
        ) from exc

    if not isinstance(template, str):
        raise TemplateError("invalid_template", "template must be a string")
    if _encode_size(template) > MAX_TEMPLATE_BYTES:
        raise TemplateError(
            "template_too_large",
            f"template exceeds the {MAX_TEMPLATE_BYTES}-byte size limit",
        )
    if len(list(TOKEN_RE.finditer(template))) > MAX_SUBSTITUTIONS:
        raise TemplateError(
            "too_many_substitutions",
            f"template exceeds the {MAX_SUBSTITUTIONS}-substitution limit",
        )

    allowed_set = set(allowed)
    environment = ImmutableSandboxedEnvironment(
        undefined=StrictUndefined,
        autoescape=False,
        loader=None,
        keep_trailing_newline=True,
    )
    environment.globals.clear()
    environment.filters = {
        name: environment.filters[name]
        for name in JINJA_FILTER_ALLOWLIST
        if name in environment.filters
    }
    try:
        compiled = environment.from_string(template)
        rendered = compiled.render(_project_context(context, allowed_set))
    except Exception as exc:  # noqa: BLE001 - sandbox/undefined errors are typed
        raise TemplateError("render_failed", str(exc)) from exc
    return _truncate_utf8(rendered)
