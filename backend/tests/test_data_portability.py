"""Data portability: export zip, account deletion, download, desktop backups."""

import io
import json
import shutil
import sqlite3
import zipfile

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.user_model import Profile, User
from tests.conftest import session_headers


async def _register(client: AsyncClient, email: str) -> dict:
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "supersecret1", "full_name": "T"},
    )
    assert response.status_code == 201, response.text
    return session_headers(response)


async def test_export_job_produces_downloadable_zip(client, db, auth_headers):
    session = (
        await client.post("/api/v1/chat/sessions", json={"title": "s1"}, headers=auth_headers)
    ).json()
    sent = await client.post(
        f"/api/v1/chat/sessions/{session['id']}/messages",
        json={"content": "hello"},
        headers=auth_headers,
    )
    assert sent.status_code == 200, sent.text

    response = await client.post("/api/v1/me/export", headers=auth_headers)
    assert response.status_code == 202
    job_id = response.json()["job_id"]

    from app.services.job_worker import JobWorker

    worker = JobWorker(db)
    while await worker.run_once():
        pass

    detail = await client.get(f"/api/v1/background-jobs/{job_id}", headers=auth_headers)
    body = detail.json()
    assert body["status"] == "succeeded", body.get("error")
    assert body["result"]["size_bytes"] > 0

    download = await client.get(f"/api/v1/background-jobs/{job_id}/download", headers=auth_headers)
    assert download.status_code == 200
    assert "application/zip" in download.headers["content-type"]
    assert "attachment" in download.headers["content-disposition"]

    bundle = zipfile.ZipFile(io.BytesIO(download.content))
    names = bundle.namelist()
    for expected in (
        "manifest.json",
        "profile.json",
        "match_insights.json",
        "chat_sessions.json",
        "documents.json",
    ):
        assert expected in names
    manifest = __import__("json").loads(bundle.read("manifest.json"))
    assert manifest["schema_version"] == 1
    sessions = __import__("json").loads(bundle.read("chat_sessions.json"))
    assert sessions[0]["title"] in ("s1", "Mock generated title")
    assert sessions[0]["messages"]


async def test_export_download_is_private(client, db, auth_headers):
    other = await _register(client, "exporter2@example.com")
    response = await client.post("/api/v1/me/export", headers=other)
    job_id = response.json()["job_id"]

    from app.services.job_worker import JobWorker

    worker = JobWorker(db)
    while await worker.run_once():
        pass

    stolen = await client.get(f"/api/v1/background-jobs/{job_id}/download", headers=auth_headers)
    assert stolen.status_code == 404


async def test_delete_account_cascades_and_requires_password(client, db):
    # The kit (v0.8.0, 86d.1 pin) refuses the last admin's self-deletion;
    # register a separate admin so "deleteme" is a regular user.
    await _register(client, "dp-delete-admin@example.com")
    headers = await _register(client, "deleteme@example.com")
    user = (
        (await db.execute(select(User).where(User.email == "deleteme@example.com")))
        .scalars()
        .first()
    )
    user_id = user.id

    wrong = await client.request(
        "DELETE", "/api/v1/me", json={"password": "not-it"}, headers=headers
    )
    assert wrong.status_code == 403

    ok = await client.request(
        "DELETE", "/api/v1/me", json={"password": "supersecret1"}, headers=headers
    )
    assert ok.status_code == 204

    db.expire_all()
    assert (await db.get(User, user_id)) is None
    assert (
        await db.execute(select(Profile).where(Profile.user_id == user_id))
    ).scalars().first() is None
    me_again = await client.get("/api/v1/auth/me", headers=headers)
    assert me_again.status_code == 401


async def test_last_admin_self_delete_is_refused(client, db):
    """§12 `DELETE /api/v1/me` is password-confirmed cascade delete, but
    the instance never loses its last admin: the kit refuses the sole
    admin's self-deletion (v0.8.0, 86d.1 pin). The row survives."""
    admin = await _register(client, "dp-admin@example.com")
    await _register(client, "second@example.com")
    me = (await client.get("/api/v1/auth/me", headers=admin)).json()
    assert me["is_admin"] is True

    refused = await client.request(
        "DELETE", "/api/v1/me", json={"password": "supersecret1"}, headers=admin
    )
    assert refused.status_code == 403
    assert (await client.get("/api/v1/auth/me", headers=admin)).status_code == 200


async def test_sole_admin_cannot_delete_account(client):
    headers = await _register(client, "lonely@example.com")
    refused = await client.request(
        "DELETE", "/api/v1/me", json={"password": "supersecret1"}, headers=headers
    )
    assert refused.status_code == 403
    assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 200


