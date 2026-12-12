"""Save-time persona template validation (plan 87a §8.1).

User/admin payloads may only choose the restricted engine. ``jinja_sandboxed``
is an engineer-seed seam assigned server-side; a request that names it gets a
typed ``engine_forbidden`` (the API maps it to 422).
"""

from __future__ import annotations

from collections.abc import Iterable

from app.ai.personas.render import TemplateError, validate_template
from app.ai.personas.variables import ALLOWED_VARIABLES

USER_ENGINE = "restricted"


def validate_authoring_template(
    template: str,
    *,
    requested_engine: str | None = None,
    allowed: Iterable[str] = ALLOWED_VARIABLES,
) -> str:
    """Validate a user/admin template and return the server-assigned engine."""
    if requested_engine not in (None, USER_ENGINE):
        raise TemplateError(
            "engine_forbidden",
            "user and admin templates may only use the restricted engine",
        )
    validate_template(template, allowed)
    return USER_ENGINE


__all__ = ["USER_ENGINE", "validate_authoring_template"]
