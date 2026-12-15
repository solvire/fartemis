import base64
import secrets
from http import HTTPStatus
from unittest import mock

import pytest
from allauth.account.models import EmailAddress
from django.contrib import admin
from django.contrib.sites.models import Site
from django.core import signing
from django.db import DatabaseError
from django.urls import reverse

from fartemis.users import stalwart
from fartemis.users.admin import MemberMailboxAdmin
from fartemis.users.forms import validate_username
from fartemis.users.mailcrypto import decrypt_password
from fartemis.users.mailcrypto import encrypt_password
from fartemis.users.models import MemberMailbox
from fartemis.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

PASSWORD = secrets.token_urlsafe(24)


@pytest.fixture(autouse=True)
def _site(db):
    Site.objects.get_or_create(
        id=1,
        defaults={"domain": "testserver", "name": "testserver"},
    )


def test_validate_username_rules():
    assert validate_username("ada") is None
    assert validate_username("ada.lovelace") is None
    assert validate_username("Ada") is None
    assert validate_username("ab") is not None
    assert validate_username("a") is not None
    assert validate_username("admin") is not None
    assert validate_username("bad name") is not None
    assert validate_username("-bad") is not None
    assert validate_username("") is not None


def test_stalwart_auth_header_decodes_api_token(settings):
    settings.STALWART_API_KEY = (
        "api_"
        + base64.urlsafe_b64encode(b"dtac_solvire_api:s3cret").decode().rstrip("=")
    )
    expected = "Basic " + base64.b64encode(b"dtac_solvire_api:s3cret").decode()
    assert stalwart.auth_header() == expected


def test_stalwart_auth_header_accepts_name_secret(settings):
    settings.STALWART_API_KEY = "dtac_solvire_api:s3cret"
    expected = "Basic " + base64.b64encode(b"dtac_solvire_api:s3cret").decode()
    assert stalwart.auth_header() == expected