def test_desktop_backup_roundtrip(tmp_path, monkeypatch):
    from nx_auth import KeyRing

    from app import backups
    from app.core.config import settings
    from app.local import run_migrations

    data_dir = tmp_path / "data"
    config_dir = tmp_path / "config"
    data_dir.mkdir()
    config_dir.mkdir()
    db_path = data_dir / "app.db"
    import sqlite3

    monkeypatch.setattr(settings, "database_url", f"sqlite+aiosqlite:///{db_path}")
    monkeypatch.setattr(settings, "config_dir", config_dir, raising=False)
    # A real datastore is stamped by this release's chain; an unstamped file
    # is a previous-line datastore and a restore refuses it by design.
    run_migrations()

    connection = sqlite3.connect(db_path)
    connection.execute("CREATE TABLE t (x TEXT)")
    connection.execute("INSERT INTO t VALUES ('hello')")
    connection.commit()
    connection.close()
    (data_dir / "uploads").mkdir()
    (data_dir / "uploads" / "doc.txt").write_text("document")
    ring = KeyRing.generate()
    ring.save_to_file(config_dir / "auth_keys.json")
    (data_dir / "secret.key").write_text("s3cret")

    archive = backups.create_backup(data_dir, config_dir=config_dir)
    assert archive.is_file()
    assert backups.prune_backups(data_dir) == 0
    with zipfile.ZipFile(archive) as bundle:
        manifest = __import__("json").loads(bundle.read("manifest.json"))
    from app.local import head_revision

    assert manifest["schema"] == head_revision()

    connection = sqlite3.connect(db_path)
    connection.execute("DROP TABLE t")
    connection.commit()
    connection.close()
    (config_dir / "auth_keys.json").unlink()
    (data_dir / "secret.key").unlink()

    summary = backups.restore_backup(data_dir, archive, config_dir=config_dir)
    assert summary["db"] is True and summary["secret"] is True
    assert (data_dir / "mcp_restore_marker").is_file()
    # The key family rides every backup — without it a restore can
    # decrypt nothing and every session invalidates (identity-auth §8).
    assert summary["keys"] is True
    assert not (data_dir / "auth_keys.json").exists()
    assert KeyRing.from_file(config_dir / "auth_keys.json") == ring
    connection = sqlite3.connect(db_path)
    rows = connection.execute("SELECT x FROM t").fetchall()
    connection.close()
    assert rows == [("hello",)]


def test_restore_migrates_the_restored_db(tmp_path, monkeypatch):
    """F12 — restore is a declared ops action that migrates (D6 exception):
    the swapped-in database is brought to head before the instance serves
    it again (study's restore semantics)."""
    from app import backups
    from app.core.config import settings

    data_dir = tmp_path
    db_path = data_dir / "app.db"
    # An "older release" database: valid SQLite, schema never migrated.
    old_db = data_dir / "old-release.db"
    sqlite3.connect(old_db).close()
    archive = data_dir / "backup-old.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("app.db", old_db.read_bytes())
    monkeypatch.setattr(settings, "database_url", f"sqlite+aiosqlite:///{db_path}")

    summary = backups.restore_backup(data_dir, archive)
    assert summary["db"] is True

    connection = sqlite3.connect(db_path)
    try:
        version = connection.execute("SELECT version_num FROM alembic_version").fetchone()
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
    finally:
        connection.close()
    assert version is not None, "restore must migrate the restored DB (F12)"
    assert User.__tablename__ in tables


def test_backup_prune_keeps_daily_and_weekly(tmp_path, monkeypatch):
    from datetime import datetime, timedelta

    from app import backups

    stamps = [datetime(2026, 8, 1) + timedelta(hours=6 * i) for i in range(60)]
    for _index, stamp in enumerate(stamps):
        path = backups.backups_dir(tmp_path) / (f"backup-{stamp.strftime('%Y%m%d-%H%M%S')}.zip")
        path.write_bytes(b"")
    assert len(backups.list_backups(tmp_path)) == 60

    removed = backups.prune_backups(tmp_path)
    remaining = backups.list_backups(tmp_path)
    assert removed > 0
    assert len(remaining) <= backups.KEEP_DAILY + backups.KEEP_WEEKLY
    assert remaining[-1] == max(remaining, key=lambda p: p.name)


def test_restore_refuses_a_previous_release_archive(tmp_path, monkeypatch):
    """A backup from the pre-baseline schema line is refused before the swap."""
    from app import backups
    from app.core.config import settings

    data_dir = tmp_path
    db_path = data_dir / "app.db"
    connection = sqlite3.connect(db_path)
    connection.execute("CREATE TABLE live (x TEXT)")
    connection.execute("INSERT INTO live VALUES ('current')")
    connection.commit()
    connection.close()
    monkeypatch.setattr(settings, "database_url", f"sqlite+aiosqlite:///{db_path}")

    old_db = data_dir / "old-release.db"
    connection = sqlite3.connect(old_db)
    connection.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)")
    connection.execute("INSERT INTO alembic_version VALUES ('0100_previous_line')")
    connection.execute("CREATE TABLE previous (x TEXT)")
    connection.commit()
    connection.close()
    archive = data_dir / "backup-previous.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("app.db", old_db.read_bytes())
        bundle.writestr(
            "manifest.json",
            '{"app_version": "0.16.0", "schema": "0100_previous_line"}',
        )

    with pytest.raises(RuntimeError, match="cannot be restored"):
        backups.restore_backup(data_dir, archive)

    connection = sqlite3.connect(db_path)
    try:
        rows = connection.execute("SELECT x FROM live").fetchall()
    finally:
        connection.close()
    assert rows == [("current",)]


