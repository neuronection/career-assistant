"""MCP v2: token lifecycle, client setup, read-only scope and
proposal-backed writes.

The MCP protocol calls use a cookie-less Playwright API request context so
machine routes authenticate only by bearer token (never the browser session
cookie). Browser actions and admin REST calls stay cookie-authenticated.
"""

import json
import uuid

import pytest
from conftest import API, BASE_URL, allow_step_up, api_headers


@pytest.fixture
def mcp_api_request(playwright):
    """Cookie-less API request context for machine-route MCP calls."""
    request = playwright.request.new_context()
    try:
        yield request
    finally:
        request.dispose()


def _json(response) -> dict:
    for line in response.text().splitlines():
        if line.startswith("data:"):
            return json.loads(line[5:].strip())
    return response.json() if response.text().strip() else {}


def _mcp(
    request_context,
    token: str,
    method: str,
    params: dict | None = None,
    *,
    session: str | None = None,
):
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    if session:
        headers["mcp-session-id"] = session
    response = request_context.post(
        f"{BASE_URL}/api/v1/mcp-server",
        data=json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
        ),
        headers=headers,
    )
    return response


def _connect(request_context, token: str) -> tuple[str, list[str]]:
    init = _mcp(
        request_context,
        token,
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "e2e", "version": "0"},
        },
    )
    assert init.status == 200, init.text()
    session = init.headers.get("mcp-session-id")
    assert session
    listing = _mcp(request_context, token, "tools/list", session=session)
    assert listing.status == 200, listing.text()
    tools = [entry["name"] for entry in _json(listing)["result"]["tools"]]
    return session, tools


def _reset_tokens(page) -> None:
    rows = page.request.get(f"{API}/ai/mcp/tokens", headers=api_headers()).json()
    for row in rows:
        if row["active"]:
            page.request.delete(
                f"{API}/ai/mcp/tokens/{row['id']}", headers=api_headers()
            )


