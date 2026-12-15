"""Tests for the allauth context processor.

The processor exposes the registration flag to every template; it must
reflect the setting for both anonymous and authenticated visitors.
"""

import pytest
from django.urls import reverse

from fartemis.users.context_processors import allauth_settings

pytestmark = pytest.mark.django_db


def test_processor_returns_registration_flag(settings):
    settings.ACCOUNT_ALLOW_REGISTRATION = True
    assert allauth_settings(None) == {"ACCOUNT_ALLOW_REGISTRATION": True}


def test_processor_reflects_disabled_registration(settings):
    settings.ACCOUNT_ALLOW_REGISTRATION = False
    assert allauth_settings(None)["ACCOUNT_ALLOW_REGISTRATION"] is False


def test_flag_present_for_anonymous_visitor(client, settings):
    settings.ACCOUNT_ALLOW_REGISTRATION = True
    response = client.get(reverse("home"))
    assert response.status_code == 200
    assert response.context["ACCOUNT_ALLOW_REGISTRATION"] is True


def test_flag_present_for_authenticated_visitor(client, user, settings):
    settings.ACCOUNT_ALLOW_REGISTRATION = False
    client.force_login(user)
    response = client.get(reverse("home"))
    assert response.status_code == 200
    assert response.context["ACCOUNT_ALLOW_REGISTRATION"] is False
