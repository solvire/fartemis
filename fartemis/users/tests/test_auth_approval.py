import secrets
from http import HTTPStatus

import pytest
from allauth.account.models import EmailAddress
from django.conf import settings
from django.contrib import admin
from django.contrib.auth import authenticate
from django.contrib.auth import get_user_model
from django.contrib.sites.models import Site
from django.urls import reverse

from fartemis.users.adapters import AccountAdapter
from fartemis.users.adapters import SocialAccountAdapter
from fartemis.users.admin import UserAdmin
from fartemis.users.models import User
from fartemis.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

PASSWORD = secrets.token_urlsafe(24)


@pytest.fixture(autouse=True)
def _site(db):
    Site.objects.get_or_create(
        id=1,
        defaults={"domain": "testserver", "name": "testserver"},
    )


def test_new_local_user_is_inactive():
    user = AccountAdapter().new_user(None)
    assert user.is_active is False


def test_new_social_user_is_inactive():
    user = SocialAccountAdapter().new_user(None, None)
    assert user.is_active is False


def test_inactive_user_cannot_authenticate():
    user = UserFactory(is_active=False)
    user.set_password(PASSWORD)
    user.save()
    assert authenticate(username=user.email, password=PASSWORD) is None


def test_active_user_can_authenticate():
    user = UserFactory(is_active=True)
    user.set_password(PASSWORD)
    user.save()
    assert authenticate(username=user.email, password=PASSWORD) == user


def test_only_primary_email_can_authenticate():
    user = UserFactory(is_active=True)
    user.set_password(PASSWORD)
    user.save()
    EmailAddress.objects.create(
        user=user,
        email="secondary@example.com",
        verified=True,
    )
    assert authenticate(username=user.email, password=PASSWORD) == user
    assert authenticate(username="secondary@example.com", password=PASSWORD) is None


def test_secondary_email_cannot_login(client):
    user = UserFactory(is_active=True)
    user.set_password(PASSWORD)
    user.save()
    EmailAddress.objects.create(
        user=user, email=user.email, primary=True, verified=True
    )
    EmailAddress.objects.create(
        user=user, email="secondary@example.com", verified=True
    )
    client.post(
        reverse("account_login"),
        {"login": "secondary@example.com", "password": PASSWORD},
    )
    assert "_auth_user_id" not in client.session

    client.post(
        reverse("account_login"),
        {"login": user.email, "password": PASSWORD},
    )
    assert client.session.get("_auth_user_id") == str(user.pk)


def test_signup_creates_inactive_unverified_user(client):
    response = client.post(
        reverse("account_signup"),
        {
            "first_name": "Ada",
            "last_name": "Lovelace",
            "email": "new-signup@example.com",
            "password1": PASSWORD,
            "password2": PASSWORD,
        },
    )
    assert response.status_code == HTTPStatus.FOUND
    user = get_user_model().objects.get(email="new-signup@example.com")
    assert user.first_name == "Ada"
    assert user.last_name == "Lovelace"
    assert user.is_active is False
    assert user.is_staff is False
    assert user.is_superuser is False
    assert EmailAddress.objects.get(user=user, email=user.email).verified is False
    assert "_auth_user_id" not in client.session


def test_signup_requires_first_and_last_name(client):
    response = client.post(
        reverse("account_signup"),
        {
            "email": "no-name@example.com",
            "password1": PASSWORD,
            "password2": PASSWORD,
        },
    )
    assert response.status_code == HTTPStatus.OK
    assert not get_user_model().objects.filter(email="no-name@example.com").exists()


def test_unverified_user_cannot_login(client):
    user = UserFactory(is_active=True)
    user.set_password(PASSWORD)
    user.save()
    response = client.post(
        reverse("account_login"),
        {"login": user.email, "password": PASSWORD},
    )
    assert response.status_code == HTTPStatus.FOUND
    assert "_auth_user_id" not in client.session


def test_verified_but_unapproved_user_cannot_login(client):
    user = UserFactory(is_active=False)
    user.set_password(PASSWORD)
    user.save()
    EmailAddress.objects.create(
        user=user,
        email=user.email,
        primary=True,
        verified=True,
    )
    response = client.post(
        reverse("account_login"),
        {"login": user.email, "password": PASSWORD},
    )
    assert response.status_code == HTTPStatus.FOUND
    assert "_auth_user_id" not in client.session


