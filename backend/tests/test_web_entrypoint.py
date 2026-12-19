"""Real `careerassistant web` entrypoint smoke (shell-less browser mode).

Proves a fresh local profile boots loginable without a pywebview bridge:
the web entrypoint defaults the desktop profile to `authenticated`, the
first user registers (becomes admin), logs in, reads `/auth/me` and rotates
the refresh cookie with the browser Origin.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
PASSWORD = "websupersecret1"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_health(base_url: str, process: subprocess.Popen[str]) -> None:
    deadline = time.monotonic() + 90.0
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        if process.poll() is not None:
            output = process.stdout.read() if process.stdout is not None else ""
            pytest.fail(f"careerassistant web exited early ({process.returncode}):\n{output}")
        try:
            with httpx.Client(base_url=base_url, trust_env=False, timeout=2.0) as probe:
                response = probe.get("/health")
                if response.status_code == 200:
                    return
        except Exception as error:
            last_error = error
        time.sleep(0.25)
    output = ""
    if process.poll() is not None and process.stdout is not None:
        output = process.stdout.read()
    pytest.fail(f"careerassistant web never became healthy: {last_error}\n{output}")


@pytest.mark.timeout(180)
async def test_web_entrypoint_fresh_profile_registers_logs_in_and_refreshes(tmp_path: Path):
    port = _free_port()
    (tmp_path / "env").write_text("", encoding="utf-8")
    env = os.environ.copy()
    for name in (
        "CAREER_AUTH_MODE",
        "CAREER_IDENTITY_MODE",
        "CAREER_SHELL",
        "CAREER_PUBLIC_URL",
        "CAREER_REQUIRE_SHELL_SECRET",
    ):
        env.pop(name, None)
    env.update(
        {
            "CAREER_APP_ENV": "test",
            "CAREER_DATA_DIR": str(tmp_path),
            "CAREER_CONFIG_DIR": str(tmp_path / "config"),
            "CAREER_DATABASE_URL": f"sqlite+aiosqlite:///{tmp_path / 'career-assistant.db'}",
            "CAREER_UPLOAD_DIR": str(tmp_path / "uploads"),
            "CAREER_ENV_FILE": str(tmp_path / "env"),
            "CAREER_API_PORT": str(port),
            "CAREER_SKIP_SEED": "1",
            "CAREER_SCHEDULER_ENABLED": "false",
            "CAREER_RATELIMIT_ENABLED": "false",
            "CAREER_JOBS_WORKERS": "0",
            "CAREER_MOCK_AI": "1",
            "BROWSER": "true",
        }
    )
    process = subprocess.Popen(
        [sys.executable, "-m", "careerassistant", "web"],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        _wait_health(base_url, process)
        with httpx.Client(base_url=base_url, trust_env=False, timeout=10.0) as client:
            config = client.get("/api/v1/instance/config")
            assert config.status_code == 200, config.text
            body = config.json()
            assert body["identity_mode"] == "desktop"
            assert body["auth_mode"] == "authenticated"
            assert body["registration_enabled"] is True

            registered = client.post(
                "/api/v1/auth/register",
                json={
                    "email": "web@example.com",
                    "password": PASSWORD,
                    "full_name": "Web User",
                },
            )
            assert registered.status_code == 201, registered.text
            assert registered.json()["is_admin"] is True
            me = client.get("/api/v1/auth/me")
            assert me.status_code == 200, me.text
            assert me.json()["email"] == "web@example.com"

        with httpx.Client(base_url=base_url, trust_env=False, timeout=10.0) as client:
            login = client.post(
                "/api/v1/auth/login",
                json={"email": "web@example.com", "password": PASSWORD},
            )
            assert login.status_code == 200, login.text
            me = client.get("/api/v1/auth/me")
            assert me.status_code == 200, me.text
            refreshed = client.post(
                "/api/v1/auth/refresh",
                headers={"Origin": base_url},
            )
            assert refreshed.status_code == 200, refreshed.text
            assert client.get("/api/v1/auth/me").status_code == 200
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
