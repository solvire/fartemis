import base64
import hashlib

from cryptography.fernet import Fernet
from cryptography.fernet import InvalidToken
from django.conf import settings


def _fernet() -> Fernet:
    configured = getattr(settings, "MAILBOX_ENCRYPTION_KEY", "") or ""
    if configured:
        try:
            return Fernet(configured.encode())
        except (ValueError, TypeError):
            pass
    derived = hashlib.sha256(
        f"fartemis-mailbox:{settings.SECRET_KEY}".encode(),
    ).digest()
    return Fernet(base64.urlsafe_b64encode(derived))


def encrypt_password(password: str) -> str:
    return _fernet().encrypt(password.encode()).decode()


def decrypt_password(token: str) -> str:
    if not token:
        return ""
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return ""
