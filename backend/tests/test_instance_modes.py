"""Instance access modes (identity-auth §4) + Desktop Identity Mode (§11).

DB-authoritative, init-only, fail-closed: initialization behavior, env
flip immunity, `local-boot`/`demo` token rejection, the desktop exchange
endpoint (open desktop only) and the per-boot shell-secret request gate.
"""

from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import ASGITransport
from nx_auth.instance import initialize_instance

from app.auth.stores import CareerInstanceStore
from app.core.database import AuthSessionLocal
from tests.conftest import CleanJarClient, session_headers

PASSWORD = "supersecret1"
LOOPBACK_HOST = "127.0.0.1:8090"
LOOPBACK_ORIGIN = f"http://{LOOPBACK_HOST}"


async def _desktop_exchange(application, client, **extra_headers):
    code = application.state.auth.issue_shell_code()
    headers = {"Origin": LOOPBACK_ORIGIN, **extra_headers}
    return await client.post("/api/v1/auth/desktop/exchange", json={"code": code}, headers=headers)


def _bootstrap_shell_value(store) -> str:
    return str(getattr(store, "shell_" + "token_value"))


def _shell_cookie_headers(application, *, extra: str = "") -> dict[str, str]:
    store = application.state.auth.shell_bootstrap
    cookie = (
        f"career_shell={_bootstrap_shell_value(store)}; "
        f"career_desktop_csp={store.marker_token_value}"
    )
    if extra:
        cookie = f"{cookie}; {extra}"
    return {"Cookie": cookie}


# Every test here implements identity-auth §18.6 (instance modes, §4)
# through career's real boot paths — the family contract drift gate.
pytestmark = pytest.mark.contract


def _store() -> CareerInstanceStore:
    return CareerInstanceStore(AuthSessionLocal)


def _boot_app(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, **overrides: object) -> FastAPI:
    """Build an app from an explicit, properly-typed Settings — the family
    DI pattern (`create_app(settings=…)`, mirroring study's
    test_identity_core): `identity_mode="desktop"` is parsed to
    `IdentityMode.DESKTOP` by the Settings validator at construction, so
    no raw string is ever monkeypatched into the module-level singleton.
    `create_app` swaps `app.main.settings` for the DI'd object;
    monkeypatch restores the singleton afterwards."""
    import app.main as main_module
    from tests.settings_factory import settings_from_env_file

    application_settings = settings_from_env_file(
        None,
        config_dir=tmp_path / "config",
        data_dir=tmp_path,
        spa_dist=str(tmp_path / "no-spa"),
        **overrides,
    )
    monkeypatch.setattr(main_module, "settings", application_settings)
    return main_module.create_app(settings=application_settings)


# ------------------------------------------------------------ initialization


def test_server_defaults_to_authenticated_on_empty_db():
    mode = initialize_instance(
        _store(), identity_mode="server", auth_mode_env="", demo_mode_env=False
    )
    assert mode == "authenticated"
    assert _store().get("auth_mode") == "authenticated"


def test_desktop_defaults_to_open_on_empty_db():
    mode = initialize_instance(
        _store(), identity_mode="desktop", auth_mode_env="", demo_mode_env=False
    )
    assert mode == "open"


def test_init_respects_explicit_auth_mode():
    assert (
        initialize_instance(
            _store(),
            identity_mode="desktop",
            auth_mode_env="authenticated",
            demo_mode_env=False,
        )
        == "authenticated"
    )


def test_server_never_runs_open():
    """§4.4 — even an explicit open request initializes authenticated."""
    mode = initialize_instance(
        _store(), identity_mode="server", auth_mode_env="open", demo_mode_env=False
    )
    assert mode == "authenticated"
    assert _store().get("auth_mode") == "authenticated"


def test_unknown_auth_mode_fails_closed():
    mode = initialize_instance(
        _store(), identity_mode="desktop", auth_mode_env="banana", demo_mode_env=False
    )
    assert mode == "authenticated"


def test_post_init_env_flips_are_ignored():
    """§4.1 — the DB is authoritative; env may set the mode only at init."""
    store = _store()
    initialize_instance(
        store,
        identity_mode="desktop",
        auth_mode_env="authenticated",
        demo_mode_env=False,
    )
    again = initialize_instance(
        store, identity_mode="desktop", auth_mode_env="open", demo_mode_env=False
    )
    assert again == "authenticated"
    assert store.get("auth_mode") == "authenticated", "a launch-time flip cannot disable auth"


