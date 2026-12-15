"""Functional tests for the mailbox password crypto helpers.

These exercise the real Fernet round-trip used to store dtac.io mailbox
passwords. No database and no network: only ``settings`` is touched.
"""

import pytest
from cryptography.fernet import Fernet

from fartemis.users.mailcrypto import decrypt_password
from fartemis.users.mailcrypto import encrypt_password


def test_round_trip_with_derived_key():
    token = encrypt_password("s3cret-mailbox-pass")
    assert token != "s3cret-mailbox-pass"
    assert decrypt_password(token) == "s3cret-mailbox-pass"


def test_encryption_is_randomized_but_decrypts():
    first = encrypt_password("same-value")
    second = encrypt_password("same-value")
    assert first != second
    assert decrypt_password(first) == "same-value"
    assert decrypt_password(second) == "same-value"


def test_round_trip_with_configured_key(settings):
    settings.MAILBOX_ENCRYPTION_KEY = Fernet.generate_key().decode()
    token = encrypt_password("configured-key-pass")
    assert decrypt_password(token) == "configured-key-pass"


def test_invalid_configured_key_falls_back_to_derived(settings):
    settings.MAILBOX_ENCRYPTION_KEY = "not-a-valid-fernet-key"
    token = encrypt_password("fallback-pass")
    assert decrypt_password(token) == "fallback-pass"


def test_empty_token_returns_empty_string():
    assert decrypt_password("") == ""


def test_tampered_token_returns_empty_string():
    token = encrypt_password("original-value")
    middle = len(token) // 2
    replacement = "A" if token[middle] != "A" else "B"
    tampered = token[:middle] + replacement + token[middle + 1:]
    assert tampered != token
    assert decrypt_password(tampered) == ""


def test_garbage_token_returns_empty_string():
    assert decrypt_password("not-a-real-token") == ""


def test_truncated_token_returns_empty_string():
    token = encrypt_password("original-value")
    assert decrypt_password(token[:-8]) == ""
