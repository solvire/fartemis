"""Functional tests for the primary-email authentication backend.

Real ``User`` rows in the test database; only the login policy under test is
exercised. Secondary addresses must never authenticate.
"""

import secrets

import pytest
from allauth.account.models import EmailAddress
from django.contrib.auth import authenticate

from fartemis.users.auth_backends import PrimaryEmailAuthenticationBackend
from fartemis.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

PASSWORD = secrets.token_urlsafe(24)


def _make_user(is_active=True):
    user = UserFactory(is_active=is_active)
    user.set_password(PASSWORD)
    user.save()
    return user


def test_backend_authenticates_active_user():
    user = _make_user()
    backend = PrimaryEmailAuthenticationBackend()
    assert backend.authenticate(None, username=user.email, password=PASSWORD) == user


def test_backend_email_match_is_case_insensitive():
    user = _make_user()
    backend = PrimaryEmailAuthenticationBackend()
    assert (
        backend.authenticate(None, username=user.email.upper(), password=PASSWORD)
        == user
    )


def test_backend_accepts_email_keyword():
    user = _make_user()
    backend = PrimaryEmailAuthenticationBackend()
    assert backend.authenticate(None, email=user.email, password=PASSWORD) == user


def test_backend_rejects_inactive_user():
    user = _make_user(is_active=False)
    backend = PrimaryEmailAuthenticationBackend()
    assert backend.authenticate(None, username=user.email, password=PASSWORD) is None


def test_backend_rejects_wrong_password():
    user = _make_user()
    backend = PrimaryEmailAuthenticationBackend()
    assert (
        backend.authenticate(None, username=user.email, password="wrong-password")
        is None
    )


def test_backend_rejects_unknown_email():
    backend = PrimaryEmailAuthenticationBackend()
    assert (
        backend.authenticate(None, username="nobody@example.com", password=PASSWORD)
        is None
    )


def test_backend_rejects_secondary_email():
    user = _make_user()
    EmailAddress.objects.create(
        user=user,
        email="secondary@example.com",
        verified=True,
    )
    backend = PrimaryEmailAuthenticationBackend()
    assert (
        backend.authenticate(None, username="secondary@example.com", password=PASSWORD)
        is None
    )


def test_backend_requires_password():
    user = _make_user()
    backend = PrimaryEmailAuthenticationBackend()
    assert backend.authenticate(None, username=user.email, password="") is None


def test_authenticate_by_email_returns_none_for_empty_email():
    backend = PrimaryEmailAuthenticationBackend()
    assert backend._authenticate_by_email("", PASSWORD) is None


def test_django_authenticate_uses_backend():
    user = _make_user()
    assert authenticate(username=user.email, password=PASSWORD) == user
