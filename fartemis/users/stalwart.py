import base64
import logging
from http import HTTPStatus

import requests
from django.conf import settings

logger = logging.getLogger(__name__)


class StalwartError(Exception):
    """Raised when the Stalwart management API call fails."""

    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


def auth_header() -> str:
    key = (getattr(settings, "STALWART_API_KEY", "") or "").strip()
    if not key:
        msg = "STALWART_API_KEY is not configured"
        raise StalwartError(msg)
    return f"Basic {_basic_token(key)}"


def _basic_token(key: str) -> str:
    """Normalise a Stalwart API key into base64(name:secret) for HTTP Basic.

    Stalwart 0.15 API keys look like api_<urlsafe-base64(name:secret)>. Plain
    name:secret values and already-encoded tokens are also accepted.
    """
    candidate = key[4:] if key.startswith("api_") else key
    padding = "=" * (-len(candidate) % 4)
    try:
        decoded = base64.urlsafe_b64decode(candidate + padding).decode()
    except (ValueError, UnicodeDecodeError):
        decoded = ""
    if ":" in decoded:
        return base64.b64encode(decoded.encode()).decode()
    if ":" in key:
        return base64.b64encode(key.encode()).decode()
    return key


def _url(path: str) -> str:
    base = settings.STALWART_API_URL.rstrip("/")
    return f"{base}{path}"


def _timeout() -> int:
    return getattr(settings, "EMAIL_TIMEOUT", None) or 5


def _request(method: str, path: str, **kwargs):
    headers = kwargs.pop("headers", {})
    headers["Authorization"] = auth_header()
    timeout = kwargs.pop("timeout", _timeout())
    return requests.request(
        method,
        _url(path),
        headers=headers,
        timeout=timeout,
        **kwargs,
    )


def _body_error(response):
    """Return (code, message) if the body reports an error, else (None, None).

    Stalwart 0.15 returns HTTP 200 with a JSON error body, e.g.
    {"error": "fieldAlreadyExists", "field": "name", "value": "solvire"}.
    """
    try:
        body = response.json()
    except ValueError:
        return None, None
    if isinstance(body, dict) and body.get("error"):
        code = body["error"]
        detail = ", ".join(
            f"{key}={body[key]}" for key in ("field", "value") if key in body
        )
        return code, f"{code}{': ' + detail if detail else ''}"
    return None, None


def extract_principal_id(body):
    """Best-effort extraction of a created principal id from a Stalwart reply."""
    if isinstance(body, dict):
        data = body.get("data")
        if isinstance(data, dict):
            data = data.get("id")
        if data is None:
            data = body.get("id")
        return data
    if isinstance(body, list) and body and isinstance(body[0], dict):
        return body[0].get("id")
    return None


def _principal_items(body):
    items = body.get("data") if isinstance(body, dict) else body
    if isinstance(items, dict):
        items = [items]
    if isinstance(items, list):
        return [item for item in items if isinstance(item, dict)]
    return []


def principal_name(local_part: str) -> str:
    """Domain-scoped principal name.

    Stalwart principal names are unique across the whole server, so a bare local
    part (e.g. "solvire") collides with the same name on another hosted domain
    (e.g. solvire@kidecon.me). Scoping the name by domain keeps them distinct.
    """
    template = getattr(
        settings, "STALWART_PRINCIPAL_NAME_FORMAT", "{local}@{domain}",
    )
    return template.format(local=local_part, domain=settings.STALWART_DOMAIN)


def list_principals():
    """Return (status_code, raw_text, items) from GET /api/principal."""
    try:
        response = _request("GET", "/api/principal")
    except (requests.RequestException, StalwartError) as exc:
        logger.exception("Stalwart list principals failed")
        raise StalwartError(str(exc)) from exc
    text = response.text
    try:
        body = response.json()
    except ValueError:
        return response.status_code, text, []
    return response.status_code, text, _principal_items(body)


def create_mailbox(
    local_part: str,
    password: str,
    address: str,
    display_name: str = "",
) -> str:
    """Create an individual mailbox in Stalwart and return its principal id."""
    payload = {
        "type": "individual",
        "name": principal_name(local_part),
        "description": display_name.strip() or address,
        "emails": [address],
        "secrets": [password],
    }
    try:
        response = _request("POST", "/api/principal", json=payload)
    except (requests.RequestException, StalwartError) as exc:
        logger.exception("Stalwart create_mailbox request failed")
        raise StalwartError(str(exc)) from exc

    code, message = _body_error(response)
    if code:
        raise StalwartError(message, code=code)

    if response.status_code >= HTTPStatus.BAD_REQUEST:
        msg = f"{response.status_code}: {response.text[:200]}"
        raise StalwartError(msg)

    try:
        body = response.json()
    except ValueError as exc:
        msg = (
            f"invalid JSON from Stalwart: "
            f"{response.status_code} {response.text[:300]}"
        )
        raise StalwartError(msg) from exc

    principal_id = extract_principal_id(body)
    if principal_id is None:
        msg = (
            f"Stalwart returned no principal id: "
            f"{response.status_code} {response.text[:300]}"
        )
        raise StalwartError(msg)
    return str(principal_id)


def delete_mailbox(principal_id: str) -> None:
    """Delete a mailbox by principal id. Missing ids are treated as success."""
    try:
        response = _request("DELETE", f"/api/principal/{principal_id}")
    except (requests.RequestException, StalwartError) as exc:
        logger.exception("Stalwart delete_mailbox request failed")
        raise StalwartError(str(exc)) from exc

    code, message = _body_error(response)
    if code:
        raise StalwartError(message, code=code)

    if (
        response.status_code >= HTTPStatus.BAD_REQUEST
        and response.status_code != HTTPStatus.NOT_FOUND
    ):
        msg = f"{response.status_code}: {response.text[:200]}"
        raise StalwartError(msg)
