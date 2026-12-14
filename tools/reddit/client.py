"""Arctic Shift client: historical Reddit posts, comments and threads.

Dependency-free HTTP (stdlib ``urllib``). Arctic Shift (ArthurHeitmann/
arctic_shift) republishes Reddit's official API output as a free, unauthenticated
archive: bulk dumps, a public API, and a web UI. This client uses the API only.

No key, no OAuth, no ``.env`` read. The API is a volunteer service with no
uptime guarantee and dynamic, load-based rate limiting; responses carry
``X-RateLimit-Reset`` / ``X-RateLimit-Reset-At`` headers and the service
answers 429 (rate limited) or 422 ("Timeout. Maybe slow down a bit") under
load. This client keeps a small minimum interval between calls and retries
those two codes a bounded number of times.

Endpoints used (all under ``https://arctic-shift.photon-reddit.com``):
    /api/posts/search        posts by subreddit/author + keyword/date filters
    /api/comments/search     comments by subreddit/author + keyword/date filters
    /api/posts/ids           exact posts by comma-separated id (max ~500)
    /api/comments/ids        exact comments by comma-separated id (max ~500)
    /api/comments/tree       full comment tree for a post (link_id)
    /api/subreddits/search   subreddit metadata

Keyword filters (``query``/``title``/``selftext`` for posts, ``body`` for
comments) only work when scoped to a ``subreddit`` or ``author``; this client
enforces that early rather than letting the API return an error.

Reference: https://github.com/ArthurHeitmann/arctic_shift
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Mapping, Sequence

DEFAULT_BASE_URL = "https://arctic-shift.photon-reddit.com"
# Kept small so the worst case (3 attempts x timeout + 2 x backoff) stays under
# the 60s MCP server timeout in kilo.json.
DEFAULT_TIMEOUT_S = 15.0
USER_AGENT = "wormhole-sandbox-reddit/0.1 (read-only research)"

MAX_LIMIT = 100
DEFAULT_LIMIT = 25
MAX_TREE_LIMIT = 25000
DEFAULT_TREE_LIMIT = 100
MAX_IDS = 500

DEFAULT_MIN_INTERVAL_S = 0.5
DEFAULT_MAX_RETRIES = 2
MAX_BACKOFF_S = 3.0

RETRYABLE_CODES = (429, 422)

SORTS = ("asc", "desc")


class RedditError(RuntimeError):
    """Raised when an Arctic Shift request fails or is misused."""


def _as_csv(value: Any) -> str | None:
    """Normalize a comma string or sequence into a comma-separated string."""
    if value is None:
        return None
    if isinstance(value, str):
        items = [part.strip() for part in value.split(",")]
    else:
        items = [str(part).strip() for part in value]
    items = [item for item in items if item]
    return ",".join(items) or None


def _clean(params: Mapping[str, Any]) -> dict[str, str]:
    """Drop None values and normalize everything to strings for the query."""
    out: dict[str, str] = {}
    for key, value in params.items():
        if value is None:
            continue
        if isinstance(value, bool):
            out[key] = "true" if value else "false"
        else:
            out[key] = str(value)
    return out


def _clamp_limit(limit: Any) -> Any:
    """Clamp a numeric limit to 1..MAX_LIMIT; pass ``auto`` through untouched."""
    if limit is None:
        return DEFAULT_LIMIT
    if isinstance(limit, str) and limit.strip().lower() == "auto":
        return "auto"
    try:
        value = int(limit)
    except (TypeError, ValueError) as exc:
        raise RedditError(f"limit must be an integer or 'auto', got {limit!r}") from exc
    return max(1, min(value, MAX_LIMIT))


def _clamp_tree_limit(limit: Any) -> Any:
    """Clamp a comment-tree limit to 1..MAX_TREE_LIMIT; default 100.

    The ``/api/comments/tree`` endpoint supports far more than the paginated
    search endpoints (up to ~25k comments), so it must not use ``MAX_LIMIT``.
    """
    if limit is None:
        return DEFAULT_TREE_LIMIT
    if isinstance(limit, str) and limit.strip().lower() == "auto":
        return "auto"
    try:
        value = int(limit)
    except (TypeError, ValueError) as exc:
        raise RedditError(f"limit must be an integer or 'auto', got {limit!r}") from exc
    return max(1, min(value, MAX_TREE_LIMIT))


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
        detail = payload.get("error") or payload.get("detail") or payload.get("message")
        if isinstance(detail, str):
            return detail
        if detail is not None:
            return json.dumps(detail)
    return str(exc.reason)


def _reset_delay(exc: urllib.error.HTTPError, attempt: int) -> float:
    """Seconds to wait before retrying a 429/422, from headers or backoff."""
    header = exc.headers.get("X-RateLimit-Reset") if exc.headers else None
    delay: float | None = None
    if header:
        try:
            delay = float(header)
        except (TypeError, ValueError):
            delay = None
    if delay is None:
        delay = float(attempt + 1)
    return max(0.0, min(delay, MAX_BACKOFF_S))


class ArcticShiftClient:
    """Thin JSON wrapper over the Arctic Shift archive API."""

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        *,
        min_interval_s: float = DEFAULT_MIN_INTERVAL_S,
        max_retries: int = DEFAULT_MAX_RETRIES,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_s = timeout_s
        self._min_interval_s = max(0.0, min_interval_s)
        self._max_retries = max(0, max_retries)
        self._last_request_ts = 0.0

    @classmethod
    def from_env(cls, **kwargs: Any) -> "ArcticShiftClient":
        """Build a client. Present for symmetry; no environment key is needed."""
        return cls(**kwargs)

    # -- low level ---------------------------------------------------------

    def _throttle(self) -> None:
        if self._min_interval_s <= 0:
            return
        elapsed = time.monotonic() - self._last_request_ts
        remaining = self._min_interval_s - elapsed
        if remaining > 0:
            time.sleep(remaining)

    def _request(self, path: str, params: Mapping[str, Any]) -> dict[str, Any]:
        query = _clean(params)
        url = self._base_url + path
        if query:
            url = f"{url}?{urllib.parse.urlencode(query)}"
        attempt = 0
        while True:
            self._throttle()
            request = urllib.request.Request(
                url,
                method="GET",
                headers={"Accept": "application/json", "User-Agent": USER_AGENT},
            )
            try:
                with urllib.request.urlopen(request, timeout=self._timeout_s) as response:
                    raw = response.read()
                self._last_request_ts = time.monotonic()
                break
            except urllib.error.HTTPError as exc:
                self._last_request_ts = time.monotonic()
                detail = _error_detail(exc)
                if exc.code in RETRYABLE_CODES and attempt < self._max_retries:
                    time.sleep(_reset_delay(exc, attempt))
                    attempt += 1
                    continue
                raise RedditError(f"Arctic Shift HTTP {exc.code}: {detail}") from exc
            except urllib.error.URLError as exc:
                raise RedditError(f"Arctic Shift unreachable: {exc.reason}") from exc
        try:
            result = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise RedditError("Arctic Shift returned a non-JSON response") from exc
        if not isinstance(result, dict):
            raise RedditError("Arctic Shift returned an unexpected JSON shape")
        return result

    # -- search ------------------------------------------------------------

    @staticmethod
    def _require_scope(subreddit: Any, author: Any, *keywords: Any) -> None:
        if any(k is not None for k in keywords) and not (subreddit or author):
            raise RedditError(
                "keyword search requires a subreddit or author scope "
                "(Arctic Shift does not support unscoped keyword search)"
            )

    def search_posts(
        self,
        *,
        subreddit: str | None = None,
        author: str | None = None,
        query: str | None = None,
        title: str | None = None,
        selftext: str | None = None,
        url: str | None = None,
        after: str | int | None = None,
        before: str | int | None = None,
        sort: str | None = None,
        limit: Any = None,
        fields: Sequence[str] | str | None = None,
    ) -> dict[str, Any]:
        """Search posts. ``after``/``before`` are unix seconds or date strings."""
        self._require_scope(subreddit, author, query, title, selftext, url)
        return self._request(
            "/api/posts/search",
            {
                "subreddit": subreddit,
                "author": author,
                "query": query,
                "title": title,
                "selftext": selftext,
                "url": url,
                "after": after,
                "before": before,
                "sort": sort,
                "limit": _clamp_limit(limit),
                "fields": _as_csv(fields),
            },
        )

    def search_comments(
        self,
        *,
        subreddit: str | None = None,
        author: str | None = None,
        body: str | None = None,
        link_id: str | None = None,
        parent_id: str | None = None,
        after: str | int | None = None,
        before: str | int | None = None,
        sort: str | None = None,
        limit: Any = None,
        fields: Sequence[str] | str | None = None,
    ) -> dict[str, Any]:
        """Search comments. ``body`` keyword search needs a subreddit/author."""
        self._require_scope(subreddit, author, body)
        return self._request(
            "/api/comments/search",
            {
                "subreddit": subreddit,
                "author": author,
                "body": body,
                "link_id": link_id,
                "parent_id": parent_id,
                "after": after,
                "before": before,
                "sort": sort,
                "limit": _clamp_limit(limit),
                "fields": _as_csv(fields),
            },
        )

    # -- exact lookups -----------------------------------------------------

    def get_posts(
        self,
        ids: Sequence[str] | str,
        *,
        fields: Sequence[str] | str | None = None,
    ) -> dict[str, Any]:
        """Fetch exact posts by reddit id (comma-separated, max ~500)."""
        csv = _as_csv(ids)
        if not csv:
            raise RedditError("get_posts requires at least one id")
        if len(csv.split(",")) > MAX_IDS:
            raise RedditError(f"at most {MAX_IDS} ids per request")
        return self._request("/api/posts/ids", {"ids": csv, "fields": _as_csv(fields)})

    def get_post(
        self,
        post_id: str,
        *,
        fields: Sequence[str] | str | None = None,
    ) -> dict[str, Any]:
        """Fetch one post by reddit id (convenience wrapper over get_posts)."""
        return self.get_posts(post_id, fields=fields)

    def get_comments(
        self,
        ids: Sequence[str] | str,
        *,
        fields: Sequence[str] | str | None = None,
    ) -> dict[str, Any]:
        """Fetch exact comments by reddit id (comma-separated, max ~500)."""
        csv = _as_csv(ids)
        if not csv:
            raise RedditError("get_comments requires at least one id")
        if len(csv.split(",")) > MAX_IDS:
            raise RedditError(f"at most {MAX_IDS} ids per request")
        return self._request("/api/comments/ids", {"ids": csv, "fields": _as_csv(fields)})

    def get_thread(
        self,
        link_id: str,
        *,
        limit: Any = None,
        fields: Sequence[str] | str | None = None,
    ) -> dict[str, Any]:
        """Fetch the full comment tree beneath a post (link_id, up to ~25k)."""
        if not link_id:
            raise RedditError("get_thread requires a link_id (the post id)")
        return self._request(
            "/api/comments/tree",
            {"link_id": link_id, "limit": _clamp_tree_limit(limit), "fields": _as_csv(fields)},
        )

    def search_subreddits(
        self,
        *,
        subreddit: str | None = None,
        query: str | None = None,
        limit: Any = None,
        fields: Sequence[str] | str | None = None,
    ) -> dict[str, Any]:
        """Look up subreddit metadata (counts, rules links, wiki pointers)."""
        return self._request(
            "/api/subreddits/search",
            {
                "subreddit": subreddit,
                "query": query,
                "limit": _clamp_limit(limit),
                "fields": _as_csv(fields),
            },
        )


__all__ = [
    "ArcticShiftClient",
    "RedditError",
    "DEFAULT_BASE_URL",
    "MAX_LIMIT",
    "DEFAULT_LIMIT",
    "MAX_TREE_LIMIT",
    "DEFAULT_TREE_LIMIT",
    "MAX_IDS",
    "SORTS",
]
