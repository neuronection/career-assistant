"""Plan 253: persona media upload/crop/remove/fallback and editor polish.

Runs against the real server and built SPA. The media GET assertion is the
browser-path regression for the profile-binding exemption: an <img> tag sends
the session cookie but cannot attach X-Profile-Id.
"""

import json
import re

from PIL import Image

from conftest import API, BASE_URL, api_headers


def _cleanup_test_personas(page) -> None:
    listed = page.request.get(f"{API}/personas", headers=api_headers())
    if not listed.ok:
        return
    for row in listed.json():
        if row.get("scope") == "user" and str(row.get("name", "")).startswith("E2E media"):
            page.request.delete(f"{API}/personas/{row['id']}", headers=api_headers())


def _upload_via_avatar_picker(page, path) -> None:
    input_locator = page.locator('[data-as="persona-avatar-picker"] input[type="file"]')
    input_locator.set_input_files(str(path))
    dialog = page.get_by_role("dialog", name="Crop image")
    dialog.wait_for(state="visible", timeout=10_000)
    dialog.get_by_role("button", name="Use image").click()


def test_persona_media_upload_crop_remove_fallback_and_editor_polish(page, tmp_path) -> None:
    _cleanup_test_personas(page)
    image_path = tmp_path / "avatar.png"
    Image.new("RGB", (64, 64), (40, 120, 200)).save(image_path)
    second_path = tmp_path / "avatar-2.png"
    Image.new("RGB", (64, 64), (200, 80, 40)).save(second_path)

    media_gets: list[tuple[int, dict]] = []

    def _record_response(response) -> None:
        if "/api/v1/personas/media/" in response.url and response.request.method == "GET":
            media_gets.append((response.status, dict(response.request.headers)))

    page.on("response", _record_response)

    try:
        page.goto(f"{BASE_URL}/settings/personas/new")
        page.wait_for_selector('[data-testid="persona-editor"]')
        page.get_by_role("textbox", name="Name", exact=True).fill("E2E media upload")
        page.get_by_role("textbox", name="Description", exact=True).fill(
            "Upload, crop, remove and fallback."
        )

        # Asset upload → crop dialog → saved server asset; browser <img> GET
        # must succeed with cookie auth and no X-Profile-Id header.
        _upload_via_avatar_picker(page, image_path)
        preview_img = page.locator('[data-as="persona-avatar-preview"] img')
        preview_img.wait_for(state="visible", timeout=15_000)
        src = preview_img.get_attribute("src") or ""
        assert "/api/v1/personas/media/" in src, src
        page.wait_for_function(
            "el => el.complete && el.naturalWidth > 0",
            arg=preview_img.element_handle(),
            timeout=15_000,
        )
        assert any(status == 200 for status, _ in media_gets), media_gets
        assert all("x-profile-id" not in headers for _, headers in media_gets)

        # Editor polish: stable section anchors and preview persona-pack JSON.
        page.wait_for_selector("#identity")
        page.wait_for_selector("#instructions")
        page.wait_for_selector("#locales")
        page.get_by_role("button", name="Show", exact=True).click()
        preview = page.get_by_test_id("persona-json-preview")
        pack = json.loads(preview.inner_text())
        assert pack["schema_version"] == 1
        assert pack["kind"] == "persona-pack"
        assert pack["persona"]["name"] == "E2E media upload"
        assert pack["persona"]["key"] == "e2e-media-upload"
        assert pack["persona"]["avatar"]["asset_id"] in src
        assert pack["version"]["template_engine"] == "restricted"
        assert re.fullmatch(r"[0-9a-f]{64}", pack["version"]["content_hash"])
        page.get_by_role("button", name="Hide", exact=True).click()

        # Save & Create persists the asset reference; the detail URL is
        # shareable and history deep-links open the section.
        page.get_by_role("button", name="Save & Create").click()
        page.wait_for_url(re.compile(r"/settings/personas/[0-9a-f-]{36}$"), timeout=15_000)
        persona_url = page.url

        page.goto(f"{persona_url}#history")
        page.wait_for_selector('[data-testid="persona-editor"]')
        page.wait_for_selector("#history")
        page.get_by_test_id("settings-section-history-toggle").wait_for(
            state="visible", timeout=15_000
        )
        assert (
            page.get_by_test_id("settings-section-history-toggle").get_attribute("aria-expanded")
            == "true"
        )

        # Remove the saved avatar and save: the original media URL becomes
        # unreferenced and the picker falls back to initials/icon.
        page.get_by_role("button", name="Remove", exact=True).click()
        page.get_by_role("button", name="Save", exact=True).click()
        page.wait_for_timeout(500)
        assert page.locator('[data-as="persona-avatar-preview"] img').count() == 0

        # Rollback kill-switch (503 media_upload_disabled) falls back to the
        # client data_url encode path transparently.
        def _disable_upload(route) -> None:
            if route.request.method == "POST":
                route.fulfill(
                    status=503,
                    content_type="application/json",
                    body=json.dumps(
                        {
                            "detail": {
                                "code": "media_upload_disabled",
                                "message": "Persona media upload is disabled",
                            }
                        }
                    ),
                )
            else:
                route.continue_()

        page.route("**/api/v1/personas/media*", _disable_upload)
        try:
            _upload_via_avatar_picker(page, second_path)
            fallback_img = page.locator('[data-as="persona-avatar-preview"] img')
            fallback_img.wait_for(state="visible", timeout=15_000)
            fallback_src = fallback_img.get_attribute("src") or ""
            assert fallback_src.startswith("data:image/"), fallback_src
        finally:
            page.unroute("**/api/v1/personas/media*", _disable_upload)
    finally:
        _cleanup_test_personas(page)
