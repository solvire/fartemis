"""Landing-UI browser tests: home, contact, and the HTMX contact form.

Driven headless against the live Django server, asserting what an operator
sees. See docs/browser-testing.md for the standard.
"""

from __future__ import annotations

import uuid

try:
    from playwright.sync_api import expect
except ImportError:  # playwright is optional; the browser_page fixture skips
    expect = None


def test_home_page_shows_hero_and_contact_link(ui_server, browser_page):
    page = browser_page
    page.goto(f"{ui_server.base_url}/")
    expect(page.locator("h1.hero-title")).to_be_visible()
    expect(page.get_by_role("link", name="Contact", exact=True)).to_be_visible()
    assert page.errors == []


def test_home_page_shows_contact_form(ui_server, browser_page):
    page = browser_page
    page.goto(f"{ui_server.base_url}/")
    expect(page.locator("#contact-form-wrapper form")).to_be_visible()
    expect(
        page.get_by_role("button", name="Request Consultation"),
    ).to_be_visible()
    assert page.errors == []


def test_contact_page_renders_booking_section(ui_server, browser_page):
    page = browser_page
    page.goto(f"{ui_server.base_url}/users/contact/")
    expect(
        page.get_by_role("heading", name="Let's Build Together"),
    ).to_be_visible()
    expect(page.locator(".calendly-inline-widget")).to_be_attached()
    assert page.errors == []


def test_contact_form_submits_via_htmx(ui_server, browser_page):
    page = browser_page
    page.goto(f"{ui_server.base_url}/")
    # The form rejects submissions made within two seconds of render, so give
    # the signed form_started token time to age before submitting.
    page.wait_for_timeout(2200)
    unique = uuid.uuid4().hex
    page.fill('input[name="first_name"]', "Ada")
    page.fill('input[name="last_name"]', "Lovelace")
    page.fill('input[name="email"]', f"ada-{unique}@example.com")
    page.select_option('select[name="project_type"]', "ai")
    page.fill(
        'textarea[name="message"]',
        f"Please review our data platform. reference {unique}",
    )
    page.get_by_role("button", name="Request Consultation").click()
    expect(page.locator("#contact-form-response")).to_be_visible()
    assert page.errors == []
