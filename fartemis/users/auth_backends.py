from allauth.account import app_settings
from allauth.account.app_settings import LoginMethod
from allauth.account.auth_backends import AuthenticationBackend
from django.contrib.auth import get_user_model


class PrimaryEmailAuthenticationBackend(AuthenticationBackend):
    """Allow sign-in only with the account's primary (registration) email.

    Secondary addresses, including claimed dtac.io mailboxes, are contact-only
    and must never be usable to authenticate.
    """

    def _authenticate_by_email(self, email, password):
        if not email or LoginMethod.EMAIL not in app_settings.LOGIN_METHODS:
            return None
        user_model = get_user_model()
        field = user_model.USERNAME_FIELD
        user = user_model.objects.filter(**{f"{field}__iexact": email}).first()
        return self._check_password(user, password)
