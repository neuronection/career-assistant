"""Desktop shell bootstrap matrix (plan 258 T3.4c §4.6).

Covers the cookie-based shell gate and boot-bound desktop CSP marker, the
one-time pywebview bootstrap code exchanged as JSON, loopback Origin/Host/peer
rules, session-cookie precedence, system-browser arming, refresh's configured
origin carve-out, restart/logout re-arm/clear behaviour and cookie-only tests.
No shell secret travels in a URL, browser storage, log or Referer.
"""

from __future__ import annotations

import logging
from dataclasses import replace

import pytest
from httpx import ASGITransport
from nx_auth.cookies import cookie_names

from app.desktop.bridge import DesktopApi, DesktopBridge
from tests.conftest import CleanJarClient

PASSWORD = "supersecret1"
LOOPBACK_HOST = "127.0.0.1:8090"
LOOPBACK_ORIGIN = f"http://{LOOPBACK_HOST}"
PUBLIC_ORIGIN = "https://example.com"


def _spa_dir(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(
        "<!doctype html><html><body><div id='root'></div></body></html>",
        encoding="utf-8",
    )
    (dist / "assets" / "app.js").write_text("console.log('app');", encoding="utf-8")
    return dist


def _boot_app(monkeypatch, tmp_path, *, spa_dist: str | None = None, **overrides: object):
    import app.main as main_module
    from tests.settings_factory import settings_from_env_file

    application_settings = settings_from_env_file(
        None,
        config_dir=tmp_path / "config",
        data_dir=tmp_path,
        spa_dist=str(tmp_path / "no-spa") if spa_dist is None else spa_dist,
        **overrides,
    )
    monkeypatch.setattr(main_module, "settings", application_settings)
    application = main_module.create_app(settings=application_settings)
    _relax_auth_limits(application)
    return application


def _relax_auth_limits(application) -> None:
    kit = application.state.auth
    kit.config = replace(kit.config, auth_rate_per_minute=1000, auth_email_rate_per_minute=1000)
    kit.ip_limiter.per_minute = 1000
    kit.email_limiter.per_minute = 1000
    kit.ip_limiter._hits.clear()
    kit.email_limiter._hits.clear()


@pytest.fixture
def desktop_app(monkeypatch, tmp_path):
    monkeypatch.setenv("CAREER_SHELL", "1")

    def make(auth_mode_env: str = "", *, spa_dist: str | None = None, **overrides: object):
        return _boot_app(
            monkeypatch,
            tmp_path,
            spa_dist=spa_dist,
            identity_mode="desktop",
            auth_mode=auth_mode_env,
            **overrides,
        )

    yield make


def _names(application):
    return cookie_names(application.state.auth.config)


def _values(response) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in response.headers.get_list("set-cookie"):
        name, _, rest = line.partition("=")
        values[name.strip()] = rest.split(";", 1)[0].strip().strip('"')
    return values


def _line(response, name: str) -> str | None:
    for line in response.headers.get_list("set-cookie"):
        if line.partition("=")[0].strip() == name:
            return line
    return None


def _cleared(response, name: str) -> bool:
    line = _line(response, name)
    if line is None:
        return False
    value = line.partition("=")[2].split(";", 1)[0].strip().strip('"')
    return value == "" and "max-age=0" in line.lower()


def _cookie_header(
    application, response, *, include=("access", "refresh", "csrf", "shell", "marker")
):
    names = _names(application)
    values = _values(response)
    mapping = {
        "access": names.access,
        "refresh": names.refresh,
        "csrf": names.csrf,
        "shell": names.shell,
        "marker": names.desktop_csp,
    }
    pairs = [
        f"{mapping[key]}={values[mapping[key]]}" for key in include if values.get(mapping[key])
    ]
    return "; ".join(pairs)


def _session_headers(application, response) -> dict[str, str]:
    names = _names(application)
    values = _values(response)
    headers = {
        "Cookie": _cookie_header(application, response),
        "X-CSRF-Token": values.get(names.csrf, ""),
    }
    if values.get(names.access):
        headers["Authorization"] = f"Bearer {values[names.access]}"
    return headers


def _code(application) -> str:
    return application.state.auth.issue_shell_code()


def _shell_value(application) -> str:
    return str(getattr(application.state.auth.shell_bootstrap, "shell_" + "token_value"))


def _marker_value(application) -> str:
    return str(application.state.auth.shell_bootstrap.marker_token_value)


def _assert_no_session_set(response, application) -> None:
    names = _names(application)
    values = _values(response)
    assert not values.get(names.access), response.headers.get_list("set-cookie")


def _login(client, *, origin: str | None = LOOPBACK_ORIGIN, email="desk@example.com"):
    headers = {"Origin": origin} if origin is not None else {}
    return client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD, "full_name": "Desk"},
        headers=headers,
    )