def test_restore_refuses_an_undeclared_previous_schema(tmp_path, monkeypatch):
    """Archives without a manifest schema are probed against the chain."""
    from app import backups
    from app.core.config import settings

    data_dir = tmp_path
    db_path = data_dir / "app.db"
    monkeypatch.setattr(settings, "database_url", f"sqlite+aiosqlite:///{db_path}")

    old_db = data_dir / "old-release.db"
    connection = sqlite3.connect(old_db)
    connection.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)")
    connection.execute("INSERT INTO alembic_version VALUES ('0052_retired')")
    connection.commit()
    connection.close()
    archive = data_dir / "backup-no-manifest.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("app.db", old_db.read_bytes())

    with pytest.raises(RuntimeError, match="cannot be restored"):
        backups.restore_backup(data_dir, archive)
    assert not db_path.exists()


def test_restore_rejects_corrupt_archive_and_leaves_live_db(tmp_path, monkeypatch):
    from app import backups
    from app.core.config import settings

    data_dir = tmp_path
    db_path = data_dir / "app.db"
    connection = sqlite3.connect(db_path)
    connection.execute("CREATE TABLE t (x TEXT)")
    connection.commit()
    connection.close()
    monkeypatch.setattr(settings, "database_url", f"sqlite+aiosqlite:///{db_path}")

    archive = data_dir / "backup-bad.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("app.db", b"this is not a database")
        bundle.writestr("uploads/doc.txt", "doc")

    with pytest.raises(RuntimeError, match="corrupt"):
        backups.restore_backup(data_dir, archive)
    assert not (data_dir / ".restore-staging").exists()

    connection = sqlite3.connect(db_path)
    tables = connection.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    connection.close()
    assert ("t",) in tables


def test_restore_failure_after_swap_keeps_live_db_and_keys(tmp_path, monkeypatch):
    from app import backups
    from app.core.config import settings
    from app.local import head_revision, run_migrations

    data_dir = tmp_path / "data"
    config_dir = tmp_path / "config"
    data_dir.mkdir()
    config_dir.mkdir()
    db_path = data_dir / "app.db"
    monkeypatch.setattr(settings, "database_url", f"sqlite+aiosqlite:///{db_path}")
    monkeypatch.setattr(settings, "config_dir", config_dir, raising=False)
    run_migrations()
    connection = sqlite3.connect(db_path)
    connection.execute("CREATE TABLE t (x TEXT)")
    connection.execute("INSERT INTO t VALUES ('live')")
    connection.commit()
    connection.close()
    old_key = b'{"session":"old","refresh":"old","data":"old"}'
    (config_dir / "auth_keys.json").write_bytes(old_key)
    (data_dir / "secret.key").write_text("old-secret")

    candidate = tmp_path / "candidate.db"
    shutil.copy2(db_path, candidate)
    connection = sqlite3.connect(candidate)
    connection.execute("UPDATE t SET x = 'restored'")
    connection.commit()
    connection.close()
    archive = tmp_path / "backup-restore.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.write(candidate, arcname="app.db")
        bundle.writestr("auth_keys.json", '{"session":"new","refresh":"new","data":"new"}')
        bundle.writestr("secret.key", "new-secret")
        bundle.writestr("manifest.json", json.dumps({"schema": head_revision()}))

    def fail_migrations() -> None:
        raise RuntimeError("migration failed")

    monkeypatch.setattr("app.local.run_migrations", fail_migrations)
    with pytest.raises(RuntimeError, match="migration failed"):
        backups.restore_backup(data_dir, archive, config_dir=config_dir)

    assert (config_dir / "auth_keys.json").read_bytes() == old_key
    assert (data_dir / "secret.key").read_text() == "old-secret"
    assert not (data_dir / "mcp_restore_marker").exists()
    connection = sqlite3.connect(db_path)
    rows = connection.execute("SELECT x FROM t").fetchall()
    connection.close()
    assert rows == [("live",)]
    assert not list((data_dir).glob("*.restore-old"))


def test_backup_prune_caps_weekly_buckets(tmp_path):
    from datetime import datetime, timedelta

    from app import backups

    start = datetime(2026, 1, 1)
    for index in range(90):
        stamp = start + timedelta(days=index)
        path = backups.backups_dir(tmp_path) / (f"backup-{stamp.strftime('%Y%m%d-%H%M%S')}.zip")
        path.write_bytes(b"")
    assert len(backups.list_backups(tmp_path)) == 90

    backups.prune_backups(tmp_path)
    remaining = backups.list_backups(tmp_path)
    weeks = {backups._backup_timestamp(path).isocalendar()[:2] for path in remaining}
    assert len(remaining) <= backups.KEEP_DAILY + backups.KEEP_WEEKLY
    assert len(weeks) <= backups.KEEP_WEEKLY
