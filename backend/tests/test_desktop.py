"""Phase 30 — desktop background mode: single-instance, close-to-tray,
auto-start, the desktop notification channel and the shutdown drain."""

import asyncio
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import _test_session


@pytest.fixture
async def kinds(db):
    """The launch notification kinds (truncated by clean_db)."""
    from app.seeds.run import seed_notification_kinds

    return await seed_notification_kinds(db)


# ------------------------------------------------------------- single instance


async def test_second_launch_focuses_first(tmp_path: Path):
    from app.desktop.single_instance import SingleInstance

    focused: list[bool] = []
    first = SingleInstance(tmp_path, on_focus_request=lambda: focused.append(True))
    assert first.acquire() is True
    try:
        second = SingleInstance(tmp_path, on_focus_request=lambda: None)
        # The failed acquire's handshake probe IS the focus ping.
        assert second.acquire() is False
        for _ in range(50):  # the listener thread delivers asynchronously
            if focused:
                break
            await asyncio.sleep(0.02)
        assert focused == [True]
    finally:
        first.release()


async def test_stale_lock_recovered(tmp_path: Path):
    """Dead PID + dead socket ⇒ the lock is reclaimed, not honoured."""
    from app.desktop.single_instance import SingleInstance

    (tmp_path / "app.lock").write_text('{"pid": 999999999, "socket": "x"}')
    (tmp_path / "app.sock").write_text("")
    instance = SingleInstance(tmp_path, on_focus_request=lambda: None)
    try:
        assert instance.acquire() is True
    finally:
        instance.release()


async def test_release_removes_lock_files(tmp_path: Path):
    from app.desktop.single_instance import SingleInstance

    instance = SingleInstance(tmp_path, on_focus_request=lambda: None)
    instance.acquire()
    instance.release()
    assert not (tmp_path / "app.sock").exists()
    assert not (tmp_path / "app.lock").exists()


# ------------------------------------------------------------ desktop settings


def test_desktop_settings_roundtrip(tmp_path: Path):
    from app.desktop.settings import DesktopSettings

    loaded = DesktopSettings.load(tmp_path)
    assert loaded.close_to_tray is None  # unchosen: first-run prompt
    assert loaded.autostart is False

    loaded.close_to_tray = True
    loaded.autostart = True
    loaded.save(tmp_path)
    reloaded = DesktopSettings.load(tmp_path)
    assert reloaded.close_to_tray is True
    assert reloaded.autostart is True


def test_should_hide_on_close(tmp_path: Path):
    from app.desktop.settings import DesktopSettings, should_hide_on_close

    assert should_hide_on_close(tmp_path) is False  # unchosen closes outright
    settings = DesktopSettings.load(tmp_path)
    settings.close_to_tray = True
    settings.save(tmp_path)
    assert should_hide_on_close(tmp_path) is True


# ------------------------------------------------------------------- autostart


def test_autostart_written_and_removed(tmp_path: Path):
    from app.desktop import autostart

    environ = {"XDG_CONFIG_HOME": str(tmp_path)}
    assert autostart.is_autostart_enabled(environ) is False
    assert autostart.set_autostart(True, environ) is True
    path = tmp_path / "autostart" / "career-assistant.desktop"
    assert path.is_file()
    body = path.read_text(encoding="utf-8")
    assert "--tray" in body
    assert "[Desktop Entry]" in body
    assert autostart.is_autostart_enabled(environ) is True

    assert autostart.set_autostart(False, environ) is True
    assert not path.exists()
    assert autostart.is_autostart_enabled(environ) is False


# ------------------------------------------------------ desktop channel funnel


async def test_emit_dispatches_to_registered_channel(db, kinds):
    from app.desktop.notifier import DesktopChannel
    from app.services import notification_channels
    from app.services.notification_service import NotificationService

    seen: list[dict] = []
    bridge = _FakeBridge()

    class _RecordingChannel(DesktopChannel):
        async def send(self, ctx):
            seen.append(
                {
                    "user_id": ctx.user_id,
                    "kind": ctx.kind,
                    "title": ctx.title,
                    "body": ctx.body,
                    "payload": ctx.payload,
                    "severity": ctx.severity,
                }
            )
            return "delivered", None

    notification_channels.register_channel(_RecordingChannel(bridge))
    try:
        user_id = await _make_user(db, "dispatch@example.com")
        notification = await NotificationService(db).emit(
            "fit_threshold",
            [user_id],
            title="Strong fit",
            body=" reached 8/10",
            payload={"link": "/jobs/ENG-1"},
            dedup_key=f"fit:{user_id}",
        )
        assert notification is not None
        assert len(seen) == 1
        assert seen[0]["user_id"] == user_id
        assert seen[0]["kind"] == "fit_threshold"
        assert seen[0]["title"] == "Strong fit"
        assert seen[0]["payload"]["link"] == "/jobs/ENG-1"
    finally:
        notification_channels.unregister_channel("desktop")
    assert notification_channels.get_channel("desktop") is None


