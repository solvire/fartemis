"""Standalone Tavily API client (search + extract).

Dependency-free HTTP (stdlib ``urllib``), so the only third-party package the
tool needs is the MCP SDK, and only for the server entry point.

The API key is read from ``TAVILY_API_KEY`` in ``os.environ``. The entry
points here (the MCP ``server.py`` and the ``cli.py``/``__main__.py`` CLI)
call ``tools.env.load_env()`` first, which copies the repo-root ``.env`` into
the environment (see ``tools/env.py``) -- the client itself never reads
``.env``.

Two calls cover the two halves of a web-research pass that would otherwise
need a headless browser:

* ``search``  -- query the web; get titles, URLs, snippets, optional answer.
* ``extract`` -- pull the readable text of specific URLs.

Reference: https://docs.tavily.com/documentation/api-reference
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any, Mapping, Sequence

DEFAULT_BASE_URL = "https://api.tavily.com"
DEFAULT_TIMEOUT_S = 30.0
USER_AGENT = "wormhole-sandbox-tavily/0.1"

SEARCH_DEPTHS = ("basic", "advanced", "fast", "ultra-fast")
TOPICS = ("general", "news", "finance")
EXTRACT_DEPTHS = ("basic", "advanced")

MAX_RESULTS = 20


class TavilyError(RuntimeError):
    """Raised when configuration is missing or an API call fails."""


def api_key(env: Mapping[str, str] | None = None) -> str:
    """Return ``TAVILY_API_KEY`` from the environment or raise ``TavilyError``."""
    source = os.environ if env is None else env
    value = (source.get("TAVILY_API_KEY") or "").strip()
    if not value:
        raise TavilyError(
            "TAVILY_API_KEY is not set in the environment. Export it before "
            "running the wrapper (this wrapper never reads .env)."
        )
    return value


def _as_list(value: Any) -> list[str] | None:
    """Normalize a comma string or sequence into a list of non-empty strings."""
    if value is None:
        return None
    if isinstance(value, str):
        items = [part.strip() for part in value.split(",")]
    else:
        items = [str(part).strip() for part in value]
    items = [item for item in items if item]
    return items or None


def _error_detail(exc: urllib.error.HTTPError) -> str:
    """Best-effort extraction of the API error message from an HTTP error."""
    try:
        raw = exc.read()
    except Exception:  # noqa: BLE001 - error path must not raise
        return exc.reason if isinstance(exc.reason, str) else str(exc.reason)
    try:
        payload = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        text = raw.decode("utf-8", "replace").strip()
        return text[:300] or str(exc.reason)
    if isinstance(payload, dict):
        detail = payload.get("detail") or payload.get("error") or payload.get("message")
        if isinstance(detail, str):
            return detail
        if detail is not None:
            return json.dumps(detail)
    return str(exc.reason)


class TavilyClient:
    """Thin JSON wrapper over the Tavily ``/search`` and ``/extract`` endpoints."""

    def __init__(
        self,
        key: str | None = None,
        base_url: str = DEFAULT_BASE_URL,
        timeout_s: float = DEFAULT_TIMEOUT_S,
    ) -> None:
        self._key = key if key is not None else api_key()
        self._base_url = base_url.rstrip("/")
        self._timeout_s = timeout_s

    @property
    def has_key(self) -> bool:
        return bool(self._key)

    @classmethod
    def from_env(cls, **kwargs: Any) -> "TavilyClient":
        """Build a client whose key comes from ``TAVILY_API_KEY``."""
        return cls(**kwargs)

    def search(
        self,
        query: str,
        *,
        max_results: int = 5,
        search_depth: str = "basic",
        topic: str = "general",
        include_answer: bool | str = False,
        include_raw_content: bool = False,
        include_images: bool = False,
        include_domains: Sequence[str] | str | None = None,
        exclude_domains: Sequence[str] | str | None = None,
        days: int | None = None,
        time_range: str | None = None,
    ) -> dict[str, Any]:
        """Run a Tavily web search and return the parsed JSON payload."""
        query = (query or "").strip()
        if not query:
            raise TavilyError("search requires a non-empty query")
        if search_depth not in SEARCH_DEPTHS:
            raise TavilyError(
                f"search_depth must be one of {SEARCH_DEPTHS}, got {search_depth!r}"
            )
        if topic not in TOPICS:
            raise TavilyError(f"topic must be one of {TOPICS}, got {topic!r}")

        count = max(1, min(int(max_results), MAX_RESULTS))
        body: dict[str, Any] = {
            "query": query,
            "max_results": count,
            "search_depth": search_depth,
            "topic": topic,
            "include_answer": include_answer,
            "include_raw_content": include_raw_content,
            "include_images": include_images,
        }
        include = _as_list(include_domains)
        exclude = _as_list(exclude_domains)
        if include:
            body["include_domains"] = include
        if exclude:
            body["exclude_domains"] = exclude
        if days is not None:
            body["days"] = int(days)
        if time_range:
            body["time_range"] = time_range
        return self._post("/search", body)

    def extract(
        self,
        urls: Sequence[str] | str,
        *,
        extract_depth: str = "basic",
        include_images: bool = False,
    ) -> dict[str, Any]:
        """Extract readable text from one or more URLs."""
        targets = _as_list(urls)
        if not targets:
            raise TavilyError("extract requires at least one URL")
        if extract_depth not in EXTRACT_DEPTHS:
            raise TavilyError(
                f"extract_depth must be one of {EXTRACT_DEPTHS}, got {extract_depth!r}"
            )
        body = {
            "urls": targets,
            "extract_depth": extract_depth,
            "include_images": include_images,
        }
        return self._post("/extract", body)

    def _post(self, path: str, body: Mapping[str, Any]) -> dict[str, Any]:
        payload = {"api_key": self._key, **body}
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            self._base_url + path,
            data=data,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout_s) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            raise TavilyError(f"Tavily API HTTP {exc.code}: {_error_detail(exc)}") from exc
        except urllib.error.URLError as exc:
            raise TavilyError(f"Tavily API unreachable: {exc.reason}") from exc
        try:
            result = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise TavilyError("Tavily API returned a non-JSON response") from exc
        if not isinstance(result, dict):
            raise TavilyError("Tavily API returned an unexpected JSON shape")
        return result


__all__ = [
    "TavilyClient",
    "TavilyError",
    "api_key",
    "DEFAULT_BASE_URL",
    "SEARCH_DEPTHS",
    "TOPICS",
    "EXTRACT_DEPTHS",
]
