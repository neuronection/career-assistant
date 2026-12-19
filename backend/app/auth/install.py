"""Family auth-kit installation (identity-auth §4/§5/§8/§10/§11).

`install_identity` mounts nx_auth at its exact contract paths and wires
the ADR-0028 glue:

- init-only instance modes via `nx_auth.instance.initialize_instance`
  (DB authoritative, env flips ignored loudly, fail-closed; §4);
- the §16 knob set routed from `Settings` through
  `nx_auth.config.knob_overrides` so deployment `.env` values reach the
  kit config exactly like process-environment ones (OS env wins per key;
  plan 20 B2);
- one KeyRing for signing AND secrets at rest (§8);
- desktop entrypoint: the cookie-based shell gate and boot-bound desktop
  CSP marker arm only when a shell attaches; the one-time bootstrap code
  is handed to the SPA through the pywebview `js_api` bridge and exchanged
  as JSON; DIM exchange mounts in desktop mode only.

Knob routing (kit 0.3.2 migration note): every knob — `identity_mode`
included — resolves through the one getter (`CAREER_*` env name →
`Settings` field), and `require_shell_secret` is routed deliberately as
the **computed** §11 value (`shell_attached`: the gate arms iff a shell
actually attached, whatever `CAREER_REQUIRE_SHELL_SECRET` in the
environment says — it has no `Settings` field on purpose). Neither knob
is passed as an explicit `from_env` kwarg: the §16 map owns both now
(explicit kwargs collide with the routed dict — the kit CHANGELOG
[0.3.2] breaking note).

In-tree auth routes are gone (same-commit delete) — `/api/v1/auth/*`,
`/api/v1/me/*` and `/api/v1/admin/*` come from the kit at their exact
§12 paths.
"""

from __future__ import annotations

import logging
import os
from dataclasses import replace

from fastapi import FastAPI
from nx_auth import AuthConfig
from nx_auth import install as install_auth_kit
from nx_auth.config import knob_overrides
from nx_auth.instance import initialize_instance

from app.auth.route_rules import (
    career_route_rules,
    spa_build_available,
    validate_career_route_rules,
)
from app.core.config import Settings
from app.services.mcp.bindings import verify_machine_token

logger = logging.getLogger(__name__)


class ShelllessOpenDesktopError(RuntimeError):
    """A shell-less desktop entrypoint cannot sign in to an open profile."""


def _settings_knob(settings: Settings, name: str) -> object | None:
    """§16 knob map getter (ADR-0028): env name → Settings field."""
    return getattr(settings, name.removeprefix("CAREER_").lower(), None)


