"""The restricted persona variable allowlist (plan 87a §8.1).

Career's projection of plan 87 §4.6. Only these exact dot paths can reach a
user/system persona template; there is no ``env``, secret, DB-row, request or
model-output access. ``tenant.*`` is absent because career has no tenant.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

ALLOWED_VARIABLES: tuple[str, ...] = (
    "now",
    "today",
    "time",
    "timezone",
    "day_of_week",
    "locale",
    "ui_locale",
    "user.display_name",
    "user.first_name",
    "product.name",
    "product.version",
    "conversation.title",
    "response_language",
    "profile.headline",
    "page.route",
)

PRODUCT_NAME = "Career Assistant"


def _product_version() -> str:
    from app import __version__

    return str(__version__)


def build_variable_context(
    *,
    now: datetime,
    locale: str,
    ui_locale: str | None = None,
    user: Any = None,
    session: Any = None,
    response_language: str = "auto",
    profile_headline: str = "",
    page_route: str = "",
) -> dict[str, Any]:
    """Freeze the runtime values a template may reference for one turn."""
    full_name = (getattr(user, "full_name", "") or "").strip()
    first_name = full_name.split()[0] if full_name else ""
    conversation_title = getattr(session, "title", "") or ""
    context = getattr(session, "context", None)
    if not page_route and isinstance(context, dict):
        page_route = str(context.get("page") or context.get("route") or "")
    return {
        "now": now.isoformat(),
        "today": now.date().isoformat(),
        "time": now.strftime("%H:%M"),
        "timezone": now.tzname() or "UTC",
        "day_of_week": now.strftime("%A"),
        "locale": locale,
        "ui_locale": ui_locale or locale,
        "user": {
            "display_name": full_name,
            "first_name": first_name,
        },
        "product": {
            "name": PRODUCT_NAME,
            "version": _product_version(),
        },
        "conversation": {"title": conversation_title},
        "response_language": response_language,
        "profile": {"headline": profile_headline},
        "page": {"route": page_route},
    }


def user_id_of(value: uuid.UUID | str | None) -> uuid.UUID | None:
    if value is None:
        return None
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))
