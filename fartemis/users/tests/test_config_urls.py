"""Route-wiring tests for ``config/urls.py`` and ``config/api_router.py``.

These assert that the site and API routes resolve and reverse as expected.
No database, no network.
"""

from django.urls import resolve
from django.urls import reverse


def test_home_route_resolves():
    assert reverse("home") == "/"
    assert resolve("/").view_name == "home"


def test_about_route_resolves():
    assert reverse("about") == "/about/"
    assert resolve("/about/").view_name == "about"


def test_contact_route_resolves():
    assert reverse("users:contact") == "/users/contact/"
    assert resolve("/users/contact/").view_name == "users:contact"


def test_case_studies_route_resolves():
    assert reverse("case_studies") == "/case-studies/"
    assert resolve("/case-studies/").view_name == "case_studies"


def test_login_route_resolves():
    assert resolve(reverse("account_login")).view_name == "account_login"


def test_signup_route_resolves():
    assert resolve(reverse("account_signup")).view_name == "account_signup"


def test_api_router_user_list():
    assert reverse("api:user-list") == "/api/users/"
    assert resolve("/api/users/").view_name == "api:user-list"


def test_api_router_user_detail():
    assert reverse("api:user-detail", kwargs={"pk": 7}) == "/api/users/7/"
    assert resolve("/api/users/7/").view_name == "api:user-detail"


def test_api_router_user_me():
    assert reverse("api:user-me") == "/api/users/me/"
    assert resolve("/api/users/me/").view_name == "api:user-me"


def test_api_schema_route():
    assert reverse("api-schema") == "/api/schema/"
    assert resolve("/api/schema/").view_name == "api-schema"


def test_api_docs_route():
    assert reverse("api-docs") == "/api/docs/"
    assert resolve("/api/docs/").view_name == "api-docs"


def test_api_router_module_registers_users():
    from config import api_router

    assert api_router.app_name == "api"
    assert any(
        getattr(pattern, "name", None) == "user-list"
        for pattern in api_router.router.urls
    )