async def test_dispatch_dedup_suppressed_means_no_toast(db, kinds):
    """Dedup collapse ⇒ no inbox row ⇒ no toast (single funnel)."""
    from app.desktop.notifier import DesktopChannel
    from app.services import notification_channels
    from app.services.notification_service import NotificationService

    calls: list[int] = []
    bridge = _FakeBridge()

    class _CountingChannel(DesktopChannel):
        async def send(self, ctx):
            calls.append(1)
            return "delivered", None

    notification_channels.register_channel(_CountingChannel(bridge))
    try:
        user_id = await _make_user(db, "dedup@example.com")
        first = await NotificationService(db).emit(
            "digest_ready",
            [user_id],
            title="Weekly digest",
            dedup_key=f"digest:{user_id}",
        )
        second = await NotificationService(db).emit(
            "digest_ready",
            [user_id],
            title="Weekly digest",
            dedup_key=f"digest:{user_id}",
        )
        assert first is not None and second is None
        assert len(calls) == 1
        await db.rollback()
    finally:
        notification_channels.unregister_channel("desktop")


async def _make_user(db, email: str) -> uuid.UUID:
    """A real user row (notifications FK requires one)."""
    from app.models.user_model import User

    user = User(email=email, password_hash="test-only", full_name="T")
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user.id


class _FakeBridge:
    def __init__(self, available: bool = True):
        self.toasts: list[dict] = []
        self.available = available

    def notify(self, *, title, body, kind, severity="info", link=""):
        if not self.available:
            return False
        self.toasts.append({"title": title, "body": body, "kind": kind, "link": link})
        return True

    def show_and_focus(self):
        return None


async def test_quiet_hours_suppress_toast_but_inbox_filled(db, kinds):
    """Dispatch guard (: quiet hours kill the toast, never
    the inbox row)."""
    from app.desktop.notifier import DesktopChannel
    from app.services import notification_channels
    from app.services.notification_service import NotificationService

    bridge = _FakeBridge()
    notification_channels.register_channel(DesktopChannel(bridge))
    try:
        user_id = await _make_user(db, "quiet@example.com")
        # Fixed "now" deep inside the window — the 00:00-23:59 span leaves
        # 23:59:00-24:00 awake, so a wall-clock run inside that minute
        # toasted instead of suppressing (same CI 23:59 UTC flake family).
        quiet_service = NotificationService(
            db, clock=lambda: datetime(2026, 1, 15, 3, 30, tzinfo=UTC)
        )
        await quiet_service.set_global_prefs(
            user_id,
            desktop_channel_enabled=True,
            quiet_hours={"start": "00:00", "end": "23:59"},
        )
        row = await quiet_service.emit("fit_threshold", [user_id], title="Strong fit")
        assert row is not None  # inbox filled
        assert bridge.toasts == []  # toast suppressed at dispatch

        await quiet_service.set_global_prefs(
            user_id, desktop_channel_enabled=True, quiet_hours=None
        )
        await quiet_service.emit("fit_threshold", [user_id], title="Strong fit 2")
        assert len(bridge.toasts) == 1
        assert bridge.toasts[0]["link"] == ""
        await db.rollback()
    finally:
        notification_channels.unregister_channel("desktop")


async def test_channel_disabled_means_no_dispatch(db, kinds):
    from app.desktop.notifier import DesktopChannel
    from app.services import notification_channels
    from app.services.notification_service import NotificationService

    bridge = _FakeBridge()
    notification_channels.register_channel(DesktopChannel(bridge))
    try:
        user_id = await _make_user(db, "disabled@example.com")
        await NotificationService(db).set_global_prefs(user_id, desktop_channel_enabled=False)
        row = await NotificationService(db).emit("fit_threshold", [user_id], title="Strong fit")
        assert row is not None
        assert bridge.toasts == []
        await db.rollback()
    finally:
        notification_channels.unregister_channel("desktop")