class _FakeResponse:
    def __init__(self, status_code, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            msg = "no json"
            raise ValueError(msg)
        return self._payload


def test_create_mailbox_parses_data_id(settings):
    settings.STALWART_API_KEY = "name:secret"
    with mock.patch(
        "fartemis.users.stalwart.requests.request",
        return_value=_FakeResponse(200, {"data": 14}),
    ):
        assert stalwart.create_mailbox("solvire", "pw", "solvire@dtac.io") == "14"


def test_create_mailbox_parses_plain_id(settings):
    settings.STALWART_API_KEY = "name:secret"
    with mock.patch(
        "fartemis.users.stalwart.requests.request",
        return_value=_FakeResponse(200, {"id": 15}),
    ):
        assert stalwart.create_mailbox("solvire", "pw", "solvire@dtac.io") == "15"


def test_create_mailbox_raises_on_unknown_shape(settings):
    settings.STALWART_API_KEY = "name:secret"
    with mock.patch(
        "fartemis.users.stalwart.requests.request",
        return_value=_FakeResponse(200, {"ok": True}, text='{"ok": true}'),
    ), pytest.raises(stalwart.StalwartError):
        stalwart.create_mailbox("solvire", "pw", "solvire@dtac.io")


def test_create_mailbox_reports_duplicate(settings):
    settings.STALWART_API_KEY = "name:secret"
    with mock.patch(
        "fartemis.users.stalwart.requests.request",
        return_value=_FakeResponse(
            200,
            {"error": "fieldAlreadyExists", "field": "name", "value": "solvire"},
        ),
    ), pytest.raises(stalwart.StalwartError) as excinfo:
        stalwart.create_mailbox("solvire", "pw", "solvire@dtac.io")
    assert excinfo.value.code == "fieldAlreadyExists"


def test_create_mailbox_uses_domain_scoped_name(settings):
    settings.STALWART_API_KEY = "name:secret"
    with mock.patch(
        "fartemis.users.stalwart.requests.request",
        return_value=_FakeResponse(200, {"data": 14}),
    ) as request:
        stalwart.create_mailbox("solvire", "pw", "solvire@dtac.io")
    sent = request.call_args.kwargs["json"]
    assert sent["name"] == "solvire@dtac.io"
    assert sent["emails"] == ["solvire@dtac.io"]


def test_create_mailbox_uses_display_name(settings):
    settings.STALWART_API_KEY = "name:secret"
    with mock.patch(
        "fartemis.users.stalwart.requests.request",
        return_value=_FakeResponse(200, {"data": 14}),
    ) as request:
        stalwart.create_mailbox(
            "solvire", "pw", "solvire@dtac.io", display_name="Steve Scott",
        )
    sent = request.call_args.kwargs["json"]
    assert sent["description"] == "Steve Scott"


def test_create_mailbox_description_falls_back_to_address(settings):
    settings.STALWART_API_KEY = "name:secret"
    with mock.patch(
        "fartemis.users.stalwart.requests.request",
        return_value=_FakeResponse(200, {"data": 14}),
    ) as request:
        stalwart.create_mailbox("solvire", "pw", "solvire@dtac.io")
    sent = request.call_args.kwargs["json"]
    assert sent["description"] == "solvire@dtac.io"


def test_mailbox_claim_creates_mailbox(client, user):
    user.username = "ada"
    user.first_name = "Ada"
    user.last_name = "Lovelace"
    user.save()
    client.force_login(user)
    with mock.patch(
        "fartemis.users.stalwart.create_mailbox", return_value="42",
    ) as create:
        response = client.post(reverse("users:mailbox_claim"))
    assert response.status_code == HTTPStatus.FOUND
    create.assert_called_once()
    assert create.call_args.kwargs["display_name"] == "Ada Lovelace"
    mailbox = MemberMailbox.objects.get(user=user)
    assert mailbox.address == "ada@dtac.io"
    assert mailbox.local_part == "ada"
    assert mailbox.stalwart_id == "42"
    assert mailbox.status == "active"
    assert mailbox.provisioned_at is not None
    password = decrypt_password(mailbox.password_encrypted)
    assert password
    assert mailbox.password_encrypted != password


def test_mailbox_claim_requires_username(client, user):
    user.username = None
    user.save()
    client.force_login(user)
    with mock.patch("fartemis.users.stalwart.create_mailbox") as create:
        response = client.post(reverse("users:mailbox_claim"))
    assert response.status_code == HTTPStatus.FOUND
    create.assert_not_called()
    assert not MemberMailbox.objects.filter(user=user).exists()


def test_mailbox_claim_api_failure(client, user):
    user.username = "ada"
    user.save()
    client.force_login(user)
    with mock.patch(
        "fartemis.users.stalwart.create_mailbox",
        side_effect=stalwart.StalwartError("boom"),
    ):
        response = client.post(reverse("users:mailbox_claim"))
    assert response.status_code == HTTPStatus.FOUND
    assert not MemberMailbox.objects.filter(user=user).exists()


def test_mailbox_claim_rolls_back_on_db_error(client, user):
    user.username = "ada"
    user.save()
    client.force_login(user)
    with mock.patch(
        "fartemis.users.stalwart.create_mailbox", return_value="42",
    ), mock.patch(
        "fartemis.users.stalwart.delete_mailbox",
    ) as delete, mock.patch(
        "fartemis.users.models.MemberMailbox.objects.create",
        side_effect=DatabaseError("boom"),
    ):
        response = client.post(reverse("users:mailbox_claim"))
    assert response.status_code == HTTPStatus.FOUND
    delete.assert_called_once_with("42")
    assert not MemberMailbox.objects.filter(user=user).exists()


def test_mailbox_claim_is_idempotent(client, user):
    user.username = "ada"
    user.save()
    MemberMailbox.objects.create(user=user, address="ada@dtac.io", local_part="ada")
    client.force_login(user)
    with mock.patch("fartemis.users.stalwart.create_mailbox") as create:
        response = client.post(reverse("users:mailbox_claim"))
    assert response.status_code == HTTPStatus.FOUND
    create.assert_not_called()
    assert MemberMailbox.objects.filter(user=user).count() == 1


def test_mailbox_qr_requires_mailbox(client, user):
    client.force_login(user)
    response = client.get(reverse("users:mailbox_qr"))
    assert response.status_code == HTTPStatus.NOT_FOUND


def test_mailbox_qr_renders_svg(client, user):
    user.username = "ada"
    user.save()
    MemberMailbox.objects.create(
        user=user,
        address="ada@dtac.io",
        local_part="ada",
        password_encrypted=encrypt_password("s3cret-pass"),
    )
    client.force_login(user)
    response = client.get(reverse("users:mailbox_qr"))
    assert response.status_code == HTTPStatus.OK
    assert response["Content-Type"] == "image/svg+xml"
    assert b"<svg" in response.content


def _make_mailbox(user):
    user.username = "ada"
    user.save()
    return MemberMailbox.objects.create(
        user=user,
        address="ada@dtac.io",
        local_part="ada",
        password_encrypted=encrypt_password("s3cret-pass"),
    )


def test_mailbox_setup_returns_mobileconfig_for_ios(client, user):
    mailbox = _make_mailbox(user)
    token = signing.dumps({"mb": str(mailbox.pk)}, salt="mailbox-setup")
    response = client.get(
        reverse("users:mailbox_setup"),
        {"token": token},
        HTTP_USER_AGENT="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)",
    )
    assert response.status_code == HTTPStatus.OK
    assert response["Content-Type"] == "application/x-apple-aspen-config"
    assert b"ada@dtac.io" in response.content
    assert b"s3cret-pass" in response.content


def test_mailbox_setup_returns_html_for_other(client, user):
    mailbox = _make_mailbox(user)
    token = signing.dumps({"mb": str(mailbox.pk)}, salt="mailbox-setup")
    response = client.get(
        reverse("users:mailbox_setup"),
        {"token": token},
        HTTP_USER_AGENT="Android",
    )
    assert response.status_code == HTTPStatus.OK
    assert b"ada@dtac.io" in response.content


def test_mailbox_setup_rejects_bad_token(client):
    response = client.get(reverse("users:mailbox_setup"), {"token": "nope"})
    assert response.status_code == HTTPStatus.NOT_FOUND


def test_profile_shows_claim_when_username_set(client, user):
    user.username = "ada"
    user.save()
    client.force_login(user)
    content = client.get(reverse("users:account_mailbox")).content.decode()
    assert "ada@dtac.io" in content
    assert reverse("users:mailbox_claim") in content


def test_profile_shows_mailbox_details(client, user):
    user.username = "ada"
    user.save()
    MemberMailbox.objects.create(
        user=user,
        address="ada@dtac.io",
        local_part="ada",
        password_encrypted=encrypt_password("s3cret-pass"),
    )
    client.force_login(user)
    content = client.get(reverse("users:account_mailbox")).content.decode()
    assert "ada@dtac.io" in content
    assert "s3cret-pass" in content
    assert reverse("users:mailbox_qr") in content


def test_account_pages_render(client, user):
    client.force_login(user)
    for name in (
        "users:profile",
        "users:account_emails",
        "users:account_mailbox",
        "users:account_security",
    ):
        response = client.get(reverse(name))
        assert response.status_code == HTTPStatus.OK
        assert "Account" in response.content.decode()


def test_account_pages_require_login(client):
    for name in (
        "users:profile",
        "users:account_emails",
        "users:account_mailbox",
        "users:account_security",
    ):
        response = client.get(reverse(name))
        assert response.status_code == HTTPStatus.FOUND
        assert reverse("account_login") in response.url


def test_email_add_creates_unverified_address(client, user):
    client.force_login(user)
    response = client.post(reverse("users:email_add"), {"email": "second@example.com"})
    assert response.status_code == HTTPStatus.FOUND
    address = EmailAddress.objects.get(user=user, email="second@example.com")
    assert address.verified is False


def test_email_add_rejects_dtac_domain(client, user):
    client.force_login(user)
    response = client.post(reverse("users:email_add"), {"email": "someone@dtac.io"})
    assert response.status_code == HTTPStatus.FOUND
    assert not EmailAddress.objects.filter(email="someone@dtac.io").exists()


def test_email_primary_and_remove(client, user):
    client.force_login(user)
    primary = EmailAddress.objects.create(
        user=user, email=user.email, primary=True, verified=True,
    )
    second = EmailAddress.objects.create(
        user=user, email="second@example.com", verified=True,
    )
    response = client.post(reverse("users:email_primary", args=[second.pk]))
    assert response.status_code == HTTPStatus.FOUND
    second.refresh_from_db()
    primary.refresh_from_db()
    assert second.primary is True
    assert primary.primary is False

    response = client.post(reverse("users:email_remove", args=[primary.pk]))
    assert response.status_code == HTTPStatus.FOUND
    assert not EmailAddress.objects.filter(pk=primary.pk).exists()


def test_email_cannot_remove_primary(client, user):
    client.force_login(user)
    primary = EmailAddress.objects.create(
        user=user, email=user.email, primary=True, verified=True,
    )
    response = client.post(reverse("users:email_remove", args=[primary.pk]))
    assert response.status_code == HTTPStatus.FOUND
    assert EmailAddress.objects.filter(pk=primary.pk).exists()


def test_mailbox_views_require_login(client):
    for name in ("users:mailbox_claim", "users:email_add"):
        response = client.post(reverse(name))
        assert response.status_code == HTTPStatus.FOUND
        assert reverse("account_login") in response.url


def test_admin_deprovision_disables_mailbox():
    user = UserFactory()
    mailbox = MemberMailbox.objects.create(
        user=user,
        address="ada@dtac.io",
        local_part="ada",
        stalwart_id="42",
    )
    model_admin = MemberMailboxAdmin(MemberMailbox, admin.site)
    model_admin.message_user = mock.Mock()
    with mock.patch("fartemis.users.stalwart.delete_mailbox") as delete:
        model_admin.deprovision(None, MemberMailbox.objects.filter(pk=mailbox.pk))
    delete.assert_called_once_with("42")
    mailbox.refresh_from_db()
    assert mailbox.status == "disabled"
