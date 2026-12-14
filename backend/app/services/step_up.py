"""Step-up enforcement helpers for career's own admin surfaces.

The auth-kit owns the closed ``StepUpAction`` vocabulary and the
enforcement point; career supplies the proof store and installs
``step_up_mode="mechanism"``. Route-level admin surfaces can depend on
``nx_auth.stepup.require_step_up(action)`` directly. Routes whose target
scope is resolved from the request (a provider/model row, a payload
``scope``) enforce in the handler instead: authorization and any
hidden-404 lookup run first, then this helper, then the mutation.
"""

from __future__ import annotations

from fastapi import Request
from nx_auth.principal import Principal
from nx_auth.stepup import StepUpAction, enforce_step_up


def enforce_action(request: Request, principal: Principal, action: StepUpAction) -> None:
    """Enforce one action against the installed kit (mechanism mode)."""
    enforce_step_up(request.app.state.auth, request, principal, action)


def enforce_system_action(
    request: Request,
    principal: Principal,
    action: StepUpAction,
    *,
    scope: str,
    is_admin: bool,
) -> None:
    """Gate a SYSTEM-scope mutation; a user's personal write stays open.

    ``scope`` is the resolved target row's scope (update/delete) or the
    payload scope (create/assignment). Callers must run the ordinary
    authorization/hidden-404 check first. A non-admin SYSTEM write is left
    to the product's normal refusal (``is_admin`` false => no challenge),
    so a non-admin never sees ``403 step_up_required``.
    """
    if scope == "system" and is_admin:
        enforce_action(request, principal, action)