async def _post(client, path, *, code=None, headers=None, **kwargs):
    request_headers = dict(headers or {})
    if code is not None:
        return await client.post(path, json={"code": code}, headers=request_headers, **kwargs)
    return await client.post(path, headers=request_headers, **kwargs)


# ------------------------------------------------------- open desktop exchange


async def test_open_desktop_exchange_accepts_same_origin_loopback_and_arms_all(desktop_app, caplog):
    application = desktop_app()
    names = _names(application)
    caplog.set_level(logging.DEBUG)
    code = DesktopApi(DesktopBridge(), application=application).shell_code()
    assert code
    async with CleanJarClient(
        transport=ASGITransport(app=application), base_url=LOOPBACK_ORIGIN
    ) as client:
        exchange = await _post(
            client,
            "/api/v1/auth/desktop/exchange",
            code=code,
            headers={"Origin": LOOPBACK_ORIGIN},
        )
    assert exchange.status_code == 200, exchange.text
    assert exchange.json()["email"] == "owner@local"
    assert exchange.headers["cache-control"] == "no-store"
    values = _values(exchange)
    assert values[names.access]
    assert values[names.csrf]
    assert values[names.shell]
    assert values[names.desktop_csp]
    assert not values.get(names.refresh)
    assert "httponly" in _line(exchange, names.shell).lower()
    assert "samesite=strict" in _line(exchange, names.shell).lower()
    assert "httponly" in _line(exchange, names.desktop_csp).lower()
    assert "samesite=strict" in _line(exchange, names.desktop_csp).lower()
    # The one-time code never leaks into response body, headers or logs.
    assert code not in exchange.text
    assert code not in " ".join(f"{k}:{v}" for k, v in exchange.headers.items())
    assert code not in " ".join(exchange.headers.get_list("set-cookie"))
    assert code not in caplog.text
    header_names = {key.lower() for key in exchange.headers}
    assert "location" not in header_names
    assert "referer" not in header_names

    # The minted session + shell/marker cookies authenticate the owner.
    async with CleanJarClient(
        transport=ASGITransport(app=application), base_url=LOOPBACK_ORIGIN
    ) as client:
        me = await client.get("/api/v1/auth/me", headers=_session_headers(application, exchange))
        assert me.status_code == 200
        assert me.json()["email"] == "owner@local"
        csp = await client.get(
            "/health", headers={"Cookie": f"{names.desktop_csp}={_marker_value(application)}"}
        )
        assert "unsafe-eval" in csp.headers["content-security-policy"]