async def test_dispatcher_failure_does_not_break_emit(db, kinds):
    from app.desktop.notifier import DesktopChannel
    from app.services import notification_channels
    from app.services.notification_service import NotificationService

    class _BrokenChannel(DesktopChannel):
        async def send(self, ctx):
            raise RuntimeError("channel down")

    notification_channels.register_channel(_BrokenChannel(_FakeBridge()))
    try:
        user_id = await _make_user(db, "broken@example.com")
        row = await NotificationService(db).emit("fit_threshold", [user_id], title="Strong fit")
        assert row is not None
        await db.rollback()
    finally:
        notification_channels.unregister_channel("desktop")


def test_within_quiet_hours_overnight_window():
    from datetime import datetime

    from app.services.notification_channels import within_quiet_hours

    quiet = {"start": "22:00", "end": "07:00"}
    late = datetime(2026, 8, 31, 23, 0, tzinfo=UTC)
    early = datetime(2026, 8, 31, 6, 0, tzinfo=UTC)
    noon = datetime(2026, 8, 31, 12, 0, tzinfo=UTC)
    assert within_quiet_hours(quiet, late) is True
    assert within_quiet_hours(quiet, early) is True
    assert within_quiet_hours(quiet, noon) is False
    assert within_quiet_hours(None, late) is False
    assert within_quiet_hours({"start": "bad", "end": "07:00"}, late) is False


def test_quiet_hours_compute_in_utc_when_profile_zone_unset():
    """No chosen zone (the new default) must not disable the guard.

    Quiet hours are evaluated against UTC when the profile has no zone;
    the unset value stays `None` rather than being rewritten to `"UTC"`.
    """
    from datetime import datetime

    from app.schemas.profile import BasicSection
    from app.services.notification_channels import within_quiet_hours

    assert BasicSection().timezone is None
    quiet = {"start": "00:00", "end": "23:59"}
    assert within_quiet_hours(quiet, datetime(2026, 1, 15, 3, 30, tzinfo=UTC)) is True


# ------------------------------------------------------- preferences endpoints


