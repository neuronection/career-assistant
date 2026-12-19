"""Admin-surface contract checks for Career's AI task assignment resource."""

from tests.conftest import register_user


async def test_ai_task_scope(client, db, auth_headers) -> None:
    """`ai.tasks`: user scope lists/accepts only user-overridable tasks,
    system scope (admin) configures every assignable task."""
    member_headers = await register_user(client, "admin-surface-member@example.com")

    member_tasks = await client.get("/api/v1/ai/tasks", headers=member_headers)
    assert member_tasks.status_code == 200, member_tasks.text
    member_values = {task["value"] for task in member_tasks.json()}
    assert "chat" in member_values
    assert "posting_map" not in member_values
    assert "embed" not in member_values
    assert "embeddings" not in member_values

    admin_system = await client.get(
        "/api/v1/ai/tasks", params={"scope": "system"}, headers=auth_headers
    )
    assert admin_system.status_code == 200, admin_system.text
    system_rows = admin_system.json()
    system_values = {task["value"] for task in system_rows}
    assert "posting_map" in system_values
    assert "embeddings" in system_values
    assert all(task["scope_policy"] in {"system_only", "user_overridable"} for task in system_rows)

    personal_write = await client.put(
        "/api/v1/ai/assignments/posting_map",
        json={"scope": "user", "model_id": None},
        headers=member_headers,
    )
    assert personal_write.status_code == 400, personal_write.text

    provider = await client.post(
        "/api/v1/ai/providers",
        json={"name": "Admin Surface", "provider_type": "mock", "scope": "system"},
        headers=auth_headers,
    )
    assert provider.status_code == 201, provider.text
    model = await client.post(
        f"/api/v1/ai/providers/{provider.json()['id']}/models",
        json={"name": "Text", "model_name": "admin-surface-text"},
        headers=auth_headers,
    )
    assert model.status_code == 201, model.text
    system_write = await client.put(
        "/api/v1/ai/assignments/posting_map",
        json={"scope": "system", "model_id": model.json()["id"]},
        headers=auth_headers,
    )
    assert system_write.status_code == 200, system_write.text