def test_mcp_token_lifecycle_scope_and_proposal_write(page, mcp_api_request) -> None:
    allow_step_up(page, "tool_connector")
    status = page.request.get(f"{API}/ai/mcp/status", headers=api_headers())
    if status.status == 403:
        pytest.skip("e2e user is not an admin")
    assert status.ok, status.text()
    _reset_tokens(page)

    # Connected clients page renders the canonical endpoint + local snippet.
    page.goto(f"{BASE_URL}/settings/tools/connected-clients")
    page.wait_for_selector('[data-testid="connected-clients-page"]')
    endpoint = page.get_by_test_id("connected-endpoint").inner_text()
    assert endpoint.endswith("/api/v1/mcp-server")
    snippet_text = page.get_by_test_id("connected-setup-snippet").text_content() or ""
    assert "mcp-remote" in snippet_text
    assert endpoint in snippet_text

    # Create a read client through the UI; the token is shown once.
    page.get_by_test_id("connected-connect-button").click()
    page.get_by_test_id("connected-connect-dialog").wait_for(state="visible", timeout=20_000)
    page.get_by_test_id("connected-client-label").fill("E2E laptop")
    page.get_by_test_id("connected-create-token").click()
    page.get_by_test_id("connected-minted-secret").wait_for(state="visible", timeout=20_000)
    read_secret = (
        page.get_by_test_id("connected-minted-secret")
        .locator("code")
        .first.inner_text()
        .strip()
    )
    assert read_secret and "YOUR_MCP_TOKEN" not in read_secret
    page.get_by_test_id("connected-connect-done").click()

    # Read-only token sees safe read tools; write/proposal/inference tools are absent.
    _session, tools = _connect(mcp_api_request, read_secret)
    assert "my_applications" in tools
    for excluded in (
        "application_transition",
        "profile_update",
        "run_autopilot",
        "my_notifications",
    ):
        assert excluded not in tools

    # Rotation invalidates the predecessor immediately (no-BC).
    tokens = page.request.get(f"{API}/ai/mcp/tokens", headers=api_headers()).json()
    read_row = next(row for row in tokens if row["label"] == "E2E laptop")
    rotated = page.request.post(
        f"{API}/ai/mcp/tokens/{read_row['id']}/rotate", headers=api_headers()
    )
    assert rotated.ok, rotated.text()
    new_secret = rotated.json()["token"]
    assert new_secret and new_secret != read_secret
    stale = _mcp(
        mcp_api_request,
        read_secret,
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "e2e", "version": "0"},
        },
    )
    assert stale.status == 401, "the rotated-out token must die"

    # Admin write switch + a legacy write-scope token exposes proposal-only profile_update.
    enabled = page.request.put(
        f"{API}/ai/mcp/settings",
        data=json.dumps({"write_enabled": True}),
        headers=api_headers({"Content-Type": "application/json"}),
    )
    assert enabled.ok, enabled.text()
    assert "profile_update" in enabled.json()["write_tools"]
    for excluded in (
        "application_transition",
        "cv_ops",
        "run_autopilot",
        "my_notifications",
    ):
        assert excluded not in enabled.json()["write_tools"]

    minted = page.request.post(
        f"{API}/ai/mcp/tokens",
        data=json.dumps({"label": "E2E writer", "scopes": ["read", "write"]}),
        headers=api_headers({"Content-Type": "application/json"}),
    )
    assert minted.status == 201, minted.text()
    write_secret = minted.json()["token"]
    session, tools = _connect(mcp_api_request, write_secret)
    assert "profile_update" in tools
    for excluded in (
        "application_transition",
        "cv_ops",
        "run_autopilot",
        "my_notifications",
    ):
        assert excluded not in tools

    # profile_update is proposal-only: it emits a Class-B card and writes nothing.
    skills_before = page.request.get(f"{API}/me/skills", headers=api_headers()).json()
    call = _mcp(
        mcp_api_request,
        write_secret,
        "tools/call",
        {
            "name": "profile_update",
            "arguments": {
                "kind": "user_skill",
                "action": "create",
                "payload": {"skill_key": "programming", "level": 4},
            },
        },
        session=session,
    )
    assert call.status == 200, call.text()
    payload = json.loads(_json(call)["result"]["content"][0]["text"])
    assert payload["status"] == "awaiting_approval"
    proposal_id = payload["proposal_id"]
    assert uuid.UUID(proposal_id)
    assert "Nothing was written" in payload["detail"]
    skills_after_pending = page.request.get(
        f"{API}/me/skills", headers=api_headers()
    ).json()
    assert skills_after_pending == skills_before, "the proposal never mutates directly"
    pending = page.request.get(
        f"{API}/me/profile-proposals?status=pending", headers=api_headers()
    ).json()
    assert any(row["id"] == proposal_id for row in pending["proposals"])

    # The card renders with its MCP origin and resolves through the service.
    page.reload()
    page.wait_for_selector('[data-testid="connected-clients-page"]')
    page.wait_for_selector('[data-testid="mcp-server-section"]')
    card = page.get_by_test_id(f"mcp-proposal-{proposal_id}")
    card.wait_for(state="visible", timeout=20_000)
    assert "E2E writer" in card.inner_text()
    page.get_by_test_id(f"mcp-approve-{proposal_id}").click()
    page.wait_for_selector(
        f'[data-testid="mcp-proposal-{proposal_id}"]', state="detached"
    )
    approved = page.request.get(
        f"{API}/me/profile-proposals?status=approved", headers=api_headers()
    ).json()
    approved_by_id = {row["id"]: row for row in approved["proposals"]}
    assert proposal_id in approved_by_id
    assert approved_by_id[proposal_id]["status"] == "approved"
    pending_after = page.request.get(
        f"{API}/me/profile-proposals?status=pending", headers=api_headers()
    ).json()
    assert all(row["id"] != proposal_id for row in pending_after["proposals"])

    # Revoke both tokens: subsequent MCP calls are rejected.
    rows = page.request.get(f"{API}/ai/mcp/tokens", headers=api_headers()).json()
    for row in rows:
        if row["active"]:
            assert (
                page.request.delete(
                    f"{API}/ai/mcp/tokens/{row['id']}", headers=api_headers()
                ).status
                == 204
            )
    dead = _mcp(
        mcp_api_request,
        write_secret,
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "e2e", "version": "0"},
        },
    )
    assert dead.status == 401

    # Audit rows exist for the proposal call.
    audit = page.request.get(f"{API}/ai/mcp/audit", headers=api_headers()).json()
    assert any(
        row["tool"] == "profile_update" and row["label"] == "E2E writer"
        for row in audit
    )
