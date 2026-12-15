"""Sign-in and sign-up browser tests.

Driven headless against the live Django server. A verified, approved member
can sign in through the real form and sees the signed-in navigation. See
docs/browser-testing.md for the standard.
"""

from __future__ import annotations

import secrets

import pytest
from allauth.account.models import EmailAddress

try:
    from playwright.sync_api import expect
except ImportError:  # playwright is optional; the browser_page fixture skips
    expect = None

from fartemis.users.tests.factories import UserFactory

PASSWORD = secrets.token_urlsafe(24)


@pytest.fixture
def verified_member(ui_server):
    """A verified, approved member, seeded before Playwright is entered.

    The rows are created here (not in the test body) so the insert happens
    before the Playwright sync context starts a running event loop, which
    would otherwise make Django reject synchronous queries.
    """
    user = UserFactory(is_active=True)
    user.set_password(PASSWORD)
    user.save()
    EmailAddress.objects.create(
        user=user,
        email=user.email,
        primary=True,
        verified=True,
    )
    return user


def test_login_page_renders(ui_server, browser_page):
    page = browser_page
    page.goto(f"{ui_server.base_url}/accounts/login/")
    expect(page.get_by_role("heading", name="Sign in", exact=True)).to_be_visible()
    expect(page.locator('input[name="login"]')).to_be_visible()
    expect(page.locator('input[name="password"]')).to_be_visible()
    expect(page.get_by_role("button", name="Sign in", exact=True)).to_be_visible()
    assert page.errors == []


def test_signup_page_renders(ui_server, browser_page):
    page = browser_page
    page.goto(f"{ui_server.base_url}/accounts/signup/")
    expect(page.get_by_role("heading", name="Request access")).to_be_visible()
    expect(page.locator('input[name="first_name"]')).to_be_visible()
    expect(page.locator('input[name="last_name"]')).to_be_visible()
    expect(page.locator('input[name="email"]')).to_be_visible()
    expect(page.get_by_role("button", name="Create account")).to_be_visible()
    assert page.errors == []


def test_verified_member_can_sign_in(verified_member, ui_server, browser_page):
    page = browser_page
    page.goto(f"{ui_server.base_url}/accounts/login/")
    page.fill('input[name="login"]', verified_member.email)
    page.fill('input[name="password"]', PASSWORD)
    page.get_by_role("button", name="Sign in", exact=True).click()
    page.wait_for_url(f"{ui_server.base_url}/users/**")
    expect(page.get_by_role("button", name="Account", exact=True)).to_be_visible()
    assert page.errors == []