def test_approved_verified_user_can_login(client):
    user = UserFactory(is_active=True)
    user.set_password(PASSWORD)
    user.save()
    EmailAddress.objects.create(
        user=user,
        email=user.email,
        primary=True,
        verified=True,
    )
    client.post(
        reverse("account_login"),
        {"login": user.email, "password": PASSWORD},
    )
    assert client.session.get("_auth_user_id") == str(user.pk)


def test_approve_action_activates_users():
    user = UserFactory(is_active=False)
    model_admin = UserAdmin(User, admin.site)
    model_admin.approve_users(None, User.objects.filter(pk=user.pk))
    user.refresh_from_db()
    assert user.is_active is True


def test_signup_toggle_closes_local_and_social(settings):
    settings.ACCOUNT_ALLOW_REGISTRATION = False
    assert AccountAdapter().is_open_for_signup(None) is False
    assert SocialAccountAdapter().is_open_for_signup(None, None) is False


def test_default_from_email_is_configured():
    assert settings.DEFAULT_FROM_EMAIL
    assert not settings.DEFAULT_FROM_EMAIL.endswith("localhost")
    assert settings.DEFAULT_FROM_EMAIL == settings.EMAIL_DEFAULT_FROM


def test_login_and_signup_pages_render(client):
    login = client.get(reverse("account_login"))
    assert login.status_code == HTTPStatus.OK
    login_content = login.content.decode()
    assert "card" in login_content
    assert "form-control" in login_content
    assert "Sign in" in login_content

    signup = client.get(reverse("account_signup"))
    assert signup.status_code == HTTPStatus.OK
    signup_content = signup.content.decode()
    assert "form-control" in signup_content
    assert "First name" in signup_content
    assert "Last name" in signup_content


def test_nav_shows_contact_and_members_for_anonymous(client):
    response = client.get(reverse("home"))
    content = response.content.decode()
    assert response.status_code == HTTPStatus.OK
    assert "Contact" in content
    assert reverse("users:contact") in content
    assert "Members" in content
    assert reverse("account_login") in content
    assert "Let's Talk" not in content


def test_nav_shows_account_menu_for_authenticated(client, user):
    client.force_login(user)
    response = client.get(reverse("home"))
    content = response.content.decode()
    assert "Account" in content
    assert reverse("users:profile") in content
    assert "Profile" in content
    assert reverse("account_logout") in content
    assert "Members" not in content
    assert "Let's Talk" not in content


def test_profile_requires_login(client):
    response = client.get(reverse("users:profile"))
    assert response.status_code == HTTPStatus.FOUND
    assert reverse("account_login") in response.url


def test_profile_page_renders(client, user):
    client.force_login(user)
    response = client.get(reverse("users:profile"))
    assert response.status_code == HTTPStatus.OK
    content = response.content.decode()
    assert "Profile" in content
    assert "First Name" in content
    assert "Last Name" in content
    assert "LinkedIn Handle" in content
    assert "Substack URL" in content
    assert "Middle Name" not in content
    assert "Alternate names" not in content


def test_profile_update_saves_fields(client, user):
    client.force_login(user)
    response = client.post(
        reverse("users:profile"),
        {
            "username": "ada",
            "first_name": "Ada",
            "last_name": "Lovelace",
            "twitter_handle": "ada",
            "linkedin_handle": "ada-lovelace",
            "github_handle": "ada",
            "bluesky_handle": "ada.bsky.social",
            "substack_url": "https://ada.substack.com",
        },
    )
    assert response.status_code == HTTPStatus.FOUND
    user.refresh_from_db()
    assert user.username == "ada"
    assert user.first_name == "Ada"
    assert user.last_name == "Lovelace"
    assert user.twitter_handle == "ada"
    assert user.linkedin_handle == "ada-lovelace"
    assert user.github_handle == "ada"
    assert user.bluesky_handle == "ada.bsky.social"
    assert user.substack_url == "https://ada.substack.com"
