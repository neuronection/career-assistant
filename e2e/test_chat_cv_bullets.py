"""The chat rewrites an attached CV's bullets — read-grounded
read_cv_items → cv_set_bullets card → approve → the CV carries the
achievements override in the canonical `[{"text": ...}]` shape.

Bullets are CV-local: the approval writes `working_content.overrides` and
never a synth pin (one pin slot per item is for starred variants)."""

import json
import re

from conftest import API, BASE_URL, api_headers, open_chat_dock


def _make_experience_with_bullet(page) -> None:
    created = page.request.post(
        f"{API}/me/experience",
        data=json.dumps(
            {
                "title": "Bullet Intern",
                "kind": "internship",
                "org_name": "Acme",
                "start": "2025-06-01",
                "open_ended": True,
                "achievements": [{"text": "Original profile bullet"}],
            }
        ),
        headers=api_headers({"Content-Type": "application/json"}),
    )
    assert created.ok, created.text()


def _make_cv(page, title: str) -> str:
    created = page.request.post(
        f"{API}/cv",
        data=json.dumps({"title": title}),
        headers=api_headers({"Content-Type": "application/json"}),
    )
    assert created.ok, created.text()
    return created.json()["id"]


def test_chat_rewrites_attached_cv_bullets(page) -> None:
    _make_experience_with_bullet(page)
    cv_id = _make_cv(page, "E2E Bullets CV")

    page.goto(f"{BASE_URL}/cv/{cv_id}")
    page.get_by_test_id("cv-ask-ai").click()
    dock = open_chat_dock(page)
    composer = page.get_by_role("textbox", name="Message")
    composer.wait_for(state="visible", timeout=20_000)

    attached = dock.locator(f'[data-testid="chat-attachment-{cv_id}"]')
    if attached.count() == 0:
        try:
            dock.get_by_test_id("chat-attach-cv").click(timeout=5_000)
        except Exception:
            pass
    attached.wait_for(state="visible", timeout=10_000)

    composer.fill("update the bullets on this cv")
    composer.press("Enter")

    # The composer remount race can swallow the first Enter (documented
    # in test_chat_cv_reference) — recover the way a user would.
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

    user_bubble = page.get_by_text("update the bullets on this cv")
    for _ in range(3):
        try:
            user_bubble.first.wait_for(state="visible", timeout=5_000)
            break
        except PlaywrightTimeoutError:
            if user_bubble.count() == 0:
                composer.fill("update the bullets on this cv")
                composer.press("Enter")
    else:
        if user_bubble.count() == 0:
            composer.fill("update the bullets on this cv")
            composer.press("Enter")
        user_bubble.first.wait_for(state="visible", timeout=5_000)

    cards = page.get_by_test_id("hitl-cards")
    cards.wait_for(state="visible", timeout=60_000)
    card = page.locator(
        '[data-as="hitl-proposal-card"]', has_text=re.compile("Bullets of")
    )
    card.wait_for(state="visible", timeout=20_000)

    cards.get_by_role("button", name="Approve").click()
    page.get_by_text("Approved", exact=True).first.wait_for(state="visible", timeout=20_000)

    fetched = page.request.get(f"{API}/cv/{cv_id}", headers=api_headers())
    assert fetched.ok, fetched.text()
    body = fetched.json()
    # Bullets are CV-local (plan 229 S0.3): the approval lands as an
    # achievements override keyed `experience:{item_id}`, and the item
    # carries no synth pin.
    overrides = (body.get("working_content") or {}).get("overrides") or {}
    keys = [key for key in overrides if key.startswith("experience:")]
    assert keys, "the approved bullet list landed on the CV as an override"
    achievements = overrides[keys[0]].get("achievements")
    assert achievements == [{"text": "tailored for this CV"}], (
        "the echoed heading lead is stripped at card creation"
    )
    pins = (body.get("context") or {}).get("synth_pins") or {}
    assert not [key for key in pins if key.startswith("experience:")], (
        "bullets are CV-local, never a pinned variant"
    )