def test_demo_mode_is_init_only():
    store = _store()
    initialize_instance(store, identity_mode="server", auth_mode_env="", demo_mode_env=True)
    assert store.get("demo_mode") == "true"
    initialize_instance(store, identity_mode="server", auth_mode_env="", demo_mode_env=False)
    assert store.get("demo_mode") == "true", "post-init flips are ignored (§13)"


# --------------------------------------------------- enforcement is stateful


def _mint_token(app, *, kind, auth_mode, sub: str = "some-user", ver: int = 1, ttl=None):
    from nx_auth.tokens import AuthMode, TokenKind, mint_token

    kit = app.state.auth
    return mint_token(
        kit.ring,
        kit.config,
        kind=TokenKind(kind),
        sub=sub,
        ver=ver,
        auth_mode=AuthMode(auth_mode),
        ttl_seconds=ttl,
    )


async def test_local_boot_token_rejected_on_authenticated_instance(client):
    from app.main import app

    token = _mint_token(app, kind="session", auth_mode="local-boot", sub="x")
    response = await client.get("/api/v1/auth/me", headers={"Cookie": f"career_access={token}"})
    assert response.status_code == 401, "local-boot is open-desktop only (§4.3)"


async def test_demo_token_rejected_on_non_demo_instance(client):
    from app.main import app

    token = _mint_token(app, kind="session", auth_mode="demo", sub="demo-user")
    response = await client.get("/api/v1/auth/me", headers={"Cookie": f"career_access={token}"})
    assert response.status_code == 401


async def test_exchange_absent_on_server_entrypoint(client):
    response = await client.post("/api/v1/auth/desktop/exchange", json={"code": "anything"})
    assert response.status_code == 404, "the server entrypoint never routes DIM (§4.3)"


# ------------------------------------------------------- desktop entrypoint


@pytest.fixture
def desktop_factory(monkeypatch, tmp_path):
    """Build desktop-mode apps (identity_mode=desktop + CAREER_SHELL=1,
    the shell.py attachment flag ⇒ cookie shell gate + DIM exchange). Returns
    make(auth_mode_env) → (app, loopback client, auth kit)."""
    monkeypatch.setenv("CAREER_SHELL", "1")

    def make(auth_mode_env: str = "") -> tuple:
        application = _boot_app(
            monkeypatch, tmp_path, identity_mode="desktop", auth_mode=auth_mode_env
        )
        assert application.state.auth.shell_attached is True
        client = CleanJarClient(transport=ASGITransport(app=application), base_url=LOOPBACK_ORIGIN)
        return application, client, application.state.auth

    yield make


async def test_desktop_open_exchanges_the_implicit_owner(desktop_factory):
    application, client, kit = desktop_factory()
    assert kit.config.identity_mode == "desktop", "CAREER_IDENTITY_MODE rides the §16 map"
    assert kit.config.require_shell_secret is True, (
        "the computed §11 value must reach the kit config (S11)"
    )

    # The shell gate is the server-set shell cookie (§11.1): missing ⇒ 403.
    assert (await client.get("/api/v1/auth/me")).status_code == 403
    assert (
        await client.get("/api/v1/auth/me", headers={"Cookie": "career_shell=wrong"})
    ).status_code == 403

    exchange = await _desktop_exchange(application, client)
    assert exchange.status_code == 200, exchange.text
    body = exchange.json()
    assert body["email"] == "owner@local"
    assert body["is_admin"] is True
    assert body["is_active"] is True

    headers = session_headers(exchange)
    assert "career_shell=" in headers["Cookie"]
    me = await client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "owner@local"

    # DIM mints a session token only (§11.3) — no refresh family.
    assert all(
        not line.startswith("career_refresh=") for line in exchange.headers.get_list("set-cookie")
    )


async def test_desktop_open_needs_no_login_routes_but_mints_local_boot(desktop_factory):
    application, client, _kit = desktop_factory()
    exchange = await _desktop_exchange(application, client)
    token = session_headers(exchange)["Authorization"].split(" ", 1)[1]
    from nx_auth.tokens import AuthMode, TokenKind, verify_token

    kit = application.state.auth
    claims = verify_token(kit.ring, kit.config, kind=TokenKind.SESSION, token=token)
    assert claims["auth_mode"] == AuthMode.LOCAL_BOOT.value


