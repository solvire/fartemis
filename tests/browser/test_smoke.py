"""First-class browser tests: drive the landing UI like an operator does.

These run against the live Django server with headless Chromium and assert
what an operator sees and clicks, not the view layer underneath. See
docs/browser-testing.md for the standard.
"""

from __future__ import annotations

try:
    from playwright.sync_api import expect
except ImportError:  # playwright is optional; the browser_page fixture skips
    expect = None


def test_home_page_renders_the_hero(ui_server, browser_page):
    page = browser_page
    page.goto(f"{ui_server.base_url}/")
    expect(page.locator("h1.hero-title")).to_be_visible()
    assert page.errors == []


def test_contact_page_renders(ui_server, browser_page):
    page = browser_page
    page.goto(f"{ui_server.base_url}/users/contact/")
    expect(
        page.get_by_role("heading", name="Let's Build Together"),
    ).to_be_visible()
    assert page.errors == []
