"""Functional tests for the Stalwart management-API client.

The HTTP transport (``requests.request``) is the only thing mocked; the
request building, payload shaping, response parsing and error mapping all
run for real. No network, no database.
"""

import base64
from unittest.mock import Mock
from unittest.mock import patch

import pytest
import requests

from fartemis.users import stalwart
from fartemis.users.stalwart import StalwartError

REQUEST_PATH = "fartemis.users.stalwart.requests.request"


@pytest.fixture(autouse=True)
def _stalwart_settings(settings):
    settings.STALWART_API_KEY = base64.b64encode(b"user:secret").decode()
    settings.STALWART_API_URL = "https://mail.test"
    settings.STALWART_DOMAIN = "dtac.io"
    settings.EMAIL_TIMEOUT = 5
    return settings


def _response(status_code=200, json_body=None, text="", json_error=False):
    response = Mock()
    response.status_code = status_code
    response.text = text
    if json_error:
        response.json.side_effect = ValueError("no json")
    else:
        response.json.return_value = json_body
    return response


def test_auth_header_requires_key(settings):
    settings.STALWART_API_KEY = ""
    with pytest.raises(StalwartError):
        stalwart.auth_header()


def test_auth_header_returns_basic(settings):
    settings.STALWART_API_KEY = base64.b64encode(b"user:secret").decode()
    expected = base64.b64encode(b"user:secret").decode()
    assert stalwart.auth_header() == f"Basic {expected}"


def test_basic_token_api_prefixed_colon():
    inner = base64.urlsafe_b64encode(b"alice:hunter2").decode()
    key = "api_" + inner
    assert stalwart._basic_token(key) == base64.b64encode(b"alice:hunter2").decode()


def test_basic_token_plain_name_secret():
    assert stalwart._basic_token("bob:pw") == base64.b64encode(b"bob:pw").decode()


def test_basic_token_api_no_colon_returns_key():
    inner = base64.urlsafe_b64encode(b"nocolon").decode()
    key = "api_" + inner
    assert stalwart._basic_token(key) == key


def test_basic_token_opaque_returns_unchanged():
    assert stalwart._basic_token("abcd") == "abcd"


def test_principal_name_scoped_by_domain(settings):
    settings.STALWART_DOMAIN = "dtac.io"
    assert stalwart.principal_name("solvire") == "solvire@dtac.io"


def test_url_joins_base(settings):
    settings.STALWART_API_URL = "https://mail.example.test/"
    assert stalwart._url("/api/principal") == "https://mail.example.test/api/principal"


def test_timeout_defaults_when_unset(settings):
    settings.EMAIL_TIMEOUT = None
    assert stalwart._timeout() == 5


def test_timeout_uses_setting(settings):
    settings.EMAIL_TIMEOUT = 9
    assert stalwart._timeout() == 9


def test_extract_principal_id_from_nested_data():
    assert stalwart.extract_principal_id({"data": {"id": "abc"}}) == "abc"


def test_extract_principal_id_from_top_level():
    assert stalwart.extract_principal_id({"id": "xyz"}) == "xyz"


def test_extract_principal_id_from_list():
    assert stalwart.extract_principal_id([{"id": "first"}]) == "first"


def test_extract_principal_id_missing_returns_none():
    assert stalwart.extract_principal_id({"data": {}}) is None
    assert stalwart.extract_principal_id([]) is None
    assert stalwart.extract_principal_id("nope") is None


def test_create_mailbox_posts_expected_payload(settings):
    response = _response(json_body={"data": {"id": "pid-1"}})
    with patch(REQUEST_PATH, return_value=response) as mocked:
        principal_id = stalwart.create_mailbox(
            "ada",
            "pw",
            "ada@dtac.io",
            display_name="Ada Lovelace",
        )
    assert principal_id == "pid-1"
    args, kwargs = mocked.call_args
    assert args[0] == "POST"
    assert args[1] == "https://mail.test/api/principal"
    assert kwargs["json"] == {
        "type": "individual",
        "name": "ada@dtac.io",
        "description": "Ada Lovelace",
        "emails": ["ada@dtac.io"],
        "secrets": ["pw"],
    }
    assert kwargs["headers"]["Authorization"].startswith("Basic ")
    assert kwargs["timeout"] == 5


