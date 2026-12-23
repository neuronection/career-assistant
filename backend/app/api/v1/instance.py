"""Public instance facts (P3e) — read-only, no secrets, no session.

The SPA needs these before login (the "Demo — synthetic data" badge must
render on the login gate), so the route is session-exempt
(`SessionAuthMiddleware`'s `auth_exempt_prefixes` and
`PROFILE_BIND_EXEMPT_PREFIXES` in main.py) and stays product-owned: it
reads the family-normative `instance_settings` through the auth kit's
live instance state (identity-auth §4/§13, fail-closed) plus the kit's
registration flag and — on the desktop identity only — the one-time
datastore-break marker (family datastore-breaks contract).
"""

from datetime import UTC, datetime

from fastapi import APIRouter, Request
from nx_auth.instance import IdentityMode, effective_auth_mode
from pydantic import BaseModel

from app import __version__
from app.core.version_check import channel_of, check_update
from app.storage.datastore_guard import read_marker

router = APIRouter(prefix="/instance", tags=["instance"])


class QuarantineOut(BaseModel):
    path: str
    reason: str
    quarantined_at: str
    schema_revision: str | None = None
    from_version: str | None = None


class InstanceConfigOut(BaseModel):
    demo_mode: bool
    auth_mode: str
    registration_enabled: bool
    identity_mode: str
    datastore_quarantine: QuarantineOut | None = None


@router.get("/config", response_model=InstanceConfigOut)
def get_instance_config(request: Request) -> dict[str, object]:
    kit = request.app.state.auth
    state = kit.state
    # Desktop-only: a local filesystem path is never public fact in server
    # mode (family datastore-breaks contract).
    marker = (
        read_marker(request.app.state.settings.data_dir)
        if kit.config.identity_mode == IdentityMode.DESKTOP
        else None
    )
    quarantine = (
        QuarantineOut(
            path=str(marker["path"]),
            reason=str(marker["reason"]),
            quarantined_at=str(marker["quarantined_at"]),
            schema_revision=marker.get("schema_revision"),
            from_version=marker.get("from_version"),
        )
        if marker
        else None
    )
    return {
        "demo_mode": state.demo_mode,
        "auth_mode": effective_auth_mode(state).value,
        "registration_enabled": kit.config.registration_enabled,
        # The entrypoint mode (§4) is public fact, not secret: the SPA's
        # §4.5 control needs it to mark server instances as permanently
        # authenticated ("Remove login" is never offered there).
        "identity_mode": kit.config.identity_mode,
        "datastore_quarantine": quarantine,
    }


RELEASE_PAGE_URL = "https://github.com/neuronection/career-assistant/releases/latest"
UPDATE_CACHE_SEC = 6 * 60 * 60
_UPDATE_CACHE: dict[str, object] | None = None
_UPDATE_CACHE_AT: datetime | None = None


class UpdateCheckOut(BaseModel):
    current_version: str
    latest_version: str | None = None
    update_available: bool = False
    release_url: str = RELEASE_PAGE_URL
    checked_at: str | None = None
    error: str | None = None


def update_check() -> dict[str, object]:
    global _UPDATE_CACHE, _UPDATE_CACHE_AT

    now = datetime.now(UTC)
    if (
        _UPDATE_CACHE is not None
        and _UPDATE_CACHE_AT is not None
        and (now - _UPDATE_CACHE_AT).total_seconds() < UPDATE_CACHE_SEC
    ):
        return _UPDATE_CACHE
    payload = check_update(
        "career-assistant",
        __version__,
        channel=channel_of(__version__) or "stable",
        releases_page_url=RELEASE_PAGE_URL,
    )
    _UPDATE_CACHE = payload
    _UPDATE_CACHE_AT = now
    return payload


@router.get("/update-check", response_model=UpdateCheckOut)
def get_update_check() -> dict[str, object]:
    return update_check()
