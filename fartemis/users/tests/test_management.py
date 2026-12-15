"""Tests for the ``stalwart_principals`` management command.

The Stalwart client is the only thing mocked; the command's formatting and
error handling run for real. No network, no database.
"""

import io
from unittest.mock import patch

from django.core.management import call_command

from fartemis.users.stalwart import StalwartError

LIST_PATH = "fartemis.users.stalwart.list_principals"


def _run():
    out = io.StringIO()
    err = io.StringIO()
    call_command("stalwart_principals", stdout=out, stderr=err)
    return out.getvalue(), err.getvalue()


def test_lists_principals():
    items = [
        {
            "id": "1",
            "name": "ada@dtac.io",
            "type": "individual",
            "emails": ["ada@dtac.io"],
        },
        {
            "id": "2",
            "name": "bob@dtac.io",
            "type": "individual",
            "emails": ["bob@dtac.io"],
        },
    ]
    with patch(LIST_PATH, return_value=(200, "raw", items)):
        out, err = _run()
    assert "status=200 count=2" in out
    assert "id=1 name=ada@dtac.io" in out
    assert "id=2 name=bob@dtac.io" in out
    assert err == ""


def test_empty_list_prints_raw_response():
    with patch(LIST_PATH, return_value=(200, "the raw body", [])):
        out, err = _run()
    assert "status=200 count=0" in out
    assert "raw response:" in out
    assert "the raw body" in out
    assert err == ""


def test_stalwart_error_reports_to_stderr():
    with patch(LIST_PATH, side_effect=StalwartError("boom")):
        out, err = _run()
    assert "error: boom" in err
    assert "status=" not in out