def install_identity(
    application: FastAPI, settings: Settings, *, spa_build: bool | None = None
) -> None:
    """Mount the family auth-kit (identity-auth §4/§5/§8/§10/§11)."""
    from app.auth.stores import (
        CareerAuditSink,
        CareerInstanceStore,
        CareerProfileStore,
        CareerSessionStore,
        CareerStepUpStore,
        CareerUserStore,
    )
    from app.core.database import AuthSessionLocal
    from app.core.keys import keyring

    if spa_build is None:
        spa_build = spa_build_available(settings)

    instance_store = CareerInstanceStore(AuthSessionLocal)
    effective_auth_mode = initialize_instance(
        instance_store,
        identity_mode=settings.identity_mode,
        auth_mode_env=settings.auth_mode,
        demo_mode_env=settings.demo_mode,
        product="CAREER",
    )

    # §11 gate arms only when a shell actually attaches: shell.py sets
    # CAREER_SHELL=1 before create_app for the pywebview window. Shell-less
    # desktop dev (run-dev.sh: uvicorn + vite) and `careerassistant web`
    # have no native shell to hold the boot-bound shell/marker cookies or
    # deliver the one-time bootstrap code — arming the gate there would 403
    # every auth request from the browser SPA, and an `open` profile would
    # refuse registration while DIM needs an unobtainable bridge code.
    shell_attached = (
        str(settings.identity_mode) == "desktop" and os.environ.get("CAREER_SHELL") == "1"
    )
    if str(settings.identity_mode) == "desktop" and not shell_attached:
        if effective_auth_mode == "open":
            raise ShelllessOpenDesktopError(
                "shell-less desktop mode (run-dev.sh / `careerassistant web`) "
                "cannot sign in to an existing open desktop profile: the pywebview "
                "bridge is unavailable and open instances refuse registration. "
                "Start the desktop window (`python -m careerassistant`) to set "
                "login credentials (Settings → Users → Require login), or reset "
                "the local profile with `./scripts/run-dev.sh --reset`, or "
                "initialize a fresh profile — shell-less dev/web defaults to "
                "CAREER_AUTH_MODE=authenticated (login/register; first user is admin)."
            )
        logger.warning(
            "desktop identity WITHOUT an attached shell (CAREER_SHELL unset) — "
            "the desktop shell cookie gate is DISARMED (§11 / ADR-0023); "
            "shell-less dev/web requires CAREER_AUTH_MODE=authenticated and "
            "must bind loopback only"
        )

    def _knob(name: str) -> object | None:
        # One getter for every §16 knob (ADR-0028): `CAREER_IDENTITY_MODE`
        # resolves through Settings like the rest.
        # `CAREER_REQUIRE_SHELL_SECRET` is the computed §11 truth
        # (`shell_attached`) — it always routes, so the kit default can
        # never silently apply, and the computed value wins over any
        # `CAREER_REQUIRE_SHELL_SECRET` env attempt (an env flag must
        # never arm a gate no shell can answer).
        if name == "CAREER_REQUIRE_SHELL_SECRET":
            return shell_attached
        # `CAREER_COOKIE_SECURE` routes the **resolved** value (plan 64
        # §1.6 / ADR-0062 §9): `Settings.cookie_secure=None` means derive
        # from the public scheme (`CAREER_PUBLIC_URL`) or `CAREER_TLS` —
        # never hard-coded true, so LAN/VPN HTTP login keeps working. The
        # raw env value already reached Settings (same env-prefix merge),
        # so an explicit override wins inside the resolution.
        if name == "CAREER_COOKIE_SECURE":
            return settings.effective_cookie_secure
        return _settings_knob(settings, name)

    config = AuthConfig.from_env(
        "CAREER",
        iss="career",
        # Per-app cookie names (kit 0.7): cookies are scoped by hostname —
        # ports are ignored — so co-located family apps need distinct
        # names to stop shadowing each other's sessions/CSRF jars. Code
        # constant, never env (kit NON_KNOB_FIELDS).
        cookie_prefix="career_",
        # §16 knobs resolved through Settings (ADR-0028): the `.env` file
        # and the process environment both reach the kit config (OS env
        # wins per key) — the kit's own `os.environ` read is the fallback.
        # `identity_mode`/`require_shell_secret` ride the same map (kit
        # 0.3.2) — see the module docstring for the routing note.
        # Plan 258: resolved public base origin (never Host-derived) for the
        # refresh bootstrap same-origin rule.
        public_origin=settings.public_url,
        **knob_overrides("CAREER", _knob),
    )
    config = replace(
        config,
        # Narrowed from the old broad /api/v1/instance prefix: only the
        # exact public facts route is pre-login; update-check is session.
        auth_exempt_prefixes=(
            *config.auth_exempt_prefixes,
            "/api/v1/instance/config",
            # Feed URLs authenticate with their own rotatable token — exact
            # public routes; cookies are never authority.
            "/api/v1/me/calendar.ics",
            "/api/v1/me/feeds/rss",
        ),
    )
    validate_career_route_rules(spa_build=spa_build)
    route_rules = career_route_rules(spa_build=spa_build)
    install_auth_kit(
        application,
        config=config,
        # One KeyRing for signing AND secrets at rest (§8): the same
        # resolution `app.core.encryption` encrypts under.
        ring=keyring(),
        users=CareerUserStore(AuthSessionLocal),
        sessions=CareerSessionStore(AuthSessionLocal),
        instance=instance_store,
        profiles=CareerProfileStore(AuthSessionLocal),
        audit=CareerAuditSink(AuthSessionLocal),
        shell_exempt_prefixes=(),
        owner_email="owner@local",
        route_rules=route_rules,
        machine_verifier=verify_machine_token,
        # Plan 89: career adopts the kit's reusable password proof. The
        # store is product-owned SQL (`step_up_proofs`), so a proof minted
        # by one worker is seen by every worker; the kit builds the
        # PasswordStepUpVerifier and mounts POST /api/v1/auth/step-up.
        # Sensitive user-admin mutations (role/activation, reset-password,
        # force-logout) now refuse a missing/expired/wrong-action proof.
        step_up_mode="mechanism",
        step_up_store=CareerStepUpStore(AuthSessionLocal),
    )