def test_create_mailbox_description_defaults_to_address():
    response = _response(json_body={"data": {"id": "pid-2"}})
    with patch(REQUEST_PATH, return_value=response) as mocked:
        stalwart.create_mailbox("ada", "pw", "ada@dtac.io")
    assert mocked.call_args.kwargs["json"]["description"] == "ada@dtac.io"


def test_create_mailbox_raises_on_body_error():
    response = _response(
        json_body={"error": "fieldAlreadyExists", "field": "name", "value": "ada"},
    )
    with patch(REQUEST_PATH, return_value=response), pytest.raises(StalwartError) as exc:
        stalwart.create_mailbox("ada", "pw", "ada@dtac.io")
    assert exc.value.code == "fieldAlreadyExists"
    assert "fieldAlreadyExists" in str(exc.value)


def test_create_mailbox_raises_on_http_error():
    response = _response(status_code=500, json_body={"error": None}, text="boom")
    with patch(REQUEST_PATH, return_value=response), pytest.raises(StalwartError):
        stalwart.create_mailbox("ada", "pw", "ada@dtac.io")


def test_create_mailbox_raises_on_invalid_json():
    response = _response(status_code=200, json_error=True, text="<html>")
    with patch(REQUEST_PATH, return_value=response), pytest.raises(StalwartError):
        stalwart.create_mailbox("ada", "pw", "ada@dtac.io")


def test_create_mailbox_raises_when_no_id():
    response = _response(json_body={"data": {}})
    with patch(REQUEST_PATH, return_value=response), pytest.raises(StalwartError):
        stalwart.create_mailbox("ada", "pw", "ada@dtac.io")


def test_create_mailbox_wraps_request_exception():
    error = requests.RequestException("down")
    with patch(REQUEST_PATH, side_effect=error), pytest.raises(StalwartError):
        stalwart.create_mailbox("ada", "pw", "ada@dtac.io")


def test_delete_mailbox_success():
    response = _response(status_code=200, json_body={})
    with patch(REQUEST_PATH, return_value=response) as mocked:
        assert stalwart.delete_mailbox("pid-1") is None
    args, _kwargs = mocked.call_args
    assert args[0] == "DELETE"
    assert args[1] == "https://mail.test/api/principal/pid-1"


def test_delete_mailbox_missing_is_success():
    response = _response(status_code=404, json_body={})
    with patch(REQUEST_PATH, return_value=response):
        assert stalwart.delete_mailbox("gone") is None


def test_delete_mailbox_raises_on_server_error():
    response = _response(status_code=500, json_body={}, text="boom")
    with patch(REQUEST_PATH, return_value=response), pytest.raises(StalwartError):
        stalwart.delete_mailbox("pid")


def test_delete_mailbox_raises_on_body_error():
    response = _response(json_body={"error": "notFound"})
    with patch(REQUEST_PATH, return_value=response), pytest.raises(StalwartError) as exc:
        stalwart.delete_mailbox("pid")
    assert exc.value.code == "notFound"


def test_delete_mailbox_wraps_request_exception():
    error = requests.RequestException("down")
    with patch(REQUEST_PATH, side_effect=error), pytest.raises(StalwartError):
        stalwart.delete_mailbox("pid")


def test_list_principals_returns_items():
    response = _response(
        json_body={"data": [{"id": "1", "name": "a"}, {"id": "2"}]},
        text="raw",
    )
    with patch(REQUEST_PATH, return_value=response):
        status, text, items = stalwart.list_principals()
    assert status == 200
    assert text == "raw"
    assert items == [{"id": "1", "name": "a"}, {"id": "2"}]


def test_list_principals_wraps_single_dict_item():
    response = _response(json_body={"data": {"id": "solo"}})
    with patch(REQUEST_PATH, return_value=response):
        _status, _text, items = stalwart.list_principals()
    assert items == [{"id": "solo"}]


def test_list_principals_non_json_returns_empty_items():
    response = _response(json_error=True, text="not json")
    with patch(REQUEST_PATH, return_value=response):
        status, text, items = stalwart.list_principals()
    assert status == 200
    assert text == "not json"
    assert items == []


def test_list_principals_wraps_request_exception():
    error = requests.RequestException("down")
    with patch(REQUEST_PATH, side_effect=error), pytest.raises(StalwartError):
        stalwart.list_principals()