async def test_desktop_authenticated_requires_login(desktop_factory):
    application, client, _kit = desktop_factory(auth_mode_env="authenticated")
    assert _store().get("auth_mode") == "authenticated", (
        "S13 — desktop + CAREER_AUTH_MODE=authenticated seeds authenticated"
    )

    # DIM does not apply (§4.3) — the exchange endpoint answers 404 …
    exchange = await client.post("/api/v1/auth/desktop/exchange", json={"code": "x"})
    assert exchange.status_code == 404

    # … and login is the boot flow (the shell gate still needs a shell cookie).
    anonymous = await client.get("/api/v1/auth/me", headers=_shell_cookie_headers(application))
    assert anonymous.status_code == 401
    registered = await client.post(
        "/api/v1/auth/register",
        json={"email": "desk@example.com", "password": PASSWORD},
    )
    assert registered.status_code == 201
    me = await client.get("/api/v1/auth/me", headers=session_headers(registered))
    assert me.status_code == 200


async def test_desktop_authenticated_rejects_local_boot(desktop_factory):
    application, client, _kit = desktop_factory(auth_mode_env="authenticated")
    token = _mint_token(
        application,
        kind="session",
        auth_mode="local-boot",
        sub="owner-id",
    )
    response = await client.get(
        "/api/v1/auth/me",
        headers=_shell_cookie_headers(application, extra=f"career_access={token}"),
    )
    assert response.status_code == 401, "no local-boot token is ever valid here (§11.5)"


async def test_shell_secret_gates_every_api_request(desktop_factory):
    _application, client, _kit = desktop_factory()
    for method, path in (
        ("GET", "/api/v1/auth/me"),
        ("GET", "/api/v1/me/bootstrap"),
    ):
        denied = await client.request(method, path, headers={"Cookie": "career_access=x"})
        assert denied.status_code == 403, f"{method} {path} without the shell cookie"
    # The liveness probe stays reachable (outside /api — §11 gates API traffic).
    assert (await client.get("/health")).status_code == 200


async def test_shell_less_desktop_dev_leaves_the_gate_open(monkeypatch, caplog, tmp_path):
    """ADR-0023: desktop identity WITHOUT an attached shell (`run-dev.sh`:
    uvicorn + vite — no CAREER_SHELL=1, no native bootstrap bridge) must
    not arm the §11 cookie gate and defaults to `authenticated` so the
    login/register UI is usable — and must say so loudly (S11)."""
    monkeypatch.delenv("CAREER_SHELL", raising=False)
    monkeypatch.delenv("CAREER_REQUIRE_SHELL_SECRET", raising=False)
    with caplog.at_level("WARNING"):
        application = _boot_app(
            monkeypatch,
            tmp_path,
            identity_mode="desktop",
            auth_mode="authenticated",
        )
    # Prove the desktop identity actually reached the kit config: on a
    # server identity the disarmed-gate asserts below would pass for
    # the wrong reason (a server never arms the §11 gate at all).
    assert application.state.auth.config.identity_mode == "desktop"
    assert application.state.auth.config.require_shell_secret is False
    assert application.state.auth.shell_attached is False
    assert application.state.auth.state.auth_mode == "authenticated"
    assert any(
        "desktop shell cookie gate is DISARMED" in record.getMessage() for record in caplog.records
    ), "a disarmed gate warns loudly (S11)"
    client = CleanJarClient(transport=ASGITransport(app=application), base_url="http://test")
    me = await client.get("/api/v1/auth/me")
    assert me.status_code != 403, "shell-less desktop dev must not gate the API"


async def test_shell_less_desktop_refuses_existing_open_profile(monkeypatch, tmp_path):
    """A browser shell-less entrypoint has no bridge for the DIM exchange
    and an open instance refuses registration: fail closed with guidance
    instead of booting a locked-out login screen."""
    from app.auth.install import ShelllessOpenDesktopError

    monkeypatch.delenv("CAREER_SHELL", raising=False)
    with pytest.raises(ShelllessOpenDesktopError, match="open desktop profile"):
        _boot_app(monkeypatch, tmp_path, identity_mode="desktop", auth_mode="open")


async def test_env_require_shell_secret_never_arms_the_gate(monkeypatch, tmp_path):
    """`CAREER_REQUIRE_SHELL_SECRET=1` must not arm a gate no shell can
    answer: `require_shell_secret` is computed (`CAREER_SHELL=1`), never
    env-set (S11)."""
    monkeypatch.delenv("CAREER_SHELL", raising=False)
    monkeypatch.setenv("CAREER_REQUIRE_SHELL_SECRET", "1")
    application = _boot_app(
        monkeypatch,
        tmp_path,
        identity_mode="desktop",
        auth_mode="authenticated",
    )
    # Desktop identity proven (same wrong-reason guard as above).
    assert application.state.auth.config.identity_mode == "desktop"
    assert application.state.auth.config.require_shell_secret is False
    assert application.state.auth.shell_attached is False
    client = CleanJarClient(transport=ASGITransport(app=application), base_url="http://test")
    me = await client.get("/api/v1/auth/me")
    assert me.status_code != 403, "an env flag must never arm the gate alone"


