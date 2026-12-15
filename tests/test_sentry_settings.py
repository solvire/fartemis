"""Sentry wiring: production initializes Sentry, local/test stay silent.

Mirrors the production deployment: ``config.settings.production`` imports
``sentry_sdk``, inits with the DSN from the environment, and sends Django +
logging errors. Local and test settings must not initialize Sentry so dev
runs and the test suite stay quiet.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

_SENTRY_STUB_DSN = "http://sentry-test-stub@127.0.0.1/999"

_VERDICT_CODE = """
import django
from django.conf import settings

django.setup()

import json

import sentry_sdk

client = sentry_sdk.get_client()
print("SENTRY_VERDICT " + json.dumps({
    "dsn": client.dsn,
    "environment": client.options.get("environment"),
    "traces_sample_rate": client.options.get("traces_sample_rate"),
    "send_default_pii": client.options.get("send_default_pii"),
    "integrations": [type(i).__name__ for i in client.options.get("integrations", [])],
}))
"""


def test_local_and_test_settings_stay_silent():
    """The test process itself boots local-ish config; Sentry must be idle."""
    sentry_sdk = pytest.importorskip("sentry_sdk")

    client = sentry_sdk.get_client()
    assert client.options["dsn"] in (None, "")


def test_local_settings_stay_silent():
    """Boot the real local settings module in a subprocess; Sentry must stay idle."""
    pytest.importorskip("sentry_sdk")

    env = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "config.settings.local",
        "SENTRY_DSN": _SENTRY_STUB_DSN,
    }
    proc = subprocess.run(  # noqa: S603 - fully controlled test subprocess
        [sys.executable, "-c", _VERDICT_CODE],
        env=env,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr

    lines = [
        line
        for line in proc.stdout.splitlines()
        if line.startswith("SENTRY_VERDICT ")
    ]
    assert lines, proc.stdout + proc.stderr
    verdict = json.loads(lines[0].removeprefix("SENTRY_VERDICT "))
    assert verdict["dsn"] in (None, "")


def test_production_settings_initialize_sentry():
    """Boot the real production settings module in a subprocess and inspect Sentry."""
    pytest.importorskip("sentry_sdk")

    env = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "config.settings.production",
        "DJANGO_SECRET_KEY": "sentry-wiring-test-stub",
        "DJANGO_ADMIN_URL": "admin/",
        "DJANGO_ALLOWED_HOSTS": "localhost,127.0.0.1",
        "DATABASE_URL": "postgres://user:pass@127.0.0.1:5432/fartemis_sentry_test",
        "AWS_STORAGE_BUCKET_NAME": "sentry-test-stub-bucket",
        "EMAIL_HOST_USER": "sentry-test-stub",
        "EMAIL_HOST_PASSWORD": "sentry-test-stub",
        "SENTRY_DSN": _SENTRY_STUB_DSN,
        "SENTRY_ENVIRONMENT": "production",
        "SENTRY_TRACES_SAMPLE_RATE": "0.0",
    }
    proc = subprocess.run(  # noqa: S603 - fully controlled test subprocess
        [sys.executable, "-c", _VERDICT_CODE],
        env=env,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr

    lines = [
        line
        for line in proc.stdout.splitlines()
        if line.startswith("SENTRY_VERDICT ")
    ]
    assert lines, proc.stdout + proc.stderr
    verdict = json.loads(lines[0].removeprefix("SENTRY_VERDICT "))

    assert verdict["dsn"] == _SENTRY_STUB_DSN
    assert verdict["environment"] == "production"
    assert verdict["traces_sample_rate"] == 0.0
    assert verdict["send_default_pii"] is False
    assert sorted(verdict["integrations"]) == [
        "DjangoIntegration",
        "LoggingIntegration",
    ]
