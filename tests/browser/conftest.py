"""Browser test fixtures: a live Django server plus headless Chromium.

Browser tests are first-class: they drive the real UI the way an operator
does and assert what the operator sees. The server runs in a background
thread (pytest-django's ``live_server``) against the throwaway test
database; Chromium is driven by Playwright. When Playwright or Chromium is
missing the tests SKIP, so the plain suite stays green.

See docs/browser-testing.md for the standard.
"""

from __future__ import annotations

import pytest


@pytest.fixture
def ui_server(live_server, transactional_db):
    """The live Django server, with committed data visible to it.

    ``transactional_db`` commits for real so the server thread (a separate
    connection) sees rows the test created. ``live_server`` is session
    scoped; Playwright gets a fresh page per test from ``browser_page``.
    """

    class UiServer:
        def __init__(self, url: str):
            self.base_url = url

    return UiServer(live_server.url)


def _is_own_origin(location_url: str, origin: str) -> bool:
    """True when a console error came from our own origin (or inline code)."""
    if not location_url:
        return True
    return location_url.startswith(origin)


@pytest.fixture
def browser_page(ui_server):
    """One fresh Chromium page per test; our own errors fail the test."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright is not installed (env/bin/pip install playwright)")

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # noqa: BLE001 - launch fails for many reasons
            pytest.skip(f"chromium is not installed: {exc}")

        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        errors: list[str] = []
        origin = ui_server.base_url

        def _record_console(message) -> None:
            if message.type != "error":
                return
            location = message.location or {}
            if _is_own_origin(location.get("url", ""), origin):
                errors.append(message.text)

        page.on("console", _record_console)
        page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
        page.errors = errors
        page.set_default_timeout(30_000)
        try:
            yield page
        finally:
            browser.close()