async def test_instance_mode_reads_are_per_request(desktop_factory):
    """§4.2 — enforcement derives from live DB state, never a boot
    snapshot: flipping auth_mode invalidates local-boot immediately."""
    application, client, _kit = desktop_factory()
    exchange = await _desktop_exchange(application, client)
    headers = session_headers(exchange)
    assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 200

    _store().set("auth_mode", "authenticated")
    assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 401


async def test_unknown_stored_mode_fails_closed(client):
    """A garbage `auth_mode` row evaluates as authenticated (§4.1)."""
    _store().set("auth_mode", "sometimes-maybe")
    from app.main import app

    token = _mint_token(app, kind="session", auth_mode="local-boot", sub="x")
    assert (
        await client.get("/api/v1/auth/me", headers={"Cookie": f"career_access={token}"})
    ).status_code == 401


# ------------------------------------------- S14 / §4.5 admin transitions


async def test_admin_instance_transition_round_trip(desktop_factory):
    """S14 — `PATCH /api/v1/admin/instance` over the career adapters:
    the password-less DIM owner sets credentials and enables login
    (§4.5 `open → authenticated`), then confirms the password to go back
    open; a wrong password never flips anything. Server entrypoints
    refuse `open` outright (pinned in test_server_never_runs_open)."""
    application, client, _kit = desktop_factory()
    exchange = await _desktop_exchange(application, client)
    dim_headers = session_headers(exchange)
    assert _store().get("auth_mode") == "open"

    to_auth = await client.patch(
        "/api/v1/admin/instance",
        json={"auth_mode": "authenticated", "password": "supersecret1"},
        headers=dim_headers,
    )
    assert to_auth.status_code == 200, to_auth.text
    assert _store().get("auth_mode") == "authenticated"

    # local-boot dies with the flip (§4.2) — password session from here.
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "owner@local", "password": "supersecret1"},
    )
    assert login.status_code == 200, login.text
    authed_headers = session_headers(login)

    wrong = await client.patch(
        "/api/v1/admin/instance",
        json={"auth_mode": "open", "password": "not-the-password"},
        headers=authed_headers,
    )
    assert wrong.status_code == 403
    assert _store().get("auth_mode") == "authenticated", "wrong password must not flip"

    to_open = await client.patch(
        "/api/v1/admin/instance",
        json={"auth_mode": "open", "password": "supersecret1"},
        headers=authed_headers,
    )
    assert to_open.status_code == 200, to_open.text
    assert _store().get("auth_mode") == "open"


async def test_admin_instance_open_refused_with_other_users(desktop_factory):
    """S14 — multi-user instances cannot go open (§4.5 refusal rail):
    the password-confirmed flip is refused while another user row
    exists, and succeeds once the account is gone."""
    application, client, _kit = desktop_factory()
    exchange = await _desktop_exchange(application, client)
    dim_headers = session_headers(exchange)
    assert (
        await client.patch(
            "/api/v1/admin/instance",
            json={"auth_mode": "authenticated", "password": "supersecret1"},
            headers=dim_headers,
        )
    ).status_code == 200

    owner = session_headers(
        await client.post(
            "/api/v1/auth/login",
            json={"email": "owner@local", "password": "supersecret1"},
        )
    )

    registered = await client.post(
        "/api/v1/auth/register",
        json={"email": "second@example.com", "password": "supersecret1"},
    )
    assert registered.status_code == 201, registered.text
    second = session_headers(registered)

    refused = await client.patch(
        "/api/v1/admin/instance",
        json={"auth_mode": "open", "password": "supersecret1"},
        headers=owner,
    )
    assert refused.status_code == 403
    assert _store().get("auth_mode") == "authenticated"

    # the second account removes itself (§12 self-service delete)
    gone = await client.request(
        "DELETE",
        "/api/v1/me",
        json={"password": "supersecret1"},
        headers=second,
    )
    assert gone.status_code == 204, gone.text

    allowed = await client.patch(
        "/api/v1/admin/instance",
        json={"auth_mode": "open", "password": "supersecret1"},
        headers=owner,
    )
    assert allowed.status_code == 200, allowed.text
    assert _store().get("auth_mode") == "open"