async def test_open_desktop_exchange_rejects_cross_site_null_remote_and_host_rebinding(
    desktop_app,
):
    application = desktop_app()
    async with CleanJarClient(
        transport=ASGITransport(app=application), base_url=LOOPBACK_ORIGIN
    ) as client:
        cases = [
            {"Origin": "https://evil.example"},
            {"Origin": "null"},
            {"Origin": LOOPBACK_ORIGIN, "Sec-Fetch-Site": "cross-site"},
            {"Origin": LOOPBACK_ORIGIN, "Host": "evil.example:8090"},
            {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"},
        ]
        for headers in cases:
            code = _code(application)
            response = await _post(
                client, "/api/v1/auth/desktop/exchange", code=code, headers=headers
            )
            assert response.status_code == 403, (headers, response.text)
            _assert_no_session_set(response, application)

        # Absent Origin is accepted only for non-browser loopback clients.
        code = _code(application)
        no_origin = await _post(
            client,
            "/api/v1/auth/desktop/exchange",
            code=code,
            headers={"User-Agent": "python-httpx/0.28"},
        )
        assert no_origin.status_code == 200, no_origin.text

        # Proof in the query or non-JSON bodies is refused.
        query = await client.post(
            "/api/v1/auth/desktop/exchange",
            params={"code": _code(application)},
            json={"code": _code(application)},
            headers={"Origin": LOOPBACK_ORIGIN},
        )
        assert query.status_code == 403
        _assert_no_session_set(query, application)
        wrong_type = await client.post(
            "/api/v1/auth/desktop/exchange",
            content=b'{"code": "x"}',
            headers={
                "Origin": LOOPBACK_ORIGIN,
                "Content-Type": "text/plain",
            },
        )
        assert wrong_type.status_code == 415
        _assert_no_session_set(wrong_type, application)
        wrong_code = await _post(
            client,
            "/api/v1/auth/desktop/exchange",
            code="not-a-real-code",
            headers={"Origin": LOOPBACK_ORIGIN},
        )
        assert wrong_code.status_code == 401
        _assert_no_session_set(wrong_code, application)
        missing_code = await client.post(
            "/api/v1/auth/desktop/exchange",
            json={},
            headers={"Origin": LOOPBACK_ORIGIN},
        )
        assert missing_code.status_code == 401
        _assert_no_session_set(missing_code, application)

    remote_transport = ASGITransport(app=application, client=("203.0.113.10", 4444))
    async with CleanJarClient(
        transport=remote_transport, base_url=LOOPBACK_ORIGIN
    ) as remote_client:
        code = _code(application)
        remote = await _post(
            remote_client,
            "/api/v1/auth/desktop/exchange",
            code=code,
            headers={"Origin": LOOPBACK_ORIGIN},
        )
        assert remote.status_code == 403
        _assert_no_session_set(remote, application)


async def test_desktop_exchange_code_replay_and_expiry_fail_closed(desktop_app):
    application = desktop_app()
    async with CleanJarClient(
        transport=ASGITransport(app=application), base_url=LOOPBACK_ORIGIN
    ) as client:
        code = _code(application)
        first = await _post(
            client,
            "/api/v1/auth/desktop/exchange",
            code=code,
            headers={"Origin": LOOPBACK_ORIGIN},
        )
        assert first.status_code == 200, first.text
        replay = await _post(
            client,
            "/api/v1/auth/desktop/exchange",
            code=code,
            headers={"Origin": LOOPBACK_ORIGIN},
        )
        assert replay.status_code == 401
        _assert_no_session_set(replay, application)

        application.state.auth.shell_bootstrap.ttl_seconds = 0.0
        expired = await _post(
            client,
            "/api/v1/auth/desktop/exchange",
            code=_code(application),
            headers={"Origin": LOOPBACK_ORIGIN},
        )
        assert expired.status_code == 401
        _assert_no_session_set(expired, application)


async def test_authenticated_desktop_exchange_is_404_before_cookie_or_origin_checks(desktop_app):
    application = desktop_app(auth_mode_env="authenticated")
    async with CleanJarClient(
        transport=ASGITransport(app=application), base_url=LOOPBACK_ORIGIN
    ) as client:
        registered = await _login(client)
        assert registered.status_code == 201, registered.text
        headers = _session_headers(application, registered)
        code = _code(application)
        response = await client.post(
            "/api/v1/auth/desktop/exchange",
            json={"code": code},
            headers={
                "Cookie": headers["Cookie"],
                "Origin": "https://evil.example",
            },
        )
        assert response.status_code == 404
        assert response.headers["cache-control"] == "no-store"
        # Neither a valid session nor the origin/cookie rules are consulted.
        names = _names(application)
        values = _values(response)
        assert names.access not in values
        assert names.refresh not in values
        assert names.shell not in values


async def test_open_desktop_exchange_rejects_valid_session_and_refresh_cookie(desktop_app):
    from nx_auth.session_flow import issue_session
    from nx_auth.tokens import AuthMode

    application = desktop_app()
    names = _names(application)
    async with CleanJarClient(
        transport=ASGITransport(app=application), base_url=LOOPBACK_ORIGIN
    ) as client:
        boot = await _post(
            client,
            "/api/v1/auth/desktop/exchange",
            code=_code(application),
            headers={"Origin": LOOPBACK_ORIGIN},
        )
        assert boot.status_code == 200, boot.text
        values = _values(boot)
        valid_cookie = _cookie_header(application, boot)
        code = _code(application)
        with_valid = await client.post(
            "/api/v1/auth/desktop/exchange",
            json={"code": code},
            headers={"Cookie": valid_cookie, "Origin": LOOPBACK_ORIGIN},
        )
        assert with_valid.status_code == 403
        _assert_no_session_set(with_valid, application)
        # Current valid auth cookies stay untouched.
        cleared = {name for name in values if _cleared(with_valid, name)}
        assert cleared == set()
        # The refused attempt did not consume the code.
        accepted = await _post(
            client,
            "/api/v1/auth/desktop/exchange",
            code=code,
            headers={"Origin": LOOPBACK_ORIGIN},
        )
        assert accepted.status_code == 200, accepted.text

        kit = application.state.auth
        owner = kit.provision_owner()
        kit.ensure_profile(owner.id)
        _access, refresh, _csrf = issue_session(
            kit, owner, auth_mode=AuthMode.LOCAL_BOOT, label="test", with_refresh=True
        )
        assert refresh
        refresh_cookie = f"{names.refresh}={refresh}"
        with_refresh = await _post(
            client,
            "/api/v1/auth/desktop/exchange",
            code=_code(application),
            headers={"Cookie": refresh_cookie, "Origin": LOOPBACK_ORIGIN},
        )
        assert with_refresh.status_code == 403
        _assert_no_session_set(with_refresh, application)


async def test_open_desktop_exchange_clears_stale_auth_cookies_and_ignores_them(desktop_app):
    application = desktop_app()
    names = _names(application)
    async with CleanJarClient(
        transport=ASGITransport(app=application), base_url=LOOPBACK_ORIGIN
    ) as client:
        stale = {
            "Cookie": (
                f"{names.access}=stale-access; {names.refresh}=stale-refresh; "
                f"{names.csrf}=stale-csrf"
            ),
            "Origin": LOOPBACK_ORIGIN,
        }
        rejected = await _post(
            client,
            "/api/v1/auth/desktop/exchange",
            code="wrong-code",
            headers=stale,
        )
        assert rejected.status_code == 401
        for name in (names.access, names.refresh, names.csrf):
            assert _cleared(rejected, name), (name, rejected.headers.get_list("set-cookie"))
        _assert_no_session_set(rejected, application)

        accepted = await _post(
            client,
            "/api/v1/auth/desktop/exchange",
            code=_code(application),
            headers=stale,
        )
        assert accepted.status_code == 200, accepted.text
        for name in (names.access, names.refresh, names.csrf):
            assert _cleared(accepted, name)
        assert _values(accepted)[names.access]

        # A valid access session plus a stale refresh cookie is 403 and clears
        # only the stale cookie, never the valid session.
        first = await _post(
            client,
            "/api/v1/auth/desktop/exchange",
            code=_code(application),
            headers={"Origin": LOOPBACK_ORIGIN},
        )
        mixed = await client.post(
            "/api/v1/auth/desktop/exchange",
            json={"code": _code(application)},
            headers={
                "Cookie": (
                    f"{names.access}={_values(first)[names.access]}; "
                    f"{names.csrf}={_values(first)[names.csrf]}; "
                    f"{names.refresh}=stale-refresh"
                ),
                "Origin": LOOPBACK_ORIGIN,
            },
        )
        assert mixed.status_code == 403
        assert _cleared(mixed, names.refresh)
        assert not _cleared(mixed, names.access)
        assert not _cleared(mixed, names.csrf)


# ---------------------------------------------------------------- shell exchange


async def test_shell_exchange_requires_session_csrf_and_never_mints_session(desktop_app):
    application = desktop_app(auth_mode_env="authenticated")
    names = _names(application)
    async with CleanJarClient(
        transport=ASGITransport(app=application), base_url=LOOPBACK_ORIGIN
    ) as client:
        registered = await _login(client)
        assert registered.status_code == 201, registered.text
        session = _session_headers(application, registered)
        code = _code(application)
        missing_csrf = await _post(
            client,
            "/api/v1/shell/exchange",
            code=code,
            headers={
                "Cookie": session["Cookie"],
                "Origin": LOOPBACK_ORIGIN,
            },
        )
        assert missing_csrf.status_code == 403
        assert "csrf" in missing_csrf.text.lower()

        good = await _post(
            client,
            "/api/v1/shell/exchange",
            code=code,
            headers={
                "Cookie": session["Cookie"],
                "Origin": LOOPBACK_ORIGIN,
                "X-CSRF-Token": session["X-CSRF-Token"],
            },
        )
        assert good.status_code == 200, good.text
        assert good.headers["cache-control"] == "no-store"
        values = _values(good)
        assert values.get(names.shell)
        assert values.get(names.desktop_csp)
        assert not values.get(names.access)
        assert not values.get(names.refresh)
        assert not values.get(names.csrf)

        # The session still authenticates with the freshly armed shell cookies.
        refreshed_cookie = (
            f"{names.access}={_values(registered)[names.access]}; "
            f"{names.csrf}={session['X-CSRF-Token']}; "
            f"{names.shell}={values[names.shell]}; "
            f"{names.desktop_csp}={values[names.desktop_csp]}"
        )
        me = await client.get("/api/v1/auth/me", headers={"Cookie": refreshed_cookie})
        assert me.status_code == 200

        # Wrong/stale session cookie + CSRF echo is refused.
        bad_session = await _post(
            client,
            "/api/v1/shell/exchange",
            code=_code(application),
            headers={
                "Cookie": f"{names.access}=bogus; {names.csrf}=csrf; {names.shell}=bogus",
                "Origin": LOOPBACK_ORIGIN,
                "X-CSRF-Token": "csrf",
            },
        )
        assert bad_session.status_code == 403
        _assert_no_session_set(bad_session, application)

        # Missing code on a valid re-arm fails closed.
        no_code = await client.post(
            "/api/v1/shell/exchange",
            json={},
            headers={
                "Cookie": session["Cookie"],
                "Origin": LOOPBACK_ORIGIN,
                "X-CSRF-Token": session["X-CSRF-Token"],
            },
        )
        assert no_code.status_code == 401
        _assert_no_session_set(no_code, application)

        # A shell cookie alone (no session, no code) never mints a session.
        cookie_only = await client.post(
            "/api/v1/shell/exchange",
            json={},
            headers={
                "Cookie": f"{names.shell}={_shell_value(application)}",
                "Origin": LOOPBACK_ORIGIN,
            },
        )
        assert cookie_only.status_code == 401
        _assert_no_session_set(cookie_only, application)


async def test_open_desktop_shell_exchange_arms_only_shell_cookies_without_session(desktop_app):
    application = desktop_app()
    names = _names(application)
    async with CleanJarClient(
        transport=ASGITransport(app=application), base_url=LOOPBACK_ORIGIN
    ) as client:
        response = await _post(
            client,
            "/api/v1/shell/exchange",
            code=_code(application),
            headers={"Origin": LOOPBACK_ORIGIN},
        )
        assert response.status_code == 200, response.text
        values = _values(response)
        assert values.get(names.shell)
        assert values.get(names.desktop_csp)
        assert not values.get(names.access)
        assert not values.get(names.refresh)
        assert not values.get(names.csrf)
        # Shell cookies alone never authenticate an API session route.
        me = await client.get(
            "/api/v1/auth/me",
            headers={
                "Cookie": (
                    f"{names.shell}={values[names.shell]}; "
                    f"{names.desktop_csp}={values[names.desktop_csp]}"
                )
            },
        )
        assert me.status_code == 401


async def test_shell_exchange_is_404_in_server_mode(monkeypatch, tmp_path):
    application = _boot_app(monkeypatch, tmp_path, identity_mode="server", public_url=PUBLIC_ORIGIN)
    async with CleanJarClient(
        transport=ASGITransport(app=application), base_url=PUBLIC_ORIGIN
    ) as client:
        response = await _post(
            client,
            "/api/v1/shell/exchange",
            code=_code(application),
            headers={"Origin": PUBLIC_ORIGIN},
        )
        assert response.status_code == 404
        _assert_no_session_set(response, application)

        exchange = await _post(
            client,
            "/api/v1/auth/desktop/exchange",
            code=_code(application),
            headers={"Origin": PUBLIC_ORIGIN},
        )
        assert exchange.status_code == 404
        _assert_no_session_set(exchange, application)


# ---------------------------------------------- authenticated desktop lifecycle


async def test_authenticated_desktop_login_relogin_logout_all_and_restart_rearm(
    desktop_app, monkeypatch, tmp_path
):
    application = desktop_app(auth_mode_env="authenticated")
    names = _names(application)
    async with CleanJarClient(
        transport=ASGITransport(app=application), base_url=LOOPBACK_ORIGIN
    ) as client:
        registered = await _login(client)
        assert registered.status_code == 201, registered.text
        first_values = _values(registered)
        for name in (
            names.access,
            names.refresh,
            names.csrf,
            names.shell,
            names.desktop_csp,
        ):
            assert first_values.get(name), (name, registered.headers.get_list("set-cookie"))
        marker_one = first_values[names.desktop_csp]

        login = await client.post(
            "/api/v1/auth/login",
            json={"email": "desk@example.com", "password": PASSWORD},
            headers={"Origin": LOOPBACK_ORIGIN},
        )
        assert login.status_code == 200, login.text
        login_values = _values(login)
        assert login_values.get(names.shell)
        assert login_values.get(names.desktop_csp)
        assert login_values[names.desktop_csp] != marker_one
        assert login_values[names.access] != first_values[names.access]

        cross = await client.post(
            "/api/v1/auth/login",
            json={"email": "desk@example.com", "password": PASSWORD},
            headers={"Origin": "https://evil.example"},
        )
        assert cross.status_code == 403
        assert not _values(cross).get(names.access)
        assert not _values(cross).get(names.shell)

        logout = await client.post(
            "/api/v1/auth/logout",
            headers={
                "Cookie": _cookie_header(application, login),
                "Origin": LOOPBACK_ORIGIN,
                "X-CSRF-Token": login_values[names.csrf],
            },
        )
        assert logout.status_code == 200, logout.text
        for name in (
            names.access,
            names.refresh,
            names.csrf,
            names.shell,
            names.desktop_csp,
        ):
            assert _cleared(logout, name), (name, logout.headers.get_list("set-cookie"))

        # Re-login arms again, then logout-all clears every cookie.
        again = await client.post(
            "/api/v1/auth/login",
            json={"email": "desk@example.com", "password": PASSWORD},
            headers={"Origin": LOOPBACK_ORIGIN},
        )
        assert again.status_code == 200, again.text
        again_values = _values(again)
        assert again_values.get(names.shell)
        assert again_values.get(names.desktop_csp)
        logout_all = await client.post(
            "/api/v1/auth/logout-all",
            headers={
                "Cookie": _cookie_header(application, again),
                "Origin": LOOPBACK_ORIGIN,
                "X-CSRF-Token": again_values[names.csrf],
            },
        )
        assert logout_all.status_code == 200, logout_all.text
        for name in (
            names.access,
            names.refresh,
            names.csrf,
            names.shell,
            names.desktop_csp,
        ):
            assert _cleared(logout_all, name)

        # Server restart invalidates the boot id and stale cookie values.
        login = await client.post(
            "/api/v1/auth/login",
            json={"email": "desk@example.com", "password": PASSWORD},
            headers={"Origin": LOOPBACK_ORIGIN},
        )
        assert login.status_code == 200, login.text
        old_shell = _values(login)[names.shell]
        old_marker = _values(login)[names.desktop_csp]
        old_cookie = _cookie_header(application, login)
        application.state.auth.shell_bootstrap.rotate_boot()
        stale = await client.get(
            "/api/v1/auth/me",
            headers={"Cookie": old_cookie},
        )
        assert stale.status_code == 403
        assert _cleared(stale, names.shell)
        assert _cleared(stale, names.desktop_csp)
        health = await client.get(
            "/health",
            headers={"Cookie": f"{names.desktop_csp}={old_marker}"},
        )
        assert "unsafe-eval" not in health.headers["content-security-policy"]
        assert _cleared(health, names.desktop_csp)

        # Login after restart arms fresh shell/marker cookies (never old ones).
        restarted = await client.post(
            "/api/v1/auth/login",
            json={"email": "desk@example.com", "password": PASSWORD},
            headers={"Origin": LOOPBACK_ORIGIN},
        )
        assert restarted.status_code == 200, restarted.text
        assert _values(restarted)[names.shell] != old_shell
        assert _values(restarted)[names.desktop_csp] != old_marker
        me = await client.get("/api/v1/auth/me", headers=_session_headers(application, restarted))
        assert me.status_code == 200


async def test_session_bound_desktop_marker_goes_strict_after_session_revocation(desktop_app):
    application = desktop_app(auth_mode_env="authenticated")
    names = _names(application)
    kit = application.state.auth
    async with CleanJarClient(
        transport=ASGITransport(app=application), base_url=LOOPBACK_ORIGIN
    ) as client:
        registered = await _login(client)
        assert registered.status_code == 201, registered.text
        marker = _values(registered)[names.desktop_csp]
        user = kit.users.get_by_email("desk@example.com")
        assert user is not None
        kit.sessions.revoke_all_for_user(user.id)
        kit.users.bump_token_version(user.id)
        response = await client.get("/health", headers={"Cookie": f"{names.desktop_csp}={marker}"})
        assert "unsafe-eval" not in response.headers["content-security-policy"]


# ----------------------------------------------------------- system browser flow


async def test_system_browser_navigation_arms_only_boot_cookies_without_session(
    desktop_app, tmp_path
):
    """Auth-kit's top-level open-navigation arming sets shell/marker only.

    A real system browser never receives the one-time code (it exists only
    in the pywebview bridge), so navigation must not mint a session and the
    exchange without a code fails closed.
    """
    application = desktop_app(spa_dist=str(_spa_dir(tmp_path)))
    names = _names(application)
    async with CleanJarClient(
        transport=ASGITransport(app=application), base_url=LOOPBACK_ORIGIN
    ) as client:
        navigation = await client.get(
            "/",
            headers={"Sec-Fetch-Site": "none", "Sec-Fetch-Mode": "navigate"},
        )
        assert navigation.status_code == 200
        nav_values = _values(navigation)
        assert nav_values.get(names.shell)
        assert nav_values.get(names.desktop_csp)
        assert not nav_values.get(names.access)
        assert not nav_values.get(names.refresh)
        assert not nav_values.get(names.csrf)
        assert "httponly" in _line(navigation, names.shell).lower()
        assert "samesite=strict" in _line(navigation, names.shell).lower()

        # Without the pywebview-delivered code the navigation cookies alone
        # cannot exchange (the browser has no bridge to mint one).
        exchange = await client.post(
            "/api/v1/auth/desktop/exchange",
            json={},
            headers={
                "Cookie": (
                    f"{names.shell}={nav_values[names.shell]}; "
                    f"{names.desktop_csp}={nav_values[names.desktop_csp]}"
                ),
                "Origin": LOOPBACK_ORIGIN,
            },
        )
        assert exchange.status_code == 401
        _assert_no_session_set(exchange, application)

        # A legacy query marker, an Origin or an existing auth cookie prevents
        # the navigation arm — there is no URL-secret fallback.
        for headers in (
            {"Sec-Fetch-Site": "none", "Sec-Fetch-Mode": "navigate"},
            {
                "Sec-Fetch-Site": "none",
                "Sec-Fetch-Mode": "navigate",
                "Origin": "https://evil.example",
            },
            {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate"},
            {
                "Sec-Fetch-Site": "none",
                "Sec-Fetch-Mode": "navigate",
                "Cookie": f"{names.access}=existing",
            },
        ):
            params = (
                {"shell": "legacy"}
                if headers.get("Origin") is None and "Cookie" not in headers
                else None
            )
            response = await client.get("/", headers=headers, params=params)
            assert response.status_code == 200
            assert not _values(response).get(names.shell)
            assert not _values(response).get(names.desktop_csp)


# --------------------------------------------------------------- refresh carve-out


async def test_server_web_refresh_accepts_configured_origin_and_rejects_others(
    monkeypatch, tmp_path
):
    application = _boot_app(
        monkeypatch,
        tmp_path,
        identity_mode="server",
        public_url=f"{PUBLIC_ORIGIN}/",
    )
    names = _names(application)
    async with CleanJarClient(
        transport=ASGITransport(app=application), base_url=PUBLIC_ORIGIN
    ) as client:
        registered = await _login(client, origin=None)
        assert registered.status_code == 201, registered.text
        values = _values(registered)
        assert values.get(names.refresh)
        access = values[names.access]
        csrf = values[names.csrf]

        refresh_cookie = {names.refresh: values[names.refresh]}

        for origin in (
            "https://evil.example",
            "null",
            "https://other.example",
        ):
            refused = await client.post(
                "/api/v1/auth/refresh",
                headers={
                    "Cookie": f"{names.refresh}={refresh_cookie[names.refresh]}",
                    "Origin": origin,
                },
            )
            assert refused.status_code == 403, (origin, refused.text)
            assert not _values(refused).get(names.access)

        # Access/session cookie alone never refreshes or mints.
        cookie_only = await client.post(
            "/api/v1/auth/refresh",
            headers={
                "Cookie": f"{names.access}={access}; {names.csrf}={csrf}",
                "Origin": PUBLIC_ORIGIN,
            },
        )
        assert cookie_only.status_code == 401
        assert not _values(cookie_only).get(names.access)
        bearer_access = await client.post(
            "/api/v1/auth/refresh",
            headers={"Authorization": f"Bearer {access}", "Origin": PUBLIC_ORIGIN},
        )
        assert bearer_access.status_code == 401
        assert not _values(bearer_access).get(names.access)

        # Browser refresh cookie without Origin is refused.
        missing_origin = await client.post(
            "/api/v1/auth/refresh",
            headers={"Cookie": f"{names.refresh}={refresh_cookie[names.refresh]}"},
        )
        assert missing_origin.status_code == 403

        # Configured non-loopback same-origin is accepted with no JSON body;
        # empty/non-JSON bodies are ignored.
        accepted = await client.post(
            "/api/v1/auth/refresh",
            headers={
                "Cookie": f"{names.refresh}={refresh_cookie[names.refresh]}",
                "Origin": PUBLIC_ORIGIN,
            },
        )
        assert accepted.status_code == 200, accepted.text
        assert accepted.headers["cache-control"] == "no-store"
        rotated = _values(accepted)
        assert rotated.get(names.access)
        assert rotated.get(names.refresh)
        assert rotated.get(names.csrf)
        assert not rotated.get(names.shell)
        assert not rotated.get(names.desktop_csp)

        non_json = await client.post(
            "/api/v1/auth/refresh",
            content=b"not json at all",
            headers={
                "Cookie": f"{names.refresh}={rotated[names.refresh]}",
                "Origin": PUBLIC_ORIGIN,
                "Content-Type": "text/plain",
            },
        )
        assert non_json.status_code == 200, non_json.text
        assert _values(non_json).get(names.access)


async def test_unconfigured_server_web_refresh_requires_loopback_origin(monkeypatch, tmp_path):
    application = _boot_app(monkeypatch, tmp_path, identity_mode="server", public_url=None)
    names = _names(application)
    async with CleanJarClient(
        transport=ASGITransport(app=application), base_url=PUBLIC_ORIGIN
    ) as client:
        registered = await _login(client, origin=None)
        assert registered.status_code == 201, registered.text
        refresh = _values(registered)[names.refresh]
        refused = await client.post(
            "/api/v1/auth/refresh",
            headers={"Cookie": f"{names.refresh}={refresh}", "Origin": PUBLIC_ORIGIN},
        )
        assert refused.status_code == 403
        assert not _values(refused).get(names.access)


async def test_server_web_refresh_behind_vite_change_origin_uses_public_url(monkeypatch, tmp_path):
    browser_origin = "http://localhost:3100"
    backend = "http://127.0.0.1:8100"
    application = _boot_app(
        monkeypatch,
        tmp_path,
        identity_mode="server",
        public_url=browser_origin,
    )
    assert application.state.auth.config.public_origin == browser_origin
    names = _names(application)
    async with CleanJarClient(transport=ASGITransport(app=application), base_url=backend) as client:
        registered = await _login(client, origin=None)
        assert registered.status_code == 201, registered.text
        refresh = _values(registered)[names.refresh]
        # changeOrigin=true proxy shape: Host is the backend 127.0.0.1:8100
        # while the browser Origin is the Vite origin localhost:3100.
        accepted = await client.post(
            "/api/v1/auth/refresh",
            headers={
                "Cookie": f"{names.refresh}={refresh}",
                "Origin": browser_origin,
            },
        )
        assert accepted.status_code == 200, accepted.text
        rotated = _values(accepted)[names.refresh]
        listener_origin_refused = await client.post(
            "/api/v1/auth/refresh",
            headers={
                "Cookie": f"{names.refresh}={rotated}",
                "Origin": backend,
            },
        )
        assert listener_origin_refused.status_code == 403


async def test_desktop_dev_refresh_behind_host_preserving_vite_proxy(monkeypatch, tmp_path):
    monkeypatch.delenv("CAREER_SHELL", raising=False)
    browser_origin = "http://localhost:3100"
    application = _boot_app(
        monkeypatch,
        tmp_path,
        identity_mode="desktop",
        auth_mode="authenticated",
        public_url=browser_origin,
    )
    assert application.state.auth.shell_attached is False
    names = _names(application)
    async with CleanJarClient(
        transport=ASGITransport(app=application), base_url=browser_origin
    ) as client:
        registered = await _login(client, origin=browser_origin)
        assert registered.status_code == 201, registered.text
        refresh = _values(registered)[names.refresh]
        # Vite preserves Host (changeOrigin=false), so the desktop/local
        # listener origin is the browser origin and refresh succeeds.
        accepted = await client.post(
            "/api/v1/auth/refresh",
            headers={
                "Cookie": f"{names.refresh}={refresh}",
                "Origin": browser_origin,
            },
        )
        assert accepted.status_code == 200, accepted.text
        rotated = _values(accepted)[names.refresh]
        refused = await client.post(
            "/api/v1/auth/refresh",
            headers={
                "Cookie": f"{names.refresh}={rotated}",
                "Origin": "http://127.0.0.1:8100",
            },
        )
        assert refused.status_code == 403


async def test_shell_gate_refusal_carries_baseline_security_headers(desktop_app):
    application = desktop_app()
    async with CleanJarClient(
        transport=ASGITransport(app=application), base_url=LOOPBACK_ORIGIN
    ) as client:
        denied = await client.get("/api/v1/auth/me")
    assert denied.status_code == 403
    headers = {key.lower(): value for key, value in denied.headers.items()}
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "default-src 'self'" in headers["content-security-policy"]


async def test_desktop_refresh_accepts_loopback_origin_and_rejects_cross_origin(desktop_app):
    application = desktop_app(auth_mode_env="authenticated")
    names = _names(application)
    async with CleanJarClient(
        transport=ASGITransport(app=application), base_url=LOOPBACK_ORIGIN
    ) as client:
        registered = await _login(client)
        assert registered.status_code == 201, registered.text
        values = _values(registered)
        refresh = values[names.refresh]
        for origin in ("https://evil.example", "null"):
            refused = await client.post(
                "/api/v1/auth/refresh",
                headers={"Cookie": f"{names.refresh}={refresh}", "Origin": origin},
            )
            assert refused.status_code == 403
            assert not _values(refused).get(names.access)
        accepted = await client.post(
            "/api/v1/auth/refresh",
            headers={"Cookie": f"{names.refresh}={refresh}", "Origin": LOOPBACK_ORIGIN},
        )
        assert accepted.status_code == 200, accepted.text
        rotated = _values(accepted)
        assert rotated.get(names.access)
        assert rotated.get(names.refresh)
        assert rotated.get(names.csrf)
        assert rotated.get(names.shell)
        assert rotated.get(names.desktop_csp)