async def test_preferences_default_then_update(client, auth_headers, kinds):
    """The preferences endpoint returns the full kind matrix."""
    response = await client.get("/api/v1/notifications/preferences", headers=auth_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["desktop_channel_enabled"] is True
    assert body["quiet_hours"] is None
    assert body["channels"] == ["in_app", "browser", "email", "webhook"]
    kind_keys = {kind["key"]: kind for kind in body["kinds"]}
    assert "fit_threshold" in kind_keys
    assert kind_keys["fit_threshold"]["enabled"] is True
    assert kind_keys["fit_threshold"]["overridden"] is False

    mute = await client.put(
        "/api/v1/notifications/preferences/fit_threshold",
        json={"enabled": False},
        headers=auth_headers,
    )
    assert mute.status_code == 200
    assert mute.json() == {
        "key": "fit_threshold",
        "enabled": False,
        "channels": ["in_app", "desktop", "browser"],
    }

    updated = await client.put(
        "/api/v1/notifications/preferences",
        json={
            "desktop_channel_enabled": False,
            "quiet_hours": {"start": "22:00", "end": "07:00"},
        },
        headers=auth_headers,
    )
    assert updated.status_code == 200
    assert updated.json() == {
        "desktop_channel_enabled": False,
        "quiet_hours": {"start": "22:00", "end": "07:00"},
    }

    matrix = await client.get("/api/v1/notifications/preferences", headers=auth_headers)
    kinds = {kind["key"]: kind for kind in matrix.json()["kinds"]}
    assert kinds["fit_threshold"]["overridden"] is True

    cleared = await client.put(
        "/api/v1/notifications/preferences",
        json={"desktop_channel_enabled": True, "quiet_hours": None},
        headers=auth_headers,
    )
    assert cleared.status_code == 200
    assert cleared.json()["quiet_hours"] is None


async def test_kind_pref_unknown_kind_404(client, auth_headers):
    response = await client.put(
        "/api/v1/notifications/preferences/no_such_kind",
        json={"enabled": False},
        headers=auth_headers,
    )
    assert response.status_code == 404


async def test_preferences_reject_bad_quiet_hours(client, auth_headers):
    response = await client.put(
        "/api/v1/notifications/preferences",
        json={
            "desktop_channel_enabled": True,
            "quiet_hours": {"start": "25:00", "end": "07:00"},
        },
        headers=auth_headers,
    )
    assert response.status_code == 422


# ---------------------------------------------------------- bootstrap channels


async def test_bootstrap_declares_web_channels(client, auth_headers):
    from app.core.config import settings

    assert settings.desktop_mode is False
    response = await client.get("/api/v1/me/bootstrap", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["notification_channels"] == [
        "in_app",
        "browser",
        "email",
        "webhook",
    ]


async def test_bootstrap_declares_desktop_channels(client, auth_headers, monkeypatch):
    from app.core.config import settings
    from app.desktop.notifier import DesktopChannel
    from app.services import notification_channels

    # Built-ins register lazily (import-time cycle avoidance) — trigger
    # that first so the registry order is deterministic regardless of
    # which tests ran earlier in this process (xdist `load` scheduling).
    notification_channels.registered_channels()
    notification_channels.register_channel(DesktopChannel(_FakeBridge()))
    try:
        monkeypatch.setattr(settings, "desktop_mode", True)
        assert set(notification_channels.available_channels()) == {
            "in_app",
            "browser",
            "desktop",
            "email",
            "webhook",
        }
        response = await client.get("/api/v1/me/bootstrap", headers=auth_headers)
        assert response.json()["notification_channels"] == [
            "in_app",
            "desktop",
            "browser",
            "email",
            "webhook",
        ]
    finally:
        notification_channels.unregister_channel("desktop")


# -------------------------------------------------------------- tray pure math


def test_badge_and_icon_states():
    from app.desktop.tray import TrayStatus, badge_label, icon_state

    assert icon_state(TrayStatus()) == "idle"
    assert icon_state(TrayStatus(sync_running=True)) == "sync"
    assert icon_state(TrayStatus(unread=3)) == "unread"
    assert icon_state(TrayStatus(unread=2, sync_running=True)) == "sync"
    assert badge_label(0) is None
    assert badge_label(7) == "7"
    assert badge_label(10) == "9+"


def test_menu_model_shape():
    from app.desktop.tray import build_menu_model

    menu = build_menu_model(
        saved_searches=[{"schedule_id": "s1", "label": "qa", "enabled": True}],
        notifications=[{"id": "n1", "title": "Strong fit"}],
        unread=4,
        close_to_tray=True,
        autostart=False,
    )
    ids = [item["id"] for item in menu]
    assert ids[:2] == ["open", "configure_ai"]
    assert ids[2] == "sync_now"
    assert "notifications" in ids and "quit" in ids
    notifications = next(item for item in menu if item["id"] == "notifications")
    assert notifications["label"] == "Notifications (4)"
    assert {"id": "notification:n1", "label": "Strong fit"} in notifications["items"]
    assert {"id": "notifications:mark_read", "label": "Mark all read"} in (notifications["items"])
    searches = next(item for item in menu if item["id"] == "saved_searches")
    assert {"id": "search:s1:run", "label": "Run now — qa"} in searches["items"]
    assert {"id": "search:s1:toggle", "label": "Disable qa"} in searches["items"]
    assert {
        "id": "toggle_close_to_tray",
        "label": "Close to tray",
        "checked": True,
    } in menu
    assert {
        "id": "toggle_autostart",
        "label": "Start on login",
        "checked": False,
    } in menu


def test_menu_model_offers_ai_setup():
    """Plan 118.2: the tray is a first-run entry into AI configuration."""
    from app.desktop.tray import build_menu_model

    menu = build_menu_model(
        saved_searches=[],
        notifications=[],
        unread=0,
        close_to_tray=False,
        autostart=False,
    )
    assert {"id": "configure_ai", "label": "Configure AI provider"} in menu
    assert [item["id"] for item in menu[:2]] == ["open", "configure_ai"]


class _RecordingWindow:
    def __init__(self):
        self.scripts = []

    def evaluate_js(self, script):
        self.scripts.append(script)

    def show(self):
        return None

    def restore(self):
        return None


def test_bridge_navigates_the_spa_router():
    """The shell never owns the router: it only asks the SPA to route."""
    from app.desktop.bridge import DesktopBridge

    bridge = DesktopBridge()
    window = _RecordingWindow()
    bridge.attach(window)
    assert bridge.navigate("/settings/ai") is True
    assert window.scripts[-1] == (
        'window.__caDesktopNavigate && window.__caDesktopNavigate("/settings/ai")'
    )
    assert bridge.navigate("settings/ai") is False
    assert bridge.show_and_navigate("/onboarding/setup") is True
    bridge.detach()
    assert bridge.navigate("/settings/ai") is False


def test_desktop_api_exposes_one_time_shell_code_only_when_shell_attached(caplog):
    from types import SimpleNamespace

    from app.desktop.bridge import DesktopApi, DesktopBridge

    class _StubKit:
        def __init__(self, *, attached: bool) -> None:
            self.shell_attached = attached
            self.issued = 0

        def issue_shell_code(self) -> str:
            self.issued += 1
            return f"one-time-code-{self.issued}"

    def _application(*, attached: bool):
        return SimpleNamespace(state=SimpleNamespace(auth=_StubKit(attached=attached)))

    attached = DesktopApi(DesktopBridge(), application=_application(attached=True))
    server = DesktopApi(DesktopBridge(), application=_application(attached=False))
    with caplog.at_level("DEBUG"):
        first = attached.shell_code()
        second = attached.shell_code()
    assert first == "one-time-code-1"
    assert second == "one-time-code-2"
    assert first != second
    assert server.shell_code() is None
    assert first not in caplog.text
    assert second not in caplog.text


# ---------------------------------------------------------- tray actions (API)


class _FocusBridge:
    def show_and_focus(self):
        return None


def _tray_actions(conn):
    from app.desktop.tray import TrayActions

    # The tray simulates a second session, but under the rollback-based
    # clean_db it must share the test's transaction to see its data.
    factory = async_sessionmaker(
        bind=conn,
        class_=AsyncSession,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    return TrayActions(factory, _FocusBridge())


async def _first_admin_id(conn):
    from app.models.user_model import User

    async with _test_session(conn) as db:
        rows = await db.execute(select(User.id).where(User.is_admin.is_(True)))
        return rows.scalars().first()


async def test_tray_configure_ai_opens_the_ai_settings_route(clean_db):
    """Plan 118.2: the tray entry lands on Settings → AI."""
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from app.desktop.tray import TrayActions

    class _NavBridge:
        def __init__(self):
            self.paths: list[str] = []

        def show_and_focus(self):
            return None

        def show_and_navigate(self, path):
            self.paths.append(path)
            return True

    bridge = _NavBridge()
    factory = async_sessionmaker(
        bind=clean_db,
        class_=AsyncSession,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    await TrayActions(factory, bridge).configure_ai()
    assert bridge.paths == ["/settings/ai"]


async def test_tray_actions_use_admin_inbox(db, clean_db, client, auth_headers, kinds):
    """First registered user is admin ⇒ the tray reads their inbox."""
    from app.services.notification_service import NotificationService

    other_id = await _make_user(db, "other@example.com")
    await NotificationService(db).emit("fit_threshold", [other_id], title="other")
    admin_id = await _first_admin_id(clean_db)
    await NotificationService(db).emit("fit_threshold", [admin_id], title="yours")
    await db.commit()

    actions = _tray_actions(clean_db)
    items, unread = await actions.notifications(limit=5)
    assert [item["title"] for item in items] == ["yours"]
    assert unread == 1

    marked = await actions.mark_all_read()
    assert marked == 1
    _items, unread = await actions.notifications(limit=5)
    assert unread == 0


async def test_tray_sync_now_and_saved_search(db, clean_db, client, auth_headers, kinds):
    """Sync-now + run/toggle hit the same scheduler service the API uses."""
    from app.services.scheduler.runner import SchedulerService

    await SchedulerService(db).ensure_system_schedules()

    recorded = await client.post(
        "/api/v1/me/searches",
        json={"scope": "postings", "query": "qa", "filters": {}, "result_count": 0},
        headers=auth_headers,
    )
    search_id = recorded.json()["id"]
    scheduled = await client.put(
        f"/api/v1/me/searches/{search_id}/schedule",
        json={"trigger": {"type": "interval", "params": {"every_minutes": 60}}},
        headers=auth_headers,
    )
    assert scheduled.status_code == 200

    actions = _tray_actions(clean_db)
    searches = await actions.saved_searches()
    assert len(searches) == 1
    assert searches[0]["label"] == "qa"
    assert searches[0]["enabled"] is True

    await actions.toggle_saved_search(searches[0]["schedule_id"], False)
    searches = await actions.saved_searches()
    assert searches[0]["enabled"] is False

    await actions.run_saved_search(searches[0]["schedule_id"])

    assert await actions.sync_now() >= 1


async def test_tray_status_counts(db, clean_db, client, auth_headers, kinds):
    from app.services.notification_service import NotificationService

    admin_id = await _first_admin_id(clean_db)
    await NotificationService(db).emit("fit_threshold", [admin_id], title="yours")
    await db.commit()

    status = _tray_actions(clean_db).tray_status()
    status = await status
    assert status.unread == 1
    assert status.sync_running is False


# ----------------------------------------------------- contract: same endpoints


async def test_tray_endpoints_contract(client, auth_headers):
    """The HTTP endpoints the tray relies on behave as the web UI expects."""
    listed = await client.get("/api/v1/notifications", headers=auth_headers)
    assert listed.status_code == 200
    assert listed.json() == {"items": [], "unread_count": 0}

    marked = await client.post("/api/v1/notifications/read", json={"ids": []}, headers=auth_headers)
    assert marked.status_code == 200 and marked.json() == {"marked": 0}

    prefs = await client.get("/api/v1/notifications/preferences", headers=auth_headers)
    assert prefs.status_code == 200

    schedules = await client.get("/api/v1/me/schedules", headers=auth_headers)
    assert schedules.status_code == 200
    assert any(s["kind"] == "user_checkin" for s in schedules.json())


# ----------------------------------------------------------------- queue drain


async def test_quit_drains_queue(db):
    """Graceful quit: queued jobs execute before the workers stop."""
    from app.models.background_job_model import BackgroundJob
    from app.services.job_worker import drain_queue, enqueue

    job = await enqueue(db, "no_such_type", {}, max_attempts=1)
    drained = await asyncio.wait_for(drain_queue(db), timeout=10)
    assert drained == 1
    await db.refresh(job)
    assert job.status == "failed"  # executed (unknown type fails terminally)
    rows = await db.execute(select(BackgroundJob).where(BackgroundJob.status == "queued"))
    assert rows.scalars().all() == []


async def test_drain_empty_queue_is_noop(db):
    from app.services.job_worker import drain_queue

    assert await asyncio.wait_for(drain_queue(db), timeout=5) == 0


# ------------------------------------------------------------ fallback + args


async def test_os_fallback_without_notify_send_is_noop(monkeypatch):
    import app.desktop.notifier as notifier

    monkeypatch.setattr(notifier.shutil, "which", lambda name: None)
    notifier._os_fallback("title", "body")  # must not raise


def test_main_app_tray_flag(monkeypatch):
    import app.backups as backups
    import app.local as local_mod
    import app.shell as shell_mod
    import careerassistant.__main__ as entry

    called: dict = {}

    monkeypatch.setattr(local_mod, "default_data_dir", Path)
    monkeypatch.setattr(local_mod, "bootstrap_environment", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(local_mod, "run_migrations", lambda: None)
    monkeypatch.setattr(local_mod, "seed_reference_data", lambda: None)
    monkeypatch.setattr("app.storage.datastore_guard.guard_datastore", lambda *_: None)
    monkeypatch.setattr(backups, "backup_if_due", lambda *_: None)

    def fake_run(*, tray_only=False):
        called["tray_only"] = tray_only

    monkeypatch.setattr(shell_mod, "run", fake_run)
    try:
        assert entry.main(["app", "--tray"]) == 0
        assert called["tray_only"] is True

        called.clear()
        assert entry.main(["app"]) == 0
        assert called["tray_only"] is False
        assert os.environ.get("CAREER_DESKTOP_MODE") == "1"
    finally:
        os.environ.pop("CAREER_DESKTOP_MODE", None)


def test_main_rejects_unknown_mode():
    import careerassistant.__main__ as entry

    assert entry.main(["bogus"]) == 2
